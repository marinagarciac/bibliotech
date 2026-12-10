"""Microservicio de Préstamos: préstamos, devoluciones, renovaciones, reservas y multas.

    uvicorn prestamos_service.main:app --port 8003 --reload
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from comun.api import registrar_health, registrar_manejadores_error
from comun.config import leer_entero_positivo, settings

from . import servicio
from .database import DATABASE_URL, Base, SessionLocal, engine
from .routers import prestamos

log = logging.getLogger("prestamos")

if DATABASE_URL.startswith("sqlite:///./"):
    Path(DATABASE_URL.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
Base.metadata.create_all(bind=engine)

# Cada cuántos minutos se revisan las reservas caducadas ("0" = nunca, p. ej. en tests)
if os.getenv("EXPIRAR_RESERVAS_CADA_MIN", "10").strip() == "0":
    EXPIRAR_CADA_MIN = 0
else:
    EXPIRAR_CADA_MIN = leer_entero_positivo("EXPIRAR_RESERVAS_CADA_MIN", 10)


def _tarea_expirar() -> None:
    with SessionLocal() as db:
        resultados = servicio.expirar_reservas(db)
        servicio.enviar_avisos([a for r in resultados for a in r.avisos])
        if resultados:
            log.info("Reservas caducadas: %s", [r.principal.id for r in resultados])


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    tarea = None
    if EXPIRAR_CADA_MIN:
        async def bucle():
            while True:
                await asyncio.sleep(EXPIRAR_CADA_MIN * 60)
                try:
                    await run_in_threadpool(_tarea_expirar)
                except Exception:  # que un fallo puntual no pare el bucle
                    log.exception("Error caducando reservas")
        tarea = asyncio.create_task(bucle())
    yield
    if tarea:
        tarea.cancel()


app = FastAPI(
    title="BiblioTech · Préstamos",
    description="Préstamos, devoluciones, renovaciones, reservas con lista de espera, multas y estadísticas.",
    version=settings.app_version,
    lifespan=ciclo_de_vida,
)
registrar_manejadores_error(app)
registrar_health(app, "prestamos")


@app.exception_handler(servicio.SocioNoPuedeReservarError)
async def socio_no_puede(request: Request, exc: servicio.SocioNoPuedeReservarError):
    # Secuencia 3 del diseño: socio bloqueado o con multas -> 403
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})


app.include_router(prestamos.router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8003")))
