from typing import Annotated

from fastapi import APIRouter, Query

from ecommerce.auth.models import BadTokenResponse
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId

from . import service as order_service
from .models import (
    EmptyCartResponse,
    InsufficientCreditResponse,
    InsufficientStockResponse,
    InvalidCancellationResponse,
    OrderNotFoundResponse,
    OrderOut,
    OrderPBody,
    OrderPQuery,
)

router = APIRouter()


@router.post(
    "/checkout",
    response_model=OrderOut,
    responses={
        400: {"model": EmptyCartResponse},
        401: {"model": BadTokenResponse},
        403: {"model": InsufficientCreditResponse},
        409: {"model": InsufficientStockResponse},
    },
)
def checkout(
    current_user_id: CurrentUsersId,
    session: DbSession,
):
    return order_service.checkout(current_user_id, session)


@router.get(
    "/p",
    description="Searches and paginates the current user's orders by order ID, product title, or vendor name.",
    response_model=OrderPBody,
)
def order_pagination(
    query: Annotated[OrderPQuery, Query()],
    current_user_id: CurrentUsersId,
    session: DbSession,
):
    return order_service.pagination(query, current_user_id, session)


@router.get(
    "/{order_id}",
    response_model=OrderOut,
    responses={
        401: {"model": BadTokenResponse},
        404: {"model": OrderNotFoundResponse},
    },
)
def get_order(
    order_id: int,
    current_user_id: CurrentUsersId,
    session: DbSession,
):
    return order_service.get_for_user(order_id, current_user_id, session)


@router.post(
    "/{order_id}/cancel",
    response_model=OrderOut,
    responses={
        401: {"model": BadTokenResponse},
        404: {"model": OrderNotFoundResponse},
        409: {"model": InvalidCancellationResponse},
    },
)
def cancel_order(
    order_id: int,
    current_user_id: CurrentUsersId,
    session: DbSession,
):
    return order_service.cancel(order_id, current_user_id, session)
