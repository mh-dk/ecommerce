from typing import Literal

from pydantic import BaseModel
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from ecommerce.core import Base


# [---- orm models ----]
class Province(Base):
    __tablename__ = "provinces"

    name: Mapped[str] = mapped_column(String(20), primary_key=True)

class City(Base):
    __tablename__ = "cities"

    name: Mapped[str] = mapped_column(String(20), primary_key=True)
    province_name = mapped_column(String(20), ForeignKey("provinces.name"))

# [---- error models ----]
class LocationNotExistsDetails(BaseModel):
    indicator: Literal["city", "province"]
    value: str

class LocationMismatchDetails(BaseModel):
    value: str