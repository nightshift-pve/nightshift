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
    "pair_check": "van een paar een al stuk: de ander niet",
    "pair_strict": "ook niet als dat niet te zien is",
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
    "must_work": "moet werken na een update, per machine",
    "windows_source": "microsoft, of wsus als je die gebruikt",
    "windows_accept_eula": "Windows-updates met extra licentie accepteren",
    "notify": "mail:adres,adres of ntfy:URL of webhook:URL",
    "notify_when": "run, problems (ook na check), of all",
    "mail": "versturen, zie: help mail",
    "pause": "pauze: er begint dan niets vanzelf",
    "external": "machines buiten Proxmox, via SSH",
    "external_backup": "hoe oud jouw backup daarvan mag zijn, of off",
    "ssh": "SSH-adres voor Linux-VM's zonder guest agent",
    "wait_users": "niet herstarten zolang er iemand werkt",
    "wait_users_max": "zo lang wachten, dan een volgende keer",
    "proxmox_roles": "rechten van mensen uit Proxmox overnemen",
    "look_for_new": "elke dag kijken naar een nieuwe versie",
    "look_for_attacked": "aangevallen lekken via CISA en Debian/Ubuntu",
    "round": "de maandelijkse patchronde",
    "rehearse_age": "backup voor een proef op een kopie: hoe oud",
    "rehearse_sources": "eigen bronnen daarvoor: apt.lan:3142",
    "gateway": "updates via de host, per machine",
    "gateway_sources": "eigen bronnen daarvoor: apt.lan:3142",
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
    "pair_check": True,           # dns02 already broken? then dns01 stays as it is, see pairs.py
    "pair_strict": False,         # and also when nobody can tell how dns02 is doing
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
    "must_work": [],              # per machine only: a web address, tcp:5432 or service:nginx, see works.py
    "windows_source": "microsoft",  # microsoft | wsus = as configured in Windows
    "windows_accept_eula": False, # accept updates with extra licence terms
    "notify": "",                 # mail:address, ntfy:https://... or webhook:https://...
    "notify_when": "run",         # run | problems | all
    "mail": {},                   # how mail goes out, see MAIL
    "pause": "",                  # 2026-12-24..2027-01-02 with a reason behind it if you like, more with ; in between: nothing but checks starts by itself. See rest.py
    "external": {},               # machines that are not in Proxmox: web1 = "root@10.0.0.9", with a port and tags if you like
    "external_backup": "7d",      # only updated when you confirmed a backup no older than this, see external.py; "off" = without asking
    "ssh": {},                    # VMs without a guest agent: "120" = "root@10.0.0.5"
    "proxmox_roles": True,        # rights from Proxmox also apply in the web interface
    "look_for_new": True,         # once a day, at GitHub; placing it is up to you
    "look_for_attacked": True,    # once a day, at CISA and at Debian or Ubuntu; only a mark next to an update, see attacked.py
    "wait_users": True,           # do not restart while someone is working
    "wait_users_max": "2h",       # after that the restart is left for another time
    "round": {},                  # patch round, see ROUND
    "rehearse_age": "7d",         # a rehearsal on a copy starts from the newest backup, no older than this. See rehearse.py
    "rehearse_sources": [],       # sources in the own network that a copy may reach, as name:port. Every name that is not public has to be here
    "gateway": False,             # per machine only: a machine without internet gets its updates through its host, see doors.py
    "gateway_sources": [],        # sources in the own network those machines may reach, as name:port
    "checkmk": {},                # see CMK
    "machines": {},               # "120" = {"fix_packages": False, ...}, see OWN
}


# Skipped although someone may expect it to happen: belongs in the message, or it stays that way for months
