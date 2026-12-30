# Security

Nightshift runs as root on your cluster, so please report problems privately: **Security → Report a vulnerability** on this repository. Do not open a public issue.

Include the version (`nightshift version`) and how to reproduce it. Remove names, addresses and keys first.

Only the latest version gets fixes.

## Signed versions

Every version from 5.34.0 on is signed. Only the maintainer has the key to sign with, and it is kept off GitHub: someone who gets into the repository still cannot make a version that Nightshift accepts. Nightshift only installs a new version by itself, with one click or with `self-update`, if the signature is right. The very first install has no older version to do that check, so do it yourself:

```bash
U=https://github.com/nightshift-pve/nightshift/releases/latest/download
curl -fLO $U/nightshift && curl -fLO $U/nightshift.sig && curl -fLO https://nightshift-pve.app/release.pub &&
openssl dgst -sha256 -verify release.pub -signature nightshift.sig nightshift && python3 nightshift install
```

This tells you that the file was not changed on the way or among the releases. It does not help against somebody who can write in this repository itself: the page with the key is made from it, and so is this text. To rule that out as well, compare the fingerprint with one you got another way or at another time, such as from an installation you already have.

The same key is in [`release.pub`](release.pub) in this repository and at `https://nightshift-pve.app/release.pub`. Its fingerprint:

```
$ openssl pkey -pubin -in release.pub -outform DER | sha256sum
5ff521a5e127ca9d55013fe71ee2d8e13b3bc51f6e4f580e60b8b46250ee0ddf
```

An administrator who is signed in as `root@pam` can still upload a file without a signature, such as one you built yourself.

## Machines without internet

With `gateway` on, a machine gets its updates through its own host. For as long as the update takes there is one way out, to the package sources of that machine: only the names it had at the first update after turning this on, only ports 80 and 443, and only public addresses, unless you name a source in your own network. What to know:

- HTTPS stays closed, so only the name is looked at. A machine can put anything in what it sends to such a server.
- During the update everybody inside the machine can use that way out, not only the package manager.
- A VM has a temporary network card for that time, on a network of its own with nothing else on it.

Turn it on only for a machine that may talk to its package sources.

A cluster that reaches nothing but Nightshift Business can fetch its updates there (`nightshift connect --through on`, off by default). The gateway stays the same, only its way out is another: it gets a ticket for one update, never the token of the cluster. HTTPS stays closed to the other side, and packages and versions of Nightshift are checked here as always. While a host itself is updated, every program on that host can use its way out, to the names of that update. Everything about it is in [link.md](docs/link.md).

## Machines outside Proxmox

`nightshift external setup NAME` makes an account `nightshift` there that comes in with the SSH key of your nodes. It may start one program as root, [`door.sh`](src/door.sh), and that only accepts looking, updating, repairing and restarting. No shell, no other commands, no tunnels, no removing of software. A new version of that program has to carry the signature of a release, so somebody who takes over a Proxmox node does not get root on those machines through Nightshift.
