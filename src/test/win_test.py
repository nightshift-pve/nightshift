# Runs the real agent.ps1 with pwsh. Usage: PWSH=/path/to/pwsh python3 win_test.py
import os; os.environ.setdefault("PVU_LANG","nl")
import base64,glob,json,os,re,subprocess,sys,tempfile,time,shutil
from concurrent.futures import ThreadPoolExecutor
H=os.path.dirname(os.path.abspath(__file__)); PW=os.environ["PWSH"]; T=tempfile.mkdtemp(prefix="pvu-win-"); res=[]
ENV=dict(os.environ,POWERSHELL_TELEMETRY_OPTOUT="1",POWERSHELL_UPDATECHECK="Off")
SRC=open(H+"/../agent.ps1").read().strip("\n"); main=open(H+"/../main.py").read()
BOOT=re.search(r'WIN_UPLOAD = r"""(.*?)"""',main,re.S)[1]
DEF="E0789628-CE08-4437-BE74-2495B842F43B"; UPG="3689BDC8-B205-4AF4-8D4A-A63924C5E9D5"
def mk(name,**k):
    r=f"{T}/{name}"; os.makedirs(r+"/Program Files"); os.makedirs(r+"/Windows/System32/catroot2"); os.makedirs(r+"/Windows/SoftwareDistribution")
    m=dict(updates=[],services=["MSSQL","W3SVC","edgeupdate","TriggerService","CDPUserSvc_1a2b3c"],ports=[80,3389,49700],free=50,freeAfter=50,dismCode=0); m.update(k)
    for u in m["updates"]: [u.setdefault(a,b) for a,b in dict(done=False,after=0,cats=[],eula=False,downloaded=False,input=False,dlErr=None,err=None,throw=None,reboot=False,fixedByDism=False).items()]
    json.dump(m,open(r+"/wu.json","w")); sd=r+"/Windows/System32/shutdown.exe"
    open(sd,"w").write(f'#!/bin/sh\nf="{r}/boots"; n=$(cat "$f" 2>/dev/null || echo 0); echo $((n+1)) >"$f"; echo "$@" >"{r}/shutdown.args"\n'); os.chmod(sd,0o755)
    p=subprocess.run([PW,"-NoProfile","-NonInteractive","-EncodedCommand",base64.b64encode(BOOT.encode("utf-16-le")).decode()],input=SRC+"\n",env=dict(ENV,ProgramFiles=r+"/Program Files"),capture_output=True,text=True)
    r2=dict(l.split("=",1) for l in p.stdout.splitlines() if "=" in l)
    if r2.get("size")!=str(len(SRC)) or open(r+"/Program Files/pve-update/agent.ps1").read()!=SRC: raise Exception(f"upload: {p.stdout!r} {p.stderr!r}")
    return r
def ps(r,*a): return subprocess.run([PW,"-NoProfile","-NonInteractive","-File",H+"/win_mock.ps1",r,*a],env=ENV,capture_output=True,text=True)
def go(r,mode,*a):
    for _ in range(20):     # 75: the previous one has reported "done" but is only just stopping. Nothing at all: see below, and then it did not begin either
        p=ps(r,"start",mode,"role=vm","maxrem=10","autoremove=1",*(a or ["eula=0"]))
        if p.returncode!=75 and (p.stdout+p.stderr).strip(): break
        time.sleep(.2)
    if "started" not in p.stdout: return {"state":"startfout","warn":[],"log":p.stdout+p.stderr}
    lost=0
    for _ in range(60):
        q=ps(r,"poll","0"); o=q.stdout.strip()
        if not o.startswith("b64="):    # Nightshift asks again as well; on a busy machine PowerShell sometimes says nothing at all
            lost+=1
            if lost>3: return {"state":"pollfout","rc":q.returncode,"warn":[],"log":q.stdout+q.stderr}
            time.sleep(1); continue
        t=base64.b64decode("".join(o.split())[4:]).decode(); d={}; w=[]
        for l in t.splitlines():
            k,_,v=l.partition("="); w.append(v) if k=="warn" else d.__setitem__(k,v)
        if d.get("state") in("done","dead"): break
        time.sleep(.2)
    d["warn"]=w; d["log"]=base64.b64decode(d.get("log","")).decode()+(open(r+"/main.out").read() if os.path.exists(r+"/main.out") else ""); return d
calls=lambda r: open(r+"/wincalls").read() if os.path.exists(r+"/wincalls") else ""
W=lambda d,x: any(x in w for w in d["warn"])
def t(name,c,d=None):
    res.append(bool(c)); print(("  ok   " if c else "  FAIL ")+name+("" if c else "\n    "+json.dumps({k:v for k,v in (d or {}).items() if k!="log"},ensure_ascii=False)+"\n"+re.sub(r"\x1b\[[0-9;]*m","",(d or {}).get("log",""))[-1500:]),flush=True)
def users(text=None):
    r=mk("wie"+str(len(os.listdir(T)))); q=r+"/Windows/System32/quser.exe"
    if text is not None: open(q,"w").write("#!/bin/sh\ncat <<'E'\n"+text+"E\n"+("exit 1\n" if not text else "")); os.chmod(q,0o755)
    return ps(r,"users").stdout.strip()
