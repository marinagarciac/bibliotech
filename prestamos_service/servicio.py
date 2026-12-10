"""Lógica del servicio de Préstamos: préstamos, devoluciones, renovaciones,
reservas y multas.

Implementa las tres secuencias del diseño (Entrega 1):
  - Secuencia 1, registrar préstamo  -> registrar_prestamo()
  - Secuencia 2, registrar devolución -> registrar_devolucion()
  - Secuencia 3, reservar obra        -> reservar()

Como los datos están repartidos entre servicios no hay una transacción única.
Seguimos siempre el mismo orden: primero se comprueban las reglas en el
dominio, después se cambia el estado del ejemplar en Catálogo (con
estado_esperado, para no pisar a nadie) y por último se guarda aquí. Si el
guardado local falla, se deshace el cambio en Catálogo (compensación).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy.orm import Session

from comun.config import settings
from comun.http import ClienteServicio
from comun.seguridad import UsuarioToken
from dominio import (
    Administrador,
    BiblioError,
    ConflictoError,
    Ejemplar,
    EstadoEjemplar,
    EstadoReserva,
    NoEncontradoError,
    OperacionNoPermitidaError,
    Socio,
)

from .models import MultaDB, PrestamoDB, ReservaDB
from .referencias import (
    empleado_desde_token,
    multa_a_dominio,
    obra_ref,
    prestamo_a_dominio,
    reserva_a_dominio,
    socio_desde_auth,
    socio_referencia,
)

log = logging.getLogger("prestamos")

auth = ClienteServicio("usuarios", settings.auth_url, origen="prestamos")
catalogo = ClienteServicio("catálogo", settings.catalogo_url, origen="prestamos")
notificaciones = ClienteServicio("notificaciones", settings.notificaciones_url, origen="prestamos")

ESTADOS_ACTIVOS = (EstadoReserva.PENDIENTE.value, EstadoReserva.DISPONIBLE.value)


class SocioNoPuedeReservarError(OperacionNoPermitidaError):
    """El socio está bloqueado, tiene multas o llegó al límite (se responde 403)."""


@dataclass
class Aviso:
    """Notificación que se manda DESPUÉS de responder (en segundo plano)."""
    tipo: str
    num_socio: str
    asunto: str
    mensaje: str


@dataclass
class Resultado:
    principal: object
    multa: MultaDB | None = None
    reserva_avisada: ReservaDB | None = None
    avisos: list[Aviso] = field(default_factory=list)


# ---------------------------------------------------------------------- #
# Llamadas a otros servicios
# ---------------------------------------------------------------------- #
def ficha_socio(num_socio: str) -> dict:
    return auth.json_o_error(auth.peticion("GET", f"/socios/{num_socio}"))


def cambiar_estado_ejemplar(codigo: str, nuevo: EstadoEjemplar, esperado: EstadoEjemplar) -> None:
    catalogo.json_o_error(catalogo.peticion(
        "PATCH", f"/ejemplares/{codigo}/estado",
        json={"estado": nuevo.value, "estado_esperado": esperado.value},
    ))


def enviar_avisos(avisos: list[Aviso]) -> None:
    """Manda los avisos a Notificaciones. Si no responde, se registra y se sigue
    (RNF-05: los préstamos no dependen de las notificaciones)."""
    for aviso in avisos:
        try:
            notificaciones.json_o_error(notificaciones.peticion("POST", "/notificaciones", json={
                "tipo": aviso.tipo, "num_socio": aviso.num_socio,
                "asunto": aviso.asunto, "mensaje": aviso.mensaje,
            }))
        except BiblioError as e:
            log.warning("No se pudo enviar el aviso '%s' a %s: %s", aviso.tipo, aviso.num_socio, e)


def _aviso_reserva(fila: ReservaDB) -> Aviso:
    hasta = fila.fecha_expiracion.strftime("%d/%m/%Y %H:%M") if fila.fecha_expiracion else "-"
    return Aviso("reserva_disponible", fila.num_socio, f"Tu reserva de «{fila.titulo_obra}» ya está disponible",
                 f"Tienes apartado el ejemplar {fila.codigo_barras}. Puedes recogerlo hasta el {hasta}.")


# ---------------------------------------------------------------------- #
# Carga de datos locales en objetos del dominio
# ---------------------------------------------------------------------- #
def cargar_socio(db: Session, num_socio: str, datos_auth: dict | None = None) -> Socio:
    """Socio del dominio con sus préstamos activos, multas pendientes y reservas activas."""
    socio = socio_desde_auth(datos_auth) if datos_auth else socio_referencia(num_socio)
    for fila in db.query(PrestamoDB).filter(PrestamoDB.num_socio == num_socio,
                                            PrestamoDB.fecha_devolucion.is_(None)):
        socio.añadir_prestamo(prestamo_a_dominio(fila, socio))
    for fila in db.query(MultaDB).filter(MultaDB.num_socio == num_socio, MultaDB.pagada.is_(False)):
        socio.añadir_multa(multa_a_dominio(fila, socio))
    for fila in db.query(ReservaDB).filter(ReservaDB.num_socio == num_socio,
                                           ReservaDB.estado.in_(ESTADOS_ACTIVOS)):
        socio.añadir_reserva(reserva_a_dominio(fila, socio, obra_ref(fila.obra_id, fila.titulo_obra)))
    return socio


def _cargar_lista_espera(db: Session, obra) -> dict[int, ReservaDB]:
    """Añade a la obra sus reservas pendientes y devuelve {id: fila} para guardarlas después."""
    filas = (db.query(ReservaDB)
             .filter(ReservaDB.obra_id == obra.id, ReservaDB.estado == EstadoReserva.PENDIENTE.value)
             .order_by(ReservaDB.fecha_reserva, ReservaDB.id).all())
    for fila in filas:
        reserva_a_dominio(fila, socio_referencia(fila.num_socio), obra)
    return {f.id: f for f in filas}


def _guardar_reserva(fila: ReservaDB, reserva) -> None:
    fila.estado = reserva.estado.value
    fila.fecha_expiracion = reserva.fecha_expiracion
    fila.codigo_barras = reserva.ejemplar.codigo_barras if reserva.ejemplar else None


def get_prestamo(db: Session, prestamo_id: int) -> PrestamoDB:
    fila = db.get(PrestamoDB, prestamo_id)
    if fila is None:
        raise NoEncontradoError(f"No existe el préstamo {prestamo_id}")
    return fila


def get_reserva(db: Session, reserva_id: int) -> ReservaDB:
    fila = db.get(ReservaDB, reserva_id)
    if fila is None:
        raise NoEncontradoError(f"No existe la reserva {reserva_id}")
    return fila


def _compensar(codigo: str, volver_a: EstadoEjemplar, desde: EstadoEjemplar) -> None:
    try:
        cambiar_estado_ejemplar(codigo, volver_a, desde)
    except BiblioError as e:  # se deja en el log para revisarlo a mano
        log.error("No se pudo deshacer el estado del ejemplar %s: %s", codigo, e)


# ---------------------------------------------------------------------- #
# Secuencia 1: registrar préstamo (RF-08, RF-09)
# ---------------------------------------------------------------------- #
def registrar_prestamo(db: Session, empleado: UsuarioToken, num_socio: str, codigo_barras: str) -> Resultado:
    socio = cargar_socio(db, num_socio, ficha_socio(num_socio))

    datos_ej = catalogo.json_o_error(catalogo.peticion("GET", f"/ejemplares/{codigo_barras}"))
    obra = obra_ref(datos_ej["obra"]["id"], datos_ej["obra"]["titulo"])
    ejemplar = Ejemplar(datos_ej["codigo_barras"], datos_ej.get("ubicacion") or "",
                        EstadoEjemplar(datos_ej["estado"]))
    obra.añadir_ejemplar(ejemplar)
    estado_inicial = ejemplar.estado

    # Las reglas (socio activo, <3 préstamos, sin multas, ejemplar libre o
    # reservado para él) las comprueba el dominio
    bibliotecario = empleado_desde_token(empleado)
    prestamo = bibliotecario.registrar_prestamo(socio, ejemplar)

    cambiar_estado_ejemplar(codigo_barras, EstadoEjemplar.PRESTADO, estado_inicial)
    try:
        fila = PrestamoDB(num_socio=num_socio, codigo_barras=codigo_barras, obra_id=obra.id,
                          titulo_obra=obra.titulo, bibliotecario_id=empleado.id,
                          fecha_inicio=prestamo.fecha_inicio, fecha_vencimiento=prestamo.fecha_vencimiento,
                          renovaciones=0)
        db.add(fila)
        # Si venía a recoger una reserva, el dominio la ha marcado COMPLETADA
        for reserva in socio.reservas:
            if reserva.estado == EstadoReserva.COMPLETADA:
                _guardar_reserva(db.get(ReservaDB, reserva.id), reserva)
        db.commit()
    except Exception:
        db.rollback()
        _compensar(codigo_barras, estado_inicial, EstadoEjemplar.PRESTADO)
        raise
    db.refresh(fila)
    return Resultado(principal=fila)


# ---------------------------------------------------------------------- #
# Secuencia 2: registrar devolución (RF-10, RF-11)
# ---------------------------------------------------------------------- #
def registrar_devolucion(db: Session, empleado: UsuarioToken, prestamo_id: int,
                         fecha: date | None = None) -> Resultado:
    fila = get_prestamo(db, prestamo_id)
    if fila.fecha_devolucion is not None:
        raise ConflictoError(f"El préstamo {prestamo_id} ya se devolvió el {fila.fecha_devolucion}")

    obra = obra_ref(fila.obra_id, fila.titulo_obra)
    reservas_filas = _cargar_lista_espera(db, obra)
    prestamo = prestamo_a_dominio(fila, socio_referencia(fila.num_socio), obra)

    bibliotecario = empleado_desde_token(empleado)
    multa = bibliotecario.registrar_devolucion(prestamo, fecha)  # cierra, multa y reserva
    nuevo_estado = prestamo.ejemplar.estado  # DISPONIBLE o RESERVADO

    cambiar_estado_ejemplar(fila.codigo_barras, nuevo_estado, EstadoEjemplar.PRESTADO)
    resultado = Resultado(principal=fila)
    try:
        fila.fecha_devolucion = prestamo.fecha_devolucion
        if multa is not None:
            resultado.multa = MultaDB(prestamo_id=fila.id, num_socio=fila.num_socio,
                                      importe=multa.importe, fecha=multa.fecha)
            db.add(resultado.multa)
            resultado.avisos.append(Aviso(
                "multa", fila.num_socio, "Multa por retraso en la devolución",
                f"Has devuelto «{fila.titulo_obra}» con {prestamo.dias_retraso()} día(s) de retraso. "
                f"Importe: {multa.importe:.2f} €. Hasta que la pagues no podrás llevarte más préstamos."))
        for reserva in obra.reservas:
            if reserva.estado == EstadoReserva.DISPONIBLE:
                fila_reserva = reservas_filas[reserva.id]
                _guardar_reserva(fila_reserva, reserva)
                resultado.reserva_avisada = fila_reserva
        db.commit()
    except Exception:
        db.rollback()
        _compensar(fila.codigo_barras, EstadoEjemplar.PRESTADO, nuevo_estado)
        raise
    db.refresh(fila)
    if resultado.multa is not None:
        db.refresh(resultado.multa)
    if resultado.reserva_avisada is not None:
        db.refresh(resultado.reserva_avisada)
        resultado.avisos.append(_aviso_reserva(resultado.reserva_avisada))
    return resultado


# ---------------------------------------------------------------------- #
# Renovación (RF-07)
# ---------------------------------------------------------------------- #
def renovar(db: Session, usuario: UsuarioToken, prestamo_id: int) -> PrestamoDB:
    fila = get_prestamo(db, prestamo_id)
    if not usuario.tiene_rol("bibliotecario") and usuario.num_socio != fila.num_socio:
        raise NoEncontradoError(f"No existe el préstamo {prestamo_id}")  # no revelamos préstamos ajenos
    socio = cargar_socio(db, fila.num_socio)
    obra = obra_ref(fila.obra_id, fila.titulo_obra)
    _cargar_lista_espera(db, obra)
    prestamo = prestamo_a_dominio(fila, socio, obra)
    prestamo.renovar()
    fila.fecha_vencimiento = prestamo.fecha_vencimiento
    fila.renovaciones = prestamo.renovaciones
    db.commit()
    db.refresh(fila)
    return fila


# ---------------------------------------------------------------------- #
# Secuencia 3: reservar obra (RF-04)
# ---------------------------------------------------------------------- #
def reservar(db: Session, usuario: UsuarioToken, obra_id: int) -> Resultado:
    num_socio = usuario.num_socio
    socio = cargar_socio(db, num_socio, ficha_socio(num_socio))
    if any(p.ejemplar.obra.id == obra_id for p in socio.prestamos_activos()):
        raise ConflictoError("Ya tienes esta obra en préstamo")

    datos_obra = catalogo.json_o_error(catalogo.peticion("GET", f"/obras/{obra_id}"))
    obra = obra_ref(datos_obra["id"], datos_obra["titulo"])
    for e in datos_obra["ejemplares"]:
        obra.añadir_ejemplar(Ejemplar(e["codigo_barras"], e.get("ubicacion") or "", EstadoEjemplar(e["estado"])))
    if not obra.ejemplares or all(e.estado == EstadoEjemplar.BAJA for e in obra.ejemplares):
        raise ConflictoError("Esta obra no tiene ejemplares que se puedan reservar")
    _cargar_lista_espera(db, obra)

    try:
        reserva = socio.reservar(obra)
    except ConflictoError:
        raise
    except OperacionNoPermitidaError as e:
        raise SocioNoPuedeReservarError(str(e)) from e

    # Si hay un ejemplar libre se aparta 48 h; si no, a la lista de espera
    for ejemplar in obra.ejemplares_disponibles():
        try:
            cambiar_estado_ejemplar(ejemplar.codigo_barras, EstadoEjemplar.RESERVADO, EstadoEjemplar.DISPONIBLE)
        except ConflictoError:
            continue  # otro se lo ha llevado justo ahora; probamos con el siguiente
        reserva.marcar_disponible(ejemplar)
        break

    fila = ReservaDB(num_socio=num_socio, obra_id=obra.id, titulo_obra=obra.titulo,
                     fecha_reserva=reserva.fecha_reserva)
    _guardar_reserva(fila, reserva)
    try:
        db.add(fila)
        db.commit()
    except Exception:
        db.rollback()
        if reserva.ejemplar is not None:
            _compensar(reserva.ejemplar.codigo_barras, EstadoEjemplar.DISPONIBLE, EstadoEjemplar.RESERVADO)
        raise
    db.refresh(fila)
    resultado = Resultado(principal=fila)
    if fila.estado == EstadoReserva.DISPONIBLE.value:
        resultado.avisos.append(_aviso_reserva(fila))
    return resultado


def posicion_en_lista(db: Session, fila: ReservaDB) -> int | None:
    if fila.estado != EstadoReserva.PENDIENTE.value:
        return None
    delante = (db.query(ReservaDB)
               .filter(ReservaDB.obra_id == fila.obra_id, ReservaDB.estado == EstadoReserva.PENDIENTE.value,
                       (ReservaDB.fecha_reserva < fila.fecha_reserva)
                       | ((ReservaDB.fecha_reserva == fila.fecha_reserva) & (ReservaDB.id < fila.id)))
               .count())
    return delante + 1


# ---------------------------------------------------------------------- #
# Cancelar (RF-05) y caducar reservas
# ---------------------------------------------------------------------- #
def _cerrar_reserva(db: Session, fila: ReservaDB, accion: str, ahora: datetime | None = None) -> Resultado:
    """Cancela o expira una reserva y pasa el ejemplar al siguiente de la lista."""
    obra = obra_ref(fila.obra_id, fila.titulo_obra)
    reservas_filas = _cargar_lista_espera(db, obra)
    reserva = reserva_a_dominio(fila, socio_referencia(fila.num_socio), obra)

    ejemplar = reserva.cancelar() if accion == "cancelar" else reserva.expirar(ahora)
    resultado = Resultado(principal=fila)
    if ejemplar is not None:
        ejemplar.cambiar_estado(EstadoEjemplar.DISPONIBLE)
        siguiente = obra.siguiente_reserva()
        if siguiente is not None:
            # El ejemplar sigue apartado en Catálogo, solo cambia de dueño
            siguiente.marcar_disponible(ejemplar, ahora)
            fila_sig = reservas_filas[siguiente.id]
            _guardar_reserva(fila_sig, siguiente)
            resultado.reserva_avisada = fila_sig
        else:
            cambiar_estado_ejemplar(ejemplar.codigo_barras, EstadoEjemplar.DISPONIBLE, EstadoEjemplar.RESERVADO)
    fila.estado = reserva.estado.value
    db.commit()
    db.refresh(fila)
    if resultado.reserva_avisada is not None:
        db.refresh(resultado.reserva_avisada)
        resultado.avisos.append(_aviso_reserva(resultado.reserva_avisada))
    return resultado


def cancelar_reserva(db: Session, usuario: UsuarioToken, reserva_id: int) -> Resultado:
    fila = get_reserva(db, reserva_id)
    if not usuario.tiene_rol("bibliotecario") and usuario.num_socio != fila.num_socio:
        raise NoEncontradoError(f"No existe la reserva {reserva_id}")
    return _cerrar_reserva(db, fila, "cancelar")


def expirar_reservas(db: Session, ahora: datetime | None = None) -> list[Resultado]:
    """Caduca las reservas con ejemplar apartado que pasaron de las 48 horas."""
    ahora = ahora or datetime.now()
    caducadas = (db.query(ReservaDB)
                 .filter(ReservaDB.estado == EstadoReserva.DISPONIBLE.value,
                         ReservaDB.fecha_expiracion < ahora)
                 .order_by(ReservaDB.fecha_expiracion).all())
    resultados = []
    for fila in caducadas:
        try:
            resultados.append(_cerrar_reserva(db, fila, "expirar", ahora))
        except BiblioError as e:
            db.rollback()
            log.warning("No se pudo caducar la reserva %s: %s", fila.id, e)
    return resultados


# ---------------------------------------------------------------------- #
# Multas
# ---------------------------------------------------------------------- #
def pagar_multa(db: Session, multa_id: int) -> MultaDB:
    fila = db.get(MultaDB, multa_id)
    if fila is None:
        raise NoEncontradoError(f"No existe la multa {multa_id}")
    multa = multa_a_dominio(fila, socio_referencia(fila.num_socio))
    multa.pagar()
    fila.pagada, fila.fecha_pago = multa.pagada, multa.fecha_pago
    db.commit()
    db.refresh(fila)
    return fila


# ---------------------------------------------------------------------- #
# Consultas
# ---------------------------------------------------------------------- #
def listar_prestamos(db: Session, num_socio: str | None = None, solo_activos: bool = False,
                     solo_vencidos: bool = False, skip: int = 0, limit: int = 50) -> list[PrestamoDB]:
    q = db.query(PrestamoDB)
    if num_socio:
        q = q.filter(PrestamoDB.num_socio == num_socio)
    if solo_activos or solo_vencidos:
        q = q.filter(PrestamoDB.fecha_devolucion.is_(None))
    if solo_vencidos:
        q = q.filter(PrestamoDB.fecha_vencimiento < date.today())
    return q.order_by(PrestamoDB.fecha_inicio.desc(), PrestamoDB.id.desc()).offset(skip).limit(limit).all()


def listar_multas(db: Session, num_socio: str | None = None, solo_pendientes: bool = False) -> list[MultaDB]:
    q = db.query(MultaDB)
    if num_socio:
        q = q.filter(MultaDB.num_socio == num_socio)
    if solo_pendientes:
        q = q.filter(MultaDB.pagada.is_(False))
    return q.order_by(MultaDB.fecha.desc(), MultaDB.id.desc()).all()


def listar_reservas(db: Session, num_socio: str | None = None, obra_id: int | None = None,
                    solo_activas: bool = False) -> list[ReservaDB]:
    q = db.query(ReservaDB)
    if num_socio:
        q = q.filter(ReservaDB.num_socio == num_socio)
    if obra_id:
        q = q.filter(ReservaDB.obra_id == obra_id)
    if solo_activas:
        q = q.filter(ReservaDB.estado.in_(ESTADOS_ACTIVOS))
    return q.order_by(ReservaDB.fecha_reserva, ReservaDB.id).all()


def resumen_socio(db: Session, num_socio: str) -> dict:
    socio = cargar_socio(db, num_socio)
    return {
        "num_socio": num_socio,
        "prestamos_activos": len(socio.prestamos_activos()),
        "prestamos_vencidos": sum(1 for p in socio.prestamos_activos() if p.esta_vencido()),
        "multas_pendientes": len(socio.multas_pendientes()),
        "importe_pendiente": round(sum(m.importe for m in socio.multas_pendientes()), 2),
        "reservas_activas": len(socio.reservas),
        "puede_tomar_prestado": socio.puede_tomar_prestado(),
    }


def estadisticas(db: Session, admin_token: UsuarioToken, desde: date, hasta: date) -> dict:
    """RF-15. El cálculo lo hace Administrador.generar_informe() del dominio."""
    admin = empleado_desde_token(admin_token)
    if not isinstance(admin, Administrador):
        raise OperacionNoPermitidaError("Solo un administrador puede ver las estadísticas")

    obras, socios = {}, {}
    prestamos = []
    for f in db.query(PrestamoDB).filter(PrestamoDB.fecha_inicio >= desde, PrestamoDB.fecha_inicio <= hasta):
        obra = obras.setdefault(f.obra_id, obra_ref(f.obra_id, f.titulo_obra))
        socio = socios.setdefault(f.num_socio, socio_referencia(f.num_socio))
        prestamos.append(prestamo_a_dominio(f, socio, obra))
    multas = [multa_a_dominio(f, socios.setdefault(f.num_socio, socio_referencia(f.num_socio)))
              for f in db.query(MultaDB).filter((MultaDB.pagada.is_(False))
                                                | ((MultaDB.fecha_pago >= desde) & (MultaDB.fecha_pago <= hasta)))]

    informe = admin.generar_informe(desde, hasta, prestamos, multas)
    informe["prestamos_activos_ahora"] = db.query(PrestamoDB).filter(PrestamoDB.fecha_devolucion.is_(None)).count()
    try:
        informe["usuarios"] = auth.json_o_error(auth.peticion("GET", "/usuarios/resumen"))
    except BiblioError as e:
        log.warning("Estadísticas sin datos de usuarios: %s", e)
        informe["usuarios"] = None
    return informe
