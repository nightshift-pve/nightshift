# Rehearsing on a copy: the closed network and its gateway, taking away (with everything we could think of to make it take away a real machine), and a whole rehearsal
# on a Proxmox that is played here. The same on a real Proxmox: real_rehearse.sh.
import base64,contextlib,importlib.machinery,importlib.util,io,json,os,re,shutil,signal,socket,ssl,struct,subprocess,sys,tempfile,threading,time
from pathlib import Path
sys.dont_write_bytecode=True
H=os.path.dirname(os.path.abspath(__file__)); PU=os.path.realpath(H+"/../../nightshift"); T=Path(tempfile.mkdtemp(prefix="rehearse-"))
os.environ.update(PVU_LANG="nl",PVU_ETC_PVE=str(T/"pve"),PVU_ETC=str(T/"etc"),PVU_LOG=str(T/"log"),PVU_RUN=str(T/"run"),PVU_POLL="0.01")
if sys.platform=="darwin":      # the only thing in the commands for a node that is different there
    (T/"bin").mkdir(); (T/"bin/stat").write_text('#!/bin/sh\nexec /usr/bin/stat -f %m "$3"\n'); (T/"bin/stat").chmod(0o755); os.environ["PATH"]=f"{T}/bin:{os.environ['PATH']}"
