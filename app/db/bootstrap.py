# app/db/bootstrap.py
from sqlalchemy.exc import OperationalError
from sqlalchemy.engine.url import make_url

from .core import DATABASE_URL, engine, Base
from . import models  # <-- important: register models with Base


def init_db() -> None:
    try:
        Base.metadata.create_all(bind=engine)
    except OperationalError as exc:
        url = make_url(DATABASE_URL)
        safe_url = url.set(password="***") if url.password else url
        raise RuntimeError(
            "Database initialization failed. "
            f"Cannot connect to DATABASE_URL={safe_url}. "
            "Start PostgreSQL, verify the database exists, and check your .env credentials."
        ) from exc
