import os

from sqlalchemy.orm import declarative_base

from comun.database import crear_bd

DATABASE_URL = os.getenv("PRESTAMOS_DATABASE_URL", "sqlite:///./data/prestamos.db")

engine, SessionLocal, get_db = crear_bd(DATABASE_URL)
Base = declarative_base()
