# Updates through the host: who gets a way out and to where, that it is closed again whatever happens, and that nothing is ever taken from a real machine that is
# not ours. On a Proxmox that is played here; the same on a real one: real_gateway.sh.
import base64,contextlib,hashlib,importlib.machinery,importlib.util,io,json,os,re,shutil,subprocess,sys,tempfile,threading,time
from pathlib import Path
sys.dont_write_bytecode=True
H=os.path.dirname(os.path.abspath(__file__)); PU=os.path.realpath(H+"/../../nightshift"); T=Path(tempfile.mkdtemp(prefix="gateway-")); P=T/"pve"
os.environ.update(PVU_LANG="nl",PVU_ETC_PVE=str(P),PVU_ETC=str(T/"etc"),PVU_LOG=str(T/"log"),PVU_RUN=str(T/"run"),PVU_POLL="0.01")
if sys.platform=="darwin":
    (T/"bin").mkdir(); (T/"bin/stat").write_text('#!/bin/sh\nexec /usr/bin/stat -f %m "$3"\n'); (T/"bin/stat").chmod(0o755); os.environ["PATH"]=f"{T}/bin:{os.environ['PATH']}"
l=importlib.machinery.SourceFileLoader("ns_gateway",PU); M=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_gateway",l)); l.exec_module(M)
res=[]; quiet=lambda: contextlib.redirect_stdout(io.StringIO()); R=M.Result
def t(name,ok,more=""): res.append(bool(ok)); print(f"  {'ok  ' if ok else 'FAIL'} gateway: {name}"+("" if ok else f"\n    {str(more)[-2500:]}"),flush=True)
def raised(f,*a,**k):
    try: f(*a,**k)
    except (M.Fail,M.Skip,M.Usage,ValueError) as e: return str(e) or "?"
    return ""

# ---------- the agent inside: where the sources are read, and that the way out is only for the updates
def shell(text,**env): r=subprocess.run(["sh","-c",text],capture_output=True,text=True,env={**os.environ,**env}); return r.stdout+r.stderr
A=(H+"/../agent.sh"); SRC=open(A).read(); part=lambda a,b: a+SRC.split("\n"+a,1)[1].split("\n"+b)[0]+"\n"
ALL=part("by_proxy() {","refresh() {")
root=T/"root"; (root/"etc/yum.repos.d").mkdir(parents=True); (root/"etc/apk").mkdir(parents=True)
(root/"etc/yum.repos.d/a.repo").write_text("[main]\nname=Main\nbaseurl=https://a.example/$releasever/\n   https://b.example/x/\nenabled=1\n[off]\nbaseurl=https://off.example/\nenabled = 0\n#[no]\n[list]\nmetalink=https://list.example/metalink?repo=x&arch=y\n#baseurl=http://hidden.example/\n[plain]\nbaseurl = http://c.example/ , http://d.example/\n")
(root/"etc/yum.repos.d/b.repo").write_text("[last]\nbaseurl=https://e.example/\ngpgcheck=1")       # no line ending
got=shell(f'R={root}; PM=dnf; rp_kind() {{ :; }}; is_alpine() {{ return 1; }}\n{ALL}all_sources').split()
t("dnf: what is on, a list of servers marked as such",got==["http://c.example/","http://d.example/","https://a.example/$releasever/","https://b.example/x/","https://e.example/","mirrors:https://list.example/metalink?repo=x&arch=y"],got)
ROCKY="""[baseos]
name=Rocky Linux $releasever - BaseOS
mirrorlist=https://mirrors.rocky.test/mirrorlist?arch=$basearch&repo=BaseOS-$releasever$rltype
#baseurl=http://dl.rocky.test/$contentdir/$releasever/BaseOS/$basearch/os/
gpgcheck=1
enabled=1

[own]
metalink=https://list.test/x
baseurl=https://own.test/x/

[fedora]
metalink=https://mirrors.fedora.test/metalink?repo=x
#baseurl=http://download.example/pub/fedora/

[plain]
# baseurl=http://old.test/
baseurl=http://plain.test/

[later]
mirrorlist=https://mirrors.rocky.test/later
enabled=0
"""
(T/"rocky/etc/yum.repos.d").mkdir(parents=True); (T/"rocky/etc/yum.repos.d/rocky.repo").write_text(ROCKY)
got=shell(f'R={T}/rocky; PM=dnf; rp_kind() {{ :; }}; is_alpine() {{ return 1; }}\n{ALL}all_sources').split()
t("dnf: next to a list of servers the maker wrote down its own address: that one, and not a made-up one",got==["http://dl.rocky.test/$contentdir/$releasever/BaseOS/$basearch/os/","http://plain.test/","https://own.test/x/","mirrors:https://mirrors.fedora.test/metalink?repo=x"],got)
got=shell(f'R={T}/rocky; W={T}/rocky; PM=dnf; APTO=; FIXED=; rp_kind() {{ :; }}; dnf() {{ printf "%s\\n" "$@"; }}\n{ALL}{part("dnf_() {","pac_() {")}dnf_ a; by_proxy http://x:1; dnf_ b; cat $W/repos/rocky.repo')
t("and through the way out dnf reads exactly that, with everything else as it was",got.split("\nb\n")[0].endswith(f"--setopt=reposdir={T}/rocky/repos") and "reposdir" not in got.split("\na\n")[0] and got.split("\nb\n")[1]==
  ROCKY.replace("mirrorlist=https://mirrors.rocky.test/mirrorlist?arch=$basearch&repo=BaseOS-$releasever$rltype\n","").replace("gpgcheck=1\nenabled=1\n\n","gpgcheck=1\nenabled=1\n\nbaseurl=http://dl.rocky.test/$contentdir/$releasever/BaseOS/$basearch/os/\n").replace("metalink=https://list.test/x\n",""),got)
t("the sources of the machine itself stay as they were",(T/"rocky/etc/yum.repos.d/rocky.repo").read_text()==ROCKY and (T/"rocky/repos/rocky.repo").stat().st_mode&0o77==0)
(root/"etc/apk/repositories").write_text("/media/cdrom/apks\nhttps://dl-cdn.example/v3.22/main\n#http://no.example/x\n@edge http://edge.example/main\n")
got=shell(f'R={root}; rp_kind() {{ :; }}; is_alpine() {{ return 0; }}\n{ALL}all_sources').split()
t("apk: with a tag, without what is on a disc",got==["http://edge.example/main","https://dl-cdn.example/v3.22/main"],got)
(T/"pac").mkdir(); (T/"pac/pacman-conf").write_text('#!/bin/sh\ncase $1 in --repo-list) echo core; echo extra;; *) echo "https://geo.example/${1#*=}/os";; esac\n'); (T/"pac/pacman-conf").chmod(0o755)
got=shell(f'R={root}; PM=pacman; rp_kind() {{ :; }}; is_alpine() {{ return 1; }}\n{ALL}all_sources',PATH=f"{T}/pac:{os.environ['PATH']}").split()
t("pacman: every server of every repo",got==["https://geo.example/core/os","https://geo.example/extra/os"],got)
own=part("own_cmd() {","before_cmd() {")
got=shell(f'''W={T}; log() {{ :; }}; have() {{ false; }}; b64d() {{ base64 -d; }}; VIA=http://127.0.0.1:1; http_proxy=$VIA; https_proxy=$VIA; export http_proxy https_proxy\n{part("no_proxy_() {","all_sources() {")}{own}own_cmd {base64.b64encode(b'echo "[$http_proxy$https_proxy]"').decode()}; echo "$http_proxy"''').split()
t("an own command before or after the update does not get the way out",got==["[]","http://127.0.0.1:1"],got)
got=shell(part("dnf_() {","pac_() {")+'dnf() { printf "%s " "$@"; }; VIA=""; dnf_ a; echo; VIA=http://x:1; dnf_ b').splitlines()
t("dnf gets the way out for every repo, and only then",[x.split() for x in got]==[["--setopt=*.skip_if_unavailable=True","a"],["--setopt=*.skip_if_unavailable=True","--setopt=proxy=http://x:1","--setopt=*.proxy=http://x:1","b"]],got)
# the card inside the VM, with a pretended ip
def vm(files=(),addr="",routes="",default="default via 10.10.0.1 dev eth0 proto dhcp metric 100",udev="ID_NET_MANAGED_BY=nightshift",reload=0):
    r=T/"vm"; shutil.rmtree(r,ignore_errors=True)
    for f,x in {"sys/class/net/eth0/address":"bc:24:11:aa:bb:01\n","sys/class/net/eth1/address":"02:4e:53:00:00:01\n","etc/resolv.conf":"nameserver 10.10.0.1\n","run/udev/rules.d/x":"","run/systemd/system/x":"",**dict(files)}.items(): (r/f).parent.mkdir(parents=True,exist_ok=True); (r/f).write_text(x)
    fake=f'''have() {{ case $1 in bash|nc|nmcli) return 1;; *) return 0;; esac; }}; udevadm() {{ echo "udevadm $*" >>{r}/did; case $1 in info) printf "ID_NET_NAME=eth1\n%s\n" "{udev}";; control) return {reload};; esac; }}
ip() {{ echo "ip $*" >>{r}/did; case "$*" in "-4 route show default") echo "{default}";; "-6 "*) ;; "-4 route show table all") printf "%s\\n" "{routes}";; "-4 route show table all dev eth1") printf "169.254.78.0/24 proto kernel scope link src 169.254.78.2\\nlocal 169.254.78.2 table local\\nbroadcast 169.254.78.255 table local\\n{routes}\\n";;
 "-4 -o addr show") printf "%s\\n" "{addr}";; "-4 -o addr show dev eth1") echo "3: eth1 inet 169.254.78.2/24 scope global eth1"; [ -z "{addr}" ] || echo "{addr}";; esac; }}\n'''
    return lambda what: dict(x.split("=",1) for x in shell(f'R={r}\n{fake}{part("door_card() {","sources() {")}door_main {what} 02:4E:53:00:00:01 169.254.78.2 169.254.78.1 3142').splitlines() if "=" in x)
