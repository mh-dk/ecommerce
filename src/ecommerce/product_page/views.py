from fastapi import APIRouter

from ecommerce.core import DbSession
from ecommerce.product_page import service
from ecommerce.product_page.models import (
    ProductPageOut,
)
from ecommerce.products.models import ProductNotFoundResponse

router = APIRouter()

@router.get(
    "/{id}",
    description="products page",
    response_model=ProductPageOut,
    responses={
        404: {"model": ProductNotFoundResponse},
    }
)
def products_page(id: int, session: DbSession):
    return service.get(id, session)