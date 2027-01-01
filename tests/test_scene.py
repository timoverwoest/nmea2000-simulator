"""The 3D view: its calculations, and what the server gives it."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).parents[1]
# macOS has an engine without Node.
_JAVASCRIPT_CORE = (
    "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
)


def _engine() -> list[str]:
    if node := shutil.which("node"):
        return [node]
    return [_JAVASCRIPT_CORE, "-m"] if Path(_JAVASCRIPT_CORE).exists() else []


def test_calculations_of_the_3d_view():
    engine = _engine()
    if not engine:
        assert "CI" not in os.environ, "the checks on GitHub need Node"
        pytest.skip("no JavaScript engine")
    result = subprocess.run(  # noqa: S603 -- a fixed program and script
        [*engine, str(ROOT / "tests" / "scene_test.mjs")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "passed" in result.stdout


def test_3d_view_is_only_loaded_when_it_opens():
    scripts = ROOT / "nmea2000_simulator" / "n2ksim" / "web" / "static" / "js"
    for path in scripts.glob("*.js"):
        if not path.name.startswith("scene"):
            text = path.read_text(encoding="utf-8")
            assert 'from "./scene' not in text, path.name
    assert 'import("./scene.js")' in (scripts / "chart.js").read_text(encoding="utf-8")
