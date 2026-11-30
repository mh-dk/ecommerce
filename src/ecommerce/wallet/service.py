from sqlalchemy import update
from sqlalchemy.orm import Session
from ecommerce.users.models import (
    User
)
from ecommerce.wallet.exceptions import NotEnoughCredit
from ecommerce.wallet.models import (
    DepositIn,
    WithdrawIn
)

def amount(user_id: int, session: Session):
    row = session.query(User.balance).where(User.id==user_id).first()
    if not row:
        return 0
    balance = row[0]
    return balance

def deposit(user_id: int, model: DepositIn, session: Session):
    session.execute(
        update(User)
        .where(User.id == user_id)
        .values(balance=User.balance + model.amount)
    )

def withdraw(user_id:int, model: WithdrawIn, session: Session):
    balance = amount(user_id, session)

    if model.amount > balance:
        raise NotEnoughCredit()

    session.execute(
            update(User)
            .where(User.id == user_id)
            .values(balance=User.balance - model.amount)
        )