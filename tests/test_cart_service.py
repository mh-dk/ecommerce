import pytest

from ecommerce.cart import service as cart_service
from ecommerce.cart.exceptions import CantAddProduct, ProductNotInCart


def test_add_creates_a_new_item(session, make_user, make_vendor, make_product):
    user = make_user(phone="09120000040")
    vendor = make_vendor(owner=make_user(phone="09120000041"))
    product = make_product(vendor=vendor, stock=3)

    added = cart_service.add(user.id, product, session)

    assert added == {"product": product, "count": 1}
    assert cart_service.get(user.id, product.id, session).count == 1


def test_add_increments_an_existing_item(session, make_user, make_vendor, make_product):
    user = make_user(phone="09120000042")
    vendor = make_vendor(owner=make_user(phone="09120000043"))
    product = make_product(vendor=vendor, stock=3)
    cart_service.add(user.id, product, session)

    added = cart_service.add(user.id, product, session)

    assert added == {"product": product, "count": 2}


def test_add_accepts_a_product_id(session, make_user, make_vendor, make_product):
    user = make_user(phone="09120000044")
    vendor = make_vendor(owner=make_user(phone="09120000045"))
    product = make_product(vendor=vendor, stock=3)

    added = cart_service.add(user.id, product.id, session)

    assert added["count"] == 1


def test_add_rejects_the_vendors_own_products(session, make_user, make_vendor, make_product):
    owner = make_user(phone="09120000046")
    vendor = make_vendor(owner=owner)
    product = make_product(vendor=vendor)

    with pytest.raises(CantAddProduct) as exc_info:
        cart_service.add(owner.id, product, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.reason == "same_owners"


def test_add_rejects_more_than_the_stock(session, make_user, make_vendor, make_product):
    user = make_user(phone="09120000047")
    vendor = make_vendor(owner=make_user(phone="09120000048"))
    product = make_product(vendor=vendor, stock=1)

    cart_service.add(user.id, product.id, session)

    with pytest.raises(CantAddProduct) as exc_info:
        cart_service.add(user.id, product, session)

    assert exc_info.value.details is not None
    assert exc_info.value.details.reason == "out_of_stock"


def test_remove_decrements_then_deletes(session, make_user, make_vendor, make_product, make_cart_item):
    user = make_user(phone="09120000049")
    vendor = make_vendor(owner=make_user(phone="09120000050"))
    product = make_product(vendor=vendor)
    make_cart_item(user=user, product=product, count=2)

    assert cart_service.remove(user.id, product.id, session) == 1
    assert cart_service.remove(user.id, product.id, session) == 0
    session.flush()  # the delete lands on flush
    assert cart_service.get(user.id, product.id, session) is None


def test_remove_a_product_not_in_cart(session, make_user, make_vendor, make_product):
    make_user(phone="09120000051")
    make_vendor(owner=make_user(phone="09120000052"))
    user = make_user(phone="09120000053")

    with pytest.raises(ProductNotInCart):
        cart_service.remove(user.id, 999, session)


def test_get_tree_groups_by_vendor(session, make_user, make_vendor, make_product, make_cart_item):
    user = make_user(phone="09120000054")
    v1 = make_vendor(owner=make_user(phone="09120000055"), name="one")
    v2 = make_vendor(owner=make_user(phone="09120000056"), name="two")
    p1 = make_product(vendor=v1, title="a", price=10)
    p2 = make_product(vendor=v1, title="b", price=5)
    p3 = make_product(vendor=v2, title="c", price=7)
    make_cart_item(user=user, product=p1, count=2)
    make_cart_item(user=user, product=p2, count=1)
    make_cart_item(user=user, product=p3, count=3)

    tree = cart_service.get_tree(user.id, session)

    assert tree.count == 6
    assert tree.total == 2 * 10 + 1 * 5 + 3 * 7
    assert len(tree.items) == 2
    group = next(g for g in tree.items if g.vendor.id == v1.id)
    assert {(i.product.id, i.count) for i in group.items} == {(p1.id, 2), (p2.id, 1)}


def test_get_tree_of_an_empty_cart(session, make_user):
    user = make_user(phone="09120000057")

    tree = cart_service.get_tree(user.id, session)

    assert tree.count == 0
    assert tree.total == 0
    assert tree.items == []


def test_count(session, make_user, make_vendor, make_product, make_cart_item):
    user = make_user(phone="09120000058")
    vendor = make_vendor(owner=make_user(phone="09120000059"))
    p1 = make_product(vendor=vendor)
    p2 = make_product(vendor=vendor)
    make_cart_item(user=user, product=p1, count=2)
    make_cart_item(user=user, product=p2, count=3)

    assert cart_service.count(user.id, session) == 5
    assert cart_service.count(user.id, session, product_id=p2.id) == 3


def test_count_of_an_empty_cart(session, make_user):
    user = make_user(phone="09120000060")

    assert cart_service.count(user.id, session) == 0


def test_clear(session, make_user, make_vendor, make_product, make_cart_item):
    user = make_user(phone="09120000061")
    vendor = make_vendor(owner=make_user(phone="09120000062"))
    p1 = make_product(vendor=vendor)
    p2 = make_product(vendor=vendor)
    make_cart_item(user=user, product=p1, count=1)
    make_cart_item(user=user, product=p2, count=1)

    cart_service.clear(user.id, session, product_id=p1.id)
    assert cart_service.get(user.id, p1.id, session) is None
    assert cart_service.get(user.id, p2.id, session) is not None

    cart_service.clear(user.id, session)
    assert cart_service.get(user.id, p2.id, session) is None
