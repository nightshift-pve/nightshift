# Apps that were put in a machine by a script or by hand: recognising, comparing, updating, repairing and putting back
import sys,os,re,json
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/agent_test.py").read().split('print("enterprise-repo")')[0].replace("/roots","/roots-apps"+"".join(sys.argv[1:2]))
exec(compile(src,"agent_test","exec"))
from concurrent.futures import ThreadPoolExecutor
X="extras=apps"; RAW="https://raw.githubusercontent.com/community-scripts/ProxmoxVE/main"
GH=lambda r,v:{f"https://github.com/{r}/releases/latest":f"https://github.com/{r}/releases/tag/{v}"}
SCRIPT='''#!/usr/bin/env bash
APP="Demo"
var_cpu="${var_cpu:-4}"
var_ram="${var_ram:-6144}"
R=$PVU_ROOT
msg_ok() { echo -e "\\033[32m $* \\033[0m"; }
check_for_gh_release() { [[ "$(cat $R/root/.demo)" != "2.0" ]]; }
fetch_and_deploy_gh_release() { echo 2.0 >$R/root/.demo; }
catch_errors() { set -e; }
catch_errors

function update_script() {
  check_container_storage
  if check_for_gh_release "demo" "own/demo"; then
    echo "$PHS_SILENT $TERM $(id -u >/dev/null; echo ok)" >>$R/ran
    clear
    fetch_and_deploy_gh_release "demo" "own/demo"
    BODY
    msg_ok "Updated successfully!"
  fi
  exit
}
check_container_storage() { :; }

start
'''
def cs(name,body=":",ver="1.0",new="v2.0",entry=None,script=SCRIPT,web=None,**st):
    w={RAW+"/ct/demo.sh":script.replace("\nstart\n","\nstart() { update_script; }\nstart\n").replace("BODY",body),**GH("own/demo",new),**(web or {})}
    r=mk(name,dict({"web":w,"ports":[22,80],"http":{"80":"200"},"runs":["demo.service"]},**st)); os.makedirs(r+"/usr/bin",exist_ok=True); os.makedirs(r+"/root"); os.makedirs(r+"/tmp")
    open(r+"/usr/bin/update","w").write(entry or f'bash -c "$(curl -fsSL {RAW}/ct/demo.sh)"\n')
    if ver: open(r+"/root/.demo","w").write(ver+"\n")
    return r
def st(r,**k): x=json.load(open(r+"/state.json")); x.update(k); json.dump(x,open(r+"/state.json","w"))
ver=lambda r:rd(r+"/root/.demo").strip()
def rows(r,f): p=r+"/var/lib/pve-update/work/"+f; return rd(p).split("\n")[:-1] if os.path.exists(p) else []
def a1():
    r=cs("goed"); d=go(r,"check"); t("without the extra: pointed out, nothing looked up",W(d,"--extras apps") and d["apn"]=="0" and ver(r)=="1.0",d)
    d=go(r,"check",X); t("check: shows what is ready and changes nothing",d["apn"]=="1" and d["extra"]=="1" and "1 app" in d["msg"] and d["appr"]=="demo|1.0|v2.0|4|6144" and "demo|1.0|v2.0|0" in rows(r,"pkr") and ver(r)=="1.0" and not os.path.exists(r+"/ran"),d)
    d=go(r,"update",X); t("updating packages leaves the app alone, but names it",ver(r)=="1.0" and d["appr"].startswith("demo|") and d["result"]=="uptodate",d)
    d=go(r,"apps","only=demo"); t("app updated, by its own updater, with nobody there",d["result"]=="ok" and d["updated"]=="1" and ver(r)=="2.0" and rd(r+"/ran").split()==["1","dumb","ok"] and rows(r,"pkd")==["demo|1.0|2.0|0"] and d["msg"]=="demo bijgewerkt" and "\033" not in d["log"],d)
    t("a new major version is mentioned",W(d,"demo van 1.0 naar 2.0"),d)
    d=go(r,"apps"); t("second time nothing",d["result"]=="uptodate" and d.get("changed")!="1",d)
    r=cs("host"); d=go(r,"check",X,"role=host"); t("never on a Proxmox host",not d.get("appr") and "github" not in rd(r+"/calls"),d)
    L=lambda n: SCRIPT.replace("\nstart\n","\necho x >>$R/lib; if [ $(wc -l <$R/lib) -ge %d ]; then start() { update_script; }; fi\nstart ;\n"%n)
    r=cs("hik",script=L(3)); d=go(r,"apps"); t("the library of the updater cannot be fetched for a moment: waits and tries again",d["result"]=="ok" and ver(r)=="2.0" and len(rd(r+"/lib").split())==3,d)
    r=cs("storing",script=L(9)); d=go(r,"apps"); t("stays away: failed because of the network, and not 'the updater skips this version'",d["result"]=="failed" and d["appwhy"]=="net" and "waren niet op te halen" in d["msg"] and not d.get("apphold") and ver(r)=="1.0",d)
    r=cs("veilig"); d=go(r,"check",X,"sec=1"); t("security only: apps wait",not d.get("appr"),d)
    r=cs("vast"); d=go(r,"check",X,"appoff=demo,iets"); t("on hold: does not come along",d["appr"]=="" and not d["warn"],d)
    r=cs("ster"); d=go(r,"check",X,"appoff=dem%"); e=go(r,"apps","appoff=dem%"); t("on hold with a star: does not come along either",d["appr"]=="" and ver(r)=="1.0",(d,e))
    r=cs("ster2"); d=go(r,"check",X,"appoff=em%"); t("and only names that begin like that",d["appr"].startswith("demo|"),d)
