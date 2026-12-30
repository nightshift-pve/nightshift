# Does every option do what the screen promises? The points from going through all options, each with a run in the simulated cluster.
import os; os.environ.setdefault("PVU_LANG","nl")
import http.server,importlib.machinery,importlib.util,json,re,subprocess,sys,threading,time
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/round_test.py").read(); exec(compile(c[:c.index("def r_dates():")].replace("os.path.abspath(__file__)",repr(H+"/x")),"ronde","exec")); sys.dont_write_bytecode=True
G=lambda s,i: json.load(open(f"{s.d}/guests/{i}/state.json"))
def C(naam,toml="",**kw): s=Cl("b-"+naam,**kw); s.rc=0; s.out=""; s.j={}; open(s.d+"/pve/nightshift.toml","w").write(f'notify = "ntfy:{URL}"\n'+toml); return s
A=lambda t: time.mktime(time.strptime(t,"%Y-%m-%d %H:%M")); F=lambda x: time.strftime("%Y-%m-%d %H:%M",time.localtime(x))
def b_report():
    s=C("bkmis",'backup_first = true\nnotify_when = "problems"\n'); s.c["dumpfail"]=1; s.save(); s.g(101,"alfa"); s.g(102,"beta",state={"up":[]}); MSG.clear(); s.pu("run","all")
    s.t("backup fails: counts as failed, with a message and exit code",s.r(101)=="failed" and G(s,101)["up"]==["a","b"] and s.rc==1 and len(MSG)==1 and "alfa" in MSG[0] and "backup mislukt" in MSG[0])
    s=C("opslag",'backup_first = true\nbackup_storage = "nergens"\n'); s.g(101,"a"); s.pu("run","101"); s.t("storage that does not exist: it says so",s.r(101)=="failed" and "backupopslag nergens is er niet" in s.j["101"]["msg"])
    s=C("stil",'notify_when = "problems"\n'); s.g(101,"alfa"); s.g(201,"stom","pve1","vm"); s.c["deadagent"]=[201]; s.save(); MSG.clear(); s.pu("run","all"); s.out+=str(MSG); s.t("whoever does not respond is in the message",s.r(201)=="skipped" and len(MSG)==1 and "stom" in MSG[0] and "1 van 2 machines is bij" in MSG[0])
    M=mod(s); MSG.clear(); s.pu("check","all"); s.t("but not after every check",not MSG)
def b_at_once():
    was=os.environ["PVU_LANG"]
    for taal,woord in(("nl","er loopt al een run"),("en","is already active on node")):
        s=C("tegelijk"+taal); s.g(101,"a"); f=s.d+"/guests/101/state.json"; x=json.load(open(f)); json.dump(dict(x,slow=8),open(f,"w")); M=mod(s); D=M.Doer(); inv=M.inventory()[1]; spec={"act":"check","pick":["101"],"os":[],"nodes":[],"flags":[],"remove":[],"parallel":None}
        L=s.d+"/pve/pve-update.lock"; los=subprocess.Popen([sys.executable,PU,"check","101"],env=s.env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); [time.sleep(.1) for _ in range(100) if not os.path.exists(L+"/owner")]; os.environ["PVU_LANG"]=taal; s.pu("check","101"); os.environ["PVU_LANG"]=was; los.wait()
        s.t(f"at once ({taal}): the run says one is already active",s.rc and woord in s.out)
        zin=s.out.strip().splitlines()[-1]; M.lock_held=lambda n: False
        def begin(*a,**k): raise M.Deny(re.sub(r"^(Fout|Mislukt|Error|Failed): ","",zin),409)
        D.begin=begin; a=D.do_start({"spec":spec,"queue":True},"root@pam",inv); s.t(f"at once ({taal}): just too late goes into the queue",a.get("queued")==1 and len(M.read_queue()["items"])==1)
        q=M.read_queue(); q["items"][0]["user"]="root@pam"; D.save_queue(q); M.role_of=lambda u:3; D.queue_step(); s.t(f"at once ({taal}): waiting task stays",len(M.read_queue()["items"])==1)
        q=M.read_queue(); q["items"]=[]; D.save_queue(q)
        try: D.do_start({"spec":spec},"root@pam",inv); w=None
        except M.Deny as e: w=e.code
        s.t(f"at once ({taal}): without a queue simply the reason",w==409 and not M.read_queue()["items"])


