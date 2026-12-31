# Apps in a whole run: always behind a snapshot or backup, a second attempt after taking away the cause, back when it stays wrong, and rest for that version
import os; os.environ.setdefault("PVU_LANG","nl")
import glob,json,re,subprocess,sys,time
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/promises_test.py").read(); exec(compile(c[:c.index("def b_report():")].replace("os.path.abspath(__file__)",repr(H+"/x")),"promises","exec"))
src=open(H+"/apps_test.py").read(); exec(compile(src[src.index('RAW="https'if False else 'X="extras=apps"'):src.index("def cs(")],"apps","exec"))
SC=SCRIPT.replace("\nstart\n","\nstart() { update_script; }\nstart\n")
def app(s,i,name,body=":",node="pve1",up=(),new="v2.0",**kw):
    s.g(i,name,node,state={"up":list(up),"web":{RAW+"/ct/demo.sh":SC.replace("BODY",body),**GH("own/demo",new)},"ports":[22,80],"http":{"80":"200"},"runs":["demo.service"]},**kw)
    r=f"{s.d}/guests/{i}"; os.makedirs(r+"/usr/bin",exist_ok=True); os.makedirs(r+"/root"); os.makedirs(r+"/tmp",exist_ok=True)
    open(r+"/usr/bin/update","w").write(f'bash -c "$(curl -fsSL {RAW}/ct/demo.sh)"\n'); open(r+"/root/.demo","w").write("1.0\n")
V=lambda s,i: open(f"{s.d}/guests/{i}/root/.demo").read().strip()
RAN=lambda s,i: len(open(f"{s.d}/guests/{i}/ran").read().splitlines()) if os.path.exists(f"{s.d}/guests/{i}/ran") else 0
CONF=lambda s,i: open(glob.glob(f"{s.d}/pve/nodes/*/*/{i}.conf")[0]).read()
FAIL1='if [ ! -e $R/tried ]; then touch $R/tried; %s; fi'       # wrong the first time only
NOTE=lambda s: json.load(open(s.d+"/log/apps.json")) if os.path.exists(s.d+"/log/apps.json") else {}
def p_good():
    s=C("ap-goed"); app(s,101,"alfa",up=["a"]); app(s,102,"beta"); s.g(103,"gamma")
    s.pu("check","all"); s.t("not on by itself, but pointed out",s.j["101"]["updated"]==1 and any("--extras apps" in w for w in s.j["101"]["warnings"]))
    s.pu("run","lxc","--extras","all"); s.t("'all' stays what it was: no apps",V(s,101)=="1.0" and not s.calls("snapshot 101"))
    s.pu("check","lxc","--extras","apps"); s.t("check counts them",s.j["102"]["updated"]==1 and V(s,102)=="1.0" and "1 app" in s.j["102"]["msg"])
    app2=G(s,101); app2["up"]=["a"]; app2.pop("nieuw",0); json.dump(app2,open(f"{s.d}/guests/101/state.json","w"))
    s.pu("run","lxc","--extras","apps"); s.t("packages and app updated",s.r(101)=="ok" and s.j["101"]["updated"]==2 and "demo bijgewerkt" in s.j["101"]["msg"] and V(s,101)=="2.0")
    s.t("always behind its own snapshot, without that being asked",len(s.calls("pct snapshot 101"))==1 and len(s.calls("pct snapshot 102"))==1 and not s.calls("pct snapshot 103") and s.r(102)=="ok" and s.j["102"]["updated"]==1)
    p=json.load(open(sorted(glob.glob(f"{s.d}/log/*/packs/101.json"))[-1])); s.t("the list of what changed knows both",["demo","1.0","2.0"] in [x[:3] for x in p["done"]] and any(x[0]=="a" for x in p["done"]))
    s.pu("run","lxc","--extras","apps"); s.t("a second time: nothing, no snapshot",s.r(101)=="uptodate" and len(s.calls("pct snapshot 101"))==1)
    s=C("ap-twee"); app(s,101,"alfa",up=["a"]); app(s,102,"beta"); s.pu("run","lxc","--extras","apps","--snapshot"); a,b=[x.split("101 ")[1].split()[0] for x in s.calls("pct snapshot 101")]
    s.t("asked for a snapshot: the way back to before the packages is named too",a!=b and any(f"--to {a}" in w for w in s.j["101"]["warnings"])); s.t("packages changed nothing: one snapshot is enough",len(s.calls("pct snapshot 102"))==1 and s.r(102)=="ok" and not any("twee snapshots" in w for w in s.j["102"]["warnings"]))
    s.pu("rollback","101","--to",a); s.t("and that works",s.rc==0 and any(a in x for x in s.calls("pct rollback 101"))); s.pu("rollback","101","--to","pveupd-20200101-000000"); s.t("one that is gone does nothing",s.rc!=0)
