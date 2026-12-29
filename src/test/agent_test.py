import os; os.environ.setdefault("PVU_LANG","nl")
import json,os,re,subprocess,sys,time,shutil,base64,threading
H=os.path.dirname(os.path.abspath(__file__)); T=H+"/roots"; shutil.rmtree(T,ignore_errors=True)
ok=bad=0
def mk(name,state,files=()):
    r=f"{T}/{name}"
    for d in("etc/apt/sources.list.d","var/lib/dpkg","var/lib/apt/lists","usr/share/keyrings","boot"): os.makedirs(f"{r}/{d}")
    open(r+"/etc/os-release","w").write('ID=debian\nPRETTY_NAME="Debian 13"\nVERSION_CODENAME=trixie\n')
    open(r+"/usr/share/keyrings/proxmox-archive-keyring.gpg","w").close()
    json.dump(state,open(r+"/state.json","w"))
    for p,c in files: open(f"{r}/{p}","w").write(c)
    return r
def go(r,mode,*args):
    env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin",PVU_LOCKWAIT="0",PVU_SETTLE="0")
    ag=H+"/../agent.sh"
    subprocess.run(["dash",ag,"start",mode,*args],env=env,stdout=subprocess.DEVNULL,check=True)
    for _ in range(150):
        o=subprocess.run(["dash",ag,"poll","0"],env=env,capture_output=True,text=True).stdout
        d={};w=[]
        for l in o.splitlines():
            k,_,v=l.partition("=")
            (w.append(v) if k=="warn" else d.__setitem__(k,v))
        if d.get("state") in("done","dead"): break
        time.sleep(.1)
    for _ in range(200):        # it has reported "done", but is only gone a moment later
        try: os.kill(int(open(r+"/var/lib/pve-update/work/pid").read()),0)
        except (OSError,ValueError): break
        time.sleep(.05)
    d["warn"]=w; d["log"]=base64.b64decode(d["log"]).decode(); return d
def t(name,cond,d=None):
    global ok,bad
    if cond: ok+=1; print("  ok  ",name)
    else: bad+=1; print("  FAIL",name); print({k:v for k,v in d.items() if k!="log"} if isinstance(d,dict) else d); print(d["log"][-1500:] if isinstance(d,dict) else "")
