"""Configuracion de Django para el API de DogTrips.

Los secretos (URIs de las bases, llave de Django) NO estan en el codigo: se
leen del archivo .env de la raiz del repositorio, que nunca se sube a Git.
"""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # .../api
load_dotenv(BASE_DIR.parent / ".env")

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.getenv("DJANGO_DEBUG", "0") == "1"

# 10.0.2.2 es como el emulador de Android llama a la laptop que lo corre.
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "10.0.2.2"]

# Solo lo indispensable. No se usa django.contrib.auth: el dueno se identifica
# con un token propio (ver dogtrips/autenticacion.py), asi todas las tablas del
# sistema estan escritas a mano en bd/postgres/01_esquema.sql.
INSTALLED_APPS = [
    "rest_framework",
    "dogtrips",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# PostgreSQL en Neon. ssl_require: la conexion viaja cifrada por internet.
# conn_health_checks: Neon "duerme" la base cuando no se usa; Django revisa que
# la conexion siga viva antes de reutilizarla.
DATABASES = {
    "default": dj_database_url.config(
        env="DATABASE_URL",
        conn_max_age=60,
        conn_health_checks=True,
        ssl_require=True,
    )
}

LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Merida"
USE_I18N = False
USE_TZ = True

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["dogtrips.autenticacion.TokenDueno"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    # Sin django.contrib.auth no existe AnonymousUser: un visitante sin token
    # queda como None.
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    # Montos como numero (120.0) y no como texto ("120.00"): Dart los lee directo.
    "COERCE_DECIMAL_TO_STRING": False,
    "EXCEPTION_HANDLER": "dogtrips.errores.manejar_error",
}
