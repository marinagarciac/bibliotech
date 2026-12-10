"""Usuarios del sistema: Usuario (abstracta), Socio, Bibliotecario y Administrador.

Jerarquía del diagrama de clases:

    Usuario (abstracta)
     ├── Socio
     └── Bibliotecario
          └── Administrador

get_rol() es abstracto y cada subclase lo redefine (polimorfismo). El valor que
devuelve es el que se mete en el token JWT y el que usan los microservicios para
decidir qué puede hacer cada uno.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from datetime import date, datetime

import bcrypt

from .enums import EstadoEjemplar, EstadoReserva, EstadoSocio, Rol
from .errores import ConflictoError, OperacionNoPermitidaError
from .prestamo import Multa, Prestamo, Reserva


class Usuario(ABC):
    """Datos comunes a cualquier persona registrada (atributos protegidos, #)."""

    PASSWORD_MIN = 8
    PASSWORD_MAX_BYTES = 72  # límite de bcrypt
    # Coste de bcrypt: 12 en producción. En los tests se baja con BCRYPT_ROUNDS=4
    # para que no tarden minutos (el hash sigue siendo bcrypt de verdad).
    BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))

    def __init__(self, id: int | None, nombre: str, email: str | None, password_hash: str,
                 activo: bool = True) -> None:
        # El email puede ser None cuando otro servicio solo conoce al usuario por
        # su número (p. ej. Préstamos con un socio); si viene, tiene que ser válido.
        if not nombre or not nombre.strip():
            raise ValueError("El nombre no puede estar vacío")
        if email is not None and "@" not in email:
            raise ValueError("El email no es válido")
        self._id = id
        self._nombre = nombre.strip()
        self._email = email.strip().lower() if email else None
        self._password_hash = password_hash
        self._activo = activo

    # --- Propiedades de solo lectura (el hash no se expone nunca) ---
    @property
    def id(self) -> int | None:
        return self._id

    @property
    def nombre(self) -> str:
        return self._nombre

    @property
    def email(self) -> str | None:
        return self._email

    @property
    def activo(self) -> bool:
        return self._activo

    # --- Contraseñas ---
    @staticmethod
    def hashear_password(password: str) -> str:
        """Devuelve el hash bcrypt (con salt aleatorio) de una contraseña válida."""
        Usuario._validar_password(password)
        return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=Usuario.BCRYPT_ROUNDS)).decode("utf-8")

    @staticmethod
    def _validar_password(password: str) -> None:
        if password is None or len(password) < Usuario.PASSWORD_MIN:
            raise ValueError(f"La contraseña debe tener al menos {Usuario.PASSWORD_MIN} caracteres")
        if len(password.encode("utf-8")) > Usuario.PASSWORD_MAX_BYTES:
            raise ValueError("La contraseña no puede superar los 72 bytes")

    def verificar_password(self, password: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode("utf-8"), self._password_hash.encode("utf-8"))
        except ValueError:
            return False

    def cambiar_password(self, nueva: str) -> None:
        self._password_hash = Usuario.hashear_password(nueva)

    @property
    def password_hash(self) -> str:
        # Solo lo usa la capa de persistencia para guardarlo; nunca sale por la API
        return self._password_hash

    def desactivar(self) -> None:
        self._activo = False

    def activar(self) -> None:
        self._activo = True

    @abstractmethod
    def get_rol(self) -> str:
        """Rol del usuario; es lo que se guarda en el token JWT."""

    def __str__(self) -> str:
        email = f" ({self._email})" if self._email else ""
        return f"[{self._id}] {self._nombre}{email} - {self.get_rol()}"


