"""the cache on its own: what is kept, when a kept page counts as stale, and what becomes of
requests while redis cannot be reached. the clients are the in-memory ones of conftest."""

import asyncio
import math
from collections.abc import Callable, Coroutine, Sequence
from types import SimpleNamespace
from typing import Any

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from ecommerce import config
from ecommerce.cache import service as cache_service
from ecommerce.cache.models import Page, Plan


def run[T](coroutine: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coroutine)


def plan(key: str = "/products/1?", groups: tuple[str, ...] = ("product:1",), **page: Any) -> Plan:
    """what a route works out for the page at `key`."""
    return Plan(key=key, page=Page(ttl=config.CACHE_TTL, groups=groups, **page), groups=groups)


def built(key: str = "/products/1?", body: bytes = b"{}", **page: Any) -> None:
    """the page at `key` was asked for, built by its route, and kept. twice when the page tells
    of groups its route meets on the way, as such a page is kept from its second time on."""
    for _attempt in (1, 2):
        looked = plan(key, **page)
        run(cache_service.load(looked))
        if run(cache_service.save(looked, body)):
            return
    pytest.fail(f"the page at {key} was not kept")


# how a search is ordered: as `listing` is told of it, after the kind
BY_ID, BY_RATING = ("id", "asc"), ("rating", "desc")


def cards(sent: dict[str, Any]) -> list[str]:
    """for `related`: the groups of the vendors a page holds cards of."""
    return [f"vendor:{card['id']}" for card in sent["vendors"]]


# [---- pages ----]
def test_a_page_is_served_again_while_its_groups_stand():
    looked = plan()
    assert run(cache_service.load(looked)) is None
    assert run(cache_service.save(looked, b"{}"))

    assert run(cache_service.load(plan())) == b"{}"
    assert cache_service.status()["pages"] == {"hits": 1, "misses": 1, "stored": 1}


def test_pages_are_kept_apart():
    built()

    assert run(cache_service.load(plan("/products/2?"))) is None
    assert run(cache_service.load(plan("/products/1?#5"))) is None


def test_a_changed_group_makes_the_page_stale(session):
    built()
    cache_service.invalidate(session, "product:1")
    session.commit()

    assert run(cache_service.load(plan())) is None


def test_only_the_groups_of_a_page_make_it_stale(session):
    built()
    cache_service.invalidate(session, "product:2")
    session.commit()

    assert run(cache_service.load(plan())) == b"{}"


def test_a_change_made_while_the_route_ran_is_not_stored_as_if_in_the_page(session):
    """the versions are read before the route runs, and the page is stored with those."""
    looked = plan()
    assert run(cache_service.load(looked)) is None
    # the route is running, and the product changes meanwhile
    cache_service.invalidate(session, "product:1")
    session.commit()
    assert run(cache_service.save(looked, b"out of date"))

    assert run(cache_service.load(plan())) is None


def test_a_group_changed_twice_leaves_no_page_standing(session):
    built(body=b"first")
    cache_service.invalidate(session, "product:1")
    session.commit()
    built(body=b"second")
    cache_service.invalidate(session, "product:1")
    session.commit()

    assert run(cache_service.load(plan())) is None


def test_a_page_is_kept_only_once_the_versions_of_its_groups_were_read():
    """a route that kept a page without looking it up first could keep one built while its
    groups changed."""
    assert not run(cache_service.save(plan(), b"{}"))
    assert run(cache_service.load(plan())) is None


def test_groups_the_route_finds_in_the_page_keep_it_fresh(session, memory):
    page = b'{"vendors": [{"id": 9}, {"id": 12}]}'
    # the first time the route only tells of the vendors: their versions were not read before
    # the route ran, so nothing is kept yet
    first = plan(related=cards)
    assert run(cache_service.load(first)) is None
    assert not run(cache_service.save(first, page))

    second = plan(related=cards)
    assert run(cache_service.load(second)) is None
    assert run(cache_service.save(second, page))

    memory.commands = 0
    assert run(cache_service.load(plan(related=cards))) is not None
    # one round trip: the page with the versions of every group it is built from
    assert memory.commands == 1

    cache_service.invalidate(session, "vendor:12")
    session.commit()
    assert run(cache_service.load(plan(related=cards))) is None


