"""Night 3 (DO4): the operations kit in deploy/ — monitoring config, alerts, dashboard, upgrade and backup scripts.

No Docker daemon is needed: deploy/upgrade.sh runs against a FAKE `docker` (a small state machine in this file) so
the health-gated rolling upgrade is exercised for real — success, a release that never gets healthy, and the
refusal to scale without Redis. The monitoring files are checked against what app/metrics.py actually exports, so
an alert can't quietly watch a metric that doesn't exist.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DEPLOY = REPO / "deploy"
MON = DEPLOY / "monitoring"
RUNBOOK = REPO / "docs" / "RUNBOOK.md"

pytestmark = pytest.mark.skipif(not (MON / "alerts.yml").is_file(), reason="deploy/ is not next to server/")
yaml = pytest.importorskip("yaml")
BASH = shutil.which("bash")
posix_only = pytest.mark.skipif(os.name == "nt" or not BASH, reason="needs bash")


# ---- monitoring files vs. what the server exports ---------------------------------------------------------------

def _exported_names() -> set[str]:
    """Every metric family name app/metrics.py can emit, plus backup.sh's textfile metrics."""
    from app import metrics

    src = Path(metrics.__file__).read_text(encoding="utf-8")
    names = set(re.findall(r'"(hey_[a-z0-9_]+)"', src))
    for m in metrics._REGISTRY:  # noqa: SLF001
        names.add(m.name)
        if m.kind == "histogram":
            names |= {m.name + s for s in ("_bucket", "_sum", "_count")}
    names |= set(re.findall(r"(hey_backup_[a-z_]+)", (DEPLOY / "backup.sh").read_text(encoding="utf-8")))
    return names


def _hey_names_in(text: str) -> set[str]:
    return set(re.findall(r"\b(hey_[a-z0-9_]+)\b", text)) - {"hey_https", "hey_backup", "hey_ready"}


def _rules() -> list[dict]:
    doc = yaml.safe_load((MON / "alerts.yml").read_text(encoding="utf-8"))
    return [r for g in doc["groups"] for r in g["rules"]]


def test_every_alert_watches_a_metric_that_exists():
    exported = _exported_names()
    for rule in _rules():
        missing = _hey_names_in(rule["expr"]) - exported
        assert not missing, f"{rule['alert']} uses {missing}, which nothing exports"


def test_every_dashboard_panel_uses_metrics_that_exist():
    dash = json.loads((MON / "grafana" / "dashboards" / "hey.json").read_text(encoding="utf-8"))
    exported = _exported_names()
    exprs = [t["expr"] for p in dash["panels"] for t in p.get("targets", [])]
    assert len(exprs) >= 15
    for e in exprs:
        assert not (_hey_names_in(e) - exported), e
    assert dash["uid"] == "hey-production"


def test_every_alert_has_a_severity_and_a_runbook_section_that_exists():
    anchors = set()
    for line in RUNBOOK.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            title = line.lstrip("#").strip().lower()
            anchors.add(re.sub(r"[^a-z0-9 -]", "", title).replace(" ", "-"))
    wanted = {"HeyDown", "HeyHigh5xxRate", "HeyHighLatency", "HeyDiskAlmostFull", "HeyBackupTooOld",
              "HeyCertificateExpiresSoon", "HeyDatabaseDown", "HeySmsFailing", "HeySignInSurge"}
    names = {r["alert"] for r in _rules()}
    assert wanted <= names, wanted - names
    for rule in _rules():
        assert rule["labels"]["severity"] in ("critical", "warning"), rule["alert"]
        anchor = rule["annotations"]["runbook"].split("#", 1)[1]
        assert anchor in anchors, f"{rule['alert']}: docs/RUNBOOK.md has no section #{anchor}"


def test_alert_text_carries_no_label_that_could_name_a_person():
    for rule in _rules():
        text = json.dumps(rule["annotations"])
        for label in re.findall(r"\$labels\.(\w+)", text):
            assert label in ("instance", "job"), f"{rule['alert']} prints label {label}"


def test_prometheus_scrapes_every_replica_with_the_token_file():
    prom = yaml.safe_load((MON / "prometheus.yml").read_text(encoding="utf-8"))
    hey = next(j for j in prom["scrape_configs"] if j["job_name"] == "hey")
    assert hey["authorization"]["credentials_file"] == "/etc/prometheus/metrics-token"
    assert hey["dns_sd_configs"][0]["names"] == ["hey"]
    assert "credentials:" not in (MON / "prometheus.yml").read_text(encoding="utf-8").replace("credentials_file", "")


# ---- compose and Caddy --------------------------------------------------------------------------------------------

def _compose() -> dict:
    return yaml.safe_load((DEPLOY / "docker-compose.yml").read_text(encoding="utf-8"))


