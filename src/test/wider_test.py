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
def w_ext():
    s=C("buiten"); s.g(101,"a",state={"up":["a"]}); buiten(s); cfg(s,'[external]\nweb = "root@10.9.8.7 thuis"\ndb = "ik@10.9.8.8:2222"\n')
    s.pu("check","all"); s.t("they simply come along",s.j["ext:web"]["updated"]==1 and s.r("ext:db")=="ok" and s.r(101)=="ok" and B(s,"web")["up"]==["a"] and any("-p 2222" in x for x in s.calls("ssh ")) )
    s.pu("run","external","--snapshot"); s.t("updated, and honest about the safety net",set(s.j)=={"ext:web","ext:db"} and s.r("ext:web")==s.r("ext:db")=="ok" and B(s,"web")["up"]==[] and "geen vangnet" in W(s,"ext:web") and "Zonder vangnet bijgewerkt" in s.out)
    s.pu("run","ext:web","--with-backup"); s.t("only with a backup: then not",s.r("ext:web")=="skipped" and "buiten Proxmox" in s.j["ext:web"]["msg"])
    s.pu("check","web"); s.t("by name",set(s.j)=={"ext:web"} and s.r("ext:web")=="uptodate"); s.pu("check","tag:thuis"); s.t("by tag",set(s.j)=={"ext:web"})
    s.pu("run","all","--not","external"); s.t("and can be left out",set(s.j)=={"101"})
    f=s.d+"/buiten/web"; os.makedirs(f+"/var/run",exist_ok=True); open(f+"/var/run/reboot-required","w").close(); s.pu("run","web","--reboot"); s.t("restart",B(s,"web").get("reboots")==1 and not s.j["ext:web"]["reboot"])
    s.pu("rollback","web"); s.t("nothing to go back to",s.rc==2); s.pu("list"); s.t("list",re.search(r"ext +web .*ja",s.out) and s.rc==0); s.pu("cleanup"); s.t("cleaning up passes it by",s.rc==0)
    cfg(s,'[external]\nweb = "root@10.9.8.9"\nweg = "root@10.9.8.10"\n[machines."ext:web"]\nextras = ["docker"]\n'); s.pu("check","external"); s.t("no key: says what to do",s.r("ext:web")=="skipped" and "ssh-copy-id" in s.j["ext:web"]["msg"] and "No route" in s.j["ext:weg"]["msg"]); s.t("the address is not in what everybody may read",not any("10.9.8" in x["msg"] for x in s.j.values()))
    for x in('web = "root@10.0.0.2"','web = "-oProxyCommand=x"','web = "root@h; reboot"','101 = "root@h"','web = 5','web = "root@127.0.0.1"'):
        cfg(s,f"[external]\n{x}\n"); s.pu("check","all"); s.t("refused: "+x,s.rc==2)
    cfg(s,'[external]\nweb = "root@10.9.8.7 canary"\n'); s.pu("check","all"); M=mod(s); inv=M.inventory()[1]; e=next(g for g in inv if g["key"]=="ext:web"); s.t("in the web interface",e["kind"]=="ext" and e["tags"]==["canary"] and inv[-1]["kind"]=="host")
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
def w_up():
    s=C("hoofd"); deb(s,101,"goed"); deb(s,102,"andere"); s.g(103,"nieuw"); s.pu("upgrade","101")
    s.t("to the next version: snapshot, upgrade, restart",s.r(101)=="ok" and "Debian 12 naar 13" in s.j["101"]["msg"] and "trixie main" in SRC(s,101) and "trixie-security" in SRC(s,101) and "bookworm" not in SRC(s,101) and G(s,101).get("reboots")==1 and len(s.calls("pct snapshot 101"))==1 and s.rc==0)
    s.t("only that machine, and the way back is named","bookworm" in SRC(s,102) and not s.calls("snapshot 102") and "nightshift rollback 101" in W(s,"101")); s.t("in the list of what changed",["bash","1.0","2.0"] in [x[:3] for x in json.load(open(sorted(glob.glob(f"{s.d}/log/*/packs/101.json"))[-1]))["done"]])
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
        m=M.moments(t); L=M.cal_lines(m["days"],"06:00",m["dates"],m["nth"]); b=M.cal_read("".join(f"OnCalendar={x}\n" for x in L)); s.out=str((m,L,b)); s.t(t,L==want and b["time"]=="06:00" and all(sorted(b[k])==sorted(m[k]) for k in m))
    s.t("nonsense is refused",not any(M.moments(x) for x in("32","0","5-mon","1-mon,3-tue","mon,1","","maandag"))); s.t("changed by hand is not ours",all(deny(lambda x=x: M.cal_read("OnCalendar="+x)) for x in("weekly","Mon..Fri 03:00","*-01-01 03:00")))
    s.t("in words",M.cal_text(dict(M.moments("1,15,last")))=="dag 1 en 15 van de maand en de laatste dag" and M.cal_text(M.moments("2-tue"))=="tweede dinsdag van de maand" and M.cal_text(M.moments("last-sun,1-sun"))=="eerste en laatste zondag van de maand")
if __name__=="__main__":
    for g in sys.argv[1:] or [x for x in globals() if x.startswith("w_")]:
        try: globals()[g]()
        except Exception as e: import traceback; traceback.print_exc(); res.append(False); print("  FAIL",g,e)
    print(f"{sum(res)} passed {len(res)-sum(res)} failed")
    if all(res): shutil.rmtree(T)
    sys.exit(not all(res))
