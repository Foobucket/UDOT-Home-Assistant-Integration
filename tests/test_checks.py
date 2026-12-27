# Copyright 2026 - Foobucket
"""Protect the storage and release guarantees of the development checks."""

import ast
import os
import shutil
import subprocess
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from tools import check, distribution, maintenance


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


def test_abandoned_workspace_cleanup(tmp_path, monkeypatch):
    """An old timestamp alone must never justify removing a user's files or an active job."""
    old = time.time() - check.STALE_SECONDS - 100
    stale, busy, fresh, unmarked, foreign = [
        tmp_path / f"{check.PREFIX}{key}" for key in ("old", "busy", "new", "unknown", "foreign")
    ]
    for directory in (stale, busy, fresh, unmarked, foreign):
        directory.mkdir(mode=0o700)
    with check._lease(stale, create=True), check._lease(fresh, create=True):
        (stale / "report").write_bytes(b"unused")
    (foreign / check.MARKER).write_text("unrelated", encoding="utf-8")
    for directory in (foreign, stale):
        os.utime(directory / check.MARKER, (old, old))
    check.clean_abandoned(tmp_path)
    assert not stale.exists() and fresh.exists()
    with check._lease(busy, create=True):
        # Advance the cutoff beyond both live and abandoned jobs.
        monkeypatch.setattr(check, "STALE_SECONDS", -1)
        check.clean_abandoned(tmp_path)
        assert busy.exists()
    assert foreign.exists() and unmarked.exists()
    assert check._logical_size(foreign) == len(b"unrelated")


@pytest.mark.skipif(os.name == "nt", reason="Creating directory symlinks requires an additional privilege")
def test_linked_workspaces_are_ignored(tmp_path):
    """Never traverse a link that appears to be a stale workspace or a marker."""
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    with check._lease(outside, create=True):
        pass
    os.utime(outside / check.MARKER, (1, 1))
    (tmp_path / "udot-check-link").symlink_to(outside, target_is_directory=True)
    marked = tmp_path / "udot-check-marker"
    marked.mkdir(mode=0o700)
    (marked / check.MARKER).symlink_to(outside / check.MARKER)
    check.clean_abandoned(tmp_path)
    assert (outside / check.MARKER).exists() and marked.exists()
    assert check._logical_size(marked) == 0


def test_unused_examples_and_duplicate_images():
    """Treat Home Assistant brand assets as implicit resources."""
    files = {"custom_components/udot_utah/brand/icon.png": b"brand", "docs/assets/one.png": b"photo"}
    with pytest.raises(SystemExit, match="No guide"):
        distribution.check_resources(files)
    files["docs/example.md"] = b"![Photo](assets/one.png)"
    distribution.check_resources(files)
    with pytest.raises(SystemExit, match="Duplicate"):
        distribution.check_resources({**files, "docs/assets/two.jpg": b"photo"})


def test_system_python_entry_points():
    """The catalog and browser jobs use Ubuntu's Python before any project installation."""
    for module in (check, maintenance):
        ast.parse(Path(module.__file__).read_text(encoding="utf-8"), feature_version=(3, 12))


def test_catalog_grace_period():
    """Give the upstream catalog time to refresh, including missing or partially synced rows."""
    now = datetime(2026, 12, 25, tzinfo=UTC)
    latest = {"tag_name": "v2.1.0", "published_at": now.isoformat()}
    assert "::notice::" in maintenance.catalog_status(latest, {}, now)
    entry = {"full_name": maintenance.REPOSITORY, "domain": "udot_utah", "last_version": "v2.0.0"}
    catalog = {"1483896156": entry}
    later = now + timedelta(hours=48)
    assert "::warning::" in maintenance.catalog_status(latest, catalog, later)
    entry["last_version"] = "2.1.0"
    assert "lists UDOT Utah v2.1.0" in maintenance.catalog_status(latest, catalog, later)


