# ------------------------------------------------------------------ since when a security update has been waiting
# Only kept while this cluster is linked with a central overview, for its report. One small file per machine in the shared folder, so another node
# goes on with it. What is not certain is None: a date that is too late would make waiting long look good.
WAITING = ETC_PVE / "priv/nightshift-waiting"
WAIT_MOST, WAIT_KEEP = 500, 35 * 86400          # names per machine; placed updates are kept this long, because a snapshot can bring them back


def wait_name(n):
    """Windows gives the same update another name every month: 2026-01 Cumulative Update for ..., (20348.3091). It is still waiting then, so without the month and
    the build. Names of packages have no spaces and stay as they are."""
    return re.sub(r"^\d{4}-\d\d | \([\d.]+\)$", "", n)


def wait_file(key):
    return WAITING / f"{key.replace(':', '-')}.json"


def wait_read(key):
    """{wait: {name: [since, source]}, done: {name: [since, old, new, placed at, source]}, sure}. None if there is nothing yet."""
    f = wait_file(key)
    if not f.exists():
        return None
    d = read_json(f, {})
    good = lambda x, n: {k: v for k, v in x.items() if isinstance(v, list) and len(v) == n} if isinstance(x, dict) else {}
    names = lambda x: {wait_name(k): v for k, v in x.items()}        # up to and including 5.43 the month was still in it
    return {"wait": names(good(d.get("wait"), 2)), "done": names(good(d.get("done"), 5)), "sure": d.get("sure") is True}


def wait_before(key, run):
    """The first time: what the logs of earlier runs still know. Waiting in all of them, or no logs at all, means it may be longer still."""
    L = [p for d in sorted(LOGDIR.glob("20*-*"), reverse=True) if d.name != run and (p := packs(d.name, key)) and p["ready"] is not None]
    out = {wait_name(x["n"]): [None, ""] for x in L[0]["ready"] if x["s"]} if L else {}
    open_ = set(out)
    for newer, p in zip(L, L[1:]):
        for n in open_ - {wait_name(x["n"]) for x in p["ready"] if x["s"]}:
            out[n][0] = int(newer["at"])
            open_.discard(n)
    return {"wait": out, "done": {}, "sure": bool(L)}


def wait_note(key, run, ready, done, src):
    """After every look at a machine. Returns {name: [since, source]} of the security updates that were placed."""
    if not LINK_FILE.exists():
        return {}
    names = {x[0]: wait_name(x[0]) for x in done or []}
    ready, done = ([[wait_name(x[0]), *x[1:]] for x in L] if L is not None else None for L in (ready, done))
    was, now = wait_read(key), int(time.time())
    d = was or wait_before(key, run)
    wait, gone = dict(d["wait"]), {n: x for n, x in d["done"].items() if isinstance(x[3], int) and now - x[3] < WAIT_KEEP}
    for n, old, new, sec in done or []:
        if not sec or not new:
            continue
        w, g = wait.pop(n, None), gone.get(n)
        if w:
            gone[n] = [w[0], old, new, now, w[1] or src.get(n, "")]
        elif not g or new != g[2] and (not old or old != g[1]):      # not from an earlier part of this run: placed without ever having been seen waiting. Windows has no old version
            gone[n] = [None, old, new, now, src.get(n, "")]
    if ready is not None:
        fresh = {}
        for n, old, new, sec in ready:
            if sec and n in wait:
                fresh[n] = [wait[n][0], src.get(n, "")]
            elif sec and n in gone and (new == gone[n][2] or old and old == gone[n][1]):        # it was undone, so it never stopped waiting
                fresh[n] = [gone.pop(n)[0], src.get(n, "")]
            elif sec:
                fresh[n] = [now if d["sure"] else None, src.get(n, "")]
        wait = fresh
    sure = len(wait) <= WAIT_MOST and (d["sure"] or ready is not None)
    placed = {n: [gone[n][0], gone[n][4]] for n, _, new, sec in done or [] if sec and new and n in gone}
    d = {"wait": dict([*wait.items()][:WAIT_MOST]), "done": dict([*gone.items()][-WAIT_MOST:]), "sure": sure}
    if d != was and pve_there():
        WAITING.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_atomic(wait_file(key), json.dumps(d, separators=(",", ":"), ensure_ascii=False))
    return {n: placed[x] for n, x in names.items() if x in placed}


def wait_tidy(inv):
    """Machines that no longer exist."""
    keep = {wait_file(g["key"]).name for g in inv}
    for f in WAITING.glob("*.json"):
        with contextlib.suppress(OSError):
            if f.name not in keep and time.time() - f.stat().st_mtime > WAIT_KEEP:
                f.unlink()
