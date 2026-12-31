# Restarting hosts one by one. Each group can run on its own; the whole course takes place in a simulated cluster.
import os; os.environ.setdefault("PVU_LANG","nl")
import json,os,sys,importlib.machinery,importlib.util
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/cluster_test.py").read(); exec(compile(c[:c.index("def s_extra():")],"cluster","exec")); sys.dont_write_bytecode=True
def cl(name,**kw):
    s=Cl(name,**kw); open(s.d+"/pve/storage.cfg","a").write("\nrbd: snel\n\tpool vm\n\tcontent images\n\nnfs: half\n\tserver x\n\tnodes pve1,pve2\n\ndir: oud\n\tpath /x\n\tshared 1\n"); return s
def g(s,id,name,node,kind="vm",op="snel",extra="",**k):
    s.g(id,name,node,kind,extra=extra,**k); p=f"{s.d}/pve/nodes/{node}/{'lxc' if kind=='lxc' else 'qemu-server'}/{id}.conf"; x=open(p).read().replace("local-lvm:",op+":"); open(p,"w").write(x+"memory: 1024\n")
def los(s):
    os.environ.update({k:v for k,v in s.env().items() if k[:4]=="PVU_" or k=="PATH"}); os.environ["PVU_POLL"]="0.02"
    l=importlib.machinery.SourceFileLoader("ns_"+s.n,PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_"+s.n,l)); l.exec_module(m); return m
def plan(s): return {os.path.basename(p)[:-5]:p.split("/")[-3] for p in glob.glob(s.d+"/pve/nodes/*/*/*.conf")}
st=lambda s,id: open(f"{s.d}/status/{id}").read()
def rol(s,names,*a,keer=4):
    s.st=None; s.j={}; s.rc=0; s.out=""; env=dict(s.env(),PVU_POLL="0.02"); m=los(s); os.makedirs(s.d+"/etc/systemd/system",exist_ok=True)
    m.roll_begin(names,*a)
    for n in range(keer):       # systemd starts it again after a restart of its own host
        p=subprocess.run([sys.executable,PU,"_hosts"],env=env,capture_output=True,text=True,timeout=60); s.out+=p.stdout+p.stderr; s.rc=p.returncode
        if p.returncode==0: break
    s.keer=n+1; s.r=json.load(open(s.d+"/log/hosts-herstart.json")); s.h={h["name"]:h for h in s.r["hosts"]}; s.b=open(s.d+"/reboots").read().splitlines() if os.path.exists(s.d+"/reboots") else []; return s
def klaar(s): return s.r["end"] and not os.path.exists(s.d+"/pve/nightshift.lock") and not os.path.exists(s.d+"/etc/systemd/system/nightshift-hosts.service") and not glob.glob(s.d+"/pve/*lock*/owner")
def h_good():
    s=cl("goed"); g(s,201,"web","pve2"); g(s,102,"dns","pve2","lxc"); g(s,203,"vast","pve2",op="local-lvm",extra="startup: order=2\n"); g(s,204,"vast2","pve2",op="local-lvm",extra="startup: order=1\n"); g(s,104,"uit","pve2","lxc",status="stopped"); g(s,301,"db","pve3"); g(s,101,"bak","pve1","lxc")
    voor=plan(s); rol(s,["pve1","pve2","pve3"])
    s.t("order, own host last",[x.split()[0] for x in s.b]==["pve2","pve3","pve1"])
    s.t("nothing was still running on any host",all("aan= " in x for x in s.b))
    s.t("everything is back where it was and running",plan(s)==voor and all(st(s,i)=="running" for i in(201,102,203,204,301,101)))
    s.t("what was off is left alone",st(s,104)=="stopped" and not [x for x in s.calls("104") if re.search(r"(qm|pct) migrate 104\b|create \S*/104/status/",x)])
    k=[x.split("status/")[0].split("/")[-2]+x.split("status/")[1][:4] for x in s.calls("pvesh create") if "/status/" in x and "ssh" not in x]; s.t("off and on in the order of Proxmox, only what is stuck",k==["203shut","204shut","204star","203star"])
    s.t("went on after its own restart",s.keer==2 and [h["st"] for h in s.r["hosts"]]==["done"]*3)
    s.t("tidied up properly",klaar(s)); m=los(s); s.t("finished is off the screen",m.show_roll() is None)
    s.t("checked afterwards",any(json.load(open(p))["mode"]=="check" for p in glob.glob(s.d+"/log/20*/state.json")))
def h_wrong():
    s=cl("verhuizen",migfout=[202]); g(s,201,"web","pve2"); g(s,202,"eng","pve2"); g(s,301,"db","pve3"); v=plan(s); rol(s,["pve2","pve3"])
    s.t("moving fails: not restarted, everything back, the rest not touched",not s.b and plan(s)==v and s.h["pve2"]["st"]=="bad" and "eng kan niet verhuizen" in s.h["pve2"]["msg"] and s.h["pve3"]["st"]=="skip" and not s.calls("migrate 301") and klaar(s))
    m=los(s); s.t("stays on the screen until someone has seen it",m.show_roll()["end"] and m.Doer().do_hoststop({},"x",[])=={} and m.show_roll() is None)
    s=cl("doof",doof=[203]); g(s,201,"web","pve2"); g(s,203,"vast","pve2",op="local-lvm"); g(s,202,"vast2","pve2",op="local-lvm"); v=plan(s); rol(s,["pve2"])
    s.t("does not shut down: not restarted, what was already off is on again",not s.b and plan(s)==v and all(st(s,i)=="running" for i in(201,202,203)) and "sluit zelf niet af" in s.h["pve2"]["msg"] and not s.calls("status/stop"))
def h_gone():
    s=cl("weg",wegblijven={"pve2":9999}); g(s,201,"web","pve2"); g(s,301,"db","pve3"); rol(s,["pve2","pve3"])
    s.t("does not come back: machines keep running, next host not",s.h["pve2"]["st"]=="bad" and s.h["pve3"]["st"]=="skip" and len(s.b)==1 and plan(s)["201"]!="pve2" and st(s,201)=="running" and klaar(s))
def h_service():
    s=cl("dienst",dienststuk={"pve2":["pveproxy"]}); g(s,201,"web","pve2"); rol(s,["pve2","pve3"]); s.t("service does not start: stops",s.h["pve2"]["msg"]=="dienst pveproxy draait niet. Staat nog op een andere host: web" and s.h["pve3"]["st"]=="skip" and len(s.b)==1)
    s=cl("koppig",koppig=["pve2"]); g(s,201,"web","pve2"); rol(s,["pve2"]); s.t("does not start again: asked twice, then stop",s.h["pve2"]["st"]=="bad" and len(s.b)==2)
def h_ceph():
    s=cl("ceph",ceph=1); open(s.d+"/pve/ceph.conf","w").close(); open(s.d+"/cephziek","w").write("2"); g(s,201,"web","pve2"); rol(s,["pve2","pve1"])
    s.t("Ceph: waits for recovery, noout only during the restart",[x.split()[2] for x in s.b]==["noout=1"]*2 and not os.path.exists(s.d+"/noout") and [h["st"] for h in s.r["hosts"]]==["done"]*2)
    s=cl("cephzelf",ceph=1); open(s.d+"/pve/ceph.conf","w").close(); open(s.d+"/noout","w").close(); rol(s,["pve2"]); s.t("noout set by someone else stays",os.path.exists(s.d+"/noout") and s.h["pve2"]["st"]=="done")
    # a pool that stops with one host less: only when someone chooses that
    H3=["pve1","pve2","pve3"]; info={"mon":{"mons":[{"name":n} for n in H3],"quorum":[0,1,2]},"tree":{"nodes":[{"type":"host","name":n,"children":[i]} for i,n in enumerate(H3)]},"pools":[{"pool_name":"vm","size":2,"min_size":2,"crush_rule":0}],"rules":[{"rule_id":0,"steps":[{"op":"take"},{"op":"chooseleaf_firstn","type":"host"},{"op":"emit"}]}]}
    s=cl("cephstil",ceph=1,cephinfo=info); open(s.d+"/pve/ceph.conf","w").close(); g(s,201,"web","pve2"); v=plan(s); os.makedirs(s.d+"/etc/systemd/system",exist_ok=True); s.pu("hosts","restart","pve2")
    s.t("Ceph would stop its storage: not started, with why, what helps and how to do it anyway",s.rc==2 and "Ceph zet vm stil" in s.out and "size 3 met min_size 2" in s.out and "hosts restart pve2 --ceph-stop" in s.out and not os.path.exists(s.d+"/log/hosts-herstart.json"))
    s.out=subprocess.run([sys.executable,PU,"hosts","restart","pve2"],env=dict(s.env(),PVU_LANG="en"),capture_output=True,text=True,timeout=60).stderr; s.t("in English too","pve2 cannot restart now: Ceph stops vm: too few copies are left. What helps: one more copy" in s.out)
    m=los(s); D=m.Doer(); inv=[{"kind":"host","name":"pve2"}]; e=""
    try: D.do_hostgo({"hosts":["pve2"],"vast":"uit","terug":True},"x",inv)
    except m.Deny as x: e=str(x)
    s.out=e; s.t("the page and the API: the same","Ceph zet vm stil" in e and m.read_roll() is None)
    info["pools"][0]["size"]=3; s.save(); m.roll_begin(["pve2","pve3"]); info["pools"][0]["size"]=2; s.save(); m.Roll().run(); s.r=m.read_roll(); s.out=str(s.r); s.t("became so in the meantime: not restarted, nothing moved",[h["st"] for h in s.r["hosts"]]==["bad","skip"] and "Ceph zet vm stil" in s.r["hosts"][0]["msg"] and plan(s)==v and not os.path.exists(s.d+"/reboots") and not s.calls("migrate"))
    os.remove(s.d+"/log/hosts-herstart.json"); rol(s,["pve2"],"uit",True,"x",True); s.t("chosen all the same: restarted",s.h["pve2"]["st"]=="done" and len(s.b)==1)
    # no answer is not the same as no Ceph
    m=los(s); N=m.Cluster(m.load_config()).local; real=N.run; N.run=lambda a,*x,**k: m.Result(255,"","weg") if "command -v ceph" in a[-1] else real(a,*x,**k); s.st=None; s.t("no answer is not the same as no Ceph","geen antwoord" in (m.ceph_state(N) or ""))
def h_stores():
    s=cl("opslagweg"); g(s,201,"web","pve2"); v=plan(s); m=los(s); os.makedirs(s.d+"/etc/systemd/system"); m.roll_begin(["pve2"]); real=m.Node.api
    def api(n,path,*a,**k):
        if path=="/nodes/pve2/storage" and m.read_roll()["hosts"][0]["st"]=="boot": raise m.Fail("geen antwoord binnen 120 seconden")
        return real(n,path,*a,**k)
    m.Node.api=api; m.Roll().run(); s.r=m.read_roll(); s.st=None; s.j={}; s.rc=0; s.out=str(s.r); s.t("storage cannot be read: not restarted, everything back",s.r["hosts"][0]["st"]=="bad" and "niet te lezen" in s.r["hosts"][0]["msg"] and not os.path.exists(s.d+"/reboots") and plan(s)==v)
def h_ha():
    s=cl("ha",ha=1); os.makedirs(s.d+"/pve/ha"); open(s.d+"/pve/ha/resources.cfg","w").write("vm: 201\n\tstate started\n"); g(s,201,"web","pve2"); v=plan(s); rol(s,["pve2"])
    s.t("HA: waits until the machine has really moved",s.h["pve2"]["st"]=="done" and "aan= " in s.b[0] and plan(s)==v)
# HA wants a machine on the host that restarts, and would put it straight back: its maintenance mode keeps it away
def pull(name,**kw):
    s=cl(name,ha=1,naarhuis={"201":"pve2"},**kw); os.makedirs(s.d+"/pve/ha"); open(s.d+"/pve/ha/resources.cfg","w").write("vm: 201\n\tstate started\n\tgroup thuis\n\nvm: 202\n\nvm: 203\n")
    open(s.d+"/pve/ha/groups.cfg","w").write("group: thuis\n\tnodes pve2:2,pve1:1,pve3:1\n"); g(s,201,"web","pve2"); g(s,202,"mee","pve2"); return s
cmd=lambda s: [x.split("node-maintenance ")[1].strip() for x in s.calls("node-maintenance") if " ssh " not in x]
def h_care():
    s=pull("onderhoud"); v=plan(s); rol(s,["pve2","pve1"]); s.out+=str((cmd(s),s.calls("migrate")))
    s.t("HA: in maintenance until the host was looked at, and everything is home again",[h["st"] for h in s.r["hosts"]]==["done"]*2 and all("aan= " in x for x in s.b) and plan(s)==v and cmd(s)==["enable pve2","disable pve2","enable pve1","disable pve1"])
    s.t("what HA would put back, HA moves; the rest we do",not s.calls("migrate 201") and s.calls("migrate 202") and not [h for h in s.r["hosts"] if h.get("care") or h.get("notes")])
def h_carestuck():
    s=pull("onderhoudvast"); g(s,203,"vast","pve2",op="local-lvm"); rol(s,["pve2"]); x=s.calls(); at=lambda w: next(i for i,y in enumerate(x) if w in y); s.t("stuck and in HA: off before the maintenance mode, or HA copies its disks",s.h["pve2"]["st"]=="done" and at("203/status/shutdown")<at("maintenance enable")<at("maintenance disable")<at("203/status/start"))
    s=pull("onderhoudoud",oudeha=1); s.c.pop("naarhuis"); s.save(); v=plan(s); rol(s,["pve2"]); s.t("an older Proxmox does not know it: as before",s.h["pve2"]["st"]=="done" and plan(s)==v and s.calls("migrate 201") and not s.h["pve2"].get("care"))
def h_carebad():
    s=pull("onderhoudfout",wegblijven={"pve2":9999}); rol(s,["pve2"]); s.out=str(s.h["pve2"]); s.t("the host does not come back: HA is told, ends it when it is back, and nobody has to do that",s.h["pve2"]["st"]=="bad" and cmd(s)[-1]=="disable pve2" and not s.h["pve2"]["care"] and los(s).in_care()=={"pve2"} and not los(s).in_care(True) and "in onderhoud" not in s.out)
    s=pull("onderhoudweg",migfout=[202]); v=plan(s); rol(s,["pve2"]); s.t("another machine cannot move: nothing changed",s.h["pve2"]["st"]=="bad" and plan(s)==v and not s.b and not s.h["pve2"].get("care"))
def h_carekept():
    # it came back, but it is not in order: HA may not put its machines on it again
    s=pull("onderhoudblijft",dienststuk={"pve2":["pveproxy"]}); rol(s,["pve2","pve3"]); m=los(s); h=s.h["pve2"]; s.out=str((h,cmd(s),plan(s)))
    s.t("the host is not in order after its restart: HA does not get it back, and it says so",h["st"]=="bad" and "pveproxy" in h["msg"] and m.in_care(True)=={"pve2"} and "disable pve2" not in cmd(s) and plan(s)["201"]!="pve2" and not os.path.exists(s.d+"/migr-201") and any("node-maintenance disable pve2" in x for x in h["notes"]))
    s.c.pop("dienststuk"); s.save(); rol(s,["pve2"]); s.out=str((s.h["pve2"],cmd(s))); s.t("repaired and restarted: then Nightshift ends its own maintenance",s.h["pve2"]["st"]=="done" and not m.in_care() and not s.h["pve2"]["care"])
    s=pull("onderhoudhier",dienststuk={"pve2":["pveproxy"]}); g(s,203,"vast","pve2",op="local-lvm"); rol(s,["pve2"]); s.out=str((s.h["pve2"],cmd(s))); s.t("one that can only run there has to go on again: then not",s.h["pve2"]["st"]=="bad" and st(s,203)=="running" and not los(s).in_care() and not s.h["pve2"]["care"])
def h_careagain():
    # not in order after its restart, and what happens to it after that
    s=pull("onderhoudweer",dienststuk={"pve2":["pveproxy"]}); rol(s,["pve2"]); m=los(s); g(s,203,"nieuw","pve2"); s.c["migfout"]=[203]; s.save(); rol(s,["pve2"]); s.out=str((s.h["pve2"],cmd(s)))
    s.t("once more, and it already stops before the restart: HA still does not get it back",s.h["pve2"]["st"]=="bad" and m.in_care(True)=={"pve2"} and "disable pve2" not in cmd(s) and st(s,203)=="running" and any("disable pve2" in x for x in s.h["pve2"]["notes"]))
def h_careother():
    # it was put right, and another host goes first
    s=pull("onderhoudander",dienststuk={"pve2":["pveproxy"]}); rol(s,["pve2"]); s.c.pop("dienststuk"); s.save(); m=los(s); rol(s,["pve1"]); x=json.load(open(s.d+"/pve/ha/manager_status")); x.setdefault("node_request",{})["pve2"]={"maintenance":1}; json.dump(x,open(s.d+"/pve/ha/manager_status","w")); rol(s,["pve2"]); s.out=str((s.h["pve2"],cmd(s)))
    s.t("another host first, and then this one: it is still known that the maintenance is ours",s.h["pve2"]["st"]=="done" and not m.in_care() and cmd(s)[-1]=="disable pve2")
def h_careover():
    # taking it off failed last time: it is still ours, not somebody else's
    s=cl("onderhoudover",ha=1); os.makedirs(s.d+"/pve/ha"); open(s.d+"/pve/ha/resources.cfg","w").write("vm: 201\n\tstate started\n"); g(s,201,"web","pve1"); m=los(s); json.dump({"node_status":{"pve2":"maintenance"},"node_request":{"pve2":{"maintenance":1}}},open(s.d+"/pve/ha/manager_status","w")); json.dump({"start":1,"end":2,"by":"x","hosts":[{"name":"pve2","self":False,"st":"done","n":0,"of":0,"care":True}]},open(s.d+"/log/hosts-herstart.json","w"))
    rol(s,["pve2"]); s.out=str((s.h["pve2"],cmd(s))); s.t("could not be taken off last time: now it is",s.h["pve2"]["st"]=="done" and not m.in_care())
def h_gap():
    # the real test measures how long a machine was away; one that never answered was not measured
    line=next(x for x in open(H+"/real_cluster.sh") if x.startswith("gap() {")); s=cl("gat"); d=s.d; got={}
    for n,at in {"good":[100,101,103,104,105],"never":[],"once":[100],"gone":[100,101,102],"late":[104,105]}.items(): open(f"{d}/seen{n}","w").write("".join(f"{x}.0\n" for x in at)); got[n]=int(subprocess.run(["bash","-c",f"from=100; to=130; [ $1 = good ] && to=106\n{line}\ngap $1","x",n],cwd=d,capture_output=True,text=True).stdout or -1)
    s.st=None; s.j={}; s.rc=0; s.out=str(got); s.t("the real test sees a machine that did not answer, or not any more",got["good"]==2 and all(got[n]>=25 for n in("never","once","gone","late")))
def h_plug():
    # a VM in HA that cannot move: Proxmox pulls the plug when the time is up, and Windows may be installing its updates while it goes off
    s=pull("stekker",traaguit={"203":900}); g(s,203,"vast","pve2",op="local-lvm"); rol(s,["pve2"]); s.out=str([x for x in s.calls("203/status")]); s.t("in HA and slow to go off: it gets the time",s.h["pve2"]["st"]=="done" and not os.path.exists(s.d+"/stroomeraf") and st(s,203)=="running")
def h_snaps():
    # Proxmox refuses to move a VM of which only a snapshot still has something local
    s=cl("snapcd"); g(s,201,"web","pve2"); g(s,202,"cd","pve2"); g(s,204,"mem","pve2"); g(s,102,"oud","pve2","lxc"); C=lambda id,sub="qemu-server": f"{s.d}/pve/nodes/pve2/{sub}/{id}.conf"
    open(C(202),"a").write("\n[voor]\nide2: local:iso/debian.iso,media=cdrom,size=600M\nscsi0: snel:vm-202-disk-0,size=8G\nsnaptime: 1\n"); open(C(204),"a").write("\n[voor]\nide2: none,media=cdrom\nide3: local-lvm:vm-204-cloudinit,media=cdrom\nscsi0: snel:vm-204-disk-0,size=8G\nvmstate: local-lvm:vm-204-state-voor\nsnaptime: 1\n")
    v=plan(s); m=los(s); x=next(x for x in m.host_plans(m.Cluster(m.load_config())) if x["name"]=="pve2"); rol(s,["pve2"]); s.out=str((x,s.h))
    s.t("a cd that only a snapshot has: said beforehand, and off for a while",[(y["id"],y["why"]) for y in x["stays"]]==[("202",m.LOCAL_SNAP)] and s.h["pve2"]["st"]=="done" and plan(s)==v and st(s,202)=="running" and not s.calls("migrate 202"))
def h_again():
    # emptied, and then it waits for Ceph: meanwhile somebody turns a machine on
    s=cl("weeraan"); g(s,201,"web","pve2"); g(s,202,"laat","pve2",status="stopped"); m=los(s); os.makedirs(s.d+"/etc/systemd/system"); m.roll_begin(["pve2"]); real=m.Roll.ready
    def ready(r,h):
        real(r,h)
        if h["st"]=="boot": open(f"{s.d}/status/202","w").write("running")
    m.Roll.ready=ready; m.Roll().run(); b=open(s.d+"/reboots").read(); s.st=None; s.j={}; s.rc=0; s.out=b+str(m.read_roll()); s.t("turned on while it waited: moved away as well, not taken down with the host","aan= " in b and st(s,202)=="running" and plan(s)["202"]=="pve2" and m.read_roll()["hosts"][0]["st"]=="done")
def h_careown():
    # somebody else has a host in maintenance: nothing goes there, and it stays on
    s=pull("onderhoudeigen"); m=los(s); json.dump({"node_status":{"pve1":"maintenance"}},open(s.d+"/pve/ha/manager_status","w")); rol(s,["pve2"]); went=[x for x in s.calls("migrate") if "migrate 202 pve1" in x]
    s.t("nothing goes to a host that somebody has in maintenance",s.h["pve2"]["st"]=="done" and not went and m.in_care()=={"pve1"})
    json.dump({"node_status":{"pve1":"maintenance","pve3":"online"},"node_request":{"pve3":{"maintenance":1}}},open(s.d+"/pve/ha/manager_status","w")); x=next(x for x in m.host_plans(m.Cluster(m.load_config())) if x["name"]=="pve2"); s.out=str(x); s.t("all others in maintenance: it says so",{y["why"] for y in x["stays"]}=={m.IN_CARE})
    rol(s,["pve1"]); s.t("the maintenance of somebody else stays on",s.h["pve1"]["st"]=="done" and "pve1" in m.in_care() and not [x for x in cmd(s) if x=="disable pve1"])
def h_rules():
    s=cl("regels",ha=1,mem={"pve1":[64,8],"pve2":[64,8],"pve3":[64,30]}); os.makedirs(s.d+"/pve/ha"); W=lambda f,x: open(f"{s.d}/pve/ha/{f}.cfg","w").write(x)
    for i,n in((201,"strikt"),(202,"wens"),(203,"thuis"),(204,"a"),(205,"b"),(206,"los")): g(s,i,n,"pve2")
    g(s,301,"c","pve1"); W("resources","".join(f"vm: {i}\n\tgroup {x}\n\n" if x else f"vm: {i}\n\n" for i,x in((201,"s"),(202,"w"),(203,"t"),(204,""),(205,""),(301,"")))); W("groups","group: s\n\tnodes pve2,pve3\n\trestricted 1\n\ngroup: w\n\tnodes pve3:2,pve2:1\n\ngroup: t\n\tnodes pve2\n\trestricted 1\n")
    m=los(s); s.st=None; s.j={}; s.rc=0
    def look(): x=m.host_plans(m.Cluster(m.load_config())); x=next(y for y in x if y["name"]=="pve2"); s.out=str(x); return {y["name"]:y["node"] for y in x["moves"]},{y["name"]:y["why"] for y in x["stays"]}
    a,b=look(); s.t("groups: strict only where it may, a wish first, and off for a while without a host",(a["strikt"],a["wens"],a["los"],b)==("pve3","pve3","pve1",{"thuis":m.HA_ONLY}))
    s.c["mem"]["pve3"]=[64,61]; s.save(); a,b=look(); s.t("no room there: a wish goes elsewhere, strict does not",a["wens"]=="pve1" and b["strikt"]==m.NO_ROOM); s.c["mem"]["pve3"]=[64,30]; s.save()
    os.remove(s.d+"/pve/ha/groups.cfg"); W("rules","resource-affinity: x\n\tresources vm:204,vm:301\n\taffinity negative\n\nresource-affinity: y\n\tresources vm:204,vm:205\n\taffinity positive\n\nnode-affinity: z\n\tresources vm:203\n\tnodes pve1\n\taffinity negative\n\tstrict 1\n"); a,b=look()
    s.t("rules: apart from the one on pve1, and together, and away from a host",(a["a"],a["b"],a["thuis"],b)==("pve3","pve3","pve3",{}))
    v=plan(s); rol(s,["pve2"]); to={int(x[1]):x[2] for y in s.calls("migrate") if "ssh" not in y and (x:=re.search(r"migrate (20\d) (pve[13])",y))}; s.out+=str(to); s.t("and the real restart does the same",s.h["pve2"]["st"]=="done" and "aan= " in s.b[0] and plan(s)==v and (to[204],to[205],to[203])==("pve3","pve3","pve3"))
    f=s.d+"/pve/nodes/pve2/qemu-server/205.conf"; x=open(f).read(); open(f,"w").write(x.replace("snel:","local-lvm:")); a,b=look(); s.t("one of two that stay together is stuck: both off for a while, each with its own reason",b=={"a":m.HA_WITH,"b":m.LOCAL_DISK})
    W("rules","resource-affinity: x\n\tresources vm:204,vm:301,vm:302\n\taffinity negative\n"); W("resources","vm: 204\n\nvm: 301\n\nvm: 302\n"); g(s,302,"d","pve3"); a,b=look(); s.t("nowhere apart: off for a while",b["a"]==m.HA_APART)
def h_choice():
    s=cl("blijf"); g(s,201,"web","pve2"); g(s,102,"dns","pve2","lxc"); rol(s,["pve2"],"uit",False); s.t("do not move back: stays where it is",plan(s)["201"]!="pve2" and plan(s)["102"]!="pve2" and st(s,201)==st(s,102)=="running" and s.h["pve2"]["st"]=="done")
    s=cl("skip",unitstuk={"pve3":["smartd.service"]}); g(s,201,"web","pve2"); g(s,203,"vast","pve2",op="local-lvm"); g(s,301,"db","pve3"); v=plan(s); rol(s,["pve2","pve3"],"skip"); s.t("skip a host with something stuck, the next one goes",s.h["pve2"]["st"]=="skip" and s.h["pve3"]["st"]=="done" and plan(s)==v and not s.calls("migrate 201") and "smartd.service" in s.h["pve3"]["notes"][0])
    s=cl("stop"); m=los(s); os.makedirs(s.d+"/etc/systemd/system"); m.roll_begin(["pve2","pve3"]); m.ROLL.with_suffix(".stop").touch(); s.st=None
    def deny(f):
        try: f(); return ""
        except (m.Usage,m.Fail,m.Deny) as e: return str(e)
    s.t("cannot start twice","al herstart" in deny(lambda: m.roll_begin(["pve2"]))); u=open(s.d+"/etc/systemd/system/nightshift-hosts.service").read(); s.t("service goes on after a restart","WantedBy=multi-user.target" in u and " _hosts" in u and any("enable --quiet nightshift-hosts" in x for x in s.calls("systemctl")))
    L=s.d+"/pve/pve-update.lock/owner"; stop=m.roll_stopped; m.roll_stopped=lambda: (open(L,"w").write('{"node":"pve2","pid":1,"run":"20260101-010101"}'),stop())[1]       # somebody released the lock and began a run in the meantime
    bad=m.Roll().run(); m.roll_stopped=stop; d=m.read_roll(); s.t("the lock of somebody else stays",os.path.exists(L) and "20260101" in open(L).read()); os.path.exists(L) and (os.remove(L),os.rmdir(os.path.dirname(L)))
    s.t("stopped: nothing starts",bad is None and all(h["st"]=="skip" for h in d["hosts"]) and not os.path.exists(s.d+"/reboots"))
    s.t("unknown host refused","onbekende host" in deny(lambda: m.roll_begin(["pve9"]))); s.members(); d=json.load(open(s.d+"/pve/.members")); d["nodelist"]["pve3"]["online"]=0; json.dump(d,open(s.d+"/pve/.members","w")); s.t("host offline: do not start","pve3 is niet bereikbaar" in deny(lambda: m.roll_begin(["pve2"])))
    s.members(q=0); s.t("no quorum: do not start","quorum" in deny(lambda: m.roll_begin(["pve2"])))
    inv=[{"kind":"host","name":"pve2"}]; D=m.Doer(); s.t("only fixed choices",all("ongeldig" in deny(lambda q=q: D.do_hostgo(q,"x",inv)) for q in({"hosts":[],"vast":"uit","terug":True},{"hosts":["pve3"],"vast":"uit","terug":True},{"hosts":["pve2"],"vast":"hard","terug":True},{"hosts":["pve2"],"vast":"uit","terug":1})) and all(m.role_for(o,{})==3 for o in("hostplan","hostgo","hoststop")))
def h_plan():
    s=cl("plan",nets={"pve1":["vmbr0"],"pve2":["vmbr0","vmbr9"],"pve3":["vmbr0"]},cpus={"pve1":"EPYC","pve2":"Xeon","pve3":"EPYC"},cpun={"pve1":4,"pve2":16,"pve3":32},mem={"pve1":[32,20],"pve2":[64,8],"pve3":[32,24]}); m=los(s)
    G=[(201,"vm","",None),(202,"vm","hostpci0: 01:00\n",m.HOST_DEV),(203,"vm","usb0: spice\n",None),(204,"vm","usb0: host=1-1\n",m.HOST_DEV),(205,"vm","net0: virtio=AA,bridge=vmbr9\n",m.NO_NET),(206,"vm","cpu: host\n",m.NO_CPU),(207,"vm","ide2: local:iso/x.iso,media=cdrom\n",m.LOCAL_CD),(208,"vm","ide2: none,media=cdrom\n",None),(209,"vm","scsi1: /dev/sdb,size=1T\n",m.HOST_DEV),(210,"vm","scsi1: half:vm-1,size=1G\n",None),(211,"vm","virtiofs0: x\n",m.HOST_DIR),(212,"vm","scsi1: oud:1/x.qcow2\n",None),(213,"vm","cores: 8\n",None),(214,"vm","ivshmem: size=32\n",m.HOST_DEV),(215,"vm","unused0: zelf:vm-215-disk-1\n",m.LOCAL_DISK),(216,"vm","unused0: local-lvm:vm-216-disk-1\n",None),
       (301,"lxc","mp0: /srv,mp=/srv\n",m.HOST_DIR),(302,"lxc","mp0: /srv,mp=/srv,shared=1\n",None),(303,"lxc","lxc.mount.entry: /dev/net/tun dev/net/tun none bind\nlxc.cgroup2.devices.allow: c 10:200 rwm\n",None),(304,"lxc","lxc.mount.entry: /dev/dri dev/dri none bind\nlxc.mount.entry: /dev/net/tun dev/net/tun none\n",m.HOST_DIR),(305,"lxc","dev0: /dev/ttyUSB0\n",m.HOST_DEV)]
    open(s.d+"/pve/storage.cfg","a").write("\nzfspool: zelf\n\tpool zelf\n\tnodes pve2\n")
    for i,k,x,_ in G: g(s,i,f"m{i}","pve2",k,extra=x)
    C=m.Cluster(m.load_config()); R=m.Room(C); T1={x.key:R.targets(x,"pve2") for x in C.guests}; s.st=None; s.j={}; s.rc=0; s.out=str({k:v for k,v in T1.items()})
    s.t("what can move and why not",all((T1[str(i)][1] or None)==w for i,_,_,w in G)); s.t("only to hosts with that storage and enough cores",T1["210"][0]=={"pve1"} and T1["213"][0]=={"pve3"} and T1["201"][0]=={"pve1","pve3"})
    s=cl("vol",mem={"pve1":[32,20],"pve2":[64,8],"pve3":[32,24]}); m=los(s)
    for i in range(6): g(s,400+i,f"g{i}","pve2"); p=f"{s.d}/pve/nodes/pve2/qemu-server/{400+i}.conf"; x=open(p).read().replace("memory: 1024","memory: 4096"); open(p,"w").write(x)
    C=m.Cluster(m.load_config()); mv,stay=m.Room(C).plan("pve2"); s.st=None; s.j={}; s.rc=0; s.out=str((mv,stay)); s.t("divides over free memory, what does not fit goes off",sorted(t for _,t in mv)==["pve1","pve1","pve3"] and {w for _,w in stay}=={m.NO_ROOM} and len(stay)==3)
    q=m.host_plans(C,{"pve2"}); x=next(x for x in q if x["name"]=="pve2"); s.t("plan for the screen",x["live"]==3 and len(x["vast"])==3 and x["why"]=="Herstart nodig, al 10 dagen aan" and [y["self"] for y in q]==[True,False,False])
    s.pu("hosts"); s.t("the same in the command",s.rc==0 and "3 verhuizen zonder onderbreking" in s.out and m.NO_ROOM in s.out); s.pu("hosts","restart"); s.t("nothing needed: nothing done",s.rc==0 and "Geen enkele host" in s.out)
    open(s.d+"/pve/ha.tmp","w").close(); os.makedirs(s.d+"/pve/ha"); open(s.d+"/pve/ha/resources.cfg","w").write("vm: 400\n"); s.c["nodes"].pop("pve3"); s.save(); s.members(); r=m.Roll.__new__(m.Roll)
    try: r.ready({"name":"pve2"}); e=""
    except m.Fail as x: e=str(x)
    s.t("two hosts with HA: refused","quorum" in e)
def h_down():
    s=cl("uitval",mem={"pve1":[32,20],"pve2":[64,8],"pve3":[32,24]}); os.makedirs(s.d+"/pve/ha")
    g(s,201,"web","pve2"); g(s,202,"nas","pve2",op="local-lvm",extra="onboot: 1\n"); g(s,203,"gpu","pve2",extra="cpu: host\n"); g(s,204,"vast","pve2"); g(s,102,"los","pve2","lxc"); g(s,205,"dood","pve2",status="stopped"); g(s,301,"db","pve3")
    open(s.d+"/pve/ha/resources.cfg","w").write("vm: 201\n\tstate started\n\nvm: 202\n\tstate started\n\nvm: 203\n\nvm: 204\n\tgroup thuis\n\nvm: 301\n\tstate disabled\n"); open(s.d+"/pve/ha/groups.cfg","w").write("group: thuis\n\tnodes pve2:2\n\trestricted 1\n")
    m=los(s); v=plan(s); look=lambda n="pve2": next(x for x in m.host_plans(m.Cluster(m.load_config())) if x["name"]==n); x=look(); s.st=None; s.j={}; s.rc=0; s.out=str(x); down={y["name"]:(y["why"],y["back"]) for y in x["crash"]["down"]}
    s.t("planned: every machine with where it goes",{y["name"] for y in x["moves"]}=={"web","gpu","los"} and all(y["node"] in("pve1","pve3") for y in x["moves"]) and {y["name"]:y["why"] for y in x["stays"]}=={"nas":m.LOCAL_DISK,"vast":m.HA_ONLY})
    s.t("sudden: only HA with shared storage starts elsewhere",[y["name"] for y in x["crash"]["go"]]==["gpu","web"] or [y["name"] for y in x["crash"]["go"]]==["web","gpu"]); s.t("the rest is down, with why and whether it comes back by itself",down=={"nas":(m.LOCAL_DISK,True),"vast":(m.HA_ONLY,True),"los":(m.NO_HA,False)})
    s.t("out of HA is not HA",{y["name"]:y["why"] for y in look("pve3")["crash"]["down"]}=={"db":m.NO_HA}); s.t("three hosts keep their quorum, without Ceph nothing about it",x["votes"] is True and x["ceph"] is None and not x["fence"])
    os.remove(s.d+"/pve/ha/groups.cfg"); open(s.d+"/pve/ha/rules.cfg","w").write("node-affinity: a\n\tresources vm:201,vm:204\n\tnodes pve2\n\tstrict 1\n\nnode-affinity: b\n\tresources vm:203\n\tnodes pve2\n"); s.t("the rules of a newer Proxmox",{y["name"] for y in look()["crash"]["go"]}=={"gpu"})
    s.pu("hosts","down","pve2"); s.t("the same in the command, one host",s.rc==0 and "nas: "+m.LOCAL_DISK in s.out and "Plotselinge uitval" in s.out and "gpu" in s.out and "db" not in s.out); s.pu("hosts","down","pve9"); s.t("unknown host is refused",s.rc==2 and "pve9" in s.out)
    s.t("only looked",plan(s)==v and not s.calls("migrate") and not os.path.exists(s.d+"/reboots") and not [y for y in s.calls("pvesh") if " create " in y or " set " in y])
    s.c["nodes"].pop("pve3"); s.save(); s.members(); shutil.rmtree(s.d+"/pve/nodes/pve3"); x=look(); s.out=str(x); s.t("two hosts: no quorum, so HA starts nothing either",x["votes"] is False and x["fence"] and not x["crash"]["go"] and "gpu" in [y["name"] for y in x["crash"]["down"] if y["why"]==m.NO_VOTES])
    H3=["pve1","pve2","pve3"]; info={"mon":{"mons":[{"name":n} for n in H3],"quorum":[0,1,2]},"tree":{"nodes":[{"type":"host","name":n,"children":[i]} for i,n in enumerate(H3)]},"pools":[{"pool_name":"vm","size":3,"min_size":2,"crush_rule":0}],"rules":[{"rule_id":0,"steps":[{"op":"take"},{"op":"chooseleaf_firstn","type":"host"},{"op":"emit"}]}]}
    s=cl("cephweg",ceph=1,cephinfo=info); open(s.d+"/pve/ceph.conf","w").close(); m=los(s); C=lambda: (s.save(),m.Ceph(m.Cluster(m.load_config()).local).without("pve2"))[1]; a=[C()]; info["pools"][0]["min_size"]=3; a.append(C()); info["pools"][0]["min_size"]=2; info["mon"]["quorum"]=[0,1]; a.append(C()); info["mon"]["quorum"]=[0,1,2]; info["rules"][0]["steps"][1]["type"]="osd"; a.append(C()); s.c.pop("cephinfo"); a.append(C()); s.st=None; s.j={}; s.rc=0; s.out=str(a)
    s.t("Ceph: fine, too few copies, no majority of monitors, not certain, no answer",[x[0] for x in a]==["ok","bad","bad","unsure","unsure"] and "vm" in a[1][1] and "monitors" in a[2][1])
PASS="= CHECKING VERSION INFORMATION FOR PVE PACKAGES =\n\nChecking for package updates..\n\x1b[32mPASS: all packages up-to-date\n\x1b[0m\nINFO: Checking running kernel version..\n"
def SOM(w,f): return f"\n= SUMMARY =\n\nTOTAL:    30\nPASSED:   20\nSKIPPED:  3\n\x1b[33mWARNINGS: {w}\n\x1b[0m\x1b[1;31mFAILURES: {f}\n\x1b[0m\n\x1b[31mATTENTION: Please check the output for detailed information!\n\x1b[0m\n"
def h_ready():
    V={"pve1":"8.4.14","pve2":"8.4.14","pve3":"9.0.3"}
    s=cl("negen",versie=V,pve8to9={"pve1":PASS+"\x1b[33mWARN: 2 running guest(s) detected - consider migrating or stopping them.\n\x1b[0m\x1b[1;31mFAIL: systemd-boot meta-package installed. This will cause problems on upgrades of other boot-related packages.\n    Remove 'systemd-boot' See\n    https://pve.proxmox.com/wiki/x\n    for more information.\n\x1b[0mINFO: iets\n    dat doorloopt\n"+SOM(1,1),"pve2":PASS+SOM(0,0)})
    s.pu("hosts","ready"); o=s.out; s.t("what holds it up comes first, whole and with what to do",s.rc==1 and "nog niet klaar, eerst doen: 1, nakijken: 1" in o and 0<o.find("✘ systemd-boot meta-package installed. This")<o.find("! 2 running guest") and "See https://pve.proxmox.com/wiki/x for more information." in o and "haal dan het pakket systemd-boot weg" in o and "\x1b" not in o and "doorloopt" not in o)
    s.t("nothing in the way, and one that is there already",re.search(r"pve2 +8\.4\.14 +klaar voor Proxmox 9",o) and re.search(r"pve3 +9\.0\.3 +draait al op Proxmox 9, er hoeft niets te gebeuren",o)); K=[x.split()[1:] for x in s.calls(" pve8to9 ") if " ssh " not in x]; s.t("runs only the checklist of Proxmox, and not where it is not needed",sorted(K)==[["pve1","pve8to9","--full"],["pve2","pve8to9","--full"]] and not s.calls("snapshot") and not os.path.exists(s.d+"/reboots"))
    s.pu("hosts","ready","pve2"); s.t("one host",s.rc==0 and "pve1" not in s.out); s.pu("hosts","ready","pve7"); s.t("unknown host",s.rc==2 and "pve7" in s.out)
    m=los(s); D=m.Doer(); a=D.do_hostready({"host":"pve1"},"x",[])["look"]; s.t("the same for the screen",a["st"]=="bad" and [x["bad"] for x in a["rows"]]==[True,False] and a["rows"][0]["todo"].startswith("Lees eerst de uitleg")); s.t("only for who manages the hosts",m.NEEDS["hostready"]==3)
    try: D.do_hostready({"host":"pve9; reboot"},"x",[]); e=""
    except m.Deny as x: e=str(x)
    s.t("only a host that exists","ongeldig" in e)
    s=cl("negen2",versie={"pve1":"8.1.4","pve2":"7.4-3","pve3":"8.4.1"},pve8to9={"pve3":PASS}); d=json.load(open(s.d+"/pve/.members")) if os.path.exists(s.d+"/pve/.members") else None; s.pu("hosts","ready"); o=s.out
    s.t("too old for the checklist: said, with the way out","pve8to9 ontbreekt" in o and "nightshift run host:pve1" in o); s.t("two versions behind","moet eerst naar 8" in o); s.t("broken off halfway is not a yes","kwam niet tot het eind" in o and "klaar voor Proxmox 9\n" not in o and s.rc==1)
    s.members(); d=json.load(open(s.d+"/pve/.members")); d["nodelist"]["pve3"]["online"]=0; json.dump(d,open(s.d+"/pve/.members","w")); a=los(s).host_ready(next(n for k,n in los(s).Cluster(los(s).load_config()).nodes.items() if k=="pve3")); s.out=str(a); s.t("a host that is off","offline" in a["say"] and a["st"]=="un")
    say=lambda x: next((d for rx,d in m.READY_DO if rx.search(x)),""); s.t("advice in plain words",all(say(x) for x in("updates for the following packages are available:","storage 'nas' enabled but not active!","Hyper-converged Ceph 17 is to old for upgrade!","a suitable kernel (proxmox-kernel-6.8) is intalled, but an unsuitable (5.15) is booted, missing reboot?!","Less than 5 GB free space on root file system, upgrade may fail.","9 running guest(s) detected - consider migrating or stopping them."))); X="VMs with the following IDs have {}an old machine version configured. The machine version might need to be updated"; s.t("a machine and its snapshot are two things","Hardware" in say(X.format("")) and "snapshots" in say(X.format("snapshots with ")))
if __name__=="__main__":
    for f in sys.argv[1:] or [k for k in dir() if k.startswith("h_")]: globals()[f]()
    print(sum(res),"passed",len(res)-sum(res),"failed"); "PVU_K" in os.environ or shutil.rmtree(T,ignore_errors=True); sys.exit(not all(res))
