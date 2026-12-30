# An old installation (5.17, pve-update) moves to nightshift: plainly, through the old web interface, and when it goes wrong.
import os; os.environ.setdefault("PVU_LANG","nl")
import glob,http.client,json,os,re,shutil,socket,ssl,subprocess,sys,threading,time
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/cluster_test.py").read(); exec(compile(src[:src.index("\ndef s_")].replace("os.path.abspath(__file__)",repr(H+"/x")),"cl","exec"))
OUD=H+"/pve-update-5.17.0"
class V:
    def __init__(v,naam,node="pve1"):
        s=v.s=Cl("verh-"+naam); s.j={}; s.g(101,"web01"); x=socket.create_server(("127.0.0.1",0)); v.w=x.getsockname()[1]; x.close(); v.u=s.d+"/etc/systemd/system/"; os.makedirs(v.u); os.makedirs(s.d+"/cmk"); v.b=s.d+"/sbin/"
        for f in ("pve-ssl.key","pve-ssl.pem"): pass
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN=x","-keyout",f"{s.d}/pve/nodes/pve1/pve-ssl.key","-out",f"{s.d}/pve/nodes/pve1/pve-ssl.pem"],check=True,capture_output=True)
        E=dict(s.env(),PVU_WEBRUN=s.d+"/webrun",PVU_DORUN=s.d+"/dorun",PVU_CMK=s.d+"/cmk",PVU_WEBTLS=s.d+"/tls",PVU_PVEPORT="1",PVU_SBIN=s.d+"/sbin",PATH=H+"/ibin:"+H+"/pbin:"+os.environ["PATH"])
        v.eo=dict(E,PVU_LOG=s.d+"/log/pve-update",PVU_RUN=s.d+"/run/pve-update"); v.en=dict(E,PVU_LOG=s.d+"/log/nightshift",PVU_RUN=s.d+"/run/nightshift")
        os.makedirs(s.d+"/log/pve-update/20260101-010101"); json.dump({"run":"20260101-010101","mode":"check","title":"check all","start":1,"end":2,"stop":None,"pid":0,"node":"pve1","by":"CLI","done":True,"jobs":[],"n":0},open(s.d+"/log/pve-update/20260101-010101/state.json","w"))
        open(s.d+"/pve/user.cfg","w").write("user:root@pam:1:0::::::\nuser:jan@pve:1:0:::::\nuser:piet@pve:1:0:::::\n")
        open(s.d+"/pve/pve-update.toml","w").write("parallel = 3\n"); open(s.d+"/etc/pve-update.toml","w").write("parallel_check = 7\n")
    def oud(v,*a): return v.run(OUD,v.eo,*a)
    def nieuw(v,*a,f=PU,**e): return v.run(f,dict(v.en,**e),*a)
    def run(v,f,e,*a):
        z=subprocess.run([sys.executable,f,*a],env=e,capture_output=True,text=True,timeout=120); v.s.out=z.stdout+z.stderr; v.s.rc=z.returncode; return v.s.out
    def up(v):
        k=http.client.HTTPSConnection("127.0.0.1",v.w,timeout=5,context=ssl._create_unverified_context())
        try: k.request("GET","/"); r=k.getresponse(); return r.read().decode() if r.status==200 else ""
        except OSError: return ""
    def lees(v,f): return open(v.u+f).read()
    def begin(v):
        v.run(OUD,dict(v.eo,PVU_WEBPORT=str(v.w)),"install"); assert v.s.rc==0,v.s.out; v.run(v.b+"pve-update",v.eo,"web","on",str(v.w)); assert v.s.rc==0,v.s.out
        v.run(v.b+"pve-update",v.eo,"timer","03:30","run","linux","--not","101"); s=v.s
        for n,rest in((3,"Mon..Fri 04:00"),):
            open(v.u+f"pve-update-plan-{n}.timer","w").write(f"[Timer]\nOnCalendar={rest}\n"); open(v.u+f"pve-update-plan-{n}.service","w").write(f"[Service]\nExecStart=/usr/bin/python3 -I {v.b}pve-update check lxc\n"); os.symlink(v.u+f"pve-update-plan-{n}.timer",v.u+f"timers.target.wants/pve-update-plan-{n}.timer")
        open(s.d+"/pve/user.cfg","a").write("") ; t=open(s.d+"/pve/user.cfg").read(); t=t.replace("group:pve-update-beheer::","group:pve-update-beheer:jan@pve:").replace("group:pve-update-kijken::","group:pve-update-kijken:jan@pve,piet@pve:"); open(s.d+"/pve/user.cfg","w").write(t); assert "jan@pve,piet" in t
    def uit(v): subprocess.run([H+"/ibin/systemctl","disable"]+[f"{n}-{u}" for n in("nightshift","pve-update") for u in("web.socket","gate.service","web.service","do.service")],env=v.en)
    def resten(v): return [x for x in glob.glob(v.s.d+"/**",recursive=True)+glob.glob(v.s.d+"/**/.*",recursive=True) if "pve-update" in os.path.basename(x) and not x.endswith((".err",".pid")) and "/dorun/" not in x]
    def klaar(v,naam):
        s=v.s; p=v.up(); cfg=open(s.d+"/pve/user.cfg").read()
        s.t(naam+": web interface on the same port",bool(p) and "Nightshift" in p and f"ListenStream={v.w}\n" in v.lees("nightshift-web.socket"))
        s.t(naam+": settings come along",open(s.d+"/pve/nightshift.toml").read()=="parallel = 3\n" and open(s.d+"/etc/nightshift.toml").read()=="parallel_check = 7\n" and open(s.d+"/pve/nightshift.node").read()=="pve1\n")
        s.t(naam+": history comes along",os.path.exists(s.d+"/log/nightshift/20260101-010101/state.json") and not os.path.exists(s.d+"/log/pve-update"))
        s.t(naam+": planning comes along","03:30" in v.lees("nightshift.timer") and "run linux --not 101" in v.lees("nightshift.service") and "/nightshift " in v.lees("nightshift.service") and os.path.lexists(v.u+"timers.target.wants/nightshift.timer"))
        s.t(naam+": changed schedule taken along literally","Mon..Fri 04:00" in v.lees("nightshift-plan-3.timer") and f"{v.b}nightshift check lxc" in v.lees("nightshift-plan-3.service") and os.path.lexists(v.u+"timers.target.wants/nightshift-plan-3.timer"))
        s.t(naam+": rights come along","group:nightshift-admin:jan@pve:" in cfg and "group:nightshift-view:jan@pve,piet@pve:" in cfg and "pve-update" not in cfg)
        s.t(naam+": Checkmk comes along",os.access(s.d+"/cmk/plugins/nightshift",os.X_OK))
        r=[os.path.relpath(x,s.d) for x in v.resten()]; s.t(naam+": nothing old left behind, except the old command",r==["sbin/pve-update"] or print(r)); z=subprocess.run([v.b+"pve-update","version"],env=v.en,capture_output=True,text=True)
        s.t(naam+": old command still works",z.stdout==VER+"\n" and len(open(v.b+"pve-update").read())<200)
