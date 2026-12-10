# BiblioTech — Sistema de gestión de préstamos y reservas para bibliotecas

**Asignatura:** Arquitectura del Software — Universidad Intercontinental de la Empresa (UIE)
**Profesor:** Yago Fontenla Seco · **Curso:** 2026–2027
**Equipo:** Marta Gómez Zabal, Carmen Cabadas Magdalena, Marta Arias González, Marina García Currás y Mauro Jacobo Raña

BiblioTech es una API REST basada en microservicios para que una biblioteca de tamaño medio gestione su
catálogo, sus socios y el ciclo completo de préstamo: préstamos, devoluciones, renovaciones, reservas con
lista de espera, multas por retraso, avisos por correo y estadísticas. Está hecha en **Python** siguiendo la
**programación orientada a objetos**, protegida con **tokens JWT** y control de acceso por roles, y
**contenerizada con Docker** (un contenedor por servicio).

---

## Índice

1. [Arranque rápido con Docker](#1-arranque-rápido-con-docker)
2. [Arquitectura](#2-arquitectura)
3. [Estructura del proyecto](#3-estructura-del-proyecto)
4. [Ejecución en local sin Docker](#4-ejecución-en-local-sin-docker)
5. [Autenticación y roles](#5-autenticación-y-roles)
6. [Endpoints](#6-endpoints)
7. [Reglas de negocio](#7-reglas-de-negocio)
8. [Pruebas](#8-pruebas)
9. [Decisiones de seguridad](#9-decisiones-de-seguridad)
10. [Limitaciones conocidas](#10-limitaciones-conocidas)

---

## 1. Arranque rápido con Docker

Requisito: Docker Desktop (Windows/macOS) o Docker Engine con el plugin de Compose (Linux).

```bash
cp .env.example .env          # en Windows: copy .env.example .env
# Editar .env: poner una SECRET_KEY larga y cambiar ADMIN_PASSWORD
docker compose up --build -d
docker compose ps             # los 5 contenedores deben salir como (healthy)
```

- **Swagger (todas las rutas):** http://localhost:8000/docs → botón **Authorize** con el email del
  administrador en *username* y su contraseña.
- **Estado de los servicios:** http://localhost:8000/health
- **Prueba de humo completa:** `python scripts/smoke_test.py` (lee el admin del `.env`).
- **Parar:** `docker compose down` (con `-v` se borran también las bases de datos).

Al arrancar se crea el administrador del `.env` y, si `CARGAR_DATOS_EJEMPLO=true`, un pequeño catálogo
de ejemplo (7 obras y 12 ejemplares). No se crean socios ni contraseñas de ejemplo.

---

## 2. Arquitectura

```text
                 Clientes (Swagger, Postman, una web o una app futura)
                                   │  HTTPS + JWT
                                   ▼
                   ┌──────────────────────────────┐
                   │  API Gateway  :8000          │  único puerto publicado
                   │  enruta · valida JWT · 429   │
                   └──────────────┬───────────────┘
        red interna "backend" (sin acceso desde fuera)
   ┌──────────────┬───────────────┼────────────────┬─────────────────┐
   ▼              ▼               ▼                ▼
 Auth :8001    Catálogo :8002   Préstamos :8003   Notificaciones :8004 ──► SMTP
 usuarios,     obras, autores,  préstamos,        avisos por correo
 login, JWT    ejemplares,      reservas,         (o simulados)
               búsqueda         multas, stats
   │              │               │                │
 auth.db      catalogo.db     prestamos.db     notificaciones.db   (un volumen por servicio)
```

- **Un servicio, una responsabilidad y una base de datos.** Nadie lee las tablas de otro: si Préstamos
  necesita saber si un socio está bloqueado, se lo pregunta a Auth por REST.
- **Llamadas entre servicios:** Préstamos → Auth (estado del socio), Préstamos → Catálogo (estado del
  ejemplar), Préstamos → Notificaciones (avisos, en segundo plano), Notificaciones → Auth (email).
- **Dominio compartido:** las reglas de negocio están en `dominio/` (las clases del diagrama de clases)
  y las usan todos los servicios. La capa de cada servicio solo convierte filas de la base de datos en
  objetos del dominio, llama a sus métodos y guarda el resultado.
- **Sin transacciones distribuidas:** el orden es siempre comprobar en el dominio → cambiar el ejemplar
  en Catálogo con `estado_esperado` → guardar en local; si lo último falla, se deshace el cambio en
  Catálogo (compensación).

---

## 3. Estructura del proyecto

```text
bibliotech/
├── dominio/                  Clases del diagrama de clases (POO pura, sin HTTP ni BD)
│   ├── usuario.py            Usuario (abstracta), Socio, Bibliotecario, Administrador
│   ├── obra.py               Obra (abstracta), Libro, Revista, Multimedia, Autor, Ejemplar
│   ├── prestamo.py           Prestamo, Multa, Reserva
│   ├── biblioteca.py         Biblioteca, Catalogo
│   ├── enums.py              EstadoSocio, EstadoEjemplar, EstadoReserva, Rol
│   ├── errores.py            Excepciones de dominio
│   └── service.py            BibliotecaService (en memoria, como en la Práctica 2)
├── comun/                    Compartido: JWT y roles, configuración, cliente HTTP, errores
├── auth_service/             Microservicio Auth / Usuarios   (Dockerfile + requirements.txt)
├── catalogo_service/         Microservicio Catálogo          (Dockerfile + requirements.txt)
├── prestamos_service/        Microservicio Préstamos         (Dockerfile + requirements.txt)
├── notificaciones_service/   Microservicio Notificaciones    (Dockerfile + requirements.txt)
├── gateway/                  API Gateway                     (Dockerfile + requirements.txt)
├── tests/                    61 pruebas con pytest
├── .github/workflows/ci.yml  Integración continua (pytest + Docker + smoke test)
├── scripts/
│   ├── smoke_test.py         Recorre el flujo completo contra el sistema en marcha
│   └── benchmark_busqueda.py Mide la búsqueda con 50.000 ejemplares (RNF-04)
├── main.py                   Demo por consola del dominio con BibliotecaService (Prácticas 1 y 2)
├── compose.yaml              Los 5 contenedores, redes y volúmenes
├── requirements.txt          Todas las dependencias (para ejecutar en local)
├── requirements-dev.txt      + pytest
└── .env.example              Plantilla de configuración
```

Cada microservicio sigue la estructura de la Práctica 4: `main.py`, `database.py`, `models.py` (ORM),
`schemas.py` (Pydantic), `crud.py`/`servicio.py` (lógica) y `routers/`.

---

## 4. Ejecución en local sin Docker

Python 3.10 o posterior. Desde la raíz del proyecto:

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (Linux/macOS: source .venv/bin/activate)
pip install -r requirements-dev.txt

python main.py                    # demo del dominio por consola, sin servidores
python -m pytest                  # 61 pruebas (unos segundos)
```

Para levantar los servicios a mano hace falta una terminal por servicio y la **misma** `SECRET_KEY` en
todas (PowerShell: `$env:SECRET_KEY="..."`; bash: `export SECRET_KEY=...`):

```bash
uvicorn auth_service.main:app --port 8001
uvicorn catalogo_service.main:app --port 8002
uvicorn prestamos_service.main:app --port 8003
uvicorn notificaciones_service.main:app --port 8004
uvicorn gateway.main:app --port 8000
```

Las bases de datos SQLite se crean en `./data/`.

---

## 5. Autenticación y roles

1. `POST /auth/login` (formulario: `username` = email, `password`). Auth comprueba el hash **bcrypt**
   y devuelve un **JWT HS256** que caduca a los 30 minutos y lleva `sub` (id), `rol`, `email`,
   `nombre` y `num_socio` o `num_empleado`.
2. El cliente lo manda en cada petición: `Authorization: Bearer <token>`.
3. El **gateway** comprueba la firma y la caducidad antes de reenviar (401 si falla). Cada servicio lo
   vuelve a comprobar (defensa en profundidad) y mira el **rol** (403 si no tiene permiso).

| Rol | Puede |
| --- | --- |
| Socio | Buscar, reservar y cancelar, ver sus préstamos, multas y avisos, renovar, darse de baja |
| Bibliotecario | Lo anterior sobre cualquier socio + préstamos, devoluciones, catálogo, socios y multas |
| Administrador | Todo lo del bibliotecario (hereda el rol) + personal y estadísticas |
| `servicio` (interno) | Llamadas entre microservicios; el gateway no lo deja entrar desde fuera |

---

## 6. Endpoints

Todas las rutas se usan a través del gateway (`http://localhost:8000`). 🔓 = pública.

| Servicio | Método y ruta | Rol | Requisito |
| --- | --- | --- | --- |
| Auth | `POST /auth/login` 🔓 | — | RF-01 |
| Auth | `GET /auth/me` · `POST /auth/cambiar-password` | cualquiera | |
| Auth | `POST /socios` 🔓 | — | RF-02, RF-13 |
| Auth | `GET /socios` · `GET /socios/{num}` | bibliotecario (o el propio socio) | RF-13 |
| Auth | `POST /socios/{num}/bloqueo` · `/desbloqueo` | bibliotecario | RF-13 |
| Auth | `DELETE /socios/me` | socio | RNF-09 (RGPD) |
| Auth | `POST /empleados` · `GET /empleados` · `PATCH /empleados/{id}` | administrador | RF-14 |
| Catálogo | `GET /obras` 🔓 (`texto`, `categoria`, `tipo`, `solo_disponibles`) · `GET /obras/{id}` 🔓 | — | RF-03 |
| Catálogo | `POST /obras` · `PATCH /obras/{id}` · `DELETE /obras/{id}` | bibliotecario | RF-12 |
| Catálogo | `POST /obras/{id}/ejemplares` · `GET /ejemplares/{codigo}` · `PATCH /ejemplares/{codigo}/estado` | bibliotecario | RF-12 |
| Catálogo | `GET /autores` 🔓 · `POST /autores` | bibliotecario | RF-12 |
| Préstamos | `POST /prestamos` | bibliotecario | RF-08, RF-09 |
| Préstamos | `POST /prestamos/{id}/devolucion` | bibliotecario | RF-10, RF-11 |
| Préstamos | `POST /prestamos/{id}/renovacion` | socio dueño o bibliotecario | RF-07 |
| Préstamos | `GET /prestamos/me` · `GET /multas/me` · `GET /reservas/me` | socio | RF-06 |
| Préstamos | `GET /prestamos` · `GET /multas` · `GET /reservas/obra/{id}` | bibliotecario | |
| Préstamos | `POST /reservas` · `DELETE /reservas/{id}` | socio | RF-04, RF-05 |
| Préstamos | `POST /multas/{id}/pago` · `POST /reservas/expirar` | bibliotecario | |
| Préstamos | `GET /estadisticas?desde&hasta` | administrador | RF-15 |
| Préstamos | `GET /reglas` 🔓 | — | |
| Notificaciones | `GET /notificaciones` (bibliotecario) · `GET /notificaciones/me` (socio) · `POST /notificaciones/reintentar` (admin) | | RF-11 |

**Códigos HTTP:** `201` creado · `204` sin contenido · `401` sin token o token no válido · `403` sin
permiso (o socio bloqueado/con multas al reservar) · `404` no existe · `409` la regla de negocio no lo
permite (con el motivo en `detail`) · `422` datos que no cumplen el esquema · `429` demasiados intentos
de login · `503` un servicio del que dependemos no responde.

---

## 7. Reglas de negocio

| Regla | Valor | Dónde está |
| --- | --- | --- |
| Duración del préstamo | 15 días | `Prestamo.DIAS_PRESTAMO` |
| Renovaciones | 1, sin multas, sin reservas sobre la obra y sin estar vencido | `Prestamo.renovar()` |
| Préstamos simultáneos | máximo 3 | `Socio.MAX_PRESTAMOS` |
| Multa por retraso | 0,50 € por día | `Multa.IMPORTE_DIA`, `Multa.calcular()` |
| Recogida de reserva | 48 horas | `Reserva.HORAS_RECOGIDA` |
| Lista de espera | por orden de llegada | `Obra.siguiente_reserva()` |
| Cambios de estado del ejemplar | solo los permitidos (p. ej. no se da de baja uno prestado) | `Ejemplar.TRANSICIONES` |

Las reservas caducadas se revisan solas cada `EXPIRAR_RESERVAS_CADA_MIN` minutos (10 por defecto).

---

## 8. Pruebas

```bash
pip install -r requirements-dev.txt
python -m pytest -v                         # 61 pruebas, sin Docker
python scripts/smoke_test.py                # contra el sistema arrancado con Docker
python scripts/benchmark_busqueda.py        # RNF-04: búsqueda con 50.000 ejemplares
```

| Fichero | Qué prueba |
| --- | --- |
| `tests/test_dominio.py` | Las clases del dominio: herencia, abstractas, polimorfismo, reglas de préstamo, multas, reservas |
| `tests/test_auth.py` | Registro, hash, login, tokens caducados o falsos, roles, bloqueo, personal, baja RGPD, numeración |
| `tests/test_catalogo.py` | Búsqueda sin tildes, validación por tipo, ejemplares, transiciones, retirar obras |
| `tests/test_prestamos.py` | Las tres secuencias del diseño, límites, multas, renovación, reservas, servicios caídos |
| `tests/test_gateway.py` | Rutas públicas, 401, tokens internos, límite de login, flujo completo, `/health`, `/docs` |

En las pruebas bcrypt usa 4 rondas (`BCRYPT_ROUNDS=4`) para que vayan rápido; en producción son 12.
Los cuatro servicios se levantan en memoria y se llaman entre ellos de verdad (con
`TestClient`), así que también se prueban las llamadas REST entre microservicios y qué pasa cuando
uno de ellos se cae.

**Integración continua:** `.github/workflows/ci.yml` lanza en GitHub, en cada push a `main`, las
pruebas, el build de las cinco imágenes, el arranque con `docker compose up --wait` y el smoke test.

---

## 9. Decisiones de seguridad

- **Contraseñas con bcrypt** (con *salt*); el hash nunca sale por la API.
- **JWT con caducidad** (30 min) firmados con una `SECRET_KEY` que llega por el `.env` y no está en el código.
- **Mismo mensaje de error** en el login falle el email o la contraseña.
- **Mínimo privilegio:** cada endpoint declara qué roles lo pueden usar; el administrador hereda los
  permisos del bibliotecario.
- **Un socio solo ve lo suyo:** préstamos, multas y reservas ajenos responden 404 (no se revela que existen).
- **Nadie se hace administrador a sí mismo:** el registro público solo crea socios; el primer
  administrador sale del `.env` y los demás los crea un administrador.
- **Gateway como única puerta:** solo publica el puerto 8000; los servicios están en una red interna
  de Docker. Rechaza tokens internos y la creación directa de notificaciones, y limita a 10 los intentos
  de login por minuto e IP (429).
- **Contenedores endurecidos:** usuario sin privilegios, código de solo lectura, sistema de ficheros
  `read_only`, `cap_drop: ALL` y `no-new-privileges`.
- **RGPD:** al darse de baja se anonimizan el nombre y el email del socio.

---

## 10. Limitaciones conocidas

- Todos los servicios comparten la misma clave HS256; con RS256 solo Auth podría firmar.
- Un token sigue siendo válido hasta que caduca aunque se desactive la cuenta (no hay lista de revocación).
- SQLite por servicio: perfecto para la demo, pero en producción iría PostgreSQL.
- Sin transacciones distribuidas: hay compensación, pero no un patrón Saga completo ni mensajería.
- Los avisos se mandan por HTTP en segundo plano; con una cola (RabbitMQ) no se perdería ninguno.
- Sin HTTPS dentro del compose: en producción iría detrás de un proxy con TLS.
