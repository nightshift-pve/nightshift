#!/usr/bin/env python3
"""nightshift - updates every LXC, VM and host of a Proxmox cluster.

A single file, Python standard library only. Start it on one node;
the other nodes are reached through the SSH trust of the cluster.

SPDX-License-Identifier: AGPL-3.0-or-later
Copyright (C) 2026 the Nightshift authors
"""
import sys

if __name__ == "__main__" and not sys.flags.isolated and not getattr(sys.flags, "safe_path", False):
    del sys.path[0]     # never load modules from the folder this script happens to be in

import argparse
import builtins
import base64
import bz2
import calendar
import contextlib
import copy
import difflib
import email.message
import email.utils
import fcntl
import fnmatch
import functools
import getpass
import hashlib
import hmac
import html
import http.client
import http.server
import io
import ipaddress
import itertools
import json
import math
import os
import pwd
import random
import re
import secrets
import select
import selectors
import shlex
import shutil
import signal
import smtplib
import socket
import socketserver
import ssl
import struct
import subprocess
import termios
import textwrap
import threading
import time
import traceback
import tempfile
import tty
import types
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree
import zlib
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as wait_for
from pathlib import Path

VERSION = "5.46.2"
OURS = r"nightshift|pve-update"         # the name up to and including 5.17
ETC_PVE = Path(os.environ.get("PVU_ETC_PVE", "/etc/pve"))
ETC = Path(os.environ.get("PVU_ETC", "/etc"))
LOGDIR = Path(os.environ.get("PVU_LOG", "/var/log/nightshift"))
RUNDIR = Path(os.environ.get("PVU_RUN", "/run/nightshift"))
POLL = float(os.environ.get("PVU_POLL", "2"))
CPUINFO = os.environ.get("PVU_CPUINFO", "/dev/null" if "PVU_ETC_PVE" in os.environ else "/proc/cpuinfo")     # a test does not depend on the computer it runs on
LOCK = ETC_PVE / "pve-update.lock"      # old name, so a node with an older version never starts at the same time
AGENT = "/var/lib/pve-update/agent.sh"
STDPATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
WIN_UPLOAD = r"""$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'
$root = @($env:ProgramW6432, $env:ProgramFiles | Where-Object { $_ })[0]
$dir = Join-Path $root 'pve-update'
[void](New-Item -ItemType Directory -Force -Path $dir)
$text = (@($input) -join "`n")
$file = Join-Path $dir 'agent.ps1'
[IO.File]::WriteAllText($file, $text)
[Console]::Out.WriteLine('path=' + $file)
[Console]::Out.WriteLine('size=' + $text.Length)
"""
EXTRAS = ("docker", "snap", "flatpak")
APPS = "apps"       # chosen by name only: 'all' already stood for these three in existing schedules, and apps run an updater from the internet
# Switches that can be turned off: then only report. And what can be added. Value: name used by the agent.
OFFS = {"fix_packages": "pkgs", "fix_conflicts": "conflict", "fix_windows": "wu", "make_room": "room",
        "fix_enterprise": "ent", "fix_keys": "keys", "fix_dead_repos": "dead"}
ONS = {"security_only": "sec", "restart_services": "svc", "fstrim": "trim", "docker_prune": "prune", "remove_leftovers": "old"}
SWITCHES = ("autoremove", *OFFS, *ONS, "ensure_install", "firewalls")
SOFT_LISTS = ("remove", "hold", "ensure")
CONTAINERS = "leftover-containers"   # also a task: containers that are no longer in any compose file
LEFTOVERS = "old-libraries"         # not a program but a task: old libraries that nothing uses any more
OWN = (*SWITCHES, *SOFT_LISTS, "extras", "before", "after", "must_work", "wait_users", "external_backup", "gateway")      # may differ per machine, under [machines.NUMBER]
NOT_YET = ("sles", "opensuse-leap", "opensuse-tumbleweed", "gentoo", "nixos", "void", "slackware")
FAMILIES = ("debian", "alpine", "rpm", "arch", "bsd", "firewall")      # what the agent can handle
SNAP_RE = re.compile(r"^pveupd-(\d{8}-\d{6})$")

