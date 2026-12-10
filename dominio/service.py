"""BibliotecaService: lógica de la biblioteca en memoria (como TiendaService en la P2).

Es el "service.py" que pedía la Entrega 2. Orquesta las clases del dominio sin
saber nada de HTTP ni de bases de datos. Lo usamos para la demo por consola
(main.py) y para los tests unitarios. Los microservicios usan las mismas clases
del dominio, pero guardan los datos en su propia base de datos.
"""

from __future__ import annotations

from datetime import date, datetime

from .biblioteca import Biblioteca
from .enums import EstadoEjemplar, EstadoReserva, EstadoSocio
from .errores import ConflictoError, NoEncontradoError, OperacionNoPermitidaError
from .obra import Autor, Ejemplar, Obra, crear_obra
from .prestamo import Multa, Prestamo, Reserva
from .usuario import Administrador, Bibliotecario, Socio, Usuario


class BibliotecaService:
    def __init__(self, nombre: str = "Biblioteca BiblioTech", direccion: str = "") -> None:
        self.biblioteca = Biblioteca(nombre, direccion)
        self._autores: dict[int, Autor] = {}
        self._prestamos: dict[int, Prestamo] = {}
        self._reservas: dict[int, Reserva] = {}
        self._multas: dict[int, Multa] = {}
        self._ejemplares: dict[str, Ejemplar] = {}
        self._ids = {"usuario": 1, "obra": 1, "autor": 1, "prestamo": 1, "reserva": 1, "multa": 1}

    def _siguiente(self, clave: str) -> int:
        valor = self._ids[clave]
        self._ids[clave] += 1
        return valor

    # ------------------------------------------------------------------ #
    # Usuarios
    # ------------------------------------------------------------------ #
    def registrar_socio(self, nombre: str, email: str, password: str) -> Socio:
        uid = self._siguiente("usuario")
        num = sum(1 for u in self.biblioteca.usuarios if isinstance(u, Socio)) + 1
        socio = Socio(uid, nombre, email, Usuario.hashear_password(password), num_socio=f"S-{num:05d}")
        self.biblioteca.alta_socio(socio)
        return socio

    def alta_empleado(self, nombre: str, email: str, password: str, rol: str = "bibliotecario",
                      turno: str = "mañana", nivel_acceso: int = 1) -> Bibliotecario:
        uid = self._siguiente("usuario")
        num = f"E-{sum(1 for u in self.biblioteca.usuarios if isinstance(u, Bibliotecario)) + 1:04d}"
        hash_ = Usuario.hashear_password(password)
        if rol == "bibliotecario":
            empleado = Bibliotecario(uid, nombre, email, hash_, num, turno)
        elif rol == "administrador":
            empleado = Administrador(uid, nombre, email, hash_, num, turno, nivel_acceso)
        else:
            raise ValueError(f"Rol de empleado no válido: '{rol}'")
        self.biblioteca.alta_usuario(empleado)
        return empleado

    def login(self, email: str, password: str) -> Usuario:
        email = email.strip().lower()
        for u in self.biblioteca.usuarios:
            if u.email == email and u.activo and u.verificar_password(password):
                return u
        raise OperacionNoPermitidaError("Email o contraseña incorrectos")

    def _empleado(self, num_empleado: str) -> Bibliotecario:
        for u in self.biblioteca.usuarios:
            if isinstance(u, Bibliotecario) and u.num_empleado == num_empleado:
                return u
        raise NoEncontradoError(f"No existe el empleado {num_empleado}")

    # ------------------------------------------------------------------ #
    # Catálogo
    # ------------------------------------------------------------------ #
    def añadir_autor(self, nombre: str, nacionalidad: str | None = None) -> Autor:
        autor = Autor(self._siguiente("autor"), nombre, nacionalidad)
        self._autores[autor.id] = autor
        return autor

    def añadir_obra(self, tipo: str, titulo: str, autores_ids: list[int] | None = None, **datos) -> Obra:
        obra = crear_obra(tipo, self._siguiente("obra"), titulo, **datos)
        for aid in autores_ids or []:
            if aid not in self._autores:
                raise NoEncontradoError(f"No existe el autor {aid}")
            obra.añadir_autor(self._autores[aid])
        self.biblioteca.catalogo.añadir_obra(obra)
        return obra

    def añadir_ejemplar(self, obra_id: int, codigo_barras: str, ubicacion: str = "") -> Ejemplar:
        if codigo_barras in self._ejemplares:
            raise ConflictoError(f"Ya existe un ejemplar con código {codigo_barras}")
        obra = self.biblioteca.catalogo.obtener_obra(obra_id)
        ejemplar = Ejemplar(codigo_barras, ubicacion)
        obra.añadir_ejemplar(ejemplar)
        self._ejemplares[codigo_barras] = ejemplar
        return ejemplar

    def buscar(self, texto: str = "", categoria: str | None = None) -> list[Obra]:
        return self.biblioteca.catalogo.buscar(texto, categoria)

    def _ejemplar(self, codigo_barras: str) -> Ejemplar:
        if codigo_barras not in self._ejemplares:
            raise NoEncontradoError(f"No existe el ejemplar {codigo_barras}")
        return self._ejemplares[codigo_barras]

    # ------------------------------------------------------------------ #
    # Préstamos, devoluciones y multas
    # ------------------------------------------------------------------ #
    def registrar_prestamo(self, num_empleado: str, num_socio: str, codigo_barras: str,
                           hoy: date | None = None) -> Prestamo:
        bibliotecario = self._empleado(num_empleado)
        socio = self.biblioteca.buscar_socio(num_socio)
        prestamo = bibliotecario.registrar_prestamo(socio, self._ejemplar(codigo_barras), hoy=hoy)
        # El id se asigna solo si el préstamo se ha podido crear
        prestamo.id = self._siguiente("prestamo")
        self._prestamos[prestamo.id] = prestamo
        return prestamo

    def obtener_prestamo(self, prestamo_id: int) -> Prestamo:
        if prestamo_id not in self._prestamos:
            raise NoEncontradoError(f"No existe el préstamo {prestamo_id}")
        return self._prestamos[prestamo_id]

    def registrar_devolucion(self, num_empleado: str, prestamo_id: int,
                             fecha: date | None = None) -> Multa | None:
        bibliotecario = self._empleado(num_empleado)
        multa = bibliotecario.registrar_devolucion(self.obtener_prestamo(prestamo_id), fecha)
        if multa is not None:
            # El dominio crea la multa sin id; aquí le damos uno
            multa.id = self._siguiente("multa")
            self._multas[multa.id] = multa
        return multa

    def renovar_prestamo(self, prestamo_id: int, hoy: date | None = None) -> Prestamo:
        prestamo = self.obtener_prestamo(prestamo_id)
        prestamo.renovar(hoy)
        return prestamo

    def pagar_multa(self, multa_id: int) -> Multa:
        if multa_id not in self._multas:
            raise NoEncontradoError(f"No existe la multa {multa_id}")
        self._multas[multa_id].pagar()
        return self._multas[multa_id]

    # ------------------------------------------------------------------ #
    # Reservas
    # ------------------------------------------------------------------ #
    def reservar(self, num_socio: str, obra_id: int, ahora: datetime | None = None) -> Reserva:
        socio = self.biblioteca.buscar_socio(num_socio)
        obra = self.biblioteca.catalogo.obtener_obra(obra_id)
        reserva = socio.reservar(obra)
        reserva.id = self._siguiente("reserva")
        libres = obra.ejemplares_disponibles()
        if libres:
            reserva.marcar_disponible(libres[0], ahora)
        self._reservas[reserva.id] = reserva
        return reserva

    def cancelar_reserva(self, reserva_id: int, ahora: datetime | None = None) -> Reserva:
        if reserva_id not in self._reservas:
            raise NoEncontradoError(f"No existe la reserva {reserva_id}")
        reserva = self._reservas[reserva_id]
        ejemplar = reserva.cancelar()
        if ejemplar is not None:
            self._reasignar_ejemplar(ejemplar, ahora)
        return reserva

    def _reasignar_ejemplar(self, ejemplar: Ejemplar, ahora: datetime | None = None) -> None:
        """El ejemplar que estaba apartado pasa al siguiente de la lista o queda libre."""
        ejemplar.cambiar_estado(EstadoEjemplar.DISPONIBLE)
        siguiente = ejemplar.obra.siguiente_reserva()
        if siguiente is not None:
            siguiente.marcar_disponible(ejemplar, ahora)

    def expirar_reservas(self, ahora: datetime | None = None) -> list[Reserva]:
        caducadas = [r for r in self._reservas.values() if r.esta_caducada(ahora)]
        for r in caducadas:
            self._reasignar_ejemplar(r.expirar(ahora), ahora)
        return caducadas

    def reservas_pendientes(self, obra_id: int) -> list[Reserva]:
        return sorted(
            (r for r in self._reservas.values()
             if r.obra.id == obra_id and r.estado == EstadoReserva.PENDIENTE),
            key=lambda r: r.fecha_reserva,
        )

    # ------------------------------------------------------------------ #
    # Estadísticas
    # ------------------------------------------------------------------ #
    def estadisticas(self, num_empleado: str, desde: date, hasta: date) -> dict:
        admin = self._empleado(num_empleado)
        if not isinstance(admin, Administrador):
            raise OperacionNoPermitidaError("Solo un administrador puede ver las estadísticas")
        informe = admin.generar_informe(desde, hasta, list(self._prestamos.values()),
                                        list(self._multas.values()))
        informe["socios_activos"] = sum(
            1 for u in self.biblioteca.usuarios
            if isinstance(u, Socio) and u.estado == EstadoSocio.ACTIVO
        )
        return informe
