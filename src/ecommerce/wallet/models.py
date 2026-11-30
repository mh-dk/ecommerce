from pydantic import BaseModel

# [---- logic models ----]
class DepositIn(BaseModel):
    amount: int

class WithdrawIn(BaseModel):
    amount: int