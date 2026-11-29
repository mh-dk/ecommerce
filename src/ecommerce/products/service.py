from sqlalchemy.orm import Session
from ecommerce.vendors import service as vendors_service
from ecommerce.users.models import User
from .models import (
    CreateAccessDeniedDetails,
    Product,
    ProductNotFoundDetails,
    ProductIn,
)
from .exceptions import (
    CreateAccessDenied, 
    ProductNotFound
)

def get(product_id: int, session: Session):
    return session.get(Product, product_id)

def get_or_raise(product_id: int, session: Session):
    product = get(product_id, session)

    if not product:
        raise ProductNotFound("id", product_id).add_details(
            ProductNotFoundDetails(
                indicator="id",
                value=product_id
            )
        )

    return product

def get_by_vendor(vendor_id: int, session: Session):
    return session.query(Product).where(Product.vendor_id == vendor_id).all()

def create(product_in: ProductIn, user_id: int, session: Session):
    vendor = vendors_service.get_or_raise(product_in.vendor_id, session)
    if not (vendor.owner_id == user_id):
        raise CreateAccessDenied(vendor.id).add_details(
            CreateAccessDeniedDetails(
                reason="vendor",
                value=vendor.id
            )
        )
    vendor.products_count += 1

    product = Product(
        vendor_id=vendor.id,
        description=product_in.description,
        price=product_in.price,
        stock=product_in.stock,
    )

    session.add(product)
    session.flush()

    return product