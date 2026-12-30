import os; os.environ.setdefault("PVU_LANG","nl")
import sys,os,re,json
H=os.path.dirname(os.path.abspath(__file__)); src=open(H+"/agent_test.py").read().split('print("enterprise-repo")')[0].replace("/roots","/roots-x")
exec(compile(src,"agent_test","exec"))
from concurrent.futures import ThreadPoolExecutor
A,B,Z="sha256:"+"a"*64,"sha256:"+"b"*64,"sha256:"+"c"*64
def dk(name,cs,files=True,**k):
    r=mk(name,{"docker":dict({"c":cs,"reg":{}},**k)}); w=r+"/stack"; os.makedirs(w+"/sub dir")
    for c in cs:
        if c.get("proj"): c.setdefault("wd",w+"/sub dir"); c.setdefault("files",w+"/sub dir/compose.yml"+","+w+"/override.yml")
    if files: open(w+"/sub dir/compose.yml","w").close(); open(w+"/override.yml","w").close()
    json.dump({"docker":dict({"c":cs,"reg":{}},**k)},open(r+"/state.json","w")); return r
def C(n,img="app:latest",proj="web",iid=A,**k): return dict(id=n+"1",name=n,img=img,iid=iid,proj=proj,svc=n if proj else "",**k)
st=lambda r:{c["name"]:c for c in json.load(open(r+"/state.json"))["docker"]["c"]}
lc=lambda r:json.load(open(r+"/state.json"))["docker"]["loc"]
calls=lambda r:open(r+"/calls").read()
X="extras=docker,snap,flatpak"
def a1():
    r=dk("gewoon",[C("app"),C("db","pg:17",iid=Z)],reg={"app:latest":B,"pg:17":Z}); d=go(r,"check",X); t("check counts a new image, pulls nothing",d["extra"]=="1" and "1 Docker" in d["msg"] and " pull " not in calls(r) and st(r)["app"]["iid"]==A,d)
    d=go(r,"update",X); s=st(r); t("only the changed service renewed",d["result"]=="ok" and s["app"]["iid"]==B and s["db"].get("ups",0)==0 and "1 Docker" in d["msg"],d)
    up=[l for l in calls(r).splitlines() if "compose" in l and " up -d" in l]; t("compose files in the right order, no build or pull",len(up)==1 and up[0].index("compose.yml")<up[0].index("override.yml") and "--no-build" in up[0] and "--pull never" in up[0],"\n".join(up))
    t("previous image kept",lc(r).get("pve-update-vorige:"+"a"*12)==A,d); d=go(r,"update",X); t("second time nothing",d["result"]=="uptodate",d)
    r=dk("uit",[C("app")],reg={"app:latest":B}); d=go(r,"update"); t("without --extras: Docker untouched",not any(x in calls(r) for x in (" pull "," up -d"," prune","docker rmi")),d); d=go(r,"check"); t("check points to --extras",W(d,"--extras docker"),d)
    r=dk("host",[C("app")],reg={"app:latest":B}); d=go(r,"update",X,"role=host"); t("never on a Proxmox host"," pull" not in calls(r),d)
def a2():
    for soort in("stuk","ziek","lus"):
        r=dk(soort,[C("app")],reg={"app:latest":B},**{soort:[B]}); d=go(r,"update",X); t(f"new version {soort}: previous one back",st(r)["app"]["iid"]==A and st(r)["app"]["st"]=="running" and W(d,"vorige versie draait weer") and d.get("health")!="bad" and d["result"]=="uptodate",d)
    n=st(r)["app"]["ups"]; d=go(r,"update",X); t("broken version not tried again",st(r)["app"]["ups"]==n and W(d,"wacht op een nieuwere"),d)
    x=json.load(open(r+"/state.json")); x["docker"]["reg"]["app:latest"]=Z; json.dump(x,open(r+"/state.json","w")); d=go(r,"update",X); t("a newer version after that is",st(r)["app"]["iid"]==Z,d)
    r=dk("beide",[C("app")],reg={"app:latest":B},stuk=[A,B]); d=go(r,"update",X); t("previous version broken too: look into it",d.get("health")=="bad" and W(d,"ook niet met de vorige"),d)
