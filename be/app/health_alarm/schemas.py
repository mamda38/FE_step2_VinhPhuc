from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class HealthEventType(str, Enum):
    CAMERA_DISCONNECTED = "CAMERA_DISCONNECTED"
    CAMERA_CONNECTED = "CAMERA_CONNECTED"
    CLIENT_DISCONNECTED = "CLIENT_DISCONNECTED"
    CLIENT_CONNECTED = "CLIENT_CONNECTED"

    @property
    def is_disconnect(self) -> bool:
        return self in {
            HealthEventType.CAMERA_DISCONNECTED,
            HealthEventType.CLIENT_DISCONNECTED,
        }

    @property
    def expected_resource_type(self) -> str:
        return "camera" if self.value.startswith("CAMERA_") else "client"

    @property
    def expected_status(self) -> str:
        return "DISCONNECTED" if self.is_disconnect else "CONNECTED"


class HealthEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    event_id: str = Field(min_length=1)
    type: HealthEventType
    resource_type: Literal["camera", "client"]
    resource_id: int = Field(ge=0)
    status: Literal["CONNECTED", "DISCONNECTED"]
    timestamp: float
    time: str
    threshold_seconds: float | None = Field(default=None, ge=0)
    message: str = ""
    details: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_transition(self) -> "HealthEvent":
        if self.resource_type != self.type.expected_resource_type:
            raise ValueError(
                f"{self.type.value} requires resource_type="
                f"{self.type.expected_resource_type}"
            )
        if self.status != self.type.expected_status:
            raise ValueError(
                f"{self.type.value} requires status={self.type.expected_status}"
            )
        return self

    @property
    def resource_key(self) -> str:
        return f"{self.resource_type}:{self.resource_id}"


class HealthEventBatch(BaseModel):
    model_config = ConfigDict(extra="allow")

    event_id: str = Field(min_length=1)
    event_type: Literal["health_alert_batch"]
    timestamp: float
    time: str
    events: list[HealthEvent]


class EventProcessResult(BaseModel):
    event_id: str
    outcome: Literal["processed", "duplicate", "ignored"]
    resource_key: str
    areas: list[str] = Field(default_factory=list)
    reason: str | None = None
    missing_camera_ids: list[int] = Field(default_factory=list)


class BatchProcessResponse(BaseModel):
    status: Literal["processed"] = "processed"
    batch_event_id: str
    processed: int
    duplicate: int
    ignored: int
    results: list[EventProcessResult]

