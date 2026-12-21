"""tests for `ecommerce.fake`.

`fake` writes to the database behind `core.Session` and to the `.env` file the configuration
loads. both are swapped for throwaway ones here, and the driver of the application's engine is
made to refuse connections, so no test in this file can get at the real ones.

a sample is made up in memory before any of it is written, so most of what it has to hold is
checked on its rows right there.
"""

import random
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast

import pytest
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ecommerce import config, core, env, fake
from ecommerce.cart.models import CartItem
from ecommerce.core import ph
from ecommerce.fake import Row
from ecommerce.location.models import City, Province
from ecommerce.order import service as order_service
from ecommerce.order.models import Order, OrderItem
from ecommerce.products.models import Product
from ecommerce.rating.models import Rating
from ecommerce.users import service as users_service
from ecommerce.users.models import User
from ecommerce.vendors.models import Vendor

# the variables the locust file reads ids from, in the order `fake.seed` saves them
ID_VARIABLES = ("LOCUST_USER_IDS", "LOCUST_VENDOR_IDS", "LOCUST_PRODUCT_IDS")
EVERY_KIND = (User, Vendor, Product, Rating, Order)
PLACES = [("tehran", "tehran"), ("qom", "qom")]
HASH = "a-hash"


def a_sample(count: int = 60, **options) -> fake.Samples:
    return fake.samples(count, HASH, set(), PLACES, **options)


def a_waiting_sample(monkeypatch, count: int = 60, **options) -> fake.Samples:
    """a sample in which no vendor has decided on anything yet."""
    with monkeypatch.context() as patched:
        patched.setattr(fake, "RETURNED", 0.0)
        patched.setattr(fake, "WAITING", timedelta(days=10_000))
        patched.setattr(fake, "WAITING_CHANCE", 1.0)
        return a_sample(count, **options)


def the_world(count: int = 40) -> tuple[list[Row], list[Row], list[Row]]:
    """the users, vendors and products a number of orders are placed in."""
    users = fake.users(count, HASH, set())
    vendors = fake.vendors(count, PLACES)
    return users, vendors, fake.products(count, vendors)


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(engine)