class Socio(Usuario):
    """Lector de la biblioteca."""

    MAX_PRESTAMOS = 3  # atributo de clase (subrayado en el diagrama)

    def __init__(self, id: int | None, nombre: str, email: str, password_hash: str,
                 num_socio: str, fecha_alta: date | None = None,
                 estado: EstadoSocio = EstadoSocio.ACTIVO, activo: bool = True) -> None:
        super().__init__(id, nombre, email, password_hash, activo)
        self.__num_socio = num_socio
        self.__fecha_alta = fecha_alta or date.today()
        self.__estado = EstadoSocio(estado)
        self.__motivo_bloqueo: str | None = None
        # Asociaciones "solicita" (Prestamo), "realiza" (Reserva) y "debe" (Multa)
        self.__prestamos: list[Prestamo] = []
        self.__reservas: list[Reserva] = []
        self.__multas: list[Multa] = []

    @property
    def num_socio(self) -> str:
        return self.__num_socio

    @property
    def fecha_alta(self) -> date:
        return self.__fecha_alta

    @property
    def estado(self) -> EstadoSocio:
        return self.__estado

    @property
    def motivo_bloqueo(self) -> str | None:
        return self.__motivo_bloqueo

    @property
    def prestamos(self) -> list[Prestamo]:
        return list(self.__prestamos)

    @property
    def reservas(self) -> list[Reserva]:
        return list(self.__reservas)

    @property
    def multas(self) -> list[Multa]:
        return list(self.__multas)

    def get_rol(self) -> str:
        return Rol.SOCIO.value

    # --- Asociaciones (las rellena el servicio al cargar datos) ---
    def añadir_prestamo(self, prestamo: Prestamo) -> None:
        self.__prestamos.append(prestamo)

    def añadir_multa(self, multa: Multa) -> None:
        self.__multas.append(multa)

    def añadir_reserva(self, reserva: Reserva) -> None:
        self.__reservas.append(reserva)

    # --- Reglas de negocio ---
    def prestamos_activos(self) -> list[Prestamo]:
        return [p for p in self.__prestamos if p.activo]

    def multas_pendientes(self) -> list[Multa]:
        return [m for m in self.__multas if not m.pagada]

    def tiene_multas_pendientes(self) -> bool:
        return len(self.multas_pendientes()) > 0

    def motivo_no_puede_tomar_prestado(self) -> str | None:
        """Devuelve por qué no puede tomar prestado, o None si puede (RF-09)."""
        if not self._activo or self.__estado == EstadoSocio.BAJA:
            return "El socio está dado de baja"
        if self.__estado == EstadoSocio.BLOQUEADO:
            motivo = f": {self.__motivo_bloqueo}" if self.__motivo_bloqueo else ""
            return f"El socio está bloqueado{motivo}"
        if self.tiene_multas_pendientes():
            return "El socio tiene multas pendientes de pago"
        if len(self.prestamos_activos()) >= Socio.MAX_PRESTAMOS:
            return f"El socio ya tiene {Socio.MAX_PRESTAMOS} préstamos activos"
        return None

    def puede_tomar_prestado(self) -> bool:
        return self.motivo_no_puede_tomar_prestado() is None

    def reservar(self, obra, reserva_id: int | None = None) -> Reserva:
        """Crea una reserva PENDIENTE sobre una obra (no sobre un ejemplar concreto)."""
        motivo = self.motivo_no_puede_tomar_prestado()
        if motivo:
            raise OperacionNoPermitidaError(motivo)
        for r in self.__reservas:
            if r.obra.id == obra.id and r.estado in (EstadoReserva.PENDIENTE, EstadoReserva.DISPONIBLE):
                raise ConflictoError("Ya tienes una reserva activa de esta obra")
        reserva = Reserva(reserva_id, self, obra)
        self.__reservas.append(reserva)
        obra.añadir_reserva(reserva)
        return reserva

    def bloquear(self, motivo: str) -> None:
        if self.__estado == EstadoSocio.BAJA:
            raise OperacionNoPermitidaError("No se puede bloquear a un socio dado de baja")
        self.__estado = EstadoSocio.BLOQUEADO
        self.__motivo_bloqueo = motivo

    def desbloquear(self) -> None:
        if self.__estado != EstadoSocio.BLOQUEADO:
            raise OperacionNoPermitidaError("El socio no está bloqueado")
        self.__estado = EstadoSocio.ACTIVO
        self.__motivo_bloqueo = None

    def dar_de_baja(self) -> None:
        """Baja voluntaria (RGPD). No se permite con préstamos o multas pendientes."""
        if self.prestamos_activos():
            raise OperacionNoPermitidaError("No puedes darte de baja con préstamos sin devolver")
        if self.tiene_multas_pendientes():
            raise OperacionNoPermitidaError("No puedes darte de baja con multas pendientes")
        self.__estado = EstadoSocio.BAJA
        self.desactivar()

    def __str__(self) -> str:
        return f"{super().__str__()} - Socio {self.__num_socio} ({self.__estado.value})"


