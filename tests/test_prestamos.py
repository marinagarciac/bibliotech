"""Servicio de Préstamos: las tres secuencias del diseño y sus reglas.

Estas pruebas cruzan servicios: Préstamos llama de verdad (en memoria) a Auth,
Catálogo y Notificaciones.
"""

from datetime import date, datetime, timedelta

from comun.config import settings
from prestamos_service import servicio
from prestamos_service.database import SessionLocal
from prestamos_service.models import ReservaDB


def prestar(s, socio, codigo):
    return s.prestamos.post("/prestamos", headers=s.h_biblio,
                            json={"num_socio": socio["num_socio"], "codigo_barras": codigo})


def devolver(s, prestamo_id, dias_desde_hoy=0):
    fecha = (date.today() + timedelta(days=dias_desde_hoy)).isoformat()
    return s.prestamos.post(f"/prestamos/{prestamo_id}/devolucion", headers=s.h_biblio, json={"fecha": fecha})


# --- Secuencia 1: registrar préstamo ---
def test_prestamo_ok(escenario):
    s = escenario
    r = prestar(s, s.ana, s.codigos[0])
    assert r.status_code == 201
    p = r.json()
    assert p["fecha_vencimiento"] == (date.today() + timedelta(days=15)).isoformat()
    assert s.estado_ejemplar(s.h_biblio, s.codigos[0]) == "PRESTADO"


def test_prestamo_requiere_bibliotecario(escenario):
    s = escenario
    datos = {"num_socio": s.ana["num_socio"], "codigo_barras": s.codigos[0]}
    assert s.prestamos.post("/prestamos", json=datos).status_code == 401
    assert s.prestamos.post("/prestamos", headers=s.h_ana, json=datos).status_code == 403
    assert s.prestamos.post("/prestamos", headers=s.h_admin, json=datos).status_code == 201  # admin hereda


def test_ejemplar_ocupado_y_recursos_inexistentes(escenario):
    s = escenario
    prestar(s, s.ana, s.codigos[0])
    r = prestar(s, s.luis, s.codigos[0])
    assert r.status_code == 409 and "no está disponible" in r.json()["detail"]
    assert prestar(s, {"num_socio": "S-99999"}, s.codigos[0]).status_code == 404
    assert prestar(s, s.ana, "EJ-NO-EXISTE").status_code == 404


def test_limite_de_tres_prestamos(escenario):
    s = escenario
    _, codigos = s.crear_libro(s.h_biblio, "Otro", "978-0-00-000002-2", ejemplares=4)
    for c in codigos[:3]:
        assert prestar(s, s.ana, c).status_code == 201
    r = prestar(s, s.ana, codigos[3])
    assert r.status_code == 409 and "3 préstamos" in r.json()["detail"]
    assert s.estado_ejemplar(s.h_biblio, codigos[3]) == "DISPONIBLE"  # no se tocó el catálogo


def test_socio_bloqueado_no_puede(escenario):
    s = escenario
    s.auth.post(f"/socios/{s.ana['num_socio']}/bloqueo", headers=s.h_biblio, json={"motivo": "Pruebas"})
    r = prestar(s, s.ana, s.codigos[0])
    assert r.status_code == 409 and "bloqueado" in r.json()["detail"]


# --- Secuencia 2: devolución, multas y renovación ---
def test_devolucion_con_retraso_genera_multa_que_bloquea(escenario):
    s = escenario
    p = prestar(s, s.ana, s.codigos[0]).json()
    r = devolver(s, p["id"], dias_desde_hoy=19)  # vence a los 15 -> 4 días tarde
    assert r.status_code == 200
    assert r.json()["multa"]["importe"] == 2.0 and r.json()["prestamo"]["activo"] is False
    assert s.estado_ejemplar(s.h_biblio, s.codigos[0]) == "DISPONIBLE"
    assert devolver(s, p["id"]).status_code == 409  # no se devuelve dos veces

    r = prestar(s, s.ana, s.codigos[0])
    assert r.status_code == 409 and "multas" in r.json()["detail"]
    multas = s.prestamos.get("/multas/me", headers=s.h_ana).json()
    assert len(multas) == 1
    assert s.prestamos.post(f"/multas/{multas[0]['id']}/pago", headers=s.h_biblio).json()["pagada"] is True
    assert prestar(s, s.ana, s.codigos[0]).status_code == 201

    avisos = s.notificaciones.get("/notificaciones", headers=s.h_biblio).json()
    assert any(a["tipo"] == "multa" and a["email"] == "ana@correo.es" for a in avisos)


