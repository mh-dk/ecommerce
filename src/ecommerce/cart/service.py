from sqlalchemy import delete
from sqlalchemy.orm import Session
from sqlalchemy.sql.functions import coalesce, sum

from ecommerce.cache import service as cache_service
from ecommerce.cache.models import Groups
from ecommerce.cart.exceptions import CantAddProduct, ProductNotInCart
from ecommerce.cart.models import (
    CantAddProductDetails,
    CartItem,
    CartTree,
    CartTreeItem,
)
from ecommerce.products import service as products_service
from ecommerce.products.models import Product
from ecommerce.vendors import service as vendors_service
from ecommerce.vendors.models import Vendor


def add(user_id: int, product: Product | int, session: Session):
    if isinstance(product, int):
        product = products_service.get_or_raise(product, session)
    vendor: Vendor = vendors_service.get(product.vendor_id, session)

    if user_id == vendor.owner_id:
        raise CantAddProduct().add_details(
            CantAddProductDetails(
                reason="same_owners"
            )
        )

    item = get(user_id, product.id, session)
    if item:
        item.count += 1
    else:
        item = CartItem(
                        user_id=user_id,
                        product_id=product.id,
                        count=1
                    )
        session.add(
            item
        )

    if item.count > product.stock:
        raise CantAddProduct().add_details(
            CantAddProductDetails(reason="out_of_stock")
        )

    _changed(session, user_id)
    return {
        "product": product,
        "count": item.count
    }

def get(user_id:int, product_id: int, session: Session):
    return session.get(CartItem, (user_id, product_id))

def get_tree(user_id: int, session: Session) -> CartTree:
    row = (
        session.query(CartItem, Product, Vendor)
        .join(Product, CartItem.product_id == Product.id)
        .join(Vendor, Product.vendor_id == Vendor.id)
    ).where(CartItem.user_id==user_id).all()
    if not row:
        row = []

    count = 0
    total = 0
    tree: dict[
        Vendor, 
        list[dict[str, Product | int]]
    ] = {}
    cart_items: list[CartTreeItem] = []

    for cart_item, product, vendor in row:
        count += cart_item.count
        total += cart_item.count * product.price
        items = tree.get(vendor)

        if not items:
            tree[vendor] = [
                {
                    "product": product,
                    "count": cart_item.count
                }
            ]
        else:
            items.append(
                {
                    "product": product,
                    "count": cart_item.count
                }
            )

    for vendor, items in tree.items():
        cart_items.append(
            CartTreeItem.model_validate({
                "vendor": vendor,
                "items": items
            }, from_attributes=True)
        )

    return CartTree(
        count=count,
        total=total,
        items=cart_items
    )

def count(user_id: int, session:Session, product_id: int | None = None):
    if product_id:
        return (
            session.query(CartItem.count)
            .where(
                CartItem.user_id == user_id,
                CartItem.product_id == product_id
            )
            .first() or [0]
        )[0]

    return session.query(coalesce(sum(CartItem.count), 0)).where(CartItem.user_id == user_id).one()[0]

def clear(user_id: int, session: Session, product_id: int | None = None):
    if product_id:
        session.execute(
            delete(CartItem)
            .where(
                CartItem.user_id == user_id,
                CartItem.product_id == product_id
            )
        )

    else:
        session.execute(
            delete(CartItem)
            .where(
                CartItem.user_id == user_id
            )
        )
    _changed(session, user_id)

def remove(user_id: int, product_id: int, session: Session):
    item = get(user_id, product_id, session)

    if item:
        if item.count > 1:
            item.count -= 1
            _changed(session, user_id)
            return item.count
        
        session.delete(item)
        _changed(session, user_id)
        return 0

    raise ProductNotInCart()


def _changed(session: Session, user_id: int) -> None:
    """the cart of the user changed: its pages are built again."""
    cache_service.invalidate(session, Groups.CART.format(user_id=user_id))
