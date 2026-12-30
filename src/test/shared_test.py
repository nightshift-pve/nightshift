"""The settings that all nodes share: one writer at a time, nothing an older node does not know, and what a newer one wrote does not stop this one."""
import importlib.machinery,importlib.util,json,os,shutil,subprocess,sys,tempfile,threading,time
from pathlib import Path
H=os.path.dirname(os.path.abspath(__file__)); D=Path(tempfile.mkdtemp(prefix="pvu-shared-")); P=D/"pve"; W=D/"etc"; [(D/x).mkdir() for x in("pve","etc","log","run")]
os.environ.update(PVU_LANG="en",PVU_ETC_PVE=str(P),PVU_LOG=str(D/"log"),PVU_ETC=str(W),PVU_RUN=str(D/"run"),PVU_POLL=".1")
L=importlib.machinery.SourceFileLoader("nightshift",H+"/../../nightshift"); M=importlib.util.module_from_spec(importlib.util.spec_from_loader("nightshift",L)); L.exec_module(M); M.Lang.fixed="en"
F=P/"nightshift.toml"; N=W/"nightshift.toml"; res=[]; vers={"pve2":"5.43.0"}
def t(n,ok,x=""): res.append(bool(ok)); print("  ok  " if ok else "  FAIL",n,"" if ok else "\n       "+str(x)[:400])
def nodes(q=1,off=()): (P/".members").write_text(json.dumps({"nodename":"pve1","cluster":{"name":"c","quorate":q},"nodelist":{n:{"online":int(n not in off),"ip":"10.0.0.1"} for n in("pve1",*vers)}}))
class R:
    def __init__(s,rc,out): s.rc,s.out,s.error=rc,out,""
def run(node,argv,data=None,timeout=60,on_line=None): v=vers[node.name]; return R(255,"") if v=="?" else R(0,"none\n" if v is None else f'VERSION = "{v}"\n')
M.Node.run=run
def no(fn,*a):
    try: fn(*a); return ""
    except (M.Usage,M.Deny,M.Fail) as e: return M.T(str(e))
now=lambda: M.toml(F.read_text())
put=lambda k,v: M.settings_write(lambda _: {k:v})
nodes()
# one writer at a time
def many(k,vals): [put(k,v) for v in vals]
F.write_text("# mine\nparallel = 4\n"); T=[threading.Thread(target=many,args=a) for a in(("retries",[4,5,6,7,8]*4),("max_failures",[4,5,6,7,8]*4))]; [x.start() for x in T]; [x.join() for x in T]
t("two writers at once: nothing gets lost",now()=={"parallel":4,"retries":8,"max_failures":8} and F.read_text().startswith("# mine"),F.read_text())
code=f"import sys; sys.argv=['x']; import importlib.machinery as m,importlib.util as u; L=m.SourceFileLoader('n',{H+'/../../nightshift'!r}); M=u.module_from_spec(u.spec_from_loader('n',L)); L.exec_module(M)\nfor x in sys.stdin.read().split(): M.settings_write(lambda now: {{'machines':{{**(now.get('machines') or {{}}),x:{{'fstrim':True}}}}}})"
F.write_text(""); Q=[subprocess.Popen([sys.executable,"-c",code],stdin=subprocess.PIPE,text=True) for _ in range(3)]; [q.communicate("".join(f"{100*(i+1)+j}\n" for j in range(20))) for i,q in enumerate(Q)]
t("three programs at once: every rule is there",[q.returncode for q in Q]==[0,0,0] and len(now().get("machines",{}))==60,(len(now().get("machines",{})),[q.returncode for q in Q]))
K=P/"nightshift-settings.lock"; F.write_text(""); K.mkdir(); (K/"owner").write_text("gone"); b=time.time(); put("retries",5); t("a writer that broke off does not hold up the rest",now()=={"retries":5} and not K.exists() and time.time()-b<5)
nodes(q=0); b=time.time(); x=no(put,"retries",6); t("no quorum: a clear answer at once, nothing changed","no quorum" in x and time.time()-b<1 and now()=={"retries":5} and not K.exists(),x)
M.settings_write(lambda _: {"parallel":3},N); t("the settings of this node need no quorum",M.toml(N.read_text())=={"parallel":3}); N.unlink(); nodes()
x=no(lambda: M.settings_write(lambda _: {"parallel":0})); t("a change that is not right is not saved, and the lock is free again","at least 1" in x and now()=={"retries":5} and not K.exists(),x)
# what is the default goes out of the file
F.write_text('snapshot = true\nretries = 5\n\n[round]\non = true\nrehearse = true\n\n[machines.101]\ngateway = true\nfstrim = false\n\n[machines.102]\ngateway = true\n')
M.settings_write(lambda now: {"snapshot":False,"round":{**now["round"],"rehearse":False},"machines":{**now["machines"],"101":{"gateway":False,"fstrim":False},"102":{"gateway":False}}})
t("switching off leaves nothing behind that an older node would not know",now()=={"retries":5,"round":{"on":True},"machines":{"101":{"fstrim":False}}},F.read_text())
M.settings_write(lambda _: {"snapshot":False},N); t("on one node a value equal to the default does say something",M.toml(N.read_text())=={"snapshot":False}); N.unlink()
# a new setting only when every node knows it
gw=lambda: M.door_set("101",True)
for v,say,want in(("5.41.0","older","node pve2 still has Nightshift 5.41.0"),("?","no answer","node pve2 does not answer"),(None,"without Nightshift",""),("5.43.0","new enough",""),(M.VERSION,"the same as here","")):
    F.write_text(""); vers["pve2"]=v; x=no(gw); t(f"a new setting, other node {say}: "+("refused with its name" if want else "saved"),(want in x and now()=={}) if want else x=="" and now()=={"machines":{"101":{"gateway":True}}},(x,F.read_text()))
