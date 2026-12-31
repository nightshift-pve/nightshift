# ------------------------------------------------------------------ link with a central overview of several clusters
# This cluster calls and nothing ever calls it, so no port has to be open. It tells how its machines are and asks whether there is a task. A task
# is one of three words. Whether it may be carried out is decided here, by an administrator, and the executing part checks that once more.
LINK_FILE = ETC_PVE / "priv/nightshift-link.json"        # only readable for root, on all nodes
LINK_NODE = ETC_PVE / "priv/nightshift-link.node"        # which node called last, and for which link
LINK_STATE = LOGDIR / "koppeling.json"                   # what this node remembers of it; no secrets
LINK_BODY, LINK_OPEN, LINK_ANSWER = 4_000_000, 8_000_000, 256_000      # bytes: packed, unpacked, and what may come back
LINK_MOST = float(os.environ.get("PVU_LINKMOST", "30"))         # seconds for a whole question, however slowly the other side answers
LINK_SOON, LINK_LATE, LINK_HOUR = 10, 300, 3600
LINK_QUIET = 900            # no contact for this long shows on the screen
LINK_AHEAD, LINK_TASKS, LINK_SEEN = 900, 20, 1000       # a task runs out within this time; this many per answer; this many are remembered
LINK_RUNS, LINK_ROWS, LINK_TOTAL = 5, 500, 40_000        # runs with details per answer, security updates per machine and in all
LINK_AGAIN = 86400          # the same run not again within this time
LINK_PLACES = 3             # of the queue, so there is always room for people
LINK_HOURLY = 60            # tasks in an hour, nobody clicks that often: each one writes a line in the log, and a switch writes the settings
LINK_ALONE = 5              # updates in a day of one machine by name. After that it waits for the test group like the rest, or the whole cluster could go one by one
LINK_LINES = 5              # refusals in the log in one go, after that they are only counted
LINK_DO = {"check": "controleren", "update": "bijwerken", "stop": "stoppen", "approve": "akkoord geven", "rehearse": "eerst op een kopie proberen"}
LINK_FORM = {"url": r"https://[\x21-\x7e]{1,300}", "print": r"([0-9a-f]{64})?", "id": r"c_[0-9a-f]{16}", "token": r"[A-Za-z0-9_-]{43}"}
LINK_HOURS = r"(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d"      # when an update may start from there
LINK_MAY = {"view": "alleen meekijken", "update": "meekijken, controleren en bijwerken"}


class LinkGone(Fail):
    """The other side no longer knows this cluster."""


def link_conf():
    """The link as an administrator made it, or None."""
    d = read_json(LINK_FILE, {})
    good = d.get("may") in LINK_MAY and all(isinstance(d.get(k), str) and re.fullmatch(form, d[k]) for k, form in LINK_FORM.items()) and re.fullmatch(f"({LINK_HOURS})?", str(d.get("hours") or ""))
    return {**d, "through": d.get("through") is True and bool(d["print"]), "hours": d.get("hours") or "", "by": str(d.get("by") or ""), "since": d["since"] if type(d.get("since")) is int else 0} if good else None


def link_memory(conf):
    """What was remembered. After a new pairing only the tasks that were here before stay."""
    d = read_json(LINK_STATE, {})
    seen = d["seen"] if isinstance(d.get("seen"), dict) else {}
    return {"id": conf["id"], "sum": "", "sent": 0, "at": 0, "why": "", "gone": False, "done": [], "from": 0, "named": [], "given": {}, "flaws": {}, "there": None, **(d if d.get("id") == conf["id"] else {}), "seen": seen}


def is_link(user):
    return isinstance(user, str) and user.startswith("link!")       # just like api! not possible as an account that signs in, see Gate.who


def link_role():
    """What the central overview may do right now: nothing, or a few of the things of whoever may operate."""
    conf = link_conf()
    return 2 if conf and conf["may"] == "update" else 0


def link_when(hours):
    return f"tussen {hours[:5]} en {hours[6:]}" if hours else "altijd"


def link_hours(hours):
    """Refuses outside the hours of this cluster. Returns when they end, for the run: after that nothing new begins."""
    if not hours:
        return None
    (a, b), now = hours.split("-"), time.strftime("%H:%M")
    if not (a <= now < b if a < b else now >= a or now < b):
        raise Deny(f"vanaf het centraal overzicht mag hier alleen tussen {a} en {b} worden bijgewerkt")
    return b


def link_check(op, q, inv):
    """The limits of the central overview, in the executing part: checking or updating guests and stopping that, without a single choice of its own."""
    if op == "stop" and not q.get("force"):
        return link_stops(q.get("run"))
    if op in ("approve", "rehearsals"):
        return None
    s = q.get("spec")
    if op != "start" or not isinstance(s, dict) or s.get("act") not in ("check", "run") or any(v for k, v in s.items() if k not in ("act", "pick", "os", "group", "until")) \
            or s["act"] == "run" and len(s.get("pick") or []) > 1 and s.get("group") is not True:       # several by name would not wait for the test group
        raise Deny("dit kan niet via het centraal overzicht")
    guests = {g["key"]: g for g in inv if g["kind"] != "host"}
    if any(o not in ("linux", "windows") for o in s.get("os") or []) or any(not isinstance(k, str) or k not in guests for k in s.get("pick") or []):
        raise Deny("deze machines kunnen niet via het centraal overzicht")
    if s["act"] == "run" and any("noupdate" in guests[k]["tags"] for k in s.get("pick") or []):
        raise Deny("deze machine is hier uitgesloten van bijwerken")
    if (s.get("until") or None) != (link_hours((link_conf() or {}).get("hours")) if s["act"] == "run" else None):
        raise Deny("dit kan niet via het centraal overzicht")
    return None


