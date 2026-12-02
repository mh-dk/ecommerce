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

@router.get(
    "/",
    description="gets the current user's wallet page",
)
def wallet_page(current_user_id: CurrentUsersId, session: DbSession):
    return {
        "balance": wallet_service.amount(current_user_id, session)
    }

@router.post(
    "/deposit",
    description="deposits credit into the current user's wallet",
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

@router.post(
    "/withdraw",
    description="withdraws credit from the current user's wallet",
)
def withdraw_from_wallet(
    current_user_id: CurrentUsersId, 
    model: WithdrawIn,
    session: DbSession
):
    wallet_service.withdraw(current_user_id, model, session)

@router.get(
    "/amount",
    description="gets the amount of credit in the current user's wallet",
)
def amount_of_money_in_the_wallet(current_user_id: CurrentUsersId, session: DbSession):
    return wallet_service.amount(current_user_id, session)