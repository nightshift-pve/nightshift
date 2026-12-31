# ------------------------------------------------------------------ the settings that all nodes share
# Every node reads the same file, so whoever writes in it does that one at a time, and never writes something that another node does not know yet:
# up to 5.42 a node stops completely at a setting it does not know. From 5.43 on it says so and goes on, see too_new.
# Newer than 5.41, and from which version on a node knows it
SINCE = {"round.after": "5.42.0", "pause": "5.42.0", "rehearse_age": "5.43.0", "rehearse_sources": "5.43.0", "round.rehearse": "5.43.0", "round.rehearse_from": "5.43.0",
         "round.rehearse_until": "5.43.0", "gateway": "5.43.0", "gateway_sources": "5.43.0", "machines.gateway": "5.43.0",
         "connect.through": "5.43.0", "connect.hours": "5.46.0"}        # the last two are with the link, in link.py
SHARED_WAIT = 10        # seconds for another writer; one takes less than a second, so whoever holds it longer is gone


class NotNow(Usage):
    """Nothing wrong with what somebody asks, it cannot be saved now."""


def parts_of():
    """The settings that are a table of their own, with what may be in it."""
    return {"round": ROUND, "mail": MAIL, "checkmk": CMK}


def like(name, known):
    """Looks so much like one we know that it is a typing error: somebody means something by it, so then we do stop."""
    return (difflib.get_close_matches(name, known, 1, .8) or [""])[0]


def too_new(data):
    """What a newer version wrote in the shared file: (the settings without it, the names, {machine: names}). A machine with a rule nobody here knows is left alone."""
    out, names, machines = {}, [], {}
    for k, v in data.items():
        if k not in DEFAULTS and not like(k, DEFAULTS):
            names.append(k)
            continue
        if k in parts_of() and isinstance(v, dict):
            odd = [x for x in v if x not in parts_of()[k] and not like(x, parts_of()[k])]
            names += [f"{k}.{x}" for x in odd]
            v = {x: y for x, y in v.items() if x not in odd}
        if k == "machines" and isinstance(v, dict):
            for m, d in v.items():
                if isinstance(d, dict) and (odd := [x for x in d if x not in DEFAULTS and not like(x, OWN)]):
                    machines[m] = odd
            v = {m: {x: y for x, y in d.items() if x not in machines[m]} if m in machines else d for m, d in v.items()}
        out[k] = v
    return out, names, machines


def odd_names(data):
    _, names, machines = too_new(data)
    return names + [f"machines.{m}.{x}" for m, d in machines.items() for x in d]


def shared_now():
    try:
        return one_test_days(toml(config_files()[0].read_text()))
    except (OSError, ValueError):
        return {}


def odd_machines():
    """{machine: names} with a rule that this version does not know. What it means nobody can tell here, so such a machine is not touched."""
    return too_new(shared_now())[2]


def odd_line():
    """One line about what this version does not know, or nothing."""
    names = odd_names(shared_now())
    return f"onbekend in de instellingen en overgeslagen: {', '.join(names)}. Werk Nightshift op deze node bij, of haal het weg uit {config_files()[0]}" if names else ""


def trimmed(values):
    """Without what is the default anyway: what is not in the file cannot trouble an older node either."""
    out = {}
    for k, v in values.items():
        if k in parts_of() and isinstance(v, dict):
            v = {x: y for x, y in v.items() if x not in parts_of()[k] or (type(y), y) != (type(parts_of()[k][x]), parts_of()[k][x])}
        elif k == "machines" and isinstance(v, dict):       # the rest differs from the rule of the cluster there, so that says something; these two exist per machine only
            v = {m: {x: y for x, y in d.items() if y or x not in ("gateway", "must_work")} if isinstance(d, dict) else d for m, d in v.items()}
            v = {m: d for m, d in v.items() if d != {}}
        out[k] = None if v == DEFAULTS[k] or v == {} else v
    return out


def settled(k, v):
    """A setting as it works, so that two ways to write the same are the same."""
    return trimmed({k: v})[k] if type(v) is type(DEFAULTS[k]) else None


def new_words(data):
    """Which of the newer settings are in here."""
    out = {k for k in data if k in SINCE and k != "pause"}
    out |= {f"round.{k}" for k in data.get("round") or {} if f"round.{k}" in SINCE}
    out |= {"machines.gateway" for d in (data.get("machines") or {}).values() if isinstance(d, dict) and "gateway" in d}
    if (p := data.get("pause")) and not re.fullmatch(r"[\d-]{10}\.\.[\d-]{10}", str(p)):      # with a reason, without an end, or more than one
        out.add("pause")
    return out


def versions_there():
    """{other node: version of its Nightshift}. None = it has none, '' = nobody knows, because it does not answer."""
    cl = members()
    others = [n for n in cl.nodes.values() if not n.local]

    def version(n):
        if not n.online:
            return ""
        r = n.run(["sh", "-c", 'for f in "$@"; do [ -e "$f" ] && { grep -m1 "^VERSION = " "$f"; exit 0; }; done; echo none', "sh", str(PLACE), str(PLACE.with_name("pve-update"))], timeout=10)
        return None if r.rc == 0 and r.out.strip() == "none" else (version_in(r.out.strip()) or "") if r.rc == 0 else ""
    with ThreadPoolExecutor(max(1, len(others))) as pool:
        return dict(zip((n.name for n in others), pool.map(version, others)))


