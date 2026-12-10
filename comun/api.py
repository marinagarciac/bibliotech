"""Piezas de FastAPI que repiten todos los microservicios."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from dominio.errores import (
    ConflictoError,
    NoEncontradoError,
    OperacionNoPermitidaError,
    ServicioNoDisponibleError,
)

from .config import settings


def _error(codigo: int, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=codigo, content={"detail": str(exc)})


def registrar_manejadores_error(app: FastAPI) -> None:
    """Traduce las excepciones del dominio a códigos HTTP (como en la P2 y la P4)."""

    @app.exception_handler(NoEncontradoError)
    async def no_encontrado(request: Request, exc: NoEncontradoError):
        return _error(status.HTTP_404_NOT_FOUND, exc)

    @app.exception_handler(ConflictoError)
    async def conflicto(request: Request, exc: ConflictoError):
        return _error(status.HTTP_409_CONFLICT, exc)

    @app.exception_handler(OperacionNoPermitidaError)
    async def no_permitida(request: Request, exc: OperacionNoPermitidaError):
        # La regla de negocio no lo permite con el estado actual -> 409 + motivo
        return _error(status.HTTP_409_CONFLICT, exc)

    @app.exception_handler(ServicioNoDisponibleError)
    async def no_disponible(request: Request, exc: ServicioNoDisponibleError):
        return _error(status.HTTP_503_SERVICE_UNAVAILABLE, exc)

    @app.exception_handler(ValueError)
    async def valor_incorrecto(request: Request, exc: ValueError):
        return _error(status.HTTP_400_BAD_REQUEST, exc)


def registrar_health(app: FastAPI, nombre: str) -> None:
    @app.get("/health", tags=["General"])
    def health():
        return {"status": "ok", "servicio": nombre, "version": settings.app_version}
