"""Creación del motor de SQLAlchemy (igual que database.py de la P4).

Cada microservicio llama a crear_bd() con SU propia URL: cada uno tiene su
base de datos y nadie toca las tablas de otro.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


def crear_bd(url: str):
    if url in ("sqlite://", "sqlite:///:memory:"):
        # En memoria (tests): todas las sesiones comparten la misma conexión
        engine = create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    elif url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False})
    else:
        engine = create_engine(url, pool_pre_ping=True)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    return engine, SessionLocal, get_db
