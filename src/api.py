# ------------------------------------------------------------------ API: letting other programs look and give tasks
# Off until someone turns it on. Every key has its own role, its own machines, its own addresses and an end date. The executing part
# checks that once more. Creating keys and placing a new version is never possible here: those operations are not in it.
API_FILE = ETC_PVE / "priv/nightshift-api.json"      # only readable for root, on all nodes; of a key only a hash is stored
API_USED, API_ONCE, API_NEWS, API_SENT, API_TOLD = (LOGDIR / f"api-{x}.json" for x in ("gebruikt", "eenmalig", "nieuws", "verstuurd", "rechten"))
API_KEY = re.compile(r"nsk_([0-9a-f]{12})_([A-Za-z0-9_-]{43})")
API_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")
API_ROLES = ("view", "operate", "admin")
API_ONCE_MOST = 3000
API_RATE, API_KEEP = 300, 1000          # questions per minute per key; this many messages can still be requested
API_MOST = 50                           # this many keys
# What the executing part accepts from a key. The second group is about the whole cluster and does not fit a key for a few machines
API_OPS = {"start", "stop", "queue", "power", "rollback", "release", "tag"}
API_WHOLE = {"plan", "plandel", "roundact", "configset", "hostgo", "hoststop", "hostplan", "pause"}
API_NEVER = {"proxmox_roles", "mail", "notify", "ssh", "external", "before", "after", "must_work", "machines", "gateway_sources", "rehearse_sources"}     # who may come in, where messages go, commands of your own and what the host asks or lets through


def api_conf():
    """Without a readable file the API is off."""
    try:
        d = json.loads(API_FILE.read_text())
        return {"on": d["on"] is True, "keys": {i: k for i, k in d["keys"].items() if isinstance(k, dict) and k.get("role") in (1, 2, 3)}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"on": False, "keys": {}}


def is_api(user):
    return isinstance(user, str) and user.startswith("api!")       # an account in Proxmox cannot have this name: that always has an @ in it


def api_live(k):
    return not k.get("until") or time.time() < k["until"]


def api_may(k, who=None):
    """What a key may do right now: never more than the person who answers for it. If that person loses their rights, the key stops too."""
    return min(k["role"], (access_list() if who is None else who).get(k.get("by") or "", 0))


def api_key(user):
    """The valid key behind this name with the role it has right now, or None."""
    conf = api_conf()
    k = next((k for k in conf["keys"].values() if conf["on"] and f"api!{k['name']}" == user and api_live(k)), None)
    may = api_may(k) if k else 0
    return {**k, "role": may} if may else None


def role_of(user):
    if is_api(user):
        k = api_key(user)
        return k["role"] if k else 0
    if is_link(user):
        return link_role()
    return access_list().get(user, 0)


def by_itself(by):
    """Not started by a person: then the rest period and 'wait until I release it' apply."""
    return by in ("planning", ROUND_BY) or is_api(by) or is_link(by)


def api_scope(k, inv):
    """The machines this key may reach; None is all."""
    if k["only"] is None:
        return None
    want = set(k["only"])
    return {g["key"] for g in inv if g["kind"] != "host" and (g["key"] in want or any(f"tag:{t}" in want for t in g["tags"]))}


def api_check(user, op, q, inv):
    """The limits of a key, in the executing part: nothing gets past here."""
    k = api_key(user)
    if not k or op not in API_OPS | API_WHOLE:
        raise Deny("dit kan niet via de API")
    if op == "configset" and (not isinstance(q.get("values"), dict) or set(q["values"]) & API_NEVER):
        raise Deny("deze instelling kan niet via de API")
    mine = api_scope(k, inv)
    if op == "queue" and not any(x["id"] == q.get("id") and x["user"] == user for x in read_queue()["items"]) and (mine is not None or k["role"] < 3):
        raise Deny("deze opdracht is niet van deze sleutel", 404)
    if mine is None:
        return
    if op in API_WHOLE:
        raise Deny("deze sleutel geldt voor bepaalde machines, dit gaat over het hele cluster")
    if op == "start":
        s = q.get("spec")
        if not isinstance(s, dict) or s.get("os") or s.get("nodes") or not isinstance(s.get("pick"), list) or not s["pick"]:
            raise Deny("deze sleutel mag niet bij die machines")
        asked = [*s["pick"], *(s.get("also") or [])]
    elif op == "stop":
        st = next((st for st in Runs().all(5) if st["run"] == q.get("run")), None)
        asked = [j["key"] for j in st["jobs"]] if st else []
    else:
        asked = q["keys"] if isinstance(q.get("keys"), list) else [q.get("key")] if op != "queue" else []
    if any(not isinstance(x, str) or x not in mine for x in asked):
        raise Deny("deze sleutel mag niet bij die machines")


def stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) if t else None


def read_json(path, empty):
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, type(empty)) else empty
    except (OSError, ValueError):
        return empty


# -- what another program gets to see: fixed English words, regardless of the language of the screen
API_STATE = {"new": "unknown", "ok": "up_to_date", "up": "updates", "re": "restart", "bad": "attention", "no": "skipped"}
API_RESULT = {"ok": "ok", "uptodate": "up_to_date", "unhealthy": "attention", "failed": "failed", "rolledback": "rolled_back", "skipped": "skipped"}
API_MODE = {"check": "check", "run": "update", "reboot": "restart", "repair": "repair", "remove": "remove", "agent": "agent", "upgrade": "upgrade"}
API_TYPE = {"lxc": "container", "vm": "vm", "ext": "external", "host": "host"}
API_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
API_RULE = {"skip": "noupdate", "test": "canary", "last": "last", "important": "important", "snapshot": "snapshot", "backup": "backup-first"}
API_ROUND = {"approve": "ok", "continue": "go", "retry": "again", "test": "test", "pause": "pause", "resume": "resume", "skip": "skip", "unskip": "unskip", "move": "move"}


def api_machine(m):
    d = m.get("docker") or {}
    off = m["t"] == "staat uit"
    return {"id": m["key"], "name": m["name"], "node": m["node"], "type": API_TYPE[m["kind"]], "os": "proxmox" if m["os"] == "host" else m["os"] if m["os"] != "onbekend" else "unknown",
            "system": m["sys"], "state": "off" if off else "no_agent" if m["t"].startswith("guest agent") else API_STATE.get(m["s"], "unknown"), "updates": m["u"],
            "security_updates": m["sec"], "attacked_updates": m["hot"], "docker_updates": len(d.get("new") or []) + len(d.get("solo") or []) if d.get("n") else None, "restart_needed": m["reboot"],
            "held": bool(m.get("held")), "gateway": bool(m.get("gw")), "text": T(m["t"]), "reason": T(m["why"]), "checked": stamp(m["at"]), "backup": stamp(m["backup"]), "snapshot": stamp(m["snap"]), "tags": m["tags"]}


def api_run(st, mine=None, rows=False):
    """A run, with only the machines the key may reach. None if none of those are in it."""
    J = [j for j in st["jobs"] if mine is None or j["key"] in mine]
    if mine is not None and not J:
        return None
    live = running(st)
    count_of = {}
    for j in J:
        r = API_RESULT.get(j["result"]) or ("running" if live and j["start"] else "waiting" if live else "aborted")
        count_of[r] = count_of.get(r, 0) + 1
    out = {"id": st["run"], "order": st.get("task"), "type": API_MODE.get(st["mode"], st["mode"]), "state": "running" if live else "stopped" if st["stop"] else "finished" if st["done"] else "aborted",
           "ok": None if live else bool(st["done"] and not st["stop"]) and not any(count_of.get(x) for x in ("failed", "attention", "rolled_back", "aborted")) and not (st["mode"] != "check" and any(map(stuck, J)) and not (count_of.get("ok") or count_of.get("up_to_date"))),
           "by": st.get("by") or "CLI", "started": stamp(st["start"]), "ended": stamp(st["end"]), "stopped_because": None if not st["stop"] else T(st["stop"]) if mine is None else "stopped", "count": count_of}
    if rows:
        out["machines"] = [{"id": j["key"], "name": j["name"], "node": j["node"], "result": API_RESULT.get(j["result"]) or ("running" if live and j["start"] else "waiting" if live else "aborted"),
                            "updated": int(m[0]) if mode_of(st, j) != "check" and j["result"] == "ok" and (m := re.match(r"\d{1,6}", j["msg"])) else 0, "restart_needed": bool(j["reboot"]),
                            "progress": j["pct"], "message": T(j["msg"] or "")} for j in J]
    return out


