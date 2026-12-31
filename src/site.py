#!/usr/bin/env python3
"""What may be on the website, and nothing else. Runs before every publication and stops it when something is not as it should be.

    python3 src/site.py site                          the folder that is about to be published
    python3 src/site.py site --live https://…         what is really online: every file, byte for byte

The list below is made by hand on purpose: a file that is not in it does not go online. The demo of Nightshift Business (business-demo/) is a play that was
written for the site. It is made from the files here only, talks to nothing, and may be read by everybody."""
import os, re, sys, time, urllib.error, urllib.request, zlib
from html.parser import HTMLParser

FILES = """.well-known/security.txt about.html apple-touch-icon.png business.css business.html business-approval.jpg business-cover.jpg business-report.pdf business-screen.jpg
business-social.jpg business-summary.jpg business.ics city.js demo.html docs.html favicon.ico index.html logo.svg model.js night.jpg night-tall.jpg page.js poster.jpg release.pub show.js social.jpg
style.css tested.html""".split()
DEMO = "business-demo/index.html business-demo/demo.css business-demo/demo.js business-demo/data.js".split()
KINDS = {".html", ".css", ".js", ".jpg", ".png", ".svg", ".ico", ".pdf", ".txt", ".pub", ".ics"}
OURS = "https://nightshift-pve.app/"
# never on the site, in whatever file
NEVER = [(r"PRIVATE KEY", "a private key"), (r"\b(gh[pousr]_|github_pat_)[A-Za-z0-9]{20}", "a token"), (r"sourceMappingURL|\.map\b[\"']", "a source map"),
         (r"nightshift-pve/business\b", "the private repository"), (r"/Users/|/home/(runner|[a-z]+)/|[A-Z]:\\\\Users", "a path of a computer"), (r"<<<<<<<|>>>>>>>", "a conflict that is left")]
# not in the demo: whatever can fetch, send, keep or run something that is not in the file itself
NOT_IN_DEMO = [(r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts|Worker|WebAssembly|eval|Function)\b\s*\(", "can fetch, send or run something"), (r"\bimport\s*\(", "loads something later on"),
               (r"\b(localStorage|sessionStorage|indexedDB|document\.cookie|serviceWorker)\b", "keeps something"), (r"\batob\b|\\x[0-9a-f]{2}\\x|String\.fromCharCode", "hides something")]
LINKS = set("../logo.svg ../business.html ../business-report.pdf ../business-cover.jpg ../business-summary.jpg demo.css demo.js ./data.js".split())


class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.to, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs); self.ids.add(a.get("id"))
        self.to += [a[k] for k in ("href", "src", "poster") if a.get(k)]


def words_of(data, name):
    """The text in a file, also what is packed in a PDF."""
    out = data.decode("utf-8", "replace") if not name.endswith((".jpg", ".png", ".ico", ".pdf")) else data.decode("latin-1")
    if name.endswith(".pdf"):
        for part in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
            try: out += "\n" + zlib.decompress(part).decode("latin-1")
            except zlib.error: pass
    return out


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
        bad += [f"{n}: {what}" for rule, what in NEVER if re.search(rule, text)]
        if n.endswith(".pdf"): bad += pdf(n, text)
        if n.endswith((".jpg", ".png")) and re.search(rb"Exif\x00|<x:xmpmeta|tEXt|iTXt", data): bad.append(f"{n}: tells more than the picture")
        if n.endswith(".html"): pages[n] = Page(); pages[n].feed(text)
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


def demo(n, text):
    out = [f"{n}: {what}" for rule, what in NOT_IN_DEMO if re.search(rule, text)]
    out += [f"{n}: names {to}, which the demo may not use" for to in re.findall(r"""(?:src|href)=["'](?!#|\$)([^"'$]+)["']|from\s+["']([^"']+)["']|url\(([^)]+)\)""", text) for to in [next(filter(None, to), "")]
            if to not in LINKS and to != OURS + "business-demo/"]
    if n.endswith(".html") and not all(x in text for x in ("default-src 'none'", "connect-src 'none'", "form-action 'none'")): out.append(f"{n}: does not close itself off")
    if not n.endswith(".html") and "http" in text: out.append(f"{n}: names an address")
    return out


def pdf(n, text):
    """The example report: made by the product, about nobody."""
    out = [f"{n}: something that can run or that is packed in it: {x}" for x in ("/JavaScript", "/JS ", "/EmbeddedFile", "/Launch", "/OpenAction", "/AcroForm") if x in text]
    return out + [f"{n}: says who or what made it: {x}" for x in re.findall(r"/(Author|Creator|Keywords|Subject)\s*\((?!\)|Compass IT\))", text)]


def live(root, base, wait=20, times=30):
    """What is online has to be what is here. A new version takes a while to arrive."""
    todo = [*FILES, *DEMO]
    for turn in range(times):
        left = []
        for n in todo:
            try:
                with urllib.request.urlopen(f"{base.rstrip('/')}/{n}?at={int(time.time())}", timeout=30) as r, open(os.path.join(root, n), "rb") as f:
                    if r.read() != f.read(): left.append(n)
            except (OSError, urllib.error.URLError): left.append(n)
        todo = left
        if not todo: return []
        if turn < times - 1: time.sleep(wait)
    return [f"{n}: online is something else, or nothing" for n in todo]


if __name__ == "__main__":
    if len(sys.argv) not in (2, 4): raise SystemExit(__doc__)
    found = live(sys.argv[1], sys.argv[3]) if len(sys.argv) == 4 else look(sys.argv[1])
    print("\n".join(found) if found else "The site is as it should be: " + str(len(FILES) + len(DEMO)) + " files.")
    raise SystemExit(bool(found))