D=vm(); a=D("before"); b=D("in"); rule=(T/"vm/run/udev/rules.d/00-nightshift-door.rules").read_text(); did=(T/"vm/did").read_text(); c=D("out")
t("in the VM: only an address, no route, and the same before and after",a["ok"]==b["ok"]==c["ok"]=="1" and a["state"]==b["state"]==c["state"] and "ip addr add 169.254.78.2/24 dev eth1" in did and "route add" not in did and b["reach"]=="?",(a,b,c,did))
t("everybody who sets up networks there is told to leave that card alone, for as long as it is there",'ATTR{address}=="02:4e:53:00:00:01"' in rule and "NM_UNMANAGED" in rule and not list((T/"vm/run").rglob("00-nightshift*")),rule)
t("only our card is touched"," eth0" not in re.sub(r"show[^\n]*","",did),did)
no=lambda what="before",**k: vm(**k)(what).get("no")
t("refused inside: a system that remembers cards, our addresses in use",no(files={"lib/udev/rules.d/75-persistent-net-generator.rules":""})=="keeps" and no(addr="2: eth0 inet 169.254.78.9/16 scope link")=="address" and no(routes="169.254.78.0/24 dev eth0")=="address")
# cloud-init only hears of a new card by a rule of udev that it writes itself. Its configuration alone does nothing, and that rule never gets to our card
HOOK={"etc/udev/rules.d/90-cloud-init-hook-hotplug.rules":""}; RULE=T/"vm/run/udev/rules.d/00-nightshift-door.rules"
t("cloud-init without that rule is no reason to refuse",no(files={"etc/cloud/cloud.cfg.d/x.cfg":"updates:\n  network:\n    when: ['hotplug']\n"}) is None and "RUN" not in RULE.read_text())
D=vm(files=HOOK); a=D("before"); b=D("in"); rule=RULE.read_text().splitlines(); c=D("out"); kept=RULE.exists() and c.get("left"); shutil.rmtree(T/"vm/sys/class/net/eth1"); e=D("out")
t("with that rule: nothing is started for our card, not when it comes and not when it goes",a.get("ok")==b.get("ok")==c.get("ok")=="1" and len(rule)==2 and rule[0].startswith('ACTION!="remove", SUBSYSTEM=="net", ATTR{address}=="02:4e:53:00:00:01"') and rule[0].endswith(', RUN:="/bin/true"')
  and rule[1]==f'ACTION=="remove", SUBSYSTEM=="net", ENV{{ID_NET_MANAGED_BY}}=="nightshift", RUN:="/bin/rm -f {RULE}"',(a,b,c,rule))
t("and our own rule stays until the card is gone, no longer, and that is told",kept=="1" and not RULE.exists() and not list((T/"vm/run").rglob("00-nightshift*")) and e.get("ok")=="1" and "left" not in e,(kept,e))
D=vm(); D("before"); u=T/"vm/run/systemd/network/00-nightshift-door.network"; [f.write_text(f.read_text().replace("02:4e:53:00:00:01","02:4e:53:00:00:02")) for f in(u,RULE)]; e=D("out"); t("what was told about the card of a next time stays",u.exists() and RULE.exists() and "left" not in e,e)
late=subprocess.Popen(["sleep","60"]); D=vm(files={f"proc/{late.pid}/cmdline":"sh\0agent.sh\0door\0before\x0002:4E:53:00:00:01\0","proc/1/cmdline":"init\0"}); D("out")
with contextlib.suppress(subprocess.TimeoutExpired): late.wait(5)
t("an earlier question that is still running cannot write anything after it",late.poll() not in(None,0),late.poll()); late.poll() is None and late.kill()
t("refused when that is not certain: udev did not apply it, does not listen, or is not there",no("in",files=HOOK,udev="")=="cloud" and no(files=HOOK,reload=1)=="cloud" and not RULE.exists() and no("in",udev="") is None and no(reload=1) is None)
t("refused inside: a card with a name that means something there, and one that somebody else sets up",no("in",files={"etc/network/interfaces":"auto eth1\niface eth1 inet dhcp\n"})=="named" and no("in",routes="default dev eth1 scope link")=="route" and no("in",addr="3: eth1 inet 169.254.9.9/16 scope link")=="route" and no("in",files={"etc/network/interfaces":"auto eth10\n"}) is None)
t("a change of the way out or the name servers is seen",vm()("before")["state"]!=vm(default="default via 10.10.0.2 dev eth0")("before")["state"] and vm()("before")["state"]!=vm(files={"etc/resolv.conf":"nameserver 1.1.1.1\n"})("before")["state"] and vm()("before")["state"]==vm(default="default via 10.10.0.1 dev eth0 proto dhcp metric 101")("before")["state"])

# ---------- the gateway in a container
pr=T/"proc"
def proc(cg,ns="net:[2]"):
    shutil.rmtree(pr,ignore_errors=True); (pr/"50/ns").mkdir(parents=True); (pr/"self/ns").mkdir(parents=True); (pr/"50/cgroup").write_text(cg); os.symlink(ns,pr/"50/ns/net"); os.symlink("net:[1]",pr/"self/ns/net")
    return raised(M.box_space,"50","101",str(pr))
t("a container: only its own process, with a network of its own",not proc("0::/lxc/101/ns/init.scope\n") and not proc("3:cpu:/x\n1:name=systemd:/lxc/101\n") and proc("0::/lxc/1011/ns\n") and proc("0::/system.slice/x\n") and "host" in proc("0::/lxc/101/ns\n","net:[1]"))

