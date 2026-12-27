"""
Test Suite: Requests From Other Websites

Any website open in the browser can send requests to this computer. Only the
app's own pages may get through.
"""
import re
import uuid
from pathlib import Path

import pytest

from backend.api.main import APP_ORIGINS

PROJECT_ROOT = Path(__file__).resolve().parents[3]

OTHER_WEBSITES = [
    "https://example.com",
    "http://localhost:3000",
    "https://localhost:5174",
    "http://localhost:5174.example.com",
    "null",
]


def _application():
    return {
        "job_url": f"https://example.com/{uuid.uuid4()}",
        "company": "Sample Co",
        "position": "Tester",
    }


@pytest.mark.parametrize("origin", OTHER_WEBSITES)
def test_other_websites_cannot_read(client, origin):
    response = client.get("/api/applications", headers={"Origin": origin})
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("origin", OTHER_WEBSITES)
def test_other_websites_cannot_change_anything(client, origin):
    app_id = client.post("/api/applications", json=_application()).json()["data"]["id"]
    before = client.get("/api/applications").json()["data"]

    headers = {"Origin": origin}
    assert client.post("/api/applications", json=_application(), headers=headers).status_code == 403
    assert client.delete(f"/api/applications/{app_id}", headers=headers).status_code == 403

    assert client.get("/api/applications").json()["data"] == before


def test_addresses_pretending_to_be_this_computer_are_refused(client):
    response = client.get("/api/applications", headers={"Host": "example.com:5000"})
    assert response.status_code == 400


@pytest.mark.parametrize("host", ["localhost:5000", "127.0.0.1:5000", "localhost:5001"])
@pytest.mark.parametrize("origin", APP_ORIGINS)
def test_the_app_itself_works(client, host, origin):
    headers = {"Host": host, "Origin": origin}
    created = client.post("/api/applications", json=_application(), headers=headers)
    assert created.status_code == 200
    assert created.headers["access-control-allow-origin"] == origin


def test_screen_uses_an_accepted_port():
    config = (PROJECT_ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
    port = re.search(r"\bport: (\d+)", config).group(1)
    assert f"http://localhost:{port}" in APP_ORIGINS
    assert "strictPort: true" in config


@pytest.mark.parametrize("path", ["backend/api/main.py", "start_react_ui.bat", "USAGE_GUIDE.md"])
def test_server_only_listens_on_this_computer(path):
    text = (PROJECT_ROOT / path).read_text(encoding="utf-8")
    assert "0.0.0.0" not in text
