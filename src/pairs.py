# ------------------------------------------------------------------ pairs
PULSE_FILE = LOGDIR / "tweelingen.json"      # {machine: what was running there when all was well}


def lone(tagged, line, bad):
    """The first one that leaves the other alone. The same tag: someone said they belong together. Names in a row: only when none of the others is left."""
    return next((bad[g.key] for g in tagged if g.key in bad), None) or (next(iter(bad.values())) if line and all(g.key in bad for g in line) else None)


def missing(miss, since):
    return f"{miss} sinds {time.strftime('%d-%m', time.localtime(since))}"


def pair_trouble(rows, inv, keys):
    """For the window before a run, from what is already known: [{name, key, by, why}], where 'by' is the other one that is not well."""
    known, info = small_file(PULSE_FILE), {g["key"]: g for g in inv}
    down, ha = {g["name"] for g in inv if g["kind"] == "host" and not g["online"]}, ha_guests()
    def why(r):
        if r["node"] in down:
            return f"staat op {r['node']}, en die is offline"
        if r["t"] == "staat uit":
            return "staat uit" if info[r["key"]].get("onboot") or r["key"] in ha else ""
        k = known.get(r["key"]) or {}
        return missing(k["miss"], k["since"]) if k.get("since") and k.get("miss") else ""
    guests = [types.SimpleNamespace(**{**r, "why": why(r)}) for r in rows if r["kind"] != "host"]
    sets = {}
    for g in guests:
        for x in g.group:
            sets.setdefault(x, []).append(g)
    sets = {x: L for x, L in sets.items() if any(g.why for g in L)}         # where all is well there is nothing to say
    out = []
    for g in guests:
        if g.key not in keys or g.why or not any(x in sets for x in g.group):
            continue
        tagged, line = ({o.key: o for x in g.group if x.startswith("group-") == t for o in sets.get(x, []) if o is not g} for t in (True, False))
        tagged, line = list(tagged.values()), [o for k, o in line.items() if k not in tagged]
        stop = lone(tagged, line, {o.key: (o, o.why) for o in [*tagged, *line] if o.why})
        if stop:
            out.append({"key": g.key, "name": g.name, "by": stop[0].name, "why": stop[1]})
    return out


