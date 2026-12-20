from typing import Any

from ecommerce.exceptions import ServiceError

from .models import (
    EmptyCartDetails,
    InsufficientCreditDetails,
    InsufficientStockDetails,
    InvalidCancellationDetails,
    InvalidConfirmationDetails,
)


class EmptyCart(ServiceError[EmptyCartDetails]):
    status_code = 400
    error_code = "order.empty_cart"
    msg_template = "the cart is empty"


class InsufficientCredit(ServiceError[InsufficientCreditDetails]):
    status_code = 403
    error_code = "order.insufficient_credit"
    msg_template = "the wallet balance is not enough"


class InsufficientStock(ServiceError[InsufficientStockDetails]):
    status_code = 409
    error_code = "order.insufficient_stock"
    msg_template = "one or more cart products do not have enough stock"


class OrderNotFound(ServiceError[Any]):
    status_code = 404
    error_code = "order.not_found"
    msg_template = "no order with this id was found"


class InvalidCancellation(ServiceError[InvalidCancellationDetails]):
    status_code = 409
    error_code = "order.cancel_invalid"
    msg_template = "this order cannot be cancelled"


class InvalidConfirmation(ServiceError[InvalidConfirmationDetails]):
    status_code = 409
    error_code = "order.confirm_invalid"
    msg_template = "this order cannot be confirmed"