def wie():
    K=" USERNAME              SESSIONNAME        ID  STATE   IDLE TIME  LOGON TIME\n"
    x=users(K+">jan                   rdp-tcp#12          2  Active          .  25-12-2026 14:02\n piet                  rdp-tcp#13          3  Active         35  25-12-2026 08:00\n sanne                                     4  Disc         1:20  24-12-2026 08:00\n kees                  console             1  Active      1+02:10  23-12-2026 08:00\n")
    t("signed in: active sessions, not disconnected or idle for long",x=="users=2",{"log":x}); x=users(K); t("nobody signed in",x=="users=0",{"log":x}); x=users(); t("no error without quser",x=="users=0",{"log":x})
def U(t,**k): return dict(title=t,**k)
def a():
    r=mk("basis",updates=[U("2026-12 Cumulatieve update é voor Windows (KB1)",reboot=True),U("Definitie",cats=[DEF]),U("Windows 11, version 26H2"),U("Upgrade X",cats=[UPG]),U("Met EULA",eula=True),U("Vraagt",input=True),U("KB2",downloaded=True)])
    p=ps(r,"probe"); t("probe","family=windows" in p.stdout and "Server 2022" in p.stdout and "dc=0" in p.stdout,{"log":p.stdout+p.stderr})
    d=go(r,"check"); t("check: counts right and installs nothing",d.get("result")=="ok" and d["inst"]=="2" and d["defs"]=="1" and "install " not in calls(r) and "download" not in calls(r),d)
    t("new Windows version, input and licence skipped",W(d,"26H2") and W(d,"Upgrade X") and W(d,"Vraagt") and W(d,"windows_accept_eula"),d)
    d=go(r,"update"); c=calls(r); t("update: installs silently, reboot reported",d.get("result")=="ok" and d["updated"]=="3" and d.get("reboot")=="1" and d.get("changed")=="1" and d.get("health")!="bad" and c.count("quiet=True")==3,d)
    t("not downloaded twice, accents whole, task cleaned up","download KB2" not in c and "é voor" in d["log"] and "unregister" in c,d)
    b=ps(r,"bootid").stdout; ps(r,"reboot"); t("bootid stable and changes with a restart",b.strip()!="-" and b!=ps(r,"bootid").stdout and open(r+"/shutdown.args").read().strip()=="/r /t 5",{"log":b})
    q=mk("prb"); p=ps(q,"prereboot"); t("prereboot: not needed, baseline made",p.stdout.split()==["ready=1"] and "MSSQL" in open(q+"/Program Files/pve-update/services.base").read() and "3389" in open(q+"/Program Files/pve-update/ports.base").read(),{"log":p.stdout+p.stderr})
    p=ps(mk("prb2",pendingAt=0),"prereboot"); t("prereboot: needed",p.stdout.split()==["reboot=1","ready=1"],{"log":p.stdout+p.stderr})
    p=ps(r,"health"); t("health ok","health=ok" in p.stdout,{"log":p.stdout+p.stderr})
    d=go(r,"check","eula=1"); t("check does not accept a licence itself",d.get("avail")!="0" and "eula Met EULA" not in calls(r),d)
    d=go(r,"update","eula=1"); t("accept licence through the setting",d.get("updated")=="1" and "eula Met EULA" in calls(r),d)
    d=go(r,"update"); t("after that nothing to do",d.get("result")=="uptodate",d)
def b():
    d=go(mk("net",searchErr="80072EE2"),"update"); t("no network: stop right away, no repair",d.get("result")=="failed" and d.get("fatal")=="1" and "niet bereikbaar" in d["msg"] and "changed" not in d,d)
    d=go(mk("uit",disabled=1),"check"); t("disabled Windows Update stays off",d.get("fatal")=="1" and "bewust" in d["msg"],d)
    r=mk("defect",searchErr="8024000B",updates=[U("KB1")]); d=go(r,"check"); t("broken WU: check only reports",d.get("result")=="failed" and "fatal" not in d and "stop " not in calls(r),d)
    d=go(r,"update"); t("broken WU: rebuilt and updated",d.get("result")=="ok" and W(d,"gerepareerd") and "rename SoftwareDistribution.pve-update" in calls(r) and "rename catroot2.pve-update" in calls(r) and not [f for f in glob.glob(r+"/Windows/**",recursive=True) if "pve-update" in f],d)
    d=go(mk("defect2",searchErr="8024000B",keepErr=1),"update"); t("stays broken: proper error",d.get("result")=="failed" and "ook na reparatie" in d["msg"],d)
def c():
    r=mk("dism",updates=[U("KB1",err="80073712",fixedByDism=True),U("KB2")]); d=go(r,"update"); t("damaged component: DISM and again",d.get("result")=="ok" and d["updated"]=="2" and "RestoreHealth" in calls(r) and d.get("health")!="bad",d)
    d=go(mk("dismfout",dismCode=-2146498298,updates=[U("KB1",err="80073712")]),"update"); t("DISM fails: reported",d.get("result")=="failed" and W(d,"0x800F0906"),d)
    d=go(mk("deel",updates=[U("KB1",err="80070005"),U("KB2"),U("KB3",throw="80240017"),U("KB4",dlErr="80246007")]),"update"); t("partly failed: look into it",d.get("result")=="ok" and d["updated"]=="1" and d.get("health")=="bad" and W(d,"KB1") and W(d,"KB4") and not W(d,"KB3"),d)
    d=go(mk("defs",updates=[U("Def",cats=[DEF],err="80070643")]),"update"); t("failed virus definition does not count as an error",d.get("result")=="ok" and d.get("health")!="bad",d)
