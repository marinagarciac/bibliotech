from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from dominio import Multa, Prestamo, Reserva, Socio


class PrestamoCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    num_socio: str = Field(..., min_length=3, max_length=20, examples=["S-00002"])
    codigo_barras: str = Field(..., min_length=3, max_length=40, examples=["EJ-000001"])


class DevolucionCreate(BaseModel):
    # Opcional: si no se indica, la devolución es hoy
    fecha: date | None = Field(default=None, examples=[None])


class ReservaCreate(BaseModel):
    obra_id: int = Field(..., ge=1, examples=[1])


class PrestamoRead(BaseModel):
    id: int
    num_socio: str
    codigo_barras: str
    obra_id: int
    titulo_obra: str
    fecha_inicio: date
    fecha_vencimiento: date
    fecha_devolucion: date | None
    renovaciones: int
    activo: bool
    vencido: bool
    dias_retraso: int

    @classmethod
    def desde_fila(cls, f) -> "PrestamoRead":
        hoy = date.today()
        dias = max(0, ((f.fecha_devolucion or hoy) - f.fecha_vencimiento).days)
        return cls(id=f.id, num_socio=f.num_socio, codigo_barras=f.codigo_barras, obra_id=f.obra_id,
                   titulo_obra=f.titulo_obra, fecha_inicio=f.fecha_inicio,
                   fecha_vencimiento=f.fecha_vencimiento, fecha_devolucion=f.fecha_devolucion,
                   renovaciones=f.renovaciones, activo=f.fecha_devolucion is None,
                   vencido=f.fecha_devolucion is None and hoy > f.fecha_vencimiento, dias_retraso=dias)


class MultaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    prestamo_id: int
    num_socio: str
    importe: float
    fecha: date
    pagada: bool
    fecha_pago: date | None = None


class ReservaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    num_socio: str
    obra_id: int
    titulo_obra: str
    fecha_reserva: datetime
    fecha_expiracion: datetime | None = None
    estado: str
    codigo_barras: str | None = None
    posicion_lista: int | None = None


class DevolucionRead(BaseModel):
    prestamo: PrestamoRead
    multa: MultaRead | None = None
    reserva_avisada: ReservaRead | None = None


class ResumenSocio(BaseModel):
    num_socio: str
    prestamos_activos: int
    prestamos_vencidos: int
    multas_pendientes: int
    importe_pendiente: float
    reservas_activas: int
    puede_tomar_prestado: bool


class Reglas(BaseModel):
    """Reglas de negocio vigentes (salen de las constantes del dominio)."""
    dias_prestamo: int = Prestamo.DIAS_PRESTAMO
    max_renovaciones: int = Prestamo.MAX_RENOVACIONES
    importe_multa_dia: float = Multa.IMPORTE_DIA
    max_prestamos_socio: int = Socio.MAX_PRESTAMOS
    horas_recogida_reserva: int = Reserva.HORAS_RECOGIDA
