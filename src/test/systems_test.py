# Fedora, Red Hat, Arch, FreeBSD, pfSense and OPNsense, with pretend package managers that answer in the words of the real ones.
import os; os.environ.setdefault("PVU_LANG","nl")
import sys
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/agent_test.py").read()
import atexit,shutil,tempfile; ECHT=tempfile.mkdtemp(prefix="pvu-rp-"); atexit.register(shutil.rmtree,ECHT,True)
for b in("/bin","/usr/bin","/sbin","/usr/sbin"):        # the computer the test runs on may have the real ones
    for x in os.listdir(b):
        if x not in("systemctl","ss","journalctl","needrestart","docker","snap","flatpak","fstrim","loginctl","dnf","dnf5","yum","rpm","pacman","pkg","service","daemon","sockstat","uname","sysctl") and not x.startswith(("apt","dpkg")) and not os.path.lexists(ECHT+"/"+x): os.symlink(b+"/"+x,ECHT+"/"+x)
exec(compile(src[:src.index('E9=')].replace('"/roots"','"/roots-systems"').replace('/gbin:/usr/bin:/bin:/usr/sbin:/sbin"','/rpbin/"+KIND[r.rsplit("/",1)[1]]+":"+ECHT'),"ag","exec"))
KIND={}; S=lambda r: json.load(open(r+"/state.json")); C=lambda r: rd(r+"/calls")
OSR={"dnf":'ID=rocky\nPRETTY_NAME="Rocky Linux 9.8"\nVERSION_ID="9.8"\nSUPPORT_END=2032-05-31\n',"pacman":'ID=arch\nPRETTY_NAME="Arch Linux"\n',"bsd":'ID=freebsd\nPRETTY_NAME="FreeBSD 14.3-RELEASE"\nVERSION_ID=14.3\n',"opn":"","pf":""}
def m(kind,name,**st):
    KIND[name]=kind; r=mk(name,dict({"kind":kind,"pkgs":["bash","htop"]},**st)); open(r+"/etc/os-release","w").write(OSR[kind])
    if kind=="pacman": os.makedirs(r+"/var/lib/pacman/local")
    if kind=="pf": open(r+"/etc/version","w").write("2.8.0-RELEASE\n")
    if kind=="dnf": open(r+"/etc/redhat-release","w").write("x")
    return r
