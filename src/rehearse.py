# ------------------------------------------------------------------ rehearsing on a copy
# Before a machine gets its updates, a copy made from its own newest backup gets them, in a closed network (closed.py), and is compared with itself.
# Three answers: good, bad, and "cannot be judged" for everything that is not certain. The worst mistake here would be to take away a real machine, so every
# way to that goes through may_go() and loose_disks(), and what is not certainly a copy stays and is told.

# What was proven on a real Proxmox. Everything else cannot be judged, and is told beforehand. A proof opens the next one by making it True.
# Per system, by the name it gives itself, the versions, or True or False when there are none. A family is no system: that one is right says nothing about its relatives.
# For databases the system it was proven on.
PROOF = {"lxc debian": ("12", "13"), "vm debian": ("12", "13"),
         "lxc ubuntu": ("22.04", "24.04", "26.04"), "vm ubuntu": ("24.04",), "lxc rocky": ("9", "10"), "vm rocky": ("9",), "lxc alpine": ("3.22", "3.23", "3.24"), "vm alpine": False,
         "vm windows": False, "mariadb": ("lxc debian 13",), "postgresql": ("lxc debian 13",), "database": False, "domain": False}
CODENAMES = {"bookworm": "12", "trixie": "13", "jammy": "22.04", "noble": "24.04", "resolute": "26.04"}
PROOF_SIGNS = {"database": (re.compile(r"(mysqld?|mariadbd?|percona)([-.@].*server.*|@.*|-\d.*)?|(default-)?mysql-server.*|postgresql(@.*|-\d+)?|mongod|mongodb(-org)?(-server)?|(redis|valkey)(-server)?(@.*)?|influx(d|db2?)|"
                                       r"mssql(server|\$.*)|clickhouse-server|elasticsearch|opensearch|couchdb|cassandra|mssql-server|firebird.*|neo4j|rethinkdb|etcd(-server)?", re.I), "kan nog niet bij deze databaseserver"),
               "domain": (re.compile(r"samba-ad-dc|slapd|ipa(-server)?|freeipa-server|krb5-kdc|dirsrv(@.*)?|389-ds(-base)?|ntds", re.I), "kan nog niet bij een domeincontroller")}
OWN_SIGNS = {"mariadb": re.compile(r"mariadbd?([-.@].*server.*|@.*|-\d.*)?", re.I), "postgresql": re.compile(r"postgresql(@.*|-\d+)?", re.I)}      # databases that have a proof of their own

COPIES = ETC_PVE / "nightshift-copies"      # the journal: one line per copy, visible on every node
COPY_FIRST, COPY_LAST, COPY_LONGEST = 990001, 999999, 4 * 3600
COPY_FULL = 90      # a storage may not get fuller than this many percent with a copy on it
COPY_AWAY = 95, 512     # while a copy runs: fuller than this many percent, or less memory (MB) left on the node, and the copy goes. The real machines need it
COPY_NET = ClosedNet(None)                  # its names and addresses
REHEARSED = LOGDIR / "rehearsed.json"       # {number: the last result}
REHEARSAL_VALID, REHEARSAL_NIGHTS = 14 * 86400, 5
# Without mtu: a card that wants more than the 1500 of the closed network is not started by Proxmox at all
COPY_NETS = ("name", "hwaddr", "ip", "ip6", "gw", "gw6", "type", "virtio", "e1000", "e1000e", "vmxnet3", "rtl8139", "queues")
COPY_KEEPS = {"lxc": "arch cores cpulimit features hostname memory nameserver searchdomain ostype swap unprivileged timezone".split(),
              "vm": "agent balloon bios boot cores cpu kvm machine memory name numa ostype scsihw smbios1 sockets vga vmgenid".split()}
COPY_DISKS = {"lxc": re.compile(r"rootfs|mp\d+"), "vm": re.compile(r"(scsi|virtio|sata|ide)\d+|efidisk0|tpmstate0")}
ANY_DISK = re.compile(r"rootfs|(mp|unused|scsi|virtio|sata|ide|efidisk|tpmstate|dev|hostpci|usb|virtiofs)\d+|vmstate")


# Does anything come out of one of these serial ports within so many seconds?
CONSOLE = """import select, socket, sys, time
end, ports = time.time() + float(sys.argv[1]), []
for x in sys.argv[2:]:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(5)
    try:
        s.connect(x)
        ports.append(s)
    except OSError:
        pass
while ports and time.time() < end:
    for s in select.select(ports, [], [], .2)[0]:
        got = s.recv(4096)
        if got.strip():
            sys.exit(print("moves"))
        if not got:
            ports.remove(s)
"""


# Is the gateway there, asked from inside a copy. Alpine has no bash
REACHES = (f'if command -v bash >/dev/null; then timeout 5 bash -c "exec 3<>/dev/tcp/{COPY_NET.gate}/{COPY_NET.port}"; else timeout 10 nc -w 5 {COPY_NET.gate} {COPY_NET.port} </dev/null >/dev/null; fi')


class Halt(BaseException):
    """Somebody stops it. Not an ordinary error, so nothing on the way takes it for one."""


class CopyLock(ClusterLock):
    """One copy at a time in the whole cluster. Whoever holds it may make and take away copies, nobody else."""
    place, program = COPIES / "busy", r"\b_?(rehearse|rehearsals|copies)\b"

    @classmethod
    def acquire(cls, cluster, pid=None, run=""):
        with contextlib.suppress(OSError):          # the lock itself tells what is wrong
            if cluster.quorate and pve_there():
                COPIES.mkdir(exist_ok=True)
        super().acquire(cluster, pid, run)

    @classmethod
    def busy(cls, cluster):
        own = cls.owner()
        with contextlib.suppress(OSError):
            node = own and cluster.nodes.get(own["node"])
            if own and (not node or not node.online or time.time() - cls.place.stat().st_mtime > COPY_LONGEST * own.get("pace", 1) + 5400):
                return None
        return super().busy(cluster)

    @staticmethod
    def taken(own, node):
        return Busy(f"er loopt al een proef op een kopie ({own['run']}) op node {own['node']}")


# -- the journal
def copy_lines():
    """{number: line}. A line is written before its copy is made, and goes when nothing of that copy is left."""
    out = {}
    for f in sorted(COPIES.glob("*.json")) if COPIES.is_dir() else ():
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            x = json.loads(f.read_text())
            if (type(x["id"]) is int and COPY_FIRST <= x["id"] <= COPY_LAST and str(x["id"]) == f.stem and x["kind"] in ("lxc", "vm") and re.fullmatch(r"[0-9a-f]{32}", x["mark"])
                    and x["at"] > 0 and isinstance(x["node"], str) and all(isinstance(x[k], list) for k in ("there", "stores"))
                    and isinstance(x["claim"], str) and isinstance(x["disks"], int) and (x["mine"] is None or isinstance(x["mine"], list))):
                out[x["id"]] = x
    return out


def write_line(x):
    write_atomic(COPIES / f"{x['id']}.json", json.dumps(x))


def copy_mark(text):
    """The mark in the description of a machine, or ""."""
    found = re.findall(r"(?m)^#nightshift-copy-([0-9a-f]{32})\s*$", re.split(r"(?m)^\[", text, maxsplit=1)[0])
    return found[0] if len(found) == 1 else ""


def hidden_copies():
    """Numbers of machines that are a copy of ours: those exist nowhere else in Nightshift. Going by the journal and the machine itself, never by the number alone."""
    out = set()
    for n, x in copy_lines().items():
        for f in (ETC_PVE / "nodes").glob(f"*/*/{n}.conf") if n not in x["there"] else ():
            with contextlib.suppress(OSError):
                text = f.read_text(errors="replace")
                if copy_mark(text) == x["mark"] or parse_conf(text)[0].get("lock") == "create":
                    out.add(n)
    return out


# -- the number of a copy
def copy_start():
    """The first number to try. Another one for every cluster, because two of them may share a storage."""
    return COPY_FIRST + int(hashlib.sha256(cluster_name().encode()).hexdigest(), 16) % (COPY_LAST - COPY_FIRST + 1)


def claims(vol, x):
    """Is this the empty disk with which this number was taken, so that another cluster on the same storage leaves it alone?"""
    return bool(x["claim"]) and re.split("[:/]", vol)[-1] == x["claim"]


def made_by_us(vol, x):
    """Is this a disk of the copy? mine: [] before the restore, None while it runs, and after it exactly what it made. While it runs nothing can be
    written down, but then the number is ours alone, and a restore gives its disks fixed names."""
    if claims(vol, x) or x["mine"] is not None:
        return claims(vol, x) or vol in x["mine"]
    tail = re.fullmatch(rf".*[:/](?:vm|subvol)-{x['id']}-(?:cloudinit|disk-(\d{{1,3}}))(?:\.\w+)?", vol)
    return bool(tail) and int(tail[1] or 0) < x["disks"]


# -- the configuration of a copy
def own_volume(value, n):
    """Is this disk one of number n? Going by its whole name, so a disk of another machine never fits."""
    vol = re.sub(r"^(file|volume)=", "", value.split(",")[0].strip())
    return bool(re.fullmatch(rf"[A-Za-z][\w.-]*:({n}/)?(vm|subvol)-{n}-[A-Za-z0-9_-]+(\.(raw|qcow2|vmdk|subvol))?", vol, re.A))


def foreign_disks(text, n):
    """Everything in a configuration that is a disk or something of the host, and not a disk of number n. Snapshots count too."""
    out = []
    for line in text.splitlines():
        k, sep, v = line.partition(":")
        if sep and ANY_DISK.fullmatch(k) and not own_volume(v, n) and v.strip().split(",")[0] != "none":
            out.append(k)
    return out


def data_outside(kind, conf):
    """Names of what holds data and is not in the backup: a folder or disk of the host, or a disk that is left out."""
    out = []
    for k, v in conf.items():
        first, opts = re.sub(r"^(file|volume)=", "", v.split(",")[0]), v.split(",")[1:]
        if COPY_DISKS[kind].fullmatch(k):
            if "media=cdrom" in opts or first == "none":
                continue
            left = "backup=1" not in opts and k != "rootfs" if kind == "lxc" else "backup=0" in opts
            if left or first.startswith("/") or ":" not in first:
                out.append(k)
        elif re.fullmatch(r"virtiofs\d+", k):
            out.append(k)
    return out


def copy_net(value):
    """A network card of a copy: its own address, on the closed network, with its cable out."""
    return ",".join([*(x for x in value.split(",") if x.split("=")[0] in COPY_NETS), f"bridge={COPY_NET.bridge}", "firewall=0", "link_down=1"])


def copy_extra(kind, k, v):
    """A serial port that is only a socket, and random numbers from the kernel: nothing of the host is in there, and some systems start slowly or not at all without."""
    return kind == "vm" and (re.fullmatch(r"serial\d", k) and v == "socket" or k == "rng0" and re.match(r"(source=)?/dev/u?random(,|$)", v))


