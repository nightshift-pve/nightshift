# Contributing

Thanks for helping. Bug reports with a log are just as welcome as code.

## Build and test

```bash
python3 src/build.py        # writes ./nightshift
python3 src/test/run.py     # every test group
python3 src/test/run.py mail api   # only groups with these words
```

The tests imitate a Proxmox cluster with its guests. They need Python 3.9+, Node.js and OpenSSL, and never touch a real cluster. Set `PWSH` to a PowerShell 7 binary to include the Windows groups.

On GitHub every change also runs on real systems: `src/test/real_linux.sh` updates throwaway Debian, Ubuntu and Alpine containers, `src/test/real_cluster.sh` builds a Proxmox VE cluster of three nodes and lets Nightshift update it and restart every host, and `src/test/real_windows.ps1` looks for updates on Windows Server with Windows PowerShell 5.1. Ruff, ShellCheck, ESLint and PSScriptAnalyzer check the sources.

## How it fits together

| File | What |
|---|---|
| `src/main.py` | the frame: version, start, and the place of every part |
| `src/cluster.py`, `src/lock.py` | nodes, guests and how to reach them; one run at a time, back to a snapshot |
| `src/worker.py` | carries out a run: order, pairs, test group, when to stop |
| `src/guest.py`, `src/inside.py` | one guest from start to finish, and talking to the agent in it |
| `src/pairs.py` | whether the other of a pair is well before one is touched |
| `src/net.py`, `src/restart.py`, `src/reach.py` | the way back, restarting and looking whether all is well, getting into a machine |
| `src/apps.py` | apps from community-scripts |
| `src/settings.py`, `src/config.py`, `src/software.py` | settings and their explanation, reading and checking them, names of software |
| `src/commands.py`, `src/report.py`, `src/help.py` | command line, what a run looks like, help |
| `src/agent.sh`, `src/agent.ps1` | what runs inside a guest or host |
| `src/hosts.py`, `src/round.py`, `src/haos.py` | hosts, patch round, Home Assistant |
| `src/web.py`, `src/web/` | web interface |
| `src/api.py`, `src/follow.py`, `src/mail.py` | API, follow-up checks, reports |
| `src/newer.py` | looking for a new version and installing it |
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

Raise `VERSION` in `src/main.py`, add the changes to `CHANGELOG.md`, merge, and push the tag `v<version>`. The workflow makes a draft. `./release.sh <version>` compares it with the source, signs it and publishes it. Making your own version that updates from your own repository? Change `RELEASES` and `SIGNERS` in `src/newer.py`.

## Your code stays yours

You keep the copyright on what you write. By contributing you agree to two things:

1. Your contribution is published here under the AGPL-3.0-or-later, and stays available that way.
2. You give the maintainer, Mark Frelink, a permanent, worldwide, royalty-free, non-exclusive right to use, change and pass on your contribution under other terms as well, including in a paid edition of Nightshift, and to let a successor of the project do the same.

You also confirm that you wrote it yourself, or may pass it on like this. If you work on it for an employer, check that they agree.

To confirm, put this line in your pull request: `I agree with "Your code stays yours" in CONTRIBUTING.md.` Without that line it cannot be merged. Rather not? An issue with a clear description helps just as much.
