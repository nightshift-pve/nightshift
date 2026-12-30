# Updates through the central overview, for a cluster that reaches nothing else: who asks for it, that the gateway never has more than a ticket, what is refused and what is
# said then, and that it ends when it is turned off. Proxmox is the one of gateway_test.py, only its gateway really runs here; the other side follows docs/link.md, section "A way out".
import os,sys; os.environ.pop("PVU_KEV",None)      # run.py keeps the tests away from CISA with that; here nothing gets out anyway
H0=os.path.dirname(os.path.abspath(__file__)); src=open(H0+"/gateway_test.py").read(); exec(compile(src[:src.index("\nW=World(); d=go(")].replace("os.path.abspath(__file__)",repr(H0+"/gateway_test.py"),1),"gateway","exec"))
import socket,socketserver,ssl
[os.environ.pop(k,None) for k in("https_proxy","HTTPS_PROXY","http_proxy","HTTP_PROXY","all_proxy","ALL_PROXY")]
res.clear(); t=lambda name,ok,more="": (res.append(bool(ok)),print(f"  {'ok  ' if ok else 'FAIL'} through: {name}"+("" if ok else f"\n    {str(more)[-2500:]}"),flush=True))
def cert(n):
    f=str(T/n); subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN=x","-keyout",f+".key","-out",f+".pem"],check=True,capture_output=True)
    return f,hashlib.sha256(ssl.PEM_cert_to_DER_cert(open(f+".pem").read())).hexdigest()
def until(f,n=100):
    for _ in range(n):
        if x:=f(): return x
        time.sleep(.05)
BIG=os.urandom(3_000_000)
class Over:
    """The central overview: it answers the questions, and passes on to sources that are played here."""
    def __init__(o):
        o.f,o.finger=cert("over"); o.asked=[]; o.done=[]; o.streams=[]; o.no=None; o.shut={}; o.after=None; o.open=set(); o.n=0
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(o.f+".pem",o.f+".key"); O=o
        class In(socketserver.BaseRequestHandler):
            def handle(q):
                try: s=ctx.wrap_socket(q.request,server_side=True)
                except OSError: return
                O.open.add(s)
                with contextlib.suppress(OSError): O.stream(s)
                O.open.discard(s)
                with contextlib.suppress(OSError): s.close()
        o.srv=socketserver.ThreadingTCPServer(("127.0.0.1",0),In); o.srv.daemon_threads=True; o.port=o.srv.server_address[1]; threading.Thread(target=o.srv.serve_forever,daemon=True).start()
        f,_=cert("site"); o.site=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); o.site.load_cert_chain(f+".pem",f+".key"); o.conf={"url":"https://127.0.0.1:1","print":"a"*64,"id":"c_"+"1"*16,"token":"T"*43,"may":"view","by":"root@pam","since":1,"through":True}
    def talk(o,conf,path,body):
        """/1/way and /1/done, over the ordinary line."""
        o.asked.append((path,body))
        if path=="/1/done": o.done.append(body["id"]); return 200,{"names":{"deb.debian.org":2500000}}
        if o.no: x=o.no; o.no=x[1:] if isinstance(x,list) else x; return x[0] if isinstance(x,list) and x else (200,o.way()) if isinstance(x,list) else x
        return 200,o.way()
    def way(o): o.n+=1; o.ticket=f"{o.n:043d}"; return {"id":f"w_{o.n:016x}","ticket":o.ticket,"port":o.port,"print":o.finger,"seconds":60}
    def stream(o,s):
        head=b""
        while b"\r\n\r\n" not in head: head+=s.recv(4096)
        head,_,body=head.partition(b"\r\n\r\n"); n=int(re.search(rb"(?i)content-length: (\d+)",head)[1])
        while len(body)<n: body+=s.recv(4096)
        d=json.loads(body); o.streams.append((head.split(b"\r\n")[0].decode(),re.search(rb"Authorization: Way (\S+)",head)[1].decode(),d["name"],d["port"]))
        def no(code,why): b=json.dumps({"error":why}).encode(); s.sendall(b"HTTP/1.1 %d no\r\nContent-Length: %d\r\n\r\n"%(code,len(b))+b)
        if x:=o.shut.get(d["name"]): 
            if isinstance(x,list): x=x.pop(0) if x else None
            if x: return no(*x)
        if d["port"]==80:
            s.sendall(b"HTTP/1.1 200 ok\r\n\r\n"); q=s.recv(65536).decode(); o.question=q; s.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n"%len(BIG)+BIG); return
        s.sendall(b"HTTP/1.1 200 ok\r\n\r\n"); a,b=socket.socketpair()          # inside it another encrypted stream, with a source that is played here
        def source():
            with contextlib.suppress(OSError):
                w=o.site.wrap_socket(b,server_side=True); got=b""
                while not got.endswith(b"END"): 
                    if not (x:=w.recv(65536)): return
                    got+=x
                w.sendall(got[:-3]); w.close()
        threading.Thread(target=source,daemon=True).start()
        while True:         # in one thread: an encrypted line may not be read and written at the same time
            for r in ([s] if s.pending() else M.select.select([s,a],[],[],30)[0]) or [None]:
                if r is None: return
                if r is a:
                    if not (x:=a.recv(65536)): return
                    s.settimeout(30); s.sendall(x); continue
                s.settimeout(0)
                try: x=s.recv(65536)
                except ssl.SSLWantReadError: continue
                if not x: return
                a.sendall(x)
