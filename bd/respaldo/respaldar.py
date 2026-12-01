"""Respaldo remoto de las DOS bases en una sola carpeta con fecha.

  respaldos/2026-12-01_0930/
      postgres.dump     pg_dump en formato custom (comprimido, restaurable con pg_restore)
      grafo.json        todos los nodos y relaciones de AuraDB
      manifiesto.json   que se respaldo, cuando, tamanos y conteos

Por que asi:
  - pg_dump se conecta a Neon por TLS y saca una foto CONSISTENTE: corre dentro
    de una transaccion de solo lectura, asi que aunque la app este reservando
    en ese momento, el respaldo no queda a medias.
  - Se usa el cliente de PostgreSQL 18, la misma version que Neon. Un pg_dump
    mas viejo que el servidor se niega a respaldar.
  - AuraDB Free no deja descargar dumps; el grafo se exporta leyendo todo por
    el driver (ver api/grafo/respaldo.py).
  - Ambas bases van en la misma carpeta con la misma hora: se pueden restaurar
    juntas y quedan coherentes entre si.

Uso:  uv run python bd/respaldo/respaldar.py
Se puede programar con el Programador de tareas de Windows (ver el PDF).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "api"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(RAIZ / ".env")

from grafo.conexion import cerrar  # noqa: E402
from grafo.respaldo import exportar  # noqa: E402

CARPETA = RAIZ / "respaldos"


def herramienta(nombre: str) -> str:
    """Busca pg_dump / pg_restore: primero el de PostgreSQL 18, luego el PATH."""
    for version in ("18", "17"):
        ruta = Path(rf"C:\Program Files\PostgreSQL\{version}\bin\{nombre}.exe")
        if ruta.exists():
            return str(ruta)
    encontrado = shutil.which(nombre)
    if not encontrado:
        raise SystemExit(f"No encontre {nombre}. Instala el cliente de PostgreSQL 18.")
    return encontrado


def entorno_pg(url: str) -> dict:
    """Parte la URL en variables PG* para pg_dump/pg_restore.

    Asi la contrasena NO va en la linea de comandos: no aparece en la lista de
    procesos del sistema ni en un mensaje de error si el comando falla.
    """
    from urllib.parse import parse_qs, unquote, urlsplit
    p = urlsplit(url)
    q = parse_qs(p.query)
    return {**os.environ, "PGHOST": p.hostname or "", "PGPORT": str(p.port or 5432),
            "PGUSER": unquote(p.username or ""), "PGPASSWORD": unquote(p.password or ""),
            "PGDATABASE": p.path.lstrip("/"), "PGSSLMODE": q.get("sslmode", ["require"])[0]}


def ejecutar(comando: list[str], url: str) -> None:
    """Corre una herramienta de PostgreSQL y, si falla, muestra su error sin la URL."""
    r = subprocess.run(comando, env=entorno_pg(url), capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"{Path(comando[0]).name} fallo:\n{r.stderr.strip()[-2000:]}")


def respaldar() -> dict:
    destino = CARPETA / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    destino.mkdir(parents=True, exist_ok=True)

    # 1. PostgreSQL (la conexion viaja en variables PG*, ver entorno_pg).
    dump = destino / "postgres.dump"
    ejecutar([herramienta("pg_dump"), "--format=custom", "--no-owner", "--file", str(dump)],
             os.environ["DATABASE_URL_ADMIN"])

    # 2. Neo4j
    grafo = exportar(destino / "grafo.json")

    manifiesto = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "postgres": {"archivo": dump.name, "bytes": dump.stat().st_size,
                     "herramienta": herramienta("pg_dump")},
        "neo4j": {"archivo": "grafo.json", "bytes": (destino / "grafo.json").stat().st_size,
                  "nodos": grafo["nodos"], "relaciones": grafo["relaciones"]},
    }
    (destino / "manifiesto.json").write_text(json.dumps(manifiesto, indent=2), encoding="utf-8")
    return {"carpeta": str(destino), **manifiesto}


if __name__ == "__main__":
    r = respaldar()
    cerrar()
    print(f"Respaldo en {r['carpeta']}")
    print(f"  postgres.dump  {r['postgres']['bytes']:>10,} bytes")
    print(f"  grafo.json     {r['neo4j']['bytes']:>10,} bytes  "
          f"({r['neo4j']['nodos']} nodos, {r['neo4j']['relaciones']} relaciones)")
