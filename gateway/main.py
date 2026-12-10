"""API Gateway de BiblioTech: único punto de entrada para los clientes.

Qué hace:
  1. Enruta cada petición al microservicio que le toca según el prefijo de la ruta.
  2. Rechaza (401) las peticiones sin token JWT válido, salvo las rutas públicas.
  3. No deja pasar tokens internos de servicio ni la creación directa de
     notificaciones: eso solo lo hacen los servicios entre ellos.
  4. Limita los intentos de login por IP (frena ataques de fuerza bruta).
  5. Junta la documentación OpenAPI de todos los servicios en un único /docs.

    uvicorn gateway.main:app --port 8000 --reload
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response, status
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from jose import JWTError

from comun.config import settings
from comun.seguridad import ROL_SERVICIO, decodificar_token

log = logging.getLogger("gateway")

SERVICIOS = {
    "auth": settings.auth_url,
    "catalogo": settings.catalogo_url,
    "prestamos": settings.prestamos_url,
    "notificaciones": settings.notificaciones_url,
}

# Prefijo de la ruta -> servicio
RUTAS = {
    "auth": "auth", "socios": "auth", "empleados": "auth", "usuarios": "auth",
    "obras": "catalogo", "autores": "catalogo", "ejemplares": "catalogo",
    "prestamos": "prestamos", "reservas": "prestamos", "multas": "prestamos",
    "estadisticas": "prestamos", "reglas": "prestamos",
    "notificaciones": "notificaciones",
}

# Rutas que no necesitan token (registro, login y consulta del catálogo)
PUBLICAS = [
    ("POST", "/auth/login"),
    ("POST", "/socios"),
    ("GET", "/obras"),
    ("GET", "/autores"),
    ("GET", "/reglas"),
]

# Cabeceras que no se reenvían tal cual (las gestiona cada conexión)
CABECERAS_SALTO = {"host", "content-length", "connection", "keep-alive", "transfer-encoding",
                   "te", "trailer", "upgrade", "proxy-authorization", "content-encoding"}

LOGIN_MAX_INTENTOS = int(os.getenv("LOGIN_MAX_INTENTOS_MIN", "10"))
_intentos_login: dict[str, deque] = defaultdict(deque)

# Clientes HTTP hacia cada servicio (en los tests se sustituyen por la app en memoria)
clientes: dict[str, httpx.AsyncClient] = {}


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    for nombre, url in SERVICIOS.items():
        clientes.setdefault(nombre, httpx.AsyncClient(base_url=url, timeout=settings.timeout_servicios + 2))
    yield
    for c in clientes.values():
        await c.aclose()
    clientes.clear()


app = FastAPI(
    title="BiblioTech · API Gateway",
    version=settings.app_version,
    docs_url=None, redoc_url=None, openapi_url=None,  # los servimos nosotros (combinados)
    lifespan=ciclo_de_vida,
)


def es_publica(metodo: str, ruta: str) -> bool:
    for m, prefijo in PUBLICAS:
        if metodo == m and (ruta == prefijo or (m == "GET" and ruta.startswith(prefijo + "/"))):
            return True
    return False


def _demasiados_logins(ip: str) -> bool:
    ahora = time.monotonic()
    cola = _intentos_login[ip]
    while cola and ahora - cola[0] > 60:
        cola.popleft()
    cola.append(ahora)
    return len(cola) > LOGIN_MAX_INTENTOS


def _error(codigo: int, detalle: str, cabeceras: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=codigo, content={"detail": detalle}, headers=cabeceras)


# ---------------------------------------------------------------------- #
# Endpoints propios del gateway
# ---------------------------------------------------------------------- #
@app.get("/", include_in_schema=False)
def raiz():
    return {"mensaje": "API de BiblioTech. Documentación en /docs", "version": settings.app_version}


@app.get("/health", tags=["General"])
async def health():
    """Estado del gateway y de cada microservicio."""
    estado = {}
    for nombre, cliente in clientes.items():
        try:
            r = await cliente.get("/health", timeout=2)
            estado[nombre] = "ok" if r.status_code == 200 else f"error {r.status_code}"
        except httpx.HTTPError:
            estado[nombre] = "caído"
    global_ok = all(v == "ok" for v in estado.values())
    return JSONResponse(status_code=200 if global_ok else 503,
                        content={"status": "ok" if global_ok else "degradado", "servicios": estado})


@app.get("/openapi.json", include_in_schema=False)
async def openapi_combinado():
    """Une los OpenAPI de los servicios para tener un único Swagger en /docs."""
    combinado = {
        "openapi": "3.1.0",
        "info": {"title": "BiblioTech API", "version": settings.app_version,
                 "description": "API REST de BiblioTech a través del gateway. Para las rutas "
                                "protegidas pulsa **Authorize** y entra con tu email y contraseña."},
        "paths": {}, "components": {"schemas": {}, "securitySchemes": {}},
    }
    for nombre, cliente in clientes.items():
        try:
            spec = (await cliente.get("/openapi.json", timeout=2)).json()
        except (httpx.HTTPError, ValueError):
            continue
        for ruta, operaciones in spec.get("paths", {}).items():
            if ruta == "/health":
                continue
            combinado["paths"].setdefault(ruta, {}).update(operaciones)
        componentes = spec.get("components", {})
        combinado["components"]["schemas"].update(componentes.get("schemas", {}))
        combinado["components"]["securitySchemes"].update(componentes.get("securitySchemes", {}))
    return combinado


@app.get("/docs", include_in_schema=False)
def docs():
    return get_swagger_ui_html(openapi_url="/openapi.json", title="BiblioTech API")


# ---------------------------------------------------------------------- #
# Proxy
# ---------------------------------------------------------------------- #
@app.api_route("/{ruta:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def proxy(ruta: str, request: Request):
    ruta = "/" + ruta
    metodo = request.method
    prefijo = ruta.strip("/").split("/")[0]
    servicio = RUTAS.get(prefijo)
    if servicio is None:
        return _error(status.HTTP_404_NOT_FOUND, f"Ruta no encontrada: {ruta}")

    # La creación de notificaciones es solo entre servicios
    if servicio == "notificaciones" and metodo == "POST" and ruta.rstrip("/") == "/notificaciones":
        return _error(status.HTTP_403_FORBIDDEN, "Operación interna")

    if ruta == "/auth/login" and metodo == "POST":
        ip = request.client.host if request.client else "desconocida"
        if _demasiados_logins(ip):
            return _error(status.HTTP_429_TOO_MANY_REQUESTS,
                          "Demasiados intentos de login. Espera un minuto.", {"Retry-After": "60"})

    if not es_publica(metodo, ruta):
        cabecera = request.headers.get("authorization", "")
        if not cabecera.lower().startswith("bearer "):
            return _error(status.HTTP_401_UNAUTHORIZED, "Falta el token", {"WWW-Authenticate": "Bearer"})
        try:
            usuario = decodificar_token(cabecera[7:])
        except JWTError:
            return _error(status.HTTP_401_UNAUTHORIZED, "Token no válido o caducado",
                          {"WWW-Authenticate": "Bearer"})
        if usuario.rol == ROL_SERVICIO:
            return _error(status.HTTP_403_FORBIDDEN, "Los tokens internos no se aceptan desde fuera")

    id_peticion = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    cabeceras = {k: v for k, v in request.headers.items() if k.lower() not in CABECERAS_SALTO}
    cabeceras["x-request-id"] = id_peticion
    cabeceras["x-forwarded-for"] = request.client.host if request.client else ""

    inicio = time.perf_counter()
    try:
        respuesta = await clientes[servicio].request(
            metodo, ruta, params=request.query_params, content=await request.body(), headers=cabeceras,
        )
    except httpx.HTTPError:
        log.warning("%s %s -> servicio %s no disponible", metodo, ruta, servicio)
        return _error(status.HTTP_503_SERVICE_UNAVAILABLE, f"El servicio de {servicio} no está disponible")

    ms = (time.perf_counter() - inicio) * 1000
    log.info("[%s] %s %s -> %s %s (%.0f ms)", id_peticion, metodo, ruta, servicio, respuesta.status_code, ms)
    salida = {k: v for k, v in respuesta.headers.items() if k.lower() not in CABECERAS_SALTO}
    salida["x-request-id"] = id_peticion
    return Response(content=respuesta.content, status_code=respuesta.status_code, headers=salida)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8000")))
