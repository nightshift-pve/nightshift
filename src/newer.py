# ------------------------------------------------------------------ a new version of Nightshift itself
# Only versions that were released, never the source code as it is at this moment: that may be half finished.
RELEASES = os.environ.get("PVU_RELEASES", "https://github.com/nightshift-pve/nightshift/releases")
NEWER = LOGDIR / "nieuwste.json"
VERSION_RE = r"\d{1,3}(?:\.\d{1,3}){1,2}"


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


def from_github(path, hop, most=0):
    """Returns (code, headers, content). Nothing about this cluster goes along, not even the version."""
    url = f"{RELEASES}/{path}"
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


def look_newer():
    """Which version was released last? Remembers the answer."""
    was = read_json(NEWER, {})
    out = {"at": time.time(), "version": was.get("version"), "error": ""}
    try:
        code, head, _ = from_github("latest", NoHop)
        found = re.fullmatch(re.escape(RELEASES) + f"/tag/v({VERSION_RE})", head.get("Location") or "")
        if found:
            out["version"] = found[1]
        elif code >= 400:
            raise Fail(f"GitHub antwoordt met {code}")
        else:
            out["version"] = None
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


def fetch_newer(version):
    """The released file, only if it is whole and really is that version."""
    code, _, sums = from_github(f"download/v{version}/nightshift.sha256", GitHubHop, 1000)
    want = re.match(rb"[0-9a-f]{64}\b", sums)
    if code != 200 or not want:
        raise Fail(f"versie {version} staat niet compleet op GitHub, probeer het later opnieuw")
    code, _, raw = from_github(f"download/v{version}/nightshift", GitHubHop, UPLOAD_MAX)
    if code != 200 or hashlib.sha256(raw).hexdigest().encode() != want[0]:
        raise Fail("het bestand kwam beschadigd binnen, er is niets veranderd")
    text = raw.decode("utf-8", "replace")
    if version_in(text) != version:
        raise Fail("het bestand op GitHub is een andere versie, er is niets veranderd")
    return text


def version_in(text):
    found = re.search(rf'^VERSION = "({VERSION_RE})"$', text, re.M)
    return found[1] if found else None


def newer_loop():
    """Once a day. Without internet it stays quiet: that is a choice, not a fault."""
    while True:
        time.sleep(300 * min(1, POLL))
        try:
            if calm_config()["look_for_new"] and time.time() - read_json(NEWER, {}).get("at", 0) > 86400:
                look_newer()
        except Exception:
            traceback.print_exc()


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
    if (lock_held(inventory()[0]) or {}).get("node") == inventory()[0]:
        raise Usage("er loopt nog een run, wacht die af of stop hem eerst")
    text = fetch_newer(v)
    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / "nightshift"
        write_atomic(new, text)
        web = (ETC / "systemd/system/nightshift-web.socket").exists()
        return subprocess.run([sys.executable, "-I", str(new), "install", *([] if web else ["--no-web"])], stdin=subprocess.DEVNULL).returncode