def a2():
    for n,e in (("spiegel",'bash -c "$(curl -fsSL https://git.community-scripts.org/community-scripts/ProxmoxVE/raw/branch/main/ct/demo.sh)"\n'),("tteck",'bash -c "$(wget -qLO - https://github.com/tteck/Proxmox/raw/main/ct/demo.sh)"\n'),
        ("nieuw",f'#!/usr/bin/env bash\nexport SCRIPT_SLUG="demo"\nexport UPDATE_SCRIPT_NAME="demo"\nexport COMMUNITY_SCRIPTS_URL="{RAW}"\n'),("hernoemd",f'bash -c "$(curl -fsSL {RAW}/ct/alpine-demo.sh)"\n'),("versie",f'bash -c "$(curl -fsSL {RAW}/ct/demo-v5.sh)"\n')):
        d=go(cs("in-"+n,entry=e),"check",X); t(f"entry of the kind '{n}' is understood",(d["appr"]+"|").split("|")[1:3]==["1.0","v2.0"],d)
    r=cs("anders",entry="#!/bin/sh\necho van mijzelf\n"); d=go(r,"check",X); t("an update command of someone else is left alone",not d["appr"] and not d["warn"],d)
    r=cs("http",entry='bash -c "$(curl http://community-scripts.example/ct/iets.sh)"\n'); d=go(r,"check",X); t("no script without https",not d["appr"] and W(d,"niet op te halen"),d)
    d=go(cs("weg",entry=f'curl {RAW}/ct/weg.sh\n'),"check",X); t("script that no longer exists: reported",not d["appr"] and W(d,"app weg: de updater is niet op te halen"),d)
    d=go(cs("scherm",script=SCRIPT.replace("fetch_and_deploy_gh_release","x").replace("check_for_gh_release","true").replace("BODY",'msg_error "Use the built-in updater"')),"check",X); t("updates only on its own page: reported",not d["appr"] and W(d,"eigen interface"),d)
    d=go(cs("vraagt",body='read -r -p "Zeker? " ja'),"check",X); t("updater with a question: not by itself",d["appr"]!="" or W(d,"stelt vragen"),d)
    d=go(cs("vraagt2",script=SCRIPT.replace("BODY",'read -rp "Zeker? " ja').replace("PHS_SILENT","NIETS")),"check",X); t("updater with a question and no answer of its own: not by itself",not d["appr"] and W(d,"stelt vragen"),d)
    d=go(cs("vol",vol=85),"check",X); t("disk above 80%: say so beforehand",not d["appr"] and W(d,"80% vol"),d)
    d=go(cs("gelijk",new="v1.0"),"check",X); t("same version: nothing",d["appr"]=="" and d["apn"]=="0" and not d["warn"],d)
    d=go(cs("pakket",script=SCRIPT.replace("BODY","").replace("check_for_gh_release","true").replace("fetch_and_deploy_gh_release","true")),"check",X); t("script that only updates packages: already done",not d["appr"] and not d["warn"],d)
    d=go(cs("pin",script=SCRIPT.replace('"own/demo"; then','"own/demo" "${RELEASE}" "stays here"; then').replace("APP=",'RELEASE="v1.0"\nAPP=')),"check",X); t("held at a version by the script itself: counts as newest",not d["appr"],d)