class Pairs:
    """Two machines that do the same work. If one of them is already broken, the other is all there is: it stays as it is."""

    def mates(self, t):
        """The others in the cluster that do the same work, switched on or meant to be on."""
        tag = lambda g: {x for x in g.tags if x.startswith("group-")}
        mine, line = tag(t), series(t)
        others = [g for g in [*self.cluster.guests, *(j.t for j in self.jobs if j.t.kind == "ext")] if g.key != t.key and not getattr(g, "template", False)]
        return [g for g in others if tag(g) & mine], [g for g in others if series(g) & line and not tag(g) & mine]

    def pulse(self, g, renew=False):
        """What runs there now: ports and services. None when it gives no answer."""
        if g.ha or (g.kind == "vm" and not g.agent_on and not g.ssh):
            return None
        g.win = g.win or g.os == "windows"
        r = g.agent("pulse", timeout=60)
        if renew and "pulse=1" not in r.out:      # it may still have the agent of an older version
            with contextlib.suppress(Fail, Skip):
                g.install_agent()
                r = g.agent("pulse", timeout=60)
        if r.rc or "pulse=1" not in r.out:
            return None
        said = "\n".join(printable(x) for x in r.out.splitlines())          # these names come from inside the machine
        return {k: sorted({x[:120] for x in re.findall(rf"^{k}=(\S+)", said, re.M)}) for k in ("port", "unit")}

    def remember(self, key, change):
        with self.pulses:
            d = small_file(PULSE_FILE)
            d[key] = change(d.get(key) or {})
            with contextlib.suppress(OSError):
                write_atomic(PULSE_FILE, json.dumps(d))

    def ill(self, g):
        """(what is wrong there, compared with when all was well; can nobody tell?)"""
        if g.kind != "ext":
            if not g.reload():
                return "", True
            if not g.node.online:
                return f"staat op {g.node.name}, en die is offline", False
            if g.status == "stopped":
                return "staat uit" if str(g.conf.get("onboot", "0")) == "1" or g.key in ha_guests() else "", False      # not meant to be on: no help to anyone
        old = small_file(PULSE_FILE).get(g.key) or {}
        now = self.pulse(g, renew=bool(old))
        if now is None:
            if g.ha or g.kind == "vm" and not g.agent_on and not g.ssh:
                return "", True
            return ("geeft geen antwoord", False) if old else ("", True)
        gone = {k: [x for x in old.get(k, []) if x not in now[k] and x == printable(x)[:120]] for k in now}
        if not any(gone.values()):
            # Only what was there twice counts: some programs take another port every time
            self.remember(g.key, lambda o: {k: sorted({*o.get(k, []), *(set(now[k]) & set(o.get(f"{k}2", [])))}) for k in now} | {f"{k}2": now[k] for k in now})
            return "", False
        miss = f"mist poort {gone['port'][0]}" if gone["port"] else f"mist service {gone['unit'][0]}"
        since = old.get("since") or time.time()
        self.remember(g.key, lambda o: {**o, "since": since, "miss": miss})
        return missing(miss, since), False

    def spare(self, job):
        """Before anything changes: is there another one that works? Whoever names a machine decides for themselves, but the report says so."""
        if self.mode not in ("run", "reboot", "remove", "upgrade") or not self.cfg["pair_check"]:
            return False
        named = job.t.key in self.plan.get("named", []) and self.plan.get("by") != ROUND_BY      # the round names every machine itself
        g, (tagged, line) = job.t, self.mates(job.t)
        if not (tagged or line) or g.kind != "ext" and (not g.reload() or not g.node.online or g.status != "running"):
            return False
        self.set(job, phase="de andere van het paar nakijken")
        ill, doubt = self.ill(g)
        if not named:           # by name it is meant to be like this: afterwards that is how it should be
            job.ill = ill
        if ill or doubt:        # broken itself too, or it cannot be reached at all: nothing left to spare
            return False
        state = {g.key: (g, *self.ill(g)) for g in [*tagged, *line]}
        stop = lone(tagged, line, {k: (g, why) for k, (g, why, _) in state.items() if why})
        if not stop:
            unsure = lone(tagged, line, {k: (g, why) for k, (g, why, doubt) in state.items() if why or doubt})
            if unsure and self.cfg["pair_strict"] and not named:
                raise Skip(f"niet aangeraakt, niet te zien of {unsure[0].name} goed draait")
            if unsure:
                self.tell(job, f"niet te zien of {unsure[0].name} goed draait")
            return False
        if named:
            self.tell(job, f"zelf gekozen, terwijl {stop[0].name} {stop[1]}")
            return False
        first = next((j for j in self.jobs if j.t.key == stop[0].key), None)
        if first and not first.d["result"] and not job.waited:
            job.waited, job.behind = True, first        # that one goes first, maybe this repairs it
            return True
        raise Skip(f"niet aangeraakt, want {stop[0].name} {stop[1]}")

    def tell(self, job, text):
        job.early = [text]
        self.warn(job, text)

    def fine(self, job):
        """After a look or a good update: remember how it runs when all is well."""
        if job.t.kind == "host" or not self.cfg["pair_check"] or job.d["result"] not in ("ok", "uptodate") or not any(self.mates(job.t)):
            return
        if self.mode not in ("run", "reboot", "remove", "upgrade") or job.ill:      # only those looked at it beforehand
            why = self.ill(job.t)[0]
            if why:
                self.warn(job, f"een van een paar, en deze {why}")
        elif now := self.pulse(job.t):          # it was well, or someone chose it by name: this is how it should be from now on
            self.remember(job.t.key, lambda o: {**now, **{f"{k}2": now[k] for k in now}})
