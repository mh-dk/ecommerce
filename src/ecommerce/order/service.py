from datetime import UTC, datetime
from typing import Any, overload

from sqlalchemy import Exists, exists, or_
from sqlalchemy.orm import Session

from ecommerce.cache import service as cache_service
from ecommerce.cache.models import Groups
from ecommerce.cart import service as cart_service
from ecommerce.cart.models import CartItem
from ecommerce.products import service as products_service
from ecommerce.products.models import Product
from ecommerce.users import service as users_service
from ecommerce.vendors import service as vendors_service
from ecommerce.vendors.models import Vendor, VendorOut
from ecommerce.wallet import service as wallet_service
from ecommerce.wallet.models import DepositIn

from .exceptions import (
    EmptyCart,
    InsufficientCredit,
    InsufficientStock,
    InvalidCancellation,
    InvalidConfirmation,
    OrderNotFound,
)
from .models import (
    EmptyCartDetails,
    InsufficientCreditDetails,
    InsufficientStockDetails,
    InvalidCancellationDetails,
    InvalidConfirmationDetails,
    Order,
    OrderItem,
    OrderItemOut,
    OrderOut,
    OrderPBody,
    OrderPFilter,
    OrderPQuery,
    OrderSliceState,
    OrderStatus,
    OrderVendorOut,
    VendorOrderOut,
    VendorOrderPBody,
    VendorOrderPFilter,
    VendorOrderPQuery,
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
    for cart_item, product, _vendor in rows:
        if cart_item.count > product.stock:
            raise InsufficientStock().add_details(
                InsufficientStockDetails(
                    product_id=product.id,
                    requested=cart_item.count,
                    available=product.stock,
                )
            )
        total += cart_item.count * product.price

    # the buyer only puts the price in escrow here. a vendor is paid once it confirms its slice.
    # locked after the products, like every order transition locks them.
    session.refresh(user, with_for_update=True)
    if total > user.balance:
        raise InsufficientCredit().add_details(
            InsufficientCreditDetails(required=total, available=user.balance)
        )

    order = Order(
        user_id=user_id,
        status="pending",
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

    user.balance -= total
    cart_service.clear(user_id, session)
    # the stock of what was sold, and the order that now exists for the buyer and the vendors
    products_service.changed(session, *((product.id, vendor.id) for _item, product, vendor in rows))
    _moved(session, order, *(vendor.id for _item, _product, vendor in rows))
    session.flush()
    return get_for_user(order.id, user_id, session)


@overload
def get_for_user(order_id: int, user_id: int, session: Session, *, vendor_id: None = None) -> OrderOut: ...
@overload
def get_for_user(order_id: int, user_id: int, session: Session, *, vendor_id: int) -> VendorOrderOut: ...
def get_for_user(
    order_id: int, user_id: int, session: Session, *, vendor_id: int | None = None
) -> OrderOut | VendorOrderOut:
    """gets an order for the user who placed it, or with `vendor_id` the slice sent to their vendor."""
    if vendor_id is not None:
        vendor = vendors_service.get_owned(vendor_id, user_id, session)
        order = session.get(Order, order_id)
        if not order or not _scoped_items(order, vendor):
            raise OrderNotFound()
        return _vendor_order_out(order, vendor)

    order = (
        session.query(Order)
        .where(Order.id == order_id, Order.user_id == user_id)
        .one_or_none()
    )
    if not order:
        raise OrderNotFound()
    return _order_out(order, session)


def _order_out(order: Order, session: Session) -> OrderOut:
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
        vendor_items = [item for item in order.items if item.vendor_id == vendor_id]
        vendor_groups.append(
            OrderVendorOut(
                vendor=VendorOut.model_validate(vendor, from_attributes=True),
                items=[item for item in items if item.vendor_id == vendor_id],
                **_slice_state(vendor_items[0]).model_dump(),
            )
        )

    return OrderOut(
        id=order.id,
        user_id=order.user_id,
        status=order.status,
        total=order.total,
        created_at=order.created_at,
        confirmed_at=order.confirmed_at,
        cancelled_at=order.cancelled_at,
        cancel_reason=order.cancel_reason,
        status_before_cancel=order.status_before_cancel,
        items=items,
        vendors=vendor_groups,
    )


def _vendor_order_out(order: Order, vendor: Vendor) -> VendorOrderOut:
    items = _scoped_items(order, vendor)
    return VendorOrderOut(
        id=order.id,
        user_id=order.user_id,
        total=sum(item.line_total for item in items),
        created_at=order.created_at,
        items=[
            OrderItemOut.model_validate(item, from_attributes=True)
            for item in items
        ],
        **_slice_state(items[0]).model_dump(),
    )


def _slice_state(item: OrderItem) -> OrderSliceState:
    # the items of a slice always move together, so one of them speaks for all.
    return OrderSliceState.model_validate(item, from_attributes=True)


@overload
def pagination(query: OrderPQuery, user_id: int, session: Session, *, vendor_id: None = None) -> OrderPBody: ...
@overload
def pagination(query: VendorOrderPQuery, user_id: int, session: Session, *, vendor_id: int) -> VendorOrderPBody: ...
def pagination(
    query: OrderPQuery | VendorOrderPQuery, user_id: int, session: Session, *, vendor_id: int | None = None
) -> OrderPBody | VendorOrderPBody:
    """searches and paginates the orders of the user, or with `vendor_id` the orders sent to their vendor."""
    status = query.p_filter.status if query.p_filter else None
    search = query.p_q.strip() if query.p_q else ""
    vendor = None if vendor_id is None else vendors_service.get_owned(vendor_id, user_id, session)

    if vendor is None:
        filtered_query = session.query(Order).where(Order.user_id == user_id)
    else:
        filtered_query = session.query(Order).where(
            Order.id.in_(
                session.query(OrderItem.order_id).where(OrderItem.vendor_id == vendor.id)
            )
        )
    if status is not None:
        # the user filters by the status of their order, a vendor by the status of its own slice.
        if vendor is None:
            filtered_query = filtered_query.where(Order.status == status)
        else:
            filtered_query = filtered_query.where(_slice_match(vendor, OrderItem.status == status))

    if search:
        pattern = f"%{search}%"
        if vendor is None:
            item_match = (
                exists()
                .where(
                    OrderItem.order_id == Order.id,
                    or_(
                        OrderItem.product_title.ilike(pattern),
                        Vendor.name.ilike(pattern),
                    ),
                )
                .where(
                    OrderItem.vendor_id == Vendor.id,
                )
            )
        else:
            item_match = _slice_match(vendor, OrderItem.product_title.ilike(pattern))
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

    # a user pages through summaries of their orders, a vendor through the slices sent to them.
    body: type[OrderPBody | VendorOrderPBody]
    items: list[dict[str, Any]] | list[VendorOrderOut]
    if vendor is None:
        body = OrderPBody
        order_filter = query.p_filter or OrderPFilter()
        items = [
            {
                "id": order.id,
                "status": order.status,
                "total": order.total,
                "created_at": order.created_at,
                "confirmed_at": order.confirmed_at,
                "cancelled_at": order.cancelled_at,
                "cancel_reason": order.cancel_reason,
                "status_before_cancel": order.status_before_cancel,
                "items_count": len(order.items),
            }
            for order in orders
        ]
    else:
        body = VendorOrderPBody
        order_filter = query.p_filter or VendorOrderPFilter()
        items = [_vendor_order_out(order, vendor) for order in orders]

    return body.model_validate(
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


def _slice_match(vendor: Vendor, *conditions) -> Exists:
    """`EXISTS` an item in the vendor's slice of the order, matching the conditions."""
    return exists().where(OrderItem.order_id == Order.id, OrderItem.vendor_id == vendor.id, *conditions)


@overload
def cancel(order_id: int, user_id: int, session: Session, *, vendor_id: int, reason: str) -> VendorOrderOut: ...
@overload
def cancel(order_id: int, user_id: int, session: Session, *, vendor_id: None = None, reason: None = None) -> OrderOut: ...
def cancel(
    order_id: int,
    user_id: int,
    session: Session,
    *,
    vendor_id: int | None = None,
    reason: str | None = None,
) -> OrderOut | VendorOrderOut:
    """cancels the order for the user who placed it, or with `vendor_id` the slice sent to their vendor.

    the buyer is refunded and the stock is put back, for whatever gets cancelled.
    a vendor has to say why.
    """
    if vendor_id is not None and not reason:
        raise ValueError("a reason is required to cancel as a vendor.")

    vendor = None if vendor_id is None else vendors_service.get_owned(vendor_id, user_id, session)
    order, scoped = _lock_order(order_id, user_id, session, vendor)

    # the user can only back out while no vendor confirmed theirs yet. a vendor can cancel its whole slice.
    if vendor is None and any(item.status == "confirmed" for item in order.items):
        raise InvalidCancellation().add_details(InvalidCancellationDetails(status="confirmed"))
    cancellable = [item for item in scoped if item.status != "cancelled"]
    if not cancellable:
        raise InvalidCancellation().add_details(
            InvalidCancellationDetails(status=order.status if vendor is None else scoped[0].status)
        )

    now = datetime.now(UTC)
    _restore_stock(cancellable, session)
    for item in cancellable:
        item.status_before_cancel = item.status
        item.cancel_reason = reason
        item.cancelled_at = now
        item.status = "cancelled"

    wallet_service.deposit(
        order.user_id,
        DepositIn(amount=sum(item.line_total for item in cancellable)),
        session,
    )
    _sync_order_status(order, now, reason)
    # the stock is back, and the order moved on for the buyer and every vendor holding a slice
    products_service.changed(session, *((item.product_id, item.vendor_id) for item in cancellable))
    _moved(session, order, *(item.vendor_id for item in order.items))
    session.flush()
    return _order_out(order, session) if vendor is None else _vendor_order_out(order, vendor)


def confirm(order_id: int, user_id: int, session: Session, *, vendor_id: int) -> VendorOrderOut:
    """confirms the slice of the order sent to the vendor, and pays the vendor its share."""
    vendor = vendors_service.get_owned(vendor_id, user_id, session)
    order, scoped = _lock_order(order_id, user_id, session, vendor)

    if scoped[0].status != "pending":
        raise InvalidConfirmation().add_details(
            InvalidConfirmationDetails(status=scoped[0].status)
        )

    now = datetime.now(UTC)
    for item in scoped:
        item.status = "confirmed"
        item.confirmed_at = now

    wallet_service.deposit(
        vendor.owner_id,
        DepositIn(amount=sum(item.line_total for item in scoped)),
        session,
    )
    _sync_order_status(order, now)
    _moved(session, order, vendor.id)
    session.flush()
    return _vendor_order_out(order, vendor)


def _moved(session: Session, order: Order, *vendor_ids: int) -> None:
    """the order moved on: every page of it is built again, for the buyer and for the vendors
    that hold a slice of it."""
    cache_service.invalidate(
        session,
        Groups.ORDER.format(order_id=order.id),
        Groups.ORDERS.format(user_id=order.user_id),
        *(Groups.VENDOR_ORDERS.format(vendor_id=vendor_id) for vendor_id in vendor_ids),
    )


def _scoped_items(order: Order, vendor: Vendor | None) -> list[OrderItem]:
    """every item of the user's own order, or only the slice sent to the vendor."""
    if vendor is None:
        return list(order.items)
    return [item for item in order.items if item.vendor_id == vendor.id]


def _lock_order(
    order_id: int, user_id: int, session: Session, vendor: Vendor | None = None
) -> tuple[Order, list[OrderItem]]:
    """locks the order for its next change and returns it with the items in scope.

    the order is the user's own, or the one sent to `vendor`. nothing about an order is read before
    its row is locked, so changes to one order queue up instead of racing each other.
    """
    query = session.query(Order).where(Order.id == order_id)
    if vendor is None:
        query = query.where(Order.user_id == user_id)
    order = query.with_for_update().populate_existing().one_or_none()

    scoped = _scoped_items(order, vendor) if order else []
    if not scoped:
        raise OrderNotFound()
    return order, scoped # type: ignore


def _restore_stock(items: list[OrderItem], session: Session) -> None:
    products = (
        session.query(Product)
        .where(Product.id.in_({item.product_id for item in items}))
        .with_for_update()
        .all()
    )
    products_by_id = {product.id: product for product in products}
    for item in items:
        product = products_by_id.get(item.product_id)
        if product:
            product.stock += item.quantity


def _sync_order_status(order: Order, now: datetime, reason: str | None = None) -> None:
    """derives the status of the order from its slices, keeping its audit columns in step."""
    statuses = {item.status for item in order.items}
    if statuses == {"cancelled"}:
        status: OrderStatus = "cancelled"
    elif "cancelled" in statuses:
        status = "partially_cancelled"
    elif statuses == {"confirmed"}:
        status = "confirmed"
    else:
        status = "pending"

    if status == order.status:
        return
    if status in ("partially_cancelled", "cancelled"):
        order.status_before_cancel = order.status
        order.cancel_reason = reason or order.cancel_reason
    if status == "confirmed":
        order.confirmed_at = now
    elif status == "cancelled":
        order.cancelled_at = now
    order.status = status
