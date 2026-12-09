from ecommerce.exceptions import ServiceError


class NotEnoughCredit(ServiceError):
    status_code=403
    error_code="wallet.not_enough_credit"
    msg_template="you do not have enough credit in your wallet to withdraw"