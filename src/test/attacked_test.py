# The mark "being attacked now": the two lists in small, comparing versions, the daily look, and where the mark shows.
import os; os.environ.setdefault("PVU_LANG","nl")
import bz2,http.server,threading,zlib
H=os.path.dirname(os.path.abspath(__file__)); exec(open(H+"/cluster_test.py").read().split("def s_extra")[0].replace("os.path.abspath(__file__)",repr(H+"/x")))
# -- the lists, made up but in the real format
def debsec(rows,names=()):
    V=list(dict.fromkeys(r[1] for r in rows)); return "\n".join(["VERSION 1",*(f"{v},,Something, with a comma ..." for v in V),"",*(f"{p},{V.index(v)},{f},{u},{o}" for p,v,f,u,o in rows),"","nginx,nginx nginx-common",""])
def oval(notes):
    """notes: [(leaks, number, version, packages, number of the list of packages)]"""
    X=['<oval_definitions xmlns="http://oval.mitre.org/XMLSchema/oval-definitions-5" xmlns:linux-def="http://oval.mitre.org/XMLSchema/oval-definitions-5#linux"><definitions>']
    X+=["<definition id='oval:com.ubuntu.noble:def:%s'><metadata>%s</metadata><criteria><extend_definition definition_ref='oval:com.ubuntu.noble:def:100'/><criterion test_ref='oval:com.ubuntu.noble:tst:%s' comment='x source package in noble'/></criteria></definition>"%(n,"".join(f"<reference source='CVE' ref_id='{c}'/>" for c in C),n) for C,n,*_ in notes]
    X+=["</definitions><tests>",*("<linux-def:dpkginfo_test id='oval:com.ubuntu.noble:tst:%s'><linux-def:object object_ref='oval:com.ubuntu.noble:obj:%s'/><linux-def:state state_ref='oval:com.ubuntu.noble:ste:%s'/></linux-def:dpkginfo_test>"%(n,o,n) for _,n,_,_,o in notes)]
    X+=["</tests><objects>",*("<linux-def:dpkginfo_object id='oval:com.ubuntu.noble:obj:%s'><linux-def:name var_ref='oval:com.ubuntu.noble:var:%s'/></linux-def:dpkginfo_object>"%(n,n) for _,n,*_ in notes)]
    X+=["</objects><states>",*("<linux-def:dpkginfo_state id='oval:com.ubuntu.noble:ste:%s'><linux-def:evr operation='less than'>%s</linux-def:evr></linux-def:dpkginfo_state>"%(n,v) for _,n,v,*_ in notes)]
    return "\n".join([*X,"</states><variables>",*("<constant_variable id='oval:com.ubuntu.noble:var:%s'>%s</constant_variable>"%(n,"".join(f"<value>{p}</value>" for p in P)) for _,n,_,P,_ in notes),"</variables></oval_definitions>"])
HOT,COLD="CVE-2026-0001","CVE-2026-0002"
LEAKS={"count":2,"vulnerabilities":[{"cveID":HOT,"dateAdded":"2026-11-17"},{"cveID":"CVE-2026-0003"}]}
TRIXIE=debsec([("nginx",HOT,"S  F","1.29.1-1","1.22.1-9+deb12u3 1.26.3-3+deb13u1 1.26.3-3+deb13u2"),("curl",COLD,"S  F","8.15.0-1","8.14.1-2+deb13u1"),
  ("sudo",HOT,"S   ","1.9.17-1","1.9.13-1+deb12u2"),("vim",HOT,"S ?F","undetermined","2:9.1.1230-2+deb13u1"),("git",HOT,"B  F","1:2.50-1","1:2.47.3-0+deb13u1"),("tar",HOT,"S  F","","0 1.35-3+deb13u1"),
  ("linux","CVE-2026-0003","S  F","7.0.1-1","5.10.300-1 6.1.200-1 6.12.90-1 6.12.94-1")])
