# ------------------------------------------------------------------ updates through the host
# A machine without internet gets its updates through its own host: for as long as one task of the agent takes there is one way out, to the sources of that very
# machine and to nothing else, and after it that way is gone. In a container the gateway (closed.py) listens on 127.0.0.1 and nothing is added. A VM gets a second
# network card on a closed network of its own.
# This is a real machine and not a copy. So: whatever is not certain is refused before anything changes, the only thing ever taken away is the card with the very
# address, name and network that are in the journal, and a VM that stops halfway starts again without that card.
DOORS = ETC_PVE / "nightshift-doors"        # the journal: one line per machine with a way out, visible on every node
DOOR_NET = ClosedNet(None, name="door")     # its addresses, and where the program is on a node
DOOR_MAC, DOOR_LEASE, DOOR_MOST = "02:4E:53", 300, 99      # how our cards begin, seconds without a sign of life, how many at once
DOOR_IN = threading.Lock()
DOOR_NO = {"ip": "in deze VM ontbreekt het programma ip", "keeps": "dit systeem onthoudt elke netwerkkaart die het ziet", "cloud": "cloud-init stelt in deze VM elke nieuwe netwerkkaart in, haal daar hotplug weg bij updates, network, when",
           "address": "deze VM gebruikt de adressen van de doorgang zelf al", "card": "de VM ziet de tijdelijke netwerkkaart niet", "reach": "de VM kan de doorgang niet bereiken, misschien houdt zijn eigen firewall dat tegen",
           "named": "de naam van de tijdelijke netwerkkaart staat al in de netwerkinstellingen van de VM", "set": "de tijdelijke netwerkkaart is in de VM niet in te stellen",
           "route": "iets in de VM ging de tijdelijke netwerkkaart zelf instellen"}


class DoorLock(ClusterLock):
    """Held for a moment, to choose a network and write a line, or to take something away."""
    place, program = DOORS / "busy", OURS

    @classmethod
    def busy(cls, cluster):
        own = cls.owner()
        with contextlib.suppress(OSError):
            node = own and cluster.nodes.get(own["node"])
            if own and (not node or not node.online or time.time() - cls.place.stat().st_mtime > 1800):
                return None
        return super().busy(cluster)


@contextlib.contextmanager
def door_lock(cluster, wait=180):
    with DOOR_IN:
        with contextlib.suppress(OSError):
            DOORS.mkdir(exist_ok=True)
        end, run = time.time() + wait, f"doors-{secrets.token_hex(4)}"
        while True:
            try:
                DoorLock.acquire(cluster, run=run)
                break
            except Usage as e:
                if not cluster.quorate or time.time() > end:
                    raise Fail(str(e)) from None
                time.sleep(random.uniform(.2, 1) * min(1, POLL))
        try:
            yield
        finally:
            DoorLock.release(run)


# -- the journal
def door_lines():
    """{number: line}. A line is written before anything is made, and goes when nothing of it is left."""
    out = {}
    for f in sorted(DOORS.glob("*.json")) if DOORS.is_dir() else ():
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            x = json.loads(f.read_text())
            if (type(x["id"]) is int and str(x["id"]) == f.stem and x["kind"] in ("lxc", "vm") and re.fullmatch(r"door[1-9]\d?", x["net"]) and re.fullmatch(r"[0-9a-f]{32}", x["mark"])
                    and x["at"] > 0 and isinstance(x["node"], str) and len(x["by"]) == 3
                    and (x["kind"] == "lxc" or re.fullmatch(r"net\d+", x["card"]) and re.fullmatch(rf"{DOOR_MAC}(:[0-9A-F]{{2}}){{3}}", x["mac"]))):
                out[x["id"]] = x
    return out


def door_lease(net):
    return f"/run/nightshift-gateway-{net}.lease"


def members():
    """The nodes, without asking Proxmox anything: also when there is no quorum."""
    cl = object.__new__(Cluster)
    cl.nodes, cl.quorate = {}, True
    cl.read_members()
    cl.local = next(n for n in cl.nodes.values() if n.local)
    return cl


def door_dead(cluster, x):
    """Is whoever opened this gone? Only yes when that is certain."""
    node, (by, pid, begin) = cluster.nodes.get(x["node"]), x["by"]
    if node and node.online:
        r = node.run(["sh", "-c", '[ -e "$1" ] || { echo none; exit 0; }; echo $(($(date +%s) - $(stat -c %Y "$1")))', "sh", door_lease(x["net"])], timeout=20)
        if r.rc == 0 and (r.out.strip() == "none" or r.out.strip().isdigit() and int(r.out) > DOOR_LEASE):
            return True
    by = cluster.nodes.get(by)
    if by and by.online:
        r = by.run(["sh", "-c", f"echo at={process_begin(int(pid))}; echo eof="], timeout=20)
        return r.rc == 0 and "eof=" in r.out and f"at={begin}\n" not in r.out
    return time.time() - x["at"] > 86400


def process_begin(pid):
    """The words for a shell that give the moment this process began: a number can be given out again."""
    return f"$(if [ -d /proc/self ]; then sed 's/.*) //' /proc/{pid}/stat 2>/dev/null | cut -d' ' -f20; else ps -o lstart= -p {pid} | tr -s ' ' -; fi)"


# -- taking away. The only place where that happens
def door_conf(n):
    """(node, text) of this VM, wherever it is now. None when there is none; fails when that cannot be seen."""
    if not (ETC_PVE / ".members").exists() and "PVU_ETC_PVE" not in os.environ:
        raise Fail(f"{ETC_PVE} is er niet")
    found = list((ETC_PVE / "nodes").glob(f"*/qemu-server/{int(n)}.conf"))
    if not found:
        return None
    return found[0].parent.parent.name, found[0].read_bytes().decode(errors="surrogateescape")


