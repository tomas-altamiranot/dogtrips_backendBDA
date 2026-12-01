"""Aplica bd/neo4j/01_esquema.cypher en AuraDB, sentencia por sentencia.

Uso:  uv run python bd/neo4j/aplicar.py
"""

import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parents[1] / "api"))

from grafo.conexion import cerrar, escribir, leer  # noqa: E402


def sentencias(archivo: Path) -> list[str]:
    sin_comentarios = "\n".join(
        linea for linea in archivo.read_text(encoding="utf-8").splitlines()
        if not linea.strip().startswith("//")
    )
    return [s.strip() for s in sin_comentarios.split(";") if s.strip()]


def main() -> None:
    for s in sentencias(AQUI / "01_esquema.cypher"):
        escribir(s)
        print("ok ·", s.split("\n")[0][:80])
    total = leer("SHOW CONSTRAINTS YIELD name RETURN count(*) AS n")[0]["n"]
    print(f"\nRestricciones en la base: {total}")
    cerrar()


if __name__ == "__main__":
    main()