def W(d,x): return any(x in w for w in d["warn"])
rd=lambda p: open(p).read()
E9='Types: deb\nURIs: https://enterprise.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-enterprise\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n'
C9='# mijn notitie\nTypes: deb\nURIs: https://enterprise.proxmox.com/debian/ceph-squid\nSuites: trixie\nComponents: enterprise\nEnabled: yes\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n\nTypes: deb\nURIs: http://ander.example/x\nSuites: trixie\nComponents: main\n'
D="etc/apt/sources.list.d/"
print("enterprise-repo")
r=mk("pve9",{"up":["pve-manager","libc6"]},[(D+"pve-enterprise.sources",E9),(D+"ceph.sources",C9)])
d=go(r,"check","role=host"); t("check does not change the repo",rd(r+"/"+D+"pve-enterprise.sources")==E9 and d["ent"]=="1" and W(d,"zet deze om") and d["inst"]=="2",d)
d=go(r,"update","role=host"); e=rd(r+"/"+D+"pve-enterprise.sources"); n=rd(r+"/"+D+"pve-update-pve.sources"); c=rd(r+"/"+D+"ceph.sources")
t("pve9 converted",d["result"]=="ok" and "Enabled: no" in e and "Components: pve-no-subscription" in n and "Suites: trixie" in n and "Signed-By: /usr" in n,d)
t("ceph off, note and other repo intact, no new ceph repo",c.count("Enabled: no")==1 and "Enabled: yes" not in c and "# mijn notitie" in c and c.rstrip().endswith("Components: main") and not os.path.exists(r+"/"+D+"pve-update-ceph-squid.sources"),d); 
bk=os.listdir(r+"/var/lib/pve-update/repo-backup"); t("original kept",rd(f"{r}/var/lib/pve-update/repo-backup/{bk[0]}/pve-enterprise.sources")==E9,d)
t("/etc kept",any(x.startswith("etc-") for x in os.listdir(r+"/var/lib/pve-update/host-backup")),d)
d=go(r,"update","role=host"); t("second time does nothing",d["result"]=="uptodate" and not W(d,"enterprise"),d)
r=mk("pve8",{"ceph":1},[(D+"pve-enterprise.list","deb https://enterprise.proxmox.com/debian/pve bookworm pve-enterprise\n"),(D+"ceph.list","deb [arch=amd64 signed-by=/k.gpg] https://enterprise.proxmox.com/debian/ceph-quincy bookworm enterprise\n")])
d=go(r,"repair","role=host"); t("pve8 .list + ceph",d["result"]=="ok" and rd(r+"/"+D+"pve-enterprise.list").startswith("# uitgezet") and rd(r+"/"+D+"pve-update-pve.list").endswith("deb http://download.proxmox.com/debian/pve bookworm pve-no-subscription\n") and "deb [signed-by=/k.gpg] http://download.proxmox.com/debian/ceph-quincy bookworm no-subscription" in rd(r+"/"+D+"pve-update-ceph-quincy.list"),d)
r=mk("alnosub",{},[(D+"pve-enterprise.sources",E9),("etc/apt/sources.list","deb http://download.proxmox.com/debian/pve trixie pve-no-subscription\n")])
d=go(r,"repair","role=host"); t("no duplicate no-subscription",d["result"]=="ok" and not os.path.exists(r+"/"+D+"pve-update-pve.sources"),d)
r=mk("betaald",{"sub":"active"},[(D+"pve-enterprise.sources",E9)])
d=go(r,"repair","role=host"); t("stays with a subscription",rd(r+"/"+D+"pve-enterprise.sources")==E9,d)
r=mk("vreemd",{"sub":"stuk"},[(D+"pve-enterprise.sources",E9)])
d=go(r,"repair","role=host"); t("unknown status: do not change, do report",rd(r+"/"+D+"pve-enterprise.sources")==E9 and W(d,"niet aangepast"),d)
print("repair")
d=go(mk("half",{"half":["foo"],"up":["a"]}),"update"); t("half installed",d["result"]=="ok" and W(d,"gerepareerd"),d)
d=go(mk("koppig",{"half":["foo"],"stubborn":["foo"]}),"repair"); t("reinstall a stubborn package",d["result"]=="ok",d)
d=go(mk("deps",{"deps":1}),"repair"); t("dependencies",d["result"]=="ok",d)
d=go(mk("ow",{"deps":1,"overwrite":1}),"repair"); t("file conflict",d["result"]=="ok" and W(d,"force-overwrite"),d)
d=go(mk("owh",{"deps":1,"overwrite":1}),"repair","role=host"); t("do not force a file conflict on a host",d["result"]=="failed",d)
d=go(mk("fixrem",{"deps":1,"fixremv":["openssh-server"]}),"repair"); t("refuse a repair that removes ssh",d["result"]=="failed" and W(d,"openssh-server"),d)
r=mk("dbrest",{"statusdb":1},[("var/lib/dpkg/status","Package: bash\n"),("var/lib/dpkg/status-old","Package: oud\n")]); os.makedirs(r+"/var/lib/dpkg/updates"); open(r+"/var/lib/dpkg/updates/0001","w").write("KAPOT"); d=go(r,"repair"); t("only a separate update file broken: database stays",d["result"]=="ok" and rd(r+"/var/lib/dpkg/status")=="Package: bash\n" and W(d,"restbestanden") and not os.listdir(r+"/var/lib/dpkg/updates"),d)
r=mk("db",{"statusdb":1},[("var/lib/dpkg/status","KAPOT"),("var/lib/dpkg/status-old","Package: bash\n")]); d=go(r,"repair"); t("dpkg database repaired",d["result"]=="ok" and "bash" in rd(r+"/var/lib/dpkg/status"),d)
d=go(mk("lock",{"lock":3,"up":["a"]}),"update"); t("waits for the lock",d["result"]=="ok" and "bezet" in d["log"],d)
r=mk("hash",{"hash":1},[("var/lib/apt/lists/x","x")]); d=go(r,"update"); t("broken lists",d["result"]=="uptodate",d)
d=go(mk("suite",{"suite":1}),"update"); t("stable->oldstable",d["result"]=="uptodate" and not d["warn"],d)
d=go(mk("dood",{"deadrepo":1,"up":["a"]}),"update"); t("dead repo reported, the rest goes on",d["result"]=="ok" and W(d,"bestaat niet"),d)
d=go(mk("off",{"offline":1}),"update"); t("offline = failed",d["result"]=="failed" and d.get("changed")!="1",d)
print("upgrade")
d=go(mk("retry",{"up":["a"],"upfail":1}),"update"); t("fails, repairs, second time fine",d["result"]=="ok" and d["updated"]=="1",d)
d=go(mk("stuk",{"up":["a"],"upfail":9}),"update"); t("keeps failing",d["result"]=="failed" and "dpkg: error" in d["msg"],d)
d=go(mk("remv",{"up":["a"],"remv":["nginx"]}),"update"); t("important package: safe upgrade",d["result"]=="ok" and W(d,"nginx"),d)
d=go(mk("remvh",{"up":["a"],"remv":["proxmox-ve"]}),"update","role=host"); t("host: proxmox-ve gone = refuse",d["result"]=="failed" and "proxmox-ve" in d["msg"],d)
d=go(mk("svc",{"up":["a"],"breaksvc":1,"ports":[22,443]}),"update"); t("service and port gone",d.get("health")=="bad" and W(d,"nginx") and W(d,"443"),d)
r=mk("auto",{"auto":["oud1","oud2"],"local":["eigen-app"],"hold":["foo"],"up":["z"],"newconf":1}); d=go(r,"update"); t("autoremove, local, hold, config",d["autoremoved"]=="2" and d["removed"].split()==["oud1","oud2"] and d["msg"]=="1 pakketten, 2 opgeruimd" and W(d,"eigen-app") and W(d,"hold") and W(d,"dpkg-dist"),d)
d=go(mk("auto2",{"auto":["postgresql-15"]}),"update"); t("autoremove of a database refused",W(d,"postgresql-15") and "autoremoved" not in d,d)
d=go(mk("noauto",{"auto":["oud"]}),"update","autoremove=0"); t("--no-autoremove","autoremoved" not in d,d)
d=go(mk("vol",{"free":100,"up":["a"]}),"update"); t("full disk",d["result"]=="failed" and "vol" in d["msg"],d)
r=mk("kern",{},[("boot/vmlinuz-6.17.2-1-pve",""),("boot/vmlinuz-6.17.10-1-pve","")]); d=go(r,"update","role=host"); t("new kernel = reboot",d.get("reboot")=="1",d)
fl=lambda k: subprocess.run(["dash","-c",re.search(r"(?ms)^kflavour\(\).*?^\}",open(H+"/../agent.sh").read())[0]+f"\nkflavour {k}"],capture_output=True,text=True).stdout.strip()
t("kind of kernel",[fl(k) for k in("6.8.0-45-generic","6.12.41+deb13-amd64","6.1.0-0.deb11.13-amd64","6.1.0-0.deb11.21-cloud-amd64","6.1.0-rpi7-rpi-v8","6.6.51+rpt-rpi-v8","6.17.2-1-pve","5.10.0-0.bpo.15-amd64")]==["generic","amd64","amd64","cloud-amd64","rpi-v8","rpi-v8","pve","amd64"],[fl("5.10.0-0.bpo.15-amd64")])
r=mk("kern2",{},[("boot/vmlinuz-6.17.2-1-pve",""),("boot/vmlinuz-6.8.12-1-pve","")]); d=go(r,"update","role=host"); t("newest already running",d.get("reboot")!="1",d)
r=mk("snelcheck",{"up":["a"],"deadrepo":1},[("var/lib/apt/lists/deb.debian.org_dists_trixie_InRelease","x"),("var/lib/apt/lists/lock","")]); d=go(r,"check"); u=[l for l in rd(r+"/calls").splitlines() if " update" in l]
t("check: one attempt per repo, short wait",len(u)==1 and "Acquire::Retries=1" in u[0] and "Timeout=15" in u[0] and W(d,"dood.example") and d["result"]=="ok",d)
t("check: starts with existing lists",rd(r+"/lists-seen")=="deb.debian.org_dists_trixie_InRelease partial" and not os.path.exists(r+"/var/lib/pve-update/lists"),d)
r=mk("volcheck",{"up":["a"],"free":500},[("var/lib/apt/lists/deb.debian.org_dists_trixie_InRelease","x")]); d=go(r,"check"); t("check: copies no lists on a full disk",rd(r+"/lists-seen")=="partial" and d["result"]=="ok",d)
r=mk("snelrun",{"up":["a"],"deadrepo":1}); d=go(r,"update"); t("a run keeps trying more often",len([l for l in rd(r+"/calls").splitlines() if " update" in l])==3 and "Retries=1" not in rd(r+"/calls"),d)
d=go(mk("vooraf",{"auto":["oud1","oud2"],"up":["a"],"remv":["libfoo1"]}),"check"); t("check shows what goes away",d["autorem"]=="2" and d["removed"].split()==["oud1","oud2"] and d["upremoved"].strip()=="libfoo1" and "2 op te ruimen" in d["msg"],d)
d=go(mk("vooraf2",{"auto":["postgresql-15"]}),"check"); t("check: refused autoremove does not count as work","autorem" not in d and "removed" not in d and W(d,"postgresql-15"),d)
d=go(mk("vooraf3",{"auto":["oud"]}),"check","autoremove=0"); t("check with --no-autoremove","autorem" not in d,d)
d=go(mk("alleenoud",{"auto":["oud"]}),"update"); t("only cleaning up",d["result"]=="uptodate" and d["msg"]=="al bijgewerkt, 1 opgeruimd",d)
d=go(mk("uprem",{"up":["a"],"remv":["libfoo1"]}),"update"); t("removed by the upgrade",d["upremoved"].strip()=="libfoo1",d)
r=mk("chk",{"up":["a"],"half":["foo"],"auto":["x"]}); go(r,"check"); calls=[c for c in rd(r+"/calls").splitlines() if c.startswith(("dpkg ","apt-get"))]
t("check changes nothing",all(" -s " in c or " check" in c or (" update" in c and "Dir::State::lists=" in c) for c in calls),"\n".join(calls))
print("third-party repos and --remove")
SL="deb [signed-by=/etc/apt/keyrings/salt-archive-keyring.gpg] https://repo.saltproject.io/salt/py3/debian/12/amd64/latest bookworm main\n"
WZ="deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main\n"
SS="Types: deb\nURIs: https://packages.broadcom.com/artifactory/saltproject-deb\nSuites: stable\nComponents: main\nSigned-By: /etc/apt/keyrings/salt-archive-keyring.pgp\n"
DAG=86400
def dood(n,files,sinds=None,helper="404",**st):
    r=mk(n,dict({"up":["a"]},**st),files); h=r+"/usr/lib/apt/apt-helper"; os.makedirs(os.path.dirname(h),exist_ok=True)
    zin={"404":"E: Failed to fetch x  404  Not Found [IP: 192.0.2.1 443]","dns":"E: Failed to fetch x  Could not resolve 'naam.example'","tijd":"E: Failed to fetch x  Temporary failure resolving 'naam.example'","503":"E: Failed to fetch x  503  Service Unavailable"}
    open(h,"w").write(f"#!/bin/sh\necho \"$*\" >>{r}/helper\n"+("exit 0\n" if helper=="ok" else f"cat <<'X'\n{zin[helper]}\nX\nexit 100\n")); os.chmod(h,0o755)
    os.makedirs(r+"/var/lib/pve-update",exist_ok=True)
    if sinds: open(r+"/var/lib/pve-update/dode-repos","w").write("".join(f"{u} {s} {k} {int(time.time()-a)}\n" for u,s,k,a in sinds))
    return r
