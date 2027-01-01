import os; os.environ.setdefault("PVU_LANG","nl")
import importlib.machinery,importlib.util,re
import glob
import json,os,pty,re,signal,subprocess,sys,time,shutil
from concurrent.futures import ThreadPoolExecutor
H=os.path.dirname(os.path.abspath(__file__)); T="/tmp/pvu-"+str(os.getpid()); os.makedirs(T)
PU=H+"/../../nightshift"; VER=__import__("re").search(r'^VERSION = "([^"]+)"',open(PU).read(),8)[1]; VLINE=f'VERSION = "{VER}"'; NOW=time.time(); res=[]
E9='Types: deb\nURIs: https://enterprise.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-enterprise\n'
class Cl:
    def __init__(s,name,**kw):
        s.n=name; s.d=f"{T}/{name}"; s.c={"nodes":{"pve1":{"ip":"10.0.0.1","online":1},"pve2":{"ip":"10.0.0.2","online":1},"pve3":{"ip":"10.0.0.3","online":1}},
          "backups":{"pbs":[],"local":[]},"storages":{}}
        for d in("guests","status","log","run","etc"): os.makedirs(f"{s.d}/{d}")
        for n in s.c["nodes"]:
            os.makedirs(f"{s.d}/pve/nodes/{n}/lxc"); os.makedirs(f"{s.d}/pve/nodes/{n}/qemu-server"); s.root(f"hosts/{n}",{"up":["pve-manager"]},ent=True)
            s.c["storages"][n]=[{"storage":"pbs","type":"pbs","shared":1,"active":1,"content":"backup","avail":9e12},{"storage":"local-lvm","type":"lvmthin","active":1,"content":"images,rootdir","used_fraction":.4}]
        s.c.update(kw); s.members()
        open(s.d+"/pve/storage.cfg","w").write("lvmthin: local-lvm\n\tthinpool data\n\tvgname pve\n")
        s.save()
    def save(s): json.dump(s.c,open(s.d+"/cluster.json","w"))
    def members(s,q=1): json.dump({"nodename":"pve1","cluster":{"name":"testcluster","quorate":q},"nodelist":s.c["nodes"]},open(s.d+"/pve/.members","w"))
    def root(s,p,state,ent=False):
        r=f"{s.d}/{p}"
        for d in("etc/apt/sources.list.d","var/lib/dpkg","var/lib/apt/lists","boot"): os.makedirs(f"{r}/{d}")
        open(r+"/etc/os-release","w").write("ID=debian\nVERSION_CODENAME=trixie\n"); json.dump(state,open(r+"/state.json","w"))
        if ent: open(r+"/etc/apt/sources.list.d/pve-enterprise.sources","w").write(E9)
    def g(s,id,name,node="pve1",kind="lxc",state=None,tags="",status="running",backup=2,extra="",ostype=None):
        sub="lxc" if kind=="lxc" else "qemu-server"
        t=(f"hostname: {name}\nostype: debian\nrootfs: local-lvm:vm-{id}-disk-0,size=8G\n" if kind=="lxc" else f"name: {name}\nostype: {ostype or 'l26'}\nagent: 1\nscsi0: local-lvm:vm-{id}-disk-0,size=8G\n")
        open(f"{s.d}/pve/nodes/{node}/{sub}/{id}.conf","w").write(t+(f"tags: {tags}\n" if tags else "")+extra)
        open(f"{s.d}/status/{id}","w").write(status); s.root(f"guests/{id}",state if state is not None else {"up":["a","b"]})
        if backup is not None: s.c["backups"]["pbs"].append({"volid":f"pbs:backup/{'ct' if kind=='lxc' else 'vm'}/{id}/x","vmid":id,"ctime":int(NOW-backup*3600),"size":1e9})
        s.save()
    def env(s): return dict({"PVU_RELEASES":"http://127.0.0.1:1/r","PVU_KEV":"http://127.0.0.1:1/kev",**os.environ},PVU_FAKE=s.d,PVU_ETC_PVE=s.d+"/pve",PVU_ETC=s.d+"/etc",PVU_LOG=s.d+"/log",PVU_RUN=s.d+"/run",PVU_POLL="0.1",PATH=H+"/pbin:"+os.environ["PATH"])
    def pu(s,*a):
        p=subprocess.run([sys.executable,PU,*a],env=s.env(),capture_output=True,text=True,timeout=400); s.out=p.stdout+p.stderr; s.rc=p.returncode
        # the screen is done a moment before the run itself: that still lets go of the lock and sends its message
        for _ in range(100 if a and a[0] in("run","check","reboot","repair","remove","round","watch") and s.rc!=2 else 0):
            if f"_worker {s.d}/" not in subprocess.run(["ps","-Awwo","args"],capture_output=True,text=True).stdout: break
            time.sleep(.1)
        try:
            r=sorted(x for x in os.listdir(s.d+"/log") if x[:2]=="20"); s.st=json.load(open(f"{s.d}/log/{r[-1]}/state.json")); s.j={j["key"]:j for j in s.st["jobs"]}
        except Exception: s.st=None; s.j={}
        return s
    def calls(s,x=""): return [l for l in open(s.d+"/calls") if x in re.sub(r"^\d+\.\d+(?= )","",l)] if os.path.exists(s.d+"/calls") else []
    def r(s,k): return s.j.get(str(k),{}).get("result")
    def t(s,name,cond): res.append(bool(cond)); print(("  ok   " if cond else "  FAIL ")+f"{s.n}: {name}"+("" if cond else f"\n    rc={s.rc}\n{s.out[-2500:]}\n{json.dumps(s.j)[:1500]}"),flush=True)
def wacht(s,key,fase=None):
    for _ in range(300):
        try:
            r=sorted(x for x in os.listdir(s.d+"/log") if x[:2]=="20")[-1]; j={x["key"]:x for x in json.load(open(f"{s.d}/log/{r}/state.json"))["jobs"]}
            if j[key]["start"] and fase in (None,j[key]["phase"]): return
        except Exception: pass
        time.sleep(.05)
def s_extra():
    s=Cl("reboot"); s.g(101,"a",state={"up":["a"]}); os.makedirs(s.d+"/guests/101/var/run"); open(s.d+"/guests/101/var/run/reboot-required","w").close()
    s.pu("run","101"); s.t("reboot only reported by default",s.j["101"]["reboot"] and "REBOOT NODIG" in s.out and '"reboots"' not in open(s.d+"/guests/101/state.json").read()); time.sleep(1)
    s.pu("run","101","--reboot"); s.t("--reboot restarts and checks",s.r(101)=="uptodate" and not s.j["101"]["reboot"] and '"reboots"' in open(s.d+"/guests/101/state.json").read())
    s=Cl("zonderagent"); s.g(210,"ssh-vm","pve2","vm"); s.g(211,"kaal","pve2","vm")
    for i in(210,211):
        c=f"{s.d}/pve/nodes/pve2/qemu-server/{i}.conf"; x=open(c).read().replace("agent: 1\n",""); open(c,"w").write(x)
    open(s.d+"/pve/nightshift.toml","w").write('[ssh]\n"210" = "beheer@10.9.9.9"\n')
    s.pu("run","vm"); s.t("VM through ssh, explained without an agent",s.r(210)=="ok" and s.r(211)=="skipped" and "qm set 211 --agent 1" in s.j["211"]["msg"] and "qm set ID --agent 1" in s.out)
    import pty
    s=Cl("scherm"); s.g(101,"nextcloud",backup=None,state={"up":["a","b","c"],"slow":.3}); s.g(102,"stuk","pve2",state={"up":["a"],"upfail":9})
    m,sl=pty.openpty(); import fcntl,termios,struct; fcntl.ioctl(sl,termios.TIOCSWINSZ,struct.pack("HHHH",30,110,0,0))
    p=subprocess.Popen([sys.executable,PU,"run","all"],env=dict(s.env(),TERM="xterm"),stdout=sl,stderr=sl); os.close(sl); b=b""
    while True:
        try: x=os.read(m,65536)
        except OSError: break
        if not x: break
        b+=x
    s.rc=p.wait(); s.out=b.decode(); fr=s.out.split("\033[J"); mid=[f for f in fr if "█" in f]
    s.t("live screen with bar, cursor back",s.rc==1 and mid and s.out.count("\033[?25h")==1)
    if mid: open(H+"/scherm.txt","w").write(mid[-1]+"\n----\n"+fr[-1])
def s_haos():
    ids=[str(i) for i in range(501,512)]; s=Cl("haos",osid={i:"haos" for i in ids})
    def H(id,**k):
        d={"core":"2026.11.3","supervisor":"2026.12.1","os":"16.2","nieuw":{"core":"2026.12.3"}}; d.update(k); s.g(id,"hass%s"%id,"pve2","vm",state={"ha":d})
    st=lambda id: json.load(open(f"{s.d}/guests/{id}/state.json")); ha=lambda id: st(id)["ha"]; ch=lambda id: [x for x in ha(id).get("gedaan",[]) if "update" in x.split()[-2:] or "addons" in x or "reboot" in x]
    alles={"core":"2026.12.3","supervisor":"2026.12.2","os":"16.3"}
    H(501); H(502,nieuw={}); H(503,nieuw=alles,apps={"core_ssh":["Terminal","9.1"],"../x y":["Raar","1"]})
    s.pu("check","501","502","503"); s.t("check: Core ready",s.r(501)=="ok" and s.j["501"]["updated"]==1 and "Core 2026.12.3" in s.j["501"]["msg"] and s.j["501"]["sys"]=="Home Assistant OS 16.3")
    s.t("check: up to date",s.r(502)=="uptodate"); s.t("check: order, odd name skipped",s.j["503"]["msg"]=="4 updates beschikbaar, Supervisor 2026.12.2, Terminal 9.1, Core 2026.12.3, OS 16.3")
    s.t("check changes nothing",not any(ch(i) for i in (501,502,503)) and not s.calls("sh -c cat >") and "1 update" in s.out)
    time.sleep(1.1); s.pu("run","501","502"); s.t("run: Core updated",s.r(501)=="ok" and ha(501)["core"]=="2026.12.3" and ch(501)==["core update"] and s.j["501"]["msg"]=="1 updates, Core 2026.12.3" and "1 bijgewerkt" in s.out)
    s.t("run: nothing to do",s.r(502)=="uptodate" and not ch(502)); s.t("no agent placed in Home Assistant",not s.calls("agent.sh"))
    time.sleep(1.1); s.pu("run","503"); s.t("run without restart: everything on, OS waits",s.r(503)=="ok" and ch(503)==["supervisor update","addons update core_ssh","core update","os update"] and s.j["503"]["reboot"] and ha(503)["os"]=="16.2" and s.j["503"]["updated"]==4)
    time.sleep(1.1); s.pu("check","503"); s.t("check: restart needed, no updates",s.r(503)=="uptodate" and s.j["503"]["reboot"])
    time.sleep(1.1); s.pu("reboot","503","502"); s.t("reboot: only who needs it",s.r(503)=="ok" and ha(503)["os"]=="16.3" and s.r(502)=="uptodate" and "reboots" not in st(502))
    time.sleep(1.1); s.pu("reboot","502","--always"); s.t("reboot --always",s.r(502)=="ok" and st(502)["reboots"]==1)
    H(504,nieuw=alles); time.sleep(1.1); s.pu("run","504","--reboot"); s.t("run with restart: OS active",s.r(504)=="ok" and ha(504)["os"]=="16.3" and st(504)["reboots"]==1 and not s.j["504"]["reboot"])
    H(505,nieuw={"os":"16.3"},modern=0); time.sleep(1.1); s.pu("run","505"); s.t("older system: no OS update without permission to restart, it stays in view",s.r(505)=="ok" and s.j["505"]["look"] and s.j["505"]["msg"].startswith("1 updates beschikbaar, OS 16.3") and "1 update" in s.out and "1 bijgewerkt" not in s.out and not ch(505) and any("herstart Home Assistant meteen" in w for w in s.j["505"]["warnings"]))
    time.sleep(1.1); s.pu("run","505","--reboot"); s.t("older system: restarts itself and comes back",s.r(505)=="ok" and ha(505)["os"]=="16.3" and st(505)["reboots"]==1)
    H(506,apps={"a_b":["Zigbee","2"]},stuk={"a_b":"No space left on device"}); time.sleep(1.1); s.pu("run","506","--auto-rollback"); s.t("failed app: the rest goes on, error visible, not rolled back",s.r(506)=="failed" and ha(506)["core"]=="2026.12.3" and "Zigbee" in s.j["506"]["msg"] and any("No space left" in w for w in s.j["506"]["warnings"]) and not s.calls("rollback 506"))
    H(507,stuk={"core":"Home Assistant core update failed, rolling back"},valtom=1); time.sleep(1.1); s.pu("run","507","--auto-rollback"); s.t("Core does not come back: snapshot restored",s.r(507)=="rolledback" and s.calls("qm rollback 507") and ha(507)["core"]=="2026.11.3")
    H(508,straks=["docker"]); time.sleep(1.1); s.pu("run","508"); s.t("unhealthy after the update reported",s.r(508)=="unhealthy" and any("docker" in w for w in s.j["508"]["warnings"]))
    H(509,offline=1); time.sleep(1.1); s.pu("run","509","--snapshot"); s.t("searching fails: goes on with what is known, with a snapshot",s.r(509)=="ok" and len(s.calls("pve2 qm snapshot 509"))==1)
    H(510,migratie=1); time.sleep(1.1); s.pu("reboot","510","--always"); s.t("restart refused by Home Assistant",s.r(510)=="failed" and "database migration" in s.j["510"]["msg"])
    time.sleep(1.1); s.pu("repair","510"); s.t("repairing is not possible",s.r(510)=="skipped"); H(511); time.sleep(1.1); s.pu("run","511","--security-only"); s.t("security only: skipped",s.r(511)=="skipped" and not ch(511))
    time.sleep(1.1); s.pu("run","511","--backup"); s.t("a backup first",s.r(511)=="ok" and len(s.calls("pve2 vzdump 511"))==1)
def s_win():
    ids=[str(i) for i in range(301,313)]
    s=Cl("windows",osid={i:"mswindows" for i in ids}); w=lambda id,name,backup=None,status="running",**k: s.g(id,name,"pve2","vm",ostype="win11" if id%2 else "l26",backup=backup,status=status,state={"win":k})
    W=lambda id: json.load(open(f"{s.d}/guests/{id}/state.json")); snaps=lambda: {c.split(" snapshot ")[1].split()[0] for c in s.calls("qm snapshot")}
    w(301,"gewoon",rounds=[["KB1","KB2"],["KB3"]]); w(302,"defs",defs=2); w(303,"klaar"); w(304,"wacht",rounds=[["KB1"]],pre=1); w(305,"uit",fatal="Windows Update is uitgeschakeld"); w(306,"halve",rounds=[["KB1"]],trunc=1); w(307,"backup",backup=2,rounds=[["KB1"]]); w(308,"oud",family="oud")
    s.pu("check","vm"); s.t("check: counts, installs nothing",s.j["301"]["updated"]==2 and s.j["302"]["updated"]==2 and s.j["302"]["msg"]=="alleen virusdefinities" and all("update" not in W(i).get("modes",[]) for i in range(301,309)) and not snaps()); time.sleep(1)
    s.pu("run","vm","--max-failures","9","--snapshot"); j=s.j
    s.t("installs, restart only reported",s.r(301)=="ok" and j["301"]["updated"]==2 and j["301"]["reboot"] and not os.path.exists(s.d+"/guests/301/bootid"))
    s.t("only virus definitions: no safety net",s.r(302)=="ok" and j["302"]["net"]=="niet nodig"); s.t("nothing to do",s.r(303)=="uptodate")
    s.t("waits for an earlier restart: skip",s.r(304)=="skipped" and j["304"]["reboot"]); s.t("disabled WU / incomplete agent / too old",s.r(305)=="failed" and s.r(306)=="failed" and "onvolledig" in j["306"]["msg"] and s.r(308)=="skipped")
    s.t("snapshot only where needed",snaps()=={"301","307"}); lg=open(f"{s.d}/log/{s.st['run']}/301.log").read(); s.t("log with accents",lg.count("à jour cumulative é")>=1); time.sleep(1)
    w(309,"rondes",rounds=[["KB1","KB2"],["KB3"],[]]); w(310,"na-boot",rounds=[["KB1"]],badboot=1); w(311,"slecht",rounds=[["KB1"]],bad=1); w(312,"gestopt",status="stopped",rounds=[["KB1"]])
    s.pu("run","304","309","310","311","312","--reboot","--auto-rollback","--start-stopped","--parallel","5","--max-failures","9"); j=s.j
    s.t("--reboot: several rounds",s.r(309)=="ok" and j["309"]["updated"]==3 and open(s.d+"/guests/309/bootid").read()=="2" and not j["309"]["reboot"])
    s.t("--reboot: restart first, then update",s.r(304)=="ok" and j["304"]["updated"]==1)
    s.t("problems after restart or update: snapshot back",s.r(310)=="rolledback" and s.r(311)=="rolledback")
    s.t("a VM that was off: on, updated and quietly off again",s.r(312)=="ok" and s.calls("qm shutdown 312 --timeout 3600")); time.sleep(1)
    s.pu("repair","301"); s.t("repair",s.r(301)=="ok" and W(301)["modes"][-1]=="repair")
    c=s.d+"/pve/nodes/pve2/qemu-server/303.conf"; x=open(c).read().replace("agent: 1\n",""); open(c,"w").write(x); time.sleep(1); s.pu("run","303"); s.t("agent off: explanation for Windows",s.r(303)=="skipped" and "virtio-win" in s.out)
