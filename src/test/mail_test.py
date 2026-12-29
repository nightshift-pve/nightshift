# Mail and messages, with a real SMTP server and a real web server on this computer.
import os; os.environ.setdefault("PVU_LANG","nl")
import base64,email,email.policy,http.server,importlib.machinery,importlib.util,json,socket,ssl,stat,subprocess,sys,threading,time
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/cluster_test.py").read(); exec(compile(c[:c.index("\ndef s_")],"cluster","exec")); sys.dont_write_bytecode=True
s=Cl("mail"); uit=[]
def t(naam,ok,meer=""):
    uit.append(bool(ok)); print(f"  {'ok  ' if ok else 'FAIL'} mail: {naam}"+("" if ok else "\n    "+str(meer)[:1200]),flush=True)
def sh(*a): subprocess.run(a,check=True,capture_output=True)
K=s.d+"/tls"; os.makedirs(K); open(K+"/ext","w").write("subjectAltName=DNS:localhost\n")
sh("openssl","req","-x509","-newkey","rsa:2048","-nodes","-keyout",K+"/ca.key","-out",K+"/ca.pem","-days","2","-subj","/CN=Test CA","-addext","basicConstraints=critical,CA:TRUE","-addext","keyUsage=critical,keyCertSign")
sh("openssl","req","-newkey","rsa:2048","-nodes","-keyout",K+"/s.key","-out",K+"/s.csr","-subj","/CN=localhost"); sh("openssl","x509","-req","-in",K+"/s.csr","-CA",K+"/ca.pem","-CAkey",K+"/ca.key","-CAcreateserial","-out",K+"/s.pem","-days","2","-extfile",K+"/ext")
class Smtp:
    """A small but real mail server: STARTTLS, TLS, signing in, and refusing on request."""
    def __init__(z,tls="starttls",auth=None,nee=(),druk=0):
        z.tls,z.auth,z.nee,z.druk,z.post,z.keer=tls,auth,nee,druk,[],0; z.ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); z.ctx.load_cert_chain(K+"/s.pem",K+"/s.key"); z.l=socket.create_server(("localhost",0)); z.port=z.l.getsockname()[1]; threading.Thread(target=z.loop,daemon=True).start()
    def loop(z):
        while True:
            c,_=z.l.accept(); threading.Thread(target=z.een,args=(c,),daemon=True).start()
    def een(z,c):
        try: z.praat(c)
        except (OSError,ValueError): c.close()
    def praat(z,c):
        z.keer+=1; veilig=z.tls=="tls"; c=z.ctx.wrap_socket(c,server_side=True) if veilig else c; f=c.makefile("rwb"); wie=None
        def zeg(x): f.write(x.encode()+b"\r\n"); f.flush()
        zeg("220 test ESMTP"); van=None; naar=[]
        while r:=f.readline().decode().strip():
            w=r.split()[0].upper()
            if w in("EHLO","HELO"): zeg("250-test"+("\r\n250-STARTTLS" if z.tls=="starttls" and not veilig else "")+("\r\n250-AUTH PLAIN" if z.auth and(veilig or z.tls=="none") else "")+"\r\n250 OK")
            elif w=="STARTTLS": zeg("220 go"); c=z.ctx.wrap_socket(c,server_side=True); f=c.makefile("rwb"); veilig=True
            elif w=="AUTH":
                _,u,p=base64.b64decode(r.split()[2]).decode().split("\0"); wie=u if(u,p)==z.auth else None; zeg("235 ok" if wie else "535 5.7.8 bad credentials")
            elif w=="MAIL": van=r; zeg("530 5.7.0 authentication required" if z.auth and not wie else "451 4.3.0 try later" if z.keer<=z.druk else "250 ok")
            elif w=="RCPT": nee=any(x in r for x in z.nee); zeg("550 5.1.1 no such user" if nee else "250 ok"); naar+=[] if nee else [r[9:-1]]
            elif w=="DATA":
                zeg("354 go"); b=b""
                while(x:=f.readline())!=b".\r\n": b+=x[1:] if x[:2]==b".." else x
                z.post.append((van,naar,email.message_from_bytes(b,policy=email.policy.default),wie,veilig)); naar=[]; zeg("250 queued as 77")
            elif w=="QUIT": zeg("221 bye"); return c.close()
            else: zeg("250 ok")
F=s.d+"/pve/nightshift.toml"; KEY=s.d+"/pve/priv/nightshift-mail.json"; LAST=s.d+"/log/melding.json"; os.makedirs(s.d+"/pve/priv",exist_ok=True)
for k in("SSL_CERT_FILE",): os.environ[k]=K+"/ca.pem"
os.environ["PVU_POLL"]="0.02"; B0=s.env
def cli(*a,pw=None,**k):
    r=subprocess.run([sys.executable,PU,*a],env={**s.env(),**k},input=(pw+"\n") if pw is not None else "",capture_output=True,text=True,timeout=90); s.out=r.stdout+r.stderr; return r.returncode
