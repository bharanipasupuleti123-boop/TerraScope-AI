from pathlib import Path
from unittest.mock import Mock

import ee
from fastapi.testclient import TestClient
from google.auth.exceptions import DefaultCredentialsError

from app.core.config import PROJECT_ROOT, Settings
from app.main import app
from app.services import earth_engine_service

client = TestClient(app)
STATUS_URL = "/api/v1/earth-engine/status"


def set_project(monkeypatch, project_id: str | None) -> None:
    monkeypatch.setattr(
        earth_engine_service,
        "get_settings",
        lambda: Settings(ee_project_id=project_id),
    )


def reset_initialization(monkeypatch) -> None:
    monkeypatch.setattr(earth_engine_service, "_initialized_project_id", None)


def test_status_is_unavailable_without_project_and_does_not_initialize(monkeypatch) -> None:
    set_project(monkeypatch, None)
    reset_initialization(monkeypatch)
    initialize = Mock(side_effect=AssertionError("Must not initialize without a project"))
    monkeypatch.setattr(earth_engine_service.ee, "Initialize", initialize)

    response = client.get(STATUS_URL)

    assert response.status_code == 200
    assert response.json() == {
        "available": False,
        "project_id_configured": False,
        "reason": "not_configured",
        "message": "Set EE_PROJECT_ID to a Google Cloud project with Earth Engine enabled.",
    }
    initialize.assert_not_called()


def test_settings_read_ee_project_id_from_environment(monkeypatch) -> None:
    monkeypatch.setenv("EE_PROJECT_ID", "environment-project")
    monkeypatch.setenv("EARTH_ENGINE_PROJECT_ID", "legacy-project")

    settings = Settings(_env_file=None)

    assert settings.ee_project_id == "environment-project"


def test_settings_load_root_env_file_when_started_from_backend_directory(
    monkeypatch, tmp_path
) -> None:
    configured_env_file = Settings.model_config["env_file"]
    assert configured_env_file == PROJECT_ROOT / ".env"
    root = tmp_path / "workspace"
    backend_directory = root / "backend"
    backend_directory.mkdir(parents=True)
    env_file = root / ".env"
    env_file.write_text("EE_PROJECT_ID=root-env-project\n", encoding="utf-8")
    monkeypatch.setattr(
        Settings,
        "model_config",
        {**Settings.model_config, "env_file": env_file},
    )
    monkeypatch.delenv("EE_PROJECT_ID", raising=False)
    monkeypatch.chdir(backend_directory)

    settings = Settings()

    assert settings.ee_project_id == "root-env-project"
    assert Settings.model_config["env_file"] == env_file
    assert PROJECT_ROOT == Path(__file__).resolve().parents[2]


def test_status_initializes_and_checks_earth_engine(monkeypatch) -> None:
    set_project(monkeypatch, "test-earth-engine-project")
    reset_initialization(monkeypatch)
    initialize = Mock()
    get_info = Mock(return_value="TerraWatch AI connected!")
    monkeypatch.setattr(earth_engine_service.ee, "Initialize", initialize)
    string = Mock()
    string.getInfo = get_info
    ee_string = Mock(return_value=string)
    monkeypatch.setattr(earth_engine_service.ee, "String", ee_string)

    response = client.get(STATUS_URL)

    assert response.status_code == 200
    assert response.json()["available"] is True
    assert response.json()["project_id_configured"] is True
    assert response.json()["reason"] is None
    initialize.assert_called_once_with(project="test-earth-engine-project")
    ee_string.assert_called_once_with("TerraWatch AI connected!")
    get_info.assert_called_once_with()


def test_status_reuses_initialization_but_checks_availability_each_time(monkeypatch) -> None:
    set_project(monkeypatch, "test-earth-engine-project")
    reset_initialization(monkeypatch)
    initialize = Mock()
    get_info = Mock(return_value="TerraWatch AI connected!")
    monkeypatch.setattr(earth_engine_service.ee, "Initialize", initialize)
    string = Mock()
    string.getInfo = get_info
    monkeypatch.setattr(earth_engine_service.ee, "String", Mock(return_value=string))

    first_response = client.get(STATUS_URL)
    second_response = client.get(STATUS_URL)

    assert first_response.json()["available"] is True
    assert second_response.json()["available"] is True
    initialize.assert_called_once_with(project="test-earth-engine-project")
    assert get_info.call_count == 2


