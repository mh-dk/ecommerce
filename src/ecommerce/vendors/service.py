from typing import Never

from sqlalchemy.orm import Session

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

    return vendor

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
    sort_columns = {
        "rating": Vendor.rating,
    }

    if sort in sort_columns:
        column = sort_columns[sort]
        sort_direction = query.p_sort_dir
        if sort_direction is None:
            sort_direction = "asc" if sort == "cheapest" else "desc"
        ordering = column.asc() if sort_direction == "asc" else column.desc()
        filtered_query = filtered_query.order_by(ordering)

    total = filtered_query.count()
    vendors = (
        filtered_query
        .offset(query.p_start)
        .limit(query.p_size)
        .all()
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