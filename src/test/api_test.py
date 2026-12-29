# The API with the real web interface: keys, limits, tasks, carrying out only once and reporting back.
import os,glob,hashlib,hmac as HM,json,subprocess,sys; H0=os.path.dirname(os.path.abspath(__file__)); src=open(H0+"/web_test.py").read(); src=src[:src.index("\nTT=T;")]
src=src.replace("os.path.abspath(__file__)",repr(H0+"/web_test.py"),1).replace("PVU_DORUN=s.d",'PVU_POWERWAIT="0.05",PVU_HOOKTEST="1",PVU_DORUN=s.d',1); exec(compile(src,"web","exec"))
DEEL=sys.argv[1:] or ["keys","maker","look","do","limits","notify","leaks"]
T=lambda n,c,x="": (setattr(s,"out",str(x)[:1500]),s.t("api: "+n,bool(c)))
J=inlog("jan")["session"]; open(s.d+"/pve/user.cfg","w").write(CFG.replace("operate:sanne@pve","operate:piet@pve").replace("view:piet@pve,","view:")); U=inlog("piet")["session"]
def v1(method,path,key="",body=None,**hd):
    r,t=req(method,"/api/v1"+path,body,key or None,**hd); return r.status,json.loads(t)
def nieuw(name,role=3,**k):
    a=api("apiset",J,do="new",name=name,role=role,only=k.pop("only",None),**k); assert a["code"]==200,a; return a["secret"],a
def wacht(f,n=160,p=.1):
    for _ in range(n):
        x=f()
        if x: return x
        time.sleep(p)
    return x
def klaar(key,order): return wacht(lambda:(lambda z:z[1] if z[1].get("state") in("finished","failed") else None)(v1("GET","/orders/"+order,key)),300,.4) or v1("GET","/orders/"+order,key)[1]
up=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json"))["up"]
KF=s.d+"/pve/priv/nightshift-api.json"
def d_keys():
    T("is off by default",v1("GET","","nsk_"+"a"*12+"_"+"b"*43)[0]==404 and api("apiview",J)["on"] is False)
    T("only managing may see and create keys",api("apiview",U)["code"]==403 and api("apiset",U,do="on")["code"]==403 and api("apiset",U,do="new",name="x",role=1)["code"]==403 and not os.path.exists(KF)); T("nothing without a session",api("apiview")["code"]==401 and api("apiset",do="on")["code"]==401)
    K,a=nieuw("Scanner"); T("key created",K.startswith("nsk_") and len(K)==60,a); T("off is off, also with a good key",v1("GET","",K)[0]==404)
    t=open(KF).read(); T("file: only a hash, only for root",K not in t and K[17:] not in t and hashlib.sha256(K[17:].encode()).hexdigest() in t and os.stat(KF).st_mode&0o777==0o600)
    api("apiset",J,do="on"); z=v1("GET","",K); T("on: key works",z[0]==200 and z[1]["key"]=={"name":"Scanner","role":"admin","machines":"all","until":None} and z[1]["api"]==1,z)
    T("screen never shows a key or hash",all(x not in json.dumps(api("apiview",J)) for x in(K,K[17:],hashlib.sha256(K[17:].encode()).hexdigest())))
    T("wrong key, no key, session as a key",[v1("GET","",x)[0] for x in("nsk_"+"0"*12+"_"+"b"*43,"",J,K[:-1]+("A" if K[-1]!="A" else "B"))]==[401]*4); T("a key is not a session",api("overview",K)["code"]==401 and api("start",K,spec={})["code"]==401)
    for _ in range(3): v1("GET","","failed")
    z=v1("GET","","failed"); T("too many failed attempts: closed for a while",z[0]==429,z); T("a good key from the same address simply keeps working",v1("GET","",K)[0]==200)
    T("error message has a fixed form",v1("GET","/bestaatniet",K)[1]["error"]["code"]=="not_found")
    a=api("apiset",J,do="renew",id=a["id"]); T("renew: the old one stops working at once",v1("GET","",K)[0] in(401,429) and v1("GET","",a["secret"])[0]==200); K=a["secret"]
    F,f=nieuw("elders",1,**{"from":["10.9.0.0/24"]}); T("wrong address",v1("GET","",F)[0]==403); api("apiset",J,do="edit",id=f["id"],name="elders",role=1,only=None,**{"from":["127.0.0.1"]}); T("changes work at once, key stays",v1("GET","",F)[0]==200)
    d=json.load(open(KF)); d["keys"][f["id"]]["until"]=time.time()-5; json.dump(d,open(KF,"w")); T("expired",v1("GET","",F)[0]==401 and [k["over"] for k in api("apiview",J)["keys"] if k["name"]=="elders"]==[True])
    T("revoke",api("apiset",J,do="del",id=f["id"])["code"]==200 and v1("GET","",F)[0] in(401,429))
    N=lambda **k: api("apiset",J,**{"do":"new","name":"goed","role":1,"only":None,**k})["code"]
    T("nonsense refused",[N(name=x) for x in("","a b","x"*40,"../x",None,"scanner")]==[400,400,400,400,400,409] and [N(role=x) for x in(0,4,"3",True,None)]==[400]*5 and [N(only=x) for x in([],["999"],"101",["host:pve1"],["tag:A B"],[1])]==[400]*6 and [N(**{"from":x}) for x in(["x"],"10.0.0.1",[1])]==[400]*3 and [N(until=x) for x in("gisteren","2020-01-01",5)]==[400]*3)
    T("reporting back: only proper addresses",[N(hook=x) for x in("ftp://x/","http://8.8.8.8/","https://a:b@x.nl/","https://x.nl/\nHost: y","file:///etc/passwd",5)]==[400]*6)
    s.pu("api"); T("command shows keys","Scanner" in s.out and "beheer" in s.out and "aan" in s.out,s.out); s.pu("api","new","kijk","--only","web01,tag:klant","--until","2099-01-01"); o=s.out; k=re.search(r"nsk_\S+",o); T("command creates a key",s.rc==0 and k and v1("GET","",k[0])[1]["key"]["machines"]==["101","tag:klant"],o)
    s.pu("api","remove","kijk"); T("command revokes",v1("GET","",k[0])[0] in(401,429)); s.pu("api","off"); T("command turns it off",v1("GET","",K)[0]==404); s.pu("api","docs"); T("command shows all addresses",all("/api/v1"+("/"+r if r else "") in s.out for r in("","machines","update","events")),s.out)
    s.pu("api","new"); T("command without a name",s.rc==2); open(KF,"w").write('{"on": true, "keys": ['+" "*80); T("damaged file: closed, and not overwritten",v1("GET","",K)[0]==404 and api("apiset",J,do="new",name="x",role=1,only=None)["code"]==409)
    os.unlink(KF)
