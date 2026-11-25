from fastapi import APIRouter
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId
from .models import (
    ProductIn, 
    ProductOut
)
from . import service as product_service

router = APIRouter()

@router.post("/", response_model=ProductOut)
def create_product(product_in: ProductIn, current_user_id: CurrentUsersId, session: DbSession):
    return product_service.create(product_in, current_user_id, session)

@router.get("/{id}", response_model=ProductOut)
def get_product_by_id(id: int, session: DbSession):
    return product_service.get_or_raise(id, session)