def conf_digest(text):
    """What Proxmox calls the digest: with it a change is only made when nobody else was in between."""
    return hashlib.sha1(text.encode(errors="surrogateescape")).hexdigest()


def conf_parts(text):
    """{part of a configuration: its lines as a dict}; the first one, which counts now, is ""."""
    out, now = {"": {}}, ""
    for line in text.splitlines():
        if m := re.fullmatch(r"\[(.+)\]", line.strip()):
            now = m[1]
            out[now] = {}
        elif ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            out[now][k.strip()] = v.strip()
    return out


def is_card(value, mac, net):
    """Is this the card we made? By its address and by its network, both."""
    parts = value.split(",")
    return bool(re.fullmatch(rf"(?i)\w+={re.escape(mac)}", parts[0])) and f"bridge=ns{net}" in parts[1:]


def stray_cards(conf):
    """Cards that can only come from here: our own kind of address, on our own kind of network. They come back with a backup from during an update."""
    return [k for k, v in conf.items() if re.fullmatch(r"net\d+", k) and re.match(rf"(?i)\w+={DOOR_MAC}(:[0-9a-f]{{2}}){{3}}(,|$)", v) and re.search(r",bridge=nsdoor[1-9]\d?(,|$)", v)]


def door_cards(conf):
    """Cards on a network of ours, whatever their address: a clone made during an update gets a new one. Only to tell, never to take away."""
    return [k for k, v in conf.items() if re.fullmatch(r"net\d+", k) and re.search(r",bridge=nsdoor[1-9]\d?(,|$)", v)]


def has_card(text, x):
    """Is this very card in the VM, or waiting to be added at its next start? That is what Proxmox leaves when adding it to a running VM fails."""
    parts = conf_parts(text)
    now, wait = parts[""].get(x["card"]), parts.get("PENDING", {}).get(x["card"])
    return any(v is not None and is_card(v, x["mac"], x["net"]) for v in (now, wait)) and all(v is None or is_card(v, x["mac"], x["net"]) for v in (now, wait))


def drop_card(cluster, x):
    """Takes this one card out of the VM. Returns why it is still there, or ""."""
    sure = False
    for _ in range(4):
        at = door_conf(x["id"])
        if not at:
            return ""
        name, text = at
        node = cluster.nodes.get(name)
        if not node or not node.online:
            return f"node {name} is offline" if has_card(text, x) else ""
        if not has_card(text, x):       # gone, or by now somebody else's. Unless Proxmox is still busy adding it: then it holds this file
            if sure:
                return ""
            if node.run(["sh", "-c", '[ ! -e "$1" ] || flock -w 20 "$1" true', "sh", f"/var/lock/qemu-server/lock-{x['id']}.conf"], timeout=40).rc:
                return "Proxmox is nog bezig met deze VM"
            sure = True
            continue
        conf = conf_parts(text)[""]
        lock = conf.get("lock", "")
        if lock not in ("", "backup"):
            return f"vergrendeld door Proxmox ({lock})"
        # During a backup too: that has its own copy of the configuration, and waiting would mean hours. The digest makes sure that it still is what was read here
        r = node.run(["qm", "set", str(x["id"]), "--delete", x["card"], "--digest", conf_digest(text), *(["--skiplock", "1"] if lock else [])], timeout=120)
        at = door_conf(x["id"])
        if not at or not has_card(at[1], x):
            return ""
        time.sleep(2 * min(1, POLL))
    return r.error if r.rc else "de VM laat de tijdelijke netwerkkaart niet los"


def clear_inside(cluster, x, wait=0):
    """Takes away what the VM was told about this card, after that card is gone, and lets the VM say that nothing of it is left. Returns why that is not certain, or "".
    All of it is in /run, so a VM that went off since has nothing of it any more."""
    n, key, end = DOOR_NET, str(x["id"]), None
    while True:
        at = door_conf(x["id"])
        if not at:
            return ""
        node = cluster.nodes.get(at[0])
        if not node or not node.online:
            return f"node {at[0]} is offline"
        pace = vm_pace(node, conf_parts(at[1])[""])
        end = end or time.time() + wait * pace * min(1, POLL)
        r = node.guest_exec(key, ["sh", AGENT, "door", "out", x["mac"], n.place, n.gate, str(n.port)], timeout=20 * pace)
        said = r.out.splitlines()
        if r.rc == 0 and "ok=1" in said and "left=1" not in said:
            return ""
        s = node.run(["qm", "status", key, "--verbose"], timeout=20)
        up = re.search(r"(?m)^uptime: (\d+)$", s.out)
        if re.search(r"(?m)^status: stopped$", s.out) or up and time.time() - int(up[1]) > x["at"] + 60:
            return ""
        if time.time() >= end:
            return "in de VM staat nog een instelling van de tijdelijke netwerkkaart" if "ok=1" in said else f"de VM geeft geen antwoord: {r.error}"
        time.sleep(3 * min(1, POLL))


def forget_door(x):
    """The line goes last, and only when it is still this one."""
    if (door_lines().get(x["id"]) or {}).get("mark") == x["mark"]:
        (DOORS / f"{x['id']}.json").unlink(missing_ok=True)


