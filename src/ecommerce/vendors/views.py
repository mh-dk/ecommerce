from typing import Annotated

from fastapi import APIRouter, Query

from ecommerce import config
from ecommerce.cache import lib as cache
from ecommerce.cache.models import Groups
from ecommerce.core import DbSession
from ecommerce.products import service as products_service
from ecommerce.products.models import ProductOut
from ecommerce.users.dependencies import CurrentUser, CurrentUsersId

from . import service as vendors_service
from .models import VendorIn, VendorOut, VendorPQuery

router = APIRouter(route_class=cache.CachedRoute)

@router.get(
    "/p",
    description="performs pagination on vendors",
)
# which vendors a search lists, and in what order, may lag behind. the vendors on the page
# are shown as they are now
@cache.page(
    ttl=config.CACHE_TTL_SHORT,
    groups=(Groups.VENDORS,),
    related=cache.cards(Groups.VENDOR, "p", "items"),
)
def vendor_pagination(query: Annotated[VendorPQuery, Query()], session: DbSession):
    return vendors_service.pagination(query, session)

@router.get(
    "/{id}",
    description="gets a vendor by id",
    response_model=VendorOut,
)
@cache.page(groups=(Groups.VENDOR,))
def vendor_by_id(id: int, session: DbSession):
    return vendors_service.get_or_raise(id, session)

@router.get(
    "/{id}/products",
    description="gets products owned by a vendor",
    response_model=list[ProductOut],
)
@cache.page(groups=(Groups.VENDOR_PRODUCTS,))
def vendors_products(id: int, session:DbSession):
    return products_service.get_by_vendor(id, session)

@router.get(
    "/owner/me",
    description="gets vendors owned by the current authenticated user",
    response_model=list[VendorOut],
)
@cache.page(groups=(Groups.OWNED_VENDORS,), private=True)
def current_users_vendor(current_user_id: CurrentUsersId, session: DbSession):
    return vendors_service.get_by_owner(current_user_id, session)

@router.get(
    "/owner/{owner_id}",
    description="gets vendors owned by a specified user",
    response_model=list[VendorOut],
)
@cache.page(groups=(Groups.OWNED_VENDORS,), ids={"user_id": "{owner_id}"})
def vendor_by_owner(owner_id: int, session: DbSession):
    return vendors_service.get_by_owner(owner_id, session)

@router.post(
    "/",
    description="creates a vendor",
    response_model=VendorOut,
)
def create_vendor(vendor_in: VendorIn, current_user: CurrentUser, session: DbSession):
    return vendors_service.create(
        vendor_in,
        current_user,
        session
    )