# ------------------------------------------------------------------ screen and report
C = {"red": "31", "green": "32", "yellow": "33", "blue": "36", "dim": "2", "bold": "1", "head": "1;36"}
LOOK = {  # result -> (sign, colour, text)
    "ok": ("✔", "green", "klaar"), "uptodate": ("✔", "green", "up-to-date"),
    "unhealthy": ("!", "yellow", "nakijken"), "failed": ("✘", "red", "mislukt"),
    "rolledback": ("↶", "yellow", "teruggedraaid"), "skipped": ("–", "dim", "overgeslagen")}
OLD_BACKUP = 8 * 86400      # older than this stands out, even with only a weekly backup
# Messages: (pattern, short text in the table, heading in the report, detail per machine). Most important first.
NOTES = [(re.compile(p), short, title, detail) for p, short, title, detail in (
    (r"^service omgevallen[^:]*: (.*)", "gestopt: {1}", "Service omgevallen", "{1}"),
    (r"^poort luistert niet meer[^:]*: (.*)", "poort dicht: {1}", "Poort luistert niet meer", "{1}"),
    (r"^werkt niet meer: (.*)", "werkt niet meer", "Werkt niet meer sinds de update", "{1}"),
    (r"^(?:werkt niet|werkte vooraf al niet): (.*)", "werkt niet", "Hoort te werken, maar doet het niet", "{1}"),
    (r"^niet na te kijken: (.*)", "niet na te kijken", "Hoort te werken, maar is hier niet na te kijken", "{1}"),
    (r"^service (\S+) draait niet", "{1} draait niet", "Service draait niet", "{1}"),
    (r"^(apt/dpkg|apk) is kapot, vanzelf", "{1} is kapot", "Pakketbeheer is kapot, vanzelf repareren staat uit", "{1}"),
    (r"^bestandsconflict", "pakketconflict", "Conflict tussen pakketten, vanzelf oplossen staat uit", ""),
    (r"vanzelf repareren staat uit", "Windows Update kapot", "Windows Update is kapot, vanzelf repareren staat uit", "{0}"),
    (r"^vervolg: (.*)", "vervolg nodig", "Vanzelf repareren lukte niet, dit is de volgende stap", "{1}"),
    (r"^beschadigd in Windows: (.*)", "Windows beschadigd", "Beschadigde onderdelen van Windows", "{1}"),
    (r"^DISM kon het Windows-onderdelenarchief niet herstellen \((.*)\)", "Windows beschadigd", "DISM kon Windows niet herstellen", "{1}"),
    (r"^er staat nog een herstart open", "eerst herstarten", "Eerst herstarten, daarna nog eens Repareren", ""),
    (r"^repareren hielp deze week al niet", "kies Repareren", "Repareren hielp deze week al niet en is niet herhaald", ""),
    (r"^deze VM heeft geen cd-station", "geen cd-station", "Geen cd-station voor een Windows-ISO", "voeg er een toe, zet de VM uit en aan en kies Repareren"),
    (r"^niet geinstalleerd \((.*\))\): (.*)", "update mislukt", "Update niet geïnstalleerd", "{2}: {1}"),
    (r"^Docker-project (.*) niet bijgewerkt, alles draait nog.*?: (.*)", "Docker niet bijgewerkt", "Docker-project niet bijgewerkt, de vorige versie draait nog", "{1}: {2}"),
    (r"^Docker-container (\S+) hoort bij project '?([^' ]+)'?,.*? service '(.*?)' .*", "{1} niet meer in compose", "Container staat niet meer in het compose-bestand",
     "{1} (project {2}): niet meer nodig? docker rm -f {1}"),
    (r"^de eigen opdracht (.*)", "eigen opdracht mislukt", "Eigen opdracht gaf een fout", "{1}"),
    (r"^nog maar (.*?) vrij", "nog {1} vrij", "Weinig ruimte op de schijf", "{0}"),
    (r"^(\S+) is beschermd", "{1} is beschermd", "Beschermd, wordt niet verwijderd", "{1}"),
    (r"^(\S+) niet verwijderd, want[^:]*: (.*)", "{1} niet verwijderd", "Niet verwijderd, want dan verdwijnt er meer", "{1}: {2}"),
    (r"^(\S+) kon niet worden (verwijderd|geinstalleerd)(.*)", "{1} niet {2}", "Software verwijderen of installeren mislukt", "{0}"),
    (r"^(\S+) niet geinstalleerd, zie", "{1} niet geïnstalleerd", "Installeren zou iets anders verwijderen", "{1}"),
    (r"^ontbreekt[^:]*: (.*)", "{1} ontbreekt", "Software die er hoort te staan, ontbreekt", "{0}"),
    (r"^apt/dpkg is kapot", "apt is kapot", "apt/dpkg is kapot: 'run' of 'repair' probeert dit te herstellen", ""),
    (r"^apk is kapot", "apk is kapot", "apk is kapot: 'run' of 'repair' probeert dit te herstellen", ""),
    (r"^kapotte pakketten gerepareerd", "apk gerepareerd", "Pakketten waren kapot en zijn gerepareerd met apk fix", ""),
    (r"^Alpine draait hier vanuit", "draait vanuit geheugen", "Draait vanuit het geheugen: updates zijn na een herstart weg", ""),
    (r"^Windows Update (?:was defect|hersteld) .*?(0x\w+).*?: (.*)", "Windows Update gerepareerd", "Windows Update was kapot en is gerepareerd", "{1}: {2}"),
    (r"^al geprobeerd: (.*)", "", "Al geprobeerd om Windows te repareren", "{1}"),
    (r"^kapotte apt/dpkg-toestand", "apt gerepareerd", "apt/dpkg was kapot en is gerepareerd", ""),
    (r"^deze versie \((.*)\) krijgt geen", "OS te oud", "Krijgt geen beveiligingsupdates meer: plan een upgrade", "{1}"),
    (r"^sleutel van repo[^:]*: (.*)", "repo-sleutel verlopen", "Sleutel van een repo ontbreekt of is verlopen", "{1}"),
    (r"^sleutel van (\S+) vernieuwd", "repo-sleutel vernieuwd", "Sleutel van een repo is vernieuwd", "{1}"),
    (r"^repo bestaat niet[^:]*: (.*)", "repo bestaat niet", "Repo bestaat niet meer", "{1}"),
    (r"^repo niet bereikbaar: (.*)", "repo onbereikbaar", "Repo niet bereikbaar", "{1}"),
    (r"enterprise-repo", "enterprise-repo", "Proxmox enterprise-repo", "{0}"),
    (r"^repository (\S+) (.*bestaat niet meer.*)", "repo bestaat niet meer", "Repository die niet meer bestaat", "{1} {2}"),
    (r"^app (\S+) wacht: de schijf", "{1}: schijf te vol", "App niet bijgewerkt: schijf voor meer dan 80% vol", "{1}"),
    (r"^app (\S+): de updater is niet op te halen", "{1}: geen updater", "Updater van de app is niet op te halen", "{1}"),
    (r"^apps niet bijgewerkt, want[^:]*: (.*)", "apps zonder vangnet", "Apps niet bijgewerkt, want er is geen vangnet", "{1}"),
    (r"^app (\S+) niet bijgewerkt: (.*)", "{1} niet bijgewerkt", "App niet bijgewerkt", "{1}: {2}"),
    (r"^geen backup bevestigd", "geen backup bevestigd", "Backup nog niet bevestigd, daarom niet bijgewerkt", ""),
    (r"^eigen commando's en software", "beperkt account", "Eigen commando's en software verwijderen of toevoegen gaan niet via het beperkte account", ""),
    (r"^geen vangnet: deze machine staat buiten", "zonder vangnet", "Zonder vangnet bijgewerkt, want buiten Proxmox", ""),
    (r"^op hold gezet: (.*)", "pakketten op hold", "Pakketten op hold, worden niet bijgewerkt", "{1}"),
    (r"^(\d+) pakket\(ten\) nog niet bijgewerkt[^:]*: (.*)", "{1} pakketten wachten",
     "Pakketten tegengehouden of gefaseerd, komen later", "{1}: {2}"),
    (r"^geen verse backup en geen snapshot mogelijk \((.*)\)", "geen snapshot mogelijk",
     "Snapshot kan niet en er is geen verse backup", "{1}"),
    (r"^via de host: in snapshot (\S+)", "snapshot met tijdelijke kaart", "In een snapshot zit een tijdelijke netwerkkaart", "{0}"),
    (r"^via de host: (.*)", "via de host: kijk even na", "Bijwerken via de host", "{1}"),
    (r"^via de host niet doorgelaten: (.*)", "niet doorgelaten", "Niet doorgelaten bij het bijwerken via de host", "{1}"),
    (r"^vastgezet[^:]*: (.*)", "vastgezet: {1}", "Vastgezet, wordt niet bijgewerkt", "{1}"),
    (r"^(\d+) gewone updates wachten", "{1} gewone wachten", "Gewone updates wachten, alleen beveiliging gaat mee", "{1}"),
    (r"^deze versie \((.*)\) krijgt nog updates tot (.*):", "updates tot {2}", "Krijgt binnenkort geen updates meer", "{1}, tot {2}"),
    (r"^zelf gekozen, terwijl (\S+)", "{1} niet in orde", "Zelf gekozen, terwijl de andere van het paar niet in orde was", "{1}"),
    (r"^niet te zien of (\S+) goed draait", "", "Niet te zien of de andere van het paar goed draait", "{1}"),
    (r"^draait nog op een oude versie: (.*)", "oude versie in gebruik", "Diensten draaien nog op de oude versie, een herstart lost dat op", "{1}"),
    (r"^(\d+) ongebruikte pakketten", "{1} ongebruikt", "Ongebruikte pakketten, opruimen staat uit", "{1}"),
    (r"^(\d+) oude bibliotheken van een vorige versie[^:]*: (.*)", "{1} oude bibliotheken", "Oude bibliotheken van een vorige versie, opruimen staat uit", "{1}: {2}"),
    (r"^(\d+) oude bibliotheken blijven staan[^:]*: (.*)", "", "Oude bibliotheken die nog gebruikt worden, die blijven staan", "{1}: {2}"),
    (r"^(\d+) programma's buiten het pakketbeheer[^:]*: (.*)", "", "Programma's buiten het pakketbeheer, die werk je zelf bij", "{1}: {2}"),
    (r"^Docker: (\d+) oude images", "{1} oude images", "Oude Docker-images, opruimen staat uit", "{1}"),
    (r"^Alpine kent geen", "alles gaat mee", "Alpine kent geen aparte beveiligingsupdates, daarom gaat alles mee", ""),
    (r"^(\d+) pakket\(ten\) niet uit een repo[^:]*: (.*)", "{1} pakketten zonder repo",
     "Pakketten zonder repo, daar zijn geen updates voor te vinden", "{1}: {2}"),
    (r"^nieuwe standaardconfig[^:]*: (.*)", "nieuwe config", "Nieuwe standaardconfig om te vergelijken", "{1}"),
    (r"^ook aanwezig.*--extras (.*)", "{1} gaat niet mee", "Gaat niet mee zonder --extras", "{1}"),
    (r"^gaat niet via de host: (.*)", "{1} gaat niet mee", "Gaat niet mee bij bijwerken via de host", "{1}"),
    (r"^(?:Docker|docker|met 'docker run')", "Docker", "Docker", "{0}"),
    (r"^nieuwe hoofdversie, kijk[^:]*: (.*)", "nieuwe hoofdversie", "App kreeg een nieuwe hoofdversie, kijk hem even na", "{1}"),
    (r"^app (\S+) staat nog op (.*?): .*versie (.*?) over", "", "Deze versie slaat de updater van de app zelf over", "{1} {3}"),
    (r"^app (\S+) gaat niet vanzelf: die", "{1} zelf bijwerken", "App werk je bij via de eigen interface", "{1}"),
    (r"^app (\S+) gaat niet vanzelf: de", "{1} zelf bijwerken", "Updater van de app stelt vragen: geef zelf 'update' in de machine", "{1}"),
    (r"^app (\S+) heeft een nieuwe hoofdversie \((.*?)\)", "{1} {2} beschikbaar", "Nieuwe hoofdversie, die stap doe je met de handleiding van de maker", "{1} {2}"),
    (r"^app (\S+) wacht: versie (.*?) ging mis op (.*?),", "{1} wacht een week", "App ging mis, volgende poging na een week", "{1} {2}, {3}"),
    (r"Proxmox-helper-script", "app zelf bijwerken",
     "App zelf bijwerken: geef 'update' in de container (Proxmox-helper-script)", ""))]
