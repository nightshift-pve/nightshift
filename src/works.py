# ------------------------------------------------------------------ what must work according to the owner
WORK_MOST = 20


def work_item(text):
    """(kind, value) of one thing that must work, or None if it is not right. It is data: it reaches a program as one argument, and never something odd."""
    kind, _, rest = text.partition(":") if isinstance(text, str) and len(text) <= 500 else ("", "", "")
    if kind in ("http", "https") and re.fullmatch(r"//[\w.~:/?#\[\]@!$&()*+,;=%-]+", rest, re.A):
        try:
            u = urllib.parse.urlsplit(text)
            if "[" in u.netloc:
                ipaddress.ip_address(u.hostname)        # older versions of Python do not look at what is between the brackets
            if u.hostname and re.fullmatch(r"[\w.-]+|[0-9a-f:.]*:[0-9a-f:.]*", u.hostname, re.A) and u.port != 0 and "@" not in u.netloc:
                return "web", text
        except ValueError:      # a port or an address that cannot exist
            pass
    if kind == "tcp" and re.fullmatch(r"[1-9]\d{0,4}", rest, re.A) and int(rest) < 65536:
        return "tcp", rest
    if kind == "service" and re.fullmatch(r"\w([\w.@$&()+ -]{0,198}[\w$)+])?", rest):      # MSSQL$SQLEXPRESS and Zabbix Agent 2 exist
        return "service", rest
    return None


def work_check(items, where):
    if len(items) > WORK_MOST:
        raise Usage(f"{where}must_work heeft meer dan {WORK_MOST} regels")
    for x in items:
        if not work_item(x):
            raise Usage(f"{where}must_work: '{x}' klopt niet, gebruik een webadres zonder wachtwoord, tcp:5432 of service:nginx")


def work_result(x, got):
    """(good, a sentence about it). good is None when there was no way to tell."""
    kind, value = work_item(x)
    if kind == "web":
        value = value.partition("?")[0]         # what comes after it may be a key
        if got is None:
            return None, f"webadres {value}"
        return got.isdigit() and 100 <= int(got) < 400, f"webadres {value} geeft {got}" if got else f"webadres {value} geeft geen antwoord"
    if got not in ("yes", "no"):
        return None, f"poort {value}" if kind == "tcp" else f"service {value}"
    return got == "yes", f"poort {value} luistert niet" if kind == "tcp" else f"service {value} draait niet"