SU0="https://repo.saltproject.io/salt/py3/debian/12/amd64/latest"; S1=[(SU0,"bookworm","http",2*DAG)]; aan=lambda r,f: rd(r+"/"+f)
r=dood("dood1",[(D+"salt.list",SL)]); d=go(r,"update"); t("not found the first time: only report, disable nothing",d["result"]=="ok" and aan(r,D+"salt.list")==SL and W(d,"repo bestaat niet (meer)") and SU0+" bookworm http " in rd(r+"/var/lib/pve-update/dode-repos") and not os.path.exists(r+"/helper"),d)
s0=rd(r+"/var/lib/pve-update/dode-repos"); time.sleep(1.1); d=go(r,"check"); t("remembers since when",rd(r+"/var/lib/pve-update/dode-repos")==s0 and d.get("ent")!="1",d)
r=dood("dood2",[(D+"salt.list","# notitie\n"+SL+"deb http://ander.example/x stable main\n")],S1); v=aan(r,D+"salt.list"); d=go(r,"check"); t("a day later: check reports once and leaves it",d["ent"]=="1" and len(d["warn"])==1 and W(d,"'run' zet hem uit") and aan(r,D+"salt.list")==v,d)
d=go(r,"update"); x=aan(r,D+"salt.list"); t("run disables only that line",d["result"]=="ok" and "# uitgezet door nightshift: "+SL in x and x.startswith("# notitie\n") and "\ndeb http://ander.example/x stable main\n" in x and len(d["warn"])==1 and W(d,"uitgezet, die bestaat niet meer"),d)
b=r+"/var/lib/pve-update/repo-backup"; t("original kept",any(rd(f"{b}/{q}/salt.list")==v for q in os.listdir(b)),d)
d=go(r,"update"); t("after that it is done",not d["warn"] and not os.path.exists(r+"/var/lib/pve-update/dode-repos"),d)
r=dood("dood3",[(D+"salt.list",SL)],S1); d=go(r,"update","off=dead"); t("switch off: only report",aan(r,D+"salt.list")==SL and W(d,"vanzelf uitzetten staat uit") and len(d["warn"])==1,d)
for n,h in(("ok","ok"),("storing","503"),("tijdelijk","tijd")):
    r=dood("dood4"+n,[(D+"salt.list",SL)],S1,h); d=go(r,"update"); t(f"looked again itself, {n}: stays",aan(r,D+"salt.list")==SL and W(d,"repo bestaat niet (meer)") and os.path.exists(r+"/helper") and d["result"]=="ok",d)