def test_osv_pagination(monkeypatch, capsys):
    """A partial result must not hide advisories on the next response page."""
    replies = iter(
        [
            [{"next_page_token": "next"}, {}],
            [{"vulns": [{"id": "TEST-001"}]}],
        ]
    )

    def fake_fetch(url, payload):
        assert url == maintenance.OSV
        if len(payload["queries"]) == 1:
            assert payload["queries"][0]["page_token"] == "next"
        return {"results": next(replies)}

    monkeypatch.setattr(maintenance, "fetch", fake_fetch)
    maintenance.audit([("PyPI", "test", "1.0"), ("npm", "example", "2.0")])
    assert "::warning::Review dependency advisory: PyPI test 1.0 TEST-001" in capsys.readouterr().out


def test_performance_budgets(capsys):
    """Enforce cached response times independently of unrelated runner scheduling noise."""
    from tools import benchmark

    result = {"size": 50, "trip": {"p95": 1}, "preview": {"p95": 2}, "lag_5": {"p95": 21, "p100": 30}}
    benchmark.enforce([result])
    assert "::warning::" in capsys.readouterr().out
    for key, limit in (("trip", 250), ("preview", 500)):
        with pytest.raises(SystemExit, match=key):
            benchmark.enforce([{**result, key: {"p95": limit}}])


@pytest.mark.skipif(shutil.which("sh") is None, reason="Requires a POSIX shell")
def test_precommit_uses_staged_content_only(tmp_path):
    """Only the path of the synthetic credential may appear in a failing log."""
    hook = check.ROOT / ".github/hooks/pre-commit"
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    key = "a1" * 16
    path = tmp_path / "settings.txt"
    path.write_text(key, encoding="utf-8")
    subprocess.run(["git", "add", "settings.txt"], cwd=tmp_path, check=True)
    path.write_text("placeholder", encoding="utf-8")
    result = subprocess.run(["sh", hook], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert result.returncode == 1 and path.name in result.stdout
    assert key not in result.stdout + result.stderr
    subprocess.run(["git", "add", "settings.txt"], cwd=tmp_path, check=True)
    subprocess.run(["sh", hook], cwd=tmp_path, check=True)


def test_publication_stages(capsys, monkeypatch):
    """Distinguish successful, delayed, partially indexed and unverifiable releases."""
    now = datetime(2026, 12, 25, tzinfo=UTC)
    latest = {"tag_name": "v2.2.0", "published_at": now.isoformat()}
    row = {"domain": "udot_utah", "full_name": maintenance.REPOSITORY, "last_version": "v2.1.0"}
    catalog = {"1483896156": row}
    maintenance.publication(latest, catalog, now - timedelta(hours=1), {"status": "in_progress"})
    assert "upstream generation" in capsys.readouterr().out
    row["last_fetched"] = now.timestamp() + 30
    maintenance.publication(latest, catalog, now, {"conclusion": "success"})
    assert "after release" in capsys.readouterr().out
    row["last_version"] = "v2.2.0"
    maintenance.publication(latest, catalog, now, {})
    assert "target device" in capsys.readouterr().out

    def missing(url, *, headers=None):
        if headers is None:
            raise OSError()
        return {}

    monkeypatch.setattr(maintenance, "fetch", missing)
    maintenance.report_catalog(latest)
    assert "No confirmed" in capsys.readouterr().out


def test_group_advisory_aliases(monkeypatch):
    """Keep unrelated packages separate even if their advisory names overlap."""
    monkeypatch.setattr(maintenance, "fetch", lambda url: {"aliases": ["CVE-001"]})
    packages = [
        ("PyPI", "sample", "1.0", "PYSEC-001"),
        ("PyPI", "sample", "1.0", "GHSA-one"),
        ("npm", "other", "1.0", "CVE-001"),
    ]
    assert len(maintenance.grouped_advisories(packages)) == 2
