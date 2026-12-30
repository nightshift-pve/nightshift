# Rough check of agent.ps1 without PowerShell: brackets, strings, names.
import re,sys,pathlib
t=(pathlib.Path(__file__).resolve().parent.parent/"agent.ps1").read_text(); P={")":"(","]":"[","}":"{"}; err=[]
ln=lambda i:t.count("\n",0,i)+1
def code(i,sub):
    st=[]
    while i<len(t):
        c=t[i]
        if c=="`": i+=2; continue
        if c=="#" and (i==0 or t[i-1] in " \n\t"): i=t.index("\n",i); continue
        if c=="'": 
            j=t.index("'",i+1)
            if "\n" in t[i:j]: err.append(f"line {ln(i)}: string over several lines")
            i=j+1; continue
        if c=='"': i=string(i+1); continue
        if c in "([{": st.append((c,i))
        elif c in P:
            if not st:
                if sub and c==")": return i+1
                err.append(f"line {ln(i)}: {c} too many"); return len(t)
            o,k=st.pop()
            if o!=P[c]: err.append(f"line {ln(i)}: {c} closes {o} from line {ln(k)}"); return len(t)
        i+=1
    err.extend(f"line {ln(k)}: {o} not closed" for o,k in st); return i
def string(i):
    b=i
    while t[i]!='"':
        if t[i]=="`": i+=2; continue
        if t.startswith("$(",i): i=code(i+2,True); continue
        if t[i]=="\n": err.append(f"line {ln(b)}: string over several lines"); return i
        m=re.match(r"\$(\w+):(?!:)",t[i:])
        if m and m[1] not in("env","script"): err.append(f"line {ln(i)}: ${m[1]}: is read as a scope")
        i+=1
    return i+1
code(0,False)
fn=set(re.findall(r"^function ([\w-]+)",t,re.M)); own=set(re.findall(r"(?<![\w-])((?:Write|Read|Save|Set|Add|Complete|Test|Get|Find|Reset|Invoke|Repair|Install|Start)-[A-Z]\w+)",t))
known={"Test-Path","Add-Type","Get-Date","Get-CimInstance","Get-NetTCPConnection","Write-Verbose","Start-Service","Start-Sleep","Start-ScheduledTask","Get-ChildItem","Get-ItemProperty","Start-Process","Get-Item","Get-MpComputerStatus","Get-Process","Get-Service",
       "Get-Volume","Get-WinEvent","Get-WindowsImage","Set-ItemProperty"}
print("unknown functions:",sorted(own-fn-known)); print("unused:",[f for f in fn if len(re.findall(re.escape(f)+r"\b",t))<2])
low={}; [low.setdefault(v.lower(),set()).add(v) for v in re.findall(r"\$(?:script:)?(\w+)",t)]
print("same name, other capitals:",[sorted(v) for v in low.values() if len(v)>1])
bad=len(err)+len(own-fn-known); print("errors:",err); print(f"{len(fn)} passed {bad} failed"); sys.exit(bool(bad))
