"""Pruebas unitarias de las clases del dominio (sin HTTP ni base de datos)."""

from datetime import date, datetime, timedelta

import pytest

from dominio import (
    Administrador,
    Bibliotecario,
    ConflictoError,
    Ejemplar,
    EstadoEjemplar,
    EstadoReserva,
    Libro,
    Multa,
    Multimedia,
    Obra,
    OperacionNoPermitidaError,
    Prestamo,
    Revista,
    Socio,
    Usuario,
)
from dominio.service import BibliotecaService

HOY = date(2026, 12, 1)


def socio(num="S-00001"):
    return Socio(1, "Ana", "ana@x.es", Usuario.hashear_password("12345678"), num)


def libro_con_ejemplares(n=1):
    obra = Libro(1, "Cien años de soledad", isbn="978-84-376-0494-7")
    for i in range(n):
        obra.añadir_ejemplar(Ejemplar(f"EJ-{i}"))
    return obra


def bibliotecario():
    return Bibliotecario(2, "Pablo", "pablo@x.es", "", "E-0002")


# --- Herencia, abstracción y polimorfismo ---
def test_clases_abstractas_no_se_instancian():
    with pytest.raises(TypeError):
        Usuario(1, "X", "x@x.es", "")
    with pytest.raises(TypeError):
        Obra(1, "Título")


def test_get_rol_es_polimorfico():
    admin = Administrador(3, "Laura", "l@x.es", "", "E-0003")
    assert [u.get_rol() for u in (socio(), bibliotecario(), admin)] == ["socio", "bibliotecario", "administrador"]
    assert isinstance(admin, Bibliotecario)  # el administrador hereda del bibliotecario


def test_descripcion_depende_del_tipo_de_obra():
    obras = [Libro(1, "L", isbn="978-0-00-000000-0", num_paginas=100),
             Revista(2, "R", issn="1234-5678", numero=3),
             Multimedia(3, "M", formato="DVD", duracion_min=90)]
    assert [o.descripcion().split(":")[0] for o in obras] == ["Libro", "Revista", "Multimedia (DVD)"]


def test_password_se_guarda_con_hash():
    s = socio()
    assert s.password_hash != "12345678" and s.password_hash.startswith("$2")
    assert s.verificar_password("12345678") and not s.verificar_password("otra-cosa")


def test_password_corta_no_se_acepta():
    with pytest.raises(ValueError):
        Usuario.hashear_password("corta")


# --- Ejemplares ---
def test_transiciones_de_estado_del_ejemplar():
    e = Ejemplar("EJ-1")
    e.cambiar_estado(EstadoEjemplar.PRESTADO)
    with pytest.raises(OperacionNoPermitidaError):
        e.cambiar_estado(EstadoEjemplar.BAJA)  # no se da de baja un libro prestado
    e.cambiar_estado(EstadoEjemplar.DISPONIBLE)
    e.cambiar_estado(EstadoEjemplar.BAJA)
    with pytest.raises(OperacionNoPermitidaError):
        e.cambiar_estado(EstadoEjemplar.DISPONIBLE)  # BAJA es final


# --- Préstamos y multas ---
def test_multa_calcular():
    assert Multa.calcular(0) == 0
    assert Multa.calcular(7) == 3.5
    with pytest.raises(ValueError):
        Multa.calcular(-1)


def test_prestamo_dura_15_dias_y_ejemplar_queda_prestado():
    obra = libro_con_ejemplares()
    p = bibliotecario().registrar_prestamo(socio(), obra.ejemplares[0], hoy=HOY)
    assert p.fecha_vencimiento == HOY + timedelta(days=15)
    assert obra.ejemplares[0].estado == EstadoEjemplar.PRESTADO


def test_limite_de_tres_prestamos():
    s, b = socio(), bibliotecario()
    obra = libro_con_ejemplares(4)
    for e in obra.ejemplares[:3]:
        b.registrar_prestamo(s, e)
    with pytest.raises(OperacionNoPermitidaError, match="3 préstamos"):
        b.registrar_prestamo(s, obra.ejemplares[3])


def test_devolucion_con_retraso_genera_multa_y_bloquea():
    s, b = socio(), bibliotecario()
    obra = libro_con_ejemplares(2)
    p = b.registrar_prestamo(s, obra.ejemplares[0], hoy=HOY)
    multa = b.registrar_devolucion(p, HOY + timedelta(days=19))  # 4 días tarde
    assert multa.importe == 2.0 and not p.activo
    assert obra.ejemplares[0].estado == EstadoEjemplar.DISPONIBLE
    with pytest.raises(OperacionNoPermitidaError, match="multas"):
        b.registrar_prestamo(s, obra.ejemplares[1])
    multa.pagar()
    assert s.puede_tomar_prestado()


