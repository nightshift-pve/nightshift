class SafetyNet:
    """The way back: snapshot or backup beforehand, and putting a machine back."""

    def wants_net(self, g):
        return g.fw or self.cfg["snapshot"] or self.cfg["auto_rollback"] or "snapshot" in g.tags

    def wants_backup(self, g):
        return self.cfg["backup_first"] or "backup-first" in g.tags

    def ext_backup(self, job):
        """(when the last backup of a machine outside Proxmox was, how old it may be): what someone confirmed, or their own script."""
        g = job.t
        most = self.cfg["backup_max_age"] if self.cfg.get("with_backup") else ext_limit(self.cfg, g.key)
        return max(ext_confirmed(g.name, self.cfg["external"].get(g.name, "")), job.saved), most

    def safety(self, job, dry=False):
        """Makes a backup or snapshot if asked. Returns the name of the snapshot, or None."""
        g, cl = job.t, self.cluster
        self.still(job)
        job.patience = max(job.patience, 1800)      # reading a slow backup storage is not a machine that hangs
        if g.kind == "ext":
            if g.fw:
                raise Skip("geen vangnet: een firewall buiten Proxmox werk je zelf bij")
            at, most = self.ext_backup(job)
            self.set(job, backup=job.saved, btime=at or None, net=f"backup {when(at)}" if at else "geen")
            if ext_old(at, most):
                if not dry:
                    raise Skip(f"geen backup bevestigd. Is er een, geef dat dan door met: nightshift external confirm {g.name}" if not at else
                               f"geen backup bevestigd sinds {when(at)}, dat mag hoogstens {most} geleden zijn. Is er een nieuwe: nightshift external confirm {g.name}")
                self.warn(job, "geen backup bevestigd, daarom wordt hij niet bijgewerkt")
            elif not at and (self.wants_net(g) or self.wants_backup(g)):
                self.warn(job, "geen vangnet: deze machine staat buiten Proxmox")
            return None
        saved = self.wants_backup(g)
        if saved:
            if dry:
                self.set(job, net="nieuwe backup")
            else:
                cl.load_backups(g.node)
                self.vzdump(job)
            if not self.wants_net(g):
                return None
        elif self.cfg.get("with_backup"):
            try:
                if not cl.backup_of(g, duration(self.cfg["backup_max_age"])):
                    raise Skip(f"geen verse backup, die mag hoogstens {self.cfg['backup_max_age']} oud zijn")
            except Fail as e:
                raise Skip(f"geen verse backup te vinden: {e}")
        if not self.wants_net(g):
            try:
                b = cl.backup_of(g)
                self.set(job, backup=b["ctime"] if b else 0)
                self.set(job, net=f"backup {when(b['ctime'])}" if b else "geen", btime=b and b["ctime"])
            except Fail:
                self.set(job, net="onbekend")
            return None
        backup = None
        try:
            backup = cl.backup_of(g, duration(self.cfg["backup_max_age"]))
            newest = cl.backup_of(g)
            self.set(job, backup=newest["ctime"] if newest else 0)
        except Fail as e:
            self.log(job, str(e))
        gaps = g.not_in_backup()
        snap, why = self.snapshot(job, dry)
        if snap or not why:
            return snap
        if saved:
            self.log(job, f"geen snapshot, wel een nieuwe backup: {why}")
            return None
        if backup:
            if gaps:
                self.warn(job, f"vangnet is alleen de backup, zonder {', '.join(gaps)} ({why})")
            self.set(job, net=f"backup {when(backup['ctime'])}", btime=backup["ctime"])
            return None
        rule = "skip" if g.fw and self.cfg["no_safety_net"] == "continue" else self.cfg["no_safety_net"]
        if dry:
            self.set(job, net={"backup": "nieuwe backup", "skip": "geen", "continue": "geen"}[rule])
            self.warn(job, f"geen verse backup en geen snapshot mogelijk ({why})")
            return None
        if rule == "skip":
            raise Skip(f"geen vangnet: {why}")
        if rule == "continue":
            self.warn(job, f"zonder vangnet bijgewerkt: {why}")
            self.set(job, net="geen")
            return None
        self.vzdump(job, why)
        return None

    def snapshot(self, job, dry=False):
        """(name, "") when it worked, ("", reason) when it is not possible here. dry: only look."""
        g = job.t
        why = self.cluster.pool_full(g)
        if not why:
            kind = "lxc" if g.kind == "lxc" else "qemu"
            try:
                feat = g.node.api(f"/nodes/{g.node.name}/{kind}/{g.id}/feature", "--feature", "snapshot")
                if not feat.get("hasFeature"):
                    why = "storage of bind mount staat geen snapshot toe"
            except Fail as e:
                why = str(e)
        if why:
            return None, why
        if dry:
            self.set(job, net="snapshot")
            return None, ""
        self.set(job, phase="snapshot maken")
        job.patience = 1800
        job.touched = True
        while (snap := "pveupd-" + time.strftime("%Y%m%d-%H%M%S")) == job.d.get("snapshot"):
            time.sleep(.2)      # the packages took less than a second
        r = g.node.run([g.tool, "snapshot", g.key, snap, "--description", T("Gemaakt door nightshift")], timeout=1800)
        if r.rc and not (r.rc in (124, 255) and self.snapped(job, snap)):
            return None, f"snapshot mislukt: {r.error}"
        self.set(job, net="snapshot", snapshot=snap)
        return snap, ""

    def snapped(self, job, snap):
        """No answer, but Proxmox may still be at it: waits, and looks whether the snapshot came after all. Nothing may change in the machine meanwhile."""
        g, end = job.t, time.time() + 3600 * min(POLL, 1)
        job.patience = 3600 + 1800
        while True:
            there = g.reload()
            if there and g.conf.get("lock") != "snapshot":
                text = (ETC_PVE / "nodes" / g.node.name / ("lxc" if g.kind == "lxc" else "qemu-server") / f"{g.id}.conf").read_text(errors="replace")
                return snap in snap_times(text)
            if time.time() > end:
                raise Fail("de snapshot is na lang wachten nog niet klaar, daarom niet bijgewerkt" if there else "niet te zien of de snapshot klaar is, daarom niet bijgewerkt")
            job.seen = time.monotonic()
            time.sleep(POLL * 5)

    def backup_anyway(self, job):
        """There is nothing to update, but a backup was explicitly requested."""
        if not self.cfg.get("backup_always"):
            return "al bijgewerkt"
        self.still(job)
        self.cluster.load_backups(job.t.node)
        self.vzdump(job)
        return "al bijgewerkt, backup gemaakt"

    def vzdump(self, job, why=""):
        g, cl = job.t, self.cluster
        try:            # how much is free now, because other backups of this run are already on it
            now = g.node.api(f"/nodes/{g.node.name}/storage", "--enabled", "1")
        except Fail:
            now = cl.storages[g.node.name].values()
        stores = [s for s in now if "backup" in s.get("content", "") and s.get("active")]
        need, spot = g.backup_size(cl.backups[g.node.name].get(g.id, [])), lambda s: ("*" if s.get("shared") else g.node.name, s["storage"])
        free = lambda s: int(s.get("avail") or 0) - sum(cl.taken.get(spot(s), {}).values())
        want = self.cfg["backup_storage"]
        if want:
            stores = [s for s in stores if s["storage"] == want]
        else:
            stores = [s for s in stores if s.get("type") == "pbs" or free(s) > need]
        if not stores:
            raise Fail(f"backupopslag {want} is er niet op {g.node.name}, daarom niet bijgewerkt" if want else
                       f"geen vangnet: {why}, en geen backupstorage met genoeg ruimte" if why
                       else "geen backupstorage met genoeg ruimte, daarom niet bijgewerkt")
        store = max(stores, key=free)
        mine = cl.taken.setdefault(spot(store), {})
        mine[g.key] = need
        try:
            self.dump(job, store)
        finally:
            mine.pop(g.key, None)

    def dump(self, job, store):
        g = job.t
        if gaps := g.not_in_backup():
            self.warn(job, f"{', '.join(gaps)} gaat niet mee in de backup")
        self.set(job, phase="backup maken")
        job.touched = True
        job.patience = 4 * 3600     # vzdump of a container reports nothing on the way, and may be waiting for another

        def line(text):
            job.seen = time.monotonic()
            self.log(job, text)
            m = re.search(r"\b(\d+)% \(", text)
            if m:
                self.set(job, pct=int(m[1]))

        # --remove 0: never clean up existing backups because of this extra backup
        argv = ["vzdump", g.key, "--storage", store["storage"], "--mode", "snapshot", "--remove", "0",
                "--notes-template", "{{guestname}} - " + T("voor nightshift")]
        if store.get("type") != "pbs":
            argv += ["--compress", "zstd"]
        r = g.node.run(argv, timeout=12 * 3600, on_line=line)
        if r.rc != 0:
            raise Fail(f"geen vangnet: backup mislukt: {r.error}")
        now = int(time.time())
        self.set(job, net=f"backup {when(now)}", btime=now, backup=now, pct=None)

    def undo_if_bad(self, job, snap, res):
        g = job.t
        if res in ("failed", "unhealthy") and snap and self.cfg["auto_rollback"] and job.d.get("changed") and not job.gone:
            if why := going_back(g.key, g.conf.get("ostype", ""), g.conf.get("vmgenid", "")):       # whether another one is there and well cannot be seen from here
                self.warn(job, f"niet vanzelf teruggedraaid. {why}")
                return
            self.set(job, phase="terugdraaien")
            job.patience = 1800 + 3600 + 600
            why = job.d["msg"] if res == "failed" else "; ".join(job.d["warnings"][-2:]) or job.d["msg"]
            do_rollback(g, snap, on=True)
            self.set(job, result="rolledback", msg=f"teruggedraaid: {why}", updated=0, reboot=False, removed=[], upremoved=[], agents=[], autoremoved=0)
            with contextlib.suppress(OSError, ValueError):      # nothing has changed any more
                f = self.dir / "packs" / f"{g.key}.json"
                write_atomic(f, json.dumps({**json.loads(f.read_text()), "done": []}, separators=(",", ":"), ensure_ascii=False))
            if not was_restored(self.cfg, g.key) and self.cfg.get("hold_restored"):
                self.warn(job, not_held(g.name))