NOBLE=oval([([HOT],"10","1.24.0-2ubuntu7.4",["nginx","nginx-common"],"10"),([HOT],"20","1.24.0-2ubuntu7.6",["nginx","nginx-common"],"10"),([COLD],"30","8.5.0-2ubuntu10.9",["curl"],"30"),(["CVE-2026-0003"],"40","2.4.58-1ubuntu8.2",["wrong"],"50"),([COLD],"50","1",["apache2-bin"],"50")])
F={"/kev":json.dumps(LEAKS).encode(),"/deb/trixie":zlib.compress(TRIXIE.encode()),"/oval/com.ubuntu.noble.usn.oval.xml.bz2":bz2.compress(NOBLE.encode())}; heads=[]
class Hub(http.server.BaseHTTPRequestHandler):
    def log_message(q,*a): pass
    def do_GET(q):
        heads.append((q.path,dict(q.headers))); b=F.get(q.path); q.send_response(404 if b is None else 200); q.send_header("Content-Length",str(len(b or b""))); q.end_headers()
        try: q.wfile.write(b or b"")
        except OSError: pass
hub=http.server.ThreadingHTTPServer(("127.0.0.1",0),Hub); threading.Thread(target=hub.serve_forever,daemon=True).start(); B=f"http://127.0.0.1:{hub.server_port}"
os.environ.update(PVU_KEV=B+"/kev",PVU_DEBSEC=B+"/deb",PVU_OVAL=B+"/oval")
def mod(s):
    os.environ.update({k:v for k,v in s.env().items() if k.startswith("PVU")}); l=importlib.machinery.SourceFileLoader("m"+s.n,PU); m=importlib.util.module_from_spec(importlib.util.spec_from_loader(l.name,l)); l.exec_module(m); return m
paths=lambda: [p for p,_ in heads]

s=Cl("lists"); s.out=""; s.rc=0; M=mod(s); K=M.deb_key
order=["1.0~rc1-1","1.0~rc1-2","1.0-1~deb13u1","1.0-1","1.0-1+b1","1.0-1+deb13u1","1.0-1+deb13u2","1.0-1+deb13u10","1.0a-1","1.0+dfsg-1","1.0.1-1","1.2-1","1.10-1","1:0.5-1","2:0.1-1"]
s.t("versions sort like dpkg",sorted(reversed(order),key=K)==order and K("1.0")==K("1.0-0") and K("1.0")==K("0:1.0") and K("1.01-1")==K("1.1-1") and K("6.12.9-1")<K("6.12.10-1"))
D=M.debian_fixes(F["/deb/trixie"],{HOT,"CVE-2026-0003"},"trixie"); s.out=str(D)
s.t("Debian: first version of this release with the fix",D.get("nginx")=={"1.26.3-3+deb13u1":[HOT]} and D.get("vim")=={"2:9.1.1230-2+deb13u1":[HOT]})
s.t("Debian: a leak nobody uses, no fix here, not by source, or never affected: left out",set(D)=={"nginx","vim","linux"})
s.t("Debian: kernels per series",set(D["linux"])=={"5.10.300-1","6.1.200-1","6.12.90-1"})
U=M.ubuntu_fixes(F["/oval/com.ubuntu.noble.usn.oval.xml.bz2"],{HOT,"CVE-2026-0003"},"noble"); s.out=str(U)
s.t("Ubuntu: per package, and the first of two notices counts",U.get("nginx")=={"1.24.0-2ubuntu7.4":[HOT]}==U.get("nginx-common")); s.t("Ubuntu: a test may point to a list of packages with another number",list(U.get("apache2-bin"))==["2.4.58-1ubuntu8.2"] and "wrong" not in U and "curl" not in U)
def broken(f,*a):
    try: f(*a); return False
    except (ValueError,M.xml.etree.ElementTree.ParseError,zlib.error): return True
