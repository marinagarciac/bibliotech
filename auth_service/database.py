import os

from sqlalchemy.orm import declarative_base

from comun.database import crear_bd

DATABASE_URL = os.getenv("AUTH_DATABASE_URL", "sqlite:///./data/auth.db")

engine, SessionLocal, get_db = crear_bd(DATABASE_URL)
Base = declarative_base()
