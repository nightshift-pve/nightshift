# ------------------------------------------------------------------ commands
def agent_source():
    return AGENT_SH.lstrip("\n")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message)


def parser(cmd):
    return Parser(prog=f"nightshift {cmd}", add_help=False, allow_abbrev=False)


def add_sort(p):
    p.add_argument("--sort")
    p.add_argument("--reverse", action="store_true")


def sorting(a, choice=SORTS):
    col = a.sort.lower() if a.sort else None
    col = {"name": "naam", "type": "soort", "note": "opmerking", "reachable": "bereikbaar"}.get(col, col)
    if col and col not in choice:
        raise Usage(f"sorteren op '{a.sort}' kan niet, kies uit: {', '.join(T(x) for x in choice)}")
    return col, a.reverse


def run_parser(mode):
    p = parser(mode)
    p.add_argument("targets", nargs="*")
    p.add_argument("--not", dest="no", nargs="+", action="extend", default=[])
    p.add_argument("--parallel", type=int)
    p.add_argument("--max-failures", type=int)
    p.add_argument("--until")
    p.add_argument("--plain", action="store_true")
    add_sort(p)
    if mode == "agent":
        p.add_argument("--restart", action="store_true")
        return p
    if mode == "upgrade":
        return p
    if mode == "reboot":
        p.add_argument("--always", action="store_true")
        p.add_argument("--also", nargs="+", action="extend", default=[])
        return p
    p.add_argument("--snapshot", action="store_true", default=None)
    p.add_argument("--backup", dest="backup_first", action="store_true", default=None)
    p.add_argument("--backup-always", action="store_true")
    p.add_argument("--start-stopped", action="store_true", default=None)
    if mode == "remove":
        p.add_argument("--containers", nargs="+", action="extend", default=[])
        return p
    if mode != "repair":        # repair always does everything, and nothing else
        p.add_argument("--security-only", dest="security", action="store_true")
        p.add_argument("--extras")
        p.add_argument("--remove")
    p.add_argument("--on")
    p.add_argument("--off")
    p.add_argument("--backup-max-age")
    p.add_argument("--with-backup", action="store_true")
    p.add_argument("--no-safety-net")
    p.add_argument("--reboot", action="store_true")
    if mode == "run":
        p.add_argument("--preview", action="store_true")
        p.add_argument("--rest-now", action="store_true")
    p.add_argument("--auto-rollback", action="store_true", default=None)
    p.add_argument("--no-autoremove", action="store_true")
    p.add_argument("--windows-source")
    return p


def stays_put(by, rest):
    """What starts by itself does nothing while the cluster rests, nor does a wave while the round is paused: then what to say about it."""
    if rest and by_itself(by):
        return Said(T(f"Rustperiode {rest[0]}..{rest[1]}: er is niets gedaan.") + (f" {T('Reden')}: {rest[2]}" if rest[2] else ""))
    return "De patchronde is gepauzeerd: er is niets gedaan." if os.environ.get("PVU_ROUND") and round_state()["paused"] else ""


