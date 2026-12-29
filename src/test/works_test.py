# What must work on a machine according to its owner: the rules for it, what the agent answers, and whole runs that go back when it no longer works
import os; os.environ.setdefault("PVU_LANG","nl")
import base64,http.server,json,os,re,shutil,socket,ssl,subprocess,sys,threading,time
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/wider_test.py").read(); exec(compile(c[:c.index("def w_ext():")].replace("os.path.abspath(__file__)",repr(H+"/x")),"wider","exec"))
# Names under .test are this computer, but no program can see that by looking at the name
NET=T+"/net"; os.makedirs(NET); open(NET+"/sitecustomize.py","w").write('import socket\n_g=socket.getaddrinfo\nsocket.getaddrinfo=lambda h,*a,**k: _g("192.0.2.1" if str(h).endswith(".test") else h,*a,**k)\n_c=socket.create_connection\nsocket.create_connection=lambda a,*x,**k: _c(("127.0.0.1" if str(a[0]).endswith(".test") else a[0],a[1]),*x,**k)\n'); os.environ["PYTHONPATH"]=NET
WEB={}; ASKED=[]
class Site(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s):
        ASKED.append(s.path); x=WEB.get(s.path.split("?")[0],404); x=x() if callable(x) else x; s.send_response(x); x==302 and s.send_header("Location","/ziek"); s.send_header("Content-Length","0"); s.end_headers()
def serve(tls=None):
    d=http.server.ThreadingHTTPServer(("127.0.0.1",0),Site)
    if tls: d.socket=tls.wrap_socket(d.socket,server_side=True)
    threading.Thread(target=d.serve_forever,daemon=True).start(); return d.server_address[1]
