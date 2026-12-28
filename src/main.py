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
import json
import math
import os
import pwd
import random
import re
import secrets
import select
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
import zlib
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as wait_for
from pathlib import Path

VERSION = "5.36.2"
OURS = r"nightshift|pve-update"         # the name up to and including 5.17
ETC_PVE = Path(os.environ.get("PVU_ETC_PVE", "/etc/pve"))
ETC = Path(os.environ.get("PVU_ETC", "/etc"))
LOGDIR = Path(os.environ.get("PVU_LOG", "/var/log/nightshift"))
RUNDIR = Path(os.environ.get("PVU_RUN", "/run/nightshift"))
POLL = float(os.environ.get("PVU_POLL", "2"))
LOCK = ETC_PVE / "pve-update.lock"      # old name, so a node with an older version never starts at the same time
AGENT = "/var/lib/pve-update/agent.sh"
STDPATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
WIN_UPLOAD = r"""$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'
$dir = Join-Path $env:ProgramFiles 'pve-update'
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
OWN = (*SWITCHES, *SOFT_LISTS, "extras", "before", "after", "wait_users", "external_backup")      # may differ per machine, under [machines.NUMBER]
NOT_YET = ("sles", "opensuse-leap", "opensuse-tumbleweed", "gentoo", "nixos", "void", "slackware")
FAMILIES = ("debian", "alpine", "rpm", "arch", "bsd", "firewall")      # what the agent can handle
SNAP_RE = re.compile(r"^pveupd-(\d{8}-\d{6})$")

# Per topic, so 'nightshift help run' only shows the relevant part
HELP = {
    "commando's": """COMMANDO'S
 Uitvoeren
  check DOEL...            tonen wat er zou gebeuren, wijzigt niets
  run DOEL...              bijwerken
  reboot DOEL...           herstarten, alleen waar nodig
  repair DOEL...           kapot pakketbeheer, repo's of Windows Update fixen
  remove WAT DOEL...       software verwijderen
  upgrade MACHINE...       Debian naar de volgende hoofdversie
  agent DOEL...            guest agent installeren en aanzetten in VM's
  hosts                    Proxmox-hosts één voor één herstarten
  power on|off DOEL...     aanzetten (en controleren), uitzetten, of restart
 Volgen
  watch                    meekijken met de lopende run
  stop                     lopende run netjes stoppen
  report                   tabel van de laatste run
  changes [MACHINE]        welke versies er veranderden of klaarstaan
 Beheer
  list [DOEL...]           alle guests, met status en backup
  software [ZOEKTERM]      welke software op welke machines staat
  rollback ID              terug naar de snapshot
  cleanup                  oude eigen snapshots en logs verwijderen
  timer                    run op vaste dagen instellen
  round                    patchronde: elke maand één weekend, in golven
  config                   actieve instellingen
  external                 machines buiten Proxmox: backup en toegang
  mail                     mailserver instellen en een testbericht sturen
  install                  installeren of bijwerken op deze node
  self-update              nieuwste versie plaatsen (--check: alleen kijken)
  uninstall                alles weer weghalen
  web                      webinterface (on, off)
  api                      andere programma's toegang geven (on, off)
  checkmk                  updates van alle machines in Checkmk (on, off)
  version                  versienummer
  help [ONDERWERP]         alles, of één onderwerp
""",
    "doel": """DOEL (meer dan één mag)
  103  pihole  'web*'      op nummer, naam of patroon
  linux  windows           op besturingssysteem (niet herkend: onbekend)
  lxc  vm  external        op soort; external = buiten Proxmox
  all                      alle guests, zonder de hosts
  node:pve1                alles op één node
  tag:web                  alles met deze Proxmox-tag
  host                     alle Proxmox-hosts
  host:pve1                één Proxmox-host
""",
    "opties": """OPTIES (run, check, repair)
 Selectie
  --not DOEL...            overslaan; zet het doel ervoor: run all --not 105 106
  --start-stopped          uitgezette guests ook doen, daarna weer uit
 Vangnet
  --snapshot               eerst een snapshot maken
  --backup                 eerst een nieuwe backup maken
  --backup-always          ook een backup als er niets bij te werken is
  --auto-rollback          bij problemen vanzelf terug naar de snapshot
  --no-safety-net KEUZE    als die snapshot niet kan en er geen verse backup is:
    backup                 eerst een backup maken [standaard: deze]
    skip                   guest overslaan
    continue               toch bijwerken
  --with-backup            guests zonder verse backup overslaan
  --backup-max-age TIJD    zo oud mag die backup zijn [standaard: 24h]
 Wat er meegaat (de eerste drie: niet bij repair)
  --extras LIJST           docker,snap,flatpak of all, en apps [standaard: none]
                           en apps, zie: nightshift help apps
  --security-only          alleen beveiliging; hosts en --extras wachten dan
  --remove LIJST           deze software verwijderen [standaard: none]
  --windows-source BRON    waar Windows-updates vandaan komen:
    microsoft              rechtstreeks bij Microsoft [standaard: deze]
    wsus                   via je eigen WSUS-server
  --no-autoremove          ongebruikte pakketten laten staan
  --on LIJST  --off LIJST  schakelaars voor deze keer, zie: nightshift config
  --reboot                 daarna herstarten waar nodig, hosts nooit
 Verloop
  --parallel N             zoveel tegelijk per node [standaard: 2, check 8]
  --max-failures N         stoppen na zoveel mislukkingen [standaard: 3 of 5%]
  --rest-now               run: niet wachten op de testgroep (tag canary)
  --until UU:MM            daarna begint er niets nieuws meer
  --preview                alleen tonen hoe lang het duurt en wie herstart
  --plain                  tekstregels in plaats van het live scherm
 Volgorde
  --sort KOLOM             id, naam, node, soort, status, reboot, backup of
                           opmerking [standaard: id]
  --reverse                omgekeerde volgorde
""",
    "herstarten": """HERSTARTEN (reboot DOEL...)
  - alleen guests met 'reboot nodig', Linux en Windows
  - werkt niets bij
  - controleert daarna diensten en poorten
  - dns01 en dns02 nooit tegelijk; gaat één mis, dan blijft de ander staan
  - Windows: wie is aangemeld, wordt afgemeld
  - na een update en volgens schema wacht een herstart op wie nog werkt,
    zie wait_users bij: nightshift help config
  - Proxmox-hosts herstart je met: nightshift hosts restart
 Opties
  --not DOEL...            overslaan; zonder doel telt dan al het andere mee
  --also DOEL...           deze erbij, ook als het daar niet nodig is
  --always                 alles herstarten, ook als het niet nodig is
  --parallel  --max-failures  --until  --plain  --sort  --reverse
""",
    "verwijderen": """VERWIJDEREN (remove WAT DOEL...)
  zabbix-agent             elk programma uit: nightshift software
  'zabbix*'                alles wat zo begint
  zabbix                   ook zabbix-agent, nooit de server
  all                      de lijst uit de instellingen
  old-libraries            oude bibliotheken van een vorige Linux-versie, alleen
                           wat niets meer gebruikt; er blijft een kopie bewaard
  leftover-containers      Docker-containers die in geen compose-bestand meer
                           staan en die niets meer gebruikt; volumes blijven
  - werkt niets bij en herstart niets
  - verdwijnt er dan ook iets anders, dan gebeurt er niets
  - kan nooit: SSH, guest agent, kernel, databases, Docker en Proxmox
  - een eigen repo gaat ook uit, als niets anders die nog gebruikt
  - eerst kijken kan met: check DOEL... --remove WAT
 Opties
  --containers ID:NAAM...  precies deze restcontainers, ook als er nog iets naar
                           verwijst
  --not  --snapshot  --backup  --start-stopped
  --parallel  --max-failures  --until
  --plain  --sort  --reverse
""",
    "agent": """GUEST AGENT (agent DOEL...)
  - zet de optie aan in Proxmox
  - installeert het programma via SSH, als dat adres bij [ssh] staat
  - Windows: legt de virtio-win-ISO in het cd-station, het bestand
    guest-agent\\qemu-ga-x86_64.msi open je daar één keer zelf
  - werkt de agent, dan volgt meteen een controle en gaat de cd er weer uit
  - containers hebben geen agent nodig
 Opties
  --restart                nu uit en weer aan; anders werkt de agent pas na de
                           volgende keer uit en aan (herstarten telt niet)
  --not  --parallel  --max-failures  --until  --plain  --sort  --reverse
""",
    "hosts": """HOSTS HERSTARTEN (één voor één)
  hosts                    wat er per host gebeurt, en hoe het nu staat
  hosts restart            alle hosts waar dat nodig is
  hosts restart pve1 ...   deze hosts, ook als het niet nodig is
  hosts stop               de host die bezig is afmaken, daarna stoppen
 Per host
  1  machines eraf         VM's zonder onderbreking, containers met een korte
                           herstart; wat niet weg kan, gaat zolang uit
  2  herstarten            en wachten tot hij terug is
  3  nakijken              diensten, opslag, quorum en Ceph
  4  machines terug
  - gaat er iets mis, dan stopt het en blijven de andere hosts zoals ze zijn
  - de host waar Nightshift op draait gaat als laatste en gaat zelf verder
  - niet weg kan: lokale opslag, hardware of mappen van de host
 Opties
  --skip-fixed             host overslaan als er iets niet weg kan
  --leave                  machines daarna niet terugzetten
""",
    "overig": """OPTIES VAN ANDERE COMMANDO'S
  list --not DOEL...       guests weglaten
  list --sort KOLOM        ook op os, bereikbaar of tags
  report --full            alle details en uitleg van de laatste run
  report --sort KOLOM      tabel op een andere volgorde
  report --json            alles van de laatste run, voor eigen scripts
  watch --sort KOLOM       live scherm op een andere volgorde
  watch --plain            tekstregels in plaats van het live scherm
  stop --force             meteen stoppen; een update die al loopt gaat door in
                           de machine zelf, zonder controle; geeft ook de lock
                           vrij van een node die is uitgevallen
  rollback ID --from-backup
                           nieuwste backup terugzetten; alles van daarna is weg.
                           Een backup van een andere machine wordt geweigerd
  rollback ID --to NAAM    een bepaalde eigen snapshot in plaats van de nieuwste
  rollback ID --release    weer meenemen in de planning; die slaat een
                           teruggezette machine over tot je hem vrijgeeft
  cleanup --all            ook recente eigen snapshots verwijderen
  timer 06:00 run DOEL...  elke dag om 06:00, met alle opties van run
  timer 06:00 DAGEN run DOEL...
                           alleen dan: mon,thu of 1,15,last (van de maand) of
                           2-tue (tweede dinsdag) of last-sun
  timer                    alle schema's, ook die uit de webinterface
  timer off                alle schema's weg
  - loopt er al een run, dan wacht een schema tot die klaar is
""",
    "ronde": """PATCHRONDE (elke maand één weekend alles bijwerken)
  round                    wat er wanneer gebeurt, en hoe het nu staat
  round on                 aanzetten, met de opties hieronder
  round set                alleen opties aanpassen
  round off                uitzetten
 Golven, na elkaar
  1  Testgroep             tag canary, een paar dagen eerder
  2  Gewoon                alles zonder tag
  3  Belangrijk            tag important
  4  Proxmox-hosts         één voor één, herstarten met: nightshift hosts
  - gaat er in de testgroep iets mis, dan blijft de rest staan tot jij kiest
 Opties bij on en set
  --week N                 1 t/m 4, of 5 = laatste weekend [standaard: 3]
  --from UU:MM             begin op zaterdag [standaard: 22:00]
  --to UU:MM               daarna niets nieuws meer [standaard: 12:00]
  --test-days N            testgroep zoveel dagen eerder [standaard: 2]
  --test-to UU:MM          zo laat mag die nog beginnen [standaard: 06:00]
  --approve on|off         pas verder na jouw akkoord [standaard: off]
  --hosts  --reboot  --snapshot  --backup  --auto-rollback  --extras  --apps
                           ook on of off
  --ahead on|off           de dag ervoor een mail met wat er in de weg staat
                           [standaard: on]
  --mail end|waves         bericht na afloop of na elke golf [standaard: end]
 Kiezen
  round ok                 akkoord na de testgroep
  round again              opnieuw proberen wat misging
  round go                 toch doorgaan met de rest
  round test               testgroep nu meteen
  round pause  resume      stilzetten en weer verder
  round skip  unskip       deze maand niet, of toch wel
  round move 2027-01-23    deze keer een andere zaterdag
""",
    "tags": """PROXMOX-TAGS (op een guest)
  noupdate                 overslaan, behalve als je hem zelf noemt
  canary                   testgroep, als eerste; gaat het mis, dan stopt de run
                           met test_days wacht de rest zoveel dagen
  important                in de patchronde na de gewone machines
  last                     als laatste, één voor één
  snapshot                 altijd eerst een snapshot
  backup-first             altijd eerst een nieuwe backup
  group-xyz                zelfde group-tag: nooit tegelijk
  - dns01 en dns02 gaan ook zonder tag nooit tegelijk
  - gaat het bij de eerste mis, dan blijft de tweede zoals hij is
""",
    "apps": """APPS (--extras apps)
  - apps uit een script van community-scripts.org: met hun eigen updater, zonder
    vragen, precies zoals het commando 'update' in die machine
  - ook Pi-hole, AdGuard Home, ioBroker, OctoPrint, Pterodactyl en UniFi
  - 'all' neemt apps niet mee; samen mag wel: --extras all,apps
  - check laat altijd zien welke apps een nieuwere versie hebben
 Zo blijft het veilig
  1  altijd eerst een eigen snapshot, of een backup als dat niet kan
  2  daarna moeten versie, diensten, poorten en webpagina kloppen
  3  mislukt het? Terug, de oorzaak wegnemen en nog één keer
  4  mislukt het weer? Terug, en de planning laat die versie een week met rust
  - te weinig geheugen of processor: de container krijgt tijdelijk meer
 Wordt niet gedaan
  - apps die iets willen vragen, of waarvan de maker zegt: met de hand
  - apps op een machine buiten Proxmox, want daar is geen vangnet
""",
    "systemen": """SYSTEMEN
 Bijwerken
  Debian, Ubuntu en familie, Alpine, Windows, Home Assistant OS
  Fedora, Red Hat, Rocky, AlmaLinux, CentOS Stream, Oracle, Amazon Linux
  Arch Linux
  FreeBSD, ook het systeem zelf; een nieuwe hoofdversie niet
 Firewalls: pfSense en OPNsense
  - altijd gecontroleerd, alleen bijgewerkt met de instelling firewalls
  - met de updater van de maker, en nooit zonder snapshot of backup
  - herstart als dat bij de update hoort, en kijkt daarna of alles klaar is
 Alleen gemeld
  openSUSE, SLES, Gentoo, NixOS, VyOS en appliances met een eigen interface
""",
    "buiten": """MACHINES BUITEN PROXMOX (via SSH)
 Zet in nightshift.toml:
    [external]
    vps = "root@203.0.113.5"
    nas = "beheer@nas.lan:2222 canary"
  - de naam kies je zelf, achter het adres mogen dezelfde tags als in Proxmox
  - deze node moet er met een sleutel in kunnen: ssh-copy-id root@203.0.113.5
  - een andere gebruiker dan root heeft sudo zonder wachtwoord nodig
  - alleen Linux en FreeBSD
  - kiezen met: vps, ext:vps of external; ze horen ook bij all en linux
 Eerst een backup
  - Nightshift kan er zelf geen maken, daarom werkt hij pas bij als jij
    zegt dat er een is: nightshift external confirm vps
  - dat geldt 7 dagen, instellen met: external_backup = "14d", of "off"
  - of laat je eigen backupscript dit doen als het klaar is:
      touch /var/lib/nightshift-backup
 Een account dat alleen Nightshift mag starten
    nightshift external setup vps
  - maakt daar de gebruiker nightshift, die alleen kan controleren,
    bijwerken, repareren en herstarten; op de machine moet sudo staan
  - geen eigen commando's, geen software verwijderen of toevoegen
  - een nieuwe versie neemt de machine alleen aan met onze handtekening
  --via GEBRUIKER@ADRES    langs deze weg naar binnen om het te maken
  --close-old              daarna de sleutels van dit cluster daar weghalen
  --print                  alleen het script tonen, om daar zelf te draaien
""",
    "hoofdversie": """NIEUWE HOOFDVERSIE (upgrade MACHINE...)
  Debian 11 naar 12, en 12 naar 13
  - alleen met de hand, en je noemt elke machine zelf
 Zo gaat het
  1  eerst uitrekenen of het past, zonder iets te veranderen
  2  een snapshot, of een backup als dat niet kan
  3  bijwerken binnen de oude versie, dan de repo's om, dan de upgrade
  4  herstarten en nakijken: diensten, poorten en netwerk
  - gaat er iets mis, dan komt de snapshot vanzelf terug
  - repo's van anderen gaan mee als zij de nieuwe versie hebben
  - eigen instellingen blijven, de nieuwe standaard komt ernaast te staan
  - de snapshot blijft staan: nightshift rollback ID
 Dit houdt het tegen
  vastgezette pakketten, een kapotte apt, te weinig ruimte, of een Proxmox die
  de nieuwe Debian nog niet in een container kan starten
""",
    "docker": """DOCKER (--extras docker)
  - check laat altijd zien welke containers een nieuwere versie hebben
  - haalt nieuwe images op en vernieuwt draaiende Compose-containers
  - start de nieuwe versie niet, dan komt de vorige terug
 Wordt overgeslagen
  - containers van 'docker run', Swarm of Portainer
  - zelf gebouwde images en images met @sha256
  - containers met label nightshift.enable=false
""",
    "windows": """WINDOWS
  - beveiligings- en kwaliteitsupdates, rechtstreeks van Microsoft
  - geen drivers, previews of nieuwe Windows-versies
  - herstart alleen met --reboot of het commando reboot
  - via je eigen WSUS-server: --windows-source wsus
 Update mislukt: leest de foutcode en herstelt stap voor stap
  - services, updatecache, DISM en sfc, passend bij de fout
  - mist DISM bestanden: van een Windows-ISO in je Proxmox-opslag
  - repair loopt alles na en werkt daarna meteen bij
  - lukt het niet: noemt het kapotte onderdeel en de volgende stap
  - nodig: QEMU guest agent van de virtio-win-iso
""",
    "config": """INSTELLINGEN
 Bestand
  {cfg:<30} hele cluster
  {local:<30} alleen deze node, gaat voor
  - opties op de commandoregel gaan altijd voor
 Instelling en standaardwaarde
{settings} Voorbeeld van het bestand
    extras = ["docker"]
    notify = "ntfy:https://ntfy.sh/mijn-kanaal"
    remove = ["zabbix-agent"]
    hold = ["mariadb*"]
    [ssh]
    "120" = "root@10.0.0.5"
    [machines.120]
    fix_packages = false
    before = "systemctl stop mijn-app"
 Voor en na een update (before, after)
  - alleen op Linux-machines, en alleen als er iets wordt bijgewerkt
  - elk hoogstens 15 minuten
  - gaat 'before' mis, dan wordt de machine niet bijgewerkt
  - 'after' draait altijd als 'before' aan de beurt was
""",
    "mail": """MAIL EN MELDINGEN
  mail to ADRES[,ADRES]    wie het verslag krijgt
  mail to ntfy:URL         liever naar ntfy, of met webhook:URL naar Teams,
                           Slack, Discord, Mattermost of eigen software
  mail test                testbericht sturen, met het antwoord van de server
  mail                     hoe het nu staat, en hoe het laatste bericht afliep
 Hoe mail de deur uit gaat
  mail server ADRES        je eigen mailserver
    --port N               standaard 587, 465 of 25, past bij de beveiliging
    --security KEUZE       starttls [standaard: deze], tls of none
    --user NAAM            het wachtwoord wordt daarna gevraagd
    --from ADRES           afzender [standaard: die van Proxmox]
    --no-check             ook een eigen, onbekend certificaat goedvinden
  mail proxmox [NAAM]      het SMTP-doel dat in Proxmox al is ingesteld
  mail host                het mailprogramma van deze host
  mail auto                Proxmox als daar SMTP staat, anders deze host
  - het wachtwoord staat apart in /etc/pve/priv, alleen leesbaar voor root
  - lukt versturen niet, dan staat dat ook in de webinterface
""",
    "installeren": """INSTALLEREN (één node per cluster is genoeg)
  python3 nightshift install      vanuit de map waar het bestand staat
 Dat regelt
  - het script op /usr/local/sbin/nightshift, dus overal te gebruiken
  - het korte commando update: 'update run linux' = 'nightshift run linux'
  - een oude pve-update verhuist helemaal, het oude commando blijft werken
  - elke dag om 06:00 een controle; een eigen planning blijft staan
  - de webinterface, en Checkmk als de agent op deze node staat
 Nieuwere versie? nightshift self-update, of dit commando met het nieuwe bestand
  --time UU:MM             andere tijd voor de dagelijkse controle
  --no-timer               geen dagelijkse controle instellen
  --no-web                 geen webinterface
 Verwijderen
  uninstall                haalt alles hierboven weer weg
  uninstall --purge        ook instellingen en logs, niet terug te halen
""",
    "web": """WEBINTERFACE (bijwerken, herstarten, planning en instellingen)
  web on                   aanzetten als service, op https poort 8008
  web on POORT             op een andere poort
  web                      status en adres
  web off                  uitzetten, iedereen is dan afgemeld
 Veilig
  - versleuteld, met het certificaat van Proxmox zelf
  - alleen bereikbaar vanaf het eigen netwerk (privé-adressen)
  - aanmelden met je Proxmox-account, met 2FA als dat daar aanstaat
  - rechten komen uit Proxmox, voor wie ze op het hele cluster heeft:
    Administrator beheert, PVEVMAdmin voert uit, PVEAuditor kijkt
  - of zet iemand in Proxmox in een van deze groepen:
    nightshift-view        alleen kijken
    nightshift-operate     ook controleren, bijwerken en herstarten
    nightshift-admin       ook hosts, planning, instellingen, terugzetten
  - wie wat deed staat in het logboek, bij Toegang
  - het adres zie je ook bij het inloggen op deze node
  - nieuwe versie: Instellingen, Versie en update. Een bestand uploaden
    kan alleen als root@pam
  - toont runs die op deze node zijn gestart

CHECKMK (via piggyback)
  checkmk on               de Checkmk-agent op deze node geeft alles door
  checkmk show             precies wat Checkmk krijgt
  checkmk names            hoe elke machine in Checkmk heet
  checkmk off              uitzetten
 Per machine
  Updates                  WARN bij updates, CRIT als het misging,
                           UNKNOWN als hij niet uit te lezen is
  Herstart                 WARN als dat nodig is
  Backup                   CRIT zonder backup, WARN na 8 dagen
 Heet een machine daar anders? Zet dit in nightshift.toml:
    [checkmk]
    name = "{{name}}.klant.nl"
    lower = true
    [checkmk.names]
    "112" = "web02.klant.nl"
 Verder onder [checkmk]
  warn = 1                 WARN vanaf zoveel updates
  reboot = true            WARN als een herstart nodig is
  backup = "8d"            WARN als de backup ouder is
  max_age = "26h"          UNKNOWN als de controle ouder is
  unreadable = true        ook machines die niet uit te lezen zijn
  stopped = false          ook uitgezette machines
