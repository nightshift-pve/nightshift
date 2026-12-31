class Apps:
    """Updates apps from community-scripts, with more room for as long as it takes. See the part about apps in agent.sh."""

    def app_list(self, job):
        """[(name, installed, newest, processors, memory)] that may be done now. A version that went wrong gets a rest of a week."""
        rows = [x.split("|") for x in job.apps.split(";") if x.count("|") == 4]
        rows = [(n, a, b, int(c or 0) if (c or "0").isdigit() else 0, min(int(m or 0), 16384) if (m or "0").isdigit() else 0) for n, a, b, c, m in rows]       # the machine itself says how much, and may not claim the whole node
        if not by_itself(self.plan.get("by")):
            return rows
        out, was = [], app_notes().get(job.t.key, {})
        for x in rows:
            w = was.get(x[0]) or {}
            if w.get("v") == x[2] and time.time() - w.get("t", 0) < 6.5 * 86400:
                if w.get("why"):
                    self.warn(job, f"app {x[0]} wacht: versie {x[2]} ging mis op {when(w['t'])}, volgende poging na een week")
                continue
            out.append(x)
        return out

    def app_note(self, job, name, version, why=None):
        """Remembers what went wrong, or forgets it (version empty)."""
        with self.os_lock:
            d = app_notes()
            mine = d.setdefault(job.t.key, {})
            mine.pop(name, None)
            if version:
                mine[name] = {"v": version, "t": int(time.time()), "why": (why or "")[:300]}
            with contextlib.suppress(OSError):
                write_atomic(LOGDIR / "apps.json", json.dumps({k: v for k, v in d.items() if v}, ensure_ascii=False))

    def lend(self, job, cpu, ram):
        """Building an app takes more than running it. A container may have that for a moment, if the node has it to spare."""
        g = job.t
        if g.kind != "lxc" or not (cpu or ram):
            return
        g.reload()
        has_ram, has_cpu = int(g.conf.get("memory", 512)), int(g.conf.get("cores", 0))
        args, old = [], lent_power().get(g.key) or {"memory": g.conf.get("memory"), "cores": g.conf.get("cores")}
        if ram <= has_ram and (not has_cpu or cpu <= has_cpu):
            return
        spare = g.node.run(["sh", "-c", "grep MemAvailable: /proc/meminfo; echo cpus=$(nproc)"]).out
        if ram > has_ram:
            m = re.search(r"^MemAvailable:\s+(\d+)", spare, re.M)
            most = has_ram + max(0, int(m[1]) // 1024 - 1024) if m else has_ram         # leave a gigabyte for the node
            if min(ram, most) > has_ram:
                args += ["--memory", str(min(ram, most))]
        if has_cpu and cpu > has_cpu:
            n = re.search(r"^cpus=(\d+)", spare, re.M)
            if n and min(cpu, int(n[1])) > has_cpu:
                args += ["--cores", str(min(cpu, int(n[1])))]
        if not args:
            return
        with self.os_lock:      # first write down what it was: whatever happens after this, it goes back
            write_atomic(LOGDIR / "geleend.json", json.dumps({**lent_power(), g.key: old}))
        r = g.node.run(["pct", "set", g.key, *args], timeout=120)
        self.log(job, f"tijdelijk meer: {' '.join(args)}" if not r.rc else f"kon tijdelijk niet meer geven: {r.error}")

    def give_back(self, g, say):
        old = lent_power().get(g.key)
        if not old:
            return
        g.reload()
        args = []
        for k, v in old.items():
            if g.conf.get(k) != v:
                args += [f"--{k}", v] if v else ["--delete", k]
        r = g.node.run(["pct", "set", g.key, *args], timeout=120) if args else None
        if r and r.rc:
            say(f"geheugen of processors staan nog hoger dan ze waren ({' '.join(x for x in args)}): {r.error}")
            return
        with self.os_lock:
            write_atomic(LOGDIR / "geleend.json", json.dumps({k: v for k, v in lent_power().items() if k != g.key}))

    def take_apps(self, job):
        """New versions of apps, after the packages. Always behind a snapshot or a fresh backup, whatever the settings say.
        Goes wrong? Put back, take away the cause, once more. Wrong again? Put back, say so, and leave this version alone for a week."""
        g, cfg = job.t, self.own(job.t)
        if self.mode != "run" or APPS not in cfg["extras"] or cfg.get("security_only") or job.d["result"] not in ("ok", "uptodate") or not job.apps:
            return
        todo = self.app_list(job)
        if not todo or self.stop_reason or job.gone:
            return
        res, said, count, packs = job.d["result"], job.d["msg"], job.d["updated"], self.packs_file(job)
        before = packs.read_text() if packs.exists() else None
        self.set(job, result=None, msg="")      # not done yet, the screen has to show that too
        first = job.d.get("snapshot")
        try:
            if g.kind not in ("lxc", "vm"):
                raise Skip("deze machine staat buiten Proxmox en heeft dus geen vangnet")
            # The one from before the packages is just as good when those changed nothing
            snap, why = (first, "") if first and not job.d.get("changed") else self.snapshot(job)
            if not snap:
                self.cluster.load_backups(g.node)
                self.vzdump(job, why)
        except (Skip, Fail) as e:       # the packages went well, that stays so
            self.warn(job, f"apps niet bijgewerkt, want er is geen vangnet: {e}")
            self.set(job, result=res, msg=said)
            return
        cpu, ram = max(x[3] for x in todo), max(x[4] for x in todo)
        cure, d, touched, stay = "", {}, False, going_back(g.key, g.conf.get("ostype", ""), g.conf.get("vmgenid", ""))        # a domain controller never goes back by itself
        try:
            for turn in (1, 2):
                self.lend(job, cpu, ram * (2 if cure == "mem" else 1))
                job.extra_args = [f"only={','.join(x[0] for x in todo)}", *([f"cure={cure}", f"same={int(not snap or bool(stay))}"] if cure else [])]
                d = self.agent_run(job, "apps")
                if d.get("result") != "failed" and d.get("changed") == "1" and self.works_after(job):
                    d = {**d, "result": "failed", "msg": next(w for w in reversed(job.d["warnings"]) if w.startswith("werkt niet meer")), "appwhy": "works"}       # trying again gives the same
                if d.get("result") != "failed":
                    break
                cure = d.get("appwhy") or "other"
                self.log(job, f"poging {turn}: {d.get('msg')}")
                # After the last try, or when trying again changes nothing: back to how it was
                touched = touched or d.get("changed") == "1"
                last = turn == 2 or cure in ("ask", "busy", "slow", "works") or bool(self.stop_reason)
                if snap and not stay and d.get("changed") == "1":
                    self.app_back(job, snap)
                if last:
                    break
        except Fail as e:       # no idea what is running there now: do not roll back on a guess
            self.set(job, result="failed", msg=f"app bijwerken: {e}")
            job.unsure = True
            self.warn(job, f"kijk de machine na, de snapshot {snap} staat klaar" if snap else "kijk de machine na, de backup van zojuist staat klaar")
            return
        finally:
            if not job.gone and not job.adrift:
                self.follow(job)
                self.give_back(g, lambda text: self.warn(job, text))
        if d.get("result") == "failed":
            name, _, ver = (d.get("appbad") or f"{todo[0][0]}|{todo[0][2]}").partition("|")
            msg = d.get("msg", "")
            if (touched or cure in ("ask", "busy")) and d.get("appnet") != "1":        # without a connection nothing is wrong with the version: next time again
                self.app_note(job, name, ver or "?", msg)
            if before is not None:
                write_atomic(packs, before)
            self.set(job, updated=count, phase="nacontrole")
            if cure in ("ask", "busy") or not touched:      # nothing is wrong, it just cannot happen now
                self.warn(job, msg)
                self.set(job, result=res, msg=said)
            elif snap and not stay:
                self.set(job, result="rolledback", msg=f"app teruggezet, {'pakketten zijn bijgewerkt' if count else 'alles draait weer als ervoor'}: {msg}")
            else:
                self.warn(job, f"niet vanzelf teruggedraaid. {stay}" if stay else "terugzetten kan hier niet vanzelf: de backup van zojuist staat klaar")
                self.set(job, result="failed", msg=msg)
                job.unsure = True
            return
        for x in todo:
            self.app_note(job, x[0], "")
        for x in d.get("apphold", "").split(";"):
            if "|" in x:
                self.app_note(job, *x.split("|", 1))
        n = int(d.get("updated", 0) or 0)
        if first and snap and first != snap:
            self.warn(job, f"twee snapshots: {first} van voor de pakketten en {snap} van voor de apps. Helemaal terug: nightshift rollback {g.key} --to {first}")
        if not n:
            self.set(job, result=res, msg=said, updated=count)
            return
        what = d.get("msg", "")
        self.set(job, result="ok", updated=count + n, apps=n, msg=what if res == "uptodate" else f"{said}, {what}")

    def app_back(self, job, snap):
        self.set(job, phase="terugdraaien")
        job.patience = 1800 + 3600 + 600
        do_rollback(job.t, snap, on=True)
        self.set(job, phase="wacht op de machine")
        self.wait_ready(job.t, 240)
        job.t.install_agent()
