# Machines outside Proxmox, other systems and firewalls in a whole run, looking inside machines that are off, and schedules on days of the month
import os; os.environ.setdefault("PVU_LANG","nl")
import glob,json,re,subprocess,sys,time
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/promises_test.py").read(); exec(compile(c[:c.index("def b_report():")].replace("os.path.abspath(__file__)",repr(H+"/x")),"promises","exec"))
G=lambda s,i: json.load(open(f"{s.d}/guests/{i}/state.json"))
def cfg(s,text): open(s.d+"/pve/nightshift.toml","w").write(text)
W=lambda s,k: " ".join(s.j[k]["warnings"])
def deny(f):
    try: return f() and ""
    except Exception as e: return str(e) or "?"
def buiten(s):
    for n in("web","db"): s.root("buiten/"+n,{"up":["a"]})
    s.c["buiten"]={"root@10.9.8.7":"buiten/web","ik@10.9.8.8":"buiten/db","root@10.9.8.9":"!root@10.9.8.9: Permission denied (publickey).","root@10.9.8.10":"!ssh: connect to host 10.9.8.10 port 22: No route to host"}; s.save()
B=lambda s,n: json.load(open(f"{s.d}/buiten/{n}/state.json"))
OFF='external_backup = "off"\n'
def w_ext():
    s=C("buiten"); s.g(101,"a",state={"up":["a"]}); buiten(s); cfg(s,OFF+'[external]\nweb = "root@10.9.8.7 thuis"\ndb = "ik@10.9.8.8:2222"\n')
    s.pu("check","all"); s.t("they simply come along",s.j["ext:web"]["updated"]==1 and s.r("ext:db")=="ok" and s.r(101)=="ok" and B(s,"web")["up"]==["a"] and any("-p 2222" in x for x in s.calls("ssh ")) )
    s.pu("run","external","--snapshot"); s.t("updated, and honest about the safety net",set(s.j)=={"ext:web","ext:db"} and s.r("ext:web")==s.r("ext:db")=="ok" and B(s,"web")["up"]==[] and "geen vangnet" in W(s,"ext:web") and "Zonder vangnet bijgewerkt" in s.out)
    s.pu("run","ext:web","--with-backup"); s.t("only with a backup, and nothing to do",s.r("ext:web")=="uptodate")
    s.pu("check","web"); s.t("by name",set(s.j)=={"ext:web"} and s.r("ext:web")=="uptodate"); s.pu("check","tag:thuis"); s.t("by tag",set(s.j)=={"ext:web"})
    s.pu("run","all","--not","external"); s.t("and can be left out",set(s.j)=={"101"})
    f=s.d+"/buiten/web"; os.makedirs(f+"/var/run",exist_ok=True); open(f+"/var/run/reboot-required","w").close(); s.pu("run","web","--reboot"); s.t("restart",B(s,"web").get("reboots")==1 and not s.j["ext:web"]["reboot"])
    s.pu("rollback","web"); s.t("nothing to go back to",s.rc==2); s.pu("list"); s.t("list",re.search(r"ext +web .*ja",s.out) and s.rc==0); s.pu("cleanup"); s.t("cleaning up passes it by",s.rc==0)
    cfg(s,OFF+'[external]\nweb = "root@10.9.8.9"\nweg = "root@10.9.8.10"\n[machines."ext:web"]\nextras = ["docker"]\n'); s.pu("check","external"); s.t("no key: says what to do",s.r("ext:web")=="skipped" and "ssh-copy-id" in s.j["ext:web"]["msg"] and "No route" in s.j["ext:weg"]["msg"]); s.t("the address is not in what everybody may read",not any("10.9.8" in x["msg"] for x in s.j.values()))
    for x in('web = "root@10.0.0.2"','web = "-oProxyCommand=x"','web = "root@h; reboot"','101 = "root@h"','web = 5','web = "root@127.0.0.1"'):
        cfg(s,OFF+f"[external]\n{x}\n"); s.pu("check","all"); s.t("refused: "+x,s.rc==2)
    cfg(s,OFF+'[external]\nweb = "root@10.9.8.7 canary"\n'); s.pu("check","all"); M=mod(s); inv=M.inventory()[1]; e=next(g for g in inv if g["key"]=="ext:web"); s.t("in the web interface",e["kind"]=="ext" and e["tags"]==["canary"] and inv[-1]["kind"]=="host")
    D=M.Doer(); a=D.do_tag({"keys":["ext:web"],"tag":"noupdate","on":True},"root@pam",inv); s.out=open(s.d+"/pve/nightshift.toml").read(); s.t("tags are kept with the address",'root@10.9.8.7 canary noupdate' in s.out); s.pu("check","all"); s.t("and count",s.r("ext:web") in(None,"skipped"))
    s.t("no power button and no way back",all("bestaa" in deny(lambda f=f,q=q: f(q,"root@pam",M.inventory()[1])) for f,q in((D.do_power,{"keys":["ext:web"],"doe":"uit"}),(D.do_rollback,{"key":"ext:web","backup":True}))))
def w_ext2():
    s=C("namen"); s.g(101,"a",state={"up":["a"]}); s.g(102,"web",state={"up":["a"]}); buiten(s); cfg(s,'[external]\nhost = "root@10.9.8.7"\nDB = "ik@10.9.8.8"\n')
    s.pu("check","ext:host"); s.t("a machine called host is only that machine",set(s.j)=={"ext:host"}); s.pu("check","ext:db"); s.t("capitals do not matter",set(s.j)=={"ext:DB"})
    s.pu("check","ext:102"); s.t("a number outside does not exist",s.rc==2)
    cfg(s,'[external]\ndb = "ik@10.9.8.8"\n[machines."ext:web"]\nextras = ["docker"]\n'); s.pu("check","101"); s.t("settings of a machine that is gone do no harm",s.rc==0 and s.r(101)=="ok")
    os.environ["PVU_BY"]="planning"; s.pu("check","all","--not","ext:web"); s.t("nor does leaving it out in a schedule",s.rc==0 and set(s.j)=={"101","102","ext:db"}); del os.environ["PVU_BY"]
    cfg(s,'[external]\ndb = "ik@10.9.8.8"\n[machines.db]\nextras = ["docker"]\n'); s.pu("check","101"); s.t("without ext: it says so instead of doing nothing",s.rc==2)
    s.root("buiten/muur",{"kind":"opn","up":["unbound"],"pkgs":[]}); s.c["buiten"]["root@10.9.8.11"]="buiten/muur"; s.save(); cfg(s,'firewalls = true\n[external]\nmuur = "root@10.9.8.11"\n'); s.pu("run","ext:muur"); s.t("a firewall outside is never updated",s.r("ext:muur")=="skipped" and B(s,"muur")["up"]==["unbound"])
    n=len(s.calls("ssh ")); s.pu("power","off","external"); s.t("no power button from the command line either",s.rc==2)
    M=mod(s); s.t("a key for the API cannot add machines","external" in M.API_NEVER)