def s_afterboot():
    w=lambda i,n,**k: s.g(i,n,"pve2","vm",ostype="win11",state={"win":dict(rounds=[["KB1"]],stil=1,**k)}); M={str(i):"mswindows" for i in(301,302,303)}; boots=lambda i: os.path.exists(f"{s.d}/guests/{i}/bootid")
    s=Cl("nadeboot",osid=M); w(301,"stil"); w(302,"weg",badboot=1); s.pu("run","vm","--reboot","--auto-rollback","--max-failures","9")
    s.t("a service that Windows stops until the restart: restarted, and then it is fine",s.r(301)=="ok" and boots(301) and s.j["301"]["updated"]==1 and not s.j["301"]["warnings"] and not s.j["301"]["reboot"])
    s.t("still gone after the restart: back to the snapshot",s.r(302)=="rolledback" and boots(302))
    s=Cl("nietboot",osid=M); w(303,"wacht"); s.pu("run","vm","--max-failures","9"); s.t("no restart allowed: it says so, and that a restart is needed",s.r(303)=="unhealthy" and not boots(303) and s.j["303"]["reboot"] and "camsvc" in str(s.j["303"]["warnings"]))
def s_domain():
    s=Cl("domein",osid={"301":"mswindows","302":"mswindows","303":"mswindows"}); W=dict(rounds=[["KB1"]],bad=1); GEN="vmgenid: 11111111-2222-3333-4444-555555555555\n"
    s.g(301,"aad","pve1","vm",ostype="win11",extra=GEN,state={"win":dict(W,dc=1)}); s.g(302,"ben","pve2","vm",ostype="win11",state={"win":dict(W,dc=1)}); s.g(303,"file","pve2","vm",ostype="win11",state={"win":W})
    s.pu("run","vm","--auto-rollback","--max-failures","9"); s.t("goes wrong: back by itself, but never a domain controller",[s.r(i) for i in(301,302,303)]==["unhealthy","unhealthy","rolledback"] and "nooit tegelijk" in str(s.j["301"]["warnings"]) and "vmgenid staat uit" in str(s.j["302"]["warnings"]) and not s.calls("rollback 301") and not s.calls("rollback 302"))
    time.sleep(1); s.pu("rollback","301"); a=s.out; s.pu("rollback","302"); b=s.out; s.pu("rollback","303"); s.t("said before it goes back, and only of a domain controller","Is het de enige" in a and a.index("domeinserver")<a.index("terug naar") and "raken ongemerkt uit elkaar" in b and "domeinserver" not in s.out)
    n=len(s.calls("rollback 301")); m,t=pty.openpty(); os.write(m,b"nee\n"); p=subprocess.run([sys.executable,PU,"rollback","301"],env=s.env(),stdin=t,capture_output=True,text=True,timeout=60); s.out=p.stdout+p.stderr; s.t("in a terminal it asks first",p.returncode==1 and "niets teruggezet" in s.out and len(s.calls("rollback 301"))==n)
    f=s.d+"/guests/301/state.json"; x=json.load(open(f)); x["win"].update(dc=0,bad=0); json.dump(x,open(f,"w")); s.pu("check","301"); s.pu("rollback","301"); s.t("no domain controller any more: no word about it","domeinserver" not in s.out)
    s=Cl("gendan",osid={"301":"mswindows","302":"mswindows"},zondergen=[301,302],genvast=[302]); [s.g(i,n,"pve2","vm",ostype="win11",extra=GEN,state={"win":dict(rounds=[["KB1"]],dc=1)}) for i,n in((301,"dc"),(302,"dcvast"))]; s.pu("run","vm","--snapshot"); time.sleep(1); s.pu("rollback","301")
    C=lambda: [x.split()[3] for x in s.calls(" pve2 qm") if x.split()[3] in("rollback","set","start") and x.split()[4]=="301"]; c=C(); s.out+=str(c); s.t("vmgenid was off in that snapshot: on again before the domain controller starts",s.rc==0 and c==["rollback","set","start"] and "vmgenid: 9" in open(s.d+"/pve/nodes/pve2/qemu-server/301.conf").read())
    s.pu("rollback","301","--from-backup"); s.out+=str(C()); s.t("the same with a backup",s.rc==0 and C()[3:]==["set","start"])
    s.pu("rollback","302"); s.t("and if that does not work, it stays off",s.rc!=0 and "nog niet gestart" in s.out and open(s.d+"/status/302").read()=="stopped")
    s=Cl("onbekenddc",osid={"301":"mswindows"}); s.g(301,"wie","pve2","vm",ostype="win11",state={"win":dict(rounds=[["KB1"]],dc=1)}); s.pu("run","301","--snapshot"); os.remove(s.d+"/log/domein.json"); time.sleep(1); s.pu("rollback","301"); s.t("nobody looked yet whether it is a domain controller: that is said","nog niet gezien" in s.out)
    s=Cl("sambadc"); s.g(101,"dc",state={"up":["a"],"breaksvc":1}); s.g(102,"files"); [(os.makedirs(f"{s.d}/guests/{i}/proc/7"),open(f"{s.d}/guests/{i}/proc/7/comm","w").write(x+"\n")) for i,x in((101,"samba"),(102,"smbd"))]; s.pu("run","101","102","--auto-rollback"); time.sleep(1); s.pu("rollback","101"); a=s.out; s.pu("rollback","102"); s.t("a Samba domain controller is one too, a file server is not","met Samba" in a and s.r(101)=="unhealthy" and "domeinserver" not in s.out)
def s_quick():
    s=Cl("apparaat"); s.g(150,"fg01","pve2","vm"); c=s.d+"/pve/nodes/pve2/qemu-server/150.conf"; x=open(c).read().replace("agent: 1\n",""); open(c,"w").write(x); s.pu("check","150"); s.t("agent off: names the firewall and its own interface",s.r(150)=="skipped" and "eigen interface" in s.j["150"]["msg"] and "Anders in de VM: apt install" in s.j["150"]["msg"])
    s=Cl("snel",osid={"203":"rocky","204":"mswindows"},noexec=[201,203,204],selinux=[205]); [s.g(100+i,f"c{i}",tags="group-x" if i<4 else "") for i in range(1,11)]
    def top():
        j=[(x["start"],x["end"]) for k,x in s.j.items() if x["start"] and k[0]=="1"]; return max(sum(b<=a<e for b,e in j) for a,_ in j)
    s.pu("check","all","host"); s.t("check: up to 8 at once per node, groups too",3<=top()<=8 and s.rc==0 and all(s.r(100+i)=="ok" for i in range(1,11)))
    time.sleep(1); s.pu("check","host"); h=[x for k,x in s.j.items() if k.startswith("host:")]; s.t("check: hosts at once",len(h)==3 and max(x["start"] for x in h)<min(x["end"] for x in h)); time.sleep(1)
    s.pu("check","lxc","--parallel","1"); s.t("check --parallel 1",top()==1); time.sleep(1)
    for i,n in((201,"tenable"),(202,"gewoon"),(203,"rocky"),(204,"win"),(205,"rocky2")): s.g(i,n,"pve2","vm",ostype="win11" if i==204 else None)
    s.pu("run","all","--max-failures","1"); s.t("run: at most 2 per node",top()<=2)
    s.t("disabled guest-exec does not count as a failure",[s.r(i) for i in(201,202,203,204)]==["skipped","ok","skipped","skipped"] and "guest-exec is uitgezet" in s.j["201"]["msg"] and "guest-exec is uitgezet" in s.j["203"]["msg"] and s.rc==0)
    s.t("nor does SELinux that holds back the guest agent, and that is what it says",s.r(205)=="skipped" and "SELinux" in s.j["205"]["msg"] and "[ssh]" in s.j["205"]["msg"])
def s_command():
    s=Cl("opdracht"); conf=lambda x: open(s.d+"/pve/nightshift.toml","w").write(x)
    for i,n,tag in((101,"web01",""),(102,"dns01","canary"),(103,"dns02","")): s.g(i,n,tags=tag,state={"up":["a"]})
    s.pu("run","all","--preview"); s.t("preview: the rest waits for the test group, just like the run itself",s.rc==0 and "Wacht op de testgroep: dns02 en web01" in s.out and "  web01 " not in s.out)
    s.pu("run","all"); s.t("the run itself",s.r(102)=="ok" and s.r(101)==s.r(103)=="skipped")
    s.pu("run","all","--preview","--rest-now"); s.t("preview with --rest-now: everything",s.rc==0 and "  web01 " in s.out and "Wacht" not in s.out)
    s.pu("run","web01","--preview"); s.t("preview of a machine named by hand: does not wait","  web01 " in s.out and "Wacht" not in s.out)
    s.pu("rollback","101","--from-backup","--to","pveupd-1"); s.t("rollback: a backup and a snapshot do not go together",s.rc==2 and not s.calls("restore") and not s.calls("shutdown"))
    s.pu("remove","telnet"); s.t("no target: the example names the software","nightshift remove telnet 103" in s.out); s.pu("upgrade"); s.t("no target: upgrade does not suggest all",s.rc==2 and "upgrade all" not in s.out)
    conf('[external]\nvps = "root@203.0.113.5"\n[round]\nweek = 5\n[machines."ext:vps"]\nautoremove = false\n')
    s.pu("config"); was=s.out; s.rc==0 and conf(was); s.pu("config"); s.t("output of config can be saved as the settings",s.rc==0 and "week = 5" in s.out and "203.0.113.5" in s.out and s.out==was)
    conf('backup_max_age = "x"\n'); s.pu("list"); s.t("wrong duration names the setting",s.rc==2 and "backup_max_age" in s.out); conf('[checkmk]\nbackup = "x"\n'); s.pu("list"); s.t("wrong duration of Checkmk names the setting",s.rc==2 and "[checkmk]: backup" in s.out)
    conf('extras = ["all"]\n'); s.pu("list"); s.t("settings do not know all as an extra, and do not offer it either",s.rc==2 and "of all" not in s.out); conf("")
    import pty,fcntl,termios,struct
    def tty(**more):
        ms,sl=pty.openpty(); fcntl.ioctl(sl,termios.TIOCSWINSZ,struct.pack("HHHH",30,60,0,0)); p=subprocess.Popen([sys.executable,PU,"check","101"],env=dict(s.env(),TERM="xterm",**more),stdin=subprocess.DEVNULL,stdout=sl,stderr=sl); os.close(sl); got=b""
        while True:
            try: x=os.read(ms,65536)
            except OSError: break
            if not x: break
            got+=x
        p.wait(); os.close(ms); return got.decode(errors="replace")
    x=tty(); s.t("live screen does not wrap in a narrow window, and leaves wrapping on","\x1b[?7l" in x and x.rindex("\x1b[?7h")>x.rindex("\x1b[?7l") and re.search(r"\x1b\[\d[\d;]*m",x) is not None)
    x=tty(NO_COLOR="1"); s.t("NO_COLOR: no colour on the live screen either","\x1b[?1049h" in x and not re.search(r"\x1b\[\d[\d;]*m",x))

def s_options():
    s=Cl("bron",osid={"301":"mswindows","303":"mswindows"}); s.g(301,"win","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1"]]}}); A=lambda: json.load(open(f"{s.d}/guests/301/state.json"))["args"]
    s.pu("check","301"); s.t("Windows source: Microsoft by default","source=microsoft" in A()); time.sleep(1); s.pu("run","301","--windows-source","wsus"); s.t("Windows source: wsus",s.r(301)=="ok" and "source=wsus" in A())
    s.pu("run","301","--windows-source","default"); s.t("unknown Windows source",s.rc==2 and "windows_source" in s.out)
    s.g(303,"dicht","pve2","vm",ostype="win11",state={"win":{"fatal":"Windows Update-server niet bereikbaar (0x80072EE2)"}}); s.pu("check","303"); s.t("Microsoft unreachable: points to WSUS","--windows-source wsus" in s.j["303"]["msg"]); time.sleep(1)
    s.pu("check","303","--windows-source","wsus"); s.t("through WSUS: no wrong hint","--windows-source" not in s.j["303"]["msg"])
    open(s.d+"/pve/nightshift.toml","w").write('windows_source = "wsus"\n'); time.sleep(1); s.pu("check","301"); s.t("Windows source from the settings","source=wsus" in A())
    s=Cl("opruimen"); s.g(101,"web",state={"up":["a"],"auto":["oud1","linux-image-6.1.0-9-amd64"],"remv":["libfoo1"]}); s.g(102,"leeg",backup=None,state={"auto":["postgresql-15"]})
    s.pu("check","all"); s.t("check shows what goes away","WORDT OPGERUIMD" in s.out and "101 web   oud1 linux-image-6.1.0-9-amd64" in s.out and "WORDT VERWIJDERD DOOR DE UPGRADE" in s.out); time.sleep(1)
    s.pu("run","all","--snapshot"); s.t("report shows what is gone","\nOPGERUIMD (autoremove) (1)\n  101 web   oud1 linux" in s.out and "\nVERWIJDERD DOOR DE UPGRADE (1)\n  101 web   libfoo1" in s.out)
    s.t("refused autoremove: no needless snapshot",s.r(102)=="uptodate" and not s.calls("pct snapshot 102") and "postgresql-15" in s.out)
    s=Cl("extras"); s.g(101,"a",backup=None,state={"snap":["lxd"]}); s.g(102,"b",backup=None,state={})
    s.pu("run","all","--extras","docker,snap","--snapshot"); s.t("only a snap: snapshot and updated",s.r(101)=="ok" and "1 snap" in s.j["101"]["msg"] and s.calls("pct snapshot 101") and s.r(102)=="uptodate" and not s.calls("pct snapshot 102"))
    s.pu("run","101","--extras","dokcer"); s.t("typo in --extras",s.rc==2 and "dokcer" in s.out); open(s.d+"/pve/nightshift.toml","w").write('extras = ["snap"]\n'); s.pu("config"); s.t("setting extras",s.rc==0 and 'extras = ["snap"]' in s.out)
    s=Cl("weg",osid={"301":"mswindows","302":"mswindows"}); s.g(101,"a",state={"up":[],"pkgs":["wazuh-agent"]}); s.g(102,"b",state={}); s.g(301,"w","pve2","vm",ostype="win11",state={"win":{"apps":["Salt Minion 3006.9 (Python 3)","Wazuh Agent"]}}); s.g(302,"x","pve2","vm",ostype="win11",state={"win":{"apps":["Wazuh Agent"],"fatal":"Windows Update is uitgeschakeld"}})
    s.pu("check","all","--remove","all"); s.t("--remove all without a list of your own: refuses, nothing is fixed beforehand",s.rc==2 and "nog geen software gekozen" in s.out); open(s.d+"/pve/nightshift.toml","w").write('remove = ["salt", "wazuh"]\n')
    s.pu("check","all","--remove","all"); s.t("--remove: check shows it",s.r(101)=="ok" and "WORDT VERWIJDERD (--remove)" in s.out and "101 a   wazuh-agent" in s.out and "301 w   salt-minion wazuh-agent" in s.out and s.r(102)=="uptodate"); time.sleep(1)
    s.pu("run","all","--not","102","--remove","salt,wazuh"); s.t("--remove: gone on Linux and Windows, --not is left alone",s.r(101)=="ok" and s.r(301)=="ok" and "salt-minion en wazuh-agent verwijderd" in s.j["301"]["msg"] and "102" not in s.j and "\nVERWIJDERD (--remove)" in s.out)
    s.t("--remove also with Windows Update off",s.r(302)=="failed" and s.j["302"]["agents"]==["wazuh-agent"]); time.sleep(1)
    s.pu("run","all"); s.t("after that nothing left to do",s.r(101)=="uptodate" and s.r(301)=="uptodate"); s.pu("run","all","--remove","zabbix"); s.t("unknown --remove",s.rc==2 and "zabbix" in s.out)
    s=Cl("alleenweg",osid={"301":"mswindows","302":"mswindows"}); s.g(101,"a",state={"up":["x"],"pkgs":["wazuh-agent","salt-minion"]}); s.g(102,"b"); s.g(103,"c",state={"pkgs":["salt-minion"]}); s.g(301,"w","pve2","vm",ostype="win11",state={"win":{"apps":["Salt Minion 3006.9 (Python 3)"],"rounds":[["KB1"]]}}); s.g(302,"x","pve2","vm",ostype="win11",state={"win":{"fatal":"Windows Update stuk"}})
    open(s.d+"/pve/nightshift.toml","w").write('reboot = "if-needed"\n'); os.makedirs(s.d+"/guests/101/var/run"); open(s.d+"/guests/101/var/run/reboot-required","w").close(); G=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))
    s.pu("check","all"); time.sleep(1); s.pu("remove","salt,wazuh","all","--not","103"); s.t("remove: only remove, update or restart nothing",[s.r(i) for i in(101,102,301,302)]==["ok","uptodate","ok","uptodate"] and "103" not in s.j and G(101)["pkgs"]==[] and G(101)["up"]==["x"] and "reboots" not in G(101) and G(301)["modes"]==["check","remove"] and G(301)["win"]["rounds"]==[["KB1"]] and "niet aanwezig" in s.out and "101 a   salt-minion wazuh-agent" in s.out and not s.calls("snapshot 1") and s.rc==0); time.sleep(1)
    open(s.d+"/pve/nightshift.toml","w").write('remove = ["salt-minion"]\n'); s.pu("remove","all","103","--snapshot"); s.t("remove all --snapshot",s.r(103)=="ok" and s.calls("pct snapshot 103"))
    s.pu("remove","all"); s.t("remove without a target",s.rc==2 and "geen doel" in s.out); s.pu("remove","103","salt"); s.t("remove in the wrong order",s.rc==2 and "remove zabbix-agent all" in s.out); s.pu("remove"); s.t("remove without anything",s.rc==2 and "eerst wat weg moet" in s.out); s.pu("remove","salt","101","--reboot"); s.t("remove has no --reboot",s.rc==2)
    s=Cl("oudelib"); LB="/usr/lib/x86_64-linux-gnu/libffi.so.7"
    for n in (101,102): s.g(n,"m%d"%n,state={"up":["x"],"pkgs":["libffi7","libffi8"] if n==101 else ["libffi8"],"local":["libffi7"] if n==101 else [],"files":{"libffi7":["/usr/lib/x86_64-linux-gnu",LB]}}); os.makedirs(f"{s.d}/guests/{n}/usr/lib/x86_64-linux-gnu",exist_ok=True); open(f"{s.d}/guests/{n}"+LB,"w").write("libffi.so.7")
    s.pu("check","all"); s.t("old libraries: check counts them",[s.j[str(n)]["left"] for n in (101,102)]==[1,0]); time.sleep(1)
    s.pu("remove","old-libraries","all"); st=lambda n: json.load(open(f"{s.d}/guests/{n}/state.json")); s.t("old libraries: separate task, nothing else",[s.r(n) for n in (101,102)]==["ok","uptodate"] and st(101)["pkgs"]==["libffi8"] and st(101)["up"]==["x"] and s.j["101"]["left"]==0 and "1 oude bibliotheek weggehaald" in s.out and s.rc==0)
