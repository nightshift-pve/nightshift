# How a cluster and Nightshift Business talk

Version 1. Both sides are ours: the cluster side is open source and lives in Nightshift (`src/link.py`), the other side is Nightshift
Business (`business/link.py`, closed). This file is the only truth about what goes over the line. Change it first, then both sides.

## Rules that never bend

1. **The cluster calls, Business answers.** Nothing ever connects to a cluster, so no customer opens a port.
2. **The cluster decides what is allowed.** `may` is `view` or `update`, set on the cluster by an administrator, and checked there for every
   task. Business only shows it. Default: `view`.
3. **A task is one word**: `check`, `update` or `stop`, for all machines or a list of numbers, `approve` for the monthly round of one
   month, or `rehearse`, on or off: whether that round is tried on copies first. That switch is the only setting it can change. No flags, no commands, no software, no hosts, no restores, no power. How an update goes (snapshot, restart, rollback)
   follows the settings of that cluster.
   Whoever breaks into Business can at most start an ordinary update on a cluster that allows it, or hold updates up; see "Tasks" for how far
   that goes.
4. **No secret of the cluster goes along**: no keys, addresses for messages, settings, accounts, logs or commands.
5. Neither side believes the other: sizes, types and values are checked on arrival, unknown fields are ignored, text is only ever text.

## The line

HTTPS, TLS 1.2 or newer, `POST` with JSON, by default on port 8443, on a certificate Business made itself for ten years. The pairing
code holds the SHA-256 of that certificate (DER). The cluster compares it right after the handshake, **before it sends anything**. Without
a fingerprint in the code (Business behind a proxy with a public certificate) the ordinary check of the name and the certificate applies.
Behind a proxy all clusters come from one address, so wrong tokens of one would keep all of them out. Under *Settings, General* an administrator
fills in the address of that proxy; from that address, and from no other, Business reads the last address in `X-Forwarded-For` and counts for that.
The proxy that is set in Proxmox (Datacenter, Options) is used like Nightshift does for its other questions. No redirects are followed.

Limits: a body is at most 4 MB, an answer at most 256 KB, 30 seconds for all of it. A body over 8 KB may be packed with gzip
(`Content-Encoding: gzip`); unpacked at most 8 MB, which is room for more than 5000 machines. A beat and the other short questions are at
most 64 KB, and unpacked 128 KB.
Business takes at most 5000 machines, 100 nodes and 20 runs in a report, unpacks one large report at a time, and answers 60 questions
a minute of a cluster. Any answer that is not described here (400, 413, 429 when it is too often, 503 when it is busy) means: no answer, wait longer.

## Pairing

Business makes a **pairing code**: `nsb1.` + base64url without `=` of `{"u": "https://192.0.2.10:8443", "f": "<64 hex or empty>", "c": "<43 characters>"}`.
It works once, for one hour; Business keeps only a hash of `c`.

`POST /1/pair` `{"code": c, "cluster": "atlas", "version": "5.42.0", "may": "view"}`
→ `200 {"id": "c_<16 hex>", "token": "<43 characters>"}`, or `403 {"error": "code"}`.

The cluster keeps `u`, `f`, `id` and `token` in a file only root can read, on all nodes. Business keeps only a hash of the token.
All other calls carry `Authorization: Bearer <id>.<token>`. `401 {"error": "unknown"}` means: disconnected over there. The cluster then says so
on its screen, stops sending and asks again once an hour.

`u` holds an IP address or a name; an IP address is the normal way, because a name is often not found at a customer. With a fingerprint the
name in the certificate does not matter, so both work with the same certificate.

## Another address

Business may move, or a cluster may have to reach it another way. That is arranged on the cluster, by an administrator there:
`nightshift connect --address 192.0.2.20:8443` (without a port: 8443). The cluster first asks a beat at the new address, with the certificate and the token it has.
Only when that is answered as it should be, the new address is kept; otherwise the old one stays. Nothing changes in Business.

Business can never ask for this, on purpose: whoever breaks in there could otherwise send every cluster to a server of their own. The
fingerprint stays too, so going from an address with a fingerprint to one without (a proxy with a public certificate), or back, takes a new
pairing code.

## Every 30 seconds

Only the node that has the web interface does this.

