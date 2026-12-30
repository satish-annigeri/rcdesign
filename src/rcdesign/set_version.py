import argparse
import re
import sys
import tomllib
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]

# Every file that holds the version, with a pattern that matches its version exactly once.
# Group 1 is the text before the version.
VERSION_FILES = {
    "pyproject.toml": r'^(version = ")[^"]+',
    "uv.lock": r'^(name = "rcdesign"\r?\nversion = ")[^"]+',
    "src/rcdesign/__about__.py": r'^(__version__ = ")[^"]+',
    "docs/conf.py": r'^(release = ")[^"]+',
    # The badge holds the version itself: GitHub and PyPI keep their own copy of each image, so a badge
    # whose address stays the same can show an old version long after a release.
    "README.md": r"(https://img\.shields\.io/badge/pypi-v)[^-]+(?=-)",
}


def get_ver(src_ver: str = "pyproject.toml"):
    """Get the current version of the project from the specified source file.
    Args:
        src_ver (str): The source file from which to read the version. Default is "pyproject.toml".
    Returns:
        str: The current version of the project.
    """
    fpath = ROOT_DIR / src_ver
    with open(fpath, "rb") as f:
        data = tomllib.load(f)
    ver = data["project"]["version"]
    return ver


def bump(next_ver: str) -> str:
    """Bump the version number based on the specified type (major, minor, patch) or return the specified version.
    Args:
        next_ver (str): The type of version bump ("major", "minor", "patch") or a specific version string.
    Returns:
        str: The new version number based on the specified type or the specified version string.
    """
    pattern = r"(\d+).(\d+).(\d+)"

    if next_ver.lower() in ["major", "minor", "patch"]:
        current_ver = get_ver()
        m = re.match(pattern, current_ver)
        if m:  # Current version is known to follow "major.minor.patch" format
            major, minor, patch = m.groups()
            match next_ver.lower():
                case "patch":
                    return f"{major}.{minor}.{int(patch) + 1}"
                case "minor":
                    return f"{major}.{int(minor) + 1}.{0}"
                case "major":
                    return f"{int(major) + 1}.{0}.{0}"
                case _:
                    return "0.0.0"
        else:  # Current version does not follow "major.minor.patch" format
            return "0.0.0"
    else:
        m = re.match(pattern, next_ver)
        if m:
            return f"{next_ver}"
        else:
            return "0.0.0"


def plan_changes(current_ver: str, new_ver: str) -> dict[Path, tuple[bytes, bytes]]:
    """Work out the change to each file that holds the version, without writing anything.
    Args:
        current_ver (str): The version every file is expected to hold now.
        new_ver (str): The version to change to.
    Returns:
        dict[Path, tuple[bytes, bytes]]: The old and new contents of each file.
    Raises:
        ValueError: If a file does not hold the current version exactly once.
    """
    changes = {}
    for name, pattern in VERSION_FILES.items():
        path = ROOT_DIR / name
        old = path.read_bytes()  # Bytes, so that line endings are kept as they are
        text = old.decode("utf-8")
        matches = list(re.finditer(pattern, text, flags=re.MULTILINE))
        if len(matches) != 1:
            raise ValueError(f"{name}: expected one version, found {len(matches)}")
        m = matches[0]
        found = text[m.end(1) : m.end()]
        if found != current_ver:
            raise ValueError(f"{name}: holds version {found}, but pyproject.toml holds {current_ver}")
        changes[path] = (old, (text[: m.end(1)] + new_ver + text[m.end() :]).encode("utf-8"))
    return changes


def write_changes(changes: dict[Path, tuple[bytes, bytes]]) -> None:
    """Write the new contents of every file. If a write fails, put back the old contents of all of them.
    Args:
        changes (dict[Path, tuple[bytes, bytes]]): The old and new contents of each file.
    """
    started = []
    try:
        for path, (_, new) in changes.items():
            started.append(path)
            path.write_bytes(new)
    except BaseException:
        for path in started:
            old = changes[path][0]
            if path.read_bytes() != old:
                path.write_bytes(old)
        raise


def set_ver(args: list[str] | None = None) -> str:
    """Get or set the version of the project based on command line arguments.

    If no arguments are provided, it returns the current version.
    "--bump" followed by "patch", "minor", or "major" changes the version in every file in VERSION_FILES.
    Adding "--dry-run" lists the files that would change, without writing to them.
    Args:
        args (list[str] | None): The arguments. Default is the command line arguments.
    Returns:
        str: A message indicating the current version, or the change made.
    """
    parser = argparse.ArgumentParser(
        prog="python -m rcdesign.set_version", description="Show or change the version of rcdesign.", allow_abbrev=False
    )
    parser.add_argument("--bump", choices=["patch", "minor", "major"], help="part of the version to increase")
    parser.add_argument("--dry-run", action="store_true", help="show the changes without making them")
    opts = parser.parse_args(args)
    if opts.dry_run and not opts.bump:
        parser.error("--dry-run needs --bump")

    current_ver = get_ver()
    if not opts.bump:
        return f"rcdesign v{current_ver}"

    if not re.fullmatch(r"\d+\.\d+\.\d+", current_ver):
        raise ValueError(f"pyproject.toml: cannot bump version {current_ver}, it is not major.minor.patch")
    new_ver = bump(opts.bump)
    changes = plan_changes(current_ver, new_ver)
    if not opts.dry_run:
        write_changes(changes)
    action = "Would change" if opts.dry_run else "Changed"
    files = "\n".join(f"  {name}" for name in VERSION_FILES)
    return f'{action} version from "{current_ver}" to "{new_ver}" in:\n{files}'


# Development tool, run from the source folder: uv run python -m rcdesign.set_version --bump patch --dry-run
if __name__ == "__main__":
    try:
        print(set_ver())
    except (OSError, ValueError) as e:
        sys.exit(f"Version not changed. {e}")