def cmd_run(mode, argv, proof=False):
    """proof: only check whether the command is valid."""
    a = run_parser(mode).parse_intermixed_args(argv)
    what = a.targets.pop(0).lower() if mode == "remove" and a.targets else ""
    by = os.environ.get("PVU_BY") or ("planning" if os.environ.get("INVOCATION_ID") and not sys.stdin.isatty() else "CLI")
    if mode == "remove" and not what:
        known_software("", True)
    if what:
        a.remove = what
    if not a.targets and a.no:
        groups = {"all", "linux", "windows", "onbekend", "unknown", "lxc", "vm", "external", "host"}
        if mode != "reboot" or getattr(a, "always", False) or (len(a.no) > 1 and any(
                x.lower() in groups or x.lower().startswith(("node:", "tag:", "host:")) or re.search(r"[*?\[]", x) for x in a.no)):
            raise Usage("alles achter --not wordt uitgesloten, er is niets gedaan. Zet het doel ervoor, bijvoorbeeld: "
                        f"nightshift {mode} {(what + ' ') if what else ''}all --not 105 106")
        a.targets = ["all"]
    also = [x for part in getattr(a, "also", []) for x in part.split(",") if x]
    if mode == "upgrade":       # never by accident, never at night
        if by == "planning":
            raise Usage("een nieuwe hoofdversie gaat niet via de planning, alleen met de hand")
        if not a.targets or any(not re.fullmatch(r"[\w.-]+", x) or x.lower() in ("all", "linux", "windows", "onbekend", "unknown", "lxc", "vm", "external", "host") for x in a.targets):
            raise Usage("noem de machines zelf, bijvoorbeeld: nightshift upgrade 103 webserver")
    if not a.targets and not also:
        does = f"{mode} {what}" if what else mode
        raise Usage(f"geen doel opgegeven, er is niets gedaan. Bijvoorbeeld: nightshift {does} 103, "
                    f"nightshift {does} lxc of nightshift {does} all")
    if getattr(a, "remove", None):
        known_software(a.remove, by == "CLI")
    order = sorting(a)
    if by_itself(by):
        PATIENCE["most"] = 120      # nobody is there to start it again
    cfg = load_config()
    stood = dict(cfg)
    forced = cfg["forced"] = {}
    cfg["max_exact"] = getattr(a, "max_failures", None) is not None
    for k in ("parallel", "max_failures", "backup_max_age", "no_safety_net", "start_stopped", "auto_rollback",
              "windows_source", "snapshot", "backup_first"):
        if getattr(a, k, None) is not None:
            cfg["check_stopped" if k == "start_stopped" and mode == "check" else k] = getattr(a, k)
    if a.parallel is not None:
        cfg["parallel_check"] = a.parallel
    elif mode == "upgrade":         # a whole new system: one machine at a time, unless someone asks for more
        cfg["parallel"] = 1
    if a.until and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", a.until):
        raise Usage("geef de eindtijd als 05:00")
    if getattr(a, "backup_always", False):
        cfg["backup_first"] = cfg["backup_always"] = True
    cfg["until"] = a.until
    cfg["restart_now"] = getattr(a, "restart", False)
    cfg["always"], cfg["with_backup"] = getattr(a, "always", False), getattr(a, "with_backup", False)
    if getattr(a, "reboot", False):
        cfg["reboot"] = "if-needed"
    if getattr(a, "rest_now", False):
        cfg["test_days"] = 0
    if getattr(a, "no_autoremove", False):
        forced["autoremove"] = False
    for value, names in ((True, getattr(a, "on", None)), (False, getattr(a, "off", None))):
        for x in (names or "").lower().replace("-", "_").split(","):
            if x and x not in SWITCHES:
                raise Usage(f"onbekende schakelaar '{x}', kies uit: {', '.join(SWITCHES)}")
            if x:
                forced[x] = value
    if getattr(a, "security", False):
        forced["security_only"] = True
    for k, every in (("extras", EXTRAS), ("remove", cfg["remove"])):
        if getattr(a, k, None) is not None:
            names = [x for x in getattr(a, k).lower().split(",") if x]
            cfg[k] = list(dict.fromkeys([*every, *(x for x in names if x != "all")])) if "all" in names else [] if names == ["none"] else names
            if k == "extras":
                forced[k] = cfg[k]
            if k == "remove":
                if "all" in names and not every and by != "planning":
                    raise Usage("er is nog geen software gekozen om te verwijderen. Kies die op de pagina Software, "
                                "of noem hem: nightshift remove zabbix-agent all")
                forced[k] = cfg[k] = list(dict.fromkeys(soft_id(x) for x in cfg[k]))
                if CONTAINERS in cfg[k] and (mode != "remove" or len(cfg[k]) > 1):
                    raise Usage(f"{CONTAINERS} gaat alleen los, bijvoorbeeld: nightshift remove {CONTAINERS} all")
                if any(x in cfg["ensure"] for x in cfg[k]):
                    forced["ensure"] = [x for x in cfg["ensure"] if x not in cfg[k]]
    only = [x for x in os.environ.get("PVU_ONLY", "").split(",") if x]     # catching up: same command, only for these machines
    if only:
        a.targets, also = only, []
    chosen = {}
    for x in getattr(a, "containers", []):
        m = re.fullmatch(r"(\d{1,9}):([A-Za-z0-9][\w.-]{0,127})", x)
        if not m or cfg["remove"] != [CONTAINERS]:
            raise Usage(f"geef containers als nummer:naam, bijvoorbeeld: nightshift remove {CONTAINERS} 101 --containers 101:oude-web")
        chosen.setdefault(m[1], []).append(m[2])
    cfg["containers"] = chosen
    cfg.update(forced)
    check_config(cfg)
    if proof:
        Cluster(cfg).select([*a.targets, *also], [x for part in a.no for x in part.split(",") if x])
        return 0
    now = mode != "check" and paused(cfg)
    if mode != "check" and (why := stays_put(by, now)):
        print(why)
        return 0
    if now:
        print(Said(f"{rest_line(now)} {T('Dit is met de hand gestart en gaat gewoon door.')}"))
    if odd := odd_line():
        print(f"Let op: {odd}", flush=True)
    cfg["odd"] = odd_machines()
    no = [x for part in a.no for x in part.split(",") if x]
    cluster = Cluster(cfg)
    if by == "planning":
        say = lambda text: print(f"Let op: {text}", flush=True)
        a.targets, no, also = cluster.known(a.targets, say), (cluster.known if mode == "check" else cluster.excluded)(no, say), cluster.known(also, say)
        if not a.targets and not also:
            raise Usage("geen van de machines in dit schema bestaat nog")
    jobs = cluster.select([*a.targets, *also], no)
    cfg["also"] = [t.key for t in cluster.select(also, no)]
    if mode == "upgrade" and any(t.kind == "host" for t in jobs):
        raise Usage("dit gaat niet bij Proxmox-hosts")
    if mode == "agent":
        jobs = [t for t in jobs if t.kind == "vm"]
        a.targets = [t.key for t in jobs]
    if chosen and (odd := list({t.key for t in jobs} ^ set(chosen))):
        raise Usage(f"--containers past niet bij de gekozen machines: {', '.join(sorted(odd))}")
    if not jobs:
        print("Niets geselecteerd (alles uitgesloten, of geen enkele machine past bij dit doel).")
        return 0
    if mode == "reboot" and any(t.kind == "host" for t in jobs):
        raise Usage("Proxmox-hosts herstart je met: nightshift hosts restart")
    if getattr(a, "preview", False):
        ends = cfg["until"] and next(x for x in (time.mktime((*time.localtime()[:2], time.localtime().tm_mday + d, *map(int, cfg["until"].split(":")), 0, 0, 0, -1)) for d in (0, 1)) if x > time.time())
        named = {t.key for t in jobs if {t.key.lower(), t.name.lower()} & {x.lower() for x in [*a.targets, *also]}}
        late = wait_for_test(cfg, jobs, cluster.guests, named)
        return print_forecast(cfg, {t.key for t in jobs} - late, cfg["reboot"] == "if-needed", ends, sorted(t.name for t in jobs if t.key in late))
    # Fixed before any waiting: otherwise an end time that has passed meanwhile suddenly means tomorrow's
    ends = float(os.environ.get("PVU_ENDS") or 0) or (clock_after(cfg["until"], time.time()) if cfg["until"] else None)
    run = new_run()
    d = LOGDIR / run
    # Ctrl+C only counts once the screen is there; otherwise a run that just started loses its lock
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    end = time.time() + (float(os.environ.get("PVU_QUEUE", 4 * 3600)) if by == "planning" or os.environ.get("PVU_ROUND") or os.environ.get("PVU_PATIENT") else 0)
    waited = False
    while True:
        try:
            ClusterLock.acquire(cluster, run=run)
            break
        except Busy:
            if time.time() >= end:
                raise
            if ends and time.time() >= ends:
                raise Usage("de eindtijd ging voorbij terwijl er nog een andere run liep, er is niets gedaan") from None
            waited = True
            time.sleep(min(30, POLL * 15))
            cluster.read_members()
            run = new_run()
            d = LOGDIR / run
    try:
        if waited:      # that can take hours: what somebody changed in the meantime counts, and above all that the cluster has to rest
            fresh = load_config()
            asked = {*forced, *(k for k in stood if getattr(a, k, None) not in (None, False))}        # what was asked for this run stays, also when it was the same as the setting
            cfg.update({k: v for k, v in fresh.items() if v != stood[k] and cfg[k] == stood[k] and k not in asked})
            check_config(cfg)
            if mode != "check" and (why := stays_put(by, paused(fresh))):
                ClusterLock.release(run)
                print(why)
                return 0
        d.mkdir(parents=True, mode=0o700)
        title = " ".join([mode, *([what] if what else []), *a.targets] + (["--also", ",".join(also)] if also else []) + (["--not", ",".join(no)] if no else []))
        (d / "plan.json").write_text(json.dumps(
            {"cfg": cfg, "named": [] if os.environ.get("PVU_GROUP") else [w if w.isdigit() else t.key for w in [*a.targets, *also] for t in jobs
                                   if w.lower() in (t.key.lower(), t.name.lower())], "mode": mode, "targets": a.targets, "not": no, "title": title,
             "argv": argv, "caught": bool(only), "by": by, "ends": ends, "label": os.environ.get("PVU_LABEL"), "round": os.environ.get("PVU_ROUND"), "late": os.environ.get("PVU_LATE"), "task": os.environ.get("PVU_TASK")}))
        with (d / "worker.log").open("w") as log:
            w = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_worker", str(d)],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        ClusterLock.assign(cluster, w.pid, run)
    except BaseException:
        ClusterLock.release(run)
        raise
    # Clean up the child process as soon as it is done, so pid_alive() is right
    threading.Thread(target=w.wait, daemon=True).start()
    rc = view(d, a.plain, w.pid, order)
    if by != "CLI":         # systemd cleans up everything once this is done, even if the message is still on its way
        with contextlib.suppress(subprocess.TimeoutExpired):
            w.wait(timeout=900)
    if by == "planning" and not (read_state(d) or {}).get("done"):
        with contextlib.suppress(OSError):
            if not os.environ.get("PVU_BY"):        # a timer: main() tells it, so cut_off does not say it again. For what the background service started only cut_off does
                (d / "gemeld").touch()
        raise CutOff(f"de run is halverwege gestopt, kijk in {d}/worker.log")
    return rc


