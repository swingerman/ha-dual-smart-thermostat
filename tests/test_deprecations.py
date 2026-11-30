"""Guard: the climate entity must not use APIs Home Assistant has deprecated."""

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).parent.parent


def test_no_deprecated_ha_api() -> None:
    """HA logs deprecated entity members once, when the class is created.

    That happens at first import, which the test session has long done, so
    import the module in a fresh interpreter and require a silent stderr.
    """
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import custom_components.dual_smart_thermostat.climate",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "deprecated" not in result.stderr, result.stderr
