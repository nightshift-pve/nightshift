# ------------------------------------------------------------------ mail
# Laid out with tables and a colour per cell: Outlook knows nothing else. The pictures travel inside the mail itself.
FONT = "font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
LIT = {"ok": (246, 205, 150), "same": (143, 122, 128), "bad": (242, 112, 104), "skip": (70, 58, 80)}

# The word NIGHTSHIFT as a picture of 239 by 23, so it looks the same in every mail program
NAME = (239, 23, (
    "c-p;~{Q-p#5WuZq1uL|I6|B$-R<ME<TH#i(f)%Xbl~PDikM2Lu>)g+M0iid7nHULbD3l9^J`k|hs(m!fBOJ_<d3^eWX}igk%ouCOP%}hRk;rfr*nSj|HWe<w"
    "tu=|=Q_68x&XZNGGo4@I(lahr;pbyC7pg)!+((qI8`wGo)`W}eaKB_?Ni?~R57}p?Ebfk2#vRwsjM5q2SGdIKn<nRf)&y4;aCI#%wuezT2D-;xMP!mgdizLB"
    "`xqB4Gxo@n*hxiP9Yq`m^gpf+b{l<wtB!Ck;V!9f(4E@nxS5jI6&LtkolCgO#?Z#N=J4(}xGqFl1un5yru~7duH4%V*A>SKT%I({j9TDcY$YyTiz&(B>Rp>|"
    "i0jONGOj#Y1y-x@G}c3@!gX4gnjp`(u~avr60SS+up;i##z^Rsgy<bEV*da9E8H!dE4)kZagFv;k2?da46kc?Ud#hrQ^a*7P?NjDUlL|9XWZwd%Ih{ZS-e}R"
    "@@IHjz#S5g>4vy#iRNG7x`R5c=(|HNTx4UDyW+Y!qzbqq&Wy&m<`g>}aeZCAJu{og18s0&JX!SxF0H_I72L-&X;G@M@wVtVQ+nfWF9P@X-R*rq11OVgM2~UT"
    "E2$D-(-UfMTvUOJ26Oc)@iLgj)%l=1E~~(e?1SOi6@lmU?Hf4Z?zk@>4h2kt4ecHxB}j%pc!~T09zm7$"))


