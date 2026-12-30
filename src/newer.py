# ------------------------------------------------------------------ a new version of Nightshift itself
# Only versions that were released, never the source code as it is at this moment: that may be half finished.
RELEASES = os.environ.get("PVU_RELEASES", "https://github.com/nightshift-pve/nightshift/releases")
NEWER = LOGDIR / "nieuwste.json"
VERSION_RE = r"\d{1,3}(?:\.\d{1,3}){1,2}"
# The public half of the key that every released version is signed with; the same as release.pub in the repository. The other half is not on
# GitHub, so whoever gets in there still cannot make a version that installs itself. A second key can be added here, on a line
# of its own, before changing to it. door.sh takes them over from here, so leave this name and this way of writing as they are.
SIGNER_KEYS = r'''
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAvM2tQcwA9jEQC+HLJFPDsSgnKVRpn0iI+HJ4epLdvhZ2nTclzu4W95nQp5RuJG6lxswPIbHyMZsWfaw36CSTyvQLKmEUwgVcMc9ienQeu4uoWZ8A8YUUcc53xMgZtPk1n8wYxPyzF2tub4vcVaHWG7Ky+A/y3MncvkLZVZWpFhdxqbi47Mzrlt+mZcGt/48P5yTsGLMiXpYNJ13NI+bQCzJM52soY4FgbG54qJALdv0xidpnrKCf35uEn2QsvTHfSsBhi2e1OPtYl0eb+0/qPT1iZIpXv6RbomgLuwYRvAQWQidogViz7yauL+bscgMv0M1bKW2Sp+Pc52QcIeCR0ruxCYEv5+yG+K83S6YJvsB8e83JmwAyBzOWCZRA4hyI9Nt7ZydOibBIHtcrxCEobUpmCIqJY7JwAyyfalFlv75kw8PkaCoiYjkMRnbTmkz++RupB1YTdffDWeM2IAHNuNhnBLEHWyY0yE6C7X7ne4rzFG2xhsm6qlqSeoeyAIiPAgMBAAE=
'''
SIGNERS = os.environ.get("PVU_SIGNER", SIGNER_KEYS).split()
RSA_SIZE = 384              # 3072 bits


def version_key(v):
    return tuple(int(x) for x in (v.split(".") + ["0", "0"])[:3])


class NoHop(urllib.request.HTTPRedirectHandler):
    """Where it points to is the answer."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHubHop(urllib.request.HTTPRedirectHandler):
    """GitHub keeps the files themselves somewhere else, but always encrypted and always at GitHub."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u, own = urllib.parse.urlsplit(newurl), urllib.parse.urlsplit(RELEASES)
        host = u.hostname or ""
        if (u.scheme, u.netloc) != (own.scheme, own.netloc) and not (u.scheme == "https" and (host == "github.com" or host.endswith(".githubusercontent.com"))):
            raise Fail(f"GitHub verwijst door naar {host}, dat klopt niet")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def from_github(path, hop, most=0, place=None):
    """Returns (code, headers, content). Nothing about this cluster goes along, not even the version."""
    url = f"{place or RELEASES}/{path}"
    host = urllib.parse.urlsplit(url).hostname
    try:
        with opener(url, hop).open(urllib.request.Request(url, headers={"User-Agent": "Nightshift"}), timeout=20) as a:
            raw = a.read(most + 1) if most else b""
            if len(raw) > most:
                raise Fail("het bestand op GitHub is te groot")
            return a.status, a.headers, raw
    except urllib.error.HTTPError as e:
        return e.code, e.headers, b""
    except urllib.error.URLError as e:
        raise Fail(f"geen antwoord van {host}: {e.reason}") from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise Fail(f"geen antwoord van {host}: {e}") from None


def moved(code, to):
    """The releases got another address at GitHub, because the project has another name or owner there. Gives that address, or None. Nobody has to be
    believed for this: what is placed has our signature, wherever it comes from. GitHub leads on the files themselves, see GitHubHop."""
    u = urllib.parse.urlsplit(RELEASES)
    found = code in (301, 308) and re.fullmatch(rf"({re.escape(f'{u.scheme}://{u.netloc}')}(?:/[\w.-]+){{1,3}})/latest", to, re.A)
    return found[1] if found else None


def look_newer():
    """Which version was released last? Remembers the answer."""
    was = read_json(NEWER, {})
    out = {"at": time.time(), "version": was.get("version"), "error": ""}
    try:
        with own_way((RELEASES, *GITHUB_NAMES), "version"):
            place = RELEASES
            for _ in range(4):
                code, head, _ = from_github("latest", NoHop, place=place)
                to = head.get("Location") or ""
                if not (new := moved(code, to)):
                    break
                place = new
        found = re.fullmatch(re.escape(place) + f"/tag/v({VERSION_RE})", to)
        if found:
            out["version"] = found[1]
        elif code >= 400:
            raise Fail(f"GitHub antwoordt met {code}")
        elif to in ("", place, place + "/"):
            out["version"] = None
        else:           # a sign-in page or a proxy
            raise Fail("GitHub is hier niet te bereiken, er komt een andere pagina terug")
    except Fail as e:
        out["error"] = str(e)
    write_atomic(NEWER, json.dumps(out))
    return out


