from fastapi import APIRouter
from ecommerce.core import DbSession
from ecommerce.users.models import UserOut
from .dependencies import (
    CurrentUser
)
from . import service as users_service

router = APIRouter()

@router.get("/me", response_model=UserOut)
def get_current_user(current_user: CurrentUser):
    return current_user

@router.get("/me/balance")
def get_current_users_balance(current_user: CurrentUser):
    return {
        "balance": current_user.balance
    }

@router.get("/{id}", response_model=UserOut)
def get_user_by_id(id: int, session:DbSession):
    return users_service.by_id_or_raise(id, session)
    