def door_cut(cluster, x):
    """The host lost its power right between adding the card and marking it as to be removed: then the VM did not start with it. Written down before the card goes."""
    at = door_conf(x["id"])
    parts = conf_parts(at[1]) if at else {"": {}}
    if not x.get("cut") and is_card(parts[""].get(x["card"], ""), x["mac"], x["net"]) and x["card"] not in re.split(r"[,; ]+", parts.get("PENDING", {}).get("delete", "")):
        x = {**x, "cut": 1}
        write_atomic(DOORS / f"{x['id']}.json", json.dumps(x))
    return x


def door_wake(cluster, x, tell):
    """Turns on a VM that stayed off because of our card. Only when its host started again since, and it is meant to start by itself. Returns why that has to wait, or ""."""
    at = door_conf(x["id"])
    if not at:
        return ""
    node, key, conf = cluster.nodes.get(at[0]), str(x["id"]), conf_parts(at[1])[""]
    if not node or not node.online:
        return f"node {at[0]} is offline"
    r = node.run(["sh", "-c", 'echo up=$(cut -d. -f1 /proc/uptime); echo now=$(date +%s); echo guests=$(systemctl is-active pve-guests.service); qm status "$1"; echo eof=', "sh", key], timeout=60)
    d = dict(re.findall(r"(?m)^(up|now|guests)=(\S+)$", r.out))
    if "eof=" not in r.out or not all(d.get(k, "").isdigit() for k in ("up", "now")):
        return "niet te zien of deze VM aan staat"
    if int(d["now"]) - int(d["up"]) < x["at"] or not re.search(r"(?m)^status: stopped$", r.out):
        return ""
    if d.get("guests") == "activating" or d.get("guests") == "inactive" and int(d["up"]) < 900:      # it may still get its turn
        return "Proxmox is nog bezig de machines te starten"
    ha = small_text(ETC_PVE / "ha/resources.cfg")
    name = conf.get("name", key)
    if re.search(rf"(?m)^vm:\s*{key}\s*$", ha):
        tell(f"{name} staat uit na een stroomstoring tijdens het bijwerken. Hij staat in HA, zet hem daar weer aan")
    elif conf.get("onboot") == "1":
        r = node.run(["qm", "start", key], timeout=300)
        tell(f"{name} stond uit na een stroomstoring tijdens het bijwerken en gaat niet aan: {r.error}" if r.rc else f"{name} stond uit na een stroomstoring tijdens het bijwerken en is weer aangezet")
    return ""


def small_text(path):
    try:
        return path.read_text()
    except OSError:
        return ""


def settle_door(cluster, x, left=True, tell=lambda s: None):
    """Closes the way out: first the network, so nothing gets anywhere any more, then the card. Returns why not all of it is gone, or "".
    What is left then is inside the VM: clear_inside(), and after that the line goes: forget_door(). left: this is not from ourselves, but was left behind."""
    node, why = cluster.nodes.get(x["node"]), ""
    if node and node.online:        # on a node that is gone the network is gone too, and its timer looks for the rest as soon as it is back
        why = ClosedNet(node, name=x["net"]).down()
        why = f"het gesloten netwerk staat er nog: {why}" if why else ""
    if x["kind"] == "vm":
        if left:
            x = door_cut(cluster, x)
        why = drop_card(cluster, x) or why
        if left and not why and x.get("cut"):
            why = door_wake(cluster, x, tell)
    if not why and node and node.online:
        node.run(["rm", "-f", door_lease(x["net"])], timeout=20)
    return why


def settle_doors(cluster, say, only=None, tell=None):
    """Closes what was left open by somebody who is gone. Never what still has a sign of life."""
    if not any(only in (None, x["node"]) for x in door_lines().values()):
        return
    with door_lock(cluster):
        done = [(x, settle_door(cluster, x, tell=tell or say)) for x in door_lines().values() if only in (None, x["node"]) and door_dead(cluster, x)]
    for x, why in done:         # a VM may take long to answer: others may open and close theirs meanwhile
        why = why or (clear_inside(cluster, x) if x["kind"] == "vm" else "")
        if not why:
            with door_lock(cluster):
                forget_door(x)
        say(f"{x['id']}: de weg naar buiten was open gebleven, dicht, maar nog niet alles is weg: {why}" if why else f"{x['id']}: de weg naar buiten was open gebleven, nu dicht")


def door_watch(node, on):
    """The timer that closes what stays open on a node, also when whoever opened it is gone. Exists only for as long as there is something to close."""
    base, name = str(ETC / "systemd/system/nightshift-doors"), "nightshift-doors"
    if not on:
        node.run(["sh", "-c", f'[ ! -e "$1.timer" ] && [ ! -e "$2" ] || {{ systemctl disable --quiet --now {name}.timer; rm -f "$1.timer" "$1.service" "$2"; systemctl daemon-reload; }}', "sh", base, DOOR_NET.helper])
        return
    text = Path(__file__).read_text()
    if node.run(["sh", "-c", f'[ "$(cksum <"$1")" = "$2" ] && systemctl is-active --quiet {name}.timer', "sh", DOOR_NET.helper, sheet_sum(text)], timeout=20).rc == 0:
        return
    ship(node, DOOR_NET.helper)
    for end, text in (("service", f"[Unit]\nDescription=nightshift: closes ways out that were left open\nAfter=pve-cluster.service\n\n[Service]\nType=oneshot\nTimeoutStartSec=900\nExecStart=/usr/bin/python3 -I {DOOR_NET.helper} _doors\n"),
                      ("timer", "[Unit]\nDescription=nightshift: closes ways out that were left open\n\n[Timer]\nOnBootSec=30s\nOnUnitInactiveSec=1min\nOnActiveSec=1min\nAccuracySec=5s\n\n[Install]\nWantedBy=timers.target\n")):
        r = node.run(["sh", "-c", 'cat >"$1"', "sh", f"{base}.{end}"], text)
        if r.rc:
            raise Fail(f"opruimen is niet voor te bereiden op {node.name}: {r.error}")
    r = node.run(["sh", "-c", f"systemctl daemon-reload && systemctl enable --quiet {name}.timer && systemctl restart {name}.timer"])
    if r.rc:
        raise Fail(f"opruimen is niet voor te bereiden op {node.name}: {r.error}")


