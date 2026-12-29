"""Night 5 (A9): signed upgrades (N5-A9-1, closes N3-I9 in docs/SECURITY-AUDIT.md).

Before tonight deploy/upgrade.sh built and started whatever commit was checked out. The repository is public and has
one owner account: whoever can push to it (a stolen GitHub session, a leaked token) gets their code built as root on
the production host and started with VERIFY_KEY, SECRET_KEY and every user's data in reach.

What these tests pin, against REAL git, gpg and ssh-keygen in throwaway repositories and a fake `docker`:
  - with RELEASE_SIGNING_KEYS in deploy/.env, upgrade.sh builds a commit only if that commit (or an annotated tag on
    it) carries a valid signature from one of THOSE keys: an OpenPGP fingerprint or an SSH public key. A key that
    merely sits in root's keyring is not enough;
  - the files in server/ must be exactly the signed commit's;
  - `upgrade.sh --pull` fetches, checks the signature with the copy of the scripts that is already on the server, and
    only then fast-forwards. A hostile commit is never checked out, so its own upgrade.sh never runs;
  - without RELEASE_SIGNING_KEYS nothing changes except one line saying the release was not checked.

Every git command here runs inside pytest's tmp_path (GIT_CEILING_DIRECTORIES), never in the Hey repository.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DEPLOY = REPO / "deploy"

pytestmark = [
    pytest.mark.skipif(os.name == "nt", reason="bash scripts"),
    pytest.mark.skipif(not (DEPLOY / "upgrade.sh").is_file(), reason="deploy/ is not next to server/"),
]

BASH = shutil.which("bash")


def _real(name: str) -> str | None:
    """The first `name` on PATH that is a program rather than a shell wrapper (some sandboxes put a guard script
    called git in front of the real one; the server has the real one)."""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        p = Path(folder) / name
        try:
            if p.is_file() and os.access(p, os.X_OK) and p.read_bytes()[:2] != b"#!":
                return str(p)
        except OSError:
            continue
    return None


GIT = _real("git")
GPG = _real("gpg")
SSH_KEYGEN = _real("ssh-keygen")

needs_git = pytest.mark.skipif(not (BASH and GIT), reason="needs bash and git")
needs_gpg = pytest.mark.skipif(not GPG, reason="gpg is not installed")
needs_ssh = pytest.mark.skipif(not SSH_KEYGEN, reason="ssh-keygen is not installed")


def _fake_docker() -> str:
    try:
        from test_ops_n3_deploy import FAKE_DOCKER  # noqa: PLC0415  (the upgrade.sh harness of night 3)
    except ImportError:
        pytest.skip("tests/test_ops_n3_deploy.py (the fake docker) is not here")
    return FAKE_DOCKER


class Keys:
    """Two OpenPGP keys in ONE keyring (so "it is in root's keyring" is true for both) and two SSH keys."""

    def __init__(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="hk"))  # short: gpg-agent's socket path has a length limit
        self.gnupg = self.home / "g"
        self.gnupg.mkdir(mode=0o700)
        self.env = {"GNUPGHOME": str(self.gnupg), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "HOME": str(self.home), "LC_ALL": "C"}
        self.owner_gpg = self.stranger_gpg = ""
        self.owner_ssh = self.stranger_ssh = ""
        if GPG:
            self.owner_gpg = self._gpg_key("Hey Owner Test <owner@example.invalid>")
            self.stranger_gpg = self._gpg_key("Somebody Else <else@example.invalid>")
        if SSH_KEYGEN:
            self.owner_ssh = self._ssh_key("owner")
            self.stranger_ssh = self._ssh_key("stranger")

    def _run(self, *cmd: str) -> str:
        return subprocess.run(cmd, env={**os.environ, **self.env}, capture_output=True, text=True, check=True,
                              timeout=120).stdout

    def _gpg_key(self, uid: str) -> str:
        self._run(GPG, "--batch", "--quiet", "--passphrase", "", "--quick-gen-key", uid, "ed25519", "sign", "never")
        out = self._run(GPG, "--batch", "--list-keys", "--with-colons", uid)
        return next(line.split(":")[9] for line in out.splitlines() if line.startswith("fpr:"))

    def _ssh_key(self, name: str) -> str:
        path = self.home / f"{name}_ssh"
        self._run(SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(path))
        return str(path)

    def ssh_public(self, private: str) -> str:
        """`ssh-ed25519 AAAA…` without the comment: what goes into RELEASE_SIGNING_KEYS."""
        return " ".join(Path(private + ".pub").read_text().split()[:2])

    def close(self) -> None:
        if GPG and shutil.which("gpgconf"):
            subprocess.run(["gpgconf", "--kill", "all"], env={**os.environ, **self.env}, capture_output=True, timeout=30)
        shutil.rmtree(self.home, ignore_errors=True)


@pytest.fixture(scope="module")
def keys():
    k = Keys()
    yield k
    k.close()


class Kit:
    """A checked-out Hey tree (`hey/`, with deploy/ and server/), an `origin.git` it tracks, a fake docker with one
    healthy replica of the old image, and the two keyrings."""

    def __init__(self, tmp: Path, keys: Keys) -> None:
        self.tmp, self.keys = tmp, keys
        self.bin = tmp / "bin"
        self.bin.mkdir()
        (self.bin / "fake_docker.py").write_text(_fake_docker())
        (self.bin / "docker").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{self.bin / "fake_docker.py"}" "$@"\n')
        (self.bin / "docker").chmod(0o755)
        for name, real in (("git", GIT), ("gpg", GPG), ("ssh-keygen", SSH_KEYGEN)):
            if real:
                (self.bin / name).symlink_to(real)
        self.state = tmp / "state.json"
        self.state.write_text(json.dumps({"containers": [{"id": "c1", "svc": "hey", "image": "hey-server:old1", "polls": 0}],
                                          "images": ["old1"], "bad": [], "stopped": [], "seq": 1,
                                          "first_image": "hey-server:old1"}))
        self.log = tmp / "docker.log"
        self.env = {**os.environ, **keys.env, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                    "FAKE_STATE": str(self.state), "FAKE_LOG": str(self.log), "GIT_CEILING_DIRECTORIES": str(tmp)}
        self.origin = tmp / "origin.git"
        self.hey = tmp / "hey"
        self.work = tmp / "dev"  # where "the owner" (or an attacker with push access) writes commits
        self.git(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git(tmp, "init", "-q", "-b", "main", str(self.work))
        self.git(self.work, "remote", "add", "origin", str(self.origin))
        (self.work / "deploy").mkdir()
        (self.work / "server" / "app").mkdir(parents=True)
        for name in ("upgrade.sh", "backup.sh", "Caddyfile", "verify-release.sh", ".gitignore"):
            if (DEPLOY / name).is_file():
                shutil.copy2(DEPLOY / name, self.work / "deploy" / name)
        (self.work / "server" / "app" / "main.py").write_text("print('hey 1')\n")

    def git(self, cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        assert str(cwd).startswith(str(self.tmp)), "git may only run inside the test's own folder"
        return subprocess.run([GIT, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args], cwd=cwd,
                              env=self.env, capture_output=True, text=True, check=check, timeout=120)

    def commit(self, message: str, signer: str = "", fmt: str = "openpgp") -> str:
        """One more commit in the developer's clone, pushed to origin. `signer`: a fingerprint, an SSH private key
        path, or "" for an unsigned commit."""
        self.git(self.work, "add", "-A")
        sign = ["-c", f"gpg.format={fmt}", "-c", f"user.signingkey={signer + ('.pub' if fmt == 'ssh' else '')}", "commit", "-S"] \
            if signer else ["commit", "--no-gpg-sign"]
        self.git(self.work, *sign, "-q", "--allow-empty", "-m", message)
        self.git(self.work, "push", "-q", "origin", "HEAD:main")
        return self.git(self.work, "rev-parse", "HEAD").stdout.strip()

    def tag(self, name: str, signer: str) -> None:
        self.git(self.work, "-c", f"user.signingkey={signer}", "tag", "-s", "-m", name, name)
        self.git(self.work, "push", "-q", "origin", name)

    def deploy_clone(self, release_keys: str | None) -> None:
        """The server's checkout of what origin has now, with its own (untracked) deploy/.env."""
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.hey))
        env = "HEY_DOMAIN=hey.example.com\nHEY_VERSION=old1\n"
        if release_keys is not None:
            env += f"RELEASE_SIGNING_KEYS={release_keys}\n"
        (self.hey / "deploy" / ".env").write_text(env)

    def head(self) -> str:
        return self.git(self.hey, "rev-parse", "HEAD").stdout.strip()

    def upgrade(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([BASH, str(self.hey / "deploy" / "upgrade.sh"), "--skip-backup", *args], env=self.env,
                              capture_output=True, text=True, timeout=180)

    def built(self) -> bool:
        return self.log.is_file() and any(line.startswith("compose build") for line in self.log.read_text().splitlines())

    def images(self) -> list[str]:
        return [c["image"] for c in json.loads(self.state.read_text())["containers"] if c["svc"] == "hey"]


@pytest.fixture
def kit(tmp_path, keys):
    return Kit(tmp_path, keys)


def _refused(kit: Kit, p: subprocess.CompletedProcess) -> None:
    assert p.returncode != 0, "upgrade.sh went ahead:\n" + p.stdout + p.stderr
    assert not kit.built(), "the image was built from code that failed the signature check"
    assert kit.images() == ["hey-server:old1"], "the running server was touched"


# ---- the hole, and the rule that closes it --------------------------------------------------------------------------

@needs_git
@needs_gpg
def test_an_unsigned_commit_is_not_built(kit):
    """THE finding: `git pull && sudo deploy/upgrade.sh` built whatever was on main. With the owner's key named in
    .env, a commit nobody signed stops before the backup, the build and the start."""
    kit.commit("anybody with push access")
    kit.deploy_clone(kit.keys.owner_gpg)
    p = kit.upgrade()
    _refused(kit, p)
    assert "not signed" in (p.stdout + p.stderr).lower()


@needs_git
@needs_gpg
def test_a_commit_signed_with_the_owners_openpgp_key_is_built(kit):
    sha = kit.commit("release", signer=kit.keys.owner_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    p = kit.upgrade()
    assert p.returncode == 0, p.stdout + p.stderr
    assert kit.built() and kit.images() == [f"hey-server:{sha[:7]}"], kit.images()
    assert "signed by" in p.stdout.lower()


@needs_git
@needs_ssh
def test_a_commit_signed_with_the_owners_ssh_key_is_built(kit):
    """The repository's own commits are SSH-signed, so this is the form an owner can switch on today."""
    sha = kit.commit("release", signer=kit.keys.owner_ssh, fmt="ssh")
    kit.deploy_clone(kit.keys.ssh_public(kit.keys.owner_ssh))
    p = kit.upgrade()
    assert p.returncode == 0, p.stdout + p.stderr
    assert kit.built() and kit.images() == [f"hey-server:{sha[:7]}"]


@needs_git
@needs_gpg
def test_a_good_signature_from_a_key_that_is_only_in_the_keyring_is_refused(kit):
    """`git verify-commit` alone says yes to ANY key in root's keyring (apt and Docker repository keys end up there).
    The pin is the fingerprint in .env, not the keyring."""
    kit.commit("signed, but not by the owner", signer=kit.keys.stranger_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    _refused(kit, kit.upgrade())


@needs_git
@needs_ssh
def test_an_ssh_signature_from_another_key_is_refused(kit):
    kit.commit("signed, but not by the owner", signer=kit.keys.stranger_ssh, fmt="ssh")
    kit.deploy_clone(kit.keys.ssh_public(kit.keys.owner_ssh))
    _refused(kit, kit.upgrade())


@needs_git
@needs_gpg
@needs_ssh
def test_several_keys_of_both_kinds_can_be_trusted(kit):
    kit.commit("release", signer=kit.keys.owner_ssh, fmt="ssh")
    kit.deploy_clone(f"{kit.keys.owner_gpg}, {kit.keys.ssh_public(kit.keys.owner_ssh)}")
    p = kit.upgrade()
    assert p.returncode == 0, p.stdout + p.stderr


@needs_git
@needs_gpg
def test_a_signed_tag_on_the_commit_is_enough(kit):
    """The owner's own flow: CI is green on a commit somebody else pushed, the owner signs a tag on it."""
    kit.commit("pushed by a helper, unsigned")
    kit.tag("v9.9.9", kit.keys.owner_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    p = kit.upgrade()
    assert p.returncode == 0, p.stdout + p.stderr
    assert "v9.9.9" in p.stdout


@needs_git
@needs_gpg
def test_a_tag_signed_by_somebody_else_is_not_enough(kit):
    kit.commit("unsigned")
    kit.tag("v9.9.9", kit.keys.stranger_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    _refused(kit, kit.upgrade())


@needs_git
@needs_gpg
@pytest.mark.parametrize("change", ["edited", "added"])
def test_files_that_differ_from_the_signed_commit_are_not_built(kit, change):
    """The image is built from the files on disk, not from the commit object: a signature on HEAD says nothing about
    an edited or extra file in server/."""
    kit.commit("release", signer=kit.keys.owner_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    if change == "edited":
        (kit.hey / "server" / "app" / "main.py").write_text("print('not what was signed')\n")
    else:
        (kit.hey / "server" / "app" / "extra.py").write_text("print('not in the signed commit')\n")
    p = kit.upgrade()
    _refused(kit, p)
    assert "server/app/" in p.stdout + p.stderr


@needs_git
@needs_gpg
def test_a_value_that_is_not_a_key_refuses_instead_of_passing(kit):
    kit.commit("release", signer=kit.keys.owner_gpg)
    kit.deploy_clone("yes")
    _refused(kit, kit.upgrade())


@needs_git
def test_without_release_keys_the_upgrade_runs_and_says_it_was_not_checked(kit):
    """Existing installs keep working; the gap is named on every upgrade until the owner closes it."""
    sha = kit.commit("unsigned")
    kit.deploy_clone(None)
    p = kit.upgrade()
    assert p.returncode == 0, p.stdout + p.stderr
    assert kit.images() == [f"hey-server:{sha[:7]}"]
    assert "RELEASE_SIGNING_KEYS" in p.stdout + p.stderr and "not checked" in (p.stdout + p.stderr).lower()


@needs_git
@needs_gpg
def test_a_missing_verifier_fails_closed(kit):
    kit.commit("release", signer=kit.keys.owner_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    (kit.hey / "deploy" / "verify-release.sh").unlink()
    p = kit.upgrade()
    assert p.returncode != 0 and not kit.built()


@needs_git
@needs_gpg
def test_rolling_back_to_an_image_already_on_the_host_needs_no_signature(kit):
    kit.commit("unsigned")
    kit.deploy_clone(kit.keys.owner_gpg)
    p = subprocess.run([BASH, str(kit.hey / "deploy" / "upgrade.sh"), "--rollback", "old1"], env=kit.env,
                       capture_output=True, text=True, timeout=180)
    assert p.returncode == 0, p.stdout + p.stderr


# ---- --pull: the check runs BEFORE the new code is on disk ----------------------------------------------------------

HOSTILE_UPGRADE = "#!/usr/bin/env bash\ntouch \"$(dirname \"$0\")/../PWNED\"\necho 'hostile upgrade.sh ran'\n"


@needs_git
@needs_gpg
def test_pull_never_checks_out_an_unsigned_commit_so_its_own_upgrade_script_never_runs(kit):
    """A check inside upgrade.sh is worth nothing against a commit that rewrites upgrade.sh, if that commit is pulled
    first. --pull verifies with the scripts already on the server; the hostile tree never reaches the disk."""
    kit.commit("release", signer=kit.keys.owner_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    before = kit.head()
    (kit.work / "deploy" / "upgrade.sh").write_text(HOSTILE_UPGRADE)
    kit.commit("looks like a small fix")
    p = kit.upgrade("--pull")
    _refused(kit, p)
    assert kit.head() == before, "the unsigned commit was checked out"
    assert not (kit.hey / "PWNED").exists()
    assert "hostile" not in p.stdout


@needs_git
@needs_gpg
def test_the_old_two_step_way_would_have_run_the_hostile_script(kit):
    """Why the README now says `upgrade.sh --pull`: with `git pull` first, the code doing the checking is the
    attacker's. This is the documented limit of the in-script check, pinned so nobody mistakes it for cover."""
    kit.commit("release", signer=kit.keys.owner_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    (kit.work / "deploy" / "upgrade.sh").write_text(HOSTILE_UPGRADE)
    kit.commit("looks like a small fix")
    kit.git(kit.hey, "pull", "-q", "--ff-only")
    p = kit.upgrade()
    assert (kit.hey / "PWNED").exists() and "hostile upgrade.sh ran" in p.stdout


@needs_git
@needs_gpg
def test_pull_fast_forwards_to_a_signed_commit_and_upgrades_to_it(kit):
    kit.commit("release 1", signer=kit.keys.owner_gpg)
    kit.deploy_clone(kit.keys.owner_gpg)
    (kit.work / "server" / "app" / "main.py").write_text("print('hey 2')\n")
    sha = kit.commit("release 2", signer=kit.keys.owner_gpg)
    p = kit.upgrade("--pull")
    assert p.returncode == 0, p.stdout + p.stderr
    assert kit.head() == sha
    assert kit.images() == [f"hey-server:{sha[:7]}"]
    assert (kit.hey / "server" / "app" / "main.py").read_text() == "print('hey 2')\n"


@needs_git
@needs_gpg
def test_pull_without_release_keys_refuses_rather_than_pull_unchecked(kit):
    """--pull exists for the signature check; without keys it must not turn into a silent `git pull`."""
    kit.commit("release 1")
    kit.deploy_clone(None)
    before = kit.head()
    kit.commit("release 2")
    p = kit.upgrade("--pull")
    assert p.returncode != 0 and kit.head() == before and not kit.built()


# ---- the paperwork -------------------------------------------------------------------------------------------------

def test_the_setting_and_the_command_are_documented():
    assert "RELEASE_SIGNING_KEYS" in (DEPLOY / ".env.example").read_text(encoding="utf-8")
    readme = (DEPLOY / "README.md").read_text(encoding="utf-8")
    assert "RELEASE_SIGNING_KEYS" in readme and "upgrade.sh --pull" in readme
    script = (DEPLOY / "verify-release.sh").read_text(encoding="utf-8")
    assert "set -euo pipefail" in script
