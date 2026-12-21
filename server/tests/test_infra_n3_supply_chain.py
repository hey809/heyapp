"""Night 3 (SEC5): supply chain — what CI runs, what it can reach, and what a build downloads.

The repository is PUBLIC, so anyone can open a pull request. These tests pin the properties that keep a fork's pull
request from reaching a secret or a release, and mark the dependency-pinning gaps that are still open
(docs/SECURITY-AUDIT.md "Night 3", N3-I8, N3-I14, N3-I15, N3-I21). Same xfail(strict) convention as
test_infra_n3_deploy.py: an open finding is an xfail that turns red once fixed, so its marker gets removed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"

pytestmark = pytest.mark.skipif(not WORKFLOWS.is_dir(), reason=".github/ is not next to server/")

yaml = pytest.importorskip("yaml")


def _workflows() -> dict[str, dict]:
    out = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        doc["on"] = doc.pop(True, doc.get("on"))  # YAML 1.1 reads the key `on` as True
        out[path.name] = doc
    return out


def _steps(job: dict) -> list[dict]:
    return job.get("steps") or []


# ---- GitHub Actions ------------------------------------------------------------------------------------------------

def test_every_action_is_pinned_to_a_full_commit():
    """A tag (@v4) can be moved by whoever controls the action's repository; a 40-hex commit cannot (N2-L7)."""
    bad = []
    for name, wf in _workflows().items():
        for job_id, job in wf["jobs"].items():
            uses = [job["uses"]] if "uses" in job else []
            uses += [s["uses"] for s in _steps(job) if "uses" in s]
            for u in uses:
                if u.startswith("./"):
                    continue
                if not re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", u):
                    bad.append(f"{name}:{job_id}: {u}")
    assert not bad, bad


def test_no_trigger_runs_fork_code_with_repository_privileges():
    """pull_request_target and workflow_run run with the base repository's secrets and a writable token; combined with
    a checkout of the fork's code (or an artifact it uploaded) that is the classic public-repo takeover."""
    for name, wf in _workflows().items():
        triggers = wf["on"] if isinstance(wf["on"], dict) else {t: None for t in ([wf["on"]] if isinstance(wf["on"], str) else wf["on"])}
        assert "pull_request_target" not in triggers, name
        assert "workflow_run" not in triggers, name
        assert "issue_comment" not in triggers, name


def test_workflow_tokens_are_read_only():
    for name, wf in _workflows().items():
        assert wf.get("permissions") == {"contents": "read"}, name
        for job_id, job in wf["jobs"].items():
            perms = job.get("permissions")
            if perms is None:
                continue
            assert perms == "read-all" or all(v in ("read", "none") for v in perms.values()), f"{name}:{job_id} {perms}"


def test_secrets_are_only_used_by_jobs_that_run_on_a_manual_dispatch():
    """GitHub gives a fork's pull_request no secrets, but a same-repo branch PR does get them. Every job that reads a
    secret must be one that only a person with write access can start (workflow_dispatch), never one a PR runs."""
    for name, wf in _workflows().items():
        for job_id, job in wf["jobs"].items():
            text = yaml.safe_dump(job)
            if "secrets." not in text:
                continue
            assert "github.event_name == 'workflow_dispatch'" in str(job.get("if", "")), \
                f"{name}:{job_id} reads secrets but can run on push/pull_request"


def test_no_workflow_downloads_artifacts_from_another_run():
    """Artifact poisoning: a job that downloads an artifact some other (possibly fork-triggered) run uploaded, then
    executes or ships it. Today nothing downloads artifacts at all."""
    for name, wf in _workflows().items():
        for job_id, job in wf["jobs"].items():
            for s in _steps(job):
                assert "download-artifact" not in s.get("uses", ""), f"{name}:{job_id}"
                assert "gh run download" not in s.get("run", ""), f"{name}:{job_id}"


def test_untrusted_event_text_is_never_pasted_into_a_script():
    """`${{ github.event.pull_request.title }}` (or head_ref, a commit message…) inside `run:` is shell injection by
    anyone who can name a branch. Such values may reach a script only through `env:`."""
    risky = re.compile(r"\$\{\{\s*(github\.event\.(pull_request|issue|comment|head_commit|commits|review)|github\.head_ref)")
    for name, wf in _workflows().items():
        for job_id, job in wf["jobs"].items():
            for s in _steps(job):
                assert not risky.search(s.get("run", "")), f"{name}:{job_id}: {s.get('name')}"