# Per topic, so 'nightshift help run' only shows the relevant part
@@HELP@@
@@SETTINGS@@
STUCK = re.compile(r"geen vangnet|geen backup bevestigd|het beperkte account|niet bereikbaar via SSH|geen verse backup|guest agent (reageert|staat)|(Windows )?moet eerst herstarten|node .*is offline|vergrendeld door|"
                   r"cluster heeft geen quorum|de guest agent in deze VM|status is|wacht op de testgroep: |wacht op jouw keuze: |teruggezet op |via de host: |niet aangeraakt, (?!want dit is een firewall)")
BLIND = re.compile(r"^(repo (niet bereikbaar|bestaat niet|is verouderd)|sleutel van repo|de klok van deze machine loopt achter)|^zoeken naar updates ging maar half goed|"
                   r"^(vraagt (om invoer|akkoord)|virusdefinities niet bijgewerkt)")      # then "up to date" is only half true


def stuck(j):
    return j["result"] == "skipped" and bool(STUCK.match(j["msg"]))


def blind(j):
    """The warning that says updates may be missing on a machine that went well otherwise, or None."""
    return next((w for w in j.get("warnings") or [] if isinstance(w, str) and BLIND.match(w)), None) if j["result"] in ("ok", "uptodate") else None


class Skip(Exception):
    again = False       # True: no answer, try again later


class Fail(Exception):
    again = False


class Late(Fail):
    """No answer to the question to start: whether it still begins is unknown."""


def no_answer(e, r=None):
    """The machine did not answer. An error that does not pass by itself does not count."""
    e.again = not (r and re.search(r"No space left|Read-only file system|Permission denied", r.err + r.out))
    return e


class CutOff(Fail):
    """The run itself dropped out halfway."""


class Usage(Exception):
    pass


class BadConfig(Usage):
    """The settings are not right. The text may hold an address or a password, so not everybody gets to see it."""


class Busy(Usage):
    """A run is already active; a schedule waits for it."""


@@LANG@@
@@CONFIG@@


@@SOFTWARE@@


@@CLUSTER@@


@@LOCK@@


@@SHARED@@


@@WORKER@@


@@REPORT@@


@@COMMANDS@@


@@MAIL@@


@@REST@@


@@ROUND@@


@@CLOSED@@


@@REHEARSE@@


@@DOORS@@


@@WEB@@

@@FOLLOW@@


@@API@@


@@LINK@@


@@THROUGH@@


@@NEWER@@


@@ATTACKED@@


@@WAITING@@


@@EXTERNAL@@

@@HOSTS@@


