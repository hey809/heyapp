"""Night 3 (SEC5): the deployment kit in deploy/ and docs/DEPLOY.md, read as an attacker would.

Static checks only: no Docker daemon, no Caddy binary, nothing is started. Each finding in docs/SECURITY-AUDIT.md
"Night 3" that concerns deploy/ has a test here named after it (N3-I…).

  - A plain test pins something that is right today, so a later edit cannot quietly undo it.
  - `xfail(strict=True)` marks a finding that is still OPEN. The test states what the fixed kit must look like; when
    the fix lands the test passes, strict xfail turns that into a failure, and whoever landed the fix deletes the
    marker. That is deliberate: the suite then pins the fix instead of forgetting it.

The server is sometimes run from a copy of server/ alone (docs/DEPLOY.md, Windows). Then deploy/ is not there and
these tests skip.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DEPLOY = REPO / "deploy"
DOCS = REPO / "docs"

pytestmark = pytest.mark.skipif(not (DEPLOY / "docker-compose.yml").is_file(), reason="deploy/ is not next to server/")

yaml = pytest.importorskip("yaml")


def _compose() -> dict:
    return yaml.safe_load((DEPLOY / "docker-compose.yml").read_text(encoding="utf-8"))


def _caddyfile() -> str:
    """The Caddyfile without comments (a directive mentioned in a comment is not a directive)."""
    text = (DEPLOY / "Caddyfile").read_text(encoding="utf-8")
    return "\n".join(line.split("#", 1)[0] if not line.lstrip().startswith("#") else "" for line in text.splitlines())


def _script(name: str) -> str:
    return "\n".join(line for line in (DEPLOY / name).read_text(encoding="utf-8").splitlines()
                     if not line.lstrip().startswith("#"))


# ---- exposure: what the internet can reach ------------------------------------------------------------------------

def test_only_caddy_publishes_ports_to_the_internet():
    """Docker publishes ports past ufw, so a `ports:` line on db or hey would put PostgreSQL / uvicorn on the internet.
    Monitoring UIs may publish, but only on loopback."""
    for name, svc in _compose()["services"].items():
        for port in svc.get("ports") or []:
            spec = str(port)
            if name == "caddy":
                continue
            assert spec.startswith("127.0.0.1:"), f"{name} publishes {spec} on every interface"


def test_database_network_is_internal():
    nets = _compose()["networks"]
    assert nets["backend"].get("internal") is True
    services = _compose()["services"]
    assert services["db"]["networks"] == ["backend"]


def test_server_container_drops_privileges():
    hey = _compose()["services"]["hey"]
    assert hey.get("cap_drop") == ["ALL"]
    assert "no-new-privileges:true" in hey.get("security_opt", [])
    assert hey.get("mem_limit"), "no memory ceiling: one runaway request can take the whole VPS down"
    assert hey.get("pids_limit"), "no pids limit"


def test_caddy_and_database_cannot_gain_privileges():
    """N3-I13: fixed in DO4's night-3 compose (no-new-privileges, memory and pids limits on db and caddy)."""
    services = _compose()["services"]
    for name in ("db", "caddy"):
        assert "no-new-privileges:true" in services[name].get("security_opt", []), name
        assert services[name].get("pids_limit"), name


def test_admin_allowlist_fails_closed():
    """The operator site shows photographs of identity documents. Its address allowlist must not default to the whole
    internet: unset should mean loopback only (reach it through `ssh -L`), or refuse to start."""
    env = _compose()["services"]["caddy"]["environment"]["ADMIN_ALLOW_IPS"]
    m = re.fullmatch(r"\$\{ADMIN_ALLOW_IPS(?P<op>:-|:\?|-|\?)?(?P<default>.*)\}", str(env))
    assert m, env
    if m.group("op") in (":?", "?"):
        return
    default = m.group("default") or ""
    assert "0.0.0.0/0" not in default and "::/0" not in default, f"default allowlist is {default!r}"


def test_ipv6_clients_keep_their_address():
    """deploy/README.md step 1 tells the operator to add an AAAA record. On an IPv4-only Docker network every IPv6
    connection is relayed by docker-proxy, so Caddy, the per-address rate limits and the /admin allowlist all see the
    network's gateway instead of the client: one IPv6 attacker exhausts sign-in limits for every IPv6 user. The
    published network must carry IPv6 itself (Docker then NATs it and keeps the source address)."""
    frontend = _compose()["networks"]["frontend"]
    assert frontend.get("enable_ipv6") is True
    subnets = [c.get("subnet", "") for c in frontend.get("ipam", {}).get("config", [])]
    assert any(":" in s for s in subnets), subnets


