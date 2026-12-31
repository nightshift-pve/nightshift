# What goes online is only what is on the list: the site as it is passes, and every way in which something else could slip in is stopped.
import os,shutil,subprocess,sys,tempfile,zlib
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
print(f"{n-bad} passed {bad} failed"); sys.exit(bool(bad))
