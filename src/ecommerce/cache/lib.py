"""what a route needs to be cached: `page` to mark it, and the route class that acts on the mark.

    router = APIRouter(route_class=CachedRoute)

    @router.get("/{id}")
    @page(groups=(Groups.PRODUCT,))
    def get_product_by_id(id: int, session: DbSession):
        ...

the mark has to be under the route decorator: that one hands the route its endpoint.
"""

from collections.abc import Callable, Coroutine, Iterable, Sequence
from string import Formatter
from typing import Any, TypeVar
from urllib.parse import urlencode
from weakref import WeakKeyDictionary

from fastapi import Request, Response
from fastapi.routing import APIRoute

from ecommerce import config
from ecommerce.auth.exceptions import BadToken
from ecommerce.users.dependencies import current_user_id

from . import service
from .models import Page, Plan

F = TypeVar("F", bound=Callable[..., Any])

# the routes marked by `page`, by their endpoint
_marked: WeakKeyDictionary[Callable[..., Any], Page] = WeakKeyDictionary()

HIT = "hit"
MISS = "miss"
BYPASS = "bypass"


def page(
    ttl: int = config.CACHE_TTL,
    *,
    groups: Sequence[str] = (),
    ids: dict[str, str] | None = None,
    private: bool = False,
    related: Callable[[Any], Iterable[str]] | None = None,
) -> Callable[[F], F]:
    """marks a GET route: its response is kept for `ttl` seconds and served again meanwhile.

    `groups` are what the response is built from (`models.Groups`). it is served again only
    while none of them changed: a write that changes one invalidates the response
    (`service.invalidate`). with no groups the response is served again for the whole `ttl`.

    `private`: the response is the caller's own. it is kept for every user apart, and only
    looked up for a request whose token is valid, so nothing of one user ever reaches another.

    `ids` names what the format strings may ask for besides the path parameters and `user_id`.

    `related` gives groups the route only knows of once it ran, taken from the response as it
    is sent (`cards`). the response is kept with the versions of all of its groups read before
    the route ran, so it is kept from its second request on: the first only learns of the groups.
    """
    marked = Page(
        ttl=ttl,
        groups=tuple(groups),
        ids=tuple((ids or {}).items()),
        private=private,
        related=related,
    )

    def mark(route: F) -> F:
        _marked[route] = marked
        return route

    return mark


def cards(group: str, *where: str) -> Callable[[Any], Iterable[str]]:
    """for `related`: the groups of the cards a page holds.

    a card is a row of the api as it is sent, told by its `id`. `group` is the group of one
    (`Groups.VENDOR`), and `where` the way to a card in the page as it is sent:
    `cards(Groups.VENDOR, "vendor")` for a page holding one card under `vendor`;
    `cards(Groups.VENDOR, "items", "vendor")` for a page holding one under `vendor` in each of
    its `items`; `cards(Groups.PRODUCT, "p", "items")` for a listing of products.
    """

    def groups(sent: Any) -> list[str]:
        found = []
        for card in _cards(sent, where):
            if isinstance(card, dict):
                found.append(group.format(id=card["id"], user_id=card["id"]))
        return found

    return groups


class CachedRoute(APIRoute):
    """an API route that serves its GET response from the cache while that is still good.

    the route class of the routers with routes marked by `page`. a hit is answered on the event
    loop before any dependency runs: no thread and no database connection is taken for it. a
    miss runs the route as before, and its response is left to be kept once it is sent.

    `X-Cache` tells how the response came: `hit` from the cache, `miss` built by the route after
    the cache was asked, `bypass` built without the cache being asked.
    """

    def __init__(self, path: str, endpoint: Callable[..., Any], **kwargs: Any) -> None:
        # before the base builds its handler: that one asks the route for its page
        self.page: Page | None = _marked.get(endpoint)
        super().__init__(path, endpoint, **kwargs)
        if self.page is not None:
            _check_fields(path, self.page, set(self.param_convertors))

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        route = super().get_route_handler()
        marked = self.page
        if marked is None:
            return route

        async def cached(request: Request) -> Response:
            # nothing can be looked up, or nothing that would be the caller's own
            if not service.up():
                response = await route(request)
                response.headers["X-Cache"] = BYPASS
                return response
            plan = _plan(request, marked)
            if plan is None:
                response = await route(request)
                response.headers["X-Cache"] = BYPASS
                return response

            body = await service.load(plan)
            if body is not None:
                return Response(body, media_type="application/json", headers={"X-Cache": HIT})

            response = await route(request)
            # only what the route answers with says whether it may be kept
            kept = getattr(response, "body", None)
            if response.status_code == 200 and response.media_type == "application/json" and isinstance(kept, bytes):
                service.keep(plan, kept)
            # redis may have gone out of reach while the page was looked up or built
            response.headers["X-Cache"] = MISS if service.up() else BYPASS
            return response

        return cached


def _plan(request: Request, page: Page) -> Plan | None:
    """what to look up for the request. nothing when the response cannot be known to be the
    caller's own: a private page asked for without a valid token."""
    user: int | None = None
    if page.private:
        header = request.headers.get("Authorization")
        if header is None:
            return None
        try:
            user = current_user_id(header)
        except BadToken:
            return None

    # what the format strings of the page may ask for
    names: dict[str, Any] = {**request.path_params, "user_id": user}
    names.update({name: source.format(**names) for name, source in page.ids})

    query = urlencode(sorted(request.query_params.multi_items()))
    key = f"{request.url.path}?{query}"
    if page.private:
        key += f"#{user}"
    return Plan(key=key, page=page, groups=tuple(group.format(**names) for group in page.groups))


def _check_fields(path: str, page: Page, parameters: set[str]) -> None:
    """a format string of the page asks only for what a request can tell. it is a mistake in
    the route, and is caught as the router is built rather than on its first request."""
    known = parameters | {"user_id"} | {name for name, _source in page.ids}
    for template in (*page.groups, *(source for _name, source in page.ids)):
        for _literal, field, _format, _conversion in Formatter().parse(template):
            if field is not None and field not in known:
                raise ValueError(
                    f"{path}: {template!r} asks for {field!r}, which the path does not hold"
                )


def _cards(sent: Any, where: Sequence[str]) -> list[Any]:
    """what lies at `where` in the page: through every item of a list on the way."""
    if isinstance(sent, list):
        return [card for item in sent for card in _cards(item, where)]
    if not where:
        return [sent]
    if not isinstance(sent, dict):
        return []
    return _cards(sent.get(where[0]), where[1:])
