import tomllib
from pathlib import Path

import rcdesign as rcd


class TestRcdesign:
    def test_01(self):
        pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
        assert rcd.__version__ == tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]