def a3():
    r=dk("vpn",[C("gluetun","vpn:1"),C("qbit","qb:1",iid=Z,net="container:gluetun1",via="gluetun"),C("los","l:1",proj="",iid=Z,net="container:gluetun1")],reg={"vpn:1":B}); d=go(r,"update",X)
    t("container behind a VPN renewed along with it",st(r)["qbit"]["net"]=="container:gluetun1n" and st(r)["qbit"]["ups"]==1 and W(d,"Docker-container los"),d)
    r=dk("portainer",[C("app")],files=False,reg={"app:latest":B}); d=go(r,"update",X); t("compose file elsewhere: report",st(r)["app"]["iid"]==A and W(d,"Portainer"),d)
    r=dk("vars",[C("app")],reg={"app:latest":B},unset=["web"],nieuwehash="anders"); d=go(r,"update",X); t("missing variables: do not touch",st(r)["app"]["iid"]==A and W(d,"variabelen"),d)
    # Compose runs as root: whoever may change its file would be root at the next update
    def van(naam,wie="jan",mag="",**k):
        r=dk(naam,[C("app")],reg={"app:latest":B},**k); os.makedirs(r+"/etc",exist_ok=True); open(r+"/etc/passwd","w").write(f"root:x:0:0::/root:/bin/sh\n{wie}:x:{os.getuid()}:100::/home/x:/bin/sh\n" if wie else "root:x:0:0::/root:/bin/sh\n"); open(r+"/etc/sudoers","w").write(mag); return r
    r=van("vreemd","pvujan",nieuwehash="anders"); d=go(r,"update",X); t("compose file changed by an ordinary user: not carried out as root",st(r)["app"]["iid"]==A and not any(" up -d" in l and "--dry-run" not in l for l in calls(r).splitlines()) and W(d,"gewone gebruiker (pvujan)"),d)
    r=van("vreemd2","pvujan"); d=go(r,"update",X); t("not changed: updated as always",st(r)["app"]["iid"]==B,d)
    r=van("vreemd3","pvujan","pvujan ALL=(ALL) ALL\n",nieuwehash="anders"); d=go(r,"update",X); t("somebody who may be root anyway: updated as always",st(r)["app"]["iid"]==B,d)
    r=van("vreemd4","",nieuwehash="anders"); d=go(r,"update",X); t("a number nobody can sign in with: updated as always",st(r)["app"]["iid"]==B,d)
    r=van("vreemd5","",nieuwehash="anders"); os.chmod(r+"/stack/override.yml",0o666); d=go(r,"update",X); t("a file everybody may write in",st(r)["app"]["iid"]==A and W(d,"(iedereen mag erin schrijven)"),d)
    r=dk("vreemd8",[C("app",profiel=1)],reg={"app:latest":B}); os.makedirs(r+"/etc",exist_ok=True); open(r+"/etc/passwd","w").write(f"pvujan:x:{os.getuid()}:100::/home/x:/bin/sh\n"); d=go(r,"update",X); t("a service behind a profile that did not change: updated as always",st(r)["app"]["iid"]==B and not d["warn"],d)
    r=van("vreemd9","pvujan",provider=1); d=go(r,"update",X); t("a file that has Compose start a program: not even tried",st(r)["app"]["iid"]==A and W(d,"gewone gebruiker") and "--dry-run" not in calls(r).split("--help")[-1],d)
    r=van("vreemd10","pvujan",oudecompose=1); d=go(r,"update",X); t("a Compose that cannot try it: the sum of the settings decides",st(r)["app"]["iid"]==B,d)
    r=van("vreemd11","pvujan",oudecompose=1,nieuwehash="anders"); d=go(r,"update",X); t("and says so when it changed",st(r)["app"]["iid"]==A and W(d,"gewone gebruiker"),d)
    r=dk("vreemd12",[dict(C("w"+str(i),"w:1"),svc="worker") for i in(1,2)],reg={"w:1":B}); os.makedirs(r+"/etc",exist_ok=True); open(r+"/etc/passwd","w").write(f"pvujan:x:{os.getuid()}:100::/home/x:/bin/sh\n"); d=go(r,"update",X); t("two copies are not a change",len(st(r))==2 and all(c["iid"]==B for c in st(r).values()),d)
    def pad(naam,files,**k):       # the same, for a file that is not where its name says
        r=van(naam,"",nieuwehash="anders"); s=json.load(open(r+"/state.json")); s["docker"]["c"][0]["files"]=files.replace("@",r+"/stack"); json.dump(s,open(r+"/state.json","w")); os.chmod(r+"/stack",0o755); return r
    r=pad("vreemd6","../override.yml"); os.chmod(r+"/stack/override.yml",0o666); d=go(r,"update",X); t("also when Compose only wrote down the name of the file",st(r)["app"]["iid"]==A and W(d,"gewone gebruiker"),d)
    r=pad("vreemd7","@/link.yml"); os.makedirs(r+"/open"); open(r+"/open/x.yml","w").close(); os.chmod(r+"/open",0o777); os.symlink(r+"/open/x.yml",r+"/stack/link.yml"); d=go(r,"update",X); t("and behind a link: the folder it really is in counts",st(r)["app"]["iid"]==A and W(d,"gewone gebruiker"),d)
    def achter(naam,**q):      # a container that is made again because it shares the network of the one that was renewed
        r=dk(naam,[C("gluetun","vpn:1"),C("qbit","qb:1",iid=Z,net="container:gluetun1",via="gluetun",**q)],reg={"vpn:1":B},nieuwehash={"qbit":"anders"}); os.makedirs(r+"/etc",exist_ok=True); open(r+"/etc/passwd","w").write(f"pvujan:x:{os.getuid()}:100::/home/x:/bin/sh\n"); return r
    r=achter("mee"); d=go(r,"update",X); s=st(r); t("what shares the network counts too, and nothing loses its network",not s["qbit"].get("ups") and s["gluetun"]["iid"]==A and W(d,"gewone gebruiker (pvujan)") and d.get("health")!="bad",d)
    r=achter("mee2",proj="ander"); d=go(r,"update",X); s=st(r); t("also from another project",not s["qbit"].get("ups") and s["gluetun"]["iid"]==B and W(d,"'ander': een gewone gebruiker") and d.get("health")=="bad",d)
    r=dk("vars2",[C("app")],reg={"app:latest":B},unset=["web"]); d=go(r,"update",X); t("empty variable that was always empty: fine",st(r)["app"]["iid"]==B,d)
