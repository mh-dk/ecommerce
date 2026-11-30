from sqlalchemy import select
from sqlalchemy.orm import Session
from ecommerce.products.models import (
    Product
)
from ecommerce.products import service as products_service
from ecommerce.vendors.models import (
    Vendor
)

def get(id: int, session: Session):
    row = session.query(Product, Vendor).join(
        Vendor,
        Product.vendor_id == Vendor.id
    ).where(Product.id == id).first()
    if not row:
        products_service.raise_not_found(id)

    product, vendor = row[0], row[1]

    return {
        "product": product,
        "vendor": vendor
    }