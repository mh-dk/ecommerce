"""Load-test scenarios for the ecommerce API.

Run (web ui):
    uv run locust -f locustfile.py --host http://127.0.0.1:8000

Run (headless):
    uv run locust -f locustfile.py --host http://127.0.0.1:8000 --headless -u 50 -r 5 -t 5m

Configuration (environment variables):
    LOCUST_HOST              base url of the api                  (default http://127.0.0.1:8000)
    LOCUST_REQUEST_TIMEOUT   per request timeout, seconds         (default 10)
    LOCUST_LOGIN_PHONE       phone of the shared buyer account; it is created on first use when
                             missing, and buyers fall back to throwaway signups when it is unset
    LOCUST_LOGIN_PASSWORD    the buyer account's password
    LOCUST_VENDOR_PHONE      phone of the vendor-owner account; also created on first use when
                             missing (but it owns no vendors until you create some for it),
                             and the vendor scenarios idle when it is unset
    LOCUST_VENDOR_PASSWORD   the vendor account's password
    LOCUST_TEST_PASSWORD     password used for throwaway signups  (default "Locust-Load-Test-Password!")
    LOCUST_SEED_CREDIT       credit deposited once per buyer so checkouts can succeed
                             (default 10000000, 0 disables)
    LOCUST_USER_IDS          comma separated user ids
    LOCUST_VENDOR_IDS        comma separated vendor ids
    LOCUST_PRODUCT_IDS       comma separated product ids

ids missing from the environment are discovered at runtime: the pagination
tasks feed every id they see into shared pools, so the file works with no
configuration at all and still exercises real records.

expected business outcomes (empty cart, insufficient stock, a slice already
confirmed by someone else, ...) are marked as successes, so the failure count
stays a signal about the server, not about how the scenario plays out.
"""

import logging
import os
import random
import uuid
from collections.abc import Iterable

from dotenv import load_dotenv
from locust import HttpUser, between, task

load_dotenv(override=True)

logger = logging.getLogger(__name__)


