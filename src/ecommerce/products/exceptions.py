from ecommerce.exceptions import ServiceError
from ecommerce.products.models import (
    CreateAccessDeniedDetails,
    ProductNotFoundDetails
)

class ProductNotFound(ServiceError[ProductNotFoundDetails]):
    status_code = 404
    error_code = "product.not_found"
    msg_template = "no product with {0} {1} was found"

class CreateAccessDenied(ServiceError[CreateAccessDeniedDetails]):
    status = 403
    error_code = "product.create_access_denied"
    msg_template = "this user cant create product for vendor {0}"