z,o=F["/deb/trixie"],F["/oval/com.ubuntu.noble.usn.oval.xml.bz2"]
s.t("half a list, or another format: refused",broken(M.debian_fixes,z[:-20],{HOT},"trixie") and broken(M.ubuntu_fixes,o[:-20],{HOT},"noble") and broken(M.debian_fixes,zlib.compress(b"VERSION 2\n\n\n"),{HOT},"trixie") and broken(M.debian_fixes,b"<html>",{HOT},"trixie") and broken(M.ubuntu_fixes,bz2.compress(b"<a></a>"),{HOT},"noble"))
M.FEED_OPEN=5000; s.t("unpacks no more than allowed",broken(M.debian_fixes,zlib.compress(b"VERSION 1\n"+b"x"*100000),{HOT},"trixie")); M.FEED_OPEN=400_000_000
big="VERSION 1\n"+"".join(f"CVE-2020-{i},,{'text '*20}\n" for i in range(30000))+f"{HOT},,x\n\nnginx,30000,S  F,,1.26.3-3+deb13u1\n\nnginx,nginx\n"; s.t("a large list is read to the end",M.debian_fixes(zlib.compress(big.encode()),{HOT},"trixie")=={"nginx":{"1.26.3-3+deb13u1":[HOT]}})
c=lambda src,a,b: M.closes(src,a,b,D.get(src,()))
s.t("installed is vulnerable and waiting is not: mark",c("nginx","1.26.3-3","1.26.3-3+deb13u1") and c("nginx","1.26.3-3","1.26.3-3+deb13u2")); s.t("already closed, or not closed by this one: no mark",not c("nginx","1.26.3-3+deb13u1","1.26.3-3+deb13u2") and not c("nginx","1.26.3-1","1.26.3-3") and not c("nginx","1.29.1-1","1.29.2-1") and not c("curl","1","9"))
s.t("kernel: only against its own series",c("linux","6.12.41-1","6.12.94-1") and not c("linux","6.12.90-1","6.12.94-1") and not c("linux","6.11.1-1","6.12.94-1") and c("linux","6.1.190-1","6.1.200-1"))

