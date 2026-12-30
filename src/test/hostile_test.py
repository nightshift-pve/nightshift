# What a machine says about itself is not to be trusted, and what Nightshift says about a machine has to be right. Each check failed before its repair.
import os; os.environ.setdefault("PVU_LANG","nl")
import types
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/round_test.py").read(); exec(compile(c[:c.index("\ndef r_dates")].replace("os.path.abspath(__file__)",repr(H+"/round_test.py")),"round","exec")); sys.dont_write_bytecode=True
NS=types.SimpleNamespace; toml=lambda s,x="": open(s.d+"/pve/nightshift.toml","w").write(f'notify = "ntfy:{URL}"\n'+x)
def C(name,x="",**kw): s=Cl("h-"+name,**kw); s.rc=0; s.out=""; s.j={}; toml(s,x); MSG.clear(); return s
def win(s,i,name,**w): s.g(i,name,"pve2","vm",ostype="win11",state={"win":w})
def capped(sec,f,*a):       # in a process of its own: a pattern that never ends cannot be broken off otherwise
    r=subprocess.run([sys.executable,"-c",f"import signal; signal.alarm({sec})\n"+f],capture_output=True,text=True,env={**os.environ,"PU":PU}); return r.returncode,r.stdout+r.stderr
LOAD="""import importlib.machinery,importlib.util,os,sys,types,json,pathlib,tempfile,time
sys.dont_write_bytecode=True; l=importlib.machinery.SourceFileLoader("nh",os.environ["PU"]); M=importlib.util.module_from_spec(importlib.util.spec_from_loader("nh",l)); l.exec_module(M); NS=types.SimpleNamespace
"""
# ---------- a machine that wants to hold up the rest
s=C("patroon")
rc,o=capped(10,LOAD+r"""iso="local:iso/SW_DVD9_Win_Server_STD_CORE_2022_2108.iso"; N=NS(name="p",api=lambda p,*a,**k: [{"storage":"local","active":1,"content":"iso"}] if p.endswith("storage") else [{"volid":iso}])
print(M.iso_choice(NS(node=N),"Windows Server 2022 Standard",r"((\w|_)+)+!")==[iso], M.iso_choice(NS(node=N),"Windows Server 2022 Standard","20348")==[iso])"""); s.out=o
s.t("a build number that is a pattern does not hold up the run",rc==0 and o.strip()=="True True")
rc,o=capped(20,LOAD+"""d=pathlib.Path(tempfile.mkdtemp()); (d/"301.log").write_text("".join("2026-12-30 01:00:00 [01:00:00] beschikbaar: a%d"%i+" "*60000+"b\\n" for i in range(20)))
print(len(M.Inside.win_packs(NS(dir=d),NS(d={"key":"301"}))[0]))"""); s.out=o; s.t("endless lines in the log of Windows do not either",rc==0 and o.strip()=="20")
s=C("veel",osid={"301":"mswindows"}); win(s,301,"praat",log=("x"*99+"\n")*120000,say={"check":{"warn":[f"iets {i}" for i in range(50)]}}); s.pu("check","301"); n=os.path.getsize(f"{s.d}/log/{s.st['run']}/301.log")
s.out+=f" {n}"; s.t("the log of one machine has a limit, and it says so",n<12_000_000 and "schrijft te veel in het log" in open(f"{s.d}/log/{s.st['run']}/301.log").read())
M=mod(s); w=M.Worker.__new__(M.Worker); w.dir=M.LOGDIR; w.dirty=M.threading.Event(); j=NS(lock=M.threading.Lock(),d={"key":"1","warnings":[]}); [w.warn(j,f"nieuw {i}") for i in range(5000)]; s.out=str(len(j.d["warnings"])); s.t("and so do its warnings",len(j.d["warnings"])==400)
rc,o=capped(60,LOAD+"""M.GUEST_MOST=M.HOST_MOST=1<<20; run=lambda *a,**k: M.Node("x",local=True).run(*a,**k)       # a small limit and an end of its own, so this is harmless whatever happens
r=run(["head","-c","20000000","/dev/zero"]); print(r.rc,len(r.out),r.error); r=run(["sh","-c","head -c 20000000 /dev/zero >&2; sleep 3"]); print(r.rc,r.error)
r=run(["sh","-c","cat; echo e >&2; exit 3"],"a\\r\\n\\u00e9"*50000); print(r.rc,r.out=="a\\n\\u00e9"*50000,r.err.strip())
t=time.time(); r=run(["sleep","5"],timeout=1); print(r.rc,time.time()-t<3)"""); s.out=o
s.t("an answer that is far too large is cut off, an ordinary one stays whole",rc==0 and o.split("\n")[:4]==["1 0 meer dan 1 MB als antwoord, afgebroken","1 meer dan 1 MB als antwoord, afgebroken","3 True e","124 True"])
# ---------- security updates of Windows
T1,T2="2026-01 Cumulative Update for Microsoft server operating system version 21H2 for x64-based Systems (KB5049983) (20348.3091)","2026-02 Cumulative Update for Microsoft server operating system version 21H2 for x64-based Systems (KB5051979) (20348.3207)"
w.dir=M.LOGDIR; lg=lambda *L: (M.LOGDIR/"301.log").write_text("".join(f"2026-12-30 03:00:00 [03:00:00] {x}\n" for x in L)); J=NS(t=NS(key="301"),d={"key":"301"})
lg("beschikbaar, beveiliging: "+T1,"beschikbaar: Update voor iets (KB5000002)"); r,_=w.win_packs(J); s.out=str(r); s.t("a cumulative update that is a security update is shown as one",[x[3] for x in r]==[True,False])
lg("beschikbaar, beveiliging: "+T1,"installeren: "+T1); r,d=w.win_packs(J); s.out=str((r,d)); s.t("also once it is installed",r==[] and d[0][3] is True)
M.LINK_FILE.parent.mkdir(parents=True,exist_ok=True); M.LINK_FILE.write_text("{}"); now=[1_800_000_000]; M.time=NS(**{**vars(time),"time":lambda: now[0]})
R=lambda t,sec=True: (lg(("beschikbaar, beveiliging: " if sec else "beschikbaar: ")+t),w.win_packs(J)[0])[1]
M.wait_note("301","r0",[],[],{}); M.wait_note("301","r1",R(T1),[],{}); now[0]+=31*86400; M.wait_note("301","r2",R(T2),[],{}); lg("beschikbaar, beveiliging: "+T2,"installeren: "+T2); r,d=w.win_packs(J); x=M.wait_note("301","r3",r,d,{})
now[0]+=20*86400; T3=T2.replace("2026-02","2026-03").replace("KB5051979","KB5053599"); lg("beschikbaar, beveiliging: "+T3,"installeren: "+T3); r3,d3=w.win_packs(J); y=M.wait_note("301","r4",r3,d3,{})
raw=R(T1); M.wait_file("302").write_text(json.dumps({"wait":{raw[0][0]:[1_700_000_000,""]},"done":{},"sure":True})); M.wait_note("302","r5",raw,[],{}); z=M.wait_read("302")["wait"]; M.time=time
s.out=str(y); s.t("the next month placed at once: not since the month before",[*y.values()]==[[None,""]])
s.out=str(z); s.t("a list of the previous version, with the month in the name, goes on counting",[*z.values()]==[[1_700_000_000,""]])
s.out=str(x); s.t("a month later under another name it has been waiting since the first",[*x.values()]==[[1_800_000_000,""]] and [*x]==[d[0][0]])
# ---------- the report says how it really is
s=C("half",'notify_when = "problems"\n',osid={"301":"mswindows"}); win(s,301,"eula",say={"check":{"warn":["vraagt akkoord met licentievoorwaarden en is overgeslagen (instelling windows_accept_eula): SQL Server 2022 CU 17"]}},rounds=[]); s.pu("run","301"); s.out+=str(MSG)
s.t("an update that was skipped is not 'nothing to do'",s.r(301)=="uptodate" and len(MSG)==1 and "eula heeft een update die niet is geplaatst" in MSG[0] and "niets dat je hoeft te doen" not in MSG[0])
s=C("daarna",osid={"301":"mswindows"}); win(s,301,"w",rounds=[["KB1"]],naupdate={"fatal":"Windows Update-server niet bereikbaar (0x80072EE2)"}); s.pu("run","301","--reboot"); s.out+=json.dumps(s.j); s.t("no answer about the updates after the restart: it says so",s.r(301)=="ok" and any("niet te zien of de updates erop staan" in x for x in s.j["301"]["warnings"]))
s=C("rondes",osid={"301":"mswindows"}); win(s,301,"w",rounds=[[f"KB{i}"] for i in range(6)]); s.pu("run","301","--reboot"); s.t("after four rounds it says what is left",s.j["301"]["updated"]==4 and any("nog 1 updates klaar" in x for x in s.j["301"]["warnings"]))
s=C("eindtijd",'notify_when = "problems"\nparallel = 1\n'); [s.g(100+i,f"m{chr(97+i)}",state={"up":["a"],"slow":4}) for i in (1,2,3)]; z=subprocess.run([sys.executable,PU,"run","all","--plain","--until",hm(3600)],env=dict(s.env(),PVU_ENDS=str(time.time()+5)),capture_output=True,text=True); time.sleep(1); s.out=z.stdout+z.stderr+str(MSG)
s.t("machines that got no turn before the end time are a problem somebody hears about","eindtijd" in s.out and len(MSG)==1 and "niet aan de beurt" in MSG[0])
s=C("weg"); s.g(101,"alfa",state={"up":["a"],"slow":60}); z=subprocess.Popen([sys.executable,PU,"run","101","--plain"],env=dict(s.env(),INVOCATION_ID="1"),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); wacht(s,"101"); time.sleep(1); own=json.load(open(s.d+"/pve/pve-update.lock/owner"))["pid"]
os.kill(own,signal.SIGKILL); s.out=z.communicate(timeout=60)[0]; time.sleep(.5); s.out+=str(MSG); s.t("a planned run that dropped out is not called 'did not start'",len(MSG)==1 and "Geplande run is halverwege gestopt" in MSG[0] and "niet begonnen" not in MSG[0])
M=mod(s); time.sleep(31); getattr(M.Doer,"cut_off",lambda:0)(); s.t("and that is said once",len(MSG)==1); run=max(x for x in os.listdir(s.d+"/log") if x[:2]=="20"); G=f"{s.d}/log/{run}/gemeld"; os.path.exists(G) and os.unlink(G); MSG.clear()
def none(): raise M.Usage("de instellingen zijn niet te lezen")
was,M.load_config=M.load_config,none
try: M.Doer.cut_off()          # right after the start /etc/pve is not there yet
except M.Usage: pass
M.load_config=was
[getattr(M.Doer,"cut_off",lambda:0)() for _ in (1,2)]; s.out=str(MSG); s.t("when the whole node went down it is said afterwards, with the machine to look at",len(MSG)==1 and "1 van 1 machines zijn niet afgemaakt" in MSG[0] and "Kijk deze na: alfa" in MSG[0])
s=C("ingehaald"); s.g(101,"alfa",state={"up":["a"],"slow":60}); z=subprocess.Popen([sys.executable,PU,"run","101","--plain"],env=dict(s.env(),INVOCATION_ID="1",PVU_BY="planning"),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); wacht(s,"101"); time.sleep(1); own=json.load(open(s.d+"/pve/pve-update.lock/owner"))["pid"]
os.kill(own,signal.SIGKILL); s.out=z.communicate(timeout=60)[0]; time.sleep(.5); M=mod(s); f=max(glob.glob(s.d+"/log/20*/state.json")); os.utime(f,(time.time()-60,)*2); [M.Doer.cut_off() for _ in (1,2)]; s.out+=str(MSG); s.t("the same for a run that the background service started to catch up",len(MSG)==1 and "halverwege gestopt" in MSG[0])
s=C("duur",'timeout = "99999999999999999999999d"\n'); s.g(101,"alfa",state={"up":["a"]}); s.pu("check","101"); s.t("a duration of ages is refused with a reason","te lange tijdsduur" in s.out and M.duration("3650d")==3650*86400)
b=lambda u: json.dumps(M.hook_body(u,"o","web01 ging mis: @all @Channel @HERE @all_ [Meld je opnieuw aan](https://kwaad.example)",{"cluster":"c","title":"t","head":"h","lead":"l","attention":[],"url":""},{}),ensure_ascii=False)
s.out=b("https://mm.example/hooks/x")+b("https://x.webhook.office.com/y")+b("https://discord.com/api/x"); s.t("a machine cannot call everybody in a chat, nor hide a link","](" not in s.out and not re.search("@(all|channel|here)",s.out,re.I))
print(f"{sum(res)} passed {len(res)-sum(res)} failed"); shutil.rmtree(T,ignore_errors=True) if all(res) else print("kept:",T); sys.exit(not all(res))
