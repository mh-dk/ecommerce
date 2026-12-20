"""tests for `ecommerce.fake`.

`fake` writes to the database behind `core.Session` and to the `.env` file the configuration
loads. both are swapped for throwaway ones here, and the driver of the application's engine is
made to refuse connections, so no test in this file can get at the real ones.
"""

import random
from decimal import Decimal

import pytest
from sqlalchemy import func
from sqlalchemy.orm import sessionmaker

from ecommerce import config, core, env, fake
from ecommerce.cart.models import CartItem
from ecommerce.location.models import City, Province
from ecommerce.order.models import Order
from ecommerce.products.models import Product
from ecommerce.rating.models import Rating
from ecommerce.users.models import User
from ecommerce.vendors.models import Vendor

# the variables the locust file reads ids from, in the order `fake.seed` saves them
ID_VARIABLES = ("LOCUST_USER_IDS", "LOCUST_VENDOR_IDS", "LOCUST_PRODUCT_IDS")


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
    # whatever the real `.env` holds for the locust account
    monkeypatch.setattr(config, "LOCUST_LOGIN_PHONE", "")
    monkeypatch.setattr(config, "LOCUST_LOGIN_PASSWORD", "")


def locust_account(monkeypatch):
    monkeypatch.setattr(config, "LOCUST_LOGIN_PHONE", "09120000000")
    monkeypatch.setattr(config, "LOCUST_LOGIN_PASSWORD", "locust-secret")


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


def test_clear_deletes_the_fake_data_and_nothing_else(
    session, make_user, make_vendor, make_product, make_cart_item
):
    session.add_all([Province(name="qom"), City(name="qom", province_name="qom")])
    user = make_user()
    product = make_product(vendor=make_vendor(owner=user, province="qom", city="qom"))
    make_cart_item(user=user, product=product)
    session.add(Rating(user_id=user.id, product_id=product.id, rate=Decimal(4)))
    session.add(Order(user_id=user.id, status="pending", total=10))
    session.flush()

    fake.clear(session)

    for model in (User, Vendor, Product, CartItem, Rating, Order):
        assert session.query(model).count() == 0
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


def test_users_share_a_password_and_own_their_phone_numbers(session):
    ids = fake.users(30, "shared-secret", session)

    users = session.query(User).all()
    assert len(set(ids)) == 30
    assert len(users) == 30
    assert len({user.phone_number for user in users}) == 30
    assert len({user.password_hash for user in users}) == 1
    assert users[0].verify_password("shared-secret")
    assert not users[1].verify_password("wrong")


def test_users_leave_the_phone_number_of_the_locust_account_free(session, monkeypatch):
    monkeypatch.setattr(config, "LOCUST_LOGIN_PHONE", "09120000000")

    fake.users(50, "shared-secret", session)

    assert session.query(User).filter_by(phone_number="09120000000").first() is None
    assert session.query(User).count() == 50


def test_users_go_in_next_to_the_users_that_are_there(session, make_user, monkeypatch):
    # every number is drawn once, in order, so the one that is taken has to be stepped over
    make_user(phone="09120000001")
    draws = iter(range(100))
    monkeypatch.setattr(fake, "PHONE_PREFIXES", ("0912",))
    monkeypatch.setattr(random, "randrange", lambda stop: next(draws))

    ids = fake.users(3, "shared-secret", session)

    assert len(set(ids)) == 3
    assert {user.phone_number for user in session.query(User)} == {
        "09120000001", "09120000000", "09120000002", "09120000003",
    }


def test_locust_user_is_the_account_of_the_configuration(session, monkeypatch):
    locust_account(monkeypatch)

    user_id = fake.locust_user(session)

    user = session.get(User, user_id)
    assert user.phone_number == "09120000000"
    assert user.verify_password("locust-secret")


def test_locust_user_is_left_out_unless_the_account_is_configured(session, monkeypatch):
    assert fake.locust_user(session) is None
    monkeypatch.setattr(config, "LOCUST_LOGIN_PHONE", "09120000000")
    assert fake.locust_user(session) is None
    assert session.query(User).count() == 0


def test_locust_user_is_left_alone_when_it_is_there_already(session, monkeypatch, make_user):
    locust_account(monkeypatch)
    make_user(phone="09120000000", password="another-secret")

    assert fake.locust_user(session) is None

    assert session.query(User).count() == 1
    assert session.query(User).one().verify_password("another-secret")


