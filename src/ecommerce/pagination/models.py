from typing import Literal

from pydantic import BaseModel


class PQuery[
    Sort,
    Filter: BaseModel
](BaseModel):
    p_start: int
    p_size: int
    p_q: str | None = None
    p_sort: Sort | None = None
    p_sort_dir: Literal["asc", "desc"] | None = None
    p_filter: Filter | None = None

class PBodyContent[
    Items: BaseModel,
    Filter: BaseModel
](BaseModel):
    items: list[Items]
    start: int
    size: int
    sort: str
    filter: Filter
    total: int
    total_pages: int
    total_in_page: int

class PBody[
    Items: BaseModel,
    Filter: BaseModel
](BaseModel):
    p: PBodyContent[Items, Filter]