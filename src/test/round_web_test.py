# Tests the patch round in the web interface: data, rights, setting up, dividing, choosing and the forecast, on a simulated cluster.
import os; os.environ.setdefault("PVU_LANG","nl")
import os,sys
H=os.path.dirname(os.path.abspath(__file__)); W=open(H+"/web_test.py").read(); a,b,c=W.index("# --- Checkmk\n"),W.index("# --- web\n"),W.index("TT=T;")
os.environ["PVU_POLL"]="0.3"; exec(compile((W[:a]+W[b:c]).replace("os.path.abspath(__file__)",repr(H+"/x")),"web","exec"))
TT=T; T=lambda n,c: s.t(n,c); s.out=""; s.rc=0
open(s.d+"/pve/user.cfg","w").write("user:root@pam:1:0::::::\n"+"".join(f"user:{u}@pve:1:0:::::\n" for u in("jan","piet","zonder"))+"group:nightshift-admin:jan@pve:x:\ngroup:nightshift-operate:piet@pve:x:\ngroup:nightshift-view:zonder@pve:x:\n")
def key(u): a=api("login",user=u,realm="pve",password="goed"); return a.get("session") or inlog(u)["session"]
JK,PK,ZK=key("jan"),key("piet"),key("zonder"); CF=s.d+"/pve/nightshift.toml"; TM=s.d+"/etc/systemd/system/nightshift-round.timer"
r=api("round",JK); s.out=str(r)[:1500]; T("patch round is off at first and still shows the next weekend",r["code"]==200 and r["state"]=="off" and r["set"]["week"]==3 and len(r["waves"])==4 and r["waves"][1]["plan"]["items"])
T("anyone may look, only managing may choose",api("round",ZK)["code"]==200 and api("roundact",PK,do="pause")["code"]==403 and api("waves",PK,waves={"101":"test"})["code"]==403)
z=api("roundact",JK,do="pause"); T("off: turn it on first",z["code"]==409 and "zet hem eerst aan" in z["error"])
z=api("configset",JK,scope="cluster",values={"round":{"on":True,"week":9}}); T("wrong setting: explanation, nothing saved",z["code"]==400 and "week" in z["error"] and "[round]" not in (open(CF).read() if os.path.exists(CF) else ""))
z=api("configset",JK,scope="cluster",values={"round":{"on":True,"from":"21:00"}}); s.out=str(z); T("turning on creates the timer",z["code"]==200 and os.path.exists(TM) and "21:00" in open(TM).read()); r=api("round",JK); T("is planned",r["state"]=="wait" and api("overview",JK)["round"]["state"]=="wait")
T("cannot be set on one node",api("configset",JK,scope="node",values={"round":{"on":True}})["code"]==409)
z=api("waves",JK,waves={"101":"test","103":"important","102":"no"}); s.out=str(z); tg=lambda i:{m["key"]:m["tags"] for m in api("overview",JK)["machines"]}[i]; T("dividing sets tags in Proxmox",z["code"]==200 and "canary" in tg("101") and "important" in tg("103") and "noupdate" in tg("102"))
r=api("round",JK); T("waves follow the tags",[ "101" in r["waves"][0]["keys"],"103" in r["waves"][2]["keys"],any("102" in w["keys"] for w in r["waves"])]==[True,True,False]); z=api("waves",JK,waves={"101":"normal","102":"normal"}); T("back to regular removes the tags","canary" not in tg("101") and "noupdate" not in tg("102"))
T("nonsense refused",api("waves",JK,waves={"999":"test"})["code"]==400 and api("waves",JK,waves={"101":"x"})["code"]==400 and api("waves",JK,waves=[])["code"]==400 and api("roundact",JK,do="x")["code"]==400 and api("roundact",JK,do="move",date="2020-01-04")["code"]==409 and api("roundact",JK,do="move",date=5)["code"]==400)
z=api("roundact",JK,do="pause"); T("pause and resume",z["code"]==200 and api("round",JK)["state"]=="paused" and api("roundact",JK,do="resume")["code"]==200 and api("round",JK)["state"]=="wait"); m=api("round",JK)["month"]; api("roundact",JK,do="skip"); r=api("round",JK); T("skip",r["month"]>m and r["skipped"]==[m]); api("roundact",JK,do="unskip"); T("do not skip after all",api("round",JK)["month"]==m)
T("choices are in the log",all(any(w in x["what"] for x in api("access",JK)["log"]) for w in("ingedeeld","gepauzeerd","overgeslagen")))
z=api("forecast",JK,spec={"act":"run","pick":["101","103"],"flags":["reboot"],"parallel":1}); s.out=str(z); T("forecast",z["code"]==200 and z["n"]==2 and z["end"]>z["start"] and z["late"]==[]); T("forecast with nonsense",api("forecast",JK,spec={"act":"run","pick":["x"]})["code"]==400 and api("forecast",JK)["code"]==400 and api("forecast","fout",spec={})["code"]==401)
z=api("configset",JK,scope="cluster",values={"round":{"on":False,"from":"21:00"}}); T("turning off removes the timer",z["code"]==200 and not os.path.exists(TM) and api("round",JK)["state"]=="off")
T("no errors in the services",not open(s.d+"/gate.err").read().strip() and not open(s.d+"/do.err").read().strip() or print(open(s.d+"/gate.err").read()[-1500:],open(s.d+"/do.err").read()[-1500:]))
shutil.rmtree(globals().get("TT") if isinstance(globals().get("TT"),str) else s.d,ignore_errors=True); print(f"{sum(res)} passed, {len(res)-sum(res)} failed"); sys.exit(not all(res))