INFO = next(i for i, x in enumerate(NOTES) if x[0].pattern.startswith("^vastgezet"))   # from here on: no action needed
SKIPS = [(re.compile(p), short, title, detail) for p, short, title, detail in (
    (r"^staat uit$", "staat uit", "Staat uit", ""),
    (r"^staat uit, en de host", "staat uit, te weinig geheugen", "Staat uit, en te weinig geheugen om hem even aan te zetten", ""),
    (r"^niet bereikbaar via SSH: (.*)", "niet bereikbaar", "Niet bereikbaar via SSH", "{1}"),
    (r"^guest agent staat uit", "guest agent uit", "Guest agent staat uit", ""),
    (r"^guest agent reageert niet", "guest agent reageert niet", "Guest agent reageert niet", ""),
    (r"^(.*) werkt zichzelf bij", "werkt zichzelf bij", "Werkt zichzelf bij, via de eigen interface", "{1}"),
    (r"^(.*) wordt nog niet ondersteund", "niet ondersteund", "Niet ondersteund (zie: nightshift help systems)", "{1}"),
    (r"^wacht op de testgroep", "{0}", "Wacht op de testgroep", "{0}"),
    (r"^wacht op jouw keuze: (.*)", "wacht op jouw keuze", "Wacht op jouw keuze, na een proef op een kopie", "{1}"),
    (r"^Home Assistant kent geen aparte", "alleen beveiliging", "Home Assistant gaat niet mee met alleen beveiliging", ""),
    (r"^Home Assistant kun je alleen", "kan hier niet", "Home Assistant: alleen controleren, bijwerken en herstarten", ""),
    (r"^Proxmox kent geen aparte", "alleen beveiliging", "Hosts gaan niet mee met alleen beveiliging", ""),
    (r"^geen backup bevestigd", "geen backup bevestigd", "Backup nog niet bevestigd", ""),
    (r"^het beperkte account (.*)", "beperkt account", "Beperkt account", "{0}"),
    (r"^geen verse backup", "geen verse backup", "Geen verse backup (--with-backup)", ""),
    (r"^via de host: (.*)", "niet via de host", "Bijwerken via de host kan nu niet", "{1}"),
    (r"^niet aangeraakt, want", "{0}", "Niet aangeraakt", "{0}"),
    (r"^run ge(?:stopt|forceerd)", "run gestopt", "Niet aan de beurt gekomen, run gestopt", ""))]