# -- the whole way: agent, list, and everything that shows it
OLD="[1.26.3-3] (1.26.3-3+deb13u1 Debian-Security:13/stable-security [amd64])"; V=["1.26.3-3","nginx","1.26.3-3"]; NEW="[1.26.3-3+deb13u1] (1.26.3-3+deb13u2 Debian:13.2/stable [amd64])"
KER="[6.12.41-1] (6.12.94-1 Debian-Security:13/stable-security [amd64])"; KV=["6.12.41-1","linux-signed-amd64","6.12.41+1"]
s=Cl("shown"); g=s.g
g(101,"zeer-lek",state={"up":["nginx","nginx-common","foo"],"inst":{"nginx":OLD,"nginx-common":OLD},"src":{"nginx":["1.26.3-3+b1","nginx","1.26.3-3"],"nginx-common":V}})
g(102,"bij",state={"up":["nginx"],"inst":{"nginx":NEW},"src":{"nginx":["1.26.3-3+deb13u1","nginx","1.26.3-3+deb13u1"]}})
g(103,"ander",state={"up":["nginx"],"inst":{"nginx":"[1.26.3-3] (1.26.3-3+deb13u1 nginx:stable [amd64])"},"src":{"nginx":V}})
g(104,"kernel-ct",state={"up":["linux-image-amd64"],"inst":{"linux-image-amd64":KER},"src":{"linux-image-amd64":KV}})
g(105,"telling",state={"up":["nginx"],"inst":{"nginx":OLD},"src":{"nginx":["1.26.3-3","nginx","9:4.4-1"]}})
g(106,"ubu",state={"up":["nginx"],"inst":{"nginx":"[1.24.0-2ubuntu7.1] (1.24.0-2ubuntu7.6 Ubuntu:24.04/noble-updates, Ubuntu:24.04/noble-security [amd64])"},"src":{"nginx":["1.24.0-2ubuntu7.1","nginx","1.24.0-2ubuntu7.1"]}})
open(s.d+"/guests/106/etc/os-release","w").write('ID=ubuntu\nVERSION_CODENAME=noble\n')
g(201,"kernel-vm","pve2","vm",state={"up":["linux-image-amd64","linux-libc-dev"],"inst":{"linux-image-amd64":KER,"linux-libc-dev":KER},"src":{"linux-image-amd64":KV,"linux-libc-dev":["6.12.41-1","linux","6.12.41-1"]}})
h=s.d+"/hosts/pve1/state.json"; x=json.load(open(h)); x.update(up=["pve-manager","nginx","linux-image-amd64"],inst={"nginx":OLD,"linux-image-amd64":KER},src={"nginx":V,"linux-image-amd64":KV}); json.dump(x,open(h,"w"))
s.pu("check","all","host"); before=s.out; M=mod(s); s.t("no list yet: no mark, and nobody is asked by a run",s.rc==0 and "AANGEVALLEN" not in s.out and not heads)
s.t("the releases in the cluster are remembered",M.releases()==["debian:trixie","ubuntu:noble"])
M.look_attacked(); s.out=str(paths()); s.t("asks CISA and only what is in the cluster",paths()==["/kev","/deb/trixie","/oval/com.ubuntu.noble.usn.oval.xml.bz2"])
s.t("nothing about this cluster goes along",all(set(k.lower() for k in h_)<={"host","user-agent","accept-encoding","connection"} and h_["User-Agent"]=="Nightshift" for _,h_ in heads))
rows=lambda: {r["key"]:r for r in M.machines(M.Runs().all())[2]}; R=rows(); s.out=str({k:r["hot"] for k,r in R.items()})
s.t("web: the machine, with a rebuilt package too",R["101"]["hot"]==2); s.t("already closed: no mark",R["102"]["hot"]==0); s.t("same name from another repository: no mark",R["103"]["hot"]==0); s.t("source counts its versions differently: no mark",R["105"]["hot"]==0)
s.t("Ubuntu by its own list",R["106"]["hot"]==1); s.t("kernel in a VM counts, its header files do not",R["201"]["hot"]==1); s.t("kernel in a container does not count",R["104"]["hot"]==0); s.t("Proxmox host: packages of Debian count, kernels do not",R["host:pve1"]["hot"]==1 and R["host:pve2"]["hot"]==0)
runs=lambda: [st["run"] for st in M.Runs().all()]; C=M.changes("101",runs())["ready"]; s.out=str(C); s.t("web: at the package",{x["n"]:x["hot"] for x in C}=={"nginx":True,"nginx-common":True,"foo":False})
a=M.api_machine(R["101"]); s.t("API: a number per machine",a["attacked_updates"]==2 and M.api_machine(R["102"])["attacked_updates"]==0)
A=M.Ask(M.Gate(),{"name":"k","role":1,"only":None},"GET","machines/101",{},{}); d=A.do_machine(); s.out=str(d); s.t("API: at the package",{x["name"]:x.get("attacked") for x in d["ready"]}=={"nginx":True,"nginx-common":True,"foo":False})
s.pu("report"); s.t("report: one line per machine, by software","WORDT NU AANGEVALLEN, UPDATE STAAT KLAAR (4)" in s.out and re.search(r"101 zeer-lek +nginx$",s.out,re.M) and re.search(r"201 kernel-vm +linux$",s.out,re.M) and not re.search(r"^  102 bij +nginx",s.out,re.M))
r=runs()[0]; st={**M.filled(M.read_state(M.LOGDIR/r)),"run":r}; s.out=M.summary(st,False); s.t("terminal: one line",re.search(r"AANGEVALLEN +4 +101 zeer-lek \(nginx\)",s.out))
m=M.run_mail(st); s.out=M.mail_text(m); hit=[a for a in m["attention"] if "aangevallen" in a["head"]]; s.t("mail: one line, first of what needs attention",len(hit)==1 and m["attention"][0]==hit[0] and hit[0]["name"].count(",")+hit[0]["name"].count(" en ")==3 and hit[0]["text"]=="De update staat klaar: linux en nginx" and not hit[0]["bad"] and m["bad"]==0)
s.pu("changes","101"); s.t("command changes: at the package",s.out.count("[wordt nu aangevallen]")==2 and "foo" in s.out)
def toml(t): open(s.d+"/pve/nightshift.toml","w").write(t)
toml("look_for_attacked = false\n"); s.pu("report"); s.t("setting off: no mark at once","AANGEVALLEN" not in s.out and rows()["101"]["hot"]==0); toml("")
f=s.d+"/log/aangevallen.json"; good=open(f).read(); d=json.loads(good)
for v in d["lists"].values(): v["at"]-=8*86400
json.dump(d,open(f,"w")); s.pu("report"); s.t("a list older than a week is not used","AANGEVALLEN" not in s.out and rows()["101"]["hot"]==0); d["lists"]["ubuntu:noble"]["at"]=time.time(); json.dump(d,open(f,"w")); R=rows(); s.t("that goes per release",R["106"]["hot"]==1 and R["101"]["hot"]==0)
open(f,"w").write('{"lists":{"debian:trixie":[1]}}'); s.pu("report"); s.t("a damaged file: no mark and no error",s.rc==0 and "AANGEVALLEN" not in s.out); open(f,"w").write(good); s.t("back again",rows()["101"]["hot"]==2)
def with_(k,b): open(f,"w").write(good); old=F[k]; F[k]=b; M.look_attacked(); F[k]=old; return json.loads(open(f).read())
g_=json.loads(good)["lists"]
for name,k,b in(("CISA does not answer","/kev",None),("CISA gives a page","/kev",b"<html>"),("CISA gives half","/kev",json.dumps({**LEAKS,"count":9}).encode()),("Debian gives nothing","/deb/trixie",None),("Debian gives half","/deb/trixie",F["/deb/trixie"][:-9])): s.t(name+": yesterday's list stays, with its own date",with_(k,b)["lists"]["debian:trixie"]==g_["debian:trixie"])
M.FEED_MOST=10; s.t("a list that is too large stays outside",with_("/kev",F["/kev"])["lists"]==g_); M.FEED_MOST=20_000_000

