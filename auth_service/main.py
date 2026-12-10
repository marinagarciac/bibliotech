"""Microservicio de Auth / Usuarios.

Registro, login, emisión de tokens JWT, socios y personal.
Ejecutar en local (desde la raíz del proyecto):
    uvicorn auth_service.main:app --port 8001 --reload
"""

import logging
import os
from pathlib import Path

from fastapi import FastAPI

from comun.api import registrar_health, registrar_manejadores_error
from comun.config import settings
from dominio import Rol

from . import crud
from .database import DATABASE_URL, Base, SessionLocal, engine
from .routers import auth, empleados, socios

log = logging.getLogger("auth")

if DATABASE_URL.startswith("sqlite:///./"):
    Path(DATABASE_URL.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="BiblioTech · Auth / Usuarios",
    description="Registro, login con JWT, socios y personal de la biblioteca.",
    version=settings.app_version,
)
registrar_manejadores_error(app)
registrar_health(app, "auth")
app.include_router(auth.router)
app.include_router(socios.router)
app.include_router(empleados.router)


def crear_admin_inicial() -> None:
    """Primer administrador a partir de ADMIN_EMAIL y ADMIN_PASSWORD (como en la P4).

    El registro público solo crea socios, así que sin esto nadie podría dar de
    alta al personal. Las credenciales no están en el código.
    """
    email = os.getenv("ADMIN_EMAIL", "").strip()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not email:
        return
    if not password:
        raise ValueError("Se ha definido ADMIN_EMAIL pero falta ADMIN_PASSWORD")
    with SessionLocal() as db:
        if crud.get_fila_por_email(db, email) is None:
            crud.crear_empleado(db, os.getenv("ADMIN_NOMBRE", "Administrador"), email, password,
                                Rol.ADMINISTRADOR.value, turno="mañana", nivel_acceso=5)
            log.info("Administrador inicial creado: %s", email)


crear_admin_inicial()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8001")))
