# syntax=docker/dockerfile:1
# =============================================================================
# Dockerfile — BiblioTech · Notificaciones
#
# Se construye desde la RAÍZ del proyecto (lo hace docker compose):
#     docker build -f notificaciones_service/Dockerfile -t bibliotech-notificaciones_service .
# porque además del código del servicio necesita los paquetes comunes.
#
# Build multi-stage como en la Práctica 3:
#   1) builder -> instala las dependencias en un entorno virtual (/opt/venv)
#   2) runtime -> imagen final mínima: Python, el venv y el código
# =============================================================================

ARG PYTHON_IMAGE=python:3.12-slim

# -----------------------------------------------------------------------------
# Etapa 1: builder
# -----------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

# Solo requirements.txt antes que el código: si las dependencias no cambian,
# Docker reutiliza esta capa y el build es mucho más rápido
COPY notificaciones_service/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# -----------------------------------------------------------------------------
# Etapa 2: runtime
# -----------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

ARG APP_VERSION=1.0.0

LABEL org.opencontainers.image.title="bibliotech-notificaciones_service" \
      org.opencontainers.image.description="BiblioTech - Notificaciones" \
      org.opencontainers.image.authors="Marta Gómez Zabal, Carmen Cabadas Magdalena, Marta Arias González, Marina García Currás, Mauro Jacobo Raña" \
      org.opencontainers.image.version="${APP_VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}" \
    HOST=0.0.0.0 \
    PORT=8004 \
    APP_VERSION=${APP_VERSION}

# Usuario sin privilegios: el contenedor NO se ejecuta como root
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY comun/ ./comun/
COPY dominio/ ./dominio/
COPY notificaciones_service/ ./notificaciones_service/

# El código es de root y el usuario "app" solo puede leerlo y ejecutarlo
RUN rm -f ./notificaciones_service/requirements.txt ./notificaciones_service/Dockerfile \
 && chown -R root:app /app \
 && chmod -R u=rwX,g=rX,o= /app \
 && mkdir -p /app/data && chown app:app /app/data

USER app
EXPOSE 8004

HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --start-interval=2s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8004'), timeout=2)" || exit 1

# Forma exec: el proceso recibe directamente las señales de parada de Docker
CMD ["python", "-m", "notificaciones_service.main"]
