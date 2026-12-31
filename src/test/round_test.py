# Tests the patch round: dates, order of the waves, stopping and choosing, approval, resuming, message, forecast and waiting for users.
import os; os.environ.setdefault("PVU_LANG","nl")
import os,sys,importlib.machinery,importlib.util,http.server,threading
H=os.path.dirname(os.path.abspath(__file__)); exec(open(H+"/cluster_test.py").read().split("def s_extra")[0].replace("os.path.abspath(__file__)",repr(H+"/x")))
os.environ["PATH"]=H+"/ibin:"+H+"/pbin:"+os.environ["PATH"]
MSG=[]
class Hook(http.server.BaseHTTPRequestHandler):
    def do_POST(s): MSG.append(s.rfile.read(int(s.headers["Content-Length"])).decode()); s.send_response(200); s.end_headers()
    def log_message(s,*a): pass
srv=http.server.ThreadingHTTPServer(("127.0.0.1",0),Hook); threading.Thread(target=srv.serve_forever,daemon=True).start(); URL=f"http://127.0.0.1:{srv.server_port}/x"
def mod(s):
    e=s.env(); os.environ.update({k:v for k,v in e.items() if k.startswith("PVU")}); l=importlib.machinery.SourceFileLoader("m"+s.n,PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader(l.name,l)); l.exec_module(m); return m
def hm(d): return time.strftime("%H:%M",time.localtime(time.time()+d))
def cl(name,rond="",**k):
    s=Cl(name,**k); s.rc=0; s.out=""; s.j={}; os.makedirs(s.d+"/etc/systemd/system",exist_ok=True)
    s.toml=lambda r: open(s.d+"/pve/nightshift.toml","w").write(f'notify = "ntfy:{URL}"\nparallel = 4\n[round]\non = true\n{r}\n'); s.toml(rond); return s
def nu(s,M,voor=7200,duur=7200,test=0,**k):       # puts the weekend around now; test = days earlier
    t=time.localtime(time.time()-voor); mon=time.strftime("%Y-%m",t); a=time.strftime("%H:%M",t); b=hm(duur)
    s.toml(f'from = "{a}"\nto = "{b}"\ntest_days = {test}\n'+"".join(f"{x} = {json.dumps(y)}\n" for x,y in k.items())); M.round_state(lambda z:z.update(month=mon,moved={mon:time.strftime("%Y-%m-%d",t)},waves={},finished="",held="",ok=False,told="",since=0,early=0,paused=False)); return mon
