from ecommerce.exceptions import ServiceError


class InvalidRate(ServiceError):
    status_code=403
    error_code="rating.invalid_rate"
    msg_template="rate must be between {0} and {1}"