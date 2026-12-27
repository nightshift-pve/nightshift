# Switches, software and the newer abilities of the Linux agent.
import os; os.environ.setdefault("PVU_LANG","nl")
import json,os,base64
from concurrent.futures import ThreadPoolExecutor
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/agent_test.py").read()
exec(compile(src.split('print("enterprise-repo")')[0].replace('"/roots"','"/roots-opties"'),"ag","exec"))
S=lambda r: json.load(open(r+"/state.json")); C=lambda r: rd(r+"/calls"); b=lambda x: base64.b64encode(x.encode()).decode()
def los(r,*a): return subprocess.run(["dash",H+"/../agent.sh",*a],env=dict(os.environ,PVU_ROOT=r,PVU_PATH=H+"/gbin:/usr/bin:/bin:/usr/sbin:/sbin"),capture_output=True,text=True).stdout
def proc(r,n,u):
    p=f"{r}/proc/{n}"; os.makedirs(p); open(p+"/maps","w").write("7f00-7f01 r-xp 0000 00:2a 5 /usr/lib/x86_64-linux-gnu/libssl.so.3 (deleted)\n"); open(p+"/cgroup","w").write(f"0::/system.slice/{u}\n")
def uit():
    r=mk("stuk",{"half":["foo"],"up":["a"]}); d=go(r,"check","off=pkgs"); t("repair off: check reports it",W(d,"apt/dpkg is kapot, vanzelf repareren staat uit") and "broken" not in d,d)
    d=go(r,"update","off=pkgs"); t("repair off: nothing done, with an explanation",d["result"]=="failed" and "kies Repareren" in d["msg"] and S(r)["half"]==["foo"] and S(r)["up"]==["a"],d)
    d=go(r,"repair","off=pkgs,ent,keys"); t("clicking Repair yourself does do it",d["result"]=="ok" and not S(r)["half"],d)
    r=mk("botst",{"deps":1,"overwrite":1}); d=go(r,"update","off=conflict"); t("conflict off: only report",W(d,"oplossen staat uit") and "force-overwrite" not in C(r),d)
    r=mk("ent",{"up":["libc6"]},[(D+"pve-enterprise.sources",E9)]); d=go(r,"update","role=host","off=ent"); t("enterprise repo off: stays as it is",rd(r+"/"+D+"pve-enterprise.sources")==E9 and W(d,"omzetten staat uit"),d)
    d=go(r,"check","role=host","off=ent"); t("enterprise repo off: does not count as work","ent" not in d and W(d,"omzetten staat uit"),d)
    L="deb https://repo.saltproject.io/x bookworm main\n"; r=mk("dood",{},[(D+"salt.list",L)]); os.makedirs(r+"/usr/lib/apt"); os.makedirs(r+"/var/lib/pve-update",exist_ok=True); open(r+"/usr/lib/apt/apt-helper","w").write("#!/bin/sh\necho 'E: Failed to fetch x  404  Not Found'\nexit 100\n"); os.chmod(r+"/usr/lib/apt/apt-helper",0o755); open(r+"/var/lib/pve-update/dode-repos","w").write("https://repo.saltproject.io/x bookworm http 1\n"); d=go(r,"update","off=dead"); t("dead repo off: stays",rd(r+"/"+D+"salt.list")==L and W(d,"uitzetten staat uit"),d)
    r=mk("krap",{"free":300,"up":["a"]}); d=go(r,"update","off=room"); t("making room off: report, do update",W(d,"ruimte maken staat uit") and "apt-get clean" not in C(r) and d["updated"]=="1",d)
    r=mk("krap2",{"free":300}); d=go(r,"check"); t("tight disk during a check",W(d,"nog maar 300 MB vrij"),d)
    r=mk("ar",{"auto":["old1","old2"]}); d=go(r,"check","autoremove=0"); t("cleaning up off: shows what can go",W(d,"2 ongebruikte pakketten kunnen weg") and "autorem" not in d,d)
    d=go(r,"update","autoremove=0"); t("cleaning up off: nothing gone",len(S(r)["auto"])==2 and W(d,"2 ongebruikte"),d)