O=Over(); LINK=P/"priv/nightshift-link.json"
def go(*a,_go=go,**k):          # the log of a node has another sign in its name
    d=_go(*a,**k); go.log.update({j:"".join(f.read_text() for f in (T/"log").glob(f"*/{j.replace(':','-')}.log")) for j in d if ":" in j}); return d
def link(on=True): LINK.parent.mkdir(parents=True,exist_ok=True); LINK.write_text(json.dumps({**O.conf,"through":on}))
M.link_talk=O.talk; real_find=socket.getaddrinfo; looked=[]
def find(host,*a,**k):
    if not re.fullmatch(r"[\d.]+",str(host)): looked.append(host); raise socket.gaierror("no internet here")
    return real_find(host,*a,**k)
socket.getaddrinfo=find

# ---------- the gateway with a way
def gate(names,way=None):
    log=io.StringIO(); g=M.GateServer(("127.0.0.1",0),names,log,way=way or {"url":f"https://127.0.0.1:{O.port}","print":O.finger,"ticket":"t"*43,"proxy":None}); threading.Thread(target=g.serve_forever,daemon=True).start(); return g.server_address,log,g
def plain(at,url,how="GET",more=""):
    s=socket.create_connection(at,10); s.settimeout(20); s.sendall(f"{how} {url} HTTP/1.1\r\nHost: evil.example\r\n{more}\r\n".encode()); got=b""
    with contextlib.suppress(OSError):
        while x:=s.recv(65536): got+=x
    return got
def closed(at,name,data=b"",sni=None):
    """An encrypted fetch: everything that is sent comes back."""
    s=socket.create_connection(at,10); s.settimeout(20); s.sendall(f"CONNECT {name}:443 HTTP/1.1\r\n\r\n".encode()); head=b""
    while not head.endswith(b"\r\n\r\n"):
        x=s.recv(1)
        if not x: return head
        head+=x
    if b" 200 " not in head: return head
    c=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname=False; c.verify_mode=ssl.CERT_NONE; w=c.wrap_socket(s,server_hostname=sni or name); got=b""
    with contextlib.suppress(OSError):
        w.sendall(data+b"END")          # that source only answers after the last of it
        while x:=w.recv(65536): got+=x
    return got
def quietly(f,*a):
    try: return f(*a)
    except OSError as e: return type(e).__name__.encode()
