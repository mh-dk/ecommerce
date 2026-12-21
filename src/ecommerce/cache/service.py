"""the cache: pages of the api and what the searches list, kept in redis.

a page is looked up before its route runs (`lib.CachedRoute`) and served as it was sent the last
time, as long as the groups it was built from did not change. a lookup is one round trip, and so
is a miss: the page is kept (`keep`) once its response is on its way. nothing in here fails a
request: a redis that is out of reach is left alone for a while, and everything is asked of the
database again.

the keys, all under `PREFIX`:
    version:<group>   the version of a group. whatever changes the group gives it a new one
    page:<key>        a response as it was sent, behind a header naming the groups and the
                      versions it was built from
    search:<kind>/<order>:..
                      what a search of that kind lists (products, vendors) in that order, under
                      everything that decides what it lists
"""

import asyncio
import json
import logging
import secrets
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from time import monotonic
from typing import Any, Protocol

from redis.exceptions import RedisError
from sqlalchemy import event
from sqlalchemy.orm import Session

from ecommerce import config, core

from .models import Plan

log = logging.getLogger(__name__)

PREFIX = "ecommerce:"
# how many of the rows a search lists are kept. every page up to this many rows into the
# listing is served without asking the database what matches
WINDOW = 2000
# seconds redis is left alone after it failed once, so that no request keeps waiting for it
SILENCE = 5.0
# a body larger than this is not kept: moving it through redis costs more than building it
MAX_BODY = 256 * 1024
# how many pages are remembered with the groups their route found in them. the pages told of
# the longest ago are forgotten first
REMEMBER = 20_000
# a page built from more groups than this is not kept: asking for their versions would cost
# more than building the page
MAX_FOUND = 500

# where a session keeps what its transaction changes, until it commits
_PENDING_GROUPS = "ecommerce.cache.groups"
_PENDING_SEARCHES = "ecommerce.cache.searches"


class Row(Protocol):
    """a row of a listing: what its rows are told apart by."""
    id: int


class _Tally:
    """the state of the cache, shared by every thread."""

    silent_until: float = 0.0
    hits: int = 0
    misses: int = 0
    stored: int = 0
    errors: int = 0
    search_hits: int = 0
    search_misses: int = 0


# the groups `related` found in a page the last time it was built, by page. their versions are
# asked for before its route, together with the page, which keeps every hit a single round trip
_found: OrderedDict[str, tuple[str, ...]] = OrderedDict()

# the pages left to be kept (`keep`), so that nothing else is closed under them
_storing: set[asyncio.Task[bool]] = set()


def up() -> bool:
    """whether the cache is asked right now."""
    return config.CACHE_ENABLED and monotonic() >= _Tally.silent_until


async def load(plan: Plan) -> bytes | None:
    """the page of the plan: its body when it is there and still agrees with its groups.

    the versions of the groups are read either way, before the route runs. a page built after
    a miss is stored with them, so that a change made while the route ran is not kept as if it
    was already in the page.
    """
    if not up():
        return None

    asked = (*plan.groups, *_found.get(plan.key, ()))
    values = await _mget([_version(group) for group in asked] + [_page(plan)])
    if values is None:
        return None
    plan.versions = dict(zip(asked, map(_text, values)))

    kept = values[-1]
    if not isinstance(kept, bytes):
        _Tally.misses += 1
        return None
    head, _, body = kept.partition(b"\n")
    try:
        stamps: list[tuple[str, str]] = json.loads(head)
        # a page kept by another worker tells of groups this one does not remember: they are
        # asked for after
        unseen = [group for group, _version in stamps if group not in plan.versions]
        if unseen:
            more = await _mget([_version(group) for group in unseen])
            if more is None:
                return None
            plan.versions.update(zip(unseen, map(_text, more)))
        stale = any(plan.versions.get(group) != version for group, version in stamps)
    except (TypeError, ValueError):
        # kept by an older version, or damaged: it is built again and replaced
        stale = True
    if stale:
        _Tally.misses += 1
        return None

    # the groups it told of are remembered, so that its next hit is a single round trip
    _remember(plan.key, (group for group, _version in stamps if group not in plan.groups))
    _Tally.hits += 1
    return body