def d_maker():
    api("apiset",J,do="on"); cfg=s.d+"/pve/user.cfg"; vol=open(cfg).read(); K,a=nieuw("Scanner",2); T("key of an administrator works",v1("GET","",K)[1]["key"]["role"]=="operate")
    view=lambda: next(k for k in api("apiview",R0)["keys"] if k["name"]=="Scanner")
    R0=inlog("root","pam")["session"]; T("screen: who answers for it, and what it may do now",view()["by"]=="jan@pve" and view()["may"]==2,view())
    lager=vol.replace("group:nightshift-admin:jan@pve","group:nightshift-admin:").replace("group:nightshift-view:","group:nightshift-view:jan@pve,"); assert lager!=vol; open(cfg,"w").write(lager)
    z=v1("GET","",K); T("maker may do less: so does the key",z[0]==200 and z[1]["key"]["role"]=="view" and v1("POST","/check",K,{"machines":["101"]})[0]==403 and view()["may"]==1,z)
    open(cfg,"w").write(vol.replace("group:nightshift-admin:jan@pve","group:nightshift-admin:")); z=v1("GET","",K); T("maker without rights: the key stops, and says why",z[0]==403 and "overnemen" in z[1]["error"]["message"] and "jan" not in json.dumps(z[1]) and view()["may"]==0,z)
    T("in the log",any("jan@pve heeft geen rechten meer" in x["what"] for x in api("access",R0)["log"])); s.pu("api"); T("command shows it","gestopt: jan@pve" in s.out and "api take Scanner" in s.out,s.out)
    open(cfg,"w").write(re.sub(r"(?m)^user:jan@pve:1",r"user:jan@pve:0",vol)); T("account turned off: the key stops too",v1("GET","",K)[0]==403)
    T("only managing may take over",api("apiset",U,do="take",id=a["id"])["code"]==403); z=api("apiset",R0,do="take",id=a["id"]); T("taken over: works again, same key",z["code"]==200 and v1("GET","",K)[1]["key"]["role"]=="operate" and view()["by"]=="root@pam",z)
    open(cfg,"w").write(vol); d=json.load(open(KF)); del d["keys"][a["id"]]["by"]; json.dump(d,open(KF,"w")); T("maker unknown: closed",v1("GET","",K)[0]==403); s.pu("api","take","Scanner"); T("command takes over",s.rc==0 and v1("GET","",K)[0]==200,s.out)
    os.rename(cfg,cfg+".x"); z=v1("GET","",K); os.rename(cfg+".x",cfg); T("Proxmox configuration away for a moment: nothing gets in, nothing breaks",z[0] in(403,503) or z[0]==200 and view()["by"]=="root@pam",z)
