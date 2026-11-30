from fastapi import APIRouter
from ecommerce.core import DbSession
from ecommerce.vendor_page.models import (
    VendorPageOut
)
from ecommerce.vendor_page import service

router = APIRouter()

@router.get("/{id}", response_model=VendorPageOut)
def vendor_page(id: int, session: DbSession):
    return service.get(id, session)