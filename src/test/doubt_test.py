# No answer is never the same as "all is well": who is signed in, whether a start or a snapshot is done, quorum, the lock, and a partner that is off.
import os; os.environ.setdefault("PVU_LANG","nl")
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/sturdy_test.py").read(); exec(compile(c[:c.index("\n# ---------- the run itself")].replace("os.path.abspath(__file__)",repr(H+"/x")),"sturdy","exec"))
def plain(s): s.st=None; s.j={}; s.rc=0; return s
boots=lambda s,i: json.load(open(f"{s.d}/guests/{i}/state.json")).get("reboots",0)
def due(s,i): os.makedirs(f"{s.d}/guests/{i}/var/run",exist_ok=True); open(f"{s.d}/guests/{i}/var/run/reboot-required","w").close()
def d_users():
    s=cl("wie"); open(s.d+"/pve/nightshift.toml","w").write(f'notify = "ntfy:{URL}"\nreboot = "if-needed"\n'); s.g(101,"a"); due(s,101); wrap(s,pct='case "$*" in *" users") echo "Connection closed" >&2; exit 255;; esac'); s.pu("run","101")
    s.t("nobody can tell who is signed in: updated, not restarted, and it says so",s.r(101)=="ok" and not boots(s,101) and s.j["101"]["reboot"] and "niet te zien of er nog iemand werkt" in s.j["101"]["msg"])
    s.env=lambda e=s.env: (lambda x: dict(x,PATH=x["PATH"].replace(s.d+"/wrap:","")))(e()); s.g(102,"b"); due(s,102); s.pu("run","102"); s.t("nobody is signed in: simply restarted",s.r(102)=="ok" and boots(s,102)==1)
    M=mod(s); M.POLL=0.001; plain(s); follow=[]
    def ask(*said,ha=None,most="2h"):
        said=list(said); hold={}; w=NS(cfg={"wait_users":True,"wait_users_max":most},until=0,stop_reason=None,own=lambda g:{},log=lambda j,x:None,set=lambda j,**k:hold.update(k),follow=lambda j:follow.append(1))
        w.users=lambda j:M.Worker.users(w,j); say=lambda *a,**k: (lambda x: NS(out="" if x is None else f"users={x}",rc=255 if x is None else 0,error="weg"))(said.pop(0) if len(said)>1 else said[0])
        return M.Worker.in_use(w,NS(t=NS(kind="vm",ha=ha,agent=say),gone=False,idle=False,seen=0,d={})),hold.get("hold","")
    s.t("one question without an answer: whoever was there still is",ask(1,1,None,1,1,0)==(False,"") and ask(2,None,most="1s")==(True,"herstart nodig, er werken nog 2 mensen"))
    s.t("no answer at first, then nobody: restarts",ask(None,None,0)==(False,"")); s.t("never an answer: no restart",ask(None)==(True,"herstart nodig, niet te zien of er nog iemand werkt") and follow); s.t("Home Assistant has nobody signed in",ask(None,ha=1)==(False,""))
def d_start():
    slow='if [ "$1" = start ]; then (sleep %s; "$REAL" "$@") >/dev/null 2>&1 & sleep 20; exit 1; fi'; note=lambda: json.load(open(s.d+"/log/gewekt.json")) if os.path.exists(s.d+"/log/gewekt.json") else {}
    global PU
    was=PU; s=cl("traagstart"); s.g(101,"a",status="stopped"); wrap(s,pct=slow%3); PU=patched(s,'[g.tool, "start", g.key], timeout=300)\n            slow','[g.tool, "start", g.key], timeout=1)\n            slow'); s.pu("run","101","--start-stopped"); s.out+=str(note())
    s.t("starting takes longer than the limit: waits, updates and turns it off again",s.r(101)=="ok" and on(s,101)=="stopped" and "101" not in note())
    s=cl("telaat"); s.g(101,"a",status="stopped"); s.g(103,"c"); wrap(s,pct=slow%6); PU=was; PU=patched(s,'[g.tool, "start", g.key], timeout=300)\n            slow','[g.tool, "start", g.key], timeout=1)\n            slow'); x=open(PU).read(); assert x.count("self.came_on(g, 600 if")==1; open(PU,"w").write(x.replace("self.came_on(g, 600 if","self.came_on(g, 5 if"))
    s.pu("run","101","--start-stopped"); PU=was; s.out+=str(note()); s.t("still not on: failed, but it stays in the notes",s.r(101)=="failed" and "101" in note() and any("gaat misschien nog aan" in w for w in s.j["101"]["warnings"]))
    [time.sleep(.5) for _ in range(30) if on(s,101)!="running"]; s.pu("check","103"); s.out+=str(s.calls("shutdown")); s.t("came on after all: the next run turns it off",s.calls("shutdown 101") and "101" not in note())
    now=time.time(); s=cl("lang"); [s.g(i,n) for i,n in((101,"a"),(102,"b"),(103,"c"),(104,"d"))]; woken(s,_101={"at":now-900,"till":now-400,"run":"x"},_102={"at":now-900,"till":now-880,"run":"x"},_104={"at":now,"run":"x"}); os.utime(s.d+"/status/101",(now-500,)*2); os.utime(s.d+"/status/102",(now-500,)*2)
    wrap(s,pct='case "$*" in *"exec 104"*poll*) exit 255;; esac'); s.pu("check","103"); s.out+=str(note()); s.t("slow to start is still ours, turned on by someone else later is not",s.calls("shutdown 101") and not s.calls("shutdown 102")); s.t("nobody can tell whether an update goes on in there: stays on, next time again",not s.calls("shutdown 104") and list(note())==["104"])
