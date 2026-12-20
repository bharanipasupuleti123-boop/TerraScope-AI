from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.api.routes import satellite
from app.main import app
from app.services.satellite_service import InsufficientSatelliteObservationsError

client = TestClient(app)
VALID_REQUEST = {
    "area_of_interest": {
        "type": "Polygon",
        "coordinates": [
            [
                [-122.5, 37.7],
                [-122.4, 37.7],
                [-122.4, 37.8],
                [-122.5, 37.7],
            ]
        ],
    },
    "baseline_period": {
        "start_date": "2022-01-01",
        "end_date": "2022-03-31",
    },
    "comparison_period": {
        "start_date": "2023-01-01",
        "end_date": "2023-03-31",
    },
}


def test_satellite_route_reports_missing_observations_as_unprocessable(
    monkeypatch,
) -> None:
    retrieve = Mock(
        side_effect=InsufficientSatelliteObservationsError(
            "No Sentinel-2 observations intersect the AOI."
        )
    )
    monkeypatch.setattr(satellite, "retrieve_sentinel2_comparison", retrieve)

    response = client.post("/api/v1/satellite/sentinel-2/retrieve", json=VALID_REQUEST)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "insufficient_observations"
    assert response.json()["error"]["message"] == "No Sentinel-2 observations intersect the AOI."
    retrieve.assert_called_once()


def test_satellite_route_validates_request_before_retrieval(monkeypatch) -> None:
    retrieve = Mock()
    monkeypatch.setattr(satellite, "retrieve_sentinel2_comparison", retrieve)
    invalid_request = {
        **VALID_REQUEST,
        "comparison_period": {
            "start_date": "2022-03-31",
            "end_date": "2023-03-31",
        },
    }

    response = client.post(
        "/api/v1/satellite/sentinel-2/retrieve",
        json=invalid_request,
    )

    assert response.status_code == 422
    retrieve.assert_not_called()
