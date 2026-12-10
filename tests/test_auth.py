"""Servicio de Auth: registro, login con JWT, roles, socios y personal."""

from jose import jwt

from comun.config import ALGORITHM, settings
from comun.seguridad import crear_token

from .conftest import PASSWORD


def test_registro_y_login_devuelve_jwt_con_rol(sistema):
    socio = sistema.registrar_socio()
    assert socio["num_socio"] == "S-00001" and socio["rol"] == "socio"
    assert "password" not in socio and "password_hash" not in socio
    r = sistema.auth.post("/auth/login", data={"username": "ANA@correo.es", "password": PASSWORD})
    assert r.status_code == 200
    payload = jwt.decode(r.json()["access_token"], settings.secret_key, algorithms=[ALGORITHM])
    assert payload["rol"] == "socio" and payload["sub"] == str(socio["id"]) and "exp" in payload


def test_email_duplicado_409(sistema):
    sistema.registrar_socio()
    r = sistema.auth.post("/socios", json={"nombre": "Otra", "email": "ana@correo.es", "password": PASSWORD})
    assert r.status_code == 409


def test_validaciones_de_registro_422(sistema):
    malos = [{"nombre": "", "email": "a@b.es", "password": PASSWORD},
             {"nombre": "A", "email": "no-es-email", "password": PASSWORD},
             {"nombre": "A", "email": "a@b.es", "password": "corta"}]
    for datos in malos:
        assert sistema.auth.post("/socios", json=datos).status_code == 422


def test_login_incorrecto_mismo_mensaje(sistema):
    sistema.registrar_socio()
    r1 = sistema.auth.post("/auth/login", data={"username": "ana@correo.es", "password": "mala-mala"})
    r2 = sistema.auth.post("/auth/login", data={"username": "nadie@correo.es", "password": "mala-mala"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()


def test_tokens_no_validos(sistema):
    caducado = crear_token({"sub": "1", "rol": "socio"}, minutos=-1)
    otra_clave = jwt.encode({"sub": "1", "rol": "administrador"}, "otra-clave", algorithm=ALGORITHM)
    for token in ("basura", caducado, otra_clave):
        r = sistema.auth.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401
    assert sistema.auth.get("/auth/me").status_code == 401


def test_permisos_por_rol(escenario):
    s = escenario
    assert s.auth.get("/socios", headers=s.h_ana).status_code == 403          # socio
    assert s.auth.get("/socios", headers=s.h_biblio).status_code == 200       # bibliotecario
    assert s.auth.get("/empleados", headers=s.h_biblio).status_code == 403    # solo admin
    assert s.auth.get("/empleados", headers=s.h_admin).status_code == 200
    # un socio solo ve su propia ficha
    assert s.auth.get(f"/socios/{s.luis['num_socio']}", headers=s.h_ana).status_code == 403
    assert s.auth.get(f"/socios/{s.ana['num_socio']}", headers=s.h_ana).status_code == 200


def test_bloquear_y_desbloquear(escenario):
    s = escenario
    num = s.ana["num_socio"]
    r = s.auth.post(f"/socios/{num}/bloqueo", headers=s.h_biblio, json={"motivo": "Libro dañado"})
    assert r.json()["estado"] == "BLOQUEADO" and r.json()["motivo_bloqueo"] == "Libro dañado"
    assert s.auth.post(f"/socios/{num}/desbloqueo", headers=s.h_biblio).json()["estado"] == "ACTIVO"
    assert s.auth.post(f"/socios/{num}/desbloqueo", headers=s.h_biblio).status_code == 409


def test_gestion_de_personal(escenario):
    s = escenario
    r = s.auth.post("/empleados", headers=s.h_admin,
                    json={"nombre": "Nuevo", "email": "nuevo@biblio.es", "password": PASSWORD, "turno": "tarde"})
    assert r.status_code == 201 and r.json()["num_empleado"].startswith("E-")
    emp_id = r.json()["id"]
    r = s.auth.patch(f"/empleados/{emp_id}", headers=s.h_admin, json={"activo": False})
    assert r.json()["activo"] is False
    # una cuenta desactivada ya no puede entrar
    r = s.auth.post("/auth/login", data={"username": "nuevo@biblio.es", "password": PASSWORD})
    assert r.status_code == 401
    me = s.auth.get("/auth/me", headers=s.h_admin).json()
    assert s.auth.patch(f"/empleados/{me['id']}", headers=s.h_admin, json={"activo": False}).status_code == 409


def test_baja_rgpd_anonimiza(escenario):
    s = escenario
    assert s.auth.delete("/socios/me", headers=s.h_ana).status_code == 204
    ficha = s.auth.get(f"/socios/{s.ana['num_socio']}", headers=s.h_biblio).json()
    assert ficha["estado"] == "BAJA" and "ana" not in ficha["email"] and ficha["nombre"] == "Socio dado de baja"
    r = s.auth.post("/auth/login", data={"username": "ana@correo.es", "password": PASSWORD})
    assert r.status_code == 401


def test_baja_no_permitida_con_prestamo(escenario):
    s = escenario
    s.prestamos.post("/prestamos", headers=s.h_biblio,
                     json={"num_socio": s.ana["num_socio"], "codigo_barras": s.codigos[0]})
    r = s.auth.delete("/socios/me", headers=s.h_ana)
    assert r.status_code == 409 and "préstamos" in r.json()["detail"]


def test_cambiar_password(escenario):
    s = escenario
    r = s.auth.post("/auth/cambiar-password", headers=s.h_ana, json={"actual": PASSWORD, "nueva": "nueva-clave-1"})
    assert r.status_code == 204
    s.login("ana@correo.es", "nueva-clave-1")


def test_numeracion_propia_de_socios_y_empleados(escenario):
    """Los socios van S-00001, S-00002... aunque haya empleados dados de alta antes."""
    s = escenario
    assert (s.ana["num_socio"], s.luis["num_socio"]) == ("S-00001", "S-00002")
    empleados = s.auth.get("/empleados", headers=s.h_admin).json()
    assert [e["num_empleado"] for e in empleados] == ["E-0001", "E-0002"]