def probe(r):
    o=subprocess.run(["dash",H+"/../agent.sh","probe"],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/rpbin/"+KIND[r.rsplit("/",1)[1]]+":"+ECHT),capture_output=True,text=True).stdout
    return dict(x.partition("=")[::2] for x in o.splitlines())
for k,f,p in(("dnf","rpm","Rocky Linux 9.8"),("pacman","arch","Arch Linux"),("bsd","bsd","FreeBSD 14.3-RELEASE"),("opn","firewall","OPNsense 26.1"),("pf","firewall","pfSense 2.8.0-RELEASE")):
    d=probe(m(k,"ken-"+k)); t(f"{k}: recognised",d["family"]==f and d["pretty"]==p and (k!="dnf" or d["end"]=="2032-05-31"),d)
for k in("dnf","pacman","bsd"):
    n=lambda x: f"{x}-{k}"
    r=m(k,n("a"),up=["bash","een-heel-lang-pakket-met-naam"],sec=["bash"]); d=go(r,"check"); t(f"{k}: checking changes nothing",d["result"]=="ok" and d["inst"]=="2" and S(r)["up"]==["bash","een-heel-lang-pakket-met-naam"] and d["sec"]==("0" if k=="pacman" else "1") and not d["warn"],d)
    d=go(r,"update"); t(f"{k}: updating",d["result"]=="ok" and d["updated"]=="2" and d["msg"]=="2 pakketten" and S(r)["up"]==[] and not d["warn"],d)
    d=go(r,"update"); t(f"{k}: second time nothing to do",d["result"]=="uptodate" and d["updated"]=="0",d)
    r=m(k,n("faal"),up=["bash"],upfail=1); d=go(r,"update"); t(f"{k}: first attempt fails, second works",d["result"]=="ok" and S(r)["up"]==[],d)
    r=m(k,n("faal2"),up=["bash"],upfail=9); d=go(r,"update"); t(f"{k}: keeps failing, with the reason",d["result"]=="failed" and "upgrade mislukt: " in d["msg"] and "zie het log" not in d["msg"],d)
    r=m(k,n("vast"),up=["bash","htop"]); d=go(r,"update","hold=htop"); t(f"{k}: what is held stays",d["result"]=="ok" and S(r)["up"]==["htop"] and d["updated"]=="1" and W(d,"vastgezet"),d)
    r=m(k,n("weg"),pkgs=["bash","salt-minion"],up=["bash"]); d=go(r,"check","drop=salt-minion:salt-minion"); t(f"{k}: removing is announced",d["agents"]=="salt-minion" and "salt-minion" in S(r)["pkgs"],d)
    d=go(r,"remove","drop=salt-minion:salt-minion"); t(f"{k}: removed, nothing updated",d["result"]=="ok" and S(r)["pkgs"]==["bash"] and S(r)["up"]==["bash"] and d["msg"]=="salt-minion verwijderd",d)
    r=m(k,n("nodig"),up=[]); d=go(r,"update","need=curl","needi=1"); t(f"{k}: missing software is added",S(r)["pkgs"][-1]=="curl" and d["result"]=="ok",d)
    r=m(k,n("sw")); o=subprocess.run(["dash",H+"/../agent.sh","software"],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+f"/rpbin/{k}:"+ECHT),capture_output=True,text=True).stdout; t(f"{k}: software list",any(x[2:].lstrip("+-!")=="htop" for x in o.splitlines()),o)
for k in("dnf","bsd"):
    r=m(k,"gevaar-"+k,up=["bash"],remv=["openssh-server" if k=="dnf" else "sudo"]); d=go(r,"check"); t(f"{k}: check reports a dangerous removal",W(d,"belangrijke pakketten"),d); d=go(r,"update"); t(f"{k}: and then nothing is done",d["result"]=="failed" and S(r)["up"]==["bash"],d)
    r=m(k,"sec-"+k,up=["bash","htop"],sec=["htop"]); d=go(r,"update","sec=1"); t(f"{k}: security only",d["result"]=="ok" and S(r)["up"]==["bash"] and W(d,"1 gewone updates wachten"),d)
    r=m(k,"db-"+k,up=["htop"],kapot=1); d=go(r,"check"); t(f"{k}: broken is reported",d.get("broken")=="1",d)
    d=go(r,"update"); t(f"{k}: repaired and updated",d["result"]=="ok" and S(r)["up"]==[] and W(d,"gerepareerd"),d)