r=dood("dood5",[(D+"salt.list",SL)],S1); os.remove(r+"/usr/lib/apt/apt-helper"); d=go(r,"update"); t("cannot look itself: stays",aan(r,D+"salt.list")==SL,d)
DS="Types: deb\nURIs: https://weg.example/apt/\nSuites: stable\nComponents: main\nEnabled: yes\n"; GS="# van mij\nTypes: deb\nURIs: http://ander.example/x\nSuites: trixie\nComponents: main\n"
r=dood("dood6",[(D+"app.sources",DS+"\n"+GS)],[("https://weg.example/apt","stable","http",2*DAG)]); d=go(r,"update"); x=aan(r,D+"app.sources"); t(".sources: only the dead block off",x.count("Enabled: no")==1 and "Enabled: yes" not in x and x.endswith(GS) and len(d["warn"])==1,d)
r=dood("dood7",[(D+"app.sources",DS.replace("Suites: stable","Suites: stable nieuw"))],[("https://weg.example/apt","stable","http",2*DAG)]); v=aan(r,D+"app.sources"); d=go(r,"update"); t("block with another suite stays",aan(r,D+"app.sources")==v and W(d,"repo bestaat niet (meer)"),d)
NM="deb https://naam.example/apt stable main\n"
for n,a,weg in(("na twee dagen nog niet",2*DAG,0),("na een week wel",8*DAG,1)):
    r=dood("dood8"+str(weg),[(D+"n.list",NM)],[("https://naam.example/apt","stable","dns",a)],"dns"); d=go(r,"update"); t("name no longer exists: "+n,aan(r,D+"n.list").startswith("# uitgezet")==bool(weg),d)