def test_devolucion_a_tiempo_no_genera_multa():
    s, b = socio(), bibliotecario()
    obra = libro_con_ejemplares()
    p = b.registrar_prestamo(s, obra.ejemplares[0], hoy=HOY)
    assert b.registrar_devolucion(p, HOY + timedelta(days=15)) is None


def test_renovar_una_sola_vez():
    s = socio()
    obra = libro_con_ejemplares()
    p = bibliotecario().registrar_prestamo(s, obra.ejemplares[0])
    p.renovar()
    assert p.fecha_vencimiento == date.today() + timedelta(days=30)
    with pytest.raises(OperacionNoPermitidaError, match="una vez"):
        p.renovar()


def test_no_se_renueva_si_hay_reservas():
    ana, luis = socio(), socio("S-00002")
    obra = libro_con_ejemplares()
    p = bibliotecario().registrar_prestamo(ana, obra.ejemplares[0])
    luis.reservar(obra)
    with pytest.raises(OperacionNoPermitidaError, match="esperando"):
        p.renovar()


def test_socio_bloqueado_no_puede_prestamo_ni_reserva():
    s = socio()
    s.bloquear("Libro dañado")
    assert "bloqueado" in s.motivo_no_puede_tomar_prestado()
    with pytest.raises(OperacionNoPermitidaError):
        s.reservar(libro_con_ejemplares())
    s.desbloquear()
    assert s.puede_tomar_prestado()


# --- Reservas ---
def test_devolucion_aparta_ejemplar_para_el_primero_de_la_lista():
    ana, luis, marta = socio(), socio("S-00002"), socio("S-00003")
    b = bibliotecario()
    obra = libro_con_ejemplares()
    p = b.registrar_prestamo(ana, obra.ejemplares[0])
    r_luis = luis.reservar(obra)
    r_marta = marta.reservar(obra)
    b.registrar_devolucion(p)
    assert r_luis.estado == EstadoReserva.DISPONIBLE and r_marta.estado == EstadoReserva.PENDIENTE
    assert obra.ejemplares[0].estado == EstadoEjemplar.RESERVADO
    with pytest.raises(ConflictoError, match="otro socio"):
        b.registrar_prestamo(marta, obra.ejemplares[0])
    b.registrar_prestamo(luis, obra.ejemplares[0])
    assert r_luis.estado == EstadoReserva.COMPLETADA


def test_no_se_reserva_dos_veces_la_misma_obra():
    s, obra = socio(), libro_con_ejemplares()
    s.reservar(obra)
    with pytest.raises(ConflictoError):
        s.reservar(obra)


def test_reserva_caduca_a_las_48_horas():
    s, obra = socio(), libro_con_ejemplares()
    r = s.reservar(obra)
    ahora = datetime(2026, 12, 1, 10, 0)
    r.marcar_disponible(obra.ejemplares[0], ahora)
    assert not r.esta_caducada(ahora + timedelta(hours=47))
    ejemplar = r.expirar(ahora + timedelta(hours=49))
    assert r.estado == EstadoReserva.EXPIRADA and ejemplar is obra.ejemplares[0]


# --- Administrador ---
def test_admin_no_se_desactiva_a_si_mismo():
    admin = Administrador(3, "Laura", "l@x.es", "", "E-0003")
    with pytest.raises(OperacionNoPermitidaError):
        admin.gestionar_empleado(admin, activo=False)
    b = bibliotecario()
    admin.gestionar_empleado(b, turno="tarde", activo=False)
    assert b.turno == "tarde" and not b.activo


# --- BibliotecaService (el service.py de la Entrega 2) ---
def test_flujo_completo_en_memoria():
    srv = BibliotecaService()
    admin = srv.alta_empleado("Laura", "laura@b.es", "12345678", rol="administrador")
    b = srv.alta_empleado("Pablo", "pablo@b.es", "12345678")
    ana = srv.registrar_socio("Ana", "ana@b.es", "12345678")
    obra = srv.añadir_obra("libro", "Cien años de soledad", isbn="978-84-376-0494-7")
    srv.añadir_ejemplar(obra.id, "EJ-1")
    p = srv.registrar_prestamo(b.num_empleado, ana.num_socio, "EJ-1", HOY)
    multa = srv.registrar_devolucion(b.num_empleado, p.id, HOY + timedelta(days=16))
    assert multa.id == 1 and multa.importe == 0.5
    informe = srv.estadisticas(admin.num_empleado, HOY, HOY)
    assert informe["prestamos_en_periodo"] == 1 and informe["obras_mas_prestadas"][0]["titulo"] == obra.titulo
    with pytest.raises(ConflictoError):
        srv.registrar_socio("Otra Ana", "ANA@b.es", "12345678")
