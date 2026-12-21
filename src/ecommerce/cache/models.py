from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any


class Groups:
    """the names of the groups a cached page is built from.

    a group is data that changes together: the row of one product, the cart of one user. whatever
    changes it gives the group a new version (`cache.service.invalidate`), and every page built
    from it is built again.

    a name is a format string. its fields are the path parameters of the route, and `user_id`,
    the user the request is signed for (`ids` on a page names more).
    """
    # every listing of a kind: a row added makes every search for it list something else
    PRODUCTS = "products"
    VENDORS = "vendors"
    # every search of a kind ordered by rating: a rating given makes those list in another order
    # (`service.invalidate`, with `searches=`)
    PRODUCTS_BY_RATING = "products/rating"
    VENDORS_BY_RATING = "vendors/rating"
    CART = "cart:{user_id}"
    ORDER = "order:{order_id}"
    ORDERS = "orders:{user_id}"
    OWNED_VENDORS = "owned-vendors:{user_id}"
    PRODUCT = "product:{id}"
    USER = "user:{user_id}"
    VENDOR = "vendor:{id}"
    VENDOR_ORDERS = "vendor-orders:{vendor_id}"
    VENDOR_PRODUCTS = "vendor-products:{id}"


@dataclass(frozen=True, slots=True)
class Page:
    """how the response of a GET route is cached."""
    # seconds the response may be served again. with groups it is a safety net, the writes
    # invalidate sooner; without, it is how far the page may lag behind
    ttl: int
    groups: tuple[str, ...] = ()
    # extra names for the format strings: a name, and how the path parameters tell it
    ids: tuple[tuple[str, str], ...] = ()
    # the response is the caller's own: it is kept for every user apart, and only looked up
    # for a request with a valid token
    private: bool = False
    # groups the route only knows of once it ran, taken from the response: a callable that
    # gives them for the page as it is sent
    related: Callable[[Any], Iterable[str]] | None = None


@dataclass(slots=True)
class Plan:
    """one request for a cached page: where the page is kept and what it has to agree with."""
    key: str
    page: Page
    groups: tuple[str, ...]
    # the versions of the groups, read before the route ran. a page is stored with them, so
    # that a change made while the route ran is not stored as if it were already in it
    versions: dict[str, str] = field(default_factory=dict)
