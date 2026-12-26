<p align="center"><img src="docs/logo.svg" width="88" alt=""></p>
<h1 align="center">Nightshift</h1>
<p align="center"><b>One quiet night, every machine up to date.</b><br>
Updates containers, Linux and Windows VMs and the hosts of a whole Proxmox VE cluster.<br>
One Python file. No dependencies, no agents to manage, no database.</p>

![A three-node cluster while it is being updated](docs/live.png)

## Install

On one node of the cluster, as root:

```bash
curl -fLO https://github.com/nightshift-pve/nightshift/releases/latest/download/nightshift
python3 nightshift install
```

You get the command `nightshift`, a check every morning at 06:00 and a web interface on port 8008. Sign in with your Proxmox account. Nothing is updated until you ask for it or schedule it.

```bash
nightshift check all          # look only, changes nothing
nightshift run linux          # update every Linux guest
nightshift run all --snapshot # everything, with a snapshot first
nightshift watch              # follow along; closing it does not stop the run
```

## What it does

| | |
|---|---|
| **Whole cluster** | Finds every guest on every node by itself. Nothing to list, nothing to install in advance. |
| **Linux** | Debian, Ubuntu and Alpine, in containers and VMs. Optionally Docker, Snap and Flatpak. |
| **Windows** | Straight from Microsoft or through your WSUS server. Reads the error code when an update fails and repairs step by step. |
| **Home Assistant OS** | Core, OS and add-ons, from the same screen. |
| **Proxmox hosts** | Updates them, and restarts them one by one after moving the guests away. Checks quorum, storage and Ceph in between. |
| **Safety net** | Snapshot or backup first if you want it, rollback when services or ports do not come back. |
| **Patch round** | One weekend a month, in waves: test group first, then the rest, then what matters most, then the hosts. |
| **Reports** | A clear mail afterwards, or ntfy, Teams, Slack, Discord, Mattermost and webhooks. |
| **Fits in** | Checkmk through piggyback, and an API with a key per program. |

![The overview of the web interface](docs/overview.png)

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

## Licence

[GNU AGPL 3.0 or later](LICENSE). Use it anywhere, at work too. If you offer a modified version to others, also as an online service, share your changes under the same licence.