r=m("dnf","dbdood",up=["htop"],kapot=1,blijftkapot=1); d=go(r,"update"); t("dnf: beyond repair fails",d["result"]=="failed" and S(r)["up"]==["htop"],d)
r=m("dnf","past",up=["foo","htop"],past="foo"); d=go(r,"update"); t("dnf: one that does not fit does not hold up the rest",d["result"]=="ok" and S(r)["up"]==["foo"] and W(d,"dat deel wacht"),d)
r=m("dnf","dood",up=["htop"],dood=["epel"]); d=go(r,"check"); t("dnf: a dead repo is reported, the rest continues",d["result"]=="ok" and d["inst"]=="1" and W(d,"repo niet bereikbaar: epel"),d)
r=m("dnf","kaal",geenrepo=1); d=go(r,"check"); t("dnf: no repo at all",d["result"]=="failed" and W(d,"subscription-manager"),d)
r=m("dnf","boot",up=["htop"],vraagtboot=1); d=go(r,"update","role=vm"); t("dnf: asks for a restart",d.get("reboot")=="1",d)
r=m("dnf","svc",up=["htop"],breaksvc=1); d=go(r,"update"); t("dnf: failed service is noticed",d["health"]=="bad" and W(d,"nginx"),d)
r=m("pacman","slot",up=["htop"]); open(r+"/var/lib/pacman/db.lck","w").close(); d=go(r,"check"); t("arch: a lock left behind is reported",d.get("broken")=="1" and os.path.exists(r+"/var/lib/pacman/db.lck"),d); d=go(r,"update"); t("arch: and is cleared",d["result"]=="ok" and S(r)["up"]==[],d)
t("arch: checking never touches the real lists",all("--dbpath" in x for x in C(m("pacman","lijst",up=["htop"]) if not go(m("pacman","lijst2",up=["htop"]),"check") else T+"/lijst2").splitlines() if "-Sy" in x),C(T+"/lijst2"))
r=m("pacman","sl",up=["archlinux-keyring","htop"]); d=go(r,"update"); c=[x for x in C(r).splitlines() if "-S" in x and "--print" not in x and "-Sy" not in x]; t("arch: keys go first",d["result"]=="ok" and "archlinux-keyring" in c[0] and "htop" not in c[0] and S(r)["up"]==[],d)
for k in("pacman","bsd"): r=m(k,"stil-"+k,offline=1); d=go(r,"check"); t(f"{k}: no repo reachable",d["result"]=="failed" and d["msg"]=="geen enkele repo bereikbaar",d)
r=m("bsd","basis",up=["htop"],basis="14.3-RELEASE-p4"); d=go(r,"check"); t("freebsd: the system itself counts too",d["inst"]=="2" and d["sec"]=="1" and S(r)["basis"],d)
d=go(r,"update"); t("freebsd: and is updated",d["result"]=="ok" and d["updated"]=="2" and S(r)["base"]=="14.3-RELEASE-p4",d)
r=m("bsd","jail",basis="14.3-RELEASE-p4",jail=1); d=go(r,"check"); t("freebsd: a jail gets its system from outside",d["inst"]=="0",d)
r=m("bsd","pkgbase",basis="x",pkgbase=1); d=go(r,"check"); t("freebsd 15: the system comes with pkg",d["inst"]=="0" and "freebsd-update" not in C(r),d)
r=m("opn","opn",up=["opnsense","unbound"],basis="26.1.3",type="devel"); d=go(r,"check"); t("opnsense: packages and system",d["inst"]=="3" and S(r)["basis"] and "reboot" not in d and "-pt" not in C(r),d)
d=go(r,"update"); t("opnsense: its own updater, own flavour, restart",d["result"]=="ok" and S(r)["soort"]=="opnsense-devel" and S(r)["base"]=="26.1.3" and d["mustboot"]=="1" and d["reboot"]=="1" and "pkg upgrade -y" not in C(r),d)
r=m("opn","opn2",up=["unbound"]); d=go(r,"update"); t("opnsense: only packages, no restart",d["result"]=="ok" and "mustboot" not in d,d)
r=m("opn","opn3",up=["unbound"],basis="26.1.3",upfail=9); d=go(r,"update"); t("opnsense: fails, base untouched",d["result"]=="failed" and S(r)["basis"],d)
r=m("pf","pf",basis="2.8.1"); d=go(r,"check"); t("pfsense: new version seen",d["inst"]=="1" and "-y" not in C(r),d); d=go(r,"update"); t("pfsense: its own updater, half and then a restart",d["result"]=="ok" and d["mustboot"]=="1" and S(r)["half"]=="2.8.1",d)
r=m("pf","pf2"); d=go(r,"update"); t("pfsense: nothing to do",d["result"]=="uptodate" and "mustboot" not in d,d)
r=m("pf","pf3",offline=1); d=go(r,"check"); t("pfsense: cannot see it",d["result"]=="failed" and "kan niet zien" in d["msg"],d)
r=m("pf","pf4",basis="2.8.1"); d=go(r,"remove","drop=htop:htop"); t("pfsense: never removes anything","htop" in S(r)["pkgs"],d)
r=m("dnf","kernel",up=["htop"],wissel=1); d=go(r,"update"); t("dnf: an old kernel that makes way for a new one is no removal",d["result"]=="ok" and S(r)["up"]==[] and not W(d,"belangrijke pakketten"),d)
r=m("bsd","basisdoof",up=["htop"],offline_basis=1); d=go(r,"check"); t("freebsd: says that it cannot see the system itself",d["result"]=="ok" and d["inst"]=="1" and W(d,"kan niet zien"),d)
for k in("opn","pf"): r=m(k,"sec-"+k,up=["unbound"] if k=="opn" else [],basis="26.1.3" if k=="opn" else "2.8.1"); d=go(r,"update","sec=1"); t(f"{k}: security only: nothing happens, and it says so",S(r)["basis"] and "reboot" not in d and d["result"] in("uptodate","ok") and W(d,"beveilig"),d)
def own(r,*a,**prog):      # programs of its own in front, and no ss: a real FreeBSD has none
    k=H+"/rpbin/"+KIND[r.rsplit("/",1)[1]]; b=r+"/own"; os.makedirs(b)
    for x in os.listdir(k):
        if x!="ss" and x not in prog: os.symlink(k+"/"+x,b+"/"+x)
    for x,z in prog.items(): open(b+"/"+x,"w").write("#!/bin/sh\n"+z); os.chmod(b+"/"+x,0o755)
    return subprocess.run(["dash",H+"/../agent.sh",*a],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=b+":"+ECHT,PVU_SETTLE="0"),capture_output=True,text=True).stdout
