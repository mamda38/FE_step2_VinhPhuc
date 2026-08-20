import json

import pytest
from pydantic import ValidationError

from app.health_alarm.config import (
    AlarmConfigurationError,
    CameraAreaMapping,
    load_alarm_outputs,
)
from app.health_alarm.schemas import HealthEventBatch


def test_camera_mapping_resolves_multiple_areas_and_missing_ids():
    mapping = CameraAreaMapping(
        {
            "AREA_01": [10, 11],
            "AREA_02": [],
            "AREA_03": [12],
            "AREA_04": [],
        }
    )

    areas, missing = mapping.areas_for_cameras([10, 12, 999])

    assert areas == ["AREA_01", "AREA_03"]
    assert missing == [999]


def test_camera_mapping_rejects_duplicate_camera_ids():
    with pytest.raises(AlarmConfigurationError, match="both AREA_01 and AREA_02"):
        CameraAreaMapping(
            {
                "AREA_01": [10],
                "AREA_02": [10],
                "AREA_03": [],
                "AREA_04": [],
            }
        )


def test_blank_output_configuration_is_valid_and_disabled(tmp_path):
    path = tmp_path / "outputs.json"
    path.write_text(
        json.dumps({"AREA_01": {"enabled": False}}),
        encoding="utf-8",
    )

    outputs = load_alarm_outputs(path)

    assert set(outputs) == {"AREA_01", "AREA_02", "AREA_03", "AREA_04"}
    assert all(not output.enabled for output in outputs.values())


def test_enabled_http_configuration_requires_base_url(tmp_path):
    path = tmp_path / "outputs.json"
    path.write_text(
        json.dumps({"AREA_01": {"enabled": True}}),
        encoding="utf-8",
    )

    with pytest.raises(AlarmConfigurationError, match="requires base_url"):
        load_alarm_outputs(path)


def test_enabled_http_configuration_accepts_complete_target(tmp_path):
    path = tmp_path / "outputs.json"
    path.write_text(
        json.dumps(
            {
                "AREA_01": {
                    "enabled": True,
                    "base_url": "http://192.168.1.72",
                    "on_path": "/AllOn",
                    "off_path": "/AllOff",
                }
            }
        ),
        encoding="utf-8",
    )

    outputs = load_alarm_outputs(path)

    area = outputs["AREA_01"]
    assert area.enabled is True
    assert area.base_url == "http://192.168.1.72"


@pytest.mark.parametrize(
    "config, expected_error",
    [
        (
            {"enabled": True},
            "requires base_url",
        ),
        (
            {
                "enabled": True,
                "base_url": "192.168.1.72",
                "on_path": "/AllOn",
                "off_path": "/AllOff",
            },
            "absolute http",
        ),
        (
            {
                "enabled": True,
                "base_url": "http://192.168.1.72",
                "on_path": "AllOn",
                "off_path": "/AllOff",
            },
            "must start with",
        ),
    ],
)
def test_invalid_http_configuration_is_rejected(tmp_path, config, expected_error):
    path = tmp_path / "invalid-http.json"
    path.write_text(json.dumps({"AREA_01": config}), encoding="utf-8")

    with pytest.raises(AlarmConfigurationError, match=expected_error):
        load_alarm_outputs(path)


def test_health_event_schema_rejects_resource_transition_mismatch():
    with pytest.raises(ValidationError, match="requires resource_type=camera"):
        HealthEventBatch.model_validate(
            {
                "event_id": "batch-1",
                "event_type": "health_alert_batch",
                "timestamp": 1.0,
                "time": "26/08/19_10:00:00.000",
                "events": [
                    {
                        "event_id": "event-1",
                        "type": "CAMERA_DISCONNECTED",
                        "resource_type": "client",
                        "resource_id": 1,
                        "status": "DISCONNECTED",
                        "timestamp": 1.0,
                        "time": "26/08/19_10:00:00.000",
                    }
                ],
            }
        )
