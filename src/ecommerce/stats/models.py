from pydantic import BaseModel

from ecommerce.products.models import ProductOut


# [---- logic models ----]
class TopProductOut(ProductOut):
    """a product with how much of it was sold."""

    sold: int
    sales: int

class StatusOut(BaseModel):
    """the orders standing in one status: how many they are and how much money they hold."""

    orders_count: int
    total: int

class SalesOut(BaseModel):
    """a share of the sales: the whole platform's, a vendor's or a location's.

    a slice of an order is sold once its vendor confirmed it. a pending or a cancelled slice is not a sale.
    """

    orders_count: int
    items_sold: int
    total_sales: int

class StatsOut(SalesOut):
    """the sales of one vendor.

    the numbers on top are the sales themselves. the orders still pending or already cancelled are no
    sales, so they are reported apart.
    """

    customers_count: int
    average_order_value: float
    pending: StatusOut
    cancelled: StatusOut
    top_products: list[TopProductOut]

class ProvinceSalesOut(SalesOut):
    province: str

class CitySalesOut(SalesOut):
    province: str
    city: str

class PlatformStatsOut(StatsOut):
    """the sales of the whole platform, also split by where they were made."""

    sales_by_province: list[ProvinceSalesOut]
    sales_by_city: list[CitySalesOut]