# -- the daily look
class Out(BaseException): pass
def day(at,asked,**c):
    json.dump({"at":time.time()-at,"asked":asked,"lists":{}},open(f,"w")); n=len(heads); naps=iter([0]); M.calm_config=lambda: {"look_for_attacked":True,**c}
    class Clock:
        def __getattr__(q,k): return getattr(time,k)
        def sleep(q,x):
            if next(naps,None) is None: raise Out
    M.time=Clock()
    try: M.attacked_loop()
    except Out: pass
    M.time=time; return len(heads)-n
L=["debian:trixie","ubuntu:noble"]; z=[day(90000,L),day(3600,L),day(3600,L[:1]),day(90000,L,look_for_attacked=False)]; s.out=str(z); s.t("once a day, sooner for a new release, and not when it is off",z==[3,0,3,0])
z=day(-400*86400,L); s.out=str(z); s.t("the last look was with a clock that ran a year ahead: looks again",z==3)
shutil.rmtree(s.d+"/log/vrijgaven"); s.t("no Debian or Ubuntu seen: nobody is asked",day(90000,[])==0)
# -- what gets updated does not change
s=Cl("same"); s.g(101,"a",state={"up":["nginx","foo"],"inst":{"nginx":OLD},"src":{"nginx":V}}); s.pu("check","101"); M=mod(s); M.look_attacked(); time.sleep(1.1); s.pu("run","101"); s.t("after the update there is nothing left to mark",s.r(101)=="ok" and s.j["101"]["updated"]==2 and "AANGEVALLEN" not in s.out and M.machines(M.Runs().all())[2][3]["hot"]==0)
# -- since when it waits, for a central overview
s=Cl("since"); up=lambda *n: {"up":list(n),"sec":[x for x in n if x!="foo"],"inst":{x:OLD for x in n if x!="foo"},"src":{x:V if x=="nginx" else ["1.26.3-3",x,"1.26.3-3"] for x in n if x!="foo"}}; s.g(101,"a",state=up("nginx","foo")); s.pu("check","101"); M=mod(s); W=M.WAITING
s.t("since: not linked: nothing is kept",not W.exists()); W.parent.mkdir(exist_ok=True); (W.parent/"nightshift-link.json").write_text("{}")
time.sleep(1.1); s.pu("check","101"); a=M.wait_read("101"); s.out=str(a); s.t("since: already waiting in the oldest log: unknown, not guessed; and only security",a["wait"]=={"nginx":[None,"nginx"]})
h=s.d+"/guests/101/state.json"; x=json.load(open(h)); y=up("nginx","foo","curl"); x.update(y); json.dump(x,open(h,"w")); time.sleep(1.1); t0=int(time.time()); s.pu("check","101"); c1=M.wait_read("101")["wait"]["curl"]; m0=M.wait_file("101").stat().st_mtime_ns
time.sleep(1.1); s.pu("check","101"); s.t("since: the first check that saw it, and only written when it changes",t0<=c1[0]<=time.time() and M.wait_read("101")["wait"]["curl"]==c1 and M.wait_file("101").stat().st_mtime_ns==m0)
M.look_attacked(); x=json.loads(M.ATTACKED.read_text()); x["lists"]["debian:trixie"]["fix"]["nginx"]={"1.1":[HOT]}; M.ATTACKED.write_text(json.dumps(x)); time.sleep(1.1); s.pu("run","101"); r=M.Runs().all()[0]["run"]; d=M.link_details(r); s.out=str(d); m=d["machines"][0]
s.t("details: what was placed, since when, and the attacked flaw it closes",d["found"] and m["security"]==[["curl",c1[0],[]],["nginx",None,[HOT]]] and m["more"]==0 and m["result"]=="ok" and m["started"]<=m["ended"] and M.wait_read("101")["wait"]=={})
s.t("details: the day of CISA is kept with the list",json.loads(M.ATTACKED.read_text())["lists"]["debian:trixie"]["since"]=={HOT:"2026-11-17"})
fx=M.fixes_now; M.fixes_now=lambda: {"debian:trixie":{"nginx":["1.1"]}}; z=M.link_details(r)["machines"][0]["security"]; M.LINK_ROWS=1; q=M.link_details(r)["machines"][0]; M.LINK_ROWS=500; M.fixes_now=fx; pf=M.LOGDIR/r/"packs/101.json"; had=pf.read_text(); pf.write_text(json.dumps({**json.loads(had),"done":[[*x[:3],False] for x in json.loads(had)["done"]]})); y=M.link_details(r)["machines"][0]["security"]; pf.write_text(had); s.out=str(y); s.t("details: closes an attacked flaw, even if it is not marked as a security update",y==[["nginx",None,[HOT]]]); s.out=str((z,q)); s.t("details: a list from before the numbers: no flaw named; too many rows are counted",z[1]==["nginx",None,[]] and len(q["security"])==1 and q["more"]==1)
# the memory on its own: name, old version, new version, security
clock=[1e9]
class Now:
    def __getattr__(q,k): return getattr(time,k)
    def time(q): return clock[0]
