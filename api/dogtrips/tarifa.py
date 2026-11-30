"""La regla de negocio de la tarifa. Es la misma formula que la app calcula en
lib/modelos/reserva.dart; aqui se repite porque el servidor NO confia en el
precio que manda el telefono: lo recalcula y ese es el que se guarda.

Origen (documento de requerimientos de 5.o semestre): la tarifa depende de la
duracion del paseo, el numero de mascotas y la complexion de cada una.

    costo de un perro = tarifa_hora x (minutos / 60) x factor_tamano x 0.9^i

i = 0 para el perro mas grande, 1 para el siguiente... (descuento compuesto
por perro adicional). Se usa Decimal y no float porque es dinero.
"""

from decimal import ROUND_HALF_UP, Decimal

FACTOR_TAMANO = {
    "pequeno": Decimal("1.00"),
    "mediano": Decimal("1.15"),
    "grande": Decimal("1.30"),
}
FACTOR_PERRO_ADICIONAL = Decimal("0.9")
DURACIONES_PERMITIDAS = (30, 60, 90)

CENTAVO = Decimal("0.01")
PESO = Decimal("1")


def ordenar_por_tamano(tamanos):
    """Del mas grande al mas chico: el mas grande paga completo. Asi el precio
    no depende del orden en que el dueno eligio a sus perros."""
    return sorted(tamanos, key=lambda t: FACTOR_TAMANO[t], reverse=True)


def _costos_exactos(tarifa_hora, tamanos, duracion_min):
    horas = Decimal(duracion_min) / Decimal(60)
    return [
        Decimal(tarifa_hora) * horas * FACTOR_TAMANO[t] * FACTOR_PERRO_ADICIONAL**i
        for i, t in enumerate(ordenar_por_tamano(tamanos))
    ]


def costo_por_perro(tarifa_hora, tamanos, duracion_min):
    """Lo que paga cada perro, a centavos, en el orden de ordenar_por_tamano().
    Se guarda en reserva_mascota como desglose."""
    return [c.quantize(CENTAVO, ROUND_HALF_UP) for c in _costos_exactos(tarifa_hora, tamanos, duracion_min)]


def calcular_costo(tarifa_hora, tamanos, duracion_min):
    """Total redondeado a pesos enteros. Se suma SIN redondear cada perro y se
    redondea al final, igual que calcularCosto() en Dart, para que el telefono y
    el servidor den exactamente el mismo numero."""
    total = sum(_costos_exactos(tarifa_hora, tamanos, duracion_min), Decimal(0))
    return total.quantize(PESO, ROUND_HALF_UP)