def verwijder():
    G="{11111111-2222-3333-4444-555555555555}"; apps=lambda: [dict(id=G,name="Wazuh Agent",cmd="MsiExec.exe /X"+G,wow=True,key=G),dict(id="Salt Minion",name="Salt Minion 3006.9 (Python 3)",cmd='"C:\\Program Files\\Salt Project\\Salt\\uninst.exe"',key="uninst.exe"),dict(id="X",name="Andere app",cmd="x.exe",key="x.exe")]
    pk=lambda *x: "drop="+base64.b64encode("\n".join(x).encode()).decode(); SM,WA="salt-minion|Salt Minion 3006.9 (Python 3)","wazuh-agent|Wazuh Agent"; BEI,WAZ=pk(SM,WA),pk(WA)
    r=mk("weg",apps=apps()); d=go(r,"check",BEI); t("--remove check: shows, removes nothing",d.get("agents")=="salt-minion wazuh-agent" and "uninstall" not in calls(r),d)
    d=go(r,"update"); t("without --remove everything stays","agents" not in d and "uninstall" not in calls(r),d)
    d=go(r,"update",BEI); c=calls(r); t("--remove: removed silently, other app stays",d.get("agents")=="salt-minion wazuh-agent" and f"/x {G} /qn /norestart" in c and "uninst.exe /S" in c and "x.exe" not in c and not d["warn"] and len(json.load(open(r+"/wu.json"))["apps"])==1,d)
    d=go(r,"update",BEI); t("second time nothing to do",d.get("result")=="uptodate" and "agents" not in d,d)
    r=mk("alleen",apps=apps(),updates=[U("KB1")],disabled=1); d=go(r,"remove",BEI); c=calls(r); t("remove: only remove, Windows Update left alone",d.get("result")=="ok" and d["agents"]=="salt-minion wazuh-agent" and d["msg"]=="salt-minion en wazuh-agent verwijderd" and "search" not in c and "install " not in c.replace("uninstall ",""),d)
    d=go(r,"remove",BEI); t("remove: second time nothing",d.get("result")=="uptodate" and not d.get("agents"),d)
    d=go(mk("alleenfout",apps=apps(),uninstErr=1603),"remove",WAZ); t("remove: failed with a reason",d.get("result")=="failed" and W(d,"code 1603"),d)
    d=go(mk("wegfout",apps=apps(),uninstErr=1603,updates=[U("KB1")]),"update",WAZ); t("removing fails: reported, updates go on","agents" not in d and W(d,"code 1603") and d.get("updated")=="1",d)
    r=mk("weguit",apps=apps(),disabled=1); d=go(r,"update",WAZ); t("also with Windows Update off",d.get("agents")=="wazuh-agent" and d.get("result")=="failed",d)
def g():
    WS="http://wsus:8530"; MU="7971f918-a847-4430-9279-4a52d1efe18d"
    r=mk("wsus",wsus=WS,updates=[U("KB1")]); d=go(r,"check"); t("default: through WSUS","bron 0" in calls(r) and WS in d["log"] and d["inst"]=="1",d)
    d=go(r,"update","eula=0","source=microsoft"); t("direct: Windows Update","bron 2" in calls(r) and d.get("updated")=="1" and "overgeslagen" in d["log"],d)
    r=mk("mu",wsus=WS,wuServices=["9482f4b4-e343-43b6-b170-9a65bc822c77",MU],updates=[U("SQL")]); d=go(r,"update","source=microsoft"); t("direct: other Microsoft products too","bron 3 "+MU in calls(r) and d.get("updated")=="1",d)
    r=mk("wsusweg",wsus=WS,wsusErr="8024402C",updates=[U("KB1")]); d=go(r,"update"); t("WSUS unreachable: points to the choice",d.get("fatal")=="1" and WS in d["msg"] and "--windows-source microsoft" in d["msg"],d)
    d=go(r,"update","source=microsoft"); t("WSUS unreachable, direct works",d.get("updated")=="1",d)
    r=mk("gpo",wsus=WS,directErr="8024002E",updates=[U("KB1")]); d=go(r,"update","source=microsoft"); t("policy forbids: report, repair or change nothing",d.get("fatal")=="1" and "beleid" in d["msg"] and "stop " not in calls(r) and "changed" not in d,d)
def e():
    d=go(mk("svc",breaks="MSSQL",updates=[U("KB1")]),"update"); t("service and port gone reported",d.get("health")=="bad" and W(d,"MSSQL") and W(d,"80") and not W(d,"edgeupdate"),d)
    t("nothing to wait for: it does not say that a restart may help","afterboot" not in d,d); d=go(mk("svcboot",breaks="MSSQL",updates=[U("KB1",reboot=True)]),"update"); t("a service gone while Windows waits for its restart: only then it shows",d.get("health")=="bad" and d.get("afterboot")=="1" and d.get("reboot")=="1" and W(d,"MSSQL"),d)
    for k in ("ondemand","manual"): d=go(mk("svc"+k,updates=[U("KB1")],**{"to_"+k:"MSSQL"}),"update"); t("a service that now starts another way but runs is fine: "+k,d.get("result")=="ok" and d.get("health")!="bad" and not W(d,"MSSQL"),d)
    d=go(mk("svcboth",breaks="MSSQL",to_manual="MSSQL",updates=[U("KB1")]),"update"); t("a service that starts another way and does not run is reported",d.get("health")=="bad" and W(d,"MSSQL"),d)
    r=mk("vol",free=2,freeAfter=2,updates=[U("KB1")]); d=go(r,"update"); t("full disk: install nothing",d.get("result")=="failed" and "vol" in d["msg"] and "install " not in calls(r),d)
    d=go(mk("vol2",free=4,freeAfter=9,updates=[U("KB1")]),"update"); t("tight: clean up first, then update",d.get("result")=="ok" and d["updated"]=="1",d)
    r=mk("eerst",rebootFirst=1,updates=[U("KB1")]); d=go(r,"check"); t("restart first: check reports it",d.get("prereboot")=="1",d)
    d=go(r,"update"); t("restart first: nothing forced",d.get("reboot")=="1" and W(d,"eerst herstarten") and "install " not in calls(r),d)
    r=mk("rep"); d=go(r,"repair"); t("repair: DISM and sfc",d.get("result")=="ok" and "sfc /scannow" in calls(r) and "RestoreHealth" in calls(r),d)
