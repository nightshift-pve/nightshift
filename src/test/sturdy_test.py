# One test per fault found in the 5.36 review, on a bad day: power cuts, full disks, slow storage, odd answers. Each check failed before its repair.
import os; os.environ.setdefault("PVU_LANG","nl")
import signal,stat,types
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/round_test.py").read(); exec(compile(c[:c.index("\ndef r_dates")].replace("os.path.abspath(__file__)",repr(H+"/round_test.py")),"round","exec")); sys.dont_write_bytecode=True
NS=types.SimpleNamespace; on=lambda s,i: open(f"{s.d}/status/{i}").read()
def wrap(s,**tools):        # puts a script of our own in front of a pretend tool
    d=s.d+"/wrap"; os.makedirs(d,exist_ok=True)
    for n,x in tools.items(): open(f"{d}/{n}","w").write(f"#!/bin/bash\nREAL={H}/pbin/{n}\n{x}\nexec \"$REAL\" \"$@\"\n"); os.chmod(f"{d}/{n}",0o755)
    old=s.env; s.env=lambda: (lambda e: dict(e,PATH=d+":"+e["PATH"]))(old())
def patched(s,old,new):     # nightshift with something in it that goes wrong
    x=open(PU).read(); assert x.count(old)==1,(x.count(old),old); p=s.d+"/patched"; open(p,"w").write(x.replace(old,new)); os.chmod(p,0o755); return p
def woken(s,**d): json.dump({k[1:]:v for k,v in d.items()},open(s.d+"/log/gewekt.json","w"))

# ---------- the run itself
def u_error():
    global PU
    s=cl("fout"); s.g(101,"a",tags="canary"); s.g(102,"b"); own=PU; PU=patched(s,"    def back_to_sleep(self):\n","    def back_to_sleep(self):\n        raise RuntimeError('boem')\n")
    try: s.pu("run","all")
    finally: PU=own
    s.t("internal error: not a good run",s.rc==1 and "interne fout: boem" in str(s.st["stop"]) and all(j["result"] in("failed","skipped") for j in s.j.values()) and s.st["done"]); s.t("internal error: the lock is gone",not os.path.exists(s.d+"/pve/pve-update.lock")); s.t("internal error: the message says so",any("boem" in x for x in MSG))
    s=cl("lijst"); s.g(101,"a",tags="canary"); s.g(102,"b"); open(s.d+"/log/testgroep.json","w").write("[]"); s.pu("run","all"); s.t("notes with nonsense in them do not stop the run",s.rc==0 and s.r(101)=="ok" and "wacht op de testgroep" in s.j["102"]["msg"])
def u_force():
    s=cl("kracht"); s.g(101,"a"); M=mod(s); M.RUNDIR.mkdir(exist_ok=True); c=M.Cluster(M.load_config()); live=subprocess.Popen([sys.executable,"-c","import time; time.sleep(30) # nightshift"]); time.sleep(.3)
    d=M.LOGDIR/"20260101-000000"; d.mkdir(); (d/"plan.json").write_text("{}"); os.makedirs(s.d+"/pve/pve-update.lock"); json.dump({"node":"pve1","pid":live.pid,"run":"NEW"},open(s.d+"/pve/pve-update.lock/owner","w"))
    try: M.force_stop(c,{"node":"pve1","pid":1,"run":"20260101-000000"},d); s.out="nothing raised"
    except M.Usage as e: s.out=str(e)
    s.t("stop --force leaves a newer run alone",os.path.exists(s.d+"/pve/pve-update.lock/owner") and live.poll() is None and "al klaar" in s.out); live.kill(); live.wait()
    M.ClusterLock.release("other"); s.t("only its own lock goes",os.path.exists(s.d+"/pve/pve-update.lock/owner")); M.ClusterLock.release("NEW"); s.t("its own lock does go",not os.path.exists(s.d+"/pve/pve-update.lock"))