at,log,g=gate(["deb.debian.org","apt.lan:3142"]); got=plain(at,"http://deb.debian.org/a/b","GET","X-A: 1\r\nProxy-Authorization: secret\r\n")
t("http: whole, with the ticket, and the question names the source",got.endswith(BIG) and O.streams==[("POST /1/through HTTP/1.1","t"*43,"deb.debian.org",80)] and "Host: deb.debian.org\r\n" in O.question and "evil" not in O.question and "secret" not in O.question,(len(got),O.streams))
got=closed(at,"deb.debian.org",BIG); t("https: whole in both directions, and it stays closed",got==BIG and O.streams[-1][3]==443,len(got))
n=len(O.streams); a=plain(at,"http://evil.example/"); b=quietly(closed,at,"evil.example"); c=quietly(closed,at,"deb.debian.org",b"","evil.example"); d=plain(at,"http://deb.debian.org:8080/")
t("not on the list, another name inside, another port: nothing goes to the other side",b" 403 " in a and b" 403 " in b and len(O.streams)==n and b" 403 " in d and "refused CONNECT deb.debian.org asks-for-evil.example" in log.getvalue(),(a,b,c,d,log.getvalue()))
t("a name is never looked up here",not looked,looked); plain(at,"http://apt.lan:3142/x"); t("a place in the own network does not go there, and is looked up here",looked==["apt.lan"] and len(O.streams)==n,looked); looked.clear()
O.shut={"deb.debian.org":(403,"address")}; got=plain(at,"http://deb.debian.org/"); t("refused over there: the machine hears no, the log hears why",b" 403 " in got and "refused GET deb.debian.org there-address" in log.getvalue(),log.getvalue())
O.shut={"deb.debian.org":(500,{"x":["\n"]})}; plain(at,"http://deb.debian.org/"); t("a strange answer is no answer","there-unknown" in log.getvalue() and "x" not in log.getvalue().split("there-unknown")[1][:3],log.getvalue())
O.shut={"deb.debian.org":[(429,"streams"),(503,"busy")]}; n=len(O.streams); got=plain(at,"http://deb.debian.org/"); t("too many at once: waits for a place",got.endswith(BIG) and len(O.streams)==n+3,(len(got),len(O.streams)-n)); O.shut={}
at2,log2,_=gate(["deb.debian.org"],{"url":f"https://127.0.0.1:{O.port}","print":"0"*64,"ticket":"t"*43,"proxy":None}); n=len(O.streams); got=plain(at2,"http://deb.debian.org/"); t("another certificate: not even the ticket is sent",b" 502 " in got and len(O.streams)==n and log2.getvalue().startswith("away "),(got,log2.getvalue()))
at3,log3,_=gate(["deb.debian.org"],{"url":"https://127.0.0.1:9","print":"0"*64,"ticket":"t"*43,"proxy":None}); got=plain(at3,"http://deb.debian.org/"); t("nobody there",b" 502 " in got and "away GET deb.debian.org" in log3.getvalue(),(got,log3.getvalue()))

# ---------- asking for it
ask=lambda names=("deb.debian.org",): raised(M.WayOut,O.conf,"101","web01","update",list(names),7200)
M.POLL=0.01
for name,answer,word in(("a name that waits",(403,{"error":"names","names":["deb.debian.org","b\x1b[2J.example"]}),"akkoord gaan met: deb.debian.org"),("switched off there",(403,{"error":"off"}),"niet aan"),("the amount is used up",(429,{"error":"amount"}),"hoeveelheid van vandaag"),
  ("too many updates",(429,{"error":"full"}),"te veel updates"),("that process is away",(503,{"error":"away"}),"geen antwoord"),("an older one",(404,{}),"te oud"),("a name that can never be",(400,{"error":"names"}),"nooit"),("not known there",(401,{"error":"unknown"}),"niet bekend"),
  ("a strange answer",(200,{"id":"x"}),"geen goed antwoord"),("another strange one",(403,{"error":["x"]}),"geen goed antwoord"),("a port that is no port",(200,{**O.way(),"port":True}),"geen goed antwoord"),("busy, three times",(429,{"error":"slow"}),"te druk")):
    O.no=answer; e=ask(); t(f"no: {name}",e.startswith("via het centraal overzicht: ") and word in e and "\x1b" not in e,e)
O.no=[(429,{"error":"slow"})]; O.asked.clear(); t("busy for a moment: asked again",not ask() and len(O.asked)==2,O.asked); O.no=None

