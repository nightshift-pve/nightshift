# Tests installing, updating and removing with a fake systemctl that really starts the units.
import os; os.environ.setdefault("PVU_LANG","nl")
import http.client,json,os,re,socket,ssl,subprocess,sys,time
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/cluster_test.py").read(); exec(compile(src[:src.index("\ndef s_")].replace("os.path.abspath(__file__)",repr(H+"/x")),"cl","exec"))
s=Cl("inst"); s.g(101,"web01"); x=socket.create_server(("127.0.0.1",0)); W=x.getsockname()[1]; x.close(); P=s.d+"/sbin/nightshift"; U=s.d+"/etc/systemd/system/"; os.makedirs(U)
E=dict(s.env(),PVU_WEBRUN=s.d+"/webrun",PVU_DORUN=s.d+"/dorun",PVU_CMK=s.d+"/cmk",PVU_WEBPORT=str(W),PVU_WEBTLS=s.d+"/tls",PVU_PVEPORT="1",PVU_SBIN=s.d+"/sbin",PATH=H+"/ibin:"+H+"/pbin:"+os.environ["PATH"]); s.env=lambda: E
def up():
    k=http.client.HTTPSConnection("127.0.0.1",W,timeout=5,context=ssl._create_unverified_context())
    try: k.request("GET","/"); return k.getresponse().status==200
    except OSError: return False
lees=lambda f: open(U+f).read()
def cert(naam,cn): subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN="+cn,"-keyout",f"{s.d}/pve/nodes/pve1/{naam}.key","-out",f"{s.d}/pve/nodes/pve1/{naam}.pem"],check=True,capture_output=True)
def wie(): return subprocess.run(["openssl","x509","-noout","-subject"],input=ssl.get_server_certificate(("127.0.0.1",W)),capture_output=True,text=True).stdout
def do(**q):
    c=socket.socket(socket.AF_UNIX); c.settimeout(60); c.connect(s.d+"/dorun/do.sock"); c.sendall(json.dumps(q).encode()+b"\n"); return json.loads(c.makefile().readline())
