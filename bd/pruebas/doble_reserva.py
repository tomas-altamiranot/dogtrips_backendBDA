"""Prueba de concurrencia: dos duenos intentan reservar al MISMO paseador, a la
MISMA hora, en el mismo instante.

Resultado esperado: una peticion recibe 201 (creada) y la otra 409 (conflicto).
Nunca dos 201: eso seria una doble reserva.

Uso (con el API corriendo):
    uv run python bd/pruebas/doble_reserva.py [http://127.0.0.1:8000]
"""

import sys
import threading
from datetime import datetime, timedelta, timezone

import requests

API = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/") + "/api"


def preparar_dueno(nombre):
    """Registra un dueno con un perro y devuelve (token, id_del_perro)."""
    r = requests.post(f"{API}/duenos/", json={"nombre": nombre}, timeout=30)
    r.raise_for_status()
    token = r.json()["token"]
    h = {"Authorization": f"Token {token}"}
    perro = requests.post(
        f"{API}/mascotas/",
        json={"nombre": f"Perro de {nombre}", "raza": "Mestizo", "tamano": "mediano", "edad_meses": 24},
        headers=h,
        timeout=30,
    )
    perro.raise_for_status()
    return token, perro.json()["id"]


def main():
    paseador_id = requests.get(f"{API}/paseadores/", timeout=30).json()[0]["id"]
    # Una hora "rara" en el futuro para no chocar con datos de la demo.
    inicio = (datetime.now(timezone.utc) + timedelta(days=30)).replace(minute=0, second=0, microsecond=0)

    duenos = [preparar_dueno("Concurrente A"), preparar_dueno("Concurrente B")]
    resultados = {}
    salida = threading.Barrier(len(duenos))  # todos arrancan juntos

    def reservar(i, token, perro_id):
        cuerpo = {
            "paseador_id": paseador_id,
            "inicio": inicio.isoformat(),
            "duracion_min": 60,
            "mascota_ids": [perro_id],
        }
        salida.wait()
        r = requests.post(f"{API}/reservas/", json=cuerpo, headers={"Authorization": f"Token {token}"}, timeout=30)
        resultados[i] = (r.status_code, r.json())

    hilos = [threading.Thread(target=reservar, args=(i, t, p)) for i, (t, p) in enumerate(duenos)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    print(f"Paseador {paseador_id}, inicio {inicio:%Y-%m-%d %H:%M} UTC\n")
    for i, (codigo, cuerpo) in sorted(resultados.items()):
        detalle = cuerpo.get("detalle") or f"reserva #{cuerpo.get('id')} creada, costo ${cuerpo.get('costo')}"
        print(f"  Dueno {'AB'[i]}: HTTP {codigo} -> {detalle}")

    codigos = sorted(c for c, _ in resultados.values())
    print("\nOK: solo una reserva entro." if codigos == [201, 409] else f"\nREVISAR: codigos {codigos}")


if __name__ == "__main__":
    main()