def known_backups():
    """What the web interface keeps track of between checks: {machine: [backup, volume, name, looked at]}."""
    try:
        d = json.loads((LOGDIR / "backups.json").read_text())
        return {k: v for k, v in d.items() if isinstance(v, list) and len(v) == 4 and all(isinstance(v[i], (int, float)) for i in (0, 3))}
    except (OSError, ValueError, AttributeError):
        return {}


def cmd_backups(argv):
    """Internal: find the newest backup of every machine, without looking inside the machines."""
    os.nice(10)
    cl, was, out = Cluster(load_config()), known_backups(), {}
    for g in (g for g in cl.guests if g.kind != "ext"):
        old = was.get(g.key)
        if g.template:
            continue
        try:
            if not g.node.online:
                raise Fail("node uit")
            b = cl.backup_of(g, check=False)
            # Whether a backup really belongs to this machine has to be worked out only once per backup
            top, ts = b["volid"] if b else "", b["ctime"] if b else 0
            if b:
                there = {0, *(x["ctime"] for x in cl.backups[g.node.name].get(g.id, []))}
                if old and old[1:3] == [top, g.name] and old[0] in there:
                    ts = old[0]
                else:
                    b = cl.backup_of(g)
                    ts = b["ctime"] if b else 0
            out[g.key] = [ts, top, g.name, round(time.time())]
        except Fail:            # cannot be read now: keep what we already knew
            if old:
                out[g.key] = old
    LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_atomic(LOGDIR / "backups.json", json.dumps(out, ensure_ascii=False))
    write_atomic(LOGDIR / "opslag-weg.json", json.dumps(sorted({s for x in cl.unread.values() for s in x})))
    hosts = {}
    for n in cl.nodes.values():
        try:
            if n.online:
                hosts[n.name] = str(n.api(f"/nodes/{n.name}/version", timeout=60)["version"])[:20]
        except (Fail, KeyError, TypeError):
            pass
    write_atomic(LOGDIR / "hosts.json", json.dumps(hosts))
    return 0


