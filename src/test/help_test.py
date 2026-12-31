# Guards that every option, setting and command is in the help.
import os; os.environ.setdefault("PVU_LANG","nl")
import os,re,subprocess,sys
B=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); s="\n".join(open(B+"/"+x).read() for x in("main.py","help.py","settings.py","config.py","commands.py","web.py","hosts.py","external.py","api.py","round.py","rest.py","newer.py","link.py")); bad=[]
def h(*a):
    p=subprocess.run([sys.executable,B+"/../nightshift",*a],capture_output=True,text=True); return p.returncode,p.stdout,p.stderr
rc,full,_=h("help")
def eis(ok,wat):
    if not ok: bad.append(wat)
opts=set(re.findall(r'add_argument\("(--[\w-]+)"',s))-{"--hold"}; run=set(re.findall(r'add_argument\("(--[\w-]+)"',s[s.index("def run_parser("):s.index("def cmd_worker(")]))-{"--always","--also","--containers","--restart"}
cmds=set(re.findall(r'"(\w+)": lambda',s))-{"_worker","_backups","_round","_power","_hosts","_look","_ahead","_rehearsals","_copies"}; d=s[s.index("DEFAULTS = {"):]; keys=set(re.findall(r'^    "(\w+)":',d[:d.index("\n}")],re.M))
eis(rc==0,"help returns an error"); [eis(re.search(re.escape(o)+r"(?![\w-])",full),"option "+o) for o in opts]; [eis(re.search(rf"^  {c}\b",full,re.M),"command "+c) for c in cmds]
[eis(re.search(rf"^  {k} ",full,re.M),"setting "+k) for k in keys]; [eis(o in h("run","--help")[1],"run --help: "+o) for o in run]
[eis(h("help",c)[0]==0,"help "+c) for c in cmds]; eis("INSTELLINGEN" in h("help","config")[1] and "DOCKER" not in h("help","run")[1],"topics"); eis(h("help","onzin")[0]==2,"unknown topic")
for t in [full]: [eis(len(l)<=80,"too wide: "+l) for l in t.splitlines()]
eis("--containers" in h("remove","--help")[1] and "--restart" in h("agent","--help")[1] and "--leave" in h("hosts","--help")[1],"options of its own"); [eis(o in h("reboot","--help")[1],"reboot --help: "+o) for o in("--always","--not","--parallel","--max-failures","--plain")]; eis(not re.search(r"\{(?!name)\w",full),"text not filled in"); page=subprocess.run([sys.executable,B+"/docs.py",B+"/../nightshift",B+"/../site/docs.html"],capture_output=True,text=True).stdout; eis("</main>" in page and not re.search(r"<li>[^<]*\S {2,}\S",page),"columns of the help run together on the page with documentation")
# a page of the site that cuts off its own body can not be scrolled: only sideways may be cut off
W=B+"/../site/"
for page in [x for x in sorted(os.listdir(W)) if x.endswith(".html")]:
    x=open(W+page,encoding="utf-8").read(); own={"html","body",*("."+c for m in re.findall(r"<body[^>]*class=\"([^\"]*)",x) for c in m.split())}
    css="".join(open(W+f,encoding="utf-8").read() for f in re.findall(r'<link[^>]*href="([\w-]+\.css)"',x))+"".join(re.findall(r"<style>(.*?)</style>",x,re.S))
    for who,what in re.findall(r"([^{}]+)\{([^{}]*)\}",css): eis(not(own & {w.strip() for w in who.split(",")}) or not re.search(r"(?<![\w-])overflow(-y)?:(hidden|clip)",what),f"{page}: {who.strip()} stops scrolling")
# on a phone and a tablet the menu is behind a button, and every page of the site leads to Business
for page in ("index.html","business.html","about.html","docs.html","tested.html"):
    x=open(W+page,encoding="utf-8").read(); eis('popovertarget="pages"' in x and re.search(r'<nav id="pages" popover ',x),page+": no menu on a phone"); eis(page=="business.html" or x.count('href="business.html"')>1,page+": no way to Business")
    eis(all(os.path.exists(W+f) and f'href="{f}"' in x for f in("favicon.ico","logo.svg","apple-touch-icon.png")),page+": without the icon that every browser can show")
eis(re.search(r"@media\(max-width:1020px\)\{\.menu\{display:grid\}",open(W+"style.css",encoding="utf-8").read()),"the button of the menu never shows")
# the logo of Business goes to the top of its own page; the rest of the site is one button away
x=open(W+"business.html",encoding="utf-8").read(); eis('class="brand" href="#top"' in x and '<a class="gh" href="./">Nightshift</a>' in x,"business.html: the logo leaves the page, or there is no way back to Nightshift")
eis('property="og:image" content="https://nightshift-pve.app/business-social.jpg"' in x and os.path.getsize(W+"business-social.jpg")<300_000,"business.html: shared in a chat it does not show its own picture")
# the help as a page: made again it is the page of the site, with every text in its own place and every command as it has to be typed
page=open(W+"docs.html",encoding="utf-8").read(); made=subprocess.run([sys.executable,B+"/docs.py",B+"/../nightshift",W+"tested.html"],capture_output=True,text=True).stdout
eis(made==page,"docs.html is not what docs.py makes of the help: python3 src/docs.py nightshift site/tested.html > site/docs.html")
eis("the sources of its updates, and nothing can reach it</dd>" in page,"docs.html: the second line of a step became a block of code")
eis(all(f"<dt>{n}</dt>\n<dd>{t}</dd>" in page.replace("</dt><dd>","</dt>\n<dd>") for n,t in((0,"good"),(1,"went wrong"),(3,"cannot be judged or not carried out"))),"docs.html: the exit codes stand in one row")
eis(not[x for x in re.findall(r'<p class="sub">([\w-]+)',page) if x not in cmds and x.lower() in cmds],"docs.html: a command with a capital, which does not exist")
eis("<dt class=in>skip</dt>" in page,"docs.html: a choice of an option looks like an option of its own")
# with the keyboard: one step to the text. And without JavaScript: nothing lies on the text, and nothing leads to an empty page
for f in("index.html","business.html","about.html","docs.html","tested.html"):
    x=open(W+f,encoding="utf-8").read(); to=re.search(r'<a class="jump" href="#([\w-]+)"',x); eis(to and f'id="{to[1]}"' in x,f+": no way past the menu")
eis("<noscript><p" in open(W+"demo.html",encoding="utf-8").read(),"demo.html: empty without JavaScript"); x=re.search(r"<noscript><style>(.*?)</style>",open(W+"index.html",encoding="utf-8").read())[1]
eis(".step.hero{margin-top:0;padding-top:" in x and re.search(r'#hud,[^}]*a\[href="#show"\]\{display:none\}',x),"index.html without JavaScript: the title is under the menu, or a button leads nowhere")
# promises that Nightshift itself does not make: a VM on a local disk is turned off, and Rehearsal only sees what worked before
x="".join(open(p,encoding="utf-8").read() for p in(W+"index.html",W+"business.html",B+"/../README.md")); [eis(t not in x,"promises too much: "+t) for t in("VMs keep running","everything still works","does not break at your customer","Everything you installed")]
print(f"{len(opts)+len(cmds)+len(keys)-len(bad)} passed {len(bad)} failed"); [print("  FAIL",b) for b in bad]; sys.exit(bool(bad))