M.time=Now(); P=lambda n,o="1",v="2",sec=True: [n,o,v,sec]
def note(ready,done=(),at=10): clock[0]+=at; return M.wait_note("7",r,ready,list(done),{}),M.wait_read("7")
note([]); z=[note([P("a"),P("b")])]; t1=int(clock[0]); z+=[note([P("a",v="3"),P("b")]),note(None),note([P("b")],[P("a",v="3")])]; s.out=str(z)
s.t("since: a newer version in between or an unknown list changes nothing, and placed is gone",z[1][1]["wait"]=={"a":[t1,""],"b":[t1,""]}==z[2][1]["wait"] and z[3][0]=={"a":[t1,""]} and list(z[3][1]["wait"])==["b"])
z=note([P("a",v="3")]); s.out=str(z); s.t("since: undone by a snapshot: it never stopped waiting, and what is no longer offered is gone",z[1]["wait"]=={"a":[t1,""]} and "a" not in z[1]["done"])
z=note([],[P("a",v="3"),P("new")]); s.out=str(z); s.t("since: placed without ever being seen: unknown",z[0]=={"a":[t1,""],"new":[None,""]}); z=note([P("a","3","4")]); s.t("since: the next update of the same package counts from now",z[1]["wait"]["a"][0]==int(clock[0]))
M.WAIT_MOST=3; z=note([P(str(i)) for i in range(5)]),note([P(str(i)) for i in range(5)]); s.out=str(z); s.t("since: limited, and what did not fit is unknown later",len(z[0][1]["wait"])==3 and list(z[1][1]["wait"].values())==[[int(clock[0])-10,""]]*3 and not z[0][1]["sure"])
M.wait_file("7").write_text('{"wait":{"a":5,"b":[1]},"done":[],"sure":1}'); z=note([P("a")]); s.out=str(z); s.t("since: a damaged file: unknown",z[1]["wait"]=={"a":[None,""]}); M.time=time
os.utime(M.wait_file("7"),(1,1)); os.utime(M.wait_file("101"),(1,1)); M.wait_tidy([{"key":"101"}]); s.t("since: a machine that is gone is cleaned up",[p.name for p in W.glob("*")]==["101.json"])
shutil.rmtree(W); W.write_text(""); time.sleep(1.1); s.pu("check","101"); s.t("since: cannot be written: the run itself does not suffer",s.r(101)=="uptodate" and "niet onthouden sinds wanneer" in open(f"{s.d}/log/{M.Runs().all()[0]['run']}/101.log").read())
print(sum(res),"passed",len(res)-sum(res),"failed"); shutil.rmtree(T,ignore_errors=True) if all(res) else print("kept:",T); sys.exit(res.count(False)>0)
