"""fills the database with a fake world to develop and load-test against: users, the vendors
some of them run, what those sell, and what came of it, ratings and orders.

    uv run --group load-test fake [SAMPLES]

SAMPLES is the number of samples: as many users, vendors, products, ratings and orders are
generated. it is asked for when it is left out.

before anything is generated it is asked whether the database should be wiped. with yes
everything in it is deleted, in the same transaction as the generation: afterwards either the
whole new set is there or nothing has changed. with no, which a bare enter says as well, the
new rows go in next to what is there. what the cache kept is forgotten once they are in.

every account has the password in `LOCUST_LOGIN_PASSWORD`, or `PASSWORD` when it is not set. the
accounts the locust file logs in with are signed up when they are missing: the buyer of
`LOCUST_LOGIN_PHONE`, and with `LOCUST_VENDOR_PHONE` the vendor owner, who is given `SHOPS`
vendors to run.

once that is committed, the ids of a random few of the generated rows are written to the `.env`
file as `LOCUST_USER_IDS`, `LOCUST_VENDOR_IDS` and `LOCUST_PRODUCT_IDS`, for the locust file to
start from. the fewer the samples, the better the chance of each id (`save_chance`), so that
about 50 of each kind end up there.

the rows go in with bulk inserts rather than one service call each: hashing a password per
user alone takes about 100 ms, hours for a hundred thousand of them. a sample is made up in
memory first, its rows pointing at each other by their place in line, and is written in batches
of `BATCH`, so that a run of any size takes the memory of one batch.
"""

import argparse
import math
import random
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import groupby
from pathlib import Path
from typing import Any

from faker import Faker
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from ecommerce import config, env
from ecommerce.cache import service as cache_service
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

type Row = dict[str, Any]

PASSWORD = "fake-password"
SAVED_IDS = 50
# the number of samples at which `SAVED_IDS` of each kind are expected to be saved
SAVED_AT = 1_000
# how many samples are made up and written in one go
BATCH = 10_000
WIPE_QUESTION = "wipe the database first? everything in it is deleted [y/N]: "

# the vendors the vendor owner of the locust file runs, and the share of the products around them they sell
SHOPS = 3
SHOP_CATALOG = 0.1

# how long ago in days every user, vendor and product came to be, and every order was placed:
# old enough for its vendors to have decided on it
AGES = (730.0, 365.0)
ORDER_AGES = (365.0, 4.0)
# an order this young may have a slice no vendor has decided on yet
WAITING = timedelta(days=30)
RETURNED = 0.08  # the share of orders the buyer backs out of
WAITING_CHANCE = 0.35  # the chance of a slice of a young order still waiting
TURNED_DOWN = 0.1  # the chance of a vendor turning its slice down
DECIDED_WITHIN = timedelta(days=3)
# how many times over an order is tried until it holds something, with a vendor that is not
# the buyer's own and has not sold out
TRIES = 20

BUYER_REASONS = (
    "changed my mind",
    "ordered the wrong product",
    "found it cheaper elsewhere",
    "the delivery would take too long",
)
VENDOR_REASONS = ("out of stock", "cannot ship to this address", "damaged item")

RATES = (1, 2, 3, 4, 5)
RATE_WEIGHTS = (4, 8, 18, 32, 38)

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

ID_VARIABLES = ("LOCUST_USER_IDS", "LOCUST_VENDOR_IDS", "LOCUST_PRODUCT_IDS")

faker = Faker("fa_IR")


def _ago(oldest: float, newest: float) -> datetime:
    """a moment between `newest` and `oldest` days ago."""
    return datetime.now(UTC) - timedelta(days=random.uniform(newest, oldest))


def _after(moment: datetime, within: timedelta) -> datetime:
    """a moment between five minutes and `within` after `moment`."""
    return moment + timedelta(minutes=5) + within * random.random()


def _few() -> int:
    """one, two or three: mostly one."""
    return random.choices((1, 2, 3), weights=(6, 3, 1))[0]


# [---- ids saved for the locust file ----]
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


