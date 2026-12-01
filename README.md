# DogTrips · Backend y bases de datos

Backend de **DogTrips** (plataforma de paseo de perros en Mérida) y entregable del proyecto
final de **Bases de Datos Avanzadas**. Usa dos bases que comparten las mismas entidades:

```
App Flutter ──HTTP/JSON──▶ API Django + DRF ──TLS──▶ PostgreSQL 18 · Neon     (fuente de verdad)
                                   │                        │
Streamlit (admin) ─────────────────┤                        │ mismos ids: own-5, dog-7, wlk-1, res-12
                                   └──── después del commit ─▶ Neo4j 5 · AuraDB  (relaciones)
```

| Base | Qué guarda | Por qué ahí |
|---|---|---|
| **PostgreSQL** (Neon) | dueños, perros, paseadores, reservas, costos, tokens, usuarios y roles | Transacciones, restricciones y la garantía de que no haya dos reservas encimadas |
| **Neo4j** (AuraDB) | las **mismas** entidades + rasgos, habilidades, colonias, referidos, calificaciones e incidentes | Recomendar paseador por la red de vecinos, armar grupos compatibles (cliques), explicar con caminos |

Cada cambio que se confirma en Postgres se copia al grafo **después del commit**
(`transaction.on_commit`). Si Neo4j no responde, la reserva no se pierde: **Reconciliar**
vuelve a copiar todo con `MERGE`, sin duplicar.

## Estructura

| Ruta | Qué contiene |
|---|---|
| `api/` | Proyecto Django. Lógica y transacciones en `api/dogtrips/services.py` |
| `api/dogtrips/al_grafo.py` | Programa la copia al grafo después de cada commit |
| `api/grafo/` | Capa de Neo4j: conexión, las 5 consultas, sincronización, concurrencia y respaldo |
| `admin_ui/app.py` | Interfaz de administración (Streamlit) para las dos bases |
| `bd/postgres/` | `01_esquema.sql`, `02_roles_privilegios.sql`, `03_semilla.sql`, `04_consultas.sql`, `aplicar.py` |
| `bd/neo4j/` | `01_esquema.cypher` (restricciones e índices), `02_consultas.cypher` (PROFILE), `aplicar.py` |
| `bd/semilla_compartida.py` | Llena las dos bases con los mismos datos |
| `bd/respaldo/` | `respaldar.py` y `restaurar.py` (las dos bases a la vez) |
| `bd/pruebas/doble_reserva.py` | Prueba de concurrencia por el API (un 201 y un 409) |

## Puesta en marcha

Requisitos: Python 3.13 con [uv](https://docs.astral.sh/uv/) y el cliente de PostgreSQL 18.

```powershell
uv sync
copy .env.example .env                      # llena Neon y AuraDB (nunca se sube a Git)
uv run python bd/postgres/aplicar.py        # tablas, roles y paseadores en Neon
uv run python bd/neo4j/aplicar.py           # restricciones e índices en AuraDB
uv run python bd/semilla_compartida.py      # mismos datos en las dos bases
uv run python api/manage.py runserver 0.0.0.0:8000
uv run streamlit run admin_ui/app.py        # administración (entra con dogtrips_admin o dogtrips_lector)
```

## Endpoints del API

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

## Concurrencia

- **PostgreSQL:** `SELECT … FOR UPDATE` sobre el paseador al reservar, y la restricción
  `reserva_sin_traslape` (`EXCLUDE USING gist`) que rechaza horarios encimados aunque se
  escriban fuera del API. Prueba: `uv run python bd/pruebas/doble_reserva.py` → 201 y 409.
- **Neo4j:** restricciones de unicidad (dos `MERGE` simultáneos no duplican) y escrituras que
  leen y actualizan en la misma transacción. Demostración en Streamlit (Concurrencia): 20
  calificaciones simultáneas; leer y escribir en transacciones separadas pierde 19, en una sola
  no pierde ninguna.

## Respaldo

```powershell
uv run python bd/respaldo/respaldar.py            # respaldos/<fecha>/postgres.dump + grafo.json
uv run python bd/respaldo/restaurar.py            # restaura Postgres en una base aparte y compara
uv run python bd/respaldo/restaurar.py --grafo    # además reemplaza el grafo por el del respaldo
```