def test_a_change_made_while_the_route_ran_is_not_kept_through_a_group_met_on_the_way(session):
    """the version of such a group is read before the route, from the request after the one
    that met it."""
    met_on_the_way = plan(related=cards)
    assert run(cache_service.load(met_on_the_way)) is None
    # the route is running, and a vendor it tells of changes meanwhile
    cache_service.invalidate(session, "vendor:9")
    session.commit()
    assert not run(cache_service.save(met_on_the_way, b'{"vendors": [{"id": 9}], "rating": "behind"}'))

    # the next request reads the vendor's version before its route
    next_one = plan(related=cards)
    assert run(cache_service.load(next_one)) is None
    assert run(cache_service.save(next_one, b'{"vendors": [{"id": 9}], "rating": "now"}'))
    assert run(cache_service.load(plan(related=cards))) == b'{"vendors": [{"id": 9}], "rating": "now"}'


def test_a_page_kept_by_another_worker_is_still_checked_against_all_its_groups(session):
    """this worker does not remember the groups found in the page: they are asked for after."""
    page = b'{"vendors": [{"id": 9}]}'
    built(related=cards, body=page)
    cache_service._found.clear()

    assert run(cache_service.load(plan(related=cards))) is not None
    cache_service.invalidate(session, "vendor:9")
    session.commit()
    assert run(cache_service.load(plan(related=cards))) is None


def test_the_groups_of_a_page_kept_by_another_worker_are_remembered_with_its_hit(memory):
    page = b'{"vendors": [{"id": 9}]}'
    built(related=cards, body=page)
    cache_service._found.clear()

    memory.commands = 0
    assert run(cache_service.load(plan(related=cards))) is not None
    assert memory.commands == 2  # the page, then the groups it tells of
    assert cache_service._found[plan().key] == ("vendor:9",)
    assert run(cache_service.load(plan(related=cards))) is not None
    assert memory.commands == 3  # the next hit is a single round trip


def test_the_pages_told_of_the_longest_ago_are_forgotten_first(monkeypatch, memory):
    monkeypatch.setattr(cache_service, "REMEMBER", 2)
    page = b'{"vendors": [{"id": 9}]}'
    for n in (1, 2, 3):
        built(f"/orders/{n}?", body=page, related=cards)
    assert list(cache_service._found) == ["/orders/2?", "/orders/3?"]

    # still served, its groups asked for after the page, and told of again
    memory.commands = 0
    assert run(cache_service.load(plan("/orders/1?", related=cards))) is not None
    assert memory.commands == 2
    assert list(cache_service._found) == ["/orders/3?", "/orders/1?"]


def test_a_page_left_to_be_kept_is_kept_with_no_request_waiting_for_it():
    async def going() -> None:
        looked = plan()
        assert await cache_service.load(looked) is None

        cache_service.keep(looked, b"{}")
        assert cache_service.status()["pages"]["stored"] == 0

        await cache_service.idle()

        assert cache_service.status()["pages"]["stored"] == 1
        assert not cache_service._storing
        assert await cache_service.load(plan()) == b"{}"

    run(going())


def test_a_keeping_that_fails_is_logged_and_left_behind(caplog):
    async def going() -> None:
        cache_service.keep(plan(related=lambda sent: 1 / 0), b"{}")
        await cache_service.idle()

    with caplog.at_level("ERROR", logger="ecommerce.cache.service"):
        run(going())

    assert [record.message for record in caplog.records] == ["a page was not kept"]
    assert not cache_service._storing
    assert cache_service.status()["pages"]["stored"] == 0


def test_a_page_that_cannot_be_read_is_built_again(memory):
    built()
    page = next(key for key in memory.kept if key.startswith(b"ecommerce:page:"))
    memory.kept[page] = (b"damaged", math.inf)

    assert run(cache_service.load(plan())) is None


def test_a_page_outlives_its_ttl(memory):
    built()
    memory.advance(config.CACHE_TTL - 1)
    assert run(cache_service.load(plan())) == b"{}"

    memory.advance(1)
    assert run(cache_service.load(plan())) is None


