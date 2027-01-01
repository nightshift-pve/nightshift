# Tests the real web interface in English, switches it to Dutch and back again
import os; os.environ["PVU_LANG"]="nl"
H0=os.path.dirname(os.path.abspath(__file__)); src=open(H0+"/web_test.py").read(); src=src[:src.index("\nTT=T;")]
assert src.count("do=subprocess.Popen")==1; src=src.replace("do=subprocess.Popen",'E.pop("PVU_LANG"); do=subprocess.Popen').replace("os.path.abspath(__file__)",repr(H0+"/web_test.py"),1)
exec(compile(src,"web","exec"))
t=open(H0+"/language_test.py").read(); i=t.index("NL=set("); exec(t[i:t.index("\nm.Lang.fixed")])
s.out=""; s.rc=0; T=lambda n,c,x="": (setattr(s,"out",str(x)),s.t("language: "+n,c))
PG=lambda: req("GET","/")[1]
def teksten(x,k=""):
    if isinstance(x,dict): return [z for a,b in x.items() for z in teksten(b,a)]
    if isinstance(x,list): return [z for b in x for z in teksten(b,k)]
    return [(k,x)] if isinstance(x,str) else []
# the sender is root@ and the name of this computer, and that can hold any word, such as "net"
MAG={"klaar","WEB-EEN","web-een"}
def ned(a): return [(k,x) for k,x in teksten(a) if nl(x.replace('"Herstart"','')) and not x.endswith('@pve') and not x.startswith('root@') and x not in MAG and k not in("argv","name","cmk","id","run")]
p=PG(); T("first page is English",'<html lang="en">' in p and "Sign in" in p and ">Aanmelden<" not in p)
T("error when signing in is in English",(lambda a:a["code"]==401 and not nl(a["error"]))(api("login",user="jan",realm="pve",password="mis")))
J=inlog("jan"); K=J["session"]; pick=api("overview",K)["machines"]
ops=[("overview",{}),("realms",{}),("runs",{}),("config",{}),("planning",{}),("access",{}),("checkmk",{}),("software",{}),("round",{}),("machine",{"key":"101"}),("machine",{"key":"210"}),("machine",{"key":"103"})]
r=api("runs",K)["runs"]; ops+=[("run",{"run":r[0]["run"]})]
for o,b in ops:
    a=api(o,K,**b); T(f"{o} {b.get('key','')} in English",a["code"]==200 and not ned(a),ned(a)[:8])
f=[api("start",K,spec={"act":"x"}),api("configset",K,scope="cluster",values={"parallel":"x"}),api("machine",K,key="999"),api("stop",K),api("plan",K,time="99:99"),api("roundact",K,act="ok"),api("bestaatniet",K)]
T("error messages in English",all(x["code"]!=200 for x in f) and not [x for x in f if nl(x["error"])],[x.get("error") for x in f])
z=api("configset",K,scope="cluster",values={"language":"nl"}); T("a manager can switch the language",z["code"]==200,z)
p=PG(); T("right after that the Dutch page",'<html lang="nl">' in p and "Aanmelden" in p); a=api("access",K); T("and Dutch answers",bool(ned(a)))
time.sleep(2.2); a=api("machine",K,key="999"); T("errors in Dutch too",nl(a["error"]),a)
z=api("configset",K,scope="cluster",values={"language":"xx"}); T("unknown language refused",z["code"]!=200,z)
z=api("configset",K,scope="cluster",values={"language":None}); p=PG(); T("back to English",z["code"]==200 and '<html lang="en">' in p)
for q in (web,gate,do): q.terminate()
for q in (web,gate,do): q.wait(10)
print(sum(res),"passed",len(res)-sum(res),"failed"); all(res) and shutil.rmtree(s.d.rsplit("/",1)[0],ignore_errors=True)
