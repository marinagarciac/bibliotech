"""API Gateway: rutas públicas, validación del JWT, bloqueos y flujo completo.

El gateway se prueba con los servicios en memoria: sus clientes HTTP se
sustituyen por clientes httpx que llaman directamente a cada app (ASGITransport).
"""

import httpx
import pytest
from fastapi.testclient import TestClient

import gateway.main as gw
from auth_service.main import app as auth_app
from catalogo_service.main import app as catalogo_app
from comun.seguridad import token_servicio
from notificaciones_service.main import app as notificaciones_app
from prestamos_service.main import app as prestamos_app

from .conftest import PASSWORD

APPS = {"auth": auth_app, "catalogo": catalogo_app, "prestamos": prestamos_app,
        "notificaciones": notificaciones_app}


@pytest.fixture
def api(escenario):
    gw.clientes.clear()
    for nombre, app in APPS.items():
        gw.clientes[nombre] = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://svc")
    gw._intentos_login.clear()
    with TestClient(gw.app) as c:
        c.s = escenario
        yield c
    gw.clientes.clear()


def test_rutas_publicas_sin_token(api):
    assert api.get("/obras").status_code == 200
    assert api.get(f"/obras/{api.s.obra['id']}").status_code == 200
    assert api.get("/reglas").json()["dias_prestamo"] == 15
    r = api.post("/socios", json={"nombre": "Nueva", "email": "nueva@correo.es", "password": PASSWORD})
    assert r.status_code == 201


def test_rutas_protegidas_piden_token(api):
    for metodo, ruta in [("GET", "/prestamos/me"), ("POST", "/prestamos"), ("GET", "/socios"),
                         ("POST", "/obras"), ("GET", "/estadisticas"), ("GET", "/notificaciones")]:
        r = api.request(metodo, ruta, json={})
        assert r.status_code == 401, ruta
    r = api.get("/prestamos/me", headers={"Authorization": "Bearer token-falso"})
    assert r.status_code == 401


def test_bloquea_tokens_internos_y_notificaciones_directas(api):
    h = {"Authorization": f"Bearer {token_servicio('intruso')}"}
    assert api.get("/socios", headers=h).status_code == 403
    r = api.post("/notificaciones", headers=api.s.h_admin,
                 json={"num_socio": "S-00001", "asunto": "x", "mensaje": "x"})
    assert r.status_code == 403


def test_limite_de_intentos_de_login(api):
    codigos = [api.post("/auth/login", data={"username": "x@x.es", "password": "malamala"}).status_code
               for _ in range(gw.LOGIN_MAX_INTENTOS + 1)]
    assert codigos[:-1] == [401] * gw.LOGIN_MAX_INTENTOS and codigos[-1] == 429


def test_ruta_desconocida_404(api):
    assert api.get("/no-existe").status_code == 404


def test_flujo_completo_por_el_gateway(api):
    s = api.s
    token = api.post("/auth/login", data={"username": "pablo@biblio.es", "password": PASSWORD}).json()
    h = {"Authorization": f"Bearer {token['access_token']}"}
    r = api.post("/prestamos", headers=h, json={"num_socio": s.ana["num_socio"], "codigo_barras": s.codigos[0]})
    assert r.status_code == 201 and "x-request-id" in r.headers
    assert api.get("/obras").json()[0]["disponibles"] == 0
    assert len(api.get("/prestamos/me", headers=s.h_ana).json()) == 1
    r = api.post(f"/prestamos/{r.json()['id']}/devolucion", headers=h)
    assert r.status_code == 200 and api.get("/obras").json()[0]["disponibles"] == 1


def test_health_y_docs_combinados(api):
    r = api.get("/health")
    assert r.status_code == 200 and set(r.json()["servicios"].values()) == {"ok"}
    spec = api.get("/openapi.json").json()
    for ruta in ("/auth/login", "/obras", "/prestamos", "/reservas", "/notificaciones"):
        assert ruta in spec["paths"]
    assert api.get("/docs").status_code == 200


def test_servicio_caido_503(api):
    gw.clientes["catalogo"] = httpx.AsyncClient(base_url="http://127.0.0.1:9", timeout=0.5)
    assert api.get("/obras").status_code == 503
    assert api.get("/health").json()["servicios"]["catalogo"] == "caído"