def d_snap():
    s=cl("traagsnap"); s.g(101,"a",state={"up":["a"]}); M=mod(s); M.POLL=0.01; plain(s); C=M.Cluster(M.load_config()); g=next(x for x in C.guests if x.key=="101"); f=f"{s.d}/pve/nodes/pve1/lxc/101.conf"; base=open(f).read(); got={}
    w=NS(cluster=C,set=lambda j,**k:got.update(k)); w.snapped=lambda j,n:M.SafetyNet.snapped(w,j,n); C.pool_full=lambda g:None; g.node.api=lambda *a,**k:{"hasFeature":1}; real=g.node.run
    def put(t):       # at once, as /etc/pve does: a reader never sees half a file
        open(f+".new","w").write(t); os.replace(f+".new",f)
    def go(after,rc=124,wait=.3):
        got.clear(); open(f,"w").write(base)
        def run(a,*x,**k):
            if a[1:2]!=["snapshot"]: return real(a,*x,**k)
            head,_,rest=base.partition("\n"); open(f,"w").write(f"lock: snapshot\n{base}\n[{a[3]}]\nsnapstate: prepare\nsnaptime: 5\n"); threading.Timer(wait,lambda: after!="stuck" and put(base+(f"\n[{a[3]}]\nsnaptime: 5\n" if after=="good" else ""))).start(); return M.Result(rc,"","geen antwoord binnen 1800 seconden")
        g.node.run=run
        try: r=M.SafetyNet.snapshot(w,NS(t=g,d={},patience=0,seen=0,touched=False))
        except M.Fail as e: r=str(e)
        s.out=str((r,got)); return r
    r=go("good"); s.t("a snapshot that takes too long: waits, and it is there after all",r[0] and r[0]==got.get("snapshot") and r[1]=="")
    r=go("gone"); s.t("no snapshot in the end: failed, so on to a backup",r[0] is None and "snapshot mislukt" in r[1]); r=go("good",1,.05); s.t("a real error is one at once",r[0] is None); time.sleep(.1)
    x=time.time; t0=x(); M.time=NS(**{k:getattr(time,k) for k in dir(time) if k[0]!="_"}); M.time.time=lambda: t0+(x()-t0)*400; r=go("stuck"); s.t("still at it after a very long time: nothing is updated","nog niet klaar" in r)
    plain(s); s.c["thin"]="?"; g.node.run=lambda a,*x,**k: M.Result(5,"","weg") if a[0]=="lvs" else real(a,*x,**k); g.node.api=lambda p,*a,**k:[{"storage":n,"type":"lvmthin"} for _,n,_ in g.volumes()]; C.load_backups=lambda n:C.storages.setdefault(n.name,{}); del C.pool_full; s.out=str(C.pool_full(g)); s.t("no way to tell how full the pool is: no snapshot","niet te zien hoe vol" in s.out)
def d_members():
    s=cl("leden"); s.g(101,"a"); M=mod(s); M.POLL=0.01; plain(s); C=M.Cluster(M.load_config()); f=M.ETC_PVE/".members"; good=f.read_text(); os.makedirs(s.d+"/etc/corosync",exist_ok=True); conf=M.ETC/"corosync/corosync.conf"
    s.t("a cluster that is well",C.read_members() and C.quorate); conf.write_text("totem {}\n"); f.write_text(""); r=C.read_members(); s.out=str((r,C.quorate,sorted(C.nodes))); s.t("in a cluster, and Proxmox does not say: no quorum, the hosts are still known",not r and not C.quorate and len(C.nodes)==3)
    f.unlink(); s.t("the same without the file",not C.read_members() and not C.quorate); threading.Timer(.015,lambda:f.write_text(good)).start(); M.POLL=0.05; s.t("away for a moment: asks again",C.read_members() and C.quorate); M.POLL=0.01
    f.write_text(json.dumps({"nodename":"pve1","version":3})); s.t("no longer in a cluster, but the old file is still there",C.read_members() and C.quorate); conf.unlink()
    s.t("a single node",C.read_members() and C.quorate); f.write_text(""); r=C.read_members(); s.t("a single node whose Proxmox is being updated: not refused",not r and C.quorate); f.write_text(json.dumps({**json.loads(good),"cluster":{"name":"x","quorate":0}})); s.t("no quorum stays no quorum",C.read_members() and not C.quorate); f.write_text(good)