# ---------- whole updates
base=World
class World(base):
    """The gateway on the node really runs, and the machine really fetches."""
    def __init__(w,**k): w.gates={}; w.ways=[]; w.fetch=["http://deb.debian.org/x"]; w.got=[]; w.files=[]; super().__init__(**k); link(); O.asked.clear(); O.done.clear(); O.streams.clear(); O.shut={}; O.no=None; looked.clear()
    def do(w,node,a,c,data):
        s=a[2] if a[0]=="sh" and len(a)>2 else ""
        if a[0]!="pct" and len(a)>2 and a[1]==M.AGENT: rc,out=w.guest(node,a); return R(rc,out)
        if "set -C" in s: r=w.real(a,data); f=Path(a[-1].replace("/run/",f"{T}/node/")); w.files.append((oct(f.stat().st_mode&0o777),json.loads(f.read_text()))); return r
        if "nightshift-gateway-host" in s and "_gateway" not in s:
            if s.startswith("systemctl stop") and ("rm -f" in s or "is-active" not in s and "reset-failed" not in s): w.end("host")
            if "rm -f" in s: return R(0,"eof=")
            if ".came" in s: return R(0,"{}")
            if s.startswith("cat "): return R(0,w.gates["host"][1].getvalue()) if "host" in w.gates else R(1)
            return R(0,"active")
        if "_gateway" in s:
            x=__import__("shlex").split(s.split(" && ")[0]); x=x[x.index("_gateway")+1:]; f=next((y[4:] for y in x if y.startswith("way=")),None); names=x[x.index(next(y for y in x if y.endswith(".log")))+1:]; net=re.search(r"gateway-(\w+)\.log",s)[1]
            place=f and Path(f.replace("/run/",f"{T}/node/")); way=json.loads(place.read_text()) if f else None; w.ways+=[(net,x[x.index("-") if "-" in x else x.index("here")],way,names)]
            if place: place.unlink()
            at,log,g=gate(names,way); log.write(f"ready\nport {at[1]}\n"); w.gates[net]=(at,log,g)
            if net=="host": return R(0)
        elif (m:=re.search(r"nightshift-gateway-(door\d+)",s)):
            if s.startswith("cat ") and ".came" not in s and m[1] in w.gates: return R(0,w.gates[m[1]][1].getvalue())
            if s.startswith("systemctl stop"): w.end(m[1])
        return super().do(node,a,c,data)
    def end(w,net):
        if net in w.gates: at,log,g=w.gates[net]; g.shutdown(); g.server_close()
    def path(w,n): return super().path(n) if isinstance(n,int) else P/".members"        # a node has no configuration of its own
    def guest(w,n,a):
        if len(a)>2 and a[1]==M.AGENT and a[2]=="start":
            r=super().guest(n,a); proxy=next((x[6:] for x in a if x.startswith("proxy=")),"")
            if proxy and "169.254" not in proxy: at=(proxy.split("//")[1].split(":")[0],int(proxy.rsplit(":",1)[1])); w.got+=[(n,plain(at,u)[-20:]==BIG[-20:]) for u in w.fetch]
            return r
        return super().guest(n,a)
    def shut(w): return super().shut() and not [f for f in (T/"node").glob("*")]
W=World(); d=go("101","102","host:node-01"); S={n:a for n,_,a in W.started}
t("a machine and a node: checked that way, and really fetched",d["101"]["result"]==d["host:node-01"]["result"]=="ok" and d["101"]["msg"].endswith("via de host") and d["host:node-01"]["msg"].endswith("via het centraal overzicht") and dict(W.got)=={101:True,"node-01":True},(d,W.got,go.log))
t("asked once per update, for that machine, with only its sources",sorted((b["for"],b["name"],b["what"],b["names"]) for p,b in O.asked if p=="/1/way")==[("101","web01","check",["deb.debian.org","security.debian.org"]),("host:node-01","node-01","check",["deb.debian.org","security.debian.org"])],O.asked)
t("each one is ended, and in the log with the number of the other side",sorted(O.done)==sorted(x["id"] for x in [{"id":f"w_{i:016x}"} for i in(O.n-1,O.n)]) and all(re.search(r"nummer (w_[0-9a-f]{16}): deb\.debian\.org \(2\.5 MB\)",go.log[k]) for k in("101","host:node-01")),(O.done,go.log))
t("the machine that has internet of its own does not go there",not any(x.startswith("proxy=") for x in S[102]) and "102" not in str(O.asked))
t("the ticket is in a file for root alone, never in a command or a log; the token nowhere",len(W.files)==2 and all(m=="0o600" and len(w["ticket"])==43 and set(w)=={"url","print","ticket","proxy"} for m,w in W.files) and not any(w["ticket"] in "\n".join(W.ran)+"".join(go.log.values())+go.all for _,w in W.files) and "T"*43 not in "\n".join(W.ran)+str(W.files),W.files)
t("the node: its own gateway listens only on the node, and nothing else is made for it",[x[1] for x in W.ways if x[0]=="host"]==["here"] and "proxy=http://127.0.0.1:" in " ".join(S["node-01"]) and not W.did("bridge.*nshost"),W.ways)
t("nothing is looked up here, and nothing is left",not looked and W.shut() and W.same(),(looked,list((T/"node").glob("*"))))
W=World(); d=go("101",mode="run"); n=[b for p,b in O.asked if p=="/1/way"]; t("updating takes more steps, and is one number",len(n)==1 and n[0]["what"]=="update" and len(O.done)==1 and len(W.started)>=1,(O.asked,W.started))
for label,came,said in(("a number that is too large",10**400,None),("no number at all",float("inf"),None),("less than nothing",-1,None),("text","5",None)):
    W=World(); M.link_talk=lambda c,p,b,came=came: (200,{"names":{"deb.debian.org":came,"x\n2026-01-01 00:00:00 resultaat: ok forged":1}}) if p=="/1/done" else O.talk(c,p,b); d=go("101",mode="run",stall="3s")["101"]; M.link_talk=O.talk
    t(f"how much went by, {label}: the update stays what it was, and the log is ours",d["result"]=="ok" and d["phase"]=="klaar" and "forged" not in go.log["101"] and "niets opgehaald" in go.log["101"],(d,go.log["101"][-600:]))