def strip_copy(kind, text, n, mark):
    """The configuration of a copy, written anew from what is allowed. What is not on the list is not in it. The name of a VM is only for Proxmox and whoever asks it, such as
    monitoring: there it must not look like the real one. That of a container is its hostname, and with another one it would no longer be the same machine."""
    out = [f"#nightshift-copy-{mark}"]
    for k, v in parse_conf(text)[0].items():
        if kind == "vm" and k == "name":
            v = "nightshift-copy-" + v.removeprefix("nightshift-copy-")
        if k in COPY_KEEPS[kind] or copy_extra(kind, k, v) or COPY_DISKS[kind].fullmatch(k) and own_volume(v, n) and "media=cdrom" not in v:
            out.append(f"{k}: {v}")
        elif re.fullmatch(r"net\d+", k):
            out.append(f"{k}: {copy_net(v)}")
    return "\n".join([*out, "onboot: 0", "cpuunits: 8", "tags: nightshift-copy"]) + "\n"


# -- taking away
def may_go(x, found, tasks):
    """Why this may not be taken away, or "" when it certainly is the copy of this line.
    found: [(node, kind, configuration, when it was changed)] of every machine with this number, tasks: is Proxmox doing something with this number now?"""
    n = x["id"]
    if type(n) is not int or not COPY_FIRST <= n <= COPY_LAST or n in x["there"]:
        return "dit nummer was al van een echte machine"
    if len(found) != 1:
        return "er zijn meer machines met dit nummer"
    node, kind, text, changed = found[0]
    if node != x["node"] or kind != x["kind"]:
        return "er staat nu een andere machine met dit nummer"
    lock, mark = parse_conf(text)[0].get("lock"), copy_mark(text)
    if foreign_disks(text, n):
        return f"er hangt iets aan dat niet van de kopie is: {', '.join(foreign_disks(text, n))}"
    conf = parse_conf(text)[0]
    if odd := [k for k, v in conf.items() if ANY_DISK.fullmatch(k) and own_volume(v, n) and not claims(v.split(",")[0], x)
               and (k.startswith("unused") or x["mine"] is not None and re.sub(r"^(file|volume)=", "", v.split(",")[0]) not in x["mine"])]:
        return f"er hangt iets aan dat niet van de kopie is: {', '.join(odd)}"
    if mark:
        if mark != x["mark"]:
            return "er staat nu een andere machine met dit nummer"
        if lock not in (None, "create"):
            return f"vergrendeld door Proxmox ({lock})"
    elif lock != "create" or changed < x["at"] or "nightshift-copy" in text:      # only what a restore that broke off leaves behind
        return "het merkteken van de kopie ontbreekt"
    return "Proxmox is er nog mee bezig" if tasks else ""


def busy_tasks(node, *which):
    """What Proxmox is doing on this node now. The list also holds what has just finished."""
    return [x for x in node.api(f"/nodes/{node.name}/tasks", "--source", "active", *which) if not x.get("endtime")]


def copies_seen(node, n):
    """Every machine with this number, read on the node itself. Fails when that is not certain."""
    r = node.run(["sh", "-c", ('grep -q nodename "$1/.members" || exit 9; for f in "$1"/nodes/*/lxc/$2.conf "$1"/nodes/*/qemu-server/$2.conf; do '
                  '[ -e "$f" ] || continue; echo "=$(stat -c %Y "$f") $f"; sed "s/^/ /" "$f" || exit 9; echo; done; echo .'), "sh", str(ETC_PVE), str(n)], timeout=30)
    if r.rc or not r.out.endswith(".\n"):
        raise Fail(f"niet te zien welke machines er zijn: {r.error}")
    out = []
    for line in r.out.splitlines()[:-1]:
        if line[:1] == "=":
            at, _, path = line[1:].partition(" ")
            out.append((path.split("/")[-3], "lxc" if path.split("/")[-2] == "lxc" else "vm", [], int(at)))
        else:
            out[-1][2].append(line[1:])
    return [(a, b, "\n".join(c).rstrip("\n") + "\n", d) for a, b, c, d in out]


def copy_volumes(node, store, n):
    """Disks on this storage that carry this number. Backups are not disks and never come along."""
    r = node.run(["pvesm", "list", store, "--vmid", str(n)], timeout=300)
    if r.rc:
        raise Fail(f"opslag {store} is nu niet te lezen: {r.error}")
    rows = [x.split() for x in r.out.splitlines()[1:]]
    return [x[0] for x in rows if len(x) >= 4 and x[2] in ("images", "rootdir") and x[-1] == str(n)]


def loose_disks(node, x):
    """Frees the disks of this copy that no machine refers to. Only when there is no machine at all with this number. What another cluster made stays."""
    n, odd = x["id"], []
    if type(n) is not int or not COPY_FIRST <= n <= COPY_LAST or n in x["there"]:
        raise Fail("dit nummer was al van een echte machine")
    for store in x["stores"]:
        vols = copy_volumes(node, store, n)
        lost = bool(x["claim"]) and x["mine"] is None and not any(claims(v, x) for v in vols)       # then somebody else may have the number by now
        for vol in sorted(vols, key=lambda v: claims(v, x)):        # what holds the number goes last
            if lost or not own_volume(vol, n) or vol.split(":")[0] != store or not made_by_us(vol, x):
                odd += [vol] if x["mine"] is None else []
                continue
            if copies_seen(node, n):
                raise Fail("er staat nu een andere machine met dit nummer")
            r = node.run(["pvesm", "free", vol], timeout=600)
            if r.rc:
                raise Fail(f"schijf {vol} is niet weg te halen: {r.error}")
    if odd:
        raise Fail(f"misschien van een ander: schijf {', '.join(odd)}")


def take_away(cluster, x):
    """Takes away one copy with everything of it. "" when nothing is left, otherwise why something stays."""
    n, node, tool = x["id"], cluster.nodes.get(x["node"]), "pct" if x["kind"] == "lxc" else "qm"
    conf = str(ETC_PVE / "nodes" / x["node"] / ("lxc" if tool == "pct" else "qemu-server") / f"{n}.conf")
    try:
        if not cluster.read_members() or not cluster.quorate:
            return "het cluster heeft geen quorum"
        if not node or not node.online:
            return f"node {x['node']} is offline"

        def look():
            """(what is there, why it may not go)"""
            found = copies_seen(node, n)
            return found, may_go(x, found, busy_tasks(node, "--vmid", str(n))) if found else ""
        there, why = look()
        if why and len(there) == 1 and x["mine"] is None and copy_mark(there[0][2]) == x["mark"] and not parse_conf(there[0][2])[0].get("lock"):
            # Broken off right after the restore: the copy still has everything of the backup in it, a CD or a folder of the host. That goes out first, as usual.
            # A disk with the number of a machine, or a snapshot, cannot come from a backup
            text = there[0][2]
            bare = strip_copy(x["kind"], text, n, x["mark"])
            odd = re.search(r"(?m)^\[|^unused\d+:(?!.*-nightshift-)", text) or any(re.search(r"[:/](vm|subvol|base)-\d+-", v) and not own_volume(v, n) for k, v in parse_conf(text)[0].items() if ANY_DISK.fullmatch(k))
            if not odd and not may_go(x, [(*there[0][:2], bare, there[0][3])], []):
                node.run(["sh", "-c", '[ "$(cat "$1")" = "$2" ] || exit 99; cat >"$1.new" && mv -f "$1.new" "$1"', "sh", conf, text.rstrip("\n")], bare)
                there, why = look()
        if there and not why:
            node.run([tool, "stop", str(n)], timeout=300)       # one that is locked does not run
            there, why = look()                                 # once more, right before it really goes
            if there and not why:
                if parse_conf(there[0][2])[0].get("lock"):
                    node.run([tool, "unlock", str(n)])
                # Compared once more by the node itself, in the same breath. Disks that nothing refers to are left out: loose_disks() is stricter about those
                r = node.run(["sh", "-c", '[ "$(sed "/^lock: create$/d" "$1")" = "$2" ] || { echo "changed meanwhile" >&2; exit 99; }; shift 2; exec "$@"', "sh", conf,
                              re.sub(r"(?m)^lock: create\n", "", there[0][2]).rstrip("\n"),
                              tool, "destroy", str(n), "--purge", "1", "--destroy-unreferenced-disks", "0", *(["--force", "1"] if tool == "pct" else [])], timeout=1800)
                if r.rc == 99:
                    return "er staat nu een andere machine met dit nummer"
                if copies_seen(node, n):
                    return f"weghalen mislukt: {r.error}"
        if why:
            return why
        loose_disks(node, x)
        return ""
    except Fail as e:
        return str(e)


def clean_copies(cluster, nodes=None):
    """Takes away what earlier rehearsals left behind. Only with the CopyLock, because then no line belongs to a rehearsal that is going on."""
    for n, x in copy_lines().items():
        node = cluster.nodes.get(x["node"])
        if nodes and x["node"] not in nodes or not node or not node.online:
            continue
        settle_copy(cluster, x)
        why = copy_lines().get(n, {}).get("stays")
        print(Said(f"  {n} ({x.get('name', '')}): " + T(f"blijft staan: {why}" if why else "opgeruimd")), flush=True)


def settle_copy(cluster, x):
    """Takes away the copy, its network and its line. What cannot go is remembered in the line. Returns why, or ""."""
    why, node = take_away(cluster, x), cluster.nodes.get(x["node"])
    if node and node.online and not (left := ClosedNet(node).down()):
        if not why:
            (COPIES / f"{x['id']}.json").unlink(missing_ok=True)
            if not any(y["node"] == node.name for y in copy_lines().values()):
                copy_watch(node, False)
    elif not why:
        why = f"het gesloten netwerk staat er nog: {left}" if node and node.online else f"node {x['node']} is offline"
    if why and why != x.get("stays"):
        write_line({**x, "stays": why})
    return why


def copy_watch(node, on):
    """The timer that cleans up on a node where a copy is, also when whoever made it is gone. Exists only for as long as there is a copy."""
    base, name = str(ETC / "systemd/system/nightshift-copies"), "nightshift-copies"
    if not on:
        node.run(["sh", "-c", f'[ ! -e "$1.timer" ] && [ ! -e "$2" ] || {{ systemctl disable --quiet --now {name}.timer; rm -f "$1.timer" "$1.service" "$2"; systemctl daemon-reload; }}', "sh", base, COPY_NET.helper])
        return
    ship(node, COPY_NET.helper)
    for end, text in (("service", (f"[Unit]\nDescription=nightshift: takes away copies that were left behind\nAfter=pve-cluster.service pve-guests.service\n\n[Service]\nType=oneshot\nTimeoutStartSec=3600\n"
                                  f"ExecStart=/usr/bin/python3 -I {COPY_NET.helper} _copies\n")),
                      ("timer", "[Unit]\nDescription=nightshift: takes away copies that were left behind\n\n[Timer]\nOnBootSec=2min\nOnUnitActiveSec=5min\nOnActiveSec=5min\n\n[Install]\nWantedBy=timers.target\n")):
        r = node.run(["sh", "-c", 'cat >"$1"', "sh", f"{base}.{end}"], text)
        if r.rc:
            raise Fail(f"opruimen is niet voor te bereiden op {node.name}: {r.error}")
    r = node.run(["sh", "-c", f"systemctl daemon-reload && systemctl enable --quiet {name}.timer && systemctl restart {name}.timer"])
    if r.rc:
        raise Fail(f"opruimen is niet voor te bereiden op {node.name}: {r.error}")


