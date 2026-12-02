from fastapi import APIRouter
from ecommerce.core import DbSession
from ecommerce.auth.models import (
    LoginForm,
    WrongCredentialsResponse
)
from ecommerce.users.models import (
    DuplicatePhoneNumberResponse,
    UserIn
)
from . import service as auth_service

router = APIRouter()

@router.post(
    "/signup",
    description="signes a new user",
    responses={
        409: {"model": DuplicatePhoneNumberResponse}
    }
)
def sign_up(user_in: UserIn, session: DbSession):
    return auth_service.signup(user_in, session)

@router.post(
    "/login",
    description="logs user in and retuns login token",
    responses={
        404: {"model": WrongCredentialsResponse}
    }
)
def login(form: LoginForm):
    return auth_service.login(form)