# Copyright 2026 - Foobucket
"""Run release checks without keeping dependencies or test output in the checkout."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path("custom_components/udot_utah/www")


def check_python(work: Path, env: dict[str, str]) -> None:
    """Install the pinned test group in a private environment and enforce full coverage."""
    venv = work / "venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    report = work / "coverage.json"

    def run(*command: str | Path) -> None:
        print("+", *command, flush=True)
        subprocess.run(command, cwd=ROOT, env=env, check=True)

    run(sys.executable, "-m", "venv", venv)
    run(python, "-m", "pip", "install", "--no-cache-dir", "--group", "test")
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
        run("exec", "playwright", "install", *options, "chromium")
    run("test")


def check(suite: str, *, with_deps: bool = False) -> None:
    """Each invocation owns exactly one directory, even during concurrent checks."""
    with TemporaryDirectory(prefix="udot-check-") as directory:
        work = Path(directory)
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
        if suite in ("python", "all"):
            check_python(work, env)
        if suite in ("frontend", "all"):
            check_frontend(work, env, with_deps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", nargs="?", choices=("python", "frontend", "all"), default="all")
    parser.add_argument("--with-deps", action="store_true", help="Install Linux browser system dependencies")
    args = parser.parse_args()
    try:
        check(args.suite, with_deps=args.with_deps)
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
