from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.pool import QueuePool

from .core import Base, engine
from .exceptions import ServiceError
from .views import router

app = FastAPI()

def service_error_response(exc: ServiceError):
    return JSONResponse(
        {
            "code": exc.error_code,
            "msg": exc.msg,
            "details": exc.details.model_dump() if exc.details else {}
        },
        exc.status_code
    )

@app.exception_handler(ServiceError)
async def service_error_hanler(request: Request, exc: ServiceError):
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
    "/debug/hi",
    description="returns a debug greeting",
)
def say_hi():
    return "hello :D"

app.include_router(router)

Base.metadata.create_all(engine)