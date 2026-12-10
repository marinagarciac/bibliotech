"""Configuración común a todos los microservicios, leída de variables de entorno.

Como en las prácticas 3 y 4, nada sensible está escrito en el código: la clave
con la que se firman los tokens llega por la variable SECRET_KEY (en Docker
Compose sale del fichero .env).
"""

import os
import secrets
from dataclasses import dataclass

ALGORITHM = "HS256"

_VERDADEROS = {"1", "true", "yes", "si", "sí", "on"}
_FALSOS = {"0", "false", "no", "off", ""}


def leer_bool(nombre: str, por_defecto: bool) -> bool:
    valor = os.getenv(nombre)
    if valor is None:
        return por_defecto
    valor = valor.strip().lower()
    if valor in _VERDADEROS:
        return True
    if valor in _FALSOS:
        return False
    raise ValueError(f"La variable {nombre} debe ser true/false (valor recibido: '{valor}')")


def leer_entero_positivo(nombre: str, por_defecto: int) -> int:
    valor = os.getenv(nombre, str(por_defecto)).strip()
    if not valor.isdigit() or int(valor) <= 0:
        raise ValueError(f"La variable {nombre} debe ser un entero positivo (valor: '{valor}')")
    return int(valor)


def leer_float_positivo(nombre: str, por_defecto: float) -> float:
    valor = os.getenv(nombre, str(por_defecto)).strip()
    try:
        numero = float(valor)
    except ValueError:
        raise ValueError(f"La variable {nombre} debe ser un número (valor: '{valor}')") from None
    if numero <= 0:
        raise ValueError(f"La variable {nombre} debe ser positiva")
    return numero


@dataclass(frozen=True)
class Settings:
    app_version: str
    secret_key: str
    access_token_expire_minutes: int
    cargar_datos_ejemplo: bool
    # Direcciones internas de cada microservicio (en Docker, el nombre del servicio)
    auth_url: str
    catalogo_url: str
    prestamos_url: str
    notificaciones_url: str
    timeout_servicios: float

    @classmethod
    def desde_entorno(cls) -> "Settings":
        return cls(
            app_version=os.getenv("APP_VERSION", "1.0.0").strip(),
            # Si no hay SECRET_KEY se genera una al azar. Sirve para probar un
            # servicio suelto, pero en Compose TODOS deben compartir la misma.
            secret_key=os.getenv("SECRET_KEY", "").strip() or secrets.token_hex(32),
            access_token_expire_minutes=leer_entero_positivo("ACCESS_TOKEN_EXPIRE_MINUTES", 30),
            cargar_datos_ejemplo=leer_bool("CARGAR_DATOS_EJEMPLO", True),
            auth_url=os.getenv("AUTH_URL", "http://localhost:8001").rstrip("/"),
            catalogo_url=os.getenv("CATALOGO_URL", "http://localhost:8002").rstrip("/"),
            prestamos_url=os.getenv("PRESTAMOS_URL", "http://localhost:8003").rstrip("/"),
            notificaciones_url=os.getenv("NOTIFICACIONES_URL", "http://localhost:8004").rstrip("/"),
            timeout_servicios=leer_float_positivo("TIMEOUT_SERVICIOS", 3.0),
        )


settings = Settings.desde_entorno()
