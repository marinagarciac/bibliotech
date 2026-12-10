"""Operaciones del servicio de Catálogo (mismo patrón fila -> dominio -> fila)."""

from __future__ import annotations

from sqlalchemy import exists, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dominio import (
    Autor,
    ConflictoError,
    Ejemplar,
    EstadoEjemplar,
    NoEncontradoError,
    Obra,
    crear_obra,
)

from . import schemas
from .models import AutorDB, EjemplarDB, ObraDB, normalizar


# ---------------------------------------------------------------------- #
# Conversión a dominio y a esquemas de salida
# ---------------------------------------------------------------------- #
def a_dominio(fila: ObraDB) -> Obra:
    obra = crear_obra(fila.tipo, fila.id, fila.titulo, anio=fila.anio, editorial=fila.editorial,
                      categoria=fila.categoria, isbn=fila.isbn, num_paginas=fila.num_paginas,
                      issn=fila.issn, numero=fila.numero, formato=fila.formato,
                      duracion_min=fila.duracion_min)
    for a in fila.autores:
        obra.añadir_autor(Autor(a.id, a.nombre, a.nacionalidad))
    for e in fila.ejemplares:
        obra.añadir_ejemplar(Ejemplar(e.codigo_barras, e.ubicacion or "", EstadoEjemplar(e.estado)))
    return obra


def resumen(fila: ObraDB) -> schemas.ObraResumen:
    obra = a_dominio(fila)
    activos = [e for e in obra.ejemplares if e.estado != EstadoEjemplar.BAJA]
    return schemas.ObraResumen(
        id=fila.id, tipo=fila.tipo, titulo=fila.titulo,
        descripcion=obra.descripcion(),  # polimorfismo: cada tipo se describe a su manera
        autores=[a.nombre for a in obra.autores], anio=fila.anio, editorial=fila.editorial,
        categoria=fila.categoria, isbn=fila.isbn, num_paginas=fila.num_paginas, issn=fila.issn,
        numero=fila.numero, formato=fila.formato, duracion_min=fila.duracion_min,
        total_ejemplares=len(activos), disponibles=len(obra.ejemplares_disponibles()),
    )


def detalle(fila: ObraDB) -> schemas.ObraDetalle:
    return schemas.ObraDetalle(
        **resumen(fila).model_dump(), retirada=fila.retirada,
        ejemplares=[schemas.EjemplarRead.model_validate(e) for e in fila.ejemplares],
    )


# ---------------------------------------------------------------------- #
# Autores
# ---------------------------------------------------------------------- #
def crear_autor(db: Session, nombre: str, nacionalidad: str | None) -> AutorDB:
    autor = Autor(None, nombre, nacionalidad)  # valida en el dominio
    fila = AutorDB(nombre=autor.nombre, nacionalidad=autor.nacionalidad)
    db.add(fila)
    db.commit()
    db.refresh(fila)
    return fila


def listar_autores(db: Session, texto: str | None = None) -> list[AutorDB]:
    q = db.query(AutorDB)
    if texto:
        q = q.filter(AutorDB.nombre.ilike(f"%{texto.strip()}%"))
    return q.order_by(AutorDB.nombre).all()


def _autores(db: Session, ids: list[int]) -> list[AutorDB]:
    autores = []
    for aid in dict.fromkeys(ids):  # sin repetidos y manteniendo el orden
        autor = db.get(AutorDB, aid)
        if autor is None:
            raise NoEncontradoError(f"No existe el autor {aid}")
        autores.append(autor)
    return autores


# ---------------------------------------------------------------------- #
# Obras
# ---------------------------------------------------------------------- #
def get_obra(db: Session, obra_id: int, incluir_retiradas: bool = False) -> ObraDB:
    fila = db.get(ObraDB, obra_id)
    if fila is None or (fila.retirada and not incluir_retiradas):
        raise NoEncontradoError(f"No existe la obra {obra_id}")
    return fila


def buscar(db: Session, texto: str | None = None, categoria: str | None = None,
           tipo: str | None = None, solo_disponibles: bool = False,
           skip: int = 0, limit: int = 20) -> list[ObraDB]:
    """RF-03: búsqueda por título, autor, ISBN/ISSN y categoría.

    Todo el filtrado se hace en SQL sobre columnas con índice; solo se cargan en
    memoria las obras de la página pedida (RNF-04).
    """
    q = db.query(ObraDB).filter(ObraDB.retirada.is_(False))
    if texto and texto.strip():
        for palabra in normalizar(texto).split():
            q = q.filter(ObraDB.texto_busqueda.like(f"%{palabra}%"))
    if categoria:
        q = q.filter(ObraDB.categoria.ilike(categoria.strip()))
    if tipo:
        q = q.filter(ObraDB.tipo == tipo)
    if solo_disponibles:
        q = q.filter(exists().where(EjemplarDB.obra_id == ObraDB.id,
                                    EjemplarDB.estado == EstadoEjemplar.DISPONIBLE.value))
    return q.order_by(ObraDB.titulo).offset(skip).limit(limit).all()