`POST /1/beat` `{"v": 1, "sum": "<sha256 of the last report that arrived, or empty>", "done": [...], "may": "view", "running": null, "time": 1798470000}`
→ `200 {"send": false, "tasks": [...], "every": 30, "runs": []}`

- `send: true`: Business does not have this report, send it.
- `runs`: finished runs of which Business wants to know how they went, see "How a run went". A cluster that does not know this field ignores it.
- `every`: seconds until the next time, the cluster keeps it between 10 and 300. While a run is active 10 is usual.
- `running`: null or `{"type": "update", "done": 3, "total": 21, "since": 1798470000}`.
- `done`: what became of tasks since last time: `{"id": "t_…", "ok": true, "text": "started"}`. Repeated until a beat got through.
- `time`: the clock of the cluster, here and next to a report. Business only uses it to tell people that the two clocks differ, from 2 minutes on. A
  cluster that leaves it out of a beat is older.
- `through`, in the question and in the answer: see "A way out".
- No answer: wait longer each time, up to 5 minutes, with some chance in it so a thousand clusters do not come back at the same second.

`POST /1/report`, when something changed, and at least once an hour → the same answer as a beat. `sum` is over the exact JSON bytes
before packing, without `time`: the cluster makes the report with sorted keys and compact separators, takes the sum, then sends
`{"sum": "...", "time": 1798470000, "report": {…}}`. Business takes the sum over `report` written the same way (Python: `json.dumps(report,
sort_keys=True, separators=(",", ":"), ensure_ascii=False)`) and refuses a difference with `400 {"error": "sum"}`.

`report`:

```
{"v": 1, "cluster": "atlas", "version": "5.42.0", "language": "nl", "may": "view",
 "nodes":    [{"name": "node-01", "online": true, "pve": "9.1.4"}],
 "machines": [ … exactly as GET /api/v1/machines gives them, plus "notes": ["…"], at most 5 … ],
 "runs":     [ … the last 20, exactly as GET /api/v1/runs gives them … ],
 "next":     {"at": 1798470000, "type": "update"} or null,
 "missed":   false,
 "planned":  [{"at": 1798470000, "name": "Update: Linux"}, …],
 "round":    {"month": "2027-01", "state": "approve", "asks": true, "begin": 1800133200, "end": 1800183600,
              "test": {"state": "ok", "ok": 4, "failed": 0}} or null,
 "approved": {"by": "anna", "at": 1799900000, "via": "business"} or null,
 "rehearsals": {"on": true, "from": "2027-01", "nights": [1799722800, 1799809200], "busy": "web01", "machines": [
              {"id": "101", "name": "web01", "state": "bad", "why": "…", "waits": true,
               "last": {"at": 1800010000, "result": "bad", "text": "…", "updates": 12, "notes": ["…"]} or null}]},
 "paused":   {"until": "2027-01-20", "why": "…"} or null,
 "flaws":    {"CVE-2026-00001": "2026-11-17"}}
```

Texts in it (`text`, `reason`, `notes`, the names in `planned`) are in the language of the cluster. `missed`: a schedule that should have run
did not. `planned`: the rounds that update in the next weeks, at most 20; the name can hold names of machines, and may be empty. A cluster
that leaves it out is older: then only `next` is known. `flaws`: the flaws that were named in the answers about runs (see below), with the day
CISA put them on its list of flaws that are attacked; at most 200. It comes in the first report after the answer that names them.

`gateway`, per machine: true when it gets its updates through its own host, because it has no internet or may not have it. During an update there is then
one way out, to the package sources of that machine and to nothing else. It says how it is set, not that a way out is open now. Business only shows it;
turning it on or off is done on the cluster. When an update cannot go that way, the result is `skipped` with the reason in `text`. A cluster that
leaves it out is older: then it is not known.

### The monthly round

`round` is the round that runs now or comes first; null when there is none, or when it is off. A cluster that leaves it out is older.

- `month`: the month it belongs to. `begin` and `end`: seconds, the time in which the machines outside the test group are updated.
- `state`: `wait` (planned), `approve` (waits for approval), `busy`, `held` (stands still because something went wrong) or `paused`.
- `asks`: true only while it waits for approval, so the test group is done or its time has passed. `state` can then also be `held` or `paused`.
- `test`: how the test group went: `state` is `wait`, `busy`, `ok`, `bad`, `late` (its time was over) or `none` (there is no test group), with how many
  machines went well and how many did not.