def s_reboot():
    s=Cl("herstart",osid={"301":"mswindows","302":"mswindows"}); RB=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json")).get("reboots",0)
    def nodig(*ids):
        for i in ids: os.makedirs(f"{s.d}/guests/{i}/var/run",exist_ok=True); open(f"{s.d}/guests/{i}/var/run/reboot-required","w").close()
    s.g(101,"a"); s.g(102,"b"); s.g(103,"uit",status="stopped"); s.g(104,"vm","pve2","vm"); s.g(301,"w","pve2","vm",ostype="win11",state={"win":{"pend":1}}); s.g(302,"x","pve2","vm",ostype="win11",state={"win":{"bezig":1,"pend":1}}); nodig(101,104)
    s.pu("reboot","all"); s.t("reboot: only where needed, updates nothing",[s.r(i) for i in(101,102,103,104,301,302)]==["ok","uptodate","skipped","ok","ok","skipped"] and RB(101)==1 and RB(102)==0 and "a" in json.load(open(s.d+"/guests/101/state.json"))["up"] and open(s.d+"/guests/301/bootid").read()=="1" and not os.path.exists(s.d+"/guests/302/bootid") and "niet nodig" in s.out and "REBOOT NODIG" not in s.out and s.rc==0); time.sleep(1)
    s.pu("reboot","102","--always"); s.t("reboot --always",s.r(102)=="ok" and RB(102)==1)
    s.pu("reboot","101","104","--also","102"); s.t("reboot --also: that one yes, the rest only if needed",[s.r(i) for i in(101,102,104)]==["uptodate","ok","uptodate"] and RB(102)==2 and RB(101)==1); s.pu("reboot","--also","102","--not","102"); s.t("--not goes before --also",RB(102)==2 and "102" not in s.j)
    s.pu("reboot","all","host"); s.t("reboot refuses hosts",s.rc==2 and "Proxmox-hosts" in s.out); s.pu("reboot"); s.t("reboot without a target",s.rc==2 and "geen doel" in s.out); s.pu("reboot","101","--remove","salt"); s.t("reboot has no update options",s.rc==2)
    s=Cl("nietspatie",osid={"301":"mswindows"}); [s.g(100+i,f"m-{x}") for i,x in enumerate("abcde")]; s.g(301,"w","pve2","vm",ostype="win11",state={"win":{"pend":1}}); nodig(100,101,102,103,104)
    s.pu("reboot","--not","101","102,103"); s.t("reboot --not with spaces, without a target: rest of Linux and Windows",sorted(s.j)==["100","104","301"] and [s.r(i) for i in(100,104,301)]==["ok"]*3 and [RB(i) for i in(100,101,102,103,104)]==[1,0,0,0,1] and open(s.d+"/guests/301/bootid").read()=="1" and "reboot all --not 101,102,103" in s.out and s.rc==0); time.sleep(1)
    n=len(glob.glob(s.d+"/log/*/")); X=[(s.pu(*c.split()),(s.rc,s.out))[1] for c in("reboot --not 101 linux","reboot --not 101 --always","run --not 101 all","remove salt --not 101 102","reboot --not","reboot --not 101 999")]
    s.t("--not without a clear target: refuses and does nothing",all(r==2 for r,_ in X) and all("doel ervoor" in o for _,o in X[:4]) and "remove salt all --not" in X[3][1] and len(glob.glob(s.d+"/log/*/"))==n and RB(101)==0)
    s.pu("check","all","--not","101","102","103,","--parallel","2"); s.t("--not with spaces, another option after it",sorted(s.j)==["100","104","301"] and s.rc==0); s.pu("list","--not","100","101"); s.t("list --not with spaces","m-c" in s.out and "m-a" not in s.out and "m-b" not in s.out)
    s.pu("list","--sort","naam","--reverse"); x=[l.split()[0] for l in s.out.split("\n")[1:] if l.strip()]; s.t("list --sort --reverse",x==["301","104","103","102","101","100"]); q=[]
    for c in("os","backup","bereikbaar","tags","status","node","soort","id"): s.pu("list","--sort",c); q.append((s.rc,len(s.out.split("\n"))))
    s.t("list: every column",set(q)=={(0,8)}); s.pu("report","--sort","naam","--reverse"); s.t("report --sort","NAAM↓" in s.out and s.rc==0 and s.out.index("m-e")<s.out.index("m-a"))
    s.pu("report","--sort","kleur"); z=s.rc==2 and "kies uit: id, naam" in s.out; s.pu("run","100","--sort","os"); s.t("unknown column: explanation, no run",z and s.rc==2 and "kies uit" in s.out and vrij(s)); s.pu("check","all","--sort","status"); s.t("check --sort","STATUS↑" in s.out and s.rc==0)
    s=Cl("voorbeelden",osid={"110":"mswindows"}); [s.g(i,n) for i,n in((103,"a"),(105,"b"),(106,"c"),(107,"pihole"))]; s.g(110,"w","pve2","vm",ostype="win11")
    s.pu("help"); V=re.findall(r"^  nightshift (.+?)(?:  +(\S.*))?$",s.out[s.out.index("VOORBEELDEN"):],re.M); D=[v for v,_ in V if v.split()[0] in("run","reboot","check","remove")]
    def doel(v):
        a=v.split(); s.pu("list",*[x for x in a[2 if a[0]=="remove" else 1:] if x not in("--snapshot","--always","--reboot","--extras","docker","--security-only")]) if "host" not in v else None; return s.rc
    l=importlib.machinery.SourceFileLoader("pvu",PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("pvu",l)); l.exec_module(m)
    for v in D: m.run_parser(v.split()[0]).parse_intermixed_args(v.split()[1:])
    s.t("every example in the help is valid and explained",len(V)>=17 and all(u for _,u in V) and all(doel(v)==0 for v in D))
    s.pu("run","host","--not","host:pve1"); s.t("example: all hosts except one",sorted(s.j)==["host:pve2","host:pve3"]); time.sleep(1); s.pu("run","host:pve1","host:pve2"); s.t("example: two hosts",sorted(s.j)==["host:pve1","host:pve2"])
    s=Cl("tweeling"); B={"naboot":{"ports":[22]}}; s.g(110,"dns01",state=B); s.g(111,"dns02","pve2"); s.g(112,"los","pve2"); s.g(113,"slaapt","pve3",state={"blijftuit":1}); nodig(110,111,112,113)
    s.pu("reboot","all"); s.t("twin stays on if the first one does not come back well",s.r(110)=="unhealthy" and s.r(111)=="skipped" and "dns01" in s.j["111"]["msg"] and RB(111)==0 and s.r(112)=="ok" and "HERSTART, MAAR CONTROLEREN" in s.out and "443" in s.out)
    s.t("machine that stayed away is turned on",s.r(113)=="ok" and s.calls("pct start 113"))
def s_pair():
    # without a restart too: when the first one of a pair goes wrong, the second stays as it is
    for n,bad,extra,why in (("valt",{"breaksvc":1},[],"draait niet goed"),("terug",{"breaksvc":1},["--auto-rollback","--snapshot"],"is teruggezet"),("boot",{"breaksvc":1},["--reboot"],"kwam niet goed terug")):
        s=Cl("paar"+n); s.g(110,"dns01",state={"up":["a"],**bad}); s.g(111,"dns02","pve2",state={"up":["a"]}); s.g(112,"los","pve2",state={"up":["a"]}); s.pu("run","all",*extra)
        s.t(f"{n}: the second of a pair is left alone",s.r(110)in("unhealthy","rolledback") and s.r(111)=="skipped" and s.j["111"]["msg"]==f"niet aangeraakt, want dns01 {why}" and s.r(112)=="ok")
    s=Cl("paartag"); s.g(110,"primary",tags="group-dns",state={"up":["a"],"breaksvc":1}); s.g(111,"secondary","pve2",tags="group-dns",state={"up":["a"]}); s.pu("run","all"); s.t("the same with a tag",s.r(110)=="unhealthy" and s.r(111)=="skipped")
    s=Cl("paarniets"); s.g(110,"dns01",state={"up":["a"]}); s.g(111,"dns02","pve2",state={"up":["a"]}); open(s.d+"/pve/nightshift.toml","w").write('[machines.110]\nbefore = "exit 3"\n'); s.pu("run","all")
    s.t("nothing changed on the first one: the second goes on",s.r(110)=="failed" and "niets bijgewerkt" in s.j["110"]["msg"] and s.r(111)=="ok")
    s=Cl("paarhalf"); s.g(110,"dns01",state={"up":["a"],"upfail":9}); s.g(111,"dns02","pve2",state={"up":["a"]}); s.pu("run","all"); s.t("stopped halfway: the second is left alone",s.r(110)=="failed" and s.r(111)=="skipped" and s.j["111"]["msg"].endswith("dns01 is niet goed bijgewerkt"))
    s=Cl("paarcheck"); s.g(110,"dns01",state={"up":["a"]}); s.g(111,"dns02","pve2",state={"up":["a"]}); s.pu("check","all"); s.t("looking is never held back",s.r(111)=="ok")
def s_pairfirst():
    # looking before anything changes: is the other one of the pair still fine?
    ST=lambda s,k,**v:(lambda f,d:(d.update(v),json.dump(d,open(f,"w"))))(f"{s.d}/guests/{k}/state.json",json.load(open(f"{s.d}/guests/{k}/state.json")))
    def paar(n,**kw):
        s=Cl(n); s.g(110,"dns01",state={"up":["a"],"ports":[22,53]},**kw); s.g(111,"dns02","pve2",state={"up":["a"],"ports":[22,53],"runs":["named.service"]},**kw); s.g(112,"los","pve2",state={"up":["a"]}); s.pu("check","all"); s.pu("check","all"); return s
    s=paar("vooraf"); mem=json.load(open(s.d+"/log/tweelingen.json")); s.t("what runs well is remembered, only for pairs",sorted(mem)==["110","111"] and mem["111"]["port"]==["22","53"] and mem["111"]["unit"]==["named.service"])
    ST(s,111,ports=[22]); s.pu("check","all"); s.t("a look says it",any("mist poort 53 sinds" in w for w in s.j["111"]["warnings"]) and not s.j["110"]["warnings"][1:])
    s.pu("run","all"); s.t("dns02 broken since yesterday: it goes first, dns01 stays",s.r(111)=="ok" and s.r(110)=="skipped" and "niet aangeraakt, want dns02 mist poort 53 sinds" in s.j["110"]["msg"] and s.r(112)=="ok")
    ST(s,111,up=["b"]); s.pu("run","all"); s.t("still broken the next night: still spared",s.r(110)=="skipped" and s.r(111)=="ok")
    s.pu("run","110"); s.t("by name it does go",s.r(110)=="ok")
    ST(s,110,up=["c"]); ST(s,111,up=["c"],ports=[22,53]); s.pu("run","all"); s.t("repaired: both again",s.r(110)==s.r(111)=="ok")
    ST(s,111,ports=[22],up=["d"]); s.pu("run","111"); ST(s,110,up=["d"]); s.pu("run","all"); s.t("meant to be like this: once by name and it is the new normal",s.r(110)=="ok")
    s=paar("beidestuk"); ST(s,110,ports=[22]); ST(s,111,ports=[22]); s.pu("run","all"); s.t("both broken: nothing to spare",s.r(110)==s.r(111)=="ok")
    s=paar("dienstweg"); ST(s,111,runs=[]); s.pu("run","all"); s.t("a service without a port counts too",s.r(110)=="skipped" and "mist service named.service" in s.j["110"]["msg"])
    s=paar("uitgezet",extra="onboot: 1\n"); open(s.d+"/status/111","w").write("stopped"); s.pu("run","all"); s.t("the other one is off",s.r(110)=="skipped" and s.j["110"]["msg"].endswith("dns02 staat uit"))
    s=paar("reserve"); open(s.d+"/status/111","w").write("stopped"); s.pu("run","all"); s.t("off and meant to be off: no reason",s.r(110)=="ok")
    s=paar("nodeweg"); s.c["nodes"]["pve2"]["online"]=0; s.save(); s.members(); s.pu("run","all"); s.t("the other one is on a host that is gone",s.r(110)=="skipped" and "staat op pve2, en die is offline" in s.j["110"]["msg"])
    s=paar("uitgeschakeld"); ST(s,111,ports=[22]); open(s.d+"/pve/nightshift.toml","w").write("pair_check = false\n"); s.pu("run","all"); s.t("can be turned off",s.r(110)==s.r(111)=="ok")
    s=Cl("rij"); [s.g(110+i,f"web0{i+1}",f"pve{i+1}",extra="onboot: 1\n",state={"up":["a"]}) for i in range(3)]; open(s.d+"/status/112","w").write("stopped"); s.pu("run","all"); s.t("three in a row, one off: another one is still there",s.r(110)==s.r(111)=="ok")