HINTS = {"Guest agent staat uit": ["firewall of ander apparaat: bijwerken via de eigen interface",
                                   "Linux:   apt install qemu-guest-agent (Alpine: apk add, rc-update add)",
                                   "Windows: guest-agent\\qemu-ga-x86_64.msi van de virtio-win-iso",
                                   "daarna op de node: qm set ID --agent 1, en de VM uit en aan"],
         "Guest agent reageert niet": ["in de VM: installeer of start de guest agent"]}


# What someone can do about it when a run went wrong. The first that fits counts
ADVICE = [(re.compile(p), text) for p, text in (
    (r"ging mis en is|teruggedraaid", "Bekijk in het logboek wat er misging voordat je het opnieuw probeert"),
    (r"hangt:", "Kijk in Proxmox op de console van deze machine of daar iets op antwoord wacht"),
    (r"niet teruggekomen", "Kijk in Proxmox op de console waarom deze machine niet opstart"),
    (r"bijna vol|te weinig ruimte", "Maak ruimte vrij of vergroot de schijf, en werk daarna opnieuw bij"),
    (r"bezet door een ander proces|installeert zelf nog iets", "Wacht tot dat klaar is en probeer het opnieuw"),
    (r"(repo|server \S+) (niet )?bereikbaar|geen verbinding", "Kijk of de machine bij haar pakketbron kan: internet, DNS en proxy"),
    (r"belangrijke pakketten|zou verwijderen", "Kijk in het logboek welke pakketten zouden verdwijnen, en werk deze machine zelf bij"),
    (r"eigen opdracht", "Kijk je eigen opdracht na, die staat bij de vaste regels van deze machine"),
    (r"ook na reparatie|niet worden gerepareerd|hielp deze week al niet|niet te herstellen", "Vanzelf repareren lukte niet. In het logboek staat wat er al is geprobeerd"),
    (r"upgrade mislukt|niet in orde|is kapot|berekenen|0x[0-9A-Fa-f]{8}", "Kies Repareren, en daarna opnieuw Bijwerken"),
    (r"werkt niet meer: ", "Kijk in de machine waarom dit niet meer werkt, of ga terug naar de snapshot als die er is"),
    (r"service|poort", "Kijk waarom de service niet start, of ga terug naar de snapshot als die er is"))]


def advice(j, mode):
    """[[heading, text]]: how a machine was left behind after something went wrong, and what to do. Only what is really known."""
    res = j.get("result")
    if res not in ("failed", "unhealthy", "rolledback") or mode == "check":
        return []
    text = "; ".join([j.get("msg") or "", *(j.get("warnings") or [])])
    now = {"rolledback": "Teruggezet naar de snapshot, de updates zijn er weer af", "unhealthy": "Bijgewerkt, maar niet alles draait zoals ervoor"}.get(res) or (
        "Er is niets veranderd" if re.search(r"niets (bijgewerkt|veranderd|verwijderd)", j.get("msg") or "") else
        "Een deel van de updates kan al geïnstalleerd zijn" if j.get("changed") else "")
    todo = next((t for rx, t in ADVICE if rx.search(j.get("msg") or "")), None) or next((t for rx, t in ADVICE if rx.search(text)), "Kijk in het logboek wat er misging en probeer het opnieuw")
    return [[a, b] for a, b in (("Stand nu", now), ("Wat te doen", todo)) if b]