def save_ids(ids: Mapping[str, Sequence[int]], file: str | Path | None = None) -> Path:
    """writes every list of ids to its variable in the `.env` file, the way the locust file reads them."""
    return env.set_many({name: ",".join(map(str, values)) for name, values in ids.items()}, file)


# [---- one sample ----]
@dataclass
class Samples:
    """`count` samples before they are in the database.

    a row that points at another one holds that row's place in its list, not an id, which a row
    only gets once it is written: a vendor's `owner_id` is a place in `users`, an item's
    `product_id` one in `products`. `items` holds the items of every order, in the order of
    `orders`.

    the last `known` users are in the database already and carry their `id`: what they earned is
    carried over to them instead of them being written.
    """

    users: list[Row]
    vendors: list[Row]
    products: list[Row]
    ratings: list[Row]
    orders: list[Row]
    items: list[list[Row]]
    known: int = 0

    @property
    def new_users(self) -> list[Row]:
        """the users of the samples that are not in the database yet."""
        return self.users[: len(self.users) - self.known]


def phone_numbers(count: int, taken: Collection[str] = ()) -> set[str]:
    """`count` phone numbers, no two alike and none of them among `taken`."""
    numbers: set[str] = set()
    while len(numbers) < count:
        number = random.choice(PHONE_PREFIXES) + f"{random.randrange(10**7):07d}"
        if number not in taken:
            numbers.add(number)
    return numbers


def users(count: int, password_hash: str, taken: Collection[str]) -> list[Row]:
    """`count` users that all share one password; their rows.

    none of them takes a phone number that is `taken`.
    """
    return [
        {
            "firstname": faker.first_name(),
            "lastname": faker.last_name(),
            "phone_number": phone,
            "email": faker.email(),
            "password_hash": password_hash,
            "balance": 0,
            "singed_up_at": _ago(*AGES),
        }
        for phone in phone_numbers(count, taken)
    ]


def vendors(count: int, places: Sequence[tuple[str, str]], shops: int = 0) -> list[Row]:
    """`count` vendors set at a registered place; their rows.

    each is owned by one of the `count` users of the same samples, picked at random, but for the
    first `shops`: those are run by the user after them, the vendor owner of the locust file.
    """
    return [
        {
            "name": faker.company(),
            "owner_id": count if i < shops else random.randrange(count),
            "city": city,
            "province": province,
            "products_count": 0,
            "rating": Decimal("0.0"),
            "total_ratings": 0,
            "created_at": _ago(*AGES),
        }
        for i, (province, city) in enumerate(random.choice(places) for _ in range(count))
    ]


def products(count: int, vendors: list[Row], shops: int = 0) -> list[Row]:
    """`count` products over the vendors, a share `SHOP_CATALOG` of them over the first `shops`; their rows.

    every vendor's `products_count` is brought in line with the products it ended up with.
    """
    catalog = [0] * len(vendors)
    rows = []
    for _ in range(count):
        over_the_shops = shops and random.random() < SHOP_CATALOG
        vendor = random.randrange(shops) if over_the_shops else random.randrange(len(vendors))
        catalog[vendor] += 1
        rows.append(
            {
                "vendor_id": vendor,
                "title": " ".join(faker.words(nb=4)),
                "description": faker.paragraph(nb_sentences=2),
                # not null in the schema, while nothing reads it yet
                "images_folder": "",
                "price": random.randint(1_000_000, 100_000_000_000),
                "stock": random.randint(0, 100),
                "rating": Decimal("0.0"),
                "ratings_count": 0,
                "created_at": _ago(*AGES),
            }
        )
    for row, products_count in zip(vendors, catalog, strict=True):
        row["products_count"] = products_count
    return rows