def sheet_sum(text):
    """What cksum says about this text."""
    r = subprocess.run(["cksum"], input=text.encode(), stdout=subprocess.PIPE, check=True)
    return r.stdout.decode().strip()


def cmd_doors(argv):
    """_doors: started by the timer on a node where a way out is or was."""
    cl = members()
    me = cl.local
    dead = [x for x in door_lines().values() if x["node"] == me.name and door_dead(cl, x)]
    for x in dead:              # this needs no quorum: from here on nothing gets out any more, whatever happens to the card
        ClosedNet(me, name=x["net"]).down()
    if not cl.quorate:
        return 0
    lines = {x["net"] for x in door_lines().values() if x["node"] == me.name}
    if lines and not dead and set(door_nets(me)) <= lines:       # an update is going on
        return 0
    told = []
    settle_doors(cl, lambda s: print(Said(s), flush=True), me.name, told.append)
    for x in told:
        print(Said(T(x)), flush=True)
        with contextlib.suppress(Exception):        # sending may fail, closing goes on
            notify(load_config()["notify"], None, x, "Een VM bleef uit na een stroomstoring")
    with door_lock(cl):         # nothing can be opened now, so a network without a line belongs to nobody
        lines = [x["net"] for x in door_lines().values() if x["node"] == me.name]
        for net in door_nets(me):
            if net not in lines:
                ClosedNet(me, name=net).down()
        if not lines:
            door_watch(me, False)
    return 0


def doors_done(worker):
    """At the end of a run: the timer goes from every node where nothing is open any more."""
    for node in worker.door_nodes.values():
        try:
            with door_lock(worker.cluster):
                if not any(x["node"] == node.name for x in door_lines().values()):
                    door_watch(node, False)
        except (Fail, OSError) as e:        # then the timer finds out by itself
            worker.log(None, f"opruimen op {node.name}: {e}")


def door_nets(node):
    """Networks and gateways of this kind that are on this node, whoever they belong to."""
    r = node.run(["sh", "-c", "ls /sys/class/net /run/netns 2>/dev/null; systemctl list-units --all --plain --no-legend 'nightshift-gateway-door*'; echo eof="], timeout=20)
    if r.rc or "eof=" not in r.out:
        raise Fail(f"niet te zien welke gesloten netwerken er zijn op {node.name}: {r.error}")
    return sorted({m[1] for m in re.finditer(r"(?m)^(?:ns|nightshift-gateway-)(door[1-9]\d?)(?:-gw0?|\.service.*)?$", r.out)})


# -- what is possible, and where the updates come from
def wants_door(worker, job, mode):
    t = job.t
    if t.kind == "host" and not job.proxy and (job.way or way_conf()):       # a node gets its own updates that way too
        return mode in ("check", "update", "repair", "uplook", "upgrade")
    if t.copy or job.proxy or t.kind not in ("lxc", "vm") or not worker.own(t).get("gateway"):
        return False
    return mode in ("check", "update", "repair", "uplook", "upgrade") or mode == "remove" and LEFTOVERS in worker.own(t).get("remove", [])        # removing needs no source, apart from this


def no_door(worker, t, what):
    """Said before anything begins."""
    if t.kind in ("lxc", "vm") and worker.own(t).get("gateway") and worker.mode in ("check", "run", "repair", "upgrade"):
        raise Skip(f"via de host: dat kan niet bij {what}, zet gateway uit voor deze machine")


def door_fits(text):
    """Why this VM cannot get a second card now, or "". Going by its configuration alone."""
    parts = conf_parts(text)
    conf, wait = parts[""], parts.get("PENDING", {})
    hot = conf.get("hotplug", "1")
    hot = {"network", "disk", "usb"} if hot == "1" else set(re.split(r"[,; ]+", hot))
    if "network" not in hot:
        return "bij deze VM staat hotplug voor het netwerk uit in Proxmox, en ervoor herstarten doet Nightshift niet"
    if "cloudinit" in hot and any("cloudinit" in v for v in conf.values()):
        return "bij deze VM staat hotplug voor cloud-init aan in Proxmox, dan ziet de VM een andere cloud-init"
    if left := door_cards(conf):
        return f"er zit nog een tijdelijke netwerkkaart in ({left[0]}), waarschijnlijk uit een backup of een kloon. Haal die in Proxmox weg"
    if any(k.startswith("net") for k in wait) or re.search(r"\bnet\d", wait.get("delete", "")):
        return "er wacht in Proxmox nog een wijziging van het netwerk van deze VM"
    return "" if any(f"net{i}" not in conf for i in range(32)) else "er is geen plaats voor nog een netwerkkaart"


