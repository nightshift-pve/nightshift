# Changes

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
