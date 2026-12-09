from typing import Literal

from pydantic import BaseModel, Field


# [---- logic models ----]
class AuthToken(BaseModel):
    type: Literal["bearer"]
    token: str

class LoginForm(BaseModel):
    phone: str
    password: str

# [---- error models ----]
class WrongCredentialsResponse(BaseModel):
    code:str = Field("auth.wrong_credentials")
    msg:str = Field("wrong phone number or password.")

class BadTokenResponse(BaseModel):
    code:str = Field("auth.bad_token")
    msg:str = Field("token invalid, expiered or missing")