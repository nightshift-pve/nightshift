# Nightshift updating itself from a release: looking, fetching, refusing what is not right, and placing it.
import os; os.environ.setdefault("PVU_LANG","nl")
import hashlib,http.server,threading
H0=os.path.dirname(os.path.abspath(__file__)); src0=open(H0+"/install_test.py").read(); exec(compile(src0[:src0.index("\ntry:\n")].replace("os.path.abspath(__file__)",repr(H0+"/x")).replace('Cl("inst")','Cl("nieuwer")'),"inst","exec"))
goed=open(PU).read(); NU=re.search(r'^VERSION = "(.*?)"',goed,re.M)[1]; V=lambda v: goed.replace(f'VERSION = "{NU}"',f'VERSION = "{v}"',1).encode()
R={"latest":None,"files":{},"to":None}; heads=[]
class Hub(http.server.BaseHTTPRequestHandler):
    def log_message(q,*a): pass
    def send(q,c,b=b"",**h):
        q.send_response(c); [q.send_header(k,v) for k,v in h.items()]; q.send_header("Content-Length",str(len(b))); q.end_headers()
        try: q.wfile.write(b)
        except OSError: pass        # the other side stops at a file that is too large
    def do_GET(q):
        heads.append((q.path,dict(q.headers))); p=q.path
        if p=="/r/latest": return q.send(*( (404,) if R["latest"] is None else (302,)),**({} if R["latest"] is None else {"Location":B+(f"/tag/v{R['latest']}" if R["latest"] else "")}))
        if p.startswith("/r/download/") and R["to"]: return q.send(302,Location=R["to"]+p)
        f=R["files"].get(p.replace("/store/r/","/r/").replace("/r/download/","")); q.send(200,f) if f is not None else q.send(404)
hub=http.server.ThreadingHTTPServer(("127.0.0.1",0),Hub); threading.Thread(target=hub.serve_forever,daemon=True).start(); ROOT=f"http://127.0.0.1:{hub.server_address[1]}"; B=ROOT+"/r"; E["PVU_RELEASES"]=B
def zet(v,raw=None,som=None): raw=V(v) if raw is None else raw; R["latest"]=v; R["files"]={f"v{v}/nightshift":raw,f"v{v}/nightshift.sha256":(som or hashlib.sha256(raw).hexdigest()).encode()+b"  nightshift\n"}
def cli(*a):
    z=subprocess.run([P,"self-update",*a],env=E,capture_output=True,text=True,timeout=120); s.out=z.stdout+z.stderr; s.rc=z.returncode; return s.out
ver=lambda: subprocess.run([P,"version"],env=E,capture_output=True,text=True).stdout.strip()
def tot(f,n=300):
    for _ in range(n):
        try:
            if f(): return True
        except (OSError,ValueError,KeyError,TypeError): pass
        time.sleep(.1)
    return False