@pytest.fixture(autouse=True)
def throwaway_ones(session_factory, tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise RuntimeError("a test tried to connect to postgres")

    if core.engine.dialect.driver == "psycopg2":
        monkeypatch.setattr(core.engine.dialect.dbapi, "connect", refuse)
    monkeypatch.setattr(fake, "SessionMaker", session_factory)
    monkeypatch.setattr(env, "path", lambda file=None: file or tmp_path / ".env")
    # whatever the real `.env` holds for the accounts of the locust file
    monkeypatch.setattr(config, "LOCUST_LOGIN_PHONE", "")
    monkeypatch.setattr(config, "LOCUST_LOGIN_PASSWORD", "")
    monkeypatch.setattr(config, "LOCUST_VENDOR_PHONE", "")
    monkeypatch.setattr(config, "LOCUST_VENDOR_PASSWORD", "")


def locust_account(monkeypatch):
    monkeypatch.setattr(config, "LOCUST_LOGIN_PHONE", "09120000000")
    monkeypatch.setattr(config, "LOCUST_LOGIN_PASSWORD", "locust-secret")


def vendor_account(monkeypatch):
    monkeypatch.setattr(config, "LOCUST_VENDOR_PHONE", "09120000001")
    monkeypatch.setattr(config, "LOCUST_VENDOR_PASSWORD", "vendor-secret")


def answers(monkeypatch, *replies: str) -> list[str]:
    """feeds `replies` to the questions the script asks, one per question; the questions asked."""
    asked = []
    pending = iter(replies)

    def answer(prompt):
        asked.append(prompt)
        return next(pending)

    monkeypatch.setattr("builtins.input", answer)
    return asked


def unasked(prompt):
    raise AssertionError(f"the script asked {prompt!r}")


# the phone number of the user `user_that_was_there` puts in
OLD_PHONE = "09120000000"


@pytest.fixture()
def user_that_was_there(session_factory) -> None:
    """a user that is in the database before the script runs."""
    with session_factory() as session, session.begin():
        session.add(
            User(
                firstname="old",
                lastname="user",
                phone_number=OLD_PHONE,
                password_hash="not-a-hash",
            )
        )


# [---- ids saved for the locust file ----]
@pytest.mark.parametrize(
    ("samples", "expected"),
    [(1, 1), (23, 23), (100, 33.4), (1_000, 50.0), (10_000, 66.7), (100_000, 83.3)],
)
def test_save_chance_keeps_about_fifty_ids(samples, expected):
    chance = fake.save_chance(samples)

    assert 0 < chance <= 1
    assert min(samples, samples * chance) == pytest.approx(expected, abs=0.1)


def test_save_chance_is_better_the_fewer_samples():
    chances = [fake.save_chance(samples) for samples in (100_000, 10_000, 1_000, 100, 10)]

    assert chances == sorted(chances)


def test_keep_takes_each_id_on_its_own(monkeypatch):
    ids = list(range(100))
    monkeypatch.setattr(fake, "save_chance", lambda samples: 1.0)
    assert fake.keep(ids, samples=10) == ids
    monkeypatch.setattr(fake, "save_chance", lambda samples: 0.0)
    assert fake.keep(ids, samples=10) == []


def test_save_ids_writes_what_the_locust_file_reads(tmp_path):
    file = tmp_path / ".env"
    file.write_text("LOCUST_USER_IDS='1,2'\n", encoding="utf-8")

    path = fake.save_ids({"LOCUST_USER_IDS": [7, 9], "LOCUST_PRODUCT_IDS": []}, file)

    assert path == file
    assert env.read(file) == {"LOCUST_USER_IDS": "7,9", "LOCUST_PRODUCT_IDS": ""}


# [---- users, vendors and products ----]
def test_phone_numbers_are_different_and_leave_the_taken_ones_out():
    taken = {"09120000000", "09120000001"}

    numbers = fake.phone_numbers(500, taken)

    assert len(numbers) == 500
    assert not numbers & taken
    assert all(
        len(number) == 11 and number.startswith(fake.PHONE_PREFIXES)
        for number in numbers
    )


def test_phone_numbers_draw_again_over_a_taken_one(monkeypatch):
    # the first draw is the taken number itself, the rest are new ones
    draws = iter(range(100))
    monkeypatch.setattr(fake, "PHONE_PREFIXES", ("0912",))
    monkeypatch.setattr(random, "randrange", lambda stop: next(draws))

    numbers = fake.phone_numbers(50, {"09120000000"})

    assert numbers == {f"0912{draw:07d}" for draw in range(1, 51)}


def test_users_share_a_password_and_own_their_phone_numbers():
    users = fake.users(30, ph.hash("shared-secret"), {"09120000000"})

    assert len({user["phone_number"] for user in users}) == 30
    assert "09120000000" not in {user["phone_number"] for user in users}
    assert len({user["password_hash"] for user in users}) == 1
    assert ph.verify(users[0]["password_hash"], "shared-secret")
    with pytest.raises(VerifyMismatchError):
        ph.verify(users[0]["password_hash"], "wrong")


def test_users_came_to_be_a_year_or_two_ago():
    now = datetime.now(UTC)

    signed_up = [user["singed_up_at"] for user in fake.users(200, HASH, set())]

    assert all(
        now - timedelta(days=731) <= at <= now - timedelta(days=364)
        for at in signed_up
    )


def test_vendors_are_owned_by_the_users_of_the_sample_and_set_at_a_registered_place():
    vendors = fake.vendors(40, PLACES)

    assert all(0 <= vendor["owner_id"] < 40 for vendor in vendors)
    assert {(vendor["province"], vendor["city"]) for vendor in vendors} <= set(PLACES)


def test_vendors_of_the_shops_belong_to_the_one_after_the_users():
    vendors = fake.vendors(40, PLACES, shops=3)

    assert [vendor["owner_id"] for vendor in vendors[:3]] == [40, 40, 40]
    assert all(vendor["owner_id"] < 40 for vendor in vendors[3:])
    assert all(vendor["owner_id"] < 40 for vendor in fake.vendors(40, PLACES))


def test_products_are_over_the_vendors_and_counted_on_them():
    vendors = fake.vendors(6, PLACES)

    products = fake.products(50, vendors)

    assert all(0 <= product["vendor_id"] < 6 for product in products)
    assert all(product["title"] and product["images_folder"] == "" for product in products)
    counted = Counter(product["vendor_id"] for product in products)
    assert [vendor["products_count"] for vendor in vendors] == [
        counted[v] for v in range(6)
    ]


def test_products_of_the_shops_are_a_share_of_the_catalog():
    vendors = fake.vendors(200, PLACES, shops=3)

    products = fake.products(2_000, vendors, shops=3)

    in_the_shops = [product["vendor_id"] < 3 for product in products].count(True)
    assert 0.05 * 2_000 < in_the_shops < 0.15 * 2_000
    assert all(vendor["products_count"] > 0 for vendor in vendors[:3])


def test_nothing_is_rated_before_anyone_does():
    products = fake.products(10, fake.vendors(10, PLACES))

    assert all(
        (product["rating"], product["ratings_count"]) == (Decimal("0.0"), 0)
        for product in products
    )


# [---- ratings ----]
def test_a_user_rates_a_product_once():
    users = fake.users(30, HASH, set())
    vendors = fake.vendors(30, PLACES)
    products = fake.products(30, vendors)

    ratings = fake.ratings(200, users, vendors, products)

    pairs = [(rating["user_id"], rating["product_id"]) for rating in ratings]
    assert len(ratings) == 200
    assert len(set(pairs)) == 200
    assert all(rating["rate"] in fake.RATES for rating in ratings)


def test_ratings_are_averaged_on_the_product_and_on_its_vendor():
    users = fake.users(30, HASH, set())
    vendors = fake.vendors(10, PLACES)
    vendors[0]["rating"] = Decimal("9.9")  # what was there before is replaced, not added to
    products = fake.products(60, vendors)

    ratings = fake.ratings(150, users, vendors, products)

    given = Counter(rating["product_id"] for rating in ratings)
    scored: Counter[int] = Counter()
    for rating in ratings:
        scored[rating["product_id"]] += rating["rate"]
    for index, product in enumerate(products):
        assert product["ratings_count"] == given[index]
        expected = (
            (Decimal(scored[index]) / given[index]).quantize(Decimal("0.1"))
            if given[index]
            else Decimal("0.0")
        )
        assert product["rating"] == expected
    for index, vendor in enumerate(vendors):
        sold = [p for p in range(60) if products[p]["vendor_id"] == index]
        times = sum(given[p] for p in sold)
        assert vendor["total_ratings"] == times
        expected = (
            (Decimal(sum(scored[p] for p in sold)) / times).quantize(Decimal("0.01"))
            if times
            else Decimal("0.00")
        )
        assert vendor["rating"] == expected


# [---- orders ----]
def test_orders_are_cut_into_slices_one_per_vendor():
    users, vendors, products = the_world()

    orders, items = fake.orders(300, users, vendors, products)

    assert len(orders) == len(items) == 300
    for order, its_items in zip(orders, items, strict=True):
        shops = {item["vendor_id"] for item in its_items}
        for shop in shops:
            slice_ = [item for item in its_items if item["vendor_id"] == shop]
            # a slice moves as a whole
            assert len({item["status"] for item in slice_}) == 1
            assert all(
                products[item["product_id"]]["vendor_id"] == shop for item in slice_
            )
            # and nobody sells to themselves
            assert vendors[shop]["owner_id"] != order["user_id"]
        assert order["total"] == sum(item["line_total"] for item in its_items)
        assert all(
            item["line_total"]
            == item["quantity"] * products[item["product_id"]]["price"]
            for item in its_items
        )


def test_nobody_buys_from_their_own_vendor():
    # one user, one vendor: the only one there is belongs to the buyer
    users, vendors, products = the_world(1)

    assert fake.orders(5, users, vendors, products) == ([], [])


def held_by_the_orders(items: list[list[Row]]) -> Counter[int]:
    """how many of every product the orders hold: a cancelled slice gave its stock back."""
    held: Counter[int] = Counter()
    for its_items in items:
        for item in its_items:
            if item["status"] != "cancelled":
                held[item["product_id"]] += item["quantity"]
    return held


def test_an_order_takes_no_more_off_the_stock_than_is_there():
    users, vendors, products = the_world()
    before = [product["stock"] for product in products]

    _, items = fake.orders(300, users, vendors, products)

    held = held_by_the_orders(items)
    assert all(product["stock"] >= 0 for product in products)
    assert [product["stock"] for product in products] == [
        before[p] - held[p] for p in range(len(products))
    ]


def test_money_ends_up_where_the_app_puts_it():
    users, vendors, products = the_world()

    orders, items = fake.orders(300, users, vendors, products)

    refunded: Counter[int] = Counter()
    paid: Counter[int] = Counter()
    for order, its_items in zip(orders, items, strict=True):
        for item in its_items:
            if item["status"] == "cancelled":
                refunded[order["user_id"]] += item["line_total"]
            elif item["status"] == "confirmed":
                paid[vendors[item["vendor_id"]]["owner_id"]] += item["line_total"]
    assert [user["balance"] for user in users] == [
        refunded[u] + paid[u] for u in range(len(users))
    ]


def test_orders_were_placed_between_four_days_and_a_year_ago():
    now = datetime.now(UTC)
    users, vendors, products = the_world()

    orders, _ = fake.orders(200, users, vendors, products)

    assert all(
        now - timedelta(days=366) <= order["created_at"] <= now - timedelta(days=3)
        for order in orders
    )


def test_orders_are_in_the_state_their_slices_left_them_in():
    users, vendors, products = the_world(60)

    orders, items = fake.orders(400, users, vendors, products)

    assert {order["status"] for order in orders} == {
        "pending", "confirmed", "partially_cancelled", "cancelled",
    }
    for order, its_items in zip(orders, items, strict=True):
        for item in its_items:
            # every move was made a little after the checkout
            assert all(
                at is None or at >= order["created_at"] + timedelta(minutes=5)
                for at in (item["confirmed_at"], item["cancelled_at"])
            )
            if item["status"] == "confirmed":
                assert item["confirmed_at"] is not None
                assert item["cancelled_at"] is None
            elif item["status"] == "cancelled":
                assert item["cancelled_at"] is not None
                assert item["cancel_reason"]
                assert item["status_before_cancel"] == "pending"
            else:
                # only a young order can be waiting on a vendor
                assert order["created_at"] > datetime.now(UTC) - fake.WAITING
                assert item["confirmed_at"] is item["cancelled_at"] is None
        if order["status"] == "confirmed":
            assert order["confirmed_at"] is not None
        elif order["status"] == "cancelled":
            assert order["cancelled_at"] is not None
            assert order["cancel_reason"]
        else:
            assert order["cancelled_at"] is None
            assert order["cancel_reason"] or order["status"] == "pending"
        if order["status_before_cancel"] == "confirmed":
            assert order["confirmed_at"] is not None


def test_a_slice_of_an_old_order_is_always_decided_on(monkeypatch):
    monkeypatch.setattr(fake, "WAITING", timedelta(0))
    users, vendors, products = the_world()

    orders, items = fake.orders(200, users, vendors, products)

    assert all(order["status"] != "pending" for order in orders)
    assert all(item["status"] != "pending" for its_items in items for item in its_items)


def test_money_and_stock_are_left_alone_while_every_slice_is_waiting(monkeypatch):
    users, vendors, products = the_world()
    before = [product["stock"] for product in products]
    monkeypatch.setattr(fake, "RETURNED", 0.0)
    monkeypatch.setattr(fake, "WAITING", timedelta(days=10_000))
    monkeypatch.setattr(fake, "WAITING_CHANCE", 1.0)

    orders, items = fake.orders(200, users, vendors, products)

    assert all(order["status"] == "pending" for order in orders)
    assert all(user["balance"] == 0 for user in users)
    held = held_by_the_orders(items)
    assert [product["stock"] for product in products] == [
        before[p] - held[p] for p in range(len(products))
    ]


def test_backing_out_cancels_the_whole_order_at_once(monkeypatch):
    users, vendors, products = the_world()
    before = [product["stock"] for product in products]
    monkeypatch.setattr(fake, "RETURNED", 1.0)

    orders, items = fake.orders(200, users, vendors, products)

    for order, its_items in zip(orders, items, strict=True):
        assert order["status"] == "cancelled"
        assert order["status_before_cancel"] == "pending"
        assert order["cancel_reason"] in fake.BUYER_REASONS
        assert {item["cancelled_at"] for item in its_items} == {order["cancelled_at"]}
    assert [product["stock"] for product in products] == before
    refunded: Counter[int] = Counter()
    for order in orders:
        refunded[order["user_id"]] += order["total"]
    assert [user["balance"] for user in users] == [
        refunded[u] for u in range(len(users))
    ]


def test_a_vendor_turning_its_slice_down_refunds_the_buyer(monkeypatch):
    users, vendors, products = the_world()
    before = [product["stock"] for product in products]
    monkeypatch.setattr(fake, "RETURNED", 0.0)
    monkeypatch.setattr(fake, "WAITING", timedelta(0))
    monkeypatch.setattr(fake, "TURNED_DOWN", 1.0)

    _orders, items = fake.orders(200, users, vendors, products)

    assert all(item["cancel_reason"] in fake.VENDOR_REASONS for its_items in items for item in its_items)
    assert [product["stock"] for product in products] == before
    assert all(user["balance"] >= 0 for user in users)


def test_an_order_is_brought_in_line_the_way_the_app_brings_it():
    """`fake._moved` and the app's own rule are told the same stories, and have to end up the same."""

    def a_story() -> list[tuple[int, str, int, str | None]]:
        """a slice, the status it moves to, how many minutes after the move before it, and why."""
        return [
            (
                random.randrange(4),
                random.choice(("pending", "confirmed", "cancelled")),
                random.randrange(60),
                random.choice(fake.VENDOR_REASONS),
            )
            for _ in range(random.randrange(1, 7))
        ]

    def told(
        story: list[tuple[int, str, int, str | None]],
        moves: Callable[[SimpleNamespace, datetime, str | None], None],
    ) -> dict[str, Any]:
        order = SimpleNamespace(
            status="pending",
            status_before_cancel=None,
            cancel_reason=None,
            confirmed_at=None,
            cancelled_at=None,
            items=[SimpleNamespace(status="pending") for _ in range(4)],
        )
        at = datetime(2026, 1, 1, tzinfo=UTC)
        for item, status, minutes, why in story:
            order.items[item].status = status
            at += timedelta(minutes=minutes)
            moves(order, at, why)
        return vars(order)

    def as_the_app_does(order: SimpleNamespace, at: datetime, why: str | None) -> None:
        order_service._sync_order_status(cast("Order", order), at, why)

    def as_fake_does(order: SimpleNamespace, at: datetime, why: str | None) -> None:
        fake._moved(vars(order), [item.status for item in order.items], at, why)

    for _ in range(300):
        story = a_story()

        assert told(story, as_fake_does) == told(story, as_the_app_does)


# [---- one sample ----]
def test_a_sample_holds_count_of_everything():
    made = a_sample(500)

    assert [len(made.users), len(made.vendors), len(made.products), len(made.ratings)] == [500] * 4
    assert len(made.orders) == len(made.items) == 500


# [---- the database ----]
def test_clear_deletes_the_fake_data_and_nothing_else(
    session, make_user, make_vendor, make_product, make_cart_item
):
    session.add_all([Province(name="qom"), City(name="qom", province_name="qom")])
    user = make_user()
    vendor = make_vendor(owner=user, province="qom", city="qom")
    product = make_product(vendor=vendor)
    make_cart_item(user=user, product=product)
    session.add(Rating(user_id=user.id, product_id=product.id, rate=Decimal(4)))
    order = Order(user_id=user.id, status="pending", total=10)
    session.add(order)
    session.flush()
    session.add(
        OrderItem(
            order_id=order.id,
            product_id=product.id,
            vendor_id=vendor.id,
            product_title="product",
            quantity=1,
            unit_price=10,
            line_total=10,
        )
    )
    session.flush()

    fake.clear(session)

    for model in EVERY_KIND:
        assert session.query(model).count() == 0
    assert session.query(CartItem).count() == 0
    assert session.query(OrderItem).count() == 0
    assert session.query(Province).count() == 1
    assert session.query(City).count() == 1


def test_locations_registers_the_builtin_ones_when_there_are_none(session):
    pairs = fake.locations(session)

    assert set(pairs) == {
        (province, city)
        for province, cities in fake.LOCATIONS.items()
        for city in cities
    }
    assert session.query(Province).count() == len(fake.LOCATIONS)
    assert len(fake.locations(session)) == len(pairs)


def test_locations_keeps_what_is_registered(session):
    session.add_all([Province(name="tehran"), City(name="tehran", province_name="tehran")])

    assert fake.locations(session) == [("tehran", "tehran")]
    assert session.query(Province).count() == 1


def test_account_is_signed_up_when_it_is_missing(session):
    id = fake.account("09120000000", "locust-secret", session)

    user = session.get(User, id)
    assert user.phone_number == "09120000000"
    assert user.verify_password("locust-secret")


def test_account_is_left_alone_when_it_is_there_already(session, make_user):
    old = make_user(phone="09120000000", password="another-secret")

    assert fake.account("09120000000", "locust-secret", session) == old.id

    assert session.query(User).count() == 1
    assert session.get(User, old.id).verify_password("another-secret")


@pytest.mark.parametrize(("phone", "password"), [("", ""), ("09120000000", ""), ("", "secret")])
def test_account_is_left_out_unless_phone_and_password_are_given(session, phone, password):
    assert fake.account(phone, password, session) is None
    assert session.query(User).count() == 0


def test_write_puts_the_rows_in_and_points_them_at_each_other(session, make_user):
    merchant = make_user(phone="09120000009")
    made = fake.samples(40, HASH, {"09120000009"}, PLACES, merchant={"id": merchant.id, "balance": 0})

    ids = fake.write(made, session)

    assert [len(ids.users), len(ids.vendors), len(ids.products)] == [40, 40, 40]
    # the ids come in the order the rows were written in
    assert [session.get(User, id).phone_number for id in ids.users] == [
        user["phone_number"] for user in made.new_users
    ]
    assert session.query(Rating).count() == 40
    assert session.query(Order).count() == 40
    # the one that was there already is left alone, but for what they earned
    assert session.get(User, merchant.id).balance == made.users[-1]["balance"]
    assert {vendor.owner_id for vendor in session.query(Vendor)} <= set(ids.users) | {merchant.id}
    assert [
        vendor.id for vendor in session.query(Vendor).filter_by(owner_id=merchant.id)
    ] == ids.vendors[:3]
    assert {product.vendor_id for product in session.query(Product)} <= set(ids.vendors)
    assert {rating.user_id for rating in session.query(Rating)} <= set(ids.users) | {merchant.id}
    assert {rating.product_id for rating in session.query(Rating)} <= set(ids.products)
    # the one that was there already shops like everybody else
    assert {order.user_id for order in session.query(Order)} <= set(ids.users) | {merchant.id}
    # and nobody, them included, buys from their own shop
    bought_from_own_shop = (
        session.query(OrderItem)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Vendor, Vendor.id == OrderItem.vendor_id)
        .filter(Order.user_id == Vendor.owner_id)
        .count()
    )
    assert bought_from_own_shop == 0
    assert {item.order_id for item in session.query(OrderItem)} == {
        order.id for order in session.query(Order)
    }
    assert {item.product_id for item in session.query(OrderItem)} <= set(ids.products)
    assert {item.vendor_id for item in session.query(OrderItem)} <= set(ids.vendors)
    # and every item is sold by the vendor its product belongs to
    sold_by_someone_else = (
        session.query(OrderItem)
        .join(Product, Product.id == OrderItem.product_id)
        .filter(Product.vendor_id != OrderItem.vendor_id)
        .count()
    )
    assert sold_by_someone_else == 0


