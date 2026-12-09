from typing import Annotated

from fastapi import APIRouter, Query

from ecommerce.auth.models import BadTokenResponse
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId

from . import service as product_service
from .models import (
    CreateAccessDeniedResponse,
    ProductIn,
    ProductNotFoundResponse,
    ProductOut,
    ProductPQuery,
)

router = APIRouter()

@router.post(
    "/",
    description="creates a product",
    response_model=ProductOut,
    responses={
        403: {"model": CreateAccessDeniedResponse},
        401: {"model": BadTokenResponse}
    }
)
def create_product(product_in: ProductIn, current_user_id: CurrentUsersId, session: DbSession):
    return product_service.create(product_in, current_user_id, session)

@router.get(
    "/p",
    description="performs a pagination on products"
)
def product_pagination(query: Annotated[ProductPQuery, Query()], session: DbSession):
    return product_service.pagination(query, session)

@router.get(
    "/{id}",
    description="product info by id",
    response_model=ProductOut,
    responses={
        403: {"model": ProductNotFoundResponse}
    }
)
def get_product_by_id(id: int, session: DbSession):
    return product_service.get_or_raise(id, session)