def a6():
    r=dk("wees",[C("foutpagina","nginx:1",proj="tunnel",kwijt=1),C("tunnel","p:1",proj="tunnel")],reg={"nginx:1":B,"p:1":B}); d=go(r,"check",X); t("orphan: check only counts what is possible",d["extra"]=="1" and W(d,"docker rm -f foutpagina"),d)
    open(r+"/var/lib/pve-update/docker-bad","w").write("p:1|"+B+"\n"); d=go(r,"update",X); s=st(r)
    t("orphan: rest of the project simply updated",d["result"]=="ok" and s["tunnel"]["iid"]==B and s["foutpagina"]["iid"]==A and s["foutpagina"].get("ups",0)==0 and d.get("health")!="bad" and "pull -q nginx" not in calls(r) and W(d,"service 'foutpagina'"),d)
    t("wrongly rejected version gets another chance",not os.path.exists(r+"/var/lib/pve-update/docker-bad"),d)
    r=dk("compose-stuk",[C("app")],reg={"app:latest":B},upfout=1); d=go(r,"update",X); t("compose refuses: nothing rejected, keeps running",st(r)["app"]["iid"]==A and lc(r)["app:latest"]==A and W(d,"alles draait nog") and W(d,"poort bezet") and d.get("health")!="bad" and not open(r+"/var/lib/pve-update/docker-fout").read(),d)
    x=json.load(open(r+"/state.json")); x["docker"]["upfout"]=0; json.dump(x,open(r+"/state.json","w")); d=go(r,"update",X); t("after that simply updated",st(r)["app"]["iid"]==B,d)
    r=dk("prof",[C("app"),C("extra","x:1",profiel=1)],reg={"app:latest":B,"x:1":B}); d=go(r,"update",X); t("service behind a profile comes along",st(r)["extra"]["iid"]==B and st(r)["app"]["iid"]==B and not d["warn"],d)
    W2="/tweede.yml"; r=dk("sets",[C("app",**{"in":"compose.yml"}),C("los","l:1",**{"in":"tweede.yml"})],reg={"app:latest":B,"l:1":B}); w=r+"/stack"; open(w+W2,"w").close(); x=json.load(open(r+"/state.json")); x["docker"]["c"][1]["files"]=w+W2; json.dump(x,open(r+"/state.json","w")); d=go(r,"update",X); up=[l for l in calls(r).splitlines() if " up -d" in l]
    t("project from two sets of files: each with its own",st(r)["app"]["iid"]==B and st(r)["los"]["iid"]==B and len(up)==2 and not any("tweede" in l and "override" in l for l in up),"\n".join(up)+str(d))
    r=dk("hernoemd",[C("app"),C("db","d:1")],reg={"app:latest":B,"d:1":B}); x=json.load(open(r+"/state.json")); x["docker"]["c"][1]["files"]=r+"/stack/oud.yml"; json.dump(x,open(r+"/state.json","w")); d=go(r,"update",X); t("old file gone: the current one of the project",st(r)["db"]["iid"]==B and not d["warn"],d)
