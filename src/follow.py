# ------------------------------------------------------------------ taking the next step by itself
# The background service looks along every minute: machines that are new, just turned on, restored or reachable again
# are checked, whoever missed a planned run still gets a turn within the same window, and the day before
# a patch round a message goes out with what is still in the way.
HELD_FILE, CAUGHT_FILE = LOGDIR / "vastgehouden.json", LOGDIR / "ingehaald.json"
AHEAD_AT, FOLLOW_BY = 9, "Nightshift"
ROOM = {"linux": 1, "windows": 5}      # GB free; below this an update may get stuck


def small_file(path):
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def held():
    """{machine: when it was restored}. The planning skips it until someone releases it."""
    return {k: t for k, t in small_file(HELD_FILE).items() if isinstance(t, (int, float))}


def hold_back(change):
    """Changes the list; a run and the web interface may want that at the same time."""
    LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(LOGDIR / "vastgehouden.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        d = held()
        change(d)
        write_atomic(HELD_FILE, json.dumps(d))


def tell_home(key, word):
    """The schedules and the round run on the node that maintains the cluster, so the list over there counts. None when that is this node."""
    try:
        if not (home := home_node()):
            return None
    except Fail:        # /etc/pve is away for a moment
        return False
    n = members().nodes.get(home)
    return bool(n and n.online and n.run([str(PLACE), "rollback", key, word], timeout=60).rc == 0)


def was_restored(cfg, key, tell=True):
    """Holds back what was just restored. False when that is not wanted, or did not work."""
    if cfg.get("hold_restored"):
        try:
            hold_back(lambda d: d.update({key: time.time()}))
            return not tell or tell_home(key, "--hold") is not False
        except OSError:
            pass
    return False


def not_held(name):
    return f"de planning weet niet dat {name} is teruggezet en werkt hem straks weer bij. Geef hem de tag noupdate als dat niet mag"


def is_back(row, live, back):
    """Why this running machine deserves a check now, or nothing."""
    look = row["at"] or 0
    if back > look:
        return "teruggezet"
    if row["s"] == "new":
        return "nieuw"
    if row["s"] != "no":
        return ""
    if row["t"] == "staat uit":
        return "aangezet"
    if live.get("lock"):
        return ""
    if row["why"].startswith(("vergrendeld door Proxmox", "node ", "status is ")):
        return "weer vrij"
    return "agent" if row["t"] == "guest agent reageert niet" else ""


class Follow:
    """The steps of the background service. Everything goes through ordinary runs, with the same lock and the same log."""
    def __init__(self, doer):
        self.doer, self.runs = doer, Runs()
        self.off, self.last, self.ping, self.unit, self.rest = {}, {}, {}, None, False

    def step(self):
        if home_node() or lock_held(cluster_node()) or self.unit and self.doer.state(self.unit)[0]:
            return
        r = subprocess.run(["pvesh", "get", "/cluster/resources", "--type", "vm", "--output-format", "json"], capture_output=True, text=True, timeout=60)
        if r.returncode:
            return
        live = {str(x["vmid"]): x for x in json.loads(r.stdout) if x.get("vmid") and not x.get("template")}
        rows = {x["key"]: x for x in machines(self.runs.all())[2] if x["kind"] != "host" and x["key"] in live}
        if lock_held(cluster_node()):           # started meanwhile: a machine may be off for a moment now
            return
        self.stopped(rows, live)
        cfg = load_config()                     # last, so that what was just turned off really is off
        was, self.rest = self.rest, bool(paused(cfg))
        if was and not self.rest and Round(cfg).r["on"]:        # also when someone resumed on another node
            round_kick()
        if self.ahead(cfg):
            return
        if cfg["follow_up"] and (todo := self.wanted(rows, live, cfg)):
            return self.look(todo, rows)
        if cfg["catch_up"]:
            self.catch(rows, live, cfg)

    def stopped(self, rows, live):
        """Whoever was turned off outside Nightshift is shown as off here right away too."""
        for k, row in rows.items():
            if live[k].get("status") != "stopped" or live[k].get("lock") or row.get("pw"):
                self.off.pop(k, None)
                continue
            self.off[k] = self.off.get(k, 0) + 1
            if self.off[k] == 2 and not row.get("peek") and row["t"] != "staat uit" and "noupdate" not in row["tags"]:
                power_note(k, True, "ok")

    def wanted(self, rows, live, cfg):
        fresh = not any(x["at"] for x in rows.values())     # never checked yet: that first step is up to the user
        back, now, pace, todo = rolled(), time.time(), min(1, POLL), []
        for k, row in rows.items():
            x = live[k]
            if x.get("status") != "running" or x.get("uptime", 999) < 60 * pace or row.get("pw") or row.get("chk") or "noupdate" in row["tags"]:
                continue
            why = is_back(row, x, back.get(k, 0))
            if fresh and why != "teruggezet":
                continue
            since, rest = self.last.get(k, 0), 300 if why == "aangezet" else 0 if why == "teruggezet" and self.last.get(k, 0) < back[k] else 6 * 3600
            if not why or now - since < rest * pace:         # not the same machine over and over
                continue
            if why == "agent":                              # only knock first, otherwise a run is added every hour
                if now - self.ping.get(k, 0) < 600 * pace:
                    continue
                self.ping[k] = now
                if subprocess.run(["pvesh", "create", f"/nodes/{x['node']}/qemu/{k}/agent/ping"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode:
                    continue
            elif not self.runs_now(k, x):       # the cluster overview lags behind: whoever was just turned off is still on there
                continue
            todo.append(k)
        return todo

    @staticmethod
    def runs_now(k, x):
        """Asks the node itself whether this machine is really on now."""
        r = subprocess.run(["pvesh", "get", f"/nodes/{x['node']}/{'lxc' if x.get('type') == 'lxc' else 'qemu'}/{k}/status/current", "--output-format", "json"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        try:
            return r.returncode == 0 and json.loads(r.stdout).get("status") == "running"
        except (ValueError, AttributeError):
            return False

    def look(self, todo, rows):
        now = powers()
        todo = [k for k in todo if now.get(k, {}).get("st") != "busy"]      # turned on or off by hand meanwhile: that takes precedence
        if not todo:
            return
        for k in todo:
            self.last[k] = time.time()
            power_note(k, False, "ok", chk="start")
        self.unit = self.doer.launch(["_look", *todo], FOLLOW_BY, "vervolgcontrole")
        print(f"vervolgcontrole: {', '.join(rows[k]['name'] for k in todo)}", flush=True)

    def catch(self, rows, live, cfg):
        """Whoever missed a planned run and can take part now is still updated. Only while the window of that run is open."""
        if paused(cfg):
            return
        now, done, keep = time.time(), small_file(CAUGHT_FILE), held()
        for d in sorted(LOGDIR.glob("20*-*"), reverse=True)[:30]:
            if now - d.stat().st_mtime > 2 * 86400:
                break
            try:
                plan = json.loads((d / "plan.json").read_text())
                if plan.get("caught") or not plan.get("argv") or plan["mode"] != "run" or plan["by"] not in ("planning", ROUND_BY) or (plan.get("ends") or 0) < now + 900 * min(1, POLL):
                    continue
                st = read_state(d)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if not st.get("done") or st.get("stop"):
                continue
            if plan["by"] == ROUND_BY:
                rs = round_state()
                if rs["paused"] or rs["held"] or any(x.get("state") == "busy" for x in rs["waves"].values()):
                    continue
            seen = done.get(d.name, [])
            missed = [j["key"] for j in st["jobs"] if j["result"] == "skipped" and j["key"] in rows and j["key"] not in seen and j["key"] not in keep
                      and MISSED.match(j["msg"]) and rows[j["key"]]["s"] == "up" and (rows[j["key"]]["at"] or 0) > (st.get("end") or now) and live[j["key"]].get("status") == "running"]
            if not missed:
                continue
            done[d.name] = [*seen, *missed]
            write_atomic(CAUGHT_FILE, json.dumps(dict(sorted(done.items())[-50:])))
            self.unit = self.doer.launch(["run", *plan["argv"], *(["--plain"] if "--plain" not in plan["argv"] else [])], plan["by"], "inhalen", ends=plan["ends"],
                                         env={"PVU_ONLY": ",".join(missed), **({"PVU_LATE": plan["round"]} if plan.get("round") else {})})      # what the round asks of a machine, it still asks
            print(f"inhalen: {', '.join(rows[k]['name'] for k in missed)}", flush=True)
            return

    def ahead(self, cfg):
        """The day before the test group and before the weekend itself: check and report what is in the way."""
        rd = Round(cfg)
        st, now = round_state(), time.time()
        if not rd.r["on"] or not rd.r["ahead"] or not cfg["notify"] or st["paused"] or paused(cfg):
            return False
        t = rd.current(st, now)
        for kind, begin in ((("test", t["test"]),) if t["test"] < t["begin"] and rd.members()["test"] else ()) + (("main", t["begin"]),):
            day = time.localtime(begin)
            tag = f"{t['month']}:{kind}:{time.strftime('%m-%d', day)}"         # moved to another date: then again the day before that
            at = time.mktime((day.tm_year, day.tm_mon, day.tm_mday - 1, AHEAD_AT, 0, 0, 0, 0, -1))
            if at <= now < begin - 1800 and tag not in st["ahead"]:
                self.unit = self.doer.launch(["_ahead", kind], FOLLOW_BY, "controle voor de patchronde")
                round_state(lambda s: s.update(ahead=[*s["ahead"], tag][-8:]))      # only now: if starting fails, the next minute tries again
                return True
        return False


MISSED = re.compile(r"staat uit|status is|node .*is offline|vergrendeld door Proxmox|guest agent reageert niet|(de machine geeft )?geen antwoord|geen contact")


def cmd_look(argv):
    """Internal: waits until these machines can be reached and then checks them."""
    return rise(argv, lambda key: True, True, True, "vervolgcontrole")


# ------------------------------------------------------------------ the day before the patch round
def rooms(keys):
    """{machine: free GB on the tightest disk that updates go to}, as far as Proxmox knows."""
    def ask(path, *a):
        r = subprocess.run(["pvesh", "get", path, *a, "--output-format", "json"], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 else None
    out = {}
    for x in ask("/cluster/resources") or []:
        key = f"host:{x['node']}" if x.get("type") == "node" else str(x.get("vmid", ""))
        if key in keys and x.get("maxdisk") and x.get("disk") and x.get("type") in ("node", "lxc"):
            out[key] = (x["maxdisk"] - x["disk"]) / 1e9
    vms = [g for g in inventory()[1] if g["key"] in keys and g["kind"] == "vm"]

    def one(g):
        try:
            d = ask(f"/nodes/{g['node']}/qemu/{g['key']}/agent/get-fsinfo") or {}
            free = [(f["total-bytes"] - f["used-bytes"]) / 1e9 for f in d.get("result") or []
                    if f.get("total-bytes") and str(f.get("mountpoint")).upper().rstrip("\\") in ("/", "/VAR", "C:")]
            return g["key"], min(free, default=None)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired):
            return g["key"], None
    with ThreadPoolExecutor(8) as pool:
        out.update({k: v for k, v in pool.map(one, vms) if v is not None})
    return out


def obstacles(rows, rd, free, late, now):
    """[(kind, heading for one, heading for more, {machine: detail})] of what is in the way of an update tomorrow."""
    keep, out = held(), {}

    def add(kind, r, text=""):
        out.setdefault(kind, []).append((r["name"], text))
    for r in rows:
        k = r["key"]
        if k in keep:
            add("held", r)
        elif r["s"] == "no":
            add("off" if r["t"] == "staat uit" else "agent" if r["t"].startswith("guest agent") else "no", r, r["why"])
        elif r["s"] == "bad":
            add("bad", r, r["why"] or r["t"])
        if k in free and free[k] < ROOM["windows" if r["os"] == "windows" else "linux"] and r["s"] != "no":
            add("room", r, f"nog {free[k]:.1f} GB vrij")
        if r.get("unsafe") and r["s"] != "no":
            add("own", r)
        if not (rd.r["snapshot"] or rd.r["backup"]) and r["kind"] not in ("host", "ext") and r["backup"] is not None and r["s"] != "no" and (not r["backup"] or now - r["backup"] > 8 * 86400):
            add("backup", r, f"laatste backup is {ago(now - r['backup'])} oud" if r["backup"] else "geen backup gevonden")
        if r["name"] in late:
            add("late", r)
    heads = {"bad": ("heeft nu al een probleem", "hebben nu al een probleem", True, ""), "room": ("heeft weinig ruimte", "hebben weinig ruimte", True, "Een update kan daardoor mislukken."),
             "agent": ("is niet bereikbaar", "zijn niet bereikbaar", True, "De guest agent antwoordt niet, dan wordt de machine overgeslagen."),
             "no": ("wordt nu overgeslagen", "worden nu overgeslagen", True, ""), "late": ("past niet in het venster", "passen niet in het venster", True, "Begin eerder, eindig later of zet Tegelijk bijwerken hoger."),
             "own": ("wacht op jouw backup", "wachten op jouw backup", True, "Buiten Proxmox werkt Nightshift pas bij als jij een recente backup bevestigt."),
             "backup": ("heeft geen recente backup", "hebben geen recente backup", False, "Ze worden wel bijgewerkt."), "held": ("wacht tot jij hem vrijgeeft", "wachten tot jij ze vrijgeeft", False, "Teruggezet, daarom slaat de planning ze over."),
             "off": ("staat nu uit", "staan uit", False, "Wat uit staat wordt overgeslagen.")}
    need = []
    for kind, (one, many, bad, more) in heads.items():
        if L := out.get(kind):
            text = L[0][1] if len(L) == 1 and L[0][1] and kind not in ("off", "agent") else "; ".join(f"{n}: {T(x)}" for n, x in L[:6]) if kind == "room" else more
            need.append({"name": named([n for n, _ in L]), "head": one if len(L) == 1 else many, "bad": bad, "text": text[:400], "n": len(L), "who": {n for n, _ in L}})
    return need


def ahead_mail(kind):
    cfg, now = load_config(), time.time()
    rd, st = Round(cfg), round_state()
    view = round_view()
    waves = [w for w in view["waves"] if (w["id"] == "test") == (kind == "test") or kind == "main" and w["state"] == "wait"]
    keys = {k for w in waves for k in w["keys"]}
    rows = [r for r in machines(Runs().all())[2] if r["key"] in keys]
    late = {n for w in waves for n in (w["plan"] or {}).get("late", [])}
    need = obstacles(rows, rd, rooms(keys), late, now)
    red = {n for bad, who in [(a["bad"], a.pop("who")) for a in need] if bad for n in who}      # what the text calls trouble is red in the picture too
    hard, t = [a for a in need if a["bad"]], rd.current(st, now)
    begin, going = t["test"] if kind == "test" else t["begin"], [w["plan"] for w in waves if w["plan"] and w["plan"]["n"]]
    n, ends = sum(p["n"] for p in going), max((p["end"] for p in going), default=0)
    count_up, hosts = sum(r["u"] for r in rows), sum(r["reboot"] for r in rows)
    lost = sum(a["n"] for a in hard)
    head = "Alles staat klaar voor morgen" if not hard else f"{count(lost, 'machine vraagt', 'machines vragen')} nog aandacht voor morgen"
    rd.lapse(st, t)
    stuck_ = cap(st["held"]) if st["held"] else "akkoord" if kind == "main" and rd.asks(st, t, now) else ""
    lead = f"{'De testgroep begint' if kind == 'test' else 'De patchronde begint'} {day_name(begin)} om {hhmm(begin)}." + (f" Naar verwachting klaar om {hhmm(ends)}." if n and ends else "")
    if stuck_:           # whatever else is ready: without someone choosing nothing starts tomorrow
        head = "De patchronde wacht op je akkoord" if stuck_ == "akkoord" else "De patchronde staat stil"
        lead = "De testgroep is klaar. Zonder akkoord begint de rest niet." if stuck_ == "akkoord" else f"{stuck_}. Er wordt niets meer bijgewerkt tot jij kiest: opnieuw of toch door."
    inv = inventory()[1]
    nodes = {g["name"]: [] for g in inv if g["kind"] == "host"}
    look = {r["key"]: "bad" if r["name"] in red else {"bad": "bad", "up": "ok", "ok": "same", "re": "same"}.get(r["s"], "skip") for r in rows}
    for g in inv:
        if g["kind"] != "host":
            nodes.setdefault(g["node"], []).append(look.get(g["key"], "skip"))
    return {"cluster": cluster_name(), "title": round_title(t), "when": "de testgroep" if kind == "test" else f"weekend van {day_name(t['begin']).split(' ', 1)[1]}", "head": head, "lead": lead, "nodes": list(nodes.values()),
            "stats": [(n, "machine" if n == 1 else "machines", "gold"), (count_up, "update" if count_up == 1 else "updates", ""), (hosts, "wacht op herstart" if hosts == 1 else "wachten op herstart", ""),
                      (lost, "vraagt aandacht" if lost == 1 else "vragen aandacht", "bad") if hard else (0, "problemen", "ok")],
            "steps": None, "why": "", "attention": need, "changes": [], "notes": [], "next": None, "url": web_url(), "bad": len(hard) + bool(stuck_), "held": "", "lit": "Fel verlicht heeft updates, rood vraagt aandacht."}


def cmd_ahead(argv):
    """Internal: checks who takes part tomorrow and then sends the message."""
    kind = argv[0] if argv[:1] in (["test"], ["main"]) else "main"
    who = Round().members()
    keys = [g["key"] for w, L in who.items() for g in L if kind == "main" or w == "test"]
    if keys:
        subprocess.run([sys.executable, "-I", os.path.realpath(__file__), "check", *keys, "--plain"], stdin=subprocess.DEVNULL,
                       env=dict(os.environ, PVU_PATIENT="1", PVU_LABEL="controle voor de patchronde"))
    m = ahead_mail(kind)
    try:
        send_mail(load_config()["notify"], m)
    except Exception as e:
        print(f"melding versturen mislukt: {e}", file=sys.stderr, flush=True)
        return 1
    print("Klaar.")
    return 0
