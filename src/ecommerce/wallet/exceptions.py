from typing import Any

from ecommerce.exceptions import ServiceError


class NotEnoughCredit(ServiceError[Any]):
    status_code=403
    error_code="wallet.not_enough_credit"
    msg_template="you do not have enough credit in your wallet to withdraw"