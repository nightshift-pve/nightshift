# ------------------------------------------------------------------ cluster
def printable(text):
    """Text from a guest: no control characters, those could take over root's screen."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)


USAGE = re.compile(r"\s*(USAGE: |(qm|pct|pvesh|pvesm|pveum|vzdump|ha-manager|pvecm|pvenode)\b.*(<[\w-]+>|OPTIONS\]))")
PARAMS = re.compile(r"(\d{3} )?Parameter verification failed\.\s*$")


class Result:
    def __init__(self, rc, out="", err=""):
        self.rc, self.out, self.err = rc, out, err

    @property
    def error(self):
        text = self.err.strip() or self.out.strip()
        if "<Objs " in text:        # Windows PowerShell packs its errors like this
            text = html.unescape("".join(re.findall(r'<S S="Error">(.*?)</S>', text, re.S))).replace("_x000D__x000A_", "\n") or text
        lines = [x for x in text.splitlines() if x.strip()]
        if any("+ FullyQualifiedErrorId" in x for x in lines):       # and says first what is wrong, then where
            end = next(i for i, x in enumerate(lines) if re.match(r"\s*\+ |.*:\d+ \S+:\d+$", x))
            lines = [" ".join(x.strip() for x in lines[:end])] if end else lines
        # Proxmox says what is wrong, and prints how to use the command after it
        said = lines[:next((i for i in range(len(lines), 0, -1) if not USAGE.match(lines[i - 1])), 0)]
        if said and len(said) < len(lines):
            at = next((i for i in range(len(said) - 1, -1, -1) if PARAMS.match(said[i])), None)       # one line for every option that is wrong
            lines = ["; ".join(x.strip() for x in said[at + 1:])] if at is not None and at + 1 < len(said) else said
        if not lines:
            return f"foutcode {self.rc}"
        # The command that starts a VM is thousands of characters, and why it failed stands behind it
        last = re.sub(r"command '.*' failed: ", "", lines[-1]) if "command '/usr/bin/kvm " in lines[-1] or len(lines[-1]) > 300 else lines[-1]
        return printable(last)[:300]


GUEST_MOST, HOST_MOST = 16 << 20, 256 << 20       # bytes one command may answer with


class Flood(Exception):
    pass


def answer(argv, data, err, timeout, env, most):
    """Runs a command and keeps what it says, up to a limit: whoever is in charge in a guest decides what comes back, and would otherwise fill the memory of the host."""
    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL if data is None else subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=env)
    end, out, left = time.monotonic() + timeout, bytearray(), memoryview((data or "").encode(err.encoding, "replace"))
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout, selectors.EVENT_READ)
            if data is not None:
                sel.register(p.stdin, selectors.EVENT_WRITE)
            while sel.get_map() or p.poll() is None:
                wait = end - time.monotonic()
                if wait <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                if not sel.get_map():
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        p.wait(min(wait, 0.1))
                for key, _ in sel.select(min(wait, 0.1)) if sel.get_map() else ():       # errors go to a file, and that can only be looked at now and then
                    if key.fileobj is p.stdout:
                        more = os.read(key.fd, 65536)
                        out += more
                    else:
                        try:
                            left = left[os.write(key.fd, left[:select.PIPE_BUF]):]       # no more than fits for certain, otherwise this waits
                        except BrokenPipeError:
                            left = b""
                        more = left
                    if not more:
                        sel.unregister(key.fileobj)
                        key.fileobj.close()
                if len(out) + os.fstat(err.fileno()).st_size > most:
                    raise Flood
    except BaseException:
        p.kill()
        raise
    finally:
        for f in (p.stdin, p.stdout):
            if f:
                with contextlib.suppress(OSError):
                    f.close()
        p.wait()
    return p.returncode, out.decode(err.encoding, "replace").replace("\r\n", "\n").replace("\r", "\n")


class Node:
    def __init__(self, name, ip=None, local=False, online=True):
        self.name, self.ip, self.local, self.online = name, ip, local, online
        self.inner = None

    def argv(self, argv):
        if self.local:
            return list(argv)
        opts = ["-e", "none", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4",
                "-o", "ControlMaster=auto", "-o", "ControlPersist=60",
                "-o", f"ControlPath={RUNDIR}/ssh-%C", "-o", f"HostKeyAlias={self.name}"]
        known = ETC_PVE / "nodes" / self.name / "ssh_known_hosts"
        if known.exists():
            opts += ["-o", f"UserKnownHostsFile={known}", "-o", "GlobalKnownHostsFile=none"]
        remote = shlex.join(["env", "LC_ALL=C", f"PATH={STDPATH}", *argv])
        return ["ssh", *opts, f"root@{self.ip or self.name}", remote]

    def run(self, argv, data=None, timeout=60, on_line=None):
        if on_line:     # merge stderr on the far side already
            argv = ["sh", "-c", 'exec "$@" 2>&1', "sh", *argv]
        most = GUEST_MOST if argv[0] == "ssh" or list(argv[:2]) == ["pct", "exec"] else HOST_MOST
        argv = self.argv(argv)
        env = dict(os.environ, LC_ALL="C")
        env["PATH"] = env.get("PATH", "") + ":" + STDPATH
        # stderr to a file: older SSH versions keep a pipe open for as long as the connection lives
        try:
            with tempfile.TemporaryFile("w+", errors="replace") as err:
                if on_line:
                    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=err, env=env, text=True, errors="replace")
                    killer = threading.Timer(timeout, p.kill)
                    killer.start()
                    out = []
                    for line in p.stdout:
                        out.append(line)
                        on_line(line.rstrip())
                    rc = p.wait()
                    killer.cancel()
                    out, limit = "".join(out[-50:]), 2000
                else:
                    (rc, out), limit = answer(argv, data, err, timeout, env, most), 100000
                err.seek(0)
                return Result(rc, out, err.read(limit))
        except subprocess.TimeoutExpired:
            return Result(124, "", f"geen antwoord binnen {timeout} seconden")
        except Flood:
            return Result(1, "", f"meer dan {most >> 20} MB als antwoord, afgebroken")
        except OSError as e:
            return Result(127, "", str(e))

    @property
    def virtual(self):
        """Is this node a virtual machine itself? Asked once. When it cannot be seen: no."""
        if self.inner is None and (r := self.run(["grep", "-qw", "hypervisor", CPUINFO], timeout=20)).rc in (0, 1):
            self.inner = r.rc == 0
        return bool(self.inner)

    def guest_exec(self, key, argv, data=None, timeout=60):
        """A command in a VM, through the guest agent."""
        r = self.run(["qm", "guest", "exec", key, "--timeout", str(int(timeout)), *(["--pass-stdin", "1"] if data is not None else []), "--", *argv], data, timeout + 20)
        if r.rc != 0:       # Proxmox got no answer. Its own code can be anything then, and says nothing about the command
            return Result(124 if r.rc == 124 else 255, r.out, r.err)
        try:
            d = json.loads(r.out)
        except ValueError:
            return Result(1, "", "onleesbaar antwoord van de guest agent")
        if not d.get("exited"):
            return Result(124, "", "commando in de guest duurt te lang")
        return Result(int(d.get("exitcode", 1)), d.get("out-data", ""), d.get("err-data", ""))

    def api(self, path, *args, timeout=120):
        r = self.run(["pvesh", "get", path, *args, "--output-format", "json"], timeout=timeout)
        if r.rc != 0:
            raise Fail(f"{path}: {r.error}")
        try:
            return json.loads(r.out)
        except ValueError:
            raise Fail(f"{path}: onleesbaar antwoord van pvesh")


def iso_choice(g, name, build):
    """Windows ISOs in the storage that may belong to this Windows, best first. The name is only a
    hint: the agent checks inside Windows whether the version really matches."""
    m = re.search(r"Windows (?:Server )?(20\d\d|1[01]|8(?:\.1)?)(?:.*?\b(R2)\b)?", name)
    year, r2 = (m[1], bool(m[2])) if m else ("", False)
    server, rank = "Server" in name, []
    build = build if re.fullmatch(r"\d{4,6}", build, re.A) else ""       # the machine says this itself, and below it is part of a pattern
    for s in g.node.api(f"/nodes/{g.node.name}/storage", "--enabled", "1", "--content", "iso"):
        if not s.get("active") or "iso" not in s.get("content", "iso"):
            continue
        try:
            rows = g.node.api(f"/nodes/{g.node.name}/storage/{s['storage']}/content", "--content", "iso", timeout=300)
        except Fail:
            continue
        for x in rows:
            vol = x.get("volid", "")
            low = vol.rsplit("/", 1)[-1].lower()
            if not low.endswith(".iso") or "virtio" in low or not re.search(r"win|server|srv|sw_dvd|x64fre|\d{5}\.", low):
                continue
            years = re.findall(r"(?<!\d)20(?:08|12|16|19|22|25)(?!\d)", low)
            if build and re.search(rf"(?<!\d){build}(?!\d)", low):
                score = 0
            elif server and year in years:
                score = 1 if r2 == bool(re.search(r"r2(?![0-9])", low)) else 3
            elif not server and year and re.search(rf"win\w*[ ._-]*{re.escape(year)}(?!\d)", low):
                score = 1
            elif not years and server == bool(re.search(r"server|srv", low)):
                score = 2
            else:
                continue
            rank.append((score, vol))
    return [v for _, v in sorted(set(rank))][:4]


AGENT_LINUX = "apt install -y qemu-guest-agent && systemctl start qemu-guest-agent"
AGENT_WINDOWS = "guest-agent\\qemu-ga-x86_64.msi"
AGENT_INSTALL = """set -e
if command -v apk >/dev/null; then apk add qemu-guest-agent; rc-update add qemu-guest-agent default; rc-service qemu-guest-agent start || true
elif command -v apt-get >/dev/null; then export DEBIAN_FRONTEND=noninteractive
  apt-get install -y -o DPkg::Lock::Timeout=120 qemu-guest-agent || { apt-get update; apt-get install -y -o DPkg::Lock::Timeout=120 qemu-guest-agent; }