def cmd_copies(argv):
    """_copies: started by the timer on a node where a copy is or was."""
    cl = Cluster(dict(DEFAULTS))
    try:
        CopyLock.acquire(cl, run="cleaning")
    except Usage:               # a rehearsal is going on, or there is no quorum: a next time
        return 0
    try:
        clean_copies(cl, [cl.local.name])
        if not any(x["node"] == cl.local.name for x in copy_lines().values()):
            copy_watch(cl.local, False)
    finally:
        CopyLock.release("cleaning")
    return 0


# -- what is known beforehand, and what a result is worth
def unproven(kind, system, names=(), version=None):
    """Why this cannot be rehearsed, going by the system and by what is on it, or "". version: None when it is not known yet."""
    def has(proof, before=""):
        return proof is True or any(before + x in proof for x in same) if proof else False
    version = CODENAMES.get(version, version)
    same = [] if version is None else [version, version.rpartition(".")[0]]        # 9.6 is a 9, and 3.22.1 a 3.22
    proof = PROOF.get(f"{kind} {system}")
    if not proof or version is not None and not has(proof):
        return "kan nog niet bij dit systeem"
    names = {re.sub(r"\.service$", "", x) for x in names}
    names = {x for x in names if not any(rx.fullmatch(x) and (version is None and PROOF[what] or has(PROOF[what], f"{kind} {system} ")) for what, rx in OWN_SIGNS.items())}
    return next((text for what, (rx, text) in PROOF_SIGNS.items() if not PROOF[what] and any(rx.fullmatch(x) for x in names)), "")


def beforehand(row, soft=None):
    """Why a machine can never be rehearsed as it is now, or "". From what is known already, without asking the machine."""
    if row["kind"] not in ("lxc", "vm"):
        return "kan alleen bij machines van Proxmox"
    try:
        conf = parse_conf((ETC_PVE / "nodes" / row["node"] / ("lxc" if row["kind"] == "lxc" else "qemu-server") / f"{row['id']}.conf").read_text(errors="replace"))[0]
    except OSError:
        return ""
    if row["kind"] == "vm" and not re.search(r"(^|,)(enabled=)?1(,|$)", conf.get("agent", "")):
        return "guest agent staat uit"
    # Without a version this is only what Proxmox calls it, and there everything that is like Red Hat is called centos
    word, *more = (row.get("sys") or "").lower().split(" ") or [""]
    system = "windows" if row["os"] == "windows" else word
    if system not in ("", "linux") and (system != "centos" or more) and (why := unproven(row["kind"], system, [x[0] for x in ((soft_seen() if soft is None else soft).get(row["key"]) or {}).get("p", [])], more[0] if more else None)):
        return why
    if gone := data_outside(row["kind"], conf):
        return f"niet in de backup: {', '.join(gone)}"
    return "de schijven staan op meer dan één opslag" if len(copy_stores(row["kind"], conf)) > 1 else ""


def copy_stores(kind, conf):
    return {re.sub(r"^(file|volume)=", "", v).split(":")[0] for k, v in conf.items() if COPY_DISKS[kind].fullmatch(k) and "media=cdrom" not in v and not v.startswith(("/", "none")) and ":" in v.split(",")[0]}


def backup_ahead(cluster, node, within):
    """When a backup job begins that would take the copy along: a moment within that many seconds, 0 when it cannot be seen, or None."""
    out = []
    for x in cluster.local.api("/cluster/backup"):
        every = str(x.get("all", 0)) == "1" or not x.get("vmid") and not x.get("pool")        # by number or by pool: a copy is never in there
        if str(x.get("enabled", 1)) != "0" and every and x.get("node") in (None, "", node.name):
            out.append(int(x.get("next-run") or 0))         # an older Proxmox, or a job that it still has from then, does not tell when
    first = min(out, default=None)
    return first if first is not None and first < time.time() + within else None


def same_marks(old, now):
    """Is this still the machine these marks were written down for? One without any mark cannot be told apart."""
    return not now or bool(now & set(old if isinstance(old, list) else ()))


def rehearsed():
    """The last results. Those of another machine that had this number before do not count."""
    d = noted(REHEARSED.name)
    now = marks_now(d)
    return {k: x for k, x in d.items() if same_marks(x.get("marks"), now.get(k))}


