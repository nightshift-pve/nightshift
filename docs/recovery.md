# When something goes wrong, and how to remove Nightshift

Nightshift works on top of Proxmox. Its snapshots, backups and packages are the ordinary ones, so you can also go back without it.

## A machine is broken after an update

1. Click the machine on the overview, or run `nightshift report --full`. It says what went wrong and what to do.
2. Put it back:

```bash
nightshift rollback 103                 # to the snapshot made before the update
nightshift rollback 103 --from-backup   # to the latest backup; everything after it is lost
nightshift rollback 103 --release       # include it in the schedule again
```

A machine that was put back is skipped by the schedule until you release it, so the same update does not break it again the next night.

Snapshots made by Nightshift are called `pveupd-` with the date and time. You find them under *Snapshots* in Proxmox as well.

## Nightshift was interrupted

An update that has started inside a machine finishes there, also when Nightshift, the connection or the node it runs on goes away. Afterwards:

```bash
nightshift report                       # what was done, and which machine was cut off
nightshift stop --force                 # only if a run is shown as active and it is not
nightshift check all                    # how everything stands now
```

Then start the run again.

## A host does not come back after a restart

The other hosts stay as they are. `nightshift hosts` shows where it stopped. Repair the host on its console, and move the machines back in Proxmox.

## The web interface does not open

```bash
nightshift web                          # status and address
journalctl -u nightshift-web -n 50
nightshift web on                       # sets it up again
```

The commands work without the web interface.

## A new version of Nightshift does not work

If a new version does not start, the previous one is put back by itself. To choose a version yourself, download it from [the releases](https://github.com/nightshift-pve/nightshift/releases), check its [signature](../SECURITY.md#signed-versions) and run `python3 nightshift install`. Settings and history stay.

## Removing Nightshift

```bash
nightshift uninstall                    # command, schedules and web interface
nightshift uninstall --purge            # or this instead: settings and logs as well, cannot be undone
```

Do this on every node where you installed it. Your machines are not touched. This is what stays behind:

| Where | What |
|---|---|
| Snapshots `pveupd-…` | run `nightshift cleanup --all` before you remove Nightshift, or delete them in Proxmox |
| `/var/lib/pve-update` in Linux guests and on hosts | the helper, and copies of repositories it changed |
| `C:\Program Files\pve-update` in Windows | the helper |
| Tags such as `canary`, `last` and `noupdate` | ordinary Proxmox tags |
| The account `nightshift` on machines outside Proxmox | delete the account, `/home/nightshift`, `/usr/local/lib/nightshift` and `/etc/sudoers.d/nightshift` |