def s_pairtell():
    ST=lambda s,k,**v:(lambda f,d:(d.update(v),json.dump(d,open(f,"w"))))(f"{s.d}/guests/{k}/state.json",json.load(open(f"{s.d}/guests/{k}/state.json")))
    def paar(n,**kw):
        s=Cl(n); s.g(110,"dns01",state={"up":["a"],"ports":[22,53]},**kw); s.g(111,"dns02","pve2",state={"up":["a"],"ports":[22,53],"runs":["named.service"]},**kw); s.g(112,"los","pve2",state={"up":["a"]}); s.pu("check","all"); s.pu("check","all"); return s
    # chosen by hand: it goes, and the report says what you passed by. A group from the web window is not chosen by hand
    s=paar("metdehand"); ST(s,111,ports=[22]); s.pu("run","110"); s.t("by name: done, and the report says so",s.r(110)=="ok" and any(w.startswith("zelf gekozen, terwijl dns02 mist poort 53 sinds") for w in s.j["110"]["warnings"]))
    ST(s,110,up=["b"]); ST(s,111,ports=[22],up=[]); os.environ["PVU_GROUP"]="1"; e=s.env(); del os.environ["PVU_GROUP"]; p=subprocess.run([sys.executable,PU,"run","110","112"],env=e,capture_output=True,text=True); r=sorted(x for x in os.listdir(s.d+"/log") if x[:2]=="20")[-1]; j={x["key"]:x for x in json.load(open(f"{s.d}/log/{r}/state.json"))["jobs"]}; s.t("everything from the web window: the pair is looked at",j["110"]["result"]=="skipped" and j["112"]["result"] in("ok","uptodate"))
    s=Cl("onbekend"); s.g(110,"dns01",state={"up":["a"],"ports":[22]}); s.g(111,"dns02","pve2","vm",state={"up":["a"]}); f=s.d+"/pve/nodes/pve2/qemu-server/111.conf"; x=open(f).read().replace("agent: 1","agent: 0"); open(f,"w").write(x)
    s.pu("check","all"); s.pu("run","all"); s.t("nobody can tell: it goes, and the report says so",s.r(110)=="ok" and "niet te zien of dns02 goed draait" in s.j["110"]["warnings"])
    ST(s,110,up=["b"]); open(s.d+"/pve/nightshift.toml","w").write("pair_strict = true\n"); s.pu("run","all"); s.t("strict: then it stays as it is",s.r(110)=="skipped" and s.j["110"]["msg"]=="niet aangeraakt, niet te zien of dns02 goed draait")
    s.pu("run","110"); s.t("strict, but by name it does go",s.r(110)=="ok")
def s_hang():
    s=Cl("hangt"); open(s.d+"/pve/nightshift.toml","w").write('stall = "5s"\n'); H1={"up":["a"],"hang":60}
    s.g(101,"a",state=H1); s.g(102,"b",state=H1); [s.g(103+i,n) for i,n in enumerate("cde")]; s.g(120,"dns01","pve2",state=H1); s.g(121,"dns02","pve2"); s.g(130,"fw","pve3",tags="last")
    t0=time.time(); s.pu("run","all","--max-failures","9"); d=time.time()-t0
    s.t("two hang on one node: the rest goes on",[s.r(i) for i in(101,102,103,104,105,130)]==["failed","failed","ok","ok","ok","ok"] and "hangt" in s.j["101"]["msg"] and "'updaten'" in s.j["101"]["msg"] and d<50)
    s.t("twin of a hanging machine is left alone",s.r(120)=="failed" and s.r(121)=="skipped" and "dns01 hangt" in s.j["121"]["msg"] and vrij(s))
    s=Cl("hangtstop"); open(s.d+"/pve/nightshift.toml","w").write('stall = "5s"\n'); [s.g(101+i,n,state=H1) for i,n in enumerate("abcd")]; [s.g(110+i,n) for i,n in enumerate("efghij")]
    s.pu("run","all","--max-failures","2"); s.t("too many hanging machines: nothing new",s.r(101)=="failed" and s.r(115)=="skipped" and "hangen" in s.j["115"]["msg"] and s.rc==1)
    s=Cl("traag"); open(s.d+"/pve/nightshift.toml","w").write('stall = "5s"\n'); s.g(101,"a",state={"up":["a"],"hang":7}); s.g(102,"b"); s.pu("run","all","--parallel","1")
    s2=Cl("traag-vm"); open(s2.d+"/pve/nightshift.toml","w").write('stall = "5s"\n'); [s2.g(n,x,"pve2","vm",state={"up":["a"],"hang":14}) for n,x in((201,"slow"),(202,"quick"))]; f=s2.d+"/pve/nodes/pve2/qemu-server/201.conf"; x=open(f).read(); open(f,"w").write("kvm: 0\n"+x); s2.pu("run","all","--max-failures","9")
    s2.t("a VM without hardware help may be silent for four times as long before it counts as hanging",[any("geen voortgang meer" in open(x).read() for x in glob.glob(f"{s2.d}/log/*/{n}.log")) for n in (201,202)]==[False,True] and s2.r(201)==s2.r(202)=="ok")
    s.t("silent for a while but moving on: simply fine",s.r(101)=="ok" and s.r(102)=="ok" and s.j["102"]["start"]<s.j["101"]["end"] and not s.j["101"]["stalled"] and s.rc==0)
    # Given up after 8 s: a slow computer stays under that, waiting for five others takes twice as long
    s=Cl("lang"); open(s.d+"/pve/nightshift.toml","w").write('stall = "4s"\n'); [s.g(101+i,n,state={"up":["a","b","c"],"slow":1}) for i,n in enumerate("abcdef")]; s.pu("run","all","--parallel","1"); s.t("waiting for a turn does not count as hanging",all(s.r(101+i)=="ok" for i in range(6)) and s.st["end"]-s.st["start"]>16)
    s=Cl("hanghost"); open(s.d+"/pve/nightshift.toml","w").write('stall = "5s"\n'); json.dump({"up":["x"],"hang":60},open(s.d+"/hosts/pve2/state.json","w")); s.pu("run","host"); s.t("hanging host: next hosts not touched",s.r("host:pve2")=="failed" and s.r("host:pve3")=="skipped" and s.r("host:pve1")=="skipped")
def s_scroll():
    import importlib.machinery,importlib.util,pty,fcntl,termios,struct
    l=importlib.machinery.SourceFileLoader("pvu",PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("pvu",l)); sys.dont_write_bytecode=True; l.exec_module(m); f=m.scroll
    s=Cl("scrollen"); s.pu("version")
    s.t("arithmetic: page 9 of 30, limits, back",[f(None,k,30,15) for k in(["down"],["pgdn"],["end"],["up"],["pgdn","home"],["end","down"],["pgdn","auto"],[])]==[1,9,21,0,0,21,None,None] and f(5,["down"],10,15) is None and f(25,[],30,15)==21 and f(21,[],30,40) is None)
    s=Cl("toetsen"); s.g(100,"m100",state={"up":["a","b","c","d"],"slow":3}); [s.g(100+i,f"m{100+i}",status="stopped") for i in range(1,30)]
    ms,sl=pty.openpty(); fcntl.ioctl(sl,termios.TIOCSWINSZ,struct.pack("HHHH",15,110,0,0))
    p=subprocess.Popen(["/bin/sh","-c",'stty -g >"$3/voor"; "$1" "$2" run all; r=$?; stty -g >"$3/na"; exit $r',"x",sys.executable,PU,s.d],env=dict(s.env(),TERM="xterm"),stdin=sl,stdout=sl,stderr=sl,start_new_session=True,preexec_fn=lambda: fcntl.ioctl(0,termios.TIOCSCTTY,0))
    import select as se
    buf=[b""]
    def lees(t):
        e=time.time()+t; b=b""
        while time.time()<e:
            if se.select([ms],[],[],.1)[0]:
                x=os.read(ms,65536); b+=x
        buf[0]+=b; return b.decode(errors="replace").split("\033[J")[-2:][0]
    wacht(s,"129"); a=lees(1.2); os.write(ms,b"\x1b[6~"); b=lees(.8); os.write(ms,b"\x1b[B\x1bOB"); c=lees(.8); os.write(ms,b"\x1b[F"); d=lees(.8); os.write(ms,b"\x1b"); e=lees(.8); os.write(ms,b"xq\x1b[Z"); g=lees(.6); os.write(ms,b"s"); h=lees(.8); os.write(ms,b"r"); i=lees(.8)
    def muis(b_,x,y,wat="M"): os.write(ms,f"\x1b[<{b_};{x};{y}{wat}".encode())
    lees(.2); muis(0,10,2); muis(0,10,2,"m"); k1=lees(.7); muis(0,10,2); k2=lees(.7); muis(0,3,2); k3=lees(.7); muis(65,20,8); muis(65,20,8); k4=lees(.7); muis(64,20,8); k5=lees(.7); muis(0,10,7); k6=lees(.7); os.write(ms,b"\x1b[<0;1"); lees(.3); os.write(ms,b"0;2M"); k7=lees(.7); os.write(ms,b"\x1b"); lees(.3)
    for _ in range(60):
        if "q = sluiten" in (x:=lees(.3)): break
    laatst=lees(1.5); open_=p.poll() is None; os.write(ms,b"\x1b"); os.write(ms,b"\x1b[F"); z=lees(.8); os.write(ms,b"q")
    for _ in range(20):
        if p.poll() is not None: break
        lees(.2)
    if p.poll() is None: p.kill()
    slot=lees(.4); s.rc=p.returncode; s.out="\n#####\n".join([a,b,c,d,e,g,h,i,k1,k2,k3,k4,k5,k6,k7]); na,voor=[open(f"{s.d}/{x}").read() for x in("na","voor")]; os.close(sl); os.close(ms)
    s.t("list too long: points at scrolling","en nog 21" in a and "scrollen" in a and "m100" in a)
    s.t("Page Down, arrows and End","10 t/m 18 van 30" in b and "m109" in b and "m108" not in b and "12 t/m 20 van 30" in c and "22 t/m 30 van 30" in d and "m129" in d)
    s.t("Esc back, other keys do nothing","en nog 21" in e and "en nog 21" in g and all(len(x.split("\n"))<=15 for x in(a,b,d,h,i)))
    s.t("s sorts, r reverses","NAAM↑" in h and "1 t/m 9 van 30" in h and "NAAM↓" in i and "m129" in i and "m100" not in i and "NAAM" in e and "NAAM↑" not in e)
    s.t("the table stays open afterwards, q closes",open_ and "22 t/m 30 van 30" in z and "m129" in z and "OVERGESLAGEN" in buf[0].decode(errors="replace").split("q = sluiten")[-1] and "29x staat uit" in buf[0].decode(errors="replace"))
    s.t("click on a column heading sorts, once more reverses","NAAM↑" in k1 and "NAAM↓" in k2 and "ID↑" in k3 and "NAAM" in k3 and "NAAM↓" not in k3)
    s.t("mouse wheel scrolls, click in the list does nothing, half a sequence counts","7 t/m 15 van 30" in k4 and "4 t/m 12 van 30" in k5 and "4 t/m 12 van 30" in k6 and "NAAM↑" in k7)
    alles=buf[0]; s.t("own screen page and mouse on and off again",all(alles.count(x)==1 for x in(b"\033[?1049h",b"\033[?1049l",b"\033[?1000h",b"\033[?1000l",b"\033[?1006l")) and alles.index(b"\033[?1049l")<alles.index(b"UP-TO-DATE" if b"UP-TO-DATE" in alles else b"GOED"))
    s.t("terminal back to normal afterwards",na==voor!="" and s.rc==0 and buf[0].count(b"\033[?25h")==1 and b"OPMERKING" in buf[0])
def s_layout():
    m=laad(); s=Cl("opmaak"); s.pu("version"); now=time.time(); kaal=lambda x: re.sub(r"\033\[[0-9;]*m","",x)
    def J(i,n,res="uptodate",msg="0 updates beschikbaar",w=(),**k): return {**dict(key=str(i),name=n,node="pve1",kind="lxc",phase="klaar",pct=None,result=res,msg=msg,net="backup 01:00",btime=now-3600,warnings=list(w),removed=[],upremoved=[],agents=[],reboot=False,snapshot=None,start=now-9,end=now),**k}
    H="app uit een Proxmox-helper-script: de app zelf werk je bij met het commando 'update' in deze guest"; oud=J(110,"oudestand"); del oud["btime"]
    L=[J(101,"een","ok","1 updates beschikbaar"),J(102,"twee","ok","4 updates beschikbaar, 2 op te ruimen",removed=["a","b"]),J(103,"proxy",w=[H]),J(104,"proxy-met-een-heel-erg-lange-naam",w=[H,"iets heel nieuws: "+"woord "*40]),J(105,"oudebackup",btime=now-90*86400),J(106,"zonder",net="geen",btime=None,reboot=True),J(107,"vm","skipped","guest agent staat uit. Firewall of ander apparaat: x",kind="vm"),J(108,"uit","skipped","staat uit"),oud]
    st=lambda jobs,mode="check",**k: {**dict(run="r",mode=mode,title="check all",node="pve1",start=now-9,end=now,done=True,stop=None,pid=1,jobs=jobs),**k}
    r=m.report(st(L),False,120); s.out=r; X=r.split("\n"); T={x.split()[0]:x for x in X[2:12]}
    s.t("table: reason is right next to it","▲ 1 update " in T["101"] and "▲ 4 updates" in T["102"] and T["102"].endswith("2 op te ruimen") and T["103"].endswith("app zelf bijwerken") and "nodig" in T["106"] and T["107"].endswith("guest agent uit") and "x let op" not in r)
    s.t("table: columns straight",len({T[k].index("lxc") for k in("101","102","103","104","106")}|{T["ID"].index("SOORT")})==1)
    s.t("report: grouped","App zelf bijwerken: geef 'update' in de container (Proxmox-helper-script) (2)\n    103 proxy" in r and "\nBACKUP ONTBREEKT OF IS OUD (2)\n  105 oudebackup   " in r and "\nREBOOT NODIG (1)\n  106 zonder" in r and "Guest agent staat uit (1)" in r and r.index("OVERGESLAGEN (2)")<r.index("TER INFORMATIE (2)")<r.index("LET OP (1)")<r.index("REBOOT NODIG")<r.index("0 mislukt"))
    s.t("nowhere wider than the screen",all(len(kaal(x))<=b for b in(80,100,140) for x in m.report(st(L),True,b).split("\n")+m.screen(st(L),b,40)))
    s.out=r=m.report(st(L),False,120,order=("backup",False)); K=lambda o,L=L,mo="check": [j["key"] for j in m.arrange(st(L,mo),o)]
    s.t("sorting: arrow in the heading, table in order, rest the same","BACKUP↑" in r and [x.split()[0] for x in r.split("\n")[3:12]]==K(("backup",False)) and r[r.index("OVERGESLAGEN"):]==m.report(st(L),False,120)[m.report(st(L),False,120).index("OVERGESLAGEN"):])
    W=[J(1,"b","uptodate"),J(2,"A",None,"",net=""),J(3,"c","failed","x",reboot=True),J(4,"d",None,"",start=None),J(5,"e","ok","2 updates"),J(6,"f","ok","30 updates"),J(7,"g","skipped","staat uit",net="",btime=None,node="pve0")]
    s.out=str({c:K((c,False),W) for c in m.SORTS}); s.t("sorting: every column",K(("status",False),W)==list("3246517") and K(("naam",False),W)==list("2134567") and K(("node",False),W)[0]=="7" and K(("reboot",False),W)[0]=="3" and K(("id",True),W)==list("7654321") and K((None,False),W)==list("1234567") and K(("backup",False))[:2]==["106","105"] and K(("backup",True))[-3:]==["105","106","110"] and K(("opmerking",False),W)[:2]==["7","3"] and all(sorted(K((c,z),W))==list("1234567") for c in m.SORTS for z in(0,1)))
    C=m.columns(st(L),120); f=lambda o,*k: m.resort(o,k,C); s.t("sorting: keys",f((None,False),"sort")==(("naam",False),["home"]) and f((None,False),"sortback")[0]==("opmerking",False) and f(("opmerking",False),"sort")[0]==(None,False) and f(("node",False),"reverse")[0]==("node",True) and f(("node",True),"auto","down")==((None,False),["auto","down"]) and f((None,False),("click",3,2))[0]==("id",True) and f((None,False),("click",500,2))[0]==("opmerking",False) and f(("node",False),("click",9,5))==(("node",False),[]) and f(("backup",True))==(("backup",True),[]))
    V=J(9,"defs","ok","alleen virusdefinities"); s.out=x=m.summary(st(L+[V]),False,100)
    s.t("closing: short and only what needs attention",len(x.split("\n"))<=16 and all(len(l)<=100 for l in x.split("\n")) and "UPDATES           2   101 een (1) · 102 twee (4)" in x and "GEEN BACKUP       1   106 zonder" in x and "OUDE BACKUP       1   105 oudebackup (" in x and "OVERGESLAGEN      2   1x guest agent uit · 1x staat uit" in x and "LET OP            1   104 proxy-met" in x and "UP-TO-DATE        6" in x)
    x=m.report(st([V]),False,120); s.t("only virus definitions does not count as updates","✔ up-to-date" in x and "nieuwe virusdefinities" in x and " 1 up-to-date" in x and "met updates" not in x)
    s.out=x=m.summary(st([J(1,"a","failed","kapot",snapshot="s"),J(2,"b","unhealthy","3 pakketten",w=["service omgevallen sinds de update: x.service"]),*[J(i,f"m{i}",reboot=True) for i in range(10,50)]],"run",stop="te veel fouten"),False,100); s.t("closing: errors on top, long list cut off",x.index("GESTOPT")<x.index("1 a: kapot (terugdraaien: nightshift rollback 1)")<x.index("2 b: gestopt: x.service")<x.index("REBOOT NODIG     40") and "… en nog 25" in x and len(x.split("\n"))<=14)
    k=m.report(st([J(1,"a","failed","kapot",snapshot="s"),J(2,"b","unhealthy","3 pakketten",w=["service omgevallen sinds de update: x.service"])],"run"),False,120,short=True); s.out=k
    s.t("notice on a phone: most important first, without a table","OPMERKING" not in k and k.index("1 mislukt")<k.index("MISLUKT (1)\n  1 a   kapot\n    terugdraaien: nightshift rollback 1")<k.index("MAAR CONTROLEREN (1)\n  2 b   gestopt: x.service"))
    f=m.color_help(m.HELP["opties"]); s.t("help: colour does not change the text",kaal(f)==m.HELP["opties"].replace("  - ","  • ") and "\033[1;36mOPTIES" in f and "\033[32m  --snapshot" in f)
    s.pu(); kort=s.out; s.pu("help"); s.t("short overview and full help, without colour in a pipe","MEER HULP" in kort and "INSTELLINGEN" not in kort and "INSTELLINGEN" in s.out and "\033" not in kort+s.out and len(kort.split("\n"))<=80)
