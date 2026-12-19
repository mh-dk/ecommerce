"""Shared fixtures for the unit tests.

every test runs against a throwaway in-memory sqlite database: no real
database and no network is ever touched. each test gets a fresh schema and
a fresh session, and the service functions receive that session like they
would receive the real one.
"""

import os

# the app reads its settings from the environment at import time, before any
# fixture runs, so fallback values have to be in place before the first
# ecommerce import. a local .env still wins (it is loaded with override=True)
# and only affects the global engine, which the tests never connect through.
os.environ.setdefault("JWT_SECRET", "unit-tests-secret-0123456789abcdef0123456789")
os.environ.setdefault("SQLALCHEMY_URL", "sqlite+pysqlite://")

from collections.abc import Callable, Iterator
from decimal import Decimal

import pytest
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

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