""",
    "api": """API (andere programma's laten kijken en opdrachten geven)
  api                      staat hij aan, en welke sleutels zijn er
  api on, off              aan- of uitzetten [standaard: uit]
  api new NAAM             sleutel maken, die zie je maar één keer
    --role ROL             view kijkt, operate voert uit, admin beheert
    --only WAT             alleen deze machines of tags: 101,web,tag:klant
    --from ADRES           alleen vanaf dit adres: 10.0.0.5 of 10.0.0.0/24
    --until DATUM          geldig tot en met: 2027-01-23
    --hook ADRES           hierheen melden wat klaar of mislukt is
    --no-check             daar ook een eigen certificaat goedvinden
  api renew NAAM           nieuwe sleutel, de oude werkt meteen niet meer
  api take NAAM            overnemen van wie hem maakte
  api remove NAAM          intrekken
  api test NAAM            proefbericht naar het adres voor terugmelden
  api docs                 alle adressen; ook op /api/v1/openapi.json
  - sleutels maken en een nieuwe versie plaatsen kan nooit via de API
  - een sleutel mag nooit meer dan wie hem maakte of overnam
  - wat een sleutel laat doen staat met zijn naam in het logboek
  - in een rustperiode doet de API alleen controles
""",
    "voorbeelden": """VOORBEELDEN
 Eerst kijken
  nightshift check all host                 alle machines en Proxmox-hosts
 Machines bijwerken
  nightshift run 103                        één machine
  nightshift run 103 105 pihole             meer machines, op nummer of naam
  nightshift run linux                      alleen Linux
  nightshift run windows                    alleen Windows
  nightshift run all                        Linux en Windows
 Machines overslaan
  nightshift run all --not 105              alles behalve één
  nightshift run linux --not 105 106 110    alles behalve een paar
 Proxmox-hosts bijwerken
  nightshift run host:pve1                  één host
  nightshift run host                       alle hosts
 Herstarten waar nodig
  nightshift reboot 103 105                 deze machines
  nightshift reboot all                     Linux en Windows
  nightshift reboot --not 105 106           alles behalve deze
  nightshift run windows --reboot           bijwerken en daarna herstarten
 Meer
  nightshift run all --security-only        alleen beveiligingsupdates
  nightshift software zabbix                waar staat dit programma
  nightshift remove zabbix-agent all        dit programma overal weghalen
  nightshift run 103 --extras docker        ook Docker-containers bijwerken
  nightshift timer 06:00 run linux          elke dag om 06:00
""",
    "scherm": """TIJDENS EEN RUN
 Muis en toetsen
  pijltjes  PgUp  PgDn     scrollen
  Home  End                begin of einde van de lijst
  klik op een kolomkop     sorteren, nog een keer = omdraaien
  muiswiel                 scrollen
  Shift + slepen           tekst selecteren
  s                        sorteren zonder muis: volgende kolom (S = vorige)
  r                        volgorde omdraaien
  Esc                      gewone weergave, actieve machines vooraan
  Ctrl+C                   scherm sluiten, de run gaat door
  q                        scherm sluiten als de run klaar is
 Als een machine hangt
  20 minuten stil          de volgende machine begint alvast (Windows: 40)
  40 minuten stil          en verder niets meer bezig: 'mislukt' (Windows: 80)
  - bij check is dat al na 5 en 10 minuten (Windows: 10 en 20)
 Exitcode
  0                        goed
  1                        iets mislukt, te controleren of voortijdig gestopt
  2                        verkeerd gebruikt
  130                      scherm gesloten met Ctrl+C
 Logs
  {log}
""",
}
@@HELP_EN@@
SHORT_HELP = ("commando's", "doel", "voorbeelden")
HELP_FOR = {    # command or topic -> parts of the help
    **dict.fromkeys(("run", "check", "repair"), ("doel", "opties", "tags", "voorbeelden", "scherm")),
    "reboot": ("doel", "herstarten", "tags", "voorbeelden"),
    "upgrade": ("hoofdversie",), "apps": ("apps",), "extras": ("docker", "apps"), "systems": ("systemen",), "external": ("buiten",),
    "remove": ("doel", "verwijderen", "tags", "voorbeelden"), "agent": ("doel", "agent"), "hosts": ("hosts",),
    "power": ("commando's", "doel"), "changes": ("doel",),
    "list": ("doel", "overig"), "software": ("verwijderen",),
    **dict.fromkeys(("watch", "stop", "report", "rollback", "cleanup", "timer"), ("overig",)),
    "round": ("ronde",), "ronde": ("ronde",), "mail": ("mail",), "api": ("api",), "notify": ("mail",), **dict.fromkeys(("install", "uninstall", "self-update", "version"), ("installeren",)), "web": ("web",), "checkmk": ("web",), "config": ("config",), "tags": ("tags",), "docker": ("docker",), "windows": ("windows",)}
SETTINGS = {
    "language": "taal: en of nl",
    "snapshot": "altijd eerst een snapshot maken",
    "backup_first": "altijd eerst een backup maken",
    "backup_max_age": "zo oud mag een verse backup hoogstens zijn",
    "no_safety_net": "snapshot kan niet: backup, skip of continue",
    "backup_storage": "storage voor die backup; leeg = meeste ruimte",
    "parallel": "guests tegelijk bijwerken, per node",
    "parallel_check": "guests tegelijk controleren, per node",
    "max_failures": "zoveel mislukkingen (of 5%): niets nieuws",
    "max_removals": "upgrade die er meer verwijdert, gaat beperkt",
    "snapshot_keep": "eigen snapshots daarna opruimen",
    "log_keep": "logs daarna opruimen",
    "timeout": "maximale tijd per guest",
    "stall": "zo lang stil = hangt, volgende mag beginnen",
    "lock_wait": "wachten op een guest waarvan een backup loopt",
    "retries": "geen antwoord: zo vaak opnieuw, 0 = niet",
    "autoremove": "ongebruikte pakketten opruimen",
    "reboot": "never, of if-needed (hosts nooit)",
    "start_stopped": "uitgezette guests ook bijwerken",
    "check_stopped": "een controle zet uitgezette guests even aan",
    "auto_rollback": "bij problemen terug naar de nieuwe snapshot",
    "extras": "docker, snap, flatpak en/of apps",
    "fix_packages": "kapotte apt, dpkg of apk repareren",
    "fix_conflicts": "conflict tussen pakketten oplossen",
    "fix_windows": "kapotte Windows Update repareren",
    "make_room": "ruimte maken op een volle schijf",
    "fix_enterprise": "enterprise-repo zonder abonnement omzetten",
    "fix_keys": "verlopen sleutels van repo's vernieuwen",
    "fix_dead_repos": "repo's die niet meer bestaan uitzetten",
    "security_only": "alleen beveiligingsupdates",
    "restart_services": "diensten op een oude versie herstarten",
    "fstrim": "vrije ruimte teruggeven aan de opslag",
    "docker_prune": "oude Docker-images opruimen",
    "remove_leftovers": "oude bibliotheken weghalen die niets gebruikt",
    "follow_up": "nieuw, aangezet, teruggezet: zelf controleren",
    "catch_up": "gemiste machines inhalen binnen het venster",
    "hold_restored": "na terugzetten wacht de planning op jou",
    "test_days": "de rest wacht zoveel dagen op tag canary",
    "remove": "deze software overal verwijderen",
    "hold": "deze software nooit vanzelf bijwerken",
    "ensure": "deze software moet overal staan",
    "ensure_install": "en installeren als die ontbreekt",
    "firewalls": "pfSense en OPNsense bijwerken en herstarten",
    "before": "opdracht voor een update (Linux)",
    "after": "opdracht na een update (Linux)",
    "windows_source": "microsoft, of wsus als je die gebruikt",
    "windows_accept_eula": "Windows-updates met extra licentie accepteren",
    "notify": "mail:adres,adres of ntfy:URL of webhook:URL",
    "notify_when": "run, problems (ook na check), of all",
    "mail": "versturen, zie: help mail",
    "pause": "rust: planning doet dan alleen controles",
    "external": "machines buiten Proxmox, via SSH",
    "external_backup": "hoe oud jouw backup daarvan mag zijn, of off",
    "ssh": "SSH-adres voor Linux-VM's zonder guest agent",
    "wait_users": "niet herstarten zolang er iemand werkt",
    "wait_users_max": "zo lang wachten, dan een volgende keer",
    "proxmox_roles": "rechten van mensen uit Proxmox overnemen",
    "look_for_new": "elke dag kijken naar een nieuwe versie",
    "round": "de maandelijkse patchronde",
    "checkmk": "namen en grenzen voor Checkmk",
    "machines": "afwijkingen per machine",
}

DEFAULTS = {
    "language": "en",             # en | nl, for everything Nightshift says
    "snapshot": False,            # without snapshot or tag: no safety net
    "backup_first": False,        # takes longer than a snapshot, but is stored elsewhere
    "backup_max_age": "24h",      # only counts when a snapshot is not possible
    "no_safety_net": "backup",    # backup | skip | continue
    "backup_storage": "",         # empty = the storage with the most free space
    "parallel": 2,                # guests to update at once, per node
    "parallel_check": 8,          # guests to check at once (at most 10 sessions per SSH connection)
    "max_failures": 3,            # or 5% of the machines, if that is more
    "max_removals": 10,           # if apt wants to remove more than this, do not
    "snapshot_keep": "7d",
    "log_keep": "90d",
    "timeout": "3h",              # per guest
    "stall": "20m",               # no progress: release the slot; give up after 2x as long (Windows double)
    "lock_wait": "15m",           # wait for a running backup of the guest
    "retries": 3,                 # no answer: try again after 10, 20 and 30 seconds
    "autoremove": True,
    "reboot": "never",            # never | if-needed (hosts never)
    "start_stopped": False,
    "check_stopped": False,       # a check then switches them on for a moment, a few at a time
    "auto_rollback": False,
    "extras": [],                 # "docker", "snap" and/or "flatpak"
    "fix_packages": True,         # these seven off = report only
    "fix_conflicts": True,
    "fix_windows": True,
    "make_room": True,
    "fix_enterprise": True,
    "fix_keys": True,
    "fix_dead_repos": True,
    "security_only": False,
    "restart_services": False,
    "fstrim": False,
    "docker_prune": False,
    "remove_leftovers": False,
    "follow_up": True,            # three steps the background service takes by itself, see follow.py
    "catch_up": True,
    "hold_restored": True,
    "test_days": 2,               # also for the patch round; 0 = the rest follows right after the test group
    "remove": [],                 # names from 'nightshift software'
    "hold": [],
    "ensure": [],
    "ensure_install": False,
    "firewalls": False,           # pfSense and OPNsense: always looked at, only updated with this, behind a snapshot or backup, and they restart
    "before": "",
    "after": "",
    "windows_source": "microsoft",  # microsoft | wsus = as configured in Windows
    "windows_accept_eula": False, # accept updates with extra licence terms
    "notify": "",                 # mail:address, ntfy:https://... or webhook:https://...
    "notify_when": "run",         # run | problems | all
    "mail": {},                   # how mail goes out, see MAIL
    "pause": "",                  # 2026-12-24..2027-01-02: the schedule then only checks
    "external": {},               # machines that are not in Proxmox: web1 = "root@10.0.0.9", with a port and tags if you like
    "external_backup": "7d",      # only updated when you confirmed a backup no older than this, see external.py; "off" = without asking
    "ssh": {},                    # VMs without a guest agent: "120" = "root@10.0.0.5"
    "proxmox_roles": True,        # rights from Proxmox also apply in the web interface
    "look_for_new": True,         # once a day, at GitHub; placing it is up to you
    "wait_users": True,           # do not restart while someone is working
    "wait_users_max": "2h",       # after that the restart is left for another time
    "round": {},                  # patch round, see ROUND
    "checkmk": {},                # see CMK
    "machines": {},               # "120" = {"fix_packages": False, ...}, see OWN
}


# Skipped although someone may expect it to happen: belongs in the message, or it stays that way for months
STUCK = re.compile(r"geen vangnet|geen backup bevestigd|het beperkte account|niet bereikbaar via SSH|geen verse backup|guest agent (reageert|staat)|(Windows )?moet eerst herstarten|node .*is offline|vergrendeld door|"
                   r"cluster heeft geen quorum|de guest agent in deze VM|status is|wacht op de testgroep: |teruggezet op ")


def stuck(j):
    return j["result"] == "skipped" and bool(STUCK.match(j["msg"]))


class Skip(Exception):
    again = False       # True: no answer, try again later


class Fail(Exception):
    again = False


def no_answer(e, r=None):
    """The machine did not answer. An error that does not pass by itself does not count."""
    e.again = not (r and re.search(r"No space left|Read-only file system|Permission denied", r.err + r.out))
    return e


class Usage(Exception):
    pass


class BadConfig(Usage):
    """The settings are not right. The text may hold an address or a password, so not everybody gets to see it."""


class Busy(Usage):
    """A run is already active; a schedule waits for it."""


@@LANG@@
# ------------------------------------------------------------------ helpers
def duration(text):
    m = re.fullmatch(r"\s*(\d+)\s*([smhdw]?)\s*", str(text))
    if not m:
        raise Usage(f"ongeldige tijdsduur '{text}', gebruik bijvoorbeeld 30m, 24h of 7d")
    return int(m[1]) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[m[2]]


def when(ts):
    t = time.localtime(ts)
    same = time.strftime("%Y%m%d", t) == time.strftime("%Y%m%d")
    return time.strftime("%H:%M" if same else "%d-%m %H:%M", t)


def clock(sec):
    sec = int(max(0, sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def write_atomic(path, text):
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident() % 100000}.tmp")       # two at the same time each have their own
    try:
        tmp.write_text(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def config_files():
    out = []
    for base in (ETC_PVE, ETC):
        new, old = base / "nightshift.toml", base / "pve-update.toml"
        out.append(old if old.exists() and not new.exists() else new)
    return out


def toml(text):
    """Reads TOML; on Python before 3.11 (Proxmox VE 7) with a small reader of our own for what occurs here."""
    try:
        import tomllib
        return tomllib.loads(text)
    except ImportError:
        pass
    out = here = {}
    part = r'"(?:[^"\\]|\\.)*"|\'[^\']*\''
    path = rf"(?:[\w-]+|{part})(?:\s*\.\s*(?:[\w-]+|{part}))*"
    text = re.sub(rf"({part})|#[^\n]*", lambda m: m[1] or "", text)       # strip comments, not inside text
    text = re.sub(rf"({part})|=\s*\[(?:{part}|[^\]\"'])*\]", lambda m: m[1] or m[0].replace("\n", " "), text)     # list over several lines

    def value(v):
        if v[:3] in ("'''", '"""'):
            raise ValueError(v)
        if v[:1] == "'" and v[-1:] == "'":
            return v[1:-1]
        if v[:1] == "[":
            return [value(x) for x in re.findall(rf"{part}|[^\s,\[\]]+", v)]
        if not re.fullmatch(rf"{part}|-?\d+|true|false", v):
            raise ValueError(v)
        return json.loads(v)

    def down(d, names):
        for k in names:
            d = d.setdefault(k, {})
        return d

    def keys(text):
        return [value(k) if k[0] in "\"'" else k for k in re.findall(rf"{part}|[\w-]+", text)]
    for nr, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        m = re.fullmatch(rf"\[\s*({path})\s*\]", line)
        if m:
            here = down(out, keys(m[1]))
        elif line:
            m = re.fullmatch(rf"({path})\s*=\s*(.+)", line)
            try:
                *up, last = keys(m[1])
                down(here, up)[last] = value(m[2].strip())
            except (ValueError, TypeError, AttributeError):
                raise ValueError(f"regel {nr} klopt niet: {line[:60]}") from None
    return out


def one_test_days(data):
    """Up to 5.30 the patch round had its own number of days for the test group; now one value serves everything."""
    if isinstance(data.get("round"), dict) and "test_days" in data["round"]:
        data = {**data, "round": dict(data["round"])}
        data.setdefault("test_days", data["round"].pop("test_days"))
    return data


def new_run():
    """Name of a run. If one with that name already ended in this second, take the next second."""
    while (LOGDIR / (run := time.strftime("%Y%m%d-%H%M%S"))).exists():
        time.sleep(0.1)
    return run


def load_config(instead=None):
    """instead: {file: text}, to check a change before it is saved."""
    try:
        return read_config(instead)
    except BadConfig:
        raise
    except Usage as e:
        raise BadConfig(str(e)) from None


def read_config(instead):
    cfg = dict(DEFAULTS)
    for path in config_files():
        try:
            raw = instead[path].encode() if instead and path in instead else path.read_bytes()
        except OSError:
            continue
        try:
            data = one_test_days(toml(raw.decode()))
        except ValueError as e:
            raise Usage(f"{path}: {e}")
        for k, v in data.items():
            if k not in DEFAULTS:
                raise Usage(f"{path}: onbekende instelling '{k}'")
            if type(v) is not type(DEFAULTS[k]):
                raise Usage(f"{path}: '{k}' heeft het verkeerde type")
            if k in ("machines", "ssh", "external"):        # per machine: the node adds to the cluster
                v = {**cfg[k], **{m: {**cfg[k].get(m, {}), **x} if isinstance(x, dict) and isinstance(cfg[k].get(m, {}), dict) else x for m, x in v.items()}}
            cfg[k] = v
    check_config(cfg)
    return cfg


def own_addresses():
    """Names and addresses of the Proxmox hosts themselves: never treat those as a guest."""
    out = {"localhost", socket.gethostname().lower(), "0.0.0.0"}
    try:
        for name, d in (json.loads((ETC_PVE / ".members").read_text()).get("nodelist") or {}).items():
            out |= {name.lower(), str(d.get("ip", "")).lower()}
    except (OSError, ValueError, AttributeError):
        pass
    return out | {f"{x}.local" for x in out}


def outside(text):
    """(user@address, address, port, tags) of a machine that is not in Proxmox, or None if it is not right. Never something ssh could read as an option."""
    m = re.fullmatch(r"((?:[A-Za-z0-9_][\w.-]*@)?)(\[[0-9A-Fa-f:]+\]|[A-Za-z0-9][\w.-]*)(?::(\d{1,5}))?((?: +[a-z0-9_][a-z0-9_.+-]*)*)", text, re.A) if isinstance(text, str) else None
    return (m[1] + m[2].strip("[]"), m[2].strip("[]"), m[3] or "", m[4].split()) if m and (not m[3] or 0 < int(m[3]) < 65536) else None


def check_config(cfg):
    for k in ("backup_max_age", "snapshot_keep", "log_keep", "timeout", "stall", "lock_wait", "wait_users_max"):
        duration(cfg[k])
    for k, least, text in (("stall", 60, "1m"), ("timeout", 300, "5m")):
        if POLL >= 1 and duration(cfg[k]) < least:
            raise Usage(f"{k} moet minstens {text} zijn")
    if cfg["no_safety_net"] not in ("backup", "skip", "continue"):
        raise Usage("no_safety_net moet backup, skip of continue zijn")
    if cfg["reboot"] not in ("never", "if-needed"):
        raise Usage("reboot moet never of if-needed zijn")
    if cfg["language"] not in LANGS:
        raise Usage("language moet en of nl zijn")
    if cfg["windows_source"] not in ("microsoft", "wsus"):
        raise Usage("windows_source moet microsoft of wsus zijn")
    if cfg["notify_when"] not in ("run", "problems", "all"):
        raise Usage("notify_when moet run, problems of all zijn")
    for where, c in [("", cfg), *((f"[machines.{k}]: ", v) for k, v in cfg["machines"].items())]:
        if where and (not isinstance(c, dict) or not (where[10:-3].isdigit() or where[10:-3].startswith("ext:"))):
            raise Usage(f"{where[:-2]} klopt niet, gebruik het nummer van een machine")
        for k, v in c.items():
            if where and (k not in OWN or type(v) is not type(DEFAULTS[k])):
                raise Usage(f"{where}'{k}' {'heeft het verkeerde type' if k in OWN else 'kan niet per machine'}")
        if c.get("external_backup", "off") != "off":
            duration(c["external_backup"])
        wrong = [str(x) for x in c.get("extras", []) if x not in (*EXTRAS, APPS)]
        if wrong:
            raise Usage(f"{where}onbekende extra '{wrong[0]}', kies uit: {', '.join((*EXTRAS, APPS))} of all")
        for k in SOFT_LISTS:
            check_names(k, c.get(k, []), where)
        both = {*c.get("remove", [])} & {*c.get("ensure", [])}
        if both:
            raise Usage(f"{where}{min(both)} kan niet tegelijk weg moeten en overal moeten staan")
        for k in ("before", "after"):
            if len(c.get(k, "")) > 4000 or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", c.get(k, "")):
                raise Usage(f"{where}{k} is te lang of bevat een vreemd teken")
    round_check(cfg["round"])
    if not 0 <= cfg["test_days"] <= 60:
        raise Usage("test_days moet tussen 0 en 60 liggen")
    if not 0 <= cfg["retries"] <= 10:
        raise Usage("retries moet tussen 0 en 10 liggen")
    for k in ("parallel", "parallel_check", "max_failures"):
        if cfg[k] < 1:
            raise Usage(f"{k} moet minstens 1 zijn")
    if cfg["max_removals"] < 0:
        raise Usage("max_removals kan niet onder 0")
    if cfg["pause"]:
        a, _, b = cfg["pause"].partition("..")
        try:
            good = time.strptime(a, "%Y-%m-%d") <= time.strptime(b, "%Y-%m-%d") and len(cfg["pause"]) == 22
        except ValueError:
            good = False
        if not good:
            raise Usage("pause moet twee datums zijn, bijvoorbeeld 2026-12-24..2027-01-02")
    if not re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)?", cfg["backup_storage"]):
        raise Usage("backup_storage is geen geldige naam van een storage")
    for vm, dest in cfg["ssh"].items():     # must never be read as an ssh option
        if not isinstance(dest, str) or not re.fullmatch(r"([A-Za-z0-9_][\w.-]*@)?[A-Za-z0-9\[][\w.:\]-]*", dest) or not vm.isdigit():
            raise Usage(f"[ssh]: gebruik \"nummer\" = \"gebruiker@adres\", dit klopt niet: {vm} = {dest}")
        host = dest.rpartition("@")[2].strip("[]").lower()
        if host in own_addresses() or host.startswith(("127.", "::ffff:")) or re.fullmatch(r"\d+|[0:]+1?|0x[0-9a-f.x]+", host):
            raise Usage(f"[ssh]: {dest} is een Proxmox-host, geen guest")
    for name, dest in cfg["external"].items():
        if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,62}", name) or name.isdigit() or not outside(dest):
            raise Usage(f"[external]: gebruik naam = \"gebruiker@adres\", dit klopt niet: {name} = {dest}")
        host = outside(dest)[1].lower()
        if host in own_addresses() or host.startswith(("127.", "::ffff:")) or re.fullmatch(r"\d+|[0:]+1?|0x[0-9a-f.x]+", host):
            raise Usage(f"[external]: {name} is een Proxmox-host, die staat er al bij")
    if re.search(r"[\x00-\x1f\x7f]", cfg["notify"]):
        raise Usage("notify bevat een vreemd teken")
    cmk_check(cfg["checkmk"])
    if cfg["notify"] and not re.match(r"(mail:.+|(ntfy|webhook):https?://.+)$", cfg["notify"]):
        raise Usage("notify moet beginnen met mail:, ntfy:https:// of webhook:https://")
    if not cfg["notify"].startswith("mail:") and re.search(r"\s", cfg["notify"]):
        raise Usage("notify: in een adres mag geen spatie staan")
    if cfg["notify"].startswith("mail:") and (bad := [x for x in addresses(cfg["notify"][5:]) if not ADDRESS.fullmatch(x) and not re.fullmatch(r"\w[\w.-]*", x)] or not addresses(cfg["notify"][5:]) and [""]):
        raise Usage(f"notify: '{bad[0]}' is geen mailadres")
    mail_check(cfg["mail"])


# ------------------------------------------------------------------ software
SOFT_NAME = re.compile(r"[a-z0-9][a-z0-9+._-]{0,79}\*?")


def check_names(what, names, where=""):
    for x in names:
        if not isinstance(x, str) or not SOFT_NAME.fullmatch(x) or len(x.rstrip("*")) < 2:
            raise Usage(f"{where}{what}: '{x}' is geen naam van software, zie: nightshift software")
        if what == "remove" and protected(x):
            raise Usage(f"{where}{x} is beschermd en kan niet worden verwijderd")
        if what == "ensure" and x.endswith("*"):
            raise Usage(f"{where}ensure: '{x}' kan niet, noem het hele pakket")


def protected(name):
    """The same list the agent itself guards."""
    return bool(re.search(re.search(r"^STAY='(.*)'$", AGENT_SH, re.M)[1], name))


def soft_id(name, win=False):
    """One name for the same program: 'Zabbix Agent (64-bit)' and zabbix-agent are equal."""
    s = name.lower().strip()
    if win:
        s = re.sub(r"\([^)]*\)", " ", s)
        s = re.sub(r"\b(v(ersion|ersie)?\s*)?\d+(\.\d+)+\S*|\b(x64|x86|amd64|win64|(32|64)[- ]?bit)\b", " ", s)
        s = re.sub(r"[^a-z0-9+.]+", "-", s).strip("-.")[:80].rstrip("-.")
    else:
        s = s.partition(":")[0]
    return s


def soft_match(name, wanted):
    return any(name.startswith(w[:-1]) if w.endswith("*") else name == w for w in wanted)


def soft_away(name, wanted):
    """For removal: 'zabbix' is zabbix-agent too, but never another part such as the server."""
    return soft_match(name, wanted) or re.sub(r"-(agent\d?|minion)$", "", name) in wanted


def soft_seen():
    """{number: {"t": time, "win": bool, "p": [[id, name, chosen by hand]]}} from the latest checks."""
    try:
        d = json.loads((LOGDIR / "software.json").read_text())
        return {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("p"), list)}
    except (OSError, ValueError, AttributeError):
        return {}


def soft_table(inv, names=None):
    """{id: {"own": chosen by hand, "on": [numbers], "as": names in Windows}}"""
    out = {}
    for key, m in inv.items():
        if names is not None and key not in names:
            continue
        for sid, name, own in m["p"]:
            x = out.setdefault(sid, {"own": False, "on": [], "as": set()})
            x["own"] |= bool(own)
            if key not in x["on"]:
                x["on"].append(key)
            if m.get("win"):
                x["as"].add(name)
    return out


# End of regular security updates. Windows: build number, with a date per edition.
EOL = {"wheezy": "2018-05-31", "jessie": "2020-06-30", "stretch": "2022-06-30", "buster": "2024-06-30",
       "bullseye": "2026-08-31", "bookworm": "2028-06-30", "trusty": "2019-04-30", "xenial": "2021-04-30",
       "bionic": "2023-05-31", "focal": "2025-05-31", "jammy": "2027-05-31", "noble": "2029-05-31",
       "resolute": "2031-04-30", "oracular": "2025-07-31", "plucky": "2026-01-31", "questing": "2026-07-31",
       **dict.fromkeys(("eoan", "groovy", "hirsute", "impish", "kinetic", "lunar", "mantic"), "2024-07-31")}
EOL_WIN = {"server": {"9200": "2023-10-10", "9600": "2023-10-10", "14393": "2027-01-12", "17763": "2029-01-09",
                      "20348": "2031-10-14", "26100": "2034-11-14"},
           "client": {"22000": "2023-10-10", "22621": "2024-10-08", "22631": "2025-11-11", "26100": "2026-10-13",
                      "26200": "2027-10-12"},
           "enterprise": {"22000": "2024-10-08", "22621": "2025-10-14", "22631": "2026-11-10", "26100": "2027-10-12",
                          "26200": "2028-10-10"},
           "ltsc": {"14393": "2026-10-13", "17763": "2029-01-09", "19044": "2027-01-12"}}
EOL_HOST = {"stretch": "2020-07-31", "buster": "2022-07-31", "bullseye": "2024-07-31", "bookworm": "2026-08-31"}
MONTHS = ("januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
          "november", "december")


DEBIAN_NEXT = {"bullseye": 12, "bookworm": 13}      # what 'nightshift upgrade' can do, and where it leads


def end_of_life(d, host=False, now=None):
    """Message when this system no longer gets security updates, or will stop getting them within half a year."""
    ver, kind = d.get("ver", ""), d.get("kind", "")
    alpine = re.match(r"3\.(\d+)\.\d+$", ver) if d.get("family") == "alpine" else None
    if re.fullmatch(r"20\d\d-\d\d-\d\d", d.get("end", "")):       # Fedora, Rocky and AlmaLinux say it themselves
        end = d["end"]
    elif kind:
        end = EOL_WIN.get(kind, {}).get(ver)
        if not end and kind in ("client", "enterprise") and ver.isdigit() and int(ver) <= 19045:
            end = "2025-10-14"
    elif alpine:    # 3.22 runs until May 2027 and a new one follows every half year
        n = 2027 * 12 + 4 + (int(alpine[1]) - 22) * 6
        end = f"{n // 12}-{n % 12 + 1:02d}-01"
    else:
        end = (EOL_HOST if host else EOL).get(ver)
    if not end:
        return None
    t = time.strptime(end, "%Y-%m-%d")
    name = re.sub(r"^Microsoft |GNU/Linux ", "", d.get("pretty", "") or ver)[:60]
    if host:
        name = "Proxmox op Debian " + ver
    month, left = f"{MONTHS[t.tm_mon - 1]} {t.tm_year}", time.mktime(t) - (now or time.time())
    if left < 0:
        return f"deze versie ({name}) krijgt geen gewone beveiligingsupdates meer sinds {month}: plan een upgrade"
    return f"deze versie ({name}) krijgt nog updates tot {month}: plan een upgrade" if left < 180 * 86400 else None


def join_names(names):
    names = list(names)
    return " en ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


# ------------------------------------------------------------------ cluster
def printable(text):
    """Text from a guest: no control characters, those could take over root's screen."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)


class Result:
    def __init__(self, rc, out="", err=""):
        self.rc, self.out, self.err = rc, out, err

    @property
    def error(self):
        lines = [x for x in (self.err.strip() or self.out.strip()).splitlines() if x.strip()]
        return printable(lines[-1])[:300] if lines else f"foutcode {self.rc}"


class Node:
    def __init__(self, name, ip=None, local=False, online=True):
        self.name, self.ip, self.local, self.online = name, ip, local, online

    def argv(self, argv):
        if self.local:
            return list(argv)
        opts = ["-e", "none", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4",
                "-o", "ControlMaster=auto", "-o", "ControlPersist=60",
                "-o", f"ControlPath={RUNDIR}/ssh-%C", "-o", f"HostKeyAlias={self.name}"]
        known = ETC_PVE / "nodes" / self.name / "ssh_known_hosts"
        if known.exists():
            opts += ["-o", f"UserKnownHostsFile={known}", "-o", "GlobalKnownHostsFile=none"]
        remote = shlex.join(["env", "LC_ALL=C", f"PATH={STDPATH}", *argv])
        return ["ssh", *opts, f"root@{self.ip or self.name}", remote]

    def run(self, argv, data=None, timeout=60, on_line=None):
        if on_line:     # merge stderr on the far side already
            argv = ["sh", "-c", 'exec "$@" 2>&1', "sh", *argv]
        argv = self.argv(argv)
        env = dict(os.environ, LC_ALL="C")
        env["PATH"] = env.get("PATH", "") + ":" + STDPATH
        # stderr to a file: older SSH versions keep a pipe open for as long as the connection lives
        try:
            with tempfile.TemporaryFile("w+", errors="replace") as err:
                if on_line:
                    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=err, env=env, text=True, errors="replace")
                    killer = threading.Timer(timeout, p.kill)
                    killer.start()
                    out = []
                    for line in p.stdout:
                        out.append(line)
                        on_line(line.rstrip())
                    rc = p.wait()
                    killer.cancel()
                    out, limit = "".join(out[-50:]), 2000
                else:
                    kw = {"input": data} if data is not None else {"stdin": subprocess.DEVNULL}
                    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=err, timeout=timeout, env=env,
                                       text=True, errors="replace", **kw)
                    rc, out, limit = p.returncode, p.stdout, 100000
                err.seek(0)
                return Result(rc, out, err.read(limit))
        except subprocess.TimeoutExpired:
            return Result(124, "", f"geen antwoord binnen {timeout} seconden")
        except OSError as e:
            return Result(127, "", str(e))

    def api(self, path, *args, timeout=120):
        r = self.run(["pvesh", "get", path, *args, "--output-format", "json"], timeout=timeout)
        if r.rc != 0:
            raise Fail(f"{path}: {r.error}")
        try:
            return json.loads(r.out)
        except ValueError:
            raise Fail(f"{path}: onleesbaar antwoord van pvesh")


def iso_choice(g, name, build):
    """Windows ISOs in the storage that may belong to this Windows, best first. The name is only a
    hint: the agent checks inside Windows whether the version really matches."""
    m = re.search(r"Windows (?:Server )?(20\d\d|1[01]|8(?:\.1)?)(?:.*?\b(R2)\b)?", name)
    year, r2 = (m[1], bool(m[2])) if m else ("", False)
    server, rank = "Server" in name, []
    for s in g.node.api(f"/nodes/{g.node.name}/storage", "--enabled", "1", "--content", "iso"):
        if not s.get("active") or "iso" not in s.get("content", "iso"):
            continue
        try:
            rows = g.node.api(f"/nodes/{g.node.name}/storage/{s['storage']}/content", "--content", "iso", timeout=300)
        except Fail:
            continue
        for x in rows:
            vol = x.get("volid", "")
            low = vol.rsplit("/", 1)[-1].lower()
            if not low.endswith(".iso") or "virtio" in low or not re.search(r"win|server|srv|sw_dvd|x64fre|\d{5}\.", low):
                continue
            years = re.findall(r"(?<!\d)20(?:08|12|16|19|22|25)(?!\d)", low)
            if build and re.search(rf"(?<!\d){build}(?!\d)", low):
                score = 0
            elif server and year in years:
                score = 1 if r2 == bool(re.search(r"r2(?![0-9])", low)) else 3
            elif not server and year and re.search(rf"win\w*[ ._-]*{re.escape(year)}(?!\d)", low):
                score = 1
            elif not years and server == bool(re.search(r"server|srv", low)):
                score = 2
            else:
                continue
            rank.append((score, vol))
    return [v for _, v in sorted(set(rank))][:4]


AGENT_LINUX = "apt install -y qemu-guest-agent && systemctl start qemu-guest-agent"
AGENT_WINDOWS = "guest-agent\\qemu-ga-x86_64.msi"
AGENT_INSTALL = """set -e
if command -v apk >/dev/null; then apk add qemu-guest-agent; rc-update add qemu-guest-agent default; rc-service qemu-guest-agent start || true
elif command -v apt-get >/dev/null; then export DEBIAN_FRONTEND=noninteractive
  apt-get install -y -o DPkg::Lock::Timeout=120 qemu-guest-agent || { apt-get update; apt-get install -y -o DPkg::Lock::Timeout=120 qemu-guest-agent; }