# ---------- a Proxmox that is played here
CT="arch: amd64\nhostname: web01\nmemory: 512\nnet0: name=eth0,bridge=vmbr1,hwaddr=BC:24:11:AA:BB:CC,ip=10.10.0.101/24,type=veth\nostype: debian\nrootfs: local-lvm:vm-101-disk-0,size=4G\nunprivileged: 1\n"
VM="agent: 1\nboot: order=scsi0\nmemory: 2048\nname: db01\nnet0: virtio=BC:24:11:AA:BB:01,bridge=vmbr1\nostype: l26\nscsi0: local-lvm:vm-201-disk-0,size=8G\n\n[before]\nmemory: 1024\nnet0: virtio=BC:24:11:AA:BB:01,bridge=vmbr1\nnet1: virtio=BC:24:11:AA:BB:02,bridge=vmbr2\nsnaptime: 1700000000\n"
class Cut(BaseException): pass
class World:
    def __init__(w,**k):
        for x in("pve","log","etc","node"): shutil.rmtree(T/x,ignore_errors=True)
        for x in("log","run","node","etc/systemd/system"): (T/x).mkdir(parents=True,exist_ok=True)
        for x in("node-01","node-02"):
            for y in("lxc","qemu-server"): (P/"nodes"/x/y).mkdir(parents=True)
        w.quorum(1); w.ran=[]; w.nets={}; w.timers=set(); w.jobs=[]; w.dumps=[]; w.on={101,102,201,202}; w.src=["http://deb.debian.org/debian/","https://security.debian.org/"]; w.asked=["passed GET deb.debian.org"]; w.hook=lambda c: None; w.os="debian"
        w.inside=lambda n,what: {}; w.holds=False; w.pledge=True; w.lose=0; w.started=[]; w.open_while=[]; w.lock=threading.RLock(); w.answer=("ok","3 updates beschikbaar"); w.gate=True; w.pid="4711"; w.flaw=""; w.down=set(); w.stuck=False; w.slow=None; w.up=10**7; w.guests="active"; w.starts=0; w.silent=lambda n,a: False; w.nested=set(); w.alive=10**6; w.puts=set()
        w.conf(101,CT); w.conf(102,CT.replace("101","102").replace("web01","web02")); w.conf(201,VM); w.conf(202,VM.replace("201","202").replace("db01","db02").replace(":01,",":03,"))
        for a,b in k.items(): setattr(w,a,b)
        w.keep()
    def quorum(w,on): (P/".members").write_text(json.dumps({"nodename":"node-01","cluster":{"name":"atlas","quorate":on},"nodelist":{"node-01":{"online":1,"ip":"10.10.0.1"},"node-02":{"online":1,"ip":"10.10.0.2"}}}))
    def path(w,n): return next((f for f in (P/"nodes").glob(f"*/*/{n}.conf")),None)
    def conf(w,n,text,node="node-01"): (P/"nodes"/node/("lxc" if "rootfs" in text else "qemu-server")/f"{n}.conf").write_text(text)
    def keep(w): w.was={f:f.read_text() for f in (P/"nodes").glob("*/*/*.conf")}
    def same(w): return {f:f.read_text() for f in (P/"nodes").glob("*/*/*.conf")}==w.was
    def shut(w): return not w.puts and not w.nets and not M.door_lines() and not w.timers and not list((T/"node").glob("*")) and not (P/"nightshift-doors/busy").exists()
    def did(w,rx): return [c for c in w.ran if re.search(rx,c)]
    def real(w,a,data=None):
        """What only reads or writes files on a node really runs, in a folder of its own."""
        q=subprocess.run([x.replace("/run/nightshift-gateway",f"{T}/node/nightshift-gateway") for x in a],input=data,capture_output=True,text=True); return R(q.returncode,q.stdout,q.stderr)
    def run(w,node,a,data=None):
        c=" ".join(a)
        if node in w.down: return R(255,"","no route to host")
        w.hook(c)
        with w.lock: w.ran.append(f"{node}: {c}"); w.after=""; r=w.do(node,a,c,data); then=w.after
        if then: w.hook(then)           # without the lock: whoever keeps an eye on it goes on
        return r
    def do(w,node,a,c,data):
        if a[0]=="sh" and "VERSION = " in a[2]: return R(0,"none\n")
        if a[:2] in(["pct","exec"],["qm","guest"]):
            if a[2]=="cmd": return R(0,json.dumps({"id":w.os,"pretty-name":w.os}) if a[4]=="get-osinfo" else "")
            n=int(a[2] if a[0]=="pct" else a[3])
            if w.silent(n,a[a.index("--")+1:]): return R(255,"","QEMU guest agent is not running")
            rc,out=w.guest(n,a[a.index("--")+1:]); return R(rc,out) if a[0]=="pct" else R(0,json.dumps({"exited":1,"exitcode":rc,"out-data":out}))
        if a[0]=="pvesh":
            if a[2]=="/cluster/resources": return R(0,json.dumps([{"vmid":int(f.stem),"type":"lxc" if f.parent.name=="lxc" else "qemu","node":f.parts[-3],"status":"running","name":re.search(r"name: (.*)",f.read_text())[1]} for f in sorted((P/"nodes").glob("*/*/*.conf"))]))
            return R(0,json.dumps(w.dumps if a[2].endswith("/tasks") else w.jobs if a[2]=="/cluster/backup" else []))
        if a[0]=="qm" and a[1]=="set": return w.set(node,a)
        if a[:2]==["qm","start"]:
            if w.starts: return R(w.starts,"","no such file")
            w.on.add(int(a[2])); return R(0)
        if a[0]=="grep": return R(0 if node in w.nested else 1)
        if a[:2]==["qm","status"]: return R(0,f"status: running\nuptime: {w.alive}\n" if int(a[2]) in w.on else "status: stopped\n")
        if a[0] in("qm","pct"): return R(0,"status: running")
        if a[0]=="perl":
            n,card=int(a[3]),a[4]; f=w.path(n); x=f.read_text()
            if not w.pledge: return R(2,"","Can't locate object method")
            head,_,rest=x.partition("\n["); f.write_text(head.rstrip("\n")+f"\n\n[PENDING]\ndelete: {card}\n"+(("\n["+rest) if rest else "")); return R(0)
        if a[0] in("touch","rm"): return w.real(a)
        if a[0]=="sh" and "flock" in a[2]:
            if w.slow: b,w.slow=w.slow,None; w.set(node,b)          # only now Proxmox is done with it
            return R(0)
        if a[0]!="sh": return R(0)
        s=a[2]
        if s.startswith("echo up="): return R(0,f"up={w.up}\nnow={int(time.time())}\nguests={w.guests}\nstatus: {'running' if int(a[-1]) in w.on else 'stopped'}\neof=\n")
        if "stat -c %Y" in s or "touch" in s or "echo at=" in s: return w.real(a)
        if "wc -c" in s: return R(0,str(len(data.encode())))
        if "nightshift-doors" in c or "nightshift-door" in c and "cksum" in s:
            if "cksum" in s: return R(0 if node in w.timers else 1)
            if "disable" in s: w.timers.discard(node)
            elif "enable" in s: w.timers.add(node)
            return R(0)
        if s.startswith("ls /sys/class/net"): return R(0,"lo\nvmbr0\n"+"".join(f"ns{x}\nns{x}-gw0\n" for (o,x) in w.nets if o==node)+"eof=\n")
        if s.startswith("lxc-info"): return R(0,w.pid+"\n")
        m=re.search(r"nightshift-gateway-(door\d+)|nsdoor(\d+)",s); net=m and (m[1] or "door"+m[2])
        if "_gateway" in s:
            if not w.gate: return R(1,"","")
            w.nets[node,net]=s; return R(0)
        if "ip netns add" in s: w.nets[node,net]="made"; return R(0)
        if "ip netns del" in s: w.nets.pop((node,net),None); return R(0,"eof=")
        if "rules=" in s:
            taps=[f"tap{f.stem}i{m[1]}" for f in (P/"nodes"/node/"qemu-server").glob("*.conf") for m in re.finditer(rf"(?m)^net(\d+): .*bridge=ns{net}\b",f.read_text().split("\n[")[0])]; return R(0,w.look(net,taps))
        if "link set" in s and "down" in s: w.nets[node,net]="cut"; return R(0)
        if s.startswith("systemctl is-active"): return R(0,"active" if (node,net) in w.nets else "inactive")
        if ".came" in s: return R(0,json.dumps({"deb.debian.org":2500000}))
        if s.startswith("cat /run/nightshift-gateway"): return R(0,"ready\nport 40123\n"+"\n".join(w.asked)+"\n") if (node,net) in w.nets else R(1)
        return R(0)
    def look(w,net,taps):
        b=f"ns{net}"; v={"ipv6/conf/{}/disable_ipv6":"1","ipv4/conf/{}/forwarding":"0","ipv4/conf/{}/arp_ignore":"8","ipv4/conf/{}/rp_filter":"1"}
        return "".join("".join(f"{k.format(i)}={x}\n" for k,x in v.items())+"address=0\n" for i in(b,b+"-gw0"))+f"ports={b}-gw0 {' '.join(taps)}{w.flaw}\ninside=eth0 lo 0\n"+"".join(f"at={x} {b}\n" for x in taps)+f"gateway=active\nrules=\ntable inet nightshift_{net} {{\n\tchain in {{\n\t\ttype filter hook input priority -200; policy accept;\n\t\tiifname \"{b}\" counter packets 0 bytes 0 drop\n\t}}\n\tchain through {{\n\t\ttype filter hook forward priority -200; policy accept;\n\t\tiifname \"{b}\" oifname \"{b}\" accept\n\t\tiifname \"{b}\" counter packets 0 bytes 0 drop\n\t\toifname \"{b}\" drop\n\t}}\n}}\neof=\n"
    def set(w,node,a):
        n=int(a[2]); f=w.path(n); raw=f.read_text() if f else ""; o=dict(zip(a[3::2],a[4::2]))
        if not f or f.parts[-3]!=node: return R(2,"","does not exist")
        if not json.loads((P/".members").read_text())["cluster"]["quorate"]: return R(1,"","cluster not ready - no quorum?")
        if o.get("--digest") not in(None,hashlib.sha1(raw.encode()).hexdigest()): return R(1,"","detected modified configuration - file changed by other user? Try again.")
        lock=re.search(r"(?m)^lock: (.*)",raw.split("\n[")[0])
        if lock and "--skiplock" not in o: return R(1,"",f"VM is locked ({lock[1]})")
        head,_,rest=raw.partition("\n["); rest="\n["+rest if rest else ""
        if "--delete" in o:
            k=o["--delete"]
            if w.holds: return R(1,"","error unplugging device")
            head=re.sub(rf"(?m)^{k}: .*\n","",head+"\n").rstrip("\n")+"\n"; rest=re.sub(rf"\n\[PENDING\]\n(delete: {k}|{k}: .*)\n","",rest)
        elif w.stuck:       # added to a running VM in vain: Proxmox keeps it for the next start
            k=next(x for x in o if x.startswith("--net")); w.stuck=False; f.write_text(head.rstrip("\n")+f"\n\n[PENDING]\n{k[2:]}: {o[k]}\n"+rest); return R(255,"","400 Parameter verification failed.\nnet1: hotplug problem - error on hotplug device 'net1'\nqm set <vmid> [OPTIONS]\n")
        else:
            k=next(x for x in o if x.startswith("--net")); head=re.sub(rf"(?m)^{k[2:]}: .*\n","",head); head="\n".join(sorted([*head.strip("\n").split("\n"),f"{k[2:]}: {o[k]}"]))+"\n"
        f.write_text(head+rest); return R(0)
    def guest(w,n,a):
        if a[0]=="sh" and a[1]=="-c": return 0,""
        if len(a)<3 or a[1]!=M.AGENT: return 1,""
        v=a[2]
        if v=="probe": return 0,f"family={w.os}\nos={w.os}\nver=13\npretty={w.os} 13\n"
        if v=="sources": return 0,"".join(f"src={u}\n" for u in w.src)+"eof=1\n"
        if v=="door":
            if a[3]=="before": w.puts.add(n)
            d={"state":"1","ok":"1","reach":"1",**w.inside(n,a[3])}
            if a[3]=="out" and "left" not in d: w.puts.discard(n)
            return 0,"".join(f"{k}={x}\n" for k,x in d.items())
        if v=="start":
            w.job=next(x[3:] for x in a if x.startswith("id=")); w.ids=getattr(w,"ids",{}); w.ids[n]=w.job; w.started.append((n,a[3],a[4:])); w.open_while.append((sorted(w.nets),w.path(n).read_text())); w.after=f"UPDATE {n}"; return 0,""
        if v=="poll": return 0,f"id={w.ids[n]}\nstate=done\nresult={w.answer[0]}\ninst=3\nmsg={w.answer[1]}\nlog=\n"
        if v=="packs": return 0,"r=\nd=\neof=1\n"
        if v=="software": return 0,"eof=1\n"
        return 0,""
