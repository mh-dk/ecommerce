from fastapi import APIRouter
from ecommerce.auth.models import (
    BadTokenResponse
)
from ecommerce.core import DbSession
from ecommerce.users.models import UserNotFoundResponse, UserOut
from .dependencies import (
    CurrentUser
)
from . import service as users_service

router = APIRouter()

@router.get(
    "/me",
    description="gets current authenticated user",
    response_model=UserOut,
    responses={
        401: {"model": BadTokenResponse}
    }
)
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
def get_user_by_id(id: int, session:DbSession):
    return users_service.get_or_raise(id, session)
    