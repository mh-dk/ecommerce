from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.pool import QueuePool

from .cache import service as cache_service
from .core import async_redis, engine, redis
from .exceptions import ServiceError
from .views import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    # what was left to be kept is kept, and what the cache opened is closed with the app
    await cache_service.idle()
    await async_redis.aclose()
    redis.close()


app = FastAPI(lifespan=lifespan)

def service_error_response(exc: ServiceError[Any]):
    return JSONResponse(
        {
            "code": exc.error_code,
            "msg": exc.msg,
            "details": exc.details.model_dump() if exc.details else {}
        },
        exc.status_code
    )

@app.exception_handler(ServiceError)
async def service_error_hanler(request: Request, exc: ServiceError[Any]):
    return service_error_response(exc)

@app.get(
    "/debug/pool",
    description="gets the database connection pool status",
)
def pool_status():
    p = engine.pool
    if isinstance(p, QueuePool):
        return {"checked_out": p.checkedout(), "idle": p.checkedin(), "in_use": p.checkedout(), "overflow": p.overflow()}
    return p.status()

@app.get(
    "/debug/cache",
    description="gets the cache status: whether it is asked, and how often a page was found in it",
)
def cache_status():
    return cache_service.status()

@app.get(
    "/debug/hi",
    description="returns a debug greeting",
)
def say_hi():
    return "hello :D"

app.include_router(router)