def s_chain():
    if "PWSH" not in os.environ: print("  --   chain with real PowerShell skipped (set PWSH)"); return
    s=Cl("keten",osid={"401":"mswindows","402":"mswindows","403":"mswindows"})
    def vm(id,name,ups,**k):
        s.g(id,name,"pve2","vm",ostype="win11",backup=None); r=f"{s.d}/guests/{id}"
        for d in("Program Files","Windows/System32/catroot2","Windows/SoftwareDistribution"): os.makedirs(f"{r}/{d}")
        z=dict(done=False,after=0,cats=[],eula=False,downloaded=False,input=False,dlErr=None,err=None,throw=None,reboot=False,fixedByDism=False)
        json.dump(dict(dict(updates=[dict(z,**u) for u in ups],services=["MSSQL"],ports=[80,3389],free=50,freeAfter=50,dismCode=0),**k),open(r+"/wu.json","w"))
        f=r+"/Windows/System32/shutdown.exe"; open(f,"w").write(f'#!/bin/sh\nn=$(cat "{r}/boots" 2>/dev/null || echo 0); echo $((n+1)) >"{r}/boots"\n'); os.chmod(f,0o755)
    vm(401,"server",[dict(title="KB1 mise à jour",reboot=True),dict(title="KB2"),dict(title="KB3",after=1,reboot=True)],rebootAfter=1); vm(402,"sql",[dict(title="KB1")],breaks="MSSQL"); vm(403,"bij",[])
    s.pu("check","windows"); s.t("check",s.j["401"]["updated"]==2 and s.r(403)=="uptodate" and s.rc==0); time.sleep(1)
    s.pu("run","windows","--reboot","--auto-rollback","--parallel","3"); boots=lambda i: open(f"{s.d}/guests/{i}/boots").read().strip()
    s.t("three updates over two restarts",s.r(401)=="ok" and s.j["401"]["updated"]==3 and boots(401)=="2" and not s.j["401"]["reboot"] and not s.j["401"]["warnings"])
    s.t("SQL service gone: rolled back",s.r(402)=="rolledback" and "MSSQL" in s.j["402"]["msg"] and any("MSSQL" in w for w in s.j["402"]["warnings"]))
    s.t("nothing to do: no snapshot",s.r(403)=="uptodate" and not s.calls("qm snapshot 403")); time.sleep(1)
    s.pu("reboot","403"); s.t("reboot: Windows does not need it",s.r(403)=="uptodate" and not os.path.exists(s.d+"/guests/403/boots")); time.sleep(1); s.pu("reboot","403","--always"); s.t("reboot --always on Windows",s.r(403)=="ok" and boots(403)=="1")
def s_iso():
    m=laad(); G=type("G",(),{}); g=G(); g.node=G(); g.node.name="pve1"; V=[]
    g.node.api=lambda p,*a,**k: [{"volid":"local:iso/"+v} for v in V] if p.endswith("/content") else [{"storage":"local","active":1,"content":"iso,backup"},{"storage":"weg","active":0,"content":"iso"}]
    s=Cl("isokeuze"); s.rc=0; s.out=""; K=lambda n,b: [x[10:] for x in m.iso_choice(g,n,b)]
    V[:]=["virtio-win-0.1.262.iso","debian-13.2.0-amd64-netinst.iso","SW_DVD9_Win_Server_STD_CORE_2022_2108.iso","SW_DVD9_Win_Server_STD_CORE_2019.iso","20348.169.210806-2348.fe_release_svc_refresh_SERVER_EVAL_x64FRE_en-us.iso","Win11_24H2_Dutch_x64.iso","SERVER_EVAL_x64FRE_en-us.iso","windows10.iso","ubuntu-22.04-live-server-amd64.iso","SW_DVD5_Windows_Svr_2012_R2.iso"]
    a=K("Microsoft Windows Server 2022 Standard","20348"); s.t("server 2022: build number, year, then unknown",a[:3]==[V[4],V[2],V[6]] and not any("2019" in x or "virtio" in x or "Win11" in x or "debian" in x for x in a)); s.out=str(a)
    s.t("server 2012 R2",K("Microsoft Windows Server 2012 R2 Standard","9600")[0]==V[9]); s.t("Windows 11 and 10",K("Microsoft Windows 11 Pro","26100")[0]==V[5] and K("Microsoft Windows 10 Pro","19045")[0]==V[7])
    q=dict(act="repair",pick=["7"],os=[],nodes=[],flags=["reboot","docker"],remove=[],parallel=None); inv=[dict(key="7",name="srv",tags=[],kind="vm",os="windows",node="pve1")]; sp=m.clean_spec(q,inv); s.out=str(sp)
    s.t("web: repair with restart, other options lapse",sp["flags"]==["reboot"] and m.spec_argv(sp)[:2]==["repair","7"] and "--reboot" in m.spec_argv(sp) and "--extras" not in m.spec_argv(sp))
    if "PWSH" not in os.environ: print("  --   lending an ISO with real PowerShell skipped (set PWSH)"); return
    GOED="local:iso/Server_2022_nl.iso"; s=Cl("isolenen",osid={str(i):"mswindows" for i in range(411,416)},isos={"local:iso/SERVER_2022_oud.iso":17763,GOED:20348,"local:iso/virtio-win.iso":0,"local:iso/20348.1_stuk.iso":20348},isostuk=["local:iso/20348.1_stuk.iso"])
    s.c["storages"]["pve2"].append({"storage":"local","type":"dir","active":1,"content":"iso,vztmpl"}); OUD="local:iso/virtio-win.iso,media=cdrom,size=600M"
    def vm(id,cd,**k):
        s.g(id,f"srv{id}",kind="vm",node=k.pop("node","pve2"),ostype="win11",extra=cd); r=f"{s.d}/guests/{id}"
        for d in("Program Files","Windows/System32/catroot2","Windows/SoftwareDistribution"): os.makedirs(f"{r}/{d}")
        open(r+"/host","w").close(); z=dict(done=False,after=0,cats=[],eula=False,downloaded=False,input=False,dlErr=None,throw=None,reboot=False)
        json.dump(dict(dict(updates=[dict(z,title="KB1",err="800F081F",fixedByDism=True)],services=["MSSQL"],ports=[80],free=50,freeAfter=50,dismCode=-2146498529),**k),open(r+"/wu.json","w"))
        f=r+"/Windows/System32/shutdown.exe"; open(f,"w").write(f'#!/bin/sh\nn=$(cat "{r}/boots" 2>/dev/null || echo 0); echo $((n+1)) >"{r}/boots"\n'); os.chmod(f,0o755)
    cf=lambda i,n="pve2": open(f"{s.d}/pve/nodes/{n}/qemu-server/{i}.conf").read(); L=lambda i: open(f"{s.d}/log/{s.st['run']}/{i}.log").read()
    vm(411,f"ide2: {OUD}\nide0: local-lvm:vm-411-cloudinit,media=cdrom\n",history=[dict(title="KB1",result=4,code="800F081F")]); vm(412,""); vm(413,"ide2: none,media=cdrom\n",node="pve3"); vm(414,"ide2: none,media=cdrom\n",dismSrc=-2146498529)
    vm(415,"",dismCode=0,updates=[dict(title="KB5",done=False,after=0,cats=[],eula=False,downloaded=False,input=False,dlErr=None,throw=None,err=None,reboot=True),dict(title="KB6",done=False,after=1,cats=[],eula=False,downloaded=False,input=False,dlErr=None,throw=None,err=None,reboot=False)])
    s.pu("repair","411","412","413","414","415","--reboot","--parallel","5","--max-failures","9"); j=s.j; Q=[c.split(" qm set ")[1].strip() for c in s.calls(" pve2 qm set 411")]
    s.t("right ISO found, update installed after all",s.r(411)=="ok" and j["411"]["updated"]==1 and "DISM met Windows-ISO" in str(j["411"]["warnings"]))
    s.t("wrong version skipped, own disc back",f"{GOED},media=cdrom" in Q[-2] and Q[-1]==f"411 --ide2 {OUD}" and f"ide2: {OUD}" in cf(411) and "cloudinit,media" in cf(411) and "andere versie" in L(411) and "niet in het cd-station te leggen" in L(411))
    s.t("without a CD drive: reported, VM not changed",s.r(412)=="failed" and any("geen cd-station" in w for w in j["412"]["warnings"]) and not any("vervolg" in w for w in j["412"]["warnings"]) and not s.calls("qm set 412"))
    s.t("no ISO in the storage: says which one is needed",s.r(413)=="failed" and any("zet de ISO van Windows Server 2022" in w for w in j["413"]["warnings"]) and not s.calls("qm set 413"))
    s.t("broken even with the ISO: CD drive empty, repair upgrade",s.r(414)=="failed" and "ide2: none,media=cdrom" in cf(414) and any("reparatie-upgrade" in w for w in j["414"]["warnings"]))
    s.t("continues with updates after the restart, no second repair",s.r(415)=="ok" and j["415"]["updated"]==2 and open(s.d+"/guests/415/wincalls").read().count("RestoreHealth")==1)
    s.t("report names the next step","volgende stap" in s.out and "Windows Update was kapot en is gerepareerd" in s.out)
def vrij(s):     # the report is there a moment before the lock is gone
    for _ in range(100):
        if fixpoint(s): return True
        time.sleep(.1)
    return False
def fixpoint(s): return not os.path.exists(s.d+"/pve/pve-update.lock")
def laad():
    l=importlib.machinery.SourceFileLoader("pvu",PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("pvu",l)); sys.dont_write_bytecode=True; l.exec_module(m); return m
def s_all():
    s=Cl("alles",osid={"202":"mswindows","203":"freebsd"},deadagent=[204])
    s.g(101,"pihole"); s.g(102,"web","pve2"); s.g(103,"cloud","pve3",backup=30); s.g(104,"klaar","pve2",state={},backup=None)
    s.g(105,"uit",status="stopped"); s.g(106,"nooit",tags="noupdate"); s.g(107,"tmpl",extra="template: 1\n")
    s.g(201,"docker","pve2","vm"); s.g(202,"win","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1"]]}}); s.g(203,"opnsense","pve1","vm",state={"kind":"opn","up":["x"]}); s.g(204,"stil","pve3","vm"); s.g(205,"dbvm","pve3","vm",backup=None)
    s.pu("run","all")
    s.t("guests on 3 nodes updated",all(s.r(k)=="ok" for k in(101,102,103,201,202,205)))
    s.t("no snapshot and no backup by default",not s.calls("pct snapshot") and not s.calls("qm snapshot") and not s.calls("vzdump") and s.j["205"]["net"]=="geen" and s.j["101"]["net"].startswith("backup"))
    for i in("103","205"): json.dump({"up":["a"]},open(f"{s.d}/guests/{i}/state.json","w"))
    s.pu("run","103","104","205","--snapshot"); s.t("--snapshot: yes, unless there is nothing to do",s.calls("pct snapshot 103") and s.calls("qm snapshot 205") and not s.calls("snapshot 104")); time.sleep(1); s.pu("run","all")
    s.t("nothing to do: no snapshot",s.r(104)=="uptodate")
    s.t("off/bsd/silent agent skipped",all(s.r(k)=="skipped" for k in(105,203,204)))
    s.t("noupdate, template and hosts do not come along",not {"106","107","host:pve1"}&set(s.j))
    s.t("rc 0, lock gone, vm without ram",s.rc==0 and vrij(s))
    s.pu("run","106"); s.t("noupdate does with an explicit ID",s.r(106)=="ok")
    s.pu("rollback","103"); s.t("rollback and on again",s.rc==0 and s.calls("pve3 pct rollback 103") and open(s.d+"/status/103").read()=="running")
    s.pu("rollback","101"); s.t("rollback without a snapshot points to the backup",s.rc==1 and "--from-backup" in s.out)
    s.pu("rollback","101","--from-backup"); s.t("restore a backup",s.rc==0 and s.calls("pct restore 101 pbs:backup/ct/101/x --force 1 --storage local-lvm"))
    s.pu("cleanup","--all"); s.t("cleanup",s.calls("delsnapshot 205") and "[pveupd" not in open(s.d+"/pve/nodes/pve3/qemu-server/205.conf").read())
    s.pu("list"); s.t("list",s.rc==0 and "agent stil" in s.out and "pve3" in s.out); s.lijst=s.out
    s.pu("report"); s.t("report",s.rc==0 and "OPMERKING" in s.out)
def s_select():
    s=Cl("selectie"); s.g(101,"web1"); s.g(102,"web2","pve2",tags="prod"); s.g(201,"vm1","pve2","vm"); s.g(202,"w","pve2","vm",ostype="win11")
    def sel(*a): s.pu("check",*a); return set(s.j)
    s.t("lxc",sel("lxc")=={"101","102"}); time.sleep(1); s.t("vm --not windows",sel("vm","--not","windows")=={"201"}); time.sleep(1)
    s.t("linux --not tag",sel("linux","--not","tag:prod")=={"101","201"}); time.sleep(1); s.t("pattern + node",sel("web*","node:pve2")=={"101","102","201","202"})
    n=len(os.listdir(s.d+"/log"))
    s.pu(); s.t("without arguments: help",s.rc==0 and "COMMANDO'S" in s.out)
    s.pu("run"); s.t("run without a target",s.rc==2 and "geen doel" in s.out)
    s.pu("run","101","bestaatniet"); s.t("unknown target: nothing done",s.rc==2 and "niet gevonden" in s.out)
    s.pu("run","101","--foute-optie"); s.t("unknown option",s.rc==2)
    s.t("no runs from wrong input",len(os.listdir(s.d+"/log"))==n and not s.calls(" snapshot ") and vrij(s))
    open(s.d+"/pve/nightshift.toml","w").write('paralel = 3\n'); s.pu("config"); s.t("typo in config",s.rc==2 and "paralel" in s.out)
    s=Cl("herkend",osid={"301":"mswindows","302":"mswindows"}); s.g(101,"a"); s.g(301,"w1","pve2","vm",ostype="other",state={"win":{"rounds":[["KB1"]]}}); s.g(302,"w2","pve2","vm",state={"win":{"rounds":[["KB1"]]}}); s.g(303,"l1","pve2","vm",ostype="other")
    def sel2(*a): s.pu("check",*a); time.sleep(1); return {j["key"] for j in json.load(open(sorted(glob.glob(s.d+"/log/20*/state.json"))[-1]))["jobs"]}
    sel2("all"); K=json.load(open(s.d+"/log/herkend.json")); s.out=str(K); s.t("check remembers what is really running",K=={"301":["windows","other"],"302":["windows","l26"],"303":["linux","other"]})
    s.t("windows and linux are right after that",sel2("windows")=={"301","302"} and sel2("linux")=={"101","303"})
    c=s.d+"/pve/nodes/pve2/qemu-server/302.conf"; x=open(c).read(); open(c,"w").write(x.replace("ostype: l26","ostype: l24")); s.pu("list","linux"); s.t("type changed in Proxmox: recognition no longer counts","302" in s.out and "301" not in s.out)
    open(s.d+"/log/herkend.json","w").write("[kapot"); s.pu("list"); s.t("broken file gives no error",s.rc==0 and "301" in s.out)