def f():
    r=mk("los"); p=ps(r,"poll","0"); t("poll without a run",base64.b64decode(p.stdout.strip()[4:]).startswith(b"state=none"),{"log":p.stdout+p.stderr})
    os.makedirs(r+"/Program Files/pve-update/work"); q=r+"/Program Files/pve-update/work/"; open(q+"status","w").write("state=running\neof=1\n"); open(q+"log","w").write("x"); open(q+"pid","w").write("999999")
    p=ps(r,"poll","0"); t("dead agent recognised",b"state=dead" in base64.b64decode(p.stdout.strip()[4:]),{"log":p.stdout+p.stderr})
    open(q+"pid","w").close(); p=ps(r,"poll","0"); t("still starting on a slow machine: not dead",b"state=running" in base64.b64decode(p.stdout.strip()[4:]),{"log":p.stdout+p.stderr})
    open(q+"pid","w").write(str(os.getpid())); p=ps(r,"start","check"); t("already busy: code 75",p.returncode==75 and "busy" in p.stdout,{"log":f"{p.returncode} {p.stdout}{p.stderr}"})
    p=ps(r,"onzin"); t("unknown verb: code 2",p.returncode==2,{"log":f"{p.returncode} {p.stdout}{p.stderr}"})
def opties():
    SEC="0FA1201D-4330-4FA8-8AE9-B877473B6441"; pk=lambda *x: base64.b64encode("\n".join(x).encode()).decode()
    r=mk("sec",updates=[U("Cumulatief",cats=[SEC]),U("Gewoon"),U("Def",cats=[DEF])]); d=go(r,"check"); t("counts security updates",d["sec"]=="1" and d["inst"]=="2",d)
    d=go(r,"check","sec=1"); t("security only: check",d["inst"]=="1" and d["later"]=="1" and "beveiligingsupdates" in d["msg"],d)
    d=go(r,"update","sec=1"); t("security only: the rest waits",d["updated"]=="2" and "install Gewoon" not in calls(r) and W(d,"1 gewone updates wachten"),d)
    r=mk("vast",updates=[U("Security Update for SQL Server 2019 CU (KB5)"),U("Update (KB77)"),U("Rest")]); d=go(r,"update","hold="+pk("microsoft-sql-server-2019","kb77")); t("held",d["updated"]=="1" and "install Rest" in calls(r) and W(d,"vastgezet"),d)
    G="{11111111-2222-3333-4444-555555555555}"; ap=[dict(id=G,name="Zabbix Agent (64-bit)",cmd="x",key=G),dict(id="N_is1",name="Notitie 2",cmd='"C:\\N\\unins000.exe"',key="unins000.exe"),dict(id="Q",name="QEMU guest agent",cmd="q.exe",key="q.exe"),dict(id="D",name="Onderdeel",cmd="d.exe",part=1,key="d.exe")]
    r=mk("soft",apps=ap); o=base64.b64decode(ps(r,"software").stdout.strip()[4:]).decode().split("\n"); t("software list",o==["+Notitie 2","+QEMU guest agent","+Zabbix Agent (64-bit)"],{"log":str(o)})
    D="drop="+pk("zabbix-agent|Zabbix Agent (64-bit)","notitie|Notitie 2","qemu|QEMU guest agent"); d=go(r,"check",D); t("own choice: check shows it",d["agents"]=="notitie zabbix-agent" and "uninstall" not in calls(r),d)
    d=go(r,"remove",D); t("own choice: gone silently, guest agent protected",d["agents"]=="notitie zabbix-agent" and "/VERYSILENT" in calls(r) and "q.exe" not in calls(r) and W(d,"beschermd"),d)
    r=mk("wuuit",searchErr="8024000B",updates=[U("KB1")]); d=go(r,"update","off=wu"); t("repairing off: only report",d["result"]=="failed" and "kies Repareren" in d["msg"] and "stop " not in calls(r),d)
    r=mk("krap3",free=5,updates=[U("KB1")]); d=go(r,"check"); t("tight disk reported",W(d,"GB vrij op C:"),d); d=go(r,"update","off=room","trim=1"); t("making room off, trim on",d["updated"]=="1" and "StartComponentCleanup" not in calls(r) and "trim C" in calls(r),d)
