# ------------------------------------------------------------------ machines outside Proxmox: a backup of your own, and an account that may do little
EXT_FILE = ETC_PVE / "nightshift-external.json"      # {name: {"at": when, "by": who, "to": address}}, the same on all nodes
EXT_USER = "nightshift"
OWN_SIG = LOGDIR / "nightshift.sig"
# Runs as root on the machine. The home folder belongs to root, so the account cannot give itself another key or command.
EXT_SETUP = r"""set -e
umask 022
no() { echo "error=$1"; exit 1; }
[ "$(id -u)" = 0 ] || no root
command -v sudo >/dev/null 2>&1 || no sudo
U=nightshift H=/home/nightshift L=/usr/local/lib/nightshift D=/var/lib/pve-update
if id "$U" >/dev/null 2>&1; then [ -e "$L/door" ] || no taken
elif command -v useradd >/dev/null 2>&1; then useradd -r -M -d "$H" -s /bin/sh -p '*' "$U"
elif [ "$(uname -s)" = FreeBSD ]; then pw useradd "$U" -d "$H" -s /bin/sh -w no -c Nightshift
else adduser -S -D -H -h "$H" -s /bin/sh "$U"; sed -i "s/^$U:!:/$U:*:/" /etc/shadow; fi
S=/etc/sudoers.d; [ -d "$S" ] || S=/usr/local/etc/sudoers.d
[ -d "$S" ] || no sudo
mkdir -p "$L" "$D" "$H/.ssh"
T=$(mktemp -d "$L/new.XXXXXX")
trap 'rm -rf "${T:?}"' EXIT
@@FILES@@
sh -n "$T/door"
sh -n "$T/agent.sh"
printf 'Defaults:%s !requiretty\n%s ALL=(root) NOPASSWD: %s/door\n' "$U" "$U" "$L" >"$T/sudoers"
if command -v visudo >/dev/null 2>&1; then visudo -cf "$T/sudoers" >/dev/null || no sudo; fi
chmod 755 "$T/door"
chmod 440 "$T/sudoers"
rm -f /usr/local/lib/nightshift/*.pub
mv -f "$T"/*.pub "$T/version" "$L/"
mv -f "$T/agent.sh" "$D/agent.sh"
mv -f "$T/door" "$L/door"
mv -f "$T/keys" "$H/.ssh/authorized_keys"
mv -f "$T/sudoers" "$S/nightshift"
chown -R 0:0 "$H" "$L"
chmod 755 "$H" "$H/.ssh"
chmod 644 "$H/.ssh/authorized_keys"
if command -v restorecon >/dev/null 2>&1; then restorecon -R "$H" "$S/nightshift" 2>/dev/null || :; fi
echo done=1
"""
EXT_NO = {"root": "dat moet als root, of met een gebruiker die sudo mag zonder wachtwoord",
          "sudo": "sudo ontbreekt op de machine, installeer dat eerst",
          "taken": f"er is op de machine al een andere gebruiker {EXT_USER}"}
# Takes the keys of these nodes away from the account that was used until now; other keys stay. Also on a full disk: half a file would lock everybody out
EXT_CLOSE = r"""f=$HOME/.ssh/authorized_keys
[ -f "$f" ] || exit 0
[ ! -L "$f" ] || f=$(readlink -f "$f")
rest() { awk -v k="@@KEYS@@" 'BEGIN {n = split(k, w, " ")} {for (i = 1; i <= n; i++) if (index($0, w[i])) next; print}' "$f"; }
cp -p "$f" "$f.nightshift" && cp -p "$f" "$f.new" && rest >"$f.new" && [ "$(rest)" = "$(cat "$f.new")" ] && mv -f "$f.new" "$f" && exit 0
rm -f "$f.new"
exit 1
"""


def ext_place(text):
    """The address without the account: whoever comes in differently still finds the same machine."""
    x = outside(text)
    return f"{x[1]}:{x[2]}" if x else ""


def ext_notes():
    return {k: v for k, v in read_json(EXT_FILE, {}).items() if isinstance(v, dict)}


def ext_confirmed(name, text, notes=None):
    """When someone last said there is a backup of this machine; 0 = never, or that was another machine."""
    d = (ext_notes() if notes is None else notes).get(name, {})
    at = d.get("at")
    return min(at, time.time()) if d.get("to") == ext_place(text) and type(at) in (int, float) else 0