W=World(); link(False); d=go("101","host:node-01"); t("off: nobody asks, and everything is as before",not O.asked and all(x[2] is None for x in W.ways) and len(W.ways)==1 and d["host:node-01"]["result"]=="ok" and "overzicht" not in d["host:node-01"]["msg"],(O.asked,W.ways,d))
W=World(); O.no=(403,{"error":"names","names":["security.debian.org"]}); d=go("101","host:node-01"); t("not agreed yet: skipped, with the names, and nothing began",all(x["result"]=="skipped" and "akkoord gaan met: security.debian.org" in x["msg"] for x in d.values()) and not W.started and not W.ways and W.shut() and W.same() and not O.done,(d,W.started))
t("the node does not say that it goes through a host",d["host:node-01"]["msg"].startswith("via het centraal overzicht: "),d)
real_talk=M.link_talk
def nobody(*a): raise M.Fail("geen verbinding: No route to host")
W=World(); M.link_talk=nobody; d=go("101","host:node-01"); M.link_talk=real_talk; t("the other side is not there: skipped, and a machine says with what there is no connection, like the node",{k:x["msg"] for k,x in d.items()}=={"101":"via de host: via het centraal overzicht: geen verbinding: No route to host","host:node-01":"via het centraal overzicht: geen verbinding: No route to host"} and all(x["result"]=="skipped" for x in d.values()) and not W.started and not W.ways and W.shut() and W.same(),d)
W=World(src=["http://10.10.0.9:3142/debian"]); W.fetch=[]; d=go("host:node-01",gateway_sources=["10.10.0.9:3142"]); t("a node with only sources in the own network needs no way out",d["host:node-01"]["result"]=="ok" and not O.asked and not W.ways and not any(x.startswith("proxy=") for x in W.started[0][2]),(d,O.asked))
W=World(answer=("failed","upgrade mislukt")); O.shut={"deb.debian.org":(429,"amount")}; d=go("101")["101"]; t("ended over there in the middle: the result says why",d["result"]=="failed" and "hoeveelheid van vandaag is daar op" in d["msg"] and W.shut() and len(O.done)==1,(d,go.log))
t("and no source is called refused, because it was right",not any("niet doorgelaten" in x for x in d["warnings"]),d["warnings"])
W=World(answer=("failed","upgrade mislukt")); W.hook=lambda c: (link(False),until(lambda: W.did("systemctl stop nightshift-gateway-door1$"),400)) if c.startswith("UPDATE") else None; d=go("101")["101"]
t("turned off here in the middle: the gateway stops at once, and the result says so",W.did("systemctl stop nightshift-gateway-door1$") and "hier uitgezet" in d["msg"] and W.shut(),(d,W.ran[-12:]))
def gone():
    """Proxmox itself is updated: its shared folder is away for a moment."""
    a,b=P/".members",T/"members"; k=LINK.read_text(); os.rename(a,b); LINK.unlink(); time.sleep(.6); LINK.write_text(k); os.rename(b,a)
