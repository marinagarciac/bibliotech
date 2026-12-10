"""Tablas del servicio de Catálogo: autores, obras y ejemplares."""

import unicodedata

from sqlalchemy import Boolean, Column, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import relationship

from .database import Base

# Obra — escrita por — Autor (muchos a muchos)
obra_autor = Table(
    "obra_autor",
    Base.metadata,
    Column("obra_id", ForeignKey("obras.id", ondelete="CASCADE"), primary_key=True),
    Column("autor_id", ForeignKey("autores.id"), primary_key=True),
)


def normalizar(texto: str | None) -> str:
    """Minúsculas y sin tildes, para que 'marquez' encuentre 'Márquez'."""
    texto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in texto if not unicodedata.combining(c)).lower().strip()


class AutorDB(Base):
    __tablename__ = "autores"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(150), nullable=False, index=True)
    nacionalidad = Column(String(60), nullable=True)


class ObraDB(Base):
    __tablename__ = "obras"

    id = Column(Integer, primary_key=True, index=True)
    tipo = Column(String(20), nullable=False, index=True)  # libro / revista / multimedia
    titulo = Column(String(250), nullable=False)
    anio = Column(Integer, nullable=True)
    editorial = Column(String(120), nullable=True)
    categoria = Column(String(60), nullable=True, index=True)
    # Campos de cada subclase (NULL si no aplican)
    isbn = Column(String(20), nullable=True, unique=True, index=True)
    num_paginas = Column(Integer, nullable=True)
    issn = Column(String(12), nullable=True, index=True)
    numero = Column(Integer, nullable=True)
    formato = Column(String(30), nullable=True)
    duracion_min = Column(Integer, nullable=True)
    # Retirar del catálogo no borra la obra (agregación Catalogo ◇── Obra)
    retirada = Column(Boolean, nullable=False, default=False, index=True)
    # Título + autores + ISBN/ISSN normalizados: la búsqueda es un único LIKE
    texto_busqueda = Column(Text, nullable=False, default="", index=True)

    autores = relationship("AutorDB", secondary=obra_autor, lazy="selectin")
    # Composición Obra ◆── Ejemplar: si se borra la obra se borran sus ejemplares
    ejemplares = relationship("EjemplarDB", back_populates="obra", cascade="all, delete-orphan",
                              lazy="selectin")

    def actualizar_texto_busqueda(self) -> None:
        partes = [self.titulo, self.isbn, self.issn] + [a.nombre for a in self.autores]
        self.texto_busqueda = normalizar(" | ".join(p for p in partes if p))


class EjemplarDB(Base):
    __tablename__ = "ejemplares"

    codigo_barras = Column(String(40), primary_key=True)
    obra_id = Column(Integer, ForeignKey("obras.id", ondelete="CASCADE"), nullable=False, index=True)
    ubicacion = Column(String(80), nullable=True)
    estado = Column(String(20), nullable=False, default="DISPONIBLE", index=True)

    obra = relationship("ObraDB", back_populates="ejemplares")
