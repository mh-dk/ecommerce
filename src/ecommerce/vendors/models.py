from typing import Literal
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel
from sqlalchemy import DECIMAL, BigInteger, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column
from ecommerce.core import Base
from ecommerce.pagination.models import (
    PBody,
    PQuery
)

# [---- orm models ----]
class Vendor(Base):
    __tablename__ = "vendors"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    city: Mapped[str] = mapped_column(String(20), ForeignKey("cities.name"), nullable=False)
    province: Mapped[str] = mapped_column(String(20), ForeignKey("provinces.name"), nullable=False)
    rating: Mapped[Decimal] = mapped_column(DECIMAL(3, 2), server_default="0.0")
    products_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_ratings: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(True), server_default=func.now())

# [---- logic models ----]
class VendorIn(BaseModel):
    name: str
    city: str
    province: str

class VendorOut(BaseModel):
    id: int
    name: str
    owner_id: int
    city: str
    province: str
    products_count: int
    rating: float
    total_ratings: int
    created_at: datetime

type VendorPSort = Literal["most_relatable", "rating"]

class VendorPFilter(BaseModel):
    province: str | None = None
    city: str | None = None

class VendorPQuery(PQuery[VendorPSort, VendorPFilter]):
    pass

class VendorPBody(PBody[VendorOut, VendorPFilter]):
    pass

# [---- error models ----]
class VendorDoesNotExistDetails(BaseModel):
    indicator: Literal["id", "owner"]
    value: int | str

class VendorDoesNotExistResponse(BaseModel):
    code: str = "vendor.not_exists"
    msg: str = "no vendor with {indicator} {value} exists"
    details: VendorDoesNotExistDetails