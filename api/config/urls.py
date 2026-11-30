from django.urls import path

from dogtrips import views

urlpatterns = [
    path("api/salud/", views.salud),
    path("api/duenos/", views.registrar_dueno),
    path("api/duenos/yo/", views.yo),
    path("api/paseadores/", views.paseadores),
    path("api/mascotas/", views.mascotas),
    path("api/mascotas/<int:pk>/", views.mascota),
    path("api/reservas/", views.reservas),
    path("api/reservas/<int:pk>/", views.reserva),
    path("api/reservas/<int:pk>/cancelar/", views.cancelar_reserva),
]