def ratings(count: int, users: list[Row], vendors: list[Row], products: list[Row]) -> list[Row]:
    """`count` ratings, a user's of a product, nobody rating a product twice; their rows.

    what a product was rated, and how often, is set on it, and on its vendor as the average over
    all it sells.
    """
    pairs: set[tuple[int, int]] = set()
    while len(pairs) < count:
        pairs.add((random.randrange(len(users)), random.randrange(len(products))))

    scores = [0] * len(products)
    times = [0] * len(products)
    rows = []
    for user, product in pairs:
        rate = random.choices(RATES, weights=RATE_WEIGHTS)[0]
        scores[product] += rate
        times[product] += 1
        rows.append({"user_id": user, "product_id": product, "rate": Decimal(rate)})

    vendor_scores = [0] * len(vendors)
    vendor_times = [0] * len(vendors)
    for product, (score, rated) in enumerate(zip(scores, times, strict=True)):
        products[product].update(rating=_mean(score, rated, "0.1"), ratings_count=rated)
        vendor = products[product]["vendor_id"]
        vendor_scores[vendor] += score
        vendor_times[vendor] += rated
    for row, (score, rated) in zip(vendors, zip(vendor_scores, vendor_times, strict=True)):
        row.update(rating=_mean(score, rated, "0.01"), total_ratings=rated)
    return rows


def _mean(score: int, times: int, step: str) -> Decimal:
    """`score` over `times`, in steps of `step`; nothing when there is nothing to divide by."""
    return (Decimal(score) / times if times else Decimal(0)).quantize(Decimal(step))


def orders(
    count: int, users: list[Row], vendors: list[Row], products: list[Row]
) -> tuple[list[Row], list[list[Row]]]:
    """`count` orders placed by the users with the vendors, each cut into slices the way a checkout
    cuts one; the rows of the orders with those of their items, one list per order.

    nobody buys from their own vendor or more than is in stock. a slice is confirmed by its vendor
    or turned down by it, and in a young order it may still be waiting; or the buyer backs out of
    the whole order. what an order holds is taken off the stock, and the money ends up where the
    app puts it: the buyer is refunded what got cancelled, and a vendor owner is paid what their
    vendor confirmed.
    """
    sold_by: list[list[int]] = [[] for _ in vendors]
    for index, product in enumerate(products):
        sold_by[product["vendor_id"]].append(index)

    now = datetime.now(UTC)
    rows: list[Row] = []
    items: list[list[Row]] = []
    # an order that ends up empty is dropped and tried again
    for _ in range(count * TRIES):
        if len(rows) == count:
            break
        buyer = random.randrange(len(users))
        created = _ago(*ORDER_AGES)

        slices: list[tuple[int, list[Row]]] = []
        for vendor in random.sample(range(len(vendors)), min(len(vendors), _few())):
            if vendors[vendor]["owner_id"] == buyer:
                continue
            in_stock = [p for p in sold_by[vendor] if products[p]["stock"] > 0]
            slice_ = []
            for p in random.sample(in_stock, min(len(in_stock), _few())):
                product = products[p]
                quantity = min(product["stock"], _few())
                slice_.append(
                    {
                        "product_id": p,
                        "vendor_id": vendor,
                        "product_title": product["title"],
                        "quantity": quantity,
                        "unit_price": product["price"],
                        "line_total": quantity * product["price"],
                        "status": "pending",
                        "confirmed_at": None,
                        "cancelled_at": None,
                        "cancel_reason": None,
                        "status_before_cancel": None,
                    }
                )
            if slice_:
                slices.append((vendor, slice_))
        if not slices:
            continue

        order: Row = {
            "user_id": buyer,
            "status": "pending",
            "total": sum(item["line_total"] for _, slice_ in slices for item in slice_),
            "created_at": created,
            "confirmed_at": None,
            "cancelled_at": None,
            "cancel_reason": None,
            "status_before_cancel": None,
        }
        # what becomes of every slice, and when; they are played back in that order below
        events: list[tuple[datetime, int, str, str | None]] = []
        if random.random() < RETURNED:
            reason = random.choice(BUYER_REASONS)
            backed_out = _after(created, timedelta(days=1))
            events = [(backed_out, i, "cancelled", reason) for i in range(len(slices))]
        else:
            for i in range(len(slices)):
                if created > now - WAITING and random.random() < WAITING_CHANCE:
                    continue
                turned_down = random.random() < TURNED_DOWN
                events.append(
                    (
                        _after(created, DECIDED_WITHIN),
                        i,
                        "cancelled" if turned_down else "confirmed",
                        random.choice(VENDOR_REASONS) if turned_down else None,
                    )
                )
        statuses = ["pending"] * len(slices)
        # what happens at one moment happens together, the way the app moves an order once: a
        # buyer backing out cancels every slice in one go
        moments = groupby(sorted(events, key=lambda event: event[0]), key=lambda event: event[0])
        for at, together in moments:
            at_once = list(together)
            for _, i, status, _why in at_once:
                for item in slices[i][1]:
                    item["status"] = status
                    if status == "confirmed":
                        item["confirmed_at"] = at
                    else:
                        item.update(
                            cancelled_at=at,
                            cancel_reason=at_once[0][3],
                            status_before_cancel=statuses[i],
                        )
                statuses[i] = status
            _moved(order, statuses, at, at_once[0][3])

        refunded = 0
        for vendor, slice_ in slices:
            for item in slice_:
                if item["status"] == "cancelled":
                    refunded += item["line_total"]
                else:
                    products[item["product_id"]]["stock"] -= item["quantity"]
                    if item["status"] == "confirmed":
                        users[vendors[vendor]["owner_id"]]["balance"] += item["line_total"]
        users[buyer]["balance"] += refunded

        rows.append(order)
        items.append([item for _, slice_ in slices for item in slice_])
    return rows, items


