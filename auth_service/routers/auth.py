from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from comun.config import settings
from comun.seguridad import UsuarioToken, crear_token, get_usuario_actual
from dominio import Bibliotecario, EstadoSocio, Socio

from .. import crud, schemas
from ..database import get_db

router = APIRouter(prefix="/auth", tags=["Autenticación"])


@router.post(
    "/login",
    response_model=schemas.Token,
    responses={401: {"description": "Email o contraseña incorrectos"}},
)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """RF-01. Devuelve un JWT con el id y el rol. En **username** se escribe el email."""
    usuario = crud.autenticar(db, form_data.username, form_data.password)
    if usuario is None or (isinstance(usuario, Socio) and usuario.estado == EstadoSocio.BAJA):
        # Mismo mensaje falle lo que falle, para no dar pistas de qué emails existen
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    datos = {"sub": str(usuario.id), "email": usuario.email, "nombre": usuario.nombre,
             "rol": usuario.get_rol()}  # get_rol() es polimórfico
    if isinstance(usuario, Socio):
        datos["num_socio"] = usuario.num_socio
    elif isinstance(usuario, Bibliotecario):  # incluye Administrador
        datos["num_empleado"] = usuario.num_empleado
    return {
        "access_token": crear_token(datos),
        "token_type": "bearer",
        "rol": usuario.get_rol(),
        "expira_en_minutos": settings.access_token_expire_minutes,
    }


@router.get("/me", response_model=schemas.UsuarioRead)
def quien_soy(actual: UsuarioToken = Depends(get_usuario_actual), db: Session = Depends(get_db)):
    """Datos del usuario del token, leídos de la base de datos (no del token)."""
    if actual.id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El token no es de un usuario")
    return schemas.UsuarioRead.desde_dominio(crud.a_dominio(crud.get_fila(db, actual.id)))


@router.post("/cambiar-password", status_code=status.HTTP_204_NO_CONTENT)
def cambiar_password(datos: schemas.CambioPassword,
                     actual: UsuarioToken = Depends(get_usuario_actual),
                     db: Session = Depends(get_db)):
    if actual.id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Operación solo para usuarios")
    crud.cambiar_password(db, actual.id, datos.actual, datos.nueva)
