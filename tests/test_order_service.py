from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from ecommerce.cart import service as cart_service
from ecommerce.cart.models import CartItem
from ecommerce.order import service as order_service
from ecommerce.order.exceptions import (
    EmptyCart,
    InsufficientCredit,
    InsufficientStock,
    InvalidCancellation,
    InvalidConfirmation,
    OrderNotFound,
)
from ecommerce.order.models import (
    Order,
    OrderItem,
    OrderPFilter,
    OrderPQuery,
    VendorOrderPFilter,
    VendorOrderPQuery,
)
from ecommerce.users.models import User
from ecommerce.vendors.execptions import VendorDoesNotExist
from ecommerce.vendors.models import VendorOut


@pytest.fixture()
def shop(session, make_user, make_vendor, make_product) -> SimpleNamespace:
    """a buyer with two vendors, one product each, and a wallet to spend."""
    buyer = make_user(phone="09120000090", balance=1000)
    owner_a = make_user(phone="09120000091", balance=0)
    owner_b = make_user(phone="09120000092", balance=0)
    vendor_a = make_vendor(owner=owner_a, name="vendor a")
    vendor_b = make_vendor(owner=owner_b, name="vendor b")
    product_a = make_product(vendor=vendor_a, title="phone a", price=100, stock=10)
    product_b = make_product(vendor=vendor_b, title="phone b", price=50, stock=10)
    return SimpleNamespace(
        session=session,
        buyer=buyer,
        owner_a=owner_a,
        owner_b=owner_b,
        vendor_a=vendor_a,
        vendor_b=vendor_b,
        product_a=product_a,
        product_b=product_b,
    )


def _fill_cart(session: Session, user: User, product, count: int) -> None:
    session.add(CartItem(user_id=user.id, product_id=product.id, count=count))
    session.flush()


def _make_order(session: Session, user: User, specs, status="pending") -> Order:
    """an order built straight in the database: specs are (product, quantity, item_status)."""
    order = Order(
        user_id=user.id,
        status=status,
        total=sum(product.price * qty for product, qty, _ in specs),
    )
    session.add(order)
    session.flush()
    for product, qty, item_status in specs:
        session.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                vendor_id=product.vendor_id,
                product_title=product.title,
                quantity=qty,
                unit_price=product.price,
                line_total=product.price * qty,
                status=item_status,
            )
        )
    session.flush()
    return order


# [---- checkout ----]
def test_checkout_across_two_vendors(shop):
    session = shop.session
    _fill_cart(session, shop.buyer, shop.product_a, 2)  # 200
    _fill_cart(session, shop.buyer, shop.product_b, 1)  # 50

    order = order_service.checkout(shop.buyer.id, session)

    assert order.status == "pending"
    assert order.total == 250
    assert len(order.items) == 2
    assert {v.vendor.id for v in order.vendors} == {shop.vendor_a.id, shop.vendor_b.id}
    assert shop.buyer.balance == 750
    assert shop.product_a.stock == 8
    assert shop.product_b.stock == 9
    assert cart_service.get(shop.buyer.id, shop.product_a.id, session) is None
    assert cart_service.get(shop.buyer.id, shop.product_b.id, session) is None