def tik(s): p=subprocess.run([sys.executable,PU,"_round"],env=dict(s.env(),PATH=os.environ["PATH"]),capture_output=True,text=True,timeout=90); s.out=p.stdout+p.stderr; s.rc=p.returncode; return s
def rr(s): return [json.load(open(p)) for p in sorted(glob.glob(s.d+"/log/20*/plan.json"))]
W=lambda M: {k:v.get("state") for k,v in M.round_state()["waves"].items()}
def r_dates():
    s=cl("datum"); M=mod(s); A=lambda t: time.mktime(time.strptime(t,"%Y-%m-%d %H:%M")); R=M.Round(); st=M.round_state(); F=lambda x: time.strftime("%Y-%m-%d %H:%M",time.localtime(x))
    t=R.current(st,A("2027-01-05 09:00")); s.t("third weekend, Saturday 22:00 to Sunday 12:00, test on Thursday",[F(t[k]) for k in("begin","end","test","test_end")]==["2027-01-16 22:00","2027-01-17 12:00","2027-01-14 22:00","2027-01-15 06:00"])
    s.t("during the weekend it is still this round, after that the next",R.current(st,A("2027-01-17 11:59"))["month"]=="2027-01" and R.current(st,A("2027-01-17 12:00"))["month"]=="2027-02")
    s.t("month that starts on Saturday, last weekend, leap year",[M.saturday("2027-05",3),M.saturday("2027-01",5),M.saturday("2028-02",5),M.saturday("2027-02",1)]==[15,30,26,6])
    r=mod(cl("ms","after = 4")); Q=lambda m,n: r.patch_saturday(m,n); s.t("first weekend at least so many days after the second Tuesday, also past the month",[Q("2027-01",3),Q("2027-01",4),Q("2027-01",5),Q("2026-12",21)]==[16,16,23,33]); G=r.Round(); t=G.current(r.round_state(),A("2027-02-01 09:00")); G.r["after"]=21; u=G.current(r.round_state(),A("2027-01-01 09:00")); s.t("and the round keeps the name of its month",(t["month"],F(t["begin"]),u["month"],F(u["begin"]))==("2027-02","2027-02-13 22:00","2026-12","2027-01-02 22:00"))
    s.t("skip and move",R.current({**st,"skip":["2027-01"]},A("2027-01-05 09:00"))["month"]=="2027-02" and F(R.current({**st,"moved":{"2027-01":"2027-01-23"}},A("2027-01-05 09:00"))["begin"])=="2027-01-23 22:00")
    t=R.current(st,A("2026-03-01 00:00")); s.t("daylight saving time and turn of the year",F(R.current(st,A("2026-12-28 09:00"))["begin"])=="2027-01-16 22:00" and F(t["begin"])=="2026-03-21 22:00")
    who={w:[1] for w in M.WAVES}; S=lambda x,**k: R.step({**st,**k},who,A(x)); s.t("test evening, waiting, weekend",S("2027-01-14 22:00")[:2]==("run","test") and S("2027-01-14 21:00")[0]=="wait" and S("2027-01-16 10:00",waves={"test":{"state":"ok"}})==("wait",A("2027-01-16 22:00")) and S("2027-01-16 22:00",waves={"test":{"state":"ok"}})[:2]==("run","normal"))
    s.t("test evening missed: test group first in the weekend then",S("2027-01-15 08:00")==("wait",A("2027-01-16 22:00")) and S("2027-01-16 22:01")[:2]==("run","test"))
    s.t("went wrong or no approval yet: the rest does not start",S("2027-01-16 23:00",waves={"test":{"state":"bad"}},held="x")==("hold","x")); s.t("nothing new after the end time",S("2027-01-17 11:58",waves={"test":{"state":"ok"}})==("done",))
    s.t("turned on during the test evening or weekend: do not start right away",S("2027-01-14 23:00",since=A("2027-01-14 22:50"))==("wait",A("2027-01-16 22:00")) and S("2027-01-16 23:00",since=A("2027-01-16 22:50"))==("done",))
    fout=0
    for d in({"week":0},{"from":"9:00"},{"test_days":99},{"mail":"x"},{"hosts":1},{"zomaar":True}):
        try: M.round_check(d)
        except M.Usage: fout+=1
    s.t("wrong settings refused",fout==6)
def r_good():
    s=cl("goed"); s.g(101,"test1",tags="canary"); s.g(102,"web"); s.g(103,"db",node="pve2",tags="important"); s.g(104,"nooit",tags="noupdate"); s.g(105,"uit",status="stopped"); M=mod(s); nu(s,M); MSG.clear(); tik(s); p=rr(s)
    s.t("waves one after another in the right order",[x["round"].split(":")[1] for x in p]==["test","normal","important","hosts"] and all(x["by"]=="patchronde" for x in p) and s.rc==0)
    s.t("everything updated except noupdate",[json.load(open(f"{s.d}/guests/{i}/state.json"))["up"] for i in(101,102,103,104)]==[[],[],[],["a","b"]]); st=M.round_state(); s.t("done and remembered",st["finished"] and st["last"] and st["last"]["bad"]==0)
    s.out=str(MSG); s.t("one message for the whole round",len(MSG)==1 and "IN DEZE VOLGORDE GEPATCHT" in MSG[0] and "Testgroep" in MSG[0] and "Volgende ronde" in MSG[0]); n=len(p); tik(s); s.t("once more: nothing happens",len(rr(s))==n and len(MSG)==1)
    s.pu("round"); s.t("state on the command line",s.rc==0 and "Patchronde" in s.out and "gepland" in s.out)
def r_wrong():
    s=cl("mis"); s.g(101,"test1",tags="canary",state={"up":["a"],"upfail":9}); s.g(102,"web"); M=mod(s); nu(s,M); MSG.clear(); tik(s); U=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]
    s.out+=str(M.round_state()); s.t("test group wrong: the rest stays put",W(M)=={"test":"bad"} and "test1" in M.round_state()["held"] and U(102)==["a","b"]); s.t("one message right away",len(MSG)==1 and "staat stil" in MSG[0]); tik(s); s.t("stays stopped, no second message",len(rr(s))==1 and len(MSG)==1)
    f=s.d+"/guests/101/state.json"; json.dump({"up":["a"]},open(f,"w")); s.pu("round","again"); s.t("chosen again",s.rc==0 and "opnieuw" in s.out); tik(s); s.out+=str(M.round_state()); s.t("try again and then go on",U(101)==[] and U(102)==[] and M.round_state()["finished"])
    s=cl("toch"); s.g(101,"test1",tags="canary",state={"up":["a"],"upfail":9}); s.g(102,"web"); M=mod(s); nu(s,M); tik(s); s.pu("round","go"); tik(s); s.t("go ahead with the rest anyway",json.load(open(s.d+"/guests/102/state.json"))["up"]==[] and M.round_state()["last"]["bad"]==1)