r=dood("dood9",[(D+"n.list",NM)],[("https://naam.example/apt","stable","dns",9*DAG)],"dns",offline=1); d=go(r,"update"); t("no repo reachable at all: disable nothing",aan(r,D+"n.list")==NM and d["result"]=="failed",d)
for u in("https://weg.example/debian","http://weg.example/mirror/ubuntu/"):
    l=f"deb {u} trixie main\n"; r=dood("dood10"+u[-3:-1],[("etc/apt/sources.list",l)],[(u.rstrip("/"),"trixie","http",30*DAG)]); d=go(r,"update"); t("never disable the distribution itself: "+u,aan(r,"etc/apt/sources.list")==l and W(d,"repo bestaat niet (meer)"),d)
DR=lambda *x: "drop="+",".join(f"{p}:{p}" for p in x)
SA,WA=DR("salt-minion"),DR("wazuh-agent"); BEI=DR("salt-minion","wazuh-agent"); WU,SU="https://packages.wazuh.com/4.x/apt/","https://packages.broadcom.com/artifactory/saltproject-deb/"
def ag(n,st,**k):
    r=mk(n,dict({"pkgs":["salt-minion","salt-common","wazuh-agent"],"up":["a"],"ports":[22,443,8000],"wees":{"salt-common":"salt-minion"},"index":{WU:["wazuh-agent","wazuh-manager"],SU:["salt-minion","salt-common","salt-master"]},"files":{"wazuh-agent":["/etc","/var/ossec","/var/ossec/etc"]}},**st),[(D+"wazuh.list",WZ),(D+"salt.sources",SS+k.get("bij","")),("usr/share/keyrings/wazuh.gpg","k")])
    for x in("var/ossec/etc","etc/apt/keyrings"): os.makedirs(r+"/"+x)
    open(r+"/etc/apt/keyrings/salt-archive-keyring.pgp","w").write("x"); return r