class Bibliotecario(Usuario):
    """Empleado de mostrador."""

    def __init__(self, id: int | None, nombre: str, email: str, password_hash: str,
                 num_empleado: str, turno: str = "mañana", activo: bool = True) -> None:
        super().__init__(id, nombre, email, password_hash, activo)
        self.__num_empleado = num_empleado
        self.__turno = turno

    @property
    def num_empleado(self) -> str:
        return self.__num_empleado

    @property
    def turno(self) -> str:
        return self.__turno

    @turno.setter
    def turno(self, valor: str) -> None:
        if not valor or not valor.strip():
            raise ValueError("El turno no puede estar vacío")
        self.__turno = valor.strip()

    def get_rol(self) -> str:
        return Rol.BIBLIOTECARIO.value

    def registrar_prestamo(self, socio: Socio, ejemplar, prestamo_id: int | None = None,
                           hoy: date | None = None) -> Prestamo:
        """Secuencia 1 del diseño: comprueba al socio y al ejemplar y crea el préstamo.

        El ejemplar puede estar DISPONIBLE o RESERVADO para este mismo socio (viene
        a recoger su reserva); en ese caso la reserva pasa a COMPLETADA.
        """
        motivo = socio.motivo_no_puede_tomar_prestado()
        if motivo:
            raise OperacionNoPermitidaError(motivo)

        reserva_del_socio = None
        if ejemplar.estado == EstadoEjemplar.RESERVADO:
            reserva_del_socio = next(
                (r for r in socio.reservas
                 if r.estado == EstadoReserva.DISPONIBLE and r.ejemplar is not None
                 and r.ejemplar.codigo_barras == ejemplar.codigo_barras),
                None,
            )
            if reserva_del_socio is None:
                raise ConflictoError("El ejemplar está reservado para otro socio")
        elif not ejemplar.esta_disponible():
            raise ConflictoError(f"El ejemplar no está disponible (estado: {ejemplar.estado.value})")

        prestamo = Prestamo(prestamo_id, socio, ejemplar, bibliotecario=self, fecha_inicio=hoy)
        ejemplar.cambiar_estado(EstadoEjemplar.PRESTADO)
        if reserva_del_socio is not None:
            reserva_del_socio.completar()
        socio.añadir_prestamo(prestamo)
        return prestamo

    def registrar_devolucion(self, prestamo: Prestamo, fecha: date | None = None,
                             ahora: datetime | None = None) -> Multa | None:
        """Secuencia 2 del diseño: cierra el préstamo, genera la multa si hay retraso
        y, si la obra tiene lista de espera, aparta el ejemplar para el primero."""
        prestamo.cerrar(fecha)
        multa = None
        dias = prestamo.dias_retraso()
        if dias > 0:
            multa = Multa(None, prestamo, prestamo.socio, Multa.calcular(dias), fecha=prestamo.fecha_devolucion)
            prestamo.socio.añadir_multa(multa)

        ejemplar = prestamo.ejemplar
        obra = ejemplar.obra
        siguiente = obra.siguiente_reserva() if obra is not None else None
        if siguiente is not None:
            siguiente.marcar_disponible(ejemplar, ahora)
        else:
            ejemplar.cambiar_estado(EstadoEjemplar.DISPONIBLE)
        return multa

    def __str__(self) -> str:
        return f"{super().__str__()} - Empleado {self.__num_empleado} (turno {self.__turno})"


class Administrador(Bibliotecario):
    """Responsable de la biblioteca: hereda todo lo del bibliotecario."""

    def __init__(self, id: int | None, nombre: str, email: str, password_hash: str,
                 num_empleado: str, turno: str = "mañana", nivel_acceso: int = 1,
                 activo: bool = True) -> None:
        super().__init__(id, nombre, email, password_hash, num_empleado, turno, activo)
        if nivel_acceso < 1:
            raise ValueError("El nivel de acceso mínimo es 1")
        self.__nivel_acceso = nivel_acceso

    @property
    def nivel_acceso(self) -> int:
        return self.__nivel_acceso

    def get_rol(self) -> str:
        return Rol.ADMINISTRADOR.value

    def gestionar_empleado(self, empleado: Bibliotecario, turno: str | None = None,
                           activo: bool | None = None) -> None:
        """Modifica el turno o activa/desactiva la cuenta de un empleado."""
        if empleado is self or (empleado.id is not None and empleado.id == self.id):
            if activo is False:
                raise OperacionNoPermitidaError("Un administrador no puede desactivarse a sí mismo")
        if isinstance(empleado, Administrador) and empleado.nivel_acceso > self.__nivel_acceso:
            raise OperacionNoPermitidaError("No puedes gestionar a un administrador de nivel superior")
        if turno is not None:
            empleado.turno = turno
        if activo is True:
            empleado.activar()
        elif activo is False:
            empleado.desactivar()

    def generar_informe(self, desde: date, hasta: date, prestamos: list[Prestamo],
                        multas: list[Multa], top: int = 5) -> dict:
        """Estadísticas de uso entre dos fechas (RF-15)."""
        if desde > hasta:
            raise ValueError("La fecha 'desde' no puede ser posterior a 'hasta'")
        en_periodo = [p for p in prestamos if desde <= p.fecha_inicio <= hasta]

        conteo: dict[int, dict] = {}
        for p in en_periodo:
            obra = p.ejemplar.obra
            clave = obra.id
            if clave not in conteo:
                conteo[clave] = {"obra_id": obra.id, "titulo": obra.titulo, "prestamos": 0}
            conteo[clave]["prestamos"] += 1
        mas_prestadas = sorted(conteo.values(), key=lambda x: (-x["prestamos"], x["titulo"]))[:top]

        cobradas = [m for m in multas if m.pagada and m.fecha_pago and desde <= m.fecha_pago <= hasta]
        pendientes = [m for m in multas if not m.pagada]
        return {
            "desde": desde.isoformat(),
            "hasta": hasta.isoformat(),
            "prestamos_en_periodo": len(en_periodo),
            "socios_con_prestamos": len({p.socio.num_socio for p in en_periodo}),
            "obras_mas_prestadas": mas_prestadas,
            "multas_cobradas": len(cobradas),
            "importe_multas_cobradas": round(sum(m.importe for m in cobradas), 2),
            "importe_multas_pendientes": round(sum(m.importe for m in pendientes), 2),
        }
