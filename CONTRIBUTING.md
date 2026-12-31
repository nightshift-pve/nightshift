# Contributing

A bug report with a log helps a lot, and ideas are welcome: [open an issue](https://github.com/nightshift-pve/nightshift/issues/new/choose). Code from others is not taken in, so please no pull requests. You may of course change your own copy, the licence is there for that.

## Build and test

```bash
python3 src/build.py        # writes ./nightshift
python3 src/test/run.py     # every test group
python3 src/test/run.py mail api   # only groups with these words
```

The tests imitate a Proxmox cluster with its guests. They need Python 3.9+, Node.js and OpenSSL, and never touch a real cluster. Set `PWSH` to a PowerShell 7 binary to include the Windows groups.

On GitHub every change also runs on real systems: `src/test/real_linux.sh` updates throwaway containers of Debian, Ubuntu, Alpine, Fedora, Rocky, AlmaLinux, CentOS Stream and Arch, `src/test/real_upgrade.sh` takes Debian and Ubuntu to their next version, `src/test/real_cluster.sh` builds a Proxmox VE cluster of three nodes and lets Nightshift update it and restart every host, and `src/test/real_windows.ps1` updates Windows Server with Windows PowerShell 5.1. `src/test/real_winvm.py` starts a whole Windows Server in a virtual machine and lets Nightshift install a real cumulative update with its restarts, also on a domain controller; `.github/workflows/windows.yml` does that once a month. `src/test/real_rehearse.sh` is for whoever changes something about rehearsing on a copy: it installs a Proxmox VE with a container and a VM, lets Nightshift try updates on a copy, kills it and takes the power away halfway, and looks whether the answer is right and nothing is left. `src/test/real_gateway.sh` does the same for updating machines without internet through their host: is there only that one way out, only during the update, and is it gone after the program was killed or the power went? `src/test/real_through.sh` does it for a whole cluster without internet that is updated through a central overview (`docs/link.md`), and needs a program that plays the other side. All three need a throwaway computer with KVM. Ruff, ShellCheck, ESLint and PSScriptAnalyzer check the sources.

## How it fits together

| File | What |
|---|---|
| `src/main.py` | the frame: version, start, and the place of every part |
| `src/cluster.py`, `src/lock.py` | nodes, guests and how to reach them; one run at a time, back to a snapshot |
| `src/shared.py` | writing the settings that all nodes share: one writer at a time, and nothing an older node does not know |
| `src/worker.py` | carries out a run: order, pairs, test group, when to stop |
| `src/guest.py`, `src/inside.py` | one guest from start to finish, and talking to the agent in it |
| `src/pairs.py` | whether the other of a pair is well before one is touched |
| `src/net.py`, `src/restart.py`, `src/reach.py` | the way back, restarting and looking whether all is well, getting into a machine |
| `src/works.py` | what must work on a machine, before and after |
| `src/rehearse.py` | trying the updates on a copy first: from choosing the backup to good, bad or cannot be judged, and taking away the copy and nothing else |
| `src/doors.py` | updating a machine without internet through its host: what is possible, opening one way out for one task, and closing it again whatever happens |
| `src/closed.py` | a closed network on a node, with a gateway that only lets through what is on a list; every use has a name of its own |
| `src/apps.py` | apps from community-scripts |
| `src/settings.py`, `src/config.py`, `src/software.py` | settings and their explanation, reading and checking them, names of software |
| `src/commands.py`, `src/report.py`, `src/help.py` | command line, what a run looks like, help |
| `src/agent.sh`, `src/agent.ps1` | what runs inside a guest or host |
| `src/hosts.py`, `src/round.py`, `src/haos.py` | hosts, patch round, Home Assistant |
| `src/web.py`, `src/web/` | web interface |
| `src/api.py`, `src/follow.py`, `src/mail.py` | API, follow-up checks, reports |
| `src/newer.py` | looking for a new version and installing it |
| `src/attacked.py` | which waiting updates close a flaw that is being attacked now |
| `src/external.py`, `src/door.sh` | machines outside Proxmox: confirming a backup, and the restricted account |
| `src/lang.py`, `src/lang/` | languages: every text with its translation |

`build.py` joins everything into one file, in the order of `PARTS`. The parts share one namespace, so nothing is imported between them.

## House rules

- Python standard library only, valid on Python 3.9.
- Comments, tests, commits and issues are in English.
- Texts the user sees are written in Dutch in the source, which is the key, and translated in `src/lang/*_en.txt` as `Dutch|English`. English is what people get by default. For a new text you add one line there. Forgotten? The build stops for the web page, and the `language` tests fail for the rest.
- `agent.ps1` stays ASCII and valid on PowerShell 5.1.
- No names, numbers or habits of one environment in the code: recognise, do not list.
- Every fix comes with a test that fails without it.

## Releasing

Raise `VERSION` in `src/main.py`, add the changes to `CHANGELOG.md`, bring the site along (`python3 src/demo.py` and `src/docs.py`), merge, and push the tag `v<version>`. The workflow makes a draft. `./release.sh <version>` looks whether all tests and checks of that commit on `main` are done and good, compares the draft with the source, signs it and publishes it. Is a test still running, or was it cancelled? Then it stops: wait, or run it again, and start it once more.

Making your own version that updates from your own repository? Change `RELEASES` and `SIGNERS` in `src/newer.py`.

### Another key to sign with

Installed versions only believe the keys in `SIGNER_KEYS` (`src/newer.py`), one per line. The first one is also in `release.pub`, `site/release.pub` and, as a fingerprint, in `SECURITY.md`.

- **Have a spare one before it is needed**: its public half on the second line, its secret half kept apart from the first. The releases stay signed with the first. An installed version looks at the newest release only, so a key that was not in it already is no use to it.
- **The key in use got out, or is lost**: sign the next release with the spare one. Put that in front and in those three places, take the old one out, and put a new spare one behind it. Every version that knew the spare one updates by itself. An older one refuses the new release: there everybody installs once by hand, with the check in `SECURITY.md`. Say so in a security advisory.