HOST = os.getenv("LOCUST_HOST", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = float(os.getenv("LOCUST_REQUEST_TIMEOUT", "10"))
SEED_CREDIT = int(os.getenv("LOCUST_SEED_CREDIT", "10000000"))
TEST_PASSWORD = os.getenv("LOCUST_TEST_PASSWORD", "Locust-Load-Test-Password!")

PAGE_SIZE = 20
SEARCH_TERMS = ["phone", "laptop", "watch", "shoes", "camera", "book"]
PRODUCT_SORTS = ["most_relatable", "cheapest", "most_expensive", "rating"]
VENDOR_SORTS = ["most_relatable", "rating"]
CANCEL_REASONS = ["out of stock", "cannot ship to this address", "damaged item"]


# [---- shared id pools ----]
class IdPool:
    """entity ids shared by every user of a run.

    seeded from a LOCUST_*_IDS env var, grown by whatever task reads a
    pagination response, and drawn from by every task that needs a record to hit.
    """

    def __init__(self, env_name: str) -> None:
        self._ids: set[int] = set()
        value = os.getenv(env_name, "")
        for item in value.split(","):
            if item.strip():
                self._ids.add(int(item))

    def add(self, ids: Iterable[int]) -> None:
        self._ids.update(ids)

    def random(self) -> int | None:
        return random.choice(tuple(self._ids)) if self._ids else None

    def __bool__(self) -> bool:
        return bool(self._ids)


PRODUCTS = IdPool("LOCUST_PRODUCT_IDS")
VENDORS = IdPool("LOCUST_VENDOR_IDS")
USERS = IdPool("LOCUST_USER_IDS")


# [---- helpers ----]
def json_body(response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def bearer_headers(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def page_start() -> int:
    """most visitors stop at the first pages of a listing."""
    return random.choice([0, 0, 0, PAGE_SIZE, PAGE_SIZE, 2 * PAGE_SIZE])


def harvest_products(body: dict) -> None:
    """feeds ids out of a products pagination body into the shared pools."""
    items = body.get("p", {}).get("items", [])
    PRODUCTS.add(item["id"] for item in items)
    VENDORS.add(item["vendor_id"] for item in items)


def harvest_vendors(body: dict) -> None:
    """feeds ids out of a vendors pagination body into the shared pools."""
    items = body.get("p", {}).get("items", [])
    VENDORS.add(item["id"] for item in items)
    USERS.add(item["owner_id"] for item in items)


class AuthenticatedUser(HttpUser):
    """base for every user that needs a token."""

    abstract = True

    token: str | None = None
    headers: dict[str, str] = {}  # noqa: RUF012 — per-user state, reset by authenticate()

    def authenticate(
        self,
        phone_env: str,
        password_env: str,
        *,
        signup_fallback: bool,
    ) -> None:
        """logs in with the configured credentials, creating the account on first use.

        a login only fails while the account is still missing, and the signup
        that creates it returns the token directly. without configured
        credentials, `signup_fallback` decides between signing a throwaway
        account up and idling with no token.
        """
        phone = os.getenv(phone_env)
        password = os.getenv(password_env)

        if phone and password:
            response = self._login(phone, password)
            if not response.ok:
                # the account is not in the database yet: create it with the configured password
                response = self._signup(phone, password)
                if not response.ok:
                    # 409: a concurrently spawning user just created it; log in as usual
                    response = self._login(phone, password)
        elif signup_fallback:
            phone = "9" + uuid.uuid4().hex[:14]
            response = self._signup(phone, TEST_PASSWORD)
        else:
            return

        if response.ok:
            self.token = json_body(response).get("token")
            self.headers = bearer_headers(self.token)
        else:
            logger.warning(
                "authentication for %s failed; its tasks will idle",
                type(self).__name__,
            )

    def _login(self, phone: str, password: str):
        return self.client.post(
            "/auth/login",
            json={"phone": phone, "password": password},
            name="POST /auth/login",
            timeout=REQUEST_TIMEOUT,
        )

    def _signup(self, phone: str, password: str):
        return self.client.post(
            "/auth/signup",
            json={
                "firstname": "Locust",
                "lastname": "User",
                "phone_number": phone,
                "email": f"{phone}@loadtest.invalid",
                "password": password,
            },
            name="POST /auth/signup",
            timeout=REQUEST_TIMEOUT,
        )


class AnonymousBrowser(HttpUser):
    """a visitor without an account, wandering the public pages."""

    host = HOST
    wait_time = between(1, 3)
    weight = 3

    @task(4)
    def browse_products(self) -> None:
        response = self.client.get(
            "/products/p",
            params={
                "p_start": page_start(),
                "p_size": PAGE_SIZE,
                "p_q": random.choice(SEARCH_TERMS) if random.random() < 0.3 else None,
                "p_sort": random.choice(PRODUCT_SORTS),
                "p_sort_dir": random.choice(["asc", "desc"]),
            },
            name="GET /products/p",
            timeout=REQUEST_TIMEOUT,
        )
        if response.ok:
            harvest_products(json_body(response))

    @task(3)
    def browse_vendors(self) -> None:
        response = self.client.get(
            "/vendors/p",
            params={
                "p_start": page_start(),
                "p_size": PAGE_SIZE,
                "p_sort": random.choice(VENDOR_SORTS),
                "p_sort_dir": random.choice(["asc", "desc"]),
            },
            name="GET /vendors/p",
            timeout=REQUEST_TIMEOUT,
        )
        if response.ok:
            harvest_vendors(json_body(response))

    @task(3)
    def view_product(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is None:
            return
        self.client.get(
            f"/products/{product_id}",
            name="GET /products/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def view_product_page(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is None:
            return
        self.client.get(
            f"/products/page/{product_id}",
            name="GET /products/page/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def view_vendor(self) -> None:
        vendor_id = VENDORS.random()
        if vendor_id is None:
            return
        self.client.get(
            f"/vendors/{vendor_id}",
            name="GET /vendors/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def view_vendor_page(self) -> None:
        vendor_id = VENDORS.random()
        if vendor_id is None:
            return
        self.client.get(
            f"/vendors/page/{vendor_id}",
            name="GET /vendors/page/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(2)
    def view_vendor_products(self) -> None:
        vendor_id = VENDORS.random()
        if vendor_id is None:
            return
        response = self.client.get(
            f"/vendors/{vendor_id}/products",
            name="GET /vendors/[id]/products",
            timeout=REQUEST_TIMEOUT,
        )
        if response.ok:
            body = response.json()
            if isinstance(body, list):
                PRODUCTS.add(item["id"] for item in body if isinstance(item, dict))

    @task(1)
    def view_vendors_of_owner(self) -> None:
        owner_id = USERS.random()
        if owner_id is None:
            return
        self.client.get(
            f"/vendors/owner/{owner_id}",
            name="GET /vendors/owner/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def view_user(self) -> None:
        user_id = USERS.random()
        if user_id is None:
            return
        self.client.get(
            f"/users/{user_id}",
            name="GET /users/[id]",
            timeout=REQUEST_TIMEOUT,
        )


class Buyer(AuthenticatedUser):
    """the shopping journey: browse, fill the cart, checkout, watch the order."""

    host = HOST
    wait_time = between(1, 5)
    weight = 2

    # orders of this user that are still pending, so view/cancel hit real rows
    open_orders: list[int]

    def on_start(self) -> None:
        self.open_orders = []
        self.authenticate(
            "LOCUST_LOGIN_PHONE",
            "LOCUST_LOGIN_PASSWORD",
            signup_fallback=True,
        )
        if self.token and SEED_CREDIT > 0:
            self.client.post(
                "/wallet/deposit",
                json={"amount": SEED_CREDIT},
                headers=self.headers,
                name="POST /wallet/deposit",
                timeout=REQUEST_TIMEOUT,
            )

    # [---- browsing ----]
    @task(4)
    def browse_products(self) -> None:
        response = self.client.get(
            "/products/p",
            params={
                "p_start": page_start(),
                "p_size": PAGE_SIZE,
                "p_q": random.choice(SEARCH_TERMS) if random.random() < 0.3 else None,
                "p_sort": random.choice(PRODUCT_SORTS),
                "p_sort_dir": random.choice(["asc", "desc"]),
            },
            name="GET /products/p",
            timeout=REQUEST_TIMEOUT,
        )
        if response.ok:
            harvest_products(json_body(response))

    @task(3)
    def view_product_page(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is None:
            return
        self.client.get(
            f"/products/page/{product_id}",
            name="GET /products/page/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    # [---- cart ----]
    @task(4)
    def add_to_cart(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is None:
            return
        with self.client.post(
            f"/cart/{product_id}",
            headers=self.headers,
            name="POST /cart/[product_id]",
            timeout=REQUEST_TIMEOUT,
            catch_response=True,
        ) as response:
            # sold out is a normal thing to hit while shopping
            if response.status_code == 403:
                response.success()

    @task(2)
    def view_cart(self) -> None:
        self.client.get(
            "/cart/",
            headers=self.headers,
            name="GET /cart/",
            timeout=REQUEST_TIMEOUT,
        )

    @task(2)
    def cart_count(self) -> None:
        self.client.get(
            "/cart/count",
            headers=self.headers,
            name="GET /cart/count",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def product_count_in_cart(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is None:
            return
        self.client.get(
            f"/cart/{product_id}",
            headers=self.headers,
            name="GET /cart/[product_id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def remove_from_cart(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is None:
            return
        self.client.delete(
            f"/cart/{product_id}",
            headers=self.headers,
            name="DELETE /cart/[product_id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def clear_cart(self) -> None:
        self.client.delete(
            "/cart/",
            headers=self.headers,
            name="DELETE /cart/",
            timeout=REQUEST_TIMEOUT,
        )

    # [---- checkout and orders ----]
    @task(2)
    def checkout(self) -> None:
        with self.client.post(
            "/orders/checkout",
            headers=self.headers,
            name="POST /orders/checkout",
            timeout=REQUEST_TIMEOUT,
            catch_response=True,
        ) as response:
            if not response.ok:
                # empty cart, no credit, no stock: normal outcomes while shopping
                if response.status_code in (400, 403, 409):
                    response.success()
                return
            order_id = json_body(response).get("id")
            if order_id and order_id not in self.open_orders:
                self.open_orders.append(order_id)

    @task(2)
    def view_my_orders(self) -> None:
        response = self.client.get(
            "/orders/p",
            params={
                "p_start": page_start(),
                "p_size": PAGE_SIZE,
                "p_sort": "newest",
                "p_sort_dir": "desc",
            },
            headers=self.headers,
            name="GET /orders/p",
            timeout=REQUEST_TIMEOUT,
        )
        if not response.ok:
            return
        items = json_body(response).get("p", {}).get("items", [])
        for item in items:
            if item.get("status") == "pending" and item["id"] not in self.open_orders:
                self.open_orders.append(item["id"])

    @task(2)
    def view_order(self) -> None:
        if not self.open_orders:
            return
        order_id = random.choice(self.open_orders)
        with self.client.get(
            f"/orders/{order_id}",
            headers=self.headers,
            name="GET /orders/[id]",
            timeout=REQUEST_TIMEOUT,
            catch_response=True,
        ) as response:
            if response.status_code == 404:
                response.success()
                self.open_orders.remove(order_id)

    @task(1)
    def cancel_order(self) -> None:
        if not self.open_orders:
            return
        order_id = random.choice(self.open_orders)
        with self.client.post(
            f"/orders/{order_id}/cancel",
            headers=self.headers,
            name="POST /orders/[id]/cancel",
            timeout=REQUEST_TIMEOUT,
            catch_response=True,
        ) as response:
            self.open_orders.remove(order_id)
            # a vendor already confirmed it: not cancellable anymore, and that is fine
            if response.status_code in (200, 404, 409):
                response.success()

    # [---- account and wallet ----]
    @task(2)
    def view_profile(self) -> None:
        self.client.get(
            "/users/me",
            headers=self.headers,
            name="GET /users/me",
            timeout=REQUEST_TIMEOUT,
        )

    @task(2)
    def view_balance(self) -> None:
        self.client.get(
            "/users/me/balance",
            headers=self.headers,
            name="GET /users/me/balance",
            timeout=REQUEST_TIMEOUT,
        )

    @task(2)
    def rate_product(self) -> None:
        product_id = PRODUCTS.random()
        if product_id is None:
            return
        self.client.post(
            f"/rating/{product_id}",
            params={"rate": random.randint(1, 5)},
            headers=self.headers,
            name="POST /rating/[product_id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def view_my_vendors(self) -> None:
        self.client.get(
            "/vendors/owner/me",
            headers=self.headers,
            name="GET /vendors/owner/me",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def wallet_page(self) -> None:
        self.client.get(
            "/wallet/",
            headers=self.headers,
            name="GET /wallet/",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def wallet_amount(self) -> None:
        self.client.get(
            "/wallet/amount",
            headers=self.headers,
            name="GET /wallet/amount",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def withdraw(self) -> None:
        self.client.post(
            "/wallet/withdraw",
            json={"amount": random.randint(500, 5000)},
            headers=self.headers,
            name="POST /wallet/withdraw",
            timeout=REQUEST_TIMEOUT,
        )


class VendorManager(AuthenticatedUser):
    """a vendor owner working their queue: lists incoming slices, confirms or cancels them."""

    host = HOST
    wait_time = between(2, 6)
    weight = 1

    # vendor ids this user owns; empty without LOCUST_VENDOR_* credentials
    vendor_ids: list[int]
    # order id -> vendor id, for slices still pending a decision
    pending: dict[int, int]

    def on_start(self) -> None:
        self.vendor_ids = []
        self.pending = {}
        self.authenticate(
            "LOCUST_VENDOR_PHONE",
            "LOCUST_VENDOR_PASSWORD",
            signup_fallback=False,
        )
        if not self.token:
            return
        response = self.client.get(
            "/vendors/owner/me",
            headers=self.headers,
            name="GET /vendors/owner/me",
            timeout=REQUEST_TIMEOUT,
        )
        if response.ok:
            body = response.json()
            if isinstance(body, list):
                self.vendor_ids = [vendor["id"] for vendor in body if isinstance(vendor, dict)]

    @task(4)
    def list_vendor_orders(self) -> None:
        if not self.vendor_ids:
            return
        vendor_id = random.choice(self.vendor_ids)
        response = self.client.get(
            f"/orders/vendor/{vendor_id}/p",
            params={
                "p_start": page_start(),
                "p_size": PAGE_SIZE,
                "p_q": random.choice(SEARCH_TERMS) if random.random() < 0.3 else None,
                "p_sort": "newest",
                "p_sort_dir": "desc",
            },
            headers=self.headers,
            name="GET /orders/vendor/[vendor_id]/p",
            timeout=REQUEST_TIMEOUT,
        )
        if not response.ok:
            return
        items = json_body(response).get("p", {}).get("items", [])
        for item in items:
            if item.get("status") == "pending":
                self.pending[item["id"]] = vendor_id
            else:
                self.pending.pop(item["id"], None)

    @task(2)
    def view_slice(self) -> None:
        if not self.pending:
            return
        order_id = random.choice(list(self.pending))
        vendor_id = self.pending[order_id]
        with self.client.get(
            f"/orders/vendor/{vendor_id}/{order_id}",
            headers=self.headers,
            name="GET /orders/vendor/[vendor_id]/[order_id]",
            timeout=REQUEST_TIMEOUT,
            catch_response=True,
        ) as response:
            if response.status_code == 404:
                response.success()
                self.pending.pop(order_id, None)

    @task(3)
    def confirm_slice(self) -> None:
        if not self.pending:
            return
        order_id = random.choice(list(self.pending))
        vendor_id = self.pending.pop(order_id)
        with self.client.post(
            f"/orders/vendor/{vendor_id}/{order_id}/confirm",
            headers=self.headers,
            name="POST /orders/vendor/[vendor_id]/[order_id]/confirm",
            timeout=REQUEST_TIMEOUT,
            catch_response=True,
        ) as response:
            if response.ok:
                return
            # gone, or another manager already moved it: both fine, stop tracking
            if response.status_code in (404, 409):
                response.success()
            else:
                self.pending[order_id] = vendor_id

    @task(1)
    def cancel_slice(self) -> None:
        if not self.pending:
            return
        order_id = random.choice(list(self.pending))
        vendor_id = self.pending.pop(order_id)
        with self.client.post(
            f"/orders/vendor/{vendor_id}/{order_id}/cancel",
            json={"reason": random.choice(CANCEL_REASONS)},
            headers=self.headers,
            name="POST /orders/vendor/[vendor_id]/[order_id]/cancel",
            timeout=REQUEST_TIMEOUT,
            catch_response=True,
        ) as response:
            if response.ok:
                return
            if response.status_code in (404, 409):
                response.success()
            else:
                self.pending[order_id] = vendor_id