def test_status_reports_missing_authentication_without_leaking_sdk_error(monkeypatch) -> None:
    set_project(monkeypatch, "test-earth-engine-project")
    reset_initialization(monkeypatch)
    monkeypatch.setattr(
        earth_engine_service.ee,
        "Initialize",
        Mock(side_effect=DefaultCredentialsError("private credential detail")),
    )

    response = client.get(STATUS_URL)

    assert response.status_code == 200
    assert response.json()["available"] is False
    assert response.json()["reason"] == "authentication_required"
    assert "private credential detail" not in response.text


def test_status_reports_invalid_project_or_access_without_leaking_sdk_error(monkeypatch) -> None:
    set_project(monkeypatch, "invalid-project")
    reset_initialization(monkeypatch)
    monkeypatch.setattr(
        earth_engine_service.ee,
        "Initialize",
        Mock(side_effect=ee.EEException("Permission denied for private project detail")),
    )

    response = client.get(STATUS_URL)

    assert response.status_code == 200
    assert response.json()["available"] is False
    assert response.json()["reason"] == "project_or_access_error"
    assert "private project detail" not in response.text


def test_status_reports_earth_engine_api_errors_and_logs_diagnostics(
    monkeypatch, caplog
) -> None:
    set_project(monkeypatch, "test-earth-engine-project")
    reset_initialization(monkeypatch)
    monkeypatch.setattr(earth_engine_service.ee, "Initialize", Mock())
    string = Mock()
    string.getInfo.side_effect = ee.EEException("temporary computation API failure")
    monkeypatch.setattr(earth_engine_service.ee, "String", Mock(return_value=string))

    response = client.get(STATUS_URL)

    assert response.status_code == 200
    assert response.json()["available"] is False
    assert response.json()["reason"] == "earth_engine_api_error"
    assert "temporary computation API failure" not in response.text
    assert "EEException" in caplog.text
    assert "temporary computation API failure" in caplog.text


def test_status_does_not_report_success_for_unexpected_connectivity_response(
    monkeypatch,
) -> None:
    set_project(monkeypatch, "test-earth-engine-project")
    reset_initialization(monkeypatch)
    monkeypatch.setattr(earth_engine_service.ee, "Initialize", Mock())
    string = Mock()
    string.getInfo.return_value = "unexpected"
    monkeypatch.setattr(earth_engine_service.ee, "String", Mock(return_value=string))

    response = client.get(STATUS_URL)

    assert response.json()["available"] is False
    assert response.json()["reason"] == "earth_engine_api_error"


def test_status_reports_unexpected_sdk_errors_without_leaking_details(monkeypatch) -> None:
    set_project(monkeypatch, "test-earth-engine-project")
    reset_initialization(monkeypatch)
    monkeypatch.setattr(
        earth_engine_service.ee,
        "Initialize",
        Mock(side_effect=RuntimeError("private SDK detail")),
    )

    response = client.get(STATUS_URL)

    assert response.status_code == 200
    assert response.json()["available"] is False
    assert response.json()["reason"] == "initialization_failed"
    assert "private SDK detail" not in response.text


def test_status_reports_missing_credentials_from_connectivity_request(monkeypatch) -> None:
    set_project(monkeypatch, "test-earth-engine-project")
    reset_initialization(monkeypatch)
    monkeypatch.setattr(earth_engine_service.ee, "Initialize", Mock())
    string = Mock()
    string.getInfo.side_effect = DefaultCredentialsError("private credential detail")
    monkeypatch.setattr(earth_engine_service.ee, "String", Mock(return_value=string))

    response = client.get(STATUS_URL)

    assert response.json()["available"] is False
    assert response.json()["reason"] == "authentication_required"
    assert "private credential detail" not in response.text


def test_health_endpoint_does_not_require_earth_engine(monkeypatch) -> None:
    monkeypatch.setattr(
        earth_engine_service.ee,
        "Initialize",
        Mock(side_effect=AssertionError("Health endpoint must not initialize EE")),
    )

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
