#!/bin/bash
# Lets the real program update a whole cluster without internet through the central overview (docs/link.md, "A way out"), on a real Proxmox VE that reaches nothing but
# two ports of that one address, and breaks it off halfway: at the other side, over there altogether, and here.
# Usage: real_through.sh DIR FILE PART OVER (DIR: room for the disks, about 30 GB, FILE: the built nightshift, PART: node = the node itself, a Debian and an Alpine container,
# with what is refused first, looked at from the inside, and the logs; node-cut = the update of the node broken off; container = that of a container, and the licence over there
# ends; vm = a VM, from the inside, and switched off halfway; vm-killed = the other side and the program killed during the update of a VM).
# OVER is the program that plays the other side, at 10.9.0.2 on br0: make, wall, code, on, off, agree, slow, fast, kill, start, expire, task ID, seen, log, leaks WORD…
# "void" is a check that found nothing wrong, but says nothing, because what it is about did not happen.
# Needs root, /dev/kvm, qemu, genisoimage. Changes the network of the computer it runs on: only for a throwaway one.
# shellcheck disable=SC2034  # bad, t0 and void are for the functions of real_gateway.sh
set -u
bad=0; t0=$SECONDS; void=; here=$(dirname "$(realpath "$0")")
# The Proxmox and the machines are those of real_gateway.sh, so there is one of each
part_of() { sed -n "$1" "$here/real_gateway.sh"; }
eval "$(part_of '/^say() {/,/^finish() {/p')"; declare -F say t has finish >/dev/null || { echo "real_gateway.sh is not what it was"; exit 2; }

if [ "$1" != inside ]; then
[ "$(id -u)" = 0 ] && [ -w /dev/kvm ] || { echo "needs root and /dev/kvm"; exit 2; }
file=$(realpath "$2"); part=${3:-node}; over=$(realpath "$4")
case $part in node|node-cut|container|vm|vm-killed) ;; *) echo "no such part: $part"; exit 2 ;; esac; mkdir -p "$1" && cd "$1" || exit 2
trap 'jobs -p | xargs -r kill 2>/dev/null' EXIT
"$over" make >over.log 2>&1 & made=$!
make=$(part_of '/^say "one Proxmox VE"/,/^n .systemctl reboot/p' | sed 's/- 2500))/- 4500))/'); has "$make" 'systemctl reboot' || { echo "real_gateway.sh is not what it was"; exit 2; }          # room for the other side
eval "$make"
wait $made; r=$?; tail -n 15 over.log; [ $r = 0 ] || { echo "FAIL  the other side is not there"; cat over.log; exit 1; }
scp "${S[@]}" "$file" root@10.9.0.11:/root/nightshift; scp "${S[@]}" "$here/real_gateway.sh" "$here/real_through.sh" root@10.9.0.11:/root/
# From behind the wall nobody can ask the other side for anything, so the questions are fetched from here
n 'rm -f /root/ask /root/answer.*; touch /root/ask'
n 'tail -n +1 -F /root/ask' </dev/null | while read -r k w; do
  # shellcheck disable=SC2086
  o=$("$over" $w 2>&1 </dev/null); r=$?; printf '%s\nanswer=%s\n' "$o" $r | n "cat >/root/answer.new && mv /root/answer.new /root/answer.$k"
done &
n "bash /root/real_through.sh inside $part"; exit
fi