def _seconds(v: str) -> int:
    return int(re.fullmatch(r"(\d+)s", str(v)).group(1))


def test_without_a_profile_only_the_three_core_services_run():
    services = _compose()["services"]
    assert {n for n, s in services.items() if not s.get("profiles")} == {"db", "hey", "caddy"}
    assert services["redis"]["profiles"] == ["scale"]
    assert services["prometheus"]["profiles"] == ["monitoring"]


def test_graceful_shutdown_fits_inside_dockers_stop_timeout():
    """uvicorn finishes in-flight work for --timeout-graceful-shutdown seconds; Docker must not SIGKILL it sooner."""
    cmd = (REPO / "server" / "Dockerfile").read_text(encoding="utf-8")
    graceful = int(re.search(r'"--timeout-graceful-shutdown", "(\d+)"', cmd).group(1))
    keepalive = int(re.search(r'"--timeout-keep-alive", "(\d+)"', cmd).group(1))
    assert _seconds(_compose()["services"]["hey"]["stop_grace_period"]) >= graceful + 5
    caddy_keepalive = int(re.search(r"keepalive\s+(\d+)s", (DEPLOY / "Caddyfile").read_text(encoding="utf-8")).group(1))
    assert caddy_keepalive < keepalive, "Caddy must give up an idle upstream connection before the server closes it"


def test_redis_never_runs_open_or_as_root():
    redis = _compose()["services"]["redis"]
    cmd = " ".join(redis["command"])
    assert "--requirepass" in cmd and 'exit 1' in cmd and '--save ""' in cmd
    assert redis["user"] != "0" and not str(redis["user"]).startswith("0:")
    assert redis["networks"] == ["backend"] and not redis.get("ports")


def test_caddy_body_limits_cover_what_the_server_accepts():
    """Each Caddy limit must be at least the server's own, or a legitimate upload gets a bare 413 from Caddy."""
    caddy = (DEPLOY / "Caddyfile").read_text(encoding="utf-8")
    matchers = dict(re.findall(r"^\s*@(body_\w+) (?:not )?path ([^\n]+)$", caddy, re.M))
    sizes = dict(re.findall(r"request_body @(body_\w+) \{\s*max_size (\S+)", caddy))
    mib = {k: int(v[:-3]) for k, v in sizes.items() if v.endswith("MiB")}
    assert mib["body_photos"] * 2**20 > 10 * 1024 * 1024          # auth.py / groups.py: 10 MB photos
    from app.routers import verify
    assert mib["body_verify"] * 2**20 > verify.MAX_FRAMES * verify.MAX_FRAME_BYTES
    assert mib["body_verify"] * 2**20 > 2 * verify.MAX_ID_BYTES
    # the default matcher is exactly "everything the others don't match"
    others = set()
    for k in ("body_files", "body_photos", "body_verify", "body_messages"):
        others |= set(matchers[k].split())
    assert set(matchers["body_other"].split()) == others


# ---- upgrade.sh against a fake docker -------------------------------------------------------------------------------

FAKE_DOCKER = r'''
import json, os, sys
state_path = os.environ["FAKE_STATE"]
st = json.load(open(state_path))
args = sys.argv[1:]
log = open(os.environ["FAKE_LOG"], "a"); log.write(" ".join(args) + "\n")
def save(): json.dump(st, open(state_path, "w"))
def find(cid): return next((c for c in st["containers"] if c["id"] == cid), None)
if args[:2] == ["network", "inspect"]:
    print("true"); sys.exit(0)
if args[:2] == ["image", "inspect"]:
    sys.exit(0 if args[2].split(":", 1)[1] in st["images"] else 1)
if args[0] == "compose":
    sub = args[1]
    if sub == "ps":
        svc = args[-1]
        for c in st["containers"]:
            if c["svc"] == svc: print(c["id"])
        sys.exit(0)
    if sub == "build":
        st["images"].append(os.environ["HEY_VERSION"]); save(); sys.exit(0)
    if sub == "up":
        n = int(next(a for a in args if a.startswith("hey=")).split("=")[1])
        tag = os.environ.get("HEY_VERSION", "local")
        hey = [c for c in st["containers"] if c["svc"] == "hey"]
        if "--force-recreate" in args:
            st["containers"] = [c for c in st["containers"] if c["svc"] != "hey"]; hey = []
        while len(hey) < n:
            st["seq"] += 1
            c = {"id": f"c{st['seq']}", "svc": "hey", "image": f"hey-server:{tag}", "polls": 0}
            st["containers"].append(c); hey.append(c)
        if len(hey) > n and "--no-recreate" in args:
            pass  # compose would scale down here; upgrade.sh never relies on it
        save(); sys.exit(0)
    if sub == "exec":
        sys.exit(0)
if args[0] == "inspect":
    fmt, cid = args[2], args[3]
    c = find(cid)
    if c is None: sys.exit(1)
    bad = c["image"].split(":", 1)[1] in st["bad"]
    if "Health" in fmt:
        c["polls"] += 1; save()
        print("unhealthy" if bad else ("starting" if c["polls"] < 2 and c["image"] != st["first_image"] else "healthy"))
    elif "State.Status" in fmt:
        print("exited" if bad and c["polls"] >= 1 else "running")
    elif "Config.Image" in fmt:
        print(c["image"])
    sys.exit(0)
if args[0] in ("stop", "rm"):
    ids = [a for a in args[1:] if a.startswith("c")]
    if args[0] == "stop":
        st["stopped"] += ids
    else:
        st["containers"] = [c for c in st["containers"] if c["id"] not in ids]
    save(); sys.exit(0)
if args[0] == "logs":
    print("fake log line"); sys.exit(0)
sys.exit(0)
'''


