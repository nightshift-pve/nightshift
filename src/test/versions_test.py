# What has changed, and containers left behind: first the agent, then the whole chain.
import os; os.environ.setdefault("PVU_LANG","nl")
import json,os,subprocess,sys
H=os.path.dirname(os.path.abspath(__file__)); X=open(H+"/extras_test.py").read()
exec(compile(X[:X.index("def a1():")].replace("/roots-x","/roots-v"),"extras","exec"))
def packs(r,bin="gbin"):
    o=subprocess.run(["dash",H+"/../agent.sh","packs"],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+f"/{bin}:/usr/bin:/bin:/usr/sbin:/sbin"),capture_output=True,text=True).stdout.splitlines()
    return {k:[x[2:].split("|") for x in o if x.startswith(k+"=") and "|" in x] for k in "rd"},o
ST=lambda r:json.load(open(r+"/state.json"))
r=mk("v",{"up":["libssl3","nginx","vast"],"pkgs":["libssl3","nginx","vast","oud"],"sec":["libssl3"],"hold":["vast"]})
d=go(r,"check"); p,o=packs(r); t("ready: old and new version, security, without what is held",sorted(p["r"])==[["libssl3","1.0","1.1","1"],["nginx","1.0","1.1","0"]] and p["d"]==[] and o[-1]=="eof=1",o)
x=ST(r); x["remv"]=["oud"]; json.dump(x,open(r+"/state.json","w"))
d=go(r,"update"); p,o=packs(r); t("after updating: what really changed, also what is gone",d["result"]=="ok" and sorted(p["d"])==[["libssl3","1.0","1.1","1"],["nginx","1.0","1.1","0"],["oud","1.0","","0"]] and p["r"]==[],[d["msg"],o])
r=mk("sec",{"up":["libssl3","nginx"],"sec":["libssl3"]}); d=go(r,"check","sec=1"); p,o=packs(r); t("security only: the list too",[x[0] for x in p["r"]]==["libssl3"],o)
r=mk("stuk",{"up":["foo"],"upfail":9}); d=go(r,"update"); p,o=packs(r); t("failed: nothing changed, still ready",d["result"]=="failed" and p["d"]==[] and p["r"][0][0]=="foo",o)
DC=C; src=open(H+"/alpine_test.py").read(); exec(compile(src[src.index('R="https'):src.index('r=al("a"')],"al","exec")); G=go
def go(r,m,*a):
    global H; h=H; os.makedirs(T+"/h",exist_ok=True); L=T+"/h/gbin"; os.path.islink(L) or (os.symlink(h+"/abin",L),os.symlink(h+"/../agent.sh",T+"/agent.sh")); H=T+"/h"
    try: return G(r,m,*a)
    finally: H=h
r=al("alp",{"up":["musl","openssl"]}); d=go(r,"check"); p,o=packs(r,"abin"); t("Alpine ready",sorted(p["r"])==[["musl","1.0-r0","1.1-r0","0"],["openssl","1.0-r0","1.1-r0","0"]],o)
d=go(r,"update"); p,o=packs(r,"abin"); t("Alpine changed",sorted(p["d"])==[["musl","1.0-r0","1.1-r0","0"],["openssl","1.0-r0","1.1-r0","0"]] and p["r"]==[],o); go=G; C=DC
print("leftover containers")
W5=lambda n,**k:C(n,"nginx:1",proj="web",kwijt=1,**k)
r=dk("rest",[C("app",envs=["UP=http://oude-api:80"]),W5("oude-web"),W5("oude-api"),W5("poort",poort="8081 "),W5("conf.d"),W5("proxy",labels={"traefik.enable":"true"}),C("los","l:1",proj="")],reg={})
open(r+"/stack/sub dir/nginx.conf","w").write("proxy_pass http://conf.d:80;\n# proxy_pass http://oude-web;\nserver oude-web2;\n")
d=go(r,"check",X); R={a.split("|")[0]:a.split("|") for a in d.get("dkrest","").split(";") if a}
t("only containers from a vanished compose service",set(R)=={"oude-web","oude-api","poort","conf.d","proxy"} and R["oude-web"][1:3]==["nginx:1","web"],d)
t("references found; comments and similar names do not count",[R[k][3] for k in("oude-web","oude-api","poort","conf.d","proxy")]==["","container:app","poort:8081","sub dir/nginx.conf","traefik:"],R)
n=lambda:[c["name"] for c in ST(r)["docker"]["c"]]
d=go(r,"remove","rest=los,app,weet-niet"); t("containers that still exist always stay",len(n())==7 and d["result"]=="failed" and W(d,"overgeslagen"),d)
d=go(r,"remove","rest=*"); B=os.listdir(r+"/var/lib/pve-update/containers"); t("without a choice: only what is named nowhere any more",set(n())==set(["app","oude-api","poort","conf.d","proxy","los"]) and d["result"]=="ok" and d["msg"]=="1 restcontainer weggehaald" and len(B)==1,[d,n(),B])
t("settings kept and shielded",json.load(open(r+"/var/lib/pve-update/containers/"+B[0]))[0]["name"]=="oude-web" and os.stat(r+"/var/lib/pve-update/containers/"+B[0]).st_mode&0o77==0,B)
t("no volumes erased and nothing else touched"," rm -v" not in calls(r) and "apt-get" not in calls(r).split("docker stop")[1],calls(r)[-600:])
d=go(r,"remove","rest=oude-api,poort"); t("chosen on purpose is fine",set(n())=={"app","conf.d","proxy","los"} and d["msg"]=="2 restcontainers weggehaald" and "oude-api" not in d.get("dkrest",""),d)
x=ST(r); x["rmfout"]=1; json.dump(x,open(r+"/state.json","w")); d=go(r,"remove","rest=proxy"); t("does not work: honestly reported",d["result"]=="failed" and W(d,"proxy"),d)
d=go(r,"remove","rest=proxy","role=host"); t("never on a host","proxy" in n(),d)
print("whole chain")
c=open(H+"/cluster_test.py").read(); ns={"__file__":H+"/cluster_test.py","__name__":"x"}; exec(compile(c[:c.index("def s_extra():")],"cluster","exec"),ns); Cl=ns["Cl"]
def K(s,name,cond):
    global ok,bad
    ok+=bool(cond); bad+=not cond; print("  ok  " if cond else "  FAIL",name,"" if cond else f"rc={s.rc}\n{s.out[-1500:]}\n{json.dumps(s.j)[:1500]}")
