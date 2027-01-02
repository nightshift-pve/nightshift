#!/usr/bin/env python3
"""What may be on the website, and nothing else. Runs before every publication and stops it when something is not as it should be.

    python3 src/site.py site                          the folder that is about to be published
    python3 src/site.py site --to FOLDER              that folder as it goes online: with its version in it, so that nobody keeps an old one
    python3 src/site.py site --live https://…         what is really online: every file, byte for byte

The list below is made by hand on purpose: a file that is not in it does not go online. The demo of Nightshift Business (business-demo/) is a play that was
written for the site. It is made from the files here only, talks to nothing, and may be read by everybody."""
import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zlib
from html.parser import HTMLParser

FILES = """.well-known/security.txt about.html apple-touch-icon.png business.css business.html business-approval.jpg business-cover.jpg business-report.pdf business-screen.jpg
business-social.jpg business-summary.jpg city.js demo.html docs.html favicon.ico fresh.js index.html logo.svg model.js night.jpg night-tall.jpg nightshift-business.ics page.js poster.jpg release.pub show.js social.jpg
style.css tested.html""".split()
DEMO = "business-demo/index.html business-demo/demo.css business-demo/demo.js business-demo/data.js".split()
KINDS = {".html", ".css", ".js", ".jpg", ".png", ".svg", ".ico", ".pdf", ".txt", ".pub", ".ics"}
OURS = "https://nightshift-pve.app/"
# never on the site, in whatever file
NEVER = [(r"PRIVATE KEY|MC4CAQAwBQYDK2V[wx]|MII[EJ][\w+/]{60}", "a private key"), (r"\b(gh[pousr]_|github_pat_)[A-Za-z0-9]{20}", "a token"), (r"sourceMappingURL|\.map\b[\"']", "a source map"),
         (r"nightshift-pve/(?!nightshift\b)\w", "another repository than this one"), (r"/Users/|/home/(runner|[a-z]+)/|/private/(tmp|var)/|[A-Z]:\\{1,2}Users", "a path of a computer"),
         (r"[\x00-\x08\x0e-\x1f\u202a-\u202e\u2066-\u2069\ufffd]", "signs that nobody sees, or no UTF-8"), (r"<<<<<<<|>>>>>>>", "a conflict that is left")]
# The site has no server. What only a program on a server has, came from somewhere else: a file under another name, or a piece that was pasted in
SERVER = [(r"(?m)^\s*(async )?def \w+\(.*:|^\s*from [\w.]+ import \w|^\s*@\w+\.(get|post|route)\(", "Python"), (r"\{%-? ?(if|for|set|block|extends|from|macro|call|include)\b", "a template"), (r"(?i)\bcsrf", "a form of a server"),
          (r"\b(SELECT\b.{1,200}\bFROM|INSERT (OR \w+ )?INTO|CREATE TABLE)\b", "a question to a database")]
# not in the demo: whatever can fetch, send, keep or run something that is not in the file itself
NOT_IN_DEMO = [(r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts|Worker|WebAssembly|eval|Function)\b", "can fetch, send or run something"), (r"\bimport\s*\(", "loads something later on"),
               (r"\b(window|globalThis|self|top|parent)\s*\[|\bopen\s*\(|\blocation\b(?!\.hash\b)|(?i:http-equiv=.?refresh)", "can go to another place"),
               (r"\b(localStorage|sessionStorage|indexedDB|document\.cookie|serviceWorker)\b", "keeps something"), (r"\batob\b|\\x[0-9a-f]{2}\\x|\\u[0-9a-f{]|String\.fromCharCode", "hides something")]
CLOSED = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'none'; form-action 'none'; base-uri 'none'"
# how a file of this kind begins and ends: something else under its name, or something behind it, is not a picture
SHAPE = {".jpg": (b"\xff\xd8\xff", b"\xff\xd9"), ".png": (b"\x89PNG\r\n\x1a\n", b"IEND\xaeB`\x82"), ".ico": (b"\0\0\1\0", b""), ".pdf": (b"%PDF-", b"%%EOF")}
LINKS = set("../logo.svg ../business.html ../business-report.pdf ../business-cover.jpg ../business-summary.jpg demo.css demo.js ./data.js".split())


class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.to, self.ids, self.loads, self.closed = [], set(), [], ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs); self.ids.add(a.get("id"))
        self.to += [a[k] for k in ("href", "src", "poster") if a.get(k)]
        self.loads += [a[k] for k in ("src", "poster", "srcset", "data", "href") if a.get(k) and (k != "href" or tag == "link" and a.get("rel") in ("stylesheet", "icon", "preload", "modulepreload"))]
        if (a.get("http-equiv") or "").lower() == "content-security-policy": self.closed = a.get("content")


