# The link with a central overview: pairing, the certificate, what is sent, tasks and their limits, and losing contact. The other side is a small pretend server that follows the contract.
import os; os.environ.setdefault("PVU_LANG","nl"); os.environ["PVU_LINKMOST"]="2"; [os.environ.pop(k,None) for k in("https_proxy","HTTPS_PROXY","http_proxy","HTTP_PROXY","all_proxy","ALL_PROXY")]
import base64,gzip,hashlib,importlib.machinery,importlib.util,io,contextlib,ssl,socketserver,sys
H0=os.path.dirname(os.path.abspath(__file__)); src=open(H0+"/web_test.py").read(); exec(compile(src[:src.index("\nTT=T;")].replace("os.path.abspath(__file__)",repr(H0+"/web_test.py"),1),"web","exec"))
# A second cluster without the services, for the parts on their own
c=Cl("lijn"); c.g(101,"web01",state={"up":["a"]}); c.g(102,"web02","pve2",state={"up":[]}); c.g(105,"archief","pve3",tags="noupdate",state={"up":["a"]}); open(c.d+"/pve/user.cfg","w").write(CFG); c.pu("check","all","host")
TT=T; T=lambda n,c,x="": (setattr(s,"out",str(x)[:2500]),s.t("link: "+n,bool(c)))
def tot(f,n=200):
    for _ in range(n):
        try:
            if x:=f(): return x
        except (KeyError,IndexError,TypeError): pass
        time.sleep(.1)
# --- the other side
def cert(n):
    f=s.d+"/"+n; subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN=overview","-keyout",f+".key","-out",f+".pem"],check=True,capture_output=True)
    return f,hashlib.sha256(ssl.PEM_cert_to_DER_cert(open(f+".pem").read())).hexdigest()
