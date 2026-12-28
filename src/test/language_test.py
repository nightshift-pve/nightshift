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
en,ned=m.web_page("en"),m.web_page("nl"); t("both pages are in it",js in en and open(B+"/web/app.js").read() in ned and '<html lang="en">' in en and '<html lang="nl">' in ned and "@NONCE@" in en)
open(s.d+"/en.js","w").write(js); t("English page is valid JavaScript",subprocess.run(["node","--check",s.d+"/en.js"],capture_output=True).returncode==0)
t("help equally complete in both languages",list(m.HELP)==list(m.HELP_EN) and not [k for k,v in m.HELP_EN.items() if len([w for w in nl(str(v)) if w not in("over","van")])>2])
# Sentences put together, with names in them
for a,b in (("Fout: er loopt al een run (x-1) op node pve2; kijk daar mee met: nightshift watch","Error: a run (x-1) is already active on node pve2; watch it there with: nightshift watch"),
    ("12 bijgewerkt, 2 mislukt","12 updated, 2 failed"),("zaterdag 16 januari","Saturday 16 January"),("overgeslagen: staat uit","skipped: powered off"),("mislukt: configset, [round]: week moet 1 tot en met 5 zijn","failed: configset, [round]: week must be 1 to 5"),("","")):
    t(f"sentence: {b[:30]}",V(a)==b,V(a))
P=set()
for f in os.listdir(B):
    if f.endswith((".py",".sh",".ps1")) and f!="build.py": P|=set(re.findall(r"""(?:phase|Set-Phase) ["']([^"'$]+)["']|phase="([^"{]+)\"""",open(B+"/"+f,encoding="utf-8").read()))
P={a or b for a,b in P}; t("every step of a run has a name in English",len(P)>30 and not [p for p in P if V(p)==p],[p for p in P if V(p)==p])
t("why the other of a pair is left alone, all of it in English",[V("niet aangeraakt, want dns01 "+x) for x in("mist service a.service sinds 28-12","mist poort 53 sinds 28-12","staat uit","geeft geen antwoord","staat op pve3, en die is offline")]==["not touched, because dns01 "+x for x in("lacks service a.service since 28-12","lacks port 53 since 28-12","is off","does not answer","is on pve3, which is offline")])
t("names stay whole",m.T_all({"name":"klaar","t":"klaar","rows":[{"node":"mislukt","why":"mislukt"}]},("name","node"))=={"name":"klaar","t":"done","rows":[{"node":"mislukt","why":"failed"}]})
t("what is already translated stays",V(m.Said("klaar"))=="klaar"); t("text without a translation stays the same",V("E: Unable to locate package foo")=="E: Unable to locate package foo")
# The setting itself
s.g(101,"web01",state={"up":["a","b"]}); s.g(102,"klaar",state={"up":[]}); E0=s.env(); E0.pop("PVU_LANG",None); s.env=lambda: E0
s.pu("list"); t("English without a setting",s.rc==0 and not nl(s.out.replace("klaar","")) and "klaar" in s.out,s.out)
s.pu("check","all"); t("check in English",s.rc==0 and "2 updates available" in s.out and not nl(s.out.replace("klaar","").replace(s.d,"")),s.out)
F=s.d+"/pve/nightshift.toml"; open(F,"w").write('language = "nl"\n'); s.pu("report"); t("language = nl: Dutch, old runs too","1 met updates" in s.out and "OPMERKING" in s.out,s.out)
open(F,"w").write('[machines.101]\nlanguage = "nl"\n'); s.pu("list"); t("language cannot differ per machine",s.rc==2 and s.out.startswith("Error: ") and not nl(s.out.replace(s.d,"")),s.out)
open(F,"w").write('language = "de"\n'); s.pu("list"); t("unknown language is reported",s.rc==2 and "language must be en or nl" in s.out,s.out)
print(f"{sum(uit)} passed {len(uit)-sum(uit)} failed"); shutil.rmtree(globals()["H"] and s.d.rsplit("/",1)[0],ignore_errors=True) if all(uit) else None; sys.exit(not all(uit))
