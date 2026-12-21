from decimal import Decimal

import pytest

from ecommerce.cache import service as cache_service
from ecommerce.products import service as products_service
from ecommerce.products.exceptions import CreateAccessDenied, ProductNotFound
from ecommerce.products.models import ProductIn, ProductPFilter, ProductPQuery
from ecommerce.rating import service as rating_service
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

# [---- the search is kept, the rows of a page are read as they are now ----]
def listed(session, **query):
    """the products a listing shows, in its order."""
    page = products_service.pagination(ProductPQuery(**{"p_start": 0, "p_size": 10, **query}), session)
    return [product for product in page.p.items]


def test_a_listing_is_searched_once(session, asked, make_user, make_vendor, make_product):
    vendor = make_vendor(owner=make_user(phone="09120000060"))
    make_product(vendor=vendor, title="wooden chair", price=10)
    make_product(vendor=vendor, title="steel chair", price=20)
    query = {"p_q": "chair"}
    assert [product.title for product in listed(session, **query)] == ["wooden chair", "steel chair"]

    asked.clear()
    assert [product.title for product in listed(session, **query)] == ["wooden chair", "steel chair"]
    assert len(asked) == 1  # the rows of the page, by their ids
    assert "LIKE" not in asked[0].upper()


def test_a_listing_shows_the_rows_as_they_are_now(session, make_user, make_vendor, make_product):
    product = make_product(vendor=make_vendor(owner=make_user(phone="09120000061")), price=10, stock=5)
    assert listed(session)[0].stock == 5

    # changed behind the services: the listing only tells which rows match, and in what order
    product.stock = 0
    product.price = 12
    session.commit()

    shown = listed(session)[0]
    assert (shown.stock, shown.price) == (0, 12)


def test_listings_are_kept_apart_by_everything_that_decides_them(session, asked, make_user, make_vendor, make_product):
    vendor = make_vendor(owner=make_user(phone="09120000062"))
    for price in (30, 10, 20):
        make_product(vendor=vendor, title="chair", price=price, stock=1)
    listed(session)
    searched = lambda: sum("count(" in statement for statement in asked)

    asked.clear()
    listed(session, p_start=4)  # another page of it
    assert searched() == 0

    asked.clear()
    listed(session, p_sort="cheapest")
    listed(session, p_q="chair")
    listed(session, p_filter=ProductPFilter(available=True))
    assert searched() == 3


def test_listings_ordered_the_same_way_are_one_search(session, asked, make_user, make_vendor, make_product):
    vendor = make_vendor(owner=make_user(phone="09120000065"))
    low, older, newer = (make_product(vendor=vendor, title="chair", price=price) for price in (10, 20, 20))
    listed(session)
    listed(session, p_sort="cheapest")
    listed(session, p_sort="rating")
    searched = lambda: sum("count(" in statement for statement in asked)

    asked.clear()
    assert [product.id for product in listed(session, p_sort="most_expensive", p_sort_dir="asc")] == [
        low.id, older.id, newer.id
    ]
    # the direction that makes no difference on the default sort
    assert [product.id for product in listed(session, p_sort_dir="desc")] == [low.id, older.id, newer.id]
    assert searched() == 0

    assert [product.id for product in listed(session, p_sort="most_expensive")] == [older.id, newer.id, low.id]
    assert searched() == 1  # from the top down is another listing


def test_a_page_past_the_kept_listing_goes_on_where_it_ended(monkeypatch, session, asked, make_user, make_vendor, make_product):
    monkeypatch.setattr(cache_service, "WINDOW", 2)
    vendor = make_vendor(owner=make_user(phone="09120000063"))
    first, second, third = (make_product(vendor=vendor, title=f"p{n}", price=n) for n in (1, 2, 3))

    def page(start: int) -> list[int]:
        listing = products_service.pagination(ProductPQuery(p_start=start, p_size=2), session)
        return [product.id for product in listing.p.items]

    assert page(0) == [first.id, second.id]
    asked.clear()
    assert page(2) == [third.id]  # past the listing: asked of the database, in the same order
    assert "OFFSET" in asked[-1].upper()
    assert page(1) == [second.id, third.id]  # a page that straddles the end of the listing


def test_the_oldest_come_first_among_equals(session, make_user, make_vendor, make_product):
    vendor = make_vendor(owner=make_user(phone="09120000064"))
    low = make_product(vendor=vendor, title="low", price=5)
    older = make_product(vendor=vendor, title="older", price=10)
    newer = make_product(vendor=vendor, title="newer", price=10)

    assert [product.id for product in listed(session)] == [low.id, older.id, newer.id]
    assert [product.id for product in listed(session, p_sort="cheapest")] == [low.id, older.id, newer.id]
    # whatever direction, the oldest come first among equals: pages line up
    assert [product.id for product in listed(session, p_sort="most_expensive")] == [older.id, newer.id, low.id]


def test_a_rating_makes_the_listings_ordered_by_it_be_searched_again(session, asked, make_user, make_vendor, make_product):
    vendor = make_vendor(owner=make_user(phone="09120000066"))
    low = make_product(vendor=vendor, title="chair", price=10, rating=Decimal("2.0"), ratings_count=1)
    high = make_product(vendor=vendor, title="chair", price=20, rating=Decimal("3.0"), ratings_count=1)
    rater = make_user(phone="09120000067")
    session.commit()
    by_rating = {"p_q": "chair", "p_sort": "rating"}
    listed(session, **by_rating)
    listed(session)
    searched = lambda: sum("count(" in statement for statement in asked)

    asked.clear()
    rating_service.submit(rater.id, low.id, Decimal(5), session)

    # low is rated 3.5 ((2 + 5) / 2), above high: the listing by rating was searched again
    assert [product.id for product in listed(session, **by_rating)] == [low.id, high.id]
    assert searched() == 1
    # nothing moved in the order of the default listing: it is kept
    assert [product.id for product in listed(session)] == [low.id, high.id]
    assert searched() == 1