def b_round():
    s=C("rtijd"); M=mod(s); st=M.round_state(); R=lambda toml: (open(s.d+"/pve/nightshift.toml","w").write(toml),M.Round())[1]; now=A("2027-01-05 09:00")
    t=R('[round]\nfrom = "08:00"\nto = "17:00"\n').current(st,now); s.t("the end is always on Sunday",F(t["begin"])=="2027-01-16 08:00" and F(t["end"])=="2027-01-17 17:00")
    t=R('pause = "2027-01-10..2027-01-24"\n').current(st,now); s.t("rest period: first weekend after it",F(t["begin"])=="2027-01-30 22:00" and t["month"]=="2027-01")
    t=R('pause = "2027-01-17..2027-01-17"\n').current(st,now); s.t("also if only the Sunday falls in it",F(t["begin"])=="2027-01-23 22:00")
    r=R('pause = "2027-01-10..2027-03-10"\n'); t=r.current(st,now); s.t("long rest period: one round, not three",F(t["begin"])=="2027-03-20 22:00" and r.current({**st,"finished":t["month"]},A("2027-03-21 12:00"))["month"]=="2027-04")
    who={w:[1] for w in M.WAVES}; r=R("[round]\napprove = true\n"); S=lambda x,**k: r.step({**st,**k},who,A(x)); s.t("ask for approval as soon as the test group is done",S("2027-01-15 01:00",waves={"test":{"state":"ok"}})==("hold","wacht op akkoord") and S("2027-01-15 01:00",waves={"test":{"state":"ok"}},ok=True)==("wait",A("2027-01-16 22:00")) and S("2027-01-14 21:00")[0]=="wait")
    s=cl("b-geenakkoord"); s.g(101,"test1",tags="canary"); s.g(102,"web"); M=mod(s); nu(s,M,approve=True); tik(s); MSG.clear(); M.Round().finish(M.round_state()["month"]); s.out=str(MSG); s.t("no approval given: the message says so",len(MSG)==1 and "Er kwam geen akkoord" in MSG[0])
def b_wave():
    s=cl("b-sec"); s.g(102,"web"); M=mod(s); nu(s,M); x=open(s.d+"/pve/nightshift.toml").read(); open(s.d+"/pve/nightshift.toml","w").write("security_only = true\nreboot = \"if-needed\"\n"+x); tik(s); s.out+=str(M.round_state()); w=M.round_state()["last"]["waves"]
    s.t("hosts skip with security only: the wave says so",w["hosts"]["state"]=="none" and "aparte beveiligingsupdates" in w["hosts"]["why"]); v=M.round_view(); s.t("what is on in Settings already is visible",v["always"]==["reboot"])
def b_end():
    s=C("eind"); s.g(101,"a"); M=mod(s); t=A("2027-01-05 23:30"); s.t("end time belongs to the moment of the task",F(M.clock_after("05:00",t))=="2027-01-06 05:00" and F(M.clock_after("23:45",t))=="2027-01-05 23:45")
    d=s.d+"/pve/pve-update.lock"; p=subprocess.Popen([sys.executable,"-c","import time; time.sleep(30) # nightshift"]); os.makedirs(d); open(d+"/owner","w").write(json.dumps({"node":"pve1","pid":p.pid,"run":"x","time":time.time(),"start":M.ClusterLock.starttime(p.pid) if hasattr(M.ClusterLock,"starttime") else None}))
    q=subprocess.run([sys.executable,PU,"run","101","--plain","--until","05:00"],env=dict(s.env(),PVU_BY="planning",PVU_ENDS=str(time.time()+1)),capture_output=True,text=True,timeout=40); p.kill(); p.wait(); s.out=q.stdout+q.stderr; s.t("passed while waiting: nothing done",q.returncode and "eindtijd ging voorbij" in s.out and G(s,101)["up"]==["a","b"])
def b_test():
    s=C("tg","test_days = 2\n"); s.g(101,"proef",tags="canary",status="stopped"); s.g(102,"web"); s.pu("check","all"); MSG.clear(); s.pu("run","all"); s.out+=str(MSG); s.t("test group cannot: the rest waits, and that is said",s.r(102)=="skipped" and "proef deed niet mee" in s.j["102"]["msg"] and "web" in MSG[0])
    M=mod(s); r={m["key"]:m for m in M.machines(M.Runs().all())[2]}["102"]; s.t("whoever waits stays readable",r["s"]=="up" and r["u"]==2)
    s=C("terug","auto_rollback = true\nno_safety_net = \"continue\"\n",nosnap=[101]); s.g(101,"a",backup=None); s.pu("run","101"); s.t("rolling back not possible: warning beforehand",any("terugdraaien kan hier niet" in w for w in s.j["101"]["warnings"]))