def gewoon():
    v=V("gewoon"); s=v.s
    try:
        v.begin(); s.t("old installation is running","pve-update" in str(v.resten()) and bool(v.up()))
        lock=s.d+"/pve/pve-update.lock"; p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)","pve-update"]); os.makedirs(lock); json.dump({"node":"pve1","pid":p.pid,"run":"x"},open(lock+"/owner","w"))
        v.nieuw("install"); s.t("do not move during a run",s.rc==2 and "loopt nog een run" in s.out and bool(v.up()) and os.path.exists(s.d+"/log/pve-update/20260101-010101")); p.kill(); p.wait(); shutil.rmtree(lock)
        v.nieuw("install"); print(s.out); s.t("moving works",s.rc==0 and "Verhuisd" in s.out); v.klaar("gewoon")
        v.nieuw("install"); s.t("once more: nothing left to move",s.rc==0 and "Verhuisd" not in s.out and bool(v.up())); s.t("run known in the new version","20260101" in v.nieuw("report","--full") or "check" in s.out)
        z=subprocess.run([sys.executable,v.b+"nightshift","uninstall","--purge"],env=v.en,capture_output=True,text=True); s.out=z.stdout+z.stderr; s.t("removing takes the old command along",z.returncode==0 and not os.listdir(v.b) and not v.up() and not v.resten())
    finally: v.uit()