def s_host():
    s=Cl("hosts"); s.g(101,"a"); s.pu("run","all","host")
    s.t("all hosts",all(s.r("host:pve%d"%i)=="ok" for i in(1,2,3)))
    s.t("repo fixed on every host",all("Enabled: no" in open(f"{s.d}/hosts/pve{i}/etc/apt/sources.list.d/pve-enterprise.sources").read() and os.path.exists(f"{s.d}/hosts/pve{i}/etc/apt/sources.list.d/pve-update-pve.sources") for i in(1,2,3)))
    j=s.j; s.t("one by one, own node last, after guests",j["101"]["end"]<=j["host:pve2"]["start"] and j["host:pve2"]["end"]<=j["host:pve3"]["start"] and j["host:pve3"]["end"]<=j["host:pve1"]["start"])
    s2=Cl("hostfout"); json.dump({"up":["x"],"remv":["proxmox-ve"]},open(s2.d+"/hosts/pve2/state.json","w")); s2.pu("run","host")
    s2.t("host fails: the rest not touched",s2.r("host:pve2")=="failed" and s2.r("host:pve3")=="skipped" and s2.r("host:pve1")=="skipped" and s2.rc==1)
    s3=Cl("quorum"); s3.g(101,"a"); s3.members(0); s3.pu("run","all"); s3.t("no quorum: refuse",s3.rc==2 and "quorum" in s3.out)
def s_fail():
    f={"up":["a"],"upfail":9}
    s=Cl("canary"); s.g(101,"a",tags="canary",state=f); s.g(102,"b"); s.pu("run","all"); s.t("canary stops the rest",s.r(101)=="failed" and s.r(102)=="skipped" and s.rc==1)
    s=Cl("maxfout"); [s.g(100+i,"abcdefg"[i],state=f) for i in range(1,7)]; s.pu("run","all","--parallel","1"); s.t("stop after 3",[s.r(100+i) for i in range(1,7)]==["failed"]*3+["skipped"]*3)
    s=Cl("autoterug"); s.g(101,"a",backup=None,state={"up":["a"],"breaksvc":1}); s.g(102,"b",state={"up":["a"],"breaksvc":1}); s.pu("run","all","--auto-rollback")
    s.t("snapshot back, backup not",s.r(101)=="rolledback" and s.r(102)=="rolledback" and s.calls("pct snapshot 102") and not s.calls("restore") and open(s.d+"/status/101").read()=="running")
def s_retry():
    log=lambda s,k: open(glob.glob(f"{s.d}/log/2*/{k}.log")[-1]).read(); cfg=lambda s,x: open(s.d+"/pve/nightshift.toml","w").write(x)
    s=Cl("opnieuw",hik={"101":[2,""],"103":[3,"get-osinfo"],"104":[1,"start"],"105":[99,""],"106":[1,"probe"]},osid={"106":"mswindows"}); [s.g(100+i,"abcdefg"[i]) for i in(1,2)]; s.g(103,"vm",kind="vm"); s.g(104,"start"); s.g(105,"dood","pve2"); s.g(106,"win","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1"]]}})
    s.pu("run","all","--parallel","1","--max-failures","9"); s.t("container and VM that answer later: updated",[s.r(i) for i in(101,102,103)]==["ok"]*3 and s.j["101"]["updated"]==2 and not s.j["101"]["warnings"])
    s.t("attempt and reason in the log, final result clean","opnieuw proberen, 2 van 3" in log(s,101) and "Connection refused" in log(s,101) and "opnieuw" not in s.j["101"]["msg"] and "opnieuw proberen, 3 van 3" in log(s,103))
    s.t("Windows too",s.r(106)=="ok" and "opnieuw proberen, 1 van 3" in log(s,106))
    s.t("slot is freed: the next one goes ahead meanwhile",s.j["102"]["end"]<s.j["101"]["end"])
    s.t("stays silent: failed after four attempts, with a reason",s.r(105)=="failed" and "4x geprobeerd" in s.j["105"]["msg"] and "Connection refused" in s.j["105"]["msg"] and s.rc==1)
    s.t("update already started: never start again",s.r(104)=="failed" and "geprobeerd" not in s.j["104"]["msg"] and len([c for c in s.calls(" 104 ") if " start update " in c])==1)
    s=Cl("oudantwoord",hik={"101":[1,"start update"],"301":[1,"start update",11]},osid={"301":"mswindows"}); s.g(101,"a",tags="snapshot",state={"up":["a","b"]}); s.g(301,"win","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1","KB2"]]}})
    s.pu("run","101","301"); s.t("start got lost: never the result of the check before it",[s.r(i) for i in(101,301)]==["failed"]*2 and all("agent start niet" in s.j[str(i)]["msg"] for i in(101,301)) and json.load(open(s.d+"/guests/101/state.json"))["up"]==["a","b"] and s.rc==1); time.sleep(1)
    s.pu("run","101","301"); s.t("the next time it simply works",[s.r(i) for i in(101,301)]==["ok"]*2)
    s=Cl("antwoordkwijt",hik={"301":[1,"start check",11]},osid={"301":"mswindows"}); s.g(301,"win","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1"]]}}); s.pu("check","301"); s.t("it did start, only the answer got lost: carries on",s.r(301)=="ok" and s.j["301"]["updated"]==1); time.sleep(1)
    s=Cl("herstartkwijt",hik={"101":[1,"systemctl reboot"]},osid={"301":"mswindows","302":"mswindows"}); s.g(101,"a"); w=lambda i,n,**k: s.g(i,n,"pve2","vm",ostype="win11",state={"win":k}); w(301,"kwijt",kwijt=1); w(302,"weigert",rounds=[["KB1","KB2"]],weigert=1)
    s.pu("reboot","101","301","--always"); s.t("lost restart command: asked again, restarted once",[s.r(i) for i in(101,301)]==["ok"]*2 and "nog een keer vragen" in log(s,101)+log(s,301) and json.load(open(s.d+"/guests/101/state.json"))["reboots"]==1 and open(s.d+"/guests/301/bootid").read()=="1"); time.sleep(1)
    s.pu("run","302","--reboot"); s.t("one update that Windows refuses does not hold up the restart, but stays in the report",s.r(302)=="unhealthy" and open(s.d+"/guests/302/bootid").read()=="1" and not s.j["302"]["reboot"] and any("KB5034441" in x for x in s.j["302"]["warnings"]) and not any("eerst herstarten" in x for x in s.j["302"]["warnings"]))
    s=Cl("nietopnieuw",hik={"101":[1,""]},deadagent=[102]); s.g(101,"a"); s.g(102,"b",kind="vm"); cfg(s,"retries = 0\n"); s.pu("check","all"); s.t("retries = 0: the result right away",s.r(101)=="failed" and s.r(102)=="skipped" and "geprobeerd" not in s.out and "opnieuw" not in log(s,101)); time.sleep(1)
    cfg(s,"retries = 1\n"); os.remove(s.d+"/guests/101/hik"); s.pu("check","all"); s.t("retries = 1, also with a check",s.r(101)=="ok" and "2x geprobeerd" in s.j["102"]["msg"] and s.r(102)=="skipped" and s.rc==0); time.sleep(1)
    cfg(s,"retries = 11\n"); s.pu("check","all"); s.t("too many: explanation","tussen 0 en 10" in s.out and s.rc==2)
    s=Cl("opnieuwboot",hik={"101":[2,"prereboot"],"102":[1,""]}); s.g(101,"a",tags="last"); s.g(102,"b",tags="last"); s.pu("reboot","all","--always"); s.t("restarting: again too, restarted exactly once, in order",[s.r(101),s.r(102)]==["ok"]*2 and all(json.load(open(f"{s.d}/guests/{i}/state.json")).get("reboots")==1 for i in(101,102)) and s.j["101"]["end"]<=s.j["102"]["start"])
    s=Cl("opnieuwstop",hik={"101":[99,""]}); s.g(101,"a"); cfg(s,"retries = 10\n"); import threading
    def stop():
        for _ in range(200):
            time.sleep(.05)
            if "opnieuw proberen, 2 van 10" in "".join(open(f).read() for f in glob.glob(s.d+"/log/2*/101.log")): break
        subprocess.run([sys.executable,PU,"stop"],env=s.env(),capture_output=True)
    th=threading.Thread(target=stop); th.start(); s.pu("run","101"); th.join(); s.t("stopping while waiting: done, with the real reason",s.r(101)=="failed" and "Connection refused" in s.j["101"]["msg"] and s.j["101"]["end"])
def s_net():
    s=Cl("vangnet",nosnap=[101,102]); s.g(101,"bind",backup=None); s.g(103,"verif"); s.c["backups"]["pbs"][-1]["verification"]={"state":"failed"}; s.save(); s.g(104,"tag",tags="snapshot"); s.g(105,"mp",extra="mp0: local-lvm:vm-105-disk-1,mp=/data\n")
    s.pu("run","all"); s.t("only the tag gives a snapshot",not s.calls("vzdump") and s.calls("pct snapshot 104") and not s.calls("pct snapshot 103") and s.r(101)=="ok"); time.sleep(1)
    for i in(101,103,104,105): json.dump({"up":["a"]},open(f"{s.d}/guests/{i}/state.json","w"))
    s.pu("run","all","--snapshot"); s.t("no snapshot possible: vzdump without cleaning up",s.r(101)=="ok" and s.calls("vzdump 101 --storage pbs --mode snapshot --remove 0"))
    s.t("failed verification/tag/disk outside backup: snapshot",{re.search(r"snapshot (\d+)",c)[1] for c in s.calls(" snapshot ") if " snapshot 1" in c or " snapshot 2" in c}=={"103","104","105"})
    s=Cl("dumpfout",nosnap=[101],dumpfail=1); s.g(101,"bind",backup=None); s.pu("run","101","--snapshot"); s.t("backup fails: do not update, counts as failed",s.r(101)=="failed" and s.rc==1 and "a" in open(s.d+"/guests/101/state.json").read())
    s=Cl("volle-pool",thin=96); s.g(101,"x",backup=None); s.pu("run","101","--snapshot","--no-safety-net","skip"); s.t("full pool: no snapshot",s.r(101)=="skipped" and "96%" in s.out)
    s=Cl("stoodaluit"); s.g(101,"x",status="stopped"); s.pu("run","101","--start-stopped"); s.t("on, updated, off again",s.r(101)=="ok" and open(s.d+"/status/101").read()=="stopped")
    s=Cl("nodeuit"); s.c["nodes"]["pve3"]["online"]=0; s.members(); s.g(101,"x","pve3"); s.g(102,"y"); s.pu("run","all"); s.t("node offline: the rest goes on",s.r(101)=="skipped" and s.r(102)=="ok")
def s_parallel():
    slow={"up":["a","b","c"],"slow":.25}
    s=Cl("volgorde"); [s.g(100+i,"abcdefg"[i],state=slow) for i in range(1,5)]; s.g(110,"adns","pve2",tags="group-dns",state=slow); s.g(111,"bdns","pve3",tags="group-dns",state=slow); s.g(120,"fw","pve2",tags="last",state=slow)
    s.pu("run","all"); j=s.j; ov=lambda a,b: j[a]["start"]<j[b]["end"] and j[b]["start"]<j[a]["end"]
    m=max(sum(j[x]["start"]<=j[y]["start"]<j[x]["end"] for x in("101","102","103","104")) for y in("101","102","103","104"))
    s.t("max 2 per node, group not together, last goes last",m==2 and not ov("110","111") and all(j[k]["end"]<=j["120"]["start"] for k in j if k!="120"))
    s=Cl("namen"); [s.g(i,n,p,state=slow) for i,n,p in((161,"proxy01","pve1"),(163,"proxy02","pve2"),(164,"NPM3.a.nl","pve3"),(165,"npm4.a.nl","pve1"),(166,"ct166","pve2"),(167,"ct167","pve3"))]; s.pu("run","all"); j=s.j
    s.t("sequence numbers one after another, also across nodes",all(s.r(i)=="ok" for i in(161,163,164,165,166,167)) and not ov("161","163") and not ov("164","165")); s.t("other names and default names may go together",ov("161","164") and ov("166","167"))
    s=Cl("migratie"); s.g(101,"eerst",state=slow); s.g(102,"verhuist",state={"up":["a"]})
    p=subprocess.Popen([sys.executable,PU,"run","all","--parallel","1"],env=s.env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); wacht(s,"101")
    os.rename(s.d+"/pve/nodes/pve1/lxc/102.conf",s.d+"/pve/nodes/pve2/lxc/102.conf")
    q=subprocess.run([sys.executable,PU,"run","102"],env=s.env(),capture_output=True,text=True); s.rc=q.returncode; s.out=q.stderr
    s.t("second run refuses",q.returncode==2 and "loopt al" in q.stderr)
    s.out=p.communicate()[0]; s.pu("report"); s.t("guest followed to another node",s.r(102)=="ok" and s.j["102"]["node"]=="pve2")
    s=Cl("ctrlc"); s.g(101,"a",state=slow); s.g(102,"b",state=slow)
    p=subprocess.Popen([sys.executable,PU,"run","all","--parallel","1"],env=s.env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); wacht(s,"101"); p.send_signal(signal.SIGINT); t0=time.time(); s.out=p.communicate()[0]; s.rc=p.returncode
    s.t("ctrl+c only closes the screen",s.rc==130 and time.time()-t0<3 and "gaat gewoon door" in s.out and not fixpoint(s) and not glob.glob(s.d+"/log/*/stop"))
    p=subprocess.Popen([sys.executable,PU,"watch","--plain"],env=s.env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); s.j={}; x=p.stdout.readline(); p.send_signal(signal.SIGINT); x+=p.communicate()[0]; s.out=x; s.t("ctrl+c in watch too",p.returncode==130 and "gaat gewoon door" in x)
    s.pu("watch","--plain"); s.t("after ctrl+c: the run finishes everything",s.r(101)=="ok" and s.r(102)=="ok" and s.st["done"] and not s.st["stop"] and s.rc==0 and vrij(s))
    s=Cl("stop"); s.g(101,"a",state=slow); s.g(102,"b",state=slow)
    p=subprocess.Popen([sys.executable,PU,"run","all","--parallel","1"],env=s.env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); wacht(s,"101"); s.pu("stop"); s.t("stop: message",s.rc==0 and "niets nieuws" in s.out); s.out=p.communicate()[0]; s.rc=p.returncode; s.pu("report")
    s.t("stop finishes what is active",s.r(101)=="ok" and s.r(102)=="skipped")
    import pty,fcntl,termios,struct,threading
    s=Cl("ctrlcscherm"); s.g(101,"a",state=slow); ms,sl=pty.openpty(); fcntl.ioctl(sl,termios.TIOCSWINSZ,struct.pack("HHHH",20,110,0,0)); buf=[]
    p=subprocess.Popen([sys.executable,PU,"run","all"],env=dict(s.env(),TERM="xterm"),stdin=sl,stdout=sl,stderr=sl,start_new_session=True,preexec_fn=lambda: fcntl.ioctl(0,termios.TIOCSCTTY,0))
    def lees():
        while True:
            try: x=os.read(ms,65536)
            except OSError: return
            if not x: return
            buf.append(x)
    th=threading.Thread(target=lees,daemon=True); th.start(); wacht(s,"101")
    for _ in range(200):        # the live screen has to be open before the key means anything
        if b"\033[?25l" in b"".join(buf): break
        time.sleep(.05)
    time.sleep(.7); os.write(ms,b"\x03")
    try: p.wait(5)
    except subprocess.TimeoutExpired: p.kill()
    time.sleep(.3); s.rc=p.returncode; s.out=b"".join(buf).decode(errors="replace"); open_=not fixpoint(s); os.close(sl)
    s.t("ctrl+c key in the live screen: screen closed, cursor back",s.rc==130 and open_ and "gaat gewoon door" in s.out and s.out.count("\033[?25h")==1)
    s.pu("watch","--plain"); s.t("after the key: run finished",s.r(101)=="ok" and s.rc==0)
    s=Cl("sshweg"); s.g(101,"a",state=slow)
    p=subprocess.Popen([sys.executable,PU,"run","all"],env=s.env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); wacht(s,"101"); p.kill(); p.wait()
    s.pu("watch","--plain"); s.t("screen gone: run goes on, watch picks it up",s.r(101)=="ok" and s.st["done"] and s.rc==0 and vrij(s))
    s=Cl("forceer"); s.g(101,"a",state={"up":["a","b","c","d","e","f"],"slow":.5}); s.g(102,"b"); s.pu("stop","--force"); s.t("stop --force without a run",s.rc==0 and "geen run" in s.out)
    p=subprocess.Popen([sys.executable,PU,"run","all","--parallel","1"],env=s.env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); wacht(s,"101","updaten"); t0=time.time(); w=json.load(open(s.d+"/pve/pve-update.lock/owner"))["pid"]
    s.pu("stop","--force"); weg=time.time()-t0<4 and subprocess.run(["ps","-p",str(w)],capture_output=True).returncode!=0; uit=p.communicate(timeout=20)[0]
    s.t("stop --force: gone at once",weg); s.t("stop --force: open screen shows the report","VOORTIJDIG" in uit and "Fout:" not in uit or print(uit)); s.t("stop --force: lock free, report is right",s.rc==0 and vrij(s) and "101 a: updaten" in s.out and s.r(101)=="failed" and "losgelaten" in s.j["101"]["msg"] and s.r(102)=="skipped" and s.st["done"])
    for _ in range(100):
        if not json.load(open(s.d+"/guests/101/state.json"))["up"]: break
        time.sleep(.1)
    s.t("the update in the machine simply finished",json.load(open(s.d+"/guests/101/state.json"))["up"]==[] and json.load(open(s.d+"/guests/102/state.json"))["up"]!=[]); time.sleep(1.5); s.pu("run","all"); s.t("after that a new run is possible",s.r(101)=="uptodate" and s.r(102)=="ok" and s.rc==0)
    s.pu("stop","--hard"); s.t("stop with an unknown option",s.rc==2)
    os.makedirs(s.d+"/pve/pve-update.lock"); json.dump({"node":"pve1","pid":os.getpid(),"run":"rollback 101"},open(s.d+"/pve/pve-update.lock/owner","w")); s.pu("stop","--force"); s.t("rollback is not broken off",s.rc==2 and "rollback 101" in s.out and not fixpoint(s))
    s=Cl("oudelock"); s.g(101,"a"); os.makedirs(s.d+"/pve/pve-update.lock"); json.dump({"node":"pve1","pid":999999,"run":"oud"},open(s.d+"/pve/pve-update.lock/owner","w")); s.pu("run","101"); s.t("a lock left behind is cleaned up",s.rc==0)
