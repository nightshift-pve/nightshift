#!/usr/bin/env python3
"""Runs every test group on its own, a few at a time. Usage: python3 src/test/run.py [word ...] [--part 1/6]

With --part, only that share of the groups runs, so several computers can divide the work. With words, only the groups whose name contains one of them run. Set PWSH to a PowerShell 7
binary to include the Windows groups; without it they are listed as skipped."""
import os, re, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
PWSH = {"cluster_test.py s_win", "cluster_test.py s_extra", "cluster_test.py s_chain", "cluster_test.py s_iso", "win_test.py"}
OLD = "pve-update-5.17.0"      # the last release under the old name; only needed to test moving away from it
SPLIT = {
    "cluster_test.py": "s_all s_select s_host s_fail s_net s_parallel s_scroll s_layout s_reboot s_options s_command s_quick s_new s_software s_group s_retry "
                       "s_settings s_haos s_value s_hang s_pair s_pairfirst s_pairtell s_extra s_win s_afterboot s_chain s_iso s_domain",
    "hosts_test.py": "h_good h_wrong h_gone h_service h_ceph h_ha h_care h_carestuck h_carebad h_carekept h_careagain h_careother h_careover h_gap h_plug h_snaps h_again h_careown h_rules h_choice h_plan h_down h_ready h_stores",
    "round_test.py": "r_dates r_good r_wrong r_choose r_forecast r_busy r_mail r_through r_rest r_approve r_other_work r_name r_older r_need",
    "follow_test.py": "f_notice f_silent f_restored f_catchup f_round f_late f_ahead",
    "appsrun_test.py": "p_good p_twice p_back p_lost p_backup p_rest p_lend p_ways p_domain",
    "works_test.py": "k_rules k_agent k_look k_back k_wait k_win k_rest",
    "apps_test.py": "a1 a2 a3 a4 a5 a6",
    "wider_test.py": "w_ext w_ext2 w_own w_door w_wake w_fw w_sys w_off w_plan w_later w_up w_ubuntu",
    "api_test.py": "keys maker look do limits notify leaks",
    "steady_test.py": "z_power z_reboot z_undo z_killed z_round z_hosts z_follow z_keys z_mail z_language z_secret",
    "sturdy_test.py": "u_error u_force u_hangup u_start u_slow u_sleep u_screen u_view u_small u_agent u_web u_mail u_hosts u_monitor u_waves u_haos u_windows u_rescue",
    "promises_test.py": "b_report b_at_once b_round b_wave b_end b_test b_cmk b_mail b_cli b_hold b_pair b_many",
    "many_test.py": "m_nights m_size m_past",
    "doubt_test.py": "d_users d_start d_snap d_members d_lock d_backups d_pair",
    "core_test.py": "c_pause c_settings c_alone c_backup c_lost c_refused c_killed c_lock c_damaged c_other c_older c_untested c_cut c_half c_round c_seen c_number c_remove",
}


# Seconds on a laptop, only for the slow ones: that way every part takes about as long
SLOW = {"agent_test.py": 120, "queue_test.py": 104, "cluster_test.py s_haos": 92, "cluster_test.py s_settings": 68, "win_test.py": 64, "web_test.py": 62,
        "cluster_test.py s_parallel": 61, "cluster_test.py s_options": 60, "cluster_test.py s_reboot": 54, "cluster_test.py s_hang": 51, "api_test.py do": 48, "many_test.py m_nights": 65}


def share(todo, part):
    """The groups of one part: the longest first, each time to the part that has the least."""
    mine, of = map(int, part.split("/"))
    parts = [[0, i, []] for i in range(of)]
    for g in sorted(todo, key=lambda g: (-SLOW.get(g, 30), g)):
        least = min(parts, key=lambda p: p[:2])
        least[0] += SLOW.get(g, 30)
        least[2].append(g)
    return parts[mine - 1][2]


def groups():
    for name, known in SPLIT.items():       # a group that is not in the list would never run, and nobody would notice
        text = open(os.path.join(HERE, name)).read()
        head = known.split()[0]
        if re.fullmatch(r"[a-z]_\w+", head) and (gone := set(re.findall(rf"(?m)^def ({head[:2]}\w+)\(", text)) ^ set(known.split())):
            sys.exit(f"{name}: these groups differ from the list in run.py: {' '.join(sorted(gone))}")
    for name in sorted(os.listdir(HERE)):
        if name in SPLIT:
            yield from (f"{name} {g}" for g in SPLIT[name].split())
        elif name.endswith("_test.py") or name in ("page_test.js", "ps_check.py"):
            yield name


# GitHub runs everything as a service, and then Nightshift thinks the planning started it
CLEAN = {k: v for k, v in os.environ.items() if k not in ("INVOCATION_ID", "JOURNAL_STREAM", "PVU_BY")}
CLEAN["PVU_KEV"] = "http://127.0.0.1:1/kev"      # no test may ask CISA something; without that answer nobody else is asked either


def run(group):
    begin = time.time()
    tool = ["node"] if ".js" in group else [sys.executable, "-B"]
    name, *rest = group.split()
    try:
        p = subprocess.run([*tool, os.path.join(HERE, name), *rest], capture_output=True, text=True, timeout=1500, env=dict(CLEAN, PVU_LANG="nl"),
                           cwd=os.path.dirname(os.path.dirname(HERE)), stdin=subprocess.DEVNULL)
        out, bad = p.stdout + p.stderr, p.returncode != 0
    except subprocess.TimeoutExpired:
        out, bad = "timed out after 25 minutes", True
    count = re.findall(r"(\d+) passed,? (\d+) failed", out)
    bad = bad or not count or count[-1][1] != "0"
    print(f"{'FAIL' if bad else 'ok  '} {group:34} {count[-1][0] + ' checks' if count else '':12} {time.time() - begin:5.0f}s", flush=True)
    return group, bad, out


def main():
    words, todo, part = sys.argv[1:], list(groups()), ""
    if "--part" in words:
        at = words.index("--part")
        part = words[at + 1]
        del words[at:at + 2]
    if gone := [w for w in words if not any(w in g for g in todo)]:       # a group that got another name would otherwise never run again, and all would seem well
        sys.exit(f"no group with this in its name: {' '.join(gone)}")
    if words:
        todo = [g for g in todo if any(w in g for w in words)]
    if "migrate_test.py" in todo and not os.path.exists(os.path.join(HERE, OLD)):
        print(f"skip {'migrate_test.py':34} needs {OLD}, which is not in the repository")
        todo.remove("migrate_test.py")
    if "PWSH" not in os.environ:
        for g in [g for g in todo if g in PWSH]:
            print(f"skip {g:34} needs PowerShell (set PWSH)")
        todo = [g for g in todo if g not in PWSH]
    if part:
        todo = share(todo, part)
    with ThreadPoolExecutor(int(os.environ.get("JOBS") or min(4, os.cpu_count() or 2))) as pool:
        done = list(pool.map(run, todo))
    failed = [x for x in done if x[1]]
    for group, _, out in failed:
        lines = out.splitlines()
        wrong = [i for i, x in enumerate(lines) if x.startswith("  FAIL")]
        print(f"\n===== {group}")
        print(*(x[:1500] for i, x in enumerate(lines) if any(0 <= i - w < 25 for w in wrong) or i >= len(lines) - 30), sep="\n")
    print(f"\n{len(done) - len(failed)} groups passed, {len(failed)} failed")
    return bool(failed)


sys.exit(main())
