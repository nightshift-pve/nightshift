# ------------------------------------------------------------------ rest: nothing starts by itself
# One setting holds everything: periods with a ; in between, each 2026-12-24..2027-01-02 with an optional reason behind it.
# Without an end date a period lasts until someone resumes. It is in the file of the cluster, so every node knows it.
REST = re.compile(r"(\d{4}-\d\d-\d\d)\.\.(\d{4}-\d\d-\d\d)?(?: +(\S.*))?")
REST_KEEP, REST_MOST, REST_FAR = 60, 20, 730      # days a past period still counts for moving a round, how many at once, how many days ahead


def rests(text):
    """[(first day, last day or '', reason)]. ValueError if it is not right."""
    out = []
    for part in text.split(";") if text else []:
        m = REST.fullmatch(part.strip())
        if not m or time.strptime(m[1], "%Y-%m-%d") > time.strptime(m[2] or m[1], "%Y-%m-%d"):
            raise ValueError(part)
        out.append((m[1], m[2] or "", m[3] or ""))
    return out


def rest_text(periods):
    return ";".join(f"{a}..{b}" + (f" {why}" if why else "") for a, b, why in periods)


def day_after(day, n):
    y, m, d = map(int, day.split("-"))
    return time.strftime("%Y-%m-%d", time.localtime(time.mktime((y, m, d + n, 12, 0, 0, 0, 0, -1))))


def paused(cfg):
    """The period that is going on today, or None. With several at once: the one that lasts longest."""
    today = time.strftime("%Y-%m-%d")
    return max((r for r in rests(cfg["pause"]) if r[0] <= today and (not r[1] or today <= r[1])), key=lambda r: r[1] or "9", default=None)


def rest_view(cfg):
    now = paused(cfg)
    return now and {"until": now[1] or None, "why": now[2]}


def rest_until(b):
    return f"tot en met {day_name(time.mktime(time.strptime(b, '%Y-%m-%d')))}" if b else "tot iemand hervat"


def rest_line(now):
    """One line for the command line. The reason is somebody's own text and is never translated."""
    return Said(T(f"Het cluster is gepauzeerd {rest_until(now[1])}") + (f" ({now[2]})" if now[2] else "") + ".")


def rest_set(pause, until="", why=""):
    """Pauses the whole cluster now, or resumes. Returns what to write in the log."""
    load_config()           # a file that is not right is not ours to change
    today, path = time.strftime("%Y-%m-%d"), config_files()[0]
    try:
        old = path.read_text()
    except FileNotFoundError:
        old = T("# Instellingen van nightshift. Ook aan te passen in de webinterface.\n")
    with contextlib.suppress(OSError):
        if "pause" in toml(config_files()[1].read_text()):       # takes precedence here, so the button would do nothing
            raise Usage(f"deze node heeft een eigen rustperiode in {config_files()[1]}, haal die daar eerst weg")
    have = [r for r in rests(toml(old).get("pause", "")) if not r[1] or r[1] >= day_after(today, -REST_KEEP)]
    now = [r for r in have if r[0] <= today and (not r[1] or r[1] >= today)]
    keep = [r for r in have if r not in now]
    if pause:
        why = re.sub(r"[\x00-\x1f\x7f\s;]+", " ", why).strip()[:200]
        if until:
            try:
                good = REST.fullmatch(f"{until}..") and today <= time.strftime("%Y-%m-%d", time.strptime(until, "%Y-%m-%d")) <= day_after(today, REST_FAR)
            except ValueError:
                good = False
            if not good:
                raise Usage("kies een datum vanaf vandaag, bijvoorbeeld 2027-01-02")
        keep.append((min([today, *(r[0] for r in now)]), until, why))
    elif not now:
        raise Usage("het cluster is niet gepauzeerd")
    else:           # what is over stays known for a while: a round that fell in it moves to the first weekend after it
        keep += [(a, day_after(today, -1), why_) for a, _, why_ in now if a < today]
    new = toml_edit(old, {"pause": rest_text(sorted(keep)[-REST_MOST:]) or None})
    load_config({path: new})
    if path.exists():
        write_atomic(path.with_name(path.name + ".vorige"), old)
    write_atomic(path, new)
    if not pause and not home_node() and Round().r["on"]:
        round_kick()
    return f"cluster gepauzeerd {rest_until(until)}" + (f": {why}" if why else "") if pause else "cluster hervat"


def cmd_pause(argv):
    p = parser("pause")
    p.add_argument("until", nargs="?", default="")
    p.add_argument("--why", default="")
    a = p.parse_args(argv)
    log_line(rest_set(True, a.until, a.why))
    print(rest_line(paused(load_config())))
    print("Alleen controles gaan door. Zelf bijwerken kan gewoon. Weer aanzetten: nightshift resume")
    return 0


def cmd_resume(argv):
    parser("resume").parse_args(argv)
    log_line(rest_set(False))
    now = paused(load_config())
    print(rest_line(now) if now else "Hervat: de planning en de patchronde gaan weer door.")
    return 0


def log_line(text):
    """The same log as that of the web interface, for a choice made on the command line."""
    LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    line = json.dumps({"t": round(time.time()), "who": os.environ.get("SUDO_USER") or "root", "what": text, "bad": False, "ip": ""}, ensure_ascii=False)
    with open(WEB_LOG, "a", opener=lambda p, f: os.open(p, f, 0o600)) as f:
        f.write(line + "\n")
