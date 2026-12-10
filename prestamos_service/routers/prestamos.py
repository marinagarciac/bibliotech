from datetime import date, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from comun.seguridad import UsuarioToken, get_usuario_actual, requiere_roles
from dominio import NoEncontradoError

from .. import schemas, servicio
from ..database import get_db

router = APIRouter()

solo_personal = requiere_roles("bibliotecario")
solo_socio = requiere_roles("socio")
personal_o_servicio = requiere_roles("bibliotecario", "servicio")


def _reserva(db: Session, fila) -> schemas.ReservaRead:
    datos = schemas.ReservaRead.model_validate(fila)
    datos.posicion_lista = servicio.posicion_en_lista(db, fila)
    return datos


# ---------------------------------------------------------------------- #
# Préstamos
# ---------------------------------------------------------------------- #
@router.post("/prestamos", response_model=schemas.PrestamoRead, status_code=status.HTTP_201_CREATED,
             tags=["Préstamos"],
             responses={404: {"description": "Socio o ejemplar inexistente"},
                        409: {"description": "El socio no puede llevarse más o el ejemplar no está libre"},
                        503: {"description": "Auth o Catálogo no responden"}})
def registrar_prestamo(datos: schemas.PrestamoCreate, db: Session = Depends(get_db),
                       empleado: UsuarioToken = Depends(solo_personal)):
    """Secuencia 1 / RF-08. Préstamo de 15 días a partir del nº de socio y el código de barras."""
    resultado = servicio.registrar_prestamo(db, empleado, datos.num_socio, datos.codigo_barras)
    return schemas.PrestamoRead.desde_fila(resultado.principal)


@router.post("/prestamos/{prestamo_id}/devolucion", response_model=schemas.DevolucionRead,
             tags=["Préstamos"])
def registrar_devolucion(prestamo_id: int, tareas: BackgroundTasks,
                         datos: schemas.DevolucionCreate | None = None,
                         db: Session = Depends(get_db), empleado: UsuarioToken = Depends(solo_personal)):
    """Secuencia 2 / RF-10, RF-11. Genera multa si hay retraso y avisa a la lista de espera."""
    r = servicio.registrar_devolucion(db, empleado, prestamo_id, datos.fecha if datos else None)
    tareas.add_task(servicio.enviar_avisos, r.avisos)  # después de responder
    return schemas.DevolucionRead(
        prestamo=schemas.PrestamoRead.desde_fila(r.principal),
        multa=schemas.MultaRead.model_validate(r.multa) if r.multa else None,
        reserva_avisada=_reserva(db, r.reserva_avisada) if r.reserva_avisada else None,
    )


@router.post("/prestamos/{prestamo_id}/renovacion", response_model=schemas.PrestamoRead, tags=["Préstamos"])
def renovar(prestamo_id: int, db: Session = Depends(get_db),
            usuario: UsuarioToken = Depends(requiere_roles("socio", "bibliotecario"))):
    """RF-07. Una sola vez, sin multas y sin nadie esperando la obra."""
    return schemas.PrestamoRead.desde_fila(servicio.renovar(db, usuario, prestamo_id))


@router.get("/prestamos/me", response_model=list[schemas.PrestamoRead], tags=["Préstamos"])
def mis_prestamos(solo_activos: bool = False, db: Session = Depends(get_db),
                  socio: UsuarioToken = Depends(solo_socio)):
    """RF-06. Préstamos activos e historial del socio del token."""
    filas = servicio.listar_prestamos(db, socio.num_socio, solo_activos=solo_activos, limit=500)
    return [schemas.PrestamoRead.desde_fila(f) for f in filas]


@router.get("/prestamos", response_model=list[schemas.PrestamoRead], tags=["Préstamos"])
def listar_prestamos(num_socio: str | None = None, solo_activos: bool = False, solo_vencidos: bool = False,
                     skip: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=200),
                     db: Session = Depends(get_db), _: UsuarioToken = Depends(solo_personal)):
    filas = servicio.listar_prestamos(db, num_socio, solo_activos, solo_vencidos, skip, limit)
    return [schemas.PrestamoRead.desde_fila(f) for f in filas]


@router.get("/prestamos/socio/{num_socio}/resumen", response_model=schemas.ResumenSocio, tags=["Préstamos"])
def resumen_socio(num_socio: str, db: Session = Depends(get_db),
                  _: UsuarioToken = Depends(personal_o_servicio)):
    return servicio.resumen_socio(db, num_socio)


@router.get("/prestamos/{prestamo_id}", response_model=schemas.PrestamoRead, tags=["Préstamos"])
def obtener_prestamo(prestamo_id: int, db: Session = Depends(get_db),
                     usuario: UsuarioToken = Depends(get_usuario_actual)):
    fila = servicio.get_prestamo(db, prestamo_id)
    if not usuario.tiene_rol("bibliotecario") and usuario.num_socio != fila.num_socio:
        raise NoEncontradoError(f"No existe el préstamo {prestamo_id}")
    return schemas.PrestamoRead.desde_fila(fila)


