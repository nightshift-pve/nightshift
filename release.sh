#!/bin/sh
# Signs a draft release and publishes it: ./release.sh 5.34.0
# The workflow makes the draft from the tag. Here the same file is built again, compared, and signed with the key that is only on this Mac,
# in the keychain. Installed versions accept nothing without that signature.
# It stops when the tests of exactly this commit are not all there and good.
set -eu
version=${1:?usage: ./release.sh VERSION}
cd "$(dirname "$0")"
[ "$(git rev-parse HEAD)" = "$(git rev-parse "v$version^{commit}")" ] || { echo "check out v$version first" >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "there are changes here that are not in v$version" >&2; exit 1; }
# A run that is missing, busy, cancelled or skipped is no proof, and neither is one job in it: GitHub calls a run with a skipped job a success
python3 - "$(git rev-parse HEAD)" <<'PY'
import json
import subprocess
import sys


def gh(*words):
    return json.loads(subprocess.run(["gh", "run", *words], check=True, stdout=subprocess.PIPE).stdout)


for flow in ("test.yml", "lint.yml"):
    runs = gh("list", "--workflow", flow, "--branch", "main", "--commit", sys.argv[1], "--limit", "1", "--json", "databaseId")
    if not runs:
        sys.exit(f"{flow} did not run for this commit on main")
    last = gh("view", str(runs[0]["databaseId"]), "--json", "headSha,status,conclusion,jobs")
    bad = [f"{j['name']}: {j['conclusion'] or j['status']}" for j in last["jobs"] if j["conclusion"] != "success"]
    if bad or not last["jobs"] or (last["headSha"], last["status"], last["conclusion"]) != (sys.argv[1], "completed", "success"):
        sys.exit("\n  ".join([f"{flow} is not good for this commit: {last['conclusion'] or last['status']}", *bad]))
PY
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python3 src/build.py
gh release download "v$version" --dir "$tmp" --pattern nightshift
cmp nightshift "$tmp/nightshift" || { echo "the draft is not what the source gives" >&2; exit 1; }
umask 077
security find-generic-password -s 'Nightshift release key' -w | base64 -d >"$tmp/key"
openssl dgst -sha256 -sign "$tmp/key" -out "$tmp/nightshift.sig" nightshift
rm -f "$tmp/key"
openssl dgst -sha256 -verify release.pub -signature "$tmp/nightshift.sig" nightshift
gh release upload "v$version" "$tmp/nightshift.sig" --clobber
gh release edit "v$version" --draft=false --latest
