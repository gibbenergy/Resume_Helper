"""The startup script must install the browser version that Playwright needs."""
from pathlib import Path

SCRIPT = (Path(__file__).parents[3] / "start_react_ui.bat").read_text(encoding="utf-8").splitlines()


def test_browser_install_always_runs():
    """Any older browser folder used to count as installed, and PDF export then failed."""
    install = next(i for i, line in enumerate(SCRIPT) if "playwright install chromium" in line)
    assert not SCRIPT[install].startswith(" "), "the install must not be inside an if block"
    assert not any("ms-playwright" in line for line in SCRIPT)
