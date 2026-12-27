# Copyright 2026 - Foobucket
"""Run release checks without keeping dependencies or test output in the checkout."""

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path("custom_components/udot_utah/www")
PREFIX = "udot-check-"
MARKER = ".udot-check.lock"
STALE_SECONDS = 24 * 60 * 60
SKIP_WORKSPACE = (OSError, ValueError)


def _regular(path: Path, kind: int) -> bool:
    """Reject links, including Windows directory junctions and other reparse points."""
    mode = path.lstat()
    return stat.S_IFMT(mode.st_mode) == kind and not (
        getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


@contextmanager
def _lease(work: Path, *, create: bool):
    """Hold an exclusive lock until the check exits, even when it runs for over a day."""
    marker = work / MARKER
    identity = f"UDOT Utah checks v1 {work.name}\n".encode()
    if not create and (not _regular(marker, stat.S_IFREG) or marker.stat().st_nlink != 1):
        raise ValueError("Unexpected workspace marker")
    with marker.open("x+b" if create else "r+b") as stream:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if create:
            stream.write(identity)
            stream.flush()
        elif stream.read(len(identity) + 1) != identity:
            raise ValueError("Unrecognized workspace marker")
        yield


def clean_abandoned(parent: Path) -> None:
    """Reclaim only marked, private, idle check directories after a forced shutdown."""
    cutoff = time.time() - STALE_SECONDS
    for work in parent.glob(f"{PREFIX}*"):
        try:
            if not _regular(work, stat.S_IFDIR):
                continue
            info = work.stat()
            if os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
                continue
            with _lease(work, create=False):
                if (work / MARKER).stat().st_mtime > cutoff:
                    continue
            # Windows requires the handle closed before removal. Active checks never
            # reuse a workspace, so concurrent cleaners can only race to reclaim it.
            if _regular(work, stat.S_IFDIR) and os.path.samestat(info, work.stat()):
                shutil.rmtree(work)
                print("Removed an abandoned UDOT check directory.", flush=True)
        except SKIP_WORKSPACE:
            # A locked, unmarked, inaccessible or already reclaimed directory is fine.
            continue


def _logical_size(work: Path) -> int:
    """Count logical file bytes, including hard-linked copies, without following links."""
    total = 0
    pending = [work]
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for item in entries:
                    info = item.stat(follow_symlinks=False)
                    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue
                    if stat.S_ISREG(info.st_mode):
                        total += info.st_size
                    elif stat.S_ISDIR(info.st_mode):
                        pending.append(item.path)
        except OSError:
            continue  # A package manager may already have removed a file or directory.
    return total


@contextmanager
def _measure_disk(work: Path):
    """Sample while children run and once more before their workspace is released."""
    stop = threading.Event()
    peak = 0

    def sample() -> None:
        nonlocal peak
        while not stop.wait(5):
            peak = max(peak, _logical_size(work))

    monitor = threading.Thread(target=sample, daemon=True)
    monitor.start()
    try:
        yield
    finally:
        stop.set()
        monitor.join()
        peak = max(peak, _logical_size(work))
        print(f"Peak sampled workspace size: {peak / 1024**2:.1f} MiB", flush=True)
        if peak > 3 * 1024**3:
            print("::warning::The temporary workspace exceeded 3 GiB. Review installed dependencies.")


def check_python(work: Path, env: dict[str, str], *, maintenance: bool = False) -> None:
    """Install the pinned test group in a private environment and enforce full coverage."""
    venv = work / "venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    report = work / "coverage.json"

    def run(*command: str | Path) -> None:
        print("+", *command, flush=True)
        subprocess.run(command, cwd=ROOT, env=env, check=True)

    run(sys.executable, "-m", "venv", venv)
    # Upgrade only the disposable environment's installer. Check the wheel hash
    # before asking pip to resolve or build any of the Home Assistant packages.
    run(
        python,
        "-m",
        "pip",
        "install",
        "--no-cache-dir",
        "--only-binary=:all:",
        "--require-hashes",
        "-r",
        "tools/requirements.txt",
    )
    run(python, "-m", "pip", "install", "--no-cache-dir", "--group", "test")
    if maintenance:
        # Audit the actual support-floor packages before changing the environment.
        run(python, "tools/maintenance.py", "audit")
        run(python, "-m", "pip", "install", "--no-cache-dir", "--upgrade", "homeassistant")
        run(python, "-m", "pip", "check")
        run(python, "-m", "pip", "show", "homeassistant")
        run(python, "-m", "pytest", "-p", "no:cacheprovider", "--basetemp", work / "pytest")
        return
    run(python, "-m", "ruff", "check", "--no-cache", ".")
    run(python, "-m", "ruff", "format", "--no-cache", "--check", ".")
    run(python, "-m", "mypy", "--cache-dir", work / "mypy")
    run(
        python,
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "--basetemp",
        work / "pytest",
        "--cov",
        "--cov-branch",
        "--cov-report=term-missing",
        f"--cov-report=json:{report}",
    )
    # A rounded percentage can hide a single untested branch.
    totals = json.loads(report.read_text(encoding="utf-8"))["totals"]
    if totals["missing_lines"] or totals["missing_branches"]:
        raise SystemExit("Coverage must have zero missing statements and branches.")
    run(python, "-m", "tools.benchmark", "--check")


def check_assets(built: Path, packaged: Path) -> None:
    """Compare names and bytes in both directions, including obsolete modules."""
    names = {path.name for folder in (built, packaged) for path in folder.glob("*.js")}
    if not names:
        raise SystemExit("No JavaScript modules found.")
    for name in sorted(names):
        source, target = built / name, packaged / name
        if not source.is_file() or not target.is_file() or source.read_bytes() != target.read_bytes():
            raise SystemExit(f"Rebuild the packaged JavaScript and review {name}.")


def check_frontend(work: Path, env: dict[str, str], with_deps: bool) -> None:
    """Build a clean copy so compiler output and Playwright never replace local work."""
    pnpm = shutil.which("pnpm")
    if not pnpm:
        raise SystemExit("Install pnpm before running frontend checks.")
    if os.name == "nt":
        # The Windows command shell can drop a long PATH during package scripts.
        # Pass just the executables needed by the child process.
        system = Path(os.environ["SystemRoot"])
        paths = [Path(tool).parent for tool in (pnpm, shutil.which("node"), shutil.which("git")) if tool]
        env["PATH"] = os.pathsep.join(map(str, [*paths, system / "System32", system]))
    frontend = work / "frontend"
    # Stage new files first. Copy working contents so edits to tracked files are tested.
    paths = subprocess.check_output(("git", "ls-files", "-z", "--", "frontend"), cwd=ROOT)
    for entry in paths.split(b"\0"):
        if not entry:
            continue
        relative = Path(os.fsdecode(entry))
        source = ROOT / relative
        if not source.exists():
            continue
        if not source.resolve().is_relative_to(ROOT / "frontend") or not source.is_file():
            raise SystemExit(f"Unexpected frontend path: {relative}")
        destination = work / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)

    def run(*args: str) -> None:
        print("+ pnpm", *args, flush=True)
        subprocess.run((pnpm, *args), cwd=frontend, env=env, check=True)

    run("install", "--frozen-lockfile", "--ignore-scripts", "--store-dir", "../store")
    run("lint")
    run("build")
    check_assets(work / ASSETS, ROOT / ASSETS)
    if not env.get("CHROME_PATH"):
        options = ["--with-deps"] if with_deps else []
        browsers = ["chromium", "firefox", "webkit"] if with_deps else ["chromium"]
        run("exec", "playwright", "install", *options, *browsers)
    run("test")
    if with_deps and not env.get("CHROME_PATH"):
        # Chromium owns the aggregate coverage check. Keep the other engines
        # focused on critical interactions and reuse this disposable build.
        env["PLAIN"] = "1"
        for engine in ("firefox", "webkit"):
            run(
                "test",
                f"--browser={engine}",
                "--grep",
                "read-only card|first trip guide|Spanish navigation|notification preview never sends|shows typed summaries",
            )


