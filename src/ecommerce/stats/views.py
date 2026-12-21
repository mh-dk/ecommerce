from typing import Annotated

from fastapi import APIRouter, Query

from ecommerce import config
from ecommerce.auth.models import BadTokenResponse
from ecommerce.cache import lib as cache
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId
from ecommerce.vendors.models import VendorDoesNotExistResponse

from . import service as stats_service
from .models import PlatformStatsOut, StatsOut

router = APIRouter(route_class=cache.CachedRoute)

type Limit = Annotated[int, Query(ge=1, le=100)]

@router.get(
    "/platform",
    description="gets the sales of the whole platform: their numbers, the top products and the sales of every city and province",
    response_model=PlatformStatsOut,
    responses={
        401: {"model": BadTokenResponse}
    }
)
# the numbers are counted over every order: nothing short of counting again tells when they
# change, so they are only kept as long as they may lag behind
@cache.page(ttl=config.CACHE_TTL_SHORT, private=True)
def platform_stats(current_user_id: CurrentUsersId, session: DbSession, limit: Limit = stats_service.DEFAULT_LIMIT):
    return stats_service.get(session, limit=limit)

@router.get(
    "/vendor/{vendor_id}",
    description="gets the sales made through a vendor owned by the current user: their numbers and the top products",
    response_model=StatsOut,
    responses={
        401: {"model": BadTokenResponse},
        404: {"model": VendorDoesNotExistResponse}
    }
)
@cache.page(ttl=config.CACHE_TTL_SHORT, private=True)
def vendor_stats(vendor_id: int, current_user_id: CurrentUsersId, session: DbSession, limit: Limit = stats_service.DEFAULT_LIMIT):
    return stats_service.get(session, user_id=current_user_id, vendor_id=vendor_id, limit=limit)