def test_write_puts_in_a_sample_that_holds_no_order(session):
    made = a_sample(1)

    assert made.orders == []

    fake.write(made, session)

    assert [session.query(model).count() for model in (User, Vendor, Product, Rating)] == [1] * 4
    assert session.query(Order).count() == 0


def test_seed_replaces_everything_and_picks_ids(session, make_user, make_vendor, make_product):
    make_product(vendor=make_vendor(owner=make_user()))

    saved = fake.seed(120, session)

    assert [session.query(model).count() for model in EVERY_KIND] == [120] * 5
    assert tuple(saved) == ID_VARIABLES
    for name, model in zip(ID_VARIABLES, (User, Vendor, Product), strict=True):
        assert 0 < len(saved[name]) <= 120
        assert set(saved[name]) <= {row.id for row in session.query(model)}


def test_seed_adds_next_to_what_is_there_when_the_database_is_kept(
    session, make_user, make_vendor, make_product
):
    old_user = make_user(phone="09120000001")
    old_vendor = make_vendor(owner=old_user, name="old vendor")
    old_product = make_product(vendor=old_vendor, title="old product")

    saved = fake.seed(5, session, wipe=False)

    assert session.get(User, old_user.id) is old_user
    assert session.get(Vendor, old_vendor.id) is old_vendor
    assert session.get(Product, old_product.id) is old_product
    assert [session.query(model).count() for model in EVERY_KIND] == [6, 6, 6, 5, 5]
    # few enough samples: every new id is saved, and only those
    for name, old in zip(ID_VARIABLES, (old_user.id, old_vendor.id, old_product.id), strict=True):
        assert len(saved[name]) == 5
        assert old not in saved[name]