cert("pve-ssl","standaard"); open(s.d+"/pve/user.cfg","w").write("user:root@pam:1:0::::::\nuser:jan@pve:1:0:::::\nuser:piet@pve:1:0:::::\ngroup:nightshift-admin:jan@pve:x:\ngroup:nightshift-operate:piet@pve:x:\n")
try:
    s.pu("install","--time","04:15"); assert s.rc==0,s.out
    cli(); s.t("repository cannot be seen: says so",s.rc==1 and "404" in s.out); R["latest"]=""; cli(); s.t("nothing released yet",s.rc==0 and "nog geen versie" in s.out)
    for v in(NU,"5.2","0.9.1"): zet(v); cli(); s.t(f"{v} is not newer",s.rc==0 and "nieuwste versie" in s.out and ver()==NU)
    zet("99.1.0"); was=open(P).read(); cli("--check"); s.t("only look: named, not placed",s.rc==0 and "99.1.0 is uit" in s.out and ver()==NU)
    s.t("nothing about this node goes along",all(set(k.lower() for k in h)<={"host","user-agent","accept-encoding","connection"} and h["User-Agent"]=="Nightshift" for _,h in heads))
    a=do(op="newer",user="jan@pve")["newest"]; s.out=str(a); s.t("page: what is newer and where to read about it",a["version"]=="99.1.0" and a["page"]==B+"/latest" and not a["error"] and time.time()-a["at"]<60)
    z=[do(op="newer",user="piet@pve")["code"],do(op="renew",user="piet@pve",version="99.1.0")["code"],do(op="renew",user="jan@pve",version="99.2.0")["code"],do(op="renew",user="jan@pve")["code"],do(op="renew",user="jan@pve",version="../x")["code"]]; s.out=str(z); s.t("only managing, and only that version",z==[403,403,409,409,409])
    slecht={"damaged":lambda: zet("99.1.0",som="0"*64),"another version inside":lambda: zet("99.1.0",V("99.0.0")),"no checksum":lambda: R["files"].pop("v99.1.0/nightshift.sha256"),"no file":lambda: R["files"].pop("v99.1.0/nightshift"),"checksum is nonsense":lambda: zet("99.1.0",som="<html>"),"does not compile":lambda: zet("99.1.0",V("99.1.0")+b"\n(((\n"),"far too large":lambda: zet("99.1.0",V("99.1.0")+b"#"*8_100_000),"points elsewhere":lambda: R.update(to="http://localhost:9/x")}
    for n,f in slecht.items():
        zet("99.1.0"); R["to"]=None; f(); a=do(op="renew",user="jan@pve",version="99.1.0"); s.out=str(a); s.t("web: "+n+": nothing changed",a["code"] in(400,502) and open(P).read()==was)
        if n!="does not compile": cli(); s.t("command: "+n+": nothing changed",s.rc==1 and open(P).read()==was and "Traceback" not in s.out)
    s.t("and it is still running",up()); R["to"]=ROOT+"/store"; zet("99.1.0"); a=do(op="renew",user="jan@pve",version="99.1.0"); ok=tot(lambda: ver()=="99.1.0" and up() and do(op="newer",user="jan@pve")["newest"]["version"] is None); s.out=str(a)     # the old service answers until the new one is there
    s.t("one click: new version runs, schedule stays",a["code"]==200 and a["version"]=="99.1.0" and ok and "04:15" in lees("nightshift.timer") and open(P,"rb").read()==V("99.1.0")); s.t("after that nothing newer",do(op="newer",user="jan@pve")["newest"]["version"] is None)
    zet("99.2.0"); cli(); s.t("command: places it, web interface along",s.rc==0 and "99.2.0 (was 99.1.0)" in s.out and ver()=="99.2.0" and tot(up) and os.stat(P).st_mode&0o777==0o755)
    subprocess.run([P,"web","off"],env=E,capture_output=True); zet("99.3.0"); cli(); s.t("web interface off stays off",s.rc==0 and ver()=="99.3.0" and not os.path.exists(U+"nightshift-web.socket") and not up())
    # the daily look
    os.environ.update({k:v for k,v in E.items() if k.startswith("PVU_")}); l=importlib.machinery.SourceFileLoader("nsn",PU); sp=importlib.util.spec_from_loader("nsn",l); M=importlib.util.module_from_spec(sp); sys.modules["nsn"]=M; l.exec_module(M)
    class Uit(BaseException): pass
    def dag(oud,**c):
        json.dump({"at":time.time()-oud,"version":None,"error":""},open(M.NEWER,"w")); n=len(heads); slaap=iter([0]); M.calm_config=lambda: {"look_for_new":True,**c}
        class Klok:
            def __getattr__(q,k): return getattr(time,k)
            def sleep(q,x):
                if next(slaap,None) is None: raise Uit
        M.time=Klok()
        try: M.newer_loop()
        except Uit: pass
        return len(heads)-n
    z=[dag(90000),dag(3600),dag(90000,look_for_new=False)]; s.out=str(z); s.t("looks once a day, and not when that is off",z==[1,0,0])
finally:
    for u in("nightshift-web.service","nightshift-gate.service","nightshift-do.service"):
        f=f"{s.d}/{u}.pid"
        if os.path.exists(f):
            try: os.kill(int(open(f).read()),15)
            except OSError: pass
print(sum(res),"passed",len(res)-sum(res),"failed")
shutil.rmtree(T,ignore_errors=True) if all(res) else print("kept:",T); sys.exit(res.count(False)>0)
