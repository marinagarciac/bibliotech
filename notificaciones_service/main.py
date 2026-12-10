"""Microservicio de Notificaciones: recibe eventos de los demás servicios y
manda el correo al socio. Es de uso interno: solo los servicios (rol
"servicio") pueden crear notificaciones.

    uvicorn notificaciones_service.main:app --port 8004 --reload
"""

import os
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, DateTime, Integer, String, Text
from sqlalchemy.orm import Session

from comun.api import registrar_health, registrar_manejadores_error
from comun.config import settings
from comun.http import ClienteServicio
from comun.seguridad import UsuarioToken, requiere_roles
from dominio import BiblioError

from .database import DATABASE_URL, Base, engine, get_db
from .enviadores import crear_enviador

auth = ClienteServicio("usuarios", settings.auth_url, origen="notificaciones")
enviador = crear_enviador()


class NotificacionDB(Base):
    __tablename__ = "notificaciones"

    id = Column(Integer, primary_key=True, index=True)
    tipo = Column(String(40), nullable=False)
    num_socio = Column(String(20), nullable=False, index=True)
    email = Column(String(254), nullable=True)
    asunto = Column(String(200), nullable=False)
    mensaje = Column(Text, nullable=False)
    estado = Column(String(20), nullable=False, index=True)  # ENVIADA / ERROR
    canal = Column(String(20), nullable=True)                 # smtp / simulado
    error = Column(String(300), nullable=True)
    creada = Column(DateTime, nullable=False, default=datetime.now)
    intentos = Column(Integer, nullable=False, default=0)


class NotificacionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    tipo: Literal["reserva_disponible", "multa", "aviso"] = "aviso"
    num_socio: str = Field(..., min_length=3, max_length=20)
    asunto: str = Field(..., min_length=1, max_length=200)
    mensaje: str = Field(..., min_length=1, max_length=2000)


class NotificacionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tipo: str
    num_socio: str
    email: str | None
    asunto: str
    mensaje: str
    estado: str
    canal: str | None
    error: str | None
    creada: datetime
    intentos: int


def _enviar(fila: NotificacionDB) -> None:
    """Busca el email del socio en Auth y manda el correo. Nunca lanza excepción:
    si algo falla, la notificación queda en ERROR para reintentarla."""
    fila.intentos += 1
    try:
        if not fila.email:
            fila.email = auth.json_o_error(auth.peticion("GET", f"/socios/{fila.num_socio}"))["email"]
        enviador.enviar(fila.email, fila.asunto, fila.mensaje)
        fila.estado, fila.canal, fila.error = "ENVIADA", enviador.nombre, None
    except (BiblioError, OSError) as e:
        fila.estado, fila.error = "ERROR", str(e)[:300]


if DATABASE_URL.startswith("sqlite:///./"):
    Path(DATABASE_URL.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="BiblioTech · Notificaciones",
    description="Avisos por correo a los socios a partir de eventos de otros servicios (uso interno).",
    version=settings.app_version,
)
registrar_manejadores_error(app)
registrar_health(app, "notificaciones")


@app.post("/notificaciones", response_model=NotificacionRead, status_code=status.HTTP_201_CREATED,
          tags=["Notificaciones"])
def crear_notificacion(datos: NotificacionCreate, db: Session = Depends(get_db),
                       _: UsuarioToken = Depends(requiere_roles("servicio"))):
    fila = NotificacionDB(**datos.model_dump(), estado="PENDIENTE", intentos=0)
    _enviar(fila)
    db.add(fila)
    db.commit()
    db.refresh(fila)
    return fila


@app.get("/notificaciones", response_model=list[NotificacionRead], tags=["Notificaciones"])
def listar(num_socio: str | None = None, estado: str | None = None, db: Session = Depends(get_db),
           _: UsuarioToken = Depends(requiere_roles("bibliotecario"))):
    q = db.query(NotificacionDB)
    if num_socio:
        q = q.filter(NotificacionDB.num_socio == num_socio)
    if estado:
        q = q.filter(NotificacionDB.estado == estado.upper())
    return q.order_by(NotificacionDB.id.desc()).limit(200).all()


@app.get("/notificaciones/me", response_model=list[NotificacionRead], tags=["Notificaciones"])
def mis_notificaciones(db: Session = Depends(get_db), socio: UsuarioToken = Depends(requiere_roles("socio"))):
    return (db.query(NotificacionDB).filter(NotificacionDB.num_socio == socio.num_socio)
            .order_by(NotificacionDB.id.desc()).limit(50).all())


@app.post("/notificaciones/reintentar", response_model=list[NotificacionRead], tags=["Notificaciones"])
def reintentar(db: Session = Depends(get_db), _: UsuarioToken = Depends(requiere_roles("administrador"))):
    """Vuelve a intentar las que fallaron (p. ej. porque Auth estaba caído)."""
    filas = db.query(NotificacionDB).filter(NotificacionDB.estado == "ERROR").all()
    for fila in filas:
        _enviar(fila)
    db.commit()
    return filas


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8004")))
