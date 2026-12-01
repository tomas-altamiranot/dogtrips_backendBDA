"""Sincronizacion PostgreSQL -> Neo4j.

PostgreSQL es la fuente de verdad: ahi viven los duenos, perros, paseadores y
reservas oficiales. El grafo guarda LAS MISMAS entidades, con el mismo id, mas
lo que solo tiene sentido como red: rasgos, habilidades, colonias, referidos,
calificaciones e incidentes.

Analogia: Postgres es el libro contable de la empresa; el grafo es el mapa de
relaciones que dibuja el gerente con esos mismos clientes. Si se borra el mapa
se puede volver a dibujar desde el libro (reconciliar). Al reves no.

Reglas:
  - Los ids se arman igual en todos lados: own-<id>, dog-<id>, wlk-<id>,
    res-<id>. Asi un mismo dueno es el mismo en las dos bases.
  - Todo se escribe con MERGE: repetir una sincronizacion no duplica nada. Por
    eso reconciliar() se puede correr las veces que sea.
  - El API sincroniza DESPUES del commit de Postgres (transaction.on_commit).
    Si Neo4j no responde, la reserva no se pierde: queda en Postgres y la
    siguiente reconciliacion la copia.
"""

from __future__ import annotations

import logging

from .conexion import escribir

log = logging.getLogger("dogtrips.grafo")


def id_dueno(pk) -> str:
    return f"own-{pk}"


def id_perro(pk) -> str:
    return f"dog-{pk}"


def id_paseador(pk) -> str:
    return f"wlk-{pk}"


def id_paseo(pk) -> str:
    return f"res-{pk}"


# ─────────────────────────────────────────────────────────────────────────────
# Una entidad a la vez (las usa el API despues de cada commit)
# ─────────────────────────────────────────────────────────────────────────────

Q_DUENOS = """
UNWIND $filas AS f
MERGE (o:Owner {id: f.id})
SET o.name = f.nombre, o.pgId = f.pk
"""

Q_PERROS = """
UNWIND $filas AS f
MERGE (d:Dog {id: f.id})
SET d.name = f.nombre, d.breed = f.raza, d.sizeCategory = f.tamano,
    d.ageMonths = f.edad_meses, d.pgId = f.pk
WITH d, f
MERGE (o:Owner {id: f.dueno})
MERGE (o)-[:OWNS]->(d)
"""

Q_PASEADORES = """
UNWIND $filas AS f
MERGE (w:Walker {id: f.id})
SET w.name = f.nombre, w.experienceMonths = f.experiencia_meses,
    w.verified = f.verificado, w.rateMxn = f.tarifa_hora, w.active = f.activo,
    w.pgId = f.pk
WITH w, f
MERGE (z:Zone {name: f.zona})
MERGE (w)-[:SERVES]->(z)
"""

# Un paseo (reserva) con su paseador y sus perros. Si se cancela, el nodo se
# queda con estado 'cancelada': el historial tambien es informacion.
Q_PASEOS = """
UNWIND $filas AS f
MERGE (k:Walk {id: f.id})
SET k.date = date(datetime(f.inicio)), k.start = datetime(f.inicio),
    k.durationMin = f.duracion_min, k.status = f.estado, k.costMxn = f.costo,
    k.type = CASE WHEN size(f.perros) > 1 THEN 'grupal' ELSE 'individual' END,
    k.pgId = f.pk
WITH k, f
MERGE (w:Walker {id: f.paseador})
MERGE (w)-[:PERFORMED]->(k)
WITH k, f
UNWIND f.perros AS perro
MERGE (d:Dog {id: perro})
MERGE (d)-[:JOINED]->(k)
"""


def _seguro(que: str, consulta: str, filas: list[dict]) -> bool:
    """Escribe en el grafo sin tumbar a quien llama si Neo4j falla."""
    if not filas:
        return True
    try:
        escribir(consulta, filas=filas)
        return True
    except Exception as exc:  # noqa: BLE001 - cualquier falla de red o de Aura
        log.warning("No se pudo sincronizar %s con el grafo: %s", que, exc)
        return False


def dueno(pk: int, nombre: str) -> bool:
    return _seguro("dueno", Q_DUENOS, [{"id": id_dueno(pk), "pk": pk, "nombre": nombre}])


def perro(pk: int, dueno_pk: int, nombre: str, raza: str, tamano: str, edad_meses: int) -> bool:
    return _seguro("perro", Q_PERROS, [{
        "id": id_perro(pk), "pk": pk, "dueno": id_dueno(dueno_pk), "nombre": nombre,
        "raza": raza, "tamano": tamano, "edad_meses": edad_meses}])


