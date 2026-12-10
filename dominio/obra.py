"""Obras, autores y ejemplares.

Obra es abstracta y de ella heredan Libro, Revista y Multimedia. Cada una
implementa descripcion() a su manera (polimorfismo).

Obra ◆── Ejemplar es una composición: el ejemplar se crea "dentro" de su obra
(añadir_ejemplar le asigna la obra) y no tiene sentido sin ella.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .enums import EstadoEjemplar, EstadoReserva
from .errores import OperacionNoPermitidaError


class Autor:
    def __init__(self, id: int | None, nombre: str, nacionalidad: str | None = None) -> None:
        if not nombre or not nombre.strip():
            raise ValueError("El nombre del autor no puede estar vacío")
        self.__id = id
        self.__nombre = nombre.strip()
        self.__nacionalidad = nacionalidad

    @property
    def id(self):
        return self.__id

    @property
    def nombre(self) -> str:
        return self.__nombre

    @property
    def nacionalidad(self) -> str | None:
        return self.__nacionalidad

    def __str__(self) -> str:
        return self.__nombre


class Ejemplar:
    """Copia física de una obra, identificada por su código de barras."""

    # Cambios de estado permitidos. Así no se puede, por ejemplo, prestar un
    # ejemplar dado de baja o pasar de RESERVADO a EN_REPARACION sin más.
    TRANSICIONES = {
        EstadoEjemplar.DISPONIBLE: {EstadoEjemplar.PRESTADO, EstadoEjemplar.RESERVADO,
                                    EstadoEjemplar.EN_REPARACION, EstadoEjemplar.BAJA},
        EstadoEjemplar.PRESTADO: {EstadoEjemplar.DISPONIBLE, EstadoEjemplar.RESERVADO,
                                  EstadoEjemplar.EN_REPARACION},
        EstadoEjemplar.RESERVADO: {EstadoEjemplar.PRESTADO, EstadoEjemplar.DISPONIBLE},
        EstadoEjemplar.EN_REPARACION: {EstadoEjemplar.DISPONIBLE, EstadoEjemplar.BAJA},
        EstadoEjemplar.BAJA: set(),
    }

    def __init__(self, codigo_barras: str, ubicacion: str = "",
                 estado: EstadoEjemplar = EstadoEjemplar.DISPONIBLE, obra: Obra | None = None) -> None:
        if not codigo_barras or not codigo_barras.strip():
            raise ValueError("El código de barras no puede estar vacío")
        self.__codigo_barras = codigo_barras.strip()
        self.__ubicacion = ubicacion
        self.__estado = EstadoEjemplar(estado)
        self.obra = obra

    @property
    def codigo_barras(self) -> str:
        return self.__codigo_barras

    @property
    def ubicacion(self) -> str:
        return self.__ubicacion

    @property
    def estado(self) -> EstadoEjemplar:
        return self.__estado

    def esta_disponible(self) -> bool:
        return self.__estado == EstadoEjemplar.DISPONIBLE

    def cambiar_estado(self, nuevo: EstadoEjemplar) -> None:
        nuevo = EstadoEjemplar(nuevo)
        if nuevo not in Ejemplar.TRANSICIONES[self.__estado]:
            raise OperacionNoPermitidaError(
                f"No se puede pasar un ejemplar de {self.__estado.value} a {nuevo.value}"
            )
        self.__estado = nuevo

    def __str__(self) -> str:
        return f"{self.__codigo_barras} ({self.__estado.value}) en {self.__ubicacion or '-'}"


class Obra(ABC):
    TIPO = "obra"

    def __init__(self, id: int | None, titulo: str, anio: int | None = None,
                 editorial: str | None = None, categoria: str | None = None) -> None:
        if not titulo or not titulo.strip():
            raise ValueError("El título no puede estar vacío")
        # Atributos protegidos (#) para que las subclases puedan usarlos
        self._id = id
        self._titulo = titulo.strip()
        self._anio = anio
        self._editorial = editorial
        self._categoria = categoria
        self._autores: list[Autor] = []
        self._ejemplares: list[Ejemplar] = []
        self._reservas: list = []

    @property
    def id(self):
        return self._id

    @property
    def titulo(self) -> str:
        return self._titulo

    @property
    def anio(self):
        return self._anio

    @property
    def editorial(self):
        return self._editorial

    @property
    def categoria(self):
        return self._categoria

    @property
    def autores(self) -> list[Autor]:
        return list(self._autores)

    @property
    def ejemplares(self) -> list[Ejemplar]:
        return list(self._ejemplares)

    def añadir_autor(self, autor: Autor) -> None:
        if autor not in self._autores:
            self._autores.append(autor)

    def añadir_ejemplar(self, ejemplar: Ejemplar) -> None:
        if any(e.codigo_barras == ejemplar.codigo_barras for e in self._ejemplares):
            raise OperacionNoPermitidaError(f"El ejemplar {ejemplar.codigo_barras} ya pertenece a esta obra")
        ejemplar.obra = self
        self._ejemplares.append(ejemplar)

    def ejemplares_disponibles(self) -> list[Ejemplar]:
        return [e for e in self._ejemplares if e.esta_disponible()]

    @property
    def reservas(self) -> list:
        return list(self._reservas)

    def añadir_reserva(self, reserva) -> None:
        self._reservas.append(reserva)

    def siguiente_reserva(self):
        """Primera reserva de la lista de espera (orden de llegada) o None."""
        pendientes = [r for r in self._reservas if r.estado == EstadoReserva.PENDIENTE]
        return min(pendientes, key=lambda r: r.fecha_reserva) if pendientes else None

    @abstractmethod
    def descripcion(self) -> str:
        """Descripción legible; cada tipo de obra la redefine."""

    def _cabecera(self) -> str:
        autores = ", ".join(a.nombre for a in self._autores)
        anio = f" ({self._anio})" if self._anio else ""
        return f"{self._titulo}{anio}" + (f" - {autores}" if autores else "")

    def __str__(self) -> str:
        return f"[{self._id}] {self.descripcion()}"


class Libro(Obra):
    TIPO = "libro"

    def __init__(self, id, titulo, isbn: str, num_paginas: int | None = None, **kwargs) -> None:
        super().__init__(id, titulo, **kwargs)
        if not isbn:
            raise ValueError("Un libro necesita ISBN")
        if num_paginas is not None and num_paginas <= 0:
            raise ValueError("El número de páginas debe ser positivo")
        self.__isbn = isbn
        self.__num_paginas = num_paginas

    @property
    def isbn(self) -> str:
        return self.__isbn

    @property
    def num_paginas(self):
        return self.__num_paginas

    def descripcion(self) -> str:
        paginas = f", {self.__num_paginas} págs." if self.__num_paginas else ""
        return f"Libro: {self._cabecera()} - ISBN {self.__isbn}{paginas}"


class Revista(Obra):
    TIPO = "revista"

    def __init__(self, id, titulo, issn: str, numero: int | None = None, **kwargs) -> None:
        super().__init__(id, titulo, **kwargs)
        if not issn:
            raise ValueError("Una revista necesita ISSN")
        self.__issn = issn
        self.__numero = numero

    @property
    def issn(self) -> str:
        return self.__issn

    @property
    def numero(self):
        return self.__numero

    def descripcion(self) -> str:
        numero = f" nº {self.__numero}" if self.__numero else ""
        return f"Revista: {self._cabecera()}{numero} - ISSN {self.__issn}"


class Multimedia(Obra):
    TIPO = "multimedia"

    def __init__(self, id, titulo, formato: str, duracion_min: int | None = None, **kwargs) -> None:
        super().__init__(id, titulo, **kwargs)
        if not formato:
            raise ValueError("El material multimedia necesita un formato (DVD, CD, Blu-ray...)")
        if duracion_min is not None and duracion_min <= 0:
            raise ValueError("La duración debe ser positiva")
        self.__formato = formato
        self.__duracion_min = duracion_min

    @property
    def formato(self) -> str:
        return self.__formato

    @property
    def duracion_min(self):
        return self.__duracion_min

    def descripcion(self) -> str:
        duracion = f", {self.__duracion_min} min" if self.__duracion_min else ""
        return f"Multimedia ({self.__formato}): {self._cabecera()}{duracion}"


TIPOS_OBRA = {"libro": Libro, "revista": Revista, "multimedia": Multimedia}


def crear_obra(tipo: str, id: int | None, titulo: str, **datos) -> Obra:
    """Fábrica: crea la subclase de Obra que corresponde al tipo.

    Ignora los campos que no son de ese tipo para poder pasarle directamente
    una fila de la base de datos o un JSON de otro servicio.
    """
    comunes = {k: datos.get(k) for k in ("anio", "editorial", "categoria")}
    if tipo == "libro":
        return Libro(id, titulo, isbn=datos.get("isbn"), num_paginas=datos.get("num_paginas"), **comunes)
    if tipo == "revista":
        return Revista(id, titulo, issn=datos.get("issn"), numero=datos.get("numero"), **comunes)
    if tipo == "multimedia":
        return Multimedia(id, titulo, formato=datos.get("formato"),
                          duracion_min=datos.get("duracion_min"), **comunes)
    raise ValueError(f"Tipo de obra no válido: '{tipo}'")