def test_vendors_have_an_owner_and_a_registered_location(session, make_user):
    owners = [make_user(phone=f"091200000{i:02d}").id for i in range(5)]

    ids = fake.vendors(40, owners, session)

    vendors = session.query(Vendor).all()
    assert len(set(ids)) == 40
    assert len(vendors) == 40
    assert {vendor.owner_id for vendor in vendors} <= set(owners)
    assert {(vendor.province, vendor.city) for vendor in vendors} <= set(fake.locations(session))
    assert all(vendor.products_count == 0 for vendor in vendors)


def test_products_are_spread_over_the_vendors_and_counted(session, make_user, make_vendor):
    owner = make_user()
    vendors = [make_vendor(owner=owner, name=f"vendor {i}") for i in range(6)]
    vendor_ids = [vendor.id for vendor in vendors]

    ids = fake.products(50, vendor_ids, session)

    products = session.query(Product).all()
    assert len(set(ids)) == 50
    assert len(products) == 50
    assert {product.vendor_id for product in products} <= set(vendor_ids)
    assert all(product.title and product.images_folder is not None for product in products)
    # the counts were set behind the orm's back
    session.expire_all()
    for vendor in vendors:
        expected = sum(product.vendor_id == vendor.id for product in products)
        assert vendor.products_count == expected


def assert_products_are_counted(session):
    """every vendor carries the number of products it has, as the database holds it now."""
    # the counts are set behind the orm's back
    session.expire_all()
    per_vendor = dict(
        session.query(Product.vendor_id, func.count()).group_by(Product.vendor_id).all()
    )
    for vendor in session.query(Vendor).all():
        assert vendor.products_count == per_vendor.get(vendor.id, 0)


def test_seed_replaces_everything_and_picks_ids(session, make_user, make_vendor, make_product):
    make_product(vendor=make_vendor(owner=make_user()))

    saved = fake.seed(60, session)

    assert session.query(User).count() == 60
    assert session.query(Vendor).count() == 60
    assert session.query(Product).count() == 60
    assert tuple(saved) == ID_VARIABLES
    for name, model in zip(ID_VARIABLES, (User, Vendor, Product)):
        assert 0 < len(saved[name]) <= 60
        assert set(saved[name]) <= {row.id for row in session.query(model).all()}
    assert_products_are_counted(session)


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
    assert session.query(User).count() == 6
    assert session.query(Vendor).count() == 6
    assert session.query(Product).count() == 6
    # few enough samples: every new id is saved, and only those
    for name, old in zip(ID_VARIABLES, (old_user.id, old_vendor.id, old_product.id)):
        assert len(saved[name]) == 5
        assert old not in saved[name]
    assert_products_are_counted(session)


def test_seed_adds_the_locust_account(session, monkeypatch):
    locust_account(monkeypatch)

    fake.seed(10, session)

    users = session.query(User).all()
    assert len(users) == 11
    assert any(user.phone_number == "09120000000" for user in users)


def test_save_ids_writes_what_the_locust_file_reads(tmp_path):
    file = tmp_path / ".env"
    file.write_text("LOCUST_USER_IDS='1,2'\n", encoding="utf-8")

    path = fake.save_ids({"LOCUST_USER_IDS": [7, 9], "LOCUST_PRODUCT_IDS": []}, file)

    assert path == file
    assert env.read(file) == {"LOCUST_USER_IDS": "7,9", "LOCUST_PRODUCT_IDS": ""}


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
        assert session.query(User).count() == 20
        assert session.query(Vendor).count() == 20
        assert session.query(Product).count() == 20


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


def test_main_wipes_the_database_when_it_is_told_to(monkeypatch, session_factory, user_that_was_there):
    asked = answers(monkeypatch, "y")

    fake.main(["4"])

    assert asked == [fake.WIPE_QUESTION]
    with session_factory() as session:
        assert session.query(User).count() == 4
        assert session.query(User).filter_by(phone_number=OLD_PHONE).first() is None


@pytest.mark.parametrize("answer", ["n", "NO", ""])
def test_main_keeps_the_database_unless_it_is_told_to_wipe(
    monkeypatch, session_factory, user_that_was_there, answer
):
    asked = answers(monkeypatch, answer)

    fake.main(["4"])

    # a bare enter keeps it too
    assert asked == [fake.WIPE_QUESTION]
    with session_factory() as session:
        assert session.query(User).count() == 5
        assert session.query(User).filter_by(phone_number=OLD_PHONE).first() is not None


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