def work_at_home(url):
    """An address that means the machine itself: the host would be asking itself."""
    host = urllib.parse.urlsplit(url).hostname
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:        # also 2130706433, 0x7f.1 and a name that leads here
        found = {ipaddress.ip_address(x[4][0].partition("%")[0]) for x in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except (OSError, ValueError):
        return False
    found = {getattr(x, "ipv4_mapped", None) or x for x in found}
    return any(x.is_loopback or x.is_unspecified for x in found)


def ask_web(url, limit=10):
    """The code a web address answers with, or "" without an answer. The time counts for all of it, so a server that keeps talking cannot hold up a run."""
    said, open_ = [], []
    asking = threading.Thread(target=lambda out=said: out.append(web_code(url, limit, open_)), daemon=True)
    asking.start()
    asking.join(limit * 1.5)
    if asking.is_alive():
        said = []       # breaking off ends its answer, and half an answer is none
        for c in open_:
            with contextlib.suppress(OSError, AttributeError):
                c.sock.shutdown(socket.SHUT_RDWR)       # this ends the thread too
    return said[0] if said else ""


def web_code(url, limit, open_):
    """No proxy, and it does not go where it is sent on to: only what was filled in is asked."""
    u = urllib.parse.urlsplit(url)
    if u.scheme == "https":
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE       # at home nearly everything has a certificate of its own
        c = http.client.HTTPSConnection(u.hostname, u.port, timeout=limit, context=ctx)
    else:
        c = http.client.HTTPConnection(u.hostname, u.port, timeout=limit)
    open_.append(c)
    try:
        c.request("GET", (u.path or "/") + (f"?{u.query}" if u.query else ""), headers={"User-Agent": "nightshift", "Connection": "close"})
        return str(c.getresponse().status)
    except (OSError, http.client.HTTPException, ValueError):
        return ""
    finally:
        c.close()


class Works:
    """What must work on a machine: looked at before anything changes, after an update and after a restart."""

    def ask_inside(self, job, items):
        """{thing: a number, "yes", "no", or None when the machine cannot tell}, asked in the machine itself."""
        t = job.t
        if t.ha:            # no agent runs there
            return {}
        if t.door:          # no addresses through there: whoever has the host could look around in that network
            items = [x for x in items if re.fullmatch(r"tcp:\d+|service:\w[\w.@-]*", x, re.A)]
        if not items:
            return {}
        words = [base64.b64encode("\n".join(items).encode()).decode()] if t.win else items
        r = t.agent("works", *words, timeout=60 + 15 * len(items))
        said = [printable(x.strip()[2:12]) for x in r.out.splitlines() if x.startswith("w=")]
        if len(said) != len(items):
            self.log(job, f"de machine zegt niet wat er werkt: {r.error}")
            return {}
        return {x: None if got == "?" else got for x, got in zip(items, said)}

    def ask_works(self, job, where):
        """{thing: (where it was asked, the answer)}. where: {thing: "host", "guest", or "" as long as that is not clear}.
        A web address is asked from the host, like somebody at home would. Is there no way from there, then from the machine itself."""
        out, web = {}, {x for x in where if work_item(x)[0] == "web" and not work_at_home(x)}
        for x in web:
            if where[x] != "guest":
                got = ask_web(x)
                if got or where[x] == "host":
                    out[x] = ("host", got)
        rest = [x for x in where if x not in out]
        said = self.ask_inside(job, rest) if rest else {}
        for x in rest:
            got = said.get(x)
            out[x] = ("host", "") if got is None and x in web and not where[x] else ("guest", got)
        return out

    def wait_works(self, job, where, limit):
        """Asks until everything works or the time is up. ({what works: where that was asked}, {what does not: the answer})"""
        end, good = time.time() + (limit if POLL >= 1 else min(limit, 2)), {}
        job.patience = max(job.patience, limit + 600)
        while True:
            seen = self.ask_works(job, {x: p for x, p in where.items() if x not in good})
            good.update({x: p for x, (p, got) in seen.items() if work_result(x, got)[0]})
            bad = {x: got for x, (_, got) in seen.items() if x not in good}
            if not bad or time.time() >= end:
                return good, bad
            time.sleep(POLL * 5)
            self.still(job)
            self.follow(job)

    @staticmethod
    def works_limit(t):
        """How long something may take to come up. A firewall installs its second half while it starts."""
        return (1200 if t.fw else 600 if t.win or t.ha else 300) * t.pace

    def works_before(self, job):
        """What works now has to work afterwards too. What does not, is only reported: the update is not to blame for that."""
        job.works = {}
        want = self.own(job.t).get("must_work")
        if job.t.kind == "host" or not want:
            return
        self.set(job, phase="kijken wat er werkt")
        job.works, bad = self.wait_works(job, dict.fromkeys(want, ""), self.works_limit(job.t) if job.d.get("booted") else 10)
        for x, got in bad.items():
            good, text = work_result(x, got)
            self.warn(job, f"niet na te kijken: {text}" if good is None else f"werkt niet: {text}" if self.mode == "check" else f"werkte vooraf al niet: {text}")
        for x, place in job.works.items():
            if place == "guest" and work_item(x)[0] == "web":
                self.log(job, f"gevraagd in de machine zelf: {x.partition('?')[0]}")

    def works_after(self, job):
        """'unhealthy' when something stopped working that did work before, otherwise None."""
        if not job.works:
            return None
        self.set(job, phase="nacontrole")
        _, bad = self.wait_works(job, job.works, self.works_limit(job.t))
        res = None
        for x, got in bad.items():
            good, text = work_result(x, got)
            if good is None:        # never a machine back on a guess
                self.warn(job, f"niet na te kijken: {text}")
            else:
                self.warn(job, f"werkt niet meer: {text}")
                res = "unhealthy"
        return res