def test_a_body_too_large_is_not_kept():
    looked = plan()
    run(cache_service.load(looked))

    assert not run(cache_service.save(looked, b"x" * (cache_service.MAX_BODY + 1)))


def test_an_invalidated_group_gets_one_version_per_commit(session, memory):
    cache_service.invalidate(session, "cart:5", "cart:5")
    session.commit()
    session.commit()

    assert [key for key in memory.kept if key.endswith(b"cart:5")] == [b"ecommerce:version:cart:5"]
    assert memory.kept[b"ecommerce:version:cart:5"][1] == memory.clock + config.CACHE_TTL


def test_a_rolled_back_change_invalidates_nothing(session):
    built()
    cache_service.invalidate(session, "product:1")
    session.rollback()
    session.commit()

    assert run(cache_service.load(plan())) == b"{}"


def test_nothing_is_kept_while_the_cache_is_off(monkeypatch):
    monkeypatch.setattr(config, "CACHE_ENABLED", False)

    looked = plan()
    assert run(cache_service.load(looked)) is None
    assert run(cache_service.save(looked, b"{}")) is False
    assert cache_service.listing(["products", BY_ID], lambda: (3, [30, 20, 10])) == (3, [30, 20, 10])


def test_a_row_added_makes_every_search_for_its_kind_be_made_again(session):
    cache_service.listing(["products", BY_ID, "shirt"], lambda: (1, [1]))
    cache_service.listing(["vendors", BY_ID, "shop"], lambda: (1, [9]))

    cache_service.invalidate(session, searches=("products",))
    session.commit()

    assert cache_service.listing(["products", BY_ID, "shirt"], lambda: (2, [2])) == (2, [2])
    assert cache_service.listing(["vendors", BY_ID, "shop"], lambda: (2, [2])) == (1, [9])


def never_search() -> tuple[int, list[int]]:
    pytest.fail("the search was made again")


def test_a_rating_makes_only_the_searches_ordered_by_it_be_made_again(session):
    oldest_first = ["products", BY_ID, "shirt"]
    best_first = ["products", BY_RATING, "shirt"]
    cache_service.listing(oldest_first, lambda: (3, [30, 20, 10]))
    cache_service.listing(best_first, lambda: (3, [10, 20, 30]))
    cache_service.listing(["vendors", BY_RATING, "shop"], lambda: (1, [9]))

    cache_service.invalidate(session, searches=("products/rating", "vendors/rating"))
    session.commit()

    assert cache_service.listing(best_first, lambda: (3, [20, 30, 10])) == (3, [20, 30, 10])
    assert cache_service.listing(["vendors", BY_RATING, "shop"], lambda: (2, [8, 9])) == (2, [8, 9])
    # in the other orders nothing moved: they are kept
    assert cache_service.listing(oldest_first, never_search) == (3, [30, 20, 10])


def test_a_search_is_kept_for_the_time_it_is_given(memory):
    cache_service.listing(["products", BY_ID], lambda: (1, [1]), ttl=30)
    memory.advance(30)

    assert cache_service.listing(["products", BY_ID], lambda: (2, [2]))[0] == 2


def test_a_page_built_from_too_many_groups_is_not_kept():
    many = plan(related=lambda sent: [f"product:{pk}" for pk in range(cache_service.MAX_FOUND + 1)])
    run(cache_service.load(many))

    assert run(cache_service.save(many, b"{}")) is False


def test_flush_forgets_the_cache_and_nothing_else(session, memory):
    built()
    cache_service.invalidate(session, "product:1")
    session.commit()
    memory.kept[b"someone-elses:key"] = (b"1", math.inf)

    assert cache_service.flush() == 2
    assert list(memory.kept) == [b"someone-elses:key"]


# [---- redis out of reach ----]
def test_nothing_is_asked_of_a_redis_that_is_out_of_reach(memory):
    memory.down = RedisConnectionError("connection refused")
    looked = plan()

    assert run(cache_service.load(looked)) is None
    assert run(cache_service.save(looked, b"{}")) is False
    # and it is left alone, not waited for on every request
    memory.commands = 0
    assert run(cache_service.load(plan())) is None
    assert run(cache_service.save(plan(), b"{}")) is False
    assert cache_service.listing(["products", BY_ID], lambda: (3, [30, 20, 10])) == (3, [30, 20, 10])
    assert memory.commands == 0
    assert cache_service.status()["asked"] is False


