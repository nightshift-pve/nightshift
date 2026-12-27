<p align="center"><a href="https://nightshift-pve.github.io/nightshift/"><img src="docs/night.webp" width="100%" alt="Nightshift. One quiet night, every machine up to date. Three hosts as towers by the water: every window is a machine that gets its updates between 21:58 and sunrise."></a></p>

<p align="center"><b>Updates the containers, Linux and Windows VMs and hosts of a whole Proxmox VE cluster.</b><br>
One Python file. No dependencies, no agents to manage, no database.</p>

<p align="center"><a href="https://nightshift-pve.github.io/nightshift/"><b>See it live</b></a> &nbsp;·&nbsp; <a href="#install">Install</a> &nbsp;·&nbsp; <a href="#what-it-does">What it does</a> &nbsp;·&nbsp; <a href="#careful-by-design">Careful by design</a> &nbsp;·&nbsp; <a href="CHANGELOG.md">Changes</a></p>

<p align="center"><a href="https://github.com/nightshift-pve/nightshift/actions/workflows/test.yml"><img src="https://github.com/nightshift-pve/nightshift/actions/workflows/test.yml/badge.svg?branch=main" alt="Tests"></a> <a href="https://github.com/nightshift-pve/nightshift/actions/workflows/lint.yml"><img src="https://github.com/nightshift-pve/nightshift/actions/workflows/lint.yml/badge.svg?branch=main" alt="Lint"></a></p>

## Install

On one node of the cluster, as root:

```bash
curl -fLO https://github.com/nightshift-pve/nightshift/releases/latest/download/nightshift && python3 nightshift install
```

That gives you the command `nightshift`, a check every morning at 06:00 and a web interface on port 8008. Sign in with your Proxmox account. Nothing is updated until you ask for it or schedule it.

```bash
nightshift check all            # look only, changes nothing
nightshift run linux            # update every Linux guest
nightshift run all --snapshot   # every guest, with a snapshot first
nightshift watch                # follow along; closing it does not stop the run
```

### Staying current

It looks once a day whether a new version was released and tells you in the menu. One click installs it, or run `nightshift self-update`. The install line above works over an existing version too. Settings, schedules, history and keys stay, and if the new version does not start on your node, the previous one is put back. Every version is [signed](SECURITY.md#signed-versions), and Nightshift checks that before it installs one.

## Highlights

![Windows Update broke. Then it got fixed. Nightshift reads the error code, repairs what fits it and tries again. The log shows every step.](docs/windows.png)

![Hosts restart one by one, on their own. Machines move away first and come back afterwards. Quorum, storage and Ceph are checked in between.](docs/hosts.png)

![A month of updates in one weekend. First the test group, then the rest, then what matters most. The hosts go last.](docs/round.png)

![Clean up everywhere at once. See what is installed on which machine. Remove a program, pin its version, or require it everywhere.](docs/software.png)

<p align="center">These are pictures. <a href="https://nightshift-pve.github.io/nightshift/#show"><b>Try the real interface</b></a> with a made-up cluster, right in your browser.</p>

## What it does

<table>
<tr><td><b>Whole cluster</b></td><td>Finds every guest on every node by itself. Nothing to list, nothing to install in advance.</td></tr>
<tr><td><b>Linux</b></td><td>Debian, Ubuntu and Alpine, in containers and VMs. Optionally Docker, Snap and Flatpak.</td></tr>
<tr><td><b>Windows</b></td><td>Straight from Microsoft or through your WSUS server. Reads the error code when an update fails and repairs step by step.</td></tr>
<tr><td><b>Home Assistant OS</b></td><td>Core, OS and add-ons, from the same screen.</td></tr>
<tr><td><b>Proxmox hosts</b></td><td>Updates them, and restarts them one by one after moving the guests away. Checks quorum, storage and Ceph in between.</td></tr>
<tr><td><b>Safety net</b></td><td>Snapshot or backup first if you want it, rollback when services or ports do not come back.</td></tr>
<tr><td><b>Patch round</b></td><td>One weekend a month, in waves: test group first, then the rest, then what matters most, then the hosts.</td></tr>
<tr><td><b>Reports</b></td><td>A clear mail afterwards, or ntfy, Teams, Slack, Discord, Mattermost and webhooks.</td></tr>
<tr><td><b>Fits in</b></td><td>Checkmk through piggyback, and an API with a key per program.</td></tr>
</table>

## Careful by design

- **Pairs never go together.** `dns01` and `dns02` are recognised by name. If one does not come back, the other is left alone.
- **A run finishes on its own.** Close the terminal, lose the connection, update the guest agent itself: the work continues.
- **Hangs do not block.** A silent machine is reported and the next one starts.
- **It stops when it should.** After a few failures nothing new is started.
- **The web interface is only reachable from your own network**, over HTTPS, with Proxmox accounts, rights and 2FA. The part that listens cannot change anything itself.

## Requirements

- Proxmox VE with Python 3.9 or newer, which every supported version has
- VMs need the QEMU guest agent; `nightshift agent all` installs it where it can
- Windows 8 / Server 2012 or newer

## Good to know

Nightshift changes systems, so start with `nightshift check all` and one machine you can miss. The interface speaks English and Dutch (`language = "nl"`). The texts in the source are Dutch and serve as the keys for the translation; comments, tests and documentation are English.

Nightshift is an independent project and is not affiliated with or endorsed by Proxmox Server Solutions GmbH or Microsoft.

[Changes](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Free, all of it

No paid edition, no price per node, no account. It never tells anyone about your cluster unless you ask it to.

## Licence

[GNU AGPL 3.0 or later](LICENSE). Use it anywhere, at work too. If you offer a modified version to others, also as an online service, share your changes under the same licence.