def test_renovacion(escenario):
    s = escenario
    p = prestar(s, s.ana, s.codigos[0]).json()
    url = f"/prestamos/{p['id']}/renovacion"
    assert s.prestamos.post(url, headers=s.h_luis).status_code == 404  # no es suyo
    r = s.prestamos.post(url, headers=s.h_ana)
    assert r.status_code == 200 and r.json()["renovaciones"] == 1
    assert r.json()["fecha_vencimiento"] == (date.today() + timedelta(days=30)).isoformat()
    r = s.prestamos.post(url, headers=s.h_ana)
    assert r.status_code == 409 and "una vez" in r.json()["detail"]


def test_no_se_renueva_con_reservas(escenario):
    s = escenario
    p = prestar(s, s.ana, s.codigos[0]).json()
    s.prestamos.post("/reservas", headers=s.h_luis, json={"obra_id": s.obra["id"]})
    r = s.prestamos.post(f"/prestamos/{p['id']}/renovacion", headers=s.h_ana)
    assert r.status_code == 409 and "esperando" in r.json()["detail"]


# --- Secuencia 3: reservas ---
def test_reserva_con_ejemplar_libre_queda_apartado(escenario):
    s = escenario
    r = s.prestamos.post("/reservas", headers=s.h_ana, json={"obra_id": s.obra["id"]})
    assert r.status_code == 201
    reserva = r.json()
    assert reserva["estado"] == "DISPONIBLE" and reserva["codigo_barras"] == s.codigos[0]
    assert s.estado_ejemplar(s.h_biblio, s.codigos[0]) == "RESERVADO"
    # otro socio no se lo puede llevar; ella sí
    assert prestar(s, s.luis, s.codigos[0]).status_code == 409
    assert prestar(s, s.ana, s.codigos[0]).status_code == 201
    assert s.prestamos.get("/reservas/me", headers=s.h_ana).json() == []  # ya está COMPLETADA


def test_lista_de_espera_y_aviso_al_devolver(escenario):
    s = escenario
    p = prestar(s, s.ana, s.codigos[0]).json()
    r = s.prestamos.post("/reservas", headers=s.h_luis, json={"obra_id": s.obra["id"]})
    assert r.json()["estado"] == "PENDIENTE" and r.json()["posicion_lista"] == 1
    assert s.prestamos.post("/reservas", headers=s.h_luis, json={"obra_id": s.obra["id"]}).status_code == 409

    d = devolver(s, p["id"]).json()
    assert d["multa"] is None and d["reserva_avisada"]["num_socio"] == s.luis["num_socio"]
    assert s.estado_ejemplar(s.h_biblio, s.codigos[0]) == "RESERVADO"
    avisos = s.notificaciones.get("/notificaciones", params={"num_socio": s.luis["num_socio"]},
                                  headers=s.h_biblio).json()
    assert avisos[0]["tipo"] == "reserva_disponible" and avisos[0]["estado"] == "ENVIADA"


