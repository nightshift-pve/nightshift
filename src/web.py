# ------------------------------------------------------------------ overview from earlier runs
# Web interface and Checkmk only read /etc/pve and the runs on this node. They ask nothing of the machines themselves.
RUN_ID = re.compile(r"20\d{6}-\d{6}")


def os_of(kind, ost):
    if kind == "lxc" or ost in ("l24", "l26"):
        return "linux"
    return "windows" if ost.startswith(("win", "wxp", "w2k", "wvista")) else "onbekend"


def recognised():
    """{vmid: [os, ostype]}: what a check found to be really running. In Proxmox it is often set to Other, or wrong."""
    try:
        d = json.loads((LOGDIR / "herkend.json").read_text())
        return {k: v for k, v in d.items() if isinstance(v, list) and len(v) == 2 and v[0] in ("linux", "windows")}
    except (OSError, ValueError, AttributeError):
        return {}


def real_os(kind, key, ost, seen):
    """If the type in Proxmox was changed since then, it may be another machine and the recognition does not count."""
    got = seen.get(key) if kind == "vm" else None
    return got[0] if got and got[1] == ost else os_of(kind, ost)


def short_os(text):
    """Debian GNU/Linux 12 (bookworm) becomes Debian 12, Microsoft Windows Server 2022 Standard becomes Server 2022."""
    t = " ".join(re.sub(r"\(.*?\)|GNU/Linux|\bLinux(?= v?\d)|\bMicrosoft\b|\bLTS\b|[^\w .+/-]", " ", str(text or "")).split())
    m = re.search(r"Windows (Server )?(\d[\d.]*( R2)?)", t)
    if m:
        return ("Server " if m[1] else "Windows ") + m[2]
    return re.sub(r"\bv?(\d+(?:\.\d+)?)[\w.-]*", r"\1", t, count=1)[:32].strip()


def guess_os(g):
    """Never looked inside the machine yet: then what Proxmox knows about it."""
    if g["kind"] == "lxc" and g.get("ost") not in (None, "", "unmanaged"):
        return cap(g["ost"])
    return {"windows": "Windows", "linux": "Linux"}.get(g["os"], "")


def cluster_node():
    """Name of this node, without reading anything else."""
    try:
        return json.loads((ETC_PVE / ".members").read_text())["nodename"]
    except (OSError, ValueError, KeyError, TypeError):
        return socket.gethostname().split(".")[0]


def cap(text):
    return text[:1].upper() + text[1:]


def cluster_name():
    """Name of the cluster; for a single node the name of that node."""
    try:
        d = json.loads((ETC_PVE / ".members").read_text())
        return str((d.get("cluster") or {}).get("name") or d["nodename"])[:64]
    except (OSError, ValueError, KeyError, AttributeError):
        return socket.gethostname().split(".")[0]


def host_load():
    """{node: load} as Proxmox itself shares it in the cluster every few seconds; costs no command at all."""
    try:
        lines = (ETC_PVE / ".rrd").read_text(errors="replace").splitlines()
    except OSError:
        lines = []
    try:
        versions = json.loads((LOGDIR / "hosts.json").read_text())
    except (OSError, ValueError):
        versions = {}
    out = {k: {"v": v} for k, v in versions.items() if isinstance(v, str)} if isinstance(versions, dict) else {}
    for line in lines:
        key, *d = line.split(":")
        m = re.fullmatch(r"(?:rrd/)?pve(?:2-node|-node-[\d.]+)/([\w.-]+)", key)
        try:        # uptime, subscription, time, load, cores, cpu, wait, memory, used, swap, used, disk, used
            up, at, cpu, mem, used, disk, full = (float(d[i]) for i in (0, 2, 5, 7, 8, 11, 12))
            if m and abs(time.time() - at) < 300 and mem > 0 and disk > 0:
                pct = [min(100, max(0, round(x))) for x in (100 * cpu, 100 * used / mem, 100 * full / disk)]
                out.setdefault(m[1], {}).update(up=round(up), cpu=pct[0], mem=pct[1], disk=pct[2])
        except (ValueError, IndexError, OverflowError):
            continue
    return out


def outsiders():
    """{name: address} of the machines outside Proxmox. A mistake in the settings is reported elsewhere, the list just goes on without them."""
    out = {}
    for path in config_files():
        with contextlib.suppress(OSError, ValueError):
            d = toml(path.read_text()).get("external")
            out.update({k: v for k, v in d.items() if outside(v)} if isinstance(d, dict) else {})
    return out


CONF_SEEN = {}


def guest_conf(path):
    """What the inventory needs from the file of a guest. Every open page asks for all of them every few seconds, so a file is only read again when it changed."""
    now, s = time.time(), path.stat()
    stamp = (s.st_mtime_ns, s.st_size, s.st_ino)
    old = CONF_SEEN.get(path)
    if old and old[0] == stamp:
        return old[1]
    text = path.read_text(errors="replace")
    conf, snaps = parse_conf(text)
    mine = sorted((x for x in snaps if snapshot_time(x)), reverse=True)
    out = {"template": conf.get("template") == "1", "name": conf.get("hostname") or conf.get("name") or path.stem, "ost": conf.get("ostype", ""),
           "gen": conf.get("vmgenid", ""), "marks": conf_marks(conf), "onboot": conf.get("onboot") == "1", "snap": mine[0] if mine else None, "snaps": mine, "times": snap_times(text),
           "rawtags": [t for t in re.split(r"[;, ]+", conf.get("tags", "")) if t]}
    if len(CONF_SEEN) > 20000:
        CONF_SEEN.clear()
    if now - s.st_mtime > 5:        # /etc/pve counts in whole seconds: what was written just now may be written again without looking different
        CONF_SEEN[path] = (stamp, out)
    return out


def inventory():
    """All guests and nodes according to /etc/pve, without templates."""
    try:
        members = json.loads((ETC_PVE / ".members").read_text())
    except (OSError, ValueError):       # pve-cluster is just restarting: better nothing for a moment than an empty cluster
        raise Fail(f"de configuratie van Proxmox ({ETC_PVE}) is nu niet te lezen, probeer het zo nog eens") from None
    me, seen = members.get("nodename") or socket.gethostname().split(".")[0], recognised()
    nodes = members.get("nodelist") or {me: {"online": 1}}
    out = [{"key": f"host:{n}", "id": None, "name": n, "node": n, "kind": "host", "os": "host", "tags": [],
            "online": bool(d.get("online")) or n == me, "ip": d.get("ip", "")} for n, d in sorted(nodes.items())]
    copies = hidden_copies()
    for sub, kind in (("lxc", "lxc"), ("qemu-server", "vm")):
        for path in (ETC_PVE / "nodes").glob(f"*/{sub}/*.conf"):
            if not path.stem.isdigit() or int(path.stem) in copies or path.parts[-3] not in nodes and path.parts[-3] != me:      # left behind by a node that was removed
                continue
            try:
                c = guest_conf(path)
            except OSError:         # just migrated or removed
                continue
            if c["template"]:
                continue
            out.append({"key": path.stem, "id": int(path.stem), "kind": kind, "node": path.parts[-3], "name": c["name"],
                        "os": real_os(kind, path.stem, c["ost"], seen), "ost": c["ost"], "gen": c["gen"], "marks": c["marks"], "onboot": c["onboot"], "snap": c["snap"],
                        "snaps": [*c["snaps"]], "times": {**c["times"]}, "rawtags": [*c["rawtags"]], "tags": [t.lower() for t in c["rawtags"]]})
    for name, text in outsiders().items():
        tags = outside(text)[3]
        out.append({"key": f"ext:{name}", "id": None, "kind": "ext", "node": "", "name": name, "os": "linux", "ost": "", "snap": None, "snaps": [], "times": {}, "rawtags": tags, "tags": tags})
    Lang.names = frozenset(g["name"] for g in out)
    return me, sorted(out, key=lambda g: (g["kind"] == "host", g["kind"] == "ext", g["id"] or 0, g["name"]))


JOB_OLD = {"kind": "", "node": "", "pct": None, "result": None, "msg": "", "net": "", "warnings": [], "updated": 0,
           "reboot": False, "agents": [], "docker": None, "sec": None, "later": 0, "left": None, "removed": [], "upremoved": [], "autoremoved": 0, "stalled": False,
           "start": None, "end": None, "phase": "", "sys": "", "down": 0, "hold": ""}
RUN_OLD = {"mode": "check", "title": "", "start": 0, "end": None, "done": True, "stop": None, "pid": 0, "jobs": []}


def filled(st):
    """Logs of an older version sometimes lack fields."""
    st = {**RUN_OLD, **st}
    st["jobs"] = [{"name": j["key"], **JOB_OLD, **j} for j in st["jobs"]]
    if st["done"]:
        st["end"] = st["end"] or st["start"]
    return st


def group_of(j, mode):
    if not j["result"]:
        return "wait"
    if j["result"] == "skipped":
        return "no"
    if j["result"] in ("failed", "unhealthy", "rolledback"):
        return "bad"
    return "up" if pending(j, mode) else "re" if j["reboot"] else "ok"


class Runs:
    """Reads state.json of all runs, and only again when something has changed."""
    FULL = 15000        # this many machine rows stay in memory, and as many of checks; of older runs only the counts

    def __init__(self):
        self.seen, self.lock, self.past = {}, threading.Lock(), {}

    @staticmethod
    def read(d):
        st = filled(read_state(d))
        st["run"], st["n"], st["light"] = d.name, {}, False
        for j in st["jobs"]:
            g = group_of(j, st["mode"])
            st["n"][g] = st["n"].get(g, 0) + 1
        return st

    def forget(self, st):
        """Leaves out the machines of an older run. What stays is since when a machine is not up to date: that is about months, and those no longer fit."""
        for j in st["jobs"]:
            if t := look_time(st, j):
                cur, first = self.past.get(j["key"], (None, t))
                self.past[j["key"]] = max(cur or 0, t) if current(st, j) else cur, min(first, t)
        return {**st, "jobs": [], "light": True, "past": self.past}

    def all(self, most=None):
        """Newest first. With 'most' only so many, without reading the years before."""
        with self.lock:
            now, room = {}, {True: self.FULL, False: self.FULL}      # the nightly checks never push out what the updates did
            for d in sorted(LOGDIR.glob("20*-*"), reverse=True):
                if not RUN_ID.fullmatch(d.name):
                    continue
                try:
                    stamp = (d / "state.json").stat().st_mtime_ns
                except OSError:
                    continue
                old = self.seen.get(d.name)
                try:
                    st = old[1] if old and old[0] == stamp else self.read(d)
                except (TypeError, KeyError, AttributeError):       # half written or unreadable
                    continue
                check = st["mode"] == "check"
                room[check] -= len(st["jobs"])
                if room[check] < 0 and st["done"] and not st["light"]:
                    st = self.forget(st)
                now[d.name] = (stamp, st)
                if len(now) == most:
                    break
            self.seen = now
            return [now[k][1] for k in sorted(now, reverse=True)]


def running(st):
    if st["done"] or not st["pid"] or not pid_alive(st["pid"]):
        return False
    try:        # after a reboot another program may have this number, and so may another nightshift
        if st.get("born") and born_here(st["pid"]) not in ("", st["born"]):
            return False
        cmd = Path(f"/proc/{st['pid']}/cmdline").read_bytes()
        return st.get("run", "").encode() in cmd and bool(re.search(OURS.encode(), cmd))
    except OSError:
        return not Path("/proc/self").exists()


def mode_of(st, j):
    """After setting up the guest agent the machine was looked at right away: that counts as a check. A new major version is an update as well."""
    if st["mode"] == "upgrade" and j["result"] != "skipped":
        return "run"
    return "check" if st["mode"] == "run" and j.get("look") or st["mode"] == "agent" and (j.get("look") or j["result"] == "skipped" and j["msg"].startswith(("guest agent", "staat uit"))) else st["mode"]


def look_time(st, j):
    """When this machine was really looked at, or None."""
    return (j["end"] or st["start"]) if j["result"] and j["result"] != "skipped" and mode_of(st, j) in ("check", "run") else None


def current(st, j):
    """Was it completely up to date then?"""
    return j["result"] in ("ok", "uptodate") and not pending(j, mode_of(st, j)) and not blind(j)


def latest(runs):
    """Per machine what was last known: (check or update, restart needed, backup)."""
    seen = {}
    for st in runs:
        cut = not st["done"] and st["mode"] in ("run", "upgrade") and not running(st)
        for j in st["jobs"]:
            m = seen.setdefault(j["key"], {})
            if cut and j["start"] and not j["result"]:      # killed or no power halfway an update: how it is now is unknown, so not what was seen before that
                j = {**j, "result": "failed", "msg": f"afgebroken bij '{j['phase']}'", "end": j["start"]}
            if j["sys"]:
                m.setdefault("sys", j["sys"])
            if not j["result"]:
                continue
            idle, mode = j["result"] == "skipped", mode_of(st, j)
            if not idle and j["left"] is not None:
                m.setdefault("left", j["left"])
            if t := look_time(st, j):     # when this machine was last completely up to date
                m["first"] = min(t, m.get("first", t))
                if current(st, j):
                    m["cur"] = max(t, m.get("cur", t))
            if "look" not in m and mode in ("check", "run") and not (
                    idle and re.match(r"run ge|niet aangeraakt|geen |wacht op de testgroep|(Proxmox|Home Assistant) kent geen aparte", j["msg"])):
                m["look"] = (j, {**st, "mode": mode})
            if "reboot" not in m and not (st["mode"] == "agent" and mode != "check") and (j["reboot"] or j["result"] in ("ok", "uptodate", "unhealthy")):
                m["reboot"] = j["reboot"]
            if "docker" not in m and isinstance(j["docker"], dict):
                m["docker"] = j["docker"]
            if "backup" not in m and (j.get("backup") is not None or j.get("btime") or j["net"] == "geen"):
                m["backup"], m["bat"] = j["backup"] if j.get("backup") is not None else j.get("btime") or 0, j["end"] or st["start"]
    for key, (cur, first) in list(next((st["past"] for st in runs if st.get("light")), {}).items()):       # a copy: another question may be adding to it
        m = seen.setdefault(key, {})
        m["first"] = min(first, m.get("first", first))
        if cur:
            m["cur"] = max(cur, m.get("cur", cur))
    return seen


