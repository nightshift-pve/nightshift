"""Turns the Dutch web/app.js into the English one. Every visible text has to be in web_en.txt, otherwise the build stops."""
import re
from pathlib import Path
HERE = Path(__file__).resolve().parent


def read(name):
    out = {}
    for r in (HERE / name).read_text().split("\n"):
        if r and r[0] != "#":
            a, _, b = r.partition("|")
            out[a] = b
    return out


# Where the order or the meaning differs from word for word: pieces of source code
SOURCE = [
    ("}, bewaart ${dur(", "}, keeps ${dur("),
    ("ROLE=['','kijken','uitvoeren','beheer']", "ROLE=['','view','operate','admin']"),
    ("MNL=['januari','februari','maart','april','mei','juni','juli','augustus','september','oktober','november','december']",
     "MNL=['January','February','March','April','May','June','July','August','September','October','November','December']"),
    ("u<1?'<1 u':u<48?`${Math.floor(u)} u`", "u<1?'<1 h':u<48?`${Math.floor(u)} h`"),
    ("+' en '+a.at(-1)", "+' and '+a.at(-1)"),
    ("D=['zo','ma','di','wo','do','vr','za'],DN=['ma','di','wo','do','vr','za','zo'],DL=['maandag','dinsdag','woensdag','donderdag','vrijdag','zaterdag','zondag'],MND=['jan','feb','mrt','apr','mei','jun','jul','aug','sep','okt','nov','dec']",
     "D=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'],DN=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],DL=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'],MND=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']"),
    ("'vandaag '+t:days===1?'gisteren '+t:days===-1?'morgen '+t", "'today '+t:days===1?'yesterday '+t:days===-1?'tomorrow '+t"),
    ("{d:['dag','dagen'],h:['uur','uur'],m:['minuut','minuten']}", "{d:['day','days'],h:['hour','hours'],m:['minute','minutes']}"),
    ("s<172800?`${Math.floor(s/3600)} uur aan`", "s<172800?pl(Math.floor(s/3600),'hour up','hours up')"),
    ("NT={1:'eerste',2:'tweede',3:'derde',4:'vierde','-1':'laatste'}", "NT={1:'first',2:'second',3:'third',4:'fourth','-1':'last'}"),
    ("[['m','minuten'],['h','uur'],['d','dagen']]", "[['m','minutes'],['h','hours'],['d','days']]"),
    ("cap(j.t||'bezig')", "cap(j.t||'busy')"),
    ("m.at||/opnieuw/.test(m.t)", "m.at||/again/.test(m.t)"),
    ("/opnieuw aan/.test(x.message)", "/sign in again/.test(x.message)"),
    ("<span>of</span>", "<span>or</span>"),
    ("'eerst doen':'nakijken'", "'do this first':'check'"),
    ("'nodig':'niet nodig'", "'needed':'not needed'"),
    ("aria-label=\"Alles op ${n.name} bijwerken\"", "aria-label=\"Update everything on ${n.name}\""),
    (">${N[x]} gebruiken<", ">Use ${N[x]}<"),
    ("h`${W[o]}<i class=\"wl\"> bijwerken</i>`", "h`<i class=\"wl\">Update </i>${W[o]}`"),
    ("h`Docker<i class=\"wl\"> bijwerken</i>`", "h`<i class=\"wl\">Update </i>Docker`"),
    ("en nog ${N.length-4}, zie Details", "and ${N.length-4} more, see Details"),
    ("`${cap(list(P.remove.map(wegn)))} verwijderen van ${pl(go.length,'machine','machines')}`:`${pl(go.length,'machine','machines')} ${ACT[P.act].toLowerCase()}`",
     "`Remove ${list(P.remove.map(wegn))} from ${pl(go.length,'machine','machines')}`:`${ACT[P.act]} ${pl(go.length,'machine','machines')}`"),
    ("k==='backup_storage'?'automatisch'", "k==='backup_storage'?'automatic'"),
    ("Toon nog ${more}", "Show ${more} more"),
    ("pl(n,'beveiligingsupdate','beveiligingsupdates')", "pl(n,'security update','security updates')"),
    ("'blijven zoals ze zijn'}, want ", "'blijven zoals ze zijn'}, because "),
    ('`${L[0].name} uit en weer aan?`:`${L.length} machines uit en weer aan?`', '`Turn ${L[0].name} off and on?`:`Turn ${L.length} machines off and on?`'),
    ('`${L[0].name} uitzetten?`:`${L.length} machines uitzetten?`', '`Turn off ${L[0].name}?`:`Turn off ${L.length} machines?`'),
    ("`${L[0].name} gaat aan`:`${pl(L.length,'machine','machines')} gaan aan`", "`Turning on ${L[0].name}`:`Turning on ${pl(L.length,'machine','machines')}`"),
    ('en nog ${L.length-12}</span>', 'and ${L.length-12} more</span>'),
    ("pl(V.length,'host herstarten','hosts herstarten')", "'Restart '+pl(V.length,'host','hosts')"),
    ("pl(RK.size,'restcontainer weghalen','restcontainers weghalen')", "'Remove '+pl(RK.size,'leftover container','leftover containers')"),
    ("`Host ${Math.min(S.roll.hosts.length,S.roll.hosts.filter(x=>x.st==='done').length+1)} van ${S.roll.hosts.length} herstart`", "`Restarting host ${Math.min(S.roll.hosts.length,S.roll.hosts.filter(x=>x.st==='done').length+1)} of ${S.roll.hosts.length}`"),
    ("'de '+(x=>", "'the '+(x=>"),
    ("} na ${msdag(p)", "} after ${msdag(p)"),
    ("${L.length===1?'gaat':'gaan'} uit tot de host terug is, want ", "${L.length===1?'is':'are'} turned off until the host is back, because "),
    ("${L.length===1?'blijft':'blijven'} uit, want ", "${L.length===1?'stays':'stay'} off, because "),
    ("${c.go.length===1?'start':'starten'} na een paar minuten op een andere host, via HA", "${c.go.length===1?'starts':'start'} on another host after a few minutes, through HA"),
    ('Toon nog ${L.length-n}', 'Show ${L.length-n} more'),
    ("x.v||'weg'", "x.v||'removed'"),
    ("chip('ht:','Machines terugzetten'", "chip('ht:','Move machines back'"),
    ("f('Daarna',", "f('Afterwards',"),
    ("aria-label=\"${m.name} weghalen\"", "aria-label=\"Remove ${m.name}\""),
    ("aria-label=\"${m.name} terugzetten\"", "aria-label=\"Put ${m.name} back\""),
    ("${toch.length>4?' en meer':''}: herstart is niet nodig, gebeurt toch", "${toch.length>4?' and more':''}: no restart needed, restarted anyway"),
    ("Kijk de machines na waar run ${o.run} mee bezig was.", "Check the machines that run ${o.run} was working on."),
    ("${bad===1?'wordt':'worden'} waar mogelijk eerst gerepareerd", "${bad===1?'is':'are'} repaired first where possible"),
    ("`${n===1?'1 machine heeft':n+' machines hebben'} aandacht nodig`", "`${n===1?'1 machine needs':n+' machines need'} attention`"),
    ("'machines zonder verse backup blijven')} staan: ", "'machines zonder verse backup blijven')}: "),
    ("Er is':'Alles is bij'}${m.docker.unknown?` van ${m.docker.unknown} niet te zien of er een nieuwe versie is`:''}", "':'Everything is up to date'}${m.docker.unknown?`${m.docker.unknown} cannot be checked for a new version`:''}"),
    ("':s<5400?'een uur':`${(Math.round(s/1800)/2+'').replace('.5',' en een half')} uur`", "':s<5400?'an hour':`${Math.round(s/1800)/2} hours`"),
    ("Math.round(s/60)+' minuten'", "Math.round(s/60)+' minutes'"),
    ("||'niets'}${s.nodes.length?' op '+list", "||'nothing'}${s.nodes.length?' on '+list"),
    ("(p.spec.nodes.length?' op '+list", "(p.spec.nodes.length?' on '+list"),
    ("'vandaag':y.i===1?'morgen'", "'today':y.i===1?'tomorrow'"),
    ("tot '+HM(w.end)", "to '+HM(w.end)"),
    ("'machines gingen')+' mis'", "'machines gingen')+' wrong'"),
    ("${wk.late.length===1?'past':'passen'} waarschijnlijk niet meer", "will probably not make it"),
    ("1)+' om '+HM(d.begin):'nu'} verder.", "1)+' at '+HM(d.begin):'now'}."),
    ("['eerste','tweede','derde','vierde','laatste']", "['first','second','third','fourth','last']"),
    ("+' opslaan':'Opslaan'", "+' to save':'Save'"),
    ("'aandacht':'mislukt'", "'attention':'failed'"),
    ("${redo.length===1?redo[0].name:pl(redo.length,'machine','machines')} opnieuw proberen", "Retry ${redo.length===1?redo[0].name:pl(redo.length,'machine','machines')}"),
    ("'het cluster':'standaard'", "'the cluster':'the default'"),
    ("'verwijderen':'vastzetten'", "'removed':'pinned'"),
    ("Nog ${B.length-n} tonen", "Show ${B.length-n} more"),
    ("Nog ${R.length-n} tonen", "Show ${R.length-n} more"),
    ("<90?'zojuist'", "<90?'just now'"),
    ("`staat ${d.node} al in Checkmk?`", "`is ${d.node} in Checkmk yet?`"),
    ("replace(/ beschikbaar$/,'').replace(/^laatste backup /,'').replace(/^geen backup gevonden/,'geen backup').replace(/^herstart nodig/,'nodig')",
     "replace(/ available$/,'').replace(/^last backup /,'').replace(/^no backup found/,'no backup').replace(/^restart needed/,'needed')"),
    ("x.replace(/, herstart nodig$/,'')", "x.replace(/, restart needed$/,'')"),
    ("/herstart nodig/.test", "/restart needed/.test"),
    ("`${m.name} terugzetten?`", "`Restore ${m.name}?`"),
    ("`${m.name} terugzetten`", "`Restore ${m.name}`"),
    ("`${m.name} uit de backup terugzetten?`", "`Restore ${m.name} from the backup?`"),
    ("`${cap(MNL[+d.month.slice(5)-1])} overslaan?`", "`Skip ${cap(MNL[+d.month.slice(5)-1])}?`"),
    ("Versie ${v} opnieuw plaatsen?", "Install version ${v} again?"),
    ("${n===1?'gaat':'gaan'} verloren.", "will be lost."),
    ("startsWith('naam')?'mail':t0.placeholder.includes('kanaal')", "startsWith('name')?'mail':t0.placeholder.includes('channel')"),
    ("naam@bedrijf.nl", "name@company.com"),
    ("cap(list(tg.map(t=>RULE[t]||'nooit samen met '+t.slice(6))))", "cap(list(tg.map(t=>RULE[t]||'never together with '+t.slice(6))))"),
    ("{Nu:'klok',Status:'info',Updates:'up',Docker:'docker',Herstart:'boot',Backup:'kluis',Snapshot:'foto',Regel:'pin','Let op':'info'}",
     "{Now:'klok',Status:'info',Updates:'up',Docker:'docker',Restart:'boot',Backup:'kluis',Snapshot:'foto',Rule:'pin','Note':'info'}"),
    ("'regel','regels'", "'line','lines'"),
    ("startsWith('Je bent afgemeld')", "startsWith('You are signed out')"),
]
# Everywhere it occurs
ALWAYS = [("'dag','dagen'", "'day','days'"), ("'aan':'uit'", "'on':'off'"), ("||'leeg':", "||'empty':"), ("'aan':o[k]===false?'uit'", "'on':o[k]===false?'off'"), ("'opdracht','opdrachten'", "'task','tasks'"),
          ("'wijziging','wijzigingen'", "'change','changes'"), ("'herstart','herstarten'", "'restart','restarts'"), ("||'geen'", "||'none'"), (":'uit':String(v)", ":'off':String(v)"),
          (",'geen',m.u", ",'none',m.u"), ("||'onbekend'}", "||'unknown'}"),
          (":'geen'}</i>", ":'none'}</i>"), (":'geen',m.u", ":'none',m.u"), ("'opdracht'}\" spell", "'command'}\" spell"), ("list(m.agents.map(cap))+' weg'", "'Remove '+list(m.agents.map(cap))")]