W=None; M.Node.run=lambda self,a,data=None,timeout=60,on_line=None: W.run(self.name,list(a),data)
ON={"101":{"gateway":True},"201":{"gateway":True}}
def go(*who,mode="check",machines=ON,**k):
    """A whole run, the way it goes. Returns the machines by number."""
    d=T/"log"/M.new_run(); d.mkdir(parents=True)
    c={**M.DEFAULTS,"language":"nl","machines":machines,"no_safety_net":"continue","lock_wait":"1s","retries":0,**k}
    (d/"plan.json").write_text(json.dumps({"cfg":c,"mode":mode,"targets":list(who),"not":[],"title":"x"})); w=M.Worker(d)
    with quiet(): w.main()
    go.log={j.d["key"]:(d/f"{j.d['key']}.log").read_text() if (d/f"{j.d['key']}.log").exists() else "" for j in w.jobs}; go.all=(d/"run.log").read_text() if (d/"run.log").exists() else ""
    return {j.d["key"]:j.d for j in w.jobs}

W=World(); d=go("101","102","201","202")
S={n:(m,a) for n,m,a in W.started}
t("a container and a VM: checked, through the host, and the result says so",all(d[k]["result"]=="ok" and d[k]["msg"].endswith(", via de host") for k in("101","201")),(d,go.log))
t("the others do not notice anything",all("via de host" not in d[k]["msg"] and not any(x.startswith("proxy=") for x in S[int(k)][1]) for k in("102","202")),(d,S))
t("container: inside, on a free port, and nothing is added to it","proxy=http://127.0.0.1:40123" in S[101][1] and not W.did("(pct|qm) set 101") and any("box=4711:101" in c for c in W.ran),S[101])
t("VM: a card of its own on a net of its own","proxy=http://169.254.78.1:3142" in S[201][1] and re.search(r"(?m)^net1: virtio=02:4E:53(:[0-9A-F]{2}){3},bridge=nsdoor\d+$",next(c for n,c in W.open_while if "db01" in c)),W.open_while)
t("that card is marked to go at the next start before anything happens in the VM","[PENDING]\ndelete: net1" in next(c for n,c in W.open_while if "db01" in c) and next(i for i,c in enumerate(W.ran) if "perl" in c)<next(i for i,c in enumerate(W.ran) if "door in" in c))
t("only the sources of the machine are on the list",all(re.search(r"\.log deb\.debian\.org security\.debian\.org\b",c) for c in W.did("_gateway")) and len(W.did("_gateway"))==2,W.did("_gateway"))
t("afterwards nothing is left, and no machine changed",W.shut() and W.same(),(W.nets,M.door_lines(),W.timers,list((T/"node").glob("*"))))
t("the log tells what went through","doorgelaten: deb.debian.org (2.5 MB)" in go.log["101"] and "alleen naar: deb.debian.org" in go.log["201"],go.log["101"])
W=World(); d=go("101",mode="run"); t("updating: closed and opened again around a snapshot or backup",[x[1] for x in W.started] in (["update"],["check","update"]) and d["101"]["msg"].endswith("via de host") and W.shut(),(d,W.started))
W=World(); d=go("201",mode="repair"); t("repairing too",W.started[-1][1]=="repair" and any(x.startswith("proxy=") for x in W.started[-1][2]) and W.shut() and W.same(),W.started)
W=World(); d=go("101",extras=["docker","apps"]); t("Docker and apps: said beforehand, and not asked for","extras=" in W.started[0][2] and any("gaat niet via de host: docker, apps" in x for x in d["101"]["warnings"]),d)
# parallel
W=World(); d=go("101","102","201","202",machines={k:{"gateway":True} for k in("101","102","201","202")}); nets=[re.search(r"nightshift-gateway-(door\d+)",c)[1] for c in W.did("_gateway")]
t("four at once: every machine its own net and its own list",len(set(nets))==4 and all(x["result"]=="ok" for x in d.values()) and W.shut() and W.same(),(nets,d))

# ---------- refused, with the reason, and before anything is made
def refused(name,word,who="201",cf=None,**k):
    global W
    W=World(**{a:b for a,b in k.items()});
    if cf: W.conf(int(who),cf); W.keep()
    d=go(who)[who]; made=W.did("type bridge|_gateway|qm set")
    t(f"refused: {name}",d["result"]=="skipped" and word in d["msg"] and "via de host: " in d["msg"] and not made and W.same() and W.shut() and not W.started,(d,made,go.log,W.nets,M.door_lines()))
refused("hotplug of the network is off","hotplug voor het netwerk",cf="hotplug: disk,usb\n"+VM); refused("hotplug is off altogether","hotplug voor het netwerk",cf="hotplug: 0\n"+VM)
refused("cloud-init on the fly","cloud-init",cf="hotplug: network,cloudinit\nide2: local:vm-201-cloudinit,media=cdrom\n"+VM)
refused("a card of ours that came back with a backup","tijdelijke netwerkkaart in (net1)",cf="net1: virtio=02:4E:53:00:00:09,bridge=nsdoor1\n"+VM)
refused("a change that waits","wacht in Proxmox",cf=VM.replace("\n[before]","\n[PENDING]\nnet0: virtio=BC:24:11:AA:BB:01,bridge=vmbr9\n\n[before]"))
refused("a backup is busy","backup",dumps=[{"type":"vzdump","id":""}]); refused("a backup begins soon","tien minuten",jobs=[{"all":1,"enabled":1,"next-run":int(time.time())+300}])
refused("a list of servers instead of an address","baseurl","101",src=["mirrors:https://mirrors.example/x"]); refused("a source inside","10.10.0.9:3142","101",src=["http://10.10.0.9:3142/debian"]); refused("no source at all","geen bronnen","101",src=["cdrom:[Debian]/"])
refused("Windows","Windows",os="mswindows"); refused("Home Assistant","Home Assistant",os="haos")
W=World(jobs=[{"all":1,"enabled":1,"next-run":int(time.time())+300,"exclude":"201"},{"vmid":"101,301","enabled":1,"next-run":int(time.time())+300},{"all":1,"enabled":0,"next-run":int(time.time())+300}],dumps=[{"type":"vzdump","id":"101"}]); d=go("201"); t("a backup of other machines is no reason",d["201"]["result"]=="ok",d)
W=World(jobs=[{"all":1,"next-run":int(time.time())+60}],dumps=[{"type":"vzdump","id":""}]); d=go("101"); t("nor for a container, that gets no card",d["101"]["result"]=="ok",d)
W=World(); W.quorum(0); d=go("101"); t("without quorum nothing is opened",d["101"]["result"]=="skipped" and "quorum" in d["101"]["msg"] and not W.did("_gateway"),d)
W=World(src=["http://10.10.0.9:3142/debian"]); d=go("101",gateway_sources=["10.10.0.9:3142"]); t("a source inside that somebody chose, on that port only",d["101"]["result"]=="ok" and any(c.split(" && ")[0].endswith(" 10.10.0.9:3142") for c in W.did("_gateway")),(d,W.did("_gateway")))
W=World(); go("101"); W.src.append("https://evil.example/x"); W.started.clear(); d=go("101"); t("a source that somebody inside added is no way out","nieuwe bron" in d["101"]["msg"] and "evil.example" in d["101"]["msg"] and not W.started,d)
M.door_known({}); d=go("101"); t("until it was turned off and on again",d["101"]["result"]=="ok",d)
W=World(); f=M.DOORS/"sources.json"; f.parent.mkdir(exist_ok=True); f.write_text('{"102":{"names":["a.example"],"marks":[]}}'); wa=M.write_atomic; mine={"101":{"gateway":True}}; second=[]
def agree():
    with M.door_lock(M.members()): M.door_known(mine,{"101":{"names":["deb.debian.org"],"marks":[]}})