def mis():
    v=V("mis"); s=v.s
    try:
        v.begin(); voor=sorted(x for x in v.resten() if ".pid" not in x and ".err" not in x and "systemctl" not in x); cfg=open(s.d+"/pve/user.cfg").read()
        kapot=s.d+"/kapot"; open(kapot,"w").write(open(PU).read().replace("def cmd_gate(argv):","def cmd_gate(argv):\n    raise SystemExit(3)"))
        v.nieuw("install",f=kapot); print(s.out); na=sorted(x for x in v.resten() if ".pid" not in x and ".err" not in x and "systemctl" not in x)
        s.t("does not start: message",s.rc==1 and "oude pve-update draait weer" in s.out); s.t("does not start: the old one is running again",bool(v.up()))
        s.t("does not start: everything of the old one is back",na==voor or print(set(voor)^set(na))); n=[os.path.relpath(x,s.d) for x in glob.glob(s.d+"/**",recursive=True) if "nightshift" in os.path.basename(x) and "/sbin/" not in x and not x.endswith((".err",".pid")) and not (os.path.isdir(x) and set(os.listdir(x))<={'backups.json','hosts.json'})]
        s.t("does not start: nothing half left behind",not n or print(n,[os.listdir(s.d+'/'+x) for x in n if os.path.isdir(s.d+'/'+x)])); z=subprocess.run([v.b+"nightshift","version"],env=v.eo,capture_output=True,text=True); z2=subprocess.run([v.b+"update","version"],env=v.eo,capture_output=True,text=True); s.t("does not start: commands do the old thing",z.stdout==z2.stdout=="5.17.0\n")
        s.t("does not start: planning and rights of the old one",os.path.lexists(v.u+"timers.target.wants/pve-update.timer") and "jan@pve,piet@pve" in open(s.d+"/pve/user.cfg").read())
        # The fake systemctl passes the log folder of the new version to the restored 5.17; that sometimes creates it with mode 600 (umask fault in 5.17, in reality another folder and root)
        time.sleep(.5); os.path.isdir(s.d+"/log/nightshift") and os.chmod(s.d+"/log/nightshift",0o700)
        v.nieuw("install"); s.t("with a good version after that it does",s.rc==0 and "Verhuisd" in s.out); v.klaar("tweede poging")
    finally: v.uit()
def upload():
    v=V("upload"); s=v.s
    def do(**q):
        c=socket.socket(socket.AF_UNIX); c.settimeout(60); c.connect(s.d+"/dorun/do.sock"); c.sendall(json.dumps(q).encode()+b"\n"); return json.loads(c.makefile().readline())
    try:
        v.begin(); v.uit(); subprocess.run([H+"/ibin/systemctl","start","pve-update-do.service","pve-update-gate.service","pve-update-web.service"],env=dict(v.eo,PVU_LOG=v.eo["PVU_LOG"])); time.sleep(1)
        # in reality the task inherits nothing; here it gets the folder of the new version
        nieuw=open(PU).read().replace('LOGDIR = Path(os.environ.get("PVU_LOG", "/var/log/nightshift"))','LOGDIR = Path(os.environ["PVU_LOG"]).with_name("nightshift")').replace('RUNDIR = Path(os.environ.get("PVU_RUN", "/run/nightshift"))','RUNDIR = Path(os.environ["PVU_RUN"]).with_name("nightshift")')
        if len(json.dumps(nieuw))>1500000:        # more than 5.17.0 takes there. It was never published, and `nightshift install` always works: the old one just has to stay whole
            old=open(v.b+"pve-update").read()
            try: a=do(op="upload",user="root@pam",file=nieuw)
            except (OSError,ValueError): a={"code":0}
            time.sleep(1); s.t("too large for the old web interface: it stays as it was",a["code"]!=200 and open(v.b+"pve-update").read()==old and v.up()); return
        a=do(op="upload",user="root@pam",file=nieuw); s.out=str(a)
        for _ in range(300):
            if os.path.exists(v.b+"pve-update") and len(open(v.b+"pve-update").read())<200 and v.up(): break
            time.sleep(.1)
        s.t("placed through the old web interface",a["code"]==200 and a.get("version")==VER); v.klaar("upload")
        s.t("uploading an old version is no longer possible",do(op="upload",user="root@pam",file=open(OUD).read())["code"]==400)
    finally: v.uit()
def tweede():
    v=V("tweede",); s=v.s
    try:
        v.begin(); open(s.d+"/pve/pve-update.node","w").write("pve2\n")
        v.nieuw("install"); print(s.out); s.t("another node maintains the cluster: shared files stay until that one moves",s.rc==0 and "node pve2" in s.out and open(s.d+"/pve/pve-update.toml").read()=="parallel = 3\n" and not os.path.exists(s.d+"/pve/nightshift.toml") and "group:pve-update-beheer:jan@pve" in open(s.d+"/pve/user.cfg").read() and bool(v.up()))
        v.nieuw("config"); s.t("shared settings are read",re.search(r"parallel\s*=\s*3\b",s.out) is not None)
        v.nieuw("install"); s.t("do not move again every time",s.rc==0 and "Verhuisd" not in s.out)
    finally: v.uit()
D=[threading.Thread(target=f) for f in (gewoon,mis,upload,tweede)]; [d.start() for d in D]; [d.join() for d in D]
print(sum(res),"passed",len(res)-sum(res),"failed"); sys.exit(not all(res) or len(res)<35)
