# The parts of the source share one namespace. So no name may be made in two of them, and nothing may quietly replace something else.
import ast,builtins,os,re,sys
from collections import defaultdict
H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H+"/.."); res=[]
def t(name,bad): res.append(not bad); print(("  ok   " if not bad else "  FAIL ")+name+("" if not bad else "\n    "+"\n    ".join(sorted(bad))))
# only read, never run: build.py writes the file that other tests are using at that moment
B=ast.parse(open(H+"/../build.py",encoding="utf-8").read()); PARTS=next(ast.literal_eval(x.value) for x in B.body if isinstance(x,ast.Assign) and getattr(x.targets[0],"id","")=="PARTS")
files=["main.py",*PARTS]; made=defaultdict(set); methods={}; bases={}; trees={}
def names(node):
    if isinstance(node,(ast.FunctionDef,ast.ClassDef)): return {node.name}
    if isinstance(node,(ast.Assign,ast.AnnAssign)): return {n.id for x in (node.targets if isinstance(node,ast.Assign) else [node.target]) for n in ast.walk(x) if isinstance(n,ast.Name)}
    if isinstance(node,(ast.If,ast.Try,ast.With,ast.For)): return {n for x in ast.iter_child_nodes(node) for n in names(x)}
    if isinstance(node,(ast.Import,ast.ImportFrom)): return {(a.asname or a.name).split(".")[0] for a in node.names}
    return set()
for f in files:
    text=re.sub(r"@@[A-Z0-9_]+@@","",open(f"{H}/../{f}",encoding="utf-8").read()); trees[f]=ast.parse(text,f)
    for node in trees[f].body:
        for n in names(node): made[n].add(f)
        if isinstance(node,ast.ClassDef): methods[node.name]={x.name for x in node.body if isinstance(x,ast.FunctionDef)}; bases[node.name]=[x.id for x in node.bases if isinstance(x,ast.Name)]
t("no name is made in two parts",[f"{n}: {', '.join(sorted(w))}" for n,w in made.items() if len(w)>1])
t("no name hides one of Python itself",[f"{n}: {', '.join(w)}" for n,w in made.items() if hasattr(builtins,n) and n!="print" and not n.startswith("__")])      # print is translated, see lang.py
# what Worker is made of: a method in two of them would make one of the two disappear without a word
W=[c for c in ["Worker",*bases["Worker"]] if c in methods]; own=defaultdict(list); [own[m].append(c) for c in W for m in methods[c]]
t("no part of a run replaces a method of another part",[f"{m}: {', '.join(c)}" for m,c in own.items() if len(c)>1])
print(sum(res),"passed",len(res)-sum(res),"failed"); sys.exit(not all(res))