def p_twice():
    s=C("ap-tweede"); app(s,101,"alfa",FAIL1%"echo 'heap out of memory'; exit 134",extra="memory: 2048\ncores: 2\n"); s.pu("run","101","--extras","apps")
    s.t("second attempt works, from the state before it",s.r(101)=="ok" and V(s,101)=="2.0" and len(s.calls("pct rollback 101"))==1 and RAN(s,101)==2)
    sets=[x.split("pct set 101 ")[1].strip() for x in s.calls("pct set 101")]; s.t("more memory for as long as it takes, twice as much after a shortage",sets[0]=="--memory 6144 --cores 4" and sets[1]=="--memory 12288")
    s.t("and back to what it was","memory: 2048" in CONF(s,101) and "cores: 2" in CONF(s,101) and not json.load(open(s.d+"/log/geleend.json")))
def p_back():
    s=C("ap-terug"); app(s,101,"alfa","echo 'error: kapot'; exit 1",up=["a"]); s.pu("run","101","--extras","apps")
    s.t("twice wrong: put back, packages stay",s.r(101)=="rolledback" and V(s,101)=="1.0" and G(s,101)["up"]==[] and len(s.calls("pct rollback 101"))==2 and "app teruggezet, pakketten zijn bijgewerkt" in s.j["101"]["msg"] and "kapot" in s.j["101"]["msg"] and s.rc==1)
    s.t("machine is on again",open(s.d+"/status/101").read()=="running" and s.j["101"]["updated"]==1)
    s.t("version remembered",NOTE(s)["101"]["demo"]["v"]=="v2.0")
    os.environ["PVU_BY"]="planning"; s.pu("run","101","--extras","apps"); s.t("a schedule leaves this version alone for a week",s.r(101)=="uptodate" and len(s.calls("pct rollback 101"))==2 and any("ging mis" in w for w in s.j["101"]["warnings"]))
    del os.environ["PVU_BY"]; s.pu("run","101","--extras","apps"); s.t("by hand always",len(s.calls("pct rollback 101"))==4)
    n=NOTE(s); n["101"]["demo"]["t"]-=7*86400; json.dump(n,open(s.d+"/log/apps.json","w")); open(f"{s.d}/guests/101/tried","w").close(); st=G(s,101); st["web"][RAW+"/ct/demo.sh"]=SC.replace("BODY",":"); json.dump(st,open(f"{s.d}/guests/101/state.json","w"))
    os.environ["PVU_BY"]="planning"; s.pu("run","101","--extras","apps"); del os.environ["PVU_BY"]; s.t("after a week again, and forgotten when it works",s.r(101)=="ok" and V(s,101)=="2.0" and not NOTE(s))
    s=C("ap-vraag"); app(s,101,"alfa","exit 75"); s.pu("run","101","--extras","apps"); s.t("needs a choice: put back once, a remark and no failure",s.r(101)=="uptodate" and s.rc==0 and len(s.calls("pct rollback 101"))==1 and any("keuze" in w for w in s.j["101"]["warnings"]) and V(s,101)=="1.0")
