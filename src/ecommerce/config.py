import os
from typing import overload
from dotenv import load_dotenv

@overload
def config(name: str) -> str: ...
@overload
def config(name: str, default: str) -> str: ...

def config(name: str, default: str | None = None):
    result = os.environ.get(name, default)
    if (not result) and (not default):
        raise ValueError(f"environment variable {name} is needed and not set.")
    return result

load_dotenv(override=True)

JWT_SECRET = config("JWT_SECRET")

SQLALCHEMY_URL = config("SQLALCHEMY_URL")
SQLALCHEMY_POOL_SIZE = int(config("SQLALCHEMY_POOL_SIZE", "30"))
SQLALCHEMY_MAX_OVERFLOW = int(config("SQLALCHEMY_MAX_OVERFLOW", "70"))