MS="source=microsoft"; SRCWEG=-2146498529     # 0x800F081F
def herstel():
    def F(name,code,by,want=None,**k):
        r=mk(name,updates=[U("KB1",err=code,fixedBy=by),U("KB2")],**k); d=go(r,"update",MS)
        t(f"{name}: {code} repaired through {by}",d.get("result")=="ok" and d["updated"]=="2" and d.get("health")!="bad" and W(d,"hersteld na fout 0x"+(want or code)),d); return r,d,calls(r)
    r,d,c=F("cachefout","8007000D","reset"); t("cache first: no DISM or sfc needed","RestoreHealth" not in c and "sfc" not in c and c.count("install KB1")==2 and c.count("install KB2")==1,d)
    F("onbekend","80248014","reset"); r,d,c=F("sfcfout","80073701","sfc"); t("store: DISM first, then sfc, not the cache",c.index("RestoreHealth")<c.index("sfc") and "stop " not in c,d)
    r,d,c=F("svcfout","80070422","msiserver",off=["msiserver"]); t("disabled service enabled","sc config msiserver start= demand" in c and W(d,"service msiserver was uitgeschakeld"),d)
    r=mk("dl",updates=[U("KB1",dlErr="80246007",fixedBy="reset")]); d=go(r,"update"); t("download error: cache anew",d.get("result")=="ok" and d["updated"]=="1",d)
    r=mk("vaag",updates=[U("KB1",err="80240022",fixedBy="reset",cbs=["Error                 CBS    Failed to stage [HRESULT = 0x8007000d - ERROR_INVALID_DATA]"])]); d=go(r,"update"); t("vague code: cause from CBS.log",W(d,"hersteld na fout 0x8007000D") and "RestoreHealth" not in calls(r),d)
    r=mk("vaag2",updates=[U("KB1",err="80070643",fixedBy="reset")],events=["Installation Failure: Windows failed to install the following update with error 0x80246007: KB1"]); d=go(r,"update"); t("vague code: cause from the event log",W(d,"0x80246007") and d.get("updated")=="1",d)
    CB=["Info                  CBS    =================================","(p)\tCSI Payload Corrupt\t\t\t(n)\t\t\tamd64_x_31bf3856ad364e35_10.0.20348.1_none_ab\\kapot.dll","(p)\tCBS MUM Missing\t\t\t(n)\t\t\tPackage_for_RollupFix~31bf3856ad364e35~amd64~~20348.2340.1.9","(p)\tCSI Manifest Corrupt\t(w)\t(Fixed)\twow64_goed.dll"]
    r=mk("kapot",dismCode=SRCWEG,updates=[U("KB1",err="80073712")],dismCbs=CB); d=go(r,"update",MS); c=calls(r)
    t("beyond repair: components named, next step",d.get("result")=="failed" and W(d,"beschadigd in Windows: kapot.dll, cumulatieve update 20348.2340.1.9") and W(d,"vervolg: zet de ISO van Windows Server 2022 Standard (build 20348)") and W(d,"al geprobeerd: updatecache") and not W(d,"goed.dll"),d)
    t("every repair exactly once",c.count("RestoreHealth")==1 and c.count("sfc ")==1 and c.count("stop wuauserv")==1 and d["log"].count("vraagt de Proxmox-host")==1,d)
    n=len(c); d=go(r,"update",MS); c=calls(r)[n:]; t("next night: not everything again","RestoreHealth" not in c and "stop " not in c and W(d,"kies Repareren") and "install KB1" in c,d)
    n=len(calls(r)); d=go(r,"repair",MS); t("Repair by hand: again","RestoreHealth" in calls(r)[n:],d)
def bron():
    X=[U("KB1",err="800F081F",fixedByDism=True)]; X2=lambda: [dict(X[0])]
    r=mk("iso",dismCode=SRCWEG,iso=dict(kind="wim",build=20348),updates=X2()); d=go(r,"update",MS); c=calls(r); t("DISM with a Windows ISO, right edition","/Source:WIM:D:\\sources\\install.wim:2" in c and d["updated"]=="1" and W(d,"DISM met Windows-ISO") and "vraagt de Proxmox" not in d["log"],d)
    r=mk("isofout",dismCode=SRCWEG,iso=dict(kind="esd",build=17763),updates=X2()); d=go(r,"update",MS); t("ISO of another version not used","/Source" not in calls(r) and d.get("result")=="failed" and W(d,"vervolg"),d)
    r=mk("isobad",dismCode=SRCWEG,dismSrc=SRCWEG,iso=dict(kind="wim",build=20348),updates=[U("KB1",err="800F081F")]); d=go(r,"update",MS); t("not with the ISO either: repair upgrade",W(d,"vervolg: reparatie-upgrade") and W(d,"backup"),d)
    Y=lambda: [U("KB1",err="80073712",fixedByDism=True)]
    r=mk("wsusbron",wsus="http://w:8530",dismWsus=1,updates=Y()); d=go(r,"update",MS); c=calls(r); t("WSUS: DISM at Microsoft for a while, then back",d.get("updated")=="1" and "RepairContentServerSource=2" in c and "regweg" in c and "servicing" not in json.load(open(r+"/wu.json")),d)
    r=mk("wsusbeleid",wsus="http://w:8530",servicing=1,updates=Y()); d=go(r,"update",MS); t("own policy stays","RepairContent" not in calls(r) and json.load(open(r+"/wu.json"))["servicing"]==1,d)
    r=mk("wsuseigen",wsus="http://w:8530",updates=Y()); d=go(r,"update"); t("source WSUS chosen: not redirected","RepairContent" not in calls(r),d)
