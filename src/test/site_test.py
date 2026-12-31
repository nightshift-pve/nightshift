# What goes online is only what is on the list: the site as it is passes, and every way in which something else could slip in is stopped.
import os,shutil,subprocess,sys,tempfile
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
def put(name,data):
    def f(s): open(f"{s}/{name}","wb").write(data)
    return f
c,o=look(); t("the site as it is",c==0,o)
DEMO=["fetch('x')","new WebSocket('x')","navigator.sendBeacon('x')","eval('1')","new Worker('x')","import('./x.js')","localStorage.x=1","atob('eA==')","//# sourceMappingURL=demo.js.map","const a='https://example.com'","import x from './business.js'"]
for name,change in [("a file that is not on the list",put("business-demo/app.js",b"1")),("a source map",put("business-demo/demo.js.map",b"{}")),("a file that is gone",lambda s:os.remove(s+"/business-demo/data.js")),
        ("a link to another place",lambda s:os.symlink("/etc/hosts",s+"/hosts.txt")),("a private key",add("page.js","\n// -----BEGIN PRIVATE KEY-----")),("a path of a computer",add("style.css","\n/* /Users/somebody/work */")),
        ("the private repository",add("docs.html","<!-- nightshift-pve/business -->")),("a link that goes nowhere",add("index.html",'<a href="nothing.html">x</a>')),("a part that is not there",add("index.html",'<a href="business.html#nothing">x</a>')),
        ("a demo that is open",lambda s:open(s+"/business-demo/index.html","w").write(open(SITE+"/business-demo/index.html").read().replace("connect-src 'none'","connect-src *"))),
        ("a picture that tells more",put("poster.jpg",b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00aaaaaaaa")),("a PDF with a script",add("business-report.pdf","\n/JavaScript (x)")),("a PDF with a name in it",add("business-report.pdf","\n/Author (Somebody)")),
        *[("in the demo: "+x,add("business-demo/demo.js","\n"+x)) for x in DEMO]]:
    c,o=look(change); t("stopped: "+name,c==1 and "Traceback" not in o,o)
print(f"{n-bad} passed {bad} failed"); sys.exit(bool(bad))