P=serve(); U=f"http://app.test:{P}"
def must(s,*rows,top=""): cfg(s,top+"".join(f'[machines.{k}]\nmust_work = {json.dumps(v)}\n' for k,v in rows))
ran=lambda s,i,x: x in open(f"{s.d}/guests/{i}/calls").read()
def t(name,cond,x=""): s=RULES; s.out=str(x)[:1500]; s.t(name,cond)
def k_rules():
    global RULES
    s=RULES=C("regels"); M=mod(s); item=M.work_item
    good=["https://10.0.0.5/login","http://app.lan:8080","https://[fd00::5]:8443/a?b=c&d=%20e","http://localhost/x/@me","tcp:1","tcp:65535","service:nginx","service:getty@tty1.service","service:MSSQL$SQLEXPRESS","service:Zabbix Agent 2","service:Dienst für Grüße"]
    for x in good: t("good: "+x,item(x) is not None and item(x)[1]==(x if x[:4]=="http" else x.partition(":")[2]),item(x))
    for x in ["","nginx","ftp://x/","https://","https:///x","https://jan:geheim@10.0.0.5/","https://jan@10.0.0.5/","http://a b/","http://a/`id`","http://a/$(id)'","http://a/\nx","http://a:99999/","http://a:0/","http://[zz]/","HTTP://a/","file:///etc/passwd","tcp:0","tcp:65536","tcp:05","tcp:22;id","tcp:-1","tcp:","service:","service:-x","service:a;id","service:a`id`","service:a|b","service:a/b","service:a\nb","service:a ","service:a*","service:"+"a"*300,"http://a/"+"a"*600,5,None]: t("wrong: "+repr(x)[:40],item(x) is None,item(x))
    s.g(101,"a"); F=lambda text: (cfg(s,text),s.pu("check","101"))
    F('[machines.101]\nmust_work = ["tcp:22", "nginx"]\n'); s.t("a wrong value is refused, with what is right",s.rc==2 and "[machines.101]: must_work: 'nginx' klopt niet" in s.out and "tcp:5432" in s.out)
    F('[machines.101]\nmust_work = [5]\n'); s.t("a number is refused too",s.rc==2 and "'5' klopt niet" in s.out); F('[machines.101]\nmust_work = "tcp:22"\n'); s.t("it is a list",s.rc==2 and "verkeerde type" in s.out)
    F('must_work = ["tcp:22"]\n'); s.t("only per machine",s.rc==2 and "alleen per machine" in s.out); F(f'[machines.101]\nmust_work = {json.dumps(["tcp:%d"%i for i in range(1,30)])}\n'); s.t("not without end",s.rc==2 and "meer dan 20" in s.out)
    # asking a web address, also with a certificate of its own, and never further than that address
    key=T+"/k.pem"; subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-keyout",key,"-out",T+"/c.pem","-days","2","-subj","/CN=nep"],check=True,capture_output=True); ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.minimum_version=ssl.TLSVersion.TLSv1_2; ctx.load_cert_chain(T+"/c.pem",key); Q=serve(ctx); global SAFE; SAFE=Q
    WEB.update({"/goed":200,"/door":302,"/ziek":503}); os.environ["http_proxy"]="http://127.0.0.1:1"
    t("asked from the host",[M.ask_web(f"http://127.0.0.1:{P}/{x}") for x in("goed","door","ziek","weg?a=b")]==["200","302","503","404"]); t("not sent on, and with what was behind the question mark",ASKED[-4:]==["/goed","/door","/ziek","/weg?a=b"],ASKED); del os.environ["http_proxy"]
    t("a certificate of its own is fine",M.ask_web(f"https://127.0.0.1:{Q}/goed")=="200"); t("nobody there",M.ask_web("http://127.0.0.1:1/")=="" and M.ask_web(f"https://127.0.0.1:{P}/")=="")
    drip=socket.create_server(("127.0.0.1",0)); stop=[]
    def talk():
        c,_=drip.accept(); c.sendall(b"HTTP/1.1 200 OK\r\n")
        while not stop:
            try: c.sendall(b"a: b\r\n"[:1]); time.sleep(.2)
            except OSError: stop.append(1)
    threading.Thread(target=talk,daemon=True).start(); b=time.time(); t("a server that keeps talking does not hold up a run",M.ask_web(f"http://127.0.0.1:{drip.getsockname()[1]}/",limit=1)=="" and time.time()-b<4); time.sleep(1); t("and the line to it is closed",stop==[1],stop)
    t("the machine itself is never asked from the host",all(map(M.work_at_home,["http://localhost/","https://app.localhost:1/","http://127.0.0.1:80/","http://[::1]/","http://0.0.0.0/","http://2130706433/","http://127.1/","http://[::ffff:7f00:1]/"])) and not any(map(M.work_at_home,["http://10.0.0.5/","http://127.lan.nl/x","http://[fd00::1]/"][::2])))
    R=lambda x,g: M.work_result(x,g); t("below 400 is good",[R("http://a/",g)[0] for g in("200","302","399","400","503","")]==[True,True,True,False,False,False]); t("no way to tell is not the same as broken",R("http://a/",None)[0] is None and R("tcp:1",None)[0] is None); t("what may be a key is not shown","geheim" not in R("http://a/x?k=geheim","503")[1])
    # who may see it and change it
    cfg(s,'[machines.101]\nmust_work = ["http://10.7.7.7/"]\nautoremove = false\n'); G_=M.Gate.__new__(M.Gate) if hasattr(M,"Gate") else None
    t("the API never touches it, whatever the role","must_work" in M.API_NEVER and "machines" in M.API_NEVER and M.NEEDS["configset"]==3)
    if G_: a,b=[json.dumps(G_.op_config({},{},r)) for r in(2,3)]; t("only who manages sees the addresses","10.7.7.7" not in a and "autoremove" in a and "10.7.7.7" in b,a)
    D=M.Doer(); save=lambda v: deny(lambda: D.do_configset({"scope":"cluster","values":{"machines":{"101":{"must_work":v}}}},"jan@pve",[])); t("saved from the page, without being root",save(["tcp:5432","service:Zabbix Agent 2"])=="" and M.load_config()["machines"]["101"]["must_work"]==["tcp:5432","service:Zabbix Agent 2"]); t("a wrong one is not saved","klopt niet" in save(["tcp:x"]) and M.load_config()["machines"]["101"]["must_work"][0]=="tcp:5432")