def last(): return json.load(open(LAST))
def cfg(x): open(F,"w").write(x)
# --- own mail server
A=Smtp("starttls",("ik@test","geheim é")); t("without configuration mail says how things stand",cli("mail")==0 and "nog niet ingesteld" in s.out,s.out)
t("test without an address says why",cli("mail","test")!=0 and "nog geen melding" in s.out,s.out)
t("set an address",cli("mail","to","een@test.example,twee@test.example")==0 and 'notify = "mail:een@test.example,twee@test.example"' in open(F).read(),s.out)
t("set the mail server, password through input",cli("mail","server","localhost","--port",str(A.port),"--user","ik@test","--from","nacht@test.example",pw="geheim é")==0 and "localhost" in s.out and "ontbreekt" not in s.out,s.out)
t("password is stored separately and only for root","geheim" not in open(F).read() and stat.S_IMODE(os.stat(KEY).st_mode)==0o600 and json.load(open(KEY))["password"]=="geheim é",open(F).read())
t("test message really arrives",cli("mail","test")==0 and len(A.post)==1 and "Gelukt" in s.out,s.out); van,naar,m,wie,veilig=A.post[0]
t("at both addresses, signed in and encrypted",naar==["een@test.example","twee@test.example"] and wie=="ik@test" and veilig and "nacht@test.example" in van,(van,naar))
t("with everything a mail server expects",all(m[k] for k in("From","To","Subject","Date","Message-ID")) and m["From"].addresses[0].addr_spec=="nacht@test.example" and [p.get_content_type() for p in m.walk()]==["multipart/alternative","text/plain","multipart/related","text/html","image/png"],list(m.items()))
t("the result is remembered",last()["ok"] and last()["test"] and "localhost" in last()["how"],last())
cli("mail","server","localhost","--port",str(A.port),"--user","ik@test",pw="fout"); t("wrong password: reason from the server",cli("mail","test")!=0 and "weigert de naam of het wachtwoord" in s.out and "535" in s.out and not last()["ok"],s.out)
cli("mail","server","localhost","--port",str(A.port),"--user","ik@test",pw=""); t("without a password it says so",cli("mail","test")!=0 and "wachtwoord van de mailserver is niet ingevuld" in s.out,s.out)
E=dict(SSL_CERT_FILE="/dev/null"); cli("mail","server","localhost","--port",str(A.port),"--user","ik@test",pw="geheim é"); t("unknown certificate is refused",cli("mail","test",**E)!=0 and "certificaat van localhost wordt niet vertrouwd" in s.out,s.out)
cli("mail","server","localhost","--port",str(A.port),"--user","ik@test","--no-check",pw="geheim é"); t("own certificate works if you choose that",cli("mail","test",**E)==0,s.out)
T=Smtp("tls",("ik@test","geheim é")); cli("mail","server","localhost","--port",str(T.port),"--security","tls","--user","ik@test",pw="geheim é"); t("TLS from the start",cli("mail","test")==0 and T.post[0][4],s.out)
cli("mail","server","localhost","--port",str(A.port),"--security","tls"); t("wrong security: it says so",cli("mail","test")!=0 and "kies een andere beveiliging of poort" in s.out,s.out)
N=Smtp("none"); cli("mail","server","localhost","--port",str(N.port),"--security","none"); t("without signing in, the password is gone too",cli("mail","test")==0 and N.post[0][3] is None and not os.path.exists(KEY),s.out)
cli("mail","server","localhost","--port",str(N.port)); t("server without STARTTLS: it says so",cli("mail","test")!=0 and "kan dit niet" in s.out,s.out)
D=Smtp("none",nee=("twee@",)); cli("mail","server","localhost","--port",str(D.port),"--security","none"); t("one recipient refused is not a success",cli("mail","test")!=0 and "twee@test.example" in s.out and "no such user" in s.out and D.post[0][1]==["een@test.example"],s.out)
D=Smtp("none",nee=("test.example",)); cli("mail","server","localhost","--port",str(D.port),"--security","none"); t("all recipients refused",cli("mail","test")!=0 and "weigert ontvanger" in s.out,s.out)
p=socket.create_server(("localhost",0)); dicht=p.getsockname()[1]; p.close(); cli("mail","server","localhost","--port",str(dicht),"--security","none"); t("server off: no answer",cli("mail","test")!=0 and f"geen antwoord van mailserver localhost op poort {dicht}" in s.out,s.out)
# --- hiccup: a report tries again, a test does not
os.environ.update({k:v for k,v in s.env().items() if k[:4]=="PVU_" or k=="PATH"}); l=importlib.machinery.SourceFileLoader("nsm",PU); M=importlib.util.module_from_spec(importlib.util.spec_from_loader("nsm",l)); l.exec_module(M)
W=Smtp("none",druk=2); cli("mail","server","localhost","--port",str(W.port),"--security","none"); st={"run":"","jobs":[]}
try: M.notify("mail:een@test.example",st,"x"); ok=len(W.post)==1 and W.keer==3
except Exception as e: ok=False; print(e)
t("busy server: the report tries again",ok,W.keer); W2=Smtp("none",druk=1); cli("mail","server","localhost","--port",str(W2.port),"--security","none"); t("a test tries once",cli("mail","test")!=0 and W2.keer==1 and "451" in s.out,s.out)
# --- SMTP target from Proxmox
P=Smtp("starttls",("pve","uit proxmox")); open(s.d+"/pve/notifications.cfg","w").write(f"sendmail: mail-to-root\n\tmailto-user root@pam\n\nsmtp: kantoor\n\tcomment van Jan\n\tfrom-address pve@test.example\n\tmailto x@test.example\n\tmode starttls\n\tport {P.port}\n\tserver localhost\n\tusername pve\n\nsmtp: uit\n\tdisable 1\n\tserver weg\n\tfrom-address a@b.c\n"); open(s.d+"/pve/priv/notifications.cfg","w").write("smtp: kantoor\n\tpassword uit proxmox\n")
cfg('notify = "mail:een@test.example"\n'); t("without a choice: the mail server from Proxmox",cli("mail","test")==0 and P.post[0][3]=="pve" and "pve@test.example" in P.post[0][0],s.out)
t("which can also be chosen by name",cli("mail","proxmox","kantoor")==0 and "proxmox:kantoor" in open(F).read() and "localhost" in s.out,s.out); t("a target that does not exist cannot",cli("mail","proxmox","anders")!=0 and "kantoor" in s.out,s.out)
os.rename(s.d+"/pve/notifications.cfg",s.d+"/n"); t("target later gone from Proxmox: it says so",cli("mail","test")!=0 and "bestaat niet meer in Proxmox" in s.out,s.out); os.rename(s.d+"/n",s.d+"/pve/notifications.cfg")
# --- through the mail program of the host, with the postfix log
X=s.d+"/hostbin"; os.makedirs(X); LOG=s.d+"/postfix.log"
def prog(n,x): open(X+"/"+n,"w").write("#!/usr/bin/env python3\n"+x); os.chmod(X+"/"+n,0o755)
prog("sendmail",f"import sys,re\nb=sys.stdin.read(); open({s.d+'/post'!r},'w').write(b); i=re.search('Message-ID:\\\\s+(\\\\S+)',b)[1]; open({LOG!r},'w').write('4AB1: message-id='+i+chr(10)+open({s.d+'/regel'!r}).read())\n"); prog("journalctl",f"print(open({LOG!r}).read())\n")
def host(r): open(s.d+"/regel","w").write(r); return cli("mail","test",PATH=X+":"+s.env()["PATH"])
cfg('notify = "mail:een@test.example"\n[mail]\nvia = "host"\n')
t("host: really gone according to the log",host("4AB1: to=<een@test.example>, relay=mx.test[1.2.3.4]:25, delay=1, dsn=2.0.0, status=sent (250 ok)\n")==0 and "aangenomen door mx.test" in s.out,s.out)
t("host: returned is not a success",host("4AB1: to=<een@test.example>, relay=mx.test[1.2.3.4]:25, delay=1, dsn=5.7.1, status=bounced (host mx.test said: 550 blocked)\n")!=0 and "550 blocked" in s.out,s.out)
t("host: stuck is not a success",host("4AB1: to=<een@test.example>, relay=none, delay=30, dsn=4.4.1, status=deferred (connect to mx.test[1.2.3.4]:25: Connection timed out)\n")!=0 and "poort 25" in s.out and "mailserver" in s.out,s.out)
t("host: deferred is still on its way, not failed",host("4AB1: to=<een@test.example>, relay=none, delay=30, dsn=4.4.1, status=deferred (host mx.test said: 451 greylisted)\n")==0 and "greylisted" in s.out and "Gelukt" not in s.out and M.last_message()["sure"] is False,s.out)
host("4AB1: to=<een@test.example>, relay=mx.test[1.2.3.4]:25, delay=1, dsn=5.7.1, status=bounced (host mx.test said: 550 blocked)\n"); L0=M.last_message(); M.hide_message(1); L1=M.last_message(); M.Doer().do_mailseen({"at":L0["at"]},"root@pam",[]); L2=M.last_message(); host("4AB1: to=<een@test.example>, relay=mx.test[1.2.3.4]:25, delay=1, dsn=5.7.1, status=bounced (host mx.test said: 550 blocked)\n"); L3=M.last_message()
t("failed mail: can be cleared, a new one comes back",not L0["ok"] and not L1["seen"] and L2=={**L0,"seen":True} and not L3["seen"] and not L3["ok"],str((L0,L1,L2,L3)))
t("host: nothing to see is no success",host("")==0 and "niet te zien of het aankwam" in s.out,s.out); w0,M.shutil.which=M.shutil.which,lambda *a,**k: None
try: M.test_message(); ok=False
except M.Fail as e: ok="geen mailprogramma" in str(e)
M.shutil.which=w0; t("no mail program on the host: it says so",ok)
# --- ntfy and webhooks
G=[]; code=[200]
class Web(http.server.BaseHTTPRequestHandler):
    def do_POST(z): G.append((z.path,dict(z.headers),z.rfile.read(int(z.headers["Content-Length"])))); z.send_response(code[0]); z.end_headers(); z.wfile.write(b"nee dus" if code[0]>299 else b"ok")
    def log_message(z,*a): pass