def cmd_worker(argv):
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        w = Worker(argv[0])
    except BaseException:
        ClusterLock.release(Path(argv[0]).name)
        raise
    signal.signal(signal.SIGTERM, lambda *_: (Path(argv[0]) / "stop").touch())
    w.main()
    return 0


def last_run():
    runs = sorted((d for d in LOGDIR.glob("20*-*") if d.is_dir()), reverse=True)
    if not runs:
        raise Usage("er is op deze node nog geen run geweest")
    return runs[0]


def cmd_watch(argv, stop=False):
    plain, order = False, (None, False)
    if stop and argv and argv != ["--force"]:
        raise Usage("stop kent alleen de optie --force")
    if not stop:
        p = parser("watch")
        p.add_argument("--plain", action="store_true")
        add_sort(p)
        a = p.parse_args(argv)
        plain, order = a.plain, sorting(a)
    own = ClusterLock.owner()
    if not own:
        print("Er loopt nu geen run.")
        return 0
    cluster = Cluster(load_config())
    there = cluster.nodes.get(own["node"])
    if stop and argv and own["node"] != cluster.local.name and cluster.quorate and not (there and there.online):
        ClusterLock.release(own["run"])
        print(f"Node {own['node']} is offline, de lock van run {own['run']} is vrijgegeven.\n"
              "Kijk de machines na waar die node mee bezig was.")
        return 0
    if own["node"] != cluster.local.name:
        print(f"De run {own['run']} loopt op node {own['node']}, geef het commando daar.")
        return 1
    d = LOGDIR / own["run"]
    if own["run"] == "hosts":
        raise Usage("de hosts worden herstart, kijk of stop met: nightshift hosts")
    if not (d / "plan.json").exists():
        raise Usage(f"nu loopt '{own['run']}', dat kan niet worden bekeken of gestopt; wacht tot het klaar is")
    if stop and argv:
        return force_stop(cluster, own, d)
    if stop:
        if not ClusterLock.busy(cluster):
            raise Usage("deze run is afgebroken en loopt niet meer. Opruimen kan met: nightshift stop --force")
        (d / "stop").touch()
        print("Er start niets nieuws meer, lopende updates worden afgemaakt.")
        return 0
    return view(d, plain, own["pid"], order)


