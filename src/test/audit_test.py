# One test per fault found in the 5.32 review. Every line was wrong in 5.31.2.
import os; os.environ.setdefault("PVU_LANG","nl")
import contextlib,http.server,importlib.machinery,importlib.util,io,json,re,shutil,subprocess,sys,threading,time,types
from pathlib import Path
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/cluster_test.py").read(); exec(compile(c[:c.index("def s_extra():")],"cluster","exec")); sys.dont_write_bytecode=True
NS=types.SimpleNamespace; uit=[]
def los(s):
    os.environ.update({k:v for k,v in s.env().items() if k[:4]=="PVU_" or k=="PATH"})
    l=importlib.machinery.SourceFileLoader("ns_"+s.n,PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_"+s.n,l)); l.exec_module(m); return m
def t(naam,f):
    try: r=f(); ok=bool(r) and not isinstance(r,str); meer=r
    except Exception as e: import traceback; ok,meer=False,traceback.format_exc()
    uit.append(ok); print(f"  {'ok  ' if ok else 'FAIL'} audit: {naam}"+("" if ok else "\n    "+str(meer)[-1500:]),flush=True)
def fout(M,f,*w):
    try: f()
    except(M.Usage,M.Fail) as e: return all(x in str(e) for x in w)
    return False
stil=lambda f,*a: contextlib.redirect_stdout(io.StringIO()).__enter__() and None or f(*a)

# ---------- exclusions and planning
s=Cl("uitsluiten"); [s.g(i,n,p) for i,n,p in((101,"web","pve1"),(102,"db01","pve1"),(103,"db01","pve2"),(104,"los","pve2"))]; M=los(s); cl=M.Cluster(M.load_config()); zeg=[]
t("excluded name now exists twice: neither of them",lambda: cl.excluded(["db01"],zeg.append)==["102","103"])
t("excluded name is gone: do nothing",lambda: fout(M,lambda: cl.excluded(["oude-db"],zeg.append),"oude-db","uitgesloten"))
t("excluded number is gone: the rest goes on",lambda: cl.excluded(["999","104"],zeg.append)==["104"] and any("999" in x for x in zeg))
def plan(*a,**k): s.out=(p:=subprocess.run([sys.executable,PU,*a],env=dict(s.env(),INVOCATION_ID="1",**k),stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=60)).stdout+p.stderr; return p.returncode
bij=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]
t("schedule with a vanished exclusion touches nothing",lambda: plan("run","all","--not","oude-db")==2 and all(bij(i)==["a","b"] for i in(101,102,103,104)) or s.out)
t("schedule with a double name skips both",lambda: plan("run","lxc","--not","db01")==0 and bij(102)==bij(103)==["a","b"] and bij(101)==[] or s.out)
def weggevallen():
    os.environ["INVOCATION_ID"]="1"; os.environ["PVU_BY"]="planning"; oud=M.view
    def kapot(d,*a): 
        for _ in range(1200):       # a busy computer needs longer
            if (M.read_state(d) or {}).get("done") and not Path(M.LOCK).exists(): break
            time.sleep(.05)
        time.sleep(.5); (d/"state.json").unlink(); return 1
    M.view=kapot
    try:
        with contextlib.redirect_stdout(io.StringIO()): return fout(M,lambda: M.cmd_run("check",["101"]),"halverwege")
    finally: M.view=oud; os.environ.pop("INVOCATION_ID"); os.environ.pop("PVU_BY")
t("a planned run that drops out is an error, so a message follows",weggevallen)
def rapport(): os.makedirs(s.d+"/log/20990101-000000"); p=s.pu("report"); shutil.rmtree(s.d+"/log/20990101-000000"); return p.rc==0 and "niet leesbaar" not in p.out or p.out
t("report: a run that never started does not hide the previous one",rapport)

# ---------- full disk, lock, backups
t("a full log does not stop the run",lambda: M.Worker.log(NS(dir=Path("/bestaat/niet")),None,"x") is None or True)
def lock():
    M.LOCK.mkdir(); (M.LOCK/"owner").write_text(json.dumps({"node":"pve1","pid":1,"run":"ander"})); M.ClusterLock.release("mijn"); a=M.LOCK.exists(); M.ClusterLock.release("ander"); return a and not M.LOCK.exists()
t("a run never releases the lock of another",lock)
def dood():
    M.LOCK.mkdir(); (M.LOCK/"owner").write_text(json.dumps({"node":"pve2","pid":999999,"run":"weg"})); d=NS(dead=None); d2=M.Doer.unlock
    with contextlib.redirect_stdout(io.StringIO()): d2(d); a=M.LOCK.exists(); d2(d)
    return a and not M.LOCK.exists()