# ---- Caddy: headers, logs, body limits ----------------------------------------------------------------------------

def test_caddy_never_logs_the_request():
    """Error log entries carry URI and headers (tokens, link codes). The filter that deletes them must stay."""
    caddy = _caddyfile()
    assert re.search(r"format\s+filter\s*\{[^}]*fields\s*\{[^}]*request\s+delete", caddy, re.S), "request not deleted"
    assert not re.search(r"^\s*log\s*\{", caddy, re.M), "a site-level access log was added"


def test_caddy_sends_baseline_security_headers():
    caddy = _caddyfile()
    assert re.search(r'Strict-Transport-Security\s+"max-age=(\d+)', caddy)
    assert int(re.search(r'Strict-Transport-Security\s+"max-age=(\d+)', caddy).group(1)) >= 31536000
    assert "X-Content-Type-Options" in caddy and "nosniff" in caddy
    assert re.search(r'Referrer-Policy\s+"no-referrer"', caddy)


def test_caddy_sends_csp_frame_ancestors_and_permissions_policy():
    """Defaults only (`?` prefix in Caddy), so /admin keeps its own stricter policy from app/routers/admin.py."""
    caddy = _caddyfile()
    csp = re.search(r'Content-Security-Policy\s+"([^"]+)"', caddy)
    assert csp, "no Content-Security-Policy"
    policy = csp.group(1)
    for must in ("default-src 'self'", "object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'"):
        assert must in policy, must
    assert "'unsafe-eval'" not in policy.replace("'wasm-unsafe-eval'", "")
    script = re.search(r"script-src ([^;]+)", policy)
    assert script and "'unsafe-inline'" not in script.group(1) and "http" not in script.group(1)
    assert re.search(r'Permissions-Policy\s+"[^"]*camera=\(self\)', caddy)


def _body_limits(caddy: str) -> list[tuple[str, str]]:
    """(matcher or '', max_size) for every request_body block."""
    return re.findall(r"request_body\s*(@\w+)?\s*\{\s*max_size\s+(\S+)", caddy)


def _bytes(size: str) -> int | None:
    m = re.fullmatch(r"(\d+)\s*(B|KB|KiB|MB|MiB|GB|GiB)?", size)
    if not m:
        return None  # a placeholder such as {$CADDY_MAX_BODY}
    unit = {"B": 1, None: 1, "KB": 10**3, "KiB": 2**10, "MB": 10**6, "MiB": 2**20, "GB": 10**9, "GiB": 2**30}
    return int(m.group(1)) * unit[m.group(2)]


def test_caddy_body_limit_is_small_except_on_upload_routes():
    """A 32 MiB JSON body sent WITHOUT a token to /api/messages costs the server ~220 MB of memory before it answers
    401 (tests/test_infra_n3_body_limits.py measures it); hey's mem_limit is 1500m. Caddy must cut every route to a
    small limit except the few that take files, photos or many envelopes."""
    limits = _body_limits(_caddyfile())
    assert limits, "no request_body at all"
    unmatched = [size for matcher, size in limits if not matcher]
    assert not unmatched, f"a request_body without a matcher applies to every route: {unmatched}"
    small = [size for matcher, size in limits if _bytes(size) is not None and _bytes(size) <= 2 * 2**20]
    assert small, "no small default limit (≤ 2 MiB) for ordinary API routes"


def test_caddy_hides_api_docs_and_metrics():
    """/docs and /redoc load swagger-ui-dist@5 / redoc@2 from a CDN without SRI, on the same origin where Hey for web
    keeps `hey.keys` and `hey.web.token` in localStorage. /metrics is for Prometheus on the private network."""
    caddy = _caddyfile()
    for path in ("/docs", "/redoc", "/openapi.json", "/metrics"):
        assert re.search(r"(path|respond|@\w+)[^\n]*\s" + re.escape(path) + r"[\s*]", caddy), f"{path} is proxied"