F.write_text(""); vers["pve2"]="5.43.0"; nodes(off=["pve2"]); x=no(gw); t("a node that is off counts as not known",x.startswith("node pve2 does not answer") and now()=={},x)
x=no(put,"retries",7); t("an ordinary setting does not ask anything",x=="" and now()=={"retries":7},x)
F.write_text('gateway_sources = ["a.lan:80"]\n'); vers["pve2"]="5.41.0"; nodes(); x=no(put,"retries",7); t("what was in it already does not hold up the rest",x=="",x)
F.write_text(""); x=no(M.rest_set,True,"","storage broken"); t("a pause with a reason: not when a node would stop at it","5.41.0" in x and now()=={},x)
x=no(M.rest_set,True,M.day_after(time.strftime("%Y-%m-%d"),2)); t("a pause until a day: every version knows that",x=="" and "pause" in now(),x)
F.write_text(""); nodes(off=["pve2"]); x=no(M.rest_set,True,"","storage broken"); t("and when a node is off a pause is still possible",x=="" and "storage" in now()["pause"],x); nodes(); vers["pve2"]="5.43.0"
RC,M.round_changed=M.round_changed,lambda *a: None; F.write_text(""); x=no(lambda: M.round_set({"on":True,"after":3})); vers["pve2"]="5.41.0"; F.write_text(""); y=no(lambda: M.round_set({"on":True,"after":3})); t("the same for what is new in the patch round","5.41.0" in y and now()=={},(x,y)); vers["pve2"]="5.43.0"
F.write_text('retries = 6\n\n[round]\non = true\nrehearse = true\nrehearse_from = "02:00"\n'); M.round_set({"rehearse":False,"rehearse_from":"01:00","rehearse_until":"06:00"}); t("the way back to an older version, as in docs/recovery.md: nothing new is left",now()=={"retries":6,"round":{"on":True}} and not M.new_words(now()),F.read_text())
# written by a newer version
F.write_text('frobnicate = 3\nretries = 6\n\n[round]\nweek = 2\nzigzag = true\n\n[mail]\nwobble = "x"\n\n[machines.101]\nfstrim = true\nquarantine = true\n')
c=M.load_config(); t("what a newer version wrote does not stop this one",c["retries"]==6 and c["round"]=={"week":2} and c["mail"]=={} and c["machines"]=={"101":{"fstrim":True}},c)
x=M.T(M.odd_line()); t("but it is said, by name",all(w in x for w in("frobnicate","round.zigzag","mail.wobble","machines.101.quarantine","Update Nightshift on this node")),x)
t("and a machine with a rule nobody here knows is left alone",M.odd_machines()=={"101":["quarantine"]})
put("retries",7); t("saving something else keeps it",all(w in F.read_text() for w in("frobnicate = 3","zigzag","wobble","quarantine")) and now()["retries"]==7,F.read_text())
x=no(lambda: put("round",{"week":2,"zigzog":True})); t("but nobody can write something unknown here",x=="unknown setting 'round.zigzog'",x)
for text,want in(("snapshots = true\n","do you mean snapshot?"),('pauze = "2026-01-01..2027-01-01"\n',"do you mean pause?"),("[round]\nrehearce = true\n","round"),("[machines.101]\nfstrimm = true\n","fstrimm"),('retries = "3"\n',"wrong type")):
    F.write_text(text); x=no(M.load_config); t(f"a typing error still stops: {text.splitlines()[-1]}",want in x,x)