`approved` is about that same round: who approved it, when, and where: `via` is `cluster` (there, on the screen or the command line) or `business`
(a task from here). `by` is `user` or `CLI` when it was somebody on the cluster itself: no accounts go over the line. Null when nobody did, or when
it does not count any more. An approval counts for one round of one cluster. **One that came from here lapses when the result of the test group
(`test`) changes afterwards, or when the round itself does**: when it starts, its settings, or whether it leaves alone what went wrong on a copy.
Then `approved` is null and `asks` is true again. One that was given on the cluster itself counts for the whole
round, also when it was given beforehand. Letting a round go on after something went wrong is an approval too, but it does not replace one that
still counts.

### Tried on a copy first

`rehearsals`: before the monthly round every machine can be updated on a copy of itself first, in the nights before. A cluster that leaves it out
is older and cannot do this. Copies themselves are never in a report: not here, not in `machines`, not in `runs`. Only when one could not be taken away,
`why` of its machine says so for as long as it is there: the data of that machine is in it.

- `on`: whether it is switched on for the round. `from`: the first month of which the round looks at the results; empty when it is off.
- `nights`: for the round in `round`: when each night in which copies are tried ends, in seconds, at most 30, also those that are over. Empty when that
  round does not look at the results. A night after which nothing was heard for a day can have results that were never told: only the last time of a
  machine goes along.
- `busy`: the name of the machine of which a copy is being tried now, or empty.
- `machines`: when it is on, every machine that goes along in the round; when it is off, only those that were tried by hand. At most 5000.
  - `state`: what it means today. `good`, `bad`, `unknown` (cannot be judged), `never` (not possible with this machine), `go` (somebody on the
    cluster chose to update it without), or `wait` (its turn is still to come). `why`: the reason, may be empty.
    A machine that went well and got newer updates since is not `good` today: those were not tried. During the nights it is `wait`, because it gets
    another turn, and from the moment that the round begins `unknown`; `why` names the updates. `last` still says that it went well.
  - `waits`: true when the round leaves this machine alone until somebody on the cluster chooses. That is only so for a `bad` one from the first of the nights on,
    and for an `unknown` one from the moment that the round, or its test group, begins.
  - `last`: how the last time went, or null. `result` is `good`, `bad`, `unknown` or `never`. `ran`: whether the update began in the copy. `unknown` with false
    was not carried out: no backup, no room, or the copy did not start; with true there is too little proof. An older cluster leaves `ran` out. `updates`: how
    many updates were placed on the copy. `notes`: at most 5, and one of them says which services and ports were
    looked at, and of when the backup was. A machine is tried at most once a night, so Business keeps each of them by machine and `at`.

`paused`: nothing starts by itself on this cluster. `until`: the day on which it goes on by itself, or null: until somebody ends it. `why` may be empty.

## How a run went

An answer to a beat or a report may hold `"runs": ["<id>", …]`, at most 5: of these finished runs Business has no details yet. Only numbers
of runs that this cluster put in its own report count. The cluster answers one by one, also when it is `view` (it is only looking):

`POST /1/run` → `200 {}`
```
{"id": "...", "found": true,
 "machines": [{"id": "101", "name": "web01", "type": "container", "result": "ok", "text": "…", "started": 1798470000, "ended": 1798470240,
               "updated": 12, "security": [["openssl", 1798300000, ["CVE-…"]], …], "more": 0}]}
```

- `result`: as in the details of a run in the API: `ok`, `up_to_date`, `attention`, `failed`, `rolled_back`, `skipped`, `aborted`.
- `started`, `ended`: seconds, or null. `updated`: how many updates were placed.
- `security`: per security update that was placed: its name (at most 120 letters), since when this cluster saw it waiting, and the flaws it
  closes that are attacked now (usually none, at most 20). At most 500 per machine, and the number that was left out in `more` (0: nothing).
  - "Since when" is the first check that saw it, not the day it came out. It is null when it was already waiting at the first check.
  - Flaws are only known for packages from Debian and Ubuntu themselves. An update that closes one is in this list, also when it was not
    marked as a security update.