def door_names(worker, job):
    """What this machine may reach: the sources it has itself, and nothing that is not certain."""
    cfg, t = worker.cfg, job.t
    r = t.agent("sources", timeout=90)
    if r.rc or "eof=1" not in r.out.splitlines():
        raise no_answer(Fail(f"niet te zien waar de updates vandaan komen: {r.error}"), r)
    urls = [x[4:] for x in r.out.splitlines() if x.startswith("src=") and not x.startswith("src=cdrom:")]
    if lists := [x for x in urls if x.startswith("mirrors:")]:
        raise Skip(f"via de host: een bron geeft alleen een lijst met servers ({printable(lists[0][8:])[:120]}), zet er in de machine een vast adres in (baseurl)")
    names, wrong = source_names(urls, cfg["gateway_sources"])
    if wrong:
        raise Skip(f"via de host: deze bron is niet openbaar: {', '.join(wrong[:5])}. Mag hij toch, zet hem dan als naam:poort in de instelling gateway_sources")
    if not names:
        raise Skip("via de host: deze machine heeft geen bronnen op internet")
    if "enterprise.proxmox.com" in names:       # without a subscription that becomes this one
        names = sorted({*names, "download.proxmox.com"})
    # Whoever is in charge inside the machine writes its sources, and must not be able to choose the way out
    before = door_agreed(t)
    if before is not None and (new := sorted(set(names) - set(before))):
        raise Skip(f"via de host: nieuwe bron sinds de vorige keer: {', '.join(new[:5])}. Klopt dat, zet updates via de host voor deze machine dan uit en weer aan")
    return names


def door_agreed(g):
    """The sources this machine may use, or None when nothing was agreed yet."""
    x = read_json(DOORS / "sources.json", {}).get(g.key)
    if not isinstance(x, dict):
        return None
    if not same_marks(x.get("marks"), conf_marks(g.conf)):      # then nobody has agreed to anything for this one
        raise Skip("via de host: dit nummer was eerst van een andere machine. Klopt dat, zet updates via de host voor deze machine dan uit en weer aan")
    return x["names"]


def door_known(machines_, more=None):
    """With door_lock, because it is read and written as a whole. Remembers the sources of a machine; those of machines that do not use this any more are forgotten. So turning it off and on again agrees to new ones."""
    old = read_json(DOORS / "sources.json", {})
    new = {**{k: v for k, v in old.items() if (machines_.get(k) or {}).get("gateway")}, **(more or {})}
    if new != old:
        write_atomic(DOORS / "sources.json", json.dumps(new))


def door_forget(machines_, wait=180):
    """After a change of the settings."""
    if (DOORS / "sources.json").exists():
        with door_lock(members(), wait):
            door_known(machines_)


# -- one way out
class BoxGate(ClosedNet):
    """The gateway inside a container. It is the same one, only the way in is another: nothing changes in the container."""
    def __init__(self, node, number, *more, **k):
        super().__init__(node, *more, **k)
        self.number, self.gate, self.port = int(number), "127.0.0.1", 0

    def space_of(self):
        r = self.sh(f"lxc-info -n {self.number} -p -H", timeout=20)
        if r.rc or not r.out.strip().isdigit():
            raise Fail(f"niet te zien waar deze container draait: {r.error}")
        return "-", f"box={r.out.strip()}:{self.number}"

    def up(self):
        space, *more = self.space_of()
        try:
            r = self.sh(self.begin(space, self.gate, 0, *more))
            m = re.search(r"(?m)^port (\d+)$", self.sh(f"cat {self.log}").out)
            if r.rc or not m:
                raise Fail("de doorgang start niet in deze container. Heeft hij een eigen netwerk, en laat zijn firewall verkeer naar zichzelf toe?" if more else f"de doorgang start niet op {self.node.name}")
            self.port = int(m[1])
        except BaseException:
            self.down()
            raise

    def flaw(self, guests=()):
        return "" if self.sh(f"systemctl is-active {self.unit}", timeout=20).out.strip() == "active" else "de doorgang draait niet"


class HostGate(ClosedNet):
    """The gateway for the updates of a node itself. It listens on that node only, so nothing is set up there; for as long as it is there every program on that node can use it."""
    def __init__(self, node, *more, **k):
        super().__init__(node, *more, name="host", **k)
        self.gate, self.port = "127.0.0.1", 0

    up, flaw = BoxGate.up, BoxGate.flaw

    def space_of(self):
        ship(self.node, self.helper)
        self.sh(f"systemctl stop {self.unit} 2>/dev/null; systemctl reset-failed {self.unit} 2>/dev/null; rm -f {self.log}")       # left behind by somebody who is gone: there is one run at a time
        return ("here",)