def link_stops(run):
    """Only what it could have started itself: hosts, a new major version or removing software halfway is not something to stop from a distance."""
    try:
        st = Runs.read(LOGDIR / run) if RUN_ID.fullmatch(run) else {}
        good = st["mode"] in ("check", "run") and st["jobs"] and all(j["kind"] in ("lxc", "vm", "ext") for j in st["jobs"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        good = False
    if not good:
        raise Deny("wat nu loopt is alleen op het cluster zelf te stoppen")


def link_same(spec):
    """To compare tasks: the order of the machines makes no difference."""
    return {**spec, "pick": sorted(set(spec["pick"]))}


# -- the code that somebody pastes, or another address
def link_place(url, port=443):
    """Only scheme, name and port: anything else does not belong in there."""
    u = urllib.parse.urlsplit(url)
    if re.search(r"[^\x21-\x7e]", url) or u.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9._-]{1,253}|[0-9a-f:.]*:[0-9a-f:.]*", u.hostname or "") or "@" in u.netloc or u.path not in ("", "/") or u.query or u.fragment or u.port == 0:
        raise ValueError
    if re.fullmatch(r"[0-9.]+|.*:.*", u.hostname):
        ipaddress.ip_address(u.hostname)        # half an address such as 10.1 would otherwise go somewhere unexpected
    return f"https://{f'[{u.hostname}]' if ':' in u.hostname else u.hostname}:{u.port or port}"


def link_address(text):
    """What somebody types as an address: 192.0.2.20, 192.0.2.20:8443, [2001:db8::20]:8443 or a name."""
    try:
        t = re.sub(r"^https://", "", text.strip())
        with contextlib.suppress(ValueError):
            t = f"[{t}]" if ipaddress.ip_address(t).version == 6 else t
        return link_place(f"https://{t}", 8443)
    except (ValueError, TypeError, AttributeError):
        raise Usage("dit adres klopt niet, geef bijvoorbeeld 192.0.2.20 of 192.0.2.20:8443") from None


def link_code(text):
    """{url, print, code} from a pairing code. The code itself never appears in an error."""
    try:
        raw = re.fullmatch(r"\s*nsb1\.([A-Za-z0-9_-]{1,1000})\s*", text)[1]
        d = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        if not re.fullmatch(LINK_FORM["print"], d["f"]) or not re.fullmatch(LINK_FORM["token"], d["c"]):
            raise ValueError
        return {"url": link_place(d["u"]), "print": d["f"], "code": d["c"]}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise Usage("deze koppelcode klopt niet, kopieer hem nog een keer helemaal") from None


# -- the line
def link_proxy(host):
    """(name, port, headers) of the proxy to go through, or None. The same choice as for all other questions."""
    way = around(host)
    if way is None:
        way = "" if urllib.request.proxy_bypass_environment(host) else urllib.request.getproxies_environment().get("https", "")
    if not way:
        return None
    u = urllib.parse.urlsplit(way if "//" in way else f"//{way}")
    name = ":".join(urllib.parse.unquote(x or "") for x in (u.username, u.password))
    return u.hostname, u.port or 3128, {"Proxy-Authorization": "Basic " + base64.b64encode(name.encode()).decode()} if u.username else {}


class LinkLine(http.client.HTTPConnection):
    """An encrypted line that looks at the certificate before a single byte of the question goes out, also behind a proxy."""
    default_port = 443

    def __init__(self, conf):
        u = urllib.parse.urlsplit(conf["url"])
        proxy = conf["proxy"] if "proxy" in conf else link_proxy(u.hostname)
        super().__init__(*(proxy[:2] if proxy else (u.hostname, u.port)), timeout=10)
        if proxy:
            self.set_tunnel(u.hostname, u.port, {**proxy[2], "Host": u.netloc})
        self.name, self.finger, self.late, self.auto_open = u.hostname, conf["print"], False, 0      # 0: never quietly a second time

    def connect(self):
        if self._tunnel_host and ":" in self.name:      # older Python forgets the brackets here
            self._tunnel_host = f"[{self.name}]"
        super().connect()           # with a proxy this only asks for the way through
        if self._tunnel_host:
            self._tunnel_host = self.name
        ctx = trust()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        if self.finger:             # exactly that one certificate, whatever name is in it
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        self.sock = ctx.wrap_socket(self.sock, server_hostname=self.name, do_handshake_on_connect=False)
        self.sock.do_handshake()
        if self.finger and not hmac.compare_digest(hashlib.sha256(self.sock.getpeercert(True)).hexdigest(), self.finger):
            raise Fail("het certificaat is een ander dan in de koppelcode, er is niets verstuurd")
        if self.late:
            raise TimeoutError

    def cut(self):
        self.late = True
        with contextlib.suppress(OSError, AttributeError, TypeError):
            socket.socket.shutdown(self.sock, socket.SHUT_RDWR)


def link_ask(conf, path, body, lines):
    """One question. Returns (code, answer); the answer is always a dict. Never goes where it is sent on to."""
    head = {"Content-Type": "application/json", "User-Agent": "nightshift", "Connection": "close"}
    if conf.get("token"):
        head["Authorization"] = f"Bearer {conf['id']}.{conf['token']}"
    size = len(body)
    if size > 8192:
        tool = zlib.compressobj(6, zlib.DEFLATED, 31)       # 31: with the head and tail of gzip
        body, head["Content-Encoding"] = tool.compress(body) + tool.flush(), "gzip"
    if size > LINK_OPEN or len(body) > LINK_BODY:
        raise Fail("de gegevens van dit cluster zijn te groot voor het centraal overzicht")
    try:
        con = LinkLine(conf)
        lines.append(con)
        try:
            con.connect()
            con.request("POST", path, body, head)
            a = con.getresponse()
            raw = a.read(LINK_ANSWER + 1)
        finally:
            con.close()
    except ssl.SSLCertVerificationError:
        raise Fail("het certificaat van het centraal overzicht wordt niet vertrouwd") from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise Fail(f"geen verbinding: {e.strerror}"[:150] if isinstance(e, OSError) and e.strerror else "geen verbinding") from None
    try:
        d = json.loads(raw) if len(raw) <= LINK_ANSWER else None
    except (ValueError, RecursionError):        # also a number with thousands of digits
        d = None
    if not isinstance(d, dict):
        raise Fail(f"het centraal overzicht geeft geen goed antwoord ({a.status})")
    return a.status, d


def link_talk(conf, path, body):
    """The time counts for all of it: looking up the name, the proxy, the handshake and an answer that comes drop by drop."""
    said, lines = [], []

    def go():
        try:
            said.append(link_ask(conf, path, body if isinstance(body, bytes) else json.dumps(body).encode(), lines))
        except Fail as e:
            said.append(e)
    asking = threading.Thread(target=go, daemon=True)
    asking.start()
    asking.join(LINK_MOST)
    if not said:
        for x in lines:
            x.cut()
        raise Fail("het centraal overzicht antwoordt niet op tijd")
    if isinstance(said[0], Fail):
        raise said[0]
    return said[0]


# -- making, changing and ending it, from the screen or the command line
def link_save(conf):
    LINK_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    tmp = LINK_FILE.with_name(LINK_FILE.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(conf, f)
    os.replace(tmp, LINK_FILE)


def link_write(was, new):
    """Every change of the link goes through here: one writer at a time in the whole cluster, and never over what somebody else changed since. new: None = away."""
    with SettingsLock(True) as lock:
        if link_conf() != was or not lock.held():
            raise NotNow("de koppeling is net ergens anders gewijzigd, probeer het opnieuw")
        if new:
            link_save(new)
        else:
            LINK_FILE.unlink(missing_ok=True)
            LINK_NODE.unlink(missing_ok=True)


def link_beat(conf, path, body):
    """Asks, and looks at every type in the answer. A strange answer is no answer, so there are no tasks in it either."""
    code, a = link_talk(conf, path, body)
    if code == 401 and a.get("error") == "unknown":
        raise LinkGone("daar is dit cluster niet bekend")
    if code != 200 or type(a.get("send")) is not bool or not isinstance(a.get("tasks"), list) or type(a.get("every")) is not int:
        raise Fail(f"het centraal overzicht geeft geen goed antwoord ({code})")
    return a


def link_move(q, conf):
    """Another address of the same server. It has to answer there first; tasks in that answer are left alone and come again by themselves."""
    new = {**conf, "url": link_address(q.get("address"))}
    if new["url"] == conf["url"]:
        raise Usage("dit is al het adres")
    try:
        link_beat(new, "/1/beat", {"v": 1, "sum": "", "done": [], "may": conf["may"], "running": None, "through": conf["through"]})
    except Fail as e:
        raise Fail(f"het oude adres blijft staan: {e}") from None
    link_write(conf, new)
    return f"nieuw adres van het centraal overzicht: {new['url']}"


def link_pair(q, user):
    if link_conf():
        raise Usage("dit cluster is al gekoppeld, verbreek dat eerst")
    d, may = link_code(q.get("code")), "update" if q.get("update") is True else "view"
    code, a = link_talk(d, "/1/pair", {"code": d.pop("code"), "cluster": cluster_name(), "version": VERSION, "may": may})
    if code == 403:
        raise Usage("deze koppelcode is al gebruikt of verlopen, maak een nieuwe")
    if code != 200 or not all(isinstance(a.get(k), str) and re.fullmatch(LINK_FORM[k], a[k]) for k in ("id", "token")):
        raise Fail(f"het centraal overzicht geeft geen goed antwoord ({code})")
    conf = {**d, "id": a["id"], "token": a["token"], "may": may, "since": int(time.time()), "by": user}
    try:
        link_write(None, conf)
    except (OSError, Usage):         # without quorum nothing can be kept; then over there it should not look as if it worked
        link_leave(conf)
        raise
    home_node(claim=True)       # from here on it is clear which node does the calling
    return f"gekoppeld aan het centraal overzicht op {conf['url']}: {LINK_MAY[may]}"


def link_leave(conf):
    """Tells the other side that this cluster goes. Returns whether that got through."""
    try:
        return link_talk(conf, "/1/leave", {})[0] in (200, 401)
    except Fail:
        return False


def link_change(q, user):
    """All changes to the link. Returns (answer, text for the log)."""
    if q.get("do") == "look":           # what is in a code, before anybody says yes to it
        return {"url": link_code(q.get("code"))["url"]}, None
    LOGDIR.mkdir(parents=True, mode=0o700, exist_ok=True)
    with open(LOGDIR / "koppeling.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if not members().quorate:       # before anything is asked over there: a code works only once
            raise NotNow("het cluster heeft geen quorum, instellingen zijn nu niet te bewaren")
        if q.get("do") == "on":
            return {}, link_pair(q, user)
        conf = link_conf()
        if q.get("do") == "off" and LINK_FILE.exists():
            told = bool(conf) and link_leave(conf)
            link_write(conf, None)
            shutil.rmtree(WAITING, ignore_errors=True)
            return {"told": told}, ("ontkoppeld van het centraal overzicht, updates worden daar niet meer opgehaald" if conf and conf["through"] else "ontkoppeld van het centraal overzicht") + link_copies_off()
        if not conf:
            raise Usage("dit cluster is niet gekoppeld")
        if q.get("do") == "address":
            return {}, link_move(q, conf)
        if q.get("do") == "through" and type(q.get("on")) is bool:
            if q["on"] and not conf["print"]:
                raise Usage("dat gaat niet: deze koppeling loopt via een proxy met een openbaar certificaat. Koppel rechtstreeks aan Nightshift Business")
            if q["on"] and not conf["through"]:
                known_everywhere({"connect.through"})       # an older node goes on fetching everything itself
            link_write(conf, {**conf, "through": q["on"]})
            return {}, f"updates ophalen via het centraal overzicht: {'aan' if q['on'] else 'uit'}"
        if q.get("do") == "hours" and isinstance(q.get("hours"), str):
            hours = re.sub(r"\s", "", q["hours"])
            hours = "" if hours == "off" else hours
            if hours and (not re.fullmatch(LINK_HOURS, hours) or hours[:5] == hours[6:]):
                raise Usage("schrijf de uren zo: 22:00-06:00")
            if hours and hours != conf["hours"]:
                known_everywhere({"connect.hours"})         # an older node would carry on at any hour
            link_write(conf, {**conf, "hours": hours})
            return {}, f"bijwerken vanaf het centraal overzicht mag nu: {link_when(hours)}"
        if q.get("do") != "may" or type(q.get("update")) is not bool:
            raise Usage("onbekende opdracht")
        may = "update" if q["update"] else "view"
        link_write(conf, {**conf, "may": may})
        return {}, f"het centraal overzicht mag nu: {LINK_MAY[may]}"


def link_copies_off():
    """What was switched on from there goes off with it; the round goes on as it did. Returns what to say about it."""
    try:
        return f", {rehearsals_set(False)}" if (load_config()["round"] or {}).get("rehearse") else ""
    except (Usage, Fail, OSError, ValueError, subprocess.SubprocessError):
        return ", let op: eerst op een kopie proberen staat nog aan bij de patchronde"


def link_view():
    """For the screen and the command line; without anything secret. Only the node that calls knows how that goes."""
    conf = link_conf()
    if not conf:
        return {"on": False}
    m = link_memory(conf)
    sign = "gone" if m["gone"] else "quiet" if over(m["at"], LINK_QUIET) and over(conf["since"], LINK_QUIET) else ""
    home = home_node() if sign or not m["at"] else None
    return {"on": True, "url": conf["url"], "since": conf["since"], "by": conf["by"], "may": conf["may"], "hours": conf["hours"], "through": conf["through"], "there": None if home else m["there"], "direct": bool(conf["print"]), "node": home, "at": None if home else m["at"] or None,
            "why": "" if home else m["why"], "sign": "" if home else sign}


# -- what goes over there
def plan_moments(p, now, way, rest):
    """When a schedule runs, from now on (way 1) or back from now (way -1). While the cluster is paused only checks run."""
    h, m = map(int, p["time"].split(":"))
    y, mon, day = time.localtime(now)[:3]
    periods = rests(rest) if p["argv"][0] != "check" else []
    for n in range(370):
        t = time.mktime((y, mon, day + way * n, h, m, 0, 0, 0, -1))
        today = time.strftime("%Y-%m-%d", time.localtime(t))
        d = time.localtime(time.mktime((y, mon, day + way * n - p["after"], 12, 0, 0, 0, 0, -1)))      # the day it is counted from
        last = calendar.monthrange(d.tm_year, d.tm_mon)[1]
        if p["dates"]:
            fits = d.tm_mday in p["dates"] or -1 in p["dates"] and d.tm_mday == last
        else:
            fits = d.tm_wday in p["days"] and (not p["nth"] or (d.tm_mday + 6) // 7 in p["nth"] or -1 in p["nth"] and d.tm_mday > last - 7)
        if fits and (t > now) == (way > 0) and not any(a <= today and (not b or today <= b) for a, b, _ in periods):
            yield t


def next_run(cfg, plans, now):
    """The first thing that will happen by itself: {at, type}, or None."""
    found = [(t, API_MODE.get(p["argv"][0], "check")) for p in plans if p["argv"] and (t := next(plan_moments(p, now, 1, cfg["pause"]), None))]
    with contextlib.suppress(Usage):
        rd, _, t, _, state = round_now(cfg)
        found += [(x, "update") for x in ((t["test"],) if rd.members()["test"] else ()) + (t["begin"],) if state in ("wait", "approve") and x > now]
    return {"at": int(min(found)[0]), "type": min(found)[1]} if found else None


def planned_runs(cfg, plans, inv, now):
    """What is planned for updating in the coming weeks: [{at, name}], the first ones."""
    end, out = now + 35 * 86400, []
    for p in plans:
        if p["argv"][:1] == ["run"]:
            name = f"{SPEC_DO['run']}: {spec_label(p['spec'], inv)}" if p["spec"] else SPEC_DO["run"]
            out += [(t, name) for t in itertools.takewhile(lambda t: t <= end, plan_moments(p, now, 1, cfg["pause"]))]
    with contextlib.suppress(Usage):
        rd, st, t, _, state = round_now(cfg)
        after = month_after(t["month"])
        L = [t] * (state in ("wait", "approve")) + [rd.times(after, st)] * (state not in ("off", "paused") and after not in st["skip"])
        out += [(x["begin"], round_title(x)) for x in L if now < x["begin"] <= end]
    return [{"at": int(t), "name": cap(T(name))[:120]} for t, name in sorted(out)[:20]]


def missed_run(cfg, plans, runs, now):
    """Did a schedule that should have run this week not run? An hour later at the earliest, and a schedule that waits for another run is not late."""
    for p in plans:
        due = next(plan_moments(p, now - 3600, -1, cfg["pause"]), 0) if p["argv"] else 0
        name, _, tim = plan_files(p["id"])
        with contextlib.suppress(OSError):
            if due < max(now - 7 * 86400, tim.stat().st_mtime) or any(st["start"] >= due - 60 and st.get("by") == "planning" and st["mode"] == p["argv"][0] for st in runs):
                continue
            if not plan_ran(name, due, now):
                return True
    return False


def plan_ran(name, due, now):
    """It may have started and found nothing to do; then there is no run. systemd forgets that when the node starts, the journal does not."""
    ask = lambda *a: subprocess.run([*a], capture_output=True, text=True, timeout=30).stdout
    d = dict(x.split("=", 1) for x in ask("systemctl", "show", f"{name}.service", "--property=ActiveState,Result,ExecMainStartTimestampMonotonic").splitlines() if "=" in x)
    boot, began = now - time.monotonic(), int(d.get("ExecMainStartTimestampMonotonic") or 0) / 1e6
    if d.get("ActiveState") == "activating" or began and d.get("Result") == "success" and boot + began >= due - 60:
        return True
    return boot > due and bool(ask("journalctl", "-q", "--no-pager", "-o", "cat", "-n", "1", "-u", f"{name}.service", "--since", f"@{int(due) - 60}", "--until", f"@{int(boot)}").strip())


def link_notes(m):
    """At most five remarks. What a command of your own said stays here."""
    rows = [(title, "" if title == "Eigen opdracht gaf een fout" else detail) for title, detail, _ in m["notes"][:5]]
    return [T(title) + (f": {T(detail)}" if detail else "") for title, detail in rows]


def link_clean(x, people):
    """An account of this cluster, or a name with a password in an address, stays here; also when it is in the middle of a sentence."""
    if isinstance(x, dict):
        return {k: link_clean(v, people) for k, v in x.items()}
    if isinstance(x, list):
        return [link_clean(v, people) for v in x]
    return people.sub("user", re.sub(r"//[^/\s@]+@", "//", x)) if isinstance(x, str) else x


def link_run(st):
    """A run as the API shows it."""
    r = api_run(Runs.read(LOGDIR / st["run"]) if st["light"] else st)
    return {**r, "by": link_who(r["by"])}


def link_people():
    """The accounts of this cluster, as they may be in a sentence."""
    names = [re.escape(u) for u in access_list() if "@" in u]
    return re.compile(rf"(?<![\w.@-])(?:{'|'.join([*names, 'root@pam'])})(?![\w.@-])")


def link_secure(run, key, fixes):
    """[name, since when it was seen waiting or None, [attacked flaws it closes]] of every security update this run placed on a machine."""
    try:
        d = json.loads((LOGDIR / run / "packs" / f"{key.replace(':', '-')}.json").read_text())
        sec, src = d.get("sec") or {}, d.get("src") or {}
        rows = [(*map(str, x[:3]), x[3], sec.get(x[0]) or [None, ""]) for x in d["done"] or [] if x[2]]
        rows = [[n[:120], since if type(since) is int else None, closed(d.get("rel"), of or src.get(n), n, old, new, fixes)[:20], safe] for n, old, new, safe, (since, of) in rows]
        return [x[:3] for x in rows if x[3] or x[2]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return []


def link_details(run):
    """What happened in one run, per machine. Texts are those of the API, nothing from the log. None while it is still going."""
    try:
        st = Runs.read(LOGDIR / run)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"id": run, "found": False, "machines": []}
    if running(st):
        return None
    fixes, room, out = fixes_now(), LINK_TOTAL, []
    whole = lambda t: int(t) if t else None
    for j, m in zip(st["jobs"], (api_run(st, rows=True) or {}).get("machines", [])):
        rows = link_secure(run, j["key"], fixes) if st["mode"] != "check" else []
        some = rows[:min(LINK_ROWS, room)]
        room -= len(some)
        out.append({"id": m["id"], "name": m["name"], "type": API_TYPE.get(j["kind"], "unknown"), "result": m["result"], "text": m["message"][:300],
                    "started": whole(j["start"]), "ended": whole(j["end"]), "updated": m["updated"], "security": some, "more": len(rows) - len(some)})
    return {"id": run, "found": True, "machines": link_clean(out, link_people())}


def link_who(by):
    """Who did something. Only of the central overview itself and of what goes by itself; an account of this cluster stays here."""
    return by if is_link(by) or "@" not in by else "user"


def link_round(cfg, now):
    """The monthly round that runs or comes first, and who approved it: ({...} or None, {...} or None)."""
    if home_node():                     # another node runs it, so what this one knows of it says nothing
        return None, None
    try:
        rd, _, t, st, state = round_now(cfg)
    except Usage:
        return None, None
    if state == "off":
        return None, None
    okay = st["okay"] if rd.r["approve"] and st["ok"] else None
    return ({"month": t["month"], "state": state, "asks": rd.asks(st, t, now), "begin": int(t["begin"]), "end": int(t["end"]), "test": rd.test(st, t, now)},
            okay and {"by": okay["by"] if okay["via"] == "business" else link_who(okay["by"]), "at": okay["at"], "via": okay["via"]})


def link_copies(cfg, rows):
    """What was tried on a copy, per machine: what it means for the round, and how the last time went."""
    rd, seen = Round(cfg), rehearsed()
    on, here = rd.r["on"] and rd.r["rehearse"], {r["key"]: r for r in rows}
    view = None
    with contextlib.suppress(Usage):        # no next round to be found: then only what was tried
        view = rehearsal_view(rd, here, rd.members()) if on else None
    out = []
    for x in view["rows"] if view else sorted(rehearsal_rows(here), key=lambda x: int(x["key"]) if x["key"].isdigit() else 0):
        d = seen.get(x["key"], {})
        last = d.get("run") and {"at": int(d["at"]), "result": "never" if d.get("never") else d["s"] if d.get("s") in ("good", "bad") else "unknown", "ran": not not_done(d), "text": cap(T(d.get("why") or ""))[:300],
                                 "updates": len(d.get("done") or []), "notes": [cap(T(str(n)))[:300] for n in (d.get("notes") or [])[:5]]}
        if view or last:
            out.append({"id": x["key"], "name": here[x["key"]]["name"], "state": x["s"], "why": ". ".join(cap(T(y)) for y in (*left_behind(x["key"]), x["why"]) if y)[:300], "waits": bool(x.get("waits")), "last": last or None})
    return {"on": on, "from": view["from"] if view else "", "nights": view["nights"] if view else [], "busy": rehearsal_busy(), "machines": out[:5000]}


def link_paused(cfg):
    """`until` is the day on which it goes on again; here people choose the last day of the pause."""
    now = paused(cfg)
    return now and {"until": day_after(now[1], 1) if now[1] else None, "why": now[2]}


def link_report(runs, may, flaws=None):
    """The whole state in one piece. Nothing secret: no settings, accounts, logs or commands."""
    cfg, now, load = calm_config(), time.time(), host_load()
    _, inv, rows = machines(runs)
    plans = [p for p in read_plans() if p["on"]]
    people = link_people()
    wait_tidy(inv)
    month, okay = link_round(cfg, now)
    return {"v": 1, "cluster": cluster_name(), "version": VERSION, "language": Lang.get(), "may": may,
            "nodes": [{"name": g["name"], "online": g["online"], "pve": load.get(g["name"], {}).get("v")} for g in inv if g["kind"] == "host"],
            "machines": link_clean([{**api_machine(m), "busy": bool(m.get("pw")), "notes": link_notes(m)} for m in rows], people),
            "runs": link_clean([link_run(st) for st in runs[:20]], people), "next": next_run(cfg, plans, now), "missed": missed_run(cfg, plans, runs, now),
            "planned": planned_runs(cfg, plans, inv, now), "flaws": flaws or {}, "round": month, "approved": okay, "rehearsals": link_clean(link_copies(cfg, rows), people), "paused": link_clean(link_paused(cfg), people)}


class LinkGate(Gate):
    """The way to the executing part. Whoever sends thousands of wrong tasks may not push everything else out of the log."""
    def __init__(self):
        super().__init__()
        self.begin, self.span, self.lines, self.more = -1e9, 60, 0, 0

    def audit(self, who, text, bad=False):
        self.flush()
        if bad:
            self.lines += 1
            if self.lines > LINK_LINES:
                self.more += 1
                return
        super().audit(who, text, bad)

    def flush(self):
        """When the time is over: how many were not written down. If it goes on, the time doubles, up to an hour."""
        now = time.monotonic()
        if now - self.begin < self.span:
            return
        more, self.span = self.more, min(LINK_HOUR, self.span * 2) if self.more else 60
        self.begin, self.lines, self.more = now, 0, 0
        if more:
            super().audit("link!", f"nog {more} keer iets geweigerd, niet apart opgeschreven", True)


class Link:
    """The calling itself, in the executing part. Only the node that maintains this cluster does it."""
    def __init__(self):
        self.runs, self.gate, self.conf, self.mem, self.kept = Runs(), LinkGate(), None, {}, ("", 0)
        self.due, self.tries, self.raw, self.sum, self.made, self.marks, self.names = 0, 0, b"", "", 0, None, []
        self.hour, self.alone = [], []         # when the last tasks came, and the updates of one machine by name

    @staticmethod
    def often(times, most, span):
        """Whether there were already this many within the span. If not, this one counts."""
        now = time.monotonic()
        times[:] = [t for t in times if now - t < span]
        if len(times) >= most:
            return True
        times.append(now)
        return False

    def loop(self):
        while True:
            time.sleep(5 * min(1, POLL))
            try:
                self.step()
            except Exception:       # our own mistake, or Proxmox cannot be read now
                traceback.print_exc()

    def step(self):
        self.gate.flush()
        conf, pace = link_conf(), min(1, POLL)
        if conf != self.conf:
            self.conf, self.mem, self.due, self.tries, self.raw = conf, link_memory(conf) if conf else {}, 0, 0, b""
        if not conf or time.monotonic() < self.due:
            return
        self.due = time.monotonic() + 60 * pace
        if home_node(claim=True):
            return
        why, wait = "", LINK_HOUR
        self.take_over()
        try:
            wait = min(LINK_LATE, max(LINK_SOON, self.turn()))
            self.tries = 0
        except LinkGone:
            if not self.mem["gone"] and (text := link_copies_off()):
                self.gate.audit("link!", "daar losgekoppeld" + text)
            self.mem.update(gone=True, sum="", done=[])
            why = "daar is dit cluster losgekoppeld"
        except Fail as e:       # a little chance in it: otherwise a thousand clusters come back in the same second
            self.tries, why = self.tries + 1, str(e)
            wait = LINK_HOUR if self.mem["gone"] else min(LINK_LATE, 30 * 2 ** min(self.tries - 1, 5)) * random.uniform(.5, 1)
        if why != self.mem["why"]:
            print(f"centraal overzicht: {why or 'weer contact'}", flush=True)
            self.mem["why"] = why
        self.due = time.monotonic() + wait * pace
        with contextlib.suppress(OSError):      # a full disk does not have to stop the looking along
            self.keep()

    def keep(self, now=False):
        """Writes down what has to survive a restart. The last contact on its own only once a minute."""
        what = json.dumps({**self.mem, "at": 0})
        if now or what != self.kept[0] or time.monotonic() - self.kept[1] > 60 * min(1, POLL):
            write_atomic(LINK_STATE, json.dumps(self.mem, ensure_ascii=False))
            self.kept = what, time.monotonic()

    def take_over(self):
        """If another node called until now, only that one knows which tasks were done. Those have all run out some time after this moment."""
        me = f"{inventory()[0]} {self.conf['id']}"
        try:
            last = LINK_NODE.read_text().strip()
        except OSError:
            last = ""
        if last == me:
            return
        new = not last.endswith(self.conf["id"]) and time.time() - self.conf["since"] < LINK_AHEAD
        self.mem["from"] = 0 if new else int(time.time())
        with contextlib.suppress(OSError):      # without quorum: then next time again, and until then no tasks
            self.keep(True)
            write_atomic(LINK_NODE, me + "\n")

    def turn(self):
        """One time: say that we are there, do what is asked, and send the state if it changed. Returns after how many seconds again."""
        m, may, runs = self.mem, self.conf["may"], self.runs.all()
        live = None if m["gone"] else next((st for st in runs[:3] if running(st)), None)
        busy = live and {"type": API_MODE.get(live["mode"], live["mode"]), "done": sum(bool(j["result"]) for j in live["jobs"]), "total": len(live["jobs"]), "since": int(live["start"])}
        told = len(m["done"])
        a = link_beat(self.conf, "/1/beat", {"v": 1, "sum": m["sum"], "done": m["done"], "may": may, "running": busy, "time": int(time.time()), "through": self.conf["through"]})
        m.update(at=time.time(), gone=False, there=a["through"] if type(a.get("through")) is bool else None, done=m["done"][told:])
        self.work(a["tasks"])
        wanted = [a.get("runs")]
        self.refresh(runs, bool(live), may)
        if self.raw and (a["send"] or self.sum != m["sum"] or over(m["sent"], LINK_HOUR)):
            a = link_beat(self.conf, "/1/report", b'{"sum":"%s","time":%d,"report":%s}' % (self.sum.encode(), time.time(), self.raw))
            m.update(at=time.time(), sum=self.sum, sent=int(time.time()), named=[*dict.fromkeys([*m["named"], *self.names])][-200:])
            self.work(a["tasks"])
            wanted.append(a.get("runs"))
        self.details(wanted)
        return LINK_SOON if m["done"] else a["every"]

    def refresh(self, runs, live, may):
        """Makes the report again, only when something changed: at most once a minute during a run, and now and then for what cannot be seen from here."""
        marks, now = [may, self.mem["flaws"], [(st["run"], st["done"], st["stop"], st["n"]) for st in runs[:20]]], time.monotonic()
        units = ETC / "systemd/system"
        for f in (POWER, *config_files(), *sorted(LOGDIR.glob("*.json")), *sorted(units.glob(f"{NEW}*.timer")), units / "timers.target.wants"):
            if f != LINK_STATE and not f.name.startswith("api-"):
                with contextlib.suppress(OSError):
                    marks.append((f.name, f.stat().st_mtime_ns))
        for f in (".vmlist", ".members"):
            with contextlib.suppress(OSError):
                marks.append((ETC_PVE / f).read_bytes())
        age = (now - self.made) / min(1, POLL)
        if self.raw and age < 300 and (marks == self.marks or live and age < 60):
            return
        raw = json.dumps(link_report(runs, may, self.mem["flaws"]), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "replace")
        self.raw, self.sum, self.made, self.marks = raw, hashlib.sha256(raw).hexdigest(), now, marks
        self.names = [st["run"] for st in runs[:20]]

    def details(self, wanted):
        """What happened in the runs the other side asks for. Looking along is enough for this; only runs that were in the report have an answer.
        One that is nowhere is told as gone, for instance after another node took over: then the other side stops asking."""
        m, now, runs = self.mem, int(time.time()), []
        for L in wanted:
            runs += L if isinstance(L, list) else [] if L is None else [L]
        m["given"] = {k: t for k, t in m["given"].items() if not over(t, LINK_AGAIN)}
        for run in dict.fromkeys(x if isinstance(x, str) else "" for x in runs[:2 * LINK_RUNS]):
            here = run in m["named"]
            if not RUN_ID.fullmatch(run) or run in m["given"] or not here and (LOGDIR / run).exists():
                self.gate.audit("link!", "geweigerd: gegevens van een run die niet bestaat of er al is", True)
                continue
            try:
                d = link_details(run) if here else {"id": run, "found": False, "machines": []}
            except Exception as e:      # one odd run does not stop the rest
                self.gate.audit("link!", f"geweigerd: gegevens van een run gaven een fout ({type(e).__name__})", True)
                continue
            if d is None:
                continue
            code, a = link_talk(self.conf, "/1/run", json.dumps(d, ensure_ascii=False).encode("utf-8", "replace"))
            if code == 401 and a.get("error") == "unknown":
                raise LinkGone
            if code in (400, 413):      # not this one, perhaps the next
                continue
            if code != 200:             # it will be asked again
                return
            m["given"] = dict([*m["given"].items(), (run, now)][-500:])
            self.flaws({c for x in d["machines"] for _, _, L in x["security"] for c in L})

    def flaws(self, named):
        """Since when the flaws that were named are on the list of CISA; goes along in the next report."""
        lists = read_json(ATTACKED, {}).get("lists")
        for v in lists.values() if named and isinstance(lists, dict) else ():
            since = v.get("since") if isinstance(v, dict) else None
            new = {c: since[c] for c in sorted(named) if isinstance(since, dict) and c in since}
            self.mem["flaws"] = dict([*{**self.mem["flaws"], **new}.items()][-200:])

    # -- tasks
    def work(self, tasks):
        for t in tasks[:LINK_TASKS]:
            try:
                self.task(t if isinstance(t, dict) else {})
            except Exception as e:      # one odd task does not stop the next one, nor the report
                self.gate.audit("link!", f"geweigerd: een opdracht gaf een fout ({type(e).__name__})", True)
        if len(tasks) > LINK_TASKS:
            self.gate.audit("link!", f"geweigerd: {len(tasks) - LINK_TASKS} opdrachten te veel in één keer", True)

    def task(self, t):
        """Carries out one task, once. Everything that happens to it is in the log."""
        i, by = t.get("id"), t.get("by")
        user = "link!" + (re.sub(r"[^\w.@+ -]", "", by[:64]).strip() if isinstance(by, str) else "")
        if not isinstance(i, str) or not re.fullmatch(r"t_[0-9a-f]{16}", i):
            return self.gate.audit(user, "geweigerd: een opdracht zonder geldig nummer", True)
        if any(d["id"] == i for d in self.mem["done"]):         # offered again because our answer has not been there yet
            return None
        seen, out = self.mem["seen"], {"ok": False, "text": T("onbekend hoe dit afliep, kijk op het cluster zelf")}
        if i in seen:
            self.gate.audit(user, f"geweigerd: opdracht {i} is hier al geweest", True)
            out = seen[i]
        else:
            seen[i] = out
            self.mem["seen"] = seen = dict([*seen.items()][-LINK_SEEN:])
            try:
                self.keep(True)         # before anything happens: a crash halfway must not make it happen twice
                out = {"ok": True, "text": T(self.carry(t, user))}
            except (Deny, Usage, Fail, OSError) as e:
                why = HUSH if isinstance(e, BadConfig) else e.strerror or "mislukt" if isinstance(e, OSError) else str(e)
                self.gate.audit(user, f"geweigerd: opdracht {i}, {why}", True)
                out = {"ok": False, "text": T(why)[:300]}
            except Exception as e:
                self.gate.audit(user, f"geweigerd: opdracht {i} gaf een fout ({type(e).__name__})", True)
            seen[i] = out
        self.mem["done"].append({"id": i, **out})
        return None

    def carry(self, t, user):
        """Checks a task and passes it on through the same door as one of the API. Returns what became of it."""
        do, keys, until = t.get("do"), t.get("machines"), t.get("until")
        if not isinstance(do, str) or do not in LINK_DO:
            raise Deny("onbekende opdracht")
        if type(until) is not int or not isinstance(t.get("by"), str) or len(t["by"]) > 64 or keys is not None and (
                not isinstance(keys, list) or not 0 < len(keys) <= 2000 or any(not isinstance(k, str) for k in keys)):
            raise Deny("ongeldige opdracht")
        if role_of(user) < 2:
            raise Deny("het centraal overzicht mag hier alleen meekijken")
        now = int(time.time())          # whole numbers: a number of a thousand digits is no float
        if until <= now or until > now + LINK_AHEAD:
            raise Deny("deze opdracht is verlopen, of de klok van dit cluster loopt voor" if until <= now else "deze opdracht is te lang geldig, of de klok van dit cluster loopt achter")
        if self.mem["from"] and until <= self.mem["from"] + LINK_AHEAD + 60:
            raise Deny("deze node heeft het net overgenomen, probeer het over een kwartier nog een keer")
        if do != "stop" and self.often(self.hour, LINK_HOURLY, LINK_HOUR):        # stopping is always possible
            raise Deny("er komen te veel opdrachten van het centraal overzicht, probeer het over een uur nog een keer")
        if do == "approve":
            return self.approve(t, user)
        if do == "rehearse":
            if type(t.get("on")) is not bool:
                raise Deny("ongeldige opdracht")
            return self.pass_on("rehearsals", user, on=t["on"])["text"]
        guests = {g["key"]: g for g in inventory()[1] if g["kind"] != "host"}
        if any(k not in guests for k in keys or []):
            raise Deny("een van de machines bestaat hier niet")
        if do == "stop":
            return self.halt(keys, user)
        if do == "update":
            if paused(calm_config()):
                raise Deny("het cluster is gepauzeerd, er wordt niets bijgewerkt")
            ends = link_hours(self.conf["hours"])
            keys = keys and [k for k in keys if "noupdate" not in guests[k]["tags"]]
            if keys == []:
                raise Deny("deze machine is hier uitgesloten van bijwerken")
        pick = sorted(set(keys or []))
        more = {"until": ends} if do == "update" and ends else {}
        more |= {"group": True} if do == "update" and pick and (len(pick) > 1 or self.often(self.alone, LINK_ALONE, LINK_AGAIN)) else {}
        a = self.pass_on("start", user, queue=True, spec={"act": "check" if do == "check" else "run", "pick": pick, "os": [] if pick else ["linux", "windows"], **more})
        return "in de wachtrij" if a.get("queued") else "gestart"

    def approve(self, t, user):
        """The monthly round may go on: of this month, and with the result somebody looked at."""
        month, test = t.get("month"), t.get("test")
        if not isinstance(month, str) or not re.fullmatch(r"\d{4}-\d\d", month) or not isinstance(test, dict):
            raise Deny("ongeldige opdracht")
        by = "".join(c for c in t["by"] if c.isprintable())
        self.pass_on("approve", user, month=month, test={k: test.get(k) for k in ("state", "ok", "failed")}, by=by)
        return "akkoord gegeven"

    def halt(self, keys, user):
        """Nothing new starts any more; what is busy is finished. With a list only if the run is about nothing else."""
        run = (ClusterLock.owner() or {}).get("run")
        if not isinstance(run, str) or not RUN_ID.fullmatch(run):
            raise Deny("er loopt geen run")
        jobs = next((st["jobs"] for st in self.runs.all()[:5] if st["run"] == run), None)
        if keys is not None and (jobs is None or any(j["key"] not in keys for j in jobs)):
            raise Deny("deze run gaat ook over andere machines")
        self.pass_on("stop", user, run=run)
        return "stopt na wat nu bezig is"

    def pass_on(self, op, user, **q):
        a = self.gate.pass_on(op, q, user)
        if a.get("code") != 200:
            raise Deny(str(a.get("error") or "mislukt"))
        return a


def link_agreed(question):
    """Asks on the screen. Without somebody there it is no."""
    if not sys.stdin.isatty():
        raise Usage("er is hier niemand om dit aan te vragen, zet er --yes achter als het goed is")
    print(question + " [j/N] ", end="", flush=True)
    return sys.stdin.readline().strip().lower() in ("j", "ja", "y", "yes")


def link_through(v):
    """How the way out stands, in one sentence."""
    return "worden daar niet opgehaald" if not v["through"] else "worden daar opgehaald" if v["there"] else "daar nog niet aangezet voor dit cluster" if v["there"] is False else "nog niet bekend of dat daar kan"


def cmd_connect(argv):
    p = parser("connect")
    p.add_argument("code", nargs="?")
    p.add_argument("--allow-updates", action="store_true")
    p.add_argument("--view-only", action="store_true")
    p.add_argument("--address")
    p.add_argument("--through", choices=("on", "off"))
    p.add_argument("--hours")
    p.add_argument("--yes", action="store_true")
    a = p.parse_args(argv)
    if sum(map(bool, (a.allow_updates, a.view_only, a.address is not None, a.through, a.hours is not None, a.code == "off"))) > 1 or a.code and (a.address is not None or a.through or a.hours is not None):
        raise Usage("zo werkt dat niet, zie: nightshift help connect")
    if a.code and a.code != "off":
        if not home_node() and not (ETC / "systemd/system/nightshift-web.socket").exists():
            raise Usage("koppelen gaat via de webinterface, zet die eerst aan: nightshift web on")
        print(f"  Adres:    {link_change({'do': 'look', 'code': a.code}, '')[0]['url']}")
        print(f"  Mag:      {LINK_MAY['update' if a.allow_updates else 'view']}")
        print("  Hosts, instellingen, terugzetten en uitzetten kan daar nooit.")
        print("  Van de instellingen alleen: eerst op een kopie proberen, aan of uit." if a.allow_updates else "", end="\n" * a.allow_updates)
        print("  Wacht de patchronde op akkoord, dan kan dat daar ook. Die ronde doet dan alles wat erin staat, ook de hosts." if a.allow_updates else "", end="\n" * a.allow_updates)
        print("  Updates daar ophalen staat uit. Dat zet je apart aan: nightshift connect --through on\n")
        if not a.yes and not link_agreed("Dit cluster hieraan koppelen?"):
            print("Er is niets veranderd.")
            return 1
        print(cap(T(link_change({"do": "on", "code": a.code, "update": a.allow_updates}, "root@pam")[1])))
        return 0
    if a.code == "off" or a.allow_updates or a.view_only or a.address is not None or a.through or a.hours is not None:
        got, text = link_change({"do": "off"} if a.code else {"do": "through", "on": a.through == "on"} if a.through else {"do": "address", "address": a.address} if a.address is not None else {"do": "hours", "hours": a.hours} if a.hours is not None else {"do": "may", "update": a.allow_updates}, "root@pam")
        print(cap(T(text)))
        if got.get("told") is False:
            print("Daar is dat niet aangekomen. Haal dit cluster daar zelf ook weg.")
        if a.through == "on":
            print("Zet het daar ook aan voor dit cluster. Elke bron gaat pas open als daar iemand akkoord gaf.")
        return 0
    v = link_view()
    if not v["on"]:
        print("Niet gekoppeld aan een centraal overzicht. Koppelen: nightshift connect CODE")
        return 0
    when_ = lambda t: time.strftime("%d-%m-%Y %H:%M", time.localtime(t))
    print(f"  Adres:    {v['url']}")
    print(f"  Mag:      {LINK_MAY[v['may']]}")
    if v["may"] == "update":
        print(f"  Uren:     {link_when(v['hours'])}")
    print(f"  Updates:  {link_through(v)}")
    print(f"  Sinds:    {when_(v['since'])}")
    print(f"  Contact:  loopt via node {v['node']}" if v["node"] else f"  Contact:  {when_(v['at'])}" if v["at"] else "  Contact:  nog niet")
    if v["why"]:
        print(f"  Let op:   {v['why']}")
    return 0
