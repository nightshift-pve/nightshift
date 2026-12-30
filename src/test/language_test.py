# Tests the two languages: is everything translated, do names stay whole, and does everything follow the setting
import os; os.environ["PVU_LANG"]="nl"
import ast,importlib.machinery,importlib.util,json,re,subprocess,sys
H=os.path.dirname(os.path.abspath(__file__)); B=os.path.dirname(H); src=open(H+"/cluster_test.py").read()
exec(compile(src[:src.index("\ndef s_")].replace("os.path.abspath(__file__)",repr(H+"/x")),"cl","exec")); s=Cl("taal"); uit=[]
def t(naam,ok,meer=""):
    uit.append(bool(ok)); print(f"  {'ok  ' if ok else 'FAIL'} language: {naam}"+("" if ok else "\n    "+str(meer)[:9000]),flush=True)
sys.dont_write_bytecode=True; sys.path.insert(0,B+"/lang"); import translate
l=importlib.machinery.SourceFileLoader("ns",PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns",l)); l.exec_module(m)
NL=set("de het een van niet geen er bij om dat dit deze wordt worden naar nog met voor als aan uit door ook dan maar eerst alleen alle na kan zonder wie wat waar mee zijn jij wijziging opdracht opdrachten dagen uur minuut minuten herstart herstarten mislukt klaar bezig nodig geleden sinds onbekend vandaag morgen gisteren kijken uitvoeren beheer verwijderen vastgezet opslaan tot gaat gaan nieuwe versie controle controleren bijwerken bijgewerkt maandag dinsdag zaterdag zondag eerste laatste ging gingen staat draait loopt wacht wachten herstel maken ruimte schijf vrij oude pakketten pakket gestopt gestart sluiten".split())
nl=lambda x: [w for w in re.findall(r"[a-zà-ÿ]+",re.sub(r"'[^']*'|nightshift[- ]\w+","",x.lower())) if w in NL]
m.Lang.fixed="en"; V=m.T
# Every Dutch sentence from the source code, with something filled in
over=[]; n=0; ADV={rx.pattern for rx,_ in m.ADVICE}      # what a message is recognised by, nobody reads that
for f in sorted(x for x in os.listdir(B) if x.endswith(".py") and x not in ("build.py","lang.py")):
    tree=ast.parse(re.sub(r"@@(\w+)@@",r"M_\1",open(B+"/"+f).read())); weg=set()
    for x in ast.walk(tree):
        if isinstance(x,(ast.FunctionDef,ast.ClassDef,ast.Module)) and x.body and isinstance(x.body[0],ast.Expr) and isinstance(x.body[0].value,ast.Constant): weg.add(id(x.body[0].value))
        if isinstance(x,ast.Assign) and any(isinstance(y,ast.Name) and y.id in("HELP","HELP_FOR") for y in x.targets): weg|={id(y) for y in ast.walk(x)}
        if isinstance(x,ast.JoinedStr): weg|={id(y) for v in x.values for y in ([v] if isinstance(v,ast.Constant) else ast.walk(v.format_spec) if v.format_spec else [])}
    for x in ast.walk(tree):
        if id(x) in weg: continue
        if isinstance(x,ast.JoinedStr): z="".join(v.value if isinstance(v,ast.Constant) else "X7" for v in x.values)
        elif isinstance(x,ast.Constant) and isinstance(x.value,str): z=x.value
        else: continue
        if z in ADV: continue
        # patterns, HTML, names of files and groups, and lines in configuration are no text for the user
        if len(z)>1500 or re.search(r"^\^|\\[sdwbS(]|\|.*\||</?\w+|^[\w.-]+$|kort commando|\{1\}|\[Unit\]|^#!|^maandag dinsdag|^gestopt door$|SSH_ORIGINAL",z) or not re.search(r"[a-z]{2,} [a-z]{2,}",z): continue
        for r in z.split("\n"):
            n+=1
            if nl(V(r)): over.append((f,x.lineno,r.strip(),V(r).strip()))
t("all texts of the command in English",n>500 and not over,"\n".join(map(str,over[:90])))
# A message goes through more than one place: the live line, the table and the report, that leave out its beginning or put something in front. With a piece of text in it that nobody
# knows beforehand, such as an error of Proxmox, it has to be English in every one of them
FREE="unable to add device 'net1', got timeout after 5 s"; over=[]; n=0
for f in("doors.py","rehearse.py","closed.py"):
    for x in ast.walk(ast.parse(open(B+"/"+f).read())):
        if not(isinstance(x,ast.Raise) and x.exc or isinstance(x,ast.Return) and x.value or isinstance(x,ast.Call) and getattr(x.func,"attr",getattr(x.func,"id","")) in("warn","tell","say","insert","append") or isinstance(x,(ast.Assign,ast.IfExp,ast.BoolOp,ast.Tuple))): continue
        for y in ast.walk(x):
            if not isinstance(y,ast.JoinedStr): continue
            z="".join(v.value if isinstance(v,ast.Constant) else FREE for v in y.values)
            if FREE not in z or not nl(z) or re.search(r"\[Unit\]|\bsh\b|https?://|\|\|",z): continue
            n+=1; body=re.sub("^via de host: ","",z); ways={z,body,"via de host: "+body,"overgeslagen: "+z}
            for w in list(ways): ways|={q for tab in(m.NOTES,m.SKIPS) for q in m.explain(w,tab)[1:]}
            over+=[(f,y.lineno,w,V(w)) for w in ways if nl(V(w).replace(FREE,""))]
over=sorted(set(over)); t("messages with an unknown piece of text in them are English everywhere",n>80 and not over,f"{n} {len(over)}\n"+"\n".join(map(str,over[:40])))
mis=[]
for f in ("agent.sh","agent.ps1","door.sh"):
    for x in re.findall(r'(?:warn|note|die|step|klaar|Write-Warn|Add-Warning|Write-Log|Set-Phase|return|Complete-Agent .\w+.)\s+"((?:[^"\\$`]|\\.|\$\w+|\$\{\w+\})*)"|UPWHY="([^"]+)"',open(B+"/"+f).read()):
        x=x[0] or re.sub(r"\$\([^\n]*|\$\{p#","X7",x[1])
        z=re.sub(r"\$\{?\w+\}?","X7",x)
        if nl(V(z)): mis.append((f,z,V(z)))
t("messages from the machines in English",not mis,"\n".join(map(str,mis[:12])))
js,miss,_=translate.english(open(B+"/web/app.js").read()); t("web page: nothing untranslated",not miss,str(miss[:5]))
# The build does not recognise a single word such as 'Weghalen' as Dutch: every single word on a button must be translated or listed here
VAST=set("Arrow Backup Checkmk Details Docker English Escape Flatpak Linux Machine Mail Microsoft Nederlands Nightshift Node Offline Realm Snap Snapshot Software Tab Updates Webhook Windows".split()); BEKEND=set(translate.read("web_en.txt").values())
los={x for x in re.findall(r"['>]([A-Z][a-zé]{2,24})['<]",re.sub(r"(?m)^ *//.*$","",js))}-VAST-BEKEND-set(re.findall(r"'(\w+)'"," ".join(b for _,b in translate.SOURCE)))
t("web page: no single word forgotten",not los,str(sorted(los)))
# The same in lower case, for a word that is chosen on the spot: ${x?'this':'that'}
KLEIN=set("attention check copy failed host hosts machine machines none off pijl plug ready".split()); los={w for x in re.findall(r"\$\{[^{}`]*\}(?=</)",js) for w in re.findall(r"[?:]\s*'([a-z]{3,})'",x)}-KLEIN
t("web page: no single small word forgotten",not los,str(sorted(los)))
en,ned=m.web_page("en"),m.web_page("nl"); t("both pages are in it",js in en and open(B+"/web/app.js").read() in ned and '<html lang="en">' in en and '<html lang="nl">' in ned and "@NONCE@" in en)
open(s.d+"/en.js","w").write(js); t("English page is valid JavaScript",subprocess.run(["node","--check",s.d+"/en.js"],capture_output=True).returncode==0)
t("help equally complete in both languages",list(m.HELP)==list(m.HELP_EN) and not [k for k,v in m.HELP_EN.items() if len([w for w in nl(str(v)) if w not in("over","van")])>2])
# Sentences put together, with names in them
for a,b in (("Fout: er loopt al een run (x-1) op node pve2; kijk daar mee met: nightshift watch","Error: a run (x-1) is already active on node pve2; watch it there with: nightshift watch"),
    ("12 bijgewerkt, 2 mislukt","12 updated, 2 failed"),("zaterdag 16 januari","Saturday 16 January"),("overgeslagen: staat uit","skipped: powered off"),
    ("Windows-onderdelen beschadigd (0x80073712), ook na reparatie (DISM, sfc)","Windows components damaged (0x80073712), also after repair (DISM, sfc)"),("al geprobeerd: updatecache opnieuw opgebouwd, DISM","already tried: update cache rebuilt, DISM"),
    ("geen enkele update lukte: Windows Update-fout 0x80004005","not a single update worked: Windows Update error 0x80004005"),("kies Repareren","choose Repair"),("[03:00:00] installeren: 2026-12 Update (KB1)","[03:00:00] installing: 2026-12 Update (KB1)"),("mislukt: configset, [round]: week moet 1 tot en met 5 zijn","failed: configset, [round]: week must be 1 to 5"),("","")):
    t(f"sentence: {b[:30]}",V(a)==b,V(a))
over=[(z,V(z)) for z in ["app demo niet bijgewerkt: "+x for x in("er wordt nog geprint","geen versie voor deze processor","niet te downloaden","download klopt niet met de controlesom","de nieuwe versie start hier niet","apt wil daarvoor iets verwijderen: nginx","na 120 minuten nog niet klaar","deze stap vraagt om een keuze van jou","er is een ingrijpende wijziging, lees die eerst op community-scripts.org","de updater wil meer geheugen of processors: 4 CPU","te weinig geheugen","te weinig ruimte op de schijf")]+
    ["app demo werkt niet goed na de update: "+x for x in("service draait niet meer: demo.service","poort luistert niet meer: 80","de webpagina geeft een fout op poort 80")]+["nieuwe hoofdversie, kijk de app even na: demo van 1.0 naar 2.0","geen nieuwe versies van apps","demo: geen nieuwe versie","te weinig ruimte voor een app (200 MB vrij), niets bijgewerkt",
    "dnf kan geen upgrade berekenen: Error: x","dnf kon niet worden gerepareerd, zie het log","pacman is na de upgrade niet in orde, zie het log","dnf is kapot (de database van rpm), vanzelf repareren staat uit","pacman gerepareerd: een slot dat is blijven staan","niet alles past bij elkaar, dat deel wacht: x","OPNsense kan niet zien of er updates zijn: x","10 pakketten, OPNsense van 26.1 naar 26.1.3",
    "300 pakketten, van bookworm naar trixie","de eerste, kleine stap lukte niet helemaal: x","4 updates, 1 Docker, 1 app beschikbaar, 2 op te ruimen, salt te verwijderen","2 updates, 3 apps beschikbaar","nog vastgezet, gaat er de volgende keer af: nginx","de eigen opdracht kon niet worden klaargezet"] if nl(V(z)) or re.search("geheugen|beschikbaar",V(z))]
t("results of a machine that are put together, all of it in English",not over,"\n".join(map(str,over)))
P=set()
for f in os.listdir(B):
    if f.endswith((".py",".sh",".ps1")) and f!="build.py": P|=set(re.findall(r"""(?:phase|Set-Phase) ["']([^"'$]+)["']|phase="([^"{]+)\"""",open(B+"/"+f,encoding="utf-8").read()))
P={a or b for a,b in P}; t("every step of a run has a name in English",len(P)>30 and not [p for p in P if V(p)==p],[p for p in P if V(p)==p])
t("why the other of a pair is left alone, all of it in English",[V("niet aangeraakt, want dns01 "+x) for x in("mist service a.service sinds 28-12","mist poort 53 sinds 28-12","staat uit","geeft geen antwoord","staat op pve3, en die is offline")]==["not touched, because dns01 "+x for x in("lacks service a.service since 28-12","lacks port 53 since 28-12","is off","does not answer","is on pve3, which is offline")])
# The short text in the column NOTE and the headings of the report, filled in with something that is not a word
short=[re.sub(r"\{\d\}","X7",x) for tab in (m.NOTES,m.SKIPS) for _,a,b,_ in tab for x in (a,b)]; SAME={"X7","X7 niet X7","Docker","enterprise-repo",""}
left=[(x,V(x)) for x in short if x not in SAME and (V(x)==x or nl(V(x)) or re.search(r"\b(ontbreekt|zelf|gerepareerd|geheugen|ongebruikt|updater te|schijf|beschikbaar|wacht|bijgewerkt|geen|te)\b",V(x)))]; t("notes in the table in English",not left,left)
for a,b in (("Stand: gepland","Status: planned"),("do 21 jan 22:00, klaar rond 22:03","Thu 21 Jan 22:00, finished around 22:03"),("za 30 jan 22:00, klaar rond 22:03","Sat 30 Jan 22:00, finished around 22:03"),("Patchronde gepauzeerd","Patch round paused"),("Patchronde hervat","Patch round resumed"),
    ("Goedgekeurd: patchronde mei","Approved: patch round May"),("dag 1 en 15 van de maand en de laatste dag","day 1 and 15 and the last day of the month"),("ma","Mon"),("beveiliging","security"),("geen, zo ingesteld","none, set that way"),("2 schema's","2 schedules"),("weg","removed"),("backup gemaakt","backup made"),
    ("Fout: de run is niet gestart, zie /x/worker.log","Error: the run did not start, see /x/worker.log"),("instellingen","settings"),("klaar: 1 updates beschikbaar","done: 1 update available"),("van Debian 12 naar 13, 300 pakketten","from Debian 12 to 13, 300 packages"),("app teruggezet, pakketten zijn bijgewerkt: x start niet","app put back, packages are updated: x does not start"),("niet bereikbaar (4x geprobeerd)","not reachable (tried 4x)")): t("in English: "+b[:40],V(a)==b,V(a))
t("what there is to go back to, also for a node",[V(x) for x in re.findall(r'net="([^"]+)"',open(B+"/worker.py").read())]==["/etc kept"],re.findall(r'net="([^"]+)"',open(B+"/worker.py").read()))
t("a step is not the same as the outcome",V("controleren")=="checking" and V(m.LOOK["unhealthy"][2])=="check it",V("controleren"))
t("names stay whole",m.T_all({"name":"klaar","t":"klaar","rows":[{"node":"mislukt","why":"mislukt"}]},("name","node"))=={"name":"klaar","t":"done","rows":[{"node":"mislukt","why":"failed"}]})
t("what is already translated stays",V(m.Said("klaar"))=="klaar"); t("text without a translation stays the same",V("E: Unable to locate package foo")=="E: Unable to locate package foo")
# A line from a machine, with hundreds of places to cut: each of them used to look at all that comes after it, and that took seconds per line of the log
W=m.Lang.words; one,asked=W.one,[0]
def counted(*a): asked[0]+=1; return one(*a)
W.one=counted
for cut in (": ",", ",". "," en "): V(cut.join(f"{i:x}q" for i in range(400))[:1990])
W.one=one; t("a line full of separators costs little",asked[0]<100,asked[0]); t("and an ordinary list is still translated",V("web01: mislukt, web02: overgeslagen")=="web01: failed, web02: skipped",V("web01: mislukt, web02: overgeslagen"))
# The setting itself
s.g(101,"web01",state={"up":["a","b"]}); s.g(102,"klaar",state={"up":[]}); E0=s.env(); E0.pop("PVU_LANG",None); s.env=lambda: E0
s.pu("list"); t("English without a setting",s.rc==0 and not nl(s.out.replace("klaar","")) and "klaar" in s.out,s.out)
s.pu("check","all"); t("check in English",s.rc==0 and "2 updates available" in s.out and not nl(s.out.replace("klaar","").replace(s.d,"")),s.out)
F=s.d+"/pve/nightshift.toml"; open(F,"w").write('language = "nl"\n'); s.pu("report"); t("language = nl: Dutch, old runs too","1 met updates" in s.out and "OPMERKING" in s.out,s.out)
open(F,"w").write('[machines.101]\nlanguage = "nl"\n'); s.pu("list"); t("language cannot differ per machine",s.rc==2 and s.out.startswith("Error: ") and not nl(s.out.replace(s.d,"")),s.out)
open(F,"w").write('language = "de"\n'); s.pu("list"); t("unknown language is reported",s.rc==2 and "language must be en or nl" in s.out,s.out)
print(f"{sum(uit)} passed {len(uit)-sum(uit)} failed"); shutil.rmtree(globals()["H"] and s.d.rsplit("/",1)[0],ignore_errors=True) if all(uit) else None; sys.exit(not all(uit))
