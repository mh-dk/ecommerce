from sqlalchemy import select
from sqlalchemy.orm import Session
from ecommerce.users.models import (
    User
)
from ecommerce.products.models import (
    Product
)
from ecommerce.vendors.models import (
    Vendor
)
from ecommerce.vendors import service as vendors_service

def get(id: int, session: Session):
    row = session.query(Vendor, User).join(
        User, Vendor.owner_id == User.id
    ).where(Vendor.id == id).first()
    if not row:
        vendors_service.raise_not_found(id)

    vendor, owner = row
    top_products = (
        session.query(Product)
        .order_by(Product.rating)
        .limit(20)
    ).all()

    return {
        "vendor": vendor,
        "top_products": top_products,
        "owner": owner
    }