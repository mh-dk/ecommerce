from fastapi import APIRouter

from ecommerce.auth.models import BadTokenResponse
from ecommerce.cache import lib as cache
from ecommerce.cache.models import Groups
from ecommerce.core import DbSession
from ecommerce.users.models import UserNotFoundResponse, UserOut

from . import service as users_service
from .dependencies import CurrentUser

router = APIRouter(route_class=cache.CachedRoute)

@router.get(
    "/me",
    description="gets current authenticated user",
    response_model=UserOut,
    responses={
        401: {"model": BadTokenResponse}
    }
)
@cache.page(groups=(Groups.USER,), private=True)
def get_current_user(current_user: CurrentUser):
    return current_user

@router.get(
    "/me/balance",
    description="gets the current authenticated user's balance",
    responses={
        401: {"model": BadTokenResponse},
    }
)
def get_current_users_balance(current_user: CurrentUser):
    return {
        "balance": current_user.balance
    }

@router.get(
    "/{id}",
    description="gets a user by id",
    response_model=UserOut,
    responses={
        404: {"model": UserNotFoundResponse}
    }
)
@cache.page(groups=(Groups.USER,), ids={"user_id": "{id}"})
def get_user_by_id(id: int, session:DbSession):
    return users_service.get_or_raise(id, session)
    