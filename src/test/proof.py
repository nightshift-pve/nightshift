#!/usr/bin/env python3
"""Fills in site/tested.html: the version, the date and the result of the last finished round of tests on main. Runs on GitHub before the page is published.
Usage: proof.py site/tested.html (needs GITHUB_REPOSITORY, and GH_TOKEN for the many questions)"""
import base64
import html
import json
import os
import re
import sys
import time
import urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "nightshift-pve/nightshift")


def ask(path):
    head = {"Accept": "application/vnd.github+json", "User-Agent": "Nightshift"}
    if os.environ.get("GH_TOKEN"):
        head["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}", headers=head), timeout=30) as a:
        return json.load(a)


def day(text):
    t = time.strptime(text[:10], "%Y-%m-%d")
    return f"{t.tm_mday} {time.strftime('%b %Y', t)}"


def fill(page, run, jobs, version):
    def row(m):
        wanted = html.unescape(m[1]).split("|")
        mine = [j for j in jobs if j["name"].startswith(tuple(wanted))]
        if not mine or any(j["conclusion"] in (None, "skipped", "cancelled") for j in mine):
            return m[0]         # nothing to say about it, then the link to GitHub stays
        bad = [j for j in mine if j["conclusion"] != "success"]
        word, look = ("Failed", "bad") if bad else ("Passed", "ok")
        link = (bad or mine)[0]["html_url"] if bad or len(mine) == 1 else run["html_url"]
        return f'{m[0][:m.start(2) - m.start()]}<a class="{look}" href="{html.escape(link)}">{word}, {day(mine[0]["completed_at"])}</a></li>'
    page = re.sub(r'<li data-job="([^"]+)">.*?(<a href="[^"]+">See GitHub</a></li>)', row, page, flags=re.S)
    return page.replace('id="round"></p>', f'id="round">Last round: <a href="{html.escape(run["html_url"])}">version {version}, {day(run["updated_at"])}</a></p>')


def main():
    name = sys.argv[1]
    if os.environ.get("ROUND"):         # the round that is publishing its own results
        run = ask(f"actions/runs/{int(os.environ['ROUND'])}")
    else:
        runs = ask("actions/workflows/test.yml/runs?branch=main&status=completed&per_page=10")["workflow_runs"]
        run = next(r for r in runs if r["event"] in ("push", "schedule", "workflow_dispatch") and r["conclusion"] in ("success", "failure"))
    jobs, n = [], 1
    while len(more := ask(f"actions/runs/{run['id']}/jobs?per_page=100&page={n}")["jobs"]) and n < 5:
        jobs, n = jobs + more, n + 1
    source = base64.b64decode(ask(f"contents/src/main.py?ref={run['head_sha']}")["content"]).decode()
    with open(name, encoding="utf-8") as f:
        page = f.read()
    page = fill(page, run, jobs, re.search(r'^VERSION = "([\d.]+)"', source, re.M)[1])
    with open(name, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"{len(jobs)} jobs of {run['html_url']}")


if __name__ == "__main__":
    main()