def paint(text, color, on=True):
    return f"\033[{C[color]}m{text}\033[0m" if on and color and "NO_COLOR" not in os.environ else text


def cut(text, width):
    text = str(text)
    return (text if len(text) <= width else text[:max(0, width - 1)] + "…").ljust(width)


def bar(pct, size=10):
    n = max(0, min(size, round(pct * size / 100)))
    return "█" * n + "░" * (size - n) + f" {pct:3d}%"


def job_id(j):
    return {"host": "host", "ext": "ext"}.get(j["kind"], j["key"])


def explain(text, table):
    """Message -> (order, short text, heading, detail per machine)."""
    for i, (rx, short, title, detail) in enumerate(table):
        m = rx.search(text)
        if m:
            fill = [text, *(x or "" for x in m.groups())]
            return i, short.format(*fill).strip(), title, detail.format(*fill).strip()
    return len(table), text, "", text


def pending(j, mode):
    """Did a check find something that really is ready? Windows also fetches virus definitions by itself."""
    return (mode == "check" or mode == "run" and j.get("look")) and j["result"] == "ok" and j["msg"] != "alleen virusdefinities"


def verdict(j, mode):
    """(sign, colour, status) of a machine."""
    mode = "check" if mode == "run" and j.get("look") else mode      # only looked, nothing done
    if not j["result"]:
        if j["start"]:
            return "▶", "yellow" if j.get("stalled") else "blue", j["phase"]
        return "·", "dim", "wacht"
    mark, col, text = LOOK[j["result"]]
    if j["result"] in ("ok", "uptodate"):
        ok = j["result"] == "ok"
        m = re.match(r"\d{1,6}", j["msg"])
        n = (int(m[0]) if m else 0) + (j.get("apps") or 0)
        if mode == "check" and ok and not pending(j, mode):
            text = LOOK["uptodate"][2]
        elif mode == "check" and ok:
            mark, col, text = "▲", "blue", ("1 update" if n == 1 else f"{n} updates") if n else "iets te doen"
        elif mode in ("run", "repair") and ok and n:
            text = f"{n} bijgewerkt"
        elif mode == "repair":
            text = "in orde"
        elif mode == "reboot":
            text = "herstart" if ok else "niet nodig"
        elif mode == "agent":
            text = "agent werkt"
        elif mode == "remove":
            text = "verwijderd" if ok else "niet aanwezig"
    return mark, col, text


def remark(j, mode):
    """Last column of the table: in short what is going on."""
    if not j["result"]:
        if not j["start"]:
            return "", None
        if j.get("stalled"):
            return "hangt? al een tijd geen voortgang", "yellow"
        return bar(j["pct"]) if j["pct"] is not None else clock(time.time() - j["start"]), "blue"
    if j["result"] == "skipped":
        return explain(j["msg"], SKIPS)[1], "dim"
    if j["result"] in ("failed", "rolledback"):
        return j["msg"], LOOK[j["result"]][1]
    msg = "" if mode in ("repair", "reboot") and j["result"] != "unhealthy" else re.sub(
        r"^(\d+ (updates|pakketten)( beschikbaar)?|al bijgewerkt|herstart is niet nodig|staat hier niet op)(, | en )?",
        "", j["msg"])
    if mode == "check" and j["result"] == "ok" and not pending(j, mode):
        msg = "nieuwe virusdefinities"
    if mode == "remove" and j["result"] == "ok":
        msg = j["msg"] if j["autoremoved"] or not j["agents"] else join_names(j["agents"])
    if mode == "check" and j.get("sec") and j["result"] == "ok":
        msg = " · ".join(x for x in (f"{j['sec']} beveiliging", msg) if x)
    notes = sorted(explain(w, NOTES)[:2] for w in j["warnings"])
    return " · ".join(dict.fromkeys(x for x in [msg, *(n[1] for n in notes)] if x)), (
        "yellow" if any(not INFO <= n[0] < len(NOTES) for n in notes) else "dim")


def backup_look(j, now):
    net = j["net"].removeprefix("backup ")
    old = j.get("btime") and now - j["btime"] > OLD_BACKUP
    return net, "red" if net == "geen" else "yellow" if old else "dim"


SORTS = ("id", "naam", "node", "soort", "status", "reboot", "backup", "opmerking")
LIST_SORTS = ("id", "naam", "node", "soort", "os", "status", "bereikbaar", "backup", "tags")


def ordered(rows, value, reverse=False):
    """Sorts; rows without a value (None) always stay at the end."""
    known = [r for r in rows if value(r) is not None]
    return sorted(known, key=value, reverse=reverse) + [r for r in rows if value(r) is None]


def arrange(st, order):
    """The machines by the chosen column; order = (column, reversed). What needs attention is then on top."""
    col, reverse = order or (None, False)
    jobs, mode = st["jobs"], st["mode"]
    if not col:
        return jobs[::-1] if reverse else jobs
    place = {id(j): i for i, j in enumerate(jobs)}
    rank = {"failed": 0, "unhealthy": 1, "rolledback": 2, "ok": 5, "uptodate": 6, "skipped": 7}

    def value(j):
        if col == "id":
            return place[id(j)]
        if col == "status":     # failed, busy, waiting, most updates, up to date, skipped
            m = re.match(r"\d{1,6}", j["msg"]) if j["result"] == "ok" else None
            now = "uptodate" if mode == "check" and j["result"] == "ok" and not pending(j, mode) else j["result"]
            return rank.get(now, 3 if j["start"] else 4), -int(m[0]) if m else 0
        if col == "reboot":
            return 0 if j["reboot"] else None
        if col == "backup":     # no backup, then the oldest
            return 0 if j["net"] == "geen" else j.get("btime") or (
                time.time() if j["net"] in ("snapshot", "nieuwe backup") else None)
        if col == "opmerking":
            return (remark(j, mode)[0].lower() or None) if j["result"] else None
        return j[{"naam": "name", "node": "node", "soort": "kind"}[col]].lower()
    return ordered(jobs, value, reverse)


