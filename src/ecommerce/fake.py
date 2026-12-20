"""fills the database with fake users, vendors and products.

    uv run --group load-test fake [SAMPLES]

SAMPLES is the number of samples: as many users, vendors and products are generated. it is
asked for when it is left out.

before anything is generated it is asked whether the database should be wiped. with yes
everything in it is deleted, in the same transaction as the generation: afterwards either the
whole new set is there or nothing has changed. with no, which a bare enter says as well, the
new rows go in next to what is there.

once that is committed, the ids of a random few of the generated rows are written to the `.env`
file as `LOCUST_USER_IDS`, `LOCUST_VENDOR_IDS` and `LOCUST_PRODUCT_IDS`, for the locust file to
start from. the fewer the samples, the better the chance of each id (`save_chance`), so that
about 50 of each kind end up there.

every account has the password in `LOCUST_LOGIN_PASSWORD`, or `PASSWORD` when it is not set.

the rows go in with bulk inserts rather than one service call each: hashing a password per
user alone takes about 100 ms, hours for a hundred thousand of them.
"""

import argparse
import math
import random
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

from faker import Faker
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from ecommerce import config, env
from ecommerce.cart.models import CartItem
from ecommerce.core import Session as SessionMaker
from ecommerce.core import ph
from ecommerce.location.models import City, Province
from ecommerce.order.models import Order, OrderItem
from ecommerce.products.models import Product
from ecommerce.rating.models import Rating
from ecommerce.users import service as users_service
from ecommerce.users.models import User
from ecommerce.vendors.models import Vendor

PASSWORD = "fake-password"
SAVED_IDS = 50
# the number of samples at which `SAVED_IDS` of each kind are expected to be saved
SAVED_AT = 1_000
WIPE_QUESTION = "wipe the database first? everything in it is deleted [y/N]: "

PHONE_PREFIXES = (
    "0910", "0912", "0913", "0914",
    "0915", "0916", "0917", "0918",
    "0919", "0935", "0936", "0937",
    "0938", "0939", "0901", "0902",
    "0903", "0905", "0920", "0921",
    "0990", "0991", "0992", "0993",
)

# a vendor is registered at a city that has to be in the database already. these are put in
# when there is none: a city under the province it belongs to.
LOCATIONS = {
    "tehran": ("tehran", "rey", "damavand", "shemiranat", "shahriar", "pakdasht"),
    "qom": ("qom",),
    "alborz": ("karaj", "nazarabad", "eshtehard"),
    "isfahan": ("isfahan", "kashan", "najafabad", "shahin shahr"),
    "fars": ("shiraz", "marvdasht", "jahrom", "kazerun"),
    "razavi khorasan": ("mashhad", "neyshabur", "sabzevar", "kashmar"),
    "east azerbaijan": ("tabriz", "maragheh", "marand"),
    "khuzestan": ("ahvaz", "abadan", "dezful", "shushtar"),
    "gilan": ("rasht", "lahijan", "bandar anzali"),
    "yazd": ("yazd", "mehriz", "ardakan"),
}

faker = Faker("fa_IR")


def save_chance(samples: int) -> float:
    """the chance for the id of one generated row to be saved for the locust file.

    the number of ids that is expected to be saved is
    `SAVED_IDS * ln(samples + 1) / ln(SAVED_AT)`: the logarithm of the number of samples, which
    keeps it around 50 over the whole range, at 33 for a hundred samples and 67 for ten
    thousand. the fewer samples there are, the bigger the share of each id in that number,
    down to every id being saved.
    """
    return min(1.0, SAVED_IDS * math.log1p(samples) / (samples * math.log(SAVED_AT)))


def keep(ids: Sequence[int], samples: int) -> list[int]:
    """the ids out of `ids` that are saved for the locust file: each on its own, with `save_chance`."""
    chance = save_chance(samples)
    return [id for id in ids if random.random() < chance]


def clear(session: Session) -> None:
    """deletes every user, vendor and product, and the orders, carts and ratings on them."""
    for model in (Rating, CartItem, OrderItem, Order, Product, Vendor, User):
        session.execute(delete(model))


def locations(session: Session) -> list[tuple[str, str]]:
    """every registered (province, city) a vendor can be set at.

    `LOCATIONS` are registered first when there is none yet.
    """
    def registered() -> list[tuple[str, str]]:
        return [
            (province, city)
            for province, city in session.execute(select(City.province_name, City.name))
        ]

    pairs = registered()
    if not pairs:
        session.execute(insert(Province), [{"name": province} for province in LOCATIONS])
        session.execute(
            insert(City),
            [
                {"name": city, "province_name": province}
                for province, cities in LOCATIONS.items()
                for city in cities
            ],
        )
        pairs = registered()
    return pairs


def phone_numbers(count: int, taken: Collection[str] = ()) -> set[str]:
    """`count` phone numbers, no two alike and none of them among `taken`."""
    numbers: set[str] = set()
    while len(numbers) < count:
        number = random.choice(PHONE_PREFIXES) + f"{random.randrange(10**7):07d}"
        if number not in taken:
            numbers.add(number)
    return numbers


def users(count: int, password: str, session: Session) -> Sequence[int]:
    """`count` users that all share `password`, and their ids.

    they can go in next to users that are there already: the phone numbers taken by those stay
    free, and so does the one the locust file logs in with.
    """
    password_hash = ph.hash(password)
    taken = set(session.scalars(select(User.phone_number)))
    taken.add(config.LOCUST_LOGIN_PHONE)
    phones = phone_numbers(count, taken)
    rows = [
        {
            "firstname": faker.first_name(),
            "lastname": faker.last_name(),
            "phone_number": phone,
            "email": faker.email(),
            "password_hash": password_hash,
        }
        for phone in phones
    ]
    return session.scalars(insert(User).returning(User.id), rows).all()


