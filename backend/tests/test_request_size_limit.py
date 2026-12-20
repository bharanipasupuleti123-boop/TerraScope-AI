from fastapi.testclient import TestClient

from app.main import app
from app.middleware import MAX_REQUEST_BODY_BYTES


def test_oversized_api_request_returns_structured_413_with_cors() -> None:
    response = TestClient(app).post(
        "/api/v1/analyses",
        content=b"x" * (MAX_REQUEST_BODY_BYTES + 1),
        headers={
            "Content-Type": "application/json",
            "Origin": "http://localhost:5173",
        },
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
