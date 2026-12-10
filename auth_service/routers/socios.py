from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from comun.seguridad import UsuarioToken, get_usuario_actual, requiere_roles

from .. import crud, schemas
from ..database import get_db

router = APIRouter(tags=["Socios"])

solo_personal = requiere_roles("bibliotecario")
personal_o_servicio = requiere_roles("bibliotecario", "servicio")


@router.post(
    "/socios",
    response_model=schemas.UsuarioRead,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "El email ya está registrado"}},
)
def registrar_socio(datos: schemas.SocioCreate, db: Session = Depends(get_db)):
    """RF-02 (público). También lo usa el bibliotecario para dar de alta socios (RF-13)."""
    socio = crud.registrar_socio(db, datos.nombre, datos.email, datos.password)
    return schemas.UsuarioRead.desde_dominio(socio)


@router.get("/socios", response_model=list[schemas.UsuarioRead])
def listar_socios(
    estado: str | None = Query(default=None, examples=["BLOQUEADO"]),
    texto: str | None = Query(default=None, description="Nombre, email o número de socio"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: UsuarioToken = Depends(solo_personal),
):
    return [schemas.UsuarioRead.desde_dominio(s) for s in crud.listar_socios(db, estado, texto, skip, limit)]


@router.delete("/socios/me", status_code=status.HTTP_204_NO_CONTENT,
               responses={409: {"description": "Tiene préstamos o multas pendientes"}})
def darme_de_baja(actual: UsuarioToken = Depends(requiere_roles("socio")), db: Session = Depends(get_db)):
    """RNF-09 (RGPD): el socio pide la baja y se anonimizan sus datos personales."""
    crud.dar_de_baja_socio(db, actual.id)


@router.get("/socios/{num_socio}", response_model=schemas.UsuarioRead)
def obtener_socio(num_socio: str, actual: UsuarioToken = Depends(get_usuario_actual),
                  db: Session = Depends(get_db)):
    """El propio socio, el personal o un servicio interno."""
    if not actual.tiene_rol("bibliotecario", "servicio") and actual.num_socio != num_socio:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Solo puedes consultar tu propia ficha de socio")
    return schemas.UsuarioRead.desde_dominio(crud.a_dominio(crud.get_fila_socio(db, num_socio)))


@router.post("/socios/{num_socio}/bloqueo", response_model=schemas.UsuarioRead)
def bloquear(num_socio: str, datos: schemas.Bloqueo, db: Session = Depends(get_db),
             _: UsuarioToken = Depends(solo_personal)):
    """RF-13. Un socio bloqueado puede entrar, pero no reservar ni llevarse libros."""
    return schemas.UsuarioRead.desde_dominio(crud.bloquear_socio(db, num_socio, datos.motivo))


@router.post("/socios/{num_socio}/desbloqueo", response_model=schemas.UsuarioRead)
def desbloquear(num_socio: str, db: Session = Depends(get_db), _: UsuarioToken = Depends(solo_personal)):
    return schemas.UsuarioRead.desde_dominio(crud.desbloquear_socio(db, num_socio))


@router.get("/usuarios/resumen", response_model=schemas.ResumenUsuarios, tags=["Estadísticas"])
def resumen(db: Session = Depends(get_db), _: UsuarioToken = Depends(requiere_roles("administrador", "servicio"))):
    """Recuento de socios y personal (lo usa el informe de estadísticas)."""
    return crud.resumen(db)