def software():
    r=mk("soft",{"pkgs":["zabbix-agent","telnet","nano","libc6"],"manual":["zabbix-agent","telnet"],"basis":["nano"],"rc":["weg"]}); o=los(r,"software").split(); t("list: chosen by hand, came along, system",{"s=+zabbix-agent","s=+telnet","s=-libc6","s=!nano","s=!bash","eof=1"}==set(o),o)
    d=go(r,"check","drop=zabbix-agent:zabbix-agent"); t("check: shows, removes nothing",d["agents"]=="zabbix-agent" and d["msg"].endswith("zabbix-agent te verwijderen") and "zabbix-agent" in S(r)["pkgs"],d)
    d=go(r,"update","drop=zabbix-agent:zabbix-agent,telnet:telnet"); t("removed during updating",d["agents"]=="telnet zabbix-agent" and S(r)["pkgs"]==["nano","libc6"] and "telnet en zabbix-agent verwijderd" in d["msg"],d)
    d=go(r,"update","drop=telnet:telnet"); t("second time nothing",d["result"]=="uptodate",d)
    r=mk("mee",{"pkgs":["samba"],"sleept":["samba-ad-dc"]}); d=go(r,"remove","drop=samba:samba"); t("parts may go along",d["result"]=="ok" and d["msg"]=="samba verwijderd",d)
    r=mk("mee2",{"pkgs":["curl"],"sleept":["mijnapp"]}); d=go(r,"remove","drop=curl:curl"); t("never anything else",d["result"]=="failed" and W(d,"dan verdwijnt ook: mijnapp") and S(r)["pkgs"]==["curl"],d)
    r=mk("besch",{"pkgs":["openssh-server"]}); d=go(r,"remove","drop=openssh-server:openssh-server"); t("SSH is protected",S(r)["pkgs"]==["openssh-server"] and W(d,"beschermd"),d)
    r=mk("drie",{"pkgs":["salt-minion","telnet","ftp"]}); d=go(r,"remove","drop=salt-minion:salt-minion,telnet:telnet,ftp:ftp"); t("three at once",d["msg"]=="ftp, salt-minion en telnet verwijderd",d)
    r=mk("nodig",{"repo":["htop"]}); d=go(r,"check","need=htop,check-mk-agent","needi=1"); t("missing: reported",d["need"]=="1" and W(d,"'run' installeert het: htop") and W(d,"niet in de repo's: check-mk-agent"),d)
    d=go(r,"update","need=htop","needi=0"); t("installing off: only report",W(d,"installeren staat uit: htop") and "pkgs" not in S(r),d)
    d=go(r,"update","need=htop","needi=1"); t("missing: installed",S(r)["pkgs"]==["htop"] and d["added"].strip()=="htop" and d["msg"]=="0 pakketten, htop geinstalleerd",d)
    r=mk("nodig2",{"repo":["exim"],"botst":["postfix"]}); d=go(r,"update","need=exim","needi=1"); t("installing must not remove anything",W(d,"exim niet geinstalleerd") and "pkgs" not in S(r),d)
