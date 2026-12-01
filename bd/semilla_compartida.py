"""Semilla compartida: llena PostgreSQL y Neo4j con LOS MISMOS datos.

Adaptada de scripts/seed.py del segundo parcial (dogtrips-graph). La diferencia:
antes el grafo inventaba sus propios duenos, perros, paseadores y paseos. Ahora
  1. los paseadores son los 12 de PostgreSQL (los mismos del mapa de la app);
  2. duenos, perros y paseos se insertan PRIMERO en PostgreSQL (fuente de
     verdad), y el grafo usa los ids que Postgres les dio;
  3. el grafo agrega lo que solo el tiene: rasgos, habilidades, colonias,
     referidos, calificaciones e incidentes.

Al final se reconcilia: lo que ya existia en Postgres (por ejemplo, los duenos
que se registraron desde la app) tambien queda en el grafo.

Uso:  uv run python bd/semilla_compartida.py
Se puede repetir: borra solo los datos sinteticos de una corrida anterior.
"""

from __future__ import annotations

import hashlib
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "api"))
load_dotenv(RAIZ / ".env")

from dogtrips.tarifa import calcular_costo, costo_por_perro, ordenar_por_tamano  # noqa: E402
from grafo import sincronizar as sinc  # noqa: E402
from grafo.conexion import cerrar, escribir, leer, verificar_conexion  # noqa: E402

random.seed(42)
ZONA_MX = timezone(timedelta(hours=-6))
HOY = datetime(2026, 11, 29, tzinfo=ZONA_MX)

# ─────────────────────────────────────────────────────────────────────────────
# Catalogos (los mismos del segundo parcial)
# ─────────────────────────────────────────────────────────────────────────────

RAZAS = ["Labrador", "Pastor Aleman", "Schnauzer", "Chihuahua", "Pug", "Beagle",
         "Golden Retriever", "Criollo", "French Poodle", "Bulldog Frances",
         "Xoloitzcuintle", "Border Collie"]

RASGOS = [("Sociable", "social"), ("Reservado", "social"), ("Jugueton", "social"),
          ("Dominante", "social"), ("Tranquilo", "temperamento"),
          ("Ansioso", "temperamento"), ("Reactivo", "temperamento"),
          ("Timido", "temperamento"), ("Jala la correa", "manejo"),
          ("Obediente", "manejo"), ("Fuerte", "manejo"), ("Escapista", "manejo")]

# Las habilidades son las que ya tienen los paseadores en Postgres (columna
# habilidades). Aqui se dice que rasgo de perro permite manejar cada una.
HABILIDADES = {
    "Maneja perros grandes": ["Fuerte"],
    "Maneja reactivos": ["Reactivo", "Dominante"],
    "Adiestramiento basico": ["Jala la correa", "Escapista"],
    "Maneja grupos": ["Dominante", "Sociable"],
    "Experiencia con cachorros": ["Jugueton", "Timido"],
    "Primeros auxilios": [],
}

NOMBRES_PERRO = ["Max", "Nina", "Toby", "Luna", "Rocco", "Zeus", "Kira", "Lola", "Simba",
                 "Coco", "Canela", "Bruno", "Dante", "Mia", "Thor", "Maya", "Rex", "Frida",
                 "Pancho", "Chica", "Bobby", "Duke", "Sasha", "Chispa", "Nala", "Balto",
                 "Lucky", "Manchas", "Olivia", "Benito", "Rita", "Kala", "Milo", "Dalia",
                 "Gordo", "Pepa", "Ruco", "Katy", "Chale", "Mota", "Pelusa", "Tequila",
                 "Mezcal", "Chaac", "Itzel", "Kukul", "Sac", "Bacab", "Xuxa", "Morita",
                 "Tuza", "Ceiba", "Pixan", "Yaax", "Bombon"]