def a3():
    r=cs("onbekend",ver=None); d=go(r,"check",X); t("no version to compare: once a week, not counted",d["appr"]=="demo||?|4|6144" and d["apn"]=="0" and "updates" in d["msg"] and "app" not in d["msg"],d)
    open(r+"/root/.demo","w").write(""); d=go(r,"apps"); t("looked with its own updater, change found in its mark",d["result"]=="ok" and d["updated"]=="1" and "demo||2.0|0" in rows(r,"pkd"),d)
    os.remove(r+"/root/.demo"); d=go(r,"check",X); t("and then a week of rest",d["appr"]=="",d)
    LOST=lambda f,e="": SCRIPT.replace('echo 2.0 >$R/root/.demo;',f'if {f}; then echo "  x github: no connection after 3 attempts"; else echo 2.0 >$R/root/.demo; fi;'+e)
    r=cs("kwijt",script=LOST("true")); d=go(r,"apps"); t("connection lost while the updater says all went well: failed, not 'skips this version'",d["result"]=="failed" and d["appwhy"]=="net" and d["appnet"]=="1" and d["appbad"]=="demo|v2.0" and not d.get("apphold") and "geen verbinding" in d["msg"] and not W(d,"slaat versie") and ver(r)=="1.0",d)
    d=go(r,"apps","cure=net","same=1"); t("still away the second time: the same",d["result"]=="failed" and d["appnet"]=="1",d)
    r=cs("toch",script=SCRIPT.replace('echo 2.0 >','echo "curl: (7) Failed to connect to mirror.example port 443, trying another"; echo 2.0 >')); d=go(r,"apps"); t("a hiccup on the way but updated all the same: fine",d["result"]=="ok" and ver(r)=="2.0",d)
    r=cs("slaatover",script=SCRIPT.replace('echo 2.0 >',"echo 1.0 >")); d=go(r,"apps"); t("updater skips this version: no fuss, remembered",d["result"]=="uptodate" and d["apphold"]=="demo|v2.0;" and W(d,"slaat versie v2.0 over"),d)
def a4():
    r=cs("stuk",body="echo 'error: kapot'; false"); d=go(r,"apps"); t("updater fails: reason and version reported",d["result"]=="failed" and "kapot" in d["msg"] and d["appbad"]=="demo|v2.0" and d["appwhy"]=="other" and d["changed"]=="1",d)
    d=go(r,"apps","cure=other","same=1"); t("second attempt without a snapshot: the mark of the new version is taken back first",rd(r+"/ran").count("1 dumb")==2,d)
    for n,b,w,x in (("geheugen","echo 'JavaScript heap out of memory'; exit 134","mem","geheugen"),("krap","exit 113","mem","geheugen"),("schijf","echo 'No space left on device'; exit 1","room","ruimte"),("net","echo 'curl: (6) Could not resolve host: github.com'; exit 6","net","resolve"),("keuze","exit 75","ask","keuze"),
        ("wijziging","echo 'Update blocked by a breaking change. Review the PR'; exit 0","ask","ingrijpende"),("dpkg","echo 'dpkg was interrupted, run it'; exit 100","pkgs","interrupted")):
        d=go(cs("fout-"+n,body=b),"apps"); t(f"cause recognised: {n}",d["result"]=="failed" and d["appwhy"]==w and x in d["msg"],d)
    r=cs("errinfo",body='echo MESSAGE=\\"echt dit\\" >$R/root/x.errinfo; echo error later; exit 1'); d=go(r,"apps"); t("the reason comes from the updater itself when it wrote one down","echt dit" in d["msg"],d)
    r=cs("dienst",body="python3 - <<'P'\nimport json,os\np=os.environ['PVU_ROOT']+'/state.json'; s=json.load(open(p)); s['runs']=[]; s['stopt']=['demo.service']; json.dump(s,open(p,'w'))\nP"); d=go(r,"apps"); t("service left off by the updater: started again",d["result"]=="ok" and json.load(open(r+"/state.json"))["runs"]==["demo.service"],d)
    zet=lambda c:"python3 - <<'P'\nimport json,os\np=os.environ['PVU_ROOT']+'/state.json'; s=json.load(open(p)); "+c+"; json.dump(s,open(p,'w'))\nP"
    for n,c,x in (("web","s['http']={'80':'502'}","webpagina"),("poort","s['ports']=[22]","poort"),("omgevallen","s['failed']=['demo.service']","demo.service"),("dood","s['runs']=[]","demo.service")):
        d=go(cs("na-"+n,body=zet(c)),"apps"); t(f"checked afterwards: {n}",d["result"]=="failed" and "werkt niet goed" in d["msg"] and x in d["msg"],d)
    r=cs("traag",body="sleep 30"); os.environ["PVU_APPMAX"]="1"; d=go(r,"apps"); del os.environ["PVU_APPMAX"]; t("never longer than its limit",d["result"]=="failed" and d["appwhy"]=="slow",d)
    r=cs("achterblijver",body="sleep 25 & disown"); d=go(r,"apps"); t("something left running in the background does not hold us up",d.get("result")=="ok" and ver(r)=="2.0",d)
    r=cs("weinig",free=200); d=go(r,"apps"); t("hardly any room: do not start",d["result"]=="failed" and d["appwhy"]=="room" and d.get("changed")!="1" and not os.path.exists(r+"/ran"),d)
    r=cs("eigen"); import base64 as b; d=go(r,"apps","pre="+b.b64encode(f"echo voor >>{r}/ran".encode()).decode(),"post="+b.b64encode(f"echo na >>{r}/ran".encode()).decode()); t("own command before and after",rd(r+"/ran").split()==["voor","1","dumb","ok","na"],d)
