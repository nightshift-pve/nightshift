# ------------------------------------------------------------------ restarting hosts one by one
# A service of its own, because this takes long and goes on after the host of Nightshift itself has restarted.
# Everything already done is in ROLL, so after an interruption it continues where it was.
ROLL = LOGDIR / "hosts-herstart.json"
ROLL_UNIT = "nightshift-hosts.service"
SHARED = {"pbs", "nfs", "cifs", "cephfs", "rbd", "iscsi", "iscsidirect", "glusterfs", "zfs"}
CORE = ("pve-cluster", "pvedaemon", "pveproxy", "pvestatd")
LOCAL_CD = "in het cd-station zit een cd uit lokale opslag"
LOCAL_SNAP = "een snapshot heeft nog een cd of schijf op lokale opslag"
LOCAL_DISK, HOST_DIR, HOST_DEV = "een schijf staat op lokale opslag", "een map van de host is gekoppeld", "er is hardware van de host gekoppeld"
NO_ROOM, NO_NET, NO_CPU = "past niet in het geheugen van de andere hosts", "het netwerk bestaat niet op een andere host", "de processor is op elke host anders"
NO_HA, HA_ONLY, NO_VOTES = "er is geen HA voor ingesteld", "HA mag dit alleen op deze host starten", "zonder quorum start HA niets"
IN_CARE = "de andere hosts staan in onderhoud"
HA_APART, HA_WITH = "HA houdt dit apart van een machine op de andere hosts", "HA houdt dit bij een andere machine, en die twee kunnen niet samen weg"


def quick(seconds):
    """In the tests the clock runs faster."""
    return seconds * min(1, POLL / 2)


def read_roll():
    try:
        d = json.loads(ROLL.read_text())
        return d if isinstance(d, dict) and isinstance(d["hosts"], list) else None
    except (OSError, ValueError, KeyError):
        return None


def storage_map():
    """{storage: (shared, nodes or None)} according to Proxmox."""
    out, name = {}, None
    try:
        text = (ETC_PVE / "storage.cfg").read_text()
    except OSError:
        text = ""
    for line in text.splitlines():
        if m := re.match(r"(\w+):\s*(\S+)", line):
            name = m[2]
            out[name] = [m[1] in SHARED, None]
        elif name and (m := re.match(r"\s+(shared|nodes)(?:\s+(.*))?$", line)):
            if m[1] == "nodes":
                out[name][1] = set((m[2] or "").replace(" ", "").split(","))
            elif m[1] == "shared":
                out[name][0] = m[2] != "0"
    return {k: tuple(v) for k, v in out.items()}


def guest_lines(g, older=False):
    """The lines of the config itself, with containers a line may occur more than once. older: those of its snapshots and of changes that still wait."""
    sub = "lxc" if g.kind == "lxc" else "qemu-server"
    try:
        text = (ETC_PVE / "nodes" / g.node.name / sub / f"{g.id}.conf").read_text(errors="replace")
    except OSError:
        return []
    out, main = [], True
    for line in text.splitlines():
        if line.startswith("["):
            main = False
        elif main is not older and ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            out.append((k.strip(), v.strip()))
    return out


def in_care(asked=False):
    """Hosts in the maintenance mode of HA, whoever asked for it. Nothing may go there. asked: only those for which it is still asked. A host that is off when it
    is no longer asked stays in it until it is back, and then HA ends it by itself."""
    try:
        d = json.loads((ETC_PVE / "ha/manager_status").read_text())
        want = {n for n, x in (d.get("node_request") or {}).items() if x.get("maintenance")}
        return want if asked else want | {n for n, x in (d.get("node_status") or {}).items() if x == "maintenance"}
    except (OSError, ValueError, AttributeError):
        return set()