W=World(); W.hook=lambda c: gone() if c.startswith("UPDATE") else None; d=go("host:node-01",mode="run")["host:node-01"]
t("the shared folder is away while the node updates Proxmox: that is not turning it off",d["result"]=="ok" and "via het centraal overzicht" in d["msg"] and not W.did("systemctl stop nightshift-gateway-host$") and len(O.done)==1,(d,go.log))
# a rehearsal: only as far as the closed network
import types
def rehearse(names,win=False):
    link(); O.asked.clear(); O.no=None; made=[]; q=types.SimpleNamespace; r=M.Rehearsal.__new__(M.Rehearsal); r.pace=1; r.real=q(node=q(name="node-01"),win=win,key="101",name="web01"); r.job=q(way=None,t=q(key="101",name="web01")); r.mode="rehearse"; r.cfg=M.DEFAULTS; r.cluster=q(nodes={"node-01":None})
    r.wait_backup=lambda: None; r.choose=lambda: (names,"vol",{},"local"); r.set=r.log=lambda *a,**k: None; r.write_down=lambda *a: None; old=M.ClosedNet
    def net(node,names,**k): made.append((names,k)); raise M.Fail("far enough")
    M.ClosedNet=net
    try: return raised(r.steps),made
    finally: M.ClosedNet=old
e,made=rehearse(["deb.debian.org"]); t("a copy that is rehearsed goes that way too","far enough" in e and made[0][1]["way"]["ticket"]==O.ticket and O.asked[0][1]["for"]=="101",(e,made))
e,made=rehearse([".microsoft.com"],True); t("a copy of Windows cannot, and says so before anything is made","kopie van Windows" in e and not made and not O.asked,(e,made))

# ---------- what the program fetches itself
link(); import urllib.request as U
class Site(socketserver.StreamRequestHandler):
    def handle(q): pass
seen=[]; M.releases=lambda: ["debian:trixie"]; real_opener=M.opener
def opener(url,hop=None): seen.append((url,getattr(M.OWN_WAY,"proxy",None))); raise OSError("not today")
M.opener=opener; O.asked.clear(); O.done.clear()
with quiet(): raised(M.look_newer)
t("a new version: through there, with three names, and ended",seen and all(p and p.startswith("http://127.0.0.1:") for _,p in seen) and [b["names"] for p,b in O.asked if p=="/1/way"]==[["github.com","objects.githubusercontent.com","release-assets.githubusercontent.com"]] and O.asked[0][1]["what"]=="version" and len(O.done)==1,(seen,O.asked))
seen.clear(); O.asked.clear(); O.done.clear()
with quiet(): raised(M.look_attacked)
t("the lists of flaws too",seen and all(p for _,p in seen) and [b["what"] for p,b in O.asked if p=="/1/way"]==["lists"] and "www.cisa.gov" in O.asked[0][1]["names"] and len(O.done)==1,(seen,O.asked))
t("and after that nothing of it is left in this program",getattr(M.OWN_WAY,"proxy",None) is None)
seen.clear(); O.asked.clear(); M.OWN_SIG.unlink(missing_ok=True)
with quiet(): e=raised(M.own_release)
t("the signature for an account that may do little on a machine outside Proxmox too",seen and all(p for _,p in seen) and seen[0][0].endswith(f"/v{M.VERSION}/nightshift.sig") and [b["what"] for p,b in O.asked if p=="/1/way"]==["version"],(e,seen,O.asked))
seen.clear(); O.asked.clear(); link(False)
with quiet(): raised(M.look_newer)
t("off: it goes out itself",seen and seen[0][1] is None and not O.asked,(seen,O.asked))
# really through it, up to the certificate of the site, that is looked at here and not over there
M.opener=real_opener; link()
with M.own_way(("https://github.com/x",),"version"): 
    n=len(O.streams); e=""
    try: M.opener("https://github.com/x",U.HTTPRedirectHandler).open("https://github.com/x",timeout=10)
    except OSError as x: e=str(x)
t("the certificate of the site is checked here: the other side cannot put another site in between","CERTIFICATE_VERIFY_FAILED" in e and O.streams[n:]and O.streams[-1][2:]==("github.com",443),(e,O.streams[n:]))
socket.getaddrinfo=real_find
shutil.rmtree(T,ignore_errors=True); print(f"{sum(res)} passed {len(res)-sum(res)} failed"); sys.exit(not all(res))
