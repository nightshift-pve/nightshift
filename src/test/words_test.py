"""What a mail says about a run and the API about an order, in one language and without anything untrue. Loads the program, starts nothing."""
import contextlib,importlib.machinery,importlib.util,io,os,sys,tempfile
H=os.path.dirname(os.path.abspath(__file__)); D=tempfile.mkdtemp(prefix="pvu-words-"); os.environ.update(PVU_LANG="en",PVU_ETC_PVE=D,PVU_LOG=D,PVU_ETC=D,PVU_RUN=D)
L=importlib.machinery.SourceFileLoader("nightshift",H+"/../../nightshift"); M=importlib.util.module_from_spec(importlib.util.spec_from_loader("nightshift",L)); L.exec_module(M); M.Lang.fixed="en"
j=lambda k,n,**x: {"key":k,"name":n,"kind":"lxc","node":"pve1","result":"ok","msg":"2 updates","warnings":[],"reboot":False,"updated":2,"down":0,"removed":[],**x}
inv=[{"key":"host:pve1","name":"pve1","kind":"host","node":"pve1","os":"host"},{"key":"1","name":"web01","kind":"lxc","node":"pve1","os":"linux"},{"key":"2","name":"b","kind":"lxc","node":"pve1","os":"linux"}]
M.inventory=lambda: ("pve1",inv); M.cluster_name=lambda: "testcluster"; M.web_url=lambda: "https://10.0.0.1:8008"
res=[]
def t(n,ok,x=""): res.append(bool(ok)); print("  ok  " if ok else "  FAIL",n,"" if ok else "\n       "+str(x)[:300])
st=lambda jobs,mode="run",**k: {"jobs":jobs,"mode":mode,"stop":None,"start":1798534115,"end":1798534215,"title":"run all","run":"r","done":True,"by":"planning","light":False,**k}
sk=lambda k,n,msg: j(k,n,result="skipped",msg=msg,updated=0,start=0)
txt=lambda *a,**k: M.mail_text(M.T_all(M.run_mail(st(*a,**k)),("cluster","nodes","url","run","bad","lit")))
M.known_backups=lambda: {}
x=txt([sk("1","web01","teruggezet op 09:41, wacht tot je hem vrijgeeft"),sk("2","web02","teruggezet op 09:44, wacht tot je hem vrijgeeft")]); t("mail: two restored machines, a whole sentence","Restored, so the schedule skips them." in x and "op 09" not in x,x)
x=txt([j(str(i),f"web{i:02}",result="skipped",msg="run gestopt: x",updated=0) for i in range(10)],stop="x"); t("mail: many without a turn, in one language","and more" in x and " en more" not in x,x)
rd=type("R",(),{"r":{"snapshot":True,"backup":False}})(); row=lambda n: {"key":n,"name":n,"s":"up","t":"","why":"","os":"linux","kind":"lxc","backup":0}
x=M.T_all(M.obstacles([row("web"),row("db01")],rd,{"web":.2,"db01":.6},[],1))[0]["text"]; t("mail: two disks almost full, in one language",x=="web: 0.2 GB left; db01: 0.6 GB left",x)
x=txt([j("1","a"),j("2","b",result="failed",msg="x"),j("3","c",result="unhealthy",msg="y")],"check"); t("mail: a check that failed did not update anything","not updated properly" not in x and "after the update" not in x,x)
def cap_(mode): h=M.mail_html(M.T_all(M.run_mail(st([j("1","a")],mode)),("cluster","nodes","url","run","bad","lit"))); return h[h.rindex("<p style"):]
t("mail: below the picture stands what a lit window means","updated" in cap_("run") and "updates are waiting" in cap_("check") and "means updated" not in cap_("check"),cap_("check"))
z={"waves":{w:{"start":1,"end":2,"runs":["x"],"state":"ok"} for w in M.WAVES}}; M.round_jobs=lambda s: {str(i):(w,j(str(i),w),None) for i,w in enumerate(M.WAVES)}
rd=type("R",(),{"times":lambda s,m,q: {"begin":1798534115,"end":1798594115,"test":1798534115}})()
x=[M.T(M.round_mail(rd,z,"2026-12","",w)["title"]) for w in M.WAVES]; t("mail: name of the wave in the chosen language",x==["Patch round December, test group","Patch round December, regular","Patch round December, important","Patch round December, hosts"],x)
h=M.mail_html(M.T_all(M.run_mail(st([j("1","a",result="failed",msg="E: Failed to fetch https://"+"x"*200)])),("cluster","nodes","url","run","bad","lit"))); t("mail: a long address does not make it wider than the phone","word-break:break-word" in h)
S=lambda msg: st([{**sk("1","a",msg),"pct":None}]); M.running=lambda s: False
t("API: a machine that needed attention and was skipped is not a success",M.api_run(S("guest agent staat uit. x"))["ok"] is False and M.api_run(S("staat uit"))["ok"] is True and M.api_run({**S("guest agent staat uit. x"),"mode":"check"})["ok"] is True)
more=S("guest agent staat uit. x"); more["jobs"].append({**j("2","b",start=1),"pct":None}); t("API: the rest was updated: a success, the count says one was skipped",M.api_run(more)["ok"] is True and M.api_run(more)["count"]=={"skipped":1,"ok":1},M.api_run(more))
d=M.api_document(); p=d["paths"]; q=lambda a,m="post": p[a][m]["responses"]; t("API: description names the real answer",["202" in q(a) for a in("/update","/power","/restore","/hosts/restart","/release")]==[True]*4+[False],q("/update")); x=p["/schedules"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]["dates"]["items"]; t("API: days of the month are numbers in the description","integer" in str(x),x)
def cli(*a):
    try: 
        with contextlib.redirect_stdout(io.StringIO()): M.cmd_api(list(a)); return 0
    except M.Usage as e: return str(e)
made=[]; M.api_change=lambda q,u,i: (made.append(q),({},""))[1]; M.api_view=lambda: {"on":True,"keys":[],"routes":[],"url":""}; M.inventory=lambda: ("pve1",inv+[{**inv[1],"key":"9","name":"web01"}])
x=[cli("new","k","--only",""),cli("new","k","--from",""),cli("new","k","--only","web01")]; t("CLI: an empty --only or --from is refused, and so is a name two machines have",all(x) and not made,made); t("CLI: the rest still works",cli("new","k","--only","b,tag:x","--from","10.0.0.1")==0 and made[-1]["only"]==["2","tag:x"] and cli("new","k")==0 and made[-1]["only"] is None,made)
def bad(*a): raise M.BadConfig("x")
M.load_config=bad; b=io.StringIO()
try:
    with contextlib.redirect_stdout(b): M.cmd_checkmk(["show"])
except M.Usage: pass
t("Checkmk: settings that are wrong are reported",b.getvalue().startswith('<<<local:sep(0)>>>\n2 "pve-update"'),repr(b.getvalue()))
print(sum(res),"passed",len(res)-sum(res),"failed")

import shutil; shutil.rmtree(D,ignore_errors=True); sys.exit(1 if False in res else 0)
