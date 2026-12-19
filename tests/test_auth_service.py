from datetime import UTC, datetime, timedelta

import jwt
import pytest
from argon2.exceptions import VerifyMismatchError
from conftest import TEST_PASSWORD
from sqlalchemy.orm import sessionmaker

from ecommerce import config
from ecommerce.auth import service as auth_service
from ecommerce.auth.exceptions import BadToken, WrongCredentials
from ecommerce.auth.models import LoginForm
from ecommerce.users import service as users_service
from ecommerce.users.models import UserIn


def test_token_roundtrip():
    token = auth_service.generate_token(7)

    data = auth_service.data_from_token(token)

    assert data["sub"] == "7"
    assert "exp" in data
    assert "iat" in data


def test_an_expired_token_is_rejected():
    now = datetime.now(UTC)
    expired = jwt.encode(
        {
            "sub": "1",
            "iat": now - timedelta(days=2),
            "exp": now - timedelta(days=1),
        },
        config.JWT_SECRET,
        algorithm="HS256",
    )

    with pytest.raises(BadToken):
        auth_service.data_from_token(expired)


def test_a_token_without_the_required_claims_is_rejected():
    token = jwt.encode({"sub": "1"}, config.JWT_SECRET, algorithm="HS256")

    with pytest.raises(BadToken):
        auth_service.data_from_token(token)


def test_a_token_signed_with_another_secret_is_rejected():
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": "1", "iat": now, "exp": now + timedelta(days=1)},
        "another-secret-0123456789abcdef0123456789",
        algorithm="HS256",
    )

    with pytest.raises(BadToken):
        auth_service.data_from_token(token)


def test_a_garbage_token_is_rejected():
    with pytest.raises(BadToken):
        auth_service.data_from_token("not-a-token")


def test_token_from_header_accepts_a_bearer_header():
    assert auth_service.token_from_header("Bearer abc.def") == "abc.def"


@pytest.mark.parametrize("header", ["Basic abc", "Bearer", "Bearer a b", ""])
def test_token_from_header_rejects_malformed_headers(header):
    with pytest.raises(BadToken):
        auth_service.token_from_header(header)


def test_signup_creates_the_user_and_returns_a_token(session):
    user_in = UserIn(
        firstname="a",
        lastname="b",
        phone_number="09120000010",
        password="secret",
    )

    token = auth_service.signup(user_in, session)

    assert token.type == "bearer"
    data = auth_service.data_from_token(token.token)
    user = users_service.get(int(data["sub"]), session)
    assert user is not None
    assert user.phone_number == "09120000010"


def test_login_with_the_right_password(session, engine, make_user, monkeypatch):
    user = make_user(phone="09120000011")
    monkeypatch.setattr(
        "ecommerce.auth.service.SessionMaker",
        sessionmaker(engine, expire_on_commit=False),
    )

    token = auth_service.login(LoginForm(phone="09120000011", password=TEST_PASSWORD))

    data = auth_service.data_from_token(token.token)
    assert data["sub"] == str(user.id)


def test_login_with_an_unknown_phone_fails(engine, monkeypatch):
    monkeypatch.setattr(
        "ecommerce.auth.service.SessionMaker",
        sessionmaker(engine, expire_on_commit=False),
    )

    with pytest.raises(WrongCredentials):
        auth_service.login(LoginForm(phone="missing", password="whatever"))


def test_login_with_a_wrong_password_rejects(engine, make_user, monkeypatch):
    # known quirk of the current login: a mismatching password surfaces as
    # the raw argon2 error, not as WrongCredentials.
    make_user(phone="09120000012")
    monkeypatch.setattr(
        "ecommerce.auth.service.SessionMaker",
        sessionmaker(engine, expire_on_commit=False),
    )

    with pytest.raises(VerifyMismatchError):
        auth_service.login(LoginForm(phone="09120000012", password="wrong"))
