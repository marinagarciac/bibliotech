"""Tabla de usuarios del servicio de Auth.

Socio, Bibliotecario y Administrador se guardan en una sola tabla con una
columna "rol" (herencia en tabla única). Los campos que no son de un tipo
quedan a NULL. Las reglas de negocio no están aquí sino en dominio/usuario.py.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Integer, String

from .database import Base


class UsuarioDB(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, index=True)
    rol = Column(String(20), nullable=False, index=True)  # socio / bibliotecario / administrador
    nombre = Column(String(100), nullable=False)
    email = Column(String(254), unique=True, index=True, nullable=False)
    password_hash = Column(String(60), nullable=False)  # solo el hash bcrypt
    activo = Column(Boolean, nullable=False, default=True)
    creado = Column(DateTime, nullable=False, default=datetime.now)

    # Solo socios
    num_socio = Column(String(20), unique=True, index=True, nullable=True)
    fecha_alta = Column(Date, nullable=True, default=date.today)
    estado = Column(String(20), nullable=True)
    motivo_bloqueo = Column(String(200), nullable=True)

    # Solo empleados
    num_empleado = Column(String(20), unique=True, nullable=True)
    turno = Column(String(20), nullable=True)
    nivel_acceso = Column(Integer, nullable=True)  # solo administradores
