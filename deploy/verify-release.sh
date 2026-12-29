#!/usr/bin/env bash
# Is the code about to be built signed by a key the owner trusts?   (night 5, N5-A9-1; closes N3-I9)
#
#   sudo deploy/upgrade.sh --pull          the normal way: fetch, check the signature, fast-forward, upgrade
#   deploy/verify-release.sh               check what is checked out now (upgrade.sh runs this before every build)
#   deploy/verify-release.sh --ref v8.1.0  check another commit or tag without checking it out
#   deploy/verify-release.sh --pull        fetch the upstream branch, check its newest commit, then fast-forward to it
#
# Why: upgrade.sh builds the image as root on this host and starts it with every secret in deploy/.env. Without this
# check it built whatever was on `main`, so anyone able to push to the (public) repository owned the server.
#
# The trusted keys are in deploy/.env (root's file, never in the repository):
#
#   RELEASE_SIGNING_KEYS=<key>[, <key> ...]
#
# where each <key> is either
#   - an SSH public key, exactly as on GitHub (Settings > SSH and GPG keys > Signing keys): `ssh-ed25519 AAAAC3...`
#     (type and key, no comment). Needs ssh-keygen (OpenSSH 8.2+) on this host; every Ubuntu server has it.
#   - an OpenPGP key's full fingerprint, 40 hex characters (`gpg --fingerprint`). Its PUBLIC key must also be in
#     root's keyring (`sudo gpg --import owner.pub`).
#
# A commit passes when it, or an annotated tag pointing at it, carries a valid signature from one of those keys.
# A key that merely sits in root's keyring is NOT enough: the fingerprint has to be listed. The files in server/
# must also be exactly the signed commit's (the image is built from the files on disk).
#
# Unset = nothing is checked, and this script says so on every upgrade (so existing installs keep working).
# --pull refuses without keys: it exists for the check.
#
# What this does NOT cover: `git pull` followed by `upgrade.sh` runs the pulled upgrade.sh, so a hostile commit can
# simply remove the check. Use `upgrade.sh --pull` (the check then runs from the scripts already on this server,
# before anything new is on disk). Old signed releases stay valid: this does not stop a roll-back to one.
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
root="$(cd "$here/.." && pwd)"

mode=head ref=HEAD
while [ $# -gt 0 ]; do
  case "$1" in
    --pull) mode=pull ;;
    --ref) ref="${2:?usage: verify-release.sh --ref <commit or tag>}"; mode=ref; shift ;;
    *) sed -n '2,31p' "$0"; exit 2 ;;
  esac
  shift
done

say() { echo "  $*"; }
die() { echo "Release check FAILED: $*" >&2; exit 1; }

# From deploy/.env only (root's file): never from the environment, the repository or the command line.
keys="$(sed -n 's/^RELEASE_SIGNING_KEYS=//p' "$here/.env" 2>/dev/null | tail -1)"
keys="${keys%\"}"; keys="${keys#\"}"
if [ -z "${keys//[[:space:],;]/}" ]; then
  if [ "$mode" = pull ]; then
    die "--pull needs RELEASE_SIGNING_KEYS in deploy/.env (deploy/README.md, \"Signed upgrades\"). Nothing was fetched."
  fi
  say "release signature not checked: RELEASE_SIGNING_KEYS is not set in deploy/.env (deploy/README.md, \"Signed upgrades\")"
  exit 0
fi

command -v git > /dev/null || die "git is not installed."
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
signers="$work/allowed_signers"
: > "$signers"
fprs=""
# Split on commas and semicolons; an SSH key keeps its one inner space.
while IFS= read -r entry; do
  entry="$(printf '%s' "$entry" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
  [ -n "$entry" ] || continue
  compact="$(printf '%s' "$entry" | tr -d '[:space:]' | tr '[:lower:]' '[:upper:]')"
  if printf '%s' "$compact" | grep -Eq '^(0X)?[0-9A-F]{40}([0-9A-F]{24})?$'; then
    fprs="$fprs ${compact#0X}"
  elif printf '%s' "$entry" | grep -Eq '^(ssh-(ed25519|rsa)|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh\.com|sk-ecdsa-sha2-nistp256@openssh\.com) [A-Za-z0-9+/]+=*( .*)?$'; then
    # Our own fixed principal, for git signatures only: nothing an attacker writes reaches this file.
    printf 'hey-release namespaces="git" %s\n' "$(printf '%s' "$entry" | cut -d' ' -f1,2)" >> "$signers"
  else
    die "RELEASE_SIGNING_KEYS has an entry that is neither an SSH public key nor a 40-character OpenPGP fingerprint. Nothing was built."
  fi