# Names the caller may see, and fields with fixed words: a machine called "linux" may not hide those
API_KEEPS = {"id", "name", "names", "node", "tags", "by", "order", "type", "run", "version", "state", "os", "system", "result", "role", "action"}
HOOK_MOST = float(os.environ.get("PVU_HOOKMOST", "30"))         # seconds for the whole message, however slowly the other side answers


def api_clean(x, inv, mine):
    """Takes the names of machines the key may not reach out of all texts."""
    if mine is None:
        return x
    own = {g["name"].lower() for g in inv if g["key"] in mine or g["kind"] == "host"}
    names = sorted({g["name"] for g in inv if g["name"] and g["name"].lower() not in own}, key=len, reverse=True)
    if not names:
        return x
    find = re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, names))})(?![\w-])", re.I)

    def clean(v):
        if isinstance(v, dict):
            return {a: b if a in API_KEEPS else clean(b) for a, b in v.items()}
        return [clean(b) for b in v] if isinstance(v, list) else find.sub("***", v) if isinstance(v, str) else v
    return clean(x)


def api_news(items, k, inv, runs):
    """Messages, with only what belongs to this key."""
    mine, out, past = api_scope(k, inv), [], {}
    if any(x["type"] == "run.finished" for x in items):
        past = {st["run"]: st for st in runs.all()}
    for x in items:
        x = dict(x)
        by, bad = x.pop("order_by", None), x.pop("bad", None)
        if x["type"] == "run.finished":
            st = past.get(x["run"])
            r = st and api_run(Runs.read(LOGDIR / st["run"]) if st["light"] else st, mine, True)
            if not r:               # not of this key, or the log has been cleaned up already
                continue
            x.update(ok=bool(r["ok"]), machines=r.pop("machines"), order=r.pop("order"), run=r)
        elif mine is not None:
            if by != f"api!{k['name']}" and not any(m["id"] in mine for m in x["machines"]):
                continue
            x["machines"] = [m for m in x["machines"] if m["id"] in mine]
            if bad:             # known per machine how it went: only count the own machines
                x["message"] = "; ".join(v for i, v in bad.items() if i in mine)
                x["ok"] = not x["message"]
        out.append(api_clean(x, inv, mine))
    return out


# -- the fixed addresses. (method, address, role, function, explanation, fields)
WHO = {"machines": (list, "namen of nummers"), "all": (list, "of een groep: linux, windows, hosts"), "nodes": (list, "alleen op deze hosts"), "not": (list, "deze niet")}
HOW = {"parallel": (int, "zoveel tegelijk per host"), "until": (str, "na deze tijd niets nieuws, 06:00"), "queue": (bool, "achteraan aansluiten als er iets loopt [standaard: ja]")}
GO = {"reboot": (bool, "herstarten als dat nodig is")}
UPD = {"snapshot": (bool, "eerst een snapshot"), "backup": (bool, "eerst een backup"), **GO, "rollback": (bool, "terugdraaien als het misgaat"), "only_with_backup": (bool, "alleen met een verse backup"),
       "security_only": (bool, "alleen beveiligingsupdates"), "docker": (bool, "ook Docker"), "apps": (bool, "ook apps van community-scripts en andere"), "extras": (bool, "ook Docker, Snap en Flatpak"), "start_stopped": (bool, "ook machines die uit staan"),
       "rest_now": (bool, "niet wachten op de testgroep"), "backup_always": (bool, "ook een backup als er niets bij te werken is")}
API_FLAG = {"snapshot": "snapshot", "backup": "backup_first", "reboot": "reboot", "rollback": "auto_rollback", "only_with_backup": "with_backup", "security_only": "security", "docker": "docker", "apps": "apps",
            "extras": "extras", "start_stopped": "start_stopped", "restart": "now", "rest_now": "rest_now", "backup_always": "backup_always"}
ROUTES = (
    ("GET", "", 1, "about", "versie, cluster en wat deze sleutel mag", {}),
    ("GET", "openapi.json", 1, "openapi", "deze lijst, voor programma's", {}),
    ("GET", "machines", 1, "machines", "alle machines met hun stand (?state= ?os= ?node= ?tag=)", {}),
    ("GET", "machines/{machine}", 1, "machine", "één machine, met wat er klaarstaat", {}),
    ("GET", "machines/{machine}/software", 1, "software_of", "wat er op die machine staat", {}),
    ("GET", "summary", 1, "summary", "de stand in een paar getallen, voor een dashboard", {}),
    ("GET", "metrics", 1, "metrics", "dezelfde stand per machine, voor Prometheus", {}),
    ("GET", "software", 1, "software", "alle software en op welke machines", {}),
    ("GET", "runs", 1, "runs", "wat er is gedaan (?limit=)", {}),
    ("GET", "runs/{run}", 1, "run", "één run, per machine", {}),
    ("GET", "runs/{run}/changes", 1, "run_changes", "welke pakketten veranderden", {}),
    ("GET", "runs/{run}/log/{machine}", 1, "log", "het logboek van één machine", {}),
    ("GET", "events", 1, "events", "meldingen na een nummer (?after= ?limit=)", {}),
    ("GET", "orders/{order}", 1, "order", "hoe het met een opdracht staat", {}),
    ("GET", "queue", 1, "queue", "de wachtrij", {}),
    ("GET", "schedules", 1, "schedules", "de vaste schema's", {}),
    ("GET", "round", 1, "round", "de patchronde", {}),
    ("GET", "pause", 1, "paused", "of het cluster gepauzeerd is", {}),
    ("GET", "hosts", 3, "hosts_down", "wat er gebeurt als een host herstart of uitvalt", {}),
    ("GET", "settings", 3, "settings", "de instellingen", {}),
    ("POST", "check", 2, "start", "machines controleren", {**WHO, **HOW}),
    ("POST", "update", 2, "start", "machines bijwerken", {**WHO, **UPD, **HOW}),
    ("POST", "restart", 2, "start", "herstarten wat dat nodig heeft", {**WHO, "always": (bool, "ook als het niet nodig is"), **HOW}),
    ("POST", "repair", 2, "start", "machines repareren", {**WHO, **GO, **HOW}),
    ("POST", "remove", 3, "start", "software verwijderen", {**WHO, "software": (list, "wat er weg moet"), **HOW}),
    ("POST", "agent", 3, "start", "guest agent regelen", {**WHO, "restart": (bool, "herstarten als dat nodig is"), **HOW}),
    ("POST", "power", 2, "power", "aan- of uitzetten", {"machines": WHO["machines"], "action": (str, "on, off of restart"), "hard": (bool, "zonder netjes afsluiten, alleen beheer")}),
    ("POST", "restore", 3, "restore", "een machine terugzetten", {"machine": (str, "naam of nummer"), "snapshot": (str, "naam, of latest"), "backup": (bool, "uit de nieuwste backup")}),
    ("POST", "release", 3, "release", "na terugzetten weer meenemen", {"machines": WHO["machines"]}),
    ("POST", "rules", 3, "rules", "vaste regel op machines", {"machines": WHO["machines"], "rule": (str, ", ".join(API_RULE)), "on": (bool, "aan of uit")}),
    ("POST", "runs/{run}/stop", 2, "stop", "niets nieuws meer beginnen", {"force": (bool, "meteen afbreken, alleen beheer")}),
    ("DELETE", "queue/{order}", 2, "unqueue", "uit de wachtrij halen", {}),
    ("POST", "schedules", 3, "schedule", "schema maken", {"days": (list, "mon tot en met sun"), "dates": (list, "in plaats van days: dagen van de maand, 1 tot en met 31 of last"), "weeks": (list, "bij days: alleen de 1e, 2e, 3e, 4e of last van de maand"), "days_after": (int, "bij weeks: zoveel dagen na die dag, 1 tot en met 28"), "time": (str, "06:00"), "type": (str, "check, update of restart"), "all": WHO["all"], "nodes": WHO["nodes"], **UPD}),
    ("DELETE", "schedules/{schedule}", 3, "unschedule", "schema weghalen", {}),
    ("POST", "pause", 3, "pause", "het hele cluster pauzeren", {"until": (str, "tot en met deze datum, zonder: tot je hervat"), "reason": (str, "waarom")}),
    ("POST", "resume", 3, "resume", "het cluster hervatten", {}),
    ("POST", "round/{action}", 3, "roundact", "patchronde: " + ", ".join(API_ROUND), {"date": (str, "bij move: de zaterdag")}),
    ("POST", "hosts/restart", 3, "hosts", "Proxmox-hosts één voor één herstarten", {"hosts": (list, "namen van de hosts"), "fixed": (str, "machines die niet kunnen verhuizen: off of skip"), "back": (bool, "daarna terugverhuizen"), "ceph_stop": (bool, "ook als Ceph daardoor opslag stilzet")}),
    ("POST", "hosts/stop", 3, "hosts_stop", "daarna geen host meer", {}),
    ("PATCH", "settings", 3, "set", "instellingen wijzigen, null is weer standaard", {"values": (dict, "naam en waarde")}),
)
API_CODES = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed", 409: "conflict", 422: "key_reused", 429: "too_many_requests", 503: "unavailable", 504: "timeout"}


