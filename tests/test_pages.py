from decimal import Decimal

import pytest

from ecommerce.product_page import service as product_page_service
from ecommerce.products.exceptions import ProductNotFound
from ecommerce.vendor_page import service as vendor_page_service
from ecommerce.vendors.execptions import VendorDoesNotExist


def test_product_page_returns_the_product_and_its_vendor(
    session, make_user, make_vendor, make_product
):
    owner = make_user(phone="09120000100")
    vendor = make_vendor(owner=owner, name="the vendor")
    product = make_product(vendor=vendor, title="the product")

    page = product_page_service.get(product.id, session)

    assert page["product"] is product
    assert page["vendor"] is vendor


def test_product_page_of_a_missing_product(session):
    with pytest.raises(ProductNotFound):
        product_page_service.get(999, session)


def test_vendor_page_returns_vendor_owner_and_top_products(
    session, make_user, make_vendor, make_product
):
    owner = make_user(phone="09120000101")
    vendor = make_vendor(owner=owner)
    best = make_product(vendor=vendor, title="best", rating=Decimal("4.5"))
    worst = make_product(vendor=vendor, title="worst", rating=Decimal("1.0"))

    page = vendor_page_service.get(vendor.id, session)

    assert page["vendor"] is vendor
    assert page["owner"] is owner
    # top products are ordered by rating, ascending
    assert page["top_products"][0] is worst
    assert page["top_products"][1] is best


def test_vendor_page_of_a_missing_vendor(session):
    with pytest.raises(VendorDoesNotExist):
        vendor_page_service.get(999, session)
