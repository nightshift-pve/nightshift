# Many nights in a row, and many machines: does anything pile up, and does it stay quick?
import os; os.environ.setdefault("PVU_LANG","nl")
import gc,http.server,importlib.machinery,importlib.util,json,re,subprocess,sys,threading,time,tracemalloc
H=os.path.dirname(os.path.abspath(__file__)); c=open(H+"/round_test.py").read(); exec(compile(c[:c.index("def r_dates():")].replace("os.path.abspath(__file__)",repr(H+"/x")),"ronde","exec")); sys.dont_write_bytecode=True
NIGHTS=int(os.environ.get("NIGHTS","12"))
def m_nights():
    s=Cl("nachten"); s.rc=0; s.out=""; s.j={}; open(s.d+"/pve/nightshift.toml","w").write('snapshot = true\nsnapshot_keep = "1d"\n')
    s.g(101,"dns01",state={"up":["a"],"ports":[53]}); s.g(102,"dns02","pve2",state={"up":["a"],"ports":[53]}); s.g(103,"web","pve3",state={"up":["a"]}); M=mod(s); runs=M.Runs(); seen=[]; good=0; sizes=[]; tracemalloc.start()
    small=lambda: {f:os.path.getsize(f"{s.d}/log/{f}") for f in os.listdir(s.d+"/log") if os.path.isfile(f"{s.d}/log/{f}")}
    def yesterday():        # a night later: everything that was made is a day older
        for i,node in((101,"pve1"),(102,"pve2"),(103,"pve3")):
            f=f"{s.d}/pve/nodes/{node}/lxc/{i}.conf"; x=open(f).read(); open(f,"w").write(re.sub(r"pveupd-(\d{8}-\d{6})",lambda m: "pveupd-"+time.strftime("%Y%m%d-%H%M%S",time.localtime(time.mktime(time.strptime(m[1],"%Y%m%d-%H%M%S"))-86400)),x))
    for n in range(NIGHTS):
        yesterday()
        for i in(101,102,103):
            f=f"{s.d}/guests/{i}/state.json"; z=json.load(open(f)); z["up"]=["a"]; json.dump(z,open(f,"w"))
        s.pu("run","lxc"); good+=all(s.r(i)=="ok" for i in(101,102,103))
        M.machines(runs.all()); gc.collect(); seen.append(tracemalloc.get_traced_memory()[0]); sizes.append(sum(small().values()))
    ps=subprocess.run(["ps","-Awwo","args"],capture_output=True,text=True).stdout; half=NIGHTS//2; s.out=f"{good} {seen} {sizes} {small()}"
    s.t(f"{NIGHTS} nights in a row, every one good",good==NIGHTS)
    s.t("no process left behind",s.d not in ps)
    s.t("no lock left behind",not M.lock_held("pve1") and s.pu("check","101").rc==0)
    snaps=[len(re.findall(r"(?m)^\[",open(f"{s.d}/pve/nodes/{n}/lxc/{i}.conf").read())) for i,n in((101,"pve1"),(102,"pve2"),(103,"pve3"))]; s.out=str(snaps); s.t("snapshots do not pile up",max(snaps)<=2)
    s.out=f"{seen} {sizes}"; s.t("the notes next to the logs do not keep growing",sizes[-1]<sizes[half]*1.3+2000); s.t("the web part does not keep growing in memory",seen[-1]-seen[half]<60_000*(NIGHTS-half))