def r_choose():
    s=cl("akkoord"); s.g(101,"test1",tags="canary"); s.g(102,"web"); M=mod(s); nu(s,M,approve=True); MSG.clear(); tik(s); U=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]
    s.t("waits for approval, with a message",U(101)==[] and U(102)==["a","b"] and len(MSG)==1 and "akkoord" in MSG[0]); s.pu("round","ok"); tik(s); s.t("goes on after approval",U(102)==[] and s.rc==0)
    s=cl("pauze"); s.g(102,"web"); M=mod(s); nu(s,M); s.pu("round","pause"); tik(s); s.t("paused: nothing",not rr(s)); s.pu("round","resume"); tik(s); s.t("resumed: yes",len(rr(s))==4 or len(rr(s))==2)
    s=cl("kracht"); s.g(101,"a"); s.g(102,"b"); M=mod(s); mon=nu(s,M); d=s.d+"/log/20260101-000000"; os.makedirs(d); s.pu("run","101"); r=[x for x in sorted(os.listdir(s.d+"/log")) if x[:2]=="20" and x!="20260101-000000"][-1]
    p=json.load(open(f"{s.d}/log/{r}/plan.json")); p["round"]=mon+":normal"; json.dump(p,open(f"{s.d}/log/{r}/plan.json","w")); z=json.load(open(f"{s.d}/log/{r}/state.json")); z.update(done=False,pid=999999); json.dump(z,open(f"{s.d}/log/{r}/state.json","w"))
    M.round_state(lambda q:q["waves"].update(normal={"state":"busy","start":time.time()-60,"since":time.time()-60,"tag":mon+":normal"})); tik(s); p=rr(s); s.out+=str([x.get("round") for x in p])+str(M.round_state()); s.t("node went down: goes on with who was not finished",json.load(open(s.d+"/guests/102/state.json"))["up"]==[] and M.round_state()["last"]["waves"]["normal"]["state"]=="ok" and M.round_state()["last"]["waves"]["normal"]["done"]==["101","102"])
    s=cl("cli"); s.g(101,"a"); s.pu("round","off"); s.t("off, and what is the default is not in the file",s.rc==0 and "on =" not in open(s.d+"/pve/nightshift.toml").read()); s.pu("round"); s.t("state off","staat uit" in s.out); s.pu("round","go"); s.t("choosing is not possible then",s.rc==2)
    e=dict(s.env(),PATH=os.environ["PATH"]); q=lambda *a: (lambda p:(setattr(s,"out",p.stdout+p.stderr),setattr(s,"rc",p.returncode)))(subprocess.run([sys.executable,PU,"round",*a],env=e,capture_output=True,text=True))
    q("on","--week","2","--from","21:30","--approve","on"); x=open(s.d+"/pve/nightshift.toml").read(); s.t("on with options",s.rc==0 and "week = 2" in x and '"21:30"' in x and "approve = true" in x and "parallel = 4" in x); f=s.d+"/etc/systemd/system/nightshift-round.timer"; s.t("timer is ready",os.path.exists(f) and "21:30" in open(f).read()); s.t("a tip without a test group","testgroep" in s.out)
    q("skip"); m1=mod(s).round_state()["skip"]; s.t("skip",s.rc==0 and len(m1)==1); q("unskip"); q("move","2020-01-04"); s.t("moving to the past refused",s.rc==2); q("zomaar"); s.t("unknown word refused",s.rc==2); q("set","--week","9"); s.t("wrong weekend refused and not saved",s.rc==2 and "week = 2" in open(s.d+"/pve/nightshift.toml").read()); q("off"); s.t("timer gone when turned off",not os.path.exists(f))
