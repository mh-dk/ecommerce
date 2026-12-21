"""the cache as the routes see it: the api on the database of the test, its sessions pointed at
it, and redis in memory.

what is asserted over and over is the `X-Cache` a cached route answers with (`hit`, `miss` or
`bypass`), whether the database was asked, and what a page shows after a change. a page that
tells of groups its route only meets once it ran is kept from its second request on: the first
only learns of them.
"""

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import jwt
import pytest
from fastapi import FastAPI, Request
from fastapi.routing import APIRouter
from fastapi.testclient import TestClient
from httpx import Response
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.orm import sessionmaker
from starlette.types import ASGIApp, Receive, Scope, Send

from ecommerce import config, core, service_error_response
from ecommerce.auth import service as auth_service
from ecommerce.cache import lib as cache
from ecommerce.cache import service as cache_service
from ecommerce.cache.models import Groups
from ecommerce.cart.views import router as cart_router
from ecommerce.core import DbSession
from ecommerce.exceptions import ServiceError
from ecommerce.location.models import City, Province
from ecommerce.order.views import router as order_router
from ecommerce.product_page.views import router as product_page_router
from ecommerce.products.views import router as products_router
from ecommerce.rating import service as rating_service
from ecommerce.users.models import User
from ecommerce.users.views import router as users_router
from ecommerce.vendor_page.views import router as vendor_page_router
from ecommerce.vendors import service as vendors_service
from ecommerce.vendors.models import VendorIn
from ecommerce.vendors.views import router as vendors_router

ROUTERS = (
    ("/cart", cart_router),
    ("/orders", order_router),
    ("/products", products_router),
    ("/products/page", product_page_router),
    ("/users", users_router),
    ("/vendors", vendors_router),
    ("/vendors/page", vendor_page_router),
)