# ---------------------------------------------------------------------- #
# Reservas
# ---------------------------------------------------------------------- #
@router.post("/reservas", response_model=schemas.ReservaRead, status_code=status.HTTP_201_CREATED,
             tags=["Reservas"],
             responses={403: {"description": "Socio bloqueado, con multas o en el límite de préstamos"},
                        409: {"description": "Ya tiene una reserva o la obra en préstamo"}})
def reservar(datos: schemas.ReservaCreate, tareas: BackgroundTasks, db: Session = Depends(get_db),
             socio: UsuarioToken = Depends(solo_socio)):
    """Secuencia 3 / RF-04. Si hay ejemplar libre queda apartado 48 h; si no, a la lista de espera."""
    r = servicio.reservar(db, socio, datos.obra_id)
    tareas.add_task(servicio.enviar_avisos, r.avisos)
    return _reserva(db, r.principal)


@router.get("/reservas/me", response_model=list[schemas.ReservaRead], tags=["Reservas"])
def mis_reservas(solo_activas: bool = True, db: Session = Depends(get_db),
                 socio: UsuarioToken = Depends(solo_socio)):
    return [_reserva(db, f) for f in servicio.listar_reservas(db, socio.num_socio, solo_activas=solo_activas)]


@router.get("/reservas/obra/{obra_id}", response_model=list[schemas.ReservaRead], tags=["Reservas"])
def lista_espera(obra_id: int, db: Session = Depends(get_db), _: UsuarioToken = Depends(solo_personal)):
    return [_reserva(db, f) for f in servicio.listar_reservas(db, obra_id=obra_id, solo_activas=True)]


@router.delete("/reservas/{reserva_id}", response_model=schemas.ReservaRead, tags=["Reservas"])
def cancelar_reserva(reserva_id: int, tareas: BackgroundTasks, db: Session = Depends(get_db),
                     usuario: UsuarioToken = Depends(requiere_roles("socio", "bibliotecario"))):
    """RF-05. Si tenía un ejemplar apartado, pasa al siguiente de la lista."""
    r = servicio.cancelar_reserva(db, usuario, reserva_id)
    tareas.add_task(servicio.enviar_avisos, r.avisos)
    return _reserva(db, r.principal)


@router.post("/reservas/expirar", response_model=list[schemas.ReservaRead], tags=["Reservas"])
def expirar_reservas(tareas: BackgroundTasks, db: Session = Depends(get_db),
                     _: UsuarioToken = Depends(personal_o_servicio)):
    """Caduca ahora las reservas de más de 48 h (el servicio también lo hace solo cada cierto tiempo)."""
    resultados = servicio.expirar_reservas(db)
    tareas.add_task(servicio.enviar_avisos, [a for r in resultados for a in r.avisos])
    return [_reserva(db, r.principal) for r in resultados]


# ---------------------------------------------------------------------- #
# Multas y estadísticas
# ---------------------------------------------------------------------- #
@router.get("/multas/me", response_model=list[schemas.MultaRead], tags=["Multas"])
def mis_multas(solo_pendientes: bool = False, db: Session = Depends(get_db),
               socio: UsuarioToken = Depends(solo_socio)):
    return servicio.listar_multas(db, socio.num_socio, solo_pendientes)


@router.get("/multas", response_model=list[schemas.MultaRead], tags=["Multas"])
def listar_multas(num_socio: str | None = None, solo_pendientes: bool = False, db: Session = Depends(get_db),
                  _: UsuarioToken = Depends(solo_personal)):
    return servicio.listar_multas(db, num_socio, solo_pendientes)


@router.post("/multas/{multa_id}/pago", response_model=schemas.MultaRead, tags=["Multas"])
def pagar_multa(multa_id: int, db: Session = Depends(get_db), _: UsuarioToken = Depends(solo_personal)):
    """El pago se registra en el mostrador (el pago online quedó fuera del alcance)."""
    return servicio.pagar_multa(db, multa_id)


@router.get("/estadisticas", tags=["Estadísticas"])
def estadisticas(desde: date | None = None, hasta: date | None = None, db: Session = Depends(get_db),
                 admin: UsuarioToken = Depends(requiere_roles("administrador"))):
    """RF-15. Por defecto, los últimos 30 días."""
    hasta = hasta or date.today()
    desde = desde or hasta - timedelta(days=30)
    return servicio.estadisticas(db, admin, desde, hasta)


@router.get("/reglas", response_model=schemas.Reglas, tags=["General"])
def reglas():
    """Reglas de préstamo vigentes (públicas)."""
    return schemas.Reglas()