def columns(st, width):
    """The columns that fit, with their width."""
    jobs = st["jobs"]

    def widest(get, low, high):
        return max([low, *(min(high, len(get(j))) for j in jobs)])
    cols = [("ID", widest(job_id, 5, 9)), ("NAAM", widest(lambda j: j["name"], 8, 24)), ("NODE", widest(lambda j: j["node"], 5, 12)),
            ("SOORT", 6), ("STATUS", 18), ("REBOOT", 7),
            ("BACKUP", widest(lambda j: T(j["net"].removeprefix("backup ")), 11, 13))]
    if st["mode"] == "reboot":
        cols = [c for c in cols if c[0] != "REBOOT"]
    for drop in ("SOORT", "NODE", "BACKUP"):    # narrow screen: leave out the least important
        if width - sum(w + 2 for _, w in cols) >= 24:
            break
        cols = [c for c in cols if c[0] != drop]
    return cols


def table(st, width, color=True, order=None):
    """(heading, function that turns a machine into a line), matching the width."""
    mode, cols = st["mode"], columns(st, width)
    room = max(8, width - sum(w + 2 for _, w in cols) - 2)
    now = st["end"] or time.time()

    def line(j):
        mark, col, text = verdict(j, mode)
        note, note_col = remark(j, mode)
        net, net_col = backup_look(j, now)
        cell = {"ID": (job_id(j), None), "NAAM": (j["name"], None), "NODE": (j["node"], "dim"),
                "SOORT": (j["kind"], "dim"), "STATUS": (f"{mark} {T(text)}", col),
                "REBOOT": (T("nodig") if j["reboot"] else "", "yellow"), "BACKUP": (T(net), net_col)}
        return " " + "".join(paint(cut(cell[n][0], w), cell[n][1], color) + "  " for n, w in cols) \
            + paint(cut(T(note), room), note_col, color)
    col, reverse = order or (None, False)

    def title(name):
        return T(name) + ("↓" if reverse else "↑") if name.lower() == (col or ("id" if reverse else "")) else T(name)
    head = " " + "".join(cut(title(n), w) + "  " for n, w in cols) + cut(title("OPMERKING"), room)
    return paint(head, "head", color), line


def totals(st, color=True):
    c = dict.fromkeys(LOOK, 0)
    for j in st["jobs"]:
        if j["result"]:
            c[j["result"]] += 1
    active = sum(1 for j in st["jobs"] if j["start"] and not j["result"])
    wait = sum(1 for j in st["jobs"] if not j["start"] and not j["result"])
    updates = sum(1 for j in st["jobs"] if pending(j, st["mode"]))
    parts = [(active, "bezig", "blue"), (wait, "wacht", "dim"), (updates, "met updates", "blue"),
             (c["ok"] + c["uptodate"] - updates, "up-to-date" if st["mode"] == "check" else "klaar", "green"),
             (c["skipped"], "overgeslagen", "dim"), (sum(1 for j in st["jobs"] if j["reboot"]), "reboot nodig", "yellow"),
             (c["unhealthy"], "nakijken", "yellow"), (c["rolledback"], "teruggedraaid", "yellow"),
             (c["failed"], "mislukt", "red" if c["failed"] else "green")]
    return " " + "   ".join(paint(f"{n} {T(text)}", col, color) for n, text, col in parts if n or text == "mislukt")


class Keys:
    """Reads keys and mouse without Enter. Does nothing when there is no real terminal."""
    MOUSE = "\033[?1000%s\033[?1006%s"      # h = on, l = off
    CODES = {"A": "up", "B": "down", "H": "home", "F": "end", "1~": "home", "4~": "end", "5~": "pgup", "6~": "pgdn",
             "7~": "home", "8~": "end"}

    def __init__(self):
        self.fd, self.old, self.rest = None, None, ""
        try:
            fd = sys.stdin.fileno()
            if os.isatty(fd) and os.tcgetpgrp(fd) == os.getpgrp():
                self.old = termios.tcgetattr(fd)
                tty.setcbreak(fd)       # Ctrl+C keeps working as usual
                self.fd = fd
        except (OSError, ValueError, termios.error):
            pass

    def wait(self, sec):
        """Waits for keys, at most this many seconds."""
        try:
            if self.fd is None or os.tcgetpgrp(self.fd) != os.getpgrp():
                time.sleep(sec)
                return []
            if not select.select([self.fd], [], [], sec)[0]:
                return []
            data = os.read(self.fd, 4096).decode(errors="replace")
        except OSError:
            data = ""
        if not data:
            self.fd = None      # terminal is gone
            return []
        data, self.rest = self.rest + data, ""
        half = re.search(r"\x1b[\[O][<0-9;]*$", data)       # sequence not complete yet: keep it
        if half:
            data, self.rest = data[:half.start()], half[0]
        out = []
        for button, x, y, act, code, key in re.findall(
                r"\x1b\[<(\d+);(\d+);(\d+)([Mm])|\x1b[\[O]([0-9;]*[A-Za-z~])|(.)", data, re.S):
            if act:
                if button in ("64", "65"):      # mouse wheel
                    out += ["up" if button == "64" else "down"] * 3
                elif button == "0" and act == "M":
                    out.append(("click", int(x), int(y)))
                continue
            name = self.CODES.get(code) if code else {"\x1b": "auto", " ": "pgdn", "s": "sort", "S": "sortback", "r": "reverse",
                                                                  "q": "quit", "Q": "quit"}.get(key)
            out += [name] if name else []
        return out

    def close(self):
        if self.old:
            try:
                termios.tcsetattr(sys.stdin.fileno(), termios.TCSAFLUSH, self.old)
            except (OSError, termios.error):
                pass


