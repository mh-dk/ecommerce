import os
import random
import uuid

from locust import HttpUser, between, task

from dotenv import load_dotenv
load_dotenv(override=True)


def csv_ids(name: str) -> list[int]:
    value = os.getenv(name, "")
    return [int(item.strip()) for item in value.split(",") if item.strip()]


def as_bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class AnonymousBrowseUser(HttpUser):
    host = os.getenv("LOCUST_HOST", "http://127.0.0.1:8000")
    wait_time = between(1, 5)
    weight = 3

    def on_start(self) -> None:
        self.user_ids = csv_ids("LOCUST_USER_IDS")
        self.vendor_ids = csv_ids("LOCUST_VENDOR_IDS")
        self.product_ids = csv_ids("LOCUST_PRODUCT_IDS")

    @task(4)
    def browse_vendor(self) -> None:
        if not self.vendor_ids:
            self.client.get("/docs", name="GET /docs")
            return

        vendor_id = random.choice(self.vendor_ids)
        self.client.get(
            f"/vendors/{vendor_id}",
            name="GET /vendors/[id]",
        )

    @task(3)
    def browse_vendor_products(self) -> None:
        if not self.vendor_ids:
            self.client.get("/docs", name="GET /docs")
            return

        vendor_id = random.choice(self.vendor_ids)
        self.client.get(
            f"/vendors/{vendor_id}/products",
            name="GET /vendors/[id]/products",
        )

    @task(3)
    def browse_product(self) -> None:
        if not self.product_ids:
            self.client.get("/docs", name="GET /docs")
            return

        product_id = random.choice(self.product_ids)
        self.client.get(
            f"/products/{product_id}",
            name="GET /products/[id]",
        )

    @task(2)
    def browse_user(self) -> None:
        if not self.user_ids:
            self.client.get("/docs", name="GET /docs")
            return

        user_id = random.choice(self.user_ids)
        self.client.get(
            f"/users/{user_id}",
            name="GET /users/[id]",
        )


class AuthenticatedUser(HttpUser):
    host = os.getenv("LOCUST_HOST", "http://127.0.0.1:8000")
    wait_time = between(1, 6)
    weight = 2

    def on_start(self) -> None:
        login_phone = os.getenv("LOCUST_LOGIN_PHONE")
        login_password = os.getenv("LOCUST_LOGIN_PASSWORD")

        if login_phone and login_password:
            response = self.client.post(
                "/auth/login",
                json={"phone": login_phone, "password": login_password},
                name="POST /auth/login",
            )
        else:
            phone = "9" + uuid.uuid4().hex[:14]
            password = os.getenv("LOCUST_TEST_PASSWORD", "Locust-Load-Test-Password!")
            response = self.client.post(
                "/auth/signup",
                json={
                    "firstname": "Locust",
                    "lastname": "User",
                    "phone": phone,
                    "email": f"{phone}@loadtest.invalid",
                    "password": password,
                },
                name="POST /auth/signup",
            )

        if not response.ok:
            self.token = None
            return

        body = response.json()
        self.token = body.get("token")
        self.headers = as_bearer(self.token) if self.token else {}

        if not self.token:
            return

    @task(5)
    def view_profile(self) -> None:
        if not getattr(self, "token", None):
            return
        self.client.get("/users/me", headers=self.headers, name="GET /users/me")

    @task(3)
    def view_balance(self) -> None:
        if not getattr(self, "token", None):
            return
        self.client.get(
            "/users/me/balance",
            headers=self.headers,
            name="GET /users/me/balance",
        )

    @task(2)
    def view_owned_vendors(self) -> None:
        if not getattr(self, "token", None):
            return
        self.client.get(
            "/vendors/owner/me",
            headers=self.headers,
            name="GET /vendors/owner/me",
        )