def p_lost():
    L=lambda f: SC.replace("BODY",":").replace("echo 2.0 >$R/root/.demo;",f"if {f}; then touch $R/tried; echo 'github: no connection after 3 attempts'; else echo 2.0 >$R/root/.demo; fi;")
    def lost(s,f): app(s,101,"alfa"); x=G(s,101); x["web"][RAW+"/ct/demo.sh"]=L(f); json.dump(x,open(f"{s.d}/guests/101/state.json","w"))
    s=C("ap-kwijt"); lost(s,"true"); s.pu("run","101","--extras","apps"); s.t("no connection: put back and said so, the version is not to blame",s.r(101)=="rolledback" and V(s,101)=="1.0" and "geen verbinding" in s.j["101"]["msg"] and not NOTE(s))
    n=len(s.calls("pct snapshot 101")); os.environ["PVU_BY"]="planning"; s.pu("run","101","--extras","apps"); del os.environ["PVU_BY"]; s.t("so the next schedule simply tries again",len(s.calls("pct snapshot 101"))==n+1)
    s=C("ap-even"); lost(s,"[ ! -e $R/tried ]"); s.pu("run","101","--extras","apps"); s.t("gone for a moment: the second attempt does it",s.r(101)=="ok" and V(s,101)=="2.0" and not NOTE(s))
def p_backup():
    s=C("ap-dump",nosnap=[101,102]); app(s,101,"alfa",FAIL1%"exit 6",backup=None); app(s,102,"beta","echo stuk; exit 1",backup=1); s.pu("run","lxc","--extras","apps")
    s.t("no snapshot possible: a backup first, and once more in place",s.r(101)=="ok" and len(s.calls("pve1 vzdump 101"))==1 and V(s,101)=="2.0" and not s.calls("rollback"))
    s.t("wrong twice: failed, backup named, also when there was a backup already",s.r(102)=="failed" and len(s.calls("pve1 vzdump 102"))==1 and any("backup van zojuist" in w for w in s.j["102"]["warnings"]) and RAN(s,102)==2)
    s=C("ap-niks",'no_safety_net = "continue"\n',nosnap=[101],dumpfail=1); app(s,101,"alfa",up=["a"]); s.pu("run","101","--extras","apps")
    s.t("never without a safety net, the packages still count",s.r(101)=="ok" and V(s,101)=="1.0" and G(s,101)["up"]==[] and any("geen vangnet" in w for w in s.j["101"]["warnings"]))
    s=C("ap-geheim",nosnap=[101]); app(s,101,"alfa","echo stuk; exit 1",backup=1); r=f"{s.d}/guests/101"; open(r+"/root/.pgpass","w").write("db:5432:*:postgres:Geheim123\n"); os.chmod(r+"/root/.pgpass",0o600); s.pu("run","101","--extras","apps")
    ziet=[os.path.join(d,f) for d,sub,F in os.walk(r+"/var/lib/pve-update") for f in F if os.stat(d).st_mode&1 and os.stat(d+"/"+f).st_mode&4 and "Geheim123" in open(d+"/"+f,errors="replace").read()]
    s.t("a password of root in a small file cannot be read by others in the machine",s.r(101)=="failed" and os.path.isdir(r+"/var/lib/pve-update/app.first") and not ziet or print(ziet))