elif command -v dnf >/dev/null; then dnf install -y qemu-guest-agent
elif command -v zypper >/dev/null; then zypper -n install qemu-guest-agent
elif command -v pacman >/dev/null; then pacman -S --noconfirm --needed qemu-guest-agent
else echo "geen bekend pakketbeheer" >&2; exit 1; fi
if command -v systemctl >/dev/null; then systemctl enable qemu-guest-agent || true; systemctl start --no-block qemu-guest-agent || true; fi
"""


def virtio_iso(node):
    """The newest virtio-win ISO in the storage of this node."""
    found = []
    for s in node.api(f"/nodes/{node.name}/storage", "--enabled", "1", "--content", "iso"):
        if s.get("active") and "iso" in s.get("content", "iso"):
            try:
                found += [x["volid"] for x in node.api(f"/nodes/{node.name}/storage/{s['storage']}/content", "--content", "iso", timeout=100)
                          if re.search(r"/virtio-win[^/]*\.iso$", x.get("volid", ""), re.I)]
            except Fail:
                continue
    return max(found, key=lambda v: [int(n) for n in re.findall(r"\d+", v.rsplit("/", 1)[-1])], default=None)


def cd_slot(g):
    """A CD drive of this VM, preferably an empty one: (name, what is in it)."""
    slots = [(k, v) for k, v in g.conf.items() if re.fullmatch(r"(ide|sata|scsi)\d+", k) and "media=cdrom" in v and "cloudinit" not in v]
    return min(slots, key=lambda x: not x[1].startswith("none"), default=None)


def agent_plan(g):
    """What it takes to get the guest agent of a VM working, or None if it already works."""
    on, live = g.agent_on, g.status == "running"
    if on and live and g.node.run(["qm", "guest", "cmd", g.key, "ping"], timeout=15).rc == 0:
        return None
    d = {"zelf": True, "uit": live and not on, "iso": "", "cmd": "", "how": "", "set": not on}
    if not on:      # already set, but the VM has not been off since?
        m = re.search(r"(?m)^new agent: (.*)", g.node.run(["qm", "pending", g.key], timeout=30).out)
        d["set"] = not (m and re.search(r"(^|,)(1|enabled=1)(,|$)", m[1]))
    if g.ssh and g.os != "windows":
        return {**d, "how": "ssh", "wat": "Wordt via SSH geïnstalleerd en aangezet"}
    if not on and not d["set"]:
        return {**d, "wat": "Staat al aan in Proxmox, maar werkt pas als de machine uit en weer aan is geweest"}
    if g.os == "windows":
        d["zelf"], slot = False, cd_slot(g)
        iso = virtio_iso(g.node) if slot else None
        if iso:
            return {**d, "iso": iso, "how": "iso", "cmd": AGENT_WINDOWS,
                    "wat": "Nightshift legt de virtio-cd in het cd-station. Open daarna in Windows op die cd dit bestand"}
        return {**d, "set": False, "uit": False, "wat": "Geen virtio-win-ISO gevonden in de opslag, zet die eerst bij de ISO-bestanden in Proxmox" if slot
                else "Deze VM heeft geen cd-station voor de virtio-win-ISO, voeg er een toe"}
    if on:
        return {**d, "zelf": False, "cmd": AGENT_LINUX, "wat": "Staat aan in Proxmox, maar het programma ontbreekt of staat stil. Geef dit in de machine"}
    return {**d, "cmd": AGENT_LINUX, "wat": "De optie in Proxmox gaat aan. Zit het programma nog niet in de machine, geef dan daar eerst dit"}


def lent_cds():
    try:
        return {k: v for k, v in json.loads((LOGDIR / "virtio-cd.json").read_text()).items() if isinstance(v, list) and len(v) == 3}
    except (OSError, ValueError, AttributeError):
        return {}


def noted(name):
    """A small file in which something is remembered between runs."""
    try:
        d = json.loads((LOGDIR / name).read_text())
        return {k: v for k, v in d.items() if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


ORIGIN = "backup-van.json"      # {backup: the lines of its configuration that tell whose it is}


def app_notes():
    """{number: {app: {"v": version, "t": time, "why": what went wrong}}}"""
    return noted("apps.json")


def lent_power():
    """{number: {"memory": what it was, "cores": what it was}}: containers that have more for as long as an app is built."""
    return noted("geleend.json")


def parse_conf(text):
    """Guest config: (current settings, snapshot names)."""
    conf, snaps, main = {}, [], True
    for line in text.splitlines():
        line = line.strip()
        m = re.fullmatch(r"\[(.+)\]", line)
        if m:
            main = False
            if not m[1].startswith(("PENDING", "special:")):
                snaps.append(m[1])
        elif main and ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            conf[k.strip()] = v.strip()
    return conf, snaps


def snap_times(text):
    """{snapshot: when}, including snapshots someone made by hand; not half-finished or temporary ones (from vzdump)."""
    out, name, half = {}, None, set()
    for line in text.splitlines():
        line = line.strip()
        if m := re.fullmatch(r"\[(.+)\]", line):
            name = None if m[1].startswith(("PENDING", "special:")) or m[1] == "vzdump" else m[1]
        elif name and (m := re.fullmatch(r"snaptime:\s*(\d{1,12})", line)):
            out[name] = int(m[1])
        elif name and line.startswith("snapstate:"):
            half.add(name)
    return {k: t for k, t in out.items() if k not in half}


class Target:
    """Something the agent can run on: a guest or a host."""
    node = None
    ha = None           # HomeAssistant, if that runs on it
    win = False         # True as soon as it is certain that Windows runs on it
    win_file = ""
    fw = False          # pfSense or OPNsense: never without a safety net
    door = None         # which version of the restricted account we came in through, see external.py

    def agent(self, *args, timeout=None):
        if self.ha:         # no agent runs there
            return self.ha.health() if args[0] == "health" else self.exec(["cat", "/proc/sys/kernel/random/boot_id"], timeout=timeout or 60)
        if self.win:
            argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", self.win_file, *args]
            return self.exec(argv, timeout=timeout or 120)
        return self.exec(["sh", AGENT, *args], timeout=timeout or 60)

    def restart(self):
        return self.exec(["sh", "-c", "(sleep 2; systemctl reboot || { [ \"$(uname)\" = FreeBSD ] && shutdown -r now; } || reboot) >/dev/null 2>&1 </dev/null &"])

    def install_agent(self):
        if not self.win:
            r = self.exec(["sh", "-c", f"mkdir -p /var/lib/pve-update && cat > {AGENT}.new && mv -f {AGENT}.new {AGENT}"], agent_source())
            if r.rc != 0:
                self.exec_blocked(r)
                raise no_answer(Fail(f"kan geen commando's uitvoeren: {r.error}"), r)
            return
        text = AGENT_PS1.strip("\n")
        code = base64.b64encode(WIN_UPLOAD.encode("utf-16-le")).decode()
        r = self.exec(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                       "-EncodedCommand", code], text + "\n", timeout=120)
        d, _ = Worker.parse(r.out)
        if r.rc != 0 or "path" not in d:
            self.exec_blocked(r)
            raise no_answer(Fail(f"kan geen PowerShell uitvoeren: {r.error}"), r)
        if d.get("size") != str(len(text)):
            raise Fail(f"agent kwam onvolledig aan in Windows ({d.get('size')} van {len(text)} tekens)")
        self.win_file = d["path"]

    @staticmethod
    def exec_blocked(r):
        """The administrator or distribution turned this off in the VM: report it, do not work around it."""
        if re.search(r"guest-exec\S* has been disabled", r.err + r.out):
            raise Skip("de guest agent in deze VM staat geen commando's toe (guest-exec is uitgezet); "
                       "sta het daar toe, of zet voor een Linux-VM een adres onder [ssh] in de instellingen")

    def exec(self, argv, data=None, timeout=60):
        raise NotImplementedError


class Host(Target):
    kind, os, tags, template, status = "host", "linux", [], False, "running"

    def __init__(self, node):
        self.node, self.name, self.id, self.key = node, node.name, None, f"host:{node.name}"

    def exec(self, argv, data=None, timeout=60):
        return self.node.run(argv, data, timeout)


class Guest(Target):
    def __init__(self, cluster, row):
        self.cluster = cluster
        self.id = int(row["vmid"])
        self.key = str(self.id)
        self.kind = "lxc" if row["type"] == "lxc" else "vm"
        self.tool = "pct" if self.kind == "lxc" else "qm"
        self.status = row.get("status", "unknown")
        self.template = bool(row.get("template"))
        self.used = int(row.get("disk") or 0) if self.kind == "lxc" else int(row.get("maxdisk") or 0)
        self.node = cluster.nodes.get(row["node"]) or Node(row["node"], online=False)
        self.reload()
        # If pvestatd hangs on that node the name is missing; without a name the rule for twins does not work
        self.name = row.get("name") or self.conf.get("hostname") or self.conf.get("name") or str(self.id)
        self.os = real_os(self.kind, self.key, self.conf.get("ostype", ""), cluster.seen_os)

    @property
    def tags(self):
        return [t for t in re.split(r"[;, ]+", self.conf.get("tags", "").lower()) if t]

    def reload(self):
        """Reads the config again and follows a guest that has been migrated in the meantime."""
        sub = "lxc" if self.kind == "lxc" else "qemu-server"
        for node in [self.node, *self.cluster.nodes.values()]:
            try:
                text = (ETC_PVE / "nodes" / node.name / sub / f"{self.id}.conf").read_text(errors="replace")
            except OSError:
                continue
            self.node = node
            self.conf, self.snaps = parse_conf(text)
            return True
        self.conf, self.snaps = getattr(self, "conf", {}), getattr(self, "snaps", [])
        return False

    def refresh_status(self):
        r = self.node.run([self.tool, "status", self.key])
        m = re.search(r"status:\s*(\w+)", r.out)
        if not m:
            raise no_answer(Fail(f"status onbekend: {r.error}"), r)
        self.status = m[1]
        return self.status

    def volumes(self):
        """(name, storage, options) of every disk on Proxmox storage."""
        pat = r"rootfs|mp\d+" if self.kind == "lxc" else r"(scsi|virtio|sata|ide|efidisk|tpmstate)\d+"
        for k, v in self.conf.items():
            if not re.fullmatch(pat, k):
                continue
            first, *rest = v.split(",")
            opts = dict(x.split("=", 1) for x in rest if "=" in x)
            if first.startswith("/") or ":" not in first or opts.get("media") == "cdrom":
                continue
            yield k, first.split(":", 1)[0], opts

    def backup_size(self, old=()):
        """Roughly how much room a backup needs: going by the previous one, or else by all disks that are part of it."""
        last = max(old, key=lambda b: b.get("ctime") or 0, default=None)
        if last and int(last.get("size") or 0) > 1:
            return int(last["size"]) * 1.3
        skip, total = self.not_in_backup(), 0
        for k, _, o in self.volumes():
            m = re.fullmatch(r"([\d.]+)([KMGT]?)", o.get("size", ""))
            if m and k not in skip:
                total += float(m[1]) * 1024 ** " KMGT".index(m[2] or " ")
        return self.used * 1.1 if self.kind == "lxc" and self.used else max(total, self.used * 1.1)

    def not_in_backup(self):
        if self.kind == "lxc":
            return [k for k, _, o in self.volumes() if k != "rootfs" and o.get("backup") != "1"]
        return [k for k, _, o in self.volumes() if o.get("backup") == "0"]

    @property
    def ssh(self):
        return self.cluster.cfg["ssh"].get(self.key) if self.kind == "vm" else None

    @property
    def agent_on(self):
        a = self.conf.get("agent", "0").split(",")
        return a[0] in ("1", "enabled=1") or "enabled=1" in a

    def exec(self, argv, data=None, timeout=60):
        if self.kind == "lxc":
            return self.node.run(["pct", "exec", self.key, "--", *argv], data, timeout)
        if self.ssh and not self.win:
            sudo = [] if self.ssh.startswith("root@") or "@" not in self.ssh else ["sudo", "-n"]
            return self.cluster.local.run(
                ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                 "-o", "StrictHostKeyChecking=accept-new", self.ssh.replace("[", "").replace("]", ""), shlex.join([*sudo, *argv])],
                data, timeout)
        extra = ["--pass-stdin", "1"] if data is not None else []
        r = self.node.run(["qm", "guest", "exec", self.key, "--timeout", str(int(timeout)),
                           *extra, "--", *argv], data, timeout + 20)
        if r.rc != 0:
            return r
        try:
            d = json.loads(r.out)
        except ValueError:
            return Result(1, "", "onleesbaar antwoord van de guest agent")
        if not d.get("exited"):
            return Result(124, "", "commando in de guest duurt te lang")
        return Result(int(d.get("exitcode", 1)), d.get("out-data", ""), d.get("err-data", ""))


class Outside(Guest):
    """A Linux machine that is not in Proxmox: only reachable over SSH, and without a safety net."""
    kind, tool, os, id, template, used, conf, snaps, status, agent_on = "ext", None, "linux", None, False, 0, {}, [], "running", False

    def __init__(self, cluster, name, text):
        self.cluster, self.name, self.key = cluster, name, f"ext:{name}"
        self.to, _, self.port, self.marks = outside(text)
        self.conf, self.snaps = {}, []
        self.node = Node("", local=True)        # a place of its own, so it takes no turn away from the machines of a node

    ssh = property(lambda self: self.to)
    tags = property(lambda self: self.marks)

    def reload(self):
        return True

    def exec(self, argv, data=None, timeout=60):
        sudo = [] if self.to.startswith("root@") or "@" not in self.to else ["sudo", "-n"]
        return self.node.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new",
                              *(["-p", self.port] if self.port else []), self.to, shlex.join([*sudo, *argv])], data, timeout)

    def install_agent(self):
        """The restricted account only takes a new agent that was signed; it checks that itself."""
        if not self.door:
            return super().install_agent()
        if version_key(self.door) >= version_key(VERSION):
            return None
        try:
            raw, sig = own_release()
            r = self.exec(["renew"], base64.b64encode(sig).decode() + "\n" + raw.decode(), timeout=600)
            m = re.search(rf"^nightshift-door=({VERSION_RE})$", r.out, re.M)
            if r.rc or not m:
                raise Fail(r.error)
            self.door = m[1]
        except Fail as e:
            raise Skip(f"het beperkte account heeft nog versie {self.door} en dat bijwerken lukt niet: {e}. Doe het met de hand: nightshift external setup {self.name}") from None

    def restart(self):
        return self.exec(["reboot"]) if self.door else super().restart()

    def refresh_status(self):
        r = self.exec(["true"], timeout=30)
        if r.rc == 0:
            m = re.search(rf"^nightshift-door=({VERSION_RE})$", r.out, re.M)
            self.door = m and m[1]
            return self.status
        if "Permission denied" in r.err + r.out:
            raise Skip("niet bereikbaar via SSH: de sleutel wordt niet geaccepteerd. Zet hem erop met ssh-copy-id, zie: nightshift help external")
        if "sudo" in r.err + r.out:
            raise Skip("niet bereikbaar via SSH: deze gebruiker mag geen sudo zonder wachtwoord")
        said = r.error          # who may only look does not get to see where it is
        for x in sorted({self.to, self.to.rpartition("@")[2].strip("[]")}, key=len, reverse=True):
            said = said.replace(x, self.name)
        raise no_answer(Skip(f"niet bereikbaar via SSH: {re.sub(r'[0-9]+([.][0-9]+){3}|([0-9a-f]*:){2,}[0-9a-f]+', self.name, said)}"), r)


class Cluster:
    def __init__(self, cfg):
        self.cfg = cfg
        self.nodes, self.quorate = {}, True
        self.read_members()
        self.local = next(n for n in self.nodes.values() if n.local)
        rows, self.seen_os = self.local.api("/cluster/resources", "--type", "vm"), recognised()
        self.guests = sorted((Guest(self, r) for r in rows if r.get("type") in ("lxc", "qemu")),
                             key=lambda g: g.id)
        self.guests += [Outside(self, n, x) for n, x in sorted(cfg["external"].items())]
        Lang.names = frozenset([*self.nodes, *(g.name for g in self.guests)])
        self.backups, self.storages, self.unread, self._idx = {}, {}, {}, threading.Lock()
        self.mute, self.taken = {}, {}         # nodes that did not answer, and room for backups being made right now
        self.origin = {}

    def read_members(self):
        try:
            data = json.loads((ETC_PVE / ".members").read_text())
        except (OSError, ValueError):
            data = {}
        me = data.get("nodename") or socket.gethostname().split(".")[0]
        lst = data.get("nodelist") or {me: {"online": 1}}
        self.quorate = bool(data.get("cluster", {}).get("quorate", 1))
        for name, d in sorted(lst.items()):
            n = self.nodes.setdefault(name, Node(name, d.get("ip"), local=name == me))
            n.online = bool(d.get("online")) or n.local
        return bool(data)

    # -- selection
    def match(self, word):
        w = word.lower()
        real = [g for g in self.guests if not g.template]
        if w == "all":
            return real
        w = "onbekend" if w == "unknown" else w
        if w in ("linux", "windows", "onbekend"):
            return [g for g in real if g.os == w]
        if w in ("lxc", "vm", "external"):
            return [g for g in real if g.kind == w.replace("external", "ext")]
        if w.startswith("ext:"):        # its own names, also when one of them is called host or 5
            hit = [g for g in real if g.kind == "ext" and fnmatch.fnmatchcase(g.key.lower(), w)]
            if not hit:
                raise Usage(f"'{word}' niet gevonden, zie: nightshift list")
            return hit
        if w == "host":
            return [Host(n) for n in self.nodes.values()]
        if w.startswith(("host:", "node:")):
            name = w[5:]
            node = next((n for n in self.nodes.values() if n.name.lower() == name), None)
            if not node:
                raise Usage(f"node '{word[5:]}' bestaat niet; wel: {', '.join(self.nodes)}")
            return [Host(node)] if w.startswith("host:") else [g for g in real if g.node.name == node.name]
        if w.startswith("tag:"):
            return [g for g in real if w[4:] in g.tags]
        if w.isdigit():
            hit = [g for g in self.guests if g.id == int(w)]
            if hit and hit[0].template:
                raise Usage(f"{word} is een template en kan niet draaien")
        elif any(c in w for c in "*?["):
            hit = [g for g in real if fnmatch.fnmatch(g.name.lower(), w)]
        else:
            hit = [g for g in real if g.name.lower() == w]
            if len(hit) > 1:
                raise Usage(f"naam '{word}' komt vaker voor, gebruik het ID: "
                            + ", ".join(g.key for g in hit))
        if not hit:
            raise Usage(f"'{word}' niet gevonden, zie: nightshift list")
        return hit

    def select(self, words, excluded):
        drop = {t.key for w in excluded for t in self.match(w)}
        found = {}
        for w in words:
            named = not (w.lower() in ("all", "linux", "windows", "onbekend", "unknown", "lxc", "vm", "external")
                         or w.lower().startswith(("node:", "tag:")) or any(c in w for c in "*?["))
            for t in self.match(w):
                if t.key not in drop and (named or "noupdate" not in t.tags):
                    found[t.key] = t
        return sorted(found.values(), key=lambda t: (t.kind == "host", t.kind == "ext", t.id or 0, t.name))

    def known(self, words, say):
        """For a schedule: a machine that is gone must not hold up the rest."""
        out = []
        for w in words:
            try:
                self.match(w)
                out.append(w)
            except Usage as e:
                say(str(e))
        return out

    def excluded(self, words, say):
        """For a schedule: what is excluded must never come along after all. Only a number or node that is gone may lapse."""
        out = []
        for w in words:
            same = [g.key for g in self.guests if not g.template and g.name.lower() == w.lower()]
            if len(same) > 1:           # that name now exists twice: then neither of them
                out += same
            elif w.isdigit() or w.lower().startswith(("host:", "node:", "ext:")):
                out += self.known([w], say)
            else:
                try:
                    self.match(w)
                except Usage as e:
                    if not any(c in w for c in "*?["):
                        raise Usage(f"{w} is uitgesloten maar niet meer te vinden, daarom is er niets gedaan. Gebruik het nummer: {e}") from None
                    say(str(e))
                    continue
                out.append(w)
        return out

    # -- backups and storage
    def load_backups(self, node):
        """Backups visible from a node; shared storages are read only once."""
        with self._idx:
            if node.name in self.storages:
                return
            at, e = self.mute.get(node.name, (0, None))
            if e and time.time() - at < 300:        # otherwise every machine on that node waits again, and all others with it
                raise e
            try:
                stores = node.api(f"/nodes/{node.name}/storage", "--enabled", "1")
            except Fail as e:
                self.mute[node.name] = time.time(), e
                raise
            self.storages[node.name] = {s["storage"]: s for s in stores}
            self.backups[node.name] = found = {}
            self.unread[node.name] = unread = []
            for s in stores:
                if "backup" not in s.get("content", ""):
                    continue
                if not s.get("active"):
                    unread.append(s["storage"])
                    continue
                key = ("*" if s.get("shared") else node.name, s["storage"])
                if key not in self.backups:
                    try:
                        self.backups[key] = node.api(
                            f"/nodes/{node.name}/storage/{s['storage']}/content", "--content", "backup",
                            timeout=300)
                    except Fail:
                        self.backups[key] = None
                if self.backups[key] is None:
                    unread.append(s["storage"])
                for b in self.backups[key] or []:
                    if b.get("vmid"):
                        found.setdefault(int(b["vmid"]), []).append(b)

    def belongs(self, g, b):
        """Does this backup really belong to this guest? Clusters that share a storage often use the same numbers.
        True, False, or None when there is no way to tell. What is in a backup never changes, so it is read only once."""
        vol = b["volid"]
        if vol not in self.origin:
            kept = noted(ORIGIN).get(vol)
            if kept is None:
                r = g.node.run(["pvesm", "extractconfig", vol], timeout=60)
                self.origin[vol] = conf = parse_conf(r.out)[0] if r.rc == 0 else {}
                if conf:
                    keep = {k: v for k, v in conf.items() if re.fullmatch(r"net\d+|smbios1|hostname|name", k)}
                    with self._idx, contextlib.suppress(OSError):
                        there = {x["volid"] for found in self.backups.values() for x in (found if isinstance(found, list) else ()) if "volid" in x}
                        write_atomic(LOGDIR / ORIGIN, json.dumps({**{k: v for k, v in noted(ORIGIN).items() if k in there}, vol: keep}, separators=(",", ":")))
            else:
                self.origin[vol] = kept
        conf = self.origin[vol]

        def marks(c):
            text = " ".join(v for k, v in c.items() if re.fullmatch(r"net\d+|smbios1", k)).lower()
            return set(re.findall(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b|uuid=[0-9a-f-]{36}", text))
        old, new = marks(conf), marks(g.conf)
        if old and new:
            return bool(old & new)
        name = conf.get("hostname") or conf.get("name")
        return name.lower() == g.name.lower() if name else None

    def backup_of(self, g, max_age=None, check=True):
        self.load_backups(g.node)
        kinds = ("lxc", "ct") if g.kind == "lxc" else ("qemu", "vm")
        good = []
        for b in self.backups[g.node.name].get(g.id, []):
            vol = b.get("volid", "")
            if b.get("subtype", kinds[0]) not in kinds or not re.search(rf"[-/]({'|'.join(kinds)})[-/]", vol):
                continue
            if int(b.get("size") or 0) <= 1 or (b.get("verification") or {}).get("state") == "failed":
                continue
            if max_age is None or time.time() - b["ctime"] <= max_age:
                good.append(b)
        for b in sorted(good, key=lambda b: -b["ctime"]):
            if not check or self.belongs(g, b) is not False:
                return b
        if self.unread[g.node.name]:
            raise Fail(f"backupstorage {', '.join(self.unread[g.node.name])} is nu niet te lezen")
        return None

    def pool_full(self, g):
        """Reason why a snapshot is dangerous right now, or None."""
        self.load_backups(g.node)
        thin = None
        for store in {s for _, s, _ in g.volumes()}:
            info = self.storages[g.node.name].get(store, {})
            if info.get("type") == "lvmthin":
                if thin is None:
                    r = g.node.run(["lvs", "--reportformat", "json", "-o",
                                    "vg_name,lv_name,data_percent,metadata_percent",
                                    "--select", "segtype=thin-pool"])
                    try:
                        thin = json.loads(r.out)["report"][0]["lv"]
                    except (ValueError, LookupError):
                        thin = []
                vg, pool = self.thin_names(store)
                for lv in thin:
                    if (lv["vg_name"], lv["lv_name"]) == (vg, pool):
                        full = max(float(lv.get("data_percent") or 0), float(lv.get("metadata_percent") or 0))
                        if full >= 90:
                            return f"thin pool {store} is {full:.0f}% vol"
            elif float(info.get("used_fraction") or 0) >= 0.95:
                return f"storage {store} is {float(info['used_fraction']) * 100:.0f}% vol"
        return None

    @staticmethod
    def thin_names(store):
        vg = pool = None
        inside = False
        try:
            lines = (ETC_PVE / "storage.cfg").read_text().splitlines()
        except OSError:
            lines = []
        for line in lines:
            if line and not line[0].isspace():
                inside = line.split(":", 1)[-1].strip() == store
            elif inside:
                k, _, v = line.strip().partition(" ")
                vg = v.strip() if k == "vgname" else vg
                pool = v.strip() if k == "thinpool" else pool
        return vg, pool


# ------------------------------------------------------------------ cluster lock
class ClusterLock:
    """One run at a time in the whole cluster (mkdir in /etc/pve is atomic across the cluster)."""

    @staticmethod
    def owner():
        try:
            return json.loads((LOCK / "owner").read_text())
        except (OSError, ValueError):
            return None

    @classmethod
    def busy(cls, cluster):
        own = cls.owner()
        if not own:
            try:
                return {"node": "?", "run": "?"} if time.time() - LOCK.stat().st_mtime < 30 else None
            except OSError:
                return None
        node = cluster.nodes.get(own["node"])
        if not node:
            return None
        r = node.run(["cat", f"/proc/{own['pid']}/cmdline"]) if Path("/proc/self").exists() or not node.local \
            else node.run(["ps", "-o", "command=", "-p", str(own["pid"])])
        if r.rc == 0:
            return own if re.search(OURS, r.out) else None
        return own if r.rc in (124, 255) else None

    @classmethod
    def acquire(cls, cluster, pid=None, run=""):
        if not cluster.quorate:
            raise Usage("het cluster heeft geen quorum, er wordt niets gestart")
        cleared = False
        for _ in range(3):
            try:
                LOCK.mkdir()
                break
            except FileExistsError:
                old = cls.owner()
                own = cls.busy(cluster)
                if own:
                    node = cluster.nodes.get(own["node"])
                    raise Busy(f"er loopt al een run ({own['run']}) op node {own['node']}; " + (
                        "die node is offline. Lock vrijgeven kan met: nightshift stop --force" if node and not node.online
                        else "kijk daar mee met: nightshift watch"))
                if cls.owner() == old:      # otherwise another node was just quicker to clean up
                    cls.release()
                    cleared = True
            except OSError as e:
                raise Usage(f"kan geen lock maken in {ETC_PVE}: {e.strerror}")
        else:
            raise Usage("kan de lock niet krijgen, probeer het zo nog eens")
        cls.assign(cluster, pid or os.getpid(), run)
        if cleared:
            mine = cls.owner()
            time.sleep(min(POLL, 1))
            if cls.owner() != mine:
                raise Busy("een andere node begon net iets eerder, probeer het zo nog eens")

    @staticmethod
    def assign(cluster, pid, run):
        (LOCK / "owner").write_text(json.dumps({"node": cluster.local.name, "pid": pid, "run": run}))

    @classmethod
    def release(cls, run=None):
        """With run: only if it still belongs to that run. Someone else may have released it and started in the meantime."""
        if run and (cls.owner() or {}).get("run", run) != run:
            return
        for _ in range(10):
            try:
                (LOCK / "owner").unlink(missing_ok=True)
                LOCK.rmdir()
                return
            except FileNotFoundError:
                return
            except OSError:
                time.sleep(1)


# ------------------------------------------------------------------ snapshots and rollback
def snapshot_time(name):
    """None if it is not a snapshot made by nightshift; also when the name only looks like one."""
    m = SNAP_RE.match(name)
    try:
        return time.mktime(time.strptime(m[1], "%Y%m%d-%H%M%S")) if m else None
    except (ValueError, OverflowError):
        return None


def do_rollback(g, snap):
    g.reload()      # may have moved to another node in the meantime
    was = g.refresh_status()
    r = g.node.run([g.tool, "rollback", g.key, snap], timeout=1800)
    if r.rc != 0:
        raise Fail(f"rollback mislukt: {r.error}")
    if was == "running" and g.refresh_status() != "running":
        r = g.node.run([g.tool, "start", g.key], timeout=300)
        if r.rc != 0:
            raise Fail(f"teruggezet, maar starten mislukt: {r.error}")


def prune_snapshots(cluster, keep, say):
    for g in cluster.guests:
        if not g.node.online:
            continue
        g.reload()
        for s in g.snaps:
            ts = snapshot_time(s)
            if ts is None or time.time() - ts < keep:
                continue
            if g.conf.get("lock"):
                say(f"{g.id} {g.name}: vergrendeld ({g.conf['lock']}), snapshot {s} blijft staan")
                continue
            r = g.node.run([g.tool, "delsnapshot", g.key, s], timeout=1800)
            say(f"{g.id} {g.name}: snapshot {s} " + ("verwijderd" if r.rc == 0 else f"NIET verwijderd: {r.error}"))


# ------------------------------------------------------------------ execution
def series(t):
    """Names that differ only in their sequence number belong together: dns01 and dns02 -> dns#."""
    if t.kind == "host":
        return set()
    first, dot, domain = t.name.lower().partition(".")
    m = re.search(r"(\d+)(\D*)$", first)
    if not m or not re.search(r"[a-z]", first) or m[1] == t.key:    # ct101 is the default name of 101
        return set()
    return {f"{first[:m.start()]}#{m[2]}{dot}{domain}"}


class Job:
    def __init__(self, target):
        self.t = target
        self.lock = threading.Lock()
        self.seen = time.monotonic()     # last sign of progress; not the clock on the wall, that can jump
        self.idle = False           # waits until nobody is working there: does not hold a slot
        self.gone = False           # given up: the machine hangs, the result is already fixed
        self.fresh = False          # restarted in this run
        self.adrift = False         # an update may still be running in the guest
        self.medium = None          # CD drive that temporarily holds a Windows ISO: (name, what was in it)
        self.touched = False        # something has already changed: do not start all over again
        self.unsure = False         # it went wrong halfway: nobody knows what is running there now
        self.tries, self.later, self.outcome = 0, 0.0, None     # no answer: attempts, next time, result so far
        self.patience = 0           # this step may be silent for this many seconds, a backup for example
        self.placed = set()         # Windows: updates from the last round
        self.apps = ""              # apps that have a new version, as the agent reports them
        self.beat = None            # CPU time of Windows Update: shows that it is still going, even without a log
        self.group = {t for t in target.tags if t.startswith("group-")} | series(target)
        self.extra_args = []
        self.saved = 0              # last backup of a machine outside Proxmox, according to the machine itself
        self.d = {"key": target.key, "name": target.name, "node": target.node.name, "kind": target.kind,
                  "phase": "wacht", "pct": None, "result": None, "msg": "", "net": "", "btime": None, "backup": None, "warnings": [],
                  "updated": 0, "autoremoved": 0, "removed": [], "upremoved": [], "agents": [], "docker": None,
                  "sec": 0, "later": 0, "left": None, "down": 0, "hold": "", "reboot": False, "stalled": False, "look": False, "snapshot": None, "start": None, "end": None, "sys": ""}


@@HAOS@@


def clock_after(clock_, since):
    """The first time it is this hour, after the moment since."""
    t = time.localtime(since)
    return next(x for x in (time.mktime((t.tm_year, t.tm_mon, t.tm_mday + d, *map(int, clock_.split(":")), 0, 0, 0, -1)) for d in (0, 1, 2)) if x > since)