def words_of(data, name):
    """The text in a file, also what is packed in a PDF."""
    if not name.endswith(tuple(SHAPE)): return data.decode("utf-8", "replace")
    if not name.endswith(".pdf"): return re.sub(r"[^\t\n\r -~]", " ", data.decode("latin-1"))
    out, parts = data.decode("latin-1"), re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S)
    if len(parts) != data.count(b"endstream"): out += "\n/Unread"
    for part in parts:
        try: out += "\n" + zlib.decompress(part).decode("latin-1")
        except zlib.error: out += "\n/Unread"
    return re.sub(r"[^\t\n\r -~]", " ", re.sub(r"#([0-9A-Fa-f]{2})", lambda m: chr(int(m[1], 16)), out))


def look(root):
    """What is wrong with this folder, one line for each."""
    bad, have = [], {}
    for at, folders, names in os.walk(root):
        for n in folders + names:
            full = os.path.join(at, n); rel = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full): bad.append(f"{rel}: a link to another place")
            elif n in names:
                with open(full, "rb") as f: have[rel] = f.read()
    bad += [f"{n}: is not on the list of what may be published" for n in sorted(set(have) - {*FILES, *DEMO})] + [f"{n}: is missing" for n in sorted({*FILES, *DEMO} - set(have))]
    pages = {}
    for n, data in sorted(have.items()):
        if os.path.splitext(n)[1] not in KINDS: bad.append(f"{n}: this kind of file is not published")
        text = words_of(data, n)
        first, last = SHAPE.get(os.path.splitext(n)[1], (b"", b""))
        if not data.startswith(first) or not data.rstrip(b"\r\n").endswith(last): bad.append(f"{n}: is not what its name says, or has something behind it")
        bad += [f"{n}: {what}" for rule, what in NEVER if re.search(rule, text)]
        if not first: bad += [f"{n}: {what}, and that is not of this site" for rule, what in SERVER if re.search(rule, text)]
        if n.endswith(".css") and re.search(r"@import|url\(\s*[\"']?(\w+:)?//", text): bad.append(f"{n}: fetches something elsewhere")
        if n.endswith(".svg") and re.search(r"(?i)<(script|foreignObject|style)|\son\w+\s*=|href|<!", text): bad.append(f"{n}: is more than a drawing")
        if n.endswith(".pdf"): bad += pdf(n, text)
        if n.endswith((".jpg", ".png")) and (re.search(rb"Exif\x00|<x:xmpmeta|tEXt|iTXt|zTXt", data) or n.endswith(".jpg") and told(data)): bad.append(f"{n}: tells more than the picture")
        if n.endswith(".html"): pages[n] = Page(); pages[n].feed(text)
        if n.endswith(".html"): bad += [f"{n}: loads {x} from elsewhere" for x in pages[n].loads if re.match(r"\s*(\w+:)?//|\s*(?!data:image/)\w+:", x) and not x.startswith(OURS)]
        if n in DEMO: bad += demo(n, text)
    for n, p in pages.items():
        for to in p.to:
            path, _, part = to.removeprefix(OURS).partition("#")
            if re.match(r"[a-z]+:|//", path): continue
            path = path.partition("?")[0]; there = os.path.normpath(os.path.join(os.path.dirname(n) if not to.startswith(OURS) else "", path)).replace(os.sep, "/") if path else n
            if path.endswith("/") or there == ".": there = "index.html" if there == "." else there + "/index.html"
            if there not in have: bad.append(f"{n}: points to {to}, which is not there")
            elif part not in ("", "top") and there in pages and not part.startswith("/") and part not in pages[there].ids: bad.append(f"{n}: points to {to}, and that page has no such part")
    return bad


def told(data):
    """Whether a JPEG has a part that is no picture: a remark, or something a program wrote. Its size (JFIF) and its colours (ICC) are fine."""
    at = 2
    while data[at:at + 1] == b"\xff" and data[at + 1:at + 2] not in (b"\xda", b""):
        kind, what = data[at + 1], data[at + 4:at + 16]
        if kind == 0xfe or 0xe0 <= kind <= 0xef and not what.startswith((b"JFIF\0", b"ICC_PROFILE\0")): return True
        at += 2 + max(2, int.from_bytes(data[at + 2:at + 4], "big"))
    return False