def rolled():
    """{machine: when it was restored}. What was seen before that is no longer right."""
    try:
        return {k: float(t) for k, t in json.loads((LOGDIR / "teruggezet.json").read_text()).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def packs(run, key):
    """What was ready and what changed on this machine in this run."""
    try:
        d = json.loads((LOGDIR / run / "packs" / f"{key.replace(':', '-')}.json").read_text())
        return {"at": float(d["at"]), **{k: d[k] and [{"n": str(n), "o": str(o), "v": str(v), "s": bool(x)} for n, o, v, x in d[k]] for k in ("ready", "done")}}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def changes(key, past):
    """What is ready according to the last look, and what changed the last time."""
    ready, done, back, fixes = None, None, rolled().get(key, 0), fixes_now()
    for run in past:
        d = packs(run, key)
        if d and d["at"] > back:
            if ready is None and d["ready"]:
                hot = attacked(run, key, fixes)
                d["ready"] = [{**x, "hot": x["n"] in hot} for x in d["ready"]]
            ready = d["ready"] if ready is None else ready
            done = done or (d["done"] and {"at": d["at"], "L": d["done"]})
            if ready is not None and done:
                break
    return {"ready": ready or [], "done": done}


def run_changes(st):
    """Per program and new version, the machines it changed on in this run."""
    pk = {}
    for j in st["jobs"] if st["mode"] != "check" else []:
        for x in (packs(st["run"], j["key"]) or {}).get("done") or []:
            y = pk.setdefault((x["n"], x["v"]), {**x, "on": []})
            y["on"].append(j["name"])
            y["o"], y["s"] = x["o"] if x["o"] == y["o"] else "", y["s"] or x["s"]
    return sorted(pk.values(), key=lambda x: (not x["s"], -len(x["on"]), x["n"]))


def cmd_changes(argv):
    p = parser("changes")
    p.add_argument("target", nargs="?")
    a = p.parse_args(argv)
    runs = Runs().all()

    def table(rows, where=False):
        wide = min(40, max([len(x["n"]) for x in rows] + [8]))
        for x in rows:
            text = f"{x['o'] or '-'} -> {x['v']}" if x["v"] else T("verwijderd") + f" ({x['o']})"
            on = "  " + (", ".join(x["on"][:4]) + (T(f" en {len(x['on']) - 4} meer") if len(x["on"]) > 4 else "")) if where else ""
            print(Said(f"  {cut(x['n'], wide)}  {text}" + (f"  [{T('beveiliging')}]" if x["s"] else "") + (f"  [{T('wordt nu aangevallen')}]" if x.get("hot") else "") + on))
    if not a.target:
        st = next((st for st in runs if st["done"] and st["mode"] != "check" and run_changes(st)), None)
        if not st:
            print("Er is nog geen run geweest die iets heeft veranderd.")
            return 0
        print(f"VERANDERD op {time.strftime('%d-%m-%Y %H:%M', time.localtime(st['start']))}")
        table(run_changes(st), True)
        return 0
    want = a.target.lower()
    g = next((g for g in inventory()[1] if want in (g["key"].lower(), g["name"].lower())), None)
    if not g:
        raise Usage(f"'{a.target}' bestaat niet in dit cluster")
    d = changes(g["key"], [st["run"] for st in runs if any(j["key"] == g["key"] for j in st["jobs"])])
    if d["ready"]:
        print(f"KLAAR OM BIJ TE WERKEN ({len(d['ready'])})")
        table(d["ready"])
    if d["done"]:
        print(("\n" if d["ready"] else "") + T(f"VERANDERD op {time.strftime('%d-%m-%Y %H:%M', time.localtime(d['done']['at']))}"))
        table(d["done"]["L"])
    if not d["ready"] and not d["done"]:
        print("Van deze machine is nog niets bekend. Dat komt vanzelf na: nightshift check")
    return 0


HALF_SEEN = "niet zeker of alles bij is"
STALE = 30 * 86400          # not up to date for this long stands out


def looked(rows):
    """When the whole was last looked at: half of the machines is older. That way a single checked one does not count."""
    ats = sorted(r["at"] for r in rows if r["at"])
    return ats[(len(ats) - 1) // 2] if ats else None


def standing(g, m):
    """One machine the way the screen and Checkmk show it."""
    r = {k: g[k] for k in ("key", "id", "name", "node", "kind", "os", "tags")}
    r["snapname"], r["agents"], r["sec"], r["later"], r["notes"] = g.get("snap"), [], None, 0, []
    r["snap"] = max(g.get("times", {}).values(), default=None) or (g.get("snap") and snapshot_time(g["snap"]))
    # Same rule as in a run: machines from one group never go together
    r["group"] = sorted(series(types.SimpleNamespace(**g)) | {t for t in g["tags"] if t.startswith("group-")})
    r.update(s="new", u=0, hot=0, t="nog niet gecontroleerd", o="", why="", at=None, reboot=bool(m.get("reboot")),
             backup=m.get("backup"), docker=m.get("docker"), sys=m.get("sys") or guess_os(g), cur=m.get("cur"), left=m.get("left") or 0)
    # Never seen up to date: then it counts from the first time anyone looked
    since = m.get("cur") or m.get("first")
    r["old"] = bool(since and "noupdate" not in g["tags"] and time.time() - since > STALE)
    if "noupdate" in g["tags"] and "look" not in m:
        r["s"], r["t"] = "no", "overslaan"
    if "look" not in m:
        return r
    j, st = m["look"]
    r["s"], r["at"], r["agents"] = "no", j["end"] or st["start"], j["agents"] if st["mode"] == "check" else []
    r["t"], r["o"] = verdict(j, st["mode"])[2], remark(j, st["mode"])[0]
    if j["result"] != "skipped":
        r["sec"], r["later"] = j["sec"] if st["mode"] == "check" else None, j["later"]
        r["notes"] = note_list(j["warnings"])[:8]
    broken = any(w.startswith(("apt/dpkg is kapot", "apk is kapot")) for w in j["warnings"])
    if j["result"] == "skipped":
        r["t"], r["o"], r["why"] = explain(j["msg"], SKIPS)[1], "", j["msg"]
    elif j["result"] in ("failed", "unhealthy", "rolledback") or broken:
        r["s"], r["why"] = "bad", re.sub(r"^1 (beveiligings)?updates\b", r"1 \1update", j["msg"])
        if broken:
            r["t"] = "pakketten kapot"
    elif pending(j, st["mode"]):
        n = re.match(r"\d{1,6}", j["msg"])
        r["s"], r["u"] = "up", int(n[0]) if n else 1
    elif why := blind(j):       # it could not see everything, so nobody knows whether it is up to date
        r["s"], r["t"], r["why"] = "bad", HALF_SEEN, why
    else:
        r["s"], r["t"] = ("re", "herstart nodig") if r["reboot"] else ("ok", "up-to-date")
    return r


def note_list(warnings):
    """[heading, detail, information only], most important first and equal headings merged."""
    out = {}
    for w in warnings:
        i, _, title, detail = explain(w, NOTES)
        x = out.setdefault(title or w[:160], [i, []])
        if title and detail:
            x[1].append(detail)
    return [[t, ", ".join(d)[:240], INFO <= i < len(NOTES)] for t, (i, d) in
            sorted(out.items(), key=lambda x: (INFO <= x[1][0] < len(NOTES), x[1][0]))]


# Turning on and off: one small file per machine with how it is going, until a later check knows better
POWER = LOGDIR / "aanuit"


def power_note(key, off, st, msg="", now=None, chk="", at=None):
    POWER.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_atomic(POWER / key, json.dumps({"at": at or time.time(), "off": off, "st": st, "msg": msg, "now": off if st == "ok" else now, "chk": chk}, ensure_ascii=False))


def powers():
    out = {}
    try:
        files = list(POWER.iterdir())
    except OSError:
        return out
    for f in files:
        try:
            d = json.loads(f.read_text())
            if d["st"] == "busy" and time.time() - max(d["at"], f.stat().st_mtime) > 420:       # the task dropped out halfway
                continue
            out[f.name] = {"at": float(d["at"]), "off": bool(d["off"]), "st": str(d["st"]), "msg": str(d["msg"]), "now": d.get("now"),
                           "chk": str(d.get("chk") or "") if time.time() - d["at"] < 5 * 3600 else ""}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def powered(row, p, look):
    """Puts in the row what was done with the machine after the last check."""
    if p["st"] == "busy":
        row["pw"] = "uit" if p["off"] else "aan"
        return
    if p["st"] == "bad" and time.time() - p["at"] < 3600:
        row["pwe"] = [p["at"], p["msg"]]
    if p["at"] > look and p["now"] is True:         # also when starting failed: then it really is off
        row.update(s="no", t="staat uit", why="staat uit", u=0, hot=0, reboot=False)
    elif p["at"] > look and p["now"] is False and p["chk"]:     # just turned on: what it said before no longer counts
        row.update(s="new", t="start op" if p["chk"] == "start" else "controle volgt", why="", u=0, hot=0, reboot=False, chk=True)
    elif p["at"] > look and p["now"] is False and row["t"] == "staat uit":
        row.update(s="new", t="nog niet gecontroleerd", why="")


def after_start(keys, patient, label):
    """Checks machines that were just turned on. If a run is active already, this comes after it."""
    def mark(chk):
        now = powers()
        for k in keys:
            if (p := now.get(k)) and p["st"] == "ok" and p["chk"]:
                power_note(k, False, "ok", chk=chk, at=p["at"])
    keys = [k for k in keys if (p := powers().get(k)) and p["st"] == "ok" and not p["off"]]        # turned off again meanwhile: never mind
    if not keys:
        return
    mark("wacht")
    env = dict(os.environ, PVU_LABEL=label, **({"PVU_PATIENT": "1"} if patient else {}))
    subprocess.run([sys.executable, "-I", os.path.realpath(__file__), "check", *keys, "--plain"], stdin=subprocess.DEVNULL, env=env)
    mark("")                                    # looked at or not: nothing more will come, so promise nothing either


def cmd_power(argv, patient=True):
    """Internal: turns machines on or off through Proxmox, so HA knows too, and checks whether it really happened."""
    how, again = argv[0].removesuffix("+on"), argv[0].endswith("+on")       # off+on: off and then on again
    here = {g["key"]: g for g in inventory()[1] if g["kind"] != "host"}
    wait = float(os.environ.get("PVU_POWERWAIT", "1"))
    slow = 600 if again else 180        # Windows installs updates while it shuts down; given up too early, it goes off later and nobody turns it on again

    def path_of(key):
        return f"/nodes/{here[key]['node']}/{'lxc' if here[key]['kind'] == 'lxc' else 'qemu'}/{key}/status/"

    def off_now(key):
        r = subprocess.run(["pvesh", "get", path_of(key) + "current", "--output-format", "json"], capture_output=True, text=True, timeout=60)
        try:
            return json.loads(r.stdout)["status"] != "running" if r.returncode == 0 else None
        except (ValueError, KeyError, TypeError):
            return None

    def one(key):
        base, is_off = path_of(key), functools.partial(off_now, key)
        for off in (True, False) if again else (how != "on",):
            msg = ""
            try:
                if is_off() is not off:
                    what = ["start"] if not off else ["stop"] if how == "hard" else ["shutdown", "--timeout", str(slow)]
                    r = subprocess.run(["pvesh", "create", base + what[0], *what[1:]], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=slow + 120)
                    msg = (r.stderr.strip().splitlines() or [""])[-1][:200] if r.returncode else ""
                    end = time.time() + (5 if msg else slow + 20 if how == "off" and off else 90) * wait
                    while is_off() is not off and time.time() < end:
                        time.sleep(2 * wait)
                now = is_off()
                good = now is off
            except (OSError, subprocess.TimeoutExpired) as e:
                good, now, msg = False, None, "Proxmox geeft geen antwoord" if isinstance(e, subprocess.TimeoutExpired) else str(e)
            if not good:
                break
            if again and off:
                power_note(key, False, "busy")
        power_note(key, off, "ok" if good else "bad", "" if good else msg or ("sluit zelf niet af" if off and how == "off" else "Proxmox krijgt dit niet voor elkaar"), now,
                   "start" if good and not off else "")
        return good
    def alive():        # whoever is still waiting for a turn is busy too
        while True:
            time.sleep(60 * wait)
            for k, p in powers().items():
                if k in argv[1:] and p["st"] == "busy":
                    with contextlib.suppress(OSError):
                        os.utime(POWER / k)
    threading.Thread(target=alive, daemon=True).start()
    looks = again or how == "on"
    keys = [k for k in argv[1:] if k in here]
    if again:                   # restarting is not turning on: an old copy that is off on purpose stays off
        def rests(key):
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                return off_now(key) is True
        with ThreadPoolExecutor(6) as pool:
            off = {k for k, x in zip(keys, pool.map(rests, keys)) if x}
        for k in off:
            power_note(k, True, "ok", "staat uit, dus niet herstart")
        keys = [k for k in keys if k not in off]
    return rise(keys, one, looks, patient) if keys else 0


def rise(keys, start, looks, patient, label="controle na het aanzetten"):
    """Starts machines, waits until they can really be reached and then checks them. Does not wait for a slow one."""
    pace = float(os.environ.get("PVU_POWERWAIT", "1"))
    try:
        guests = {g.key: g for g in Cluster(load_config()).guests} if looks else {}
    except (Usage, Fail, OSError):
        guests = {}
    few = threading.Semaphore(6)            # no more starting at the same time, but waiting for more at the same time

    def go(key):
        with few:
            good = start(key)
        if good and key in guests:
            try:
                Worker.wait_ready(guests[key], 240 * pace)
            except (Fail, OSError, subprocess.TimeoutExpired):
                pass                        # the check itself says what is wrong with it
        return good
    done = []
    with ThreadPoolExecutor(32) as pool:
        todo = {pool.submit(go, k): k for k in keys}
        while todo:
            wait_for(todo, return_when=FIRST_COMPLETED)
            if looks:                       # whoever is almost ready may still come along
                wait_for(todo, timeout=20 * pace)
                time.sleep(8 * pace)        # network and name servers
            up = [k for f, k in list(todo.items()) if f.done() and (todo.pop(f), f.result())[1]]
            done += up
            if up and looks:
                after_start(up, patient, label)
    return 0 if len(done) == len(keys) else 1


def cmd_mail(argv):
    p = parser("mail")
    p.add_argument("what", nargs="?", choices=("to", "test", "server", "proxmox", "host", "auto"))
    p.add_argument("value", nargs="?")
    p.add_argument("--port", type=int)
    p.add_argument("--security", choices=("starttls", "tls", "none"))
    p.add_argument("--user")
    p.add_argument("--from", dest="sender")
    p.add_argument("--no-check", action="store_true")
    a = p.parse_args(argv)
    if a.what != "server" and (a.port or a.security or a.user or a.sender or a.no_check):
        raise Usage("deze opties horen bij: nightshift mail server ADRES")
    if a.what in ("to", "server") and not a.value or a.what in ("test", "host", "auto") and a.value:
        raise Usage("zo werkt dat niet, zie: nightshift help mail")
    doer = Doer()

    def save(what, q):
        try:
            getattr(doer, f"do_{what}")(q, "root@pam", [])
        except Deny as e:
            raise Usage(str(e)) from None
    if a.what == "to":
        save("configset", {"scope": "cluster", "values": {"notify": a.value if re.match(r"(mail|ntfy|webhook):", a.value) else f"mail:{a.value}"}})
    elif a.what in ("host", "auto", "proxmox"):
        names = [x["_name"] for x in pve_mail()]
        if a.what == "proxmox" and (not names or a.value and a.value not in names):
            raise Usage(f"dit SMTP-doel staat niet in Proxmox, wel: {', '.join(names) or '-'}")
        old = {**load_config()["mail"], "via": f"proxmox:{a.value or names[0]}" if a.what == "proxmox" else a.what}
        save("mailset", {"mail": old})
    elif a.what == "server":
        d = {"via": "server", "server": a.value, "port": a.port or 0, "security": a.security or "starttls", "user": a.user or "", "from": a.sender or "", "check": not a.no_check}
        mail_check(d)
        save("mailset", {"mail": d, "password": (getpass.getpass(T("Wachtwoord: ")) if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")) if a.user else None})
    if a.what == "test":
        r = test_message()
        print(f"Gelukt: {r['how']}" if r["sure"] else f"Aankomst onbekend: {r['how']}")
        return 0
    cfg = load_config()
    print(f"  Naar:     {place_of(cfg['notify']) if cfg['notify'] else T('nog niet ingesteld')}")
    if cfg["notify"].startswith("mail:"):
        d = mail_info(cfg)
        r = d.get("route")
        print("  Via:      " + (T(d["wrong"]) if not r else T("het mailprogramma van deze host") if r["via"] == "host" else f"{r['server']}:{r['port']}, {r['security']}"
                                + (f", {r['user']}" if r["user"] else "") + (T(", wachtwoord ontbreekt") if r["user"] and not d["key"] else "")))
        if r:
            print(f"  Afzender: {r['from']}")
    if last := last_message():
        text = last["how"] if last["ok"] else f"niet verstuurd: {last['msg']}"
        print(f"  Laatste:  {time.strftime('%d-%m-%Y %H:%M', time.localtime(last['at']))}, {T(text)}")
    if a.what and cfg["notify"]:
        print("\nProbeer het met: nightshift mail test")
    return 0


def power_blocked(keys, inv):
    """Why these machines may not be turned on or off now, or nothing."""
    here, me, own = {g["key"]: g for g in inv}, cluster_node(), lock_held(cluster_node())
    if own and own.get("node") != me and any(g["name"] == own.get("node") and g["online"] for g in inv if g["kind"] == "host"):
        return f"op node {own['node']} loopt een opdracht. Zet machines daar aan of uit, of wacht tot die klaar is"
    busy = {j["key"] for st in Runs().all(3) if running(st) for j in st["jobs"] if j["start"] and not j["result"]} | {
        k for k, p in powers().items() if p["st"] == "busy"}
    now = [here[k]["name"] for k in keys if k in busy]
    return f"daar loopt nog iets: {', '.join(now[:5])}" if now else ""


def cmd_switch(argv):
    """Turning machines on or off; the rules are those of the web interface."""
    p = parser("power")
    p.add_argument("how", choices=("on", "off", "restart"))
    p.add_argument("targets", nargs="+")
    a = p.parse_args(argv)
    names = {t.key: t.name for t in Cluster(load_config()).select(a.targets, []) if t.kind not in ("host", "ext")}
    if not names:
        raise Usage("geen machine die hierbij past, er is niets gedaan")
    if why := power_blocked(names, inventory()[1]):
        raise Usage(why)
    code, now = cmd_power(["off+on" if a.how == "restart" else a.how, *names], patient=False), powers()
    for k, name in names.items():
        d = now.get(k, {})
        print(Said(f"  {k:<6} {name}: " + (T(d.get("msg") or ("uit" if a.how == "off" else "aan")) if d.get("st") == "ok" else T("mislukt") + (f", {T(d['msg'])}" if d.get("msg") else ""))))
    return code


def machines(runs):
    me, inv = inventory()
    power = powers()
    seen, back, keep = latest(runs), rolled(), held()
    for k, (ts, _, _, at) in known_backups().items():
        if at >= seen.get(k, {}).get("bat", 0):
            seen.setdefault(k, {})["backup"] = ts
    rows, away, cfg, fixes = [], outsiders(), calm_config(), fixes_now()
    notes = ext_notes() if away else {}
    for g in inv:
        try:
            m = seen.get(g["key"], {})
            if "look" in m and (was := m["look"][0].get("marks")) and not same_marks(was, g.get("marks")):       # another machine that got this number: nothing is known about it
                m = {}
            old = "look" in m and (m["look"][0]["end"] or m["look"][1]["start"]) < back.get(g["key"], 0)
            rows.append(standing(g, {k: m.get(k) for k in ("backup", "sys")} if old else m))
            if "look" in m and not old:
                rows[-1]["hot"] = len(attacked(m["look"][1]["run"], g["key"], fixes))
            if g["kind"] == "ext":      # what the machine said last, or what someone confirmed since
                at = max(m.get("backup") or 0, ext_confirmed(g["name"], away.get(g["name"], ""), notes))
                rows[-1].update(backup=at, unsafe=ext_old(at, ext_limit(cfg, g["key"])))
            if "look" in m and not old and m["look"][1]["mode"] == "check" and m["look"][0].get("booted"):
                rows[-1]["peek"] = True         # was only on for the check: being off again says nothing new
            if old and rows[-1]["s"] == "new":
                rows[-1]["t"] = "teruggezet, controleer opnieuw"
            if g["key"] in keep:
                rows[-1]["held"] = keep[g["key"]]
            if (cfg["machines"].get(g["key"]) or {}).get("gateway"):
                rows[-1]["gw"] = True
            if g["key"] in power:
                powered(rows[-1], power[g["key"]], (m["look"][0]["end"] or m["look"][1]["start"] or 0) if "look" in m else 0)
        except Exception:       # one odd machine must never make the rest invisible
            rows.append({**standing(g, {}), "t": "gegevens onleesbaar"})
    return me, inv, rows


# ------------------------------------------------------------------ Checkmk
CMK = {"name": "{name}", "lower": False, "warn": 1, "reboot": True, "backup": "8d", "max_age": "26h", "unreadable": True, "stopped": False, "names": {}}
CMK_TEXT = {"name": "vaste regel voor de naam; {name} en {number} mogen erin", "lower": "naam in kleine letters",
            "warn": "WARN vanaf zoveel updates", "reboot": "WARN als een herstart nodig is",
            "backup": "WARN als de backup ouder is", "max_age": "UNKNOWN als de controle ouder is",
            "unreadable": "machines die niet uit te lezen zijn als UNKNOWN", "stopped": "uitgezette machines ook"}
CMK_SEEN, CMK_OFF = LOGDIR / "checkmk.gezien", LOGDIR / "checkmk.uit"
HUSH = "de instellingen kloppen niet, beheer kan zien wat er mis is"        # the error itself may contain an address or a password
SLOW_OPS = {"tag": 900, "pair": 900, "waves": 900, "api": 900, "hostready": 1000}         # one call to Proxmox per machine
PLAN_OFF = LOGDIR / "planning.uit"         # the last schedule was removed on purpose
CMK_STATE = ("OK", "WARN", "CRIT", "UNKNOWN")


def cmk_check(d):
    for k, v in d.items():
        if k not in CMK or type(v) is not type(CMK[k]):
            raise Usage(f"[checkmk]: '{k}' bestaat niet of heeft het verkeerde type")
    for k in ("max_age", "backup"):
        duration(d.get(k, CMK[k]), f"[checkmk]: {k}")
    if any(len(str(x)) > 200 for x in (d.get("name", ""), *d.get("names", {}).values())):
        raise Usage("[checkmk]: een naam is hoogstens 200 tekens")
    if not all(isinstance(v, str) for v in d.get("names", {}).values()):
        raise Usage("[checkmk.names]: zet namen tussen aanhalingstekens, bijvoorbeeld \"112\" = \"web02.klant.nl\"")


def cmk_name(c, r):
    """Name in Checkmk: first the exception by number, then the fixed rule."""
    fixed = c["names"].get(str(r["id"]) if r["id"] else r["name"])
    rule = c["name"].replace("{naam}", "{name}").replace("{nummer}", "{number}")        # their name up to and including 5.17
    name = fixed or rule.replace("{name}", r["name"]).replace("{number}", str(r["id"] or r["name"]))
    if c["lower"] and not fixed:
        name = name.lower()
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name).lstrip(".") or "onbekend", bool(fixed)


def ago(sec):
    return f"{sec / 86400:.0f} dagen" if sec >= 172800 else f"{sec / 3600:.0f} uur" if sec >= 5400 else f"{max(0, sec) / 60:.0f} minuten"


def services(c, r, now):
    """[(status, service, metrics, text)] of one machine."""
    if "noupdate" in r["tags"]:
        return [(0, "Updates", "-", "wordt overgeslagen, tag noupdate")]
    if r["s"] == "no" and r["t"] == "staat uit":
        return [(0, "Updates", "-", "staat uit")] if c["stopped"] else []
    if r["s"] in ("no", "new") and not c["unreadable"]:
        return []
    out = []
    old = r["at"] and now - r["at"] > duration(c["max_age"])
    if r["s"] in ("no", "new"):
        out.append((3, "Updates", "-", r["t"] if not r["at"] else f"niet uit te lezen: {r['t']}"))
    elif old:
        out.append((3, "Updates", "-", f"laatste controle is {ago(now - r['at'])} geleden"))
    elif r["s"] == "bad":
        out.append((1 if r["t"] in (LOOK["unhealthy"][2], HALF_SEEN) else 2, "Updates", "-", ": ".join(x for x in (r["t"], r["why"]) if x)))
    else:
        n = r["u"]
        out.append((1 if n and n >= c["warn"] else 0, "Updates", f"updates={n};{c['warn']}",
                    ("1 update" if n == 1 else f"{n} updates") + " beschikbaar" if n else "up-to-date"))
    if r["s"] not in ("no", "new"):
        out.append((int(r["reboot"] and c["reboot"]), "Herstart", "-", "herstart nodig" if r["reboot"] else "niet nodig"))
    if r["backup"] is not None and r["kind"] not in ("host", "ext"):
        age = now - r["backup"]
        state = 2 if not r["backup"] else int(age > duration(c["backup"]))
        out.append((state, "Backup", f"backup_age={age:.0f}" if r["backup"] else "-",
                    f"laatste backup {ago(age)} geleden" if r["backup"] else "geen backup gevonden"))
    return out


def cmk_line(s):
    # Text comes partly from the guests: never let it start a new line or a section of its own
    text = re.sub(r"[\x00-\x1f\x7f|\\]+", " ", T(s[3]))[:300]
    return f'{s[0]} "{s[1]}" {s[2]} {text}'


def cmk_rows(c, me, rows, now):
    """[(machine, name, exception, services)]. A name that occurs twice must never hide another machine."""
    named = [(r, *cmk_name(c, r), services(c, r, now)) for r in rows]
    count = {}
    for _, name, _, svc in named:
        count[name] = count.get(name, 0) + bool(svc)
    return [(r, name, fixed, svc if count[name] < 2 or r["key"] == f"host:{me}" or not svc else
             [(3, "Updates", "-", "deze naam komt vaker voor, zie [checkmk.names] in nightshift.toml")])
            for r, name, fixed, svc in named], [n for n, x in count.items() if x > 1]


def cmk_output(cfg, runs, now=None):
    """Output for the Checkmk agent: this node as usual, all other machines through piggyback."""
    c, now = {**CMK, **cfg["checkmk"]}, now or time.time()
    me, _, rows = machines(runs)
    last = looked(rows)
    age = now - last if last else None
    rows, double = cmk_rows(c, me, rows, now)
    text = "; zelfde Checkmk-naam voor meer machines: " + ", ".join(double[:5]) if double else ""
    # The service still has its name from before 5.18 in Checkmk: a new name would mean a vanished service on every cluster
    own = [(2, OLD, "-", "nog nooit gecontroleerd, stel in: nightshift timer 06:00 check all host" + text) if age is None else
           (2 if age > duration(c["max_age"]) else int(bool(double)), OLD, f"age={age:.0f}",
            f"laatste controle {ago(age)} geleden, {len(rows)} machines" + text)]
    out, seen = [], set()
    for r, name, _, svc in rows:
        if r["key"] == f"host:{me}":
            own += svc
            seen.add(name)
    for _, name, _, svc in rows:
        if svc and name not in seen:
            seen.add(name)
            out += [f"<<<<{name}>>>>", "<<<local:sep(0)>>>", *map(cmk_line, svc), "<<<<>>>>"]
    return "\n".join(["<<<local:sep(0)>>>", *map(cmk_line, own), *out]) + "\n"


def cmk_plugin():
    lib = Path(os.environ.get("PVU_CMK", "/usr/lib/check_mk_agent"))
    return lib, lib / "plugins" / "nightshift"


def cmd_checkmk(argv):
    lib, plugin = cmk_plugin()
    if argv == ["show"]:
        try:
            cfg = load_config()
        except BadConfig:       # nothing is planned or sent any more then, so this has to be the one to say it
            print(Said(f"<<<local:sep(0)>>>\n{cmk_line((2, OLD, '-', HUSH))}"), flush=True)
            return 0
        print(Said(cmk_output(cfg, Runs().all())), end="", flush=True)
        if os.environ.get("PVU_AGENT"):         # the agent asked for it: this is how the web interface sees that Checkmk really comes to collect
            try:
                CMK_SEEN.touch(mode=0o600)
            except OSError:
                pass
        return 0
    if argv == ["names"]:
        c = {**CMK, **load_config()["checkmk"]}
        for r in machines([])[2]:
            name, fixed = cmk_name(c, r)
            print(Said(f"{r['id'] or r['kind']:<7}{cut(r['name'], 26)} {name}{'   ' + T('(uitzondering)') if fixed else ''}"))
        return 0
    if argv == ["on"]:
        if not lib.is_dir():
            raise Usage(f"geen Checkmk-agent gevonden op deze node ({lib} bestaat niet), installeer die eerst")
        load_config()
        me = safe_script()
        plugin.parent.mkdir(exist_ok=True)
        plugin.write_text(f"#!/bin/sh\nexport PVU_AGENT=1\nexec {shlex.join([sys.executable, '-I', me, 'checkmk', 'show'])}\n")
        plugin.chmod(0o755)
        CMK_OFF.unlink(missing_ok=True)
        print("Checkmk staat aan. De agent op deze node geeft de laatste controle door.\n"
              "  uitvoer bekijken:        nightshift checkmk show\n  namen controleren:       nightshift checkmk names")
        if not (ETC / "systemd/system/nightshift.timer").exists():
            print("Let op: er is geen dagelijkse controle. Instellen: nightshift timer 06:00 check all host")
        return 0
    if argv == ["off"]:
        plugin.unlink(missing_ok=True)
        LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        CMK_OFF.touch(mode=0o600)       # then stays off after a new version too
        print("Checkmk staat uit.")
        return 0
    if argv:
        raise Usage("gebruik: nightshift checkmk on, off, show of names")
    print(f"Checkmk staat {'aan' if plugin.exists() else 'uit'}. Aanpassen: nightshift checkmk on of off")
    return 0


# ------------------------------------------------------------------ web interface: the root part
# Only this part reads /etc/pve and the logs. It handles signing in and the rights itself, and knows
# a fixed list of questions. The web part runs without rights and only passes things on.
WEB_USER = "nightshift-web"
UPLOAD_MAX = 8_000_000
WEB_RUN = Path(os.environ.get("PVU_WEBRUN", "/run/nightshift-web"))
WEB_SOCK = WEB_RUN / "gate.sock"
WEB_TLS = Path(os.environ.get("PVU_WEBTLS", "/run/nightshift-tls"))
WEB_LOG = LOGDIR / "web.log"


def web_log_tail():
    out = []
    for f in (WEB_LOG.with_name("web.log.1"), WEB_LOG):
        try:
            out += f.read_text().splitlines()[-200:]
        except OSError:
            pass
    return out[-200:]
WEB_PORT = int(os.environ.get("PVU_WEBPORT", "8008"))
ROLES = ("nightshift-view", "nightshift-operate", "nightshift-admin")
ROLE_NAMES = ("kijken", "uitvoeren", "beheer")
OLD_ROLES = ("pve-update-kijken", "pve-update-uitvoeren", "pve-update-beheer")       # up to and including 5.17
OLD, NEW = "pve-update", "nightshift"        # the name up to and including 5.17
IDLE, LONGEST = 15 * 60, 12 * 3600


def calm_config():
    """For showing something: a mistake in the settings is already on the overview and does not hold up the rest."""
    try:
        return load_config()
    except Usage:
        return dict(DEFAULTS)


def lock_held(me):
    """Who is busy according to the lock, except when that was a broken-off run on this node."""
    own = ClusterLock.owner()
    if own and own.get("node") == me and not running({"done": False, "pid": own.get("pid"), "born": own.get("born")}):
        return None
    return own


class Deny(Exception):
    def __init__(self, text, code=403):
        super().__init__(text)
        self.code = code


class Changed(Deny):
    """Somebody else changed the same thing first: the page then shows what is there now."""


def pve_call(method, path, data=None):
    """The API of Proxmox on this host itself; it only listens locally. Returns (status, data)."""
    con = http.client.HTTPConnection("127.0.0.1", int(os.environ.get("PVU_PVEPORT", "85")), timeout=30)
    try:
        con.request(method, "/api2/json" + path, urllib.parse.urlencode(data) if data else None,
                    {"Content-Type": "application/x-www-form-urlencoded"} if data else {})
        r = con.getresponse()
        body = r.read(1 << 20)
    except (OSError, http.client.HTTPException):
        raise Deny("Proxmox geeft geen antwoord op deze host", 503) from None
    finally:
        con.close()
    try:
        return r.status, json.loads(body).get("data")
    except (ValueError, AttributeError):
        return r.status, None


# What the built-in roles of Proxmox may do, as far as it matters here. Custom roles are in user.cfg with their rights
VM_LOOK = {"VM.Audit"}
VM_USE = VM_LOOK | {"VM.Console", "VM.Backup", "VM.PowerMgmt", "VM.Config.CDROM"}
VM_ALL = VM_USE | {"VM.Snapshot", "VM.Snapshot.Rollback", "VM.Config.Options", "VM.Allocate", "VM.GuestAgent.Unrestricted"}
HOST_ALL = {"Permissions.Modify", "Sys.Modify", "Sys.PowerMgmt", "Sys.Console", "Datastore.Allocate"}
PVE_ROLES = {"Administrator": VM_ALL | HOST_ALL, "PVEAdmin": VM_ALL | {"Sys.Console", "Datastore.Allocate"}, "PVEVMAdmin": VM_ALL,
             "PVEVMUser": VM_USE, "PVEAuditor": VM_LOOK, "PVETemplateUser": VM_LOOK}
# Operating can do anything inside a machine and managing anything on a host, so someone must be able to do that in Proxmox too
WANT = {3: VM_ALL | HOST_ALL, 2: VM_ALL - {"VM.Allocate", "VM.Snapshot.Rollback"}, 1: VM_LOOK}


@functools.lru_cache(maxsize=2)
def old_rights():
    """Proxmox VE 8 and older have VM.Monitor instead of VM.GuestAgent.Unrestricted."""
    try:
        return "VM.GuestAgent.Unrestricted" not in Path(os.environ.get("PVU_ACL_PM", "/usr/share/perl5/PVE/AccessControl.pm")).read_text(errors="replace")
    except OSError:
        return False


@functools.lru_cache(maxsize=2)
def pve_rights(text):
    """{user: (role 1..3, [roles in Proxmox])} from user.cfg, worked out the same way Proxmox itself does.

    Only counts if the right applies everywhere in the cluster. If someone may do less somewhere, the lesser counts."""
    def split(x):
        return [y for y in re.split(r"[,;\s]+", x) if y]
    groups, roles, acl, users = {}, dict(PVE_ROLES), {}, []
    lines = [[x.strip() for x in line.split(":")] for line in text.splitlines()]
    for f in lines:
        if f[0] == "user" and len(f) > 1:
            users.append(f[1])
        elif f[0] == "group" and len(f) > 2:
            for u in split(f[2]):
                groups.setdefault(u, set()).add(f[1])
        elif f[0] == "role" and len(f) > 2 and f[1] not in PVE_ROLES:
            p = set(split(f[2]))
            roles[f[1]] = p | ({"VM.GuestAgent.Unrestricted"} if "VM.Monitor" in p and old_rights() else set())
    for f in lines:
        if f[0] == "acl" and len(f) > 4:
            path = tuple(x for x in f[2].split("/") if x)
            for who in split(f[3]):
                for r in split(f[4]):
                    acl.setdefault(path, {}).setdefault(who, {})[r] = f[1] == "1"
    # Rights only change where there is a rule. A part that does not exist ('-') shows what carries through
    every = {(), ("-",), ("vms",), ("vms", "-"), ("nodes",), ("nodes", "-"), ("access",), ("access", "-"), ("storage",), ("storage", "-")} | {
        p for p in acl if p[:1] in ((), ("vms",), ("nodes",), ("access",), ("storage",))}
    vms = {p for p in every if p[:1] == ("vms",)}

    def at(u, path):
        got = {}
        for n in range(len(path) + 1):
            here = acl.get(path[:n], {})
            own = {r: p for r, p in here.get(u, {}).items() if p or n == len(path)}
            for g in () if own else groups.get(u, ()):
                own.update({r: p for r, p in here.get("@" + g, {}).items() if p or n == len(path)})
            got = own or got
        return {} if "NoAccess" in got else got
    out = {}
    for u in users:
        def may(paths):
            rights = [set().union(*(roles.get(r, set()) for r in at(u, p))) for p in paths]
            return set.intersection(*rights)
        level = next((n for n in (3, 2, 1) if WANT[n] <= may(every if n == 3 else vms)), 0)
        if level:
            out[u] = (level, sorted(at(u, () if level == 3 else ("vms", "-"))))
    return out


def access_who():
    """{user: (role 1..3, [where it comes from])}: the rights in Proxmox and our own groups, the highest counts. root@pam may do everything."""
    users, out, text = {}, {}, ""
    try:
        text = (ETC_PVE / "user.cfg").read_text(errors="replace")
    except OSError:
        if not (ETC_PVE / ".members").exists():     # /etc/pve is away for a moment: do not take anyone's rights
            raise Fail(f"de configuratie van Proxmox ({ETC_PVE}) is nu niet te lezen, probeer het zo nog eens") from None

    def give(u, role, why):
        if role > out.get(u, (0,))[0]:
            out[u] = (role, why)
    try:
        if load_config()["proxmox_roles"]:
            for u, (role, names) in pve_rights(text).items():
                give(u, role, names)
    except Usage:           # settings are not valid: then only our own groups
        pass
    for line in text.splitlines():
        f = [x.strip() for x in line.split(":")]
        if f[0] == "user" and len(f) > 3:
            end = int(f[3]) if f[3].isdigit() else 0
            users[f[1]] = f[2] == "1" and (not end or end > time.time())
        elif f[0] == "group" and len(f) > 2 and f[1] in ROLES + OLD_ROLES:
            for u in re.split(r"[,; ]+", f[2]):
                give(u, (ROLES + OLD_ROLES).index(f[1]) % 3 + 1, ["@" + f[1]])
    out["root@pam"] = (3, [])
    return {u: r for u, r in out.items() if u and users.get(u, u == "root@pam")}


def access_list():
    return {u: r for u, (r, _) in access_who().items()}


class Gate:
    def __init__(self):
        self.runs, self.lock = Runs(), threading.Lock()
        self.told, self.here = {}, threading.local()
        self.sessions, self.half, self.fails, self.asking = {}, {}, {}, []
        self.away = {}      # who is signing in elsewhere right now: state -> (end, address)
        self.started, self.api = time.time(), Api(self)

    # -- log
    def audit(self, who, text, bad=False):
        line = json.dumps({"t": round(time.time()), "who": who, "what": text, "bad": bad, "ip": getattr(self.here, "ip", "")}, ensure_ascii=False)
        with self.lock:
            now = time.time()
            self.told = {k: t for k, t in self.told.items() if now - t < 60}
            if bad and (who, text) in self.told:    # the same refusal over and over must not fill the log
                return
            self.told[who, text] = now
            try:
                if WEB_LOG.stat().st_size > 1 << 20:
                    for n in range(8, 0, -1):
                        old = WEB_LOG.with_name(f"web.log.{n}")
                        if old.exists():
                            os.replace(old, WEB_LOG.with_name(f"web.log.{n + 1}"))
                    os.replace(WEB_LOG, WEB_LOG.with_name("web.log.1"))
            except OSError:
                pass
            print(line, flush=True)     # also in the systemd journal
            try:
                LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
                with open(WEB_LOG, "a", opener=lambda p, f: os.open(p, f, 0o600)) as f:
                    f.write(line + "\n")
            except OSError as e:        # disk full: that is exactly when signing in has to work
                print(f"logboek schrijven mislukt: {e}", flush=True)

    # -- signing in
    def keys(self, user):
        """Counters: this account from this address, and this address with any account."""
        ip = getattr(self.here, "ip", "")
        if ":" in ip:       # an IPv6 user has a whole network of addresses
            ip = str(ipaddress.ip_network(f"{ip}/64", strict=False))
        return [((user.lower(), ip), 5)] + ([(("", ip), 20)] if ip and user != "api" else [])      # an expired key does not lock out anyone else at that address

    def wait_left(self, user):
        with self.lock:
            now, left = time.time(), 0
            for k in [k for k, v in self.fails.items() if now - v[1] > 3600]:
                del self.fails[k]
            for key, most in self.keys(user):
                n, last = self.fails.get(key, (0, 0))
                left = max(left, last + min(60, 5 * 2 ** min(n - most, 9)) - now if n >= most else 0)
            return left

    @contextlib.contextmanager
    def turn(self, user):
        """One attempt at signing in. Until Proxmox has answered it counts as a wrong one: otherwise many at once all slip through."""
        keys = self.keys(user)
        wait = self.wait_left(user)
        with self.lock:
            if wait <= 0 and any(self.asking.count(k) and self.asking.count(k) + self.fails.get(k, (0, 0))[0] >= most for k, most in keys):
                wait = 1
            if wait <= 0:
                self.asking += [k for k, _ in keys]
        if wait > 0:
            raise Deny(f"te veel foute pogingen, probeer het over {wait + 1:.0f} seconden opnieuw", 429)
        try:
            yield
        finally:
            with self.lock:
                for k, _ in keys:
                    self.asking.remove(k)

    def failed(self, user, why):
        with self.lock:
            for key, _ in self.keys(user):
                if len(self.fails) >= 1000 and key not in self.fails:
                    del self.fails[min(self.fails, key=lambda u: self.fails[u][1])]
                self.fails[key] = (self.fails.get(key, (0, 0))[0] + 1, time.time())
        self.audit(user, why, True)

    def op_realms(self, q):
        _, data = pve_call("GET", "/access/domains")
        Lang.at = -9.0          # the page is being loaded: not in the language of a moment ago
        return {"realms": [{"realm": d["realm"], "name": str(d.get("comment") or d["realm"]), **({"sso": True} if d.get("type") == "openid" else {})}
                           for d in data or []], "version": VERSION, "cluster": cluster_name(), "lang": Lang.get()}

    def op_login(self, q):
        user, password = f"{q.get('user', '')}@{q.get('realm', '')}", q.get("password")
        if not re.fullmatch(r"[^\s:/@]{1,60}(@[^\s:/@]{1,60})?@[A-Za-z][A-Za-z0-9.\-_]{1,31}", user) or not isinstance(
                password, str) or not 0 < len(password) <= 256:
            raise Deny("vul een gebruiker en wachtwoord in", 400)
        if re.search(r"[\ud800-\udfff]", user + password):
            raise Deny("onleesbare vraag", 400)
        with self.turn(user):
            status, data = pve_call("POST", "/access/ticket", {"username": user, "password": password})
            if status == 200 and isinstance(data, dict) and data.get("NeedTFA") and "!tfa!" not in urllib.parse.unquote(str(data.get("ticket"))):
                # Proxmox VE 7 only gives the new form if you ask for it
                again = pve_call("POST", "/access/ticket", {"username": user, "password": password, "new-format": 1})
                status, data = again if again[0] == 200 else (status, data)
            if status == 401:
                self.failed(user, "aanmelden mislukt")
                raise Deny("gebruiker of wachtwoord klopt niet", 401)
        if status != 200 or not isinstance(data, dict) or not isinstance(data.get("ticket"), str):
            raise Deny(f"Proxmox kan nu niemand aanmelden (fout {status})", 503)
        real = data.get("username")     # with AD and LDAP a capital sometimes makes no difference; Proxmox knows the real name
        if isinstance(real, str) and real.lower() == user.lower():
            user = real
        self.allowed(user)
        if not data.get("NeedTFA"):     # Proxmox itself decides whether an account needs a code
            if data.get("username") != user or not data["ticket"].startswith(f"PVE:{user}:"):
                self.failed(user, "aanmelden mislukt")
                raise Deny("gebruiker of wachtwoord klopt niet", 401)
            return self.enter(user, "aangemeld zonder 2FA")
        kinds = urllib.parse.unquote(data["ticket"])
        if re.search(r'"(webauthn|u2f)"', kinds) and not re.search(r'"(totp|recovery|yubico)"', kinds):
            raise Deny("dit account heeft alleen een beveiligingssleutel (WebAuthn). Voeg in Proxmox een 2FA-app of herstelcodes toe")
        token = secrets.token_urlsafe(32)
        with self.lock:
            now = time.time()
            self.half = {k: v for k, v in self.half.items() if v["end"] > now}
            mine = [k for k, v in self.half.items() if v["user"] == user]
            for k in mine[:-4]:
                del self.half[k]
            self.half[token] = {"user": user, "ticket": data["ticket"], "end": now + 300, "tries": 0}
        return {"half": token, "totp": '"totp"' in kinds or not re.search(r'"(recovery|yubico)"', kinds), "recovery": '"recovery"' in kinds, "yubico": '"yubico"' in kinds}

    def op_code(self, q):
        token, code, kind = str(q.get("half", "")), re.sub(r"[\s]", "", str(q.get("code", ""))), q.get("kind", "totp")
        with self.lock:
            h = self.half.get(token)
            if h and (h["end"] < time.time() or h["tries"] >= 3):
                self.half.pop(token, None)
                h = None
            if h:
                h["tries"] += 1
        if not h:
            raise Deny("duurde te lang, meld je opnieuw aan", 401)
        if kind not in ("totp", "recovery", "yubico") or not re.fullmatch(r"[A-Za-z0-9-]{4,64}", code):
            raise Deny("dat is geen geldige code", 400)
        user = h["user"]
        with self.turn(user):
            status, data = pve_call("POST", "/access/ticket", {"username": user, "password": f"{kind}:{code}", "tfa-challenge": h["ticket"]})
            if status not in (200, 401):
                raise Deny(f"Proxmox kan nu niemand aanmelden (fout {status})", 503)
            if status != 200 or not isinstance(data, dict) or not data.get("ticket") or data.get("NeedTFA") or (
                    data.get("username") != user):
                self.failed(user, "verkeerde 2FA-code")
                raise Deny("die code klopt niet", 401)
        with self.lock:
            if not self.half.pop(token, None):      # a code can be used only once
                raise Deny("meld je opnieuw aan", 401)
        return self.enter(user, "aangemeld met 2FA")

    # Through OpenID: Proxmox does the talking with the provider and says who it is, we only pass on
    def op_sso(self, q):
        realm, site = str(q.get("realm") or ""), str(q.get("site") or "")
        _, data = pve_call("GET", "/access/domains")
        if not any(d.get("realm") == realm and d.get("type") == "openid" for d in data or []):
            raise Deny("deze realm bestaat niet", 400)
        with self.lock:
            now, ip = time.time(), self.keys("")[0][0][1]
            self.away = {k: v for k, v in self.away.items() if v[0] > now}
            for k in [k for k, v in self.away.items() if v[1] == ip][:-19]:       # begun and left: the oldest goes, nobody else has to wait
                del self.away[k]
            if len(self.away) >= 1000:
                raise Deny("te vaak begonnen met aanmelden, probeer het over een paar minuten opnieuw", 429)
        status, url = pve_call("POST", "/access/openid/auth-url", {"realm": realm, "redirect-url": site})
        parts = urllib.parse.urlsplit(url) if status == 200 and isinstance(url, str) else None
        state = dict(urllib.parse.parse_qsl(parts.query)).get("state") if parts else None
        if not state or parts.scheme not in ("https", "http"):
            raise Deny(f"Proxmox krijgt geen antwoord van de aanmelddienst van {realm} (fout {status}). Werkt aanmelden bij Proxmox zelf wel?", 503)
        with self.lock:
            self.away[self.digest(state)] = (time.time() + 600, ip)
        return {"url": url, "state": state}

    def op_ssoback(self, q):
        state, code = q.get("state"), q.get("code")
        if not all(isinstance(x, str) and re.fullmatch(r"[\x21-\x7e]{1,4096}", x) for x in (state, code)):
            raise Deny("onleesbare vraag", 400)
        with self.lock:
            end = self.away.pop(self.digest(state), (0, ""))[0]      # begun here, and only once
        if end < time.time():
            raise Deny("duurde te lang, meld je opnieuw aan", 401)
        with self.turn("openid"):
            status, data = pve_call("POST", "/access/openid/login", {"state": state, "code": code, "redirect-url": str(q.get("site") or "")})
            if status == 401:
                self.failed("openid", "aanmelden mislukt")
                raise Deny("Proxmox laat dit account niet toe. Bestaat het daar, en staat het aan?", 401)
        user = data.get("username") if status == 200 and isinstance(data, dict) else None
        if not isinstance(user, str) or not str(data.get("ticket")).startswith(f"PVE:{user}:"):
            raise Deny(f"Proxmox kan nu niemand aanmelden (fout {status})", 503)
        self.allowed(user)
        with self.lock:
            self.fails.pop(self.keys("openid")[0][0], None)
        return self.enter(user, "aangemeld via OpenID")

    def allowed(self, user):
        if user not in access_list():
            self.audit(user, "geweigerd: geen rechten op deze webinterface", True)
            raise Deny(f"je account mag hier niet in. Daarvoor heb je in Proxmox rechten op het hele cluster nodig, of een van de groepen {', '.join(ROLES)}")

    def enter(self, user, text):
        key, now = secrets.token_urlsafe(32), time.time()
        with self.lock:
            self.fails.pop(self.keys(user)[0][0], None)
            self.sessions[self.digest(key)] = {"user": user, "start": now, "last": now, "id": secrets.token_hex(4)}
        self.audit(user, text)
        return {"session": key, "user": user}

    @staticmethod
    def digest(key):
        return hashlib.sha256(str(key).encode()).hexdigest()

    def who(self, q):
        """With every question, checks the session and the rights as they are in Proxmox right now."""
        key, now = self.digest(q.get("session") or ""), time.time()
        with self.lock:
            for k, v in list(self.sessions.items()):
                if now - v["last"] > IDLE or now - v["start"] > LONGEST:
                    del self.sessions[k]
            s = self.sessions.get(key)
            if s and q.get("active"):
                s["last"] = now
        if not s:
            raise Deny("je bent afgemeld", 401)
        role = 0 if is_api(s["user"]) or is_link(s["user"]) else access_list().get(s["user"], 0)
        if not role:
            with self.lock:
                self.sessions.pop(key, None)
            self.audit(s["user"], "afgemeld: rechten zijn ingetrokken", True)
            raise Deny("je rechten zijn ingetrokken", 401)
        return s, role

    # -- questions; all of them read only
    def op_logout(self, q, s, role):
        with self.lock:
            self.sessions.pop(self.digest(q["session"]), None)
        self.audit(s["user"], "afgemeld")
        return {}

    def op_overview(self, q, s, role):
        runs = self.runs.all()
        me, inv, rows = machines(runs)
        live = next((st for st in runs[:3] if running(st)), None)
        last, load = looked(rows), host_load()
        out = {"user": s["user"], "role": role, "node": me, "utc": time.localtime().tm_gmtoff, "machines": rows, "version": VERSION,
               "nodes": [{"name": g["name"], "online": g["online"], "ip": g["ip"], **(load.get(g["name"], {}) if g["online"] else {})}
                         for g in inv if g["kind"] == "host"],
               "feat": ["agent"] + ["hosts"] * (sum(g["kind"] == "host" for g in inv) > 1), "checked": last and {"end": last}, "live": None, "other": None, "queue": show_queue(), "plans": read_plans(), "pause": ""}
        out["cluster"] = cluster_name()
        out["newer"] = newer_version() if role == 3 and calm_config()["look_for_new"] else None
        try:
            cfg = load_config()
            out["cfg"] = {k: cfg[k] for k in ("parallel", "parallel_check", "max_failures")}
            # Already on in the settings, so it applies to every run
            out["cfg"]["test_days"] = cfg["test_days"]
            out["cfg"]["always"] = [k for k in ("snapshot", "backup_first", "auto_rollback", "start_stopped") if cfg[k]] + ["extras"] * bool(set(EXTRAS) & set(cfg["extras"])) + [APPS] * (APPS in cfg["extras"]) + ["security"] * cfg["security_only"] + (["docker"] if "docker" in cfg["extras"] else []) + (
                ["reboot"] if cfg["reboot"] == "if-needed" else [])
            out["round"] = round_brief(cfg)
            out["cfg"]["fresh"], out["pause"] = duration(cfg["backup_max_age"]), cfg["pause"]
            out["rest"] = rest_view(cfg)
        except Usage as e:
            out["wrong"] = str(e) if role == 3 else HUSH
        out["odd"] = odd_line() if role == 3 else ""
        out["roll"], out["link"] = show_roll(), link_view().get("sign") if role == 3 else None
        sent = last_message() if role >= 2 else None
        out["unsent"] = {"at": sent["at"], "msg": sent["msg"] if role == 3 else "beheer kan zien wat er misging"} if sent and not sent["ok"] and not sent["seen"] and time.time() - sent["at"] < 14 * 86400 else None
        with contextlib.suppress(OSError, ValueError):
            out["bkp"] = {"off": json.loads((LOGDIR / "opslag-weg.json").read_text())}
        own = None if live else lock_held(me)
        if own and own.get("run") == "hosts" and out["roll"] and not out["roll"]["end"]:
            own = None
        if own:
            out["other"] = {"node": own.get("node"), "run": own.get("run"),
                            "gone": not any(g["online"] for g in inv if g["key"] == f"host:{own.get('node')}")}
        if live:
            out["live"] = {"run": live["run"], "mode": live["mode"], "title": live["title"], "start": live["start"], "by": live.get("by") or "CLI", "label": live.get("label") or live["title"],
                           "stop": live["stop"], "jobs": {j["key"]: self.progress(j, live["mode"]) for j in live["jobs"]}}
        return out

    @staticmethod
    def progress(j, mode):
        return {"name": j["name"], "busy": bool(j["start"] and not j["result"]), "done": bool(j["result"]),
                "pct": j["pct"], "t": verdict(j, mode)[2], "stalled": j["stalled"]}

    group = staticmethod(group_of)

    def op_runs(self, q, s, role):
        out = []
        for st in self.runs.all()[:200]:
            out.append({"run": st["run"], "mode": st["mode"], "title": st["title"], "start": st["start"], "end": st["end"],
                        "by": st.get("by") or "CLI", "label": st.get("label") or st["title"], "n": st["n"], "live": running(st), "stop": st["stop"]})
        return {"runs": out, "keep": calm_config()["log_keep"]}

    def find(self, q):
        run = str(q.get("run", ""))
        st = next((x for x in self.runs.all() if x["run"] == run), None) if RUN_ID.fullmatch(run) else None
        if not st:
            raise Deny("deze run bestaat niet meer", 404)
        return Runs.read(LOGDIR / run) if st["light"] else st

    def op_run(self, q, s, role):
        st = self.find(q)
        return {"run": st["run"], "pk": run_changes(st)[:3000], "rows": [
            {"key": j["key"], "name": j["name"], "node": j["node"], "kind": j["kind"], "s": self.group(j, st["mode"]),
             "t": verdict(j, st["mode"])[2] if j["result"] != "skipped" else explain(j["msg"], SKIPS)[1],
             "o": ("" if j["result"] == "skipped" else remark(j, st["mode"])[0] if j["result"] else "" if not j["start"]
                   else "lijkt te hangen" if j.get("stalled") else "" if j["pct"] is None else f"{j['pct']}%")} for j in st["jobs"]]}

    def op_machine(self, q, s, role):
        key = str(q.get("key", ""))
        runs = self.runs.all()
        _, inv, rows = machines(runs)
        row = next((r for r in rows if r["key"] == key), None)
        if not row:
            raise Deny("deze machine bestaat niet meer", 404)
        past = [(st, j) for st in runs for j in st["jobs"] if j["key"] == key]
        st, j = next(((a, b) for a, b in past if b["result"] or b["start"]), (None, None))
        if q.get("run"):        # the log of an earlier run
            old = self.find(q)
            st, j = next(((old, b) for b in old["jobs"] if b["key"] == key), (st, j))
        c = {**CMK, **calm_config()["checkmk"]}
        notes = [{"title": t, "detail": d, "info": i} for t, d, i in note_list((j or {}).get("warnings", []))]
        soft = soft_seen().get(key)
        log = ""
        if j:
            try:
                with (LOGDIR / st["run"] / f"{j['key'].replace(':', '-')}.log").open("rb") as f:
                    f.seek(max(0, os.fstat(f.fileno()).st_size - 40000))
                    log = f.read().decode(errors="replace")
            except OSError:
                pass
        hint = next((HINTS[t] for t in HINTS if row["why"] and explain(row["why"], SKIPS)[2] == t), [])
        mine = next((g for g in inv if g["key"] == key), {})
        return {**changes(key, [a["run"] for a, _ in past]), "soft": soft and sum(1 for x in soft["p"] if x[2]), "win": bool(soft and soft.get("win")), "row": row, "snaps": mine.get("snaps", []), "care": going_back(key, mine.get("ost", ""), mine.get("gen", "")),
                "ownsnaps": sorted(([k, t] for k, t in mine.get("times", {}).items() if not snapshot_time(k)), key=lambda x: -x[1])[:10], "notes": notes, "log": re.sub(r"[^\n\t\x20-\x7e\xa0-\uffff]", "", log), "hint": hint, "next": advice(j, st["mode"]) if j and row["s"] in ("bad", "fix") else [],
                "removed": {k: j[k] for k in ("removed", "upremoved")} if j else {},
                "live": bool(st and running(st) and not j["result"]), "last": st and {"run": st["run"], "mode": st["mode"], "start": st["start"]},
                "cmk": {"name": cmk_name(c, row)[0], "services": [[x[0], x[1], x[3]] for x in services(c, row, time.time())]},
                **({"rehearse": x[0]} if (x := rehearsal_rows([key])) else {}),
                "past": [{"run": a["run"], "mode": a["mode"], "start": a["start"], "s": self.group(b, a["mode"]),
                          "t": verdict(b, a["mode"])[2]} for a, b in past[:12]]}

    def op_config(self, q, s, role):
        out = {"defaults": DEFAULTS, "text": SETTINGS, "files": [str(f) for f in config_files()], "cluster": {}, "node": {}}
        for path, name in zip(config_files(), ("cluster", "node")):
            try:
                out[name] = one_test_days(toml(path.read_text()))
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as e:
                out["wrong"] = f"{path}: {e}"
            for k in [k for k in out[name] if name == "cluster" and k in too_new(out[name])[1]]:       # from a newer version, that is said on the overview; it stays in the file
                del out[name][k]
            for k in [k for k, v in out[name].items() if k not in DEFAULTS or type(v) is not type(DEFAULTS[k])]:       # otherwise the page cannot even show it
                del out[name][k]
                out["wrong"] = f"{path}: " + (T(f"'{k}' heeft het verkeerde type") if k in DEFAULTS else T(f"onbekende instelling '{k}'"))
            for k in ("notify", "ssh", "external", "before", "after", "must_work", "mail"):     # this may contain secrets and addresses
                if role < 3 and out[name].get(k):
                    out[name][k] = T("alleen zichtbaar voor beheer")
            if role < 3 and isinstance(out[name].get("machines"), dict):
                out[name]["machines"] = {m: {k: v for k, v in d.items() if k not in ("before", "after", "must_work")}
                                         for m, d in out[name]["machines"].items() if isinstance(d, dict)}
        if role < 3 and "wrong" in out:
            out["wrong"] = HUSH
        if role == 3:
            with contextlib.suppress(Usage):
                out["mail"] = T_all(mail_info(load_config()), ("name", "server", "from", "to", "user", "via"))
        return out

    def op_software(self, q, s, role):
        """What is on the machines, with the rules from the settings."""
        cfg, inv = calm_config(), {g["key"]: g for g in inventory()[1]}
        seen = {k: m for k, m in soft_seen().items() if k in inv}
        rows = [{"id": i, "own": x["own"], "on": x["on"], "as": sorted(x["as"])[:3], "fix": protected(i)}
                for i, x in sorted(soft_table(seen).items())]
        return {"rows": rows, "seen": len(seen), "all": sum(g["kind"] != "host" for g in inv.values()),
                "at": max((m.get("t", 0) for m in seen.values()), default=None),
                "rules": {k: cfg[k] for k in SOFT_LISTS}, "install": cfg["ensure_install"]}

    def op_round(self, q, s, role):
        return round_view(self.runs.all())

    def op_forecast(self, q, s, role):
        """What a task will probably cost, before anyone starts it."""
        cfg, runs = load_config(), self.runs.all()
        inv, rows = machines(runs)[1:]
        spec = clean_spec({**q["spec"], "act": "run"} if isinstance(q.get("spec"), dict) else None, inv)
        keys, end = set(spec["pick"]), None
        got = [r for r in rows if r["key"] in keys and reachable(r)]
        if spec["until"]:
            h, m = map(int, spec["until"].split(":"))
            y = time.localtime()
            end = next(x for x in (time.mktime((y.tm_year, y.tm_mon, y.tm_mday + d, h, m, 0, 0, 0, -1)) for d in (0, 1)) if x > time.time())
        hold = []
        if isinstance(q.get("wait"), list):      # a group and not chosen one by one: then the test group goes first
            all_ = [types.SimpleNamespace(**{**g, "template": False}) for g in inv if g["kind"] != "host"]
            late = wait_for_test(cfg, [t for t in all_ if t.key in keys], all_, set(map(str, q["wait"])))
            hold, got = [r["name"] for r in got if r["key"] in late], [r for r in got if r["key"] not in late]
        plan = forecast(got, history(runs), {**cfg, **({"parallel": spec["parallel"]} if spec["parallel"] else {})}, time.time(),
                        "reboot" in spec["flags"] or cfg["reboot"] == "if-needed", end)
        went = [p for p in plan if p["start"]]
        return {"start": time.time(), "end": max((p["end"] for p in went), default=None), "n": len(plan),
                "reboot": [p["name"] for p in plan if p["reboot"]], "late": [p["name"] for p in plan if not p["start"]], "hold": hold,
                "pairs": pair_trouble(rows, inv, keys) if cfg["pair_check"] else []}

    def op_planning(self, q, s, role):
        rules = ("noupdate", "canary", "last", "snapshot", "backup-first", "important")
        try:
            pause = load_config()["pause"]
        except Usage:
            pause = ""
        return {"plans": read_plans(), "odd": odd_timers(), "pause": pause, "tags": [
            {"key": g["key"], "name": g["name"], "tags": t} for g in inventory()[1]
            if (t := [x for x in g["tags"] if x in rules or x.startswith("group-")])]}

    def op_apiview(self, q, s, role):
        if role < 3:
            raise Deny("daar heb je geen rechten voor")
        return {**api_view(), "tags": sorted({t for g in inventory()[1] if g["kind"] != "host" for t in g["tags"]})}

    def op_linkview(self, q, s, role):
        if role < 3:
            raise Deny("daar heb je geen rechten voor")
        return link_view()

    def op_access(self, q, s, role):
        me, inv = inventory()
        ip = next((g["ip"] for g in inv if g["key"] == f"host:{me}"), "")
        out = {"node": me, "ip": ip, "url": web_url(), "since": self.started, "version": VERSION, "role": role,
               "groups": ROLES, "idle": IDLE // 60}
        if role == 3:
            with self.lock:
                out["sessions"] = [{"user": v["user"], "start": v["start"], "last": v["last"], "me": v is s}
                                   for v in self.sessions.values()]
            out["people"] = [[u, r, why] for u, (r, why) in sorted(access_who().items())]
            out["pve"] = calm_config()["proxmox_roles"]
            out["newest"] = {**newest_shown(read_json(NEWER, {})), "on": calm_config()["look_for_new"]}
            out["log"] = []
            try:
                for x in web_log_tail():
                    try:
                        out["log"].insert(0, json.loads(x))
                    except ValueError:
                        pass
            except OSError:
                pass
        return out

    def op_checkmk(self, q, s, role):
        cfg, now, draft = calm_config(), time.time(), q.get("draft")
        if draft is not None:       # shows what new rules would do, without saving anything
            try:
                if not isinstance(draft, dict):
                    raise Usage("verkeerd soort waarde")
                cmk_check(draft)
            except Usage as e:
                raise Deny(str(e), 400) from None
            cfg["checkmk"] = draft
        c, runs = {**CMK, **cfg["checkmk"]}, self.runs.all()
        me, _, rows = machines(runs)
        last, out = looked(rows), []
        try:
            seen = CMK_SEEN.stat().st_mtime
        except OSError:
            seen = None
        named, double = cmk_rows(c, me, rows, now)
        for r, name, fixed, svc in named:
            out.append({"key": r["key"], "id": r["id"], "name": r["name"], "cmk": name, "fixed": fixed, "dup": name in double and bool(svc),
                        "own": r["key"] == f"host:{me}", "services": [[*x[:2], x[3], cmk_line(x)] for x in svc]})
        return {"on": cmk_plugin()[1].exists(), "rows": out, "rules": [[k, CMK_TEXT[k], c[k], CMK[k]] for k in CMK_TEXT],
                "agent": cmk_plugin()[0].is_dir(), "node": me, "via": home_node(), "seen": seen, "last": last,
                "stale": last is None or now - last > duration(c["max_age"])}

    def op_mayupload(self, q, s, role):
        if s["user"] != "root@pam":
            raise Deny("alleen root@pam kan een nieuwe versie plaatsen")
        return {}

    OPEN = {"realms": op_realms, "login": op_login, "code": op_code, "sso": op_sso, "ssoback": op_ssoback}
    CLOSED = {"round": op_round, "forecast": op_forecast, "logout": op_logout, "overview": op_overview, "runs": op_runs, "run": op_run, "machine": op_machine,
              "config": op_config, "software": op_software, "planning": op_planning, "access": op_access, "checkmk": op_checkmk,
              "mayupload": op_mayupload, "apiview": op_apiview, "linkview": op_linkview}

    def act(self, op, q):
        """Everything that changes something goes to the executing part, after checking the rights."""
        s, role = self.who(q)
        if role < role_for(op, q):
            self.audit(s["user"], f"geweigerd: {op}, te weinig rechten", True)
            raise Deny("daar heb je geen rechten voor")
        return self.pass_on(op, {k: v for k, v in q.items() if k not in ("session", "active")}, s["user"])

    def pass_on(self, op, q, user):
        try:
            a = ask_unix(DO_SOCK, {**q, "op": op, "user": user}, SLOW_OPS.get(op, 125))
        except (OSError, ValueError):
            raise Deny("het uitvoerdeel antwoordt niet, kijk op de node: systemctl status nightshift-do", 503) from None
        text = a.pop("audit", None)
        if a.get("code") != 200:
            self.audit(user, f"mislukt: {op}, {a.get('error')}", True)
        elif text:
            self.audit(user, text)
        return a

    # Names and data of the user: those must never go through the translation
    RAW = ("pw", "people", "name", "names", "key", "id", "user", "by", "node", "nodes", "cluster", "tags", "os", "kind", "host", "argv", "spec", "ip", "url", "secret", "sign", "only", "from", "hook", "routes", "group", "groups", "session",
           "realm", "as", "own", "backups", "snaps", "run", "file", "version", "on", "draft", "values", "defaults", "state", "s", "mode", "act", "docker", "agents", "stats", "late", "reboot", "pk", "ready", "done", "st", "kort", "vast", "off", "raw", "pause", "rest")

    def answer(self, q):
        if isinstance(q, dict) and q.get("op") == "api":        # has fixed words of its own, so not through the translation
            self.here.ip = str(q.get("ip") or "")
            return self.api.answer(q)
        a = self.reply(q)
        if isinstance(q, dict) and q.get("op") in ("config", "software"):     # values and names of the user, only an error is text
            return {k: T_all(v) if k in ("error", "wrong", "text") else v for k, v in a.items()}
        return T_all(a, self.RAW)

    def reply(self, q):
        """One question; always returns {"code": .., ...} and leaks no internal errors."""
        self.here.ip = str(q.get("ip") or "") if isinstance(q, dict) else ""
        try:
            if not isinstance(q, dict):
                raise Deny("onleesbare vraag", 400)
            op = str(q.get("op"))
            if op in self.OPEN:
                return {"code": 200, **self.OPEN[op](self, q)}
            if op in NEEDS:
                return self.act(op, q)
            if op not in self.CLOSED:
                raise Deny("onbekende vraag", 404)
            return {"code": 200, **self.CLOSED[op](self, q, *self.who(q))}
        except Deny as e:
            return {"code": e.code, "error": str(e), **({"changed": True} if isinstance(e, Changed) else {})}
        except BadConfig:
            return {"code": 500, "error": HUSH}
        except Usage as e:
            return {"code": 500, "error": str(e)}
        except Fail as e:
            return {"code": 503, "error": str(e)}
        except Exception:
            traceback.print_exc()       # to the journal, without the question itself
            return {"code": 500, "error": "interne fout, zie: journalctl -u nightshift-gate"}


def peer_uid(sock):
    if not hasattr(socket, "SO_PEERCRED"):
        return None
    return struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


# ------------------------------------------------------------------ planning: every schedule is a systemd timer
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def plan_files(n, own=NEW):
    name = own + (f"-plan-{n}" if n else "")
    base = ETC / "systemd/system"
    return name, base / f"{name}.service", base / f"{name}.timer"


def cal_later(nth, after):
    """[(years, months, first day, last day)] in which the nth weekday of a month falls, a number of days later. Seven days each time, so
    the weekday itself picks the right one. Past the 28th it runs into the next month, and that differs per month and in a leap year."""
    out, more = [], {}
    for n in sorted(nth):
        if 0 < n and 7 * n + after <= 28:
            out.append(("*", "*", 7 * n - 6 + after, 7 * n + after))
            continue
        if n < 0 and after > 6:         # counted from the last day of the month, so always the same days of the next one
            out.append(("*", "*", after - 6, after))
            continue
        for m, leap in [(m, False) for m in range(1, 13)] + [(2, True)]:
            size = 29 if leap else calendar.mdays[m]
            a = (size - 6 if n < 0 else 7 * n - 6) + after
            years = "*" if m != 2 else "2000/4" if leap else "2001/4,2002/4,2003/4"
            for month, x, y in ((m, a, min(a + 6, size)), (m % 12 + 1, max(a - size, 1), a + 6 - size)):
                if x <= y:
                    more.setdefault((years, x, y), []).append(month)
    return out + [(years, ",".join(f"{m:02d}" for m in sorted(got)), x, y) for (years, x, y), got in more.items()]


def cal_shift(days, after):
    return sorted({(d + after) % 7 for d in days})


def cal_word(days, nth, after):
    """The same in the notation of the command line: 2-tue+3."""
    return ",".join(f"{'last' if n < 0 else n}-{DAYS[d].lower()}+{after}" for n in sorted(nth) for d in sorted(days))


def cal_lines(days, at, dates=(), nth=(), after=0):
    """What systemd has to know. dates: days of the month, -1 is the last one. nth: only the first, second... of those weekdays in a month, -1 is the last.
    after: so many days after that weekday."""
    if after:
        week = "" if len(set(days)) == 7 else ",".join(DAYS[d] for d in cal_shift(days, after)) + " "
        return [f"{week}{years}-{months}-{x:02d}{f'..{y:02d}' if y > x else ''} {at}" for years, months, x, y in cal_later(nth, after)]
    if dates:
        some = ",".join(f"{d:02d}" for d in sorted(dates) if d > 0)
        return [f"*-*-{some} {at}"] * bool(some) + [f"*-*~01 {at}"] * (-1 in dates)
    week = "" if len(set(days)) == 7 else ",".join(DAYS[d] for d in sorted(set(days))) + " "
    if nth:
        some = ",".join(f"{7 * n - 6:02d}..{7 * n:02d}" for n in sorted(nth) if n > 0)
        return [f"{week}*-*-{some} {at}"] * bool(some) + [f"{week}*-*~07/1 {at}"] * (-1 in nth)
    return [f"{week}*-*-* {at}" if week else at]


def cal_gap(days, at, dates=(), nth=(), after=0, today=None):
    """Where the clock moves forward one hour does not exist, and systemd then skips that whole day: [the line that starts it an hour later that day]."""
    h, m = map(int, at.split(":"))
    y, mon, day = today or time.localtime()[:3]
    for n in range(366):
        if time.localtime(time.mktime((y, mon, day + n, h, m, 0, 0, 0, -1)))[3:5] == (h, m):
            continue
        d = time.localtime(time.mktime((y, mon, day + n, 12, 0, 0, 0, 0, -1)))
        size = calendar.monthrange(d.tm_year, d.tm_mon)[1]
        week = lambda x: set(range(size - 6, size + 1)) if x < 0 else set(range(7 * x - 6, 7 * x + 1))
        that = week(-1 if d.tm_mday > size - 7 else (d.tm_mday + 6) // 7)       # the clock changes on the last Sunday of a month, or on the second: the same every year
        new = f"{(h + 1) % 24:02d}:{m:02d}"
        if after:
            if d.tm_wday not in cal_shift(days, after):
                return []
            hits = ((years, sorted(that & set(range(x, y + 1)))) for years, months, x, y in cal_later(nth, after) if months == "*" or f"{d.tm_mon:02d}" in months.split(","))
            return [f"{DAYS[d.tm_wday]} {years}-{d.tm_mon:02d}-{','.join(f'{x:02d}' for x in some)} {new}" for years, some in hits if some]
        if dates:
            that &= {size if x < 0 else x for x in dates}
        elif d.tm_wday not in days:
            return []
        elif nth:
            that &= set().union(*map(week, nth))
        return [f"{DAYS[d.tm_wday]} *-{d.tm_mon:02d}-{','.join(f'{x:02d}' for x in sorted(that))} {new}"] * bool(that)
    return []


def cal_unit(lines, gap, word=""):
    """The lines of a timer. The one for summer time has a space, so nobody takes it for a moment that somebody chose."""
    return (f"# {word}\n" if word else "") + "".join(f"OnCalendar={x}\n" for x in lines) + "".join(f"# the night the clock moves forward\nOnCalendar = {x}\n" for x in gap)


def cal_read(text):
    """The same the other way around: {days, time, dates, nth, after}. An error if someone wrote something else there."""
    out = {"days": list(range(7)), "time": "", "dates": [], "nth": [], "after": 0}
    lines = re.findall(r"^OnCalendar=(.*)$", text, re.M)
    if lines and (word := re.search(r"^# (\S+\+\d+)$", text, re.M)):      # the lines alone do not tell this any more, but they have to match
        out = {**(moments(word[1]) or out), "time": lines[0][-5:]}
        if lines != cal_lines(out["days"], out["time"], (), out["nth"], out["after"]):
            raise ValueError(text)
        return out
    for line in lines:
        week, days, at = re.fullmatch(r"(?:([A-Za-z,]+) )?(?:(\S+) )?(\d\d:\d\d)", line).groups()
        out["time"] = at
        if week:
            out["days"] = [DAYS.index(d) for d in week.split(",")]
        if days == "*-*~01":
            out["dates"].append(-1)
        elif days == "*-*~07/1":
            out["nth"].append(-1)
        elif days and ".." in days:
            out["nth"] += [int(x.split("..")[1]) // 7 for x in days[4:].split(",")]
        elif days and days != "*-*-*":
            out["dates"] += [int(x) for x in days[4:].split(",")]
    if not lines or sorted(cal_lines(out["days"], out["time"], out["dates"], out["nth"])) != sorted(x.replace(" *-*-* ", " ") if x.startswith("*") else x for x in lines) and not (
            len(lines) == 1 and lines[0] == f"*-*-* {out['time']}"):
        raise ValueError(text)
    return out


def cal_text(p):
    """In words: when this schedule runs."""
    if p.get("dates"):
        some = [str(d) for d in sorted(p["dates"]) if d > 0]
        return (f"dag {join_names(some)} van de maand" if some else "") + (" en de laatste dag" if some and -1 in p["dates"] else "de laatste dag van de maand" if -1 in p["dates"] else "")
    if p.get("after"):
        first = "de updatedag van Microsoft" if (p["days"], p["nth"]) == ([1], [2]) else f"de {cal_text({**p, 'after': 0})}"
        return f"{p['after']} {'dag' if p['after'] == 1 else 'dagen'} na {first}"
    days = "elke dag" if len(set(p["days"])) == 7 else ", ".join(DAGEN_VOL[d] for d in sorted(set(p["days"])))
    return f"{join_names([NTH[n] for n in sorted(p['nth'], key=lambda n: n % 9)])} {days} van de maand" if p.get("nth") else days


NTH = {1: "eerste", 2: "tweede", 3: "derde", 4: "vierde", -1: "laatste"}


def read_plans(own=NEW):
    """[{id, on, days, time, dates, nth, after, argv, spec}]; spec is None if the schedule cannot be expressed in choices."""
    out = []
    for tim in (ETC / "systemd/system").glob(f"{own}*.timer"):
        m = re.fullmatch(own + r"(?:-plan-(\d{1,3}))?", tim.stem)
        if not m:
            continue
        n = int(m[1] or 0)
        try:
            cmd = re.search(r"^ExecStart=(.*)$", plan_files(n, own)[1].read_text(), re.M)[1]
            at = cal_read(tim.read_text())
            words = shlex.split(cmd.replace("%%", "%").replace("$$", "$"))[1:]
            argv = (words[1:] if words[0] == "-I" else words)[1:]
        except (OSError, TypeError, ValueError, IndexError, AttributeError):
            continue
        out.append({"id": n, "on": os.path.lexists(ETC / f"systemd/system/timers.target.wants/{tim.name}"),
                    **at, "argv": argv, "spec": spec_from(argv)})
    return sorted(out, key=lambda p: p["id"])


def odd_timers(own=NEW):
    """Timers that were changed by hand and cannot be understood here: leave them and report them."""
    known = {p["id"] for p in read_plans(own)}
    out = []
    for tim in sorted((ETC / "systemd/system").glob(f"{own}*.timer")):
        m = re.fullmatch(own + r"(?:-plan-(\d{1,3}))?", tim.stem)
        if m and int(m[1] or 0) not in known:
            out.append(int(m[1] or 0))
    return out


def write_plan(n, days, at, argv, on=True, dates=(), nth=(), after=0):
    PLAN_OFF.unlink(missing_ok=True)
    name, svc, tim = plan_files(n)
    me = safe_script(public=False)
    args = " ".join(shlex.quote(x).replace("%", "%%").replace("$", "$$") for x in argv)
    when_ = cal_unit(cal_lines(days, at, dates, nth, after), cal_gap(days, at, dates, nth, after), cal_word(days, nth, after) if after else "")
    svc.write_text("[Unit]\nDescription=nightshift\nWants=network-online.target\nAfter=network-online.target pve-guests.service\n\n"
                   f"[Service]\nType=oneshot\nExecStart={sys.executable} -I {me} {args}\n")
    tim.write_text(f"[Unit]\nDescription=nightshift\n\n[Timer]\n{when_}\n[Install]\nWantedBy=timers.target\n")
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    if on:
        subprocess.run(["systemctl", "enable", "--quiet", f"{name}.timer"], check=True)
        subprocess.run(["systemctl", "restart", f"{name}.timer"], check=True)
    else:
        subprocess.run(["systemctl", "disable", "--quiet", "--now", f"{name}.timer"], stderr=subprocess.DEVNULL)


def drop_plan(n):
    name, svc, tim = plan_files(n)
    subprocess.run(["systemctl", "disable", "--quiet", "--now", f"{name}.timer"], stderr=subprocess.DEVNULL)
    svc.unlink(missing_ok=True)
    tim.unlink(missing_ok=True)
    subprocess.run(["systemctl", "daemon-reload"])


def no_plans():
    """Remembers that the planning is empty on purpose, otherwise a new version puts the daily check back."""
    if not read_plans():
        LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        PLAN_OFF.touch(mode=0o600)


def moments(text):
    """mon,thu: every week. 1,15,last: days of the month. 2-tue or last-sun: which one of the month. 2-tue+3: three days after that."""
    parts, week = text.lower().split(","), {d.lower(): i for i, d in enumerate(DAYS)}
    if all(x in week for x in parts):
        return {"days": sorted({week[x] for x in parts}), "dates": [], "nth": [], "after": 0}
    if all(x == "last" or x.isdigit() and 1 <= int(x) <= 31 for x in parts):
        return {"days": list(range(7)), "dates": sorted({-1 if x == "last" else int(x) for x in parts}), "nth": [], "after": 0}
    got = [re.fullmatch(r"([1-4]|last)-([a-z]{3})(?:\+([1-9]|1\d|2[0-8]))?", x) for x in parts]
    if all(m and m[2] in week and m[3] == got[0][3] for m in got):
        days, nth = {week[m[2]] for m in got}, {-1 if m[1] == "last" else int(m[1]) for m in got}
        if len(got) == len(days) * len(nth):        # 1-mon,3-tue would become four moments
            return {"days": sorted(days), "dates": [], "nth": sorted(nth), "after": int(got[0][3] or 0)}
    return None


def cmd_timer(argv):
    plans, odd = read_plans(), odd_timers()
    if not argv:
        for n in odd:
            print(f"  eigen aanpassing in {plan_files(n)[2]}, die blijft zoals hij is")
        if not plans and not odd:
            print("Geen planning ingesteld. Instellen: nightshift timer 06:00 run all")
        if now := paused(load_config()):
            print(rest_line(now))
        for p in plans:
            days = T(cal_text(p)) if p["dates"] or p["nth"] or len(p["days"]) == 7 else " ".join(T(DAGEN[d]) for d in p["days"])
            print(f"  {p['time']}  {days:<21} {'' if p['on'] else T('(uit)') + ' '}nightshift {shlex.join(p['argv'])}")
        return 0
    if argv == ["off"]:
        for n in [p["id"] for p in plans] + odd:
            drop_plan(n)
        no_plans()
        n = len(plans) + len(odd)
        print("Planning uitgezet." if n < 2 else f"Planning uitgezet, {n} schema's verwijderd.")
        return 0
    at, argv, moment = argv[0], argv[1:], {"days": list(range(7)), "dates": [], "nth": [], "after": 0}
    if argv and argv[0] not in ("run", "check", "reboot"):
        moment = moments(argv.pop(0))
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at) or len(argv) < 2 or argv[0] not in ("run", "check", "reboot") or not moment:
        raise Usage("gebruik: nightshift timer 06:00 run all, of met dagen ertussen: mon,thu of 1,15,last of 2-tue of 2-tue+3")
    argv = [at, *argv]
    cmd_run(argv[1], argv[2:], proof=True)        # report a mistake now, not tonight
    # The same command gets a new time, another one is added: so the daily check stays
    same = next((p["id"] for p in plans if p["argv"] == argv[1:]), None)
    used = {p["id"] for p in plans} | set(odd)
    write_plan(same if same is not None else next(i for i in range(1000) if i not in used), moment["days"], at, argv[1:], True, moment["dates"], moment["nth"], moment["after"])
    print(f"Ingesteld: {cal_text(moment)} om {at} 'nightshift {' '.join(argv[1:])}' vanaf deze node.")
    return 0


DAGEN = ("ma", "di", "wo", "do", "vr", "za", "zo")
DAGEN_VOL = ("maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag")


# ------------------------------------------------------------------ tasks from the web interface
# A task is always a choice from fixed possibilities (spec), never a command or free text.
SPEC_ACTS = ("check", "run", "reboot", "repair", "remove", "agent", "upgrade")
SPEC_FLAGS = {"snapshot": "--snapshot", "backup_first": "--backup", "reboot": "--reboot", "with_backup": "--with-backup",
              "security": "--security-only", "auto_rollback": "--auto-rollback", "start_stopped": "--start-stopped", "extras": "--extras", "docker": "--extras", "apps": "--extras", "now": "--restart", "rest_now": "--rest-now", "backup_always": "--backup-always"}
SPEC_OS = {"linux": "Linux", "windows": "Windows", "host": "Proxmox-hosts"}


def clean_spec(q, inv, acts=SPEC_ACTS):
    """Checks every part of a task and returns a clean copy."""
    def names(value, allowed, most=2000):
        if not isinstance(value, list) or len(value) > most or any(not isinstance(x, str) or x not in allowed for x in value):
            raise Deny("ongeldige opdracht", 400)
        return list(dict.fromkeys(value))
    if not isinstance(q, dict) or q.get("act") not in acts:
        raise Deny("ongeldige opdracht", 400)
    spec = {"act": q["act"], "pick": names(q.get("pick") or [], {g["key"] for g in inv}),
            "os": names(q.get("os") or [], SPEC_OS), "nodes": names(q.get("nodes") or [], {g["name"] for g in inv if g["kind"] == "host"})}
    # added (restart: also when not needed) and removed; the group itself stays a group, so the test group keeps applying
    spec["also"], spec["skip"] = (names(q.get(w) or [], {g["key"] for g in inv}) for w in ("also", "skip"))
    spec["flags"] = names(q.get("flags") or [], SPEC_FLAGS) if spec["act"] in ("run", "repair", "agent", "check") else []
    if spec["act"] == "check":      # looking changes nothing, so the rest means nothing there
        spec["flags"] = [f for f in spec["flags"] if f in ("start_stopped", "apps")]
    if (spec["act"] == "agent") != ("now" in spec["flags"]) and spec["flags"]:
        raise Deny("ongeldige opdracht", 400)
    if spec["act"] == "repair":
        spec["flags"] = [f for f in spec["flags"] if f == "reboot"]
    spec["remove"] = []
    if spec["act"] in ("run", "remove") and q.get("remove"):
        if not isinstance(q["remove"], list) or len(q["remove"]) > 50:
            raise Deny("ongeldige opdracht", 400)
        try:
            check_names("remove", q["remove"])
        except Usage as e:
            raise Deny(str(e), 400) from None
        spec["remove"] = list(dict.fromkeys(q["remove"]))
    if spec["act"] == "remove" and q.get("rest"):       # single containers: ["number|name"]
        rest = q["rest"]
        if not isinstance(rest, list) or len(rest) > 300 or not all(isinstance(x, str) and re.fullmatch(r"\d{1,9}\|[A-Za-z0-9][\w.-]{0,127}", x, re.A) for x in rest):
            raise Deny("ongeldige opdracht", 400)
        spec["rest"] = list(dict.fromkeys(rest))
        spec["pick"] = names(list(dict.fromkeys(x.split("|")[0] for x in rest)), {g["key"] for g in inv if g["kind"] != "host"})
        spec["remove"], spec["also"], spec["skip"] = [CONTAINERS], [], []
    elif CONTAINERS in spec["remove"]:
        raise Deny("ongeldige opdracht", 400)
    par = q.get("parallel")
    if par is not None and (type(par) is not int or not 1 <= par <= 32):
        raise Deny("ongeldig aantal tegelijk", 400)
    spec["parallel"] = par
    until = q.get("until") or None
    if until is not None and not (isinstance(until, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", until)):
        raise Deny("ongeldige eindtijd", 400)
    spec["until"] = until
    if q.get("group") is True:      # single numbers that were asked for as a group: the test group goes first then too
        spec["group"] = True
    if spec["pick"]:
        spec["os"], spec["nodes"] = [], []
    elif not spec["os"]:
        raise Deny("kies eerst welke machines", 400)
    if spec["act"] in ("reboot", "remove", "agent") and has_hosts(spec):
        raise Deny("dit gaat niet bij Proxmox-hosts", 400)
    if spec["act"] == "remove" and not spec["remove"]:
        raise Deny("kies eerst wat er weg moet", 400)
    if spec["act"] == "upgrade" and (not spec["pick"] or spec["also"] or any(g["kind"] not in ("lxc", "vm") for g in inv if g["key"] in spec["pick"])):
        raise Deny("een nieuwe hoofdversie kan alleen bij machines van Proxmox die je zelf kiest", 400)
    return spec


def has_hosts(spec):
    return "host" in spec["os"] or any(isinstance(k, str) and k.startswith("host:") for w in ("pick", "also") for k in spec.get(w) or [])


def spec_argv(spec):
    words, no = list(spec["pick"]), []
    guests = [o for o in spec["os"] if o != "host"]
    look = spec["act"] == "check" and len(guests) == 2      # looking is also fine for what is not recognised
    if spec["nodes"]:
        words += [f"node:{n}" for n in spec["nodes"]] if guests else []
        no = [o for o in ("linux", "windows", "onbekend") if o not in guests] if guests and not look else []
        words += [f"host:{n}" for n in spec["nodes"]] if "host" in spec["os"] else []
    elif spec["os"]:
        words += (["all"] if look else guests) + (["host"] if "host" in spec["os"] else [])
    also = spec.get("also") or []
    words = [k for k in words if k not in also] + (also if spec["act"] != "reboot" else [])
    no += spec.get("skip") or []
    argv = [spec["act"], *([",".join(spec["remove"])] if spec["act"] == "remove" else []), *words]
    argv += ["--also", *also] if also and spec["act"] == "reboot" else []
    argv += ["--not", *no] if no else []
    more = ["all" if f == "extras" else f for f in ("extras", "docker", "apps") if f in spec["flags"] and not (f == "docker" and "extras" in spec["flags"])]
    argv += [SPEC_FLAGS[f] for f in spec["flags"] if SPEC_FLAGS[f] != "--extras"] + (["--extras", ",".join(more)] if more else [])
    if spec.get("rest"):
        here = [x.replace("|", ":", 1) for x in spec["rest"] if x.split("|")[0] in spec["pick"]]
        argv += ["--containers", *here]
    if spec["act"] == "run" and spec["remove"]:
        argv += ["--remove", ",".join(spec["remove"])]
    argv += ["--parallel", str(spec["parallel"])] if spec["parallel"] else []
    return argv + (["--until", spec["until"]] if spec.get("until") else [])


def spec_from(argv):
    """The choices behind a schedule, or None if it was made on the command line and holds more than that."""
    try:
        if argv[0] not in ("check", "run", "reboot"):
            return None
        a = run_parser(argv[0]).parse_intermixed_args(argv[1:])
        t = a.targets
        if getattr(a, "remove", None) and {"all", "none"} & set(a.remove.split(",")):
            return None
        guests = {"linux", "windows"} if "all" in t else {x for x in t if x in ("linux", "windows")}
        nodes = list(dict.fromkeys(x[5:] for x in t if x.startswith(("node:", "host:"))))
        if any(x.startswith("node:") for x in t):
            guests = {"linux", "windows"} - set(a.no)
        spec = {"act": argv[0], "pick": [], "nodes": nodes, "remove": (getattr(a, "remove", None) or "").split(",") if getattr(
                    a, "remove", None) else [], "parallel": a.parallel, "until": a.until,
                "os": [o for o in SPEC_OS if o in guests or o == "host" and any(x.startswith("host") for x in t)],
                "flags": [f for f in SPEC_FLAGS if argv[0] in ("run", "check") and (({"extras": "all"}.get(f, f) in (a.extras or "").split(",")) if SPEC_FLAGS[f] == "--extras" else getattr(a, f, False))]}
        same = lambda v: {k: sorted(x) if isinstance(x, list) else x for k, x in vars(v).items()}
        back = run_parser(argv[0]).parse_intermixed_args(spec_argv(spec)[1:])
        return spec if same(back) == same(a) else None
    except (Usage, IndexError, SystemExit):
        return None


def spec_label(spec, inv):
    if spec.get("rest"):
        name = {g["key"]: g["name"] for g in inv}
        if len(spec["rest"]) <= 3:
            return ", ".join(f"{n} ({name.get(k, k)})" for k, n in (x.split("|") for x in spec["rest"]))
        return f"{len(spec['rest'])} restcontainers"
    if spec["pick"]:
        got = [g for g in inv if g["key"] in set(spec["pick"])]
        if len(got) <= 3:
            return ", ".join(g["name"] for g in got)
        count = {o: sum(g["os"] == o for g in got) for o in (*SPEC_OS, "onbekend")}
        return ", ".join(f"{n} {SPEC_OS.get(o, 'overige')}" for o, n in count.items() if n)
    more = [f", {word} " + (", ".join(g["name"] for g in got) if len(got) <= 3 else f"{len(got)} machines")
            for word, w in (("ook", "also"), ("zonder", "skip")) for got in [[g for g in inv if g["key"] in (spec.get(w) or [])]] if got]
    return join_names(SPEC_OS[o] for o in spec["os"]) + (f" op {', '.join(spec['nodes'])}" if spec["nodes"] else "") + "".join(more)


# Who may do what: 1 view, 2 operate, 3 manage. What is not listed here nobody may do.
NEEDS = {"agentplan": 3, "hostplan": 3, "hostready": 3, "hostgo": 3, "hoststop": 3, "start": 2, "stop": 2, "queue": 2, "task": 2, "rollback": 3, "cleanup": 3, "configset": 3, "plan": 3, "plandel": 3, "pause": 3,
         "tag": 3, "pair": 3, "release": 3, "waves": 3, "roundact": 3, "approve": 2, "checkmkset": 3, "notifytest": 3, "mailset": 3, "mailseen": 2, "upload": 3, "newer": 3, "renew": 3, "power": 2, "extbackup": 2, "apiset": 3, "linkset": 3, "rehearse": 2, "rehearsals": 2}


def role_for(op, q):
    if op == "start":
        s = q.get("spec")
        try:
            if s.get("remove"):         # also when it happens during updating
                return 3
            guests_only = not has_hosts(s) if s["act"] in ("run", "repair") else s["act"] in ("check", "reboot")
            return 2 if guests_only else 3
        except (TypeError, KeyError, AttributeError):
            return 3
    return 3 if op == "stop" and q.get("force") or op == "power" and q.get("hard") else NEEDS[op]


# ------------------------------------------------------------------ web interface: the executing part
# A service of its own, only reachable for root. Checks once more who may do what and only knows NEEDS.
DO_RUN = Path(os.environ.get("PVU_DORUN", "/run/nightshift-do"))
DO_SOCK = DO_RUN / "do.sock"


def toml_value(v):
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{json.dumps(k)} = {toml_value(x)}" for k, x in v.items()) + " }"
    return json.dumps(v, ensure_ascii=False)


def toml_section(k, d):
    lines = [f"[{k}]", *(f"{toml_key(a)} = {toml_value(b)}" for a, b in d.items() if not isinstance(b, dict))]
    for a, b in d.items():
        if isinstance(b, dict) and b:
            lines += [f"[{k}.{toml_key(a)}]", *(f"{toml_key(x)} = {toml_value(y)}" for x, y in b.items())]
    return "\n".join(lines)


def toml_key(k):
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k, ensure_ascii=False)


def toml_part(text):
    try:
        return toml(text)
    except ValueError:
        return None


def toml_edit(text, values):
    """Changes only the settings named and leaves the rest, comments included. None = remove."""
    old = toml(text)
    want = {k: v for k, v in {**old, **values}.items() if v is not None and v != {}}
    lines = text.splitlines()
    for k, v in values.items():
        if isinstance(DEFAULTS[k], dict):
            keep, inside, at = [], False, None
            for line in lines:
                if line.lstrip().startswith("["):
                    inside = bool(re.match(rf"\s*\[\s*\"?{k}\"?\s*[\].]", line))
                    at = len(keep) if inside and at is None else at
                if not inside or line.lstrip().startswith("#"):         # a comment stays, also the one that belongs to the next section
                    keep.append(line)
            at = len(keep) if at is None else at
            new = toml_section(k, v).split("\n") if v else []
            lines = keep[:at] + [""] * bool(at and keep[at - 1].strip()) + new + [""] * bool(new and keep[at:]) + keep[at:]
            continue
        end = next((i for i, x in enumerate(lines) if x.lstrip().startswith("[")), len(lines))
        at = [i for i in range(end) if re.match(rf"\s*\"?{k}\"?\s*=", lines[i])]
        new = [] if v is None else [f"{k} = {toml_value(v)}"]
        if at:
            stop = next((j for j in range(at[0] + 1, end + 1) if toml_part("\n".join(lines[at[0]:j])) == {k: old[k]}), at[0] + 1)     # a list over several lines
            lines[at[0]:stop] = new
        else:
            top = end
            while end < len(lines) and top and lines[top - 1].lstrip().startswith("#"):       # the comment above a section belongs to it
                top -= 1
            end = top if top and not lines[top - 1].strip() else end
            while end and not lines[end - 1].strip():
                end -= 1
            lines[end:end] = new
    out = "\n".join(lines).strip("\n") + "\n"
    try:
        if toml(out) == want:
            return out
    except ValueError:
        pass
    # Unusually formatted file: then write everything again, the old one stays next to it
    flat = [f"{k} = {toml_value(v)}" for k, v in want.items() if not isinstance(v, dict)]
    out = "\n".join([*flat, *("\n" + toml_section(k, v) for k, v in want.items() if isinstance(v, dict))]) + "\n"
    if toml(out) != want:       # never save anything other than what was asked
        raise ValueError("deze waarde kan niet worden bewaard")
    return out


# ------------------------------------------------------------------ queue
# Tasks waiting for the active run. Kept on disk, so placing a new version erases nothing.
# After a restart of the node the queue is empty: by then nobody expects anything to start.
QUEUE_MAX, QUEUE_OLD = 20, 24 * 3600


def boot_mark():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def read_queue():
    try:
        d = json.loads((LOGDIR / "wachtrij.json").read_text())
        if d["boot"] == boot_mark() and isinstance(d["items"], list):
            return d
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"boot": boot_mark(), "items": [], "paused": "", "note": "", "seen": ""}


def show_queue():
    """What the screen may see."""
    d = read_queue()
    return {"paused": d["paused"], "note": d["note"], "items": [
        {"id": x["id"], "act": x["spec"]["act"], "label": x["label"], "n": len(x["spec"]["pick"]), "by": x["user"], "role": role_for("start", {"spec": x["spec"]}),
         "at": x["at"], **({"begun": True} if x.get("begun") else {})} for x in d["items"]]}


def touches_commands(new, old):
    """Does this change a command of your own? Those run as root on the machines."""
    def own(d):
        d = d if isinstance(d, dict) else {}
        return {m: x for m, v in d.items() if isinstance(v, dict) and (x := {k: v[k] for k in ("before", "after") if k in v})}
    return any(k in new and (new[k] or "") != (old.get(k) or "") for k in ("before", "after")) or (
        "machines" in new and own(new["machines"]) != own(old.get("machines")))


EXT_TAGS = threading.Lock()


def set_tags(g, tags):
    """Sets the tags of a machine in Proxmox. Returns the error message, or nothing if it went well."""
    if g["kind"] == "ext":      # there they are behind the address, in the settings
        with EXT_TAGS:
            try:
                ext_address(g["name"], " ".join([outsiders()[g["name"]].split()[0], *tags]))
                return ""
            except (OSError, ValueError, KeyError, Fail, Usage) as e:
                return str(e) if not isinstance(e, KeyError) else "onbekende fout"
    r = subprocess.run(["pvesh", "set", f"/nodes/{g['node']}/{'lxc' if g['kind'] == 'lxc' else 'qemu'}/{g['key']}/config",
                        *(["--tags", ";".join(tags)] if tags else ["--delete", "tags"])], capture_output=True, text=True, timeout=60)
    return r.stderr.strip()[:200] or "onbekende fout" if r.returncode else ""


def task_of(d):
    """Which task from the screen belongs to this run."""
    try:
        return json.loads((d / "plan.json").read_text()).get("task")
    except (OSError, ValueError):
        return None


class Doer:
    def __init__(self):
        self.lock, self.tasks, self.ended = threading.Lock(), {}, {}
        self.qlock = threading.RLock()      # held briefly, so adding never waits for a run that is starting
        self.news = News(self)
        self.dead = None

    # -- queue
    def queue_loop(self):
        while True:
            time.sleep(float(os.environ.get("PVU_POLL", "2")))
            try:
                self.queue_step()
            except Exception:       # the queue stays; the next round tries again
                traceback.print_exc()

    def unlock(self):
        """A run on another node that has dropped out leaves its lock behind. Only removed once that node says twice that it is no longer running."""
        own = ClusterLock.owner()
        dead = own and own.get("node") != cluster_node() and not ClusterLock.busy(Cluster(load_config()))
        if dead and own == self.dead and ClusterLock.owner() == own:
            print(f"lock van {own.get('node')} vrijgegeven, die run loopt niet meer", flush=True)
            ClusterLock.release()
        self.dead = own if dead else None

    @staticmethod
    def cut_off():
        """When a node goes down during a planned run, there is nobody left who sends the report. Said once, as soon as this node is back."""
        for st in Runs().all(3):
            d = LOGDIR / st["run"]
            quiet = time.time() - (d / "state.json").stat().st_mtime
            if st["done"] or st.get("by") != "planning" or not 300 * min(1, POLL) < quiet < 2 * 86400 or (d / "gemeld").exists() or running(st):
                continue
            dest = load_config()["notify"]      # right after a start the settings may not be there yet: then again next minute
            (d / "gemeld").touch()
            busy = [j["name"] for j in st["jobs"] if j["start"] and not j["result"]]
            open_ = sum(not j["result"] for j in st["jobs"])
            notify(dest, None, f"De run van {when(st['start'])} brak af, bijvoorbeeld doordat deze host uitviel. {open_} van {len(st['jobs'])} machines zijn niet afgemaakt."
                   + (f"\nKijk deze na: {', '.join(busy)}" if busy else ""), CUT_OFF)

    def follow_loop(self):
        follow, was = Follow(self), {}
        while True:
            time.sleep(60 * min(1, POLL))
            for step in (self.unlock, self.cut_off, follow.step):     # settings or Proxmox cannot be read now: again next minute
                try:
                    step()
                    was.pop(step.__name__, None)
                except Exception as e:
                    if was.get(step.__name__) != repr(e):       # the same thing every minute would fill the journal
                        traceback.print_exc()
                    was[step.__name__] = repr(e)

    def backup_loop(self):
        """Last night's backup must be visible without a new check too."""
        while True:
            try:
                while lock_held(cluster_node()):        # a run reads the backups itself
                    time.sleep(60)
                self.own("_backups", timeout=1500)
            except Exception as e:
                print(f"backups opzoeken mislukt: {e}", flush=True)
            end, busy = time.time() + float(os.environ.get("PVU_BACKUPS", "1800")), False
            while time.time() < end:        # right after a run again: there are often new versions and backups then
                time.sleep(10)
                was, busy = busy, bool(lock_held(cluster_node()))
                if was and not busy:
                    break

    @staticmethod
    def save_queue(d):
        write_atomic(LOGDIR / "wachtrij.json", json.dumps(d, ensure_ascii=False))

    def queue_step(self):
        """Starts the next task when nothing is running any more."""
        with self.qlock:
            d = read_queue()
            if not d["items"] or d["paused"] or lock_held(cluster_node()):
                return
            runs = Runs().all(1)
            if runs and running(runs[0]):       # a run gives the lock back just before it writes down how it ended, and that may be: stopped
                return
            last = next((st for st in runs if st["done"]), None)
            if last and last["run"] != d["seen"] and (last["end"] or 0) >= d["items"][0]["at"]:
                d["seen"] = last["run"]
                if last["stop"] and not last["stop"].startswith("eindtijd"):
                    d["paused"] = f"de vorige opdracht is gestopt: {last['stop']}"
                    return self.save_queue(d)
            x = d["items"][0]
            if x.get("begun"):          # the executing part dropped out while this one was starting: never a second time
                if any(task_of(LOGDIR / st["run"]) == x["id"] for st in Runs().all(10)):
                    d["items"].pop(0)
                    return self.save_queue(d)
            x["begun"] = True
            self.save_queue(d)
        why = None
        try:
            if time.time() - x["at"] > QUEUE_OLD:
                raise Deny("stond langer dan een dag in de rij")
            if role_of(x["user"]) < role_for("start", {"spec": x["spec"]}):
                raise Deny(f"{x['user']} mag dit niet meer")
            inv = inventory()[1]
            here = {g["key"] for g in inv}
            if len(x["spec"]["pick"]) > 1 and not is_api(x["user"]):    # choosing several at once skips what is excluded: so these were only excluded while in the queue
                here -= {g["key"] for g in inv if "noupdate" in g["tags"]}
            spec = {**x["spec"], **{w: [k for k in x["spec"].get(w, []) if k in here] for w in ("pick", "also", "skip")}}
            if x["spec"]["pick"] and not spec["pick"]:
                raise Deny("die machines bestaan niet meer of zijn uitgesloten")
            ends = clock_after(spec["until"], x["at"]) if spec.get("until") else None
            if ends and time.time() >= ends:
                raise Deny("de eindtijd was al voorbij")
            if is_api(x["user"]):
                api_check(x["user"], "start", {"spec": spec}, inv)
            if is_link(x["user"]):
                link_check("start", {"spec": spec}, inv)
            self.begin(spec, x["user"], inv, ends, x["id"])
        except Deny as e:
            if self.taken(e):     # a schedule or another node was just earlier
                return self.unbegin(x["id"])
            why = str(e)
        except Exception:
            self.unbegin(x["id"])
            raise
        with self.qlock:
            d = read_queue()
            d["items"] = [y for y in d["items"] if y["id"] != x["id"]]
            if why:
                if is_api(x["user"]):
                    self.news.lost(x["id"], x["user"], why)
                d["note"] = f"Niet gestart: {SPEC_DO[x['spec']['act']]}, {x['label']}. {why if '@' in why.split(' ')[0] else cap(why)}."
            self.save_queue(d)

    def unbegin(self, i):
        with self.qlock:
            d = read_queue()
            for y in d["items"]:
                if y["id"] == i:
                    y.pop("begun", None)
            self.save_queue(d)

    def do_queue(self, q, user, inv):
        what = q.get("do")
        with self.qlock:
            d = read_queue()
            if what == "go":
                d["paused"] = ""
                text = "wachtrij gaat verder"
            elif what == "seen":
                d["note"], text = "", None
            else:
                x = next((x for x in d["items"] if x["id"] == q.get("id")), None)
                if not x or x.get("begun"):
                    raise Deny("deze opdracht is al begonnen of weggehaald", 409)
                if role_of(user) < role_for("start", {"spec": x["spec"]}):
                    raise Deny("dit mag je niet")
                d["items"].remove(x)
                if what == "first":
                    d["items"].insert(0, x)
                    text = "vooraan in de wachtrij"
                elif what == "drop":
                    text = "uit de wachtrij gehaald"
                else:
                    raise Deny("onbekende opdracht", 400)
                text = f"{text}: {SPEC_DO[x['spec']['act']]}, {x['label']}"
            if not d["items"]:
                d["paused"] = ""
            self.save_queue(d)
        return {"queue": show_queue(), **({"audit": text} if text else {})}

    @staticmethod
    def own(*argv, timeout=120):
        r = subprocess.run([sys.executable, "-I", os.path.realpath(__file__), *argv], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=timeout)
        text = (r.stdout + r.stderr).strip()
        if r.returncode:
            raise Deny(re.sub(r"^(Fout|Mislukt|Error|Failed): ", "", text.splitlines()[-1] if text else "het commando mislukte"), 409)
        return text

    def launch(self, argv, user, label, script=None, ends=None, env=None, n=None):
        """Starts nightshift as a systemd task of its own; it carries on when the web interface stops."""
        with contextlib.suppress(OSError):          # two at the same time clean up the same ones
            for old in sorted(DO_RUN.glob("*.txt"), key=lambda p: p.stat().st_mtime)[:-30]:
                old.unlink(missing_ok=True)
        n = n or secrets.token_hex(6)
        out, unit = DO_RUN / f"{n}.txt", f"nightshift-task-{n}"
        out.touch(0o600)
        r = subprocess.run(["systemd-run", "--collect", "--quiet", f"--unit={unit}", f"--setenv=PVU_BY={user}",
                            f"--setenv=PVU_LABEL={label}", f"--setenv=PVU_TASK={n}", *([f"--setenv=PVU_ENDS={ends}"] if ends else []), *(f"--setenv={k}={v}" for k, v in (env or {}).items()), f"--property=StandardOutput=append:{out}",
                            f"--property=StandardError=append:{out}", "--", sys.executable, "-I",
                            script or os.path.realpath(__file__), *argv], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise Deny(f"systemd start de taak niet: {r.stderr.strip()[:200]}", 500)
        self.tasks[n] = unit
        return n

    def state(self, n):
        unit = self.tasks.get(n)
        if not unit:
            raise Deny("deze taak bestaat niet meer", 404)
        busy = subprocess.run(["systemctl", "is-active", "--quiet", f"{unit}.service"]).returncode == 0
        try:
            text = (DO_RUN / f"{n}.txt").read_text(errors="replace")[-8000:].strip()
        except OSError:
            text = ""
        return busy, text

    def do_start(self, q, user, inv):
        spec = clean_spec(q.get("spec"), inv)
        if q.get("queue") is not True:
            return self.begin(spec, user, inv)
        with self.qlock:
            if read_queue()["items"] or lock_held(cluster_node()) or self.lock.locked():
                return self.join(spec, user, inv)
        try:
            return self.begin(spec, user, inv)
        except Deny as e:
            if not self.taken(e):
                raise
        with self.qlock:                        # something else started in that very second
            return self.join(spec, user, inv)

    @staticmethod
    def taken(e):
        """The run itself reports this, in the language of the cluster."""
        return any(y in str(e) for x in ("er loopt al een run", "is already active on node", "een andere node begon net iets eerder, probeer het zo nog eens",
                                         "kan de lock niet krijgen, probeer het zo nog eens") for y in (x, T(x)))

    def join(self, spec, user, inv):
        d = read_queue()
        if any(link_same(x["spec"]) == link_same(spec) for x in d["items"]):
            raise Deny("deze opdracht staat al in de wachtrij", 409)
        if is_link(user) and sum(is_link(x["user"]) for x in d["items"]) >= LINK_PLACES:
            raise Deny(f"er staan al {LINK_PLACES} opdrachten van het centraal overzicht in de wachtrij", 409)
        if len(d["items"]) >= QUEUE_MAX:
            raise Deny(f"de wachtrij is vol, er staan al {QUEUE_MAX} opdrachten in", 409)
        label = spec_label(spec, inv)
        d["items"].append({"id": secrets.token_hex(6), "spec": spec, "label": label, "user": user, "at": time.time()})
        self.save_queue(d)
        return {"queued": len(d["items"]), "id": d["items"][-1]["id"], "audit": f"in de wachtrij: {SPEC_DO[spec['act']]}, {label}"}

    def begin(self, spec, user, inv, ends=None, order=None):
        argv, label = spec_argv(spec), spec_label(spec, inv)
        ends = ends or (clock_after(spec["until"], time.time()) if spec.get("until") else None)       # now: when the run gets there this hour may just be over, and then it would mean tomorrow's
        try:
            load_config()       # otherwise the run reports it, with the address or password that is in it
        except BadConfig:
            raise Deny(HUSH, 409) from None
        with self.lock:
            n = self.launch([*argv, "--plain"], user, label, ends=ends, n=order, env={"PVU_GROUP": "1"} if spec.get("group") else None)
            end = time.time() + 45
            while time.time() < end:
                busy, text = self.state(n)
                new = [d.name for d in sorted(LOGDIR.glob("20*-*"))[-5:] if task_of(d) == n]      # something else may have started just now too
                if new:
                    return {"run": new[0], "id": n, "audit": f"{SPEC_DO[spec['act']]}: {label}"}
                if not busy:
                    last = text.splitlines()[-1] if text else "de run is niet gestart"
                    raise Deny(re.sub(r"^(Fout|Mislukt|Error|Failed): ", "", last), 409)
                time.sleep(0.2)
        return {"run": None, "id": n, "audit": f"{SPEC_DO[spec['act']]}: {label}"}

    def do_agentplan(self, q, user, inv):
        """What each VM needs to get the guest agent working. Changes nothing."""
        keys = q.get("keys")
        if not isinstance(keys, list) or not 0 < len(keys) <= 2000 or not all(isinstance(k, str) for k in keys):
            raise Deny("ongeldige opdracht", 400)
        vms = [g for g in Cluster(load_config()).guests if g.key in set(keys) and g.kind == "vm" and not g.template and g.node.online]

        def one(g):
            try:
                p = agent_plan(g)
            except (Fail, OSError) as e:
                p = {"zelf": False, "uit": False, "iso": "", "cmd": "", "wat": f"Nu niet te bekijken: {e}"}
            return p and {"key": g.key, "zelf": p["zelf"], "uit": p["uit"], "iso": bool(p["iso"]), "wat": p["wat"], "cmd": p["cmd"]}
        with ThreadPoolExecutor(8) as pool:
            return {"list": [x for x in pool.map(one, vms) if x]}

    def do_hostplan(self, q, user, inv):
        """What happens to the machines when a host restarts. Changes nothing."""
        need = {m["name"] for m in machines(Runs().all())[2] if m["kind"] == "host" and m["reboot"]}
        return {"hosts": host_plans(Cluster(load_config()), need)}

    def do_hostready(self, q, user, inv):
        """Whether one host can go to the next Proxmox. Changes nothing."""
        node = next((n for k, n in Cluster(load_config()).nodes.items() if k == q.get("host")), None)
        if not node:
            raise Deny("ongeldige opdracht", 400)
        return {"look": host_ready(node)}

    def do_hostgo(self, q, user, inv):
        names, all_ = q.get("hosts"), {g["name"] for g in inv if g["kind"] == "host"}
        if not isinstance(names, list) or not names or not all(isinstance(n, str) and n in all_ for n in names) or q.get("vast") not in ("uit", "skip") or type(q.get("terug")) is not bool or type(q.get("ceph", False)) is not bool:
            raise Deny("ongeldige opdracht", 400)
        with self.lock:
            try:
                names = roll_begin(names, q["vast"], q["terug"], user, q.get("ceph", False))
            except (Usage, Busy) as e:
                raise Deny(str(e), 409) from None
        return {"audit": f"hosts herstarten: {', '.join(names)}"}

    def do_hoststop(self, q, user, inv):
        d = read_roll()
        if not d:
            raise Deny("er worden geen hosts herstart", 409)
        if d.get("end"):            # seen: off the screen
            ROLL.unlink(missing_ok=True)
            return {}
        ROLL.with_suffix(".stop").touch()
        return {"audit": "hosts herstarten stopt na deze host"}

    def do_stop(self, q, user, inv):
        force = q.get("force") is True
        own = ClusterLock.owner()
        if not own or not q.get("run") or own.get("run") != q["run"]:
            raise Deny("deze run is al klaar, er is niets gestopt", 409)
        text = self.own("stop", *(["--force"] if force else []))
        if any(x in text for x in ("geen run", "no active run")):
            raise Deny("er loopt geen run", 409)
        return {"text": text,
                "audit": "run geforceerd gestopt" if force else "run gestopt"}

    def do_rollback(self, q, user, inv):
        g = next((g for g in inv if g["key"] == q.get("key") and g["kind"] not in ("host", "ext")), None)
        if not g:
            raise Deny("deze machine bestaat niet meer", 404)
        if q.get("backup") is True:
            how, text = ["--from-backup"], "uit de nieuwste backup"
        elif q.get("snap") in g["snaps"]:
            how, text = ["--to", q["snap"]], "naar snapshot"
        else:
            raise Deny("deze snapshot is er niet meer, kijk eerst opnieuw", 409)
        n = self.launch(["rollback", g["key"], *how], user, g["name"])
        self.news.watch(n, "restore", [g["key"]], user)
        self.ended[n] = f"terugzetten van {g['name']} ({g['id']})"
        return {"task": n, "audit": f"terugzetten {text} gestart: {g['name']} ({g['id']})"}

    def do_power(self, q, user, inv):
        keys, again, off, hard = q.get("keys"), q.get("doe") == "opnieuw", q.get("doe") in ("uit", "opnieuw"), q.get("hard") is True
        here = {g["key"]: g for g in inv if g["kind"] not in ("host", "ext")}
        if q.get("doe") not in ("aan", "uit", "opnieuw") or not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k in here for k in keys):
            raise Deny("die machines bestaan niet meer", 400)
        keys = list(dict.fromkeys(keys))
        with self.lock:
            if why := power_blocked(keys, inv):
                raise Deny(why, 409)
            for k in keys:
                power_note(k, off, "busy")
            try:
                task = self.launch(["_power", ("hard" if off and hard else "off" if off else "on") + "+on" * again, *keys], user, "uit en weer aan" if again else "uitzetten" if off else "aanzetten")
            except Exception:
                for k in keys:
                    (POWER / k).unlink(missing_ok=True)
                raise
        self.news.watch(task, "power", keys, user)
        return {"task": task, "audit": ("hard uit en weer aan gezet: " if again and hard else "uit en weer aan gezet: " if again else "hard uitgezet: " if off and hard else "uitgezet: " if off else "aangezet: ") + ", ".join(f"{here[k]['name']} ({k})" for k in keys)}

    def do_cleanup(self, q, user, inv):
        return {"task": self.launch(["cleanup"], user, "opruimen"), "audit": "oude snapshots en logs opgeruimd"}

    def do_task(self, q, user, inv):
        busy, text = self.state(str(q.get("task")))
        good = text.endswith(tuple(y for x in ("Klaar.", "Opgeruimd.") for y in (x, T(x))))
        label = None if busy else self.ended.pop(str(q.get("task")), None)      # once in the log
        return {"busy": busy, "text": text, "good": good,
                **({"audit": f"{label}: {'gelukt' if good else 'mislukt'}"} if label else {})}

    @staticmethod
    def stored(path):
        try:
            return toml(path.read_text())
        except (OSError, ValueError):
            return {}

    def do_configset(self, q, user, inv):
        path = config_files()[1 if q.get("scope") == "node" else 0]
        values = q.get("values")
        if not isinstance(values, dict) or not values or set(values) - set(DEFAULTS):
            raise Deny("onbekende instelling", 400)
        values = one_test_days(values)
        seen = q.get("was") if isinstance(q.get("was"), dict) else {}       # what somebody was looking at when changing this
        for k, v in values.items():
            if v is not None and type(v) is not type(DEFAULTS[k]):
                raise Deny(f"{k}: verkeerd soort waarde", 400)
        with self.lock, EXT_TAGS:       # tags of machines outside Proxmox are in the same file
            if user != "root@pam" and touches_commands(values, self.stored(path)):
                raise Deny("een eigen opdracht voor of na een update kan alleen root@pam aanpassen", 403)
            if "proxmox_roles" in values and q.get("scope") == "node":
                raise Deny("wie erin mag geldt voor het hele cluster", 409)
            if values.get("proxmox_roles") is False and user != "root@pam" and not re.search(
                    rf"(?m)^group:({ROLES[2]}|{OLD_ROLES[2]}):([^:]*[,; ])?{re.escape(user)}([,; :]|$)", (ETC_PVE / "user.cfg").read_text(errors="replace")):
                raise Deny(f"dan sluit je jezelf buiten. Zet jezelf in Proxmox eerst in de groep {ROLES[2]}", 409)
            if "round" in values and (q.get("scope") == "node" or home_node()):
                raise Deny(f"de patchronde stel je in op node {home_node()}" if home_node() else "de patchronde geldt voor het hele cluster", 409)
            if (want := values.get("backup_storage")) and (there := pve_sections(ETC_PVE / "storage.cfg")):
                if want not in (ok := [x["_name"] for x in there if "backup" in x.get("content", "backup") and "disable" not in x]):
                    raise Deny(f"opslag {want} voor backups bestaat niet, kies uit: {', '.join(ok) or '-'}", 400)

            def change(now):
                if [k for k in values if k in seen and settled(k, now.get(k)) not in (settled(k, seen[k]), settled(k, values[k]))]:
                    raise Changed("deze instelling is ondertussen ergens anders veranderd, kijk nog eens en bewaar opnieuw", 409)
                return values

            def allowed(before, after):         # once more, but now with what will really be there
                if user != "root@pam" and touches_commands(after, before):
                    raise Deny("een eigen opdracht voor of na een update kan alleen root@pam aanpassen", 403)
            try:
                before, after = settings_write(change, path, allowed)
            except ValueError as e:
                raise Deny(f"{path}: {e}", 400) from None
            except Usage as e:
                raise Deny(str(e), 409 if isinstance(e, NotNow) else 400) from None
            if "machines" in values and q.get("scope") != "node":
                with contextlib.suppress(OSError, Fail):
                    door_forget(after.get("machines") or {}, 30)
            if "round" in values:
                round_changed(before.get("round") or {})
        note = ""
        if q.get("scope") != "node":        # a value of its own on this node takes precedence
            try:
                own = [k for k in values if k in toml(config_files()[1].read_text())]
                note = f"Opgeslagen voor het cluster, maar deze node heeft een eigen waarde voor: {', '.join(own)}" if own else ""
            except (OSError, ValueError):
                pass
        return {"note": note, "audit": "instellingen aangepast" + (" voor deze node" if q.get("scope") == "node" else "") + ": " + ", ".join(values)}

    def do_plan(self, q, user, inv):
        days, at, n, on = q.get("days"), q.get("time"), q.get("id"), q.get("on") is not False
        if not isinstance(days, list) or not days or any(type(d) is not int or not 0 <= d <= 6 for d in days):
            raise Deny("kies minstens één dag", 400)
        if not isinstance(at, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
            raise Deny("vul een tijd in", 400)
        dates, nth, after = q.get("dates") or [], q.get("nth") or [], q.get("after") or 0
        if any(not isinstance(x, list) or any(type(d) is not int or d not in ok for d in x) for x, ok in ((dates, {-1, *range(1, 32)}), (nth, {-1, 1, 2, 3, 4}))) or dates and nth:
            raise Deny("kies minstens één dag", 400)
        if type(after) is not int or not 0 <= after <= 28 or after and not nth:
            raise Deny("kies 1 tot en met 28 dagen erna", 400)
        dates, nth = sorted(set(dates)), sorted(set(nth))
        days = list(range(7)) if dates else days
        with self.lock:
            plans = {p["id"]: p for p in read_plans()}
            if n is not None and (type(n) is not int or n not in plans):
                raise Deny("dit schema bestaat niet meer", 404)
            if q.get("spec") is None and n is not None:     # made on the command line: the command stays as it is
                argv, label = plans[n]["argv"], shlex.join(plans[n]["argv"])
            else:
                spec = clean_spec(q.get("spec"), inv, ("check", "run", "reboot"))
                if spec["pick"] or spec["also"] or spec["skip"]:
                    raise Deny("kies een groep voor een schema", 400)
                argv, label = spec_argv(spec), f"{SPEC_DO[spec['act']]}: {spec_label(spec, inv)}"
            if n is None:
                n = next((i for i in range(1, 100) if i not in plans and not plan_files(i)[2].exists()), None)
                if n is None:
                    raise Deny("er zijn al te veel schema's", 400)
            write_plan(n, days, at, argv, on, dates, nth, after)
        return {"audit": f"planning {'bewaard' if on else 'uitgezet'}: {cal_text({'days': days, 'dates': dates, 'nth': nth, 'after': after})} · {at} · {label}"}

    def do_pause(self, q, user, inv):
        until, why = q.get("until") or "", q.get("why") or ""
        if q.get("do") not in ("pause", "resume") or not isinstance(until, str) or not isinstance(why, str):
            raise Deny("ongeldige keuze", 400)
        with self.lock, EXT_TAGS:
            try:
                return {"audit": rest_set(q["do"] == "pause", until, why)}
            except BadConfig:
                raise
            except Usage as e:
                raise Deny(str(e), 409) from None

    def do_plandel(self, q, user, inv):
        p = next((p for p in read_plans() if type(q.get("id")) is int and p["id"] == q["id"]), None)
        if not p:
            raise Deny("dit schema bestaat niet meer", 404)
        drop_plan(p["id"])
        no_plans()
        return {"audit": f"schema verwijderd: {p['time']}, {shlex.join(p['argv'])}"}

    def do_tag(self, q, user, inv):
        keys, here = q.get("keys") if "keys" in q else [q.get("key")], {g["key"]: g for g in inv if g["kind"] != "host"}
        tag = q.get("tag")
        if not isinstance(keys, list) or not 0 < len(keys) <= 1000 or not all(isinstance(k, str) and k in here for k in keys) or tag not in ("noupdate", "canary", "last", "snapshot", "backup-first", "important"):
            raise Deny("ongeldige keuze", 400)
        put = lambda g: set_tags(g, [t for t in g["rawtags"] if t.lower() != tag] + ([tag] if q.get("on") is True else []))
        todo = [here[k] for k in dict.fromkeys(keys)]
        with ThreadPoolExecutor(4) as pool:
            bad = [(g, why) for g, why in zip(todo, pool.map(put, todo)) if why]
        if bad:
            raise Deny(f"Proxmox weigert de tag{' bij ' + ', '.join(g['name'] for g, _ in bad[:5]) if len(todo) > 1 else ''}: {bad[0][1]}", 409)
        return {"audit": f"tag {tag} {'aan' if q.get('on') is True else 'uit'} op " + ", ".join(f"{g['name']} ({g['key']})" for g in todo)}

    def do_pair(self, q, user, inv):
        """Machines that back each other up never go together. Kept as a group tag in Proxmox, so everyone sees it."""
        keys, here = q.get("keys"), {g["key"]: g for g in inv if g["kind"] != "host"}
        on, tag = q.get("on") is True, q.get("tag")
        if not isinstance(keys, list) or not all(isinstance(k, str) and k in here for k in keys) or not (2 if on else 1) <= len(set(keys)) <= 20:
            raise Deny("ongeldige keuze", 400)
        todo = [here[k] for k in dict.fromkeys(keys)]
        mine = lambda g: {t for t in g["tags"] if t.startswith("group-")}
        if on:
            old, used = set().union(*map(mine, todo)), set().union(*map(mine, here.values()))
            name = re.sub(r"[^a-z0-9]+", "-", todo[0]["name"].lower().split(".")[0]).strip("-")[:40] or todo[0]["key"]
            tag = old.pop() if len(old) == 1 else next(t for i in range(1, 9999) if (t := f"group-{name}" + (f"-{i}" if i > 1 else "")) not in used)
        elif not isinstance(tag, str) or not tag.startswith("group-") or not any(tag in mine(g) for g in todo):
            raise Deny("ongeldige keuze", 400)
        todo = [g for g in todo if (tag in mine(g)) != on]
        put = lambda g: set_tags(g, [t for t in g["rawtags"] if t.lower() != tag] + ([tag] if on else []))
        with ThreadPoolExecutor(4) as pool:
            bad = [(g, why) for g, why in zip(todo, pool.map(put, todo)) if why]
        if bad:
            raise Deny(f"Proxmox weigert de tag bij {join_names([g['name'] for g, _ in bad[:5]])}: {bad[0][1]}", 409)
        return {"audit": f"{'nooit samen' if on else 'losgemaakt'}: " + ", ".join(here[k]["name"] for k in dict.fromkeys(keys)) + f" ({tag})"}

    def do_extbackup(self, q, user, inv):
        """Someone says there is a backup of a machine outside Proxmox, or takes that back."""
        g = next((g for g in inv if g["kind"] == "ext" and g["key"] == q.get("key")), None)
        if not g:
            raise Deny("ongeldige keuze", 400)
        on = q.get("on") is True
        try:
            with EXT_TAGS:
                ext_confirm([g["name"]], user, on)
        except Fail as e:
            raise Deny(str(e), 409) from None
        return {"audit": f"backup {'bevestigd' if on else 'niet meer bevestigd'} van {g['name']}"}

    def do_apiset(self, q, user, inv):
        with self.lock:
            out, text = api_change(q, user, inv)
        return {**out, "audit": text}

    def do_linkset(self, q, user, inv):
        """Who may look along from outside, and start updates from there: only root itself decides that."""
        if user != "root@pam":
            raise Deny("het centraal overzicht regelen kan alleen root@pam")
        out, text = link_change(q, user)
        return {**out, **({"audit": text} if text else {})}

    def do_release(self, q, user, inv):
        """Lets restored machines take part in the planning again."""
        keys, here = q.get("keys"), {g["key"]: g for g in inv if g["kind"] != "host"}
        if not isinstance(keys, list) or not 0 < len(keys) <= 1000 or not all(isinstance(k, str) and k in here for k in keys):
            raise Deny("ongeldige keuze", 400)
        hold_back(lambda d: [d.pop(k, None) for k in keys])
        return {"audit": "vrijgegeven voor de planning: " + ", ".join(f"{here[k]['name']} ({k})" for k in dict.fromkeys(keys))}

    def do_waves(self, q, user, inv):
        """Divides machines over the waves of the patch round, with tags in Proxmox."""
        want, tags = q.get("waves"), {"test": "canary", "important": "important", "no": "noupdate", "normal": None}
        guests = {g["key"]: g for g in inv if g["kind"] != "host"}
        if not isinstance(want, dict) or not want or any(k not in guests or not isinstance(w, str) or w not in tags for k, w in want.items()):
            raise Deny("ongeldige keuze", 400)

        def put(key):
            g, tag = guests[key], tags[want[key]]
            keep = [t for t in g["rawtags"] if t.lower() not in ("canary", "important", "noupdate")] + ([tag] if tag else [])
            return g["name"], set_tags(g, keep)
        with ThreadPoolExecutor(4) as pool:
            bad = [f"{name}: {why}" for name, why in pool.map(put, want) if why]
        if bad:
            raise Deny(f"Proxmox weigert de tag bij {len(bad)} van {len(want)} machines. {bad[0]}", 409)
        return {"audit": f"patchronde: {len(want)} machines ingedeeld"}

    def do_roundact(self, q, user, inv):
        if q.get("do") not in ROUND_ACTS or not isinstance(q.get("date", ""), str):
            raise Deny("ongeldige keuze", 400)
        try:
            return {"audit": round_act(q["do"], q.get("date"), user)}
        except Usage as e:
            raise Deny(str(e), 409) from None

    def do_approve(self, q, user, inv):
        """Only for the central overview. On the cluster itself it is a choice for the round, for who manages."""
        if not is_link(user):
            raise Deny("ongeldige keuze", 400)
        return {"audit": round_approve(q.get("month"), q.get("test"), q.get("by"))}

    def do_rehearsals(self, q, user, inv):
        """Only for the central overview: trying on a copy before every round, on or off. Here it is a setting of the round, for who manages."""
        if not is_link(user) or type(q.get("on")) is not bool:
            raise Deny("ongeldige keuze", 400)
        text = rehearsals_set(q["on"])
        return {"text": text, "audit": text}

    def do_rehearse(self, q, user, inv):
        """Tries the updates of one machine on a copy, stops that, or chooses to go without."""
        if q.get("do") == "stop":
            return {"audit": self.own("rehearse", "--stop") and "proef op een kopie gestopt"}
        g = next((g for g in inv if g["key"] == q.get("key") and g["kind"] in ("lxc", "vm")), None)
        if not g or q.get("do") not in ("now", "go"):
            raise Deny("ongeldige keuze", 400)
        if q["do"] == "go":
            try:
                rehearse_go(g["key"], g["name"])
            except Usage as e:
                raise Deny(str(e), 409) from None
            return {"audit": f"mag zonder proef worden bijgewerkt: {g['name']}"}
        if name := rehearsal_busy():
            raise Deny(f"er loopt al een proef op een kopie van {name}", 409)
        return {"task": self.launch(["rehearse", g["key"]], user, f"proef op een kopie: {g['name']}"), "audit": f"proef op een kopie gestart: {g['name']}"}

    def do_checkmkset(self, q, user, inv):
        on = q.get("on") is True
        self.own("checkmk", "on" if on else "off")
        return {"audit": f"Checkmk {'aan' if on else 'uit'}gezet"}

    def do_upload(self, q, user, inv):
        """Places a new version of this script. The file runs as root afterwards, so only root itself may do this."""
        if user != "root@pam":
            raise Deny("alleen root@pam kan een nieuwe versie plaatsen")
        text = q.get("file")
        found = isinstance(text, str) and version_in(text)
        if not found or not text.startswith("#!/usr/bin/env python3\n") or "\ndef cmd_install(argv):" not in text:
            raise Deny("dit is geen Nightshift", 400)
        if "\nOURS = " not in text:
            raise Deny("deze versie heet nog pve-update, die kan niet over Nightshift heen", 400)
        return self.place(text, found, user)

    def do_newer(self, q, user, inv):
        """Look right now whether there is a new version."""
        return {"newest": newest_shown(look_newer())}

    def do_renew(self, q, user, inv):
        """Fetches the released version from its fixed place. Whoever may manage may do this: there is no choice of file."""
        v = newer_version()
        if not v or q.get("version") != v:
            raise Deny("deze versie is er niet meer, ververs de pagina", 409)
        self.free()
        try:
            text = fetch_newer(v)
        except Fail as e:
            raise Deny(str(e), 502) from None
        return self.place(text, v, user)

    @staticmethod
    def free():
        if why := busy_now():
            raise Deny(why, 409)

    def place(self, text, version, user):
        try:
            compile(text, "nightshift", "exec")
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            raise Deny("het bestand is beschadigd, er is niets veranderd", 400) from None
        self.free()
        with self.lock:
            new = DO_RUN / "nieuw" / "nightshift"
            new.parent.mkdir(mode=0o700, exist_ok=True)
            write_atomic(new, text)
            r = subprocess.run([sys.executable, "-I", str(new), "version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            if r.returncode or r.stdout.strip() != version:
                raise Deny("deze versie start niet op deze node, er is niets veranderd", 400)
            return {"task": self.launch(["install"], user, "nieuwe versie", str(new)), "version": version,
                    "audit": f"nieuwe versie geplaatst: {VERSION} naar {version}, sha256 {hashlib.sha256(text.encode()).hexdigest()[:16]}"}

    def do_notifytest(self, q, user, inv):
        try:
            r = test_message()
        except Fail as e:
            raise Deny(str(e), 409) from None
        return {"how": r["how"], "sure": r["sure"], "audit": "testmelding verstuurd"}

    def do_mailseen(self, q, user, inv):
        hide_message(q.get("at"))
        return {}

    def do_mailset(self, q, user, inv):
        """Save the mail server. The password goes separately to /etc/pve/priv and never comes back out of there to the screen."""
        d, key = q.get("mail"), q.get("password")
        if not isinstance(d, dict) or key is not None and (not isinstance(key, str) or len(key) > 500 or re.search(r"[\x00-\x1f\x7f]", key)):
            raise Deny("ongeldige opdracht", 400)
        d = {k: v for k, v in d.items() if k not in MAIL or v != MAIL[k]}
        self.do_configset({"scope": "cluster", "values": {"mail": d or None}, "was": q.get("was")}, user, inv)
        if key is not None or d.get("via") != "server" or not d.get("user"):
            save_mail_key(key)
        return {"audit": "instellingen voor mail aangepast"}

    def answer(self, q):
        if not isinstance(q, dict):
            return {"code": 400, "error": "ongeldige vraag"}
        try:
            op, user = q.get("op"), q.get("user")
            if op not in NEEDS:
                raise Deny("onbekende opdracht", 404)
            if role_of(user) < role_for(op, q):
                raise Deny("dit mag je niet")
            inv = inventory()[1]
            if is_api(user):
                api_check(user, op, q, inv)
            if is_link(user):
                link_check(op, q, inv)
            return {"code": 200, **getattr(self, f"do_{op}")(q, user, inv)}
        except Deny as e:
            return {"code": e.code, "error": str(e), **({"changed": True} if isinstance(e, Changed) else {})}
        except BadConfig:
            return {"code": 409, "error": HUSH}
        except Usage as e:
            return {"code": 409, "error": str(e)}
        except Fail as e:
            return {"code": 503, "error": str(e)}
        except subprocess.TimeoutExpired:
            return {"code": 504, "error": "dit duurt te lang, kijk op de node"}
        except Exception as e:
            if isinstance(e, PermissionError) and str(ETC_PVE) in str(e.filename):      # without quorum it is read-only
                return {"code": 409, "error": f"dat is niet te bewaren in {ETC_PVE}: {e.strerror}"}
            traceback.print_exc()
            return {"code": 500, "error": f"mislukt: {type(e).__name__}, zie: journalctl -u nightshift-do"}


SPEC_DO = {"check": "controleren", "run": "bijwerken", "reboot": "herstarten", "repair": "repareren", "remove": "software verwijderen", "agent": "guest agent regelen", "upgrade": "naar een nieuwe hoofdversie"}


def serve_unix(path, answer, uids=None, gid=None, size=65536, loops=()):
    """One JSON question per connection, on a socket that is only for root, or for root and one group."""
    class Line(socketserver.StreamRequestHandler):
        timeout = 10

        def handle(self):
            if uids is not None and peer_uid(self.request) not in uids:
                return
            try:
                raw = self.rfile.readline(size + 1)
                q = json.loads(raw) if len(raw) <= size else None
            except (OSError, ValueError, RecursionError):
                q = None
            try:
                self.wfile.write(json.dumps(answer(q), default=str).encode() + b"\n")       # a date in the settings is no JSON
            except OSError:
                pass

    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True
        request_queue_size = 64

    path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    # In a folder that is only ours, and put in place only once the rights are correct. Not with umask: that also applies to everything running at the same time
    with tempfile.TemporaryDirectory(prefix=".", dir=path.parent) as tmp:
        new = Path(tmp) / "s"
        srv = Server(str(new), Line)
        if gid is not None:
            os.chown(new, 0, gid)
        os.chmod(new, 0o600 if gid is None else 0o660)
        os.replace(new, path)
    for loop in loops:
        threading.Thread(target=loop, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    srv.serve_forever()


ASK_WAIT = float(os.environ.get("PVU_ASKWAIT", "3"))


def ask_unix(path, q, timeout=60):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
        c.settimeout(timeout)
        end = time.time() + ASK_WAIT
        while True:         # right after an update the other part may still be starting; nothing has been asked yet
            try:
                c.connect(str(path))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if time.time() >= end:
                    raise
                time.sleep(.1)
        c.sendall(json.dumps(q).encode() + b"\n")
        with c.makefile("rb") as f:
            return json.loads(f.readline())


def cmd_do(argv):
    doer = Doer()
    serve_unix(DO_SOCK, doer.answer, {0} if os.geteuid() == 0 else None, size=UPLOAD_MAX, loops=(doer.queue_loop, doer.backup_loop, doer.follow_loop, doer.news.loop, Link().loop, newer_loop, attacked_loop))


def cmd_gate(argv):
    if os.geteuid() == 0:
        web = pwd.getpwnam(WEB_USER)
        serve_unix(WEB_SOCK, Gate().answer, {0, web.pw_uid}, web.pw_gid, UPLOAD_MAX)
    serve_unix(WEB_SOCK, Gate().answer, size=UPLOAD_MAX)


# ------------------------------------------------------------------ web interface: the web part, without rights
def near(address):
    """The address if it is on the own network, otherwise None."""
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    good = ip.is_private or ip.is_loopback or ip.is_link_local or ip in ipaddress.ip_network("100.64.0.0/10")
    return str(ip) if good else None


class Web(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "nightshift", ""
    timeout = 20

    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json", nonce=None):
        if isinstance(body, dict):
            body = json.dumps(body)
        body, packed = body.encode(), len(body) > 4000 and re.search(r"\bgzip\b(?!; *q=0(\.0*)?(,|$))", self.headers.get("Accept-Encoding", ""))
        if packed:          # the overview of a large cluster is a megabyte, every few seconds, and packed a tenth of that. Another site cannot ask for it, so its size tells nobody anything
            tool = zlib.compressobj(1, zlib.DEFLATED, 31)       # 31: with the head and tail of gzip
            body = tool.compress(body) + tool.flush()
        self.send_response(code)
        for k, v in {
                "Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
                + (f"; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; img-src data:" if nonce else "")}.items():
            self.send_header(k, v)
        if packed:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def client(self):
        """Address of the visitor; None if it does not come from an own network."""
        return near(self.client_address[0])

    def handle_one_request(self):
        """So whoever sends a question drop by drop does not keep a place occupied."""
        self.clock = threading.Timer(40, self.cut)
        self.clock.daemon = True
        self.clock.start()
        try:
            super().handle_one_request()
        finally:
            self.clock.cancel()

    def cut(self):
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def welcome(self):
        """Only the own network, and only questions that come from our own page."""
        if not self.client():
            self.refuse(403, "de webinterface is alleen bereikbaar vanaf het eigen netwerk")
            return False
        host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
        if not re.fullmatch(r"([A-Za-z0-9._-]{1,253}|\[[0-9A-Fa-f:.]{2,45}\])(:\d{1,5})?", host) or (
                origin and origin != f"{self.server.scheme}://{host}"):
            self.refuse(421, "deze vraag komt van een andere site")
            return False
        if any(len(self.headers.get_all(x, ())) > 1 for x in ("Host", "Origin", "Content-Length", "Transfer-Encoding", "Authorization")):
            self.refuse(400, "onleesbare vraag")        # a proxy in front of this may have looked at the other one
            return False
        return True

    def refuse(self, code, text, rest=0):
        self.close_connection = True
        while rest > 0 and (part := self.rfile.read(min(rest, 65536))):      # read it out first: otherwise the browser only sees a broken connection
            rest -= len(part)
        self.reply(code, {"error": {"code": API_CODES.get(code, "error"), "message": T(text)}} if self.path.startswith("/api/v1") else {"code": code, "error": T(text)})

    def outside(self):
        """/api/v1: other programs, with a key instead of a session."""
        path, _, query = self.path.partition("?")
        size, auth = self.headers.get("Content-Length", "0"), self.headers.get("Authorization", "")
        if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site"):
            return self.refuse(403, "de API is voor programma's, niet voor webpagina's")
        if not re.fullmatch(r"/api/v1(/[A-Za-z0-9._:-]{1,64}){0,5}/?", path):
            return self.refuse(404, "dit adres bestaat niet")
        if not re.fullmatch(r"\d{1,7}", size) or int(size) > 65000 or self.headers.get("Transfer-Encoding") or int(size) and self.headers.get_content_type() != "application/json":
            return self.refuse(400, "onleesbare vraag, stuur JSON van hoogstens 65 kB")
        try:
            body = json.loads(self.rfile.read(int(size))) if int(size) else {}
            query = dict(urllib.parse.parse_qsl(query[:2000], max_num_fields=20))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self.refuse(400, "onleesbare vraag")
        self.clock.cancel()
        a = self.gate({"op": "api", "method": self.command, "path": path[7:], "query": query, "body": body, "key": auth[7:] if auth.startswith("Bearer ") else "",
                       "once": self.headers.get("Idempotency-Key") or "", "ip": self.client()})
        if isinstance(a.get("body"), str):      # only the numbers for Prometheus
            return self.reply(a.get("code", 500), a["body"], "text/plain; version=0.0.4")
        return self.reply(a.get("code", 500), a["body"] if "body" in a else {"error": {"code": "unavailable", "message": a.get("error", "")}})

    def do_PATCH(self):
        if self.welcome():
            return self.outside() if self.path.startswith("/api/v1") else self.refuse(404, "niet gevonden")

    do_DELETE = do_PATCH

    def do_GET(self):
        if not self.welcome():
            return
        if re.match(r"/api/v1(?![a-z0-9])", self.path):
            return self.outside()
        if self.headers.get("Content-Length", "0") != "0" or self.headers.get("Transfer-Encoding"):
            self.close_connection = True        # what comes along with it is not read, and must not count as the next question
        back = self.path.startswith("/?") and re.fullmatch(r"[\x21-\x7e]+", self.path) and any(x.startswith(("code=", "error=")) for x in self.path[2:].split("&"))      # from an OpenID provider
        if self.path != "/" and not back:
            return self.reply(404, {"code": 404, "error": "niet gevonden"})
        nonce = secrets.token_urlsafe(18)
        lang = self.gate({"op": "realms", "ip": self.client()}).get("lang")       # this part may not read the settings
        Lang.fixed = lang if lang in LANGS else Lang.fixed or "en"
        self.reply(200, web_page(Lang.fixed).replace("@NONCE@", nonce), "text/html", nonce)

    do_HEAD = do_GET

    def do_POST(self):
        size = self.headers.get("Content-Length", "")
        if not self.welcome():
            return
        if re.match(r"/api/v1(?![a-z0-9])", self.path):
            return self.outside()
        if not re.fullmatch(r"/api/(?!api$)[a-z]{1,20}", self.path):
            return self.refuse(404, "niet gevonden")
        auth = self.headers.get("Authorization", "")
        big = self.path == "/api/upload"
        most = UPLOAD_MAX if big else 65000
        if self.headers.get_content_type() != "application/json" or not re.fullmatch(r"\d{1,7}", size) or (
                int(size) > most or self.headers.get("Transfer-Encoding")):
            return self.refuse(400, "onleesbare vraag")
        who = {"session": auth[7:] if auth.startswith("Bearer ") else "", "ip": self.client(), "site": f"{self.server.scheme}://{self.headers['Host']}"}
        if big:     # only accept such a large file once it is certain that it is allowed, and one at a time
            a = self.gate({"op": "mayupload", **who})
            if a.get("code") != 200:
                return self.refuse(a.get("code", 500), a.get("error", ""), int(size))
            if not self.server.upload.acquire(blocking=False):
                return self.refuse(429, "er wordt al een bestand geplaatst", int(size))
            self.clock.cancel()         # if it is allowed, then over a slow connection too
            self.clock = threading.Timer(300, self.cut)
            self.clock.daemon = True
            self.clock.start()
        try:
            try:
                q = json.loads(self.rfile.read(int(size)))
                if not isinstance(q, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                return self.refuse(400, "onleesbare vraag")
            self.clock.cancel()
            a = self.gate({**q, "op": self.path[5:], **who})
        finally:
            if big:
                self.server.upload.release()
        self.reply(a.get("code", 500), a)

    def gate(self, q):
        guest, good = self.server.known(self.client_address), False         # a question that is being answered is not cut off either
        try:
            a = ask_unix(WEB_SOCK, q, SLOW_OPS.get(q.get("op"), 125) + 5)
            good = (q.get("session") or q.get("key")) and q.get("op") not in Gate.OPEN and a.get("code", 500) < 400       # OPEN answers anybody, whatever they say they are
            return a
        except (OSError, ValueError):
            return {"code": 503, "error": "het rootdeel antwoordt niet, kijk op de host: nightshift web"}
        finally:
            if guest and not good:
                self.server.guest(self.client_address, guest)


class WebServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, sock, tls=None):       # systemd has already opened this address
        socketserver.BaseServer.__init__(self, "", Web)
        self.socket, self.tls, self.scheme = sock, tls, "https" if tls else "http"
        self.slots, self.lock, self.open = threading.BoundedSemaphore(80), threading.Lock(), {}
        self.guests = {}        # connections on which nobody has signed in yet, the longest silent first
        self.upload = threading.Lock()

    @staticmethod
    def place(address):
        """What a visitor is counted under; with IPv6 one machine has a whole network of addresses."""
        ip = ipaddress.ip_address(address[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        return str(ip) if ip.version == 4 else str(ipaddress.ip_network(f"{ip}/64", strict=False))

    def process_request(self, request, address):
        # From outside the own network: closed right away. And one address can never keep all places occupied
        if not near(address[0]):
            return self.shutdown_request(request)
        place, old = self.place(address), None
        with self.lock:
            here = self.open.get(place, 0)
            if here >= 16:      # behind one address there can be many people: there too, whoever only holds on to a connection leaves
                old = self.guests.pop(next((a for a in self.guests if self.place(a) == place), None), None)
            full = here >= (24 if old else 16)          # leaving takes a moment, so for that long a few more
            if not full:
                self.open[place] = here + 1
        self.send_away(old)
        if full:
            return self.shutdown_request(request)
        if not self.slots.acquire(blocking=False) and not self.make_room():
            self.leave(address)
            return self.shutdown_request(request)
        try:
            super().process_request(request, address)
        except RuntimeError:        # no room for another thread now: the place has to be free again later
            self.slots.release()
            self.leave(address)
            self.shutdown_request(request)

    def make_room(self):
        """All places taken: whoever has been silent longest without signing in leaves. A few addresses that only hold on to their connections would otherwise close it for everybody."""
        with self.lock:
            old = self.guests.pop(next(iter(self.guests), None), None)
        self.send_away(old)
        return self.slots.acquire(timeout=1)

    @staticmethod
    def send_away(old):
        if old:
            with contextlib.suppress(OSError):
                old.shutdown(socket.SHUT_RDWR)

    def guest(self, address, request):
        with self.lock:
            self.guests[address] = request

    def known(self, address):
        """Signed in, or a good key: this connection does not have to make room. Gives it back if it was a guest."""
        with self.lock:
            return self.guests.pop(address, None)

    def leave(self, address):
        place = self.place(address)
        with self.lock:
            self.open[place] -= 1
            if not self.open[place]:
                del self.open[place]

    def process_request_thread(self, request, address):
        try:
            request.settimeout(10)
            self.guest(address, request)
            if self.tls:
                if request.recv(1, socket.MSG_PEEK) != b"\x16":        # plain http: point the way to https
                    return self.point(request)
                request = self.tls.wrap_socket(request, server_side=True, do_handshake_on_connect=False)
                self.guest(address, request)
                request.do_handshake()
            self.finish_request(request, address)
        except (OSError, ValueError):
            pass
        finally:
            self.known(address)
            self.shutdown_request(request)
            self.slots.release()
            self.leave(address)

    @staticmethod
    def point(request):
        head = request.recv(4096).decode("latin-1")
        host = re.search(r"^Host: *([A-Za-z0-9._-]{1,253}(:\d{1,5})?|\[[0-9A-Fa-f:.]{2,45}\](:\d{1,5})?)\r?$", head, re.M | re.I)
        if host:
            request.sendall(f"HTTP/1.1 307 Temporary Redirect\r\nLocation: https://{host[1]}/\r\n"
                            "Content-Length: 0\r\nConnection: close\r\n\r\n".encode())

    def handle_error(self, request, address):
        pass


def tls_context(cert, key):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key, password=lambda: "")
    return ctx


def cmd_cert(argv):
    """Runs as root just before the web part: gives it the same certificate as Proxmox on port 8006."""
    node = ETC_PVE / "nodes" / inventory()[0]
    for name in ("pveproxy-ssl", "pve-ssl"):
        cert, key = node / f"{name}.pem", node / f"{name}.key"
        try:
            tls_context(cert, key)
            texts = cert.read_bytes(), key.read_bytes()
        except (OSError, ValueError):       # does not exist, or does not belong together
            continue
        gid = pwd.getpwnam(WEB_USER).pw_gid if os.geteuid() == 0 else -1
        WEB_TLS.mkdir(mode=0o700, exist_ok=True)
        for f, text in zip(("cert.pem", "key.pem"), texts):
            tmp = WEB_TLS / f".{f}"
            tmp.unlink(missing_ok=True)
            with open(tmp, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
                out.write(text)
            os.chown(tmp, -1, gid)
            os.chmod(tmp, 0o640)
            os.replace(tmp, WEB_TLS / f)
        os.chown(WEB_TLS, -1, gid)
        os.chmod(WEB_TLS, 0o750)
        return 0
    raise Fail(f"geen bruikbaar certificaat in {node}; maak het opnieuw met: pvecm updatecerts --force")


def cmd_httpd(argv):
    if os.geteuid() == 0:
        raise Usage("het webdeel hoort zonder rootrechten te draaien, gebruik: nightshift web on")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if argv and "PVU_ETC_PVE" in os.environ:      # only for testing
        return WebServer(socket.create_server(("127.0.0.1", int(argv[0])), backlog=64)).serve_forever()
    if os.environ.get("LISTEN_FDS") != "1" or os.environ.get("LISTEN_PID") != str(os.getpid()):
        raise SystemExit("wordt gestart door systemd, gebruik: nightshift web on")
    WebServer(socket.socket(fileno=3), tls_context(WEB_TLS / "cert.pem", WEB_TLS / "key.pem")).serve_forever()


# ------------------------------------------------------------------ web interface: on and off
WEB_UNITS = {
    "nightshift-web.socket": """[Unit]
Description=nightshift webinterface, https-poort

[Socket]
ListenStream={port}
BindIPv6Only=both
Backlog=64

[Install]
WantedBy=sockets.target
""",
    "nightshift-do.service": """[Unit]
Description=nightshift webinterface, uitvoerdeel (alleen vaste opdrachten)
After=pve-cluster.service

[Service]
ExecStart={python} -I {me} _do
Restart=on-failure
RestartSec=5
RuntimeDirectory=nightshift-do
RuntimeDirectoryMode=0700
UMask=0077
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
LockPersonality=yes
TasksMax=512

[Install]
WantedBy=multi-user.target
""",
    "nightshift-gate.service": """[Unit]
Description=nightshift webinterface, rootdeel (aanmelden en lezen)
Wants=nightshift-do.service
After=pve-cluster.service pvedaemon.service nightshift-do.service

[Service]
ExecStart={python} -I {me} _gate
Restart=on-failure
RestartSec=5
RuntimeDirectory=nightshift-web
RuntimeDirectoryMode=0755
UMask=0077
LogsDirectory=nightshift
LogsDirectoryMode=0700
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
NoNewPrivileges=yes
CapabilityBoundingSet=CAP_CHOWN
InaccessiblePaths=-/etc/shadow
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_INET
IPAddressDeny=any
IPAddressAllow=localhost
RestrictNamespaces=yes
LockPersonality=yes
MemoryMax=512M
TasksMax=128

[Install]
WantedBy=multi-user.target
""",
    "nightshift-web.service": """[Unit]
Description=nightshift webinterface, webdeel (zonder rootrechten)
Requires=nightshift-gate.service nightshift-web.socket
After=nightshift-gate.service nightshift-web.socket

[Service]
ExecStartPre=+{python} -I {me} _cert
ExecStart={python} -I {me} _httpd
User={user}
Group={user}
# Again every day, so a renewed certificate is picked up by itself
RuntimeMaxSec=1d
Restart=always
RestartSec=2
UMask=0077
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
NoNewPrivileges=yes
CapabilityBoundingSet=
InaccessiblePaths=-/etc/pve -/var/log/nightshift -/root
PrivateNetwork=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_INET
IPAddressDeny=any
IPAddressAllow=localhost
RestrictNamespaces=yes
LockPersonality=yes
MemoryMax=256M
TasksMax=256

[Install]
WantedBy=multi-user.target
"""}


def safe_script(public=True):
    """Path of this script, if only root can change it and (public) everyone can read it."""
    me = Path(os.path.realpath(__file__))
    if os.geteuid() == 0:
        for p in (me, *me.parents):
            st = p.stat()
            # Debian sometimes sets /usr/local to root:staff; that group equals root there
            loose = st.st_mode & 0o002 or st.st_mode & 0o020 and st.st_gid not in (0, 50)
            if st.st_uid or loose or public and not st.st_mode & (0o004 if p == me else 0o001):
                raise Usage(f"{p} is niet geschikt voor een service. Installeer het script eerst:\n"
                            f"  python3 {shlex.quote(str(me))} install")
    return str(me)


MOTD = ETC / "update-motd.d/90-nightshift"
# Run by Debian at every login on the console or through SSH; only shows text
MOTD_TEXT = """#!/bin/sh
# van nightshift, weg met: nightshift web off
systemctl -q is-active nightshift-web.socket || exit 0
ip=$(hostname -i 2>/dev/null | cut -d' ' -f1)
echo
what="Nightshift web interface"
sed '/^ *\\[/,$d' {cfg} 2>/dev/null | grep -q '^ *language *= *"nl"' && what="Webinterface van Nightshift"
echo "  $what:  https://${{ip:-$(hostname)}}:{port}"
echo
"""


def web_port():
    try:
        return int(re.search(r"^ListenStream=(\d+)$", (ETC / "systemd/system/nightshift-web.socket").read_text(), re.M)[1])
    except (OSError, TypeError):
        return WEB_PORT


def web_url():
    me, inv = inventory()
    ip = next((g["ip"] for g in inv if g["key"] == f"host:{me}"), "") or me
    return f"https://{f'[{ip}]' if ':' in ip else ip}:{web_port()}"


def web_alive():
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE      # only see whether it answers
    con = http.client.HTTPSConnection("127.0.0.1", web_port(), timeout=5, context=ctx)
    try:
        con.request("POST", "/api/overview", "{}", {"Content-Type": "application/json"})
        r = con.getresponse()
        return r.status == 401 and "error" in json.loads(r.read())
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        con.close()


def firewall_blocks():
    """Is the Proxmox firewall on without this port being in it?"""
    try:
        text = (ETC_PVE / "firewall/cluster.fw").read_text()
        if not re.search(r"^\s*enable:\s*1", text.split("[RULES]")[0], re.M):
            return False
        mine = ETC_PVE / "nodes" / inventory()[0] / "host.fw"
        text += mine.read_text() if mine.exists() else ""
        return not re.search(rf"\b{web_port()}\b", text)
    except OSError:
        return False


def cmd_web(argv):
    base = ETC / "systemd/system"
    units = [base / u for u in WEB_UNITS]
    names = [u.name for u in units]
    if argv == ["off"]:
        subprocess.run(["systemctl", "disable", "--now", *names], stderr=subprocess.DEVNULL)
        shutil.rmtree(WEB_TLS, ignore_errors=True)
        MOTD.unlink(missing_ok=True)
        for u in units:
            u.unlink(missing_ok=True)
        subprocess.run(["systemctl", "daemon-reload"])
        print("Webinterface uitgezet, iedereen is afgemeld.")
        print("Zonder webinterface is er ook geen nacontrole, inhalen, wachtrij of bericht voor de patchronde. De planning blijft.")
        return 0
    if argv[:1] == ["on"] and len(argv) < 3:
        if argv[1:] and not (argv[1].isdigit() and 1024 <= int(argv[1]) <= 65535):
            raise Usage("kies een poort van 1024 tot en met 65535, bijvoorbeeld: nightshift web on 8008")
        port = int(argv[1]) if argv[1:] else web_port()
        me = safe_script()
        if Path(me) != Path(os.path.realpath(PLACE)):     # elsewhere the shielded services cannot reach it
            raise Usage(f"installeer het script eerst: python3 {shlex.quote(me)} install")
        load_config()
        if subprocess.run(["id", WEB_USER], capture_output=True).returncode:
            subprocess.run(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", "/nonexistent",
                            "--shell", "/usr/sbin/nologin", WEB_USER], check=True)
        try:
            known = {x.split(":")[1] for x in (ETC_PVE / "user.cfg").read_text().splitlines() if x.startswith("group:")}
        except (OSError, IndexError):
            known = set()
        for g in ROLES:         # empty; you decide in Proxmox who is in it
            if g not in known:
                subprocess.run(["pveum", "group", "add", g, "--comment", f"nightshift webinterface: {ROLE_NAMES[ROLES.index(g)]}"],
                               capture_output=True)
        subprocess.run(["systemctl", "stop", *names], stderr=subprocess.DEVNULL)
        try:
            both = socket.has_dualstack_ipv6()
            socket.create_server(("", port)).close()
            socket.create_server(("", port), family=socket.AF_INET6 if both else socket.AF_INET, dualstack_ipv6=both).close()
        except OSError:
            if units[0].exists():
                subprocess.run(["systemctl", "start", *names], stderr=subprocess.DEVNULL)
            raise Usage(f"poort {port} is al in gebruik door iets anders. Kies een andere: nightshift web on {port + 1}") from None
        Path("/run/nightshift-web.sock").unlink(missing_ok=True)        # from before 5.1
        for u, text in zip(units, WEB_UNITS.values()):
            u.write_text(text.format(python=sys.executable, me=me, port=port, user=WEB_USER))
        subprocess.run(["systemctl", "daemon-reload"], check=True)
        MOTD.parent.mkdir(parents=True, exist_ok=True)
        MOTD.write_text(MOTD_TEXT.format(port=port, cfg=shlex.quote(str(config_files()[0]))))
        MOTD.chmod(0o755)
        subprocess.run(["systemctl", "enable", "--quiet", *names], check=True)
        subprocess.run(["systemctl", "stop", *names], stderr=subprocess.DEVNULL)
        for n in names:         # first the address, then the root part, then the web part
            subprocess.run(["systemctl", "start", n])
        end = time.time() + 15
        while not web_alive():
            if time.time() > end:
                subprocess.run(["journalctl", "--no-pager", "-n", "20", *(x for n in names for x in ("-u", n))])
                raise Fail("de webinterface start niet, zie de regels hierboven. Uitzetten: nightshift web off")
            time.sleep(0.5)
    elif argv:
        raise Usage("gebruik: nightshift web on, nightshift web on 8008, nightshift web off of nightshift web")
    if not units[1].exists():
        print("Webinterface staat uit. Aanzetten: nightshift web on")
        return 0
    on = web_alive()
    print(paint(T("Webinterface draait" if on else "Webinterface draait niet"), "green" if on else "red", colors())
          + ("" if on else ", " + T("zie") + ": journalctl -u nightshift-gate -u nightshift-web -u nightshift-do") + "\n")
    web_help()
    print(Said(f"  {T('Wie mag erin'):<15}") + ", ".join(f"{u} ({T(ROLE_NAMES[r - 1])})" for u, r in sorted(access_list().items())))
    if load_config()["proxmox_roles"]:
        print("  Rechten        uit Proxmox, voor wie ze op het hele cluster heeft")
    print("  Toevoegen      zet iemand in Proxmox in een van deze groepen:\n                 " + ", ".join(ROLES))
    return 0


def web_help():
    """In short: how to get in."""
    on = colors()
    print(f"  Openen         {paint(web_url(), 'bold', on)}")
    print("  Inloggen       root, of een ander Proxmox-account met toegang")
    if firewall_blocks():
        print(paint(T(f"  Let op         de firewall van Proxmox staat aan: sta daar poort {web_port()} (tcp) toe"), "yellow", on))


# ------------------------------------------------------------------ installing and removing
PLACE = Path(os.environ.get("PVU_SBIN", "/usr/local/sbin")) / "nightshift"
SHORTS = ("update", "pve-update")       # same program; it was called pve-update up to and including 5.17


def short_text():
    # Not a symlink: the lock recognises an active run by 'nightshift' in the command line
    return f'#!/bin/sh\n# kort commando voor nightshift\nexec {shlex.quote(str(PLACE))} "$@"\n'


def short_ours(name="update"):
    try:
        text = PLACE.with_name(name).read_text()
        return text == short_text() or name == "update" and text.startswith("#!/bin/sh\n# kort commando voor pve-update\n")
    except (OSError, ValueError):
        return False


def quietly(func, argv):
    """Runs another command; its explanation is not needed here."""
    with contextlib.redirect_stdout(io.StringIO()):
        return func(argv)


def well_placed(me):
    """Is this script itself in the fixed place, as a plain file of root that everyone may read?"""
    if me != Path(os.path.realpath(PLACE)) or PLACE.is_symlink():
        return False
    st = PLACE.stat()
    return st.st_mode & 0o777 == 0o755 and (os.geteuid() != 0 or st.st_uid == st.st_gid == 0)


PREV = PLACE.with_name(".nightshift.vorige")


def home_node(claim=False):
    """The node from which this cluster is maintained; None if it is this one or there is none yet."""
    me, inv = inventory()
    f = ETC_PVE / f"{NEW}.node"
    try:
        name = (f if f.exists() else f.with_name(f"{OLD}.node")).read_text().strip()
    except OSError:
        name = ""
    if name != me and any(g["key"] == f"host:{name}" for g in inv):
        return name
    if claim and name != me:
        try:
            f.write_text(me + "\n")
        except OSError:         # no quorum; next time then
            pass
    return None


def put_back(argv, e):
    """A new version whose web interface does not start: put the previous one back, or nobody gets in any more."""
    was = re.search(r'^VERSION = "(.*?)"', PREV.read_text(), re.M)
    os.replace(PREV, PLACE)
    good = subprocess.run([sys.executable, "-I", str(PLACE), "install", *argv], stdin=subprocess.DEVNULL,
                          capture_output=True, env=dict(os.environ, PVU_BACK="1")).returncode == 0
    raise Fail(f"versie {VERSION} start hier niet ({e}). Versie {was[1] if was else 'ervoor'} is teruggezet"
               + (" en draait weer." if good else ", maar die start ook niet. Zie: journalctl -u nightshift-gate -u nightshift-web"))


def cmd_install(argv):
    p = parser("install")
    p.add_argument("--time", default=None)
    p.add_argument("--no-web", action="store_true")
    p.add_argument("--no-timer", action="store_true")
    a = p.parse_args(argv)
    if a.time and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", a.time):
        raise Usage("geef de tijd als 06:00")
    load_config()       # first know whether the settings are valid, only then change something
    if not well_placed(Path(os.path.realpath(__file__))) and PLACE.exists() and (why := busy_now()):
        raise Usage(why)
    if Takeover.found() and (lock_held(inventory()[0]) or {}).get("node") == inventory()[0]:
        raise Usage("er loopt nog een run, wacht die af. Daarna verhuist de installatie alles van pve-update naar nightshift")
    me = Path(os.path.realpath(__file__))
    if not well_placed(me):
        source = me.read_bytes()
        try:
            was = re.search(r'^VERSION = "(.*?)"', PLACE.read_text(), re.M)
        except (OSError, ValueError):
            was = None
        PLACE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PLACE.with_name(".nightshift.new")
        tmp.unlink(missing_ok=True)
        with open(tmp, "xb", opener=lambda f, flags: os.open(f, flags, 0o600)) as f:
            f.write(source)
            f.flush()
            os.fsync(f.fileno())        # a power cut right now must not leave an empty program
        if os.geteuid() == 0:
            os.chown(tmp, 0, 0)
        os.chmod(tmp, 0o755)
        if was and PLACE.read_bytes() != source:
            half = PREV.with_name(PREV.name + ".new")       # on a full disk a half copy must not be the one to go back to
            shutil.copyfile(PLACE, half)
            os.chmod(half, 0o755)
            os.replace(half, PREV)
        os.replace(tmp, PLACE)
        print(paint(f"Nightshift {VERSION}", "bold", colors()) + (f" (was {was[1]})" if was and was[1] != VERSION else "") + "\n", flush=True)
        os.execv(sys.executable, [sys.executable, "-I", str(PLACE), "install", *argv])
    safe_script()
    on = colors()
    row = lambda name, text, good=True: print(Said(f"  {paint('✔' if good else '–', 'green' if good else 'dim', on)} {T(name):<14}{T(text)}"), flush=True)
    for d in os.environ.get("PATH", "").split(":"):
        for extra in (Path(d) / NEW, Path(d) / OLD):
            if d.startswith("/") and extra.is_file() and os.path.realpath(extra.parent) != os.path.realpath(PLACE.parent):
                row("Oude kopie", f"{extra} wordt niet meer gebruikt en mag weg", False)
    moved = Takeover() if Takeover.found() else None
    try:
        return install_rest(a, argv, row, moved)
    except (Exception, KeyboardInterrupt) as e:
        if not moved and PREV.exists() and "PVU_BACK" not in os.environ and not isinstance(e, Usage):
            put_back(argv, e)
        if not moved or moved.settled:
            raise
        good = moved.back()
        raise Fail(f"Nightshift {VERSION} start hier niet ({e}). Er is niets veranderd: je oude pve-update "
                   + ("draait weer." if good else "is teruggezet, maar de webinterface start niet. Kijk met: systemctl status pve-update-web")) from None


def install_rest(a, argv, row, moved):
    if moved:
        moved.take()
    if short_ours() or not (shutil.which("update") or os.path.lexists(PLACE.with_name("update"))):
        write_short("update")
    row("Commando", "nightshift" + (T(", of korter: update") if short_ours() else ", want 'update' is al iets anders"))
    plans, odd, other = read_plans(), odd_timers(), home_node(claim=True)
    for p in plans:
        write_plan(p["id"], p["days"], a.time if a.time and p["id"] == 0 else p["time"], p["argv"], p["on"], p["dates"], p["nth"], p["after"])
    if odd and not a.time:
        row("Planning", f"eigen aanpassing in {plan_files(odd[0])[2].name}, die blijft staan")
    elif other and not plans and not a.time:
        row("Planning", f"loopt al vanaf node {other}", False)
    elif PLAN_OFF.exists() and not plans and not a.time:
        row("Planning", "geen, zo ingesteld", False)
    elif a.no_timer and not plans:
        no_plans()                  # also for the next version, which installs itself without this option
        row("Planning", "geen", False)
    elif a.no_timer or plans and not (a.time and plans[0]["id"]):
        row("Planning", f"{len(plans)} schema{'' if len(plans) == 1 else chr(39) + 's'}" if plans else "geen", bool(plans))
    else:
        write_plan(0, range(7), a.time or "06:00", ["check", "all", "host"])
        row("Planning", f"elke dag om {a.time or '06:00'} een controle")
    round_sync()
    if other and not cmk_plugin()[1].exists():
        row("Checkmk", f"loopt al via node {other}", False)
    elif CMK_OFF.exists():
        row("Checkmk", "uit, zo ingesteld", False)
    elif cmk_plugin()[0].is_dir():
        quietly(cmd_checkmk, ["on"])
        row("Checkmk", "aan")
    else:
        row("Checkmk", "geen agent op deze node", False)
    if a.no_web:
        PREV.unlink(missing_ok=True)
        row("Webinterface", "overgeslagen, dus ook geen nacontrole, inhalen, wachtrij of bericht voor de patchronde", False)
        if moved:
            moved.settle(row)
        print(f"\nVerder: {'update' if short_ours() else 'nightshift'} help")
        return 0
    quietly(cmd_web, ["on", *([str(moved.port)] if moved and moved.port else [])])
    PREV.unlink(missing_ok=True)
    row("Webinterface", "draait")
    if moved:
        moved.settle(row)
    print()
    web_help()
    return 0


def write_short(name):
    f = PLACE.with_name(name)
    f.write_text(short_text())
    f.chmod(0o755)


class Takeover:
    """An installation up to and including 5.17 was called pve-update. It moves completely: settings, planning,
    history, queue, rights and web interface. Until settle() everything can be undone with back()."""
    WEB = [u.replace(NEW, OLD) for u in WEB_UNITS]

    @staticmethod
    def script():
        f = PLACE.with_name(OLD)
        try:
            return f if "\ndef cmd_install(argv):" in f.read_text() else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def units():
        return [u for u in sorted((ETC / "systemd/system").glob(f"{OLD}*"))
                if u.name in Takeover.WEB or re.fullmatch(OLD + r"(-plan-\d{1,3})?\.(service|timer)", u.name)]

    @staticmethod
    def files():
        # What the whole cluster shares moves with the node that maintains the cluster; until then everyone reads the old file
        shared = () if home_node() else (".toml", ".toml.vorige", ".node")
        return [(d / f"{OLD}{x}", d / f"{NEW}{x}") for d, xs in ((ETC_PVE, shared), (ETC, (".toml", ".toml.vorige")))
                for x in xs if (d / f"{OLD}{x}").exists()]

    @classmethod
    def found(cls):
        return bool(cls.script() or cls.units() or cls.files() or LOGDIR.with_name(OLD).is_dir())

    def __init__(self):
        self.undo, self.settled, self.port, self.short, self.fresh = [], False, None, None, not LOGDIR.exists()
        self.base, self.log = ETC / "systemd/system", LOGDIR.with_name(OLD)
        self.web = (self.base / self.WEB[0]).exists()
        self.plugin = cmk_plugin()[1].with_name(OLD)
        self.elsewhere = home_node()        # another node maintains this cluster, possibly still with the old version

    def take(self):
        if self.web:
            m = re.search(r"^ListenStream=(\d+)$", (self.base / self.WEB[0]).read_text(), re.M)
            self.port = int(m[1]) if m else None
            self.undo.append(lambda: subprocess.run(["systemctl", "start", *self.WEB], stderr=subprocess.DEVNULL))
            subprocess.run(["systemctl", "stop", *self.WEB], stderr=subprocess.DEVNULL)
        for old, new in self.files():
            if not new.exists():
                self.undo.append(lambda f=new: f.unlink(missing_ok=True))
                shutil.copyfile(old, new)
        if self.log.is_dir():
            LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            for f in sorted(self.log.iterdir()):
                to = LOGDIR / f.name
                if f.name in ("backups.json", "hosts.json") and to.exists():       # is updated by itself
                    f.unlink()
                elif not os.path.lexists(to):
                    self.undo.append(lambda a=to, b=f: os.rename(a, b))
                    os.rename(f, to)
        short = PLACE.with_name("update")
        if short_ours():
            self.short = short.read_text()
            self.undo.append(lambda: short.write_text(self.short))
        have = {p["id"] for p in read_plans()} | set(odd_timers())
        for p in read_plans(OLD):
            if p["id"] not in have:
                self.undo.append(lambda n=p["id"]: drop_plan(n))
                write_plan(p["id"], p["days"], p["time"], p["argv"], p["on"], p["dates"], p["nth"], p["after"])
        for n in odd_timers(OLD):       # changed by hand: taken along literally, only the name changes
            if n in have:
                continue
            (_, *old), (name, *new) = plan_files(n, OLD), plan_files(n)
            self.undo.append(lambda n=n: drop_plan(n))
            for f, to in zip(old, new):
                if f.exists():
                    to.write_text(f.read_text().replace(str(PLACE.with_name(OLD)), str(PLACE)))
            subprocess.run(["systemctl", "daemon-reload"], check=True)
            if os.path.lexists(self.base / f"timers.target.wants/{old[1].name}"):
                subprocess.run(["systemctl", "enable", "--quiet", "--now", f"{name}.timer"], check=True)

    def back(self):
        quietly(cmd_web, ["off"])
        subprocess.run(["userdel", WEB_USER], capture_output=True)
        cmk_plugin()[1].unlink(missing_ok=True)
        clean = True
        for step in reversed(self.undo):
            try:
                step()
            except OSError as e:
                clean = False
                print(f"terugzetten mislukte: {e}", file=sys.stderr)
        for f in (PLACE, PREV):
            f.unlink(missing_ok=True)
        if self.short:                      # up to 5.17 nightshift was a short command for pve-update
            PLACE.write_text(self.short)
            PLACE.chmod(0o755)
        if self.fresh and clean:            # the history is back in its old place, this is from the few seconds in between
            shutil.rmtree(LOGDIR, ignore_errors=True)
        if not self.web:
            return True
        time.sleep(1)
        return subprocess.run(["systemctl", "is-active", "--quiet", self.WEB[-1]]).returncode == 0

    def settle(self, row):
        self.settled = True
        units = self.units()
        subprocess.run(["systemctl", "disable", "--now", *(u.name for u in units if u.suffix != ".service" or u.name in self.WEB)], stderr=subprocess.DEVNULL)
        for u in units:
            u.unlink(missing_ok=True)
        subprocess.run(["systemctl", "daemon-reload"])
        subprocess.run(["userdel", f"{OLD}-web"], capture_output=True)
        for f in (self.plugin, MOTD.with_name(f"90-{OLD}"), PLACE.with_name(f".{OLD}.vorige"), PLACE.with_name(f".{OLD}.new")):
            f.unlink(missing_ok=True)
        for d in (WEB_TLS.with_name(f"{OLD}-tls"), RUNDIR.with_name(OLD)):
            shutil.rmtree(d, ignore_errors=True)
        with contextlib.suppress(OSError):
            self.log.rmdir()
        for old, _ in self.files():
            with contextlib.suppress(OSError):
                old.unlink()
        if not self.elsewhere:
            self.groups()
        if self.script():
            write_short(OLD)
        row("Verhuisd", "alles van pve-update, het oude commando werkt nog")
        if self.elsewhere:
            row("Let op", f"node {self.elsewhere} houdt dit cluster bij, installeer Nightshift ook daar", False)

    @staticmethod
    def groups():
        """Members of the old groups go to the new ones; the old one is only removed once everyone has moved."""
        def read():
            try:
                lines = [x.split(":") for x in (ETC_PVE / "user.cfg").read_text().splitlines()]
            except OSError:
                lines = []
            return ({x[1]: {u for u in re.split(r"[,; ]+", x[2]) if u} for x in lines if x[0] == "group" and len(x) > 2},
                    " ".join(":".join(x) for x in lines if x[0] == "acl"))
        for new, old in zip(ROLES, OLD_ROLES):
            have, _ = read()
            if old not in have:
                continue
            if new not in have:
                subprocess.run(["pveum", "group", "add", new], capture_output=True)
            for u in sorted(have[old]):
                subprocess.run(["pveum", "user", "modify", u, "--groups", new, "--append", "1"], capture_output=True)
            now, acl = read()
            if have[old] <= now.get(new, set()) and not re.search(rf"@{old}\b(?!-)", acl):
                subprocess.run(["pveum", "group", "delete", old], capture_output=True)


def cmd_uninstall(argv):
    p = parser("uninstall")
    p.add_argument("--purge", action="store_true")
    a = p.parse_args(argv)
    if any(running(st) for st in Runs().all(5)):
        raise Usage("er loopt nog een run, wacht die af of stop hem eerst: nightshift stop")
    if (d := read_roll()) and not d.get("end"):
        raise Usage("er worden nog hosts herstart, wacht dat af")
    if rehearsal_busy() or copy_lines():
        raise Usage("er staat nog een kopie waarop updates worden geprobeerd. Kijk met: nightshift rehearse")
    if door_lines():
        raise Usage("er staat nog een weg naar buiten open voor een machine. Die gaat vanzelf dicht, probeer het over een paar minuten")
    if Path(door_lease("host")).exists():       # a run that was killed left the way out of this node itself; it would end by itself
        HostGate(members().local).down()
    row, left = lambda name, text: print(Said(f"  {T(name):<18} {T(text)}"), flush=True), []
    snaps = []
    with contextlib.suppress(OSError, Fail):
        snaps = [] if home_node() else [(g["name"], g["snaps"]) for g in inventory()[1] if g.get("snaps")]
    had = (ETC / "systemd/system/nightshift-web.service").exists()
    quietly(cmd_web, ["off"])
    if had:
        subprocess.run(["userdel", WEB_USER], capture_output=True)
    row("webinterface", "weg" if had else "was er niet")
    had = read_plans() or odd_timers()
    quietly(cmd_timer, ["off"])
    for f in (*round_units(), *(ETC / "systemd/system" / f"{NEW}-rehearse.{x}" for x in ("service", "timer"))):
        if f.exists():
            subprocess.run(["systemctl", "disable", "--quiet", "--now", f.name], stderr=subprocess.DEVNULL)
            f.unlink()
    row("planning", "weg" if had else "was er niet")
    had = cmk_plugin()[1].exists()
    quietly(cmd_checkmk, ["off"])
    CMK_OFF.unlink(missing_ok=True)
    PLAN_OFF.unlink(missing_ok=True)
    row("Checkmk", "weg" if had else "was er niet")
    kept = [f for c in config_files() for f in (c, c.with_name(c.name + ".vorige")) if f.exists()] + [f for f in (MAIL_KEY, API_FILE, LINK_FILE, LINK_NODE, WAITING, EXT_FILE, DOORS) if f.exists()] + [LOGDIR] * LOGDIR.exists()
    if a.purge and (other := home_node()):          # that node still uses the settings of the cluster
        row("instellingen", f"van het cluster blijven staan, want node {other} gebruikt ze")
        kept = [f for f in kept if ETC_PVE not in f.parents]
    elif a.purge and (others := {n: v for n, v in sorted(versions_there().items()) if v is not None}):
        with_it = ", ".join(n for n, v in others.items() if v)
        row("instellingen", f"van het cluster blijven staan, want Nightshift staat ook op {with_it}" if with_it
            else f"van het cluster blijven staan, want niet te zien of Nightshift ook staat op {', '.join(others)}")
        left = [f for f in kept if ETC_PVE in f.parents]
        kept = [f for f in kept if f not in left]
    if a.purge:
        if LINK_FILE in kept and (conf := link_conf()):
            if conf["through"]:
                row("updates", "worden niet meer via het centraal overzicht opgehaald")
            row("overzicht", "weet dat dit cluster weg is" if link_leave(conf) else "gaf geen antwoord, haal dit cluster daar zelf ook weg")
        for f in kept:
            shutil.rmtree(f) if f.is_dir() else f.unlink()
            row("verwijderd", f)
        for x in (ETC_PVE / "user.cfg").read_text().splitlines() if (ETC_PVE / "user.cfg").exists() else []:
            g = x.split(":")
            if g[0] == "group" and g[1] in ROLES and not g[2]:      # only our own groups, and only if they are empty
                subprocess.run(["pveum", "group", "delete", g[1]], capture_output=True)
    for name in SHORTS:
        if short_ours(name):
            PLACE.with_name(name).unlink()
    had = PLACE.exists()
    PLACE.unlink(missing_ok=True)
    PREV.unlink(missing_ok=True)
    if COPIES.is_dir():
        shutil.rmtree(COPIES, ignore_errors=True)
    try:
        if home_node() is None:
            (ETC_PVE / "nightshift.node").unlink(missing_ok=True)
    except (OSError, Fail):
        pass
    row("script", "weg" if had else "was er niet")
    if snaps:       # nobody tidies those up any more, and they grow until the storage is full
        print("\nBlijven staan: snapshots van voor een update. Haal ze zelf weg in Proxmox, want ze blijven groeien")
        for name, L in snaps:
            print(Said(f"  {name}: {', '.join(L)}"))
    if keep := left if a.purge else kept:
        print("\nBewaard, verwijder ze zelf als je ze niet meer nodig hebt")
        for f in keep:
            print(f"  {f}")
    own = Path(AGENT).parent
    if a.purge and any((own / x).exists() for x in ("repo-backup", "host-backup")):
        print(f"\nBlijft staan: kopieën van je eigen repo's en /etc, in {own}")
    return 0


def web_page(lang, made={}):     # noqa: B006, made keeps the pages on purpose
    """The web page. The English one is the Dutch one with other text: PAGE_EN says how many characters stay, how many go and what replaces them."""
    if lang not in made:
        page, out, at = unpack(WEB_PAGE), [], 0
        for keep, drop, text in json.loads(unpack(PAGE_EN)) if lang == "en" else ():
            out += [page[at:at + keep], text]
            at += keep + drop
        made[lang] = "".join(out) + page[at:]
    return made[lang]


PAGE_EN = "@@PAGE_EN@@"

WEB_PAGE = "@@PAGE@@"
