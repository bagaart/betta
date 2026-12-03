from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat

class Position(BaseModel):
    x: float
    y: float

class Scanner(BaseModel):
    id: str
    name: str
    position: Position
    range: float = Field(gt=0)

class RectangleShape(BaseModel):
    type: Literal["rectangle"] = 'rectangle'

    x: float
    y: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)

DEFAULT_FLOOR_ID = "floor-1"


class RoomPoint(BaseModel):
    x: FiniteFloat
    y: FiniteFloat


class Floor(BaseModel):
    id: str
    name: str
    outline: list[RoomPoint] = Field(min_length=3, max_length=100)


class Zone(BaseModel):
    floor_id: str = DEFAULT_FLOOR_ID
    id: str
    name: str
    shape: RectangleShape

class ScannerZoneMapping(BaseModel):
    scanner_id: str
    zone_id: str

class TagPosition(BaseModel):
    tag_id: str
    mode: Literal["zone", "coordinates"]

    zone_id: str | None = None
    zone_name: str | None = None

    x: float | None = None
    y: float | None = None

    last_seen: float
    status: Literal["active", "lost"]

class DetectionPacket(BaseModel):

    schema_version: Literal[1] = 1

    tag_id: str = Field(min_length=1)
    scanner_id: str = Field(min_length=1)

    timestamp: float | None = None

    measurements: dict[str, float] = Field(default_factory=dict)

class PositioningModeRequest(BaseModel):
    mode: Literal["zone", "trilateration"]

class PositioningModeResponse(BaseModel):
    mode: Literal["zone", "trilateration"]
    available_modes: list[str]