NOMBRES_PERSONA = ["Ana Cach", "Carlos Pech", "Luis Canul", "Maria Uc", "Jorge Dzul",
                   "Paola Chan", "Diego May", "Sofia Ek", "Ricardo Poot", "Gabriela Tun",
                   "Miguel Caamal", "Laura Balam", "Andres Cahun", "Fernanda Noh",
                   "Roberto Ucan", "Valeria Mex", "Hector Cime", "Daniela Ko",
                   "Alejandro Pat", "Renata Chi", "Pablo Yam", "Lucia Batun", "Mario Couoh",
                   "Camila Hau", "Emilio Cen", "Regina Moo", "Oscar Tzuc", "Ximena Uicab",
                   "Raul Kantun", "Elena Chable", "Guillermo Puc", "Natalia Ciau",
                   "Felipe Canche", "Adriana Nahuat", "Sergio Itza", "Monica Keb",
                   "Arturo Kumul", "Patricia Tec", "Ivan Zapata", "Rosa Chale"]

MOTIVOS_CONFLICTO = ["Pelea por juguete", "Grunio a otro perro", "Jaloneo constante",
                     "Marcaje territorial", "Intento de monta"]

# Combinaciones de rasgos que hacen dificil un paseo grupal. Se siembran a
# proposito para poder VERIFICAR que la consulta 5 las descubre.
COMBINACIONES_DIFICILES = [("Reactivo", "Dominante"), ("Ansioso", "Dominante"),
                           ("Reactivo", "Escapista")]


def calificar_paseo(ids, rasgos) -> int:
    presentes = set().union(*(rasgos.get(d, set()) for d in ids))
    choques = sum(1 for a, b in COMBINACIONES_DIFICILES if a in presentes and b in presentes)
    if choques == 0:
        return random.choice([5, 5, 5, 5, 4, 4])
    if choques == 1:
        return random.choice([5, 4, 4, 4, 3])
    return random.choice([4, 3, 3, 2, 2])


def huella_semilla(i: int) -> str:
    """token_hash de los duenos sinteticos. Es predecible a proposito: asi una
    segunda corrida los encuentra y los borra. Nadie puede entrar con ellos
    porque el token original no existe."""
    return hashlib.sha256(f"semilla-dogtrips-{i}".encode()).hexdigest()


# ─────────────────────────────────────────────────────────────────────────────
# 1. PostgreSQL
# ─────────────────────────────────────────────────────────────────────────────

def borrar_semilla_anterior(c) -> None:
    huellas = [huella_semilla(i) for i in range(len(NOMBRES_PERSONA))]
    c.execute("""
        DELETE FROM reserva_mascota WHERE reserva_id IN (
            SELECT r.id FROM reserva r JOIN dueno d ON d.id = r.dueno_id
            WHERE d.token_hash = ANY(%s))""", (huellas,))
    c.execute("DELETE FROM reserva WHERE dueno_id IN (SELECT id FROM dueno WHERE token_hash = ANY(%s))", (huellas,))
    c.execute("DELETE FROM mascota WHERE dueno_id IN (SELECT id FROM dueno WHERE token_hash = ANY(%s))", (huellas,))
    c.execute("DELETE FROM dueno WHERE token_hash = ANY(%s)", (huellas,))


