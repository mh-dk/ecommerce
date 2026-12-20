from fastapi import APIRouter

from ecommerce.auth.views import router as auth_router
from ecommerce.cart.views import router as cart_router
from ecommerce.order.views import router as order_router
from ecommerce.product_page.views import router as product_page_router
from ecommerce.products.views import router as products_router
from ecommerce.rating.views import router as rating_router
from ecommerce.stats.views import router as stats_router
from ecommerce.users.views import router as users_router
from ecommerce.vendor_page.views import router as vendor_page_router
from ecommerce.vendors.views import router as vendors_router
from ecommerce.wallet.views import router as wallet_router

router = APIRouter()

router.include_router(users_router, prefix="/users", tags=["Users"])
router.include_router(auth_router, prefix="/auth", tags=["Auth"])
router.include_router(vendors_router, prefix="/vendors", tags=["Vendors"])
router.include_router(vendor_page_router, prefix="/vendors/page", tags=["Vendors", "Pages"])
router.include_router(products_router, prefix="/products", tags=["Products"])
router.include_router(product_page_router, prefix="/products/page", tags=["Products", "Pages"])
router.include_router(rating_router, prefix="/rating", tags=["Rating"])
router.include_router(wallet_router, prefix="/wallet", tags=["Wallet"])
router.include_router(cart_router, prefix="/cart", tags=["Cart"])
router.include_router(order_router, prefix="/orders", tags=["Orders"])
router.include_router(stats_router, prefix="/stats", tags=["Stats"])