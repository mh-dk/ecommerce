from contextlib import contextmanager
from typing import Annotated, Any

from argon2 import PasswordHasher
from fastapi import Depends
from redis import Redis
from redis.asyncio import Redis as AsyncRedis
from redis.asyncio.retry import Retry as AsyncRetry
from redis.backoff import NoBackoff
from redis.retry import Retry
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
# a redis that is not there is skipped, not waited for: one attempt, and short timeouts
_REDIS: dict[str, Any] = {
    "host": config.REDIS_HOST,
    "port": config.REDIS_PORT,
    "db": config.REDIS_DB,
    "password": config.REDIS_PASSWORD,
    "socket_connect_timeout": config.REDIS_TIMEOUT,
    "socket_timeout": config.REDIS_TIMEOUT,
}
redis = Redis(**_REDIS, retry=Retry(NoBackoff(), 0))
# the same server, for what runs on the event loop: a cache hit is answered from there
async_redis = AsyncRedis(**_REDIS, retry=AsyncRetry(NoBackoff(), 0))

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