def vast():
    r=mk("hold",{"up":["mariadb-server","libc6"],"hold":["eigen"]}); d=go(r,"check","hold=mariadb-server"); t("held: does not count, changes nothing",d["inst"]=="1" and W(d,"vastgezet, dus niet bijgewerkt: mariadb-server") and S(r)["hold"]==["eigen"],d)
    d=go(r,"update","hold=mariadb-server"); t("held: the rest does, hold gone again",S(r)["up"]==["mariadb-server"] and S(r)["hold"]==["eigen"] and W(d,"op hold gezet: eigen") and d["updated"]=="1",d)
    os.makedirs(r+"/var/lib/pve-update",exist_ok=True); open(r+"/var/lib/pve-update/hold.mine","w").write("mariadb-server\n"); s=S(r); s["hold"].append("mariadb-server"); json.dump(s,open(r+"/state.json","w"))
    d=go(r,"update"); t("after an update that was broken off: hold cleaned up",S(r)["hold"]==["eigen"] and S(r)["up"]==[],d)
    r=mk("holdmee",{"up":["php-common","a"],"repo":["php-gd"],"trekt":{"php-gd":["php-common"]}}); d=go(r,"update","hold=php-common","need=php-gd","needi=1"); t("installing software does not take along what is held",S(r)["up"]==["php-common"] and "php-gd" not in S(r).get("pkgs",[]) and W(d,"php-gd niet geinstalleerd") and d["updated"]=="1",d)
    r=mk("holdarch",{"up":["wine32","a"],"arch":{"wine32":"i386"}}); d=go(r,"update","hold=wine32"); t("held package of another architecture",d["result"]=="ok" and S(r)["up"]==["wine32"] and not S(r)["hold"],d)
    r=mk("holdrest",{"up":["a","b"],"hold":["oud"],"lock":0}); os.makedirs(r+"/var/lib/pve-update",exist_ok=True); open(r+"/var/lib/pve-update/hold.mine","w").write("oud\n"); s=S(r); s["holdvast"]=5; json.dump(s,open(r+"/state.json","w")); d=go(r,"update","hold=b")
    t("what could not be released is not forgotten",rd(r+"/var/lib/pve-update/hold.mine").split()[0]=="oud",d); s=S(r); s["holdvast"]=0; json.dump(s,open(r+"/state.json","w")); d=go(r,"update"); t("and is released later",S(r)["hold"]==[] and not rd(r+"/var/lib/pve-update/hold.mine"),d)
    r=mk("holdfout",{"up":["a","b"],"upfail":9}); d=go(r,"update","hold=b"); t("no hold left behind after a failure either",d["result"]=="failed" and S(r)["hold"]==[],d)
    r=mk("sec",{"up":["openssl","vim","curl"],"sec":["openssl","curl"],"autom":["openssl"]}); d=go(r,"check"); t("counts security updates, also below a newer version",d["sec"]=="2" and d["inst"]=="3",d)
    d=go(r,"check","sec=1"); t("security only: check",d["inst"]=="2" and d["later"]=="1" and d["msg"]=="2 beveiligingsupdates beschikbaar",d)
    d=go(r,"update","sec=1"); t("security only: the rest waits",S(r)["up"]==["vim"] and d["updated"]=="2" and W(d,"1 gewone updates wachten") and S(r)["autom"]==["openssl"],d)
    d=go(r,"update","sec=1"); t("security only: second time nothing",d["result"]=="uptodate" and S(r)["up"]==["vim"],d)
    r=mk("sechold",{"up":["openssl"],"sec":["openssl"]}); d=go(r,"update","sec=1","hold=openssl"); t("held goes before security",S(r)["up"]==["openssl"] and W(d,"vastgezet"),d)
def ideeen():
    r=mk("dienst",{"up":["a"]}); proc(r,11,"nginx.service"); proc(r,12,"docker.service"); proc(r,13,"dbus.service"); d=go(r,"check"); t("old version in use: reported",W(d,"draait nog op een oude versie: nginx") and not W(d,"docker") and "svc" not in d,d)
    d=go(r,"check","svc=1"); t("services: counts as work",d["svc"]=="1",d)
    d=go(r,"update","svc=1"); t("services restarted, Docker and dbus not",d["restarted"].strip()=="nginx" and "try-restart nginx.service" in C(r) and "try-restart docker" not in C(r) and "try-restart dbus" not in C(r),d)
    r=mk("diensth",{}); proc(r,11,"pveproxy.service"); d=go(r,"update","svc=1","role=host"); t("never on a Proxmox host","try-restart" not in C(r),d)
    r=mk("trim",{"up":["a"]}); go(r,"update","trim=1","role=vm"); t("fstrim in a VM","fstrim -av" in C(r)); r=mk("trim2",{"up":["a"]}); go(r,"update","trim=1","role=lxc"); t("not in a container","fstrim" not in C(r))
    r=mk("prune",{"docker":{"c":[],"los":3}}); d=go(r,"update"); t("old images: report",W(d,"3 oude images") and "image prune" not in C(r),d); d=go(r,"update","prune=1"); t("old images: cleaned up","image prune -f" in C(r) and not d["warn"],d)
    r=mk("eigen",{"up":["a"]}); d=go(r,"update","naam=web-01","pre="+b('echo "voor $PVU_NAAM" >>"$PVU_ROOT/x"'),"post="+b('echo na >>"$PVU_ROOT/x"')); t("own command before and after",rd(r+"/x")=="voor web-01\nna\n" and d["result"]=="ok",d)
    d=go(r,"update","pre="+b("exit 1")); t("nothing to do: no own command",d["result"]=="uptodate",d)
    r=mk("eigen2",{"up":["a"]}); d=go(r,"update","pre="+b("exit 3"),"post="+b('echo na >>"$PVU_ROOT/x"')); t("before fails: do not update, after does run",d["result"]=="failed" and "foutcode 3" in d["msg"] and S(r)["up"]==["a"] and rd(r+"/x")=="na\n",d)
    r=mk("eigen3",{"up":["a"],"upfail":9}); d=go(r,"update","post="+b('echo na >>"$PVU_ROOT/x"')); t("update fails: after runs anyway, once",d["result"]=="failed" and rd(r+"/x")=="na\n",d)
    r=mk("eigen4",{"up":["a"]}); d=go(r,"update","post="+b("exit 2")); t("after fails: attention needed",d.get("health")=="bad" and W(d,"achteraf gaf foutcode 2"),d)
