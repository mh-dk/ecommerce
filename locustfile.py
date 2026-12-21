"""Load-test scenarios for the ecommerce API.

run (web ui):
    uv run --group load-test locust -f locustfile.py --host http://127.0.0.1:8000

run (headless):
    uv run --group load-test locust -f locustfile.py --host http://127.0.0.1:8000 --headless -u 50 -r 5 -t 5m

`fake` gets a database ready for a run and writes into the `.env` file what this file starts from:

    uv run --group load-test fake 100000

who is on the site
------------------
visitors (weight 3) have no account and read the public pages. buyers (weight 2) each have an
account of their own and shop with it: browse, cart, checkout, orders, wallet, and now and then
a shop of their own. vendors have the vendor account and work the queues of its shops, confirming
or turning slices down. an admin
watches the numbers of the whole platform. there are always that many vendors and admins,
whatever the number of users, and they are spawned first; with fewer users than that, locust
leaves some of them out.

ids and words
-------------
the products, vendors and users to hit are drawn from pools that start with `LOCUST_*_IDS` and
grow with whatever a visitor or a buyer reads in a listing, so a run works with nothing
configured and keeps moving off the first pages. the words of the titles read are kept too, to
search for something that is there.

what is bound to happen while doing business — a product sold out, an order that is already
gone, a slice a colleague got to first — is marked as a success, so the failure count stays a
signal about the server. `POST /products/` is left out: it cannot insert a row while it never
sets `images_folder`.

configuration (environment variables; the `.env` file is read as well):
    LOCUST_HOST              base url of the api                  (default http://127.0.0.1:8000)
    LOCUST_REQUEST_TIMEOUT   per request timeout, seconds         (default 10)
    LOCUST_SEED_CREDIT       credit a buyer is given on start and deposits now and then. the prices
                             `fake` gives run into the hundred billions
                             (default 10000000000000, 0 leaves the wallet alone)
    LOCUST_TEST_PASSWORD     password of the accounts the personas sign up
                             (default "Locust-Load-Test-Password!")
    LOCUST_LOGIN_PHONE       with LOCUST_LOGIN_PASSWORD, the one account every buyer is: all of them
    LOCUST_LOGIN_PASSWORD    share its cart and wallet. with these unset, every buyer signs an
                             account of its own up, the same one on every run
    LOCUST_VENDOR_PHONE      with LOCUST_VENDOR_PASSWORD, the vendor owner the vendors work for. it
    LOCUST_VENDOR_PASSWORD   runs no shop until `fake` gives it some. with these unset, no vendor
                             is spawned
    LOCUST_USER_IDS          comma separated ids of users, vendors and products for the public pages,
    LOCUST_VENDOR_IDS        which `fake` writes. whatever a listing tells is added to them while
    LOCUST_PRODUCT_IDS       the run goes on
"""

import logging
import os
import random
import re
from collections import deque
from collections.abc import Iterable, Sequence
from itertools import count
from typing import Any

from dotenv import load_dotenv
from locust import HttpUser, between, task
from locust.clients import ResponseContextManager

load_dotenv(override=True)

logger = logging.getLogger(__name__)

