from fastapi import APIRouter
from ecommerce.core import DbSession
from ecommerce.vendors.models import (
    VendorDoesNotExistResponse
)
from ecommerce.vendor_page.models import (
    VendorPageOut,
)
from ecommerce.vendor_page import service

router = APIRouter()

@router.get(
    "/{id}",
    description="gets a vendor page by vendor id",
    response_model=VendorPageOut,
    responses={
        404: {"model": VendorDoesNotExistResponse}
    }
)
def vendor_page(id: int, session: DbSession):
    return service.get(id, session)