r=m("bsd","pols"); o=own(r,"pulse",sockstat="printf 'USER COMMAND PID FD PROTO LOCAL FOREIGN\\nroot nginx 1 5 tcp4 *:443 *:*\\nroot sshd 1 5 tcp4 *:22 *:*\\n'\n",netstat="echo 'tcp4 0 0 192.168.1.5.22 192.168.1.9.51515 ESTABLISHED'\n")
t("freebsd: for a pair, the ports that listen",sorted(x for x in o.splitlines() if x.startswith("port="))==["port=22","port=443"],{"log":o})
r=m("dnf","pols"+"d"); o=own(r,"pulse",ss="printf 'State R S Local\\nLISTEN 0 1 0.0.0.0:80 *:*\\n'\n",systemctl="""case "$*" in
*state=failed*) echo 'nftables.service loaded failed failed Firewall'; echo 'nightshift-doors.service loaded failed failed x' ;;
*state=running*) for x in nginx anacron colord mine app systemd-journald; do echo "$x.service loaded active running x"; done ;;
*state=activating*) echo 'slow.service loaded activating auto-restart x' ;;
*state=inactive*) for x in snapd never ill shut plain; do echo "$x.service loaded inactive dead x"; done ;;
is-active*) case $* in *shut.socket) exit 3 ;; *) exit 0 ;; esac ;;
"show -p Id -p Result"*) for x in "snapd 5 success snapd.socket" "never 0 success never.socket" "ill 5 exit-code ill.socket" "shut 5 success shut.socket" "plain 5 success plain.timer"; do set -- $x; printf 'Id=%s.service\nResult=%s\nExecMainExitTimestampMonotonic=%s\nTriggeredBy=other.path %s\n\n' "$1" "$3" "$2" "$4"; done ;;
show*) case " $* " in *" -- nginx.service anacron.service "*" slow.service nftables.service "*) ;; *) exit 1 ;; esac
printf 'Id=nginx.service\\nType=notify\\nNRestarts=0\\nUnitFileState=enabled\\n\\nType=simple\\nTriggeredBy=anacron.timer\\nId=anacron.service\\nUnitFileState=enabled\\n\\nId=colord.service\\nType=dbus\\nUnitFileState=static\\n\\nId=mine.service\\nUnitFileState=disabled\\n\\nId=app.service\\nNRestarts=7\\nUnitFileState=enabled\\nTriggeredBy=app.socket\\n\\nId=nftables.service\\nType=oneshot\\nUnitFileState=enabled\\n' ;;
esac
""")
t("what runs, what is broken or still starting, and what is not meant to run all the time",sorted(o.split("\n")[:-1])==sorted(["port=80",*(f"unit={x}.service" for x in("nginx","anacron","colord","mine","app")),"failed=nftables.service","busy=slow.service","job=anacron.service","job=colord.service","hand=mine.service","rest=snapd.service","again=7 app.service","pulse=1"]) and not any(x.endswith(".pulse") for _,_,f in os.walk(r) for x in f),{"log":o})
for n,(now,kind,new,want) in enumerate((("6.12.0-101.el9uek.x86_64","kernel-uek-core","6.12.0-101.el9uek.x86_64",False),("6.12.0-101.el9uek.x86_64","kernel-uek-core","6.12.0-102.el9uek.x86_64",True),("5.14.0-570.el9.aarch64+64k","kernel-64k-core","5.14.0-570.el9.aarch64",False))):
    r=m("dnf",f"soort{n}"); os.makedirs(r+"/lib/modules")
    o=own(r,"prereboot","role=vm",uname=f'case $1 in -r) echo {now} ;; -m) echo x86_64 ;; *) echo Linux ;; esac\n',rpm=f'case "$*" in *vmlinuz*) echo {kind}; exit 0 ;; *{kind}*) echo "100 {new}"; exit 0 ;; *kernel-core*) echo "200 5.14.0-600.el9.x86_64"; exit 0 ;; esac\nexec {H}/rpbin/dnf/rpm "$@"\n')
    t(f"dnf: runs {now}, newest of its own kind is {new}: restart {'needed' if want else 'not needed'}",("reboot=1" in o)==want and "ready=1" in o,{"log":o})
