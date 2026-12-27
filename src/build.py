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

OLD_LIMIT = 1_200_000      # this large a new version may be for whoever is still on 5.17 or older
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
    text = read("main.py")
    for mark, part in (("LANG", read("lang.py").rstrip("\n") + "\n\n"), ("HELP_EN", read("lang/help_en.py").rstrip("\n")), ("MAIL", read("mail.py").rstrip()), ("ROUND", read("round.py").rstrip()), ("HAOS", read("haos.py").rstrip()), ("HOSTS", read("hosts.py").rstrip()), ("WEB", read("web.py")), ("FOLLOW", read("follow.py").rstrip()), ("API", read("api.py").rstrip()), ("NEWER", read("newer.py").rstrip()), ("EXTERNAL", read("external.py").rstrip()),
                       ("CATALOG", pack(words)), ("PAGE_EN", pack(packed)), ("PAGE", pack(page)), ("AGENT", shell), ("DOOR", read("door.sh")), ("AGENTPS1", power)):
        assert f"@@{mark}@@" in text, mark
        text = text.replace(f"@@{mark}@@", part)
    size = len(text.encode())
    if size >= OLD_LIMIT:
        sys.exit(f"{size} bytes: the web interface of 5.10 up to and including 5.17 would no longer accept it as an upload (limit {OLD_LIMIT})")
    out = HERE.parent / "nightshift"
    out.write_text(text)
    out.chmod(0o755)
    made = {"json": json, "zlib": zlib, "base64": base64, "WEB_PAGE": pack(page), "PAGE_EN": pack(packed)}
    exec(compile(text[text.index("def unpack("):text.index("EN_RULES = ")] + text[text.index("def web_page("):text.index("PAGE_EN = ")], "page", "exec"), made)
    assert made["web_page"]("en") == page_en and made["web_page"]("nl") == page


main()
