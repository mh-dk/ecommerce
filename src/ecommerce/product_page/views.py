from fastapi import APIRouter
from ecommerce.core import DbSession
from ecommerce.products.models import (
    ProductNotFoundResponse
)
from ecommerce.product_page.models import (
    ProductPageOut,
)
from ecommerce.product_page import service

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