@pytest.fixture
def kit(tmp_path):
    """A copy of deploy/ with a fake `docker` and `git` on PATH and one healthy replica of `old1` running."""
    d = tmp_path / "deploy"
    d.mkdir()
    for name in ("upgrade.sh", "backup.sh", "Caddyfile", "verify-release.sh"):  # night 5: upgrade.sh calls the verifier
        shutil.copy2(DEPLOY / name, d / name)
    (d / ".env").write_text("HEY_DOMAIN=hey.example.com\nHEY_VERSION=old1\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "fake_docker.py").write_text(FAKE_DOCKER)
    (bin_ / "docker").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{bin_ / "fake_docker.py"}" "$@"\n')
    (bin_ / "git").write_text("#!/bin/sh\necho new1\n")
    for f in ("docker", "git"):
        (bin_ / f).chmod(0o755)
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"containers": [{"id": "c1", "svc": "hey", "image": "hey-server:old1", "polls": 0}],
                                 "images": ["old1"], "bad": [], "stopped": [], "seq": 1,
                                 "first_image": "hey-server:old1"}))
    env = {**os.environ, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(state),
           "FAKE_LOG": str(tmp_path / "docker.log")}

    def run(*args, bad=()):
        s = json.loads(state.read_text())
        s["bad"] = list(bad)
        state.write_text(json.dumps(s))
        p = subprocess.run([BASH, str(d / "upgrade.sh"), *args], env=env, capture_output=True, text=True, timeout=120)
        return p, json.loads(state.read_text()), (d / ".env").read_text()

    run.dir = d
    return run


@posix_only
def test_rolling_upgrade_starts_the_new_one_before_it_stops_the_old_one(kit):
    p, st, env = kit("--skip-backup")
    assert p.returncode == 0, p.stdout + p.stderr
    images = [c["image"] for c in st["containers"] if c["svc"] == "hey"]
    assert images == ["hey-server:new1"], images
    assert st["stopped"] == ["c1"], "the old replica must be stopped (gracefully) only after the new one is healthy"
    assert "HEY_VERSION=new1" in env
    assert "--rollback old1" in p.stdout


@posix_only
def test_a_release_that_never_gets_healthy_is_removed_and_the_old_one_keeps_serving(kit):
    p, st, env = kit("--skip-backup", bad=["new1"])
    assert p.returncode == 1
    assert [c["image"] for c in st["containers"]] == ["hey-server:old1"]
    assert st["stopped"] == [], "the old replica was never stopped"
    assert "HEY_VERSION=old1" in env and "new1" not in env
    assert "still the one serving" in p.stderr


@posix_only
def test_rollback_is_rolling_too(kit):
    assert kit("--skip-backup")[0].returncode == 0
    p, st, env = kit("--rollback", "old1")
    assert p.returncode == 0, p.stderr
    assert [c["image"] for c in st["containers"]] == ["hey-server:old1"]
    assert "HEY_VERSION=old1" in env


@posix_only
def test_more_than_one_replica_without_redis_is_refused(kit):
    env_file = kit.dir / ".env"
    env_file.write_text(env_file.read_text() + "HEY_REPLICAS=3\n")
    p, st, _ = kit("--skip-backup")
    assert p.returncode == 2 and "REDIS_URL" in p.stderr
    assert [c["id"] for c in st["containers"]] == ["c1"], "nothing may change"


@posix_only
def test_backup_metrics_survive_a_failed_run(tmp_path):
    body = (DEPLOY / "backup.sh").read_text(encoding="utf-8")
    fn = re.search(r"^write_metrics\(\) \{.*?^\}", body, re.S | re.M).group(0)
    (tmp_path / "f.sh").write_text(fn)
    script = textwrap.dedent(f"""
        set -euo pipefail
        TEXTFILE_DIR="{tmp_path}/tf"
        . "{tmp_path}/f.sh"
        write_metrics 0 0
        write_metrics 1 4242
        write_metrics 0 0
    """)
    subprocess.run([BASH, "-c", script], check=True)
    prom = (tmp_path / "tf" / "hey_backup.prom").read_text()
    assert "hey_backup_last_run_failed 1" in prom
    assert re.search(r"^hey_backup_last_success_timestamp_seconds \d+$", prom, re.M), "success time was forgotten"
    assert oct((tmp_path / "tf" / "hey_backup.prom").stat().st_mode & 0o777) == "0o644"