def w_own():
    s=C("eigen"); s.g(101,"a",state={"up":["a"]}); buiten(s); cfg(s,'[external]\nweb = "root@10.9.8.7"\ndb = "ik@10.9.8.8"\n'); E=s.d+"/pve/nightshift-external.json"
    s.pu("check","all"); s.t("looking is always possible, and says what is missing",s.r("ext:web")=="ok" and "geen backup bevestigd" in W(s,"ext:web") and "geen backup" not in W(s,"101"))
    s.pu("run","all"); s.t("without a confirmed backup nothing happens there",s.r("ext:web")==s.r("ext:db")=="skipped" and s.r(101)=="ok" and B(s,"web")["up"]==["a"] and "nightshift external confirm web" in s.j["ext:web"]["msg"] and s.rc==0)
    s.pu("repair","web"); s.t("nor when repairing",s.r("ext:web")=="skipped"); s.pu("reboot","web","--always"); s.t("restarting changes nothing on it",s.r("ext:web")=="ok")
    s.pu("external","confirm","weg"); s.t("confirming what does not exist",s.rc==2); s.pu("external","confirm"); s.t("confirming nothing",s.rc==2)
    s.pu("external","confirm","web"); s.t("confirmed",s.rc==0 and list(json.load(open(E)))==["web"]); s.pu("external"); s.t("overview",re.search(r"web +volledige toegang +backup: \d\d:\d\d",s.out) and re.search(r"db .*niet bevestigd",s.out))
    s.pu("run","external"); s.t("then it goes, only there",s.r("ext:web")=="ok" and B(s,"web")["up"]==[] and s.r("ext:db")=="skipped" and s.j["ext:web"]["net"].startswith("backup"))
    d=json.load(open(E)); d["web"]["at"]-=8*86400; json.dump(d,open(E,"w")); s.root("buiten/x",{}); st=B(s,"web"); st["up"]=["b"]; json.dump(st,open(s.d+"/buiten/web/state.json","w"))
    s.pu("run","web"); s.t("after a week it no longer counts",s.r("ext:web")=="skipped" and "sinds" in s.j["ext:web"]["msg"]); st["up"]=[]; json.dump(st,open(s.d+"/buiten/web/state.json","w")); s.pu("run","web"); s.t("nothing to do: then no remark either",s.r("ext:web")=="uptodate")
    st["up"]=["b"]; json.dump(st,open(s.d+"/buiten/web/state.json","w")); f=s.d+"/buiten/web/var/lib/nightshift-backup"; open(f,"w").close(); s.pu("run","web"); s.t("the own backup script says it is done",s.r("ext:web")=="ok" and B(s,"web")["up"]==[])
    os.utime(f,(time.time()+9e5,)*2); st["up"]=["c"]; json.dump(st,open(s.d+"/buiten/web/state.json","w")); s.pu("run","web"); s.t("a date in the future is no backup",s.r("ext:web")=="skipped"); os.remove(f)
    s.pu("external","confirm","all"); s.pu("external","confirm","web","--undo"); s.pu("run","external"); s.t("taken back",s.r("ext:web")=="skipped" and s.r("ext:db")=="ok")
    s.pu("external","confirm","web"); s.c["buiten"]["root@10.9.8.77"]="buiten/web"; s.save(); cfg(s,'[external]\nweb = "root@10.9.8.77"\n'); s.pu("run","web"); s.t("another machine under the same name needs its own",s.r("ext:web")=="skipped")
    cfg(s,'[external]\nweb = "root@10.9.8.77"\n[machines."ext:web"]\nexternal_backup = "off"\n'); s.pu("run","web"); s.t("not asked for this machine",s.r("ext:web")=="ok")
    st["up"]=["e"]; json.dump(st,open(s.d+"/buiten/web/state.json","w")); s.pu("run","web","--with-backup"); s.t("asked for in the command: then it does count",s.r("ext:web")=="skipped"); cfg(s,'external_backup = "soon"\n'); s.pu("check","all"); s.t("a wrong value is reported",s.rc==2)
    cfg(s,'[external]\nweb = "root@10.9.8.7"\n'); M=mod(s); inv=M.inventory()[1]; D=M.Doer(); row=lambda: next(m for m in M.machines(M.Runs().all())[2] if m["key"]=="ext:web")
    a=D.do_extbackup({"key":"ext:web","on":True},"jan@pve",inv); s.t("the page knows",row()["unsafe"] is False and row()["backup"]>time.time()-60); s.t("from the web interface",json.load(open(E))["web"]["by"]=="jan@pve" and "web" in a["audit"]); s.t("only outside Proxmox","ongeldig" in deny(lambda: D.do_extbackup({"key":"101","on":True},"jan@pve",inv)))
    s.t("operating is enough for it",M.role_for("extbackup",{})==2); open(E,"w").write("{kapot"); s.t("the page asks again",row()["unsafe"] is True); st["up"]=["d"]; json.dump(st,open(s.d+"/buiten/web/state.json","w")); s.pu("run","web"); s.t("a damaged file is no confirmation",s.r("ext:web")=="skipped")
