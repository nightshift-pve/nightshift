#!/usr/bin/env python3
"""Runs every test group on its own, a few at a time. Usage: python3 src/test/run.py [word ...]

With words, only the groups whose name contains one of them run. Set PWSH to a PowerShell 7
binary to include the Windows groups; without it they are listed as skipped."""
import os, re, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
PWSH = {"cluster_test.py s_win", "cluster_test.py s_extra", "cluster_test.py s_chain", "cluster_test.py s_iso", "win_test.py"}
OLD = "pve-update-5.17.0"      # the last release under the old name; only needed to test moving away from it
SPLIT = {
    "cluster_test.py": "s_all s_select s_host s_fail s_net s_parallel s_scroll s_layout s_reboot s_options s_quick s_new s_software s_group s_retry "
                       "s_settings s_haos s_value s_hang s_extra s_win s_chain s_iso",
    "hosts_test.py": "h_good h_wrong h_gone h_service h_ceph h_ha h_choice h_plan",
    "round_test.py": "r_dates r_good r_wrong r_choose r_forecast r_busy r_mail",
    "follow_test.py": "f_notice f_silent f_restored f_catchup f_round f_ahead",
    "api_test.py": "keys look do limits notify leaks",
    "promises_test.py": "b_report b_at_once b_round b_wave b_end b_test b_cmk b_mail b_cli b_hold b_many",
}


def groups():
    for name in sorted(os.listdir(HERE)):
        if name in SPLIT:
            yield from (f"{name} {g}" for g in SPLIT[name].split())
        elif name.endswith("_test.py") or name in ("page_test.js", "ps_check.py"):
            yield name


def run(group):
    begin = time.time()
    tool = ["node"] if ".js" in group else [sys.executable, "-B"]
    name, *rest = group.split()
    try:
        p = subprocess.run([*tool, os.path.join(HERE, name), *rest], capture_output=True, text=True, timeout=1500, env=dict(os.environ, PVU_LANG="nl"),
                           cwd=os.path.dirname(os.path.dirname(HERE)), stdin=subprocess.DEVNULL)
        out, bad = p.stdout + p.stderr, p.returncode != 0
    except subprocess.TimeoutExpired:
        out, bad = "timed out after 25 minutes", True
    count = re.findall(r"(\d+) passed,? (\d+) failed", out)
    bad = bad or not count or count[-1][1] != "0"
    print(f"{'FAIL' if bad else 'ok  '} {group:34} {count[-1][0] + ' checks' if count else '':12} {time.time() - begin:5.0f}s", flush=True)
    return group, bad, out


def main():
    words, todo = sys.argv[1:], list(groups())
    if words:
        todo = [g for g in todo if any(w in g for w in words)]
    if not os.path.exists(os.path.join(HERE, OLD)):
        todo = [g for g in todo if g != "migrate_test.py"]
    if "PWSH" not in os.environ:
        for g in [g for g in todo if g in PWSH]:
            print(f"skip {g:34} needs PowerShell (set PWSH)")
        todo = [g for g in todo if g not in PWSH]
    with ThreadPoolExecutor(int(os.environ.get("JOBS") or min(4, os.cpu_count() or 2))) as pool:
        done = list(pool.map(run, todo))
    failed = [x for x in done if x[1]]
    for group, _, out in failed:
        print(f"\n===== {group}\n{out[-4000:]}")
    print(f"\n{len(done) - len(failed)} groups passed, {len(failed)} failed")
    return bool(failed)


sys.exit(main())