LETTER = re.compile(r"[A-Za-zà-ÿ]")
NL = set("de het een buiten van is niet geen er bij om dat dit deze wordt worden naar nog met voor als aan uit door ook dan maar eerst alleen alle meer na kan zonder weg hier wie wat waar mee zijn jij jouw "
         "wijziging wijzigingen opdracht opdrachten dag dagen uur minuut minuten herstart herstarten herstarts mislukt klaar bezig nodig geleden sinds onbekend vandaag morgen gisteren zojuist "
         "machinenaam regel regels kijken uitvoeren beheer verwijderen vastzetten opslaan annuleren tot en op om gaat gaan past passen zelf nieuwe versie controle controleren bijwerken "
         "maandag dinsdag woensdag donderdag vrijdag zaterdag zondag eerste tweede derde vierde laatste kwam ging nu standaard aandacht weghalen ingesteld kopiëren restcontainers restcontainer adres terugzetten half".split())


def parse(s):
    """[(kind, start, end, parts)]: s = plain text, t = template with separate parts, r = regex"""
    out, stack, i, before = [], [], 0, ""

    def template(i, start, parts):
        a = i
        while True:
            if s[i] == "\\":
                i += 2
            elif s[i] == "`":
                parts.append((a, i))
                out.append(("t", start, i + 1, parts))
                return i + 1
            elif s.startswith("${", i):
                parts.append((a, i))
                stack.append([start, parts, 0])
                return i + 2
            else:
                i += 1
    while i < len(s):
        c = s[i]
        if c in " \n\t":
            i += 1
        elif s.startswith("//", i):
            i = s.index("\n", i)
        elif s.startswith("/*", i):
            i = s.index("*/", i) + 2
        elif c in "'\"":
            j = i + 1
            while s[j] != c:
                j += 2 if s[j] == "\\" else 1
            out.append(("s", i + 1, j, None))
            i, before = j + 1, "x"
        elif c == "`":
            i, before = template(i + 1, i, []), "x"
        elif c == "{":
            if stack:
                stack[-1][2] += 1
            i, before = i + 1, c
        elif c == "}":
            if stack and stack[-1][2] == 0:
                start, parts, _ = stack.pop()
                i, before = template(i + 1, start, parts), "x"
            else:
                if stack:
                    stack[-1][2] -= 1
                i, before = i + 1, c
        elif c == "/" and (not before or before in "(,=:[!&|?{};+>" or before == "return"):
            j, group = i + 1, False
            while s[j] != "/" or group:
                if s[j] == "\\":
                    j += 1
                elif s[j] in "[]":
                    group = s[j] == "["
                j += 1
            out.append(("r", i + 1, j, None))
            i, before = j + 1, "x"
        else:
            m = re.match(r"[\w$]+", s[i:])
            if m:
                before = "return" if m[0] == "return" else "x"
                i += m.end()
            else:
                i, before = i + 1, c
    return sorted(out, key=lambda x: x[1])


