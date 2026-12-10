"""Operaciones del servicio de Auth.

Patrón que seguimos en todos los servicios:
  1. se lee la fila de la base de datos,
  2. se convierte en un objeto del dominio (a_dominio),
  3. se llama al método de negocio del dominio (bloquear, dar_de_baja...),
  4. se vuelcan los cambios a la fila y se hace commit (volcar).
Así las reglas viven en un solo sitio (dominio/) y aquí solo hay persistencia.
"""

from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from comun.config import settings
from comun.http import ClienteServicio
from dominio import (
    Administrador,
    Bibliotecario,
    ConflictoError,
    EstadoSocio,
    NoEncontradoError,
    OperacionNoPermitidaError,
    Rol,
    Socio,
    Usuario,
)

from .models import UsuarioDB

prestamos = ClienteServicio("préstamos", settings.prestamos_url, origen="auth")


# ---------------------------------------------------------------------- #
# Conversión fila <-> dominio
# ---------------------------------------------------------------------- #
def a_dominio(fila: UsuarioDB) -> Usuario:
    comunes = dict(id=fila.id, nombre=fila.nombre, email=fila.email,
                   password_hash=fila.password_hash, activo=fila.activo)
    if fila.rol == Rol.SOCIO:
        socio = Socio(**comunes, num_socio=fila.num_socio, fecha_alta=fila.fecha_alta)
        if fila.estado == EstadoSocio.BLOQUEADO:
            socio.bloquear(fila.motivo_bloqueo or "")
        elif fila.estado == EstadoSocio.BAJA:
            socio.dar_de_baja()
        return socio
    if fila.rol == Rol.ADMINISTRADOR:
        return Administrador(**comunes, num_empleado=fila.num_empleado, turno=fila.turno,
                             nivel_acceso=fila.nivel_acceso or 1)
    if fila.rol == Rol.BIBLIOTECARIO:
        return Bibliotecario(**comunes, num_empleado=fila.num_empleado, turno=fila.turno)
    raise ValueError(f"Rol desconocido en la base de datos: {fila.rol}")


def volcar(fila: UsuarioDB, usuario: Usuario) -> None:
    fila.nombre = usuario.nombre
    fila.email = usuario.email
    fila.password_hash = usuario.password_hash
    fila.activo = usuario.activo
    if isinstance(usuario, Socio):
        fila.estado = usuario.estado.value
        fila.motivo_bloqueo = usuario.motivo_bloqueo
    if isinstance(usuario, Bibliotecario):
        fila.turno = usuario.turno


# ---------------------------------------------------------------------- #
# Consultas
# ---------------------------------------------------------------------- #
def get_fila_por_email(db: Session, email: str) -> UsuarioDB | None:
    return db.query(UsuarioDB).filter(UsuarioDB.email == email.strip().lower()).first()


def get_fila(db: Session, usuario_id: int) -> UsuarioDB:
    fila = db.get(UsuarioDB, usuario_id)
    if fila is None:
        raise NoEncontradoError(f"Usuario con id {usuario_id} no encontrado")
    return fila


def get_fila_socio(db: Session, num_socio: str) -> UsuarioDB:
    fila = db.query(UsuarioDB).filter(UsuarioDB.num_socio == num_socio).first()
    if fila is None:
        raise NoEncontradoError(f"No existe el socio {num_socio}")
    return fila


def autenticar(db: Session, email: str, password: str) -> Usuario | None:
    """Devuelve el usuario si email y contraseña son correctos y la cuenta está activa."""
    fila = get_fila_por_email(db, email)
    if fila is None:
        return None
    usuario = a_dominio(fila)
    if not usuario.verificar_password(password) or not usuario.activo:
        return None
    return usuario


def listar_socios(db: Session, estado: str | None = None, texto: str | None = None,
                  skip: int = 0, limit: int = 50) -> list[Usuario]:
    q = db.query(UsuarioDB).filter(UsuarioDB.rol == Rol.SOCIO)
    if estado:
        q = q.filter(UsuarioDB.estado == estado.upper())
    if texto:
        patron = f"%{texto.strip().lower()}%"
        q = q.filter(func.lower(UsuarioDB.nombre).like(patron) | UsuarioDB.email.like(patron)
                     | UsuarioDB.num_socio.like(f"%{texto.strip().upper()}%"))
    return [a_dominio(f) for f in q.order_by(UsuarioDB.id).offset(skip).limit(limit)]


def listar_empleados(db: Session) -> list[Usuario]:
    filas = (db.query(UsuarioDB)
             .filter(UsuarioDB.rol.in_([Rol.BIBLIOTECARIO, Rol.ADMINISTRADOR]))
             .order_by(UsuarioDB.id))
    return [a_dominio(f) for f in filas]


def resumen(db: Session) -> dict:
    def contar(*condiciones):
        return db.query(func.count(UsuarioDB.id)).filter(*condiciones).scalar()

    return {
        "socios_activos": contar(UsuarioDB.rol == Rol.SOCIO, UsuarioDB.estado == EstadoSocio.ACTIVO),
        "socios_bloqueados": contar(UsuarioDB.rol == Rol.SOCIO, UsuarioDB.estado == EstadoSocio.BLOQUEADO),
        "socios_baja": contar(UsuarioDB.rol == Rol.SOCIO, UsuarioDB.estado == EstadoSocio.BAJA),
        "empleados_activos": contar(UsuarioDB.rol != Rol.SOCIO, UsuarioDB.activo.is_(True)),
    }


