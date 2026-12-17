from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, ForeignKey, SmallInteger
from sqlalchemy.orm import Mapped, mapped_column

from ecommerce.core import Base
from ecommerce.products.models import ProductOut
from ecommerce.vendors.models import VendorOut


# [---- database models ----]
class CartItem(Base):
    __tablename__ = "cart_items"
    
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), primary_key=True)
    count: Mapped[int] = mapped_column(SmallInteger)

# [---- logic models ----]
class CartAddOut(BaseModel):
    product: ProductOut
    count: int

class CartPageOut(BaseModel):
    count: int
    total: int
    items: list[CartPageItems]

class CartPageItems(BaseModel):
    vendor: VendorOut
    items: list[CartPageProducts]

class CartPageProducts(BaseModel):
    product: ProductOut
    count: int

# tree
class CartTree(BaseModel):
    count: int
    total: int
    items: list[CartTreeItem]

class CartTreeItem(BaseModel):
    vendor: VendorOut
    items: list[CartTreeProduct]

class CartTreeProduct(BaseModel):
    product: ProductOut
    count: int

# [---- error models ----]
class CantAddProductDetails(BaseModel):
    reason: Literal["same_owners", "out_of_stock"]

class CantAddProductResponse(BaseModel):
    code:str = Field("cart.add")
    msg:str = Field("this product is not available in cart")
    details: CantAddProductDetails

class ProductNotInCartResponse(BaseModel):
    code:str = Field("cart.remove")
    msg:str = Field("this product is not available in cart")