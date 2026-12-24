# Copyright 2026 - Foobucket
"""Check the staged source tree against the GitHub and Marketplace archive limits."""

import json
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "udot_utah"


def main() -> None:
    """Check both Git blob sizes and the compressed zip generated from those blobs."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    metadata = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert manifest["version"] == project["version"]
    assert f"/udot_utah/{project['version']}" in (COMPONENT / "studio.py").read_text(encoding="utf-8")
    assert metadata["homeassistant"] == "2026.12.3"
    assert not manifest["requirements"]

    def git(*args: str) -> bytes:
        """Read only the versioned contents, including staged changes."""
        return subprocess.check_output(("git", *args), cwd=ROOT)

    tree = git("write-tree").decode().strip()
    items = git("ls-tree", "-rlz", tree).rstrip(b"\0").split(b"\0")
    directories = {Path(".")}
    total = 0
    for item in items:
        header, path = item.split(b"\t", 1)
        mode, kind, _, size = header.split()
        assert mode in (b"100644", b"100755") and kind == b"blob", path
        assert int(size) < 50_000_000, path
        directories.update(Path(path.decode()).parents)
        total += int(size)
    count = len(items) + len(directories)
    assert count <= 500 and total <= 25_000_000
    compressed = len(git("archive", "--format=zip", "--prefix=UDOT-Utah/", tree))
    assert compressed <= 25_000_000
    print(f"{len(items)} files, {count} entries, {total:,} bytes, {compressed:,} bytes compressed")


if __name__ == "__main__":
    main()
