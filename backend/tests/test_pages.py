import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize("path", ["/", "/privacy"])
def test_public_pages_need_no_sign_in(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "eva.karkar@gmail.com" in response.text


def test_privacy_covers_what_google_asks_for(client: TestClient) -> None:
    text = client.get("/privacy").text
    for phrase in (
        "Google Calendar, read-only",
        "never sold",
        "Anthropic",
        "can technically access the database",
        "deleted",
        "Limited Use",
    ):
        assert phrase in text
