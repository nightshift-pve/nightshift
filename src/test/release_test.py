"""release.sh signs and publishes only when every test of exactly that commit is there and good. With a repository, a key, a keychain and a GitHub that are made up."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile

TOP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
passed = failed = 0


def t(name, good, out=""):
    global passed, failed
    passed, failed = passed + bool(good), failed + (not good)
    if not good:
        print(f"  FAIL {name}\n{out}")


GH = r'''#!/usr/bin/env python3
import json, os, shutil, sys
a, d = sys.argv[1:], json.load(open(os.environ["HUB"]))
opt = lambda n: a[a.index(n) + 1]
open(os.environ["HUB"] + ".log", "a").write(" ".join(a) + "\n")
if a[:2] == ["run", "list"]:
    r = d["runs"].get(opt("--workflow"))
    print(json.dumps([{"databaseId": 1 if opt("--workflow") == "test.yml" else 2}] if r and opt("--commit") == d["commit"] and opt("--branch") == "main" else []))
elif a[:2] == ["run", "view"]:
    print(json.dumps(d["runs"]["test.yml" if a[2] == "1" else "lint.yml"]))
elif a[:2] == ["release", "download"]:
    shutil.copy(d["draft"], os.path.join(opt("--dir"), "nightshift"))
'''


def run(*a, **k):
    return subprocess.run(a, check=True, capture_output=True, text=True, **k).stdout


with tempfile.TemporaryDirectory() as tmp:
    repo, tools, hub = tmp + "/repo", tmp + "/bin", tmp + "/hub.json"
    os.makedirs(repo + "/src")
    os.mkdir(tools)
    shutil.copy(TOP + "/release.sh", repo)
    with open(repo + "/src/build.py", "w") as f:
        f.write('open("nightshift", "w").write("the program\\n")\n')
    with open(repo + "/.gitignore", "w") as f:
        f.write("/nightshift\n")
    run("openssl", "genrsa", "-out", tmp + "/key", "3072")
    run("openssl", "rsa", "-in", tmp + "/key", "-pubout", "-out", repo + "/release.pub")
    with open(tmp + "/key", "rb") as f:
        key = base64.b64encode(f.read()).decode()
    for name, text in (("gh", GH), ("security", f"#!/bin/sh\necho {key}\n")):
        with open(f"{tools}/{name}", "w") as f:
            f.write(text)
        os.chmod(f"{tools}/{name}", 0o755)
    git = ("git", "-C", repo, "-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false")
    run("git", "init", "-q", repo)
    run(*git, "add", ".")
    run(*git, "commit", "-qm", "one")
    run(*git, "tag", "v1.2.3")
    commit = run(*git, "rev-parse", "HEAD").strip()
    with open(tmp + "/draft", "w") as f:
        f.write("the program\n")

    def one(conclusion="success", status="completed", jobs=("success", "success"), sha=commit):
        return {"headSha": sha, "status": status, "conclusion": conclusion, "jobs": [{"name": f"job {i}", "status": "completed" if c else "in_progress", "conclusion": c} for i, c in enumerate(jobs)]}

    def release(**runs):
        with open(hub, "w") as f:
            json.dump({"commit": commit, "draft": tmp + "/draft", "runs": {"test.yml": runs.get("test", one()), "lint.yml": runs.get("lint", one())}}, f)
        open(hub + ".log", "w").close()
        r = subprocess.run(["sh", "release.sh", "1.2.3"], cwd=repo, env={**os.environ, "PATH": tools + ":" + os.environ["PATH"], "HUB": hub}, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
        with open(hub + ".log") as f:
            did = f.read()
        return r.returncode, "release upload" in did, "release edit v1.2.3 --draft=false" in did, r.stdout + r.stderr

    r = release()
    t("all tests good: signed and published", r[:3] == (0, True, True), r[3])
    for name, runs in {
        "the tests never ran": {"test": None},
        "the other checks never ran": {"lint": None},
        "a test is still running": {"test": one("", "in_progress", ("success", ""))},
        "a test failed": {"test": one("failure", jobs=("success", "failure"))},
        "the run was cancelled": {"test": one("cancelled", jobs=("success", "cancelled"))},
        "a job was skipped, and GitHub calls the run a success": {"test": one(jobs=("success", "skipped"))},
        "a run without jobs": {"test": one(jobs=())},
        "a run of another commit": {"test": one(sha="0" * 40)},
        "the other checks failed": {"lint": one("failure", jobs=("failure",))},
    }.items():
        r = release(**runs)
        t(name + ": nothing is signed or published", r[0] and not r[1] and not r[2] and "for this commit" in r[3], r[3])

print(f"{passed} passed, {failed} failed")
sys.exit(bool(failed))