def u_hangup():
    s=cl("dicht"); s.g(101,"a",backup=1); wrap(s,pct='if [ "$1" = restore ]; then sleep 1.5; touch "$PVU_FAKE/restored"; exit 0; fi')
    p=subprocess.Popen([sys.executable,PU,"rollback","101","--from-backup"],env=s.env(),start_new_session=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    for _ in range(200):
        if s.calls("shutdown 101"): break
        time.sleep(.05)
    time.sleep(.5); os.killpg(p.pid,signal.SIGHUP); s.out=p.communicate()[0]; s.rc=p.returncode; s.t("terminal closed while restoring: carries on and turns it on again",s.rc==0 and os.path.exists(s.d+"/restored") and on(s,101)=="running" and not os.path.exists(s.d+"/pve/pve-update.lock"))
def u_start():
    s=cl("start"); s.g(101,"a",status="stopped"); wrap(s,pct='if [ "$1" = start ]; then "$REAL" "$@"; echo "Connection closed" >&2; exit 255; fi'); s.pu("run","101","--start-stopped"); s.t("no answer while starting, but it is on: goes on and turns it off again",s.r(101)=="ok" and on(s,101)=="stopped")
    s=cl("start2"); s.g(101,"a",status="stopped"); wrap(s,pct='if [ "$1" = start ]; then echo "no space" >&2; exit 1; fi'); s.pu("run","101","--start-stopped"); s.t("really does not start: failed, with the reason",s.r(101)=="failed" and "starten mislukt" in s.j["101"]["msg"])
    global PU
    s=cl("slot"); s.g(101,"a"); was=PU; PU=patched(s,"            ClusterLock.release(self.run)\n","            print('LOCK done='+str((read_state(self.dir) or {}).get('done')),flush=True); ClusterLock.release(self.run)\n")
    x=open(PU).read(); y="            text = json.dumps(self.state())\n"; assert x.count(y)==1; open(PU,"w").write(x.replace(y,"            time.sleep(0.7)\n"+y)); s.pu("check","all"); PU=was
    log="".join(open(q).read() for q in glob.glob(s.d+"/log/20*/worker.log")); s.t("a run is only called finished once its lock is back, so the next one can start",s.r(101)=="ok" and "LOCK done=False" in log)
def u_slow():
    s=cl("traag"); open(s.d+"/pve/nightshift.toml","w").write('stall = "2s"\n'); [s.g(100+i,f"n{i}") for i in range(1,4)]
    for n in s.c["nodes"]: s.c["storages"][n]+=[{"storage":x,"type":"nfs","shared":1,"active":1,"content":"backup","avail":9e12} for x in("nas","nas2")]
    s.save(); wrap(s,pvesh='case "$*" in *content*backup*) sleep 1.8;; esac'); s.pu("check","all"); s.t("slow backup storage is not a hanging machine",all(j["result"]!="failed" for j in s.j.values()))
    s=cl("herkomst"); s.g(101,"a"); s.g(102,"b"); s.pu("check","all"); one=len(s.calls("extractconfig")); s.pu("check","all"); two=len(s.calls("extractconfig")); s.t(f"whose a backup is, is looked up only once ({one}, {two})",one==two and s.r(101)=="ok" and one>0)
def u_sleep():
    now=time.time(); s=cl("wek"); [s.g(i,n) for i,n in((101,"a"),(102,"b"),(103,"c"))]; woken(s,_101={"at":now,"run":"x"},_102={"at":now,"run":"x"}); open(s.d+"/status/101","w").write(""); s.pu("check","103"); s.out+=str(s.calls("shutdown")); s.t("one that does not answer does not keep the others on",s.calls("shutdown 102"))
    s=cl("wekwin",osid={"301":"mswindows"}); s.g(301,"w","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1"]]}}); s.g(103,"c"); woken(s,_301={"at":now,"run":"x"}); s.pu("check","103"); s.out+="".join(s.calls("301")); s.t("Windows is asked in its own language whether it is busy",not any("agent.sh" in x for x in s.calls("301")))
    s=cl("vast"); open(s.d+"/pve/nightshift.toml","w").write('check_stopped = true\nstall = "2s"\n'); s.g(101,"a",status="stopped"); wrap(s,pct="case \"$*\" in *' probe') sleep 6;; esac"); s.pu("check","101"); time.sleep(3); f=s.d+"/log/gewekt.json"; s.t("one that hangs stays in the notes, so a next run turns it off",on(s,101)=="stopped" or os.path.exists(f) and "101" in open(f).read())
def u_screen():
    s=cl("teken",osid={"201":"vyos"}); s.g(201,"v","pve2","vm"); wrap(s,qm="if [[ \"$*\" == *get-osinfo* ]]; then printf '%s' '{\"id\":\"vyos\",\"pretty-name\":\"\\u001b]0;boo\\u0007\\u001b[2Jx\"}'; exit 0; fi"); s.pu("check","201"); s.t("a machine cannot steer the terminal","\x1b[2J" not in s.out and "\x1b]0" not in s.out and s.j["201"])
def u_view():
    s=cl("kijk"); s.g(101,"a"); M=mod(s); d=M.LOGDIR/"20260101-000000"; d.mkdir(); live=subprocess.Popen(["sleep","2"]); off=[0]; import contextlib,io
    class Clock:
        def __getattr__(z,k): return getattr(time,k)
        def time(z): off[0]+=30; return time.time()+off[0]
        def sleep(z,n): time.sleep(.01); live.poll()
    M.time=Clock(); t0=time.time()
    with contextlib.redirect_stderr(io.StringIO()): r=M.view(d,True,live.pid)
    s.out=f"{r} {time.time()-t0}"; s.t("a run that lives is not given up on",r==1 and time.time()-t0>1.5)
def u_small():
    s=cl("klein"); s.g(101,"a"); M=mod(s); f=M.LOGDIR/"x.json"; import threading as T_
    bad=[]
    def much(i):
        try: [M.write_atomic(f,json.dumps([i]*999)) for _ in range(60)]
        except Exception as e: bad.append(repr(e))
    L=[T_.Thread(target=much,args=(i,)) for i in range(6)]; [x.start() for x in L]; [x.join() for x in L]; s.out=str(bad); s.t("writing at the same time never gets in each other's way",not bad and len(set(json.load(open(f))))==1 and not list(M.LOGDIR.glob("x.json*tmp")))
    os.makedirs(s.d+"/log/dir.json")
    try: M.write_atomic(M.LOGDIR/"dir.json","x"); s.out="no error"
    except OSError: pass
    s.t("a write that fails leaves nothing behind",not list(M.LOGDIR.glob("dir.json*tmp")))
    keep=sys.modules.get("tomllib"); sys.modules["tomllib"]=None; got=[]
    for x in("a = '''x'''\n",'a = """x"""\n'):
        try: got.append(M.toml(x))
        except ValueError: got.append("no")
    sys.modules.pop("tomllib") if keep is None else sys.modules.update(tomllib=keep); s.out=str(got); s.t("own reader: what it does not know it does not guess",all(x in("no",{"a":"x"}) for x in got))
    d=M.LOGDIR/"20200101-000000"; d.mkdir(); os.utime(d,(1,1)); real=M.Path.stat
    def gone(p,**k):
        if p==d: raise FileNotFoundError(str(p))
        return real(p,**k)
    M.Path.stat=gone
    try: M.prune_logs(60); s.t("cleaning up twice at the same time",True)
    except OSError as e: s.out=repr(e); s.t("cleaning up twice at the same time",False)
    finally: M.Path.stat=real
    json.dump({"999":{"t":1,"win":False,"p":[["x","x",True]]}},open(s.d+"/log/software.json","w")); s.pu("check","101"); s.t("machines that are gone no longer count for the software","999" not in json.load(open(s.d+"/log/software.json")) and "101" in json.load(open(s.d+"/log/software.json")))

