#!/usr/bin/env python3
"""How fast the free version is with many machines: python3 src/test/measure.py [25 100 500 1500 5000]

Made-up containers on three made-up hosts, with five earlier checks of every one of them. The program itself is the real one. It measures what a page
and a round cost on this computer, not how long updating takes: that is up to the machines. For many nights in a row: NIGHTS=200 python3 src/test/many_test.py m_nights"""
import json
import os
import resource
import sys
import time

H = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("PVU_LANG", "en")
with open(H + "/many_test.py") as f:
    text = f.read()
exec(compile(text[:text.index("def m_nights():")].replace("os.path.abspath(__file__)", repr(H + "/x")), "many", "exec"))


def took(f):
    t = time.time()
    out = f()
    return time.time() - t, out


def one(n):
    s = Cl(f"size{n}")  # noqa: F821
    at = time.time()
    for i in range(n):
        with open(f"{s.d}/pve/nodes/pve{i % 3 + 1}/lxc/{10000 + i}.conf", "w") as f:
            f.write(f"hostname: app-{i}\nostype: debian\nrootfs: local-lvm:vm-{10000 + i}-disk-0,size=8G\n")
    m = mod(s)  # noqa: F821
    for k in range(5):
        d = f"{s.d}/log/2026122{k}-020000"
        os.makedirs(d)
        jobs = [{**m.JOB_OLD, "key": str(10000 + i), "name": f"app-{i}", "kind": "lxc", "node": f"pve{i % 3 + 1}", "result": "ok", "msg": f"{i % 9} updates", "start": at - 600, "end": at - 500} for i in range(n)]
        with open(d + "/state.json", "w") as f:
            json.dump({"mode": "check", "title": "check all", "start": at - 3600 * (5 - k), "end": at - 3600 * (5 - k) + 600, "done": True, "stop": None, "pid": 0, "jobs": jobs}, f)
    runs = m.Runs()
    first, _ = took(lambda: m.machines(runs.all()))
    again, got = took(lambda: m.machines(runs.all()))
    rows = got[2]
    plan, ahead = took(lambda: m.forecast([r for r in rows if r["kind"] != "host"], m.history(runs.all()), {"parallel": 4}, time.time(), True))
    assert len(rows) == n + 3 and len(ahead) == n
    size, most = len(json.dumps(rows)) / 1e6, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1e6 if sys.platform == "darwin" else 1e3)
    print(f"| {n} | {first:.2f} | {again:.2f} | {plan:.2f} | {size:.2f} | {most:.0f} |", flush=True)
    return first < 20 and again < 5 and plan < 10


print(f"Made-up machines, {os.cpu_count()} processors. Seconds.\n\n| machines | the page, first time | the page, after that | looking ahead | the page in MB | most memory in MB |\n|---|---|---|---|---|---|")
sys.exit(not all([one(int(n)) for n in sys.argv[1:] or (25, 100, 500, 1500, 5000)]))
