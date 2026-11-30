"""Corre los scripts de PostgreSQL contra Neon, en orden, leyendo el .env.

    uv run python bd/postgres/aplicar.py            # 01, 02 y 03
    uv run python bd/postgres/aplicar.py 02         # solo los que empiecen con 02

Las contrasenas de los usuarios dogtrips_api / _admin / _lector se generan al
azar la primera vez y se agregan al final del .env (nunca se imprimen). Tambien
se agregan las URIs listas para usar: DATABASE_URL_API, _ADMINUI y _LECTOR.
"""

import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
CARPETA = Path(__file__).resolve().parent
ENV = RAIZ / ".env"
USUARIOS = {"api": "dogtrips_api", "admin": "dogtrips_admin", "lector": "dogtrips_lector"}


def buscar_psql():
    for version in ("18", "17"):
        ruta = Path(rf"C:\Program Files\PostgreSQL\{version}\bin\psql.exe")
        if ruta.exists():
            return str(ruta)
    return shutil.which("psql") or sys.exit("No encontre psql. Instala el cliente de PostgreSQL.")


def uri_con_usuario(uri_admin, usuario, contrasena):
    p = urlsplit(uri_admin)
    host = p.netloc.split("@", 1)[1]
    return urlunsplit(p._replace(netloc=f"{usuario}:{quote(contrasena, safe='')}@{host}"))


def asegurar_contrasenas():
    """Si faltan en el .env, las genera y las agrega (sin mostrarlas)."""
    nuevas = []
    for clave, usuario in USUARIOS.items():
        var = f"PG_PASS_{clave.upper()}"
        if not os.getenv(var):
            pw = secrets.token_urlsafe(24)
            os.environ[var] = pw
            nuevas.append(f"{var}={pw}")
            sufijo = "ADMINUI" if clave == "admin" else clave.upper()
            uri = uri_con_usuario(os.environ["DATABASE_URL_ADMIN"], usuario, pw)
            nuevas.append(f"DATABASE_URL_{sufijo}={uri}")
    if nuevas:
        with ENV.open("a", encoding="utf-8") as f:
            f.write("\n# --- Usuarios de PostgreSQL (generados por bd/postgres/aplicar.py) ---\n")
            f.write("\n".join(nuevas) + "\n")
        print(f"Se agregaron {len(nuevas) // 2} contrasenas nuevas al .env")


def main():
    load_dotenv(ENV)
    filtro = sys.argv[1:] or ["01", "02", "03"]
    scripts = sorted(p for p in CARPETA.glob("*.sql") if p.name[:2] in filtro)
    psql = buscar_psql()
    for script in scripts:
        cmd = [psql, os.environ["DATABASE_URL_ADMIN"], "-v", "ON_ERROR_STOP=1", "-q", "-f", str(script)]
        if script.name.startswith("02"):
            asegurar_contrasenas()
            for clave in USUARIOS:
                cmd[2:2] = ["-v", f"pass_{clave}={os.environ[f'PG_PASS_{clave.upper()}']}"]
        print(f"\n=== {script.name} ===", flush=True)
        r = subprocess.run(cmd)
        if r.returncode != 0:
            sys.exit(f"Fallo {script.name} (codigo {r.returncode}).")
    print("\nListo.")


if __name__ == "__main__":
    main()
