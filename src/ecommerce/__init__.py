from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from ecommerce.auth import service as auth_service
from .core import Session, Base, engine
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

app.include_router(router)

Base.metadata.create_all(engine)