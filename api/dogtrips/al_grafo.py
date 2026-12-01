"""Avisa al grafo (Neo4j) de cada cambio que ya quedo guardado en PostgreSQL.

Se usa transaction.on_commit: la copia al grafo se programa para DESPUES de que
Postgres confirma. Si la transaccion se deshace (por ejemplo, la reserva choco
con otra y respondio 409), on_commit nunca corre y el grafo no recibe nada.
Asi el grafo jamas tiene algo que Postgres no tenga.

La copia corre en un hilo aparte: el dueno no espera a que Neo4j conteste para
ver su reserva confirmada. Si Neo4j falla, se anota en el log y la siguiente
reconciliacion (Streamlit o bd/semilla_compartida.py) lo corrige.
"""

import threading

from django.db import transaction

from grafo import sincronizar as sinc


def _despues_del_commit(funcion, *args):
    transaction.on_commit(
        lambda: threading.Thread(target=funcion, args=args, daemon=True).start()
    )


def dueno(d):
    _despues_del_commit(sinc.dueno, d.pk, d.nombre)


def perro(m):
    _despues_del_commit(sinc.perro, m.pk, m.dueno_id, m.nombre, m.raza, m.tamano, m.edad_meses)


def perro_borrado(pk):
    _despues_del_commit(sinc.borrar_perro, pk)


def paseo(r, mascotas_pk):
    _despues_del_commit(sinc.paseo, r.pk, r.paseador_id, r.inicio.isoformat(),
                        r.duracion_min, r.estado, float(r.costo), list(mascotas_pk))
