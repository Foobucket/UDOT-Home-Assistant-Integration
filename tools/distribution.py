# Copyright 2026 - Foobucket
"""Check the staged source tree against the GitHub and Marketplace archive limits."""

import json
import posixpath
import re
import subprocess
import tomllib
from io import BytesIO
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = "custom_components/udot_utah"
MAX_SOURCE = 5_000_000
MAX_ARCHIVE = 3_000_000
MEDIA = {".avif", ".gif", ".jpg", ".jpeg", ".png", ".svg", ".webp"}


def check_resources(files: dict[str, bytes]) -> None:
    """Check examples, documentation images and duplicate media in the staged archive."""
    references = set()
    images: dict[bytes, str] = {}
    for name, data in files.items():
        if name.endswith(".md"):
            for link in re.findall(r"\]\(([^)\s]+)\)", data.decode()):
                url = urlsplit(link)
                if not url.scheme and not url.netloc and url.path:
                    path = posixpath.join(posixpath.dirname(name), unquote(url.path))
                    references.add(posixpath.normpath(path))
        if PurePosixPath(name).suffix.lower() in MEDIA:
            if previous := images.get(data):
                raise SystemExit(f"Duplicate images: {previous}, {name}")
            images[data] = name
    # Home Assistant discovers brand assets and the panel without Markdown links.
    for name in files:
        if name.startswith(("docs/assets/", "dashboards/", "blueprints/")) and name not in references:
            raise SystemExit(f"No guide links to {name}. Link it or remove the unused resource.")


def check_manifest(files: dict[str, bytes]) -> None:
    """Read metadata from the same Git tree as the release files, even during partial staging."""
    version = tomllib.loads(files["pyproject.toml"].decode())["project"]["version"]
    manifest = json.loads(files[f"{COMPONENT}/manifest.json"])
    metadata = json.loads(files["hacs.json"])
    if (
        manifest["version"] != version
        or f"/udot_utah/{version}" not in files[f"{COMPONENT}/studio.py"].decode()
    ):
        raise SystemExit("Project, manifest and frontend versions must match.")
    if metadata["homeassistant"] != "2026.12.3" or manifest["requirements"]:
        raise SystemExit("Check the minimum Core version and integration dependencies.")


def main() -> None:
    """Check both Git blob sizes and the compressed zip generated from those blobs."""

    def git(*args: str) -> bytes:
        """Read only the versioned contents, including staged changes."""
        return subprocess.check_output(("git", *args), cwd=ROOT)

    tree = git("write-tree").decode().strip()
    items = git("ls-tree", "-rlz", tree).rstrip(b"\0").split(b"\0")
    directories = {PurePosixPath(".")}
    total = 0
    for item in items:
        header, path = item.split(b"\t", 1)
        mode, kind, _, size = header.split()
        name = PurePosixPath(path.decode())
        if mode not in (b"100644", b"100755") or kind != b"blob" or int(size) >= 50_000_000:
            raise SystemExit(f"Unexpected Git object or oversize file: {name}")
        if name.suffix.lower() in {".zip", ".tar", ".7z", ".rar", ".gz", ".tgz", ".pyc", ".bak"}:
            raise SystemExit(f"Remove the generated file or nested archive: {name}")
        directories.update(name.parents)
        total += int(size)
    count = len(items) + len(directories)
    if count > 500 or total > MAX_SOURCE:
        raise SystemExit(f"Source budget exceeded: {count} entries, {total:,} bytes.")
    prefix = "UDOT-Utah/"
    data = git("archive", "--format=zip", f"--prefix={prefix}", tree)
    compressed = len(data)
    if compressed > MAX_ARCHIVE:
        raise SystemExit(f"ZIP budget exceeded: {compressed:,} bytes.")
    with ZipFile(BytesIO(data)) as archive:
        files = {
            entry.filename.removeprefix(prefix): archive.read(entry)
            for entry in archive.infolist()
            if not entry.is_dir()
        }
    check_manifest(files)
    check_resources(files)
    print(f"{len(items)} files, {count} entries, {total:,} bytes, {compressed:,} bytes compressed")


if __name__ == "__main__":
    main()
