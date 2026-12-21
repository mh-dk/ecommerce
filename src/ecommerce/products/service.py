from typing import Any, Never

from sqlalchemy import ColumnExpressionArgument
from sqlalchemy.orm import Session

from ecommerce import config
from ecommerce.cache import service as cache_service
from ecommerce.cache.models import Groups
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

    # the vendor sells one more: its count and what it sells are shown again. and every
    # search for products may list something else now
    changed(session, (product.id, vendor.id))
    vendors_service.changed(session, vendor.id)
    cache_service.invalidate(session, Groups.PRODUCTS, searches=("products",))
    return product

def changed(session: Session, *sold: tuple[int, int]) -> None:
    """the rows of products changed, their stock or their rating. their pages are built again, and
    so are the pages of what their vendors sell. `sold` gives each product with its vendor.
    """
    cache_service.invalidate(
        session,
        *(Groups.PRODUCT.format(id=product_id) for product_id, _vendor_id in sold),
        *(Groups.VENDOR_PRODUCTS.format(id=vendor_id) for _product_id, vendor_id in sold),
    )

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

    # the oldest come first among equals, on every page: what the search listed and a page
    # read past it line up
    ordering: tuple[ColumnExpressionArgument[Any], ...] = (Product.id,)
    # how the rows are ordered, as a search is told from another: `cheapest` from the top down
    # lists what `most_expensive` from the top down does, and is found in the cache there
    ordered_by = (Product.id.key, "asc")
    if sort in sort_columns:
        column = sort_columns[sort]
        sort_direction = query.p_sort_dir or ("asc" if sort == "cheapest" else "desc")
        ordering = (column.asc() if sort_direction == "asc" else column.desc(), Product.id)
        ordered_by = (column.key, sort_direction)
    filtered_query = filtered_query.order_by(*ordering)

    # what matches is searched once and kept, and a page of it is read by its ids. a search for
    # only what is in stock moves with every sale, so that is not kept long
    total, ids = cache_service.listing(
        (Groups.PRODUCTS, ordered_by, query.p_q, product_filter.model_dump()),
        lambda: (
            filtered_query.count(),
            [
                pk
                for pk, in filtered_query.with_entities(Product.id)
                .limit(cache_service.WINDOW)
                .all()
            ],
        ),
        ttl=config.CACHE_TTL_SHORT if product_filter.available is not None else config.CACHE_TTL_SEARCH,
    )
    products = cache_service.rows(
        ids,
        total,
        query.p_start,
        query.p_size,
        by_ids=lambda wanted: session.query(Product).where(Product.id.in_(wanted)).all(),
        page=lambda: filtered_query.offset(query.p_start).limit(query.p_size).all(),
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