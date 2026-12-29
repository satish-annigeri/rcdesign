import shutil
import tomllib
from pathlib import Path

import pytest

from rcdesign import set_version
from rcdesign.set_version import VERSION_FILES, bump, get_ver, plan_changes, set_ver


with open("pyproject.toml", "rb") as f:
    data = tomllib.load(f)
    release = data["project"]["version"]


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A copy of the files that hold the version, all set to 1.2.3, for the tool to work on."""
    for name in VERSION_FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(set_version.ROOT_DIR / name, tmp_path / name)
    monkeypatch.setattr(set_version, "ROOT_DIR", tmp_path)
    for path, (_, new) in plan_changes(release, "1.2.3").items():
        path.write_bytes(new)
    return tmp_path


def contents(root: Path) -> dict[str, bytes]:
    return {name: (root / name).read_bytes() for name in VERSION_FILES}


class TestSetVer:
    def test_get_ver(self):
        ver = get_ver("pyproject.toml")
        assert isinstance(ver, str)
        assert ver.count(".") == 2  # Should be in major.minor.patch format
        assert ver == release

    def test_bump(self, monkeypatch):
        monkeypatch.setattr(set_version, "get_ver", lambda: "1.2.3")
        assert bump("patch") == "1.2.4"
        assert bump("minor") == "1.3.0"
        assert bump("major") == "2.0.0"
        assert bump("0.1.2") == "0.1.2"  # Should return the same version
        assert bump("invalid") == "0.0.0"  # Invalid input should return default

    def test_files_agree(self):
        plan_changes(release, release)  # Raises an error if any file holds another version

    def test_show(self, project):
        assert set_ver([]) == "rcdesign v1.2.3"

    @pytest.mark.parametrize("part, new_ver", [("patch", "1.2.4"), ("minor", "1.3.0"), ("major", "2.0.0")])
    def test_set_ver(self, project, part, new_ver):
        before = contents(project)
        set_ver(["--bump", part])
        after = contents(project)
        for name in VERSION_FILES:
            old_lines, new_lines = before[name].splitlines(True), after[name].splitlines(True)
            assert len(old_lines) == len(new_lines)
            changed = [(a, b) for a, b in zip(old_lines, new_lines) if a != b]
            assert len(changed) == 1
            assert changed[0][1] == changed[0][0].replace(b"1.2.3", new_ver.encode())
        lock = tomllib.loads(after["uv.lock"].decode())
        assert [p["version"] for p in lock["package"] if p["name"] == "rcdesign"] == [new_ver]

    def test_dry_run(self, project):
        before = contents(project)
        message = set_ver(["--bump", "patch", "--dry-run"])
        assert contents(project) == before
        assert "1.2.4" in message
        assert all(name in message for name in VERSION_FILES)

    @pytest.mark.parametrize("args", [["--bump"], ["--bump", "other"], ["--dry-run"], ["--bump", "patch", "--dryrun"]])
    def test_invalid_options(self, project, args):
        before = contents(project)
        with pytest.raises(SystemExit):
            set_ver(args)
        assert contents(project) == before

    def test_files_disagree(self, project):
        conf = project / "docs/conf.py"
        conf.write_text(conf.read_text().replace("1.2.3", "1.2.2"))
        before = contents(project)
        with pytest.raises(ValueError, match="docs/conf.py"):
            set_ver(["--bump", "patch"])
        assert contents(project) == before

    def test_failed_write(self, project, monkeypatch):
        before = contents(project)
        write_bytes = Path.write_bytes

        def fail_on_last(path, new):
            if path.name == "conf.py" and b"1.2.4" in new:
                write_bytes(path, new[:10])  # Leave a partly written file, as a full disk would
                raise OSError("disk full")
            return write_bytes(path, new)

        monkeypatch.setattr(Path, "write_bytes", fail_on_last)
        with pytest.raises(OSError, match="disk full"):
            set_ver(["--bump", "patch"])
        assert contents(project) == before
