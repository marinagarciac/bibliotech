"""Dominio de BiblioTech: clases del diagrama de clases de la Entrega 1."""

from .biblioteca import Biblioteca, Catalogo
from .enums import EstadoEjemplar, EstadoReserva, EstadoSocio, Rol
from .errores import (
    BiblioError,
    ConflictoError,
    NoEncontradoError,
    OperacionNoPermitidaError,
    ServicioNoDisponibleError,
)
from .obra import Autor, Ejemplar, Libro, Multimedia, Obra, Revista, crear_obra
from .prestamo import Multa, Prestamo, Reserva
from .usuario import Administrador, Bibliotecario, Socio, Usuario

__all__ = [
    "Biblioteca", "Catalogo", "EstadoEjemplar", "EstadoReserva", "EstadoSocio", "Rol",
    "BiblioError", "ConflictoError", "NoEncontradoError", "OperacionNoPermitidaError",
    "ServicioNoDisponibleError", "Autor", "Ejemplar", "Libro", "Multimedia", "Obra",
    "Revista", "crear_obra", "Multa", "Prestamo", "Reserva", "Administrador",
    "Bibliotecario", "Socio", "Usuario",
]