def ext_old(at, most):
    """Is a backup from then too long ago to update?"""
    return most != "off" and (not at or time.time() - at > duration(most))


def ext_limit(cfg, key):
    return (cfg["machines"].get(key) or {}).get("external_backup", cfg["external_backup"])


def ext_confirm(names, by, on=True):
    """Remembers that there is a backup now, or takes that back."""
    known, d = outsiders(), ext_notes()
    for n in names:
        d.pop(n, None)
        if on:
            d[n] = {"at": int(time.time()), "by": by, "to": ext_place(known[n])}
    try:
        write_atomic(EXT_FILE, json.dumps({k: v for k, v in d.items() if k in known}))
    except OSError as e:
        raise Fail(f"dat is niet te bewaren in {ETC_PVE}: {e.strerror}") from None


def ext_address(name, text):
    """Puts another address, or other tags, with this machine in the settings."""
    for path in reversed(config_files()):
        try:
            if name not in (toml(path.read_text()).get("external") or {}):
                continue
        except FileNotFoundError:
            continue
        settings_write(lambda now: {"external": {**(now.get("external") or {}), name: text}}, path)
        return
    raise Fail("onbekende fout")


def own_release():
    """(this program, its signature); only when this is a released version that nobody changed."""
    raw = Path(__file__).read_bytes()
    if version_in(raw.decode("utf-8", "replace")) != VERSION:
        raise Fail("Nightshift is net zelf bijgewerkt")
    with contextlib.suppress(OSError):
        if signed(raw, sig := OWN_SIG.read_bytes()):
            return raw, sig
    with own_way((RELEASES, *GITHUB_NAMES), "version"):
        code, _, sig = from_github(f"download/v{VERSION}/nightshift.sig", GitHubHop, 1000)
    if code != 200 or not signed(raw, sig):
        raise Fail(f"versie {VERSION} op deze node heeft geen handtekening")
    with contextlib.suppress(OSError):
        OWN_SIG.write_bytes(sig)
    return raw, sig


def ext_keys(cl):
    """The public keys of all nodes: a run can start on any of them."""
    keys, off = [], []
    for n in cl.nodes.values():
        r = n.run(["sh", "-c", "cat /root/.ssh/id_*.pub"], timeout=20) if n.online else None
        found = re.findall(r"^((?:ssh|ecdsa|sk)-[\w@.-]+ [A-Za-z0-9+/=]{40,})(?: .*)?$", r.out, re.M) if r else []
        keys += found
        if not found:
            off.append(n.name)
    return list(dict.fromkeys(keys)), off


def ext_script(keys):
    files = {"door": DOOR_SH.lstrip("\n"), "agent.sh": agent_source(), "version": VERSION + "\n",
             "keys": "".join(f'restrict,command="exec sudo -n /usr/local/lib/nightshift/door \\"$SSH_ORIGINAL_COMMAND\\"" {k} nightshift\n' for k in keys),
             **{f"{i}.pub": "-----BEGIN PUBLIC KEY-----\n" + "\n".join(textwrap.wrap(k, 64)) + "\n-----END PUBLIC KEY-----\n" for i, k in enumerate(SIGNERS)}}
    return EXT_SETUP.replace("@@FILES@@", "\n".join(f"cat >\"$T/{n}\" <<'NIGHTSHIFT_END'\n{t}NIGHTSHIFT_END" for n, t in files.items()))