t("lock of a lost run on another node goes after looking twice",dood)
g=next(x for x in cl.guests if x.key=="101")
t("room for a backup: previous backup, otherwise all disks",lambda: abs(g.backup_size([{"size":10**9,"ctime":1}])-1.3e9)<1 and NS and (lambda v:(setattr(v,"used",0),v.backup_size())[1])(g)==8*1024**3)
def vol():
    cl.load_backups(g.node); g2=next(x for x in cl.guests if x.key=="102"); gedaan=[]
    w=NS(cfg={"backup_storage":""},cluster=cl,dump=lambda j,st:gedaan.append(st["storage"]),set=lambda *a,**k:0); g2.node.api,oud=lambda *a,**k:[{"storage":"klein","content":"backup","active":1,"avail":12*1024**3,"type":"dir"}],g2.node.api; cl.backups[g2.node.name].pop(102,None); g2.used=0
    try:
        M.Worker.vzdump(w,NS(t=g2)); cl.taken[(g2.node.name,"klein")]={"101":8*1024**3}; return gedaan==["klein"] and fout(M,lambda: M.Worker.vzdump(w,NS(t=g2)),"genoeg ruimte") and cl.taken[(g2.node.name,"klein")]=={"101":8*1024**3}
    finally: g2.node.api=oud; cl.taken.clear()
t("backups at the same time count each other's room",vol)
def traag():
    n=[]; nd=NS(name="stil",api=lambda *a,**k:(n.append(1),(_ for _ in ()).throw(M.Fail("geen antwoord")))[1])
    for _ in range(3): fout(M,lambda: cl.load_backups(nd))
    return len(n)==1
t("a node that does not answer is not asked again for every machine",traag)

# ---------- settings
def oudelezer(tekst):
    oud=sys.modules.get("tomllib"); sys.modules["tomllib"]=None
    try: return M.toml(tekst)
    finally: sys.modules.pop("tomllib"); oud and sys.modules.__setitem__("tomllib",oud)
t("PVE 7: heading with quotes and ] in text",lambda: oudelezer('a = "x]=[y"\nl = ["a]b",\n "c"]\n[machines."101"]\nauto_rollback = true\n[checkmk.names]\n"1" = "a.b"\n')=={"a":"x]=[y","l":["a]b","c"],"machines":{"101":{"auto_rollback":True}},"checkmk":{"names":{"1":"a.b"}}})
def samen():
    a,b=M.config_files(); os.makedirs(b.parent,exist_ok=True); a.write_text('[machines.101]\nautoremove = false\n[machines.102]\ndocker_x = 1\n'.replace("docker_x = 1","autoremove = false")); b.write_text('[machines.101]\nfix_packages = false\n')
    try: x=M.load_config()["machines"]; return x["101"]=={"autoremove":False,"fix_packages":False} and x["102"]=={"autoremove":False}
    finally: a.unlink(); b.unlink()
t("settings per machine: node adds to the cluster",samen)
def grens(): 
    p,M.POLL=M.POLL,2
    try: return fout(M,lambda: M.check_config({**M.load_config(),"stall":"5s"}),"stall","1m") and fout(M,lambda: M.check_config({**M.load_config(),"timeout":"1m"}),"timeout")
    finally: M.POLL=p
t("impossibly short wait is refused",grens)
t("output of config is itself a valid file",lambda: (lambda d: d["pause"]=="" and "wait_users" in d and "pause" not in d["mail"])(__import__("tomllib").loads(s.pu("config").out)))
def geen(): p=M.PLAN_OFF; a=p.exists(); M.no_plans(); b=p.exists(); p.unlink(missing_ok=True); return not a and b
t("planning left empty on purpose is remembered",geen)
def kapot():
    a=M.config_files()[0]; a.write_text("stall = 'x'\n")
    try: return M.calm_config()["stall"]==M.DEFAULTS["stall"]
    finally: a.unlink()
t("a mistake in the settings does not hold up the screens",kapot)
def talen():
    f=M.Lang.fixed; M.Lang.fixed="en"
    try: a=time.time(); x=M.T(", ".join(["naam"]*3000)); return bool(x) and time.time()-a<2
    finally: M.Lang.fixed=f
t("an extremely long line does not stall the translation",talen)

