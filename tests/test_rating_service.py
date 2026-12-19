from decimal import Decimal

import pytest

from ecommerce.products.exceptions import ProductNotFound
from ecommerce.rating import service as rating_service
from ecommerce.rating.exceptions import InvalidRate
from ecommerce.rating.models import Rating


def test_first_rate_sets_everything(session, make_user, make_vendor, make_product):
    vendor = make_vendor(owner=make_user(phone="09120000080"))
    product = make_product(vendor=vendor)
    buyer = make_user(phone="09120000081")

    result = rating_service.submit(buyer.id, product.id, Decimal(4), session)

    assert result == 4.0
    assert float(product.rating) == 4.0
    assert product.ratings_count == 1
    assert float(vendor.rating) == 4.0
    assert vendor.total_ratings == 1
    rating = session.get(Rating, (buyer.id, product.id))
    assert float(rating.rate) == 4.0


def test_a_new_rate_is_averaged_in(session, make_user, make_vendor, make_product):
    vendor = make_vendor(
        owner=make_user(phone="09120000082"),
        rating=Decimal("3.0"),
        total_ratings=1,
    )
    product = make_product(
        vendor=vendor, rating=Decimal("3.0"), ratings_count=1
    )
    buyer = make_user(phone="09120000083")

    result = rating_service.submit(buyer.id, product.id, Decimal(5), session)

    assert result == 4.0
    assert float(product.rating) == 4.0
    assert product.ratings_count == 2
    assert float(vendor.rating) == 4.0
    assert vendor.total_ratings == 2


def test_re_rating_replaces_the_old_rate(session, make_user, make_vendor, make_product):
    vendor = make_vendor(
        owner=make_user(phone="09120000084"),
        rating=Decimal("4.0"),
        total_ratings=2,
    )
    product = make_product(
        vendor=vendor, rating=Decimal("4.0"), ratings_count=2
    )
    buyer = make_user(phone="09120000085")
    existing = Rating(user_id=buyer.id, product_id=product.id, rate=Decimal(4))
    session.add(existing)
    session.flush()

    result = rating_service.submit(buyer.id, product.id, Decimal(2), session)

    # (4 * 2 - 4 + 2) / 2
    assert result == 3.0
    assert float(product.rating) == 3.0
    assert product.ratings_count == 2
    assert float(vendor.rating) == 3.0
    assert vendor.total_ratings == 2
    assert float(existing.rate) == 2.0


@pytest.mark.parametrize("rate", [Decimal("5.1"), Decimal("-0.1")])
def test_rates_out_of_the_range_are_rejected(session, rate):
    with pytest.raises(InvalidRate) as exc_info:
        rating_service.submit(1, 1, rate, session)

    assert exc_info.value.msg == "rate must be between 0 and 5"


def test_rating_a_missing_product(session, make_user):
    buyer = make_user(phone="09120000086")

    with pytest.raises(ProductNotFound):
        rating_service.submit(buyer.id, 999, Decimal(3), session)
