# ------------------------------------------------------------------ being attacked now
# A mark next to a waiting update that closes a flaw attackers use right now. No scan and no scores: CISA says which flaws are used, Debian and
# Ubuntu say which version fixes them. Only the name of a release is in the request, nothing about this cluster. No list means no mark.
KEV = os.environ.get("PVU_KEV", "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json")
FIXED = {"debian": os.environ.get("PVU_DEBSEC", "https://security-tracker.debian.org/tracker/debsecan/release/1") + "/{}",
         "ubuntu": os.environ.get("PVU_OVAL", "https://security-metadata.canonical.com/oval") + "/com.ubuntu.{}.usn.oval.xml.bz2"}
DEBIAN = {"bullseye": 11, "bookworm": 12, "trixie": 13, "forky": 14, "duke": 15}       # the number is in the version of every fix for that release
ATTACKED, RELEASED = LOGDIR / "aangevallen.json", LOGDIR / "vrijgaven"
ATTACK_OLD = 7 * 86400      # an older list says nothing about now
FEED_MOST, FEED_OPEN = 20_000_000, 400_000_000      # bytes, packed and unpacked; in 2026 they are 2 and at most 65 million


def release_seen(rel):
    """Remembers that this release is in the cluster, for the daily look. rel: debian:trixie"""
    with contextlib.suppress(OSError):
        RELEASED.mkdir(exist_ok=True, mode=0o700)
        (RELEASED / rel.replace(":", "-")).touch()


def releases():
    try:
        L = [f.name.replace("-", ":", 1) for f in RELEASED.iterdir() if time.time() - f.stat().st_mtime < 30 * 86400]
    except OSError:
        return []
    return sorted(x for x in L if x.partition(":")[0] == "ubuntu" or x.partition(":")[2] in DEBIAN)


# -- versions, the way Debian compares them
def deb_key(version):
    """Sorts like dpkg: numbers as numbers, ~ before the end, letters before other signs."""
    epoch, _, rest = version.rpartition(":")
    main, dash, own = rest.rpartition("-")
    part = lambda s: [((*(-1 if c == "~" else ord(c) + 256 * (not c.isalpha()) for c in a), 0), int(n or 0)) for a, n in re.findall(r"([^0-9]*)([0-9]*)", s)]
    return int(epoch or 0) if (epoch or "0").isdigit() else 0, part(main if dash else rest), part(own if dash else "0")


def closes(src, old, new, fixes):
    """The first versions with a fix that are in going from old to new. Kernels are counted per series: 6.1 has its own fix, next to that of 6.12."""
    series = lambda v: v.split(".")[:2]
    return [f for f in fixes if (src != "linux" or series(f) == series(old)) and deb_key(old) < deb_key(f) <= deb_key(new)]


# -- the lists
def feed(url):
    end, raw = time.monotonic() + 120, b""
    with opener(url).open(urllib.request.Request(url, headers={"User-Agent": "Nightshift"}), timeout=20) as a:
        while piece := a.read(65536):
            raw += piece
            if len(raw) > FEED_MOST or time.monotonic() > end:
                raise ValueError("too large or too slow")
    return raw


class Unpacked(io.RawIOBase):
    """Reads a packed list bit by bit, so 65 MB never has to be in memory at once."""
    def __init__(self, raw, tool):
        self.raw, self.tool, self.at, self.size = raw, tool, 0, 0

    def readable(self):
        return True

    def readinto(self, room):
        out = b""
        while not out and not self.tool.eof:
            piece = self.rest()
            out = self.tool.decompress(piece, len(room))
            if not out and not piece and self.at >= len(self.raw):
                raise ValueError("not complete")
        self.size += len(out)
        if self.size > FEED_OPEN:
            raise ValueError("too large")
        room[:len(out)] = out
        return len(out)

    def rest(self):
        """What the tool can go on with. zlib gives back what it did not get to, bz2 keeps it."""
        left = getattr(self.tool, "unconsumed_tail", b"")
        if left or not getattr(self.tool, "needs_input", True):
            return left
        piece = self.raw[self.at:self.at + 65536]
        self.at += len(piece)
        return piece