def P(s,k):
    R=sorted(x for x in os.listdir(s.d+"/log") if x[:2]=="20")[-1]
    try: return json.load(open(f"{s.d}/log/{R}/packs/{k}.json"))
    except OSError: return None
oude=[C("app","a:1"),C("oud-web","nginx:1",kwijt=1),C("oud-db","pg:1",kwijt=1,poort="5432 ")]
s=Cl("keten"); s.g(101,"web",state={"up":["libssl3"],"docker":{"c":oude,"reg":{}}}); s.g(102,"db",state={"up":["libssl3"]}); w=f"{s.d}/guests/101/st"; os.makedirs(w); open(w+"/c.yml","w").close()
s.g(160,"win","pve2","vm",state={"win":{"rounds":[["KB1"]]}},ostype="win11"); x=ST(s.d+"/guests/101"); [c.update(wd=w,files=w+"/c.yml") for c in x["docker"]["c"]]; json.dump(x,open(s.d+"/guests/101/state.json","w"))
s.pu("check","all","host","--extras","docker"); K(s,"controle bewaart wat er klaarstaat",(P(s,"102") or {}).get("ready")==[["libssl3","1.0","1.1",False]] and P(s,"host-pve1")["ready"][0][0]=="pve-manager")
K(s,"restcontainers bij de machine",[x["n"] for x in s.j["101"]["docker"]["rest"]]==["oud-web","oud-db"] and s.j["101"]["docker"]["rest"][1]["ref"]=="poort:5432")
s.pu("run","101","102"); K(s,"bijwerken bewaart wat er veranderde",P(s,"101")["done"]==[["libssl3","1.0","1.1",False]] and P(s,"101")["ready"]==[])
s.pu("changes"); K(s,"commando: laatste veranderingen",s.rc==0 and "libssl3" in s.out and "1.0 -> 1.1" in s.out and "web, db" in s.out); s.pu("changes","web"); K(s,"commando: van één machine","VERANDERD" in s.out and s.rc==0); s.pu("changes","weetniet"); K(s,"commando: onbekende machine",s.rc==2)
s.pu("remove","leftover-containers","101","--containers","101:oud-db"); K(s,"commando haalt alleen de gekozen container weg",s.rc==0 and s.r(101)=="ok" and [c["name"] for c in ST(s.d+"/guests/101")["docker"]["c"]]==["app","oud-web"] and "1 restcontainer" in s.out)
s.pu("remove","leftover-containers","all"); K(s,"zonder lijst: overal wat ongebruikt is, Windows doet niets",s.rc==0 and [c["name"] for c in ST(s.d+"/guests/101")["docker"]["c"]]==["app"] and s.r(102)=="uptodate")
for a in(["remove","leftover-containers","salt","all"],["remove","leftover-containers","101","--containers","102:x"],["remove","leftover-containers","101","--containers","101:x;y"],["remove","salt","101","--containers","101:x"]): s.pu(*a); K(s,"geweigerd: "+" ".join(a),s.rc==2)
print(f"{ok} passed {bad} failed"); __import__("shutil").rmtree(T,ignore_errors=True); __import__("shutil").rmtree(ns["T"],ignore_errors=True); sys.exit(bad>0)