E=lambda r,x: os.path.exists(r+"/"+x)
r=ag("weg",{}); d=go(r,"check",BEI); t("removing software: check shows it and leaves it",d["agents"]=="salt-minion wazuh-agent" and "salt-minion en wazuh-agent te verwijderen" in d["msg"] and E(r,D+"wazuh.list") and not any(" purge" in l and " -s " not in l for l in rd(r+"/calls").splitlines()),d)
d=go(r,"update"); t("nothing chosen: everything stays","agents" not in d and E(r,D+"wazuh.list") and E(r,D+"salt.sources") and len(json.load(open(r+"/state.json"))["pkgs"])==3,d)
d=go(r,"update",BEI); s=json.load(open(r+"/state.json")); t("gone with its own parts, repo and key",d["result"]=="ok" and s["pkgs"]==[] and not any(E(r,x) for x in(D+"wazuh.list",D+"salt.sources","usr/share/keyrings/wazuh.gpg","etc/apt/keyrings/salt-archive-keyring.pgp")),d)
t("own data stays and is named",E(r,"var/ossec") and W(d,"eigen gegevens staan nog in: /var/ossec") and not W(d,"/etc") and not W(d,"/var/ossec/etc") and not W(d,"in: /."),d)
b=r+"/var/lib/pve-update/repo-backup"; t("repos kept",{"wazuh.list","salt.sources","wazuh.gpg"}<={f for x in os.listdir(b) for f in os.listdir(b+"/"+x)},d)
d=go(r,"update",BEI); t("second time nothing to do",d["result"]=="uptodate" and "agents" not in d,d)
r=ag("alleenwz",{}); d=go(r,"update",WA); t("only wazuh",d["agents"]=="wazuh-agent" and not E(r,D+"wazuh.list") and E(r,D+"salt.sources") and E(r,"etc/apt/keyrings/salt-archive-keyring.pgp"),d)
r=ag("server",{"pkgs":["salt-master","salt-minion","salt-common","wazuh-agent"],"wees":{}}); d=go(r,"update",SA); t("repo stays if something else comes from it",d["agents"]=="salt-minion" and E(r,D+"salt.sources") and "salt-master" in json.load(open(r+"/state.json"))["pkgs"],d)
r=ag("sleept",{"sleept":["nginx"]}); d=go(r,"update",SA); t("drags something along: do not remove","agents" not in d and W(d,"nginx") and E(r,D+"salt.sources") and d["result"]=="ok",d)
r=ag("zwaar",{}); os.makedirs(r+"/var/lib/dpkg",exist_ok=True); open(r+"/var/lib/dpkg/available","w").write("x"*21000000); d=go(r,"update"); t("large old package list emptied first, saves memory","dpkg --clear-avail" in rd(r+"/calls") and d["result"]=="ok",d)
r=ag("tamper",{"tamper":1}); d=go(r,"update",WA); t("protected agent: reported, updates go on","agents" not in d and W(d,"Validation host") and E(r,D+"wazuh.list") and d["updated"]=="1",d)
r=ag("gedeeld",{},bij="\nTypes: deb\nURIs: http://ander.example/x\nSuites: stable\nComponents: main\nSigned-By: /etc/apt/keyrings/salt-archive-keyring.pgp\n"); d=go(r,"update",SA); x=rd(r+"/"+D+"salt.sources"); t("file with another repo: only its own repo off, shared key stays",x.count("Enabled: no")==1 and "ander.example" in x and E(r,"etc/apt/keyrings/salt-archive-keyring.pgp"),d)
r=ag("alleen",{"auto":["oud"]}); d=go(r,"remove",BEI); s=json.load(open(r+"/state.json")); c=rd(r+"/calls")
t("only remove: no updates, cleaning or apt update",d["result"]=="ok" and d["msg"]=="salt-minion en wazuh-agent verwijderd" and s["pkgs"]==[] and s["up"]==["a"] and s["auto"]==["oud"] and "full-upgrade" not in c and " update" not in c and not E(r,D+"wazuh.list"),d)
d=go(r,"remove",BEI); t("only remove: second time nothing",d["result"]=="uptodate" and not d.get("agents"),d)
r=mk("alleenniet",{"half":["foo"]}); d=go(r,"remove",SA); t("not installed: a broken apt is left alone too",d["result"]=="uptodate" and json.load(open(r+"/state.json"))["half"]==["foo"] and d.get("changed")!="1",d)
r=ag("alleenkapot",{"half":["foo"]}); d=go(r,"remove",SA); t("installed: repair apt first",d["result"]=="ok" and d["agents"]=="salt-minion" and W(d,"gerepareerd"),d)
r=ag("alleentamper",{"tamper":1}); d=go(r,"remove",BEI); t("removing fails: failed, with a reason",d["result"]=="failed" and W(d,"Validation host") and not d.get("agents"),d)
NS="deb [signed-by=/usr/share/keyrings/nodesource.gpg] https://deb.nodesource.com/node_22.x nodistro main\n"; NK="usr/share/keyrings/nodesource.gpg"
ns=lambda n,**k: mk(n,dict({"sleutel":1,"up":["a"]},**k),[(D+"nodesource.list",NS),(NK,"OUD")])
r=ns("sleutel"); d=go(r,"check"); t("refused key: check only reports",d["ent"]=="1" and W(d,"haalt een nieuwe op") and not W(d,"niet bereikbaar") and rd(r+"/"+NK)=="OUD",d)
d=go(r,"update"); t("refused key renewed",open(r+"/"+NK,"rb").read()==b"\x99NIEUW" and W(d,"deb.nodesource.com vernieuwd") and len(d["warn"])==1 and "https://deb.nodesource.com/gpgkey/" in rd(r+"/calls"),d)
r=ns("sleutel2",sleutel="fout"); d=go(r,"update"); t("new key does not help: old one back",rd(r+"/"+NK)=="OUD" and W(d,"ontbreekt of is verlopen") and d["result"]=="ok",d)
r=ns("sleutel3",geensleutel=1); d=go(r,"update"); t("key cannot be fetched",rd(r+"/"+NK)=="OUD" and W(d,"ontbreekt of is verlopen") and d["result"]=="ok",d)
print("before the restart")
def pr(r): return subprocess.run(["dash",H+"/../agent.sh","prereboot","role=lxc"],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin"),capture_output=True,text=True).stdout.split()
r=mk("boot1",{}); t("restart not needed, baseline made",pr(r)==["ready=1"] and rd(r+"/var/lib/pve-update/ports.base").split()==["22","443"],{"log":""})
os.makedirs(r+"/var/run"); open(r+"/var/run/reboot-required","w").close(); t("restart needed",pr(r)==["reboot=1","ready=1"],{"log":""})
os.makedirs(r+"/proc/77"); open(r+"/proc/77/comm","w").write("dpkg\n"); t("dpkg busy: do not restart",pr(r)==["busy=1"],{"log":""})
open(r+"/proc/77/comm","w").write("unattended-upgr\n"); t("a waiting unattended-upgrades does not count",pr(r)==["reboot=1","ready=1"],{"log":""})
print("what autoremove leaves alone")
for n,p in(("cpanel","usr/local/cpanel"),("plesk","usr/local/psa")):
    r=mk(n,{"auto":["plesk-libboost"],"up":["a"],"local":["cpanel-x"]}); os.makedirs(r+"/"+p); open(r+"/"+p+"/version","w").write("1"); d=go(r,"update"); t(n+": updates yes, no autoremove",d["updated"]=="1" and "autoremoved" not in d and not d["warn"],d)
r=mk("venv",{"auto":["libpython3.11","python3.11-dev","g++-12","python3.9"]}); os.makedirs(r+"/opt/netbox/venv"); open(r+"/opt/netbox/venv/pyvenv.cfg","w").write("home = /usr/bin\nversion = 3.11.2\n")
d=go(r,"check"); t("check: Python of an app stays",d["removed"].split()==["g++-12","python3.9"],d)
d=go(r,"update"); t("Python of an app stays, the rest goes",d["removed"].split()==["g++-12","python3.9"],d)
def wie(tekst,sess=None):
    r=mk("wie"+str(len(os.listdir(T))),{"up":[]}); 
    if tekst: open(r+"/who","w").write(tekst)
    if sess:
        os.makedirs(r+"/run/systemd/sessions"); os.makedirs(r+"/dev/pts")
        for i,(k,oud) in enumerate(sess): open(f"{r}/run/systemd/sessions/{i}","w").write(k+f"TTY=pts/{i}\n"); open(f"{r}/dev/pts/{i}","w").close(); os.utime(f"{r}/dev/pts/{i}",(time.time()-oud,)*2)
    return subprocess.run(["dash",H+"/../agent.sh","users"],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin"),capture_output=True,text=True).stdout.strip()
A="jan      pts/0        2026-12-25 14:02   .          4711 (10.0.0.5)\npiet     pts/1        2026-12-25 08:00 00:35        4712 (10.0.0.6)\nsanne    pts/2        2026-12-24 08:00  old         4713 (10.0.0.7)\nkees     pts/3        2026-12-25 08:00 03:10        4714 (10.0.0.8)\n"
x=wie(A); t("signed in: who did something in the past hour",x=="users=2",x); x=wie(""); t("nobody signed in",x=="users=0",x)
B="USER            TTY             IDLE      TIME             HOST\nroot            pts/0           00:10     2026-12-25 14:02 10.0.0.5\nroot            pts/1           old       2026-12-24 14:02 10.0.0.5\n"
x=wie(B); t("signed in on Alpine",x=="users=1",x); x=wie("",[("CLASS=user\n",30),("CLASS=user\n",9999),("CLASS=greeter\n",5)]); t("signed in according to systemd",x=="users=1",x)
# LC_ALL=C makes the time look different: "Dec 25 14:02". That is what every Debian and Ubuntu gives
C="jan      pts/0        Dec 25 14:02   .          4711 (10.0.0.5)\npiet     pts/1        Dec  5 08:00 00:35        4712 (10.0.0.6)\nsanne    pts/2        Dec 24 00:12  old         4713 (10.0.0.7)\nkees     pts/3        Dec 25 00:08 03:10        4714 (10.0.0.8)\n"
x=wie(C); t("signed in, with the time as Dec 25",x=="users=2",x)
x=wie("root             pts/0           00:10   Dec 25 14:02:33  10.0.0.5\nroot             pts/1           old     Dec 24 00:02:33  10.0.0.5\nroot             pts/2           01:10   Dec 25 00:02:33  00:05\n"); t("signed in on Alpine, with the time as Dec 25",x=="users=1",x)
for n,w in (("Dec 25 14:02","as Dec 25"),("2026-12-25 14:02","as 2026-12-25")):
    x=wie(f"THUIS\\jan de vries pts/0        {n}   .          4711 (10.0.0.5)\nadministrator@thuis.example pts/11 {n} 00:59   4712 (fe80::1%eth0)\njan      sshd pts/3   {n} 00:01        4713 (10.0.0.5)\nm\xfcller   pts/4        {n}   .          4714\n"); t("odd names of users and terminals, time "+w,x=="users=4",x)
    x=wie(f"jan      :0           {n}   ?          4711 (:0)\njan      pts/0        {n} 00:02        4712 (:0)\njan      pts/1        {n}  old         4713 (:0.0)\n"); t("a desktop and its windows, time "+w,x=="users=1",x)
    x=wie(f"jan      pts/0        {n} 23:59        4711 (00:01)\njan      pts/1        {n}  old         4712 (10.0.0.5)\n"); t("nothing done for a very long time, time "+w,x=="users=0",x)
K=lambda n,vrij: mk(n,{"up":["groot","klein"],"pkgs":["groot","klein"],"deb":400*2**20,"free":vrij})     # 800 MB to fetch, and the largest unpacked next to it: 2400 together
r=K("krap",2000); d=go(r,"update","role=lxc"); t("too little room for these updates: stopped beforehand, nothing changed",d["result"]=="failed" and "2400 MB" in d["msg"] and "2000 MB vrij" in d["msg"] and json.load(open(r+"/state.json"))["up"]==["groot","klein"],d)
r=K("ruim",3000); d=go(r,"update","role=lxc"); t("enough room: simply updated",d["result"]=="ok" and not json.load(open(r+"/state.json"))["up"],d)
r=mk("start",{}); w=r+"/var/lib/pve-update/work"; os.makedirs(w); poll=lambda p: (open(w+"/status","w").write("state=start\n"),open(w+"/log","w").close(),open(w+"/pid","w").write(p),subprocess.run(["dash",H+"/../agent.sh","poll","0"],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/gbin:/usr/bin:/bin"),capture_output=True,text=True).stdout)[3]
x,y=poll(""),poll("999999"); t("still starting on a slow machine: not dead","state=dead" not in x and "state=start" in x and "state=dead" in y,{"log":x+y})
# the round before is done, but its process goes away a moment later; or it really is still at work
def again(name,state,sec):
    r=mk(name,{"up":[],"pkgs":["a"]}); w=r+"/var/lib/pve-update/work"; os.makedirs(w); open(f"{r}/agent.sh","w").write(f"sleep {sec}\n:\n")
    p=subprocess.Popen(["sh",r+"/agent.sh"]); open(w+"/pid","w").write(str(p.pid)); open(w+"/status","w").write(f"state={state}\n"); threading.Thread(target=p.wait,daemon=True).start()
    x=subprocess.run(["dash",H+"/../agent.sh","start","check"],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin",PVU_LOCKWAIT="0",PVU_SETTLE="0"),capture_output=True,text=True)
    if p.poll() is None: p.kill()
    return x.returncode,x.stdout.strip()
x=again("again-done","done",2); t("the round before is done but not gone yet: waits a moment and starts",x==(0,"started"),{"log":str(x)})
x=again("again-busy","run",6); t("the round before is still at work: not a second one next to it",x==(75,"busy"),{"log":str(x)})
print(ok,"passed",bad,"failed"); sys.exit(bad>0)
