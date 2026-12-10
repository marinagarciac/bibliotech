"""Prueba de humo de BiblioTech contra el sistema en marcha (por el gateway).

Recorre el flujo completo de la biblioteca con peticiones HTTP reales. Solo usa
la librería estándar, así que no hay que instalar nada.

    python scripts/smoke_test.py                       # http://localhost:8000 y datos del .env
    python scripts/smoke_test.py http://localhost:8000 admin@bibliotech.local Admin-Demo-2026

Se puede lanzar varias veces: cada ejecución crea usuarios y obras nuevas.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path


def leer_env() -> dict:
    fichero = Path(__file__).resolve().parent.parent / ".env"
    datos = {}
    if fichero.exists():
        for linea in fichero.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.strip().startswith("#"):
                k, v = linea.split("=", 1)
                datos[k.strip()] = v.strip()
    return datos


ENV = leer_env()
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
ADMIN_EMAIL = sys.argv[2] if len(sys.argv) > 2 else os.getenv("ADMIN_EMAIL", ENV.get("ADMIN_EMAIL", ""))
ADMIN_PASSWORD = sys.argv[3] if len(sys.argv) > 3 else os.getenv("ADMIN_PASSWORD", ENV.get("ADMIN_PASSWORD", ""))
SUFIJO = str(int(time.time()))[-6:]
PASSWORD = "contraseña-de-prueba"
fallos = 0


def peticion(metodo, ruta, token=None, json_body=None, form=None):
    cabeceras = {}
    datos = None
    if token:
        cabeceras["Authorization"] = f"Bearer {token}"
    if json_body is not None:
        datos = json.dumps(json_body).encode()
        cabeceras["Content-Type"] = "application/json"
    if form is not None:
        datos = urllib.parse.urlencode(form).encode()
        cabeceras["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(BASE + ruta, data=datos, headers=cabeceras, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            codigo, cuerpo = r.status, r.read()
    except urllib.error.HTTPError as e:
        codigo, cuerpo = e.code, e.read()
    try:
        return codigo, json.loads(cuerpo)
    except ValueError:
        return codigo, cuerpo  # p. ej. el HTML de /docs


def comprobar(descripcion, condicion, detalle=""):
    global fallos
    if condicion:
        print(f"  [OK] {descripcion}")
    else:
        fallos += 1
        print(f"  [FALLO] {descripcion} {detalle}")


def login(email, password):
    codigo, r = peticion("POST", "/auth/login", form={"username": email, "password": password})
    if codigo != 200:
        print(f"No se pudo iniciar sesión con {email}: {codigo} {r}")
        sys.exit(1)
    return r["access_token"]


def main():
    print(f"Prueba de humo contra {BASE}\n")
    if not ADMIN_EMAIL or not ADMIN_PASSWORD:
        print("Faltan ADMIN_EMAIL y ADMIN_PASSWORD (en el .env o como argumentos)")
        sys.exit(1)

    print("1. Infraestructura")
    codigo, r = peticion("GET", "/health")
    comprobar("GET /health -> los 4 servicios ok", codigo == 200 and set(r["servicios"].values()) == {"ok"}, r)
    codigo, r = peticion("GET", "/docs")
    comprobar("GET /docs (Swagger combinado)", codigo == 200)

    print("2. Seguridad")
    comprobar("Sin token -> 401", peticion("GET", "/prestamos/me")[0] == 401)
    comprobar("Token falso -> 401", peticion("GET", "/prestamos/me", token="abc.def.ghi")[0] == 401)
    comprobar("Login con contraseña mala -> 401",
              peticion("POST", "/auth/login", form={"username": ADMIN_EMAIL, "password": "mala-mala"})[0] == 401)
    t_admin = login(ADMIN_EMAIL, ADMIN_PASSWORD)
    comprobar("Login del administrador -> JWT", bool(t_admin))

    print("3. Usuarios")
    biblio_email = f"biblio{SUFIJO}@bibliotech.local"
    codigo, r = peticion("POST", "/empleados", t_admin,
                         {"nombre": "Pablo Mostrador", "email": biblio_email, "password": PASSWORD})
    comprobar("Admin da de alta a un bibliotecario -> 201", codigo == 201, r)
    t_biblio = login(biblio_email, PASSWORD)
    socios = []
    for nombre in ("Ana García", "Luis Pérez"):
        email = f"{nombre.split()[0].lower()}{SUFIJO}@correo.es"
        codigo, r = peticion("POST", "/socios", json_body={"nombre": nombre, "email": email, "password": PASSWORD})
        comprobar(f"Registro público de {nombre} -> 201", codigo == 201, r)
        socios.append((r["num_socio"], login(email, PASSWORD)))
    (ana, t_ana), (luis, t_luis) = socios
    comprobar("Un socio no puede listar socios -> 403", peticion("GET", "/socios", t_ana)[0] == 403)

    print("4. Catálogo")
    codigo, r = peticion("GET", "/obras?texto=marquez")
    comprobar("Búsqueda pública sin tildes ('marquez')", codigo == 200, r)
    codigo, obra = peticion("POST", "/obras", t_biblio, {
        "tipo": "libro", "titulo": f"Libro de prueba {SUFIJO}", "isbn": f"978-0-{SUFIJO}-00-0",
        "categoria": "Pruebas"})
    comprobar("Bibliotecario crea una obra -> 201", codigo == 201, obra)
    codigo_barras = f"EJ-SMOKE-{SUFIJO}"
    codigo, r = peticion("POST", f"/obras/{obra['id']}/ejemplares", t_biblio, {"codigo_barras": codigo_barras})
    comprobar("Añade un ejemplar -> 201", codigo == 201, r)
    comprobar("Un socio no puede crear obras -> 403",
              peticion("POST", "/obras", t_ana, {"tipo": "revista", "titulo": "X", "issn": "1234-5678"})[0] == 403)

    print("5. Préstamo, reserva y devolución (secuencias 1, 2 y 3)")
    codigo, p = peticion("POST", "/prestamos", t_biblio, {"num_socio": ana, "codigo_barras": codigo_barras})
    comprobar("Préstamo a Ana -> 201 (15 días)", codigo == 201
              and p["fecha_vencimiento"] == (date.today() + timedelta(days=15)).isoformat(), p)
    codigo, r = peticion("POST", "/prestamos", t_biblio, {"num_socio": luis, "codigo_barras": codigo_barras})
    comprobar("El mismo ejemplar a Luis -> 409", codigo == 409, r)
    codigo, res = peticion("POST", "/reservas", t_luis, {"obra_id": obra["id"]})
    comprobar("Luis reserva -> lista de espera, posición 1",
              codigo == 201 and res["estado"] == "PENDIENTE" and res["posicion_lista"] == 1, res)
    codigo, r = peticion("POST", f"/prestamos/{p['id']}/renovacion", t_ana)
    comprobar("Ana no puede renovar (hay reserva) -> 409", codigo == 409, r)
    fecha = (date.today() + timedelta(days=18)).isoformat()
    codigo, d = peticion("POST", f"/prestamos/{p['id']}/devolucion", t_biblio, {"fecha": fecha})
    comprobar("Devolución con 3 días de retraso -> multa de 1,50 €",
              codigo == 200 and d["multa"] and d["multa"]["importe"] == 1.5, d)
    comprobar("El ejemplar queda apartado para Luis",
              d.get("reserva_avisada", {}) and d["reserva_avisada"]["num_socio"] == luis, d)

    print("6. Multas")
    codigo, r = peticion("POST", "/reservas", t_ana, {"obra_id": obra["id"]})
    comprobar("Ana con multa no puede reservar -> 403", codigo == 403, r)
    codigo, r = peticion("POST", f"/multas/{d['multa']['id']}/pago", t_biblio)
    comprobar("Pago de la multa en mostrador", codigo == 200 and r["pagada"], r)
    codigo, r = peticion("POST", "/prestamos", t_biblio, {"num_socio": luis, "codigo_barras": codigo_barras})
    comprobar("Luis recoge su reserva -> 201", codigo == 201, r)

    print("7. Notificaciones y estadísticas")
    time.sleep(1)  # los avisos se envían en segundo plano
    codigo, avisos = peticion("GET", f"/notificaciones?num_socio={luis}", t_biblio)
    comprobar("Aviso de reserva disponible enviado a Luis",
              codigo == 200 and any(a["tipo"] == "reserva_disponible" for a in avisos), avisos)
    comprobar("Un bibliotecario no ve estadísticas -> 403", peticion("GET", "/estadisticas", t_biblio)[0] == 403)
    codigo, e = peticion("GET", "/estadisticas", t_admin)
    comprobar("Estadísticas del administrador", codigo == 200 and e["prestamos_en_periodo"] >= 2, e)

    print()
    if fallos:
        print(f"RESULTADO: {fallos} FALLO(S)")
        sys.exit(1)
    print("RESULTADO: TODO CORRECTO")


if __name__ == "__main__":
    main()