# ---------- in the Proxmox
eval "$(part_of '/^# ---------- in the Proxmox/,/^container() {/p' | sed '$d')"; declare -F look_out through halfway kill_it >/dev/null || { echo "FAIL  real_gateway.sh is not what it was"; exit 2; }
BIG=fonts-noto-cjk          # 50 MB that nothing depends on: long enough to be in the middle of
over() { # a question for the other side, and its own exit code
  local k o; k=$(($(wc -l </root/ask) + 1)); echo "$k $*" >>/root/ask; for _ in $(seq 1200); do [ -e /root/answer.$k ] && break; sleep .5; done
  o=$(cat /root/answer.$k 2>/dev/null) || { echo "the other side gives no answer"; return 98; }
  sed '$d' <<<"$o"; return "$(sed -n '$s/^answer=//p' <<<"$o")"
}
# The node itself is a machine too here, called host
eval "$(declare -f inv | sed '1s/inv/inv_guest/')"; inv() { if [ "$1" = host ]; then bash -c "$2"; else inv_guest "$@"; fi; }
way_of() { [ "$1" = host ] && echo "via the central overview" || echo "through the host"; }
said() { has "$1" "^ *$2 .* [1-9][0-9]* updated .*$(way_of "$2")"; }
sees() { has "$1" "^ *$2 .* [1-9][0-9]* updates? .*$(way_of "$2")"; }
log_of() { local x=$1; [ "$x" = host ] && x="host-$(hostname)"; find /var/log/nightshift -name "$x.log" | sort | tail -n 1; }
old() { ans "$1" "for p in hostname $BIG; do sed -i \"/^Package: \$p\\$/,/^\\$/s/^Version: .*/Version: 3.0/\" /var/lib/dpkg/status; done; apt-get clean" >/dev/null; [ "$(version "$1")" = 3.0 ] || t "$1 has something to update" 1; }
new() { local v; v=$(ans "$1" "dpkg-query -W -f '\${Version}\n' hostname $BIG") && [ "$(grep -cE '^[0-9][^[:space:]]*$' <<<"$v")" = 2 ] && ! grep -qx 3.0 <<<"$v"; }
untouched() { [ "$(ans "$1" "dpkg-query -W -f '\${Version}\n' hostname $BIG")" = "$(printf '3.0\n3.0')" ]; }
whole() { ans "$1" 'x=$(dpkg --audit) && test -z "$x"'; }
eval "$(declare -f real | sed '1s/real/real_guests/')"
real() { local x; for x in "$@"; do if [ "$x" = host ]; then ans host 'cat /proc/sys/kernel/random/boot_id /etc/resolv.conf /etc/hosts; ls /sys/class/net; ip -4 -o addr | sed "s/valid_lft.*//"; ip -4 route; grep -rils "proxy\|nightshift" /etc/apt /etc/environment /etc/profile.d /etc/network /etc/netplan; true' || echo "unknown $(date +%s%N)"; else real_guests "$x"; fi; done; }
mend() { ans "$1" 'pkill -f "[s]leep 900"; for _ in $(seq 60); do sleep 5; pgrep -x "apt-get|dpkg" || break; done; dpkg --configure -a >/dev/null 2>&1; x=$(dpkg --audit) && test -z "$x"'; }
eval "$(declare -f through | sed '1s/through/through_/')"
through() { # machine, words: and both sides tell the same about it
  through_ "$@"; local l w; l=$(cat "$(log_of "$1")"); w=$(grep -oE 'w_[0-9a-f]{16}: .*\([0-9.]+ MB\)' <<<"$l" | tail -n 1); echo "here:  $w"; [ -n "$w" ]; t "the log here has the number, the names and the amounts" $?
  l=$(over log | grep "${w%%:*}"); echo "there: $l"; [ -n "$w" ] && has "$l" "$(name_of "$1")" && has "$l" "$(sed 's/^[^:]*: \([^ ]*\) .*/\1/' <<<"$w")" && has "$l" '[0-9] [kMG]B'; t "and there that same number, with the machine, the names and the amounts" $?
}
name_of() { case $1 in host) hostname ;; 101) echo web01 ;; 102) echo web02 ;; 201) echo db01 ;; esac; }
behind_wall() { # machines: nothing gets out any more, first of them and then of the node, that keeps two ports of one address
  no_internet "$@"; say "no internet for the node either"; open_ host; t "the node has a way out now" $?
  for x in 443 8443 8444; do port "$x"; t "it reaches the other side on port $x" $?; done
  over wall; t "the wall is up" $?; closed host; t "the node has no way out: no ping, no DNS, no connection" $?
  o=$(curl -sS -m 15 -o /dev/null http://download.proxmox.com/debian/pve/dists/trixie/InRelease 2>&1); r=$?; echo "$o"; [ $r = 6 ] || [ $r = 28 ]; t "nor a source of Proxmox" $?
  port 8443 && port 8444; t "only the two ports of the other side" $?; ! port 443; t "not its pages" $?; ! ping -c 1 -W 2 10.9.0.2 >/dev/null; t "and no ping" $?
}
port() { timeout 8 bash -c "exec 3<>/dev/tcp/10.9.0.2/$1" 2>/dev/null; }
linked() { # connected, switched on here and over there
  say "connecting"; nightshift web on | tail -n 2; C=$(over code | tail -n 1); [[ $C == nsb1.* ]]; t "a code" $?; o=$(nightshift connect "$C" --yes --allow-updates); echo "$o"; has "$o" '10\.9\.0\.2'; t "connected" $?
  nightshift connect --through on; t "switched on here" $?
}
agreed() { # machines: a check that is refused, and somebody over there agrees
  o=$(N check "$@"); echo "$o"; has "$(tr -s '\n ' ' ' <<<"$o")" 'agree first to: '; t "nobody agreed yet: refused, with the names" $?; gone; t "and nothing is made" $?; o=$(over agree); r=$?; echo "agreed to: $o"; t "somebody agrees" $r
}
ready() { base; [ "$#" = 0 ] || "$@"; fresh host; }
big() { local x; for x in "$@"; do ans "$x" "export DEBIAN_FRONTEND=noninteractive; apt-get install -y -q -o DPkg::Lock::Timeout=600 $BIG && apt-get clean" >/root/big.log || tail /root/big.log; done; }
web02() {
  T=$(pveam available --section system | awk '/alpine-.*amd64/{print $2}' | tail -n 1); pveam download local "$T" 2>&1 | tail -n 1
  pct create 102 "local:vztmpl/$T" --hostname web02 --memory 256 --rootfs local:1 --unprivileged 1 --net0 name=eth0,bridge=vmbr0,ip=10.10.0.102/24,gw=10.10.0.1 --nameserver 1.1.1.1 --start 1 2>&1 | tail -n 1; sleep 4
  inv 102 'apk update -q; apk add -q bash'; [ "$(waiting)" -gt 0 ]; t "Alpine has something to update" $?
}
waiting() { ans 102 'apk version -l "<" | grep -c "<"; true'; }
all_on() { local x; for x in "$@"; do nightshift gateway "$x" on; done; over on; t "switched on over there" $?; }
loading() { inv "$1" "find /var/cache/apt/archives/partial /var/lib/pve-update/cache/archives/partial -name '$BIG*' -size +200k 2>/dev/null | grep -q ." >/dev/null 2>&1; }
size() { ans "$1" "find /var/cache/apt/archives /var/lib/pve-update/cache -name '$BIG*' -printf '%s\n' 2>/dev/null | sort -n | tail -n 1"; }
downloading() { # a machine: its update in the background, until it is in the middle of fetching
  old "$1"; real "$1" >/root/real.old; over slow; rm -f /root/halfway.log; (N run "$1" >/root/halfway.log 2>&1 </dev/null &)
  until loading "$1" || [ -s /root/halfway.log ]; do sleep 2; done; loading "$1"; r=$?; t "it is fetching" $r; [ $r = 0 ] || { cat /root/halfway.log; tail -n 60 "$(log_of "$1")"; void=1; }
}
broken_off() { # machine, the reason, words: what has to be true when the way out went away in the middle of fetching
  local o a b i; sleep 8; a=$(size "$1"); sleep 6; b=$(size "$1"); echo "fetched: $a, and 6 seconds later $b"; [ "$a" = "$b" ]; t "it stops at once" $?
  i=$SECONDS; wait_for 200 done_; t "the update ends, after $((SECONDS - i)) s more" $?; o=$(cat /root/halfway.log); echo "$o"; ! said "$o" "$1"; t "it does not say that it updated" $?
  has "$(tr -s '\n ' ' ' <<<"$o") $(cat "$(log_of "$1")")" "$2"; r=$?; t "$3" $r; [ $r = 0 ] || tail -n 60 "$(log_of "$1")"
  untouched "$1"; t "nothing was changed" $?; whole "$1"; t "its packages are whole" $?; gone; t "nothing is left" $?; same "$1"; t "it is as it was" $?; closed "$1"; t "and has no way out" $?; void=
}
off_halfway() {
  say "switched off over there, halfway ($1)"; downloading "$1"; over off; t "off" $?; broken_off "$1" 'cut off there|afgebroken|not switched on there|staat dat niet aan' "the reason is that it was ended over there"
  o=$(N run "$1"); echo "$o"; ! said "$o" "$1" && has "$(tr -s '\n ' ' ' <<<"$o")" 'not switched on there'; t "as long as it is off it is not updated, and it says why" $?; untouched "$1"; t "and nothing was changed" $?
  over fast; over on; t "on again" $?; through "$1" "and the next time just works"
}
dead_halfway() {
  say "the other side is killed, halfway ($1)"; downloading "$1"; over kill; t "killed" $?; ! port 8443; t "it is gone" $?; broken_off "$1" 'no connection with the central overview|geen verbinding met het centraal overzicht' "the reason is that there is no connection"
  o=$(N run "$1"); echo "$o"; ! said "$o" "$1" && has "$(tr -s '\n ' ' ' <<<"$o")" 'central overview'; t "as long as it is gone it is not updated, and it says why" $?; untouched "$1"; t "and nothing was changed" $?
  over start; t "it is back" $?; wait_for 60 port 8444; through "$1" "and the next time just works"
}
shut() { ! pgrep -f ' [_]gateway ' >/dev/null; }
killed_halfway() {
  say "the program here is killed, halfway ($1)"; over fast; real "$1" >/root/real.old; halfway "$1"; kill_it
  if [ "$1" = host ]; then wait_for 130 shut; t "its way out closes by itself" $?; left; else wait_for 130 gone; gone; t "the timer takes everything away" $?; fi
  mend "$1"; t "its packages are whole" $?; same "$1"; t "it is as it was" $?; closed "$1"; t "and has no way out" $?
  through "$1" "and the next time just works"
}
look() { # halfway an update: its own source, and nothing else
  local x p h q; [ "$1" = host ] || look_out "$1"
  p=$(ans "$1" "tr '\\0' '\\n' </proc/\$(pgrep -of 'agent[.]sh main')/cmdline | sed -n 's,^proxy=http://,,p'" | tr -d '\r\n'); h=${p%:*}; q=${p#*:}; echo "the way out: $p"
  has "$(ask "$1" "$h" "$q" 'GET http://deb.debian.org/debian/dists/trixie/InRelease')" ' 200 '; t "its own source answers, through the other side" $?
  for x in example.org:443 1.1.1.1:443 deb.debian.org:22 "$(hostname):8006" 10.9.0.11:8006 10.9.0.11:22 127.0.0.1:8006 localhost:22 169.254.169.254:80 10.9.0.2:443 10.9.0.2:8443 localhost:443 own.example.com:443; do has "$(ask "$1" "$h" "$q" "CONNECT $x")" ' 403 '; t "not through it: $x" $?; done
  for x in http://169.254.169.254/latest/ http://10.9.0.2/ http://example.org/; do has "$(ask "$1" "$h" "$q" "GET $x")" ' 403 '; t "not through it: $x" $?; done
  closed "$1"; t "and no other way out" $?; still "$1"; t "all of that was halfway" $?
}
beyond() { # what somebody could do who has taken over the node: ask the other side directly, for names that lead to its own inside. The first time nobody agreed yet
  say "asked directly, for the inside of the other side"
  cat >/root/beyond.py <<'P'
import importlib.machinery, importlib.util, sys
load = importlib.machinery.SourceFileLoader("nightshift", "/root/nightshift"); m = importlib.util.module_from_spec(importlib.util.spec_from_loader("nightshift", load)); sys.modules["nightshift"] = m; load.exec_module(m)
conf = m.way_conf()
def way(*names):
    try: return m.WayOut(conf, "101", "web01", "check", names, 600)
    except m.Fail as e: print("no way", *names, "|", e)
def stream(w, name, port):
    try: m.way_stream(w.line, name, port).close(); print("OPEN", name, port)
    except (m.Refused, m.Away) as e: print("shut", name, port, "|", e)
inside = ("own.example.com", "meta.example.com", "near.example.com")
for x in ("localhost", "169.254.169.254", "1.1.1.1", "10.9.0.2", "web.internal"): way(x)
w = way(*inside)
if w:
    for x in inside:
        for port in (443, 80): stream(w, x, port)
    for x, port in (("own.example.com", 22), ("deb.debian.org", 443), ("example.org", 443), ("localhost", 443), ("169.254.169.254", 80)): stream(w, x, port)
    w.done(); stream(w, "meta.example.com", 80)
P
  o=$(python3 -B /root/beyond.py 2>&1); echo "$o"; [ "$(grep -c '^no way' <<<"$o")" = 6 ] && has "$o" 'no way own.*akkoord gaan met: meta'; t "an address or a name inside is never possible, and other names wait" $?
  over agree; t "somebody agrees to them" $?; o=$(python3 -B /root/beyond.py 2>&1); echo "$o"
  [ "$(grep -c 'example.com .* there-address$' <<<"$o")" = 6 ]; t "the server itself, where a cloud keeps its keys and its own network: not even with a name that is agreed" $?
  [ "$(grep -c '^shut' <<<"$o")" = 12 ] && ! has "$o" '^OPEN|Traceback'; t "nor another port, another name, or a way that is over" $?
}
quiet_logs() { # nothing in any log that opens something
  say "the logs"; over log; o=$(python3 - <<'P'
import json, pathlib
def walk(x):
    if isinstance(x, dict):
        for k, v in x.items(): yield from [v] if k == "token" else walk(v)
found = [t for f in pathlib.Path("/etc/pve/priv").glob("nightshift*") if f.is_file() for t in walk(json.loads(f.read_text() or "{}") if f.read_text()[:1] == "{" else {})]
print(*found)
P
  ); [ -n "$o" ]; t "the token of the cluster is known" $?
  { find /var/log/nightshift -type f -exec cat {} +; journalctl --no-pager; } >/root/all.log 2>/dev/null; for x in $o "$C"; do ! grep -qF -- "$x" /root/all.log; t "not in a log here: a secret of the connection" $?; done
  x=$(grep -v SHA256: /root/all.log | grep -oE '(^|[^A-Za-z0-9_/.+-])[A-Za-z0-9_-]{43}($|[^A-Za-z0-9_/.+=-])' | grep '[A-Z]' | grep '[a-z]' | grep '[0-9]' | cut -c1-9 | sort -u); [ -z "$x" ]; t "nor anything that looks like a ticket" $?; [ -z "$x" ] || head -n 5 <<<"$x"
  # shellcheck disable=SC2086
  o=$(over leaks $o "$C"); r=$?; echo "$o"; t "and nothing of that kind in a log over there" $r
}

node() {
ready web01; fresh 101; big host 101; web02; behind_wall 101 102; linked; nightshift gateway 101 on; nightshift gateway 102 on
say "not switched on over there"; o=$(N check 101); echo "$o"; has "$(tr -s '\n ' ' ' <<<"$o")" 'not switched on there'; t "refused, and it says why" $?; gone; t "and nothing is made" $?
all_on 101 102; say "nobody agreed yet"; agreed 101 102 host
say "a check"; old 101; old host; o=$(N check 101 102 host); echo "$o"; sees "$o" 101; t "updates of a container are seen" $?; sees "$o" host; t "those of the node too" $?; has "$o" '^ *102 .*through the host'; t "and Alpine looked that way" $?; gone; t "nothing is left" $?
say "updates"; through 101 "a Debian container is updated"; through host "the node itself is updated"
n=$(waiting); o=$(N run 102); echo "$o"; said "$o" 102 && [ "$n" -gt 0 ] && [ "$(waiting)" = 0 ]; t "Alpine is updated: $n before" $?; gone; t "nothing is left" $?; tail -n 25 "$(log_of 102)"
for x in 101 host; do say "from the inside, halfway ($x)"; real $x >/root/real.old; halfway $x; look $x; through_after "and the update goes on" $x; done
beyond; quiet_logs
}
node-cut() { ready; big host; behind_wall; linked; all_on; agreed host; off_halfway host; dead_halfway host; killed_halfway host; quiet_logs; }
container() {
ready web01; fresh 101; big 101; behind_wall 101; linked; all_on 101; agreed 101; off_halfway 101; dead_halfway 101; killed_halfway 101
say "the licence over there ends"; o=$(over task 101); r=$?; echo "$o"; t "before that a task from there" $r; n=$(find /var/log/nightshift -name 101.log | wc -l); wait_for 60 more_than "$n"; t "is carried out" $?; wait_for 100 done_
over expire; t "it has ended" $?; ! over code | grep nsb1; t "no new code" $?; o=$(over task 101); r=$?; echo "$o"; [ $r = 1 ]; t "no task" $?
a=$(over seen); sleep 130; b=$(over seen); echo "last contact: $a, then $b"; [ "$b" -gt "$a" ]; t "the cluster is still answered" $?; through 101 "and its updates go on"; quiet_logs
}
more_than() { [ "$(find /var/log/nightshift -name 101.log | wc -l)" -gt "$1" ]; }
vm() {
ready db01; fresh 201; big 201; behind_wall 201; linked; all_on 201; agreed 201
say "a check, and an update"; old 201; o=$(N check 201); echo "$o"; sees "$o" 201; t "updates are seen" $?; gone; t "nothing is left" $?; through 201 "a VM is updated"
say "from the inside, halfway"; real 201 >/root/real.old; halfway 201; look 201; through_after "and the update goes on" 201; off_halfway 201; quiet_logs
}
vm-killed() { ready db01; fresh 201; big 201; behind_wall 201; linked; all_on 201; agreed 201; dead_halfway 201; killed_halfway 201; quiet_logs; }
declare -F "$1" >/dev/null || { echo "FAIL  no such part: $1"; exit 2; }          # or nothing at all would be "all good"
"$@"; finish