def resten():
    L="/usr/lib/x86_64-linux-gnu/"
    def R(naam,**k):
        P={"libffi7":["libffi.so.7","libffi.so.7.1.0"],"libicu66":["libicuuc.so.66","libicuuc.so.66.1"],"libwebp6":["libwebp.so.6"],"libssl1.1":["libssl.so.1.1"],"libenkel3":["libenkel.so.3"]}
        F={p:["/usr","/usr/lib",L[:-1],"/usr/share/doc/"+p,*(L+x for x in f)] for p,f in P.items()}; F["liboud1"]=["/usr/bin/oudding",L+"liboud.so.1"]
        st={"local":["libffi7","libicu66","libwebp6","libssl1.1","libenkel3","liboud1","plexmediaserver"],"files":F}; st["pkgs"]=st["local"]+["libffi8","libicu70","libwebp7","libssl3","liboud2","curl"]; st.update(k); r=mk(naam,st)
        for f in F.values():
            for x in f:
                if ".so." in x or "/bin/" in x: os.makedirs(os.path.dirname(r+x),exist_ok=True); open(r+x,"w").write("\x7fELF "+x.rsplit("/",1)[1])
        os.makedirs(r+"/proc/1",exist_ok=True); return r
    def bin(r,p,t): os.makedirs(os.path.dirname(r+p),exist_ok=True); open(r+p,"w").write(t); os.chmod(r+p,0o755)
    r=R("rest"); d=go(r,"check"); t("old libraries: only reported by default",W(d,"3 oude bibliotheken van een vorige versie, opruimen staat uit: libffi7 libicu66 libwebp6") and "autorem" not in d and W(d,"4 pakket(ten) niet uit een repo"),d)
    d=go(r,"update"); t("old libraries: off means nothing gone","libffi7" in S(r)["pkgs"] and d["result"]=="uptodate",d)
    d=go(r,"check","old=1"); t("check shows beforehand what goes away",d["autorem"]=="3" and d["removed"].split()==["libffi7","libicu66","libwebp6"] and "3 op te ruimen" in d["msg"] and "libffi7" in S(r)["pkgs"],d)
    d=go(r,"update","old=1"); k=[x for x in os.listdir(r+"/var/lib/pve-update/oude-bibliotheken")]; z=subprocess.run(["tar","tzf",r+"/var/lib/pve-update/oude-bibliotheken/"+k[0]],capture_output=True,text=True).stdout
    t("gone what can go, with a copy",d["removed"].split()==["libffi7","libicu66","libwebp6"] and d["autoremoved"]=="3" and set(S(r)["local"])=={"libssl1.1","libenkel3","liboud1","plexmediaserver"} and "libffi.so.7.1.0" in z and "doc" not in z,d)
    d=go(r,"update","old=1"); t("second time nothing",d["result"]=="uptodate" and "removed" not in d,d)
    r=R("restbezet"); bin(r,"/opt/app/start","\x7fELF NEEDED libffi.so.7"); bin(r,"/opt/kaal/leesmij","tekst"); d=go(r,"update","old=1"); t("program in /opt uses one: that one stays",sorted(d["removed"].split())==["libicu66","libwebp6"] and W(d,"1 oude bibliotheken blijven staan, nog in gebruik: libffi7") and W(d,"2 programma's buiten het pakketbeheer, die werk je zelf bij: app kaal"),d)
    r=R("restketen"); open(r+L+"libicuuc.so.66.1","w").write("\x7fELF libwebp.so.6"); bin(r,"/usr/local/bin/ding","\x7fELF libicuuc.so.66"); d=go(r,"update","old=1"); t("what a staying one needs, stays too",d["removed"].split()==["libffi7"] and W(d,"ding"),d)
    r=R("restdraait"); open(r+"/proc/1/maps","w").write("7f00 r-xp 0000 00:2a 5 /usr/lib/x86_64-linux-gnu/libwebp.so.6\n"); d=go(r,"update","old=1"); t("in use by a running program: stays",sorted(d["removed"].split())==["libffi7","libicu66"],d)
    r=R("restnodig",nodig={"libicu66":["plexmediaserver"]}); d=go(r,"update","old=1"); t("another package depends on it: stays",sorted(d["removed"].split())==["libffi7","libwebp6"] and "plexmediaserver" in S(r)["pkgs"],d)
    r=R("resthold",hold=["libffi7"]); d=go(r,"update","old=1","hold=libwebp6"); t("held stays",d["removed"].split()==["libicu66"],d)
    r=R("resthost"); d=go(r,"update","old=1","role=host"); t("never on a Proxmox host","libffi7" in S(r)["pkgs"] and not W(d,"bibliotheken"),d)
    r=R("restlos",up=["curl"]); d=go(r,"check"); t("check counts them for the menu",d["left"]=="3",d)
    d=go(r,"remove","old=1"); t("separate task: only old libraries gone, nothing updated",d["result"]=="ok" and d["msg"]=="3 oude bibliotheken weggehaald" and S(r)["up"]==["curl"] and d["left"]=="0" and set(S(r)["local"])=={"libssl1.1","libenkel3","liboud1","plexmediaserver"} and "full-upgrade" not in C(r).split(" -s ")[-1],d)
    d=go(r,"remove","old=1"); t("separate task: second time nothing",d["result"]=="uptodate" and d["msg"]=="geen oude bibliotheken om weg te halen",d)
    d=go(R("restniets"),"remove"); t("without a choice nothing happens",d["result"]=="uptodate" and "removed" not in d,d)
    r=R("resthold2",hold=["libffi7"]); d=go(r,"remove","old=1","hold=libwebp6"); t("separate task: held stays",d["removed"].split()==["libicu66"] and d["msg"]=="1 oude bibliotheek weggehaald",d)
    os.environ["PVU_SCAN"]="0.01"; r=R("resttraag"); [bin(r,f"/opt/x/{i}","x"*9) for i in range(3000)]; d=go(r,"update","old=1"); os.environ.pop("PVU_SCAN"); t("checking takes too long: nothing gone","libffi7" in S(r)["pkgs"] and "niet zeker" in d["log"],d)
    os.environ["PVU_SCAN"]="0.01"; d=go(r,"remove","old=1"); os.environ.pop("PVU_SCAN"); t("separate task: not certain is failed, nothing gone",d["result"]=="failed" and "niet zeker" in d["msg"] and "libffi7" in S(r)["pkgs"],d)
def wrap(f):
    global bad
    try: f()
    except Exception: import traceback; traceback.print_exc(); bad+=1
with ThreadPoolExecutor(5) as ex: list(ex.map(wrap,[uit,software,vast,ideeen]))
wrap(resten)
print(ok,"passed",bad,"failed"); shutil.rmtree(T); sys.exit(bad>0)