def keep_rehearsal(change):
    """Changes the results; a rehearsal and the web interface may want that at the same time."""
    LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(LOGDIR / "rehearsed.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        d = rehearsed()
        change(d)
        now = marks_now(d)
        for k, x in d.items():
            x.setdefault("marks", sorted(now.get(k) or ()))
        write_atomic(REHEARSED, json.dumps(d, ensure_ascii=False))


def untested(ready, tested):
    """Names of the updates that are ready and were not in the rehearsal, in that very version."""
    return sorted(n for n, v in ready if tested.get(n) != v)


def newer_than(key, d, runs):
    """What came after a good rehearsal, according to the last look at the machine itself. The round leaves a machine alone because of that."""
    back = rolled().get(key, 0)
    for st in runs[:40]:
        p = packs(st["run"], key)
        if p and p["at"] > back and p["ready"] is not None:
            return untested([(x["n"], x["v"]) for x in p["ready"]], d.get("tested") or {})
    return []


def newer_text(names):
    return f"er staan updates klaar die niet op een kopie zijn geprobeerd. {', '.join(names[:5])}{' ...' if len(names) > 5 else ''}"


def rehearsal_state(d, now=None):
    """What the last result says today: (good | bad | unknown | never | go, why). go: somebody chose to update without."""
    now = now or time.time()
    if not d or not isinstance(d.get("at"), (int, float)):
        return "unknown", "nog niet op een kopie geprobeerd"
    if now - (d.get("go") or 0) < REHEARSAL_VALID:
        return "go", d.get("why", "")
    if d.get("never"):
        return "never", d.get("why", "")
    if now - d["at"] > REHEARSAL_VALID:
        return "unknown", "de laatste proef is te lang geleden"
    return d["s"] if d.get("s") in ("good", "bad") else "unknown", d.get("why", "")


def not_done(d):
    """Was nothing tried at all? Never yet, or it ended before the update began in the copy: no backup, no room, no answer. That is something else than not being able to judge."""
    return not d or not d.get("run") or d.get("ran") is False


def left_behind(key):
    """What still stands there of copies of this machine: the data of the real one is in it, so that is told wherever its result is."""
    return [f"kopie {n} op {x['node']} staat er nog: {x['stays']}" for n, x in copy_lines().items() if x.get("stays") and x.get("of") == key]


def rehearsal_counts(month, cfg):
    """Does the round of this month look at the results? Not the one that was too near when somebody switched it on from a distance: nothing was tried
    for that one, so everything would stay behind."""
    return bool(cfg["round"].get("rehearse")) and month[:7] >= round_state()["copies"]


def rehearsals_from(rd, now):
    """The first round that looks at the results: not one whose nights have begun already."""
    t = rd.current(round_state(), now)
    return t["month"] if now < rehearsal_begin(t) else month_after(t["month"])


def rehearsals_set(on):
    """On or off from the central overview; the nights and the times are settings of this cluster. Returns what became of it, for the log."""
    rd, now = Round(), time.time()
    if rd.r["rehearse"] == on:
        return "eerst op een kopie proberen stond al " + ("aan" if on else "uit")
    if not on:
        round_set({"rehearse": False})
        return "eerst op een kopie proberen uitgezet"
    if not rd.r["on"]:
        raise Usage("de patchronde staat uit, zet hem eerst aan")
    if home_node():
        raise Usage(f"de patchronde loopt vanaf node {home_node()}, doe het daar")
    month = rehearsals_from(rd, now)
    round_state(lambda s: s.update(copies=month))           # first this, so there is no moment at which the wrong round looks at it
    round_set({"rehearse": True})
    return f"eerst op een kopie proberen aangezet, vanaf patchronde {MAANDEN[int(month[5:]) - 1]}"


def rehearsal_begin(t):
    """From when on the nights before a round count."""
    return min(t["test"], t["begin"]) - REHEARSAL_NIGHTS * 86400


def rehearsal_nights(rd, t):
    """When each of the nights before this round ends."""
    begin, end = rehearsal_begin(t), t["begin"]
    y, m, d = time.localtime(begin)[:3]
    out = []
    for n in range(-1, REHEARSAL_NIGHTS + 20):
        a = time.mktime((y, m, d + n, *map(int, rd.r["rehearse_from"].split(":")), 0, 0, 0, -1))
        b = clock_after(rd.r["rehearse_until"], a)
        if a < end and b > begin:
            out.append(int(min(b, end)))
    return out


def rehearsal_gate(worker, job):
    """In a round that rehearses: machines of which the copy went wrong, or could not be judged, wait until somebody decides."""
    if job.t.kind == "host":
        return
    d = rehearsed().get(job.t.key, {})
    state, why = rehearsal_state(d) if job.t.kind != "ext" else ("never", "kan alleen bij machines van Proxmox")
    if state in ("bad", "unknown"):
        raise Skip(f"wacht op jouw keuze: op een kopie ging het mis. {cap(why)}" if state == "bad" else f"wacht op jouw keuze: de proef op een kopie is niet uitgevoerd. {cap(why)}" if not_done(d)
                   else f"wacht op jouw keuze: de proef op een kopie is niet te beoordelen. {cap(why)}")
    if state == "good":
        job.tested = d.get("tested") or {}
        return
    text = "niet op een kopie geprobeerd" + (f": {why}" if state == "never" else ", dat heeft iemand zo gekozen")
    job.early = [*(x for x in job.early if x != text), text]
    worker.warn(job, text)


def only_tested(worker, job):
    """A good rehearsal holds for the versions that were in it. Looks what is ready right now, before anything changes."""
    was = list(job.d["warnings"])
    d, ready = worker.agent_run(job, "check"), None
    with contextlib.suppress(OSError, ValueError, KeyError):
        ready = json.loads(worker.packs_file(job).read_text())["ready"]
    if ready is None or d.get("result") != "ok":
        raise Skip("wacht op jouw keuze: niet te zien of alles wat klaarstaat op een kopie is geprobeerd")
    if new := untested([(x[0], x[2]) for x in ready], job.tested):
        raise Skip(f"wacht op jouw keuze: {newer_text(new)}")
    with job.lock:
        job.d["warnings"][:] = was


def as_tested(worker, job):
    """What was installed in the end, next to what was tried: between the last look and the update itself a newer version can have come."""
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        if new := untested([(x[0], x[2]) for x in json.loads(worker.packs_file(job).read_text())["done"] if x[2]], job.tested):
            worker.warn(job, f"geplaatst in een versie die niet op een kopie is geprobeerd: {', '.join(new[:5])}{' ...' if len(new) > 5 else ''}")


def pulse_sort(lines):
    """What a machine says about itself, by kind. unit: services that run, failed, busy (still starting) and wait (not their turn yet): of every kind, job: started by a timer or on demand,
    hand: does not start by itself, rest: ended well and comes back when it is asked for, again: {service: how often systemd had to start it anew}."""
    out = {k: set() for k in ("unit", "port", "failed", "busy", "wait", "job", "hand", "rest")}
    out["again"] = {}
    for line in lines[:5000]:
        k, _, v = printable(line).partition("=")
        if k == "again" and (m := re.fullmatch(r"(\d{1,9}) (\S+)", v)):
            out[k][m[2][:120]] = int(m[1])
        elif v and k in out and k != "again":
            out[k].add(v[:120])
    for k in ("unit", "failed", "busy"):
        out[k] = {x for x in out[k] - out["job"] if not x.startswith("run-")}
    return out


# -- one rehearsal
class Copied(Guest):
    """The copy itself. It is where it was made: a machine with its number anywhere else is not the copy."""
    copy = True

    def reload(self):
        text = self.cluster.nodes[self.node.name].run(["cat", str(ETC_PVE / "nodes" / self.node.name / ("lxc" if self.kind == "lxc" else "qemu-server") / f"{self.id}.conf")]).out
        if self.mark and copy_mark(text) != self.mark:
            raise Fail("er staat nu een andere machine met dit nummer")
        self.conf, self.snaps = parse_conf(text)
        return True

    def __init__(self, cluster, row, mark, leash):
        self.mark = mark
        super().__init__(cluster, {**row, "node": leash.name})
        self.node = leash


class Leash(Node):
    """The node, for whatever is done with the copy. Once something is wrong, nothing is done with the copy any more: it must not be started again."""
    def __init__(self, node):
        super().__init__(node.name, node.ip, node.local, node.online)
        self.broken = ""

    def run(self, argv, data=None, timeout=60, on_line=None):
        if self.broken:
            raise Fail(self.broken)
        return super().run(argv, data, timeout, on_line)


class Rehearsal(Worker):
    """One machine, from choosing the backup to cleaning up. Uses the same steps and the same agent as a real update."""

    def __init__(self, cfg, target, until=None, by="CLI"):
        self.cfg = {**cfg, "reboot": "if-needed", "wait_users": False, "pair_check": False}
        self.mode, self.plan, self.os_lock, self.stop_reason = "run", {}, threading.Lock(), None
        self.cond, self.dirty, self.done, self.started = threading.Condition(), threading.Event(), False, time.time()
        self.cluster = Cluster(self.cfg)
        hits = self.cluster.match(target)
        if len(hits) != 1 or hits[0].kind not in ("lxc", "vm"):
            raise Usage("een proef op een kopie gaat met precies één container of VM: geef het ID of de naam")
        self.real, self.by = hits[0], by
        self.pace = self.real.pace
        self.until = min(until or 9e12, self.started + COPY_LONGEST * self.pace)
        self.dir = LOGDIR / "rehearse" / f"{time.strftime('%Y%m%d-%H%M%S')}-{self.real.key}"
        self.run = self.dir.name
        self.copy = self.leash = self.net = self.line = self.watcher = None
        self.calm, self.notes, self.capped, self.tested, self.updates, self.took = threading.Event(), [], "", {}, [], 0
        self.real_pulse = self.odd = pulse_sort([])
        self.seen, self.before, self.counts = set(), set(), None        # what ran in the copy at any time, what was broken before the update, how often what was restarted
        self.ran, self.base, self.after = False, set(), set()       # did the update begin in the copy, and what was there in every look: before the update, and after it
        self.waited, self.need = 0, max(900, rehearsed().get(self.real.key, {}).get("took") or 2700 * self.pace)       # how long it probably takes
        self.eaten = None, time.time()      # (bytes that came in, when that last changed)
        self.job = Job(self.real)

    def own(self, t):
        """The copy is updated with the settings of the real machine, without what fetches from anywhere and without commands of somebody's own."""
        if t is not self.copy:
            return super().own(t)
        return {**super().own(self.real), "extras": [], "before": "", "after": "", "docker_prune": False, "fstrim": False}

    def set(self, job, **kw):
        phase = kw.get("phase")
        if phase and phase != job.d["phase"]:
            print(Said(f"  {hhmm(time.time())}  {T(phase)}"), flush=True)
        super().set(job, **kw)

    # -- the whole
    def rehearse(self):
        """Returns the result, also when it went wrong or was stopped. Afterwards nothing of the copy is left, or it is told."""
        state, why, never = "unknown", "", False
        CopyLock.acquire(self.cluster, run=self.real.name)
        try:
            if self.pace > 1:
                CopyLock.assign(self.cluster, os.getpid(), self.real.name, pace=self.pace)
            self.dir.mkdir(parents=True, mode=0o700)
            try:
                clean_copies(self.cluster)
                state, why = self.steps()
            except BadUpdate as e:
                state, why = "bad", str(e)
            except Unproven as e:
                why, never = str(e), True
            except (Skip, Fail) as e:
                why = str(e)
            except (Halt, KeyboardInterrupt):
                why = "gestopt"
            except Exception as e:
                self.log(self.job, traceback.format_exc())
                why = f"interne fout: {e}"
            for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):        # from here on it only cleans up
                with contextlib.suppress(ValueError):
                    signal.signal(s, signal.SIG_IGN)
            self.calm.set()
            if self.watcher:
                self.watcher.join(60)
            if self.leash and self.leash.broken:
                state, why = "unknown", self.leash.broken
            left = self.tidy()
            way_done(self, self.job)
            if self.backed_over():
                self.notes.insert(0, f"tijdens de proef liep er een backup. Staat er nu een van nummer {self.line['id']}, dan blijft die staan")
                if state == "bad":          # it may have stood still for a while
                    state, why = "unknown", f"tijdens de proef liep er een backup: {why}"
        finally:
            CopyLock.release(self.real.name)
        if state == "good" and self.capped:
            state, why = "unknown", self.capped
        d = {"at": time.time(), "s": state, "why": why, "never": never, "ran": self.ran, "name": self.real.name, "notes": self.notes[:12], "tested": self.tested, "done": self.updates[:3000],
             "backup": self.line and self.line.get("backup"), "run": self.run, "took": round(time.time() - self.started - self.waited), "left": left, "by": self.by, "marks": sorted(conf_marks(self.real.conf))}
        self.log(self.job, f"resultaat: {state} {why}")
        keep_rehearsal(lambda all_: all_.update({self.real.key: d}))
        for old in self.dir.parent.iterdir():
            if time.time() - old.stat().st_mtime > duration(self.cfg["log_keep"]):
                shutil.rmtree(old, ignore_errors=True)
        return d

    def tidy(self):
        """Away with the copy. When Proxmox is still busy with it, a moment later once more; after that the timer on the node does it."""
        if not self.line:
            return ""
        self.set(self.job, phase="opruimen")
        end = time.time() + 120 * min(1, POLL)
        while True:
            try:
                why = settle_copy(self.cluster, copy_lines().get(self.line["id"], self.line))
            except (Fail, OSError) as e:
                why = str(e)
            if not why or time.time() > end:
                break
            time.sleep(5 * min(1, POLL))
        if why:
            self.log(self.job, f"kopie {self.line['id']} op {self.line['node']} staat er nog: {why}")
        return why and f"kopie {self.line['id']} op {self.line['node']} staat er nog: {why}"

    def backed_over(self):
        """Did a backup run on this node while the copy was there? Whatever it made is never taken away."""
        with contextlib.suppress(Fail):
            return bool(self.line and self.cluster.nodes[self.line["node"]].api(f"/nodes/{self.line['node']}/tasks", "--source", "all", "--typefilter", "vzdump", "--since", str(self.line["at"])))
        return False

    def wait_backup(self):
        """A job that takes every machine would take the copy too. So it goes first, and what runs already as well."""
        node, hold, since = self.real.node, 0, time.time()
        while True:
            at = backup_ahead(self.cluster, node, self.need)
            if at == 0:
                raise Skip("niet te zien wanneer de backup van alle machines begint")
            busy = any(x.get("type") == "vzdump" for x in busy_tasks(node))
            hold = max(hold, (at or 0) + 120)          # Proxmox begins a little later than planned
            if at is None and not busy and time.time() > hold:
                self.waited = time.time() - since
                return
            if max(time.time(), at or 0) + self.need > self.until:
                raise Skip(f"op {node.name} loopt nu een backup" if busy else f"om {hhmm(at or hold)} begint de backup van alle machines, daarna is er te weinig tijd over")
            self.set(self.job, phase=f"wachten: op {node.name} loopt nu een backup" if busy else f"wachten: om {hhmm(at or hold - 120)} begint de backup van alle machines")
            time.sleep(20 * min(1, POLL))

    def steps(self):
        job, g = self.job, self.real
        self.set(job, phase="kijken of het kan")
        self.wait_backup()
        names, vol, conf, store = self.choose()
        self.set(job, phase="gesloten netwerk maken")
        self.write_down(conf, store)
        if g.win and way_conf():
            raise Skip("een kopie van Windows kan zijn updates niet via het centraal overzicht halen")
        way = job_way(self, job, names)     # nobody agreed to these names yet? Then nothing is made
        self.net = ClosedNet(self.cluster.nodes[g.node.name], names, longest=COPY_LONGEST * self.pace + 3600, way=way and way.line)
        self.net.up()                       # before the restore: that takes long, and without this it is of no use
        self.set(job, phase="kopie terugzetten")
        self.restore(vol, conf, store)
        self.set(job, phase="kopie starten")
        self.start()
        self.set(job, phase="kijken wat er werkt")
        self.base = base = self.baseline()
        self.notes.insert(0, f"gecontroleerd op een kopie van de backup van {time.strftime('%d-%m-%Y %H:%M', time.localtime(self.backed))}: {self.some(base)}")
        self.set(job, phase="updaten")
        self.renew()
        first = self.again(base)
        self.never_ran()
        if first:
            self.log(job, f"werkt niet na de herstart: {', '.join(sorted(first))}")
            both = first & self.again(base)
            if both:
                return "bad", f"werkt niet meer na de update: {self.words(both)}"
            return "unknown", f"werkte na de eerste herstart niet, na de tweede wel: {self.words(first)}"
        if why := self.net.flaw(self.cards()):
            raise Fail(f"het netwerk is niet zeker gesloten: {why}")
        n = len(self.updates)
        return "good", ("1 pakket bijgewerkt en herstart, wat werkte werkt nog" if n == 1 else f"{n} pakketten bijgewerkt en herstart, wat werkte werkt nog" if n
                        else "er was niets bij te werken, na een herstart werkt nog wat werkte")

    # -- step 1 and 2: which backup, and is there room
    def choose(self):
        """(names for the gateway, backup, its configuration, storage). Everything that can be known beforehand is asked before anything is made."""
        g, cl = self.real, self.cluster
        if not cl.quorate:
            raise Skip("cluster heeft geen quorum")
        if not g.node.online:
            raise Skip(f"node {g.node.name} is offline")
        if g.conf.get("lock"):
            raise Skip(f"vergrendeld door Proxmox ({g.conf['lock']})")
        if (roll := read_roll()) and not roll.get("end"):
            raise Skip("er worden hosts herstart")
        if g.kind == "vm" and not g.agent_on:
            raise Unproven("guest agent staat uit")
        if g.refresh_status() != "running":
            raise Skip("staat uit, dan is niet te zien waar zijn updates vandaan komen")
        names = self.look_at_real()
        try:
            b = cl.backup_of(g, duration(self.cfg["rehearse_age"]))
        except Fail as e:
            raise Skip(f"geen bruikbare backup: {e}") from None
        if not b:
            raise Skip(f"geen bruikbare backup van de laatste {self.cfg['rehearse_age']}")
        if not cl.belongs(g, b):
            raise Skip("niet na te gaan of de backup echt van deze machine is")
        r = g.node.run(["pvesm", "extractconfig", b["volid"]], timeout=60)
        conf = parse_conf(r.out)[0] if r.rc == 0 else {}
        if not any(COPY_DISKS[g.kind].fullmatch(k) for k in conf):
            raise Skip(f"de backup is niet te lezen: {r.error}")
        if gone := sorted({*data_outside(g.kind, conf), *data_outside(g.kind, g.conf)}):
            self.capped = f"niet in de backup: {', '.join(gone)}"
        if not any(re.fullmatch(r"net\d+", k) for k in conf):
            raise Skip("de machine heeft geen netwerkkaart")
        stores = copy_stores(g.kind, g.conf)
        if len(stores) != 1:
            raise Unproven("de schijven staan op meer dan één opslag")
        self.room(conf, store := stores.pop())
        self.backed = b["ctime"]
        return names, b["volid"], conf, store

    def look_at_real(self):
        """Which system is it, what runs there and where do its updates come from? Changes nothing."""
        g = self.real
        if g.kind == "vm" and not g.ssh:
            r = g.node.run(["qm", "guest", "cmd", g.key, "get-osinfo"], timeout=30)
            if r.rc:
                raise Skip(f"guest agent reageert niet: {r.error}")
            with contextlib.suppress(ValueError, AttributeError):
                d = json.loads(r.out)
                g.win = d.get("result", d).get("id") == "mswindows"
            if g.win and (why := unproven("vm", "windows")):
                raise Unproven(why)
        g.install_agent()
        r = g.agent("probe")
        d, _ = self.parse(r.out)
        if r.rc or "family" not in d:
            raise Skip(f"kan niet zien welk systeem dit is: {r.error}")
        seen = g.agent("pulse", timeout=60).out.splitlines()
        if "pulse=1" not in seen:
            raise Skip("niet te zien wat er op de machine draait")
        self.real_pulse = pulse_sort(seen)
        units = sorted(self.real_pulse["unit"] | self.real_pulse["job"])
        system = "" if d.get("appliance") else "windows" if g.win else d.get("os") if d["family"] in ("debian", "rpm", "alpine") else ""
        if why := unproven(g.kind, system, [*units, *(x[0] for x in (soft_seen().get(g.key) or {}).get("p", []))], d.get("ver") or ""):
            raise Unproven(why)
        extra = {*self.own(g)["extras"], *(["docker"] if any(re.match(r"docker|containerd|podman", x) for x in units) else [])}
        if extra:
            self.notes.append(f"niet geprobeerd: {join_names(cap(x) for x in sorted(extra))}")
        if self.own(g).get("before") or self.own(g).get("after"):
            self.notes.append("niet geprobeerd: je eigen opdracht voor of na een update")
        if g.win:
            return list(WINDOWS_SOURCES)
        r = g.agent("sources", timeout=60)
        if "eof=1" not in r.out.splitlines():
            raise Skip(f"niet te zien waar de updates vandaan komen: {r.error}")
        urls = [x[4:] for x in r.out.splitlines() if x.startswith("src=")]
        if lists := [x for x in urls if x.startswith("mirrors:")]:
            raise Skip(f"een bron geeft alleen een lijst met servers ({printable(lists[0][8:])[:120]}), zet er in de machine een vast adres in (baseurl)")
        names, wrong = source_names(urls, self.cfg["rehearse_sources"])
        if wrong:
            raise Skip(f"bron staat niet op de lijst: {', '.join(wrong[:5])}")
        if not names:
            raise Skip("de machine heeft geen bronnen voor updates")
        if self.own(g).get("gateway"):          # whoever is in charge inside it must not choose where its copy may go either
            if (agreed := door_agreed(g)) is None:
                raise Skip("de machine krijgt zijn updates via de host, maar er is nog niets over zijn bronnen afgesproken. Kijk hem eerst een keer na")
            if new := sorted(set(names) - set(agreed)):
                raise Skip(f"nieuwe bron sinds de vorige keer: {', '.join(new[:5])}. Klopt dat, zet updates via de host voor deze machine dan uit en weer aan")
        return names

    def room(self, conf, store):
        g, need = self.real, 0
        if any(x.get("type") == "vzdump" for x in busy_tasks(g.node)):
            raise Skip(f"op {g.node.name} loopt nu een backup")
        for k, v in conf.items():
            if COPY_DISKS[g.kind].fullmatch(k) and "media=cdrom" not in v and ":" in v.split(",")[0] and not v.startswith("/"):
                now = max((disk_bytes(x) for x in (v, g.conf.get(k, ""))), default=0)
                if not now:
                    raise Skip(f"niet te zien hoe groot schijf {k} is")
                need += now
        self.space(store, need)
        self.memory(conf)

    def space(self, store, need):
        """A storage that is full stops every machine on it. The disks count at their whole size, so whatever the update writes is in there too."""
        full = self.fullness(store, need)
        if full > COPY_FULL:
            raise Skip(f"opslag {store} zou met de kopie voor {full:.0f}% vol zijn, dat mag tot {COPY_FULL}%")

    def fullness(self, store, need):
        """How many percent of this storage is taken with so much more on it."""
        node = self.real.node
        self.store = info = next((s for s in node.api(f"/nodes/{node.name}/storage", "--enabled", "1") if s["storage"] == store), {})
        free, size = int(info.get("avail") or 0), int(info.get("total") or 0)
        if not info.get("active") or free < need * 1.1:
            raise Skip(f"te weinig vrije ruimte op opslag {store}, nodig is {math.ceil(need * 1.1 / 2**30)} GB")
        try:
            full = 100 * (size - free + need) / size
            if info.get("type") == "lvmthin":
                lv = next(x for x in self.cluster.thin_pools(node) if (x["vg_name"], x["lv_name"]) == self.cluster.thin_names(store))
                room = float(lv["lv_metadata_size"])        # LVM itself counts 64 bytes for every chunk
                full = max(full, float(lv["data_percent"]) + 100 * need / float(lv["lv_size"]), float(lv["metadata_percent"]) + 100 * need / float(lv["chunk_size"]) * 64 / room)
        except (StopIteration, LookupError, ValueError, TypeError, ZeroDivisionError):
            raise Skip(f"niet te zien hoe vol opslag {store} is") from None
        return full

    def spare(self):
        """Memory in MB that the node can still give, or None when it does not say."""
        m = re.search(r"^MemAvailable:\s+(\d+)", self.real.node.run(["sh", "-c", "grep MemAvailable: /proc/meminfo; echo cpus=$(nproc)"]).out, re.M)
        return int(m[1]) // 1024 if m else None

    def memory(self, conf):
        want, free = int(re.match(r"(?:current=)?(\d+)", conf.get("memory", "512"))[1]), self.spare()
        if free is None or free < want * 1.1 + 1024:          # and a gigabyte that stays with the host
            raise Skip(f"te weinig vrij geheugen op {self.real.node.name}, nodig is {round(want * 1.1)} MB")

    def tight(self):
        """Do the real machines need what the copy takes? "" also when nobody says: then flaw() is the one that stops it."""
        store, name = self.line["stores"][0], self.real.node.name
        with contextlib.suppress(Skip, Fail):
            if (full := self.fullness(store, 0)) > COPY_AWAY[0]:
                return f"gestopt om de andere machines: opslag {store} is voor {full:.0f}% vol"
        with contextlib.suppress(Fail):
            if (free := self.spare()) is not None and free < COPY_AWAY[1]:
                return f"gestopt om de andere machines: op {name} is nog maar {free} MB geheugen vrij"
        return ""

    # -- step 3 to 5: the line, the copy, and what may stay in it
    def free_number(self, node, store):
        """(number, all numbers that exist now). Free means: no machine, no line, no disk and nothing in HA."""
        there = {int(f.stem) for f in (ETC_PVE / "nodes").glob("*/*/*.conf") if f.stem.isdigit() and f.parent.name in ("lxc", "qemu-server")}
        there |= {int(x["vmid"]) for x in self.cluster.local.api("/cluster/resources", "--type", "vm") if x.get("vmid")}
        ha = ""
        with contextlib.suppress(FileNotFoundError):
            ha = (ETC_PVE / "ha/resources.cfg").read_text()
        for n in (COPY_FIRST + (copy_start() - COPY_FIRST + i) % (COPY_LAST - COPY_FIRST + 1) for i in range(200)):
            if n not in there and not (COPIES / f"{n}.json").exists() and not re.search(rf"(?m)^\w+:\s*{n}\s*$", ha) and not copy_volumes(node, store, n):
                return n, sorted(there)
        raise Skip("geen vrij nummer voor een kopie")

    def write_down(self, conf, store):
        """The line in the journal and the timer that cleans up: both are there before anything else is made. On a shared storage the number is taken with an
        empty disk: two clusters that do that at the same time see each other, and nobody chooses a number that has a disk."""
        g, node = self.real, self.cluster.nodes[self.real.node.name]
        disks = sum(bool(COPY_DISKS[g.kind].fullmatch(k)) and "media=cdrom" not in v for k, v in conf.items())
        for turn in range(20):
            n, there = self.free_number(node, store)
            now, mark = node.run(["date", "+%s"]).out.strip(), secrets.token_hex(16)
            if not now.isdigit():
                raise Fail(f"node {node.name} geeft geen antwoord")
            claim = f"vm-{n}-nightshift-{mark[:12]}" + (".raw" if self.store.get("type") in ("dir", "nfs", "cifs", "glusterfs", "cephfs", "btrfs") else "") if str(self.store.get("shared", 0)) == "1" else ""
            self.line = {"id": n, "mark": mark, "at": int(now), "of": g.key, "name": g.name, "kind": g.kind, "node": node.name, "there": there, "claim": claim, "mine": [], "disks": disks,
                         "stores": [store], "backup": self.backed}
            self.note_line()
            if not turn:
                copy_watch(node, True)
            if not claim:
                return
            r = node.run(["pvesm", "alloc", store, str(n), claim, "4M"], timeout=300)
            found = copy_volumes(node, store, n)
            if r.rc == 0 and len(found) == 1 and claims(found[0], self.line):
                return
            if why := take_away(self.cluster, self.line):
                raise Fail(why)
            if r.rc:
                raise Skip(f"het nummer is niet vast te leggen op opslag {store}: {r.error}")
            (COPIES / f"{n}.json").unlink(missing_ok=True)
            time.sleep(secrets.randbelow(50) / 10 * min(1, POLL))
        raise Skip("geen vrij nummer voor een kopie")

    def note_line(self, **kw):
        self.line = {**self.line, **kw}
        write_line(self.line)
        if copy_lines().get(self.line["id"]) != self.line:
            raise Fail("de aantekening over de kopie is niet bewaard")

    def restore(self, vol, conf, store):
        """Proxmox puts these options in the configuration before it writes it for the first time. Before that there is only 'lock: create'. So there is no moment
        at which the copy hangs on a real network, may start by itself or has no mark. A Proxmox that cannot do that for a VM refuses before anything is made."""
        g, node, n = self.real, self.cluster.nodes[self.real.node.name], self.line["id"]
        nets = [y for k, v in sorted(conf.items()) if re.fullmatch(r"net\d+", k) for y in (f"--{k}", copy_net(v))]
        self.note_line(mine=None)
        r = node.run([*(["pct", "restore", str(n), vol, "--unprivileged", conf.get("unprivileged", "0")] if g.kind == "lxc" else ["qm", "create", str(n), "--archive", vol]),
                      "--storage", store, "--onboot", "0", "--start", "0", "--description", f"nightshift-copy-{self.line['mark']}", *nets], timeout=max(60, self.until - time.time()))
        self.log(self.job, r.out[-4000:] + r.err[-4000:])
        if r.rc:
            if "conflicts with other options" in r.err:
                self.note_line(mine=[])
                raise Skip(f"Proxmox op {node.name} is te oud voor een kopie van een VM, nodig is 7.2")
            raise Skip("te langzaam: de kopie was niet op tijd teruggezet" if r.rc == 124 else f"de backup is niet terug te zetten: {r.error}")
        found = copies_seen(node, n)
        if len(found) != 1 or found[0][:2] != (node.name, g.kind) or copy_mark(found[0][2]) != self.line["mark"] or parse_conf(found[0][2])[0].get("lock"):
            raise Fail("er staat nu een andere machine met dit nummer")
        made = parse_conf(found[0][2])[0]
        if any(re.fullmatch(r"net\d+", k) and f"bridge={COPY_NET.bridge}" not in v.split(",") for k, v in made.items()):
            raise Fail("de kopie hangt niet aan het gesloten netwerk")
        text = strip_copy(g.kind, found[0][2], n, self.line["mark"])
        write_atomic(ETC_PVE / "nodes" / node.name / ("lxc" if g.kind == "lxc" else "qemu-server") / f"{n}.conf", text)
        end = time.time() + 15
        while [x[2] for x in copies_seen(node, n)] != [text]:       # what the node itself sees counts
            if time.time() > end:
                raise Fail("de instellingen van de kopie zijn niet bewaard")
            time.sleep(.5)
        # Only now, because until this is written down take_away() still knows what to do with a copy that has everything of the backup in it
        vols = [re.sub(r"^(file|volume)=", "", v.split(",")[0]) for k, v in made.items() if COPY_DISKS[g.kind].fullmatch(k)]
        self.note_line(mine=[v for v in vols if own_volume(v, n)])
        self.check_disks(text, conf, store)

    def check_disks(self, text, conf, store):
        """Every disk is one of the copy itself, on the one storage. And everything that was in the backup is there."""
        g, n, mine = self.real, self.line["id"], parse_conf(text)[0]
        disks = {k for k in mine if COPY_DISKS[g.kind].fullmatch(k)}
        if foreign_disks(text, n) or not disks or copy_stores(g.kind, mine) != {store}:
            raise Fail("niet alle schijven van de kopie zijn van de kopie zelf, daarom niet gestart")
        out = data_outside(g.kind, conf)
        if gone := sorted(k for k, v in conf.items() if COPY_DISKS[g.kind].fullmatch(k) and k not in disks and k not in out and "media=cdrom" not in v and not v.startswith("none")):
            self.capped = self.capped or f"niet in de kopie: {', '.join(gone)}"

    # -- step 6 and 7: closed, on, and its place in there
    def cards(self):
        n = self.line["id"]
        return {f"{'veth' if self.real.kind == 'lxc' else 'tap'}{n}i{k[3:]}" for k in self.nets}

    def start(self):
        g, node, n = self.real, self.cluster.nodes[self.real.node.name], str(self.line["id"])
        self.leash = Leash(node)
        self.eaten = None, time.time()
        self.copy = Copied(self.cluster, {"vmid": n, "type": "lxc" if g.kind == "lxc" else "qemu", "name": g.name, "status": "stopped"}, self.line["mark"], self.leash)
        self.copy.win, self.copy.win_file = g.win, g.win_file
        self.nets = {k: v for k, v in self.copy.conf.items() if re.fullmatch(r"net\d+", k)}
        self.job.t, self.job.works, self.job.boot = self.copy, {}, ""
        if why := self.net.flaw():
            raise Fail(f"het netwerk is niet zeker gesloten: {why}")
        self.space(self.line["stores"][0], 0)       # restoring may have taken hours
        self.memory(self.copy.conf)
        self.watcher = threading.Thread(target=self.guard, args=(node,), daemon=True)
        self.watcher.start()
        begin = time.time()
        # Proxmox itself gives up on a VM after half a minute, unless it is told otherwise. A container has no such limit
        slow = ["--timeout", str(240 * self.pace)] if g.kind == "vm" else []
        r = self.leash.run([self.copy.tool, "start", n, *slow], timeout=300 * self.pace)
        if r.rc:
            raise Skip(f"de kopie start niet: {r.error}")
        # Its card is there now, so it can be seen where that hangs. The cable goes in right after: without one a system waits for minutes, and the start after
        # the update has one too
        if why := self.net.flaw(self.cards()):
            raise Fail(f"het netwerk is niet zeker gesloten: {why}")
        first = min(self.nets, key=lambda k: int(k[3:]))
        r = self.leash.run([self.copy.tool, "set", n, f"--{first}", self.nets[first].replace(",link_down=1", "")], timeout=60)
        if r.rc:
            raise Fail(f"de kopie is niet op het gesloten netwerk te zetten: {r.error}")
        self.card = first
        self.answers()
        self.job.took = time.time() - begin
        if why := self.net.flaw(self.cards()):
            raise Fail(f"het netwerk is niet zeker gesloten: {why}")
        self.take_place()

    def guard(self, node):
        """Every ten seconds: is it still closed, and is there still time? And every minute: is there still room for the others? If not, off at once."""
        tool, n = self.copy.tool, self.copy.key
        for turn in itertools.count(1):
            if self.calm.wait(10 * min(1, POLL)):
                return
            self.fed()
            why = self.net.flaw(self.cards())
            if why == "de node geeft geen antwoord":
                why = self.net.flaw(self.cards())       # once may be a hiccup of the connection
            why = f"het netwerk was niet zeker meer gesloten: {why}" if why else "te langzaam: de proef duurde te lang" if time.time() > self.until \
                else f"te langzaam: bij het downloaden kwam er {10 * self.pace} minuten niets binnen" if time.time() - self.eaten[1] > 600 * self.pace * min(1, POLL) \
                else self.tight() if turn % 6 == 0 else ""
            if why and not self.calm.is_set():
                self.leash.broken = why
                self.net.cut()
                node.run([tool, "stop", n], timeout=120)
                self.job.gone = True
                self.log(self.job, why)
                return

    def fed(self):
        """Remembers when something last came in. Only counts while Windows is downloading: installing may rightly be silent for a long time."""
        last = ""
        if self.copy.win:
            with contextlib.suppress(OSError):
                last = ((self.dir / f"{self.job.d['key']}.log").read_text(errors="replace")[-2000:].splitlines() or [""])[-1]
        came = sum((self.net.came() or {}).values()) if "downloaden: " in last else None
        if came is None or came != self.eaten[0]:
            self.eaten = came, time.time()

    def answers(self, limit=600):
        """Waits until the copy really does something, twice in a row."""
        limit *= self.pace
        end, good = time.time() + limit * min(1, POLL), 0
        while good < 2:
            r = self.copy.exec(["cmd.exe", "/c", "exit 0"] if self.copy.win else ["sh", "-c", "exit 0"], timeout=15)
            good = good + 1 if r.rc == 0 else 0
            if good < 2 and time.time() > end:
                raise Skip(self.starting(limit) or f"de kopie geeft geen antwoord: {r.error}")
            time.sleep(2 * min(1, POLL))

    def starting(self, limit):
        """Silent, but its console still moves: then it was only slow. A text that says so, or "" when nothing comes within a minute or there is no console to read."""
        ports = [f"/var/run/qemu-server/{self.copy.key}.{k}" for k, v in self.copy.conf.items() if re.fullmatch(r"serial\d", k) and v == "socket"]
        wait = 60 * min(1, POLL)
        if ports and "moves" in self.leash.run(["python3", "-I", "-c", CONSOLE, str(wait), *ports], timeout=wait + 30).out:
            return f"de kopie was na {limit // 60} minuten nog aan het opstarten"
        return ""

    def take_place(self):
        """Gives the copy its address on the closed network, next to its own, and looks whether the gateway answers."""
        mac = re.search(r"(?i)\b([0-9a-f]{2}(:[0-9a-f]{2}){5})\b", self.nets[self.card])
        text = (f'n=; for i in /sys/class/net/*; do [ -e "$i/master" ] || [ "$(cat "$i/address")" != "{mac[1].lower() if mac else ""}" ] || n=${{i##*/}}; done; [ -n "$n" ] || exit 3; '
                f'ip link set "$n" up; ip addr replace {COPY_NET.place}/24 dev "$n"; {REACHES}')
        argv = ["sh", "-c", text]
        if self.copy.win:
            text = (f"$a = Get-NetAdapter | Where-Object {{ $_.MacAddress -eq '{mac[1].upper().replace(':', '-') if mac else ''}' }} | Select-Object -First 1; if (-not $a) {{ exit 3 }}\n"
                    f"if (-not (Get-NetIPAddress -InterfaceIndex $a.ifIndex -IPAddress {COPY_NET.place} -ErrorAction SilentlyContinue)) {{ [void](New-NetIPAddress -InterfaceIndex $a.ifIndex -IPAddress {COPY_NET.place} -PrefixLength 24) }}\n"
                    f"$c = New-Object Net.Sockets.TcpClient; if (-not ($c.ConnectAsync('{COPY_NET.gate}', {COPY_NET.port}).Wait(5000) -and $c.Connected)) {{ exit 1 }}")
            argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(text.encode("utf-16-le")).decode()]
        end = time.time() + 90 * self.pace * min(1, POLL)
        while (r := self.copy.exec(argv, timeout=30)).rc:
            if time.time() > end:
                raise Skip("de kopie heeft geen netwerkkaart meer" if r.rc == 3 else "de kopie kan de doorgang niet bereiken")
            time.sleep(3 * min(1, POLL))

    # -- step 7 to 9: what works, the update, and what works after it
    def look_now(self):
        """What works in the copy at this moment, or None when it does not say."""
        lines = self.copy.agent("pulse", timeout=60).out.splitlines()
        if "pulse=1" not in lines:
            return None
        self.odd = now = pulse_sort(lines)
        loops = {x for x, n in now["again"].items() if self.counts is not None and n > self.counts.get(x, 0)}       # fell over since the last look: that is not running
        self.counts = now["again"]
        self.seen |= now["unit"]
        want = self.own(self.real).get("must_work", [])
        said = self.ask_inside(self.job, want) if want else {}
        return {f"unit={x}" for x in now["unit"] - loops | now["rest"] & self.seen} | {f"port={x}" for x in now["port"]} | {x for x in want if work_result(x, said.get(x))[0]}

    def baseline(self):
        """What works before the update: what is there twice in a row, once it has settled. What starts slowly and runs on the real machine gets its time."""
        self.copy.install_agent()
        want, begin, was, ill, there = set(self.own(self.real).get("must_work", [])), time.time(), None, set(), self.real_pulse["unit"]
        ports = {f"port={x}" for x in self.real_pulse["port"]}      # a service can run for minutes before it opens its port, and never_ran() asks for that one
        while True:
            now, slow = self.look_now(), time.time() - begin > self.works_limit(self.copy) * min(1, POLL)
            self.before, ill = ill | self.odd["failed"] | self.odd["busy"], self.odd["failed"] | self.odd["busy"]
            if now and was and (now == was and want | ports <= now and not (self.odd["busy"] | self.odd["wait"]) & there and time.time() - begin > 30 * min(1, POLL) or slow):
                base = now & was
                break
            if slow and now is None:
                raise Skip("de kopie zegt niet wat er werkt")
            if slow and not now:
                raise Skip("in de kopie draait niets om te vergelijken")
            was = now
            time.sleep(10 * min(1, POLL))
        if not base:
            raise Skip("in de kopie draait niets om te vergelijken")
        if want - base:
            self.capped = self.capped or f"werkte in de kopie vooraf al niet: {self.words(want - base)}"
        self.log(self.job, f"werkt vooraf: {', '.join(sorted(base))}")
        return base

    @staticmethod
    def words(things):
        return ", ".join(sorted({"tcp:" + x[5:] if x.startswith("port=") else re.sub(r"\.service$", "", x.partition("=")[2]) if x.startswith(("unit=", "failed=")) else x.partition("?")[0] for x in things}))

    @classmethod
    def some(cls, things):
        names = cls.words(things).split(", ")
        return ", ".join(names[:12]) + (" ..." if len(names) > 12 else "")

    def never_ran(self):
        """What runs on the real machine and never ran steadily in the copy was not tried. A service that starts by itself should have, and a port should have been open: without
        it nothing is certain. Whose port it is nobody knows: with something that was started by hand it may be of that."""
        steady = self.base | self.after
        away = {x for x in self.real_pulse["unit"] if f"unit={x}" not in steady}
        soft, ports = away & self.real_pulse["hand"], {f"port={x}" for x in self.real_pulse["port"]} - steady
        if firm := {f"unit={x}" for x in away - soft} | (set() if soft else ports):
            text = f"draait op de echte machine, maar niet in de kopie: {self.words(firm)}"
            if self.capped:
                self.notes.insert(0, text)
            self.capped = self.capped or text
        if soft:
            self.notes.append(f"niet geprobeerd, want het start niet vanzelf: {self.words({f'unit={x}' for x in soft} | ports)}")

    def renew(self):
        """The update, by the same agent as for the real machine, with the gateway as its way out."""
        job, wrong, win, self.ran = self.job, "", self.copy.win, True
        if win and "way=1" not in (r := self.copy.agent("way", "set", f"{COPY_NET.gate}:{COPY_NET.port}", timeout=300)).out:
            raise Skip(f"Windows neemt de doorgang niet aan: {r.error}")
        for _ in range(2):
            job.proxy = "" if win else self.net.proxy
            try:
                d = self.agent_run(job, "update")
            finally:
                job.proxy = ""
            _, refused, lost = self.net.asked()
            if refused and not (win and d.get("result") in ("ok", "uptodate")):        # there every program goes through it, not only the update
                raise Skip(f"de update wilde naar een plek die niet op de lijst staat: {', '.join(sorted(refused)[:5])}")
            if d.get("result") in ("ok", "uptodate"):
                break
            said = d.get("msg") or "de update gaf geen antwoord"
            if lost or not re.match(r"^upgrade mislukt|^apt/dpkg is na de upgrade niet in orde", said) or re.search(r"[Ff]ailed to fetch|[Uu]nable to (fetch|connect)|Could not (resolve|connect)|geheugen", said):
                raise Skip(f"de update is niet uitgevoerd: {said}")
            if not sum((self.net.came() or {}).values()):
                raise Skip("er kwam niets binnen, dus dit zegt niets over de update")
            if wrong:           # only what goes wrong twice is the update itself
                raise BadUpdate(said)
            wrong = said
        if lost and not win:
            self.capped = self.capped or f"een bron gaf geen antwoord: {', '.join(sorted(lost)[:5])}"
        done = None
        with contextlib.suppress(OSError, ValueError, KeyError):
            done = json.loads(self.packs_file(job).read_text())["done"]
        if done is None:
            raise Skip("niet te zien wat er is bijgewerkt")
        self.updates, self.tested = done, {x[0]: x[2] for x in done}
        self.notes += [x for x in job.d["warnings"] if x not in self.notes]
        if wrong:
            self.capped = self.capped or f"de update lukte pas de tweede keer: {wrong}"
        if d.get("health") == "bad":        # on the real machine this would be a failed update
            self.look_now()
            told = [x for x in job.d["warnings"] if re.match(r"(service|poort) ", x)]       # a job of a timer that cannot do its work without internet is no news
            told = [x for x in told if not ((m := re.match(r"service omgevallen sinds [^:]*: (.+)", x)) and set(m[1].split()) <= self.odd["job"])] if told else job.d["warnings"] or ["-"]
            if told:
                self.capped = self.capped or f"na de update was niet alles goed: {told[0]}"

    def again(self, base):
        """Restarts the copy, and returns what does not work any more. Slow is not broken: everything gets its time, and silence is no answer.
        Good is only what stays good: everything together, in every look for half a minute. A service that keeps falling over is there now and then too."""
        job = self.job
        if self.reboot(job, first=True):
            raise Skip(not self.copy.win and self.starting(self.gets(job)) or "de kopie kwam na de herstart niet terug")
        self.answers()
        self.take_place()
        self.set(job, phase="nacontrole")
        end, left, whole, self.counts = time.time() + self.works_limit(self.copy) * min(1, POLL), set(base), None, None
        while True:
            now = self.look_now()
            if now is not None:
                left = base - now | {f"failed={x}" for x in self.odd["failed"] - self.before}
                self.after = now if left or not whole else self.after & now
                whole = None if left else whole or time.time()
                if whole and time.time() - whole > 30 * min(1, POLL):
                    return left
            if time.time() > end:
                if now is None:
                    raise Skip("de kopie zegt niet wat er na de herstart werkt")
                if left:
                    return self.certain(left)
            time.sleep(10 * min(1, POLL))

    def certain(self, left):
        """What really does not work. A slow VM can still be starting when its time is over: a service that is only waiting for its turn is not broken, and then
        nobody can say whose port that was either."""
        late = {x for x in left if x.startswith("unit=") and x[5:] in self.odd["wait"]} if self.pace > 1 else set()
        if not late:
            return left
        self.log(self.job, f"nog niet aan de beurt bij het opstarten: {self.words(late)}")
        if sure := {x for x in left - late if x.startswith(("unit=", "failed="))}:
            return sure
        raise Skip(f"de kopie was na {round(self.works_limit(self.copy) / 60)} minuten nog aan het opstarten")