def r_forecast():
    s=cl("vooruit"); [s.g(100+i,f"m{i}",node="pve1") for i in range(6)]; s.g(110,"laatste",tags="last"); s.g(111,"eerst",tags="canary"); s.pu("check","all"); s.pu("run","all","--preview","--rest-now"); n=len(rr(s))
    s.t("forecast: no run, order is right",s.rc==0 and "er wordt niets gedaan" in s.out and s.out.index("eerst")<s.out.index("m0")<s.out.index("laatste") and "Klaar rond" in s.out and n==1)
    s.pu("run","all","--preview","--rest-now","--until",hm(120)); s.t("end time: who drops out","niet aan de beurt" in s.out); M=mod(s); row=lambda k,**x: {"key":k,"id":int(k),"name":k,"node":"n","kind":"vm","os":"linux","tags":[],"group":[],"s":"up","reboot":False,"u":3,"t":"",**x}
    z=M.forecast([row(str(i)) for i in range(1,5)],{},{"parallel":2},1000); s.t("two at once",[x["start"] for x in z]==[1000,1000,1300,1300]); z=M.forecast([row("1",group=["g"]),row("2",group=["g"])],{},{"parallel":2},0); s.t("twins one after another",[x["start"] for x in z]==[0,300])
    s.t("restart expected",M.expected(row("1",os="windows"),{},True)==(2100,True) and M.expected(row("1"),{},True)==(300,False) and M.expected(row("1"),{"1":([100,90,200],[True])},True)==(100,True) and M.expected(row("1",s="ok",u=0),{},True)==(40,False))
def r_busy():
    s=cl("bezet",osid={"301":"mswindows"}); s.g(301,"rds","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1"]],"users":3}}); s.g(302,"los","pve2"); boot=lambda: open(s.d+"/guests/301/bootid").read() if os.path.exists(s.d+"/guests/301/bootid") else "0"
    s.toml('[x]') if 0 else open(s.d+"/pve/nightshift.toml","w").write('wait_users_max = "1s"\n'); s.pu("run","301","--reboot"); s.t("someone is working: updates yes, restart no",s.r(301)=="ok" and boot()=="0" and "werken nog 3 mensen" in s.j["301"]["msg"] and s.j["301"]["reboot"]); time.sleep(1)
    f=s.d+"/guests/301/state.json"; z=json.load(open(f)); z["win"].update(users=2,weg=1,pend=0,rounds=[["KB2"]]); json.dump(z,open(f,"w")); open(s.d+"/pve/nightshift.toml","w").write('wait_users_max = "1m"\n'); s.pu("run","301","--reboot"); s.t("waits until everyone has left, then restarts",boot()=="1" and s.r(301)=="ok" and "herstart nodig" not in s.j["301"]["msg"] and s.j["301"]["down"]>=0); time.sleep(1)
    z=json.load(open(f)); z["win"].update(users=2,weg=0,pend=1,rounds=[]); json.dump(z,open(f,"w")); s.pu("reboot","301"); s.t("restarting by hand happens at once",boot()=="2"); time.sleep(1); z=json.load(open(f)); z["win"].update(users=2,pend=0,rounds=[["KB3"]]); json.dump(z,open(f,"w")); open(s.d+"/pve/nightshift.toml","w").write('[machines.301]\nwait_users = false\n'); s.pu("run","301","--reboot"); s.t("can be turned off per machine",boot()=="3")
def r_mail():
    s=cl("post"); s.g(101,"test1",tags="canary"); s.g(102,"<b>web</b>",state={"up":["a"],"upfail":9}); M=mod(s); nu(s,M); tik(s); got=[]; real=M.subprocess.run
    class Sub:
        def __getattr__(s,k): return getattr(subprocess,k)
        def run(s,a,**k):
            if a[0].endswith("/sendmail"): got.append(k["input"]); return subprocess.CompletedProcess(a,0)
            return real(a,**k)
    os.makedirs(s.d+"/mailbin",exist_ok=True); open(s.d+"/mailbin/sendmail","w").write("#!/bin/sh\n"); os.chmod(s.d+"/mailbin/sendmail",0o755); os.environ["PATH"]=s.d+"/mailbin:"+os.environ["PATH"]
    M.subprocess=Sub(); import email; st=M.round_state(); st={**st,**st["last"]}; m=M.round_mail(M.Round(),st,st["month"]); M.send_mail("mail:test@example.org",m); e=email.message_from_bytes(got[0]); parts=[p.get_content_type() for p in e.walk()]; s.out=str(parts)
    h=next(p for p in e.walk() if p.get_content_type()=="text/html").get_payload(decode=True).decode(); s.t("mail: text, layout and picture",parts==["multipart/alternative","text/plain","multipart/related","text/html","image/png"] and "cid:nacht" in h and e["To"]=="test@example.org"); s.t("names cannot become html","<b>web</b>" not in h and "&lt;b&gt;web" in h)
    r=sorted(x for x in os.listdir(s.d+"/log") if x[:2]=="20")[-1]; M.send_mail("mail:test@example.org",M.run_mail({**M.filled(M.read_state(M.LOGDIR/r)),"run":r})); s.t("mail after an ordinary run",len(got)==2 and len(got[1])<200000)
    open(H+"/mail.html","w").write(M.mail_html(m)) if os.environ.get("BEWAAR") else 0
