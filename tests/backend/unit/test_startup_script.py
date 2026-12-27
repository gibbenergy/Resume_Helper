"""The startup script must install the packages and the browser version that the app needs."""
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
SCRIPT = (ROOT / "start_react_ui.bat").read_text(encoding="utf-8").splitlines()


def test_packages_are_checked_on_every_start():
    """After an update of the app, the old packages used to stay, and the server did not start."""
    assert any(line.startswith("uv sync ") for line in SCRIPT), "the install must not be inside an if block"


@pytest.mark.parametrize("file", ["pyproject.toml", "requirements.txt"])
def test_old_litellm_is_not_enough(file):
    """model_catalog.py needs functions that older versions do not have."""
    assert "litellm>=1.115.1" in (ROOT / file).read_text(encoding="utf-8")


def test_browser_install_always_runs():
    """Any older browser folder used to count as installed, and PDF export then failed."""
    install = next(i for i, line in enumerate(SCRIPT) if "playwright install chromium" in line)
    assert not SCRIPT[install].startswith(" "), "the install must not be inside an if block"
    assert not any("ms-playwright" in line for line in SCRIPT)