class Ask:
    """One question to the API, after the key was approved."""
    def __init__(self, gate, k, method, path, query, body):
        self.gate, self.k, self.user, self.role = gate, k, f"api!{k['name']}", k["role"]
        self.query, self.body, self.path, self.part = query, body, path, {}
        self.inv = inventory()[1]
        self.mine = api_scope(k, self.inv)
        hits = [(r, p) for r in ROUTES if (p := self.fits(r[1], path)) is not None]
        self.route, self.part = next(((r, p) for r, p in hits if r[0] == method), (None, {}))
        if not self.route:
            raise Deny("dit adres bestaat, maar niet op deze manier", 405) if hits else Deny("dit adres bestaat niet", 404)

    @staticmethod
    def fits(pattern, path):
        a, b = pattern.split("/"), path.split("/")
        if len(a) != len(b):
            return None
        out = {}
        for x, y in zip(a, b):
            if x[:1] == "{":
                out[x[1:-1]] = y
            elif x != y:
                return None
        return out

    def go(self):
        _, _, role, name, _, fields = self.route
        if self.role < role:
            self.gate.audit(self.user, f"geweigerd: {self.path}, te weinig rechten", True)
            raise Deny("daar heb je geen rechten voor")
        for f, v in self.body.items():
            if f not in fields:
                raise Deny(f"onbekend veld: {f[:40]}", 400)
            if type(v) is not fields[f][0]:
                raise Deny(f"veld {f}: verkeerd soort waarde", 400)
        a = getattr(self, f"do_{name}")()
        if name in ("about", "openapi", "summary", "metrics"):      # nothing about other machines in it, and an address has to stay an address
            return a
        return (a[0], api_clean(a[1], self.inv, self.mine)) if isinstance(a, tuple) else api_clean(a, self.inv, self.mine)

    def act(self, op, **q):
        """To the executing part, which checks the rights and the machines once more itself."""
        if self.role < role_for(op, q):
            self.gate.audit(self.user, f"geweigerd: {op}, te weinig rechten", True)
            raise Deny("daar heb je geen rechten voor")
        a = self.gate.pass_on(op, q, self.user)
        if a.get("code") != 200:
            raise Deny(a.get("error") or "mislukt", a.get("code") or 500)
        return a

    # -- pointing at machines
    def sees(self, key):
        return self.mine is None or key in self.mine

    def one(self, word):
        """A number or a name; if it does not exist or does not belong to the key, the answer is the same."""
        word = str(word)
        got = [g for g in self.inv if self.sees(g["key"]) and word == g["key"]] or [g for g in self.inv if self.sees(g["key"]) and word.lower() == g["name"].lower()]
        if len(got) != 1:
            raise Deny(f"machine {word[:60]} bestaat niet" if not got else f"er zijn meer machines met de naam {word[:60]}, gebruik het nummer", 404 if not got else 400)
        return got[0]

    def some(self, field="machines"):
        words = self.body.get(field) or []
        if any(type(w) not in (str, int) for w in words) or len(words) > 2000:
            raise Deny("ongeldige opdracht", 400)
        return list(dict.fromkeys(self.one(w)["key"] for w in words))

    def spec(self, act):
        """Turns a question into the same task as the screen; the executing part checks it."""
        b, groups = self.body, self.body.get("all") or []
        if any(o not in ("linux", "windows", "hosts") for o in groups) or bool(groups) == bool(b.get("machines")):
            raise Deny("geef machines, of all met linux, windows of hosts", 400)
        if b.get("nodes") and not groups:
            raise Deny("nodes hoort bij all", 400)
        spec = {"act": act, "pick": self.some(), "os": ["host" if o == "hosts" else o for o in groups], "nodes": b.get("nodes") or [], "also": [], "skip": self.some("not"),
                "flags": [API_FLAG[f] for f in API_FLAG if b.get(f) is True], "remove": b.get("software") or [], "parallel": b.get("parallel"), "until": b.get("until")}
        if spec["pick"]:
            spec["pick"], spec["skip"] = [k for k in spec["pick"] if k not in spec["skip"]], []
        elif self.mine is not None:         # a group here means: everything of that kind the key may reach
            keep = held()
            spec["pick"] = [g["key"] for g in self.inv if g["key"] in self.mine and g["os"] in spec["os"] and (not spec["nodes"] or g["node"] in spec["nodes"]) and g["key"] not in spec["skip"]
                            and "noupdate" not in g["tags"] and (act == "check" or g["key"] not in keep)]
            spec["os"], spec["nodes"], spec["skip"], spec["group"] = [], [], [], True
        if not spec["pick"] and not spec["os"]:
            raise Deny("er blijft geen machine over", 409)
        if b.get("always") is True:
            if groups:
                raise Deny("always kan alleen met machines", 400)
            spec["also"] = list(spec["pick"])
        return spec

    # -- looking
    def do_about(self):
        return {"api": 1, "version": VERSION, "cluster": cluster_name(), "node": cluster_node(), "time": stamp(time.time()),
                "key": {"name": self.k["name"], "role": API_ROLES[self.role - 1], "machines": self.k["only"] or "all", "until": stamp(self.k.get("until"))}}

    def do_openapi(self):
        return api_document()

    def rows(self):
        return [m for m in machines(self.gate.runs.all())[2] if self.sees(m["key"])]

    def do_machines(self):
        L = [{**api_machine(m), "busy": bool(m.get("pw"))} for m in self.rows()]
        for f, key in (("state", "state"), ("os", "os"), ("node", "node")):
            if f in self.query:
                L = [m for m in L if m[key] == self.query[f]]
        if "tag" in self.query:
            L = [m for m in L if self.query["tag"].lower() in m["tags"]]
        return {"machines": L, "total": len(L)}

    def do_machine(self):
        key = self.one(self.part["machine"])["key"]
        d = self.gate.op_machine({"key": key}, None, self.role)
        packs_of = lambda L: [{"name": x["n"], "from": x["o"] or None, "to": x["v"] or None, "security": x["s"], **({"attacked": x["hot"]} if "hot" in x else {})} for x in L]
        return {**api_machine(d["row"]), "ready": packs_of(d["ready"]), "last_changes": {"at": stamp(d["done"]["at"]), "packages": packs_of(d["done"]["L"])} if d["done"] else None,
                "snapshots": d["snaps"], "notes": [{"title": T(n["title"]), "detail": T(n["detail"] or ""), "info": bool(n["info"])} for n in d["notes"]],
                "docker": {k: d["row"]["docker"].get(k) for k in ("n", "new", "solo")} if (d["row"].get("docker") or {}).get("n") else None,
                "history": [{"run": p["run"], "type": API_MODE.get(p["mode"], p["mode"]), "started": stamp(p["start"]), "text": T(p["t"])} for p in d["past"]]}

    def latest(self):
        """The latest run that did more than look, of what this key may see; and whether something runs now."""
        busy, last = False, None
        for st in self.gate.runs.all():
            r = api_run(st, self.mine)
            busy = busy or bool(r and r["state"] == "running")
            if r and not last and r["state"] != "running" and r["type"] != "check":
                last = api_run(Runs.read(LOGDIR / st["run"]) if st["light"] else st, self.mine)
            if last:
                break
        return busy, last

    def do_summary(self):
        L = [api_machine(m) for m in self.rows()]
        n = lambda state: sum(m["state"] == state for m in L)
        (busy, last), seen = self.latest(), [m["checked"] for m in L if m["checked"]]
        return {"machines": len(L), "up_to_date": n("up_to_date"), "with_updates": sum(bool(m["updates"]) for m in L), "updates": sum(m["updates"] or 0 for m in L),
                "security_updates": sum(m["security_updates"] or 0 for m in L), "attacked_updates": sum(m["attacked_updates"] or 0 for m in L), "restart_needed": sum(bool(m["restart_needed"]) for m in L), "attention": n("attention"),
                "unknown": n("unknown"), "checked": max(seen, default=None), "running": busy,
                "last_run": last and {k: last[k] for k in ("id", "type", "ok", "ended")}, "version": VERSION}

    def do_metrics(self):
        """The text form of Prometheus. What is not known is left out, so it never looks like zero."""
        quote = lambda v: str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
        out, rows = [], [(m, api_machine(m)) for m in self.rows()]
        busy, last = self.latest()

        def add(name, text, values):
            out.extend((f"# HELP nightshift_{name} {text}", f"# TYPE nightshift_{name} gauge"))
            out.extend(f"nightshift_{name}{'{' + ','.join(f'{k}=' + chr(34) + quote(v) + chr(34) for k, v in tags.items()) + '}' if tags else ''} {value:.15g}" for tags, value in values)
        who = lambda a: {"id": a["id"], "name": a["name"], "node": a["node"], "type": a["type"]}
        known = [(m, a) for m, a in rows if m["at"]]
        add("info", "Version of Nightshift", [({"version": VERSION, "cluster": cluster_name()}, 1)])
        add("machine_state", "How a machine stands: always 1, the state is a label", [({**who(a), "state": a["state"]}, 1) for _, a in rows])
        add("machine_updates", "Updates that wait", [(who(a), a["updates"] or 0) for _, a in known])
        add("machine_security_updates", "Security updates that wait", [(who(a), a["security_updates"] or 0) for _, a in known])
        add("machine_attacked_updates", "Updates that wait and close a flaw that is being attacked now", [(who(a), a["attacked_updates"] or 0) for _, a in known])
        add("machine_restart_needed", "1 if a restart is needed", [(who(a), bool(a["restart_needed"])) for _, a in known])
        add("machine_checked_timestamp_seconds", "When it was last looked at", [(who(a), m["at"]) for m, a in known])
        add("machine_backup_timestamp_seconds", "When the newest backup was made", [(who(a), m["backup"]) for m, a in rows if m["backup"]])
        add("run_active", "1 if something is running now", [({}, busy)])
        if last:
            add("last_run_ok", "1 if the latest run that changed something went well", [({"type": last["type"]}, last["ok"] is True)])
        return "\n".join(out) + "\n"

    def do_software_of(self):
        key = self.one(self.part["machine"])["key"]
        m = soft_seen().get(key)
        return {"id": key, "seen": stamp(m and m.get("t")), "software": [{"id": i, "name": n, "chosen": bool(own)} for i, n, own in m["p"]] if m else []}

    def do_software(self):
        seen = {k: m for k, m in soft_seen().items() if self.sees(k) and any(g["key"] == k for g in self.inv)}
        return {"software": [{"id": i, "machines": x["on"], "chosen": x["own"], "names": sorted(x["as"])[:3]} for i, x in sorted(soft_table(seen).items())], "machines_seen": len(seen)}

    def limit(self, most, normal):
        n = self.query.get("limit", str(normal))
        if not re.fullmatch(r"\d{1,4}", n) or not 1 <= int(n) <= most:
            raise Deny(f"limit is een getal van 1 tot en met {most}", 400)
        return int(n)

    def do_runs(self):
        out, n = [], self.limit(200, 50)
        for st in self.gate.runs.all():
            st = Runs.read(LOGDIR / st["run"]) if st["light"] else st
            if (r := api_run(st, self.mine)):
                out.append(r)
            if len(out) >= n:
                break
        return {"runs": out}

    def find(self):
        st = self.gate.find({"run": self.part["run"]})
        if not api_run(st, self.mine):
            raise Deny("deze run bestaat niet meer", 404)
        return st

    def do_run(self):
        return api_run(self.find(), self.mine, True)

    def do_run_changes(self):
        st = self.find()
        st = {**st, "jobs": [j for j in st["jobs"] if self.sees(j["key"])]}
        return {"run": st["run"], "changes": [{"name": x["n"], "from": x["o"] or None, "to": x["v"] or None, "security": x["s"], "machines": x["on"]} for x in run_changes(st)[:3000]]}

    def do_log(self):
        st, g = self.find(), self.one(self.part["machine"])
        if not any(j["key"] == g["key"] for j in st["jobs"]):
            raise Deny("deze machine zat niet in die run", 404)
        return {"run": st["run"], "machine": g["key"], "log": self.gate.op_machine({"key": g["key"], "run": st["run"]}, None, self.role)["log"]}

    def do_events(self):
        after, d = self.query.get("after", "0"), read_json(API_NEWS, {})
        if not re.fullmatch(r"\d{1,12}", after):
            raise Deny("after is het nummer van de laatste melding die je hebt", 400)
        L, n = [x for x in d.get("items", []) if x["id"] > int(after)], self.limit(500, 100)
        # next is the last one looked at, even if nothing of it belongs to this key
        return {"events": api_news(L[:n], self.k, self.inv, self.gate.runs), "next": L[:n][-1]["id"] if L else max(int(after), d.get("n", 0)), "more": len(L) > n}

    def do_order(self):
        n = self.part["order"]
        for i, x in enumerate(self.waiting()):
            if x["id"] == n:
                return {"order": n, "state": "waiting", "position": i + 1}
        d = read_json(API_NEWS, {})
        if t := (d.get("tasks") or {}).get(n):
            if self.mine is None or set(t["keys"]) <= self.mine:
                return {"order": n, "state": "running", "type": t["type"]}
        if e := next(iter(api_news([e for e in d.get("items", []) if e.get("order") == n and e["type"] != "run.finished"], self.k, self.inv, self.gate.runs)), None):
            return {"order": n, "state": "finished", "type": e["type"].split(".")[0], "ok": e["ok"], "message": e.get("message", "")}
        for st in self.gate.runs.all()[:200]:
            if st.get("task") == n and (r := api_run(st, self.mine, True)):
                return {"order": n, "state": "running" if r["state"] == "running" else "finished", "type": r["type"], "ok": r["ok"], "run": r}
        raise Deny("deze opdracht is niet bekend", 404)

    def waiting(self):
        return [x for x in read_queue()["items"] if self.mine is None or x["user"] == self.user or x["spec"]["pick"] and set(x["spec"]["pick"]) <= self.mine]

    def do_queue(self):
        d = read_queue()
        return {"queue": [{"order": x["id"], "type": API_MODE[x["spec"]["act"]], "by": x["user"], "since": stamp(x["at"]), "text": T(x["label"]) if self.mine is None else ""} for x in self.waiting()],
                "paused": bool(d["paused"])}

    def whole(self):
        if self.mine is not None:
            raise Deny("deze sleutel geldt voor bepaalde machines, dit gaat over het hele cluster")

    def do_schedules(self):
        self.whole()
        return {"schedules": [{"id": p["id"], "on": p["on"], "days": [API_DAYS[d] for d in p["days"]] if p["days"] and not p["dates"] else [], "dates": ["last" if d < 0 else d for d in p["dates"]], "weeks": ["last" if n < 0 else n for n in p["nth"]], "days_after": p["after"], "time": p["time"], "command": shlex.join(p["argv"])} for p in read_plans()]}

    def do_round(self):
        self.whole()
        v = round_view(self.gate.runs.all())
        return {"on": v["set"]["on"], "state": v["state"], "month": v["month"], "begin": stamp(v["begin"]), "end": stamp(v["end"]), "waiting_for": T(v["why"] or ""), "waves": [
            {"id": w["id"], "state": w["state"], "machines": w["keys"], "done": w["done"], "failed": w["bad"], "run": w["run"], "expected_end": stamp((w["plan"] or {}).get("end"))} for w in v["waves"]]}

    def do_settings(self):
        self.whole()
        cfg = load_config()
        return {"settings": {k: cfg[k] for k in DEFAULTS if k not in API_NEVER}}

    # -- doing
    def do_start(self):
        act = next(k for k, v in API_MODE.items() if v == self.path)
        a = self.act("start", spec=self.spec(act), queue=self.body.get("queue") is not False)
        return 202, {"order": a.get("id"), "state": "waiting" if a.get("queued") else "running", "position": a.get("queued"), "run": a.get("run")}

    def do_power(self):
        do = {"on": "aan", "off": "uit", "restart": "opnieuw"}.get(self.body.get("action"))
        if not do or not self.body.get("machines"):
            raise Deny("geef machines, en als action on, off of restart", 400)
        return 202, {"order": self.act("power", keys=self.guests(), doe=do, hard=self.body.get("hard") is True)["task"], "state": "running"}

    def guests(self):
        keys = self.some()
        if not keys or any(k.startswith("host:") for k in keys):
            raise Deny("geef de machines, zonder hosts", 400)
        return keys

    def do_restore(self):
        g, snap = self.one(self.body.get("machine", "")), self.body.get("snapshot")
        if g["kind"] == "host" or bool(snap) == (self.body.get("backup") is True):
            raise Deny("kies een snapshot, of backup", 400)
        if snap == "latest":
            snap = g["snaps"][0] if g["snaps"] else ""
        return 202, {"order": self.act("rollback", key=g["key"], **({"snap": snap} if snap is not None else {"backup": True}))["task"], "state": "running"}

    def do_release(self):
        self.act("release", keys=self.guests())
        return {"ok": True}

    def do_rules(self):
        if self.body.get("rule") not in API_RULE or "on" not in self.body:
            raise Deny(f"rule is een van: {', '.join(API_RULE)}, en on is true of false", 400)
        self.act("tag", keys=self.guests(), tag=API_RULE[self.body["rule"]], on=self.body["on"])
        return {"ok": True}

    def do_stop(self):
        self.act("stop", run=self.find()["run"], force=self.body.get("force") is True)
        return {"ok": True}

    def do_unqueue(self):
        self.act("queue", do="drop", id=self.part["order"])
        return {"ok": True}

    def do_schedule(self):
        self.whole()
        act, days = {"check": "check", "update": "run", "restart": "reboot"}.get(self.body.get("type")), self.body.get("days") or []
        dates, weeks = ([-1 if x == "last" else x for x in self.body.get(k) or []] for k in ("dates", "weeks"))
        days = list(API_DAYS) if dates and not days else days
        if not act or not days or any(d not in API_DAYS for d in days):
            raise Deny("geef type (check, update of restart) en days (mon tot en met sun)", 400)
        self.act("plan", spec=self.spec(act), days=sorted({API_DAYS.index(d) for d in days}), dates=dates, nth=weeks, after=self.body.get("days_after") or 0, time=self.body.get("time"), on=True)
        return {"ok": True}

    def do_paused(self):
        self.whole()
        now = paused(load_config())
        return {"paused": bool(now), "until": now[1] or None if now else None, "reason": now[2] if now else ""}

    def do_pause(self):
        self.act("pause", do="pause", until=self.body.get("until", ""), why=self.body.get("reason", ""))
        return self.do_paused()

    def do_resume(self):
        self.act("pause", do="resume")
        return self.do_paused()

    def do_hosts_down(self):
        self.whole()
        few = lambda L: [{"machine": x["id"], "name": x["name"], "reason": T(x["why"])} for x in L]
        return {"hosts": [{"name": h["name"], "seconds": h["sec"], "quorum_stays": h["votes"], "ceph": h["ceph"] and {"state": h["ceph"][0], "text": T(h["ceph"][1])},
                           "restart": {"moves": [{"machine": x["id"], "name": x["name"], "to": x["node"], "without_interruption": x["live"]} for x in h["moves"]], "off": few(h["stays"])},
                           "failure": {"starts_elsewhere": [{"machine": x["id"], "name": x["name"]} for x in h["crash"]["go"]], "off": few(h["crash"]["down"])}} for h in self.act("hostplan")["hosts"]]}

    def do_unschedule(self):
        self.act("plandel", id=int(self.part["schedule"]) if re.fullmatch(r"\d{1,3}", self.part["schedule"]) else None)
        return {"ok": True}

    def do_roundact(self):
        self.act("roundact", do=API_ROUND.get(self.part["action"]), date=self.body.get("date", ""))
        return {"ok": True}

    def do_hosts(self):
        self.whole()
        self.act("hostgo", hosts=self.body.get("hosts"), vast={"off": "uit", "skip": "skip"}.get(self.body.get("fixed", "skip")), terug=self.body.get("back", True), ceph=self.body.get("ceph_stop", False))
        return 202, {"ok": True}

    def do_hosts_stop(self):
        self.act("hoststop")
        return {"ok": True}

    def do_set(self):
        self.act("configset", scope="cluster", values=self.body.get("values"))
        return self.do_settings()


