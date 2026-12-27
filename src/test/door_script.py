#!/usr/bin/env python3
"""Prints the script that "nightshift external setup" runs on a machine, for one public key. Usage: door_script.py KEY.pub, after build.py"""
import importlib.machinery, importlib.util, pathlib, sys

sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("nightshift", str(pathlib.Path(__file__).resolve().parents[2] / "nightshift"))
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("nightshift", loader))
loader.exec_module(m)
print(m.ext_script([" ".join(pathlib.Path(sys.argv[1]).read_text().split()[:2])]), end="")
