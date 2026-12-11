"""pyproject.toml (Vercel) and requirements.txt (local, CI, Docker) must pin
the same runtime dependencies."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _requirements() -> set[str]:
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return {line.split("#")[0].strip() for line in lines if line.split("#")[0].strip()}


def test_pyproject_dependencies_match_requirements():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert set(pyproject["project"]["dependencies"]) == _requirements()


def test_vercel_entrypoint_points_to_the_fastapi_app():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    module, _, attr = pyproject["tool"]["vercel"]["entrypoint"].partition(":")

    assert (ROOT / (module.replace(".", "/") + ".py")).exists()
    assert attr == "app"
