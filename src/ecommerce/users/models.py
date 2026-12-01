from typing import Literal
from datetime import datetime
from argon2.exceptions import VerifyMismatchError
from pydantic import BaseModel
from sqlalchemy import BigInteger, String, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from ecommerce.core import Base, ph

# [---- orm models ----]
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    firstname: Mapped[str] = mapped_column(String(100))
    lastname: Mapped[str] = mapped_column(String(100))
    phone_number: Mapped[str] = mapped_column(String(15), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), nullable=True)
    balance: Mapped[int] = mapped_column(BigInteger, default=0)
    singed_up_at: Mapped[datetime] = mapped_column(DateTime(True), server_default=func.now())
    password_hash = mapped_column(Text)

    def verify_password(self, input: str):
        try:
            return ph.verify(self.password_hash, input)
        except VerifyMismatchError:
            return False

# [---- logic models ----]
class UserIn(BaseModel):
    firstname: str
    lastname: str
    phone_number: str
    email: str | None = None
    password: str

class UserOut(BaseModel):
    id: int
    firstname: str
    lastname: str
    singed_up_at: datetime

# [---- error models ----]
class UserNotFoundDetails(BaseModel):
    indicator: Literal["id"] | Literal["phone"]
    value: int | str

class DuplicatePhoneNumberDetails(BaseModel):
    value: str

class UserNotFoundResponse(BaseModel):
    code: str = "user.not_found"
    msg: str = "no user with {indicator} {value} was found."
    details: UserNotFoundDetails

class DuplicatePhoneNumberResponse(BaseModel):
    code: str = "user.duplicate_phone"
    msg: str = "a user with this phone number already exists."
    details: DuplicatePhoneNumberDetails