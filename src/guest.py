class GuestWork:
    """One guest from start to finish: look, update, upgrade."""

    def guest(self, job):
        g = job.t
        if not g.reload():
            raise Skip("guest bestaat niet meer")
        self.set(job, node=g.node.name)
        self.cluster.read_members()
        if not g.node.online:
            raise Skip(f"node {g.node.name} is offline")
        if self.mode != "check" and not self.cluster.quorate:      # what goes off now, Proxmox does not start again
            raise Skip("cluster heeft geen quorum")
        if self.mode != "check" and by_itself(self.plan.get("by")) and (since := held().get(g.key)):
            raise Skip(f"teruggezet op {when(since)}, wacht tot je hem vrijgeeft")
        if self.mode != "check" and (odd := self.cfg.get("odd", {}).get(g.key)):
            raise Skip(f"onbekende instelling voor deze machine: {', '.join(odd)}")
        if self.mode == "run" and (month := self.plan.get("round") or self.plan.get("late")) and rehearsal_counts(month, self.cfg):
            rehearsal_gate(self, job)
        end = time.time() + duration(self.cfg["lock_wait"])
        # Looking only is fine during a backup
        while g.conf.get("lock") and not (self.mode == "check" and g.conf["lock"] == "backup"):
            self.still(job)
            job.seen = time.monotonic()
            self.set(job, phase=f"wacht op {g.conf['lock']}")
            if time.time() > end or self.stop_reason or g.conf["lock"] == "suspended":       # hibernated: that stays so until someone wakes it
                raise Skip(f"vergrendeld door Proxmox ({g.conf['lock']})")
            time.sleep(max(POLL, 1) * 3)
            self.follow(job)
        if self.mode == "agent":
            return self.arrange_agent(job)
        if g.kind == "vm" and not g.agent_on and (g.os == "windows" or not g.ssh):
            what = "" if g.os == "windows" else "Firewall of ander apparaat: werk het bij via de eigen interface. "
            how = ("installeer guest-agent\\qemu-ga-x86_64.msi van de virtio-win-iso" if g.os == "windows"
                   else "apt install qemu-guest-agent")
            raise Skip(f"guest agent staat uit. {what}{'Anders in' if what else 'In'} de VM: {how}. "
                       f"Op {g.node.name}: qm set {g.id} --agent 1, daarna de VM uit en aan")
        self.guest_on(job)

    def look_inside(self, job):
        """A check of a machine that is off: on for a moment and off again. Few at a time, and only when the node has the memory for it."""
        g = job.t
        self.set(job, phase="wacht op zijn beurt")
        job.patience = 4 * 3600
        job.idle = True             # waiting for a lamp: the slot is free for a machine that is on
        with self.lamps:
            job.idle, job.seen = False, time.monotonic()
            self.still(job)
            if self.stop_reason:
                raise Skip("staat uit")
            m = re.search(r"^MemAvailable:\s+(\d+)", g.node.run(["sh", "-c", "grep MemAvailable: /proc/meminfo; echo cpus=$(nproc)"]).out, re.M)
            need = int(re.match(r"\d+", g.conf.get("memory", "512"))[0]) if g.kind == "vm" else 256        # a container only takes what it uses
            if not m:
                raise Skip("staat uit, en niet te zien hoeveel geheugen de host nog vrij heeft")
            if int(m[1]) // 1024 - 1024 < need:
                raise Skip("staat uit, en de host heeft nu te weinig vrij geheugen om hem even aan te zetten")
            job.patience = 0
            self.guest_on(job, True)

    def guest_running(self, job):
        g = job.t
        job.works = None
        self.set(job, phase="verkennen")
        if g.kind == "vm" and (g.os == "windows" or not g.ssh):
            r = g.node.run(["qm", "guest", "cmd", g.key, "get-osinfo"], timeout=30)
            if r.rc != 0:
                raise no_answer(Skip(f"guest agent reageert niet: {r.error}"))
            try:
                info = json.loads(r.out)
            except ValueError:
                info = {}
            info = {k: printable(str(v)) for k, v in info.get("result", info).items()}
            self.return_cd(job)
            osid = info.get("id", "")
            self.set(job, sys=short_os(info.get("pretty-name")))
            if self.mode == "upgrade" and osid not in ("debian", "ubuntu", ""):
                raise Skip(f"{info.get('pretty-name') or osid} kan hiermee niet naar een nieuwe hoofdversie, dat kan met Debian 11 en 12 en met Ubuntu 22.04")
            if osid == "mswindows":
                g.win = True
                no_door(self, g, "Windows")
                self.recognise(g, "windows")
                self.windows(job)
                return
            if osid in ("haos", "hassos"):
                no_door(self, g, "Home Assistant")
                self.recognise(g, "linux")
                g.ha = HomeAssistant(self, job)
                g.ha.run()
                return
            if osid == "vyos":
                raise Skip(f"{info.get('pretty-name') or osid} werkt zichzelf bij via de eigen interface")
            if osid in NOT_YET:
                raise Skip(f"{info.get('pretty-name') or osid} wordt nog niet ondersteund")
        g.install_agent()
        r = g.agent("probe")
        d, _ = self.parse(r.out)
        if r.rc != 0 or "family" not in d:
            raise no_answer(Fail(f"kan niet zien welk systeem dit is: {r.error}"), r)
        self.recognise(g, "linux")
        self.domain(g, d.get("dc") == "1", windows=False)
        job.old = end_of_life(d)
        if d.get("saved", "").isdigit():        # how long ago your own backup script said it was done
            job.saved = int(time.time()) - int(d["saved"])
        self.set(job, sys=short_os(d.get("appliance") or d.get("pretty")) or job.d["sys"])
        if d.get("appliance"):
            raise Skip(f"{d['appliance']} werk je bij via de eigen interface")
        if d.get("family") == "firewall":
            g.fw = True
            if self.mode in ("run", "repair") and not self.own(g).get("firewalls"):
                raise Skip(f"{d.get('pretty')} werkt zichzelf bij via de eigen interface, of zet de instelling firewalls aan")
            if self.mode == "remove":
                raise Skip("niet aangeraakt, want dit is een firewall")
        if g.door and self.mode == "remove":
            raise Skip("het beperkte account mag geen software verwijderen")
        if d.get("family") not in FAMILIES:
            raise Skip(f"{d.get('pretty') or d.get('os') or 'dit systeem'} wordt nog niet ondersteund")

        if d["family"] in ("firewall", "bsd"):
            no_door(self, g, d.get("pretty") or "dit systeem")

        if self.mode == "upgrade":
            self.upgrade(job, d)
            return
        if self.mode == "reboot":
            self.reboot_only(job)
            return
        if self.mode == "remove":
            snap = self.safety(job)
            self.undo_if_bad(job, snap, self.update(job))
            return
        if self.mode == "check":
            self.safety(job, dry=True)
            self.works_before(job)
            self.finish_check(job, self.agent_run(job, "check"))
            return
        if self.mode == "run" and job.tested is not None:
            only_tested(self, job)
        if self.mode == "run" and (self.wants_net(g) or self.wants_backup(g) or g.kind == "ext" and ext_old(*self.ext_backup(job))):
            # First see whether there is anything to do: saves a needless snapshot or backup
            c = self.agent_run(job, "check")
            only = str(int(c.get("extra", 0)) - int(c.get("apn", 0)))       # apps have a safety net of their own
            busy = [only, *(c.get(k, "0") for k in ("inst", "autorem", "broken", "ent", "unknown", "agents", "need", "svc", "prune"))]
            if c.get("result") == "ok" and not any(x not in ("0", "") for x in busy) and not (c.get("reboot") == "1" and self.may_reboot(job)):
                self.age(job)
                self.set(job, result="uptodate", msg=self.backup_anyway(job), reboot=c.get("reboot") == "1")
                job.apps = c.get("appr", "")
                self.take_apps(job)
                return
            with job.lock:
                job.d["warnings"][:] = job.early
        snap = self.safety(job)
        if self.mode == "run" and job.tested is not None:       # a backup can take hours, and by now more may be ready
            only_tested(self, job)
        if self.cfg["auto_rollback"] and not snap:
            self.warn(job, "vanzelf terugdraaien kan hier niet, er is geen snapshot")
        self.undo_if_bad(job, snap, self.update(job))
        if self.mode == "run" and job.tested is not None:       # after going back nothing was installed, and then this says nothing
            as_tested(self, job)
        self.take_apps(job)
        self.trim(job)

    def age(self, job):
        if getattr(job, "old", None):
            self.warn(job, job.old)

    def trim(self, job):
        """A container cannot give back space by itself, the host does that."""
        if self.mode == "run" and job.t.kind == "lxc" and self.own(job.t).get("fstrim") and (job.d["updated"] or job.d.get("changed")) and job.d["result"] == "ok":
            self.follow(job)
            self.set(job, phase="vrije ruimte teruggeven")
            job.patience = 960
            r = job.t.node.run(["pct", "fstrim", job.t.key], timeout=900)
            self.log(job, r.out + (f"\npct fstrim lukt hier niet, dat is niet erg: {r.error}" if r.rc else ""))

    def step(self, job, again=False):
        """Update once and restart if needed. Returns (result, text, restart?).
        again: after a restart, when repairs are done and it is about the updates that only show up now."""
        try:
            d = self.agent_run(job, self.mode if self.mode == "remove" or self.mode == "repair" and not again else "update")
        except Fail as e:
            self.set(job, changed=False)    # unknown what is running now: never roll back automatically
            job.unsure = job.touched
            return "failed", str(e), False
        res = d.get("result", "failed")
        if res != "failed" and d.get("health") == "bad":
            res = "unhealthy"
        job.placed = set(d.get("doneids", "").split())
        if "left" in d:
            self.set(job, left=0)
        job.apps = d.get("appr", "")
        self.set(job, updated=job.d["updated"] + int(d.get("updated", 0)),
                 autoremoved=int(d.get("autoremoved", 0)), reboot=d.get("reboot") == "1",
                 removed=d.get("removed", "").split(), upremoved=d.get("upremoved", "").split(),
                 agents=job.d["agents"] + d.get("agents", "").split(),
                 changed=job.d.get("changed") or d.get("changed") == "1", docker=self.docker(d) or job.d["docker"])
        # An update that Windows refuses does not hold up the restart for the ones that did work
        only = d.get("only") == "1" and not self.cfg["auto_rollback"]
        later = res == "unhealthy" and d.get("afterboot") == "1"     # Windows stopped a service until the restart: only then it shows whether that is really gone
        must = d.get("mustboot") == "1"      # a firewall is only half updated until then
        idle = res == "uptodate" and job.fresh      # nothing done since the last restart: another one will not clear it either
        if (res in ("ok", "uptodate") or only or later) and not idle and job.d["reboot"] and (must or self.may_reboot(job)):
            if must:
                return self.reboot(job) or self.firewall_done(job) or res, d.get("msg", ""), True
            if not self.in_use(job):        # what must work is looked at after the restart: until then a service may rightly be down
                bad = self.reboot(job)
                if later and not bad:
                    res = "ok"
                    with job.lock:
                        job.d["warnings"] = [w for w in job.d["warnings"] if not w.startswith(("service draait niet meer", "poort luistert niet meer"))]
                return bad or res, d.get("msg", ""), True
            res = res if only or later else self.works_after(job) or "ok"
            return res, f"{d['msg']}, {job.d['hold']}" if d.get("msg") else job.d["hold"], False
        if res in ("ok", "uptodate") and (job.d.get("changed") or job.fresh):
            res = self.works_after(job) or res
        return res, d.get("msg", ""), False

    def routes(self, g):
        """Does this machine have a way out? None when there is no way to tell."""
        r = g.exec(["sh", "-c", "command -v ip >/dev/null && { ip -4 route show default; ip -6 route show default; echo eof; }"], timeout=30)
        return "default" in r.out if r.rc == 0 and "eof" in r.out else None

    def upgrade(self, job, d):
        """Debian or Ubuntu to the next major version. First calculated without touching anything, then behind a snapshot or backup, and only good after a restart."""
        g, ver = job.t, d.get("ver", "")
        name, old, new = NEXT.get(ver, ("", "", ""))
        if not new or d.get("os") != name.lower():
            raise Skip(f"{d.get('pretty') or 'dit systeem'} kan hiermee niet naar een nieuwe hoofdversie, dat kan met Debian 11 en 12 en met Ubuntu 22.04")
        if g.kind not in ("lxc", "vm"):
            raise Skip("alleen mogelijk met een snapshot of backup van Proxmox als vangnet")
        if g.kind == "lxc":     # an older Proxmox refuses to start a container it does not know
            r = g.node.run(["sh", "-c", f"cat /usr/share/perl5/PVE/LXC/Setup/{name}.pm"], timeout=30)
            if name == "Debian":
                m = re.search(r"unsupported debian version.*?<=\s*(\d+)", r.out, re.S)
                known = not m or int(m[1]) >= int(new)
            else:       # a list; the newer ones also start what is not on it
                known = "unsupported Ubuntu version" not in r.out or f"'{new}'" in r.out
            if not known:
                raise Skip(f"Proxmox op {g.node.name} kan een container met {name} {new} nog niet starten, werk eerst de host bij")
        c = self.agent_run(job, "uplook")
        if c.get("result") != "ok":
            raise Skip(f"kan nu niet naar {name} {new}: {c.get('msg')}")
        with job.lock:
            job.d["warnings"][:] = job.early
        snap, why = self.snapshot(job)
        if not snap:
            self.cluster.load_backups(g.node)
            self.vzdump(job, why)
        way = self.routes(g)
        try:
            d = self.agent_run(job, "upgrade")
        except Fail as e:       # it may still be busy: never go back on a guess
            self.set(job, result="failed", msg=str(e), changed=False)
            job.unsure = job.touched
            self.warn(job, f"kijk de machine na, de snapshot {snap} staat klaar" if snap else "kijk de machine na, de backup van zojuist staat klaar")
            return
        res, said = d.get("result", "failed"), d.get("msg", "")
        self.set(job, updated=int(d.get("updated", 0)), upremoved=d.get("upremoved", "").split(), changed=d.get("changed") == "1")
        if res == "ok":
            said = f"van {name} {old} naar {new}, {d.get('updated')} pakketten"
            self.set(job, sys=f"{name} {new}")
            try:
                res = self.reboot(job) or res
                if way and self.routes(g) is False:
                    self.warn(job, "na de upgrade is er geen netwerk meer")
                    res = "unhealthy"
            except Fail as e:
                res, said = "failed", f"komt na de upgrade niet meer goed op: {e}"
        self.set(job, result=res, msg=said)
        domain = going_back(g.key, g.conf.get("ostype", ""), g.conf.get("vmgenid", ""))
        if res in ("failed", "unhealthy") and snap and job.d["changed"] and not job.gone and not domain:
            why = said if res == "failed" else "; ".join(job.d["warnings"][-2:]) or said
            self.app_back(job, snap)
            self.set(job, result="rolledback", msg=f"teruggezet, alles draait weer als ervoor: {why}", updated=0, reboot=False, sys=f"{name} {old}")
            with contextlib.suppress(OSError, ValueError):
                f = self.packs_file(job)
                write_atomic(f, json.dumps({**json.loads(f.read_text()), "done": []}, separators=(",", ":"), ensure_ascii=False))
        elif res in ("failed", "unhealthy") and snap and domain:
            self.warn(job, f"niet vanzelf teruggedraaid. {domain}")
        elif res in ("failed", "unhealthy") and not snap:
            self.warn(job, f"terugzetten kan hier niet vanzelf, wel met: nightshift rollback {g.key} --from-backup")
        elif snap:
            self.warn(job, f"kijk de machine na. Toch terug? nightshift rollback {g.key}")

    def firewall_done(self, job):
        """pfSense installs the second half while it starts: only good once it says itself that nothing is left."""
        end = time.time() + (1200 * job.t.pace if POLL >= 1 else 3)
        self.set(job, phase="nacontrole")
        job.patience = 1200 * job.t.pace + 300
        while True:
            try:
                d = self.agent_run(job, "check")
                if d.get("result") == "ok" and d.get("inst") == "0":
                    return None
                why = d.get("msg", "")
            except Fail as e:
                why = str(e)
            if time.time() >= end:
                self.warn(job, f"na de herstart is de firewall nog niet klaar: {why}")
                return "unhealthy"
            time.sleep(min(30, POLL * 15))

    def update(self, job):
        res, msg, _ = self.step(job)
        if self.mode == "run":
            self.age(job)
        self.set(job, result=res, msg=msg)
        return res

    def windows(self, job):
        g = job.t
        g.install_agent()
        r = g.agent("probe")
        d, _ = self.parse(r.out)
        self.set(job, sys=short_os(d.get("pretty")) or job.d["sys"])
        job.os_name, job.os_build = d.get("pretty", ""), d.get("ver", "")
        if d.get("family") == "oud":
            raise Skip(f"{d.get('pretty', 'deze Windows-versie')} is te oud (minimaal Windows 8 of Server 2012)")
        if d.get("family") != "windows":
            raise no_answer(Fail(f"de agent werkt niet in Windows: {r.error}"), r)
        self.domain(g, d.get("dc") == "1")
        job.old = end_of_life(d)
        if self.mode == "reboot":
            self.reboot_only(job)
            return
        if self.mode == "remove":
            snap = self.safety(job)
            self.undo_if_bad(job, snap, self.update(job))
            return
        if self.mode == "check":
            self.safety(job, dry=True)
            self.works_before(job)
        c = self.agent_run(job, "check")
        if self.mode == "check":
            self.finish_check(job, c)
            return
        gone = c.get("agents", "").split()      # also when Windows Update itself does not work
        # On a network error repair looks further: clock, proxy, services
        if c.get("fatal") and not gone and not (self.mode == "repair" and c.get("net")):
            raise Fail(c.get("msg", "Windows Update werkt niet"))
        good = c.get("result") == "ok"
        inst, defs = int(c.get("inst", 0)), int(c.get("defs", 0))
        self.set(job, reboot=c.get("reboot") == "1")
        if self.mode == "run" and good:
            if c.get("prereboot") and not self.may_reboot(job):
                raise Skip("moet eerst herstarten om eerdere updates af te maken: herstart zelf of gebruik --reboot")
            if not inst and not defs and not gone and not (job.d["reboot"] and self.may_reboot(job)):
                self.age(job)
                self.set(job, result="uptodate", msg=self.backup_anyway(job))
                return
        with job.lock:
            job.d["warnings"][:] = job.early
        if self.mode == "run" and good and not inst and not gone and not job.d["reboot"]:
            snap = None     # only virus definitions, no safety net needed for those
            self.set(job, net="niet nodig")
        else:
            snap = self.safety(job)
        res = None
        if self.mode in ("run", "repair") and job.d["reboot"] and self.may_reboot(job):
            if self.in_use(job):
                raise Skip("Windows moet eerst herstarten, maar niet te zien of er nog iemand werkt" if re.match(r"^herstart nodig, niet te zien", job.d["hold"]) else "Windows moet eerst herstarten, maar er werkt nog iemand")
            res = self.reboot(job, first=True)
        msg = "problemen na de herstart"
        rounds = 0
        while not res:
            rounds += 1
            res, msg, restarted = self.step(job, again=rounds > 1)
            if restarted:
                with job.lock:      # the restart solved this
                    job.d["warnings"] = [w for w in job.d["warnings"] if "moet eerst herstarten" not in w]
            if self.mode not in ("run", "repair") or not restarted or res not in ("ok", "uptodate"):
                break
            # After a restart Windows often only then offers the next updates
            c = self.agent_run(job, "check")
            if c.get("health") == "bad":
                res, msg = "unhealthy", c["msg"]
            self.set(job, reboot=c.get("reboot") == "1")        # Windows may want one more: the next run does that, here it could go on without end
            if c.get("result") == "failed":     # the restart went well, but whether Windows kept the updates is not known now
                self.warn(job, f"na de herstart niet te zien of de updates erop staan: {c.get('msg')}")
            if c.get("result") != "ok" or not int(c.get("inst", 0)):
                break
            undone = job.placed & set(c.get("todoids", "").split())
            if undone:
                res, msg = "unhealthy", "Windows draait een update bij de herstart weer terug"
                self.warn(job, f"{len(undone)} update(s) door Windows teruggedraaid bij de herstart, zie Windows Update op de machine")
                self.set(job, updated=max(0, job.d["updated"] - len(undone)))
                break
            if rounds >= 4:
                self.warn(job, f"na {rounds} keer bijwerken en herstarten staan er nog {c['inst']} updates klaar")
                break
            res = None
        if self.mode == "run" and res in ("ok", "uptodate"):
            self.age(job)
            n, gone = job.d["updated"], join_names(job.d["agents"])
            res, msg = ("ok", f"{n} updates") if n or gone else ("uptodate", "al bijgewerkt")
            msg += (f", {gone} verwijderd" if gone else "") + (f", {job.d['hold']}" if job.d["hold"] else "")
        elif self.mode == "repair" and res == "ok" and job.d["updated"]:
            msg = f"{job.d['updated']} updates"
        self.set(job, result=res, msg=msg)
        self.undo_if_bad(job, snap, res)