def tool(r,p,text): p=r+"/"+p; os.makedirs(os.path.dirname(p),exist_ok=True); open(p,"w").write("#!/bin/bash\n"+text); os.chmod(p,0o755)
def own(name,web=None,**s): r=mk(name,dict({"web":web or {},"ports":[22]},**s)); os.makedirs(r+"/root"); os.makedirs(r+"/tmp"); return r
def a5():
    r=own("adguard",GH("AdguardTeam/AdGuardHome","v0.107.70")); open(r+"/v","w").write("v0.107.60"); tool(r,"opt/AdGuardHome/AdGuardHome",f'case "$*" in *--version*) echo "AdGuard Home, version $(cat {r}/v)" ;; *--update*) echo v0.107.70 >{r}/v ;; esac\n')
    d=go(r,"check",X); t("AdGuard Home: seen",d["appr"]=="adguard|v0.107.60|v0.107.70||",d); d=go(r,"apps"); t("AdGuard Home: with its own command",d["result"]=="ok" and "adguard|v0.107.60|v0.107.70|0" in rows(r,"pkd"),d)
    r=own("wings",{**GH("pterodactyl/wings","v1.12.0")}); tool(r,"usr/local/bin/wings","echo wings v1.11.0\n"); d=go(r,"check",X); t("Wings: seen",d["appr"]=="wings|v1.11.0|v1.12.0||",d)
    new="#!/bin/bash\necho wings v1.12.0\n"; import hashlib; h=hashlib.sha256(new.encode()).hexdigest(); base="https://github.com/pterodactyl/wings/releases/download/v1.12.0/"
    for n,s,okk in (("goed",h,True),("fout","0"*64,False)):
        r=own("wings-"+n,{**GH("pterodactyl/wings","v1.12.0"),**{base+"wings_linux_"+a:new for a in("amd64","arm64")},base+"checksums.txt":"".join(f"{s}  wings_linux_{a}\n" for a in("amd64","arm64"))}); tool(r,"usr/local/bin/wings","echo wings v1.11.0\n"); d=go(r,"apps")
        t(f"Wings: checksum {n}",(d["result"]=="ok" and "v1.12.0" in rd(r+"/usr/local/bin/wings")) if okk else (d["result"]=="failed" and "v1.11.0" in rd(r+"/usr/local/bin/wings") and "controlesom" in d["msg"]),d)
    atom=lambda *v:{"https://github.com/pterodactyl/panel/releases.atom":"".join(f'<link href="https://github.com/pterodactyl/panel/releases/tag/v{x}"/>\n' for x in v)}
    def panel(n,cur,*v):
        r=own("panel-"+n,atom(*v)); os.makedirs(r+"/var/www/pterodactyl/config"); os.makedirs(r+"/var/www/pterodactyl/public"); open(r+"/var/www/pterodactyl/artisan","w").close(); open(r+"/var/www/pterodactyl/composer.json","w").write('"pterodactyl/panel"'); open(r+"/var/www/pterodactyl/config/app.php","w").write(f"'version' => '{cur}',\n"); return r
    d=go(panel("a","1.11.5","2.1.0","1.12.0","1.11.5"),"check",X); t("Pterodactyl: newest within the same major version",d["appr"]=="pterodactyl|1.11.5|1.12.0||",d)
    d=go(panel("b","1.12.0","2.1.0","1.12.0"),"check",X); t("Pterodactyl: next major version only reported",not d["appr"] and W(d,"nieuwe hoofdversie (2.1.0)"),d)
    r=own("octo",{"https://pypi.org/pypi/OctoPrint/json":'{"info":{"version": "1.11.0"}}'}); open(r+"/v","w").write("1.10.0"); tool(r,"opt/octoprint/bin/pip",f'case $1 in show) echo "Name: OctoPrint"; echo "Version: $(cat {r}/v)" ;; install) echo 1.11.0 >{r}/v ;; esac\n')
    d=go(r,"check",X); t("OctoPrint: seen",d["appr"]=="octoprint|1.10.0|1.11.0||",d); os.makedirs(r+"/root/.octoprint/logs"); L=r+"/root/.octoprint/logs/octoprint.log"
    open(L,"w").write("x - Changing monitoring state from \"Operational\" to \"Printing\"\n"); d=go(r,"apps"); t("OctoPrint: never during a print",d["result"]=="failed" and d["appwhy"]=="busy" and rd(r+"/v")=="1.10.0",d)
    open(L,"a").write("x - Changing monitoring state from \"Finishing\" to \"Operational\"\n"); d=go(r,"apps"); t("OctoPrint: updated after it",d["result"]=="ok" and rd(r+"/v").strip()=="1.11.0",d)
    r=own("wings-twice",{**GH("pterodactyl/wings","v1.12.0")}); tool(r,"usr/local/bin/wings","echo wings v1.12.0\n"); D=r+"/var/lib/pve-update/app.first"; os.makedirs(D)
    for n,x in (("todo","wings|v1.11.0|v1.12.0|wings||\n"),("units.base","wings.service\n"),("web.base",""),("marks.base",""),("failed.base",""),("ports.base","8080\n")): open(f"{D}/{n}","w").write(x)
    d=go(r,"apps","only=wings","cure=other","same=1"); t("second attempt without a snapshot: still broken stays broken",d["result"]=="failed" and "werkt niet goed na de update" in d["msg"] and d["appbad"]=="wings|v1.12.0",d)
    for n in("units.base","ports.base"): open(f"{D}/{n}","w").write("")
    d=go(r,"apps","only=wings","cure=other","same=1"); t("second attempt without a snapshot: well after all is an update",d["result"]=="ok" and d["updated"]=="1" and "wings|v1.11.0|v1.12.0|0" in rows(r,"pkd"),d)
