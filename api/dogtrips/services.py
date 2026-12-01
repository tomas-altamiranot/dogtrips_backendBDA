"""Reglas de negocio y transacciones.

Aqui esta TODO lo que cambia datos de mas de una tabla a la vez. Las vistas
(views.py) solo traducen HTTP <-> Python y llaman a estas funciones; asi la
logica se puede leer, probar y defender sin pensar en peticiones.
"""

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import al_grafo, tarifa
from .autenticacion import nuevo_token
from .errores import Conflicto, ErrorDeNegocio, NoEncontrado
from .models import ESTADOS_ACTIVOS, Dueno, Mascota, Paseador, Reserva, ReservaMascota

# Codigo de error de PostgreSQL para "se violo una restriccion EXCLUDE".
EXCLUSION_VIOLATION = "23P01"


# ---------------------------------------------------------------------------
# Duenos
# ---------------------------------------------------------------------------
def registrar_dueno(nombre):
    """Crea al dueno y devuelve (dueno, token). El token en claro solo existe
    en esta respuesta: en la base queda su hash."""
    nombre = (nombre or "").strip()
    if not nombre:
        raise ErrorDeNegocio("El nombre es obligatorio.")
    token, token_hash = nuevo_token()
    dueno = Dueno.objects.create(nombre=nombre[:80], token_hash=token_hash)
    al_grafo.dueno(dueno)
    return dueno, token


# ---------------------------------------------------------------------------
# Mascotas
# ---------------------------------------------------------------------------
def borrar_mascota(dueno, mascota_id):
    mascota = Mascota.objects.filter(dueno=dueno, pk=mascota_id).first()
    if mascota is None:
        raise NoEncontrado("Esa mascota no existe.")
    if ReservaMascota.objects.filter(mascota=mascota).exists():
        # La llave foranea (ON DELETE RESTRICT) tambien lo impediria; se revisa
        # antes para dar un mensaje entendible en vez de un error de la base.
        raise Conflicto(f"{mascota.nombre} tiene paseos registrados y no se puede borrar.")
    pk = mascota.pk
    mascota.delete()
    al_grafo.perro_borrado(pk)


# ---------------------------------------------------------------------------
# Reservas
# ---------------------------------------------------------------------------
def crear_reserva(dueno, paseador_id, inicio, duracion_min, mascota_ids, instrucciones=""):
    """Crea una reserva con sus perros en UNA transaccion.

    Si cualquier paso falla, no queda nada a medias: ni una reserva sin perros
    ni perros apuntando a una reserva que no existe.

    Concurrencia, en dos capas:
      1. SELECT ... FOR UPDATE sobre el paseador: dos reservas para el mismo
         paseador se forman en fila; la segunda espera a que la primera
         termine y entonces ya la ve al revisar el horario.
      2. La restriccion EXCLUDE de la tabla reserva: aunque alguien escribiera
         directo en la base sin pasar por aqui, PostgreSQL rechaza el traslape.
    """
    if duracion_min not in tarifa.DURACIONES_PERMITIDAS:
        raise ErrorDeNegocio("La duracion debe ser de 30, 60 o 90 minutos.")
    if inicio <= timezone.now():
        raise ErrorDeNegocio("No se puede reservar en el pasado.")
    ids = list(dict.fromkeys(mascota_ids or []))  # sin repetidos, en orden
    if not ids:
        raise ErrorDeNegocio("Elige al menos un perro.")
    fin = inicio + timedelta(minutes=duracion_min)

    try:
        with transaction.atomic():
            paseador = Paseador.objects.select_for_update().filter(pk=paseador_id, activo=True).first()
            if paseador is None:
                raise NoEncontrado("Ese paseador no existe o ya no esta activo.")

            mascotas = list(Mascota.objects.filter(dueno=dueno, pk__in=ids))
            if len(mascotas) != len(ids):
                raise ErrorDeNegocio("Alguno de los perros no es tuyo o no existe.")

            # Dos intervalos se traslapan si cada uno empieza antes de que el
            # otro termine.
            choque = Reserva.objects.filter(
                estado__in=ESTADOS_ACTIVOS, inicio__lt=fin, fin__gt=inicio
            )
            if choque.filter(paseador=paseador).exists():
                raise Conflicto(f"{paseador.nombre} ya tiene un paseo en ese horario.")
            if choque.filter(detalles__mascota__in=mascotas).exists():
                raise Conflicto("Uno de tus perros ya tiene un paseo en ese horario.")

            ordenadas = sorted(
                mascotas, key=lambda m: tarifa.FACTOR_TAMANO[m.tamano], reverse=True
            )
            tamanos = [m.tamano for m in ordenadas]
            costos = tarifa.costo_por_perro(paseador.tarifa_hora, tamanos, duracion_min)

            reserva = Reserva.objects.create(
                dueno=dueno,
                paseador=paseador,
                inicio=inicio,
                duracion_min=duracion_min,
                fin=fin,
                instrucciones=(instrucciones or "").strip(),
                estado="confirmada",  # se confirma sola: no existe la app del paseador
                costo=tarifa.calcular_costo(paseador.tarifa_hora, tamanos, duracion_min),
            )
            ReservaMascota.objects.bulk_create(
                ReservaMascota(reserva=reserva, mascota=m, costo_perro=c)
                for m, c in zip(ordenadas, costos)
            )
            # Se programa la copia al grafo; solo corre si este bloque hace commit.
            al_grafo.paseo(reserva, [m.pk for m in ordenadas])
    except IntegrityError as e:
        # Capa 2: la base detecto el traslape (por ejemplo, otra reserva que
        # entro por fuera del API en ese mismo instante).
        if getattr(e.__cause__, "sqlstate", None) == EXCLUSION_VIOLATION:
            raise Conflicto("Ese horario se acaba de ocupar. Elige otro.") from e
        raise
    return reserva


def cancelar_reserva(dueno, reserva_id):
    with transaction.atomic():
        # FOR UPDATE: si el dueno toca "Cancelar" dos veces, o lo cancela a la
        # vez desde Streamlit, la segunda operacion espera y ve el estado nuevo.
        reserva = Reserva.objects.select_for_update().filter(dueno=dueno, pk=reserva_id).first()
        if reserva is None:
            raise NoEncontrado("Esa reserva no existe.")
        if reserva.estado not in ESTADOS_ACTIVOS:
            raise Conflicto("Esa reserva ya no esta activa.")
        if reserva.inicio <= timezone.now():
            raise Conflicto("El paseo ya empezo y no se puede cancelar.")
        reserva.estado = "cancelada"
        reserva.version += 1
        reserva.save(update_fields=["estado", "version"])
        al_grafo.paseo(reserva, reserva.detalles.values_list("mascota_id", flat=True))
    return reserva
