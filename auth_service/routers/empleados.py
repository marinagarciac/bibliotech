from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from comun.seguridad import UsuarioToken, requiere_roles

from .. import crud, schemas
from ..database import get_db

# Todo este router es solo para administradores (RF-14)
router = APIRouter(prefix="/empleados", tags=["Personal"])
solo_admin = requiere_roles("administrador")


@router.post("", response_model=schemas.UsuarioRead, status_code=status.HTTP_201_CREATED)
def crear_empleado(datos: schemas.EmpleadoCreate, db: Session = Depends(get_db),
                   _: UsuarioToken = Depends(solo_admin)):
    empleado = crud.crear_empleado(db, datos.nombre, datos.email, datos.password, datos.rol,
                                   datos.turno, datos.nivel_acceso)
    return schemas.UsuarioRead.desde_dominio(empleado)


@router.get("", response_model=list[schemas.UsuarioRead])
def listar_empleados(db: Session = Depends(get_db), _: UsuarioToken = Depends(solo_admin)):
    return [schemas.UsuarioRead.desde_dominio(e) for e in crud.listar_empleados(db)]


@router.patch("/{empleado_id}", response_model=schemas.UsuarioRead)
def modificar_empleado(empleado_id: int, datos: schemas.EmpleadoUpdate, db: Session = Depends(get_db),
                       admin: UsuarioToken = Depends(solo_admin)):
    """Cambia el turno o activa/desactiva la cuenta (un admin no puede desactivarse a sí mismo)."""
    empleado = crud.gestionar_empleado(db, admin.id, empleado_id, datos.turno, datos.activo)
    return schemas.UsuarioRead.desde_dominio(empleado)
