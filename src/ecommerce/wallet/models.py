from pydantic import BaseModel, Field


# [---- logic models ----]
class DepositIn(BaseModel):
    amount: int

class WithdrawIn(BaseModel):
    amount: int

# [---- error models ----]
class NotEnoughCreditResponse(BaseModel):
    code: str = Field("wallet.not_enough_credit")
    msg: str = Field("you do not have enough credit in your wallet to withdraw")