def w_door():
    s=C("deur"); s.g(101,"a",state={"up":["a"]}); buiten(s); s.c["buiten"]["nightshift@10.9.8.7"]="buiten/web"; s.save(); T1=s.d+"/pve/nightshift.toml"; r=s.d+"/buiten/web"
    cfg(s,OFF+'[external]\nweb = "root@10.9.8.7 canary"\ndb = "ik@10.9.8.8"\n'); os.makedirs(r+"/thuis/.ssh"); K=r+"/thuis/.ssh/authorized_keys"; open(K,"w").write("ssh-ed25519 EIGENSLEUTEL jan\nssh-ed25519 PVE1"+"A"*60+" root@pve1\n")
    s.c["zondersudo"]=1; s.save(); s.pu("external","setup","web"); s.t("no sudo there: says so, changes nothing",s.rc==1 and "sudo ontbreekt" in s.out and "root@10.9.8.7" in open(T1).read()); del s.c["zondersudo"]; s.save()
    s.pu("external","setup","web","--print"); s.t("only the script",s.rc==0 and s.out.startswith("set -e") and subprocess.run(["/bin/dash","-n"],input=s.out,text=True).returncode==0 and "root@10.9.8.7" in open(T1).read())
    x=[subprocess.run([sys.executable,PU,"external","setup","web","--print"],env=dict(s.env(),PVU_LANG=l),capture_output=True,text=True).stdout for l in("nl","en")]; s.t("and that script is the same in every language",x[0]==x[1] and len(x[0])>1000)
    s.pu("external","setup","web"); L=r+"/usr/local/lib/nightshift"; k=open(r+"/home/nightshift/.ssh/authorized_keys").read(); s.t("set up",s.rc==0 and '"nightshift@10.9.8.7 canary"' in open(T1).read() and "bestaat nog" in s.out)
    s.t("every key may only open the door",len(k.splitlines())==len(s.c["nodes"]) and all(x.startswith('restrict,command="exec sudo -n /usr/local/lib/nightshift/door \\"$SSH_ORIGINAL_COMMAND\\"" ssh-ed25519 ') for x in k.splitlines())); s.t("root may only be that",open(r+"/etc/sudoers.d/nightshift").read().endswith("/usr/local/lib/nightshift/door\n") and "NOPASSWD" in open(r+"/etc/sudoers.d/nightshift").read())
    s.pu("external"); s.t("shown in the overview","beperkt account" in s.out and s.rc==0); s.pu("check","web"); s.t("checking",s.r("ext:web")=="ok" and s.j["ext:web"]["updated"]==1)
    s.pu("run","web"); s.t("updating",s.r("ext:web")=="ok" and B(s,"web")["up"]==[]); f=r+"/var/run"; os.makedirs(f,exist_ok=True); open(f+"/reboot-required","w").close(); s.pu("reboot","web"); s.t("restarting",s.r("ext:web")=="ok" and B(s,"web").get("reboots")==1)
    s.pu("remove","old-libraries","web"); s.t("removing is not for this account",s.r("ext:web")=="skipped" and "mag geen software" in s.j["ext:web"]["msg"]); s.pu("list","ext:web"); s.t("in the list",re.search(r"ext +web .*ja",s.out))
    st=B(s,"web"); st["up"]=["b"]; json.dump(st,open(r+"/state.json","w")); cfg(s,OFF+'before = "touch /tmp/x"\nremove = ["salt-minion"]\n'+open(T1).read().replace(OFF,"")); s.pu("run","web"); s.t("own commands stay out, updating goes on",s.r("ext:web")=="ok" and "eigen commando" in W(s,"ext:web") and B(s,"web")["up"]==[])
    s.pu("external","setup","web","--via","root@10.9.8.7","--close-old"); s.t("the old way in is closed, other keys stay",open(K).read()=="ssh-ed25519 EIGENSLEUTEL jan\n" and "is weg" in s.out and os.path.exists(K+".nightshift"))
    # what the door lets through; the harness starts it just like sudo would
    env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin",PVU_SETTLE="0"); D=lambda *a,i=None: subprocess.run(["/bin/dash",L+"/door",*a],env=env,input=i,capture_output=True,text=isinstance(i,str) or i is None); A="sh /var/lib/pve-update/agent.sh "
    s.t("it says who it is",D("true").stdout.startswith("nightshift-door=") and D("sudo -n true").returncode==0)
    for x in("","sh","id","sh -c id","true; id","true && id","$(id)","`id`","true\nid","cat /etc/shadow",A+"main update",A+"start remove drop=bash",A+"start update pre=aWQ=",A+"start update post=aWQ=",A+"start update drop=a:b",A+"start update need=nmap",A+"start update rest=*",A+"start apps",A+"start upgrade",A+"start update role=host",A+"start update hold=-oDir::Etc=/tmp/x",A+"start update hold=a,-oX=/tmp/x",A+"poll 1;id",A+"poll x",A+"answer ja",A+"probe x",A,"sudo -n sudo -n id","sh /tmp/agent.sh probe","sh /var/lib/pve-update/../../../tmp/x probe","reboot now","renew x"):
        o=D(x); s.t("refused: "+repr(x)[:60],o.returncode==77 and not o.stdout)
    s.t("two arguments are refused too",D("true","id").returncode==77 and D().returncode==77)
    # a new agent only with our signature, and never an older one
    key=s.d+"/k.pem"; subprocess.run(["openssl","genrsa","-out",key,"3072"],check=True,capture_output=True); pub=subprocess.run(["openssl","rsa","-in",key,"-pubout"],check=True,capture_output=True,text=True).stdout; [os.remove(x) for x in glob.glob(L+"/*.pub")]; open(L+"/0.pub","w").write(pub)
    whole=open(PU).read(); NU=re.search(r'^VERSION = "(.*?)"',whole,re.M)[1]; mine="".join(pub.split("\n")[1:-2]); keys=lambda *k: re.sub(r"(?m)^(SIGNER_KEYS = r\'\'\'\n)[^']*",lambda m: m[1]+"".join(x+"\n" for x in k),whole); whole=keys(mine); V=lambda v,x="": whole.replace(f'VERSION = "{NU}"',f'VERSION = "{v}"',1).replace("AGENT_SH = r\'\'\'\n#!/bin/sh\n","AGENT_SH = r\'\'\'\n#!/bin/sh\n"+x,1); import base64
    def stuur(text,k=key,over=None): b=text.encode(); g=subprocess.run(["openssl","dgst","-sha256","-sign",k],input=b,check=True,capture_output=True).stdout; return D("renew",i=base64.b64encode(g)+b"\n"+(over or b))
    agent=lambda: open(r+"/var/lib/pve-update/agent.sh").read(); voor=agent()
    s.t("changed after signing: refused",stuur(V("99.0"),over=V("99.0","id\n").encode()).returncode==1 and agent()==voor); s.t("no signature: refused",D("renew",i=b"\n"+V("99.0").encode()).returncode==1 and agent()==voor)
    s.t("an older version: refused",stuur(V("5.1.0","# oud\n")).returncode==1 and agent()==voor); s.t("not whole: refused",stuur(V("99.0").replace("DOOR_SH = r","DEUR = r")).returncode==1 and agent()==voor)
    o=stuur(V("99.10","# nieuw\n")); s.t("a newer one is taken",o.returncode==0 and o.stdout==b"nightshift-door=99.10\n" and "# nieuw" in agent() and open(L+"/version").read()=="99.10\n" and not glob.glob(r+"/var/lib/pve-update/new.*")); s.t("99.9 is older than 99.10",stuur(V("99.9")).returncode==1)
    # changing to another key: first both are in there, then only the new one
    key2=s.d+"/k2.pem"; subprocess.run(["openssl","genrsa","-out",key2,"3072"],check=True,capture_output=True); next_="".join(subprocess.run(["openssl","rsa","-in",key2,"-pubout"],check=True,capture_output=True,text=True).stdout.split("\n")[1:-2]); plain=whole
    whole=keys(mine,next_); a=stuur(V("99.11")).returncode; whole=keys(next_); b=stuur(V("99.12"),key2).returncode; c=stuur(V("99.13")).returncode; whole=keys("onzin"); d=stuur(V("99.14"),key2).returncode; whole=keys(); e=stuur(V("99.14"),key2).returncode
    s.t("a second key that a version brings along counts from then on, and one that is gone does not",(a,b,c,d,e)==(0,0,1,1,1) and os.listdir(L).count("0.pub")==1 and not os.path.exists(L+"/1.pub") and open(L+"/version").read()=="99.12\n")
    whole=keys(mine); a=stuur(V("99.15"),key2); s.t("and back again",a.returncode==0 and open(L+"/0.pub").read()==pub)
    # /var on a disk of its own: moving to there or from there is copying, and here the power goes halfway
    knip=s.d+"/knip"; os.makedirs(knip); open(knip+"/mv","w").write('#!/bin/sh\nfor x; do case $x in -*) ;; *) from=${to:-}; to=$x ;; esac; done\ncase $from:$to in */var/lib/*:*/usr/local/*|*/usr/local/*:*/var/lib/*) head -c 300 "$from" >"$to"; exit 1 ;; esac\nexec /bin/mv "$@"\n'); os.chmod(knip+"/mv",0o755)
    heel=env["PVU_PATH"]; env["PVU_PATH"]=knip+":"+heel; a=stuur(V("99.16")); env["PVU_PATH"]=heel; b=D("true"); was=os.stat(L+"/version").st_ino; c=stuur(V("99.16"))
    s.t("a power cut halfway does not lock the door: the next time it is finished",a.returncode!=0 and b.returncode==0 and b.stdout=="nightshift-door=99.15\n" and c.returncode==0 and D("true").stdout=="nightshift-door=99.16\n")
    s.t("and the version is never empty in between",os.stat(L+"/version").st_ino!=was and not glob.glob(L+"/new.*")); whole=plain
    # the node does this by itself when it is newer; without a signature it says what to do
    open(L+"/version","w").write("5.30.0\n"); hub=s.d+"/leeg"; os.environ["PVU_RELEASES"]="http://127.0.0.1:1/r"; s.pu("check","web"); s.t("an old agent there and no signature here",s.r("ext:web")=="skipped" and "nightshift external setup web" in s.j["ext:web"]["msg"])
    der="".join(pub.split("\n")[1:-2]); os.environ["PVU_SIGNER"]=der; open(s.d+"/log/nightshift.sig","wb").write(subprocess.run(["openssl","dgst","-sha256","-sign",key],input=open(PU,"rb").read(),check=True,capture_output=True).stdout)
    s.pu("check","web"); s.t("with a signature it brings itself up to date",s.r("ext:web") in("ok","uptodate") and open(L+"/version").read().strip()==NU); del os.environ["PVU_RELEASES"],os.environ["PVU_SIGNER"]
    s=C("deurster"); s.g(101,"a"); buiten(s); s.c["buiten"]["nightshift@10.9.8.7"]="buiten/web"; s.save(); r=s.d+"/buiten/web"; os.makedirs(r+"/thuis/.ssh"); cfg(s,OFF+'[external]\nweb = "root@10.9.8.7"\n'); s.pu("external","setup","web")
    cfg(s,'hold = ["mariadb*"]\nextras = ["apps"]\n'+open(s.d+"/pve/nightshift.toml").read()); s.pu("check","web"); s.t("a hold with a star does not keep the door closed",s.r("ext:web")=="ok" and s.j["ext:web"]["updated"]==1)
