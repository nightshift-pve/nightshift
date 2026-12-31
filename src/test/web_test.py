# Tests the web interface and Checkmk: signing in, 2FA, rights, shielding and content, with a simulated Proxmox API.
import os; os.environ.setdefault("PVU_LANG","nl")
import http.client,http.server,json,os,re,socket,subprocess,sys,threading,time,urllib.parse
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/cluster_test.py").read(); exec(compile(src[:src.index("\ndef s_")].replace("os.path.abspath(__file__)",repr(H+"/x")),"cl","exec"))
KEEP="--laat" in sys.argv
def port():
    with socket.socket() as x: x.bind(("127.0.0.1",0)); return x.getsockname()[1]
PWS={"jan@pve":"goed","piet@pve":"goed","sanne@pve":"goed","vreemd@pve":"goed","zonder@pve":"goed","uit@pve":"goed","root@pam":"goed"}; seen=[]; SSO={"who":{"c-anna":"anna@sso","c-vreemd":"onbekend@sso"}}
class Api(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def out(s,c,d):
        b=json.dumps({"data":d}).encode(); s.send_response(c); s.send_header("Content-Length",str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s): s.out(200,[{"realm":"pam","comment":"Linux PAM","type":"pam"},{"realm":"pve","comment":"Proxmox VE","type":"pve"},{"realm":"sso","type":"openid"}])
    def do_POST(s):
        q=dict(urllib.parse.parse_qsl(s.rfile.read(int(s.headers["Content-Length"])).decode()))
        if s.path.endswith("/openid/auth-url"):      # Proxmox makes the address of the provider, and remembers what it gave out
            if q["realm"]!="sso" or SSO.get("down"): return s.out(500,None)
            SSO["n"]=SSO.get("n",0)+1; SSO["at"]=q["redirect-url"]; return s.out(200,f"https://login.example/authorize?client_id=x&state=st{SSO['n']}&scope=openid")
        if s.path.endswith("/openid/login"):
            u=SSO["who"].get(q["code"]); seen.append(q)
            return s.out(200,{"username":u,"ticket":f"PVE:{u}:vol","cap":{}}) if u and q["redirect-url"]==SSO["at"] and q["state"].startswith("st") else s.out(401,None)
        u=q["username"]; seen.append(q)
        if "tfa-challenge" in q:
            if q["tfa-challenge"]!="PVE:!tfa!{\"totp\"%3Atrue,\"recovery\"%3A[1]}:"+u or q["password"] not in("totp:123456","recovery:aaaa-bbbb"): return s.out(401,None)
            return s.out(200,{"username":u,"ticket":"PVE:"+u+":vol"})
        if q["password"]!=PWS.get(u): return s.out(401,None)
        if u=="zonder@pve": return s.out(200,{"username":u,"ticket":"PVE:"+u+":vol"})
        s.out(200,{"username":u,"NeedTFA":1,"ticket":"PVE:!tfa!{\"totp\"%3Atrue,\"recovery\"%3A[1]}:"+u})
AP,WP=port(),port(); threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1",AP),Api).serve_forever,daemon=True).start()
CFG="user:root@pam:1:0::::::\nuser:jan@pve:1:0:Jan::::\nuser:piet@pve:1:0:::::\nuser:sanne@pve:1:0:::::\nuser:vreemd@pve:1:0:::::\nuser:zonder@pve:1:0:::::\nuser:uit@pve:0:0:::::\ngroup:nightshift-admin:jan@pve:x:\ngroup:nightshift-view:piet@pve,zonder@pve,uit@pve:x:\ngroup:nightshift-operate:sanne@pve:x:\n"
XSS='<img src=x onerror=alert(1)>'
s=Cl("web"); s.g(101,"web01",state={"up":["a","b"]}); s.g(102,"web02","pve2",state={"up":[],"pkgs":["telnet"],"manual":["telnet"]}); s.g(103,"dns01","pve3",state={"up":["a"]},backup=None); s.g(104,"stil","pve2",status="stopped"); s.g(105,"archief","pve3",tags="noupdate"); s.g(106,"oud","pve1",state={"up":[]},backup=24*20)
s.g(210,"firewall","pve2","vm"); c=f"{s.d}/pve/nodes/pve2/qemu-server/210.conf"; x=open(c).read().replace("agent: 1\n",""); open(c,"w").write(x)
s.g(211,"DB.Server","pve2","vm",state={"up":["a"]}); os.makedirs(s.d+"/guests/102/var/run"); open(s.d+"/guests/102/var/run/reboot-required","w").close()
s.g(212,XSS,"pve3",state={"up":[]})
open(s.d+"/pve/user.cfg","w").write(CFG); os.makedirs(s.d+"/etc/systemd/system")
open(s.d+"/etc/systemd/system/nightshift.service","w").write("[Service]\nExecStart=/usr/bin/python3 /usr/local/sbin/nightshift check all host\n"); open(s.d+"/etc/systemd/system/nightshift.timer","w").write("[Timer]\nOnCalendar=06:00\n"); os.makedirs(s.d+"/etc/systemd/system/timers.target.wants"); os.symlink("../nightshift.timer",s.d+"/etc/systemd/system/timers.target.wants/nightshift.timer")
os.makedirs(s.d+"/cmk"); E=dict(s.env(),PVU_PVEPORT=str(AP),PVU_WEBRUN=s.d+"/webrun",PVU_CMK=s.d+"/cmk",PVU_DORUN=s.d+"/dorun",PVU_SBIN=s.d+"/sbin",PATH=H+"/ibin:"+H+"/pbin:"+os.environ["PATH"]); s.env=lambda: E
# Keeping track of backups apart from checks
bj=s.d+"/log/backups.json"
def bk(): s.pu("_backups"); return json.load(open(bj))
b=bk(); s.t("backups known without a check",s.rc==0 and abs(b["101"][0]-(NOW-7200))<5 and b["103"][0]==0 and abs(b["106"][0]-(NOW-20*86400))<5)
n=len(s.calls("extractconfig")); b=bk(); s.t("the same backup not worked out over and over",n and len(s.calls("extractconfig"))==n)
s.c["backups"]["pbs"].append({"volid":"pbs:backup/ct/103/nieuw","vmid":103,"ctime":int(NOW-60),"size":1e9}); s.save(); b=bk(); s.t("new backup seen",abs(b["103"][0]-(NOW-60))<5)
for n in s.c["storages"]: s.c["storages"][n][0]["active"]=0
s.save(); b=bk(); s.t("storage unreachable: what was known stays",abs(b["103"][0]-(NOW-60))<5 and abs(b["101"][0]-(NOW-7200))<5)
for n in s.c["storages"]: s.c["storages"][n][0]["active"]=1
s.c["backups"]["pbs"].pop(); s.save(); b=bk(); s.t("backup gone: none again",b["103"][0]==0); os.unlink(bj)
s.pu("checkmk","show"); s.t("checkmk without a check: CRIT and UNKNOWN, no error",s.rc==0 and '2 "pve-update"' in s.out and '3 "Updates" - nog niet gecontroleerd' in s.out)
s.pu("check","all","host"); s.t("check gives a basis",s.rc in(0,1) and s.r(101)=="ok" and s.j["103"]["backup"]==0)
open(s.d+"/pve/nightshift.toml","w").write('notify = "ntfy:https://ntfy.invalid/geheim-kanaal"\n[checkmk]\nname = "{naam}.klant.nl"\nlower = true\n[checkmk.names]\n"101" = "WEB-EEN"\n')
# --- Checkmk
s.pu("checkmk","show"); o=s.out; blok=lambda n: (re.search(rf"<<<<{re.escape(n)}>>>>\n<<<local:sep\(0\)>>>\n(.*?)<<<<>>>>",o,re.S) or [0,""])[1]
s.t("checkmk: updates, restart, backup",'1 "Updates" updates=2;1 2 updates beschikbaar' in blok("WEB-EEN") and '1 "Herstart"' in blok("web02.klant.nl") and '2 "Backup" - geen backup gevonden' in blok("dns01.klant.nl") and '1 "Backup"' in blok("oud.klant.nl"))
s.t("checkmk: unreadable with a reason, turned off not, name in lower case",'3 "Updates" - niet uit te lezen: guest agent uit' in blok("firewall.klant.nl") and "stil.klant.nl" not in o and blok("db.server.klant.nl") and "tag noupdate" in blok("archief.klant.nl"))
s.t("checkmk: own node as usual, other nodes piggyback",o.startswith('<<<local:sep(0)>>>\n0 "pve-update"') and "<<<<pve2.klant.nl>>>>" in o and "<<<<pve1" not in o)
for i,n,k in((301,"pve2","pve1"),(302,"pve1","pve1")): s.g(i,n,k,state={"up":[]})
s.pu("checkmk","show"); keep,o=o,s.out; s.t("checkmk: a double name hides no other machine",blok("pve2.klant.nl")=='3 "Updates" - deze naam komt vaker voor, zie [checkmk.names] in nightshift.toml\n' and "<<<<pve1.klant.nl" not in o and o.splitlines()[1].startswith('1 "pve-update"') and "pve1.klant.nl" in o.splitlines()[1]); o=keep
for i in(301,302): os.unlink(f"{s.d}/pve/nodes/pve1/lxc/{i}.conf")
s.t("checkmk: every line valid",all(re.fullmatch(r'[0-3] "[\w-]+" (-|\w+=\d+(;\d+)?) [^|\\]*|<<<local:sep\(0\)>>>|<<<<[A-Za-z0-9_.-]*>>>>',l) for l in o.splitlines()))
r=sorted(x for x in os.listdir(s.d+"/log") if x[:2]=="20")[-1]; f=f"{s.d}/log/{r}/state.json"; echt=open(f).read(); st=json.loads(echt)
for j in st["jobs"]:
    if j["key"]=="101": j.update(result="failed",msg='kapot\n<<<<andere>>>>\n0 "Updates" - alles|goed '+XSS,warnings=["service "+XSS+" draait niet"])
json.dump(st,open(f,"w")); s.pu("checkmk","show"); o=s.out; s.t("checkmk: guest cannot add lines of its own","\n<<<<andere" not in o and "\n0 \"Updates\" - alles" not in o and '2 "Updates"' in blok("WEB-EEN"))
st["end"]-=3*86400; [j.update(end=j["end"]-3*86400) for j in st["jobs"] if j["end"]]; json.dump(st,open(f,"w")); s.pu("checkmk","show"); o=s.out; s.t("checkmk: a check that is too old stands out",'2 "pve-update"' in o and '3 "Updates" - laatste controle is 3 dagen geleden' in blok("web02.klant.nl"))
st=json.loads(echt)
for j in st["jobs"]:
    if j["key"]=="101": j.update(result="ok",msg="9"*5000+" updates beschikbaar")
    if j["key"]=="102": j.update(msg=None,warnings=[3])
json.dump(st,open(f,"w")); s.pu("checkmk","show"); o=s.out; s.t("odd data of one guest does not break the rest",s.rc==0 and "updates=999999" in blok("WEB-EEN") and '1 "Updates"' in blok("db.server.klant.nl") and "web02.klant.nl" in o)
open(f,"w").write(echt); s.pu("checkmk","on"); P=s.d+"/cmk/plugins/nightshift"; s.t("checkmk on creates a working plugin",os.access(P,os.X_OK) and subprocess.run([P],env=E,capture_output=True,text=True).stdout.startswith("<<<local")); s.pu("checkmk","off"); s.t("checkmk off",not os.path.exists(P))
s.pu("config"); s.t("config shows checkmk",'"101" = "WEB-EEN"' in s.out and "max_age" in s.out)
# --- web
do=subprocess.Popen([sys.executable,PU,"_do"],env=E,stderr=open(s.d+"/do.err","w")); gate=subprocess.Popen([sys.executable,PU,"_gate"],env=E,stdout=subprocess.DEVNULL,stderr=open(s.d+"/gate.err","w")); web=subprocess.Popen([sys.executable,PU,"_httpd",str(WP)],env=dict(E,PVU_ETC_PVE="/bestaat/niet",PVU_LOG="/bestaat/niet"),stderr=open(s.d+"/web.err","w"))
import atexit; atexit.register(lambda:[x.kill() for x in (gate,web,do) if x.poll() is None])
for _ in range(200):
    if os.path.exists(s.d+"/dorun/do.sock"): break
    time.sleep(.1)
def req(method,path,body=None,key=None,**hd):
    k=http.client.HTTPConnection("127.0.0.1",WP,timeout=30); hh={"Host":f"localhost:{WP}"}
    if body is not None: hh["Content-Type"]="application/json"
    if key: hh["Authorization"]="Bearer "+key
    hh.update({a.replace("_","-"):b for a,b in hd.items()}); k.request(method,path,json.dumps(body) if isinstance(body,(dict,list)) else body,hh); r=k.getresponse(); t=r.read().decode(); k.close(); return r,t
def api(op,sess=None,/,**b): r,t=req("POST","/api/"+op,b,sess); return json.loads(t)
for _ in range(100):
    try:
        if api("realms")["code"]==200: break
    except OSError: pass
    time.sleep(.1)
def inlog(u,realm="pve",code="123456",kind="totp"):
    a=api("login",user=u,realm=realm,password="goed"); return a if a["code"]!=200 else api("code",half=a["half"],code=code,kind=kind)
TT=T; T=lambda n,c: s.t(n,c); s.out=""; s.rc=0
r,t=req("GET","/"); csp=r.headers["Content-Security-Policy"]; n=re.search(r"nonce-([\w-]+)",csp)[1]
T("page with strict security headers","default-src 'none'" in csp and "unsafe" not in csp and csp.endswith("; img-src data:") and "frame-ancestors 'none'" in csp and t.count(n)==2 and "@NONCE@" not in t and r.headers["Cache-Control"]=="no-store"); T("nonce different every time",n not in req("GET","/")[1])
def raw(**hd): k=http.client.HTTPConnection("127.0.0.1",WP,timeout=30); k.request("GET","/",headers={"Host":f"localhost:{WP}",**hd}); r=k.getresponse(); b=r.read(); k.close(); return r.headers["Content-Encoding"],b
import gzip; how,b=raw(**{"Accept-Encoding":"gzip, deflate, br"}); T("large answers go packed, for whoever can unpack them",how=="gzip" and len(b)<len(t)/2 and len(gzip.decompress(b).decode())==len(t) and all(raw(**x)[0] is None for x in({},{"Accept-Encoding":"gzip;q=0, br"})) and "Content-Encoding" not in req("POST","/api/realms",{},Accept_Encoding="gzip")[0].headers)
T("page loads nothing from outside",not re.search(r"https?://(?!\s|localhost|…|scanner\.example\.org/hook|www\.w3\.org/2000/svg|github\.com/nightshift-pve/nightshift|pve\.proxmox\.com/wiki/Upgrade_from_8_to_9\" target)",t) and not re.search(r"\son\w+=|style=\"",t))
T("name or address of the node is fine, rubbish is not",all(req("GET","/",Host=x)[0].status==200 for x in("pve1.lan:8008","10.0.0.1:8008","[fd00::1]:8008")) and all(req("GET","/",Host=x)[0].status==421 for x in("a/b","a b","a@b","")))
def twice(name,a,b):
    k=socket.create_connection(("127.0.0.1",WP),timeout=30); k.sendall(("GET / HTTP/1.1\r\n"+("" if name=="Host" else f"Host: localhost:{WP}\r\n")+f"{name}: {a}\r\n{name}: {b}\r\nConnection: close\r\n\r\n").encode()); r=k.recv(200); k.close(); return r.split()[1]
T("a header that counts, given twice, is refused",[twice(*x) for x in(("Host",f"localhost:{WP}","kwaad.nl"),("Content-Length","0","5"),("Authorization","Bearer a","Bearer b"),("X-Other","a","b"))]==[b"400",b"400",b"400",b"200"])
T("request from another site refused",all(req("POST","/api/realms",{},Origin=x)[0].status==421 for x in("http://kwaad.nl","null","http://localhost:1",f"https://localhost:{WP}",f"http://localhost:{WP}.kwaad.nl")) and req("POST","/api/realms",{},Origin=f"http://localhost:{WP}")[0].status==200)
T("large file only when uploading with a session",req("POST","/api/start",{"x":"a"*70000})[0].status==400 and req("POST","/api/upload",{"x":"a"*70000})[0].status==401 and req("POST","/api/upload",{"x":"a"*70000},"onzin")[0].status==401)
T("not signed in: proper refusal, also for a large file",req("POST","/api/upload",{"x":"a"*3100000},"onzin")[0].status==401)
try: x=req("POST","/api/upload",{"x":"a"*8100000},"onzin")[0].status
except OSError: x=400
T("a file that is too large is not even read",x==400)
T("only json, not too large",req("POST","/api/realms","{}",Content_Type="text/plain")[0].status==400 and req("POST","/api/realms",{"x":"a"*70000})[0].status==400 and req("POST","/api/realms","[1]")[0].status==400)
T("no other paths",all(req("GET",p)[0].status==404 for p in("/../etc/passwd","/api/overview","/x","/?x=1","/web.log")) and req("POST","/api/../x",{})[0].status==404)
T("cluster name on the sign-in page",api("realms")["cluster"]==json.load(open(s.d+"/pve/.members"))["cluster"]["name"]); T("realms: OpenID stands apart",[(x["realm"],x.get("sso",False)) for x in api("realms")["realms"]]==[("pam",False),("pve",False),("sso",True)])
ACTS=["start","stop","queue","task","rollback","cleanup","configset","plan","plandel","tag","checkmkset","notifytest","upload","newer","renew"]; OPS=ACTS+["overview","runs","run","machine","config","planning","access","checkmk","logout"]
T("nothing comes out without a session",all(api(o)["code"]==401 and set(api(o,"onzin"))=={"code","error"} for o in OPS)); T("unknown question",api("rm")["code"]==404 and api("answer")["code"]==404)
z=api("login",user="zonder",realm="pve",password="goed"); T("without 2FA in Proxmox: password is enough",z["code"]==200 and api("overview",z["session"])["role"]==1); z=api("login",user="jan",realm="pve",password="goed"); T("with 2FA in Proxmox: the code first","session" not in z and z["half"]); T("no group: refused",inlog("vreemd")["code"]==403); T("disabled account refused",inlog("uit")["code"]==403)
T("wrong password",api("login",user="jan",realm="pve",password="x")["code"]==401); T("odd user name",all(api("login",user=u,realm="pve",password="goed")["code"]==400 for u in("a:b","a b","","a\nb","a/b")) and api("login",user="jan",realm="pve",password=["x"])["code"]==400)
T("wrong code",inlog("jan",code="000000")["code"]==401); a=api("login",user="jan",realm="pve",password="goed"); [api("code",half=a["half"],code="9999") for _ in range(1)]; T("half signed in gives no access",api("overview",a["half"])["code"]==401)
open(s.d+"/pve/user.cfg","w").write(CFG+"user:anna@sso:1:0:::::\nacl:1:/:anna@sso:PVEAuditor:\n")
a=api("sso",realm="sso"); T("OpenID: off to the provider, and back to this very address",a["code"]==200 and a["url"].startswith("https://login.example/") and a["state"]=="st1" and SSO["at"]==f"http://localhost:{WP}"); T("OpenID: only realms that have it",all(api("sso",realm=r)["code"]==400 for r in("pve","x","",None,["sso"])))
z=api("ssoback",state="st1",code="c-anna"); T("OpenID: signed in with the rights of Proxmox",z["code"]==200 and z["user"]=="anna@sso" and api("overview",z["session"])["role"]==1); T("OpenID: a code works only once",api("ssoback",state="st1",code="c-anna")["code"]==401)
T("OpenID: what did not begin here is refused",api("ssoback",state="st99",code="c-anna")["code"]==401 and not any(q.get("state")=="st99" for q in seen)); a=api("sso",realm="sso"); z=api("ssoback",state=a["state"],code="c-vreemd"); T("OpenID: without rights in Proxmox no entry",z["code"]==403 and "session" not in z)
a=api("sso",realm="sso"); T("OpenID: Proxmox says no",api("ssoback",state=a["state"],code="onzin")["code"]==401 and all(api("ssoback",state=x,code=y)["code"]==400 for x,y in((None,"a"),("a",None),("a b","c"),("a","\n"),("a",["c"])))); SSO["down"]=1; T("OpenID: provider away: said plainly",api("sso",realm="sso")["code"]==503); SSO["down"]=0
T("OpenID: the page comes back with a code",all(req("GET",p)[0].status==200 for p in("/?state=a&code=b","/?code=b&state=a&session_state=c","/?error=access_denied&state=a")) and all(req("GET",p)[0].status==404 for p in("/?code","/x?code=1","/?state=1")))
z=[api("sso",realm="sso") for _ in range(21)]; T("OpenID: begun and left never locks anyone out, the oldest goes",all(x["code"]==200 for x in z) and api("ssoback",state=z[0]["state"],code="c-anna")["code"]==401 and api("ssoback",state=z[1]["state"],code="c-anna")["code"]==200); open(s.d+"/pve/user.cfg","w").write(CFG)
J=inlog("jan"); K=J["session"]; T("signing in with 2FA",J["code"]==200 and J["user"]=="jan@pve"); T("recovery code works too",inlog("jan",code="aaaa-bbbb",kind="recovery")["code"]==200)
a=api("login",user="jan",realm="pve",password="goed"); api("code",half=a["half"],code="123456"); T("sign-in can be used only once",api("code",half=a["half"],code="123456")["code"]==401)
v=api("overview",K); m={x["key"]:x for x in v["machines"]}; z=open(H+"/../web.py").read(); z=z[z.index("def short_os"):z.index("def guess_os")]; so={"re":re}; exec(z,so); so=so["short_os"]; z=open(H+"/../report.py").read(); y=open(H+"/../web/app.js").read(); y=re.search(r"NO=\{(.*?)\}",y)[1]; T("reasons on the screen really exist",len(re.findall(r"'([^']+)':",y))==3 and all('"'+x+'", "' in z for x in re.findall(r"'([^']+)':",y))); T("system name short",[so(x) for x in("Debian GNU/Linux 12 (bookworm)","Ubuntu 24.04.1 LTS","Alpine Linux v3.22","Microsoft Windows Server 2022 Standard","Microsoft Windows Server 2012 R2 Datacenter","Windows 11 Pro",None)]==["Debian 12","Ubuntu 24.04","Alpine 3.22","Server 2022","Server 2012 R2","Windows 11",""]); s.out=str({k:x["sys"] for k,x in m.items()}); T("system name per machine",m["101"]["sys"] and m["101"]["sys"][0].isupper() and m["host:pve1"]["sys"]==""); T("name of the cluster",v["cluster"]=="testcluster"); T("overview is right",m["101"]["s"]=="up" and m["101"]["u"]==2 and m["102"]["s"]=="re" and m["104"]["t"]=="staat uit" and m["210"]["t"]=="guest agent uit" and m["106"]["s"]=="ok" and m["103"]["backup"]==0 and m["host:pve1"]["kind"]=="host" and v["role"]==3 and not v["live"])
R=api("runs",K)["runs"]; q=api("run",K,run=R[0]["run"]); T("history",R[0]["mode"]=="check" and R[0]["by"]=="CLI" and len(q["rows"])==len(s.st["jobs"]) and sum(R[0]["n"].values())==len(q["rows"])); os.makedirs(s.d+"/log/20250101-010101"); json.dump({"mode":"run","start":1735693261,"done":False,"pid":999999,"jobs":[{"key":"101","result":"ok"},{"key":"999","name":"weg"}]},open(s.d+"/log/20250101-010101/state.json","w")); os.makedirs(s.d+"/log/20250101-020202"); open(s.d+"/log/20250101-020202/state.json","w").write("[1")
z=api("runs",K)["runs"]; T("old and broken logs give no error",len(z)==len(R)+1 and not z[-1]["live"] and api("run",K,run="20250101-010101")["code"]==200 and api("machine",K,key="101")["code"]==200 and api("overview",K)["code"]==200)
T("run name is checked",all(api("run",K,run=x)["code"]==404 for x in("../..","20260101-000000",None,["x"])))
d=api("machine",K,key="101"); T("machine with log","resultaat: ok" in d["log"] and d["cmk"]["name"]=="WEB-EEN" and d["past"]); T("machine: odd key",all(api("machine",K,key=x)["code"]==404 for x in("../x","9999",None))); T("machine: explanation when there is no agent","qm set" in str(api("machine",K,key="210")["hint"]))
T("overview knows whether the planning is on",v["plans"]==api("planning",K)["plans"] and v["pause"]==""); T("planning",[(p["id"],p["on"],p["time"],p["days"],p["argv"],p["spec"]["act"],p["spec"]["os"]) for p in api("planning",K)["plans"]]==[(0,True,"06:00",list(range(7)),["check","all","host"],"check",["linux","windows","host"])] and api("planning",K)["tags"][0]["tags"]==["noupdate"]); g=api("config",K); NDEF=69; T("settings with their origin","notify" in g["cluster"] and not g["node"] and set(g["defaults"])==set(g["text"]) and len(g["defaults"])==NDEF)
Q=inlog("piet")["session"]; T("viewer sees no secrets or log","geheim-kanaal" in json.dumps(api("config",K)) and "geheim-kanaal" not in json.dumps(api("config",Q)) and not {"log","people","sessions"}&set(api("access",Q))); T("checkmk screen",len(api("checkmk",Q)["rows"])==len(m))
klok=lambda r: re.sub(r"[\d.]+(?= (?:minuten|uur|dagen) geleden)|age=[\d.]+","T",json.dumps(r))      # the age goes on between two questions
c0=api("checkmk",K); w0=[r["services"][0] for r in c0["rows"] if r["key"]=="101"][0]; c1=api("checkmk",K,draft={"warn":9999,"names":{"101":"nieuw-web"}}); r1=[r for r in c1["rows"] if r["key"]=="101"][0]
T("checkmk: try new rules without saving",w0[0]==1 and r1["services"][0][0]==0 and r1["cmk"]=="nieuw-web" and r1["fixed"]); s.out=""; R0=[c0["rules"],[r["cmk"] for r in c0["rows"]]]
for _ in range(3):      # what is on and which backups there are is looked up again now and then: that may just happen in between
    c2=api("checkmk",K); T0=klok(c2["rows"])==klok(c0["rows"])
    if T0: break
    s.out+="\n".join(f"{x}\n{y}" for x,y in zip(c0["rows"],c2["rows"]) if klok(x)!=klok(y)); api("checkmk",K,draft={"warn":9999}); c0=c2
T("checkmk: and afterwards it is as it was",T0 and [c2["rules"],[r["cmk"] for r in c2["rows"]]]==R0); s.out=""
T("checkmk: wrong rules refused",all(api("checkmk",K,draft=x)["code"]==400 for x in ({"warn":"x"},{"backup":"veel"},{"names":{"101":1}},{"raar":1},[1])))
T("checkmk: restart and backup follow the rules",sum(s[0]==1 for r in api("checkmk",K,draft={"reboot":False})["rows"] for s in r["services"] if s[1]=="Herstart")==0<sum(s[0]==1 for r in c0["rows"] for s in r["services"] if s[1]=="Herstart") and any(s[0]==1 and s[1]=="Backup" for r in api("checkmk",K,draft={"backup":"1m"})["rows"] for s in r["services"]))
T("checkmk: double names marked",all(r["dup"] or not r["services"] for r in api("checkmk",K,draft={"name":"zelfde"})["rows"]) and not any(r["dup"] for r in api("checkmk",K,draft={"name":"{naam}-{nummer}"})["rows"]))
G=s.d+"/log/checkmk.gezien"; T("checkmk: collected by the agent earlier",c0["seen"]); os.unlink(G); T("checkmk: seen only once the agent comes",api("checkmk",K)["seen"] is None); s.pu("checkmk","show"); T("checkmk: looking yourself does not count",api("checkmk",K)["seen"] is None)
s.pu("checkmk","on"); subprocess.run([P],env=E,capture_output=True); c2=api("checkmk",K); T("checkmk: collection by the agent visible",c2["on"] and c2["seen"] and time.time()-c2["seen"]<30 and c2["last"]); s.pu("checkmk","off")
acc=api("access",K); T("log records everything",any("verkeerde 2FA" in x["what"] and x["bad"] for x in acc["log"]) and any(x["who"]=="zonder@pve" and x["what"]=="aangemeld zonder 2FA" for x in acc["log"]) and "goed" not in {x["what"] for x in acc["log"]} and "password" not in json.dumps(acc)); W=open(s.d+"/log/web.log").read(); T("log readable only for root",os.stat(s.d+"/log/web.log").st_mode&0o77==0 and "123456" not in W); T("socket shielded",os.stat(s.d+"/webrun/gate.sock").st_mode&0o77==0)
open(s.d+"/pve/user.cfg","w").write(CFG.replace("view:piet@pve,","view:")); T("revoked rights work at once",api("overview",Q)["code"]==401); open(s.d+"/pve/user.cfg","w").write(CFG); T("and the session is really gone then",api("overview",Q)["code"]==401)
# --- operating
if not KEEP:
    JK=inlog("jan")["session"]; PK=api("login",user="zonder",realm="pve",password="goed")["session"]
    open(s.d+"/pve/user.cfg","w").write(CFG.replace("operate:sanne@pve","operate:piet@pve").replace("view:piet@pve,","view:")); UK=inlog("piet")["session"]
    SP=lambda act,**k: dict({"act":act,"pick":[],"os":[],"nodes":[],"flags":[],"remove":[],"parallel":None},**k); toml=s.d+"/pve/nightshift.toml"; con=lambda i,n,k="lxc": open(f"{s.d}/pve/nodes/{n}/{k}/{i}.conf").read(); runs=lambda: len([x for x in os.listdir(s.d+"/log") if x[:2]=="20"])
    def klaar(k):
        for _ in range(400):
            v=api("overview",k)
            if not v["live"] and not v["other"] and not os.path.exists(s.d+"/pve/pve-update.lock"): return v
            time.sleep(.1)
    plain=api
    def api(op,sess=None,/,**b):        # the background service may just be looking at a machine: a start is then refused, so try again in a moment
        for _ in range(120):
            a=plain(op,sess,**b)
            if op!="start" or "er loopt al een run" not in str(a.get("error")): break
            time.sleep(.5)
        return a
    n=runs(); T("viewer may change nothing",all(api(o,PK,spec=SP("check",os=["linux"]),key="101",tag="last",on=True)["code"]==403 for o in ACTS) and runs()==n)
    nee=[("start",{"spec":SP("run",pick=["host:pve1"])}),("start",{"spec":SP("run",os=["linux","host"])}),("start",{"spec":SP("remove",pick=["101"],remove=["salt"])}),("start",{"spec":SP("run",pick=["101"],remove=["salt"])}),("stop",{"force":True}),("rollback",{"key":"101"}),("cleanup",{}),("configset",{"values":{"parallel":9}}),("plan",{"days":[1],"time":"01:00","spec":SP("run",os=["linux"])}),("plandel",{"id":0}),("tag",{"key":"101","tag":"last","on":True}),("checkmkset",{"on":True}),("notifytest",{}),("upload",{"file":"x"})]
    T("operator may not manage",all(api(o,UK,**b)["code"]==403 for o,b in nee) and runs()==n and "parallel = 9" not in open(toml).read())
    fout=[SP("rm",os=["linux"]),SP("run"),SP("run",pick=["--hack"]),SP("run",pick=["101;id"]),SP("run",pick=["9999"]),SP("run",pick="101"),SP("run",pick=[["101"]]),SP("run",os=["linux"],nodes=["pve9"]),SP("run",os=["linux"],flags=["--force"]),SP("run",os=["linux"],parallel="2"),SP("run",os=["linux"],parallel=True),SP("run",os=["linux"],parallel=99),SP("reboot",os=["host"]),SP("remove",pick=["101"]),SP("remove",pick=["101"],remove=["bash"]),None,[],"x",{}]
    T("nonsense is refused and starts nothing",all(api("start",JK,spec=x)["code"] in(400,403) for x in fout) and runs()==n and not os.path.exists(s.d+"/systemd-run.log"))
    def rauw(d,p=s.d+"/dorun/do.sock"):
        c=socket.socket(socket.AF_UNIX); c.connect(p); c.sendall((json.dumps(d) if not isinstance(d,str) else d).encode()+b"\n"); return json.loads(c.makefile().readline())
    T("executing part checks once more itself",rauw({"op":"configset","user":"piet@pve","values":{"parallel":9}})["code"]==403 and rauw({"op":"start","user":"niemand@pve","spec":SP("check",os=["linux"])})["code"]==403 and rauw({"op":"answer","user":"jan@pve"})["code"]==404 and rauw("[1")["code"]>=400 and os.stat(s.d+"/dorun/do.sock").st_mode&0o77==0)
    a=api("start",UK,spec=SP("run",pick=["101"],flags=["snapshot"]),user="root@pam"); v=klaar(UK); m={x["key"]:x for x in v["machines"]}; r0=api("runs",UK)["runs"][0]; s.out=str((a,r0)); T("updating really works, under its own name",a["code"]==200 and r0["run"]==a["run"] and r0["by"]=="piet@pve" and r0["label"]=="web01" and m["101"]["s"]=="ok" and m["101"]["snap"] and "pveupd-" in con(101,"pve1") and json.load(open(s.d+"/guests/101/state.json"))["up"]==[])
    T("other machines are left alone",json.load(open(s.d+"/guests/103/state.json"))["up"]==["a"] and json.load(open(s.d+"/guests/211/state.json"))["up"]==["a"])
    json.dump({"101":{"ost":"debian"},"102":{"ost":"win11"}},open(s.d+"/log/domein.json","w")); T("a domain controller: the page says what going back does, in the language of the reader","with Samba" in api("machine",JK,key="101")["care"] and api("machine",JK,key="102")["care"]==""); os.remove(s.d+"/log/domein.json")
    sn=api("machine",JK,key="101")["row"]["snapname"]; T("roll back only to the snapshot shown",all(api("rollback",JK,key="101",snap=x)["code"]==409 for x in(None,"pveupd-20200101-000000","--from-backup"))); a=api("rollback",JK,key="101",snap=sn); 
    for _ in range(300):
        z=api("task",JK,task=a.get("task"))
        if not z.get("busy"): break
        time.sleep(.1)
    s.out=str((a,z)); T("rolling back works",z.get("good") and json.load(open(s.d+"/guests/101/state.json"))["up"]==["a","b"]); T("unknown task",api("task",JK,task="../x")["code"]==404 and api("rollback",JK,key="host:pve1")["code"]==404)
    a=api("start",UK,spec=SP("reboot",os=["linux"])); klaar(UK); s.out=str(a); T("restarting only touches what has to",a["code"]==200 and json.load(open(s.d+"/guests/102/state.json")).get("reboots")==1 and not json.load(open(s.d+"/guests/103/state.json")).get("reboots"))
    RB=lambda i: json.load(open(f"{s.d}/guests/{i}/state.json")).get("reboots",0); n103=RB("103"); n102=RB("102")
    a=api("start",UK,spec=SP("reboot",pick=["102","103"],also=["103"])); klaar(UK); s.out=str(a); T("restarting: added by hand goes even if not needed",a["code"]==200 and RB("103")==n103+1 and RB("102")==n102)
    a=api("start",UK,spec=SP("check",os=["linux"],skip=["102"])); klaar(UK); b=json.load(open(f"{s.d}/log/{a['run']}/state.json")); K={j["key"] for j in b["jobs"]}; s.out=str((a,K)); T("group without the machine taken out","102" not in K and "103" in K and "zonder" in str(b.get("label") or json.load(open(f"{s.d}/log/{a['run']}/plan.json"))["label"]))
    T("adding: no detour around hosts or nonsense",api("start",UK,spec=SP("run",os=["linux"],also=["host:pve1"]))["code"]==403 and api("start",JK,spec=SP("reboot",os=["linux"],also=["host:pve1"]))["code"]==400 and all(api("start",JK,spec=SP("run",os=["linux"],**{w:x}))["code"]==400 for w in("also","skip") for x in(["--hack"],["9999"],"101",[["101"]])) and api("plan",JK,days=[1],time="01:00",spec=SP("run",os=["linux"],skip=["101"]))["code"]==400)
    x=json.load(open(s.d+"/guests/103/state.json")); json.dump(dict(x,slow=4),open(s.d+"/guests/103/state.json","w")); a=api("start",JK,spec=SP("run",os=["linux"],flags=["with_backup"])); klaar(JK); b=json.load(open(f"{s.d}/log/{a['run']}/state.json")); s.out=str(b["jobs"])[:3000]; T("only with a fresh backup",[j["result"] for j in b["jobs"] if j["key"] in("103","106")]==["skipped"]*2 and "geen verse backup" in s.out)
    import fcntl
    z=[None,None]; tt=[threading.Thread(target=lambda i=i:z.__setitem__(i,api("start",JK,spec=SP("check",os=["linux"])))) for i in(0,1)]; [x.start() for x in tt]; [x.join() for x in tt]; klaar(JK); s.out=str(z); T("two at once: one starts, the other gets an explanation or follows",any(x["code"]==200 for x in z) and all(x["code"]==200 or "run" in x["error"] for x in z))
    open(s.d+"/norun","w").close(); z=api("start",JK,spec=SP("check",os=["linux"])); os.unlink(s.d+"/norun"); T("starting fails: clear error",z["code"]==500 and "systemd" in z["error"]); z=api("stop",UK); T("stopping without a run: explanation",z["code"]==409 and z["error"])
    # settings
    open(toml,"w").write('# mijn uitleg\nparallel = 2   # rustig\nnotify = "mail:a@b.nl"\n\n[checkmk]\nlower = true\n\n[checkmk.names]\n"101" = "WEB-EEN"\n\n[ssh]   # zonder agent\n"120" = "root@10.0.0.5"\n')
    z=api("configset",JK,scope="cluster",values={"parallel":4,"snapshot":True,"notify":None}); t=open(toml).read(); s.out=t; T("settings saved, comments stay",z["code"]==200 and t.startswith("# mijn uitleg\nparallel = 4\nsnapshot = true\n") and "notify" not in t and '[ssh]   # zonder agent\n"120"' in t and '"101" = "WEB-EEN"' in t and "notify" in open(toml+".vorige").read())
    z=api("configset",JK,scope="cluster",values={"checkmk":{"lower":False,"warn":5,"names":{"101":'X"]\\é',"102":"b"}}}); g=api("config",JK); s.out=open(toml).read(); T("tables and odd characters come back whole",z["code"]==200 and g["cluster"]["checkmk"]=={"warn":5,"names":{"101":'X"]\\é',"102":"b"}} and g["cluster"]["ssh"]=={"120":"root@10.0.0.5"} and s.out.count("[checkmk]")==1)
    was=open(toml).read(); kwaad=[{"parallel":0},{"parallel":"4"},{"parallel":True},{"onzin":1},{"__class__":1},{},[],{"timeout":"x"},{"ssh":{"1":"-oProxyCommand=id"}},{"ssh":{"1":"a@b c"}},{"ssh":{"1":3}},{"ssh":{"1":"root@pve2"}},{"ssh":{"1":"root@10.0.0.2"}},{"ssh":{"1":"127.0.0.1"}},{"ssh":{"1":"root@localhost"}},{"ssh":{"1":"root@[::1]"}},{"ssh":{"1":"root@2130706433"}},{"pause":"morgen"},{"pause":"2027-01-02..2026-12-24"},{"backup_storage":"--x"},{"notify":"mail:a\nb"},{"no_safety_net":"x"},{"remove":["bash"]},{"extras":[[1]]},{"checkmk":{"warn":"x"}},{"checkmk":{"names":{"101":["x"]}}}]
    z=[(x,api("configset",JK,scope="cluster",values=x)) for x in kwaad]; s.out="\n".join(str(x) for x in z if x[1]["code"]!=400); T("wrong settings: nothing saved",not s.out and open(toml).read()==was)
    was0=open(toml).read(); open(toml,"w").write('# head\nparallel = 4   # NAS\nextras = [\n  "docker",   # media\n]\n\n# mail\n[mail]\nvia = "host"\n\n# rules\n[checkmk]\nlower = true\n[external]\nnas = "root@10.8.8.8"\n')
    for v in({"parallel":5},{"mail":{"via":"auto","from":"a@b.nl"}},{"retries":2},{"extras":["apps"]}): api("configset",JK,scope="cluster",values=v)
    s.out=x=open(toml).read(); T("saving a setting leaves the comments",all(c in x for c in("# head","# mail\n","# rules\n[checkmk]")) and "retries = 2" in x and 'extras = ["apps"]' in x)
    # an old tab: what somebody was looking at goes along, and what changed since is not written over
    keep=open(toml).read(); put=lambda t: open(toml,"w").write(t); have=lambda: api("config",JK)["cluster"]; old=lambda v,was: (lambda z: (z["code"],bool(z.get("changed"))))(api("configset",JK,scope="cluster",values=v,was=was)); pz="2026-01-01..2030-01-01 storage broken"
    put(f'pause = "{pz}"\nparallel = 3\n\n[round]\nweek = 2\napprove = true\n\n[mail]\nserver = "a.nl"\n\n[machines.101]\nfstrim = true\n'); a=(old({"pause":None},{"pause":None}),old({"round":{"week":4}},{"round":{"week":2}}),old({"machines":{"102":{"fstrim":True}}},{"machines":None})); z=api("mailset",JK,mail={"server":"b.nl","via":"server"},was={"mail":None}); b=have(); s.out=str((a,z,b)); T("an old tab: refused, and nothing is written over",a==((409,True),)*3 and z["code"]==409 and z.get("changed") is True and b["pause"]==pz and b["round"]=={"week":2,"approve":True} and b["mail"]=={"server":"a.nl"} and "102" not in b["machines"])
    a=(old({"parallel":5},{"parallel":3}),old({"round":{"week":4}},{"round":{"week":2,"approve":True,"mail":"end"}}),old({"pause":pz},{"pause":None}),old({"retries":4},{"retries":3})); b=have(); s.out=str((a,b)); T("who saw it as it is may change it, also when it is written in another way",a==((200,False),)*4 and b["parallel"]==5 and b["round"]=={"week":4} and b["retries"]==4)
    z=api("configset",JK,scope="cluster",values={"pause":None}); s.out=str(z); T("without what was seen, as from the API: simply saved",z["code"]==200 and "pause" not in have())
    put('parallel = "x"\n'); a=old({"parallel":3},{"parallel":None}); s.out=str(a); T("a value that is not right can still be repaired on the page",a==(200,False) and have()=={"parallel":3})
    put('[round]\ntest_days = 1\nweek = 2\n'); a=old({"test_days":3},{"test_days":1}); s.out=str(a); T("the days of the test group, from when they were in the round",a==(200,False) and have()["test_days"]==3); put(keep)
    os.chmod(s.d+"/pve",0o555); a=api("configset",JK,scope="cluster",values={"parallel":7}); b=api("mailset",JK,mail={"via":"host"}); os.chmod(s.d+"/pve",0o755); s.out=str((a,b)); T("no quorum: saving says why",os.geteuid()==0 or all(z["code"]==409 and "niet te bewaren" in z["error"] for z in(a,b)))
    api("tag",JK,keys=["ext:nas"],tag="canary",on=True); s.out=str(api("access",JK)["log"][0]); T("log names a machine outside Proxmox","(None)" not in s.out and "nas (ext:nas)" in s.out); open(toml,"w").write(was0)
    z=api("configset",JK,scope="node",values={"parallel":1}); T("only this node",z["code"]==200 and open(s.d+"/etc/nightshift.toml").read().endswith("parallel = 1\n") and open(toml).read()==was and api("overview",JK)["cfg"]["parallel"]==1)
    T("a mistake for other nodes is refused too",api("configset",JK,scope="cluster",values={"parallel":0})["code"]==400); T("operator sees no ssh addresses","10.0.0.5" not in json.dumps(api("config",UK)) and "10.0.0.5" in json.dumps(api("config",JK)))
    open(toml,"w").write('[checkmk]\nwarn=1\n[ checkmk . names ]\n1 = "a"\n[ssh]\n1="root@x"\n'); z=api("configset",JK,scope="cluster",values={"checkmk":{"warn":2},"parallel":3}); g=api("config",JK)["cluster"]; s.out=open(toml).read(); T("unusually formatted file goes well too",z["code"]==200 and g=={"checkmk":{"warn":2},"parallel":3,"ssh":{"1":"root@x"}})
    # software, exceptions per machine and own commands
    z=api("software",UK); W1=[x["id"] for x in z.get("rows",[])]; s.out=str(z)[:600]; T("software: list of all machines with rules",z["code"]==200 and z["seen"]>=4 and W1 and set(z["rules"])=={"remove","hold","ensure"} and all(set(x)=={"id","own","on","as","fix"} and x["on"] for x in z["rows"]))
    z=api("plan",JK,days=[2],time="03:00",spec=SP("run",os=["linux"],flags=["security"])); q=api("planning",JK)["plans"][-1]; s.out=str((z,q)); T("schedule with security updates only",z["code"]==200 and "--security-only" in q["argv"] and q["spec"]["flags"]==["security"] and api("plandel",JK,id=q["id"])["code"]==200)
    z=api("configset",JK,scope="cluster",values={"remove":["zabbix-agent"],"hold":["nginx*"],"ensure":["htop"],"machines":{"101":{"autoremove":False,"hold":["mariadb-server"]}}}); g=api("config",UK)["cluster"]; s.out=str((z,g)); T("software and exception per machine saved",z["code"]==200 and g["remove"]==["zabbix-agent"] and g["machines"]=={"101":{"autoremove":False,"hold":["mariadb-server"]}} and api("software",JK)["rules"]["hold"]==["nginx*"])
    was=open(toml).read(); kwaad=[{"remove":["openssh-server"]},{"remove":["a b"]},{"remove":["$(id)"]},{"hold":["-x"]},{"ensure":["ngin*"]},{"machines":{"101":{"parallel":3}}},{"machines":{"101":{"autoremove":"ja"}}},{"machines":{"101":{"remove":["bash"]}}},{"machines":{"101":3}},{"machines":{"x y":{"autoremove":True}}},{"test_days":-1}]
    z=[(x,api("configset",JK,scope="cluster",values=x)) for x in kwaad]; s.out="\n".join(str(x) for x in z if x[1]["code"]!=400); T("wrong software or exception: nothing saved",not s.out and open(toml).read()==was)
    RK=inlog("root","pam")["session"]
    zs=[api("configset",JK,scope=c,values=v)["code"] for c,v in(("cluster",{"before":"id"}),("node",{"after":"id"}),("cluster",{"machines":{"101":{"before":"id"}}}))]; z=api("configset",RK,scope="cluster",values={"before":"echo geheim-een","machines":{"101":{"after":"echo geheim-twee","autoremove":False}}}); s.out=str((zs,z)); T("own command: only root@pam",zs==[403]*3 and z["code"]==200)
    zs=[api("configset",JK,scope="cluster",values=v)["code"] for v in({"before":None},{"machines":None},{"machines":{"101":{"autoremove":False}}})]; z=api("configset",JK,scope="cluster",values={"machines":{"101":{"after":"echo geheim-twee","autoremove":True}}}); s.out=str((zs,z)); T("removing an own command too, the rest around it is fine",zs==[403]*3 and z["code"]==200)
    T("operator does not see own commands","geheim" not in json.dumps(api("config",UK)) and "geheim-twee" in json.dumps(api("config",JK)))
    zs=[api("start",JK,spec=SP("remove",pick=["101"],remove=r))["code"] for r in(["openssh-server"],["a;b"],["-x"],"salt",[1],["x"]*51)]; s.out=str(zs); T("removing: only valid and unprotected names",zs==[400]*6)
    was=open(toml).read(); open(toml,"w").write("# x\n[round]\ntest_days = 6\nweek = 2\n"); c=api("config",RK); s.out=str(c)[:900]; ok1=c["cluster"].get("test_days")==6 and "test_days" not in c["cluster"]["round"]
    a=api("configset",RK,scope="cluster",values={"round":{"week":4}}); x=open(toml).read(); s.out=str(a)+x; ok2=x.count("test_days")==1 and x.index("test_days = 6")<x.index("[round]") and "week = 4" in x
    open(toml,"w").write("[round]\ntest_days = 6\nweek = 2\n"); a=api("configset",RK,scope="cluster",values={"test_days":1}); x=open(toml).read(); s.out+=str(a)+x; T("one value for the test group, the old one moves when saved",ok1 and ok2 and x.count("test_days")==1 and "test_days = 1" in x and "week = 2" in x and api("round",RK)["set"]["test_days"]==1)
    open(toml,"w").write(was)
    api("configset",RK,scope="cluster",values={k:None for k in("before","machines","remove","hold","ensure")}); v=api("overview",JK); s.out=str(v["machines"][1]); T("overview has messages and security per machine",all(isinstance(x["notes"],list) and "sec" in x and "later" in x for x in v["machines"]) and "test_days" in v["cfg"])
    # planning
    U=s.d+"/etc/systemd/system/"; z=api("plan",JK,days=[0,4],time="22:15",spec=SP("run",os=["linux","host"],nodes=["pve2"],flags=["reboot","with_backup"],parallel=3)); q=[p for p in api("planning",JK)["plans"] if p["id"]==1]; s.out=str((z,q)); T("schedule saved and read back",z["code"]==200 and "OnCalendar=Mon,Fri *-*-* 22:15" in open(U+"nightshift-plan-1.timer").read() and q[0]["argv"][:4]==["run","node:pve2","host:pve2","--not"] and q[0]["days"]==[0,4] and q[0]["on"] and q[0]["spec"]["os"]==["linux","host"] and sorted(q[0]["spec"]["flags"])==["reboot","with_backup"] and q[0]["spec"]["parallel"]==3)
    z=api("plan",JK,id=1,on=False,days=[0,4],time="22:15",spec=q[0]["spec"]); T("schedule off and on again",z["code"]==200 and not api("planning",JK)["plans"][1]["on"] and api("plan",JK,id=1,on=True,days=[6],time="09:00",spec=q[0]["spec"])["code"]==200 and api("planning",JK)["plans"][1]["days"]==[6])
    T("nonsense in the planning refused",all(api("plan",JK,**dict({"days":[1],"time":"01:00","spec":SP("run",os=["linux"])},**x))["code"] in(400,404) for x in({"days":[]},{"days":[7]},{"days":[True]},{"days":"x"},{"time":"25:00"},{"time":"01:00\nExec=x"},{"id":77},{"id":"../x"},{"spec":SP("run",pick=["101"])},{"spec":SP("repair",os=["linux"])},{"spec":None})) and len(api("planning",JK)["plans"])==2)
    s.pu("timer"); T("command line shows all schedules",s.rc==0 and "06:00" in s.out and "09:00" in s.out and "zo" in s.out); s.rc=0
    s.pu("timer","03:00","run","101","102"); p=next(x for x in api("planning",JK)["plans"] if x["argv"]==["run","101","102"]); s.out=str(p); T("own command line planning stays what it is",p["spec"] is None and p["id"] and api("plan",JK,id=p["id"],on=True,days=[2],time="04:00",spec=None)["code"]==200 and any(x["argv"]==["run","101","102"] and x["time"]=="04:00" for x in api("planning",JK)["plans"])); api("plandel",JK,id=p["id"])
    z=api("plan",JK,days=[1],time="02:00",spec=SP("run",os=["linux"],flags=["snapshot","auto_rollback","extras","start_stopped"],until="05:00")); q=api("planning",JK)["plans"][-1]; s.out=str((z,q)); T("schedule with all options and end time",z["code"]==200 and q["spec"] and q["spec"]["until"]=="05:00" and len(q["spec"]["flags"])==4 and q["argv"][-2:]==["--until","05:00"]); api("plandel",JK,id=q["id"])
    T("odd end time refused",api("plan",JK,days=[1],time="02:00",spec=SP("run",os=["linux"],until="05:00 --x"))["code"]==400)
    L=s.d+"/pve/pve-update.lock"; [time.sleep(.2) for _ in range(100) if os.path.exists(L)]; os.makedirs(L); json.dump({"node":"pve1","pid":999999,"run":"oud"},open(L+"/owner","w")); a=api("overview",JK)["other"]; json.dump({"node":"pve2","pid":1,"run":"oud"},open(L+"/owner","w")); b=api("overview",JK)["other"]; s.out=str((a,b)); T("lock of a run that was broken off does not count as active",a is None and b=={"node":"pve2","run":"oud","gone":False}); shutil.rmtree(L)
    os.rename(s.d+"/pve/.members",s.d+"/m"); os.rename(s.d+"/pve/user.cfg",s.d+"/u"); a=api("overview",JK)["code"]; os.rename(s.d+"/m",s.d+"/pve/.members"); os.rename(s.d+"/u",s.d+"/pve/user.cfg"); s.out=str(a); T("/etc/pve away for a moment: nobody signed out",a==503 and api("overview",JK)["code"]==200)
    R=api("runs",JK)["runs"]; old=next(r["run"] for r in reversed(R) if any(x["key"]=="101" for x in api("run",JK,run=r["run"])["rows"])); a=api("machine",JK,key="101",run=old); s.out=str(a["last"]); T("log of an earlier run",a["code"]==200 and a["last"]["run"]==old and api("machine",JK,key="101",run="../x")["code"]==404)
    T("schedule gone",api("plandel",JK,id=1)["code"]==200 and not os.path.exists(U+"nightshift-plan-1.timer") and api("plandel",JK,id=1)["code"]==404)
    d=time.strftime("%Y-%m-%d"); api("configset",JK,scope="cluster",values={"pause":f"{d}..{d}"}); eigen=lambda: len([x for x in os.listdir(s.d+"/log") if x[:2]=="20" and os.path.exists(f"{s.d}/log/{x}/plan.json") and json.load(open(f"{s.d}/log/{x}/plan.json")).get("by")!="Nightshift"]); klaar(JK); n=eigen(); e=dict(E,INVOCATION_ID="1"); z=subprocess.run([sys.executable,PU,"run","101"],env=e,capture_output=True,text=True,stdin=subprocess.DEVNULL); s.out=z.stdout+z.stderr; T("rest period: planning does nothing",z.returncode==0 and "Rustperiode" in z.stdout and eigen()==n); a=api("start",UK,spec=SP("check",pick=["101"]),queue=True); klaar(UK); s.out=str(a); T("starting by hand is possible then",a["code"]==200)
    M=lambda k: next(x for x in api("overview",JK)["machines"] if x["key"]==k)
    for _ in range(100):
        if os.path.exists(bj): break
        time.sleep(.1)
    T("web interface keeps track of backups itself",os.path.exists(bj))
    json.dump({"103":[NOW-30,"x","dns01",time.time()+9],"106":[5,"x","oud",1],"101":"kapot"},open(bj,"w")); a=[M(k)["backup"] for k in("103","106")]; s.out=str(a); T("newest data counts, old and broken does not",a[0]==NOW-30 and abs(a[1]-(NOW-20*86400))<5)
    nd=lambda: {x["name"]:x for x in api("overview",JK)["nodes"]}; rr=s.d+"/pve/.rrd"; a=nd(); T("hosts without measurements: simply without",a["pve1"]["ip"] and "cpu" not in a["pve1"])
    s.c["versie"]="9.1.4"; s.save(); s.pu("_backups"); nu=int(time.time())
    open(rr,"w").write(f"pve-node-9.0/pve1:7200::{nu}:0.5:32:0.123:0:1000:610:0:0:2000:1820:1:1:5:0:0:0:0:0:0\npve2-node/pve2:90000:c:{nu}:0.5:8:U:0:1000:610:0:0:2000:1820:1:1\npve2-node/pve3:90000:c:{nu-900}:0.5:8:0.5:0:1000:610:0:0:2000:1820:1:1\npve2-vm/101:9:9\nrommel\n:\n")
    a=nd(); s.out=str(a); T("host: version, load and uptime",[a["pve1"].get(k) for k in("v","up","cpu","mem","disk")]==["9.1.4",7200,12,61,91]); T("host: unknown or old measurement not shown","cpu" not in a["pve2"] and "cpu" not in a["pve3"] and a["pve3"]["v"]=="9.1.4")
    open(s.d+"/log/hosts.json","w").write("[1"); T("host: unreadable version file breaks nothing",api("overview",JK)["code"]==200 and "v" not in nd()["pve1"]); os.unlink(rr)
    open(bj,"w").write("{"); T("unreadable file breaks nothing",api("overview",JK)["code"]==200); os.unlink(bj)
    c=f"{s.d}/pve/nodes/pve3/lxc/103.conf"; x=open(c).read(); open(c,"w").write(x+f"\n[voor-upgrade]\nostype: debian\nsnaptime: {int(NOW-500)}\n\n[half]\nsnapstate: prepare\nsnaptime: {int(NOW)}\n\n[vzdump]\nsnaptime: {int(NOW)}\n"); a=M("103"); d=api("machine",JK,key="103"); s.out=str((a,d["ownsnaps"])); T("own snapshot counts, half-finished and temporary ones do not",a["snap"]==int(NOW-500) and d["ownsnaps"]==[["voor-upgrade",int(NOW-500)]] and d["snaps"]==[] and api("rollback",JK,key="103",snap="voor-upgrade")["code"]==409); open(c,"w").write(x)
    api("configset",JK,scope="cluster",values={"follow_up":False})      # otherwise the background service recognises it before the test does
    s.g(220,"apparaat","pve2","vm"); c=f"{s.d}/pve/nodes/pve2/qemu-server/220.conf"; x=open(c).read(); open(c,"w").write("\n".join(l for l in x.splitlines() if not l.startswith("ostype"))+"\nostype: other\n")
    def pu(*a):         # the background service may just be looking at the new machine; then wait for that
        for _ in range(60):
            s.pu(*a)
            if "loopt al een run" not in s.out: return
            time.sleep(1)
    for sp in(SP("run",os=["linux"],nodes=["pve2"]),SP("run",os=["linux","windows"]),SP("reboot",os=["linux","windows"],nodes=["pve2"])):
        api("plan",JK,days=[1],time="01:00",spec=sp); p=api("planning",JK)["plans"][-1]; pu("check",*p["argv"][1:]); s.j={j["key"]:j for j in json.load(open(sorted(__import__("glob").glob(s.d+"/log/20*/state.json"))[-1]))["jobs"]}; T("schedule touches no unknown system: "+" ".join(p["argv"]),p["spec"]=={**sp,"until":None} and "220" not in s.j and "101" in s.j or (sp["nodes"] and "102" in s.j and "220" not in s.j)); api("plandel",JK,id=p["id"])
    api("configset",JK,scope="cluster",values={"follow_up":None}); os.unlink(c); c=f"{s.d}/pve/nodes/pve1/lxc/106.conf"; x=open(c).read(); open(c,"w").write(x+"\n[pveupd-99999999-999999]\nostype: debian\n"); a=[api("overview",JK),api("machine",JK,key="106"),api("checkmk",JK)]; pu("cleanup"); T("odd snapshot name of one guest breaks nothing",all(x["code"]==200 for x in a) and s.rc==0); open(c,"w").write(x)
    a=api("start",JK,spec=SP("check",os=["linux"])); T("stop only the run shown",api("stop",JK,force=True,run="20200101-000000")["code"]==409 and api("stop",JK,force=True)["code"]==409); z=api("stop",UK,run=a["run"]); s.out=str((a,z)); T("ordinary stopping works",z["code"] in(200,409)); klaar(JK)
    n=len(open(s.d+"/log/web.log").read().splitlines()); [api("start",PK,spec=SP("check",os=["linux"])) for _ in range(30)]; T("repeated refusal does not fill the log",len(open(s.d+"/log/web.log").read().splitlines())<=n+1)
    for _ in range(9):      # refused before the file is in: the connection may be closed by then
        try: a=api("upload",JK,file="x"); break
        except OSError: a={"code":0}
    T("managing may not place a new version, only root",a["code"]==403)
    # tags, checkmk, log
    a=api("tag",JK,key="105",tag="last",on=True); b=con(105,"pve3"); api("tag",JK,key="105",tag="noupdate",on=False); c=con(105,"pve3"); api("tag",JK,key="105",tag="last",on=False); T("fixed rules through tags, other tags stay",a["code"]==200 and "tags: noupdate;last" in b and "tags: last\n" in c and "tags:" not in con(105,"pve3") and api("tag",JK,key="105",tag="x;y",on=True)["code"]==400)
    T("Checkmk on and off",api("checkmkset",JK,on=True)["code"]==200 and os.path.exists(P) and api("checkmkset",JK,on=False)["code"]==200 and not os.path.exists(P))
    L=api("access",JK)["log"]; W=[(x["who"],x["what"],x["bad"]) for x in L]; s.out="\n".join(map(str,W[:60])); T("log: who did what, and what was refused",("piet@pve","bijwerken: web01",False) in [(a,b,bool(c)) for a,b,c in W] and any(a=="zonder@pve" and "geweigerd" in b and c for a,b,c in W) and any("instellingen aangepast" in b for a,b,c in W))
    os.kill(do.pid,15); do.wait(); z=api("start",JK,spec=SP("check",os=["linux"])); T("executing part gone: looking still works, starting gives an explanation",z["code"]==503 and api("overview",JK)["code"]==200)
    open(s.d+"/pve/user.cfg","w").write(CFG); K=inlog("jan")["session"]
if not KEEP:
    for _ in range(5): api("login",user="sanne",realm="pve",password="fout")
    n=len(seen); z=api("login",user="sanne",realm="pve",password="goed"); T("after 5 failures wait a while, also with the right password",z["code"]==429 and "seconden" in z["error"] and len(seen)==n); T("another account is not bothered by that",inlog("piet")["code"]==200)
T("sign out",api("logout",K)["code"]==200 and api("overview",K)["code"]==401)
z=subprocess.run([sys.executable,"-c",f"""
import importlib.machinery,importlib.util
l=importlib.machinery.SourceFileLoader('pu',{PU!r}); m=importlib.util.module_from_spec(importlib.util.spec_from_loader('pu',l)); l.exec_module(m); g=m.Gate(); out=[]
m.pve_call=lambda a,b,q=None:(200,dict(username=q['username'],ticket='PVE:'+q['username']+':x')) if q['password']=='goed' else (401,None)
L=lambda u,p,ip: g.answer(dict(op='login',user=u,realm='pam',password=p,ip=ip))['code']
[L('root','x','10.0.0.66') for _ in range(9)]; out+=[L('root','goed','10.0.0.66'),L('root','goed','10.0.0.5')]
[L('u%d'%i,'x','10.0.0.77') for i in range(30)]; out+=[L('root','goed','10.0.0.77'),L('root','goed','10.0.0.5')]
[L('root','x','fd00::%x'%i) for i in range(1,9)]; out.append(L('root','goed','fd00::99'))
w=m.Web.__new__(m.Web)
for ip in ('8.8.8.8','::ffff:8.8.8.8','2a00:1450::1','172.32.0.1','10.80.1.5','::ffff:192.168.1.2','fe80::1%en0','100.64.3.4','127.0.0.1'): w.client_address=(ip,1); out.append(w.client())
print(out)"""],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; T("guessing from one address does not lock out others; only the own network","[429, 200, 429, 200, 429, None, None, None, None, '10.80.1.5', '192.168.1.2', 'fe80::1%en0', '100.64.3.4', '127.0.0.1']" in z.stdout.replace("'fe80::1'","'fe80::1%en0'"))
z=subprocess.run([sys.executable,"-c",f"""
import importlib.machinery,importlib.util,time
l=importlib.machinery.SourceFileLoader('pu',{PU!r}); m=importlib.util.module_from_spec(importlib.util.spec_from_loader('pu',l)); l.exec_module(m); c=[time.time()]; m.time=type('T',(),dict(time=staticmethod(lambda:c[0]),strftime=time.strftime,strptime=time.strptime)); code=[401]; hit=[0]
def pve(a,b,q=None):
    if q['password']=='goed': return 200,dict(username=q['username'],ticket='PVE:'+q['username']+':x')
    hit[0]+=1; return code[0],None
m.pve_call=pve; g=m.Gate(); L=lambda u,p: g.answer(dict(op='login',user=u,realm='pam',password=p))['code']; out=[]
for i in range(1500): L('u%d'%i,'x')
hit[0]=0; [L('root','x') for i in range(500)]; out.append(hit[0]<=5); out.append(L('root','goed')); c[0]+=61; out.append(L('root','goed'))
code[0]=500; [L('root','x') for i in range(9)]; out.append(L('root','goed'))
m.pve_call=lambda *a:(200,dict(username='root@pam',ticket='PVE:!tfa!x:1')); out.append(L('root','x')); m.pve_call=lambda *a:(200,dict(username='root@pam',NeedTFA=1,ticket='PVE:!tfa!x:1')); out+=[g.answer(dict(op='login',user='root',realm='pam',password='x')).get('session')]
m.pve_call=lambda *a:(200,dict(username='jan@pam',NeedTFA=1,ticket='PVE:!tfa!x:1')); m.access_list=lambda:dict([('jan@pam',1),('root@pam',3)]); [L('jan','x') for i in range(500)]; out.append(len(g.half)<=6)
d,w=m.Worker.parse('msg='+'9'*9000+chr(10)+chr(10).join('warn='+'x'*5000 for i in range(900))); out.append(len(d['msg'])==500 and len(w)==50 and len(w[0])==1000); print(out)"""],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; T("brake on guessing: cannot be avoided, locks nobody out for long","[True, 429, 200, 200, 401, None, True, True]" in z.stdout)
os.makedirs(s.d+"/vreemd"); shutil.copy(PU,s.d+"/vreemd/nightshift"); open(s.d+"/vreemd/argparse.py","w").write("print('OVERGENOMEN')\n"); z=subprocess.run([sys.executable,s.d+"/vreemd/nightshift","version"],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; css=open(H+"/../web/style.css").read()+open(H+"/../web/app.js").read(); own={w for g in re.findall(r"\$\('(?:side|dlg)'\)\.className=([^;}]*)",css) for w in re.findall(r"'(\w+)'",g)}; T("a closed window is never visible","dialog:not([open]){display:none!important}" in css); T("style of a window clashes with nothing",own=={"slim","kfm"} and not [w for w in own if re.search(r"(?m)(?:^|[}, (])\."+w+r"[ .,{:]",css)]); T("loads no modules next to the script",z.stdout==VER+"\n")
z=subprocess.run([sys.executable,"-c",f"""
import importlib.machinery,importlib.util
from unittest import mock
l=importlib.machinery.SourceFileLoader('pu',{PU!r}); m=importlib.util.module_from_spec(importlib.util.spec_from_loader('pu',l)); l.exec_module(m)
class S:
    st_uid=st_gid=0
    def __init__(s,mode): s.st_mode=mode
def st(p,**k):
    p=str(p); return S(dict([('/tmp',0o41777),('/root',0o40700)]).get(p,0o100755 if p.endswith('nightshift') else 0o40755))
for f in ('/tmp/nightshift','/root/nightshift','/usr/local/sbin/nightshift'):
    for pub in (True,False):
        with mock.patch.object(m.os,'geteuid',lambda:0),mock.patch.object(m.os.path,'realpath',lambda x,**k:f),mock.patch.object(m.Path,'stat',st):
            try: m.safe_script(pub); print('ja',end=' ')
            except m.Usage: print('nee',end=' ')"""],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; T("services never from /tmp",z.stdout.split()==["nee","nee","nee","ja","ja","ja"])
z=subprocess.run([sys.executable,"-c",f"""
import importlib.machinery,importlib.util,time
l=importlib.machinery.SourceFileLoader('pu',{PU!r}); u=importlib.util.module_from_spec(importlib.util.spec_from_loader('pu',l)); l.exec_module(u); g=u.Gate(); g.sessions[g.digest('k')]={{'user':'root@pam','start':time.time(),'last':time.time(),'id':'x'}}
q=lambda **k: g.answer({{'op':'overview','session':'k',**k}})['code']; x=g.sessions[g.digest('k')]; a=[q()]; x['last']-=800; a.append(q()); a.append(round(time.time()-x['last'])>700); q(active=True); a.append(round(time.time()-x['last'])<5); x['last']-=901; a.append(q(active=True))
g.sessions[g.digest('k')]={{'user':'root@pam','start':time.time()-43300,'last':time.time(),'id':'x'}}; a.append(q()); print(a)"""],env=E,capture_output=True,text=True); s.out=z.stdout+z.stderr; T("expired after 15 minutes of silence and after 12 hours","[200, 200, True, True, 401, 401]" in z.stdout)
if not KEEP:
    o=Api.do_POST; Api.do_POST=lambda z:(time.sleep(1),o(z)); z=[0]*16; tt=[threading.Thread(target=lambda i=i:z.__setitem__(i,plain("login",user="sanne",realm="pve",password=f"fout{i}")["code"])) for i in range(16)]; [q.start() for q in tt]; [q.join() for q in tt]; Api.do_POST=o; s.out=str(z); T("many guesses at once: no more than one after another",z.count(401)<=5 and z.count(429)>=11)
    T("someone else at the same address can still sign in",api("login",user="zonder",realm="pve",password="goed").get("session"))
s.out=open(s.d+"/do.err").read()+open(s.d+"/gate.err").read()+open(s.d+"/web.err").read(); T("no internal errors",not s.out.strip())
s.pu("web"); T("web without a service: off","staat uit" in s.out); s.pu("web","onzin"); T("web nonsense",s.rc==2)
print(sum(res),"passed",len(res)-sum(res),"failed")
if KEEP: print(json.dumps({"url":f"http://localhost:{WP}","map":s.d}),flush=True); time.sleep(3600)
[(x.terminate(),x.wait()) for x in (gate,web,do)]; shutil.rmtree(TT,ignore_errors=True) if all(res) else print("kept:",TT); sys.exit(res.count(False)>0)
