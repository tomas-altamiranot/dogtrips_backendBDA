"""Como sabe el API quien hace la peticion.

Al registrarse, el dueno recibe un token al azar (64 caracteres hex). La app lo
manda en cada peticion:   Authorization: Token 3f9a...

En la base NO se guarda el token, solo su huella SHA-256. Es la misma idea que
el PIN en el telefono: quien lea la tabla dueno no obtiene tokens validos.
"""

import hashlib
import secrets

from rest_framework import authentication, exceptions

from .models import Dueno


def nuevo_token():
    """Devuelve (token_en_claro, hash). El claro se entrega UNA vez al dueno."""
    token = secrets.token_hex(32)
    return token, huella(token)


def huella(token):
    return hashlib.sha256(token.encode()).hexdigest()


class TokenDueno(authentication.BaseAuthentication):
    palabra = "Token"

    def authenticate(self, request):
        encabezado = request.headers.get("Authorization", "")
        partes = encabezado.split()
        if len(partes) != 2 or partes[0] != self.palabra:
            return None  # sin token: DRF decide segun los permisos de la vista
        try:
            dueno = Dueno.objects.get(token_hash=huella(partes[1]))
        except Dueno.DoesNotExist:
            raise exceptions.AuthenticationFailed("Token invalido.")
        return (dueno, None)

    def authenticate_header(self, request):
        # Hace que DRF responda 401 (no 403) cuando falta el token.
        return self.palabra
