<p align="center"><a href="https://nightshift-pve.app/"><img src="docs/night.webp" width="100%" alt="Nightshift. One quiet night, every machine up to date. Three hosts as towers by the water: every window is a machine that gets its updates between 21:58 and sunrise."></a></p>

<p align="center"><b>Updates the containers, Linux and Windows VMs and hosts of a whole Proxmox VE cluster.</b><br>
One Python file. No dependencies, no agents to manage, no database.</p>

<p align="center"><a href="https://nightshift-pve.app/"><b>See it live</b></a> &nbsp;·&nbsp; <a href="#install">Install</a> &nbsp;·&nbsp; <a href="#what-it-does">What it does</a> &nbsp;·&nbsp; <a href="#careful-by-design">Careful by design</a> &nbsp;·&nbsp; <a href="CHANGELOG.md">Changes</a></p>

## Install

On one node of the cluster, as root:

```bash
U=https://github.com/nightshift-pve/nightshift/releases/latest/download
curl -fLO $U/nightshift && curl -fLO $U/nightshift.sig && curl -fLO https://nightshift-pve.app/release.pub &&
openssl dgst -sha256 -verify release.pub -signature nightshift.sig nightshift && python3 nightshift install
```

It checks the signature first and stops if the file was changed on the way. The fingerprint of the key is in [SECURITY.md](SECURITY.md). Shorter, without that check:

```bash
curl -fLO https://github.com/nightshift-pve/nightshift/releases/latest/download/nightshift && python3 nightshift install
```

That gives you the command `nightshift`, a check every morning at 06:00 and a web interface on port 8008. Sign in with your Proxmox account. Nothing is updated until you ask for it or schedule it.

```bash
nightshift check all            # look only, changes nothing
nightshift run linux            # update every Linux guest
nightshift run all --snapshot   # every guest, with a snapshot first
nightshift run all --extras apps   # and the apps in them
nightshift upgrade 103          # Debian 12 to 13, or Ubuntu 22.04 to 24.04, with a way back
nightshift hosts ready          # can these hosts go to Proxmox 9? changes nothing
nightshift hosts down           # what happens if a host goes down? changes nothing
nightshift watch                # follow along; closing it does not stop the run
```

### Staying current

