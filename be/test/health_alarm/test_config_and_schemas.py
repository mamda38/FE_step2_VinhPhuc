import json

import pytest
from pydantic import ValidationError

from app.health_alarm.config import (
    AREA_NAMES,
    DEFAULT_CAMERA_MAPPING_PATH,
    DEFAULT_OUTPUT_CONFIG_PATH,
    AlarmConfigurationError,
    AlarmOutputConfig,
    CameraAreaMapping,
    load_alarm_outputs,
    load_camera_area_mapping,
)
from app.health_alarm.schemas import HealthEventBatch


def test_camera_mapping_resolves_multiple_areas_and_missing_ids():
    mapping = CameraAreaMapping(
        {
            "DCC": [10, 11],
            "MS2-1": [],
            "MS2-2": [12],
            "PA": [],
        }
    )

    areas, missing = mapping.areas_for_cameras([10, 12, 999])

    assert areas == ["DCC", "MS2-2"]
    assert missing == [999]


def test_camera_mapping_rejects_duplicate_camera_ids():
    with pytest.raises(AlarmConfigurationError, match="both DCC and MS2-1"):
        CameraAreaMapping(
            {
                "DCC": [10],
                "MS2-1": [10],
                "MS2-2": [],
                "PA": [],
            }
        )


def test_blank_output_configuration_is_valid_and_disabled(tmp_path):
    path = tmp_path / "outputs.json"
    path.write_text(
        json.dumps({"DCC": {"enabled": False}}),
        encoding="utf-8",
    )

    outputs = load_alarm_outputs(path)

    assert set(outputs) == {"DCC", "MS2-1", "MS2-2", "PA", "WE"}
    assert all(not output.enabled for output in outputs.values())


def test_enabled_http_configuration_requires_base_url(tmp_path):
    path = tmp_path / "outputs.json"
    path.write_text(
        json.dumps({"DCC": {"enabled": True}}),
        encoding="utf-8",
    )

    with pytest.raises(AlarmConfigurationError, match="requires base_url"):
        load_alarm_outputs(path)


def test_enabled_http_configuration_accepts_complete_target(tmp_path):
    path = tmp_path / "outputs.json"
    path.write_text(
        json.dumps(
            {
                "DCC": {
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

    area = outputs["DCC"]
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
    path.write_text(json.dumps({"DCC": config}), encoding="utf-8")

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


def test_deployed_area_configs_load_and_cover_all_sites():
    expected_areas = {"DCC", "MS2-1", "MS2-2", "PA", "WE"}
    mapping = load_camera_area_mapping(DEFAULT_CAMERA_MAPPING_PATH)
    outputs = load_alarm_outputs(DEFAULT_OUTPUT_CONFIG_PATH)

    assert set(AREA_NAMES) == expected_areas
    assert set(mapping.area_to_camera_ids) == expected_areas
    assert set(outputs) == expected_areas
    assert all(mapping.area_to_camera_ids[area] for area in expected_areas)
    for camera_id, area in [(12, "DCC"), (38, "MS2-1"), (22, "MS2-2"), (132, "PA"), (103, "WE")]:
        assert mapping.area_for_camera(camera_id) == area


def test_camera_mapping_still_rejects_unknown_area():
    with pytest.raises(AlarmConfigurationError, match="unknown area"):
        CameraAreaMapping({"UNKNOWN_SITE": [10]})


def test_output_config_still_rejects_unknown_area(tmp_path):
    path = tmp_path / "unknown-area.json"
    path.write_text(json.dumps({"UNKNOWN_SITE": {"enabled": False}}), encoding="utf-8")

    with pytest.raises(AlarmConfigurationError, match="unknown area"):
        load_alarm_outputs(path)


def test_alarm_proxy_default_preserves_environment_policy():
    assert AlarmOutputConfig().proxy_mode == "environment"


@pytest.mark.parametrize("mode", ["environment", "explicit", "direct"])
def test_alarm_proxy_mode_is_supported(mode):
    assert AlarmOutputConfig(proxy_mode=mode).proxy_mode == mode


@pytest.mark.parametrize("kwargs", [
    {"proxy_mode": "invalid"},
    {"proxy_mode": "explicit", "proxy_username_env": "PROXY_USER"},
    {"proxy_mode": "explicit", "proxy_password_env": "PROXY_PASS"},
    {"proxy_mode": "direct", "proxy_username_env": "PROXY_USER", "proxy_password_env": "PROXY_PASS"},
    {"proxy_mode": "explicit", "proxy_url_env": "http://user:secret@proxy"},
])
def test_alarm_proxy_config_rejects_invalid_or_ambiguous_settings(kwargs):
    with pytest.raises(ValidationError):
        AlarmOutputConfig(**kwargs)