# ---------- CD, hosts
def cd():
    M.LOGDIR.mkdir(exist_ok=True); f=M.LOGDIR/"virtio-cd.json"; f.write_text(json.dumps({"300":["ide2","local:iso/eigen.iso,media=cdrom","local:iso/virtio-win.iso"]})); plan0=M.agent_plan
    q=NS(key="300",name="win",status="stopped",conf={"ide2":"local:iso/virtio-win.iso,media=cdrom,size=1G"},refresh_status=lambda:0,node=NS(run=lambda *a,**k:M.Res(0,"","") if hasattr(M,"Res") else NS(rc=0,out="",err="",error="")))
    M.agent_plan=lambda g:{"zelf":False,"uit":False,"iso":"local:iso/virtio-win.iso","cmd":"","how":"iso","set":False,"wat":""}
    w=NS(set=lambda *a,**k:0,log=lambda *a:0,os_lock=threading.Lock(),cfg={})
    try: 
        with contextlib.suppress(M.Skip): M.Worker.arrange_agent(w,NS(t=q))
        return json.loads(f.read_text())["300"][1]=="local:iso/eigen.iso,media=cdrom"
    finally: M.agent_plan=plan0; f.unlink()
t("guest agent a second time: its own CD is not forgotten",cd)
stem=lambda tekst: M.votes_left(NS(run=lambda *a,**k:NS(rc=0,out=tekst,err="",error="")),"pve1")
t("votes that cannot be read count as not safe",lambda: stem("") is False and stem("Total votes: 3\nQuorum: 2\n") and not stem("Total votes: 2\nQuorum: 2\n"))
def terug():
    aan=[]; h={"name":"pve1","off":["1","2","3"],"moved":[["4","pve2"]],"n":0,"notes":[]}
    class R(M.Roll):
        def __init__(z): z.d={"terug":True}; z.cl=NS(guests=[NS(key="1",name="m1")])
        def save(z,h=None,**k): h is not None and h.update(k)
        def log(z,x): pass
        def fresh(z,n): pass
        def guest(z,k): return NS(name="m"+k,key=k,status="running",node=NS(name="pve2"))
        def power(z,k,on):
            if k=="1": raise M.Fail("m1 start niet")
            aan.append(k)
        def move(z,g,to): aan.append("terug"+g.key)
    return fout(M,lambda: R().back(h),"m1 start niet meer") and aan==["2","3","terug4"] and h["off"]==["1"] and "m1 start niet" in h["notes"]
t("one machine that does not start does not keep the others off",terug)
def vlak():
    n=[]; h={"name":"pve1","st":"move","boot":"","asked":0,"notes":[],"off":[],"moved":[]}
    class R(M.Roll):
        def __init__(z): z.d={}
        def save(z,h=None,**k): h is not None and h.update(k)
        def log(z,x): pass
        def ready(z,h): n.append(1); len(n)>1 and (_ for _ in ()).throw(M.Fail("pve3 is niet bereikbaar"))
        def empty(z,h): pass
        def fresh(z,k): pass
        def reboot(z,h): n.append("herstart")
        def back(z,h,undo=False): n.append("terug")
    return R().one(h) is False and "herstart" not in n and "terug" in n and h["st"]=="bad"
t("just before the restart it looks once more whether it may",vlak)

# ---------- mail and patch round
class W(http.server.BaseHTTPRequestHandler):
    def log_message(z,*a): pass
    def do_GET(z): z.send_response(200); z.end_headers(); z.wfile.write(b"welkom")
    def do_POST(z): z.send_response(302); z.send_header("Location","/inlog"); z.end_headers()
w=http.server.ThreadingHTTPServer(("127.0.0.1",0),W); threading.Thread(target=w.serve_forever,daemon=True).start()
t("a redirect is not a delivered message",lambda: fout(M,lambda: M.web_send(f"http://127.0.0.1:{w.server_port}/x",b"{}",{}),"verwijst door"))
def afgebroken():
    o=M.send_once; M.send_once=lambda *a: (_ for _ in ()).throw(KeyboardInterrupt())
    try: M.send_mail("ntfy:https://x.example/a",{"cluster":"c"})
    except KeyboardInterrupt: return M.last_message()["ok"] is False
    finally: M.send_once=o
t("interrupted sending is not noted as sent",afgebroken)
def ronde():
    f=M.config_files()[0]; f.write_text("[round]\non = true\n"); M.round_kick=lambda: kick.append(1); kick=[]
    try:
        rd=M.Round(); st=M.round_state(); a=rd.current(st); b=rd.times(M.month_after(a["month"]),st); ver=time.strftime("%Y-%m-%d",time.localtime(b["begin"]+7*86400)); goed=time.strftime("%Y-%m-%d",time.localtime(b["begin"]-7*86400))
        x=fout(M,lambda: M.round_act("move",ver),"volgende patchronde") if b["begin"]+7*86400<time.time()+80*86400 else True
        return x and "verplaatst" in M.round_act("move",goed) and not kick
    finally: f.unlink()
