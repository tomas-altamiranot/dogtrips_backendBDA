"""Traduccion entre objetos de Python y JSON (serializacion).

Los nombres de los campos van en snake_case, los mismos que la app ya usa en
SQLite, para que el modelo de Dart lea el JSON sin traducir nombres.
"""

from rest_framework import serializers

from .models import TAMANOS, Dueno, Mascota, Paseador, Reserva


class DuenoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Dueno
        fields = ["id", "nombre", "creado_en"]
        read_only_fields = ["id", "creado_en"]


class PaseadorSerializer(serializers.ModelSerializer):
    latitud = serializers.FloatField()
    longitud = serializers.FloatField()

    class Meta:
        model = Paseador
        fields = [
            "id", "nombre", "zona", "latitud", "longitud", "calificacion",
            "paseos_hechos", "tarifa_hora", "experiencia_meses", "verificado",
            "habilidades",
        ]


class MascotaSerializer(serializers.ModelSerializer):
    tamano = serializers.ChoiceField(choices=TAMANOS)
    edad_meses = serializers.IntegerField(min_value=0, max_value=360)

    class Meta:
        model = Mascota
        fields = ["id", "nombre", "raza", "tamano", "edad_meses", "notas"]
        read_only_fields = ["id"]


class NuevaReservaSerializer(serializers.Serializer):
    """Lo que manda la app al reservar. El costo NO viene aqui: lo calcula el
    servidor."""

    paseador_id = serializers.IntegerField()
    inicio = serializers.DateTimeField()
    duracion_min = serializers.IntegerField()
    mascota_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)
    instrucciones = serializers.CharField(required=False, allow_blank=True, default="")


class ReservaSerializer(serializers.ModelSerializer):
    paseador_id = serializers.IntegerField(read_only=True)
    paseador_nombre = serializers.CharField(source="paseador.nombre", read_only=True)
    mascotas = serializers.SerializerMethodField()

    class Meta:
        model = Reserva
        fields = [
            "id", "paseador_id", "paseador_nombre", "inicio", "duracion_min", "fin",
            "instrucciones", "estado", "costo", "creado_en", "mascotas",
        ]

    def get_mascotas(self, reserva):
        return [
            {"mascota_id": d.mascota_id, "nombre": d.mascota.nombre, "costo_perro": float(d.costo_perro)}
            for d in reserva.detalles.all()
        ]