class Room:
    """What each host has: storage, networks, processor and free memory. Fetched once, then used for the calculations."""

    def __init__(self, cluster):
        self.cl, self.stores, self.ha, self.care = cluster, storage_map(), ha_guests(), in_care()
        here = [n for n in cluster.nodes.values() if n.online]
        rows = {r.get("node"): r for r in cluster.local.api("/cluster/resources", "--type", "node")}
        use = cluster.local.api("/cluster/resources", "--type", "vm")
        self.used = {str(r.get("vmid")): int(r.get("mem") or 0) for r in use}

        def look(n):
            r = n.run(["sh", "-c", "ls /sys/class/net; echo; grep -m1 '^model name' /proc/cpuinfo"], timeout=30)
            if r.rc not in (0, 1) or "\n\n" not in r.out:
                raise Fail(f"{n.name} is nu niet te bekijken: {r.error}")
            nets, _, cpu = r.out.partition("\n\n")
            return n.name, set(nets.split()), cpu.strip()
        with ThreadPoolExecutor(8) as pool:
            found = list(pool.map(look, here))
        self.nets = {n: x for n, x, _ in found}
        self.cpu = {n: x for n, _, x in found}
        self.free, self.cores = {}, {}
        self.up = {n: int(r.get("uptime") or 0) for n, r in rows.items()}
        for n in here:
            r = rows.get(n.name, {})
            total = int(r.get("maxmem") or 0)
            self.free[n.name] = total - int(r.get("mem") or 0) - max(total // 20, 1 << 30)
            self.cores[n.name] = int(r.get("maxcpu") or 0)

    def need(self, g):
        """A VM may start using all of its memory, for a container what it uses now counts."""
        size = re.match(r"(?:current=)?(\d+)", g.conf.get("memory", "512"))
        full = int(size[1] if size else 512) << 20
        return full if g.kind == "vm" else min(full, max(self.used.get(g.key, 0) * 5 // 4, 64 << 20))

    def targets(self, g, home, cold=False):
        """(hosts this machine can go to, why not). cold: it starts there from nothing, so the processor may be another one."""
        go = {n for n in self.free if n != home and n not in self.care}
        if not go and len(self.free) > 1:
            return set(), IN_CARE
        disks = r"rootfs|mp\d+" if g.kind == "lxc" else r"(scsi|virtio|sata|ide|efidisk|tpmstate)\d+"
        cpu = False
        for k, v in guest_lines(g):
            first, *rest = v.split(",")
            opts = dict(x.split("=", 1) for x in rest if "=" in x)
            if re.fullmatch(disks, k) or k.startswith("unused"):
                if first in ("none", "cdrom") or cold and k.startswith("unused"):
                    continue
                if first.startswith("/"):
                    if opts.get("shared") == "1":
                        continue
                    return set(), HOST_DEV if first.startswith("/dev/") else HOST_DIR
                shared, nodes = self.stores.get(first.split(":", 1)[0], (False, None))
                if not shared and not k.startswith("unused"):       # a disk that is not in use Proxmox copies, if the other host has that storage too
                    return set(), LOCAL_CD if opts.get("media") == "cdrom" and "cloudinit" not in v else LOCAL_DISK
                go &= nodes or go
                if not go:
                    return set(), LOCAL_DISK
            elif re.fullmatch(r"hostpci\d+|ivshmem", k) or re.fullmatch(r"usb\d+", k) and "spice" not in v or re.fullmatch(r"(serial|parallel)\d+", k) and "/dev/" in v \
                    or re.fullmatch(r"dev\d+", k) and "/dev/net/tun" not in v:
                return set(), HOST_DEV
            elif re.fullmatch(r"virtiofs\d+", k) or k == "lxc.mount.entry" and "dev/net/tun" not in v:
                return set(), HOST_DIR
            elif re.fullmatch(r"net\d+", k) and (m := re.search(r"(?:^|,)bridge=([^,]+)", v)):
                go = {n for n in go if m[1] in self.nets[n]}
                if not go:
                    return set(), NO_NET
            elif k == "cpu" and g.kind == "vm":
                cpu = re.match(r"(cputype=)?(host|max)(,|$)", v) is not None
        for k, v in guest_lines(g, True) if not cold else ():       # Proxmox refuses to move it because of these too
            store = re.match(r"([^/:,]+):", v)
            if re.fullmatch(disks, k) and store and "cloudinit" not in v and not self.stores.get(store[1], (False, None))[0]:
                return set(), LOCAL_SNAP
        if g.kind == "vm":
            if cpu and not cold:
                go = {n for n in go if self.cpu[n] == self.cpu.get(home)}
                if not go:
                    return set(), NO_CPU
            number = lambda k: int(g.conf[k]) if g.conf.get(k, "").isdigit() else 1
            go = {n for n in go if not self.cores[n] or number("cores") * number("sockets") <= self.cores[n]}
        return go, "" if go else NO_CPU

    def pulled(self, move, home):
        """Which of these HA would put straight back, because it wants them on this host: only its maintenance mode keeps them away. With their friends."""
        def back(g, to):
            rule = self.ha.get(g.key)
            return bool(rule) and rule["back"] and rule["wish"].get(home, 0) > rule["wish"].get(to, 0)
        keys = {g.key for g, to in move if home in self.care and g.key in self.ha or back(g, to)}
        while more := {k for x in keys for k in self.ha[x]["with"]} - keys:
            keys |= more
        return keys

    def allowed(self, g, go, place):
        """What HA leaves of the hosts a machine could go to: (hosts, why not). place: where the others are by now."""
        rule = self.ha.get(g.key)
        if not rule or not go:
            return go, ""
        go = {n for n in go if (rule["only"] is None or n in rule["only"]) and n not in rule["never"]}
        if not go:
            return go, HA_ONLY
        go -= {place.get(k) for k in rule["apart"]}
        if not go:
            return go, HA_APART
        friends = {place[k] for k in rule["with"] if k in place}
        return go & (friends or go), HA_WITH

    def plan(self, home, sudden=False, votes=None):
        """Divides the running machines of a host over the others: ([(machine, target)], [(machine, why)]). sudden: only HA does something.
        Machines that HA keeps together go together or not at all; after a failure each of them starts on its own."""
        on = [g for g in self.cl.guests if g.status != "stopped" and not g.template]
        free, place, move, stay = dict(self.free), {g.key: g.node.name for g in on if g.node.name != home}, [], []
        here = {g.key: g for g in sorted((g for g in on if g.node.name == home), key=lambda g: (-self.need(g), g.id))}
        while here:
            some = [here.pop(next(iter(here)))]
            for g in some if not sudden else ():        # grows while we go along: a friend of a friend comes too
                some += [here.pop(k) for k in sorted(self.ha.get(g.key, {}).get("with", ())) if k in here]
            where, why = set(free), {}
            for g in some:
                go, no = self.targets(g, home, sudden) if not sudden or g.key in self.ha else (set(), NO_HA)
                left, rule = self.allowed(g, go, place)
                where &= left
                if not left:
                    why[g.key] = rule if go else no
            need = sum(self.need(g) for g in some)
            fits = [n for n in where if free[n] >= need]
            wish = lambda n: sum(self.ha[g.key]["wish"].get(n, 0) for g in some if g.key in self.ha)
            if not fits or votes is False:
                stay += [(g, why.get(g.key, HA_WITH if not where else NO_ROOM if not fits else NO_VOTES)) for g in some]
                continue
            best = max(fits, key=lambda n: (wish(n), free[n], n))
            free[best] -= need
            move += [(g, best) for g in some]
            place.update({g.key: best for g in some})
        return move, stay


def roll_seconds(move, stay, back=True):
    live = sum(g.kind == "vm" for g, _ in move)
    return round((live * 45 + (len(move) - live) * 30) * (2 if back else 1) + (90 if stay else 0) + 330)


def host_plans(cluster, need=()):
    """What happens to the machines of each host when it restarts, and when it suddenly fails. Changes nothing."""
    room, out, votes, ceph = Room(cluster), [], votes_now(cluster.local), Ceph(cluster.local)
    for n in cluster.nodes.values():
        if n.online:
            move, stay = room.plan(n.name)
            keeps = None if votes is None else votes[0] - votes_of(n.name) >= votes[1]
            go, down = room.plan(n.name, True, keeps)
            back = lambda g: g.key in room.ha or g.conf.get("onboot") == "1"
            out.append({"name": n.name, "self": n.local, "why": f"Herstart nodig, al {ago(room.up.get(n.name, 0))} aan" if n.name in need else f"Herstart is niet nodig, al {ago(room.up.get(n.name, 0))} aan",
                        "live": sum(g.kind == "vm" for g, _ in move), "kort": [g.name for g, _ in move if g.kind == "lxc"], "vast": [g.name for g, _ in stay],
                        "waarom": list(dict.fromkeys(w for _, w in stay)), "sec": roll_seconds(move, stay),
                        "moves": [{"id": g.key, "name": g.name, "node": t, "live": g.kind == "vm"} for g, t in move], "stays": [{"id": g.key, "name": g.name, "why": w} for g, w in stay],
                        "crash": {"go": [{"id": g.key, "name": g.name} for g, _ in go], "down": [{"id": g.key, "name": g.name, "why": w, "back": back(g)} for g, w in down]},
                        "votes": keeps, "fence": keeps is False and bool(room.ha), "ceph": ceph.without(n.name)})
    return out


class Ceph:
    """What Ceph loses together with a host. Only reads."""

    def __init__(self, node):
        self.now = ceph_state(node)
        if self.now is None:
            return
        ask = lambda *a: json.loads(node.run(["ceph", *a, "--format", "json"], timeout=30).out)
        try:
            self.mons = ask("mon", "dump")
            self.tree, self.pools = ask("osd", "tree")["nodes"], ask("osd", "pool", "ls", "detail")
            self.rules = {r["rule_id"]: [s["type"] for s in r["steps"] if str(s.get("op", "")).startswith("choose")] for r in ask("osd", "crush", "rule", "dump")}
        except (ValueError, KeyError, TypeError):
            self.now = self.now or "Ceph geeft niet alles door"
            self.mons = self.tree = None

    def without(self, name):
        """None without Ceph, otherwise [ok, unsure or bad, what that means, and what helps when it is bad]."""
        if self.now is None:
            return None
        if not self.tree or not self.mons:
            return ["unsure", self.now]
        try:
            return self.judge(name)
        except (KeyError, TypeError):
            return ["unsure", "Ceph geeft niet alles door"]

    def judge(self, name):
        there = {i: m["name"] for i, m in enumerate(self.mons["mons"])}
        up = [there[i] for i in self.mons.get("quorum", there)]
        if name in up and (len(up) - 1) * 2 <= len(there):
            return ["bad", "Ceph verliest de meerderheid van zijn monitors, dan staat alle opslag op Ceph stil", "Wat helpt: minstens drie monitors die allemaal draaien"]
        if not any(x["type"] == "host" and x["name"] == name and x.get("children") for x in self.tree):
            return ["unsure", self.now] if self.now else ["ok", "Ceph blijft werken"]
        stop, spread = [], []
        for p in self.pools:
            kinds = self.rules.get(p["crush_rule"], [])
            if not kinds or kinds[-1] == "osd":          # several copies may be on the same host
                spread.append(p["pool_name"])
            elif p["size"] - 1 < p["min_size"]:
                stop.append(p["pool_name"])
        if stop:
            return ["bad", f"Ceph zet {join_names(stop)} stil: er blijven te weinig kopieën over", "Wat helpt: één kopie meer in die pool, bijvoorbeeld size 3 met min_size 2"]
        if self.now:
            return ["unsure", self.now]
        return ["unsure", f"in Ceph kan {join_names(spread)} meer kopieën op één host hebben"] if spread else ["ok", "Ceph blijft werken"]


def ha_guests():
    """What HA wants with the machines it really keeps running: {machine: {only: hosts or None, never: hosts, wish: {host: how much}, apart, with: machines,
    back: does it return to the host that it wishes for}}."""
    ha = ETC_PVE / "ha"
    out, groups = {}, {x["_name"]: x for x in pve_sections(ha / "groups.cfg")}
    items = lambda text: [x.partition(":") for x in re.split(r"[,\s]+", text or "") if x]
    on = lambda x, k: k in x and x[k] in ("", "1", "yes", "on", "true")

    def hosts(rule, x, strict, no=False):
        """Hosts that are only a wish count more with a higher number, and the ones to avoid count less than all others."""
        nodes = {n: int(p) if p.isdigit() else 0 for n, _, p in items(x.get("nodes"))}
        rule["wish"] = {n: -1 if no else p + 1 for n, p in nodes.items()}
        if strict and nodes:
            rule["never" if no else "only"] = set(nodes)
    for x in pve_sections(ha / "resources.cfg"):
        if x["_kind"] in ("vm", "ct") and x.get("state", "started") in ("started", "enabled"):
            rule = out[x["_name"]] = {"only": None, "never": set(), "wish": {}, "apart": set(), "with": set(), "back": "failback" not in x or on(x, "failback")}
            if group := groups.get(x.get("group")):
                hosts(rule, group, on(group, "restricted"))
                rule["back"] = rule["back"] and not on(group, "nofailback")
    for x in pve_sections(ha / "rules.cfg"):       # the same since Proxmox VE 9, and there also which machines belong together or apart
        keys, no = {k for _, _, k in items(x.get("resources"))} & set(out), x.get("affinity") == "negative"
        for key in keys if not on(x, "disable") else ():
            if x["_kind"] == "node-affinity":
                hosts(out[key], x, on(x, "strict"), no)
            elif x["_kind"] == "resource-affinity":
                out[key]["apart" if no else "with"] |= keys - {key}
    return out


def ceph_state(node):
    """None without Ceph, otherwise '' if everything is in order, or what is wrong."""
    if not (ETC_PVE / "ceph.conf").exists():
        return None
    r = node.run(["sh", "-c", "command -v ceph"])
    if r.rc in (124, 255):          # no answer is not the same as no Ceph
        return f"Ceph geeft geen antwoord: {r.error}"
    if r.rc:
        return None
    r = node.run(["ceph", "status", "--format", "json"], timeout=60)
    try:
        d = json.loads(r.out)
        pg, osd = d["pgmap"], d["osdmap"]
        osd = osd.get("osdmap", osd)
        good = sum(x["count"] for x in pg.get("pgs_by_state", []) if {"active", "clean"} <= set(x["state_name"].split("+")))
        if good < pg.get("num_pgs", 0):
            return f"{pg['num_pgs'] - good} van {pg['num_pgs']} groepen in Ceph zijn nog niet hersteld"
        away = int((d.get("monmap") or {}).get("num_mons") or 0) - len(d.get("quorum") or [])
        if "quorum" in d and away > 0:
            return f"van de monitors van Ceph ontbreken er {away}"
        if osd["num_up_osds"] < osd["num_in_osds"]:
            return f"{osd['num_in_osds'] - osd['num_up_osds']} schijven van Ceph zijn weg"
        return ""
    except (ValueError, KeyError, TypeError, AttributeError):
        return f"Ceph geeft geen antwoord: {r.error}"


def votes_now(node):
    """(votes there are, votes needed), or None."""
    r = node.run(["pvecm", "status"], timeout=30)
    have = re.search(r"^Total votes:\s*(\d+)", r.out, re.M)
    want = re.search(r"^Quorum:\s*(\d+)", r.out, re.M)
    return (int(have[1]), int(want[1])) if have and want else None


def votes_left(node, name):
    """Does the cluster keep enough votes without this host?"""
    votes = votes_now(node)
    return bool(votes) and votes[0] - votes_of(name) >= votes[1]


def votes_of(name):
    """How many votes this host has; almost always one, but with two hosts someone may have given one of them more."""
    try:
        for block in re.findall(r"node\s*\{([^{}]*)\}", (ETC_PVE / "corosync.conf").read_text()):
            d = dict(re.findall(r"^\s*(\w+)\s*:\s*(\S+)", block, re.M))
            if d.get("name") == name:
                return int(d.get("quorum_votes", 1))
    except (OSError, ValueError):
        pass
    return 1


def has_ha():
    try:
        return bool(re.search(r"^(vm|ct):", (ETC_PVE / "ha/resources.cfg").read_text(), re.M))
    except OSError:
        return False


def in_ha(key):
    """Is this machine in HA, also when HA was just told to turn it off?"""
    return any(x["_name"] == key and x.get("state") != "ignored" for x in pve_sections(ETC_PVE / "ha/resources.cfg"))


def busy_lock(g):
    """A hibernated VM keeps its lock until someone wakes it up: nothing is running there."""
    return g.conf.get("lock", "suspended") != "suspended"


class Roll:
    """Carries out ROLL. Every step first looks at how things really are, so starting again is always possible."""

    def __init__(self):
        self.d = read_roll()
        if not self.d:
            raise Usage("er is niets om uit te voeren")
        self.cl = self.cfg = None

    def save(self, h=None, **kw):
        """The stop button writes in a file of its own, so we never overwrite anything of someone else here."""
        if h is not None:
            h.update(kw)
        else:
            self.d.update(kw)
        write_atomic(ROLL, json.dumps(self.d, ensure_ascii=False))

    def log(self, text):
        print(f"{time.strftime('%F %T')} {T(text)}", flush=True)

    def fresh(self, wait=0):
        """Reads the cluster again; after a restart it takes a while until everything answers."""
        end = time.monotonic() + quick(wait)
        while True:
            try:
                try:
                    self.cfg = load_config()
                except Usage as x:      # someone is just changing the settings: go on with the ones we had, or wait for better ones
                    if not self.cfg:
                        raise Fail(str(x)) from None
                self.cl = Cluster(self.cfg)
                if self.cl.quorate:
                    return self.cl
                e = Fail("het cluster heeft geen quorum")
            except (Fail, OSError, KeyError, ValueError, StopIteration) as x:
                e = x
            if time.monotonic() > end:
                raise Fail(f"het cluster geeft geen antwoord: {e}") from None
            time.sleep(quick(10))

    def guest(self, key):
        g = next((g for g in self.cl.guests if g.key == key), None)
        for n in range(6):
            if not g or not g.reload():
                return None
            try:
                g.refresh_status()
                return g
            except Fail:            # just on its way to another host, or a hiccup in the connection
                if n == 5:
                    raise
                time.sleep(quick(5))

    def ready(self, h):
        """May this host go down now? Otherwise what is in the way."""
        cl = self.fresh(300)
        off = [n.name for n in cl.nodes.values() if not n.online]
        if off:
            raise Fail(f"{join_names(off)} is niet bereikbaar")
        if h["name"] not in cl.nodes:
            raise Fail("deze host zit niet meer in het cluster")
        if len(cl.nodes) < 2:
            raise Fail("er is geen andere host")
        if has_ha() and not votes_left(cl.local, h["name"]):
            raise Fail("zonder deze host heeft het cluster geen quorum (of dat is niet te zien), en dan zet HA de andere hosts ook uit")
        end = time.monotonic() + quick(1800)
        while why := ceph_state(cl.local):
            if time.monotonic() > end:
                raise Fail(why)
            time.sleep(quick(20))
        if not self.d.get("ceph") and (bad := ceph_stops(cl, [h["name"]])):
            raise Fail(f"{bad[1]}. {bad[2]}")

    # -- machines
    def move(self, g, to):
        """Moves one machine and waits until it really runs there; with HA the command is only a request."""
        if has_ha() and (now := self.guest(g.key)) and now.node.name == to and now.status == "running" and not now.conf.get("lock"):
            return                      # HA already took it along with another machine
        argv = [g.tool, "migrate", g.key, to, *(["--online"] if g.kind == "vm" else ["--restart", "--timeout", "180"])]
        self.log(f"{g.name} ({g.key}) naar {to}")
        r = g.node.run(argv, timeout=4 * 3600, on_line=lambda x: None)
        end, last = time.monotonic() + quick(1200 if has_ha() else 180), time.monotonic() + quick(4 * 3600)
        while r.rc == 0:
            now = self.guest(g.key)
            if now and now.node.name == to and now.status == "running" and not now.conf.get("lock"):
                return
            if now and now.conf.get("lock") == "migrate":       # with HA this can take as long as it takes
                end = max(end, min(last, time.monotonic() + quick(180)))
            if time.monotonic() > end:
                raise Fail(f"{g.name} is niet aangekomen op {to}")
            time.sleep(quick(3))
        now = self.guest(g.key)
        if now and now.node.name == to and now.status == "running":     # the connection dropped, the move did not
            return
        with contextlib.suppress(Fail):     # a container is turned off for its move: never leave it like that
            self.power(g.key, True)
        raise Fail(f"{g.name} kan niet verhuizen: {(r.error or 'onbekend').splitlines()[-1][:200]}")

    def take(self, h, g, to):
        h["moved"] = [x for x in h["moved"] if x[0] != g.key] + [[g.key, to]]
        self.save(h)
        self.move(g, to)
        self.save(h, n=h["n"] + 1)

    def leave(self, h, held):
        """HA wants these on this host and would put them straight back. In its maintenance mode it moves them itself, and chooses where."""
        if not held or not self.care(h, True):      # an older Proxmox: ask it as with the others
            for g, to in held:
                self.take(h, g, to)
            return
        for g, _ in held:
            h["ha"] = [*(k for k in h.get("ha", []) if k != g.key), g.key]
            self.save(h)
            if to := self.settled(g.key, lambda n: n != h["name"], 1200):
                h["moved"] = [x for x in h["moved"] if x[0] != g.key] + [[g.key, to]]
            elif self.guest(g.key):
                raise Fail(f"HA verhuist {g.name} niet")
            self.save(h, n=h["n"] + 1)

    def settled(self, key, good, wait):
        """HA is moving this machine. The host where it runs once that host is good, or "" when that takes too long or the machine is no more."""
        end, last = time.monotonic() + quick(wait), time.monotonic() + quick(4 * 3600)
        while now := self.guest(key):
            lock = now.conf.get("lock")
            if good(now.node.name) and now.status == "running" and not lock:
                return now.node.name
            if lock == "migrate":               # as long as it takes
                end = max(end, min(last, time.monotonic() + quick(180)))
            if time.monotonic() > end:
                break
            time.sleep(quick(3))
        return ""

    def care(self, h, on):
        """The maintenance mode of HA: as long as it is on, HA puts nothing on this host. Only taken off if we set it. Is it on, or off, as asked?"""
        name, ask = h["name"], lambda what: self.cl.local.run(["ha-manager", "crm-command", "node-maintenance", what, h["name"]], timeout=60)
        if on:
            if name in in_care():
                return True
            if not has_ha():
                return False
            self.save(h, care=True)             # first: after a power cut it still has to come off
            r = ask("enable")
            if r.rc not in (0, 124):            # an older Proxmox does not have it, and a newer one says no while HA is switched off
                self.save(h, care=False)
                return False
        elif h.get("care"):
            r = ask("disable")
        else:
            return True
        end = time.monotonic() + quick(180)
        gone = lambda: not on and name not in in_care(True) and not self.boot_id(self.cl.nodes[name])
        while not (done := (name in in_care()) == on or gone()) and time.monotonic() < end:
            time.sleep(quick(3))
        if on and not done:
            self.care(h, False)
        elif not on and done and not r.rc:
            self.save(h, care=False)
        return done

    def power(self, key, on):
        g = self.guest(key)
        if not g:
            return
        want = "running" if on else "stopped"
        kind = "lxc" if g.kind == "lxc" else "qemu"
        path = f"/nodes/{g.node.name}/{kind}/{g.key}/status/" + ("start" if on else "shutdown")
        # What is in HA gets its plug pulled when the time is up, and Windows finishes updates while shutting down
        wait = 3600 if not on and g.kind == "vm" and in_ha(key) else 180
        tries, limit = 0, quick(wait + 240)
        end = time.monotonic() + limit
        while g.status != want:
            if tries < 3 and time.monotonic() > end - limit + tries * quick(120):
                tries += 1
                self.cl.local.run(["pvesh", "create", path, *([] if on else ["--timeout", str(wait)])], timeout=300)
                if not on and tries == 1:
                    tries = 3           # asking nicely once is enough
            if time.monotonic() > end:
                raise Fail(f"{g.name} start niet" if on else f"{g.name} sluit zelf niet af")
            time.sleep(quick(3))
            g = self.guest(key)
            if not g:
                return

    def late(self, key):
        """Asked to shut down and too slow: if it does go off after all, then it has to come back on."""
        end = time.monotonic() + quick(1800)
        with contextlib.suppress(Fail):
            while (g := self.guest(key)) and time.monotonic() < end:
                if g.status != "running":
                    return self.power(key, True)
                time.sleep(quick(20))

    def empty(self, h):
        """Takes everything off the host. What is stuck is only turned off once the rest has gone."""
        for _ in range(3):
            cl = self.fresh(60)
            if any(g.node.name == h["name"] and busy_lock(g) for g in cl.guests):
                self.unlocked(h)
                cl = self.fresh(60)
            for g in cl.guests:         # the list of Proxmox lags up to ten seconds behind, and longer with slow storage
                if g.node.name == h["name"] and g.status != "stopped":
                    g.refresh_status()
            room = Room(cl)
            move, stay = room.plan(h["name"])
            if not move and not stay:
                return
            if stay and self.d["vast"] == "skip" and not h["off"]:
                raise Skip("hier staan machines die niet kunnen verhuizen")
            total = h["n"] + len(move) + len(stay)
            self.save(h, of=total)
            keep = room.pulled(move, h["name"])
            for g, to in move:
                if g.key not in keep:
                    self.take(h, g, to)
            held, stuck = [x for x in move if x[0].key in keep], any(g.key in room.ha for g, _ in stay)
            if not stuck:
                self.leave(h, held)
            else:
                self.save(h, tied=True)     # they can only go on again here, and not while this host is in maintenance
            order = lambda x: (int(m[1]) if (m := re.search(r"order=(\d+)", x[0].conf.get("startup", ""))) else 10 ** 9, x[0].id)
            late = [g.key for g, _ in sorted(stay, key=order)]
            self.save(h, off=[k for k in late if k not in h["off"]] + h["off"])
            for k in reversed(late):
                self.save(h, slow=k)
                self.power(k, False)
                self.save(h, slow="", n=h["n"] + 1)
            if stuck:                   # in maintenance HA would copy these over the network, disks and all: so they had to be off first
                self.leave(h, held)
        raise Fail("er blijven machines bijkomen op deze host")

    def unlocked(self, h):
        """A backup or move that was already running may finish first."""
        end = time.monotonic() + quick(4 * 3600)
        while True:
            busy = [g for g in self.fresh(60).guests if g.node.name == h["name"] and busy_lock(g)]
            if not busy:
                return
            if time.monotonic() > end:
                raise Fail(f"{busy[0].name} is vergrendeld door Proxmox ({busy[0].conf['lock']})")
            time.sleep(quick(20))

    def back(self, h, undo=False):
        """Turns on what had to go off and brings back what was moved. Bringing back may fail: that machine is running fine."""
        self.fresh(300)
        if not h.get("kept") or h.get("tied"):      # kept: it was not in order before we began, and it has not been looked at since
            self.care(h, False)
        away = h["moved"] if undo or self.d["terug"] else []
        if h["name"] in in_care():      # somebody else put it in maintenance: what HA keeps stays where it is
            keeps = ha_guests()
            away = [x for x in away if x[0] not in keeps]
        self.save(h, n=0, of=len(away) + len(h["off"]))
        still = []
        for k in list(h["off"]):        # one that does not start must not keep the others off
            try:
                self.power(k, True)
                h["off"].remove(k)
            except Fail as e:
                still.append(self.name_of(k))
                self.note(h, str(e))
            self.save(h, n=h["n"] + 1)
        for k, place in away:
            try:
                if k in h.get("ha", ()):       # comes home by itself
                    self.settled(k, lambda n: n == h["name"], 600)
                g = self.guest(k)
                if g and g.node.name == place and g.status == "running":
                    self.move(g, h["name"])
            except (Fail, AttributeError) as e:
                self.note(h, f"niet teruggezet: {e}")
            self.save(h, n=h["n"] + 1)
        if still:
            raise Fail(f"{join_names(still)} start niet meer")

    def name_of(self, key):
        return next((g.name for g in self.cl.guests if g.key == key), key) if self.cl else key

    def note(self, h, text):
        self.log(f"{h['name']}: {text}")
        self.save(h, notes=[*h.get("notes", []), text][-20:])

    # -- the host itself
    def boot_id(self, node):
        r = node.run(["sh", "-c", "cat /proc/sys/kernel/random/boot_id"], timeout=20)
        return r.out.strip() if r.rc == 0 else ""

    def noout(self, on):
        """Ceph must not start moving data around for a host that will be back shortly. Only removed if we set it."""
        if on:
            if ceph_state(self.cl.local) is None:
                return
            r = self.cl.local.run(["ceph", "osd", "dump"], timeout=60)
            if r.rc or "noout" in r.out.partition("\npool")[0]:       # no answer: maybe someone else set it, and then we would take it away later
                return
            self.save(noout=True)
            self.cl.local.run(["ceph", "osd", "set", "noout"], timeout=60)
        elif self.d.get("noout"):
            r = self.cl.local.run(["ceph", "osd", "unset", "noout"], timeout=60)
            if r.rc == 0:
                self.save(noout=False)

    def reboot(self, h):
        node = self.cl.nodes[h["name"]]
        if not h["boot"]:
            now = self.boot_id(node)
            if not now:
                raise Fail("deze host geeft geen antwoord")
            for n in range(3):      # without this list nobody would see afterwards that storage stayed away
                try:
                    h["stores"] = [s["storage"] for s in node.api(f"/nodes/{h['name']}/storage", "--enabled", "1") if s.get("active")]
                    break
                except (Fail, KeyError, TypeError) as e:
                    if n == 2:
                        raise Fail(f"de opslag van deze host is niet te lezen: {e}") from None
                    time.sleep(quick(10))
            self.noout(True)
            self.care(h, True)          # nothing comes back before the host has been looked at
            self.save(h, boot=now, asked=0)
        end = time.monotonic() + quick(1800)
        while True:
            now = self.boot_id(node)
            if now and now != h["boot"]:
                return
            if now and time.time() - h["asked"] > quick(900):
                if h["asked"] and h["again"]:
                    raise Fail("deze host start niet opnieuw op")
                self.log(f"{h['name']} start opnieuw op")
                self.save(h, again=bool(h["asked"]), asked=time.time())
                node.run(["systemctl", "reboot"], timeout=30)
                if node.local:              # after this we are shut down ourselves; after starting up it continues here
                    time.sleep(quick(600))
            if time.monotonic() > end:
                raise Fail("deze host is na een half uur nog niet terug")
            time.sleep(quick(10))

    def check(self, h):
        """Is the host completely fine again? Only then may the next one go."""
        end, why = time.monotonic() + quick(900), ""
        while True:
            try:
                node = self.fresh(0).nodes[h["name"]]
                r = node.run(["systemctl", "is-active", *CORE], timeout=30)
                down = [n for n, x in zip(CORE, r.out.split()) if x != "active"]
                rows = {s["storage"]: s.get("active") for s in node.api(f"/nodes/{h['name']}/storage", "--enabled", "1")} if not down else {}
                gone = [s for s in h.get("stores", []) if s in rows and not rows[s]]
                why = ("deze host is nog niet terug in het cluster" if not node.online else f"dienst {down[0]} draait niet" if down
                       else f"opslag {join_names(gone)} is niet bereikbaar" if gone else "")
                if not why and not r.out.split():
                    why = "deze host geeft geen antwoord"
            except (Fail, KeyError) as e:
                why = str(e)
            if not why:
                break
            if time.monotonic() > end:
                raise Fail(why)
            time.sleep(quick(10))
        self.noout(False)
        end = time.monotonic() + quick(3600)
        while why := ceph_state(self.cl.local):
            if time.monotonic() > end:
                raise Fail(why)
            time.sleep(quick(20))
        r = self.cl.nodes[h["name"]].run(["systemctl", "list-units", "--state=failed", "--no-legend", "--plain"], timeout=30)
        failed = [x.split()[0] for x in r.out.splitlines() if x.strip()]
        if r.rc:
            self.note(h, "niet te zien of er diensten mislukt zijn op deze host")
        elif failed:
            self.note(h, f"mislukte diensten op deze host: {', '.join(failed[:10])}")

    def one(self, h):
        try:
            if h.get("why"):            # broken off while putting things back: finish that first
                raise Fail(h["why"])
            if h["st"] in ("wait", "move"):
                if h["st"] == "wait":
                    self.log(f"{h['name']} is aan de beurt")
                    self.save(h, st="move", start=time.time(), n=0, of=0, moved=[], ha=[], off=[], notes=[], boot="", asked=0, again=False, tied=False)
                self.ready(h)
                self.empty(h)
                self.save(h, st="boot", n=0, of=0)
            if h["st"] == "boot":
                self.fresh(900)
                if not h["asked"]:      # emptying and waiting can take hours: look again just before the restart, also whether something was turned on here
                    self.ready(h)
                    self.empty(h)
                self.reboot(h)
                self.save(h, st="check")
            if h["st"] == "check":
                self.check(h)
                self.save(h, st="back", kept=False)
            if h["st"] == "back":
                self.back(h)
                self.save(h, st="done", end=time.time())
                self.log(f"{h['name']} is klaar")
            return True
        except Skip as e:
            if h.get("moved"):
                with contextlib.suppress(Fail, OSError):
                    self.back(h, undo=True)
            if not h.get("kept"):
                with contextlib.suppress(Fail, OSError):
                    self.care(h, False)
            self.save(h, st="skip", msg=str(e), end=time.time())
            return True
        except (Fail, OSError, KeyError, StopIteration) as e:
            text = str(e) or type(e).__name__
            self.log(f"{h['name']}: {text}")
            was = h["st"]
            self.save(h, why=text)
            keep = (was == "check" or h.get("kept")) and h.get("care") and not h.get("tied")       # it is back but not in order, or was that already: HA may not put machines on it
            if was == "move" or was == "boot" and not h["asked"]:       # the host is still on: put everything back as it was
                try:
                    self.back(h, undo=True)
                except (Fail, OSError) as x:
                    self.note(h, str(x))
                if h.get("slow"):
                    self.late(h["slow"])
            elif was in ("boot", "check") and h.get("off") and self.boot_id(self.cl.nodes[h["name"]]):      # it is back, so do not leave anything off needlessly
                try:
                    self.back({**h, "moved": [], "care": h.get("care") and not keep})
                except (Fail, OSError, KeyError) as x:
                    self.note(h, str(x))
            if keep:
                self.save(h, kept=True)
                self.note(h, f"HA zet hier niets neer zolang deze host niet in orde is. Is hij dat weer, doe dan: ha-manager crm-command node-maintenance disable {h['name']}")
            else:
                with contextlib.suppress(Fail, OSError):
                    self.care(h, False)
            if h.get("off") and "start niet meer" not in text:
                text += f". Nog uit: {join_names([self.name_of(k) for k in h['off']])}"
            if gone := [k for k, _ in h.get("moved") or []]:
                with contextlib.suppress(Fail, OSError):        # without a fresh status: everything that was moved
                    here = {g.key for g in self.fresh(60).guests if g.node.name == h["name"]}
                    gone = [k for k in gone if k not in here]
                if gone:
                    text += f". Staat nog op een andere host: {join_names([self.name_of(k) for k in gone])}"
            self.save(h, st="bad", at=was, msg=text, end=time.time())
            return False

    def run(self):
        while True:         # after a restart a schedule may have started slightly earlier; that may finish first
            try:
                ClusterLock.acquire(self.fresh(1200), run="hosts")
                break
            except Busy:
                time.sleep(quick(20))
        bad = None
        try:
            for h in self.d["hosts"]:
                if h["st"] in ("done", "skip", "bad"):
                    bad = bad or (h if h["st"] == "bad" else None)
                    continue
                if h["st"] == "wait" and (bad or roll_stopped()):
                    self.save(h, st="skip", msg=f"niet begonnen, want bij {bad['name']} ging het mis" if bad else "gestopt")
                    continue
                if not self.one(h):
                    bad = h
            try:
                self.noout(False)
            except (Fail, AttributeError):
                pass
            for h in self.d["hosts"]:
                if h.get("kept"):
                    continue
                if h.get("care"):
                    with contextlib.suppress(Fail, OSError, AttributeError):
                        self.care(h, False)
                if h.get("care"):
                    self.note(h, f"HA houdt deze host nog in onderhoud, dat kon niet uit. Doe dat zelf met: ha-manager crm-command node-maintenance disable {h['name']}")
            if self.d.get("noout"):
                self.note(self.d["hosts"][-1], "Ceph staat nog op noout, dat kon niet uit. Doe dat zelf met: ceph osd unset noout")
        finally:
            ClusterLock.release("hosts")
        self.save(end=time.time())          # only finished once the next one can start
        return bad


def roll_stopped():
    return ROLL.with_suffix(".stop").exists()


def roll_unit(on):
    f = ETC / "systemd/system" / ROLL_UNIT
    if on:
        f.write_text("[Unit]\nDescription=nightshift hosts\nWants=network-online.target\nAfter=network-online.target pve-cluster.service corosync.service pvedaemon.service sshd.service\n"
                     "StartLimitIntervalSec=0\n\n"
                     f"[Service]\nExecStart={sys.executable} -I {os.path.realpath(__file__)} _hosts\nRestart=on-failure\nRestartSec=30\n\n[Install]\nWantedBy=multi-user.target\n")
        subprocess.run(["systemctl", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "enable", "--quiet", ROLL_UNIT], check=True)
        subprocess.run(["systemctl", "start", "--no-block", ROLL_UNIT], check=True)
    elif f.exists():
        subprocess.run(["systemctl", "disable", "--quiet", ROLL_UNIT], stderr=subprocess.DEVNULL)
        f.unlink(missing_ok=True)
        subprocess.run(["systemctl", "daemon-reload"])


class CephStops(Usage):
    """Restarting this host stops the storage on Ceph. Only someone who chooses that can have it."""


def ceph_stops(cl, names):
    """(host, why, what helps) of the first of these hosts that Ceph cannot do without, or None."""
    ceph = Ceph(cl.local)
    return next(((n, x[1], x[2]) for n in names if (x := ceph.without(n)) and x[0] == "bad"), None)


def roll_begin(names, vast="uit", terug=True, by="CLI", ceph=False):
    """Puts the task ready and starts the service. ceph: also when Ceph stops its storage because of it."""
    cl = Cluster(load_config())
    old = read_roll()
    if old and not old.get("end"):
        raise Usage("de hosts worden al herstart")
    if name := rehearsal_busy():
        raise Usage(f"er loopt een proef op een kopie van {name}, wacht die af of stop hem eerst: nightshift rehearse --stop")
    if by_itself(by) and paused(cl.cfg):
        raise Usage("het cluster is gepauzeerd, hervat dat eerst")
    odd = [n for n in names if n not in cl.nodes]
    if odd or not names:
        raise Usage(f"onbekende host: {odd[0]}" if odd else "geen host gekozen, er is niets gedaan")
    if len(cl.nodes) < 2:
        raise Usage("er is geen andere host om de machines naartoe te verhuizen")
    if not cl.quorate:
        raise Usage("het cluster heeft geen quorum, er wordt niets gestart")
    down = [n.name for n in cl.nodes.values() if not n.online]
    if down:
        raise Usage(f"{join_names(down)} is niet bereikbaar, er is niets gestart")
    own = lock_held(cl.local.name)
    if own:
        raise Busy(f"er loopt al een run ({own['run']}) op node {own['node']}; kijk daar mee met: nightshift watch")
    names = sorted(dict.fromkeys(names), key=lambda n: (cl.nodes[n].local, n))      # own host last
    if not ceph and (bad := ceph_stops(cl, names)):
        raise CephStops(f"{bad[0]} kan nu niet herstarten: {bad[1]}. {bad[2]}")
    LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    ROLL.with_suffix(".stop").unlink(missing_ok=True)
    ours = {*(h["name"] for h in old["hosts"] if h.get("care")), *old.get("ours", [])} & in_care(True) if old else set()       # still in maintenance because of us: it comes off when this goes well
    write_atomic(ROLL, json.dumps({"start": time.time(), "end": None, "by": by, "vast": vast, "terug": terug, "ceph": ceph, "noout": bool(old and old.get("noout")), "ours": sorted(ours - set(names)),
                                   "hosts": [{"name": n, "self": cl.nodes[n].local, "st": "wait", "n": 0, "of": 0, **({"care": True, "kept": True} if n in ours else {})} for n in names]}, ensure_ascii=False))
    try:
        roll_unit(True)
    except (OSError, subprocess.CalledProcessError) as e:
        ROLL.unlink(missing_ok=True)
        roll_unit(False)
        raise Fail(f"systemd start de taak niet: {e}") from None
    return names


def roll_told(d):
    """Is there still something to look at after the end?"""
    return any(h["st"] == "bad" or h.get("notes") for h in d["hosts"])


def show_roll():
    """For the web interface: how it stands. Finished and gone well is nothing to show any more."""
    d = read_roll()
    if not d or d.get("end") and not roll_told(d):
        return None
    return {"start": d["start"], "end": d.get("end"), "by": d["by"], "stop": roll_stopped() and not d.get("end"),
            "hosts": [{"name": h["name"], "self": h["self"], "st": h["st"], "n": h["n"], "of": h["of"], "msg": h.get("msg", ""), "notes": h.get("notes", [])[-5:]} for h in d["hosts"]]}


def cmd_roll(argv):
    """Internal: carries out the task that was put ready."""
    d = read_roll()
    if not d and ROLL.exists():     # machines may be off because of this, and only this file knew which
        with contextlib.suppress(Exception):
            notify(load_config()["notify"], {"run": "", "jobs": []}, "De lijst van het herstarten is beschadigd, dus Nightshift kan het niet afmaken. Kijk welke machines "
                   "uit staan, en bij Ceph of noout nog aan staat.", "Hosts herstarten is gestopt")
        os.replace(ROLL, ROLL.with_suffix(".stuk"))
    if not d or d.get("end"):
        roll_unit(False)
        return 0
    bad = Roll().run()
    d = read_roll()
    roll_unit(False)
    done = [h["name"] for h in d["hosts"] if h["st"] == "done"]
    if bad:
        with contextlib.suppress(Exception):
            notify(load_config()["notify"], {"run": "", "jobs": []}, "\n".join(f"{bad['name']}: {t}" for t in [bad["msg"], *bad.get("notes", [])]), "Hosts herstarten is gestopt")
    elif told := [f"{h['name']}: {x}" for h in d["hosts"] for x in h.get("notes", [])]:
        with contextlib.suppress(Exception):
            notify(load_config()["notify"], {"run": "", "jobs": []}, "\n".join(told[:20]), "Hosts zijn herstart, kijk nog even mee")
    if done:        # then it is right again straight away whether a restart is still needed
        subprocess.run([sys.executable, "-I", os.path.realpath(__file__), "check", *(f"host:{n}" for n in done), "--plain"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    return 0


ROLL_TEXT = {"wait": "wacht", "move": "machines verhuizen", "boot": "start opnieuw op", "check": "wordt nagekeken", "back": "machines gaan terug", "done": "klaar",
             "skip": "overgeslagen", "bad": "mislukt"}


# -- ready for the next Proxmox: the checklist of Proxmox itself, which only looks. What it says is English and stays as it is, what to do comes from here.
READY_URL = "https://pve.proxmox.com/wiki/Upgrade_from_8_to_9"
READY_DO = tuple((re.compile(rx, re.I), text) for rx, text in (
    (r"updates for the following packages|proxmox-ve package is too old", "Werk deze host eerst bij en herstart hem"),
    (r"unsuitable|unexpected running and installed kernel", "Herstart deze host, dan draait hij op de nieuwste kernel"),
    (r"nodes are offline|lost quorum|total votes < expected", "Zorg eerst dat alle hosts aan staan en het cluster quorum heeft"),
    (r"less than three quorum-providing", "Dit houdt niets tegen. Zolang de ene host herstart, kan de andere niets starten of wijzigen"),
    (r"Ceph .* is to+ old for upgrade|Ceph version too low", "Werk eerst Ceph bij, daarna pas Proxmox"),
    (r"'noout' flag not set", "Zet dit vlak voor de upgrade aan: ceph osd set noout"),
    (r"Ceph health reported", "Kijk met ceph -s wat er is, en los dat eerst op"),
    (r"enabled but not active|^activating '", "Maak deze opslag weer bereikbaar, of zet hem uit in Proxmox"),
    (r"glusterfs", "Proxmox 9 kent GlusterFS niet meer. Verplaats de schijven naar andere opslag en haal deze opslag weg"),
    (r"have snapshots with an old", "Haal die snapshots weg als je ze niet meer nodig hebt"),
    (r"hibernated with an old", "Zet deze VM's aan en sluit ze daarna gewoon af"),
    (r"live snapshots with an old", "Haal die snapshots weg als je ze niet meer nodig hebt"),
    (r"have an old machine version", "Kies bij deze VM's een nieuwere machineversie, onder Hardware"),
    (r"'VM\.Monitor' privilege", "Pas die eigen rollen na de upgrade aan, onder Datacenter, Permissions, Roles"),
    (r"does not support running in a unified cgroup", "Het systeem in die container is te oud. Zet daar eerst een nieuwere versie op"),
    (r"legacy hybrid cgroup", "Haal systemd.unified_cgroup_hierarchy=0 uit de opstartregel van de kernel en herstart"),
    (r"mixed old and new package repository", "Laat alle repo's naar dezelfde versie van Debian wijzen"),
    (r"systemd-timesyncd is not the best", "Niet nodig voor de upgrade, wel beter: apt install chrony"),
    (r"time synchronisation daemon", "Laat de klok gelijk lopen: apt install chrony"),
    (r"systemd-boot meta-package installed", "Lees eerst de uitleg achter de link, en haal dan het pakket systemd-boot weg"),
    (r"EFI System Partition", "Koppel de EFI-partitie op /boot/efi en zet dat in /etc/fstab"),
    (r"grub-efi-amd64 meta-package not installed", "Doe op deze host: apt install grub-efi-amd64"),
    (r"dkms modules found|vGPU", "Kijk of de maker daarvan al een versie voor Proxmox 9 heeft"),
    (r"microcode", "Zet bij de repo's non-free-firmware aan en installeer het pakket dat hier staat"),
    (r"legacy '(filter|group)' section|notification configuration", "Wijzig iets bij Datacenter, Notifications en sla het op, dan verdwijnen de oude regels vanzelf"),
    (r"legacy 'notification-|backup job configuration", "Open die backuptaak in Proxmox en sla hem opnieuw op"),
    (r"externally managed RBD", "Doe op deze host: /usr/share/pve-manager/migrations/pve-rbd-storage-configure-keyring"),
    (r"free space on root|expected to consume", "Maak eerst ruimte vrij op de schijf van deze host"),
    (r"sysctl", "Verplaats je eigen regels naar een bestand in /etc/sysctl.d"),
    (r"Resolved node IP|Failed to resolve hostname", "Zet het juiste adres van deze host in /etc/hosts"),
    (r"running guest\(s\) detected", "Zet ze vlak voor de upgrade uit, of verplaats ze naar een andere host"),
    (r"CIFS credentials", "Niets te doen, dat regelt de upgrade zelf"),
    (r"DB file in .* has not been migrated", "Werk deze host eerst bij en herstart hem"),
    (r"not yet rebooted", "Herstart deze host"),
    (r"maxfiles", "Vervang de oude instelling maxfiles door prune-backups"),
    (r"thin_check_options", "Zet --clear-needs-check-flag erbij, in /etc/lvm/lvm.conf"),
    (r"multiple content types", "Geef elk soort inhoud van die opslag een eigen map"),
    (r"content type", "Sta bij die opslag dat soort inhoud toe, onder Datacenter, Storage"),
    (r"'lxc.cgroup' keys", "Zet in die containers lxc.cgroup om naar lxc.cgroup2"),
    (r"systemd-boot package installed on legacy", "Dit pakket is hier niet nodig: apt remove systemd-boot"),
    (r"following command|manually:", "Voer de opdracht uit die erbij staat"),
))


def ready_lines(text):
    """The checklist as [[WARN or FAIL, what it says], ...]; None when it did not get to the end."""
    text, out, now = re.sub(r"\x1b\[[\d;]*m", "", text), [], None
    for line in text.splitlines():
        m = re.match(r"(PASS|INFO|SKIP|NOTICE|WARN|FAIL): ?(.*)", line)
        if m:
            now = [m[1], m[2].strip()] if m[1] in ("WARN", "FAIL") else None
            if now:
                out.append(now)
        elif not line.strip() or line.startswith("= "):      # an empty line ends it, except right after the word itself
            now = now if now and not now[1] else None
        elif now:
            now[1] = f"{now[1]} {line.strip()}".strip()
    return out if re.search(r"^FAILURES:", text, re.M) else None


def host_ready(node):
    """Can this host go to Proxmox 9? Runs the checklist of Proxmox on it, which changes nothing."""
    out = {"name": node.name, "v": "", "st": "un", "say": "", "rows": []}
    if not node.online:
        return {**out, "say": "is offline, niet bekeken"}
    try:
        out["v"] = str(node.api(f"/nodes/{node.name}/version")["version"])[:20]
        major = int(out["v"].split(".")[0])
    except (Fail, KeyError, TypeError, ValueError) as e:
        return {**out, "say": f"niet te zien welke Proxmox hier draait: {e}"}
    if major != 8:
        return {**out, "st": "ok", "say": f"draait al op Proxmox {major}, er hoeft niets te gebeuren"} if major > 8 else {
            **out, "st": "bad", "say": f"draait op Proxmox {major}, die moet eerst naar 8"}
    r = node.run(["pve8to9", "--full"], timeout=900)
    if r.rc == 127:
        return {**out, "st": "bad", "say": f"deze Proxmox is te oud voor de controle (pve8to9 ontbreekt). Werk hem eerst bij: nightshift run host:{node.name}"}
    rows = ready_lines(r.out)
    if rows is None:
        return {**out, "say": f"de controle van Proxmox kwam niet tot het eind: {r.error}"}
    out["rows"] = [{"bad": k == "FAIL", "raw": x[:600], "todo": next((d for rx, d in READY_DO if rx.search(x)), "Zoek dit op in de handleiding van Proxmox")} for k, x in sorted(rows, key=lambda x: x[0] != "FAIL")]
    bad = sum(x["bad"] for x in out["rows"])
    look = len(rows) - bad
    say = "klaar voor Proxmox 9"
    if bad:
        say = f"nog niet klaar, eerst doen: {bad}, nakijken: {look}" if look else f"nog niet klaar, eerst doen: {bad}"
    elif look:
        say = f"niets houdt de upgrade tegen, nakijken: {look}"
    return {**out, "st": "bad" if bad else "up" if rows else "ok", "say": say}


def show_ready(names):
    cl = Cluster(load_config())
    names = [x.removeprefix("host:") for part in names for x in part.split(",") if x] or list(cl.nodes)
    if odd := [n for n in names if n not in cl.nodes]:
        raise Usage(f"onbekende host: {odd[0]}")
    on, bad = colors(), False
    print("KLAAR VOOR PROXMOX 9")
    with ThreadPoolExecutor(4) as pool:
        for x in pool.map(host_ready, (cl.nodes[n] for n in dict.fromkeys(names))):
            bad = bad or x["st"] in ("bad", "un")
            print(Said(paint(f"  {x['name']:<18} {x['v'] + '  ' if x['v'] else ''}{T(x['say'])}", {"ok": "green", "up": "yellow"}.get(x["st"], "red"), on)), flush=True)
            for y in x["rows"]:
                print(Said(f"    {'✘' if y['bad'] else '!'} {y['raw']}\n      {T(y['todo'])}"))
    print(f"\nDit kijkt alleen, er is niets veranderd. De upgrade zelf doe je met de hand, host voor host:\n{READY_URL}")
    return int(bad)


def show_down(names):
    """What happens if a host goes down: once planned, once all of a sudden."""
    got = host_plans(Cluster(load_config()))
    names = [x.removeprefix("host:") for part in names for x in part.split(",") if x]
    if odd := [n for n in names if n not in [x["name"] for x in got]]:
        raise Usage(f"onbekende host: {odd[0]}")
    line = lambda label, text: print(Said(f"  {T(label):<18} {text}"))
    for x in got:
        if names and x["name"] not in names:
            continue
        print(Said(x["name"] + (f" ({T('hier draait Nightshift')})" if x["self"] else "")))
        some = bool(x["moves"] or x["stays"])
        print("  Geplande herstart" if some else "  er draait hier geen enkele machine")
        for m in x["moves"]:
            line("  verhuist", f"{m['name']} → {m['node']}" + ("" if m["live"] else f", {T('start daar opnieuw op')}"))
        for m in x["stays"]:
            line("  even uit", f"{m['name']}: {T(m['why'])}")
        if some:
            print("  Plotselinge uitval")
        for m in x["crash"]["go"]:
            line("  start elders", m["name"])
        for m in x["crash"]["down"]:
            line("  blijft uit", f"{m['name']}: {T(m['why'])}, {T('start weer mee met de host' if m['back'] else 'zet je daarna zelf weer aan')}")
        line("Quorum", T(votes_text(x)))
        if x["ceph"]:
            line("Ceph", T(x["ceph"][1]))
        print("")
    print("Er is niets veranderd. Bij plotselinge uitval verhuist er niets, alleen HA start machines elders.")
    return 0


def votes_text(x):
    if x["votes"] is None:
        return "niet te bekijken"
    if x["votes"]:
        return "blijft, het cluster werkt door"
    return "weg: er kan niets meer starten of veranderen" + (", en hosts met HA-machines starten zelf opnieuw op" if x["fence"] else "")


def cmd_hosts(argv):
    p = parser("hosts")
    p.add_argument("what", nargs="?", choices=("restart", "stop", "ready", "down"))
    p.add_argument("names", nargs="*")
    p.add_argument("--skip-fixed", action="store_true")
    p.add_argument("--leave", action="store_true")
    p.add_argument("--ceph-stop", action="store_true")
    a = p.parse_args(argv)
    if a.what == "ready":
        return show_ready(a.names)
    if a.what == "down":
        return show_down(a.names)
    d = read_roll()
    busy = d and not d.get("end")
    if a.what == "stop":
        if not busy:
            print("Er worden nu geen hosts herstart.")
            return 0
        ROLL.with_suffix(".stop").touch()
        print("De host die nu bezig is wordt afgemaakt, daarna stopt het.")
        return 0
    need = {m["name"] for m in machines(Runs().all())[2] if m["kind"] == "host" and m["reboot"]}
    if a.what == "restart":
        names = [x.removeprefix("host:") for part in a.names for x in part.split(",") if x] or sorted(need)
        if not names:
            print("Geen enkele host heeft een herstart nodig. Toch doen: nightshift hosts restart NAAM")
            return 0
        try:
            names = roll_begin(names, "skip" if a.skip_fixed else "uit", not a.leave, os.environ.get("PVU_BY") or "CLI", a.ceph_stop)
        except CephStops as e:
            raise Usage(f"{e}\nToch doen, dan staat die opslag even stil: nightshift hosts restart {' '.join(names)} --ceph-stop") from None
        print(f"Begonnen, één voor één: {', '.join(names)}\nMeekijken kan met: nightshift hosts")
        return 0
    if d and (busy or roll_told(d)):
        print("HOSTS HERSTARTEN" + ("" if busy else ", gestopt" if any(h["st"] == "bad" for h in d["hosts"]) else ", klaar"))
        for h in d["hosts"]:
            count = f" {h['n']}/{h['of']}" if h["of"] and h["st"] in ("move", "back") else ""
            print(Said(f"  {h['name']:<18} {T(ROLL_TEXT[h['st']])}{count}" + (f": {T(h['msg'])}" if h.get("msg") else "")))
            for x in h.get("notes", []):
                print(Said(f"  {'':<18} {T(x)}"))
        if busy:
            return 0
        print("")
    print("HOSTS")
    for x in host_plans(Cluster(load_config()), need):
        print(Said(f"  {x['name']:<18} {T(x['why'])}" + (f" ({T('hier draait Nightshift')})" if x["self"] else "")))
        for n, text in ((x["live"], f"{x['live']} verhuizen zonder onderbreking"), (len(x["kort"]), f"even opnieuw gestart: {', '.join(x['kort'])}"),
                        (len(x["vast"]), f"even uit: {', '.join(x['vast'])}")):
            if n:
                print(Said(f"  {'':<18} {T(text)}"))
        for w in x["waarom"]:
            print(Said(f"  {'':<18} - {T(w)}"))
    print("\nAlles wat nodig is herstarten: nightshift hosts restart\nWat er gebeurt als een host uitvalt: nightshift hosts down")
    return 0