def between(*a):        # the settings are being saved, and right now another run has agreed to the sources of its machine
    if a[0]==f and not second: second.append(threading.Thread(target=agree,daemon=True)); second[0].start(); second[0].join(1)
    return wa(*a)
M.write_atomic=between; sw,M.settings_write=M.settings_write,lambda change: ({},{"machines":mine})
try: M.door_set("102",False)
finally: M.write_atomic,M.settings_write=wa,sw
second[0].join(20); t("settings saved while a run agrees to sources: what was agreed stays",sorted(json.loads(f.read_text()))==["101"],f.read_text())

# ---------- in the middle of opening: whatever is not certain is taken away again
def undone(name,word,who="201",**k):
    global W
    W=World(**k); d=go(who)[who]; t(f"undone: {name}",d["result"]=="skipped" and word in d["msg"] and W.same() and W.shut() and not W.started,(d,W.nets,M.door_lines(),W.path(int(who)).read_text(),go.log))
undone("Proxmox does not remember that the card has to go","onthoudt niet",pledge=False)
undone("the VM does not see the card","ziet de tijdelijke",inside=lambda n,x: {"no":"card"} if x=="in" else {})
undone("the card does not go in, and Proxmox keeps it for the next start","kan er niet in: net1: hotplug problem - error on hotplug device 'net1'",stuck=True)
said=lambda text,out="": R(255,out,text).error
t("what Proxmox says is told, not how the command is used",said("400 Parameter verification failed.\nnet1: hotplug problem - error on hotplug device 'net1'\n\nqm set <vmid> [OPTIONS]\n")=="net1: hotplug problem - error on hotplug device 'net1'"
  and said("400 not enough arguments\npct exec <vmid> [<extra-args>] [OPTIONS]\n")=="400 not enough arguments" and said("","400 Parameter verification failed.\nvmid: x\nnode: y\npvesh get <api_path> [OPTIONS] [FORMAT_OPTIONS]\n")=="vmid: x; node: y"
  and said("ERROR: unknown command 'qm x'\nUSAGE: qm <COMMAND> [ARGS] [OPTIONS]\n")=="ERROR: unknown command 'qm x'" and said("Unknown option: digest\n400 unable to parse option\nqm set <vmid> [OPTIONS]\n")=="400 unable to parse option")
t("an error that ends in another way is told as before",said("qm set <vmid> [OPTIONS]\n")=="qm set <vmid> [OPTIONS]" and said("a\nVM 201 is locked (backup)\n")=="VM 201 is locked (backup)" and said("qm set <vmid> [OPTIONS]\nVM is locked")=="VM is locked" and said("400 Parameter verification failed.\nqm set <vmid> [OPTIONS]")=="400 Parameter verification failed." and said("")=="foutcode 255")
def lost(c):
    if c.startswith("qm set 201 --net1"): W.slow=c.split(); raise M.Fail("geen antwoord")
W=World(hook=lost); d=go("201")["201"]; t("undone: adding the card takes longer than we wait: it is waited for, and taken away",d["result"]=="skipped" and W.did("flock") and W.did("qm set 201 --delete net1") and W.same() and W.shut(),(d,W.path(201).read_text()))
undone("a firewall in the VM","firewall",inside=lambda n,x: {"reach":"0"} if x=="in" else {})
undone("something in the VM sets it up","zelf instellen",inside=lambda n,x: {"no":"route"} if x=="in" else {})
undone("the network of the VM changes by it","veranderde het netwerk",inside=lambda n,x: {"state":"2"} if x=="in" else {})
undone("something else hangs on the net","niet zeker gesloten",flaw=" tap101i0"); undone("the gateway does not start in the container","start niet","101",gate=False)
def meddle(c):
    if c.startswith("qm guest exec 201") and "door before" in c: f=W.path(201); f.write_text(f.read_text().replace("memory: 2048","memory: 4096",1))
W=World(hook=meddle); d=go("201"); t("somebody changes the VM at that very moment: that change stays, and the update goes on or not",
  "memory: 4096" in W.path(201).read_text() and "nsdoor" not in W.path(201).read_text() and W.shut(),d)
def late(c):
    if c.startswith("qm set 201 --net1"): f=W.path(201); f.write_text(f.read_text().replace("memory: 2048","memory: 4096",1))
W=World(hook=late); d=go("201")["201"]; t("and between looking and adding: no card, that change stays",d["result"]=="skipped" and W.path(201).read_text()==VM.replace("2048","4096") and W.shut() and not W.started,d)

# ---------- taking away: only ever the very card from the journal
MAC="02:4E:53:12:34:56"; LINE={"id":201,"kind":"vm","node":"node-01","net":"door1","mark":"ab"*16,"at":time.time()-9999,"by":["node-01",999999,"never"],"card":"net1","mac":MAC}
OURS=f"net1: virtio={MAC},bridge=nsdoor1\n"
def left(cf=OURS+VM,line=LINE,node="node-01",**k):
    """A way out that stayed open, and then the timer."""
    global W
    W=World(**k); W.conf(201,cf,node)
    if node!="node-01": (P/"nodes/node-01/qemu-server/201.conf").unlink()
    W.nets["node-01","door1"]="made"; W.timers.add("node-01"); (P/"nightshift-doors").mkdir(exist_ok=True); (P/"nightshift-doors/201.json").write_text(json.dumps({**LINE,**line})); (P/"nightshift-doors/sources.json").write_text("{}")
    return tick()
def tick():
    with quiet(): M.cmd_doors([])
    return W.path(201).read_text() if W.path(201) else ""
t("left open: the timer takes away the card, the network, the line and itself",left()==VM and W.shut(),(W.path(201).read_text(),W.nets,W.timers))
t("and then lets the VM forget that card, only that one",len(W.did("guest exec 201"))==len(W.did(f"guest exec 201 .*door out {MAC} "))==1 and next(i for i,c in enumerate(W.ran) if "door out" in c)>next(i for i,c in enumerate(W.ran) if "qm set" in c),W.ran)
for name,cf in {"another address":"net1: virtio=BC:24:11:00:00:01,bridge=nsdoor1\n"+VM,"another network":f"net1: virtio={MAC},bridge=vmbr1\n"+VM,"another net of ours":f"net1: virtio={MAC},bridge=nsdoor11\n"+VM,"another place":f"net2: virtio={MAC},bridge=nsdoor1\n"+VM,
    "an address that only begins the same":"net1: virtio=02:4E:53:00:00:01,bridge=nsdoor1\n"+VM,"ours waits, but another card has that name":VM.replace("\nostype","\nnet1: virtio=BC:24:11:00:00:01,bridge=vmbr1\nostype",1).replace("\n[before]",f"\n[PENDING]\n{OURS}\n[before]"),"no card, but one in a snapshot":VM.replace("net1: virtio=BC:24:11:AA:BB:02,bridge=vmbr2",OURS.strip()),"nothing at all":VM}.items():
    got=left(cf); t(f"not ours, stays as it is: {name}",got==cf and not W.did("qm set") and W.did("guest exec")==W.did(f"door out {MAC}"),got)