def force_stop(cluster, own, d):
    """Stops only the script. The agent in a guest runs on its own and finishes its update."""
    if ClusterLock.owner() != own:      # ended by itself just now; the lock may already belong to another run
        raise Usage(f"run {own['run']} is al klaar, er is niets gestopt")
    if ClusterLock.busy(cluster):       # still alive, and really nightshift
        try:
            os.kill(own["pid"], signal.SIGKILL)
        except ProcessLookupError:
            pass
        end = time.time() + 5
        while pid_alive(own["pid"]) and time.time() < end:
            time.sleep(0.1)
    st = read_state(d)
    left = []
    if st and not st["done"]:
        for j in st["jobs"]:
            if j["result"]:
                continue
            if j["start"]:
                left.append(j)
                j.update(result="failed", end=time.time(), stalled=False,
                         msg=f"losgelaten bij '{j['phase']}', loopt in de machine mogelijk nog door")
            else:
                j.update(result="skipped", msg="run geforceerd gestopt")
        st.update(done=True, end=time.time(), stop=st["stop"] or "geforceerd gestopt")
        write_atomic(d / "report.txt", report(st, color=False) + "\n")
        write_atomic(d / "state.json", json.dumps(st))
    ClusterLock.release(own["run"])
    print("Het script is gestopt.")
    on = [j for j in left if j.get("booted")] if st and st["mode"] == "check" else []
    if on:
        print("Alleen voor deze controle aangezet, de volgende run zet ze weer uit:")
        for j in on:
            print(Said(f"  {job_id(j)} {j['name']}"))
    if left and st["mode"] != "check":
        print("Hier was het nog mee bezig. Zet deze machines niet uit en kijk ze straks na:")
        for j in left:
            print(Said(f"  {job_id(j)} {j['name']}: {T(j['phase'])}" + (T(", stond uit en is alleen voor deze run aangezet") if j.get("booted") else "")))
        if any(j["phase"] in ("terugdraaien", "starten", "weer uitzetten", "backup maken", "snapshot maken") for j in left):
            print("Controleer in Proxmox ook of ze aan staan en niet vergrendeld zijn.")
    return 0


def cmd_report(argv):
    p = parser("report")
    p.add_argument("--full", action="store_true")
    p.add_argument("--json", action="store_true")
    add_sort(p)
    a = p.parse_args(argv)
    order, d = sorting(a), last_run()
    d = next((r for r in sorted(LOGDIR.glob("20*-*"), reverse=True) if read_state(r)), d)       # a run that never started does not count
    st = read_state(d)
    if not st:
        raise Usage("het laatste rapport is niet leesbaar")
    if not st["done"] and not running(st):          # turned off or killed halfway: do not pretend it is still going
        for j in st["jobs"]:
            if not j["result"]:
                j.update(**({"result": "failed", "msg": f"afgebroken bij '{j['phase']}'"} if j["start"] else {"result": "skipped", "msg": "run is afgebroken"}), stalled=False)
        st.update(done=True, end=max([j["end"] or j["start"] or 0 for j in st["jobs"]] + [st["start"]]), stop=st["stop"] or "run is afgebroken")
    if a.json:
        print(Said(json.dumps(st, indent=1, ensure_ascii=False)))
        return 0
    if st["done"] and not a.full and sys.stdin.isatty() and colors():
        view(d, order=order)
    else:
        show_report(st, order)
    return 0


def cmd_list(argv):
    p = parser("list")
    p.add_argument("targets", nargs="*")
    p.add_argument("--not", dest="no", nargs="+", action="extend", default=[])
    add_sort(p)
    a = p.parse_intermixed_args(argv)
    col, reverse = sorting(a, LIST_SORTS)
    cl = Cluster(load_config())
    keys = {t.key for w in (a.targets or ["all"]) for t in cl.match(w)}
    keys -= {t.key for part in a.no for w in part.split(",") if w for t in cl.match(w)}
    guests = [g for g in cl.guests if g.key in keys]

    def info(g):
        if not g.node.online:
            return "node offline", None
        if g.kind == "ext":
            return "ja" if g.exec(["true"], timeout=15).rc == 0 else "ssh faalt", None
        if g.status != "running":
            reach = "uit"
        elif g.kind == "lxc":
            reach = "ja"
        elif g.ssh:
            reach = "ja" if g.exec(["true"], timeout=15).rc == 0 else "ssh faalt"
        elif not g.agent_on:
            reach = "agent uit"
        else:
            reach = "ja" if g.node.run(["qm", "guest", "cmd", g.key, "ping"], timeout=15).rc == 0 else "agent stil"
        try:
            b = cl.backup_of(g, check=False)
        except Fail:
            return reach, None
        return reach, b["ctime"] if b else 0

    on = colors()
    print(Said(paint(f"{'ID':<6}{T('NAAM'):<22}{'NODE':<11}{T('SOORT'):<7}{'OS':<10}{'STATUS':<10}{T('BEREIKBAAR'):<13}"
                     f"{'BACKUP':<13}TAGS", "head", on)))
    with ThreadPoolExecutor(8) as ex:
        rows = zip(guests, ex.map(info, guests))        # without sorting: show as soon as it is known
        if col or reverse:
            rows = ordered(list(rows), lambda x: {
                "naam": x[0].name.lower(), "node": x[0].node.name.lower(), "soort": x[0].kind, "os": x[0].os,
                "status": x[0].status, "bereikbaar": x[1][0], "backup": x[1][1],
                "tags": " ".join(x[0].tags) or None}.get(col or "id", x[0].id or 10 ** 9), reverse)
        for g, (reach, ts) in rows:
            b = "-" if g.kind == "ext" else "?" if ts is None else when(ts) if ts else "geen"
            print(Said(f"{g.id or 'ext':<6}{cut(g.name, 21)} {cut(g.node.name, 10)} {g.kind:<7}{T(g.os):<10}{g.status:<10}"
                       + paint(f"{T(reach):<13}", {"ja": "green", "uit": "dim"}.get(reach, "yellow"), on)
                       + paint(f"{T(b):<13}", "red" if b == "geen" else "dim", on) + " ".join(g.tags)))
    for h in (n for n in cl.nodes.values() if not n.online):
        print(f"Let op: node {h.name} is offline")
    return 0


