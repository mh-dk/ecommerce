import os
from typing import overload

from dotenv import load_dotenv


@overload
def config(name: str) -> str: ...
@overload
def config(name: str, default: str) -> str: ...
@overload
def config(name: str, *, optional: bool = True) -> str | None: ...

def config(name: str, default: str | None = None, *, optional: bool = False) -> str | None:
    # a variable that is set to nothing is as good as one that is not set: the default holds
    result = os.environ.get(name)
    if result:
        return result
    if (default is None) and (not optional):
        raise ValueError(f"environment variable {name} is needed and not set.")
    return default

load_dotenv(override=True)

JWT_SECRET = config("JWT_SECRET")

# SqlAlchemy
SQLALCHEMY_URL = config("SQLALCHEMY_URL")
SQLALCHEMY_POOL_SIZE = int(config("SQLALCHEMY_POOL_SIZE", "30"))
SQLALCHEMY_MAX_OVERFLOW = int(config("SQLALCHEMY_MAX_OVERFLOW", "70"))

# Redis
REDIS_HOST = config("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(config("REDIS_PORT", "6379"))
REDIS_PASSWORD = config("REDIS_PASSWORD", optional=True)
REDIS_DB = int(config("REDIS_DB", "1"))
# seconds to wait for redis. one that takes longer is left alone and the database is asked
REDIS_TIMEOUT = float(config("REDIS_TIMEOUT", "0.5"))

# Cache
CACHE_ENABLED = config("CACHE_ENABLED", "1").lower() not in ("0", "false", "no", "off")
# seconds a page may be served again from the cache. the writes that change a page invalidate
# it sooner, so this only bounds a page that stayed behind for some other reason
CACHE_TTL = int(config("CACHE_TTL", "600"))
# seconds a page that no write can keep current may lag behind: statistics, which count
# everything, and listings, whose order and stock filter move with every sale and every rating
CACHE_TTL_SHORT = int(config("CACHE_TTL_SHORT", "30"))
# seconds a search keeps listing the same rows in the same order. a row added or a rating given
# makes it be made again at once (`cache.service.invalidate`), so this is a bound only
CACHE_TTL_SEARCH = int(config("CACHE_TTL_SEARCH", "3600"))

# Load testing
LOCUST_USER_IDS = config("LOCUST_USER_IDS", "")
LOCUST_VENDOR_IDS = config("LOCUST_VENDOR_IDS", "")
LOCUST_PRODUCT_IDS = config("LOCUST_PRODUCT_IDS", "")
LOCUST_LOGIN_PHONE = config("LOCUST_LOGIN_PHONE", "")
LOCUST_LOGIN_PASSWORD = config("LOCUST_LOGIN_PASSWORD", "")
LOCUST_VENDOR_PHONE = config("LOCUST_VENDOR_PHONE", "")
LOCUST_VENDOR_PASSWORD = config("LOCUST_VENDOR_PASSWORD", "")