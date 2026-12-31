# The engine between two steps: what changes while a run waits, a cluster file system that is away for a moment, answers that get lost, state files that are damaged.
import os; os.environ.setdefault("PVU_LANG","nl"); os.environ["PVU_POWERWAIT"]="0.02"
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/follow_test.py").read(); exec(compile(src[:src.index("\ndef f_notice")].replace("os.path.abspath(__file__)",repr(H+"/x")),"follow","exec"))
UP=lambda s,i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]
def fresh(s): s.rc=0; s.out=""; s.j={}; return s
def go(s,*a,**k): return subprocess.Popen([sys.executable,PU,*a],env=dict(s.env(),PATH=(s.d+"/wrap:" if os.path.exists(s.d+"/wrap") else "")+os.environ["PATH"],**k),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
def done(s,p): s.out=p.communicate(timeout=90)[0]; s.rc=p.returncode; return s
def wrap(s,**tools):        # puts a script of our own in front of a pretend tool
    d=s.d+"/wrap"; os.makedirs(d,exist_ok=True)
    for n,x in tools.items(): open(f"{d}/{n}","w").write(f"#!/bin/bash\nREAL={H}/pbin/{n}\n{x}\nexec \"$REAL\" \"$@\"\n"); os.chmod(f"{d}/{n}",0o755)
    old=s.env; s.env=lambda: (lambda e: dict(e,PATH=d+":"+e["PATH"]))(old())
def kill(pid,word):        # only what is really ours: a number may belong to something else by now
    assert word in subprocess.run(["ps","-wwo","args=","-p",str(pid)],capture_output=True,text=True).stdout,(pid,word); os.kill(pid,signal.SIGKILL)
class Other:
    """A run of somebody else that has the lock."""
    def __init__(o,s):
        o.d=s.d+"/pve/pve-update.lock"; o.w=subprocess.Popen([sys.executable,"-c","import time;time.sleep(90)","nightshift"]); os.makedirs(o.d); json.dump({"node":"pve1","pid":o.w.pid,"run":"x"},open(o.d+"/owner","w"))
    def end(o): o.w.kill(); o.w.wait()
def waits(s,p,sec=2.5):
    time.sleep(sec); return p.poll() is None
def c_pause():
    """A pause that begins while a schedule or a wave still waits for another run."""
    today=time.strftime("%Y-%m-%d"); rest=f'pause = "{today}.."\n'
    s=op("wachtpauze"); s.g(101,"a"); o=Other(s); p=go(s,"run","all","--plain",PVU_BY="planning"); w=waits(s,p); open(s.d+"/pve/nightshift.toml","w").write(rest); o.end(); done(s,p)
    s.t("paused while a schedule waited: nothing is done",w and s.rc==0 and UP(s,101)==["a","b"] and "Rustperiode" in s.out and not os.path.exists(o.d))
    s=op("wachthand"); s.g(101,"a"); o=Other(s); p=go(s,"run","all","--plain",PVU_PATIENT="1"); w=waits(s,p); open(s.d+"/pve/nightshift.toml","w").write(rest); o.end(); done(s,p); s.t("started by hand: goes on",w and UP(s,101)==[])
    s=cl("wachtronde"); s.g(102,"web"); M=mod(s); nu(s,M); was=open(s.d+"/pve/nightshift.toml").read(); o=Other(s); MSG.clear(); p=go(s,"_round"); w=waits(s,p,4); open(s.d+"/pve/nightshift.toml","w").write(rest+was); o.end(); done(s,p); st=M.round_state(); s.out+=str(st)+str(MSG)
    s.t("paused while a wave waited: nothing is done, and the round is not held either",w and UP(s,102)==["a","b"] and not st["held"] and not MSG)
    open(s.d+"/pve/nightshift.toml","w").write(was); tik(s); st=M.round_state(); s.out+=str(st); s.t("after the pause the round goes on by itself",UP(s,102)==[] and not st["held"])
    s=op("wachtkeuze",conf="snapshot = true\n"); s.g(101,"a"); o=Other(s); p=go(s,"run","all","--snapshot","--plain",PVU_BY="planning"); w=waits(s,p); open(s.d+"/pve/nightshift.toml","w").write("snapshot = false\n"); o.end(); done(s,p); s.t("what the schedule itself asks for stays, whatever became of the setting",w and UP(s,101)==[] and s.calls("snapshot 101"))
    s=op("wachtmount"); s.g(101,"a"); o=Other(s); p=go(s,"run","all","--plain",PVU_BY="planning"); w=waits(s,p); os.rename(s.d+"/pve",s.d+"/weg"); os.makedirs(s.d+"/pve"); time.sleep(3); w=w and p.poll() is None; os.rmdir(s.d+"/pve"); os.rename(s.d+"/weg",s.d+"/pve"); o.end(); done(s,p); s.t("/etc/pve was away while it waited: it goes on waiting",w and s.rc==0 and UP(s,101)==[])
def c_settings():
    """/etc/pve is away for a moment, for instance while Proxmox itself is updated: that is not the same as a cluster without settings."""
    today=time.strftime("%Y-%m-%d"); E=dict(PVU_BY="planning",PVU_POLL="1")
    def away(s,*a,back=1.2,**k):
        os.rename(s.d+"/pve",s.d+"/weg"); os.makedirs(s.d+"/pve"); p=go(s,*a,**{**E,**k}); time.sleep(back); os.rmdir(s.d+"/pve"); os.rename(s.d+"/weg",s.d+"/pve"); return done(s,p)
    s=op("wegpauze",conf=f'pause = "{today}.."\n'); s.g(101,"a"); away(s,"run","all","--plain"); s.t("the pause still counts",UP(s,101)==["a","b"] and "Rustperiode" in s.out)
    s=op("wegnet",conf='snapshot = true\n'); s.g(101,"a"); away(s,"run","all","--plain"); s.t("so does the snapshot beforehand",UP(s,101)==[] and s.calls("snapshot 101"))
    s=op("weglang",conf=f'pause = "{today}.."\n'); s.g(101,"a"); away(s,"run","all","--plain",back=9,PVU_POLL="0.1"); s.t("a schedule waits for it longer, nobody is there to start it again",s.rc==0 and UP(s,101)==["a","b"] and "Rustperiode" in s.out)
    s=op("weghand",conf='snapshot = true\n'); s.g(101,"a"); away(s,"run","all","--plain",back=9,PVU_POLL="0.1",PVU_BY="CLI"); s.t("by hand: nothing is done, and it says why",s.rc==2 and UP(s,101)==["a","b"] and "/pve" in s.out)
    s=op("dicht",conf='snapshot = true\n'); s.g(101,"a"); f=s.d+"/pve/nightshift.toml"; os.chmod(f,0); s.pu("run","101"); os.chmod(f,0o600); s.t("settings that cannot be read are no empty settings",s.rc==2 and UP(s,101)==["a","b"] and "nightshift.toml" in s.out)
    s=op("geen"); os.path.exists(s.d+"/pve/nightshift.toml") and os.remove(s.d+"/pve/nightshift.toml"); s.g(101,"a"); s.pu("run","101"); s.t("no settings at all: simply the defaults",s.r(101)=="ok")
    s=cl("wegronde"); M=mod(s); nu(s,M); M.POLL=.01; M.home_node=lambda *a: None; unit=M.round_units()[1]; [f.write_text("x") for f in M.round_units()]; os.rename(s.d+"/pve",s.d+"/weg"); os.makedirs(s.d+"/pve")
    try: M.round_sync(); x=""
    except M.Usage as e: x=str(e)
    s.out=x; s.t("the timer of the round is not taken away",unit.exists() and x)
    s=op("omgevallenmount",conf='snapshot = true\n'); M=mod(s); M.POLL=.01; P=M.Path; exists,raw,looks=P.exists,P.read_bytes,[]
    def dead(real):         # the service of /etc/pve was killed: its mount is still there, and up to Python 3.13 exists() raises then
        def ask(p,*a,**k):
            if str(p).startswith(s.d+"/pve") and len(looks)<9: looks.append(p); raise OSError(107,"Transport endpoint is not connected")
            return real(p,*a,**k)
        return ask
    P.exists,P.read_bytes=dead(exists),dead(raw)
    try: x=(M.pve_there(),M.load_config()["snapshot"])
    except Exception as e: x=repr(e)
    finally: P.exists,P.read_bytes=exists,raw
    s.out=str(x); s.t("nobody answers there for a moment: looks again",x==(False,True))
def c_alone():
    """A single host whose cluster file system is down: what is written now lands in the empty folder underneath, and then it cannot be mounted any more."""
    s=op("alleen"); s.g(101,"a"); os.rename(s.d+"/pve",s.d+"/weg"); os.makedirs(s.d+"/pve"); s.pu("pause"); s.out+=str(os.listdir(s.d+"/pve")); s.t("nothing is written in the empty folder",s.rc==2 and not os.listdir(s.d+"/pve"))
    M=mod(s); M.POLL=.01; C=M.members()
    try: M.ClusterLock.acquire(C); x="taken"
    except M.Usage as e: x=str(e)
    try: M.CopyLock.acquire(C)
    except M.Usage: pass
    s.out=x+str(os.listdir(s.d+"/pve")); s.t("no lock either",x!="taken" and not os.listdir(s.d+"/pve"))
def c_backup():
    """A disk that was added after the backup: Proxmox destroys the volumes of a container before it puts the backup back."""
    conf=lambda s,i: f"{s.d}/pve/nodes/pve1/lxc/{i}.conf"
    s=op("schijf"); s.g(101,"a"); wrap(s,pvesm=f'[ "$1" = extractconfig ] && {{ cat {s.d}/oud.conf; exit 0; }}'); shutil.copy(conf(s,101),s.d+"/oud.conf")
    open(conf(s,101),"a").write("mp0: local-lvm:vm-101-disk-1,mp=/data,size=100G,backup=1\n"); s.pu("rollback","101","--from-backup"); s.t("refused, and says which disk",s.rc!=0 and not s.calls("restore 101") and not s.calls("shutdown") and "mp0" in s.out)
    open(s.d+"/oud.conf","a").write("mp0: local-lvm:vm-101-disk-1,mp=/data,size=100G\n"); s.pu("rollback","101","--from-backup"); s.t("also when it was left out of that backup",s.rc!=0 and not s.calls("restore 101") and "mp0" in s.out)
    shutil.copy(conf(s,101),s.d+"/oud.conf"); s.pu("rollback","101","--from-backup"); s.t("in the backup too: simply restored",s.rc==0 and s.calls("restore 101"))
def c_lost():
    """The connection to the node drops while Proxmox puts a machine back: Proxmox goes on, and leaves the machine off."""
    st=lambda s,i: open(f"{s.d}/status/{i}").read()
    for how,late in(("meteen",0),("later",2)):
        s=op("antwoord"+how); s.g(101,"a","pve2"); s.pu("run","101","--snapshot"); wrap(s,pct=f'if [ "$1" = rollback ]; then (sleep {late}; "$REAL" "$@") >/dev/null 2>&1 & sleep .3; echo "Connection reset by peer" >&2; exit 255; fi')
        s.pu("rollback","101"); s.t(f"no answer to a rollback ({how}): it runs again and is held",s.rc==0 and st(s,101)=="running" and UP(s,101)==["a","b"] and "101" in mod(s).held())
    s=op("nietgegaan"); s.g(101,"a","pve2"); s.pu("run","101","--snapshot"); wrap(s,pct='if [ "$1" = rollback ]; then echo "Connection refused" >&2; exit 255; fi'); s.pu("rollback","101"); s.t("it never came through: failed, and still on",s.rc==1 and st(s,101)=="running" and "Connection refused" in s.out)
def c_refused():
    """Proxmox itself refuses, on this very node: also code 255. The web interface starts this command with the snapshot behind it, and that is no rollback of Proxmox."""
    s=op("weigert"); s.g(101,"a"); s.pu("run","101","--snapshot"); snap=next(g for g in mod(s).inventory()[1] if g["key"]=="101")["snaps"][-1]; wrap(s,pct='[ "$1" = rollback ] && { echo "snapshot is not the most recent one" >&2; exit 255; }',pgrep='exec /usr/bin/pgrep -a "$@"')       # on a Mac it leaves out whoever called it, unless asked
    t=time.time(); done(s,go(s,"rollback","101","--to",snap,PVU_POLL="0.005")); t=time.time()-t; s.out+=f" {t:.1f}"; s.t("it says so right away, not after an hour",s.rc==1 and "not the most recent" in s.out and t<12)       # the hour is 18 seconds here
def c_killed():
    """kill -9 between putting back and starting: the machine was on, and is off now."""
    st=lambda s,i: open(f"{s.d}/status/{i}").read()
    s=op("omgevallen",conf=f'notify = "ntfy:{URL}"\n'); s.g(101,"a",state={"up":["a"],"breaksvc":1}); s.g(102,"b"); s.g(103,"uit",status="stopped"); wrap(s,pct=f'[ "$1 $2" = "start 101" ] && [ ! -e {s.d}/ga ] && {{ echo $$ >{s.d}/hier.n; mv {s.d}/hier.n {s.d}/hier; exec sleep 30; }}')
    p=go(s,"run","101","--snapshot","--auto-rollback","--plain"); [time.sleep(.1) for _ in range(3000) if not os.path.exists(s.d+"/hier") and p.poll() is None]
    d=sorted(glob.glob(s.d+"/log/20*"))[-1]; w=json.load(open(d+"/state.json"))["pid"]; kill(w,s.d); done(s,p); open(s.d+"/ga","w").close(); s.out+=st(s,101); s.t("broken off with the machine off",st(s,101)=="stopped"); kill(int(open(s.d+"/hier").read()),"sleep 30")
    os.path.exists(s.d+"/pve/pve-update.lock") and shutil.rmtree(s.d+"/pve/pve-update.lock"); MSG.clear(); s.pu("check","102"); s.out+=str(MSG); s.t("the next run turns it on again and says so",st(s,101)=="running" and "a: weer aangezet" in str(MSG)); s.t("what somebody turned off stays off",st(s,103)=="stopped")
    MSG.clear(); zet(s,101,"stopped"); s.pu("check","102"); s.t("only once",st(s,101)=="stopped")
def c_lock():
    """Whether the other run still goes on could not be asked: that is not the same as: it is gone."""
    s=op("slot"); s.g(101,"a"); M=mod(s); M.POLL=.01; C=M.Cluster(M.load_config()); o=Other(s); d=json.load(open(o.d+"/owner")); d["node"]="pve2"; json.dump(d,open(o.d+"/owner","w")); got={}
    for rc in(127,126,-9,255,124,1): C.nodes["pve2"].run=lambda *a,rc=rc,**k: M.Result(rc,"","x"); got[rc]=bool(M.ClusterLock.busy(C))
    o.end(); s.out=str(got); s.t("only a process that is not there gives the lock free",got=={127:True,126:True,-9:True,255:True,124:True,1:False})
def c_damaged():
    """State files after the power went."""
    s=op("stukkelijst",conf=f'notify = "ntfy:{URL}"\n'); s.g(101,"a"); f=s.d+"/log/hosts-herstart.json"; open(f,"w").close(); MSG.clear(); s.pu("_hosts"); s.out+=str(MSG); s.t("the list of the host restart is damaged: somebody hears it",len(MSG)==1 and "Hosts herstarten" in str(MSG)); s.pu("_hosts"); s.t("once",len(MSG)==1)
    M=mod(s); seen=[]; real=os.fsync; os.fsync=lambda fd: (seen.append(fd),real(fd))
    try: M.hold_back(lambda d: d.update({"101":1.0})); a=len(seen); M.round_state(lambda z: z.update(paused=True)); b=len(seen)
    finally: os.fsync=real
    s.out=str((a,b)); s.t("what has to be remembered is on the disk before the old file goes",0<a<b)
def c_other():
    """Restored on a node that does not maintain the cluster: the schedules run somewhere else."""
    s=op("elders"); s.g(101,"a"); s.pu("run","101","--snapshot"); open(s.d+"/pve/nightshift.node","w").write("pve2\n"); log=s.d+"/log2"; os.makedirs(log); os.makedirs(s.d+"/sbin")
    open(s.d+"/sbin/nightshift","w").write(f'#!/bin/bash\nexport PVU_LOG={log}\nexec {sys.executable} {os.path.abspath(PU)} "$@"\n'); os.chmod(s.d+"/sbin/nightshift",0o755); old=s.env; s.env=lambda: dict(old(),PVU_SBIN=s.d+"/sbin")
    H2=lambda: json.load(open(log+"/vastgehouden.json")) if os.path.exists(log+"/vastgehouden.json") else {}
    s.pu("rollback","101"); s.out+=str(H2()); s.t("the node that maintains the cluster knows it too",s.rc==0 and "101" in H2() and "--release" in s.out); s.pu("rollback","101","--release"); s.out+=str(H2()); s.t("and releasing goes there as well",s.rc==0 and not H2())
    s.c["nodes"]["pve2"]["online"]=0; s.save(); s.members(); s.pu("run","101","--snapshot"); s.pu("rollback","101"); s.t("that node is off: it says so instead of promising",s.rc==0 and "Let op" in s.out and "slaat" not in s.out)
def c_older():
    """A run that waited, and Nightshift was updated meanwhile: its plan does not know the new settings."""
    s=op("ouder"); s.g(101,"a"); s.pu("run","101"); M=mod(s); d=sorted(glob.glob(s.d+"/log/20*"))[-1]; p=json.load(open(d+"/plan.json")); p["cfg"].pop("fstrim"); json.dump(p,open(d+"/plan.json","w"))
    s.t("a setting that is not in the plan has its usual value",M.Worker(d).cfg.get("fstrim")==M.DEFAULTS["fstrim"])
def c_untested():
    """A test group of which nobody was updated says nothing, so the rest does not simply go on."""
    s=cl("proefuit"); s.g(101,"test1",tags="canary",status="stopped"); s.g(102,"web"); M=mod(s); nu(s,M,hosts=False); MSG.clear(); tik(s); st=M.round_state(); s.out+=str(st)+str(MSG)
    s.t("the whole test group was off: the rest waits, with one message",UP(s,102)==["a","b"] and st["waves"]["test"]["state"]=="bad" and "deed niet mee: staat uit" in st["held"] and len(MSG)==1 and "deed niet mee" in MSG[0]); s.pu("round","go"); tik(s); s.t("somebody lets it go on",UP(s,102)==[])
    s=cl("proefdeel"); s.g(101,"test1",tags="canary"); s.g(103,"test2",tags="canary",status="stopped"); s.g(102,"web"); M=mod(s); nu(s,M,hosts=False); tik(s); s.t("one of two took part: it goes on",UP(s,102)==[] and not M.round_state()["held"])
    s=cl("proeflaat"); s.g(101,"test1",tags="canary"); s.g(102,"web"); M=mod(s); mon=nu(s,M,hosts=False); s.pu("run","101"); d=sorted(glob.glob(s.d+"/log/20*"))[-1]; z=json.load(open(d+"/state.json")); p=json.load(open(d+"/plan.json")); p["round"]=mon+":test"; json.dump(p,open(d+"/plan.json","w"))
    z["stop"]="eindtijd 06:00 bereikt"; z["jobs"][0].update(result="skipped",msg="run gestopt: eindtijd 06:00 bereikt",updated=0); json.dump(z,open(d+"/state.json","w")); json.dump({"up":["a"]},open(s.d+"/guests/101/state.json","w")); M.round_state(lambda q:q["waves"].update(test={"state":"busy","start":time.time()-60,"since":time.time()-60,"tag":mon+":test"})); tik(s)
    r=[x["round"].split(":")[1] for x in rr(s)]; s.out+=str(r); s.t("the evening was over before anybody had a turn: the test group still goes first",r==["test","test","normal"] and UP(s,101)==[] and UP(s,102)==[])
    s=cl("proefweg"); s.g(101,"test1",tags="canary",state={"up":["a"],"upfail":9}); s.g(102,"web"); s.g(103,"nieuw"); M=mod(s); nu(s,M,hosts=False); tik(s); a=M.round_state()["held"]
    for i,(old,new) in {101:("tags: canary\n",""),103:("hostname: nieuw\n","hostname: nieuw\ntags: canary\n")}.items():
        c=f"{s.d}/pve/nodes/pve1/lxc/{i}.conf"; x=open(c).read(); assert old in x, x; open(c,"w").write(x.replace(old,new))
    for d in glob.glob(s.d+"/log/20*-*"): os.utime(d,(time.time()-3600,)*2)       # that was a while ago
    s.pu("round","again"); tik(s); st=M.round_state(); s.out+=a+str(st); s.t("the tag went to another machine and the test runs again: nobody was in it, so the rest waits",bool(a) and UP(s,102)==["a","b"] and "deed niet mee: er is niemand bijgewerkt" in st["held"])
def c_cut():
    """The process is killed halfway an update: what was seen before that is no longer true."""
    s=op("halverwege"); s.g(101,"a",state={"up":[]}); s.g(102,"b",state={"up":[]}); s.pu("check","all"); time.sleep(1.1); M=mod(s); json.dump({"up":["x"],"slow":3},open(s.d+"/guests/101/state.json","w")); p=go(s,"run","101","--plain")
    for _ in range(600):
        L=[f for f in sorted(glob.glob(s.d+"/log/20*/state.json"))[1:]]; z=json.load(open(L[-1])) if L else {"jobs":[]}
        if any(j["phase"]=="updaten" for j in z["jobs"]): break
        time.sleep(.05)
    a=rij(M,101); kill(z["pid"],s.d); done(s,p); time.sleep(.3); r=rij(M,101); s.out=str((a["s"],r)); s.t("while it goes on nothing changes, after that it needs a look",a["s"]=="ok" and r["s"]=="bad" and "afgebroken bij 'updaten'" in r["why"] and rij(M,102)["s"]=="ok")
    cmk=M.cmk_output(M.load_config(),M.Runs().all()); s.out=cmk; s.t("Checkmk hears it",'2 "Updates" - mislukt: afgebroken bij' in cmk); m=next(m for m in M.link_report(M.Runs().all(),"view")["machines"] if m["id"]=="101"); s.out=str(m); s.t("so does the central overview",m["state"]=="attention" and "afgebroken" in m["reason"])
    shutil.rmtree(s.d+"/pve/pve-update.lock",ignore_errors=True); time.sleep(3); s.pu("check","101"); s.t("a new look clears it",rij(M,101)["s"]=="ok")
def c_half():
    """A source of updates that cannot be read: nothing found is not the same as nothing there."""
    s=op("halfgezien"); s.g(101,"web",state={"up":[]}); L=s.d+"/guests/101/etc/apt/sources.list"; good="deb http://deb.debian.org/debian trixie main\n"; open(L,"w").write(good); s.pu("check","all"); M=mod(s); r=rij(M,101); was=r["cur"]; s.t("all is well: up to date",r["s"]=="ok" and was); time.sleep(1.1)
    open(L,"w").write(good+"deb http://stuk.example/debian-security trixie-security main\n"); s.pu("check","all"); r=rij(M,101); s.out+=str(r); s.t("not called up to date, and why",r["s"]=="bad" and r["t"]==M.HALF_SEEN and r["why"].startswith("repo bestaat niet")); s.t("the day it was last completely up to date stays",r["cur"]==was)
    cmk=M.cmk_output(M.load_config(),M.Runs().all()); s.out=cmk; s.t("Checkmk warns",'1 "Updates" - niet zeker of alles bij is: repo bestaat niet' in cmk); m=next(m for m in M.link_report(M.Runs().all(),"view")["machines"] if m["id"]=="101"); s.out=str(m); s.t("so does the central overview",m["state"]=="attention" and "repo" in m["reason"])
def c_round():
    """The state of the round cannot be read: whether it was paused or skipped is not known any more."""
    for name,text in(("leeg",""),("lijst","[]")):
        s=cl("ronde"+name); s.g(102,"web"); M=mod(s); nu(s,M,hosts=False); M.round_state(lambda z:z.update(paused=True)); was=json.load(open(s.d+"/log/ronde.json")); open(s.d+"/log/ronde.json","w").write(text); MSG.clear(); tik(s); tik(s); s.out+=str(MSG)
        s.t(f"damaged ({name}): it stays paused, and says so once",s.rc==0 and UP(s,102)==["a","b"] and M.round_view()["state"]=="paused" and len(MSG)==1 and "op pauze" in MSG[0])
    json.dump(was,open(s.d+"/log/ronde.json","w")); s.pu("round","resume"); tik(s); s.t("and goes on when somebody says so",UP(s,102)==[])
    s=cl("rondevol"); s.g(102,"web"); M=mod(s); nu(s,M,hosts=False); MSG.clear(); p=subprocess.run(["bash","-c",'ulimit -f 0; exec "$0" "$@"',sys.executable,PU,"_round"],env=dict(s.env(),PATH=os.environ["PATH"],INVOCATION_ID="1"),stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=90)
    s.out=p.stdout+p.stderr+str(MSG); s.t("nothing can be written: the round does not stay away in silence",p.returncode==1 and UP(s,102)==["a","b"] and len(MSG)==1 and "De patchronde kon niet verder" in MSG[0]); tik(s); s.t("with room again it simply goes on",UP(s,102)==[])
def c_seen():
    """The state of the round was lost, and somebody already let it go on from the screen, before the round itself had looked."""
    s=cl("rondegezien"); s.g(102,"web"); M=mod(s); M.round_kick=lambda: None; nu(s,M,hosts=False); was=json.load(open(s.d+"/log/ronde.json")); open(s.d+"/log/ronde.json","w").write(""); M.round_act("resume"); M.round_state(lambda z: z.update({k:was[k] for k in("month","moved")})); MSG.clear(); tik(s); s.out+=str(MSG)
    s.t("resumed before it was told: it simply goes on, and does not say that it is paused",UP(s,102)==[] and not any("op pauze" in x for x in MSG))
def c_number():
    """Proxmox gives the number of a removed machine to the next one: what was known is about the old one."""
    s=op("nummer"); net=lambda x: f"net0: name=eth0,bridge=vmbr0,hwaddr=BC:24:11:00:00:{x},type=veth\n"; s.g(101,"web",state={"up":[]},extra=net("01")); s.g(102,"db",state={"up":[]}); s.pu("check","all"); M,D,F=start(s); r=rij(M,101); s.t("known",r["s"]=="ok" and rij(M,102)["s"]=="ok")
    f=s.d+"/pve/nodes/pve1/lxc/101.conf"; was=open(f).read(); time.sleep(.01); open(f,"w").write(was.replace("hostname: web","hostname: web2")); s.t("another name is still the same machine",rij(M,101)["s"]=="ok")
    open(f,"w").write(was.replace("BC:24:11:00:00:01","BC:24:11:00:00:02")); r=rij(M,101); s.out=str(r); s.t("another machine: not up to date, but not looked at yet",r["s"]=="new" and r["backup"] is None and rij(M,102)["s"]=="ok"); F.step(); s.out=str(D.log); s.t("and it is checked by itself",D.log and D.log[-1][0]==["_look","101"] and rij(M,101)["s"]=="ok")
    d=sorted(glob.glob(s.d+"/log/20*"))[-1]; z=json.load(open(d+"/state.json")); [j.pop("marks") for j in z["jobs"]]; json.dump(z,open(d+"/state.json","w")); s.t("a run of an older version still counts",rij(M,101)["s"]=="ok")
def c_remove():
    """Nightshift goes: nobody tidies up its snapshots after that."""
    s=op("weghalen"); s.g(101,"a"); s.g(102,"b"); s.pu("run","101","--snapshot"); s.pu("uninstall"); s.t("it names the snapshots that stay",s.rc==0 and re.search(r"Blijven staan: snapshots.*\n  a: pveupd-\d{8}-\d{6}\n",s.out) and "  b:" not in s.out)
if __name__=="__main__":
    try:
        for n in sys.argv[1:] or [x for x in dir() if x.startswith("c_")]: globals()[n]()
    finally: shutil.rmtree(T,ignore_errors=True)
    print(f"{sum(res)} passed, {len(res)-sum(res)} failed"); sys.exit(not all(res))