def test_seed_signs_the_accounts_of_the_locust_file_up(session, monkeypatch):
    locust_account(monkeypatch)
    vendor_account(monkeypatch)

    fake.seed(20, session)

    buyer = users_service.get_by_phone("09120000000", session)
    vendor = users_service.get_by_phone("09120000001", session)
    assert buyer is not None and vendor is not None
    assert buyer.verify_password("locust-secret")
    assert vendor.verify_password("vendor-secret")
    assert session.query(User).count() == 22
    # the vendor owner runs the first three vendors, and none of the users took their numbers
    shops = session.query(Vendor).filter_by(owner_id=vendor.id).order_by(Vendor.id).all()
    assert [shop.id for shop in shops] == [1, 2, 3]
    assert session.query(User).filter(User.phone_number.in_(["09120000000", "09120000001"])).count() == 2


def test_seed_leaves_an_account_of_the_locust_file_alone_when_it_is_there_already(
    session, monkeypatch, make_user
):
    locust_account(monkeypatch)
    make_user(phone="09120000000", password="another-secret")

    fake.seed(5, session, wipe=False)

    assert session.query(User).count() == 6
    assert session.query(User).filter_by(phone_number="09120000000").one().verify_password("another-secret")


def test_seed_writes_the_samples_in_batches(session, monkeypatch, capsys):
    vendor_account(monkeypatch)
    monkeypatch.setattr(fake, "BATCH", 7)

    saved = fake.seed(20, session)

    assert [session.query(model).count() for model in EVERY_KIND] == [21, 20, 20, 20, 20]
    assert capsys.readouterr().out.count("samples are in the database") == 3
    # the shops are only made in the first batch
    vendor = users_service.get_by_phone("09120000001", session)
    assert vendor is not None
    assert session.query(Vendor).filter_by(owner_id=vendor.id).count() == fake.SHOPS
    # few enough samples: every id is saved, from every batch
    assert [len(saved[name]) for name in ID_VARIABLES] == [20, 20, 20]


