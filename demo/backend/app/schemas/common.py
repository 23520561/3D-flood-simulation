"""Common schemas and spatial bounding box validation."""
from __future__ import annotations
from typing import NamedTuple
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"
    configured_database: bool
    api_version: str


class BBox(NamedTuple):
    min_x: float
    min_y: float
    max_x: float
    max_y: float

    @classmethod
    def from_list(cls, values: list[float] | None) -> BBox | None:
        if values is None:
            return None
        if len(values) != 4 or values[0] >= values[2] or values[1] >= values[3]:
            raise ValueError("bbox must contain 4 numbers: minX,minY,maxX,maxY where min < max")
        return cls(float(values[0]), float(values[1]), float(values[2]), float(values[3]))

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.min_x, self.min_y, self.max_x, self.max_y)