def demo(n, text):
    out = [f"{n}: {what}" for rule, what in NOT_IN_DEMO if re.search(rule, text)]
    out += [f"{n}: names {to}, which the demo may not use" for to in re.findall(r"""(?:src|href)=["'](?!#|\$)([^"'$]+)["']|from\s+["']([^"']+)["']|url\(([^)]+)\)""", text) for to in [next(filter(None, to), "")]
            if to not in LINKS and to != OURS + "business-demo/"]
    if n.endswith(".html"):
        page = Page(); page.feed(text)
        if page.closed != CLOSED: out.append(f"{n}: does not close itself off")
        out += [f"{n}: names {to}, which the demo may not use" for to in page.to if to not in LINKS and not to.startswith("#") and to != OURS + "business-demo/"]
    if not n.endswith(".html") and "http" in text: out.append(f"{n}: names an address")
    return out


def pdf(n, text):
    """The example report: made by the product, about nobody."""
    out = [f"{n}: something that can run or that is packed in it: {x}" for x in ("/JavaScript", "/JS", "/EmbeddedFile", "/Filespec", "/Launch", "/OpenAction", "/AcroForm", "/URI", "/Unread") if re.search(x + r"(?![a-z])" if x == "/JS" else x, text)]
    return out + [f"{n}: says who or what made it: {x}" for x in re.findall(r"/(Author|Creator|Keywords|Subject)\s*(?!\(\)|\(Compass IT\))[(<]", text)]


def stamped(root):
    """Every file as it goes online. Browsers keep files for ten minutes, each on its own, and an open tab for weeks. So whatever a page loads has the version
    of the site behind its name, and every page looks whether it is still the newest (fresh.js). The version is made of what is in the files."""
    have = {}
    for n in sorted([*FILES, *DEMO]):
        with open(os.path.join(root, n), "rb") as f: have[n] = f.read()
    all_ = hashlib.sha256()
    for n, data in have.items(): all_.update(f"{n} {len(data)}\n".encode() + data)
    version = all_.hexdigest()[:12]
    names = [n for n in FILES if n.endswith((".css", ".js", ".jpg", ".png", ".svg", ".ico", ".pdf", ".ics"))] + ["demo.html", "business-demo/"] + [n.partition("/")[2] for n in DEMO if not n.endswith(".html")]
    named = re.compile(r"""(?<=["'`(])((?:\.{1,2}/)?(?:""" + "|".join(map(re.escape, names)) + r"""))(?=["'`)#])""")
    for n, data in have.items():
        if not n.endswith((".html", ".css", ".js")): continue
        text = named.sub(rf"\1?v={version}", data.decode())
        if n.endswith(".html") and n not in ("demo.html", *DEMO):
            text = text.replace("</head>", f'<script src="fresh.js?v={version}" data-version="{version}" defer></script>\n</head>', 1)
        have[n] = text.encode()
    return {**have, "version.txt": (version + "\n").encode()}


def write(root, to):
    """Writes the site as it goes online in a new folder."""
    os.makedirs(to)
    for n, data in stamped(root).items():
        os.makedirs(os.path.dirname(os.path.join(to, n)), exist_ok=True)
        with open(os.path.join(to, n), "wb") as f: f.write(data)


def live(root, base, wait=20, times=30):
    """What is online has to be what is here. A new version takes a while to arrive."""
    here = stamped(root); todo = list(here)
    for turn in range(times):
        left = []
        for n in todo:
            try:
                with urllib.request.urlopen(f"{base.rstrip('/')}/{n}?at={int(time.time())}", timeout=30) as r:
                    if r.read() != here[n]: left.append(n)
            except (OSError, urllib.error.URLError): left.append(n)
        todo = left
        if not todo: return []
        if turn < times - 1: time.sleep(wait)
    return [f"{n}: online is something else, or nothing" for n in todo]


if __name__ == "__main__":
    if len(sys.argv) != 2 and (len(sys.argv) != 4 or sys.argv[2] not in ("--to", "--live")): raise SystemExit(__doc__)
    found = live(sys.argv[1], sys.argv[3]) if sys.argv[2:3] == ["--live"] else look(sys.argv[1])
    if not found and sys.argv[2:3] == ["--to"]: write(sys.argv[1], sys.argv[3])
    print("\n".join(found) if found else "The site is as it should be: " + str(len(FILES) + len(DEMO)) + " files.")
    raise SystemExit(bool(found))
