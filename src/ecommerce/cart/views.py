from fastapi import APIRouter
from ecommerce.auth.models import (
    BadTokenResponse
)
from ecommerce.core import DbSession
from ecommerce.cart.models import (
    CantAddProductResponse,
    CartAddOut,
    CartPageOut
)
from ecommerce.users.dependencies import (
    CurrentUsersId
)
from . import service as cart_service

router = APIRouter()

@router.get(
    "/", 
    response_model=CartPageOut,
    responses={
        401: {"model": BadTokenResponse}
    }
)
def cart_page(current_user_id: CurrentUsersId, db_session: DbSession):
    return cart_service.get_page(current_user_id, db_session)

@router.get(
    "/count",
    responses={
        401: {"model": BadTokenResponse}
    }
)
def number_of_items_in_cart(current_user_id: CurrentUsersId, db_session:DbSession):
    return cart_service.count(current_user_id, db_session)

@router.get(
    "/{product_id}",
    responses={
        401: {"model": BadTokenResponse}
    }
)
def number_of_this_product_in_cart(product_id: int, current_user_id: CurrentUsersId, db_session:DbSession):
    return {
        "count": cart_service.count(current_user_id, db_session, product_id)
    }

@router.post(
    "/{product_id}", 
    response_model=CartAddOut,
    responses={
        401: {"model": BadTokenResponse},
        403: {"model": CantAddProductResponse}
    }
)
def add_product_to_cart(product_id: int, current_user_id: CurrentUsersId, db_session: DbSession):
    return cart_service.add(current_user_id, product_id, db_session)

@router.delete(
    "/",
    responses={
        401: {"model": BadTokenResponse}
    }
)
def clear_the_cart(current_user_id: CurrentUsersId, db_session: DbSession, product_id: int | None = None):
    cart_service.clear(current_user_id, db_session, product_id)
    return {
        "count": cart_service.count(current_user_id, db_session)
    }

@router.delete(
    "/{product_id}",
    responses={
        401: {"model": BadTokenResponse}
    }
)
def remove_product_from_cart(product_id: int, current_user_id: CurrentUsersId, db_session: DbSession):
    return {
        "count": cart_service.remove(current_user_id, product_id, db_session)
    }