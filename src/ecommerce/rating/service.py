from decimal import Decimal

from sqlalchemy.orm import Session

from ecommerce.cache import service as cache_service
from ecommerce.cache.models import Groups
from ecommerce.products import service as products_service
from ecommerce.products.models import Product
from ecommerce.rating.exceptions import InvalidRate
from ecommerce.vendors import service as vendors_service
from ecommerce.vendors.models import Vendor

from .models import Rating

MIN_RATE = 0
MAX_RATE = 5

def get(user_id: int, product_id:int, session: Session):
    return session.get(Rating, (user_id, product_id))

def submit(user_id: int, product_id: int, rate: Decimal, session: Session) -> float:
    if (rate < MIN_RATE) or (rate > MAX_RATE):
        raise InvalidRate(MIN_RATE, MAX_RATE)

    product = products_service.get_or_raise(product_id, session)
    vendor: Vendor = vendors_service.get(product.vendor_id, session)

    rating_instence = get(user_id, product.id, session)

    # lock product and vendor
    session.query(Product).where(
        Product.rating >= 0, 
        Product.ratings_count >= 0,
        Product.id == product.id
    ).with_for_update()
    session.query(Vendor).where(
        Vendor.rating >= 0,
        Vendor.total_ratings >= 0,
        Vendor.id == vendor.id
    ).with_for_update()

    # rating formula:
    # score = old_rating * total rating
    # new_rating = score / total rating
    if rating_instence:
        if product.ratings_count >= 1:
            # calculating score for product
            product_score = product.rating * product.ratings_count
            # calculating score for vendor
            vendor_score = vendor.rating * vendor.total_ratings
            # subtracting previous rate from score and adding submited one
            product_score = (product_score - rating_instence.rate) + rate
            vendor_score = (vendor_score - rating_instence.rate) + rate
            # calculating new rating for product
            product.rating = product_score / product.ratings_count
            # calculating new rating for vendor
            vendor.rating = vendor_score / vendor.total_ratings
        else:
            product.rating = rate
            product.ratings_count = 1
            vendor.rating = rate
            vendor.total_ratings = 1

        rating_instence.rate = rate

    else:
        # calculating rating for product
        product_score = (product.rating * product.ratings_count) + rate
        product.ratings_count += 1
        product.rating = product_score / product.ratings_count
        # calculating rating for vendor
        vendor_score = (vendor.rating * vendor.total_ratings) + rate
        vendor.total_ratings += 1
        vendor.rating = vendor_score / vendor.total_ratings

        session.add(
            Rating(
                user_id=user_id,
                product_id=product_id,
                rate=rate
            )
        )
    # the rating shows on the product, on what the vendor sells, and on the vendor itself. and
    # it moves both in every search ordered by rating
    products_service.changed(session, (product.id, vendor.id))
    vendors_service.changed(session, vendor.id)
    cache_service.invalidate(
        session, searches=(Groups.PRODUCTS_BY_RATING, Groups.VENDORS_BY_RATING)
    )
    # release product and vendor
    session.commit()
    return float(product.rating)