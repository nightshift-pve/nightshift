# Changes

## 5.46.2

- Stopping a run also stops the queue behind it, until you let it go on. When the queue looked in the very moment that the run ended, the next task started anyway. Now it waits until the run has written down how it ended

## 5.46.1

- Windows stops some of its own services until the restart that finishes an update. Nightshift called that a problem and did not restart, so the update stayed half done until the next run. Now it restarts first, and then looks whether everything runs. A service that is still gone after that is reported as before

## 5.46.0

Everything was looked at again, by reviewers who had not made it. Update every node.

**The monthly round**

- When nobody of the test group could take part, for instance because it was off, the round waits and says so. Until now the rest was updated as if the test had gone well
- When the evening was over before the test group had its turn, it goes first the next time
- An approval from the central overview ends when the round itself changes, for instance its settings or its day. One that was given on the cluster stays
- A round that cannot go on, because nothing can be written, sends a message. A damaged file of the round means paused, not started again

**What you see**

- A machine that could not see all of its updates, because a source is gone or a key has expired, now needs attention. Until now it was green
- A machine that was being updated when the run was broken off shows as failed, not as up to date
- A new machine under a number that was used before is checked first
- Removing Nightshift names the snapshots that stay behind

**Windows and domain controllers**

- A domain controller never goes back to a snapshot by itself any more, also not one with Samba. You can still do it by hand, after a clear warning
- Going back also takes back an old `vmgenid` setting. Nightshift turns it on again before a domain controller starts
- An update that Windows undid after the restart is waiting again, not installed
- When Windows wants yet another restart, that is shown

**Hosts and high availability**

- A VM under HA that has to go off for a while gets an hour to shut down. Until now its power was cut after three minutes, also in the middle of Windows updates
- A machine that Proxmox cannot move because of a snapshot, a waiting change or an unused disk is shown beforehand. Until now the restart of the hosts stopped there
- A host that is not in order after its restart stays in maintenance, with the command to end it
- A machine that is turned on while its host was already empty no longer goes down with that host

**Trying updates on a copy**

- Every result says what was checked, and of when the backup was. "Not carried out" is no longer the same as "cannot be judged"
- A port or service that did not come up in the copy, or came and went, is no longer called good
- A copy goes within a minute or two when the storage or the memory of the host runs out
- When a newer version arrived after the trial, that is said
- In Proxmox the copy of a VM has a name of its own

**Central overview**

- You choose between which hours it may update: `nightshift connect --hours 22:00-06:00`
- Updating several machines from there waits for your test group as well, and at most 60 tasks an hour are carried out

## 5.45.0

**High availability**

- While a host restarts, HA has it in maintenance mode. Until now HA could put a machine that prefers that host straight back, and then the restart was called off
- After the restart the host is checked first, and only then HA may use it again. Nightshift only ends a maintenance mode that it started itself
- Nothing moves to a host that you have in maintenance yourself

**Domain controllers**

- Going back to a snapshot or a backup now says first what that does to a Windows domain controller: on the page, and in a terminal it asks
- After an update that went wrong, a domain controller without `vmgenid` in Proxmox no longer goes back by itself. Windows would not notice, and your domain controllers could drift apart

## 5.44.0

All code was reviewed for security, reliability and speed. Update every node.

**Safety of your cluster**

- A pause now also stops a schedule or wave that was already waiting for another run to end
- When the settings cannot be read for a moment, for instance while Proxmox itself is updated, nothing runs. Until now that run went on with the default settings
- `rollback --from-backup` refuses when the machine has a disk that is not in that backup, because Proxmox would erase it, or disconnect it from a VM
- A rollback that breaks off no longer leaves the machine off without a word: the next run on that host turns it on again and says so
- Two runs can no longer start side by side when the node is short of memory or a connection drops

**What a machine can do to the host**

- What a machine answers, writes to its log or reports has a limit. A machine that was taken over could fill the memory or the disk of the host
- An app in a container can no longer claim nearly all memory of the node
- A Docker project that an ordinary user can change is only recreated when it is still the same as when it was made
- Your own commands before and after an update no longer show in the list of processes, and small files of root are no longer readable for others in the machine
- ssh never lends your keys or screen to a machine

