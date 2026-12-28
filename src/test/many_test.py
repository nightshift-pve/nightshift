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
if __name__=="__main__":
    for g in sys.argv[1:] or ["m_nights","m_size"]:
        try: globals()[g]()
        except Exception: import traceback; traceback.print_exc(); res.append(False); print("  FAIL",g)
    print(f"{sum(res)} passed {len(res)-sum(res)} failed"); srv.shutdown() if "srv" in globals() else None
    if all(res): shutil.rmtree(T)
    sys.exit(not all(res))