elif command -v dnf >/dev/null; then dnf install -y qemu-guest-agent
elif command -v zypper >/dev/null; then zypper -n install qemu-guest-agent
elif command -v pacman >/dev/null; then pacman -S --noconfirm --needed qemu-guest-agent
else echo "geen bekend pakketbeheer" >&2; exit 1; fi
if command -v systemctl >/dev/null; then systemctl enable qemu-guest-agent || true; systemctl start --no-block qemu-guest-agent || true; fi
"""


def virtio_iso(node):
    """The newest virtio-win ISO in the storage of this node."""
    found = []
    for s in node.api(f"/nodes/{node.name}/storage", "--enabled", "1", "--content", "iso"):
        if s.get("active") and "iso" in s.get("content", "iso"):
            try:
                found += [x["volid"] for x in node.api(f"/nodes/{node.name}/storage/{s['storage']}/content", "--content", "iso", timeout=100)
                          if re.search(r"/virtio-win[^/]*\.iso$", x.get("volid", ""), re.I)]
            except Fail:
                continue
    return max(found, key=lambda v: [int(n) for n in re.findall(r"\d+", v.rsplit("/", 1)[-1])], default=None)


def cd_slot(g):
    """A CD drive of this VM, preferably an empty one: (name, what is in it)."""
    slots = [(k, v) for k, v in g.conf.items() if re.fullmatch(r"(ide|sata|scsi)\d+", k) and "media=cdrom" in v and "cloudinit" not in v]
    return min(slots, key=lambda x: not x[1].startswith("none"), default=None)


def agent_plan(g):
    """What it takes to get the guest agent of a VM working, or None if it already works."""
    on, live = g.agent_on, g.status == "running"
    if on and live and g.node.run(["qm", "guest", "cmd", g.key, "ping"], timeout=15).rc == 0:
        return None
    d = {"zelf": True, "uit": live and not on, "iso": "", "cmd": "", "how": "", "set": not on}
    if not on:      # already set, but the VM has not been off since?
        m = re.search(r"(?m)^new agent: (.*)", g.node.run(["qm", "pending", g.key], timeout=30).out)
        d["set"] = not (m and re.search(r"(^|,)(1|enabled=1)(,|$)", m[1]))
    if g.ssh and g.os != "windows":
        return {**d, "how": "ssh", "wat": "Wordt via SSH geïnstalleerd en aangezet"}
    if not on and not d["set"]:
        return {**d, "wat": "Staat al aan in Proxmox, maar werkt pas als de machine uit en weer aan is geweest"}
    if g.os == "windows":
        d["zelf"], slot = False, cd_slot(g)
        iso = virtio_iso(g.node) if slot else None
        if iso:
            return {**d, "iso": iso, "how": "iso", "cmd": AGENT_WINDOWS,
                    "wat": "Nightshift legt de virtio-cd in het cd-station. Open daarna in Windows op die cd dit bestand"}
        return {**d, "set": False, "uit": False, "wat": "Geen virtio-win-ISO gevonden in de opslag, zet die eerst bij de ISO-bestanden in Proxmox" if slot
                else "Deze VM heeft geen cd-station voor de virtio-win-ISO, voeg er een toe"}
    if on:
        return {**d, "zelf": False, "cmd": AGENT_LINUX, "wat": "Staat aan in Proxmox, maar het programma ontbreekt of staat stil. Geef dit in de machine"}
    return {**d, "cmd": AGENT_LINUX, "wat": "De optie in Proxmox gaat aan. Zit het programma nog niet in de machine, geef dan daar eerst dit"}


def lent_cds():
    try:
        return {k: v for k, v in json.loads((LOGDIR / "virtio-cd.json").read_text()).items() if isinstance(v, list) and len(v) == 3}
    except (OSError, ValueError, AttributeError):
        return {}


def noted(name):
    """A small file in which something is remembered between runs."""
    try:
        d = json.loads((LOGDIR / name).read_text())
        return {k: v for k, v in d.items() if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


DOMAIN = "domein.json"         # {number: {"ost": type in Proxmox, "dc": 0 when it is none}}: domain controllers, as a check saw


def going_back(key, ost, gen):
    """What to know before a domain controller goes back to a snapshot or a backup, or "". Windows sees by the vmgenid that this happened, and then asks the
    other domain controllers for what it missed. Without it they no longer agree with each other, and nobody is told. Samba never sees it."""
    seen, off, windows = noted(DOMAIN).get(key, {}), gen in ("", "0"), ost.startswith("w")
    if seen.get("ost") != ost:        # not looked at from this host, or another type now: it may be another machine
        return "Op deze host is nog niet gezien of dit een domeinserver is, en vmgenid staat uit in Proxmox. Is hij dat, en is er nog een, zet deze dan niet terug, want ze raken ongemerkt uit elkaar." if windows and off else ""
    if seen.get("dc") == 0:
        return ""
    if not windows:
        return "Dit is een domeinserver met Samba, en die merkt niet dat hij is teruggezet. Is er nog een domeinserver, zet deze dan niet terug, want ze raken ongemerkt uit elkaar."
    if off:
        return "Dit is een domeinserver, en vmgenid staat uit in Proxmox: Windows merkt dan niet dat hij is teruggezet. Is er nog een domeinserver, zet deze dan niet terug, want ze raken ongemerkt uit elkaar."
    return "Dit is een domeinserver. Is het de enige, dan zijn nieuwe accounts en wachtwoorden van daarna weg, kunnen computers hun band met het domein verliezen en moet je SYSVOL misschien zelf weer op gang brengen. Is er nog een, dan haalt hij alles daar weer op: zet ze daarom nooit tegelijk terug."


def keep_gen(g, had):
    """The configuration goes back too. If vmgenid was only switched on later, it is off again now, and then a domain controller would not notice a thing."""
    if had in ("", "0") or not g.reload() or g.conf.get("vmgenid", "0") != "0" or not going_back(g.key, g.conf.get("ostype", ""), ""):
        return
    r = g.node.run(["qm", "set", g.key, "--vmgenid", "1"], timeout=120)        # 1: Proxmox makes a new one
    if r.rc:
        raise Fail(f"teruggezet, maar nog niet gestart: vmgenid is weer uit en niet aan te zetten, en zonder merkt een domeinserver niet dat hij is teruggezet: {r.error}")


ORIGIN = "backup-van.json"      # {backup: the lines of its configuration that tell whose it is}


def app_notes():
    """{number: {app: {"v": version, "t": time, "why": what went wrong}}}"""
    return noted("apps.json")


def lent_power():
    """{number: {"memory": what it was, "cores": what it was}}: containers that have more for as long as an app is built."""
    return noted("geleend.json")


def parse_conf(text):
    """Guest config: (current settings, snapshot names)."""
    conf, snaps, main = {}, [], True
    for line in text.splitlines():
        line = line.strip()
        m = re.fullmatch(r"\[(.+)\]", line)
        if m:
            main = False
            if not m[1].startswith(("PENDING", "special:")):
                snaps.append(m[1])
        elif main and ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            conf[k.strip()] = v.strip()
    return conf, snaps


def conf_marks(conf):
    """What tells this machine from another one with the same number: the addresses of its cards and its uuid. The temporary card of doors.py is not its own."""
    text = " ".join(v for k, v in conf.items() if re.fullmatch(r"net\d+|smbios1", k) and ",bridge=nsdoor" not in v).lower()
    return set(re.findall(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b|uuid=[0-9a-f-]{36}", text))


def marks_now(keys):
    """{number: conf_marks} of the machines that are there now."""
    out = {}
    for f in (ETC_PVE / "nodes").glob("*/*/*.conf"):
        if f.stem in keys and f.parent.name in ("lxc", "qemu-server"):
            with contextlib.suppress(OSError):
                out[f.stem] = conf_marks(parse_conf(f.read_text(errors="replace"))[0])
    return out


def snap_times(text):
    """{snapshot: when}, including snapshots someone made by hand; not half-finished or temporary ones (from vzdump)."""
    out, name, half = {}, None, set()
    for line in text.splitlines():
        line = line.strip()
        if m := re.fullmatch(r"\[(.+)\]", line):
            name = None if m[1].startswith(("PENDING", "special:")) or m[1] == "vzdump" else m[1]
        elif name and (m := re.fullmatch(r"snaptime:\s*(\d{1,12})", line)):
            out[name] = int(m[1])
        elif name and line.startswith("snapstate:"):
            half.add(name)
    return {k: t for k, t in out.items() if k not in half}


def vm_pace(node, conf):
    """How many times as long everything about this VM may take. Without hardware help it is about ten times as slow, and on a node that is a virtual machine itself
    that help is worth little."""
    return 4 if conf.get("kvm") == "0" or node.virtual else 1


class Target:
    """Something the agent can run on: a guest or a host."""
    node = None
    ha = None           # HomeAssistant, if that runs on it
    win = False         # True as soon as it is certain that Windows runs on it
    win_file = ""
    fw = False          # pfSense or OPNsense: never without a safety net
    copy = False        # made to rehearse on, see rehearse.py
    pace = 1            # how many times as long everything may take here, see vm_pace
    door = None         # which version of the restricted account we came in through, see external.py

    def agent(self, *args, timeout=None, data=None):
        if self.ha:         # no agent runs there
            return self.ha.health() if args[0] == "health" else self.exec(["cat", "/proc/sys/kernel/random/boot_id"], timeout=timeout or 60)
        if self.win:
            argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", self.win_file, *args]
            return self.exec(argv, timeout=timeout or 120)
        return self.exec(["sh", AGENT, *args], data, timeout or 60)

    def restart(self):
        return self.exec(["sh", "-c", "(sleep 2; systemctl reboot || { [ \"$(uname)\" = FreeBSD ] && shutdown -r now; } || reboot) >/dev/null 2>&1 </dev/null &"])

    def install_agent(self):
        if not self.win:
            r = self.exec(["sh", "-c", f"mkdir -p /var/lib/pve-update && cat > {AGENT}.new && mv -f {AGENT}.new {AGENT}"], agent_source())
            if r.rc != 0:
                self.exec_blocked(r)
                if self.kind == "vm" and not self.ssh and "Permission denied" in r.err + r.out:       # it is root there, so this is a rule of SELinux: Rocky and its relatives have it on
                    raise Skip("SELinux in deze VM houdt de guest agent tegen (virt_qemu_ga_t); sta het daar toe, of zet een adres onder [ssh] in de instellingen")
                raise no_answer(Fail(f"kan geen commando's uitvoeren: {r.error}"), r)
            return
        text = AGENT_PS1.strip("\n")
        code = base64.b64encode(WIN_UPLOAD.encode("utf-16-le")).decode()
        r = self.exec(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                       "-EncodedCommand", code], text + "\n", timeout=120)
        d, _ = Worker.parse(r.out)
        if r.rc != 0 or "path" not in d:
            self.exec_blocked(r)
            raise no_answer(Fail(f"kan geen PowerShell uitvoeren: {r.error}"), r)
        if d.get("size") != str(len(text)):
            raise Fail(f"agent kwam onvolledig aan in Windows ({d.get('size')} van {len(text)} tekens)")
        self.win_file = d["path"]

    @staticmethod
    def exec_blocked(r):
        """The administrator or distribution turned this off in the VM: report it, do not work around it."""
        if re.search(r"guest-exec\S* has been disabled", r.err + r.out):
            raise Skip("de guest agent in deze VM staat geen commando's toe (guest-exec is uitgezet); "
                       "sta het daar toe, of zet voor een Linux-VM een adres onder [ssh] in de instellingen")

    def exec(self, argv, data=None, timeout=60):
        raise NotImplementedError


class Host(Target):
    kind, os, tags, template, status = "host", "linux", [], False, "running"

    def __init__(self, node):
        self.node, self.name, self.id, self.key = node, node.name, None, f"host:{node.name}"

    def exec(self, argv, data=None, timeout=60):
        return self.node.run(argv, data, timeout)


class Guest(Target):
    def __init__(self, cluster, row):
        self.cluster = cluster
        self.id = int(row["vmid"])
        self.key = str(self.id)
        self.kind = "lxc" if row["type"] == "lxc" else "vm"
        self.tool = "pct" if self.kind == "lxc" else "qm"
        self.status = row.get("status", "unknown")
        self.template = bool(row.get("template"))
        self.used = int(row.get("disk") or 0) if self.kind == "lxc" else int(row.get("maxdisk") or 0)
        self.node = cluster.nodes.get(row["node"]) or Node(row["node"], online=False)
        self.reload()
        # If pvestatd hangs on that node the name is missing; without a name the rule for twins does not work
        self.name = row.get("name") or self.conf.get("hostname") or self.conf.get("name") or str(self.id)
        self.os = real_os(self.kind, self.key, self.conf.get("ostype", ""), cluster.seen_os)

    @property
    def tags(self):
        return [t for t in re.split(r"[;, ]+", self.conf.get("tags", "").lower()) if t]

    def reload(self):
        """Reads the config again and follows a guest that has been migrated in the meantime."""
        sub = "lxc" if self.kind == "lxc" else "qemu-server"
        for node in [self.node, *self.cluster.nodes.values()]:
            try:
                text = (ETC_PVE / "nodes" / node.name / sub / f"{self.id}.conf").read_text(errors="replace")
            except OSError:
                continue
            self.node = node
            self.conf, self.snaps = parse_conf(text)
            return True
        self.conf, self.snaps = getattr(self, "conf", {}), getattr(self, "snaps", [])
        return False

    def refresh_status(self):
        r = self.node.run([self.tool, "status", self.key])
        m = re.search(r"status:\s*(\w+)", r.out)
        if not m:
            raise no_answer(Fail(f"status onbekend: {r.error}"), r)
        self.status = m[1]
        return self.status

    def volumes(self):
        """(name, storage, options) of every disk on Proxmox storage."""
        pat = r"rootfs|mp\d+" if self.kind == "lxc" else r"(scsi|virtio|sata|ide|efidisk|tpmstate)\d+"
        for k, v in self.conf.items():
            if not re.fullmatch(pat, k):
                continue
            first, *rest = v.split(",")
            opts = dict(x.split("=", 1) for x in rest if "=" in x)
            if first.startswith("/") or ":" not in first or opts.get("media") == "cdrom":
                continue
            yield k, first.split(":", 1)[0], opts

    def backup_size(self, old=()):
        """Roughly how much room a backup needs: going by the previous one, or else by all disks that are part of it."""
        last = max(old, key=lambda b: b.get("ctime") or 0, default=None)
        if last and int(last.get("size") or 0) > 1:
            return int(last["size"]) * 1.3
        skip, total = self.not_in_backup(), 0
        for k, _, o in self.volumes():
            m = re.fullmatch(r"([\d.]+)([KMGT]?)", o.get("size", ""))
            if m and k not in skip:
                total += float(m[1]) * 1024 ** " KMGT".index(m[2] or " ")
        return self.used * 1.1 if self.kind == "lxc" and self.used else max(total, self.used * 1.1)

    def not_in_backup(self):
        if self.kind == "lxc":
            return [k for k, _, o in self.volumes() if k != "rootfs" and o.get("backup") != "1"]
        return [k for k, _, o in self.volumes() if o.get("backup") == "0"]

    @property
    def ssh(self):
        return self.cluster.cfg["ssh"].get(self.key) if self.kind == "vm" else None

    @property
    def pace(self):
        return vm_pace(self.node, self.conf) if self.kind == "vm" else 1

    @property
    def agent_on(self):
        a = self.conf.get("agent", "0").split(",")
        return a[0] in ("1", "enabled=1") or "enabled=1" in a

    def exec(self, argv, data=None, timeout=60):
        if self.kind == "lxc":
            return self.node.run(["pct", "exec", self.key, "--", *argv], data, timeout)
        timeout *= self.pace
        if self.ssh and not self.win:
            sudo = [] if self.ssh.startswith("root@") or "@" not in self.ssh else ["sudo", "-n"]
            # Never lend the keys or the screen of whoever sits here to the machine, whatever ~/.ssh/config says
            return self.cluster.local.run(
                ["ssh", "-a", "-x", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                 "-o", "StrictHostKeyChecking=accept-new", self.ssh.replace("[", "").replace("]", ""), shlex.join([*sudo, *argv])],
                data, timeout)
        return self.node.guest_exec(self.key, argv, data, timeout)


class Outside(Guest):
    """A Linux machine that is not in Proxmox: only reachable over SSH, and without a safety net."""
    kind, tool, os, id, template, used, conf, snaps, status, agent_on = "ext", None, "linux", None, False, 0, {}, [], "running", False

    def __init__(self, cluster, name, text):
        self.cluster, self.name, self.key = cluster, name, f"ext:{name}"
        self.to, _, self.port, self.marks = outside(text)
        self.conf, self.snaps = {}, []
        self.node = Node("", local=True)        # a place of its own, so it takes no turn away from the machines of a node

    ssh = property(lambda self: self.to)
    tags = property(lambda self: self.marks)

    def reload(self):
        return True

    def exec(self, argv, data=None, timeout=60):
        sudo = [] if self.to.startswith("root@") or "@" not in self.to else ["sudo", "-n"]
        return self.node.run(["ssh", "-a", "-x", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new",
                              *(["-p", self.port] if self.port else []), self.to, shlex.join([*sudo, *argv])], data, timeout)

    def install_agent(self):
        """The restricted account only takes a new agent that was signed; it checks that itself."""
        if not self.door:
            return super().install_agent()
        if version_key(self.door) >= version_key(VERSION):
            return None
        try:
            raw, sig = own_release()
            r = self.exec(["renew"], base64.b64encode(sig).decode() + "\n" + raw.decode(), timeout=600)
            m = re.search(rf"^nightshift-door=({VERSION_RE})$", r.out, re.M)
            if r.rc or not m:
                raise Fail(r.error)
            self.door = m[1]
        except Fail as e:
            raise Skip(f"het beperkte account heeft nog versie {self.door} en dat bijwerken lukt niet: {e}. Doe het met de hand: nightshift external setup {self.name}") from None

    def restart(self):
        return self.exec(["reboot"]) if self.door else super().restart()

    def refresh_status(self):
        r = self.exec(["true"], timeout=30)
        if r.rc == 0:
            m = re.search(rf"^nightshift-door=({VERSION_RE})$", r.out, re.M)
            self.door = m and m[1]
            return self.status
        if "Permission denied" in r.err + r.out:
            raise Skip("niet bereikbaar via SSH: de sleutel wordt niet geaccepteerd. Zet hem erop met ssh-copy-id, zie: nightshift help external")
        if "sudo" in r.err + r.out:
            raise Skip("niet bereikbaar via SSH: deze gebruiker mag geen sudo zonder wachtwoord")
        said = r.error          # who may only look does not get to see where it is
        for x in sorted({self.to, self.to.rpartition("@")[2].strip("[]")}, key=len, reverse=True):
            said = said.replace(x, self.name)
        raise no_answer(Skip(f"niet bereikbaar via SSH: {re.sub(r'[0-9]+([.][0-9]+){3}|([0-9a-f]*:){2,}[0-9a-f]+', self.name, said)}"), r)


class Cluster:
    def __init__(self, cfg):
        self.cfg = cfg
        self.nodes, self.quorate = {}, True
        self.read_members()
        self.local = next(n for n in self.nodes.values() if n.local)
        rows, self.seen_os = self.local.api("/cluster/resources", "--type", "vm"), recognised()
        copies = hidden_copies()
        self.guests = sorted((Guest(self, r) for r in rows if r.get("type") in ("lxc", "qemu") and int(r["vmid"]) not in copies),
                             key=lambda g: g.id)
        self.guests += [Outside(self, n, x) for n, x in sorted(cfg["external"].items())]
        Lang.names = frozenset([*self.nodes, *(g.name for g in self.guests)])
        self.backups, self.storages, self.unread, self._idx = {}, {}, {}, threading.Lock()
        self.mute, self.taken, self.turns = {}, {}, {}         # nodes that did not answer, and room for backups being made right now
        self.origin, self.kept, self.fresh = {}, None, {}      # whose a backup is: seen now, remembered from before, and still to be remembered

    def read_members(self):
        """False when Proxmox does not say. In a cluster that is never read as: all is well."""
        for n in range(3):
            try:
                data = json.loads((ETC_PVE / ".members").read_text())
                break
            except (OSError, ValueError):       # /etc/pve is away for a moment while Proxmox itself is updated
                data = {}
                time.sleep(min(POLL, 1) if n < 2 else 0)
        if not data and any(f.exists() for f in (ETC / "corosync/corosync.conf", ETC_PVE / "corosync.conf")):
            self.quorate = False
            if self.nodes:          # what was known about the others stays
                return False
        else:
            self.quorate = bool(data.get("cluster", {}).get("quorate", 1))
        me = data.get("nodename") or socket.gethostname().split(".")[0]
        lst = data.get("nodelist") or {me: {"online": 1}}
        for name, d in sorted(lst.items()):
            n = self.nodes.setdefault(name, Node(name, d.get("ip"), local=name == me))
            n.online = bool(d.get("online")) or n.local
        return bool(data)

    # -- selection
    def match(self, word):
        w = word.lower()
        real = [g for g in self.guests if not g.template]
        if w == "all":
            return real
        w = "onbekend" if w == "unknown" else w
        if w in ("linux", "windows", "onbekend"):
            return [g for g in real if g.os == w]
        if w in ("lxc", "vm", "external"):
            return [g for g in real if g.kind == w.replace("external", "ext")]
        if w.startswith("ext:"):        # its own names, also when one of them is called host or 5
            hit = [g for g in real if g.kind == "ext" and fnmatch.fnmatchcase(g.key.lower(), w)]
            if not hit:
                raise Usage(f"'{word}' niet gevonden, zie: nightshift list")
            return hit
        if w == "host":
            return [Host(n) for n in self.nodes.values()]
        if w.startswith(("host:", "node:")):
            name = w[5:]
            node = next((n for n in self.nodes.values() if n.name.lower() == name), None)
            if not node:
                raise Usage(f"node '{word[5:]}' bestaat niet; wel: {', '.join(self.nodes)}")
            return [Host(node)] if w.startswith("host:") else [g for g in real if g.node.name == node.name]
        if w.startswith("tag:"):
            return [g for g in real if w[4:] in g.tags]
        if w.isdigit():
            hit = [g for g in self.guests if g.id == int(w)]
            if hit and hit[0].template:
                raise Usage(f"{word} is een template en kan niet draaien")
        elif any(c in w for c in "*?["):
            hit = [g for g in real if fnmatch.fnmatch(g.name.lower(), w)]
        else:
            hit = [g for g in real if g.name.lower() == w]
            if len(hit) > 1:
                raise Usage(f"naam '{word}' komt vaker voor, gebruik het ID: "
                            + ", ".join(g.key for g in hit))
        if not hit:
            raise Usage(f"'{word}' niet gevonden, zie: nightshift list")
        return hit

    def select(self, words, excluded):
        drop = {t.key for w in excluded for t in self.match(w)}
        found = {}
        for w in words:
            named = not (w.lower() in ("all", "linux", "windows", "onbekend", "unknown", "lxc", "vm", "external")
                         or w.lower().startswith(("node:", "tag:")) or any(c in w for c in "*?["))
            for t in self.match(w):
                if t.key not in drop and (named or "noupdate" not in t.tags):
                    found[t.key] = t
        return sorted(found.values(), key=lambda t: (t.kind == "host", t.kind == "ext", t.id or 0, t.name))

    def known(self, words, say):
        """For a schedule: a machine that is gone must not hold up the rest."""
        out = []
        for w in words:
            try:
                self.match(w)
                out.append(w)
            except Usage as e:
                say(str(e))
        return out

    def excluded(self, words, say):
        """For a schedule: what is excluded must never come along after all. Only a number or node that is gone may lapse."""
        out = []
        for w in words:
            same = [g.key for g in self.guests if not g.template and g.name.lower() == w.lower()]
            if len(same) > 1:           # that name now exists twice: then neither of them
                out += same
            elif w.isdigit() or w.lower().startswith(("host:", "node:", "ext:")):
                out += self.known([w], say)
            else:
                try:
                    self.match(w)
                except Usage as e:
                    if not any(c in w for c in "*?["):
                        raise Usage(f"{w} is uitgesloten maar niet meer te vinden, daarom is er niets gedaan. Gebruik het nummer: {e}") from None
                    say(str(e))
                    continue
                out.append(w)
        return out

    # -- backups and storage
    def turn(self, key):
        """A lock of its own for every node and every storage."""
        with self._idx:
            return self.turns.setdefault(key, threading.Lock())

    def load_backups(self, node):
        """Backups visible from a node; shared storages are read only once. A slow storage only keeps those waiting that need it."""
        with self.turn(node.name):
            if node.name in self.storages:
                return
            at, e = self.mute.get(node.name, (0, None))
            if e and time.time() - at < 300:        # otherwise every machine on that node waits again, and all others with it
                raise e
            try:
                stores = node.api(f"/nodes/{node.name}/storage", "--enabled", "1")
            except Fail as e:
                self.mute[node.name] = time.time(), e
                raise
            self.storages[node.name] = {s["storage"]: s for s in stores}
            self.backups[node.name] = found = {}
            self.unread[node.name] = unread = []
            for s in stores:
                if "backup" not in s.get("content", ""):
                    continue
                if not s.get("active"):
                    unread.append(s["storage"])
                    continue
                key = ("*" if s.get("shared") else node.name, s["storage"])
                with self.turn(key):
                    if key not in self.backups:
                        try:
                            self.backups[key] = node.api(
                                f"/nodes/{node.name}/storage/{s['storage']}/content", "--content", "backup",
                                timeout=300)
                        except Fail:
                            self.backups[key] = None
                if self.backups[key] is None:
                    unread.append(s["storage"])
                for b in self.backups[key] or []:
                    if b.get("vmid"):
                        found.setdefault(int(b["vmid"]), []).append(b)

    def belongs(self, g, b):
        """Does this backup really belong to this guest? Clusters that share a storage often use the same numbers.
        True, False, or None when there is no way to tell. What is in a backup never changes, so it is read only once."""
        vol = b["volid"]
        if vol not in self.origin:
            if self.kept is None:
                self.kept = noted(ORIGIN)
            kept = self.kept.get(vol)
            if kept is None:
                r = g.node.run(["pvesm", "extractconfig", vol], timeout=60)
                self.origin[vol] = conf = parse_conf(r.out)[0] if r.rc == 0 else {}
                if conf:
                    keep = {k: v for k, v in conf.items() if re.fullmatch(r"net\d+|smbios1|hostname|name", k)}
                    with self._idx, contextlib.suppress(OSError):
                        self.fresh[vol] = keep
                        if len(self.fresh) * 20 >= len(self.kept):      # not the whole file again for every one of thousands; the few that miss out are read again next time
                            self.remember()
            else:
                self.origin[vol] = kept
        conf = self.origin[vol]
        old, new = conf_marks(conf), conf_marks(g.conf)
        if old and new:
            return bool(old & new)
        name = conf.get("hostname") or conf.get("name")
        return name.lower() == g.name.lower() if name else None

    def remember(self):
        """Keeps whose the backups are. What is gone may only go once every node with machines has told what it has, otherwise the next run reads the rest again."""
        there = {x["volid"] for found in list(self.backups.values()) for x in (found if isinstance(found, list) else ()) if "volid" in x}
        all_told = all(g.node.name in self.storages for g in self.guests if g.kind != "ext" and not g.template) and not any(self.unread.values())
        self.kept = {k: v for k, v in {**noted(ORIGIN), **self.fresh}.items() if k in there or not all_told}
        self.fresh = {}
        write_atomic(LOGDIR / ORIGIN, json.dumps(self.kept, separators=(",", ":")))

    def backup_of(self, g, max_age=None, check=True):
        self.load_backups(g.node)
        kinds = ("lxc", "ct") if g.kind == "lxc" else ("qemu", "vm")
        good = []
        for b in self.backups[g.node.name].get(g.id, []):
            vol = b.get("volid", "")
            if b.get("subtype", kinds[0]) not in kinds or not re.search(rf"[-/]({'|'.join(kinds)})[-/]", vol):
                continue
            if int(b.get("size") or 0) <= 1 or (b.get("verification") or {}).get("state") == "failed":
                continue
            if max_age is None or time.time() - b["ctime"] <= max_age:
                good.append(b)
        for b in sorted(good, key=lambda b: -b["ctime"]):
            if not check or self.belongs(g, b) is not False:
                return b
        if self.unread[g.node.name]:
            raise Fail(f"backupstorage {', '.join(self.unread[g.node.name])} is nu niet te lezen")
        return None

    def pool_full(self, g):
        """Reason why a snapshot is dangerous right now, or None."""
        self.load_backups(g.node)
        thin, now = None, self.storages[g.node.name]
        with contextlib.suppress(Fail):         # how full it is now, because earlier snapshots and updates of this run are on it already
            now = {s["storage"]: s for s in g.node.api(f"/nodes/{g.node.name}/storage", "--enabled", "1") or []} or now
        for store in {s for _, s, _ in g.volumes()}:
            info = now.get(store, {})
            if info.get("type") == "lvmthin":
                if thin is None:
                    thin = self.thin_pools(g.node)
                    if thin is None:
                        return f"niet te zien hoe vol thin pool {store} is"
                vg, pool = self.thin_names(store)
                for lv in thin:
                    if (lv["vg_name"], lv["lv_name"]) == (vg, pool):
                        full = max(float(lv.get("data_percent") or 0), float(lv.get("metadata_percent") or 0))
                        if full >= 90:
                            return f"thin pool {store} is {full:.0f}% vol"
            elif float(info.get("used_fraction") or 0) >= 0.95:
                return f"storage {store} is {float(info['used_fraction']) * 100:.0f}% vol"
        return None

    @staticmethod
    def thin_pools(node):
        """None when the node does not say."""
        r = node.run(["lvs", "--reportformat", "json", "--units", "b", "--nosuffix", "-o",
                      "vg_name,lv_name,data_percent,metadata_percent,lv_size,lv_metadata_size,chunk_size", "--select", "segtype=thin-pool"])
        try:
            return json.loads(r.out)["report"][0]["lv"]
        except (ValueError, LookupError, TypeError):
            return None

    @staticmethod
    def thin_names(store):
        vg = pool = None
        inside = False
        try:
            lines = (ETC_PVE / "storage.cfg").read_text().splitlines()
        except OSError:
            lines = []
        for line in lines:
            if line and not line[0].isspace():
                inside = line.split(":", 1)[-1].strip() == store
            elif inside:
                k, _, v = line.strip().partition(" ")
                vg = v.strip() if k == "vgname" else vg
                pool = v.strip() if k == "thinpool" else pool
        return vg, pool
