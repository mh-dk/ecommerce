from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Enum, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ecommerce.core import Base
from ecommerce.pagination.models import PBody, PQuery
from ecommerce.vendors.models import VendorOut

OrderStatus = Literal["pending", "paid", "cancelled"]


# [---- database models ----]
class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[OrderStatus] = mapped_column(String(20), nullable=False, default="paid")
    total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(True), nullable=False, server_default=func.now())
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(True), nullable=True)

    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orders.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), nullable=False)
    vendor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("vendors.id"), nullable=False)
    product_title: Mapped[str] = mapped_column(String(300), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total: Mapped[int] = mapped_column(BigInteger, nullable=False)

    order: Mapped[Order] = relationship(back_populates="items")


# [---- logic models ----]
class OrderItemOut(BaseModel):
    id: int
    product_id: int
    vendor_id: int
    product_title: str
    quantity: int
    unit_price: int
    line_total: int


class OrderVendorOut(BaseModel):
    vendor: VendorOut
    items: list[OrderItemOut]


class OrderOut(BaseModel):
    id: int
    user_id: int
    status: OrderStatus
    total: int
    created_at: datetime
    cancelled_at: datetime | None
    items: list[OrderItemOut]
    vendors: list[OrderVendorOut]


class OrderSummaryOut(BaseModel):
    id: int
    status: OrderStatus
    total: int
    created_at: datetime
    cancelled_at: datetime | None
    items_count: int


class OrderPFilter(BaseModel):
    status: OrderStatus | None = None


type OrderPSort = Literal["newest", "oldest"]


class OrderPQuery(PQuery[OrderPSort, OrderPFilter]):
    p_start: int = Field(default=0, ge=0)
    p_size: int = Field(default=20, ge=1, le=100)


class OrderPBody(PBody[OrderSummaryOut, OrderPFilter]):
    pass


# [---- error models ----]
class EmptyCartDetails(BaseModel):
    reason: Literal["cart_empty"] = "cart_empty"


class EmptyCartResponse(BaseModel):
    code: str = Field("order.empty_cart")
    msg: str = Field("the cart is empty")
    details: EmptyCartDetails


class InsufficientCreditDetails(BaseModel):
    required: int
    available: int


class InsufficientCreditResponse(BaseModel):
    code: str = Field("order.insufficient_credit")
    msg: str = Field("the wallet balance is not enough")
    details: InsufficientCreditDetails


class InsufficientStockDetails(BaseModel):
    product_id: int
    requested: int
    available: int


class InsufficientStockResponse(BaseModel):
    code: str = Field("order.insufficient_stock")
    msg: str = Field("one or more cart products do not have enough stock")
    details: InsufficientStockDetails


class OrderNotFoundResponse(BaseModel):
    code: str = Field("order.not_found")
    msg: str = Field("no order with this id was found")


class InvalidCancellationDetails(BaseModel):
    status: str


class InvalidCancellationResponse(BaseModel):
    code: str = Field("order.cancel_invalid")
    msg: str = Field("this order cannot be cancelled")
    details: InvalidCancellationDetails