def w_fw():
    s=C("muur"); 
    for i,k in((201,"opn"),(202,"pf")): s.g(i,k+"muur",kind="vm",state={"kind":k,"up":["unbound"] if k=="opn" else [],"pkgs":[],"basis":"26.1.3" if k=="opn" else "2.8.1","naboot":{"basis":None}}); os.makedirs(f"{s.d}/guests/{i}/etc",exist_ok=True); open(f"{s.d}/guests/{i}/etc/version","w").write("2.8.0\n"); os.makedirs(f"{s.d}/guests/{i}/cf",exist_ok=True)
    s.c["osid"]={"201":"freebsd","202":"freebsd"}; s.save()
    s.pu("check","all"); s.t("always looked at",s.j["201"]["updated"]==2 and s.j["202"]["updated"]==1)
    s.pu("run","all"); s.t("not touched by itself",s.r(201)==s.r(202)=="skipped" and "firewalls" in s.j["201"]["msg"] and G(s,201)["up"]==["unbound"] and s.rc==0)
    cfg(s,"firewalls = true\n"); s.pu("run","all"); s.t("with the setting: snapshot, update, restart, look again",s.r(201)==s.r(202)=="ok" and G(s,201)["base"]=="26.1.3" and G(s,202)["half"]=="2.8.1" and G(s,201).get("reboots")==G(s,202).get("reboots")==1 and len(s.calls("qm snapshot 20"))==2)
    s=C("muur2"); s.g(202,"pf",kind="vm",state={"kind":"pf","pkgs":[],"basis":"2.8.1"}); s.c["osid"]={"202":"freebsd"}; s.save(); cfg(s,"firewalls = true\n"); s.pu("run","all"); s.t("second half does not come through: attention",s.r(202)=="unhealthy" and "nog niet klaar" in W(s,"202"))
    s=C("muur3",nosnap=[202]); s.g(202,"pf",kind="vm",backup=None,state={"kind":"pf","pkgs":[],"basis":"2.8.1"}); s.c["osid"]={"202":"freebsd"}; s.c["storages"]={n:[] for n in s.c["storages"]}; s.save(); cfg(s,'firewalls = true\nno_safety_net = "continue"\n'); s.pu("run","all"); s.t("never without a safety net",s.r(202)=="skipped" and "half" not in G(s,202))
