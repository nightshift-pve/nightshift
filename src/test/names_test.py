# Every name the code uses has to exist; that way a lost function stands out without running it.
import builtins,dis,importlib.machinery,importlib.util,os,sys,types
H=os.path.dirname(os.path.abspath(__file__)); sys.dont_write_bytecode=True
L=importlib.machinery.SourceFileLoader("ns",H+"/../../nightshift"); M=importlib.util.module_from_spec(importlib.util.spec_from_loader("ns",L)); L.exec_module(M)
known,bad,n=set(vars(M))|set(dir(builtins)),set(),0
def walk(c):
    global n
    n+=1
    for i in dis.get_instructions(c):
        if i.opname in ("LOAD_GLOBAL","LOAD_NAME") and i.argval not in known and i.argval not in local.get(c,()): bad.add((c.co_name,i.argval))
    for x in c.co_consts:
        if isinstance(x,types.CodeType): walk(x)
src=compile(open(H+"/../../nightshift").read(),"nightshift","exec"); local={}
def classes(c):
    for x in c.co_consts:
        if isinstance(x,types.CodeType): local[x]=set(x.co_names) if x.co_flags&2==0 else (); classes(x)
classes(src); walk(src)
for b in sorted(bad): print("FAIL unknown name",b)
print(f"{n-len(bad)} passed {len(bad)} failed"); sys.exit(bool(bad))
