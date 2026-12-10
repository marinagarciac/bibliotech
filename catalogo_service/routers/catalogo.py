from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from comun.seguridad import UsuarioToken, requiere_roles

from .. import crud, schemas
from ..database import get_db

router = APIRouter()

solo_personal = requiere_roles("bibliotecario")
personal_o_servicio = requiere_roles("bibliotecario", "servicio")


# ---------------------------------------------------------------------- #
# Autores
# ---------------------------------------------------------------------- #
@router.get("/autores", response_model=list[schemas.AutorRead], tags=["Autores"])
def listar_autores(texto: str | None = None, db: Session = Depends(get_db)):
    return crud.listar_autores(db, texto)


@router.post("/autores", response_model=schemas.AutorRead, status_code=status.HTTP_201_CREATED,
             tags=["Autores"])
def crear_autor(datos: schemas.AutorCreate, db: Session = Depends(get_db),
                _: UsuarioToken = Depends(solo_personal)):
    return crud.crear_autor(db, datos.nombre, datos.nacionalidad)


# ---------------------------------------------------------------------- #
# Obras
# ---------------------------------------------------------------------- #
@router.get("/obras", response_model=list[schemas.ObraResumen], tags=["Obras"])
def buscar_obras(
    texto: str | None = Query(default=None, description="Título, autor, ISBN o ISSN", examples=["marquez"]),
    categoria: str | None = Query(default=None, examples=["Novela"]),
    tipo: schemas.TipoObra | None = None,
    solo_disponibles: bool = False,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """RF-03 (público): búsqueda en el catálogo con los ejemplares disponibles de cada obra."""
    return [crud.resumen(f) for f in crud.buscar(db, texto, categoria, tipo, solo_disponibles, skip, limit)]


@router.get("/obras/{obra_id}", response_model=schemas.ObraDetalle, tags=["Obras"],
            responses={404: {"description": "Obra no encontrada"}})
def obtener_obra(obra_id: int, db: Session = Depends(get_db)):
    return crud.detalle(crud.get_obra(db, obra_id))


@router.post("/obras", response_model=schemas.ObraDetalle, status_code=status.HTTP_201_CREATED,
             tags=["Obras"])
def crear_obra(datos: schemas.ObraCreate, db: Session = Depends(get_db),
               _: UsuarioToken = Depends(solo_personal)):
    """RF-12. Los campos dependen del tipo: libro (isbn), revista (issn), multimedia (formato)."""
    return crud.detalle(crud.crear_obra_db(db, datos))


@router.patch("/obras/{obra_id}", response_model=schemas.ObraDetalle, tags=["Obras"])
def modificar_obra(obra_id: int, datos: schemas.ObraUpdate, db: Session = Depends(get_db),
                   _: UsuarioToken = Depends(solo_personal)):
    return crud.detalle(crud.modificar_obra(db, obra_id, datos))


@router.delete("/obras/{obra_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Obras"],
               responses={409: {"description": "Tiene ejemplares prestados o reservados"}})
def retirar_obra(obra_id: int, db: Session = Depends(get_db), _: UsuarioToken = Depends(solo_personal)):
    crud.retirar_obra(db, obra_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------- #
# Ejemplares
# ---------------------------------------------------------------------- #
@router.post("/obras/{obra_id}/ejemplares", response_model=schemas.EjemplarRead,
             status_code=status.HTTP_201_CREATED, tags=["Ejemplares"])
def añadir_ejemplar(obra_id: int, datos: schemas.EjemplarCreate, db: Session = Depends(get_db),
                    _: UsuarioToken = Depends(solo_personal)):
    return crud.añadir_ejemplar(db, obra_id, datos.codigo_barras, datos.ubicacion)


@router.get("/ejemplares/{codigo_barras}", response_model=schemas.EjemplarDetalle, tags=["Ejemplares"])
def obtener_ejemplar(codigo_barras: str, db: Session = Depends(get_db),
                     _: UsuarioToken = Depends(personal_o_servicio)):
    fila = crud.get_ejemplar(db, codigo_barras)
    return schemas.EjemplarDetalle(codigo_barras=fila.codigo_barras, ubicacion=fila.ubicacion,
                                   estado=fila.estado, obra=crud.resumen(fila.obra))


@router.patch("/ejemplares/{codigo_barras}/estado", response_model=schemas.EjemplarRead,
              tags=["Ejemplares"],
              responses={409: {"description": "Cambio de estado no permitido o el ejemplar ya cambió"}})
def cambiar_estado(codigo_barras: str, datos: schemas.CambioEstado, db: Session = Depends(get_db),
                   _: UsuarioToken = Depends(personal_o_servicio)):
    """Lo usa sobre todo Préstamos (prestado, reservado, disponible). El personal puede
    además mandar un ejemplar a reparación o darlo de baja."""
    return crud.cambiar_estado(db, codigo_barras, datos.estado, datos.estado_esperado)