def test_redis_is_asked_again_after_a_while(memory):
    memory.down = RedisConnectionError("connection refused")
    run(cache_service.load(plan()))

    memory.down = None
    memory.advance(cache_service.SILENCE)
    looked = plan()
    assert run(cache_service.load(looked)) is None
    assert run(cache_service.save(looked, b"{}"))
    assert cache_service.status()["asked"] is True


def test_a_write_goes_through_while_redis_is_out_of_reach(session, memory):
    built()
    memory.commands = 0
    memory.down = RedisConnectionError("connection refused")
    cache_service.invalidate(session, "product:1")

    session.commit()
    # the change was told of once, and the failure went no further than a warning
    assert memory.commands == 1
    assert cache_service.status()["errors"] == 1


# [---- searches ----]
def test_a_search_is_made_once_for_everything_that_decides_its_listing():
    made: list[int] = []

    def search() -> tuple[int, list[int]]:
        made.append(1)
        return 3, [30, 20, 10]

    scope = ["products", BY_ID, "shirt"]
    assert cache_service.listing(scope, search) == (3, [30, 20, 10])
    assert cache_service.listing(tuple(scope), search) == (3, [30, 20, 10])
    assert len(made) == 1
    # another word, or another order, is another search
    cache_service.listing(["products", BY_ID, "hat"], search)
    cache_service.listing(["products", BY_RATING, "shirt"], search)
    assert len(made) == 3
    assert cache_service.status()["searches"] == {"hits": 1, "misses": 3}


def test_a_search_keeps_the_first_rows_only():
    total, ids = cache_service.listing(["products", BY_ID], lambda: (9000, list(range(9000))))

    assert total == 9000
    assert ids == list(range(cache_service.WINDOW))


def test_a_search_outlives_its_ttl(memory):
    total, _ids = cache_service.listing(["products", BY_ID], lambda: (1, [1]))
    memory.advance(config.CACHE_TTL_SEARCH - 1)
    assert cache_service.listing(["products", BY_ID], lambda: (2, [2]))[0] == total

    memory.advance(1)
    assert cache_service.listing(["products", BY_ID], lambda: (2, [2]))[0] == 2


# [---- the rows of a page of a listing ----]
def by_ids(wanted: Sequence[int], gone: int = -1) -> list[SimpleNamespace]:
    return [SimpleNamespace(id=pk) for pk in wanted if pk != gone]


def never(*_args: Any) -> list[SimpleNamespace]:
    pytest.fail("the database was asked for a page that the listing holds")


def test_a_page_inside_the_listing_is_read_by_its_ids():
    asked: list[Sequence[int]] = []

    def read(wanted: Sequence[int]) -> list[SimpleNamespace]:
        asked.append(wanted)
        return by_ids([10, 30, 20])  # whatever order the database likes

    page = cache_service.rows([30, 20, 10], 3, 1, 5, read, never)

    assert [row.id for row in page] == [20, 10]  # the page is cut after the listing's last row
    assert asked == [[20, 10]]


def test_a_row_that_is_gone_is_left_out():
    page = cache_service.rows([30, 20, 10], 3, 0, 3, lambda wanted: by_ids(wanted, gone=20), never)

    assert [row.id for row in page] == [30, 10]


def test_a_page_past_the_listing_is_asked_of_the_database():
    ids = list(range(cache_service.WINDOW))  # the first of 9000 rows
    page = cache_service.rows(ids, 9000, cache_service.WINDOW - 10, 20, never, lambda: by_ids([7]))

    assert [row.id for row in page] == [7]


def test_an_empty_listing_needs_no_rows():
    assert cache_service.rows([], 0, 0, 20, never, never) == []


def test_a_badly_shaped_extracted_group_does_not_lose_the_page():
    """`related` that cannot find its way in the page: the page is kept, without its groups."""
    lost: Callable[[Any], list[str]] = lambda sent: sent["nope"]["id"]
    built(related=lost)
    assert run(cache_service.load(plan(related=lost))) == b"{}"
