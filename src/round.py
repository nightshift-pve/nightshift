# ------------------------------------------------------------------ forecast
# How long does a run take and who restarts? From the earlier runs, with an estimate for who has never had a turn.
USUAL = {"lxc": 180, "vm": 300, "ext": 300, "windows": 2100, "host": 600}
IDLE_SEC = {"windows": 240}         # already up to date: only a quick look


def history(runs):
    """{machine: ([duration of the latest updates], how often it restarted with them)}"""
    out = {}
    for st in runs:
        for j in st["jobs"] if st["mode"] == "run" and st["done"] else []:
            took, rebooted = out.setdefault(j["key"], ([], []))
            if j["result"] in ("ok", "unhealthy", "rolledback") and j["start"] and j["end"] and len(took) < 5:
                took.append(j["end"] - j["start"])
                rebooted.append(bool(j.get("down")))
    return out


def expected(row, hist, reboot):
    """(seconds, restart?) that an update of this machine will probably cost."""
    kind = "windows" if row["os"] == "windows" else row["kind"]
    took, rebooted = hist.get(row["key"], ([], []))
    if row["s"] in ("ok", "no") and not row["reboot"]:
        return IDLE_SEC.get(kind, 40), False
    sec = sorted(took)[len(took) // 2] if took else USUAL[kind]
    again = reboot and row["kind"] != "host" and (row["reboot"] or bool(row["u"]) and (kind == "windows" or any(rebooted)))
    return max(20, sec), bool(again)


def forecast(rows, hist, cfg, start, reboot=False, until=None):
    """Plays a run with the same order and limits as the real thing: [{key, name, start, end, reboot}, ...]."""
    out, now, par = [], start, max(1, cfg["parallel"])
    guests = [r for r in rows if r["kind"] != "host"]
    first = [r for r in guests if "canary" in r["tags"]]
    last = [r for r in guests if "last" in r["tags"] and r not in first]
    rest = [r for r in guests if r not in first and r not in last]
    for part, most in ((first, par), (rest, par), (last, 0), ([r for r in rows if r["kind"] == "host"], 0)):
        waiting, busy = sorted(part, key=lambda r: (r["id"] or 0, r["name"])), []
        on = dict.fromkeys((r["node"] for r in part), 0)        # how many are busy per node: with thousands of machines too many to count every time
        while waiting or busy:
            for r in list(waiting):
                if until and now >= until:
                    waiting.remove(r)
                    out.append({"key": r["key"], "name": r["name"], "node": r["node"], "start": None, "end": None, "reboot": False})
                    continue
                if most and on[r["node"]] >= most or not most and busy:
                    continue
                if any(set(b[1]["group"]) & set(r["group"]) for b in busy):
                    continue
                sec, again = expected(r, hist, reboot)
                waiting.remove(r)
                busy.append((now + sec, r))
                on[r["node"]] += 1
                out.append({"key": r["key"], "name": r["name"], "node": r["node"], "start": now, "end": now + sec, "reboot": again})
            if busy:
                now = min(b[0] for b in busy)
                for b in busy:
                    on[b[1]["node"]] -= b[0] <= now
                busy = [b for b in busy if b[0] > now]
    return out


def reachable(r):
    """Does this machine take part, judging by the latest check?"""
    return "noupdate" not in r["tags"] and r["t"] != "staat uit" and not r.get("held")


def wait_for_test(cfg, jobs, guests, named):
    """Which machines a run now would skip because of the test group: the rule of Worker.wave, if the test group goes well."""
    days, now, fresh, late = cfg.get("test_days", 0), time.time(), 20 * 3600, set()
    if not days or cfg.get("security_only"):
        return late
    try:
        old = json.loads((LOGDIR / "testgroep.json").read_text())
    except (OSError, ValueError):
        old = {}
    family = lambda t: "windows" if t.os == "windows" else "linux"
    for fam in ("linux", "windows"):
        if not any("canary" in g.tags and not g.template and family(g) == fam for g in guests):
            continue
        w = (old.get(fam) if isinstance(old, dict) else None) or {}
        old_open = w.get("open") and now - w["open"] > fresh
        if any("canary" in t.tags and family(t) == fam for t in jobs):
            w = {"start": now} if not w or w.get("bad") or old_open else w
        elif w.get("bad") or old_open:
            w = {}
        if not w.get("start") or not w.get("open") and now - w["start"] < days * 86400 - 7200:
            late |= {t.key for t in jobs if t.kind != "host" and "canary" not in t.tags and family(t) == fam and t.key not in named}
    return late


def print_forecast(cfg, keys, reboot, until, held_up=()):
    runs = Runs().all()
    rows = [r for r in machines(runs)[2] if r["key"] in keys]
    got = forecast([r for r in rows if reachable(r)], history(runs), cfg, time.time(), reboot, until)
    went = [x for x in got if x["start"]]
    wide = max([len(x["name"]) for x in got] + [4])
    print(f"Vooruitblik, er wordt niets gedaan. {'1 machine' if len(got) == 1 else f'{len(got)} machines'}\n")
    for x in sorted(went, key=lambda x: (x["start"], x["name"])):
        print(Said(f"  {hhmm(x['start'])}  {x['name']:<{wide}}  {T('ongeveer')} {clock(x['end'] - x['start'])}" + (T(", herstart waarschijnlijk") if x["reboot"] else "")))
    late = [x["name"] for x in got if not x["start"]]
    if went:
        print(f"\nKlaar rond {hhmm(max(x['end'] for x in went))}")
    if late:
        print(f"Komt waarschijnlijk niet aan de beurt: {join_names(late)}")
    if held_up:
        print(f"Wacht op de testgroep: {join_names(held_up)}")
    return 0


def hhmm(t):
    return time.strftime("%H:%M", time.localtime(t))


# ------------------------------------------------------------------ patch round
# Update everything in one weekend each month, in waves: first (a few days earlier) the test group, then the regular
# machines, then the important ones, the hosts last. If a wave goes wrong, the round stops until someone chooses.
ROUND = {"on": False, "week": 3, "after": 0, "from": "22:00", "to": "12:00", "test_to": "06:00", "hosts": True,
         "approve": False, "snapshot": False, "backup": False, "reboot": True, "auto_rollback": False, "extras": False, "apps": False, "mail": "end", "ahead": True,
         "rehearse": False, "rehearse_from": "01:00", "rehearse_until": "06:00"}
ROUND_TEXT = {"on": "patchronde aan", "week": "welk weekend: 1 tot en met 4, of 5 = het laatste", "after": "of het eerste weekend zoveel dagen na de updatedag van Microsoft, 0 = niet", "from": "begin, op zaterdag",
              "to": "op zondag, daarna begint er niets nieuws",
              "test_to": "tot zo laat mag de testgroep beginnen", "hosts": "ook de Proxmox-hosts, als laatste",
              "approve": "pas verder na de testgroep als iemand akkoord geeft", "snapshot": "eerst een snapshot", "backup": "eerst een nieuwe backup",
              "reboot": "herstarten als dat nodig is", "auto_rollback": "bij problemen terug naar de snapshot",
              "extras": "ook Docker, Snap en Flatpak", "apps": "ook apps van community-scripts en andere", "mail": "bericht: end (na afloop) of waves (na elke golf)", "ahead": "de dag ervoor melden wat in de weg staat",
              "rehearse": "in de nachten ervoor eerst op een kopie proberen, zie rehearse.py", "rehearse_from": "die nachten vanaf", "rehearse_until": "en tot"}
WAVES = {"test": "Testgroep", "normal": "Gewoon", "important": "Belangrijk", "hosts": "Proxmox-hosts"}
ROUND_FILE, ROUND_BY = LOGDIR / "ronde.json", "patchronde"
MAANDEN = "januari februari maart april mei juni juli augustus september oktober november december".split()


def round_check(d):
    for k, v in d.items():
        if k not in ROUND or type(v) is not type(ROUND[k]):
            raise Usage(f"[round]: '{k}' bestaat niet of heeft het verkeerde type")
    r = {**ROUND, **d}
    if not 1 <= r["week"] <= 5:
        raise Usage("[round]: week moet 1 tot en met 5 zijn")
    if not 0 <= r["after"] <= 21:
        raise Usage("[round]: after moet 0 tot en met 21 zijn")
    for k in ("from", "to", "test_to", "rehearse_from", "rehearse_until"):
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", r[k]):
            raise Usage(f"[round]: geef {k} als 22:00")
    if r["rehearse_from"] == r["rehearse_until"]:
        raise Usage("[round]: rehearse_from en rehearse_until zijn gelijk")
    if r["mail"] not in ("end", "waves"):
        raise Usage("[round]: mail moet end of waves zijn")
    return r


def day_name(t, short=False):
    x = time.localtime(t)
    day = "maandag dinsdag woensdag donderdag vrijdag zaterdag zondag".split()[x.tm_wday]
    return f"{day[:2] if short else day} {x.tm_mday} {MAANDEN[x.tm_mon - 1][:3] if short else MAANDEN[x.tm_mon - 1]}"


def month_after(month, n=1):
    y, m = map(int, month.split("-"))
    m += n - 1
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def saturday(month, week):
    """Day of the month of the Nth Saturday; 5 = the last one."""
    y, m = map(int, month.split("-"))
    first = (5 - calendar.weekday(y, m, 1)) % 7 + 1
    days = list(range(first, calendar.monthrange(y, m)[1] + 1, 7))
    return days[-1] if week == 5 else days[week - 1]


def patch_saturday(month, after):
    """The first Saturday at least so many days after the second Tuesday, the day Microsoft brings out its updates. Counts on past the end of the month."""
    y, m = map(int, month.split("-"))
    day = 8 + (1 - calendar.weekday(y, m, 1)) % 7 + after
    return day + (4 - after) % 7


def round_state(change=None):
    """Reads the state; with change: adjusts it, without web and round getting in each other's way."""
    if change:
        LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(LOGDIR / "ronde.lock", "a") if change else contextlib.nullcontext() as lock:     # reading only is fine without write access too
        if change:
            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            st = json.loads(ROUND_FILE.read_text())
            if not isinstance(st, dict):
                raise ValueError
        except FileNotFoundError:
            st = {}
        except (OSError, ValueError):       # whether somebody paused it or skipped a month is lost: then nothing goes by itself
            st = {"paused": True, "lost": True}
        st = {"month": "", "waves": {}, "held": "", "ok": False, "okay": None, "paused": False, "since": 0, "moved": {}, "skip": [], "early": 0, "copies": "",
              "finished": "", "told": "", "last": None, "ahead": [], **st}
        if st["ok"] and st["okay"] and st["okay"]["seen"] not in (None, test_facts(st)):     # the approval was about another result, so somebody has to look again
            st.update(ok=False, okay=None, told="")
        if change:
            change(st)
            write_atomic(ROUND_FILE, json.dumps(st, ensure_ascii=False))
    return st


def test_facts(st):
    """How the test group went, as far as it went: [state, went well, went wrong]."""
    x = st["waves"].get("test", {})
    return [x.get("state"), len(x.get("done", [])), len(x.get("bad", []))]


def round_okay(s, by, via="cluster", work=None):
    """Somebody approves. Who did it first stays, as long as that counts. From a distance it is only about the result that was looked at, and the
    `work` of that moment; here it counts for the whole round, so also when somebody here lets it go on after that."""
    first = s["okay"] if s["ok"] else {"by": by, "at": int(time.time()), "via": via}
    s.update(ok=True, okay=first and {**first, "seen": None if via == "cluster" else test_facts(s), "work": work})


class Round:
    def __init__(self, cfg=None):
        self.cfg = cfg or load_config()
        self.r = {**ROUND, **self.cfg["round"], "test_days": min(self.cfg["test_days"], 14)}     # further back it touches the previous round

    # -- when
    def times(self, month, st):
        def at(days, clock_):
            return time.mktime((y, m, d + days, *map(int, clock_.split(":")), 0, 0, 0, -1))
        day = patch_saturday(month, self.r["after"]) if self.r["after"] else saturday(month, self.r["week"])
        y, m, d = map(int, (st["moved"].get(month) or f"{month}-{day}").split("-"))
        rest, today = rests(self.cfg["pause"]), time.strftime("%Y-%m-%d")
        while rest:                 # if the weekend falls in a rest period, then the first weekend after it
            days = [time.strftime("%Y-%m-%d", time.localtime(at(n, "12:00"))) for n in (0, 1)]
            if not any(days[1] >= a and days[0] <= (b or max(a, today)) for a, b, _ in rest):
                break
            d += 7
        r, before = self.r, -self.r["test_days"]
        begin, end = at(0, r["from"]), at(1, r["to"])
        test, test_end = at(before, r["from"]), at(before + (r["test_to"] <= r["from"]), r["test_to"])
        if not before:
            test, test_end = begin, end
        if st["early"] and month == st["month"]:
            test, test_end = st["early"], min(st["early"] + 8 * 3600, begin)
        return {"month": month, "begin": begin, "end": end, "test": test, "test_end": test_end}

    def current(self, st, now=None):
        """The round that is running now or comes first."""
        now = now or time.time()
        month = month_after(time.strftime("%Y-%m", time.localtime(now)), -1 if not self.cfg["pause"] else -6)
        for _ in range(30):
            t, after = self.times(month, st), month_after(month)
            # If the rest period moves a round to just before the one of a month later, only one is needed
            twice = self.cfg["pause"] and month not in st["moved"] and after not in st["skip"] and self.times(after, st)["begin"] - t["begin"] < 14 * 86400
            if t["end"] > now and month not in st["skip"] and month != st["finished"] and not twice:
                return t
            month = after
        raise Usage("er is geen volgende patchronde te vinden")

    def asks(self, st, t, now):
        """Does someone have to approve now? As soon as the test group is done, not only in the weekend itself."""
        return self.r["approve"] and not st["ok"] and (now >= t["begin"] or now >= t["test_end"] or st["waves"].get("test", {}).get("state") in ("ok", "bad", "late"))

    def work(self, t):
        """What an approval from a distance is about, besides the test group: when it starts, how, and whether it leaves alone what went wrong on a copy."""
        return [t["begin"], rehearsal_counts(t["month"], self.cfg), *(self.r[k] for k in ("hosts", "snapshot", "backup", "reboot", "auto_rollback", "extras", "apps"))]

    def lapse(self, st, t):
        """The round was changed after somebody at a distance approved it, so somebody has to look again. Tells whether that is so."""
        if not st["ok"] or not st["okay"] or st["month"] != t["month"] or st["okay"].get("work") in (None, self.work(t)):
            return False
        st.update(ok=False, okay=None, told="")
        return True

    def test(self, st, t, now):
        """How the test group went, for whoever approves from a distance: {state, ok, failed}."""
        state, good, bad = test_facts(st)
        if state not in ("busy", "ok", "bad", "late"):      # it did not go, or there was nothing it could do
            state = "none" if not self.members()["test"] else "late" if state or now >= min(t["test_end"], t["begin"]) else "wait"
        return {"state": state, "ok": good, "failed": bad}

    # -- who
    def members(self):
        """{wave: [machines]} according to the tags in Proxmox."""
        out = {w: [] for w in WAVES}
        for g in inventory()[1]:
            if "noupdate" not in g["tags"]:
                out["hosts" if g["kind"] == "host" else "test" if "canary" in g["tags"] else "important" if "important" in g["tags"] else "normal"].append(g)
        if not self.r["hosts"]:
            out["hosts"] = []
        return out

    # -- what now
    def step(self, st, who, now):
        """('run', wave, until) | ('wait', when) | ('hold', why) | ('done',)"""
        t = self.current(st, now)
        for w in WAVES:
            if st["waves"].get(w, {}).get("state") in ("ok", "bad", "late", "none") or not who[w]:
                continue
            begin, end = (t["test"], t["test_end"]) if w == "test" and now < t["begin"] else (t["begin"], t["end"])
            if w == "test" and end - 300 <= now < t["begin"]:      # evening of the test group missed: then first in the weekend
                return "wait", t["begin"]
            if now >= end - 300:
                return ("done",)
            if st["held"]:
                return "hold", st["held"]
            if w != "test" and self.r["approve"] and not st["ok"]:
                return ("hold", "wacht op akkoord") if self.asks(st, t, now) else ("wait", t["begin"])
            if now < begin:
                return "wait", begin
            if st["since"] > begin and not any(x.get("runs") for x in st["waves"].values()):       # only turned on just now: do not surprise anyone
                return ("wait", t["begin"]) if now < t["begin"] else ("done",)
            return "run", w, end
        return ("done",)

    def tick(self):
        """Does everything that is due now, wave after wave, and stops when it has to wait."""
        LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(LOGDIR / "ronde.loopt", "a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return 0
            while True:
                self.__init__()
                st, now = round_state(), time.time()
                if self.r["on"] and st.get("lost"):
                    round_state(lambda s: s.pop("lost", None))      # written first, so it is said once
                    if not st["paused"]:        # somebody saw it on the screen and let it go on before this
                        continue
                    try:
                        notify(self.cfg["notify"], None, "Wat er over de patchronde was bewaard, is niet meer te lezen. Daarom staat hij op pauze. Kijk of alles klopt en ga dan verder met: nightshift round resume", "Patchronde staat op pauze")
                    except Exception as e:
                        print(f"melding versturen mislukt: {e}", file=sys.stderr, flush=True)
                    return 0
                if not self.r["on"] or st["paused"]:
                    return 0
                if self.r["rehearse"] and not st["copies"]:       # switched on in the file itself: only the first round with all its nights before it looks at the results
                    round_sync(self.cfg)
                busy = next(((w, x) for w, x in st["waves"].items() if x.get("state") == "busy"), None)
                if busy:        # the node restarted in between: first find out how it ended, even if the window is over
                    self.judge(*busy, None)
                    continue
                if paused(self.cfg):        # nothing begins and nothing is closed either, so no message
                    return 0
                t = self.current(st, now)
                if t["month"] != st["month"]:
                    if st["month"] and st["waves"] and st["finished"] != st["month"]:
                        self.finish(st["month"])        # the node was off when the round ended
                    round_state(lambda s: s.update(month=t["month"], waves={}, held="", ok=False, okay=None, early=0, told=""))
                    continue
                if self.lapse(st, t):
                    round_state(lambda s: self.lapse(s, t))
                    continue
                x = st["waves"].get("test", {})
                if len(st["waves"]) == 1 and x.get("state") in ("none", "ok") and x.get("runs") and not x.get("done") and not x.get("bad") and not st["ok"]:
                    # Up to 5.45 this counted as a test that went well, see judge()
                    round_state(lambda s, x=x: (s["waves"]["test"].update(state=None if x.get("left") else "bad"),
                                                s.update(held="" if x.get("left") else f"de testgroep deed niet mee: {x.get('why') or 'er is niemand bijgewerkt'}")))
                    continue
                who = self.members()
                act = self.step(st, who, now)
                if act[0] == "run":
                    self.wave(act[1], who[act[1]], act[2], st)
                elif act[0] == "done":
                    self.finish(t["month"])
                elif act[0] == "hold":
                    self.tell(st, act[1])
                    return 0
                elif act[1] - now > 180 * min(POLL, 1):
                    return 0
                else:
                    time.sleep(max(0.05, act[1] - time.time()))

    def tell(self, st, why):
        """If the round has stopped, then one message, not again every evening."""
        if st["told"] == why:
            return
        round_state(lambda s: s.update(told=why))
        self.send(round_mail(self, round_state(), st["month"], why))

    def send(self, m):
        try:
            send_mail(self.cfg["notify"], m)
        except Exception as e:
            print(f"melding versturen mislukt: {e}", file=sys.stderr, flush=True)

    def flags(self):
        r = self.r
        return [*(["--snapshot"] if r["snapshot"] else []), *(["--backup"] if r["backup"] else []), *(["--reboot"] if r["reboot"] else []),
                *(["--auto-rollback"] if r["auto_rollback"] else []), *(["--extras", ",".join(x for x, on in (("all", r["extras"]), (APPS, r["apps"])) if on)] if r["extras"] or r["apps"] else [])]

    def wave(self, w, who, end, st):
        x = st["waves"].get(w, {})
        todo = [g["key"] for g in who if g["key"] not in x.get("done", []) and (not x.get("only") or g["key"] in x["only"])]
        tag, begin = f"{st['month']}:{w}", time.time()
        round_state(lambda s: s["waves"].setdefault(w, {}).update(state="busy", start=x.get("start") or begin, tag=tag, since=begin))
        if todo:
            env = dict(os.environ, PVU_BY=ROUND_BY, PVU_LABEL=f"Patchronde: {WAVES[w]}", PVU_ROUND=tag, PVU_ENDS=str(end))
            r = subprocess.run([sys.executable, "-I", os.path.realpath(__file__), "run", *todo, "--plain", "--until", hhmm(end), *self.flags()],
                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
            why = (r.stdout.strip().splitlines() or [f"foutcode {r.returncode}"])[-1][:300]
        else:
            why = ""
        self.judge(w, {**x, "tag": tag, "since": begin}, why)

    def judge(self, w, x, why=""):
        """How did the run of this wave end?"""
        st = None
        while True:
            for d in sorted(LOGDIR.glob("20*-*"), reverse=True)[:20]:
                try:
                    if json.loads((d / "plan.json").read_text()).get("round") == x.get("tag") and d.stat().st_mtime >= x.get("since", 0) - 5 and (got := read_state(d)):
                        st = filled({**got, "run": d.name})
                        break
                except (OSError, ValueError, AttributeError):
                    continue
            if not st or not running(st):
                break
            time.sleep(max(POLL, 0.2))
        jobs = st["jobs"] if st else []
        bad = [j for j in jobs if j["result"] in ("failed", "unhealthy", "rolledback")]
        left = [j for j in jobs if j["result"] is None or j["result"] == "skipped" and j["msg"].startswith("run ge")]
        done = [j["key"] for j in jobs if j["result"] in ("ok", "uptodate")]
        held, state, rest = "", "ok", not st and why and (paused(load_config()) or round_state()["paused"])
        if rest:
            state = None                        # the pause began while it waited for another run: nothing happened, so it simply goes on later
        elif not st and why:
            held, state = f"{WAVES[w]} kon niet beginnen: {re.sub(r'^(Fout|Mislukt): ', '', why)}", "bad"
        elif st and not st["done"] or not st and why is None:
            state = None                        # broken off because the node went down: carry on with the rest, but not endlessly
            if x.get("lost", 0) >= 2:
                held, state = f"{WAVES[w]} werd steeds afgebroken", "bad"
        elif st and st["stop"] and st["stop"].startswith("gestopt door"):
            held, state = f"{WAVES[w]} is met de hand gestopt", "bad"
        elif bad and w == "test":
            held, state = f"in de testgroep ging{'en' if len(bad) > 1 else ''} {join_names([j['name'] for j in bad])} mis", "bad"
        elif st and st["stop"] and not st["stop"].startswith("eindtijd"):
            held, state = f"{WAVES[w]} stopte: {st['stop']}", "bad"
        elif w == "test" and not done and not x.get("done"):        # nobody of the test group was tried, so nothing is known: never a yes for the rest
            if left or not jobs and st and st["stop"]:
                state = None                    # no time any more: it goes first in the weekend
            else:                               # no machine at all: the tag of the test group went to another one before it was tried again
                held, state = f"de testgroep deed niet mee: {jobs[0]['msg'][:200] if jobs else 'er is niemand bijgewerkt'}", "bad"
        elif left:
            state = "late" if w != "test" else "ok"
        elif jobs and not done and not bad:
            state = "none"

        def change(s):
            y = s["waves"].setdefault(w, {})
            y.update(state=state, end=time.time(), done=sorted({*y.get("done", []), *done}), bad=[j["key"] for j in bad],
                     left=[j["key"] for j in left], why=jobs[0]["msg"][:200] if state == "none" else "", runs=[*y.get("runs", []), *([st["run"]] if st else [])][-20:], run=st["run"] if st else None)
            y["lost"] = y.get("lost", 0) + (not rest) if state is None else 0
            y.pop("only", None)
            s["held"] = held or s["held"]
        now = round_state(change)
        if self.r["mail"] == "waves" and not held and state:
            self.send(round_mail(self, now, now["month"], wave=w))

    def missed(self, st):
        """[(wave, names)] of waves that never started or were broken off, and so of machines nobody heard anything about."""
        seen, out = set(round_jobs(st)), []
        for w, who in self.members().items():
            names = [g["name"] for g in who if g["key"] not in seen]
            if names and st["waves"].get(w, {}).get("state") not in ("ok", "bad", "late", "none"):
                out.append((w, names))
        return out

    def finish(self, month):
        st = round_state()
        if st["waves"]:
            m = round_mail(self, st, month)
            if st["held"]:
                m.update(head="De patchronde is niet afgemaakt", lead=f"{cap(st['held'])}. De rest is niet bijgewerkt.", bad=1)
            elif self.r["approve"] and not st["ok"]:
                m.update(head="Alleen de testgroep is bijgewerkt", lead="Er kwam geen akkoord, daarom is de rest niet aan de beurt geweest.", bad=1)
            elif missed := self.missed(st):
                n = sum(len(names) for _, names in missed)
                m["attention"] += [{"name": named(names) if len(names) <= 8 else count(len(names), "machine", "machines"), "head": "niet aan de beurt gekomen", "bad": True,
                                    "text": f"{WAVES[w]}: het venster was voorbij"} for w, names in missed]
                m.update(head=f"{count(n, 'machine kwam', 'machines kwamen')} niet aan de beurt", bad=m["bad"] + n,
                         lead="Het venster was voorbij voordat alles klaar was. Laat de ronde eerder beginnen of later eindigen, of werk ze nu zelf bij.")
            last = {"month": month, "at": time.time(), "head": m["head"], "lead": m["lead"], "bad": m["bad"], "waves": st["waves"]}
            round_state(lambda s: s.update(finished=month, last=last, held=""))
            self.send(m)
        else:
            round_state(lambda s: s.update(finished=month, held=""))


def round_jobs(st):
    """The latest result per machine of this round: {machine: (wave, result, run)}, and the duration of each wave."""
    out = {}
    for w, x in st["waves"].items():
        for run in x.get("runs", []):
            try:
                r = filled(read_state(LOGDIR / run))
            except (OSError, ValueError, KeyError, TypeError):
                continue
            for j in r["jobs"]:
                old = out.get(j["key"])
                if old and j["result"] in ("uptodate", "skipped", None) and old[1]["result"] == "ok":
                    continue            # a second look does not erase what was updated before
                out[j["key"]] = (w, j, r)
    return out


def round_now(cfg):
    """(round, state, times, state of this month, status)"""
    rd, st, now = Round(cfg), round_state(), time.time()
    t = rd.current(st, now)
    rd.lapse(st, t)
    fresh = st if st["month"] == t["month"] else {**st, "waves": {}, "held": "", "ok": False, "okay": None}
    busy = any(x.get("state") == "busy" for x in fresh["waves"].values())
    rest = paused(cfg)
    state = ("off" if not rd.r["on"] else "paused" if st["paused"] or rest and not rest[1] and not busy else "busy" if busy else "held" if fresh["held"]
             else "approve" if rd.asks(fresh, t, now) else "wait")
    return rd, st, t, fresh, state


def round_title(t):
    return f"Patchronde {MAANDEN[int(t['month'][5:]) - 1]}"


def round_brief(cfg):
    """The short piece for the overview, which is asked for every few seconds."""
    _, _, t, fresh, state = round_now(cfg)
    return {"state": state, "title": round_title(t), "begin": t["begin"], "test": t["test"], "why": fresh["held"]}


def round_view(runs=None):
    """Everything the screen and the command line show about the round."""
    cfg = load_config()
    rd, st, t, fresh, state = round_now(cfg)
    runs, now = runs or Runs().all(), time.time()
    rows = {r["key"]: r for r in machines(runs)[2]}
    who, hist, home = rd.members(), history(runs), home_node()
    waves, at = [], max(now, t["begin"])
    for w, name in WAVES.items():
        x = fresh["waves"].get(w, {})
        mine = [rows[g["key"]] for g in who[w] if g["key"] in rows]
        begin, end = (t["test"], t["test_end"]) if w == "test" and now < t["begin"] else (t["begin"], t["end"])
        item = {"id": w, "name": T(name), "n": len(mine), "state": x.get("state") or ("none" if not mine else "wait"), "begin": x.get("start"),
                "end": x.get("end"), "run": x.get("run"), "bad": x.get("bad", []), "left": x.get("left", []), "why": x.get("why", ""), "done": len(x.get("done", [])),
                "keys": [r["key"] for r in mine], "plan": None}
        if item["state"] == "wait" or item["state"] == "busy":
            todo = [r for r in mine if reachable(r) and r["key"] not in x.get("done", [])]
            start = max(now, begin) if w == "test" and now < t["begin"] else at
            plan = forecast(todo, hist, cfg, start, rd.r["reboot"] or cfg["reboot"] == "if-needed", end)
            went = [p for p in plan if p["start"]]
            finish = max((p["end"] for p in went), default=start)
            item["plan"] = {"start": start, "end": finish, "late": [p["name"] for p in plan if not p["start"]],
                            "reboot": sum(p["reboot"] for p in plan), "n": len(plan), "items": went}
            if not (w == "test" and now < t["begin"]):
                at = finish
        waves.append(item)
    return {"set": rd.r, "state": state, "why": fresh["held"], "ok": fresh["ok"], "okay": fresh["okay"] and {k: fresh["okay"][k] for k in ("by", "at", "via")}, "month": t["month"], "title": round_title(t),
            "begin": t["begin"], "end": t["end"], "test": t["test"], "test_end": t["test_end"], "moved": t["month"] in st["moved"],
            "waves": waves, "home": home, "last": st["last"], "rest": rest_view(cfg), "skipped": [m for m in st["skip"] if m >= time.strftime("%Y-%m")],
            "always": [k for k, on in (("snapshot", cfg["snapshot"]), ("backup", cfg["backup_first"]), ("auto_rollback", cfg["auto_rollback"]), ("extras", set(EXTRAS) <= set(cfg["extras"])), ("apps", APPS in cfg["extras"]),
                                       ("reboot", cfg["reboot"] == "if-needed")) if on],
            **({"rehearse": rehearsal_view(rd, rows, who)} if rd.r["rehearse"] else {}), "defaults": ROUND, "mail": bool(cfg["notify"]), "after": rd.times(month_after(t["month"]), st)["begin"]}


def round_units():
    base = ETC / "systemd/system"
    return base / f"{NEW}-round.service", base / f"{NEW}-round.timer"


def round_sync(cfg=None):
    """Makes sure the timer matches the settings. Only on the node that maintains the cluster."""
    svc, tim = round_units()
    cfg = cfg or load_config()
    r = {**ROUND, **cfg["round"]}
    rehearse_sync(r)
    first = round_state()["copies"]
    if bool(first) != (r["on"] and r["rehearse"]):       # also when somebody switched it on through the API or in the file
        first = "" if first else rehearsals_from(Round(cfg), time.time())
        round_state(lambda s: s.update(copies=first))
    if not r["on"] or home_node():
        if tim.exists() or svc.exists():
            subprocess.run(["systemctl", "disable", "--quiet", "--now", tim.name], stderr=subprocess.DEVNULL)
            for f in (svc, tim):
                f.unlink(missing_ok=True)
            subprocess.run(["systemctl", "daemon-reload"])
        return
    when_ = cal_unit(["*-*-* " + r["from"]], cal_gap(range(7), r["from"]))
    want = {svc: "[Unit]\nDescription=nightshift patchronde\nWants=network-online.target\nAfter=network-online.target pve-guests.service\n\n"
                 f"[Service]\nType=oneshot\nTimeoutStartSec=infinity\nKillMode=process\nExecStart={sys.executable} -I {safe_script(public=False)} _round\n",
            tim: f"[Unit]\nDescription=nightshift patchronde\n\n[Timer]\n{when_}OnBootSec=5min\n\n[Install]\nWantedBy=timers.target\n"}
    if any(not f.exists() or f.read_text() != t for f, t in want.items()):
        for f, t in want.items():
            f.write_text(t)
        subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", "--quiet", tim.name], check=True)
    subprocess.run(["systemctl", "restart", tim.name], check=True)


def round_kick():
    subprocess.run(["systemctl", "start", "--no-block", round_units()[0].name], capture_output=True)


ROUND_ACTS = ("ok", "go", "again", "test", "pause", "resume", "skip", "unskip", "move")


def round_approve(month, seen, by):
    """Somebody who looked from a distance approves this result of the test group. It starts nothing: the round goes on at its own time."""
    rd, now = Round(), time.time()
    if not rd.r["on"]:
        raise Usage("de patchronde staat uit, zet hem eerst aan")
    if home_node():
        raise Usage(f"de patchronde loopt vanaf node {home_node()}, doe het daar")

    def change(s):
        t = rd.current(s, now)
        if month != t["month"]:
            raise Usage("de patchronde is van een andere maand")
        if s["month"] != month:
            s.update(month=month, waves={}, held="", ok=False, okay=None, early=0, told="")
        rd.lapse(s, t)
        if not rd.asks(s, t, now):
            raise Usage("de patchronde vraagt nu niet om akkoord")
        if rd.test(s, t, now) != seen:
            raise Usage("de uitslag van de testgroep is intussen anders, kijk eerst opnieuw")
        round_okay(s, by, "business", rd.work(t))
    round_state(change)
    round_kick()
    return f"akkoord gegeven voor patchronde {MAANDEN[int(month[5:]) - 1]}"


def okay_line(okay):
    """Who approved, for on the screen."""
    if not okay:
        return ""
    when = f"{day_name(okay['at'])} {hhmm(okay['at'])}"
    return f"Akkoord via het centraal overzicht van {okay['by']}, {when}\n" if okay["via"] == "business" else f"Akkoord van {okay['by']}, {when}\n"


def round_act(act, date=None, by="CLI"):
    """A choice by someone: approve, go ahead anyway, again, test group now, pause, resume, skip, another weekend."""
    rd, now = Round(), time.time()
    if not rd.r["on"]:
        raise Usage("de patchronde staat uit, zet hem eerst aan")
    if home_node():
        raise Usage(f"de patchronde loopt vanaf node {home_node()}, doe het daar")
    st = round_state()
    t = rd.current(st, now)
    same = st["month"] == t["month"]
    busy = same and any(x.get("state") == "busy" for x in st["waves"].values())
    new = dict(month=t["month"], waves={}, held="", ok=False, okay=None, early=0, told="")
    said = f"patchronde {MAANDEN[int(t['month'][5:]) - 1]}"
    if busy and act in ("again", "test", "skip", "move"):
        raise Usage("er loopt nu een golf, wacht die af of stop hem eerst")
    if act in ("go", "again", "test") and paused(rd.cfg):
        raise Usage("het cluster is gepauzeerd, hervat dat eerst")
    if act == "move":
        try:
            sat = time.mktime(time.strptime(date or "", "%Y-%m-%d"))
        except ValueError:
            raise Usage("geef de datum als 2027-01-23") from None
        if time.localtime(sat).tm_wday != 5 or sat + 86400 < now or sat > now + 80 * 86400 or not re.fullmatch(r"\d{4}-\d\d-\d\d", date):
            raise Usage("kies een zaterdag die nog komt")
        if same and any(x.get("runs") for w, x in st["waves"].items() if w != "test"):
            raise Usage("deze ronde is al begonnen")
        after = rd.times(month_after(t["month"]), st)["begin"]
        if sat + 86400 > after:         # otherwise the one of a month later lapses without anyone noticing
            raise Usage(f"dan is de volgende patchronde al ({day_name(after)}), kies een zaterdag daarvoor of sla deze over")

        def change(s):
            s["moved"] = {**{m: d for m, d in s["moved"].items() if m >= time.strftime("%Y-%m")}, t["month"]: date}
        done = f"{said} verplaatst naar {day_name(sat)}"
    elif act == "skip":
        def change(s):
            s["skip"] = sorted({*(m for m in s["skip"] if m >= time.strftime("%Y-%m")), t["month"]})
        done = f"{said} overgeslagen"
    elif act == "unskip":
        def change(s):
            s["skip"] = []
        done = "overgeslagen patchronde gaat toch door"
    elif act in ("pause", "resume"):
        def change(s):
            s["paused"] = act == "pause"
        done = "patchronde " + ("gepauzeerd" if act == "pause" else "hervat")
    elif act == "ok":
        def change(s):
            s.update({} if same else new)
            rd.lapse(s, t)          # otherwise it stays in the name of whoever approved the round as it was
            round_okay(s, by)
        done = f"akkoord gegeven voor {said}"
    elif act == "test":
        if now >= t["begin"] - 600:
            raise Usage("het weekend is al begonnen, de testgroep gaat dan vanzelf als eerste")

        def change(s):
            s.update({} if same else new)
            s["waves"].pop("test", None)
            s.update(early=now, held="", told="")
        done = "testgroep nu begonnen"
    else:
        if not same or not st["held"]:
            raise Usage("de patchronde staat niet stil")

        def change(s):
            for x in s["waves"].values():
                if act == "again" and x.get("state") == "bad":
                    x.update(state=None, only=[*x.get("bad", []), *x.get("left", [])] or None)
                    if now < t["begin"]:
                        s["early"] = now
                elif act == "go" and x.get("state") == "bad" and x.get("left"):       # going on: also for whoever did not get a turn
                    x.update(state=None, only=x["left"])
            s.update(held="", told="")
            if act == "go":
                rd.lapse(s, t)
                round_okay(s, by)
        done = f"{said}: " + ("opnieuw proberen" if act == "again" else "toch doorgaan")
    round_state(change)
    if act not in ("pause", "skip", "move") or act == "move" and time.strftime("%Y-%m-%d") in (date, time.strftime("%Y-%m-%d", time.localtime(sat + 86400))):
        round_kick()
    return done


def round_set(values):
    """Writes settings of the round in the file of the cluster."""
    days = {k: v for k, v in values.items() if k == "test_days"}
    before, _ = settings_write(lambda now: {"round": {**(now.get("round") or {}), **{k: v for k, v in values.items() if k not in days}}, **days})
    round_changed(before.get("round") or {})


def round_changed(was, cfg=None):
    """After a change (was: the settings of the round before it): update the timer and remember since when the round is on."""
    cfg = cfg or load_config()
    was, now = {**ROUND, **was}, {**ROUND, **cfg["round"]}
    if now["on"] and not was["on"]:
        round_state(lambda s: s.update(since=time.time(), paused=False))
    round_sync(cfg)


def cmd_round_tick(argv):
    PATIENCE["most"] = 120      # a wave that updated the hosts restarts /etc/pve as well, and the timer only comes back tomorrow
    return Round().tick()


def cmd_round(argv):
    words = {"on": None, "off": None, "goedkeuren": "ok"}
    if argv and argv[0] in ("on", "off", "set"):
        p = parser("round")
        p.add_argument("--week", type=int)
        p.add_argument("--after", type=int)
        for k in ("from", "to", "test-to", "mail", "rehearse-from", "rehearse-until"):
            p.add_argument(f"--{k}", dest=k.replace("-", "_"))
        p.add_argument("--test-days", type=int)
        for k in ("hosts", "approve", "snapshot", "backup", "reboot", "auto-rollback", "extras", "apps", "ahead", "rehearse"):
            p.add_argument(f"--{k}", dest=k.replace("-", "_"), choices=("on", "off"))
        a = vars(p.parse_args(argv[1:]))
        if a["rehearse"] == "on":
            raise Usage("vanzelf proberen voor elke ronde hoort bij Nightshift Business en zet je daar aan. Met de hand kan altijd: nightshift rehearse ID")
        if home_node():
            raise Usage(f"node {home_node()} houdt dit cluster bij, stel de patchronde daar in")
        values = {k: v == "on" if isinstance(ROUND.get(k), bool) else v for k, v in a.items() if v is not None}
        if "week" in values and values.setdefault("after", 0):
            raise Usage("kies --week of --after, niet allebei")
        round_set({**values, **({} if argv[0] == "set" else {"on": argv[0] == "on"})})
        if argv[0] == "off":
            print("Patchronde staat uit.")
            return 0
        argv = []
    if argv:
        act = words.get(argv[0], argv[0])
        if act not in ROUND_ACTS or len(argv) > 1 + (act == "move"):
            raise Usage("gebruik: nightshift round, of round met on, off, set, " + ", ".join(ROUND_ACTS[:-1]) + " of move 2027-01-23")
        done = round_act(act, argv[1] if len(argv) > 1 else None)
        print(done[0].upper() + done[1:] + ".")
        return 0
    v, on = round_view(), colors()
    if v["state"] == "off":
        print("De patchronde staat uit. Aanzetten: nightshift round on")
        return 0
    say = {"paused": "gepauzeerd", "busy": "bezig", "held": f"staat stil: {v['why']}", "approve": "wacht op akkoord", "wait": "gepland"}[v["state"]]
    if now := paused(load_config()):
        print(rest_line(now), end="\n\n")
    print(f"{paint(T(v['title']), 'bold', on)}, {day_name(v['begin'])} {hhmm(v['begin'])} tot {day_name(v['end'])} {hhmm(v['end'])}\nStand: {say}\n{okay_line(v['okay'])}")
    look = {"ok": ("✔", "green", "klaar"), "late": ("!", "yellow", "niet alles op tijd"), "bad": ("✘", "red", "ging mis"), "busy": ("▸", "blue", "bezig"),
            "none": ("–", "dim", "geen machines"), "wait": ("·", "dim", "gepland")}
    for w in v["waves"]:
        mark, col, text = look[w["state"]]
        p = w["plan"]
        if p and w["state"] == "wait" and p["n"]:
            text = f"{day_name(p['start'], True)} {hhmm(p['start'])}, klaar rond {hhmm(p['end'])}" + (f", {len(p['late'])} passen niet meer" if p["late"] else "")
        elif w["state"] == "none" and w["n"]:
            text = f"overgeslagen: {w['why']}"
        elif w["begin"] and w["end"]:
            text += f", {hhmm(w['begin'])} tot {hhmm(w['end'])}"
        print(Said(f"  {paint(mark, col, on)} {T(w['name']):<15}{w['n']:>4}  {T(text)}"))
    if v.get("rehearse"):
        n = {k: sum(x["s"] in k for x in v["rehearse"]["rows"]) for k in (("good",), ("bad", "unknown"), ("wait",), ("never", "go"))}
        print(Said(f"\n  {T('Op een kopie geprobeerd')}: " + ", ".join(f"{c} {T(t)}" for c, t in zip(n.values(), ("goed", "wacht op jou", "nog niet", "gaat zonder mee")) if c) + f"\n  {T('Alles daarover')}: nightshift rehearse"))
    if not next(w["n"] for w in v["waves"] if w["id"] == "test"):
        print("\nEr is nog geen testgroep. Zet in Proxmox de tag canary op een paar machines die kapot mogen.")
    if v["state"] == "held":
        print("\n  nightshift round again     opnieuw proberen wat misging\n  nightshift round go        toch doorgaan met de rest")
    elif v["state"] == "approve":
        print("\n  nightshift round ok        akkoord, begin maar")
    return 0