for name,bad in {"a card that is no card":{"card":"scsi0"},"an address of somebody else":{"mac":"BC:24:11:AA:BB:01","card":"net0"},"another net":{"net":"probe"},"a path":{"net":"door1;reboot"},"another number":{"id":202},"no number":{"id":"201"}}.items():
    got=left(line=bad); t(f"a line that is not right is no line: {name}",got==OURS+VM and not W.did("qm set"),got)
got=left(node="node-02"); t("the VM lives on another node now: there",got==VM and W.did("node-02: qm set 201 --delete net1") and W.shut(),W.ran)
got=left(cf="lock: backup\n"+OURS+VM); t("during a backup the card goes all the same",got=="lock: backup\n"+VM and W.did("skiplock") and W.shut(),got)
got=left(cf="lock: migrate\n"+OURS+VM); t("during a migration it waits, but the network is gone",got=="lock: migrate\n"+OURS+VM and not W.nets and 201 in M.door_lines() and W.timers,(got,W.nets))
W.conf(201,OURS+VM); t("and the next time it goes",tick()==VM and W.shut())
got=left(holds=True); t("a VM that does not let go: the network is gone, and it is tried again",OURS in got and not W.nets and W.timers and 201 in M.door_lines()); W.holds=False; t("until it does",tick()==VM and W.shut())
W=World(); W.conf(201,OURS+VM); W.nets["node-01","door1"]="made"; W.timers.add("node-01"); (P/"nightshift-doors").mkdir(exist_ok=True); (P/"nightshift-doors/201.json").write_text(json.dumps(LINE)); W.quorum(0); got=tick()
t("without quorum: the network goes at once, the card once there is quorum",not W.nets and OURS in got and 201 in M.door_lines() and W.timers,(W.nets,got)); W.quorum(1); t("and then it does",tick()==VM and W.shut())
got=left(cf=""); (P/"nodes/node-01/qemu-server/201.conf").unlink(missing_ok=True); tick(); t("the VM does not exist any more: the rest is cleaned up",W.shut(),(W.nets,M.door_lines()))
W=World(); W.nets["node-01","door7"]="made"; W.timers.add("node-01"); tick(); t("a network that nobody knows: gone",W.shut() and W.same(),W.nets)
# the power went between adding the card and marking it: the VM does not start with it, so whoever takes the card away turns it on again
SENT=[]; M.notify=lambda dest,st,text=None,head="": SENT.append((head,text))
def dark(cf="onboot: 1\n"+OURS+VM,on=False,**k):
    """The host is back since a minute, and then the timer."""
    SENT.clear(); up=k.pop("up",60); return left(cf,on={101,102,202}|({201} if on else set()),up=up,**k)
START=lambda: [c for c in W.ran if "qm start" in c]
got=dark(); t("power gone before the card was marked: the card goes, then the VM is turned on, and somebody hears it",got=="onboot: 1\n"+VM and START()==["node-01: qm start 201"] and 201 in W.on and W.shut() and len(SENT)==1 and "db01" in SENT[0][1] and "weer aangezet" in SENT[0][1]
  and next(i for i,c in enumerate(W.ran) if "--delete net1" in c)<next(i for i,c in enumerate(W.ran) if "qm start" in c),(W.ran,SENT))
dark(starts=1); t("it does not start: that is told",W.shut() and len(SENT)==1 and "gaat niet aan" in SENT[0][1],SENT)
for name,k in {"it is not meant to start by itself":{"cf":OURS+VM},"it is on":{"on":True},"the host did not go down since: somebody turned it off":{"up":10**7},"the card was marked, so Proxmox starts it":{"cf":"onboot: 1\n"+OURS+VM.replace("\n[before]","\n[PENDING]\ndelete: net1\n\n[before]")}}.items():
    dark(**k); t(f"not turned on: {name}",not START() and not SENT and W.shut() and "nsdoor" not in W.path(201).read_text(),(W.ran[-6:],SENT))
dark(guests="activating"); a=(START(),201 in M.door_lines(),bool(W.timers),bool(W.nets)); W.guests="active"; tick(); t("Proxmox is still starting machines: its turn may come, so later",a==([],True,True,False) and len(START())==1 and W.shut(),(a,W.ran[-6:]))
dark(guests="activating"); W.guests="active"; W.on.add(201); tick(); t("and when it did come, there is nothing to do",not START() and not SENT and W.shut(),SENT)
W=World(); (P/"ha").mkdir(); (P/"ha/resources.cfg").write_text("vm: 201\n\tstate started\n"); H=(P/"ha/resources.cfg").read_text(); old=World.__init__; World.__init__=lambda w,**k: (old(w,**k),(P/"ha").mkdir(),(P/"ha/resources.cfg").write_text(H))[0]
dark(); World.__init__=old; t("one that is in HA is not touched, only told",not START() and len(SENT)==1 and "HA" in SENT[0][1] and W.shut(),SENT)
# closing: the way out goes first, whatever happens to the rest
def nolock(c):
    if c.startswith("UPDATE"): M.door_lock=lambda *a: (_ for _ in ()).throw(M.Fail("cluster heeft geen quorum"))
W=World(hook=nolock); real=M.door_lock; d=go("101"); M.door_lock=real; t("the quorum is gone by the end: the way out is closed all the same",not W.nets and d["101"]["result"]=="ok" and 101 in M.door_lines(),(W.nets,d))
a=json.loads((P/"nightshift-doors/101.json").read_text()); (P/"nightshift-doors/101.json").write_text(json.dumps({**a,"by":["node-01",999999,"never"]})); tick(); t("and the timer does the rest once it is back",W.shut())
# what the VM was told about the card is gone when we say it is done, and not a moment later
ASKED=lambda x: [c for c in W.ran if f"door {x}" in c]
W=World(); d=go("201")["201"]; t("done is only said after the VM, without that card, answered that nothing of it is left",d["result"]=="ok" and W.shut() and next(i for i,c in enumerate(W.ran) if "--delete net1" in c)<max(i for i,c in enumerate(W.ran) if "door out" in c),W.ran[-9:])
n=[3]
def slowly(n_,x): n[0]-=x=="out"; return {"left":"1"} if x=="out" and n[0]>0 else {}
W=World(inside=slowly); d=go("201")["201"]; t("udev is not done with it yet: asked again until it is gone",d["result"]=="ok" and W.shut() and not d["warnings"] and len(ASKED("out"))>=3,(d,ASKED("out")))
W=World(inside=lambda n,x: {"left":"1"} if x=="out" else {}); d=go("201")["201"]; t("something stays: said, not called done, and the network is gone all the same",d["result"]=="ok" and any("nog niet alles is weg: in de VM staat nog een instelling" in x for x in d["warnings"]) and 201 in M.door_lines() and W.timers and not W.nets and W.same(),(d,W.nets))
W.inside=lambda n,x: {}; tick(); t("the timer goes on until the VM says so",W.shut(),(M.door_lines(),W.puts))
def quiet_from(what):
    """The guest agent is silent from this question on, for good."""
    on=[0]
    def f(n,a): on[0]|=a[2:4]==["door",what]; return bool(on[0])
    return f
W=World(silent=quiet_from("in")); d=go("201")["201"]; t("the agent falls silent once the card is there: skipped, the way out is closed, and it is told that something waits",d["result"]=="skipped" and "geeft geen antwoord: QEMU guest agent is not running" in d["msg"] and any("nog niet alles is weg: de VM geeft geen antwoord" in x for x in d["warnings"])
  and not W.nets and W.same() and not W.started and 201 in M.door_lines() and W.timers and W.puts=={201},(d,W.nets,M.door_lines()))
tick(); a=201 in M.door_lines(); W.silent=lambda n,a: False; tick(); t("the timer waits for an answer, and then all of it is gone",a and W.shut(),(a,M.door_lines()))
for name,k in {"the VM went off":{"on":{101}},"the VM started again":{"alive":5}}.items():
    W=World(silent=quiet_from("in")); go("201"); a=201 in M.door_lines(); W.puts.clear(); [setattr(W,x,y) for x,y in k.items()]
    if "alive" in k: f=P/"nightshift-doors/201.json"; f.write_text(json.dumps({**json.loads(f.read_text()),"at":time.time()-600}))
    tick(); t(f"nothing of it is on a disk, so no answer is needed when {name}",a and W.shut(),(a,M.door_lines()))
for what in("before","in"):
    n=[3]
    def hiccup(k_,a): n[0]-=a[2:4]==["door",what]; return a[2:4]==["door",what] and n[0]>0
    W=World(silent=hiccup); d=go("201")["201"]; t(f"an agent that is silent for a moment ({what}) is asked again, and the update goes on",d["result"]=="ok" and "via de host" in d["msg"] and not d["warnings"] and W.shut() and W.same(),(d,go.log))