def test_checkout_an_empty_cart_raises(shop):
    with pytest.raises(EmptyCart) as exc_info:
        order_service.checkout(shop.buyer.id, shop.session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.reason == "cart_empty"
    assert shop.session.query(Order).count() == 0


def test_checkout_with_not_enough_stock_raises(shop):
    session = shop.session
    _fill_cart(session, shop.buyer, shop.product_a, 11)  # stock is 10

    with pytest.raises(InsufficientStock) as exc_info:
        order_service.checkout(shop.buyer.id, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.product_id == shop.product_a.id
    assert exc_info.value.details.requested == 11
    assert exc_info.value.details.available == 10
    assert session.query(Order).count() == 0
    assert shop.buyer.balance == 1000


def test_checkout_with_not_enough_credit_raises(shop):
    session = shop.session
    shop.buyer.balance = 10
    _fill_cart(session, shop.buyer, shop.product_a, 2)  # total 200

    with pytest.raises(InsufficientCredit) as exc_info:
        order_service.checkout(shop.buyer.id, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.required == 200
    assert exc_info.value.details.available == 10
    assert session.query(Order).count() == 0
    assert shop.product_a.stock == 10


# [---- get ----]
def test_get_for_user(shop):
    session = shop.session
    _fill_cart(session, shop.buyer, shop.product_a, 2)
    checked_out = order_service.checkout(shop.buyer.id, session)

    order = order_service.get_for_user(checked_out.id, shop.buyer.id, session)

    assert order.id == checked_out.id
    assert order.total == 200
    assert len(order.items) == 1
    assert len(order.vendors) == 1
    assert isinstance(order.vendors[0].vendor, VendorOut)


def test_get_for_user_of_someone_elses_order(shop):
    session = shop.session
    _fill_cart(session, shop.buyer, shop.product_a, 1)
    checked_out = order_service.checkout(shop.buyer.id, session)

    with pytest.raises(OrderNotFound):
        order_service.get_for_user(checked_out.id, shop.owner_a.id, session)


def test_get_for_vendor_scopes_to_its_slice(shop):
    session = shop.session
    _fill_cart(session, shop.buyer, shop.product_a, 2)
    _fill_cart(session, shop.buyer, shop.product_b, 1)
    order = order_service.checkout(shop.buyer.id, session)

    view = order_service.get_for_user(
        order.id, shop.owner_a.id, session, vendor_id=shop.vendor_a.id
    )

    assert view.user_id == shop.buyer.id
    assert view.total == 200  # only the vendor's slice
    assert [item.product_id for item in view.items] == [shop.product_a.id]
    assert view.status == "pending"


def test_a_vendor_id_owned_by_someone_else_is_not_found(shop):
    session = shop.session
    _fill_cart(session, shop.buyer, shop.product_a, 1)
    order = order_service.checkout(shop.buyer.id, session)

    with pytest.raises(VendorDoesNotExist):
        order_service.get_for_user(
            order.id, shop.owner_a.id, session, vendor_id=shop.vendor_b.id
        )


def test_get_for_a_vendor_without_a_slice_of_the_order(shop):
    session = shop.session
    _fill_cart(session, shop.buyer, shop.product_a, 1)
    order = order_service.checkout(shop.buyer.id, session)

    with pytest.raises(OrderNotFound):
        order_service.get_for_user(
            order.id, shop.owner_b.id, session, vendor_id=shop.vendor_b.id
        )


# [---- buyer cancel ----]
def test_buyer_cancel_restores_the_stock_and_refunds(shop):
    session = shop.session
    shop.product_a.stock = 0  # as if the checkout already took them
    shop.buyer.balance = 0
    order = _make_order(session, shop.buyer, [(shop.product_a, 2, "pending")])

    cancelled = order_service.cancel(order.id, shop.buyer.id, session)

    assert cancelled.status == "cancelled"
    assert cancelled.cancelled_at is not None
    assert cancelled.status_before_cancel == "pending"
    assert shop.product_a.stock == 2
    assert shop.buyer.balance == 200
    item = session.get(OrderItem, cancelled.items[0].id)
    assert item.status == "cancelled"
    assert item.status_before_cancel == "pending"
    assert item.cancelled_at is not None


def test_buyer_cannot_cancel_once_a_slice_is_confirmed(shop):
    session = shop.session
    order = _make_order(
        session,
        shop.buyer,
        [(shop.product_a, 1, "confirmed"), (shop.product_b, 1, "pending")],
    )

    with pytest.raises(InvalidCancellation) as exc_info:
        order_service.cancel(order.id, shop.buyer.id, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.status == "confirmed"


def test_buyer_cannot_cancel_an_already_cancelled_order(shop):
    session = shop.session
    order = _make_order(
        session,
        shop.buyer,
        [(shop.product_a, 1, "cancelled")],
        status="cancelled",
    )

    with pytest.raises(InvalidCancellation) as exc_info:
        order_service.cancel(order.id, shop.buyer.id, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.status == "cancelled"


def test_cancel_of_a_missing_order(shop):
    with pytest.raises(OrderNotFound):
        order_service.cancel(999, shop.buyer.id, shop.session)


# [---- vendor cancel ----]
def test_vendor_cancel_needs_a_reason(shop):
    session = shop.session
    order = _make_order(session, shop.buyer, [(shop.product_a, 1, "pending")])

    with pytest.raises(ValueError, match="reason"):
        order_service.cancel(
            order.id, shop.owner_a.id, session, vendor_id=shop.vendor_a.id
        )


def test_vendor_cancel_cancels_only_its_slice(shop):
    session = shop.session
    shop.product_a.stock = 0
    shop.product_b.stock = 0
    shop.buyer.balance = 0
    order = _make_order(
        session,
        shop.buyer,
        [(shop.product_a, 2, "pending"), (shop.product_b, 1, "pending")],
    )

    view = order_service.cancel(
        order.id, shop.owner_a.id, session, vendor_id=shop.vendor_a.id,
        reason="cannot deliver",
    )

    assert view.status == "cancelled"
    assert view.cancel_reason == "cannot deliver"
    assert view.status_before_cancel == "pending"
    assert shop.buyer.balance == 200  # only the vendor's slice is refunded
    assert shop.product_a.stock == 2
    assert shop.product_b.stock == 0

    full = order_service.get_for_user(order.id, shop.buyer.id, session)
    assert full.status == "partially_cancelled"
    assert full.cancel_reason == "cannot deliver"
    assert full.status_before_cancel == "pending"
    other_item = next(
        item for item in full.items if item.product_id == shop.product_b.id
    )
    assert session.get(OrderItem, other_item.id).status == "pending"


def test_vendor_cannot_cancel_an_already_cancelled_slice(shop):
    session = shop.session
    order = _make_order(session, shop.buyer, [(shop.product_a, 1, "cancelled")])

    with pytest.raises(InvalidCancellation) as exc_info:
        order_service.cancel(
            order.id, shop.owner_a.id, session, vendor_id=shop.vendor_a.id,
            reason="again",
        )

    assert exc_info.value.details is not None
    assert exc_info.value.details.status == "cancelled"


# [---- vendor confirm ----]
def test_confirm_pays_the_vendor_and_keeps_the_order_pending(shop):
    session = shop.session
    order = _make_order(
        session,
        shop.buyer,
        [(shop.product_a, 2, "pending"), (shop.product_b, 1, "pending")],
    )

    view = order_service.confirm(
        order.id, shop.owner_a.id, session, vendor_id=shop.vendor_a.id
    )

    assert view.status == "confirmed"
    assert view.confirmed_at is not None
    assert shop.owner_a.balance == 200
    full = order_service.get_for_user(order.id, shop.buyer.id, session)
    assert full.status == "pending"
    assert full.confirmed_at is None


def test_confirming_the_last_slice_confirms_the_order(shop):
    session = shop.session
    order = _make_order(
        session,
        shop.buyer,
        [(shop.product_a, 2, "pending"), (shop.product_b, 1, "pending")],
    )
    order_service.confirm(order.id, shop.owner_a.id, session, vendor_id=shop.vendor_a.id)

    order_service.confirm(order.id, shop.owner_b.id, session, vendor_id=shop.vendor_b.id)

    full = order_service.get_for_user(order.id, shop.buyer.id, session)
    assert full.status == "confirmed"
    assert full.confirmed_at is not None
    assert shop.owner_b.balance == 50


def test_confirm_rejects_a_cancelled_slice(shop):
    session = shop.session
    order = _make_order(session, shop.buyer, [(shop.product_a, 1, "cancelled")])

    with pytest.raises(InvalidConfirmation) as exc_info:
        order_service.confirm(
            order.id, shop.owner_a.id, session, vendor_id=shop.vendor_a.id
        )

    assert exc_info.value.details is not None
    assert exc_info.value.details.status == "cancelled"


def test_confirm_by_a_vendor_without_a_slice_of_the_order(shop):
    session = shop.session
    order = _make_order(session, shop.buyer, [(shop.product_a, 1, "pending")])

    with pytest.raises(OrderNotFound):
        order_service.confirm(
            order.id, shop.owner_b.id, session, vendor_id=shop.vendor_b.id
        )


# [---- user pagination ----]
def test_user_pagination_filters_search_and_sort(shop):
    session = shop.session
    o1 = _make_order(session, shop.buyer, [(shop.product_a, 1, "pending")])
    o2 = _make_order(session, shop.buyer, [(shop.product_b, 1, "pending")])
    o3 = _make_order(session, shop.buyer, [(shop.product_a, 2, "pending")])
    order_service.cancel(o1.id, shop.buyer.id, session)

    page = order_service.pagination(OrderPQuery(), shop.buyer.id, session)
    assert page.p.total == 3
    assert page.p.total_in_page == 3
    assert page.p.sort == "newest"
    assert {item.id for item in page.p.items} == {o1.id, o2.id, o3.id}
    counts = {item.id: item.items_count for item in page.p.items}
    assert counts[o3.id] == 1  # one line item, bought twice

    cancelled = order_service.pagination(
        OrderPQuery(p_filter=OrderPFilter(status="cancelled")),
        shop.buyer.id,
        session,
    )
    assert [item.id for item in cancelled.p.items] == [o1.id]

    by_title = order_service.pagination(
        OrderPQuery(p_q="phone b"), shop.buyer.id, session
    )
    assert by_title.p.total == 1
    assert by_title.p.items[0].id == o2.id

    by_vendor_name = order_service.pagination(
        OrderPQuery(p_q="vendor a"), shop.buyer.id, session
    )
    assert {item.id for item in by_vendor_name.p.items} == {o1.id, o3.id}

    by_id = order_service.pagination(OrderPQuery(p_q=str(o2.id)), shop.buyer.id, session)
    assert [item.id for item in by_id.p.items] == [o2.id]

    oldest = order_service.pagination(
        OrderPQuery(p_sort="oldest"), shop.buyer.id, session
    )
    assert [item.id for item in oldest.p.items] == [o1.id, o2.id, o3.id]

    newest = order_service.pagination(
        OrderPQuery(p_sort="newest"), shop.buyer.id, session
    )
    assert [item.id for item in newest.p.items] == [o3.id, o2.id, o1.id]


# [---- vendor pagination ----]
def test_vendor_pagination_sees_only_its_orders(shop):
    session = shop.session
    o1 = _make_order(
        session,
        shop.buyer,
        [(shop.product_a, 2, "pending"), (shop.product_b, 1, "pending")],
    )
    _make_order(session, shop.buyer, [(shop.product_b, 3, "pending")])
    o3 = _make_order(session, shop.buyer, [(shop.product_a, 1, "pending")])

    page = order_service.pagination(
        VendorOrderPQuery(p_start=0, p_size=10),
        shop.owner_a.id,
        session,
        vendor_id=shop.vendor_a.id,
    )
    assert page.p.total == 2
    assert {item.id for item in page.p.items} == {o1.id, o3.id}
    view = next(item for item in page.p.items if item.id == o1.id)
    assert view.total == 200  # the vendor's slice only
    assert [item.product_id for item in view.items] == [shop.product_a.id]

    order_service.confirm(o1.id, shop.owner_a.id, session, vendor_id=shop.vendor_a.id)

    confirmed = order_service.pagination(
        VendorOrderPQuery(p_filter=VendorOrderPFilter(status="confirmed")),
        shop.owner_a.id,
        session,
        vendor_id=shop.vendor_a.id,
    )
    assert [item.id for item in confirmed.p.items] == [o1.id]

    pending = order_service.pagination(
        VendorOrderPQuery(p_filter=VendorOrderPFilter(status="pending")),
        shop.owner_a.id,
        session,
        vendor_id=shop.vendor_a.id,
    )
    assert [item.id for item in pending.p.items] == [o3.id]

    by_title = order_service.pagination(
        VendorOrderPQuery(p_q="phone a"),
        shop.owner_a.id,
        session,
        vendor_id=shop.vendor_a.id,
    )
    assert {item.id for item in by_title.p.items} == {o1.id, o3.id}

    other_slice_titles = order_service.pagination(
        VendorOrderPQuery(p_q="phone b"),
        shop.owner_a.id,
        session,
        vendor_id=shop.vendor_a.id,
    )
    assert other_slice_titles.p.total == 0
