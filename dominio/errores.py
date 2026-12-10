"""Excepciones de dominio.

Igual que en las prácticas 2 y 4: el dominio no sabe nada de HTTP. Cuando una
regla de negocio no se cumple lanza una de estas excepciones y cada
microservicio la traduce al código HTTP que toca (404, 409, 403...).
"""


class BiblioError(Exception):
    """Error base de BiblioTech."""


class NoEncontradoError(BiblioError):
    """El recurso solicitado no existe."""


class ConflictoError(BiblioError):
    """La operación choca con el estado actual (email repetido, ejemplar prestado...)."""


class OperacionNoPermitidaError(BiblioError):
    """La regla de negocio no permite la operación (socio bloqueado, sin renovaciones...)."""


class ServicioNoDisponibleError(BiblioError):
    """Otro microservicio del que dependemos no responde."""
