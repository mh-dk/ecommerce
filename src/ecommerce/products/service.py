from typing import Never

from sqlalchemy.orm import Session

from ecommerce.vendors import service as vendors_service
from ecommerce.vendors.models import Vendor

from .exceptions import CreateAccessDenied, ProductNotFound
from .models import (
    CreateAccessDeniedDetails,
    Product,
    ProductIn,
    ProductNotFoundDetails,
    ProductOut,
    ProductPBody,
    ProductPFilter,
    ProductPQuery,
)


def raise_not_found(id: int) -> Never:
    raise ProductNotFound("id", id).add_details(
        ProductNotFoundDetails(
            indicator="id",
            value=id
        )
    )

def get(product_id: int, session: Session) -> Product | None:
    return session.get(Product, product_id)

def get_or_raise(product_id: int, session: Session) -> Product:
    product = get(product_id, session)
    if not product:
        raise_not_found(product_id)
    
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
        title=product_in.title,
        description=product_in.description,
        price=product_in.price,
        stock=product_in.stock,
    )

    session.add(product)
    session.flush()

    return product

def pagination(
    query: ProductPQuery,
    session: Session,
) -> ProductPBody:
    product_filter = query.p_filter or ProductPFilter()
    filtered_query = session.query(Product).join(
        Vendor,
        Product.vendor_id == Vendor.id,
    )

    if query.p_q:
        filtered_query = filtered_query.filter(
            Product.title.ilike(f"%{query.p_q}%")
        )
    if product_filter.province is not None:
        filtered_query = filtered_query.filter(
            Vendor.province == product_filter.province
        )
    if product_filter.city is not None:
        filtered_query = filtered_query.filter(
            Vendor.city == product_filter.city
        )
    if product_filter.price_start is not None:
        filtered_query = filtered_query.filter(
            Product.price >= product_filter.price_start
        )
    if product_filter.price_end is not None:
        filtered_query = filtered_query.filter(
            Product.price <= product_filter.price_end
        )
    if product_filter.available is not None:
        if product_filter.available:
            stock_filter = Product.stock > 0
        else:
            stock_filter = Product.stock <= 0
        filtered_query = filtered_query.filter(stock_filter)

    sort = query.p_sort or "most_relatable"
    sort_columns = {
        "cheapest": Product.price,
        "most_expensive": Product.price,
        "rating": Product.rating,
    }

    if sort in sort_columns:
        column = sort_columns[sort]
        sort_direction = query.p_sort_dir
        if sort_direction is None:
            sort_direction = "asc" if sort == "cheapest" else "desc"
        ordering = column.asc() if sort_direction == "asc" else column.desc()
        filtered_query = filtered_query.order_by(ordering)

    total = filtered_query.count()
    products = (
        filtered_query
        .offset(query.p_start)
        .limit(query.p_size)
        .all()
    )

    return ProductPBody.model_validate(
        {
            "p": {
                "items": [
                    ProductOut.model_validate(product, from_attributes=True)
                    for product in products
                ],
                "start": query.p_start,
                "size": query.p_size,
                "sort": sort,
                "filter": product_filter,
                "total": total,
                "total_pages": total//query.p_size,
                "total_in_page": len(products),
            }
        }
    )