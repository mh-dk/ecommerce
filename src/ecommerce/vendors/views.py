from urllib import response

from fastapi import APIRouter
from ecommerce.core import DbSession
from ecommerce.users.dependencies import CurrentUser
from ecommerce.products.models import (
    ProductOut
)
from .models import (
    VendorIn,
    VendorOut
)
from . import service as vendors_service
from ecommerce.products import service as products_service

router = APIRouter()

@router.get("/{id}", response_model=VendorOut)
def vendor_by_id(id: int, session: DbSession):
    return vendors_service.get_or_raise(id, session)

@router.get("/{id}/products", response_model=list[ProductOut])
def vendors_products(id: int, session:DbSession):
    return products_service.get_by_vendor(id, session)

@router.get("/owner/me", response_model=list[VendorOut])
def current_users_vendor(current_user: CurrentUser, session: DbSession):
    return vendors_service.get_by_owner(current_user.id, session)

@router.get("/owner/{owner_id}", response_model=list[VendorOut])
def vendor_by_owner(owner_id: int, session: DbSession):
    return vendors_service.get_by_owner(owner_id, session)

@router.post("/", response_model=VendorOut)
def create_vendor(vendor_in: VendorIn, current_user: CurrentUser, session: DbSession):
    return vendors_service.create(
        vendor_in,
        current_user,
        session
    )