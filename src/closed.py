# ------------------------------------------------------------------ closed network
# A network on one node, with nothing on it but what is put there, and one way out: the gateway, which passes on to update sources and to nothing else.
# Nothing in here knows what it is used for. The use of it:
#   net = ClosedNet(node, ["deb.debian.org"], name="probe"); net.up(); net.flaw() == ""; (put something on net.bridge); net.flaw({"tap101i0"}) == ""; net.asked(); net.down()
# Every use has a name of its own, with a number for its addresses. Then two of them can be on one node, and down() only takes away its own.
CLOSED_NETS = {"probe": 77, "door": 78, "host": 79}         # {name: the third number of its addresses}. With a number behind the name there can be several at once: door1, door2
GATE_NAME = re.compile(r"(?=.{1,200}(?::|$))[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*(:[1-9]\d{0,4})?")
GATE_LIST = re.compile(rf"\.?{GATE_NAME.pattern}")           # on the list also '.name': everything below that name
# Where Windows Update gets everything from, the lists of withdrawn certificates included
WINDOWS_SOURCES = (".windowsupdate.com", ".microsoft.com", "www.msftconnecttest.com", "ocsp.digicert.com", "crl3.digicert.com", "crl4.digicert.com")


class Refused(Exception):
    """The gateway does not pass this on."""


class Away(OSError):
    """The central overview cannot be reached, so nothing can."""


def ship(node, place):
    """Puts this program on a node, for the gateway and for what the node has to do by itself."""
    text = Path(__file__).read_text()
    r = node.run(["sh", "-c", 'umask 077; mkdir -p "${1%/*}" && cat >"$1.new" && mv -f "$1.new" "$1" && wc -c <"$1"', "sh", place], text, timeout=120)
    if r.rc or r.out.strip() != str(len(text.encode())):
        raise Fail(f"Nightshift past niet op {node.name}: {r.error}")


# -- the gateway: runs on the node, listens in a network namespace of its own and goes out from the host
def listed(host, port, names):
    """Is this on the list? In names: 'name' for port 80 and 443 at a public address, 'name:port' when somebody chose that place in the own network. Returns whether it is the last."""
    host = host.lower().rstrip(".")
    chosen = f"{host}:{port}" in names
    if not chosen and (port not in (80, 443) or not (host in names or any(x[0] == "." and host.endswith(x) for x in names))):
        raise Refused("not on the list")
    return chosen


def way_out(host, port, names):
    """[addresses] where this name may be reached."""
    host, chosen = host.lower().rstrip("."), listed(host, port, names)
    out = []
    for *_, to in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
        ip = ipaddress.ip_address(to[0])
        if chosen or ip.is_global and not ip.is_multicast and not own_address(to[0]):       # a public name that points inside is no way in
            out.append(to[0])
    if not out:
        raise Refused("leads to an address inside")
    return out


def own_address(ip, proc="/proc"):
    """Is this an address of the host itself? Only that can be bound, unless the host allows it for every address, as keepalived wants it. Then the list of the kernel says it."""
    with contextlib.suppress(OSError):
        if Path(f"{proc}/sys/net/ipv4/ip_nonlocal_bind").read_text().strip() != "0":
            return bool(re.search(rf"\|-- {re.escape(ip)}\n(?: +/\d+ .*\n)*? +/32 host LOCAL", Path(f"{proc}/net/fib_trie").read_text()))
    with socket.socket() as s, contextlib.suppress(OSError):
        s.bind((ip, 0))
        return True
    return False