def w_sys():
    s=C("systemen"); s.c["osid"]={"203":"freebsd","204":"vyos","205":"gentoo","206":"rocky"}
    for i,k in((101,"dnf"),(102,"pacman")): s.g(i,k,state={"kind":k,"up":["htop"],"pkgs":["bash","htop"]})
    os.makedirs(s.d+"/guests/102/var/lib/pacman/local"); s.g(203,"bsd",kind="vm",state={"kind":"bsd","up":["htop"],"pkgs":["htop"]}); s.g(204,"vy",kind="vm"); s.g(205,"gen",kind="vm"); s.g(206,"rk",kind="vm",state={"kind":"dnf","up":["htop"],"pkgs":["bash","htop"],"vraagtboot":1}); s.save()
    s.pu("run","all","--reboot"); s.t("each in its own way",all(s.r(i)=="ok" and G(s,i)["up"]==[] for i in(101,102,203,206))); s.t("what is not possible says so",s.r(204)==s.r(205)=="skipped"); s.t("restart where it is asked for",G(s,206).get("reboots")==1 and not G(s,203).get("reboots"))
    s.t("the list of what changed",["htop","1.0-1","1.1-1"] in [x[:3] for x in json.load(open(sorted(glob.glob(f"{s.d}/log/*/packs/101.json"))[-1]))["done"]])
def w_off():
    s=C("lampjes"); s.g(101,"aan"); s.g(102,"uit",status="stopped"); s.g(103,"uitvm","pve2","vm",status="stopped",extra="memory: 2048\n"); st=lambda i: open(f"{s.d}/status/{i}").read()
    s.pu("check","all"); s.t("stays off by default",s.r(102)==s.r(103)=="skipped" and not s.calls("start 102")); s.pu("check","all","--start-stopped"); s.t("on, looked at and off again",s.j["102"]["updated"]==s.j["103"]["updated"]==2 and st(102)==st(103)=="stopped" and st(101)=="running" and G(s,102)["up"]==["a","b"])
    cfg(s,"check_stopped = true\n"); s.pu("check","all"); s.t("as a setting",s.r(102)=="ok" and st(102)=="stopped"); s.pu("run","all"); s.t("that is not about updating",s.r(102)=="skipped")
    s.c["vrij"]=1; s.save(); s.pu("check","all"); s.t("not when the host has no memory left",s.r(103)=="skipped" and "te weinig vrij geheugen" in s.j["103"]["msg"] and st(103)=="stopped")
    s.c["vrij"]=16; s.c["nostart"]=[102]; s.save()
def deb(s,i,name,node="pve1",ver="bookworm",st=None,**kw):
    s.g(i,name,node,state={"up":["a"],"pkgs":["bash","nginx"],"next":{"to":"trixie","up":["bash","nginx"],**(st or {})}},**kw); r=f"{s.d}/guests/{i}"; os.makedirs(r+"/usr/lib/apt",exist_ok=True); open(r+"/usr/lib/apt/apt-helper","w").close(); os.chmod(r+"/usr/lib/apt/apt-helper",0o755)
    open(r+"/etc/os-release","w").write(f'ID=debian\nPRETTY_NAME="Debian GNU/Linux 12 ({ver})"\nVERSION_ID="12"\nVERSION_CODENAME={ver}\n'); os.makedirs(r+"/etc/apt/sources.list.d",exist_ok=True); open(r+"/etc/apt/sources.list","w").write(f"deb http://deb.debian.org/debian {ver} main\ndeb http://deb.debian.org/debian-security {ver}-security main\n")