def r_through():
    ST=lambda s,i: json.load(open(f"{s.d}/guests/{i}/state.json"))
    s=cl("gadoor"); s.g(101,"t",tags="canary"); [s.g(110+i,f"w{c}",state={"up":["a"],**({"upfail":9} if i==0 else {})}) for i,c in enumerate("abc")]; s.g(120,"db",tags="important"); M=mod(s); nu(s,M); f=s.d+"/pve/nightshift.toml"; x=open(f).read(); open(f,"w").write(x.replace("parallel = 4","parallel = 1\nmax_failures = 1"))
    tik(s); a=[ST(s,i)["up"] for i in(111,112)]; s.pu("round","go"); tik(s); s.t("going on anyway: also for whoever did not get a turn in the wave that stopped",a==[["a"],["a"]] and not any(ST(s,i)["up"] for i in(111,112,120)))
    s=cl("rondepaar"); s.g(110,"dns01",state={"up":["a"],"ports":[22,53]}); s.g(111,"dns02","pve2",state={"up":["a"],"ports":[22,53]}); s.pu("check","all"); s.pu("check","all"); d=ST(s,111); d["ports"]=[22]; json.dump(d,open(f"{s.d}/guests/111/state.json","w"))
    M=mod(s); nu(s,M,hosts=False); tik(s); s.t("one half of a pair is broken: the round leaves the other alone",ST(s,110)["up"]==["a"] and not ST(s,111)["up"])
    s=cl("testuit"); s.g(101,"test1",tags="canary",status="stopped"); s.g(102,"web"); M=mod(s); nu(s,M,hosts=False); MSG.clear(); tik(s); s.t("a test group that was off did not go well, it was skipped",bool(MSG) and "1 machine, overgeslagen" in str(MSG[-1]))
def r_rest():
    D=lambda n: time.strftime("%Y-%m-%d",time.localtime(time.time()+n*86400)); TF=lambda s: s.d+"/pve/nightshift.toml"; val=lambda s,M: M.toml(open(TF(s)).read()).get("pause")
    s=cl("allespauze"); s.g(102,"web"); M=mod(s); nu(s,M); s.pu("pause","--why","kerst; druk\nte"); s.t("pause until someone resumes, with a reason",s.rc==0 and val(s,M)==D(0)+".. kerst druk te" and "tot iemand hervat (kerst druk te)" in s.out)
    MSG.clear(); tik(s); v=M.round_view(); s.t("the round waits, without a message and without a date",not rr(s) and not MSG and v["state"]=="paused" and v["rest"]=={"until":None,"why":"kerst druk te"}); e=""
    try: M.round_act("test")
    except M.Usage as x: e=str(x)
    s.t("the test group cannot begin either",("gepauzeerd" in e)); L=[json.loads(x) for x in open(s.d+"/log/web.log")]; s.t("in the log with who",L[-1]["who"]==(os.environ.get("SUDO_USER") or "root") and L[-1]["what"].startswith("cluster gepauzeerd"))
    s.pu("run","102","--plain"); s.t("by hand it works, and says that the cluster is paused",s.r(102)=="ok" and "met de hand gestart" in s.out); n=len(rr(s)); MSG.clear(); p=lambda *a: subprocess.run([sys.executable,PU,*a],env=dict(s.env(),PATH=os.environ["PATH"],INVOCATION_ID="1"),stdin=subprocess.DEVNULL,capture_output=True,text=True)
    z=p("run","102"); s.out=z.stdout+z.stderr; s.t("a schedule does nothing",z.returncode==0 and "er is niets gedaan" in z.stdout and len(rr(s))==n and not MSG); z=p("check","102"); s.t("checks go on",len(rr(s))==n+1)
    for by in("planning","api!x"):
        try: M.roll_begin(["pve2"],by=by); e=""
        except M.Usage as x: e=str(x)
        s.t(f"no host restarts by itself ({by})","gepauzeerd" in e)
    s.pu("resume"); s.t("resumed on the same day: nothing is left of it",s.rc==0 and val(s,M) is None); s.pu("resume"); s.t("resuming twice is said",s.rc==2 and "niet gepauzeerd" in s.out)
    f=open(TF(s)).read(); put=lambda x: open(TF(s),"w").write(f'pause = "{x}"\n'+f); put(f"{D(-90)}..{D(-80)};{D(-3)}..{D(4)} vakantie;{D(20)}..{D(30)}"); s.pu("resume"); s.t("resume closes this period, keeps the planned one and tidies up",val(s,M)==f"{D(-3)}..{D(-1)} vakantie;{D(20)}..{D(30)}")
    s.pu("pause",D(2)); s.pu("pause",D(1),"--why","x"); s.t("another date replaces it",val(s,M).split(";")[1]==f"{D(0)}..{D(1)} x"); s.pu("pause",D(-1)); s.t("a day that is over is refused",s.rc==2); s.pu("resume")
    put("2020-01-01.."); R=M.Round(); t=R.current(M.round_state()); s.t("open end: the round has a date again as soon as it is over",t["begin"]>time.time())
    put(f"{D(0)}.."); F=M.follow=M.Follow(None); K=[]; M.round_kick=lambda: K.append(1); M.home_node=lambda: None; M.Follow.ahead=lambda *a: True; F.step(); a=len(K); open(TF(s),"w").write(f); F.step(); F.step(); s.t("resumed on another node: the round goes on by itself, once",(a,len(K))==(0,1))
    open(s.d+"/etc/nightshift.toml","w").write('pause = "2020-01-01..2020-01-02"\n') if M.config_files()[1]==M.Path(s.d+"/etc/nightshift.toml") else None; s.pu("pause"); s.t("a period of the node itself would hide it: refused",s.rc==2 and "eigen rustperiode" in s.out)