class Door:
    def __init__(self, worker, job):
        self.w, self.job, self.t, self.cl = worker, job, job.t, worker.cluster
        self.line = self.net = self.keeper = self.way = None
        self.over, self.changed, self.copied, self.names, self.ended = threading.Event(), False, False, [], ""

    def open(self):
        w, job, g = self.w, self.job, self.t
        w.set(job, phase="weg naar buiten openen")
        self.cl.read_members()
        if not self.cl.quorate:
            raise Skip("via de host: het cluster heeft geen quorum")
        self.names = door_names(w, job)
        self.way = job_way(w, job, self.names)
        self.node = self.cl.nodes[g.node.name]
        way = self.way and self.way.line
        if g.kind == "host":
            if not way:
                return ""           # every source is in the own network
            self.line = {"net": "host", "kind": "host"}
            self.node.run(["touch", door_lease("host")], timeout=20)
            self.net = HostGate(self.node, self.names, longest=round(duration(w.cfg["timeout"]) + 1800), lease=f"{door_lease('host')}:{DOOR_LEASE}", way=way)
            self.watch()
            self.net.up()
            return self.net.proxy
        if g.kind == "vm":
            self.calm()
        with door_lock(self.cl):
            if old := door_lines().get(g.id):
                if not door_dead(self.cl, old):
                    raise Skip("via de host: er staat voor deze machine nog een weg naar buiten open")
                if why := settle_door(self.cl, old, tell=lambda s: w.warn(job, s)) or (clear_inside(self.cl, old) if g.kind == "vm" else ""):
                    raise Skip(f"via de host: de vorige keer is nog niet opgeruimd: {why}")
            used = {x["net"] for x in door_lines().values()} | set(door_nets(self.node))
            net = next((f"door{i}" for i in range(1, DOOR_MOST + 1) if f"door{i}" not in used), None)
            if not net:
                raise Skip("via de host: er staan al te veel wegen naar buiten open")
            begin = subprocess.run(["sh", "-c", f"echo {process_begin(os.getpid())}"], stdout=subprocess.PIPE, text=True).stdout.strip()
            line = {"id": g.id, "kind": g.kind, "node": self.node.name, "net": net, "mark": secrets.token_hex(16), "at": time.time(), "by": [self.cl.local.name, os.getpid(), begin]}
            if g.kind == "vm":
                conf = parse_conf(door_conf(g.id)[1])[0]
                line.update(card=next(f"net{i}" for i in range(32) if f"net{i}" not in conf), mac=":".join([DOOR_MAC, *(f"{secrets.randbelow(256):02X}" for _ in range(3))]))
            r = self.node.run(["touch", door_lease(net)], timeout=20)       # the sign of life first: a line without one is taken away
            if r.rc:
                raise Fail(f"{self.node.name} geeft geen antwoord: {r.error}")
            write_atomic(DOORS / f"{g.id}.json", json.dumps(line))
            self.line = line
            w.door_nodes[self.node.name] = self.node
            door_watch(self.node, True)
        more = {"longest": round(duration(w.cfg["timeout"]) + 1800), "name": net, "lease": f"{door_lease(net)}:{DOOR_LEASE}", "way": way}
        self.net = BoxGate(self.node, g.id, self.names, **more) if g.kind == "lxc" else ClosedNet(self.node, self.names, **more)
        self.watch()
        self.net.up()
        if g.kind == "vm":
            self.plug()
        with door_lock(self.cl):
            door_known(w.cfg["machines"], {g.key: {"names": self.names, "marks": sorted(conf_marks(g.conf))}})
        w.log(job, f"via de host, alleen naar: {', '.join(self.names)}")
        return self.net.proxy

    def watch(self):
        self.keeper = threading.Thread(target=self.keep, daemon=True)
        self.keeper.start()

    def calm(self):
        """Waits until no backup is busy that would take the temporary card along, and looks whether a card can be added at all."""
        w, g, end = self.w, self.t, time.time() + duration(self.w.cfg["lock_wait"])
        while True:
            w.still(self.job)
            w.follow(self.job)
            at = door_conf(g.id)
            if not at:
                raise Skip("guest bestaat niet meer")
            if why := door_fits(at[1]):
                raise Skip(f"via de host: {why}")
            busy = g.conf.get("lock") or ("backup" if any(x.get("id") in (None, "", g.key) for x in busy_tasks(g.node, "--typefilter", "vzdump")) else "")
            if not busy:
                break
            self.job.seen = time.monotonic()
            w.set(self.job, phase=f"wacht op {busy}")
            if time.time() > end or w.stop_reason:
                raise Skip(f"via de host: er loopt een backup op {g.node.name}, die zou de tijdelijke netwerkkaart meenemen" if busy == "backup" else f"via de host: vergrendeld door Proxmox ({busy})")
            time.sleep(max(POLL, 1) * 3)
        soon = time.time() + 600
        for x in self.cl.local.api("/cluster/backup"):
            mine = g.key in str(x["vmid"]).split(",") if x.get("vmid") else bool(x.get("pool")) or g.key not in str(x.get("exclude") or "").split(",")
            if mine and str(x.get("enabled", 1)) != "0" and x.get("node") in (None, "", g.node.name) and 0 < int(x.get("next-run") or 0) < soon:
                raise Skip("via de host: binnen tien minuten begint een backup, die zou de tijdelijke netwerkkaart meenemen")

    def inside(self, what, wait=120):
        """Asks the VM. While a card is being added even the guest agent can be silent for a while, and every question may be asked twice."""
        x, n, end = self.line, self.net, time.time() + wait * self.t.pace * min(1, POLL)
        while True:
            r = self.t.agent("door", what, x["mac"], n.place, n.gate, str(n.port), timeout=60)
            d = dict(y.split("=", 1) for y in r.out.splitlines() if "=" in y)
            if d.get("no") in DOOR_NO or r.rc == 0 and d.get("ok") == "1":
                return d
            if time.time() > end:
                raise Fail(f"de VM geeft geen antwoord: {r.error}")
            self.w.still(self.job)
            time.sleep(3 * min(1, POLL))

    def plug(self):
        """The card: on its closed network, marked to go at the next start before it does anything, and only good when nothing else in the VM changed."""
        g, x = self.t, self.line
        self.job.patience = max(self.job.patience, 900 * g.pace)
        was = self.inside("before")
        if was.get("no"):
            raise Skip(f"via de host: {DOOR_NO[was['no']]}")
        name, text = door_conf(g.id)
        conf = conf_parts(text)[""]
        if name != x["node"] or x["card"] in conf or conf.get("lock") or door_fits(text):
            raise Skip("via de host: de VM veranderde net in Proxmox")
        self.before = conf
        kind = next((m[1] for k, v in sorted(conf.items()) if re.fullmatch(r"net\d+", k) and (m := re.match(r"(virtio|e1000e?|vmxnet3|rtl8139)=", v))), "virtio")
        r = self.node.run(["qm", "set", g.key, f"--{x['card']}", f"{kind}={x['mac']},bridge={self.net.bridge}", "--digest", conf_digest(text)], timeout=90 * g.pace)
        if r.rc:
            raise Skip(f"via de host: de tijdelijke netwerkkaart kan er niet in: {r.error}")
        self.pledge()
        if why := self.net.flaw({f"tap{g.id}i{x['card'][3:]}"}):
            raise Fail(f"het netwerk is niet zeker gesloten: {why}")
        end, good = time.time() + 60 * g.pace * min(1, POLL), 0
        while good < 2:         # twice, because whatever wants to have a say in the network needs a moment
            time.sleep(3 * min(1, POLL))
            now = self.inside("in")
            if now.get("no") == "card" or now.get("reach") == "0":
                if time.time() > end:
                    raise Skip(f"via de host: {DOOR_NO['card' if now.get('no') else 'reach']}")
                good = 0
                continue
            if now.get("no"):
                raise Skip(f"via de host: {DOOR_NO[now['no']]}")
            if now.get("state") != was.get("state"):
                raise Skip("via de host: door de tijdelijke netwerkkaart veranderde het netwerk van de VM")
            good += 1

    def pledge(self):
        """Marks the card in Proxmox as to be removed at the next start. Otherwise a VM whose host loses its power would not start: a card without its network stops it.
        Proxmox has no command for this, only its own library; when that does not do it, the card goes."""
        x = self.line
        r = self.node.run(["perl", "-e", ('use strict; use PVE::Cluster; use PVE::QemuConfig; my ($id, $card, $mac, $bridge) = @ARGV; PVE::Cluster::cfs_update();'
                           'PVE::QemuConfig->lock_config($id, sub { my $c = PVE::QemuConfig->load_config($id); my $v = $c->{$card} // ""; die "changed\\n" if $v !~ /=\\Q$mac\\E(,|$)/i || $v !~ /,bridge=\\Q$bridge\\E(,|$)/;'
                           'PVE::QemuConfig->add_to_pending_delete($c, $card); PVE::QemuConfig->write_config($id, $c); });'), str(x["id"]), x["card"], x["mac"], self.net.bridge], timeout=60)
        parts = conf_parts((door_conf(x["id"]) or ("", ""))[1])
        if r.rc or x["card"] not in re.split(r"[,; ]+", parts.get("PENDING", {}).get("delete", "")) or not is_card(parts[""].get(x["card"], ""), x["mac"], x["net"]):
            raise Skip(f"via de host: Proxmox onthoudt niet dat de tijdelijke netwerkkaart weg moet: {r.error if r.rc else '-'}")

    def keep(self):
        """The sign of life, and an eye on the network for as long as it is open."""
        last, bad, off = 0.0, 0, 0
        while not self.over.wait(5 * min(1, POLL)):
            with contextlib.suppress(Exception):
                off = off + 1 if self.way and way_off() else 0
                if off > 1 and not self.ended:          # somebody turned it off here, or ended the connection
                    self.ended = "hier uitgezet"
                    self.net.stop()
                if self.t.kind == "vm" and (at := door_conf(self.line["id"])) and (c := conf_parts(at[1])[""]).get("lock") == "backup" and self.line["card"] in c:
                    self.copied = True
                if time.monotonic() - last < 20 * min(1, POLL):
                    continue
                self.node.run(["sh", "-c", '[ ! -e "$1" ] || touch "$1"', "sh", door_lease(self.line["net"])], timeout=20)      # taken away by somebody else is taken away
                last = time.monotonic()
                if self.changed and self.t.kind == "vm":
                    why = self.net.flaw({f"tap{self.t.id}i{self.line['card'][3:]}"})
                    bad = bad + 1 if why else 0
                    if why and (bad > 1 or why != "de node geeft geen antwoord") and not self.over.is_set():
                        self.net.cut()
                        self.w.warn(self.job, f"via de host: het netwerk was niet zeker meer gesloten, daarom dichtgezet: {why}")
                        self.changed = False

    def close(self):
        """Whatever happens here, the result of the update stays what it is."""
        self.over.set()
        if self.keeper:
            self.keeper.join(60)
        if not self.line:
            return
        w, job, x = self.w, self.job, self.line
        try:
            if self.net:
                self.tell()
            if x["kind"] == "host":
                why = self.net and self.net.down()
                self.node.run(["rm", "-f", door_lease("host")], timeout=20)
                if why:
                    w.log(job, f"de doorgang op {self.node.name} is niet helemaal weg: {why}")
                return
            if x["kind"] == "vm" and self.net:
                job.patience = max(job.patience, 900 * self.t.pace)
                with contextlib.suppress(Fail, Skip):
                    self.inside("out", 0)
            if self.net:
                self.net.down()         # before the lock: without quorum nobody gets that, and the way out has to go all the same
            with door_lock(self.cl):
                why = settle_door(self.cl, x, False)
            if x["kind"] == "vm" and not why:
                why = clear_inside(self.cl, x, 60)
            if not why:
                with door_lock(self.cl):
                    forget_door(x)
            if why:
                w.warn(job, f"via de host: de weg naar buiten is dicht, maar nog niet alles is weg: {why}. Dat wordt vanzelf opnieuw geprobeerd")
            elif x["kind"] == "vm":
                self.traces()
        except Exception as e:
            w.log(job, traceback.format_exc())
            w.warn(job, f"via de host: opruimen lukte nu niet: {e}. Dat wordt vanzelf opnieuw geprobeerd")

    def tell(self):
        if self.way and not self.ended and (why := self.net.why()):
            self.ended = WAY_WHY.get(why, "")
        try:
            passed, refused, lost = self.net.asked()
        except Fail as e:
            self.w.log(self.job, str(e))
            return
        came = self.net.came() or {}
        if passed:
            self.w.log(self.job, f"via de host doorgelaten: {', '.join(f'{k} ({came.get(k, 0) / 1e6:.1f} MB)' for k in sorted(passed))}")
        if refused := {k: v for k, v in refused.items() if k != "-"}:
            self.w.log(self.job, f"via de host geweigerd: {', '.join(f'{k} ({v})' for k, v in sorted(refused.items()))}")
        if lost := sorted(lost - passed - {"-"}):
            self.w.log(self.job, f"via de host geen antwoord van: {', '.join(lost)}")
        self.refused = sorted(refused)

    def traces(self):
        """What somebody else made in the meantime can hold the temporary card."""
        at = door_conf(self.line["id"])
        parts = conf_parts(at[1]) if at else {"": {}}
        snaps = [k for k, v in parts.items() if k and not k.startswith(("PENDING", "special:")) and any(is_card(y, self.line["mac"], self.line["net"]) for y in v.values())]
        if snaps:
            self.w.warn(self.job, f"via de host: in snapshot {snaps[0]} van zojuist zit de tijdelijke netwerkkaart {self.line['card']}, haal die weg als je daarnaar teruggaat")
        if self.copied:
            self.w.warn(self.job, f"via de host: tijdens het bijwerken begon een backup, daar kan de tijdelijke netwerkkaart {self.line['card']} in zitten")
        now, was = parts[""], getattr(self, "before", None)
        if was is not None and (odd := sorted(k for k in {*now, *was} if now.get(k) != was.get(k) and k not in ("lock", "digest"))):
            self.w.log(self.job, f"in Proxmox is intussen iets anders veranderd aan deze VM: {', '.join(odd)}")