def b_cmk():
    s=C("cmk"); M=mod(s); r=dict(key="1",id=1,name="a",kind="vm",os="linux",tags=[],s="no",t="staat uit",at=time.time(),u=0,why="",reboot=False,backup=None); c={**M.CMK}
    s.t("Checkmk: a machine that is off is not an unknown",M.services({**c,"stopped":True},r,time.time())[0][:1]==(0,) and M.services({**c,"stopped":True,"unreadable":False},r,time.time()) and M.services({**c,"stopped":False},r,time.time())==[])
def b_mail():
    s=C("tel"); s.g(101,"a",state={"up":[],"reboot":1}); os.makedirs(s.d+"/guests/101/var/run"); open(s.d+"/guests/101/var/run/reboot-required","w").close(); s.g(102,"b",state={"up":[]}); s.g(103,"c",status="stopped"); s.pu("check","all"); MSG.clear(); s.pu("reboot","all"); s.out+=str(MSG); s.t("only count what really restarted",len(MSG)==1 and "1 machine herstart" in MSG[0])
def b_cli():
    s=C("cli"); s.g(101,"a"); os.makedirs(s.d+"/etc/systemd/system")
    for a in(("check","101","--preview"),("repair","101","--security-only"),("repair","101","--extras","docker"),("repair","101","--remove","salt")): s.pu(*a); s.t("refused: "+" ".join(a),s.rc==2)
    e=dict(s.env(),PATH=H+"/ibin:"+s.env()["PATH"]); q=lambda *a: (lambda p:(setattr(s,"out",p.stdout+p.stderr),setattr(s,"rc",p.returncode)))(subprocess.run([sys.executable,PU,"timer",*a],env=e,capture_output=True,text=True))
    q("06:00","check","all"); q("03:00","run","all"); q(); s.t("adding a schedule leaves the check in place","06:00" in s.out and "03:00" in s.out); q("04:00","run","all"); q(); s.t("same task: new time","04:00" in s.out and "03:00" not in s.out and "06:00" in s.out)
    for a in(("05:00","run","all","--until","25:00"),("05:00","run","all","--extras","onzin"),("05:00","run","bestaatniet")): q(*a); s.t("mistake reported right away: "+" ".join(a),s.rc==2)
def b_hold():
    s=C("hold",'hold = ["pve-manager"]\nremove = ["telnet"]\n'); f=s.d+"/hosts/pve2/state.json"; z=json.load(open(f)); z.update(pkgs=["pve-manager","telnet"],manual=["pve-manager","telnet"]); json.dump(z,open(f,"w")); s.pu("run","host:pve2"); s.out+=str(s.calls("role=host")); s.t("holding applies on a host too",any("hold=pve-manager " in x and "drop= " in x for x in s.calls("role=host")) and not os.path.exists(s.d+"/log/software.json") and s.r("host:pve2") in("ok","uptodate"))
def b_pair():
    # what the window says before a run, from what is already known
    s=C("paarvooraf"); s.g(101,"dns01"); s.g(102,"dns02","pve2",extra="onboot: 1\n"); s.g(103,"los"); [s.g(110+i,f"web0{i+1}") for i in range(3)]; s.g(120,"a",tags="group-x"); s.g(121,"b","pve3",tags="group-x"); s.pu("check","all"); M=mod(s)
    def zie(keys,**weet):
        json.dump(weet,open(s.d+"/log/tweelingen.json","w")); inv,rows=M.machines(M.Runs().all())[1:]; x=M.pair_trouble(rows,inv,set(keys)); s.out=str(x); return [(p["key"],p["by"],p["why"]) for p in x]
    day=time.strftime("%d-%m"); weg={"since":time.time(),"miss":"mist poort 53"}
    s.t("all is well: nothing to say",zie(["101","102","103","110"])==[]); s.t("the other one is broken",zie(["101","103"],**{"102":weg})==[("101","dns02","mist poort 53 sinds "+day)])
    s.t("the broken one itself can go",zie(["102"],**{"102":weg})==[]); s.t("three in a row, one broken: another one is left",zie(["110"],**{"111":weg})==[] and zie(["110"],**{"111":weg,"112":weg})!=[])
    s.t("written down by an older version: no half sentence",zie(["101"],**{"102":{"since":1}})==[])
    s.c["nodes"]["pve3"]["online"]=0; s.members(); s.t("the other one is on a host that is gone",zie(["120"])==[("120","b","staat op pve3, en die is offline")])
