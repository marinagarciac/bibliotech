from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from dominio import Administrador, Bibliotecario, Socio, Usuario

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _password_valida(v: str) -> str:
    if len(v.encode("utf-8")) > 72:
        raise ValueError("La contraseña no puede superar los 72 bytes")
    return v


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    rol: str
    expira_en_minutos: int


class SocioCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: str = Field(..., min_length=1, max_length=100, examples=["Ana García"])
    email: str = Field(..., pattern=EMAIL_PATTERN, examples=["ana@correo.es"])
    password: str = Field(..., min_length=8, max_length=72, examples=["una-contraseña-segura"])

    _v = field_validator("password")(_password_valida)


class EmpleadoCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: str = Field(..., min_length=1, max_length=100, examples=["Pablo Mostrador"])
    email: str = Field(..., pattern=EMAIL_PATTERN, examples=["pablo@biblio.es"])
    password: str = Field(..., min_length=8, max_length=72)
    rol: Literal["bibliotecario", "administrador"] = "bibliotecario"
    turno: str = Field(default="mañana", min_length=1, max_length=20)
    nivel_acceso: int = Field(default=1, ge=1, le=5)

    _v = field_validator("password")(_password_valida)


class EmpleadoUpdate(BaseModel):
    turno: str | None = Field(default=None, min_length=1, max_length=20)
    activo: bool | None = None


class CambioPassword(BaseModel):
    actual: str
    nueva: str = Field(..., min_length=8, max_length=72)

    _v = field_validator("nueva")(_password_valida)


class Bloqueo(BaseModel):
    motivo: str = Field(..., min_length=3, max_length=200, examples=["Daños en un ejemplar"])


class UsuarioRead(BaseModel):
    """Lo que la API devuelve de un usuario. La contraseña (ni su hash) no sale nunca."""

    id: int
    nombre: str
    email: str
    rol: str
    activo: bool
    num_socio: str | None = None
    fecha_alta: date | None = None
    estado: str | None = None
    motivo_bloqueo: str | None = None
    num_empleado: str | None = None
    turno: str | None = None
    nivel_acceso: int | None = None

    @classmethod
    def desde_dominio(cls, u: Usuario) -> "UsuarioRead":
        datos = {"id": u.id, "nombre": u.nombre, "email": u.email, "rol": u.get_rol(), "activo": u.activo}
        if isinstance(u, Socio):
            datos.update(num_socio=u.num_socio, fecha_alta=u.fecha_alta, estado=u.estado.value,
                         motivo_bloqueo=u.motivo_bloqueo)
        if isinstance(u, Bibliotecario):
            datos.update(num_empleado=u.num_empleado, turno=u.turno)
        if isinstance(u, Administrador):
            datos.update(nivel_acceso=u.nivel_acceso)
        return cls(**datos)


class ResumenUsuarios(BaseModel):
    socios_activos: int
    socios_bloqueados: int
    socios_baja: int
    empleados_activos: int
