# What goes online is only what is on the list: the site as it is passes, and every way in which something else could slip in is stopped.
import json,os,re,shutil,subprocess,sys,tempfile,zlib
H=os.path.dirname(os.path.abspath(__file__)); SITE=H+"/../../site"; n=bad=0
def t(name,ok,say=""):
    global n,bad
    n+=1; bad+=not ok; print(("ok   " if ok else "FAIL ")+name+("" if ok else "\n"+say))
def look(change=None):
    d=tempfile.mkdtemp(); s=d+"/site"; shutil.copytree(SITE,s)
    try:
        if change: change(s)
        r=subprocess.run([sys.executable,H+"/../site.py",s],capture_output=True,text=True); return r.returncode,r.stdout+r.stderr
    finally: shutil.rmtree(d)
def add(name,text):
    def f(s): open(f"{s}/{name}","a").write(text)
    return f
def swap(name,a,b):
    def f(s):
        with open(f"{s}/{name}","rb") as x: old=x.read()
        assert a in old; open(f"{s}/{name}","wb").write(old.replace(a,b,1))
    return f
def put(name,data):
    def f(s): open(f"{s}/{name}","wb").write(data)
    return f
c,o=look(); t("the site as it is",c==0,o)
DEMO=["fetch('x')","new WebSocket('x')","navigator.sendBeacon('x')","eval('1')","new Worker('x')","import('./x.js')","localStorage.x=1","atob('eA==')","//# sourceMappingURL=demo.js.map","const a='https://example.com'","import x from './business.js'",
      "const f=window.fetch","window['fe'+'tch']('x')","\\u0066etch('x')","open('x')","location='x'"]
