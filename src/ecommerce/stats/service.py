from typing import Any, overload

from sqlalchemy import distinct, func
from sqlalchemy.orm import Session

from ecommerce.order.models import Order, OrderItem
from ecommerce.products.models import Product, ProductOut
from ecommerce.vendors import service as vendors_service
from ecommerce.vendors.models import Vendor

from .models import (
    CitySalesOut,
    PlatformStatsOut,
    ProvinceSalesOut,
    StatsOut,
    StatusOut,
    TopProductOut,
)

DEFAULT_LIMIT = 10

# the orders a group covers, the buyers behind them, the units in them and the money they hold.
type _Sold = tuple[int, int, int, int]

NOT_SOLD: _Sold = (0, 0, 0, 0)


@overload
def get(session: Session, *, vendor_id: None = None, user_id: int | None = None, limit: int = DEFAULT_LIMIT) -> PlatformStatsOut: ...
@overload
def get(session: Session, *, vendor_id: int, user_id: int, limit: int = DEFAULT_LIMIT) -> StatsOut: ...
def get(
    session: Session,
    *,
    vendor_id: int | None = None,
    user_id: int | None = None,
    limit: int = DEFAULT_LIMIT,
) -> PlatformStatsOut | StatsOut:
    """the sales of the whole platform, or with `vendor_id` the sales made through that vendor.

    the vendor has to be the user's own: a vendor the user does not own is as good as non-existent to them.
    """
    if vendor_id is not None:
        if user_id is None:
            # without a user nobody owns the vendor
            vendors_service.raise_not_found(vendor_id)
        vendors_service.get_owned(vendor_id, user_id, session)

    by_status = _sold_by_status(session, vendor_id)
    orders, buyers, units, total = by_status.get("confirmed", NOT_SOLD)
    stats: dict[str, Any] = {
        "orders_count": orders,
        "customers_count": buyers,
        "items_sold": units,
        "total_sales": total,
        "average_order_value": round(total / orders, 2) if orders else 0,
        "pending": _not_sold(by_status.get("pending")),
        "cancelled": _not_sold(by_status.get("cancelled")),
        "top_products": top_products(session, limit, vendor_id=vendor_id),
    }
    if vendor_id is not None:
        return StatsOut.model_validate(stats)

    stats["sales_by_province"], stats["sales_by_city"] = _sold_by_location(session)
    return PlatformStatsOut.model_validate(stats)


def top_products(session: Session, limit: int, *, vendor_id: int | None = None) -> list[TopProductOut]:
    """the products that sold the most units, on the whole platform or only through `vendor_id`."""
    sales = session.query(
        OrderItem.product_id,
        func.sum(OrderItem.quantity).label("sold"),
        func.sum(OrderItem.line_total).label("sales"),
    )
    sales = sales.where(OrderItem.status == "confirmed")
    if vendor_id is not None:
        sales = sales.where(OrderItem.vendor_id == vendor_id)
    per_product = sales.group_by(OrderItem.product_id).subquery("sales")

    rows = (
        session.query(Product, per_product.c.sold, per_product.c.sales)
        .join(per_product, Product.id == per_product.c.product_id)
        # the most units first. what made more money breaks a tie.
        .order_by(per_product.c.sold.desc(), per_product.c.sales.desc(), Product.id)
        .limit(limit)
        .all()
    )
    return [
        TopProductOut(
            **ProductOut.model_validate(product, from_attributes=True).model_dump(),
            sold=int(sold),
            sales=int(sales),
        )
        for product, sold, sales in rows
    ]


def _sold_by_status(session: Session, vendor_id: int | None) -> dict[str, _Sold]:
    """the orders grouped by the status of their items.

    an order counts once per status, however many items it holds there. with `vendor_id` only the
    slice sent to that vendor is looked at.
    """
    sold = session.query(
        OrderItem.status,
        func.count(distinct(OrderItem.order_id)),
        func.count(distinct(Order.user_id)),
        func.sum(OrderItem.quantity),
        func.sum(OrderItem.line_total),
    ).join(
        Order, OrderItem.order_id == Order.id
    ).group_by(
        OrderItem.status
    )
    if vendor_id is not None:
        sold = sold.where(OrderItem.vendor_id == vendor_id)

    return {
        status: (orders, buyers, int(units), int(total))
        for status, orders, buyers, units, total in sold.all()
    }


def _sold_by_location(session: Session) -> tuple[list[ProvinceSalesOut], list[CitySalesOut]]:
    """the sales of the platform split by where they were made: the vendor's province and city.

    the busiest places come first. an order counts once per place, even when several vendors of that
    place hold a slice of it.
    """
    def grouped(*places):
        orders = func.count(distinct(OrderItem.order_id))
        return (
            session.query(*places, orders, func.sum(OrderItem.quantity), func.sum(OrderItem.line_total))
            .join(Vendor, Vendor.id == OrderItem.vendor_id)
            .where(OrderItem.status == "confirmed")
            .group_by(*places)
            .order_by(orders.desc(), *places)
            .all()
        )

    provinces = [
        ProvinceSalesOut(
            province=province, orders_count=orders, items_sold=int(units), total_sales=int(total)
        )
        for province, orders, units, total in grouped(Vendor.province)
    ]
    cities = [
        CitySalesOut(
            province=province, city=city, orders_count=orders, items_sold=int(units), total_sales=int(total)
        )
        for province, city, orders, units, total in grouped(Vendor.province, Vendor.city)
    ]
    return provinces, cities


def _not_sold(sold: _Sold | None) -> StatusOut:
    """the orders of one status that are no sales: only their count and their money are of interest."""
    orders, _buyers, _units, total = sold or NOT_SOLD
    return StatusOut(orders_count=orders, total=total)