def s_new():
    s=Cl("vreemd",foreign=["pbs:backup/ct/101/x"],noconf=["pbs:backup/ct/102/x"]); s.g(101,"a"); s.g(102,"b"); s.g(103,"c")
    s.pu("rollback","101","--from-backup"); s.t("backup of another cluster is refused",s.rc==1 and not s.calls("restore") and not s.calls("shutdown"))
    s.pu("rollback","102","--from-backup"); s.t("origin of the backup unknown: restore nothing",s.rc==1 and "niet na te gaan" in s.out and not s.calls("restore"))
    s.pu("run","all","--with-backup"); s.t("foreign backup does not count as a fresh backup",s.r(101)=="skipped" and s.r(103)=="ok")
    s=Cl("dichteopslag"); s.g(101,"a",backup=None); s.c["storages"]["pve1"][0]["active"]=0; s.save(); s.pu("run","101","--with-backup"); s.t("backup storage unreachable: said so, not 'no backup'",s.r(101)=="skipped" and "niet te lezen" in s.j["101"]["msg"])
    s=Cl("eind"); s.g(101,"a"); s.pu("run","101","--until","25:00"); s.t("nonsense end time",s.rc==2)
    s.pu("run","101","--until",time.strftime("%H:%M",time.localtime(time.time()+7200))); s.t("end time later: simply go ahead",s.r(101)=="ok" and s.rc==0)
    s.pu("report","--json"); s.t("report --json",s.rc==0 and json.loads(s.out)["jobs"][0]["key"]=="101")
    plan=lambda *a,**k: subprocess.run([sys.executable,PU,*a],env=dict(s.env(),INVOCATION_ID="1",**k),stdin=subprocess.DEVNULL,capture_output=True,text=True)
    z=plan("run","101","999"); s.out=z.stdout+z.stderr; s.rc=z.returncode; s.t("schedule with a vanished machine: the rest goes on",z.returncode==0 and "Let op: '999'" in s.out)
    z=plan("run","999"); s.t("schedule without machines: error",z.returncode==2 and "geen van de machines" in z.stderr)
    os.makedirs(s.d+"/pve/pve-update.lock"); w=subprocess.Popen([sys.executable,"-c","import time;time.sleep(4)","nightshift"]); json.dump({"node":"pve1","pid":w.pid,"run":"x"},open(s.d+"/pve/pve-update.lock/owner","w"))
    z=plan("run","101",PVU_QUEUE="0"); s.t("schedule during a run: give up after the waiting time",z.returncode==2 and "loopt al een run" in z.stderr)
    z=plan("run","101"); w.wait(); s.out=z.stdout+z.stderr; s.t("schedule waits for the active run",z.returncode==0)
    s.c["nodes"]["pve3"]["online"]=0; s.members(); s.c["nodes"]["pve3"]["ip"]="10.9.9.1"; s.save(); os.makedirs(s.d+"/pve/pve-update.lock"); json.dump({"node":"pve3","pid":1,"run":"weg"},open(s.d+"/pve/pve-update.lock/owner","w"))
    s.pu("run","101"); s.t("lock of a failed node: explanation",s.rc==2 and "stop --force" in s.out); s.pu("stop","--force"); s.t("and can be released",s.rc==0 and vrij(s))
    s=Cl("teruggedraaid",osid={"301":"mswindows"}); s.g(301,"win","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1"]],"undo":1}}); s.pu("run","301","--reboot"); s.t("Windows undoes an update: reported, no restart loop",s.r(301)=="unhealthy" and open(s.d+"/guests/301/bootid").read()=="1" and s.j["301"]["updated"]==0)
    s=Cl("watstaater",osid={"301":"mswindows","302":"mswindows"}); w=lambda i,n,**k: s.g(i,n,"pve2","vm",ostype="win11",state={"win":{"rounds":[["KB5000001"]],"lines":1,**k}}); w(301,"terug",undo=1); w(302,"goed"); s.pu("run","301","302","--reboot")
    P=lambda i: json.load(open(f"{s.d}/log/{s.st['run']}/packs/{i}.json")); s.out+=str([P(301),P(302)]); L=lambda i,k: [x[2] for x in P(i)[k]]
    s.t("an update that Windows undid is still waiting, not installed",L(301,"done")==[] and L(301,"ready")==["KB5000001"]); s.t("one that stayed is installed",L(302,"done")==["KB5000001"] and L(302,"ready")==[])
    s=Cl("nogeenherstart",osid={"301":"mswindows"}); s.g(301,"win","pve2","vm",ostype="win11",state={"win":{"rounds":[["KB1"]],"altijd":1}}); s.pu("run","301","--reboot"); s.t("Windows still wants a restart after the restart: that is said",s.r(301)=="ok" and s.j["301"]["reboot"] and open(s.d+"/guests/301/bootid").read()=="1")
    s=Cl("naamloos"); s.g(101,"dns01"); s.g(102,"dns02"); sys.modules.pop("x",None)
    l=importlib.machinery.SourceFileLoader("pu52",PU); sp=importlib.util.spec_from_loader("pu52",l); m=importlib.util.module_from_spec(sp); l.exec_module(m)
    ex='# c\nparallel = 3 # x\nnotify = "ntfy:https://a/#b"\nextras = ["docker",\n "snap"] # y\nsnapshot = true\npause = \'\'\n[ssh]\n"120" = "root@10.0.0.5"\n[checkmk]\nlower = true\n[checkmk.names]\n"101" = "a.b"\n'
    import tomllib,builtins; echt=tomllib.loads(ex); imp=builtins.__import__
    def zonder(n,*a,**k):
        if n=="tomllib": raise ImportError(n)
        return imp(n,*a,**k)
    code=PU52=open(PU).read(); fn=code[code.index("def toml(text):"):code.index("def load_config(")]; ns={"re":re,"json":json,"__builtins__":{**vars(builtins),"__import__":zonder}}; exec(fn,ns)
    def fout(x):
        try: ns["toml"](x)
        except ValueError: return True
    s.rc=0; s.out=str(ns["toml"](ex)); s.t("read settings without tomllib (Proxmox VE 7)",ns["toml"](ex)==echt and all(fout(x) for x in("a","a = ","a = b","[a","a = 1 2")))
    s.t("control characters from a guest are taken out",m.Result(1,"","x\x1b[2Jy\n").error=="x[2Jy")
    s.t("backup of the same machine recognised by its MAC address",m.parse_conf("net0: x,hwaddr=BC:24:11:00:00:01\n")[0]["net0"].endswith("01"))
def s_software():
    s=Cl("software",osid={"301":"mswindows"}); G=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json")); conf=lambda x: open(s.d+"/pve/nightshift.toml","w").write(x)
    s.g(101,"a",state={"up":[],"pkgs":["zabbix-agent","telnet"],"manual":["zabbix-agent","telnet"],"repo":["htop"]}); s.g(102,"b",state={"up":["x","mariadb-server"],"pkgs":["zabbix-agent","mariadb-server"],"manual":["zabbix-agent","mariadb-server"],"repo":["htop"]}); s.g(103,"c",state={"up":["y"],"repo":["htop"]}); s.g(301,"w","pve2","vm",ostype="win11",state={"win":{"apps":["Zabbix Agent (64-bit)","Notitie 1.2.3"]}})
    z=Cl("tegenstrijdig"); P={"up":[],"pkgs":["zabbix-agent"],"manual":["zabbix-agent"],"repo":["zabbix-agent"]}; z.g(101,"a",state=dict(P)); z.g(102,"b",state=dict(P)); H=lambda i: json.load(open(f"{z.d}/guests/{i}/state.json"))["pkgs"]; W=[]
    for x in('remove = ["zabbix*"]\nensure_install = true\n[machines.102]\nensure = ["zabbix-agent"]\n','ensure = ["zabbix-agent"]\nensure_install = true\n[machines.102]\nremove = ["zabbix"]\n'):
        open(z.d+"/pve/nightshift.toml","w").write(x)
        for _ in(1,2): z.pu("run","all"); W.append((H(101),H(102))); time.sleep(1)
    z.out=str(W); z.t("a setting of the machine itself wins from the general list, every time",W==[([],["zabbix-agent"])]*2+[(["zabbix-agent"],[])]*2)
    s.pu("software"); s.t("software: no list yet",s.rc==0 and "check all" in s.out); s.pu("remove","zabbix-agent","all"); s.t("no software list yet: nothing done",s.rc==2 and "eerst een controle" in s.out)
    s.pu("check","all"); s.pu("software","zabb"); s.t("software: Linux and Windows under one name",re.search(r"zabbix-agent +3  a, b, w",s.out)); s.pu("software"); s.t("software: whole list, without the system",("telnet" in s.out and "notitie" in s.out and "bash" not in s.out))
    s.pu("remove","zabix-agent","all"); s.t("typo: did you mean",s.rc==2 and "zabbix-agent" in s.out); s.pu("remove","openssh-server","all"); s.t("protected or unknown: refused",s.rc==2); s.pu("run","all","--remove","openssh-server"); s.t("removing SSH is not possible",s.rc==2 and "beschermd" in s.out); time.sleep(1)
    s.pu("remove","zabbix-agent","all"); s.t("remove: gone everywhere",[s.r(i) for i in(101,102,103,301)]==["ok","ok","uptodate","ok"] and G(101)["pkgs"]==["telnet"] and G(301)["win"]["apps"]==["Notitie 1.2.3"] and G(102)["up"]==["x","mariadb-server"]); time.sleep(1)
    conf('hold = ["mariadb*"]\nensure = ["htop"]\nensure_install = true\nremove = ["telnet"]\n[machines.103]\nensure = []\nbefore = "echo $PVU_NUMMER $PVU_NAAM >>$PVU_ROOT/voor"\n[machines.102]\nsecurity_only = false\n'); s.pu("config"); s.t("settings with exceptions",s.rc==0 and "[machines.103]" in s.out)
    s.pu("run","all"); s.t("rules from the settings",G(101)["pkgs"]==["htop"] and G(102)["up"]==["mariadb-server"] and "htop" in G(102)["pkgs"] and not G(103).get("pkgs") and G(103)["up"]==[] and any("vastgezet" in w for w in s.j["102"]["warnings"]) and open(s.d+"/guests/103/voor").read()=="103 c\n" and G(301)["packed"]["hold"]==["mariadb"] and not any("htop" in w for w in s.j["301"]["warnings"])); time.sleep(1)
    for x,y in (('remove = ["*"]\n',"geen naam"),('remove = ["postgresql-16"]\n',"beschermd"),('hold = ["a b"]\n',"geen naam"),('remove = ["htop"]\nensure = ["htop"]\n',"tegelijk"),('[machines.103]\nparallel = 3\n',"niet per machine"),('[machines.web]\nautoremove = false\n',"nummer van een machine"),('test_days = 90\n',"tussen 0 en 60")):
        conf(x); s.pu("config"); s.t("wrong setting refused: "+x.split("\n")[0],s.rc==2 and y in s.out)
    s=Cl("schakel"); s.g(101,"a",state={"up":["x"],"auto":["oud"]}); s.g(102,"b",state={"half":["foo"],"up":["y"]}); G=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))
    s.pu("run","all","--off","autoremove,fix-packages"); s.t("--off: only report",G(101)["auto"]==["oud"] and G(102)["up"]==["y"] and s.r(102)=="failed" and any("ongebruikte" in w for w in s.j["101"]["warnings"])); s.pu("run","all","--off","onzin"); s.t("unknown switch",s.rc==2 and "onzin" in s.out); time.sleep(1)
    s.pu("run","101","--on","fstrim"); s.t("nothing updated: no fstrim",not s.calls("pct fstrim")); s=Cl("trim"); s.g(101,"a",state={"up":["x"]}); s.pu("run","101","--on","fstrim"); s.t("container: host gives space back",s.r(101)=="ok" and s.calls("pct fstrim 101"))
    s=Cl("veilig"); s.g(101,"a",state={"up":["x","openssl"],"sec":["openssl"]}); s.pu("check","all"); s.t("check counts security",s.j["101"]["sec"]==1 and "1 beveiliging" in s.out); time.sleep(1)
    s.pu("run","all","host","--security-only"); s.t("security only: hosts stay as they are",json.load(open(s.d+"/guests/101/state.json"))["up"]==["x"] and s.r("host:pve1")=="skipped" and s.r(101)=="ok" and "alleen beveiliging" in s.out)
    s=Cl("oud",osid={"301":"mswindows"}); s.g(101,"a"); open(s.d+"/guests/101/etc/os-release","w").write('ID=debian\nPRETTY_NAME="Debian GNU/Linux 10 (buster)"\nVERSION_CODENAME=buster\n'); s.g(301,"w","pve2","vm",ostype="win11",state={"win":{"ver":"9600"}}); open(s.d+"/hosts/pve1/etc/os-release","w").write("ID=debian\nVERSION_CODENAME=bookworm\n")
    s.pu("check","all","host"); s.t("old systems reported, Windows and Proxmox 8 too",all(any("krijgt geen" in w for w in s.j[k]["warnings"]) for k in("101","301","host:pve1")) and not any("krijgt" in w for w in s.j["host:pve2"]["warnings"]) and "juni 2024" in s.out+str(s.j))
def s_group():
    s=Cl("testgroep"); s.g(101,"proef",tags="canary"); s.g(102,"b"); s.g(103,"c"); F=s.d+"/log/testgroep.json"; open(s.d+"/pve/nightshift.toml","w").write("test_days = 3\n"); W=lambda: json.load(open(F))["linux"]; up=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]
    def terug(d,**k): x=json.load(open(F)); x["linux"]["start"]-=d*86400; x["linux"].update(k); json.dump(x,open(F,"w"))
    s.pu("run","102","103","--not","102"); s.t("named by hand: never waits",s.r(103)=="ok"); time.sleep(1)
    os.environ.update(PVU_GROUP="1",PVU_BY="link!anna"); s.pu("run","102","103"); [os.environ.pop(k) for k in("PVU_GROUP","PVU_BY")]; s.t("a list from the central overview is a group: waits",s.r(102)=="skipped" and "wacht op de testgroep" in s.j["102"]["msg"] and up(102)==["a","b"]); time.sleep(1)
    s.pu("run","lxc"); s.t("test group first, the rest waits",s.r(101)=="ok" and s.r(102)=="skipped" and "wacht op de testgroep tot" in s.j["102"]["msg"] and up(102)==["a","b"] and s.rc==0); time.sleep(1)
    s.pu("run","lxc","--security-only"); s.t("security does not wait",s.r(102)!="skipped"); time.sleep(1); terug(1); s.pu("run","lxc"); s.t("after a day still",s.r(102)=="skipped"); time.sleep(1)
    terug(2); s.pu("run","lxc"); s.t("after three days the rest comes along",s.r(102)=="ok" and up(102)==[] and W().get("open")); time.sleep(1); b=W()["start"]; s.pu("run","lxc"); s.t("the same day it can be done again",s.r(102)=="uptodate" and W()["start"]==b); time.sleep(1)
    x=json.load(open(F)); x["linux"]["open"]-=86400; json.dump(x,open(F,"w")); s.pu("run","lxc"); s.t("after that a new round begins",s.r(102)=="skipped" and W()["start"]>b and not W().get("open")); time.sleep(1)
    z=json.load(open(s.d+"/guests/101/state.json")); z.update(up=["q"],upfail=9); json.dump(z,open(s.d+"/guests/101/state.json","w")); terug(5); s.pu("run","lxc"); s.t("test group went wrong: the rest stays put",s.r(101)=="failed" and s.r(102)=="skipped" and W()["bad"]==["proef"])