class Kept:
    """waits, before a response reaches the test, for what it left to be kept: the routes keep
    a page once its response is on its way, and no request waits for that."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.app(scope, receive, send)
        await cache_service.idle()


@pytest.fixture()
def client(monkeypatch, engine) -> Iterator[TestClient]:
    """the api, with the sessions it opens on the database of the test."""
    monkeypatch.setattr(core, "Session", sessionmaker(engine, expire_on_commit=False))
    app = FastAPI()
    app.add_middleware(Kept)

    @app.exception_handler(ServiceError)
    async def on_service_error(request: Request, exc: ServiceError[Any]):
        return service_error_response(exc)

    for prefix, router in ROUTERS:
        app.include_router(router, prefix=prefix)
    with TestClient(app) as client:
        yield client


def signed_in(user: User) -> dict[str, str]:
    """the headers of a request made as the user."""
    return {"Authorization": f"Bearer {auth_service.generate_token(user.id)}"}


def how(response: Response) -> str:
    """how a cached route answered: from the cache, or built."""
    assert response.status_code == 200, response.text
    return response.headers["x-cache"]


# [---- public pages ----]
def test_a_page_is_served_from_the_cache_while_it_does_not_change(
    client, session, make_user, make_vendor, make_product, asked
):
    product = make_product(vendor=make_vendor(owner=make_user()), price=500, stock=8)
    session.commit()

    first = client.get(f"/products/{product.id}")
    assert how(first) == "miss"

    asked.clear()
    again = client.get(f"/products/{product.id}")
    assert how(again) == "hit"
    assert again.content == first.content
    assert again.headers["content-type"] == first.headers["content-type"]
    # nothing was asked: no query was run, so no thread and no connection was taken
    assert asked == []


def test_pages_are_kept_apart_by_what_was_asked_for(client, session, make_user, make_vendor, make_product):
    make_product(vendor=make_vendor(owner=make_user()), title="wooden chair")
    session.commit()

    assert how(client.get("/products/p?p_start=0&p_size=10")) == "miss"
    # the same query, written another way, is the same page: what the second request kept is
    # what the third is served
    assert how(client.get("/products/p?p_size=10&p_start=0")) == "miss"
    assert how(client.get("/products/p?p_start=0&p_size=10")) == "hit"
    assert how(client.get("/products/p?p_start=0&p_size=5")) == "miss"
    assert how(client.get("/products/p?p_start=0&p_size=10&p_q=chair")) == "miss"


def test_a_page_is_built_again_once_its_time_is_over(
    client, memory, session, make_user, make_vendor, make_product
):
    product = make_product(vendor=make_vendor(owner=make_user()))
    session.commit()
    assert how(client.get(f"/products/{product.id}")) == "miss"
    assert how(client.get(f"/products/{product.id}")) == "hit"

    memory.advance(config.CACHE_TTL)
    assert how(client.get(f"/products/{product.id}")) == "miss"


def test_a_change_made_through_a_service_builds_the_page_again(
    client, session, make_user, make_vendor, make_product
):
    product = make_product(vendor=make_vendor(owner=make_user(phone="09120000410")))
    rater = make_user(phone="09120000411")
    session.commit()
    assert how(client.get(f"/products/{product.id}")) == "miss"

    rating_service.submit(rater.id, product.id, Decimal(4), session)

    after = client.get(f"/products/{product.id}")
    assert how(after) == "miss"
    assert after.json()["rating"] == 4.0


def test_the_vendors_card_on_a_page_follows_the_vendor(
    client, session, make_user, make_vendor, make_product
):
    vendor = make_vendor(owner=make_user(phone="09120000420"))
    shown = make_product(vendor=vendor, title="shown")
    other = make_product(vendor=vendor, title="other")
    rater = make_user(phone="09120000421")
    session.commit()
    page = f"/products/page/{shown.id}"
    # the page tells of the vendor, whom its route only meets once it ran: it is kept from its
    # second request on
    assert how(client.get(page)) == "miss"
    assert how(client.get(page)) == "miss"
    assert how(client.get(page)) == "hit"

    # another product of the vendor is rated: the vendor's rating on this page is not the same
    rating_service.submit(rater.id, other.id, Decimal(4), session)

    after = client.get(page)
    assert how(after) == "miss"
    assert after.json()["vendor"]["rating"] == 4.0
    assert after.json()["product"]["id"] == shown.id


def test_what_a_sale_changes_is_shown_again(
    client, session, make_user, make_vendor, make_product
):
    owner = make_user(phone="09120000430")
    vendor = make_vendor(owner=owner)
    product = make_product(vendor=vendor, stock=5)
    buyer = make_user(phone="09120000431", balance=1_000)
    session.commit()
    pages = (f"/products/{product.id}", f"/vendors/{vendor.id}/products")
    for page in pages:
        assert how(client.get(page)) == "miss"

    headers = signed_in(buyer)
    assert client.post(f"/cart/{product.id}", headers=headers).status_code == 200
    assert client.post("/orders/checkout", headers=headers).status_code == 200

    for page in pages:
        assert how(client.get(page)) == "miss"
    assert client.get(f"/products/{product.id}").json()["stock"] == 4


def test_a_listing_shows_its_rows_as_they_are_now(
    client, session, make_user, make_vendor, make_product
):
    vendor = make_vendor(owner=make_user(phone="09120000490"))
    product = make_product(vendor=vendor, price=100, stock=5)
    buyer = make_user(phone="09120000491", balance=1_000)
    session.commit()
    listing = "/products/p?p_start=0&p_size=10&p_q=product"
    assert how(client.get(listing)) == "miss"
    assert how(client.get(listing)) == "miss"
    assert how(client.get(listing)) == "hit"

    headers = signed_in(buyer)
    assert client.post(f"/cart/{product.id}", headers=headers).status_code == 200
    assert client.post("/orders/checkout", headers=headers).status_code == 200

    after = client.get(listing)
    assert how(after) == "miss"
    assert [item["stock"] for item in after.json()["p"]["items"]] == [4]


def test_a_row_added_to_what_a_search_lists_is_listed_at_once(
    client, session, make_user, make_vendor, make_product
):
    session.add(Province(name="tehran"))
    session.flush()
    session.add(City(name="tehran", province_name="tehran"))
    make_vendor(owner=make_user(phone="09120000495"), name="the old shop")
    session.commit()
    listing = "/vendors/p?p_start=0&p_size=10&p_q=shop"
    assert how(client.get(listing)) == "miss"
    assert [item["name"] for item in client.get(listing).json()["p"]["items"]] == ["the old shop"]

    vendors_service.create(VendorIn(name="the new shop", province="tehran", city="tehran"), make_user(phone="09120000496"), session)
    session.commit()

    after = client.get(listing)
    assert how(after) == "miss"
    assert [item["name"] for item in after.json()["p"]["items"]] == ["the old shop", "the new shop"]


def test_an_error_is_not_kept(client, memory, asked):
    for _attempt in (1, 2):
        missing = client.get("/products/999999")
        assert missing.status_code == 404
        assert "x-cache" not in missing.headers  # only a page that was built says how
    assert asked  # the database was asked both times
    assert memory.keys() == []


# [---- private pages ----]
def test_cart_pages_follow_the_cart(client, session, make_user, make_vendor, make_product):
    buyer = make_user(phone="09120000440")
    product = make_product(vendor=make_vendor(owner=make_user(phone="09120000441")))
    session.commit()
    headers = signed_in(buyer)
    pages = ("/cart/", "/cart/count", f"/cart/{product.id}")

    assert how(client.get("/cart/count", headers=headers)) == "miss"
    assert how(client.get("/cart/count", headers=headers)) == "hit"

    assert client.post(f"/cart/{product.id}", headers=headers).status_code == 200

    for page in pages:
        assert how(client.get(page, headers=headers)) == "miss"
    # the cart page tells of the vendors of what it holds, whom its route meets once it ran
    assert client.get("/cart/", headers=headers).json()["count"] == 1
    assert client.get(f"/cart/{product.id}", headers=headers).json() == {"count": 1}
    for page in pages:
        assert how(client.get(page, headers=headers)) == "hit"

    assert client.delete(f"/cart/{product.id}", headers=headers).status_code == 200

    for page in pages:
        assert how(client.get(page, headers=headers)) == "miss"
    assert client.get("/cart/count", headers=headers).text == "0"


def test_a_private_page_is_kept_for_its_user_alone(client, session, make_user, make_vendor, make_product):
    alice = make_user(phone="09120000450")
    bob = make_user(phone="09120000451")
    product = make_product(vendor=make_vendor(owner=make_user(phone="09120000452")))
    session.commit()
    as_alice, as_bob = signed_in(alice), signed_in(bob)
    assert client.post(f"/cart/{product.id}", headers=as_alice).status_code == 200

    assert client.get("/cart/", headers=as_alice).json()["count"] == 1

    bobs = client.get("/cart/", headers=as_bob)
    assert how(bobs) == "miss"  # not alice's page
    assert bobs.json()["count"] == 0
    # alice's page tells of the vendor of what she holds: it is kept from this request on
    assert how(client.get("/cart/", headers=as_alice)) == "miss"
    assert how(client.get("/cart/", headers=as_bob)) == "hit"  # bob holds nothing: kept at once
    assert how(client.get("/cart/", headers=as_alice)) == "hit"


def test_a_private_page_is_not_looked_up_for_who_cannot_be_known(
    client, memory, session, make_user, make_vendor, make_product
):
    make_product(vendor=make_vendor(owner=make_user()))
    session.commit()

    forged = {"Authorization": "Bearer " + jwt.encode({"sub": "1"}, "another secret", algorithm="HS256")}
    for headers in ({}, forged):
        refused = client.get("/cart/", headers=headers)
        assert refused.status_code in (401, 422)
        assert "x-cache" not in refused.headers

    assert memory.commands == 0  # redis was not even asked
    assert memory.keys() == []  # and nothing was kept, of anyone


def test_a_profile_is_kept_with_its_users_pages(client, session, make_user):
    alice = make_user(phone="09120000460")
    session.commit()
    headers = signed_in(alice)

    assert how(client.get("/users/me", headers=headers)) == "miss"
    assert how(client.get("/users/me", headers=headers)) == "hit"
    assert how(client.get(f"/users/{alice.id}")) == "miss"  # another page of the same user
    assert how(client.get(f"/users/{alice.id}")) == "hit"
    # a balance is money: it is never kept
    assert "x-cache" not in client.get("/users/me/balance", headers=headers).headers


def test_order_pages_follow_the_order_for_the_buyer_and_for_the_vendor(
    client, session, make_user, make_vendor, make_product
):
    owner = make_user(phone="09120000470")
    buyer = make_user(phone="09120000471", balance=1_000)
    vendor = make_vendor(owner=owner)
    product = make_product(vendor=vendor)
    session.commit()
    as_buyer, as_vendor = signed_in(buyer), signed_in(owner)
    assert client.post(f"/cart/{product.id}", headers=as_buyer).status_code == 200
    order = client.post("/orders/checkout", headers=as_buyer).json()
    order_id = order["id"]
    queue = f"/orders/vendor/{vendor.id}/p"
    piece = f"/orders/vendor/{vendor.id}/{order_id}"
    for page in (queue, piece):
        assert how(client.get(page, headers=as_vendor)) == "miss"
        assert how(client.get(page, headers=as_vendor)) == "hit"
    # the order tells of its vendors, whom its route meets once it ran
    for _attempt in (1, 2):
        assert how(client.get(f"/orders/{order_id}", headers=as_buyer)) == "miss"
    assert how(client.get(f"/orders/{order_id}", headers=as_buyer)) == "hit"
    assert how(client.get("/orders/p", headers=as_buyer)) == "miss"
    assert how(client.get("/orders/p", headers=as_buyer)) == "hit"

    # the vendor turns its slice down: the buyer's order and the vendor's queue moved on
    turned_down = client.post(f"{piece}/cancel", json={"reason": "out of stock"}, headers=as_vendor)
    assert turned_down.status_code == 200

    buyers = client.get(f"/orders/{order_id}", headers=as_buyer)
    assert how(buyers) == "miss"
    assert buyers.json()["status"] == "cancelled"
    assert how(client.get("/orders/p", headers=as_buyer)) == "miss"
    assert how(client.get(queue, headers=as_vendor)) == "miss"
    assert how(client.get(piece, headers=as_vendor)) == "miss"


# [---- redis out of reach ----]
def test_the_routes_stand_while_redis_is_out_of_reach(
    client, memory, session, make_user, make_vendor, make_product, asked
):
    product = make_product(vendor=make_vendor(owner=make_user()))
    session.commit()
    memory.down = RedisConnectionError("connection refused")

    page = f"/products/{product.id}"
    first = client.get(page)
    assert first.status_code == 200
    assert first.headers["x-cache"] == "bypass"

    asked.clear()
    commands = memory.commands
    assert client.get(page).content == first.content
    assert asked  # the database answered
    assert memory.commands == commands  # and redis was not waited for again


def test_a_change_goes_through_while_redis_is_out_of_reach(
    client, memory, session, make_user, make_vendor, make_product
):
    buyer = make_user(phone="09120000480")
    product = make_product(vendor=make_vendor(owner=make_user(phone="09120000481")))
    session.commit()
    headers = signed_in(buyer)
    memory.down = RedisConnectionError("connection refused")

    added = client.post(f"/cart/{product.id}", headers=headers)

    assert added.status_code == 200


# [---- the marks ----]
def test_a_group_asking_for_what_the_path_does_not_hold_is_refused_as_the_router_is_built():
    router = APIRouter(route_class=cache.CachedRoute)

    with pytest.raises(ValueError, match="asks for 'vendor_id'"):
        @router.get("/{id}")
        @cache.page(groups=(Groups.VENDOR_ORDERS,))
        def route(id: int, session: DbSession) -> None: ...


def test_cards_finds_the_cards_of_a_page():
    page = {"items": [{"vendor": {"id": 1}}, {"vendor": {"id": 2}}], "count": 2}

    vendors = cache.cards(Groups.VENDOR, "items", "vendor")
    assert list(vendors(page)) == ["vendor:1", "vendor:2"]
    assert list(cache.cards(Groups.VENDOR, "vendor")({"vendor": {"id": 3}})) == ["vendor:3"]
    assert list(cache.cards(Groups.VENDOR, "vendors", "vendor")({"vendors": []})) == []
    assert list(cache.cards(Groups.VENDOR, "vendor")({"vendor": None})) == []
    assert list(cache.cards(Groups.VENDOR, "nope")(page)) == []
    assert list(cache.cards(Groups.PRODUCT, "p", "items")({"p": {"items": [{"id": 7}]}})) == ["product:7"]
    assert list(cache.cards(Groups.PRODUCT, "top_products")({"top_products": [{"id": 8}]})) == ["product:8"]
