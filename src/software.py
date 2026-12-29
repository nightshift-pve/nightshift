# ------------------------------------------------------------------ software
SOFT_NAME = re.compile(r"[a-z0-9][a-z0-9+._-]{0,79}\*?")


def check_names(what, names, where=""):
    for x in names:
        if not isinstance(x, str) or not SOFT_NAME.fullmatch(x) or len(x.rstrip("*")) < 2:
            raise Usage(f"{where}{what}: '{x}' is geen naam van software, zie: nightshift software")
        if what == "remove" and protected(x):
            raise Usage(f"{where}{x} is beschermd en kan niet worden verwijderd")
        if what == "ensure" and x.endswith("*"):
            raise Usage(f"{where}ensure: '{x}' kan niet, noem het hele pakket")


def protected(name):
    """The same list the agent itself guards."""
    return bool(re.search(re.search(r"^STAY='(.*)'$", AGENT_SH, re.M)[1], name))


def soft_id(name, win=False):
    """One name for the same program: 'Zabbix Agent (64-bit)' and zabbix-agent are equal."""
    s = name.lower().strip()
    if win:
        s = re.sub(r"\([^)]*\)", " ", s)
        s = re.sub(r"\b(v(ersion|ersie)?\s*)?\d+(\.\d+)+\S*|\b(x64|x86|amd64|win64|(32|64)[- ]?bit)\b", " ", s)
        s = re.sub(r"[^a-z0-9+.]+", "-", s).strip("-.")[:80].rstrip("-.")
    else:
        s = s.partition(":")[0]
    return s


def soft_match(name, wanted):
    return any(name.startswith(w[:-1]) if w.endswith("*") else name == w for w in wanted)


def soft_away(name, wanted):
    """For removal: 'zabbix' is zabbix-agent too, but never another part such as the server."""
    return soft_match(name, wanted) or re.sub(r"-(agent\d?|minion)$", "", name) in wanted


def soft_seen():
    """{number: {"t": time, "win": bool, "p": [[id, name, chosen by hand]]}} from the latest checks."""
    try:
        d = json.loads((LOGDIR / "software.json").read_text())
        return {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("p"), list)}
    except (OSError, ValueError, AttributeError):
        return {}


def soft_table(inv, names=None):
    """{id: {"own": chosen by hand, "on": [numbers], "as": names in Windows}}"""
    out = {}
    for key, m in inv.items():
        if names is not None and key not in names:
            continue
        for sid, name, own in m["p"]:
            x = out.setdefault(sid, {"own": False, "on": [], "as": set()})
            x["own"] |= bool(own)
            if key not in x["on"]:
                x["on"].append(key)
            if m.get("win"):
                x["as"].add(name)
    return out


# End of regular security updates. Windows: build number, with a date per edition.
EOL = {"wheezy": "2018-05-31", "jessie": "2020-06-30", "stretch": "2022-06-30", "buster": "2024-06-30",
       "bullseye": "2026-08-31", "bookworm": "2028-06-30", "trusty": "2019-04-30", "xenial": "2021-04-30",
       "bionic": "2023-05-31", "focal": "2025-05-31", "jammy": "2027-05-31", "noble": "2029-05-31",
       "resolute": "2031-04-30", "oracular": "2025-07-31", "plucky": "2026-01-31", "questing": "2026-07-31",
       **dict.fromkeys(("eoan", "groovy", "hirsute", "impish", "kinetic", "lunar", "mantic"), "2024-07-31")}
EOL_WIN = {"server": {"9200": "2023-10-10", "9600": "2023-10-10", "14393": "2027-01-12", "17763": "2029-01-09",
                      "20348": "2031-10-14", "26100": "2034-11-14"},
           "client": {"22000": "2023-10-10", "22621": "2024-10-08", "22631": "2025-11-11", "26100": "2026-10-13",
                      "26200": "2027-10-12"},
           "enterprise": {"22000": "2024-10-08", "22621": "2025-10-14", "22631": "2026-11-10", "26100": "2027-10-12",
                          "26200": "2028-10-10"},
           "ltsc": {"14393": "2026-10-13", "17763": "2029-01-09", "19044": "2027-01-12"}}
EOL_HOST = {"stretch": "2020-07-31", "buster": "2022-07-31", "bullseye": "2024-07-31", "bookworm": "2026-08-31"}
MONTHS = ("januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
          "november", "december")


NEXT = {"bullseye": ("Debian", "11", "12"), "bookworm": ("Debian", "12", "13"), "jammy": ("Ubuntu", "22.04", "24.04")}      # what 'nightshift upgrade' can do, and where it leads


def end_of_life(d, host=False, now=None):
    """Message when this system no longer gets security updates, or will stop getting them within half a year."""
    ver, kind = d.get("ver", ""), d.get("kind", "")
    alpine = re.match(r"3\.(\d+)\.\d+$", ver) if d.get("family") == "alpine" else None
    if re.fullmatch(r"20\d\d-\d\d-\d\d", d.get("end", "")):       # Fedora, Rocky and AlmaLinux say it themselves
        end = d["end"]
    elif kind:
        end = EOL_WIN.get(kind, {}).get(ver)
        if not end and kind in ("client", "enterprise") and ver.isdigit() and int(ver) <= 19045:
            end = "2025-10-14"
    elif alpine:    # 3.22 runs until May 2027 and a new one follows every half year
        n = 2027 * 12 + 4 + (int(alpine[1]) - 22) * 6
        end = f"{n // 12}-{n % 12 + 1:02d}-01"
    else:
        end = (EOL_HOST if host else EOL).get(ver)
    if not end:
        return None
    t = time.strptime(end, "%Y-%m-%d")
    name = re.sub(r"^Microsoft |GNU/Linux ", "", d.get("pretty", "") or ver)[:60]
    if host:
        name = "Proxmox op Debian " + ver
    month, left = f"{MONTHS[t.tm_mon - 1]} {t.tm_year}", time.mktime(t) - (now or time.time())
    if left < 0:
        return f"deze versie ({name}) krijgt geen gewone beveiligingsupdates meer sinds {month}: plan een upgrade"
    return f"deze versie ({name}) krijgt nog updates tot {month}: plan een upgrade" if left < 180 * 86400 else None


def join_names(names):
    names = list(names)
    return " en ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
