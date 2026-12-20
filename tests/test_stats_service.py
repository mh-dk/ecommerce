from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from ecommerce.cart.models import CartItem
from ecommerce.order import service as order_service
from ecommerce.order.models import OrderOut
from ecommerce.products.models import Product
from ecommerce.stats import service as stats_service
from ecommerce.stats.models import StatsOut, StatusOut
from ecommerce.users.models import User
from ecommerce.vendors.execptions import VendorDoesNotExist
from ecommerce.vendors.models import Vendor


def _buy(session: Session, buyer: User, *lines: tuple[Product, int]) -> OrderOut:
    """checks a cart out for the buyer, like they would themselves. lines are (product, count)."""
    for product, count in lines:
        session.add(CartItem(user_id=buyer.id, product_id=product.id, count=count))
    session.flush()
    return order_service.checkout(buyer.id, session)


@pytest.fixture()
def market(session, make_user, make_vendor, make_product) -> SimpleNamespace:
    """a small market and the orders placed in it, all through the services like in production.

    three vendors, two of them in tehran province, and two buyers:

    order  buyer    lines                vendor a     vendor b    vendor c
    1      buyer 1  a x2, a2 x1, b x5    confirmed    pending     -
    2      buyer 2  a x1, c x1           confirmed    -           confirmed
    3      buyer 1  a2 x3, c x2          cancelled    -           pending
    4      buyer 2  b x1                 -            confirmed   -
    5      buyer 1  a x1                 confirmed    -           -

    vendor d never sells anything.
    """
    owner_a = make_user(phone="09120000200")
    owner_b = make_user(phone="09120000201")
    owner_c = make_user(phone="09120000202")
    owner_d = make_user(phone="09120000203")
    buyer_1 = make_user(phone="09120000204", balance=1_000_000)
    buyer_2 = make_user(phone="09120000205", balance=1_000_000)
    vendor_a = make_vendor(owner=owner_a, name="a", province="tehran", city="tehran")
    vendor_b = make_vendor(owner=owner_b, name="b", province="alborz", city="karaj")
    vendor_c = make_vendor(owner=owner_c, name="c", province="tehran", city="shahriar")
    vendor_d = make_vendor(owner=owner_d, name="d")
    a = make_product(vendor=vendor_a, title="a", price=100, stock=100)
    a2 = make_product(vendor=vendor_a, title="a2", price=50, stock=100)
    b = make_product(vendor=vendor_b, title="b", price=10, stock=100)
    c = make_product(vendor=vendor_c, title="c", price=1000, stock=100)
    make_product(vendor=vendor_d, title="d", price=1, stock=100)

    o1 = _buy(session, buyer_1, (a, 2), (a2, 1), (b, 5))
    o2 = _buy(session, buyer_2, (a, 1), (c, 1))
    o3 = _buy(session, buyer_1, (a2, 3), (c, 2))
    o4 = _buy(session, buyer_2, (b, 1))
    o5 = _buy(session, buyer_1, (a, 1))

    def sold(order: OrderOut, owner: User, vendor) -> None:
        order_service.confirm(order.id, owner.id, session, vendor_id=vendor.id)

    sold(o1, owner_a, vendor_a)
    sold(o2, owner_a, vendor_a)
    sold(o2, owner_c, vendor_c)
    sold(o4, owner_b, vendor_b)
    sold(o5, owner_a, vendor_a)
    order_service.cancel(
        o3.id, owner_a.id, session, vendor_id=vendor_a.id, reason="out of stock"
    )

    return SimpleNamespace(
        session=session,
        owner_a=owner_a,
        owner_b=owner_b,
        owner_c=owner_c,
        owner_d=owner_d,
        vendor_a=vendor_a,
        vendor_b=vendor_b,
        vendor_c=vendor_c,
        vendor_d=vendor_d,
        a=a,
        a2=a2,
        b=b,
        c=c,
    )


def _of_vendor(market, vendor: Vendor, owner: User) -> StatsOut:
    return stats_service.get(market.session, user_id=owner.id, vendor_id=vendor.id)


# [---- vendor ----]
def test_vendor_stats_count_only_its_confirmed_slices(market):
    stats = _of_vendor(market, market.vendor_a, market.owner_a)

    assert stats.orders_count == 3  # orders 1, 2 and 5
    assert stats.customers_count == 2  # buyer 1 counts once, although they ordered twice
    assert stats.items_sold == 5  # 2 + 1 units of a in them and 1 of a2
    assert stats.total_sales == 250 + 100 + 100
    assert stats.average_order_value == 150.0
    # order 3 was sent back by the vendor, so it is no sale. it is still reported.
    assert stats.cancelled == StatusOut(orders_count=1, total=150)
    assert stats.pending == StatusOut(orders_count=0, total=0)


def test_pending_orders_are_reported_apart_from_the_sales(market):
    stats = _of_vendor(market, market.vendor_b, market.owner_b)

    # order 1 is still waiting for the vendor, order 4 was confirmed by them
    assert stats.orders_count == 1
    assert stats.total_sales == 10
    assert stats.pending == StatusOut(orders_count=1, total=50)