class Unproven(Skip):
    """This machine can never be rehearsed the way it is now."""


class BadUpdate(Exception):
    """The update itself failed on the copy."""


def disk_bytes(value):
    m = re.search(r"(?:^|,)size=([\d.]+)([KMGT]?)(?:,|$)", value)
    return float(m[1]) * 1024 ** " KMGT".index(m[2] or " ") if m else 0


def source_names(urls, own):
    """([what the gateway passes on], [what it will not]). A source at another port or inside is only passed on when somebody put it on the list, as name:port."""
    names, wrong = set(), set()
    for u in urls:
        m = re.fullmatch(r"(https?)://([A-Za-z0-9.-]+)(?::(\d{1,5}))?(/.*)?", u)
        if not m:
            if not u.startswith(("file:", "copy:")):
                wrong.add(re.sub(r"//[^/@]*@", "//", printable(u))[:120])
            continue
        host, port = m[2].lower().rstrip("."), int(m[3] or (443 if m[1] == "https" else 80))
        place = f"{host}:{port}"
        if place in {x.lower() for x in own}:
            names.add(place)
        elif port == (443 if m[1] == "https" else 80) and GATE_NAME.fullmatch(host) and not re.fullmatch(r"[\d.]+|localhost", host):
            names.add(host)
        else:
            wrong.add(place)
    return sorted(names), sorted(wrong)