class Api:
    """The entrance: key, address, pace and 'only once'. Sits in the root part, which cannot change anything itself."""
    def __init__(self, gate):
        self.gate, self.lock, self.pace, self.saved = gate, threading.Lock(), {}, 0.0
        self.used = read_json(API_USED, {})
        self.once_lock = threading.Lock()

    def answer(self, q):
        """Returns {"code", "body"}; an error is always {"error": {"code", "message"}}."""
        try:
            k, i = self.key(q)
            a = self.work(q, k, i)
            return {"code": a[0], "body": a[1]} if isinstance(a, tuple) else {"code": 200, "body": a}
        except Deny as e:
            code, text = e.code, str(e)
        except BadConfig:
            code, text = 409, HUSH
        except (Usage, Fail) as e:
            code, text = 409 if isinstance(e, Usage) else 503, str(e)
        except Exception:
            traceback.print_exc()
            code, text = 500, "interne fout, zie: journalctl -u nightshift-gate"
        return {"code": code, "body": {"error": {"code": API_CODES.get(code, "error"), "message": T(text)}}}

    def key(self, q):
        conf, now = api_conf(), time.time()
        if not conf["on"]:
            raise Deny("de API staat uit", 404)
        m = API_KEY.fullmatch(str(q.get("key") or ""))
        i, k = (m[1], conf["keys"].get(m[1])) if m else ("", None)
        good = hmac.compare_digest(hashlib.sha256((m[2] if m else "").encode()).hexdigest(), k["hash"] if k else "0" * 64)
        if k and good and not api_live(k):      # not a guess, so this does not count as a failed attempt
            self.gate.audit(f"api!{k['name']}", "API: deze sleutel is verlopen", True)
            raise Deny("deze sleutel is niet geldig", 401)
        if not k or not good:       # a good key is not bothered by failed attempts from the same address
            if (wait := self.gate.wait_left("api")) > 0:
                raise Deny(f"te veel foute pogingen, probeer het over {wait + 1:.0f} seconden opnieuw", 429)
            self.gate.failed("api", "API: verkeerde sleutel")
            raise Deny("deze sleutel is niet geldig", 401)
        if k["from"] and not any(ipaddress.ip_address(self.gate.here.ip) in ipaddress.ip_network(n) for n in k["from"]):
            self.gate.audit(f"api!{k['name']}", "API: geweigerd, verkeerd adres", True)
            raise Deny("deze sleutel mag niet vanaf dit adres")
        may = api_may(k)
        if not may:
            self.gate.audit(f"api!{k['name']}", f"API: geweigerd, {k.get('by') or 'de maker'} heeft geen rechten meer", True)
            raise Deny("de maker van deze sleutel heeft geen rechten meer, een beheerder kan de sleutel overnemen")
        with self.lock:
            t = [x for x in self.pace.get(i, []) if now - x < 60]
            if len(t) >= API_RATE:
                raise Deny(f"te veel vragen, hoogstens {API_RATE} per minuut", 429)
            self.pace[i] = [*t, now]
            first = now - self.used.get(i, {}).get("at", 0) > 3600
            self.used[i] = {"at": now, "ip": self.gate.here.ip}
            if now - self.saved > 30 or first:
                self.saved, self.used = now, {x: v for x, v in self.used.items() if x in conf["keys"]}
                with contextlib.suppress(OSError):
                    write_atomic(API_USED, json.dumps(self.used))
        if first:
            self.gate.audit(f"api!{k['name']}", "API: sleutel in gebruik")
        return {**k, "role": may}, i

    def work(self, q, k, i):
        method, path, body = str(q.get("method")), str(q.get("path") or "").strip("/"), q.get("body")
        if not isinstance(body or {}, dict) or not isinstance(q.get("query"), dict):
            raise Deny("onleesbare vraag", 400)
        ask = Ask(self.gate, k, method, path, q["query"], body or {})
        once = q.get("once")
        if not once or method == "GET":
            return ask.go()
        if not re.fullmatch(r"[\x21-\x7e]{1,100}", str(once)):
            raise Deny("Idempotency-Key: hoogstens 100 tekens, zonder spaties", 400)
        return self.just_once(f"{i}:{hashlib.sha256(once.encode()).hexdigest()}", hashlib.sha256(json.dumps([method, path, body], sort_keys=True).encode()).hexdigest(), ask)

    def note(self, name, value):
        """Writes down what happened with this question. If that fails, the task does not go ahead."""
        with self.once_lock:
            d = {x: v for x, v in read_json(API_ONCE, {}).items() if time.time() - v["at"] < 86400}
            old = d.get(name)
            if value is None:
                d.pop(name, None)
            elif not old and sum(x.startswith(name.split(":")[0] + ":") for x in d) >= API_ONCE_MOST:
                raise Deny(f"te veel verschillende Idempotency-Keys, hoogstens {API_ONCE_MOST} per dag", 429)
            elif not old or not value.get("new"):
                d[name] = {k: v for k, v in value.items() if k != "new"}
            else:
                return old
            write_atomic(API_ONCE, json.dumps(d))
            return None

    def just_once(self, name, what, ask):
        """The same question once more gives the same answer and does nothing new, also after a restart."""
        old = self.note(name, {"new": True, "at": time.time(), "what": what, "code": 0})
        if old and old["what"] != what:
            raise Deny("deze Idempotency-Key is al voor een andere vraag gebruikt", 422)
        if old and old["code"]:
            return old["code"], old["body"]
        if old:
            raise Deny("deze vraag loopt nog, of het antwoord is onbekend. Kijk in runs of hij is uitgevoerd", 409)
        try:
            a = ask.go()
        except Deny as e:
            if e.code < 500:            # nothing happened for certain, so trying again is fine
                self.note(name, None)
            raise
        code, body = a if isinstance(a, tuple) else (200, a)
        self.note(name, {"at": time.time(), "what": what, "code": code, "body": body})
        return code, body


