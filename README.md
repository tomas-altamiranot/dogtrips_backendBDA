# DogTrips · Backend y bases de datos

API REST que consume la app móvil [`dogtrips_mobile`](https://github.com/tomas-altamiranot/dogtrips_mobile)
y entregable del proyecto final de **Bases de Datos Avanzadas**.

```
App Flutter (emulador)  ──HTTP/JSON──▶  Django + DRF (laptop :8000)  ──TLS──▶  PostgreSQL 18 · Neon
                                                       │
                                                       └──────────TLS──▶  MongoDB 8 · Atlas
```

## Estructura

| Carpeta | Qué contiene |
|---|---|
| `api/` | Proyecto Django. Toda la lógica está en `api/dogtrips/services.py` |
| `bd/postgres/` | `01_esquema.sql`, `02_roles_privilegios.sql`, `03_semilla.sql` y `aplicar.py`, que los ejecuta |
| `bd/pruebas/` | `doble_reserva.py`: prueba de concurrencia (debe dar un 201 y un 409) |

## Puesta en marcha

Requisitos: Python 3.13 con [uv](https://docs.astral.sh/uv/) y el cliente de PostgreSQL 18 (`psql`, `pg_dump`).

```powershell
uv sync                                    # instala dependencias
copy .env.example .env                     # y llena tus URIs (nunca se sube a Git)
uv run python bd/postgres/aplicar.py       # crea tablas, roles y datos en Neon
uv run python api/manage.py runserver 0.0.0.0:8000
```

`aplicar.py` genera contraseñas al azar para `dogtrips_api`, `dogtrips_admin` y `dogtrips_lector` y las
agrega al final del `.env` como `DATABASE_URL_API`, `DATABASE_URL_ADMINUI` y `DATABASE_URL_LECTOR`.
Para que el API corra con el usuario restringido, copia el valor de `DATABASE_URL_API` en `DATABASE_URL`.

Desde el emulador de Android el API está en `http://10.0.2.2:8000/api/`.

## Endpoints

| Método | Ruta | Auth | Qué hace |
|---|---|---|---|
| GET | `/api/salud/` | — | Comprueba la conexión a PostgreSQL |
| POST | `/api/duenos/` | — | Registra al dueño; devuelve su token **una sola vez** |
| GET/PATCH | `/api/duenos/yo/` | Token | Ver o cambiar el nombre |
| GET | `/api/paseadores/` | — | Paseadores activos |
| GET/POST | `/api/mascotas/` | Token | Listar / registrar mascotas |
| PUT/DELETE | `/api/mascotas/<id>/` | Token | Editar / borrar (409 si tiene paseos) |
| GET/POST | `/api/reservas/` | Token | Listar / reservar (409 si el horario está ocupado) |
| GET | `/api/reservas/<id>/` | Token | Detalle |
| POST | `/api/reservas/<id>/cancelar/` | Token | Cancelar (libera el horario) |

Autenticación: encabezado `Authorization: Token <token>`. En la base solo se guarda el SHA-256 del token.

## Concurrencia: cómo se evita la doble reserva

1. **En la aplicación:** `services.crear_reserva` abre una transacción y bloquea la fila del paseador con
   `SELECT … FOR UPDATE`. Dos reservas para el mismo paseador se forman en fila.
2. **En la base:** la restricción `reserva_sin_traslape` (`EXCLUDE USING gist`) rechaza dos reservas
   activas del mismo paseador con horarios traslapados, aunque se escriban fuera del API.

```powershell
uv run python bd/pruebas/doble_reserva.py   # → un HTTP 201 y un HTTP 409
```