t("round cannot be moved past the one of a month later",ronde)
def dicht():
    gemaild=[]; st={**M.round_state(),"held":"Windows stopte: stroom","waves":{"test":{"runs":["x"]}},"ok":True}; o=M.round_state,M.round_mail; M.round_state=lambda f=None:(f and f(st),st)[1]; M.round_mail=lambda *a,**k:{"head":"Alles is bijgewerkt","lead":"","bad":0}
    try: M.Round.finish(NS(r={"approve":False},send=gemaild.append),"2027-01"); return gemaild[0]["bad"]==1 and "niet afgemaakt" in gemaild[0]["head"] and "Windows stopte" in gemaild[0]["lead"]
    finally: M.round_state,M.round_mail=o
t("a stopped round does not report that everything is fine",dicht)

# ---------- queue
def rij():
    f=M.LOGDIR/"wachtrij.json"; it=lambda i,**k:{"id":i,"user":"root@pam","at":time.time(),"label":"x","spec":{"act":"check","pick":["101"]},**k}; D=object.__new__(M.Doer); D.qlock=threading.RLock()
    f.write_text(json.dumps({"boot":M.boot_mark(),"items":[it("a1",begun=True),it("b2")],"paused":"","note":"","seen":None}))
    def nee(x):
        try: D.do_queue({"do":x,"id":"a1"},"root@pam",[]); return False
        except M.Deny as e: return e.code==409 if hasattr(e,"code") else True
    a=nee("drop") and nee("first"); r=M.LOGDIR/"20990202-000000"; r.mkdir(); (r/"plan.json").write_text(json.dumps({"task":"a1"})); (r/"state.json").write_text(json.dumps({"run":r.name,"done":True,"start":1,"end":1,"jobs":[],"stop":None,"mode":"check","title":"","task":"a1"}))
    oud,D.begin=getattr(D,"begin",None),lambda *a:(_ for _ in ()).throw(AssertionError("dubbel gestart"))
    try: D.queue_step(); return a and [x["id"] for x in M.read_queue()["items"]]==["b2"]
    finally: shutil.rmtree(r); f.unlink()
t("a task that just started is never started twice",rij)

# ---------- inside the machine itself
def sh(namen,code):
    b=open(H+"/../agent.sh").read(); d=T+"/sh"; shutil.rmtree(d,ignore_errors=True); os.makedirs(d+"/bin"); f="".join(re.search(r"(?ms)^"+n+r"\(\) \{.*?^\}\n",b)[0] for n in namen); sv=re.search(r"(?m)^NOSVC=.*$",b)[0]
    p=subprocess.run(["dash","-c",f"W={d}; D={d}; R={d}; LOCKWAIT=0; log(){{ echo \"$*\"; }}; have(){{ return 0; }}; finish(){{ echo \"KLAAR $*\"; exit 1; }}\n{sv}\n{f}\n{code}"],capture_output=True,text=True,timeout=20); return p.stdout+p.stderr
def diensten():
    k="".join(f'mkdir -p $R/proc/{n}; echo "7f r-xp 0 /usr/lib/x.so (deleted)" >$R/proc/{n}/maps; echo "{cg}" >$R/proc/{n}/cgroup\n' for n,cg in((10,"0::/system.slice/nginx.service"),(11,"0::/system.slice/system-postgresql.slice/postgresql@16-main.service"),(12,"0::/system.slice/docker-abc.scope/system.slice/apache2.service"),(13,"0::/user.slice/user-0.slice/user@0.service/x.service"),(14,"0::/system.slice/web.service/libpod-payload-9")))
    return sorted(sh(["old_services"],k+"old_services").split())==["nginx.service","postgresql@16-main.service"] or sh(["old_services"],k+"old_services")
t("shielded services on an old library are seen, containers are not",diensten)
t("own command that cannot be prepared does not count as succeeded",lambda: "rc=1" in sh(["own_cmd"],"W=/bestaat/niet; own_cmd ZXhpdCAw; echo rc=$?"))
t("holding fails: do not update",lambda: "KLAAR failed kon niet vastzetten: nginx" in sh(["hold_on"],'locked_run(){ return 1; }; printf "#!/bin/sh\\n" >$R/bin/apt-mark; chmod +x $R/bin/apt-mark; PATH=$R/bin:$PATH; echo nginx >$W/hold; hold_on; echo TOCH') )
t("releasing the hold fails: the list stays for next time",lambda: "BLIJFT" in sh(["held_now","hold_off"],'printf "#!/bin/sh\\n[ \\$1 = showhold ] && echo nginx\\nexit 1\\n" >$R/bin/apt-mark; chmod +x $R/bin/apt-mark; PATH=$R/bin:$PATH; echo nginx >$D/hold.mine; hold_off; [ -s $D/hold.mine ] && echo BLIJFT'))
print(f"{sum(uit)} passed {len(uit)-sum(uit)} failed"); "-k" in sys.argv or shutil.rmtree(T,ignore_errors=True); sys.stdout.flush(); os._exit(not all(uit))