def list_room(height):
    """Lines for machines: the screen minus title, heading, totals, stop line and cursor."""
    return max(3, height - 5)


def scroll(top, keys, total, height):
    """New first line of the list; None = automatic, with active machines in front."""
    page = list_room(height) - 1
    if total <= page + 1:
        return None
    for k in keys:
        pos = top or 0
        top = {"up": pos - 1, "down": pos + 1, "pgup": pos - page, "pgdn": pos + page,
               "home": 0, "end": total, "auto": None}[k]
        if top is not None:
            top = max(0, min(top, total - page))
    return top if top is None else max(0, min(top, total - page))


def resort(order, keys, cols):
    """Handles a click on a column heading, s, S, r and Esc. Returns (order, remaining keys); with a new order the list starts at the top."""
    choice = [None, *(c.lower() for c, _ in cols if c != "ID"), "opmerking"]
    col, reverse = order
    rest = []
    for k in keys:
        if k in ("sort", "sortback"):
            at = choice.index(col) if col in choice else 0
            col, reverse = choice[(at + (1 if k == "sort" else -1)) % len(choice)], False
        elif k == "reverse":
            reverse = not reverse
        elif k == "auto":
            col, reverse = None, False
        elif isinstance(k, tuple):
            hit, at = "opmerking", 2
            for name, w in cols:
                if at <= k[1] < at + w + 2:
                    hit = name.lower()
                at += w + 2
            if k[2] != 2:       # the heading is on line 2
                continue
            col, reverse = hit, not reverse if hit == (col or "id") else False
            k = "sort"
        if k != "quit":
            rest.append("home" if k in ("sort", "sortback", "reverse") else k)
    return (col, reverse), rest


def screen(st, width, height, top=None, order=None):
    end, jobs, room = st["end"] or time.time(), arrange(st, order), list_room(height)
    ready = sum(1 for j in jobs if j["result"])
    right = f"{bar(100 * ready // max(1, len(jobs)), 20)}  {ready}/{len(jobs)}  {clock(end - st['start'])} "
    title = cut(f" Nightshift · {T(st['title'])}", max(10, width - len(right) - 2))
    head, line = table(st, width, order=order)
    lines = [paint(cut(f"{title} {right}", width - 1), "bold"), head]
    rank = {"failed": 1, "unhealthy": 1, "rolledback": 1}
    if len(jobs) > room and top is not None:
        end_row = min(top + room - 1, len(jobs))
        lines += [line(j) for j in jobs[top:end_row]]
        lines.append(paint(cut(T(f" {top + 1} t/m {end_row} van {len(jobs)} · muiswiel of pijltjes · klik op een kolomkop = sorteren · ")
                               + T("q = sluiten" if st["done"] else "Esc = actieve vooraan"), width - 1), "dim"))
    elif len(jobs) > room:    # does not fit: active and failed ones first
        order = sorted(range(len(jobs)), key=lambda i: (
            0 if jobs[i]["start"] and not jobs[i]["result"] else rank.get(jobs[i]["result"], 2 if not jobs[i]["result"] else 3)))
        keep = sorted(order[:room - 1])
        lines += [line(jobs[i]) for i in keep]
        lines.append(paint(cut(T(f" … en nog {len(jobs) - len(keep)} · scrollen met muiswiel of pijltjes · klik op een kolomkop = sorteren"),
                               width - 1), "dim"))
    else:
        lines += [line(j) for j in jobs]
        if len(jobs) < room:
            lines.append(paint(cut(T(" klik op een kolomkop = sorteren · nog een keer = omdraaien · ")
                                   + T("q = sluiten" if st["done"] else "Ctrl+C = scherm sluiten"),
                                   width - 1), "dim"))
    text = totals(st)
    lines.append(text if len(totals(st, False)) < width else cut(totals(st, False), width - 1))
    if st["stop"] and not st["done"]:
        lines.append(paint(cut(T(f" Er start niets nieuws meer: {st['stop']}"), width - 1), "yellow"))
    return lines


def label(j):
    return f"{job_id(j)} {j['name']}"