r=m("bsd","klok"); shutil.rmtree(r+"/proc",True); o=[]
for n,sec in enumerate((1700000000,1700003600,1700100000)): shutil.rmtree(r+"/own",True); o.append(own(r,"prereboot","role=vm",**{"freebsd-version":"echo 14.3-RELEASE-p9\n","sysctl":f"echo '{{ sec = {sec}, usec = 5 }} Tue Dec 30 03:00:00 2026'\n","pgrep":"exit 1\n"}))
t("freebsd: a clock that was set right is no restart, a day later it is",["reboot=1" in x for x in o]==[True,True,False] and "oude kernel" in o[2],{"log":"".join(o)})
def dubbel(name,lines):       # an update that lost its power halfway: rpm knows the old and the new version of the same package
    r=m("dnf",name); b=r+"/rpmbin"; os.makedirs(b); real=f"{H}/rpbin/dnf/rpm"
    for x in os.listdir(H+"/rpbin/dnf"): x=="rpm" or os.symlink(H+"/rpbin/dnf/"+x,b+"/"+x)
    open(b+"/rpm","w").write(f"#!/bin/sh\ncase \"$*\" in *'%{{NAME}}.%{{ARCH}}'*) printf '{lines}'; exit 0 ;; esac\nexec {real} \"$@\"\n"); os.chmod(b+"/rpm",0o755)
    KIND[name]=os.path.relpath(b,H+"/rpbin"); return go(r,"update")
d=dubbel("half","bash.x86_64\\nglibc.x86_64\\nglibc.i686\\nopenssl-libs.x86_64\\nopenssl-libs.x86_64\\nkernel-core.x86_64\\nkernel-core.x86_64\\n"); t("dnf: half an update is not called up to date in silence",W(d,"halverwege afgebroken") and W(d,"openssl-libs") and not W(d,"kernel-core") and not W(d,"glibc"),d)
d=dubbel("heel","bash.x86_64\\nglibc.x86_64\\nglibc.i686\\nkernel-core.x86_64\\nkernel-core.x86_64\\n"); t("dnf: several kernels and two architectures are normal",not W(d,"halverwege"),d)
shutil.rmtree(T,ignore_errors=True)
print(f"{ok} passed {bad} failed"); sys.exit(bad>0)