def test_caddy_trusts_no_forwarding_headers_from_clients():
    """Caddy replaces X-Forwarded-For only while no `trusted_proxies` is configured; with one, a client could choose
    the address every rate limit and the /admin allowlist see."""
    caddy = _caddyfile()
    assert "trusted_proxies" not in caddy
    assert "client_ip_headers" not in caddy
    assert _compose()["services"]["hey"]["environment"]["FORWARDED_ALLOW_IPS"] == \
        _compose()["services"]["caddy"]["networks"]["frontend"]["ipv4_address"]


# ---- the image -----------------------------------------------------------------------------------------------------

def test_image_runs_one_unprivileged_process_without_access_log():
    docker = (REPO / "server" / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^USER\s+hey\s*$", docker, re.M)
    cmd = re.search(r'^CMD\s+(\[.*\])\s*$', docker, re.M).group(1)
    assert "--workers" not in cmd
    assert "--ws-max-size" in cmd and "--proxy-headers" in cmd
    assert '"--log-level", "warning"' in cmd
    assert not re.search(r"^COPY\s+\.\s", docker, re.M), "COPY . would put whatever is in server/ into the image"
    assert not re.search(r"^(ENV|ARG)\s+.*(SECRET_KEY|VERIFY_KEY|ADMIN_PASSWORD|TWILIO_AUTH_TOKEN)", docker, re.M)


def test_dockerignore_keeps_secrets_and_user_data_out_of_the_build():
    ignore = (REPO / "server" / ".dockerignore").read_text(encoding="utf-8").split()
    for pattern in (".env", ".env.*", "*.p8", "*.pem", "*.key", "data/", "*.db", "*.dump"):
        assert pattern in ignore, pattern


def test_gitignore_keeps_env_and_secrets_out_of_the_public_repo():
    lines = (DEPLOY / ".gitignore").read_text(encoding="utf-8").split()
    assert ".env" in lines and "secrets/*" in lines


# ---- secrets: make_env.py ------------------------------------------------------------------------------------------

def test_make_env_writes_a_private_file_and_prints_no_secret(tmp_path):
    out = tmp_path / ".env"
    run = subprocess.run([sys.executable, "-I", str(DEPLOY / "make_env.py"), "--domain", "hey.example.com",
                          "--email", "ops@example.com", "--out", str(out)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    values = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line and not line.startswith("#"))
    for key, minimum in (("POSTGRES_PASSWORD", 40), ("SECRET_KEY", 48), ("VERIFY_KEY", 43), ("ADMIN_PASSWORD", 24)):
        assert len(values[key]) >= minimum, key
        assert values[key] not in run.stdout + run.stderr, f"{key} printed"
    assert values["HEY_ENV"] == "production" and values["DEMO_OTP"] == "false"
    again = subprocess.run([sys.executable, "-I", str(DEPLOY / "make_env.py"), "--domain", "hey.example.com",
                            "--email", "ops@example.com", "--out", str(out)], capture_output=True, text=True, timeout=60)
    assert again.returncode != 0, "an existing .env (its SECRET_KEY / VERIFY_KEY) must never be regenerated"


# ---- backups, restore, upgrade -------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["backup.sh", "restore.sh", "upgrade.sh"])
def test_scripts_stop_at_the_first_error(name):
    assert "set -euo pipefail" in (DEPLOY / name).read_text(encoding="utf-8")


def test_backups_are_private_and_never_contain_the_env_file():
    backup = _script("backup.sh")
    assert "umask 077" in backup and 'chmod 700 "$BACKUP_DIR"' in backup
    assert not re.search(r"(cp|rsync|tar)[^\n]*\.env", backup)


def test_backups_are_encrypted_before_they_leave_the_script():
    """The dump holds phone numbers, names, contact graph, call log, reports and the name read off every ID; the
    attachments mirror holds profile photos unencrypted. Encrypt to a public key whose private half is not on the VPS
    (age/gpg), so an off-site copy, a stolen disk snapshot or a leaked bucket reveals nothing."""
    backup = _script("backup.sh")
    assert re.search(r"\b(age|gpg|rage)\b[^\n]*(-r|--recipient)", backup)


def test_live_restore_keeps_the_old_database_until_the_new_one_is_complete():
    """backup.sh checks only the dump's table of contents (pg_restore --list). Restore into a new database first, then
    swap names, so a truncated or wrong dump leaves the live data where it was."""
    live = _script("restore.sh").split('if [ "$mode" = "--drill" ]', 1)[1].split("exit 0\nfi", 1)[1]
    drop = live.find("DROP DATABASE")
    restore = live.find("pg_restore")
    assert restore != -1
    assert drop == -1 or restore < drop, "DROP DATABASE runs before pg_restore"


def _pg_restore_lines() -> list[tuple[str, str]]:
    found = []
    # SECURITY-AUDIT.md quotes the bad command on purpose (N3-I2); it is a record, not an instruction.
    docs = [p for p in DOCS.glob("*.md") if p.name != "SECURITY-AUDIT.md"]
    for path in [*docs, *DEPLOY.glob("*.md"), *DEPLOY.glob("*.sh")]:
        for line in path.read_text(encoding="utf-8").splitlines():
            if "pg_restore" in line:
                found.append((path.name, line))
    return found


def test_no_documented_restore_drops_the_database_named_in_the_dump():
    """`pg_restore -d hey_restore --clean --create dump` connects to hey_restore only to DROP and re-CREATE the
    database named INSIDE the dump — the live `hey` — and restores into that. A test restore that does this replaces
    production with last night's copy; everything since is gone."""
    bad = []
    for name, line in _pg_restore_lines():
        flags = set(re.findall(r"(?<!\S)(--clean|--create|-c|-C)(?!\S)", line))
        if {"--clean", "-c"} & flags and {"--create", "-C"} & flags:
            bad.append(f"{name}: {line.strip()}")
    assert not bad, bad


def test_drill_restores_into_a_scratch_database_only():
    drill = _script("restore.sh").split('if [ "$mode" = "--drill" ]', 1)[1].split("exit 0\nfi", 1)[0]
    assert "pg_restore -U hey -d hey_restore_drill" in drill
    assert "--create" not in drill and "--clean" not in drill
    assert not re.search(r"DROP DATABASE(?! (IF EXISTS )?hey_restore_drill)", drill)


def test_cron_and_logrotate_files_are_what_the_readme_installs():
    cron = (DEPLOY / "hey-backup.cron").read_text(encoding="utf-8")
    assert re.search(r"^\d+ \d+ \* \* \* root /opt/hey/deploy/backup.sh >> /var/log/hey-backup.log 2>&1$", cron, re.M)
    readme = (DEPLOY / "README.md").read_text(encoding="utf-8")
    assert "install -m 644 /opt/hey/deploy/hey-backup.cron /etc/cron.d/hey-backup" in readme


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_upgrade_keeps_env_private_when_it_records_the_version(tmp_path):
    """upgrade.sh rewrites .env with `sed -i` / `>>`. GNU sed -i keeps the file's mode; check it on this machine."""
    env = tmp_path / ".env"
    env.write_text("SECRET_KEY=x\nHEY_VERSION=old\n")
    env.chmod(0o600)
    fn = re.search(r"set_version\(\) \{\n(.*?)\n\}", (DEPLOY / "upgrade.sh").read_text(encoding="utf-8"), re.S).group(1)
    subprocess.run(["bash", "-c", f"set -e; cd '{tmp_path}'; {fn}", "_", "abc123"], check=True, timeout=30)
    assert "HEY_VERSION=abc123" in env.read_text()
    assert stat.S_IMODE(env.stat().st_mode) == 0o600


@pytest.mark.xfail(strict=True, reason="N3-I24 open: the runbook's server-compromise row says no server key opens a "
                                        "chat, and has no TLS-key row (request to DO4)")
def test_runbook_server_compromise_covers_device_injection_and_the_tls_key():
    """A server under an attacker's control can certify a device key of its own or list extra devices (SECURITY-AUDIT
    Night 3, N3-C1/C2/C5), so after a compromise every user must be told to check Linked devices and re-verify their
    contacts in person. Caddy's certificate key and ACME account (the caddy-data volume) are on the same disk: revoke
    and re-issue."""
    if not (DOCS / "RUNBOOK.md").is_file():
        pytest.skip("docs/RUNBOOK.md not here")
    runbook = (DOCS / "RUNBOOK.md").read_text(encoding="utf-8")
    section = runbook.split("## 6. Key compromise", 1)[1].split("\n## ", 1)[0]
    assert "Linked devices" in section
    assert re.search(r"re-?verif\w* (their |your )?contacts", section, re.I)
    assert re.search(r"(TLS|certificate)[^\n|]*(key|revoke)", section, re.I)