It looks once a day whether a new version was released and tells you in the menu. One click installs it, or run `nightshift self-update`. The install line above works over an existing version too. Settings, schedules, history and keys stay, and if the new version does not start on your node, the previous one is put back. Every version is [signed](SECURITY.md#signed-versions), and Nightshift checks that before it installs one.

## Highlights

![Windows Update broke. Then it got fixed. Nightshift reads the error code, repairs what fits it and tries again. The log shows every step.](docs/windows.png)

![Hosts restart one by one, on their own. Machines move away first and come back afterwards. Quorum, storage and Ceph are checked in between.](docs/hosts.png)

![A month of updates in one weekend. First the test group, then the rest, then what matters most. The hosts go last.](docs/round.png)

![Clean up everywhere at once. See what is installed on which machine. Remove a program, pin its version, or require it everywhere.](docs/software.png)

<p align="center">These are pictures. <a href="https://nightshift-pve.app/#show"><b>Try the real interface</b></a> with a made-up cluster, right in your browser.</p>

## What it does

<table>
<tr><td><b>Whole cluster</b></td><td>Finds every guest on every node by itself. Nothing to list, nothing to install in advance.</td></tr>
<tr><td><b>Linux and BSD</b></td><td>Debian, Ubuntu, Alpine, Fedora, Red Hat, Rocky, AlmaLinux, CentOS Stream, Arch and FreeBSD, in containers and VMs. Optionally Docker, Snap and Flatpak.</td></tr>
<tr><td><b>Apps</b></td><td>What you installed with <a href="https://github.com/community-scripts/ProxmoxVE">community-scripts</a>, with its own updater, when that runs without questions. Also Pi-hole, AdGuard Home, ioBroker, OctoPrint, Pterodactyl and UniFi. Always behind a snapshot or backup. With a snapshot it is put back if the app does not return.</td></tr>
<tr><td><b>Next Debian or Ubuntu</b></td><td>Debian 11 to 12 and 12 to 13, Ubuntu Server 22.04 to 24.04, one machine at a time. Calculated first, a snapshot before, a check after, and back to the snapshot if it goes wrong.</td></tr>
<tr><td><b>Windows</b></td><td>Straight from Microsoft or through your WSUS server. Reads the error code when an update fails and repairs step by step.</td></tr>
<tr><td><b>Home Assistant OS</b></td><td>Core, OS and add-ons, from the same screen.</td></tr>
<tr><td><b>Proxmox hosts</b></td><td>Updates them, and restarts them one by one after moving the guests away: VMs that can move keep running, containers are usually away for less than a minute. Checks quorum, storage and Ceph in between. Shows beforehand what happens if a host goes down. Runs Proxmox's own checklist for the step from 8 to 9 and says what to do.</td></tr>
<tr><td><b>Firewalls</b></td><td>Checks pfSense and OPNsense. Updates them only if you allow it, and never without a snapshot or backup.</td></tr>
<tr><td><b>Outside Proxmox</b></td><td>A VPS or a Raspberry Pi joins in over SSH, with an account that can only do updates. It waits until you confirmed a backup.</td></tr>
<tr><td><b>Schedules</b></td><td>Every week, on the last day of the month or a few days after Microsoft's update day. One button pauses the whole cluster. Powered-off machines can be turned on for a moment and off again.</td></tr>
<tr><td><b>Safety net</b></td><td>Snapshot or backup first if you want it, rollback when services or ports do not come back, or when what you named yourself no longer works: a web address, a port or a service.</td></tr>
<tr><td><b>Patch round</b></td><td>One weekend a month, in waves: test group first, then the rest, then what matters most, then the hosts.</td></tr>
<tr><td><b>Reports</b></td><td>A clear mail afterwards, or ntfy, Teams, Slack, Discord, Mattermost and webhooks.</td></tr>
<tr><td><b>Being attacked now</b></td><td>Marks a waiting update that closes a flaw attackers use right now, on Debian and Ubuntu. Once a day it asks CISA, and Debian or Ubuntu; nothing about your cluster goes along.</td></tr>
<tr><td><b>Fits in</b></td><td>Checkmk through piggyback, numbers for Prometheus and Home Assistant, and an API with a key per program.</td></tr>
</table>

## Careful by design

- **Pairs never go together.** `dns01` and `dns02` are recognised by name, and `primary-dns` and `secondary-dns` with one click. If one goes wrong or is already broken, the other stays as it is.
- **A run finishes on its own.** Close the terminal, lose the connection, update the guest agent itself: the work continues.
- **Hangs do not block.** A silent machine is reported and the next one starts.
- **It stops when it should.** After a few failures nothing new is started.
- **The web interface is only reachable from your own network**, over HTTPS, with Proxmox accounts, rights, 2FA and OpenID. The part that listens cannot change anything itself.

## Requirements

- Proxmox VE with Python 3.9 or newer, which every supported version has
- VMs need the QEMU guest agent; `nightshift agent all` installs it where it can
- Windows 8 / Server 2012 or newer

## Good to know

Nightshift changes systems, so start with `nightshift check all` and one machine you can miss. The interface speaks English and Dutch (`language = "nl"`). The texts in the source are Dutch and serve as the keys for the translation; comments, tests and documentation are English.

Nightshift is an independent project and is not affiliated with or endorsed by Proxmox Server Solutions GmbH, Microsoft, community-scripts or the makers of the apps it updates.

[Documentation](https://nightshift-pve.app/docs.html) · [When something goes wrong, and removing](docs/recovery.md) · [Changes](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Free and open source

Everything here is free, without a limit of machines, hosts or time, and at work too. It will not be made smaller. No account. It never tells anyone about your cluster unless you ask it to.

Looking after several clusters or customers? [Nightshift Business](https://nightshift-pve.app/business.html) comes on 1 February 2027. There the updates are also tried on copies by itself before every patch round. Here you do that by hand: `nightshift rehearse ID`. This edition stays free.

Does it save you an evening? You can [sponsor the open source version](https://github.com/sponsors/nightshift-pve), once and with any amount. It is a contribution, not a purchase, and nothing is promised for it. You need a GitHub account, and GitHub charges in US dollars.

## Licence

[GNU AGPL 3.0 or later](LICENSE). Use it anywhere, at work too. If you offer a modified version to others, also as an online service, share your changes under the same licence.
