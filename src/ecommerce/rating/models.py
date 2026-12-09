from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import DECIMAL, BigInteger, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from ecommerce.core import Base


# [---- orm models ----]
class Rating(Base):
    __tablename__ = "ratings"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), primary_key=True)
    rate: Mapped[Decimal] = mapped_column(DECIMAL(2, 1))

# [---- error models ----]
class InvalidRateResponse(BaseModel):
    code:str = Field("rating.invalid_rate")
    msg: str = Field("rate must be between {min} and {max}")