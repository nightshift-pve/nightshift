# What a guest may do to the host, and an ordinary user to a guest: found in the review of the Linux side after 5.43.
import os; os.environ.setdefault("PVU_LANG","nl")
import base64,contextlib,importlib.machinery,importlib.util,io,json,re,resource,shutil,subprocess,sys,threading,time,types
from pathlib import Path
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/cluster_test.py").read(); exec(compile(c[:c.index("def s_extra():")],"cluster","exec")); sys.dont_write_bytecode=True
NS=types.SimpleNamespace; uit=[]
def los(s):
    os.environ.update({k:v for k,v in s.env().items() if k[:4]=="PVU_" or k=="PATH"})
    l=importlib.machinery.SourceFileLoader("ns_"+s.n,PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_"+s.n,l)); l.exec_module(m); return m
def t(naam,f):
    try: r=f(); ok=bool(r) and not isinstance(r,str); meer=r
    except Exception as e: import traceback; ok,meer=False,traceback.format_exc()
    uit.append(ok); print(f"  {'ok  ' if ok else 'FAIL'} linux: {naam}"+("" if ok else "\n    "+str(meer)[-1500:]),flush=True)

# ---------- a guest that answers without end
s=Cl("vloed"); s.g(101,"web"); M=los(s); cl=M.Cluster(M.load_config()); g=next(x for x in cl.guests if x.key=="101")
B=T+"/vloedbin"; os.makedirs(B); open(B+"/pct","w").write('#!/bin/sh\nshift 3\nexec "$@"\n'); os.chmod(B+"/pct",0o755); os.environ["PATH"]=B+":"+os.environ["PATH"]
def vloed(cmd,n=60_000_000):
    r=g.exec(["/bin/sh","-c",cmd.replace("N",str(n))],timeout=30); return r.rc!=0 and len(r.out)+len(r.err)<200_000 and "16 MB" in r.error or f"{r.rc} {len(r.out)} {r.error}"
t("a flood of output does not end up in the memory of the host",lambda: vloed("head -c N /dev/zero"))
t("nor a flood of errors on its disk",lambda: vloed("head -c N /dev/zero >&2; sleep 1"))
t("nor one after the output was closed",lambda: vloed("exec 3>&2 >&-; head -c N /dev/zero >&3; sleep 1"))
def gewoon():
    r=g.exec(["/bin/sh","-c","cat; printf 'a\\r\\nb'; echo e >&2; exit 3"],"é"*100_000); stil=g.exec(["/bin/sh","-c","exec sleep 9"],timeout=.5); doof=g.exec(["/bin/sh","-c","exit 0"],"x"*300_000)
    return (r.rc,r.out[-4:],len(r.out),r.err)==(3,"éa\nb"[-4:],100_003,"e\n") and stil.rc==124 and doof.rc==0 or f"{r.rc} {r.out[-9:]!r} {len(r.out)} {r.err} {stil.rc} {doof.rc}"
t("an ordinary command still gives everything: input, output, errors, code, time limit",gewoon)

# ---------- a guest that keeps talking for as long as the update may last
def praat(polls=150):
    d=Path(T)/"praat"; d.mkdir(); n=[0]; w=M.Worker.__new__(M.Worker); chunk=base64.b64encode(b"\n"*70_000).decode(); M.POLL=0
    def agent(what,*a,**k):
        if what=="start": agent.id=a[1][3:]; return M.Result(0)
        n[0]+=1; klaar=n[0]>polls
        return M.Result(0,f"id={agent.id}\nstate={'done' if klaar else 'run'}\nresult=ok\nlog={'' if klaar else chunk}\n"+"".join(f"warn={n[0]}-{i}\n" for i in range(50)))
    tt=NS(agent=agent,kind="lxc",win=False,door="",key="101",name="web",tags=[],node=NS(name="pve1"),pace=1); w.dir,w.dirty,w.cfg=d,threading.Event(),M.load_config(); w.still=lambda j:None; w.soft_args=lambda *a:[]
    j=M.Job(tt); r=w.agent_follow(j,"check"); return r,j,os.path.getsize(d/"101.log")
def praatte():
    r,j,size=praat(); return r["result"]=="ok" and size<60_000_000 and len(j.d["warnings"])<=201 or f"log {size/1e6:.0f} MB, {len(j.d['warnings'])} warnings"
t("what it says does not fill the disk of the host",praatte)

# ---------- a new kernel that never starts: a boot loader pinned to one version for example
def kern(s,i,echt=None):
    r=f"{s.d}/guests/{i}"; os.makedirs(r+"/proc/sys/kernel/random"); open(r+"/proc/sys/kernel/random/boot_id","w").write("boot-0\n")
    for k in("6.17.2-1-pve","6.17.9-1-pve"): open(f"{r}/boot/vmlinuz-{k}","w").close()
def keer(s,i): return json.load(open(f"{s.d}/guests/{i}/state.json")).get("reboots",0)
s2=Cl("vast"); s2.g(101,"a",kind="vm",state={"up":["a"]}); kern(s2,101); oud="oude kernel 6.17.2-1-pve"
s2.pu("run","101","--reboot"); w1=(s2.r(101),keer(s2,101),list(s2.j["101"]["warnings"])); s2.pu("run","101","--reboot"); w2=(s2.r(101),keer(s2,101),list(s2.j["101"]["warnings"]))
t("the old kernel still runs after the restart: that is said right away",lambda: w1[:2]==("ok",1) and any(oud in x for x in w1[2]) or str(w1))
t("and it does not restart again every night for nothing",lambda: w2[:2]==("uptodate",1) and any(oud in x for x in w2[2]) or str(w2))
open(s2.d+"/guests/101/boot/vmlinuz-6.17.10-1-pve","w").close(); s2.pu("run","101","--reboot"); t("a newer one does get its restart",lambda: keer(s2,101)==2 or str(keer(s2,101)))

# ---------- taking away the old access of a machine outside Proxmox
def dicht(vol):
    h=Path(T)/f"thuis{vol}"; (h/".ssh").mkdir(parents=True); (h/"bin").mkdir(); f=h/".ssh/authorized_keys"; f.write_text("ssh-ed25519 AAAAnode root@pve1\nssh-ed25519 AAAAbeheer beheer\n"); f.chmod(0o600)
    if vol: (h/"bin/awk").write_text("#!/bin/sh\necho 'awk: write failure (No space left on device)' >&2\nexit 2\n"); (h/"bin/awk").chmod(0o755)       # a full disk: nothing gets written
    r=subprocess.run(["/bin/sh","-c",M.EXT_CLOSE.replace("@@KEYS@@","AAAAnode")],env={"HOME":str(h),"PATH":f"{h}/bin:/usr/bin:/bin"},capture_output=True,text=True); return r.returncode,f.read_text(),oct(f.stat().st_mode)[-3:]
t("the key of the node goes, the others stay",lambda: dicht(0)==(0,"ssh-ed25519 AAAAbeheer beheer\n","600") or str(dicht(0)))
def gelinkt():       # some keep it somewhere else, and Proxmox itself does too
    dicht(2); h=Path(T)/"thuis2"; f=h/".ssh/authorized_keys"; echt=h/"echt"; echt.write_text("ssh-ed25519 AAAAnode root@pve1\nssh-ed25519 AAAAbeheer beheer\n"); f.unlink(); f.symlink_to(echt)
    subprocess.run(["/bin/sh","-c",M.EXT_CLOSE.replace("@@KEYS@@","AAAAnode")],env={"HOME":str(h),"PATH":"/usr/bin:/bin"},check=True); return f.is_symlink() and echt.read_text()=="ssh-ed25519 AAAAbeheer beheer\n" or f"link {f.is_symlink()}: {echt.read_text()}"
t("a list of keys that is a link stays a link, and the key is gone where it really was",gelinkt)
zonder=Path(T)/"weinig"; zonder.mkdir(); [(zonder/x).symlink_to(shutil.which(x)) for x in("awk","cat","cp","mv","rm")]      # a small Rocky or openSUSE has no cmp
def kaal():
    h=Path(T)/"thuiskaal"; (h/".ssh").mkdir(parents=True); f=h/".ssh/authorized_keys"; f.write_text("ssh-ed25519 AAAAnode root@pve1\nssh-ed25519 AAAAbeheer beheer\n")
    r=subprocess.run(["/bin/sh","-c",M.EXT_CLOSE.replace("@@KEYS@@","AAAAnode")],env={"HOME":str(h),"PATH":str(zonder)},capture_output=True,text=True); return r.returncode,f.read_text(),r.stderr
t("also where only the bare tools are",lambda: (lambda x: x[:2]==(0,"ssh-ed25519 AAAAbeheer beheer\n") or str(x))(kaal()))
t("a full disk does not lock everybody out",lambda: (lambda x: x[0]!=0 and "beheer" in x[1] or str(x))(dicht(1)))

# ---------- a container that says its app needs all the memory of the node
def leen(vraag):
    gezet=[]; w=M.Worker.__new__(M.Worker); w.plan,w.os_lock={},threading.Lock(); w.log=lambda *a:None
    def run(a,*x,**k): gezet.extend(a if "set" in a else []); return M.Result(0,"MemAvailable:   104857600 kB\ncpus=8\n")
    G=NS(kind="lxc",key="101",conf={"memory":"512","cores":"1"},reload=lambda:True,node=NS(run=run)); j=NS(t=G,apps=f"demo|1|2|2|{vraag}",d={}); rij=w.app_list(j); w.lend(j,rij[0][3],rij[0][4]); return int(gezet[gezet.index("--memory")+1])
t("a container cannot claim all the memory of the node",lambda: leen(999999)<=16384 and leen(8192)==8192 or str(leen(999999)))

# ---------- secrets on the way in
s3=Cl("geheim"); s3.g(101,"a",state={"up":["a"]}); open(s3.d+"/pve/nightshift.toml","w").write('[machines.101]\nbefore = "echo Geheim42 >>$PVU_ROOT/voor"\nafter = "echo Geheim43 >>$PVU_ROOT/voor"\n'); s3.pu("run","101")
b64=lambda x: base64.b64encode(x.encode()).decode()[:16]
def eigen():
    r=f"{s3.d}/guests/101/voor"; zag=[x for x in open(s3.d+"/calls") if b64("echo Geheim42") in x or b64("echo Geheim43") in x or "pre=" in x or "post=" in x]
    return s3.r(101)=="ok" and open(r).read()=="Geheim42\nGeheim43\n" and not zag or str((s3.r(101),zag))[:900]
t("an own command, with a password maybe, is never an argument that everybody can read",eigen)
def door():
    zag=[]; loc=NS(run=lambda a,*x,**k: zag.append(a) or M.Result(0)); v=type("G",(M.Guest,),{"ssh":"root@10.0.0.9","pace":1,"win":False,"__init__":lambda z:None})(); v.kind,v.key,v.cluster="vm","9",NS(local=loc); v.exec(["true"])
    o=M.Outside.__new__(M.Outside); o.to,o.port,o.cluster,o.node="root@10.0.0.8","",NS(local=loc),loc; o.exec(["true"]); return len(zag)==2 and all("-a" in a and "-x" in a for a in zag) or str(zag)
t("a machine never gets to use the keys of whoever started this",door)
print(f"{sum(uit)} passed {len(uit)-sum(uit)} failed"); "-k" in sys.argv or shutil.rmtree(T,ignore_errors=True); sys.stdout.flush(); os._exit(not all(uit))