def texts(s):
    """[(start, end, kind)] of everything a reader can see"""
    out = []
    for kind, a, b, parts in parse(s):
        if kind != "t":
            if kind == "s":
                out.append((a, b, "s"))
            continue
        html = any(re.search(r"<[a-z/]", s[x:y]) for x, y in parts)
        inside, name = False, ""
        for x, y in parts:
            i = x
            while i < y:
                if not inside:
                    j = s.find("<", i, y) if html else -1
                    if j < 0 or not re.match(r"</?[a-z!]", s[j:j + 3]):
                        j = y
                    if LETTER.search(re.sub(r"&\w+;", "", s[i:j])):
                        out.append((i, j, "t"))
                    inside, i = j < y, j + (j < y)
                elif name:
                    j = s.find('"', i, y)
                    j = y if j < 0 else j
                    if LETTER.search(s[i:j]):
                        out.append((i, j, "a"))
                    if j < y:
                        name = ""
                    i = j + (j < y)
                else:
                    m, e = re.compile(r'(aria-label|placeholder|data-t|title)="').search(s, i, y), s.find(">", i, y)
                    if m and (e < 0 or m.start() < e):
                        name, i = m[1], m.end()
                    elif e < 0:
                        i = y
                    else:
                        inside, i = False, e + 1
    return out


def english(s):
    """(English source, what is not translated yet, what no longer occurs)"""
    words, missing, seen = read("web_en.txt"), [], set()
    for a, b in SOURCE:
        if a == b:
            continue
        if a not in s:
            missing.append("source: " + a[:90])
        s = s.replace(a, b)
    for a, b in ALWAYS:
        s = s.replace(a, b)
    known = set(words.values())
    out = []
    for a, b, kind in texts(s):
        t = s[a:b]
        core = t.strip()
        key = core.replace("\\'", "'")
        if key in words and not (kind == "s" and re.fullmatch(r"[a-zé]+", key)):
            seen.add(key)
            n = words[key]
            if kind == "s":
                n = n.replace("'", "\\'")
            i = t.index(core)
            new = t[:i] + n + t[i + len(core):]
            if n[:1] in ".," and i:
                new = new.lstrip()
            out.append((a, b, new))
        elif set(re.findall(r"[a-zà-ÿ]+", core.lower())) & NL and key not in known and not re.fullmatch(r"[\w\-:|#.@\[\]=/*\"^,<>]+", core):
            missing.append(core)
    for a, b, n in sorted(out, reverse=True):
        s = s[:a] + n + s[b:]
    return s, missing, [k for k in words if k not in seen]