def check(suite: str, *, with_deps: bool = False) -> None:
    """Each invocation owns exactly one directory, even during concurrent checks."""
    clean_abandoned(Path(gettempdir()))
    with (
        TemporaryDirectory(prefix=PREFIX) as directory,
        _lease(work := Path(directory), create=True),
        _measure_disk(work),
    ):
        env = dict(
            os.environ,
            TEMP=directory,
            TMP=directory,
            TMPDIR=directory,
            COVERAGE_FILE=str(work / ".coverage"),
            PYTHONDONTWRITEBYTECODE="1",
            PLAYWRIGHT_BROWSERS_PATH=str(work / "browsers"),
            XDG_CACHE_HOME=str(work / "cache"),
            npm_config_cache=str(work / "npm"),
        )
        # Inherited paths could load packages outside the environment under test.
        env.pop("PYTHONPATH", None)
        if suite in ("python", "all"):
            check_python(work, env)
        if suite in ("frontend", "all"):
            check_frontend(work, env, with_deps)
        if suite == "maintenance":
            check_python(work, env, maintenance=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "suite", nargs="?", choices=("python", "frontend", "all", "maintenance"), default="all"
    )
    parser.add_argument("--with-deps", action="store_true", help="Install Linux browser system dependencies")
    args = parser.parse_args()
    try:
        check(args.suite, with_deps=args.with_deps)
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