def d_look():
    api("apiset",J,do="on"); K,_=nieuw("kijker",1)
    z=v1("GET","/machines",K)[1]; m={x["id"]:x for x in z["machines"]}; T("machines",z["total"]==len(m)>8 and m["101"]["state"]=="updates" and m["101"]["updates"]==2 and m["102"]["state"]=="restart" and m["104"]["state"]=="off" and m["host:pve1"]["type"]=="host" and m["211"]["type"]=="vm",z)
    T("times as ISO",re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",m["101"]["checked"] or "")); T("search",[x["id"] for x in v1("GET","/machines?state=off",K)[1]["machines"]]==["104"] and all(x["node"]=="pve2" for x in v1("GET","/machines?node=pve2",K)[1]["machines"]) and v1("GET","/machines?tag=noupdate",K)[1]["total"]==1)
    a,b=v1("GET","/machines/101",K),v1("GET","/machines/WEB01",K); T("one machine, by number or name",a[0]==200 and a==b and a[1]["ready"] and set(a[1]["ready"][0])=={"name","from","to","security","attacked"} and a[1]["history"],a); T("unknown machine",v1("GET","/machines/999",K)[0]==404)
    r=v1("GET","/runs",K)[1]["runs"]; T("runs",r and r[0]["type"]=="check" and r[0]["state"]=="finished" and "machines" not in r[0],r[:1]); q=v1("GET","/runs/"+r[0]["id"],K)[1]; T("one run",{x["id"] for x in q["machines"]}>={"101","102"} and sum(q["count"].values())==len(q["machines"]),q)
    T("log",len(v1("GET",f"/runs/{r[0]['id']}/log/101",K)[1]["log"])>20 and v1("GET",f"/runs/{r[0]['id']}/log/999",K)[0]==404 and v1("GET",f"/runs/{r[0]['id']}/changes",K)[0]==200 and v1("GET","/runs/20200101-000000",K)[0]==404)
    T("the rest answers",all(v1("GET",p,K)[0]==200 for p in("/software","/machines/101/software","/events","/queue","/schedules","/round"))); T("settings only for managing",v1("GET","/settings",K)[0]==403)
    z=v1("GET","/summary",K)[1]; T("the state in a few numbers",z["machines"]==len(m) and z["with_updates"]==sum(bool(x["updates"]) for x in m.values())>0 and z["updates"]==sum(x["updates"] or 0 for x in m.values()) and z["attacked_updates"]==0 and z["running"] is False and z["last_run"] is None and z["checked"],z)
    q,t=req("GET","/api/v1/metrics",None,K); t=t if isinstance(t,str) else t.decode(); L=[x for x in t.split("\n") if x and x[0]!="#"]
    T("the state for Prometheus",q.status==200 and q.getheader("Content-Type").startswith("text/plain; version=0.0.4") and all(re.fullmatch(r'nightshift_[a-z_]+(\{([a-z]+="(\\.|[^"\\])*",?)+\})? -?[0-9.e+]+',x) for x in L) and sum(x.startswith('nightshift_machine_attacked_updates{') for x in L)>8 and any(x.startswith('nightshift_machine_updates{id="101",name="web01"') and x.endswith("} 2") for x in L) and "nightshift_run_active 0" in L,t[:900])
    E1,_=nieuw("weinig",1,only=["101"]); t=req("GET","/api/v1/metrics",None,E1)[1]; t=t if isinstance(t,str) else t.decode(); T("numbers only of what the key may see",'id="101"' in t and 'id="102"' not in t and v1("GET","/summary",E1)[1]["machines"]==1,t[:600]); T("numbers only with a key",req("GET","/api/v1/metrics")[0].status==401)
    d=v1("GET","/openapi.json",K)[1]; T("description for programs",d["openapi"].startswith("3.") and "/update" in d["paths"] and "snapshot" in d["paths"]["/update"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"] and len({o["operationId"] for p in d["paths"].values() for o in p.values()})==sum(len(p) for p in d["paths"].values()),list(d["paths"]))
    n=len(glob.glob(s.d+"/log/20*")); P=[("POST","/check",{"machines":["101"]}),("POST","/update",{"all":["linux"]}),("POST","/power",{"machines":["101"],"action":"off"}),("POST","/restore",{"machine":"101","backup":True}),("PATCH","/settings",{"values":{"parallel":9}}),("DELETE","/schedules/0",None),("POST","/round/pause",{}),("POST","/hosts/restart",{"hosts":["pve1"]}),("POST","/release",{"machines":["101"]}),("POST","/rules",{"machines":["101"],"rule":"skip","on":True})]
    T("viewer changes nothing",[v1(a,b,K,c)[0] for a,b,c in P]==[403]*len(P) and len(glob.glob(s.d+"/log/20*"))==n); O,_=nieuw("doener",2); T("operator does no managing",[v1(a,b,O,c)[0] for a,b,c in P[3:]]==[403]*len(P[3:]) and v1("POST","/power",O,{"machines":["101"],"action":"off","hard":True})[0]==403 and v1("POST","/update",O,{"machines":["host:pve1"]})[0]==403 and v1("POST","/update",O,{"all":["hosts"]})[0]==403)
    T("method is not right",v1("GET","/update",K)[0]==405 and v1("POST","/machines",K,{})[0]==405); T("odd paths",all(req("GET",p,None,K)[0].status==404 for p in("/api/v1/../x","/api/v1/%2e%2e","/api/v1//machines","/api/v1/machines/a/b/c/d/e/f","/api/v12","/api/v1x")))
    T("not for web pages",v1("GET","",K,Origin=f"http://localhost:{WP}")[0]==403 and v1("GET","",K,Sec_Fetch_Site="same-origin")[0]==403); T("other forms refused",req("POST","/api/v1/check","{}",K,Content_Type="text/plain")[0].status==400 and req("POST","/api/v1/check","[1]",K)[0].status==400 and req("POST","/api/v1/check",{"x":"a"*70000},K)[0].status==400 and req("DELETE","/")[0].status==404 and req("PATCH","/api/start",{})[0].status==404)
    T("no detour through the old path",api("api",key=K,method="GET",path="",query={},body={}).get("code")==404)
def d_do():
    api("apiset",J,do="on"); K,_=nieuw("Scanner")
    z=v1("POST","/check",K,{"machines":["web01",102]}); T("check",z[0]==202 and z[1]["order"] and z[1]["state"] in("running","waiting"),z); r=klaar(K,z[1]["order"]); T("follow a task until it is done",r["state"]=="finished" and r["ok"] and {m["id"] for m in r["run"]["machines"]}=={"101","102"} and r["run"]["by"]=="api!Scanner",r)
    B={"machines":["101"],"snapshot":True}; h={"Idempotency_Key":"cve-1"}; z=v1("POST","/update",K,B,**h); y=v1("POST","/update",K,B,**h); T("same question twice: one task",z[0]==202 and z==y,(z,y)); r=klaar(K,z[1]["order"]); T("updated",up(101)==[] and r["run"]["machines"][0]["updated"]==2 and len([x for x in s.calls("snapshot") if "pct snapshot 101" in x])==1,(up(101),s.calls("snapshot"),r))
    T("another question with the same key refused",v1("POST","/update",K,{"machines":["103"]},**h)[0]==422 and up(103)==["a"]); T("failed does not count: may try again",[v1("POST","/update",K,{"machines":["999"]},Idempotency_Key="x")[0] for _ in range(2)]==[404,404] and v1("POST","/check",K,{"machines":["101"]},Idempotency_Key="x")[0]==202)
    import concurrent.futures as CF; n=len(glob.glob(s.d+"/log/20*")); wacht(lambda:not api("overview",J)["live"])
    with CF.ThreadPoolExecutor(6) as pool: R=list(pool.map(lambda _:v1("POST","/check",K,{"machines":["103"]},Idempotency_Key="tegelijk"),range(6)))
    T("six times at once: one task",len({x[1]["order"] for x in R if x[0]==202})==1 and {x[0] for x in R}<={202,409},R); klaar(K,next(x[1]["order"] for x in R if x[0]==202))
    json.dump({"103":time.time()},open(s.d+"/log/vastgehouden.json","w")); r=klaar(K,v1("POST","/update",K,{"machines":["103"]})[1]["order"]); T("a restored machine waits for you with the API too",up(103)==["a"] and r["run"]["machines"][0]["result"]=="skipped",r)
    T("release",v1("POST","/release",K,{"machines":["103"]})[0]==200 and not v1("GET","/machines/103",K)[1]["held"]); z=v1("POST","/update",K,{"all":["linux"],"not":["106"],"until":"23:59" if time.localtime().tm_hour<23 else "12:00"}); T("group accepted",z[0]==202,z); r=klaar(K,z[1]["order"]); T("a group, without one",up(103)==[] and "106" not in {m["id"] for m in r["run"]["machines"]},r)
    z=v1("POST","/power",K,{"machines":["104"],"action":"on"}); r=klaar(K,z[1]["order"]); T("turn on",r["state"]=="finished" and r["ok"] and r["type"]=="power" and open(s.d+"/status/104").read()=="running",r)
    wacht(lambda:not api("overview",J)["live"]); m=v1("GET","/machines/101",K)[1]; T("snapshot visible",m["snapshots"],m); z=v1("POST","/restore",K,{"machine":"101","snapshot":"latest"}); r=klaar(K,z[1]["order"]); T("roll back",z[0]==202 and r["ok"] and r["type"]=="restore" and up(101)==["a","b"],r)
    T("set a rule",v1("POST","/rules",K,{"machines":["102"],"rule":"last","on":True})[0]==200 and "last" in v1("GET","/machines/102",K)[1]["tags"]); z=v1("POST","/schedules",K,{"days":["sat"],"time":"04:00","type":"update","all":["linux"],"reboot":True}); L=v1("GET","/schedules",K)[1]["schedules"]; T("create and remove a schedule",z[0]==200 and any(p["days"]==["sat"] and "--reboot" in p["command"] for p in L) and v1("DELETE",f"/schedules/{max(p['id'] for p in L)}",K)[0]==200 and len(v1("GET","/schedules",K)[1]["schedules"])==len(L)-1,(z,L))
    T("setting",v1("PATCH","/settings",K,{"values":{"parallel":3}})[1]["settings"]["parallel"]==3 and "notify" not in v1("GET","/settings",K)[1]["settings"]); NEE=[{"before":"id"},{"after":"id"},{"notify":"mail:x@y"},{"proxmox_roles":False},{"ssh":{}},{"mail":{}},{"machines":{}},{"must_work":["http://10.0.0.1/"]},{"machines":{"101":{"must_work":["http://10.0.0.1/"]}}},{"parallel":2,"before":"id"}]; T("never sensitive settings",[v1("PATCH","/settings",K,{"values":x})[0] for x in NEE]==[403]*len(NEE))
    F=[{},{"machines":[]},{"machines":["101"],"all":["linux"]},{"machines":"101"},{"machines":["101"],"rm":True},{"machines":["101"],"snapshot":"ja"},{"all":["mac"]},{"machines":["101"],"parallel":99},{"machines":["101"],"until":"later"},{"machines":[["101"]]},{"machines":["101; id"]}]; T("nonsense starts nothing",all(v1("POST","/update",K,x)[0] in(400,404) for x in F),[v1("POST","/update",K,x)[0] for x in F])
    w=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)","nightshift"]); wacht(lambda:not api("overview",J)["live"] and not os.path.exists(s.d+"/pve/pve-update.lock")); os.makedirs(s.d+"/pve/pve-update.lock"); json.dump({"node":"pve1","pid":w.pid,"run":"x"},open(s.d+"/pve/pve-update.lock/owner","w")); z=v1("POST","/check",K,{"machines":["101"]}); T("busy: into the queue",z[1]["state"]=="waiting" and v1("GET","/queue",K)[1]["queue"][0]["order"]==z[1]["order"] and v1("GET","/orders/"+z[1]["order"],K)[1]["position"]==1,z); T("not into the queue if you do not want that",v1("POST","/check",K,{"machines":["102"],"queue":False})[0]==409)
    k2=v1("POST","/check",K,{"machines":["102"]}); T("out of the queue",v1("DELETE","/queue/"+k2[1]["order"],K)[0]==200 and len(v1("GET","/queue",K)[1]["queue"])==1); w.kill(); w.wait(); r=klaar(K,z[1]["order"]); T("queue carries on, with the same number",r["ok"] and r["run"]["order"]==z[1]["order"],r)
    t=open(s.d+"/pve/nightshift.toml").read(); open(s.d+"/pve/nightshift.toml","w").write('pause = "2020-01-01..2099-01-01"\n'+t); z=v1("POST","/update",K,{"machines":["101"]}); T("rest period: no updating, checking is fine",(z[0]==409 or klaar(K,z[1]["order"]).get("ok") is False) and up(101)==["a","b"] and klaar(K,v1("POST","/check",K,{"machines":["101"]})[1]["order"])["ok"],z); open(s.d+"/pve/nightshift.toml","w").write(t)
    L=api("access",J)["log"]; T("log with the name of the key",any(x["who"]=="api!Scanner" and "web01" in x["what"] for x in L) and any("teruggezet" in x["what"] or "terugzetten" in x["what"] for x in L if x["who"]=="api!Scanner"),L[:4])
def d_limits():
    c=f"{s.d}/pve/nodes/pve2/lxc/102.conf"; t=open(c).read(); open(c,"w").write(re.sub(r"(?m)^tags:.*\n","",t)+"tags: klant\n"); api("apiset",J,do="on"); K,a=nieuw("klant",3,only=["101","tag:klant"]); A,_=nieuw("alles",3)
    T("sees only its own machines",[m["id"] for m in v1("GET","/machines",K)[1]["machines"]]==["101","102"] and v1("GET","/machines/103",K)[0]==404 and v1("GET","/machines/103/software",K)[0]==404); r=v1("GET","/runs",K)[1]["runs"][0]; q=v1("GET","/runs/"+r["id"],K)[1]; T("runs: only its own machines",{m["id"] for m in q["machines"]}=={"101","102"} and sum(r["count"].values())==2 and "dns01" not in json.dumps(q) and v1("GET",f"/runs/{r['id']}/log/103",K)[0]==404)
    T("cannot point at other machines",[v1("POST",p,K,b)[0] for p,b in(("/update",{"machines":["103"]}),("/check",{"machines":["101","103"]}),("/power",{"machines":["103"],"action":"off"}),("/restore",{"machine":"103","backup":True}),("/rules",{"machines":["103"],"rule":"skip","on":True}),("/release",{"machines":["103"]}),("/update",{"machines":["host:pve1"]}))]==[404]*7)
    T("not the whole cluster",[v1(*x)[0] for x in(("GET","/schedules",K),("GET","/round",K),("GET","/settings",K),("PATCH","/settings",K,{"values":{"parallel":9}}),("POST","/schedules",K,{"days":["sat"],"time":"04:00","type":"check","all":["linux"]}),("DELETE","/schedules/0",K),("POST","/round/pause",K,{}),("POST","/hosts/restart",K,{"hosts":["pve1"]}),("POST","/hosts/stop",K,{}))]==[403]*9)
    r=klaar(K,v1("POST","/update",K,{"all":["linux"]})[1]["order"]); T("group: only its own machines",{m["id"] for m in r["run"]["machines"]}=={"101","102"} and up(103)==["a"] and up(101)==[],r); o=klaar(A,v1("POST","/check",A,{"machines":["103"]})[1]["order"]); T("task of another key invisible",v1("GET","/orders/"+o["order"],K)[0]==404 and v1("GET","/runs/"+o["run"]["id"],K)[0]==404)
    def rauw(d):
        c=socket.socket(socket.AF_UNIX); c.connect(s.d+"/dorun/do.sock"); c.sendall(json.dumps(d).encode()+b"\n"); return json.loads(c.makefile().readline())
    sp=lambda **k: {"act":"run","pick":[],"os":[],"nodes":[],"also":[],"skip":[],"flags":[],"remove":[],"parallel":None,"until":None,**k}; u="api!klant"; n=len(glob.glob(s.d+"/log/20*"))
    R=[rauw({"user":u,**x}) for x in({"op":"start","spec":sp(os=["linux"])},{"op":"start","spec":sp(pick=["103"])},{"op":"start","spec":sp(pick=["101"],also=["103"])},{"op":"start","spec":sp()},{"op":"power","keys":["103"],"doe":"uit"},{"op":"rollback","key":"103","backup":True},{"op":"configset","scope":"cluster","values":{"parallel":9}},{"op":"tag","keys":["103"],"tag":"last","on":True},{"op":"stop","run":o["run"]["id"]})]; T("the executing part itself guards the limit too",[x["code"] for x in R]==[403]*9 and len(glob.glob(s.d+"/log/20*"))==n,R)
    u="api!alles"; T("never through the API: keys, new version, mail, access",[rauw({"user":u,"op":o,**x})["code"] for o,x in(("apiset",{"do":"new","name":"kwaad","role":3,"only":None}),("apiset",{"do":"on"}),("upload",{"file":"x"}),("renew",{"version":"99.0.0"}),("newer",{}),("mailset",{"mail":{}}),("notifytest",{}),("checkmkset",{"on":True}),("cleanup",{}),("waves",{"waves":{}}))]==[403]*10 and "kwaad" not in open(KF).read()); T("and there is no address for it",all(v1("POST",p,A,{})[0]==404 for p in("/keys","/apiset","/upload","/api","/mail","/access")))
    T("made-up name",[rauw({"user":x,"op":"start","spec":sp(pick=["101"])})["code"] for x in("api!","api!bestaatniet","api!klant ","API!alles")]==[403]*4)
    os.makedirs(s.d+"/pve/pve-update.lock"); w=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)","nightshift"]); json.dump({"node":"pve1","pid":w.pid,"run":"x"},open(s.d+"/pve/pve-update.lock/owner","w")); z=v1("POST","/check",A,{"machines":["103"]})[1]; y=v1("POST","/check",K,{"machines":["101"]})[1]; T("queue: only its own tasks",[x["order"] for x in v1("GET","/queue",K)[1]["queue"]]==[y["order"]] and v1("DELETE","/queue/"+z["order"],K)[0]==404)
    api("apiset",J,do="del",id=a["id"]); w.kill(); w.wait(); q=wacht(lambda:not v1("GET","/queue",A)[1]["queue"]); e=wacht(lambda:[x for x in v1("GET","/events",A)[1]["events"] if x["type"]=="order.failed"]); T("revoked key: what was still waiting does not go ahead",q and e and e[0]["order"]==y["order"] and e[0]["ok"] is False,e)
def d_notify():
    got=[]; stuk=[0]
    class Hook(http.server.BaseHTTPRequestHandler):
        def log_message(s,*a): pass
        def do_POST(s):
            b=s.rfile.read(int(s.headers["Content-Length"])); got.append((dict(s.headers),b)); c=500 if stuk[0]>0 else 302 if stuk[0]<0 else 204; stuk[0]-=stuk[0]>0; s.send_response(c); s.send_header("Location","http://127.0.0.1:1/"); s.end_headers()
    HP=port(); threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1",HP),Hook).serve_forever,daemon=True).start()
    api("apiset",J,do="on"); A,_=nieuw("alles"); K,a=nieuw("Scanner",2,only=["101"],hook=f"http://127.0.0.1:{HP}/hook?bron=ns"); T("signing separate and only once",a["sign"].startswith("nsw_") and a["sign"] not in json.dumps(api("apiview",J)))
    T("test message",api("apiset",J,do="try",id=a["id"])["code"]==200 and json.loads(got[-1][1])["type"]=="test"); wacht(lambda:os.path.exists(s.d+"/log/api-verstuurd.json")); got.clear(); T("what was there already is not news",v1("GET","/events",A)[1]["events"]==[])
    klaar(A,v1("POST","/check",A,{"machines":["103"]})[1]["order"]); r=klaar(K,v1("POST","/update",K,{"machines":["101"]})[1]["order"]); wacht(lambda:got); time.sleep(.5); h,b=got[0]; e=json.loads(b); t,v=re.fullmatch(r"t=(\d+),v1=([0-9a-f]{64})",h["Nightshift-Signature"]).groups()
    T("reported back after the run",len(got)==1 and e["type"]=="run.finished" and e["ok"] and [m["id"] for m in e["machines"]]==["101"] and e["order"]==r["order"] and h["Nightshift-Event"]=="run.finished",e); T("signature is right",HM.compare_digest(v,HM.new(a["sign"].encode(),t.encode()+b"."+b,hashlib.sha256).hexdigest()))
    E1=v1("GET","/events",A)[1]; T("can also be requested, from a number on",[x["type"] for x in E1["events"]]==["run.finished"]*2 and v1("GET",f"/events?after={E1['next']}",A)[1]["events"]==[] and len(v1("GET","/events?limit=1",A)[1]["events"])==1 and v1("GET","/events?limit=1",A)[1]["more"],E1); T("key for one machine only gets that one",[[m["id"] for m in x["machines"]] for x in v1("GET","/events",K)[1]["events"]]==[["101"]])
    got.clear(); stuk[0]=1; z=v1("POST","/power",A,{"machines":["101"],"action":"off"})[1]; klaar(A,z["order"]); wacht(lambda:got); z=wacht(lambda:[k["sent"] for k in api("apiview",J)["keys"] if k["name"]=="Scanner" and k["sent"]["why"]]); T("failed sending is visible",z and z[0]["why"]=="antwoord 500",z)
    f=s.d+"/log/api-verstuurd.json"; d=json.load(open(f)); [x.update(next=0) for x in d.values()]; json.dump(d,open(f,"w")); T("and goes again later, same message",wacht(lambda:len(got)>1) and got[0][1]==got[1][1] or json.loads(got[0][1])["id"]==json.loads(got[1][1])["id"]); T("turning off reported",json.loads(got[1][1])["type"]=="power.finished")
    wacht(lambda:not api("overview",J)["live"]); n=v1("GET","/events",A)[1]["next"]; api("apiset",J,do="off"); wacht(lambda:"seen" in (q:=json.load(open(s.d+"/log/api-nieuws.json"))) and q["seen"] is None); s.pu("check","102"); api("apiset",J,do="on"); time.sleep(2); T("what happened while it was off is not news",v1("GET",f"/events?after={n}",A)[1]["events"]==[])
    stuk[0]=-1; T("redirect is not followed",api("apiset",J,do="try",id=a["id"])["code"]==409); stuk[0]=0
    s.g(107,"mis",state={"up":["a"],"upfail":9}); r=klaar(A,v1("POST","/update",A,{"machines":["107"]})[1]["order"]); e=wacht(lambda:[x for x in v1("GET","/events",A)[1]["events"] if any(m["id"]=="107" for m in x["machines"]) and x["type"]=="run.finished" and x["run"]["type"]=="update"]); T("failed update reported as failed",r["ok"] is False and e and e[-1]["ok"] is False,(r,e))
def d_leaks():
    # Found in the security review of 5.31.0; every point stays guarded here
    import importlib.util,importlib.machinery,contextlib,io
    toml=s.d+"/pve/nightshift.toml"; api("apiset",J,do="on"); A,_=nieuw("beheer",3); was=open(toml).read() if os.path.exists(toml) else None
    kwaad='names]\n1 = "x"\n[machines.101]\nbefore = "id > /tmp/x"\n[machines.102'
    R=[(v1("PATCH","/settings",A,{"values":{k:{x:y}}})[0],api("configset",J,scope="cluster",values={k:{x:y}})["code"]) for k in("checkmk","machines") for x in(kwaad,'a"]\n[ssh]\n"x',"a\nbefore = 1","a.b]\n[mail") for y in({"fix_packages":True},"x")]
    T("settings: a name cannot create another section",all(c not in(200,) for r in R for c in r) and (open(toml).read() if os.path.exists(toml) else None)==was,R)
    l=importlib.machinery.SourceFileLoader("nsx",PU); M=importlib.util.module_from_spec(importlib.util.spec_from_loader("nsx",l)); sys.argv=["nightshift"]; l.exec_module(M)
    def ed(t,v):
        try: return M.toml(M.toml_edit(t,v))
        except ValueError: return None
    T("what gets written is exactly what was asked",all(ed(t,{"machines":{x:{"before":"y"}}}) in(None,{**M.toml(t),"machines":{x:{"before":"y"}}}) for t in("",'parallel = 2\n[ssh]\n1 = "h"\n') for x in("101",kwaad,'"',"é","a b","]","\\","")) and ed("",{"machines":{"101":{"snapshot":True}}})=={"machines":{"101":{"snapshot":True}}})
    # fixed answers hold no names of machines, so nothing in them is replaced: an address stays an address
    s.g(118,"api","pve2",state={"up":[]}); s.g(119,"json","pve2",state={"up":[]}); B,_=nieuw("deel2",2,only=["101"]); o=[v1("GET","/openapi.json",k)[1] for k in(A,B)]; T("a machine called api does not damage the description",o[0]==o[1] and o[1]["servers"][0]["url"].endswith("/api/v1"),o[1]["servers"])
    # names of other machines
    ns=[{"key":"101","name":"web01","kind":"lxc","tags":[]},{"key":"102","name":"geheim-db","kind":"lxc","tags":[]},{"key":"host:pve1","name":"pve1","kind":"host","tags":[]}]
    c=M.api_clean({"message":"Geheim-DB: sluit niet af; web01 ook; geheim-db2 niet","name":"geheim-db","L":[{"text":"op pve1 bij geheim-db."}]},ns,{"101"}); T("texts without names of others",c=={"message":"***: sluit niet af; web01 ook; geheim-db2 niet","name":"geheim-db","L":[{"text":"op pve1 bij ***."}]} and M.api_clean({"m":"geheim-db"},ns,None)=={"m":"geheim-db"},c)
    k={"name":"k","only":["101"],"role":2}; x={"id":1,"type":"power.finished","ok":False,"message":"geheim-db: mis","bad":{"102":"geheim-db: mis"},"order_by":"jan@pve","machines":[{"id":"101","name":"web01"},{"id":"102","name":"geheim-db"}]}
    z=M.api_news([x],k,ns,None)[0]; y=M.api_news([x],{**k,"only":None},ns,None)[0]; T("turning on and off: only how it went with its own machines","geheim" not in json.dumps(z) and z["ok"] is True and y["ok"] is False and "geheim-db: mis" in y["message"] and "bad" not in y,(z,y))
    st={"run":"r","mode":"run","title":"","start":1,"end":2,"by":"jan@pve","stop":"canary geheim-db ging mis","done":True,"jobs":[{"key":"101","name":"web01","node":"pve1","result":"skipped","msg":"wacht op de testgroep: geheim-db ging mis","reboot":False,"pct":None,"start":1}],"light":False}
    T("stop reason and test group without a name","geheim" not in json.dumps(M.api_clean(M.api_run(st,{"101"},True),ns,{"101"})) and "geheim-db" in json.dumps(M.api_run(st,None,True)))
    # test group also applies to a group with a limited key
    T("wrong keys do not close signing in",len(M.Gate.keys(type("G",(),{"here":type("H",(),{"ip":"10.0.0.9"})})(),"api"))==1)
    s.g(108,"proef",tags="canary"); api("configset",J,scope="cluster",values={"test_days":2}); K,_=nieuw("deel",3,only=["101","102"]); r=klaar(K,v1("POST","/update",K,{"all":["linux"]})[1]["order"]); wacht(lambda:not api("overview",J)["live"]); time.sleep(1); z=v1("POST","/update",K,{"machines":["101"]}); T("one machine accepted",z[0]==202,z); r2=klaar(K,z[1]["order"])
    T("a group waits for the test group, a chosen machine does not",r["run"]["count"]=={"skipped":2} and [m["result"] for m in r2["run"]["machines"]]==["ok"],(r,r2))
    # reporting back
    P=[M.hook_self(a) for a in("127.0.0.1","::1","169.254.1.1","::ffff:127.0.0.1","0.0.0.0","fe80::1%en0")]; V=[M.hook_self(a) for a in("192.0.2.7","203.0.113.9")]; T("never report back to Proxmox itself",P==[True]*6 and V==[False]*2,(P,V))
    def nee(u):
        try: M.hook_place(u); return False
        except M.Usage: return True
    os.environ.pop("PVU_HOOKTEST",None); T("an address that is no address gives a proper message",all(map(nee,("https://a..b/x","https://"+"a"*70+".nl/","http://127.0.0.1:85/","https://localhost:8006/","https://[::1]/"))) and M.hook_send({"hook":"https://a..b/x","sign":"x"},{"type":"t"}))
    # two changes at once
    import concurrent.futures as CF
    with CF.ThreadPoolExecutor(8) as pool: R=[a["code"] for a in pool.map(lambda i:api("apiset",J,do="new",name=f"t{i}",role=1,only=None),range(8))]
    T("changed at once: nothing gets lost",R==[200]*8 and len([k for k in api("apiview",J)["keys"] if k["name"][0]=="t"])==8,R)
    i=next(k["id"] for k in api("apiview",J)["keys"] if k["name"]=="beheer"); json.dump({f"{i}:{n}":{"at":time.time(),"what":"x","code":200,"body":{}} for n in range(3000)},open(s.d+"/log/api-eenmalig.json","w"))
    T("number of Idempotency-Keys has a limit",v1("POST","/check",A,{"machines":["101"]},Idempotency_Key="nieuw")[0]==429 and v1("POST","/check",A,{"machines":["101"]})[0]==202)
for d in DEEL:
    if os.path.exists(KF): os.unlink(KF)
    globals()["d_"+d]()
s.out=open(s.d+"/do.err").read()+open(s.d+"/gate.err").read()+open(s.d+"/web.err").read(); T("no internal errors",not s.out.strip(),s.out)
print(sum(res),"passed",len(res)-sum(res),"failed"); [(x.terminate(),x.wait()) for x in (gate,web,do)]; sys.exit(res.count(False)>0)
