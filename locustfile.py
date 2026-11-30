import os
import random
import uuid

from dotenv import load_dotenv
from locust import HttpUser, between, task


load_dotenv(override=True)


HOST = os.getenv("LOCUST_HOST", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = float(os.getenv("LOCUST_REQUEST_TIMEOUT", "10"))


def csv_ids(name: str) -> list[int]:
    value = os.getenv(name, "")
    return [int(item.strip()) for item in value.split(",") if item.strip()]


def bearer_headers(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


class AnonymousBrowseUser(HttpUser):
    host = HOST
    wait_time = between(1, 3)
    weight = 3

    def on_start(self) -> None:
        self.user_ids = csv_ids("LOCUST_USER_IDS")
        self.vendor_ids = csv_ids("LOCUST_VENDOR_IDS")
        self.product_ids = csv_ids("LOCUST_PRODUCT_IDS")

    @task(4)
    def browse_product_pagination(self) -> None:
        self.client.get(
            "/products/p",
            params={
                "p_start": 0,
                "p_size": 20,
                "p_sort": "rating",
                "p_sort_dir": "desc",
            },
            name="GET /products/p",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def browse_vendor_pagination(self) -> None:
        self.client.get(
            "/vendors/p",
            params={
                "p_start": 0,
                "p_size": 20,
                "p_sort": "rating",
                "p_sort_dir": "desc",
            },
            name="GET /vendors/p",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def browse_product(self) -> None:
        if not self.product_ids:
            return

        product_id = random.choice(self.product_ids)
        self.client.get(
            f"/products/{product_id}",
            name="GET /products/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def browse_product_page(self) -> None:
        if not self.product_ids:
            return

        product_id = random.choice(self.product_ids)
        self.client.get(
            f"/products/page/{product_id}",
            name="GET /products/page/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def browse_vendor(self) -> None:
        if not self.vendor_ids:
            return

        vendor_id = random.choice(self.vendor_ids)
        self.client.get(
            f"/vendors/{vendor_id}",
            name="GET /vendors/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def browse_vendor_page(self) -> None:
        if not self.vendor_ids:
            return

        vendor_id = random.choice(self.vendor_ids)
        self.client.get(
            f"/vendors/page/{vendor_id}",
            name="GET /vendors/page/[id]",
            timeout=REQUEST_TIMEOUT,
        )

    @task(2)
    def browse_vendor_products(self) -> None:
        if not self.vendor_ids:
            return

        vendor_id = random.choice(self.vendor_ids)
        self.client.get(
            f"/vendors/{vendor_id}/products",
            name="GET /vendors/[id]/products",
            timeout=REQUEST_TIMEOUT,
        )

    @task(1)
    def browse_user(self) -> None:
        if not self.user_ids:
            return

        user_id = random.choice(self.user_ids)
        self.client.get(
            f"/users/{user_id}",
            name="GET /users/[id]",
            timeout=REQUEST_TIMEOUT,
        )


class AuthenticatedAccountUser(HttpUser):
    host = HOST
    wait_time = between(1, 5)
    weight = 2

    def on_start(self) -> None:
        self.token: str | None = None
        self.headers: dict[str, str] = {}
        self.product_ids = csv_ids("LOCUST_PRODUCT_IDS")

        login_phone = os.getenv("LOCUST_LOGIN_PHONE")
        login_password = os.getenv("LOCUST_LOGIN_PASSWORD")

        if login_phone and login_password:
            response = self.client.post(
                "/auth/login",
                json={"phone": login_phone, "password": login_password},
                name="POST /auth/login",
                timeout=REQUEST_TIMEOUT,
            )
        else:
            phone_number = "9" + uuid.uuid4().hex[:14]
            password = os.getenv(
                "LOCUST_TEST_PASSWORD",
                "Locust-Load-Test-Password!",
            )
            response = self.client.post(
                "/auth/signup",
                json={
                    "firstname": "Locust",
                    "lastname": "User",
                    "phone_number": phone_number,
                    "email": f"{phone_number}@loadtest.invalid",
                    "password": password,
                },
                name="POST /auth/signup",
                timeout=REQUEST_TIMEOUT,
            )

        if not response.ok:
            return

        try:
            body = response.json()
            self.token = body.get("token")
        except (ValueError, AttributeError):
            return

        self.headers = bearer_headers(self.token)

    @task(5)
    def view_profile(self) -> None:
        if not self.token:
            return

        self.client.get(
            "/users/me",
            headers=self.headers,
            name="GET /users/me",
            timeout=REQUEST_TIMEOUT,
        )

    @task(3)
    def view_balance(self) -> None:
        if not self.token:
            return

        self.client.get(
            "/users/me/balance",
            headers=self.headers,
            name="GET /users/me/balance",
            timeout=REQUEST_TIMEOUT,
        )

    @task(2)
    def view_owned_vendors(self) -> None:
        if not self.token:
            return

        self.client.get(
            "/vendors/owner/me",
            headers=self.headers,
            name="GET /vendors/owner/me",
            timeout=REQUEST_TIMEOUT,
        )

    @task(2)
    def rate_product(self) -> None:
        if not self.token or not self.product_ids:
            return

        product_id = random.choice(self.product_ids)
        self.client.post(
            f"/rating/{product_id}",
            params={"rate": random.randint(1, 5)},
            headers=self.headers,
            name="POST /rating/[product_id]",
            timeout=REQUEST_TIMEOUT,
        )
