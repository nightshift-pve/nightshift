# ------------------------------------------------------------------ execution
def series(t):
    """Names that differ only in their sequence number belong together: dns01 and dns02 -> dns#."""
    if t.kind == "host":
        return set()
    first, dot, domain = t.name.lower().partition(".")
    m = re.search(r"(\d+)(\D*)$", first)
    if not m or not re.search(r"[a-z]", first) or m[1] == t.key:    # ct101 is the default name of 101
        return set()
    return {f"{first[:m.start()]}#{m[2]}{dot}{domain}"}


LOG_MOST, WARN_MOST = 10_000_000, 200       # what one machine may add to its log (characters) and to the report


class Job:
    def __init__(self, target):
        self.t = target
        self.lock = threading.Lock()
        self.seen = time.monotonic()     # last sign of progress; not the clock on the wall, that can jump
        self.idle = False           # waits until nobody is working there: does not hold a slot
        self.gone = False           # given up: the machine hangs, the result is already fixed
        self.fresh = False          # restarted in this run
        self.boot = ""              # which start of the machine that was
        self.adrift = False         # an update may still be running in the guest
        self.medium = None          # CD drive that temporarily holds a Windows ISO: (name, what was in it)
        self.touched = False        # something has already changed: do not start all over again
        self.unsure = False         # it went wrong halfway: nobody knows what is running there now
        self.tries, self.later, self.outcome = 0, 0.0, None     # no answer: attempts, next time, result so far
        self.took = 0               # how many seconds its last start took, when somebody looked: a slow machine gets more time after a restart
        self.patience = 0           # this step may be silent for this many seconds, a backup for example
        self.pace = 1               # how many times as long everything may take there, see vm_pace. Asked when it begins: whoever keeps watch must not wait for a node
        self.placed = set()         # Windows: updates from the last round
        self.apps = ""              # apps that have a new version, as the agent reports them
        self.beat = None            # CPU time of Windows Update: shows that it is still going, even without a log
        self.group = {t for t in target.tags if t.startswith("group-")} | series(target)
        self.extra_args = []
        self.waited, self.behind, self.ill = False, None, None       # one of a pair: let the other go first; was something wrong here already?
        self.early = []             # said before it began: stays when the look beforehand is wiped
        self.saved = 0              # last backup of a machine outside Proxmox, according to the machine itself
        self.works = None           # what must work and did before anything changed: {thing: where that was asked}
        self.proxy = ""             # the way out of a copy, see rehearse.py, or of a machine without internet, see doors.py
        self.by_host = False        # that last one was used
        self.way = None             # the way out through the central overview, see through.py
        self.tested = None          # {package: version} that went well on a copy: then only those
        self.told = 0               # how much the machine itself wrote in the log
        self.d = {"key": target.key, "name": target.name, "node": target.node.name, "kind": target.kind,
                  "phase": "wacht", "pct": None, "result": None, "msg": "", "net": "", "btime": None, "backup": None, "warnings": [],
                  "updated": 0, "autoremoved": 0, "removed": [], "upremoved": [], "agents": [], "docker": None,
                  "sec": 0, "later": 0, "left": None, "down": 0, "hold": "", "reboot": False, "stalled": False, "look": False, "snapshot": None, "start": None, "end": None, "sys": "",
                  "marks": sorted(conf_marks(getattr(target, "conf", None) or {}))}


@@HAOS@@


def clock_after(clock_, since):
    """The first time it is this hour, after the moment since."""
    t = time.localtime(since)
    return next(x for x in (time.mktime((t.tm_year, t.tm_mon, t.tm_mday + d, *map(int, clock_.split(":")), 0, 0, 0, -1)) for d in (0, 1, 2)) if x > since)


@@INSIDE@@


@@NET@@


@@WORKS@@


@@APPS@@


@@REACH@@


@@RESTART@@


@@GUEST@@


@@PAIRS@@


