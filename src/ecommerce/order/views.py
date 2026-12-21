from typing import Annotated

from fastapi import APIRouter, Query

from ecommerce.auth.models import BadTokenResponse
from ecommerce.cache import lib as cache
from ecommerce.cache.models import Groups
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId
from ecommerce.vendors.models import VendorDoesNotExistResponse

from . import service as order_service
from .models import (
    CancelIn,
    EmptyCartResponse,
    InsufficientCreditResponse,
    InsufficientStockResponse,
    InvalidCancellationResponse,
    InvalidConfirmationResponse,
    OrderNotFoundResponse,
    OrderOut,
    OrderPBody,
    OrderPQuery,
    VendorOrderOut,
    VendorOrderPBody,
    VendorOrderPQuery,
)

router = APIRouter(route_class=cache.CachedRoute)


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
@cache.page(groups=(Groups.ORDERS,), private=True)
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
# the cards of the vendors are on the page: it is built again when one of them changes
@cache.page(groups=(Groups.ORDER,), private=True, related=cache.cards(Groups.VENDOR, "vendors", "vendor"))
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


@router.get(
    "/vendor/{vendor_id}/p",
    description="Searches and paginates the orders sent to a vendor owned by the current user.",
    response_model=VendorOrderPBody,
    responses={
        401: {"model": BadTokenResponse},
        404: {"model": VendorDoesNotExistResponse},
    },
)
@cache.page(groups=(Groups.VENDOR_ORDERS,), private=True)
def vendor_order_pagination(
    vendor_id: int,
    query: Annotated[VendorOrderPQuery, Query()],
    current_user_id: CurrentUsersId,
    session: DbSession,
):
    return order_service.pagination(query, current_user_id, session, vendor_id=vendor_id)


@router.get(
    "/vendor/{vendor_id}/{order_id}",
    description="Gets the slice of an order that was sent to a vendor owned by the current user.",
    response_model=VendorOrderOut,
    responses={
        401: {"model": BadTokenResponse},
        404: {"model": OrderNotFoundResponse},
    },
)
@cache.page(groups=(Groups.ORDER, Groups.VENDOR_ORDERS), private=True)
def get_order_for_vendor(
    order_id: int,
    vendor_id: int,
    current_user_id: CurrentUsersId,
    session: DbSession,
):
    return order_service.get_for_user(order_id, current_user_id, session, vendor_id=vendor_id)


@router.post(
    "/vendor/{vendor_id}/{order_id}/confirm",
    description="Confirms the slice of an order sent to a vendor owned by the current user, paying the vendor its share.",
    response_model=VendorOrderOut,
    responses={
        401: {"model": BadTokenResponse},
        404: {"model": OrderNotFoundResponse},
        409: {"model": InvalidConfirmationResponse},
    },
)
def confirm_order(
    order_id: int,
    vendor_id: int,
    current_user_id: CurrentUsersId,
    session: DbSession,
):
    return order_service.confirm(order_id, current_user_id, session, vendor_id=vendor_id)


@router.post(
    "/vendor/{vendor_id}/{order_id}/cancel",
    description="Cancels the slice of an order sent to a vendor owned by the current user. The reason is shown to the buyer.",
    response_model=VendorOrderOut,
    responses={
        401: {"model": BadTokenResponse},
        404: {"model": OrderNotFoundResponse},
        409: {"model": InvalidCancellationResponse},
    },
)
def cancel_order_for_vendor(
    order_id: int,
    vendor_id: int,
    model: CancelIn,
    current_user_id: CurrentUsersId,
    session: DbSession,
):
    return order_service.cancel(
        order_id, current_user_id, session, vendor_id=vendor_id, reason=model.reason
    )
