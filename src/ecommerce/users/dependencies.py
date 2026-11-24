from typing import Annotated
from fastapi import Request, Depends, Header
from opentelemetry.baggage import set_baggage
from ecommerce.core import DbSession
from ecommerce.auth import service as auth_service
from ecommerce.auth.exceptions import (
    BadToken
)
from ecommerce.users.models import (
    User
)
from ecommerce.users import service as users_service

def current_user(
    session: DbSession,
    Authorization: Annotated[str, Header()]
):
    token = auth_service.token_from_header(Authorization)
    data = auth_service.data_from_token(token)
    sub = data.get("sub")

    if not sub:
        raise BadToken()

    try:
        user_id = int(sub)
    except ValueError:
        raise BadToken()

    if user_id:
        user = users_service.by_id(user_id, session)
        if not user:
            raise BadToken()
        return user
    else:
        raise BadToken()

type CurrentUser = Annotated[User, Depends(current_user)]