def ext_ssh(text, command, data):
    """By hand, at the keyboard: ssh may ask for a password here."""
    to, _, port, _ = outside(text)
    try:
        r = subprocess.run(["ssh", "-a", "-x", "-T", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new", *(["-p", port] if port else []), to, command],
                           input=data, stdout=subprocess.PIPE, text=True, errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        raise Fail("de machine antwoordt niet") from None
    return r.returncode, r.stdout


def ext_setup(cl, g, a):
    keys, off = ext_keys(cl)
    if not keys:
        raise Fail("deze node heeft geen SSH-sleutel, maak er een met: ssh-keygen")
    script = ext_script(keys)
    if a.print:
        print(Said(script), end="")       # a script, not a text to translate
        return 0
    was = cl.cfg["external"][g.name].split()[0]
    host = was.rpartition("@")[2]
    via = a.via or (f"root@{host}" if was.startswith(EXT_USER + "@") else was)
    if not outside(via):
        raise Usage(f"'{via}' is geen adres, gebruik bijvoorbeeld root@{host}")
    code, out = ext_ssh(via, "sh -s" if via.startswith("root@") or "@" not in via else "sudo -n sh -s", script)
    if "done=1" not in out.splitlines():
        why = re.search(r"^error=(\w+)$", out, re.M)
        raise Fail(EXT_NO[why[1]] if why and why[1] in EXT_NO else f"het account is niet gemaakt via {via} (code {code})")
    new = " ".join([f"{EXT_USER}@{host}", *g.marks])
    t = Outside(cl, g.name, new)
    try:
        t.refresh_status()
        if t.door != VERSION or "family=" not in (r := t.agent("probe")).out:
            raise Skip("de machine laat Nightshift daar niet mee binnen" if t.door != VERSION else r.error)
    except Skip as e:
        raise Fail(f"het account is gemaakt maar werkt nog niet, aan de instellingen is niets veranderd: {e}") from None
    ext_address(g.name, new)
    print(f"{g.name} gebruikt nu het account {EXT_USER}, dat alleen Nightshift mag starten.")
    if off:
        print(f"Nog zonder sleutel: {', '.join(off)}. Geef dit commando nog eens als die er zijn.")
    if a.close_old:
        code, _ = ext_ssh(via, "sh -s", EXT_CLOSE.replace("@@KEYS@@", " ".join(k.split()[1] for k in keys)))
        print(f"De oude toegang via {via} is weg." if not code else f"De oude toegang via {via} is niet weggehaald (code {code}).")
    else:
        print(f"De oude toegang via {via} bestaat nog. Weghalen: nightshift external setup {g.name} --via {via} --close-old")
    return 0


def cmd_external(argv):
    p = parser("external")
    p.add_argument("what", nargs="?", choices=("confirm", "setup"))
    p.add_argument("names", nargs="*")
    p.add_argument("--undo", action="store_true")
    p.add_argument("--via", default="")
    p.add_argument("--close-old", action="store_true")
    p.add_argument("--print", action="store_true")
    a = p.parse_intermixed_args(argv)
    cl = Cluster(cfg := load_config())
    mine = {g.name: g for g in cl.guests if g.kind == "ext"}
    if not mine:
        raise Usage("er zijn geen machines buiten Proxmox ingesteld, zie: nightshift help external")
    names = [n[4:] if n.startswith("ext:") else n for n in a.names]
    if a.what == "confirm" and names == ["all"]:
        names = list(mine)
    if wrong := [n for n in names if n not in mine]:
        raise Usage(f"'{wrong[0]}' is geen machine buiten Proxmox, kies uit: {', '.join(mine)}")
    if a.what and not names:
        raise Usage(f"noem de machine, bijvoorbeeld: nightshift external {a.what} {next(iter(mine))}")
    if a.what == "confirm":
        ext_confirm(names, os.environ.get("SUDO_USER") or "root", not a.undo)
        print(f"Bevestiging ingetrokken: {', '.join(names)}" if a.undo else f"Backup bevestigd: {', '.join(names)}")
        return 0
    if a.what == "setup":
        if len(names) > 1:
            raise Usage("dat gaat met één machine tegelijk")
        return ext_setup(cl, mine[names[0]], a)

    def look(g):
        at = ext_confirmed(g.name, cfg["external"][g.name])
        try:
            g.refresh_status()
            m = re.search(r"^saved=(\d+)$", g.agent("probe").out, re.M)
            return "beperkt account" if g.door else "volledige toegang", max(at, time.time() - int(m[1])) if m else at
        except Skip:
            return "niet bereikbaar", at
    with ThreadPoolExecutor(8) as pool:
        for g, (way, at) in zip(mine.values(), pool.map(look, mine.values())):
            old = ext_old(at, ext_limit(cfg, g.key))
            print(Said(f"{g.name:<22}{T(way):<20}backup: " + (f"{when(at)}{', ' + T('te lang geleden') if old else ''}" if at else T("niet bevestigd" if old else "niet nodig"))))
    return 0
