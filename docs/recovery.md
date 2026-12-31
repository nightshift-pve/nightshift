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

A host that did come back but is not in order stays in the maintenance mode of HA, so HA puts nothing on it. Once it is well, restart it again with `nightshift hosts restart NODE`, or end the maintenance yourself:

```bash
ha-manager crm-command node-maintenance disable NODE
```

## The node with Nightshift is lost while hosts are being restarted

When that node starts again, Nightshift goes on where it was and tidies up. If it never comes back, look on another node at what is still switched on for the restart:

```bash
ha-manager status                       # a host in maintenance mode that you did not put there
ha-manager crm-command node-maintenance disable NODE
ceph osd unset noout                    # only with Ceph, and only if you did not set noout yourself
nightshift stop --force                 # frees the lock of the lost node
```

Machines that could not move and were turned off for the restart are still off: turn them on in Proxmox.

## The web interface does not open

```bash
nightshift web                          # status and address
journalctl -u nightshift-web -n 50
nightshift web on                       # sets it up again
```

The commands work without the web interface.

## A new version of Nightshift does not work

If a new version does not start, the previous one is put back by itself. To choose a version yourself, download it from [the releases](https://github.com/nightshift-pve/nightshift/releases), check its [signature](../SECURITY.md#signed-versions) and run `python3 nightshift install`. Settings and history stay.

### Going back to an older version

All nodes read `/etc/pve/nightshift.toml`. Up to 5.42 a node that finds a setting there that it does not know starts nothing at all, until it is gone. So before you go back, take out what the older version does not know. Do this on the node with the newest version.

1. Going back to before 5.43: switch off trying on copies and updates through the host. What is switched off, or has its default value, also leaves the file.

   ```bash
   nightshift round set --rehearse off --rehearse-from 01:00 --rehearse-until 06:00
   nightshift gateway                      # which machines use this
   nightshift gateway ID off               # for each of them
   nightshift connect off                  # an older version does not know the central overview, and fetches its updates itself
   ```

2. Going back to before 5.42 as well: `nightshift resume` when the cluster is paused, and `nightshift round set --week 3` when the patch round follows Microsoft's update day.
3. Look in `/etc/pve/nightshift.toml`, and in `/etc/nightshift.toml` on each node, and remove what is still there: `gateway`, `gateway_sources`, `rehearse_age`, `rehearse_sources` and everything that begins with `rehearse` under `[round]`. Before 5.42 also `after` under `[round]`, and a `pause` that is not just two dates.
4. Install the older version, on every node.
5. If `nightshift-rehearse.timer` is still there, remove it: an older version does not know it.

   ```bash
   systemctl disable --now nightshift-rehearse.timer
   rm -f /etc/systemd/system/nightshift-rehearse.service /etc/systemd/system/nightshift-rehearse.timer
   systemctl daemon-reload
   ```

`nightshift config` says on every node whether the settings are right.

### One node is behind

A new setting is only saved when every node that has Nightshift knows it. If not, you hear which node to update first. A node that is off, or does not answer, counts as not known. From 5.43 on a node skips a setting it does not know and says so on the overview, in every run and with `nightshift config`. A machine with a rule it does not know is only checked there, not updated.

## Removing Nightshift

```bash
nightshift uninstall                    # command, schedules and web interface
nightshift uninstall --purge            # or this instead: settings and logs as well, cannot be undone
```

With `--purge` the settings of the cluster stay as long as another node has Nightshift, or does not answer. The files are named, so you can delete them yourself. On the last node `--purge` also ends the link with the central overview, and with it fetching updates there.

Do this on every node where you installed it. Your machines are not touched. This is what stays behind:

| Where | What |
|---|---|
| Snapshots `pveupd-…` | run `nightshift cleanup --all` before you remove Nightshift, or delete them in Proxmox |
| `/var/lib/pve-update` in Linux guests and on hosts | the helper, and copies of repositories it changed |
| `C:\Program Files\pve-update` in Windows | the helper |
| Tags such as `canary`, `last` and `noupdate` | ordinary Proxmox tags |
| The account `nightshift` on machines outside Proxmox | delete the account, `/home/nightshift`, `/usr/local/lib/nightshift` and `/etc/sudoers.d/nightshift` |
