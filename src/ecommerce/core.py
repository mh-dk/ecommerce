from contextlib import contextmanager
from typing import Annotated

from argon2 import PasswordHasher
from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.orm import Session as SqlAlchemySession

from ecommerce import config

engine = create_engine(
    config.SQLALCHEMY_URL,
    pool_size=config.SQLALCHEMY_POOL_SIZE,
    max_overflow=config.SQLALCHEMY_MAX_OVERFLOW,
    pool_timeout=30,
    pool_pre_ping=True,
)
Session = sessionmaker(engine, expire_on_commit=False)
ph = PasswordHasher()

class Base(DeclarativeBase):
    ...

@contextmanager
def db_session():
    with Session.begin() as session:
            yield session

def get_database_session():
    with db_session() as session:
        yield session


type DbSession = Annotated[SqlAlchemySession, Depends(get_database_session, scope="function")]