@pytest.mark.xfail(strict=True, reason="N3-I21 open: server.yml does not run on a deploy/-only change, so the tests that "
                                        "pin deploy/ do not run when deploy/ is edited (request to DO3)")
def test_server_suite_runs_when_deploy_changes():
    on = _workflows()["server.yml"]["on"]
    assert "deploy/**" in on["push"]["paths"] and "deploy/**" in on["pull_request"]["paths"]


# ---- Python (server) -----------------------------------------------------------------------------------------------

def _requirements() -> list[str]:
    lines = (REPO / "server" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return [line.split("#", 1)[0].strip() for line in lines if line.split("#", 1)[0].strip()]


def test_every_direct_server_dependency_is_pinned_exactly():
    for req in _requirements():
        assert re.match(r"^[A-Za-z0-9_.\-\[\]]+==[\w.]+(\s*;.*)?$", req), req


@pytest.mark.xfail(strict=True, reason="N3-I8 open: 33 of the image's 58 packages are transitive and unpinned, and no "
                                        "package is checked against a hash (request to DO3 + server owner)")
def test_the_image_installs_a_hash_locked_set():
    """`pip install -r requirements.txt` resolves aiohttp, urllib3, protobuf, PyYAML, cffi… to whatever PyPI has on
    the day upgrade.sh runs (as root, on the production host). The image must install a lock that pins every package
    of the closure with its sha256, and pip must enforce it."""
    lock = REPO / "server" / "requirements.lock"
    assert lock.is_file()
    text = lock.read_text(encoding="utf-8")
    pins = re.findall(r"^([A-Za-z0-9_.\-]+)==", text, re.M)
    assert len(pins) >= 50
    blocks = re.split(r"\n(?=[A-Za-z0-9])", text)
    assert all("--hash=sha256:" in b for b in blocks if re.match(r"[A-Za-z0-9_.\-]+==", b))
    docker = (REPO / "server" / "Dockerfile").read_text(encoding="utf-8")
    assert "--require-hashes" in docker and "requirements.lock" in docker


# ---- Android / iOS -------------------------------------------------------------------------------------------------

@pytest.mark.xfail(strict=True, reason="N3-I14 open: the Gradle wrapper does not check the distribution's checksum, and "
                                        "there is no gradle/verification-metadata.xml (request to DO3 / Android owner)")
def test_gradle_downloads_are_checked():
    props = (REPO / "android" / "gradle" / "wrapper" / "gradle-wrapper.properties").read_text(encoding="utf-8")
    assert re.search(r"^distributionSha256Sum=[0-9a-f]{64}$", props, re.M)
    meta = REPO / "android" / "gradle" / "verification-metadata.xml"
    assert meta.is_file() and "<verify-checksums>true</verify-checksums>" in meta.read_text(encoding="utf-8")


def test_gradle_resolves_only_from_the_two_official_repositories():
    """A third repository (jitpack, a personal Maven) would let its owner serve any artifact name first."""
    settings = (REPO / "android" / "settings.gradle.kts").read_text(encoding="utf-8")
    assert "FAIL_ON_PROJECT_REPOS" in settings
    repos = set(re.findall(r"\b(google|mavenCentral|gradlePluginPortal|maven|jcenter|mavenLocal)\s*\(", settings))
    assert repos <= {"google", "mavenCentral", "gradlePluginPortal"}, repos


@pytest.mark.xfail(strict=True, reason="N3-I15 open: Swift packages are pinned to tags, which the package owner can move "
                                        "(request to the iOS owner)")
def test_swift_packages_are_pinned_to_commits():
    """XcodeGen's `revision:` pins a commit. swift-sodium 0.11.0 is cfd195c76882aa9b997560ca7cb95d72fbf5db00 and
    stasel/WebRTC 157.0.0 is c6cde72c7638acf8dc2b070aaecca054e9e20720 (git ls-remote, 22 Dec 2026)."""
    project = yaml.safe_load((REPO / "ios" / "project.yml").read_text(encoding="utf-8"))
    for name, pkg in project["packages"].items():
        assert re.fullmatch(r"[0-9a-f]{40}", str(pkg.get("revision", ""))), name