class Worker(Inside, SafetyNet, Works, Apps, Reach, Restart, GuestWork, Pairs):
    """Background process that carries out the run. The screen only reads state.json."""

    def __init__(self, rundir):
        self.dir = Path(rundir)
        self.os_lock = threading.Lock()
        self.plan = json.loads((self.dir / "plan.json").read_text())
        self.cfg, self.mode, self.run = {**DEFAULTS, **self.plan["cfg"]}, self.plan["mode"], self.dir.name
        self.cluster = Cluster(self.cfg)
        self.jobs = [Job(t) for t in self.cluster.select([*self.plan["targets"], *self.plan["cfg"].get("also", [])], self.plan["not"])]
        self.lamps = threading.Semaphore(max(1, self.cfg["parallel"]))       # how many machines may be switched on at once for a check
        self.cond, self.pulses = threading.Condition(), threading.Lock()
        self.stop_reason = None
        self.started = time.time()
        self.done = False
        self.dirty = threading.Event()
        self.door_nodes = {}        # where a way out was opened, see doors.py
        self.until = None
        if self.cfg.get("until"):
            self.until = self.plan.get("ends") or clock_after(self.cfg["until"], self.started)

    def log(self, job, text):
        name = "run" if job is None else job.d["key"].replace(":", "-")
        with contextlib.suppress(OSError), (self.dir / f"{name}.log").open("a") as f:       # disk full: the run itself goes on
            for line in text.splitlines():
                f.write(f"{time.strftime('%F %T')} {printable(line)}\n")

    def set(self, job, **kw):
        with job.lock:
            if job.gone:
                return
            if any(kw.get(k) is not None and kw[k] != job.d[k] for k in ("phase", "pct")):
                job.seen = time.monotonic()
            if kw.get("phase") and kw["phase"] != job.d["phase"]:
                kw.setdefault("pct", None)
                job.patience = 0
                self.log(job, f"--- {kw['phase']}")
            job.d.update(kw)
        self.dirty.set()

    def warn(self, job, text):
        with job.lock:
            if text in job.d["warnings"] or len(job.d["warnings"]) >= 2 * WARN_MOST:      # the machine itself gets half, so there is always room for ours
                return
            job.d["warnings"].append(text)
        self.log(job, f"LET OP: {text}")
        self.dirty.set()

    def state(self):
        jobs = []
        for j in self.jobs:
            with j.lock:
                jobs.append(json.loads(json.dumps(j.d)))
        return {"run": self.run, "mode": self.mode, "title": self.plan["title"], "by": self.plan.get("by"),
                "label": self.plan.get("label"), "task": self.plan.get("task"), "node": self.cluster.local.name,
                "start": self.started, "end": time.time() if self.done else None, "done": self.done,
                "stop": self.stop_reason, "pid": os.getpid(), "jobs": jobs}

    def save_loop(self):
        was = ""            # only write what changed: a quiet night would otherwise write the same thing ten thousand times
        while not self.done:
            self.dirty.wait(1)
            self.dirty.clear()
            self.check_stop()
            text = json.dumps(self.state())
            if self.done:       # that is only written once the lock has been given back: whoever sees it may start something new
                return
            if text == was:
                continue
            try:
                write_atomic(self.dir / "state.json", text, sure=False)
                was = text
            except OSError as e:        # disk full: the run itself goes on
                with contextlib.suppress(OSError):
                    print(f"status bewaren mislukt: {e}", file=sys.stderr, flush=True)
            time.sleep(0.3)

    def check_stop(self):
        if (self.dir / "stop").exists():
            self.stop_reason = self.stop_reason or "gestopt door gebruiker"
        if self.until and time.time() >= self.until:
            self.stop_reason = self.stop_reason or f"eindtijd {self.cfg['until']} bereikt"

    @staticmethod
    def still(job):
        """A machine that has been given up does not get an update after all."""
        if job.gone:
            raise Fail("hangt")

    def host(self, job):
        t = job.t
        self.cluster.read_members()
        if not t.node.online:
            raise Skip("node is offline")
        if not self.cluster.quorate:
            raise Skip("cluster heeft geen quorum")
        if self.mode == "run" and self.own(t).get("security_only"):
            raise Skip("Proxmox kent geen aparte beveiligingsupdates: werk deze host gewoon bij")
        t.install_agent()
        d, _ = self.parse(t.agent("probe").out)
        job.old = end_of_life(d, host=True)
        self.set(job, net="/etc bewaard" if self.mode == "run" else "")
        if self.mode == "check":
            self.set(job, net="")
            self.finish_check(job, self.agent_run(job, "check"))
            return
        self.update(job)
        end = time.time() + (180 if POLL >= 1 else 3)
        while True:     # pve-cluster may have just restarted
            if self.cluster.read_members() and self.cluster.quorate and t.node.online:
                break
            if time.time() > end:
                self.warn(job, "cluster heeft na deze update geen quorum" if t.node.online
                          else "deze host is na de update niet meer in het cluster te zien")
                self.set(job, result="unhealthy")
                break
            time.sleep(3)

    def too_many(self):
        """How much may go wrong. On a large cluster 5% of the machines counts; with --max-failures exactly that number counts."""
        n = self.cfg["max_failures"]
        return n if self.cfg.get("max_exact") else max(n, len(self.jobs) * 5 // 100)

    def wave(self, jobs):
        """After the machines tagged canary: who still has to wait? Per system, because Windows has its own updates."""
        days = self.cfg.get("test_days", 0)
        if self.mode != "run" or not days or self.cfg.get("security_only") or self.plan.get("round"):    # the patch round watches its own waves
            return []
        try:
            old = json.loads((LOGDIR / "testgroep.json").read_text())
            old = old if isinstance(old, dict) else {}
        except (OSError, ValueError):
            old = {}
        now, fresh, late = time.time(), 20 * 3600, []
        family = lambda t: "windows" if t.os == "windows" else "linux"
        for fam in ("linux", "windows"):
            if not any("canary" in g.tags and not g.template and family(g) == fam for g in self.cluster.guests):
                continue
            w = old.get(fam) or {}
            went = [j for j in self.jobs if "canary" in j.t.tags and family(j.t) == fam and j.d["result"] not in (None, "skipped")]
            bad = [j.t.name for j in went if j.d["result"] in ("failed", "unhealthy", "rolledback")]
            if went and (not w or w.get("bad") or (w.get("open") and now - w["open"] > fresh)):
                w = {"start": now}
            if went:
                w["bad"] = bad
            tried = [j for j in self.jobs if "canary" in j.t.tags and family(j.t) == fam]
            stay = [] if went else [j.t.name for j in tried if j.d["result"] == "skipped"]
            opened = w.get("open") and now - w["open"] <= fresh
            ready = w.get("start") and now - w["start"] >= days * 86400 - 7200
            mine = [j for j in jobs if family(j.t) == fam and j.t.key not in self.plan.get("named", [])]
            if w.get("bad"):
                why = f"wacht op de testgroep: {join_names(w['bad'])} ging mis"
            elif not w.get("start") or (w.get("open") and not opened):
                why = f"wacht op de testgroep: {join_names(stay)} deed niet mee" if stay else "wacht op de testgroep, die is nog niet bijgewerkt"
            elif not (opened or ready):
                why = f"wacht op de testgroep tot {time.strftime('%d-%m', time.localtime(w['start'] + days * 86400))}"
            else:
                why = ""
                if mine and not opened:
                    w["open"] = now
            old[fam] = w
            late += [(j, why) for j in mine if why]
        try:
            write_atomic(LOGDIR / "testgroep.json", json.dumps(old))
        except OSError:
            pass
        for j, why in late:
            self.set(j, result="skipped", msg=why, phase="klaar")
        return [j for j, _ in late]

    def run_job(self, job):
        """True: did not answer and may try again later."""
        self.set(job, start=job.d["start"] or time.time(), phase="starten")
        try:
            if job.t.kind != "host" and self.spare(job):
                self.set(job, phase="wacht op de andere van het paar")
                return True
            if job.t.kind == "vm" and job.t.node.online:
                job.pace = job.t.pace
            (self.host if job.t.kind == "host" else self.guest)(job)
        except (Skip, Fail) as e:
            res, msg = "skipped" if isinstance(e, Skip) else "failed", str(e)
            if e.again and not job.touched:
                job.tries += 1
                most = self.cfg["retries"]
                if job.tries <= most and not self.stop_reason and not job.gone:
                    job.outcome = (res, msg)
                    job.later = time.time() + 10 * job.tries * min(POLL, 1)
                    self.log(job, msg)
                    way_done(self, job)
                    self.set(job, phase=f"opnieuw proberen, {job.tries} van {most}")
                    return True
                if job.tries > 1:
                    msg += f" ({job.tries}x geprobeerd)"
            self.set(job, result=res, msg=msg)
        except Exception as e:  # an error at one guest must not touch the rest
            self.log(job, traceback.format_exc())
            self.set(job, result="failed", msg=f"interne fout: {e}")
        way_done(self, job)
        if self.mode == "run" and job.d["result"] in ("ok", "uptodate") and job.t.key in held():    # someone chose this by hand and it went well
            with contextlib.suppress(OSError):
                hold_back(lambda d: d.pop(job.t.key, None))
        if job.by_host and job.d["result"] in ("ok", "uptodate"):
            self.set(job, msg=f"{job.d['msg']}, via {'het centraal overzicht' if job.t.kind == 'host' else 'de host'}")
        with contextlib.suppress(Fail, Skip, OSError, ValueError):
            self.fine(job)
        self.set(job, end=time.time(), phase="klaar", stalled=False)
        self.log(job, f"resultaat: {job.d['result']} {job.d['msg']}")
        return False

    def phase(self, jobs, parallel, canary=False):
        waiting, active = list(jobs), []

        def groups(j):
            return set() if self.mode == "check" else j.group       # looking only may happen at the same time
        both = self.mode in ("reboot", "agent") or self.cfg["reboot"] == "if-needed"      # if one goes wrong, the other stays on

        def off(a):
            """Why the other one of a pair has to stay as it is, or nothing. A failure that changed nothing is no reason."""
            res = a.d["result"]
            if a.gone:
                return "hangt"
            if both and res in ("failed", "unhealthy"):
                return "kwam niet goed terug"
            if self.mode not in ("run", "remove", "upgrade"):
                return ""
            if res == "failed":
                return "is niet goed bijgewerkt" if a.unsure or a.d.get("changed") else ""
            return {"unhealthy": "draait niet goed", "rolledback": "is teruggezet"}.get(res, "")

        def silent(j, times=1):
            """No progress for too long already?"""
            limit = duration(self.cfg["stall"])
            limit = (min(limit, 300) if self.mode == "check" else limit) * (2 if j.t.win else 1)
            return time.monotonic() - j.seen > max(times * limit * j.pace, j.patience)

        def judge(job):
            bad = [j for j in self.jobs if j.d["result"] in ("failed", "unhealthy", "rolledback")]
            if (self.mode in ("run", "reboot", "remove", "upgrade") or self.mode != "check" and self.cfg.get("max_exact")) and job in bad:
                if canary:
                    self.stop_reason = self.stop_reason or f"canary {job.t.name} ging mis"
                elif job.t.kind == "host":
                    self.stop_reason = self.stop_reason or f"host {job.t.name} ging mis, volgende hosts niet aangeraakt"
                elif len(bad) >= self.too_many():
                    self.stop_reason = self.stop_reason or f"{len(bad)} mislukkingen"

        def wrap(job):
            again = self.run_job(job)
            with self.cond:
                if not job.gone:
                    active.remove(job)
                    if again:       # at the back, unless the order matters: then right after the other of the pair, or first again when it did not answer
                        pair = next((i + 1 for i, j in enumerate(waiting) if j is job.behind), 0)
                        waiting.insert(pair if parallel == 0 else len(waiting), job)
                        job.behind = None
                    else:
                        judge(job)
                self.cond.notify_all()

        with self.cond:
            while waiting or active:
                self.check_stop()
                hung = []
                for a in active:
                    if silent(a):
                        hung.append(a)
                    if a.d["stalled"] != silent(a):
                        self.set(a, stalled=silent(a))
                        self.log(a, "geen voortgang meer, plek vrijgegeven" if a.d["stalled"] else "gaat weer verder")
                trouble = len(hung) + sum(j.d["result"] in ("failed", "unhealthy", "rolledback") for j in self.jobs)
                if hung and self.mode != "check" and trouble >= self.too_many():
                    self.stop_reason = self.stop_reason or f"{trouble} machines hangen of zijn mislukt"
                if self.stop_reason:
                    for j in waiting:
                        res, msg = j.outcome or ("skipped", f"run gestopt: {self.stop_reason}")
                        self.set(j, result=res, msg=msg, phase="klaar", end=j.outcome and time.time())
                    waiting.clear()
                for j in list(waiting):
                    twin = next((a for a in self.jobs if a is not j and a not in active and groups(a) & groups(j) and off(a)), None)
                    if twin:
                        waiting.remove(j)
                        self.set(j, result="skipped", phase="klaar", msg=f"niet aangeraakt, want {twin.t.name} {off(twin)}")
                        continue
                    if j.later > time.time():
                        if parallel == 0:
                            break
                        continue
                    same = sum(a.t.node.name == j.t.node.name for a in active if a not in hung and not a.idle)
                    total_ok = parallel > 0 or not active
                    if total_ok and same < max(parallel, 1) and not any(groups(a) & groups(j) for a in active):
                        waiting.remove(j)
                        active.append(j)
                        j.seen = time.monotonic()    # waiting time does not count as silence
                        threading.Thread(target=wrap, args=(j,), daemon=True).start()
                if active and all(silent(a, 2) for a in active):
                    # Nothing can start any more and nothing is moving: do not keep waiting for hours
                    for a in list(active):
                        idle = round(time.monotonic() - a.seen)
                        idle = f"{idle} seconden" if idle < 120 else f"{round(idle / 60)} minuten"
                        self.set(a, result="failed", end=time.time(), stalled=False,
                                 msg=f"hangt: al {idle} geen voortgang bij '{a.d['phase']}'. "
                                     "Kijk op de machine zelf, daar loopt het mogelijk nog")
                        self.log(a, "opgegeven, de machine hangt")
                        a.gone = True
                        active.remove(a)
                        judge(a)
                    continue
                if waiting or active:
                    self.cond.wait(1)

    def main(self):
        saver = threading.Thread(target=self.save_loop, daemon=True)
        saver.start()
        try:
            guests = [j for j in self.jobs if j.t.kind != "host"]
            prune_logs(duration(self.cfg["log_keep"]), self.dir)
            hosts = sorted((j for j in self.jobs if j.t.kind == "host"), key=lambda j: j.t.node.local)
            canary = [j for j in guests if "canary" in j.t.tags] if self.mode in ("run", "reboot", "remove") else []
            last = [j for j in guests if "last" in j.t.tags and j not in canary]
            rest = [j for j in guests if j not in canary and j not in last]
            n = self.cfg["parallel"]
            for g in [g for g in self.cluster.guests if g.key in lent_power() and g.node.online]:       # from a run that was broken off
                self.give_back(g, lambda s, g=g: self.log(None, f"{g.name}: {s}"))
            with contextlib.suppress(Fail, Skip, OSError, ValueError):
                self.back_to_sleep()
                self.back_awake()
            with contextlib.suppress(Fail, Skip, OSError, ValueError):
                settle_doors(self.cluster, lambda s: self.log(None, s))
            if self.mode == "check":
                self.phase(guests + hosts, self.cfg["parallel_check"])
            else:
                self.phase(canary, n, canary=True)
                late = self.wave(rest + last)
                rest, last = ([j for j in x if j not in late] for x in (rest, last))
                self.phase(rest, n)
                self.phase(last, 0)      # 0 = one at a time in the whole cluster
                self.phase(hosts, 0)     # own node last
                if self.mode == "run":
                    prune_snapshots(self.cluster, duration(self.cfg["snapshot_keep"]), lambda s: self.log(None, s))
        except Exception as e:      # say so, never look like a run in which all went well
            self.log(None, traceback.format_exc())
            self.stop_reason = self.stop_reason or f"interne fout: {e}"
            for j in self.jobs:
                if not j.d["result"]:
                    self.set(j, phase="klaar", end=j.d["start"] and time.time(), **({"result": "failed", "msg": f"interne fout: {e}"} if j.d["start"] else {"result": "skipped", "msg": f"run gestopt: {self.stop_reason}"}))
        finally:
            doors_done(self)
            self.done = True
            self.dirty.set()
            saver.join(2)
            st = self.state()
            try:
                write_atomic(self.dir / "report.txt", report(st, color=False) + "\n")
            except Exception as e:      # the lock has to go no matter what
                self.log(None, f"rapport maken mislukt: {e}")
            ClusterLock.release(self.run)
            try:
                write_atomic(self.dir / "state.json", json.dumps(st))
            except OSError as e:        # the message still has to go out
                self.log(None, f"status bewaren mislukt: {e}")
        late = str(st["stop"] or "").startswith("eindtijd") and any(j["result"] == "skipped" and j["msg"].startswith("run gestopt") for j in st["jobs"])
        bad = late or str(st["stop"] or "").startswith("interne fout") or any(j["result"] in ("failed", "unhealthy", "rolledback") or self.mode != "check" and (stuck(j) or blind(j)) for j in st["jobs"])
        if not self.plan.get("round") and {"run": self.mode in ("run", "reboot", "remove", "upgrade"), "problems": bad, "all": True}[self.cfg.get("notify_when", "run")]:
            try:
                notify(self.cfg["notify"], st)
            except Exception as e:
                self.log(None, f"melding versturen mislukt: {e}")


def prune_logs(keep, current=None):
    for d in LOGDIR.glob("20*-*"):
        with contextlib.suppress(OSError):      # another clean-up may be going on
            if d.is_dir() and d != current and time.time() - d.stat().st_mtime > keep:
                shutil.rmtree(d, ignore_errors=True)


CUT_OFF = "Geplande run is halverwege gestopt"


def notify(dest, st, text=None, head="Geplande run is niet begonnen"):
    """Sends the report of a run, or with text: a single message."""
    if not dest:
        return
    if text is None:
        send_mail(dest, run_mail(st), st)
        return
    send_mail(dest, {"cluster": cluster_name(), "title": "Planning", "when": "", "head": head, "lead": text, "nodes": [], "stats": [],
                     "steps": None, "attention": [], "changes": [], "notes": [], "next": None, "url": web_url(), "bad": 1}, st)