def test_cancelar_pasa_el_ejemplar_al_siguiente(escenario):
    s = escenario
    marta = s.registrar_socio("marta@correo.es", "Marta Arias")
    h_marta = s.login("marta@correo.es")
    r_ana = s.prestamos.post("/reservas", headers=s.h_ana, json={"obra_id": s.obra["id"]}).json()
    r_luis = s.prestamos.post("/reservas", headers=s.h_luis, json={"obra_id": s.obra["id"]}).json()
    s.prestamos.post("/reservas", headers=h_marta, json={"obra_id": s.obra["id"]})
    assert s.prestamos.delete(f"/reservas/{r_ana['id']}", headers=s.h_luis).status_code == 404  # ajena
    assert s.prestamos.delete(f"/reservas/{r_ana['id']}", headers=s.h_ana).json()["estado"] == "CANCELADA"
    lista = s.prestamos.get(f"/reservas/obra/{s.obra['id']}", headers=s.h_biblio).json()
    assert [(x["id"], x["estado"]) for x in lista] == [(r_luis["id"], "DISPONIBLE"), (r_luis["id"] + 1, "PENDIENTE")]
    assert lista[1]["posicion_lista"] == 1
    assert s.estado_ejemplar(s.h_biblio, s.codigos[0]) == "RESERVADO"
    # sin nadie más en la lista, al cancelar el ejemplar queda libre
    s.prestamos.delete(f"/reservas/{r_luis['id']}", headers=s.h_luis)
    s.prestamos.delete(f"/reservas/{lista[1]['id']}", headers=h_marta)
    assert s.estado_ejemplar(s.h_biblio, s.codigos[0]) == "DISPONIBLE"
    assert marta["rol"] == "socio"


def test_reserva_caduca_y_libera_ejemplar(escenario):
    s = escenario
    r = s.prestamos.post("/reservas", headers=s.h_ana, json={"obra_id": s.obra["id"]}).json()
    with SessionLocal() as db:
        caducadas = servicio.expirar_reservas(db, datetime.now() + timedelta(hours=49))
        assert [c.principal.id for c in caducadas] == [r["id"]]
        assert db.get(ReservaDB, r["id"]).estado == "EXPIRADA"
    assert s.estado_ejemplar(s.h_biblio, s.codigos[0]) == "DISPONIBLE"


def test_socio_bloqueado_no_reserva_403(escenario):
    s = escenario
    s.auth.post(f"/socios/{s.ana['num_socio']}/bloqueo", headers=s.h_biblio, json={"motivo": "Pruebas"})
    r = s.prestamos.post("/reservas", headers=s.h_ana, json={"obra_id": s.obra["id"]})
    assert r.status_code == 403


# --- Microservicios: fallos de otros servicios ---
def test_sin_notificaciones_los_prestamos_siguen(escenario):
    """RNF-05: si Notificaciones se cae, las devoluciones funcionan igual."""
    s = escenario
    p = prestar(s, s.ana, s.codigos[0]).json()
    s.prestamos.post("/reservas", headers=s.h_luis, json={"obra_id": s.obra["id"]})
    s.desconectar(settings.notificaciones_url)
    r = devolver(s, p["id"], dias_desde_hoy=20)
    assert r.status_code == 200 and r.json()["multa"] is not None and r.json()["reserva_avisada"] is not None


def test_sin_catalogo_no_se_crea_el_prestamo(escenario):
    s = escenario
    s.desconectar(settings.catalogo_url)
    r = prestar(s, s.ana, s.codigos[0])
    assert r.status_code == 503
    assert s.prestamos.get("/prestamos", headers=s.h_biblio).json() == []


# --- Consultas y estadísticas ---
def test_consultas_del_socio_y_estadisticas(escenario):
    s = escenario
    p = prestar(s, s.ana, s.codigos[0]).json()
    devolver(s, p["id"], dias_desde_hoy=16)
    mios = s.prestamos.get("/prestamos/me", headers=s.h_ana).json()
    assert len(mios) == 1 and s.prestamos.get("/prestamos/me", headers=s.h_luis).json() == []
    assert s.prestamos.get(f"/prestamos/{p['id']}", headers=s.h_luis).status_code == 404

    assert s.prestamos.get("/estadisticas", headers=s.h_biblio).status_code == 403
    e = s.prestamos.get("/estadisticas", headers=s.h_admin).json()
    assert e["prestamos_en_periodo"] == 1
    assert e["obras_mas_prestadas"][0]["titulo"] == s.obra["titulo"]
    assert e["importe_multas_pendientes"] == 0.5
    assert e["usuarios"]["socios_activos"] == 2