def test_the_vendor_account_sells_a_share_of_the_first_batch(session, monkeypatch):
    vendor_account(monkeypatch)
    monkeypatch.setattr(fake, "BATCH", 1_000)

    fake.seed(1_200, session)

    vendor = users_service.get_by_phone("09120000001", session)
    assert vendor is not None
    shops = session.query(Vendor).filter_by(owner_id=vendor.id).all()
    assert len(shops) == fake.SHOPS
    assert all(shop.products_count > 0 for shop in shops)
    sold = sum(shop.products_count for shop in shops)
    assert 0.05 * 1_000 < sold < 0.15 * 1_000


def balance_of(session: Session, user_id: int) -> int:
    """what a user has in their wallet, read afresh rather than trusted from memory."""
    user = session.get(User, user_id)
    assert user is not None
    session.refresh(user)
    return user.balance


def stock_of(session: Session, product_id: int) -> int:
    """how many of a product are in stock, read afresh rather than trusted from memory."""
    product = session.get(Product, product_id)
    assert product is not None
    session.refresh(product)
    return product.stock


def a_waiting_slice(session: Session, monkeypatch) -> tuple[int, int, list[OrderItem]]:
    """a shop with a slice waiting in it, the user running it, and the items of that slice."""
    fake.write(a_waiting_sample(monkeypatch), session)
    first = session.query(OrderItem).order_by(OrderItem.vendor_id, OrderItem.order_id).first()
    assert first is not None
    waiting = session.query(OrderItem).filter_by(vendor_id=first.vendor_id, order_id=first.order_id).all()
    owner = session.execute(select(Vendor.owner_id).where(Vendor.id == first.vendor_id)).scalar_one()
    return first.vendor_id, owner, waiting