**Updates that were missed**

- Docker: a container without a health check of its own is watched after its update again. When the new version does not keep running, the previous one comes back. Until now it was wrongly called ill beforehand, and left alone
- Windows: cumulative updates that are security updates are now shown as such, and an update that was skipped because of a licence is reported
- A new kernel that does not start, because the boot settings point at an old one, gives a warning instead of a restart every night
- Fedora and Red Hat family: a warning when an earlier update broke off halfway
- A clock that once ran ahead no longer stops the looks for new versions and attacked flaws

**And also**

- Nobody without an account can hold up the web interface any more with long addresses or silent connections
- Large clusters: the overview loads faster and asks much less of the node
- Large clusters again hear which machines have not been updated for a long time
- Rehearsal: VMs with Rocky 9 too
- Buttons on phones and tablets are easier to touch
- Machines with the restricted account take over a new signing key as well, and in a cluster without internet they get new versions through Nightshift Business

## 5.43.0

- `nightshift connect` links this cluster to a central overview of several clusters. Off until you connect it. The cluster calls out by itself, and only watching is allowed unless you choose otherwise
- The central overview also shows how the patch round is going and whether the cluster is paused. If it may update, it can approve the round after the test group. If the result changes after that, the approval lapses and it asks again. The round shows who approved, also if that was done on the cluster itself
- `nightshift rehearse ID` tries the updates of a machine on a copy first. Its newest backup is restored next to it, in a closed network, updated, restarted and compared with itself from before. By hand, one machine at a time, as often as you like. For containers with Debian, Ubuntu, Rocky and Alpine, and VMs with Debian and Ubuntu; for another system it says that it cannot do that yet. By itself in the nights before every patch round is part of Nightshift Business, and is switched on there
- `nightshift gateway ID on` updates a machine without internet through its host. The way out is only open while updating, and only to the package sources of that machine
- A cluster that reaches nothing but Nightshift Business can fetch its updates through it: the packages of the hosts, those of machines with `gateway`, the lists of attacked flaws and a new version of Nightshift. Off until you switch it on, on both sides (`nightshift connect --through on`), and only from names somebody agreed to over there
- **Update every node before you use the three above.** A node with 5.42 or older that finds a setting it does not know starts nothing. So a new setting is now only saved when every node that has Nightshift knows it, and otherwise you hear which node is behind or does not answer
- From this version on a node skips a setting in the shared file that it does not know, and says so, instead of stopping. A machine with a rule it does not know is left alone. A typing error, and anything wrong in the file of the node itself, still stops everything
- What you switch off, or set to its default, now leaves the shared file. How to go back a version is in [recovery](docs/recovery.md#going-back-to-an-older-version)
- Two people, or two nodes, changing settings at the same moment no longer lose each other's change. That goes for the link with the central overview too
- `nightshift uninstall --purge` keeps the settings of the cluster while another node still has Nightshift, and says whether the central overview heard that this cluster is gone
- A new version of Nightshift is not placed while hosts are being restarted, a machine is tried on a copy or a way out is open
- If the project ever gets another name or owner at GitHub, Nightshift keeps finding its new versions there. Only within GitHub, and only what has our signature is placed
- What a machine says about itself, such as the names of its services, goes to the log without control characters
- Through the API you can no longer change where machines may fetch their packages (`gateway_sources`, `rehearse_sources`)

## 5.42.0

- What happens if a host goes down: per host which machines move or stay behind and why, whether the quorum and Ceph survive, and what a sudden failure looks like, when nothing moves and only HA starts machines elsewhere. In the panel to restart hosts, with `nightshift hosts down` and in the API. It only looks
- Restarting hosts now follows the rules of HA: a machine only goes to a host where HA allows it, preferably one it was given, and machines that HA keeps together or apart stay that way. What then has nowhere to go is off for a while, with the reason
- Pause the whole cluster with one button or `nightshift pause`, until a date or until someone resumes, with a reason. No schedule, patch round or planned restart of a host begins. Checks go on, and updating yourself still works
- A schedule a few days after Microsoft's update day: `2-tue+3`. The patch round can also take the first weekend at least so many days after that Tuesday (`--after`)
- With a period in `pause` that has a reason or no end, or with `after` for the round, update every node: an older version calls that a wrong setting and starts nothing
- Someone signed in on a Debian or Ubuntu machine is now really seen before a restart. Until now their idle time was read from the wrong place, so nobody seemed to be there. If the machine cannot say who is signed in, it is not restarted
- No host restarts when Ceph would stop its storage because of it, for example with only two copies. It says why and what helps; to do it anyway, choose Restart anyway in the panel or `--ceph-stop`
- The message no longer says all is well when a machine was skipped because the other of its pair is broken, or when a repo does not answer and updates may be missing
- A partner that HA wants on but that is off counts as broken, and with the tag `last` the broken one of a pair goes first
- A machine that takes more than five minutes to start, or a snapshot that takes more than half an hour, is waited for instead of called failed. A machine that comes on too late is turned off again by the next run
- No answer from Proxmox no longer counts as a cluster with quorum, and after a reboot an old lock no longer looks busy because another process got its number
- Slow backup storage on one host no longer holds up the machines on the others
- A page that was open for a while no longer writes over what somebody else changed since, such as a pause or the approval of the patch round. You see what is there now, with your own changes on top, and save again
- Restarting hosts never releases the lock of another run

## 5.41.0

- Say per machine what must work after an update: a web address, a TCP port or a service (`must_work`, or in the panel of the machine). If it stops working after an update or a restart, the machine needs attention, and with `--auto-rollback` it goes back to the snapshot. For Linux, Windows and machines outside Proxmox, and web addresses for Home Assistant
- What did not work before the update either never puts a machine back. That is only reported, also by `nightshift check`
- Sign in through OpenID (Entra, Authentik, Keycloak): set it up once as a realm in Proxmox, and it is there as a button. Rights stay where they were, in Proxmox
- Numbers for a dashboard, with an API key that may only look: `/api/v1/metrics` for Prometheus and `/api/v1/summary` for Home Assistant
- A waiting update that closes a flaw attackers use right now gets the mark "being attacked now": on the screen, in the report and mail, and in the API. For Debian, Ubuntu (not its kernels) and the Debian packages of a Proxmox host. What gets updated, and when, stays the same
- For that mark one node asks CISA once a day which flaws are used, and Debian or Ubuntu which version closes them. Nothing about the cluster goes along. `look_for_attacked = false` turns it off

## 5.40.0

- `nightshift upgrade` also takes Ubuntu Server 22.04 to 24.04, in containers and VMs, the same way as Debian: calculated first, a snapshot or backup before, a check after a restart, and back if it goes wrong. Repositories of others that have no version for 24.04 are turned off and named
- What Ubuntu cannot take along by itself is said beforehand, and then nothing changes: a desktop, RabbitMQ, ufw next to iptables-persistent, Docker on aufs, held packages
- New: `nightshift hosts ready` shows per host whether it can go from Proxmox 8 to 9. It runs the checklist of Proxmox itself (`pve8to9 --full`), which only looks, and says in plain words what to do. Also a button in the panel of a host

## 5.39.0

Nightshift was taken apart and looked at from top to bottom: every command, every screen, every message. This is what came out of it.

**Updating**

- After an automatic rollback a machine could stay off, if the update had kept it from starting. Now it is turned on again
- When Proxmox loses its quorum during a run, Nightshift no longer restarts guests or begins with new ones, because Proxmox would not start them again
- Snapshots: how full a storage is, is now looked at before every snapshot, not once per run
- A hibernated VM no longer keeps a run waiting for 15 minutes
- Restarting a machine waits up to ten minutes for it to shut down. Windows that installs updates on the way down is turned on again too
- `upgrade` takes one machine at a time per host, unless you ask for more
- `repair` listens to `--max-failures`, and Home Assistant gets its backup with `--backup-always`
- Linux: a restart is noticed for more kinds of kernels, a held package of an app is respected, and repositories of others are asked whether they know the next Debian

**Patch round and schedule**

- A schedule between two and three at night was skipped on the Sunday that summer time starts. A monthly schedule could miss the whole month. That night it now starts an hour later
- One half of a pair is broken: the patch round now leaves the other one alone, just like every other run
- Going on after a wave that stopped now also updates the machines that had not had a turn
- The page of the patch round follows a run by itself, and the forecast says who waits for the test group

**Windows**

- When Windows refuses an update, every kind of damage to its own files now leads to the repair with the installation disc, except when the disk is full or something else is busy
- Reading what is installed no longer goes wrong on 32-bit PowerShell or in other languages

**Commands, screens and mail**

- `rollback --from-backup` with `--to` or `--release` is refused. It silently put back the newest backup
- Refreshing the page or going Back stays on the same screen. Escape closes a menu first
- An old backup can be put back from the web interface as well
- Mail: a long address no longer pushes the text off a phone, the picture says what it shows, and no more words in the wrong language
- Many small texts are shorter, clearer or no longer partly Dutch
- Comments in `nightshift.toml` stay when a setting is changed in the web interface

**API**

- A key made with an empty `--only` or `--from` is refused. It gave access to everything
- An order that did nothing because its machine needs attention now says `ok: false`
- The description says 202 where that is the answer, and days of the month are numbers
- What happened while the API was off is no longer sent as news

**Security**

- Many attempts to sign in at the same time now count one by one
- `uninstall --purge` also removes the list of machines outside Proxmox

## 5.38.1

- Windows: right after a big update a machine can be too busy to answer when Nightshift asks for the restart. That could be reported as a refusal, and the run stopped there. Now Nightshift waits and asks again
- Windows: after a big update a machine sometimes restarts a second time by itself, minutes after the first. If Nightshift was just looking whether all was well, it reported a failure. Now it waits for that restart too, and looks again
- Windows: a service that still runs, but is started in another way since the update, is no longer reported as stopped
- Virtual machines: when Proxmox gets no answer from the guest agent while an update starts, Nightshift now first looks whether it did start

## 5.38.0

- Fixed: *Update everything* in the web interface did not look whether the other one of a pair was well. A run from a schedule or the command line did. Now they all do
- When nobody can tell whether the other one of a pair is well, the run goes ahead and the report says so. With `pair_strict = true` the machine then stays as it is
- Choosing a machine yourself still goes before the pair check, but the window now warns you first if the other one is not well, and it is kept in the history
- The window before a run shows how many security updates it installs, and which machines stay as they are because of their pair
- Clusters with many machines: looking at pairs is now just as quick with 1,500 machines
- Two texts in the English help were still partly Dutch
- New on the site: [documentation](https://nightshift-pve.app/docs.html), made from the help inside Nightshift, and a short [about page](https://nightshift-pve.app/about.html)

## 5.37.1

- A new task right after the previous one on the same machine was sometimes refused with the message that an earlier update was still running, while that one had just finished. Nightshift now waits a moment
- Restarting hosts is only shown as finished once the next task can really start

## 5.37.0

- Before a run touches one of a pair, it looks whether the other one is well. Is `dns01` off, unreachable or missing a service or port it had before, then `dns02` stays as it is, and it says why. The broken one can be updated. Naming a machine yourself goes before this, and `pair_check = false` turns it off
- A machine on which a run went wrong now says how it was left behind and what to do about it
- The window before a run shows which machines have no way back: no snapshot or backup first, and no recent backup
- Some steps of a run, such as updating and simulating, were still shown in Dutch in the English version
- New page: [when something goes wrong, and how to remove Nightshift](docs/recovery.md)
- Every version is now also tried on a real cluster with trouble: a broken pair, back to a snapshot and to a backup, no room to move a machine, Nightshift killed halfway and the power off on its node. And on Windows Server 2022 and 2025 updates are really installed

## 5.36.3

- Every version is now also tried on a real Proxmox VE cluster of three nodes before it is released: updating, restarting every host in turn, a pair of which one goes wrong, and a node that drops out
- Before hosts restart, the window now says that containers are usually away for less than a minute while they move. It said about 20 seconds, and on a real cluster that turned out to be too short
- The source is divided into parts with one subject each. Nothing works differently, and you still get one file
- What was tested is on a page of its own: https://nightshift-pve.app/tested.html

## 5.36.2

- Machines that back each other up are now protected in every run. When the first one goes wrong, the second stays as it is, also when nothing restarts. Before, that only went for runs with a restart: `dns02` was still updated after a service on `dns01` had fallen over. A failure that changed nothing does not hold up the other one
- All pairs in a run are named before it starts, not just the first
- Pairs without a number in their name: Nightshift asks whether machines such as `primary-dns` and `secondary-dns`, or `dc-amsterdam` and `dc-rotterdam`, belong together. Or choose them yourself on the overview, then *Never together*. It is kept as a `group-` tag in Proxmox

## 5.36.1

- An app from community-scripts whose updater loses its connection halfway is no longer seen as "the updater skips this version". Nightshift tries once more, says there was no connection, and tries again at the next run instead of after a week
- A new version of Nightshift is now also shown on the overview, until you click it away
- A run is only shown as finished once the next one can start. Before, a command given right away could rarely be refused with "a run is already going on"

## 5.36.0

Machines outside Proxmox are safer, and everything was read through once more from start to finish. Every repair has its own test.

**Do you use `[external]`? Then those machines now wait for you.** Nightshift cannot see a backup there, so it only updates such a machine after you confirmed one in the past 7 days. With the button on the page of the machine, with `nightshift external confirm NAME`, or let your own backup script run `touch /var/lib/nightshift-backup` there. Longer or without asking: the setting `external_backup`.

New

- **A restricted account** for machines outside Proxmox: `nightshift external setup NAME`. Nightshift then comes in as `nightshift` instead of root. That account can only check, update and restart. A shell, other commands, removing software and your own commands are refused, and it only accepts a new version of itself with the signature of a release
- `nightshift external` shows all machines outside Proxmox, their backup and their account

Updating

- An error inside Nightshift itself is now reported as a failed run. Before, the rest could be left undone while the run looked fine
- A power cut or a stopped container halfway is picked up better: the sources of a Debian upgrade are put back, the encrypted disk is still taken care of, a Proxmox host keeps its repository, and your own "after" command still runs
- Slow backup storage no longer makes machines look stuck
- Closing the terminal while restoring a backup no longer leaves the machine off
- A snap or Flatpak that failed is no longer counted as updated, and a Docker version that would not start no longer counts as new
- Windows that keeps asking for a restart gets one, not two, and an error while downloading shows its real cause
- Home Assistant is no longer rolled back because of a problem it already had

Restarting hosts and the patch round

- The next host waits until all Ceph monitors are back
- If something goes wrong or Nightshift is stopped halfway, machines that were turned off or moved are put back in more cases, also when they shut down very late
- A hibernated machine no longer blocks its host
- A patch round that was cut off always ends with a message

Web interface and messages

- A mistake in the settings no longer shows an address or password to people who may not see it
- Two people saving at the same moment no longer lose a change
- Schedules on the settings page can be read on a phone again, and following a run survives a short loss of connection
- Discord, Slack and Google Chat: text from a machine can no longer call everybody
- Mail looks right in Outlook, and a mail about a check no longer says what was "updated"
- If a new version does not start, the previous one comes back in more cases

Faster: checks read a backup only once, and a run writes its status only when something changed.

## 5.35.0

Much more joins in. Everything new is off until you choose it, so your schedules do what they did.

New

- **Apps.** What you installed with [community-scripts](https://github.com/community-scripts/ProxmoxVE) is updated with its own updater: `--extras apps`. Also Pi-hole, AdGuard Home, ioBroker, OctoPrint, Pterodactyl and UniFi. Always behind a snapshot of its own or a backup. If the app does not come back, Nightshift puts it back, takes away the cause and tries once more. A version that keeps failing is left alone for a week
- **Fedora, Red Hat, Rocky, AlmaLinux, CentOS Stream, Oracle, Amazon Linux and Arch**
- **FreeBSD**, packages and the system itself
- **pfSense and OPNsense.** Always checked. Only updated with the setting `firewalls`, with the updater of the maker and never without a snapshot or backup
- **Machines outside Proxmox**, such as a VPS or a Raspberry Pi, over SSH. Put them under `[external]` or on the settings page. There is no snapshot there, and Nightshift says so
- **Debian 11 to 12 and 12 to 13** with `nightshift upgrade MACHINE` or from the menu of a machine. First it calculates whether it fits, without changing anything. Then a snapshot or backup, the upgrade, a restart and a check of services, ports and network. If it goes wrong, the snapshot comes back by itself
- **Powered-off machines** can also be checked: on for a moment, then off again
- **Schedules by the month:** on the 1st and 15th, on the last day, or every second Tuesday. In the web interface, the command and the API

More in `nightshift help apps`, `help systems`, `help external` and `help upgrade`.

## 5.34.0

Two steps that make Nightshift safer.

**Look at your API keys after this update.** A key now stops when the person who created it no longer has rights in Proxmox. Another administrator takes it over with one click under API, or with `nightshift api take NAME`. The key itself stays the same.

- An API key may never do more than the person who created it or took it over may do at that moment. If that person may do less, or their account is turned off, so does the key. Nightshift sends a message about it, and the page and the log show why
- Renewing a key makes it yours
- Released versions are signed. Nightshift only installs a version by itself if the signature is right, so getting into the GitHub page is not enough to get something onto your hosts
- Uploading a file as `root@pam` still works without a signature

## 5.33.1

A thorough review of all parts. Every repair has its own test.

Security

- A very long line of text could keep the web interface busy for minutes. It could come from a machine or from somebody who may only look
- The address of a webhook, or a value from the settings, no longer shows up in an error for people who may not see it
- A receiver that answers very slowly no longer holds up the other messages of the API

Updating

- After starting a check or update, the result of the previous one is never taken for the new one
- A lost restart command is asked again, and one update that Windows refuses no longer holds up the restart for the others
- `run --reboot` also restarts when a snapshot or backup is on and only the restart was left to do
- Containers that already did not work before the update no longer send healthy ones back to the old version
- Compose services with several copies keep that number. An image you built yourself is recognised in the newest Docker, and Docker from a snap is found
- Pinned software stays as it is when other software needs a newer one, also on Alpine, and for packages of another architecture
- New kernels from Debian backports and on the Raspberry Pi are recognised
- After an automatic rollback the report no longer lists the update that was undone
- What is set for one machine always wins from the general list

Patch round and hosts

- The message after a round names the machines that did not get a turn, instead of saying all is well
- The message the day before says so when the round has stopped or waits for approval, and comes again after moving the round
- A machine that cannot be reached no longer keeps others off after a host restart, and what is still off is always named
- The quorum check counts a host with extra votes properly
- Turning off the follow-up checks counts right away, also while the background service is just looking

Command line and web interface

- `power off` refuses a machine that is being updated, and `power restart` leaves alone what is off
- `report` and `stop` say so when a run was cut off
- `install --no-timer` is remembered by the next version
- A protected machine is no longer turned off for a restore that Proxmox would refuse
- Machines called like one of our own words, such as "planning", keep their name in English
- A limited API key gets fixed words such as `finished` even when a machine has that name
- Several corrections in the page: options per machine, the weekend chooser around the clock change, and the menu button on touch screens

## 5.33.0

First open source release, under the AGPL-3.0-or-later.

- An agent that is still starting on a slow machine is no longer taken for one that stopped
- Nightshift sees when a new version has been released and installs it with one click, or with `nightshift self-update`. Looking once a day can be turned off
- On Python before 3.11 (Proxmox VE 7) settings may also be written with spaces in a heading, or as `checkmk.warn = 1`
- The history no longer breaks when it is opened while machines of a run are still waiting
- Alpine with the apt package installed is still treated as Alpine
- Right after an update the web interface waits a moment for the part that is still starting, instead of showing an error
- The waves of a patch round have English names too when the interface is in English
- Licence and a link to the source under Settings, Version and update
- Neutral examples in the help

## 5.32.1

- Windows: a stuck service can no longer hold up a repair, and the old update cache is cleaned up
- Windows: ISO images of 19041, 22621 and 26100 are accepted for the versions built on them
- Windows: a refused restart is reported, a full disk no longer breaks off an update
- Windows: a recovery partition that is too small is named, with the next step

## 5.32.0

- Exclusions keep working when a machine is renamed
- Hosts are checked again right before they restart
- Mail that may not have arrived is shown as such
- Space is checked before Linux updates start