F.write_text(""); N.write_text("frobnicate = 3\n"); x=no(M.load_config); t("in the file of this node an unknown setting still stops","frobnicate" in x,x); N.unlink()
# somebody else was first
class Do: do_configset=M.Doer.do_configset; stored=staticmethod(M.Doer.stored); lock=threading.Lock()
def save(values,was=None,scope="cluster"):
    try: Do().do_configset({"scope":scope,"values":values,**({} if was is None else {"was":was})},"root@pam",[]); return ""
    except M.Changed as e: return f"{e.code}"
    except (M.Deny,M.Usage) as e: return M.T(str(e))
pz="2026-01-01..2030-01-01 storage broken"; F.write_text(f'pause = "{pz}"\n\n[round]\non = true\napprove = true\n')
t("an old tab does not end a pause",save({"pause":None},{"pause":None})=="409" and now()["pause"]==pz)
t("and does not switch off the approval",save({"round":{"on":True,"week":2}},{"round":{"on":True}})=="409" and now()["round"]["approve"] is True)
t("who saw it as it is may change it",save({"round":{"on":True,"week":2}},{"round":{"on":True,"approve":True}})=="" and now()["round"]=={"on":True,"week":2},F.read_text())
t("written in another way is the same",save({"round":{"week":3}},{"round":{"on":True,"week":2,"mail":"end"},"snapshot":False})=="" and "round" not in now(),F.read_text())
t("already as somebody wants it: no conflict",save({"pause":pz},{"pause":None})=="")
t("without what was seen, as from the API, it is simply saved",save({"pause":None})=="" and "pause" not in now())
F.write_text('test_days = 1\n\n[round]\non = true\n'); t("the number of days from the time it was in the round still counts",save({"test_days":3},{"test_days":1})=="")
# trying on a copy first, switched on along another road than Business
real,M.subprocess=M.subprocess,type("S",(),{"run":staticmethod(lambda *a,**k: None),"DEVNULL":None,"TimeoutExpired":subprocess.TimeoutExpired}); (W/"systemd/system").mkdir(parents=True); M.round_changed=RC; M.home_node=lambda: ""
first=lambda: M.round_state()["copies"]; rd=lambda: M.Round(); F.write_text("[round]\non = true\n"); x=save({"round":{"on":True,"rehearse":True}})
t("rehearsals switched on through the API: only a round with all its nights before it counts",x=="" and first()==M.rehearsals_from(rd(),time.time())!="",(x,first()))
r=rd(); T0=r.current(M.round_state(),time.time()); late=M.rehearsal_begin(T0)+3600; t("switched on in the nights before a round: the one after it",M.rehearsals_from(r,late)==M.month_after(T0["month"]) and M.rehearsals_from(r,late-7200)==T0["month"])
save({"round":{"on":True}}); t("switched off: forgotten, so on again begins anew",first()=="" and now()=={"round":{"on":True}},(first(),F.read_text()))
F.write_text('pause = "2026-01-01.."\n\n[round]\non = true\nrehearse = true\n'); M.Round().tick(); t("written in the file by hand: the round finds it out before anything begins",first()!="" and M.rehearsal_counts(first(),M.load_config()),first()); M.subprocess=real
# a new version of Nightshift itself waits for what this node is doing
G={k:getattr(M,k) for k in("inventory","lock_held","read_roll","rehearsal_busy","door_lines")}; M.inventory=lambda: ("pve1",[]); M.lock_held=lambda me: None; M.read_roll=lambda: None; M.rehearsal_busy=lambda: ""; M.door_lines=lambda: {}
class CL(M.CopyLock): owner=classmethod(lambda c: {"node":CL.at})
CL.at="pve1"; own,M.CopyLock=M.CopyLock,CL; door=lambda node,pid: {7:{"by":[node,pid,0]}}; t("nothing going on: a new version may be placed",M.busy_now()=="",M.busy_now())
newest,M.look_newer,M.newer_version=(M.look_newer,M.newer_version),lambda: {"error":"","version":"9.9"},lambda: "9.9"; M.fetch_newer=lambda v: (_ for _ in()).throw(M.Fail("placed"))
for name,k,v,word in(("hosts being restarted","read_roll",{"hosts":[]},"hosts are still being restarted"),("a rehearsal","rehearsal_busy","web01","tried on a copy"),("an open way out","door_lines",door("pve1",os.getpid()),"way out is still open")):
    old=getattr(M,k); setattr(M,k,lambda v=v: v); a=M.T(M.busy_now()); b=no(M.cmd_self_update,[]); c=no(M.Doer.free); setattr(M,k,old); t(f"{name}: not now, from the page and from the command line",word in a and a==b==c,(a,b,c))
