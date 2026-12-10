"""Préstamos, multas y reservas.

Aquí están las reglas de negocio "duras" de la biblioteca:
  - un préstamo dura 15 días y se puede renovar una sola vez;
  - cada día de retraso son 0,50 € de multa;
  - una reserva con ejemplar apartado caduca a las 48 horas.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from .enums import EstadoEjemplar, EstadoReserva
from .errores import OperacionNoPermitidaError


class Prestamo:
    DIAS_PRESTAMO = 15
    MAX_RENOVACIONES = 1

    def __init__(self, id: int | None, socio, ejemplar, bibliotecario=None,
                 fecha_inicio: date | None = None, fecha_vencimiento: date | None = None,
                 fecha_devolucion: date | None = None, renovaciones: int = 0) -> None:
        self.__id = id
        self.__socio = socio
        self.__ejemplar = ejemplar
        self.__bibliotecario = bibliotecario
        self.__fecha_inicio = fecha_inicio or date.today()
        self.__fecha_vencimiento = fecha_vencimiento or (
            self.__fecha_inicio + timedelta(days=Prestamo.DIAS_PRESTAMO)
        )
        self.__fecha_devolucion = fecha_devolucion
        self.__renovaciones = renovaciones
        self.multa: Multa | None = None  # "genera" 0..1

    @property
    def id(self):
        return self.__id

    @id.setter
    def id(self, valor: int) -> None:
        # Solo se asigna una vez, cuando la base de datos genera el identificador
        if self.__id is not None:
            raise AttributeError("El id del préstamo ya está asignado")
        self.__id = valor

    @property
    def socio(self):
        return self.__socio

    @property
    def ejemplar(self):
        return self.__ejemplar

    @property
    def bibliotecario(self):
        return self.__bibliotecario

    @property
    def fecha_inicio(self) -> date:
        return self.__fecha_inicio

    @property
    def fecha_vencimiento(self) -> date:
        return self.__fecha_vencimiento

    @property
    def fecha_devolucion(self) -> date | None:
        return self.__fecha_devolucion

    @property
    def renovaciones(self) -> int:
        return self.__renovaciones

    @property
    def activo(self) -> bool:
        return self.__fecha_devolucion is None

    def esta_vencido(self, hoy: date | None = None) -> bool:
        hoy = hoy or date.today()
        return self.activo and hoy > self.__fecha_vencimiento

    def dias_retraso(self, hoy: date | None = None) -> int:
        """Días de retraso a la devolución (o a hoy si todavía no se ha devuelto)."""
        referencia = self.__fecha_devolucion or hoy or date.today()
        return max(0, (referencia - self.__fecha_vencimiento).days)

    def renovar(self, hoy: date | None = None) -> None:
        """RF-07: una sola renovación, sin multas, sin reservas sobre la obra y sin
        haber vencido (si no, renovar serviría para esquivar la multa)."""
        if not self.activo:
            raise OperacionNoPermitidaError("El préstamo ya está cerrado")
        if self.__renovaciones >= Prestamo.MAX_RENOVACIONES:
            raise OperacionNoPermitidaError("Este préstamo ya se ha renovado una vez")
        if self.esta_vencido(hoy):
            raise OperacionNoPermitidaError("No se puede renovar un préstamo vencido")
        if self.__socio.tiene_multas_pendientes():
            raise OperacionNoPermitidaError("No se puede renovar con multas pendientes")
        obra = self.__ejemplar.obra
        if obra is not None and obra.siguiente_reserva() is not None:
            raise OperacionNoPermitidaError("Hay socios esperando esta obra; no se puede renovar")
        self.__fecha_vencimiento += timedelta(days=Prestamo.DIAS_PRESTAMO)
        self.__renovaciones += 1

    def cerrar(self, fecha: date | None = None) -> None:
        if not self.activo:
            raise OperacionNoPermitidaError("El préstamo ya estaba devuelto")
        fecha = fecha or date.today()
        if fecha < self.__fecha_inicio:
            raise ValueError("La devolución no puede ser anterior al inicio del préstamo")
        self.__fecha_devolucion = fecha

    def __str__(self) -> str:
        estado = "activo" if self.activo else f"devuelto el {self.__fecha_devolucion}"
        return (f"Préstamo [{self.__id}] {self.__ejemplar.codigo_barras} a {self.__socio.num_socio} "
                f"- vence {self.__fecha_vencimiento} ({estado})")


class Multa:
    IMPORTE_DIA = 0.50

    def __init__(self, id: int | None, prestamo: Prestamo | None, socio, importe: float,
                 fecha: date | None = None, pagada: bool = False,
                 fecha_pago: date | None = None) -> None:
        if importe <= 0:
            raise ValueError("El importe de una multa tiene que ser positivo")
        self.__id = id
        self.__prestamo = prestamo
        self.__socio = socio
        self.__importe = round(importe, 2)
        self.__fecha = fecha or date.today()
        self.__pagada = pagada
        self.__fecha_pago = fecha_pago
        if prestamo is not None:
            prestamo.multa = self

    @staticmethod
    def calcular(dias: int) -> float:
        """Método de clase del diagrama: importe de la multa según los días de retraso."""
        if dias < 0:
            raise ValueError("Los días de retraso no pueden ser negativos")
        return round(dias * Multa.IMPORTE_DIA, 2)

    @property
    def id(self):
        return self.__id

    @id.setter
    def id(self, valor: int) -> None:
        if self.__id is not None:
            raise AttributeError("El id de la multa ya está asignado")
        self.__id = valor

    @property
    def prestamo(self) -> Prestamo | None:
        return self.__prestamo

    @property
    def socio(self):
        return self.__socio

    @property
    def importe(self) -> float:
        return self.__importe

    @property
    def fecha(self) -> date:
        return self.__fecha

    @property
    def pagada(self) -> bool:
        return self.__pagada

    @property
    def fecha_pago(self) -> date | None:
        return self.__fecha_pago

    def pagar(self, fecha: date | None = None) -> None:
        if self.__pagada:
            raise OperacionNoPermitidaError("La multa ya está pagada")
        self.__pagada = True
        self.__fecha_pago = fecha or date.today()

    def __str__(self) -> str:
        estado = "pagada" if self.__pagada else "pendiente"
        return f"Multa [{self.__id}] {self.__importe:.2f} € ({estado})"


class Reserva:
    HORAS_RECOGIDA = 48

    def __init__(self, id: int | None, socio, obra, fecha_reserva: datetime | None = None,
                 fecha_expiracion: datetime | None = None,
                 estado: EstadoReserva = EstadoReserva.PENDIENTE, ejemplar=None) -> None:
        self.__id = id
        self.__socio = socio
        self.__obra = obra
        self.__fecha_reserva = fecha_reserva or datetime.now()
        self.__fecha_expiracion = fecha_expiracion
        self.__estado = EstadoReserva(estado)
        self.__ejemplar = ejemplar

    @property
    def id(self):
        return self.__id

    @id.setter
    def id(self, valor: int) -> None:
        if self.__id is not None:
            raise AttributeError("El id de la reserva ya está asignado")
        self.__id = valor

    @property
    def socio(self):
        return self.__socio

    @property
    def obra(self):
        return self.__obra

    @property
    def fecha_reserva(self) -> datetime:
        return self.__fecha_reserva

    @property
    def fecha_expiracion(self) -> datetime | None:
        return self.__fecha_expiracion

    @property
    def estado(self) -> EstadoReserva:
        return self.__estado

    @property
    def ejemplar(self):
        return self.__ejemplar

    def marcar_disponible(self, ejemplar, ahora: datetime | None = None) -> None:
        """Aparta un ejemplar para este socio durante 48 horas."""
        if self.__estado != EstadoReserva.PENDIENTE:
            raise OperacionNoPermitidaError("Solo se puede asignar ejemplar a una reserva pendiente")
        ejemplar.cambiar_estado(EstadoEjemplar.RESERVADO)
        ahora = ahora or datetime.now()
        self.__ejemplar = ejemplar
        self.__estado = EstadoReserva.DISPONIBLE
        self.__fecha_expiracion = ahora + timedelta(hours=Reserva.HORAS_RECOGIDA)

    def esta_caducada(self, ahora: datetime | None = None) -> bool:
        ahora = ahora or datetime.now()
        return (self.__estado == EstadoReserva.DISPONIBLE and self.__fecha_expiracion is not None
                and ahora > self.__fecha_expiracion)

    def _liberar(self, nuevo_estado: EstadoReserva):
        """Cierra la reserva y devuelve el ejemplar que tenía apartado (si lo había)."""
        ejemplar = self.__ejemplar
        self.__estado = nuevo_estado
        return ejemplar

    def cancelar(self):
        if self.__estado not in (EstadoReserva.PENDIENTE, EstadoReserva.DISPONIBLE):
            raise OperacionNoPermitidaError(f"No se puede cancelar una reserva {self.__estado.value}")
        return self._liberar(EstadoReserva.CANCELADA)

    def expirar(self, ahora: datetime | None = None):
        if not self.esta_caducada(ahora):
            raise OperacionNoPermitidaError("La reserva todavía no ha caducado")
        return self._liberar(EstadoReserva.EXPIRADA)

    def completar(self) -> None:
        if self.__estado != EstadoReserva.DISPONIBLE:
            raise OperacionNoPermitidaError("Solo se recoge una reserva que esté disponible")
        self.__estado = EstadoReserva.COMPLETADA

    def __str__(self) -> str:
        return f"Reserva [{self.__id}] {self.__obra.titulo} para {self.__socio.num_socio} ({self.__estado.value})"
