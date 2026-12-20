from decimal import Decimal

import pytest

from ecommerce.products import service as products_service
from ecommerce.products.exceptions import CreateAccessDenied, ProductNotFound
from ecommerce.products.models import ProductIn, ProductPFilter, ProductPQuery
from ecommerce.vendors.execptions import VendorDoesNotExist


@pytest.mark.xfail(
    reason="products_service.create never sets images_folder, "
    "which is NOT NULL, so the insert always fails",
)
def test_create_by_the_owner(session, make_user, make_vendor):
    owner = make_user(phone="09120000030")
    vendor = make_vendor(owner=owner)

    product = products_service.create(
        ProductIn(vendor_id=vendor.id, title="chair", description="wood", price=100, stock=5),
        owner.id,
        session,
    )

    assert product.id is not None
    assert product.vendor_id == vendor.id
    assert vendor.products_count == 1


def test_create_for_someone_elses_vendor_is_denied(session, make_user, make_vendor):
    owner = make_user(phone="09120000031")
    stranger = make_user(phone="09120000032")
    vendor = make_vendor(owner=owner)

    with pytest.raises(CreateAccessDenied) as exc_info:
        products_service.create(
            ProductIn(vendor_id=vendor.id, title="chair", price=100, stock=5),
            stranger.id,
            session,
        )

    assert exc_info.value.details is not None
    assert exc_info.value.details.reason == "vendor"
    assert exc_info.value.details.value == vendor.id


def test_create_for_a_missing_vendor(session, make_user):
    stranger = make_user(phone="09120000033")

    with pytest.raises(VendorDoesNotExist):
        products_service.create(
            ProductIn(vendor_id=999, title="chair", price=100, stock=5),
            stranger.id,
            session,
        )


def test_get_or_raise(session, make_user, make_vendor, make_product):
    vendor = make_vendor(owner=make_user(phone="09120000034"))
    product = make_product(vendor=vendor)

    assert products_service.get_or_raise(product.id, session) is product

    with pytest.raises(ProductNotFound) as exc_info:
        products_service.get_or_raise(999, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.value == 999


def test_get_by_vendor(session, make_user, make_vendor, make_product):
    owner = make_user(phone="09120000035")
    v1 = make_vendor(owner=owner)
    v2 = make_vendor(owner=owner)
    p1 = make_product(vendor=v1, title="a")
    p2 = make_product(vendor=v1, title="b")
    make_product(vendor=v2, title="c")

    products = products_service.get_by_vendor(v1.id, session)

    assert {p.id for p in products} == {p1.id, p2.id}


def test_pagination_filters(session, make_user, make_vendor, make_product):
    owner = make_user(phone="09120000036")
    v_tehran = make_vendor(owner=owner, province="tehran", city="tehran")
    v_karaj = make_vendor(owner=owner, province="alborz", city="karaj")
    cheap = make_product(vendor=v_tehran, title="cheap chair", price=50, stock=3)
    pricey = make_product(vendor=v_tehran, title="pricey chair", price=500, stock=0)
    other_city = make_product(vendor=v_karaj, title="karaj table", price=120, stock=2)

    everything = products_service.pagination(ProductPQuery(p_start=0, p_size=10), session)
    assert everything.p.total == 3

    by_price = products_service.pagination(
        ProductPQuery(
            p_start=0,
            p_size=10,
            p_filter=ProductPFilter(price_start=100, price_end=200),
        ),
        session,
    )
    assert {p.id for p in by_price.p.items} == {other_city.id}

    available = products_service.pagination(
        ProductPQuery(p_start=0, p_size=10, p_filter=ProductPFilter(available=True)),
        session,
    )
    assert {p.id for p in available.p.items} == {cheap.id, other_city.id}

    unavailable = products_service.pagination(
        ProductPQuery(p_start=0, p_size=10, p_filter=ProductPFilter(available=False)),
        session,
    )
    assert {p.id for p in unavailable.p.items} == {pricey.id}

    in_city = products_service.pagination(
        ProductPQuery(p_start=0, p_size=10, p_filter=ProductPFilter(city="karaj")),
        session,
    )
    assert {p.id for p in in_city.p.items} == {other_city.id}

    searched = products_service.pagination(
        ProductPQuery(p_start=0, p_size=10, p_q="chair"),
        session,
    )
    assert searched.p.total == 2


def test_pagination_sorting(session, make_user, make_vendor, make_product):
    owner = make_user(phone="09120000037")
    vendor = make_vendor(owner=owner)
    low = make_product(vendor=vendor, title="low", price=10, rating=Decimal("2.0"))
    high = make_product(vendor=vendor, title="high", price=99, rating=Decimal("4.0"))

    cheapest = products_service.pagination(
        ProductPQuery(p_start=0, p_size=10, p_sort="cheapest"),
        session,
    )
    assert [p.id for p in cheapest.p.items] == [low.id, high.id]
    assert cheapest.p.sort == "cheapest"

    cheapest_desc = products_service.pagination(
        ProductPQuery(p_start=0, p_size=10, p_sort="cheapest", p_sort_dir="desc"),
        session,
    )
    assert [p.id for p in cheapest_desc.p.items] == [high.id, low.id]

    by_rating = products_service.pagination(
        ProductPQuery(p_start=0, p_size=10, p_sort="rating"),
        session,
    )
    # rating sorts descending when no direction is given
    assert [p.id for p in by_rating.p.items] == [high.id, low.id]
