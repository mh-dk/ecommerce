from decimal import Decimal

import pytest

from ecommerce.location.exceptions import LocationNotExists
from ecommerce.location.models import City, Province
from ecommerce.vendors import service as vendors_service
from ecommerce.vendors.execptions import VendorDoesNotExist
from ecommerce.vendors.models import VendorIn, VendorPFilter, VendorPQuery


def test_get_returns_none_for_a_missing_vendor(session):
    assert vendors_service.get(999, session) is None


def test_get_or_raise_raises_for_a_missing_vendor(session):
    with pytest.raises(VendorDoesNotExist) as exc_info:
        vendors_service.get_or_raise(999, session)

    assert exc_info.value.status_code == 404
    assert exc_info.value.details is not None
    assert exc_info.value.details.value == 999


def test_get_by_owner(session, make_user, make_vendor):
    owner = make_user(phone="09120000020")
    other = make_user(phone="09120000021")
    vendor = make_vendor(owner=owner, name="mine")

    assert vendor in vendors_service.get_by_owner(owner.id, session)
    assert vendors_service.get_by_owner(other.id, session) == []

def test_get_owned(session, make_user, make_vendor):
    owner = make_user(phone="09120000025")
    other = make_user(phone="09120000026")
    vendor = make_vendor(owner=owner)

    assert vendors_service.get_owned(vendor.id, owner.id, session) is vendor

    # to someone else the vendor is as good as non-existent
    with pytest.raises(VendorDoesNotExist):
        vendors_service.get_owned(vendor.id, other.id, session)

    with pytest.raises(VendorDoesNotExist):
        vendors_service.get_owned(999, owner.id, session)


def test_create_validates_the_location_and_saves(session, make_user):
    session.add_all(
        [Province(name="tehran"), City(name="tehran", province_name="tehran")]
    )
    owner = make_user(phone="09120000022")

    vendor = vendors_service.create(
        VendorIn(name="new vendor", province="tehran", city="tehran"),
        owner,
        session,
    )

    assert vendor.id is not None
    assert vendor.owner_id == owner.id
    assert vendors_service.get(vendor.id, session) is vendor


def test_create_rejects_an_unknown_city(session, make_user):
    owner = make_user(phone="09120000023")

    with pytest.raises(LocationNotExists):
        vendors_service.create(
            VendorIn(name="new vendor", province="tehran", city="tehran"),
            owner,
            session,
        )


def test_pagination_filters_and_sorts(session, make_user, make_vendor):
    owner = make_user(phone="09120000024")
    v_tehran = make_vendor(
        owner=owner, name="tehran shop", province="tehran", city="tehran",
        rating=Decimal("4.5"),
    )
    v_karaj = make_vendor(
        owner=owner, name="karaj shop", province="alborz", city="karaj",
        rating=Decimal("3.0"),
    )
    v_qom = make_vendor(
        owner=owner, name="qom shop", province="qom", city="qom",
        rating=Decimal("4.0"),
    )

    everything = vendors_service.pagination(VendorPQuery(p_start=0, p_size=2), session)
    assert everything.p.total == 3
    assert everything.p.total_in_page == 2
    assert everything.p.total_pages == 1  # the service divides with `//`
    all_ids = {v_tehran.id, v_karaj.id, v_qom.id}
    assert {v.id for v in everything.p.items} <= all_ids

    by_province = vendors_service.pagination(
        VendorPQuery(p_start=0, p_size=10, p_filter=VendorPFilter(province="tehran")),
        session,
    )
    assert [v.id for v in by_province.p.items] == [v_tehran.id]

    by_city = vendors_service.pagination(
        VendorPQuery(p_start=0, p_size=10, p_filter=VendorPFilter(city="karaj")),
        session,
    )
    assert [v.id for v in by_city.p.items] == [v_karaj.id]

    searched = vendors_service.pagination(
        VendorPQuery(p_start=0, p_size=10, p_q="karaj"),
        session,
    )
    assert [v.id for v in searched.p.items] == [v_karaj.id]

    rated = vendors_service.pagination(
        VendorPQuery(p_start=0, p_size=10, p_sort="rating"),
        session,
    )
    # rating sorts descending when no direction is given
    assert [v.id for v in rated.p.items] == [v_tehran.id, v_qom.id, v_karaj.id]
