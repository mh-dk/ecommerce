from pydantic import BaseModel

from ecommerce.products.models import ProductOut
from ecommerce.users.models import UserOut
from ecommerce.vendors.models import VendorOut


# [---- logic models ----]
class VendorPageOut(BaseModel):
    vendor: VendorOut
    top_products: list[ProductOut]
    owner: UserOut