def main():
    os.umask(os.umask(0o022) & 0o077 | 0o022)       # whoever starts us: our own folders stay usable for ourselves
    argv = sys.argv[1:]
    if not argv or argv[0] in ("help", "-h", "--help") or set(argv[1:]) & {"-h", "--help"}:
        words = [x for x in argv if x not in ("help", "-h", "--help")]
        try:
            return show_help(words[0].lower() if words else None, short=not argv)
        except Usage as e:
            print(f"Fout: {e}", file=sys.stderr)
            return 2
    cmd, rest = argv[0], argv[1:]
    if cmd in ("--version", "version"):
        print(VERSION)
        return 0
    if cmd in ("_gate", "_httpd", "_do", "_cert", "_gateway", "_doors"):
        return {"_gate": cmd_gate, "_httpd": cmd_httpd, "_do": cmd_do, "_cert": cmd_cert, "_gateway": cmd_gateway, "_doors": cmd_doors}[cmd](rest)
    commands = {
        "run": lambda: cmd_run("run", rest), "check": lambda: cmd_run("check", rest),
        "upgrade": lambda: cmd_run("upgrade", rest), "repair": lambda: cmd_run("repair", rest), "reboot": lambda: cmd_run("reboot", rest),
        "software": lambda: cmd_software(rest),
        "remove": lambda: cmd_run("remove", rest), "agent": lambda: cmd_run("agent", rest), "list": lambda: cmd_list(rest),
        "watch": lambda: cmd_watch(rest), "stop": lambda: cmd_watch(rest, stop=True),
        "report": lambda: cmd_report(rest), "rollback": lambda: cmd_rollback(rest),
        "cleanup": lambda: cmd_cleanup(rest), "timer": lambda: cmd_timer(rest),
        "pause": lambda: cmd_pause(rest), "resume": lambda: cmd_resume(rest),
        "config": lambda: cmd_config(rest), "web": lambda: cmd_web(rest),
        "install": lambda: cmd_install(rest), "uninstall": lambda: cmd_uninstall(rest), "self-update": lambda: cmd_self_update(rest),
        "checkmk": lambda: cmd_checkmk(rest), "api": lambda: cmd_api(rest), "connect": lambda: cmd_connect(rest), "round": lambda: cmd_round(rest), "_round": lambda: cmd_round_tick(rest), "rehearse": lambda: cmd_rehearse(rest), "gateway": lambda: cmd_through_host(rest), "_rehearsals": lambda: cmd_rehearsals(rest), "_copies": lambda: cmd_copies(rest), "hosts": lambda: cmd_hosts(rest), "mail": lambda: cmd_mail(rest), "external": lambda: cmd_external(rest), "changes": lambda: cmd_changes(rest), "power": lambda: cmd_switch(rest), "_look": lambda: cmd_look(rest), "_ahead": lambda: cmd_ahead(rest), "_hosts": lambda: cmd_roll(rest), "_worker": lambda: cmd_worker(rest), "_backups": lambda: cmd_backups(rest), "_power": lambda: cmd_power(rest)}

    def missed(e):
        """A planned schedule that could not start must not go unnoticed."""
        if cmd in ("run", "check", "repair", "reboot", "remove", "_round") and os.environ.get("INVOCATION_ID") \
                and not os.environ.get("PVU_BY") and not sys.stdin.isatty():
            try:
                notify(load_config()["notify"], {"run": "", "jobs": []}, str(e) if cmd == "_round" else f"nightshift {' '.join(argv)}\n{e}",
                       **({"head": "De patchronde kon niet verder"} if cmd == "_round" else {"head": CUT_OFF} if isinstance(e, CutOff) else {}))
            except Exception as x:
                print(f"melding versturen mislukt: {x}", file=sys.stderr)
    try:
        if cmd not in commands:
            raise Usage(f"onbekend commando '{cmd}', zie: nightshift help")
        if "PVU_ETC_PVE" not in os.environ:
            if os.geteuid() != 0:
                raise Usage("nightshift moet als root draaien")
            if not shutil.which("pvesh"):
                raise Usage("dit is geen Proxmox-host: start nightshift op een van je nodes")
        RUNDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        return commands[cmd]()
    except Usage as e:
        print(f"Fout: {e}", file=sys.stderr)
        missed(e)
        return 2
    except Fail as e:
        print(f"Mislukt: {e}", file=sys.stderr)
        missed(e)
        return 1
    except BrokenPipeError:
        raise
    except (OSError, subprocess.SubprocessError) as e:        # a full disk for example
        print(f"Mislukt: {e}", file=sys.stderr)
        missed(e)
        return 1
    except KeyboardInterrupt:
        return 130


AGENT_SH = r'''
@@AGENT@@'''

DOOR_SH = r'''
@@DOOR@@'''

AGENT_PS1 = r'''
@@AGENTPS1@@'''

if __name__ == "__main__":
    sys.exit(main())