def newer_version():
    """The version that can be placed, or None."""
    v = read_json(NEWER, {}).get("version")
    return v if isinstance(v, str) and re.fullmatch(VERSION_RE, v) and version_key(v) > version_key(VERSION) else None


def newest_shown(d):
    """For the page: when we looked, what went wrong, and what is newer than this."""
    return {"at": d.get("at"), "error": T(d.get("error") or ""), "version": newer_version(), "page": f"{RELEASES}/latest"}


def signed(raw, sig):
    """RSA with SHA-256 (PKCS#1 v1.5), as made by: openssl dgst -sha256 -sign. Compares the whole block, so there is nothing to get around."""
    want = b"\0" + bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(raw).digest()
    want = b"\0\1" + b"\xff" * (RSA_SIZE - 2 - len(want)) + want
    for key in SIGNERS:
        der = base64.b64decode(key)
        n, s = int.from_bytes(der[-RSA_SIZE - 5:-5], "big"), int.from_bytes(sig, "big")
        if len(sig) == RSA_SIZE and s < n and pow(s, 65537, n).to_bytes(RSA_SIZE, "big") == want:
            return True
    return False


def fetch_newer(version):
    """The released file, only if it is whole, signed by us, and really is that version."""
    with own_way((RELEASES, *GITHUB_NAMES), "version"):
        return fetch_release(version)


def fetch_release(version):
    code, _, sums = from_github(f"download/v{version}/nightshift.sha256", GitHubHop, 1000)
    want = re.match(rb"[0-9a-f]{64}\b", sums)
    if code != 200 or not want:
        raise Fail(f"versie {version} staat niet compleet op GitHub, probeer het later opnieuw")
    code, _, raw = from_github(f"download/v{version}/nightshift", GitHubHop, UPLOAD_MAX)
    if code != 200 or hashlib.sha256(raw).hexdigest().encode() != want[0]:
        raise Fail("het bestand kwam beschadigd binnen, er is niets veranderd")
    code, _, sig = from_github(f"download/v{version}/nightshift.sig", GitHubHop, 1000)
    if code != 200 or not signed(raw, sig):
        raise Fail(f"versie {version} heeft geen geldige handtekening van Nightshift, er is niets veranderd")
    text = raw.decode("utf-8", "replace")
    if version_in(text) != version:
        raise Fail("het bestand op GitHub is een andere versie, er is niets veranderd")
    return text


def version_in(text):
    found = re.search(rf'^VERSION = "({VERSION_RE})"$', text, re.M)
    return found[1] if found else None


def over(at, most):
    """Is this moment longer ago than most seconds? One that is still to come is from a clock that ran ahead, and does not count."""
    return not 0 <= time.time() - at <= most


def newer_loop():
    """Once a day. Without internet it stays quiet: that is a choice, not a fault."""
    while True:
        time.sleep(300 * min(1, POLL))
        try:
            if calm_config()["look_for_new"] and over(read_json(NEWER, {}).get("at", 0), 86400):
                look_newer()
        except Exception:
            traceback.print_exc()


def busy_now():
    """What this node is doing that a new version must not get in the way of, or "". What another node does, that one finishes with its own version."""
    me = inventory()[0]
    if (lock_held(me) or {}).get("node") == me or any(running(st) for st in Runs().all(5)):
        return "er loopt nog een run, wacht die af of stop hem eerst"
    if (d := read_roll()) and not d.get("end"):
        return "er worden nog hosts herstart, wacht dat af"
    if rehearsal_busy() and (CopyLock.owner() or {}).get("node") == me:
        return "er wordt nog een machine op een kopie geprobeerd, wacht dat af"
    if any(x["by"][0] == me and pid_alive(x["by"][1]) for x in door_lines().values()):
        return "er staat nog een weg naar buiten open voor een machine. Die gaat vanzelf dicht, probeer het over een paar minuten"
    return ""


def cmd_self_update(argv):
    p = parser("self-update")
    p.add_argument("--check", action="store_true")
    a = p.parse_args(argv)
    now = look_newer()
    if now["error"]:
        raise Fail(now["error"])
    v = newer_version()
    if not v:
        print(f"Nightshift {VERSION}, dat is de nieuwste versie." if now["version"] else f"Nightshift {VERSION}. Er is nog geen versie uitgebracht op GitHub.")
        return 0
    if a.check:
        print(f"Nightshift {VERSION}. Versie {v} is uit, plaatsen met: nightshift self-update")
        return 0
    if why := busy_now():
        raise Usage(why)
    text = fetch_newer(v)
    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / "nightshift"
        write_atomic(new, text)
        web = (ETC / "systemd/system/nightshift-web.socket").exists()
        return subprocess.run([sys.executable, "-I", str(new), "install", *([] if web else ["--no-web"])], stdin=subprocess.DEVNULL).returncode
