from decimal import Decimal
from typing import Annotated
from fastapi import APIRouter, Query
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId
from .models import (
    InvalidRateResponse
)
from . import service as rating_service

router = APIRouter()

@router.post(
    "/{product_id}",
    description="submit a rating for product. rewrites if rating already exists",
    responses={
        403: {"model": InvalidRateResponse}
    }
)
def submit_a_rating_for_product(
    product_id: int, 
    rate: Annotated[
        Decimal,
        Query(decimal_places=0)
    ],
    current_user_id: CurrentUsersId, 
    db_session: DbSession
):
    return {
        "rating": rating_service.submit(
                current_user_id, 
                product_id, 
                rate,
                db_session
            )
        }