class Over:
    """Keeps what came in, and answers as the contract says unless `odd` says otherwise."""
    def __init__(o,name):
        o.got,o.raw,o.tasks,o.sum,o.report,o.codes,o.known,o.odd,o.send,o.every,o.more,o.runs=[],[],[],"",None,{},{},None,False,10,[],{}; f,o.finger=cert(name); O=o
        class In(http.server.BaseHTTPRequestHandler):
            def log_message(q,*a): pass
            def handle_one_request(q): O.raw.append(len(q.rfile.peek(1))); super().handle_one_request()
            def out(q,c,d,**h):
                b=d if isinstance(d,bytes) else json.dumps(d).encode(); q.send_response(c); [q.send_header(k,v) for k,v in h.items()]; q.send_header("Content-Length",str(len(b))); q.end_headers(); q.wfile.write(b)
            def do_GET(q): O.got.append(("GET "+q.path,{},"")); q.out(200,{})
            def do_POST(q):
                b=q.rfile.read(int(q.headers["Content-Length"])); O.size=len(b); zipped=q.headers.get("Content-Encoding")=="gzip"; b=gzip.decompress(b) if zipped else b; d=json.loads(b); a=q.headers.get("Authorization",""); O.got.append((q.path,d,a)); O.heads=dict(q.headers)
                if O.odd and (x:=O.odd(q)) is not None: return q.out(*x) if x else None
                if q.path=="/1/pair":
                    if not O.codes.pop(d["code"],None): return q.out(403,{"error":"code"})
                    i,t="c_"+os.urandom(8).hex(),base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("="); O.known[i]=t; O.last=(i,t); return q.out(200,{"id":i,"token":t})
                i,_,t=a.removeprefix("Bearer ").partition(".")
                if O.known.get(i)!=t: return q.out(401,{"error":"unknown"})
                if q.path=="/1/leave": del O.known[i]; return q.out(200,{})
                if q.path=="/1/report":
                    if hashlib.sha256(json.dumps(d["report"],sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()!=d["sum"]: return q.out(400,{"error":"sum"})
                    O.sum,O.report=d["sum"],d["report"]; O.zipped=zipped
                elif q.path=="/1/run": return q.out(200,{})
                else: ids={x["id"] for x in d["done"]}; O.more+=d["done"]; O.tasks=[t for t in O.tasks if t.get("id") not in ids]
                q.out(200,{"send":O.send or q.path=="/1/beat" and d["sum"]!=O.sum,"tasks":O.tasks if q.path=="/1/beat" else [],"every":O.every,"later":"unknown field",**O.runs})
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(f+".pem",f+".key")
        class Srv(http.server.ThreadingHTTPServer):
            def finish_request(q,r,a):
                r.settimeout(20)
                with ctx.wrap_socket(r,server_side=True) as t: q.RequestHandlerClass(t,a,q)
            def handle_error(q,*a): pass
        class Srv6(Srv): address_family=socket.AF_INET6
        o.Srv,o.Srv6,o.In=Srv,Srv6,In; o.port=o.open(); o.url=f"https://127.0.0.1:{o.port}"
    def open(o,six=False):
        """The same server at one more address."""
        v=(o.Srv6 if six else o.Srv)(("::1" if six else "127.0.0.1",0),o.In); threading.Thread(target=v.serve_forever,daemon=True).start(); return v.server_address[1]
    def code(o,**k):
        c=base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("="); o.codes[c]=1; return "nsb1."+base64.urlsafe_b64encode(json.dumps({"u":o.url,"f":o.finger,"c":c,**k}).encode()).decode().rstrip("=")
    def n(o,path="/1/beat"): return sum(p==path for p,_,_ in o.got)
class Proxy(socketserver.BaseRequestHandler):
    """Lets everything through to `to`, whatever name was asked."""
    asked=[]; to=0
    def handle(q):
        head=b""
        while b"\r\n\r\n" not in head: head+=q.request.recv(4096)
        Proxy.asked.append(head.decode()); w=socket.create_connection(("127.0.0.1",Proxy.to)); q.request.sendall(b"HTTP/1.1 200 ok\r\n\r\n")
        def pump(a,b):
            with contextlib.suppress(OSError):
                while x:=a.recv(65536): b.sendall(x)
            for z in(a,b):
                with contextlib.suppress(OSError): z.shutdown(socket.SHUT_RDWR)
        t=threading.Thread(target=pump,args=(w,q.request),daemon=True); t.start(); pump(q.request,w); t.join(5); w.close()
O=Over("one"); LF=s.d+"/pve/priv/nightshift-link.json"

# --- the parts on their own, with a cluster of their own, so without the services
old=dict(os.environ); os.environ.update({k:v for k,v in c.env().items() if k[:4]=="PVU_" or k=="PATH"}); os.environ["PVU_POLL"]="1"
l=importlib.machinery.SourceFileLoader("nsl",PU); M=importlib.util.module_from_spec(importlib.util.spec_from_loader("nsl",l)); sys.modules["nsl"]=M; l.exec_module(M); os.environ.clear(); os.environ.update(old)
os.environ["PATH"]=H+"/pbin:"+os.environ["PATH"]; os.environ["PVU_FAKE"]=c.d; M.LOGDIR.mkdir(exist_ok=True); CF=c.d+"/pve/priv/nightshift-link.json"
def err(f,*a):
    try: f(*a)
    except (M.Fail,M.Usage,M.Deny) as e: return f"{type(e).__name__}: {e}"
def pack(d): return "nsb1."+base64.urlsafe_b64encode(d if isinstance(d,bytes) else json.dumps(d).encode()).decode().rstrip("=")
try:
    G={"u":"https://over.example:8443","f":"a"*64,"c":"C"*43}; bad=["",None,"nsb1.","nsb2."+pack(G)[5:],pack(G)[:-9],pack(G)+"!",pack(b"\xff\xfe"),pack([1]),pack(b"["*600),pack({**G,"f":None}),pack({**G,"f":"A"*64}),pack({**G,"c":"C"*42}),pack({**G,"c":5}),pack({**G,"c":"C"*42+"\n"})]
    bad+=[pack({**G,"u":u}) for u in("http://over.example","https://a:b@over.example","https://over.example/x","https://over.example?x","https://over.example#x","https://over.example:99999","https://over.example\r\nX: y","https://","file:///etc/passwd",5,"https://ov er","https://[::1")]
    z=[err(M.link_code,x) for x in bad]; T("a pairing code that is not right is refused, and never repeated",all(x and "koppelcode klopt niet" in x and "CCCC" not in x for x in z),z)
    T("a good code",M.link_code(" "+pack(G)+"\n")=={"url":"https://over.example:8443","print":"a"*64,"code":"C"*43} and M.link_code(pack({**G,"u":"https://[fd00::1]:8443/","f":""}))["url"]=="https://[fd00::1]:8443")
    # the certificate
    con={"url":O.url,"print":"0"*64,"id":"c_"+"1"*16,"token":"t"*43}; e=err(M.link_talk,con,"/1/beat",{"geheim":1}); time.sleep(.3); T("another certificate: not one byte is sent",e and "ander" in e and not O.got and not any(O.raw),(e,O.got,O.raw))
    e=err(M.link_talk,{**con,"print":""},"/1/beat",{}); time.sleep(.3); T("without a fingerprint an unknown certificate is refused",e and "vertrouwd" in e and not any(O.raw),(e,O.raw))
    px=socketserver.ThreadingTCPServer(("127.0.0.1",0),Proxy); px.daemon_threads=True; threading.Thread(target=px.serve_forever,daemon=True).start(); Proxy.to=O.port; dc=c.d+"/pve/datacenter.cfg"; was=open(dc).read() if os.path.exists(dc) else None
    open(dc,"w").write(f"http_proxy: http://jan:woord@127.0.0.1:{px.server_address[1]}\n"); far={**con,"url":"https://over.example:8443"}
    e=err(M.link_talk,far,"/1/beat",{}); time.sleep(.3); T("another certificate behind the proxy: nothing is sent either",e and "ander" in e and not any(O.raw) and Proxy.asked[0].startswith("CONNECT over.example:8443 "),(e,O.raw,Proxy.asked))
    z=M.link_talk({**far,"print":O.finger},"/1/beat",{}); T("the right one behind the proxy, that never sees the token",z[0]==401 and len(O.got)==1 and "Basic "+base64.b64encode(b"jan:woord").decode() in Proxy.asked[1] and "t"*43 not in "".join(Proxy.asked) and "Proxy-Authorization" not in O.heads,(z,Proxy.asked))
    n=len(Proxy.asked); M.link_talk({**con,"print":O.finger},"/1/beat",{}); T("an address in the own network goes around the proxy",len(Proxy.asked)==n); open(dc,"w").write(was) if was is not None else os.unlink(dc)
    # odd answers
    con["print"]=O.finger; ask=lambda path="/1/beat": err(lambda: M.link_beat(K.conf,path,{})); K=M.Link(); K.conf=con; good={"send":False,"tasks":[],"every":30}
    def drip(q):
        q.send_response(200); q.send_header("Content-Length","100000"); q.end_headers()
        with contextlib.suppress(OSError):
            for _ in range(80): q.wfile.write(b" "); q.wfile.flush(); time.sleep(.1)
        return ()
    O.odd=drip; t=time.time(); e=ask(); T("an answer drop by drop: cut off in time",e and "op tijd" in e and time.time()-t<4,(e,time.time()-t))
    O.odd=lambda q:(time.sleep(3),())[1]; t=time.time(); e=ask(); T("no answer: cut off in time",e and time.time()-t<4,e)
    O.odd=lambda q:(200,json.dumps({**good,"x":"a"*300000}).encode()); e=ask(); T("an answer that is too large",e and "geen goed antwoord" in e,e)
    n=O.n("GET /ergens"); O.odd=lambda q:(302,{**good},); a=ask(); O.odd=lambda q:(q.out(302,good,Location=O.url+"/ergens"),())[1]; b=ask(); T("is not sent on to somewhere else",a and b and "302" in a and "302" in b and O.n("GET /ergens")==n,(a,b))
    z=[]
    for x in(b"",b"<html>",b"\xff\xfe",b"["*100000,b"NaN",[],"x",None,{},{**good,"send":1},{**good,"tasks":{}},{**good,"tasks":None},{**good,"every":True},{**good,"every":"30"},{**good,"every":3.5}): O.odd=lambda q:(200,x); z.append(ask())
    O.odd=lambda q:(500,good); z.append(ask()); O.odd=lambda q:(401,{"error":"else"}); z.append(ask()); T("answers of another kind are no answers",all(x and "geen goed antwoord" in x for x in z),z); O.odd=None
    # tasks, through the real door of the executing part
    D=M.Doer(); started=[]; D.do_start=lambda q,user,inv:(started.append((user,q["spec"],q.get("queue"))),{"run":"x","audit":"gestart"})[1]; D.do_stop=lambda q,user,inv:(started.append((user,"stop",q["run"])),{"audit":"stopt"})[1]; M.ask_unix=lambda path,q,timeout=0: D.answer(json.loads(json.dumps(q)))
    os.makedirs(os.path.dirname(CF),exist_ok=True)
    def link(may="view",**k): json.dump({**con,"may":may,"by":"root@pam","since":int(time.time()),**k},open(CF,"w"))
    def fresh(g): g.begin,g.span,g.lines,g.more=-1e9,60,0,0
    def turn(*tasks,may="update"):
        """What becomes of these tasks: the answers and what was started."""
        link(may); K.conf=M.link_conf(); K.mem=M.link_memory(K.conf); K.mem["done"]=[]; started.clear(); K.gate.told={}; fresh(K.gate); K.hour.clear()
        with contextlib.redirect_stdout(io.StringIO()): K.work(list(tasks))
        return [d["text"] for d in K.mem["done"]],[d["ok"] for d in K.mem["done"]],list(started)
    tid=lambda: "t_"+os.urandom(8).hex(); task=lambda do="update",m=("101",),**k: {"id":tid(),"do":do,"machines":list(m) if m is not None else None,"until":int(time.time())+600,"by":"anna",**k}; log=lambda: open(c.d+"/log/web.log").read()
    t1=task(); z=turn(t1,task("check"),may="view"); T("only watching: refused, also a check, and in the log",z[1]==[False,False] and not z[2] and "alleen meekijken" in z[0][0] and t1["id"] in log() and "link!anna" in log(),z)
    e=[D.answer({"op":"start","user":"link!anna","spec":{"act":"run","pick":["101"]}}) for _ in(1,)]; T("only watching: the executing part refuses it on its own",e[0]["code"]==403 and not started,e)
    t2=task(); z=turn(t2,task("check",None),task(m=("101","105","101"))); T("may update: started, in line, and an excluded machine stays out",z[1]==[True]*3 and z[2]==[("link!anna",{"act":"run","pick":["101"],"os":[]},True),("link!anna",{"act":"check","pick":[],"os":["linux","windows"]},True),("link!anna",{"act":"run","pick":["101"],"os":[]},True)],z)
    z=turn(t2); K2=M.Link(); link("update"); K2.conf=M.link_conf(); K2.mem=M.link_memory(K2.conf); K2.work([t2]); T("the same task again, also after a restart: not a second time",z[2]==[] and z[1]==[True] and not started and "al geweest" in log() and K2.mem["done"][0]["ok"],z)
    B=dict(expired=task(until=int(time.time())-1),far=task(until=int(time.time())+1000),unknown=task(m=("101","999")),host=task(m=("host:pve1",)),word=task("reboot"),power=task("power"),nothing=task(m=()),excluded=task(m=("105",)),flag=task(until=True),text=task(until="9999999999"),many=task(m=["101"]*2001),number=task(m=[101]),string={**task(),"machines":"101"},do=task(["update"]),by=task(by="a"*65),who={**task(),"by":None},infinite=task(until=float("inf")),huge=task(until=10**400),low=task(until=-10**400))
    z={k:turn(t) for k,t in B.items()}; T("every wrong task is refused as a whole",all(v[1]==[False] and not v[2] for v in z.values()) and all(t["id"] in log() for t in B.values()),{k:v for k,v in z.items() if v[1]!=[False] or v[2]})
    T("a number of a thousand digits is simply too long or over",z["huge"][0]==["deze opdracht is te lang geldig, of de klok van dit cluster loopt achter"] and z["low"][0]==["deze opdracht is verlopen, of de klok van dit cluster loopt voor"],(z["huge"],z["low"]))
    n=log().count("\n"); z=turn("x",None,5,[],{},{"id":5},{"id":"t_1"},{"id":"../../x"}); T("without a proper number: nothing, but in the log",z==([],[],[]) and log().count("\n")>n,z)
    z=turn({**task(),"flags":["--rest"],"spec":{"act":"remove"},"op":"configset"}); T("other fields are ignored",z[2]==[("link!anna",{"act":"run","pick":["101"],"os":[]},True)],z)
    z=turn(task(by="an\nna\x1b[31m<b>|link!")); T("a name is only ever a name",z[2][0][0]=="link!anna31mblink" and "\x1b" not in log(),z); z=turn(*[task("check") for _ in range(30)]); T("at most twenty at once",len(z[2])==20 and "10 opdrachten te veel" in log())
    # nobody over there gets past the test group of this cluster, and nobody floods it
    K.alone.clear(); z=turn(task(m=("102","101","105"))); T("several machines by name are a group: they wait for the test group like the rest",z[2]==[("link!anna",{"act":"run","pick":["101","102"],"os":[],"group":True},True)],z)
    z=turn(*[task() for _ in range(7)]); T("one by name goes at once, but not the whole cluster one by one",[x[1].get("group",False) for x in z[2]]==[False]*5+[True]*2,z); K.alone.clear()
    z=turn(task("check",("101","102"))); T("looking needs no test group","group" not in z[2][0][1],z); started.clear(); e=D.answer({"op":"start","user":"link!anna","spec":{"act":"run","pick":["101","102"]}}); T("the executing part: several by name only as a group",e["code"]==403 and not started,e)
    # the hours of this cluster
    hm=lambda m: time.strftime("%H:%M",time.localtime(time.time()+m*60)); inside,past=f"{hm(-5)}-{hm(60)}",f"{hm(60)}-{hm(120)}"; at=lambda h,*t: (setattr(M,"link_conf",lambda: {**was_conf(),"hours":h}),turn(*t),setattr(M,"link_conf",was_conf))[1]; was_conf=M.link_conf
    z=at(past,task(),task("check")); T("outside the hours of this cluster: no update from there, looking may",z[1]==[False,True] and [x[1]["act"] for x in z[2]]==["check"] and past[:5] in z[0][0],z)
    z=at(inside,task(m=None),task("check")); T("inside them: with the end, after which nothing new begins",[x[1].get("until") for x in z[2]]==[inside[6:],None],z)
    def door(h,**x): link("update",hours=h); return D.answer({"op":"start","user":"link!anna","spec":{"act":"run","pick":["101"],"os":[],**x}})["code"]
    z=[door(past,until=past[6:]),door(inside),door(inside,until="23:59" if inside[6:]!="23:59" else "23:58"),door("",until="05:00"),door("22:00")]; started.clear(); T("the executing part holds the hours too, and hours that are not right are no link",z==[403]*5,z)
    z=[door(inside,until=inside[6:]),door("")]; T("and inside them it goes",z==[200,200],z); started.clear()
    link("update"); z=[err(M.link_change,{"do":"hours","hours":h},"root@pam") for h in("22:00","25:00-06:00","22:00-22:00","22-6","")]; T("hours that cannot be are refused",all(x and "22:00-06:00" in x for x in z[:4]) and z[4] is None,z)
    M.link_change({"do":"hours","hours":"22:00 - 06:00"},"root@pam"); T("hours are kept, and shown",M.link_view()["hours"]=="22:00-06:00"); M.link_change({"do":"hours","hours":"off"},"root@pam"); T("off: always again",M.link_view()["hours"]=="")
    z=turn(*[task("check") for _ in range(20)]); n=log().count("\n")
    with contextlib.redirect_stdout(io.StringIO()): [K.work([task("check") for _ in range(20)]) for _ in range(9)]
    T("sixty tasks in an hour, and the log stays readable",len(started)==60 and [x["ok"] for x in K.mem["done"]].count(True)==60 and "te veel opdrachten" in K.mem["done"][-1]["text"] and log().count("\n")-n<=40+M.LINK_LINES,(len(started),log().count("\n")-n,K.mem["done"][-1]))
    started.clear(); K.mem["done"]=[]; M.ClusterLock.owner,own=staticmethod(lambda: {"run":"20260101-000000"}),M.ClusterLock.owner; K.work([task("stop",None)]); M.ClusterLock.owner=own; T("stopping is possible after that too","te veel opdrachten" not in K.mem["done"][0]["text"],K.mem["done"])
    doer=M.Doer(); ends=[]; doer.launch=lambda *a,**k: (ends.append(k["ends"]),"x")[1]; doer.state=lambda n: (False,"klaar"); a=time.time()
    for spec in({"until":hm(2)},{}): err(doer.begin,M.clean_spec({"act":"run","pick":["101"],**spec},M.inventory()[1]),"root@pam",M.inventory()[1])
    T("the end is fixed when it is asked for: a start that takes long never makes it tomorrow's",ends[0] and a<ends[0]<=a+121 and ends[1] is None,ends)
    link("update"); no=[("start",{"spec":x}) for x in({"act":"reboot","pick":["101"]},{"act":"remove","pick":["101"]},{"act":"repair","pick":["101"]},{"act":"run","pick":["host:pve1"]},{"act":"run","os":["host"]},{"act":"run","pick":["101"],"flags":["--snapshot"]},{"act":"run","pick":["101"],"rest":True},{"act":"run","pick":["105"]},{"act":"run","pick":["999"]},"x",None)]+[("stop",{"run":"x","force":True})]+[(op,{}) for op in M.NEEDS if op not in("start","stop")]
    started.clear(); z={op+str(q)[:60]:D.answer({**q,"op":op,"user":"link!anna"})["code"] for op,q in no}; T("the executing part: nothing else, whatever is asked",all(x in(403,409,400) for x in z.values()) and not started and len(no)>30,z)
    turn(*[task("onzin") for _ in range(3)]); K.mem["seen"]=dict.fromkeys(map(str,range(1500)),{}); K.work([task("onzin")]); T("remembers the last thousand",len(K.mem["seen"])==1000)
    wa=M.write_atomic
    def vol(*a): raise OSError(28,"No space left")
    M.write_atomic=vol; z=turn(task()); M.write_atomic=wa; T("cannot be remembered: then it does not happen",z[1]==[False] and not z[2],z)
    M.calm_config=(lambda o: lambda: {**o(),"pause":"2000-01-01..2099-01-01"})(cc:=M.calm_config); z=turn(task(),task("check")); M.calm_config=cc; T("rest period: only checking",z[1]==[False,True] and len(z[2])==1 and "gepauzeerd" in z[0][0],z)
    # the monthly round
    kick=[]; M.round_kick=lambda: kick.append(1); toml=c.d+"/pve/nightshift.toml"; had=open(toml).read() if os.path.exists(toml) else ""; rep=lambda: (M.link_round(M.calm_config(),time.time()),M.link_paused(M.calm_config())); T("a round that is off is no round",rep()==((None,None),None),rep())
    open(toml,"w").write(had+"\n[round]\non = true\napprove = true\n"); mon=M.Round().current(M.round_state())["month"]; good={"state":"none","ok":0,"failed":0}; a=rep()[0]; T("the round in the report",a[0]["month"]==mon and (a[0]["state"],a[0]["asks"],a[0]["test"],a[1])==("wait",False,good,None) and type(a[0]["begin"]) is int,a)
    M.round_state(lambda z: z.update(month=mon,waves={"test":{"state":"ok","done":["101"],"bad":[]}})); good={"state":"ok","ok":1,"failed":0}; yes=lambda **k: {"id":tid(),"do":"approve","month":mon,"test":good,"until":int(time.time())+600,"by":"Jan Jansen (noted by bo)",**k}; T("it asks",rep()[0][0]["asks"] and rep()[0][0]["state"]=="approve",rep())
    z=turn(yes(),may="view"); y=turn(yes(month="2020-01"),yes(test={**good,"ok":3}),yes(test=None),yes(month=5),yes(until=int(time.time())-1)); T("refused: only watching, another month, another result, nonsense, too late",z[1]==[False] and y[1]==[False]*5 and "andere maand" in y[0][0] and "intussen anders" in y[0][1] and not kick and not M.round_state()["ok"],(z,y))
    x=[D.answer({"op":"approve","user":u,"month":mon,"test":good,"by":"x"})["code"] for u in("sanne@pve","jan@pve","piet@pve")]; T("nobody on the cluster can use that way",x==[400,400,403] and not M.round_state()["ok"],x)
    one=yes(); z=turn(one); a=rep()[0]; y=turn(one); T("approved: in the next report, once, and in the log",z[1]==[True] and kick==[1] and not z[2] and a[0]["asks"] is False and (a[1]["by"],a[1]["via"])==("Jan Jansen (noted by bo)","business") and "akkoord gegeven voor patchronde" in log() and not turn(yes())[1][0],(z,a,y))
    M.round_state(lambda z: z.update(ok=False,okay=None)); M.round_act("ok",by="jan@pve"); T("no account goes along of whoever approves here",rep()[0][1]["by"]=="user" and rep()[0][1]["via"]=="cluster",rep())
    # trying on a copy first: only the switch goes over the line, and the results come back
    M.round_state(lambda z: z.update(copies="")); os.makedirs(c.d+"/etc/systemd/system",exist_ok=True); M.subprocess.run,keep=(lambda *a,**k: subprocess.CompletedProcess(a,0,"","")),subprocess.run; word=lambda on=True,**k: {"id":tid(),"do":"rehearse","on":on,"until":int(time.time())+600,"by":"bo",**k}; stands=lambda: M.load_config()["round"].get("rehearse",False)
    try:
        z=turn(word(),may="view"); y=turn(word("true"),word(None),word(1),word(until=int(time.time())-1)); T("copies: refused when only watching, with nonsense, and too late",z[1]==[False] and y[1]==[False]*4 and not stands(),(z,y))
        x=[D.answer({"op":"rehearsals","user":u,"on":True})["code"] for u in("sanne@pve","jan@pve","piet@pve")]; T("copies: nobody on the cluster can use that way",x==[400,400,403] and not stands(),x)
        M.versions_there=lambda: {"pve2":"5.41.0"}; z=turn(word()); M.versions_there=lambda: {"pve2":""}; y=turn(word()); M.versions_there=lambda: {"pve3":None}
        T("copies: a node that is behind or does not answer: refused, and the other side hears which",z[1]==y[1]==[False] and "pve2" in z[0][0] and "5.41.0" in z[0][0] and "pve2" in y[0][0] and not stands(),(z,y))
        was=open(toml).read(); z=turn(word(times="03:00",rehearse_from="03:00",machines=None)); now_=open(toml).read(); T("copies: on, in the log, and no other setting changes",z[1]==[True] and "aangezet, vanaf patchronde" in z[0][0] and stands() and now_.replace("rehearse = true\n","").strip()==was.strip() and "link!bo" in log() and "aangezet, vanaf" in log(),(z,was,now_))
        M.Round.current,cur=(lambda q,st,now=None: {"month":mon,"test":time.time()-9,"begin":time.time()+99,"end":time.time()+999,"test_end":time.time()+99}),M.Round.current; M.round_state(lambda z: z.update(copies="")); rows=M.machines(M.Runs().all())[2]; first=next(r for r in rows if r["key"]=="101")
        M.keep_rehearsal(lambda d: d.update({"101":{"at":time.time()-60.5,"s":"bad","why":"service nginx, vraag jan@pve","name":"web01","run":"r","notes":["n"]*9,"done":[["curl","1","2"]]*3},"990001":{"at":1,"s":"good","run":"r"}}))
        r=M.link_report(M.Runs().all(),"update")["rehearsals"]; by={x["id"]:x for x in r["machines"]}; T("copies: the results, without accounts, and no copy",r["on"] and r["from"]==mon and "990001" not in by and (by["101"]["state"],by["101"]["waits"],by["101"]["last"]["result"],by["101"]["last"]["updates"],len(by["101"]["last"]["notes"]))==("bad",True,"bad",3,5) and by["101"]["last"]["text"]=="Service nginx, vraag user" and type(by["101"]["last"]["at"]) is int and by["102"]["last"] is None and by["102"]["waits"] and "105" not in by,r)
        z=turn(word(False)); r=M.link_report(M.Runs().all(),"update")["rehearsals"]; T("copies: off again, and what was tried stays to be seen",z[1]==[True] and not stands() and not r["on"] and r["from"]=="" and [x["id"] for x in r["machines"]]==["101"] and not r["machines"][0]["waits"],(z,r))
        M.Round.current=cur; turn(word()); a=stands(); link("update"); M.link_leave,lv=(lambda conf: True),M.link_leave; z=M.link_change({"do":"off"},"root@pam"); M.link_leave=lv; T("copies: off when the cluster is disconnected, and the round stays on",a and not stands() and M.load_config()["round"]["on"] and z[1].endswith("eerst op een kopie proberen uitgezet"),z)
        turn(word()); a=stands(); M.home_node,hn=(lambda claim=False: None),M.home_node; link("update"); K.conf,K.due=M.link_conf(),0; K.mem=M.link_memory(K.conf); K.turn=lambda: (_ for _ in ()).throw(M.LinkGone()); K.step(); del K.turn; M.home_node=hn; T("copies: off when it was disconnected over there",a and not stands() and K.mem["gone"] and "daar losgekoppeld" in log(),log()[-300:])
        turn(word()); open(toml,"a").write("x = = 1\n"); link("update"); z=M.link_copies_off(); T("copies: settings that cannot be read do not stop the leaving","staat nog aan" in z,z)
    finally: M.subprocess.run=keep; M.REHEARSED.unlink(missing_ok=True); open(toml,"w").write(had)
    d1=time.strftime("%Y-%m-%d"); open(toml,"w").write(f'pause = "{d1}..{d1} druk, vraag jan@pve"\n'+had); r=M.link_report(M.Runs().all(),"view"); T("paused: the day it goes on again, and the reason without accounts",r["paused"]=={"until":M.day_after(d1,1),"why":"druk, vraag user"} and r["round"] is None,r["paused"]); open(toml,"w").write(had); M.round_state(lambda z: z.update(month="",waves={},ok=False,okay=None))
    # stopping
    z=turn(task("stop",None)); T("nothing to stop",z[1]==[False] and "geen run" in z[0][0]); r=M.Runs().all()[0]; real=json.load(open(f"{c.d}/log/{r['run']}/state.json")); now_=[r["run"]]; M.ClusterLock.owner=staticmethod(lambda: {"run":now_[0]})
    def loopt(mode="check",keys=("101","102")):
        d=f"{c.d}/log/20990101-000000"; os.makedirs(d,exist_ok=True); json.dump({**real,"mode":mode,"jobs":[j for j in real["jobs"] if j["key"] in keys]},open(d+"/state.json","w")); now_[0]="20990101-000000"; r["run"]=now_[0]
    z=turn(task("stop",None)); T("stop: not a run with hosts in it",z[1]==[False] and not z[2] and "op het cluster zelf" in z[0][0],z); bad=[]
    for m,k in(("run",("101","host:pve1")),("upgrade",("101",)),("remove",("101",)),("reboot",("101",)),("repair",("101",)),("agent",("101",)),("run",())): loopt(m,k); started.clear(); bad+=[D.answer({"op":"stop","user":"link!anna","run":now_[0]})["code"],turn(task("stop",None))[1:]]
    loopt(); z=[D.answer({"op":"stop","user":"link!anna","run":x})["code"] for x in("20200101-000000","../x","x",None,5)]; T("stop: not an upgrade or removing either, and the executing part says so itself",all(x in(403,([False],[])) for x in bad+z),(bad,z))
    z=turn(task("stop",None)); T("stop",z[1]==[True] and z[2]==[("link!anna","stop",r["run"])],z); z=turn(task("stop",("101",))); T("stop for some machines does not stop the others",z[1]==[False] and not z[2] and "andere machines" in z[0][0],z)
    # the state that goes along
    os.unlink(CF); O.got.clear(); O.known[con["id"]]=con["token"]; link(); L=M.Link(); made=[]; lr=M.link_report; M.link_report=lambda *a:(made.append(1),lr(*a))[1]; quiet=lambda f=None:contextlib.redirect_stdout(f or io.StringIO())
    def step(x=None):
        x=x or L; x.due=0
        with quiet(): x.step()
        return x.due-time.monotonic()
    step(); R=O.report; T("first a beat, then the state",[p for p,_,_ in O.got]==["/1/beat","/1/report"] and {**O.got[0][1],"time":0}=={"v":1,"sum":"","done":[],"may":"view","running":None,"time":0,"through":False} and abs(O.got[0][1]["time"]-time.time())<60,O.got[0])
    T("the state as agreed",set(R)=={"v","cluster","version","language","may","nodes","machines","runs","next","missed","planned","flaws","round","approved","paused","rehearsals"} and R["rehearsals"]=={"on":False,"from":"","nights":[],"busy":"","machines":[]} and R["round"] is R["approved"] is R["paused"] is None and R["planned"]==[] and R["flaws"]=={} and R["cluster"]=="testcluster" and R["version"]==M.VERSION and R["language"]=="nl" and {n["name"] for n in R["nodes"]}=={"pve1","pve2","pve3"} and {m["id"] for m in R["machines"]}>={"101","102","105"} and R["runs"][0]["type"]=="check" and R["next"] is None and R["missed"] is False,R)
    keep={"id","name","node","type","os","system","state","updates","security_updates","attacked_updates","docker_updates","restart_needed","held","gateway","text","reason","checked","backup","snapshot","tags","busy","notes"}; T("machines as in the API",all(set(m)==keep and isinstance(m["notes"],list) and len(m["notes"])<=5 for m in R["machines"]),R["machines"][0])
    w=step(); T("nothing changed: only a beat, and the state is not made again",O.n()==2 and O.n("/1/report")==1 and len(made)==1 and O.got[-1][1]["sum"]==O.sum and 9<w<=10,(w,made)); O.send=True; step(); O.send=False; T("sends it again when asked",O.n("/1/report")==2 and len(made)==1)
    link("update"); step(); T("something changed: the state goes along again",O.report["may"]=="update" and len(made)==2); O.every=100000; w=step(); O.every=-5; v=step(); O.every=10; T("how often stays between limits",299<w<=300 and 9<v<=10,(w,v))
    big=M.link_report; M.link_report=lambda *a:{**lr(*a),"language":"é\ud800"*9000}; L.made=-1e9; step(); T("a large state goes packed, also with odd characters",O.zipped and O.size<9000 and O.report["language"][:2]=="é?"); M.link_report=big; L.made=-1e9; step()
    r=json.loads(json.dumps(M.Runs().all()[0])); r.update(by="jan@pve",stop="gestopt door jan@pve",light=False); txt=json.dumps(M.link_clean(M.link_run(r),re.compile("jan@pve"))); T("no accounts go along",'"by": "user"' in txt and "jan@" not in txt and M.link_clean({"a":["https://u:geheim@repo.x/y"]},re.compile("jan@pve"))=={"a":["https://repo.x/y"]},txt)
    T("own commands stay here",M.link_notes({"notes":[["Eigen opdracht gaf een fout","/root/x.sh geheim",0],["a","b",0]]+[["c","",0]]*9})==["Eigen opdracht gaf een fout","a: b","c","c","c"])
    # what happened in a run, for a report of the other side
    link(); L=M.Link(); step(); rid=R["runs"][0]["id"]; told=lambda: [d for p,d,_ in O.got if p=="/1/run"]; ask=lambda x: (O.got.clear(),O.runs.update(runs=x),step(),O.runs.clear(),told())[-1]
    n=log().count("\n"); step(); T("details: an answer without the question changes nothing",not told() and log().count("\n")==n)
    J=json.load(open(f"{c.d}/log/{rid}/state.json")); J["jobs"][0]["msg"]="gezien door root@pam"; json.dump(J,open(f"{c.d}/log/{rid}/state.json","w")); z=ask([rid]); D_=z[0]
    T("details: each run once, also when only viewing",len(z)==1 and D_["id"]==rid and D_["found"] is True and {m["name"] for m in D_["machines"]}>={"web01","web02"} and set(D_["machines"][0])=={"id","name","type","result","text","started","ended","updated","security","more"} and type(D_["machines"][0]["started"]) is int and D_["machines"][0]["text"]=="gezien door user" and "root@pam" not in json.dumps(D_),z)
    n=log().count("\n"); os.makedirs(c.d+"/log/20200101-000000",exist_ok=True); fresh(L.gate); z=ask([rid,"20200101-000000","../../etc","x",None,5,"20200101-000000\n"]); os.rmdir(c.d+"/log/20200101-000000"); T("details: again, strange, or not in the report: nothing goes, and it is in the log",z==[] and log().count("\n")==n+1,(z,log()[-600:]))
    z=ask(["20200101-000000"]); T("details: a run that is no longer there",z==[{"id":"20200101-000000","found":False,"machines":[]}],z)
    z=[ask(x) for x in("x",5,{},True,[[]],["y"]*50)]; O.tasks=[a:=task("check",("101",))]; ask("x"); T("details: another kind of question stops nothing",z==[[]]*6 and L.tries==0 and [d["id"] for d in L.mem["done"]]==[a["id"]],(z,L.mem["why"])); O.tasks=[]; step()
    L.mem["given"]={}; ld=M.link_details; M.link_details=lambda r: None; z=ask([rid]); M.link_details=lambda r: 1/0; fresh(L.gate); z+=ask([rid]); M.link_details=ld; T("details: still running, or an error of our own: later",z==[] and not L.mem["given"] and L.tries==0 and "ZeroDivisionError" in log(),z)
    O.odd=lambda q:(503,{}) if q.path=="/1/run" else None; z=ask([rid,"20200101-000000"]); O.odd=lambda q:(413,{}) if q.path=="/1/run" else None; y=ask([rid,"20200101-000001"]); O.odd=None; T("details: one is refused there: the next one still goes, but not when it is too busy",(len(z),len(y))==(1,2),(z,y)); z=z[:1]; L.keep(True); L=M.Link(); y=ask([rid]); T("details: did not arrive: again when asked",len(z)==len(y)==1 and rid in L.mem["given"],(z,y))
    L.keep(True); L=M.Link(); T("details: remembered after a restart",ask([rid])==[]); L.mem["given"]={}; M.link_details=lambda r: {"id":r,"found":True,"machines":[{"security":[["nginx",None,["CVE-2026-0001"]]]}]}; M.ATTACKED.write_text('{"lists":{"debian:trixie":{"since":{"CVE-2026-0001":"2026-11-17","CVE-2026-0002":"2026-11-18"}}}}'); ask([rid]); M.link_details=ld; step(); M.ATTACKED.unlink()
    T("the day of the flaws that were named goes along in the report",O.report["flaws"]=={"CVE-2026-0001":"2026-11-17"},O.report["flaws"]); O.got.clear()
    # schedules
    P=lambda **k: {"id":0,"on":True,"argv":["run","all"],"time":"04:00","days":[0,1,2,3,4,5,6],"dates":[],"nth":[],"after":0,**k}; at=lambda d: time.mktime(time.strptime(d,"%Y-%m-%d %H:%M")); say=lambda p,now,way=1,rest="": time.strftime("%Y-%m-%d %H:%M",time.localtime(next(M.plan_moments(p,at(now),way,rest),0)))
    z=[say(P(),"2026-05-10 03:00"),say(P(),"2026-05-10 05:00"),say(P(days=[0]),"2026-05-12 05:00"),say(P(dates=[1,-1]),"2026-02-02 05:00"),say(P(days=[1],nth=[2]),"2026-05-13 05:00"),say(P(days=[4],nth=[-1]),"2026-05-01 05:00"),say(P(),"2026-05-10 05:00",-1),say(P(),"2026-05-10 05:00",1,"2026-05-01..2026-05-20"),say(P(argv=["check","all"]),"2026-05-10 05:00",1,"2026-05-01..2026-05-20")]
    T("when a schedule runs",z==["2026-05-10 04:00","2026-05-11 04:00","2026-05-18 04:00","2026-02-28 04:00","2026-06-09 04:00","2026-05-29 04:00","2026-05-10 04:00","2026-05-21 04:00","2026-05-11 04:00"],z)
    z=[say(P(days=[1],nth=[2],after=3),"2026-05-13 05:00"),say(P(days=[1],nth=[2],after=20),"2026-05-13 05:00"),say(P(),"2026-05-10 05:00",1,"2026-05-01..2026-05-12;2026-05-13..2026-05-14 x")]; T("some days after a weekday, several periods, and one without an end",z==["2026-05-15 04:00","2026-06-01 04:00","2026-05-15 04:00"] and not [*M.plan_moments(P(),at("2026-05-10 05:00"),1,"2026-05-01..")],z)
    nu=at("2026-05-10 03:00"); rn=M.round_now; rd=type("R",(),{"times":lambda q,m,st:{"month":m,"begin":at(m+"-13 22:00")}})(); M.round_now=lambda cfg:(rd,{"skip":skip},rd.times("2026-05",0),{},state_); skip,state_=[],"wait"
    sp_={"act":"run","os":["linux"],"nodes":[],"pick":[]}; pl=lambda p,**k: M.planned_runs({"pause":"",**k},p,[],nu); z=pl([P(days=[0],spec=sp_),P(argv=["check","all"],spec=None)]); T("what is planned for the coming weeks: the schedule and the round, no checks",[(time.strftime("%m-%d %H:%M",time.localtime(x["at"])),x["name"]) for x in z]==[("05-11 04:00","Bijwerken: Linux"),("05-13 22:00","Patchronde mei"),("05-18 04:00","Bijwerken: Linux"),("05-25 04:00","Bijwerken: Linux"),("06-01 04:00","Bijwerken: Linux"),("06-08 04:00","Bijwerken: Linux"),("06-13 22:00","Patchronde juni")],z)
    skip=["2026-06"]; a=[x["name"] for x in pl([])]; state_="off"; b=pl([]); d=pl([P(spec=None)]); e=pl([P(spec=None)],pause="2026-05-01..2026-05-31"); M.round_now=rn; T("planned: a round that is skipped or off is not there, at most twenty, none in the rest period",a==["Patchronde mei"] and b==[] and len(d)==20 and d[0]["name"]=="Bijwerken" and e[0]["at"]==int(at("2026-06-01 04:00")),(a,b,d,e[:1]))
    units=c.d+"/etc/systemd/system"; os.makedirs(units,exist_ok=True); tf=units+"/nightshift.timer"; open(tf,"w").write("[Timer]\n"); now=time.time(); hhmm=lambda t: time.strftime("%H:%M",time.localtime(t)); late=[P(time=hhmm(now-7200))]; cfg={"pause":""}; shown=[""]
    class Sub:
        def __getattr__(q,k): return getattr(subprocess,k)
        def run(q,a,**k): asked.append(a); return subprocess.CompletedProcess(a,0,logd[0] if a[0]=="journalctl" else shown[0],"")
    logd=[""]; asked=[]; up_=[9e6]
    class Up:
        def __getattr__(q,k): return getattr(time,k)
        def monotonic(q): return up_[0]
    M.time=Up(); M.subprocess=Sub(); z=[M.missed_run(cfg,late,[],now)]; os.utime(tf,(now-9e5,now-9e5)); z+=[M.missed_run(cfg,late,[],now),M.missed_run(cfg,[P(time=hhmm(now-600),days=[time.localtime(now-600).tm_wday])],[],now),M.missed_run(cfg,late,[{"start":now-7100,"by":"planning","mode":"run"}],now),M.missed_run(cfg,late,[{"start":now-7100,"by":"jan@pve","mode":"run"}],now),M.missed_run({"pause":"2000-01-01..2099-01-01"},late,[],now)]
    shown[0]="ActiveState=activating\nResult=success\n"; z.append(M.missed_run(cfg,late,[],now)); ago=lambda up,start,log: (up_.__setitem__(0,up),shown.__setitem__(0,f"ActiveState=inactive\nResult=success\nExecMainStartTimestampMonotonic={int(start*1e6)}\n"),logd.__setitem__(0,log),M.missed_run(cfg,late,[],now))[-1]
    y=[ago(9e6,0,"x"),ago(9e6,9e6-7190,""),ago(9e6,9e6-99999,""),ago(600,0,""),ago(600,0,"Started.\n"),ago(600,300,"")]; M.time=time; M.subprocess=subprocess; a=next((a for a in asked if a[0]=="journalctl"),[])
    T("never started since the node came up: missed, unless the journal knows better",y==[True,False,True,True,False,False] and "nightshift.service" in a and f"@{int(now-600)}" in a,(y,a)); T("a schedule that did not run",z==[False,True,False,False,True,False,False],z)
    # one odd thing does not stop the rest
    link("update"); L=M.Link(); ct=M.clean_spec; T1,T2=task("check",("101",)),task(until=10**400); O.tasks=[T2,task(until=int("9"*3000)),T1]; n=O.n("/1/report"); O.sum=""; step(L); step(L); T("a number of a thousand digits: that one refused, the next one started, and the state goes out",[d["ok"] for d in O.more[-3:]]==[False,False,True] and started[-1][0]=="link!anna" and O.n("/1/report")>n,O.more[-3:])
    ca=L.carry
    def stuk(t,user): return ca(t,user) if t["by"]!="kapot" else 1//0
    L.carry=stuk; O.tasks=[a:=task("check",by="kapot"),b:=task("check",("102",))]; step(L); step(L); T("an error of our own in one task: said, and the next one goes on",[d["ok"] for d in O.more[-2:]]==[False,True] and "ZeroDivisionError" in log(),O.more[-2:]); del L.carry
    O.every=10**400; w=step(L); T("how often as a number of a thousand digits",299<w<=300,w); O.every=10; O.odd=lambda q:(200,b'{"send":false,"tasks":[],"every":'+b"9"*9000+b"}"); w=step(L); T("more digits than Python wants to read: no answer, an old Python reads them",L.tries==1 and "geen goed antwoord" in L.mem["why"] or not hasattr(sys,"get_int_max_str_digits") and 299<w<=300,(w,L.mem["why"])); O.odd=None; step(L)
    # the log
    mono=[1000.0]
    class Clock:
        def __getattr__(q,k): return getattr(time,k)
        def monotonic(q): return mono[0]
    M.time=Clock(); n=log().count("\n"); K=M.Link(); link("update"); K.conf=M.link_conf(); K.mem=M.link_memory(K.conf)
    def flood(k):
        with quiet():
            for _ in range(k): K.work([task("onzin")]); K.mem["done"]=[]
        return log().count("\n")
    a=flood(200)-n; mono[0]+=61; b=flood(200)-n-a; mono[0]+=61; d=flood(50)-n-a-b; mono[0]+=61; e=flood(1)-n-a-b-d; T("two hundred refusals: a few lines, then only counted, and slower when it goes on","nog 195 keer iets geweigerd" in log() and (a,b,d,e)==(5,6,0,6-4),(a,b,d,e))
    n=log().count("\n"); K.gate.more=9; K.gate.lines=99; K.gate.begin=mono[0]
    with quiet(): K.work([a:=task("check",("101",))])
    T("a task that is carried out is always in the log",log().count("\n")==n+1 and log().splitlines()[-1].count("gestart")==1); M.time=time
    # the queue
    Q=M.Doer(); Q.save_queue=lambda d: qd.update(d); qd={"items":[],"paused":""}; rq=M.read_queue; M.read_queue=lambda: qd; inv=M.inventory()[1]; sp=lambda *p,act="check": {**M.clean_spec({"act":act,"pick":list(p),"os":[]},inv)}
    z=[err(Q.join,sp(*p),u,inv) for p,u in((("101","102"),"link!a"),(("102","101"),"link!b"),(("101",),"link!b"),(("102",),"link!c"),(("105",),"link!c"),(("105",),"jan@pve"))]; T("the queue: another order is the same task, at most three places, and people still have room",[bool(x) for x in z]==[False,True,False,False,True,False] and "staat al" in z[1] and "al 3" in z[4] and len(qd["items"])==4,z); M.read_queue=rq
    # another node takes over
    nf=c.d+"/pve/nightshift.node"; NF=c.d+"/pve/priv/nightshift-link.node"
    def over(last,since=9999,ends=600):
        open(NF,"w").write(last) if last else [os.unlink(x) for x in(NF,) if os.path.exists(x)]
        for x in(c.d+"/log/koppeling.json",):
            if os.path.exists(x): os.unlink(x)
        link("update",since=int(time.time())-since); X=M.Link(); started.clear(); O.tasks=[task("check",("101",),until=int(time.time())+ends)]; step(X); O.tasks=[]; return len(started),X
    a,X=over("pve2 "+con["id"]); txt=X.mem["done"][0]["text"]; O.tasks=[task("check",("101",),until=int(time.time())+899)]; step(X); b=len(started); X.mem["from"]-=901; O.tasks=[task("check",("101",))]; step(X); T("this node takes over: a task the other may have done already is refused, a later one not",a==b==0 and "overgenomen" in txt and len(started)==1 and open(NF).read()=="pve1 "+con["id"]+"\n",(a,b,txt,len(started)))
    Y=M.Link(); X.mem["from"]=int(time.time()); X.keep(True); O.tasks=[task("check",("101",))]; started.clear(); step(Y); T("that stays so after a restart",not started and Y.mem["from"]); O.tasks=[]
    T("just connected, or always the one that called: no waiting",over("",since=5)[0]==1 and over("pve1 "+con["id"])[0]==1 and over("pve2 c_"+"f"*16,since=5)[0]==1 and over("")[0]==0); started.clear()
    link(); L=M.Link(); step(L); dc=c.d+"/pve/datacenter.cfg"
    # another address
    adr={"192.0.2.20":"https://192.0.2.20:8443"," 192.0.2.20:9000 ":"https://192.0.2.20:9000","2001:db8::20":"https://[2001:db8::20]:8443","[2001:db8::20]":"https://[2001:db8::20]:8443","[2001:db8::20]:443":"https://[2001:db8::20]:443","over.example":"https://over.example:8443","https://over.example:1/":"https://over.example:1"}
    z=[(k,M.link_address(k)) for k in adr if M.link_address(k)!=adr[k]]+[x for x in("","10.1","1.2.3.4.5","300.1.1.1","http://192.0.2.20","a b","x/y","a@b","192.0.2.20:99999","192.0.2.20:0","x\r\ny",None,5) if "adres klopt niet" not in str(err(M.link_address,x))]; T("an address as people type it",not z,z)
    P2=O.open(); P6=O.open(True); W=Over("two"); W.known[con["id"]]=con["token"]; url=lambda: json.load(open(CF))["url"]; go=lambda a: err(M.link_change,{"do":"address","address":a},"root@pam"); was=open(CF).read(); st=open(c.d+"/log/koppeling.json").read()
    O.tasks=[task("check")]; e=go(f"127.0.0.1:{P2}"); T("another address of the same server: saved, all the rest stays, and no task is carried out from that",e is None and url()==f"https://127.0.0.1:{P2}" and {**json.loads(was),"url":url(),"through":False,"hours":""}==json.load(open(CF)) and os.stat(CF).st_mode&0o777==0o600 and not started and open(c.d+"/log/koppeling.json").read()==st and O.got[-1][1]["done"]==[],e); O.tasks=[]
    n=O.n(); step(L); T("from then on it calls there",O.n()==n+1 and L.conf["url"]==url() and L.mem["at"]); e=go(f"[::1]:{P6}"); T("over IPv6",e is None and url()==f"https://[::1]:{P6}",e); was=open(CF).read()
    e=go(f"127.0.0.1:{W.port}"); time.sleep(.3); T("another server: the old address stays, and the token was never sent",e and "oude adres blijft" in e and "ander" in e and not any(W.raw) and not W.got and open(CF).read()==was,(e,W.raw))
    z=[]
    for x in((500,{}),(200,{"send":1}),(302,good),(200,b"x")): O.odd=lambda q:x; z.append(go(f"127.0.0.1:{P2}"))
    O.odd=None; O.known.clear(); z.append(go(f"127.0.0.1:{P2}")); O.known[con["id"]]=con["token"]; sk=socket.socket(); sk.bind(("127.0.0.1",0)); z.append(go(f"127.0.0.1:{sk.getsockname()[1]}")); sk.close(); T("no good answer there: the old address stays, with the reason",all(x and "oude adres blijft" in x for x in z) and "niet bekend" in z[4] and open(CF).read()==was,z); T("the same address again",go(f"[::1]:{P6}")=="Usage: dit is al het adres")
    e=err(M.link_change,{"do":"address","address":"x"},"root@pam"); link(print=""); was=open(CF).read(); g=go(f"127.0.0.1:{P2}"); T("without a fingerprint the ordinary check holds here too",g and "vertrouwd" in g and open(CF).read()==was,g); O.known.setdefault(con["id"],con["token"]); link()
    # the way out is a setting that all nodes share: the same lock, and only when every node knows it
    vt,ke=M.versions_there,M.known_everywhere; on=lambda v=True: err(M.link_change,{"do":"through","on":v},"root@pam"); has=lambda: json.load(open(CF)).get("through",False); z=[]
    for v in("5.42.0",""): M.versions_there=lambda: {"pve2":v}; z.append(on())
    M.versions_there=lambda: {"pve3":None,"pve2":M.VERSION}; T("the way out: not while a node is behind or does not answer",all(x and x.startswith("NotNow") and "pve2" in x for x in z) and not has(),z)
    e=on(); a=has(); M.versions_there=lambda: 1/0; T("the way out: on when every node knows it, and off without asking",e is None and a and on(False) is None and not has(),e)
    M.known_everywhere=lambda w: link(may="update"); e=on(); T("the way out: what another node changed meanwhile is not written over",e and "ergens anders gewijzigd" in e and not has() and json.load(open(CF))["may"]=="update",e); M.versions_there,M.known_everywhere=vt,ke
    mem=M.members; M.members=lambda: type("C",(),{"quorate":False}); n=O.n(); z=[err(M.link_change,x,"root@pam") for x in({"do":"off"},{"do":"may","update":True},{"do":"through","on":True},{"do":"on","code":"x"})]; M.members=mem; T("without quorum: nothing changes, and nobody over there hears of it",all(x and "quorum" in x for x in z) and O.n()==n and os.path.exists(CF),z); link()
    # names
    names=[]; keep_={k:getattr(socket,k) for k in("getaddrinfo","gethostbyname","gethostbyname_ex","gethostbyaddr","getnameinfo","getfqdn")}
    for k,f in keep_.items(): setattr(socket,k,(lambda k,f: lambda *a,**q:(names.append((k,a[0] if a else "")),f(*a,**q))[1])(k,f))
    os.unlink(CF); code_=O.code(); e=[err(M.link_change,{"do":"on","code":code_},"root@pam")]; X=M.Link(); step(X); e+=[go(f"[::1]:{P6}"),go(f"127.0.0.1:{P2}")]; step(X); old=open(dc).read() if os.path.exists(dc) else ""; open(dc,"w").write(f"http_proxy: http://127.0.0.1:{px.server_address[1]}\n"); Proxy.asked.clear(); step(X); far={**json.load(open(CF)),"url":"https://9.9.9.9:8443"}; z=[err(M.link_beat,x,"/1/beat",{"sum":"","done":[]}) for x in(far,{**far,"url":"https://[2620:fe::fe]:8443"})]; open(dc,"w").write(old)
    for k,f in keep_.items(): setattr(socket,k,f)
    T("with an IP address there is never a question for a name, not in the choice of the proxy either",e==[None]*3 and z==[None,None] and names and all(k=="getaddrinfo" and str(a) in("127.0.0.1","::1") for k,a in names),(e,z,names)); T("IPv6 through a proxy",[x.split(" ")[1] for x in Proxy.asked]==["9.9.9.9:8443","[2620:fe::fe]:8443"],Proxy.asked); os.unlink(CF); link(); O.known[con["id"]]=con["token"]; L=M.Link(); step()
    # losing contact
    O.odd=lambda q:(500,{}); L.mem["done"]=[{"id":"t_"+"9"*16,"ok":True,"text":"x"}]; w=[step() for _ in range(9)]; T("no contact: waits longer every time, at most five minutes",15<=w[0]+.1 and w[0]<=30 and all(x<=300 for x in w) and w[8]>=149 and len({round(x) for x in w[5:]})>1,w)
    M.LINK_QUIET=-1; L.mem["at"]=time.time()-9999; L.keep(True); link("update",since=int(time.time()-99999)); v=M.link_view(); T("no contact shows",v["sign"]=="quiet" and "500" in v["why"] and v["at"],v); M.LINK_QUIET=900
    L.mem["at"]=time.time()+4e6; L.keep(True); link("update",since=int(time.time()-99999)); v=M.link_view(); T("no contact shows too when the last time was with a clock that ran ahead",v["sign"]=="quiet",v); L.mem["at"]=time.time()-9999; L.keep(True)
    O.odd=None; n=len(O.more); w=step(); T("back again: the usual pace, and the answer to the task still arrives, once",9<w<=10 and O.more[n:]==[{"id":"t_"+"9"*16,"ok":True,"text":"x"}] and M.link_view()["sign"]=="" and not M.link_view()["why"],w); step(); T("not repeated after that",len(O.more)==n+1)
    tok=O.known.pop(con["id"]); n=O.n("/1/report"); w=step(); v=M.link_view(); T("disconnected over there: says so, and asks again in an hour",3590<w<=3600 and v["sign"]=="gone" and "losgekoppeld" in v["why"] and O.n("/1/report")==n,(w,v)); w=step(); q=O.got[-1]; T("then sends nothing but the question",3590<w<=3600 and q[0]=="/1/beat" and q[1]["sum"]=="" and not q[1]["done"] and q[1]["running"] is None,q)
    O.known[con["id"]]=tok; step(); T("known again: goes on",M.link_view()["sign"]=="" and O.n("/1/report")>n)
    # two nodes
    nf=c.d+"/pve/nightshift.node"; open(nf,"w").write("pve2\n"); n=len(O.got); step(); step(M.Link()); v=M.link_view(); T("another node has the web interface: this one stays silent",len(O.got)==n); os.unlink(nf); step(); T("no node yet: this one becomes it",len(O.got)>n and open(nf).read().strip()=="pve1")
    os.unlink(CF); n=len(O.got); step(); T("not connected: nothing is sent",len(O.got)==n)
    for x in('{"url"',"[]",json.dumps({**con,"may":"alles","by":"","since":0}),json.dumps({**con,"may":"view","token":"x\r\nHost: y"})): open(CF,"w").write(x); step(); assert M.link_conf() is None and M.role_of("link!a")==0 and M.link_view()=={"on":False}
    T("a damaged file: closed",len(O.got)==n and M.link_change({"do":"off"},"root@pam")[0]=={"told":False} and not os.path.exists(CF))
    O.known.clear(); O.got.clear(); O.raw.clear()

    # --- the whole of it, with the real services
    J,R0,U,V=(inlog(*x)["session"] for x in(("jan",),("root","pam"),("sanne",),("piet",))); C1=O.code()
    z=[api("linkview",U)["code"],api("linkview",V)["code"],api("linkview")["code"],api("linkset",J,do="on",code=C1)["code"],api("linkset",J,do="look",code=C1)["code"],api("linkset",U,do="on",code=C1)["code"],api("linkset",do="on",code=C1)["code"]]; T("only administrators see it, only root connects",z==[403,403,401,403,403,403,401] and api("linkview",J)=={"code":200,"on":False} and not O.got and not os.path.exists(LF),z)
    z=api("linkset",R0,do="look",code=C1); T("first shows where it goes, without calling",z=={"code":200,"url":O.url} and not O.got,z); z=api("linkset",R0,do="on",code=pack({**G,"u":O.url})); T("another certificate: not connected",z["code"]==503 and not O.got and not os.path.exists(LF),z)
    z=api("linkset",R0,do="on",code=C1); I,K0=O.last; T("connected, only watching",z["code"]==200 and O.got[0][1]=={"code":O.got[0][1]["code"],"cluster":"testcluster","version":M.VERSION,"may":"view"} and json.load(open(LF))["token"]==K0 and os.stat(LF).st_mode&0o777==0o600,z)
    z=api("linkset",R0,do="on",code=O.code()); T("not a second time",z["code"]==409 and len(O.known)==1,z); T("the state arrives by itself",tot(lambda: O.report and len(O.report["machines"])>8)); v=api("linkview",J); T("on the screen",v["on"] and v["url"]==O.url and v["may"]=="view" and v["at"] and v["by"]=="root@pam" and not v["sign"],v)
    O.tasks=[a:=task("check")]; z=tot(lambda: next((d for d in O.more if d["id"]==a["id"]),None)); T("a task while only watching is refused, and heard about over there",z and z["ok"] is False and "meekijken" in z["text"],z); T("and is in the log",any(a["id"] in x["what"] and x["bad"] for x in api("access",R0)["log"]))
    Q2=O.open(); z=[api("linkset",J,do="address",address=f"127.0.0.1:{Q2}")["code"],api("linkset",U,do="address",address=f"127.0.0.1:{Q2}")["code"],api("linkset",R0,do="address",address="10.1")["code"]]; T("another address: only root",z==[403,403,409] and api("linkview",J)["url"]==O.url,z)
    z=api("linkset",R0,do="address",address="127.0.0.1:1"); T("no answer there: says so, and stays where it was",z["code"]==503 and "oude adres blijft" in z["error"] and api("linkview",J)["url"]==O.url,z); O.tasks=[{**task(),"do":"address","address":"127.0.0.1:1"}]; tot(lambda: not O.tasks); T("the other side can never change it",not O.tasks and O.more[-1]["ok"] is False and api("linkview",J)["url"]==O.url,O.more[-1:])
    z=api("linkset",R0,do="address",address=f"127.0.0.1:{Q2}"); T("another address on the screen",z["code"]==200 and api("linkview",J)["url"]==f"https://127.0.0.1:{Q2}" and any("nieuw adres" in x["what"] for x in api("access",R0)["log"]),z)
    T("allow updates: not for another administrator",api("linkset",J,do="may",update=True)["code"]==403 and api("linkset",R0,do="may",update="ja")["code"]==409); z=api("linkset",R0,do="may",update=True); O.tasks=[a:=task("check",("101",))]
    z=tot(lambda: next((d for d in O.more if d["id"]==a["id"]),None)); run=tot(lambda: next((r for r in O.report["runs"] if r["by"]=="link!anna" and r["state"]=="finished"),None),400); T("a check through the same door as the API, and the outcome comes along",z and z["ok"] and run and run["type"]=="check",(z,O.report["runs"][:2]))
    O.tasks=[task("check",("101",),by="b1"),task("check",("102",),by="b2")]; z=tot(lambda: {r["by"] for r in O.report["runs"] if r["state"]=="finished"}>={"link!b1","link!b2"},600); T("two at once: the second waits in line and then runs too",z and sum(r["by"] in("link!b1","link!b2") for r in O.report["runs"])==2,O.report["runs"][:3])
    api("apiset",R0,do="on"); key=api("apiset",R0,do="new",name="Scanner",role=3,only=None)["secret"]; q=[req(m,"/api/v1/"+p,b,key) for m,p,b in(("GET","link",None),("GET","connect",None),("GET","settings",None),("GET","summary",None),("GET","events",None),("GET","openapi.json",None),("PATCH","settings",{"values":{"link":1}}))]; T("the API cannot see or change it",q[0][0].status==q[1][0].status==404 and not any(x in t for _,t in q for x in(K0,I)),[(r.status,t[:80]) for r,t in q]); T("nor through the old path",api("linkset",key,do="off")["code"]==401 and api("linkview",key)["code"]==401)
    O.odd=lambda q:(500,{}); T("no contact: the reason is on the screen",tot(lambda: "500" in api("linkview",J)["why"])); O.odd=None; T("and gone again",tot(lambda: not api("linkview",J)["why"],400))
    O.known.pop(I); T("disconnected over there: visible for administrators only",tot(lambda: api("overview",J).get("link")=="gone",400) and api("overview",U).get("link") is None and api("overview",V).get("link") is None)
    WD=s.d+"/pve/priv/nightshift-waiting"; os.makedirs(WD,exist_ok=True); open(WD+"/1.json","w").write("{}"); z=api("linkset",R0,do="off"); T("disconnect: since when updates wait is no longer kept",not os.path.exists(WD)); T("disconnect, also when they no longer know us",z["code"]==200 and not os.path.exists(LF) and api("linkview",J)["on"] is False,z)
    # the command
    def cli(*a,inp=None):
        p=subprocess.run([sys.executable,PU,"connect",*a],env=E,capture_output=True,text=True,timeout=60,stdin=subprocess.DEVNULL); s.out,s.rc=p.stdout+p.stderr,p.returncode; return s.out
    cli(); T("command: not connected",s.rc==0 and "Niet gekoppeld" in s.out,s.out); o=cli(O.code()); T("command: turn the web interface on first",s.rc==2 and "web on" in o,o); open(s.d+"/etc/systemd/system/nightshift-web.socket","w").close()
    n=len(O.got); C2=O.code(); o=cli(C2); T("command: nobody there to ask is no",s.rc==2 and "--yes" in o and O.url in o and "alleen meekijken" in o and len(O.got)==n and C2 not in o,o); o=cli("onzin"); T("command: nonsense",s.rc==2 and "Traceback" not in o,o); cli("--allow-updates"); T("command: nothing to change",s.rc==2)
    import pty
    def typed(answer):
        m,t=pty.openpty(); p=subprocess.Popen([sys.executable,PU,"connect",C2,"--allow-updates"],env=E,stdin=t,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); os.write(m,answer); o=p.communicate(timeout=60)[0]; os.close(m); os.close(t); return p.returncode,o
    z=typed(b"\n"); T("command: just Enter is no",z[0]==1 and "niets veranderd" in z[1] and len(O.got)==n,z); z=typed(b"j\n"); T("command: connects after a yes, and tells that the way out is off",z[0]==0 and "--through on" in z[1] and "bijwerken" in z[1] and len(O.known)==1 and C2 not in z[1] and O.last[1] not in z[1],z); K1=O.last[1]
    o=cli(); T("command: shows how it is",O.url in o and "controleren en bijwerken" in o and K1 not in o,o); cli("--view-only"); T("command: only watching again",s.rc==0 and api("linkview",J)["may"]=="view"); cli("--allow-updates","--view-only"); T("command: not both",s.rc==2); cli("--address","127.0.0.1","--view-only"); T("command: an address on its own",s.rc==2)
    o=cli("--through","on"); a=api("linkview",J); T("command: fetching updates there, and what has to be done there",s.rc==0 and "Zet het daar ook aan" in o and a["through"] and a["may"]=="view" and "Updates:" in cli(),(o,a)); cli("--through","on","--view-only"); T("command: that on its own",s.rc==2); cli("--through","misschien"); T("command: on or off",s.rc==2)
    T("the page: only root turns it off",api("linkset",J,do="through",on=False)["code"]!=200 and api("linkview",J)["through"] and api("linkset",R0,do="through",on="nee")["code"]!=200 and api("linkset",R0,do="through",on=False)["code"]==200 and not api("linkview",J)["through"] and "worden daar niet opgehaald" in cli())
    o=cli("--address",f"127.0.0.1:{Q2}"); T("command: another address",s.rc==0 and f"127.0.0.1:{Q2}" in o and f":{Q2}" in cli(),o); o=cli("--address","127.0.0.1:1"); T("command: no answer there",s.rc==1 and "oude adres blijft" in o and f":{Q2}" in cli(),o); o=cli("--address","10.1"); T("command: half an address",s.rc==2 and "192.0.2.20" in o,o)
    o=cli("off"); T("command: disconnect tells the other side",s.rc==0 and not O.known and not os.path.exists(LF) and "zelf" not in o,o); cli(O.code(),"--yes"); O.odd=lambda q:(500,{}); o=cli("off"); O.odd=None; T("command: disconnect always works here, and says when they do not know",s.rc==0 and not os.path.exists(LF) and "Haal dit cluster daar zelf ook weg" in o,o)
    cli(O.codes and next(iter(O.codes)) or "x"); z=api("linkset",R0,do="on",code=pack({"u":O.url,"f":O.finger,"c":"D"*43})); T("a code that was used: says so",z["code"]==409 and "verlopen" in z["error"],z)
    K2=O.last[1]; every="".join(open(os.path.join(p,f),errors="replace").read() for p,_,F in os.walk(s.d+"/log") for f in F)+open(s.d+"/do.err").read()+open(s.d+"/gate.err").read()+open(s.d+"/web.err").read(); T("the secret and the codes are in no log",not any(x in every for x in(K0,K1,K2,C1,C2,C2[5:40])) and K0 not in json.dumps(O.report))
    bad=open(s.d+"/do.err").read()+open(s.d+"/gate.err").read()+open(s.d+"/web.err").read(); T("no internal errors",not bad.strip(),bad)
    cli(O.code(),"--yes"); cli("--through","on"); n=O.n(); assert O.last[0] in O.known and tot(lambda: O.n()>n); os.makedirs(WD,exist_ok=True); s.pu("uninstall","--purge"); T("everything removed: the other side knows, and nothing stays behind",s.rc==0 and "niet meer via het centraal overzicht" in s.out and O.last[0] not in O.known and not os.path.exists(LF) and not os.path.exists(s.d+"/pve/priv/nightshift-link.node") and not os.path.exists(WD),(O.known,s.out))
except Exception: s.out=__import__("traceback").format_exc(); s.t("link: the test itself",False)
print(sum(res),"passed",len(res)-sum(res),"failed")
[(x.terminate(),x.wait()) for x in (gate,web,do)]; shutil.rmtree(TT,ignore_errors=True) if all(res) else print("kept:",TT); sys.exit(res.count(False)>0)
