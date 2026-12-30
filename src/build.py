"""Joins the separate parts into the single file nightshift. Also translates the web page and checks that nothing is left untranslated."""
import base64
import difflib
import json
import re
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lang"))
sys.dont_write_bytecode = True
import translate  # noqa: E402

MOST = 2_500_000     # every published version accepts 3 MB; this only keeps an eye on it
# In this order they end up in the file. The first ones are what a run is made of, the rest are the parts around it
PARTS = ("help.py", "lang/help_en.py", "settings.py", "lang.py", "config.py", "software.py", "cluster.py", "lock.py", "shared.py",
         "worker.py", "haos.py", "inside.py", "net.py", "works.py", "apps.py", "reach.py", "restart.py", "guest.py", "pairs.py",
         "report.py", "commands.py", "mail.py", "rest.py", "round.py", "closed.py", "rehearse.py", "doors.py", "web.py", "follow.py", "api.py", "link.py", "through.py", "newer.py", "attacked.py", "waiting.py", "external.py", "hosts.py")
KEEP = {"lang.py": "\n\n", "web.py": "\n"}      # empty lines that belong after it
PAGE_WORDS = {'<html lang="nl">': '<html lang="en">', 'aria-label="Schermen"': 'aria-label="Pages"', 'aria-label="Status en opdrachten"': 'aria-label="Status and tasks"'}


def read(name):
    return (HERE / name).read_text()


def pack(text):
    return base64.b64encode(zlib.compress(text.encode(), 9)).decode()


def changes(old, new):
    """[[keep, drop, text], ...]: how to turn old into new. Compared line by line, because translating adds no lines."""
    a, b, out, keep = old.split("\n"), new.split("\n"), [], 0
    assert len(a) == len(b)
    for x, y in zip(a, b):
        if x == y:
            keep += len(x) + 1
            continue
        p, q = (re.findall(r"\w+|\s+|[^\w\s]", s) for s in (x, y))
        for kind, i, j, k, m in difflib.SequenceMatcher(None, p, q, autojunk=False).get_opcodes():
            size = len("".join(p[i:j]))
            if kind == "equal":
                keep += size
            else:
                out.append([keep, size, "".join(q[k:m])])
                keep = 0
        keep += 1
    return out


def join(text):
    """Puts every part in its place: @@CLUSTER@@ becomes cluster.py. A part may have places of its own."""
    for name in PARTS:
        mark = f"@@{Path(name).stem.upper()}@@"
        assert text.count(mark) == 1, mark
        text = text.replace(mark, read(name).rstrip() + KEEP.get(name, ""))
    return text


def main():
    shell, power, script = read("agent.sh"), read("agent.ps1"), read("web/app.js")
    page = read("web/index.html").replace("@@CSS@@", read("web/style.css")).replace("@@JS@@", script)
    english, missing, _ = translate.english(script)
    if missing:
        sys.exit("not translated in web/app.js:\n  " + "\n  ".join(missing))
    page_en = page.replace(script, english)
    for nl, en in PAGE_WORDS.items():
        assert nl in page_en, nl
        page_en = page_en.replace(nl, en)
    diff = changes(page, page_en)
    words = "".join(r + "\n" for n in ("cli_en.txt", "agent_en.txt") for r in read("lang/" + n).split("\n") if r and not r.startswith("##"))
    packed = json.dumps(diff, ensure_ascii=False, separators=(",", ":"))
    assert "\x27\x27\x27" not in shell + power + read("door.sh") + read("external.py") and power.isascii()
    text = join(read("main.py"))
    for mark, part in (("CATALOG", pack(words)), ("PAGE_EN", pack(packed)), ("PAGE", pack(page)), ("AGENT", shell), ("DOOR", read("door.sh")), ("AGENTPS1", power)):
        assert f"@@{mark}@@" in text, mark
        text = text.replace(f"@@{mark}@@", part)
    size = len(text.encode())
    if size >= MOST:
        sys.exit(f"{size} bytes, more than the {MOST} we allow ourselves")
    out = HERE.parent / "nightshift"
    out.write_text(text)
    out.chmod(0o755)
    made = {"json": json, "zlib": zlib, "base64": base64, "WEB_PAGE": pack(page), "PAGE_EN": pack(packed)}
    exec(compile(text[text.index("def unpack("):text.index("EN_RULES = ")] + text[text.index("def web_page("):text.index("PAGE_EN = ")], "page", "exec"), made)
    assert made["web_page"]("en") == page_en and made["web_page"]("nl") == page


main()
