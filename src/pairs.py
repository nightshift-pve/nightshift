# ------------------------------------------------------------------ pairs
PULSE_FILE = LOGDIR / "tweelingen.json"      # {machine: what was running there when all was well}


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
        return {k: sorted(set(re.findall(rf"^{k}=(\S+)", r.out, re.M))) for k in ("port", "unit")}

    def remember(self, key, change):
        with self.pulses:
            d = small_file(PULSE_FILE)
            d[key] = change(d.get(key) or {})
            with contextlib.suppress(OSError):
                write_atomic(PULSE_FILE, json.dumps(d))

    def ill(self, g):
        """What is wrong there, compared with when all was well; nothing if it is fine or nobody can tell."""
        if g.kind != "ext":
            if not g.reload():
                return ""
            if not g.node.online:
                return f"staat op {g.node.name}, en die is offline"
            if g.status == "stopped":
                return "staat uit" if str(g.conf.get("onboot", "0")) == "1" else ""      # not meant to be on: no help to anyone
        old = small_file(PULSE_FILE).get(g.key) or {}
        now = self.pulse(g, renew=bool(old))
        if now is None:
            return "geeft geen antwoord" if old and not g.ha and (g.kind != "vm" or g.agent_on or g.ssh) else ""
        gone = {k: [x for x in old.get(k, []) if x not in now[k]] for k in now}
        if not any(gone.values()):
            # Only what was there twice counts: some programs take another port every time
            self.remember(g.key, lambda o: {k: sorted({*o.get(k, []), *(set(now[k]) & set(o.get(f"{k}2", [])))}) for k in now} | {f"{k}2": now[k] for k in now})
            return ""
        self.remember(g.key, lambda o: {**o, "since": o.get("since") or time.time()})
        day = time.strftime("%d-%m", time.localtime(old.get("since") or time.time()))
        return f"mist poort {gone['port'][0]} sinds {day}" if gone["port"] else f"mist service {gone['unit'][0]} sinds {day}"

    def spare(self, job):
        """Before anything changes: is there another one that works? Whoever names a machine decides for themselves."""
        if self.mode not in ("run", "reboot", "remove", "upgrade") or not self.cfg["pair_check"] or job.t.key in self.plan.get("named", []):
            return False
        g, (tagged, line) = job.t, self.mates(job.t)
        if not (tagged or line) or g.kind != "ext" and (not g.reload() or not g.node.online or g.status != "running"):
            return False
        self.set(job, phase="de andere van het paar nakijken")
        job.ill = self.ill(g)
        if job.ill:             # broken itself too: nothing left to spare
            return False
        bad = {g.key: (g, why) for g in [*tagged, *line] if (why := self.ill(g))}
        # The same tag: someone said they belong together. Names in a row: only when none of the others is left
        stop = next((bad[g.key] for g in tagged if g.key in bad), None) or (next(iter(bad.values())) if line and all(g.key in bad for g in line) else None)
        if not stop:
            return False
        first = next((j for j in self.jobs if j.t.key == stop[0].key), None)
        if first and not first.d["result"] and not job.waited:
            job.waited = True                   # that one goes first, maybe this repairs it
            return True
        raise Skip(f"niet aangeraakt, want {stop[0].name} {stop[1]}")

    def fine(self, job):
        """After a look or a good update: remember how it runs when all is well."""
        if job.t.kind == "host" or not self.cfg["pair_check"] or job.d["result"] not in ("ok", "uptodate") or not any(self.mates(job.t)):
            return
        if self.mode == "check" or job.ill:
            why = self.ill(job.t)
            if why:
                self.warn(job, f"een van een paar, en deze {why}")
        elif now := self.pulse(job.t):          # it was well, or someone chose it by name: this is how it should be from now on
            self.remember(job.t.key, lambda o: {**now, **{f"{k}2": now[k] for k in now}})
