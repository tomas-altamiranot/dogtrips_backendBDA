"""Endpoints del API. Cada vista: valida la entrada, llama a services.py o al
ORM, y devuelve JSON. Ninguna tiene reglas de negocio propias.
"""

from django.db import connection
from django.db.models import Prefetch
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import al_grafo, services
from .errores import NoEncontrado
from .models import Mascota, Paseador, Reserva, ReservaMascota
from .serializers import (
    DuenoSerializer,
    MascotaSerializer,
    NuevaReservaSerializer,
    PaseadorSerializer,
    ReservaSerializer,
)


# --- Salud: para comprobar desde el emulador que el servidor responde -------
@api_view(["GET"])
@permission_classes([AllowAny])
def salud(request):
    with connection.cursor() as c:
        c.execute("SELECT version(), current_user, now()")
        version, usuario, ahora = c.fetchone()
    return Response({"ok": True, "postgres": version.split(",")[0], "usuario_bd": usuario, "hora": ahora})


# --- Duenos -----------------------------------------------------------------
@api_view(["POST"])
@permission_classes([AllowAny])
def registrar_dueno(request):
    dueno, token = services.registrar_dueno(request.data.get("nombre"))
    datos = DuenoSerializer(dueno).data
    datos["token"] = token  # unica vez que viaja el token en claro
    return Response(datos, status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH"])
def yo(request):
    dueno = request.user
    if request.method == "PATCH":
        s = DuenoSerializer(dueno, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        al_grafo.dueno(s.save())
    return Response(DuenoSerializer(dueno).data)


# --- Paseadores (publico: el mapa se ve aunque el dueno no se registre) -----
@api_view(["GET"])
@permission_classes([AllowAny])
def paseadores(request):
    qs = Paseador.objects.filter(activo=True).order_by("id")
    return Response(PaseadorSerializer(qs, many=True).data)


# --- Mascotas ---------------------------------------------------------------
@api_view(["GET", "POST"])
def mascotas(request):
    if request.method == "POST":
        s = MascotaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        al_grafo.perro(s.save(dueno=request.user))
        return Response(s.data, status=status.HTTP_201_CREATED)
    qs = Mascota.objects.filter(dueno=request.user).order_by("nombre")
    return Response(MascotaSerializer(qs, many=True).data)


@api_view(["PUT", "DELETE"])
def mascota(request, pk):
    if request.method == "DELETE":
        services.borrar_mascota(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
    m = Mascota.objects.filter(dueno=request.user, pk=pk).first()
    if m is None:
        raise NoEncontrado("Esa mascota no existe.")
    s = MascotaSerializer(m, data=request.data)
    s.is_valid(raise_exception=True)
    al_grafo.perro(s.save())
    return Response(s.data)


# --- Reservas ---------------------------------------------------------------
def _reservas_de(dueno):
    # select_related y Prefetch: 2 consultas en total en vez de 1 por reserva
    # (evita el problema "N+1").
    return (
        Reserva.objects.filter(dueno=dueno)
        .select_related("paseador")
        .prefetch_related(
            Prefetch("detalles", queryset=ReservaMascota.objects.select_related("mascota"))
        )
        .order_by("-inicio")
    )


@api_view(["GET", "POST"])
def reservas(request):
    if request.method == "POST":
        s = NuevaReservaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        r = services.crear_reserva(dueno=request.user, **s.validated_data)
        return Response(ReservaSerializer(_reservas_de(request.user).get(pk=r.pk)).data,
                        status=status.HTTP_201_CREATED)
    return Response(ReservaSerializer(_reservas_de(request.user), many=True).data)


@api_view(["GET"])
def reserva(request, pk):
    r = _reservas_de(request.user).filter(pk=pk).first()
    if r is None:
        raise NoEncontrado("Esa reserva no existe.")
    return Response(ReservaSerializer(r).data)


@api_view(["POST"])
def cancelar_reserva(request, pk):
    services.cancelar_reserva(request.user, pk)
    return Response(ReservaSerializer(_reservas_de(request.user).get(pk=pk)).data)