# -- reporting back: what finished or failed, to be requested and to be sent to an address
class News:
    """Keeps track of what is finished, in the executing part. Every message has a number that only goes up."""
    def __init__(self, doer):
        self.doer, self.lock, self.runs, self.looked = doer, threading.RLock(), Runs(), 0

    def change(self, do):
        with self.lock:
            d = {"n": 0, "since": time.time(), "seen": None, "items": [], "tasks": {}, **read_json(API_NEWS, {})}
            do(d)
            d["items"] = d["items"][-API_KEEP:]
            write_atomic(API_NEWS, json.dumps(d, ensure_ascii=False))

    @staticmethod
    def add(d, kind, ok, **more):
        d["n"] += 1
        d["items"].append({"id": d["n"], "type": kind, "ok": ok, "at": stamp(time.time()), **more})

    def watch(self, order, kind, keys, user):
        """Rolling back and turning on or off are not runs, so we keep track of those here ourselves."""
        if api_conf()["on"]:
            self.change(lambda d: d["tasks"].update({order: {"type": kind, "keys": keys, "by": user, "at": time.time()}}))

    def lost(self, order, user, why):
        """A task from the queue that could not start."""
        if api_conf()["on"]:
            self.change(lambda d: self.add(d, "order.failed", False, order=order, order_by=user, message=T(why), machines=[]))

    def loop(self):
        while True:
            time.sleep(5 * min(1, POLL))
            try:
                if api_conf()["on"]:
                    self.step()
                    self.send()
                    self.rights()
                elif read_json(API_NEWS, {}).get("seen") is not None:      # off: what happens now is no news once it is on again
                    self.change(lambda d: d.update(seen=None, tasks={}))
            except Exception:       # again next time; nothing gets lost
                traceback.print_exc()

    def step(self):
        d, runs = read_json(API_NEWS, {}), self.runs.all()[:50]
        done = [st for st in runs if not running(st) and (st["done"] or time.time() - st["start"] > 60)]
        if d.get("seen") is None:           # only just turned on: what was there already is not news
            return self.change(lambda d: d.update(seen=[st["run"] for st in done]))
        fresh = [st for st in reversed(done) if st["run"] not in d["seen"]]
        ended = {}
        for n, t in (d.get("tasks") or {}).items():
            if time.time() - t["at"] > 2 and subprocess.run(["systemctl", "is-active", "--quiet", f"nightshift-task-{n}.service"]).returncode:
                try:
                    text = (DO_RUN / f"{n}.txt").read_text(errors="replace").strip()
                except OSError:
                    text = ""
                ended[n] = text
        roll = read_roll() or {}
        rolled_up = roll if roll.get("end") and roll["end"] > d.get("since", 0) and f"hosts:{roll['start']}" not in d["seen"] else None
        if not fresh and not ended and not rolled_up:
            return None
        name = {g["key"]: g["name"] for g in inventory()[1]}

        def change(d):
            for st in fresh:
                self.add(d, "run.finished", None, run=st["run"])
            d["seen"] = [*d["seen"], *(st["run"] for st in fresh)][-200:]
            if rolled_up:
                d["seen"].append(f"hosts:{roll['start']}")
                self.add(d, "hosts.finished", all(h["st"] != "bad" for h in roll["hosts"]), order_by=roll.get("by"), machines=[{"id": f"host:{h['name']}", "name": h["name"]} for h in roll["hosts"]])
            for n, text in ended.items():
                t = d["tasks"].pop(n)
                ok = text.endswith(("Klaar.", T("Klaar.")))
                bad = {}
                if t["type"] == "power":        # that says per machine how it went; the check afterwards does not count
                    st = {k: p for k, p in powers().items() if k in t["keys"]}
                    bad = {k: f"{name.get(k, k)}: {p['msg']}"[:300] for k, p in st.items() if p["st"] == "bad"}
                    text = "; ".join(bad.values())
                    ok = not text and len(st) == len(t["keys"]) and all(p["st"] != "busy" for p in st.values())
                self.add(d, f"{t['type']}.finished", ok, order=n, order_by=t["by"], message="" if ok else (text.splitlines() or ["?"])[-1][:300], machines=[{"id": k, "name": name.get(k, k)} for k in t["keys"]], **({"bad": bad} if bad else {}))
        return self.change(change)

    def rights(self):
        """Tells once that a key stopped, or may do less, because its maker lost rights. Only the node where the key is used does that."""
        if time.time() - self.looked < 60 * min(1, POLL):
            return
        self.looked = time.time()
        used, told, who, lines, new = read_json(API_USED, {}), read_json(API_TOLD, {}), access_list(), [], {}
        for i, k in api_conf()["keys"].items():
            if i in used and api_live(k):
                new[i] = may = api_may(k, who)
                if may < min(k["role"], told.get(i, k["role"])):
                    lines.append(f"{k['name']}: mag nu alleen nog {ROLE_NAMES[may - 1]}, net als {k['by']}" if may else f"{k['name']}: gestopt, {k.get('by') or 'de maker'} heeft geen rechten meer")
        if new != told:
            write_atomic(API_TOLD, json.dumps(new))
        if lines:
            print("API: " + "; ".join(lines), flush=True)
            notify(load_config()["notify"], {"run": "", "jobs": []}, "\n".join(lines[:20]), "API-sleutel mag minder")

    def send(self):
        """Sends every key with an address its messages, in order. If that fails, again later, for up to a day."""
        conf, sent, now = api_conf(), read_json(API_SENT, {}), time.time()
        news, was, who = read_json(API_NEWS, {}), json.dumps(sent), access_list()
        for i in [i for i in sent if i not in conf["keys"]]:
            del sent[i]
        for i, k in conf["keys"].items():
            if json.dumps(sent) != was:     # save per key: what was sent never goes out again
                write_atomic(API_SENT, was := json.dumps(sent))
            if not k.get("hook") or not api_live(k) or not api_may(k, who):
                sent.pop(i, None)
                continue
            s = sent.setdefault(i, {"n": news.get("n", 0), "tries": 0, "next": 0, "why": "", "at": None})
            todo = [x for x in news.get("items", []) if x["id"] > s["n"]]
            if not todo or now < s["next"]:
                continue
            inv = inventory()[1]
            for x in todo[:20]:
                if mine := api_news([x], k, inv, self.runs):
                    why = hook_send(k, mine[0])
                    if why:
                        s["first"] = s.get("first") or now
                        if now - s["first"] < 86400:
                            s.update(tries=s["tries"] + 1, next=now + min(3600, 15 * 2 ** min(s["tries"], 8)), why=why)
                            break
                    s["at"] = now if not why else s["at"]
                    s.update(tries=0, next=0, why=why, first=None)
                s["n"] = x["id"]
        if json.dumps(sent) != was:
            write_atomic(API_SENT, json.dumps(sent))


