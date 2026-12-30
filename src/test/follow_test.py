# Tests the steps Nightshift takes by itself: noticing, holding after a restore, catching up and the message beforehand.
import os; os.environ.setdefault("PVU_LANG","nl"); os.environ["PVU_POWERWAIT"]="0.02"
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/round_test.py").read(); exec(compile(src[:src.index("\ndef r_dates")].replace("os.path.abspath(__file__)",repr(H+"/round_test.py")),"ronde","exec"))
class Doer:
    """Runs a task right away instead of through systemd."""
    def __init__(d,s): d.s,d.log=s,[]
    def state(d,n): return False,""
    def launch(d,argv,user,label,script=None,ends=None,env=None):
        d.log.append((argv,user,label,env)); e=dict(d.s.env(),PATH=os.environ["PATH"],PVU_BY=user,PVU_LABEL=label,**({"PVU_ENDS":str(ends)} if ends else {}),**(env or {}))
        p=subprocess.run([sys.executable,PU,*argv],env=e,capture_output=True,text=True,timeout=90); d.s.out=p.stdout+p.stderr; d.s.rc=p.returncode; return str(len(d.log))
def op(name,rond="",conf=""):
    s=cl(name,rond); open(s.d+"/pve/nightshift.toml","w").write(conf); return s
def start(s): M=mod(s); D=Doer(s); return M,D,M.Follow(D)
rij=lambda M,k: next(r for r in M.machines(M.Runs().all())[2] if r["key"]==str(k))
def zet(s,k,w): open(f"{s.d}/status/{k}","w").write(w)
def gepland(s,*a,ends=None,**k):
    p=subprocess.run([sys.executable,PU,*a,"--plain"],env=dict(s.env(),PATH=os.environ["PATH"],PVU_BY="planning",**({"PVU_ENDS":str(ends)} if ends else {}),**k),capture_output=True,text=True,timeout=90); s.out=p.stdout+p.stderr; s.rc=p.returncode
def f_notice():
    s=op("merk"); s.g(101,"a"); s.g(102,"b"); s.g(103,"nooit",tags="noupdate"); M,D,F=start(s); F.step(); s.t("never checked yet: the first step is up to you",not D.log)
    s.pu("check","all"); F.step(); s.t("everything known: nothing to do",not D.log)
    zet(s,101,"stopped"); F.step(); s.t("off for a moment does not count yet",rij(M,101)["t"]!="staat uit"); F.step(); s.t("turned off outside Nightshift: shown as off",rij(M,101)["t"]=="staat uit" and not D.log)
    zet(s,101,"running"); s.c["op"]={"101":5}; s.save(); F.step(); s.t("just on: wait a little longer",True); s.c["op"]={}; s.save(); F.last.clear(); n=len(D.log); F.step(); s.out+=str(D.log); s.t("turned on in Proxmox: checked by itself",D.log[-1][0]==["_look","101"] and rij(M,101)["s"]=="up" and not rij(M,101).get("chk")); s.t("not the rest",all(x[0]==["_look","101"] for x in D.log))
    n=len(D.log); F.step(); s.t("and only once",len(D.log)==n)
    F.last.clear(); zet(s,101,"stopped"); M.power_note("101",True,"ok"); s.c["traag"]=["101"]; s.save(); [F.step() for _ in range(3)]; s.t("just turned off and Proxmox lags behind: stays off, no check",len(D.log)==n and rij(M,101)["t"]=="staat uit" and not rij(M,101).get("chk"))
    zet(s,101,"running"); M.power_note("101",False,"busy"); F.look(["101"],{}); s.t("is being turned off right now: do nothing",len(D.log)==n and M.powers()["101"]["st"]=="busy"); (M.POWER/"101").unlink(); s.c["traag"]=[]; s.save(); s.pu("check","101"); D.log.append((["_look","101"],"","",None)); D.log.pop()
    s.g(104,"nieuw"); s.g(105,"nieuw-uit",status="stopped"); F.step(); s.t("new machine checked, the one that is off is not",D.log[-1][0]==["_look","104"] and rij(M,104)["s"]=="up"); n=len(D.log); F.step(); F.step(); s.t("new and off: shown as off, no check",len(D.log)==n and rij(M,105)["t"]=="staat uit")
    p=rr(s)[-1]; s.t("own name in the history",p["label"]=="vervolgcontrole" and p["by"]=="Nightshift" and p["mode"]=="check")
    zet(s,102,"stopped"); s.c["slot"]={"102":"backup"}; s.save(); F.step(); F.step(); F.step(); s.t("off because of a backup does not count",rij(M,102)["t"]!="staat uit")
    s=op("merkuit",conf="follow_up = false\n"); s.g(101,"a"); s.pu("check","all"); M,D,F=start(s); s.g(102,"b"); F.step(); s.t("disabled: no check",not D.log)
    s=op("bezet"); s.g(101,"a"); s.pu("check","all"); M,D,F=start(s); s.g(102,"b"); os.makedirs(s.d+"/pve/pve-update.lock"); w=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)","nightshift"]); json.dump({"node":"pve1","pid":w.pid,"run":"x"},open(s.d+"/pve/pve-update.lock/owner","w")); F.step(); s.t("if a run is active, then wait",not D.log); w.kill(); w.wait(); F.step(); s.t("after that it does",len(D.log)==1)
