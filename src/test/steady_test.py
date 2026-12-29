# What a thorough review turned up: things that only go wrong on a bad day. Each check failed before its repair.
import os; os.environ.setdefault("PVU_LANG","nl")
import os,signal,socket,types
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/round_test.py").read(); exec(compile(c[:c.index("\ndef r_dates")].replace("os.path.abspath(__file__)",repr(H+"/round_test.py")),"round","exec")); sys.dont_write_bytecode=True
at=lambda t: time.mktime(time.strptime(t,"%Y-%m-%d %H:%M")); on=lambda s,i: open(f"{s.d}/status/{i}").read()
def clock(M,t):
    class Clock:
        def __getattr__(s,k): return getattr(time,k)
        def time(s): return t
    M.time=Clock()
def begin(s,*a): return subprocess.Popen([sys.executable,PU,*a,"--plain"],env=s.env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
def busy(s,key,phase):
    for _ in range(600):
        for f in sorted(glob.glob(s.d+"/log/20*/state.json"))[-1:]:
            try: z=json.load(open(f))
            except ValueError: continue
            if any(j["key"]==key and j["phase"]==phase for j in z["jobs"]): return z,f
        time.sleep(.05)
    raise SystemExit("never got to "+phase)
def z_power():
    os.environ["PVU_POWERWAIT"]="0.02"; s=cl("aanuit"); s.g(101,"a"); s.g(102,"oud",status="stopped"); s.pu("power","restart","all"); s.t("restarting leaves alone what is off",on(s,101)=="running" and on(s,102)=="stopped" and "staat uit, dus niet herstart" in s.out and s.rc==0)
    c=[x for x in s.calls("shutdown") if "/101/" in x]; s.pu("power","off","101"); d=[x for x in s.calls("shutdown") if "/101/" in x][len(c):]; s.t("a restart waits longer than turning off: Windows may be installing",c and d and "600" in c[0] and "180" in d[0])
    s=cl("midden"); s.g(101,"a",state={"up":["a","b"],"slow":1}); p=begin(s,"run","101"); busy(s,"101","updaten"); s.pu("power","off","101"); s.t("not turned off halfway an update",s.rc==2 and "daar loopt nog iets: a" in s.out and on(s,101)=="running"); p.communicate()
def z_reboot():
    for x in("--snapshot","--backup"):
        s=cl("her"+x[2:]); s.g(101,"a",state={"up":[]}); os.makedirs(s.d+"/guests/101/var/run"); open(s.d+"/guests/101/var/run/reboot-required","w").close(); s.pu("run","101","--reboot",x); s.t(f"only a restart to do, with {x}: restarted",json.load(open(s.d+"/guests/101/state.json")).get("reboots")==1 and not s.j["101"]["reboot"])
    s=cl("niet"); s.g(105,"x"); s.g(106,"y"); s.g(201,"z",node="pve2"); s.pu("reboot","--not","105","node:pve2"); s.t("target swallowed by --not",s.rc==2 and "achter --not" in s.out)
def z_undo():
    s=cl("terug"); s.g(101,"a",state={"up":["a","b"],"breaksvc":1,"ports":[443]}); os.makedirs(s.d+"/guests/101/var/run"); open(s.d+"/guests/101/var/run/reboot-required","w").close(); s.pu("run","101","--auto-rollback"); j=s.j["101"]
    s.t("rolled back: nothing updated, no restart needed",j["result"]=="rolledback" and not j["updated"] and not j["reboot"]); s.pu("changes","101"); s.t("rolled back: nothing changed","VERANDERD" not in s.out)
    s=cl("besch"); s.g(101,"a",extra="protection: 1\n"); s.pu("rollback","101","--from-backup"); s.t("protected machine is not turned off for nothing",s.rc==1 and on(s,101)=="running" and "protection" in s.out)
def z_killed():
    s=cl("weg"); s.g(101,"a",state={"up":["a"],"slow":3}); s.g(102,"b",status="stopped",state={"up":["a"],"slow":3}); p=begin(s,"run","101"); z,f=busy(s,"101","updaten"); os.kill(z["pid"],signal.SIGKILL); p.communicate()
    s.pu("report"); s.t("report of a run that was cut off","afgebroken bij 'updaten'" in s.out and "bezig" not in s.out); s.pu("stop"); s.t("nothing left to stop",s.rc==2 and "stop --force" in s.out); s.pu("stop","--force")
    p=begin(s,"run","102","--start-stopped"); busy(s,"102","updaten"); s.pu("stop","--force"); s.t("stop says what was only on for this run","stond uit en is alleen voor deze run aangezet" in s.out); p.communicate(); time.sleep(3)
def old_run(s,name,tag,jobs,t0,**k):
    d=f"{s.d}/log/{name}"; os.makedirs(d); json.dump({"round":tag,"mode":"run"},open(d+"/plan.json","w")); json.dump({"mode":"run","title":"","start":t0,"end":t0+600,"done":True,"stop":None,"pid":0,"jobs":jobs,**k},open(d+"/state.json","w"))
def z_round():
    s=cl("venster"); s.g(101,"test1",tags="canary"); s.g(102,"web"); s.g(103,"db",tags="important"); M=mod(s); t0=at("2027-01-14 22:00"); J=lambda k,n: {"key":k,"name":n,"kind":"lxc","node":"pve1","result":"ok","msg":"3 updates","updated":3,"start":t0,"end":t0+600}
    old_run(s,"20270114-220000","2027-01:test",[J("101","test1")],t0); old_run(s,"20270116-220000","2027-01:normal",[J("102","web")],at("2027-01-16 22:00")); wave=lambda r,k: {"state":"ok","start":t0,"end":t0+600,"runs":[r],"run":r,"done":[k]}
    M.round_state(lambda z:z.update(month="2027-01",finished="",held="",waves={"test":wave("20270114-220000","101"),"normal":wave("20270116-220000","102")})); sent=[]; M.Round.send=lambda z,m: sent.append(m); M.Round().finish("2027-01"); m=sent[0]; s.out=str(m)
    s.t("waves that never started are in the message",m["bad"] and "niet aan de beurt" in m["head"] and any("db" in a["name"] for a in m["attention"]) and any("pve2" in a["name"] for a in m["attention"]) and M.round_state()["last"]["bad"])
    s=cl("stil"); s.g(101,"test1",tags="canary"); s.g(102,"web"); s.toml(""); M=mod(s); M.rooms=lambda k:{}; now=at("2027-01-15 09:01"); clock(M,now); base=dict(month="2027-01",finished="",ok=False,moved={},skip=[],since=0,ahead=[],paused=False)
    M.round_state(lambda z:z.update(base,held="in de testgroep ging test1 mis",waves={"test":{"state":"bad","start":now-9e4,"end":now-8e4,"runs":["x"],"run":"x","done":[],"bad":["101"],"left":[]}})); m=M.ahead_mail("main"); s.out=str(m); s.t("day before, round has stopped: says so",m["head"]=="De patchronde staat stil" and m["bad"] and "test1" in m["lead"])
    s.toml("approve = true"); M.round_state(lambda z:z.update(base,held="",waves={"test":{"state":"ok","start":now-9e4,"end":now-8e4,"runs":["x"],"run":"x","done":["101"],"bad":[],"left":[]}})); m=M.ahead_mail("main"); s.out=str(m); s.t("day before, no approval yet: says so",m["head"]=="De patchronde wacht op je akkoord" and m["bad"])
    s.toml("test_days = 0"); M.round_state(lambda z:z.update(base,held="",waves={})); D=types.SimpleNamespace(launch=lambda *a,**k:"x"); F=M.Follow(D); een=F.ahead(M.load_config()); M.round_kick=lambda:None; M.round_act("move","2027-01-30"); clock(M,at("2027-01-29 09:01")); s.out=str(M.round_state()); s.t("moved: also a message the day before the new date",een and F.ahead(M.load_config()) and not F.ahead(M.load_config()))
def z_hosts():
    s=cl("host"); s.g(101,"dns"); s.g(201,"web","pve3","vm"); M=mod(s); open(s.d+"/pve/corosync.conf","w").write("nodelist {\n  node {\n    name: pve1\n    quorum_votes: 1\n  }\n  node {\n    name: pve2\n    quorum_votes: 2\n  }\n}\n")
    n=types.SimpleNamespace(run=lambda *a,**k: M.Result(0,"Total votes:      3\nQuorum:           2  \n","")); s.t("a host with two votes counts for two",M.votes_left(n,"pve1") and not M.votes_left(n,"pve2"))
    G=lambda k,name,node,st: types.SimpleNamespace(key=k,name=name,node=types.SimpleNamespace(name=node),status=st,kind="vm",tool="qm")
    class R(M.Roll):
        def __init__(r,L,end=False): r.d={"terug":True,"noout":False,"hosts":[]}; r.L=L; r.end=end; r.cl=types.SimpleNamespace(guests=L,nodes={"pve1":types.SimpleNamespace(name="pve1",local=False)},local=None)
        def save(r,h=None,**k): (h if h is not None else r.d).update(k)
        def log(r,x): pass
        def fresh(r,w=0): return r.cl
        def guest(r,k):
            if k=="201": raise M.Fail("status onbekend")
            return next(x for x in r.L if x.key==k)
        def power(r,k,up): r.guest(k).status="running" if up else "stopped"
        def check(r,h): pass
        def boot_id(r,x): return "" if r.end=="away" else "x"
        def reboot(r,h): raise M.Fail("deze host is na een half uur nog niet terug")
    H=lambda st: dict(name="pve1",st=st,n=0,of=0,moved=[["201","pve3"]],off=["101"],notes=[],boot="old",asked=1,again=False)
    L=[G("101","dns","pve1","stopped"),G("201","web","pve3","running")]; h=H("check"); R(L).one(h); s.out=str(h); s.t("a machine that cannot be reached does not keep the others off",L[0].status=="running" and h["off"]==[] and any("niet teruggezet" in x for x in h["notes"]))
    L=[G("101","dns","pve1","stopped"),G("201","web","pve3","running")]; h=H("boot"); R(L,"away").one(h); s.out=str(h); s.t("host takes too long: says what is still off",h["msg"].endswith("Nog uit: dns. Staat nog op een andere host: web") and L[0].status=="stopped")
    L=[G("101","dns","pve1","stopped"),G("201","web","pve3","running")]; h=H("boot"); R(L).one(h); s.out=str(h); s.t("host is back but late: nothing stays off needlessly",h["off"]==[] and L[0].status=="running")
    w=lambda **k: json.dump({"start":1,"end":2,"by":"CLI","terug":True,"noout":False,"hosts":[{**H("done"),"self":False,"notes":[]}],**k},open(s.d+"/log/hosts-herstart.json","w")); w(); s.t("all went well: off the screen",M.show_roll() is None)
    w(hosts=[{**H("done"),"self":False,"notes":["mislukte diensten op deze host: zfs"]}]); s.t("something to look at: stays on the screen",M.show_roll()["hosts"][0]["notes"]); s.pu("hosts"); s.t("and in the command","mislukte diensten" in s.out)
    w(noout=True); M.roll_unit=lambda x: None; M.roll_begin(["pve2"]); s.t("noout of the previous time is not forgotten",M.read_roll()["noout"] is True)
def z_follow():
    s=cl("volg"); M=mod(s); f=M.Follow(types.SimpleNamespace(state=lambda u:(False,)))
    order=[]; keep={k:getattr(M,k) for k in("home_node","lock_held","load_config","machines")}; run=M.subprocess.run
    M.home_node=lambda:""; M.lock_held=lambda n:False; M.load_config=lambda *a:order.append("settings") or {"follow_up":False,"catch_up":False,"pause":""}
    M.machines=lambda *a:order.append("machines") or (0,0,[]); f.ahead=lambda c:False; M.subprocess.run=lambda *a,**k: types.SimpleNamespace(returncode=0,stdout="[]")
    try: f.step()
    finally: M.subprocess.run=run; [setattr(M,k,v) for k,v in keep.items()]
    s.t("a setting turned off while the background service looks counts right away",order==["machines","settings"])
def z_keys():
    s=cl("sleutels"); M=mod(s); new={"on":True,"keys":{i:{"name":n,"role":r,"by":b,"hash":"x","only":None,"from":[],"until":None} for i,n,r,b in(("a","scanner",3,"jan@pve"),("b","kijker",1,"jan@pve"),("c","ongebruikt",3,"jan@pve"),("d","van-root",3,"root@pam"))}}
    M.api_conf=lambda: new; M.LOGDIR.mkdir(parents=True,exist_ok=True); M.API_USED.write_text('{"a":{},"b":{},"d":{}}'); who={"jan@pve":3,"root@pam":3}; M.access_list=lambda: who; sent=[]; M.notify=lambda d,st,text,head: sent.append((head,text)); n=M.News(None)
    def look(**k): who.clear(); who.update({"root@pam":3},**{a+"@pve":b for a,b in k.items()}); n.looked=0; sent.clear(); n.rights(); return list(sent)
    s.t("rights as they were: no message",look(jan=3)==[]); z=look(jan=2); s.t("maker may do less: one message, only about what changes",len(z)==1 and "scanner: mag nu alleen nog uitvoeren" in z[0][1] and "kijker" not in z[0][1])
    z=look(); s.t("maker without rights: names the keys in use",len(z)==1 and "scanner: gestopt" in z[0][1] and "kijker: gestopt" in z[0][1] and "ongebruikt" not in z[0][1] and "van-root" not in z[0][1]); s.t("not again and again",look()==[] and look(jan=3)==[] and len(look())==1)
def z_mail():
    s=cl("afscheid"); M=mod(s); S=socket.create_server(("127.0.0.1",0)); got=[]
    def server():
        while True:
            c,_=S.accept(); f=c.makefile("rwb"); say=lambda x: (f.write(x+b"\r\n"),f.flush()); say(b"220 x"); data=False
            for l in f:
                if data:
                    if l==b".\r\n": data=False; got.append(1); say(b"250 ok")
                elif l[:4].upper()==b"DATA": data=True; say(b"354 go")
                elif l[:4].upper()==b"QUIT": say(b"421 bye"); c.shutdown(2); break
                else: say(b"250 ok")
    threading.Thread(target=server,daemon=True).start(); m=M.email.message.EmailMessage(); m["From"]=m["To"]="a@example.org"; m.set_content("x"); r=dict(server="127.0.0.1",port=S.getsockname()[1],security="none",check=False,user="",password="")
    r["from"]="a@example.org"
    try: M.smtp_send(r,m,["a@example.org"]); s.out=""
    except M.Fail as e: s.out=str(e)
    s.t("mail server that ends rudely: accepted is accepted",s.out=="" and got==[1])
def z_language():
    s=cl("taal"); s.g(101,"planning"); s.g(102,"beheer"); M=mod(s); M.Lang.fixed="en"; M.inventory()
    s.out="\n".join(map(M.T,["in de testgroep gingen planning en beheer mis","even uit: planning, beheer","planning"])); s.t("a machine called like one of our words keeps its name",s.out=="in the test group planning and beheer went wrong\noff for a while: planning, beheer\nschedule")
    a=M.T_all({"name":M.named(["planning","beheer"])})["name"]; s.t("in the heading of a message too",a=="planning and beheer")
    L=["van "*240+"a "*480,"van "*150+"a "*300,("de helft van de pakketten is nu bij gewerkt en "*50)[:1900],"er . "*390," van a b c d bij"*110]; t=time.process_time(); [M.T(x) for x in L]; s.out=str(time.process_time()-t); s.t("a long line does not hold up the web interface",time.process_time()-t<10)
    M.Lang.fixed="nl"
def z_secret():
    s=cl("geheim"); s.g(101,"web01"); s.g(102,"linux"); s.g(103,"finished"); M=mod(s); inv=M.inventory()[1]; x=M.api_clean({"os":"linux","state":"finished","text":"linux doet het niet"},inv,{"101"}); s.out=str(x); s.t("fixed words stay, names of others do not",x=={"os":"linux","state":"finished","text":"*** doet het niet"})
    open(s.d+"/pve/nightshift.toml","w").write('notify = "webhook:https://127.0.0.1/T0/GEHEIM x"\n')
    try: M.load_config(); s.out="accepted"
    except M.Usage as e: s.out=str(e)
    s.t("address with a space refused, without showing it","spatie" in s.out and "GEHEIM" not in s.out)
    try: M.web_send("https://127.0.0.1/T0/GEHEIM x",b"x",{}); s.out="sent"
    except M.Fail as e: s.out=str(e)
    s.t("address is not in the error","GEHEIM" not in s.out and s.out!="sent")
    open(s.d+"/pve/nightshift.toml","w").write('[ssh]\n"101" = "root@GEHEIM x"\n'); g=M.Gate(); got={r:(g.op_overview({},{"user":"x"},r).get("wrong",""),g.op_config({},{"user":"x"},r).get("wrong","")) for r in(1,3)}; s.out=str(got); s.t("what is wrong in the settings only for administrators","GEHEIM" not in str(got[1]) and got[1][0] and "GEHEIM" in got[3][0])
    S=socket.create_server(("127.0.0.1",0)); M.HOOK_MOST=1
    def drip():
        c,_=S.accept(); c.recv(9999); c.sendall(b"HTTP/1.1 200 OK\r\nX-A: ")
        with M.contextlib.suppress(OSError):
            while True: c.sendall(b"a"); time.sleep(.2)
    threading.Thread(target=drip,daemon=True).start(); M.hook_place=lambda u: (M.urllib.parse.urlsplit(u),S.getsockname()[1],["127.0.0.1"]); t=time.time(); a=M.hook_send({"hook":"http://127.0.0.1/x","sign":"x"},{"type":"test"}); s.out=f"{a} {time.time()-t}"; s.t("receiver that keeps dripping is cut off",time.time()-t<6)
if __name__=="__main__":
    try:
        for n in sys.argv[1:] or [x for x in dir() if x.startswith("z_")]: globals()[n]()
    finally: shutil.rmtree(T,ignore_errors=True)
    print(f"{sum(res)} passed, {len(res)-sum(res)} failed"); sys.exit(not all(res))