done < <(printf '%s\n' "$keys" | tr ',;' '\n\n')

g() { git -C "$root" -c gpg.ssh.allowedSignersFile="$signers" "$@"; }

# 0 when object $2 (kind $1: commit | tag) carries a valid signature from a listed key. Says which on stdout.
signed_by_trusted_key() {
  local kind="$1" object="$2" out line fpr f
  # git's own verdict first: a bad, expired or revoked signature, or an SSH key that is not in $signers, fails here.
  out="$(g "verify-$kind" --raw "$object" 2>&1)" || return 1
  # SSH: git accepted it, so the key is one of ours; the line names our principal.
  line="$(printf '%s\n' "$out" | grep -E '^Good "git" signature for hey-release with [A-Z0-9-]+ key SHA256:[A-Za-z0-9+/]+$' | head -1 || true)"
  if [ -n "$line" ]; then
    echo "SSH key ${line##* key }"
    return 0
  fi
  # OpenPGP: gpg's status lines. VALIDSIG <signing key> ... <primary key>; every field is escaped by gpg, so a line
  # that starts with "[GNUPG:] VALIDSIG " is gpg's own. The fingerprint must be one we were told to trust.
  while IFS= read -r line; do
    for fpr in $(printf '%s\n' "$line" | awk '{ print $3; print $NF }'); do
      for f in $fprs; do
        if [ "$fpr" = "$f" ]; then echo "OpenPGP key $f"; return 0; fi
      done
    done
  done < <(printf '%s\n' "$out" | grep -E '^\[GNUPG:\] VALIDSIG [0-9A-F]{40}' || true)
  return 1
}

# 0 when commit $1 is covered: its own signature, or an annotated tag on it signed by a listed key.
commit_is_signed() {
  local commit="$1" who tag
  if who="$(signed_by_trusted_key commit "$commit")"; then
    say "commit ${commit:0:12} is signed by a trusted key ($who)"
    return 0
  fi
  while IFS= read -r tag; do
    [ -n "$tag" ] || continue
    if who="$(signed_by_trusted_key tag "$tag")"; then
      say "commit ${commit:0:12} carries the tag ${tag#refs/tags/}, signed by a trusted key ($who)"
      return 0
    fi
  done < <(g for-each-ref --points-at "$commit" --format='%(refname)' refs/tags)
  return 1
}

not_signed() {
  die "commit ${1:0:12} is not signed by a key in RELEASE_SIGNING_KEYS (neither the commit nor a tag on it). $2
  To look yourself:  git -C $root log --show-signature -1 ${1:0:12}
  If you trust it anyway, check the commit by hand and sign a tag on it with your own key; do not remove the check."
}

g rev-parse --git-dir > /dev/null 2>&1 || die "$root is not a git checkout that this user may read (as root on someone else's
  checkout: git config --global --add safe.directory $root)."

if [ "$mode" = pull ]; then
  upstream="$(g rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)" \
    || die "this checkout has no upstream branch to pull from (git branch --set-upstream-to=origin/main)."
  remote="${upstream%%/*}"
  say "fetching $upstream"
  g fetch --quiet "$remote" || die "could not fetch from $remote. Nothing was changed."
  target="$(g rev-parse --verify --quiet "refs/remotes/$upstream^{commit}")" || die "$upstream does not exist after the fetch."
  if [ "$target" = "$(g rev-parse HEAD)" ]; then
    say "already up to date"
  else
    commit_is_signed "$target" || not_signed "$target" "It was fetched but NOT checked out: the files on this server are unchanged."
    # By commit id, not by name: what was checked is what is merged.
    g merge --quiet --ff-only "$target" \
      || die "could not fast-forward to ${target:0:12} (local commits or local edits in the way: git -C $root status). Nothing was built."
    say "now on ${target:0:12}"
  fi
  ref=HEAD
fi

commit="$(g rev-parse --verify --quiet "$ref^{commit}")" || die "$ref is not a commit in this checkout."
commit_is_signed "$commit" || not_signed "$commit" "Nothing was built."

if [ "$mode" != ref ]; then
  # The image is built from the files on disk (server/Dockerfile copies app/, models/, web/ and the requirement
  # files), so they must be the signed commit's: no edited, staged or extra file. Ignored files (.env, data/, a local
  # .venv) are not listed here and never reach the build context (server/.dockerignore).
  dirty="$(g status --porcelain --untracked-files=all -- server)"
  if [ -n "$dirty" ]; then
    printf '%s\n' "$dirty" | head -20 >&2
    die "files in server/ differ from the signed commit ${commit:0:12} (listed above). Nothing was built.
  Put them back (git -C $root status) or commit and sign the change."
  fi
fi
exit 0