M.rehearsal_busy=lambda: "web01"; CL.at="pve2"; a=M.busy_now(); M.rehearsal_busy=lambda: ""; M.read_roll=lambda: {"hosts":[],"end":5}; M.door_lines=lambda: {**door("pve2",1)}; b=M.busy_now(); M.door_lines=lambda: door("pve1",2**22+7); t("what another node does, or what is over, does not hold it up",a==b==M.busy_now()=="",(a,b,M.busy_now()))
M.look_newer,M.newer_version=newest; M.CopyLock=own; [setattr(M,k,v) for k,v in G.items()]
# the restart of hosts only lets go of its own lock
M.LOCK.mkdir(); (M.LOCK/"owner").write_text(json.dumps({"node":"pve2","pid":1,"run":"20260101-010101"})); M.ClusterLock.release("hosts"); a=M.LOCK.exists(); (M.LOCK/"owner").write_text(json.dumps({"node":"pve1","pid":1,"run":"hosts"})); M.ClusterLock.release("hosts"); t("restarting hosts never takes away the lock of somebody else",a and not M.LOCK.exists() and "ClusterLock.release()" not in open(H+"/../hosts.py").read())
# the API
M.api_key=lambda u: {"role":3,"only":None}; a=[no(M.api_check,"api!x","configset",{"values":{k:["a.lan:80"]}},[]) for k in("gateway_sources","rehearse_sources")]; t("where a machine may fetch its packages is not for a key of the API",all("cannot be" in x or "API" in x for x in a) and no(M.api_check,"api!x","configset",{"values":{"parallel":3}},[])=="",a)
# what it says about the free edition and about connecting
read=lambda f: " ".join(open(f"{H}/../../{f}",encoding="utf-8").read().split()); x=no(M.cmd_round,["set","--rehearse","on"]); t("no rehearsals by itself from here, in one friendly line, with what is always possible","part of Nightshift Business" in x and "nightshift rehearse ID" in x and "\n" not in x,x)
t("the same everywhere: by hand is free, by itself belongs to Business",all("part of Nightshift Business" in y and "By hand" in y+"By hand"*("by hand" in y) for y in(read("src/lang/help_en.py"),read("CHANGELOG.md"))) and all("without a limit of machines, hosts or time" in read(f) for f in("README.md","site/business.html","site/index.html")) and "Rehearsal on a copy, by hand</th><td>✓</td><td>✓" in read("site/business.html"))
t("who connects hears about rehearsals: in the help, on the command line, on the page and in the description of the line",all(w in read(f) for f,w in(("src/help.py","eerst proberen op een kopie aan- of uitzetten"),("src/lang/help_en.py","switch trying on a copy first on or off"),("src/link.py","eerst op een kopie proberen, aan of uit"),("src/web/app.js","eerst op een kopie proberen aan- of uitzetten"),("docs/link.md","That switch is the only setting it can change"))))
print(sum(res),"passed",len(res)-sum(res),"failed"); shutil.rmtree(D); sys.exit(not all(res))
