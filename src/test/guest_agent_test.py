# Setting up the guest agent: through SSH, only the option, with the virtio CD, and an honest answer when it is not possible.
import os; os.environ.setdefault("PVU_LANG","nl")
import json,os,sys,importlib.machinery,importlib.util
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/cluster_test.py").read(); exec(compile(c[:c.index("def s_extra():")],"cluster","exec"))
s=Cl("agent",strikt=1,geenagent=[202,203,205],doof=[206],osid={"205":"mswindows"}); ISO=["local:iso/virtio-win-0.1.98.iso","local:iso/virtio-win-0.1.262.iso","local:iso/Win11.iso"]
s.c["isos"]={v:0 for v in ISO}; s.c["storages"]["pve2"].append({"storage":"local","type":"dir","active":1,"content":"iso","avail":1e12}); s.save()
def vm(id,name,agent="",**k):
    s.g(id,name,"pve2","vm",**k); p=f"{s.d}/pve/nodes/pve2/qemu-server/{id}.conf"; x=open(p).read().replace("agent: 1\n",agent); open(p,"w").write(x); return p
A=vm(201,"alleen-optie"); vm(202,"zonder-programma"); vm(203,"stil","agent: 1\n"); vm(204,"passed","agent: enabled=1,type=virtio\n"); W=vm(205,"win",ostype="win11",extra="ide2: none,media=cdrom\n",state={"win":{"rounds":[["KB1"]]}})
D=vm(206,"doof","agent: 0,fstrim_cloned_disks=1\n"); U=vm(207,"uit",status="stopped"); vm(208,"win-kaal",ostype="win11"); vm(210,"ssh-vm"); s.g(101,"ct")
open(s.d+"/pve/nightshift.toml","w").write('[ssh]\n"210" = "beheer@10.9.9.9"\n')
os.environ.update({k:v for k,v in s.env().items() if k[:3] in("PVU","PAT")}); l=importlib.machinery.SourceFileLoader("ns",PU); sys.dont_write_bytecode=True; m=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns",l)); l.exec_module(m)
p={g.key:m.agent_plan(g) for g in m.Cluster(m.load_config()).guests if g.kind=="vm"}
kort={k:v and (v["zelf"],v["uit"],bool(v["iso"]),v["set"]) for k,v in p.items()}
s.rc,s.out,s.j=0,"",{k:{"plan":v} for k,v in p.items()}
s.t("plan is right for each kind",kort=={"201":(True,True,False,True),"202":(True,True,False,True),"203":(False,False,False,False),"204":None,"205":(False,True,True,True),"206":(True,True,False,True),"207":(True,False,False,True),"208":(False,False,False,False),"210":(True,True,False,True)})
s.t("newest virtio CD chosen, by number and not by text",p["205"]["iso"]==ISO[1])
s.pu("agent","201"); s.t("without --restart: option set, machine stays on",s.r(201)=="skipped" and "zodra de VM uit en weer aan" in s.j["201"]["msg"] and not s.calls("qm reboot") and len(s.calls("pve2 qm set 201 --agent enabled=1"))==1)
time.sleep(1); s.pu("agent","201"); s.t("not set again the second time",len(s.calls("pve2 qm set 201 --agent"))==1)
time.sleep(1); s.pu("agent","all","--restart"); r=s.r
s.t("already set: off and on again, then checked right away",r(201)=="ok" and s.j["201"]["look"] and "2 updates" in s.j["201"]["msg"] and "agent: enabled=1" in open(A).read())
s.t("program missing: says what to do",r(202)=="skipped" and "apt install -y qemu-guest-agent" in s.j["202"]["msg"] and r(203)=="skipped")
s.t("works already: not touched",r(204)=="uptodate" and not s.calls("qm reboot 204") and not s.calls("qm set 204") and not s.calls("qm reboot 203"))
s.t("Windows: CD is ready, with an explanation",r(205)=="skipped" and "qemu-ga-x86_64.msi" in s.j["205"]["msg"] and f"ide2: {ISO[1]},media=cdrom" in open(W).read())
s.t("does not shut down: failed, nothing forced, other options stay",r(206)=="failed" and "zet hem zelf" in s.j["206"]["msg"] and s.calls("qm set 206 --agent enabled=1,fstrim_cloned_disks=1") and not s.calls("qm stop") and open(s.d+"/status/206").read()=="running")
s.t("is off: option already on, stays off",r(207)=="skipped" and "agent: enabled=1" in open(U).read() and open(s.d+"/status/207").read()=="stopped")
s.t("installed through SSH",r(210)=="ok" and "guest agent werkt" in open(s.d+"/log/"+s.st["run"]+"/210.log").read())
s.t("containers do not take part","101" not in s.j)
open(s.d+"/guests/205/qga","w").close(); s.pu("check","205"); s.t("agent in Windows works: CD out again",r(205)=="ok" and "ide2: none,media=cdrom" in open(W).read() and json.load(open(s.d+"/log/virtio-cd.json"))=={})
_,_,rows=m.machines(m.Runs().all()); R={x["key"]:x for x in rows}
s.t("state per machine is right",R["201"]["s"]=="up" and R["202"]["t"]=="guest agent reageert niet" and R["206"]["s"]=="new" and R["207"]["t"]=="staat uit" and R["204"]["s"]=="new")
inv=m.inventory()[1]
def deny(q):
    try: m.clean_spec(q,inv); return False
    except m.Deny: return True
s.t("task from the web interface",m.spec_argv(m.clean_spec({"act":"agent","pick":["201"],"flags":["now"]},inv))==["agent","201","--restart"] and deny({"act":"agent","pick":["host:pve1"]}) and deny({"act":"run","pick":["201"],"flags":["now"]}) and deny({"act":"agent","pick":["201"],"flags":["docker"]}) and m.role_for("start",{"spec":{"act":"agent"}})==3 and m.role_for("agentplan",{})==3)
P={x["key"]:x for x in m.Doer().do_agentplan({"keys":["202","204","205","101"]},"root@pam",inv)["list"]}
s.t("question from the screen",set(P)=={"202"} and P["202"]["cmd"] and not P["202"]["zelf"])
print(sum(res),"passed",len(res)-sum(res),"failed"); "-k" in sys.argv or shutil.rmtree(T,ignore_errors=True); sys.exit(not all(res))
