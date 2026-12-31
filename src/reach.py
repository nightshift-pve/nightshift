class Reach:
    """Gets into a machine: turn it on, wait for it, arrange the guest agent, and leave it the way it was."""

    @staticmethod
    def wait_ready(g, limit):
        end = time.time() + limit * g.pace
        while True:
            if g.kind == "vm" and not (g.ssh and g.os != "windows"):
                r = g.node.run(["qm", "guest", "cmd", g.key, "ping"], timeout=15 * g.pace)
            else:
                r = g.exec(["sh", "-c", "exit 0"], timeout=15)
            if r.rc == 0:
                return
            if time.time() > end:
                raise Fail(f"gestart, maar niet bereikbaar: {r.error}")
            g.reload()
            time.sleep(max(POLL, 1))

    @staticmethod
    def is_on(g):
        """None when the node does not say."""
        with contextlib.suppress(Fail):
            return g.refresh_status() == "running"
        return None

    def came_on(self, g, limit):
        """Like is_on, but a start that is still going on gets the time to finish."""
        end = time.time() + limit * min(POLL, 1)
        while not (on := self.is_on(g)) and time.time() < end:
            time.sleep(POLL * 5)
        return on

    def guest_on(self, job, look=False):
        g = job.t
        booted = False
        if g.refresh_status() != "running":
            if not self.cfg["check_stopped" if self.mode == "check" else "start_stopped"] or self.mode == "reboot" or g.status != "stopped":
                raise Skip("staat uit" if g.status == "stopped" else f"status is {g.status}")
            if self.mode == "check" and not look:
                return self.look_inside(job)
            self.set(job, phase="starten")
            job.touched = True
            self.woken(g.key, True)
            r = g.node.run([g.tool, "start", g.key], timeout=300)
            slow = r.rc == 124              # no answer in time is not the same as not started
            job.patience = max(job.patience, 1200 if slow else 0)
            on = True if r.rc == 0 else self.came_on(g, 600 if slow else 0)
            if not on:
                if on is None or slow:      # it may still come on: a next run turns it off then
                    self.woken(g.key, True, 1800)
                    self.warn(job, "gaat misschien nog aan, een volgende run zet hem dan weer uit")
                else:
                    self.woken(g.key, False)
                raise Fail(f"starten mislukt: {r.error}")
            with contextlib.suppress(OSError):
                self.woken(g.key, True)     # and this is how long starting took
            booted = True
            self.set(job, booted=True)
        try:
            if booted:
                self.wait_ready(g, 900 if g.os == "windows" else 240)
            self.guest_running(job)
        finally:
            if booted and (job.gone or job.adrift):     # stays in the list: a next run turns it off once nothing is going on there
                self.warn(job, "blijft aan staan, want er kan nog een update lopen")
            elif booted:
                self.set(job, phase="weer uitzetten")
                # Windows finishes updates while shutting down
                wait = (3600 if g.win else 180) * g.pace
                job.patience = wait + 60
                self.follow(job)
                r = g.node.run([g.tool, "shutdown", g.key, "--timeout", str(wait)], timeout=wait + 60)
                if r.rc == 0:       # otherwise it stays in the list, and a next run tries once more
                    self.woken(g.key, False)
                else:
                    self.warn(job, f"kon niet weer worden uitgezet: {r.error}")

    def woken(self, key, on, more=0):
        """Remembers which machines are on for this run only, so that a next run can turn them off when this one is broken off.
        A machine that is slow to start came on somewhere between the first and the last time; more: seconds it may still take."""
        with self.os_lock, contextlib.suppress(*(() if on else (OSError,))):       # forgetting may fail: then the next run looks again
            d, now = noted("gewekt.json"), time.time()
            old = d.pop(key, None) or {}
            at = old.get("at", now) if old.get("run") == self.dir.name else now
            write_atomic(LOGDIR / "gewekt.json", json.dumps({**d, key: {"at": at, "till": now + more, "run": self.dir.name}} if on else d))

    def back_to_sleep(self):
        """What an earlier run turned on only to look at it, and never turned off again. Not if somebody turned it on again since."""
        for key, d in noted("gewekt.json").items():
            with contextlib.suppress(Fail, Skip, OSError, ValueError):      # one that does not answer does not keep the others on
                self.sleep_again(key, d)

    def back_awake(self):
        """What was running and went off to be put back, by a run that never got to turning it on again. After two days it is off because somebody wants that."""
        for key, d in noted(BACK_ON).items():
            g = next((g for g in self.cluster.guests if g.key == key), None)
            with contextlib.suppress(Fail, Skip, OSError, ValueError, TypeError):
                if g and (not g.node.online or g.conf.get("lock")):
                    continue        # a next time
                if g and time.time() - float(d.get("at") or 0) < 2 * 86400 and g.refresh_status() == "stopped":
                    r = g.node.run([g.tool, "start", g.key], timeout=300)
                    said = f"{g.name}: weer aangezet, stond nog uit van een run die bij het terugzetten is afgebroken" if r.rc == 0 else f"{g.name}: staat uit na afgebroken terugzetten, en aanzetten mislukt: {r.error}"
                    self.log(None, said)
                    with contextlib.suppress(Exception):
                        notify(self.cfg["notify"], {"run": "", "jobs": []}, said, "Een machine stond nog uit")
                back_on(key, False)

    def sleep_again(self, key, d):
        g = next((g for g in self.cluster.guests if g.key == key), None)
        if d.get("run") == self.dir.name or (g and not g.node.online):
            return
        if g and g.conf.get("lock"):
            return        # a next time
        at, till = float(d.get("at") or 0), float(d.get("till") or d.get("at") or 0)
        if not g or g.refresh_status() != "running":
            if not g or time.time() > till:
                self.woken(key, False)
            return
        up = (g.node.api(f"/nodes/{g.node.name}/{'lxc' if g.kind == 'lxc' else 'qemu'}/{g.id}/status/current") or {}).get("uptime", 0)
        if not at - 180 <= time.time() - float(up) <= till + 180:
            self.woken(key, False)
            return
        if g.kind == "vm" and g.os == "windows":
            g.win = True
            g.install_agent()
        r = g.agent("poll", "0")
        if r.rc in (124, 255) or self.parse(r.out)[0].get("state") == "running":     # an update goes on in there, or nobody can tell: a next time
            return
        r = g.node.run([g.tool, "shutdown", g.key, "--timeout", "180"], timeout=240)
        self.woken(key, False)
        self.log(None, f"{g.name}: weer uitgezet, stond nog aan van een run die is afgebroken" if r.rc == 0 else f"{g.name}: uitzetten mislukt: {r.error}")

    def arrange_agent(self, job):
        """Gets the guest agent of a VM working and then looks right away at what is ready in that machine."""
        g = job.t
        g.refresh_status()
        self.set(job, phase="guest agent nakijken")
        p = agent_plan(g)
        if not p:
            self.set(job, result="uptodate", msg="werkt al")
            return
        self.log(job, p["wat"])
        if p["how"] == "ssh" and g.status == "running":
            self.set(job, phase="guest agent installeren")
            job.touched, job.patience = True, 900
            r = g.exec(["sh", "-c", AGENT_INSTALL], timeout=900)
            self.log(job, r.out + r.err)
            if r.rc:
                raise Fail(f"installeren via SSH mislukt: {r.error}")
        if p["iso"]:
            slot, old = cd_slot(g)
            lent = lent_cds().get(g.key)
            if lent and lent[0] == slot and old.split(",")[0] == lent[2]:      # the virtio CD is still in: remember what was in there first
                old = lent[1]
            r = g.node.run(["qm", "set", g.key, f"--{slot}", f"{p['iso']},media=cdrom"], timeout=120)
            if r.rc:
                raise Fail(f"virtio-cd past niet in het cd-station: {r.error}")
            with self.os_lock:
                write_atomic(LOGDIR / "virtio-cd.json", json.dumps({**lent_cds(), g.key: [slot, old, p["iso"]]}))
            self.log(job, f"{p['iso']} ligt in cd-station {slot}")
        if p["set"]:
            rest = [x for x in g.conf.get("agent", "").split(",") if "=" in x and not x.startswith("enabled=")]
            r = g.node.run(["qm", "set", g.key, "--agent", ",".join(["enabled=1", *rest])], timeout=120)
            if r.rc:
                raise Fail(f"de optie is niet te zetten: {r.error}")
            self.log(job, "optie guest agent staat aan in Proxmox")
        if g.status != "running":
            raise Skip("staat uit")
        if p["uit"] and self.cfg.get("restart_now"):
            # A new device, and so the agent, only appears after really turning off and on; that is exactly what qm reboot does
            self.set(job, phase="uit en weer aan")
            job.touched, job.patience = True, 700
            r = g.node.run(["qm", "reboot", g.key, "--timeout", "300"], timeout=660)
            if r.rc:
                raise Fail(f"de machine sluit zelf niet af, zet hem zelf een keer uit en weer aan: {r.error}")
        elif p["uit"] and p["how"] != "ssh":
            raise Skip("guest agent staat uit. De optie is gezet en werkt zodra de VM uit en weer aan is geweest")
        if p["how"] != "ssh" or p["uit"] and self.cfg.get("restart_now"):
            self.set(job, phase="wacht op guest agent")
            g.reload()
            try:
                self.wait_ready(g, (240 if p["zelf"] else 30) if POLL >= 1 else 2)
            except Fail:
                raise Skip(f"guest agent reageert niet: geef in de machine: {AGENT_LINUX}" if g.os != "windows" else
                           f"guest agent reageert niet: open in Windows op de virtio-cd {AGENT_WINDOWS}" if p["iso"] else "guest agent reageert niet") from None
        self.log(job, "guest agent werkt")
        look = copy.copy(self)
        look.mode = "check"
        self.set(job, look=True)
        look.guest_running(job)

    def return_cd(self, job):
        """The agent works: the virtio CD may leave the CD drive again."""
        g = job.t
        slot, old, iso = lent_cds().get(g.key) or ("", "", "")
        if not slot:
            return
        if g.conf.get(slot, "").split(",")[0] == iso:
            r = g.node.run(["qm", "set", g.key, f"--{slot}", old], timeout=120)
            self.log(job, f"cd-station {slot} teruggezet" if not r.rc else f"virtio-cd zit nog in {slot}: {r.error}")
        with self.os_lock:
            write_atomic(LOGDIR / "virtio-cd.json", json.dumps({k: v for k, v in lent_cds().items() if k != g.key}))

    def domain(self, g, on, windows=True):
        """Remembers which machine is a domain controller: going back is another matter there, see going_back(). Of Windows also which one is not."""
        if g.kind not in ("lxc", "vm"):
            return
        with self.os_lock:
            now = {"ost": g.conf.get("ostype", ""), **({} if on else {"dc": 0})} if on or windows else None
            if (old := noted(DOMAIN)).get(g.key) != now:
                with contextlib.suppress(OSError):          # full disk: next time then
                    write_atomic(LOGDIR / DOMAIN, json.dumps({**{k: v for k, v in old.items() if k != g.key}, **({g.key: now} if now else {})}))

    def recognise(self, g, name):
        """Remembers what really runs on a VM, so linux and windows are right next time."""
        new = [name, g.conf.get("ostype", "")]
        with self.os_lock:
            if g.kind == "vm" and g.os != name:
                try:
                    write_atomic(LOGDIR / "herkend.json", json.dumps({**recognised(), g.key: new}))
                except OSError:         # full disk: next time then
                    pass
                g.os = name