def cmd_rollback(argv):
    p = parser("rollback")
    p.add_argument("guest")
    p.add_argument("--from-backup", action="store_true")
    p.add_argument("--to", metavar="SNAPSHOT")
    p.add_argument("--release", action="store_true")
    p.add_argument("--hold", action="store_true")       # from another node, which restored it
    a = p.parse_intermixed_args(argv)
    if a.from_backup + bool(a.to) + a.release + a.hold > 1:
        raise Usage("kies er één: --from-backup, --to of --release")
    cfg = load_config()
    cl = Cluster(cfg)
    hits = cl.match(a.guest)
    if len(hits) != 1 or hits[0].kind in ("host", "ext") or not (a.guest.isdigit() or hits[0].name.lower() == a.guest.lower()):
        raise Usage("rollback werkt met precies één guest: geef het ID of de naam")
    g = hits[0]
    if a.release:
        here = g.key in held()
        hold_back(lambda d: d.pop(g.key, None))
        there = tell_home(g.key, "--release")
        if not here and not there:
            raise Usage(f"{g.name} wordt niet vastgehouden, de planning neemt hem al mee")
        print(f"{g.name} doet weer mee met de planning.")
        return 0
    if a.hold:
        return 0 if was_restored(cfg, g.key, tell=False) or not cfg["hold_restored"] else 1
    ClusterLock.acquire(cl, run=f"rollback {g.id}")
    signal.signal(signal.SIGHUP, signal.SIG_IGN)        # a closed terminal must not leave the machine off and half restored
    try:
        if g.conf.get("lock"):
            raise Fail(f"guest is vergrendeld ({g.conf['lock']})")
        if why := going_back(g.key, g.conf.get("ostype", ""), g.conf.get("vmgenid", "")):
            print(f"Let op: {T(why)}", flush=True)
            if sys.stdin.isatty() and not os.environ.get("PVU_BY") and input(T("Toch terugzetten? (ja/nee) ")).strip().lower() not in ("ja", "j", "yes", "y"):
                print("Er is niets teruggezet.")
                return 1
        if not a.from_backup:
            snaps = sorted(s for s in g.snaps if snapshot_time(s))
            if a.to:
                if a.to not in snaps:
                    raise Fail(f"snapshot {a.to} bestaat niet meer, er is niets teruggezet")
                snaps = [a.to]
            if not snaps:
                b = cl.backup_of(g)
                raise Fail("geen snapshot van nightshift gevonden." + (
                    f" Wel een backup van {when(b['ctime'])}: nightshift rollback {g.id} --from-backup "
                    "(alles van daarna in deze guest is dan weg)" if b else " Ook geen backup."))
            print(f"{g.id} {g.name}: terug naar {snaps[-1]} ...", flush=True)
            do_rollback(g, snaps[-1])
        else:
            gaps = g.not_in_backup()
            if gaps:
                raise Fail(f"{', '.join(gaps)} zit niet in de backup en zou verloren kunnen gaan. "
                           "Zet deze guest met de hand terug via de Proxmox-interface")
            b = cl.backup_of(g)
            if not b:
                raise Fail("geen bruikbare backup van deze machine gevonden")
            if g.conf.get("protection") == "1":      # Proxmox refuses this, but only after the machine was turned off
                raise Fail("deze machine is in Proxmox beveiligd (protection), er is niets teruggezet. Zet dat eerst uit")
            if not cl.belongs(g, b):
                raise Fail(f"niet na te gaan of {b['volid']} echt van {g.name} is, er is niets teruggezet. "
                           "Zet hem met de hand terug via de Proxmox-interface")
            r = g.node.run(["pvesm", "extractconfig", b["volid"]], timeout=60)
            conf = parse_conf(r.out)[0] if r.rc == 0 else {}
            if not conf:
                raise Fail(f"niet te zien wat er in {b['volid']} zit, er is niets teruggezet: {r.error}")
            left = data_outside(g.kind, conf)
            if gaps := [k for k, _, _ in g.volumes() if k not in conf or k in left]:      # added later, or left out at the time
                raise Fail(f"{', '.join(gaps)} zit niet in de backup en zou verloren kunnen gaan. "
                           "Zet deze guest met de hand terug via de Proxmox-interface")
            was = g.refresh_status()
            print(f"{g.id} {g.name}: backup van {when(b['ctime'])} terugzetten ({b['volid']}), dit kan even duren ...", flush=True)
            if was == "running":
                r = g.node.run([g.tool, "shutdown", g.key, "--timeout", "120", "--forceStop", "1"], timeout=200)
                if r.rc != 0:
                    raise Fail(f"uitzetten mislukt, er is niets teruggezet: {r.error}")
                end = time.time() + 200     # with HA, turning off has only been requested so far
                while g.refresh_status() != "stopped":
                    if time.time() > end:
                        raise Fail("de machine gaat niet uit, er is niets teruggezet")
                    time.sleep(max(POLL, 1))
            if g.kind == "lxc":
                root = next(s for k, s, _ in g.volumes() if k == "rootfs")
                argv = ["pct", "restore", g.key, b["volid"], "--force", "1", "--storage", root,
                        "--unprivileged", g.conf.get("unprivileged", "0")]
            else:
                argv = ["qmrestore", b["volid"], g.key, "--force", "1"]
            had = g.conf.get("vmgenid", "")
            r = g.node.run(argv, timeout=12 * 3600)
            if r.rc != 0:
                raise Fail(f"terugzetten mislukt, {g.name} staat nu uit: {r.error}")
            keep_gen(g, had)
            g.reload()
            for card in stray_cards(g.conf) if g.kind == "vm" else ():      # made while an update went through the host: without its network the VM does not start
                g.node.run(["qm", "set", g.key, "--delete", card], timeout=120)
            if was == "running":
                r = g.node.run([g.tool, "start", g.key], timeout=300)
                if r.rc != 0:
                    raise Fail(f"teruggezet, maar starten mislukt: {r.error}")
        try:        # what was known about this machine before is no longer right
            LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            write_atomic(LOGDIR / "teruggezet.json", json.dumps({**rolled(), g.key: time.time()}))
        except OSError:
            pass
        if was_restored(cfg, g.key):
            print(f"De planning slaat {g.name} over tot je hem vrijgeeft: nightshift rollback {g.id} --release")
        elif cfg["hold_restored"]:
            print(f"Let op: {not_held(g.name)}")
        print("Klaar.")
        return 0
    finally:
        ClusterLock.release(f"rollback {g.id}")