def test_the_app_confirms_a_slice_that_is_still_waiting(session, monkeypatch):
    shop, owner, waiting = a_waiting_slice(session, monkeypatch)
    worth = sum(item.line_total for item in waiting)
    paid = balance_of(session, owner)

    order_service.confirm(waiting[0].order_id, owner, session, vendor_id=shop)

    assert balance_of(session, owner) == paid + worth
    assert {item.status for item in session.query(OrderItem).filter_by(order_id=waiting[0].order_id, vendor_id=shop)} == {"confirmed"}


def test_the_app_turning_a_waiting_slice_down_refunds_the_buyer_and_the_stock(session, monkeypatch):
    shop, owner, waiting = a_waiting_slice(session, monkeypatch)
    worth = sum(item.line_total for item in waiting)
    buyer = session.execute(select(Order.user_id).where(Order.id == waiting[0].order_id)).scalar_one()
    balance = balance_of(session, buyer)
    stock = {item.product_id: stock_of(session, item.product_id) for item in waiting}

    order_service.cancel(waiting[0].order_id, owner, session, vendor_id=shop, reason="out of stock")

    assert balance_of(session, buyer) == balance + worth
    assert balance_of(session, owner) == 0
    assert {item.product_id: stock_of(session, item.product_id) for item in waiting} == {
        item.product_id: stock[item.product_id] + item.quantity for item in waiting
    }