def used_flaws():
    """{number of a flaw attackers use: the day CISA put it on the list}"""
    d = json.loads(feed(KEV))
    out = {x["cveID"]: x["dateAdded"] if re.fullmatch(r"\d{4}-\d\d-\d\d", str(x.get("dateAdded"))) else "" for x in d["vulnerabilities"]}
    if not out or len(d["vulnerabilities"]) != d.get("count", len(d["vulnerabilities"])):
        raise ValueError("not complete")
    return out


def debian_fixes(raw, used, release):
    """{source package: {first version of this release with the fix: [flaws]}}. The list has three parts with an empty line in between: flaws, packages and names.
    A row is: package, number of the flaw, flags, version in unstable, all versions with the fix, of every release together."""
    own, flaws, out = re.compile(rf"[+~]deb{DEBIAN[release]}u\d"), [], {}
    lines = (x.decode("utf-8", "replace").rstrip("\n") for x in io.BufferedReader(Unpacked(raw, zlib.decompressobj())))
    if next(lines, "") != "VERSION 1":
        raise ValueError("not the format of Debian")
    for x in lines:
        if not x:
            break
        flaws.append(x.partition(",")[0])
    for x in lines:
        if not x:
            break
        name, i, flags, unstable, fixed = x.split(",", 4)
        fixed = fixed.split()
        # S: goes by source package. F: this release itself got a fix. Without F there is nothing to say about its versions
        if flaws[int(i)] not in used or flags[0] != "S" or flags[3] != "F" or "0" in fixed:
            continue
        if name == "linux":
            low = {}
            for v in sorted(fixed, key=deb_key, reverse=True):
                low[tuple(v.split(".")[:2])] = v
            first = list(low.values())
        else:
            first = [v for v in fixed if own.search(v)]
            first = [min([*first, *([unstable] if re.match(r"\d", unstable) else [])], key=deb_key)] if first else []
        for v in first:
            out.setdefault(name, {}).setdefault(v, set()).add(flaws[int(i)])
    if not flaws or not sum(1 for _ in lines):       # to the end, because only there it shows that nothing is missing
        raise ValueError("not the format of Debian")
    return {k: {v: sorted(x[v]) for v in sorted(x)} for k, x in out.items()}


def ubuntu_fixes(raw, used, release):       # the list is of one release already
    """{package: {first version with the fix: [flaws]}}. The list has notices with their flaws and tests; a test points to a version and to a list of packages.
    Kernels have another kind of test there and are left out."""
    tests, wants, rows, names, floor = {}, {}, [], {}, {}
    end = lambda s: (s or "").rpartition(":")[2]
    for _, x in xml.etree.ElementTree.iterparse(io.BufferedReader(Unpacked(raw, bz2.BZ2Decompressor()))):
        kind = x.tag.rpartition("}")[2]
        if kind == "definition":
            hit = {y.get("ref_id") for y in x.iter() if y.tag.endswith("}reference")} & set(used)
            for y in x.iter() if hit else ():
                if y.tag.endswith("}criterion"):
                    wants.setdefault(end(y.get("test_ref")), set()).update(hit)
        elif kind == "dpkginfo_test" and (hit := wants.get(end(x.get("id")))):
            a = {k: end(v) for y in x for k, v in y.items()}
            rows.append((hit, a["object_ref"], a["state_ref"]))
        elif kind == "dpkginfo_object":
            tests[end(x.get("id"))] = next((end(y.get("var_ref")) for y in x if y.get("var_ref")), "")
        elif kind == "dpkginfo_state":
            floor[end(x.get("id"))] = next((y.text for y in x if y.tag.endswith("}evr") and y.get("operation") == "less than"), None)
        elif kind == "constant_variable":
            names[end(x.get("id"))] = [y.text for y in x]
        if kind in ("definition", "dpkginfo_test", "dpkginfo_object", "dpkginfo_state", "constant_variable", "uname_test"):
            x.clear()
    if not names or not floor:
        raise ValueError("not the format of Ubuntu")
    first = {}      # a flaw that has a second notice: the first fix counts
    for hit, o, s in rows:
        for key in ((cve, n) for cve in hit for n in names.get(tests.get(o), ()) if floor.get(s)):
            first[key] = min(first.get(key, floor[s]), floor[s], key=deb_key)
    out = {}
    for (cve, n), v in first.items():
        out.setdefault(n, {}).setdefault(v, set()).add(cve)
    return {k: {v: sorted(x[v]) for v in sorted(x)} for k, x in out.items()}


