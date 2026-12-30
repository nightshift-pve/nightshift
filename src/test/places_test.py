# The web part when somebody on the same network holds on to every connection: a few addresses that say nothing must not close it for the rest.
import os; os.environ["PVU_ETC_PVE"]="/nonexistent"; os.environ["PVU_LANG"]="nl"
import contextlib,importlib.machinery,importlib.util,socket,sys,threading,time
H=os.path.dirname(os.path.abspath(__file__)); sys.dont_write_bytecode=True; res=[]
def t(name,ok,more=""): res.append(bool(ok)); print(("  ok   " if ok else "  FAIL ")+"places: "+name+("" if ok else f"\n    {more}"),flush=True)
l=importlib.machinery.SourceFileLoader("ns",H+"/../../nightshift"); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns",l)); l.exec_module(m)
m.ask_unix=lambda path,q,timeout=0: {"code":200,"lang":"nl"} if q["op"]=="realms" or q.get("session")=="good" else {"code":401,"error":"x"}
class Server(m.WebServer):
    n,who=0,None
    def get_request(self):          # all of this comes from one computer, so the address is made up here
        r,a=self.socket.accept(); self.n+=1; return r,(self.who(self.n) if self.who else "10.0.0.99",a[1])
L=socket.create_server(("127.0.0.1",0),backlog=128); W=Server(L); P=L.getsockname()[1]; threading.Thread(target=W.serve_forever,daemon=True).start()
def ask(k,session="",wait=4):
    k.settimeout(wait); body=b""
    try:
        k.sendall((f"POST /api/overview HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {session}\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{{}}" if session else "GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n").encode())
        return k.recv(15)[9:12].decode() if not session else (lambda x:x[9:12])(k.recv(65536).decode())
    except OSError as e: return type(e).__name__
def new():
    k=socket.create_connection(("127.0.0.1",P),5)
    try: return ask(k)
    finally: k.close()
def hold(who,n=90):
    W.n,W.who=0,who; X=[socket.create_connection(("127.0.0.1",P),5) for _ in range(n)]; end=time.time()+15
    while W.n<n and time.time()<end: time.sleep(.05)
    time.sleep(.3); W.who=None; return X
def away(X):
    for x in X: x.close()
    end=time.time()+15
    while sum(W.open.values())>1 and time.time()<end: time.sleep(.05)
t("normally it answers",new()=="200"); mine=socket.create_connection(("127.0.0.1",P),5); t("signed in",ask(mine,"good")=="200")
X=hold(lambda n:f"10.0.0.{n%5+1}"); z=[new() for _ in range(3)]; t("five addresses that hold everything: somebody else still gets in",z==["200"]*3,z)
z=ask(mine,"good"); t("and whoever is signed in keeps the connection",z=="200",z); away(X)
for who,far in((lambda n:"10.0.2.1","10.0.2.1"),(lambda n:"fe80::1%eth0","fe80::2%eth0")):
    X=hold(who,16); W.who=lambda n:far; z=[new() for _ in range(3)]; W.who=None; t(f"one visitor holds everything behind {far}: somebody else there still gets in",z==["200"]*3,z); away(X)
X=hold(lambda n:"10.0.2.1",15); W.who=lambda n:"10.0.2.1"; busy=socket.create_connection(("127.0.0.1",P),5); was=m.ask_unix; m.ask_unix=lambda *a,**k: (time.sleep(1.5),was(*a,**k))[1]
busy.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n"); time.sleep(.4); m.ask_unix=was; z=[new() for _ in range(20)]; busy.settimeout(5); z.append(busy.recv(15)[9:12].decode()); W.who=None; busy.close()
t("a question that is being answered is not cut off for it",z==["200"]*21,z); away(X)
X=hold(lambda n:f"10.0.0.{n%5+1}",79)
for k in X:          # a question that is answered for everybody, asked by somebody who says to be signed in
    with contextlib.suppress(OSError): k.sendall(b"POST /api/realms HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer nonsense\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}"); k.settimeout(5); k.recv(65536)
z=[new() for _ in range(3)]; t("saying to be signed in is not enough to keep a place",z==["200"]*3,z); away(X)
X=hold(lambda n:f"fe80::{n:x}%eth0",40); z=sum(W.open.values()); t("link-local: one machine can make up as many addresses as it likes, so they count together",z<=25,z); away(X); mine.close()
# Python looks at nothing else while a regular expression is busy: one long address used to stop the page for everybody for seconds
used=time.process_time(); z=[]
for path in ("/?"+"&code="*10900+"\x80","/?"+"&error="*9000+"\xff","/?code=a&state=b","/?x=1&error=no","/?","/?xcode=1","/?code"):
    k=socket.create_connection(("127.0.0.1",P),5); k.settimeout(60)
    try: k.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n".encode("latin-1")); z.append(k.recv(15)[9:12].decode())
    except OSError as e: z.append(type(e).__name__)
    k.close()
used=time.process_time()-used; t("an endless address costs nothing",used<1 and z==["404","404","200","200","404","404","404"],(used,z))
end=time.time()+15
while (W.open or W.guests) and time.time()<end: time.sleep(.05)
t("afterwards every place is free again",not W.open and not W.guests and W.slots._value==80,(W.open,W.guests,W.slots._value))
print(f"{sum(res)} passed, {len(res)-sum(res)} failed"); sys.exit(not all(res))
