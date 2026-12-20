import pytest

from ecommerce.users import service as users_service
from ecommerce.users.exceptions import DuplicatePhoneNumber, UserNotFound
from ecommerce.users.models import UserIn


def test_create_hashes_the_password(session):
    user_in = UserIn(
        firstname="a",
        lastname="b",
        phone_number="09120000001",
        password="plain-secret",
    )

    user = users_service.create(user_in, session)

    assert user.id is not None
    assert user.phone_number == "09120000001"
    assert user.password_hash != "plain-secret"
    assert user.verify_password("plain-secret")
    assert not user.verify_password("wrong")


def test_create_rejects_a_duplicate_phone(session, make_user):
    make_user(phone="09120000002")
    user_in = UserIn(
        firstname="a",
        lastname="b",
        phone_number="09120000002",
        password="x",
    )

    with pytest.raises(DuplicatePhoneNumber) as exc_info:
        users_service.create(user_in, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.value == "09120000002"


def test_get_or_raise_returns_the_user(session, make_user):
    user = make_user(phone="09120000003")

    assert users_service.get_or_raise(user.id, session) is user


def test_get_or_raise_raises_for_a_missing_user(session):
    with pytest.raises(UserNotFound) as exc_info:
        users_service.get_or_raise(999, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.indicator == "id"
    assert exc_info.value.details.value == 999


def test_get_by_phone_finds_the_user(session, make_user):
    user = make_user(phone="09120000004")

    assert users_service.get_by_phone("09120000004", session) is user
    assert users_service.get_by_phone("missing", session) is None


def test_get_by_phone_or_raise(session, make_user):
    user = make_user(phone="09120000005")

    assert users_service.get_by_phone_or_raise("09120000005", session) is user

    with pytest.raises(UserNotFound) as exc_info:
        users_service.get_by_phone_or_raise("missing", session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.indicator == "phone"