def locust_user(session: Session) -> int | None:
    """the account the locust file logs its buyer in with, when its phone number and password
    are configured; its id, or none when it is not configured or is there already.
    """
    phone = config.LOCUST_LOGIN_PHONE
    password = config.LOCUST_LOGIN_PASSWORD
    if not (phone and password) or users_service.get_by_phone(phone, session):
        return None
    return session.scalars(
        insert(User).returning(User.id),
        [{
            "firstname": "locust",
            "lastname": "load test",
            "phone_number": phone,
            "password_hash": ph.hash(password),
        }],
    ).one()


def vendors(count: int, owners: Sequence[int], session: Session) -> Sequence[int]:
    """`count` vendors, each owned by one of `owners` and set at a registered location; their ids."""
    places = locations(session)
    rows = [
        {
            "name": faker.user_name(),
            "owner_id": random.choice(owners),
            "city": city,
            "province": province,
        }
        for province, city in (random.choice(places) for _ in range(count))
    ]
    return session.scalars(insert(Vendor).returning(Vendor.id), rows).all()


def products(count: int, vendor_ids: Sequence[int], session: Session) -> Sequence[int]:
    """`count` products spread over `vendor_ids`; their ids.

    every vendor's `products_count` is brought in line with the products it ended up with.
    """
    rows = [
        {
            "vendor_id": random.choice(vendor_ids),
            "title": " ".join(faker.words(nb=4)),
            "description": faker.paragraph(nb_sentences=2),
            # not null in the schema, while nothing reads it yet
            "images_folder": "",
            "price": random.randint(1_000_000, 100_000_000_000),
            "stock": random.randint(0, 100),
        }
        for _ in range(count)
    ]
    ids = session.scalars(insert(Product).returning(Product.id), rows).all()
    _count_products(session)
    return ids


def _count_products(session: Session) -> None:
    per_vendor = (
        select(Product.vendor_id, func.count().label("products_count"))
        .group_by(Product.vendor_id)
        .subquery()
    )
    session.execute(
        update(Vendor)
        .where(Vendor.id == per_vendor.c.vendor_id)
        .values(products_count=per_vendor.c.products_count)
    )


def seed(count: int, session: Session, *, wipe: bool = True) -> dict[str, list[int]]:
    """generates `count` samples of everything, after deleting what is in the database with `wipe`.

    without it the new rows go in next to what is there. while they go in, ids are picked out
    to be saved: the returned dict holds, for each `LOCUST_*_IDS` variable, the ones that were
    picked.
    """
    if wipe:
        print("clearing the database", flush=True)
        clear(session)
    else:
        print("keeping what is in the database", flush=True)
    print("generating users", flush=True)
    user_ids = users(count, config.LOCUST_LOGIN_PASSWORD or PASSWORD, session)
    saved = {"LOCUST_USER_IDS": keep(user_ids, count)}
    locust_user(session)
    print("generating vendors", flush=True)
    vendor_ids = vendors(count, user_ids, session)
    saved["LOCUST_VENDOR_IDS"] = keep(vendor_ids, count)
    print("generating products", flush=True)
    product_ids = products(count, vendor_ids, session)
    saved["LOCUST_PRODUCT_IDS"] = keep(product_ids, count)
    return saved


def save_ids(ids: Mapping[str, Sequence[int]], file: str | Path | None = None) -> Path:
    """writes every list of ids to its variable in the `.env` file, the way the locust file reads them."""
    return env.set_many({name: ",".join(map(str, values)) for name, values in ids.items()}, file)


def main(argv: Sequence[str] | None = None) -> None:
    count = _parse_args(argv).count
    if count is None:
        count = _ask_count()
    wipe = _ask_wipe()

    print(f"[ generating {count} samples ]", flush=True)
    with SessionMaker.begin() as session:
        saved = seed(count, session, wipe=wipe)
    file = save_ids(saved)

    picked = ", ".join(f"{len(ids)} {name}" for name, ids in saved.items())
    print(f"[ {count} samples are in the database ]")
    print(f"[ saved for the locust file: {picked}, in {file} ]")


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fake",
        description="fills the database with fake users, vendors and products.",
        epilog=(
            "it is asked whether the database is wiped first. after that a random sample of "
            "the new ids is saved to the .env file for the locust file."
        ),
    )
    parser.add_argument(
        "count", nargs="?", type=int, metavar="SAMPLES",
        help="how many of each to generate; asked for when left out",
    )
    args = parser.parse_args(argv)
    if args.count is not None and args.count < 1:
        parser.error("the number of samples has to be at least 1.")
    return args


def _ask_count() -> int:
    while True:
        answer = _read_line("number of samples: ")
        try:
            count = int(answer)
        except ValueError:
            print("that is not a whole number.")
            continue
        if count < 1:
            print("it has to be at least 1.")
            continue
        return count


def _ask_wipe() -> bool:
    """whether to wipe the database first.

    it takes a yes to do that; a bare enter keeps what is in the database.
    """
    while True:
        answer = _read_line(WIPE_QUESTION).lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("", "n", "no"):
            return False
        print("yes or no.")


def _read_line(prompt: str) -> str:
    """the answer to a question, without the space around it.

    a question that cannot be answered, because there is nothing to read from or it is
    interrupted, ends the script before anything was changed.
    """
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("\nno answer was given: nothing was changed.") from None
