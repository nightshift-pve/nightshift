# What it says about a machine on which a run went wrong: how it was left behind, and what to do about it.
import importlib.util, os, sys, types
os.environ["PVU_LANG"] = "nl"; sys.dont_write_bytecode = True
H = os.path.dirname(os.path.abspath(__file__))
ns = types.ModuleType("ns"); ns.__file__ = H + "/../../nightshift"; sys.modules["ns"] = ns; exec(compile(open(ns.__file__).read(), "nightshift", "exec"), ns.__dict__)
good = bad = 0
def t(n, c):
    global good, bad
    print("  ok  " if c else "  FAIL", n); good += bool(c); bad += not c
def a(result, msg="", mode="run", **k): return dict(ns.advice(dict(result=result, msg=msg, **k), mode))
NOW, DO = "Stand nu", "Wat te doen"
t("nothing to say when it went well, was skipped or was only a check", not a("ok") and not a("skipped", "staat uit") and not a("failed", "upgrade mislukt", mode="check"))
t("put back is said as such", a("rolledback", "ging mis en is teruggezet")[NOW].startswith("Teruggezet") and "logboek" in a("rolledback", "ging mis en is teruggezet")[DO])
t("updated, but something is not running", a("unhealthy", "service nginx draait niet")[NOW].startswith("Bijgewerkt") and "service" in a("unhealthy", "service nginx draait niet")[DO])
t("part of it may be installed: only said when something changed", "Een deel" in a("failed", "upgrade mislukt: E: dpkg", changed=[["a", "1", "2"]])[NOW] and NOW not in a("failed", "upgrade mislukt: E: dpkg"))
t("nothing changed is only said when that is known", a("failed", "schijf bijna vol, niets bijgewerkt")[NOW] == "Er is niets veranderd")
for msg, word in (("upgrade mislukt: E: Sub-process", "Repareren"), ("schijf bijna vol, niets bijgewerkt", "ruimte"), ("Windows Update gaf 0x80073712", "Repareren"), ("hangt: geen uitvoer meer", "console")):
    t(f"advice for '{msg[:28]}'", word in a("failed", msg)[DO])
t("the message itself weighs more than a remark", "ruimte" in a("failed", "schijf bijna vol, niets bijgewerkt", warnings=["service x draait niet"])[DO])
t("an unknown error still gets a next step", "logboek" in a("failed", "iets heel anders")[DO])
os.environ["PVU_LANG"] = "en"
texts = [x for _, x in ns.ADVICE]; cat = open(H + "/../lang/cli_en.txt", encoding="utf-8").read()
t("every advice exists in English", all(f"\n{x}|" in cat for x in texts))
print(good, "passed", bad, "failed"); sys.exit(bad > 0)
