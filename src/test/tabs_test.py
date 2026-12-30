# Every tab with the real answers of the server, for every role: that way it stands out when the two no longer fit together.
import os,json,subprocess,sys; H0=os.path.dirname(os.path.abspath(__file__)); src=open(H0+"/web_test.py").read(); src=src[:src.index("\nTT=T;")]
src=src.replace("os.path.abspath(__file__)",repr(H0+"/web_test.py"),1); exec(compile(src,"web","exec"))
T=lambda n,c,x="": (setattr(s,"out",str(x)[:1500]),s.t("tabs: "+n,bool(c)))
OPS=dict(ronde="round",planning="planning",historie="runs",software="software",instellingen="config",checkmk="checkmk",toegang="access",versie="access",api="apiview",centraal="linkview")
def alles(sess):
    d={k:api(op,sess) for k,op in OPS.items()}; d["overview"]=api("overview",sess); R=(d["historie"].get("runs") or [{}])[0].get("run"); d["run"]=api("run",sess,run=R) if R else None; return d
J=inlog("jan")["session"]; open(s.d+"/pve/user.cfg","w").write(CFG.replace("operate:sanne@pve","operate:piet@pve").replace("view:piet@pve,","view:")); U=inlog("piet")["session"]
uit={"leeg, beheer":alles(J)}
api("start",J,spec=dict(act="check",os=["linux"],nodes=[],flags=[],pick=[],skip=[]))
for _ in range(200):
    if api("runs",J).get("runs") and not api("overview",J)["live"]: break
    time.sleep(.1)
api("apiset",J,do="new",name="<b>x",role=2,only=["101"],hook=""); api("apiset",J,do="new",name="lezer",role=1,only=None); api("apiset",J,do="on")
uit["gevuld, beheer"]=alles(J); uit["gevuld, uitvoeren"]=alles(U)
bezig=json.loads(json.dumps(uit["gevuld, beheer"])); [x.update(s="wait",t=t) for x,t in zip(bezig["run"]["rows"],("","verkennen"))]; uit["bezig, beheer"]=bezig      # a run that still has machines waiting
proef=json.loads(json.dumps(uit["gevuld, beheer"])); proef["ronde"]["set"]["rehearse"]=True; uit["proef, beheer"]=proef
proef["ronde"]["rehearse"]={"busy":"web01","stays":[{"id":"990002","node":"node-01","why":"x"}],"rows":[{"key":str(i),"name":f"<b>x{i}","s":k,"why":"","at":1.0 if i%2 else None,"notes":["y"],"n":i} for i,k in enumerate(("good","bad","unknown","never","go","wait"))]}
NODE=r'''
const fs=require('fs'),vm=require('vm'),[,,app,data]=process.argv,p=fs.readFileSync(__dirname+'/page_test.js','utf8');
eval(p.slice(p.indexOf('const el='),p.indexOf('g.globalThis=g;')).replace('const el=','var el=').replace('const g=','var g='));g.globalThis=g;vm.createContext(g);vm.runInContext(fs.readFileSync(app,'utf8'),g);
g.ECHT=JSON.parse(fs.readFileSync(data));
console.log(JSON.stringify(vm.runInContext(`(()=>{const uit=[];for(const w in ECHT){const d=ECHT[w];S=d.overview;data={};for(const k in d)if(d[k]&&d[k].code===200)data[k]=d[k];const R=data.historie?.runs?.[0];rid=R?R.run:'';rows=d.run;
 for(const k of Object.keys(PG)){if(k==='ronde'&&data[k]&&put(PG[k](data[k])).includes('rs:rehearse')!==!!data[k].set.rehearse)uit.push([w,k,'schakelaar voor kopieën']);if(!data[k]){uit.push([w,k,'geen recht',d[k]?.code]);continue}try{const x=put(PG[k](data[k]));uit.push([w,k,/undefined|NaN|\\[object/.test(x)?'rommel: '+x.match(/.{60}(undefined|NaN|\\[object).{30}/s)?.[0]:x.includes('<b>x')?'niet veilig':x.length>200?'ok':'leeg',x.length])}catch(e){uit.push([w,k,'stuk: '+e.message])}}}return uit})()`,g)));
'''
js=H0+"/.tabs.js"; open(js,"w").write(NODE); json.dump(uit,open(s.d+"/tabs.json","w"))
z=subprocess.run(["node",js,H0+"/../web/app.js",s.d+"/tabs.json"],capture_output=True,text=True); os.unlink(js)
L=json.loads(z.stdout) if z.stdout.startswith("[") else []
T("the page starts",L,z.stderr[:1200])
for w,k,r,*n in L: T(f"{k} ({w})",r=="ok" or r=="geen recht" and k in("api","centraal") and "uitvoeren" in w,(r,n))
s.out=open(s.d+"/do.err").read()+open(s.d+"/gate.err").read()+open(s.d+"/web.err").read(); T("no internal errors",not s.out.strip(),s.out)
print(sum(res),"passed",len(res)-sum(res),"failed"); [(x.terminate(),x.wait()) for x in (gate,web,do)]; sys.exit(res.count(False)>0)
