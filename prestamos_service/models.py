"""Tablas del servicio de Préstamos: préstamos, multas y reservas.

Este servicio no tiene tablas de socios ni de obras: guarda solo el número de
socio, el código del ejemplar y el id/título de la obra. Los datos "de verdad"
viven en Auth y en Catálogo (cada microservicio es dueño de sus datos).
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from .database import Base


class PrestamoDB(Base):
    __tablename__ = "prestamos"

    id = Column(Integer, primary_key=True, index=True)
    num_socio = Column(String(20), nullable=False, index=True)
    codigo_barras = Column(String(40), nullable=False, index=True)
    obra_id = Column(Integer, nullable=False, index=True)
    titulo_obra = Column(String(250), nullable=False)
    bibliotecario_id = Column(Integer, nullable=True)  # quién registró el préstamo
    fecha_inicio = Column(Date, nullable=False, default=date.today, index=True)
    fecha_vencimiento = Column(Date, nullable=False)
    fecha_devolucion = Column(Date, nullable=True, index=True)
    renovaciones = Column(Integer, nullable=False, default=0)

    multa = relationship("MultaDB", back_populates="prestamo", uselist=False)


class MultaDB(Base):
    __tablename__ = "multas"

    id = Column(Integer, primary_key=True, index=True)
    prestamo_id = Column(Integer, ForeignKey("prestamos.id"), unique=True, nullable=False)
    num_socio = Column(String(20), nullable=False, index=True)
    importe = Column(Float, nullable=False)
    fecha = Column(Date, nullable=False, default=date.today)
    pagada = Column(Boolean, nullable=False, default=False, index=True)
    fecha_pago = Column(Date, nullable=True)

    prestamo = relationship("PrestamoDB", back_populates="multa")


class ReservaDB(Base):
    __tablename__ = "reservas"

    id = Column(Integer, primary_key=True, index=True)
    num_socio = Column(String(20), nullable=False, index=True)
    obra_id = Column(Integer, nullable=False, index=True)
    titulo_obra = Column(String(250), nullable=False)
    fecha_reserva = Column(DateTime, nullable=False, default=datetime.now)
    fecha_expiracion = Column(DateTime, nullable=True)
    estado = Column(String(20), nullable=False, default="PENDIENTE", index=True)
    codigo_barras = Column(String(40), nullable=True)  # ejemplar apartado, si lo hay
