"""Errores de negocio y como se convierten en respuestas HTTP.

Las reglas viven en services.py y lanzan estas excepciones; las vistas no
tienen try/except. Este manejador las traduce a JSON con un codigo HTTP claro,
que la app muestra tal cual al usuario:  {"detalle": "Ese horario ya..."}
"""

from rest_framework.response import Response
from rest_framework.views import exception_handler


class ErrorDeNegocio(Exception):
    estado_http = 400

    def __init__(self, mensaje):
        super().__init__(mensaje)
        self.mensaje = mensaje


class NoEncontrado(ErrorDeNegocio):
    estado_http = 404


class Conflicto(ErrorDeNegocio):
    """La peticion es valida pero choca con el estado actual de los datos
    (horario ocupado, reserva ya cancelada...)."""

    estado_http = 409


def manejar_error(exc, context):
    if isinstance(exc, ErrorDeNegocio):
        return Response({"detalle": exc.mensaje}, status=exc.estado_http)
    respuesta = exception_handler(exc, context)
    if respuesta is not None and isinstance(respuesta.data, dict) and "detail" in respuesta.data:
        respuesta.data = {"detalle": str(respuesta.data["detail"])}
    return respuesta