def hook_place(url):
    """Checks the address for reporting back and looks it up once. Returns (parts, port, addresses); connections only go there."""
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        raise Usage("dit adres voor terugmelden klopt niet") from None
    if u.scheme not in ("https", "http") or not u.hostname or u.username or u.password or u.fragment or len(url) > 500 or re.search(r"[\x00-\x20\x7f-\uffff]", url):
        raise Usage("dit adres voor terugmelden klopt niet, bijvoorbeeld: https://scanner.example.org/hook")
    try:
        there = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(u.hostname, port, type=socket.SOCK_STREAM)))
    except (OSError, ValueError):
        raise Usage(f"{u.hostname} is niet te vinden") from None
    if not there or any(hook_self(a) for a in there) and not os.environ.get("PVU_HOOKTEST"):
        raise Usage("terugmelden kan niet naar Proxmox zelf")
    if u.scheme == "http" and not all(near(a) for a in there):
        raise Usage("buiten het eigen netwerk mag terugmelden alleen met https")
    return u, port, there


def hook_self(address):
    """An address of this host, of another host in the cluster, or one that cannot go anywhere else."""
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or str(ip) in own_addresses():
        return True
    if ip.version == 4:
        return own_address(str(ip))
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as s:
            s.bind((str(ip), 0))        # only works with an address of our own
        return True
    except OSError:
        return False