def a7():
    zk=dict(he="unhealthy"); r=dk("alziek",[C("goed","g:1"),C("app","a:1",iid=Z,**zk)],reg={"g:1":B,"a:1":B},ziek=[]); d=go(r,"update",X); s=st(r)
    t("what was ill already does not hold back the rest",d["result"]=="ok" and d.get("health")!="bad" and s["goed"]["iid"]==B and s["app"]["iid"]==B and W(d,"werkte voor de update al niet goed: app") and not rd(r+"/var/lib/pve-update/docker-fout"),d)
    B2="sha256:"+"e"*64; r=dk("blijftziek",[C("goed","g:1"),C("app","a:1",iid=Z,**zk)],reg={"g:1":B,"a:1":B2},ziek=[B2]); d=go(r,"update",X); s=st(r)
    t("and staying ill does not send the rest back",d["result"]=="ok" and d.get("health")!="bad" and s["goed"]["iid"]==B and not rd(r+"/var/lib/pve-update/docker-fout"),d)
    r=dk("wordtziek",[C("goed","g:1"),C("app","a:1",iid=Z)],reg={"g:1":B,"a:1":B2},ziek=[B2]); d=go(r,"update",X); t("falling ill through the update still does",st(r)["goed"]["iid"]==A and W(d,"vorige versie draait weer"),d)
    w=[dict(C("w"+str(i),"w:1"),svc="worker") for i in(1,2,3)]; r=dk("schaal",w+[C("app")],reg={"w:1":B,"app:latest":B}); d=go(r,"update",X); s=st(r)
    t("three copies stay three copies",len(s)==4 and all(c["iid"]==B for c in s.values()) and "--scale worker=3" in calls(r) and "--scale app" not in calls(r),d)
    r=dk("zelf29",[C("mijn","mijn:1",van='{"Build":[{"Ref":"x"}]}'),C("app",iid=Z,van='{"Pull":[{"Repository":"app"}]}')],reg={"mijn:1":B,"app:latest":B}); d=go(r,"update",X); s=st(r)
    t("own image in the newest Docker stays",s["mijn"]["iid"]==A and s["app"]["iid"]==B and "pull -q mijn" not in calls(r),d)
def a4():
    r=dk("mix",[C("run","r:1",proj=""),C("zwerm","z:1",swarm="z"),C("nee","n:1",en="false"),C("wt","w:1",wt="false"),C("mon","m:1",mon="true"),C("pin","p@sha256:"+"d"*64),C("eigen","e:1",iid=Z,eigen=1),C("bouw","b:1",bouw=1),C("een","o:1",one="True"),C("weg","g:1")],reg={x+":1":B for x in "rznwmeogb"},pullfout=["g:1"]); d=go(r,"update",X); s=st(r)
    t("docker run, swarm, labels, pinned version, own build",all(c["iid"]==(Z if n=="eigen" else A) for n,c in s.items()) and "pull -q b:1" not in calls(r) and W(d,"docker run") and W(d,"Swarm") and W(d,"g:1") and "pull -q e:1" not in calls(r) and "pull -q p@" not in calls(r),d)
    d=go(dk("limiet",[C("a","a:1"),C("b","b:1")],limit=1),"update",X); t("limit of the registry",W(d,"limiet") and len(d["warn"])==1,d)
    d=go(dk("nobuildx",[C("app")],nobuildx=1),"check",X); t("check without buildx: unknown",d.get("unknown")=="1",d)
    r=dk("down",[C("app")],down=1); d=go(r,"update",X); t("Docker does not respond",W(d,"reageert niet"),d)
def a5():
    r=mk("snap",{"snap":["lxd","firefox"],"snapvast":["firefox"],"up":["a"]}); d=go(r,"check",X); t("snap: check",d["extra"]=="2",d); d=go(r,"update",X); t("snap: updated, the rest reported",d["msg"]=="1 pakketten, 1 snap" and W(d,"firefox") and not W(d,"lxd"),d)
    r=mk("flat",{"flatpak":["org.gimp.GIMP","org.mozilla.firefox"]}); os.makedirs(r+"/var/lib/flatpak/app"); d=go(r,"update",X); t("flatpak",d["msg"].endswith("2 flatpak") and "uninstall --system --unused" in calls(r),d)
    d=go(mk("niets",{}),"update",X); t("nothing present: no messages",d["result"]=="uptodate" and not d["warn"],d)
def wrap(f):
    global bad
    try: f()
    except Exception: import traceback; traceback.print_exc(); bad+=1
with ThreadPoolExecutor(5) as ex: list(ex.map(wrap,[a1,a2,a3,a4,a5,a6,a7]))
print(ok,"passed",bad,"failed"); shutil.rmtree(T); sys.exit(bad>0)