def k_agent():
    global RULES
    s=RULES=C("vraag"); base=T+"/echt"; os.makedirs(base)
    for x in("awk","sed","grep","cat","head","tail","tr","date","uname","id","rm","mkdir","sort"):
        w=shutil.which(x,path="/usr/bin:/bin"); os.symlink(w,base+"/"+x)
    n=[0]
    def ask(*words,root={},**prog):
        n[0]+=1; r=f"{T}/a{n[0]}"; b=r+"/bin"; os.makedirs(b)
        for k,v in root.items(): os.makedirs(os.path.dirname(r+"/"+k),exist_ok=True); open(r+"/"+k,"w").write(v)
        for k,v in prog.items(): k=k.replace("_","-"); open(b+"/"+k,"w").write("#!/bin/sh\n"+v+"\n"); os.chmod(b+"/"+k,0o755)
        p=subprocess.run(["/bin/dash",H+"/../agent.sh","works",*words],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=b+":"+base,R=r),capture_output=True,text=True); return p.stdout.split("\n")[:-1]
    SS="printf 'State Recv-Q Send-Q Local Peer\\nLISTEN 0 1 0.0.0.0:5432 0.0.0.0:*\\nLISTEN 0 1 [::]:40000 [::]:*\\n'"
    x=ask("tcp:5432","tcp:40000","tcp:432","tcp:22",ss=SS); t("ports, also high ones and IPv6",x==["w=yes","w=yes","w=no","w=no"],x)
    x=ask("tcp:5432","tcp:80",netstat="printf 'Proto Recv-Q Send-Q Local Foreign State\\ntcp 0 0 0.0.0.0:5432 0.0.0.0:* LISTEN\\n'"); t("busybox: netstat",x==["w=yes","w=no"],x)
    x=ask("tcp:5432","tcp:80",root={"proc/net/tcp":"  sl  local_address rem_address   st\n   0: 0100007F:1538 00000000:0000 0A\n   1: 0100007F:0050 0100007F:1538 01\n"}); t("neither of them: from the kernel, and only what listens",x==["w=yes","w=no"],x)
    x=ask("tcp:5432"); t("no way to see ports: says so",x==["w=?"],x); x=ask("tcp:5432",ss="exit 1"); t("ss that fails: says so",x==["w=?"],x)
    x=ask("service:nginx","service:weg",systemctl='[ "$4" = nginx ] && [ "$1 $2 $3" = "is-active --quiet --" ]'); t("systemd",x==["w=yes","w=no"],x)
    x=ask("service:nginx","service:weg",rc_service='[ "$1 $2" = "nginx status" ]'); t("OpenRC",x==["w=yes","w=no"],x); x=ask("service:nginx"); t("no services here: says so",x==["w=?"],x)
    x=ask("tcp:443","service:nginx",uname="echo FreeBSD",sockstat="printf 'USER COMMAND PID FD PROTO LOCAL FOREIGN\\nroot nginx 1 5 tcp4 *:443 *:*\\n'",service='[ "$1 $2" = "nginx onestatus" ]'); t("FreeBSD",x==["w=yes","w=yes"],x)
    x=ask("http://localhost/a?b=1&c=$(id)","https://localhost/",curl='for a; do :; done; echo "$*" >>"$R/zag"; case $a in https*) printf 000 ;; *) printf 200 ;; esac'); z=open(f"{T}/a{n[0]}/zag").read(); t("web address with curl",x==["w=200","w="],x); t("and it reaches curl as it is",z.splitlines()[0].endswith(" http://localhost/a?b=1&c=$(id)") and z.startswith("-q ") and "-L" not in z,z)
    x=ask("http://localhost/","http://localhost/b","http://localhost/c",wget='for a; do :; done; case $a in */b) echo "  HTTP/1.1 302 Found" >&2; echo "  HTTP/1.1 500 x" >&2 ;; */c) echo refused >&2; exit 4 ;; *) echo "server returned error: HTTP/1.1 404 Not Found" >&2; exit 8 ;; esac'); t("or with wget",x==["w=404","w=302","w="],x); x=ask("http://localhost/"); t("neither: says so",x==["w=?"],x)
    x=ask("$(id)","file:///etc/passwd","-x"); t("anything else is not asked",x==["w=?"]*3,x)
    # what the restricted account lets through
    r=T+"/deur"; os.makedirs(r+"/var/lib/pve-update"); open(r+"/var/lib/pve-update/agent.sh","w").write('echo "$@"\n'); D=lambda x: subprocess.run(["/bin/dash",H+"/../door.sh","sudo -n sh /var/lib/pve-update/agent.sh works"+x],env=dict(os.environ,PVU_ROOT=r),capture_output=True,text=True)
    o=D(" tcp:5432 service:getty@tty1.service"); t("restricted account: ports and services",o.returncode==0 and o.stdout=="works tcp:5432 service:getty@tty1.service\n",o)
    for x in(""," http://10.0.0.1/"," https://10.0.0.1/ tcp:22"," tcp:"," tcp:22x"," service:"," service:-x"," service:a/../../tmp/x"," service:$(id)"," id"," tcp:22 poll"): o=D(x); t("restricted account, refused: "+repr(x),o.returncode==77 and not o.stdout,o)
