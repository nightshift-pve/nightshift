# Tests the queue of the web interface and what the screen gets to see about Docker and Alpine, on a simulated cluster.
import os; os.environ.setdefault("PVU_LANG","nl")
import os,sys
H=os.path.dirname(os.path.abspath(__file__)); W=open(H+"/web_test.py").read(); a,b,c=W.index("# --- Checkmk\n"),W.index("# --- web\n"),W.index("TT=T;")
os.environ["PVU_POLL"]="0.3"; exec(compile((W[:a]+W[b:c]).replace("os.path.abspath(__file__)",repr(H+"/x")),"web","exec"))
TT=T; T=lambda n,c: s.t(n,c); s.out=""; s.rc=0
def key(u): a=api("login",user=u,realm="pve",password="goed"); return a.get("session") or inlog(u)["session"]
SP=lambda act,**k: dict({"act":act,"pick":[],"os":[],"nodes":[],"flags":[],"remove":[],"parallel":None},**k)
def users(uit="",kijk=""):      # jan manages, sanne and piet operate
    open(s.d+"/pve/user.cfg","w").write("user:root@pam:1:0::::::\n"+"".join(f"user:{u}@pve:1:0:::::\n" for u in("jan","piet","sanne","zonder"))+f"group:nightshift-admin:jan@pve:x:\ngroup:nightshift-operate:{','.join(u+'@pve' for u in('piet','sanne') if u!=uit)}:x:\ngroup:nightshift-view:zonder@pve:x:\n")
users(); JK,PK,SK,ZK=key("jan"),key("piet"),key("sanne"),key("zonder")
def zet(i,**k): f=f"{s.d}/guests/{i}/state.json"; json.dump(dict(json.load(open(f)),**k),open(f,"w"))
def sta(i): return json.load(open(f"{s.d}/guests/{i}/state.json"))
Q=lambda k=None: api("overview",k or JK)["queue"]; go=lambda k,sp,q=True: api("start",k,spec=sp,queue=q)
def wacht(f,n=300):
    for _ in range(n):
        v=api("overview",JK)
        if f(v): return v
        time.sleep(.1)
    return v
