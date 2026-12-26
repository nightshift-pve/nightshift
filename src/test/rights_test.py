# Rights from Proxmox and turning machines on and off, with the real web interface
import os, glob, json, shutil, subprocess, sys; H0=os.path.dirname(os.path.abspath(__file__)); src=open(H0+"/web_test.py").read(); src=src[:src.index("\nTT=T;")]
src=src.replace("os.path.abspath(__file__)",repr(H0+"/web_test.py"),1).replace("PVU_DORUN=s.d",'PVU_POWERWAIT="0.05",PVU_DORUN=s.d',1); exec(compile(src,"web","exec"))
T=lambda n,c,x="": (setattr(s,"out",str(x)),s.t("rights: "+n,c))
def cfg(acl): open(s.d+"/pve/user.cfg","w").write(CFG+acl)
T("no entry without rights in Proxmox",api("login",user="vreemd",realm="pve",password=PWS["vreemd@pve"])["code"]==403)
cfg("acl:1:/:vreemd@pve:PVEAuditor:\n"); V=inlog("vreemd")["session"]; o=api("overview",V); T("PVEAuditor views",o["code"]==200 and o["role"]==1,o.get("error"))
sp=dict(act="check",os=["linux"],nodes=[],pick=[],skip=[],flags=[])
T("and may start nothing",api("power",V,keys=["101"],doe="uit")["code"]==403)
cfg("acl:1:/vms:vreemd@pve:PVEVMAdmin:\n"); T("another role works at once",api("overview",V)["role"]==2)
T("operating may not change settings",api("configset",V,scope="cluster",values={"parallel":3})["code"]==403)
T("operating may not turn off hard",api("power",V,keys=["101"],doe="uit",hard=True)["code"]==403)
cfg("acl:1:/:vreemd@pve:Administrator:\n"); a=api("access",V); T("Administrator is managing",a["role"]==3 and ["vreemd@pve",3,["Administrator"]] in a["people"] and a["pve"] is True,a.get("people"))
z=api("configset",V,scope="cluster",values={"proxmox_roles":False}); T("does not lock itself out",z["code"]==409,z)
z=api("configset",V,scope="node",values={"proxmox_roles":True}); T("not per node",z["code"]==409,z)
cfg("acl:1:/:vreemd@pve:Administrator:\nacl:1:/vms/101:vreemd@pve:NoAccess:\n"); T("no access somewhere is no access anywhere",api("overview",V)["code"]==401)
cfg("acl:1:/:vreemd@pve:Administrator:\n"); V=inlog("vreemd")["session"]; J=inlog("jan")["session"]
z=api("configset",J,scope="cluster",values={"proxmox_roles":False}); T("a member of the group may turn it off",z["code"]==200,z); T("then Proxmox managing is out at once",api("overview",V)["code"]==401 and api("overview",J)["code"]==200)
T("and does not get in",api("login",user="vreemd",realm="pve",password=PWS["vreemd@pve"])["code"]==403)
z=api("configset",J,scope="cluster",values={"proxmox_roles":None}); T("on again",z["code"]==200 and any(p[0]=="vreemd@pve" for p in api("access",J)["people"]))
open(s.d+"/pve/nightshift.toml","a").write("\nkapot = [\n"); T("broken settings: only the groups","vreemd@pve" not in [p[0] for p in api("access",J).get("people",[])] and api("overview",J)["code"]==200)
t=open(s.d+"/pve/nightshift.toml").read().replace("\nkapot = [\n",""); open(s.d+"/pve/nightshift.toml","w").write(t)
# on and off
rij=lambda k: next(m for m in api("overview",J)["machines"] if m["key"]==k); stand=lambda k: open(f"{s.d}/status/{k}").read()
def wacht(f,n=60):
    for _ in range(n):
        if f(): return True
        time.sleep(.25)
    return False
def klaar(k): return wacht(lambda: not rij(k).get("pw"))
T("machine is running",stand("101")=="running"); z=api("power",J,keys=["101"],doe="uit"); T("turning off works",z["code"]==200,z); T("and then it is off",klaar("101") and stand("101")=="stopped" and rij("101")["t"]=="staat uit" and rij("101")["s"]=="no",rij("101"))
T("shut down properly, not hard",s.calls("status/shutdown") and not s.calls("status/stop"))
z=api("power",J,keys=["101"],doe="aan"); T("on again",z["code"]==200 and klaar("101") and stand("101")=="running",z); T("and is checked after that",wacht(lambda: rij("101")["s"] in("up","ok","bad"),80),rij("101"))
L=[x for x in glob.glob(s.d+"/log/20*-*/plan.json")] or glob.glob(s.d+"/**/plan.json",recursive=True); lab=[json.load(open(x)) for x in L]; T("that check has a name of its own",any(x["label"]=="controle na het aanzetten" and x["targets"]==["101"] for x in lab),[(x["label"],x["targets"]) for x in lab])
# something is active already: the check does not lapse, but waits
api("power",J,keys=["101"],doe="uit"); klaar("101"); n0=len(glob.glob(s.d+"/**/plan.json",recursive=True)); at0=rij("101")["at"]
os.makedirs(s.d+"/pve/pve-update.lock"); w=subprocess.Popen([sys.executable,"-c","import time;time.sleep(9)","nightshift"]); json.dump({"node":"pve1","pid":w.pid,"run":"x"},open(s.d+"/pve/pve-update.lock/owner","w"))
api("power",J,keys=["101"],doe="aan"); T("something active already: it says a check follows",wacht(lambda: rij("101")["t"]=="controle volgt") and rij("101")["chk"] is True and w.poll() is None,rij("101"))
T("and it is not there yet then",len(glob.glob(s.d+"/**/plan.json",recursive=True))==n0); w.wait(); T("after that it is checked anyway",wacht(lambda: rij("101")["s"] in("up","ok","bad") and rij("101")["at"]!=at0,120) and not rij("101").get("chk"),rij("101"))
s.c["doof"]=[102]; s.save(); api("power",J,keys=["102"],doe="uit"); T("does not shut down: stays on and it says so",klaar("102") and stand("102")=="running" and rij("102").get("pwe") and rij("102")["s"]!="no",rij("102"))
api("power",J,keys=["102"],doe="uit",hard=True); T("turn off hard",klaar("102") and stand("102")=="stopped" and bool(s.calls("status/stop")))
s.c["nostart"]=[102]; s.save(); api("power",J,keys=["102"],doe="aan"); T("starting fails: with a reason",klaar("102") and "start failed" in rij("102")["pwe"][1] and rij("102")["t"]=="staat uit",rij("102"))
T("nonsense refused",[api("power",J,**b)["code"] for b in(dict(keys=[],doe="uit"),dict(keys=["host:pve1"],doe="uit"),dict(keys=["999"],doe="uit"),dict(keys=["101"],doe="x"),dict(keys="101",doe="uit"),dict(keys=[["x"]],doe="uit"),dict(keys=["../x"],doe="aan"))]==[400]*7)
T("is in the log",any("uitgezet: " in x["what"] and "hard" in x["what"] for x in api("access",J)["log"]))
for q in (web,gate,do): q.terminate()
for q in (web,gate,do): q.wait(10)
s.end() if hasattr(s,"end") else None
print(sum(res),"passed",len(res)-sum(res),"failed"); shutil.rmtree(globals().get("T0") or s.d,ignore_errors=True) if all(res) else None; sys.exit(not all(res))
