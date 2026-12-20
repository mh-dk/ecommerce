from typing import Any

from ecommerce.cart.models import CantAddProductDetails
from ecommerce.exceptions import ServiceError


class CantAddProduct(ServiceError[CantAddProductDetails]):
    status_code = 403
    error_code = "cart.add"
    msg_template = "cant add this product to cart"

class ProductNotInCart(ServiceError[Any]):
    status_code = 404
    error_code = "cart.remove"
    msg_template = "this product is not available in cart"