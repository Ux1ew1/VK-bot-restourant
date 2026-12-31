import os
from sqlalchemy import create_engine, URL
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def database():
    return create_engine(os.getenv("DATABASE_URL") or URL.create(
        "postgresql+psycopg", username="assistant", password=os.environ["POSTGRES_PASSWORD"],
        host="db", database="assistant"
    ), pool_pre_ping=True)