@posix_only
@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck not installed")
def test_every_deploy_script_passes_shellcheck():
    scripts = [*DEPLOY.glob("*.sh"), *MON.glob("*.sh")]
    p = subprocess.run(["shellcheck", *map(str, scripts)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout


def test_make_env_generates_the_operations_secrets(tmp_path):
    out = tmp_path / ".env"
    p = subprocess.run([sys.executable, str(DEPLOY / "make_env.py"), "--domain", "hey.example.com",
                        "--email", "ops@example.com", "--out", str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    for key in ("GRAFANA_ADMIN_PASSWORD", "REDIS_PASSWORD"):
        value = re.search(rf"^{key}=(.*)$", text, re.M).group(1)
        assert len(value) >= 20, key
        assert value not in p.stdout, f"{key} was printed"
    assert re.search(r"^METRICS_TOKEN_FILE=/run/hey-secrets/metrics-token$", text, re.M)
    assert "LOG_FORMAT" not in p.stdout and "COMPOSE_PROFILES" not in p.stdout, "optional settings listed as blanks"


def test_the_hash_lock_matches_the_requirements_it_was_made_from():
    """server/requirements.lock is what the image installs (--require-hashes). A version bumped in requirements.txt or
    requirements-scale.txt without regenerating the lock would silently not ship; this catches the drift."""
    server = REPO / "server"
    lock = server / "requirements.lock"
    if not lock.is_file():
        pytest.skip("no lock")
    locked: dict[str, set[str]] = {}
    for name, version in re.findall(r"^([A-Za-z0-9_.\-]+)==([\w.]+)", lock.read_text(encoding="utf-8"), re.M):
        locked.setdefault(name.lower().replace("_", "-"), set()).add(version)
    for req_file in ("requirements.txt", "requirements-scale.txt"):
        for line in (server / req_file).read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            m = re.match(r"^([A-Za-z0-9_.\-]+)(\[[^\]]*\])?==([\w.]+)", line)
            assert m, f"{req_file}: {line} is not pinned exactly"
            name = m.group(1).lower().replace("_", "-")
            assert m.group(3) in locked.get(name, set()), f"{req_file} pins {name}=={m.group(3)}; the lock has {locked.get(name)}: regenerate it"


def test_websocket_compression_is_off_everywhere_the_server_is_started():
    """DO5: per-message-deflate keeps ~180 KB of zlib state per open socket and compresses nothing (ciphertext)."""
    cmd = re.search(r'^CMD\s+(\[.*\])\s*$', (REPO / "server" / "Dockerfile").read_text(encoding="utf-8"), re.M).group(1)
    assert '"--ws-per-message-deflate", "false"' in cmd
    bat = (REPO / "server" / "START-SERVER.bat").read_text(encoding="utf-8")
    assert "--ws-per-message-deflate false" in bat and "--host 127.0.0.1" in bat
    for line in (REPO / "docs" / "DEPLOY.md").read_text(encoding="utf-8").splitlines():
        if re.search(r"uvicorn app\.main:app .*--port", line):
            assert "--ws-per-message-deflate false" in line, line


def test_postgres_takes_every_pool_twice_over_by_default():
    """DB_POOL_SIZE + DB_MAX_OVERFLOW per replica, doubled for the rolling-upgrade overlap, plus room for psql/backups."""
    c = _compose()["services"]
    env = c["hey"]["environment"]

    def default(v):
        return int(re.fullmatch(r"\$\{\w+:-(\d+)\}", str(v)).group(1))

    pool, overflow = default(env["DB_POOL_SIZE"]), default(env["DB_MAX_OVERFLOW"])
    assert (pool, overflow) == (30, 10)
    maxconn = int(re.search(r"max_connections=\$\{PG_MAX_CONNECTIONS:-(\d+)\}", " ".join(c["db"]["command"])).group(1))
    assert maxconn >= 2 * 1 * (pool + overflow) + 10


@posix_only
def test_upgrade_warns_when_postgres_has_too_few_connections(kit):
    env_file = kit.dir / ".env"
    env_file.write_text(env_file.read_text() + "PG_MAX_CONNECTIONS=50\n")
    p, _, _ = kit("--skip-backup")
    assert p.returncode == 0 and "PG_MAX_CONNECTIONS=50 is below 90" in p.stderr