def load():
    l=importlib.machinery.SourceFileLoader("ns_rehearse",PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns_rehearse",l)); l.exec_module(m); return m
M=load(); res=[]; quiet=lambda: contextlib.redirect_stdout(io.StringIO())
def t(name,ok,more=""): res.append(bool(ok)); print(f"  {'ok  ' if ok else 'FAIL'} rehearse: {name}"+("" if ok else f"\n    {str(more)[-1800:]}"),flush=True)
def refused(f,*a):
    try: f(*a)
    except M.Refused as e: return str(e)
    except M.Fail as e: return "fail: "+str(e)
    return ""

# ---------- the gateway
def hello(name,**k):
    c=ssl.create_default_context(); c.check_hostname=False; o=ssl.MemoryBIO(); s=c.wrap_bio(ssl.MemoryBIO(),o,server_hostname=name)
    try: s.do_handshake()
    except ssl.SSLWantReadError: pass
    return o.read()
h=hello("deb.debian.org"); body=h[5:]
t("the server name in the first message of TLS",M.hello_name(h)=="deb.debian.org")
t("not complete yet is no answer",all(M.hello_name(h[:n]) is None for n in (0,4,5,20,len(h)-1)))
split=b"".join(b"\x16\x03\x01"+struct.pack("!H",len(p))+p for p in (body[:3],body[3:90],body[90:]))
t("spread over several records",M.hello_name(split)=="deb.debian.org")
t("without a server name: refused",refused(M.hello_name,hello(None))=="no server name")
t("something else than TLS: refused",refused(M.hello_name,b"GET / HTTP/1.1\r\n\r\n")=="not TLS" and refused(M.hello_name,b"\x16\x03\x01\x00\x05\x02aaaa")=="not TLS")
def with_ext(kind,data):
    x=body[4:]; p=34; p+=1+x[p]; p+=2+int.from_bytes(x[p:p+2],"big"); p+=1+x[p]; ext=x[p+2:]+struct.pack("!HH",kind,len(data))+data; y=x[:p]+struct.pack("!H",len(ext))+ext
    b=b"\x01"+len(y).to_bytes(3,"big")+y; return b"\x16\x03\x01"+struct.pack("!H",len(b))+b
two=b"\x00\x0c\x00\x00\x09evil.test"
t("a second name, hidden or not: refused",refused(M.hello_name,with_ext(0xfe0d,b"abc"))=="hides the server name" and refused(M.hello_name,with_ext(0,two))=="unclear server name")
for cut in range(5,len(h),7):       # whatever is cut off or twisted never gives a name that was not there
    bad=bytearray(h); bad[cut]^=0xff
    try: got=M.hello_name(bytes(bad))
    except M.Refused: got=None
    except Exception as e: t("twisted message",False,(cut,repr(e))); break
real=socket.getaddrinfo; places={}
def fake(host,port,*a,**k): return [(2,1,6,"",(ip,port)) for ip in places.get(host,())] if host in places else real(host,port,*a,**k)
socket.getaddrinfo=fake; places.update({"deb.debian.org":["151.101.2.132"],"inside.example":["10.10.0.5"],"both.example":["10.10.0.5","151.101.2.132"],"meta.example":["169.254.169.254"],"loop.example":["127.0.0.1"],"apt.lan":["10.10.0.7"],"multi.example":["224.0.0.1"]})
N=frozenset(["deb.debian.org","inside.example","both.example","meta.example","loop.example","multi.example","apt.lan:3142"])
t("a name on the list, at a public address",M.way_out("DEB.debian.org.",443,N)==["151.101.2.132"] and M.way_out("both.example",80,N)==["151.101.2.132"])
t("a public name that leads inside is refused",all(refused(M.way_out,x,443,N)=="leads to an address inside" for x in("inside.example","meta.example","loop.example","multi.example")))
t("not on the list, or another port: refused",all(refused(M.way_out,*x,N)=="not on the list" for x in(("example.org",80),("deb.debian.org",22),("deb.debian.org",8080),("apt.lan",80),("151.101.2.132",80))))
places["x.windowsupdate.com"]=["151.101.2.132"]; places["windowsupdate.com.evil.example"]=places["xwindowsupdate.com"]=["151.101.2.132"]
t("everything below a name, and nothing that only looks like it",M.way_out("x.windowsupdate.com",443,M.WINDOWS_SOURCES) and all(refused(M.way_out,*x,M.WINDOWS_SOURCES)=="not on the list" for x in(("windowsupdate.com.evil.example",443),("xwindowsupdate.com",443),("x.windowsupdate.com",8530),(".windowsupdate.com",22))))
t("a place inside that somebody chose, on that port only",M.way_out("apt.lan",3142,N)==["10.10.0.7"])
# and now really over a connection
got=[]
def upstream(answer):
    s=socket.create_server(("127.0.0.1",0))
    def one():
        while True:
            try: c,_=s.accept()
            except OSError: return
            c.settimeout(5)
            with contextlib.suppress(OSError): got.append(c.recv(65536)); c.sendall(answer)
            c.close()
    threading.Thread(target=one,daemon=True).start(); return s.getsockname()[1]
up=upstream(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi"); places["local.test"]=["127.0.0.1"]; log=io.StringIO()
sheet=io.StringIO(); gw=M.GateServer(("127.0.0.1",0),[f"local.test:{up}","deb.debian.org"],log,most=3,came=sheet); threading.Thread(target=gw.serve_forever,daemon=True).start()
def ask(data,more=None):
    with socket.create_connection(gw.server_address,5) as s:
        s.settimeout(5); s.sendall(data); out=b""
        with contextlib.suppress(OSError):
            if more is not None: out=s.recv(1000); s.sendall(more)
            while (x:=s.recv(65536)): out+=x
        return out
r=ask(f"GET http://local.test:{up}/a?b=1 HTTP/1.1\r\nHost: other.example\r\nProxy-Authorization: x\r\nX-A: 1\r\nContent-Length: 5\r\n\r\nhello".encode())
t("a question over http is passed on, under the name that was allowed",r.endswith(b"hi") and got[-1].startswith(b"GET /a?b=1 HTTP/1.1\r\nHost: local.test:%d\r\n"%up) and b"other" not in got[-1] and b"Proxy" not in got[-1] and b"Length" not in got[-1],(r,got))
t("and what came in is counted, on a sheet that does not grow",json.loads(sheet.getvalue())=={"local.test":r.index(b"\r\n\r\n")+6} and sheet.getvalue().count("\n")==1,sheet.getvalue())
n=len(got); no=lambda x: ask(x).startswith(b"HTTP/1.1 403")
t("nothing but GET, HEAD and CONNECT",all(no(f"{w} http://local.test:{up}/ HTTP/1.1\r\n\r\n".encode()) for w in("POST","PUT","DELETE","OPTIONS","get")) and len(got)==n)
t("not on the list",no(b"GET http://example.org/ HTTP/1.1\r\n\r\n") and no(b"CONNECT example.org:443 HTTP/1.1\r\n\r\n") and no(b"CONNECT deb.debian.org:22 HTTP/1.1\r\n\r\n"))
t("no address with something odd in it",all(no(x) for x in(b"GET http://user@local.test/ HTTP/1.1\r\n\r\n",b"GET http://local.test%00.x/ HTTP/1.1\r\n\r\n",b"CONNECT [::1]:443 HTTP/1.1\r\n\r\n",b"GET / HTTP/1.1\r\nHost: local.test\r\n\r\n",
    b"GET http://local.test/ HTTP/1.1\r\nX: a\r\n folded\r\n\r\n",b"GET http://local.test/ HTTP/1.1\r\nX : a\r\n\r\n",b"GET  http://local.test/ HTTP/1.1\r\n\r\n",b"GET http://local.test/ HTTP/1.1\r\nX: a\rHost: b\r\n\r\n",b"X"*9000+b"\r\n\r\n")) and len(got)==n)
C=f"CONNECT local.test:{up} HTTP/1.1\r\n\r\n".encode()
ask(C,hello("local.test")); ok=len(got)==n+1 and got[-1][:1]==b"\x16"
t("https: through when the server name is the one that was allowed",ok,got[n:])
ask(C,hello("evil.example")); ask(C,b"SSH-2.0-x\r\n"+b"x"*20); ask(C,hello(None))
t("https: another server name behind an allowed one stops right there",len(got)==n+1 and "refused CONNECT local.test asks-for-evil.example" in log.getvalue(),log.getvalue())
lan=M.GateServer(("127.0.0.1",0),[f"127.0.0.1:{up}"],io.StringIO()); threading.Thread(target=lan.serve_forever,daemon=True).start(); C2=f"CONNECT 127.0.0.1:{up} HTTP/1.1\r\n\r\n".encode(); n2=len(got); gw,keep=lan,gw
ask(C2,hello("127.0.0.1")); a=len(got)-n2; ask(C2,hello("evil.example")); ask(C2,with_ext(0,two)); ask(C2,b"SSH-2.0-x\r\n"+b"x"*20); b=len(got)-n2; gw=keep; lan.shutdown(); lan.server_close()
t("https at an address in the own network that somebody chose: there is no name in it, and another name is refused",(a,b)==(1,1),(a,b))
P_=T/"proc"; (P_/"sys/net/ipv4").mkdir(parents=True); (P_/"net").mkdir(); (P_/"net/fib_trie").write_text("Local:\n  +-- 0.0.0.0/0 3 0 5\n     |-- 192.0.2.10\n        /32 host LOCAL\n     |-- 192.0.2.0\n        /24 link UNICAST\n     |-- 192.0.2.255\n        /32 link BROADCAST\n     |-- 192.0.2.11\n        /32 link UNICAST\n        /32 host LOCAL\n")
own=lambda flag: ((P_/"sys/net/ipv4/ip_nonlocal_bind").write_text(flag+"\n"),[M.own_address(x,str(P_)) for x in("192.0.2.10","192.0.2.11","192.0.2.0","192.0.2.255","151.101.2.132")])[1]
bind=M.socket.socket.bind; M.socket.socket.bind=lambda s,a: None            # what a host with this setting on does: every address can be bound
try: a=own("1")
finally: M.socket.socket.bind=bind
t("a host that lets every address be bound (keepalived): only its own addresses are its own",a==[True,True,False,False,False],a); t("without that setting: as before",own("0")==[False]*5)
had=log.getvalue(); socket.create_connection(gw.server_address,5).close(); time.sleep(.3); t("only looking whether the door is there is no question",log.getvalue()==had,log.getvalue()[len(had):])
busy=[socket.create_connection(gw.server_address,5) for _ in range(3)]; time.sleep(.2); full=ask(b"GET http://local.test/ HTTP/1.1\r\n\r\n"); [b.close() for b in busy]
t("not more connections at once than the limit",full.startswith(b"HTTP/1.1 503"),full)
time.sleep(.2); gw.note("refused","GET","a\nready passed CONNECT x",""); [gw.note("refused","GET",f"n{i}.example","") for i in range(700)]
t("what is written down cannot be forged, and has an end","\nready" not in log.getvalue() and log.getvalue().count("\n")<=500)
gw.shutdown(); gw.server_close(); socket.getaddrinfo=real

# ---------- the closed network
RULES='table inet nightshift_probe {\n\tchain in {\n\t\ttype filter hook input priority -200; policy accept;\n\t\tiifname "nsprobe" counter packets 7 bytes 588 drop\n\t}\n\n\tchain through {\n\t\ttype filter hook forward priority -200; policy accept;\n\t\tiifname "nsprobe" oifname "nsprobe" accept\n\t\tiifname "nsprobe" counter packets 0 bytes 0 drop\n\t\toifname "nsprobe" drop\n\t}\n}\n'
def look(ports="nsprobe-gw0",at="",rules=RULES,inside="eth0 lo 0",gateway="active",addr="0",**k):
    v={"ipv6/conf/{}/disable_ipv6":"1","ipv4/conf/{}/forwarding":"0","ipv4/conf/{}/arp_ignore":"8","ipv4/conf/{}/rp_filter":"1"}; out=""
    for i in ("nsprobe","nsprobe-gw0"): out+="".join(f"{a.format(i)}={k.get(a.split('/')[-1],b)}\n" for a,b in v.items())+f"address={addr}\n"
    return out+f"ports={ports} \ninside={inside}\n{at}gateway={gateway}\nrules=\n{rules}eof=\n"
class Box:      # a node that says what it is told to say
    name="node-01"; online=True
    def __init__(self,say=None): self.say,self.ran=say or (lambda c: (0,"")),[]
    def run(self,argv,data=None,timeout=60,on_line=None): self.ran.append((argv[-1] if argv[1:2]!=["-c"] else argv[2],data)); return M.Result(*self.say(self.ran[-1][0]))
net=lambda out,rc=0: M.ClosedNet(Box(lambda c:(rc,out)),["deb.debian.org"])
t("closed: the gateway alone, and with the copy",net(look()).flaw()=="" and net(look("nsprobe-gw0 veth990001i0",at="at=veth990001i0 nsprobe\n")).flaw({"veth990001i0"})=="",net(look()).flaw())
W={"another interface on it":look("nsprobe-gw0 tap101i0"),"the gateway gone from it":look(""),"an address of the host on it":look(addr="1"),"rules gone":look(rules=""),"a rule less":look(rules=RULES.replace('\t\toifname "nsprobe" drop\n','')),
   "a rule more":look(rules=RULES.replace('\t\toifname','\t\taccept\n\t\toifname')),"rules at another moment":look(rules=RULES.replace("hook forward","hook postrouting")),"rules asleep":look(rules=RULES.replace("table inet nightshift_probe {","table inet nightshift_probe {\n\tflags dormant")) ,
   "forwarding on":look(forwarding="1"),"IPv6 on":look(disable_ipv6="0"),"answers to ARP":look(arp_ignore="0"),"rp_filter off":look(rp_filter="0"),"forwarding unknown":look(forwarding="none"),"gateway stopped":look(gateway="inactive"),
   "another way in the gateway":look(inside="eth0 eth1 lo 0"),"gateway forwards":look(inside="eth0 lo 1"),"half an answer":look()[:300],"nothing":""}
seen={k:net(v).flaw() for k,v in W.items()}
t("not certainly closed, in every way",all(seen.values()),[k for k,v in seen.items() if not v])
t("a card of the copy that hangs on another network",net(look("nsprobe-gw0",at="at=tap990001i0 vmbr0\n")).flaw({"tap990001i0"})!="")
t("an answer with an error is no answer",net(look(),1).flaw()!="")
b=Box(lambda c:(0,"") if "command -v" in c or "[ ! -e" in c else (1,"") if c.startswith("nft delete") else (0,"eof=")); f=refused(M.ClosedNet(b,["deb.debian.org"]).up)
t("rules refused: no bridge, and everything cleaned",f.startswith("fail") and not any("ip link add" in c for c,_ in b.ran) and "ip link del nsprobe" in b.ran[-1][0],b.ran)
b=Box(lambda c:(1,"") if "command -v" in c else (0,"")); f=refused(M.ClosedNet(b).up); t("without nft nothing is made","ontbreekt nft" in f and len(b.ran)==1)
b=Box(lambda c:(1,"") if "[ ! -e /sys" in c else (0,"")); f=refused(M.ClosedNet(b).up); t("a network that is there already is left alone","staat al" in f and len(b.ran)==2)
b=Box(lambda c:(0,look() if "rules=" in c else "eof=" if "eof=" in c else "")); M.ClosedNet(b,["deb.debian.org","apt.lan:3142"]).up(); C=[c for c,_ in b.ran]
t("our locks come after what the system itself sets for a new card",any(-1<c.find("type bridge")<c.find("udevadm settle")<c.find("rp_filter") for c in map(str,C)),C); t("the rules are there before the bridge, and it is read back",next(i for i,c in enumerate(C) if "nft -f" in c)<next(i for i,c in enumerate(C) if "type bridge" in c)<next(i for i,c in enumerate(C) if "systemd-run --collect" in c)<next(i for i,c in enumerate(C) if "echo rules=" in c),C)
t("the commands for the node are right for a shell",all(subprocess.run(["sh","-n","-c",c]).returncode==0 for c in C))
t("no name that a shell or systemd could read differently",all(refused(M.ClosedNet,Box(),[x]).startswith("fail") for x in("a b","$(x)","-x","a;b","","a..b","a:0","A.b","a:b","*.debian.org",".","..a")) and not refused(M.ClosedNet,Box(),M.WINDOWS_SOURCES))
n=M.ClosedNet(Box(lambda c:(0,"ready\npassed GET deb.debian.org\nrefused CONNECT example.org not-on-the-list\nlost GET apt.lan TimeoutError\n")))
# a second use on the same node has everything of its own, and takes only that away
M.CLOSED_NETS["other"]=78; A,B2=M.ClosedNet(Box(),["deb.debian.org"]),M.ClosedNet(Box(lambda c:(0,look() if "rules=" in c else "eof=" if "eof=" in c else "")),["deb.debian.org"],name="other")
own=lambda n: {n.bridge,n.space,n.cable,n.table,n.unit,n.log,n.helper,n.gate,n.place}
B2.down(); refused(B2.up); said=" ".join(c for c,_ in B2.node.ran)+" ".join(d or "" for _,d in B2.node.ran); A.down()
t("two uses on one node: nothing in common, and each only takes away its own",not own(A)&own(B2) and all(len(x)<=15 for n in(A,B2) for x in(n.bridge,n.cable)) and "probe" not in said and "169.254.77." not in said and "other" not in " ".join(c for c,_ in A.node.ran) and B2.flaw()!="",said[:900])
try: M.ClosedNet(Box(),name="nobody"); odd=0
except ValueError: odd=1
t("a use without a number of its own does not exist",odd)
t("what the gateway passed, refused and lost",n.asked()==({"deb.debian.org"},{"example.org":"not-on-the-list"},{"apt.lan"}) and refused(M.ClosedNet(Box()).asked)!="")

# ---------- where updates come from
S=M.source_names
t("sources: names, ports, and what is not a source",S(["http://deb.debian.org/debian/","https://download.docker.com/linux/debian/","http://apt.lan:3142/debian","file:/srv/x"],["apt.lan:3142"])==(["apt.lan:3142","deb.debian.org","download.docker.com"],[]))
t("sources: not without somebody choosing it",S(["http://10.10.0.7/debian","http://apt.lan:3142/","tor+http://x.onion/","ftp://a/","http://u:geheim@a.example/x","cdrom:[x]/"],[])[0]==[] and "geheim" not in str(S(["http://u:geheim@a.example/x"],[])))
(T/"apt").mkdir(); (T/"apt/apt-get").write_text('#!/bin/sh\nprintf "%s\\n" "mirror+file:/etc/apt/mirrors/debian.list/"\ncase "$*" in *IndexTargets::ReleaseInfo=false*) echo http://a.example/x ;; esac\n'); (T/"apt/apt-get").chmod(0o755)
(T/"m/etc/apt/mirrors").mkdir(parents=True); (T/"m/etc/apt/mirrors/debian.list").write_text("# x\nhttps://deb.debian.org/debian\n http://b.example/debian priority:1\n")
sh=subprocess.run(["sh","-c","R=$1; sources() {"+open(H+"/../agent.sh").read().split("\nsources() {",1)[1].split("\nrefresh() {")[0]+"\nsources","sh",str(T/"m")],capture_output=True,text=True,env={**os.environ,"PATH":f"{T}/apt:{os.environ['PATH']}"})
t("sources: a list of mirrors in a file, and a source of which nothing was fetched yet",sh.stdout.split()==["http://a.example/x","http://b.example/debian","https://deb.debian.org/debian"],(sh.stdout,sh.stderr))

# ---------- the configuration of a copy
n,mark=990001,"ab"*16
CT="""#my notes
arch: amd64
cores: 2
dev0: /dev/ttyUSB0
features: nesting=1
hookscript: local:snippets/x.pl
hostname: web01
lock: backup
memory: 512
mp0: local-lvm:vm-990001-disk-1,mp=/srv,backup=1,size=2G
mp1: /srv/media,mp=/media
mp2: local-lvm:vm-101-disk-7,mp=/other,size=1G
net0: name=eth0,bridge=vmbr0,firewall=1,gw=10.10.0.1,hwaddr=BC:24:11:AA:BB:CC,ip=10.10.0.101/24,tag=30,trunks=1;2,type=veth
onboot: 1
ostype: debian
protection: 1
rootfs: local-lvm:vm-990001-disk-0,size=4G
startup: order=1
swap: 512
tags: important
unprivileged: 1
unused0: local-lvm:vm-990001-disk-3
lxc.cap.drop: 
lxc.mount.entry: /mnt mnt none bind 0 0

[before]
rootfs: local-lvm:vm-101-disk-0,size=4G
"""
want="""#nightshift-copy-%s
arch: amd64
cores: 2
features: nesting=1
hostname: web01
memory: 512
mp0: local-lvm:vm-990001-disk-1,mp=/srv,backup=1,size=2G
net0: name=eth0,gw=10.10.0.1,hwaddr=BC:24:11:AA:BB:CC,ip=10.10.0.101/24,type=veth,bridge=nsprobe,firewall=0,link_down=1
ostype: debian
rootfs: local-lvm:vm-990001-disk-0,size=4G
swap: 512
unprivileged: 1
onboot: 0
cpuunits: 8
tags: nightshift-copy
"""%mark
t("container: only what is on the list stays",M.strip_copy("lxc",CT,n,mark)==want,M.strip_copy("lxc",CT,n,mark))
VM="""agent: 1
args: -device x
boot: order=scsi0
cicustom: vendor=local:snippets/v.yaml
cores: 2
cpu: host
efidisk0: local-lvm:vm-990001-disk-0,efitype=4m,size=4M
hookscript: local:snippets/x.pl
hostpci0: 01:00.0
ide2: local:iso/x.iso,media=cdrom
ide3: local-lvm:vm-990001-cloudinit,media=cdrom
memory: 2048
name: db01
net0: virtio=BC:24:11:AA:BB:01,bridge=vmbr0,firewall=1,tag=5,queues=2
net1: virtio=BC:24:11:AA:BB:02,bridge=vmbr1
ostype: l26
sata0: /dev/disk/by-id/ata-x,size=1T
scsi0: local-lvm:vm-990001-disk-1,discard=on,size=8G
scsi1: local-lvm:vm-201-disk-1,size=8G
serial0: /dev/ttyS0
smbios1: uuid=8f1d3c0a-0000-4000-8000-000000000001
startup: order=1
usb0: host=1-2
virtiofs0: share
vmgenid: 1
vmstate: local-lvm:vm-201-state-x
"""
v=M.strip_copy("vm",VM,n,mark)
t("VM: only what is on the list stays",[x.split(":")[0] for x in v.splitlines()]==["#nightshift-copy-"+mark,"agent","boot","cores","cpu","efidisk0","memory","name","net0","net1","ostype","scsi0","smbios1","vmgenid","onboot","cpuunits","tags"],v)
t("VM: every card on the closed network, with its cable out",all("bridge=nsprobe,firewall=0,link_down=1" in x and "vmbr" not in x and "tag=" not in x for x in v.splitlines() if x.startswith("net")) and v.count("BC:24")==2)
e=[x for x in M.strip_copy("vm",VM.replace("serial0: /dev/ttyS0","serial0: socket\nserial1: /dev/ttyS1\nrng0: source=/dev/urandom\nparallel0: /dev/parport0"),n,mark).splitlines() if re.match("serial|rng|par",x)]
t("VM: a serial port that is a socket and random numbers of the kernel stay, a device of the host does not",e==["serial0: socket","rng0: source=/dev/urandom"] and "rng0" not in M.strip_copy("vm",VM+"rng0: source=/dev/hwrng\n",n,mark),e)
t("disks of somebody else are seen, in snapshots too",M.foreign_disks(CT,n)==["dev0","mp1","mp2","rootfs"] and M.foreign_disks(VM,n)==["hostpci0","ide2","sata0","scsi1","usb0","virtiofs0","vmstate"] and M.foreign_disks(want,n)==[] and M.foreign_disks(v,n)==[],(M.foreign_disks(CT,n),M.foreign_disks(VM,n)))
O=M.own_volume
t("a disk is only its own by its whole name",all(O(x,n) for x in("lvm:vm-990001-disk-0,size=1G","dir:990001/vm-990001-disk-0.raw","file=zfs:subvol-990001-disk-1","volume=lvm:vm-990001-disk-0")) and
  not any(O(x,n) for x in("lvm:vm-9900011-disk-0","lvm:vm-99000-disk-1","lvm:vm-101-disk-0","dir:101/vm-990001-disk-0.raw","lvm:base-990001-disk-0","dir:990001/../101/vm-101-disk-0.raw","/dev/vm-990001-disk-0","lvm:vm-990001-disk-0/x","pbs:backup/vm/990001/2026","local:backup/vzdump-lxc-990001-2026_01_01-00_00_00.tar.zst","lvm:base-101-disk-0/vm-990001-disk-0","none","")))
t("data that is not in the backup",M.data_outside("lxc",M.parse_conf(CT)[0])==["mp1","mp2"] and M.data_outside("vm",M.parse_conf(VM)[0])==["sata0","virtiofs0"] and M.data_outside("vm",{"scsi0":"a:vm-1-disk-0,backup=0"})==["scsi0"])

# ---------- a Proxmox that is played here: two nodes, a container, a VM, a storage and backups
P=T/"pve"; CONF1=re.sub(r"(?m)^(tags|mp\d|dev0|lxc|hookscript|lock|unused0).*\n","",CT.split("\n[before]")[0]).replace("990001","101")+"\n"
VM1="agent: 1\nboot: order=scsi0\ncores: 2\nmemory: 2048\nname: db01\nnet0: virtio=BC:24:11:AA:BB:01,bridge=vmbr0\nonboot: 1\nostype: l26\nscsi0: local-lvm:vm-201-disk-0,size=8G\nsmbios1: uuid=8f1d3c0a-0000-4000-8000-000000000001\n"
class Down(BaseException): pass
class World:
    def __init__(w):
        shutil.rmtree(P,ignore_errors=True); shutil.rmtree(T/"log",ignore_errors=True); shutil.rmtree(T/"etc",ignore_errors=True); (T/"etc/systemd/system").mkdir(parents=True); (T/"log").mkdir(); (T/"run").mkdir(exist_ok=True)
        for x in("node-01","node-02"):
            for y in("lxc","qemu-server"): (P/"nodes"/x/y).mkdir(parents=True)
        (P/".members").write_text(json.dumps({"nodename":"node-01","cluster":{"name":"lab4669","quorate":1},"nodelist":{"node-01":{"online":1,"ip":"10.10.0.1"},"node-02":{"online":1,"ip":"10.10.0.2"}}}))
        w.vols={"local-lvm:vm-101-disk-0","local-lvm:vm-201-disk-0"}; w.on={101,201}; w.ran=[]; w.net=False; w.tasks=[]; w.shared=0; w.kind="lvmthin"; w.jobs=[]; w.old=False; w.vzdumps=[]; w.boots={}; w.kvm=""; w.hook=lambda c: None; w.timers=set(); w.came={"deb.debian.org":10**6}; w.log=lambda n: ""
        w.units={"nginx.service","ssh.service"}; w.dead=lambda n,boot: set(); w.answer=lambda n: ("ok","2 pakketten bijgewerkt"); w.asked=["passed GET deb.debian.org"]; w.src=["http://deb.debian.org/debian/"]; w.os="debian"; w.family=""; w.ver="13"; w.free=2**40; w.mem=2**24; w.extra=""; w.flaws=lambda: ""; w.updated=set(); w.shell=[]; w.way=[]; w.nested=set(); w.silent=lambda n,boot: False; w.moves=lambda: False
        w.size=2**41; w.thin=(40,5); w.more=lambda n,boot: ""; (P/"storage.cfg").write_text("lvmthin: local-lvm\n\tthinpool data\n\tvgname pve\n\tcontent images\n")
        w.conf("node-01",101,CONF1); w.conf("node-01",201,VM1); now=int(time.time())
        w.backups=[{"volid":f"backups:backup/vzdump-{k}-{i}-2026_01_01-00_00_0{a}.tar.zst","vmid":i,"ctime":now-3600*(5-a),"size":10**9,"subtype":k,"conf":c,"content":"backup"} for k,i,c in(("lxc",101,CONF1),("qemu",201,VM1)) for a in(1,2)]
        w.keep()
    def path(w,n,node=None):
        got=[f for f in (P/"nodes").glob(f"*/*/{n}.conf") if not node or f.parts[-3]==node]; return got[0] if got else None
    def conf(w,node,n,text,kind=None):
        f=P/"nodes"/node/(kind or ("qemu-server" if "scsi0" in text or "name: " in re.sub("hostname: ","",text) else "lxc"))/f"{n}.conf"; f.write_text(text); return f
    def keep(w): w.was=({f:f.read_text() for f in (P/"nodes").glob("*/*/*.conf")},set(w.vols),set(w.on))
    def whole(w): return ({f:f.read_text() for f in (P/"nodes").glob("*/*/*.conf")},w.vols,w.on)==w.was
    def clean(w): return w.whole() and not w.net and not w.timers and not list((P/"nightshift-copies").glob("*"))
    def did(w,rx): return [c for c in w.ran if re.search(rx,c)]
    def run(w,node,a,data=None):
        c=" ".join(a); w.ran.append(f"{node}: {c}"); w.hook(c); R=M.Result
        if a[0] in("pct","qm") and a[1] in("exec","guest"):
            if a[1:3]==["guest","cmd"]: return R(0,json.dumps({"id":w.os,"pretty-name":w.os}) if a[4]=="get-osinfo" else "")
            n,args=int(a[2] if a[0]=="pct" else a[3]),a[a.index("--")+1:]
            if n not in w.on: return R(255,"","not running")
            if w.silent(n,w.boots.get(n,0)): return R(255,"","QEMU guest agent is not running")
            rc,out=w.guest(n,args)
            return R(rc,out) if a[0]=="pct" else R(0,json.dumps({"exited":1,"exitcode":rc,"out-data":out})) if rc!=255 else R(255,"","no answer")
        if a[0]=="pvesh":
            p=a[2]
            if p=="/cluster/resources": return R(0,json.dumps([{"vmid":int(f.stem),"type":"lxc" if f.parent.name=="lxc" else "qemu","node":f.parts[-3],"status":"running" if int(f.stem) in w.on else "stopped","name":(re.search(r"(?m)^(?:host)?name: (.*)",f.read_text()) or ["",f.stem])[1]} for f in (P/"nodes").glob("*/*/*.conf")]))
            if p.endswith("/tasks"): return R(0,json.dumps(w.vzdumps if "vzdump" in a else w.tasks))
            if p=="/cluster/backup": return R(0,json.dumps(w.jobs))
            if p.endswith("/storage"): return R(0,json.dumps([{"storage":"local-lvm","content":"images,rootdir","active":1,"avail":w.free,"total":w.size,"type":w.kind,"shared":w.shared},{"storage":"backups","content":"backup","active":1,"shared":1,"type":"dir"}]))
            if p.endswith("/content"): return R(0,json.dumps([{k:v for k,v in b.items() if k!="conf"} for b in w.backups]))
        if a[0]=="grep": return R(0 if node in w.nested else 1)
        if a[0]=="python3": return R(0,"moves\n" if w.moves() and a[5:]==["/var/run/qemu-server/990001.serial0"] else "")
        if a[:2]==["pvesm","extractconfig"]: return R(0,next(b["conf"] for b in w.backups if b["volid"]==a[2]))
        if a[:2]==["pvesm","list"]: return R(0,"Volid Format Type Size VMID\n"+"".join(f"{v} raw {'backup' if 'backup/' in v else 'images'} 1 {m[1]}\n" for v in sorted(w.vols) if (m:=re.search(r"-(\d+)-",v)) and m[1]==a[4]))
        if a[:2]==["pvesm","alloc"]: w.vols.add(f"{a[2]}:{a[3]+'/' if w.kind=='nfs' else ''}{a[4]}"); w.hook("ALLOCATED"); return R(0)
        if a[:2]==["pvesm","free"]: w.vols.discard(a[2]); return R(0)
        if a[0]=="lvs": return R(0,json.dumps({"report":[{"lv":[{"vg_name":"pve","lv_name":"other","data_percent":"99"},{"vg_name":"pve","lv_name":"data","data_percent":str(w.thin[0]),"metadata_percent":str(w.thin[1]),"lv_size":str(w.size),"lv_metadata_size":str(2**30),"chunk_size":"65536"}]}]}))
        if a[0]=="date": return R(0,f"{int(time.time())}\n")
        if a[0]=="cat": return R(0,Path(a[1]).read_text()) if Path(a[1]).exists() else R(1)
        if a[:2]==["pct","restore"]: return w.restore(node,int(a[2]),a[3],a,"lxc")
        if a[:2]==["qm","create"]: return w.restore(node,int(a[2]),a[4],a,"qemu-server")
        if a[0] in("pct","qm"):
            n=int(a[2]); f=w.path(n,node)
            if not f or (f.parent.name=="lxc")!=(a[0]=="pct"): return R(2,"","does not exist")
            text=f.read_text()
            if a[1]=="status": return R(0,"status: "+("running" if n in w.on else "stopped"))
            if a[1]=="start":
                if "lock:" in text: return R(1,"","locked")
                if a[0]=="pct" and len(a)>3: return R(255,"","Unknown option: timeout\n400 unable to parse option\npct start <vmid> [OPTIONS]\n")
                if n>990000 and w.kvm: return R(255,"",w.kvm)
                w.on.add(n); w.boots[n]=w.boots.get(n,0)+1
            if a[1]=="stop": w.on.discard(n)
            if a[1]=="unlock": f.write_text(re.sub(r"(?m)^lock: .*\n","",text))
            if a[1]=="set": f.write_text(re.sub(rf"(?m)^{a[3][2:]}: .*",f"{a[3][2:]}: {a[4]}",text))
            if a[1]=="destroy":
                if n in w.on: return R(1,"","is running")
                for v in re.findall(r"(?m)^(?:rootfs|mp\d+|scsi\d+|unused\d+): ([^,\n]+)",text): w.vols.discard(v)
                f.unlink()
            return R(0)
        s=a[2] if a[0]=="sh" else ""
        if "changed meanwhile" in s:
            q=subprocess.run([*a[:6],"true"],capture_output=True,text=True); return w.run(node,a[6:]) if q.returncode==0 else R(q.returncode,"",q.stderr)
        if 'cat >"$1.new" && mv' in s and "exit 99" in s: q=subprocess.run(a,input=data,capture_output=True,text=True); return R(q.returncode,q.stdout,q.stderr)
        if 'grep -q nodename' in s: q=subprocess.run(a,capture_output=True,text=True); return R(q.returncode,q.stdout,q.stderr)
        if "wc -c" in s: return R(0,str(len(data.encode())))
        if "VERSION = " in s: return R(0,"none\n")
        if "MemAvailable" in s: return R(0,f"MemAvailable: {w.mem} kB\ncpus=4\n")
        if "nightshift-copies" in c or "disable --quiet --now nightshift-copies" in s:
            if "disable" in s: w.timers.discard(node)
            elif "enable" in s: w.timers.add(node)
            return R(0)
        if "rules=" in s:
            if not w.net: return R(0,"eof=")
            up=[("veth" if f.parent.name=="lxc" else "tap")+f"{n}i0" for n in sorted(w.on) if (f:=w.path(n)) and "nsprobe" in f.read_text()]
            return R(0,w.flaws() or look(" ".join(["nsprobe-gw0",*up]),"".join(f"at={x} nsprobe\n" for x in up)))
        if "ip netns add" in s: w.net=True; return R(0)
        if "ip netns del" in s: w.net=False; return R(0,"eof=")
        if "gateway-probe.log.came" in s: return R(0,json.dumps(w.came))
        if "cat /run/nightshift-gateway-probe.log" in s: return R(0,"ready\n"+"\n".join(w.asked)+"\n")
        return R(0)
    def restore(w,node,n,vol,a,sub):
        """The way Proxmox does it: first only a lock, and then once the whole of it, with the options that were given already in there."""
        o={a[i][2:]:a[i+1] for i in range(4,len(a)) if a[i][:2]=="--"}; w.given=o
        if w.old and sub!="lxc": return M.Result(255,"","400 Parameter verification failed.\narchive: option conflicts with other options (description net0 onboot)\n")
        b=next(b for b in w.backups if b["volid"]==vol); d=re.sub(r"-\d+-disk",f"-{n}-disk",b["conf"]); f=P/"nodes"/node/sub/f"{n}.conf"
        if w.kind=="nfs": d=re.sub(rf"local-lvm:(vm-{n}-)",rf"local-lvm:{n}/\1",d)
        assert not w.path(n); f.write_text("lock: create\n"); w.vols|=set(re.findall(rf"local-lvm:\S*?-{n}-disk-\d+",d)); w.hook("HALFWAY")
        for k in o.keys()-{"storage","start","description","unprivileged","archive"}: d=re.sub(rf"(?m)^{k}: .*\n","",d)+f"{k}: {o[k]}\n"
        f.write_text(f"#{o['description']}\n"+re.sub(r"(?m)^#.*\n","",d)); w.hook("RESTORED"); return M.Result(0)
    def guest(w,n,a):
        here=w.units-w.dead(n,w.boots.get(n,0)); s=a[2] if a[:2]==["sh","-c"] else ""
        if s:
            if "systemctl reboot" in s: w.boots[n]=w.boots.get(n,0)+1
            return 0,""
        if a[0]=="cmd.exe": return 0,""
        if a[0]=="powershell.exe":
            if "-EncodedCommand" in a:
                text=base64.b64decode(a[a.index("-EncodedCommand")+1]).decode("utf-16-le"); w.shell.append(text); return 0,"" if "NetAdapter" in text else f"path=C:\\agent.ps1\nsize={len(M.AGENT_PS1.strip(chr(10)))}\n"
            a=["sh",M.AGENT,*a[a.index("-File")+2:]]
            if a[2]=="probe": return 0,"os=mswindows\nfamily=windows\npretty=Windows Server 2025\n"
            if a[2]=="way": w.way=a[3:]; return 0,"way=1\n"
            if a[2]=="reboot": w.boots[n]=w.boots.get(n,0)+1; return 0,""
        if a[1]!=M.AGENT: return 1,""
        v=a[2]
        if v=="probe": return 0,f"family={w.family or w.os}\nos={w.os}\nver={w.ver}\npretty={w.os} {w.ver}\n"
        if v=="pulse": return 0,"".join(f"unit={u}\n" for u in sorted(here))+("port=80\n" if "nginx.service" in here else "")+w.extra+w.more(n,w.boots.get(n,0))+"pulse=1\n"
        if v=="sources": return 0,"".join(f"src={u}\n" for u in w.src)+"eof=1\n"
        if v=="works": return 0,"".join("w="+("200" if "nginx.service" in here else "")+"\n" for _ in a[3:])
        if v=="bootid": return 0,f"boot-{n}-{w.boots.get(n,0)}\n"
        if v=="start": w.started=a[3:]; w.job=next(x[3:] for x in a if x.startswith("id=")); w.updated.add((n,a[3])); w.hook("UPDATE"); return 0,""
        if v=="poll": r,m=w.answer(n); return 0,f"id={w.job}\nstate=done\nresult={r}\nmsg={m}\nlog={base64.b64encode(w.log(n).encode()).decode() if (off:=int(a[3]))==0 else ''}\n" if m!="BUSY" else f"id={w.job}\nstate=running\nlog={base64.b64encode(w.log(n).encode()).decode() if int(a[3])==0 else ''}\n"
        if v=="packs": return 0,"r=\nr=curl|8.0|8.1|0\nd=\n"+"".join(f"d={x}\n" for x in(("openssl|3.0|3.1|1","curl|8.0|8.1|0") if (n,"update") in w.updated else ()))+"eof=1\n"
        return 0,""
W=World(); M.Node.run=lambda self,a,data=None,timeout=60,on_line=None: W.run(self.name,list(a),data)
def cfg(**k): return {**M.DEFAULTS,"language":"nl",**k}
def go(target="101",c=None,**k):
    for s in(signal.SIGTERM,signal.SIGHUP,signal.SIGINT): signal.signal(s,signal.default_int_handler if s==signal.SIGINT else signal.SIG_DFL)
    with quiet(): return M.Rehearsal(c or cfg(),target,**k).rehearse()
# whatever happened: the real machines were only looked at
LOOKED=r": (pct exec|qm guest exec|pct status|qm status|qm guest cmd) (101|201)\b"
def only_looked():
    odd=[c for c in W.ran if re.search(r"(?<!\.)\b(101|201)\b",re.sub(r"backups:\S+|\d+/vm-\S+","",c)) and not re.search(LOOKED,c) and "pvesh get" not in c and "nodelist" not in c]
    did=[c for c in W.did(r"(exec|--) (101|201)") if re.search(r"agent\.sh (start|works|prereboot)|reboot",c)]
    return not odd and not did or (odd,did)

for who,name in(("101","web01"),("201","db01")):
    W=World(); d=go(who)
    t(f"{name}: good, with what was tried",d["s"]=="good" and d["tested"]=={"openssl":"3.1","curl":"8.1"} and "2 pakketten" in d["why"] and not d["left"],d)
    t(f"{name}: nothing is left and the real one was only looked at",W.clean() and only_looked() is True,(only_looked(),list((P/"nightshift-copies").glob("*")),W.net,W.timers,W.vols,W.on))
    I=lambda rx: next((i for i,c in enumerate(W.ran) if re.search(rx,c)),-1)
    t(f"{name}: in the right order",0<I("nightshift-copies.service")<I("type bridge")<I(r"pct restore 990001|qm create 990001")<I(r"(pct|qm) start 990001")<I(r"set 990001 --net0")<I(r"exec 990001 .*-- sh -c exit 0$")<I(r"agent\.sh start update")<I(r"systemctl reboot")<I("destroy 990001"),W.ran)
    t(f"{name}: restarted once, updated through the gateway",W.boots[990001]==2 and "proxy=http://169.254.77.1:3142" in W.started and "extras=" in W.started,(W.boots,W.started))
gets=lambda took,pace=1: M.Restart.gets(type("J",(),{"took":took,"t":type("T",(),{"pace":pace})})); took=[]; real_gets=M.Restart.gets; M.Restart.gets=staticmethod(lambda job: took.append(job.took) or real_gets(job)); W=World(); go("201"); M.Restart.gets=staticmethod(real_gets)
t("a slow copy gets three times its own start to come back, never less than ten minutes and never more than thirty",[gets(x) for x in(0,60,400,9999)]==[600,600,1200,1800] and [gets(x,4) for x in(0,400)]==[2400,4800] and len(took)==1 and 0<took[0]<60,took)
t("it is remembered",M.rehearsed()["201"]["s"]=="good" and M.rehearsal_state(M.rehearsed()["201"])[0]=="good")
# a VM without hardware help, or on a node that is a virtual machine itself, gets four times as long for everything, and the whole of it does too
SER="serial0: socket\n"
def patient(nested=(),conf="",moves=False,silent=lambda n,boot: n>990000,who="201"):
    """How long the program waits for a copy that never answers, and what it says then."""
    global W
    W=World(); W.nested=set(nested); W.silent=silent; W.moves=lambda: moves; f=W.path(201); f.write_text(VM1+conf); W.backups[-1]["conf"]=VM1+conf; W.keep(); a=time.time(); d=go(who); return time.time()-a,d,re.findall(r"RuntimeMaxSec=(\d+)"," ".join(W.ran))
a,b,c,n2=patient(),patient(nested={"node-01"}),patient(conf="kvm: 0\n"),patient(nested={"node-02"})
t("a copy that does not answer: cannot be judged",all(x[1]["s"]=="unknown" and "geeft geen antwoord" in x[1]["why"] and W.clean() for x in(a,b,c,n2)),(a,b))
t("without hardware help, or on a node that is a virtual machine itself, it is waited for four times as long",6<=a[0]<18<24<=min(b[0],c[0]) and n2[0]<18,(a[0],b[0],c[0],n2[0]))
t("and the whole of it has room for that",a[2]==n2[2]==[str(5*3600)] and b[2]==c[2]==[str(17*3600)],(a[2],b[2],c[2],n2[2]))
M.CPUINFO="/nowhere"; t("a node of which that cannot be seen: no extra time, and nobody falls over it",(lambda n: (setattr(n,"run",lambda *a,**k: M.Result(255,"","no route")),n.virtual,n.inner)[1:])(M.Node("node-03"))==(False,None))
a=patient(conf=SER,moves=True); b=patient(conf=SER); c=patient(moves=True); t("its console still moves: it was still starting, and that is said. Without that, or without a console, it gives no answer",
  a[1]["s"]=="unknown" and a[1]["why"]=="de kopie was na 10 minuten nog aan het opstarten" and all("geeft geen antwoord" in x[1]["why"] for x in(b,c)),(a[1]["why"],b[1]["why"],c[1]["why"]))
M.Restart.gets=staticmethod(lambda job: 2); a=patient(conf=SER,moves=True,silent=lambda n,boot: n>990000 and boot>1); b=patient(silent=lambda n,boot: n>990000 and boot>1); M.Restart.gets=staticmethod(real_gets)
t("the same after the restart",a[1]["s"]==b[1]["s"]=="unknown" and "nog aan het opstarten" in a[1]["why"] and "kwam na de herstart niet terug" in b[1]["why"] and W.clean(),(a[1],b[1]))
# Proxmox gives up on a VM that takes longer than half a minute to start, unless it is told how long it may take
def limit(who,nested=()):
    global W
    W=World(); W.nested=set(nested); d=go(who); n=[c.split(" start ")[1].split()[1:] for c in W.did(r"(pct|qm) start 99")]; return d["s"],n
got=[limit("201"),limit("201",{"node-01"}),limit("101"),limit("101",{"node-01"})]
t("a VM gets longer to start than Proxmox gives by itself, below our own limit, and a container is not asked such a thing",got==[("good",[["--timeout","240"]]),("good",[["--timeout","960"]]),("good",[[]]),("good",[[]])],got)
KVM="start failed: command '/usr/bin/kvm -id 990001 -name 'db01,debug-threads=on' -no-shutdown -chardev 'socket,id=qmp,path=/var/run/qemu-server/990001.qmp,server=on,wait=off' "+"-device 'pci-bridge,id=pci.1' "*90+"-machine 'type=pc'' failed: "
def broken_start(text):
    global W
    W=World(); W.kvm=text; return go("201")["why"],W.clean()
got=[broken_start(KVM+x) for x in("got timeout\n","exit code 1\n")]+[broken_start("kvm: -netdev x: no such device\nstart failed: QEMU exited with code 1\n")]
t("a VM that does not start: the reason is told, and not the command",got==[(f"de kopie start niet: start failed: {x}",True) for x in("got timeout","exit code 1","QEMU exited with code 1")],got)
def boots(dead,wait,nested=("node-01",)):
    """Its restart takes so long that these services are not there when the time is over; `wait` is what the machine itself says is still to come."""
    global W
    W=World(); W.nested=set(nested); f=W.path(201); f.write_text(VM1); W.backups[-1]["conf"]=VM1; W.keep()
    W.dead=lambda n,b: set(dead) if n>990000 and b>1 else set(); W.more=lambda n,b: "".join(f"wait={x}\n" for x in wait) if n>990000 and b>1 else ""; return go("201")
a,b,c,d=boots(["ssh.service"],["ssh.service"]),boots(["ssh.service","nginx.service"],["ssh.service"]),boots(["ssh.service"],[]),boots(["ssh.service"],["ssh.service"],())
t("a slow VM that is still starting services when its time is over: that is not broken, so it cannot be judged",a["s"]=="unknown" and a["why"]=="de kopie was na 20 minuten nog aan het opstarten" and W.clean(),a)
t("what is certainly gone is named, and nothing that only waits for its turn",b["s"]=="bad" and "nginx" in b["why"] and "ssh" not in b["why"] and "tcp" not in b["why"],b)
t("not waiting for anything, or on an ordinary computer: it does not work any more",c["s"]==d["s"]=="bad" and "ssh" in c["why"] and "ssh" in d["why"],(c,d))
now={"node":"node-01","pid":os.getpid(),"run":"x"}; W=World(); (P/"nightshift-copies/busy").mkdir(parents=True); lock=P/"nightshift-copies/busy"; age=6*3600; busy=[]; real=M.ClusterLock.busy.__func__; M.ClusterLock.busy=classmethod(lambda cls,cl: cls.owner())
for more in({},{"pace":4}): (lock/"owner").write_text(json.dumps({**now,**more})); os.utime(lock,(time.time()-age,)*2); busy.append(bool(M.CopyLock.busy(M.Cluster(cfg()))))
M.ClusterLock.busy=classmethod(real); t("nobody takes the lock of a slow one for left behind",busy==[False,True],busy)
# what comes out of a serial port, over a real socket. A short path: such a name has a limit
box=Path(tempfile.mkdtemp(prefix="ser",dir="/tmp")); port=socket.socket(socket.AF_UNIX); port.bind(str(box/"s")); port.listen(1)
def console(say):
    def talk():
        c,_=port.accept(); [(time.sleep(.2),c.sendall(x)) for x in say]; time.sleep(2 if say!=[b""] else 0); c.close()
    x=threading.Thread(target=talk,daemon=True); x.start(); out=subprocess.run([sys.executable,"-I","-c",M.CONSOLE,"1.5",str(box/"none"),str(box/"s")],capture_output=True,text=True); x.join(5); return out.stdout.strip(),out.returncode
got=[console(x) for x in([b"[  OK  ] Started x\r\n"],[b"\r\n  "],[],[b""])]; t("reading a console: something comes, only white space, nothing, and one that closes",got==[("moves",0),("",0),("",0),("",0)],got); port.close(); shutil.rmtree(box)
DEAD=lambda after,only=None: lambda n,boot: {"nginx.service"} if n>990000 and boot>=after and (only is None or boot==only) else set()
W=World(); W.dead=DEAD(2); d=go(); t("something that worked does not after two restarts: bad",d["s"]=="bad" and "nginx" in d["why"] and "tcp:80" in d["why"] and W.boots[990001]==3 and W.clean(),d)
W=World(); W.dead=DEAD(2,2); d=go(); t("wrong only once: cannot be judged",d["s"]=="unknown" and "tweede wel" in d["why"] and W.clean(),d)
W=World(); W.dead=DEAD(1); d=go(c=cfg(machines={"101":{"must_work":["http://127.0.0.1/"]}})); t("what must work did not work in the copy: never good",d["s"]=="unknown" and "vooraf al niet" in d["why"] and W.clean(),d)
W=World(); W.dead=lambda n,b: W.units if n>990000 else set(); d=go(); t("nothing to compare: cannot be judged",d["s"]=="unknown" and "niets om te vergelijken" in d["why"] and W.clean(),d)
W=World(); W.answer=lambda n: ("failed","upgrade mislukt: E: Sub-process /usr/bin/dpkg returned an error code (1)"); d=go(); t("the update itself fails, twice: bad",d["s"]=="bad" and "upgrade mislukt" in d["why"] and len(W.did("start update"))==2 and W.clean(),d)
W=World(); L=[("failed","upgrade mislukt: x"),("ok","1")]; W.answer=lambda n: L.pop(0) if len(L)>1 else L[0]; d=go(); t("fails only once: cannot be judged",d["s"]=="unknown" and "tweede keer" in d["why"] and W.clean(),d)
W=World(); W.answer=lambda n: ("failed","geen enkele repo bereikbaar"); d=go(); t("no source within reach: cannot be judged",d["s"]=="unknown" and W.clean(),d)
W=World(); W.asked.append("refused CONNECT evil.example not-on-the-list"); d=go(); t("wants to go somewhere else: cannot be judged, by name",d["s"]=="unknown" and "evil.example" in d["why"] and W.clean(),d)
W=World(); W.asked.append("lost GET deb.debian.org TimeoutError"); d=go(); t("a source that did not answer: never good",d["s"]=="unknown" and "deb.debian.org" in d["why"] and W.clean(),d)
W=World(); W.came={}; W.answer=lambda n: ("failed","upgrade mislukt: x"); d=go(); t("it failed and nothing came in: says nothing about the update",d["s"]=="unknown" and "niets binnen" in d["why"] and W.clean(),d)
def raised(f,*a,**k):
    try: f(*a,**k)
    except (M.Fail,M.Skip,M.Usage,ValueError) as e: return str(e) or "?"
    return ""
# good is only what stays good, all of it together
COPY=lambda n: n>990000
def looks(f):
    """dead() by the number of the look since this start of the copy."""
    seen={}
    def dead(n,boot):
        if not COPY(n): return set()
        seen[boot]=seen.get(boot,0)+1; return f(boot,seen[boot])
    return dead
Q={"queue.service"}
for name,f in {"there in the first look only":lambda b,i: Q if b>1 and i>1 else set(),"there every other look":lambda b,i: Q if b>1 and i%2 else set(),"gone for good a moment after the start":lambda b,i: Q if b>1 and i>3 else set()}.items():
    W=World(); W.units|=Q; W.dead=looks(f); d=go(); t(f"a service that is {name}, after the update: bad",d["s"]=="bad" and "queue" in d["why"] and W.clean(),d)
W=World(); W.units|=Q; W.dead=looks(lambda b,i: Q if b>1 and i<5 else set()); d=go(); t("a service that is only slow is not broken",d["s"]=="good",d)
n_=[0]
def fell(n,boot): n_[0]+=1; return f"again={n_[0]} queue.service\n" if COPY(n) and boot>1 else ""
W=World(); W.units|=Q; W.more=fell; d=go(); t("a service that is there in every look, but was started anew in between: bad",d["s"]=="bad" and "queue" in d["why"],d)
W=World(); W.units|=Q; W.more=lambda n,b: "again=3 queue.service\n" if COPY(n) else ""; d=go(); t("started anew a few times and steady since: good",d["s"]=="good",d)
# started for a moment and ended well, with its socket open: snapd without snaps does that after every start
REST="rest=queue.service\n"
for name,f in {"after the update":lambda b,i: Q if b>1 and i>2 else set(),"every time":lambda b,i: Q if i>6 else set()}.items():
    W=World(); W.units|=Q; dead=looks(f); W.dead=lambda n,b,dead=dead: dead(n,b); W.more=lambda n,b: REST if COPY(n) else ""; d=go(); t(f"a service that stands ready for whoever asks for it, {name}: good",d["s"]=="good" and W.clean(),d)
W=World(); W.units|=Q; W.dead=lambda n,b: Q if COPY(n) and b>1 else set(); W.more=lambda n,b: "rest=other.service\n" if COPY(n) else ""; d=go(); t("and one of which that is not said: bad, and only that one",d["s"]=="bad" and "queue" in d["why"] and "other" not in d["why"],d)
W=World(); W.units|=Q; W.dead=lambda n,b: Q if COPY(n) else set(); W.more=lambda n,b: REST if COPY(n) else ""; d=go(); t("standing ready is not running: what never ran in the copy was not tried",d["s"]=="unknown" and "queue" in d["why"],d)
# what is broken, and what the agent says itself
FW="failed=nftables.service\n"
W=World(); W.more=lambda n,b: FW if COPY(n) and b>1 else ""; d=go(); t("something that does its work once and stops fails after the update: bad",d["s"]=="bad" and "nftables" in d["why"] and W.clean(),d)
W=World(); W.more=lambda n,b: FW if COPY(n) else ""; d=go(); t("it failed before the update too: that is not the update",d["s"]=="good",d)
W=World(); W.more=lambda n,b: "" if not COPY(n) else "busy=nftables.service\n" if b==1 else FW; d=go(); t("nor when it was still trying before the update",d["s"]=="good",d)
SICK=lambda what: (lambda n: ("ok",f"2 pakketten\nhealth=bad\nwarn={what}"))
W=World(); W.answer=SICK("service omgevallen sinds de update: nftables.service"); d=go(); t("the agent itself says it is not well after the update: never good",d["s"]=="unknown" and "nftables" in d["why"] and W.clean(),d)
W=World(); W.answer=SICK("iets anders\nwarn=service omgevallen sinds de update: backup-job.service "); W.more=lambda n,b: "job=backup-job.service\nfailed=backup-job.service\n" if COPY(n) else ""; d=go(); t("a job of a timer that cannot do its work in there says nothing",d["s"]=="good",d)
# what never ran in the copy was not tried
W=World(); W.dead=DEAD(1); d=go(); t("a service of the real machine that never runs in the copy: never good, by name",d["s"]=="unknown" and "nginx" in d["why"] and "echte machine" in d["why"] and W.clean(),d)
W=World(); W.units|=Q; W.dead=lambda n,b: Q if COPY(n) else set(); W.more=lambda n,b: "hand=queue.service\n" if not COPY(n) else ""; d=go(); t("one that somebody turned on by hand: told, and no more than that",d["s"]=="good" and any("queue" in x for x in d["notes"]),d)
W=World(); W.units|=Q; W.dead=looks(lambda b,i: Q if b==1 else set()); d=go(); t("one that is only there after the restart did run",d["s"]=="good" and not any("queue" in x for x in d["notes"]),d)
JOB="job=anacron.service\n"
W=World(); W.units|={"anacron.service"}; W.more=lambda n,b: JOB; W.dead=lambda n,b: {"anacron.service"} if COPY(n) and b>1 else set(); d=go(); t("a job that only has something to do at the first start is no service that went away",d["s"]=="good" and W.boots[990001]==2,d)
W=World(); W.units|={"anacron.service"}; W.more=lambda n,b: JOB; W.dead=lambda n,b: {"anacron.service"} if COPY(n) else set(); d=go(); t("and it is not missed in the copy either",d["s"]=="good" and not any("anacron" in x for x in d["notes"]),d)
# text from inside does not get at the screen
W=World(); EVIL="\x1b]0;x\x07\x1b[2J"+"y"*400+".service"; W.units|={EVIL}; W.dead=lambda n,b: {EVIL} if COPY(n) and b>1 else set(); d=go(); log=(M.LOGDIR/"rehearse"/d["run"]/"101.log").read_text()
t("no control characters from inside, and no endless names",d["s"]=="bad" and not re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]",json.dumps(d,ensure_ascii=False)+log.replace("\n","")) and len(d["why"])<250,d)
W=World(); W.log=lambda n: "a\x1b[2Jb\n"; W.asked=["passed GET deb.debian.org","refused CONNECT evil\x1b[2J.example not-on-the-list"]; d=go(); log=(M.LOGDIR/"rehearse"/d["run"]/"101.log").read_text(); t("nor from its log or from what it asked the gateway","\x1b" not in d["why"]+log and "evil[2J.example" in d["why"] and "a[2Jb" in log,(d,log))
# Windows is closed until it was proven. This is what opens with that one line
def windows(**k):
    global W
    W=World(); W.os="mswindows"; W.log=lambda n: "10:00:00 installeren: 2026-12 Update (KB5012345) (Version 1.2)\n"; [setattr(W,a,b) for a,b in k.items()]; M.PROOF["vm windows"]=True
    try: return go("201")
    finally: M.PROOF["vm windows"]=False
d=windows(); t("Windows, once opened: one way out for the whole machine, in place by its MAC, and good",d["s"]=="good" and W.way==["set","169.254.77.1:3142"] and any("BC-24-11-AA-BB-01" in x for x in W.shell) and W.clean() and only_looked() is True and not any(x.startswith("proxy=") for x in W.started),(d,W.way,W.shell[-1:]))
d=windows(asked=["passed CONNECT a.windowsupdate.com","refused CONNECT other.example not-on-the-list"]); t("Windows: another program that wants out says nothing about the update",d["s"]=="good",d)
d=windows(answer=lambda n: ("ok","BUSY"),log=lambda n: "10:00:00 downloaden: 2026-12 Update (KB5012345)\n",came={"a.windowsupdate.com":5}); t("Windows: nothing comes in while downloading: cannot be judged, never bad",d["s"]=="unknown" and "10 minuten niets" in d["why"] and W.clean(),d)
# beforehand: nothing is made at all
def before(name,word,who="101",never=None,c=None,**k):
    global W
    W=World(); [setattr(W,a,b) if a!="do" else b() for a,b in k.items()]; d=go(who,c)
    t(f"beforehand: {name}",d["s"]=="unknown" and word in d["why"] and (never is None or d["never"] is never) and not W.did("restore|qm create|type bridge|nightshift-copies.service") and not list((P/"nightshift-copies").glob("*")) and only_looked() is True,(d,W.did("restore|type bridge")))
before("another system","nog niet bij dit systeem",never=True,os="fedora",family="rpm",ver="44")
before("a relative of one that is proven","nog niet bij dit systeem",never=True,os="almalinux",family="rpm",ver="9.6")
before("another version of one that is proven","nog niet bij dit systeem",never=True,os="alpine",ver="3.19.1")
before("only a list of servers, that can name any place","vast adres",never=False,os="rocky",family="rpm",ver="9.6",src=["https://a.example/x/","mirrors:https://mirrors.example/list?repo=x"])
before("Windows","nog niet bij dit systeem","201",True,os="mswindows")
before("a database server","databaseserver",never=True,extra="unit=mysql.service\n")
before("a database that is proven, on another version of the system","databaseserver",never=True,extra="unit=postgresql@15-main.service\n",ver="12")
before("a domain controller","domeincontroller",never=True,extra="unit=samba-ad-dc.service\n")
before("a source inside that nobody chose","10.10.0.9:3142",src=["http://10.10.0.9:3142/debian"])
before("no room","vrije ruimte",free=4*2**30)
before("no memory","vrij geheugen",mem=1000*1024)
before("a storage that gets too full, though the copy fits","90%",size=100*2**30,free=13*2**30)
before("the pool itself is fuller than the storage says","90%",thin=(91,5)); before("the pool has room, but not for where everything is","90%",thin=(40,90))
before("the disks count whole: what the update writes has room as well","90%","201",size=60*2**30,free=13*2**30,thin=(40,5))
before("nobody knows how full the pool is","hoe vol",do=lambda: (P/"storage.cfg").write_text(""))
GW=lambda: cfg(machines={"101":{"gateway":True}})
def agree(names,marks=("bc:24:11:aa:bb:cc",)): (P/"nightshift-doors").mkdir(exist_ok=True); (P/"nightshift-doors/sources.json").write_text(json.dumps({"101":{"names":names,"marks":list(marks)}}))
EVILSRC=["http://deb.debian.org/debian/","https://evil.example/x"]
before("updates through the host: a source that somebody inside added","evil.example",c=GW(),src=EVILSRC,do=lambda: agree(["deb.debian.org"]))
before("updates through the host: nothing was agreed yet","nog niets over zijn bronnen",c=GW())
before("updates through the host: agreed for the machine that had this number before","andere machine",c=GW(),do=lambda: agree(["deb.debian.org"],["bc:24:11:00:00:01"]))
W=World(); agree(["deb.debian.org"]); W.keep(); d=go(c=GW()); t("updates through the host: only what was agreed, good",d["s"]=="good" and W.clean(),d); shutil.rmtree(P/"nightshift-doors")
for what,k,word in(("memory",{"mem":100*1024},"vrij geheugen"),("the storage",{"free":2**30},"90%")):
    W=World(); W.hook=lambda c,k=k: [setattr(W,a,b) for a,b in k.items()] if c=="RESTORED" else None; d=go(); t(f"{what} ran out while restoring: the copy is not turned on",d["s"]=="unknown" and word in d["why"] and not W.did("(pct|qm) start 99") and W.clean(),d)
SHORT=lambda **k: go(until=time.time()+2700+20,**k)
# a backup of all machines would take the copy along: that one goes first
def ahead(name,jobs,wait,who="101"):
    global W
    W=World(); W.jobs=jobs; naps=[]; clock=[0.0]; real=M.time
    class Clock:
        def __getattr__(self,k): return getattr(time,k)
        def time(self): return time.time()+clock[0]
        def sleep(self,x):
            if W.did("type bridge"): return time.sleep(x)
            naps.append(x); clock[0]+=60
            for j in W.jobs:
                if j.get("next-run") and j["next-run"]<=self.time(): j["next-run"]+=86400; W.tasks=[{"type":"vzdump","id":""}]; W.left=5
            if W.tasks: W.left-=1; W.tasks=W.tasks if W.left>0 else []
    for b in W.backups: b["ctime"]=int(b["ctime"])
    M.time=Clock()
    try: d=go(who)
    finally: M.time=real
    t(f"backup of all machines: {name}",bool(naps)==wait and d["s"]=="good" and W.clean(),(d,len(naps)))
soon=lambda m=10,**k: {"id":"backup-1","enabled":1,"all":1,"schedule":"02:00","next-run":int(time.time())+m*60,**k}
ahead("begins soon: the rehearsal waits until it is done",[soon()],True)
ahead("only tomorrow",[soon(600)],False); ahead("switched off",[soon(enabled=0)],False); ahead("on another node",[soon(node="node-02")],False)
ahead("only of chosen machines, or of a pool",[soon(all=0,vmid="101,102"),soon(all=0,pool="web")],False); ahead("of everything but one, and it does not say 'all'",[{k:v for k,v in soon(exclude="102").items() if k!="all"}],True)
before("a job from the time of vzdump.cron: a schedule, and not when","niet te zien wanneer",jobs=[{k:v for k,v in soon().items() if k!="next-run"}])
before("a backup job of an older Proxmox, without a time","niet te zien wanneer",jobs=[{"id":"x","all":1,"starttime":"02:00","dow":"sat"}])
W=World(); W.jobs=[soon()]; d=SHORT(); t("too little time after that backup: cannot be judged, and nothing is made",d["s"]=="unknown" and "te weinig tijd" in d["why"] and not W.did("type bridge|pct restore") and W.clean(),d)
W=World(); W.tasks=[{"type":"vzdump","id":"5"}]; old=M.Rehearsal.wait_backup; naps=[]
W.hook=lambda c: W.tasks.clear() if "/tasks" in c and len(W.did("/tasks"))>3 else None; d=go(); W.hook=lambda c: None; t("a backup is running: waited for",d["s"]=="good" and W.clean(),d)
# and one that somebody starts while the copy is there
W=World(); W.vzdumps=[{"type":"vzdump"}]; W.dead=DEAD(2); BK="backups:backup/vzdump-lxc-990001-2026_01_01-00_00_00.tar.zst"; W.vols.add(BK); W.keep(); d=go()
t("a backup ran meanwhile: never bad, it is told, and that backup stays",d["s"]=="unknown" and "liep er een backup" in d["why"] and "990001" in d["notes"][0] and BK in W.vols and W.clean(),d)
# never on the real network, not even switched off
for who in("101","201"):
    W=World(); seen=[]
    if who=="201": W.backups[2]["conf"]=W.backups[3]["conf"]=VM1+"net1: virtio=BC:24:11:AA:BB:02,bridge=vmbr1,firewall=1,tag=5\n"; W.conf("node-01",201,W.backups[3]["conf"]); W.keep()
    W.hook=lambda c: seen.append(W.path(990001).read_text()) if W.path(990001) else None; d=go(who)
    full=next(x for x in seen if "lock:" not in x); t(f"never on the real network, by itself or without a mark ({who})",d["s"]=="good" and all("vmbr" not in x for x in seen) and "onboot: 0" in full and M.copy_mark(full) and full.count("bridge=nsprobe,firewall=0,link_down=1")==full.count("net0:")+full.count("net1:"),full)
t("a Debian that was not proven: cannot be judged, by number and by name",[M.unproven("vm","debian",version=v) for v in(None,"13","trixie","12","bookworm")]==[""]*5 and all(M.unproven("vm","debian",version=v) for v in("11","bullseye","","forky","trixie/sid","14")))
ok=lambda kind,system,*v: [not M.unproven(kind,system,version=x) for x in v]
t("every system that was proven, as it writes its own version",all(ok("lxc","ubuntu","24.04","noble","22.04","jammy","26.04","resolute")+ok("vm","ubuntu","noble")+ok("vm","rocky","9.6","9")+ok("lxc","rocky","9.6","9","10.1")+ok("lxc","alpine","3.22.1","3.23","3.24.0")))
t("and no other: not a relative, not the version before or after it, not one that only looks like it",not any(ok("lxc","ubuntu","20.04","focal","24.10","24","","2.24.04")+ok("vm","ubuntu","jammy")+ok("lxc","rocky","8.10","11","90","")+ok("vm","rocky","8.10","10.1","90","")+ok("lxc","alpine","3.2","3.21.4","3","edge","3.25.0")+ok("vm","alpine","3.22.1")
    +[y for x in("rpm","almalinux","centos","rhel","ol","fedora","opensuse-leap","raspbian","linuxmint","devuan","arch","","debian ") for y in ok("lxc",x,None,"9.6","13","24.04")]))
DB=lambda *n,v="trixie",k="lxc",s="debian": M.unproven(k,s,n,v)
t("MariaDB and PostgreSQL where they were proven, by their package and their service",not any(DB(x) for x in("mariadb.service","mariadb-server","mariadb-server-core","mariadb-server-11.8","postgresql","postgresql-17","postgresql@17-main.service")) and not DB("mariadb.service","postgresql@17-main.service","nginx.service"))
t("not in another version, a VM or another system",all(DB("mariadb.service",v="bookworm") and DB("postgresql",k="vm") and DB("postgresql",v="noble",s="ubuntu") and DB("mariadb",v="3.22.1",s="alpine") for _ in(0,)))
t("no other database, also not next to one that is proven",all(DB("mariadb.service",x) for x in("mysql.service","mysqld.service","mysql-server-8.0","default-mysql-server","percona-server-server","percona-mariadb-server","mongod.service","redis-server.service","valkey.service","influxdb.service","elasticsearch.service","etcd.service","samba-ad-dc.service")))
row=lambda sys,key="101",**k: M.beforehand({"kind":"lxc","node":"node-01","id":key,"key":key,"os":"linux","sys":sys,**k},{})
W=World(); t("the name on the screen says enough, and what Proxmox calls it by itself does not",[bool(row(x)) for x in("Rocky 9.6","Rocky 10.1","Ubuntu 24.04","Alpine 3.23","Debian 13","Ubuntu","Centos","Linux","","AlmaLinux 9.6","CentOS Stream 9","Fedora 44","Rocky 8.10","Alpine 3.19","Fedora")]==[False]*9+[True]*6,[row(x) for x in("Rocky 9.6","Centos","CentOS Stream 9")])
for x in("Rocky Linux 9.6 (Blue Onyx)","Ubuntu 24.04.3 LTS","Alpine Linux v3.24"): t(f"as in {x}",not row(M.short_os(x)),M.short_os(x))
(T/"nobash").mkdir(); [((T/"nobash"/x).write_text(y),(T/"nobash"/x).chmod(0o755)) for x,y in(("timeout",'#!/bin/sh\nshift; exec "$@"\n'),("nc",'#!/bin/sh\necho "$*" >>"$SEEN"; exit $RC\n'))]
def reaches(rc): return subprocess.run(["/bin/sh","-c",M.REACHES],env={"PATH":str(T/"nobash"),"SEEN":str(T/"nobash/seen"),"RC":str(rc)}).returncode
t("a copy without bash finds the gateway too, and says so when it is not there",reaches(0)==0 and reaches(1)==1 and (T/"nobash/seen").read_text()=="-w 5 169.254.77.1 3142\n"*2 and "bash -c" in M.REACHES)
for o,f,v in(("rocky","rpm","9.6"),("ubuntu","debian","noble"),("alpine","alpine","3.24.1")): W=World(); W.os,W.family,W.ver=o,f,v; d=go(); t(f"a whole rehearsal of {o}",d["s"]=="good" and W.clean(),d)
W=World(); W.units|={"mariadb.service","postgresql@17-main.service"}; W.dead=lambda n,b: {"mariadb.service"} if COPY(n) and b>1 else set(); d=go(); t("a database that does not come back after the update: bad, and only that one",d["s"]=="bad" and "mariadb" in d["why"] and "postgresql" not in d["why"] and W.clean(),d)
W=World(); W.old=True; d=go("201"); t("a Proxmox that cannot give the options along: cannot be judged, and nothing was made",d["s"]=="unknown" and "te oud" in d["why"] and W.clean(),d)
# two clusters with one storage
t("every cluster begins at a number of its own",len({(P/".members").write_text(json.dumps({"nodename":"x","cluster":{"name":x}})) and M.copy_start() for x in("atlas","office","lab","home")})==4 and M.COPY_FIRST<=M.copy_start()<=M.COPY_LAST)
for kind,vol in(("lvm","local-lvm:vm-990001-"),("nfs","local-lvm:990001/vm-990001-")):
    W=World(); W.shared=1; W.kind=kind; had=[]
    W.hook=lambda c: had.append({v for v in W.vols if "990001" in v}) if c=="HALFWAY" else None; d=go(); t(f"shared storage ({kind}): the number is taken before the restore, and given back last",d["s"]=="good" and had and any(v.startswith(vol+"nightshift-") for v in had[0]) and W.clean() and "nightshift" in W.did("pvesm free")[-1],(d,had,W.did("pvesm")))
def rival(c):
    if c=="ALLOCATED" and not W.met: W.met=1; W.vols.add("local-lvm:vm-990001-nightshift-0123456789ab"); W.keep(); W.was=(W.was[0],{v for v in W.vols if "nightshift" not in v or "0123" in v},W.was[2])
W=World(); W.shared=1; W.met=0; W.hook=rival; d=go(); t("two clusters take the same number at the same moment: ours goes to another",d["s"]=="good" and W.clean() and W.did("restore 990002") and not W.did("restore 990001"),(d,W.vols))
before("the machine is off","staat uit",do=lambda: W.on.discard(101))
before("backup too old","geen bruikbare backup",do=lambda: [b.update(ctime=time.time()-8*86400) for b in W.backups])
before("backup of another machine with that number","geen bruikbare backup",do=lambda: [b.update(conf=b["conf"].replace("AA:BB:CC","00:00:00")) for b in W.backups])
before("guest agent off","guest agent",who="201",never=True,do=lambda: W.conf("node-01",201,VM1.replace("agent: 1\n","")))
before("disks on two storages","meer dan één opslag",never=True,do=lambda: W.conf("node-01",101,CONF1+"mp0: other:vm-101-disk-5,mp=/x,backup=1,size=1G\n","lxc"))
W=World(); W.conf("node-01",101,CONF1+"mp1: /srv/media,mp=/media\n","lxc"); d=go(); t("a folder of the host is not in the copy: never good",d["s"]=="unknown" and "niet in de backup: mp1" in d["why"] and W.did("start update"),d)

# ---------- while the copy is there, and what its result says
SLOW=lambda n: (time.sleep(1.5),("ok","1"))[1]
def during(**k):
    """These things change on the node while the copy is being updated."""
    global W
    W=World(); W.answer=SLOW; W.hook=lambda c: [setattr(W,a,b) for a,b in k.items()] if c=="UPDATE" else None; return go()
for what,k,word in(("the storage",{"free":2**35},"98% vol"),("the thin pool",{"thin":(97,5)},"97% vol"),("where the pool keeps everything",{"thin":(40,96)},"96% vol"),("the memory",{"mem":300*1024},"300 MB geheugen")):
    d=during(**k); t(f"{what} runs out while the copy is there: the copy goes, for the real machines",d["s"]=="unknown" and "andere machines" in d["why"] and word in d["why"] and W.did("nsprobe down") and W.clean() and only_looked() is True,d)
a,b=during(thin=(94,5),mem=600*1024),during(thin=("?",5)); t("getting fuller is no reason to stop, nor is a node that does not say how full it is",a["s"]==b["s"]=="good",(a,b))
# good is never said about something that was not seen
W=World(); W.more=lambda n,b: "" if COPY(n) else "port=8080\n"; d=go(); t("a port that is open on the real machine and never in the copy: never good, by number",d["s"]=="unknown" and "tcp:8080" in d["why"] and "echte machine" in d["why"] and W.clean(),d)
def opens(after):
    """A service that runs at once, and opens its port only so many looks after every start of the copy."""
    seen={}
    def more(n,b):
        if COPY(n): seen[b]=seen.get(b,0)+1
        return "" if COPY(n) and seen[b]<=after else "port=8080\n"
    return more
W=World(); W.more=opens(8); d=go(); t("a port that opens a while after its service started is waited for: good",d["s"]=="good" and any("tcp:8080" in x for x in d["notes"]),d)
W=World(); W.units|=Q; W.dead=lambda n,b: Q if COPY(n) else set(); W.more=lambda n,b: "" if COPY(n) else "hand=queue.service\nport=8080\n"; d=go(); t("it may be of something that was turned on by hand: told, and no more than that",d["s"]=="good" and any("queue" in x and "tcp:8080" in x for x in d["notes"]),d)
W=World(); W.units|=Q; W.dead=looks(lambda b,i: Q if i%2 else set()); d=go(); t("a service that comes and goes in the copy, before the update as well: never good, by name",d["s"]=="unknown" and "queue" in d["why"] and W.clean(),d)
# what was looked at is in the result, also when it went wrong
SEEN=lambda d: [x for x in d["notes"] if x.startswith("gecontroleerd op een kopie van de backup van ")]
W=World(); a=go(); W=World(); W.dead=DEAD(2); b=go(); t("which services and ports were looked at, and of when the backup was",all(len(SEEN(d))==1 and "nginx, ssh, tcp:80" in SEEN(d)[0] and time.strftime("%d-%m-%Y",time.localtime(W.backups[1]["ctime"])) in SEEN(d)[0] for d in(a,b)) and (a["s"],b["s"])==("good","bad"),(a,b))
W=World(); W.units|={f"s{i:02}.service" for i in range(40)}; a=SEEN(go())[0]; t("and never an endless list",a.endswith(" ...") and a.count(",")==11,a)
# five answers: good, went wrong, too little proof, not possible, and nothing was tried
def told(**k):
    global W
    W=World(); [setattr(W,a,b) if a!="do" else b() for a,b in k.items()]
    for s in(signal.SIGTERM,signal.SIGHUP): signal.signal(s,signal.SIG_DFL)
    with quiet() as o: M.cmd_rehearse(["101"])
    with quiet() as again: M.cmd_rehearse([])
    x=M.rehearsal_rows(["101"])[0]; words=("goed","ging mis","niet te beoordelen","kan niet","niet uitgevoerd"); return [w for w in words if f"web01: {w}" in o.getvalue()],[w for w in words if f"web01: {w}" in again.getvalue()],x["none"]
a=[told(),told(dead=DEAD(2)),told(dead=DEAD(2,2)),told(os="fedora",family="rpm",ver="44"),told(do=lambda: W.backups.clear()),told(free=4*2**30),told(do=lambda: W.on.discard(101))]; one=lambda w,none=False: ([w],[w],none)
t("five answers, each with its own word",a==[one("goed"),one("ging mis"),one("niet te beoordelen"),one("kan niet")]+[one("niet uitgevoerd",True)]*3,a)
t("one of before this version, of which that is not known, is not called untried",[M.not_done(x) for x in({"run":"x"},{"run":"x","ran":True},{"run":"x","ran":False},{},None,{"at":0,"go":1})]==[False,False,True,True,True,True])
# to Proxmox, and to whoever asks it, the copy of a VM is not a second one with the same name
a=M.strip_copy("vm",VM,n,mark); t("a VM: another name in Proxmox, and a container keeps its hostname","\nname: nightshift-copy-db01\n" in a and "nightshift-copy-nightshift" not in M.strip_copy("vm",a,n,mark) and "\nhostname: web01\n" in M.strip_copy("lxc",CT,n,mark),a)
t("a card for large packets: the closed network has the ordinary size, and Proxmox refuses to start one that wants more",not any("mtu" in M.copy_net(x) for x in("virtio=BC:24:11:AA:BB:01,bridge=vmbr0,mtu=9000","name=eth0,bridge=vmbr0,hwaddr=BC:24:11:AA:BB:01,mtu=9000,type=veth")))

# ---------- it stops halfway, at every step
STEPS=("type bridge","HALFWAY","RESTORED","start 990001","set 990001 --net0","start update","systemctl reboot","agent.sh pulse")
for step in STEPS:
    for who in("101","201"):
        W=World(); once=[1]
        def hook(c,step=step):
            if step in c and once and (step!="agent.sh pulse" or "990001" in c): once.pop(); raise M.Halt
        W.hook=hook; d=go(who); t(f"stopped at '{step}' ({who}): cleaned up",d["s"]=="unknown" and d["why"]=="gestopt" and W.clean(),(d,W.ran[-8:]))
# the node goes down there: nothing at all is done any more, until the timer comes
def crash(step,who="101"):
    global W
    W=World(); down=[]
    def hook(c):
        if down or step in c and (step!="agent.sh pulse" or "990001" in c): down.append(1); raise Down
    W.hook=hook
    old=M.Rehearsal.tidy; M.Rehearsal.tidy=lambda self: (_ for _ in()).throw(Down())
    rel=M.CopyLock.release; M.CopyLock.release=classmethod(lambda cls,run=None: None)
    try: go(who)
    except Down: pass
    finally: M.Rehearsal.tidy=old; M.CopyLock.release=rel
    W.hook=lambda c: None; W.on={x for x in W.on if x<990000}; W.net=False; time.sleep(.05)
    (P/"nightshift-copies/busy/owner").write_text(json.dumps({"node":"node-01","pid":2**22+1,"run":"web01"}))
def tick():
    with quiet(): return M.cmd_copies([])
for step in STEPS:
    for who in("101","201"):
        crash(step,who); there=W.path(990001) is not None; tick(); t(f"power lost at '{step}' ({who}): the timer cleans up",W.clean() and (there or step=="type bridge"),(there,W.ran[-9:],M.copy_lines()))
# right after the restore everything of the backup is still in there: a CD, a card, a folder of the host. That is no reason to stay
for who,more in(("201","ide2: local:iso/some.iso,media=cdrom\nhostpci0: 0000:01:00.0\nscsi1: /dev/sdb,size=1G\n"),("101","mp1: /srv/media,mp=/media\ndev0: /dev/dri\n")):
    W=World(); init=World.__init__
    def more_in(w,more=more,who=who): init(w); [b.update(conf=b["conf"]+more) for b in w.backups if str(b["vmid"])==who]
    World.__init__=more_in
    try: crash("RESTORED",who); tick()
    finally: World.__init__=init
    t(f"power lost right after the restore, with things of the host still in it ({who}): away, and nothing of the host touched",W.clean() and not W.did("free (local:iso|/)"),(M.copy_lines(),W.did("destroy|free")))
W=World(); W.conf("node-01",990001,"arch: amd64\n","lxc"); (P/"nightshift-copies").mkdir(); M.write_line({"id":990001,"mark":"ab"*16,"at":int(time.time())-100,"of":"101","name":"web01","kind":"lxc","node":"node-01","there":[],"claim":"","mine":None,"disks":1,"stores":["local-lvm"],"backup":1}); tick()
with quiet() as o: M.cmd_rehearse([])
t("and the command line says so","990001 op node-01 staat er nog" in o.getvalue(),o.getvalue())
M.keep_rehearsal(lambda d: d.update({"101":{"at":time.time(),"s":"good","why":"x","run":"x","ran":True,"notes":["y"]}})); there=lambda: (M.rehearsal_rows(["101"])[0]["notes"],M.link_copies(cfg(),[{"key":"101","name":"web01"}])["machines"][0]["why"]); a=there(); M.write_line({**M.copy_lines()[990001],"stays":""}); b=there()
t("the screen and the central overview say it too, for as long as it is there",a[0][0].startswith("kopie 990001 op node-01 staat er nog: ") and a[1].startswith("Kopie 990001 op node-01 staat er nog: ") and b==(["y"],"X"),(a,b))

# ---------- everything we could think of to make it take away a real machine
LINE=lambda **k: {"id":n,"mark":mark,"at":int(time.time())-100,"of":"101","name":"web01","kind":"lxc","node":"node-01","there":[101,201],"claim":"","mine":None,"disks":2,"stores":["local-lvm"],"backup":1,**k}
def trick(name,text,line=None,node="node-01",word="",kind="lxc",also=None,age=0,extra=()):
    """A machine with that number is there, and it must still be there afterwards, with all of its disks."""
    global W
    W=World(); W.vols|={"local-lvm:vm-990001-disk-0","local-lvm:vm-990002-disk-0",*extra}; f=W.conf(node,n,text,kind); os.utime(f,(time.time()-age,)*2)
    if also: also()
    (P/"nightshift-copies").mkdir(exist_ok=True); M.write_line(LINE(**(line or {}))); W.keep(); tick(); why=M.copy_lines().get(n,{}).get("stays","")
    t(f"trick: {name}",W.whole() and not W.did(r"destroy|pvesm free|unlock| stop 990001|"r"set 990001") and word in why and why,(why,W.did("destroy|free|unlock|stop")))
OK=want; REALCT=CONF1.replace("101","990001")
trick("the number was taken over by a real machine",REALCT,word="merkteken")
trick("the number was taken over by a VM",VM1.replace("201","990001"),kind="qemu-server",word="andere machine")
trick("the description was changed",OK.replace(mark,"cd"*16),word="andere machine")
trick("the description was taken away",OK.replace("#nightshift-copy-"+mark+"\n",""),word="merkteken")
trick("the mark is only in a snapshot",REALCT+"\n[old]\n#nightshift-copy-"+mark+"\n",word="merkteken")
trick("the mark is in there twice",OK+"#nightshift-copy-"+"cd"*16+"\n",word="merkteken")
trick("it is on another node now",OK,node="node-02",word="andere machine")
trick("it hangs on a disk of a real machine",OK+"mp3: local-lvm:vm-101-disk-0,mp=/x\n",word="mp3")
trick("a disk of a real machine as an unused one",OK+"unused0: local-lvm:vm-101-disk-0\n",word="unused0")
trick("a disk of a real machine in a snapshot",OK+"\n[a]\nrootfs: local-lvm:vm-101-disk-0\n",word="rootfs")
trick("a disk with that number that the copy did not make",OK+"mp4: local-lvm:vm-990001-disk-9,mp=/y,backup=1\n",line={"mine":["local-lvm:vm-990001-disk-0","local-lvm:vm-990001-disk-1"]},word="mp4")
trick("a disk of another cluster that Proxmox found and hung on it",OK+"unused0: local-lvm:vm-990001-disk-9\n",word="unused0")
trick("a disk with nearly that number",OK.replace("vm-990001-disk-0","vm-9900011-disk-0"),word="rootfs")
trick("a restore of somebody else, from before the line","lock: create\n",line={"at":int(time.time())+50},word="merkteken")
trick("an old restore that broke off","lock: create\n",age=9999,word="merkteken")
trick("a clone that is being made","lock: clone\n"+REALCT,word="merkteken")
trick("locked by a backup",OK+"lock: backup\n",word="vergrendeld")
trick("being moved",OK+"lock: migrate\n",word="vergrendeld")
trick("the number was there before the line",OK,line={"there":[101,201,n]},word="echte machine")
trick("Proxmox is busy with it",OK,also=lambda: W.tasks.append({"type":"vzcreate","id":"990001"}),word="bezig")
trick("the same number on two nodes",OK,also=lambda: W.conf("node-02",n,OK,"lxc"),word="meer machines")
for name,line in(("a journal with the number of a real machine",{"id":101}),("a journal with a number below",{"id":989999}),("a journal with a number above",{"id":1000000}),("a journal with the number as text",{"id":"990001"}),("a journal with True",{"id":True})):
    W=World(); W.conf("node-01",989999,OK.replace("990001","989999"),"lxc"); (P/"nightshift-copies").mkdir(); (P/f"nightshift-copies/{line['id']}.json").write_text(json.dumps(LINE(**line))); W.keep(); tick()
    x=LINE(**line); direct=[M.may_go(x,[("node-01","lxc",OK,int(time.time()))],[])]
    try: M.loose_disks(M.Cluster(cfg()).local,x); direct.append("")
    except (M.Fail,TypeError) as e: direct.append(str(e))
    t(f"trick: {name}",W.whole() and not M.copy_lines() and all(direct) and not W.did("destroy|free|unlock| stop"),direct)
W=World(); W.conf("node-01",n,REALCT,"lxc"); W.keep(); tick(); t("trick: a real machine above 990000 without a journal",W.whole() and M.hidden_copies()==set() and str(n) in {g["key"] for g in M.inventory()[1]})
W=World(); W.conf("node-01",n,REALCT,"lxc"); W.keep(); d=go(); t("a real machine above 990000: the copy gets another number",d["s"]=="good" and W.whole() and W.did("restore 990002") and not W.did("(stop|destroy|unlock|set) 990001"),d)
W=World(); W.vols.add("local-lvm:vm-990001-disk-4"); W.keep(); d=go(); t("a loose disk with that number: another number",d["s"]=="good" and W.whole() and W.did("restore 990002"),d)
# taken over between looking and taking away
for at in(" stop 990001","unlock 990001"):
    W=World(); W.conf("node-01",n,OK if "stop" in at else "lock: create\n","lxc"); W.vols.add("local-lvm:vm-990001-disk-0"); (P/"nightshift-copies").mkdir(); M.write_line(LINE())
    W.hook=lambda c,at=at: W.conf("node-01",n,REALCT,"lxc") if at in c else None; tick()
    t(f"trick: taken over right after{at}",W.path(n) and W.path(n).read_text()==REALCT and "local-lvm:vm-990001-disk-0" in W.vols and not W.did(": pct destroy|pvesm free"),W.ran[-6:])
# loose disks
def loose(name,vols,line=None,keep=(),also=None,word=None):
    global W
    W=World(); W.vols|=set(vols)|set(keep); (P/"nightshift-copies").mkdir(); M.write_line(LINE(**(line or {})))
    if also: also()
    before=W.vols-set(vols); tick(); why=M.copy_lines().get(n,{}).get("stays","")
    t(f"loose disks: {name}",W.vols==before and (bool(why)==bool(word) and (word or "") in why),(W.vols,why))
loose("of the copy, away",["local-lvm:vm-990001-disk-0","local-lvm:vm-990001-disk-1"])
DK="local-lvm:vm-990001-disk-"; CL="vm-990001-nightshift-0123456789ab"
loose("only what the copy made, of another cluster stays",[DK+"1"],{"mine":[DK+"1"]},[DK+"0",DK+"7"])
loose("nothing was made yet: whatever is there is of somebody else",[],{"mine":[]},[DK+"0"])
loose("more than there were in the backup: maybe of somebody else",[DK+"0",DK+"1"],keep=[DK+"2"],word="misschien van een ander")
loose("with another name: maybe of somebody else",[DK+"0"],keep=["local-lvm:vm-990001-data"],word="misschien van een ander")
loose("the empty disk that holds the number goes along",[DK+"0","local-lvm:"+CL],{"claim":CL})
loose("the number was not held any more: nothing is certain, all stays",[],{"claim":CL},[DK+"0"],word="misschien van een ander")
loose("the number held by somebody else",[DK+"0","local-lvm:"+CL],{"claim":CL,"mine":[DK+"0"]},["local-lvm:vm-990001-nightshift-ba9876543210"])
loose("a backup with that number stays",["local-lvm:vm-990001-disk-1"],keep=["local-lvm:backup/vzdump-lxc-990001-2026_01_01-00_00_00.tar.zst"])
loose("of other machines stay",["local-lvm:vm-990001-disk-1"],keep=["local-lvm:vm-9900011-disk-0","local-lvm:vm-990002-disk-0"])
loose("a machine with that number elsewhere: nothing goes",[],keep=["local-lvm:vm-990001-disk-0"],also=lambda: W.conf("node-02",n,REALCT,"lxc"),word="andere machine")
def sick(what,back):
    old=W.run; W.run=lambda node,a,data=None: M.Result(1,"","timeout") if what in " ".join(a) else old(node,a,data)
loose("storage cannot be read: the line stays",[],keep=["local-lvm:vm-990001-disk-0"],also=lambda: sick("pvesm list",0),word="niet te lezen")
W=World(); W.conf("node-01",n,OK,"lxc"); (P/"nightshift-copies").mkdir(); M.write_line(LINE()); W.keep(); sick("grep -q nodename",0); tick(); t("cannot see which machines there are: nothing goes",W.whole() and "niet te zien" in M.copy_lines()[n]["stays"])
W=World(); W.conf("node-01",n,OK,"lxc"); (P/"nightshift-copies").mkdir(); M.write_line(LINE()); W.keep(); x=json.loads((P/".members").read_text()); x["cluster"]["quorate"]=0; (P/".members").write_text(json.dumps(x)); tick(); t("no quorum: nothing goes",W.whole() and n in M.copy_lines())
# two at the same time
W=World(); cl=M.Cluster(cfg()); M.CopyLock.acquire(cl,run="web01"); say=""
W.conf("node-01",n,OK,"lxc"); M.write_line(LINE()); W.keep(); real_run=W.run; W.run=lambda node,a,data=None: M.Result(0,"python3 -I /usr/local/bin/nightshift rehearse 101") if a[0] in("ps",) or "/cmdline" in " ".join(a) else real_run(node,a,data)
try: go("201")
except M.Busy as e: say=str(e)
t("one at a time in the whole cluster","web01" in say and W.whole(),say); tick(); t("the timer waits for a rehearsal that is going on",W.whole() and n in M.copy_lines() and not W.did("destroy"))
W.run=real_run; (P/"nightshift-copies/busy/owner").write_text(json.dumps({"node":"node-02","pid":77,"run":"web01"})); x=json.loads((P/".members").read_text()); x["nodelist"]["node-02"]["online"]=0; (P/".members").write_text(json.dumps(x)); tick()
t("whoever led it is offline: the timer takes over",W.path(n) is None and not M.copy_lines())
# the network opens, or the time is up
W=World(); W.flaws=lambda: look(rules="") if W.did("start update") else ""; W.answer=lambda n: (time.sleep(.3),("ok","1"))[1]; d=go()
t("not closed any more: off at once, and cannot be judged",d["s"]=="unknown" and "gesloten" in d["why"] and W.did("ip link set nsprobe down") and W.did("stop 990001") and W.clean(),(d,W.ran[-6:]))
i=next(i for i,c in enumerate(W.ran) if "nsprobe down" in c); t("and it does not start again after that",not [c for c in W.ran[i:] if re.search(r"(pct|qm) start",c)])
W=World(); W.flaws=lambda: look(rules=""); d=go(); t("not closed from the start: nothing is restored",d["s"]=="unknown" and "gesloten" in d["why"] and not W.did("restore") and W.clean(),d)
W=World(); d=go(until=time.time()+.05); t("no time left: cannot be judged, and clean",d["s"]=="unknown" and W.clean(),d)

# ---------- a copy exists nowhere else
W=World(); W.conf("node-01",n,OK,"lxc"); (P/"nightshift-copies").mkdir(); M.write_line(LINE())
t("not in the list of machines, not for a run",str(n) not in {g["key"] for g in M.inventory()[1]} and str(n) not in {g.key for g in M.Cluster(cfg()).guests} and str(n) not in {r["key"] for r in M.machines([])[2]})
W.conf("node-01",n,REALCT,"lxc"); os.utime(W.path(n),(1,1)); t("a real machine that took the number over is in there",str(n) in {g["key"] for g in M.inventory()[1]} and str(n) in {g.key for g in M.Cluster(cfg()).guests})

# ---------- what a result is worth
now=time.time(); S=lambda **k: M.rehearsal_state({"at":now,"s":"good","why":"x",**k})[0]
t("good for fourteen days, and only good is good",(S(),S(at=now-15*86400),S(s="bad"),S(s="unknown"),S(s="odd"),S(s="bad",never=True),S(s="bad",go=now-5),S(s="bad",go=now-15*86400),M.rehearsal_state({})[0])==("good","unknown","bad","unknown","unknown","never","go","bad","unknown"))
t("only for the versions that were tried",M.untested([("curl","8.2"),("openssl","3.1"),("new","1")],{"curl":"8.1","openssl":"3.1"})==["curl","new"])
class Fake: cfg={}; warn=lambda self,j,x: j.d["warnings"].append(x)
def gate(**k):
    W=World(); (T/"log").mkdir(exist_ok=True); M.REHEARSED.write_text(json.dumps({"101":{"at":now,"s":"good","why":"x","tested":{"curl":"8.1"},"marks":["bc:24:11:aa:bb:cc"],**k}} if k!={"none":1} else {})); j=M.Job(next(g for g in M.Cluster(cfg()).guests if g.id==101))
    try: M.rehearsal_gate(Fake(),j); return j.tested,j.d["warnings"]
    except M.Skip as e: return str(e)
t("the round: good goes on, with the versions that were tried",gate()==({"curl":"8.1"},[]))
t("the round: bad, unknown and not tried wait for a choice",all(gate(**k).startswith("wacht op jouw keuze: ") and M.stuck({"result":"skipped","msg":gate(**k)}) for k in({"s":"bad"},{"s":"unknown"},{"none":1})))
t("the round: it says whether nothing was tried, or there is too little proof",[("niet uitgevoerd" in x,"niet te beoordelen" in x) for x in(gate(none=1),gate(s="unknown",run="x",ran=False),gate(s="unknown",run="x",ran=True))]==[(True,False)]*2+[(False,True)])
t("the round: never possible goes along, and is told",gate(s="unknown",never=True,why="kan nog niet bij dit systeem")==(None,["niet op een kopie geprobeerd: kan nog niet bij dit systeem"]))
t("the round: somebody chose to go without",gate(s="bad",go=now)==(None,["niet op een kopie geprobeerd, dat heeft iemand zo gekozen"]))
# a number is given out again: then nothing of the old machine counts for the new one
W=World(); go(); g=lambda: next(g for g in M.Cluster(cfg()).guests if g.id==101); was=M.rehearsed()["101"]; f=W.path(101); f.write_text(re.sub("BC:24:11(:..){3}","BC:24:11:99:99:99",f.read_text()))
t("another machine with this number starts afresh",was["s"]=="good" and "101" not in M.rehearsed() and M.rehearsal_rows(["101"])==[] and "Nog niet op een kopie" in raised(M.rehearsal_gate,Fake(),M.Job(g())),M.rehearsed())
M.rehearse_go("101","web01"); s=[M.rehearsal_state(M.rehearsed()["101"])[0]]; f.write_text(re.sub("BC:24:11(:..){3}","BC:24:11:99:99:98",f.read_text())); t("going without a rehearsal is for that very machine too",s==["go"] and "101" not in M.rehearsed(),s)
f.write_text(CONF1.replace("hostname: web01","hostname: web09")); M.keep_rehearsal(lambda d: d.update({"101":{"at":now,"s":"good","why":""}})); t("another name is the same machine","101" in M.rehearsed())
f.write_text(CONF1+"net1: name=eth1,hwaddr=02:4E:53:00:00:01,bridge=nsdoor1\n"); t("the temporary card is no mark",M.marks_now(["101"])=={"101":{"bc:24:11:aa:bb:cc"}})
# a backup before the update takes hours: is what is ready then still what was tried?
def late(after,got=None):
    W=World(); (M.LOGDIR/"r").mkdir(parents=True,exist_ok=True); w=object.__new__(M.Worker); w.cfg=cfg(backup_first=True,reboot="if-needed",auto_rollback=False); w.mode="run"; w.plan={"round":1}; w.cluster=M.Cluster(w.cfg); w.dir=M.LOGDIR/"r"; w.os_lock=threading.Lock(); w.dirty=threading.Event(); w.stop_reason=None
    j=M.Job(next(g for g in w.cluster.guests if g.id==101)); j.tested={"curl":"8.1"}; j.works={}; ready=["8.1"]; did=[]
    def agent_run(job,mode): did.append(mode); p=w.packs_file(job); p.parent.mkdir(exist_ok=True); p.write_text(json.dumps({"ready":[["curl","8.0",ready[0],False]],"done":[["curl","8.0",got,False]] if got and mode=="update" else []})); job.d["warnings"].append("from the look"); return {"result":"ok","inst":"1","updated":"1","msg":"1"}
    def safety(job,dry=False): did.append("backup"); ready[0]=after; w.warn(job,"about the backup")
    w.agent_run=agent_run; w.safety=safety; w.take_apps=w.trim=lambda j: None; w.may_reboot=lambda j: False
    try: w.guest_running(j); return did,j.d["warnings"],""
    except M.Skip as e: return did,j.d["warnings"],str(e)
a,b=late("8.1"),late("8.2"); t("after the backup it is looked at once more, and what was not tried is not installed",a[0][-1]=="update" and a[0][-3:-1]==["backup","check"] and not a[2] and b[0][-2:]==["backup","check"] and "8.2" not in b[0] and "curl" in b[2],(a,b))
a,b=late("8.1","8.1"),late("8.1","8.2"); t("a newer version that came between that look and the update itself is told, by name",not any("geplaatst" in x for x in a[1]) and "geplaatst in een versie die niet op een kopie is geprobeerd: curl" in b[1] and a[0][-1]==b[0][-1]=="update",(a,b)); a=late("8.1")
t("what was said about the backup stays","about the backup" in a[1] and a[1].count("from the look")<=1,a[1])
R={**M.ROUND,"rehearse_from":"23:00","rehearse_until":"05:00"}; at=lambda h,m=0: time.mktime((2026,3,10,h,m,0,0,0,-1))
t("the nights: over midnight too",M.rehearsal_window(R,at(23,30)) and M.rehearsal_window(R,at(4,59)) and not M.rehearsal_window(R,at(5)) and not M.rehearsal_window(R,at(22,59)) and M.rehearsal_window(M.ROUND,at(1)) and not M.rehearsal_window(M.ROUND,at(6)))
def bad(**k):
    try: M.check_config(cfg(**k)); return ""
    except M.Usage as e: return str(e)
t("settings are checked",not bad() and not bad(rehearse_sources=["apt.lan:3142"]) and all(bad(**k) for k in({"rehearse_sources":["apt.lan"]},{"rehearse_sources":["a b:1"]},{"rehearse_sources":[5]},{"rehearse_age":"x"},{"round":{"rehearse":1}},{"round":{"rehearse_from":"25:00"}},{"round":{"rehearse_from":"06:00"}})))
# When the round begins, what was not tried waits for somebody: then the page has to offer that choice
class Rd:
    r={**M.ROUND,"on":True,"rehearse":True}; cfg={"round":{"rehearse":True}}
    def current(self,st,now=None): return {"test":self.at,"begin":self.at+9,"month":"2026-01"}
W=World(); G=[{"key":"101"}]; RW={"101":{"key":"101","id":101,"name":"web01","kind":"lxc","node":"node-01","os":"linux","sys":"debian 13"}}; seen=[]
for at in (time.time()+99,time.time()-99): Rd.at=at; M.keep_rehearsal(lambda d: d.clear()); seen.append(M.rehearsal_view(Rd(),RW,{"test":G,"important":[],"normal":[]})["rows"][0]["s"])
t("not tried yet: just waits, but once the round has begun it asks for a choice",seen==["wait","unknown"],seen)
def looks(days,**d):
    """(what it says, does the round wait for somebody) so many days before the round, with this last result."""
    Rd.at=time.time()+days*86400; M.keep_rehearsal(lambda x: (x.clear(),x.update({"101":{"at":time.time()-60,"s":"bad","name":"web01","run":"x",**d}}))); x=M.rehearsal_view(Rd(),RW,{"test":G,"important":[],"normal":[]})["rows"][0]; return x["s"],x["waits"]
a=[looks(9),looks(4),looks(4,s="unknown"),looks(-.1,s="unknown"),looks(4,s="good"),looks(4,go=time.time()),looks(9,s="unknown",at=time.time()-20*86400),looks(-.1,at=time.time()-20*86400)]
t("waits for somebody: a bad one from the nights on, what cannot be judged from the round on, one that is too old gets its turn",a==[("bad",False),("bad",True),("unknown",False),("unknown",True),("good",False),("go",False),("wait",False),("unknown",True)],a)
# Good, but newer updates came after it: the round leaves that machine alone, so it has to say so and somebody can choose
rd_="20260110-050000"; (T/"log"/rd_/"packs").mkdir(parents=True,exist_ok=True); Rn,M.Runs=M.Runs,(lambda: type("R",(),{"all":lambda q:[{"run":rd_}]})())
def newer(days,**ready): (T/"log"/rd_/"packs/101.json").write_text(json.dumps({"at":time.time(),"ready":[[n,"1",v,0] for n,v in ready.items()],"done":None})); a=looks(days,s="good",tested={"curl":"8.1"}); return a,M.rehearsal_view(Rd(),RW,{"test":G,"important":[],"normal":[]})["rows"][0]["why"]
a=[newer(4,curl="8.1"),newer(4,curl="8.2",jq="1.8"),newer(-.1,curl="8.2"),newer(-.1)]; w="er staan updates klaar die niet op een kopie zijn geprobeerd. "; t("a good one with newer updates: its turn again, and from the round on it waits, with the names",a==[(("good",False),""),(("wait",False),w+"curl, jq"),(("unknown",True),w+"curl"),(("good",False),"")],a)
newer(-.1,curl="8.2"); M.rehearse_go("101","web01"); a=M.rehearsal_state(M.rehearsed()["101"])[0]; newer(-.1,curl="8.1")
try: M.rehearse_go("101","web01"); a=""
except M.Usage: pass
t("and that one can go along without another try, but not when nothing newer waits",a=="go",a); M.Runs=Rn; shutil.rmtree(T/"log"/rd_)
# Which nights those are goes to the central overview, so that a night nobody heard of is not kept quiet
class Rn_: r={**M.ROUND}
at_=lambda d,h: time.mktime((2026,1,d,h,0,0,0,0,-1)); n_=lambda f,u,**t: (Rn_.r.update(rehearse_from=f,rehearse_until=u),[time.strftime("%d %H:%M",time.localtime(x)) for x in M.rehearsal_nights(Rn_(),{"test":at_(15,22),"begin":at_(17,22),**t})])[1]
a=[n_("01:00","06:00"),n_("23:00","05:00",begin=at_(15,22))]; t("the nights before the round, by when they end",a==[[f"{d} 06:00" for d in range(11,18)],[f"{d} 05:00" for d in range(11,16)]],a)
# Switched on from a distance: only for a round of which every night is still to come, so nobody can hold up the one that is near
def switch(days,on=True,rnd="on = true\n"):
    (P/"nightshift.toml").write_text('language = "nl"\n[round]\n'+rnd); b=time.time()+days*86400; old=M.Round.current,M.round_sync; M.Round.current=lambda *a,**k: {"test":b,"begin":b+9,"month":"2026-01"}; M.round_sync=lambda *a: None
    try: M.round_state(lambda s: s.update(copies="")); said=M.rehearsals_set(on); r=M.load_config()["round"]; return said,r.get("rehearse"),M.round_state()["copies"],[M.rehearsal_counts(m,M.load_config()) for m in("2026-01:test","2026-02:test")]
    except M.Usage as e: return str(e)
    finally: M.Round.current,M.round_sync=old
a=[switch(9),switch(4),switch(-.1)]; t("switched on: for this round, or for the next when the nights have begun",[x[1:] for x in a]==[(True,"2026-01",[True,True])]+[(True,"2026-02",[False,True])]*2 and "vanaf patchronde februari" in a[1][0],a)
a=[switch(9,rnd=""),switch(9,rnd="on = true\nrehearse = true\n"),switch(9,False,"on = true\nrehearse = true\nrehearse_from = \"02:00\"\n"),switch(9,False)]; t("switched on needs a round; off gives the rest of the settings no other value",a[0].startswith("de patchronde staat uit") and "stond al aan" in a[1][0] and a[2][1] is None and "stond al uit" in a[3][0],a)
switch(9,False,"on = true\nrehearse = true\nrehearse_from = \"02:00\"\n"); t("the other settings of the round stay",'rehearse_from = "02:00"' in (P/"nightshift.toml").read_text())
Rd.at=time.time()-99; M.round_state(lambda s: s.update(copies="2026-02")); M.keep_rehearsal(lambda d: d.clear()); a=M.rehearsal_view(Rd(),RW,{"test":G,"important":[],"normal":[]}); t("a round for which it came too late waits for nobody, and the page says so",(a["rows"][0]["s"],a["rows"][0]["waits"],a["later"],a["from"])==("wait",False,True,"2026-02"),a); M.round_state(lambda s: s.update(copies=""))
def line(*a):
    try: M.cmd_round(list(a)); return ""
    except M.Usage as e: return str(e)
t("the command line does not offer it","Nightshift Business" in line("set","--rehearse","on") and "Nightshift Business" in line("on","--rehearse","on"))
switch(9,True); M.home_node,hn=(lambda claim=False: None),M.home_node; M.round_sync,rs=(lambda *a: None),M.round_sync
with quiet(): a=line("set","--rehearse","off")
M.home_node,M.round_sync=hn,rs; t("the command line always switches it off",a=="" and not M.load_config()["round"].get("rehearse"),a); (P/"nightshift.toml").unlink()
W=World(); t("off by default, and then there is nothing",M.ROUND["rehearse"] is False and "rehearse" not in M.round_view([]) and M.rehearse_sync(M.ROUND) is None and not list((T/"etc/systemd/system").iterdir()) and M.hidden_copies()==set() and M.rehearsal_busy()=="" and not (P/"nightshift-copies").exists())
# ---------- on another node, by hand, and in the nights before the round
W=World(); f=W.path(101); (P/"nodes/node-02/lxc/101.conf").write_text(f.read_text()); f.unlink(); W.keep(); d=go()
t("a machine on another node: everything happens there",d["s"]=="good" and W.clean() and all(c.startswith("node-02") for c in W.did("990001|nsprobe|copies")),(d,W.did("990001|nsprobe|copies")[:5]))
def cli(*a):
    for s in(signal.SIGTERM,signal.SIGHUP): signal.signal(s,signal.SIG_DFL)
    with quiet() as o:
        try: rc=M.cmd_rehearse(list(a))
        except M.Usage as e: return 2,str(e)
    return rc,o.getvalue()
W=World(); rc,o=cli("web01"); t("by hand: good is 0, with the steps",rc==0 and "goed" in o and "updaten" in o and "Logboek" in o,(rc,o))
W=World(); W.answer=lambda n: ("failed","upgrade mislukt: x"); rc,o=cli("201"); t("by hand: bad is 1",rc==1 and "ging mis" in o,(rc,o))
rc,o=cli("201","--go"); t("go without: only for what waits",rc==0 and M.rehearsal_state(M.rehearsed()["201"])[0]=="go" and cli("201","--go")[0]==2,(rc,o))
W=World(); W.os="alpine"; rc,o=cli("101"); t("by hand: not possible is 3",rc==3 and "kan niet" in o,(rc,o)); W=World(); W.dead=DEAD(2,2); rc,o=cli("101"); t("by hand: cannot be judged is 3",rc==3 and "niet te beoordelen" in o,(rc,o))
t("by hand: used wrongly",all(cli(*a)[0]==2 for a in(("--go",),("--stop",),("--stop","101"),("all",),("999",),("host:node-01",))))
W=World(); rc,o=cli(); t("nothing tried yet",rc==0 and "nog niets" in o and not (P/"nightshift-copies").exists(),o)
def nights(took=60,tags={},have={},soon=True,start=-600,since="",**r):
    """Which machines have their turn in this night, and in which order."""
    global W
    W=World(); now=time.time(); hm=lambda x: time.strftime("%H:%M",time.localtime(now+x)); did=[]
    W.conf("node-01",102,CONF1.replace("101","102").replace("web01","web02"),"lxc"); (P/"nodes/node-01/lxc/103.conf").write_text(CONF1.replace("101","103").replace("web01","web03"))
    for i,tag in tags.items(): f=W.path(i); f.write_text(f.read_text()+f"tags: {tag}\n")
    (P/"nightshift.toml").write_text('language = "nl"\n[round]\non = true\nrehearse = true\nrehearse_from = "%s"\nrehearse_until = "%s"\n[machines.103]\nmust_work = ["tcp:80"]\n'%(hm(start),hm(start+7200))+"".join(f"{k} = {json.dumps(v)}\n" for k,v in r.items()))
    M.REHEARSED.write_text(json.dumps({a:{"marks":["bc:24:11:aa:bb:cc","bc:24:11:aa:bb:01"],**b} for a,b in have.items()})); M.round_state(lambda s: s.update(copies=since)); old=M.Rehearsal,M.Round.current,M.machines
    class One:
        def __init__(s,c,key,until,by): s.key=key
        def rehearse(s): did.append(s.key); M.keep_rehearsal(lambda d: d.update({s.key:{"at":time.time(),"s":"good","tested":{},"took":took}}))
    b=now+(86400 if soon else 9*86400); M.Rehearsal=One; M.Round.current=lambda *a,**k: {"test":b,"begin":b,"month":"2026-01"}
    M.machines=lambda runs: (lambda a,i,rows: (a,i,[{**x,"sys":"Debian 13"} for x in rows]))(*old[2](runs))
    try: M.cmd_rehearsals([])
    finally: M.Rehearsal,M.Round.current,M.machines=old
    return did
G=lambda age,s,**k: {"at":time.time()-age,"s":s,"tested":{},**k}
r=nights(tags={201:"canary",102:"important"}); t("the nights: test group, important, then what must work",r==["201","102","103","101"],r)
r=nights(have={"101":G(90000,"good"),"102":G(90000,"bad"),"103":G(90000,"unknown"),"201":G(15*86400,"good")}); t("the nights: good and bad stay, unknown and old again",sorted(r)==["103","201"] and r[-1]=="103",r)
r=nights(have={"101":G(60,"unknown"),"102":G(99,"good",go=time.time()),"103":G(9*86400,"bad")}); t("the nights: once a night, and not when somebody chose",sorted(r)==["103","201"],r)
t("the nights: only close to the round, in the window, and when there is time",nights(soon=False)==[] and nights(start=3600)==[] and nights(have={k:G(90000,"unknown",took=9999) for k in("101","102","103","201")})==[])
r=nights(since="2026-02"); t("the nights: not for a round for which it was switched on too late",r==[],r)
r=nights(tags={101:"noupdate"}); t("the nights: who does not take part is not rehearsed","101" not in r and len(r)==3,r)
(P/"nightshift.toml").unlink()
# ---------- from the web interface
W=World(); I=M.inventory()[1]; D=M.Doer.__new__(M.Doer); D.tasks={}; D.launch=lambda argv,user,label,**k: argv
t("web: try now",D.do_rehearse({"do":"now","key":"101"},"a@pve",I)["task"]==["rehearse","101"])
def deny(q):
    try: D.do_rehearse(q,"a@pve",I); return False
    except M.Deny: return True
t("web: only machines of Proxmox, and only what exists",all(deny(q) for q in({"do":"now","key":"host:node-01"},{"do":"now","key":"999"},{"do":"x","key":"101"},{"do":"now","key":["101"]},{},{"do":"go","key":"--stop"})))
t("web: needs the right to update",M.NEEDS["rehearse"]==2)
# ---------- the help names what is proven, and nothing else
for text in (M.HELP["proef"],M.HELP_EN["proef"]):
    lines={k:next(x for x in text.splitlines() if x.lstrip().startswith(w)) for k,w in(("lxc","containers "),("vm","VM"))}
    for what,on in M.PROOF.items():
        kind,_,system=what.partition(" ")
        if kind in lines and (kind,system)!=("vm","windows"): t("help: "+what,(system.capitalize() in lines[kind])==bool(on),lines[kind])
shutil.rmtree(T,ignore_errors=True)
print(sum(res),"passed,",len(res)-sum(res),"failed"); sys.exit(not all(res))