leeg=lambda v: not v["live"] and not v["other"] and not v["queue"]["items"]
R=lambda: api("runs",JK)["runs"]
v=api("overview",JK); T("screen starts with an empty queue",v["queue"]=={"items":[],"paused":"","note":""} and v["version"]==api("realms")["version"])
z=go(JK,SP("check",pick=["101"])); s.out=str(z); T("nothing busy: starts right away",z["code"]==200 and z.get("run") and not z.get("queued")); wacht(leeg)
zet(101,up=["a","b"],slow=1.2); zet(103,up=["c"]); a=go(JK,SP("run",pick=["101"])); wacht(lambda v:v["live"])
z=go(JK,SP("run",pick=["103"]),False); T("without a queue: the old explanation",z["code"]==409)
rr=api("run",JK,run=a["run"])["rows"]; T("active run in the history: proper percentage",all(not x["o"] or re.fullmatch(r"\d+%",x["o"]) for x in rr)); z1=go(PK,SP("run",pick=["103"])); z2=go(SK,SP("check",os=["linux"])); z3=go(JK,SP("check",pick=["host:pve1"])); q=Q(); s.out=str((z1,z2,z3,q))
T("answer names its own task",[z1.get("id"),z2.get("id"),z3.get("id")]==[x["id"] for x in q["items"]]); T("during a run it goes into the queue",[z1.get("queued"),z2.get("queued"),z3.get("queued")]==[1,2,3] and [x["label"] for x in q["items"]]==["dns01","Linux","pve1"] and [x["by"] for x in q["items"]]==["piet@pve","sanne@pve","jan@pve"])
z=go(PK,SP("run",pick=["103"])); T("a duplicate is refused",z["code"]==409 and "al in de wachtrij" in z["error"])
T("viewer may do nothing with the queue",go(ZK,SP("check",os=["linux"]))["code"]==403 and api("queue",ZK,do="drop",id=q["items"][0]["id"])["code"]==403 and len(Q(ZK)["items"])==3)
z=go(JK,SP("run",pick=["host:pve1"])); h=Q()["items"][-1]["id"]; T("an operator cannot remove a task of a manager",z["queued"]==4 and api("queue",PK,do="drop",id=h)["code"]==403 and api("queue",JK,do="drop",id=h)["code"]==200)
z=api("queue",JK,do="first",id=q["items"][2]["id"]); T("move to the front",z["code"]==200 and [x["label"] for x in z["queue"]["items"]]==["pve1","dns01","Linux"])
T("unknown or already gone: explanation",api("queue",JK,do="drop",id="zomaar")["code"]==409 and api("queue",JK,do="onzin",id=q["items"][0]["id"])["code"]==400)
v=wacht(leeg,900); r=R(); s.out=str([(x["mode"],x["label"],x["by"]) for x in r[:4]]); T("queue works itself off, in order and under its own name",[(x["mode"],x["label"],x["by"]) for x in r[:4]]==[("check","Linux","sanne@pve"),("run","dns01","piet@pve"),("check","pve1","jan@pve"),("run","web01","jan@pve")] and sta(103)["up"]==[] and not v["queue"]["note"])
T("everything is in the log",all(any(w in x["what"] for x in api("access",JK)["log"]) for w in("in de wachtrij: bijwerken, dns01","vooraan in de wachtrij","uit de wachtrij gehaald")))
# --- stopping halts the queue
zet(101,up=["a","b"],slow=4); zet(103,up=["c"]); go(JK,SP("run",pick=["101"])); a=wacht(lambda v:v["live"])["live"]; go(JK,SP("run",pick=["103"])); z=api("stop",JK,run=a["run"]); v=wacht(lambda v:v["queue"]["paused"],900); s.out=str((z,v["queue"],R()[:2]))
T("after stopping the queue waits for you","gestopt door gebruiker" in v["queue"]["paused"] and len(v["queue"]["items"])==1); time.sleep(1); T("and does not start by itself",sta(103)["up"]==["c"] and not api("overview",JK)["live"])
z=go(JK,SP("check",pick=["101"])); T("something new joins at the back then too",z.get("queued")==2)
T("continue",api("queue",PK,do="go")["code"]==200); wacht(leeg,600); T("after that everything runs out",sta(103)["up"]==[] and R()[0]["label"]=="web01")
# --- excluding while it is in the queue already
zet(101,up=["a","b"],slow=1.5); zet(103,up=["c"]); go(JK,SP("run",pick=["101"])); wacht(lambda v:v["live"]); go(JK,SP("run",pick=["101","103"],flags=["reboot"])); z=api("tag",JK,key="103",tag="noupdate",on=True); wacht(leeg,600); K=[x["key"] for x in api("run",JK,run=R()[0]["run"])["rows"]]; s.out=str((z,K,sta(103)))
T("in the queue and excluded after that: no longer comes along",z["code"]==200 and K==["101"] and sta(103)["up"]==["c"])
z=go(JK,SP("run",pick=["103"])); wacht(leeg); s.out=str((z,sta(103))); T("excluded and started by hand: does go",z["code"]==200 and sta(103)["up"]==[]); api("tag",JK,key="103",tag="noupdate",on=False)
# --- rights, old and foreign content
zet(101,up=["a"],slow=2); a=go(JK,SP("run",pick=["101"])); wacht(lambda v:v["live"]); go(SK,SP("check",pick=["103"])); n=len(R()); users(uit="sanne"); v=wacht(lambda v:v["queue"]["note"]); s.out=str(v["queue"])
T("rights lost: task lapses with an explanation","sanne@pve mag dit niet meer" in v["queue"]["note"] and not v["queue"]["items"] and len(R())==n); users(); T("click the explanation away",api("queue",JK,do="seen")["queue"]["note"]=="")
F=s.d+"/log/wachtrij.json"; zet(101,up=["a"],slow=2); go(JK,SP("run",pick=["101"])); wacht(lambda v:v["live"]); go(JK,SP("check",pick=["103"])); d=json.load(open(F)); d["items"][0]["at"]-=90000; json.dump(d,open(F,"w")); v=wacht(lambda v:v["queue"]["note"]); T("longer than a day in the queue: lapses","langer dan een dag" in v["queue"]["note"]); api("queue",JK,do="seen"); wacht(leeg)
# a run that was stopped gives the lock back first, and writes down that it was stopped after that: in between nothing may start
wacht(leeg,600); api("queue",JK,do="seen"); n=len(R()); old=R()[0]["run"]; new=time.strftime("%Y%m%d-%H%M%S",time.localtime(time.time()+2)); os.makedirs(f"{s.d}/log/{new}"); st=json.load(open(f"{s.d}/log/{old}/state.json"))
slot=subprocess.Popen([sys.executable,"-c","import time; time.sleep(120)","nightshift","_worker",f"{s.d}/log/{new}"]); end=lambda **k: (json.dump({**st,"run":new,"pid":slot.pid,"start":time.time(),**k},open(f"{s.d}/log/{new}/new","w")),os.replace(f"{s.d}/log/{new}/new",f"{s.d}/log/{new}/state.json")); end(done=False,end=None,stop="gestopt door gebruiker")
d=json.load(open(F)); d["items"]=[{"id":"abc","spec":SP("check",pick=["103"]),"label":"dns01","user":"jan@pve","at":time.time()}]; json.dump(d,open(F,"w")); time.sleep(1.5); q=Q(); s.out=str((q,R()[:2])); T("a run that is just ending: the queue waits for how it ended",len(q["items"])==1 and not q["items"][0].get("begun") and not q["paused"] and len(R())==n+1)
end(done=True,end=time.time(),stop="gestopt door gebruiker"); v=wacht(lambda v:v["queue"]["paused"],100); s.out=str(v["queue"]); T("and it was stopped: the queue stands still","gestopt door gebruiker" in v["queue"]["paused"] and len(v["queue"]["items"])==1); slot.kill(); slot.wait(); api("queue",JK,do="go"); wacht(leeg,600)
zet(101,up=["a"],slow=3); go(JK,SP("run",pick=["101"])); wacht(lambda v:v["live"]); [go(JK,SP("check",pick=["103"],parallel=i+1)) for i in range(20)]; z=go(JK,SP("check",pick=["102"])); T("no more than twenty",z["code"]==409 and "vol" in z["error"])
d=json.load(open(F)); d["items"]=d["items"][:1]; json.dump(d,open(F,"w")); os.kill(do.pid,15); do.wait(); T("executing part gone: queue stays visible",len(Q()["items"])==1)
do=subprocess.Popen([sys.executable,PU,"_do"],env=E,stderr=open(s.d+"/do2.err","w")); wacht(leeg,600); T("after a new version the queue goes on",R()[0]["label"]=="dns01" and R()[0]["mode"]=="check")
json.dump({"boot":"vorige","items":[{"id":"x","spec":SP("run",os=["linux"]),"label":"Linux","user":"jan@pve","at":time.time()}],"paused":"","note":"","seen":""},open(F,"w")); n=len(R()); time.sleep(1); T("after a restart of the node nothing starts by itself",not Q()["items"] and len(R())==n)
open(F,"w").write("[kapot"); time.sleep(.7); T("broken file: empty queue, no error",api("overview",JK)["code"]==200 and not Q()["items"] and go(JK,SP("check",pick=["103"]))["code"]==200); wacht(leeg)
# --- Alpine and Docker
s.g(130,"alp",state={"up":["musl","openssl"]}); r=s.d+"/guests/130"; os.makedirs(r+"/etc/apk"); os.makedirs(r+"/lib/modules/6.12.13-0-virt",exist_ok=True)
open(r+"/etc/os-release","w").write('ID=alpine\nPRETTY_NAME="Alpine Linux v3.22"\n'); open(r+"/etc/alpine-release","w").write("3.22.8\n"); open(r+"/etc/apk/repositories","w").write("https://dl-cdn.alpinelinux.org/alpine/v3.22/main\n"); open(r+"/etc/apk/world","w").write("alpine-base\n"); x=f"{s.d}/pve/nodes/pve1/lxc/130.conf"; t=open(x).read(); open(x,"w").write(re.sub(r"ostype: \w+","ostype: alpine",t))
M=lambda k: next(m for m in api("overview",JK)["machines"] if m["key"]==k)
go(JK,SP("check",pick=["130"])); wacht(leeg); m=M("130"); s.out=str(m); T("Alpine: updates visible",m["os"]=="linux" and m["s"]=="up" and m["u"]==2)
go(JK,SP("run",os=["linux"])); wacht(leeg,600); m=M("130"); s.out=str(m); T("Alpine comes along with Linux",m["s"]=="ok" and sta(130)["up"]==[])
C=lambda n,**k: dict({"id":n+"id","name":n,"img":n+":1","iid":"sha256:"+n+"oud","proj":"p","svc":n,"wd":s.d,"files":s.d+"/compose.yml"},**k); open(s.d+"/compose.yml","w").write("services: {}\n")
zet(103,up=[],docker={"c":[C("app"),C("bij"),C("los",proj="",svc="")],"reg":{"app:1":"sha256:appnieuw","los:1":"sha256:losnieuw"}})
go(JK,SP("check",pick=["103"])); wacht(leeg); m=M("103"); s.out=str(m); T("Docker: screen shows which container can be newer",m["docker"]=={"n":3,"new":["app"],"solo":["los"],"unknown":0,"rest":m["docker"]["rest"]} and m["s"]=="ok")
d=api("machine",JK,key="103"); T("and in the message",any("docker" in x["detail"] for x in d["notes"]) and d["row"]["docker"]["new"]==["app"])
z=go(JK,SP("run",pick=["103"],flags=["docker"])); wacht(leeg,600); m=M("103"); s.out=str((z,m)); T("updating Docker through the screen",m["docker"] and m["docker"]["new"]==[] and m["docker"]["n"]==3 and sta(103)["docker"]["loc"]["app:1"]=="sha256:appnieuw")
z=api("plan",JK,days=[1],time="02:00",spec=SP("run",os=["linux"],flags=["docker"])); q=api("planning",JK)["plans"][-1]; s.out=str(q); T("schedule with only Docker added",z["code"]==200 and q["argv"][-2:]==["--extras","docker"] and q["spec"]["flags"]==["docker"])
s.out=open(s.d+"/do.err").read()+open(s.d+"/do2.err").read()+open(s.d+"/gate.err").read(); T("no internal errors",not s.out.strip())
print(sum(res),"passed",len(res)-sum(res),"failed"); [(x.terminate(),x.wait()) for x in (gate,web,do)]; shutil.rmtree(TT,ignore_errors=True) if all(res) else print("kept:",TT); sys.exit(res.count(False)>0)
