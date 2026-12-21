from fastapi import APIRouter

from ecommerce.auth.models import BadTokenResponse
from ecommerce.cache import lib as cache
from ecommerce.cache.models import Groups
from ecommerce.cart.models import CantAddProductResponse, CartAddOut, CartPageOut
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId

from . import service as cart_service

router = APIRouter(route_class=cache.CachedRoute)

@router.get(
    "/",
    description="returns carts page",
    response_model=CartPageOut,
    responses={
        401: {"model": BadTokenResponse}
    }
)
# the cards of the vendors are on the page: it is built again when one of them changes
@cache.page(groups=(Groups.CART,), private=True, related=cache.cards(Groups.VENDOR, "items", "vendor"))
def cart_page(current_user_id: CurrentUsersId, db_session: DbSession):
    return cart_service.get_tree(current_user_id, db_session)

@router.get(
    "/count",
    description="how many items are in cart",
    responses={
        401: {"model": BadTokenResponse}
    }
)
@cache.page(groups=(Groups.CART,), private=True)
def number_of_items_in_cart(current_user_id: CurrentUsersId, db_session:DbSession):
    return cart_service.count(current_user_id, db_session)

@router.get(
    "/{product_id}",
    description="number of given product in the cart",
    responses={
        401: {"model": BadTokenResponse}
    }
)
@cache.page(groups=(Groups.CART,), private=True)
def number_of_this_product_in_cart(product_id: int, current_user_id: CurrentUsersId, db_session:DbSession):
    return {
        "count": cart_service.count(current_user_id, db_session, product_id)
    }

@router.post(
    "/{product_id}",
    description="adds a single unit of givin product to cart",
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
    description="clears the cart. if product_id is passed, clears the cart only from givin product",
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
    description="removes a single unit of givin product from cart",
    responses={
        401: {"model": BadTokenResponse}
    }
)
def remove_product_from_cart(product_id: int, current_user_id: CurrentUsersId, db_session: DbSession):
    return {
        "count": cart_service.remove(current_user_id, product_id, db_session)
    }