def k_look():
    s=C("kijk"); s.g(101,"a",state={"up":["a"],"uitval":["app"],"ports":[22]}); s.g(102,"b"); s.g(103,"c",status="stopped"); WEB.update({"/ja":200,"/nee":500})
    must(s,(101,["service:app","service:nginx","tcp:40000","tcp:22",U+"/ja",U+"/nee?sleutel=geheim"]),(103,["tcp:22"])); s.pu("check","all"); w=W(s,"101")
    s.t("a check says what does not work, and only that","werkt niet: service app draait niet" in w and "werkt niet: poort 40000 luistert niet" in w and f"werkt niet: webadres {U}/nee geeft 500" in w and "nginx" not in w and "poort 22" not in w and "/ja" not in w)
    s.t("without changing anything",s.r(101)=="ok" and G(s,101)["up"]==["a"] and not s.calls("snapshot")); s.t("others are not asked anything",not W(s,"102") and not ran(s,102,"is-active")); s.t("a key in an address is nowhere to be seen","geheim" not in s.out+json.dumps(s.j)+open(sorted(glob.glob(s.d+"/log/20*/101.log"))[-1]).read())
    # the host cannot get there: then the machine itself is asked, and an address that means itself always
    s=C("binnen"); s.g(101,"a",state={"up":["a"],"binnen":{"http://dicht.test:1/":"200","http://localhost/":"204"}}); must(s,(101,["http://dicht.test:1/","http://localhost/","http://localhost/x"])); s.pu("check","101"); w=W(s,"101"); s.t("no way there from the host: asked inside","dicht.test" not in w and "http://localhost/ " not in w+" " and "http://localhost/x geeft geen antwoord" in w and ran(s,101,"http://dicht.test:1/"))
    s=C("binnen2"); s.g(101,"a",state={"up":["a"],"binnen":{U+"/nee":"200"}}); must(s,(101,[U+"/nee"])); s.pu("check","101"); s.t("an answer that is wrong is an answer: not asked again inside","geeft 500" in W(s,"101") and not ran(s,101,"/nee"))