# -- by hand, and in the nights before the round
def rehearsal_rows(keys=None):
    """[{key, name, s, why, at, ...}] for the screen."""
    out = []
    for k, d in rehearsed().items():
        if keys is None or k in keys:
            s, why = rehearsal_state(d)
            out.append({"key": k, "name": d.get("name", k), "s": s, "why": why, "at": d.get("at"), "backup": d.get("backup"), "notes": [*left_behind(k), *(str(x) for x in d.get("notes") or [])][:12],
                        "n": len(d.get("done") or []), "none": s == "unknown" and not_done(d)})
    return out


def rehearsal_busy():
    """Name of the machine that is being rehearsed now, or ""."""
    own = CopyLock.owner() if COPIES.is_dir() else None
    return "" if not own or own.get("run") == "cleaning" or own.get("node") == cluster_node() and not pid_alive(own.get("pid") or 0) else str(own.get("run"))


def rehearse_go(key, name):
    """Somebody decides: update this machine without a good rehearsal."""
    d = rehearsed().get(key)
    s = rehearsal_state(d)[0]
    if s in ("never", "go") or s == "good" and not newer_than(key, d, Runs().all()):
        raise Usage(f"{name} wacht nergens op")
    keep_rehearsal(lambda d: d.update({key: {"at": 0, "s": "unknown", "why": "", "name": name, **d.get(key, {}), "go": time.time()}}))