- `found: false`, with an empty list of machines, when the run is no longer there, for instance because another node took over. Business then
  stops asking.
- Texts are cleaned like those in the report. The limits are those of a report: 4 MB, unpacked 8 MB, 5000 machines. Of one run Business keeps at
  most 40 000 security updates and counts the rest in `more`; of all runs in a month at most 500 000 machines and security updates together. Of a
  run after that it only knows the count.

Business asks about updates, upgrades, repairs and restarts, the ones it asked least first and then the newest. Without an answer it asks once
more after ten minutes, and from then on once a day. The first answer counts and is never replaced. The cluster sends one answer at a time and
the same one not again within a day; it leaves out a run that is still going. After 400 or 413 it goes on with the next one, after another
error it stops and waits until it is asked again. An older cluster does not answer: nothing breaks, and the report for the customer then says
what is not known.

`POST /1/leave` `{}` → `200 {}`: the cluster goes away by itself. Business keeps the history.

## Tasks

`{"id": "t_<16 hex>", "do": "check" | "update" | "stop", "machines": null | ["101", "102"], "until": 1798470600, "by": "anna"}`
`{"id": "t_<16 hex>", "do": "rehearse", "on": true, "until": 1798470600, "by": "anna"}`
`{"id": "t_<16 hex>", "do": "approve", "month": "2027-01", "test": {"state": "ok", "ok": 4, "failed": 0}, "until": 1798470600, "by": "piet"}`

The cluster carries a task out only if: `may` is `update` (`check` too: it asks load of a cluster), `do` is one of the five words, `until`
is in the future and at most 15 minutes away, and this `id` was not here before (the last 1000 are kept). Machines it does not know are
refused as a whole. `by` is only shown and logged, at most 64 characters. Everything goes through the same door as a task of the API, with
its checks, its queue, its rest period and "wait until I release it". Every task, also a refused one, is in the log of the cluster.

`update` for several machines is a group on the cluster, like `update` for all of them: when it has a test group (tag `canary`), that one goes first and the rest waits the
days that are set there. One machine on its own is somebody's choice and goes at once, for at most 5 of those in a day; after that they wait as well. A cluster carries out at most
60 tasks in an hour. So whoever breaks into Business and tells every cluster to update everything, reaches only the test group where there is one, and people have days to stop the rest.
An administrator can also say between which hours updates may come from here (`nightshift connect --hours 22:00-06:00`, always by default). Outside them the cluster refuses `update`
with the hours in its answer, and what began inside them begins nothing new after the end. The round keeps its own times.
Without a test group there is no such delay: all guests of that cluster are updated, with its own limit on failures.

`stop` only stops an ordinary run of guests, a check or an update. Work on hosts, a restore or anything else that was started on the cluster
goes on, and the task is refused.

`approve` says that somebody approved the round of `month`; `by` is who. `test` is what that person saw. The cluster refuses it when `month` is not the
month of its round, when that round does not ask for approval, or when `test` is not the result of now: then somebody has to look again. It starts
nothing itself: the round goes on at its own time, with its own settings. Those may include the hosts, so there an approval from here also lets the hosts go. It does not wait in the queue for tasks. An older cluster refuses the word.
Business sends nothing when somebody declines: the round keeps waiting. On a cluster with `may` set to `view` approval is given on the cluster itself.

`rehearse` switches trying on a copy on or off for this cluster, and nothing else: which nights, from when until when, how old a backup may be and which
sources a copy may reach are settings of the cluster. It is refused when the monthly round is off, except for switching off. An older cluster refuses the word;
Business does not offer it to a cluster without `rehearsals` in its report. An administrator of the cluster can always switch it off there. When the cluster
is disconnected, on either side, it goes off, and the round goes on as it did before.

What somebody who broke into Business could do with it:

- Switch it on. Then copies are made at night, one at a time in the whole cluster, only with enough free memory and space, in a closed network, and taken away
  again. The danger is not the copy but the waiting: a machine without a good result is left alone by the round. So switching on
  counts only for a round of which **all nights are still to come**; for one that is closer it changes nothing. Nobody can hold up the round of this weekend
  with it. Until the next one, everybody can see that it is on: on the page of the round there, in the log, and in Business.
