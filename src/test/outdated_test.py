# When a machine counts as "not updated for a long time", according to the overview.
import importlib.util, os, sys, time, types
os.environ.setdefault("PVU_LANG", "nl")
H = os.path.dirname(os.path.abspath(__file__))
from importlib.machinery import SourceFileLoader
L = SourceFileLoader("ns", H + "/../../nightshift"); sys.dont_write_bytecode = True
ns = types.ModuleType("ns"); ns.__file__ = H + "/../../nightshift"; sys.modules["ns"] = ns; exec(compile(open(ns.__file__).read(), "nightshift", "exec"), ns.__dict__)
now, DAG, goed, fout = time.time(), 86400, 0, 0
def t(n, c):
    global goed, fout
    print("  ok  " if c else "  FAIL", n); goed += bool(c); fout += not c
def run(dagen, mode, result, msg="", **k): return ns.filled({"mode": mode, "start": now - dagen * DAG, "done": True, "jobs": [{"key": "101", "result": result, "msg": msg, "end": now - dagen * DAG, **k}]})
G = {"key": "101", "id": 101, "name": "web", "node": "n", "kind": "lxc", "os": "linux", "ost": "debian", "tags": [], "snap": None, "times": {}}
def rij(*runs, tags=()): return ns.standing({**G, "tags": list(tags)}, ns.latest(list(runs)).get("101", {}))
UP = ("check", "ok", "3 updates beschikbaar")
t("a check with updates does not count as up to date", rij(run(1, *UP), run(40, "run", "ok", "3 updates"))["old"])
t("updated last week", not rij(run(1, *UP), run(7, "run", "ok", "3 updates"))["old"])
t("up to date last week according to a check", not rij(run(1, *UP), run(7, "check", "uptodate", "al bijgewerkt"), run(50, "run", "ok"))["old"])
t("failed run does not count", rij(run(2, "run", "failed", "stuk"), run(45, "run", "ok"))["old"])
t("known only briefly: nothing to say about it", not rij(run(1, *UP), run(5, *UP))["old"])
t("updates open for 60 days already", rij(run(1, *UP), run(60, *UP))["old"])
t("skip: do not report", not rij(run(1, *UP), run(60, *UP), tags=["noupdate"])["old"])
t("never seen", not rij()["old"])
ON = lambda *r: ns.standing(G, ns.latest(list(r)).get("101", {}))["left"]
t("number of old libraries from the check", ON(run(1, *UP, left=3)) == 3 and ON(run(1, *UP)) == 0)
t("no longer in the menu after removing", ON(run(0, "remove", "ok", "3 oude bibliotheken weggehaald", left=0), run(1, *UP, left=3)) == 0)
t("removing other software does not change that", ON(run(0, "remove", "ok", "salt verwijderd"), run(1, *UP, left=3)) == 3)
ns.known_software("old-libraries", True)
SP = ns.clean_spec(dict(act="remove", pick=["101"], os=[], nodes=[], flags=[], remove=["old-libraries"], parallel=None), [G])
t("task from the web interface", ns.spec_argv(SP) == ["remove", "old-libraries", "101"] and ns.role_for("start", {"spec": SP}) == 3)
t("container name stays literal", ns.note_list(["Docker-container error-pages hoort bij project 'web', maar service 'error-pages' staat niet meer in het compose-bestand: niet bijgewerkt. Niet meer nodig? docker rm -f error-pages"])[0][1] == "error-pages (project web): niet meer nodig? docker rm -f error-pages")
print(goed, "passed", fout, "failed"); sys.exit(fout > 0)
