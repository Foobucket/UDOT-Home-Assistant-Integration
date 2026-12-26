# Copyright 2026 - Foobucket
"""Protect the storage and release guarantees of the development checks."""

import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml

from tools import check


@pytest.mark.parametrize("outcome", [None, subprocess.CalledProcessError(1, "pytest"), KeyboardInterrupt()])
def test_check_workspace_is_disposable(monkeypatch, tmp_path, outcome):
    """Clear the current run on success, test failure and an interrupted command."""
    existing = tmp_path / "existing.txt"
    existing.write_text("keep", encoding="utf-8")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    workspaces = []

    def simulate(work, env):
        workspaces.append(work)
        for key in ("TMP", "TMPDIR", "TEMP", "COVERAGE_FILE", "PLAYWRIGHT_BROWSERS_PATH", "XDG_CACHE_HOME"):
            assert Path(env[key]).is_relative_to(work)
        (work / "venv").mkdir()
        (work / "venv" / "test-output").touch()
        if outcome:
            raise outcome

    monkeypatch.setattr(check, "check_python", simulate)
    if outcome:
        with pytest.raises(type(outcome)):
            check.check("python")
    else:
        check.check("python")
    assert len(workspaces) == 1 and not workspaces[0].exists()
    assert existing.read_text(encoding="utf-8") == "keep"


def test_compare_packaged_assets(tmp_path):
    """Detect missing, modified and obsolete modules without rebuilding in place."""
    built, packaged = tmp_path / "built", tmp_path / "packaged"
    built.mkdir()
    packaged.mkdir()
    (built / "panel.js").touch()
    with pytest.raises(SystemExit, match="panel.js"):
        check.check_assets(built, packaged)
    (packaged / "panel.js").touch()
    check.check_assets(built, packaged)
    (built / "panel.js").write_bytes(b"changed")
    with pytest.raises(SystemExit, match="panel.js"):
        check.check_assets(built, packaged)
    (built / "panel.js").unlink()
    with pytest.raises(SystemExit, match="panel.js"):
        check.check_assets(built, packaged)


def test_workflows_keep_dependencies_on_the_runner():
    """Reject cache uploads and keep write access away from checkouts and pull request code."""
    for path in (check.ROOT / ".github/workflows").glob("*.yml"):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        cleanup = path.name == "cleanup.yml"
        assert workflow["permissions"] == ({"actions": "write"} if cleanup else {"contents": "read"})
        for job in workflow["jobs"].values():
            for step in job["steps"]:
                action = step.get("uses", "").split("@")[0]
                assert not action.startswith("actions/cache")
                inputs = step.get("with", {})
                assert not inputs.get("cache")
                if action == "actions/setup-node":
                    assert inputs["package-manager-cache"] is False
                if cleanup:
                    assert not action
                    assert step["run"].startswith("gh cache delete --all --succeed-on-no-caches ")
