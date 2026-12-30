# ------------------------------------------------------------------ a way out through the central overview
# For a cluster whose nodes reach nothing but Nightshift Business: every download goes through there, one connection per file, see "A way out" in docs/link.md.
# Off until somebody turns it on here and over there. This side stays what it was: the same gateway (closed.py) with the same list, only its way out is another.
# The gateway gets a ticket for this one update and never the token of the cluster. HTTPS stays closed to the other side, and what comes in is checked here as always.
WAY_WAIT = 15               # seconds for each step of making a connection
WAY_WHY = {"off": "daar staat dat niet aan voor dit cluster", "amount": "de hoeveelheid van vandaag is daar op", "full": "daar lopen te veel updates tegelijk", "away": "de weg naar buiten daar geeft geen antwoord",
           "slow": "daar is het te druk", "busy": "daar is het te druk", "streams": "te veel verbindingen tegelijk", "unknown": "daar is deze update afgebroken", "address": "een bron wijst daar niet naar een openbaar adres",
           "answer": "een bron geeft daar geen antwoord", "name": "een bron staat daar niet op de lijst", "lost": "geen verbinding met het centraal overzicht"}
OWN_WAY = threading.local()         # what this program fetches itself, in this thread: the address of the gateway for it
GITHUB_NAMES = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")


def way_conf():
    """The link, when updates go through it; otherwise None."""
    conf = link_conf()
    return conf if conf and conf["through"] else None


def way_off():
    """Is it certainly off now? While a node updates Proxmox itself, its shared folder is away for a moment, and then nothing can be said."""
    return (ETC_PVE / ".members").exists() and not way_conf()


class WayOut:
    """One update that goes through the central overview: agreed over there before anything begins, and told when it is over."""

    def __init__(self, conf, key, name, what, names, seconds):
        self.conf, self.names, self.open, self.came = conf, sorted(names), True, None
        ask = {"for": key, "name": name[:80], "what": what, "names": self.names, "seconds": int(min(seconds, 12 * 3600))}
        for left in (2, 1, 0):
            try:
                code, a = link_talk(conf, "/1/way", ask)
            except Fail as e:           # a machine that goes through its host would otherwise only say that there is no connection, and not with what
                raise Fail(f"via het centraal overzicht: {e}") from None
            if code != 429 or a.get("error") != "slow" or not left:
                break
            time.sleep(10 * min(1, POLL))
        if code != 200 or not re.fullmatch(r"w_[0-9a-f]{16}", str(a.get("id"))) or not re.fullmatch(LINK_FORM["token"], str(a.get("ticket"))) or not re.fullmatch(r"[0-9a-f]{64}", str(a.get("print"))) \
                or type(a.get("port")) is not int or not 0 < a["port"] < 65536:
            raise Fail(f"via het centraal overzicht: {self.no(code, a)}")
        self.id, u = a["id"], urllib.parse.urlsplit(conf["url"])
        host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
        proxy = link_proxy(u.hostname)
        self.line = {"url": f"https://{host}:{a['port']}", "print": a["print"], "ticket": a["ticket"], "proxy": list(proxy) if proxy else None}      # for the gateway: it cannot read any of this itself

    @staticmethod
    def no(code, a):
        """Why there is no way out, for whoever has to do something about it."""
        why = a.get("error")
        if code == 403 and why == "names" and isinstance(a.get("names"), list):
            return f"daar moet iemand eerst akkoord gaan met: {printable(', '.join(map(str, a['names'][:10])))[:300]}"
        if code == 404:
            return "Nightshift Business is daar te oud voor"
        if code == 400:
            return "een van de bronnen kan daar nooit"
        if code == 401:
            return "daar is dit cluster niet bekend"
        return WAY_WHY.get(why if isinstance(why, str) else "", f"geen goed antwoord ({code})")

    def fits(self, names):
        return self.open and set(names) <= set(self.names)

    def done(self):
        """Tells that it is over. Returns {name: bytes}, or None when that did not get through; then it ends over there by itself.
        Only names that were asked for, and amounts that can be: this comes from outside, and whatever is in it, the update is what it was."""
        if self.open:
            self.open = False
            with contextlib.suppress(Fail):
                code, a = link_talk(self.conf, "/1/done", {"id": self.id})
                if code == 200 and isinstance(came := a.get("names"), dict):
                    self.came = {k: came[k] for k in self.names if type(came.get(k)) is int and 0 <= came[k] < 1 << 50}
        return self.came