def test_the_app_letting_the_buyer_back_out_refunds_the_whole_order(session, monkeypatch):
    fake.write(a_waiting_sample(monkeypatch), session)
    order = session.query(Order).first()
    assert order is not None
    balance = balance_of(session, order.user_id)

    order_service.cancel(order.id, order.user_id, session)

    assert balance_of(session, order.user_id) == balance + order.total
    status = session.execute(select(Order.status).where(Order.id == order.id)).scalar_one()
    assert status == "cancelled"


# [---- command line ----]
def test_main_generates_the_samples_and_saves_their_ids(tmp_path, session_factory, monkeypatch):
    answers(monkeypatch, "y")

    fake.main(["20"])

    saved = env.read(tmp_path / ".env")
    assert tuple(saved) == ID_VARIABLES
    # few enough samples: every id is saved
    for name in ID_VARIABLES:
        value = saved[name]
        assert value is not None
        assert len(value.split(",")) == 20
    with session_factory() as session:
        assert [session.query(model).count() for model in EVERY_KIND] == [20] * 5


def test_main_asks_for_the_number_of_samples(monkeypatch, session_factory):
    asked = answers(monkeypatch, " 7 ", "y")

    fake.main([])

    assert asked == ["number of samples: ", fake.WIPE_QUESTION]
    with session_factory() as session:
        assert session.query(User).count() == 7


