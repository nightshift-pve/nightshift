class Inside:
    """Talks to the agent in a guest: start, follow, and the software it may touch."""

    @staticmethod
    def parse(out):
        d, warns = {}, []
        if out.lstrip().startswith("b64="):
            try:
                out = base64.b64decode("".join(out.split())[4:]).decode(errors="replace")
            except ValueError:
                return {}, []
        for line in out.splitlines():
            k, sep, v = line.partition("=")
            v = printable(v)
            if k == "warn":     # the guest decides this, so never take it over without a limit
                warns.append(v[:1000])
            elif sep and len(d) < 200:
                d[k] = v[:{"msg": 500, "log": 100000}.get(k, 8000)]
        return d, warns[:50]

    def own(self, t):
        """Settings for this machine: general, then its exception, then what was chosen for this run."""
        out = dict(self.cfg)
        for level in (self.cfg.get("machines", {}).get(t.key, {}), self.cfg.get("forced", {})):
            out.update(level)
            # What is said about this machine itself wins from the general list, otherwise a program would come and go every other run
            if "ensure" in level and "remove" not in level:
                out["remove"] = [x for x in out.get("remove", []) if not any(soft_away(soft_id(y), [soft_id(x)]) for y in level["ensure"])]
            if "remove" in level and "ensure" not in level:
                out["ensure"] = [x for x in out.get("ensure", []) if not soft_away(soft_id(x), [soft_id(y) for y in level["remove"]])]
        return {**out, "extras": []} if out.get("gateway") else out       # through the host only what comes from the sources of the packages, see doors.py

    def software(self, job, need):
        """[(id, name, chosen by hand, system)] of what is on the machine now; also saves it for the overview."""
        t = job.t
        r = t.agent("software", timeout=120)
        if t.win:
            d = base64.b64decode(r.out.strip()[4:] + "==").decode(errors="replace") if r.out.startswith("b64=") else ""
            lines, whole = d.splitlines(), r.rc == 0 and r.out.startswith("b64=")
        else:
            lines, whole = [x[2:] for x in r.out.splitlines() if x.startswith("s=")], "eof=1" in r.out
        if not whole:
            if need:
                raise no_answer(Fail(f"kan niet zien welke software hier staat, daarom niets gedaan: {r.error}"), r)
            self.log(job, f"lijst met software niet gelezen: {r.error}")
            return []
        out = [(soft_id(x[1:], t.win), printable(x[1:])[:120], x[0] == "+", x[0] == "!") for x in lines[:20000] if x[1:]]
        out = [x for x in out if SOFT_NAME.fullmatch(x[0])]
        # Libraries and parts of the system mean nothing to anyone
        dull = re.compile(r"^(lib|fonts-|python3?-|perl-|linux-|gcc-|cpp-)|-(dev|common|data|locales|doc|openrc)$")
        keep = sorted({(i, n, o) for i, n, o, s in out if o or not (s or dull.search(i))})
        if t.kind == "host" or t.copy:      # those are not in the software list: nothing is removed on a host, and a copy exists nowhere else
            return out
        with self.os_lock:
            known = {g.key for g in self.cluster.guests}        # machines that are gone no longer count
            try:
                write_atomic(LOGDIR / "software.json", json.dumps(
                    {**{k: v for k, v in soft_seen().items() if k in known}, t.key: {"t": int(time.time()), "win": t.win, "p": keep}}, separators=(",", ":")))
            except OSError:
                pass
        return out

    def soft_args(self, job, mode, cfg):
        t = job.t
        if mode == "apps":          # an updater of an app often updates all packages too: what is on hold stays
            cfg = {**cfg, "remove": [], "ensure": []}
        want = {k: [soft_id(x) for x in cfg.get(k, [])] for k in SOFT_LISTS}
        args = []
        if mode == "repair" or t.kind == "host" and mode == "remove":
            return args
        if t.kind == "host":        # software is never removed or added there, but holding applies here too
            want["remove"], want["ensure"] = [], []
        if CONTAINERS in want["remove"]:
            want["remove"].remove(CONTAINERS)
            if mode == "remove" and not t.win:
                return [f"rest={','.join(self.cfg.get('containers', {}).get(t.key, [])) or '*'}"]
        if LEFTOVERS in want["remove"]:
            want["remove"].remove(LEFTOVERS)
            if not t.win:
                args.append("old=1")
        if mode == "remove":
            want["ensure"] = []
            if not args:        # what is held only counts for old libraries
                want["hold"] = []
        needed = bool(want["remove"] or want["hold"] or want["ensure"])
        if (mode != "check" or t.kind == "host") and not needed:
            return args
        have = self.software(job, needed)
        drop = [(i, n) for i, n, _, _ in have if soft_away(i, want["remove"]) and i not in want["ensure"]]
        hold = [(i, n) for i, n, _, _ in have if soft_match(i, want["hold"])]
        need = []
        if want["ensure"] and have:
            seen = {w: {i for m in soft_seen().values() if bool(m.get("win")) is w for i, _, _ in m["p"]} for w in (True, False)}
            for x in want["ensure"]:
                if any(i == x for i, *_ in have) or (x == "qemu-guest-agent" and t.kind != "vm"):
                    continue
                if x in seen[t.win] or (not t.win and x not in seen[True]):     # does this exist for this system?
                    need.append(x)
        pack = lambda lines: base64.b64encode("\n".join(lines).encode()).decode()
        if t.win:
            if drop:
                args.append("drop=" + pack(f"{i}|{n}" for i, n in drop))
            if want["hold"]:
                args.append("hold=" + pack(x.rstrip("*") for x in want["hold"]))
            if need:
                self.warn(job, f"ontbreekt, in Windows zelf installeren: {' '.join(need)}")
            return args
        args += [f"drop={','.join(f'{i}:{n}' for i, n in drop)}", f"hold={','.join(n for _, n in hold)}",
                 f"need={','.join(need)}", f"needi={int(cfg['ensure_install'])}"]
        return args

    def agent_run(self, job, mode):
        """Starts the agent and follows it to the end. Returns the final result."""
        if mode not in ("check", "uplook") and job.works is None:      # right before the first real change
            self.works_before(job)
        for left in (2, 1, 0):
            try:
                d = through_host(self, job, mode) if wants_door(self, job, mode) else self.agent_follow(job, mode)
                break
            except Fail as e:        # Windows may restart once more, minutes after the first time: what ran there is gone then, and is simply done again
                res = self.reboot(job, itself=True) if left and job.t.win and job.boot and not (job.gone or job.adrift) else False
                if res is False:
                    job.adrift = job.adrift or isinstance(e, Late)      # it may still begin: then the machine stays on
                    raise
                if res:
                    return {"result": "unhealthy", "health": "bad", "msg": "problemen na de herstart"}
            finally:
                if job.medium:
                    self.eject(job)
        try:
            self.packs(job)
        except (Fail, Skip, OSError, ValueError) as e:      # only for the overview: the result itself stays as it is
            self.log(job, f"lijst met wijzigingen niet bewaard: {e}")
        return d

    def packs_file(self, job):
        return self.dir / "packs" / f"{job.t.key.replace(':', '-')}.json"

    def packs(self, job):
        """Saves per machine what is ready and what has changed: [name, old version, new version, security]."""
        t, extra = job.t, {}
        if t.win:
            ready, done = self.win_packs(job)
        else:
            r = t.agent("packs", timeout=60)
            lines = r.out.splitlines()
            if "eof=1" not in lines:
                raise Fail(r.error or "onvolledig")
            ready, done = ([[*(printable(y)[:120] for y in x[2:].split("|")[:3]), x.endswith("|1")]
                            for x in lines if x.startswith(k) and x.count("|") == 3] if k in lines else None for k in ("r=", "d="))
            rel = next((x[4:] for x in lines if re.fullmatch(r"rel=(debian|ubuntu):[a-z]{3,20}", x)), None)
            if rel and (ready or done):
                extra = {"rel": rel, "src": dict(x[2:].split("|") for x in lines if re.fullmatch(r"s=[a-z0-9][a-z0-9+.-]*\|[a-z0-9][a-z0-9+.-]*", x))}
                release_seen(rel)
        f = self.packs_file(job)
        try:        # after a restart updating sometimes continues: then the oldest old version counts
            old = json.loads(f.read_text())
            was = {} if t.win else {x[0]: x for x in old["done"] or []}         # the log of Windows always tells the whole run
        except (OSError, ValueError, KeyError, TypeError):
            old, was = {}, {}
        if ready is None and done:      # the apps, after the packages: what was ready stays, without what has been done now
            ready = [x for x in old.get("ready") or [] if x[0] not in {y[0] for y in done}]
            extra = {k: old[k] for k in ("rel", "src") if k in old}
        for x in done or []:
            if x[0] in was:
                x[1], x[3] = was[x[0]][1], x[3] or was[x[0]][3]
            was[x[0]] = x
        done = [x for x in was.values() if x[1] != x[2]]
        try:
            extra["sec"] = wait_note(t.key, self.dir.name, ready, done, extra.get("src") or {})
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as e:       # no quorum: only the report of a central overview misses it
            self.log(job, f"niet onthouden sinds wanneer updates wachten: {e}")
        f.parent.mkdir(exist_ok=True, mode=0o700)
        write_atomic(f, json.dumps({"at": time.time(), "ready": ready, "done": done, **extra}, separators=(",", ":"), ensure_ascii=False))

    def win_packs(self, job):
        """Windows lists every update in the log, with the KB number in the title."""
        found, done, past = {}, {}, set()
        for line in (self.dir / f"{job.d['key']}.log").read_text(errors="replace").splitlines():
            if re.match(r"\S+ \S+ (--- herstarten|Windows is uit zichzelf nog een keer herstart)$", line):
                past = set(done)
                continue
            m = re.match(r"\S+ \S+ (?:\[[\d:]+\] )?(beschikbaar(?:, beveiliging)?|installeren|mislukt \([^)]*\)|niet meer nodig): (.+)", line)
            if not m:
                continue
            title = " ".join(m[2].split())[:400]        # a machine can write anything here: no endless line through the patterns below
            kb, ver = re.search(r"KB\d{6,8}", title), re.search(r"\(Version ([\d.]+)\)", title)
            name = re.sub(r"\s*(- KB\d+\s*)?\(Version [\d.]+\)|\s*[(-]\s*KB\d+\)?", "", title).strip()
            row = [printable(name)[:160], "", ver[1] if ver else kb[0] if kb else "", m[1].endswith("beveiliging") or found.get(title, [False])[-1] or bool(re.search(r"(?i)security update|beveiligings", name))]
            if m[1].startswith("beschikbaar"):
                found[title] = row
                if title in past:       # ready again after a restart: Windows undid it
                    done.pop(title, None)
            elif m[1] == "installeren":
                done[title] = row
            else:
                done.pop(title, None)
                if m[1] == "niet meer nodig":
                    found.pop(title, None)
        return [x for t, x in found.items() if t not in done], list(done.values())

    def eject(self, job):
        """Puts back what was in the CD drive."""
        (slot, old), job.medium = job.medium, None
        self.follow(job)
        r = job.t.node.run(["qm", "set", job.t.key, f"--{slot}", old], timeout=120)
        if r.rc:
            self.warn(job, f"Windows-ISO zit nog in het cd-station ({slot}), haal hem er zelf uit: {r.error}")
        else:
            self.log(job, f"cd-station {slot} teruggezet")

    def lend_iso(self, job):
        """DISM is missing files: find a Windows ISO of the same version and put it in the CD drive.
        Only if the VM already has a CD drive, because a new drive needs a restart."""
        g, found, slots = job.t, "", []
        job.patience = 1200
        try:
            g.reload()
            slots = sorted(((k, v) for k, v in g.conf.items() if re.fullmatch(r"(ide|sata|scsi)\d+", k)
                            and "media=cdrom" in v and "cloudinit" not in v), key=lambda x: not x[1].startswith("none"))
            isos = iso_choice(g, job.os_name, job.os_build) if slots else []
            if not slots:
                self.warn(job, "deze VM heeft geen cd-station voor een Windows-ISO: voeg er een toe, zet de VM uit en aan en kies Repareren")
            elif not isos:
                self.log(job, "geen Windows-ISO van deze versie gevonden in de opslag")
            for iso in isos:
                job.medium = job.medium or slots[0]
                r = g.node.run(["qm", "set", g.key, f"--{slots[0][0]}", f"{iso},media=cdrom"], timeout=120)
                if r.rc:
                    self.log(job, f"{iso} niet in het cd-station te leggen: {r.error}")
                    continue
                time.sleep(POLL * 8)        # Windows has to see the disc first
                r = g.agent("source", timeout=300)
                m = re.search(r"source=(\S.*)", r.out)
                self.log(job, f"{iso}: {'past bij deze Windows' if m else 'andere versie'}")
                if m:
                    found = iso
                    break
            if job.medium and not found:
                self.eject(job)
        except Fail as e:
            self.log(job, f"zoeken naar een Windows-ISO mislukt: {e}")
        g.agent("answer", "ja" if found else "nee" if slots else "geencd")

    def agent_follow(self, job, mode):
        t = job.t
        self.still(job)
        cfg = self.own(t)
        mine = secrets.token_hex(6)
        args = [f"id={mine}", f"role={t.kind}", f"maxrem={cfg['max_removals']}",
                f"autoremove={int(cfg['autoremove'])}", f"eula={int(cfg['windows_accept_eula'])}",
                f"extras={','.join(cfg['extras'])}", f"source={cfg['windows_source']}",
                f"off={','.join(v for k, v in OFFS.items() if not cfg.get(k, True))}",
                *(f"{v}=1" for k, v in ONS.items() if cfg.get(k) and (k != "security_only" or t.kind != "host")
                  and (k != "remove_leftovers" or mode != "remove")),
                *([f"proxy={job.proxy}"] if job.proxy else []), *self.soft_args(job, mode, cfg)]
        if APPS in cfg["extras"] and not t.win and cfg["hold"]:
            args.append(f"appoff={','.join(cfg['hold'])}".replace("*", "%"))       # the restricted account lets no star through
        if mode == "apps":
            args += job.extra_args
        if mode in ("update", "apps") and t.kind != "host" and not t.win and (cfg.get("before") or cfg.get("after")):
            args += [f"{k}={base64.b64encode(cfg[v].encode()).decode()}" for k, v in (("pre", "before"), ("post", "after")) if cfg.get(v)]
            args += [f"naam={re.sub(r'[^A-Za-z0-9._-]', '', t.name)}", f"nr={t.key}"]
        if t.door:          # nothing of your own gets through there
            left = [x for x in args if not re.match(r"(pre|post|naam|nr|rest)=|(drop|need)=.|needi=1", x)]
            if any(x.startswith(("pre=", "post=", "drop=", "need=")) for x in set(args) - set(left)):
                self.warn(job, "eigen commando's en software verwijderen of toevoegen gaan niet via het beperkte account")
            args = left
        job.touched = job.touched or mode != "check"
        mine_own = [x for x in args if x.startswith(("pre=", "post="))]      # may hold a password, and everybody in the machine can see how a program was started
        r = t.agent("start", mode, *(x for x in args if x not in mine_own), "stdin=1", data="\n".join(mine_own) + "\n") if mine_own else t.agent("start", mode, *args)
        if r.rc == 75:
            raise Fail("in deze guest loopt nog een eerdere update, probeer het later opnieuw")
        unsure = r.rc in (124, 255)         # no answer: it may have started anyway, the machine will tell us in a moment
        if r.rc != 0 and not unsure:
            raise Fail(f"agent start niet: {r.error}")
        first = r
        begin, lost, off = time.time(), None, 0
        limit = duration(self.cfg["timeout"]) * (2 if t.win and mode == "repair" else 1)    # DISM and sfc take long
        asked = False
        while True:
            time.sleep(POLL * 5 if t.win else POLL)     # starting PowerShell costs the VM more
            if job.gone:
                raise Fail("hangt")
            if time.time() - begin > limit:
                job.adrift = True
                raise Fail(f"duurt langer dan {self.cfg['timeout']}; de update loopt in de guest nog door")
            r = t.agent("poll", str(off))
            d, warns = self.parse(r.out)
            if unsure and r.rc == 0 and d.get("id") != mine:       # it is there, but nothing has started: this is still the result of an earlier job
                if time.time() - begin < (300 if t.win else 30) * t.pace * min(POLL, 1):      # Windows was already too busy to answer within two minutes
                    continue
                raise Late(f"agent start niet: {first.error}")
            if r.rc != 0 or "log" not in d:
                # Normal when the guest agent or the network is being updated right now
                lost = lost or time.time()
                self.follow(job)
                if time.time() - lost > (quiet := (1800 if t.win else 600) * t.pace):
                    job.adrift = True
                    raise Fail(f"{quiet // 60} minuten geen contact, de update loopt mogelijk nog: {r.error}")
                continue
            lost = None
            chunk = base64.b64decode(d["log"])
            off += len(chunk)
            if chunk or d.get("beat") != job.beat:
                job.seen, job.beat = time.monotonic(), d.get("beat")
            if chunk and job.told < LOG_MOST:      # the guest decides how much this is, and for hours
                said = chunk.decode(errors="replace")
                job.told += len(said) + 20 * len(said.splitlines())
                self.log(job, said)
                if job.told >= LOG_MOST:
                    self.warn(job, "de machine schrijft te veel in het log, de rest staat er niet bij")
            for w in warns:
                if len(job.d["warnings"]) < WARN_MOST:
                    self.warn(job, w)
            if "phase" in d:
                self.set(job, phase=d["phase"], pct=int(d["pct"]) if d.get("pct", "").isdigit() else None)
            if d.get("need") == "source" and not asked:
                asked = True
                self.lend_iso(job)
                continue
            if chunk:
                continue
            if d.get("state") == "done":
                # No connection, or a policy that forbids Microsoft: point at the other source
                if t.win and d.get("fatal") and "0x" in d.get("msg", "") and self.cfg["windows_source"] == "microsoft":
                    d["msg"] += ". Heb je een WSUS-server, gebruik dan --windows-source wsus"
                return d
            unsure = False
            if d.get("state") in ("dead", "none") or (d.get("state") == "start" and time.time() - begin > (300 if t.win else 90) * t.pace):
                raise Fail("te weinig geheugen, daardoor afgebroken: geef de machine wat meer en probeer het opnieuw" if d.get("oom")
                           else "de agent is onverwacht gestopt, zie het log")

    def follow(self, job):
        """Moved to another node (HA or live migration)? Then continue there."""
        g = job.t
        if g.kind == "host":
            return
        was = g.node.name
        if g.reload() and g.node.name != was:
            self.log(job, f"machine is verhuisd van {was} naar {g.node.name}")
            self.set(job, node=g.node.name)