# a slow VM gets more time, and only that one
def room(cf=VM,**k):
    global W
    W=World(**k); W.conf(201,cf); W.keep(); a=time.time(); real=M.Door.inside; W.silent=quiet_from("before"); go("201"); return len(ASKED("before"))
a,b,c=room(),room(cf="kvm: 0\n"+VM),room(nested={"node-01"}); t("without hardware help, or on a node that is a virtual machine itself: asked four times as long",a>5 and min(b,c)>2*a,(a,b,c))
t("nothing changes on another node",room(nested={"node-02"})<2*a)
W=World(nested={"node-01"}); limit=[]; real=M.Node.run; M.Node.run=lambda self,a,data=None,timeout=60,on_line=None: (limit.append(timeout) if "door" in a else 0,real(self,a,data,timeout,on_line))[1]; go("201"); M.Node.run=real; t("every question about it may take longer too",set(limit)>={260,100},limit)
# a clone from during an update has an address of its own
CLONE="net1: virtio=BC:24:11:77:88:99,bridge=nsdoor1\n"+VM
refused("a card on our net with another address, from a clone","tijdelijke netwerkkaart in (net1)",cf=CLONE)
t("that one is only told, never taken away",M.door_cards(M.conf_parts(CLONE)[""])==["net1"] and M.stray_cards(M.conf_parts(CLONE)[""])==[] and left(CLONE)==CLONE and not W.did("qm set"))
# a number is given out again
W=World(); go("101"); f=W.path(101); f.write_text(CT.replace("AA:BB:CC","00:00:01")); W.started.clear(); d=go("101"); t("another machine with this number: what was agreed is not for that one","andere machine" in d["101"]["msg"] and not W.started and not W.did("_gateway")[1:],d)
M.door_known({}); d=go("101"); t("until somebody agrees",d["101"]["result"]=="ok",d)
# what still lives is left alone
me=subprocess.run(["sh","-c",f"echo {M.process_begin(os.getpid())}"],stdout=subprocess.PIPE,text=True).stdout.strip()
def alive(age):
    global W
    W=World(); W.conf(201,OURS+VM); W.nets["node-01","door1"]="made"; W.timers.add("node-01"); (P/"nightshift-doors").mkdir(exist_ok=True); (P/"nightshift-doors/201.json").write_text(json.dumps({**LINE,"by":["node-01",os.getpid(),me]})); f=T/"node/nightshift-gateway-door1.lease"; f.write_text(""); os.utime(f,(time.time()-age,)*2); return tick()
t("an update that is going on is left alone",OURS in alive(30) and W.nets and W.timers and not W.did("qm set")); t("one without a sign of life for more than five minutes is not",alive(400)==VM and W.shut())
W=World(); W.conf(201,OURS+VM); (P/"nightshift-doors").mkdir(exist_ok=True); (P/"nightshift-doors/201.json").write_text(json.dumps(LINE)); W.nets["node-01","door1"]="made"; d=go("102"); t("the next run closes what stayed open as well",W.path(201).read_text()==VM and not W.nets and not M.door_lines(),go.all)
# in the middle of the update
def middle(what,who="201"):
    global W
    W=World(); W.hook=lambda c: what() if c.startswith("UPDATE") else None; return go(who)[who]
def snap(): f=W.path(201); f.write_text(f.read_text().replace("\n[before]",f"\n[mine]\n{re.search('(?m)^net1: .*',f.read_text())[0]}\nsnaptime: 1700000001\n\n[before]"))
d=middle(snap); t("a snapshot in the middle: the machine is as before, and somebody hears that the card is in there",d["result"]=="ok" and any("snapshot mine" in x for x in d["warnings"]) and "nsdoor" not in W.path(201).read_text().split("\n[")[0] and W.shut(),d)
def backup(): f=W.path(201); f.write_text("lock: backup\n"+f.read_text()); time.sleep(1)
d=middle(backup); t("a backup in the middle: told, and the card goes",d["result"]=="ok" and any("begon een backup" in x for x in d["warnings"]) and "nsdoor" not in W.path(201).read_text() and W.shut(),(d,W.path(201).read_text()))
def stolen(): W.nets.clear(); (P/"nightshift-doors/201.json").unlink(); W.conf(201,VM)
d=middle(stolen); t("cleaned up by somebody else in the middle: no harm",d["result"]=="ok" and W.shut() and W.same(),d)
def stray(): 
    W.flaw=" tap102i0"; end=time.time()+20
    while not W.did("ip link set nsdoor1 down") and time.time()<end: time.sleep(.05)
    time.sleep(.2)
d=middle(stray); t("something else on the net in the middle: shut at once",any("dichtgezet" in x for x in d["warnings"]) and W.did("ip link set nsdoor1 down") and W.shut(),(d,W.nets))
W=World(asked=["passed GET deb.debian.org","refused CONNECT evil.example not-on-the-list","refused - - x"],answer=("failed","upgrade mislukt")); d=go("101")["101"]; t("what was refused is named when it went wrong",any("evil.example" in x for x in d["warnings"]) and "geweigerd: evil.example (not-on-the-list)" in go.log["101"] and "via de host" not in d["msg"],(d,go.log))
# killed: a program that is really gone, and then the timer
r,w=os.pipe(); pid=os.fork()
if not pid:
    os.close(r); W=World(); W.hook=lambda c: (os.write(w,json.dumps([sorted(map(list,W.nets)),W.ran[-5:]],default=str).encode()),os.kill(os.getpid(),9)) if c.startswith("UPDATE") else None
    sys.stdout=sys.stderr=open(os.devnull,"w"); go("201"); os._exit(0)
os.close(w); said=json.loads(os.read(r,65536) or "null"); os.waitpid(pid,0)
keep={f:f.read_text() for f in (P/"nodes").rglob("*.conf")}; doors={f:f.read_text() for f in (P/"nightshift-doors").glob("*.json")}; W=World.__new__(World); q=World.__init__
now=(P/"nodes/node-01/qemu-server/201.conf").read_text(); t("killed halfway: the card is still there, marked to go at the next start","nsdoor1" in now and "[PENDING]\ndelete: net1" in now and M.door_lines(),now)
lines=dict(doors); q(W); (P/"nodes/node-01/qemu-server/201.conf").write_text(now); (P/"nightshift-doors").mkdir(exist_ok=True); [f.write_text(x) for f,x in lines.items()]; W.nets["node-01","door1"]="made"; W.timers.add("node-01")
t("and the timer takes it away: that program is gone",tick()==VM and W.shut(),(W.path(201).read_text(),W.nets,M.door_lines()))

# ---------- the settings, the command and what others get to see
bad=lambda **k: raised(M.check_config,{**M.DEFAULTS,**k})
t("settings: per machine of Proxmox only",not bad(machines={"101":{"gateway":True}}) and bad(gateway=True) and bad(machines={"ext:x":{"gateway":True}}) and bad(machines={"101":{"gateway":"yes"}}) and bad(gateway_sources=["apt.lan"]) and not bad(gateway_sources=["apt.lan:3142"]))
W=World(); F=M.config_files()[0]; F.write_text('# mine\nparallel = 3\n[machines.101]\nfix_keys = false\n')
def cmd(*a):
    o=io.StringIO()
    with contextlib.redirect_stdout(o): M.cmd_through_host(list(a))
    return o.getvalue()
o=cmd("101","on"); t("turned on for one machine, the rest of the settings stays",M.toml(F.read_text())=={"parallel":3,"machines":{"101":{"fix_keys":False,"gateway":True}}} and "# mine" in F.read_text() and "Docker" in o,F.read_text())
(P/"nightshift-doors").mkdir(exist_ok=True); M.door_known({"101":{"gateway":True}},{"101":{"names":["deb.debian.org"],"marks":[]}}); t("the list","web01" in cmd() and "deb.debian.org" in cmd(),cmd())
rows=M.machines([])[2]; t("the API and the central overview see it",{r["id"]:M.api_machine(r)["gateway"] for r in rows if r["id"]}=={101:True,102:False,201:False,202:False},rows)
cmd("101","off"); t("turned off: gone from the settings, and its sources forgotten",M.toml(F.read_text())["machines"]=={"101":{"fix_keys":False}} and M.read_json(P/"nightshift-doors/sources.json",{})=={})
W.conf(201,"hotplug: 0\n"+VM); t("a VM that cannot: said right away","hotplug" in raised(cmd,"201","on") and "201" not in F.read_text())
W.conf(201,OURS+VM); t("a card that came back with a backup is recognised, and no other",M.stray_cards(M.parse_conf(OURS+VM)[0])==["net1"] and M.stray_cards(M.parse_conf(VM+"net3: virtio=02:4E:53:00:00:01,bridge=vmbr0\nnet4: virtio=BC:24:11:00:00:01,bridge=nsdoor1\n")[0])==[])