def m_size():
    name=lambda i: f"app-{chr(97+i//3%26)}{chr(97+i//78)}-{i%3+1}"        # sets of three
    N=1500; s=Cl("veel"); s.rc=0; s.out=""; s.j={}
    for i in range(N):
        n=f"pve{i%3+1}"; open(f"{s.d}/pve/nodes/{n}/lxc/{1000+i}.conf","w").write(f"hostname: {name(i)}\nostype: debian\nrootfs: local-lvm:vm-{1000+i}-disk-0,size=8G\n")
    M=mod(s); job=lambda i: {**M.JOB_OLD,"key":str(1000+i),"name":name(i),"kind":"lxc","node":f"pve{i%3+1}","result":"ok","msg":f"{i%9} updates beschikbaar","sec":i%3,"start":NOW-600,"end":NOW-500,"warnings":["14 ongebruikte pakketten, opruimen staat uit"] if i%5==0 else []}
    for k in range(5):
        d=f"{s.d}/log/2026122{k}-020000"; os.makedirs(d); json.dump({"mode":"check","title":"check all","start":NOW-3600*(5-k),"end":NOW-3600*(5-k)+600,"done":True,"stop":None,"pid":0,"jobs":[job(i) for i in range(N)]},open(d+"/state.json","w"))
    runs=M.Runs(); t=time.time(); M.machines(runs.all()); first=time.time()-t; t=time.time(); inv,rows=M.machines(runs.all())[1:]; again=time.time()-t; size=len(json.dumps(rows))
    t=time.time(); f=M.forecast([r for r in rows if r["kind"]!="host"],M.history(runs.all()),{"parallel":4},time.time(),True); plan=time.time()-t; t=time.time(); bad=[r["key"] for r in rows if r["name"].endswith(("-2","-3"))]; json.dump({k:{"since":1,"miss":"mist poort 80"} for k in bad},open(s.d+"/log/tweelingen.json","w")); said=M.pair_trouble(rows,inv,{r["key"] for r in rows}); pairs=time.time()-t
    s.out=f"first {first:.2f}s, again {again:.2f}s, forecast {plan:.2f}s, pairs {pairs:.2f}s, {size} bytes"; print("   ",s.out)
    s.t(f"{N} machines: the overview is quick enough",len(rows)==N+3 and first<8 and again<4); s.t("so is the look ahead",len(f)==N and len(said)==N/3 and plan<4 and pairs<4); s.t("and the page stays small enough to send",size<1_500_000)