def job_way(worker, job, names):
    """The way out of this job, for all its steps: one number per update, on both sides. None when updates do not go through the central overview, or when every source is in the own network."""
    names = [x for x in names if ":" not in x]
    if job.way and not job.way.fits(names):
        way_done(worker, job)
    if not job.way:
        if not names or not (conf := way_conf()):
            return None
        what = {"run": "update"}.get(worker.mode, worker.mode)
        job.way = WayOut(conf, job.t.key, job.t.name, what if what in ("check", "update", "repair", "upgrade") else "update", names, duration(worker.cfg["timeout"]) + 1800)
        worker.log(job, f"via het centraal overzicht, nummer {job.way.id}")
    return job.way


def way_done(worker, job):
    """The update is over, however it went."""
    way, job.way = job.way, None
    if way:
        came = way.done()
        worker.log(job, f"via het centraal overzicht, nummer {way.id}: " + ("geen antwoord meer van daar" if came is None else ", ".join(f"{k} ({v / 1e6:.1f} MB)" for k, v in sorted(came.items())) or "niets opgehaald"))


def way_stream(way, host, port):
    """A connection to this name, made over there: from the last byte of the answer on it is a plain stream. In the gateway, so without any rights."""
    con = LinkLine(way)
    con.timeout = WAY_WAIT
    try:
        con.connect()
    except Fail as e:
        raise Away(str(e)) from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise Away(type(e).__name__) from None
    s = con.sock
    try:
        s.settimeout(WAY_WAIT * 3)          # over there it has to look up the name and connect first
        body = json.dumps({"name": host, "port": port}).encode()
        s.sendall(b"POST /1/through HTTP/1.1\r\nHost: through\r\nAuthorization: Way %s\r\nContent-Length: %d\r\n\r\n" % (way["ticket"].encode(), len(body)) + body)
        head = b""
        while not head.endswith(b"\r\n\r\n"):       # one by one: what comes behind it already belongs to the stream
            x = s.recv(1)
            if not x or len(head) > 4096:
                raise Away("answer")
            head += x
        m = re.match(rb"HTTP/1\.1 (\d{3}) ", head)
        if m and m[1] == b"200":
            return s
        size = re.search(rb"(?i)\r\ncontent-length: (\d{1,4})\r\n", head)
        raw = b""
        while size and len(raw) < int(size[1]) and (x := s.recv(int(size[1]) - len(raw))):
            raw += x
        try:
            why = json.loads(raw).get("error")
        except (ValueError, AttributeError):
            why = None
        raise Refused(f"there-{why if isinstance(why, str) and why in WAY_WHY else 'unknown'}")
    except (Refused, Away):
        s.close()
        raise
    except (OSError, ValueError) as e:
        s.close()
        raise Away(type(e).__name__) from None


@contextlib.contextmanager
def own_way(urls, what):
    """For what this program fetches itself. When updates go through the central overview these fetches do too, by a gateway in this very process; otherwise nothing happens here."""
    conf = way_conf()
    if not conf:
        yield
        return
    names = sorted({urllib.parse.urlsplit(x).hostname or "" if "//" in x else x for x in urls})
    way = WayOut(conf, inventory()[0], inventory()[0], what, names, 3600)
    server = GateServer(("127.0.0.1", 0), names, io.StringIO(), way=way.line)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    OWN_WAY.proxy = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield
    finally:
        OWN_WAY.proxy = None
        server.shutdown()
        server.server_close()
        way.done()