def hook_send(k, event):
    """Send one message, signed. Returns '' or why it failed. Never follows a redirect."""
    try:
        u, port, there = hook_place(k["hook"])
        body, t = json.dumps({"cluster": cluster_name(), **event}, ensure_ascii=False).encode(), str(int(time.time()))
        sign = hmac.new(k["sign"].encode(), t.encode() + b"." + body, hashlib.sha256).hexdigest()
        con = http.client.HTTPConnection(u.hostname, port, timeout=10)

        def cut_off():
            with contextlib.suppress(OSError, AttributeError):
                con.sock.shutdown(socket.SHUT_RDWR)
        late = threading.Timer(HOOK_MOST, cut_off)
        late.daemon = True
        late.start()
        try:
            for n, a in enumerate(there[:4], 1):
                try:
                    con.sock = socket.create_connection((a, port), 10)
                    break
                except OSError:
                    if n == len(there[:4]):
                        raise
            if u.scheme == "https":
                ctx = trust()
                if k.get("loose"):
                    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
                con.sock = ctx.wrap_socket(con.sock, server_hostname=u.hostname)
            con.request("POST", (u.path or "/") + (f"?{u.query}" if u.query else ""), body, {
                "Content-Type": "application/json", "User-Agent": "nightshift", "Nightshift-Event": event["type"], "Nightshift-Signature": f"t={t},v1={sign}"})
            code = con.getresponse().status
        finally:
            late.cancel()
            con.close()
        return "" if 200 <= code < 300 else f"antwoord {code}"
    except ssl.SSLCertVerificationError:
        return "het certificaat is onbekend"
    except Usage as e:
        return str(e)
    except (OSError, http.client.HTTPException, ValueError) as e:
        return f"geen verbinding: {e.strerror}"[:120] if isinstance(e, OSError) and e.strerror else "geen verbinding"


