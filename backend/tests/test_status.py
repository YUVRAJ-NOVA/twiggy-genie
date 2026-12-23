import pytest
from fastapi.testclient import TestClient

from twiggy.main import app

pytestmark = pytest.mark.usefixtures("database")


def test_server_is_alive() -> None:
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}


def test_status_matches_the_contest_dataset() -> None:
    with TestClient(app) as client:
        body = client.get("/api/status").json()
    assert (body["restaurants"], body["open_restaurants"], body["dishes"]) == (120, 111, 3000)
    assert len(body["cities"]) == 6
