"""Enumeraciones del dominio.

En el diagrama de clases los estados aparecen como <<enumeration>>. Usamos Enum
(heredando también de str) para no ir con cadenas sueltas por el código y para
que se puedan guardar en la base de datos y devolver en JSON sin conversiones.
"""

from enum import Enum


class Rol(str, Enum):
    SOCIO = "socio"
    BIBLIOTECARIO = "bibliotecario"
    ADMINISTRADOR = "administrador"


class EstadoSocio(str, Enum):
    ACTIVO = "ACTIVO"
    BLOQUEADO = "BLOQUEADO"
    BAJA = "BAJA"


class EstadoEjemplar(str, Enum):
    DISPONIBLE = "DISPONIBLE"
    PRESTADO = "PRESTADO"
    RESERVADO = "RESERVADO"
    EN_REPARACION = "EN_REPARACION"
    BAJA = "BAJA"


class EstadoReserva(str, Enum):
    PENDIENTE = "PENDIENTE"      # en lista de espera
    DISPONIBLE = "DISPONIBLE"    # hay un ejemplar apartado para el socio (48 h)
    CANCELADA = "CANCELADA"
    EXPIRADA = "EXPIRADA"
    COMPLETADA = "COMPLETADA"    # el socio recogió el ejemplar (se convirtió en préstamo)