def herstel2():
    r=mk("herstart",updates=[U("KB1",err="80070BC9")]); d=go(r,"update",MS); c=calls(r); t("restart first: reported, nothing broken",d.get("reboot")=="1" and W(d,"moet eerst herstarten") and "RestoreHealth" not in c and "stop " not in c,d)
    r=mk("beleid",updates=[U("KB1",err="8024002E")]); d=go(r,"update",MS); t("policy: no repair","RestoreHealth" not in calls(r) and "stop " not in calls(r),d)
    r=mk("geblokt",updates=[U("KB1",err="80070020")]); d=go(r,"update",MS); t("blocked: points to the virus scanner",W(d,"virusscanner"),d)
    r=mk("boot",bootFree=8,updates=[U("KB1",err="800F0922")]); d=go(r,"update",MS); t("full boot partition named",W(d,"nog maar 8 MB vrij"),d)
    r=mk("svcgpo",off=["bits"],scCode=5,updates=[U("KB1",err="80070422")]); d=go(r,"update",MS); t("service cannot be enabled: reported",W(d,"service bits is uitgeschakeld en niet aan te zetten"),d)
    r=mk("ssu",updates=[U("Cumulatief"),U("2026-12 Servicing Stack Update (KB9)")]); d=go(r,"update"); c=calls(r); t("servicing stack goes first",c.index("install 2026-12 Serv")<c.index("install Cumul"),d)
    r=mk("zoekdism",searchErr="80073712",searchFix="dism",updates=[U("KB1")]); d=go(r,"update",MS); t("searching broken: DISM repairs",d.get("updated")=="1" and W(d,"was defect en is gerepareerd (0x80073712)"),d)
    r=mk("uitwu",updates=[U("KB1",err="80073712",fixedByDism=True)]); d=go(r,"update","off=wu"); t("switch off: only report","RestoreHealth" not in calls(r) and W(d,"vanzelf repareren staat uit"),d)
def knop():
    H=[dict(title="KB1",result=4,code="80073712"),dict(title="KB0",result=2),dict(title="KB0",result=4,code="80070005"),dict(title="Security Intelligence Update",result=4,code="80070643")]
    r=mk("repvol",history=H,updates=[U("KB1",err="800F0831",fixedBy="reset"),U("KB2",reboot=True)]); d=go(r,"repair",MS); c=calls(r)
    t("Repair: read through, restore and update",d.get("result")=="ok" and d["updated"]=="2" and "0x80073712 KB1" in d["log"] and "80070005" not in d["log"] and "80070643" not in d["log"] and d.get("reboot")=="1" and all(x in c for x in("RestoreHealth","sfc /scannow","stop wuauserv")),d)
    r=mk("repgoed"); d=go(r,"repair",MS); t("Repair: nothing broken, cache stays",d.get("result")=="ok" and "in orde" in d["msg"] and "stop " not in calls(r) and not d["warn"],d)
    r=mk("repkapot",dismCode=SRCWEG); d=go(r,"repair",MS); t("Repair: beyond repair is failed",d.get("result")=="failed" and W(d,"vervolg"),d)
    r=mk("klok",searchErr="80072F8F",clock=1,updates=[U("KB1")]); d=go(r,"repair",MS); t("clock set right",d.get("updated")=="1" and "w32tm /resync" in calls(r),d)
    r=mk("proxy",searchErr="80072EFD",proxy="proxy.lan:3128"); d=go(r,"repair",MS); t("proxy named, nothing repaired",d.get("net")=="1" and W(d,"proxy.lan:3128") and "RestoreHealth" not in calls(r),d)
    r=mk("repvolschijf",free=4,freeAfter=9); d=go(r,"repair",MS); t("Repair makes room first",calls(r).index("StartComponentCleanup")<calls(r).index("RestoreHealth"),d)
