import pytest

from ecommerce.wallet import service as wallet_service
from ecommerce.wallet.exceptions import NotEnoughCredit
from ecommerce.wallet.models import DepositIn, WithdrawIn


def test_amount_of_a_missing_user(session):
    assert wallet_service.amount(999, session) == 0


def test_amount_returns_the_balance(session, make_user):
    user = make_user(phone="09120000070", balance=120)

    assert wallet_service.amount(user.id, session) == 120


def test_deposit_adds_to_the_balance(session, make_user):
    user = make_user(phone="09120000071", balance=100)

    wallet_service.deposit(user.id, DepositIn(amount=50), session)

    assert wallet_service.amount(user.id, session) == 150


def test_withdraw_subtracts_from_the_balance(session, make_user):
    user = make_user(phone="09120000072", balance=100)

    wallet_service.withdraw(user.id, WithdrawIn(amount=40), session)

    assert wallet_service.amount(user.id, session) == 60


def test_withdrawing_the_whole_balance_is_allowed(session, make_user):
    user = make_user(phone="09120000073", balance=40)

    wallet_service.withdraw(user.id, WithdrawIn(amount=40), session)

    assert wallet_service.amount(user.id, session) == 0


def test_withdrawing_more_than_the_balance_fails(session, make_user):
    user = make_user(phone="09120000074", balance=10)

    with pytest.raises(NotEnoughCredit):
        wallet_service.withdraw(user.id, WithdrawIn(amount=11), session)

    assert wallet_service.amount(user.id, session) == 10