def cmd_cleanup(argv):
    p = parser("cleanup")
    p.add_argument("--all", action="store_true")
    a = p.parse_args(argv)
    cfg = load_config()
    cl = Cluster(cfg)
    ClusterLock.acquire(cl, run="cleanup")
    try:
        prune_snapshots(cl, 0 if a.all else duration(cfg["snapshot_keep"]), print)
        prune_logs(duration(cfg["log_keep"]))
    finally:
        ClusterLock.release("cleanup")
    print("Opgeruimd.")
    return 0


def known_software(text, strict):
    """With remove: an unknown name is a typo or a forgotten command, so do nothing then.
    In a schedule it is fine, because it may already be gone everywhere there."""
    names = [soft_id(x) for x in text.split(",") if x]
    if {LEFTOVERS, CONTAINERS} & set(names) and not (names := [x for x in names if x not in (LEFTOVERS, CONTAINERS)]):
        return
    if not names:
        raise Usage("geef eerst wat weg moet en dan waar, bijvoorbeeld: nightshift remove zabbix-agent all")
    if names in (["all"], ["none"]) or not strict:
        return
    check_names("remove", names)
    seen = soft_seen()
    if not seen:
        raise Usage("er is nog geen lijst met software. Doe eerst een controle: nightshift check all")
    have = set(soft_table(seen))
    for x in names:
        if not any(soft_away(i, [x]) for i in have):
            near = difflib.get_close_matches(x, sorted(have), 3)
            raise Usage(f"'{x}' is op geen enkele machine gezien" + (f", bedoel je {' of '.join(near)}?" if near else ".")
                        + " Geef eerst wat weg moet en dan waar: nightshift remove zabbix-agent all")


def cmd_software(argv):
    p = parser("software")
    p.add_argument("zoek", nargs="?", default="")
    p.add_argument("--all", action="store_true")
    a = p.parse_args(argv)
    cfg, inv, word = load_config(), soft_seen(), a.zoek.lower().rstrip("*")
    if not inv:
        print("Nog geen lijst met software. Die komt vanzelf bij: nightshift check all")
        return 0
    names = {g.key: g.name for g in Cluster(cfg).guests}
    rows = {i: x for i, x in soft_table(inv, names).items()
            if (word in i or any(word in n.lower() for n in x["as"])) and (word or a.all or x["own"])}
    marks = {"remove": "verwijderen", "hold": "vastgezet", "ensure": "overal"}
    wide = min(44, max([len(i) for i in rows] + [8]))
    if rows:
        print(Said(f"{'Software':<{wide}}  {T('Op'):>4}  Machines"))
    for i, x in sorted(rows.items(), key=lambda r: (-len(r[1]["on"]), r[0])):
        where = sorted(names[k] for k in x["on"])
        tail = ", ".join(where[:4]) + (T(f" en {len(where) - 4} meer") if len(where) > 4 else "")
        mark = "".join(f"  [{T(t)}]" for k, t in marks.items() if soft_match(i, cfg[k]))
        print(Said(f"{cut(i, wide)}  {len(where):>4}  {tail}{mark}"))
    print("Niets gevonden." if not rows else "" if word or a.all else "\nAlleen wat iemand zelf heeft geïnstalleerd; alles zien: nightshift software --all")
    return 0