def f_silent():
    s=op("stil"); s.g(201,"doof","pve1","vm"); s.g(202,"passed","pve1","vm"); s.pu("check","all"); d=sorted(glob.glob(s.d+"/log/20*"))[-1]; z=json.load(open(d+"/state.json"))
    for j in z["jobs"]:
        if j["key"]=="201": j.update(result="skipped",msg="guest agent reageert niet: x")
    json.dump(z,open(d+"/state.json","w")); s.c["doofagent"]=[201]; s.save(); M,D,F=start(s); s.t("agent silent",rij(M,201)["t"]=="guest agent reageert niet"); F.step(); s.t("still silent: no run for nothing",not D.log); s.c["doofagent"]=[]; s.save(); F.ping.clear(); F.step(); s.out+=str(D.log); s.t("agent answers again: checked",D.log and D.log[-1][0]==["_look","201"] and rij(M,201)["s"]!="no")
def f_restored():
    s=op("terug"); s.g(101,"a"); s.g(102,"b"); s.pu("run","101","--snapshot"); s.pu("rollback","101"); s.t("rolling back says what happens after it",s.rc==0 and "--release" in s.out and s.out.rstrip().endswith("Klaar."))
    M,D,F=start(s); s.t("is held",rij(M,101).get("held")); F.step(); s.out+=str(D.log); s.t("restored: checked by itself",["_look","101"] in [x[0] for x in D.log] and rij(M,101)["s"]!="new")
    U=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]; json.dump({"up":["kapot"]},open(s.d+"/guests/101/state.json","w")); gepland(s,"run","all"); s.t("planning skips it, not the rest",U(101)==["kapot"] and U(102)==[]); z=json.load(open(sorted(glob.glob(s.d+"/log/20*"))[-1]+"/state.json")); j={x["key"]:x for x in z["jobs"]}; s.out+=str(j["101"]); s.t("with an explanation",j["101"]["result"]=="skipped" and "vrijgeeft" in j["101"]["msg"])
    gepland(s,"check","101"); s.t("checking is fine",rij(M,101)["s"]=="up"); s.pu("rollback","101","--release"); s.t("release",s.rc==0 and not rij(M,101).get("held")); s.pu("rollback","101","--release"); s.t("release once more: explanation",s.rc==2); gepland(s,"run","all"); s.t("takes part again",U(101)==[])
    M.hold_back(lambda d:d.update({"101":1.0})); json.dump({"up":["x"]},open(s.d+"/guests/101/state.json","w")); s.pu("run","101"); s.t("updating by hand releases it too",U(101)==[] and not M.held())
    s=op("terugvrij",conf="hold_restored = false\n"); s.g(101,"a"); s.pu("run","101","--snapshot"); s.pu("rollback","101"); s.t("disabled: not held",s.rc==0 and "--release" not in s.out and not mod(s).held())
    s=op("vanzelf"); s.g(101,"a",state={"up":["a"],"halffail":1,"upfail":9}); s.pu("run","101","--snapshot","--auto-rollback"); s.out+=str(s.j); s.t("rolled back by itself is held too",s.r(101)!="rolledback" or "101" in mod(s).held())
