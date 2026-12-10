"""Microservicio de Catálogo: obras, autores, ejemplares y búsqueda.

    uvicorn catalogo_service.main:app --port 8002 --reload
"""

import os
from pathlib import Path

from fastapi import FastAPI

from comun.api import registrar_health, registrar_manejadores_error
from comun.config import settings

from . import datos_ejemplo
from .database import DATABASE_URL, Base, SessionLocal, engine
from .routers import catalogo

if DATABASE_URL.startswith("sqlite:///./"):
    Path(DATABASE_URL.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
Base.metadata.create_all(bind=engine)

if settings.cargar_datos_ejemplo:
    with SessionLocal() as db:
        datos_ejemplo.cargar(db)

app = FastAPI(
    title="BiblioTech · Catálogo",
    description="Obras (libros, revistas y multimedia), autores, ejemplares y búsqueda pública.",
    version=settings.app_version,
)
registrar_manejadores_error(app)
registrar_health(app, "catalogo")
app.include_router(catalogo.router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8002")))