- Switch it off. Then a round goes as it goes without copies: with the test group, the snapshot and the approval of that cluster.
- Not: choose that a machine goes along in spite of a bad result. That is only possible on the cluster itself: on its page of the round, or with
  `nightshift rehearse ID --go`.

And with the other tasks, on a cluster that allows updates from there: start an update, or approve a round in any name. The cluster cannot see who
clicked, only that it was Business. It checks that the round asks for it, the month and the result of the test group, and writes down that it came from there.
An approval that does not depend on Business is given on the cluster itself, with `may` = `view`: then it refuses every task.

`until` is written by the clock of Business, 10 minutes ahead, and judged by the clock of the cluster. So tasks are refused when the cluster is more than 5 minutes
behind, or 10 ahead. The reason then names the clock.

A cluster may refuse a task when its queue is full of tasks from here. That is an ordinary answer (`ok: false` with the reason in `text`).

Business offers a task until the cluster has said what became of it or `until` has passed.

## A way out: a cluster that has no internet at all

Updating through the host needs a host that does have internet. When the nodes only reach Business, they can get their updates through Business. This is off
until somebody switches it on, **on both sides**, and it is separate from `may`: it is no task, and it gives Business no say over the cluster.

- On the cluster: `nightshift connect --through on`, or on the page of the link. From then on everything Nightshift fetches there goes this way: the packages
  of the nodes, those of machines with `gateway`, those of a copy that is rehearsed (not Windows), the lists of flaws that are attacked, and a new version of Nightshift. Machines that have internet of their own keep using that. A source in
  the own network (`gateway_sources`) stays in the own network. Messages (mail, webhooks) do not go this way.
- In Business: first on the server, by root, `business through on`. That starts a process of its own on a port of its own (8444), so an update of
  Business never opens a port or a way out by itself. Then per cluster, by an administrator, on the page of that cluster.

Every node has to reach both ports of Business. It does not work through a proxy with a public certificate in front of Business (a pairing code without a fingerprint): what
comes after the first answer is not HTTP any more.

### What an attacker would try

It makes a server of the provider into a proxy for its customers. So, before anything else, who could want what:

| Who | Wants | What stops it |
| --- | --- | --- |
| A cluster that was broken into | Use Business to reach any server, or to attack others from its address | Only names an administrator of Business agreed to for that customer, only ports 80 and 443, an amount per day |
| The same | Reach the network of the provider, or the server itself: the pages, the database, the address where a cloud hands out keys | Business looks the name up itself, connects only to a public address, and to the very address it checked. A name that points somewhere else later is looked up and checked again. Networks the server is connected to directly do not count as public |
| The same | Get another site behind an agreed name | HTTPS: the name in the first message has to be the agreed one, and a hidden name (ECH) is refused. HTTP: Business writes the question again itself, with the agreed name, and passes on one question per connection |
| The same | Block the beats, the pages or the updates of other customers | Another process with its own port, threads, memory and limits. At most so many streams and so much per day for one cluster. The line and the pages share nothing with it |
| The same | Fill the register or the screen | At most 50 names in a question, 100 names that wait per customer, and a number of ways per day and per cluster |
| Somebody on the internet | Use it without being a cluster | Nothing is looked up before a ticket was shown that is right. Those who have not shown one have their own few places and ten seconds |
| Somebody who breaks into the gateway on a node, or into this process in Business | The token of the cluster, the register, the key of the line | The gateway only has a ticket, for one update and the names of that machine. The process in Business has an account of its own, no register, no key but its own, and hears which tickets count from the line |
| Business itself, or somebody who broke in there | Put something in the updates | Packages are signed by their maker and checked by the machine, a version of Nightshift is signed and checked on the cluster, the lists come over HTTPS that ends on the cluster. It can hold updates up, as it always could |

What stays possible, and is accepted: at a large network of servers one name can lead to other sites of that same network, inside the closed HTTPS stream, where Business
cannot see it. Whoever controls a cluster can so reach public sites at that network, within the limits, and in the log it shows as the agreed name. And while an
update of a node itself goes on, every program on that node can use its way out, to the names of that update.

### Asking for it

Over the ordinary line, with the token, from the node that does the update. Once per update of one machine:

`POST /1/way` `{"for": "101", "name": "web01", "what": "update", "names": ["deb.debian.org", "security.debian.org"], "seconds": 12600}`
→ `200 {"id": "w_<16 hex>", "ticket": "<43 characters>", "port": 8444, "print": "<64 hex>", "seconds": 12600}`

- `for` and `name`: the number and the name of the machine, or the name of a node. `what`: `check`, `update`, `repair`, `upgrade`, `lists` or `version`. Only for the log.
- `names`: the sources, 1 to 50. Whole names in small letters with a dot in them, no addresses, no stars, nothing under `.local`, `.lan`, `.internal`, `.home.arpa` or `.localhost`.
- `id`: the number under which this update is in the log on both sides. `ticket` works until the update is over, but never longer than `seconds` (at most 12 hours), and not after
  two hours without a stream. Business only keeps a hash of it. The gateway gets the ticket, never the token.
- `port` and `print`: where the streams go, at the address of the line, and the SHA-256 of the certificate over there. That is another one than the certificate of the line.

Otherwise nothing is opened:

- `403 {"error": "names", "names": ["…"]}`: nobody has agreed to these yet. They now wait in Business, with a mark. The answer is all or nothing: an update with half of its sources
  goes wrong halfway. The update is `skipped`, with these names in the reason.
- `403 {"error": "off"}`: not switched on there for this cluster, or not on that server.
- `429 {"error": "amount"}`: the amount of today is used up. `429 {"error": "full"}`: too many updates at once, or in one day. `503 {"error": "away"}`: that process does not answer.
- `404`: an older Business. `400 {"error": "names"}`: a name that is never possible.

`POST /1/done` `{"id": "w_…"}` → `200 {"names": {"deb.debian.org": 48211034}}`: the update is over. The ticket stops, streams that are open are cut, and the answer says how
many bytes went by per name.

### One stream

A connection of its own, to `port`, with TLS 1.2 or newer. The gateway compares `print` before it sends anything.

`POST /1/through`, `Authorization: Way <ticket>`, `{"name": "deb.debian.org", "port": 443}` → `200` with an empty line behind the head, and from there on nothing but the stream.
Business has connected before it says `200`. After that:

- **Port 443**: the first message has to be a TLS hello with exactly this name in it. Nothing goes on before that was seen. Then everything passes in both directions, unread.
- **Port 80**: one question, `GET` or `HEAD`, without a body, for this very name. Business writes it again with `Connection: close`, and after it only the answer passes.
  A redirect is just an answer: the machine then asks for a new stream, and that name has to be on the list too.

`401`: this ticket does not count (any more). `403 {"error": "name"}`: not on the list of this update. `403 {"error": "address"}`: it does not lead to a public address. `502`: no answer over
there. `429 {"error": "streams"}` or `{"error": "amount"}`. `503`: too many of everybody together.

An address is public when it is in the ordinary public ranges and nothing else: not private, link-local, loopback, multicast, reserved or for documentation, not the shared range of
providers (100.64.0.0/10), not one inside a network the server has a card in, not the server itself, and no IPv6 address that hides an IPv4 one (mapped, 6to4, Teredo, NAT64).
Of a name with more addresses only the public ones count.

Limits: 16 streams at once per cluster and 128 in all, a stream that is silent for 60 seconds or older than an hour is closed, and an amount per day for each cluster (20 GB until an
administrator chooses another number) and for all of them together.

### When it ends

Business looks every second whether each way may still be there. Disconnecting a cluster, switching it off on either side, taking a name off the list, or moving the cluster to a customer without
these names cuts the streams at once. When that process has not heard from the line for ten seconds, it cuts everything. The cluster looks too, every few seconds, and closes its gateway when the
switch is off there.

What breaks off is a download. The machine downloads first and installs after that, so nothing was changed; Alpine is the exception, it installs one package after the other. The result
says why the way out ended. The next update asks again.

### Telling each other

- A beat has `"through": true` or `false`: how the switch of the cluster stands. A cluster that leaves it out is older and cannot do this.
- The answer to a beat or a report has `"through": true` when it may be used there, `false` when not. A Business that leaves it out is older.
- The log of the run on the cluster has the number, the names and the amounts. Business has one line per update in its history: which cluster, which machine, when, which names and how much.

A store of packages on the side of Business would spare the line, and can come later without changing any of this.
