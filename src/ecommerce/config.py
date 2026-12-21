import os
from typing import overload

from dotenv import load_dotenv


@overload
def config(name: str) -> str: ...
@overload
def config(name: str, default: str) -> str: ...

def config(name: str, default: str | None = None) -> str:
    # a variable that is set to nothing is as good as one that is not set: the default holds
    result = os.environ.get(name)
    if result:
        return result
    if default is None:
        raise ValueError(f"environment variable {name} is needed and not set.")
    return default

load_dotenv(override=True)

JWT_SECRET = config("JWT_SECRET")

# SqlAlchemy
SQLALCHEMY_URL = config("SQLALCHEMY_URL")
SQLALCHEMY_POOL_SIZE = int(config("SQLALCHEMY_POOL_SIZE", "30"))
SQLALCHEMY_MAX_OVERFLOW = int(config("SQLALCHEMY_MAX_OVERFLOW", "70"))

# Load testing
LOCUST_USER_IDS = config("LOCUST_USER_IDS", "")
LOCUST_VENDOR_IDS = config("LOCUST_VENDOR_IDS", "")
LOCUST_PRODUCT_IDS = config("LOCUST_PRODUCT_IDS", "")
LOCUST_LOGIN_PHONE = config("LOCUST_LOGIN_PHONE", "")
LOCUST_LOGIN_PASSWORD = config("LOCUST_LOGIN_PASSWORD", "")
LOCUST_VENDOR_PHONE = config("LOCUST_VENDOR_PHONE", "")
LOCUST_VENDOR_PASSWORD = config("LOCUST_VENDOR_PASSWORD", "")