def a6():
    G=T+"/tools"; os.makedirs(G,exist_ok=True)
    def path(r): os.environ["PVU_X"]=r
    for n,x in (("pihole",'''case $1 in -v) echo "Core version is $(cat $PVU_ROOT/v) (Latest: v6.1.0)"; echo "Web version is v6.0.0 (Latest: v6.0.0)" ;; -up) echo v6.1.0 >$PVU_ROOT/v ;; esac'''),
        ("iobroker",'''echo "iobroker $*" >>$PVU_ROOT/calls
case "$1 $2" in "update --updatable") [ -e $PVU_ROOT/klaar ] || printf 'Adapter    "admin"         : 7.1.0    , installed 7.0.0 [Updatable]\\nController "js-controller": 7.0.7    , installed 7.0.6 [Updatable]\\n' ;; "upgrade self") touch $PVU_ROOT/klaar ;; "version "*) echo 7.0.7 ;; esac''')):
        open(f"{G}/{n}","w").write("#!/bin/bash\n"+x+"\n"); os.chmod(f"{G}/{n}",0o755)
    old=globals()["go"]
    def go2(r,mode,*args):
        env=dict(os.environ,PVU_ROOT=r,PVU_PATH=G+":"+H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin",PVU_LOCKWAIT="0",PVU_SETTLE="0"); p=subprocess.run(["dash",H+"/../agent.sh","start",mode,*args],env=env,capture_output=True)
        for _ in range(200):
            o=subprocess.run(["dash",H+"/../agent.sh","poll","0"],env=env,capture_output=True,text=True).stdout; d={}; w=[]
            for l in o.splitlines():
                k,_,v=l.partition("="); (w.append(v) if k=="warn" else d.__setitem__(k,v))
            if d.get("state") in("done","dead"): break
            time.sleep(.1)
        for _ in range(200):        # it has reported "done", but is only gone a moment later
            try: os.kill(int(open(r+"/var/lib/pve-update/work/pid").read()),0)
            except (OSError,ValueError): break
            time.sleep(.05)
        d["warn"]=w; d["log"]=base64.b64decode(d["log"]).decode(); return d
    r=own("pihole"); os.makedirs(r+"/etc/pihole"); open(r+"/v","w").write("v6.0.0"); d=go2(r,"check",X); t("Pi-hole: seen","pihole|v6.0.0|v6.1.0||" in d["appr"],d); d=go2(r,"apps"); t("Pi-hole: updated",d["result"]=="ok" and "pihole|v6.0.0|v6.1.0|0" in rows(r,"pkd"),d)
    r=own("iob"); os.makedirs(r+"/opt/iobroker/iobroker-data"); d=go2(r,"check",X); t("ioBroker: every part seen",d["apn"]=="2" and "iobroker.admin|7.0.0|7.1.0" in d["appr"] and "iobroker.js-controller|7.0.6|7.0.7" in d["appr"],d)
    d=go2(r,"apps"); c=[x for x in rd(r+"/calls").splitlines() if x in("iobroker upgrade --yes","iobroker upgrade admin --yes","iobroker upgrade self --yes","iobroker stop","iobroker start")]; t("ioBroker: parts first, the core while everything stands still",d["result"]=="ok" and d["updated"]=="2" and c[-4:]==["iobroker upgrade admin --yes","iobroker stop","iobroker upgrade self --yes","iobroker start"],{**d,"log":str(c)})
    os.remove(r+"/klaar"); os.remove(r+"/calls"); d=go2(r,"apps","only=iobroker.admin"); c=rd(r+"/calls"); t("ioBroker: what is held or has to wait stays as it is","iobroker upgrade admin --yes" in c and "upgrade self" not in c and "iobroker stop" not in c,{**d,"log":c})
    G=T+"/tools2"; os.makedirs(G)
    for n,x in (("stat",'case "$1 $2" in "-c %U") [ -e "$3" ] && echo anna ;; *) for p in /usr/bin/stat /bin/stat; do [ -x $p ] && exec $p "$@"; done ;; esac'),("runuser",'touch "$PVU_ROOT/as-$2"; shift 3; IK=anna exec "$@"')):
        open(f"{G}/{n}","w").write("#!/bin/bash\n"+x+"\n"); os.chmod(f"{G}/{n}",0o755)
    r=own("octohome",{"https://pypi.org/pypi/OctoPrint/json":'{"info":{"version": "1.11.0"}}'}); open(r+"/v","w").write("1.10.0"); tool(r,"home/anna/oprint/bin/pip",f'echo "${{IK:-root}}" >>{r}/wie; case $1 in show) echo "Version: $(cat {r}/v)" ;; install) echo 1.11.0 >{r}/v ;; esac\n')
    d=go2(r,"check",X); t("OctoPrint in a home folder: seen","octoprint|1.10.0|1.11.0" in d["appr"],d); d=go2(r,"apps"); t("and only ever run by its owner, never by root",d["result"]=="ok" and rd(r+"/v").strip()=="1.11.0" and set(rd(r+"/wie").split())=={"anna"} and os.path.exists(r+"/as-anna"),{**d,"log":rd(r+"/wie")})
def wrap(f):
    global bad
    try: f()
    except Exception: import traceback; traceback.print_exc(); bad+=1
if __name__=="__main__":
    W1=sys.argv[1:]; fs=[a1,a2,a3,a4,a5,a6]; 
    for f in [f for f in fs if not W1 or f.__name__ in W1]: wrap(f)
    print(ok,"passed",bad,"failed"); shutil.rmtree(T,ignore_errors=True) if not bad else None; sys.exit(bad>0)
