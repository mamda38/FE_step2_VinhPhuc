from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, ValidationError, model_validator


AREA_NAMES = ("DCC", "MS2-1", "MS2-2", "PA", "WE")
PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_CAMERA_MAPPING_PATH = PACKAGE_DIR / "config" / "camera_area_mapping.json"
DEFAULT_OUTPUT_CONFIG_PATH = PACKAGE_DIR / "config" / "alarm_outputs.json"


class AlarmConfigurationError(ValueError):
    """Raised when a health alarm configuration file is invalid."""


class AlarmOutputConfig(BaseModel):
    enabled: bool = False
    base_url: str | None = None
    on_path: str | None = None
    off_path: str | None = None
    timeout_seconds: float = Field(default=3.0, gt=0)
    proxy_mode: Literal["environment", "explicit", "direct"] = "environment"
    proxy_url_env: str = Field(
        default="HEALTH_ALARM_PROXY_URL", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
    )
    proxy_username_env: str | None = Field(
        default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
    )
    proxy_password_env: str | None = Field(
        default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
    )

    @model_validator(mode="after")
    def validate_enabled_output(self) -> "AlarmOutputConfig":
        if bool(self.proxy_username_env) != bool(self.proxy_password_env):
            raise ValueError("proxy username and password environment names must be configured together")
        if self.proxy_mode != "explicit" and self.proxy_username_env:
            raise ValueError("proxy credential environment names require explicit proxy mode")
        if self.enabled and not self.base_url:
            raise ValueError("enabled HTTP output requires base_url")
        if self.base_url:
            parsed_url = urlparse(self.base_url)
            if (
                parsed_url.scheme not in ("http", "https")
                or not parsed_url.netloc
            ):
                raise ValueError("HTTP base_url must be an absolute http(s) URL")
            if parsed_url.query or parsed_url.fragment:
                raise ValueError("HTTP base_url cannot contain query or fragment")
        if self.enabled and (not self.on_path or not self.off_path):
            raise ValueError("enabled HTTP output requires on_path and off_path")
        paths = (("on_path", self.on_path), ("off_path", self.off_path))
        for field_name, path in paths:
            if path is not None and not path.startswith("/"):
                raise ValueError(f"HTTP {field_name} must start with '/'")
        return self


@dataclass(frozen=True)
class AlarmSettings:
    alarm_duration_seconds: float = 30.0
    history_retention_days: int = 90
    on_retry_initial_seconds: float = 1.0
    on_retry_max_seconds: float = 5.0
    off_retry_seconds: float = 5.0
    camera_mapping_path: Path = DEFAULT_CAMERA_MAPPING_PATH
    output_config_path: Path = DEFAULT_OUTPUT_CONFIG_PATH

    @classmethod
    def from_environment(cls) -> "AlarmSettings":
        settings = cls(
            alarm_duration_seconds=float(
                os.getenv("HEALTH_ALARM_DURATION_SECONDS", "30")
            ),
            history_retention_days=int(
                os.getenv("HEALTH_ALARM_HISTORY_RETENTION_DAYS", "90")
            ),
            on_retry_initial_seconds=float(
                os.getenv("HEALTH_ALARM_ON_RETRY_INITIAL_SECONDS", "1")
            ),
            on_retry_max_seconds=float(
                os.getenv("HEALTH_ALARM_ON_RETRY_MAX_SECONDS", "5")
            ),
            off_retry_seconds=float(
                os.getenv("HEALTH_ALARM_OFF_RETRY_SECONDS", "5")
            ),
            camera_mapping_path=Path(
                os.getenv(
                    "HEALTH_ALARM_CAMERA_MAPPING_PATH",
                    str(DEFAULT_CAMERA_MAPPING_PATH),
                )
            ),
            output_config_path=Path(
                os.getenv(
                    "HEALTH_ALARM_OUTPUT_CONFIG_PATH",
                    str(DEFAULT_OUTPUT_CONFIG_PATH),
                )
            ),
        )
        if settings.alarm_duration_seconds <= 0:
            raise AlarmConfigurationError("alarm duration must be greater than zero")
        if settings.history_retention_days <= 0:
            raise AlarmConfigurationError("history retention must be greater than zero")
        if settings.on_retry_initial_seconds <= 0 or settings.on_retry_max_seconds <= 0:
            raise AlarmConfigurationError("ON retry intervals must be greater than zero")
        if settings.off_retry_seconds <= 0:
            raise AlarmConfigurationError("OFF retry interval must be greater than zero")
        return settings


class CameraAreaMapping:
    def __init__(self, area_to_camera_ids: dict[str, list[int]]) -> None:
        unknown_areas = set(area_to_camera_ids) - set(AREA_NAMES)
        if unknown_areas:
            names = ", ".join(sorted(unknown_areas))
            raise AlarmConfigurationError(f"unknown area(s) in camera mapping: {names}")

        reverse_mapping: dict[int, str] = {}
        normalized: dict[str, list[int]] = {area: [] for area in AREA_NAMES}
        for area in AREA_NAMES:
            camera_ids = area_to_camera_ids.get(area, [])
            if not isinstance(camera_ids, list):
                raise AlarmConfigurationError(f"{area} camera mapping must be a list")
            for value in camera_ids:
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise AlarmConfigurationError(
                        f"invalid camera ID {value!r} configured for {area}"
                    )
                previous_area = reverse_mapping.get(value)
                if previous_area is not None:
                    raise AlarmConfigurationError(
                        f"camera {value} is configured in both {previous_area} and {area}"
                    )
                reverse_mapping[value] = area
                normalized[area].append(value)

        self.area_to_camera_ids = normalized
        self.camera_to_area = reverse_mapping

    def area_for_camera(self, camera_id: int) -> str | None:
        return self.camera_to_area.get(camera_id)

    def areas_for_cameras(self, camera_ids: list[int]) -> tuple[list[str], list[int]]:
        areas: set[str] = set()
        missing: list[int] = []
        for camera_id in camera_ids:
            area = self.area_for_camera(camera_id)
            if area is None:
                missing.append(camera_id)
            else:
                areas.add(area)
        return sorted(areas), missing


def _read_json(path: Path) -> object:
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError as exc:
        raise AlarmConfigurationError(f"configuration file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise AlarmConfigurationError(f"invalid JSON in {path}: {exc}") from exc


def load_camera_area_mapping(path: Path) -> CameraAreaMapping:
    data = _read_json(path)
    if not isinstance(data, dict):
        raise AlarmConfigurationError("camera mapping root must be an object")
    return CameraAreaMapping(data)


def load_alarm_outputs(path: Path) -> dict[str, AlarmOutputConfig]:
    data = _read_json(path)
    if not isinstance(data, dict):
        raise AlarmConfigurationError("alarm output configuration must be an object")

    unknown_areas = set(data) - set(AREA_NAMES)
    if unknown_areas:
        names = ", ".join(sorted(unknown_areas))
        raise AlarmConfigurationError(f"unknown area(s) in output config: {names}")

    outputs: dict[str, AlarmOutputConfig] = {}
    try:
        for area in AREA_NAMES:
            raw_config = data.get(area, {"enabled": False})
            if not isinstance(raw_config, dict):
                raise AlarmConfigurationError(f"{area} output config must be an object")
            outputs[area] = AlarmOutputConfig.model_validate(raw_config)
    except ValidationError as exc:
        raise AlarmConfigurationError(str(exc)) from exc
    return outputs
