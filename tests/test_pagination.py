import pytest
from pydantic import ValidationError

from ecommerce.order.models import OrderPBody, OrderPQuery


def test_order_query_defaults():
    query = OrderPQuery()

    assert query.p_start == 0
    assert query.p_size == 20
    assert query.p_q is None
    assert query.p_sort is None
    assert query.p_filter is None


def test_page_size_must_be_positive():
    with pytest.raises(ValidationError):
        OrderPQuery(p_start=0, p_size=0)


def test_page_start_cannot_be_negative():
    with pytest.raises(ValidationError):
        OrderPQuery(p_start=-1, p_size=20)


def test_pbody_wraps_the_page_content():
    body = OrderPBody.model_validate(
        {
            "p": {
                "items": [],
                "start": 20,
                "size": 20,
                "sort": "newest",
                "filter": {"status": None},
                "total": 45,
                "total_pages": 3,
                "total_in_page": 0,
            }
        }
    )

    assert body.p.total == 45
    assert body.p.start == 20
    assert body.p.filter.status is None