class Worker:
    """Background process that carries out the run. The screen only reads state.json."""

    def __init__(self, rundir):
        self.dir = Path(rundir)
        self.os_lock = threading.Lock()
        self.plan = json.loads((self.dir / "plan.json").read_text())
        self.cfg, self.mode, self.run = self.plan["cfg"], self.plan["mode"], self.dir.name
        self.cluster = Cluster(self.cfg)
        self.jobs = [Job(t) for t in self.cluster.select([*self.plan["targets"], *self.plan["cfg"].get("also", [])], self.plan["not"])]
        self.lamps = threading.Semaphore(max(1, self.cfg["parallel"]))       # how many machines may be switched on at once for a check
        self.cond = threading.Condition()
        self.stop_reason = None
        self.started = time.time()
        self.done = False
        self.dirty = threading.Event()
        self.until = None
        if self.cfg.get("until"):
            self.until = self.plan.get("ends") or clock_after(self.cfg["until"], self.started)

    # -- status and log
    def log(self, job, text):
        name = "run" if job is None else job.d["key"].replace(":", "-")
        with contextlib.suppress(OSError), (self.dir / f"{name}.log").open("a") as f:       # disk full: the run itself goes on
            for line in text.splitlines():
                f.write(f"{time.strftime('%F %T')} {line}\n")

    def set(self, job, **kw):
        with job.lock:
            if job.gone:
                return
            if any(kw.get(k) is not None and kw[k] != job.d[k] for k in ("phase", "pct")):
                job.seen = time.monotonic()
            if kw.get("phase") and kw["phase"] != job.d["phase"]:
                kw.setdefault("pct", None)
                job.patience = 0
                self.log(job, f"--- {kw['phase']}")
            job.d.update(kw)
        self.dirty.set()

    def warn(self, job, text):
        with job.lock:
            if text in job.d["warnings"]:
                return
            job.d["warnings"].append(text)
        self.log(job, f"LET OP: {text}")
        self.dirty.set()

    def state(self):
        jobs = []
        for j in self.jobs:
            with j.lock:
                jobs.append(json.loads(json.dumps(j.d)))
        return {"run": self.run, "mode": self.mode, "title": self.plan["title"], "by": self.plan.get("by"),
                "label": self.plan.get("label"), "task": self.plan.get("task"), "node": self.cluster.local.name,
                "start": self.started, "end": time.time() if self.done else None, "done": self.done,
                "stop": self.stop_reason, "pid": os.getpid(), "jobs": jobs}

    def save_loop(self):
        was = ""            # only write what changed: a quiet night would otherwise write the same thing ten thousand times
        while not self.done:
            self.dirty.wait(1)
            self.dirty.clear()
            self.check_stop()
            text = json.dumps(self.state())
            if self.done:       # that is only written once the lock has been given back: whoever sees it may start something new
                return
            if text == was:
                continue
            try:
                write_atomic(self.dir / "state.json", text)
                was = text
            except OSError as e:        # disk full: the run itself goes on
                with contextlib.suppress(OSError):
                    print(f"status bewaren mislukt: {e}", file=sys.stderr, flush=True)
            time.sleep(0.3)

    def check_stop(self):
        if (self.dir / "stop").exists():
            self.stop_reason = self.stop_reason or "gestopt door gebruiker"
        if self.until and time.time() >= self.until:
            self.stop_reason = self.stop_reason or f"eindtijd {self.cfg['until']} bereikt"

    @staticmethod
    def still(job):
        """A machine that has been given up does not get an update after all."""
        if job.gone:
            raise Fail("hangt")

    # -- agent in a guest
    @staticmethod
    def parse(out):
        d, warns = {}, []
        if out.lstrip().startswith("b64="):
            try:
                out = base64.b64decode("".join(out.split())[4:]).decode(errors="replace")
            except ValueError:
                return {}, []
        for line in out.splitlines():
            k, sep, v = line.partition("=")
            v = printable(v)
            if k == "warn":     # the guest decides this, so never take it over without a limit
                warns.append(v[:1000])
            elif sep and len(d) < 200:
                d[k] = v[:{"msg": 500, "log": 100000}.get(k, 8000)]
        return d, warns[:50]

    def own(self, t):
        """Settings for this machine: general, then its exception, then what was chosen for this run."""
        out = dict(self.cfg)
        for level in (self.cfg.get("machines", {}).get(t.key, {}), self.cfg.get("forced", {})):
            out.update(level)
            # What is said about this machine itself wins from the general list, otherwise a program would come and go every other run
            if "ensure" in level and "remove" not in level:
                out["remove"] = [x for x in out.get("remove", []) if not any(soft_away(soft_id(y), [soft_id(x)]) for y in level["ensure"])]
            if "remove" in level and "ensure" not in level:
                out["ensure"] = [x for x in out.get("ensure", []) if not soft_away(soft_id(x), [soft_id(y) for y in level["remove"]])]
        return out

    def software(self, job, need):
        """[(id, name, chosen by hand, system)] of what is on the machine now; also saves it for the overview."""
        t = job.t
        r = t.agent("software", timeout=120)
        if t.win:
            d = base64.b64decode(r.out.strip()[4:] + "==").decode(errors="replace") if r.out.startswith("b64=") else ""
            lines, whole = d.splitlines(), r.rc == 0 and r.out.startswith("b64=")
        else:
            lines, whole = [x[2:] for x in r.out.splitlines() if x.startswith("s=")], "eof=1" in r.out
        if not whole:
            if need:
                raise no_answer(Fail(f"kan niet zien welke software hier staat, daarom niets gedaan: {r.error}"), r)
            self.log(job, f"lijst met software niet gelezen: {r.error}")
            return []
        out = [(soft_id(x[1:], t.win), printable(x[1:])[:120], x[0] == "+", x[0] == "!") for x in lines[:20000] if x[1:]]
        out = [x for x in out if SOFT_NAME.fullmatch(x[0])]
        # Libraries and parts of the system mean nothing to anyone
        dull = re.compile(r"^(lib|fonts-|python3?-|perl-|linux-|gcc-|cpp-)|-(dev|common|data|locales|doc|openrc)$")
        keep = sorted({(i, n, o) for i, n, o, s in out if o or not (s or dull.search(i))})
        if t.kind == "host":        # those are not in the software list: nothing is removed there
            return out
        with self.os_lock:
            known = {g.key for g in self.cluster.guests}        # machines that are gone no longer count
            try:
                write_atomic(LOGDIR / "software.json", json.dumps(
                    {**{k: v for k, v in soft_seen().items() if k in known}, t.key: {"t": int(time.time()), "win": t.win, "p": keep}}, separators=(",", ":")))
            except OSError:
                pass
        return out

    def soft_args(self, job, mode, cfg):
        t = job.t
        if mode == "apps":          # an updater of an app often updates all packages too: what is on hold stays
            cfg = {**cfg, "remove": [], "ensure": []}
        want = {k: [soft_id(x) for x in cfg.get(k, [])] for k in SOFT_LISTS}
        args = []
        if mode == "repair" or t.kind == "host" and mode == "remove":
            return args
        if t.kind == "host":        # software is never removed or added there, but holding applies here too
            want["remove"], want["ensure"] = [], []
        if CONTAINERS in want["remove"]:
            want["remove"].remove(CONTAINERS)
            if mode == "remove" and not t.win:
                return [f"rest={','.join(self.cfg.get('containers', {}).get(t.key, [])) or '*'}"]
        if LEFTOVERS in want["remove"]:
            want["remove"].remove(LEFTOVERS)
            if not t.win:
                args.append("old=1")
        if mode == "remove":
            want["ensure"] = []
            if not args:        # what is held only counts for old libraries
                want["hold"] = []
        needed = bool(want["remove"] or want["hold"] or want["ensure"])
        if (mode != "check" or t.kind == "host") and not needed:
            return args
        have = self.software(job, needed)
        drop = [(i, n) for i, n, _, _ in have if soft_away(i, want["remove"]) and i not in want["ensure"]]
        hold = [(i, n) for i, n, _, _ in have if soft_match(i, want["hold"])]
        need = []
        if want["ensure"] and have:
            seen = {w: {i for m in soft_seen().values() if bool(m.get("win")) is w for i, _, _ in m["p"]} for w in (True, False)}
            for x in want["ensure"]:
                if any(i == x for i, *_ in have) or (x == "qemu-guest-agent" and t.kind != "vm"):
                    continue
                if x in seen[t.win] or (not t.win and x not in seen[True]):     # does this exist for this system?
                    need.append(x)
        pack = lambda lines: base64.b64encode("\n".join(lines).encode()).decode()
        if t.win:
            if drop:
                args.append("drop=" + pack(f"{i}|{n}" for i, n in drop))
            if want["hold"]:
                args.append("hold=" + pack(x.rstrip("*") for x in want["hold"]))
            if need:
                self.warn(job, f"ontbreekt, in Windows zelf installeren: {' '.join(need)}")
            return args
        args += [f"drop={','.join(f'{i}:{n}' for i, n in drop)}", f"hold={','.join(n for _, n in hold)}",
                 f"need={','.join(need)}", f"needi={int(cfg['ensure_install'])}"]
        return args

    def agent_run(self, job, mode):
        """Starts the agent and follows it to the end. Returns the final result."""
        try:
            d = self.agent_follow(job, mode)
        finally:
            if job.medium:
                self.eject(job)
        try:
            self.packs(job)
        except (Fail, Skip, OSError, ValueError) as e:      # only for the overview: the result itself stays as it is
            self.log(job, f"lijst met wijzigingen niet bewaard: {e}")
        return d

    def packs_file(self, job):
        return self.dir / "packs" / f"{job.t.key.replace(':', '-')}.json"

    def packs(self, job):
        """Saves per machine what is ready and what has changed: [name, old version, new version, security]."""
        t = job.t
        if t.win:
            ready, done = self.win_packs(job)
        else:
            r = t.agent("packs", timeout=60)
            lines = r.out.splitlines()
            if "eof=1" not in lines:
                raise Fail(r.error or "onvolledig")
            ready, done = ([[*(printable(y)[:120] for y in x[2:].split("|")[:3]), x.endswith("|1")]
                            for x in lines if x.startswith(k) and x.count("|") == 3] if k in lines else None for k in ("r=", "d="))
        f = self.packs_file(job)
        try:        # after a restart updating sometimes continues: then the oldest old version counts
            old = json.loads(f.read_text())
            was = {x[0]: x for x in old["done"] or []}
        except (OSError, ValueError, KeyError, TypeError):
            old, was = {}, {}
        if ready is None and done:      # the apps, after the packages: what was ready stays, without what has been done now
            ready = [x for x in old.get("ready") or [] if x[0] not in {y[0] for y in done}]
        for x in done or []:
            if x[0] in was:
                x[1], x[3] = was[x[0]][1], x[3] or was[x[0]][3]
            was[x[0]] = x
        done = [x for x in was.values() if x[1] != x[2]]
        f.parent.mkdir(exist_ok=True, mode=0o700)
        write_atomic(f, json.dumps({"at": time.time(), "ready": ready, "done": done}, separators=(",", ":"), ensure_ascii=False))

    def win_packs(self, job):
        """Windows lists every update in the log, with the KB number in the title."""
        found, done = {}, {}
        for line in (self.dir / f"{job.t.key}.log").read_text(errors="replace").splitlines():
            m = re.match(r"\S+ \S+ (?:\[[\d:]+\] )?(beschikbaar|installeren|mislukt \([^)]*\)): (.+)", line)
            if not m:
                continue
            title, kb, ver = m[2].strip(), re.search(r"KB\d{6,8}", m[2]), re.search(r"\(Version ([\d.]+)\)", m[2])
            name = re.sub(r"\s*(- KB\d+\s*)?\(Version [\d.]+\)|\s*[(-]\s*KB\d+\)?", "", title).strip()
            row = [printable(name)[:160], "", ver[1] if ver else kb[0] if kb else "", bool(re.search(r"(?i)security update|beveiligings", name))]
            if m[1] == "beschikbaar":
                found[title] = row
            elif m[1] == "installeren":
                done[title] = row
            else:
                done.pop(title, None)
        return [x for t, x in found.items() if t not in done], list(done.values())

    def eject(self, job):
        """Puts back what was in the CD drive."""
        (slot, old), job.medium = job.medium, None
        self.follow(job)
        r = job.t.node.run(["qm", "set", job.t.key, f"--{slot}", old], timeout=120)
        if r.rc:
            self.warn(job, f"Windows-ISO zit nog in het cd-station ({slot}), haal hem er zelf uit: {r.error}")
        else:
            self.log(job, f"cd-station {slot} teruggezet")

    def lend_iso(self, job):
        """DISM is missing files: find a Windows ISO of the same version and put it in the CD drive.
        Only if the VM already has a CD drive, because a new drive needs a restart."""
        g, found, slots = job.t, "", []
        job.patience = 1200
        try:
            g.reload()
            slots = sorted(((k, v) for k, v in g.conf.items() if re.fullmatch(r"(ide|sata|scsi)\d+", k)
                            and "media=cdrom" in v and "cloudinit" not in v), key=lambda x: not x[1].startswith("none"))
            isos = iso_choice(g, job.os_name, job.os_build) if slots else []
            if not slots:
                self.warn(job, "deze VM heeft geen cd-station voor een Windows-ISO: voeg er een toe, zet de VM uit en aan en kies Repareren")
            elif not isos:
                self.log(job, "geen Windows-ISO van deze versie gevonden in de opslag")
            for iso in isos:
                job.medium = job.medium or slots[0]
                r = g.node.run(["qm", "set", g.key, f"--{slots[0][0]}", f"{iso},media=cdrom"], timeout=120)
                if r.rc:
                    self.log(job, f"{iso} niet in het cd-station te leggen: {r.error}")
                    continue
                time.sleep(POLL * 8)        # Windows has to see the disc first
                r = g.agent("source", timeout=300)
                m = re.search(r"source=(\S.*)", r.out)
                self.log(job, f"{iso}: {'past bij deze Windows' if m else 'andere versie'}")
                if m:
                    found = iso
                    break
            if job.medium and not found:
                self.eject(job)
        except Fail as e:
            self.log(job, f"zoeken naar een Windows-ISO mislukt: {e}")
        g.agent("answer", "ja" if found else "nee" if slots else "geencd")

    def agent_follow(self, job, mode):
        t = job.t
        self.still(job)
        cfg = self.own(t)
        mine = secrets.token_hex(6)
        args = [f"id={mine}", f"role={t.kind}", f"maxrem={cfg['max_removals']}",
                f"autoremove={int(cfg['autoremove'])}", f"eula={int(cfg['windows_accept_eula'])}",
                f"extras={','.join(cfg['extras'])}", f"source={cfg['windows_source']}",
                f"off={','.join(v for k, v in OFFS.items() if not cfg.get(k, True))}",
                *(f"{v}=1" for k, v in ONS.items() if cfg.get(k) and (k != "security_only" or t.kind != "host")
                  and (k != "remove_leftovers" or mode != "remove")),
                *self.soft_args(job, mode, cfg)]
        if APPS in cfg["extras"] and not t.win and cfg["hold"]:
            args.append(f"appoff={','.join(cfg['hold'])}")
        if mode == "apps":
            args += job.extra_args
        if mode in ("update", "apps") and t.kind != "host" and not t.win and (cfg.get("before") or cfg.get("after")):
            args += [f"{k}={base64.b64encode(cfg[v].encode()).decode()}" for k, v in (("pre", "before"), ("post", "after")) if cfg.get(v)]
            args += [f"naam={re.sub(r'[^A-Za-z0-9._-]', '', t.name)}", f"nr={t.key}"]
        if t.door:          # nothing of your own gets through there
            left = [x for x in args if not re.match(r"(pre|post|naam|nr|rest)=|(drop|need)=.|needi=1", x)]
            if any(x.startswith(("pre=", "post=", "drop=", "need=")) for x in set(args) - set(left)):
                self.warn(job, "eigen commando's en software verwijderen of toevoegen gaan niet via het beperkte account")
            args = left
        job.touched = job.touched or mode != "check"
        r = t.agent("start", mode, *args)
        if r.rc == 75:
            raise Fail("in deze guest loopt nog een eerdere update, probeer het later opnieuw")
        unsure = r.rc in (124, 255)         # no answer: it may have started anyway, the machine will tell us in a moment
        if r.rc != 0 and not unsure:
            raise Fail(f"agent start niet: {r.error}")
        first = r
        begin, lost, off = time.time(), None, 0
        limit = duration(self.cfg["timeout"]) * (2 if t.win and mode == "repair" else 1)    # DISM and sfc take long
        asked = False
        while True:
            time.sleep(POLL * 5 if t.win else POLL)     # starting PowerShell costs the VM more
            if job.gone:
                raise Fail("hangt")
            if time.time() - begin > limit:
                job.adrift = True
                raise Fail(f"duurt langer dan {self.cfg['timeout']}; de update loopt in de guest nog door")
            r = t.agent("poll", str(off))
            d, warns = self.parse(r.out)
            if unsure and r.rc == 0 and d.get("id") != mine:       # it is there, but nothing has started: this is still the result of an earlier job
                if time.time() - begin < 30 * min(POLL, 1):
                    continue
                raise Fail(f"agent start niet: {first.error}")
            if r.rc != 0 or "log" not in d:
                # Normal when the guest agent or the network is being updated right now
                lost = lost or time.time()
                self.follow(job)
                if time.time() - lost > (1800 if t.win else 600):
                    job.adrift = True
                    raise Fail(f"{30 if t.win else 10} minuten geen contact, de update loopt mogelijk nog: {r.error}")
                continue
            lost = None
            chunk = base64.b64decode(d["log"])
            off += len(chunk)
            if chunk or d.get("beat") != job.beat:
                job.seen, job.beat = time.monotonic(), d.get("beat")
            if chunk:
                self.log(job, chunk.decode(errors="replace"))
            for w in warns:
                self.warn(job, w)
            if "phase" in d:
                self.set(job, phase=d["phase"], pct=int(d["pct"]) if d.get("pct", "").isdigit() else None)
            if d.get("need") == "source" and not asked:
                asked = True
                self.lend_iso(job)
                continue
            if chunk:
                continue
            if d.get("state") == "done":
                # No connection, or a policy that forbids Microsoft: point at the other source
                if t.win and d.get("fatal") and "0x" in d.get("msg", "") and self.cfg["windows_source"] == "microsoft":
                    d["msg"] += ". Heb je een WSUS-server, gebruik dan --windows-source wsus"
                return d
            unsure = False
            if d.get("state") in ("dead", "none") or (d.get("state") == "start" and time.time() - begin > (300 if t.win else 90)):
                raise Fail("te weinig geheugen, daardoor afgebroken: geef de machine wat meer en probeer het opnieuw" if d.get("oom")
                           else "de agent is onverwacht gestopt, zie het log")

    def follow(self, job):
        """Moved to another node (HA or live migration)? Then continue there."""
        g = job.t
        if g.kind == "host":
            return
        was = g.node.name
        if g.reload() and g.node.name != was:
            self.log(job, f"machine is verhuisd van {was} naar {g.node.name}")
            self.set(job, node=g.node.name)

    # -- safety net
    def wants_net(self, g):
        return g.fw or self.cfg["snapshot"] or self.cfg["auto_rollback"] or "snapshot" in g.tags

    def wants_backup(self, g):
        return self.cfg["backup_first"] or "backup-first" in g.tags

    def ext_backup(self, job):
        """(when the last backup of a machine outside Proxmox was, how old it may be): what someone confirmed, or their own script."""
        g = job.t
        most = self.cfg["backup_max_age"] if self.cfg.get("with_backup") else ext_limit(self.cfg, g.key)
        return max(ext_confirmed(g.name, self.cfg["external"].get(g.name, "")), job.saved), most

    def safety(self, job, dry=False):
        """Makes a backup or snapshot if asked. Returns the name of the snapshot, or None."""
        g, cl = job.t, self.cluster
        self.still(job)
        job.patience = max(job.patience, 1800)      # reading a slow backup storage is not a machine that hangs
        if g.kind == "ext":
            if g.fw:
                raise Skip("geen vangnet: een firewall buiten Proxmox werk je zelf bij")
            at, most = self.ext_backup(job)
            self.set(job, backup=job.saved, btime=at or None, net=f"backup {when(at)}" if at else "geen")
            if ext_old(at, most):
                if not dry:
                    raise Skip(f"geen backup bevestigd. Is er een, geef dat dan door met: nightshift external confirm {g.name}" if not at else
                               f"geen backup bevestigd sinds {when(at)}, dat mag hoogstens {most} geleden zijn. Is er een nieuwe: nightshift external confirm {g.name}")
                self.warn(job, "geen backup bevestigd, daarom wordt hij niet bijgewerkt")
            elif not at and (self.wants_net(g) or self.wants_backup(g)):
                self.warn(job, "geen vangnet: deze machine staat buiten Proxmox")
            return None
        saved = self.wants_backup(g)
        if saved:
            if dry:
                self.set(job, net="nieuwe backup")
            else:
                cl.load_backups(g.node)
                self.vzdump(job)
            if not self.wants_net(g):
                return None
        elif self.cfg.get("with_backup"):
            try:
                if not cl.backup_of(g, duration(self.cfg["backup_max_age"])):
                    raise Skip(f"geen verse backup, die mag hoogstens {self.cfg['backup_max_age']} oud zijn")
            except Fail as e:
                raise Skip(f"geen verse backup te vinden: {e}")
        if not self.wants_net(g):
            try:
                b = cl.backup_of(g)
                self.set(job, backup=b["ctime"] if b else 0)
                self.set(job, net=f"backup {when(b['ctime'])}" if b else "geen", btime=b and b["ctime"])
            except Fail:
                self.set(job, net="onbekend")
            return None
        backup = None
        try:
            backup = cl.backup_of(g, duration(self.cfg["backup_max_age"]))
            newest = cl.backup_of(g)
            self.set(job, backup=newest["ctime"] if newest else 0)
        except Fail as e:
            self.log(job, str(e))
        gaps = g.not_in_backup()
        snap, why = self.snapshot(job, dry)
        if snap or not why:
            return snap
        if saved:
            self.log(job, f"geen snapshot, wel een nieuwe backup: {why}")
            return None
        if backup:
            if gaps:
                self.warn(job, f"vangnet is alleen de backup, zonder {', '.join(gaps)} ({why})")
            self.set(job, net=f"backup {when(backup['ctime'])}", btime=backup["ctime"])
            return None
        rule = "skip" if g.fw and self.cfg["no_safety_net"] == "continue" else self.cfg["no_safety_net"]
        if dry:
            self.set(job, net={"backup": "nieuwe backup", "skip": "geen", "continue": "geen"}[rule])
            self.warn(job, f"geen verse backup en geen snapshot mogelijk ({why})")
            return None
        if rule == "skip":
            raise Skip(f"geen vangnet: {why}")
        if rule == "continue":
            self.warn(job, f"zonder vangnet bijgewerkt: {why}")
            self.set(job, net="geen")
            return None
        self.vzdump(job, why)
        return None

    def snapshot(self, job, dry=False):
        """(name, "") when it worked, ("", reason) when it is not possible here. dry: only look."""
        g = job.t
        why = self.cluster.pool_full(g)
        if not why:
            kind = "lxc" if g.kind == "lxc" else "qemu"
            try:
                feat = g.node.api(f"/nodes/{g.node.name}/{kind}/{g.id}/feature", "--feature", "snapshot")
                if not feat.get("hasFeature"):
                    why = "storage of bind mount staat geen snapshot toe"
            except Fail as e:
                why = str(e)
        if why:
            return None, why
        if dry:
            self.set(job, net="snapshot")
            return None, ""
        self.set(job, phase="snapshot maken")
        job.patience = 1800
        job.touched = True
        while (snap := "pveupd-" + time.strftime("%Y%m%d-%H%M%S")) == job.d.get("snapshot"):
            time.sleep(.2)      # the packages took less than a second
        r = g.node.run([g.tool, "snapshot", g.key, snap, "--description", T("Gemaakt door nightshift")], timeout=1800)
        if r.rc:
            return None, f"snapshot mislukt: {r.error}"
        self.set(job, net="snapshot", snapshot=snap)
        return snap, ""

    # -- apps: see the part about apps in agent.sh
    def app_list(self, job):
        """[(name, installed, newest, processors, memory)] that may be done now. A version that went wrong gets a rest of a week."""
        rows = [x.split("|") for x in job.apps.split(";") if x.count("|") == 4]
        rows = [(n, a, b, int(c or 0) if (c or "0").isdigit() else 0, int(m or 0) if (m or "0").isdigit() else 0) for n, a, b, c, m in rows]
        if not by_itself(self.plan.get("by")):
            return rows
        out, was = [], app_notes().get(job.t.key, {})
        for x in rows:
            w = was.get(x[0]) or {}
            if w.get("v") == x[2] and time.time() - w.get("t", 0) < 6.5 * 86400:
                if w.get("why"):
                    self.warn(job, f"app {x[0]} wacht: versie {x[2]} ging mis op {when(w['t'])}, volgende poging na een week")
                continue
            out.append(x)
        return out

    def app_note(self, job, name, version, why=None):
        """Remembers what went wrong, or forgets it (version empty)."""
        with self.os_lock:
            d = app_notes()
            mine = d.setdefault(job.t.key, {})
            mine.pop(name, None)
            if version:
                mine[name] = {"v": version, "t": int(time.time()), "why": (why or "")[:300]}
            with contextlib.suppress(OSError):
                write_atomic(LOGDIR / "apps.json", json.dumps({k: v for k, v in d.items() if v}, ensure_ascii=False))

    def lend(self, job, cpu, ram):
        """Building an app takes more than running it. A container may have that for a moment, if the node has it to spare."""
        g = job.t
        if g.kind != "lxc" or not (cpu or ram):
            return
        g.reload()
        has_ram, has_cpu = int(g.conf.get("memory", 512)), int(g.conf.get("cores", 0))
        args, old = [], lent_power().get(g.key) or {"memory": g.conf.get("memory"), "cores": g.conf.get("cores")}
        if ram <= has_ram and (not has_cpu or cpu <= has_cpu):
            return
        spare = g.node.run(["sh", "-c", "grep MemAvailable: /proc/meminfo; echo cpus=$(nproc)"]).out
        if ram > has_ram:
            m = re.search(r"^MemAvailable:\s+(\d+)", spare, re.M)
            most = has_ram + max(0, int(m[1]) // 1024 - 1024) if m else has_ram         # leave a gigabyte for the node
            if min(ram, most) > has_ram:
                args += ["--memory", str(min(ram, most))]
        if has_cpu and cpu > has_cpu:
            n = re.search(r"^cpus=(\d+)", spare, re.M)
            if n and min(cpu, int(n[1])) > has_cpu:
                args += ["--cores", str(min(cpu, int(n[1])))]
        if not args:
            return
        with self.os_lock:      # first write down what it was: whatever happens after this, it goes back
            write_atomic(LOGDIR / "geleend.json", json.dumps({**lent_power(), g.key: old}))
        r = g.node.run(["pct", "set", g.key, *args], timeout=120)
        self.log(job, f"tijdelijk meer: {' '.join(args)}" if not r.rc else f"kon tijdelijk niet meer geven: {r.error}")

    def give_back(self, g, say):
        old = lent_power().get(g.key)
        if not old:
            return
        g.reload()
        args = []
        for k, v in old.items():
            if g.conf.get(k) != v:
                args += [f"--{k}", v] if v else ["--delete", k]
        r = g.node.run(["pct", "set", g.key, *args], timeout=120) if args else None
        if r and r.rc:
            say(f"geheugen of processors staan nog hoger dan ze waren ({' '.join(x for x in args)}): {r.error}")
            return
        with self.os_lock:
            write_atomic(LOGDIR / "geleend.json", json.dumps({k: v for k, v in lent_power().items() if k != g.key}))

    def take_apps(self, job):
        """New versions of apps, after the packages. Always behind a snapshot or a fresh backup, whatever the settings say.
        Goes wrong? Put back, take away the cause, once more. Wrong again? Put back, say so, and leave this version alone for a week."""
        g, cfg = job.t, self.own(job.t)
        if self.mode != "run" or APPS not in cfg["extras"] or cfg.get("security_only") or job.d["result"] not in ("ok", "uptodate") or not job.apps:
            return
        todo = self.app_list(job)
        if not todo or self.stop_reason or job.gone:
            return
        res, said, count, packs = job.d["result"], job.d["msg"], job.d["updated"], self.packs_file(job)
        before = packs.read_text() if packs.exists() else None
        self.set(job, result=None, msg="")      # not done yet, the screen has to show that too
        first = job.d.get("snapshot")
        try:
            if g.kind not in ("lxc", "vm"):
                raise Skip("deze machine staat buiten Proxmox en heeft dus geen vangnet")
            # The one from before the packages is just as good when those changed nothing
            snap, why = (first, "") if first and not job.d.get("changed") else self.snapshot(job)
            if not snap:
                self.cluster.load_backups(g.node)
                self.vzdump(job, why)
        except (Skip, Fail) as e:       # the packages went well, that stays so
            self.warn(job, f"apps niet bijgewerkt, want er is geen vangnet: {e}")
            self.set(job, result=res, msg=said)
            return
        cpu, ram = max(x[3] for x in todo), max(x[4] for x in todo)
        cure, d, touched = "", {}, False
        try:
            for turn in (1, 2):
                self.lend(job, cpu, ram * (2 if cure == "mem" else 1))
                job.extra_args = [f"only={','.join(x[0] for x in todo)}", *([f"cure={cure}", f"same={int(not snap)}"] if cure else [])]
                d = self.agent_run(job, "apps")
                if d.get("result") != "failed":
                    break
                cure = d.get("appwhy") or "other"
                self.log(job, f"poging {turn}: {d.get('msg')}")
                # After the last try, or when trying again changes nothing: back to how it was
                touched = touched or d.get("changed") == "1"
                last = turn == 2 or cure in ("ask", "busy", "slow") or bool(self.stop_reason)
                if snap and d.get("changed") == "1":
                    self.app_back(job, snap)
                if last:
                    break
        except Fail as e:       # no idea what is running there now: do not roll back on a guess
            self.set(job, result="failed", msg=f"app bijwerken: {e}")
            job.unsure = True
            self.warn(job, f"kijk de machine na, de snapshot {snap} staat klaar" if snap else "kijk de machine na, de backup van zojuist staat klaar")
            return
        finally:
            if not job.gone and not job.adrift:
                self.follow(job)
                self.give_back(g, lambda text: self.warn(job, text))
        if d.get("result") == "failed":
            name, _, ver = (d.get("appbad") or f"{todo[0][0]}|{todo[0][2]}").partition("|")
            msg = d.get("msg", "")
            if (touched or cure in ("ask", "busy")) and d.get("appnet") != "1":        # without a connection nothing is wrong with the version: next time again
                self.app_note(job, name, ver or "?", msg)
            if before is not None:
                write_atomic(packs, before)
            self.set(job, updated=count, phase="nacontrole")
            if cure in ("ask", "busy") or not touched:      # nothing is wrong, it just cannot happen now
                self.warn(job, msg)
                self.set(job, result=res, msg=said)
            elif snap:
                self.set(job, result="rolledback", msg=f"app teruggezet, {'pakketten zijn bijgewerkt' if count else 'alles draait weer als ervoor'}: {msg}")
            else:
                self.warn(job, "terugzetten kan hier niet vanzelf: de backup van zojuist staat klaar")
                self.set(job, result="failed", msg=msg)
                job.unsure = True
            return
        for x in todo:
            self.app_note(job, x[0], "")
        for x in d.get("apphold", "").split(";"):
            if "|" in x:
                self.app_note(job, *x.split("|", 1))
        n = int(d.get("updated", 0) or 0)
        if first and snap and first != snap:
            self.warn(job, f"twee snapshots: {first} van voor de pakketten en {snap} van voor de apps. Helemaal terug: nightshift rollback {g.key} --to {first}")
        if not n:
            self.set(job, result=res, msg=said, updated=count)
            return
        what = d.get("msg", "")
        self.set(job, result="ok", updated=count + n, apps=n, msg=what if res == "uptodate" else f"{said}, {what}")

    def app_back(self, job, snap):
        self.set(job, phase="terugdraaien")
        job.patience = 1800
        do_rollback(job.t, snap)
        self.set(job, phase="wacht op de machine")
        self.wait_ready(job.t, 240)
        job.t.install_agent()

    def backup_anyway(self, job):
        """There is nothing to update, but a backup was explicitly requested."""
        if not self.cfg.get("backup_always"):
            return "al bijgewerkt"
        self.still(job)
        self.cluster.load_backups(job.t.node)
        self.vzdump(job)
        return "al bijgewerkt, backup gemaakt"

    def vzdump(self, job, why=""):
        g, cl = job.t, self.cluster
        try:            # how much is free now, because other backups of this run are already on it
            now = g.node.api(f"/nodes/{g.node.name}/storage", "--enabled", "1")
        except Fail:
            now = cl.storages[g.node.name].values()
        stores = [s for s in now if "backup" in s.get("content", "") and s.get("active")]
        need, spot = g.backup_size(cl.backups[g.node.name].get(g.id, [])), lambda s: ("*" if s.get("shared") else g.node.name, s["storage"])
        free = lambda s: int(s.get("avail") or 0) - sum(cl.taken.get(spot(s), {}).values())
        want = self.cfg["backup_storage"]
        if want:
            stores = [s for s in stores if s["storage"] == want]
        else:
            stores = [s for s in stores if s.get("type") == "pbs" or free(s) > need]
        if not stores:
            raise Fail(f"backupopslag {want} is er niet op {g.node.name}, daarom niet bijgewerkt" if want else
                       f"geen vangnet: {why}, en geen backupstorage met genoeg ruimte" if why
                       else "geen backupstorage met genoeg ruimte, daarom niet bijgewerkt")
        store = max(stores, key=free)
        mine = cl.taken.setdefault(spot(store), {})
        mine[g.key] = need
        try:
            self.dump(job, store)
        finally:
            mine.pop(g.key, None)

    def dump(self, job, store):
        g = job.t
        if gaps := g.not_in_backup():
            self.warn(job, f"{', '.join(gaps)} gaat niet mee in de backup")
        self.set(job, phase="backup maken")
        job.touched = True
        job.patience = 4 * 3600     # vzdump of a container reports nothing on the way, and may be waiting for another

        def line(text):
            job.seen = time.monotonic()
            self.log(job, text)
            m = re.search(r"\b(\d+)% \(", text)
            if m:
                self.set(job, pct=int(m[1]))

        # --remove 0: never clean up existing backups because of this extra backup
        argv = ["vzdump", g.key, "--storage", store["storage"], "--mode", "snapshot", "--remove", "0",
                "--notes-template", "{{guestname}} - " + T("voor nightshift")]
        if store.get("type") != "pbs":
            argv += ["--compress", "zstd"]
        r = g.node.run(argv, timeout=12 * 3600, on_line=line)
        if r.rc != 0:
            raise Fail(f"geen vangnet: backup mislukt: {r.error}")
        now = int(time.time())
        self.set(job, net=f"backup {when(now)}", btime=now, backup=now, pct=None)

    # -- one guest
    @staticmethod
    def wait_ready(g, limit):
        end = time.time() + limit
        while True:
            if g.kind == "vm" and not (g.ssh and g.os != "windows"):
                r = g.node.run(["qm", "guest", "cmd", g.key, "ping"], timeout=15)
            else:
                r = g.exec(["sh", "-c", "exit 0"], timeout=15)
            if r.rc == 0:
                return
            if time.time() > end:
                raise Fail(f"gestart, maar niet bereikbaar: {r.error}")
            g.reload()
            time.sleep(max(POLL, 1))

    def guest(self, job):
        g = job.t
        if not g.reload():
            raise Skip("guest bestaat niet meer")
        self.set(job, node=g.node.name)
        self.cluster.read_members()
        if not g.node.online:
            raise Skip(f"node {g.node.name} is offline")
        if self.mode != "check" and by_itself(self.plan.get("by")) and (since := held().get(g.key)):
            raise Skip(f"teruggezet op {when(since)}, wacht tot je hem vrijgeeft")
        end = time.time() + duration(self.cfg["lock_wait"])
        # Looking only is fine during a backup
        while g.conf.get("lock") and not (self.mode == "check" and g.conf["lock"] == "backup"):
            self.still(job)
            job.seen = time.monotonic()
            self.set(job, phase=f"wacht op {g.conf['lock']}")
            if time.time() > end or self.stop_reason:
                raise Skip(f"vergrendeld door Proxmox ({g.conf['lock']})")
            time.sleep(max(POLL, 1) * 3)
            self.follow(job)
        if self.mode == "agent":
            return self.arrange_agent(job)
        if g.kind == "vm" and not g.agent_on and (g.os == "windows" or not g.ssh):
            what = "" if g.os == "windows" else "Firewall of ander apparaat: werk het bij via de eigen interface. "
            how = ("installeer guest-agent\\qemu-ga-x86_64.msi van de virtio-win-iso" if g.os == "windows"
                   else "apt install qemu-guest-agent")
            raise Skip(f"guest agent staat uit. {what}{'Anders in' if what else 'In'} de VM: {how}. "
                       f"Op {g.node.name}: qm set {g.id} --agent 1, daarna de VM uit en aan")
        self.guest_on(job)

    def look_inside(self, job):
        """A check of a machine that is off: on for a moment and off again. Few at a time, and only when the node has the memory for it."""
        g = job.t
        self.set(job, phase="wacht op zijn beurt")
        job.patience = 4 * 3600
        job.idle = True             # waiting for a lamp: the slot is free for a machine that is on
        with self.lamps:
            job.idle, job.seen = False, time.monotonic()
            self.still(job)
            if self.stop_reason:
                raise Skip("staat uit")
            m = re.search(r"^MemAvailable:\s+(\d+)", g.node.run(["sh", "-c", "grep MemAvailable: /proc/meminfo; echo cpus=$(nproc)"]).out, re.M)
            need = int(re.match(r"\d+", g.conf.get("memory", "512"))[0]) if g.kind == "vm" else 256        # a container only takes what it uses
            if m and int(m[1]) // 1024 - 1024 < need:
                raise Skip("staat uit, en de host heeft nu te weinig vrij geheugen om hem even aan te zetten")
            job.patience = 0
            self.guest_on(job, True)

    def guest_on(self, job, look=False):
        g = job.t
        booted = False
        if g.refresh_status() != "running":
            if not self.cfg["check_stopped" if self.mode == "check" else "start_stopped"] or self.mode == "reboot" or g.status != "stopped":
                raise Skip("staat uit" if g.status == "stopped" else f"status is {g.status}")
            if self.mode == "check" and not look:
                return self.look_inside(job)
            self.set(job, phase="starten")
            job.touched = True
            self.woken(g.key, True)
            r = g.node.run([g.tool, "start", g.key], timeout=300)
            if r.rc != 0 and not self.is_on(g):       # no answer in time is not the same as not started
                self.woken(g.key, False)
                raise Fail(f"starten mislukt: {r.error}")
            booted = True
            self.set(job, booted=True)
        try:
            if booted:
                self.wait_ready(g, 900 if g.os == "windows" else 240)
            self.guest_running(job)
        finally:
            if booted and (job.gone or job.adrift):     # stays in the list: a next run turns it off once nothing is going on there
                self.warn(job, "blijft aan staan, want er kan nog een update lopen")
            elif booted:
                self.set(job, phase="weer uitzetten")
                # Windows finishes updates while shutting down
                wait = 3600 if g.win else 180
                job.patience = wait + 60
                self.follow(job)
                r = g.node.run([g.tool, "shutdown", g.key, "--timeout", str(wait)], timeout=wait + 60)
                self.woken(g.key, False)
                if r.rc != 0:
                    self.warn(job, f"kon niet weer worden uitgezet: {r.error}")

    @staticmethod
    def is_on(g):
        with contextlib.suppress(Fail):
            return g.refresh_status() == "running"
        return False

    def woken(self, key, on):
        """Remembers which machines are on for this run only, so that a next run can turn them off when this one is broken off."""
        with self.os_lock, contextlib.suppress(*(() if on else (OSError,))):       # forgetting may fail: then the next run looks again
            d = {k: v for k, v in noted("gewekt.json").items() if k != key}
            write_atomic(LOGDIR / "gewekt.json", json.dumps({**d, key: {"at": time.time(), "run": self.dir.name}} if on else d))

    def back_to_sleep(self):
        """What an earlier run turned on only to look at it, and never turned off again. Not if somebody turned it on again since."""
        for key, d in noted("gewekt.json").items():
            with contextlib.suppress(Fail, Skip, OSError, ValueError):      # one that does not answer does not keep the others on
                self.sleep_again(key, d)

    def sleep_again(self, key, d):
        g = next((g for g in self.cluster.guests if g.key == key), None)
        if d.get("run") == self.dir.name or (g and not g.node.online):
            return
        if g and g.conf.get("lock"):
            return        # a next time
        if not g or g.refresh_status() != "running":
            self.woken(key, False)
            return
        up = (g.node.api(f"/nodes/{g.node.name}/{'lxc' if g.kind == 'lxc' else 'qemu'}/{g.id}/status/current") or {}).get("uptime", 0)
        if abs(time.time() - float(up) - float(d.get("at") or 0)) > 180:
            self.woken(key, False)
            return
        if g.kind == "vm" and g.os == "windows":
            g.win = True
            g.install_agent()
        if self.parse(g.agent("poll", "0").out)[0].get("state") == "running":     # an update goes on in there: a next time
            return
        r = g.node.run([g.tool, "shutdown", g.key, "--timeout", "180"], timeout=240)
        self.woken(key, False)
        self.log(None, f"{g.name}: weer uitgezet, stond nog aan van een run die is afgebroken" if r.rc == 0 else f"{g.name}: uitzetten mislukt: {r.error}")

    def arrange_agent(self, job):
        """Gets the guest agent of a VM working and then looks right away at what is ready in that machine."""
        g = job.t
        g.refresh_status()
        self.set(job, phase="guest agent nakijken")
        p = agent_plan(g)
        if not p:
            self.set(job, result="uptodate", msg="werkt al")
            return
        self.log(job, p["wat"])
        if p["how"] == "ssh" and g.status == "running":
            self.set(job, phase="guest agent installeren")
            job.touched, job.patience = True, 900
            r = g.exec(["sh", "-c", AGENT_INSTALL], timeout=900)
            self.log(job, r.out + r.err)
            if r.rc:
                raise Fail(f"installeren via SSH mislukt: {r.error}")
        if p["iso"]:
            slot, old = cd_slot(g)
            lent = lent_cds().get(g.key)
            if lent and lent[0] == slot and old.split(",")[0] == lent[2]:      # the virtio CD is still in: remember what was in there first
                old = lent[1]
            r = g.node.run(["qm", "set", g.key, f"--{slot}", f"{p['iso']},media=cdrom"], timeout=120)
            if r.rc:
                raise Fail(f"virtio-cd past niet in het cd-station: {r.error}")
            with self.os_lock:
                write_atomic(LOGDIR / "virtio-cd.json", json.dumps({**lent_cds(), g.key: [slot, old, p["iso"]]}))
            self.log(job, f"{p['iso']} ligt in cd-station {slot}")
        if p["set"]:
            rest = [x for x in g.conf.get("agent", "").split(",") if "=" in x and not x.startswith("enabled=")]
            r = g.node.run(["qm", "set", g.key, "--agent", ",".join(["enabled=1", *rest])], timeout=120)
            if r.rc:
                raise Fail(f"de optie is niet te zetten: {r.error}")
            self.log(job, "optie guest agent staat aan in Proxmox")
        if g.status != "running":
            raise Skip("staat uit")
        if p["uit"] and self.cfg.get("restart_now"):
            # A new device, and so the agent, only appears after really turning off and on; that is exactly what qm reboot does
            self.set(job, phase="uit en weer aan")
            job.touched, job.patience = True, 700
            r = g.node.run(["qm", "reboot", g.key, "--timeout", "300"], timeout=660)
            if r.rc:
                raise Fail(f"de machine sluit zelf niet af, zet hem zelf een keer uit en weer aan: {r.error}")
        elif p["uit"] and p["how"] != "ssh":
            raise Skip("guest agent staat uit. De optie is gezet en werkt zodra de VM uit en weer aan is geweest")
        if p["how"] != "ssh" or p["uit"] and self.cfg.get("restart_now"):
            self.set(job, phase="wacht op guest agent")
            g.reload()
            try:
                self.wait_ready(g, (240 if p["zelf"] else 30) if POLL >= 1 else 2)
            except Fail:
                raise Skip(f"guest agent reageert niet: geef in de machine: {AGENT_LINUX}" if g.os != "windows" else
                           f"guest agent reageert niet: open in Windows op de virtio-cd {AGENT_WINDOWS}" if p["iso"] else "guest agent reageert niet") from None
        self.log(job, "guest agent werkt")
        look = copy.copy(self)
        look.mode = "check"
        self.set(job, look=True)
        look.guest_running(job)

    def return_cd(self, job):
        """The agent works: the virtio CD may leave the CD drive again."""
        g = job.t
        slot, old, iso = lent_cds().get(g.key) or ("", "", "")
        if not slot:
            return
        if g.conf.get(slot, "").split(",")[0] == iso:
            r = g.node.run(["qm", "set", g.key, f"--{slot}", old], timeout=120)
            self.log(job, f"cd-station {slot} teruggezet" if not r.rc else f"virtio-cd zit nog in {slot}: {r.error}")
        with self.os_lock:
            write_atomic(LOGDIR / "virtio-cd.json", json.dumps({k: v for k, v in lent_cds().items() if k != g.key}))

    def recognise(self, g, name):
        """Remembers what really runs on a VM, so linux and windows are right next time."""
        new = [name, g.conf.get("ostype", "")]
        with self.os_lock:
            if g.kind == "vm" and g.os != name:
                try:
                    write_atomic(LOGDIR / "herkend.json", json.dumps({**recognised(), g.key: new}))
                except OSError:         # full disk: next time then
                    pass
                g.os = name

    def guest_running(self, job):
        g = job.t
        self.set(job, phase="verkennen")
        if g.kind == "vm" and (g.os == "windows" or not g.ssh):
            r = g.node.run(["qm", "guest", "cmd", g.key, "get-osinfo"], timeout=30)
            if r.rc != 0:
                raise no_answer(Skip(f"guest agent reageert niet: {r.error}"))
            try:
                info = json.loads(r.out)
            except ValueError:
                info = {}
            info = {k: printable(str(v)) for k, v in info.get("result", info).items()}
            self.return_cd(job)
            osid = info.get("id", "")
            self.set(job, sys=short_os(info.get("pretty-name")))
            if self.mode == "upgrade" and osid not in ("debian", ""):
                raise Skip(f"{info.get('pretty-name') or osid} kan hiermee niet naar een nieuwe hoofdversie, dat kan met Debian 11 en 12")
            if osid == "mswindows":
                g.win = True
                self.recognise(g, "windows")
                self.windows(job)
                return
            if osid in ("haos", "hassos"):
                self.recognise(g, "linux")
                g.ha = HomeAssistant(self, job)
                g.ha.run()
                return
            if osid == "vyos":
                raise Skip(f"{info.get('pretty-name') or osid} werkt zichzelf bij via de eigen interface")
            if osid in NOT_YET:
                raise Skip(f"{info.get('pretty-name') or osid} wordt nog niet ondersteund")
        g.install_agent()
        r = g.agent("probe")
        d, _ = self.parse(r.out)
        if r.rc != 0 or "family" not in d:
            raise no_answer(Fail(f"kan niet zien welk systeem dit is: {r.error}"), r)
        self.recognise(g, "linux")
        job.old = end_of_life(d)
        if d.get("saved", "").isdigit():        # how long ago your own backup script said it was done
            job.saved = int(time.time()) - int(d["saved"])
        self.set(job, sys=short_os(d.get("appliance") or d.get("pretty")) or job.d["sys"])
        if d.get("appliance"):
            raise Skip(f"{d['appliance']} werk je bij via de eigen interface")
        if d.get("family") == "firewall":
            g.fw = True
            if self.mode in ("run", "repair") and not self.own(g).get("firewalls"):
                raise Skip(f"{d.get('pretty')} werkt zichzelf bij via de eigen interface, of zet de instelling firewalls aan")
            if self.mode == "remove":
                raise Skip("niet aangeraakt, want dit is een firewall")
        if g.door and self.mode == "remove":
            raise Skip("het beperkte account mag geen software verwijderen")
        if d.get("family") not in FAMILIES:
            raise Skip(f"{d.get('pretty') or d.get('os') or 'dit systeem'} wordt nog niet ondersteund")

        if self.mode == "upgrade":
            self.upgrade(job, d)
            return
        if self.mode == "reboot":
            self.reboot_only(job)
            return
        if self.mode == "remove":
            snap = self.safety(job)
            self.undo_if_bad(job, snap, self.update(job))
            return
        if self.mode == "check":
            self.safety(job, dry=True)
            self.finish_check(job, self.agent_run(job, "check"))
            return
        if self.mode == "run" and (self.wants_net(g) or self.wants_backup(g) or g.kind == "ext" and ext_old(*self.ext_backup(job))):
            # First see whether there is anything to do: saves a needless snapshot or backup
            c = self.agent_run(job, "check")
            only = str(int(c.get("extra", 0)) - int(c.get("apn", 0)))       # apps have a safety net of their own
            busy = [only, *(c.get(k, "0") for k in ("inst", "autorem", "broken", "ent", "unknown", "agents", "need", "svc", "prune"))]
            if c.get("result") == "ok" and not any(x not in ("0", "") for x in busy) and not (c.get("reboot") == "1" and self.may_reboot(job)):
                self.age(job)
                self.set(job, result="uptodate", msg=self.backup_anyway(job), reboot=c.get("reboot") == "1")
                job.apps = c.get("appr", "")
                self.take_apps(job)
                return
            with job.lock:
                job.d["warnings"].clear()
        snap = self.safety(job)
        if self.cfg["auto_rollback"] and not snap:
            self.warn(job, "vanzelf terugdraaien kan hier niet, er is geen snapshot")
        self.undo_if_bad(job, snap, self.update(job))
        self.take_apps(job)
        self.trim(job)

    def age(self, job):
        if getattr(job, "old", None):
            self.warn(job, job.old)

    def trim(self, job):
        """A container cannot give back space by itself, the host does that."""
        if self.mode == "run" and job.t.kind == "lxc" and self.own(job.t).get("fstrim") and (job.d["updated"] or job.d.get("changed")) and job.d["result"] == "ok":
            self.follow(job)
            self.set(job, phase="vrije ruimte teruggeven")
            job.patience = 960
            r = job.t.node.run(["pct", "fstrim", job.t.key], timeout=900)
            self.log(job, r.out + (f"\npct fstrim lukt hier niet, dat is niet erg: {r.error}" if r.rc else ""))

    def undo_if_bad(self, job, snap, res):
        g = job.t
        if res in ("failed", "unhealthy") and snap and self.cfg["auto_rollback"] and job.d.get("changed") and not job.gone:
            self.set(job, phase="terugdraaien")
            job.patience = 1800
            why = job.d["msg"] if res == "failed" else "; ".join(job.d["warnings"][-2:]) or job.d["msg"]
            do_rollback(g, snap)
            self.set(job, result="rolledback", msg=f"teruggedraaid: {why}", updated=0, reboot=False)
            with contextlib.suppress(OSError, ValueError):      # nothing has changed any more
                f = self.dir / "packs" / f"{g.key}.json"
                write_atomic(f, json.dumps({**json.loads(f.read_text()), "done": []}, separators=(",", ":"), ensure_ascii=False))
            was_restored(self.cfg, g.key)

    def step(self, job, again=False):
        """Update once and restart if needed. Returns (result, text, restart?).
        again: after a restart, when repairs are done and it is about the updates that only show up now."""
        try:
            d = self.agent_run(job, self.mode if self.mode == "remove" or self.mode == "repair" and not again else "update")
        except Fail as e:
            self.set(job, changed=False)    # unknown what is running now: never roll back automatically
            job.unsure = job.touched
            return "failed", str(e), False
        res = d.get("result", "failed")
        if res != "failed" and d.get("health") == "bad":
            res = "unhealthy"
        job.placed = set(d.get("doneids", "").split())
        if "left" in d:
            self.set(job, left=0)
        job.apps = d.get("appr", "")
        self.set(job, updated=job.d["updated"] + int(d.get("updated", 0)),
                 autoremoved=int(d.get("autoremoved", 0)), reboot=d.get("reboot") == "1",
                 removed=d.get("removed", "").split(), upremoved=d.get("upremoved", "").split(),
                 agents=job.d["agents"] + d.get("agents", "").split(),
                 changed=job.d.get("changed") or d.get("changed") == "1", docker=self.docker(d) or job.d["docker"])
        # An update that Windows refuses does not hold up the restart for the ones that did work
        only = d.get("only") == "1" and not self.cfg["auto_rollback"]
        must = d.get("mustboot") == "1"      # a firewall is only half updated until then
        idle = res == "uptodate" and job.fresh      # nothing done since the last restart: another one will not clear it either
        if (res in ("ok", "uptodate") or only) and not idle and job.d["reboot"] and (must or self.may_reboot(job)):
            if must:
                return self.reboot(job) or self.firewall_done(job) or res, d.get("msg", ""), True
            if self.in_use(job):
                return res if only else "ok", f"{d['msg']}, {job.d['hold']}" if d.get("msg") else job.d["hold"], False
            return self.reboot(job) or res, d.get("msg", ""), True
        return res, d.get("msg", ""), False

    def routes(self, g):
        """Does this machine have a way out? None when there is no way to tell."""
        r = g.exec(["sh", "-c", "command -v ip >/dev/null && { ip -4 route show default; ip -6 route show default; echo eof; }"], timeout=30)
        return "default" in r.out if r.rc == 0 and "eof" in r.out else None

    def upgrade(self, job, d):
        """Debian to the next major version. First calculated without touching anything, then behind a snapshot or backup, and only good after a restart."""
        g, ver = job.t, d.get("ver", "")
        new = DEBIAN_NEXT.get(ver) if d.get("os") == "debian" else None
        if not new:
            raise Skip(f"{d.get('pretty') or 'dit systeem'} kan hiermee niet naar een nieuwe hoofdversie, dat kan met Debian 11 en 12")
        if g.kind not in ("lxc", "vm"):
            raise Skip("alleen mogelijk met een snapshot of backup van Proxmox als vangnet")
        if g.kind == "lxc":     # an older Proxmox refuses to start a container it does not know
            r = g.node.run(["sh", "-c", "cat /usr/share/perl5/PVE/LXC/Setup/Debian.pm"], timeout=30)
            m = re.search(r"unsupported debian version.*?<=\s*(\d+)", r.out, re.S)
            if m and int(m[1]) < new:
                raise Skip(f"Proxmox op {g.node.name} kan een container met Debian {new} nog niet starten, werk eerst de host bij")
        c = self.agent_run(job, "uplook")
        if c.get("result") != "ok":
            raise Skip(f"kan nu niet naar Debian {new}: {c.get('msg')}")
        with job.lock:
            job.d["warnings"].clear()
        snap, why = self.snapshot(job)
        if not snap:
            self.cluster.load_backups(g.node)
            self.vzdump(job, why)
        way = self.routes(g)
        try:
            d = self.agent_run(job, "upgrade")
        except Fail as e:       # it may still be busy: never go back on a guess
            self.set(job, result="failed", msg=str(e), changed=False)
            job.unsure = job.touched
            self.warn(job, f"kijk de machine na, de snapshot {snap} staat klaar" if snap else "kijk de machine na, de backup van zojuist staat klaar")
            return
        res, said = d.get("result", "failed"), d.get("msg", "")
        self.set(job, updated=int(d.get("updated", 0)), upremoved=d.get("upremoved", "").split(), changed=d.get("changed") == "1")
        if res == "ok":
            said = f"van Debian {new - 1} naar {new}, {d.get('updated')} pakketten"
            self.set(job, sys=f"Debian {new}")
            try:
                res = self.reboot(job) or res
                if way and self.routes(g) is False:
                    self.warn(job, "na de upgrade is er geen netwerk meer")
                    res = "unhealthy"
            except Fail as e:
                res, said = "failed", f"komt na de upgrade niet meer goed op: {e}"
        self.set(job, result=res, msg=said)
        if res in ("failed", "unhealthy") and snap and job.d["changed"] and not job.gone:
            why = said if res == "failed" else "; ".join(job.d["warnings"][-2:]) or said
            self.app_back(job, snap)
            self.set(job, result="rolledback", msg=f"teruggezet, alles draait weer als ervoor: {why}", updated=0, reboot=False, sys=f"Debian {new - 1}")
            with contextlib.suppress(OSError, ValueError):
                f = self.packs_file(job)
                write_atomic(f, json.dumps({**json.loads(f.read_text()), "done": []}, separators=(",", ":"), ensure_ascii=False))
        elif res in ("failed", "unhealthy") and not snap:
            self.warn(job, f"terugzetten kan hier niet vanzelf, wel met: nightshift rollback {g.key} --from-backup")
        elif snap:
            self.warn(job, f"kijk de machine na. Toch terug? nightshift rollback {g.key}")

    def firewall_done(self, job):
        """pfSense installs the second half while it starts: only good once it says itself that nothing is left."""
        end = time.time() + (1200 if POLL >= 1 else 3)
        self.set(job, phase="nacontrole")
        job.patience = 1500
        while True:
            try:
                d = self.agent_run(job, "check")
                if d.get("result") == "ok" and d.get("inst") == "0":
                    return None
                why = d.get("msg", "")
            except Fail as e:
                why = str(e)
            if time.time() >= end:
                self.warn(job, f"na de herstart is de firewall nog niet klaar: {why}")
                return "unhealthy"
            time.sleep(min(30, POLL * 15))

    def may_reboot(self, job):
        return self.cfg["reboot"] == "if-needed" and self.mode != "remove" and job.t.kind != "host"

    def update(self, job):
        res, msg, _ = self.step(job)
        if self.mode == "run":
            self.age(job)
        self.set(job, result=res, msg=msg)
        return res

    def windows(self, job):
        g = job.t
        g.install_agent()
        r = g.agent("probe")
        d, _ = self.parse(r.out)
        self.set(job, sys=short_os(d.get("pretty")) or job.d["sys"])
        job.os_name, job.os_build = d.get("pretty", ""), d.get("ver", "")
        if d.get("family") == "oud":
            raise Skip(f"{d.get('pretty', 'deze Windows-versie')} is te oud (minimaal Windows 8 of Server 2012)")
        if d.get("family") != "windows":
            raise no_answer(Fail(f"de agent werkt niet in Windows: {r.error}"), r)
        job.old = end_of_life(d)
        if self.mode == "reboot":
            self.reboot_only(job)
            return
        if self.mode == "remove":
            snap = self.safety(job)
            self.undo_if_bad(job, snap, self.update(job))
            return
        if self.mode == "check":
            self.safety(job, dry=True)
        c = self.agent_run(job, "check")
        if self.mode == "check":
            self.finish_check(job, c)
            return
        gone = c.get("agents", "").split()      # also when Windows Update itself does not work
        # On a network error repair looks further: clock, proxy, services
        if c.get("fatal") and not gone and not (self.mode == "repair" and c.get("net")):
            raise Fail(c.get("msg", "Windows Update werkt niet"))
        good = c.get("result") == "ok"
        inst, defs = int(c.get("inst", 0)), int(c.get("defs", 0))
        self.set(job, reboot=c.get("reboot") == "1")
        if self.mode == "run" and good:
            if c.get("prereboot") and not self.may_reboot(job):
                raise Skip("moet eerst herstarten om eerdere updates af te maken: herstart zelf of gebruik --reboot")
            if not inst and not defs and not gone and not (job.d["reboot"] and self.may_reboot(job)):
                self.age(job)
                self.set(job, result="uptodate", msg=self.backup_anyway(job))
                return
        with job.lock:
            job.d["warnings"].clear()
        if self.mode == "run" and good and not inst and not gone and not job.d["reboot"]:
            snap = None     # only virus definitions, no safety net needed for those
            self.set(job, net="niet nodig")
        else:
            snap = self.safety(job)
        res = None
        if self.mode in ("run", "repair") and job.d["reboot"] and self.may_reboot(job):
            if self.in_use(job):
                raise Skip("Windows moet eerst herstarten, maar er werkt nog iemand")
            res = self.reboot(job, first=True)
        msg = "problemen na de herstart"
        rounds = 0
        while not res:
            rounds += 1
            res, msg, restarted = self.step(job, again=rounds > 1)
            if restarted:
                with job.lock:      # the restart solved this
                    job.d["warnings"] = [w for w in job.d["warnings"] if "moet eerst herstarten" not in w]
            if self.mode not in ("run", "repair") or not restarted or res not in ("ok", "uptodate") or rounds >= 4:
                break
            # After a restart Windows often only then offers the next updates
            c = self.agent_run(job, "check")
            if c.get("result") != "ok" or not int(c.get("inst", 0)):
                break
            undone = job.placed & set(c.get("todoids", "").split())
            if undone:
                res, msg = "unhealthy", "Windows draait een update bij de herstart weer terug"
                self.warn(job, f"{len(undone)} update(s) door Windows teruggedraaid bij de herstart, zie Windows Update op de machine")
                self.set(job, updated=max(0, job.d["updated"] - len(undone)))
                break
            res = None
        if self.mode == "run" and res in ("ok", "uptodate"):
            self.age(job)
            n, gone = job.d["updated"], join_names(job.d["agents"])
            res, msg = ("ok", f"{n} updates") if n or gone else ("uptodate", "al bijgewerkt")
            msg += (f", {gone} verwijderd" if gone else "") + (f", {job.d['hold']}" if job.d["hold"] else "")
        elif self.mode == "repair" and res == "ok" and job.d["updated"]:
            msg = f"{job.d['updated']} updates"
        self.set(job, result=res, msg=msg)
        self.undo_if_bad(job, snap, res)

    def reboot_only(self, job):
        r = job.t.agent("prereboot", f"role={job.t.kind}", timeout=120)
        d, _ = self.parse(r.out)
        if d.get("busy"):
            raise Skip("er wordt in deze machine nog iets geïnstalleerd, daarom nu niet herstart")
        if "ready" not in d:
            raise no_answer(Fail(f"controle voor de herstart mislukt, niet herstart: {r.error}"), r)
        if not d.get("reboot") and not self.cfg["always"] and job.t.key not in self.cfg.get("also", ()):
            self.set(job, result="uptodate", msg="herstart is niet nodig")
            return
        if by_itself(self.plan.get("by")) and self.in_use(job):      # whoever clicks restart wants it now
            self.set(job, result="ok", msg=job.d["hold"], reboot=True)
            return
        begin = time.time()
        res = self.reboot(job)
        self.set(job, result=res or "ok", msg="herstart, maar niet alles draait weer, zie LET OP" if res
                 else f"herstart en gecontroleerd in {clock(time.time() - begin)}")

    def users(self, job):
        """How many people are working on this machine now; 0 when there is no way to tell."""
        r = job.t.agent("users", timeout=60)
        m = re.search(r"^users=(\d+)", r.out, re.M)
        if not m:
            self.log(job, "niet te zien of er iemand is aangemeld, dat houdt de herstart niet tegen")
        return int(m[1]) if m else 0

    def in_use(self, job):
        """Waits with the restart while someone is working. True: someone still is, so do not restart now."""
        if not self.own(job.t).get("wait_users", self.cfg.get("wait_users")) or job.t.kind == "host":
            return False
        n = self.users(job)
        end = time.time() + duration(self.cfg["wait_users_max"])
        end = min(end, self.until) if self.until else end
        if n:
            self.set(job, phase="wacht met herstarten, er werkt nog iemand")
            job.idle = True             # the slot is free for another
        while n and time.time() < end and not self.stop_reason and not job.gone:
            job.seen = time.monotonic()      # waiting is not silence
            time.sleep(30 * min(POLL, 1))
            n = self.users(job)
        job.idle, job.seen = False, time.monotonic()
        if n:
            self.set(job, hold="herstart nodig, er werkt nog iemand" if n == 1 else f"herstart nodig, er werken nog {n} mensen")
        return bool(n)

    def reboot(self, job, first=False):
        """Restarts and checks. Returns 'unhealthy' on problems, otherwise None."""
        t = job.t
        self.still(job)
        self.set(job, phase="herstarten")
        for _ in range(4):
            r = t.agent("bootid")
            old = r.out.strip() if r.rc == 0 else ""
            if old.strip("-"):
                break
            time.sleep(POLL * 3)
            self.follow(job)
        else:
            raise no_answer(Fail(f"niet herstart, want de machine geeft geen antwoord: {r.error}"), r)
        job.touched, away = True, time.time()

        def ask():
            if t.win:
                return t.agent("reboot")
            return t.restart()
        if t.ha:
            t.ha.reboot()
        else:
            r = ask()
            if t.win and r.rc and r.rc not in (124, 255):
                raise Fail(f"Windows weigert de herstart: {r.error}")
        # Windows may restart one extra time while processing updates
        limit, settle = (5400, 60 if POLL >= 1 else 0.3) if t.win else (600, 0)
        job.patience = limit + 900
        end, seen, since = time.time() + limit, "", 0.0
        nudge = time.time() + (60 if POLL >= 1 else 1)
        again = time.time() + 180 * min(POLL, 1)
        while time.time() < end:
            time.sleep(max(POLL, 1) * 2)
            r = t.agent("bootid", timeout=60 if t.win else 15)
            now = r.out.strip() if r.rc == 0 else ""
            if not now and time.time() > nudge and t.kind != "host":
                nudge = time.time() + 60
                self.follow(job)
                if t.tool and t.node.run([t.tool, "status", t.key]).out.split()[-1:] == ["stopped"]:
                    self.log(job, "machine is uit gebleven, aanzetten")
                    t.node.run([t.tool, "start", t.key], timeout=300)
            if now and now == old and time.time() > again and not t.ha:     # still simply running: the command was lost on the way
                again = time.time() + 300 * min(POLL, 1)
                self.log(job, "de herstart is niet begonnen, nog een keer vragen")
                ask()
            if now != seen:
                seen, since = now, time.time()
            if now not in ("", old) and time.time() - since >= settle:
                self.set(job, down=round(job.d["down"] + since - away))
                break
        else:
            self.warn(job, f"na de herstart {limit // 60} minuten niet teruggekomen")
            return "unhealthy"
        self.set(job, reboot=False)
        job.fresh = True
        if first:
            return None     # no baseline to compare with yet
        # Services with a delayed start only come up after a few minutes in Windows
        end = time.time() + ((600 if t.win or t.ha else 180) if POLL >= 1 else 0)
        while True:
            d, warns = self.parse(t.agent("health", timeout=120).out)
            if d.get("health") == "ok":
                return None
            if time.time() >= end:
                break
            time.sleep(20)
        for w in warns or ["controle na de herstart gaf geen antwoord"]:
            self.warn(job, w)
        return "unhealthy"

    @staticmethod
    def docker(d):
        """What the agent saw about Docker: number of containers and which have a newer version."""
        if not d.get("dkn", "").isdigit():
            return None
        return {"n": int(d["dkn"]), "new": d.get("dknew", "").split()[:100], "solo": d.get("dksolo", "").split()[:100],
                "unknown": int(d["dkunk"]) if d.get("dkunk", "").isdigit() else 0,
                "rest": [dict(zip(("n", "img", "p", "ref"), x.split("|"))) for x in d.get("dkrest", "").split(";") if x.count("|") == 3]}

    def finish_check(self, job, d):
        defs = int(d.get("defs", 0))
        if job.t.win and defs and d.get("result") == "ok":
            n = int(d.get("inst", 0))
            d["msg"] = f"{n} updates en {defs}x virusdefinities" if n else "alleen virusdefinities"
        inst = int(d.get("inst", 0)) + int(d.get("defs", 0)) + int(d.get("extra", 0))
        agents = d.get("agents", "").split()
        if job.t.win and agents and d.get("result") == "ok":
            d["msg"] += f", {join_names(agents)} te verwijderen"
        self.age(job)
        num = lambda k: int(d[k]) if d.get(k, "").isdigit() else 0
        self.set(job, result="failed" if d.get("result") == "failed" else ("ok" if inst or agents else "uptodate"),
                 agents=agents, docker=self.docker(d), apps=num("apn"),
                 msg=d.get("msg", ""), updated=inst, sec=num("sec"), later=num("later"), left=num("left"), reboot=d.get("reboot") == "1",
                 removed=d.get("removed", "").split(), upremoved=d.get("upremoved", "").split())

    # -- a host
    def host(self, job):
        t = job.t
        self.cluster.read_members()
        if not t.node.online:
            raise Skip("node is offline")
        if not self.cluster.quorate:
            raise Skip("cluster heeft geen quorum")
        if self.mode == "run" and self.own(t).get("security_only"):
            raise Skip("Proxmox kent geen aparte beveiligingsupdates: werk deze host gewoon bij")
        t.install_agent()
        d, _ = self.parse(t.agent("probe").out)
        job.old = end_of_life(d, host=True)
        self.set(job, net="/etc bewaard" if self.mode == "run" else "")
        if self.mode == "check":
            self.set(job, net="")
            self.finish_check(job, self.agent_run(job, "check"))
            return
        self.update(job)
        end = time.time() + (180 if POLL >= 1 else 3)
        while True:     # pve-cluster may have just restarted
            if self.cluster.read_members() and self.cluster.quorate and t.node.online:
                break
            if time.time() > end:
                self.warn(job, "cluster heeft na deze update geen quorum" if t.node.online
                          else "deze host is na de update niet meer in het cluster te zien")
                self.set(job, result="unhealthy")
                break
            time.sleep(3)

    def too_many(self):
        """How much may go wrong. On a large cluster 5% of the machines counts; with --max-failures exactly that number counts."""
        n = self.cfg["max_failures"]
        return n if self.cfg.get("max_exact") else max(n, len(self.jobs) * 5 // 100)

    # -- test group
    def wave(self, jobs):
        """After the machines tagged canary: who still has to wait? Per system, because Windows has its own updates."""
        days = self.cfg.get("test_days", 0)
        if self.mode != "run" or not days or self.cfg.get("security_only") or self.plan.get("round"):    # the patch round watches its own waves
            return []
        try:
            old = json.loads((LOGDIR / "testgroep.json").read_text())
            old = old if isinstance(old, dict) else {}
        except (OSError, ValueError):
            old = {}
        now, fresh, late = time.time(), 20 * 3600, []
        family = lambda t: "windows" if t.os == "windows" else "linux"
        for fam in ("linux", "windows"):
            if not any("canary" in g.tags and not g.template and family(g) == fam for g in self.cluster.guests):
                continue
            w = old.get(fam) or {}
            went = [j for j in self.jobs if "canary" in j.t.tags and family(j.t) == fam and j.d["result"] not in (None, "skipped")]
            bad = [j.t.name for j in went if j.d["result"] in ("failed", "unhealthy", "rolledback")]
            if went and (not w or w.get("bad") or (w.get("open") and now - w["open"] > fresh)):
                w = {"start": now}
            if went:
                w["bad"] = bad
            tried = [j for j in self.jobs if "canary" in j.t.tags and family(j.t) == fam]
            stay = [] if went else [j.t.name for j in tried if j.d["result"] == "skipped"]
            opened = w.get("open") and now - w["open"] <= fresh
            ready = w.get("start") and now - w["start"] >= days * 86400 - 7200
            mine = [j for j in jobs if family(j.t) == fam and j.t.key not in self.plan.get("named", [])]
            if w.get("bad"):
                why = f"wacht op de testgroep: {join_names(w['bad'])} ging mis"
            elif not w.get("start") or (w.get("open") and not opened):
                why = f"wacht op de testgroep: {join_names(stay)} deed niet mee" if stay else "wacht op de testgroep, die is nog niet bijgewerkt"
            elif not (opened or ready):
                why = f"wacht op de testgroep tot {time.strftime('%d-%m', time.localtime(w['start'] + days * 86400))}"
            else:
                why = ""
                if mine and not opened:
                    w["open"] = now
            old[fam] = w
            late += [(j, why) for j in mine if why]
        try:
            write_atomic(LOGDIR / "testgroep.json", json.dumps(old))
        except OSError:
            pass
        for j, why in late:
            self.set(j, result="skipped", msg=why, phase="klaar")
        return [j for j, _ in late]

    # -- planning
    def run_job(self, job):
        """True: did not answer and may try again later."""
        self.set(job, start=job.d["start"] or time.time(), phase="starten")
        try:
            (self.host if job.t.kind == "host" else self.guest)(job)
        except (Skip, Fail) as e:
            res, msg = "skipped" if isinstance(e, Skip) else "failed", str(e)
            if e.again and not job.touched:
                job.tries += 1
                most = self.cfg["retries"]
                if job.tries <= most and not self.stop_reason and not job.gone:
                    job.outcome = (res, msg)
                    job.later = time.time() + 10 * job.tries * min(POLL, 1)
                    self.log(job, msg)
                    self.set(job, phase=f"opnieuw proberen, {job.tries} van {most}")
                    return True
                if job.tries > 1:
                    msg += f" ({job.tries}x geprobeerd)"
            self.set(job, result=res, msg=msg)
        except Exception as e:  # an error at one guest must not touch the rest
            self.log(job, traceback.format_exc())
            self.set(job, result="failed", msg=f"interne fout: {e}")
        if self.mode == "run" and job.d["result"] in ("ok", "uptodate") and job.t.key in held():    # someone chose this by hand and it went well
            with contextlib.suppress(OSError):
                hold_back(lambda d: d.pop(job.t.key, None))
        self.set(job, end=time.time(), phase="klaar", stalled=False)
        self.log(job, f"resultaat: {job.d['result']} {job.d['msg']}")
        return False

    def phase(self, jobs, parallel, canary=False):
        waiting, active = list(jobs), []

        def groups(j):
            return set() if self.mode == "check" else j.group       # looking only may happen at the same time
        both = self.mode in ("reboot", "agent") or self.cfg["reboot"] == "if-needed"      # if one goes wrong, the other stays on

        def off(a):
            """Why the other one of a pair has to stay as it is, or nothing. A failure that changed nothing is no reason."""
            res = a.d["result"]
            if a.gone:
                return "hangt"
            if both and res in ("failed", "unhealthy"):
                return "kwam niet goed terug"
            if self.mode not in ("run", "remove", "upgrade"):
                return ""
            if res == "failed":
                return "is niet goed bijgewerkt" if a.unsure or a.d.get("changed") else ""
            return {"unhealthy": "draait niet goed", "rolledback": "is teruggezet"}.get(res, "")

        def silent(j, times=1):
            """No progress for too long already?"""
            limit = duration(self.cfg["stall"])
            limit = (min(limit, 300) if self.mode == "check" else limit) * (2 if j.t.win else 1)
            return time.monotonic() - j.seen > max(times * limit, j.patience)

        def judge(job):
            bad = [j for j in self.jobs if j.d["result"] in ("failed", "unhealthy", "rolledback")]
            if self.mode in ("run", "reboot", "remove", "upgrade") and job in bad:
                if canary:
                    self.stop_reason = self.stop_reason or f"canary {job.t.name} ging mis"
                elif job.t.kind == "host":
                    self.stop_reason = self.stop_reason or f"host {job.t.name} ging mis, volgende hosts niet aangeraakt"
                elif len(bad) >= self.too_many():
                    self.stop_reason = self.stop_reason or f"{len(bad)} mislukkingen"

        def wrap(job):
            again = self.run_job(job)
            with self.cond:
                if not job.gone:
                    active.remove(job)
                    if again:       # at the back, unless the order matters
                        waiting.insert(0 if parallel == 0 else len(waiting), job)
                    else:
                        judge(job)
                self.cond.notify_all()

        with self.cond:
            while waiting or active:
                self.check_stop()
                hung = []
                for a in active:
                    if silent(a):
                        hung.append(a)
                    if a.d["stalled"] != silent(a):
                        self.set(a, stalled=silent(a))
                        self.log(a, "geen voortgang meer, plek vrijgegeven" if a.d["stalled"] else "gaat weer verder")
                trouble = len(hung) + sum(j.d["result"] in ("failed", "unhealthy", "rolledback") for j in self.jobs)
                if hung and self.mode != "check" and trouble >= self.too_many():
                    self.stop_reason = self.stop_reason or f"{trouble} machines hangen of zijn mislukt"
                if self.stop_reason:
                    for j in waiting:
                        res, msg = j.outcome or ("skipped", f"run gestopt: {self.stop_reason}")
                        self.set(j, result=res, msg=msg, phase="klaar", end=j.outcome and time.time())
                    waiting.clear()
                for j in list(waiting):
                    twin = next((a for a in self.jobs if a is not j and a not in active and groups(a) & groups(j) and off(a)), None)
                    if twin:
                        waiting.remove(j)
                        self.set(j, result="skipped", phase="klaar", msg=f"niet aangeraakt, want {twin.t.name} {off(twin)}")
                        continue
                    if j.later > time.time():
                        if parallel == 0:
                            break
                        continue
                    same = sum(a.t.node.name == j.t.node.name for a in active if a not in hung and not a.idle)
                    total_ok = parallel > 0 or not active
                    if total_ok and same < max(parallel, 1) and not any(groups(a) & groups(j) for a in active):
                        waiting.remove(j)
                        active.append(j)
                        j.seen = time.monotonic()    # waiting time does not count as silence
                        threading.Thread(target=wrap, args=(j,), daemon=True).start()
                if active and all(silent(a, 2) for a in active):
                    # Nothing can start any more and nothing is moving: do not keep waiting for hours
                    for a in list(active):
                        idle = round(time.monotonic() - a.seen)
                        idle = f"{idle} seconden" if idle < 120 else f"{round(idle / 60)} minuten"
                        self.set(a, result="failed", end=time.time(), stalled=False,
                                 msg=f"hangt: al {idle} geen voortgang bij '{a.d['phase']}'. "
                                     "Kijk op de machine zelf, daar loopt het mogelijk nog")
                        self.log(a, "opgegeven, de machine hangt")
                        a.gone = True
                        active.remove(a)
                        judge(a)
                    continue
                if waiting or active:
                    self.cond.wait(1)

    def main(self):
        saver = threading.Thread(target=self.save_loop, daemon=True)
        saver.start()
        try:
            guests = [j for j in self.jobs if j.t.kind != "host"]
            prune_logs(duration(self.cfg["log_keep"]), self.dir)
            hosts = sorted((j for j in self.jobs if j.t.kind == "host"), key=lambda j: j.t.node.local)
            canary = [j for j in guests if "canary" in j.t.tags] if self.mode in ("run", "reboot", "remove") else []
            last = [j for j in guests if "last" in j.t.tags and j not in canary]
            rest = [j for j in guests if j not in canary and j not in last]
            n = self.cfg["parallel"]
            for g in [g for g in self.cluster.guests if g.key in lent_power() and g.node.online]:       # from a run that was broken off
                self.give_back(g, lambda s, g=g: self.log(None, f"{g.name}: {s}"))
            with contextlib.suppress(Fail, Skip, OSError, ValueError):
                self.back_to_sleep()
            if self.mode == "check":
                self.phase(guests + hosts, self.cfg["parallel_check"])
            else:
                self.phase(canary, n, canary=True)
                late = self.wave(rest + last)
                rest, last = ([j for j in x if j not in late] for x in (rest, last))
                self.phase(rest, n)
                self.phase(last, 0)      # 0 = one at a time in the whole cluster
                self.phase(hosts, 0)     # own node last
                if self.mode == "run":
                    prune_snapshots(self.cluster, duration(self.cfg["snapshot_keep"]), lambda s: self.log(None, s))
        except Exception as e:      # say so, never look like a run in which all went well
            self.log(None, traceback.format_exc())
            self.stop_reason = self.stop_reason or f"interne fout: {e}"
            for j in self.jobs:
                if not j.d["result"]:
                    self.set(j, phase="klaar", end=j.d["start"] and time.time(), **({"result": "failed", "msg": f"interne fout: {e}"} if j.d["start"] else {"result": "skipped", "msg": f"run gestopt: {self.stop_reason}"}))
        finally:
            self.done = True
            self.dirty.set()
            saver.join(2)
            st = self.state()
            try:
                write_atomic(self.dir / "report.txt", report(st, color=False) + "\n")
            except Exception as e:      # the lock has to go no matter what
                self.log(None, f"rapport maken mislukt: {e}")
            ClusterLock.release(self.run)
            try:
                write_atomic(self.dir / "state.json", json.dumps(st))
            except OSError as e:        # the message still has to go out
                self.log(None, f"status bewaren mislukt: {e}")
        bad = str(st["stop"] or "").startswith("interne fout") or any(j["result"] in ("failed", "unhealthy", "rolledback") or self.mode != "check" and stuck(j) for j in st["jobs"])
        if not self.plan.get("round") and {"run": self.mode in ("run", "reboot", "remove", "upgrade"), "problems": bad, "all": True}[self.cfg.get("notify_when", "run")]:
            try:
                notify(self.cfg["notify"], st)
            except Exception as e:
                self.log(None, f"melding versturen mislukt: {e}")


def prune_logs(keep, current=None):
    for d in LOGDIR.glob("20*-*"):
        with contextlib.suppress(OSError):      # another clean-up may be going on
            if d.is_dir() and d != current and time.time() - d.stat().st_mtime > keep:
                shutil.rmtree(d, ignore_errors=True)


def notify(dest, st, text=None, head="Geplande run is niet begonnen"):
    """Sends the report of a run, or with text: a single message."""
    if not dest:
        return
    if text is None:
        send_mail(dest, run_mail(st), st)
        return
    send_mail(dest, {"cluster": cluster_name(), "title": "Planning", "when": "", "head": head, "lead": text, "nodes": [], "stats": [],
                     "steps": None, "attention": [], "changes": [], "notes": [], "next": None, "url": web_url(), "bad": 1}, st)


# ------------------------------------------------------------------ screen and report
C = {"red": "31", "green": "32", "yellow": "33", "blue": "36", "dim": "2", "bold": "1", "head": "1;36"}
LOOK = {  # result -> (sign, colour, text)
    "ok": ("✔", "green", "klaar"), "uptodate": ("✔", "green", "up-to-date"),
    "unhealthy": ("!", "yellow", "controleren"), "failed": ("✘", "red", "mislukt"),
    "rolledback": ("↶", "yellow", "teruggedraaid"), "skipped": ("–", "dim", "overgeslagen")}
OLD_BACKUP = 8 * 86400      # older than this stands out, even with only a weekly backup
# Messages: (pattern, short text in the table, heading in the report, detail per machine). Most important first.
NOTES = [(re.compile(p), short, title, detail) for p, short, title, detail in (
    (r"^service omgevallen[^:]*: (.*)", "gestopt: {1}", "Service omgevallen", "{1}"),
    (r"^poort luistert niet meer[^:]*: (.*)", "poort dicht: {1}", "Poort luistert niet meer", "{1}"),
    (r"^service (\S+) draait niet", "{1} draait niet", "Service draait niet", "{1}"),
    (r"^(apt/dpkg|apk) is kapot, vanzelf", "{1} is kapot", "Pakketbeheer is kapot, vanzelf repareren staat uit", "{1}"),
    (r"^bestandsconflict", "pakketconflict", "Conflict tussen pakketten, vanzelf oplossen staat uit", ""),
    (r"vanzelf repareren staat uit", "Windows Update kapot", "Windows Update is kapot, vanzelf repareren staat uit", "{0}"),
    (r"^vervolg: (.*)", "vervolg nodig", "Vanzelf repareren lukte niet, dit is de volgende stap", "{1}"),
    (r"^beschadigd in Windows: (.*)", "Windows beschadigd", "Beschadigde onderdelen van Windows", "{1}"),
    (r"^DISM kon het Windows-onderdelenarchief niet herstellen \((.*)\)", "Windows beschadigd", "DISM kon Windows niet herstellen", "{1}"),
    (r"^er staat nog een herstart open", "eerst herstarten", "Eerst herstarten, daarna nog eens Repareren", ""),
    (r"^repareren hielp deze week al niet", "kies Repareren", "Repareren hielp deze week al niet en is niet herhaald", ""),
    (r"^deze VM heeft geen cd-station", "geen cd-station", "Geen cd-station voor een Windows-ISO", "voeg er een toe, zet de VM uit en aan en kies Repareren"),
    (r"^niet geinstalleerd \((.*\))\): (.*)", "update mislukt", "Update niet geïnstalleerd", "{2}: {1}"),
    (r"^Docker-project (.*) niet bijgewerkt, alles draait nog.*?: (.*)", "Docker niet bijgewerkt", "Docker-project niet bijgewerkt, de vorige versie draait nog", "{1}: {2}"),
    (r"^Docker-container (\S+) hoort bij project '?([^' ]+)'?,.*? service '(.*?)' .*", "{1} niet meer in compose", "Container staat niet meer in het compose-bestand",
     "{1} (project {2}): niet meer nodig? docker rm -f {1}"),
    (r"^de eigen opdracht (.*)", "eigen opdracht mislukt", "Eigen opdracht gaf een fout", "{1}"),
    (r"^nog maar (.*?) vrij", "nog {1} vrij", "Weinig ruimte op de schijf", "{0}"),
    (r"^(\S+) is beschermd", "{1} is beschermd", "Beschermd, wordt niet verwijderd", "{1}"),
    (r"^(\S+) niet verwijderd, want[^:]*: (.*)", "{1} niet verwijderd", "Niet verwijderd, want dan verdwijnt er meer", "{1}: {2}"),
    (r"^(\S+) kon niet worden (verwijderd|geinstalleerd)(.*)", "{1} niet {2}", "Software verwijderen of installeren mislukt", "{0}"),
    (r"^(\S+) niet geinstalleerd, zie", "{1} niet geïnstalleerd", "Installeren zou iets anders verwijderen", "{1}"),
    (r"^ontbreekt[^:]*: (.*)", "{1} ontbreekt", "Software die er hoort te staan, ontbreekt", "{0}"),
    (r"^apt/dpkg is kapot", "apt is kapot", "apt/dpkg is kapot: 'run' of 'repair' probeert dit te herstellen", ""),
    (r"^apk is kapot", "apk is kapot", "apk is kapot: 'run' of 'repair' probeert dit te herstellen", ""),
    (r"^kapotte pakketten gerepareerd", "apk gerepareerd", "Pakketten waren kapot en zijn gerepareerd met apk fix", ""),
    (r"^Alpine draait hier vanuit", "draait vanuit geheugen", "Draait vanuit het geheugen: updates zijn na een herstart weg", ""),
    (r"^Windows Update (?:was defect|hersteld) .*?(0x\w+).*?: (.*)", "Windows Update gerepareerd", "Windows Update was kapot en is gerepareerd", "{1}: {2}"),
    (r"^al geprobeerd: (.*)", "", "Al geprobeerd om Windows te repareren", "{1}"),
    (r"^kapotte apt/dpkg-toestand", "apt gerepareerd", "apt/dpkg was kapot en is gerepareerd", ""),
    (r"^deze versie \((.*)\) krijgt geen", "OS te oud", "Krijgt geen beveiligingsupdates meer: plan een upgrade", "{1}"),
    (r"^sleutel van repo[^:]*: (.*)", "repo-sleutel verlopen", "Sleutel van een repo ontbreekt of is verlopen", "{1}"),
    (r"^sleutel van (\S+) vernieuwd", "repo-sleutel vernieuwd", "Sleutel van een repo is vernieuwd", "{1}"),
    (r"^repo bestaat niet[^:]*: (.*)", "repo bestaat niet", "Repo bestaat niet meer", "{1}"),
    (r"^repo niet bereikbaar: (.*)", "repo onbereikbaar", "Repo niet bereikbaar", "{1}"),
    (r"enterprise-repo", "enterprise-repo", "Proxmox enterprise-repo", "{0}"),
    (r"^repository (\S+) (.*bestaat niet meer.*)", "repo bestaat niet meer", "Repository die niet meer bestaat", "{1} {2}"),
    (r"^app (\S+) wacht: de schijf", "{1}: schijf te vol", "App niet bijgewerkt: schijf voor meer dan 80% vol", "{1}"),
    (r"^app (\S+): de updater is niet op te halen", "{1}: geen updater", "Updater van de app is niet op te halen", "{1}"),
    (r"^apps niet bijgewerkt, want[^:]*: (.*)", "apps zonder vangnet", "Apps niet bijgewerkt, want er is geen vangnet", "{1}"),
    (r"^app (\S+) niet bijgewerkt: (.*)", "{1} niet bijgewerkt", "App niet bijgewerkt", "{1}: {2}"),
    (r"^geen backup bevestigd", "geen backup bevestigd", "Backup nog niet bevestigd, daarom niet bijgewerkt", ""),
    (r"^eigen commando's en software", "beperkt account", "Eigen commando's en software verwijderen of toevoegen gaan niet via het beperkte account", ""),
    (r"^geen vangnet: deze machine staat buiten", "zonder vangnet", "Zonder vangnet bijgewerkt, want buiten Proxmox", ""),
    (r"^op hold gezet: (.*)", "pakketten op hold", "Pakketten op hold, worden niet bijgewerkt", "{1}"),
    (r"^(\d+) pakket\(ten\) nog niet bijgewerkt[^:]*: (.*)", "{1} pakketten wachten",
     "Pakketten tegengehouden of gefaseerd, komen later", "{1}: {2}"),
    (r"^geen verse backup en geen snapshot mogelijk \((.*)\)", "geen snapshot mogelijk",
     "Snapshot kan niet en er is geen verse backup", "{1}"),
    (r"^vastgezet[^:]*: (.*)", "vastgezet: {1}", "Vastgezet, wordt niet bijgewerkt", "{1}"),
    (r"^(\d+) gewone updates wachten", "{1} gewone wachten", "Gewone updates wachten, alleen beveiliging gaat mee", "{1}"),
    (r"^deze versie \((.*)\) krijgt nog updates tot (.*):", "updates tot {2}", "Krijgt binnenkort geen updates meer", "{1}, tot {2}"),
    (r"^draait nog op een oude versie: (.*)", "oude versie in gebruik", "Diensten draaien nog op de oude versie, een herstart lost dat op", "{1}"),
    (r"^(\d+) ongebruikte pakketten", "{1} ongebruikt", "Ongebruikte pakketten, opruimen staat uit", "{1}"),
    (r"^(\d+) oude bibliotheken van een vorige versie[^:]*: (.*)", "{1} oude bibliotheken", "Oude bibliotheken van een vorige versie, opruimen staat uit", "{1}: {2}"),
    (r"^(\d+) oude bibliotheken blijven staan[^:]*: (.*)", "", "Oude bibliotheken die nog gebruikt worden, die blijven staan", "{1}: {2}"),
    (r"^(\d+) programma's buiten het pakketbeheer[^:]*: (.*)", "", "Programma's buiten het pakketbeheer, die werk je zelf bij", "{1}: {2}"),
    (r"^Docker: (\d+) oude images", "{1} oude images", "Oude Docker-images, opruimen staat uit", "{1}"),
    (r"^Alpine kent geen", "alles gaat mee", "Alpine kent geen aparte beveiligingsupdates, daarom gaat alles mee", ""),
    (r"^(\d+) pakket\(ten\) niet uit een repo[^:]*: (.*)", "{1} pakketten zonder repo",
     "Pakketten zonder repo, daar zijn geen updates voor te vinden", "{1}: {2}"),
    (r"^nieuwe standaardconfig[^:]*: (.*)", "nieuwe config", "Nieuwe standaardconfig om te vergelijken", "{1}"),
    (r"^ook aanwezig.*--extras (.*)", "{1} gaat niet mee", "Gaat niet mee zonder --extras", "{1}"),
    (r"^(?:Docker|docker|met 'docker run')", "Docker", "Docker", "{0}"),
    (r"^nieuwe hoofdversie, kijk[^:]*: (.*)", "nieuwe hoofdversie", "App kreeg een nieuwe hoofdversie, kijk hem even na", "{1}"),
    (r"^app (\S+) staat nog op (.*?): .*versie (.*?) over", "", "Deze versie slaat de updater van de app zelf over", "{1} {3}"),
    (r"^app (\S+) gaat niet vanzelf: die", "{1} zelf bijwerken", "App werk je bij via de eigen interface", "{1}"),
    (r"^app (\S+) gaat niet vanzelf: de", "{1} zelf bijwerken", "Updater van de app stelt vragen: geef zelf 'update' in de machine", "{1}"),
    (r"^app (\S+) heeft een nieuwe hoofdversie \((.*?)\)", "{1} {2} beschikbaar", "Nieuwe hoofdversie, die stap doe je met de handleiding van de maker", "{1} {2}"),
    (r"^app (\S+) wacht: versie (.*?) ging mis op (.*?),", "{1} wacht een week", "App ging mis, volgende poging na een week", "{1} {2}, {3}"),
    (r"Proxmox-helper-script", "app zelf bijwerken",
     "App zelf bijwerken: geef 'update' in de container (Proxmox-helper-script)", ""))]
INFO = next(i for i, x in enumerate(NOTES) if x[0].pattern.startswith("^vastgezet"))   # from here on: no action needed
SKIPS = [(re.compile(p), short, title, detail) for p, short, title, detail in (
    (r"^staat uit$", "staat uit", "Staat uit", ""),
    (r"^staat uit, en de host", "staat uit, te weinig geheugen", "Staat uit, en te weinig geheugen om hem even aan te zetten", ""),
    (r"^niet bereikbaar via SSH: (.*)", "niet bereikbaar", "Niet bereikbaar via SSH", "{1}"),
    (r"^guest agent staat uit", "guest agent uit", "Guest agent staat uit", ""),
    (r"^guest agent reageert niet", "guest agent reageert niet", "Guest agent reageert niet", ""),
    (r"^(.*) werkt zichzelf bij", "werkt zichzelf bij", "Werkt zichzelf bij, via de eigen interface", "{1}"),
    (r"^(.*) wordt nog niet ondersteund", "niet ondersteund", "Niet ondersteund (zie: nightshift help systems)", "{1}"),
    (r"^wacht op de testgroep", "{0}", "Wacht op de testgroep", "{0}"),
    (r"^Home Assistant kent geen aparte", "alleen beveiliging", "Home Assistant gaat niet mee met alleen beveiliging", ""),
    (r"^Home Assistant kun je alleen", "kan hier niet", "Home Assistant: alleen controleren, bijwerken en herstarten", ""),
    (r"^Proxmox kent geen aparte", "alleen beveiliging", "Hosts gaan niet mee met alleen beveiliging", ""),
    (r"^geen backup bevestigd", "geen backup bevestigd", "Backup nog niet bevestigd", ""),
    (r"^het beperkte account (.*)", "beperkt account", "Beperkt account", "{0}"),
    (r"^geen verse backup", "geen verse backup", "Geen verse backup (--with-backup)", ""),
    (r"^niet aangeraakt, want", "{0}", "Niet aangeraakt", "{0}"),
    (r"^run ge(?:stopt|forceerd)", "run gestopt", "Niet aan de beurt gekomen, run gestopt", ""))]
HINTS = {"Guest agent staat uit": ["firewall of ander apparaat: bijwerken via de eigen interface",
                                   "Linux:   apt install qemu-guest-agent (Alpine: apk add, rc-update add)",
                                   "Windows: guest-agent\\qemu-ga-x86_64.msi van de virtio-win-iso",
                                   "daarna op de node: qm set ID --agent 1, en de VM uit en aan"],
         "Guest agent reageert niet": ["in de VM: installeer of start de guest agent"]}


def paint(text, color, on=True):
    return f"\033[{C[color]}m{text}\033[0m" if on and color else text


def cut(text, width):
    text = str(text)
    return (text if len(text) <= width else text[:max(0, width - 1)] + "…").ljust(width)


def bar(pct, size=10):
    n = max(0, min(size, round(pct * size / 100)))
    return "█" * n + "░" * (size - n) + f" {pct:3d}%"


def job_id(j):
    return {"host": "host", "ext": "ext"}.get(j["kind"], j["key"])


def explain(text, table):
    """Message -> (order, short text, heading, detail per machine)."""
    for i, (rx, short, title, detail) in enumerate(table):
        m = rx.search(text)
        if m:
            fill = [text, *(x or "" for x in m.groups())]
            return i, short.format(*fill).strip(), title, detail.format(*fill).strip()
    return len(table), text, "", text


def pending(j, mode):
    """Did a check find something that really is ready? Windows also fetches virus definitions by itself."""
    return (mode == "check" or mode == "run" and j.get("look")) and j["result"] == "ok" and j["msg"] != "alleen virusdefinities"


def verdict(j, mode):
    """(sign, colour, status) of a machine."""
    mode = "check" if mode == "run" and j.get("look") else mode      # only looked, nothing done
    if not j["result"]:
        if j["start"]:
            return "▶", "yellow" if j.get("stalled") else "blue", j["phase"]
        return "·", "dim", "wacht"
    mark, col, text = LOOK[j["result"]]
    if j["result"] in ("ok", "uptodate"):
        ok = j["result"] == "ok"
        m = re.match(r"\d{1,6}", j["msg"])
        n = (int(m[0]) if m else 0) + (j.get("apps") or 0)
        if mode == "check" and ok and not pending(j, mode):
            text = LOOK["uptodate"][2]
        elif mode == "check" and ok:
            mark, col, text = "▲", "blue", ("1 update" if n == 1 else f"{n} updates") if n else "iets te doen"
        elif mode in ("run", "repair") and ok and n:
            text = f"{n} bijgewerkt"
        elif mode == "repair":
            text = "in orde"
        elif mode == "reboot":
            text = "herstart" if ok else "niet nodig"
        elif mode == "agent":
            text = "agent werkt"
        elif mode == "remove":
            text = "verwijderd" if ok else "niet aanwezig"
    return mark, col, text


def remark(j, mode):
    """Last column of the table: in short what is going on."""
    if not j["result"]:
        if not j["start"]:
            return "", None
        if j.get("stalled"):
            return "hangt? al een tijd geen voortgang", "yellow"
        return bar(j["pct"]) if j["pct"] is not None else clock(time.time() - j["start"]), "blue"
    if j["result"] == "skipped":
        return explain(j["msg"], SKIPS)[1], "dim"
    if j["result"] in ("failed", "rolledback"):
        return j["msg"], LOOK[j["result"]][1]
    msg = "" if mode in ("repair", "reboot") and j["result"] != "unhealthy" else re.sub(
        r"^(\d+ (updates|pakketten)( beschikbaar)?|al bijgewerkt|herstart is niet nodig|staat hier niet op)(, | en )?",
        "", j["msg"])
    if mode == "check" and j["result"] == "ok" and not pending(j, mode):
        msg = "nieuwe virusdefinities"
    if mode == "remove" and j["result"] == "ok":
        msg = j["msg"] if j["autoremoved"] or not j["agents"] else join_names(j["agents"])
    if mode == "check" and j.get("sec") and j["result"] == "ok":
        msg = " · ".join(x for x in (f"{j['sec']} beveiliging", msg) if x)
    notes = sorted(explain(w, NOTES)[:2] for w in j["warnings"])
    return " · ".join(dict.fromkeys(x for x in [msg, *(n[1] for n in notes)] if x)), (
        "yellow" if any(not INFO <= n[0] < len(NOTES) for n in notes) else "dim")


def backup_look(j, now):
    net = j["net"].removeprefix("backup ")
    old = j.get("btime") and now - j["btime"] > OLD_BACKUP
    return net, "red" if net == "geen" else "yellow" if old else "dim"


SORTS = ("id", "naam", "node", "soort", "status", "reboot", "backup", "opmerking")
LIST_SORTS = ("id", "naam", "node", "soort", "os", "status", "bereikbaar", "backup", "tags")


def ordered(rows, value, reverse=False):
    """Sorts; rows without a value (None) always stay at the end."""
    known = [r for r in rows if value(r) is not None]
    return sorted(known, key=value, reverse=reverse) + [r for r in rows if value(r) is None]


def arrange(st, order):
    """The machines by the chosen column; order = (column, reversed). What needs attention is then on top."""
    col, reverse = order or (None, False)
    jobs, mode = st["jobs"], st["mode"]
    if not col:
        return jobs[::-1] if reverse else jobs
    place = {id(j): i for i, j in enumerate(jobs)}
    rank = {"failed": 0, "unhealthy": 1, "rolledback": 2, "ok": 5, "uptodate": 6, "skipped": 7}

    def value(j):
        if col == "id":
            return place[id(j)]
        if col == "status":     # failed, busy, waiting, most updates, up to date, skipped
            m = re.match(r"\d{1,6}", j["msg"]) if j["result"] == "ok" else None
            now = "uptodate" if mode == "check" and j["result"] == "ok" and not pending(j, mode) else j["result"]
            return rank.get(now, 3 if j["start"] else 4), -int(m[0]) if m else 0
        if col == "reboot":
            return 0 if j["reboot"] else None
        if col == "backup":     # no backup, then the oldest
            return 0 if j["net"] == "geen" else j.get("btime") or (
                time.time() if j["net"] in ("snapshot", "nieuwe backup") else None)
        if col == "opmerking":
            return (remark(j, mode)[0].lower() or None) if j["result"] else None
        return j[{"naam": "name", "node": "node", "soort": "kind"}[col]].lower()
    return ordered(jobs, value, reverse)


def columns(st, width):
    """The columns that fit, with their width."""
    jobs = st["jobs"]

    def widest(get, low, high):
        return max([low, *(min(high, len(get(j))) for j in jobs)])
    cols = [("ID", widest(job_id, 5, 9)), ("NAAM", widest(lambda j: j["name"], 8, 24)), ("NODE", widest(lambda j: j["node"], 5, 12)),
            ("SOORT", 6), ("STATUS", 18), ("REBOOT", 7),
            ("BACKUP", widest(lambda j: T(j["net"].removeprefix("backup ")), 11, 13))]
    if st["mode"] == "reboot":
        cols = [c for c in cols if c[0] != "REBOOT"]
    for drop in ("SOORT", "NODE", "BACKUP"):    # narrow screen: leave out the least important
        if width - sum(w + 2 for _, w in cols) >= 24:
            break
        cols = [c for c in cols if c[0] != drop]
    return cols


def table(st, width, color=True, order=None):
    """(heading, function that turns a machine into a line), matching the width."""
    mode, cols = st["mode"], columns(st, width)
    room = max(8, width - sum(w + 2 for _, w in cols) - 2)
    now = st["end"] or time.time()

    def line(j):
        mark, col, text = verdict(j, mode)
        note, note_col = remark(j, mode)
        net, net_col = backup_look(j, now)
        cell = {"ID": (job_id(j), None), "NAAM": (j["name"], None), "NODE": (j["node"], "dim"),
                "SOORT": (j["kind"], "dim"), "STATUS": (f"{mark} {T(text)}", col),
                "REBOOT": (T("nodig") if j["reboot"] else "", "yellow"), "BACKUP": (T(net), net_col)}
        return " " + "".join(paint(cut(cell[n][0], w), cell[n][1], color) + "  " for n, w in cols) \
            + paint(cut(T(note), room), note_col, color)
    col, reverse = order or (None, False)

    def title(name):
        return T(name) + ("↓" if reverse else "↑") if name.lower() == (col or ("id" if reverse else "")) else T(name)
    head = " " + "".join(cut(title(n), w) + "  " for n, w in cols) + cut(title("OPMERKING"), room)
    return paint(head, "head", color), line


def totals(st, color=True):
    c = dict.fromkeys(LOOK, 0)
    for j in st["jobs"]:
        if j["result"]:
            c[j["result"]] += 1
    active = sum(1 for j in st["jobs"] if j["start"] and not j["result"])
    wait = sum(1 for j in st["jobs"] if not j["start"] and not j["result"])
    updates = sum(1 for j in st["jobs"] if pending(j, st["mode"]))
    parts = [(active, "bezig", "blue"), (wait, "wacht", "dim"), (updates, "met updates", "blue"),
             (c["ok"] + c["uptodate"] - updates, "up-to-date" if st["mode"] == "check" else "klaar", "green"),
             (c["skipped"], "overgeslagen", "dim"), (sum(1 for j in st["jobs"] if j["reboot"]), "reboot nodig", "yellow"),
             (c["unhealthy"], "controleren", "yellow"), (c["rolledback"], "teruggedraaid", "yellow"),
             (c["failed"], "mislukt", "red" if c["failed"] else "green")]
    return " " + "   ".join(paint(f"{n} {T(text)}", col, color) for n, text, col in parts if n or text == "mislukt")


class Keys:
    """Reads keys and mouse without Enter. Does nothing when there is no real terminal."""
    MOUSE = "\033[?1000%s\033[?1006%s"      # h = on, l = off
    CODES = {"A": "up", "B": "down", "H": "home", "F": "end", "1~": "home", "4~": "end", "5~": "pgup", "6~": "pgdn",
             "7~": "home", "8~": "end"}

    def __init__(self):
        self.fd, self.old, self.rest = None, None, ""
        try:
            fd = sys.stdin.fileno()
            if os.isatty(fd) and os.tcgetpgrp(fd) == os.getpgrp():
                self.old = termios.tcgetattr(fd)
                tty.setcbreak(fd)       # Ctrl+C keeps working as usual
                self.fd = fd
        except (OSError, ValueError, termios.error):
            pass

    def wait(self, sec):
        """Waits for keys, at most this many seconds."""
        try:
            if self.fd is None or os.tcgetpgrp(self.fd) != os.getpgrp():
                time.sleep(sec)
                return []
            if not select.select([self.fd], [], [], sec)[0]:
                return []
            data = os.read(self.fd, 4096).decode(errors="replace")
        except OSError:
            data = ""
        if not data:
            self.fd = None      # terminal is gone
            return []
        data, self.rest = self.rest + data, ""
        half = re.search(r"\x1b[\[O][<0-9;]*$", data)       # sequence not complete yet: keep it
        if half:
            data, self.rest = data[:half.start()], half[0]
        out = []
        for button, x, y, act, code, key in re.findall(
                r"\x1b\[<(\d+);(\d+);(\d+)([Mm])|\x1b[\[O]([0-9;]*[A-Za-z~])|(.)", data, re.S):
            if act:
                if button in ("64", "65"):      # mouse wheel
                    out += ["up" if button == "64" else "down"] * 3
                elif button == "0" and act == "M":
                    out.append(("click", int(x), int(y)))
                continue
            name = self.CODES.get(code) if code else {"\x1b": "auto", " ": "pgdn", "s": "sort", "S": "sortback", "r": "reverse",
                                                                  "q": "quit", "Q": "quit"}.get(key)
            out += [name] if name else []
        return out

    def close(self):
        if self.old:
            try:
                termios.tcsetattr(sys.stdin.fileno(), termios.TCSAFLUSH, self.old)
            except (OSError, termios.error):
                pass


def list_room(height):
    """Lines for machines: the screen minus title, heading, totals, stop line and cursor."""
    return max(3, height - 5)


def scroll(top, keys, total, height):
    """New first line of the list; None = automatic, with active machines in front."""
    page = list_room(height) - 1
    if total <= page + 1:
        return None
    for k in keys:
        pos = top or 0
        top = {"up": pos - 1, "down": pos + 1, "pgup": pos - page, "pgdn": pos + page,
               "home": 0, "end": total, "auto": None}[k]
        if top is not None:
            top = max(0, min(top, total - page))
    return top if top is None else max(0, min(top, total - page))


def resort(order, keys, cols):
    """Handles a click on a column heading, s, S, r and Esc. Returns (order, remaining keys); with a new order the list starts at the top."""
    choice = [None, *(c.lower() for c, _ in cols if c != "ID"), "opmerking"]
    col, reverse = order
    rest = []
    for k in keys:
        if k in ("sort", "sortback"):
            at = choice.index(col) if col in choice else 0
            col, reverse = choice[(at + (1 if k == "sort" else -1)) % len(choice)], False
        elif k == "reverse":
            reverse = not reverse
        elif k == "auto":
            col, reverse = None, False
        elif isinstance(k, tuple):
            hit, at = "opmerking", 2
            for name, w in cols:
                if at <= k[1] < at + w + 2:
                    hit = name.lower()
                at += w + 2
            if k[2] != 2:       # the heading is on line 2
                continue
            col, reverse = hit, not reverse if hit == (col or "id") else False
            k = "sort"
        if k != "quit":
            rest.append("home" if k in ("sort", "sortback", "reverse") else k)
    return (col, reverse), rest


def screen(st, width, height, top=None, order=None):
    end, jobs, room = st["end"] or time.time(), arrange(st, order), list_room(height)
    ready = sum(1 for j in jobs if j["result"])
    right = f"{bar(100 * ready // max(1, len(jobs)), 20)}  {ready}/{len(jobs)}  {clock(end - st['start'])} "
    title = cut(f" Nightshift · {T(st['title'])}", max(10, width - len(right) - 2))
    head, line = table(st, width, order=order)
    lines = [paint(cut(f"{title} {right}", width - 1), "bold"), head]
    rank = {"failed": 1, "unhealthy": 1, "rolledback": 1}
    if len(jobs) > room and top is not None:
        end_row = min(top + room - 1, len(jobs))
        lines += [line(j) for j in jobs[top:end_row]]
        lines.append(paint(cut(T(f" {top + 1} t/m {end_row} van {len(jobs)} · muiswiel of pijltjes · klik op een kolomkop = sorteren · ")
                               + T("q = sluiten" if st["done"] else "Esc = actieve vooraan"), width - 1), "dim"))
    elif len(jobs) > room:    # does not fit: active and failed ones first
        order = sorted(range(len(jobs)), key=lambda i: (
            0 if jobs[i]["start"] and not jobs[i]["result"] else rank.get(jobs[i]["result"], 2 if not jobs[i]["result"] else 3)))
        keep = sorted(order[:room - 1])
        lines += [line(jobs[i]) for i in keep]
        lines.append(paint(cut(T(f" … en nog {len(jobs) - len(keep)} · scrollen met muiswiel of pijltjes · klik op een kolomkop = sorteren"),
                               width - 1), "dim"))
    else:
        lines += [line(j) for j in jobs]
        if len(jobs) < room:
            lines.append(paint(cut(T(" klik op een kolomkop = sorteren · nog een keer = omdraaien · ")
                                   + T("q = sluiten" if st["done"] else "Ctrl+C = scherm sluiten"),
                                   width - 1), "dim"))
    text = totals(st)
    lines.append(text if len(totals(st, False)) < width else cut(totals(st, False), width - 1))
    if st["stop"] and not st["done"]:
        lines.append(paint(cut(T(f" Er start niets nieuws meer: {st['stop']}"), width - 1), "yellow"))
    return lines


def label(j):
    return f"{job_id(j)} {j['name']}"


def grid(names, width, indent):
    """Machines in tidy columns below each other."""
    size = max(len(n) for n in names) + 3
    per = max(1, (width - indent) // size)
    return [" " * indent + "".join(n.ljust(size) for n in names[i:i + per]).rstrip() for i in range(0, len(names), per)]


def detailed(pairs, width, indent):
    """Machine with detail; a long detail wraps neatly below itself."""
    size = max(len(n) for n, _ in pairs) + 3
    out = []
    for name, text in pairs:
        rows = textwrap.wrap(T(text), max(30, width - indent - size), break_on_hyphens=False) or [""]
        out.append((" " * indent + name.ljust(size) + rows[0]).rstrip())
        out += [" " * (indent + size) + x for x in rows[1:]]
    return out


def grouped(items, width):
    """[(machine, order, heading, detail)] -> a block with the machines per kind of message."""
    groups, out = {}, []
    for name, rank, title, detail in items:
        groups.setdefault((rank, title), []).append((name, detail))
    for (_, title), rows in sorted(groups.items(), key=lambda x: x[0][0]):
        n = len({name for name, _ in rows})
        out.append(("bold", f"  {T(title or 'Overig')} ({n})"))
        out += [("dim", f"    {T(x)}") for x in HINTS.get(title, [])]
        plain = not any(d for _, d in rows)
        out += [(None, x) for x in (grid([r[0] for r in rows], width, 4) if plain else detailed(rows, width, 4))]
    return out


def report(st, color=True, width=120, short=False, order=None):
    """Table, then the particulars with the most important ones last. short: without a table, most important first."""
    jobs, mode, plan = st["jobs"], st["mode"], st["mode"] == "check"
    width = max(60, min(width, 160))
    parts = []

    def section(title, col, rows, count=None):
        if rows:
            rows = [x if isinstance(x, tuple) else (None, x) for x in rows]
            parts.append([paint(T(title) + (f" ({count})" if count else ""), col, color),
                          *(paint(x, c, color) for c, x in rows)])

    def listing(title, col, key):
        rows = [(label(j), " ".join(j[key])) for j in jobs if j.get(key)]
        section(title, col, rows and detailed(rows, width, 2), len(rows))

    now = st["end"] or time.time()
    skipped = [j for j in jobs if j["result"] == "skipped"]
    section("OVERGESLAGEN", "bold", grouped([(label(j), *explain(j["msg"], SKIPS)[::2], explain(j["msg"], SKIPS)[3])
                                            for j in skipped], width), len(skipped))
    listing("WORDT OPGERUIMD (autoremove)" if plan else "OPGERUIMD (autoremove)", "bold", "removed")
    listing("WORDT VERWIJDERD DOOR DE UPGRADE" if plan else "VERWIJDERD DOOR DE UPGRADE", "yellow", "upremoved")
    listing("WORDT VERWIJDERD (--remove)" if plan else "VERWIJDERD (--remove)", "yellow", "agents")
    noted = [(label(j), *explain(w, NOTES)[::2], explain(w, NOTES)[3]) for j in jobs for w in j["warnings"]]
    for title, col, hit in (("TER INFORMATIE", "bold", [x for x in noted if INFO <= x[1] < len(NOTES)]),
                            ("LET OP", "yellow", [x for x in noted if not INFO <= x[1] < len(NOTES)])):
        section(title, col, grouped(hit, width), len({x[0] for x in hit}))
    stale = [(label(j), "geen gevonden" if j["net"] == "geen" else time.strftime("%d-%m-%Y", time.localtime(j["btime"])))
             for j in jobs if j["result"] != "skipped" and backup_look(j, now)[1] in ("red", "yellow")]
    section("BACKUP ONTBREEKT OF IS OUD", "yellow", stale and detailed(stale, width, 2), len(stale))
    boot = [label(j) for j in jobs if j["reboot"]]
    section("REBOOT NODIG", "yellow", boot and grid(boot, width, 2), len(boot))
    title = T({"reboot": "HERSTART", "remove": "VERWIJDERD"}.get(mode, "BIJGEWERKT")) + T(", MAAR CONTROLEREN")
    for res, name, col in (("rolledback", "TERUGGEDRAAID", "yellow"), ("unhealthy", title, "yellow"),
                           ("failed", "MISLUKT", "red")):
        hit = [j for j in jobs if j["result"] == res]
        rows = [x for j in hit for x in [*detailed([(label(j), remark(j, mode)[0] or j["msg"])], width, 2), *(
            [T(f"    terugdraaien: nightshift rollback {j['key']}")] if j["snapshot"] and res != "rolledback" else [])]]
        section(name, col, rows, len(hit))
    if st["stop"]:
        section("RUN VOORTIJDIG GESTOPT", "red", [T(f"  {st['stop']}")])

    top = [paint(f"Nightshift · {T(st['title'])}", "bold", color)
           + paint(f" · {time.strftime('%d-%m-%Y %H:%M', time.localtime(st['start']))}"
                   f" · {T('duur')} {clock(now - st['start'])}", "dim", color)]
    foot = [totals(st, color), paint(T(f" Logs: {LOGDIR / st['run']} (op node {st['node']})"), "dim", color)]
    if short:
        blocks = [top, foot[:1], *reversed(parts), foot[1:]]
    else:
        head, line = table(st, width, color, order)
        rows = [line(j) for j in arrange(st, order)]
        blocks = [top, [head, *(rows if color else [x.rstrip() for x in rows])], *parts,
                  [paint("─" * min(width, 100), "dim", color), *foot]]
    return "\n\n".join("\n".join(b) for b in blocks)


def colors():
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


def summary(st, color=True, width=120):
    """Short closing of a run: only what needs attention, one block per kind."""
    jobs, mode, now = st["jobs"], st["mode"], st["end"] or time.time()
    width = max(60, min(width, 140))
    out = [paint(T(f" {T(st['title'])} · {'klaar' if st['done'] else 'bezig'} in {clock(now - st['start'])}"), "bold", color), ""]

    def add(title, col, names, count=None, most=15):
        if not names:
            return
        n = len(names) if count is None else count
        if len(names) > most:
            names = [*names[:most], T(f"… en nog {len(names) - most}")]
        rows = textwrap.wrap(" · ".join(x.replace(" ", "\xa0") for x in names), width - 24, break_on_hyphens=False,
                             break_long_words=False)
        for i, x in enumerate(rows):
            head = f" {T(title):<15}{n:>4}   " if not i else " " * 23
            out.append(paint(head, col, color) + x.replace("\xa0", " "))

    def each(title, col, pairs):
        for i, (name, text) in enumerate(pairs):
            rows = textwrap.wrap(f"{T(name)}: {T(text)}", width - 24, break_on_hyphens=False)
            for k, x in enumerate(rows):
                out.append(paint(f" {T(title):<15}{len(pairs):>4}   " if not i and not k else " " * 23, col, color) + x)

    def why(j):
        back = T(f" (terugdraaien: nightshift rollback {j['key']})") if j["snapshot"] and j["result"] != "rolledback" else ""
        return Said(T(remark(j, mode)[0] or j["msg"]) + back)

    if st["stop"]:
        each("GESTOPT", "red", [("reden", st["stop"])])
    for res, title, col in (("failed", "MISLUKT", "red"), ("unhealthy", "CONTROLEREN", "yellow"),
                            ("rolledback", "TERUGGEDRAAID", "yellow")):
        each(title, col, [(label(j), why(j)) for j in jobs if j["result"] == res])
    todo = [j for j in jobs if pending(j, mode)]
    add("UPDATES", "blue", [f"{label(j)} ({verdict(j, mode)[2].split()[0]})" if j["msg"][:1].isdigit() and j["msg"][0] != "0"
                            else label(j) for j in todo])
    serious = {}
    for j in jobs:
        for w in j["warnings"] if j["result"] not in ("failed", "unhealthy", "rolledback") else []:
            rank, short, _, _ = explain(w, NOTES)
            if not INFO <= rank < len(NOTES):
                serious.setdefault(label(j), []).append(short)
    each("LET OP", "yellow", [(k, Said(", ".join(map(T, dict.fromkeys(v))))) for k, v in serious.items()])
    add("REBOOT NODIG", "yellow", [label(j) for j in jobs if j["reboot"]])
    seen = [j for j in jobs if j["result"] != "skipped"]
    add("GEEN BACKUP", "yellow", [label(j) for j in seen if j["net"] == "geen"])
    add("OUDE BACKUP", "yellow", [f"{label(j)} ({time.strftime('%d-%m', time.localtime(j['btime']))})" for j in seen
                                  if j["net"] != "geen" and backup_look(j, now)[1] == "yellow"])
    gone = [f"{label(j)} ({' '.join([*j['upremoved'], *j['agents']])})" for j in jobs if j["upremoved"] or j["agents"]]
    add("GAAT WEG" if mode == "check" else "VERWIJDERD", "yellow", gone)
    skipped = {}
    for j in jobs:
        if j["result"] == "skipped":
            short = explain(j["msg"], SKIPS)[1]
            skipped[short] = skipped.get(short, 0) + 1
    add("OVERGESLAGEN", "dim", [f"{n}x {T(k)}" for k, n in sorted(skipped.items(), key=lambda x: -x[1])], sum(skipped.values()))
    good = sum(1 for j in jobs if j["result"] in ("ok", "uptodate")) - len(todo)
    out.append(paint(f" {T('UP-TO-DATE' if mode == 'check' else 'GOED'):<15}{good:>4}", "green", color))
    out += ["", paint(T(" nightshift report          de tabel, om te scrollen en te sorteren\n"
                        " nightshift report --full   alle details en uitleg"), "dim", color)]
    return "\n".join(out)


def show_end(st, order=None):
    """In a terminal the short closing, in a pipe or file the whole report."""
    if sys.stdout.isatty():
        print(Said(summary(st, colors(), shutil.get_terminal_size((120, 30)).columns)))
    else:
        show_report(st, order)


def show_report(st, order=None):
    width = shutil.get_terminal_size((120, 30)).columns if sys.stdout.isatty() else 120
    print(Said(report(st, colors(), width, order=order)))


def read_state(d):
    try:
        return json.loads((d / "state.json").read_text())
    except (OSError, ValueError):
        return None


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def view(d, plain=False, pid=None, order=(None, False)):
    """Shows a run. The live screen stays open afterwards until q. Returns the exit code."""
    plain = plain or not sys.stdout.isatty() or os.environ.get("TERM") == "dumb"
    signal.signal(signal.SIGINT, signal.default_int_handler)
    seen, begin = {}, time.time()
    st, top, keys, closed = None, None, None, None
    if not plain:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))      # always leave the terminal tidy
        keys = Keys()
        # Separate screen page: the heading is always on line 2, and your old screen returns afterwards
        sys.stdout.write("\033[?1049h\033[?25l" + (keys.MOUSE % ("h", "h") if keys.fd is not None else ""))
    try:
        while True:
            try:
                st = read_state(d) or st
                if not st:
                    if not pid_alive(pid) if pid else time.time() - begin > 120:
                        print(f"Fout: de run is niet gestart, zie {d}/worker.log", file=sys.stderr)
                        return 1
                    time.sleep(0.3)
                    continue
                if plain:
                    for j in st["jobs"]:
                        now = (j["phase"], j["result"])
                        if now != seen.get(j["key"]) and (j["start"] or j["result"]):
                            seen[j["key"]] = now
                            text = LOOK[j["result"]][2] + ": " + j["msg"] if j["result"] else j["phase"]
                            print(Said(f"{time.strftime('%T')} [{j['node']}] {job_id(j)} {j['name']}: {T(text)}"), flush=True)
                else:
                    w, h = shutil.get_terminal_size((110, 30))
                    top = scroll(top, [], len(st["jobs"]), h)
                    if st["done"] and top is None:
                        top = 0
                    lines = screen(st, w, h, top, order)
                    sys.stdout.write("\033[H" + "\n".join(f"\r{x}\033[K" for x in lines[:h]) + "\033[J")
                    sys.stdout.flush()
                if st["done"]:
                    if plain or keys.fd is None:
                        break
                    pressed = keys.wait(2)
                    if "quit" in pressed:
                        break
                    order, pressed = resort(order, pressed, columns(st, w))
                    top = scroll(top, pressed, len(st["jobs"]), h)
                    continue
                if not pid_alive(st["pid"]):
                    end = time.time() + 5       # stop --force only writes the report after stopping
                    while not st["done"] and time.time() < end:
                        time.sleep(0.2)
                        st = read_state(d) or st
                    if not st["done"]:
                        print(f"Fout: het achtergrondproces is gestopt, zie {d}/worker.log", file=sys.stderr)
                        return 1
                if plain:
                    time.sleep(0.5)
                else:
                    order, pressed = resort(order, keys.wait(0.5), columns(st, w))
                    top = scroll(top, pressed, len(st["jobs"]), h)
            except KeyboardInterrupt:
                if st and st["done"]:
                    break
                closed = ("Scherm gesloten, de run gaat gewoon door.\n"
                          "  weer meekijken:  nightshift watch\n  stoppen:         nightshift stop")
                return 130
    finally:
        if not plain:
            sys.stdout.write((keys.MOUSE % ("l", "l") if keys.old else "") + "\033[?25h\033[?1049l")
            sys.stdout.flush()
            keys.close()
        if closed:
            print(closed)
    show_end(st, order)
    return 1 if st["stop"] or any(j["result"] in ("failed", "unhealthy", "rolledback") for j in st["jobs"]) else 0


# ------------------------------------------------------------------ commands
def agent_source():
    return AGENT_SH.lstrip("\n")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message)


