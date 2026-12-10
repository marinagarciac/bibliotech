"""Configuración común de las pruebas.

Las variables de entorno se fijan ANTES de importar nada: cada servicio usa una
base de datos SQLite en memoria y todos comparten la misma clave de firma.

Los cuatro microservicios se levantan dentro del mismo proceso con TestClient y
se "conectan" entre ellos con ClienteServicio.sustituir, de forma que las
llamadas HTTP internas (Préstamos -> Catálogo, etc.) llegan a la app en memoria.
"""

import os

os.environ.update({
    "AUTH_DATABASE_URL": "sqlite://",
    "CATALOGO_DATABASE_URL": "sqlite://",
    "PRESTAMOS_DATABASE_URL": "sqlite://",
    "NOTIFICACIONES_DATABASE_URL": "sqlite://",
    "SECRET_KEY": "clave-solo-para-las-pruebas",
    "CARGAR_DATOS_EJEMPLO": "false",
    "EXPIRAR_RESERVAS_CADA_MIN": "0",
    "ADMIN_EMAIL": "",
    "SMTP_HOST": "",
    "BCRYPT_ROUNDS": "4",  # hash bcrypt real pero barato, para que las pruebas vayan rápido
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from auth_service import crud as auth_crud  # noqa: E402
from auth_service.database import Base as AuthBase, SessionLocal as AuthSession, engine as auth_engine  # noqa: E402
from auth_service.main import app as auth_app  # noqa: E402
from catalogo_service.database import Base as CatBase, engine as cat_engine  # noqa: E402
from catalogo_service.main import app as catalogo_app  # noqa: E402
from comun.config import settings  # noqa: E402
from comun.http import ClienteServicio  # noqa: E402
from notificaciones_service.database import Base as NotBase, engine as not_engine  # noqa: E402
from notificaciones_service.main import app as notificaciones_app  # noqa: E402
from prestamos_service.database import Base as PresBase, engine as pres_engine  # noqa: E402
from prestamos_service.main import app as prestamos_app  # noqa: E402

PASSWORD = "contraseña-segura"


class Sistema:
    """Los cuatro servicios en memoria y atajos para las pruebas."""

    def __init__(self):
        self.auth = TestClient(auth_app)
        self.catalogo = TestClient(catalogo_app)
        self.prestamos = TestClient(prestamos_app)
        self.notificaciones = TestClient(notificaciones_app)
        self.urls = {
            settings.auth_url: self.auth,
            settings.catalogo_url: self.catalogo,
            settings.prestamos_url: self.prestamos,
            settings.notificaciones_url: self.notificaciones,
        }

    def conectar(self):
        for url, cliente in self.urls.items():
            ClienteServicio.sustituir(url, cliente)

    def desconectar(self, url: str):
        """Simula que un servicio se ha caído."""
        ClienteServicio.sustituir(url, None)

    # --- usuarios ---
    def crear_empleado(self, email="admin@biblio.es", rol="administrador", nombre="Laura Admin"):
        with AuthSession() as db:
            return auth_crud.crear_empleado(db, nombre, email, PASSWORD, rol, nivel_acceso=5)

    def login(self, email, password=PASSWORD):
        r = self.auth.post("/auth/login", data={"username": email, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def registrar_socio(self, email="ana@correo.es", nombre="Ana García"):
        r = self.auth.post("/socios", json={"nombre": nombre, "email": email, "password": PASSWORD})
        assert r.status_code == 201, r.text
        return r.json()

    # --- catálogo ---
    def crear_libro(self, h, titulo="Cien años de soledad", isbn="978-84-376-0494-7", ejemplares=1):
        r = self.catalogo.post("/obras", headers=h, json={"tipo": "libro", "titulo": titulo, "isbn": isbn,
                                                          "categoria": "Novela"})
        assert r.status_code == 201, r.text
        obra = r.json()
        codigos = []
        for i in range(ejemplares):
            codigo = f"EJ-{obra['id']:03d}-{i + 1}"
            r = self.catalogo.post(f"/obras/{obra['id']}/ejemplares", headers=h,
                                   json={"codigo_barras": codigo, "ubicacion": "Sala 1"})
            assert r.status_code == 201, r.text
            codigos.append(codigo)
        return obra, codigos

    def estado_ejemplar(self, h, codigo):
        return self.catalogo.get(f"/ejemplares/{codigo}", headers=h).json()["estado"]


@pytest.fixture
def sistema():
    for base, engine in ((AuthBase, auth_engine), (CatBase, cat_engine),
                         (PresBase, pres_engine), (NotBase, not_engine)):
        base.metadata.drop_all(bind=engine)
        base.metadata.create_all(bind=engine)
    s = Sistema()
    s.conectar()
    yield s
    for url in s.urls:
        ClienteServicio.sustituir(url, None)


@pytest.fixture
def escenario(sistema):
    """Administrador, bibliotecario, dos socios y un libro con un ejemplar."""
    s = sistema
    s.crear_empleado()
    s.h_admin = s.login("admin@biblio.es")
    s.crear_empleado("pablo@biblio.es", "bibliotecario", "Pablo Mostrador")
    s.h_biblio = s.login("pablo@biblio.es")
    s.ana = s.registrar_socio()
    s.luis = s.registrar_socio("luis@correo.es", "Luis Pérez")
    s.h_ana = s.login("ana@correo.es")
    s.h_luis = s.login("luis@correo.es")
    s.obra, s.codigos = s.crear_libro(s.h_biblio)
    return s
