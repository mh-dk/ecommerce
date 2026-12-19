import pytest

from ecommerce.location import service as location_service
from ecommerce.location.exceptions import LocationMismatch, LocationNotExists
from ecommerce.location.models import City, Province


def test_validate_accepts_a_matching_pair(session):
    session.add_all(
        [Province(name="tehran"), City(name="tehran", province_name="tehran")]
    )

    assert location_service.validate("tehran", "tehran", session) is None


def test_validate_rejects_an_unknown_city(session):
    session.add(Province(name="tehran"))

    with pytest.raises(LocationNotExists) as exc_info:
        location_service.validate("tehran", "nowhere", session)

    # the service never attaches details to this error
    assert exc_info.value.details is None
    assert exc_info.value.msg == (
        "no city with the name nowhere is acceptable in the server."
    )


def test_validate_rejects_an_unknown_province(session):
    session.add(City(name="tehran", province_name="tehran"))

    with pytest.raises(LocationNotExists) as exc_info:
        location_service.validate("nowhere", "tehran", session)

    assert exc_info.value.msg == (
        "no province with the name nowhere is acceptable in the server."
    )


def test_validate_rejects_a_city_from_another_province(session):
    session.add_all(
        [
            Province(name="tehran"),
            Province(name="alborz"),
            City(name="tehran", province_name="tehran"),
            City(name="karaj", province_name="alborz"),
        ]
    )

    with pytest.raises(LocationMismatch) as exc_info:
        location_service.validate("alborz", "tehran", session)

    assert exc_info.value.msg == "city tehran is not part of alborz"
