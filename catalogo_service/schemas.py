from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dominio import EstadoEjemplar

TipoObra = Literal["libro", "revista", "multimedia"]

# Campos propios de cada tipo de obra (los demás no se admiten)
CAMPOS_TIPO = {
    "libro": {"isbn", "num_paginas"},
    "revista": {"issn", "numero"},
    "multimedia": {"formato", "duracion_min"},
}
OBLIGATORIO_TIPO = {"libro": "isbn", "revista": "issn", "multimedia": "formato"}


class AutorCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    nombre: str = Field(..., min_length=1, max_length=150, examples=["Gabriel García Márquez"])
    nacionalidad: str | None = Field(default=None, max_length=60, examples=["colombiana"])


class AutorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nombre: str
    nacionalidad: str | None = None


class ObraCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    tipo: TipoObra = Field(..., examples=["libro"])
    titulo: str = Field(..., min_length=1, max_length=250, examples=["Cien años de soledad"])
    anio: int | None = Field(default=None, ge=1400, le=2100, examples=[1967])
    editorial: str | None = Field(default=None, max_length=120, examples=["Cátedra"])
    categoria: str | None = Field(default=None, max_length=60, examples=["Novela"])
    autores_ids: list[int] = Field(default_factory=list, examples=[[1]])
    isbn: str | None = Field(default=None, min_length=10, max_length=20, examples=["978-84-376-0494-7"])
    num_paginas: int | None = Field(default=None, gt=0, examples=[471])
    issn: str | None = Field(default=None, min_length=8, max_length=12, examples=[None])
    numero: int | None = Field(default=None, gt=0, examples=[None])
    formato: str | None = Field(default=None, max_length=30, examples=[None])
    duracion_min: int | None = Field(default=None, gt=0, examples=[None])

    @model_validator(mode="after")
    def campos_segun_tipo(self):
        if getattr(self, OBLIGATORIO_TIPO[self.tipo]) is None:
            raise ValueError(f"Una obra de tipo '{self.tipo}' necesita '{OBLIGATORIO_TIPO[self.tipo]}'")
        ajenos = set().union(*CAMPOS_TIPO.values()) - CAMPOS_TIPO[self.tipo]
        sobrantes = [c for c in sorted(ajenos) if getattr(self, c) is not None]
        if sobrantes:
            raise ValueError(f"Una obra de tipo '{self.tipo}' no admite: {', '.join(sobrantes)}")
        return self


class ObraUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    titulo: str | None = Field(default=None, min_length=1, max_length=250)
    anio: int | None = Field(default=None, ge=1400, le=2100)
    editorial: str | None = Field(default=None, max_length=120)
    categoria: str | None = Field(default=None, max_length=60)
    autores_ids: list[int] | None = None


class EjemplarCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    codigo_barras: str = Field(..., min_length=3, max_length=40, examples=["EJ-000123"])
    ubicacion: str | None = Field(default=None, max_length=80, examples=["Planta 1 - N-12"])


class EjemplarRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    codigo_barras: str
    ubicacion: str | None = None
    estado: EstadoEjemplar


class CambioEstado(BaseModel):
    estado: EstadoEjemplar
    # Si se indica, el cambio solo se hace si el ejemplar sigue en ese estado.
    # Evita que dos préstamos simultáneos se lleven el mismo ejemplar.
    estado_esperado: EstadoEjemplar | None = None


class ObraResumen(BaseModel):
    """Resultado de búsqueda: datos de la obra y cuántos ejemplares hay libres (RF-03)."""

    id: int
    tipo: TipoObra
    titulo: str
    descripcion: str
    autores: list[str]
    anio: int | None = None
    editorial: str | None = None
    categoria: str | None = None
    isbn: str | None = None
    num_paginas: int | None = None
    issn: str | None = None
    numero: int | None = None
    formato: str | None = None
    duracion_min: int | None = None
    total_ejemplares: int
    disponibles: int


class ObraDetalle(ObraResumen):
    retirada: bool
    ejemplares: list[EjemplarRead]


class EjemplarDetalle(EjemplarRead):
    """Ejemplar con los datos de su obra (lo usa el servicio de Préstamos)."""
    obra: ObraResumen
