"""Demostracion de concurrencia en Neo4j: la "actualizacion perdida".

Escenario: al terminar el dia, 20 duenos califican al mismo paseador al mismo
tiempo. Cada calificacion suma 1 al contador de calificaciones del paseador.

  - Forma INGENUA (mal): se lee el contador en una transaccion y se escribe el
    nuevo valor en OTRA. Dos hilos leen 7 al mismo tiempo, los dos escriben 8,
    y una calificacion se pierde. Es como dos cajeros que cuentan el mismo
    billete.
  - Forma CORRECTA: la lectura y la escritura van en la MISMA transaccion
    (SET w.x = w.x + 1). Neo4j toma un candado de escritura sobre el nodo: el
    segundo hilo espera a que el primero termine y suma sobre el valor nuevo.
    No se pierde ninguna.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from .conexion import escribir, leer

PROPIEDAD = "demoCalificaciones"


def _leer_contador(paseador: str) -> int:
    return leer(f"MATCH (w:Walker {{id: $id}}) RETURN coalesce(w.{PROPIEDAD}, 0) AS n",
                id=paseador)[0]["n"]


def _ingenuo(paseador: str, salida: Barrier) -> None:
    valor = _leer_contador(paseador)          # transaccion 1: leer
    salida.wait()                             # todos leyeron: ahora escriben
    escribir(f"MATCH (w:Walker {{id: $id}}) SET w.{PROPIEDAD} = $v",
             id=paseador, v=valor + 1)        # transaccion 2: escribir


def _en_transaccion(paseador: str, salida: Barrier) -> None:
    salida.wait()
    escribir(f"MATCH (w:Walker {{id: $id}}) SET w.{PROPIEDAD} = coalesce(w.{PROPIEDAD}, 0) + 1",
             id=paseador)                     # leer y escribir: UNA transaccion


def probar(paseador: str = "wlk-1", hilos: int = 20) -> dict:
    """Corre las dos formas con `hilos` calificaciones simultaneas."""
    resultado = {"calificaciones enviadas": hilos}
    for nombre, funcion in [("forma ingenua", _ingenuo), ("con transacción", _en_transaccion)]:
        escribir(f"MATCH (w:Walker {{id: $id}}) SET w.{PROPIEDAD} = 0", id=paseador)
        salida = Barrier(hilos)
        with ThreadPoolExecutor(max_workers=hilos) as pool:
            for f in [pool.submit(funcion, paseador, salida) for _ in range(hilos)]:
                f.result()
        resultado[nombre] = _leer_contador(paseador)
    escribir(f"MATCH (w:Walker {{id: $id}}) REMOVE w.{PROPIEDAD}", id=paseador)
    return resultado
