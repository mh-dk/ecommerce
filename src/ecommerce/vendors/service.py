from typing import Any, Never

from sqlalchemy import ColumnExpressionArgument
from sqlalchemy.orm import Session

from ecommerce.cache import service as cache_service
from ecommerce.cache.models import Groups
from ecommerce.location import service as location_service
from ecommerce.users.models import User

from .execptions import VendorDoesNotExist
from .models import (
    Vendor,
    VendorDoesNotExistDetails,
    VendorIn,
    VendorOut,
    VendorPBody,
    VendorPFilter,
    VendorPQuery,
)


def raise_not_found(id: int) -> Never:
    raise VendorDoesNotExist("id", id).add_details(
        VendorDoesNotExistDetails(
            indicator="id",
            value=id
        )
    )

def get(vendor_id: int, session: Session):
    return session.get(Vendor, vendor_id)

def get_or_raise(vendor_id: int, session: Session):
    vendor = get(vendor_id, session)
    if not vendor:
        raise_not_found(vendor_id)

    return vendor

def get_owned(vendor_id: int, owner_id: int, session: Session):
    """gets the vendor for the user owning it. to everyone else it is as good as non-existent."""
    vendor = get(vendor_id, session)
    if not vendor or vendor.owner_id != owner_id:
        raise_not_found(vendor_id)

    return vendor

def get_by_owner(owner_id: int, session: Session):
    return session.query(Vendor).where(Vendor.owner_id == owner_id).all()

def create(model: VendorIn, user: User, session: Session):
    location_service.validate(
        model.province,
        model.city,
        session
    )

    vendor = Vendor(
        name = model.name,
        owner_id = user.id,
        city = model.city,
        province = model.province
    )

    session.add(vendor)
    session.flush()

    # the user owns one more: wherever their vendors are listed is built again, and every
    # search for vendors may list something else now
    cache_service.invalidate(
        session,
        Groups.OWNED_VENDORS.format(user_id=user.id),
        Groups.VENDORS,
        searches=("vendors",),
    )
    return vendor

def changed(session: Session, *vendor_ids: int) -> None:
    """the rows of the vendors changed, their rating or their products count: their pages are
    built again.
    """
    cache_service.invalidate(
        session, *(Groups.VENDOR.format(id=vendor_id) for vendor_id in vendor_ids)
    )

def pagination(
    query: VendorPQuery,
    session: Session,
) -> VendorPBody:
    vendor_filter = query.p_filter or VendorPFilter()
    filtered_query = session.query(Vendor)

    if query.p_q:
        filtered_query = filtered_query.filter(
            Vendor.name.ilike(f"%{query.p_q}%")
        )
    if vendor_filter.province is not None:
        filtered_query = filtered_query.filter(
            Vendor.province == vendor_filter.province
        )
    if vendor_filter.city is not None:
        filtered_query = filtered_query.filter(
            Vendor.city == vendor_filter.city
        )

    sort = query.p_sort or "most_relatable"

    # the oldest come first among equals, on every page: what the search listed and a page
    # read past it line up
    ordering: tuple[ColumnExpressionArgument[Any], ...] = (Vendor.id,)
    # how the rows are ordered, as a search is told from another
    ordered_by = (Vendor.id.key, "asc")
    if sort == "rating":
        direction = query.p_sort_dir or "desc"
        ordering = (Vendor.rating.asc() if direction == "asc" else Vendor.rating.desc(), Vendor.id)
        ordered_by = (Vendor.rating.key, direction)
    filtered_query = filtered_query.order_by(*ordering)

    # what matches is searched once and kept, and a page of it is read by its ids
    total, ids = cache_service.listing(
        (Groups.VENDORS, ordered_by, query.p_q, vendor_filter.model_dump()),
        lambda: (
            filtered_query.count(),
            [
                pk
                for pk, in filtered_query.with_entities(Vendor.id)
                .limit(cache_service.WINDOW)
                .all()
            ],
        ),
    )
    vendors = cache_service.rows(
        ids,
        total,
        query.p_start,
        query.p_size,
        by_ids=lambda wanted: session.query(Vendor).where(Vendor.id.in_(wanted)).all(),
        page=lambda: filtered_query.offset(query.p_start).limit(query.p_size).all(),
    )

    return VendorPBody.model_validate(
        {
            "p": {
                "items": [
                    VendorOut.model_validate(vendor, from_attributes=True)
                    for vendor in vendors
                ],
                "start": query.p_start,
                "size": query.p_size,
                "sort": sort,
                "filter": vendor_filter,
                "total": total,
                "total_pages": total//query.p_size,
                "total_in_page": len(vendors),
            }
        }
    )