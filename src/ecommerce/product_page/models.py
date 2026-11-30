from pydantic import BaseModel

from ecommerce.products.models import (
    ProductOut
)
from ecommerce.vendors.models import (
    VendorOut
)

# [---- logic models ----]
class ProductPageOut(BaseModel):
    product: ProductOut
    vendor: VendorOut