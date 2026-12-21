from fastapi import APIRouter

from ecommerce.cache import lib as cache
from ecommerce.cache.models import Groups
from ecommerce.core import DbSession
from ecommerce.product_page import service
from ecommerce.product_page.models import (
    ProductPageOut,
)
from ecommerce.products.models import ProductNotFoundResponse

router = APIRouter(route_class=cache.CachedRoute)

@router.get(
    "/{id}",
    description="products page",
    response_model=ProductPageOut,
    responses={
        404: {"model": ProductNotFoundResponse},
    }
)
# the card of the vendor is on the page: it is built again when the vendor changes
@cache.page(groups=(Groups.PRODUCT,), related=cache.cards(Groups.VENDOR, "vendor"))
def products_page(id: int, session: DbSession):
    return service.get(id, session)