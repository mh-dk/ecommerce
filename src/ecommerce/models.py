from pydantic import BaseModel


class ServiceErrorModel[T: BaseModel](BaseModel):
    code: int
    msg: str
    details: T