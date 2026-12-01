"""Respaldo y restauracion del grafo de AuraDB.

AuraDB Free no permite descargar respaldos (dumps) desde la consola, asi que el
respaldo se hace desde aqui: se leen TODOS los nodos y relaciones y se guardan
en un archivo JSON. Restaurar es el camino inverso.

Analogia: es como fotocopiar un tablero de corcho. Primero se anota cada
tarjeta (nodo) con un numero, y despues cada hilo (relacion) diciendo de que
numero a que numero va. Con esa lista se puede volver a armar el tablero igual.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from neo4j.time import Date, DateTime

from .conexion import escribir, leer, sesion

# Los tipos de fecha de Neo4j no son JSON. Se guardan como {"$date": "..."}
# para saber, al restaurar, que hay que volver a convertirlos en fecha.


def _a_json(valor):
    if isinstance(valor, (Date, date)) and not isinstance(valor, (DateTime, datetime)):
        return {"$date": valor.isoformat()}
    if isinstance(valor, (DateTime, datetime)):
        return {"$datetime": valor.isoformat()}
    if isinstance(valor, list):
        return [_a_json(v) for v in valor]
    return valor


def _props(d: dict) -> dict:
    return {k: _a_json(v) for k, v in d.items()}


Q_NODOS = "MATCH (n) RETURN elementId(n) AS id, labels(n) AS etiquetas, properties(n) AS props"
Q_RELACIONES = """
MATCH (a)-[r]->(b)
RETURN elementId(a) AS desde, elementId(b) AS hacia, type(r) AS tipo, properties(r) AS props
"""


def exportar(destino: Path) -> dict:
    """Guarda todo el grafo en un archivo JSON y devuelve los conteos."""
    nodos = [{**f, "props": _props(f["props"])} for f in leer(Q_NODOS)]
    relaciones = [{**f, "props": _props(f["props"])} for f in leer(Q_RELACIONES)]
    datos = {
        "generado": datetime.now().isoformat(timespec="seconds"),
        "nodos": nodos,
        "relaciones": relaciones,
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return {"nodos": len(nodos), "relaciones": len(relaciones), "archivo": str(destino)}


# Al restaurar, las fechas vuelven a ser fechas con date()/datetime() de Cypher.
_CONVERTIR = """
WITH n, props
UNWIND keys(props) AS k
WITH n, k, props[k] AS v
SET n[k] = CASE
    WHEN v IS :: MAP AND v['$date'] IS NOT NULL THEN date(v['$date'])
    WHEN v IS :: MAP AND v['$datetime'] IS NOT NULL THEN datetime(v['$datetime'])
    ELSE v END
"""


def _limpiar_mapas(props: dict) -> tuple[dict, dict]:
    """Separa las propiedades simples de las fechas (que van aparte)."""
    simples, fechas = {}, {}
    for k, v in props.items():
        if isinstance(v, dict):
            fechas[k] = v
        else:
            simples[k] = v
    return simples, fechas


def restaurar(origen: Path, lote: int = 500) -> dict:
    """Borra el grafo actual y lo vuelve a crear desde el archivo JSON."""
    datos = json.loads(origen.read_text(encoding="utf-8"))
    with sesion() as s:
        s.run("MATCH (n) DETACH DELETE n").consume()

    # 1. Nodos, agrupados por etiqueta. Cada uno guarda temporalmente su id
    #    viejo en _rid para poder colgarle despues sus relaciones.
    por_etiqueta: dict[str, list] = {}
    for n in datos["nodos"]:
        simples, fechas = _limpiar_mapas(n["props"])
        clave = ":".join(n["etiquetas"]) or "Nodo"
        por_etiqueta.setdefault(clave, []).append({"rid": n["id"], "p": simples, "f": fechas})
    for etiquetas, filas in por_etiqueta.items():
        for i in range(0, len(filas), lote):
            escribir(
                f"UNWIND $filas AS f CREATE (n:{etiquetas}) SET n = f.p, n._rid = f.rid "
                "WITH n, f.f AS props " + _CONVERTIR,
                filas=filas[i:i + lote],
            )
    escribir("CREATE INDEX respaldo_rid IF NOT EXISTS FOR (n:Owner) ON (n._rid)")

    # 2. Relaciones, agrupadas por tipo.
    por_tipo: dict[str, list] = {}
    for r in datos["relaciones"]:
        simples, fechas = _limpiar_mapas(r["props"])
        por_tipo.setdefault(r["tipo"], []).append(
            {"a": r["desde"], "b": r["hacia"], "p": simples, "f": fechas})
    for tipo, filas in por_tipo.items():
        for i in range(0, len(filas), lote):
            escribir(
                f"UNWIND $filas AS f MATCH (a {{_rid: f.a}}), (b {{_rid: f.b}}) "
                f"CREATE (a)-[n:{tipo}]->(b) SET n = f.p "
                "WITH n, f.f AS props " + _CONVERTIR,
                filas=filas[i:i + lote],
            )

    # 3. Se quita la marca temporal.
    escribir("MATCH (n) WHERE n._rid IS NOT NULL REMOVE n._rid")
    escribir("DROP INDEX respaldo_rid IF EXISTS")
    return {"nodos": len(datos["nodos"]), "relaciones": len(datos["relaciones"])}