SRC=lambda s,i: open(f"{s.d}/guests/{i}/etc/apt/sources.list").read()
def w_later():
    import datetime as D
    s=C("later"); s.g(101,"a"); M=mod(s); one=lambda p,v: p=="*" or ("/" in p and (v-int(p.split("/")[0]))%4==0) or (".." in p and int(p.split("..")[0])<=v<=int(p.split("..")[1])) or (p.isdigit() and int(p)==v)
    def hit(line,d): w,y,m,x=re.fullmatch(r"(?:(\S+) )?(\S+)-(\S+?)-(\S+) \S+",line).groups(); return (not w or M.DAYS[d.weekday()] in w.split(",")) and all(any(one(p,v) for p in part.split(",")) for part,v in((y,d.year),(m,d.month),(x,d.day)))
    base=lambda d,days,nth: d.weekday() in days and (d.day<29 and (d.day+6)//7 in nth or -1 in nth and (d+D.timedelta(7)).month!=d.month); odd=[]
    for t in("2-tue+3","2-tue+20","4-fri+9","last-sun+5","last-sun+20","1-mon+28"):
        m=M.moments(t); L=M.cal_lines(m["days"],"06:00",(),m["nth"],m["after"]); odd+=[(t,str(d)) for d in(D.date(2027,1,1)+D.timedelta(i) for i in range(1500)) if any(hit(x,d) for x in L)!=base(d-D.timedelta(m["after"]),m["days"],m["nth"])]
        if M.cal_read("[Timer]\n"+M.cal_unit(L,[],M.cal_word(m["days"],m["nth"],m["after"])))!={**m,"time":"06:00"}: odd.append(t)
    s.st=None; s.j={}; s.rc=0; s.out=str(odd); s.t("so many days after a weekday: right on every day of four years, also past the end of a month, and read back",not odd); s.t("a plain line where that is possible",M.cal_lines([1],"06:00",(),[2],3)==["Fri *-*-11..17 06:00"])
    s.t("changed by hand is not ours",bool(deny(lambda: M.cal_read("# 2-tue+3\nOnCalendar=Fri *-*-12..18 06:00")))); s.t("nonsense is refused",not any(M.moments(x) for x in("2-tue+0","2-tue+29","tue+3","2-tue+3,3-tue","15+3"))); s.t("in words",[M.cal_text(M.moments(x)) for x in("2-tue+3","2-tue+1","1-mon+2")]==["3 dagen na de updatedag van Microsoft","1 dag na de updatedag van Microsoft","2 dagen na de eerste maandag van de maand"])
def w_up():
    s=C("hoofd"); deb(s,101,"goed"); deb(s,102,"andere"); s.g(103,"nieuw"); s.pu("upgrade","101")
    s.t("to the next version: snapshot, upgrade, restart",s.r(101)=="ok" and "Debian 12 naar 13" in s.j["101"]["msg"] and "trixie main" in SRC(s,101) and "trixie-security" in SRC(s,101) and "bookworm" not in SRC(s,101) and G(s,101).get("reboots")==1 and len(s.calls("pct snapshot 101"))==1 and s.rc==0)
    s.t("only that machine, and the way back is named","bookworm" in SRC(s,102) and not s.calls("snapshot 102") and "nightshift rollback 101" in W(s,"101")); s.t("in the list of what changed",["bash","1.0","2.0"] in [x[:3] for x in json.load(open(sorted(glob.glob(f"{s.d}/log/*/packs/101.json"))[-1]))["done"]])
    q=lambda: json.load(open(sorted(glob.glob(s.d+"/log/20*/plan.json"))[-1]))["cfg"]["parallel"]; n=q(); s.pu("upgrade","103","--parallel","3"); s.t("one at a time per node, unless asked",(n,q())==(1,3))
    s.pu("upgrade","103"); s.t("already there: says so",s.r(103)=="skipped" and "Debian 11 en 12" in s.j["103"]["msg"])
    for w in("all","linux","lxc","node:pve1","tag:x","web*","pve1","external"): s.pu("upgrade",w); s.t("never a group or a host: "+w,s.rc==2 and "bookworm" in SRC(s,102))
    os.environ["PVU_BY"]="planning"; s.pu("upgrade","102"); s.t("never from a schedule",s.rc==2 and "met de hand" in s.out); del os.environ["PVU_BY"]
    s.c["debianpm"]="die \"unsupported debian version '$version'\\n\" if !($version >= 4 && $version <= 12);"; s.save(); s.pu("upgrade","102"); s.t("not when this Proxmox cannot start it",s.r(102)=="skipped" and "werk eerst de host bij" in s.j["102"]["msg"] and "bookworm" in SRC(s,102))
    s=C("hoofd2"); deb(s,101,"past-niet",st={"remv":["nginx"],"up":["bash"]}); deb(s,102,"rekent-niet","pve2",st={"nocalc":1}); deb(s,103,"vast","pve3"); x=G(s,103); x["hold"]=["nginx"]; json.dump(x,open(s.d+"/guests/103/state.json","w")); s.pu("upgrade","101,102,103" if False else "101","102","103")
    s.t("does not fit: nothing touched, no snapshot",all(s.r(i)=="skipped" and "bookworm" in SRC(s,i) and G(s,i)["up"]==["a"] for i in(101,102,103)) and "zou verwijderen: nginx" in s.j["101"]["msg"] and "staan vast" in s.j["103"]["msg"] and not s.calls("snapshot"))
    s=C("hoofd3"); deb(s,101,"hikt",st={"fail":1}); deb(s,102,"stuk","pve2",st={"fail":9,"stubborn":["foo"]}); deb(s,103,"stil","pve3",st={"set":{"noroute":1}}); s.pu("upgrade","101","102","103")
    s.t("a stumble is repaired",s.r(101)=="ok" and "trixie" in SRC(s,101)); s.t("goes wrong: snapshot back",s.r(102)=="rolledback" and "next" in G(s,102) and len(s.calls("pve2 pct rollback 102"))==1 and open(s.d+"/status/102").read()=="running")
    s.t("no network afterwards: snapshot back",s.r(103)=="rolledback" and "geen netwerk" in s.j["103"]["msg"] and "next" in G(s,103) and s.j["103"]["sys"]=="Debian 12"); s.pu("report"); s.t("report",s.rc in(0,1) and "teruggezet" in s.out)
    s=C("hoofd4",nosnap=[101,102]); deb(s,101,"dump",backup=None); deb(s,102,"dumpstuk","pve2",st={"fail":9,"stubborn":["foo"]},backup=1); s.pu("upgrade","101","102")
    s.t("no snapshot: always a new backup",s.r(101)=="ok" and len(s.calls("pve1 vzdump 101"))==len(s.calls("pve2 vzdump 102"))==1); s.t("wrong then: failed, and how to go back",s.r(102)=="failed" and "--from-backup" in W(s,"102"))
    s.pu("run","102"); s.t("broken off halfway: ordinary updates keep off",s.r(102)=="failed" and "halverwege" in s.j["102"]["msg"]); s.pu("check","102"); s.t("and looking says so","halverwege" in W(s,"102"))
    x=G(s,102); x["next"]["fail"]=0; json.dump(x,open(s.d+"/guests/102/state.json","w")); s.pu("repair","102"); s.pu("upgrade","102"); s.t("starting it again finishes it",s.r(102)=="ok" and "next" not in G(s,102) and "trixie" in SRC(s,102)); s.pu("run","102"); s.t("after that everything as usual",s.r(102) in("ok","uptodate"))
    s=C("hoofd7"); deb(s,101,"doof",st={"fail":0,"nocalc":0,"mb":100}); os.remove(s.d+"/guests/101/usr/lib/apt/apt-helper"); y=SRC(s,101); s.pu("upgrade","101"); s.t("stopped before anything changed: sources as they were",s.r(101)!="ok" and SRC(s,101)==y)
    s=C("hoofd5",nosnap=[101],dumpfail=1); deb(s,101,"zonder",backup=None); s.pu("upgrade","101"); s.t("without a way back it does not happen",s.r(101) in("failed","skipped") and "bookworm" in SRC(s,101) and G(s,101)["up"]==["a"])
    s=C("hoofd6"); deb(s,101,"a"); M=mod(s); inv=M.inventory()[1]; ok=M.clean_spec({"act":"upgrade","pick":["101"]},inv); s.out=str(ok); s.t("a new version counts as updated in the overview",M.mode_of({"mode":"upgrade"},{"result":"ok"})=="run" and M.mode_of({"mode":"upgrade"},{"result":"skipped"})=="upgrade"); s.t("from the page",M.spec_argv(ok)[:2]==["upgrade","101"] and M.role_for("start",{"spec":ok})==3 and all(deny(lambda q=q: M.clean_spec({"act":"upgrade",**q},inv)) for q in({"os":["linux"]},{"pick":["host:pve1"]},{"pick":["101"],"also":["101"]})))
    s=C("hoofd8"); deb(s,101,"vreemd"); r=s.d+"/guests/101"; F=r+"/etc/apt/sources.list.d/eigen.list"; open(F,"w").write("deb https://eigen.example/repo/debian bookworm main\n")
    open(r+"/usr/lib/apt/apt-helper","w").write('#!/bin/sh\ncase "$*" in *eigen.example*trixie*) exit 100 ;; esac\n'); s.pu("upgrade","101")
    s.t("a repo of somebody else without the new version stays and is named, also when its address ends in /debian",s.r(101)=="ok" and "trixie main" in SRC(s,101) and "bookworm" in open(F).read() and "eigen.example" in W(s,"101"))
    s=C("hoofd9"); r=s.d+"/x"; os.makedirs(r+"/etc/apt/sources.list.d"); os.makedirs(r+"/etc/apt/keyrings"); src=open(os.path.dirname(H)+"/agent.sh").read(); src=src[:src.index("\ncase $1 in\n  probe)")]
    for x in("sources.list","keyrings/docker.asc"): open(r+"/etc/apt/"+x,"w").write("x\n")
    p=subprocess.run(["/bin/dash"],input=src+'\nmkdir -p "$W"; UPBK=$D/bk BK=$D/bk UPDUE=1; keep_copy "$R/etc/apt/sources.list"; keep_copy "$R/etc/apt/keyrings/docker.asc"; up_undo\n',env=dict(os.environ,PVU_ROOT=r),capture_output=True,text=True)
    s.out=str(p); s.t("back to the old sources: a key does not end up between them",os.path.exists(r+"/etc/apt/sources.list") and os.listdir(r+"/etc/apt/sources.list.d")==[])
def ubu(s,i,name,node="pve1",st=None,src=None,g=None,**kw):      # deb822 is what 24.04 itself uses, 22.04 has one line per entry; both occur
    deb(s,i,name,node,st={"to":"noble","from":"Ubuntu:24.04/noble",**(st or {})},**kw); r=f"{s.d}/guests/{i}"
    open(r+"/etc/os-release","w").write('ID=ubuntu\nID_LIKE=debian\nPRETTY_NAME="Ubuntu 22.04.5 LTS"\nVERSION_ID="22.04"\nVERSION="22.04.5 LTS (Jammy Jellyfish)"\nVERSION_CODENAME=jammy\n')
    open(r+"/etc/apt/sources.list","w").write(src if src is not None else "".join(f"deb http://nl.archive.ubuntu.com/ubuntu jammy{x} main universe\n" for x in("","-updates"))+"deb http://security.ubuntu.com/ubuntu jammy-security main\n")
    x=G(s,i); x.update(g or {}); json.dump(x,open(r+"/state.json","w")); return r
def w_ubuntu():
    no=lambda *x: '#!/bin/sh\ncase "$*" in '+"|".join(f"*{y}*noble*" for y in x)+') exit 100 ;; esac\n'; helper="/usr/lib/apt/apt-helper"
    s=C("ub"); r=ubu(s,101,"goed",g={"enabled":["systemd-resolved"]}); ubu(s,102,"andere"); D=r+"/etc/apt/sources.list.d/"
    open(D+"derde.list","w").write("deb [arch=amd64] https://derde.example/apt jammy main\n"); open(D+"ppa.sources","w").write("Types: deb\nURIs: https://ppa.example/x/ubuntu\nSuites: jammy\nComponents: main\n"); open(D+"wel.list","w").write("deb https://wel.example/linux/ubuntu jammy stable\n"); open(D+"los.list","w").write("deb https://los.example/apt stable main\n")
    open(r+helper,"w").write(no("derde.example","ppa.example")); s.pu("upgrade","101"); c=open(r+"/calls").read(); L=lambda f: open(D+f).read()
    s.t("Ubuntu 22.04 to 24.04: snapshot, upgrade, restart",s.r(101)=="ok" and "van Ubuntu 22.04 naar 24.04" in s.j["101"]["msg"] and s.j["101"]["sys"]=="Ubuntu 24.04" and "jammy" not in SRC(s,101) and "nl.archive.ubuntu.com/ubuntu noble-updates main universe" in SRC(s,101) and "noble-security" in SRC(s,101) and G(s,101).get("reboots")==1 and len(s.calls("pct snapshot 101"))==1)
    s.t("only that machine","jammy" in SRC(s,102) and not s.calls("snapshot 102")); s.t("what has no version for it goes off and is named, the rest comes along or stays",L("derde.list")=="# deb [arch=amd64] https://derde.example/apt jammy main\n" and L("ppa.sources").startswith("Enabled: no\nTypes: deb") and "ubuntu noble stable" in L("wel.list") and L("los.list")=="deb https://los.example/apt stable main\n" and all(x in W(s,"101") for x in("deze repo gaat uit","derde.example","ppa.example")) and "wel.example" not in W(s,"101"))
    s.t("the DNS resolver comes along in the same step",re.search(r"apt-get (?!.* -s ).*full-upgrade systemd-resolved",c) and "DNSStubListener=no" in open(r+"/run/systemd/resolved.conf.d/nightshift.conf").read()); s.pu("upgrade","102"); s.t("where it is off it is not added","full-upgrade systemd-resolved" not in open(s.d+"/guests/102/calls").read())
    s.pu("upgrade","101"); s.t("24.04 goes no further here",s.r(101)=="skipped" and "Ubuntu 22.04" in s.j["101"]["msg"])
    s=C("ub2"); U="Types: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports/\nSuites: jammy jammy-updates\nComponents: main\n\nTypes: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports/\nSuites: jammy-security\nComponents: main\n"
    r=ubu(s,101,"ports",src=""); open(r+"/etc/apt/sources.list.d/ubuntu.sources","w").write(U); q=ubu(s,102,"cloud","pve2",kind="vm",src="deb http://spiegel.example/ubuntu jammy main\ndeb http://spiegel.example/ubuntu jammy-updates main\n",g={"pkgs":["bash","nginx","grub-pc"]}); os.makedirs(q+"/etc/cloud",exist_ok=True); open(q+"/etc/cloud/build.info","w").write("x\n")
    s.pu("upgrade","101","102"); s.t("sources of the new kind, and those for other processors",s.r(101)=="ok" and open(r+"/etc/apt/sources.list.d/ubuntu.sources").read()==U.replace("jammy","noble")); s.t("a mirror of your own, in a virtual machine",s.r(102)=="ok" and SRC(s,102).count("spiegel.example/ubuntu noble")==2)
    s.t("a cloud image: the boot loader asks nothing","cloud_style_installation boolean true" in open(q+"/debconf").read() and not os.path.exists(r+"/debconf"))
    s=C("ub3"); bad=[("rabbit",{"pkgs":["bash","rabbitmq-server"]},"RabbitMQ"),("muur",{"pkgs":["bash","ufw","iptables-persistent"]},"ufw en iptables-persistent"),("bureau",{"pkgs":["bash","ubuntu-desktop-minimal"]},"alleen met Ubuntu Server"),("vast",{"hold":["nginx"]},"staan vast"),("kapot",{"half":["foo"]},"kapot")]
    for n,(name,g,_) in enumerate(bad): ubu(s,101+n,name,g=g)
    r=ubu(s,110,"spiegel",src="deb http://spiegel.example/ubuntu jammy main\ndeb http://spiegel.example/ubuntu jammy-security main\n"); open(r+helper,"w").write(no("spiegel.example")); os.makedirs(ubu(s,111,"mappen")+"/bin"); os.makedirs(ubu(s,112,"aufs")+"/var/lib/docker/aufs")
    bad=[(101+n,x[2]) for n,x in enumerate(bad)]+[(110,"nog niet voor noble"),(111,"usrmerge"),(112,"aufs")]; s.pu("upgrade",*[str(i) for i,_ in bad])
    s.t("what stands in the way is said, and nothing was touched",[i for i,w in bad if not(s.r(i)=="skipped" and w in s.j[str(i)]["msg"] and "Ubuntu 24.04" in s.j[str(i)]["msg"] and "noble" not in SRC(s,i))]==[] and not s.calls("snapshot"))
    s=C("ub4"); ubu(s,101,"stuk",st={"fail":9,"stubborn":["foo"]}); s.pu("upgrade","101"); s.t("goes wrong: snapshot back",s.r(101)=="rolledback" and "next" in G(s,101) and s.j["101"]["sys"]=="Ubuntu 22.04" and len(s.calls("pct rollback 101"))>0)
    s.c["ubuntupm"]="my $known_versions = {\n    '23.10' => 1,\n    '22.04' => 1, # jammy LTS\n};\ndie \"unsupported Ubuntu version '$version'\\n\" if !$known_versions->{$version};"; s.save(); ubu(s,102,"oud"); s.pu("upgrade","102"); s.t("not when this Proxmox cannot start it",s.r(102)=="skipped" and "Ubuntu 24.04 nog niet starten" in s.j["102"]["msg"] and "jammy" in SRC(s,102))
    s.c["ubuntupm"]=s.c["ubuntupm"].replace("'23.10' => 1,","'24.04' => 1, # noble LTS"); s.save(); s.pu("upgrade","102"); s.t("a Proxmox that knows it: goes",s.r(102)=="ok")
def w_wake():
    s=C("wakker"); s.g(101,"aan"); s.g(102,"uit",status="stopped"); st=lambda i: open(f"{s.d}/status/{i}").read()
    s.pu("check","all","--start-stopped"); f=s.d+"/log/gewekt.json"; s.t("nothing left to remember afterwards",st(102)=="stopped" and json.load(open(f))=={})
    M=mod(s); seen=lambda: {r["key"]:r for r in M.machines(M.Runs().all())[2] if r["kind"]!="host"}; rows=seen(); s.t("what was seen stays visible although it is off",rows["102"]["u"]==2 and rows["102"].get("peek"))
    F=M.Follow(None); live={"101":{"status":"running"},"102":{"status":"stopped"}}; [F.stopped(rows,live) for _ in range(4)]; rows=seen(); s.t("also after the background service looked",rows["102"]["u"]==2)
    open(s.d+"/status/102","w").write("running"); json.dump({"102":{"at":time.time(),"run":"weg"}},open(f,"w"))
    s.pu("check","101"); s.t("left on by a run that was broken off: off again",json.load(open(f))=={} and st(102)=="stopped")
    open(s.d+"/status/102","w").write("running"); json.dump({"102":{"at":time.time()-90000,"run":"weg"}},open(f,"w")); s.pu("check","101"); s.t("turned on by somebody since: stays on",json.load(open(f))=={} and st(102)=="running")
def w_plan():
    s=C("dagen"); s.g(101,"a"); M=mod(s); U=M.UNITS=M.Path(s.d+"/units") if hasattr(M,"UNITS") else None
    for t,want in(("mon,thu",["Mon,Thu *-*-* 06:00"]),("1,15,last",["*-*-01,15 06:00","*-*~01 06:00"]),("2-tue",["Tue *-*-08..14 06:00"]),("last-sun",["Sun *-*~07/1 06:00"]),("1-mon,3-mon",["Mon *-*-01..07,15..21 06:00"])):
        m=M.moments(t); L=M.cal_lines(m["days"],"06:00",m["dates"],m["nth"]); b=M.cal_read("".join(f"OnCalendar={x}\n" for x in L)); s.out=str((m,L,b)); s.t(t,L==want and b["time"]=="06:00" and all(b[k]==m[k] if k=="after" else sorted(b[k])==sorted(m[k]) for k in m))
    s.t("nonsense is refused",not any(M.moments(x) for x in("32","0","5-mon","1-mon,3-tue","mon,1","","maandag"))); s.t("changed by hand is not ours",all(deny(lambda x=x: M.cal_read("OnCalendar="+x)) for x in("weekly","Mon..Fri 03:00","*-01-01 03:00")))
    was=os.environ.get("TZ"); gap=lambda *a,z="Europe/Amsterdam",**k: (os.environ.update(TZ=z),time.tzset(),M.cal_gap(*a,today=(2027,1,1),**k))[2]; every=range(7)
    got=[gap(every,"02:30"),gap([6],"02:00",(),(-1,)),gap(every,"02:30",(1,28,-1)),gap([6],"02:30",(),(4,)),gap(every,"02:30",z="America/New_York")]; s.out=str(got)
    s.t("summer time: that night an hour later",got==[["Sun *-03-25,26,27,28,29,30,31 03:30"],["Sun *-03-25,26,27,28,29,30,31 03:00"],["Sun *-03-28,31 03:30"],["Sun *-03-25,26,27,28 03:30"],["Sun *-03-08,09,10,11,12,13,14 03:30"]])
    s.t("only where an hour goes missing",not any((gap(every,"03:00"),gap(every,"22:00"),gap([0,1],"02:30"),gap([6],"02:30",(),(1,)),gap(every,"02:30",(1,15)),gap(every,"02:30",z="UTC"))))
    os.environ.pop("TZ") if was is None else os.environ.update(TZ=was); time.tzset(); t="[Timer]\n"+M.cal_unit(M.cal_lines([6],"02:30",(),(-1,)),["Sun *-03-25 03:30"]); s.t("and it still reads as what was chosen",M.cal_read(t)=={"days":[6],"time":"02:30","dates":[],"nth":[-1],"after":0})
    s.t("in words",M.cal_text(dict(M.moments("1,15,last")))=="dag 1 en 15 van de maand en de laatste dag" and M.cal_text(M.moments("2-tue"))=="tweede dinsdag van de maand" and M.cal_text(M.moments("last-sun,1-sun"))=="eerste en laatste zondag van de maand")
if __name__=="__main__":
    for g in sys.argv[1:] or [x for x in globals() if x.startswith("w_")]:
        try: globals()[g]()
        except Exception as e: import traceback; traceback.print_exc(); res.append(False); print("  FAIL",g,e)
    print(f"{sum(res)} passed {len(res)-sum(res)} failed")
    if all(res): shutil.rmtree(T)
    sys.exit(not all(res))