for name,change in [("a file that is not on the list",put("business-demo/app.js",b"1")),("a source map",put("business-demo/demo.js.map",b"{}")),("a file that is gone",lambda s:os.remove(s+"/business-demo/data.js")),
        ("a link to another place",lambda s:os.symlink("/etc/hosts",s+"/hosts.txt")),("a private key",add("page.js","\n// -----BEGIN PRIVATE KEY-----")),("a path of a computer",add("style.css","\n/* /Users/somebody/work */")),
        ("the private repository",add("docs.html","<!-- nightshift-pve/another -->")),("a link that goes nowhere",add("index.html",'<a href="nothing.html">x</a>')),("a part that is not there",add("index.html",'<a href="business.html#nothing">x</a>')),
        ("a demo that is open",lambda s:open(s+"/business-demo/index.html","w").write(open(SITE+"/business-demo/index.html").read().replace("connect-src 'none'","connect-src *"))),
        ("a picture that tells more",put("poster.jpg",b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00aaaaaaaa")),("a PDF with a script",add("business-report.pdf","\n/JavaScript (x)")),("a PDF with a name in it",add("business-report.pdf","\n/Author (Somebody)")),
        ("a script in the drawing",swap("logo.svg",b"</svg>",b"<script>1</script></svg>")),("a drawing that does something",swap("logo.svg",b"role=",b"onload='1' role=")),
        ("a picture that is no picture",put("night.jpg",b"PK\3\4 a packed folder")),("a picture with something behind it",lambda s:open(s+"/poster.jpg","ab").write(b"PK\3\4 a packed folder")),
        ("a picture with a remark",swap("poster.jpg",b"\xff\xd8",b"\xff\xd8\xff\xfe\0\6made")),("a PDF with something behind it",lambda s:open(s+"/business-report.pdf","ab").write(b"\nPK\3\4 a packed folder")),
        ("a PDF with a script, written in another way",swap("business-report.pdf",b"%%EOF",b"<</S/J#61vaScript>>\n%%EOF")),("a PDF with a short script",swap("business-report.pdf",b"%%EOF",b"<</JS(1)>>\n%%EOF")),
        ("a PDF with a link",swap("business-report.pdf",b"%%EOF",b"<</URI(x)>>\n%%EOF")),("a PDF with a name in signs",swap("business-report.pdf",b"%%EOF",b"<</Author<FEFF0041>>>\n%%EOF")),
        ("a PDF with a file in a packed part",swap("business-report.pdf",b"%%EOF",b"stream\n"+zlib.compress(b"<</EmbeddedFiles 1 0 R>>")+b"\nendstream\n%%EOF")),
        ("a PDF with a part that cannot be read",swap("business-report.pdf",b"%%EOF",b"stream\n6162>\nendstream\n%%EOF")),
        ("a private key in UTF-16",put("page.js","-----BEGIN PRIVATE KEY-----".encode("utf-16"))),("a private key without its name",add("page.js",'\nconst k="MC4CAQAwBQYDK2VwBCIEIAAAAAAAAAAA"')),
        ("a path of Windows",add("page.js","\n// C:\\Users\\somebody")),("a sign that nobody sees",lambda s:open(s+"/page.js","ab").write("\n// \u202e".encode())),
        ("Python under another name",put("model.js",b"import os\ndef judge(copy, real):\n    return copy == real\n")),("Python in a remark of the demo",add("business-demo/demo.js","\n/*\n    def judge(copy, real):\n        return 1\n*/")),
        ("a template",add("business-demo/index.html","<!-- {% if role %} -->")),("a form of a server",add("page.js","\nconst csrf = 1")),("a question to a database",add("business-demo/data.js","\n// SELECT id FROM clusters")),
        ("a page with a script from elsewhere",add("business.html",'<script src="https://example.com/x.js"></script>')),("a style from elsewhere",add("style.css","\n@import 'https://example.com/x.css';")),
        ("a demo that lets every script in",swap("business-demo/index.html",b"script-src 'self'",b"script-src * 'unsafe-inline'")),("a demo that goes elsewhere",swap("business-demo/index.html",b"<title>",b'<meta http-equiv="refresh" content="1;url=//example.com"><title>')),
        ("a link in the demo without quotes",add("business-demo/index.html","<a href=//example.com>x</a>")),
        *[("in the demo: "+x,add("business-demo/demo.js","\n"+x)) for x in DEMO]]:
    c,o=look(change); t("stopped: "+name,c==1 and "Traceback" not in o,o)

# A browser keeps files, and a phone keeps tabs. What goes online carries its version, so after an update nobody looks at the old one
def online(change=None):
    d=tempfile.mkdtemp(); s=d+"/site"; shutil.copytree(SITE,s)
    try:
        if change: change(s)
        r=subprocess.run([sys.executable,H+"/../site.py",s,"--to",d+"/out"],capture_output=True,text=True); got={}
        for at,_,names in os.walk(d+"/out"):
            for x in names:
                with open(os.path.join(at,x),"rb") as f: got[os.path.relpath(os.path.join(at,x),d+"/out")]=f.read()
        return r.returncode,r.stdout+r.stderr,got
    finally: shutil.rmtree(d)
c,o,A=online(); v=A.get("version.txt",b"").decode().strip(); t("the site is written as it goes online",c==0 and re.fullmatch("[0-9a-f]{12}",v),o)
t("the same files are the same version",online()[2]==A)
_,_,B=online(add("style.css","\n/* another colour */")); w=B["version.txt"].decode().strip(); t("one sign more is another version",w!=v and w.encode() in B["index.html"] and v.encode() not in B["index.html"])
loose=[f"{x}: {y}" for x,data in A.items() if x.endswith((".html",".css",".js")) for y in re.findall(r"""(?:\b(?:src|href)=|from |url\()["']?(?!https?:|data:|[#$])([^"'\s)>]+\.(?:css|js|jpg|png|svg|ico|pdf|ics))["')]""",data.decode())]
t("nothing is loaded without its version",not loose,"\n".join(loose))
pages=[x for x in A if x.endswith(".html") and x not in("demo.html","business-demo/index.html")]
t("every page asks whether it is the newest",len(pages)==5 and all(A[x].count(f'<script src="fresh.js?v={v}" data-version="{v}" defer></script>'.encode())==1 for x in pages),str(pages))
c,o,C=online(put("business-demo/app.js",b"1")); t("a site that is not right is not written",c==1 and not C,o)
# fresh.js itself, in a browser that is played: what is online, what the page is, what was tried before
PLAY="""const [src,online,page,state,open]=JSON.parse(process.argv[1]);let asked=[],again=0,kept=state;
globalThis.document={currentScript:{dataset:{version:'aaaaaaaaaaaa'}},hidden:false,querySelector:()=>open?{}:null,addEventListener(){}};globalThis.addEventListener=()=>{};globalThis.location={href:'https://x.test/docs.html#a',reload(){again++}};
globalThis.history={get state(){return kept},replaceState(s){kept=s}};globalThis.fetch=async(u,o)=>{asked.push(o.cache);if(online===null)throw Error('no network');return{ok:true,text:async()=>u.startsWith('version')?online:page}};
(0,eval)(src);setTimeout(()=>console.log(JSON.stringify([again,asked.length,kept])),30)"""
NEW="bbbbbbbbbbbb"; GOT=f'<script data-version="{NEW}">'
if shutil.which("node"):
    with open(SITE+"/fresh.js") as f: SRC=f.read()
    for name,args,want in [("the newest page stays",["aaaaaaaaaaaa\n","",None,False],[0,1,None]),("an old page fetches itself again",[NEW+"\n",GOT,None,False],[1,2,{"fresh":NEW}]),("but not twice for one version",[NEW,GOT,{"fresh":NEW},False],[0,1,{"fresh":NEW}]),
            ("nor while the new page is not there yet",[NEW,"old",None,False],[0,2,None]),("nor under a window that is open",[NEW,GOT,None,True],[0,0,None]),("no network is no trouble",[None,"",None,False],[0,1,None]),("an answer that is no version is nothing",["<html>","",None,False],[0,1,None])]:
        r=subprocess.run(["node","-e",PLAY,json.dumps([SRC,*args])],capture_output=True,text=True); t("fresh: "+name,r.stdout.strip() and json.loads(r.stdout)==want,r.stdout+r.stderr)
print(f"{n-bad} passed {bad} failed"); sys.exit(bool(bad))