def d_lock():
    s=cl("nummer"); s.g(101,"a"); M=mod(s); plain(s); stat=lambda t: f"4711 (python3 (x) y) S {' '.join(['1']*18)} {t} {' '.join(['0']*30)}\n"; cmd="python3\0/usr/local/bin/nightshift\0_web\0"; boot="0b1c-22\n"
    s.t("which start, and when in it",M.born(cmd+stat(777)+boot)=="0b1c-22 777" and M.born("")=="" and M.born("x")==""); asked=[]
    def busy(own,text,rc=0): M.LOCK.mkdir(exist_ok=True); (M.LOCK/"owner").write_text(json.dumps({"node":"pve2","pid":4711,"run":"r",**own})); return bool(M.ClusterLock.busy(NS(nodes={"pve2":NS(local=False,run=lambda a:(asked.append(a),M.Result(rc,text,""))[1])})))
    was={"born":"0b1c-22 777"}; s.t("still the same run: busy",busy(was,cmd+stat(777)+boot)); s.t("another nightshift with that number after a reboot: free",not busy(was,cmd+stat(777)+"9f-1\n") and not busy(was,cmd+stat(99)+boot)); s.t("another program: free",not busy(was,"sleep\0"+stat(777)+boot))
    s.t("a lock from an older version still counts",busy({},cmd+stat(5)+boot)); s.t("no answer: busy",busy(was,"",255) and busy(was,"",124)); s.t("the process is gone: free",not busy(was,boot,1)); shutil.rmtree(M.LOCK)
    M.pid_alive=lambda p:True; M.born_here=lambda p:"0b1c-22 99"; (M.LOCK).mkdir(); (M.LOCK/"owner").write_text(json.dumps({"node":"pve1","pid":4711,"run":"r",**was})); s.t("the page sees that too",M.lock_held("pve1") is None); shutil.rmtree(M.LOCK)
def d_backups():
    s=cl("traagopslag"); s.g(101,"a"); s.g(102,"b","pve2"); M=mod(s); plain(s); C=M.Cluster(M.load_config()); go,busy,n=threading.Event(),threading.Event(),[]
    def api(me):
        def ask(path,*a,**k):
            if path.endswith("/storage"): return [{"storage":"traag" if me=="pve1" else "snel","content":"backup","active":1},{"storage":"samen","shared":1,"content":"backup","active":1}]
            n.append(path)
            if "traag" in path: busy.set(); go.wait(20)
            return [{"vmid":101,"ctime":1,"volid":path}]
        return ask
    for x in C.nodes.values(): x.api=api(x.name)
    a=threading.Thread(target=C.load_backups,args=(C.nodes["pve1"],)); a.start(); busy.wait(5); b=threading.Thread(target=C.load_backups,args=(C.nodes["pve2"],)); b.start(); b.join(5); free=not b.is_alive(); go.set(); a.join(5); b.join(5); s.out=str((n,C.backups))
    s.t("a slow storage of one host does not keep the others waiting",free); s.t("a shared storage is still read only once",sum("samen" in x for x in n)==1 and all(len(C.backups[x][101])==2 for x in("pve1","pve2")))
def d_pair():
    s=cl("paarha"); s.g(110,"dns01",state={"up":["a"]}); s.g(111,"dns02","pve2",state={"up":["a"]}); s.pu("check","all"); s.pu("check","all"); open(s.d+"/status/111","w").write("stopped"); s.pu("run","110"); s.t("the other one is off and nobody wants it on: goes on",s.r(110)=="ok")
    json.dump({**json.load(open(s.d+"/guests/110/state.json")),"up":["b"]},open(s.d+"/guests/110/state.json","w")); os.makedirs(s.d+"/pve/ha",exist_ok=True); open(s.d+"/pve/ha/resources.cfg","w").write("ct: 111\n\tstate started\n"); s.pu("run","all"); s.t("HA wants the other one on and it is off: not touched",s.r(110)=="skipped" and s.j["110"]["msg"]=="niet aangeraakt, want dns02 staat uit")
    M=mod(s); inv,rows=M.machines(M.Runs().all())[1:]; x=M.pair_trouble(rows,inv,{"110"}); s.out=str(x); s.t("and the window says so beforehand",[(p["by"],p["why"]) for p in x]==[("dns02","staat uit")])
    open(s.d+"/pve/ha/resources.cfg","w").write("ct: 111\n\tstate stopped\n"); s.pu("run","all"); s.t("HA wants it off: no reason",s.r(110)=="ok")
    g=NS(ha=None,kind="lxc",os="debian",win=False,agent=lambda *a,**k: NS(rc=0,out="port=22\nunit=\x1b[2Jnginx\x9b1m.service\nunit="+"x"*500+"\npulse=1\n")); x=M.Worker.pulse(None,g); s.out=str(x); s.t("names from inside the machine: without control characters, and not endless",x=={"port":["22"],"unit":["[2Jnginx1m.service","x"*120]})
if __name__=="__main__":
    try:
        for n in sys.argv[1:] or [x for x in dir() if x.startswith("d_")]: globals()[n]()
    finally: shutil.rmtree(T,ignore_errors=True)
    print(f"{sum(res)} passed, {len(res)-sum(res)} failed"); sys.exit(not all(res))