def png(w, h, rows):
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    raw = b"".join(b"\0" + bytes(r) for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def skyline(nodes, seed="nightshift"):
    """The night as a picture: every host a building, every window a machine. nodes: [[state, ...], ...]"""
    W, H, ground = 1200, 470, 462
    rnd = random.Random(seed)
    stops = ((0, (15, 11, 24)), (.5, (38, 26, 50)), (.82, (82, 54, 72)), (1, (128, 84, 82)))
    rows = []
    for y in range(H):
        t = y / H
        a, b = next((p, q) for p, q in zip(stops, stops[1:]) if t <= q[0])
        f = (t - a[0]) / (b[0] - a[0])
        rows.append(bytearray(bytes(round(p + (q - p) * f) for p, q in zip(a[1], b[1])) * W))

    def rect(x, y, w, h, col):
        x, y, w, h = round(x), round(y), round(w), round(h)
        x0, x1 = max(0, x), min(W, x + w)
        if x1 > x0:
            line = bytes(col) * (x1 - x0)
            for r in rows[max(0, y):max(0, min(H, y + h))]:
                r[x0 * 3:x1 * 3] = line

    def mix(x, y, col, a):
        if 0 <= x < W and 0 <= y < H and a > 0:
            r, i = rows[y], x * 3
            for k in range(3):
                r[i + k] = round(r[i + k] + (col[k] - r[i + k]) * min(1, a))
    for _ in range(170):
        x, y, a = rnd.randrange(W), int(rnd.random() ** 1.5 * 370), rnd.uniform(.25, .95)
        big = rnd.random() < .22
        if x < 440 and 26 < y < 128:       # no stars through the name
            continue
        for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            mix(x + dx, y + dy, (255, 244, 230), a)
        for dx, dy in ((-1, 0), (2, 0), (0, -1), (0, 2), (-1, 1), (2, 1), (1, -1), (1, 2)) if big else ():
            mix(x + dx, y + dy, (255, 244, 230), a * .4)
    mx, my, mr = 1036, 104, 46       # crescent moon with a glow
    for y in range(0, 305):
        for x in range(mx - 200, W):
            d = math.hypot(x - mx, y - my)
            if d < 200:
                mix(x, y, (236, 204, 178), (1 - d / 200) ** 2.4 * .42)
            if d < mr + 1:
                away = math.hypot(x - mx + 22, y - my + 12)
                mix(x, y, (252, 230, 208), min(1, mr + .5 - d) * max(0, min(1, away - mr + 9)))
    top = 80 - 33                   # brand mark: a moon made of server layers
    for high, gap in ((17.8, 3.2), (14, 3.7), (10.5, 4.3), (7, 4.8), (3.6, 0)):
        for y in range(int(top), int(top + high) + 2):
            edge = max(0, min(1, y + 1 - top)) * max(0, min(1, top + high - y))
            for x in range(63, 132):
                f = (x - 64 + y - 47) / 132
                mix(x, y, tuple(p + (q - p) * f for p, q in zip((255, 244, 228), (207, 143, 109))), edge * max(0, min(1, 33.5 - math.hypot(x - 97, y - 80))))
        top += high + gap
    w, h, name = NAME
    name = zlib.decompress(base64.b85decode(name))
    for i, v in enumerate(name):
        mix(154 + i % w, 80 - h // 2 + i // w, (251, 245, 236), v / 255)
    x = -20
    while x < W:            # distant city, for depth
        w, h = rnd.randrange(46, 120), rnd.randrange(50, 175)
        rect(x, ground - h, w, h, (52, 36, 58))
        x += w + rnd.randrange(0, 16)
    nodes = [n for n in nodes if n][:24] or [["skip"]]
    if len(nodes) == 1 and len(nodes[0]) > 24:      # one host: then a block with several towers
        n, k = nodes[0], min(6, math.ceil(len(nodes[0]) / 20))
        nodes = [n[i::k] for i in range(k)]
    for cell in range(46, 7, -1):       # as large as fits
        shape = []
        for i, n in enumerate(nodes):
            tall = max(3, min(len(n), int((232 - (i * 37) % 60) / cell)))
            shape.append((math.ceil(len(n) / tall), tall))
        gap = max(10, cell)
        wide = sum(c * cell + cell * .9 for c, _ in shape) + gap * (len(shape) - 1)
        if wide <= 1060:
            break
    x = (W - wide) / 2
    for i, (n, (cols, _)) in enumerate(zip(nodes, shape)):
        w, need = cols * cell + cell * .9, math.ceil(len(n) / cols)
        h = need * cell + cell * 1.5
        top = ground - h
        rect(x, top, w, h, (30, 23, 34))
        rect(x, top, w, 3, (92, 70, 92))
        rect(x, top, 3, h, (58, 44, 62))
        if i % 3 == 2:          # antenna with a light
            rect(x + w / 2 - 1.5, top - 34, 3, 34, (92, 70, 92))
            rect(x + w / 2 - 3.5, top - 40, 7, 7, (242, 125, 118))
        elif i % 3 == 1:
            rect(x + w * .18, top - 14, w * .34, 14, (30, 23, 34))
        for k, state in enumerate(n):
            cx, cy = x + cell * .45 + (k % cols) * cell, top + cell * .6 + (k // cols) * cell
            m = max(1, cell * .19)
            if state in ("ok", "bad"):
                for g in range(3, 0, -1):       # glow around a lit window
                    base = (30, 23, 34)
                    rect(cx + m - g, cy + m - g, cell - 2 * m + 2 * g, cell - 2 * m + 2 * g,
                         tuple(round(b + (c - b) * (.10 * (4 - g))) for b, c in zip(base, LIT[state])))
            rect(cx + m, cy + m, cell - 2 * m, cell - 2 * m, LIT[state])
        x += w + gap
    for y in range(ground - 26, H):     # mist above the ground blends into the mail itself
        a = min(1, (y - ground + 26) / 26)
        r = rows[y]
        rows[y] = bytearray(round(v + (c - v) * a * a) for v, c in zip(r, bytes((30, 23, 34)) * W))
    return png(W, H, rows)


def mail_html(m, image="cid:nacht"):
    """m: cluster, title, when, head, lead, nodes, stats, steps, attention, changes, notes, next, url"""
    e = lambda x: html.escape(str(x), quote=True)
    ink, mute, line = "#2b2430", "#746a79", "#ece6ec"
    cell = lambda body, style="", more="": f'<td style="{FONT};word-break:break-word;{style}" {more}>{body}</td>'
    space = lambda n, bg="": f'<tr><td height="{n}" {f"bgcolor={chr(34)}{bg}{chr(34)}" if bg else ""} style="height:{n}px;line-height:{n}px;font-size:1px">&nbsp;</td></tr>'
    title = lambda t: f'<tr>{cell(e(t), f"padding:30px 32px 10px;font-size:17px;font-weight:600;letter-spacing:-.01em;color:{ink}")}</tr>'
    tint = {"ok": "#8fd89a", "gold": "#f0cda9", "bad": "#f58d86", "": "#f7f2ef"}
    out = []
    # header: the name is in the picture; if a mail program shows no pictures, it is there as text
    out.append(f'<tr><td bgcolor="#1e1722" style="background:#1e1722;font-size:0;line-height:0"><img src="{image}" width="600" alt="Nightshift" '
               f'style="display:block;width:100%;max-width:600px;height:auto;border:0;{FONT};color:#ffd9ab;font-size:28px;line-height:70px;font-weight:600;text-align:center"></td></tr>')
    out.append('<tr><td bgcolor="#1e1722" style="background:#1e1722"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
               f'<tr>{cell(e(m["cluster"]), "padding:20px 32px 0;font-size:14px;line-height:20px;color:#b9adbc")}</tr>'
               f'<tr>{cell(e(m["title"]) + (", " + e(m["when"]) if m.get("when") else ""), "padding:1px 32px 0;font-size:14px;line-height:20px;color:#f0cda9")}</tr>'
               f'<tr>{cell(e(m["head"]), "padding:5px 32px 0;font-size:31px;line-height:37px;font-weight:600;letter-spacing:-.025em;color:#ffffff")}</tr>'
               + (f'<tr>{cell(e(m["lead"]).replace(chr(10), "<br>"), "padding:9px 32px 0;font-size:16px;line-height:24px;color:#cfc4d1")}</tr>' if m.get("lead") else "")
               + '<tr><td style="padding:22px 26px 26px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
               + "".join(cell(f'<span style="font-size:29px;line-height:33px;font-weight:600;letter-spacing:-.03em;color:{tint[c]}">{e(n)}</span><br>'
                              f'<span style="font-size:13px;line-height:18px;color:#b9adbc">{e(t)}</span>',
                              f"padding:0 6px 0 {'6px' if not i else '15px'};" + ("" if not i else "border-left:1px solid #4a3d52"), 'width="25%" valign="top"')
                         for i, (n, t, c) in enumerate(m["stats"])) + "</tr></table></td></tr></table></td></tr>")
    # what needs attention
    if m.get("attention"):
        out.append(title(T("Dit vraagt aandacht" if len(m["attention"]) > 1 else "Eén ding vraagt aandacht")))
        for a in m["attention"][:12]:
            col, bg = ("#cf4f4a", "#fdf1f0") if a["bad"] else ("#cf8a26", "#fdf6e9")
            out.append(f'<tr><td style="padding:0 32px 10px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{bg}" style="background:{bg};border-radius:10px"><tr>'
                       f'<td width="5" bgcolor="{col}" style="width:5px;background:{col};border-radius:10px 0 0 10px;font-size:1px">&nbsp;</td>'
                       + cell(f'<span style="font-size:15px;font-weight:600;color:{ink}">{e(a["name"])} {e(a["head"])}</span>'
                              + (f'<br><span style="font-size:14px;line-height:21px;color:#5d5360">{e(a["text"])}</span>' if a.get("text") else ""), "padding:13px 16px 14px;line-height:22px")
                       + "</tr></table></td></tr>")
        if len(m["attention"]) > 12:
            more = T(f"en nog {len(m['attention']) - 12} andere, zie Nightshift")
            out.append(f'<tr>{cell(more, f"padding:2px 32px;font-size:14px;color:{mute}")}</tr>')
    # waves: a line from top to bottom, with when and how it ended for each step
    if m.get("steps"):
        out.append(title(T("In deze volgorde gepatcht")))
        if m.get("why"):
            out.append(f'<tr>{cell(e(m["why"]), f"padding:0 32px 16px;font-size:14px;line-height:21px;color:{mute}")}</tr>')
        done = {"ok": ("#4f9d64", "&#10003;"), "bad": ("#cf4f4a", "!"), "wait": ("#b8adbb", "&bull;")}
        rows = []
        for i, p in enumerate(m["steps"]):
            col, sign = done[p["s"]]
            last = i == len(m["steps"]) - 1
            rail = "" if last else ('<tr><td align="center" style="padding:4px 0"><table role="presentation" cellpadding="0" cellspacing="0"><tr><td width="2" height="22" bgcolor="#ddd3de" '
                                    'style="width:2px;height:22px;background:#ddd3de;font-size:1px;line-height:1px">&nbsp;</td></tr></table></td></tr>')
            rows.append(f'<tr><td width="24" valign="top" style="width:24px"><table role="presentation" cellpadding="0" cellspacing="0"><tr><td width="24" height="24" align="center" valign="middle" bgcolor="{col}" '
                        f'style="{FONT};width:24px;height:24px;border-radius:12px;background:{col};color:#ffffff;font-size:13px;line-height:24px;font-weight:700">{sign}</td></tr>{rail}</table></td>'
                        + cell(f'<span style="font-size:15px;font-weight:500;color:{ink}">{e(p["name"])}</span><br><span style="font-size:14px;color:{"#b83f3a" if p["s"] == "bad" else mute}">{e(p["n"])}</span>',
                               "padding:1px 10px 0 14px;line-height:21px", 'valign="top"')
                        + cell(f'<span style="font-size:14px;color:{ink}">{e(p["when"])}</span><br><span style="font-size:14px;color:{mute}">{e(p["day"])}</span>',
                               "padding:1px 0 0;line-height:21px;white-space:nowrap", 'align="right" valign="top"') + "</tr>")
        out.append('<tr><td style="padding:0 32px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">' + "".join(rows) + "</table></td></tr>")
    # rows
    for head, rows in (("Wat er is bijgewerkt", m.get("changes")), ("Wat gebruikers merkten", m.get("notes"))):
        if not rows:
            continue
        out.append(title(T(head)))
        out.append('<tr><td style="padding:0 32px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">' + "".join(
            "<tr>" + cell(f'<span style="font-size:15px;font-weight:500;color:{ink}">{e(a)}</span>' + (f'<br><span style="font-size:14px;color:{mute}">{e(b)}</span>' if b else ""),
                          f"padding:11px 12px 11px 0;line-height:21px;{f'border-top:1px solid {line}' if i else ''}")
            + cell(e(c), f"padding:11px 0;font-size:14px;line-height:21px;white-space:nowrap;color:{mute};{f'border-top:1px solid {line}' if i else ''}", 'align="right" valign="top"') + "</tr>"
            for i, (a, b, c) in enumerate(rows)) + "</table></td></tr>")
    if m.get("next"):
        out.append('<tr><td style="padding:26px 32px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#f6f1f6" style="background:#f6f1f6;border-radius:10px"><tr>'
                   + cell(f'<span style="font-weight:600;color:{ink}">{e(m["next"][0])}</span><br><span style="color:{mute}">{e(m["next"][1])}</span>', "padding:14px 18px;font-size:14px;line-height:21px") + "</tr></table></td></tr>")
    if m.get("url"):
        out.append('<tr><td style="padding:26px 32px 0"><table role="presentation" cellpadding="0" cellspacing="0"><tr><td bgcolor="#2b2030" style="background:#2b2030;border-radius:9px">'
                   f'<a href="{e(m["url"])}" style="{FONT};display:inline-block;padding:13px 24px;font-size:15px;font-weight:600;color:#ffffff;text-decoration:none">{T("Bekijk in Nightshift")}</a></td></tr></table></td></tr>')
    out.append(space(34))
    return ('<!doctype html><html lang="' + Lang.get() + '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="color-scheme" content="light"><title>'
            + e(m["head"]) + '</title></head><body style="margin:0;padding:0;background:#efe9ee" bgcolor="#efe9ee">'
            f'<div style="display:none;max-height:0;overflow:hidden">{e(m.get("lead") or m["title"])}</div>'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#efe9ee" style="background:#efe9ee"><tr><td align="center" style="padding:24px 10px">'
            '<!--[if mso]><table role="presentation" width="600" align="center" cellpadding="0" cellspacing="0"><tr><td><![endif]-->'         # Outlook does not know max-width
            '<table role="presentation" width="600" cellpadding="0" cellspacing="0" bgcolor="#ffffff" style="width:100%;max-width:600px;background:#ffffff;border-radius:14px;overflow:hidden">'
            + "".join(out) + f'</table><p style="{FONT};margin:16px 0 0;font-size:12px;line-height:18px;color:#8a7f8d">' + (T("In het plaatje is elk gebouw een host en elk raam een machine.") + "<br>"
                  + T(m.get("lit") or "Fel verlicht is bijgewerkt, rood vraagt aandacht.") if m["nodes"] else "") + '</p><!--[if mso]></td></tr></table><![endif]--></td></tr></table></body></html>')


def count(n, one, many):
    return (f"{n:,}" if Lang.get() == "en" else f"{n:,}".replace(",", ".")) + " " + (one if n == 1 else many)


def named(names):
    """At most eight names, already in the right language: a machine may be called "planning" or "maandag"."""
    also, more = (" and ", " and more") if Lang.get() == "en" else (" en ", " en meer")
    return Said(also.join([", ".join(names[:-1]), names[-1]] if 1 < len(names) <= 8 else [", ".join(names[:8])]) + (more if len(names) > 8 else ""))


def mail_facts(jobs, inv, hot=()):
    """What there is to say about the results. jobs: {machine: result}, hot: from attacked_in"""
    ok = [j for j in jobs.values() if j["result"] == "ok"]
    same = [j for j in jobs.values() if j["result"] == "uptodate"]
    bad = [j for j in jobs.values() if j["result"] in ("failed", "unhealthy", "rolledback")]
    left = [j for j in jobs.values() if j["result"] is None or j["result"] == "skipped" and j["msg"].startswith("run ge")]
    stay = [j for j in jobs.values() if stuck(j)]
    half = [j for j in jobs.values() if blind(j)]
    down = [j for j in jobs.values() if j.get("down")]
    boot = [j for j in jobs.values() if j["reboot"] and j["kind"] != "host" and j not in bad]
    hosts = [j for j in jobs.values() if j["reboot"] and j["kind"] == "host"]
    look = {id(j): s for s, js in (("same", same), ("ok", ok), ("bad", bad)) for j in js}
    nodes = {g["name"]: [] for g in inv if g["kind"] == "host"}
    for g in inv:
        if g["kind"] != "host":
            nodes.setdefault(g["node"], []).append(look.get(id(jobs.get(g["key"])), "skip"))
    full = sum(not blind(j) for j in same)
    head = {"failed": "is niet goed bijgewerkt", "unhealthy": "heeft je nodig na de update", "rolledback": "is teruggezet"}
    need = [{"name": Said(j["name"]), "head": head[j["result"]], "bad": True, "text": "; ".join(dict.fromkeys([j["msg"], *j["warnings"][-1:]]))[:400]} for j in bad]
    why = {}
    for j in stay:
        why.setdefault("teruggezet, daarom slaat de planning ze over." if j["msg"].startswith("teruggezet op ") else
                       re.split(r"[:(.]", j["msg"])[0].strip() if not re.match(r"^(geen vangnet|niet aangeraakt)", j["msg"]) else j["msg"], []).append(j)
    for text, js in why.items():
        need.append({"name": named([j["name"] for j in js]), "head": "is overgeslagen" if len(js) == 1 else "zijn overgeslagen", "bad": False,
                     "text": js[0]["msg"][:400] if len(js) == 1 else cap(text)})
    left_out = [j for j in half if re.match("vraagt|virus", blind(j))]
    for js, one, many in (([j for j in half if j not in left_out], "kan niet alle updates zien", "kunnen niet alle updates zien"),
                          (left_out, "heeft een update die niet is geplaatst", "hebben een update die niet is geplaatst")):
        if js:
            need.append({"name": named([j["name"] for j in js]), "head": one if len(js) == 1 else many, "bad": False, "text": "; ".join(dict.fromkeys(blind(j) for j in js))[:400]})
    if left:
        need.append({"name": count(len(left), "machine", "machines"), "head": "niet aan de beurt gekomen", "bad": False, "text": named([j["name"] for j in left])})
    for js, text in ((boot, "De updates staan erop, alleen de herstart moet nog."), (hosts, "Nightshift kan de hosts één voor één herstarten: kies op het overzicht Herstart nodig.")):
        if js:
            need.append({"name": named([j["name"] for j in js]), "head": "wacht nog op een herstart" if len(js) == 1 else "wachten nog op een herstart", "bad": False,
                         "text": js[0].get("hold") if len(js) == 1 and js[0].get("hold") else text})
    if hot:
        need.insert(0, {"name": named([j["name"] for j, _ in hot]), "head": "heeft nog een lek dat nu wordt aangevallen" if len(hot) == 1 else "hebben nog een lek dat nu wordt aangevallen", "bad": False,
                        "text": f"De update staat klaar: {named(sorted({x for _, names in hot for x in names}))}"})
    os_of = {g["key"]: g["os"] for g in inv}
    rows = []
    for name, mine, one, many in (("Linux", [j for j in ok if j["kind"] != "host" and os_of.get(j["key"]) != "windows"], "pakket", "pakketten"),
                                  ("Windows", [j for j in ok if os_of.get(j["key"]) == "windows"], "update", "updates"),
                                  ("Proxmox", [j for j in ok if j["kind"] == "host"], "pakket", "pakketten")):
        n = sum(j["updated"] or 0 for j in mine)
        if n:
            rows.append((name, count(n, one, many) + (" geïnstalleerd" if name == "Windows" else " bijgewerkt"), count(len(mine), *(("host", "hosts") if name == "Proxmox" else ("machine", "machines")))))
    gone = sorted({x for j in jobs.values() for x in j.get("removed") or []})
    if gone:
        rows.append(("Verwijderd", join_names(gone[:6]), count(sum(bool(j.get("removed")) for j in jobs.values()), "machine", "machines")))
    long = max(down, key=lambda j: j["down"], default=None)
    notes = [("Langste onderbreking", f"{long['name']}, herstart", clock(long["down"]))] if long else []
    return {"ok": ok, "same": same, "bad": bad, "left": left, "stay": stay, "half": half, "down": down, "need": need, "changes": rows, "notes": notes, "nodes": list(nodes.values()),
            "stats": [(len(ok), "bijgewerkt", "gold"), (full, "waren al bij" if full != 1 else "was al bij", ""), (len(down), "herstart", ""),
                      (len(need), "vragen aandacht" if len(need) != 1 else "vraagt aandacht", "bad" if bad else "gold") if need else (0, "problemen", "ok")]}


def verdict_line(f, what="machines"):
    """The heading and the sentence below it."""
    n, good = len(f["ok"]) + len(f["same"]) + len(f["bad"]) + len(f["left"]) + len(f["stay"]), len(f["ok"]) + len(f["same"])
    good -= len(f["half"])
    if not n:
        return "Er was niets te doen", "Geen enkele machine kwam aan de beurt."
    head = ("Alles is bij" if n == 1 else f"Alle {n} {what} zijn bij") if good == n else f"{good} van {n} {what} {'is' if good == 1 else 'zijn'} bij"
    k = len(f["need"])
    lead = ("Alles draait en er is niets dat je hoeft te doen." if not k else "Eén ding heeft je nodig, de rest draait." if k == 1 else f"{k} dingen hebben je nodig, de rest draait.")
    return head, lead


def run_mail(st):
    """Message after an ordinary run."""
    inv = inventory()[1]
    f = mail_facts({j["key"]: j for j in st["jobs"]}, inv, attacked_in(st))
    head, lead = verdict_line(f)
    title = {"run": "Updates", "check": "Controle", "reboot": "Herstarten", "remove": "Software verwijderen", "repair": "Repareren", "agent": "Guest agent", "upgrade": "Nieuwe hoofdversie"}.get(st["mode"], st["mode"])
    n = len(st["jobs"])
    if st["mode"] != "run":
        # count what really happened: whoever could not be reached or needed nothing is not 'restarted' or 'fine'
        bad, mode = len(f["bad"]), st["mode"]
        for a in f["need"] if mode != "upgrade" else ():       # nothing was updated here
            a["head"] = {"is niet goed bijgewerkt": "ging mis", "heeft je nodig na de update": "heeft je nodig"}.get(a["head"], a["head"])
        did = len(f["ok"]) + (len(f["same"]) if mode in ("check", "repair") else 0)
        word = {"check": "gecontroleerd", "reboot": "herstart", "remove": "opgeschoond", "repair": "nagelopen"}.get(mode, "klaar")
        head = f"{bad} van {n} machines {'ging' if bad == 1 else 'gingen'} mis" if bad else f"{count(did, 'machine', 'machines')} {word}" if did else "Er was niets te doen"
        up = sum(pending(j, "check") for j in st["jobs"]) if mode == "check" else 0
        away = n - did - bad - (len(f["same"]) if mode not in ("check", "repair") else 0)
        f["stats"][0:2] = [(did, word, "gold"), (up, "met updates", "") if mode == "check" else (away, "overgeslagen", "")]
        if mode == "reboot":
            del f["stats"][2]           # is the first one already
        elif mode == "check":
            f["changes"] = []           # what is ready, nothing was installed
        lead = "Er is niets dat je hoeft te doen." if not f["need"] else lead
    elif st["stop"]:
        lead = f"De run is eerder gestopt: {st['stop']}."
    notes = [("Tijdstip", f"{day_name(st['start'])}, {hhmm(st['start'])} tot {hhmm(st['end'] or time.time())}", clock((st["end"] or time.time()) - st["start"])), *f["notes"]]
    return {"cluster": cluster_name(), "title": title, "when": st.get("label") or st["title"], "head": head, "lead": lead, "nodes": f["nodes"], "stats": f["stats"],
            "steps": None, "attention": f["need"], "changes": f["changes"], "notes": notes, "next": None, "url": web_url(), "bad": len(f["bad"]), "run": st["run"],
            "lit": {"check": "Fel verlicht heeft updates, rood vraagt aandacht.", "reboot": "Fel verlicht is herstart, rood vraagt aandacht."}.get(st["mode"], "")}


def round_mail(rd, st, month, why="", wave=None):
    """Message after a patch round, after one wave, or when the round has stopped."""
    inv, got, now = inventory()[1], round_jobs(st), time.time()
    f = mail_facts({k: j for k, (w, j, _) in got.items() if not wave or w == wave}, inv)
    head, lead = verdict_line(f)
    name = f"Patchronde {MAANDEN[int(month[5:]) - 1]}"
    t = rd.times(month, {**st, "early": 0})
    steps, said = [], {"ok": "ok", "late": "bad", "bad": "bad", "busy": "wait", None: "wait"}
    for w, x in st["waves"].items():
        mine = [j for v, j, _ in got.values() if v == w]
        if not mine:
            continue
        bad, left = sum(j["result"] in ("failed", "unhealthy", "rolledback") for j in mine), len(x.get("left", []))
        out = sum(j["result"] == "skipped" for j in mine) - sum(j["key"] in x.get("left", []) for j in mine)
        n = count(len(mine), *(("host", "hosts") if w == "hosts" else ("machine", "machines")))
        steps.append({"name": WAVES[w], "day": day_name(x["start"], True), "when": f"{hhmm(x['start'])} - {hhmm(x['end'] or now) if x.get('end') else '...'}",
                      "s": "bad" if bad else said.get(x.get("state"), "ok"), "n": n + (f", {bad} ging{'en' if bad > 1 else ''} mis" if bad else f", {left} niet op tijd" if left else ", overgeslagen" if out == len(mine) else f", {out} overgeslagen" if out > 0 else ", alles goed")})
    order = list(WAVES)
    steps.sort(key=lambda s: order.index(next(k for k, v in WAVES.items() if v == s["name"])))
    ends = [x["end"] for x in st["waves"].values() if x.get("end") and x.get("runs")]
    text = ("Eerst een testgroep, dan pas de rest." if any(s["name"] == WAVES["test"] for s in steps) and len(steps) > 1 else "") + (
        f" Klaar om {hhmm(max(ends))}, het kon tot {hhmm(t['end'])}." if ends and not why and not wave else "")
    if why:
        waits = why == "wacht op akkoord"
        head = "De patchronde wacht op je akkoord" if waits else "De patchronde staat stil"
        lead = "De testgroep is klaar. Zonder akkoord begint de rest niet." if waits else f"{why[0].upper() + why[1:]}. Er wordt niets meer bijgewerkt tot jij kiest: opnieuw of toch door."
    elif wave:
        name += f", {T(WAVES[wave]).lower() if wave != 'hosts' else 'hosts'}"
    after = rd.times(month_after(month), st)
    nxt = None if why or wave else (f"Volgende ronde: weekend van {day_name(after['begin']).split(' ', 1)[1]}",
                                    (f"De testgroep gaat {day_name(after['test'])} al, de rest zaterdag om {hhmm(after['begin'])}." if after["test"] != after["begin"]
                                     else f"Begint vanzelf op {day_name(after['begin'])} om {hhmm(after['begin'])}."))
    return {"cluster": cluster_name(), "title": name, "when": f"weekend van {day_name(t['begin']).split(' ', 1)[1]}", "head": head, "lead": lead, "nodes": f["nodes"],
            "stats": f["stats"], "steps": steps, "why": text.strip(), "attention": f["need"], "changes": f["changes"], "notes": f["notes"], "next": nxt, "url": web_url(),
            "bad": len(f["bad"]) + bool(why), "held": why}


def mail_text(m):
    """The same message without layout, for ntfy and mail programs that only show text."""
    out = [f"{m['title']}, {m['when']}" if m.get("when") else m["title"], m["head"], m["lead"], "", ", ".join(f"{n} {t}" for n, t, _ in m["stats"])]
    for head, rows in (("Dit vraagt aandacht", [f"{a['name']} {a['head']}" + (f": {a['text']}" if a["text"] else "") for a in m["attention"]]),
                       ("In deze volgorde gepatcht", [f"{s['name']}: {s['day']} {s['when']}, {s['n']}" for s in m["steps"] or []]),
                       ("Wat er is bijgewerkt", [f"{a}: {b}, {c}" for a, b, c in m["changes"]]), ("Wat gebruikers merkten", [f"{a}: {b}, {c}" for a, b, c in m["notes"]])):
        if rows:
            out += ["", T(head).upper(), *(f"  {r}" for r in rows)]
    if m["next"]:
        out += ["", *m["next"]]
    return "\n".join([*out, *(["", m["url"]] if m["url"] else [])])


# ------------------------------------------------------------------ sending
def hiccup(text):
    """An error where trying again makes sense."""
    e = Fail(text)
    e.again = True
    return e


MAIL = {"via": "auto", "server": "", "port": 0, "security": "starttls", "user": "", "from": "", "check": True}
MAIL_TEXT = {"via": "auto, server, host, of proxmox:NAAM (een SMTP-doel uit Proxmox)", "server": "adres van je mailserver", "port": "0 is de standaard bij de beveiliging",
             "security": "starttls, tls of none", "user": "leeg is zonder aanmelden", "from": "afzender, leeg is die van Proxmox", "check": "certificaat van de mailserver controleren"}
MAIL_PORT = {"starttls": 587, "tls": 465, "none": 25}
MAIL_KEY = ETC_PVE / "priv/nightshift-mail.json"        # only readable for root, on all nodes
MAIL_LAST = LOGDIR / "melding.json"
ADDRESS = re.compile(r"[^\s@,;<>\"()]+@[^\s@,;<>\"()]+")


def addresses(text):
    return [x for x in re.split(r"[,;\s]+", text) if x]


def mail_check(d):
    if not isinstance(d, dict):
        raise Usage("[mail]: verkeerd soort waarde")
    for k, v in d.items():
        if k not in MAIL:
            raise Usage(f"[mail]: onbekende instelling {k}")
        if type(v) is not type(MAIL[k]) or isinstance(v, str) and (len(v) > 250 or re.search(r"[\x00-\x20\x7f]", v)):
            raise Usage(f"[mail]: {k}: verkeerd soort waarde")
    d = {**MAIL, **d}
    if not re.fullmatch(r"auto|server|host|proxmox:[A-Za-z][\w.-]*", d["via"]):
        raise Usage("[mail]: via: kies auto, server, host of proxmox:NAAM")
    if d["security"] not in MAIL_PORT:
        raise Usage("[mail]: security: kies uit starttls, tls, none")
    if not 0 <= d["port"] <= 65535:
        raise Usage("[mail]: port: dat is geen poort")
    if d["via"] == "server" and not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?|[0-9a-fA-F:]+", d["server"]):
        raise Usage("[mail]: server: vul het adres van je mailserver in, bijvoorbeeld smtp.bedrijf.nl")
    if d["from"] and not ADDRESS.fullmatch(d["from"]):
        raise Usage(f"[mail]: from: '{d['from']}' is geen mailadres")


def pve_sections(path):
    """A Proxmox configuration file with 'type: name' and indented lines."""
    out, now = [], None
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return out
    for line in lines:
        if m := re.match(r"([a-z-]+):\s+(\S+)\s*$", line):
            now = {"_kind": m[1], "_name": m[2]}
            out.append(now)
        elif now is not None and line[:1].isspace() and line.strip():
            k, _, v = line.strip().partition(" ")
            now.setdefault(k, v.strip())
    return out


def pve_mail():
    """The SMTP targets configured in Proxmox itself (Datacenter, Notifications), without password."""
    return [x for x in pve_sections(ETC_PVE / "notifications.cfg") if x["_kind"] == "smtp" and x.get("server") and x.get("disable") != "1"]


def center(key):
    """One line from datacenter.cfg."""
    try:
        m = re.search(rf"^{key}:\s*(\S+)", (ETC_PVE / "datacenter.cfg").read_text(errors="replace"), re.M)
    except OSError:
        return ""
    return m[1] if m else ""


def mail_key(route):
    """The password belongs to one name on one server: whoever changes the server has to enter it again."""
    return f"{route['user']}@{route['server']}:{route['port']}:{route['security']}"


def mail_route(cfg):
    """Which way the mail goes."""
    d = {**MAIL, **cfg}
    sender = d["from"] or center("email_from") or f"root@{socket.getfqdn()}"
    found = pve_mail()
    via = d["via"] if d["via"] != "auto" else f"proxmox:{found[0]['_name']}" if found else "host"
    if via == "host":
        return {"via": via, "from": sender}
    if via == "server":
        r = {"via": via, "server": d["server"], "security": d["security"], "port": d["port"] or MAIL_PORT[d["security"]], "user": d["user"], "from": sender, "check": d["check"]}
        try:
            key = json.loads(MAIL_KEY.read_text())
            r["password"] = key["password"] if key.get("for") == mail_key(r) else ""
        except (OSError, ValueError, KeyError, AttributeError):
            r["password"] = ""
        return r
    name = via.partition(":")[2]
    x = next((x for x in found if x["_name"] == name), None)
    if not x:
        raise Fail(f"het SMTP-doel {name} bestaat niet meer in Proxmox")
    if x.get("auth-method", "plain") not in ("plain", "login"):
        raise Fail(f"het SMTP-doel {name} meldt zich aan op een manier die hier niet kan, vul bij Nightshift zelf een mailserver in")
    security = {"insecure": "none", "starttls": "starttls"}.get(x.get("mode", "tls"), "tls")
    secret = next((y for y in pve_sections(ETC_PVE / "priv/notifications.cfg") if y["_kind"] == "smtp" and y["_name"] == name), {})
    return {"via": via, "server": x["server"], "security": security, "port": int(x["port"]) if x.get("port", "").isdigit() else MAIL_PORT[security], "user": x.get("username", ""),
            "password": secret.get("password", ""), "from": d["from"] or x.get("from-address") or sender, "check": True}


def said(e):
    """What the mail server itself said, on one line."""
    text = getattr(e, "smtp_error", b"")
    text = text.decode(errors="replace") if isinstance(text, bytes) else str(text)
    return f"{getattr(e, 'smtp_code', '')} {' '.join(text.split())}".strip()[:250]


def trust():
    """Check certificates, but without the formal demands of Python 3.13 that many in-house company certificates fail on."""
    ctx = ssl.create_default_context()
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return ctx


def smtp_login(s, user, password):
    """smtplib can only handle plain letters, a password with é or € has to work too."""
    if (user + password).isascii():
        s.login(user, password)
        return
    s.ehlo_or_helo_if_needed()
    b64 = lambda x: base64.b64encode(x.encode()).decode()
    if "PLAIN" in s.esmtp_features.get("auth", "").upper():
        code, text = s.docmd("AUTH", "PLAIN " + b64(f"\0{user}\0{password}"))
    else:
        code, text = s.docmd("AUTH", "LOGIN " + b64(user))
        if code == 334:
            code, text = s.docmd(b64(password))
    if code != 235:
        raise smtplib.SMTPAuthenticationError(code, text)


def smtp_send(r, msg, to):
    """One attempt at a mail server. Returns the answer of the server, or Fail with a reason you can act on."""
    host, port = r["server"], r["port"]
    place = f"{host} op poort {port}"
    ctx = trust()
    if not r["check"]:
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    try:
        with (smtplib.SMTP_SSL(host, port, timeout=30, context=ctx) if r["security"] == "tls" else smtplib.SMTP(host, port, timeout=30)) as s:
            if r["security"] == "starttls":
                s.starttls(context=ctx)
            if r["user"]:
                if not r["password"]:
                    raise Fail("het wachtwoord van de mailserver is niet ingevuld")
                smtp_login(s, r["user"], r["password"])
            refused = s.send_message(msg, r["from"], to)
            with contextlib.suppress(OSError, smtplib.SMTPException):       # accepted is accepted, however it says goodbye
                s.quit()
            s.close()
            s.sock = None
        if refused:
            who = ", ".join(f"{a} ({c} {t.decode(errors='replace')[:150]})" for a, (c, t) in refused.items())
            raise Fail(f"de mailserver weigert een ontvanger: {who}")
        return
    except smtplib.SMTPAuthenticationError as e:
        raise Fail(f"de mailserver weigert de naam of het wachtwoord: {said(e)}") from None
    except smtplib.SMTPSenderRefused as e:
        raise (hiccup if e.smtp_code // 100 == 4 else Fail)(f"de mailserver weigert afzender {r['from']}: {said(e)}") from None
    except smtplib.SMTPRecipientsRefused as e:
        code, text = next(iter(e.recipients.values()))
        raise (hiccup if code // 100 == 4 else Fail)(f"de mailserver weigert ontvanger {', '.join(e.recipients)}: {code} {text.decode(errors='replace')[:150]}") from None
    except smtplib.SMTPNotSupportedError as e:
        raise Fail(f"{place} kan dit niet, kies een andere beveiliging of vul geen gebruiker in: {e}") from None
    except smtplib.SMTPResponseException as e:
        raise (hiccup if e.smtp_code // 100 == 4 else Fail)(f"de mailserver weigert het bericht: {said(e)}") from None
    except ssl.SSLCertVerificationError as e:
        raise Fail(f"het certificaat van {host} wordt niet vertrouwd: {e.verify_message}") from None
    except ssl.SSLError:
        raise Fail(f"{place} spreekt deze beveiliging niet, kies een andere beveiliging of poort") from None
    except socket.gaierror:
        raise hiccup(f"mailserver {host} is niet te vinden") from None
    except (OSError, smtplib.SMTPException) as e:
        raise hiccup(f"geen antwoord van mailserver {place}: {e}") from None


def host_send(msg, to):
    """Through the mail program of this host. That accepts anything, so check afterwards whether the message really left.
    Returns (what there is to report, whether it certainly arrived)."""
    tool = shutil.which("sendmail", path=os.environ.get("PATH", "") + ":/usr/sbin")
    if not tool:
        raise Fail("deze host heeft geen mailprogramma, stel een mailserver in")
    r = subprocess.run([tool, "-i", "-f", email.utils.parseaddr(msg["From"])[1], "--", *to], input=msg.as_bytes(), capture_output=True, timeout=60)
    if r.returncode:
        raise Fail(f"het mailprogramma van deze host weigert het bericht: {r.stderr.decode(errors='replace').strip()[:200]}")
    end, later = time.time() + quick(30), ""
    while time.time() < end:
        time.sleep(quick(2))
        try:
            log = subprocess.run(["journalctl", "--since", "-5min", "-o", "cat", "--no-pager", "-t", "postfix/cleanup", "-t", "postfix/smtp", "-t", "postfix/local", "-t", "postfix/error",
                                  "-t", "postfix/virtual", "-t", "postfix/pipe", "-t", "postfix/lmtp"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.TimeoutExpired):
            break
        ids = re.findall(rf"^(\w+): message-id={re.escape(msg['Message-ID'])}", log, re.M)
        rows = re.findall(rf"^(?:{'|'.join(ids)}): to=<([^>]*)>.*? relay=([^,]*),.*? status=(\w+) \((.*)\)$", log, re.M) if ids else []
        later = ""
        for who, _, status, why in rows:
            if status != "sent":
                if re.search(r":25: (Connection timed out|Connection refused|No route to host|Network is unreachable)", why):
                    raise Fail(f"geen verbinding naar buiten over poort 25, dus deze host kan de mail naar {who} niet zelf bezorgen. Kies bij Meldingen een mailserver")
                if status != "deferred":        # deferred is not failed: the mail program keeps trying for days
                    raise Fail(f"deze host krijgt de mail niet weg naar {who}: {why[:250]}")
                later = f"nog onderweg naar {who}, wordt vanzelf opnieuw geprobeerd: {why[:250]}"
        if len(rows) >= len(to) and not later:
            return f"aangenomen door {rows[-1][1].partition('[')[0]}", True
    return later or "afgegeven aan het mailprogramma van deze host, niet te zien of het aankwam", False


class Stay(urllib.request.HTTPRedirectHandler):
    """A redirect turns a POST into a GET without a message, and the receiver still says 200."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Fail(f"{urllib.parse.urlsplit(req.full_url).hostname} verwijst door naar {urllib.parse.urlsplit(newurl).scheme}://{urllib.parse.urlsplit(newurl).hostname}, vul dat adres in")


def around(host):
    """The proxy from Proxmox (Datacenter, Options), "" for an address in the own network, and None if none is set there."""
    proxy = center("http_proxy")
    try:
        inside = not ipaddress.ip_address(host).is_global
    except ValueError:
        inside = "." not in host or host.endswith((".local", ".lan", ".internal", ".home.arpa"))
    return None if not proxy else "" if inside else proxy


def opener(url, hop=Stay):
    proxy = getattr(OWN_WAY, "proxy", None) or around(urllib.parse.urlsplit(url).hostname or "")
    return urllib.request.build_opener(hop, urllib.request.HTTPSHandler(context=trust()), urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else None if proxy is None else {}))


def web_send(url, data, head):
    host = urllib.parse.urlsplit(url).hostname or ""
    try:
        with opener(url).open(urllib.request.Request(url, data, {"User-Agent": f"Nightshift/{VERSION}", **head}), timeout=30) as a:
            answer = a.read(300).decode(errors="replace").strip()
        if host.endswith(".webhook.office.com") and answer not in ("1", "") and "failed" in answer:     # says 200 and still went wrong
            raise Fail(f"{host} weigert het bericht: {answer[:200]}")
    except urllib.error.HTTPError as e:
        why = {401: "aanmelden is nodig", 403: "geen toegang", 404: "dit adres bestaat niet"}.get(e.code, " ".join(e.read(300).decode(errors="replace").split())[:200])
        raise (hiccup if e.code >= 500 or e.code == 429 else Fail)(f"{host} weigert het bericht: {e.code}, {T(why)}") from None
    except ssl.SSLCertVerificationError as e:
        raise Fail(f"het certificaat van {host} wordt niet vertrouwd: {e.verify_message}") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            raise Fail(f"het certificaat van {host} wordt niet vertrouwd: {e.reason.verify_message}") from None
        raise hiccup(f"geen antwoord van {host}: {e.reason}") from None
    except http.client.InvalidURL:              # its text shows the address, and that is a secret
        raise Fail("dit adres klopt niet") from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise hiccup(f"geen antwoord van {host}: {e}") from None


def hook_body(url, subject, text, m, extra):
    """Every chat service wants the message in its own form; everything else gets all data."""
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    # What a machine says about itself is in this text: it may not call everybody (Mattermost), nor show a link under other words (Teams, Discord)
    text = re.sub(r"(?i)@(?=(all|channel|here|everyone)(\b|_))", "@\u200b", text.replace("](", "] ("))
    if host == "hooks.slack.com" or host == "chat.googleapis.com":       # escaped: otherwise a text from a machine can call everybody
        return {"text": html.escape(f"*{subject}*\n{text}"[:3500], quote=False)}
    if host in ("discord.com", "discordapp.com"):
        return {"content": f"**{subject}**\n{text}"[:1990], "allowed_mentions": {"parse": []}}
    if host.endswith((".webhook.office.com", ".logic.azure.com", ".powerplatform.com")):
        block = lambda t, **k: {"type": "TextBlock", "text": t, "wrap": True, **k}
        card = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4",
                "body": [block(subject, weight="Bolder", size="Medium"), *(block(x) for x in text[:9000].split("\n\n") if x.strip())],
                "actions": [{"type": "Action.OpenUrl", "title": "Nightshift", "url": m["url"]}] if m.get("url") else []}
        return {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": card}]}
    return {"subject": subject, "text": text, "message": text, **{k: m[k] for k in ("cluster", "title", "head", "lead", "attention")}, **(extra or {})}


def place_of(dest, cfg=None):
    """Where a message goes, without secrets: of a webhook the whole address is secret."""
    kind, _, addr = dest.partition(":")
    return ", ".join(addresses(addr)) if kind == "mail" else urllib.parse.urlsplit(addr).hostname or kind


def save_mail_key(password):
    """Saves the password with the mail server configured now; empty removes it."""
    r = mail_route(load_config()["mail"])
    if not password or r["via"] != "server" or not r["user"]:
        MAIL_KEY.unlink(missing_ok=True)
        return
    MAIL_KEY.parent.mkdir(mode=0o700, exist_ok=True)
    tmp = MAIL_KEY.with_name(MAIL_KEY.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({"for": mail_key(r), "password": password}, f)
    os.replace(tmp, MAIL_KEY)


def mail_info(cfg):
    """Everything about sending for the screen, without the password itself."""
    out = {"targets": [{"name": x["_name"], "server": x["server"], "from": x.get("from-address", "")} for x in pve_mail()], "last": last_message()}
    try:
        r = mail_route(cfg["mail"])
        out["route"] = {k: v for k, v in r.items() if k != "password"}
        out["key"] = bool(r.get("password"))
    except Fail as e:
        out["wrong"] = str(e)
    return out


def last_message():
    try:
        d = json.loads(MAIL_LAST.read_text())
        return {"at": float(d["at"]), "ok": d["ok"] is True, "sure": d.get("sure") is not False and not str(d["how"]).startswith("afgegeven"), "to": str(d["to"]), "how": str(d["how"]), "msg": str(d["msg"]), "test": d["test"] is True, "seen": d.get("seen") is True}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def hide_message(at):
    """Remove the notice about a failed message from the front page; it stays with the settings."""
    d = last_message()
    if d and d["at"] == at:         # something new went wrong meanwhile: that simply stays
        write_atomic(MAIL_LAST, json.dumps({**d, "seen": True}, ensure_ascii=False))


def send_mail(dest, m, extra=None, test=False):
    """Sends the message by mail (with layout), ntfy (text) or webhook (json), and remembers how that ended."""
    if not dest:
        return
    out = {"at": time.time(), "ok": False, "sure": False, "to": place_of(dest), "how": "", "msg": "afgebroken", "test": test}
    waits = [] if test else [20, 60, 180]
    try:
        while True:
            try:
                how, sure = send_once(dest, m, extra)
                out.update(ok=True, sure=sure, how=how, msg="")
                return out
            except Fail as e:
                if not e.again or not waits:       # only after a hiccup does trying again make sense
                    raise
                time.sleep(quick(waits.pop(0)))
    except Exception as e:
        out.update(ok=False, msg=str(e)[:500])
        raise Fail(out["msg"]) from None
    finally:
        with contextlib.suppress(OSError):
            LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            write_atomic(MAIL_LAST, json.dumps({**out, "at": time.time()}, ensure_ascii=False))


def send_once(dest, m, extra=None):
    m = T_all(m, ("cluster", "nodes", "url", "run", "bad", "lit"))
    kind, _, addr = dest.partition(":")
    subject, text = f"Nightshift {m['cluster']}: {m['head']}", mail_text(m)
    if kind == "mail":
        r, to = mail_route(load_config()["mail"]), addresses(addr)
        msg = email.message.EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = email.utils.formataddr(("Nightshift", r["from"])), ", ".join(to), subject
        msg["Date"], msg["Message-ID"] = email.utils.formatdate(localtime=True), email.utils.make_msgid("nightshift", r["from"].rpartition("@")[2])
        msg["Auto-Submitted"] = "auto-generated"        # otherwise an out-of-office assistant answers
        msg.set_content(text + "\n")
        msg.add_alternative(mail_html(m), subtype="html")
        msg.get_payload()[1].add_related(skyline(m["nodes"], m["cluster"]), "image", "png", cid="<nacht>", disposition="inline", filename="nightshift.png")
        if r["via"] != "host":
            smtp_send(r, msg, to)
            return f"aangenomen door {r['server']}", True
        return host_send(msg, to)
    if kind == "ntfy":
        head = {"Title": subject.encode("ascii", "replace").decode(), **({"Priority": "high", "Tags": "warning"} if m.get("bad") else {})}
        web_send(addr, text.encode()[:3900].decode(errors="ignore").encode(), head)
    else:
        web_send(addr, json.dumps(hook_body(addr, subject, text, m, extra)).encode(), {"Content-Type": "application/json"})
    return f"aangenomen door {place_of(dest)}", True


def test_message():
    """A single message that looks like an ordinary report; returns how it ended."""
    cfg = load_config()
    if not cfg["notify"]:
        raise Fail("er is nog geen melding ingesteld")
    return send_mail(cfg["notify"], {"cluster": cluster_name(), "title": "Testbericht", "when": "", "head": "Meldingen werken", "lead": "Dit is een testbericht. Verslagen van Nightshift komen voortaan hier aan.",
                                     "nodes": [], "stats": [], "steps": None, "attention": [], "changes": [], "notes": [], "next": None, "url": web_url(), "bad": 0}, test=True)
