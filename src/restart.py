class Restart:
    """Restarts a machine and looks whether everything came back."""

    def may_reboot(self, job):
        if self.cfg["reboot"] != "if-needed" or self.mode == "remove" or job.t.kind == "host":
            return False
        self.cluster.read_members()
        return self.cluster.quorate or job.t.kind == "ext"      # without quorum Proxmox does not start it again

    def reboot_only(self, job):
        r = job.t.agent("prereboot", f"role={job.t.kind}", timeout=120)
        d, warns = self.parse(r.out)
        if d.get("busy"):
            raise Skip("er wordt in deze machine nog iets geïnstalleerd, daarom nu niet herstart")
        if "ready" not in d:
            raise no_answer(Fail(f"controle voor de herstart mislukt, niet herstart: {r.error}"), r)
        for w in warns:
            self.warn(job, w)
        if not d.get("reboot") and not self.cfg["always"] and job.t.key not in self.cfg.get("also", ()):
            self.set(job, result="uptodate", msg="herstart is niet nodig")
            return
        if by_itself(self.plan.get("by")) and self.in_use(job):      # whoever clicks restart wants it now
            self.set(job, result="ok", msg=job.d["hold"], reboot=True)
            return
        begin = time.time()
        res = self.reboot(job)
        self.set(job, result=res or "ok", msg="herstart, maar niet alles draait weer, zie LET OP" if res
                 else f"herstart en gecontroleerd in {clock(time.time() - begin)}")

    def users(self, job):
        """How many people are working on this machine now; None when there is no way to tell."""
        r = job.t.agent("users", timeout=60)
        m = re.search(r"^users=(\d+)", r.out, re.M)
        return int(m[1]) if m else None

    def in_use(self, job):
        """Waits with the restart while someone is working. True: someone still is, or nobody can tell, so do not restart now."""
        if not self.own(job.t).get("wait_users", self.cfg.get("wait_users")) or job.t.kind == "host" or job.t.ha:
            return False
        n, lost = self.users(job), 0
        end = time.time() + duration(self.cfg["wait_users_max"])
        end = min(end, self.until) if self.until else end
        if n != 0:
            self.set(job, phase="wacht met herstarten, er werkt nog iemand" if n else "kijken of er nog iemand werkt")
            job.idle = True             # the slot is free for another
        while n != 0 and time.time() < end and not self.stop_reason and not job.gone and (n or lost < 4):
            job.seen = time.monotonic()      # waiting is not silence
            time.sleep(30 * min(POLL, 1))
            now = self.users(job)
            if now is None:             # no answer: what was known still counts
                lost += 1
                self.follow(job)
            else:
                n, lost = now, 0
        job.idle, job.seen = False, time.monotonic()
        if n != 0:
            self.set(job, hold="herstart nodig, niet te zien of er nog iemand werkt" if n is None else "herstart nodig, er werkt nog iemand" if n == 1 else f"herstart nodig, er werken nog {n} mensen")
        return n != 0

    @staticmethod
    def gets(job):
        """How many seconds a machine without Windows gets to come back: ten minutes, and a slow one three times its last start. See vm_pace as well."""
        return min(1800, max(600, round(job.took * 3))) * job.t.pace

    def reboot(self, job, first=False, itself=False):
        """Restarts and checks. Returns 'unhealthy' on problems, otherwise None.
        itself: ask for nothing, only look whether Windows is restarting once more by itself. False when it is not."""
        t = job.t
        self.still(job)
        if job.works is None and not itself:
            self.works_before(job)
        if not itself:
            self.set(job, phase="herstarten")
        for _ in range(0 if itself else 4):
            r = t.agent("bootid")
            old = r.out.strip() if r.rc == 0 else ""
            if old.strip("-"):
                break
            time.sleep(POLL * 3)
            self.follow(job)
        else:
            if not itself:
                raise no_answer(Fail(f"niet herstart, want de machine geeft geen antwoord: {r.error}"), r)
            old = job.boot
        job.touched, away = True, time.time()

        def ask():
            if t.win:
                return t.agent("reboot")
            return t.restart()
        if t.ha:
            t.ha.reboot()
        elif not itself:
            r = ask()
            if t.win and "shutdown.exe" in r.out:
                raise Fail(f"Windows weigert de herstart: {r.error}")
            if t.win and r.rc:      # right after a big update Windows may be too busy to answer: it restarts after all, or is asked again below
                self.log(job, f"geen antwoord op de vraag om te herstarten: {r.error}")
        # Windows may restart one extra time while processing updates
        limit, settle = (5400 * t.pace, 60 if POLL >= 1 else 0.3) if t.win else (self.gets(job), 0)
        job.patience = limit + 900
        end, seen, since = time.time() + limit, "", 0.0
        nudge = time.time() + (60 if POLL >= 1 else 1)
        again = time.time() + 180 * t.pace * min(POLL, 1)
        while time.time() < end:
            time.sleep(max(POLL, 1) * 2)
            r = t.agent("bootid", timeout=60 if t.win else 30)
            now = r.out.strip() if r.rc == 0 else ""
            if not now and time.time() > nudge and t.kind != "host":
                nudge = time.time() + 60
                self.follow(job)
                if t.tool and t.node.run([t.tool, "status", t.key]).out.split()[-1:] == ["stopped"]:
                    self.log(job, "machine is uit gebleven, aanzetten")
                    t.node.run([t.tool, "start", t.key], timeout=300)
            if itself and now == old and time.time() - away > 60 * min(POLL, 1):
                return False
            if now and now == old and time.time() > again and not t.ha:     # still simply running: the command was lost on the way
                again = time.time() + 300 * t.pace * min(POLL, 1)
                self.log(job, "de herstart is niet begonnen, nog een keer vragen")
                ask()
            if now != seen:
                seen, since = now, time.time()
            if now not in ("", old) and time.time() - since >= settle:
                self.set(job, down=round(job.d["down"] + since - away))
                job.boot = now
                if itself:
                    self.log(job, "Windows is uit zichzelf nog een keer herstart")
                break
        else:
            self.warn(job, f"na de herstart {limit // 60} minuten niet teruggekomen")
            return "unhealthy"
        self.set(job, reboot=False)
        job.fresh = True
        if first:
            return None     # no baseline to compare with yet
        # Services with a delayed start only come up after a few minutes in Windows
        end = time.time() + ((600 if t.win or t.ha else 180) * t.pace if POLL >= 1 else 0)
        while True:
            d, warns = self.parse(t.agent("health", timeout=120).out)
            if d.get("health") == "ok":
                for w in warns:         # everything runs, but still on the old kernel
                    self.warn(job, w)
                return self.works_after(job)
            if time.time() >= end:
                break
            time.sleep(20)
        for w in warns or ["controle na de herstart gaf geen antwoord"]:
            self.warn(job, w)
        return "unhealthy"

    @staticmethod
    def docker(d):
        """What the agent saw about Docker: number of containers and which have a newer version."""
        if not d.get("dkn", "").isdigit():
            return None
        return {"n": int(d["dkn"]), "new": d.get("dknew", "").split()[:100], "solo": d.get("dksolo", "").split()[:100],
                "unknown": int(d["dkunk"]) if d.get("dkunk", "").isdigit() else 0,
                "rest": [dict(zip(("n", "img", "p", "ref"), x.split("|"))) for x in d.get("dkrest", "").split(";") if x.count("|") == 3]}

    def finish_check(self, job, d):
        defs = int(d.get("defs", 0))
        if job.t.win and defs and d.get("result") == "ok":
            n = int(d.get("inst", 0))
            d["msg"] = f"{n} updates en {defs}x virusdefinities" if n else "alleen virusdefinities"
        inst = int(d.get("inst", 0)) + int(d.get("defs", 0)) + int(d.get("extra", 0))
        agents = d.get("agents", "").split()
        if job.t.win and agents and d.get("result") == "ok":
            d["msg"] += f", {join_names(agents)} te verwijderen"
        self.age(job)
        num = lambda k: int(d[k]) if d.get(k, "").isdigit() else 0
        self.set(job, result="failed" if d.get("result") == "failed" else ("ok" if inst or agents else "uptodate"),
                 agents=agents, docker=self.docker(d), apps=num("apn"),
                 msg=d.get("msg", ""), updated=inst, sec=num("sec"), later=num("later"), left=num("left"), reboot=d.get("reboot") == "1",
                 removed=d.get("removed", "").split(), upremoved=d.get("upremoved", "").split())