def p_rest():
    s=C("ap-veilig",'extras = ["apps"]\nsecurity_only = true\n'); app(s,101,"alfa"); s.pu("run","101"); s.t("security only: apps wait",V(s,101)=="1.0")
    s=C("ap-perstuk",'[machines.102]\nextras = ["apps"]\n'); app(s,101,"alfa"); app(s,102,"beta"); s.pu("run","lxc"); s.t("can be chosen for one machine",V(s,101)=="1.0" and V(s,102)=="2.0")
    s=C("ap-hold",'extras = ["apps"]\nhold = ["demo"]\n'); app(s,101,"alfa"); s.pu("run","101"); s.t("on hold",V(s,101)=="1.0" and not s.calls("snapshot"))
    s=C("ap-fout",'extras = ["app"]\n'); s.pu("check","all"); s.t("wrong word: explained",s.rc==2 and "apps" in s.out)
    s=C("ap-hik"); app(s,101,"alfa","sleep 1"); s.c["hik"]={"101":[2,"poll"]}; s.save(); s.pu("run","101","--extras","apps"); s.t("contact lost for a moment: carries on",s.r(101)=="ok" and V(s,101)=="2.0")
    s=C("ap-dicht"); app(s,101,"alfa"); x=G(s,101); x["web"][RAW+"/ct/demo.sh"]=""; json.dump(x,open(f"{s.d}/guests/101/state.json","w")); s.pu("run","101","--extras","apps"); s.t("never started: nothing put back and it does not claim so",s.r(101)!="rolledback" and not s.calls("rollback 101") and V(s,101)=="1.0" and s.j["101"]["warnings"])
def p_lend():
    s=C("ap-krap",vrij=2); app(s,101,"alfa",extra="memory: 1024\ncores: 2\n"); s.pu("run","101","--extras","apps"); s.t("never more than the node can spare",[x.split("101 ")[1].strip() for x in s.calls("pct set 101")][0]=="--memory 2048 --cores 4" and "memory: 1024" in CONF(s,101) and s.r(101)=="ok")
    s=C("ap-vol",vrij=1); app(s,101,"alfa",extra="memory: 1024\ncores: 8\n"); s.pu("run","101","--extras","apps"); s.t("nothing to spare: just try",not s.calls("pct set 101") and s.r(101)=="ok")
    s=C("ap-crash"); app(s,101,"alfa",extra="memory: 9000\n"); json.dump({"101":{"memory":"1024","cores":None}},open(s.d+"/log/geleend.json","w")); s.pu("check","all"); s.t("a broken-off run is made good at the next one","memory: 1024" in CONF(s,101) and json.load(open(s.d+"/log/geleend.json"))=={})
def p_ways():
    s=C("ap-web","") ; app(s,101,"alfa",zet("s['http']={'80':'502'}")); s.pu("run","101","--extras","apps"); s.t("page dead afterwards: put back",s.r(101)=="rolledback" and V(s,101)=="1.0" and "webpagina" in s.j["101"]["msg"])
    s.pu("report"); s.t("report says it in so many words","app teruggezet" in s.out)
zet=lambda c:"python3 - <<'P'\nimport json,os\np=os.environ['PVU_ROOT']+'/state.json'; s=json.load(open(p)); "+c+"; json.dump(s,open(p,'w'))\nP"
def p_domain():
    s=C("ap-domein"); app(s,101,"dc","echo 'error: kapot'; exit 1",up=["a"]); os.makedirs(s.d+"/guests/101/proc/7"); open(s.d+"/guests/101/proc/7/comm","w").write("samba\n"); s.pu("run","101","--extras","apps")
    s.t("a domain controller does not go back because of an app either",s.r(101)=="failed" and not s.calls("pct rollback 101") and any(w.startswith("niet vanzelf teruggedraaid. Dit is een domeinserver met Samba") for w in s.j["101"]["warnings"]))
if __name__=="__main__":
    for g in sys.argv[1:] or [k for k in dict(globals()) if k[:2]=="p_"]:
        try: globals()[g]()
        except Exception as e: import traceback; traceback.print_exc(); res.append(False); print("  FAIL",g,e)
    print(f"{sum(res)} passed {len(res)-sum(res)} failed"); srv.shutdown()
    if all(res): shutil.rmtree(T)
    sys.exit(not all(res))