def test_main_asks_again_until_it_gets_a_number_of_samples(monkeypatch, capsys, session_factory):
    asked = answers(monkeypatch, "zero", "0", "4", "y")

    fake.main([])

    assert asked == ["number of samples: "] * 3 + [fake.WIPE_QUESTION]
    assert "that is not a whole number." in capsys.readouterr().out
    with session_factory() as session:
        assert session.query(User).count() == 4


def test_main_changes_nothing_when_a_question_cannot_be_answered(monkeypatch, session_factory):
    def end_of_input(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", end_of_input)

    with pytest.raises(SystemExit):
        fake.main([])

    with session_factory() as session:
        assert session.query(User).count() == 0


@pytest.mark.parametrize("argument", ["0", "-5", "many"])
def test_main_refuses_what_is_not_a_number_of_samples(argument, session_factory, monkeypatch):
    # refused before anything is asked
    monkeypatch.setattr("builtins.input", unasked)

    with pytest.raises(SystemExit):
        fake.main([argument])

    with session_factory() as session:
        assert session.query(User).count() == 0


def test_main_wipes_the_database_when_it_is_told_to(monkeypatch, session_factory, user_that_was_there, memory):
    asked = answers(monkeypatch, "y")
    memory.set("ecommerce:page:/products/1?", b"{}")

    fake.main(["4"])

    assert asked == [fake.WIPE_QUESTION]
    with session_factory() as session:
        assert session.query(User).count() == 4
        assert session.query(User).filter_by(phone_number=OLD_PHONE).first() is None
    # the ids are used again: a page kept from before would be of what was deleted
    assert memory.keys() == []


@pytest.mark.parametrize("answer", ["n", "NO", ""])
def test_main_keeps_the_database_unless_it_is_told_to_wipe(
    monkeypatch, session_factory, user_that_was_there, answer, memory
):
    asked = answers(monkeypatch, answer)
    memory.set("ecommerce:page:/products/1?", b"{}")

    fake.main(["4"])

    # a bare enter keeps it too
    assert asked == [fake.WIPE_QUESTION]
    with session_factory() as session:
        assert session.query(User).count() == 5
        assert session.query(User).filter_by(phone_number=OLD_PHONE).first() is not None
    # what the cache kept is not: the rows went in behind the services, which tell it of changes
    assert memory.keys() == []


def test_main_asks_again_until_the_wipe_question_is_answered(
    monkeypatch, capsys, session_factory, user_that_was_there
):
    asked = answers(monkeypatch, "maybe", "yes")

    fake.main(["4"])

    assert asked == [fake.WIPE_QUESTION] * 2
    assert "yes or no." in capsys.readouterr().out
    with session_factory() as session:
        assert session.query(User).count() == 4


def test_main_changes_nothing_when_the_wipe_question_cannot_be_answered(
    monkeypatch, session_factory, user_that_was_there, tmp_path
):
    def end_of_input(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", end_of_input)

    with pytest.raises(SystemExit):
        fake.main(["4"])

    assert not (tmp_path / ".env").exists()
    with session_factory() as session:
        assert session.query(User).count() == 1