def parser(cmd):
    return Parser(prog=f"nightshift {cmd}", add_help=False, allow_abbrev=False)


def add_sort(p):
    p.add_argument("--sort")
    p.add_argument("--reverse", action="store_true")


def sorting(a, choice=SORTS):
    col = a.sort.lower() if a.sort else None
    col = {"name": "naam", "type": "soort", "note": "opmerking", "reachable": "bereikbaar"}.get(col, col)
    if col and col not in choice:
        raise Usage(f"sorteren op '{a.sort}' kan niet, kies uit: {', '.join(T(x) for x in choice)}")
    return col, a.reverse


def run_parser(mode):
    p = parser(mode)
    p.add_argument("targets", nargs="*")
    p.add_argument("--not", dest="no", nargs="+", action="extend", default=[])
    p.add_argument("--parallel", type=int)
    p.add_argument("--max-failures", type=int)
    p.add_argument("--until")
    p.add_argument("--plain", action="store_true")
    add_sort(p)
    if mode == "agent":
        p.add_argument("--restart", action="store_true")
        return p
    if mode == "upgrade":
        return p
    if mode == "reboot":
        p.add_argument("--always", action="store_true")
        p.add_argument("--also", nargs="+", action="extend", default=[])
        return p
    p.add_argument("--snapshot", action="store_true", default=None)
    p.add_argument("--backup", dest="backup_first", action="store_true", default=None)
    p.add_argument("--backup-always", action="store_true")
    p.add_argument("--start-stopped", action="store_true", default=None)
    if mode == "remove":
        p.add_argument("--containers", nargs="+", action="extend", default=[])
        return p
    if mode != "repair":        # repair always does everything, and nothing else
        p.add_argument("--security-only", dest="security", action="store_true")
        p.add_argument("--extras")
        p.add_argument("--remove")
    p.add_argument("--on")
    p.add_argument("--off")
    p.add_argument("--backup-max-age")
    p.add_argument("--with-backup", action="store_true")
    p.add_argument("--no-safety-net")
    p.add_argument("--reboot", action="store_true")
    if mode == "run":
        p.add_argument("--preview", action="store_true")
        p.add_argument("--rest-now", action="store_true")
    p.add_argument("--auto-rollback", action="store_true", default=None)
    p.add_argument("--no-autoremove", action="store_true")
    p.add_argument("--windows-source")
    return p