def hello_name(data):
    """The server name in the first message of TLS; None as long as the message is not complete. What is hidden or missing is refused."""
    body, at = b"", 0
    while True:         # the message may be spread over several records
        if len(data) < at + 5:
            return None
        kind, _, size = struct.unpack("!BHH", data[at:at + 5])
        if kind != 22 or not 0 < size <= 16640:
            raise Refused("not TLS")
        body += data[at + 5:at + 5 + size]
        if body and body[0] != 1:
            raise Refused("not TLS")
        if len(body) >= 4 and len(body) >= 4 + (want := int.from_bytes(body[1:4], "big")):
            body = body[4:4 + want]
            break
        if len(data) < at + 5 + size:
            return None
        at += 5 + size
    try:
        p = 34                                              # version and random
        p += 1 + body[p]                                    # session
        p += 2 + int.from_bytes(body[p:p + 2], "big")       # ciphers
        p += 1 + body[p]                                    # compression
        end, found = p + 2 + int.from_bytes(body[p:p + 2], "big"), []
        p += 2
        while p + 4 <= min(end, len(body)):
            kind, size = struct.unpack("!HH", body[p:p + 4])
            x, p = body[p + 4:p + 4 + size], p + 4 + size
            if kind == 0xfe0d:                              # a second, encrypted name
                raise Refused("hides the server name")
            if kind == 0:
                if len(x) < 5 or x[2] != 0 or int.from_bytes(x[3:5], "big") != len(x) - 5:       # exactly one name
                    raise Refused("unclear server name")
                found.append(x[5:].decode("ascii").lower())
    except (IndexError, struct.error, UnicodeDecodeError):
        raise Refused("not TLS") from None
    if len(found) != 1:
        raise Refused("unclear server name" if found else "no server name")
    return found[0]