def audit():
    Q="/Program Files/pve-update/"
    r=mk("oudcache",updates=[U("KB1")]); os.makedirs(r+"/Windows/SoftwareDistribution.pve-update/Download"); open(r+"/Windows/SoftwareDistribution.pve-update/Download/groot","w").write("x")
    d=go(r,"check"); a=os.path.isdir(r+"/Windows/SoftwareDistribution.pve-update"); d=go(r,"update"); t("old cache from before cleaned up, not during a check",a and not os.path.isdir(r+"/Windows/SoftwareDistribution.pve-update") and d.get("result")=="ok",d)
    r=mk("vastsvc",stuck=["wuauserv"],updates=[U("KB1",err="8007000D",fixedBy="reset")]); d=go(r,"update",MS); c=calls(r); t("stuck service: wait 90 seconds at most, then on again","eindeloos" not in c and "wacht wuauserv 90" in c and "startsvc wuauserv" in c and "startsvc appidsvc" in c and d.get("state")=="done",d)
    r=mk("opslot",locked=1,updates=[U("KB1",err="8007000D")]); d=go(r,"update",MS); t("cache cannot be moved: do not claim it is new",d.get("result")=="failed" and not W(d,"updatecache") and "startsvc wuauserv" in calls(r),d)
    r=mk("wmi"); os.makedirs(r+Q+"work"); w=r+Q+"work/"; open(w+"status","w").write("state=running\neof=1\n"); open(w+"log","w").write("x")
    k=subprocess.Popen([PW,"-NoProfile","-Command","Start-Sleep 60"],env=ENV); open(w+"pid","w").write(str(k.pid)); m=json.load(open(r+"/wu.json")); m["wmiDown"]=1; json.dump(m,open(r+"/wu.json","w")); time.sleep(1)
    st=lambda: base64.b64decode(ps(r,"poll","0").stdout.strip()[4:]); a=st(); b=ps(r,"start","check"); k.kill(); k.wait(); z=st()
    t("WMI falters: agent still alive, no second one next to it",b"state=running" in a and b.returncode==75 and os.path.exists(w+"pid") and b"state=dead" in z,{"log":f"{a} {b.stdout} {b.stderr} {z}"})
    SR=['Info                  CSI    00000a [SR] Cannot repair member file [l:9]"kapot.dll" of X, Version = 10.0, hash mismatch','Info                  CSI    00000b [SR] Cannot repair member file [l:9]"later.dll" of X, Version = 10.0','Info                  CSI    00000c [SR] Repairing corrupted file [l:20]"\\??\\C:\\Windows"\\[l:9]"later.dll" from store']
    d=go(mk("sfcrest",sfcCbs=SR),"repair",MS); t("sfc could not repair everything: not 'fine'",d.get("health")=="bad" and W(d,"beschadigd in Windows: kapot.dll") and not W(d,"later.dll") and "in orde" not in d["msg"],d)
    d=go(mk("sfcgoed",sfcCbs=SR[1:]),"repair",MS); t("sfc repaired everything: fine","in orde" in d["msg"] and not d["warn"] and "health" not in d,d)
    X=lambda: [U("KB1",err="800F081F",fixedByDism=True)]
    for own,iso,goed in ((19045,19041,1),(26200,26100,1),(22631,22621,1),(19045,18362,0)):
        r=mk(f"iso{own}{iso}",build=own,dismCode=SRCWEG,iso=dict(kind="wim",build=iso),updates=X()); d=go(r,"update",MS); t(f"ISO {iso} with Windows {own}: {'fits' if goed else 'does not fit'}",("/Source:WIM" in calls(r))==bool(goed),d)
    r=mk("dismlos",dismCode=14098,iso=dict(kind="wim",build=20348),updates=X()); d=go(r,"update",MS); t("DISM error as a bare number: the ISO after all","/Source:WIM" in calls(r) and d.get("updated")=="1",d)
    d=go(mk("dismlos2",dismCode=14098,updates=[U("KB1",err="80073712")]),"update",MS); t("DISM error reported readably",W(d,"0x80073712") and not W(d,"0x00003712"),d)
    r=mk("bezig",busy=1,updates=[U("KB1"),U("KB2")]); d=go(r,"update",MS); c=calls(r); t("Windows installs by itself: force or repair nothing",d.get("result")=="failed" and "installeert zelf" in d["msg"] and "install " not in c and "RestoreHealth" not in c and "stop " not in c,d)
    G="{11111111-2222-3333-4444-555555555555}"; dr=lambda n: "drop="+base64.b64encode(f"x|{n}".encode()).decode()
    for n,app,want in (("eigen",dict(id="App",cmd='"C:\\A\\uninst.exe" /product=42',key="uninst.exe"),"uninst.exe /S /product=42"),("msi",dict(id="App",cmd=f"MsiExec.exe /I{G}",key=G),f"/x {G} /qn /norestart"),("bundel",dict(id=G,cmd=f'"C:\\PC\\{G}\\setup.exe" /uninstall',quiet=f'"C:\\PC\\{G}\\setup.exe" /uninstall /quiet',key="setup.exe"),"setup.exe /uninstall /quiet"),("al",dict(id="App",cmd="C:\\A B\\un.exe /S",key="un.exe"),"un.exe /S\n")):
        r=mk("weg"+n,apps=[dict(app,name="Appje")]); d=go(r,"remove",dr("Appje")); t(f"removing with its own command: {n}",want in calls(r) and d.get("result")=="ok",dict(d,log=calls(r)))
    r=mk("rundll",apps=[dict(id="App",name="Appje",cmd="rundll32.exe a.dll,b",key="zzz")]); d=go(r,"remove",dr("Appje")); t("no silent removal possible: start nothing","uninstall" not in calls(r) and W(d,"geen verwijderprogramma"),d)
    V=lambda: [U("Def",cats=[DEF],err="80070643")]; d=go(mk("defoud",updates=V(),defAge=5),"update"); e=go(mk("defvers",updates=V(),defAge=0),"update"); t("old virus definitions reported, fresh ones not",W(d,"virusdefinities niet bijgewerkt") and d.get("health")!="bad" and not e["warn"],d)
    r=mk("winre",updates=[U("2024-01 Security Update (KB5034441)",err="80070643")]); d=go(r,"update",MS); t("recovery partition too small: explanation instead of repairing",W(d,"herstelpartitie") and W(d,"KB5028997") and "RestoreHealth" not in calls(r),d)
    def sd(r,body): f=r+"/Windows/System32/shutdown.exe"; open(f,"w").write("#!/bin/sh\n"+body); os.chmod(f,0o755)
    r=mk("sd1"); sd(r,"echo toegang geweigerd; exit 5\n"); p=ps(r,"reboot"); t("refused restart passed on",p.returncode==1 and "code 5" in p.stdout,{"log":p.stdout+p.stderr})
    # an exit code above 255 is not possible here: the fake pretends
    src=open(r+Q+"agent.ps1").read().replace("-eq 1190","-eq 119").replace("-ne 1115","-ne 111")
    r=mk("sd2"); open(r+Q+"agent.ps1","w").write(src); sd(r,f'echo "$@" >>"{r}/sd"; if [ "$1" = /r ] && [ ! -f "{r}/a" ]; then exit 119; fi; [ "$1" = /a ] && touch "{r}/a"; exit 0\n'); p=ps(r,"reboot"); t("restart was already planned: replaced by now",p.returncode==0 and open(r+"/sd").read().split("\n")[:3]==["/r /t 5","/a","/r /t 5"],{"log":p.stdout+p.stderr})
    r=mk("sd3"); open(r+Q+"agent.ps1","w").write(src); sd(r,"exit 111\n"); p=ps(r,"reboot"); t("already shutting down: fine",p.returncode==0,{"log":p.stdout+p.stderr})
    r=mk("stat",updates=[U("KB1")]); d=go(r,"update"); b=open(r+Q+"work/status").read(); t("status: fixed size, one end",len(b)==8192 and b.count("eof=1")==1 and d.get("result")=="ok",d)
    # full disk: log, message and baseline cannot be written
    r=mk("vollog",updates=[U("KB1"),U("Vraagt",input=True)]); m=open(r+Q+"agent.ps1").read(); open(r+Q+"agent.ps1","w").write(m.replace("function Write-Shared([string]$Path, [string]$Text, [bool]$Append) {\n","function Write-Shared([string]$Path, [string]$Text, [bool]$Append) {\n    if ($Path -match '(log|warn|base)$' -and $Text) { throw [System.IO.IOException]::new('There is not enough space on the disk.') }\n")); d=go(r,"update"); t("full disk does not break off an update",d.get("result")=="ok" and d.get("updated")=="1",d)
