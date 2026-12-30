class HomeAssistant:
    """Home Assistant OS has no package manager. Everything goes through ha, its own command that is already in there."""
    PARTS = {"supervisor": ("Supervisor", "supervisor"), "core": ("Core", "homeassistant"), "os": ("OS", "hassos")}
    ORDER = ("supervisor", "addon", "core", "os")       # Supervisor first, Home Assistant itself requires that; the OS asks for a restart

    def __init__(self, worker, job):
        self.w, self.job, self.g = worker, job, job.t

    @staticmethod
    def read(r):
        """The answer of ha: {"result": "ok", "data": {...}}."""
        try:
            d = json.loads(r.out[r.out.index("{"):])
            ok, data, why = d.get("result") == "ok", d.get("data"), d.get("message")
        except (ValueError, AttributeError):
            raise no_answer(Fail(f"Home Assistant geeft geen antwoord: {printable(r.error)[:300]}"), r)
        if not ok:
            raise Fail(f"Home Assistant meldt: {printable(str(why or 'onbekende fout'))[:300]}")
        return data if isinstance(data, dict) else {}

    def ask(self, *args, timeout=60):
        return self.read(self.g.exec(["ha", *args, "--raw-json"], timeout=timeout))

    def calm(self, limit):
        """Waits until the Supervisor has finished starting."""
        end = time.time() + (limit * self.g.pace if POLL >= 1 else 12)
        while True:
            try:
                d = self.ask("info")
                if d.get("state", "running") == "running" or time.time() > end:
                    return d
            except Fail:
                if time.time() > end:
                    raise
            self.w.still(self.job)
            time.sleep(max(POLL, 0.1) * 3)
            self.w.follow(self.job)

    def look(self):
        """(what is ready, is a restart pending, does this version know that a restart can be separate)"""
        found, osinfo = [], self.ask("os", "info")
        for u in self.ask("available-updates").get("available_updates") or []:
            kind, new = str(u.get("update_type")), printable(str(u.get("version_latest")))[:40]
            slug = str(u.get("panel_path") or "").rsplit("/", 1)[-1]
            if kind in self.PARTS:
                found.append((kind, kind, self.PARTS[kind][0], new))
            elif kind in ("addon", "app") and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", slug):
                found.append(("addon", slug, printable(str(u.get("name") or slug))[:40], new))
        waits = osinfo.get("version_pending")
        found = [f for f in found if f[0] != "os" or f[3] != waits]
        return sorted(found, key=lambda f: self.ORDER.index(f[0])), bool(waits), "version_pending" in osinfo

    @staticmethod
    def names(items):
        text = [f"{i[2]} {i[3]}" for i in items[:5]]
        return ", ".join(text) + (f" (+{len(items) - 5})" if len(items) > 5 else "")

    def do(self, *args):
        """Starts a command that may take long and keeps asking whether it is done. Without contact, what is on it afterwards counts."""
        g, job, limit = self.g, self.job, duration(self.w.cfg["timeout"])
        job.patience, job.touched = limit + 900, True
        r = g.node.run(["qm", "guest", "exec", g.key, "--synchronous", "0", "--", "ha", *args, "--raw-json"], timeout=60 * g.pace)
        m = re.search(r'"pid"\s*:\s*(\d+)', r.out)
        if not m:
            raise no_answer(Fail(f"opdracht start niet: {r.error}"), r)
        end, lost = time.time() + limit, None
        while time.time() < end:
            time.sleep(max(POLL, 0.1) * 3)
            self.w.still(job)
            r = g.node.run(["qm", "guest", "exec-status", g.key, m[1]], timeout=30 * g.pace)
            try:
                d = json.loads(r.out)
            except ValueError:
                lost = lost or time.time()
                self.w.follow(job)
                if time.time() - lost > (300 * g.pace if POLL >= 1 else 8):
                    return "geen contact meer tijdens het bijwerken"
                continue
            lost = None
            if d.get("exited"):
                try:
                    self.read(Result(int(d.get("exitcode", 1)), d.get("out-data", ""), d.get("err-data", "")))
                except Fail as e:
                    return str(e)
                return ""
        job.adrift = True
        raise Fail(f"duurt langer dan {self.w.cfg['timeout']}; de update loopt in de guest nog door")

    def there(self, item, was):
        """Is the new version really on it now?"""
        kind, slug, _, new = item
        if kind == "addon":
            return not any(i[1] == slug and i[3] == new for i in self.look()[0])
        info = self.ask("info")
        if kind == "os" and self.ask("os", "info").get("version_pending") == new:
            return True
        return str(info.get(self.PARTS[kind][1])) == new and str(new) != was

    def one(self, item):
        """Updates one part. Returns the error, or nothing."""
        kind, slug, name, new = item
        was = str(self.ask("info").get(self.PARTS[kind][1])) if kind != "addon" else ""
        self.w.set(self.job, phase=f"{name} bijwerken")
        self.w.log(self.job, f"{name}: {was + ' -> ' if was else ''}{new}")
        why = self.do(*(["addons", "update", slug] if kind == "addon" else [kind, "update"]))
        if why:
            self.w.log(self.job, why)
        # The Supervisor restarts itself, and an older OS the whole machine: then the answer is gone for a moment
        end = time.time() + ((900 if kind == "os" else 300) * self.g.pace if POLL >= 1 else 12)
        while True:
            try:
                if self.there(item, was):
                    self.calm(300)
                    return ""
            except Fail:
                pass
            if time.time() > end or (why and kind in ("core", "addon")):
                return why or "de nieuwe versie staat er nog niet op"
            self.w.still(self.job)
            time.sleep(max(POLL, 0.1) * 5)
            self.w.follow(self.job)

    def sick(self):
        """What Home Assistant itself reports as unhealthy."""
        try:
            return {printable(str(x))[:60] for x in self.ask("resolution", "info").get("unhealthy") or []}
        except Fail as e:
            self.w.log(self.job, str(e))
            return None

    def health(self):
        try:
            self.calm(1)
            self.ask("core", "stats")
        except Fail as e:
            return Result(0, f"health=bad\nwarn={e}\n")
        return Result(0, "health=ok\n")

    def reboot(self):
        """Lets Home Assistant shut itself down properly. The answer may get lost through the restart."""
        r = self.g.exec(["ha", "host", "reboot", "--raw-json"], timeout=90)
        if '"error"' in r.out:
            self.read(r)

    def run(self):
        w, job, g = self.w, self.job, self.g
        if w.mode in ("repair", "remove"):
            raise Skip("Home Assistant kun je alleen controleren, bijwerken en herstarten")
        if w.mode == "run" and w.own(g).get("security_only"):
            raise Skip("Home Assistant kent geen aparte beveiligingsupdates: werk deze machine gewoon bij")
        self.calm(120)
        if w.mode == "reboot":
            self.restart_only()
            return
        if w.mode == "run":
            w.set(job, phase="updates zoeken")
            try:
                self.ask("refresh-updates", timeout=180)
            except Fail as e:       # then what Home Assistant saw last counts
                w.log(job, str(e))
            self.calm(300)
        else:
            w.safety(job, dry=True)
            w.works_before(job)
            w.set(job, phase="controleren")
        todo, waits, apart = self.look()
        for i in todo:
            w.log(job, f"update: {i[2]} {i[3]}")
        if w.mode == "check":
            w.set(job, result="ok" if todo else "uptodate", updated=len(todo), reboot=waits,
                  msg=f"{len(todo)} updates beschikbaar" + (f", {self.names(todo)}" if todo else ""))
            return
        restart = w.may_reboot(job)
        held = [i for i in todo if i[0] == "os" and not (restart or apart)]     # an older system restarts by itself right after this
        todo = [i for i in todo if i not in held]
        if held:
            w.warn(job, "de OS-update herstart Home Assistant meteen, zet daarvoor herstarten aan")
        if not todo and not (waits and restart):
            if held:        # nothing done and something is still ready: then this counts as looking, otherwise it seems completely up to date
                w.set(job, result="ok", look=True, msg=f"{len(held)} updates beschikbaar, {self.names(held)}", reboot=waits)
            else:
                w.set(job, result="uptodate", msg=w.backup_anyway(job), reboot=waits)
            return
        snap, before = w.safety(job), self.sick()
        w.works_before(job)
        done, bad = [], []
        for item in todo:
            w.still(job)
            why = self.one(item)
            (bad if why else done).append(item)
            w.set(job, updated=len(done), changed=True)
            if why:
                w.warn(job, f"{item[2]} niet bijgewerkt: {why}")
                if item[0] == "supervisor":
                    break       # Home Assistant refuses the rest then anyway
        waits = self.look()[1]
        w.set(job, reboot=waits)
        res = "failed" if bad else "ok"
        if waits and restart and not bad:
            res = w.reboot(job) or res
        w.set(job, phase="nacontrole")
        for x in sorted((self.sick() or set()) - before) if before is not None else ():     # unknown before: then nothing can be called new
            w.warn(job, f"Home Assistant meldt sinds de update een probleem: {x}")
            res = "unhealthy" if res == "ok" else res
        if res == "ok" and done:
            res = w.works_after(job) or res
        if bad:                     # Home Assistant puts the previous version back by itself; if it does not run after that, more is wrong
            d, warns = w.parse(self.health().out)
            for x in warns:
                w.warn(job, x)
            res = res if d.get("health") == "ok" else "unhealthy"
        msg = f"{len(done)} updates" + (f", {self.names(done)}" if done else "")
        if bad:
            msg = f"niet bijgewerkt: {self.names(bad)}"
        w.set(job, result=res, msg=msg)
        if res == "unhealthy":
            w.undo_if_bad(job, snap, res)

    def restart_only(self):
        w, job = self.w, self.job
        if not self.look()[1] and not w.cfg["always"] and job.t.key not in w.cfg.get("also", ()):
            w.set(job, result="uptodate", msg="herstart is niet nodig")
            return
        begin = time.time()
        res = w.reboot(job)
        w.set(job, result=res or "ok", msg="herstart, maar niet alles draait weer, zie LET OP" if res
              else f"herstart en gecontroleerd in {clock(time.time() - begin)}")