def s_settings():
    s=Cl("nieuwer"); s.g(101,"a"); s.g(102,"b"); open(s.d+"/pve/nightshift.toml","w").write("frobnicate = 3\n\n[machines.102]\nquarantine = true\n"); s.pu("run","all")
    s.t("written by a newer version: the rest goes on, that machine is left alone, and both are named",s.rc!=2 and s.r(101)=="ok" and s.r(102)=="skipped" and "quarantine" in s.j["102"]["msg"] and "frobnicate, machines.102.quarantine" in s.out)
    s.pu("config"); s.t("and with nightshift config",s.rc==0 and "frobnicate" in s.out); s.pu("check","all"); s.t("looking at it is fine",s.r(102)=="ok")
    # Every setting in the file has to be noticeable: with and without it, no options on the command line
    import http.server,threading
    def C(naam,toml="",**kw): s=Cl("instel-"+naam,**kw); open(s.d+"/pve/nightshift.toml","w").write(toml); return s
    G=lambda s,i: json.load(open(f"{s.d}/guests/{i}/state.json")); arg=lambda s,i=101: " ".join(l.strip()+" " for l in s.calls(f" {i} ") if " start " in l and "role=" in l)
    def zo(s,naam): return lambda x,c: s.t(naam+": "+x,c)
    def schakel():
        ALLE=dict(fix_packages="pkgs",fix_conflicts="conflict",fix_windows="wu",make_room="room",fix_enterprise="ent",fix_keys="keys",fix_dead_repos="dead"); AAN=dict(security_only="sec",restart_services="svc",fstrim="trim",docker_prune="prune",remove_leftovers="old")
        s=C("standaard"); s.g(101,"a"); s.pu("run","101"); a=arg(s); s.t("default: solve everything, extras off"," off= " in a and "autoremove=1" in a and "eula=0" in a and "source=microsoft" in a and "maxrem=10" in a and not any(v+"=1" in a for v in AAN.values()))
        def los(k):
            s=C(k,f"{k} = {'false' if k in ALLE else 'true'}\n[machines.102]\n{k} = {'true' if k in ALLE else 'false'}\n"); s.g(101,"a"); s.g(102,"b"); s.pu("run","all"); a,b=arg(s),arg(s,102)
            s.t("reaches the machine, and differs per machine",f" off={ALLE[k]} " in a and " off= " in b if k in ALLE else f" {AAN[k]}=1" in a and f" {AAN[k]}=1" not in b)
        with ThreadPoolExecutor(4) as e: list(e.map(los,[*ALLE,*AAN]))
        s=C("rest",'autoremove = false\nmax_removals = 4\nwindows_accept_eula = true\nwindows_source = "wsus"\nextras = ["docker", "snap"]\n'); s.g(101,"a"); s.pu("run","101"); a=arg(s); s.t("autoremove, max_removals, eula, source and extras",all(x in a for x in("autoremove=0","maxrem=4","eula=1","source=wsus","extras=docker,snap")))
    def backup():
        for hoe,toml,tag,args in(("instelling","backup_first = true\n","",()),("optie","","",("--backup",)),("tag","","backup-first",())):
            s=C("bk-"+hoe,toml); s.g(101,"a",tags=tag,state={"up":["a"]}); s.g(102,"bij",tags=tag,state={"up":[]}); s.pu("check","all",*args); t0=not s.calls("vzdump"); s.pu("run","all",*args); s.t("a backup first: "+hoe,t0 and len(s.calls("pve1 vzdump 101"))==1 and s.calls("--remove 0") and not s.calls("vzdump 102") and s.r(101)=="ok" and not G(s,101)["up"] and not s.calls("pct snapshot") and time.time()-s.j["101"]["backup"]<60)
        s=C("bk-mis","backup_first = true\n"); s.c["dumpfail"]=1; s.save(); s.g(101,"a",state={"up":["a"]}); s.pu("run","101"); s.t("backup fails: do not update",s.r(101)=="failed" and G(s,101)["up"]==["a"])
        s=C("bk-samen","backup_first = true\nsnapshot = true\n",nosnap=[102]); [s.g(i,x,state={"up":["a"]}) for i,x in((101,"a"),(102,"b"))]; s.pu("run","all"); s.t("backup and snapshot together, without a snapshot no second backup",len(s.calls("pve1 vzdump"))==2 and s.calls("pct snapshot 101") and [s.r(i) for i in(101,102)]==["ok","ok"])
        for hoe,x,n in(("--backup",("--backup",),0),("--backup-always",("--backup-always",),1)):
            s=C("bk-niets"+str(n)); s.g(101,"a",state={"up":[]},backup=None); s.pu("run","101",*x); s.t(f"nothing to update, {hoe}: {n} backup",s.r(101)=="uptodate" and len(s.calls("pve1 vzdump 101 "))==n)
        s=C("bk-vers"); s.g(101,"a",state={"up":["a"]},backup=None); s.pu("run","101","--backup","--with-backup"); s.t("new backup counts as a fresh backup",s.r(101)=="ok" and s.calls("vzdump 101"))
    def vangnet():
        s=C("snapshot","snapshot = true\n"); s.g(101,"a"); s.pu("run","101"); s.t("snapshot",s.calls("pct snapshot 101") and s.r(101)=="ok"); s=C("geensnapshot"); s.g(101,"a"); s.pu("run","101"); s.t("snapshot off",not s.calls("pct snapshot"))
        for w,ok in(("backup",lambda s:s.calls("vzdump 101") and s.r(101)=="ok"),("skip",lambda s:not s.calls("vzdump") and s.r(101)=="skipped" and G(s,101)["up"]),("continue",lambda s:not s.calls("vzdump") and s.r(101)=="ok" and any("zonder vangnet" in x for x in s.j["101"]["warnings"]))):
            s=C("net-"+w,f'snapshot = true\nno_safety_net = "{w}"\n',nosnap=[101]); s.g(101,"a",backup=48); s.pu("run","101"); s.t("no_safety_net",ok(s))
        s=C("maxage",'snapshot = true\nno_safety_net = "skip"\nbackup_max_age = "72h"\n',nosnap=[101]); s.g(101,"a",backup=48); s.pu("run","101"); s.t("backup_max_age: 48 hours is fresh now",s.r(101)=="ok")
        s=C("opslag",'snapshot = true\nbackup_storage = "klein"\n',nosnap=[101]); s.g(101,"a",backup=None); s.c["storages"]["pve1"].append({"storage":"klein","type":"dir","active":1,"content":"backup","avail":5e10}); s.save(); s.pu("run","101"); s.t("backup_storage",s.calls("--storage klein") and s.r(101)=="ok")
        s=C("terug","auto_rollback = true\n"); s.g(101,"a",state={"up":["a"],"breaksvc":1}); s.pu("run","101"); s.t("auto_rollback",s.r(101)=="rolledback" and s.calls("rollback 101"))
    def bewaren():
        for w,weg in(("1h",True),("3650d",False)):
            s=C("bewaar-"+w,f'snapshot_keep = "{w}"\nlog_keep = "{w}"\n'); oud="pveupd-"+time.strftime("%Y%m%d-%H%M%S",time.localtime(NOW-5*86400)); s.g(101,"a",extra=f"\n[{oud}]\nsnaptime: {int(NOW-5*86400)}\n"); L=s.d+"/log/20260101-000000-1"; os.makedirs(L); os.utime(L,(NOW-5*86400,)*2)
            s.pu("run","101"); s.t("snapshot_keep and log_keep",bool(s.calls(f"delsnapshot 101 {oud}"))==weg and os.path.exists(L)!=weg)
    def tempo():
        def top(s,m):
            j=[(x["start"],x["end"]) for x in s.j.values() if x["start"]]; return max(sum(b<=a<e for b,e in j) for a,_ in j)
        for k,m in(("parallel","run"),("parallel_check","check")):
            for n in(1,3):
                s=C(f"{k}{n}",f"{k} = {n}\n"); [s.g(100+i,f"m{chr(97+i)*3}",state={"up":["a"],"slow":.3}) for i in range(1,5)]; s.pu(m,"all"); s.t(f"{m}: at most {n} at once",top(s,m)<=n and (n==1 or top(s,m)>1))
        for n,dan in((1,"skipped"),(9,"ok")):
            s=C(f"fouten{n}",f"max_failures = {n}\nparallel = 1\n"); s.g(101,"aaa",state={"up":["a"],"upfail":9},tags="canary"); s.g(102,"bbb"); s.pu("run","all"); s.t("max_failures",s.r(101)=="failed" and (n==9 or s.r(102)==dan))
        s=C("tijd",'timeout = "2s"\n'); s.g(101,"a",state={"up":list("abcdefgh"),"slow":1.5}); s.pu("run","101"); s.t("timeout",s.r(101)=="failed" and "duurt langer dan 2s" in s.j["101"]["msg"])
        s=C("slot",'lock_wait = "1s"\n'); s.g(101,"a",extra="lock: backup\n"); b=time.time(); s.pu("run","101"); s.t("lock_wait",s.r(101)=="skipped" and "vergrendeld" in s.j["101"]["msg"] and time.time()-b<40)
    def herstart():
        for w in("never","if-needed"):
            s=C("reboot-"+w,f'reboot = "{w}"\n'); s.g(101,"a",state={"up":["a"]}); os.makedirs(s.d+"/guests/101/var/run"); open(s.d+"/guests/101/var/run/reboot-required","w").close(); s.pu("run","101"); s.t("reboot",bool(G(s,101).get("reboots"))==(w!="never"))
        for w in("true","false"):
            s=C("uit-"+w,f"start_stopped = {w}\n"); s.g(101,"x",status="stopped"); s.pu("run","101"); s.t("start_stopped",(s.r(101)=="ok")==(w=="true") and open(s.d+"/status/101").read()=="stopped")
        s=C("hosts","security_only = true\n"); s.g(101,"a"); s.pu("run","all","host"); s.t("security_only: hosts stay as they are",s.r("host:pve1")=="skipped" and s.r(101)!="skipped")
    def melding():
        kreeg=[]
        class W(http.server.BaseHTTPRequestHandler):
            def log_message(s,*a): pass
            def do_POST(s): kreeg.append((s.path,s.headers.get("Title"),s.rfile.read(int(s.headers["Content-Length"])))); s.send_response(200); s.send_header("Content-Length","0"); s.end_headers()
        w=http.server.ThreadingHTTPServer(("127.0.0.1",0),W); threading.Thread(target=w.serve_forever,daemon=True).start(); u=f"http://127.0.0.1:{w.server_port}/"
        def een(x):
            wh,soort,mode,fout,moet=x; n=f"{wh}-{soort}-{mode}-{fout}"; s=C("meld-"+n,f'notify = "{soort}:{u}{n}"\nnotify_when = "{wh}"\n'); s.g(101,"a",state={"up":["a"],**({"upfail":9} if fout else {})}); s.pu(mode,"101"); [time.sleep(.1) for _ in range(80 if moet else 10) if not any(k[0]=="/"+n for k in kreeg)]; K=[k for k in kreeg if k[0]=="/"+n]; s.t("notify and notify_when",len(K)==moet and (not K or (soort=="webhook" and json.loads(K[0][2])["jobs"] or soort=="ntfy" and "Nightshift" in K[0][1])))
        with ThreadPoolExecutor(3) as e: list(e.map(een,[("run","ntfy","run",0,1),("run","ntfy","check",0,0),("problems","webhook","run",0,0),("problems","webhook","run",1,1),("problems","ntfy","check",0,0),("all","webhook","check",0,1),("all","ntfy","run",0,1)]))
    with ThreadPoolExecutor(3) as e: list(e.map(wrap,[schakel,vangnet,backup,bewaren,tempo,herstart,melding]))
def s_value():
    """One value for the test group, and 3 or 5% failures."""
    import importlib.machinery,importlib.util,types
    s=Cl("waarde"); C=s.d+"/pve/nightshift.toml"; ld=importlib.machinery.SourceFileLoader("ns_waarde",PU); spec=importlib.util.spec_from_loader("ns_waarde",ld); oud=dict(os.environ); os.environ.update(s.env()); M=importlib.util.module_from_spec(spec)
    try: ld.exec_module(M)
    finally: os.environ.clear(); os.environ.update(oud)
    grens=lambda n,mf=3,exact=False: M.Worker.too_many(types.SimpleNamespace(cfg={"max_failures":mf,"max_exact":exact},jobs=[0]*n))
    s.t("3, or 5% if that is more",[grens(n) for n in(1,20,60,79,80,109,400)]==[3,3,3,3,4,5,20] and grens(100,8)==8); s.t("--max-failures counts exactly",grens(400,1,True)==1 and grens(400,3,True)==3)
    def lees(t): open(C,"w").write(t); c=M.load_config(); return c["test_days"],c["round"],M.Round(c).r["test_days"]
    s.t("2 by default, everywhere",lees("")==(2,{},2)); s.t("old value of the patch round now applies everywhere",lees("[round]\ntest_days = 5\nweek = 2\n")==(5,{"week":2},5))
    s.t("both set: the one from the settings",lees("test_days = 1\n[round]\ntest_days = 5\n")==(1,{},1)); s.t("zero stays zero",lees("test_days = 0\n")[0]==0 and lees("[round]\ntest_days = 0\n")[2]==0); s.t("patch round at most 14",lees("test_days = 30\n")==(30,{},14))
    open(C,"w").write("# van mij\nparallel = 3\n[round]\ntest_days = 5\nweek = 2\n"); s.pu("round","set","--to","11:00"); x=open(C).read(); s.t("moves when saved",s.rc==0 and "# van mij" in x and x.count("test_days")==1 and x.index("test_days = 5")<x.index("[round]") and "week = 2" in x)
    s.pu("round","set","--test-days","3"); x=open(C).read(); s.t("round set --test-days sets the same value",x.count("test_days")==1 and "test_days = 3" in x and x.index("test_days")<x.index("[round]")); s.pu("round","set","--test-days","99"); s.t("too large is refused",s.rc!=0 and "test_days = 3" in open(C).read())
    open(C,"w").write("test_days = 3\n"); s.g(101,"proef",tags="canary"); s.g(102,"b"); s.pu("run","lxc","--rest-now"); s.t("--rest-now: the rest comes along right away",s.r(101)=="ok" and s.r(102)=="ok")
    code=open(PU).read(); s.t("an older version recognises it as Nightshift", re.search(r'(?m)^VERSION = "([\d.]+)"$',code) and "\ndef cmd_install(argv):" in code and code.startswith("#!/usr/bin/env python3\n"))
def wrap(f):
    try: f()
    except Exception as e:
        import traceback; traceback.print_exc(); res.append(False)
with ThreadPoolExecutor(10) as ex: list(ex.map(wrap,[f for f in [s_all,s_select,s_host,s_fail,s_net,s_parallel,s_extra,s_win,s_afterboot,s_chain,s_scroll,s_layout,s_reboot,s_hang,s_pair,s_pairfirst,s_pairtell,s_options,s_command,s_quick,s_new,s_software,s_group,s_settings,s_retry,s_iso,s_domain,s_haos,s_value] if not sys.argv[1:] or f.__name__ in sys.argv[1:]]))
if not all(res):     # the computers of GitHub are thrown away: so show what PowerShell itself said, and the last log of that machine
    for f in sorted(glob.glob(T+"/*/guests/*/main.out")):
        d,i=f.split("/guests/")[0],f.split("/")[-2]
        for x in [f]+sorted(glob.glob(f"{d}/log/*/{i}.log"))[-1:]: print(f"--- {x[len(T)+1:]}\n"+open(x,errors="replace").read()[-1500:])
print(sum(res),"passed",len(res)-sum(res),"failed"); shutil.rmtree(T,ignore_errors=True) if all(res) else print("kept:",T); sys.exit(not all(res))