def r_approve():
    s=cl("verweg"); s.g(101,"t",tags="canary"); s.g(102,"web"); M=mod(s); nu(s,M,approve=True); kick=[]; M.round_kick=lambda: kick.append(1); t=M.Round().current(M.round_state())
    def is_(state="ok",done=("101",),bad=(),**k): M.round_state(lambda z: z.update({"month":t["month"],"waves":{"test":{"state":state,"done":list(done),"bad":list(bad),"left":[],"runs":["x"]}},"held":"","ok":False,"okay":None,"told":"wacht op akkoord",**k}))
    def no(*a):
        try: return M.round_approve(*a) and ""
        except M.Usage as e: return str(e)
    good={"state":"ok","ok":1,"failed":0}; is_(); s.st=None; s.j={}; s.rc=0
    z=[no("2020-01",good,"x"),no(t["month"],{**good,"ok":2},"x")]; s.out=str(z); s.t("approving from a distance: only this month, and only what somebody looked at","andere maand" in z[0] and "intussen anders" in z[1] and not M.round_state()["ok"] and not kick)
    a=no(t["month"],good,"Jan Jansen (noted by bo)"); st=M.round_state(); s.out=str((a,st)); s.t("the right one counts, with the name as it was given",a=="" and st["ok"] and (st["okay"]["by"],st["okay"]["via"])==("Jan Jansen (noted by bo)","business") and kick and M.round_view()["okay"]["by"][:3]=="Jan" and "vraagt nu niet" in no(t["month"],good,"y"))
    M.round_state(lambda z: z["waves"]["test"].update(bad=["104"])); st=M.round_state(); s.t("another result afterwards: it lapses, and the message goes again",not st["ok"] and st["okay"] is None and st["told"]=="" and M.Round().asks(st,t,time.time()))
    M.round_act("ok",by="jan@pve"); M.round_state(lambda z: z["waves"]["test"].update(bad=[],done=["101","104"])); st=M.round_state(); s.t("given on the cluster: counts for the whole round",st["ok"] and (st["okay"]["by"],st["okay"]["via"])==("jan@pve","cluster"))
    is_(); no(t["month"],good,"anna"); M.round_state(lambda z: z.update(held="gewoon ging mis")); M.round_act("go",by="jan@pve"); M.round_state(lambda z: z["waves"]["test"].update(bad=["104"])); st=M.round_state(); s.out=str(st); s.t("going on anyway keeps who approved, and then it counts for the whole round",st["ok"] and st["okay"]["by"]=="anna")
    is_(ok=True,okay=None); M.round_act("ok"); s.t("approved by an older version: still approved, nobody made up",M.round_state()["ok"] and M.round_state()["okay"] is None)
    M.round_state(lambda z: z.update(month="",waves={},ok=False)); s.pu("round","ok"); s.pu("round"); s.t("and the command shows who approved","Akkoord van CLI, " in s.out); s.t("on the command line, beforehand",M.round_state()["ok"] and M.round_state()["okay"]["by"]=="CLI")
