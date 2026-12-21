"""Shared fixtures for the unit tests.

every test runs against a throwaway in-memory sqlite database: no real
database and no network is ever touched. each test gets a fresh schema and
a fresh session, and the service functions receive that session like they
would receive the real one.
"""

import math
import os

# the app reads its settings from the environment at import time, before any
# fixture runs, so fallback values have to be in place before the first
# ecommerce import. a local .env still wins (it is loaded with override=True)
# and only affects the global engine, which the tests never connect through.
os.environ.setdefault("JWT_SECRET", "unit-tests-secret-0123456789abcdef0123456789")
os.environ.setdefault("SQLALCHEMY_URL", "sqlite+pysqlite://")

import fnmatch
from collections.abc import Callable, Iterator, Sequence
from decimal import Decimal
from typing import Self

import pytest
from sqlalchemy import BigInteger, create_engine, event
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from ecommerce import core
from ecommerce.cache import service as cache_service
from ecommerce.cart.models import CartItem
from ecommerce.core import Base, ph
from ecommerce.products.models import Product
from ecommerce.users.models import User
from ecommerce.vendors.models import Vendor

TEST_PASSWORD = "correct-password"
_password_hashes: dict[str, str] = {}


def hashed(password: str) -> str:
    """argon2 hashing is slow, so every password is hashed once per run."""
    if password not in _password_hashes:
        _password_hashes[password] = ph.hash(password)
    return _password_hashes[password]


@compiles(BigInteger, "sqlite")
def _bigint_as_integer(type_, compiler, **kw):
    # sqlite only autoincrements an INTEGER primary key; left as BIGINT
    # every id would stay null after a flush. production keeps its BIGINT.
    return "INTEGER"


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def asked(engine) -> Iterator[list[str]]:
    """the statements sent to the database while the test goes on."""
    statements: list[str] = []

    def note(connection, cursor, statement, parameters, context, executemany) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    yield statements
    event.remove(engine, "before_cursor_execute", note)


@pytest.fixture()
def session(engine) -> Iterator[Session]:
    s = sessionmaker(engine, expire_on_commit=False)()
    yield s
    s.close()


@pytest.fixture()
def make_user(session) -> Callable[..., User]:
    def _make(*, phone="09120000000", balance=0, password=TEST_PASSWORD) -> User:
        user = User(
            firstname="first",
            lastname="last",
            phone_number=phone,
            email=None,
            password_hash=hashed(password),
            balance=balance,
        )
        session.add(user)
        session.flush()
        return user

    return _make


@pytest.fixture()
def make_vendor(session) -> Callable[..., Vendor]:
    def _make(
        *,
        owner: User,
        name="vendor",
        province="tehran",
        city="tehran",
        rating=Decimal("0.0"),
        products_count=0,
        total_ratings=0,
    ) -> Vendor:
        vendor = Vendor(
            name=name,
            owner_id=owner.id,
            city=city,
            province=province,
            rating=rating,
            products_count=products_count,
            total_ratings=total_ratings,
        )
        session.add(vendor)
        session.flush()
        return vendor

    return _make


@pytest.fixture()
def make_product(session) -> Callable[..., Product]:
    def _make(
        *,
        vendor: Vendor,
        title="product",
        price=10,
        stock=10,
        rating=Decimal("0.0"),
        ratings_count=0,
    ) -> Product:
        product = Product(
            vendor_id=vendor.id,
            title=title,
            description="",
            images_folder="",
            price=price,
            stock=stock,
            rating=rating,
            ratings_count=ratings_count,
        )
        session.add(product)
        session.flush()
        return product

    return _make


@pytest.fixture()
def make_cart_item(session) -> Callable[..., CartItem]:
    def _make(*, user: User, product: Product, count=1) -> CartItem:
        item = CartItem(user_id=user.id, product_id=product.id, count=count)
        session.add(item)
        session.flush()
        return item

    return _make


