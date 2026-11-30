from pydantic import BaseModel

from ecommerce.products.models import (
    ProductOut
)
from ecommerce.vendors.models import (
    VendorOut
)
from ecommerce.users.models import (
    UserOut
)

# [---- logic models ----]
class VendorPageOut(BaseModel):
    vendor: VendorOut
    top_products: list[ProductOut]
    owner: UserOut