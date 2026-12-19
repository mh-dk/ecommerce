from ecommerce.users.exceptions import UserNotFound
from ecommerce.users.models import UserNotFoundDetails


def test_service_error_formats_its_msg():
    exc = UserNotFound("id", 5)

    assert exc.msg == "no user with id 5 was found."
    assert exc.error_code == "user.not_found"
    assert exc.status_code == 404
    assert exc.details is None


def test_add_details_returns_the_error_itself():
    exc = UserNotFound("phone number", "09120000000")
    details = UserNotFoundDetails(indicator="phone", value="09120000000")

    returned = exc.add_details(details)

    assert returned is exc
    assert exc.details is details