def b_many():
    s=C("uitaan"); s.g(101,"a"); s.g(102,"b",status="stopped"); os.environ["PVU_POWERWAIT"]="0.02"; s.pu("power","restart","101"); k=[x.split("status/")[1].split()[0] for x in s.calls("pvesh create") if "status/" in x]; s.t("off and on again",k==["shutdown","start"] and open(s.d+"/status/101").read()=="running" and s.rc==0)
    s.t("checked right after that",s.calls("status/start") and s.r(101)=="ok" and s.st["mode"]=="check")
    s.g(103,"c",status="stopped"); s.pu("power","on","102","103"); s.t("turning on: both checked in one go",s.rc==0 and set(s.j)=={"102","103"} and s.st["mode"]=="check")
    s.c["doof"]=[101]; s.save(); s.pu("power","restart","101"); s.t("does not shut down: stays on, with a reason",s.rc==1 and open(s.d+"/status/101").read()=="running" and "sluit zelf niet af" in s.out)
    M=mod(s); D=M.Doer(); inv=M.inventory()[1]; got=[]; M.set_tags=lambda g,t: got.append((g["key"],t)) or ""; a=D.do_tag({"keys":["101","102"],"tag":"noupdate","on":True},"root@pam",inv); s.t("tag on several machines at once",sorted(k for k,_ in got)==["101","102"] and "a (101), b (102)" in a["audit"])
    I=[{"key":k,"id":int(k),"name":n,"kind":"lxc","node":"pve1","rawtags":r,"tags":[x.lower() for x in r]} for k,n,r in (("1","Primary-DNS.lan",["Prod"]),("2","secondary-dns",[]),("3","c",["group-primary-dns"]),("4","d",["group-x"]),("5","e",[]))]+[{"key":"host:h","id":None,"name":"h","kind":"host","node":"h","rawtags":[],"tags":[]}]
    def paar(**q):
        got.clear()
        try: return D.do_pair(q,"root@pam",I)["audit"],sorted(got)
        except M.Deny as e: return e.code if hasattr(e,"code") else e.args[-1],sorted(got)
    r=[paar(keys=["1","2"],on=True),paar(keys=["4","5"],on=True),paar(keys=["3","5"],on=False,tag="group-primary-dns")]; s.out+=str(r)
    s.t("a pair gets a tag of its own, an existing one is joined, and other tags stay",r[0][1]==[("1",["Prod","group-primary-dns-2"]),("2",["group-primary-dns-2"])] and r[1][1]==[("5",["group-x"])] and r[2][1]==[("3",[])] and r[0][0]=="nooit samen: Primary-DNS.lan, secondary-dns (group-primary-dns-2)")
    r=[paar(**q)[1] for q in({"keys":["1"],"on":True},{"keys":["1","1"],"on":True},{"keys":["1","host:h"],"on":True},{"keys":["1","9"],"on":True},{"keys":"12","on":True},{"keys":["3"],"on":False,"tag":"Prod"},{"keys":["1"],"on":False,"tag":"group-x"},{"keys":["3"]},{"on":True})]; s.t("nonsense about pairs is refused",not any(r))
    s=C("samenuit"); [s.g(100+i,f"m{i}") for i in range(1,7)]; s.pu("check","all"); M=mod(s); D=M.Doer(); D.launch=lambda argv,*a,**k: s.pu(*argv) or "x"; K=[str(100+i) for i in range(1,7)]; n=len(s.calls("pvesh create")); D.do_power({"keys":K,"doe":"uit"},"root@pam",M.inventory()[1])
    st=[x.split("status/")[1].split()[0] for x in s.calls("pvesh create")[n:] if "status/" in x]; s.t("turning off six: all six off, nothing on again, no check",st==["shutdown"]*6 and all(open(f"{s.d}/status/{k}").read()=="stopped" for k in K) and all(r["t"]=="staat uit" and not r.get("chk") for r in M.machines(M.Runs().all())[2] if r["key"] in K) and len(glob.glob(s.d+"/log/20*"))==1)
    s=C("uitaan2"); s.g(101,"a"); s.g(102,"b"); M=mod(s); D=M.Doer(); inv=M.inventory()[1]
    fout=0
    for q in({"keys":[]},{"keys":["host:pve1"]},{"keys":["101","999"]},{"keys":"101"}):
        try: D.do_tag({**q,"tag":"noupdate","on":True},"root@pam",inv)
        except M.Deny: fout+=1
    s.t("unknown machines refused",fout==4)
if __name__=="__main__":
    for g in sys.argv[1:] or [k for k in dict(globals()) if k[:2]=="b_"]:
        try: globals()[g]()
        except Exception as e: import traceback; traceback.print_exc(); res.append(False); print("  FAIL",g,e)
    print(f"{sum(res)} passed {len(res)-sum(res)} failed"); srv.shutdown()
    if all(res): shutil.rmtree(T)
    sys.exit(not all(res))