def through_host(worker, job, mode):
    """One task of the agent, with a way out for just as long as it takes."""
    left = {**worker.cfg, **worker.cfg["machines"].get(job.t.key, {}), **worker.cfg.get("forced", {})}.get("extras", [])
    door, d = Door(worker, job), {}
    try:
        wrong = (Fail, Usage, OSError, ValueError, subprocess.SubprocessError)
        if job.t.kind == "host":
            wrong += (Skip,)
        try:
            job.proxy = door.open()
        except wrong as e:
            if getattr(e, "again", False):
                raise
            if job.t.kind == "host":        # nothing goes through another host there
                raise Skip(str(e) if str(e).startswith("via het centraal overzicht") else f"via het centraal overzicht: {str(e).removeprefix('via de host: ')}") from None
            raise Skip(f"via de host: {e}") from None        # nothing has changed yet, so nothing went wrong with the machine either
        if left and job.t.kind != "host":
            worker.warn(job, f"gaat niet via de host: {', '.join(left)}")
        door.changed = job.by_host = bool(job.proxy)
        d = worker.agent_follow(job, mode)
        return d
    finally:
        job.proxy = ""
        door.close()
        if d.get("result") not in ("ok", "uptodate"):
            if door.ended:
                worker.warn(job, f"de weg via het centraal overzicht hield op: {door.ended}")
            if d and door.ended:
                d["msg"] = f"{d.get('msg') or 'ophalen mislukt'}: via het centraal overzicht, {door.ended}"
        if d.get("result") not in ("ok", "uptodate") and getattr(door, "refused", None):
            worker.warn(job, f"via de host niet doorgelaten: {', '.join(door.refused[:5])}")