# ---------- the script inside the machine
def agent():
    src=open(H+"/agent_test.py").read(); A={"__name__":"agent","__file__":H+"/x"}; exec(compile(src[:src.index("print(\"enterprise-repo\")")].replace("os.path.abspath(__file__)",repr(H+"/x")).replace('"/roots"','"/roots-sturdy"'),"agent","exec"),A); return NS(**{k:v for k,v in A.items() if not k.startswith("__")})
def broken(A,name,old,new):       # the script, killed at one spot
    x=open(H+"/../agent.sh").read(); assert x.count(old)==1,(x.count(old),old); p=f"{A.T}/{name}/agent.sh"; os.makedirs(os.path.dirname(p),exist_ok=True); open(p,"w").write(x.replace(old,new)); return p
def ago(A,r,mode,*args,script=None,path=""):
    env=dict(os.environ,PVU_ROOT=r,PVU_PATH=path+H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin",PVU_LOCKWAIT="0",PVU_SETTLE="0"); script=script or H+"/../agent.sh"
    p=subprocess.run(["dash",script,"start",mode,*args],env=env,capture_output=True,text=True)
    if p.returncode: return {"start":p.stdout.strip(),"warn":[],"result":"","log":""}
    d={}
    for _ in range(200):
        d={"warn":[],"result":"","log":""}
        for l in subprocess.run(["dash",script,"poll","0"],env=env,capture_output=True,text=True).stdout.splitlines():
            k,_,v=l.partition("="); d["warn"].append(v) if k=="warn" else d.__setitem__(k,v)
        if d.get("state") in("done","dead"): break
        time.sleep(.1)
    return d
def tool(A,name,**tools):
    p=f"{A.T}/{name}-bin"; os.makedirs(p,exist_ok=True)
    for k,x in tools.items(): open(f"{p}/{k}","w").write("#!/bin/sh\n"+x); os.chmod(f"{p}/{k}",0o755)
    return p+":"
def u_agent():
    A=agent(); s=NS(n="agent",rc=0,out="",j={}); t=lambda n,ok,d=None: (setattr(s,"out",str(d)),Cl.t(s,n,ok)); D=A.D; b64=lambda x: __import__("base64").b64encode(x.encode()).decode()
    r=A.mk("ent",{"up":["pve-manager"]},[(D+"pve-enterprise.sources",A.E9)] if hasattr(A,"E9") else [(D+"pve-enterprise.sources","Types: deb\nURIs: https://enterprise.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-enterprise\n")])
    x=broken(A,"k1",'    disable_repo "$file" "$fmt" "$path"\n','    disable_repo "$file" "$fmt" "$path"\n    kill -9 $$\n'); ago(A,r,"update","role=host",script=x); ago(A,r,"update","role=host"); t("power cut while changing the repo: the new one is there",any("no-subscription" in open(f"{r}/{D}{f}").read() for f in os.listdir(r+"/"+D)),os.listdir(r+"/"+D))
    F=[("etc/os-release",'ID=debian\nVERSION_ID="12"\nVERSION_CODENAME=bookworm\n'),("etc/apt/sources.list","deb http://deb.debian.org/debian bookworm main\n")]
    def up(n,*more):
        r=A.mk(n,{"up":["a"],"pkgs":["bash","nginx"],"next":{"to":"trixie","up":["bash","nginx"]}},[*F,*more]); os.makedirs(r+"/usr/lib/apt"); open(r+"/usr/lib/apt/apt-helper","w").write("#!/bin/sh\nexit 0\n"); os.chmod(r+"/usr/lib/apt/apt-helper",0o755); return r
    r=up("up"); x=broken(A,"k2",'  up_sources "$R/etc/apt" || finish failed "$UPWHY"\n','  up_sources "$R/etc/apt" || finish failed "$UPWHY"\n  kill -9 $$\n'); ago(A,r,"upgrade",script=x); mid=open(r+"/etc/apt/sources.list").read(); d=ago(A,r,"update"); t("power cut before the major upgrade: the old sources come back, no upgrade at night","trixie" in mid and "bookworm" in open(r+"/etc/apt/sources.list").read() and "bookworm" in open(r+"/etc/os-release").read() and d["result"] in("ok","uptodate"),d)
    P=tool(A,"cr",**{"dpkg-query":f'case "$*" in *systemd-cryptsetup*) exit 1;; esac\nexec {H}/gbin/dpkg-query "$@"\n'}); r=up("crypt",("etc/crypttab","data /dev/sdb1 none luks\n")); x=broken(A,"k4",'  sim full-upgrade\n  if [ "$INST" -gt 0 ] && up_guard; then up_run','  kill -9 $$\n  sim full-upgrade\n  if [ "$INST" -gt 0 ] && up_guard; then up_run'); ago(A,r,"upgrade",script=x,path=P); d=ago(A,r,"update",path=P); t("broken off near the end of a major upgrade: an encrypted disk still opens","install systemd-cryptsetup" in open(r+"/calls").read() and not os.path.exists(r+"/var/lib/pve-update/upgrade.open"),d)
    r=A.mk("post",{"up":["a"]}); x=broken(A,"k3",'    phase "updaten"\n    changed\n    if ! apt_run','    phase "updaten"\n    changed\n    kill -9 $$\n    if ! apt_run'); arg=["pre="+b64(f"echo on >{r}/maint"),"post="+b64(f"echo off >{r}/maint")]; ago(A,r,"update",*arg,script=x); mid=open(r+"/maint").read(); d=ago(A,r,"check"); t("power cut after your own command: the one for afterwards still runs, once",mid=="on\n" and open(r+"/maint").read()=="off\n" and not os.path.exists(r+"/var/lib/pve-update/post.due"),d)
    r=A.mk("geheim",{"up":["a"]}); word=b64("echo geheim-in-ps; sleep 2"); env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin",PVU_LOCKWAIT="0",PVU_SETTLE="0"); subprocess.run(["dash",H+"/../agent.sh","start","update","pre="+word],env=env,stdout=subprocess.DEVNULL); time.sleep(.7); ps=subprocess.run(["ps","-Awwo","args"],capture_output=True,text=True).stdout; f=r+"/var/lib/pve-update/work"; t("your own command is not in the list of processes",word not in ps and stat.S_IMODE(os.stat(f).st_mode)==0o700,ps[-300:])
    for _ in range(80):
        d=dict(x.partition("=")[::2] for x in subprocess.run(["dash",H+"/../agent.sh","poll","0"],env=env,capture_output=True,text=True).stdout.splitlines())
        if d.get("state")=="done": break
        time.sleep(.1)
    t("your own command did run","geheim-in-ps" in __import__("base64").b64decode(d["log"]).decode() and d["result"]=="ok",d)
    r=A.mk("fifo",{"up":["a"]}); os.makedirs(r+"/home/jan"); os.mkfifo(r+"/home/jan/pyvenv.cfg"); os.makedirs(r+"/home/jan/.octoprint/logs"); os.mkfifo(r+"/home/jan/.octoprint/logs/octoprint.log"); d=ago(A,r,"update"); t("a pipe in someone's home does not hold up the update",d["result"]=="ok",d)
    P=tool(A,"snap",snap='case "$1 $2" in "list "*) exit 0;; "refresh --list") [ -e $PVU_ROOT/dead ] && exit 1; printf "Name Version\\nlxd 1\\nfirefox 2\\n";; *) touch $PVU_ROOT/dead; exit 1;; esac\n'); r=A.mk("snap",{}); d=ago(A,r,"update","extras=snap",path=P); t("snap that failed is not counted as updated","2 snap" not in d.get("msg","") and d["warn"],d)
    P=tool(A,"fp",flatpak='case "$1" in remote-ls) [ -e $PVU_ROOT/dead ] && exit 1; echo org.gimp.GIMP;; update) touch $PVU_ROOT/dead; exit 1;; esac\n'); r=A.mk("fp",{}); os.makedirs(r+"/var/lib/flatpak/app"); d=ago(A,r,"update","extras=flatpak",path=P); t("flatpak that failed is not counted as updated","1 flatpak" not in d.get("msg","") and d["warn"],d)
    if not os.path.exists("/proc/self"):      # as on FreeBSD
        r=A.mk("nummer",{"up":["a"]}); ago(A,r,"check"); p=subprocess.Popen(["sleep","30"]); open(r+"/var/lib/pve-update/work/pid","w").write(str(p.pid)); d=ago(A,r,"check"); t("a process number of somebody else is not us",d["result"]=="ok",d); p.kill(); p.wait()
    a,b=("sha256:"+x*64 for x in "ab"); r=A.mk("dk",{"docker":{"c":[dict(id="app1",name="app",img="app:latest",iid=a,proj="web",svc="app",wd=f"{A.T}/dk/stack",files=f"{A.T}/dk/stack/compose.yml")],"reg":{"app:latest":b},"stuk":[b]}}); os.makedirs(r+"/stack"); open(r+"/stack/compose.yml","w").close(); ago(A,r,"update","extras=docker"); d=ago(A,r,"check","extras=docker"); t("a Docker version that did not start no longer counts as new",d.get("extra","0")=="0",d)
    r=A.mk("oud",{"docker":{"c":[dict(id="app1",name="app",img="app:latest",iid=a,naamloos=1)],"reg":{"app:latest":a}}}); d=ago(A,r,"check","extras=docker","prune=1"); t("an image without a name that a container still uses is not waste",d["result"]=="ok" and d.get("prune","0")=="0",d)
    r=A.mk("oud2",{"docker":{"c":[dict(id="app1",name="app",img="app:latest",iid=a,naamloos=1)],"reg":{"app:latest":a},"los":2}}); d=ago(A,r,"check","extras=docker","prune=1"); t("the ones nobody uses do count",d.get("prune")=="2",d)
    shutil.rmtree(A.T,ignore_errors=True)

# ---------- the page, the messages and looking for a new version
def u_web():
    s=cl("pagina"); s.g(101,"a"); M=mod(s); f=s.d+"/pve/nightshift.toml"; BAD='notify = "ntfys:https://user:GEHEIM@ntfy.invalid/x"\n[external]\nvps = "root@GEHEIM -oProxy"\n'
    D=M.Doer.__new__(M.Doer); open(f,"w").write(BAD); err=[]
    for w in(M.load_config,lambda: M.load_config({})):
        try: w()
        except M.Usage as e: err.append(type(e).__name__)
    s.out=str(err); s.t("wrong settings are recognised as such",err==["BadConfig"]*2)
    G=M.Gate(); G.op_boem=lambda q,z,role: M.load_config(); src=open(PU).read(); s.t("everywhere the page answers, the address stays out",src.count("except BadConfig:")>=5)
    s.pu("check","101"); s.t("on the command line you do see what is wrong",s.rc==2 and "GEHEIM" in s.out); s.toml("")
    def cmk(**k):
        try: M.cmk_check(k); return True
        except M.Usage: return False
    s.t("Checkmk: names of a normal length",cmk(name="x"*200) and not cmk(name="x"*201) and not cmk(names={"101":"y"*201}))
    L=M.Words("en") if hasattr(M,"Words") else None
    W=[x for x in vars(M).values() if isinstance(x,type) and hasattr(x,"some")]; s.out=str(W)
    if W:
        T_=W[0]("en") if W[0].__init__.__code__.co_argcount==2 else None
        if T_:
            stop=[]; miss=[]
            def clear():
                while not stop: T_.known.clear(); T_.lines.clear()
            th=threading.Thread(target=clear); th.start()
            try: [T_(f"{i} machines klaar\nniets te doen") for i in range(9000)]
            except KeyError as e: miss.append(repr(e))
            stop.append(1); th.join(); s.out=str(miss); s.t("translating while another empties the memory",not miss)
    page=re.sub(r"\s+"," ",open(H+"/../web/app.js").read()); s.t("reading along survives a moment without an answer","++n>5" in page)
def u_mail():
    s=cl("bericht"); s.g(101,"a"); M=mod(s); h=M.hook_body if hasattr(M,"hook_body") else None
    d=M.hook_body("https://discord.com/api/webhooks/1/x","kop","@everyone hallo",{},None); s.out=str(d); s.t("Discord: nobody gets called",d["allowed_mentions"]=={"parse":[]})
    d=M.hook_body("https://hooks.slack.com/services/x","kop","<!channel> & <http://x|y>",{},None); s.out=str(d); s.t("Slack: a text cannot call everybody or hide a link","<" not in d["text"] and "&lt;!channel&gt;" in d["text"])
    st={"run":"20270101-000000","mode":"check","title":"","by":None,"label":None,"task":None,"node":"pve1","start":time.time()-60,"end":time.time(),"done":True,"stop":None,"pid":0,"jobs":[]}
    s.toml(""); s.pu("check","101"); st=s.st; m=M.run_mail(st); s.out=str(m)[:1500]; s.t("mail about a check: nothing 'updated'",not m.get("changes"))
    x=M.mail_html(m) if hasattr(M,"mail_html") else ""; s.t("mail in Outlook: not as wide as the window",(open(PU).read().count("<!--[if mso]>"))==2 and (not x or x.count("<!--[if mso]>")==2 and x.count("<![endif]-->")==2))
# ---------- restarting hosts, the patch round, Home Assistant and Windows
def hosts():
    src=open(H+"/hosts_test.py").read(); X=dict(globals()); src=src[:src.index("\ndef h_good")]; src="import json,sys"+src[src.index("\ndef cl("):]; exec(compile(src,"hosts","exec"),X); return NS(cl=X["cl"],g=X["g"],los=X["los"],rol=X["rol"],plan=X["plan"])
def begin(Z,s,names,quick=1e-3):       # the roll inside this process, so that things can go wrong at a chosen moment
    M=Z.los(s); os.makedirs(s.d+"/etc/systemd/system",exist_ok=True); s.st=None; s.j={}; s.rc=0; s.out=""; M.roll_begin(names); os.environ.update(s.env()); M.quick=lambda x: x*quick; return M
def end(s,M): s.r=M.read_roll(); s.h={h["name"]:h for h in s.r["hosts"]}; s.out=json.dumps(s.r)[:1500]
def u_hosts():
    Z=hosts()
    s=Z.cl("traagoverzicht",traag=["203"]); Z.g(s,201,"web","pve2"); Z.g(s,203,"vast","pve2",op="local-lvm"); Z.rol(s,["pve2"]); s.t("a list that lags does not stop the restart",s.h["pve2"]["st"]=="done" and on(s,203)=="running")
    s=Z.cl("koppig",koppig=["pve2"]); Z.g(s,203,"vast","pve2",op="local-lvm"); Z.rol(s,["pve2"]); s.t("host that refuses to restart: its machines go on again",s.h["pve2"]["st"]=="bad" and on(s,203)=="running")
    s=Z.cl("gestorven",migfout=[205]); Z.g(s,201,"web","pve2"); Z.g(s,203,"vast","pve2",op="local-lvm"); s.c["doof"]=[204]; s.save(); Z.g(s,204,"vast2","pve2",op="local-lvm",extra="startup: order=1\n"); M=Z.los(s); s.st=None; s.j={}; os.makedirs(s.d+"/etc/systemd/system",exist_ok=True); M.roll_begin(["pve2"]); e=dict(s.env(),PVU_POLL="0.02")
    code=f"import importlib.machinery,importlib.util,os\nl=importlib.machinery.SourceFileLoader('ns',{PU!r}); m=importlib.util.module_from_spec(importlib.util.spec_from_loader('ns',l)); l.exec_module(m)\nm.Roll.back=lambda *a,**k: os._exit(9)\nm.Roll().run()"
    a=subprocess.run([sys.executable,"-c",code],env=e,capture_output=True,text=True).returncode; p=subprocess.run([sys.executable,PU,"_hosts"],env=e,capture_output=True,text=True,timeout=90); s.rc=p.returncode; end(s,M); s.t("cut off while putting things back: finishes that first",a==9 and s.h["pve2"]["st"]=="bad" and on(s,203)=="running" and Z.plan(s)["201"]=="pve2")
    s=Z.cl("winterslaap"); Z.g(s,201,"web","pve2"); Z.g(s,206,"slaapt","pve2",status="stopped",extra="lock: suspended\n"); M=begin(Z,s,["pve2"]); M.quick=lambda x: x*1e-3 if x<14000 else 3; M.Roll().run(); end(s,M); s.t("a hibernated machine does not hold up its host",s.h["pve2"]["st"]=="done")
    s=Z.cl("container"); Z.g(s,102,"dns","pve2","lxc"); M=begin(Z,s,["pve2"]); real=M.Node.run; once=[]
    def run(z,argv,*a,**k):
        r=real(z,argv,*a,**k)
        if argv[1:2]==["migrate"] and not once: once.append(1); open(s.d+"/status/102","w").write("stopped"); return M.Result(255,"","ERROR: container start on target failed")
        return r
    M.Node.run=run; M.Roll().run(); end(s,M); s.t("a container that does not start after its move is turned on",on(s,102)=="running")
    s=Z.cl("instelling"); Z.g(s,201,"web","pve2"); M=begin(Z,s,["pve2"]); f=s.d+"/pve/nightshift.toml"; R=M.Roll(); R.fresh(); open(f,"w").write('parallel = "x"\n'); ok=bool(R.fresh()); s.t("a typo in the settings halfway: goes on with the ones it had",ok)
    s=Z.cl("sloom",doof=[203]); Z.g(s,203,"vast","pve2",op="local-lvm"); M=begin(Z,s,["pve2"],5e-3); back=M.Roll.back
    def slow(z,*a,**k): threading.Timer(1.5,lambda: open(s.d+"/status/203","w").write("stopped")).start(); return back(z,*a,**k)
    M.Roll.back=slow; M.Roll().run(); time.sleep(1.8); end(s,M); s.t("a machine that shuts down far too late comes back on",on(s,203)=="running")
def u_monitor():
    s=hosts().cl("monitor"); M=mod(s); open(s.d+"/pve/ceph.conf","w").close(); s.st=None; s.j={}; s.rc=0
    said=lambda q: M.ceph_state(NS(run=lambda a,**k: M.Result(0,json.dumps({"health":{"status":"HEALTH_WARN","checks":{"MON_DOWN":{}}},"quorum":q,"quorum_names":[str(x) for x in q],"monmap":{"num_mons":3},"pgmap":{"num_pgs":1,"pgs_by_state":[{"state_name":"active+clean","count":1}]},"osdmap":{"num_up_osds":6,"num_in_osds":6}}),"")))
    s.out=repr((said([0,1]),said([0,1,2]))); s.t("a Ceph monitor that is missing holds up the next host","ontbreken er 1" in said([0,1]) and not said([0,1,2]))
def u_waves():
    s=cl("zonderstand"); s.g(102,"web"); M=mod(s); mon=nu(s,M); d=s.d+"/log/"+time.strftime("%Y%m%d-%H%M%S"); os.makedirs(d); json.dump({"round":mon+":normal"},open(d+"/plan.json","w")); M.round_state(lambda q:q["waves"].update(normal={"state":"busy","start":time.time()-60,"since":time.time()-60,"tag":mon+":normal"})); tik(s); s.t("a run without a state file does not break the round",s.rc==0 and "Traceback" not in s.out)
    s=cl("gedood"); s.g(102,"web"); M=mod(s); nu(s,M); MSG.clear(); real=M.subprocess.run; f=NS(**{k:getattr(subprocess,k) for k in dir(subprocess) if not k.startswith("__")}); f.run=lambda a,**k: subprocess.CompletedProcess(a,-9,"","") if "run" in a else real(a,**k); M.subprocess=f; M.Round().tick(); s.out=str(M.round_state()); s.t("a run that was killed is not a good one",W(M)["normal"]!="ok" and MSG)
    s=cl("maand"); s.g(102,"web"); M=mod(s); mon=nu(s,M); prev=M.month_after(mon,-1); MSG.clear(); M.round_state(lambda q:q.update(month=prev,moved={},paused=False,finished="",waves={"normal":{"state":"busy","start":time.time()-9e5,"since":time.time()-9e5,"tag":prev+":normal"}})); s.toml('from = "22:00"\nto = "12:00"\nweek = 4\n'); tik(s); s.out+=str(M.round_state()); s.t("node back only after the weekend: there is a message about it",len(MSG)==1)
def u_haos():
    s=cl("thuis",osid={"120":"haos"}); s.g(120,"home","pve1","vm",state={"ha":{"core":"1","supervisor":"1","os":"1","nieuw":{"core":"2"},"ongezond":["docker"],"straks":["docker"],"slikfout":1}}); open(s.d+"/pve/nightshift.toml","w").write("auto_rollback = true\n"); s.pu("run","120"); s.t("Home Assistant that was already unwell: the good update stays",s.r(120)=="ok" and json.load(open(s.d+"/guests/120/state.json"))["ha"]["core"]=="2")
def u_windows():
    s=cl("blijft",osid={"301":"mswindows"}); s.g(301,"rds","pve1","vm",ostype="win11",state={"win":{"rounds":[],"altijd":1,"pend":1}}); s.pu("run","301","--reboot"); s.t("Windows that keeps asking for a restart gets one, not two",open(s.d+"/guests/301/bootid").read()=="1")
    s=cl("bezet",osid={"301":"mswindows","302":"mswindows"},hik={"301":[1,"agent.ps1 reboot",11]}); [s.g(i,n,"pve1","vm",ostype="win11",state={"win":{"rounds":[["KB1"]],"nee":i==302}}) for i,n in((301,"druk"),(302,"nee"))]; s.pu("run","301","302","--reboot")
    s.t("Windows too busy to answer the request to restart: asked again, restarted once",s.r(301)=="ok" and open(s.d+"/guests/301/bootid").read()=="1" and "nog een keer vragen" in "".join(open(f).read() for f in glob.glob(s.d+"/log/2*/301.log")))
    s.t("Windows that really refuses to restart is reported",s.r(302)=="failed" and "weigert de herstart" in s.j["302"]["msg"] and "code 5" in s.j["302"]["msg"])
    s=cl("nogeens",osid={str(i):"mswindows" for i in range(301,305)}); [s.g(i,n,"pve1","vm",ostype="win11",state={"win":{"rounds":[["KB1"]],**w}}) for i,n,w in((301,"een",{"nogeens":1}),(302,"steeds",{"nogeens":9}),(303,"ziek",{"nogeens":1,"badlater":1}),(304,"weg",{"sneeft":1}))]; s.pu("run","301","302","303","304","--reboot")
    s.t("Windows restarts once more by itself while Nightshift looks: looked again, done",s.r(301)=="ok" and s.j["301"]["updated"]==1 and open(s.d+"/guests/301/bootid").read()=="2" and "uit zichzelf nog een keer" in "".join(open(f).read() for f in glob.glob(s.d+"/log/2*/301.log")))
    s.t("Windows that keeps restarting by itself is reported",s.r(302)=="failed" and open(s.d+"/guests/302/bootid").read()=="4")
    s.t("a service that stays away after that second restart is reported",s.r(303)=="unhealthy" and "service weg" in str(s.j["303"]["warnings"]))
    s.t("an agent that stops without a restart is still a failure",s.r(304)=="failed" and "onverwacht gestopt" in s.j["304"]["msg"] and open(s.d+"/guests/304/bootid").read()=="1")
    s=cl("traagwin",osid={"301":"mswindows","302":"mswindows"}); [s.g(i,n,"pve1","vm",ostype="win11",status=st,state={"win":{"rounds":[["KB1"]]}}) for i,n,st in((301,"traag","running"),(302,"uit","stopped"))]
    wrap(s,qm='if [[ "$*" == *"start update"* ]]; then (sleep 5; "$REAL" "$@" >/dev/null 2>&1 </dev/null) >/dev/null 2>&1 & echo \'{"pid":1,"exited":0}\'; exit 0; fi'); s.pu("run","301","302","--start-stopped")
    s.t("Windows that needs minutes to start the update is waited for",s.r(301)=="ok" and s.j["301"]["updated"]==1); s.t("and is not switched off while the update begins",s.r(302)=="ok" and s.j["302"]["updated"]==1 and on(s,302)=="stopped")
    s=cl("nogeens2",osid={"301":"mswindows"}); s.g(301,"w","pve1","vm",ostype="win11",state={"win":{"rounds":[["KB1"]]}}); B=s.d+"/guests/301/bootid"
    wrap(s,qm=f'if [[ "$*" == *"start check"* && "$(cat {B} 2>/dev/null)" = 1 ]]; then printf 2 >{B}; echo \'{{"pid":1,"exited":0}}\'; exit 0; fi'); s.pu("run","301","--reboot"); s.t("no answer to the start because Windows restarts once more: looked again, done",s.r(301)=="ok" and s.j["301"]["updated"]==1 and open(B).read()=="2")
    s=cl("nooit",osid={"302":"mswindows"}); s.g(302,"w","pve1","vm",ostype="win11",status="stopped",state={"win":{"rounds":[["KB1"]]}}); wrap(s,qm='if [[ "$*" == *"start update"* ]]; then echo \'{"pid":1,"exited":0}\'; exit 0; fi'); s.pu("run","302","--start-stopped"); s.t("the update may still begin: the machine stays on, and that is said",s.r(302)=="failed" and on(s,302)=="running" and "blijft aan staan" in str(s.j["302"]["warnings"]))
    M=mod(s); PSE='File C:\\Program Files\\pve-update\\agent.ps1 cannot be loaded. The file is not \ndigitally signed.\n    + CategoryInfo          : SecurityError: (:) [], ParentContainsErrorRecordException\n    + FullyQualifiedErrorId : UnauthorizedAccess\n'
    XML='#< CLIXML\n<Objs Version="1.1.0.1" xmlns="http://schemas.microsoft.com/powershell/2004/04"><S S="Error">Access to the path is denied._x000D__x000A_</S><S S="Error">At line:5 char:1_x000D__x000A_</S><S S="Error">+ [IO.File]::WriteAllText($file, $text)_x000D__x000A_</S><S S="Error">    + FullyQualifiedErrorId : IOException_x000D__x000A_</S></Objs>'
    s.out=M.Result(1,"",PSE).error+" | "+M.Result(1,"",XML).error; s.t("an error of PowerShell says what is wrong, not its code",s.out=="File C:\\Program Files\\pve-update\\agent.ps1 cannot be loaded. The file is not digitally signed. | Access to the path is denied.")
    w=M.Worker.__new__(M.Worker); w.dir=M.LOGDIR; (M.LOGDIR/"301.log").write_text("".join(f"2026-12-29 03:00:00 [03:00:00] {x}\n" for x in("beschikbaar: Update A (KB5000001)","beschikbaar: Update B (KB5000002)","installeren: Update A (KB5000001)","installeren: Update B (KB5000002)","niet meer nodig: Update B (KB5000002)")))
    s.out=str(w.win_packs(NS(t=NS(key="301"),d={"key":"301"}))); s.t("an update that turned out not to be needed is not in the list of changes",s.out=="([], [['Update A', '', 'KB5000001', False]])")
# ---------- what has to be right when a run is in trouble
def u_rescue():
    global PU; C=cl
    q=open(H+"/steady_test.py").read(); X=dict(globals()); exec(q[q.index("def begin("):q.index("def z_power")],X); go,busy=X["begin"],X["busy"]
    G=lambda s,i: json.load(open(f"{s.d}/guests/{i}/state.json"))
    def flag(s,i): os.makedirs(f"{s.d}/guests/{i}/var/run",exist_ok=True); open(f"{s.d}/guests/{i}/var/run/reboot-required","w").close()
    s=C("uitblijver"); s.g(101,"a",state={"up":["a","b"],"blijftuit":1}); flag(s,101); was=PU
    wrap(s,pct='if [ "$1" = start ] && grep -q \'"up": \\[\\]\' "$PVU_FAKE/guests/$2/state.json"; then echo "startup for container failed" >&2; exit 1; fi')
    PU=patched(s,"if t.win else (self.gets(job), 0)","if t.win else (8, 0)")
    try: s.pu("run","101","--reboot","--auto-rollback")
    finally: PU=was
    s.t("does not start any more after the update: back, and on again",s.r(101)=="rolledback" and on(s,101)=="running")
    s=C("vol"); [x.update(type="zfspool",used_fraction=.5) for n in s.c["nodes"] for x in s.c["storages"][n][1:2]]; s.save(); s.g(101,"a",state={"up":["a"],"slow":1}); s.g(102,"b")
    p=go(s,"run","all","--snapshot","--parallel","1"); busy(s,"101","updaten"); s.c["storages"]["pve1"][1]["used_fraction"]=.99; s.save(); p.communicate(); s.t("storage that fills up during the run: no more snapshots on it",not s.calls("pct snapshot 102"))
    s=C("quorum"); s.g(101,"a",state={"up":["a","b"],"slow":2}); s.g(102,"b"); flag(s,101); p=go(s,"run","all","--reboot","--parallel","1"); busy(s,"101","updaten"); s.members(0); p.communicate(); s.pu("report")
    s.t("quorum lost halfway: nothing is restarted and nothing new begins",not G(s,101).get("reboots") and s.j["101"]["reboot"] and s.r(102)=="skipped" and G(s,102)["up"])
    s=C("habackup",osid={"120":"haos"}); s.g(120,"home","pve1","vm",state={"ha":{"core":"1","supervisor":"1","os":"1","nieuw":{}}}); s.pu("run","120","--backup-always"); s.t("Home Assistant: a backup too when nothing is ready",s.r(120)=="uptodate" and len(s.calls("pve1 vzdump 120 "))==1)
    s=C("genoeg",hik={str(i):[99,"start repair",1] for i in(101,102,103)}); [s.g(i,"abc"[i-101]) for i in(101,102,103)]; s.pu("repair","all","--max-failures","1","--parallel","1"); s.t("repair stops at the number that was asked for",[s.r(i) for i in(101,102,103)]==["failed","skipped","skipped"])
    s=C("blijftaan"); open(s.d+"/pve/nightshift.toml","w").write("check_stopped = true\n"); s.g(101,"a",status="stopped"); wrap(s,pct='if [ "$1" = shutdown ] && [ ! -e "$PVU_FAKE/once" ]; then touch "$PVU_FAKE/once"; echo "Connection closed" >&2; exit 255; fi')
    s.pu("check","101"); a=on(s,101); s.pu("check","host:pve2"); s.t("could not be turned off again: the next run does it",(a,on(s,101))==("running","stopped"))
    s=C("winterslaap"); s.g(201,"slaapt","pve1","vm",status="stopped",extra="lock: suspended\n"); open(s.d+"/pve/nightshift.toml","w").write('lock_wait = "20s"\n'); t=time.time(); s.pu("check","all"); s.t("hibernated: do not wait for it",s.r(201)=="skipped" and time.time()-t<15)
    s=C("wegterug"); s.g(101,"a",state={"up":["a"],"pkgs":["zabbix-agent"],"manual":["zabbix-agent"],"breaksvc":1,"ports":[22,443]}); s.pu("check","all"); s.pu("run","101","--auto-rollback","--remove","zabbix-agent"); s.t("put back: not in the list of what was removed",s.r(101)=="rolledback" and not s.j["101"]["agents"] and "VERWIJDERD" not in s.out)
    s=C("herpaar"); s.g(110,"dns01",state={"up":["a"],"ports":[22,53]}); s.g(111,"dns02","pve2",state={"up":["a"],"ports":[22,53]}); s.pu("check","all"); s.pu("check","all"); d=G(s,111); d["ports"]=[22]; json.dump(d,open(f"{s.d}/guests/111/state.json","w"))
    s.pu("check","all"); s.pu("repair","all"); s.pu("run","all"); s.t("repairing the packages does not make a broken half of a pair well",s.r(110)=="skipped" and "dns02 mist poort 53" in s.j["110"]["msg"])
if __name__=="__main__":
    try:
        for n in sys.argv[1:] or [x for x in dir() if x.startswith("u_")]: globals()[n]()
    finally: shutil.rmtree(T,ignore_errors=True)
    print(f"{sum(res)} passed, {len(res)-sum(res)} failed"); sys.exit(not all(res))