def _moved(order: Row, statuses: Sequence[str], at: datetime, reason: str | None) -> None:
    """brings an order in line with the statuses of its slices.

    the same rule the app follows each time a slice moves (`order_service._sync_order_status`).
    """
    kinds = set(statuses)
    status = (
        "cancelled" if kinds == {"cancelled"}
        else "partially_cancelled" if "cancelled" in kinds
        else "confirmed" if kinds == {"confirmed"}
        else "pending"
    )
    if status == order["status"]:
        return
    if status in ("partially_cancelled", "cancelled"):
        order["status_before_cancel"] = order["status"]
        order["cancel_reason"] = reason or order["cancel_reason"]
    if status == "confirmed":
        order["confirmed_at"] = at
    elif status == "cancelled":
        order["cancelled_at"] = at
    order["status"] = status


def samples(
    count: int,
    password_hash: str,
    taken: Collection[str],
    places: Sequence[tuple[str, str]],
    *,
    merchant: Row | None = None,
) -> Samples:
    """`count` samples: as many users, vendors, products, ratings and orders, as rows not in the database yet.

    with `merchant` — a user that is there already, as a row holding their `id` and `balance` —
    the first `SHOPS` vendors are theirs, and what the samples make for them is added to their
    balance.
    """
    users_ = users(count, password_hash, taken)
    shops = 0
    if merchant is not None:
        users_.append(dict(merchant))
        shops = SHOPS
    vendors_ = vendors(count, places, shops)
    products_ = products(count, vendors_, shops)
    return Samples(
        users_,
        vendors_,
        products_,
        ratings(count, users_, vendors_, products_),
        *orders(count, users_, vendors_, products_),
        known=int(merchant is not None),
    )


# [---- the database ----]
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


def account(phone: str, password: str, session: Session) -> int | None:
    """the user of `phone`, signed up with `password` when there is none yet.

    its id, or none when `phone` or `password` is not given.
    """
    if not (phone and password):
        return None
    user = users_service.get_by_phone(phone, session)
    if user is None:
        return session.scalars(
            insert(User).returning(User.id),
            [
                {
                    "firstname": "locust",
                    "lastname": "load test",
                    "phone_number": phone,
                    "password_hash": ph.hash(password),
                }
            ],
        ).one()
    return user.id


@dataclass
class Ids:
    """the ids the rows of a sample got, each in the order the rows were written in."""

    users: list[int]
    vendors: list[int]
    products: list[int]