def known_everywhere(words):
    """Refuses when a node has a Nightshift that does not know one of these. A node that does not answer may have one, so that counts as no."""
    if not words:
        return
    found = versions_there()
    need = max((SINCE[w] for w in words), key=version_key)
    for name, v in sorted(found.items()):
        if v is None or v == VERSION or v and version_key(v) >= version_key(need):
            continue
        if v:
            raise NotNow(f"node {name} heeft nog Nightshift {v} en kent dit niet, werk Nightshift daar eerst bij")
        if words != {"pause"}:        # pausing has to be possible just when something is wrong
            raise NotNow(f"node {name} geeft geen antwoord, dus niet te zien of Nightshift daar nieuw genoeg is voor deze instelling")


class SettingsLock:
    """One writer at a time: for the file of the cluster on all nodes together (mkdir in /etc/pve), for that of this node here. Never waits for longer than SHARED_WAIT."""

    def __init__(self, shared):
        self.shared, self.place, self.mine = shared, ETC_PVE / "nightshift-settings.lock", secrets.token_hex(8)

    def owner(self):
        try:
            return (self.place / "owner").read_text() or "?"
        except OSError:
            return "?"

    def __enter__(self):
        wait = SHARED_WAIT * min(1, max(POLL, .1))
        end = time.monotonic() + wait
        if not self.shared:
            LOGDIR.mkdir(parents=True, mode=0o700, exist_ok=True)
            self.file = (LOGDIR / "instellingen.lock").open("w")
            while True:
                try:
                    fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return self
                except OSError:
                    if time.monotonic() > end:
                        self.file.close()
                        raise NotNow("iemand anders past net de instellingen aan, probeer het zo nog eens") from None
                    time.sleep(.05)
        if not members().quorate:           # /etc/pve is read-only then
            raise NotNow("het cluster heeft geen quorum, instellingen zijn nu niet te bewaren")
        if not pve_there():
            raise NotNow(f"{ETC_PVE} is er nu niet, instellingen zijn niet te bewaren")
        seen, since = "", time.monotonic()
        while True:
            try:
                self.place.mkdir()
                (self.place / "owner").write_text(self.mine)
                return self
            except FileExistsError:
                pass
            except OSError as e:
                raise NotNow(f"dat is niet te bewaren in {ETC_PVE}: {e.strerror}") from None
            if (now := self.owner()) != seen:
                seen, since = now, time.monotonic()
                if since > end + wait:
                    raise NotNow("iemand anders past net de instellingen aan, probeer het zo nog eens")
            elif time.monotonic() - since > wait:       # the same one all this time: it broke off
                if self.owner() == seen:
                    self.clear()
                seen = ""
            time.sleep(random.uniform(.05, .2))

    def clear(self):
        with contextlib.suppress(OSError):
            (self.place / "owner").unlink(missing_ok=True)
            self.place.rmdir()

    def held(self):
        return not self.shared or self.owner() == self.mine

    def __exit__(self, *_):
        if not self.shared:
            self.file.close()
        elif self.held():
            self.clear()


def settings_write(change, path=None, allowed=None):
    """Every change of the settings goes through here. change(settings now) gives {name: value}, None = remove; it is asked again when it is our turn, so it may only calculate.
    allowed(before, after) may still refuse. Returns (settings before, settings after)."""
    path = path or config_files()[0]
    shared = path == config_files()[0]

    def look():
        try:
            old = path.read_text()
        except FileNotFoundError:
            old = T("# Instellingen van nightshift. Ook aan te passen in de webinterface.\n")
        data = toml(old)
        values = change(one_test_days(data))
        if "round" in values or "test_days" in values:      # up to 5.30 it was in the round; moves along now
            both = one_test_days(data)
            values = {**{k: both.get(k) for k in ("round", "test_days") if "test_days" in (data.get("round") or {})}, **values}
        new = toml_edit(old, trimmed(values) if shared else values)
        if shared:
            if fresh := [x for x in odd_names(toml(new)) if x not in odd_names(data)]:       # skipping is for what is already there, never for what is written now
                raise Usage(f"onbekende instelling '{fresh[0]}'")
            read_config({path: new, config_files()[1]: ""})         # also good for nodes without settings of their own
        if allowed:
            allowed(data, toml(new))
        read_config({path: new})        # has to be right as a whole, otherwise nothing is saved
        return old, new, data, toml(new)
    asked = set()
    if shared:
        _, _, data, after = look()
        known_everywhere(asked := new_words(after) - new_words(data))       # before the lock: this may take seconds
    with SettingsLock(shared) as lock:
        old, new, data, after = look()
        if shared and new_words(after) - new_words(data) - asked or not lock.held():
            raise NotNow("iemand anders past net de instellingen aan, probeer het zo nog eens")
        if new != old or not path.exists():
            if path.exists():
                write_atomic(path.with_name(path.name + ".vorige"), old)
            write_atomic(path, new)
    return one_test_days(data), after