def look_attacked():
    """Fetches what is needed for the releases in this cluster. What does not work out leaves the list of yesterday in place."""
    L, now = releases(), time.time()
    was = read_json(ATTACKED, {}).get("lists")
    lists = {k: v for k, v in was.items() if k in L} if isinstance(was, dict) else {}
    odd = (Fail, OSError, http.client.HTTPException, ValueError, LookupError, TypeError, AttributeError, zlib.error, EOFError, xml.etree.ElementTree.ParseError)
    begun = not way_conf()
    where = [KEV, *{FIXED[x.partition(":")[0]].format("x") for x in L}]
    with contextlib.suppress(*odd), own_way(where, "lists"):
        begun = True
        used = used_flaws()
        for rel in L:
            system, _, name = rel.partition(":")
            with contextlib.suppress(*odd):
                fix = {"debian": debian_fixes, "ubuntu": ubuntu_fixes}[system](feed(FIXED[system].format(name)), used, name)
                lists[rel] = {"at": now, "fix": fix, "since": {c: used[c] for x in fix.values() for L in x.values() for c in L if used[c]}}
    write_atomic(ATTACKED, json.dumps({"at": now if begun else now - 82800, "asked": L, "lists": lists}, separators=(",", ":")))


def attacked_loop():
    """Once a day, and when a release comes along that was not asked for yet. Without internet it stays quiet."""
    while True:
        time.sleep(300 * min(1, POLL))
        try:
            d, L = read_json(ATTACKED, {}), releases()
            if L and calm_config()["look_for_attacked"] and (time.time() - d.get("at", 0) > 86400 or set(L) - set(d.get("asked") or [])):
                look_attacked()
        except Exception:
            traceback.print_exc()


# -- the mark
def fixes_now():
    """{release: {package: {version: [flaws]}}}, or [versions] from before the flaws were kept. Only from lists that are fresh enough."""
    if not calm_config()["look_for_attacked"]:
        return {}
    d = read_json(ATTACKED, {}).get("lists")
    try:
        return {k: v["fix"] for k, v in d.items() if abs(time.time() - v["at"]) < ATTACK_OLD and v["fix"]}
    except (AttributeError, KeyError, TypeError):
        return {}


def closed(rel, src, name, old, new, fixes):
    """The numbers of the attacked flaws that this update closes, as far as the list has them."""
    fix = (fixes.get(rel) or {}).get(src if (rel or "").startswith("debian:") else name)
    return sorted({c for v in closes(src, old, new, fix) for c in fix[v]}) if src and old and new and isinstance(fix, dict) else []


ATTACK_SEEN = {}


def attacked(run, key, fixes):
    """{package: source package} of what waits on this machine and closes a flaw that is attacked now."""
    if not fixes:
        return {}
    path = LOGDIR / run / "packs" / f"{key.replace(':', '-')}.json"
    try:        # the overview asks this for every machine every few seconds, so only read it again when something changed
        stamp = (path.stat().st_mtime_ns, ATTACKED.stat().st_mtime_ns, *fixes)
        old = ATTACK_SEEN.get(path)
        if old and old[0] == stamp:
            return old[1]
        d, out = json.loads(path.read_text()), {}
        fix, source = fixes.get(d.get("rel")) or {}, d.get("src") or {}
        for name, was, new, _ in d["ready"] or []:
            src = source.get(name)
            if src and was and closes(src, was, new, fix.get(src if d["rel"].startswith("debian:") else name, ())):
                out[name] = src
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    if len(ATTACK_SEEN) > 5000:
        ATTACK_SEEN.clear()
    ATTACK_SEEN[path] = (stamp, out)
    return out


def attacked_in(st):
    """[(machine, [software])] of a run, for the reports."""
    fixes = fixes_now()
    rows = [(j, sorted(set(attacked(st["run"], j["key"], fixes).values()))) for j in st["jobs"]] if fixes and st.get("run") else []
    return [x for x in rows if x[1]]