# [---- the cache, in memory ----]
class Memory:
    """what the two clients below keep: the keys with when they expire, and a clock of its own.

    `clock` is the time in seconds. a test moves it to let what is kept expire. `down` is the
    error every command fails with while it is set.
    """

    def __init__(self) -> None:
        self.clock: float = 0.0
        self.down: Exception | None = None
        # how many commands were asked of it
        self.commands: int = 0
        self.kept: dict[bytes, tuple[bytes, float]] = {}

    def advance(self, seconds: float) -> None:
        self.clock += seconds

    def get(self, key: str | bytes) -> bytes | None:
        self._asked()
        return self._value(key)

    def set(self, key: str | bytes, value: bytes | str, ex: float | None = None) -> None:
        self._asked()
        self.kept[_bytes(key)] = (_bytes(value), self.clock + ex if ex is not None else math.inf)

    def mget(self, keys: Sequence[str | bytes]) -> list[bytes | None]:
        self._asked()
        return [self._value(key) for key in keys]

    def unlink(self, keys: Sequence[str | bytes]) -> int:
        self._asked()
        return sum(1 for key in keys if self.kept.pop(_bytes(key), None) is not None)

    def keys(self, pattern: str | None = None) -> list[bytes]:
        """every key that is not expired and is like `pattern`, as `SCAN MATCH` matches."""
        return [
            key
            for key, (_value, expires) in self.kept.items()
            if expires > self.clock and (pattern is None or fnmatch.fnmatchcase(key.decode(), pattern))
        ]

    def _value(self, key: str | bytes) -> bytes | None:
        kept = self.kept.get(_bytes(key))
        if kept is None:
            return None
        if kept[1] <= self.clock:
            del self.kept[_bytes(key)]
            return None
        return kept[0]

    def _asked(self) -> None:
        self.commands += 1
        if self.down is not None:
            raise self.down


class FakeRedis:
    """`core.redis`: the commands the cache sends, answered from a `Memory`."""

    def __init__(self, memory: Memory) -> None:
        self.memory = memory

    def get(self, key: str) -> bytes | None:
        return self.memory.get(key)

    def set(self, key: str, value: bytes | str, ex: float | None = None) -> None:
        self.memory.set(key, value, ex)

    def unlink(self, *keys: str) -> int:
        return self.memory.unlink(keys)

    def scan_iter(self, match: str | None = None, count: int | None = None) -> Iterator[bytes]:
        return iter(self.memory.keys(match))

    def pipeline(self, transaction: bool = True) -> FakePipeline:
        return FakePipeline(self.memory)

    def close(self) -> None:
        pass


class FakePipeline:
    """what `pipeline` gives: its commands are carried out by `execute`."""

    def __init__(self, memory: Memory) -> None:
        self._memory = memory
        self._queued: list[tuple[str, bytes | str, float | None]] = []

    def set(self, key: str, value: bytes | str, ex: float | None = None) -> None:
        self._queued.append((key, value, ex))

    def execute(self) -> list[bool]:
        for key, value, ex in self._queued:
            self._memory.set(key, value, ex)
        return [True] * len(self._queued)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        pass


class FakeAsyncRedis:
    """`core.async_redis`: the commands the cache sends from the event loop."""

    def __init__(self, memory: Memory) -> None:
        self.memory = memory

    async def get(self, key: str) -> bytes | None:
        return self.memory.get(key)

    async def set(self, key: str, value: bytes | str, ex: float | None = None) -> None:
        self.memory.set(key, value, ex)

    async def mget(self, keys: Sequence[str], *args: str) -> list[bytes | None]:
        return self.memory.mget([*keys, *args])

    async def aclose(self) -> None:
        pass


@pytest.fixture(autouse=True)
def memory(monkeypatch) -> Iterator[Memory]:
    """every test finds an empty cache, in memory: no redis is ever asked."""
    memory = Memory()
    monkeypatch.setattr(core, "redis", FakeRedis(memory))
    monkeypatch.setattr(core, "async_redis", FakeAsyncRedis(memory))
    monkeypatch.setattr(cache_service, "monotonic", lambda: memory.clock)
    monkeypatch.setattr(cache_service._Tally, "silent_until", 0.0)
    for counter in ("hits", "misses", "stored", "errors", "search_hits", "search_misses"):
        monkeypatch.setattr(cache_service._Tally, counter, 0)
    cache_service._found.clear()
    yield memory


def _bytes(text: str | bytes) -> bytes:
    return text if isinstance(text, bytes) else text.encode()
