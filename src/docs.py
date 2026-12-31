#!/usr/bin/env python3
"""Makes site/docs.html from the help inside Nightshift, so the page and `nightshift help` always say the same. Usage: docs.py FILE TEMPLATE >docs.html
FILE is the built nightshift, TEMPLATE a page of the site: its head, header and footer are used."""
import html
import os
import re
import subprocess
import sys

E = html.escape
# title in the help -> name on the page; the order is the order on the page
PAGE = [("Start", ["INSTALL", "WEB INTERFACE", "TARGET", "COMMANDS", "EXAMPLES"]),
        ("Updating", ["OPTIONS", "PROXMOX TAGS", "RESTART", "RESTARTING HOSTS", "PATCH ROUND", "REMOVE", "NEW MAJOR VERSION"]),
        ("Systems", ["SYSTEMS", "WINDOWS", "DOCKER", "APPS", "GUEST AGENT", "MACHINES OUTSIDE PROXMOX"]),
        ("Setting up", ["SETTINGS", "MAIL AND NOTIFICATIONS", "CHECKMK", "API", "CENTRAL OVERVIEW"]),
        ("More", ["OPTIONS OF OTHER COMMANDS", "DURING A RUN"])]
NAMES = {"INSTALL": "Installing", "TARGET": "Choosing machines", "RESTART": "Restarting machines", "OPTIONS": "Options for a run", "OPTIONS OF OTHER COMMANDS": "Options of other commands",
         "API": "API", "CHECKMK": "Checkmk", "PROXMOX TAGS": "Proxmox tags", "MACHINES OUTSIDE PROXMOX": "Machines outside Proxmox", "GUEST AGENT": "Guest agent"}


def parts(text):
    """Splits the help into {title: (rest of the title, lines)}."""
    out, now = {}, None
    for r in text.split("\n"):
        m = re.match(r"([A-Z][A-Z ]+[A-Z])(?: \((.*)\))?$", r)
        if m:
            now = out[m[1]] = (m[2] or "", [])
        elif now and r.strip():
            now[1].append(r)
    return out


def body(lines):
    """Headings, tables, lists and examples, recognised by how far they are indented."""
    out, kind, at = [], "", 0

    def turn(to):
        nonlocal kind
        if to != kind:
            out.append({"": "", "dl": "</dl>", "ul": "</ul>", "pre": "</pre>"}[kind] + {"": "", "dl": "<dl>", "ul": "<ul>", "pre": "<pre>"}[to])
            kind = to
    for r in lines:
        deep, t = len(r) - len(r.lstrip()), r.strip()
        row = re.match(r"(\S|\S.*\S) {2,}((?!--)\S.*)$", t)
        setting = re.match(r'(\w+) {2,}(""|".*?"|\[\]|\{\}|\d+|true|false) +(\S.*)$', t)
        if setting:
            turn("dl")
            out.append(f"<dt>{E(setting[1])}</dt><dd>{E(setting[3])} <code>{E(setting[2])}</code></dd>")
        elif deep < 2:
            turn("")
            out.append(f"<h3>{E(t)}</h3>")
        elif t.startswith("- "):
            turn("ul")
            out.append(f"<li>{E(t[2:])}")
        elif kind == "ul" and deep >= 4 and not row and not re.match(r"nightshift |touch ", t):
            out[-1] += " " + E(t)
        elif kind == "dl" and (deep >= 10 or deep == at) and not row:      # at: where the text of this row began
            out[-1] = out[-1][:-5] + " " + E(t) + "</dd>"
        elif row and not (kind == "pre" and " = " in t):
            turn("dl")
            at = deep + row.start(2)
            out.append(f"<dt{' class=in' * (deep >= 4)}>{E(re.sub(' +', ' ', row[1]))}</dt><dd>{E(re.sub(' {2,}', ': ', row[2]))}</dd>")
        elif deep >= 4 or t.startswith("nightshift "):
            turn("pre")
            out.append(E(t) + "\n")
        elif kind == "dl":
            out.append(f"<dt>{E(t)}</dt><dd></dd>")
        elif t[0].islower() and out and out[-1].endswith("</p>"):
            out[-1] = out[-1][:-4] + " " + E(t) + "</p>"
        else:
            turn("")
            out.append(f"<p>{E(t)}</p>")
    turn("")
    return "".join(out)


def main(file, template):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PVU")}
    have = parts(subprocess.run([sys.executable, file, "help"], env={**env, "PVU_LANG": "en", "COLUMNS": "200"}, capture_output=True, text=True, check=True).stdout)
    if odd := set(have) ^ {x for _, L in PAGE for x in L}:
        sys.exit(f"not on the page, or gone from the help: {sorted(odd)}")
    page = open(template).read()
    name = lambda x: NAMES.get(x, x.capitalize())
    slug = lambda x: name(x).lower().replace(" ", "-")
    side = "".join(f"<div><b>{E(g)}</b>" + "".join(f'<a href="#{slug(x)}">{E(name(x))}</a>' for x in L) + "</div>" for g, L in PAGE)
    tasks = {r.split()[0] for r in have["COMMANDS"][1] if r.startswith("  ")}
    sub = lambda t: E(t if re.match(r"[\w-]+", t) and re.match(r"[\w-]+", t)[0] in tasks else t[0].upper() + t[1:])       # a command stays as it has to be typed
    text = "".join(f'<section id="{slug(x)}"><h2>{E(name(x))}</h2>' + (f'<p class="sub">{sub(have[x][0])}</p>' if have[x][0] else "") + body(have[x][1]) + "</section>"
                   for _, L in PAGE for x in L)
    head, foot = page[:page.index("<main")], page[page.index("</main>"):]
    head = re.sub(r"<title>.*?</title>", "<title>Documentation: Nightshift</title>", head)
    head = re.sub(r'(name="description" content=")[^"]*', r"\1How to install and use Nightshift: commands, options, settings, tags, patch rounds and the API.", head)
    head = re.sub(r'(property="og:title" content=")[^"]*', r"\1Nightshift documentation", head)
    head = re.sub(r'(property="og:description" content=")[^"]*', r"\1How to install and use Nightshift: commands, options, settings, tags, patch rounds and the API.", head)
    head = re.sub(r"nightshift-pve\.app/\w+\.html", "nightshift-pve.app/docs.html", head)
    print(f'{head}<main class="docs">\n<nav aria-label="Topics">{side}</nav>\n<div id="text"><h1>Documentation</h1><p class="lead">The same text is in Nightshift itself: <code>nightshift help</code></p>{text}</div>\n{foot}', end="")


if __name__ == "__main__":
    main(*sys.argv[1:3])
