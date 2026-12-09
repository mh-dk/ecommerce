from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from ecommerce.core import Base
from ecommerce.pagination.models import PBody, PQuery


# [---- orm models ----]
class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    vendor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("vendors.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text)
    images_folder: Mapped[str] = mapped_column(String(500))
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False, server_default="0.0")
    ratings_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(True), server_default=func.now())

# [---- logic models ----]
class ProductIn(BaseModel):
    vendor_id: int
    title: str
    description: str | None = None
    price: int
    stock: int

class ProductOut(BaseModel):
    id: int
    vendor_id: int
    title: str
    price: int
    stock: int
    rating: float
    ratings_count: int
    created_at: datetime

type ProductPSort = Literal["most_relatable", "cheapest", "most_expensive", "rating"]

class ProductPFilter(BaseModel):
    province: str | None = None
    city: str | None = None
    price_start: int | None = None
    price_end: int | None = None
    available: bool | None = None

class ProductPQuery(PQuery[ProductPSort, ProductPFilter]):
    pass

class ProductPBody(PBody[ProductOut, ProductPFilter]):
    pass

# [---- error models ----]
class ProductNotFoundDetails(BaseModel):
    indicator: Literal["id", "vendor"]
    value: int

class CreateAccessDeniedDetails(BaseModel):
    reason: Literal["vendor"]
    value: int | str

class CreateAccessDeniedResponse(BaseModel):
    code: str = Field("product.create_access_denied")
    msg: str = Field("this user cant create product for vendor [vendor_id]")
    detils: CreateAccessDeniedDetails

class ProductNotFoundResponse(BaseModel):
    code: str = Field("product.not_found")
    msg: str = Field("no product with {indicator} {value} was found")
    details: ProductNotFoundDetails