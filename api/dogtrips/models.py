"""Modelos de Django sobre las tablas de PostgreSQL.

managed = False: Django NO crea ni modifica estas tablas. Las crea el script
bd/postgres/01_esquema.sql, que es la fuente de verdad del diseno (ahi viven
las restricciones CHECK y la de anti-doble-reserva, que el ORM no sabe
expresar). Estas clases solo le dicen a Django como leer y escribir en ellas.
"""

from django.db import models

TAMANOS = ["pequeno", "mediano", "grande"]
ESTADOS_ACTIVOS = ["pendiente", "confirmada"]


class Dueno(models.Model):
    nombre = models.CharField(max_length=80)
    token_hash = models.CharField(max_length=64, unique=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "dueno"

    # DRF pregunta request.user.is_authenticated para saber si dejar pasar.
    # Si existe un Dueno en la peticion, es porque su token fue valido.
    @property
    def is_authenticated(self):
        return True


class Paseador(models.Model):
    nombre = models.CharField(max_length=80)
    zona = models.CharField(max_length=60)
    latitud = models.DecimalField(max_digits=9, decimal_places=6)
    longitud = models.DecimalField(max_digits=9, decimal_places=6)
    calificacion = models.DecimalField(max_digits=2, decimal_places=1)
    paseos_hechos = models.IntegerField()
    tarifa_hora = models.DecimalField(max_digits=8, decimal_places=2)
    experiencia_meses = models.IntegerField()
    verificado = models.BooleanField()
    habilidades = models.JSONField(default=list)
    activo = models.BooleanField(default=True)

    class Meta:
        managed = False
        db_table = "paseador"


class Mascota(models.Model):
    dueno = models.ForeignKey(Dueno, on_delete=models.CASCADE, related_name="mascotas")
    nombre = models.CharField(max_length=40)
    raza = models.CharField(max_length=60)
    tamano = models.CharField(max_length=10)
    edad_meses = models.IntegerField()
    notas = models.TextField(default="", blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "mascota"


class Reserva(models.Model):
    dueno = models.ForeignKey(Dueno, on_delete=models.CASCADE, related_name="reservas")
    paseador = models.ForeignKey(Paseador, on_delete=models.RESTRICT, related_name="reservas")
    inicio = models.DateTimeField()
    duracion_min = models.SmallIntegerField()
    fin = models.DateTimeField()
    instrucciones = models.TextField(default="", blank=True)
    estado = models.CharField(max_length=12, default="confirmada")
    costo = models.DecimalField(max_digits=10, decimal_places=2)
    creado_en = models.DateTimeField(auto_now_add=True)
    version = models.IntegerField(default=1)

    class Meta:
        managed = False
        db_table = "reserva"


class ReservaMascota(models.Model):
    # Llave primaria compuesta (reserva_id, mascota_id), igual que en el .sql.
    pk = models.CompositePrimaryKey("reserva_id", "mascota_id")
    reserva = models.ForeignKey(Reserva, on_delete=models.CASCADE, related_name="detalles")
    mascota = models.ForeignKey(Mascota, on_delete=models.RESTRICT, related_name="+")
    costo_perro = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        managed = False
        db_table = "reserva_mascota"