# The checks of the scripts for a real Proxmox: what does not answer, or was skipped, is never good. Their own functions, against a machine that is not there
L=T/"lab"; HERE=os.path.dirname(os.path.abspath(__file__)); (L/"bin").mkdir(parents=True); (L/"root").mkdir()
for name,text in {"ping":'[ -e "$LAB/out" ]',"getent":'[ -e "$LAB/out" ]',"resolvectl":":","systemctl":"echo InvocationID=1","ls":"echo eth0","ip":"echo eth0","dpkg-query":'cat "$LAB/version"',"grep":'exec /usr/bin/grep "$@"',
  "timeout":'shift; case "$*" in *dev/tcp*) [ -e "$LAB/out" ] ;; *) exec "$@" ;; esac'}.items(): (L/"bin"/name).write_text("#!/bin/sh\n"+text+"\n"); (L/"bin"/name).chmod(0o755)
if not os.path.exists("/usr/bin/grep"): (L/"bin/grep").unlink()
FAKE="""LAB=%s; F=$LAB/pve; export LAB; bad=0; t0=0; void=
qm() { case $1 in status) echo 'status: running' ;; guest) case ${say:-} in silent) echo 'QEMU guest agent is not running' >&2; return 255 ;; slow) echo '{"pid":12}' ;; odd) echo 'no JSON'; return 0 ;; halves) echo '{"exitcode":0,"out-data":"3.25"}' ;;
  *) o=$(PATH=$LAB/bin:$PATH sh -c "${@: -1}" 2>&1); python3 -c 'import json,sys; print(json.dumps({"exitcode":int(sys.argv[1]),"exited":1,"out-data":sys.argv[2]}))' $? "$o" ;; esac ;; esac; }
pct() { return 1; }; journalctl() { :; }; find() { :; }; sleep() { :; }
"""%L
def lab(script,todo,**env):
    s=open(f"{HERE}/{script}").read(); own=s[s.index("say() {"):s.index("\n\nif [ ")]+"\n"+s[s.index("\ninv() {"):s.index("\ncontainer() {")]
    x=subprocess.run(["bash","-c",FAKE+own.replace("/root/real",f"{L}/root/real").replace("/root/seen",f"{L}/root/seen").replace("/root/mine",f"{L}/root/mine").replace("/proc/sys/kernel/random/boot_id",f"{L}/root/mine")+"\nleft() { :; }\n"+todo],capture_output=True,text=True,env={**os.environ,**env}); return x.stdout+x.stderr
(L/"pve/qemu-server").mkdir(parents=True); (L/"pve/qemu-server/201.conf").write_text(VM); (L/"root/mine").write_text("mine\n"); (L/"version").write_text("3.25\n"); G="real_gateway.sh"; codes=lambda *names: "; ".join(f"{n} 201 >/dev/null 2>&1; echo {n.split()[0]}=$?" for n in names)
got={k:lab(G,codes("closed","open_","new","still","mend"),say=k).split() for k in("silent","slow","odd","halves")}
t("scripts: a machine that does not answer is not closed, not open, not updated, not busy and not whole",all(set(x)=={"closed=98","open_=1","new=98","still=1","mend=98"} for x in got.values()),got)
shut=lab(G,codes("closed","open_","new")).split(); (L/"out").touch(); out=lab(G,codes("closed","open_")).split(); (L/"out").unlink(); (L/"version").write_text("3.0\n"); older=lab(G,codes("new")).split()
t("scripts: and one that does says what it is",(shut,out,older)==(["closed=0","open_=1","new=0"],["closed=1","open_=0"],["new=1"]),(shut,out,older))
real2=lambda script,k: lab(script,f"real 201 >{L}/root/real.old; answers() {{ :; }}; same 201 >/dev/null; echo same=$?",say=k).split()[-1]
t("scripts: two times no answer is not the same machine",[real2(x,k) for x in(G,"real_rehearse.sh") for k in("silent","")]==["same=1","same=0"]*2,[real2(x,k) for x in(G,"real_rehearse.sh") for k in("silent","")])
SKIP="21:03:07 [node-01] 201 db01: skipped: through the host: the VM does not answer: x\n 201    db01      node-01  vm      – skipped                    none         not through the host"
UP=" 201    db01      node-01  vm      ✔ 1 updated                  none         through the host"; ALL=" 201    db01      node-01  vm      ✔ up to date                 none         through the host"
def whole(table,after,**env):
    """A whole update of the script, of which the program says this table."""
    (L/"version").write_text("3.0\n"); (L/"table").write_text(table); return re.findall(r"(?m)^(ok|FAIL|void) ",lab(G,f'N() {{ cat {L}/table; echo {after} >{L}/version; }}; through 201 "it is updated"',**env))
t("scripts: an update is only good when it was one, and otherwise the rest says nothing",whole(UP,"3.25")==["ok"]*4 and whole(SKIP,"3.0")==whole(ALL,"3.0")==whole(UP,"3.0")==whole(SKIP,"3.25")==["FAIL","void","void","void"] and "ok" not in whole(SKIP,"3.0",say="silent"),
  [whole(UP,"3.25"),whole(SKIP,"3.0"),whole(ALL,"3.0"),whole(UP,"3.0"),whole(SKIP,"3.25"),whole(SKIP,"3.0",say="silent")])
def tried(code,text,want,must,seen):
    """A whole rehearsal of the script, with what was ever in the configuration of the copy."""
    return re.findall(r"(?m)^(ok|FAIL|void) ",lab("real_rehearse.sh",f'room() {{ :; }}; answers() {{ :; }}; watch_copy() {{ true & watcher=$!; }}; printf %s "$SEEN" >{L}/root/seen; N() {{ echo "$TEXT"; return {code}; }}; trial 201 {want} "$MUST" x',SEEN=seen,TEXT=text,MUST=must))
COPY=json.dumps("#nightshift-copy-"+"a"*32+"\nnet0: virtio=x,bridge=nsprobe,link_down=1\nonboot: 0\n")+"\n"; WELL="✔ 201    db01: good. 1 package updated and restarted, what worked still works"; NOT="! 201    db01: cannot be judged. The copy gives no answer: x"
got=[tried(0,WELL,0,"",COPY),tried(0,WELL,0,"",""),tried(3,NOT,0,"",COPY),tried(0,"good. 0 packages updated",0,"",COPY),tried(3,NOT,3,"no answer",""),tried(3,NOT,3,"usable backup","")]
t("scripts: a rehearsal is only good with a copy and an update",got==[["ok"]*4,["FAIL","ok","ok","ok"],["ok","FAIL","ok","void"],["ok","FAIL","ok","void"],["void","ok","void","void"],["void","FAIL","void","void"]],got)
O="real_through.sh"; far=open(f"{HERE}/{O}").read(); far=far[far.index("\nBIG="):far.index("\nnode() {")]          # those of the cluster that has no internet at all come on top of the same ones
got={k:lab(G,far+"\n"+codes("untouched","whole","new","closed"),say=k).split() for k in("silent","slow","odd","halves")}
t("scripts: a machine that does not answer is not unchanged either",all(len(x)==4 and not any(y.endswith("=0") for y in x) for x in got.values()),got)
def after(text): (L/"version").write_text(text); return lab(G,far+"\n"+codes("untouched","new")).split()
got=[after(x) for x in("3.0\n3.0\n","3.25\n1:20240730\n","3.0\n1:20240730\n","3.0\n","")]
t("scripts: half an update is not unchanged and not updated",got==[["untouched=0","new=1"],["untouched=1","new=0"],*[["untouched=1","new=1"]]*3],got)
got=lab(G,far+"""\nfor x in "$A" "$B"; do for y in 201 host; do said "$x" $y; echo $?; done; done""",A=UP,B=" host   node-01   node-01  host    ✔ 2 updated                  /etc kept    via the central overview").split()
t("scripts: a node is updated along its own way, a machine along the other",got==["0","1","1","0"],got)
for f in(G,"real_rehearse.sh",O):
    s=open(f"{HERE}/{f}").read(); parts=set(re.search(r"(?m)^case \$part in (\S+)\) ;;",s)[1].split("|")); own=set(re.findall(r"(?m)^([\w-]+)\(\) \{",s))
    t(f"scripts: every part of {f} is there, is explained, and another one is refused",parts-own==(set() if f==O else {"power","power-vm"}) and all(re.search(rf"\b{x}\b(?!-)",s[:s.index("set -u")]) for x in parts) and 'declare -F "$1" >/dev/null ||' in s and "sleep 240" not in s,(parts,own))
shutil.rmtree(T,ignore_errors=True); print(f"{sum(res)} passed {len(res)-sum(res)} failed"); sys.exit(not all(res))