def cmd_config(argv):
    cfg = load_config()
    if odd := odd_line():
        print(f"# Let op: {odd}")
    print("# Actieve instellingen. Aanpassen kan in (tweede gaat voor):")
    for f in config_files():
        print(f"#   {f}{'' if f.exists() else '  (bestaat niet)'}")
    for k, v in sorted(cfg.items(), key=lambda x: isinstance(x[1], dict)):      # tables last, otherwise the rest would belong to them
        if k == "ssh":
            print("[ssh]   # VM's zonder guest agent, bijv. \"120\" = \"root@10.0.0.5\"")
            for vm, dest in v.items():
                print(Said(f"{json.dumps(vm)} = {json.dumps(dest)}"))
        elif k == "checkmk":
            print("[checkmk]")
            for x, text in CMK_TEXT.items():
                print(f"{x + ' = ' + json.dumps({**CMK, **v}[x]):<34} # {T(text)}")
            print("[checkmk.names]   # uitzonderingen op nummer, bijv. \"112\" = \"web02.klant.nl\"")
            for x, name in v.get("names", {}).items():
                print(Said(f"{json.dumps(x)} = {json.dumps(name)}"))
        elif k == "mail":
            print("[mail]")
            for x, text in MAIL_TEXT.items():
                print(f"{x + ' = ' + json.dumps({**MAIL, **v}[x]):<34} # {T(text)}")
        elif k in ("external", "round"):
            print(f"[{k}]   # {T(SETTINGS[k])}")
            for x, y in v.items():
                print(Said(f"{x if k == 'round' else json.dumps(x)} = {json.dumps(y)}"))
        elif k == "machines":
            for vm, d in v.items():
                print(f"[machines.{vm if vm.isdigit() else json.dumps(vm)}]   # afwijkingen voor deze machine")
                for x, y in d.items():
                    print(Said(f"{x} = {json.dumps(y)}"))
        else:
            print(Said(f"{k + ' = ' + json.dumps(v):<34} # {T(SETTINGS[k])}"))
    return 0


def color_help(text):
    """Colours the help: headings, commands and options, and default values."""
    out = []
    for line in text.split("\n"):
        rest = line.lstrip()
        pad = line[:len(line) - len(rest)]
        if rest and not pad:
            head, _, tail = rest.partition(" (")
            line = paint(head, "head") + (paint(f" ({tail}", "dim") if tail else "")
        elif len(pad) == 1:
            line = pad + paint(rest, "bold")
        elif rest.startswith("- "):
            line = pad + paint("•", "dim") + rest[1:]
        elif rest and len(pad) < 10:
            at = next((c for c in ((44,) if rest.startswith("nightshift ") else (27, 23, 33))
                       if line[c - 2:c] == "  " and line[c:c + 1].strip()), len(line))
            line = paint(line[:at], "green") + line[at:]
        out.append(re.sub(r"\[(?:standaard|default): [^]]*\]", lambda x: paint(x[0], "dim"), line))
    return "\n".join(out)


def show_help(topic=None, short=False):
    if topic and topic not in HELP_FOR:
        raise Usage(f"geen hulp over '{topic}', kies uit: {', '.join(x for x in HELP_FOR if x != 'ronde')}")
    parts = HELP_FOR[topic] if topic else SHORT_HELP if short else HELP
    settings = "".join(f"  {k:<20} {json.dumps(DEFAULTS[k]):<11} {T(text)}\n" for k, text in SETTINGS.items())
    text = "\n".join((HELP if Lang.get() == "nl" else HELP_EN)[x].format(log=LOGDIR, cfg=str(config_files()[0]), local=str(config_files()[1]),
                                    settings=settings) for x in parts)
    if short:
        text += T("\nMEER HULP\n  nightshift help                           alles, met alle opties en instellingen\n"
                 "  nightshift help run                       één onderwerp: run, reboot, remove, list,\n"
                 f"{'':44}install, web, checkmk, timer, config, tags\n")
    on = colors()
    print(paint(f"Nightshift {VERSION}", "bold", on) + T(" - werkt je hele Proxmox-cluster bij vanaf één node")
          + T(f"\nIn plaats van 'nightshift' mag je ook {' of '.join(repr(n) for n in SHORTS if short_ours(n))} typen" if any(map(short_ours, SHORTS)) else "") + "\n")
    print(Said(color_help(text) if on else text), end="")
    return 0
