"""Restaura un respaldo hecho con respaldar.py.

Por seguridad, PostgreSQL se restaura por omision en una base APARTE de Neon
(dogtrips_restaurada) y se comparan los conteos con la base real. Asi se
prueba que el respaldo sirve sin tocar la base que usa la app. Con
--produccion se restaura encima de la base real.

El grafo solo se restaura si se pide con --grafo, porque reemplaza TODO el
grafo actual por el del respaldo.

Uso:
  uv run python bd/respaldo/restaurar.py                    # ultimo respaldo, PG en base aparte
  uv run python bd/respaldo/restaurar.py --grafo            # ademas restaura el grafo
  uv run python bd/respaldo/restaurar.py 2026-12-01_093000 --produccion
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from respaldar import CARPETA, RAIZ, ejecutar, herramienta  # noqa: E402

sys.path.insert(0, str(RAIZ / "api"))
from grafo.conexion import cerrar  # noqa: E402
from grafo.respaldo import restaurar as restaurar_grafo  # noqa: E402

BASE_DE_PRUEBA = "dogtrips_restaurada"
TABLAS = ["dueno", "paseador", "mascota", "reserva", "reserva_mascota"]


def con_base(url: str, base: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + base, p.query, p.fragment))


def conteos(url: str) -> dict:
    with psycopg.connect(url) as c:
        return {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLAS}


def restaurar_postgres(dump: Path, produccion: bool) -> dict:
    admin = os.environ["DATABASE_URL_ADMIN"]
    if produccion:
        destino = admin
    else:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {BASE_DE_PRUEBA}")
            c.execute(f"CREATE DATABASE {BASE_DE_PRUEBA}")
        destino = con_base(admin, BASE_DE_PRUEBA)
    # Neon guarda privilegios por omision de su usuario interno (cloud_admin)
    # que nadie mas puede restaurar. Se saca la lista de contenido del respaldo
    # y se quitan solo esas lineas (DEFAULT ACL); todo lo demas se restaura.
    indice = subprocess.run([herramienta("pg_restore"), "--list", str(dump)],
                            capture_output=True, text=True, check=True).stdout
    lista = dump.with_suffix(".lista")
    lista.write_text("\n".join(l for l in indice.splitlines() if "DEFAULT ACL" not in l),
                     encoding="utf-8")
    # --clean --if-exists: borra lo que haya antes de crear. --no-owner: las
    # tablas quedan del usuario que restaura. --single-transaction: o se
    # restaura todo o nada.
    ejecutar([herramienta("pg_restore"), "--clean", "--if-exists", "--no-owner",
              "--single-transaction", "--use-list", str(lista),
              "--dbname", urlsplit(destino).path.lstrip("/"), str(dump)], destino)
    return {"restaurada": conteos(destino), "real": conteos(admin)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("carpeta", nargs="?", help="nombre de la carpeta en respaldos/ (por omision, la ultima)")
    ap.add_argument("--produccion", action="store_true", help="restaurar PostgreSQL encima de la base real")
    ap.add_argument("--grafo", action="store_true", help="restaurar tambien el grafo (lo reemplaza)")
    a = ap.parse_args()

    carpetas = sorted(p for p in CARPETA.iterdir() if p.is_dir())
    origen = CARPETA / a.carpeta if a.carpeta else carpetas[-1]
    print(f"Restaurando {origen.name}")

    r = restaurar_postgres(origen / "postgres.dump", a.produccion)
    print(f"\nPostgreSQL ({'base real' if a.produccion else BASE_DE_PRUEBA}):")
    for t in TABLAS:
        print(f"  {t:<16} respaldo {r['restaurada'][t]:>5}   base real {r['real'][t]:>5}")

    if a.grafo:
        g = restaurar_grafo(origen / "grafo.json")
        print(f"\nNeo4j: {g['nodos']} nodos y {g['relaciones']} relaciones restaurados")
        cerrar()


if __name__ == "__main__":
    main()