async def save(plan: Plan, body: bytes) -> bool:
    """keeps the page of the plan. whether it is kept.

    the page is kept only once the versions of all its groups were read before its route ran
    (`load`). the groups the route only tells of once it ran (`related`) are remembered for its
    next request, which reads their versions before the route too: a page is kept from the
    second time it is asked for on. a version read after the route could be that of a change
    made while the route ran, which the page does not show.
    """
    if not up() or len(body) > MAX_BODY:
        return False

    found = _related(plan, body)
    if len(found) > MAX_FOUND:
        return False
    _remember(plan.key, found)

    groups = (*plan.groups, *found)
    if any(group not in plan.versions for group in groups):
        return False

    stamps = [[group, plan.versions[group]] for group in groups]
    kept = await _set(
        _page(plan),
        json.dumps(stamps, separators=(",", ":")).encode() + b"\n" + body,
        plan.page.ttl,
    )
    if not kept:
        return False

    _Tally.stored += 1
    return True


def keep(plan: Plan, body: bytes) -> None:
    """leaves the page of the plan to be kept (`save`) once its response is on its way: no
    request waits for the keeping."""
    task = asyncio.create_task(save(plan, body))
    _storing.add(task)
    task.add_done_callback(_storing.discard)


async def idle() -> None:
    """waits for every page left to be kept."""
    while _storing:
        outcomes = await asyncio.gather(*tuple(_storing), return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                log.error("a page was not kept", exc_info=outcome)


def listing(
    scope: Sequence[Any],
    load: Callable[[], tuple[int, Sequence[int]]],
    ttl: int = config.CACHE_TTL_SEARCH,
) -> tuple[int, list[int]]:
    """what a search lists: how many rows match, and the ids of the first of them in order.

    `scope` tells the search from every other. its first part names the kind of thing listed
    (`Groups.PRODUCTS`): a new row of that kind makes every search of it be made again
    (`invalidate`). its second part is how it is ordered, a column and a direction: a rating
    makes every search of the kind ordered by rating be made again (`Groups.PRODUCTS_BY_RATING`).
    what follows is what is searched for and how it is filtered.

    `load` asks the database: it gives the count and the ids of the first `WINDOW` rows. what
    it found is kept for `ttl` seconds, so that the rows of a page are read by their ids, as
    they are now, without searching again. `ttl` is how long which rows match, and in what
    order, may be behind what no write told of.
    """
    if up():
        searched = _searched(scope)
        if searched is not None:
            return searched

    total, ids = load()
    ids = list(ids[:WINDOW])
    if up():
        _put(_search(scope), json.dumps([total, ids], separators=(",", ":")), ttl)
    return total, ids


def rows[T: Row](
    ids: Sequence[int],
    total: int,
    start: int,
    size: int,
    by_ids: Callable[[Sequence[int]], Sequence[T]],
    page: Callable[[], Sequence[T]],
) -> list[T]:
    """the rows of one page of what `listing` gave, in the order it listed them.

    a page that lies in the listing has its rows read by their ids (`by_ids`), so that they are
    as they are now: the listing only tells which rows match and in what order. a page that
    reaches past the listing is asked of the database (`page`).
    """
    if not total:
        return []
    wanted = ids[start : start + size]
    if start < len(ids) and (len(wanted) == size or len(ids) >= total):
        listed = {row.id: row for row in by_ids(wanted)}
        return [listed[pk] for pk in wanted if pk in listed]
    return list(page())


def invalidate(session: Session, *groups: str, searches: Sequence[str] = ()) -> None:
    """tells the cache what the session's transaction changes.

    the `groups` change, and are given a new version: a page built from one of them is built
    again. `searches` names searches that list something else now, by kind
    (`searches=(Groups.PRODUCTS,)`, a row added) or by kind and order
    (`Groups.PRODUCTS_BY_RATING`, a rating given): what they listed is made again.

    it takes effect once the transaction is committed, and not at all when it is rolled back: a
    page read while the change is still uncommitted would else be kept as if the change was in
    it.
    """
    if not (groups or searches):
        return
    # the session has to be in a transaction for there to be one to commit or to roll back
    if not session.in_transaction():
        session.begin()
    if groups:
        session.info.setdefault(_PENDING_GROUPS, set()).update(groups)
    if searches:
        session.info.setdefault(_PENDING_SEARCHES, set()).update(searches)


@event.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    groups: set[str] = session.info.pop(_PENDING_GROUPS, None) or set()
    searches: set[str] = session.info.pop(_PENDING_SEARCHES, None) or set()
    if not (groups or searches) or not up():
        return
    try:
        # a new version for every group: a page built from the old one no longer agrees
        if groups:
            with core.redis.pipeline(transaction=False) as pipe:
                for group in groups:
                    pipe.set(_version(group), secrets.token_hex(8), ex=config.CACHE_TTL)
                pipe.execute()
        # every search of a kind, or of a kind in one order (`_search`)
        for scope in searches:
            _drop(f"{PREFIX}search:{scope}")
    except (RedisError, OSError) as error:
        _trip(error)


@event.listens_for(Session, "after_rollback")
def _rolled_back(session: Session) -> None:
    session.info.pop(_PENDING_GROUPS, None)
    session.info.pop(_PENDING_SEARCHES, None)


def flush() -> int:
    """forgets everything cached, and tells how many entries there were.

    for when the database was changed behind the services, which are the ones that invalidate.
    """
    if not up():
        return 0
    try:
        return _drop(PREFIX)
    except (RedisError, OSError) as error:
        _trip(error)
        return 0


def status() -> dict[str, Any]:
    """how the cache is doing: whether it is asked, how often a page was found, and the rest."""
    return {
        "enabled": config.CACHE_ENABLED,
        "asked": up(),
        "silent_for": round(max(0.0, _Tally.silent_until - monotonic()), 1),
        "pages": {"hits": _Tally.hits, "misses": _Tally.misses, "stored": _Tally.stored},
        "searches": {"hits": _Tally.search_hits, "misses": _Tally.search_misses},
        "errors": _Tally.errors,
    }


def _searched(scope: Sequence[Any]) -> tuple[int, list[int]] | None:
    """what a search listed the last time, when that is still kept."""
    kept = _get(_search(scope))
    if not isinstance(kept, bytes):
        _Tally.search_misses += 1
        return None
    try:
        total, ids = json.loads(kept)
        listed = int(total), [int(pk) for pk in ids]
    except (TypeError, ValueError):
        return None
    _Tally.search_hits += 1
    return listed


def _related(plan: Plan, body: bytes) -> list[str]:
    """the groups `related` finds in the page, as it is sent. none when there is no telling."""
    if plan.page.related is None:
        return []
    try:
        return list(plan.page.related(json.loads(body)))
    except (LookupError, TypeError, ValueError):
        return []


def _remember(key: str, groups: Iterable[str]) -> None:
    """the groups `related` found in the page at `key`, for their versions to be read before
    its route the next time."""
    _found[key] = tuple(groups)
    _found.move_to_end(key)
    while len(_found) > REMEMBER:
        _found.popitem(last=False)


def _trip(error: Exception) -> None:
    """redis failed: it is left alone for a while."""
    _Tally.errors += 1
    if monotonic() >= _Tally.silent_until:
        log.warning(
            "redis is out of reach (%s); the cache is left alone for %.0f seconds", error, SILENCE
        )
    _Tally.silent_until = monotonic() + SILENCE


async def _mget(keys: Sequence[str]) -> list[bytes | str | None] | None:
    try:
        return await core.async_redis.mget(list(keys))
    except (RedisError, OSError) as error:
        _trip(error)
        return None


async def _set(key: str, value: bytes, ttl: int) -> bool:
    try:
        await core.async_redis.set(key, value, ex=ttl)
    except (RedisError, OSError) as error:
        _trip(error)
        return False
    return True


def _get(key: str) -> bytes | None:
    try:
        value = core.redis.get(key)
    except (RedisError, OSError) as error:
        _trip(error)
        return None
    return value if isinstance(value, bytes) else None


def _drop(prefix: str) -> int:
    """removes every key that starts with `prefix`. how many there were."""
    keys = list(core.redis.scan_iter(match=prefix + "*", count=1000))
    for at in range(0, len(keys), 1000):
        core.redis.unlink(*keys[at : at + 1000])
    return len(keys)


def _put(key: str, value: bytes | str, ttl: int) -> None:
    try:
        core.redis.set(key, value, ex=ttl)
    except (RedisError, OSError) as error:
        _trip(error)


def _text(value: bytes | str | None) -> str:
    """a version as it is compared: nothing for a group that was never changed."""
    return value.decode() if isinstance(value, bytes) else value or ""


def _version(group: str) -> str:
    return f"{PREFIX}version:{group}"


def _page(plan: Plan) -> str:
    return f"{PREFIX}page:{plan.key}"


def _search(scope: Sequence[Any]) -> str:
    # the kind and how it is ordered on their own in the key, so that searches can be dropped
    # together: every one of a kind, or every one of a kind in one order (`invalidate`)
    rest = json.dumps(list(scope[2:]), separators=(",", ":"), default=str)
    return f"{PREFIX}search:{scope[0]}/{scope[1][0]}-{scope[1][1]}:{rest}"
