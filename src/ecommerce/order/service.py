from datetime import datetime

from sqlalchemy import exists, or_, update
from sqlalchemy.orm import Session

from ecommerce.cart import service as cart_service
from ecommerce.cart.models import CartItem
from ecommerce.products.models import Product
from ecommerce.users import service as users_service
from ecommerce.users.models import User
from ecommerce.vendors.models import Vendor, VendorOut

from .exceptions import (
    EmptyCart,
    InsufficientCredit,
    InsufficientStock,
    InvalidCancellation,
    OrderNotFound,
)
from .models import (
    EmptyCartDetails,
    InsufficientCreditDetails,
    InsufficientStockDetails,
    InvalidCancellationDetails,
    Order,
    OrderItem,
    OrderItemOut,
    OrderOut,
    OrderPBody,
    OrderPFilter,
    OrderPQuery,
    OrderVendorOut,
)


def checkout(user_id: int, session: Session) -> OrderOut:
    user = users_service.get_or_raise(user_id, session)

    rows = (
        session.query(CartItem, Product, Vendor)
        .join(Product, CartItem.product_id == Product.id)
        .join(Vendor, Product.vendor_id == Vendor.id)
        .where(CartItem.user_id == user_id)
        .with_for_update(of=Product)
        .all()
    )
    if not rows:
        raise EmptyCart().add_details(EmptyCartDetails())

    total = 0
    # "share" is just vendors total.
    vendors_share: dict[int, int] = {}
    for cart_item, product, vendor in rows:
        if cart_item.count > product.stock:
            raise InsufficientStock().add_details(
                InsufficientStockDetails(
                    product_id=product.id,
                    requested=cart_item.count,
                    available=product.stock,
                )
            )
        total += cart_item.count * product.price
        vendors_share[vendor.id] = vendors_share.get(vendor.id, 0) + product.price

    if total > user.balance:
        raise InsufficientCredit().add_details(
            InsufficientCreditDetails(required=total, available=user.balance)
        )

    order = Order(
        user_id=user_id,
        status="paid",
        total=total,
    )
    session.add(order)
    session.flush()

    for cart_item, product, vendor in rows:
        session.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                vendor_id=vendor.id,
                product_title=product.title,
                quantity=cart_item.count,
                unit_price=product.price,
                line_total=cart_item.count * product.price,
            )
        )
        product.stock -= cart_item.count

    for vendor_id, share in vendors_share.items():
        session.execute(
            update(User)
            .where(Vendor.owner_id == User.id)
            .where(Vendor.id == vendor_id)
            .values(
                balance = User.balance + share
            )
        )

    user.balance -= total
    cart_service.clear(user.id, session)
    session.flush()
    return get_for_user(order.id, user_id, session)


def get_for_user(order_id: int, user_id: int, session: Session) -> OrderOut:
    order = (
        session.query(Order)
        .where(Order.id == order_id, Order.user_id == user_id)
        .one_or_none()
    )
    if not order:
        raise OrderNotFound()

    items = [
        OrderItemOut.model_validate(item, from_attributes=True)
        for item in order.items
    ]
    vendor_ids = {item.vendor_id for item in order.items}
    vendors = (
        session.query(Vendor)
        .where(Vendor.id.in_(vendor_ids))
        .all()
    )
    vendor_by_id = {vendor.id: vendor for vendor in vendors}
    vendor_groups = []
    for vendor_id in dict.fromkeys(item.vendor_id for item in order.items):
        vendor = vendor_by_id.get(vendor_id)
        if vendor is None:
            continue
        vendor_groups.append(
            OrderVendorOut(
                vendor=VendorOut.model_validate(vendor, from_attributes=True),
                items=[
                    item
                    for item in items
                    if item.vendor_id == vendor_id
                ],
            )
        )

    return OrderOut(
        id=order.id,
        user_id=order.user_id,
        status=order.status,
        total=order.total,
        created_at=order.created_at,
        cancelled_at=order.cancelled_at,
        items=items,
        vendors=vendor_groups,
    )


def pagination(query: OrderPQuery, user_id: int, session: Session) -> OrderPBody:
    order_filter: OrderPFilter = query.p_filter or OrderPFilter()
    filtered_query = session.query(Order).where(Order.user_id == user_id)

    if order_filter.status is not None:
        filtered_query = filtered_query.where(Order.status == order_filter.status)

    search = query.p_q.strip() if query.p_q else ""
    if search:
        item_match = (
            exists()
            .where(
                OrderItem.order_id == Order.id,
                or_(
                    OrderItem.product_title.ilike(f"%{search}%"),
                    Vendor.name.ilike(f"%{search}%"),
                ),
            )
            .where(
                OrderItem.vendor_id == Vendor.id,
            )
        )
        if search.isdecimal():
            filtered_query = filtered_query.where(
                or_(Order.id == int(search), item_match)
            )
        else:
            filtered_query = filtered_query.where(item_match)

    if query.p_sort == "oldest":
        filtered_query = filtered_query.order_by(Order.created_at.asc(), Order.id.asc())
    else:
        filtered_query = filtered_query.order_by(Order.created_at.desc(), Order.id.desc())

    total = filtered_query.count()
    orders = filtered_query.offset(query.p_start).limit(query.p_size).all()
    items = [
        {
            "id": order.id,
            "status": order.status,
            "total": order.total,
            "created_at": order.created_at,
            "cancelled_at": order.cancelled_at,
            "items_count": len(order.items),
        }
        for order in orders
    ]

    return OrderPBody.model_validate(
        {
            "p": {
                "items": items,
                "start": query.p_start,
                "size": query.p_size,
                "sort": query.p_sort or "newest",
                "filter": order_filter,
                "total": total,
                "total_pages": (total + query.p_size - 1) // query.p_size,
                "total_in_page": len(items),
            }
        }
    )


def cancel(order_id: int, user_id: int, session: Session) -> OrderOut:
    order = (
        session.query(Order)
        .where(Order.id == order_id, Order.user_id == user_id)
        .with_for_update()
        .one_or_none()
    )
    if not order:
        raise OrderNotFound()
    if order.status != "paid":
        raise InvalidCancellation().add_details(
            InvalidCancellationDetails(status=order.status)
        )

    user = (
        session.query(User)
        .where(User.id == user_id)
        .with_for_update()
        .one_or_none()
    )
    if not user:
        raise OrderNotFound()

    items = (
        session.query(OrderItem)
        .where(OrderItem.order_id == order.id)
        .with_for_update()
        .all()
    )
    product_ids = {item.product_id for item in items}
    products = (
        session.query(Product)
        .where(Product.id.in_(product_ids))
        .with_for_update()
        .all()
    )
    products_by_id = {product.id: product for product in products}

    for item in items:
        product = products_by_id.get(item.product_id)
        if product:
            product.stock += item.quantity

    user.balance += order.total
    order.status = "cancelled"
    order.cancelled_at = datetime.now()
    session.flush()
    return get_for_user(order.id, user_id, session)
