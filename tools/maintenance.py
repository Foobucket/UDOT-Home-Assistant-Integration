# Copyright 2026 - Foobucket
"""Read public catalog metadata or check the release test environment against OSV."""

import argparse
import json
import re
import sys
import sysconfig
import time
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from importlib.metadata import distributions
from pathlib import Path
from urllib.request import Request, urlopen

REPOSITORY = "Foobucket/UDOT-Home-Assistant-Integration"
CATALOG = "https://data-v2.hacs.xyz/integration/data.json"
OSV = "https://api.osv.dev/v1/querybatch"
LIMIT = 32 * 1024**2


GENERATOR = (
    "https://api.github.com/repos/hacs/integration/actions/workflows/generate-hacs-data.yml/runs?per_page=1"
)


def fetch(url, payload=None, *, headers=None):
    """Bound third-party responses, tolerate brief outages and never send a GitHub token."""
    request = Request(
        url,
        data=json.dumps(payload).encode() if payload else None,
        headers={
            "User-Agent": f"UDOT-Utah-release-check/1.0 (+https://github.com/{REPOSITORY})",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    for delay in (0, 3, 10):
        time.sleep(delay)
        try:
            with urlopen(request, timeout=25) as response:
                data = response.read(LIMIT + 1)
                if headers is not None:
                    headers.update(response.headers.items())
            if len(data) > LIMIT:
                raise ValueError("Maintenance response exceeds the size limit.")
            return json.loads(data)
        except OSError:
            if delay == 10:
                raise


def catalog_status(latest, catalog, now):
    """Compare the latest stable release to the default shared Marketplace and HACS feed."""
    tag = latest["tag_name"]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("Expected the latest stable version tag.")
    entry = catalog.get("1483896156", {})
    seen = entry.get("last_version", "")
    if entry.get("full_name") != REPOSITORY or entry.get("domain") != "udot_utah":
        seen = "missing"
    elif not re.fullmatch(r"v?\d+\.\d+\.\d+", seen or ""):
        seen = "unknown"
    if seen.removeprefix("v") == tag[1:]:
        return f"Marketplace and HACS catalog lists UDOT Utah {tag}."
    age = now - datetime.fromisoformat(latest["published_at"])
    if age < timedelta(hours=48):
        return f"::notice::UDOT Utah {tag} is awaiting catalog refresh. Current listing: {seen}."
    return f"::warning::UDOT Utah {tag} is overdue in the catalog. Listing: {seen}. Check hacs/default."


def publication(latest, catalog, modified, run):
    """Explain which part of discovery has evidence. A feed check cannot see a user's device."""
    published = datetime.fromisoformat(latest["published_at"])
    result = catalog_status(latest, catalog, datetime.now(UTC))
    last = catalog.get("1483896156", {}).get("last_fetched")
    label = "unknown"
    if isinstance(last, (int, float)) and 0 < last < 10**10:
        label = datetime.fromtimestamp(last, UTC).isoformat()
    state = run.get("conclusion") or run.get("status", "unknown")
    if state not in {"success", "failure", "cancelled", "in_progress", "queued", "timed_out"}:
        state = "unknown"
    print(
        f"GitHub published {published.isoformat()}. Catalog file {modified or 'unknown'}. Repository checked {label}. Latest generator {state}."
    )
    if "lists UDOT" in result:
        print(result + " Check Settings > Updates on the target device after its next refresh.")
    elif (modified and modified < published) or state in {"failure", "cancelled", "timed_out"}:
        print(
            result.split(" Check hacs/default.")[0]
            + " Check upstream generation before changing this repository."
        )
    elif isinstance(last, (int, float)) and last >= published.timestamp():
        print(result + " The entry was checked after release. Verify the manifest, tag and catalog record.")
    else:
        print(result + " No confirmed post-release scan of this entry yet.")


def report_catalog(latest):
    """Read the public generator independently so its API quota cannot mask a catalog result."""
    headers = {}
    data = fetch(f"{CATALOG}?check={int(time.time())}", headers=headers)
    modified = None
    try:
        modified = parsedate_to_datetime(next(v for k, v in headers.items() if k.lower() == "last-modified"))
    except (StopIteration, ValueError, TypeError, OverflowError):
        pass
    try:
        run = fetch(GENERATOR)["workflow_runs"][0]
    except (OSError, IndexError, KeyError, TypeError, ValueError):
        run = {}
    publication(latest, data, modified, run)


def dependencies():
    """Read versions in the disposable test environment and exact frontend lockfile."""
    import yaml

    # Include transitive dependencies. Only inspect the current test environment.
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Run python tools/check.py maintenance in a checkout instead.")
    paths = {sysconfig.get_path(key) for key in ("purelib", "platlib")}
    for package in distributions(path=sorted(paths)):
        yield "PyPI", package.name, package.version
    lock = Path(__file__).resolve().parents[1] / "frontend/pnpm-lock.yaml"
    for key in yaml.safe_load(lock.read_text(encoding="utf-8"))["packages"]:
        name, version = key.rsplit("@", 1)
        yield "npm", name, version


def grouped_advisories(findings):
    """Join advisory aliases for the same installed package without hiding unresolved IDs."""
    groups = {}
    for index, (ecosystem, name, version, identifier) in enumerate(sorted(findings)):
        aliases = {identifier}
        if index < 20 and re.fullmatch(r"(?:GHSA|PYSEC|CVE)-[a-zA-Z0-9-]+", identifier):
            try:
                detail = fetch("https://api.osv.dev/v1/vulns/" + identifier)
                aliases.update(
                    value
                    for value in detail.get("aliases", [])
                    if isinstance(value, str) and re.fullmatch(r"(?:CVE|GHSA|PYSEC)-[a-zA-Z0-9-]+", value)
                )
            except (OSError, TypeError, ValueError):
                pass  # Report the original identifier even during an advisory detail outage.
        bucket = groups.setdefault((ecosystem, name, version), [])
        for previous in list(bucket):
            if aliases & previous:
                aliases.update(previous)
                bucket.remove(previous)
        bucket.append(aliases)
    return [
        (eco, name, version, " ".join(sorted(ids)))
        for (eco, name, version), bucket in groups.items()
        for ids in bucket
    ]


def audit(packages):
    """Query package names and versions only. Keep Core pins intact, including reported risks."""
    pending = [
        {"package": {"ecosystem": ecosystem, "name": name}, "version": version}
        for ecosystem, name, version in packages
    ]
    total = len(pending)
    findings = set()
    pages = 0
    while pending:
        pages += 1
        if pages > 32:
            raise ValueError("OSV pagination limit reached before all packages could be checked.")
        batch, pending = pending[:100], pending[100:]
        results = fetch(OSV, {"queries": batch})["results"]
        for query, result in zip(batch, results, strict=True):
            if token := result.get("next_page_token"):
                pending.append({**query, "page_token": token})
            for issue in result.get("vulns", []):
                package = query["package"]
                findings.add((package["ecosystem"], package["name"], query["version"], issue["id"]))
    groups = grouped_advisories(findings)
    for ecosystem, name, version, identifier in groups:
        # Restrict third-party identifiers to plain text in workflow annotations.
        item = re.sub(r"[^a-zA-Z0-9./@_+ -]", "", f"{ecosystem} {name} {version} {identifier}")
        print(f"::warning::Review dependency advisory: {item}")
    print(
        f"OSV checked {total} test and build packages. Advisory records: {len(findings)}. Distinct groups: {len(groups)}."
    )
    if findings:
        print("Check affected usage and upstream fixes. Keep versions required by Home Assistant together.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("catalog", "audit"))
    if parser.parse_args().mode == "audit":
        audit(dependencies())
    else:
        release = json.load(sys.stdin)
        report_catalog(release)