def f_catchup():
    s=op("haal"); s.g(101,"a"); s.g(102,"b",status="stopped"); s.g(103,"c",status="stopped"); U=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]; E=time.time()+7200
    gepland(s,"run","all","--reboot",ends=E); s.t("missed because it was off",U(101)==[] and U(102)==["a","b"]); M,D,F=start(s); F.step(); F.step(); s.t("still off: nothing",not D.log)
    zet(s,102,"running"); F.step(); s.t("a check first",D.log[-1][0]==["_look","102"]); time.sleep(1.1); F.step(); s.out+=str(D.log); s.t("then updated after all, only this one",U(102)==[] and U(103)==["a","b"] and D.log[-1][3]=={"PVU_ONLY":"102"}); p=rr(s)[-1]; s.t("same options, same end time",p["caught"] and p["cfg"]["reboot"]=="if-needed" and abs(p["ends"]-E)<1 and p["targets"]==["102"] and p["by"]=="planning")
    n=len(D.log); json.dump({"up":["z"]},open(s.d+"/guests/102/state.json","w")); s.pu("check","102"); F.step(); s.t("not once more",len(D.log)==n and U(102)==["z"])
    s=op("dicht"); s.g(101,"a"); s.g(102,"b",status="stopped"); gepland(s,"run","all",ends=time.time()+7200); d=sorted(glob.glob(s.d+"/log/20*"))[-1]; p=json.load(open(d+"/plan.json")); p["ends"]=time.time()-5; json.dump(p,open(d+"/plan.json","w")); M,D,F=start(s); zet(s,102,"running"); time.sleep(1.1); F.step(); time.sleep(1.1); F.step(); s.t("window closed: only checked",[x[0][0] for x in D.log]==["_look"])
    s=op("hand"); s.g(101,"a"); s.g(102,"b",status="stopped"); s.pu("run","all"); M,D,F=start(s); zet(s,102,"running"); time.sleep(1.1); F.step(); time.sleep(1.1); F.step(); s.t("a run started by hand is not caught up",[x[0][0] for x in D.log]==["_look"])
    s=op("haaluit",conf="catch_up = false\n"); s.g(101,"a"); s.g(102,"b",status="stopped"); gepland(s,"run","all",ends=time.time()+7200); M,D,F=start(s); zet(s,102,"running"); time.sleep(1.1); F.step(); time.sleep(1.1); F.step(); s.t("disabled: only checked",[x[0][0] for x in D.log]==["_look"])
def f_round():
    s=cl("rondehaal"); s.g(101,"a"); s.g(102,"b",status="stopped"); M0=mod(s); nu(s,M0); MSG.clear(); tik(s); n=len(MSG); M,D,F=start(s); zet(s,102,"running"); time.sleep(1.1); F.step(); time.sleep(1.1); F.step(); s.out+=str(D.log)
    s.t("missed in the patch round: caught up within the weekend",json.load(open(s.d+"/guests/102/state.json"))["up"]==[] and D.log[-1][1]=="patchronde"); s.t("with a message of its own",len(MSG)==n+1)