# -- managing keys, from the screen or the command line
def api_change(q, user, inv):
    """All changes to the API. Returns (answer, text for the log)."""
    if is_api(user):
        raise Deny("sleutels maken of wijzigen kan niet via de API")
    hook = q.get("hook") or ""
    if q.get("do") in ("new", "edit") and hook:         # may take a while, so before the file is read
        if not isinstance(hook, str):
            raise Deny("dit adres voor terugmelden klopt niet", 400)
        try:
            hook_place(hook)
        except Usage as e:
            raise Deny(str(e), 400) from None
    if q.get("do") == "try":
        return api_edit(q, user, inv)
    LOGDIR.mkdir(parents=True, mode=0o700, exist_ok=True)
    with open(LOGDIR / "api.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        return api_edit(q, user, inv)


def api_edit(q, user, inv):
    conf, do = api_conf(), q.get("do")
    if API_FILE.exists() and not conf["keys"] and API_FILE.stat().st_size > 60 and do != "off":
        read = read_json(API_FILE, {})
        if not isinstance(read.get("keys"), dict):
            raise Deny(f"{API_FILE} is beschadigd, haal het weg en maak de sleutels opnieuw", 409)
    out, key, was = {}, None, read_json(API_FILE, {})

    def save(text):
        if read_json(API_FILE, {}) != was:      # changed from another node
            raise Deny("de sleutels zijn net ergens anders gewijzigd, probeer het opnieuw", 409)
        API_FILE.parent.mkdir(mode=0o700, exist_ok=True)
        tmp = API_FILE.with_name(API_FILE.name + ".tmp")
        with open(tmp, "w", opener=lambda p, f: os.open(p, f, 0o600)) as f:
            json.dump(conf, f, indent=1)
        os.replace(tmp, API_FILE)
        return out, text
    if do in ("on", "off"):
        conf["on"] = do == "on"
        return save("API aangezet" if do == "on" else "API uitgezet")
    i = q.get("id")
    if do in ("edit", "del", "renew", "try", "take"):
        key = conf["keys"].get(i) if isinstance(i, str) else None
        if not key:
            raise Deny("deze sleutel bestaat niet meer", 404)
    if do == "del":
        del conf["keys"][i]
        return save(f"API-sleutel ingetrokken: {key['name']}")
    if do == "take":
        key["by"] = user
        return save(f"API-sleutel overgenomen: {key['name']}")
    if do == "try":
        if not key.get("hook"):
            raise Deny("deze sleutel heeft geen adres voor terugmelden", 409)
        if why := hook_send(key, {"id": 0, "type": "test", "ok": True, "at": stamp(time.time())}):
            raise Deny(f"terugmelden lukt niet: {why}", 409)
        return out, f"terugmelden geprobeerd: {key['name']}"
    if do not in ("new", "edit", "renew"):
        raise Deny("onbekende opdracht", 400)
    if do != "renew":
        name, only, begin, until, hook = q.get("name"), q.get("only"), q.get("from") or [], q.get("until"), q.get("hook") or ""
        if not isinstance(name, str) or not API_NAME.fullmatch(name):
            raise Deny("geef een naam van letters, cijfers, - en _, hoogstens 32", 400)
        if any(x["name"].lower() == name.lower() and n != i for n, x in conf["keys"].items()):
            raise Deny(f"er is al een sleutel {name}", 409)
        if type(q.get("role")) is not int or q["role"] not in (1, 2, 3):
            raise Deny("kies wat de sleutel mag", 400)
        if only is not None:
            here = {g["key"] for g in inv if g["kind"] != "host"}
            if not isinstance(only, list) or not 0 < len(only) <= 1000 or any(not isinstance(x, str) or x not in here and not re.fullmatch(r"tag:[a-z0-9_][a-z0-9_.+-]{0,60}", x) for x in only):
                raise Deny("kies de machines voor deze sleutel, of alle", 400)
            only = list(dict.fromkeys(only))
        try:
            if not isinstance(begin, list) or len(begin) > 50:
                raise ValueError
            begin = [str(ipaddress.ip_network(x.strip(), strict=False)) for x in begin]
        except (ValueError, AttributeError):
            raise Deny("een adres klopt niet, bijvoorbeeld 10.0.0.5 of 10.0.0.0/24", 400) from None
        if until is not None:
            try:
                until = time.mktime(time.strptime(until, "%Y-%m-%d")) + 86399
            except (ValueError, TypeError, OverflowError):
                raise Deny("geef de einddatum als 2027-01-23", 400) from None
            if until < time.time():
                raise Deny("die einddatum is al voorbij", 400)
        new = {"name": name, "role": q["role"], "only": only, "from": begin, "until": until, "hook": hook, "loose": q.get("loose") is True}
    if do == "edit":
        moved = new["hook"] != key.get("hook")
        key.update(new)
        if new["hook"] and (moved or not key.get("sign")):
            out["sign"] = key["sign"] = "nsw_" + secrets.token_urlsafe(32)
        elif not new["hook"]:
            key["sign"] = ""
        return save(f"API-sleutel aangepast: {key['name']}, {ROLE_NAMES[key['role'] - 1]}")
    word = secrets.token_urlsafe(32)
    if do == "new":
        if len(conf["keys"]) >= API_MOST:
            raise Deny("er zijn al te veel sleutels", 409)
        i = secrets.token_hex(6)
        key = conf["keys"][i] = {**new, "made": round(time.time()), "by": user, "sign": "nsw_" + secrets.token_urlsafe(32) if new["hook"] else ""}
        if key["sign"]:
            out["sign"] = key["sign"]
    key["by"] = user            # whoever holds the new key also answers for it
    key["hash"] = hashlib.sha256(word.encode()).hexdigest()
    out.update(id=i, secret=f"nsk_{i}_{word}")
    return save(f"API-sleutel {'gemaakt' if do == 'new' else 'vernieuwd'}: {key['name']}, {ROLE_NAMES[key['role'] - 1]}")


def api_view():
    """For the screen and the command line; without hashes and without secrets."""
    conf, used, sent, who = api_conf(), read_json(API_USED, {}), read_json(API_SENT, {}), access_list()
    keys = [{"id": i, "name": k["name"], "role": k["role"], "only": k["only"], "from": k["from"], "until": k["until"], "over": not api_live(k), "may": api_may(k, who), "made": k.get("made"), "by": k.get("by", ""),
             "hook": k.get("hook", ""), "loose": bool(k.get("loose")), "last": used.get(i, {}).get("at"), "ip": used.get(i, {}).get("ip", ""),
             "sent": {"at": sent[i]["at"], "why": sent[i]["why"]} if i in sent and k.get("hook") else None} for i, k in conf["keys"].items()]
    return {"on": conf["on"], "keys": sorted(keys, key=lambda k: k["name"].lower()), "url": f"{web_url()}/api/v1", "version": VERSION, "node": cluster_node(),
            "routes": [{"how": r[0], "path": r[1], "role": r[2], "text": T(r[4]), "body": [[f, t.__name__, T(x)] for f, (t, x) in r[5].items()]} for r in ROUTES]}


def api_document():
    """OpenAPI 3.0: the same list, readable for programs."""
    kinds = {list: {"type": "array", "items": {"type": "string"}}, int: {"type": "integer"}, bool: {"type": "boolean"}, str: {"type": "string"}, dict: {"type": "object"}}
    days = {"type": "array", "items": {"oneOf": [{"type": "integer"}, {"type": "string", "enum": ["last"]}]}}
    paths = {}
    for how, path, role, name, text, fields in ROUTES:
        op = {"operationId": f"{how.lower()}_{re.sub(r'[^a-z]+', '_', path).strip('_') or 'about'}", "summary": T(text), "x-role": API_ROLES[role - 1],
              "responses": {"202" if name in ("start", "power", "restore", "hosts") else "200": {"description": "OK"}, "default": {"description": "Error", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}}}
        args = [{"name": x, "in": "path", "required": True, "schema": {"type": "string"}} for x in re.findall(r"\{(\w+)\}", path)]
        args += [{"name": x, "in": "query", "schema": {"type": "string"}} for x in re.findall(r"\?(\w+)=", text)]
        if how != "GET":
            args.append({"name": "Idempotency-Key", "in": "header", "schema": {"type": "string", "maxLength": 100}})
        if fields:
            op["requestBody"] = {"content": {"application/json": {"schema": {"type": "object", "additionalProperties": False, "properties": {f: {**(days if f in ("dates", "weeks") else kinds[t]), "description": T(x)} for f, (t, x) in fields.items()}}}}}
        paths.setdefault(f"/{path}" if path else "/", {})[how.lower()] = {**op, **({"parameters": args} if args else {})}
    return {"openapi": "3.0.3", "info": {"title": "Nightshift", "version": "1"}, "servers": [{"url": f"{web_url()}/api/v1"}], "security": [{"key": []}], "paths": paths, "components": {
        "securitySchemes": {"key": {"type": "http", "scheme": "bearer"}},
        "schemas": {"Error": {"type": "object", "properties": {"error": {"type": "object", "properties": {"code": {"type": "string"}, "message": {"type": "string"}}}}}}}}


def cmd_api(argv):
    p = parser("api")
    p.add_argument("what", nargs="?", choices=("on", "off", "new", "renew", "take", "remove", "test", "docs"))
    p.add_argument("name", nargs="?")
    p.add_argument("--role", choices=API_ROLES)
    p.add_argument("--only")
    p.add_argument("--from", dest="begin")
    p.add_argument("--until")
    p.add_argument("--hook")
    p.add_argument("--no-check", action="store_true")
    a = p.parse_args(argv)
    if a.what in ("new", "renew", "take", "remove", "test") and not a.name or a.what != "new" and (a.role or a.only or a.begin or a.until or a.hook or a.no_check):
        raise Usage("zo werkt dat niet, zie: nightshift help api")
    v = api_view()
    if a.what == "docs":
        for r in v["routes"]:
            print(Said(f"  {r['how']:<7}/api/v1{'/' + r['path'] if r['path'] else '':<26} {API_ROLES[r['role'] - 1]:<8} {r['text']}"))
        return 0
    if a.what:
        q = {"do": {"remove": "del", "test": "try"}.get(a.what, a.what)}
        if a.what == "new":
            inv = inventory()[1]
            split = lambda x: [y for y in re.split(r"[,\s]+", x or "") if y]
            key = {}
            for g in inv:
                if g["kind"] != "host":
                    key.setdefault(g["name"].lower(), []).append(g["key"])
            if a.only is not None and not split(a.only) or a.begin is not None and not split(a.begin):      # an empty variable in a script must not open everything
                raise Usage("zo werkt dat niet, zie: nightshift help api")
            if twice := next((x for x in split(a.only) if len(key.get(x.lower(), [])) > 1), None):
                raise Usage(f"er zijn meer machines met de naam {twice}, gebruik het nummer")
            q.update(name=a.name, role=API_ROLES.index(a.role or "view") + 1, only=[key.get(x.lower(), [x])[0] for x in split(a.only)] if a.only else None,
                     until=a.until, hook=a.hook, loose=a.no_check, **{"from": split(a.begin)})
        elif a.name:
            q["id"] = next((k["id"] for k in v["keys"] if k["name"].lower() == a.name.lower()), None)
        try:
            got, text = api_change(q, "root@pam", inventory()[1])
        except Deny as e:
            raise Usage(str(e)) from None
        print(cap(T(text)))
        if got.get("secret"):
            print(f"\n  Sleutel:       {got['secret']}")
        if got.get("sign"):
            print(f"  Ondertekening: {got['sign']}")
        if got:
            print("\nDit is maar één keer te zien, bewaar het goed.")
        if a.what in ("new", "renew") and not v["on"]:
            print("De API staat nog uit, aanzetten: nightshift api on")
        return 0
    print(f"  API:      {'aan' if v['on'] else 'uit'}")
    print(f"  Adres:    {v['url']}")
    for k in v["keys"]:
        where = T("alle machines") if k["only"] is None else ", ".join(k["only"][:6]) + (" ..." if len(k["only"]) > 6 else "")
        last = T("verlopen") if k["over"] else T(f"gebruikt {time.strftime('%d-%m-%Y %H:%M', time.localtime(k['last']))}") if k["last"] else T("nog niet gebruikt")
        print(Said(f"  {k['name']:<20}{T(ROLE_NAMES[k['role'] - 1]):<12}{cut(where, 24):<26}{last}"))
        if k["may"] < k["role"] and not k["over"]:
            print(f"    mag nu alleen nog {ROLE_NAMES[k['may'] - 1]}, net als {k['by']}" if k["may"] else f"    gestopt: {k['by'] or 'de maker'} heeft geen rechten meer. Overnemen: nightshift api take {k['name']}")
        if k["sent"] and k["sent"]["why"]:
            print(f"    terugmelden lukt niet: {k['sent']['why']}")
    if not v["keys"]:
        print("\nNog geen sleutel. Maken: nightshift api new NAAM --role view")
    return 0