HOST = os.getenv("LOCUST_HOST", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = float(os.getenv("LOCUST_REQUEST_TIMEOUT", "10"))
SEED_CREDIT = int(os.getenv("LOCUST_SEED_CREDIT", "10000000000000"))
TEST_PASSWORD = os.getenv("LOCUST_TEST_PASSWORD", "Locust-Load-Test-Password!")
VENDOR_PHONE = os.getenv("LOCUST_VENDOR_PHONE", "")
VENDOR_PASSWORD = os.getenv("LOCUST_VENDOR_PASSWORD", "")

# how many vendors and how many admins a run has, whatever the number of users
VENDOR_USERS = 2
ADMIN_USERS = 1
# how often a buyer reaches for what the shops of the vendors sell, against anything else
SHOP_SHARE = 0.3
# the orders a buyer keeps track of at the most
REMEMBERED_ORDERS = 50

PAGE_SIZES = (10, 20, 20, 20, 50)
# which page is read: mostly one of the first, now and then one from further back
PAGES = (0, 0, 0, 0, 1, 1, 2, 5, 25)
DIRECTIONS = ("asc", "desc")
PRODUCT_SORTS = ("most_relatable", "cheapest", "most_expensive", "rating")
VENDOR_SORTS = ("most_relatable", "rating")
RATES = (1, 2, 3, 4, 5)
LIMITS = (10, 25, 50, 100)
VENDOR_REASONS = ("out of stock", "cannot ship to this address", "damaged item")
# a request that ends like this is no failure: the record is gone, or somebody else got ahead
GONE = (404, 409)
# a cart that cannot take a product: sold out, or the shopper's own
NOT_IN_THE_CART = (403, 404)
# a checkout that cannot go through: the cart is empty, the wallet or the stock is short
NO_ORDER = (400, 403, 409)

PLACEHOLDER = re.compile(r"\{(\w+)\}")
ACCOUNTS = count(1)


class Pool[T]:
    """things every user of a run shares, to draw one of them at random.

    seeded from a `LOCUST_*_IDS` variable, grown by whatever task reads a listing, and drawn from
    by every task that needs something to hit.
    """

    def __init__(self) -> None:
        self._things: set[T] = set()
        self._line: list[T] = []  # the same things, in a line to draw from in constant time

    def add(self, things: Iterable[T]) -> None:
        for thing in things:
            if thing not in self._things:
                self._things.add(thing)
                self._line.append(thing)

    def random(self) -> T | None:
        return random.choice(self._line) if self._line else None

    def __bool__(self) -> bool:
        return bool(self._line)


def _ids(variable: str) -> list[int]:
    """the ids a `LOCUST_*_IDS` variable holds."""
    return [int(item) for item in os.getenv(variable, "").replace(",", " ").split()]


def _id_pool(variable: str) -> Pool[int]:
    """a pool of the ids a `LOCUST_*_IDS` variable holds."""
    pool: Pool[int] = Pool()
    pool.add(_ids(variable))
    return pool


PRODUCTS = _id_pool("LOCUST_PRODUCT_IDS")
VENDORS = _id_pool("LOCUST_VENDOR_IDS")
USERS = _id_pool("LOCUST_USER_IDS")
# what the shops of the vendors sell, kept apart so that the buyers can reach for it on purpose
ON_SALE = Pool[int]()
WORDS = Pool[str]()  # words of the product titles read, to search for something that is there
NAMES = Pool[str]()  # names of the vendors read
PLACES = Pool[tuple[str, str]]()  # where the vendors read are: a city and a province


def _ids_of(records: Iterable[dict[str, Any]], key: str) -> list[int]:
    """what the records hold in `key`, as long as it is an id."""
    return [value for record in records if isinstance(value := record.get(key), int)]


def _json(response: ResponseContextManager) -> Any:
    """the body of a response read as json; none when it is none."""
    try:
        return response.json()
    except ValueError:
        return None


def listed(response: ResponseContextManager) -> list[dict[str, Any]]:
    """the records a listing that came back fine holds, be it a page or a plain list; none otherwise."""
    body = _json(response) if response.ok else None
    if isinstance(body, dict) and isinstance(body.get("p"), dict):
        body = body["p"].get("items")
    return [record for record in body if isinstance(record, dict)] if isinstance(body, list) else []


def _read_products(response: ResponseContextManager) -> None:
    """what a listing of products tells: the ids of the products, of their vendors, and their titles' words."""
    records = listed(response)
    PRODUCTS.add(_ids_of(records, "id"))
    VENDORS.add(_ids_of(records, "vendor_id"))
    WORDS.add(word for record in records for word in str(record.get("title") or "").split())


def _read_vendors(response: ResponseContextManager) -> None:
    """what a listing of vendors tells: the ids of the vendors, of their owners, their names, where they are."""
    records = listed(response)
    VENDORS.add(_ids_of(records, "id"))
    USERS.add(_ids_of(records, "owner_id"))
    NAMES.add(record["name"] for record in records if isinstance(record.get("name"), str))
    PLACES.add(
        (record["city"], record["province"])
        for record in records
        if isinstance(record.get("city"), str) and isinstance(record.get("province"), str)
    )


def _page(**query: Any) -> dict[str, Any]:
    """the query of a listing: a page, and whatever else is asked of it."""
    size = random.choice(PAGE_SIZES)
    return {"p_start": random.choice(PAGES) * size, "p_size": size, **query}


def _head(**query: Any) -> dict[str, Any]:
    """the query of a listing read for what lies on top of it: the first page, as big as it gets, the newest first."""
    return {"p_start": 0, "p_size": max(PAGE_SIZES), "p_sort": "newest", **query}


def _a_product() -> int | None:
    """a product to reach for: now and then one out of the shops the vendors run, so that their queues keep filling."""
    if ON_SALE and random.random() < SHOP_SHARE:
        return ON_SALE.random()
    return PRODUCTS.random()


class Api(HttpUser):
    """what every persona of a run shares: the host, the timeout, and the way a request is made and listed."""

    host = HOST
    abstract = True

    def get(self, route: str, **options: Any) -> ResponseContextManager:
        return self.send("GET", route, **options)

    def post(self, route: str, **options: Any) -> ResponseContextManager:
        return self.send("POST", route, **options)

    def delete(self, route: str, **options: Any) -> ResponseContextManager:
        return self.send("DELETE", route, **options)

    def send(
        self,
        method: str,
        route: str,
        *,
        fine: Sequence[int] = (),
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        **ids: int,
    ) -> ResponseContextManager:
        """sends a request to `route`, with every `{placeholder}` of it taken from `ids`.

        the route with its placeholders in brackets is the name the request is listed under, so
        every id of a route adds up in one line of the report. a status in `fine` is one the
        scenario counts on, and is no failure.
        """
        response = self.client.request(
            method,
            route.format(**ids),
            name=PLACEHOLDER.sub(r"[\1]", f"{method} {route}"),
            json=json,
            params=params,
            timeout=REQUEST_TIMEOUT,
            catch_response=True,
        )
        with response:
            if response.status_code in fine:
                response.success()
        return response


class Account(Api):
    """a persona with an account: it logs in on start and keeps the token on its client.

    the credentials are the class's `phone` and `password`. without any, the persona signs an
    account of its own up.
    """

    abstract = True

    phone: str = ""
    password: str = ""
    token: str | None = None  # once it is logged in
    complained = False

    def on_start(self) -> None:
        if not (self.phone and self.password):
            # nine followed by fourteen digits: as long as a phone number gets, and no line has it
            self.phone = f"9{next(ACCOUNTS):014d}"
            self.password = TEST_PASSWORD
        self.login()

    @task(1)
    def sign_in(self) -> None:
        self.login()

    def login(self) -> bool:
        """logs in, signing the account up when it is not there yet; whether it has a token now."""
        credentials = {"phone": self.phone, "password": self.password}
        response = self.post("/auth/login", json=credentials, fine=(401,))
        if response.status_code == 401:
            # there is no such account yet
            response = self.post(
                "/auth/signup",
                json={
                    "firstname": "Locust",
                    "lastname": type(self).__name__,
                    "phone_number": self.phone,
                    "email": f"{self.phone}@loadtest.invalid",
                    "password": self.password,
                },
                fine=(409,),
            )
        if response.status_code == 409:
            # it was signed up between the two, by another user of the same account
            response = self.post("/auth/login", json=credentials)
        body = _json(response)
        if isinstance(body, dict) and isinstance(body.get("token"), str):
            self.token = body["token"]
            self.client.headers["Authorization"] = f"Bearer {self.token}"
            return True
        if not self.complained:
            self.complained = True
            logger.warning(
                "%s could not log in as %s, its requests will be refused: %s %s",
                type(self).__name__, self.phone, response.status_code, response.text[:200],
            )
        return False


class Visitor(Api):
    """a visitor without an account, wandering the public pages."""

    weight = 3
    wait_time = between(1, 3)

    @task(4)
    def products(self) -> None:
        _read_products(self.get("/products/p", params=_page(
            p_q=WORDS.random(),
            p_sort=random.choice(PRODUCT_SORTS),
            p_sort_dir=random.choice(DIRECTIONS),
        )))

    @task(2)
    def vendors(self) -> None:
        _read_vendors(self.get("/vendors/p", params=_page(
            p_q=NAMES.random(),
            p_sort=random.choice(VENDOR_SORTS),
            p_sort_dir=random.choice(DIRECTIONS),
        )))

    @task(3)
    def product_page(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is not None:
            self.get("/products/page/{product_id}", product_id=product_id)

    @task(2)
    def product(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is not None:
            self.get("/products/{product_id}", product_id=product_id)

    @task(2)
    def vendor_page(self) -> None:
        vendor_id = VENDORS.random()
        if vendor_id is not None:
            self.get("/vendors/page/{vendor_id}", vendor_id=vendor_id)

    @task(2)
    def vendor(self) -> None:
        vendor_id = VENDORS.random()
        if vendor_id is not None:
            self.get("/vendors/{vendor_id}", vendor_id=vendor_id)

    @task(2)
    def what_a_vendor_sells(self) -> None:
        vendor_id = VENDORS.random()
        if vendor_id is not None:
            PRODUCTS.add(_ids_of(listed(self.get("/vendors/{vendor_id}/products", vendor_id=vendor_id)), "id"))

    @task(1)
    def vendors_of_an_owner(self) -> None:
        owner_id = USERS.random()
        if owner_id is not None:
            _read_vendors(self.get("/vendors/owner/{owner_id}", owner_id=owner_id))

    @task(1)
    def user(self) -> None:
        user_id = USERS.random()
        if user_id is not None:
            self.get("/users/{user_id}", user_id=user_id)


class Buyer(Account):
    """a shopper: browses, fills the cart, checks out, and looks after the orders and the wallet."""

    weight = 2
    wait_time = between(1, 5)
    phone = os.getenv("LOCUST_LOGIN_PHONE", "")
    password = os.getenv("LOCUST_LOGIN_PASSWORD", "")

    def on_start(self) -> None:
        # what the shopper believes: the products in the cart, and the orders not decided yet
        self.cart: set[int] = set()
        self.open_orders: deque[int] = deque(maxlen=REMEMBERED_ORDERS)
        super().on_start()
        if SEED_CREDIT > 0:
            self.post("/wallet/deposit", json={"amount": SEED_CREDIT})

    # [---- browsing ----]
    @task(4)
    def products(self) -> None:
        _read_products(self.get("/products/p", params=_page(
            p_q=WORDS.random(),
            p_sort=random.choice(PRODUCT_SORTS),
            p_sort_dir=random.choice(DIRECTIONS),
        )))

    @task(2)
    def product_page(self) -> None:
        product_id = _a_product()
        if product_id is not None:
            self.get("/products/page/{product_id}", product_id=product_id)

    @task(1)
    def vendor_page(self) -> None:
        vendor_id = VENDORS.random()
        if vendor_id is not None:
            self.get("/vendors/page/{vendor_id}", vendor_id=vendor_id)

    # [---- cart ----]
    @task(4)
    def add_to_cart(self) -> None:
        product_id = _a_product()
        if product_id is not None and self.post(
            "/cart/{product_id}", product_id=product_id, fine=NOT_IN_THE_CART
        ).ok:
            self.cart.add(product_id)

    @task(2)
    def the_cart(self) -> None:
        self.get("/cart/")

    @task(1)
    def cart_count(self) -> None:
        self.get("/cart/count")

    @task(1)
    def one_in_the_cart(self) -> None:
        """how many of a product in the cart there are."""
        if self.cart:
            self.get("/cart/{product_id}", product_id=next(iter(self.cart)))

    @task(1)
    def remove_from_cart(self) -> None:
        if self.cart:
            self.delete("/cart/{product_id}", product_id=self.cart.pop(), fine=GONE)

    @task(1)
    def clear_cart(self) -> None:
        """empties the cart, all of it or of one product."""
        if self.cart and random.random() < 0.5:
            self.delete("/cart/?product_id={product_id}", product_id=self.cart.pop())
        else:
            self.delete("/cart/")
            self.cart.clear()

    # [---- orders ----]
    @task(2)
    def checkout(self) -> None:
        if not self.cart:
            return
        response = self.post("/orders/checkout", fine=NO_ORDER)
        if response.ok:
            self.cart.clear()
            order = _json(response)
            if isinstance(order, dict) and isinstance(order.get("id"), int):
                self.open_orders.append(order["id"])

    @task(2)
    def orders(self) -> None:
        """the shopper's orders, now and then looked through for a word of a title read."""
        query = _page(p_q=WORDS.random()) if WORDS and random.random() < 0.5 else _page()
        for order in listed(self.get("/orders/p", params=query)):
            if order.get("status") != "pending" or not isinstance(order_id := order.get("id"), int):
                continue
            if order_id not in self.open_orders:
                self.open_orders.append(order_id)

    @task(1)
    def order(self) -> None:
        if self.open_orders:
            order_id = random.choice(self.open_orders)
            gone = self.get("/orders/{order_id}", order_id=order_id, fine=GONE).status_code == 404
            if gone:
                self.open_orders.remove(order_id)

    @task(1)
    def cancel_order(self) -> None:
        if self.open_orders:
            self.post("/orders/{order_id}/cancel", order_id=self.open_orders.pop(), fine=GONE)

    # [---- account and wallet ----]
    @task(1)
    def profile(self) -> None:
        self.get("/users/me")

    @task(1)
    def balance(self) -> None:
        self.get("/users/me/balance")

    @task(1)
    def vendors(self) -> None:
        """the shops the shopper runs, if any."""
        _read_vendors(self.get("/vendors/owner/me"))

    @task(1)
    def open_a_shop(self) -> None:
        """a shopper turns vendor: it opens a shop where a shop it read of is, at the most one per account."""
        if listed(self.get("/vendors/owner/me")):
            return
        place = PLACES.random()
        if place is not None:
            city, province = place
            shop = _json(self.post(
                "/vendors/",
                json={"name": f"Locust shop {self.phone[-6:]}", "city": city, "province": province},
            ))
            VENDORS.add(_ids_of([shop], "id"))

    @task(1)
    def rate(self) -> None:
        product_id = _a_product()
        if product_id is not None:
            self.post(
                "/rating/{product_id}", product_id=product_id, params={"rate": random.choice(RATES)}, fine=GONE
            )

    @task(1)
    def wallet(self) -> None:
        self.get("/wallet/")

    @task(1)
    def wallet_amount(self) -> None:
        self.get("/wallet/amount")

    @task(1)
    def deposit(self) -> None:
        if SEED_CREDIT > 0:
            self.post("/wallet/deposit", json={"amount": SEED_CREDIT})

    @task(1)
    def withdraw(self) -> None:
        self.post("/wallet/withdraw", json={"amount": random.randint(1, 1000)}, fine=(403,))


class Vendor(Account):
    """a vendor owner at work in their shops: what is for sale, the queue, confirming or turning slices down."""

    fixed_count = VENDOR_USERS if VENDOR_PHONE and VENDOR_PASSWORD else 0
    wait_time = between(2, 6)
    phone = VENDOR_PHONE
    password = VENDOR_PASSWORD

    def on_start(self) -> None:
        self.shops: list[int] = []  # the ids of the vendors this owner runs
        self.queue: dict[int, int] = {}  # the order behind every slice waiting, with the shop it was ordered from
        super().on_start()
        # with nothing to sell or to work on, the whole persona would idle until its tasks find them
        if self.token:
            self.find_shops()
            for shop_id in self.shops:
                self.put_up_for_sale(shop_id)

    @task(1)
    def find_shops(self) -> None:
        """the shops this owner runs; `fake` gives the account its shops."""
        self.shops = _ids_of(listed(self.get("/vendors/owner/me")), "id")
        if not self.shops and not self.complained:
            self.complained = True
            logger.warning(
                "the vendor account %s runs no shop, so the vendors have nothing to do: "
                "`fake` gives it its shops when its phone and password are set",
                self.phone,
            )

    @task(2)
    def catalog(self) -> None:
        """what a shop sells, put up for the buyers to reach for."""
        if self.shops:
            self.put_up_for_sale(random.choice(self.shops))

    def put_up_for_sale(self, shop_id: int) -> None:
        """what a shop sells, put up for the buyers to reach for."""
        ids = _ids_of(listed(self.get("/vendors/{vendor_id}/products", vendor_id=shop_id)), "id")
        ON_SALE.add(ids)
        PRODUCTS.add(ids)

    @task(4)
    def the_queue(self) -> None:
        if not self.shops:
            return
        shop_id = random.choice(self.shops)
        # what lies on top is what came in last, and so what waits: a search or a page from
        # further back would only show work that is done
        response = self.get("/orders/vendor/{vendor_id}/p", vendor_id=shop_id, params=_head(), fine=GONE)
        for order in listed(response):
            if not isinstance(order.get("id"), int):
                continue
            if order.get("status") == "pending":
                self.queue[order["id"]] = shop_id
            else:
                self.queue.pop(order["id"], None)

    @task(2)
    def slice(self) -> None:
        if not self.queue:
            return
        order_id, shop_id = random.choice(list(self.queue.items()))
        response = self.get("/orders/vendor/{vendor_id}/{order_id}", vendor_id=shop_id, order_id=order_id, fine=GONE)
        if response.status_code == 404:
            self.queue.pop(order_id, None)

    @task(3)
    def confirm(self) -> None:
        self.decide("confirm")

    @task(1)
    def turn_down(self) -> None:
        self.decide("cancel", random.choice(VENDOR_REASONS))

    @task(1)
    def stats(self) -> None:
        if self.shops:
            shop_id = random.choice(self.shops)
            self.get("/stats/vendor/{vendor_id}", vendor_id=shop_id, params={"limit": random.choice(LIMITS)}, fine=GONE)

    def decide(self, what: str, reason: str | None = None) -> None:
        """moves a slice that is waiting in the queue on to `what`, and puts it back when the server did not take it."""
        if not self.queue:
            return
        order_id, shop_id = self.queue.popitem()
        response = self.post(
            f"/orders/vendor/{{vendor_id}}/{{order_id}}/{what}",
            vendor_id=shop_id,
            order_id=order_id,
            json={"reason": reason} if reason else None,
            fine=GONE,
        )
        if not (response.ok or response.status_code in GONE):
            self.queue[order_id] = shop_id


class Admin(Account):
    """whoever keeps an eye on the numbers of the whole platform."""

    fixed_count = ADMIN_USERS
    wait_time = between(5, 15)

    @task
    def platform(self) -> None:
        self.get("/stats/platform", params={"limit": random.choice(LIMITS)})