def crear_obra_db(db: Session, datos: schemas.ObraCreate) -> ObraDB:
    # Primero el dominio: si los datos no tienen sentido, lanza ValueError (400)
    crear_obra(datos.tipo, None, datos.titulo, **datos.model_dump(exclude={"tipo", "titulo", "autores_ids"}))
    if datos.isbn and db.query(ObraDB).filter(ObraDB.isbn == datos.isbn).first():
        raise ConflictoError(f"Ya existe una obra con ISBN {datos.isbn}")
    fila = ObraDB(**datos.model_dump(exclude={"autores_ids"}))
    fila.autores = _autores(db, datos.autores_ids)
    fila.actualizar_texto_busqueda()
    db.add(fila)
    db.commit()
    db.refresh(fila)
    return fila


def modificar_obra(db: Session, obra_id: int, datos: schemas.ObraUpdate) -> ObraDB:
    fila = get_obra(db, obra_id)
    cambios = datos.model_dump(exclude_unset=True, exclude={"autores_ids"})
    for campo, valor in cambios.items():
        setattr(fila, campo, valor)
    if datos.autores_ids is not None:
        fila.autores = _autores(db, datos.autores_ids)
    a_dominio(fila)  # comprobamos que la obra sigue siendo válida
    fila.actualizar_texto_busqueda()
    db.commit()
    db.refresh(fila)
    return fila


def retirar_obra(db: Session, obra_id: int) -> None:
    """Retira la obra del catálogo y da de baja sus ejemplares.

    No se puede si alguno está prestado o apartado para una reserva.
    """
    fila = get_obra(db, obra_id)
    obra = a_dominio(fila)
    ocupados = [e.codigo_barras for e in obra.ejemplares
                if e.estado in (EstadoEjemplar.PRESTADO, EstadoEjemplar.RESERVADO)]
    if ocupados:
        raise ConflictoError(f"No se puede retirar: ejemplares en uso ({', '.join(ocupados)})")
    for e_dom, e_db in zip(obra.ejemplares, fila.ejemplares):
        if e_dom.estado != EstadoEjemplar.BAJA:
            e_dom.cambiar_estado(EstadoEjemplar.BAJA)
            e_db.estado = e_dom.estado.value
    fila.retirada = True
    db.commit()


# ---------------------------------------------------------------------- #
# Ejemplares
# ---------------------------------------------------------------------- #
def añadir_ejemplar(db: Session, obra_id: int, codigo_barras: str, ubicacion: str | None) -> EjemplarDB:
    fila_obra = get_obra(db, obra_id)
    obra = a_dominio(fila_obra)
    ejemplar = Ejemplar(codigo_barras, ubicacion or "")
    obra.añadir_ejemplar(ejemplar)  # composición: el ejemplar se crea dentro de su obra
    if db.get(EjemplarDB, ejemplar.codigo_barras) is not None:
        raise ConflictoError(f"Ya existe un ejemplar con código {ejemplar.codigo_barras}")
    fila = EjemplarDB(codigo_barras=ejemplar.codigo_barras, obra_id=obra_id,
                      ubicacion=ejemplar.ubicacion, estado=ejemplar.estado.value)
    db.add(fila)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictoError(f"Ya existe un ejemplar con código {ejemplar.codigo_barras}")
    db.refresh(fila)
    return fila


def get_ejemplar(db: Session, codigo_barras: str) -> EjemplarDB:
    fila = db.get(EjemplarDB, codigo_barras)
    if fila is None:
        raise NoEncontradoError(f"No existe el ejemplar {codigo_barras}")
    return fila


def cambiar_estado(db: Session, codigo_barras: str, nuevo: EstadoEjemplar,
                   esperado: EstadoEjemplar | None = None) -> EjemplarDB:
    fila = get_ejemplar(db, codigo_barras)
    actual = EstadoEjemplar(fila.estado)
    if esperado is not None and actual != esperado:
        raise ConflictoError(
            f"El ejemplar {codigo_barras} está {actual.value} y se esperaba {esperado.value}"
        )
    ejemplar = Ejemplar(fila.codigo_barras, fila.ubicacion or "", actual)
    ejemplar.cambiar_estado(nuevo)  # el dominio decide si la transición es válida

    # Actualización condicional: solo si nadie lo ha cambiado entretanto
    resultado = db.execute(
        update(EjemplarDB)
        .where(EjemplarDB.codigo_barras == codigo_barras, EjemplarDB.estado == actual.value)
        .values(estado=ejemplar.estado.value)
    )
    if resultado.rowcount != 1:
        db.rollback()
        raise ConflictoError(f"El ejemplar {codigo_barras} ha cambiado de estado; inténtalo de nuevo")
    db.commit()
    db.refresh(fila)
    return fila
