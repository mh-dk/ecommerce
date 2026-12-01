from fastapi import APIRouter
from ecommerce.auth.models import BadTokenResponse
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUsersId
from ecommerce.wallet.models import (
    DepositIn,
    NotEnoughCreditResponse, 
    WithdrawIn
)
from . import service as wallet_service

router = APIRouter()

@router.get("/")
def wallet_page(current_user_id: CurrentUsersId, session: DbSession):
    return {
        "balance": wallet_service.amount(current_user_id, session)
    }

@router.post(
    "/deposit",    
    responses={
        401: {"model": BadTokenResponse},
        403: {"model": NotEnoughCreditResponse}
    }
)
def deposit_from_wallet(
    current_user_id: CurrentUsersId,
    model: DepositIn,
    session: DbSession
):
    wallet_service.deposit(current_user_id, model, session)

@router.post("/withdraw")
def withdraw_from_wallet(
    current_user_id: CurrentUsersId, 
    model: WithdrawIn,
    session: DbSession
):
    wallet_service.withdraw(current_user_id, model, session)

@router.get("/amount")
def amount_of_money_in_the_wallet(current_user_id: CurrentUsersId, session: DbSession):
    return wallet_service.amount(current_user_id, session)