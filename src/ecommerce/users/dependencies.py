from typing import Annotated
from fastapi import Depends, Header
from ecommerce.core import db_session
from ecommerce.auth import service as auth_service
from ecommerce.auth.exceptions import (
    BadToken
)
from ecommerce.users.models import (
    User
)
from ecommerce.users import service as users_service

def current_user_id(
    Authorization: Annotated[str, Header()]
):
    token = auth_service.token_from_header(Authorization)
    data = auth_service.data_from_token(token)
    sub = data.get("sub")

    if not sub:
        raise BadToken()

    try:
        return int(sub)
    except ValueError:
        raise BadToken()

def current_user(
    Authorization: Annotated[str, Header()]
):
    user_id = current_user_id(Authorization)

    with db_session() as session:
        user = users_service.get(user_id, session)
    if not user:
        raise BadToken()
    return user

type CurrentUsersId = Annotated[int, Depends(current_user_id)]
type CurrentUser = Annotated[User, Depends(current_user)]