w=http.server.ThreadingHTTPServer(("localhost",0),Web); threading.Thread(target=w.serve_forever,daemon=True).start(); U=f"http://localhost:{w.server_port}"
cli("mail","to",f"ntfy:{U}/kanaal"); t("ntfy gets title and text",cli("mail","test")==0 and G[-1][0]=="/kanaal" and "Meldingen werken" in G[-1][1]["Title"] and b"testbericht" in G[-1][2],s.out); t("address of ntfy and webhook is nowhere on the screen","kanaal" not in s.out+open(LAST).read())
cli("mail","to",f"webhook:{U}/hook"); cli("mail","test"); j=json.loads(G[-1][2]); t("webhook gets everything",G[-1][1]["Content-Type"]=="application/json" and j["title"]=="Testbericht" and "Meldingen werken" in j["subject"] and j["text"],j)
code[0]=404; t("webhook does not exist",cli("mail","test")!=0 and "404, dit adres bestaat niet" in s.out,s.out); code[0]=400; t("webhook refuses: with a reason",cli("mail","test")!=0 and "nee dus" in s.out,s.out); code[0]=200
open(s.d+"/pve/datacenter.cfg","w").write("http_proxy: http://localhost:1\n"); t("proxy only for outside",cli("mail","test")==0,s.out)
m0={"cluster":"c","title":"t","head":"h","lead":"l","attention":[],"url":"https://a.b"}; hb=lambda u: M.hook_body(u,"onderwerp","regel",m0,{"extra":1})
t("Slack, Discord and Teams get their own form",hb("https://hooks.slack.com/x")=={"text":"*onderwerp*\nregel"} and hb("https://discord.com/api/x")=={"content":"**onderwerp**\nregel","allowed_mentions":{"parse":[]}} and hb("https://x.webhook.office.com/y")["attachments"][0]["contentType"]=="application/vnd.microsoft.card.adaptive" and hb("https://prod.westeurope.logic.azure.com/y")["type"]=="message" and hb("https://eigen.example/")["extra"]==1)
# --- web interface: saving, a secret stays secret
do=M.Doer(); cfg('notify = "mail:een@test.example"\n'); do.do_mailset({"mail":{"via":"server","server":"localhost","port":A.port,"user":"ik@test","security":"starttls","check":True},"password":"geheim é"},"root@pam",[]); I=M.mail_info(M.load_config()); t("web: saved, without default values",I["key"] and I["route"]["server"]=="localhost" and "security" not in open(F).read(),open(F).read()); t("web: password never comes back","geheim" not in json.dumps(I))
t("web: test gives the real result","localhost" in do.do_notifytest({},"root@pam",[])["how"]); do.do_mailset({"mail":{"via":"server","server":"ander.example","port":A.port,"user":"ik@test"}},"root@pam",[]); t("another server does not get the old password",not M.mail_info(M.load_config())["key"] and M.mail_route(M.load_config()["mail"])["password"]=="")
for x,y in(({"via":"server"},"adres van je mailserver"),({"via":"server","server":"-x"},"adres van je mailserver"),({"via":"x"},"kies auto"),({"onzin":1},"onbekende instelling"),({"port":70000},"geen poort"),({"from":"a b"},"soort waarde"),({"security":"ssl"},"starttls, tls, none")):
    try: do.do_mailset({"mail":x},"root@pam",[]); ok=False
    except M.Deny as e: ok=y in str(e)
    t(f"nonsense refused: {x}",ok)
t("address that is not right refused",cli("mail","to","een@test.example,@x")!=0 and "geen mailadres" in s.out,s.out)
print(f"{sum(uit)} passed {len(uit)-sum(uit)} failed"); shutil.rmtree(s.d.rsplit("/",1)[0],ignore_errors=True) if all(uit) else None; sys.exit(not all(uit))
