"""Cliente HTTP para que un microservicio llame a otro.

Envuelve httpx con un timeout corto y convierte los fallos de red en
ServicioNoDisponibleError, que la API traduce a 503. En los tests se puede
sustituir la conexión real por el TestClient del otro servicio (ver
ClienteServicio.sustituir).
"""

from __future__ import annotations

import httpx

from dominio.errores import ConflictoError, NoEncontradoError, ServicioNoDisponibleError

from .config import settings
from .seguridad import token_servicio


class ClienteServicio:
    # base_url -> cliente httpx alternativo (solo se usa en las pruebas)
    _sustitutos: dict[str, httpx.Client] = {}

    def __init__(self, nombre_destino: str, base_url: str, origen: str) -> None:
        self.nombre_destino = nombre_destino
        self.base_url = base_url
        self.origen = origen

    @classmethod
    def sustituir(cls, base_url: str, cliente: httpx.Client | None) -> None:
        if cliente is None:
            cls._sustitutos.pop(base_url, None)
        else:
            cls._sustitutos[base_url] = cliente

    def peticion(self, metodo: str, ruta: str, **kwargs) -> httpx.Response:
        cabeceras = kwargs.pop("headers", {})
        cabeceras.setdefault("Authorization", f"Bearer {token_servicio(self.origen)}")
        try:
            sustituto = self._sustitutos.get(self.base_url)
            if sustituto is not None:
                return sustituto.request(metodo, ruta, headers=cabeceras, **kwargs)
            with httpx.Client(base_url=self.base_url, timeout=settings.timeout_servicios) as c:
                return c.request(metodo, ruta, headers=cabeceras, **kwargs)
        except httpx.HTTPError as e:
            raise ServicioNoDisponibleError(
                f"El servicio de {self.nombre_destino} no responde ({type(e).__name__})"
            ) from e

    def json_o_error(self, respuesta: httpx.Response):
        """Devuelve el JSON si fue bien o lanza la excepción de dominio equivalente."""
        if respuesta.status_code < 400:
            return respuesta.json() if respuesta.content else None
        try:
            detalle = respuesta.json().get("detail", respuesta.text)
        except ValueError:
            detalle = respuesta.text
        if respuesta.status_code == 404:
            raise NoEncontradoError(detalle)
        if respuesta.status_code == 409:
            raise ConflictoError(detalle)
        raise ServicioNoDisponibleError(
            f"El servicio de {self.nombre_destino} respondió {respuesta.status_code}: {detalle}"
        )