def cmd_run(mode, argv, proof=False):
    """proof: only check whether the command is valid."""
    a = run_parser(mode).parse_intermixed_args(argv)
    what = a.targets.pop(0).lower() if mode == "remove" and a.targets else ""
    by = os.environ.get("PVU_BY") or ("planning" if os.environ.get("INVOCATION_ID") and not sys.stdin.isatty() else "CLI")
    if mode == "remove" and not what:
        known_software("", True)
    if what:
        a.remove = what
    if not a.targets and a.no:
        groups = {"all", "linux", "windows", "onbekend", "unknown", "lxc", "vm", "external", "host"}
        if mode != "reboot" or getattr(a, "always", False) or (len(a.no) > 1 and any(
                x.lower() in groups or x.lower().startswith(("node:", "tag:", "host:")) or re.search(r"[*?\[]", x) for x in a.no)):
            raise Usage("alles achter --not wordt uitgesloten, er is niets gedaan. Zet het doel ervoor, bijvoorbeeld: "
                        f"nightshift {mode} {(what + ' ') if what else ''}all --not 105 106")
        a.targets = ["all"]
    also = [x for part in getattr(a, "also", []) for x in part.split(",") if x]
    if mode == "upgrade":       # never by accident, never at night
        if by == "planning":
            raise Usage("een nieuwe hoofdversie gaat niet via de planning, alleen met de hand")
        if any(not re.fullmatch(r"[\w.-]+", x) or x.lower() in ("all", "linux", "windows", "onbekend", "unknown", "lxc", "vm", "external", "host") for x in a.targets):
            raise Usage("noem de machines zelf, bijvoorbeeld: nightshift upgrade 103 webserver")
    if not a.targets and not also:
        raise Usage(f"geen doel opgegeven, er is niets gedaan. Bijvoorbeeld: nightshift {mode} 103, "
                    f"nightshift {mode} lxc of nightshift {mode} all")
    if getattr(a, "remove", None):
        known_software(a.remove, by == "CLI")
    order = sorting(a)
    cfg = load_config()
    forced = cfg["forced"] = {}
    cfg["max_exact"] = getattr(a, "max_failures", None) is not None
    for k in ("parallel", "max_failures", "backup_max_age", "no_safety_net", "start_stopped", "auto_rollback",
              "windows_source", "snapshot", "backup_first"):
        if getattr(a, k, None) is not None:
            cfg["check_stopped" if k == "start_stopped" and mode == "check" else k] = getattr(a, k)
    if a.parallel is not None:
        cfg["parallel_check"] = a.parallel
    if a.until and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", a.until):
        raise Usage("geef de eindtijd als 05:00")
    if getattr(a, "backup_always", False):
        cfg["backup_first"] = cfg["backup_always"] = True
    cfg["until"] = a.until
    cfg["restart_now"] = getattr(a, "restart", False)
    cfg["always"], cfg["with_backup"] = getattr(a, "always", False), getattr(a, "with_backup", False)
    if getattr(a, "reboot", False):
        cfg["reboot"] = "if-needed"
    if getattr(a, "rest_now", False):
        cfg["test_days"] = 0
    if getattr(a, "no_autoremove", False):
        forced["autoremove"] = False
    for value, names in ((True, getattr(a, "on", None)), (False, getattr(a, "off", None))):
        for x in (names or "").lower().replace("-", "_").split(","):
            if x and x not in SWITCHES:
                raise Usage(f"onbekende schakelaar '{x}', kies uit: {', '.join(SWITCHES)}")
            if x:
                forced[x] = value
    if getattr(a, "security", False):
        forced["security_only"] = True
    for k, every in (("extras", EXTRAS), ("remove", cfg["remove"])):
        if getattr(a, k, None) is not None:
            names = [x for x in getattr(a, k).lower().split(",") if x]
            cfg[k] = list(dict.fromkeys([*every, *(x for x in names if x != "all")])) if "all" in names else [] if names == ["none"] else names
            if k == "extras":
                forced[k] = cfg[k]
            if k == "remove":
                if "all" in names and not every and by != "planning":
                    raise Usage("er is nog geen software gekozen om te verwijderen. Kies die op de pagina Software, "
                                "of noem hem: nightshift remove zabbix-agent all")
                forced[k] = cfg[k] = list(dict.fromkeys(soft_id(x) for x in cfg[k]))
                if CONTAINERS in cfg[k] and (mode != "remove" or len(cfg[k]) > 1):
                    raise Usage(f"{CONTAINERS} gaat alleen los, bijvoorbeeld: nightshift remove {CONTAINERS} all")
                if any(x in cfg["ensure"] for x in cfg[k]):
                    forced["ensure"] = [x for x in cfg["ensure"] if x not in cfg[k]]
    only = [x for x in os.environ.get("PVU_ONLY", "").split(",") if x]     # catching up: same command, only for these machines
    if only:
        a.targets, also = only, []
    chosen = {}
    for x in getattr(a, "containers", []):
        m = re.fullmatch(r"(\d{1,9}):([A-Za-z0-9][\w.-]{0,127})", x)
        if not m or cfg["remove"] != [CONTAINERS]:
            raise Usage(f"geef containers als nummer:naam, bijvoorbeeld: nightshift remove {CONTAINERS} 101 --containers 101:oude-web")
        chosen.setdefault(m[1], []).append(m[2])
    cfg["containers"] = chosen
    cfg.update(forced)
    check_config(cfg)
    if proof:
        Cluster(cfg).select([*a.targets, *also], [x for part in a.no for x in part.split(",") if x])
        return 0
    if (by == "planning" or is_api(by)) and mode != "check" and paused(cfg):
        print(f"Rustperiode {cfg['pause']}: er is niets gedaan.")
        return 0
    no = [x for part in a.no for x in part.split(",") if x]
    cluster = Cluster(cfg)
    if by == "planning":
        say = lambda text: print(f"Let op: {text}", flush=True)
        a.targets, no, also = cluster.known(a.targets, say), (cluster.known if mode == "check" else cluster.excluded)(no, say), cluster.known(also, say)
        if not a.targets and not also:
            raise Usage("geen van de machines in dit schema bestaat nog")
    jobs = cluster.select([*a.targets, *also], no)
    cfg["also"] = [t.key for t in cluster.select(also, no)]
    if mode == "upgrade" and any(t.kind == "host" for t in jobs):
        raise Usage("dit gaat niet bij Proxmox-hosts")
    if mode == "agent":
        jobs = [t for t in jobs if t.kind == "vm"]
        a.targets = [t.key for t in jobs]
    if chosen and (odd := list({t.key for t in jobs} ^ set(chosen))):
        raise Usage(f"--containers past niet bij de gekozen machines: {', '.join(sorted(odd))}")
    if not jobs:
        print("Niets geselecteerd (alles uitgesloten, of geen enkele machine past bij dit doel).")
        return 0
    if mode == "reboot" and any(t.kind == "host" for t in jobs):
        raise Usage("Proxmox-hosts herstart je met: nightshift hosts restart")
    if getattr(a, "preview", False):
        ends = cfg["until"] and next(x for x in (time.mktime((*time.localtime()[:2], time.localtime().tm_mday + d, *map(int, cfg["until"].split(":")), 0, 0, 0, -1)) for d in (0, 1)) if x > time.time())
        return print_forecast(cfg, {t.key for t in jobs}, cfg["reboot"] == "if-needed", ends)
    # Fixed before any waiting: otherwise an end time that has passed meanwhile suddenly means tomorrow's
    ends = float(os.environ.get("PVU_ENDS") or 0) or (clock_after(cfg["until"], time.time()) if cfg["until"] else None)
    run = new_run()
    d = LOGDIR / run
    # Ctrl+C only counts once the screen is there; otherwise a run that just started loses its lock
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    end = time.time() + (float(os.environ.get("PVU_QUEUE", 4 * 3600)) if by == "planning" or os.environ.get("PVU_ROUND") or os.environ.get("PVU_PATIENT") else 0)
    while True:
        try:
            ClusterLock.acquire(cluster, run=run)
            break
        except Busy:
            if time.time() >= end:
                raise
            if ends and time.time() >= ends:
                raise Usage("de eindtijd ging voorbij terwijl er nog een andere run liep, er is niets gedaan") from None
            time.sleep(min(30, POLL * 15))
            cluster.read_members()
            run = new_run()
            d = LOGDIR / run
    try:
        d.mkdir(parents=True, mode=0o700)
        title = " ".join([mode, *([what] if what else []), *a.targets] + (["--also", ",".join(also)] if also else []) + (["--not", ",".join(no)] if no else []))
        (d / "plan.json").write_text(json.dumps(
            {"cfg": cfg, "named": [] if os.environ.get("PVU_GROUP") else [w if w.isdigit() else t.key for w in [*a.targets, *also] for t in jobs
                                   if w.lower() in (t.key.lower(), t.name.lower())], "mode": mode, "targets": a.targets, "not": no, "title": title,
             "argv": argv, "caught": bool(only), "by": by, "ends": ends, "label": os.environ.get("PVU_LABEL"), "round": os.environ.get("PVU_ROUND"), "task": os.environ.get("PVU_TASK")}))
        with (d / "worker.log").open("w") as log:
            w = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_worker", str(d)],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        ClusterLock.assign(cluster, w.pid, run)
    except BaseException:
        ClusterLock.release(run)
        raise
    # Clean up the child process as soon as it is done, so pid_alive() is right
    threading.Thread(target=w.wait, daemon=True).start()
    rc = view(d, a.plain, w.pid, order)
    if by != "CLI":         # systemd cleans up everything once this is done, even if the message is still on its way
        with contextlib.suppress(subprocess.TimeoutExpired):
            w.wait(timeout=900)
    if by == "planning" and not (read_state(d) or {}).get("done"):
        raise Fail(f"de run is halverwege gestopt, kijk in {d}/worker.log")
    return rc