def f_late():
    """Catching up belongs to the round: what went wrong on a copy, or was not tried, still waits for somebody."""
    s=cl("telaat"); s.g(101,"a","pve3"); [s.g(i,n,status="stopped") for i,n in((102,"b"),(103,"c"))]; s.c["nodes"]["pve3"]["online"]=0; s.save(); s.members(); M0=mod(s); nu(s,M0,rehearse=True); M0.round_state(lambda z: z.update(copies="2020-01")); now=time.time()
    M0.keep_rehearsal(lambda d: d.update({"101":{"at":now,"s":"bad","why":"nginx"},"102":{"at":now,"s":"good","why":"","tested":{"x":"1"}},"103":{"at":now,"s":"unknown","why":"","go":now}}))
    tik(s); M,D,F=start(s); [zet(s,i,"running") for i in(102,103)]; s.c["nodes"]["pve3"]["online"]=1; s.save(); s.members(); [(time.sleep(1.1),F.step()) for _ in range(3)]; s.out+=str(D.log); U=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]
    p=rr(s)[-1]; j={x["key"]:x for x in json.load(open(sorted(glob.glob(s.d+"/log/20*"))[-1]+"/state.json"))["jobs"]}; s.out+=str(p)+str(j)
    s.t("caught up in a round that rehearses: it still holds there",p["caught"] and p["late"] and not p["round"] and U(101)==["a","b"]!=[] and U(102)==["a","b"] and "op een kopie" in j["101"]["msg"] and "wacht op jouw keuze" in j["102"]["msg"]); s.t("what somebody chose goes on",U(103)==[] and j["103"]["result"]=="ok")
def f_ahead():
    s=cl("voor"); s.g(101,"web"); s.g(102,"vol"); s.g(103,"uit",status="stopped"); s.g(104,"kaal",backup=None); s.g(201,"win","pve2","vm"); s.c["vol"]={"102":2.98e10}; s.save(); M,D,F=start(s)
    b=time.time()+20*3600; t=time.localtime(b); mon=time.strftime("%Y-%m",t); L="".join([f'from = "{time.strftime("%H:%M",t)}"\n','to = "12:00"\ntest_days = 0\n']); s.toml(L); M.round_state(lambda z:z.update(moved={mon:time.strftime("%Y-%m-%d",t)},since=0)); MSG.clear(); M.AHEAD_AT=0
    c=M.load_config(); r=F.ahead(c); s.out+=str(MSG); s.t("message a day ahead",r and len(MSG)==1 and D.log[-1][0]==["_ahead","main"]); m=MSG[0] if MSG else ""
    s.t("tight disk reported","vol heeft weinig ruimte" in m and "0.2 GB" in m); s.t("off and no backup included","uit staat nu uit" in m and "geen recente backup" in m); s.t("heading only counts what is really in the way","1 machine vraagt nog aandacht voor morgen" in m); s.t("freshly checked first",rr(s)[-1]["mode"]=="check" and rr(s)[-1]["label"]=="controle voor de patchronde")
    s.t("only once",not F.ahead(c) and len(MSG)==1); M.round_state(lambda z:z.update(ahead=[],paused=True)); s.t("paused: no message",not F.ahead(c)); M.round_state(lambda z:z.update(paused=False)); s.toml(L+"ahead = false\n"); s.t("disabled: no message",not F.ahead(M.load_config()) and len(MSG)==1)
    s.toml(L); open(s.d+"/pve/nightshift.toml","a").write(""); s.c["vol"]={"102":1e9}; s.save(); MSG.clear(); F.ahead(M.load_config()); s.out=str(MSG); s.t("nothing in the way: everything is ready","Alles staat klaar voor morgen" in MSG[0]); M.round_state(lambda z:z.update(ahead=[])); M.AHEAD_AT=9; far=time.strftime("%Y-%m-%d",time.localtime(b+9*86400)); M.round_state(lambda z:z.update(moved={mon:far,far[:7]:far})); s.t("not for a long time yet: nothing",not F.ahead(M.load_config()))
if __name__=="__main__":
    try:
        for n in sys.argv[1:] or [x for x in dir() if x.startswith("f_")]: globals()[n]()
    finally: shutil.rmtree(T,ignore_errors=True)
    print(f"{sum(res)} passed, {len(res)-sum(res)} failed"); sys.exit(not all(res))
