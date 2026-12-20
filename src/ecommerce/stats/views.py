from typing import Annotated

from fastapi import APIRouter, Query

from ecommerce.auth.models import BadTokenResponse
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId
from ecommerce.vendors.models import VendorDoesNotExistResponse

from . import service as stats_service
from .models import PlatformStatsOut, StatsOut

router = APIRouter()

type Limit = Annotated[int, Query(ge=1, le=100)]

@router.get(
    "/platform",
    description="gets the sales of the whole platform: their numbers, the top products and the sales of every city and province",
    response_model=PlatformStatsOut,
    responses={
        401: {"model": BadTokenResponse}
    }
)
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
def vendor_stats(vendor_id: int, current_user_id: CurrentUsersId, session: DbSession, limit: Limit = stats_service.DEFAULT_LIMIT):
    return stats_service.get(session, user_id=current_user_id, vendor_id=vendor_id, limit=limit)