def m_past():
    # Rows of older runs leave the memory. What the updates did and since when a machine is behind must not go with them
    s=Cl("lang"); s.rc=0; s.out=""; s.j={}; N,DAYS=6,50
    for i in range(N): open(f"{s.d}/pve/nodes/pve1/lxc/{100+i}.conf","w").write(f"hostname: m{i}\nostype: debian\n")
    M=mod(s); M.Runs.FULL=N*7
    def run(day,mode,job):
        at=time.time()-day*86400; d=f"{s.d}/log/{time.strftime('%Y%m%d-%H%M%S',time.localtime(at))}"; os.makedirs(d)
        json.dump({"mode":mode,"title":mode,"start":at,"end":at+600,"done":True,"stop":None,"pid":0,"jobs":[{**M.JOB_OLD,"key":str(100+i),"name":f"m{i}","kind":"lxc","node":"pve1","start":at,"end":at+60,**job(i,day)} for i in range(N)]},open(d+"/state.json","w"))
    behind=lambda i,day: {"result":"uptodate" if i or day>45 else "ok","msg":"" if i or day>45 else "3 updates beschikbaar"}        # m0 is behind since 45 days, the others never
    for day in range(DAYS,0,-1): run(day,"check",behind)
    run(20.5,"run",lambda i,day: {"result":"ok" if i else "failed","msg":"1 update" if i else "mislukt"})
    runs=M.Runs(); L=runs.all(); rows={r["name"]:r for r in M.machines(L)[2]}; full=sum(not st["light"] for st in L); s.out=f"{full} of {len(L)} runs with rows, old: {[r['name'] for r in rows.values() if r['old']]}, m0 up to date {(time.time()-(rows['m0']['cur'] or 0))/86400:.1f} days ago"; print("   ",s.out)
    s.t("since when a machine is behind goes back further than what fits in memory",rows["m0"]["old"] and 45<(time.time()-rows["m0"]["cur"])/86400<47 and not rows["m1"]["old"])
    s.t("many checks do not push out what the last update did",any(st["mode"]=="run" and st["jobs"] for st in L) and "105" in M.history(L))
    again={r["name"]:r for r in M.machines(runs.all())[2]}; s.t("asked again it is the same",again["m0"]["cur"]==rows["m0"]["cur"] and again["m0"]["old"])
    read,was=[],M.Runs.read; M.Runs.read=staticmethod(lambda d: (read.append(1),was(d))[1]); M.Doer.cut_off(); M.Runs.read=staticmethod(was); s.out=f"{len(read)} runs read"; print("   ",s.out); s.t("looking every minute whether a run broke off does not read the whole history",len(read)==3)
    s.t("a few runs do not cost the whole history",len(M.Runs().all(3))==3 and M.Runs().all(3)[0]["run"]==L[0]["run"])
    # The file of a machine is read again when it changed, and not when it did not
    f=f"{s.d}/pve/nodes/pve1/lxc/101.conf"; os.utime(f,(1e9,1e9)); M.inventory(); n=[]; was=M.parse_conf; M.parse_conf=lambda x: (n.append(1),was(x))[1]
    for i in range(N): os.utime(f"{s.d}/pve/nodes/pve1/lxc/{100+i}.conf",(1e9,1e9))
    M.inventory(); n.clear(); M.inventory(); calm=len(n); open(f,"w").write("hostname: other\nostype: debian\ntags: noupdate\n"); g=next(g for g in M.inventory()[1] if g["key"]=="101"); s.out=f"{calm} read again, then {g}"
    s.t("a calm cluster is not read over and over, a change is seen right away",calm==0 and g["name"]=="other" and g["tags"]==["noupdate"]); M.parse_conf=was
    # Whose a backup is, is asked once per backup, also when a run only looks at one node, and the file is not written again for every machine
    import types; N=300; asked=[]; wrote=[]; names=["n0","n1","n2"]; ns=types.SimpleNamespace
    def run(cmd,timeout=0): asked.append(cmd[-1]); return ns(rc=0,out=f"name: m{cmd[-1].rsplit('-',1)[1]}\n")
    def night(day,only=names):
        cl=M.Cluster.__new__(M.Cluster); cl.nodes=dict.fromkeys([*names,"empty"]); cl.guests=[ns(kind="lxc",template=False,node=ns(name=n)) for n in names]; cl.backups,cl.storages,cl.unread,cl.origin,cl.kept,cl.fresh,cl._idx={},{},{},{},None,{},threading.Lock(); asked.clear(); wrote.clear()
        for k,n in enumerate(only):
            L=cl.backups[n,"local"]=[{"volid":f"local:backup/{day(i)}-{i}","vmid":i} for i in range(N) if i%3==names.index(n)]; cl.storages[n]={}; cl.unread[n]=[]
            for b in L: assert cl.belongs(ns(node=ns(name=n,run=run),name=f"m{b['vmid']}",conf={}),b)
        return len(asked),len(wrote)
    was=M.write_atomic; M.write_atomic=lambda f,x: (wrote.append(1),was(f,x))[1]; first=night(lambda i:"d1"); night(lambda i:"d1"); again=night(lambda i:"d1"); night(lambda i:"d2" if i<60 else "d1",["n0"]); rest=night(lambda i:"d1",["n1","n2"]); night(lambda i:"d3"); left=json.load(open(f"{s.d}/log/{M.ORIGIN}")); M.write_atomic=was
    s.out=f"asked and written: first {first}, again {again}, the other nodes after one node had news {rest}, kept {len(left)}"; print("   ",s.out)
    s.t("whose a backup is, is remembered without writing everything again each time",first[0]==N and first[1]<N/2 and again[0]<=N/20)
    s.t("news on one node does not make the others forget",rest[0]<=N/20); s.t("and what is gone is let go",N*.9<=len(left)<=N and all("/d3-" in k for k in left))
if __name__=="__main__":
    for g in sys.argv[1:] or ["m_nights","m_size","m_past"]:
        try: globals()[g]()
        except Exception: import traceback; traceback.print_exc(); res.append(False); print("  FAIL",g)
    print(f"{sum(res)} passed {len(res)-sum(res)} failed"); srv.shutdown() if "srv" in globals() else None
    if all(res): shutil.rmtree(T)
    sys.exit(not all(res))
