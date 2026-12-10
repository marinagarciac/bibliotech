"""Tokens JWT y control de acceso por roles, compartido por todos los servicios.

- El servicio de Auth es el único que comprueba contraseñas y EMITE tokens de
  usuario (POST /auth/login).
- El resto de servicios (y el gateway) solo VALIDAN el token: comprueban la
  firma HS256 con la clave compartida y la caducidad, y leen el rol que lleva
  dentro. Así no hace falta preguntar al servicio de Auth en cada petición.
- Para las llamadas internas entre servicios (p. ej. Préstamos -> Catálogo) se
  usa un token de corta duración con el rol "servicio".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt

from .config import ALGORITHM, settings

ROL_SERVICIO = "servicio"

# Roles que "incluyen" a otros: el administrador hereda todo lo del
# bibliotecario (igual que en el diagrama de casos de uso y en el de clases).
ROLES_EFECTIVOS = {
    "socio": {"socio"},
    "bibliotecario": {"bibliotecario"},
    "administrador": {"administrador", "bibliotecario"},
    ROL_SERVICIO: {ROL_SERVICIO},
}

# tokenUrl relativa: en el Swagger del gateway apunta a /auth/login
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")


@dataclass(frozen=True)
class UsuarioToken:
    """Lo que sabemos del usuario solo con leer su token."""

    id: int | None
    email: str | None
    nombre: str | None
    rol: str
    num_socio: str | None = None
    num_empleado: str | None = None

    def tiene_rol(self, *roles: str) -> bool:
        return bool(ROLES_EFECTIVOS.get(self.rol, set()) & set(roles))

    @property
    def es_servicio(self) -> bool:
        return self.rol == ROL_SERVICIO


def crear_token(datos: dict, minutos: int | None = None) -> str:
    a_codificar = dict(datos)
    minutos = minutos or settings.access_token_expire_minutes
    a_codificar["exp"] = datetime.now(timezone.utc) + timedelta(minutes=minutos)
    a_codificar["iat"] = datetime.now(timezone.utc)
    return jwt.encode(a_codificar, settings.secret_key, algorithm=ALGORITHM)


def token_servicio(nombre_servicio: str) -> str:
    """Token interno (5 minutos) para que un servicio llame a otro."""
    return crear_token({"sub": f"svc:{nombre_servicio}", "rol": ROL_SERVICIO}, minutos=5)


def decodificar_token(token: str) -> UsuarioToken:
    """Comprueba firma y caducidad. Lanza JWTError si algo no cuadra."""
    payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    rol = payload.get("rol")
    sub = payload.get("sub")
    if rol not in ROLES_EFECTIVOS or sub is None:
        raise JWTError("Token sin rol o sin sujeto")
    return UsuarioToken(
        id=int(sub) if str(sub).isdigit() else None,
        email=payload.get("email"),
        nombre=payload.get("nombre"),
        rol=rol,
        num_socio=payload.get("num_socio"),
        num_empleado=payload.get("num_empleado"),
    )


def get_usuario_actual(token: str = Depends(oauth2_scheme)) -> UsuarioToken:
    """Dependencia: exige un token válido (si no, 401)."""
    try:
        return decodificar_token(token)
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token no válido o caducado",
            headers={"WWW-Authenticate": "Bearer"},
        )


def requiere_roles(*roles: str):
    """Fábrica de dependencias: exige token y que el rol esté entre los indicados.

    Con un token válido pero sin permiso se responde 403 (principio de mínimo
    privilegio, RNF-03).
    """

    def comprobar(usuario: UsuarioToken = Depends(get_usuario_actual)) -> UsuarioToken:
        if not usuario.tiene_rol(*roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permiso para realizar esta operación",
            )
        return usuario

    return comprobar