def r_other_work():
    s=cl("anderwerk"); s.g(101,"t",tags="canary"); s.g(102,"web"); M=mod(s); M.round_kick=M.round_sync=lambda *a: None; good={"state":"ok","ok":1,"failed":0}
    def yes(copies="",by="piet",act=None,**k):
        mon=nu(s,M,voor=-86400,approve=True,**k); M.round_state(lambda z: z.update(month=mon,copies=copies,okay=None,waves={"test":{"state":"ok","done":["101"],"bad":[],"left":[],"runs":["x"]}}))
        (M.round_act("ok",by="jan@pve") if act else M.round_approve(mon,good,by)); return M.round_now(M.load_config())[3]["ok"]
    def now(): return M.round_now(M.load_config())[3]["ok"],M.link_round(M.load_config(),time.time())[0]["asks"]
    a=yes(rehearse=True); b=now(); M.rehearsals_set(False); c=now(); s.st=None; s.j={}; s.rc=0; s.out=str((a,b,c)); s.t("approved with copies looked at, and then Business switches that off: somebody has to look again",(a,b,c)==(True,(True,False),(False,True)))
    M.round_kick=lambda: None; M.round_approve(M.round_state()["month"],good,"anna"); d=now(); s.out=str(d); s.t("and can approve it as it is now",d==(True,False) and M.round_state()["okay"]["by"]=="anna")
    out=[]
    for k,v in (("hosts",False),("snapshot",True),("reboot",False),("extras",True)): yes(); M.settings_write(lambda x,k=k,v=v: {"round":{**x["round"],k:v}}); out.append(now())
    s.out=str(out); s.t("another way of working lapses it as well",out==[(False,True)]*4)
    yes(); M.settings_write(lambda x: {"round":{**x["round"],"mail":"waves"}}); a=now(); M.round_state(lambda z: z.update(moved={k:time.strftime("%Y-%m-%d",time.localtime(time.time()+9*86400)) for k in z["moved"]})); b=now(); s.out=str((a,b)); s.t("who gets which mail is no other work, another day is",a==(True,False) and b==(False,True))
    yes(act=1); M.settings_write(lambda x: {"round":{**x["round"],"hosts":False}}); a=now(); s.out=str(a); s.t("approval on the cluster itself counts for the whole round, as before",a==(True,False))
    yes(); M.round_state(lambda z: z["okay"].pop("work")); M.settings_write(lambda x: {"round":{**x["round"],"hosts":False}}); a=now(); s.t("and so does one that was given to an older version",a==(True,False))
    mon=nu(s,M,approve=True); M.round_state(lambda z: z.update(copies="",okay=None,waves={"test":{"state":"ok","done":["101"],"bad":[],"left":[],"runs":["x"]}})); M.round_approve(mon,good,"piet"); M.settings_write(lambda x: {"round":{**x["round"],"snapshot":True}}); MSG.clear(); tik(s)
    U=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]; st=M.round_state(); s.out+=str((U(102),st["ok"],MSG)); s.t("the round itself waits too, and says so",U(102)==["a","b"] and not st["ok"] and len(MSG)==1 and "akkoord" in MSG[0])
def r_name():
    s=cl("naam"); s.g(101,"t",tags="canary"); s.g(102,"web"); M=mod(s); M.round_kick=M.round_sync=lambda *a: None; got=[]
    for act in("ok","go"):
        mon=nu(s,M,voor=-86400,approve=True); M.round_state(lambda z: z.update(month=mon,copies="",okay=None,waves={"test":{"state":"ok","done":["101"],"bad":[],"left":[],"runs":["x"]}})); M.round_approve(mon,{"state":"ok","ok":1,"failed":0},"piet")
        M.settings_write(lambda x: {"round":{**x["round"],"hosts":False}}); act=="go" and M.round_state(lambda z: z.update(held="x")); M.round_act(act,by="jan@pve"); z=M.round_state(); got.append((z["ok"],z["okay"]["by"],z["okay"]["via"]))
    s.out=str(got); s.t("approved here after the one from a distance lapsed: in the name of who did it here",got==[(True,"jan@pve","cluster")]*2)