def k_back():
    BIG=[22,443,40000]
    s=C("terug"); WEB["/web"]=lambda: 200 if G(s,102)["up"] else 502
    s.g(101,"dienst",state={"up":["a"],"naupdate":{"uitval":["app"]}}); s.g(102,"web",state={"up":["a"]}); s.g(103,"poort",state={"up":["a"],"ports":BIG,"naupdate":{"ports":[22,443]}},node="pve2"); s.g(104,"goed",state={"up":["a"]},node="pve2"); s.g(105,"al-stuk",state={"up":["a"],"uitval":["app"]},node="pve3")
    must(s,(101,["service:app"]),(102,[U+"/web"]),(103,["tcp:40000"]),(104,["service:app",U+"/ja"]),(105,["service:app","tcp:22"])); WEB["/ja"]=200; s.pu("run","all","--auto-rollback","--max-failures","9")
    for i,x in((101,"service app draait niet"),(102,"geeft 502"),(103,"poort 40000 luistert niet")): s.t(f"no longer works: back to the snapshot, {x}",s.r(i)=="rolledback" and x in s.j[str(i)]["msg"] and len(s.calls(f"pve{1+(i==103)} pct rollback {i}"))==1 and G(s,i)["up"]==["a"])
    s.t("still works: updated",s.r(104)=="ok" and G(s,104)["up"]==[] and not W(s,"104")); s.t("did not work before either: no way back for that, only a warning",s.r(105)=="ok" and G(s,105)["up"]==[] and "werkte vooraf al niet: service app" in W(s,"105") and not s.calls("rollback 105") and "poort 22" not in W(s,"105"))
    s=C("blijft"); s.g(101,"a",state={"up":["a"],"naupdate":{"uitval":["app"]}}); must(s,(101,["service:app"])); s.pu("run","101"); s.t("without that choice it stays, and needs attention",s.r(101)=="unhealthy" and "werkt niet meer: service app" in W(s,"101") and not s.calls("rollback") and s.rc==1 and "Werkt niet meer sinds de update" in s.out)
    # an own command that fails keeps doing what it did
    s=C("na"); s.g(101,"a"); cfg(s,'[machines.101]\nafter = "exit 3"\nmust_work = ["service:app"]\n'); s.pu("run","101"); s.t("the command afterwards is still its own thing",s.r(101)=="unhealthy" and "achteraf gaf foutcode 3" in W(s,"101") and "werkt niet meer" not in W(s,"101"))
    s=C("vm"); s.g(201,"v",kind="vm",state={"up":["a"],"naupdate":{"uitval":["app"]}}); must(s,(201,["service:app"])); s.pu("run","201","--auto-rollback"); s.t("a virtual machine too",s.r(201)=="rolledback" and len(s.calls("qm rollback 201"))==1)
def k_wait():
    s=C("geduld"); s.g(101,"a",state={"up":["a"],"naupdate":{"straks":{"app":2}}}); must(s,(101,["service:app"])); s.pu("run","101","--auto-rollback"); s.t("it gets time to come up",s.r(101)=="ok" and not s.calls("rollback") and not W(s,"101"))
    s=C("herstart"); s.g(101,"a",state={"up":[],"naboot":{"uitval":["app"]}}); s.g(102,"b",state={"up":[],"naboot":{"straks":{"app":2}}}); must(s,(101,["service:app"]),(102,["service:app"])); s.pu("reboot","101","102","--always")
    s.t("looked at after a restart",s.r(101)=="unhealthy" and "werkt niet meer: service app" in W(s,"101") and s.r(102)=="ok")
    s=C("herstart2"); s.g(101,"a",state={"up":["a"],"naboot":{"uitval":["app"]}}); f=s.d+"/guests/101/var/run"; os.makedirs(f); open(f+"/reboot-required","w").close(); must(s,(101,["service:app"])); s.pu("run","101","--reboot","--auto-rollback"); s.t("updated and restarted: back when it does not come up",s.r(101)=="rolledback" and G(s,101)["up"]==["a"] and s.calls("snapshot 101"))
    s=C("herstart3"); s.g(101,"a",state={"up":["a"],"naupdate":{"uitval":["app"]},"naboot":{"uitval":[]}}); f=s.d+"/guests/101/var/run"; os.makedirs(f); open(f+"/reboot-required","w").close(); must(s,(101,["service:app"])); s.pu("run","101","--reboot","--auto-rollback"); s.t("down until the restart that comes anyway: looked at after it",s.r(101)=="ok" and G(s,101)["up"]==[] and not s.calls("rollback") and not W(s,"101"))
    s=C("wakker"); s.g(101,"a",status="stopped",state={"up":["a"],"straks":{"app":2}}); must(s,(101,["service:app"])); s.pu("run","101","--start-stopped"); s.t("only just turned on: it may still come up",s.r(101)=="ok" and not W(s,"101"))
    s=C("klaar"); s.g(101,"a",state={"up":[]}); must(s,(101,["service:app"])); s.pu("run","101","--snapshot"); s.t("nothing to update: nothing to look at",s.r(101)=="uptodate" and not ran(s,101,"is-active"))