def known_backups():
    """What the web interface keeps track of between checks: {machine: [backup, volume, name, looked at]}."""
    try:
        d = json.loads((LOGDIR / "backups.json").read_text())
        return {k: v for k, v in d.items() if isinstance(v, list) and len(v) == 4 and all(isinstance(v[i], (int, float)) for i in (0, 3))}
    except (OSError, ValueError, AttributeError):
        return {}


def cmd_backups(argv):
    """Internal: find the newest backup of every machine, without looking inside the machines."""
    os.nice(10)
    cl, was, out = Cluster(load_config()), known_backups(), {}
    for g in (g for g in cl.guests if g.kind != "ext"):
        old = was.get(g.key)
        if g.template:
            continue
        try:
            if not g.node.online:
                raise Fail("node uit")
            b = cl.backup_of(g, check=False)
            # Whether a backup really belongs to this machine has to be worked out only once per backup
            top, ts = b["volid"] if b else "", b["ctime"] if b else 0
            if b:
                there = {0, *(x["ctime"] for x in cl.backups[g.node.name].get(g.id, []))}
                if old and old[1:3] == [top, g.name] and old[0] in there:
                    ts = old[0]
                else:
                    b = cl.backup_of(g)
                    ts = b["ctime"] if b else 0
            out[g.key] = [ts, top, g.name, round(time.time())]
        except Fail:            # cannot be read now: keep what we already knew
            if old:
                out[g.key] = old
    LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_atomic(LOGDIR / "backups.json", json.dumps(out, ensure_ascii=False))
    write_atomic(LOGDIR / "opslag-weg.json", json.dumps(sorted({s for x in cl.unread.values() for s in x})))
    hosts = {}
    for n in cl.nodes.values():
        try:
            if n.online:
                hosts[n.name] = str(n.api(f"/nodes/{n.name}/version", timeout=60)["version"])[:20]
        except (Fail, KeyError, TypeError):
            pass
    write_atomic(LOGDIR / "hosts.json", json.dumps(hosts))
    return 0