def borrar_perro(pk: int) -> bool:
    try:
        escribir("MATCH (d:Dog {id: $id}) DETACH DELETE d", id=id_perro(pk))
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudo borrar el perro del grafo: %s", exc)
        return False


def paseo(pk: int, paseador_pk: int, inicio: str, duracion_min: int, estado: str,
          costo: float, mascotas_pk: list[int]) -> bool:
    return _seguro("paseo", Q_PASEOS, [{
        "id": id_paseo(pk), "pk": pk, "paseador": id_paseador(paseador_pk),
        "inicio": inicio, "duracion_min": duracion_min, "estado": estado,
        "costo": float(costo), "perros": [id_perro(m) for m in mascotas_pk]}])


# ─────────────────────────────────────────────────────────────────────────────
# Reconciliar: copiar TODO lo que haya en Postgres
# ─────────────────────────────────────────────────────────────────────────────

SQL_DUENOS = "SELECT id, nombre FROM dueno"
SQL_PERROS = "SELECT id, dueno_id, nombre, raza, tamano, edad_meses FROM mascota"
SQL_PASEADORES = """SELECT id, nombre, zona, experiencia_meses, verificado,
                           tarifa_hora::float, activo FROM paseador"""
SQL_PASEOS = """
SELECT r.id, r.paseador_id, r.inicio, r.duracion_min, r.estado, r.costo::float,
       array_agg(rm.mascota_id ORDER BY rm.mascota_id) AS perros
FROM reserva r JOIN reserva_mascota rm ON rm.reserva_id = r.id
GROUP BY r.id
"""


def reconciliar(conexion_pg, lote: int = 400) -> dict:
    """Copia al grafo todo lo que tenga Postgres. Devuelve cuantos copio.

    conexion_pg es una conexion de psycopg ya abierta (de solo lectura basta).
    """
    def filas(sql):
        return conexion_pg.execute(sql).fetchall()

    duenos = [{"id": id_dueno(i), "pk": i, "nombre": n} for i, n in filas(SQL_DUENOS)]
    perros = [{"id": id_perro(i), "pk": i, "dueno": id_dueno(d), "nombre": n, "raza": r,
               "tamano": t, "edad_meses": e} for i, d, n, r, t, e in filas(SQL_PERROS)]
    paseadores = [{"id": id_paseador(i), "pk": i, "nombre": n, "zona": z,
                   "experiencia_meses": x, "verificado": v, "tarifa_hora": t, "activo": a}
                  for i, n, z, x, v, t, a in filas(SQL_PASEADORES)]
    paseos = [{"id": id_paseo(i), "pk": i, "paseador": id_paseador(p),
               "inicio": ini.isoformat(), "duracion_min": dur, "estado": e, "costo": c,
               "perros": [id_perro(m) for m in ms]}
              for i, p, ini, dur, e, c, ms in filas(SQL_PASEOS)]

    for consulta, datos in [(Q_DUENOS, duenos), (Q_PASEADORES, paseadores),
                            (Q_PERROS, perros), (Q_PASEOS, paseos)]:
        for i in range(0, len(datos), lote):
            escribir(consulta, filas=datos[i:i + lote])
    return {"duenos": len(duenos), "perros": len(perros),
            "paseadores": len(paseadores), "paseos": len(paseos)}


def comparar(conexion_pg) -> list[dict]:
    """Cuantas entidades hay en cada base. Si coinciden, estan sincronizadas."""
    from .conexion import leer

    pg = {
        "Dueños": conexion_pg.execute("SELECT count(*) FROM dueno").fetchone()[0],
        "Perros": conexion_pg.execute("SELECT count(*) FROM mascota").fetchone()[0],
        "Paseadores": conexion_pg.execute("SELECT count(*) FROM paseador").fetchone()[0],
        "Paseos / reservas": conexion_pg.execute("SELECT count(*) FROM reserva").fetchone()[0],
    }
    g = leer("""
        RETURN COUNT { (:Owner) } AS o, COUNT { (:Dog) } AS d,
               COUNT { (:Walker) } AS w, COUNT { (:Walk) } AS k
    """)[0]
    grafo = {"Dueños": g["o"], "Perros": g["d"], "Paseadores": g["w"], "Paseos / reservas": g["k"]}
    return [{"Entidad": k, "PostgreSQL": pg[k], "Neo4j": grafo[k],
             "¿Iguales?": "sí" if pg[k] == grafo[k] else "no"} for k in pg]