REHEARSAL_WORDS = {"good": ("✔", "green", "goed"), "bad": ("✘", "red", "ging mis"), "unknown": ("!", "yellow", "niet te beoordelen"), "none": ("!", "yellow", "niet uitgevoerd"),
                   "never": ("–", "dim", "kan niet"), "go": ("·", "dim", "gaat zonder proef mee")}


def cmd_rehearse(argv):
    p = parser("rehearse")
    p.add_argument("target", nargs="?")
    p.add_argument("--go", action="store_true")
    p.add_argument("--stop", action="store_true")
    a = p.parse_intermixed_args(argv)
    if a.stop + a.go > 1 or a.go and not a.target or a.stop and a.target:
        raise Usage("gebruik: nightshift rehearse, rehearse ID, rehearse ID --go of rehearse --stop")
    if a.stop:
        cl = Cluster(load_config())
        own = CopyLock.busy(cl)
        if not own or not own.get("pid"):
            raise Usage("er loopt geen proef op een kopie")
        cl.nodes[own["node"]].run(["kill", "-TERM", str(own["pid"])])
        print("De proef stopt en ruimt eerst op.")
        return 0
    on = colors()

    def show(x):
        sign, colour, word = REHEARSAL_WORDS["none" if x["none"] else x["s"]]
        print(Said(f"  {paint(sign, colour, on)} {x['key']:<6} {x['name']}: {T(word)}" + (f". {T(cap(x['why']))}" if x["why"] else "")))
    if not a.target:
        rows = rehearsal_rows()
        for x in sorted(rows, key=lambda x: int(x["key"])):
            show(x)
        if busy := rehearsal_busy():
            print(f"\nNu bezig met een kopie van {busy}")
        for n, x in copy_lines().items():
            if x.get("stays"):
                print(f"\nKopie {n} op {x['node']} staat er nog: {x['stays']}")
        if not rows and not busy:
            print("Er is nog niets op een kopie geprobeerd. Zie: nightshift help rehearse")
        return 0
    cfg = load_config()
    if a.go:
        hits = Cluster(cfg).match(a.target)
        if len(hits) != 1:
            raise Usage("geef het ID of de naam van één machine")
        rehearse_go(hits[0].key, hits[0].name)
        print(f"{hits[0].name} mag zonder proef worden bijgewerkt.")
        return 0
    one = Rehearsal(cfg, a.target, by=os.environ.get("PVU_BY") or "CLI")
    print(f"Proef op een kopie van {one.real.name}\n")

    def halt(*_):
        raise Halt
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, halt)
    d = one.rehearse()
    print()
    s = rehearsal_state(d)[0]
    show({"key": one.real.key, "name": one.real.name, "s": s, "why": d["why"], "none": s == "unknown" and not_done(d)})
    for x in [*d["notes"], *([d["left"]] if d["left"] else [])]:
        print(Said(f"      {T(x)}"))
    print(Said(f"\n{T('Logboek')}: {one.dir}"))
    return {"good": 0, "bad": 1}.get(d["s"], 3)


