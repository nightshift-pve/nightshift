# ------------------------------------------------------------------ helpers
def duration(text, name=""):
    m = re.fullmatch(r"\s*(\d+)\s*([smhdw]?)\s*", str(text))
    if not m:
        raise Usage(f"{name and name + ': '}ongeldige tijdsduur '{text}', gebruik bijvoorbeeld 30m, 24h of 7d")
    if len(m[1]) > 9 or (sec := int(m[1]) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[m[2]]) > 3650 * 86400:
        raise Usage(f"{name and name + ': '}te lange tijdsduur '{text}', hoogstens 3650d")
    return sec


def when(ts):
    t = time.localtime(ts)
    same = time.strftime("%Y%m%d", t) == time.strftime("%Y%m%d")
    return time.strftime("%H:%M" if same else "%d-%m %H:%M", t)


def clock(sec):
    sec = int(max(0, sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def write_atomic(path, text, sure=True):
    """The old file or the new one, never half of it. sure: also when the power goes right after it; without that a file can come back empty, and an empty list of what is
    held, turned off or paused looks just like: nothing."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident() % 100000}.tmp")       # two at the same time each have their own
    try:
        with tmp.open("w") as f:
            f.write(text)
            f.flush()
            if sure:
                os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def there(path):
    """When the service behind /etc/pve was killed the mount is still there but nobody answers, and up to Python 3.13 exists() then raises."""
    try:
        return path.exists()
    except OSError:
        return False


def config_files():
    out = []
    for base in (ETC_PVE, ETC):
        new, old = base / "nightshift.toml", base / "pve-update.toml"
        out.append(old if there(old) and not there(new) else new)
    return out


def toml(text):
    """Reads TOML; on Python before 3.11 (Proxmox VE 7) with a small reader of our own for what occurs here."""
    try:
        import tomllib
        return tomllib.loads(text)
    except ImportError:
        pass
    out = here = {}
    part = r'"(?:[^"\\]|\\.)*"|\'[^\']*\''
    path = rf"(?:[\w-]+|{part})(?:\s*\.\s*(?:[\w-]+|{part}))*"
    text = re.sub(rf"({part})|#[^\n]*", lambda m: m[1] or "", text)       # strip comments, not inside text
    text = re.sub(rf"({part})|=\s*\[(?:{part}|[^\]\"'])*\]", lambda m: m[1] or m[0].replace("\n", " "), text)     # list over several lines

    def value(v):
        if v[:3] in ("'''", '"""'):
            raise ValueError(v)
        if v[:1] == "'" and v[-1:] == "'":
            return v[1:-1]
        if v[:1] == "[":
            return [value(x) for x in re.findall(rf"{part}|[^\s,\[\]]+", v)]
        if not re.fullmatch(rf"{part}|-?\d+|true|false", v):
            raise ValueError(v)
        return json.loads(v)

    def down(d, names):
        for k in names:
            d = d.setdefault(k, {})
        return d

    def keys(text):
        return [value(k) if k[0] in "\"'" else k for k in re.findall(rf"{part}|[\w-]+", text)]
    for nr, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        m = re.fullmatch(rf"\[\s*({path})\s*\]", line)
        if m:
            here = down(out, keys(m[1]))
        elif line:
            m = re.fullmatch(rf"({path})\s*=\s*(.+)", line)
            try:
                *up, last = keys(m[1])
                down(here, up)[last] = value(m[2].strip())
            except (ValueError, TypeError, AttributeError):
                raise ValueError(f"regel {nr} klopt niet: {line[:60]}") from None
    return out


def one_test_days(data):
    """Up to 5.30 the patch round had its own number of days for the test group; now one value serves everything."""
    if isinstance(data.get("round"), dict) and "test_days" in data["round"]:
        data = {**data, "round": dict(data["round"])}
        data.setdefault("test_days", data["round"].pop("test_days"))
    return data


def new_run():
    """Name of a run. If one with that name already ended in this second, take the next second."""
    while (LOGDIR / (run := time.strftime("%Y%m%d-%H%M%S"))).exists():
        time.sleep(0.1)
    return run


def load_config(instead=None):
    """instead: {file: text}, to check a change before it is saved."""
    try:
        return read_config(instead)
    except BadConfig:
        raise
    except Usage as e:
        raise BadConfig(str(e)) from None


def pve_there():
    """Is the real /etc/pve there? Otherwise what is written lands in the empty folder underneath: it is gone after the mount, and Proxmox may not mount on it any more."""
    return there(ETC_PVE / ".members")


PATIENCE = {"most": 5, "until": 0}      # so many looks a second apart; and when it stayed away nobody waits for it again for ten seconds


def settings_text(which):
    """(file, what is in it), or None when there is no such file. The settings of the cluster are gone for a moment while Proxmox itself is updated;
    without them a run would leave out the pause, the snapshot and every machine that is set apart, so no answer is never read as: no settings."""
    why = ""
    for n in range(PATIENCE["most"]):
        if n:
            if time.time() < PATIENCE["until"]:
                break
            time.sleep(min(POLL, 1))
        was = which or pve_there()
        path = config_files()[which]
        try:
            return path, path.read_bytes()
        except FileNotFoundError:
            if which or was and pve_there():
                return path, None
            why = f"{ETC_PVE} is er nu niet"
        except OSError as e:
            why = e.strerror
    PATIENCE["until"] = time.time() + 10
    raise Usage(f"{path}: de instellingen zijn niet te lezen, er is niets gedaan: {why}")


def read_config(instead):
    cfg = dict(DEFAULTS)
    for which, path in enumerate(config_files()):
        if instead and path in instead:
            raw = instead[path].encode()
        else:
            path, raw = settings_text(which)
        if raw is None:
            continue
        try:
            data = one_test_days(toml(raw.decode()))
        except ValueError as e:
            raise Usage(f"{path}: {e}")
        if path == config_files()[0]:       # a newer Nightshift on another node may have written something in it, that is no reason to stop
            data = too_new(data)[0]
        for k, v in data.items():
            if k not in DEFAULTS:
                raise Usage(f"{path}: onbekende instelling '{k}'" + (f", bedoel je {near}?" if (near := like(k, DEFAULTS)) else ""))
            if type(v) is not type(DEFAULTS[k]):
                raise Usage(f"{path}: '{k}' heeft het verkeerde type")
            if k in ("machines", "ssh", "external"):        # per machine: the node adds to the cluster
                v = {**cfg[k], **{m: {**cfg[k].get(m, {}), **x} if isinstance(x, dict) and isinstance(cfg[k].get(m, {}), dict) else x for m, x in v.items()}}
            cfg[k] = v
    check_config(cfg)
    return cfg


def own_addresses():
    """Names and addresses of the Proxmox hosts themselves: never treat those as a guest."""
    out = {"localhost", socket.gethostname().lower(), "0.0.0.0"}
    try:
        for name, d in (json.loads((ETC_PVE / ".members").read_text()).get("nodelist") or {}).items():
            out |= {name.lower(), str(d.get("ip", "")).lower()}
    except (OSError, ValueError, AttributeError):
        pass
    return out | {f"{x}.local" for x in out}


def outside(text):
    """(user@address, address, port, tags) of a machine that is not in Proxmox, or None if it is not right. Never something ssh could read as an option."""
    m = re.fullmatch(r"((?:[A-Za-z0-9_][\w.-]*@)?)(\[[0-9A-Fa-f:]+\]|[A-Za-z0-9][\w.-]*)(?::(\d{1,5}))?((?: +[a-z0-9_][a-z0-9_.+-]*)*)", text, re.A) if isinstance(text, str) else None
    return (m[1] + m[2].strip("[]"), m[2].strip("[]"), m[3] or "", m[4].split()) if m and (not m[3] or 0 < int(m[3]) < 65536) else None


def check_config(cfg):
    for k in ("backup_max_age", "snapshot_keep", "log_keep", "timeout", "stall", "lock_wait", "wait_users_max", "rehearse_age"):
        duration(cfg[k], k)
    for k, least, text in (("stall", 60, "1m"), ("timeout", 300, "5m")):
        if POLL >= 1 and duration(cfg[k]) < least:
            raise Usage(f"{k} moet minstens {text} zijn")
    if cfg["no_safety_net"] not in ("backup", "skip", "continue"):
        raise Usage("no_safety_net moet backup, skip of continue zijn")
    if cfg["reboot"] not in ("never", "if-needed"):
        raise Usage("reboot moet never of if-needed zijn")
    if cfg["language"] not in LANGS:
        raise Usage("language moet en of nl zijn")
    if cfg["windows_source"] not in ("microsoft", "wsus"):
        raise Usage("windows_source moet microsoft of wsus zijn")
    if cfg["notify_when"] not in ("run", "problems", "all"):
        raise Usage("notify_when moet run, problems of all zijn")
    for where, c in [("", cfg), *((f"[machines.{k}]: ", v) for k, v in cfg["machines"].items())]:
        if where and (not isinstance(c, dict) or not (where[10:-3].isdigit() or where[10:-3].startswith("ext:"))):
            raise Usage(f"{where[:-2]} klopt niet, gebruik het nummer van een machine")
        for k, v in c.items():
            if where and (k not in OWN or type(v) is not type(DEFAULTS[k])):
                raise Usage(f"{where}'{k}' {'heeft het verkeerde type' if k in OWN else 'kan niet per machine'}")
        if c.get("external_backup", "off") != "off":
            duration(c["external_backup"], where + "external_backup")
        wrong = [str(x) for x in c.get("extras", []) if x not in (*EXTRAS, APPS)]
        if wrong:
            raise Usage(f"{where}onbekende extra '{wrong[0]}', kies uit: {', '.join((*EXTRAS, APPS))}" + (" of all" if not where and cfg.get("forced") else ""))
        for k in SOFT_LISTS:
            check_names(k, c.get(k, []), where)
        both = {*c.get("remove", [])} & {*c.get("ensure", [])}
        if both:
            raise Usage(f"{where}{min(both)} kan niet tegelijk weg moeten en overal moeten staan")
        for k in ("before", "after"):
            if len(c.get(k, "")) > 4000 or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", c.get(k, "")):
                raise Usage(f"{where}{k} is te lang of bevat een vreemd teken")
        if c.get("must_work") and not where:
            raise Usage("must_work kan alleen per machine, onder [machines.NUMMER]")
        if c.get("gateway") and not where[10:-3].isdigit():
            raise Usage(f"{where}gateway kan alleen per machine van Proxmox, onder [machines.NUMMER]")
        work_check(c.get("must_work", []), where)
    round_check(cfg["round"])
    if wrong := [str(x) for x in cfg["rehearse_sources"] if not isinstance(x, str) or ":" not in x or not GATE_NAME.fullmatch(x)]:
        raise Usage(f"rehearse_sources: '{wrong[0]}' klopt niet, geef naam:poort in kleine letters")
    if wrong := [str(x) for x in cfg["gateway_sources"] if not isinstance(x, str) or ":" not in x or not GATE_NAME.fullmatch(x)]:
        raise Usage(f"gateway_sources: '{wrong[0]}' klopt niet, geef naam:poort in kleine letters")
    if not 0 <= cfg["test_days"] <= 60:
        raise Usage("test_days moet tussen 0 en 60 liggen")
    if not 0 <= cfg["retries"] <= 10:
        raise Usage("retries moet tussen 0 en 10 liggen")
    for k in ("parallel", "parallel_check", "max_failures"):
        if cfg[k] < 1:
            raise Usage(f"{k} moet minstens 1 zijn")
    if cfg["max_removals"] < 0:
        raise Usage("max_removals kan niet onder 0")
    try:
        rests(cfg["pause"])
    except ValueError:
        raise Usage("pause moet twee datums zijn, bijvoorbeeld 2026-12-24..2027-01-02") from None
    if not re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)?", cfg["backup_storage"]):
        raise Usage("backup_storage is geen geldige naam van een storage")
    for vm, dest in cfg["ssh"].items():     # must never be read as an ssh option
        if not isinstance(dest, str) or not re.fullmatch(r"([A-Za-z0-9_][\w.-]*@)?[A-Za-z0-9\[][\w.:\]-]*", dest) or not vm.isdigit():
            raise Usage(f"[ssh]: gebruik \"nummer\" = \"gebruiker@adres\", dit klopt niet: {vm} = {dest}")
        host = dest.rpartition("@")[2].strip("[]").lower()
        if host in own_addresses() or host.startswith(("127.", "::ffff:")) or re.fullmatch(r"\d+|[0:]+1?|0x[0-9a-f.x]+", host):
            raise Usage(f"[ssh]: {dest} is een Proxmox-host, geen guest")
    for name, dest in cfg["external"].items():
        if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,62}", name) or name.isdigit() or not outside(dest):
            raise Usage(f"[external]: gebruik naam = \"gebruiker@adres\", dit klopt niet: {name} = {dest}")
        host = outside(dest)[1].lower()
        if host in own_addresses() or host.startswith(("127.", "::ffff:")) or re.fullmatch(r"\d+|[0:]+1?|0x[0-9a-f.x]+", host):
            raise Usage(f"[external]: {name} is een Proxmox-host, die staat er al bij")
    if re.search(r"[\x00-\x1f\x7f]", cfg["notify"]):
        raise Usage("notify bevat een vreemd teken")
    cmk_check(cfg["checkmk"])
    if cfg["notify"] and not re.match(r"(mail:.+|(ntfy|webhook):https?://.+)$", cfg["notify"]):
        raise Usage("notify moet beginnen met mail:, ntfy:https:// of webhook:https://")
    if not cfg["notify"].startswith("mail:") and re.search(r"\s", cfg["notify"]):
        raise Usage("notify: in een adres mag geen spatie staan")
    if cfg["notify"].startswith("mail:") and (bad := [x for x in addresses(cfg["notify"][5:]) if not ADDRESS.fullmatch(x) and not re.fullmatch(r"\w[\w.-]*", x)] or not addresses(cfg["notify"][5:]) and [""]):
        raise Usage(f"notify: '{bad[0]}' is geen mailadres")
    mail_check(cfg["mail"])