def generar_y_guardar_en_postgres(c) -> dict:
    paseadores = [dict(zip(("pk", "nombre", "zona", "exp", "verificado", "habilidades", "tarifa"), f))
                  for f in c.execute("""SELECT id, nombre, zona, experiencia_meses, verificado,
                                               habilidades, tarifa_hora FROM paseador
                                        WHERE activo ORDER BY id""").fetchall()]
    # Los duenos viven en las colonias de los primeros 8 paseadores; los otros 4
    # cubren ademas una de esas colonias, para que tambien tengan paseos.
    zonas_con_duenos = [p["zona"] for p in paseadores[:8]]
    for p in paseadores:
        p["zonas"] = [p["zona"]] if p["zona"] in zonas_con_duenos else [p["zona"], random.choice(zonas_con_duenos)]

    # --- Duenos ---
    duenos = []
    for i, nombre in enumerate(NOMBRES_PERSONA):
        pk = c.execute("INSERT INTO dueno (nombre, token_hash) VALUES (%s, %s) RETURNING id",
                       (nombre, huella_semilla(i))).fetchone()[0]
        duenos.append({"pk": pk, "nombre": nombre, "zona": zonas_con_duenos[i % 8]})

    # --- Perros: cada dueno uno, y algunos un segundo ---
    nombres = NOMBRES_PERRO.copy()
    random.shuffle(nombres)
    perros = []
    for i, nombre in enumerate(nombres):
        d = duenos[i % len(duenos)]
        tamano = random.choice(["pequeno", "mediano", "grande"])
        raza, edad = random.choice(RAZAS), random.randint(8, 132)
        pk = c.execute("""INSERT INTO mascota (dueno_id, nombre, raza, tamano, edad_meses)
                          VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                       (d["pk"], nombre, raza, tamano, edad)).fetchone()[0]
        perros.append({"pk": pk, "dueno": d["pk"], "zona": d["zona"], "tamano": tamano,
                       "peso": {"pequeno": random.randint(4, 11), "mediano": random.randint(12, 24),
                                "grande": random.randint(25, 45)}[tamano],
                       "energia": random.choice(["baja", "media", "alta"])})

    # --- Rasgos por perro (solo en el grafo) ---
    rasgos = {}
    for p in perros:
        elegidos = {random.choice([r for r, c_ in RASGOS if c_ == "social"]),
                    random.choice([r for r, c_ in RASGOS if c_ == "temperamento"])}
        if random.random() < 0.6:
            elegidos.add(random.choice([r for r, c_ in RASGOS if c_ == "manejo"]))
        rasgos[p["pk"]] = elegidos

    # --- Camadas: los mismos 4 a 5 perros de una colonia salen juntos ---
    camadas = []
    for zona in zonas_con_duenos:
        de_la_zona = [p["pk"] for p in perros if p["zona"] == zona]
        random.shuffle(de_la_zona)
        for k in range(2):
            trozo = de_la_zona[k * 5:(k + 1) * 5]
            if len(trozo) >= 4:
                camadas.append({"zona": zona, "perros": trozo})

    # --- Paseos ya hechos: reservas 'completada' en Postgres ---
    ocupado = set()  # (paseador, inicio): un paseador no da dos paseos a la vez

    def hora_libre(paseador_pk):
        while True:
            dia = HOY - timedelta(days=random.randint(1, 120))
            inicio = dia.replace(hour=random.randint(7, 19), minute=random.choice([0, 30]))
            if (paseador_pk, inicio) not in ocupado:
                ocupado.add((paseador_pk, inicio))
                return inicio

    tamano_de = {p["pk"]: p["tamano"] for p in perros}
    dueno_de = {p["pk"]: p["dueno"] for p in perros}
    paseos = []

    def reservar(paseador, asistentes, duracion, tipo):
        inicio = hora_libre(paseador["pk"])
        tamanos = ordenar_por_tamano([tamano_de[a] for a in asistentes])
        orden = sorted(asistentes, key=lambda a: tamanos.index(tamano_de[a]))
        tarifa = Decimal(paseador["tarifa"])
        total = calcular_costo(tarifa, [tamano_de[a] for a in orden], duracion)
        por_perro = costo_por_perro(tarifa, [tamano_de[a] for a in orden], duracion)
        pk = c.execute("""
            INSERT INTO reserva (dueno_id, paseador_id, inicio, duracion_min, fin, estado, costo)
            VALUES (%s, %s, %s, %s, %s, 'completada', %s) RETURNING id""",
            (dueno_de[asistentes[0]], paseador["pk"], inicio, duracion,
             inicio + timedelta(minutes=duracion), total)).fetchone()[0]
        c.cursor().executemany("INSERT INTO reserva_mascota (reserva_id, mascota_id, costo_perro) VALUES (%s, %s, %s)",
                      [(pk, a, cp) for a, cp in zip(orden, por_perro)])
        paseos.append({"pk": pk, "paseador": paseador["pk"], "perros": asistentes,
                       "inicio": inicio, "tipo": tipo,
                       "rating": calificar_paseo(asistentes, rasgos) if tipo == "grupal"
                       else random.choice([5, 5, 5, 4, 4, 3])})

    for camada in camadas:
        candidatos = [w for w in paseadores if camada["zona"] in w["zonas"]] or paseadores
        paseador = random.choice(candidatos)
        for _ in range(random.randint(8, 12)):
            k = random.randint(3, len(camada["perros"]))
            # En un paseo grupal la reserva la hace el dueno del primer perro;
            # en Postgres todos los perros quedan en reserva_mascota.
            reservar(paseador, random.sample(camada["perros"], k), random.choice([60, 90]), "grupal")
    for _ in range(70):
        p = random.choice(perros)
        candidatos = [w for w in paseadores if p["zona"] in w["zonas"]] or paseadores
        reservar(random.choice(candidatos), [p["pk"]], random.choice([30, 60]), "individual")

    return {"paseadores": paseadores, "duenos": duenos, "perros": perros, "rasgos": rasgos,
            "camadas": camadas, "paseos": paseos}


# ─────────────────────────────────────────────────────────────────────────────
# 2. Neo4j: lo que solo vive en el grafo, colgado de los mismos ids
# ─────────────────────────────────────────────────────────────────────────────

def escribir_grafo(datos: dict, conexion_pg) -> None:
    print("  limpiando el grafo y aplicando el esquema...")
    escribir("MATCH (n) DETACH DELETE n")
    import subprocess
    subprocess.run([sys.executable, str(RAIZ / "bd" / "neo4j" / "aplicar.py")], check=True,
                   stdout=subprocess.DEVNULL)

    print("  entidades compartidas (reconciliar desde Postgres)...")
    print("   ", sinc.reconciliar(conexion_pg))

    print("  catalogos: colonias, rasgos y habilidades...")
    escribir("UNWIND $f AS n MERGE (t:Trait {name: n.nombre}) SET t.category = n.cat",
             f=[{"nombre": r, "cat": c} for r, c in RASGOS])
    escribir("UNWIND $f AS n MERGE (:Skill {name: n})", f=list(HABILIDADES))
    escribir("""UNWIND $f AS n MATCH (s:Skill {name: n.s}), (t:Trait {name: n.t})
                MERGE (s)-[:QUALIFIES_FOR]->(t)""",
             f=[{"s": s, "t": t} for s, ts in HABILIDADES.items() for t in ts])

    print("  dueños: colonia y referidos...")
    escribir("""UNWIND $f AS n MATCH (o:Owner {id: n.id}) MERGE (z:Zone {name: n.zona})
                MERGE (o)-[:LIVES_IN]->(z) SET o.phone = n.tel""",
             f=[{"id": sinc.id_dueno(d["pk"]), "zona": d["zona"],
                 "tel": f"999{random.randint(1000000, 9999999)}"} for d in datos["duenos"]])
    referidos = []
    for zona in {d["zona"] for d in datos["duenos"]}:
        ids = [sinc.id_dueno(d["pk"]) for d in datos["duenos"] if d["zona"] == zona]
        referidos += [{"de": ids[i], "a": ids[i + 1]} for i in range(len(ids) - 1) if random.random() < 0.5]
    escribir("""UNWIND $f AS n MATCH (a:Owner {id: n.de}), (b:Owner {id: n.a})
                MERGE (b)-[:REFERRED]->(a)""", f=referidos)

    print("  perros: peso, energía y rasgos...")
    escribir("""UNWIND $f AS n MATCH (d:Dog {id: n.id})
                SET d.weightKg = n.peso, d.energyLevel = n.energia
                WITH d, n UNWIND n.rasgos AS r MATCH (t:Trait {name: r})
                MERGE (d)-[:HAS_TRAIT]->(t)""",
             f=[{"id": sinc.id_perro(p["pk"]), "peso": p["peso"], "energia": p["energia"],
                 "rasgos": sorted(datos["rasgos"][p["pk"]])} for p in datos["perros"]])

    print("  paseadores: colonias, habilidades y mentorías...")
    escribir("""UNWIND $f AS n MATCH (w:Walker {id: n.id})
                SET w.strengthLevel = n.fuerza
                WITH w, n UNWIND n.zonas AS z MERGE (zz:Zone {name: z}) MERGE (w)-[:SERVES]->(zz)
                WITH DISTINCT w, n UNWIND n.habs AS h MATCH (s:Skill {name: h})
                MERGE (w)-[:HAS_SKILL]->(s)""",
             f=[{"id": sinc.id_paseador(w["pk"]), "zonas": w["zonas"], "habs": list(w["habilidades"]),
                 "fuerza": random.choice(["media", "media", "alta"])} for w in datos["paseadores"]])
    veteranos = [w for w in datos["paseadores"] if w["exp"] > 36]
    escribir("""UNWIND $f AS n MATCH (a:Walker {id: n.a}), (b:Walker {id: n.b})
                MERGE (a)-[:MENTORED_BY]->(b)""",
             f=[{"a": sinc.id_paseador(w["pk"]), "b": sinc.id_paseador(random.choice(veteranos)["pk"])}
                for w in datos["paseadores"] if w["exp"] < 12])

    print("  paseos: calificaciones e incidentes...")
    escribir("UNWIND $f AS n MATCH (k:Walk {id: n.id}) SET k.rating = n.r, k.type = n.t,"
             " k.distanceKm = n.km",
             f=[{"id": sinc.id_paseo(k["pk"]), "r": k["rating"], "t": k["tipo"],
                 "km": round(random.uniform(0.8, 5.0), 1)} for k in datos["paseos"]])
    dueno_de = {p["pk"]: p["dueno"] for p in datos["perros"]}
    vistos, calif = set(), []
    for k in datos["paseos"]:
        for perro in k["perros"]:
            par = (dueno_de[perro], k["paseador"])
            if par in vistos or random.random() < 0.35:
                continue
            vistos.add(par)
            calif.append({"o": sinc.id_dueno(par[0]), "w": sinc.id_paseador(par[1]),
                          "s": k["rating"], "f": k["inicio"].date().isoformat()})
    escribir("""UNWIND $f AS n MATCH (o:Owner {id: n.o}), (w:Walker {id: n.w})
                MERGE (o)-[r:RATED]->(w) SET r.score = n.s, r.date = date(n.f)""", f=calif)
    conflictos = []
    for camada in random.sample(datos["camadas"], min(8, len(datos["camadas"]))):
        a, b = random.sample(camada["perros"], 2)
        conflictos.append({"a": sinc.id_perro(a), "b": sinc.id_perro(b),
                           "m": random.choice(MOTIVOS_CONFLICTO),
                           "f": (HOY - timedelta(days=random.randint(1, 90))).date().isoformat()})
    escribir("""UNWIND $f AS n MATCH (a:Dog {id: n.a}), (b:Dog {id: n.b})
                MERGE (a)-[r:CONFLICTED_WITH]->(b) SET r.reason = n.m, r.date = date(n.f)""",
             f=conflictos)

    # Promedio de calificaciones en el grafo, y el mismo numero de vuelta a
    # Postgres: la calificacion que ve la app sale de las calificaciones reales.
    escribir("""MATCH (w:Walker) OPTIONAL MATCH (:Owner)-[r:RATED]->(w)
                WITH w, avg(r.score) AS m SET w.ratingAvg = round(m, 2)""")


def main() -> None:
    print("Conectando a Neo4j...", verificar_conexion())
    with psycopg.connect(os.environ["DATABASE_URL_ADMINUI"]) as c:
        print("PostgreSQL: conectado como", c.execute("SELECT current_user").fetchone()[0])
        with c.transaction():  # todo lo de Postgres en UNA transaccion
            borrar_semilla_anterior(c)
            datos = generar_y_guardar_en_postgres(c)
        print(f"  Postgres: {len(datos['duenos'])} dueños, {len(datos['perros'])} perros, "
              f"{len(datos['paseos'])} paseos completados")

        escribir_grafo(datos, c)

        with c.transaction():
            for f in leer("MATCH (w:Walker) WHERE w.ratingAvg IS NOT NULL RETURN w.pgId AS pk, w.ratingAvg AS m"):
                c.execute("UPDATE paseador SET calificacion = round(%s::numeric, 1), "
                          "paseos_hechos = (SELECT count(*) FROM reserva WHERE paseador_id = %s "
                          "AND estado = 'completada') WHERE id = %s", (f["m"], f["pk"], f["pk"]))

        print("\nComparación de las dos bases:")
        for fila in sinc.comparar(c):
            print(f"  {fila['Entidad']:<18} PG {fila['PostgreSQL']:>4}   Neo4j {fila['Neo4j']:>4}   {fila['¿Iguales?']}")
    cerrar()


if __name__ == "__main__":
    main()