def cmd_worker(argv):
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        w = Worker(argv[0])
    except BaseException:
        ClusterLock.release(Path(argv[0]).name)
        raise
    signal.signal(signal.SIGTERM, lambda *_: (Path(argv[0]) / "stop").touch())
    w.main()
    return 0


def last_run():
    runs = sorted((d for d in LOGDIR.glob("20*-*") if d.is_dir()), reverse=True)
    if not runs:
        raise Usage("er is op deze node nog geen run geweest")
    return runs[0]


def cmd_watch(argv, stop=False):
    plain, order = False, (None, False)
    if stop and argv and argv != ["--force"]:
        raise Usage("stop kent alleen de optie --force")
    if not stop:
        p = parser("watch")
        p.add_argument("--plain", action="store_true")
        add_sort(p)
        a = p.parse_args(argv)
        plain, order = a.plain, sorting(a)
    own = ClusterLock.owner()
    if not own:
        print("Er loopt nu geen run.")
        return 0
    cluster = Cluster(load_config())
    there = cluster.nodes.get(own["node"])
    if stop and argv and own["node"] != cluster.local.name and cluster.quorate and not (there and there.online):
        ClusterLock.release(own["run"])
        print(f"Node {own['node']} is offline, de lock van run {own['run']} is vrijgegeven.\n"
              "Kijk de machines na waar die node mee bezig was.")
        return 0
    if own["node"] != cluster.local.name:
        print(f"De run {own['run']} loopt op node {own['node']}, geef het commando daar.")
        return 1
    d = LOGDIR / own["run"]
    if own["run"] == "hosts":
        raise Usage("de hosts worden herstart, kijk of stop met: nightshift hosts")
    if not (d / "plan.json").exists():
        raise Usage(f"nu loopt '{own['run']}', dat kan niet worden bekeken of gestopt; wacht tot het klaar is")
    if stop and argv:
        return force_stop(cluster, own, d)
    if stop:
        if not ClusterLock.busy(cluster):
            raise Usage("deze run is afgebroken en loopt niet meer. Opruimen kan met: nightshift stop --force")
        (d / "stop").touch()
        print("Er start niets nieuws meer, lopende updates worden afgemaakt.")
        return 0
    return view(d, plain, own["pid"], order)


def force_stop(cluster, own, d):
    """Stops only the script. The agent in a guest runs on its own and finishes its update."""
    if ClusterLock.owner() != own:      # ended by itself just now; the lock may already belong to another run
        raise Usage(f"run {own['run']} is al klaar, er is niets gestopt")
    if ClusterLock.busy(cluster):       # still alive, and really nightshift
        try:
            os.kill(own["pid"], signal.SIGKILL)
        except ProcessLookupError:
            pass
        end = time.time() + 5
        while pid_alive(own["pid"]) and time.time() < end:
            time.sleep(0.1)
    st = read_state(d)
    left = []
    if st and not st["done"]:
        for j in st["jobs"]:
            if j["result"]:
                continue
            if j["start"]:
                left.append(j)
                j.update(result="failed", end=time.time(), stalled=False,
                         msg=f"losgelaten bij '{j['phase']}', loopt in de machine mogelijk nog door")
            else:
                j.update(result="skipped", msg="run geforceerd gestopt")
        st.update(done=True, end=time.time(), stop=st["stop"] or "geforceerd gestopt")
        write_atomic(d / "report.txt", report(st, color=False) + "\n")
        write_atomic(d / "state.json", json.dumps(st))
    ClusterLock.release(own["run"])
    print("Het script is gestopt.")
    on = [j for j in left if j.get("booted")] if st and st["mode"] == "check" else []
    if on:
        print("Alleen voor deze controle aangezet, de volgende run zet ze weer uit:")
        for j in on:
            print(Said(f"  {job_id(j)} {j['name']}"))
    if left and st["mode"] != "check":
        print("Hier was het nog mee bezig. Zet deze machines niet uit en kijk ze straks na:")
        for j in left:
            print(Said(f"  {job_id(j)} {j['name']}: {T(j['phase'])}" + (T(", stond uit en is alleen voor deze run aangezet") if j.get("booted") else "")))
        if any(j["phase"] in ("terugdraaien", "starten", "weer uitzetten", "backup maken", "snapshot maken") for j in left):
            print("Controleer in Proxmox ook of ze aan staan en niet vergrendeld zijn.")
    return 0


def cmd_report(argv):
    p = parser("report")
    p.add_argument("--full", action="store_true")
    p.add_argument("--json", action="store_true")
    add_sort(p)
    a = p.parse_args(argv)
    order, d = sorting(a), last_run()
    d = next((r for r in sorted(LOGDIR.glob("20*-*"), reverse=True) if read_state(r)), d)       # a run that never started does not count
    st = read_state(d)
    if not st:
        raise Usage("het laatste rapport is niet leesbaar")
    if not st["done"] and not running(st):          # turned off or killed halfway: do not pretend it is still going
        for j in st["jobs"]:
            if not j["result"]:
                j.update(**({"result": "failed", "msg": f"afgebroken bij '{j['phase']}'"} if j["start"] else {"result": "skipped", "msg": "run is afgebroken"}), stalled=False)
        st.update(done=True, end=max([j["end"] or j["start"] or 0 for j in st["jobs"]] + [st["start"]]), stop=st["stop"] or "run is afgebroken")
    if a.json:
        print(Said(json.dumps(st, indent=1, ensure_ascii=False)))
        return 0
    if st["done"] and not a.full and sys.stdin.isatty() and colors():
        view(d, order=order)
    else:
        show_report(st, order)
    return 0


def cmd_list(argv):
    p = parser("list")
    p.add_argument("targets", nargs="*")
    p.add_argument("--not", dest="no", nargs="+", action="extend", default=[])
    add_sort(p)
    a = p.parse_intermixed_args(argv)
    col, reverse = sorting(a, LIST_SORTS)
    cl = Cluster(load_config())
    keys = {t.key for w in (a.targets or ["all"]) for t in cl.match(w)}
    keys -= {t.key for part in a.no for w in part.split(",") if w for t in cl.match(w)}
    guests = [g for g in cl.guests if g.key in keys]

    def info(g):
        if not g.node.online:
            return "node offline", None
        if g.kind == "ext":
            return "ja" if g.exec(["true"], timeout=15).rc == 0 else "ssh faalt", None
        if g.status != "running":
            reach = "uit"
        elif g.kind == "lxc":
            reach = "ja"
        elif g.ssh:
            reach = "ja" if g.exec(["true"], timeout=15).rc == 0 else "ssh faalt"
        elif not g.agent_on:
            reach = "agent uit"
        else:
            reach = "ja" if g.node.run(["qm", "guest", "cmd", g.key, "ping"], timeout=15).rc == 0 else "agent stil"
        try:
            b = cl.backup_of(g, check=False)
        except Fail:
            return reach, None
        return reach, b["ctime"] if b else 0

    on = colors()
    print(Said(paint(f"{'ID':<6}{T('NAAM'):<22}{'NODE':<11}{T('SOORT'):<7}{'OS':<10}{'STATUS':<10}{T('BEREIKBAAR'):<13}"
                     f"{'BACKUP':<13}TAGS", "head", on)))
    with ThreadPoolExecutor(8) as ex:
        rows = zip(guests, ex.map(info, guests))        # without sorting: show as soon as it is known
        if col or reverse:
            rows = ordered(list(rows), lambda x: {
                "naam": x[0].name.lower(), "node": x[0].node.name.lower(), "soort": x[0].kind, "os": x[0].os,
                "status": x[0].status, "bereikbaar": x[1][0], "backup": x[1][1],
                "tags": " ".join(x[0].tags) or None}.get(col or "id", x[0].id or 10 ** 9), reverse)
        for g, (reach, ts) in rows:
            b = "-" if g.kind == "ext" else "?" if ts is None else when(ts) if ts else "geen"
            print(Said(f"{g.id or 'ext':<6}{cut(g.name, 21)} {cut(g.node.name, 10)} {g.kind:<7}{T(g.os):<10}{g.status:<10}"
                       + paint(f"{T(reach):<13}", {"ja": "green", "uit": "dim"}.get(reach, "yellow"), on)
                       + paint(f"{T(b):<13}", "red" if b == "geen" else "dim", on) + " ".join(g.tags)))
    for h in (n for n in cl.nodes.values() if not n.online):
        print(f"Let op: node {h.name} is offline")
    return 0


def cmd_rollback(argv):
    p = parser("rollback")
    p.add_argument("guest")
    p.add_argument("--from-backup", action="store_true")
    p.add_argument("--to", metavar="SNAPSHOT")
    p.add_argument("--release", action="store_true")
    a = p.parse_intermixed_args(argv)
    cfg = load_config()
    cl = Cluster(cfg)
    hits = cl.match(a.guest)
    if len(hits) != 1 or hits[0].kind in ("host", "ext") or not (a.guest.isdigit() or hits[0].name.lower() == a.guest.lower()):
        raise Usage("rollback werkt met precies één guest: geef het ID of de naam")
    g = hits[0]
    if a.release:
        if g.key not in held():
            raise Usage(f"{g.name} wordt niet vastgehouden, de planning neemt hem al mee")
        hold_back(lambda d: d.pop(g.key, None))
        print(f"{g.name} doet weer mee met de planning.")
        return 0
    ClusterLock.acquire(cl, run=f"rollback {g.id}")
    signal.signal(signal.SIGHUP, signal.SIG_IGN)        # a closed terminal must not leave the machine off and half restored
    try:
        if g.conf.get("lock"):
            raise Fail(f"guest is vergrendeld ({g.conf['lock']})")
        if not a.from_backup:
            snaps = sorted(s for s in g.snaps if snapshot_time(s))
            if a.to:
                if a.to not in snaps:
                    raise Fail(f"snapshot {a.to} bestaat niet meer, er is niets teruggezet")
                snaps = [a.to]
            if not snaps:
                b = cl.backup_of(g)
                raise Fail("geen snapshot van nightshift gevonden." + (
                    f" Wel een backup van {when(b['ctime'])}: nightshift rollback {g.id} --from-backup "
                    "(alles van daarna in deze guest is dan weg)" if b else " Ook geen backup."))
            print(f"{g.id} {g.name}: terug naar {snaps[-1]} ...", flush=True)
            do_rollback(g, snaps[-1])
        else:
            gaps = g.not_in_backup()
            if gaps:
                raise Fail(f"{', '.join(gaps)} zit niet in de backup en zou verloren kunnen gaan. "
                           "Zet deze guest met de hand terug via de Proxmox-interface")
            b = cl.backup_of(g)
            if not b:
                raise Fail("geen bruikbare backup van deze machine gevonden")
            if g.conf.get("protection") == "1":      # Proxmox refuses this, but only after the machine was turned off
                raise Fail("deze machine is in Proxmox beveiligd (protection), er is niets teruggezet. Zet dat eerst uit")
            if not cl.belongs(g, b):
                raise Fail(f"niet na te gaan of {b['volid']} echt van {g.name} is, er is niets teruggezet. "
                           "Zet hem met de hand terug via de Proxmox-interface")
            was = g.refresh_status()
            print(f"{g.id} {g.name}: backup van {when(b['ctime'])} terugzetten ({b['volid']}), dit kan even duren ...", flush=True)
            if was == "running":
                r = g.node.run([g.tool, "shutdown", g.key, "--timeout", "120", "--forceStop", "1"], timeout=200)
                if r.rc != 0:
                    raise Fail(f"uitzetten mislukt, er is niets teruggezet: {r.error}")
                end = time.time() + 200     # with HA, turning off has only been requested so far
                while g.refresh_status() != "stopped":
                    if time.time() > end:
                        raise Fail("de machine gaat niet uit, er is niets teruggezet")
                    time.sleep(max(POLL, 1))
            if g.kind == "lxc":
                root = next(s for k, s, _ in g.volumes() if k == "rootfs")
                argv = ["pct", "restore", g.key, b["volid"], "--force", "1", "--storage", root,
                        "--unprivileged", g.conf.get("unprivileged", "0")]
            else:
                argv = ["qmrestore", b["volid"], g.key, "--force", "1"]
            r = g.node.run(argv, timeout=12 * 3600)
            if r.rc != 0:
                raise Fail(f"terugzetten mislukt, {g.name} staat nu uit: {r.error}")
            if was == "running":
                r = g.node.run([g.tool, "start", g.key], timeout=300)
                if r.rc != 0:
                    raise Fail(f"teruggezet, maar starten mislukt: {r.error}")
        try:        # what was known about this machine before is no longer right
            LOGDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            write_atomic(LOGDIR / "teruggezet.json", json.dumps({**rolled(), g.key: time.time()}))
        except OSError:
            pass
        if was_restored(cfg, g.key):
            print(f"De planning slaat {g.name} over tot je hem vrijgeeft: nightshift rollback {g.id} --release")
        print("Klaar.")
        return 0
    finally:
        ClusterLock.release(f"rollback {g.id}")


def cmd_cleanup(argv):
    p = parser("cleanup")
    p.add_argument("--all", action="store_true")
    a = p.parse_args(argv)
    cfg = load_config()
    cl = Cluster(cfg)
    ClusterLock.acquire(cl, run="cleanup")
    try:
        prune_snapshots(cl, 0 if a.all else duration(cfg["snapshot_keep"]), print)
        prune_logs(duration(cfg["log_keep"]))
    finally:
        ClusterLock.release("cleanup")
    print("Opgeruimd.")
    return 0


def known_software(text, strict):
    """With remove: an unknown name is a typo or a forgotten command, so do nothing then.
    In a schedule it is fine, because it may already be gone everywhere there."""
    names = [soft_id(x) for x in text.split(",") if x]
    if {LEFTOVERS, CONTAINERS} & set(names) and not (names := [x for x in names if x not in (LEFTOVERS, CONTAINERS)]):
        return
    if not names:
        raise Usage("geef eerst wat weg moet en dan waar, bijvoorbeeld: nightshift remove zabbix-agent all")
    if names in (["all"], ["none"]) or not strict:
        return
    check_names("remove", names)
    seen = soft_seen()
    if not seen:
        raise Usage("er is nog geen lijst met software. Doe eerst een controle: nightshift check all")
    have = set(soft_table(seen))
    for x in names:
        if not any(soft_away(i, [x]) for i in have):
            near = difflib.get_close_matches(x, sorted(have), 3)
            raise Usage(f"'{x}' is op geen enkele machine gezien" + (f", bedoel je {' of '.join(near)}?" if near else ".")
                        + " Geef eerst wat weg moet en dan waar: nightshift remove zabbix-agent all")


def cmd_software(argv):
    p = parser("software")
    p.add_argument("zoek", nargs="?", default="")
    p.add_argument("--all", action="store_true")
    a = p.parse_args(argv)
    cfg, inv, word = load_config(), soft_seen(), a.zoek.lower().rstrip("*")
    if not inv:
        print("Nog geen lijst met software. Die komt vanzelf bij: nightshift check all")
        return 0
    names = {g.key: g.name for g in Cluster(cfg).guests}
    rows = {i: x for i, x in soft_table(inv, names).items()
            if (word in i or any(word in n.lower() for n in x["as"])) and (word or a.all or x["own"])}
    marks = {"remove": "verwijderen", "hold": "vastgezet", "ensure": "overal"}
    wide = min(44, max([len(i) for i in rows] + [8]))
    if rows:
        print(Said(f"{'Software':<{wide}}  {T('Op'):>4}  Machines"))
    for i, x in sorted(rows.items(), key=lambda r: (-len(r[1]["on"]), r[0])):
        where = sorted(names[k] for k in x["on"])
        tail = ", ".join(where[:4]) + (T(f" en {len(where) - 4} meer") if len(where) > 4 else "")
        mark = "".join(f"  [{T(t)}]" for k, t in marks.items() if soft_match(i, cfg[k]))
        print(Said(f"{cut(i, wide)}  {len(where):>4}  {tail}{mark}"))
    print("Niets gevonden." if not rows else "" if word or a.all else "\nAlleen wat iemand zelf heeft geïnstalleerd; alles zien: nightshift software --all")
    return 0


def cmd_config(argv):
    cfg = load_config()
    print("# Actieve instellingen. Aanpassen kan in (tweede gaat voor):")
    for f in config_files():
        print(f"#   {f}{'' if f.exists() else '  (bestaat niet)'}")
    for k, v in sorted(cfg.items(), key=lambda x: isinstance(x[1], dict)):      # tables last, otherwise the rest would belong to them
        if k == "ssh":
            print("[ssh]   # VM's zonder guest agent, bijv. \"120\" = \"root@10.0.0.5\"")
            for vm, dest in v.items():
                print(Said(f"{json.dumps(vm)} = {json.dumps(dest)}"))
        elif k == "checkmk":
            print("[checkmk]")
            for x, text in CMK_TEXT.items():
                print(f"{x + ' = ' + json.dumps({**CMK, **v}[x]):<34} # {T(text)}")
            print("[checkmk.names]   # uitzonderingen op nummer, bijv. \"112\" = \"web02.klant.nl\"")
            for x, name in v.get("names", {}).items():
                print(Said(f"{json.dumps(x)} = {json.dumps(name)}"))
        elif k == "mail":
            print("[mail]")
            for x, text in MAIL_TEXT.items():
                print(f"{x + ' = ' + json.dumps({**MAIL, **v}[x]):<34} # {T(text)}")
        elif k == "machines":
            for vm, d in v.items():
                print(f"[machines.{vm}]   # afwijkingen voor deze machine")
                for x, y in d.items():
                    print(Said(f"{x} = {json.dumps(y)}"))
        else:
            print(Said(f"{k + ' = ' + json.dumps(v):<34} # {T(SETTINGS[k])}"))
    return 0


def color_help(text):
    """Colours the help: headings, commands and options, and default values."""
    out = []
    for line in text.split("\n"):
        rest = line.lstrip()
        pad = line[:len(line) - len(rest)]
        if rest and not pad:
            head, _, tail = rest.partition(" (")
            line = paint(head, "head") + (paint(f" ({tail}", "dim") if tail else "")
        elif len(pad) == 1:
            line = pad + paint(rest, "bold")
        elif rest.startswith("- "):
            line = pad + paint("•", "dim") + rest[1:]
        elif rest and len(pad) < 10:
            at = next((c for c in ((44,) if rest.startswith("nightshift ") else (27, 23, 33))
                       if line[c - 2:c] == "  " and line[c:c + 1].strip()), len(line))
            line = paint(line[:at], "green") + line[at:]
        out.append(re.sub(r"\[(?:standaard|default): [^]]*\]", lambda x: paint(x[0], "dim"), line))
    return "\n".join(out)


def show_help(topic=None, short=False):
    if topic and topic not in HELP_FOR:
        raise Usage(f"geen hulp over '{topic}', kies uit: {', '.join(HELP_FOR)}")
    parts = HELP_FOR[topic] if topic else SHORT_HELP if short else HELP
    settings = "".join(f"  {k:<20} {json.dumps(DEFAULTS[k]):<11} {T(text)}\n" for k, text in SETTINGS.items())
    text = "\n".join((HELP if Lang.get() == "nl" else HELP_EN)[x].format(log=LOGDIR, cfg=str(config_files()[0]), local=str(config_files()[1]),
                                    settings=settings) for x in parts)
    if short:
        text += T("\nMEER HULP\n  nightshift help                           alles, met alle opties en instellingen\n"
                 "  nightshift help run                       één onderwerp: run, reboot, remove, list,\n"
                 f"{'':44}install, web, checkmk, timer, config, tags\n")
    on = colors()
    print(paint(f"Nightshift {VERSION}", "bold", on) + T(" - werkt je hele Proxmox-cluster bij vanaf één node")
          + T(f"\nIn plaats van 'nightshift' mag je ook {' of '.join(repr(n) for n in SHORTS if short_ours(n))} typen" if any(map(short_ours, SHORTS)) else "") + "\n")
    print(Said(color_help(text) if on else text), end="")
    return 0


@@MAIL@@


@@ROUND@@


@@WEB@@

@@FOLLOW@@


@@API@@


@@NEWER@@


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
    if cmd in ("_gate", "_httpd", "_do", "_cert"):
        return {"_gate": cmd_gate, "_httpd": cmd_httpd, "_do": cmd_do, "_cert": cmd_cert}[cmd](rest)
    commands = {
        "run": lambda: cmd_run("run", rest), "check": lambda: cmd_run("check", rest),
        "upgrade": lambda: cmd_run("upgrade", rest), "repair": lambda: cmd_run("repair", rest), "reboot": lambda: cmd_run("reboot", rest),
        "software": lambda: cmd_software(rest),
        "remove": lambda: cmd_run("remove", rest), "agent": lambda: cmd_run("agent", rest), "list": lambda: cmd_list(rest),
        "watch": lambda: cmd_watch(rest), "stop": lambda: cmd_watch(rest, stop=True),
        "report": lambda: cmd_report(rest), "rollback": lambda: cmd_rollback(rest),
        "cleanup": lambda: cmd_cleanup(rest), "timer": lambda: cmd_timer(rest),
        "config": lambda: cmd_config(rest), "web": lambda: cmd_web(rest),
        "install": lambda: cmd_install(rest), "uninstall": lambda: cmd_uninstall(rest), "self-update": lambda: cmd_self_update(rest),
        "checkmk": lambda: cmd_checkmk(rest), "api": lambda: cmd_api(rest), "round": lambda: cmd_round(rest), "_round": lambda: cmd_round_tick(rest), "hosts": lambda: cmd_hosts(rest), "mail": lambda: cmd_mail(rest), "external": lambda: cmd_external(rest), "changes": lambda: cmd_changes(rest), "power": lambda: cmd_switch(rest), "_look": lambda: cmd_look(rest), "_ahead": lambda: cmd_ahead(rest), "_hosts": lambda: cmd_roll(rest), "_worker": lambda: cmd_worker(rest), "_backups": lambda: cmd_backups(rest), "_power": lambda: cmd_power(rest)}

    def missed(e):
        """A planned schedule that could not start must not go unnoticed."""
        if cmd in ("run", "check", "repair", "reboot", "remove") and os.environ.get("INVOCATION_ID") \
                and not os.environ.get("PVU_BY") and not sys.stdin.isatty():
            try:
                notify(load_config()["notify"], {"run": "", "jobs": []}, f"nightshift {' '.join(argv)}\n{e}")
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