def audit2():
    X=lambda: [U("KB1",err="800F081F",fixedByDism=True)]; I=lambda: dict(kind="wim",build=20348)
    for n,code in (("0915",0x800F0915-2**32),("2",2)): r=mk("dism"+n,dismCode=code,iso=I(),updates=X()); d=go(r,"update",MS); t(f"DISM without repair files, code {n}: the ISO after all","/Source:WIM" in calls(r) and d.get("updated")=="1",d)
    r=mk("dismvol",dismCode=112,iso=I(),updates=[U("KB1",err="80073712")]); d=go(r,"update",MS); t("DISM on a full disk: an ISO does not help","/Source" not in calls(r) and "vraagt de Proxmox" not in d["log"],d)
    r=mk("turks",culture="tr-TR",dismCode=SRCWEG,iso=I(),updates=X()); d=go(r,"update",MS); t("Turkish Windows: the source of DISM is spelled right","/Source:WIM:D:" in calls(r) and d.get("updated")=="1",d)
    r=mk("inno",apps=[dict(id="Notitie_is1",name="Appje",cmd='"C:\\N\\unins000.exe"',quiet='"C:\\N\\unins000.exe" /SILENT',key="unins000.exe")]); d=go(r,"remove","drop="+base64.b64encode(b"x|Appje").decode()); t("Inno Setup: no questions and no restart of its own","unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART" in calls(r) and d.get("result")=="ok",dict(d,log=calls(r)))
    # what must work according to the owner, with a real web server that has a certificate of its own
    import http.server,ssl,threading
    class Site(http.server.BaseHTTPRequestHandler):
        def log_message(s,*a): pass
        def do_GET(s): s.send_response({"/goed":200,"/door":302}.get(s.path,503)); s.send_header("Location","/goed"); s.send_header("Content-Length","0"); s.end_headers()
    key=T+"/k.pem"; subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-keyout",key,"-out",T+"/c.pem","-days","2","-subj","/CN=nep"],check=True,capture_output=True); tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.minimum_version=ssl.TLSVersion.TLSv1_2; tls.load_cert_chain(T+"/c.pem",key)
    L=[http.server.ThreadingHTTPServer(("127.0.0.1",0),Site) for _ in "ab"]; L[1].socket=tls.wrap_socket(L[1].socket,server_side=True); [threading.Thread(target=x.serve_forever,daemon=True).start() for x in L]; A,S=[x.server_address[1] for x in L]
    for want,items in ((["yes","yes","no","no"],["service:MSSQL","service:W3SVC op het scherm","service:Spooler","service:MSS"]),(["yes","no"],["tcp:3389","tcp:338"]),(["200","302","503","200",""],[f"http://127.0.0.1:{A}/goed",f"http://127.0.0.1:{A}/door",f"http://127.0.0.1:{A}/ziek",f"https://127.0.0.1:{S}/goed","http://127.0.0.1:1/"]),(["?"],["iets"])):
        p=ps(mk("werkt"+items[0].partition(":")[0]),"works",base64.b64encode("\n".join(items).encode()).decode()); t("what must work: "+items[0].partition(":")[0],[x[2:] for x in p.stdout.splitlines() if x.startswith("w=")]==want,{"log":p.stdout+p.stderr})
    d=go(mk("poort",ports=[80,7680],portsAfter=[80],updates=[U("KB1")]),"update"); t("the port of the download service may go",d.get("health")!="bad" and not d["warn"],d)
    d=go(mk("poort2",ports=[80,443],portsAfter=[80],updates=[U("KB1")]),"update"); t("another port may not",d.get("health")=="bad" and W(d,"443"),d)
    for sku,name,want in ((4,"Microsoft Windows 11 Entreprise","enterprise"),(164,"Microsoft Windows 11 Pro Education","client"),(48,"Microsoft Windows 11 Pro","client"),(121,"Microsoft Windows 11 Education","enterprise"),(125,"Microsoft Windows 11 Enterprise LTSC","ltsc")):
        p=ps(mk(f"sku{sku}",sku=sku,caption=name),"probe"); t(f"edition: {name}",f"kind={want}" in p.stdout.split(),{"log":p.stdout+p.stderr})
    d=go(mk("nietnodig",updates=[U("KB3",throw="80240017"),U("KB1")]),"update"); t("no longer needed: said in the log","niet meer nodig: KB3" in d["log"] and d["updated"]=="1",d)
def wrap(x):
    try: x()
    except Exception as ex: import traceback; traceback.print_exc(); res.append(False)
with ThreadPoolExecutor(6) as ex: list(ex.map(wrap,[a,b,c,e,f,g,verwijder,opties,herstel,herstel2,bron,knop,wie,audit,audit2]))
print(sum(res),"passed",len(res)-sum(res),"failed"); shutil.rmtree(T,ignore_errors=True) if all(res) else print("kept:",T); sys.exit(not all(res))