cert("pve-ssl","standaard")
try:
    s.pu("install","--time","25:00"); s.t("nonsense time: nothing done",s.rc==2 and not os.path.exists(P))
    open(s.d+"/pve/nightshift.toml","w").write("parallel = \"x\"\n"); s.pu("install"); s.t("broken settings: nothing done",s.rc==2 and not os.path.exists(P)); os.unlink(s.d+"/pve/nightshift.toml")
    s.pu("install"); print(s.out)
    s.t("everything in one go",s.rc==0 and os.access(P,os.X_OK) and open(P).read()==open(PU).read() and up() and "06:00" in lees("nightshift.timer") and f"-I {os.path.realpath(P)} check all host" in lees("nightshift.service"))
    s.t("units point to the fixed place",all(f" -I {os.path.realpath(P)} _" in lees(u) for u in("nightshift-gate.service","nightshift-web.service","nightshift-do.service")) and "User=nightshift-web" in lees("nightshift-web.service") and "User=" not in lees("nightshift-gate.service"))
    s.t("https port, web part itself without network",f"ListenStream={W}\n" in lees("nightshift-web.socket") and "PrivateNetwork=yes" in lees("nightshift-web.service") and "standaard" in wie())
    s.t("key not readable for everyone",os.stat(s.d+"/tls/key.pem").st_mode&0o777==0o640 and os.stat(s.d+"/tls").st_mode&0o777==0o750)
    c=socket.create_connection(("127.0.0.1",W)); c.sendall(f"GET / HTTP/1.1\r\nHost: pve1:{W}\r\n\r\n".encode()); x=c.recv(999).decode(); c.close(); s.t("plain http points to https",x.startswith("HTTP/1.1 307") and f"Location: https://pve1:{W}/\r\n" in x)
    c=socket.create_connection(("127.0.0.1",W)); c.sendall(b"GET / HTTP/1.1\r\nHost: a/b\r\nX: y\r\n\r\n"); x=c.recv(999); c.close(); s.t("odd host name is not sent back",x==b"")
    C=[socket.create_connection(("127.0.0.1",W)) for _ in range(60)]; time.sleep(.3); dicht=0
    for c in C:
        c.settimeout(.02)
        try: dicht+=c.recv(1)==b""
        except OSError: pass
    [c.close() for c in C]; time.sleep(.5); s.t("one address cannot keep everything occupied",dicht>=40 and up())
    try: x=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); x.check_hostname=False; x.verify_mode=ssl.CERT_NONE; x.minimum_version=ssl.TLSVersion.TLSv1; x.maximum_version=ssl.TLSVersion.TLSv1_1; x.set_ciphers("ALL:@SECLEVEL=0"); x.wrap_socket(socket.create_connection(("127.0.0.1",W))); oud=True
    except OSError: oud=False
    s.t("no old TLS versions",not oud)
    z=subprocess.run([s.d+"/sbin/update","version"],env=E,capture_output=True,text=True); z2=subprocess.run([s.d+"/sbin/update","check","101","--plain"],env=E,capture_output=True,text=True); s.t("command nightshift works too",subprocess.run([s.d+"/sbin/nightshift","version"],env=E,capture_output=True,text=True).stdout==z.stdout); s.t("short command update works",z.stdout==VER+"\n" and z2.returncode in(0,1) and "web01" in z2.stdout)
    shutil.rmtree(s.d+"/log"); os.makedirs(s.d+"/log")
    M=s.d+"/etc/update-motd.d/90-nightshift"; z=subprocess.run(["/bin/sh",M],env=dict(E,PATH=H+"/ibin:/usr/bin:/bin"),capture_output=True,text=True); s.t("explanation when signing in on the node",os.access(M,os.X_OK) and z.returncode==0 and not z.stderr and f"https://10.0.0.1:{W}" in z.stdout and "ssh" not in z.stdout)
    s.t("web user without a shell","--system" in open(s.d+"/user-nightshift-web").read() and "nologin" in open(s.d+"/user-nightshift-web").read())
    s.t("explanation: address, no Checkmk agent",f"https://10.0.0.1:{W}" in s.out and "ssh" not in s.out and "firewall" not in s.out and "geen agent" in s.out)
    s.t("no separate messages from the parts",s.out.count("staat aan")==0 and len(s.out.splitlines())<17 and max(map(len,s.out.splitlines()))<100 or print(s.out))
    s.pu("web","on"); s.t("web on from a loose place: install first",s.rc==2 and "install" in s.out and up())
    # file placed by hand: wrong rights, symlink, old copy elsewhere
    for hoe in("0700","0644","koppeling"):
        if hoe=="koppeling": os.rename(P,s.d+"/los"); os.symlink(s.d+"/los",P)
        else: os.chmod(P,int(hoe,8))
        z=subprocess.run([sys.executable,P,"install"],env=E,capture_output=True,text=True,timeout=60); s.out=z.stdout+z.stderr; s.rc=z.returncode
        s.t("was there already, "+hoe,s.rc==0 and not os.path.islink(P) and os.stat(P).st_mode&0o777==0o755 and open(P).read()==open(PU).read() and up() and s.out.count("Nightshift "+VER)==1)
    os.makedirs(s.d+"/oud"); open(s.d+"/oud/nightshift","w").write("oud"); z=subprocess.run([sys.executable,PU,"install"],env=dict(E,PATH=E["PATH"]+":"+s.d+"/oud"),capture_output=True,text=True); s.out=z.stdout; s.t("old copy elsewhere is reported, not removed",s.d+"/oud/nightshift wordt niet meer gebruikt" in s.out and os.path.exists(s.d+"/oud/nightshift"))
    # own schedule, own port and older version
    subprocess.run([sys.executable,P,"timer","03:30","run","linux","--not","tag:a%b$c"],env=E,capture_output=True); os.makedirs(s.d+"/cmk"); open(P,"w").write(open(PU).read().replace(VLINE,'VERSION = "3.9"')); os.makedirs(s.d+"/log/20260101-010101"); json.dump({"mode":"check","start":1,"end":2,"done":True,"jobs":[]},open(s.d+"/log/20260101-010101/state.json","w"))
    s.pu("install"); s.t("updating keeps the schedule",s.rc==0 and f"Nightshift {VER} (was 3.9)" in s.out and "06:00" in lees("nightshift.timer") and "03:30" in lees("nightshift-plan-1.timer") and "run linux --not 'tag:a%%b$$c'" in lees("nightshift-plan-1.service") and up() and VLINE in open(P).read())
    s.t("Checkmk on by itself",os.access(s.d+"/cmk/plugins/nightshift",os.X_OK) and subprocess.run([s.d+"/cmk/plugins/nightshift"],env=E,capture_output=True,text=True).stdout.startswith("<<<local"))
    z=subprocess.run([P,"install","--time","05:00"],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; s.t("again from the fixed place, another time",z.returncode==0 and "05:00" in lees("nightshift.timer") and "check all host" in lees("nightshift.service") and "run linux" in lees("nightshift-plan-1.service") and up())
    cert("pveproxy-ssl","eigen"); os.makedirs(s.d+"/pve/firewall"); open(s.d+"/pve/firewall/cluster.fw","w").write("[OPTIONS]\n\nenable: 1\n\n[RULES]\n\nIN ACCEPT -p tcp -dport 22\n")
    z=subprocess.run([P,"web","on"],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; s.t("own certificate takes precedence, firewall is named",z.returncode==0 and "eigen" in wie() and f"poort {W} (tcp)" in s.out)
    b=socket.create_server(("",0)); z=subprocess.run([P,"web","on",str(b.getsockname()[1])],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; time.sleep(.5); s.t("port occupied: explanation, the old one keeps working",z.returncode==2 and "al in gebruik" in s.out and up()); b.close()
    x=socket.create_server(("127.0.0.1",0)); W=x.getsockname()[1]; x.close(); z=subprocess.run([P,"web","on",str(W)],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; s.t("another port",z.returncode==0 and up()); z=subprocess.run([P,"install"],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; s.t("and it stays after updating",z.returncode==0 and up() and f":{W}" in s.out)
    # new version through the web interface
    open(s.d+"/pve/user.cfg","w").write("user:root@pam:1:0::::::\nuser:jan@pve:1:0:::::\ngroup:nightshift-admin:jan@pve:x:\n"); goed=open(PU).read(); was=open(P).read()
    fout=[("jan@pve",goed,403),("root@pam","x",400),("root@pam",None,400),("root@pam",goed.replace("def cmd_install(","def anders("),400),("root@pam",goed[:200000],400),("root@pam",goed+"\n(((\n",400),("root@pam",goed.replace(VLINE,VLINE+'\nraise SystemExit(3)'),400)]
    z=[do(op="upload",user=u,file=f)["code"] for u,f,_ in fout]; s.out=str(z); s.t("wrong file or wrong user: nothing changed",z==[c for *_,c in fout] and open(P).read()==was and up())
    a=do(op="upload",user="root@pam",file=goed.replace(VLINE,'VERSION = "5.3"'))
    for _ in range(600):        # the parts start again while placing. The report of the task stays, and ends with how to sign in
        try: t=open(f"{s.d}/dorun/{a['task']}.txt").read()
        except OSError: t=""
        if "  Inloggen " in t and up(): break
        time.sleep(.1)
    s.out=str((a,t)); s.t("uploading places the new version",a["code"]==200 and a["version"]=="5.3" and subprocess.run([P,"version"],env=E,capture_output=True,text=True).stdout=="5.3\n" and up() and "05:00" in lees("nightshift.timer") and "run linux" in lees("nightshift-plan-1.service"))
    a=do(op="upload",user="root@pam",file=open(P).read().replace('VERSION = "5.3"','VERSION = "5.4"').replace("def cmd_gate(argv):","def cmd_gate(argv):\n    raise SystemExit(3)")); t=None
    for _ in range(400):
        try: t=do(op="task",user="root@pam",task=a["task"])
        except (OSError,ValueError): t=None
        if 'VERSION = "5.3"' in open(P).read() and up() and "5.4 start hier niet" in "".join(open(x).read() for x in __import__("glob").glob(s.d+"/dorun/*.txt")): break
        time.sleep(.1)
    s.out=str((a,t)); s.t("version that does not start: the previous one is back and running",a["code"]==200 and up() and subprocess.run([P,"version"],env=E,capture_output=True,text=True).stdout=="5.3\n" and not os.path.exists(s.d+"/sbin/.nightshift.vorige"))
    # second node of the same cluster
    s.t("this node maintains the cluster",open(s.d+"/pve/nightshift.node").read()=="pve1\n")
    for f in("nightshift.timer","nightshift.service","nightshift-plan-1.timer","nightshift-plan-1.service"): os.rename(U+f,s.d+"/"+f)
    s.pu("checkmk","off"); s.pu("install","--no-timer"); uit=not os.path.exists(s.d+"/cmk/plugins/nightshift") and "zo ingesteld" in s.out; s.pu("checkmk","on"); s.pu("install","--no-timer"); s.t("Checkmk off stays off after a new version",uit and os.path.exists(s.d+"/cmk/plugins/nightshift"))
    open(s.d+"/pve/nightshift.node","w").write("pve2\n"); os.path.exists(s.d+"/cmk/plugins/nightshift") and os.unlink(s.d+"/cmk/plugins/nightshift")
    s.pu("install"); s.t("another node does it already: no second schedule or Checkmk",s.rc==0 and s.out.count("node pve2")==2 and not os.path.exists(U+"nightshift.timer") and not os.path.exists(s.d+"/cmk/plugins/nightshift"))
    open(U+"nightshift.timer","w").write("[Timer]\nOnCalendar=Mon..Fri 03:00\n"); open(U+"nightshift.service","w").write("[Service]\nExecStart=x\n"); s.pu("install"); s.t("timer changed by hand stays",s.rc==0 and "Mon..Fri" in lees("nightshift.timer") and "blijft staan" in s.out)
    for f in("nightshift.timer","nightshift.service","nightshift-plan-1.timer","nightshift-plan-1.service"): os.rename(s.d+"/"+f,U+f)
    open(s.d+"/pve/nightshift.node","w").write("pve1\n"); s.pu("install")
    open(s.d+"/pve/nightshift.toml","w").write("parallel = 3\n")
    os.makedirs(s.d+"/log/20260102-010101"); json.dump({"mode":"run","start":1,"done":False,"pid":(w:=subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)","nightshift","_worker",s.d+"/log/20260102-010101"])).pid,"jobs":[]},open(s.d+"/log/20260102-010101/state.json","w")); s.pu("uninstall"); w.kill(); w.wait(); s.t("do not remove during a run",s.rc==2 and os.path.exists(P) and up()); shutil.rmtree(s.d+"/log/20260102-010101")
    z=subprocess.run([P,"uninstall"],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; s.rc=z.returncode; time.sleep(.5); print(s.out)
    s.t("removing takes everything away",s.rc==0 and not up() and not os.listdir(s.d+"/sbin") and not os.listdir(U) and not os.path.exists(M) and not os.path.exists(s.d+"/tls") and not os.path.exists(s.d+"/cmk/plugins/nightshift") and not os.path.exists(s.d+"/user-nightshift-web"))
    s.t("settings and logs kept and named",os.path.exists(s.d+"/pve/nightshift.toml") and os.path.isdir(s.d+"/log") and "Bewaard" in s.out)
    s.t("what it says fits: that command is gone now","--purge" not in s.out)
    z=subprocess.run([sys.executable,PU,"uninstall"],env=dict(E,PVU_LANG="en"),capture_output=True,text=True).stdout; s.out=z; s.t("removing in English is English",not re.search(r"\bweg\b|webinterface|instellingen",z))
    s.pu("uninstall"); s.t("once more gives no error",s.rc==0 and s.out.count("was er niet")==4)
    open(s.d+"/pve/nightshift.toml.vorige","w").write("x"); open(s.d+"/pve/nightshift-external.json","w").write("{}"); s.pu("uninstall","--purge"); s.t("purge cleans up settings and logs, nothing more",not os.path.exists(s.d+"/log") and not os.path.exists(s.d+"/pve/nightshift.toml") and not os.path.exists(s.d+"/pve/nightshift.toml.vorige") and not os.path.exists(s.d+"/pve/nightshift-external.json") and os.path.exists(s.d+"/pve/storage.cfg") and os.path.isdir(s.d+"/pve/nodes"))
    shared=("nightshift.toml","nightshift-external.json"); have=lambda: all(os.path.exists(s.d+"/pve/"+f) for f in shared)
    for what,say,night,on in(("another node has it too","staat ook op pve2",{"pve2":"5.41.0"},1),("another node is off","niet te zien of Nightshift ook staat op pve2",{},0)):
        [open(s.d+"/pve/"+f,"w").write("") for f in shared]; os.makedirs(s.d+"/log",exist_ok=True); s.c["night"]=night; s.c["nodes"]["pve2"]["online"]=on; s.save(); s.members(); s.pu("uninstall","--purge")
        s.t(f"purge, and {what}: what the nodes share stays, with the files by name",s.rc==0 and say in s.out and have() and not os.path.exists(s.d+"/log") and all(s.d+"/pve/"+f in s.out for f in shared))
    s.c["nodes"]["pve2"]["online"]=1; s.c.pop("night"); s.save(); s.members(); s.pu("uninstall","--purge"); s.t("and with the last one everything goes",s.rc==0 and not have())
    os.makedirs(s.d+"/sbin",exist_ok=True); open(s.d+"/sbin/update","w").write("van iemand anders"); s.pu("install","--no-web","--no-timer"); s.t("another program called update stays",open(s.d+"/sbin/update").read()=="van iemand anders" and "is al iets anders" in s.out and "nightshift help" in s.out)
    s.pu("uninstall"); s.t("when removing too",os.listdir(s.d+"/sbin")==["update"]); s.pu("install","--no-web","--no-timer"); s.t("only the script",s.rc==0 and os.path.exists(P) and not os.listdir(U) and "overgeslagen" in s.out)
    s.pu("install","--no-web"); s.t("without a daily check: the next version keeps it that way",s.rc==0 and not os.path.exists(U+"nightshift.timer"))
finally: subprocess.run([H+"/ibin/systemctl","disable","nightshift-web.socket","nightshift-gate.service","nightshift-web.service","nightshift-do.service"],env=E)
print(sum(res),"passed",len(res)-sum(res),"failed"); shutil.rmtree(T,ignore_errors=True) if all(res) else print("kept:",T); sys.exit(not all(res))
