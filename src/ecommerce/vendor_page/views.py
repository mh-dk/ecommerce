from fastapi import APIRouter

from ecommerce import config
from ecommerce.cache import lib as cache
from ecommerce.cache.models import Groups
from ecommerce.core import DbSession
from ecommerce.vendor_page import service
from ecommerce.vendor_page.models import (
    VendorPageOut,
)
from ecommerce.vendors.models import VendorDoesNotExistResponse

router = APIRouter(route_class=cache.CachedRoute)

@router.get(
    "/{id}",
    description="gets a vendor page by vendor id",
    response_model=VendorPageOut,
    responses={
        404: {"model": VendorDoesNotExistResponse}
    }
)
# which products are the top ones is of the whole platform, so that may lag behind. the
# products themselves, as the vendor and its owner, are shown as they are now
@cache.page(
    ttl=config.CACHE_TTL_SHORT,
    groups=(Groups.VENDOR,),
    related=cache.cards(Groups.PRODUCT, "top_products"),
)
def vendor_page(id: int, session: DbSession):
    return service.get(id, session)