class Gateway(socketserver.StreamRequestHandler):
    """One connection, one question. GET and HEAD over http, CONNECT for https."""
    timeout, IDLE, LONGEST, HEAD = 20, 60, 3600, 65536

    def handle(self):
        if not self.server.room.acquire(blocking=False):
            return self.answer(503)
        how = host = "?"
        try:
            self.until = time.monotonic() + self.LONGEST
            if not self.rfile.peek(1):          # somebody only looked whether the door is there
                return
            line, head = self.question()
            how, where, _ = line
            if how == "CONNECT":
                host, port = self.place(where)
                self.tunnel(host, port)
            elif how in ("GET", "HEAD") and where.startswith("http://"):
                place, slash, path = where[7:].partition("/")
                host, port = self.place(place, 80)
                self.fetch(how, host, port, slash + path, head)
            else:
                raise Refused("not a question for the gateway")
        except Refused as e:
            self.server.note("refused", how, host, e)
            self.answer(403)
        except Away as e:
            self.server.note("away", how, host, e)
            self.answer(502)
        except (OSError, ValueError) as e:
            self.server.note("lost", how, host, type(e).__name__)
            self.answer(502)
        finally:
            self.server.room.release()

    def answer(self, code):
        with contextlib.suppress(OSError):
            self.wfile.write(f"HTTP/1.1 {code} nightshift\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())

    def question(self):
        """(first line, headers), and nothing that a server further on could read differently."""
        until, size, lines = time.monotonic() + self.timeout, 0, []
        while (x := self.rfile.readline(8192)) not in (b"\r\n", b"\n"):
            size += len(x)
            if not x.endswith(b"\n") or size > self.HEAD or time.monotonic() > until:
                raise Refused("unreadable question")
            lines.append(x.rstrip(b"\r\n").decode("latin-1"))
        first = lines[0].split(" ") if lines else []
        if len(first) != 3 or not all(re.fullmatch(r"[!-~]+", x) for x in first) or not all(re.fullmatch(r"[A-Za-z0-9-]+:[^\x00-\x08\x0a-\x1f\x7f]*", x) for x in lines[1:]):
            raise Refused("unreadable question")
        return first, lines[1:]

    @staticmethod
    def place(text, port=None):
        text = text.lower()
        if not GATE_NAME.fullmatch(text) or not (port or ":" in text):
            raise Refused("unreadable address")
        host, _, given = text.partition(":")
        return host, int(given or port)

    def reach(self, host, port):
        if self.server.way and not listed(host, port, self.server.names):       # the name is looked up over there, and only there
            end = time.monotonic() + self.timeout
            while True:
                try:
                    return way_stream(self.server.way, host, port)
                except Refused as e:            # as many at once as there may be: another one is over in a moment
                    if str(e) not in ("there-streams", "there-busy") or time.monotonic() > end:
                        raise
                time.sleep(0.5)
        for i, ip in enumerate(found := way_out(host, port, self.server.names)[:4], 1):
            try:
                return socket.create_connection((ip, port), 15)
            except OSError:
                if i == len(found):
                    raise

    def fetch(self, how, host, port, path, head):
        # The name in the header has to be the name that was allowed: many sites live at one address
        keep = [x for x in head if x.split(":")[0].lower() not in ("host", "connection", "keep-alive", "te", "trailer", "transfer-encoding", "content-length", "upgrade", "expect")
                and not x.lower().startswith("proxy-")]
        with self.reach(host, port) as up:
            self.server.note("passed", how, host)
            up.sendall("\r\n".join([f"{how} {path or '/'} HTTP/1.1", f"Host: {host}" + (f":{port}" if port != 80 else ""), *keep, "Connection: close", "", ""]).encode("latin-1"))
            self.pour({up: self.connection}, host)        # what the other side still says goes nowhere

    def tunnel(self, host, port):
        (listed if self.server.way else way_out)(host, port, self.server.names)      # first the list, then the rest
        self.wfile.write(b"HTTP/1.1 200 ok\r\n\r\n")
        data, until = b"", time.monotonic() + self.timeout
        while (name := self.named(data, host)) is None:
            got = self.rfile.read1(16384)
            data += got
            if not got or len(data) > self.HEAD or time.monotonic() > until:
                raise Refused("no server name")
        if name != host:
            raise Refused(f"asks for {name}")
        with self.reach(host, port) as up:
            self.server.note("passed", "CONNECT", host)
            up.sendall(data)
            self.pour({up: self.connection, self.connection: up}, host)

    @staticmethod
    def named(data, host):
        """The name in the first message. A place in the own network that is on the list by its address has none: a program never sends an address as a name."""
        try:
            return hello_name(data)
        except Refused as e:
            if str(e) == "no server name" and re.fullmatch(r"[\d.]+", host):
                return host
            raise

    def pour(self, ways, host):
        """Carries on in both directions, and counts what comes in."""
        try:
            self.carry(ways, host)
        finally:
            self.server.count(host, 0, True)

    def carry(self, ways, host):
        for s in {*ways, *ways.values()}:
            s.settimeout(self.IDLE)
        with contextlib.suppress(OSError):      # broken off: the other side sees that too, and an answer of our own would end up in what it fetches
            while (left := self.until - time.monotonic()) > 0:
                # an encrypted line can hold a rest that is already unpacked, and that is not seen from outside
                ready = [s for s in ways if isinstance(s, ssl.SSLSocket) and s.pending()] or select.select(list(ways), [], [], min(self.IDLE, left))[0]
                for s in ready:
                    if (data := self.take(s)) is None:
                        continue
                    if not data:
                        return
                    if ways[s] is self.connection:
                        self.server.count(host, len(data))
                    ways[s].sendall(data)
                if not ready:
                    return


    def take(self, s):
        """What there is to read now. None: something came on the encrypted line, but nothing for us yet. Waiting for the rest would hold up the other direction."""
        if not isinstance(s, ssl.SSLSocket):
            return s.recv(65536)
        s.settimeout(0)
        try:
            return s.recv(65536)
        except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
            return None
        finally:
            s.settimeout(self.IDLE)


class GateServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def __init__(self, at, names, log, most=32, came=None, way=None):
        """way: how to go out through the central overview, see through.py. Without it this node goes out itself."""
        self.way = way
        self.came, self.sheet, self.wrote = {}, came, 0.0
        self.names, self.log, self.room, self.told, self.telling = frozenset(names), log, threading.BoundedSemaphore(most), set(), threading.Lock()
        super().__init__(at, Gateway)

    def count(self, host, n, now=False):
        """How much came in from every host. One small sheet that is written over, so it does not grow."""
        with self.telling:
            host = host if host in self.came or len(self.came) < 300 else "?"
            self.came[host] = self.came.get(host, 0) + n
            if self.sheet and (now or time.monotonic() - self.wrote > 5):
                self.wrote = time.monotonic()
                text = json.dumps(self.came)
                self.sheet.seek(0)
                self.sheet.write(text + "\n")
                self.sheet.truncate()
                self.sheet.flush()

    def note(self, what, how, host, why=""):
        """Every different thing once, in one go, and not without end: whoever asks decides how many there are."""
        line = " ".join(re.sub(r"[^\w.:-]+", "-", str(x))[:200] for x in (what, how, host, why)).strip()
        with self.telling:
            if line not in self.told and len(self.told) < 500:
                self.told.add(line)
                self.log.write(line + "\n")
                self.log.flush()

    def handle_error(self, request, client_address):
        pass


def in_namespace(path, make):
    """Makes something in another network namespace; a socket stays in the one where it was made."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)

    def enter(fd):
        if libc.setns(fd, 0x40000000):
            raise OSError(ctypes.get_errno(), "setns")
    with open("/proc/thread-self/ns/net") as home, open(path) as there:
        enter(there.fileno())
        try:
            return make()
        finally:
            enter(home.fileno())


def box_space(pid, number, proc="/proc"):
    """The network of this container, by its first process. Fails when that is not certainly the container, or when it has no network of its own."""
    if not re.search(rf"(?m)/lxc/{int(number)}(/|$)", Path(f"{proc}/{int(pid)}/cgroup").read_text()):
        raise ValueError("another process")
    path = f"{proc}/{int(pid)}/ns/net"
    if os.readlink(path) == os.readlink(f"{proc}/self/ns/net"):
        raise ValueError("the network of the host")
    return path


def gate_ends(box, lease, longest):
    """Ends this gateway at once when its container stops, and when nobody renews its lease any more: whoever opened it is gone then."""
    while True:
        if select.select([box] if box is not None else [], [], [], 5)[0]:
            os._exit(0)
        try:
            if lease and time.time() - os.stat(lease).st_mtime > longest:
                os._exit(0)
        except OSError:
            os._exit(0)


def cmd_gateway(argv):
    """_gateway [box=PID:NUMBER] [lease=FILE:SECONDS] [way=FILE] NAMESPACE ADDRESS PORT LOG NAME…: started by ClosedNet, and gives up its rights as soon as it listens.
    With box it listens inside that container; port 0 is a free one, and the log tells which. NAMESPACE 'here' is the node itself.
    way: how to go out through the central overview. Read as root and gone after that: the ticket in it is only in the memory of this process."""
    more = {}
    while argv[0].startswith(("box=", "lease=", "way=")):
        k, _, v = argv.pop(0).partition("=")
        more[k] = v
    space, ip, port, log, *names = argv
    box, (lease, _, longest) = None, more.get("lease", "").rpartition(":") if "lease" in more else ("", "", "0")
    way = json.loads(Path(more["way"]).read_text()) if "way" in more else None
    if way:
        Path(more.pop("way")).unlink()
    with open(log, "w") as f, open(f"{log}.came", "w") as came:
        if "box" in more:
            pid, _, number = more["box"].partition(":")
            box = os.pidfd_open(int(pid))       # first hold on to it: a number can be given out again
            space = box_space(pid, number)
        make = lambda: GateServer((ip, int(port)), names, f, came=came, way=way)
        server = make() if space == "here" else in_namespace(space, make)
        if box is not None:         # can the machine itself get here? Its own firewall also counts for what goes to itself
            in_namespace(space, lambda: socket.create_connection(server.server_address, 5)).close()
        if os.geteuid() == 0:
            os.setgroups([])
            os.setgid(65534)
            os.setuid(65534)
        if more:
            threading.Thread(target=gate_ends, args=(box, lease, float(longest)), daemon=True).start()
        f.write(f"ready\nport {server.server_address[1]}\n")
        f.flush()
        server.serve_forever()


# -- the network itself, set up from the node that leads
class ClosedNet:
    LOCKS = {"ipv6/conf/{}/disable_ipv6": "1", "ipv4/conf/{}/forwarding": "0", "ipv4/conf/{}/arp_ignore": "8", "ipv4/conf/{}/rp_filter": "1"}

    def __init__(self, node, names=(), longest=5 * 3600, name="probe", lease="", way=None):
        """lease: a file on the node that has to be renewed, with ':SECONDS' behind it. Without that the gateway stops by itself.
        way: how to go out through the central overview, see through.py."""
        m = re.fullmatch(r"([a-z]{1,8}?)([1-9]\d?)?", name)
        if not m or m[1] not in CLOSED_NETS or len(name) > 8:        # the name of an interface has fifteen characters at most
            raise ValueError(name)
        self.node, self.names, self.longest, self.lease = node, sorted(names), longest, lease
        self.way = way
        self.bridge = f"ns{name}"
        self.space, self.cable = f"{self.bridge}-gw", f"{self.bridge}-gw0"
        self.table, self.unit = f"nightshift_{name}", f"nightshift-gateway-{name}"
        self.log, self.helper = f"/run/nightshift-gateway-{name}.log", f"/var/lib/pve-update/nightshift-{m[1]}"      # helper: this very file, on that node
        self.gate, self.place, self.port = f"169.254.{CLOSED_NETS[m[1]]}.1", f"169.254.{CLOSED_NETS[m[1]]}.2", 3142
        # With the firewall of Proxmox on, what stays within a bridge comes by here as well
        self.rules = {"in": [f'iifname "{self.bridge}" counter drop'], "through": [f'iifname "{self.bridge}" oifname "{self.bridge}" accept', f'iifname "{self.bridge}" counter drop', f'oifname "{self.bridge}" drop']}
        if wrong := [x for x in self.names if not GATE_LIST.fullmatch(x)]:
            raise Fail(f"onleesbaar adres van een bron: {wrong[0][:100]}")

    @property
    def proxy(self):
        return f"http://{self.gate}:{self.port}"

    def sh(self, text, data=None, timeout=60):
        return self.node.run(["sh", "-c", text], data, timeout)

    def up(self):
        """Makes the network and reads it back. Fails when it is not certainly closed, and leaves nothing behind then."""
        if self.sh("command -v nft >/dev/null && command -v ip >/dev/null && command -v systemd-run >/dev/null").rc:
            raise Fail(f"op {self.node.name} ontbreekt nft, zonder dat is er geen gesloten netwerk")
        if self.sh(f"[ ! -e /sys/class/net/{self.bridge} ] && [ ! -e /sys/class/net/{self.cable} ] && [ ! -e /run/netns/{self.space} ]").rc:
            raise Fail(f"op {self.node.name} staat al een gesloten netwerk")
        locks = "; ".join(f"[ ! -d /proc/sys/net/{k[:4]} ] || echo {v} >/proc/sys/net/{k.format('$i')}" for k, v in self.LOCKS.items())
        chain = lambda name, hook: f"  chain {name} {{ type filter hook {hook} priority -200; policy accept; {'; '.join(self.rules[name])}; }}\n"
        try:
            # The rules first: there is no moment at which the bridge is there without them. And for every new card the system sets its own values
            # a moment later (50-default.conf of systemd), so those have to be there before ours
            for text, data in ((f"nft delete table inet {self.table} 2>/dev/null; nft -f -", f"table inet {self.table} {{\n{chain('in', 'input')}{chain('through', 'forward')}}}\n"),
                               ((f"set -e; ip netns add {self.space}; ip link add {self.bridge} type bridge; ip link add {self.cable} type veth peer name eth0 netns {self.space}; "
                                f"ip link set {self.cable} master {self.bridge}; udevadm settle -t 20 2>/dev/null || :; for i in {self.bridge} {self.cable}; do {locks}; ip link set $i up; done; "
                                f"ip netns exec {self.space} sh -ec 'echo 0 >/proc/sys/net/ipv4/ip_forward; ip addr add {self.gate}/24 dev eth0; ip link set eth0 up; ip link set lo up'"), None),
                               (self.begin(f"/run/netns/{self.space}", self.gate, self.port), None)):
                r = self.sh(text, data)
                if r.rc:
                    raise Fail(f"het gesloten netwerk op {self.node.name} lukt niet: {r.error}")
            if why := self.flaw():
                raise Fail(f"het netwerk is niet zeker gesloten: {why}")
        except BaseException:
            self.down()
            raise

    def begin(self, space, ip, port, *more):
        """The command that starts the gateway, and waits until it listens."""
        if self.way:            # over the input of a shell: what is in a command can be seen by everybody on that node
            r = self.node.run(["sh", "-c", 'umask 077; rm -f "$1"; set -C; cat >"$1"', "sh", f"{self.log}.way"], json.dumps(self.way), 30)
            if r.rc:
                raise Fail(f"{self.node.name} geeft geen antwoord: {r.error}")
            more = (*more, f"way={self.log}.way")
        return shlex.join(["systemd-run", "--collect", "--quiet", f"--unit={self.unit}", f"--property=RuntimeMaxSec={self.longest}", "--property=MemoryMax=256M", "--property=TasksMax=100",
                           "--property=NoNewPrivileges=yes", "--", "/usr/bin/python3", "-I", self.helper, "_gateway", *more, *([f"lease={self.lease}"] if self.lease else []), space, ip, str(port),
                           self.log, *self.names]) + f" && for i in 1 2 3 4 5 6 7 8 9 10; do grep -qx ready {self.log} 2>/dev/null && exit 0; sleep 1; done; exit 1"

    def flaw(self, guests=()):
        """Why this network is not certainly closed, or "". guests: the only interfaces that may be on it besides the gateway."""
        near = f"{self.bridge} {self.cable}"
        r = self.sh(f"""for i in {near}; do
  for k in {' '.join(k.format('$i') for k in self.LOCKS)}; do echo "$k=$([ -d /proc/sys/net/${{k%%/*}} ] && cat /proc/sys/net/$k || echo none)"; done
  echo "address=$(ip -o addr show dev $i | grep -c inet)"
done
echo "ports=$(ls /sys/class/net/{self.bridge}/brif | sort | tr '\\n' ' ')"
echo "inside=$(ip netns exec {self.space} sh -c 'for i in $(ls -d /sys/class/net/*/ | sort); do i=$(basename $i); f=$(cat /sys/class/net/$i/flags); case $i in eth0|lo) f=1;; esac; [ -n "$f" ] && [ $((f & 1)) = 0 ] || printf "%s " $i; done; cat /proc/sys/net/ipv4/ip_forward')"
for i in {' '.join(shlex.quote(x) for x in sorted(guests))}; do [ -e /sys/class/net/$i ] && echo "at=$i $(basename "$(readlink /sys/class/net/$i/master)")"; done
echo "gateway=$(systemctl is-active {self.unit})"
echo rules=; nft list table inet {self.table}
echo eof=""", timeout=20)
        head, _, rules = r.out.partition("rules=\n")
        lines = head.splitlines()
        if r.rc or not r.out.rstrip().endswith("eof="):
            return "de node geeft geen antwoord"
        for i in near.split():
            for k, v in self.LOCKS.items():
                got = next((x.split("=", 1)[1] for x in lines if x.startswith(k.format(i) + "=")), "")
                if got != v and not (got == "none" and k.startswith("ipv6")):
                    return f"{k.format(i)} staat op {got or '?'}"
        if lines.count("address=0") != 2:
            return "de host heeft een adres op het netwerk"
        ports = next((x[6:].split() for x in lines if x.startswith("ports=")), [])
        if self.cable not in ports or set(ports) - {self.cable, *guests}:
            return f"op het netwerk zit iets anders: {' '.join(ports) or '-'}"
        if any(x.startswith("at=") and x.split()[1:] not in ([], [self.bridge]) for x in lines):
            return "een netwerkkaart hangt aan een ander netwerk"
        inside = next((x[7:] for x in lines if x.startswith("inside=")), "?")       # a kernel puts sleeping cards of its own in every new network; those do not count
        if inside != "eth0 lo 0":
            return f"de doorgang heeft een andere weg naar buiten: {inside}"
        if "gateway=active" not in lines:
            return "de doorgang draait niet"
        return "" if self.same_rules(rules.rstrip().removesuffix("eof=")) else "de regels van de firewall zijn weg of anders"

    def same_rules(self, text):
        found, name, lines = {}, None, text.strip().splitlines()
        if not lines or lines[0].strip() != f"table inet {self.table} {{":
            return False
        for x in lines[1:]:
            x = re.sub(r"counter packets \d+ bytes \d+", "counter", x.strip())
            if m := re.fullmatch(r"chain (\w+) \{", x):
                name = m[1]
                found[name] = []
            elif x == "}":
                name = None
            elif name and x:
                found[name].append(x)
            elif x:             # a table can be asleep, or hold more than we put in it
                return False
        hooks = {"in": "input", "through": "forward"}
        return set(found) == set(self.rules) and all(
            re.fullmatch(rf"type filter hook {hooks[k]} priority [^;]+; policy accept;", v[0] if v else "") and v[1:] == self.rules[k] for k, v in found.items())

    def stop(self):
        """The gateway stops, and everything that goes through it breaks off."""
        return self.sh(f"systemctl stop {self.unit}", timeout=20).rc == 0

    def why(self):
        """Why the way through the central overview ended or did not open, in the words of through.py; "" when nothing is known of that."""
        rows = [x.split(" ", 3) + [""] for x in self.sh(f"cat {self.log}").out.splitlines()]
        found = [x[3].partition("there-")[2] if x[0] == "refused" else "lost" for x in rows if len(x) > 3 and (x[0] == "away" or x[0] == "refused" and x[3].startswith("there-"))]
        return found[-1] if found else ""

    def cut(self):
        """Nothing gets anywhere any more, whatever else is going on."""
        return self.sh(f"ip link set {self.bridge} down", timeout=20).rc == 0

    def asked(self):
        """({names that were passed on}, {name: why it was refused}, {names that did not answer}). Not opened by the central overview counts as no answer: the name was right."""
        r = self.sh(f"cat {self.log}")
        if r.rc or not r.out.startswith("ready"):
            raise Fail("niet te zien wat de doorgang heeft doorgelaten")
        rows = [[y[:300] for y in printable(x).split(" ", 3)] + [""] for x in r.out.splitlines() if x.count(" ") >= 2]      # those names come from inside the machine
        return {x[2] for x in rows if x[0] == "passed"}, {x[2]: x[3] for x in rows if x[0] == "refused" and not x[3].startswith("there-")}, {
            x[2] for x in rows if x[0] in ("lost", "away") or x[3].startswith("there-")}

    def came(self):
        """{name: how many bytes came in}, or None when that cannot be seen now."""
        r = self.sh(f"cat {self.log}.came")
        try:
            return json.loads(r.out or "{}") if r.rc == 0 else None
        except ValueError:          # just being written
            return None

    def down(self):
        """Takes everything away again. Returns what is still there, or ""."""
        r = self.sh(f"systemctl stop {self.unit} 2>/dev/null; systemctl reset-failed {self.unit} 2>/dev/null; ip link del {self.bridge} 2>/dev/null; ip link del {self.cable} 2>/dev/null; "
                    f"ip netns del {self.space} 2>/dev/null; ls -d /sys/class/net/{self.bridge} /sys/class/net/{self.cable} /run/netns/{self.space} 2>/dev/null; "
                    f"[ -e /sys/class/net/{self.bridge} ] || nft delete table inet {self.table} 2>/dev/null; rm -f {self.log} {self.log}.came {self.log}.way; echo eof=")
        return "" if r.rc == 0 and r.out.strip() == "eof=" else r.out.replace("eof=", "").strip() or r.error
