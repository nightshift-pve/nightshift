# Changes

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