def k_win():
    s=C("win",osid={"301":"mswindows","302":"mswindows","303":"mswindows"}); w=lambda i,**k: s.g(i,f"w{i}","pve2","vm",ostype="win11",state={"win":k})
    w(301,rounds=[["KB1"]],werkt={"service:Spooler":"yes","service:MSSQL$SQL":"yes"},naupdate={"werkt":{"service:MSSQL$SQL":"yes"}}); w(302,rounds=[["KB1"]],werkt={"tcp:1433":"yes"}); w(303,rounds=[["KB1"]],werkt={"tcp:80":"yes"},naupdate={"werkt":{"tcp:80":"?"}})
    must(s,(301,["service:Spooler","service:MSSQL$SQL"]),(302,["tcp:1433","service:Oud"]),(303,["tcp:80"])); s.pu("check","all"); s.t("Windows: a check says what does not work",W(s,"302")=="werkt niet: service Oud draait niet" and not W(s,"301") and G(s,301)["gevraagd"]==["service:Spooler","service:MSSQL$SQL"])
    s.pu("run","all","--auto-rollback"); s.t("Windows: back when it stops working",s.r(301)=="rolledback" and "service Spooler draait niet" in s.j["301"]["msg"] and len(s.calls("pve2 qm rollback 301"))==1); s.t("Windows: what still works is fine",s.r(302)=="ok" and "werkte vooraf al niet: service Oud" in W(s,"302")); s.t("no way to tell afterwards: said, and never a machine back on a guess",s.r(303)=="ok" and W(s,"303")=="niet na te kijken: poort 80" and not s.calls("rollback 303"))
def k_rest():
    s=C("buitenom"); s.g(101,"a",state={"up":[]}); buiten(s); x=B(s,"web"); x["naupdate"]={"uitval":["app"]}; json.dump(x,open(s.d+"/buiten/web/state.json","w")); cfg(s,OFF+'[external]\nweb = "root@10.9.8.7"\ndb = "ik@10.9.8.8"\n[machines."ext:web"]\nmust_work = ["service:app"]\n[machines."ext:db"]\nmust_work = ["service:app", "tcp:22"]\n')
    s.pu("run","external"); s.t("outside Proxmox: attention, there is no way back there",s.r("ext:web")=="unhealthy" and "werkt niet meer: service app" in W(s,"ext:web") and s.r("ext:db")=="ok")
    s=C("ha",osid={"501":"haos"}); s.g(501,"hass","pve2","vm",state={"ha":{"core":"2026.11.3","supervisor":"2026.12.1","os":"16.2","nieuw":{"core":"2026.12.3"}}}); WEB["/ha"]=lambda: 200 if G(s,501)["ha"]["core"]=="2026.11.3" else 500; must(s,(501,[U+"/ha","tcp:8123"]))
    s.pu("check","501"); s.t("Home Assistant: an address, a port cannot be seen there",W(s,"501")=="niet na te kijken: poort 8123"); s.pu("run","501","--auto-rollback"); s.t("Home Assistant: back when the address stops answering",s.r(501)=="rolledback" and "geeft 500" in s.j["501"]["msg"] and G(s,501)["ha"]["core"]=="2026.11.3")
    # apps have a safety net of their own and use it here too
    a=open(H+"/appsrun_test.py").read(); g=globals(); exec(compile(a[a.index("src=open(H+"):a.index("def p_good():")],"appsrun","exec"),g)
    s=C("app"); app(s,101,"alfa","sed -i.bak 's/\"runs\"/\"uitval\": [\"app\"], \"runs\"/' $R/state.json"); must(s,(101,["service:app"]),top='extras = ["apps"]\n'); s.pu("run","101"); s.t("an app that breaks it is put back, once",s.r(101)=="rolledback" and "werkt niet meer: service app" in s.j["101"]["msg"] and V(s,101)=="1.0" and len(s.calls("pct rollback 101"))==1 and NOTE(s)["101"]["demo"]["v"]=="v2.0")
if __name__=="__main__":
    for g in sys.argv[1:] or ["k_rules","k_agent","k_look","k_back","k_wait","k_win","k_rest"]:
        try: globals()[g]()
        except Exception as e: import traceback; traceback.print_exc(); res.append(False); print("  FAIL",g,e)
    print(f"{sum(res)} passed {len(res)-sum(res)} failed")
    if all(res): shutil.rmtree(T)
    sys.exit(not all(res))
