"""Cómo reconstruye este servicio los objetos del dominio.

Préstamos no guarda socios ni obras completos, solo referencias (número de
socio, id y título de la obra). Para poder usar las reglas del dominio
(Socio.puede_tomar_prestado, Bibliotecario.registrar_devolucion, etc.) montamos
objetos del dominio con lo que sabemos: lo que tenemos en nuestra base de
datos más lo que nos cuenta Auth o Catálogo cuando hace falta.
"""

from __future__ import annotations

from comun.seguridad import UsuarioToken
from dominio import (
    Administrador,
    Bibliotecario,
    Ejemplar,
    EstadoEjemplar,
    EstadoReserva,
    EstadoSocio,
    Multa,
    Obra,
    Prestamo,
    Reserva,
    Socio,
)

from .models import MultaDB, PrestamoDB, ReservaDB


class ObraRef(Obra):
    """Una obra vista desde Préstamos: id y título, sin los datos del catálogo."""

    TIPO = "referencia"

    def descripcion(self) -> str:
        return self.titulo


def socio_desde_auth(datos: dict) -> Socio:
    """Socio a partir de la ficha que devuelve el servicio de Auth."""
    socio = Socio(datos["id"], datos["nombre"], datos["email"], password_hash="",
                  num_socio=datos["num_socio"], activo=datos["activo"])
    if datos.get("estado") == EstadoSocio.BLOQUEADO:
        socio.bloquear(datos.get("motivo_bloqueo") or "")
    elif datos.get("estado") == EstadoSocio.BAJA:
        socio.dar_de_baja()
    return socio


def socio_referencia(num_socio: str) -> Socio:
    """Cuando solo conocemos el número de socio (p. ej. en una devolución)."""
    return Socio(None, f"Socio {num_socio}", None, "", num_socio=num_socio)


def empleado_desde_token(usuario: UsuarioToken) -> Bibliotecario:
    num = usuario.num_empleado or f"E-{usuario.id or 0:04d}"
    if usuario.rol == "administrador":
        return Administrador(usuario.id, usuario.nombre or "Administrador", usuario.email, "", num)
    return Bibliotecario(usuario.id, usuario.nombre or "Bibliotecario", usuario.email, "", num)


def obra_ref(obra_id: int, titulo: str) -> ObraRef:
    return ObraRef(obra_id, titulo)


def prestamo_a_dominio(fila: PrestamoDB, socio: Socio, obra: Obra | None = None) -> Prestamo:
    obra = obra or obra_ref(fila.obra_id, fila.titulo_obra)
    estado = EstadoEjemplar.PRESTADO if fila.fecha_devolucion is None else EstadoEjemplar.DISPONIBLE
    ejemplar = next((e for e in obra.ejemplares if e.codigo_barras == fila.codigo_barras), None)
    if ejemplar is None:
        ejemplar = Ejemplar(fila.codigo_barras, "", estado)
        obra.añadir_ejemplar(ejemplar)
    return Prestamo(fila.id, socio, ejemplar, fecha_inicio=fila.fecha_inicio,
                    fecha_vencimiento=fila.fecha_vencimiento,
                    fecha_devolucion=fila.fecha_devolucion, renovaciones=fila.renovaciones)


def multa_a_dominio(fila: MultaDB, socio: Socio, prestamo: Prestamo | None = None) -> Multa:
    return Multa(fila.id, prestamo, socio, fila.importe, fecha=fila.fecha, pagada=fila.pagada,
                 fecha_pago=fila.fecha_pago)


def reserva_a_dominio(fila: ReservaDB, socio: Socio, obra: Obra) -> Reserva:
    ejemplar = None
    if fila.codigo_barras:
        ejemplar = next((e for e in obra.ejemplares if e.codigo_barras == fila.codigo_barras), None)
        if ejemplar is None:
            ejemplar = Ejemplar(fila.codigo_barras, "", EstadoEjemplar.RESERVADO)
            obra.añadir_ejemplar(ejemplar)
    reserva = Reserva(fila.id, socio, obra, fecha_reserva=fila.fecha_reserva,
                      fecha_expiracion=fila.fecha_expiracion, estado=EstadoReserva(fila.estado),
                      ejemplar=ejemplar)
    obra.añadir_reserva(reserva)
    return reserva
