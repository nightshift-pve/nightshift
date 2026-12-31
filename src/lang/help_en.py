HELP_EN = {
    "commando's": """COMMANDS
 Do
  check TARGET...          show what would happen, changes nothing
  run TARGET...            update
  reboot TARGET...         restart, only where needed
  repair TARGET...         fix broken packages, repos or Windows Update
  remove WHAT TARGET...    remove software
  upgrade MACHINE...       Debian or Ubuntu to the next major version
  agent TARGET...          install and turn on the guest agent in VMs
  hosts                    restart Proxmox hosts one by one
  power on|off TARGET...   turn on (and check for updates), turn off, or restart
 Follow
  watch                    watch the active run
  stop                     stop the active run gracefully
  report                   table of the last run
  changes [MACHINE]        which versions changed or are ready
 Manage
  list [TARGET...]         all guests, with status and backup
  software [SEARCH]        which software is on which machines
  rollback ID              back to the snapshot
  cleanup                  remove old own snapshots and logs
  timer                    set up a run on fixed days
  pause, resume            pause the whole cluster, and go on again
  round, rehearse          monthly patch round; trying on a copy first
  config                   active settings
  external                 machines outside Proxmox: backup and access
  gateway                  updates for a machine without internet
  mail                     set up a mail server and send a test message
  install                  install or update on this node
  self-update              place the latest version (--check: only look)
  uninstall                remove everything again
  web                      web interface (on, off)
  api                      let other programs in (on, off)
  connect                  let a central overview look along
  checkmk                  updates of all machines in Checkmk (on, off)
  version                  version number
  help [TOPIC]             everything, or one topic
""",
    "doel": """TARGET (more than one is fine)
  103  pihole  'web*'      by number, name or pattern
  linux  windows           by operating system (not recognised: unknown)
  lxc  vm  external        by type; external = outside Proxmox
  all                      all guests, without the hosts
  node:pve1                everything on one node
  tag:web                  everything with this Proxmox tag
  host                     all Proxmox hosts
  host:pve1                one Proxmox host
""",
    "opties": """OPTIONS (run, check, repair)
 Selection
  --not TARGET...          skip; put the target first: run all --not 105 106
  --start-stopped          also do powered-off guests, then off again
 Safety net
  --snapshot               take a snapshot first
  --backup                 make a new backup first
  --backup-always          make a backup even if there is nothing to update
  --auto-rollback          on problems, go back to the snapshot automatically
  --no-safety-net CHOICE   if that snapshot fails and there is no fresh backup:
    backup                 make a backup first [default: this one]
    skip                   skip the guest
    continue               update anyway
  --with-backup            skip guests without a fresh backup
  --backup-max-age TIME    how old that backup may be [default: 24h]
 What is included (first three: not with repair)
  --extras LIST            docker,snap,flatpak or all, and apps [default: none]
                           about apps: nightshift help apps
  --security-only          security updates only; hosts and --extras wait
  --remove LIST            remove this software [default: none]
  --windows-source SOURCE  where Windows updates come from:
    microsoft              directly from Microsoft [default: this one]
    wsus                   through your own WSUS server
  --no-autoremove          leave unused packages alone
  --on LIST  --off LIST    switches for this time, see: nightshift config
  --reboot                 restart afterwards where needed, hosts never
 Progress
  --parallel N             this many at once per node [default: 2, check 8, upgrade 1]
  --max-failures N         stop after this many failures [default: 3 or 5%]
  --rest-now               run: do not wait for the test group (tag canary)
  --until HH:MM            nothing new starts after this
  --preview                run: only show how long it takes and what restarts
  --plain                  lines of text instead of the live screen
 Order
  --sort COLUMN            id, name, node, type, status, reboot, backup or
                           note [default: id]
  --reverse                reverse order
""",
    "herstarten": """RESTART (reboot TARGET...)
  - only guests with 'reboot needed', Linux and Windows
  - updates nothing
  - checks services and ports afterwards
  - dns01 and dns02 never together; if one goes wrong, the other stays as it is
  - Windows: anyone signed in is signed out
  - after an update and on a schedule, a restart waits for people still
    working, see wait_users in: nightshift help config
  - Proxmox hosts restart with: nightshift hosts restart
 Options
  --not TARGET...          skip; without a target everything else is included
  --also TARGET...         add these, even when they do not need it
  --always                 restart everything, even when not needed
  --parallel  --max-failures  --until  --plain  --sort  --reverse
""",
    "verwijderen": """REMOVE (remove WHAT TARGET...)
  zabbix-agent             any program from: nightshift software
  'zabbix*'                everything that starts like this
  zabbix                   also zabbix-agent, never the server
  all                      the list from the settings
  old-libraries            old libraries from a previous Linux version, only
                           what nothing uses anymore; a copy is kept
  leftover-containers      Docker containers that are in no compose file anymore
                           and that nothing uses anymore; volumes stay
  - updates nothing and restarts nothing
  - if something else would disappear too, nothing happens
  - never possible: SSH, guest agent, kernel, databases, Docker and Proxmox
  - its own repo is disabled too, if nothing else uses it
  - look first with: check TARGET... --remove WHAT
 Options
  --containers ID:NAME...  exactly these leftover containers, even if something
                           still refers to them
  --not  --snapshot  --backup  --start-stopped
  --parallel  --max-failures  --until
  --plain  --sort  --reverse
""",
    "agent": """GUEST AGENT (agent TARGET...)
  - turns on the option in Proxmox
  - installs the program over SSH, if the address is listed under [ssh]
  - Windows: puts the virtio-win ISO in the CD drive, you open the file
    guest-agent\\qemu-ga-x86_64.msi there once yourself
  - once the agent works, a check follows and the CD is taken out again
  - containers do not need an agent
 Options
  --restart                power off and on now; without this the agent works
                           after the next power cycle, a reboot is not enough
  --not  --parallel  --max-failures  --until  --plain  --sort  --reverse
""",
    "hosts": """RESTARTING HOSTS (one by one)
  hosts                    what happens per host, and how it is going
  hosts restart            all hosts that need it
  hosts restart pve1 ...   these hosts, even when not needed
  hosts stop               finish the host in progress, then stop
  hosts down [NODE...]     what happens if a host restarts or fails: which
                           machines move or go off, and if quorum and Ceph stay
  hosts ready [NODE...]    ready for Proxmox 9? Only looks (pve8to9 --full)
 Per host
  1  machines off          VMs without interruption, containers with a short
                           restart; what cannot move is turned off meanwhile
  2  restart               and wait until it is back
  3  check                 services, storage, quorum and Ceph
  4  machines back         containers with a short restart again
  - if something goes wrong it stops and the other hosts stay as they are
  - the host Nightshift runs on goes last and continues by itself
  - with HA a host is in the maintenance mode of Proxmox meanwhile. Nothing moves
    to a host that you put in it yourself. A host that does not come back in
    order stays in it until you take it out
  - a VM in HA that cannot move and does not shut down: Proxmox pulls the plug
    after an hour
  - cannot move: local storage (in a snapshot too), hardware or folders of the
    host
 Options
  --skip-fixed             skip a host if something cannot move
  --leave                  do not move machines back afterwards
  --ceph-stop              even if Ceph stops storage because of it
""",
    "overig": """OPTIONS OF OTHER COMMANDS
  software --all           also what nobody installed by hand
  list --not TARGET...     leave out guests
  list --sort COLUMN       also by os, reachable or tags
  report --full            all details and explanation of the last run
  report --sort COLUMN     table in another order
  report --json            everything of the last run, for your own scripts
  watch --sort COLUMN      live screen in another order
  watch --plain            lines of text instead of the live screen
  stop --force             stop right now; an update already running continues
                           inside the machine, unchecked; also releases the
                           lock of a node that went down
  rollback ID --from-backup
                           restore the latest backup; everything after it is
                           lost. A backup of another machine is refused
  rollback ID --to NAME    a specific own snapshot instead of the latest
  rollback ID --release    include it in the schedule again; a restored machine
                           is skipped until you release it
  cleanup --all            also remove recent own snapshots
  timer 06:00 run TARGET...  every day at 06:00, with all options of run
  timer 06:00 DAYS run TARGET...
                           only then: mon,thu or 1,15,last (of the month) or
                           2-tue (second Tuesday) or last-sun; 2-tue+3 is
                           3 days after Microsoft's update day
  timer                    all schedules, also those from the web interface
  timer off                remove all schedules
  - if a run is already active, a schedule waits until it is done
  pause [DATE]             nothing starts by itself any more, through that date
                           or until resume: no schedules, patch round or
                           restart of hosts. Checks go on, and so can you
    --why TEXT             the reason, shown with it
  resume                   go on again
""",
    "ronde": """PATCH ROUND (update everything in one weekend each month)
  round                    what happens when, and how it stands now
  round on                 turn on, with the options below
  round set                only change options
  round off                turn off
 Waves, one after the other
  1  Test group            tag canary, a few days earlier
  2  Regular               everything without a tag
  3  Important             tag important
  4  Proxmox hosts         one by one, restart with: nightshift hosts
  - if something fails in the test group, or none of it takes part, the rest
    waits until you choose
 Options for on and set
  --week N                 1 to 4, or 5 = last weekend [default: 3]
  --after N                or: the first weekend at least N days after
                           Microsoft's update day (second Tuesday)
  --from HH:MM             start on Saturday [default: 22:00]
  --to HH:MM               nothing new after this [default: 12:00]
  --test-days N            test group this many days earlier [default: 2]
  --test-to HH:MM          it may start until this time [default: 06:00]
  --approve on|off         continue only once you approve [default: off]
  --hosts  --reboot  --snapshot  --backup  --auto-rollback  --extras  --apps
                           also on or off
  --ahead on|off           a message the day before about what is in the way
                           [default: on]
  --mail end|waves         message at the end or after each wave [default: end]
  --rehearse off           no longer try them on a copy first in the nights
                           before; by itself is part of Nightshift Business, and
                           switched on there. By hand: rehearse ID
  --rehearse-from  --rehearse-until HH:MM
                           those nights from and until [default: 01:00 and 06:00]
 Choose
  round ok                 approve after the test group
  round again              retry what went wrong
  round go                 continue with the rest anyway
  round test               test group right now
  round pause  resume      put on hold and continue
  round skip  unskip       not this month, or yes after all
  round move 2027-01-23    another Saturday this time
""",
    "proef": """ Trying on a copy first, before the real machine gets the updates
  rehearse                 the latest result of every machine
  rehearse ID              try now, one machine at a time
  rehearse ID --go         this one may be updated without a rehearsal
  rehearse --stop          stop, the copy is cleaned up first
 What happens
  1  the newest backup is restored under a number from 990001 up
  2  that copy starts in a closed network: it can only reach the sources of its
     updates, and nothing can reach it
  3  it is updated and restarted, and compared with itself from before
  4  the copy is taken away again
 Which machines
  containers               Debian 12 and 13, Ubuntu LTS, Rocky 9 and 10, Alpine
  VMs                      Debian 12 and 13, Ubuntu 24.04, Rocky 9
  - Rocky holds back the guest agent in a VM, in /etc/sysconfig/qemu-ga and in
    SELinux: allow it there first
  - of the others Nightshift says that it cannot do that yet
 In the nights before every patch round, one by one
  - by itself is part of Nightshift Business, and switched on there
  - by hand is always possible: nightshift rehearse ID
  - you can always switch it off here: nightshift round set --rehearse off
 Result
  good                     updated, and what worked still works
  went wrong               the update or something that worked, twice in a row
  cannot be judged         it was tried, but there is too little proof
  not carried out          nothing was tried: no backup, or no room
  not possible             this machine cannot be tried on a copy yet
  - good is no guarantee: only the services, ports and addresses that are named
    were looked at, away from your network and your other machines
  - in the patch round everything that is not good waits until you choose. What
    is not possible on a copy simply goes along
  - good holds for 14 days, for the versions that were tried
  - data outside the backup, like a folder of the host, is not there: then
    good is not possible
  - nor when a service of the real machine never runs in the copy
  - Docker, apps and your own commands are not tried
 Needed
  nft on the host, a backup no older than rehearse_age, and enough free
  memory. The storage may get up to 90% full with the copy on it
  A source in your own network goes in rehearse_sources
 Exit code
  0                        good
  1                        went wrong
  3                        cannot be judged or not carried out
""",
    "gateway": """ Updates through the host, for a machine without internet
  gateway                  which machines use this, and their sources
  gateway ID on            turn it on, or off
 What happens
  - only while updating or checking there is a way out, and only to the
    package sources that are in the machine itself
  - a container: the gateway listens inside the container on 127.0.0.1
  - a VM: a temporary second network card, without a route and without DNS
  - after that everything goes away again, also when Nightshift or the node
    fails
 Good to know
  - a source that is added later only works once you turn this off and on
    again: otherwise whoever is in the machine chooses a way out
  - a source in your own network goes in gateway_sources, as name:port
  - with https only the name is looked at, nothing is opened
  - the VM has to accept a network card while it runs (hotplug)
  - no update of a VM begins while a backup is going on
  - Docker, Snap, Flatpak, apps and Windows do not go along this way
  - the host itself does need internet, and for a VM also nft
""",
    "tags": """PROXMOX TAGS (on a guest)
  noupdate                 skip, unless you name it yourself
  canary                   test group, goes first; if it fails, the run stops
                           with test_days the rest waits that many days
  important                in the patch round after the regular machines
  last                     goes last, one by one
  snapshot                 always take a snapshot first
  backup-first             always make a new backup first
  group-xyz                same group tag: never together
  - dns01 and dns02 never go together, even without a tag
  - if the first one goes wrong, the second stays as it is
  - if one is already broken or off, the other stays as it is too, unless you
    name it yourself; to turn that off: pair_check = false
  - if nobody can tell, the other goes ahead and the report says so; with
    pair_strict = true it then stays as it is too
""",
    "apps": """APPS (--extras apps)
  - apps from a script of community-scripts.org: with their own updater, without
    questions, exactly like the command 'update' in that machine
  - also Pi-hole, AdGuard Home, ioBroker, OctoPrint, Pterodactyl and UniFi
  - 'all' does not include apps; together is fine: --extras all,apps
  - check always shows which apps have a newer version
 How it stays safe
  1  always a snapshot of its own first, or a backup if that is not possible
  2  afterwards version, services, ports and web page have to be right
  3  failed? Back, take away the cause and once more
  4  failed again? Back, and the schedule leaves that version alone for a week
  - not enough memory or processor: the container gets more for a while
 Not done
  - apps that want to ask something, or whose maker says: by hand
  - apps on a machine outside Proxmox, as there is no safety net there
""",
    "systemen": """SYSTEMS
 Updated
  Debian, Ubuntu and family, Alpine, Windows, Home Assistant OS
  Fedora, Red Hat, Rocky, AlmaLinux, CentOS Stream, Oracle, Amazon Linux
  Arch Linux
  FreeBSD, including the system itself; not to a new major version
 Firewalls: pfSense and OPNsense
  - always checked, only updated with the setting firewalls
  - with the updater of the maker, and never without a snapshot or backup
  - restarts when the update needs it, then checks that everything is done
 Only reported
  openSUSE, SLES, Gentoo, NixOS, VyOS and appliances with their own interface
""",
    "buiten": """MACHINES OUTSIDE PROXMOX (over SSH)
 Put in nightshift.toml:
    [external]
    vps = "root@203.0.113.5"
    nas = "admin@nas.lan:2222 canary"
  - you choose the name, the same tags as in Proxmox may follow the address
  - this node needs to get in with a key: ssh-copy-id root@203.0.113.5
  - a user other than root needs sudo without a password
  - only Linux and FreeBSD
  - pick them with: vps, ext:vps or external; they also belong to all and linux
 A backup first
  - Nightshift cannot make one there, so it only updates after you say there
    is one: nightshift external confirm vps (--undo: not after all)
  - that counts for 7 days, change it with: external_backup = "14d", or "off"
  - or let your own backup script do this when it is done:
      touch /var/lib/nightshift-backup
 An account that may only start Nightshift
    nightshift external setup vps
  - makes the user nightshift there, who can only check, update, repair and
    restart; the machine needs sudo
  - no commands of your own, no removing or adding software
  - the machine only accepts a new version with our signature
  --via USER@ADDRESS       the way in to set this up
  --close-old              then remove the keys of this cluster there
  --print                  only show the script, to run it there yourself
""",
    "hoofdversie": """NEW MAJOR VERSION (upgrade MACHINE...)
  Debian 11 to 12, and 12 to 13
  Ubuntu Server 22.04 to 24.04
  - only by hand, and you name every machine yourself
 How it goes
  1  first calculate whether it fits, without changing anything
  2  a snapshot, or a backup if that is not possible
  3  update within the old version, then move the repos, then the upgrade
  4  restart and check: services, ports and network
  - if something goes wrong, the snapshot comes back automatically
  - repos of others move along if they have the new version. If not, they stay
    as they are on Debian and are turned off on Ubuntu; you read which ones
  - your own settings stay, the new defaults are put next to them
  - the snapshot stays: nightshift rollback ID
 What stops it
  held packages, a broken apt, too little room, or a Proxmox that cannot start
  the new version in a container yet
  - on Ubuntu also: a desktop, RabbitMQ, or ufw next to iptables-persistent
 Options
  --not  --parallel  --max-failures  --until  --plain  --sort  --reverse
""",
    "docker": """DOCKER (--extras docker)
  - check always shows which containers have a newer version
  - pulls new images and renews running Compose containers
  - if the new version does not start, the previous one comes back
 Skipped
  - containers from 'docker run', Swarm or Portainer
  - images you built yourself and images with @sha256
  - containers with the label nightshift.enable=false
""",
    "windows": """WINDOWS
  - security and quality updates, directly from Microsoft
  - no drivers, previews or new Windows versions
  - restarts only with --reboot or the command reboot
  - through your own WSUS server: --windows-source wsus
 Update failed: reads the error code and repairs step by step
  - services, update cache, DISM and sfc, matching the error
  - DISM is missing files: from a Windows ISO in your Proxmox storage
  - repair checks everything and then updates right away
  - if it does not work: names the broken component and the next step
  - required: QEMU guest agent from the virtio-win ISO
""",
    "config": """SETTINGS
 File
  {cfg:<30} entire cluster
  {local:<30} this node only, takes precedence
  - options on the command line always take precedence
 Setting and default value
{settings} Example of the file
    extras = ["docker"]
    notify = "ntfy:https://ntfy.sh/my-channel"
    remove = ["zabbix-agent"]
    hold = ["mariadb*"]
    [ssh]
    "120" = "root@10.0.0.5"
    [machines.120]
    fix_packages = false
    before = "systemctl stop my-app"
 Before and after an update (before, after)
  - only on Linux machines, and only if something is updated
  - each takes 15 minutes at most
  - if 'before' fails, the machine is not updated
  - 'after' always runs once 'before' had its turn
 What must work (must_work), per machine
    [machines.120]
    must_work = ["https://10.0.0.5/login", "tcp:5432", "service:nginx"]
  - a web address must return a code below 400, its own certificate is fine.
    Asked from the host. If that cannot reach it, then in the machine itself,
    just like an address with localhost. Redirects are not followed
  - tcp:PORT listens on the machine itself, service:NAME runs
  - if it no longer works after an update or restart, the machine needs
    attention. With --auto-rollback it goes back to the snapshot
  - it gets 5 minutes to come up, Windows 10
  - what did not work beforehand either is only reported
  - the address can appear in the report, so do not put a key in it
""",
    "mail": """MAIL AND NOTIFICATIONS
  mail to ADDRESS[,ADDRESS]  who gets the report
  mail to ntfy:URL         to ntfy instead, or with webhook:URL to Teams,
                           Slack, Discord, Mattermost or your own software
  mail test                send a test message, with the server's answer
  mail                     how it is set up, and how the last message went
 How mail is sent
  mail server ADDRESS      your own mail server
    --port N               default 587, 465 or 25, matching the encryption
    --security CHOICE      starttls [default: this one], tls or none
    --user NAME            the password is asked for next
    --from ADDRESS         sender [default: the one from Proxmox]
    --no-check             also accept a self-signed certificate
  mail proxmox [NAME]      the SMTP target already set up in Proxmox
  mail host                the mail program of this host
  mail auto                Proxmox if SMTP is set up there, else this host
  - the password is kept apart in /etc/pve/priv, readable by root only
  - if sending fails, the web interface shows that too
""",
    "installeren": """INSTALL (one node per cluster is enough)
  python3 nightshift install      from the folder that holds the file
 This takes care of
  - the script at /usr/local/sbin/nightshift, so it works everywhere
  - the short command update: 'update run linux' = 'nightshift run linux'
  - an old pve-update moves over completely, the old command keeps working
  - a check every day at 06:00; a schedule of your own stays
  - the web interface, and Checkmk if its agent is on this node
 Newer version? nightshift self-update, or this command with the new file
  --time HH:MM             another time for the daily check
  --no-timer               do not set up a daily check
  --no-web                 no web interface
 Remove
  uninstall                removes everything above again
  uninstall --purge        settings and logs too, cannot be undone
""",
    "web": """WEB INTERFACE (updates, restarts, schedule and settings)
  web on                   turn on as a service, on https port 8008
  web on PORT              on another port
  web                      status and address
  web off                  turn off, everyone is signed out then
 Secure
  - encrypted, with the certificate of Proxmox itself
  - only reachable from your own network (private addresses)
  - sign in with your Proxmox account, with 2FA if it is enabled there
  - if Proxmox has a realm with OpenID (Entra, Authentik, Keycloak), it is
    there as a button. At your provider, also allow the address of
    Nightshift: https://node:8008
  - rights come from Proxmox, for people who have them on the entire cluster:
    Administrator manages, PVEVMAdmin operates, PVEAuditor views
  - or add someone to one of these groups in Proxmox:
    nightshift-view        view only
    nightshift-operate     also check, update and restart
    nightshift-admin       also hosts, schedule, settings, restore
  - who did what is in the log, under Access
  - you also see the address when signing in on this node
  - new version: Settings, Version and update. Uploading a file is only
    possible as root@pam
  - shows runs that were started on this node

CHECKMK (through piggyback)
  checkmk on               the Checkmk agent on this node reports everything
  checkmk show             exactly what Checkmk receives
  checkmk names            what each machine is called in Checkmk
  checkmk off              turn off
 Per machine
  Updates                  WARN on updates, CRIT if it went wrong,
                           UNKNOWN if it cannot be read
  Herstart                 WARN if a restart is needed
  Backup                   CRIT without backup, WARN after 8 days
 Does a machine have another name there? Put this in nightshift.toml:
    [checkmk]
    name = "{{name}}.customer.com"
    lower = true
    [checkmk.names]
    "112" = "web02.customer.com"
 Also under [checkmk]
  warn = 1                 WARN from this many updates
  reboot = true            WARN if a restart is needed
  backup = "8d"            WARN if the backup is older
  max_age = "26h"          UNKNOWN if the check is older
  unreadable = true        also machines that cannot be read
  stopped = false          also machines that are off
""",
    "api": """API (let other programs look and give tasks)
  api                      is it on, and which keys are there
  api on, off              turn on or off [default: off]
  api new NAME             create a key, you only see it once
    --role ROLE            view looks, operate runs tasks, admin manages
    --only WHAT            only these machines or tags: 101,web,tag:customer
    --from ADDRESS         only from this address: 10.0.0.5 or 10.0.0.0/24
    --until DATE           valid until: 2027-01-23
    --hook ADDRESS         report here what finished or failed
    --no-check             also accept a self-signed certificate there
  api renew NAME           new key, the old one stops working right away
  api take NAME            take over from whoever created it
  api remove NAME          revoke
  api test NAME            test message to the report address
  api docs                 all addresses; also at /api/v1/openapi.json
  - for a dashboard: summary gives a few numbers (Home Assistant), metrics
    gives them per machine (Prometheus). view is enough
  - creating keys and placing a new version is never possible via the API
  - a key may never do more than whoever created it or took it over
  - what a key does is in the log under its name
  - while the cluster is paused, the API only checks
""",
    "koppelen": """CENTRAL OVERVIEW (more clusters on one screen)
  connect                  is it connected, and what may it do
  connect CODE             connect with a code that you create over there
    --allow-updates        also check, update, stop and approve the
                           patch round from there, and switch trying on a
                           copy first on or off
    --yes                  do not ask whether it is right
  connect --allow-updates  allow that afterwards
  connect --view-only      only view again
  connect --hours 22:00-06:00  update from there only then [default: always]
                           off takes that away
  connect --address ADDR   the same server at another address: 192.0.2.20 or
                           192.0.2.20:8443 [default: port 8443]
  connect --through on     fetch updates over there, for a cluster that reaches
                           nothing else; off turns it off again
  connect off              disconnect
  - this cluster does the calling, no port has to be open
  - an IP address is enough, no name resolution is needed
  - you decide here what it may do, and every task is checked against it
  - hosts, restoring, powering off and other settings are never possible there
  - per run it is told which security updates were installed, since when they
    were waiting and which attacked flaws they close
  - also how the patch round is going, whether the cluster is paused, and the
    results of trying on a copy
  - fetching there: the packages of your hosts, of machines with gateway on, the
    lists of attacked flaws and a new Nightshift. Only from names somebody
    agreed to over there. Every host has to reach it at port 8443 and 8444.
    Messages do not go along, and neither do Docker and apps
  - no passwords, keys, accounts or logs are sent
  - every task is in the log here, also a refused one
""",
    "voorbeelden": """EXAMPLES
 Look first
  nightshift check all host                 all machines and Proxmox hosts
 Update machines
  nightshift run 103                        one machine
  nightshift run 103 105 pihole             more machines, by number or name
  nightshift run linux                      Linux only
  nightshift run windows                    Windows only
  nightshift run all                        Linux and Windows
 Skip machines
  nightshift run all --not 105              everything except one
 Update Proxmox hosts
  nightshift run host:pve1                  one host
  nightshift run host                       all hosts
 Restart where needed
  nightshift reboot 103 105                 these machines
  nightshift reboot all                     Linux and Windows
  nightshift run windows --reboot           update and then restart
 More
  nightshift run all --security-only        security updates only
  nightshift software zabbix                where is this program installed
  nightshift remove zabbix-agent all        remove this program everywhere
  nightshift run 103 --extras docker        also update Docker containers
  nightshift timer 06:00 run linux          every day at 06:00
""",
    "scherm": """DURING A RUN
 Mouse and keys
  arrows  PgUp  PgDn       scroll
  Home  End                start or end of the list
  click a column header    sort, once more = reverse
  mouse wheel              scroll
  Shift + drag             select text
  s                        sort without mouse: next column (S = previous)
  r                        reverse the order
  Esc                      normal view, active machines first
  Ctrl+C                   close the screen, the run continues
  q                        close the screen once the run is done
 When a machine is stuck
  20 minutes silent        the next machine starts already (Windows: 40)
  40 minutes silent        and nothing else going on: 'failed' (Windows: 80)
  - for check this is after 5 and 10 minutes (Windows: 10 and 20)
 Exit code
  0                        good
  1                        something failed, needs checking or stopped early
  2                        used incorrectly
  130                      screen closed with Ctrl+C
 Logs
  {log}
""",
}
