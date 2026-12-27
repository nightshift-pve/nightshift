# Security

Nightshift runs as root on your cluster, so please report problems privately: **Security → Report a vulnerability** on this repository. Do not open a public issue.

Include the version (`nightshift version`) and how to reproduce it. Remove names, addresses and keys first.

Only the latest version gets fixes.

## Signed versions

Every version from 5.34.0 on is signed. The key is not on GitHub. Nightshift only installs a new version by itself, with one click or with `self-update`, if the signature is right. The very first install has no older version to do that check, so do it yourself if you want to be sure:

```bash
curl -fLO https://github.com/nightshift-pve/nightshift/releases/latest/download/nightshift.sig
curl -fLO https://raw.githubusercontent.com/nightshift-pve/nightshift/main/release.pub
openssl dgst -sha256 -verify release.pub -signature nightshift.sig nightshift
```

An administrator who is signed in as `root@pam` can still upload a file without a signature, such as one you built yourself.

## Machines outside Proxmox

`nightshift external setup NAME` makes an account `nightshift` there that comes in with the SSH key of your nodes. It may start one program as root, [`door.sh`](src/door.sh), and that only accepts looking, updating, repairing and restarting. No shell, no other commands, no tunnels, no removing of software. A new version of that program has to carry the signature of a release, so somebody who takes over a Proxmox node does not get root on those machines through Nightshift.