# -- the command
def door_set(key, on):
    """Turns this on or off for one machine, in the settings of the cluster."""
    def change(now):
        all_ = now.get("machines") or {}
        return {"machines": {**all_, key: {**{k: v for k, v in (all_.get(key) or {}).items() if k != "gateway"}, **({"gateway": True} if on else {})}}}
    door_forget(settings_write(change)[1].get("machines") or {})


def cmd_through_host(argv):
    p = parser("gateway")
    p.add_argument("machine", nargs="?")
    p.add_argument("what", nargs="?", choices=("on", "off"))
    a = p.parse_args(argv)
    cfg = load_config()
    cl = Cluster(cfg)
    mine = lambda g: bool((cfg["machines"].get(g.key) or {}).get("gateway"))
    if not a.machine:
        known, open_ = read_json(DOORS / "sources.json", {}), door_lines()
        rows = [g for g in cl.guests if mine(g)]
        for g in rows:
            print(Said(f"  {g.id or '-':<6} {cut(g.name, 24)} ") + ("nu open, " if g.id in open_ else "") + Said(", ".join(x["names"] if isinstance(x := known.get(g.key), dict) else []) or T("nog niet gebruikt")))
        if not rows:
            print("Geen enkele machine krijgt zijn updates via de host. Aanzetten: nightshift gateway ID on")
        return 0
    found = cl.select([a.machine], [])
    if len(found) != 1:
        raise Usage("geef één machine, op nummer of naam")
    g = found[0]
    if a.what and a.what != ("on" if mine(g) else "off"):
        if a.what == "on":
            if g.kind not in ("lxc", "vm") or g.os == "windows":
                raise Usage("dat kan alleen bij een Linux-machine van Proxmox")
            if g.kind == "vm" and (why := door_fits(door_conf(g.id)[1])):
                raise Usage(why)
        door_set(g.key, a.what == "on")
        log_line(f"{g.name}: updates via de host {'aan' if a.what == 'on' else 'uit'}")
    on = a.what == "on" if a.what else mine(g)
    print(f"{g.name} krijgt zijn updates via de host." if on else f"{g.name} krijgt zijn updates zelf van internet.")
    if on:
        print("Alleen de pakketten van het systeem. Docker, Snap, Flatpak en apps gaan zo niet mee.")
    return 0