def grid(names, width, indent):
    """Machines in tidy columns below each other."""
    size = max(len(n) for n in names) + 3
    per = max(1, (width - indent) // size)
    return [" " * indent + "".join(n.ljust(size) for n in names[i:i + per]).rstrip() for i in range(0, len(names), per)]


def detailed(pairs, width, indent):
    """Machine with detail; a long detail wraps neatly below itself."""
    size = max(len(n) for n, _ in pairs) + 3
    out = []
    for name, text in pairs:
        rows = textwrap.wrap(T(text), max(30, width - indent - size), break_on_hyphens=False) or [""]
        out.append((" " * indent + name.ljust(size) + rows[0]).rstrip())
        out += [" " * (indent + size) + x for x in rows[1:]]
    return out


def grouped(items, width):
    """[(machine, order, heading, detail)] -> a block with the machines per kind of message."""
    groups, out = {}, []
    for name, rank, title, detail in items:
        groups.setdefault((rank, title), []).append((name, detail))
    for (_, title), rows in sorted(groups.items(), key=lambda x: x[0][0]):
        n = len({name for name, _ in rows})
        out.append(("bold", f"  {T(title or 'Overig')} ({n})"))
        out += [("dim", f"    {T(x)}") for x in HINTS.get(title, [])]
        plain = not any(d for _, d in rows)
        out += [(None, x) for x in (grid([r[0] for r in rows], width, 4) if plain else detailed(rows, width, 4))]
    return out


def report(st, color=True, width=120, short=False, order=None):
    """Table, then the particulars with the most important ones last. short: without a table, most important first."""
    jobs, mode, plan = st["jobs"], st["mode"], st["mode"] == "check"
    width = max(60, min(width, 160))
    parts = []

    def section(title, col, rows, count=None):
        if rows:
            rows = [x if isinstance(x, tuple) else (None, x) for x in rows]
            parts.append([paint(T(title) + (f" ({count})" if count else ""), col, color),
                          *(paint(x, c, color) for c, x in rows)])

    def listing(title, col, key):
        rows = [(label(j), " ".join(j[key])) for j in jobs if j.get(key)]
        section(title, col, rows and detailed(rows, width, 2), len(rows))

    now = st["end"] or time.time()
    skipped = [j for j in jobs if j["result"] == "skipped"]
    section("OVERGESLAGEN", "bold", grouped([(label(j), *explain(j["msg"], SKIPS)[::2], explain(j["msg"], SKIPS)[3])
                                            for j in skipped], width), len(skipped))
    listing("WORDT OPGERUIMD (autoremove)" if plan else "OPGERUIMD (autoremove)", "bold", "removed")
    listing("WORDT VERWIJDERD DOOR DE UPGRADE" if plan else "VERWIJDERD DOOR DE UPGRADE", "yellow", "upremoved")
    listing("WORDT VERWIJDERD (--remove)" if plan else "VERWIJDERD (--remove)", "yellow", "agents")
    noted = [(label(j), *explain(w, NOTES)[::2], explain(w, NOTES)[3]) for j in jobs for w in j["warnings"]]
    for title, col, hit in (("TER INFORMATIE", "bold", [x for x in noted if INFO <= x[1] < len(NOTES)]),
                            ("LET OP", "yellow", [x for x in noted if not INFO <= x[1] < len(NOTES)])):
        section(title, col, grouped(hit, width), len({x[0] for x in hit}))
    stale = [(label(j), "geen gevonden" if j["net"] == "geen" else time.strftime("%d-%m-%Y", time.localtime(j["btime"])))
             for j in jobs if j["result"] != "skipped" and backup_look(j, now)[1] in ("red", "yellow")]
    section("BACKUP ONTBREEKT OF IS OUD", "yellow", stale and detailed(stale, width, 2), len(stale))
    hot = [(label(j), Said(", ".join(names))) for j, names in attacked_in(st)]
    section("WORDT NU AANGEVALLEN, UPDATE STAAT KLAAR", "yellow", hot and detailed(hot, width, 2), len(hot))
    boot = [label(j) for j in jobs if j["reboot"]]
    section("REBOOT NODIG", "yellow", boot and grid(boot, width, 2), len(boot))
    title = T({"reboot": "HERSTART", "remove": "VERWIJDERD"}.get(mode, "BIJGEWERKT")) + T(", MAAR CONTROLEREN")
    for res, name, col in (("rolledback", "TERUGGEDRAAID", "yellow"), ("unhealthy", title, "yellow"),
                           ("failed", "MISLUKT", "red")):
        hit = [j for j in jobs if j["result"] == res]
        rows = [x for j in hit for x in [*detailed([(label(j), remark(j, mode)[0] or j["msg"])], width, 2), *(
            [T(f"    terugdraaien: nightshift rollback {j['key']}")] if j["snapshot"] and res != "rolledback" else [])]]
        section(name, col, rows, len(hit))
    if st["stop"]:
        section("RUN VOORTIJDIG GESTOPT", "red", [T(f"  {st['stop']}")])

    top = [paint(f"Nightshift · {T(st['title'])}", "bold", color)
           + paint(f" · {time.strftime('%d-%m-%Y %H:%M', time.localtime(st['start']))}"
                   f" · {T('duur')} {clock(now - st['start'])}", "dim", color)]
    foot = [totals(st, color), paint(T(f" Logs: {LOGDIR / st['run']} (op node {st['node']})"), "dim", color)]
    if short:
        blocks = [top, foot[:1], *reversed(parts), foot[1:]]
    else:
        head, line = table(st, width, color, order)
        rows = [line(j) for j in arrange(st, order)]
        blocks = [top, [head, *(rows if color else [x.rstrip() for x in rows])], *parts,
                  [paint("─" * min(width, 100), "dim", color), *foot]]
    return "\n\n".join("\n".join(b) for b in blocks)


def colors():
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


def summary(st, color=True, width=120):
    """Short closing of a run: only what needs attention, one block per kind."""
    jobs, mode, now = st["jobs"], st["mode"], st["end"] or time.time()
    width = max(60, min(width, 140))
    out = [paint(T(f" {T(st['title'])} · {'klaar' if st['done'] else 'bezig'} in {clock(now - st['start'])}"), "bold", color), ""]

    def add(title, col, names, count=None, most=15):
        if not names:
            return
        n = len(names) if count is None else count
        if len(names) > most:
            names = [*names[:most], T(f"… en nog {len(names) - most}")]
        rows = textwrap.wrap(" · ".join(x.replace(" ", "\xa0") for x in names), width - 24, break_on_hyphens=False,
                             break_long_words=False)
        for i, x in enumerate(rows):
            head = f" {T(title):<15}{n:>4}   " if not i else " " * 23
            out.append(paint(head, col, color) + x.replace("\xa0", " "))

    def each(title, col, pairs):
        for i, (name, text) in enumerate(pairs):
            rows = textwrap.wrap(f"{T(name)}: {T(text)}", width - 24, break_on_hyphens=False)
            for k, x in enumerate(rows):
                out.append(paint(f" {T(title):<15}{len(pairs):>4}   " if not i and not k else " " * 23, col, color) + x)

    def why(j):
        back = T(f" (terugdraaien: nightshift rollback {j['key']})") if j["snapshot"] and j["result"] != "rolledback" else ""
        return Said(T(remark(j, mode)[0] or j["msg"]) + back)

    if st["stop"]:
        each("GESTOPT", "red", [("reden", st["stop"])])
    for res, title, col in (("failed", "MISLUKT", "red"), ("unhealthy", "CONTROLEREN", "yellow"),
                            ("rolledback", "TERUGGEDRAAID", "yellow")):
        each(title, col, [(label(j), why(j)) for j in jobs if j["result"] == res])
    add("AANGEVALLEN", "yellow", [f"{label(j)} ({', '.join(names)})" for j, names in attacked_in(st)])
    todo = [j for j in jobs if pending(j, mode)]
    add("UPDATES", "blue", [f"{label(j)} ({verdict(j, mode)[2].split()[0]})" if j["msg"][:1].isdigit() and j["msg"][0] != "0"
                            else label(j) for j in todo])
    serious = {}
    for j in jobs:
        for w in j["warnings"] if j["result"] not in ("failed", "unhealthy", "rolledback") else []:
            rank, short, _, _ = explain(w, NOTES)
            if not INFO <= rank < len(NOTES):
                serious.setdefault(label(j), []).append(short)
    each("LET OP", "yellow", [(k, Said(", ".join(map(T, dict.fromkeys(v))))) for k, v in serious.items()])
    add("REBOOT NODIG", "yellow", [label(j) for j in jobs if j["reboot"]])
    seen = [j for j in jobs if j["result"] != "skipped"]
    add("GEEN BACKUP", "yellow", [label(j) for j in seen if j["net"] == "geen"])
    add("OUDE BACKUP", "yellow", [f"{label(j)} ({time.strftime('%d-%m', time.localtime(j['btime']))})" for j in seen
                                  if j["net"] != "geen" and backup_look(j, now)[1] == "yellow"])
    gone = [f"{label(j)} ({' '.join([*j['upremoved'], *j['agents']])})" for j in jobs if j["upremoved"] or j["agents"]]
    add("GAAT WEG" if mode == "check" else "VERWIJDERD", "yellow", gone)
    skipped = {}
    for j in jobs:
        if j["result"] == "skipped":
            short = explain(j["msg"], SKIPS)[1]
            skipped[short] = skipped.get(short, 0) + 1
    add("OVERGESLAGEN", "dim", [f"{n}x {T(k)}" for k, n in sorted(skipped.items(), key=lambda x: -x[1])], sum(skipped.values()))
    good = sum(1 for j in jobs if j["result"] in ("ok", "uptodate")) - len(todo)
    out.append(paint(f" {T('UP-TO-DATE' if mode == 'check' else 'GOED'):<15}{good:>4}", "green", color))
    out += ["", paint(T(" nightshift report          de tabel, om te scrollen en te sorteren\n"
                        " nightshift report --full   alle details en uitleg"), "dim", color)]
    return "\n".join(out)


def show_end(st, order=None):
    """In a terminal the short closing, in a pipe or file the whole report."""
    if sys.stdout.isatty():
        print(Said(summary(st, colors(), shutil.get_terminal_size((120, 30)).columns)))
    else:
        show_report(st, order)


def show_report(st, order=None):
    width = shutil.get_terminal_size((120, 30)).columns if sys.stdout.isatty() else 120
    print(Said(report(st, colors(), width, order=order)))


def read_state(d):
    try:
        return json.loads((d / "state.json").read_text())
    except (OSError, ValueError):
        return None


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def view(d, plain=False, pid=None, order=(None, False)):
    """Shows a run. The live screen stays open afterwards until q. Returns the exit code."""
    plain = plain or not sys.stdout.isatty() or os.environ.get("TERM") == "dumb"
    signal.signal(signal.SIGINT, signal.default_int_handler)
    seen, begin = {}, time.time()
    st, top, keys, closed = None, None, None, None
    if not plain:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))      # always leave the terminal tidy
        keys = Keys()
        # Separate screen page: the heading is always on line 2, and your old screen returns afterwards
        sys.stdout.write("\033[?1049h\033[?25l\033[?7l" + (keys.MOUSE % ("h", "h") if keys.fd is not None else ""))
    try:
        while True:
            try:
                st = read_state(d) or st
                if not st:
                    if not pid_alive(pid) if pid else time.time() - begin > 120:
                        print(f"Fout: de run is niet gestart, zie {d}/worker.log", file=sys.stderr)
                        return 1
                    time.sleep(0.3)
                    continue
                if plain:
                    for j in st["jobs"]:
                        now = (j["phase"], j["result"])
                        if now != seen.get(j["key"]) and (j["start"] or j["result"]):
                            seen[j["key"]] = now
                            text = LOOK[j["result"]][2] + ": " + j["msg"] if j["result"] else j["phase"]
                            print(Said(f"{time.strftime('%T')} [{j['node']}] {job_id(j)} {j['name']}: {T(text)}"), flush=True)
                else:
                    w, h = shutil.get_terminal_size((110, 30))
                    top = scroll(top, [], len(st["jobs"]), h)
                    if st["done"] and top is None:
                        top = 0
                    lines = screen(st, w, h, top, order)
                    sys.stdout.write("\033[H" + "\n".join(f"\r{x}\033[K" for x in lines[:h]) + "\033[J")
                    sys.stdout.flush()
                if st["done"]:
                    if plain or keys.fd is None:
                        break
                    pressed = keys.wait(2)
                    if "quit" in pressed:
                        break
                    order, pressed = resort(order, pressed, columns(st, w))
                    top = scroll(top, pressed, len(st["jobs"]), h)
                    continue
                if not pid_alive(st["pid"]):
                    end = time.time() + 5       # stop --force only writes the report after stopping
                    while not st["done"] and time.time() < end:
                        time.sleep(0.2)
                        st = read_state(d) or st
                    if not st["done"]:
                        print(f"Fout: het achtergrondproces is gestopt, zie {d}/worker.log", file=sys.stderr)
                        return 1
                if plain:
                    time.sleep(0.5)
                else:
                    order, pressed = resort(order, keys.wait(0.5), columns(st, w))
                    top = scroll(top, pressed, len(st["jobs"]), h)
            except KeyboardInterrupt:
                if st and st["done"]:
                    break
                closed = ("Scherm gesloten, de run gaat gewoon door.\n"
                          "  weer meekijken:  nightshift watch\n  stoppen:         nightshift stop")
                return 130
    finally:
        if not plain:
            sys.stdout.write((keys.MOUSE % ("l", "l") if keys.old else "") + "\033[?7h\033[?25h\033[?1049l")
            sys.stdout.flush()
            keys.close()
        if closed:
            print(closed)
    show_end(st, order)
    return 1 if st["stop"] or any(j["result"] in ("failed", "unhealthy", "rolledback") for j in st["jobs"]) else 0