# ---------------------------------------------------------------------- #
# Altas
# ---------------------------------------------------------------------- #
def _comprobar_email_libre(db: Session, email: str) -> None:
    if get_fila_por_email(db, email) is not None:
        raise ConflictoError(f"Ya existe un usuario con el email '{email.strip().lower()}'")


def _siguiente_numero(db: Session, columna, prefijo: str, cifras: int) -> str:
    """Siguiente número correlativo (S-00001, S-00002... / E-0001...).

    Socios y empleados llevan su propia numeración, independiente del id interno.
    """
    ultimo = db.query(func.max(columna)).filter(columna.like(f"{prefijo}-%")).scalar()
    siguiente = int(ultimo.split("-")[1]) + 1 if ultimo else 1
    return f"{prefijo}-{siguiente:0{cifras}d}"


def registrar_socio(db: Session, nombre: str, email: str, password: str) -> Usuario:
    _comprobar_email_libre(db, email)
    fila = UsuarioDB(rol=Rol.SOCIO.value, nombre=nombre, email=email.strip().lower(),
                     password_hash=Usuario.hashear_password(password),
                     estado=EstadoSocio.ACTIVO.value,
                     num_socio=_siguiente_numero(db, UsuarioDB.num_socio, "S", 5))
    db.add(fila)
    db.commit()
    db.refresh(fila)
    return a_dominio(fila)


def crear_empleado(db: Session, nombre: str, email: str, password: str, rol: str,
                   turno: str = "mañana", nivel_acceso: int = 1) -> Usuario:
    _comprobar_email_libre(db, email)
    fila = UsuarioDB(rol=rol, nombre=nombre, email=email.strip().lower(),
                     password_hash=Usuario.hashear_password(password), turno=turno,
                     nivel_acceso=nivel_acceso if rol == Rol.ADMINISTRADOR else None,
                     num_empleado=_siguiente_numero(db, UsuarioDB.num_empleado, "E", 4), fecha_alta=None)
    db.add(fila)
    db.commit()
    db.refresh(fila)
    return a_dominio(fila)


# ---------------------------------------------------------------------- #
# Cambios de estado (todos pasan por el dominio)
# ---------------------------------------------------------------------- #
def _guardar(db: Session, fila: UsuarioDB, usuario: Usuario) -> Usuario:
    volcar(fila, usuario)
    db.commit()
    db.refresh(fila)
    return a_dominio(fila)


def bloquear_socio(db: Session, num_socio: str, motivo: str) -> Usuario:
    fila = get_fila_socio(db, num_socio)
    socio = a_dominio(fila)
    socio.bloquear(motivo)
    return _guardar(db, fila, socio)


def desbloquear_socio(db: Session, num_socio: str) -> Usuario:
    fila = get_fila_socio(db, num_socio)
    socio = a_dominio(fila)
    socio.desbloquear()
    return _guardar(db, fila, socio)


def cambiar_password(db: Session, usuario_id: int, actual: str, nueva: str) -> None:
    fila = get_fila(db, usuario_id)
    usuario = a_dominio(fila)
    if not usuario.verificar_password(actual):
        raise OperacionNoPermitidaError("La contraseña actual no es correcta")
    usuario.cambiar_password(nueva)
    _guardar(db, fila, usuario)


def dar_de_baja_socio(db: Session, usuario_id: int) -> None:
    """Baja voluntaria con anonimización de datos personales (RGPD, RNF-09).

    Los préstamos y multas los tiene el servicio de Préstamos, así que antes
    le preguntamos si el socio tiene algo pendiente.
    """
    fila = get_fila(db, usuario_id)
    socio = a_dominio(fila)
    if not isinstance(socio, Socio):
        raise OperacionNoPermitidaError("Solo los socios pueden darse de baja por esta vía")
    datos = prestamos.json_o_error(prestamos.peticion("GET", f"/prestamos/socio/{socio.num_socio}/resumen"))
    if datos["prestamos_activos"] > 0:
        raise OperacionNoPermitidaError("No puedes darte de baja con préstamos sin devolver")
    if datos["multas_pendientes"] > 0:
        raise OperacionNoPermitidaError("No puedes darte de baja con multas pendientes")
    socio.dar_de_baja()
    volcar(fila, socio)
    # Anonimizamos: se queda el número de socio (lo usa el historial) pero no
    # el nombre ni el email, y la contraseña deja de servir
    fila.nombre = "Socio dado de baja"
    fila.email = f"baja-{fila.id}@bibliotech.invalid"
    fila.password_hash = Usuario.hashear_password(f"baja-{fila.id}-{fila.creado.timestamp()}")
    db.commit()


def gestionar_empleado(db: Session, admin_id: int, empleado_id: int, turno: str | None,
                       activo: bool | None) -> Usuario:
    admin = a_dominio(get_fila(db, admin_id))
    if not isinstance(admin, Administrador):
        raise OperacionNoPermitidaError("Solo un administrador puede gestionar el personal")
    fila = get_fila(db, empleado_id)
    empleado = a_dominio(fila)
    if not isinstance(empleado, Bibliotecario):
        raise NoEncontradoError(f"El usuario {empleado_id} no es un empleado")
    admin.gestionar_empleado(empleado, turno=turno, activo=activo)
    return _guardar(db, fila, empleado)
