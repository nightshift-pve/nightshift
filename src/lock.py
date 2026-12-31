# ------------------------------------------------------------------ cluster lock
BOOT_ID = "/proc/sys/kernel/random/boot_id"


def born(text):
    """Which start of the computer, and when in it a process began: from its stat and the boot id. Together that never comes back."""
    f = text.rpartition(")")[2].split()
    return f"{f[-1]} {f[19]}" if len(f) > 20 else ""


def born_here(pid):
    try:
        return born(Path(f"/proc/{pid}/stat").read_text(errors="replace") + Path(BOOT_ID).read_text())
    except OSError:
        return ""


class ClusterLock:
    """One run at a time in the whole cluster (mkdir in /etc/pve is atomic across the cluster)."""
    place, program = LOCK, OURS        # and how its process can be recognised

    @classmethod
    def owner(cls):
        try:
            return json.loads((cls.place / "owner").read_text())
        except (OSError, ValueError):
            return None

    @classmethod
    def busy(cls, cluster):
        own = cls.owner()
        if not own:
            try:
                return {"node": "?", "run": "?"} if time.time() - cls.place.stat().st_mtime < 30 else None
            except OSError:
                return None
        node = cluster.nodes.get(own["node"])
        if not node:
            return None
        # After a reboot another nightshift may have this number: then it did not begin at the same moment
        r = node.run(["cat", *(f"/proc/{own['pid']}/{x}" for x in ("cmdline", "stat")), BOOT_ID]) if Path("/proc/self").exists() or not node.local \
            else node.run(["ps", "-o", "command=", "-p", str(own["pid"])])
        if r.rc == 0:
            return own if re.search(cls.program, r.out) and (not own.get("born") or born(r.out) in ("", own["born"])) else None
        return None if r.rc == 1 else own       # only a process that is not there gives this; no connection, no memory or a killed ssh says nothing

    @classmethod
    def acquire(cls, cluster, pid=None, run=""):
        if not cluster.quorate:
            raise Usage("het cluster heeft geen quorum, er wordt niets gestart")
        if not pve_there():
            raise Busy(f"{ETC_PVE} is er nu niet, er wordt niets gestart")       # it comes back by itself, so a schedule waits for it
        cleared = False
        for _ in range(3):
            try:
                cls.place.mkdir()
                break
            except FileExistsError:
                old = cls.owner()
                own = cls.busy(cluster)
                if own:
                    raise cls.taken(own, cluster.nodes.get(own["node"]))
                if cls.owner() == old:      # otherwise another node was just quicker to clean up
                    cls.release()
                    cleared = True
            except OSError as e:
                raise Usage(f"kan geen lock maken in {ETC_PVE}: {e.strerror}")
        else:
            raise Usage("kan de lock niet krijgen, probeer het zo nog eens")
        cls.assign(cluster, pid or os.getpid(), run)
        if cleared:
            mine = cls.owner()
            time.sleep(min(POLL, 1))
            if cls.owner() != mine:
                raise Busy("een andere node begon net iets eerder, probeer het zo nog eens")

    @staticmethod
    def taken(own, node):
        return Busy(f"er loopt al een run ({own['run']}) op node {own['node']}; " + (
            "die node is offline. Lock vrijgeven kan met: nightshift stop --force" if node and not node.online
            else "kijk daar mee met: nightshift watch"))

    @classmethod
    def assign(cls, cluster, pid, run, **more):
        (cls.place / "owner").write_text(json.dumps({"node": cluster.local.name, "pid": pid, "run": run, "born": born_here(pid), **more}))

    @classmethod
    def release(cls, run=None):
        """With run: only if it still belongs to that run. Someone else may have released it and started in the meantime."""
        if run and (cls.owner() or {}).get("run", run) != run:
            return
        for _ in range(10):
            try:
                (cls.place / "owner").unlink(missing_ok=True)
                cls.place.rmdir()
                return
            except FileNotFoundError:
                return
            except OSError:
                time.sleep(1)


# ------------------------------------------------------------------ snapshots and rollback
def snapshot_time(name):
    """None if it is not a snapshot made by nightshift; also when the name only looks like one."""
    m = SNAP_RE.match(name)
    try:
        return time.mktime(time.strptime(m[1], "%Y%m%d-%H%M%S")) if m else None
    except (ValueError, OverflowError):
        return None


def went_back(g):
    """No answer to a rollback, but Proxmox may still be at it: waits until nothing is busy with it any more. True when the machine is free afterwards."""
    end = time.time() + 3600 * min(POLL, 1)
    busy = rf"(pct|qm) rollback[ ]{g.key}[ ]|rollback[:]{g.key}[:]"      # not our own 'nightshift rollback', nor the shell on the other side that has this pattern in its command
    while time.time() < end:
        if g.reload() and g.node.run(["pgrep", "-f", busy], timeout=30).rc == 1:
            return g.reload() and not g.conf.get("lock")
        time.sleep(POLL * 5)
    return False


BACK_ON = "terug-aan.json"


def back_on(key, on):
    """Remembers that this machine is only off because it is being put back. When Nightshift or its node goes down right then, a next run turns it on."""
    LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(LOGDIR / "terug-aan.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        d = noted(BACK_ON)
        if on or key in d:
            write_atomic(LOGDIR / BACK_ON, json.dumps({**{k: v for k, v in d.items() if k != key}, **({key: {"at": time.time()}} if on else {})}))


def do_rollback(g, snap, on=False):
    """'on': it was running before the run began, so it has to run afterwards, also when it is off now because of the update."""
    g.reload()      # may have moved to another node in the meantime
    was = g.refresh_status()
    if on or was == "running":
        with contextlib.suppress(OSError):      # disk full: putting it back matters more
            back_on(g.key, True)
    try:
        roll_back(g, snap, on, was)
    except KeyboardInterrupt:       # it stays in the list: a next run looks whether it is still off
        raise
    except BaseException:
        with contextlib.suppress(OSError):
            back_on(g.key, False)
        raise
    with contextlib.suppress(OSError):
        back_on(g.key, False)


def roll_back(g, snap, on, was):
    had = g.conf.get("vmgenid", "")
    r = g.node.run([g.tool, "rollback", g.key, snap], timeout=1800)
    if r.rc != 0:
        if r.rc not in (124, 255) or not went_back(g):
            raise Fail(f"rollback mislukt: {r.error}")
        now = g.refresh_status()        # Proxmox turns a machine off to put it back: still on means that nothing happened
        if now == "running" or was != "running":
            if on and now != "running":
                g.node.run([g.tool, "start", g.key], timeout=300)
            raise Fail(f"rollback mislukt: {r.error}")
    keep_gen(g, had)
    if (on or was == "running") and g.refresh_status() != "running":
        r = g.node.run([g.tool, "start", g.key], timeout=300)
        if r.rc != 0:
            raise Fail(f"teruggezet, maar starten mislukt: {r.error}")


def prune_snapshots(cluster, keep, say):
    for g in cluster.guests:
        if not g.node.online:
            continue
        g.reload()
        for s in g.snaps:
            ts = snapshot_time(s)
            if ts is None or time.time() - ts < keep:
                continue
            if g.conf.get("lock"):
                say(f"{g.id} {g.name}: vergrendeld ({g.conf['lock']}), snapshot {s} blijft staan")
                continue
            r = g.node.run([g.tool, "delsnapshot", g.key, s], timeout=1800)
            say(f"{g.id} {g.name}: snapshot {s} " + ("verwijderd" if r.rc == 0 else f"NIET verwijderd: {r.error}"))