def r_older():
    s=cl("ouderegolf"); s.g(101,"t",tags="canary",status="stopped"); s.g(102,"web"); M=mod(s); nu(s,M,hosts=False); U=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]; w={"done":[],"bad":[],"left":[],"why":"staat uit","runs":["20261229-220000"],"start":1,"end":2}
    M.round_state(lambda z: z["waves"].update(test={**w,"state":"none"})); tik(s); st=M.round_state(); s.out+=str(st); s.t("Nightshift was updated after the evening of the test group, which did not take part: the rest waits as well",U(102)==["a","b"] and st["held"]=="de testgroep deed niet mee: staat uit")
    s=cl("ouderelaat"); s.g(101,"t",tags="canary"); s.g(102,"web"); M=mod(s); nu(s,M,hosts=False); M.round_state(lambda z: z["waves"].update(test={**w,"state":"ok","left":["101"],"why":""})); tik(s); r=[x["round"].split(":")[1] for x in rr(s)]; s.out+=str(r); s.t("and one that had no turn then goes first",r==["test","normal"])
def r_need():      # what the message says when not all is well after all
    ST=lambda s,k,**v:(lambda f,d:(d.update(v),json.dump(d,open(f,"w"))))(f"{s.d}/guests/{k}/state.json",json.load(open(f"{s.d}/guests/{k}/state.json"))); GOOD="niets dat je hoeft te doen"
    def pair(name,tag=""):
        s=cl(name); open(s.d+"/pve/nightshift.toml","w").write(f'notify = "ntfy:{URL}"\n'); [s.g(k,n,no,tags=tag,state={"up":["a"],"ports":[22,53]}) for k,n,no in((110,"dns01","pve1"),(111,"dns02","pve2"))]
        s.pu("check","all"); s.pu("check","all"); ST(s,111,ports=[22]); return s
    s=pair("paarstuk"); ST(s,111,up=[]); MSG.clear(); s.pu("run","all"); s.out+=str(MSG); s.t("the other of a pair is broken: skipped, and the message says so",s.r(110)=="skipped" and s.j["110"]["msg"].startswith("niet aangeraakt, want dns02 mist poort 53") and len(MSG)==1 and GOOD not in MSG[0] and "dns01" in MSG[0] and "mist poort 53" in MSG[0])
    M=mod(s); f=M.mail_facts({"110":s.j["110"]},M.inventory()[1]); s.out=str(f["need"]); s.t("the round says it too",len(f["need"])==1 and GOOD not in M.verdict_line(f)[1])
    s.t("skipped on purpose stays quiet",not M.stuck({"result":"skipped","msg":"niet aangeraakt, want dit is een firewall"}) and not M.stuck({"result":"skipped","msg":"staat uit"}))
    s=pair("paarlaatst","last"); s.pu("run","all"); s.t("tag last: the broken one of the pair really goes first",s.r(111)=="ok" and s.r(110)=="skipped" and s.j["110"]["end"]>=s.j["111"]["end"])
    s=cl("repo"); toml=lambda x="": open(s.d+"/pve/nightshift.toml","w").write(f'notify = "ntfy:{URL}"\n{x}'); toml(); s.g(101,"web",state={"up":[]}); s.g(102,"db",state={"up":[]}); L=s.d+"/guests/101/etc/apt/sources.list"; goed="deb http://deb.debian.org/debian trixie main\n"; open(L,"w").write(goed)
    MSG.clear(); s.pu("run","all"); s.out+=str(MSG); s.t("all is well: said so",len(MSG)==1 and GOOD in MSG[0])
    open(L,"w").write(goed+"deb http://stuk.example/debian-security trixie-security main\n"); MSG.clear(); s.pu("run","all"); s.out+=str(MSG); s.t("a repo that does not answer: not all is up to date",s.r(101)=="uptodate" and len(MSG)==1 and "1 van 2 machines is bij" in MSG[0] and GOOD not in MSG[0] and "0 bijgewerkt, 1 was al bij" in MSG[0] and "repo bestaat niet" in MSG[0] and "web" in MSG[0])
    toml('notify_when = "problems"\n'); MSG.clear(); s.pu("run","all"); s.out=str(MSG); s.t("messages only about problems: this is one",len(MSG)==1); open(L,"w").write(goed); MSG.clear(); s.pu("run","all"); s.out=str(MSG); s.t("and quiet once it answers again",not MSG)
if __name__=="__main__":
    try:
        for n in sys.argv[1:] or [x for x in dir() if x.startswith("r_")]: globals()[n]()
    finally: shutil.rmtree(T,ignore_errors=True)
    print(f"{sum(res)} passed, {len(res)-sum(res)} failed"); sys.exit(not all(res))