def rehearsal_never(rows):
    """Writes down which of these machines can never be rehearsed, so the round takes them along and the report can say why."""
    soft, old, now = soft_seen(), rehearsed(), time.time()
    new = {r["key"]: why for r in rows if (why := beforehand(r, soft))}
    names = {r["key"]: r["name"] for r in rows}

    def change(d):
        for k, why in new.items():
            d[k] = {"at": now, "s": "unknown", "why": why, "never": True, "name": names[k], "go": d.get(k, {}).get("go")}
        for k in names:
            if k not in new and d.get(k, {}).get("never") and not (d[k].get("run") and now - d[k]["at"] < 72000):       # solved meanwhile, or it was only seen inside: look again
                d.pop(k)
    if new or any(old.get(k, {}).get("never") for k in names):
        keep_rehearsal(change)
    return new


def rehearsal_todo(rd, since, runs=None):
    """Which machines still have to be rehearsed, in this order: the test group, then what is important, and within those what must work."""
    who, rows = rd.members(), {r["key"]: r for r in machines(runs or Runs().all())[2]}
    mine = [(i, rows[g["key"]]) for i, w in enumerate(("test", "important", "normal")) for g in who[w] if g["key"] in rows and g["kind"] in ("lxc", "vm")]
    never, seen, out = rehearsal_never([r for _, r in mine]), rehearsed(), []
    for i, r in mine:
        d = seen.get(r["key"], {})
        s, _ = rehearsal_state(d)
        if r["key"] in never or not reachable(r) or s in ("go", "never") or d.get("at", 0) >= since:       # once a night is enough
            continue
        if s == "good" and not newer_than(r["key"], d, runs or Runs().all()):
            continue
        if s == "bad" and d.get("at", 0) > since - REHEARSAL_NIGHTS * 86400:        # somebody has to choose
            continue
        out.append((s == "unknown" and d.get("s") == "unknown", i, not rd.cfg["machines"].get(r["key"], {}).get("must_work"), r["id"], r["key"], d.get("took") or 2700))
    return [(k, took) for *_, k, took in sorted(out)]


def rehearse_sync(r):
    """The timer for the nights before the round is only there when both are on. Called from round_sync."""
    svc, tim = (ETC / "systemd/system" / f"{NEW}-rehearse.{x}" for x in ("service", "timer"))
    if not (r["on"] and r["rehearse"]) or home_node():
        if tim.exists() or svc.exists():
            subprocess.run(["systemctl", "disable", "--quiet", "--now", tim.name], stderr=subprocess.DEVNULL)
            for f in (svc, tim):
                f.unlink(missing_ok=True)
            subprocess.run(["systemctl", "daemon-reload"])
        return
    when_ = cal_unit(["*-*-* " + r["rehearse_from"]], cal_gap(range(7), r["rehearse_from"]))
    want = {svc: "[Unit]\nDescription=nightshift: rehearses updates on a copy\nWants=network-online.target\nAfter=network-online.target pve-guests.service\n\n"
                 f"[Service]\nType=oneshot\nTimeoutStartSec=infinity\nTimeoutStopSec=30min\nKillMode=mixed\nExecStart={sys.executable} -I {safe_script(public=False)} _rehearsals\n",
            tim: f"[Unit]\nDescription=nightshift: rehearses updates on a copy\n\n[Timer]\n{when_}OnBootSec=10min\n\n[Install]\nWantedBy=timers.target\n"}
    if any(not f.exists() or f.read_text() != t for f, t in want.items()):
        for f, t in want.items():
            f.write_text(t)
        subprocess.run(["systemctl", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "enable", "--quiet", tim.name], check=True)
        subprocess.run(["systemctl", "restart", tim.name], check=True)


def rehearsal_window(r, now):
    """(begin, end) of the night that is going on now, or None."""
    for back in (0, 1):
        t = time.localtime(now - back * 86400)
        begin = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, *map(int, r["rehearse_from"].split(":")), 0, 0, 0, -1))
        if begin <= now < (end := clock_after(r["rehearse_until"], begin)):
            return begin, end
    return None


def cmd_rehearsals(argv):
    """_rehearsals: the nights before the round, one machine after another."""
    def halt(*_):
        raise Halt
    signal.signal(signal.SIGTERM, halt)
    try:
        while True:
            rd, st, now = Round(), round_state(), time.time()
            if not rd.r["on"] or not rd.r["rehearse"] or st["paused"] or paused(rd.cfg) or home_node() or not (night := rehearsal_window(rd.r, now)):
                return 0
            t = rd.current(st, now)
            if not rehearsal_counts(t["month"], rd.cfg) or not rehearsal_begin(t) <= now < t["begin"]:
                return 0
            key = next((k for k, took in rehearsal_todo(rd, night[0]) if now + took < night[1]), None)
            if not key:
                return 0
            more = [*(EXTRAS if rd.r["extras"] else ()), *([APPS] if rd.r["apps"] else [])]
            try:
                Rehearsal({**rd.cfg, "extras": sorted({*rd.cfg["extras"], *more})}, key, night[1], ROUND_BY).rehearse()
            except Busy:
                time.sleep(60 * min(1, POLL))
            except Usage as e:      # gone meanwhile
                print(f"{key}: {e}", flush=True)
                keep_rehearsal(lambda d, k=key, e=e: d.update({k: {**d.get(k, {}), "at": time.time(), "s": "unknown", "why": str(e)}}))
            signal.signal(signal.SIGTERM, halt)
    except Halt:
        return 0


def rehearsal_view(rd, rows, who):
    """What the page of the round shows, or None when it is off."""
    if not rd.r["rehearse"]:
        return None
    soft, seen, out, now = soft_seen(), {x["key"]: x for x in rehearsal_rows()}, [], time.time()
    t = rd.current(round_state(), now)
    counts = rd.r["on"] and rehearsal_counts(t["month"], rd.cfg)
    late = counts and now >= min(t["test"], t["begin"])          # the nights are over: whatever was not tried waits for somebody now
    runs, tried = Runs().all(), rehearsed()
    for w in ("test", "important", "normal"):
        for r in (rows[g["key"]] for g in who[w] if g["key"] in rows):
            x = seen.get(r["key"])
            if x and x["s"] == "unknown" and not late and now - x["at"] > REHEARSAL_VALID:         # of a round before; its turn comes again
                x = None
            x = x or {"key": r["key"], "s": "unknown" if late else "wait", "why": rehearsal_state(None)[1] if late else "", "at": None, "notes": left_behind(r["key"]), "n": 0, "none": late}
            if x["s"] == "good" and (new := newer_than(r["key"], tried.get(r["key"], {}), runs)):       # it gets another turn, and without one the round leaves it alone
                x = {**x, "s": "unknown" if late else "wait", "why": newer_text(new)}
            if x["s"] != "go" and (why := beforehand(r, soft)):
                x = {**x, "s": "never", "why": why, "at": None, "notes": [], "none": False}
            out.append({**x, "name": r["name"], "waits": x["s"] == "bad" and counts and now >= rehearsal_begin(t) or x["s"] == "unknown" and late})
    return {"rows": out, "from": max(t["month"], round_state()["copies"]), "later": rd.r["on"] and not counts, "nights": rehearsal_nights(rd, t) if counts else [], "busy": rehearsal_busy(), "stays": [{"id": n, "node": x["node"], "why": x["stays"]} for n, x in copy_lines().items() if x.get("stays")]}