def write(samples: Samples, session: Session) -> Ids:
    """puts the rows of `samples` in the database, in the order their references need, and returns their ids.

    the users that are there already are left as they are, but for what they earned.
    """
    known = samples.users[len(samples.new_users) :]
    user_ids = _put(User, samples.new_users, session) + [row["id"] for row in known]
    for row in known:
        session.execute(update(User).where(User.id == row["id"]).values(balance=row["balance"]))
    _resolve(samples.vendors, "owner_id", user_ids)
    vendor_ids = _put(Vendor, samples.vendors, session)
    _resolve(samples.products, "vendor_id", vendor_ids)
    product_ids = _put(Product, samples.products, session)

    _resolve(samples.ratings, "user_id", user_ids)
    _resolve(samples.ratings, "product_id", product_ids)
    if samples.ratings:
        session.execute(insert(Rating), samples.ratings)

    _resolve(samples.orders, "user_id", user_ids)
    order_ids = _put(Order, samples.orders, session)
    items = [item for its_items in samples.items for item in its_items]
    _resolve(items, "product_id", product_ids)
    _resolve(items, "vendor_id", vendor_ids)
    items = [
        dict(item, order_id=order_ids[at])
        for at, its_items in enumerate(samples.items)
        for item in its_items
    ]
    if items:
        session.execute(insert(OrderItem), items)
    return Ids(user_ids[: len(samples.new_users)], vendor_ids, product_ids)


def _put(
    model: type[User | Vendor | Product | Order], rows: Sequence[Row], session: Session
) -> list[int]:
    """inserts the rows and returns the id each one got, in their order."""
    if not rows:
        return []
    return list(session.scalars(insert(model).returning(model.id), rows).all())


def _resolve(rows: Sequence[Row], column: str, ids: Sequence[int]) -> None:
    """swaps what each row holds in `column` — the place of a row in its list — for the id that row got."""
    for row in rows:
        row[column] = ids[row[column]]


def seed(count: int, session: Session, *, wipe: bool = True) -> dict[str, list[int]]:
    """generates `count` samples, after deleting what is in the database with `wipe`.

    without it the new rows go in next to what is there. the accounts the locust file logs in
    with are signed up when they are missing. while the samples go in, ids are picked out to be
    saved: the returned dict holds, for each `LOCUST_*_IDS` variable, the ones that were picked.
    """
    if wipe:
        print("clearing the database", flush=True)
        clear(session)
    else:
        print("keeping what is in the database", flush=True)
    places = locations(session)
    account(config.LOCUST_LOGIN_PHONE, config.LOCUST_LOGIN_PASSWORD, session)
    merchant = account(config.LOCUST_VENDOR_PHONE, config.LOCUST_VENDOR_PASSWORD, session)
    password_hash = ph.hash(config.LOCUST_LOGIN_PASSWORD or PASSWORD)
    taken = set(session.scalars(select(User.phone_number)))

    saved: dict[str, list[int]] = {name: [] for name in ID_VARIABLES}
    for start in range(0, count, BATCH):
        # the shops of the vendor owner come with the first batch
        merchant_row: Row | None = None
        if start == 0 and merchant is not None:
            balance = session.execute(select(User.balance).where(User.id == merchant)).scalar_one()
            merchant_row = {"id": merchant, "balance": balance}
        made = samples(min(BATCH, count - start), password_hash, taken, places, merchant=merchant_row)
        ids = write(made, session)
        taken.update(user["phone_number"] for user in made.new_users)
        for name, values in zip(ID_VARIABLES, (ids.users, ids.vendors, ids.products), strict=True):
            saved[name].extend(values)
        print(f"[ {start + len(made.new_users)} samples are in the database ]", flush=True)
    return {name: keep(values, count) for name, values in saved.items()}


# [---- command line ----]
def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    count = args.count if args.count is not None else _ask_count()
    wipe = _ask_wipe()

    print(f"[ generating {count} samples ]", flush=True)
    with SessionMaker.begin() as session:
        saved = seed(count, session, wipe=wipe)
    # the rows went in behind the services, which are the ones that tell the cache of a change:
    # what was kept may show what is no longer there, or not show what was added
    cache_service.flush()
    file = save_ids(saved)

    picked = ", ".join(f"{len(ids)} {name}" for name, ids in saved.items())
    print(f"[ {count} samples are in the database ]")
    print(f"[ saved for the locust file: {picked}, in {file} ]")


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fake",
        description="fills the database with fake users, vendors, products, ratings and orders.",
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