def test_the_slices_of_other_vendors_stay_out_of_the_stats(market):
    stats = _of_vendor(market, market.vendor_c, market.owner_c)

    # order 2 also holds a slice of vendor a, order 3 one that vendor a cancelled
    assert stats.orders_count == 1
    assert stats.total_sales == 1000
    assert stats.cancelled == StatusOut(orders_count=0, total=0)
    assert stats.pending == StatusOut(orders_count=1, total=2000)


def test_a_vendor_without_sales_is_all_zeroes(market):
    stats = _of_vendor(market, market.vendor_d, market.owner_d)

    assert stats.orders_count == 0
    assert stats.customers_count == 0
    assert stats.items_sold == 0
    assert stats.total_sales == 0
    assert stats.average_order_value == 0.0
    assert stats.pending == StatusOut(orders_count=0, total=0)
    assert stats.cancelled == StatusOut(orders_count=0, total=0)
    assert stats.top_products == []


def test_a_vendor_the_user_does_not_own_is_not_found(market):
    session = market.session

    with pytest.raises(VendorDoesNotExist):
        stats_service.get(session, user_id=market.owner_b.id, vendor_id=market.vendor_a.id)

    # without a user nobody owns the vendor
    with pytest.raises(VendorDoesNotExist):
        stats_service.get(session, vendor_id=market.vendor_a.id)

    with pytest.raises(VendorDoesNotExist):
        stats_service.get(session, user_id=market.owner_a.id, vendor_id=999)


def test_top_products_of_a_vendor_rank_by_units_sold(market):
    stats = _of_vendor(market, market.vendor_a, market.owner_a)

    # the 3 units of a2 in the cancelled order 3 do not count
    assert [(p.id, p.sold, p.sales) for p in stats.top_products] == [
        (market.a.id, 4, 400),
        (market.a2.id, 1, 50),
    ]
    # the product itself comes along
    best = stats.top_products[0]
    assert best.title == "a"
    assert best.price == 100
    assert best.vendor_id == market.vendor_a.id


def test_top_products_are_cut_at_the_limit(market):
    stats = stats_service.get(
        market.session, user_id=market.owner_a.id, vendor_id=market.vendor_a.id, limit=1
    )

    assert [p.id for p in stats.top_products] == [market.a.id]


def test_average_order_value_keeps_two_decimals(session, make_user, make_vendor, make_product):
    owner = make_user(phone="09120000210")
    buyer = make_user(phone="09120000211", balance=1000)
    vendor = make_vendor(owner=owner)
    hundred = make_product(vendor=vendor, price=100)
    fifty = make_product(vendor=vendor, price=50)

    for product in (hundred, hundred, fifty):
        order = _buy(session, buyer, (product, 1))
        order_service.confirm(order.id, owner.id, session, vendor_id=vendor.id)

    stats = stats_service.get(session, user_id=owner.id, vendor_id=vendor.id)

    assert stats.orders_count == 3
    assert stats.total_sales == 250
    assert stats.average_order_value == 83.33


# [---- platform ----]
def test_platform_stats_add_up_the_sales_of_every_vendor(market):
    stats = stats_service.get(market.session)

    assert stats.orders_count == 4  # orders 1, 2, 4 and 5. order 3 was never sold
    assert stats.customers_count == 2
    assert stats.items_sold == 3 + 1 + 1 + 1 + 1
    assert stats.total_sales == (250 + 100 + 100) + 10 + 1000
    assert stats.average_order_value == 365.0
    assert stats.pending == StatusOut(orders_count=2, total=50 + 2000)
    assert stats.cancelled == StatusOut(orders_count=1, total=150)


def test_platform_stats_without_any_sale(session):
    stats = stats_service.get(session)

    assert stats.orders_count == 0
    assert stats.total_sales == 0
    assert stats.average_order_value == 0.0
    assert stats.top_products == []
    assert stats.sales_by_province == []
    assert stats.sales_by_city == []


def test_platform_top_products_span_every_vendor(market):
    stats = stats_service.get(market.session)

    # by units first. c, a2 and b sold one unit each, so their money decides.
    assert [(p.id, p.sold, p.sales) for p in stats.top_products] == [
        (market.a.id, 4, 400),
        (market.c.id, 1, 1000),
        (market.a2.id, 1, 50),
        (market.b.id, 1, 10),
    ]

    top_two = stats_service.get(market.session, limit=2)
    assert [p.id for p in top_two.top_products] == [market.a.id, market.c.id]


def test_platform_sales_by_province_and_city(market):
    stats = stats_service.get(market.session)

    # order 2 has a slice in tehran and one in shahriar: it counts in both cities,
    # but only once in their province.
    assert [
        (s.province, s.orders_count, s.items_sold, s.total_sales)
        for s in stats.sales_by_province
    ] == [
        ("tehran", 3, 6, 250 + 100 + 1000 + 100),
        ("alborz", 1, 1, 10),
    ]
    assert [
        (s.city, s.province, s.orders_count, s.items_sold, s.total_sales)
        for s in stats.sales_by_city
    ] == [
        ("tehran", "tehran", 3, 5, 450),
        ("karaj", "alborz", 1, 1, 10),
        ("shahriar", "tehran", 1, 1, 1000),
    ]
