from fastapi import APIRouter
from ecommerce.core import DbSession
from ecommerce.product_page.models import (
    ProductPageOut
)
from ecommerce.product_page import service

router = APIRouter()

@router.get("/{id}", response_model=ProductPageOut)
def products_page(id: int, session: DbSession):
    return service.get(id, session)