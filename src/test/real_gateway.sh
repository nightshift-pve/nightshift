#!/bin/bash
# Lets the real program update machines without internet through their host on a real Proxmox VE, and breaks it off halfway: is there only that one way out, only then,
# and is nothing of it left?
# Usage: real_gateway.sh DIR FILE PART (DIR: room for the disks, about 30 GB, FILE: the built nightshift, PART: container = Debian and Alpine, looked at from the inside halfway,
# restarted halfway, and the program killed; vm = a Debian VM and its temporary network card, and when it may not be made; vm-two = two at once, looked at from the inside; vm-saved =
# a snapshot and a backup in the middle; vm-killed = the program killed in the middle; power and power-vm = the node loses its power during the update of a container and of a VM).
# "void" is a check that found nothing wrong, but says nothing, because what it is about did not happen.
# Needs root, /dev/kvm, qemu, genisoimage. Changes the network of the computer it runs on: only for a throwaway one.
set -u
bad=0; t0=$SECONDS; void=
say() { printf '\n=== %s (%s s)\n' "$1" $((SECONDS - t0)); }
t() { if [ "$2" = 0 ] && [ "$void" ]; then echo "void  $1"; elif [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAIL  $1"; bad=$((bad + 1)); fi; }
has() { grep -qE -- "$2" <<<"$1"; }
finish() { echo; [ "$bad" = 0 ] && echo "all good"; exit "$bad"; }

if [ "$1" != inside ]; then
[ "$(id -u)" = 0 ] && [ -w /dev/kvm ] || { echo "needs root and /dev/kvm"; exit 2; }
me=$(realpath "$0"); file=$(realpath "$2"); part=${3:-container}
case $part in container|vm|vm-two|vm-saved|vm-killed|power|power-vm) ;; *) echo "no such part: $part"; exit 2 ;; esac; mkdir -p "$1" && cd "$1" || exit 2
trap 'jobs -p | xargs -r kill 2>/dev/null' EXIT
say "one Proxmox VE"
ssh-keygen -q -t ed25519 -N '' -f key
ip link add br0 type bridge && ip addr add 10.9.0.1/24 dev br0 && ip link set br0 up; sysctl -qw net.ipv4.ip_forward=1
iptables -t nat -A POSTROUTING -s 10.9.0.0/24 ! -o br0 -j MASQUERADE; iptables -I FORWARD -i br0 -j ACCEPT; iptables -I FORWARD -o br0 -j ACCEPT
curl -sfL --retry 3 -o base.qcow2 https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2 || exit 2
qemu-img resize -q base.qcow2 32G
printf 'instance-id: base\nlocal-hostname: node-01\n' >meta-data
printf 'version: 2\nethernets:\n  a:\n    match: {name: "e*"}\n    addresses: [10.9.0.11/24]\n    routes: [{to: default, via: 10.9.0.1}]\n    nameservers: {addresses: [1.1.1.1, 8.8.8.8]}\n' >network-config
printf '#cloud-config\ndisable_root: false\nmanage_etc_hosts: false\nusers:\n  - name: root\n    ssh_authorized_keys:\n      - %s\n' "$(cat key.pub)" >user-data
genisoimage -quiet -output seed.iso -volid cidata -joliet -rock user-data meta-data network-config
ip tuntap add tap1 mode tap; ip link set tap1 master br0 up
qemu-system-x86_64 -enable-kvm -cpu host -smp "$(nproc)" -m $(($(free -m | awk '/^Mem:/{print $2}') - 2500)) -drive file=base.qcow2,if=virtio,cache=writeback,discard=unmap,detect-zeroes=unmap -netdev tap,id=n,ifname=tap1,script=no,downscript=no \
  -device virtio-net-pci,netdev=n,mac=52:54:00:00:00:01 -cdrom seed.iso -display none -serial file:console &
S=(-i key -q -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 -o ServerAliveInterval=10)
n() { ssh "${S[@]}" root@10.9.0.11 "$@"; }
up() { for _ in $(seq 80); do n "${1:-true}" >/dev/null 2>&1 && return 0; sleep 3; done; tail -n 40 console; echo "FAIL  no answer"; exit 1; }
up
n bash -s <<'X' || { echo "FAIL  installing Proxmox VE"; exit 1; }
set -e; export DEBIAN_FRONTEND=noninteractive; echo 'Acquire::Retries "5";' >/etc/apt/apt.conf.d/80retry
sed -i '/127.0.1.1/d' /etc/hosts; echo "10.9.0.11 node-01.test node-01" >>/etc/hosts
wget -qO /usr/share/keyrings/proxmox-archive-keyring.gpg https://enterprise.proxmox.com/debian/proxmox-archive-keyring-trixie.gpg
printf 'Types: deb\nURIs: http://download.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-no-subscription\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n' >/etc/apt/sources.list.d/pve.sources
printf 'postfix postfix/main_mailer_type select Local only\ngrub-pc grub-pc/install_devices multiselect /dev/vda\n' | debconf-set-selections
apt-get update -q >/dev/null; apt-get install -y -q proxmox-ve postfix chrony >/root/install.log 2>&1 || { tail -n 40 /root/install.log; exit 1; }
rm -f /etc/apt/sources.list.d/pve-enterprise.sources /etc/apt/sources.list.d/ceph.sources; pveversion; df -h / | tail -n 1
X
n 'systemctl reboot'; sleep 20; up 'uname -r | grep -q pve && pvesh get /version'          # with the kernel of Proxmox, as with everybody
scp "${S[@]}" "$file" root@10.9.0.11:/root/nightshift; scp "${S[@]}" "$me" root@10.9.0.11:/root/real_gateway.sh
inside() { n "bash /root/real_gateway.sh inside $*"; }
case $part in power) w=container ;; power-vm) w=vm ;; *) inside "$part"; exit ;; esac
inside before $w || bad=1
inside cut $w; [ $? = 255 ] || { echo "FAIL  the power did not go"; exit 1; }          # 255: the connection is gone
sleep 15; up 'uname -r && pvesh get /version'
inside back $w || bad=1
finish
fi

# ---------- in the Proxmox
shift; F=/etc/pve/nodes/$(hostname)
say "a network with machines"
ip link add vmbr0 type bridge 2>/dev/null; ip addr replace 10.10.0.1/24 dev vmbr0; ip link set vmbr0 up; sysctl -qw net.ipv4.ip_forward=1
nft list table ip lab >/dev/null 2>&1 || { nft add table ip lab; nft 'add chain ip lab nat { type nat hook postrouting priority 100; }'; nft add rule ip lab nat ip saddr 10.10.0.0/24 oifname "$(ip -o route get 1.1.1.1 | sed 's/.* dev \([^ ]*\).*/\1/')" masquerade; }
for x in 101 201; do for y in pct qm; do $y status $x 2>/dev/null | grep -q stopped && $y start $x; done; done          # after a power failure they start before this network is there
N() { # another run of Nightshift may be busy for a moment
  local o r; for _ in $(seq 40); do o=$(nightshift "$@" 2>&1); r=$?; has "$o" 'already (active|running)' || break; sleep 5; done; echo "$o"; return $r
}
inv() { case $1 in 1*) pct exec "$1" -- sh -c "$2" ;; *) # a VM: its output and its own exit code
  local o; o=$(qm guest exec "$1" --timeout 600 -- bash -c "$2" 2>&1) || { echo "$o"; return 98; }
  python3 -c '
import json, sys
try:
    d = json.loads(sys.argv[1]); code = d["exitcode"]
except (ValueError, KeyError):
    print(sys.argv[1]); sys.exit(97)
print(d.get("out-data", "") + d.get("err-data", "")); sys.exit(code)' "$o" ;; esac; }
# A question whose answer counts: it has to come from the inside, so what the machine did not say is never good. 98: no answer, after more than one try, for a slow VM is often busy
ans() {
  local o; for _ in 1 2 3 4 5 6 7 8; do
    o=$(inv "$1" "( $2
) 2>&1; printf '\nanswer=%s\n' \$?")
    if has "$o" '^answer=[0-9]+$'; then sed '/^answer=[0-9]*$/d; /^$/d' <<<"$o"; return "$(sed -n 's/^answer=\([0-9]*\)$/\1/p' <<<"$o" | tail -n 1)"; fi; sleep 8
  done; echo "no answer from $1: $(tail -n 1 <<<"$o")"; return 98
}
wait_for() { for _ in $(seq "$1"); do "${@:2}" >/dev/null 2>&1 && return 0; sleep 3; done; echo "waited in vain: ${*:2}"; return 1; }
# A VM in a VM in a VM sometimes hangs while it starts. That says nothing about the program, so then it is started again, before anything is looked at
up() { local end; for _ in 1 2 3; do qm start "$1"; end=$((SECONDS + 900)); while [ $SECONDS -lt $end ]; do inv "$1" true >/dev/null 2>&1 && return 0; sleep 3; done; echo "$1 hung while starting, once more"; qm stop "$1"; done; return 1; }
base() {
  pvesm set local --content rootdir,images,vztmpl,backup,iso,snippets
  [ -e /usr/local/sbin/nightshift ] || [ -e /usr/local/bin/nightshift ] || python3 /root/nightshift install </dev/null | tail -n 12
}
web01() {
  for i in 1 2 3; do pveam update >/dev/null && break; sleep 20; done; T=$(pveam available --section system | awk "/debian-13-standard.*amd64/{print \$2}" | tail -n 1); pveam download local "$T" 2>&1 | tail -n 1
  pct create 101 "local:vztmpl/$T" --hostname web01 --memory 512 --rootfs "local:3" --unprivileged 1 --features nesting=1 --onboot 1 --net0 name=eth0,bridge=vmbr0,ip=10.10.0.101/24,gw=10.10.0.1 --nameserver 1.1.1.1 --start 1 2>&1 | tail -n 1; sleep 6
  inv 101 'apt-get update -q >/dev/null 2>&1; DEBIAN_FRONTEND=noninteractive apt-get install -y -q nginx >/dev/null 2>&1; echo mine >/root/mine; systemctl is-active nginx'; t "a web server in a container" $?
}
db01() {
  local v=13 name=trixie
  wget -qO /root/vm.qcow2 "https://cloud.debian.org/images/cloud/$name/latest/debian-$v-genericcloud-amd64.qcow2"
  K=1; [ -w /dev/kvm ] || K=0; echo "kvm for machines: $K"
  printf '#cloud-config\npackages: [qemu-guest-agent, nginx]\nruncmd:\n  - [systemctl, start, qemu-guest-agent]\n' >/var/lib/vz/snippets/v.yml
  qm create 201 --name db01 --memory 1024 --cores 2 --cpu "$([ $K = 1 ] && echo host || echo qemu64)" --kvm $K --net0 virtio,bridge=vmbr0 --agent 1 --serial0 socket --onboot 1 --scsihw virtio-scsi-pci --scsi0 local:0,import-from=/root/vm.qcow2,format=qcow2 \
    --ide2 local:cloudinit --boot order=scsi0 --ipconfig0 ip=10.10.0.201/24,gw=10.10.0.1 --nameserver 1.1.1.1 --cicustom vendor=local:snippets/v.yml 2>&1 | tail -n 1
  qm start 201; wait_for 400 inv 201 true; ans 201 'cloud-init status --wait >/dev/null; echo mine >/root/mine; systemctl is-active nginx qemu-guest-agent'; t "a web server in a VM with the guest agent" $?
  inv 201 'ls /etc/udev/rules.d /run/udev/rules.d; grep -rn hotplug /etc/cloud; cloud-init devel hotplug-hook -s net query' 2>&1 | head -n 20
}

version() { ans "$1" "dpkg-query -W -f '\${Version}\n' hostname"; }
# One package that looks older than it is: there is always something to update
old() { ans "$1" "sed -i '/^Package: hostname\$/,/^\$/s/^Version: .*/Version: 3.0/' /var/lib/dpkg/status" >/dev/null; [ "$(version "$1")" = 3.0 ] || t "$1 has something to update" 1; }
new() { local v; v=$(version "$1") && [[ $v =~ ^[0-9][^[:space:]]*$ ]] && [ "$v" != 3.0 ]; }
# Only this is an update: the result of the run says so, along this way, and the machine itself says so. A machine that was skipped is good for the run too, and has almost the same words
said() { has "$1" "^ *$2 .* [1-9][0-9]* updated .*through the host"; }
updated() { said "$1" "$2" && new "$2"; }
# From here on nothing of the network of the machines gets out, or in the other direction
no_internet() {
  say "no internet for the machines"; nft list chain ip lab through >/dev/null 2>&1 || for x in "$@"; do open_ "$x"; t "$x has a way out now" $?; done
  nft flush chain ip lab nat; nft add chain ip lab through '{ type filter hook forward priority 0; }'; nft flush chain ip lab through; nft add rule ip lab through iifname vmbr0 drop; nft add rule ip lab through oifname vmbr0 drop
  for x in "$@"; do closed "$x"; t "$x has no way out: no ping, no DNS, no connection" $?; done
}
bsh() { case $1 in 1*) pct exec "$1" -- bash -c "$2" ;; *) inv "$@" ;; esac; }
fresh() { ans "$1" 'export DEBIAN_FRONTEND=noninteractive; o="-y -q -o DPkg::Lock::Timeout=600"; apt-get update -q && apt-get $o dist-upgrade && apt-get $o install nftables' >/root/fresh.log || { tail -n 20 /root/fresh.log; false; }; t "$1 has everything new" $?; }          # so that later only that one package is updated
# Every way that gets out. Nothing is only an answer when the machine gave it, and each of them but the ping (not everybody passes that on) has worked before the internet was cut off
ways() { ans "$1" 'resolvectl flush-caches >/dev/null 2>&1; ping -c 1 -W 2 1.1.1.1 >/dev/null 2>&1 && echo ping; timeout 8 getent hosts deb.debian.org >/dev/null 2>&1 && echo name
  for x in 1.1.1.1/443 151.101.2.132/80; do timeout 8 bash -c "exec 3<>/dev/tcp/$x" >/dev/null 2>&1 && echo "$x"; done; true'; }
open_() { local o; o=$(ways "$1") && has "$o" '^name$' && has "$o" '^1\.1\.1\.1/443$' && has "$o" '^151\.101\.2\.132/80$' || { echo "$o"; return 1; }; }
closed() { local o; o=$(ways "$1") || { echo "$o"; return 98; }; [ -z "$o" ] || { echo "$1 gets out with:" $o; return 1; }; }
card() { grep -iE '^net[0-9]+: .*(02:4E:53|nsdoor)' "$F/qemu-server/$1.conf"; }          # in every part of it, so also in a snapshot
left() { # whatever is still there
  find /etc/pve/nightshift-doors -mindepth 1 ! -name sources.json 2>/dev/null; ls -d /sys/class/net/nsdoor* /run/netns/nsdoor* /run/nightshift-gateway-* 2>/dev/null; nft list tables | grep nightshift; pgrep -af ' [_]gateway '
  systemctl list-timers --all --no-legend | grep nightshift-doors; ls /etc/systemd/system/nightshift-doors* /var/lib/pve-update/nightshift-door 2>/dev/null; for f in "$F"/qemu-server/*.conf; do [ -e "$f" ] && card "$(basename "$f" .conf)"; done
}
gone() { local l; l=$(left); [ -z "$l" ] || { echo "left: $l"; return 1; }; }
# What has to be the same before and after: the configuration, that it did not restart, its cards, ways and name servers, and nothing of a proxy anywhere
real() {
  local x; for x in "$@"; do sed '/^\[/,$d;/^parent:/d;/^$/d' "$F"/*/"$x.conf"          # without the snapshots that an update makes
  sed -n '/^\[special:cloudinit\]/,/^\[snap/p' "$F"/*/"$x.conf" | grep -E '^[a-z]+[0-9]*:'          # what Proxmox still wants to tell cloud-init: a card of ours would stand here
  ans "$x" 'cat /proc/sys/kernel/random/boot_id /root/mine /etc/resolv.conf; ls /sys/class/net; ip -4 -o addr | sed "s/valid_lft.*//"; ip -4 route; ls -A /run/udev/rules.d /run/systemd/network 2>/dev/null; grep -rils "proxy\|nightshift" /etc/apt /etc/environment /etc/profile.d /etc/network /etc/netplan /etc/systemd/network; systemctl show -p InvocationID nginx; true' || echo "unknown $(date +%s%N)"; done          # never the same twice
}
same() { real "$@" >/root/real.new; diff /root/real.old /root/real.new; }          # after: real MACHINES >/root/real.old
through() { # machine, words: a whole update, and what has to be true afterwards
  local o r f; old "$1"; real "$1" >/root/real.old; o=$(N run "$1" "${@:3}"); r=$?; echo "$o"; [ $r = 0 ] && updated "$o" "$1"; r=$?; t "$2" $r
  [ $r = 0 ] || { void=1; f=$(find /var/log/nightshift -name "$1.log" | sort | tail -n 1); tail -n 60 "$f"; journalctl -n 40 --no-pager; }
  gone; t "nothing is left" $?; same "$1"; t "the machine is as it was" $?; closed "$1"; t "and has no way out" $?; void=
}
halfway() { # machines: an update in the background, until it is really installing
  local x; for x in "$@"; do old "$x"; ans "$x" 'echo "DPkg::Pre-Invoke {\"sleep 900\";};" >/etc/apt/apt.conf.d/99slow'; done
  rm -f /root/halfway.log; (N run "$@" >/root/halfway.log 2>&1 </dev/null &)
  for x in "$@"; do until busy "$x" || [ -s /root/halfway.log ]; do sleep 3; done; busy "$x" || { echo "FAIL  the update does not begin"; cat /root/halfway.log; find /var/log/nightshift -name "$x.log" | sort | tail -n 1 | xargs tail -n 40; left; exit 1; }; ans "$x" 'rm /etc/apt/apt.conf.d/99slow'; done
}
busy() { inv "$1" 'pgrep -f "[s]leep 900"' >/dev/null 2>&1; }
still() { local x; for x in "$@"; do ans "$x" 'pgrep -f "[s]leep 900"' >/dev/null || return 1; done; }          # so what was seen in between was really halfway
go_on() { local x; for x in "$@"; do ans "$x" 'pkill -f "[s]leep 900"'; done; }
done_() { ! pgrep -f 'nightshift.* _worker|[n]ightshift run' >/dev/null; }
through_after() { # words, machines: the update of halfway goes on, and the same has to be true
  local x o r=0; go_on "${@:2}"; wait_for 300 done_; o=$(cat /root/halfway.log); echo "$o"; for x in "${@:2}"; do updated "$o" "$x" || r=1; done; t "$1" $r; [ $r = 0 ] || void=1
  gone; t "nothing is left" $?; same "${@:2}"; t "as it was" $?; void=
}
sees() { has "$1" "^ *$2 .* [1-9][0-9]* updates? .*through the host"; }          # a check that found something
kill_it() { pkill -9 -f 'nightshift.* _worker'; pkill -9 -f '[n]ightshift run'; sleep 1; done_; t "the program is gone" $?; [ -n "$(left)" ]; t "what it opened is still there" $?; }
mend() { ans "$1" 'pkill -f "[s]leep 900"; sleep 5; dpkg --configure -a >/dev/null 2>&1; x=$(dpkg --audit) && test -z "$x"'; }
# What the gateway says to this question from inside the machine
ask() { local o; for _ in 1 2 3; do o=$(bsh "$1" "exec 3<>/dev/tcp/$2/$3; printf '%s HTTP/1.1\r\n\r\n' '$4' >&3; timeout 20 head -n 1 <&3" 2>&1); has "$o" '^HTTP/' && break; sleep 5; done; echo "$o"; }
look_out() { # machine: halfway its update, from the inside
  local p h q x; p=$(ans "$1" "tr '\\0' '\\n' </proc/\$(pgrep -of 'agent[.]sh main')/cmdline | sed -n 's,^proxy=http://,,p'" | tr -d '\r\n'); h=${p%:*}; q=${p#*:}; echo "the way out: $p"
  has "$(ask "$1" "$h" "$q" 'CONNECT deb.debian.org:443')" ' 200 '; t "its own source is within reach" $?
  for x in example.org:443 1.1.1.1:443 deb.debian.org:22 10.10.0.1:8006 10.10.0.1:22 127.0.0.1:8006 169.254.169.254:80 localhost:22 node-01:8006 10.10.0.202:22; do has "$(ask "$1" "$h" "$q" "CONNECT $x")" ' 403 '; t "not through it: $x" $?; done
  has "$(ask "$1" "$h" "$q" 'GET http://example.org/')" ' 403 '; t "not through it: another site" $?
  closed "$1"; t "and no other way out: no ping, no DNS, no connection" $?
}

container() {
base; web01; fresh 101
T=$(pveam available --section system | awk '/alpine-.*amd64/{print $2}' | tail -n 1); pveam download local "$T" 2>&1 | tail -n 1
pct create 102 "local:vztmpl/$T" --hostname web02 --memory 256 --rootfs local:1 --unprivileged 1 --net0 name=eth0,bridge=vmbr0,ip=10.10.0.102/24,gw=10.10.0.1 --nameserver 1.1.1.1 --start 1 2>&1 | tail -n 1; sleep 4
no_internet 101
say "off, as everybody has it"; o=$(N check 101); echo "$o"; has "$o" '^ *101 .*no repo reachable' && ! has "$o" 'through the host'; t "nothing goes through the host by itself" $?; gone; t "and nothing is made" $?
nightshift gateway 101 on; nightshift gateway 102 on; o=$(nightshift gateway); has "$o" web01 && has "$o" web02; t "turned on" $?
say "a check, and an update"; old 101; o=$(N check 101); echo "$o"; sees "$o" 101; t "updates are seen" $?; gone; t "nothing is left" $?
through 101 "a container without internet is updated"
o=$(N run 102); echo "$o"; said "$o" 102; t "Alpine as well" $?; gone; t "nothing is left" $?
say "from the inside, halfway"; real 101 >/root/real.old; halfway 101; look_out 101
! ip -br link | grep nsdoor; t "no network was made for a container" $?; diff <(sed -n 1,40p "$F/lxc/101.conf") <(head -n "$(wc -l <"$F/lxc/101.conf")" /root/real.old); t "its configuration is as it was" $?; still 101; t "all of that was halfway" $?
through_after "and the update goes on" 101
say "a source that somebody inside adds"; ans 101 'echo "deb [trusted=yes] http://example.org/debian trixie main" >/etc/apt/sources.list.d/own.list'; o=$(N run 101); echo "$o"; has "$o" 'skipped: .*new source since the last time: example\.org'; t "is refused by name" $?; gone; t "nothing is left" $?; ans 101 'rm /etc/apt/sources.list.d/own.list'
say "the container stops halfway"; halfway 101; pgrep -af ' [_]gateway '; t "it has a gateway" $?; pct stop 101; for _ in $(seq 15); do pgrep -af ' [_]gateway ' || break; sleep 1; done; ! pgrep -af ' [_]gateway ' >/dev/null; t "its gateway stops with it" $?
pct start 101; t "and it starts again" $?; wait_for 30 inv 101 true; mend 101; t "with its packages whole" $?; pkill -f 'nightshift.* _worker'; wait_for 100 done_; wait_for 120 gone; gone; t "nothing is left" $?
say "the program is killed halfway"; real 101 >/root/real.old; halfway 101; kill_it; wait_for 60 gone; gone; t "the timer closes it" $?; mend 101; same 101; t "the machine is as it was" $?
through 101 "and the next time just works"
}

one_vm() { base; db01; fresh 201; no_internet 201; nightshift gateway 201 on; }
vm() {
one_vm
say "a check, and an update"; old 201; o=$(N check 201); echo "$o"; sees "$o" 201; t "updates are seen" $?; gone; t "nothing is left" $?
through 201 "a VM without internet is updated"
say "with the firewall of Proxmox on"; printf '[OPTIONS]\nenable: 1\npolicy_in: ACCEPT\n' >/etc/pve/firewall/cluster.fw; wait_for 20 grep -qx 1 /proc/sys/net/bridge/bridge-nf-call-iptables; t "it looks at bridges too" $?
through 201 "updated all the same"; rm /etc/pve/firewall/cluster.fw
say "hotplug is off"; qm set 201 --hotplug disk,usb >/dev/null; o=$(N run 201); echo "$o"; has "$o" 'skipped: .*hotplug for the network is off'; t "refused, and it says why" $?; gone; t "nothing is made" $?; qm set 201 --delete hotplug
say "a firewall in the VM"; ans 201 'nft add table inet own && nft "add chain inet own out { type filter hook output priority 0; }" && nft add rule inet own out ip daddr 169.254.0.0/16 drop'; t "it is there" $?
o=$(N run 201); echo "$o"; has "$o" 'skipped: .*the VM cannot reach the gateway'; t "refused, and it says why" $?; gone; t "nothing is left" $?; ans 201 'nft delete table inet own'; t "it was there all the time" $?
}

net_of() { card "$1" | grep -o 'nsdoor[0-9]*' | head -n 1; }
vm-two() {
base; db01; fresh 201
qm shutdown 201 --timeout 300; qm clone 201 202 --name mail01 --full 1 2>&1 | tail -n 1; qm set 202 --ipconfig0 ip=10.10.0.202/24,gw=10.10.0.1; up 201; up 202; ans 202 'cloud-init status --wait' >/dev/null
no_internet 201 202; nightshift gateway 201 on; nightshift gateway 202 on
say "two at once, from the inside, halfway"; real 201 202 >/root/real.old; halfway 201 202; look_out 201; card 201; card 202
a=$(net_of 201); b=$(net_of 202); [ -n "$a" ] && [ -n "$b" ] && [ "$a" != "$b" ]; t "each on a net of its own" $?
for x in 201 202; do b=$(net_of $x); [ -n "$b" ] && [ "$(ls "/sys/class/net/$b/brif" | tr '\n' ' ')" = "$b-gw0 tap${x}i1 " ]; t "with nothing else on it: $b" $?; o=$(ip -o link show dev "${b:-none}") && [ -n "$o" ] && [ -z "$(ip -o addr show dev "$b")" ]; t "and no address of the host" $?; done
for p in 22 8006 111 3128; do ans 201 "timeout 8 bash -c 'exec 3<>/dev/tcp/169.254.78.1/$p' 2>/dev/null && echo open || echo shut" | grep -qx shut; t "the host does not answer on port $p over that card" $?; done
# 1 is what ping says when nothing comes back, and the only good answer: anything else is a question that was not asked
ans 201 'c=$(ip -o -4 addr | awk "/169.254.78.2/{print \$2}"); [ -n "$c" ] && ip route add 10.10.0.202/32 dev $c && ip route add 1.1.1.1/32 via 169.254.78.1 || exit 3; ping -c 1 -W 2 -I $c 10.10.0.202; x=$?; ping -c 1 -W 2 1.1.1.1; y=$?
  timeout 8 bash -c "exec 3<>/dev/tcp/1.1.1.1/443" && y=0; ip route del 10.10.0.202/32 dev $c; ip route del 1.1.1.1/32; echo "$x $y"; [ "$x $y" = "1 1" ]'; t "nor does anything else, not even with a route of its own" $?
still 201 202; t "all of that was halfway" $?
through_after "and both updates go on" 201 202
}

vm-saved() {
one_vm
say "a snapshot halfway"; real 201 >/root/real.old; halfway 201; qm snapshot 201 mine 2>&1 | tail -n 1; card 201 | grep -c .; go_on 201; wait_for 300 done_; o=$(cat /root/halfway.log); echo "$o"; updated "$o" 201; t "the update goes on" $?
has "$(find /var/log/nightshift -name 201.log | sort | tail -n 1 | xargs cat)" 'snapshot mine'; t "it says that the card is in there" $?; qm delsnapshot 201 mine; gone; t "nothing is left" $?
say "a backup halfway"; halfway 201; rm -f /root/dump.log; (vzdump 201 --storage local --mode snapshot --compress zstd >/root/dump.log 2>&1 &); r=1; for _ in $(seq 200); do grep '^lock: backup' "$F/qemu-server/201.conf" && { r=0; break; }; sleep .3; done; still 201 && [ $r = 0 ]; t "it begins halfway" $?
go_on 201; wait_for 300 done_; wait_for 400 grep -q 'job finished\|job errors' /root/dump.log; tail -n 2 /root/dump.log; grep -q 'job finished successfully' /root/dump.log; t "it is made" $?; wait_for 120 gone; gone; t "nothing is left" $?
ans 201 'echo later >/root/later; sync'; N rollback 201 --from-backup; t "that backup is put back" $?; N rollback 201 --release; wait_for 400 inv 201 true; [ "$(ans 201 'cat /root/mine; ls /root/later 2>/dev/null; true')" = mine ]; t "really, and the VM starts" $?
[ -z "$(card 201)" ]; t "without the card" $?; mend 201; t "its packages are whole" $?
through 201 "and the next time just works"
}

vm-killed() {
one_vm
say "the program is killed halfway"; real 201 >/root/real.old; halfway 201; kill_it; wait_for 60 gone; gone; t "the timer takes everything away" $?; mend 201; t "its packages are whole" $?; same 201; t "the machine is as it was" $?
say "killed, and the VM starts again before anybody cleans up"; halfway 201; systemctl stop nightshift-doors.timer; kill_it; b=$(net_of 201); [ -n "$b" ] && ip link del "$b"; t "its network is gone" $?; [ -n "$(card 201)" ]; t "its card is not" $?; qm stop 201; qm start 201; t "it starts without that network" $?; [ -z "$(card 201)" ]; t "and without the card" $?
systemctl start nightshift-doors.timer; wait_for 60 gone; gone; t "the timer takes the rest away" $?; wait_for 400 inv 201 true; mend 201; t "its packages are whole" $?
through 201 "and the next time just works"
}

before() { if [ "$1" = vm ]; then one_vm; else base; web01; fresh 101; no_internet 101; nightshift gateway 101 on; fi; }
own_conf() { sed '/^\[/,$d;/^parent:/d;/^$/d' "$F"/*/"$1.conf"; }
cut() { # container or vm
  local id=101; [ "$1" = vm ] && id=201
  say "the power goes during the update of a $1"; wait_for 400 inv $id true; no_internet $id; own_conf $id >/root/real.conf; halfway $id; [ -n "$(left)" ]; t "it is halfway, and open" $?
  ans $id sync; echo "$bad" >/root/cut.bad; sync; echo b >/proc/sysrq-trigger; sleep 60
}
back() {
  local id=101; [ "$1" = vm ] && id=201
  bad=$(cat /root/cut.bad); say "the power is back"; no_internet; wait_for 400 inv $id true; t "the $1 starts by itself or can be started" $?
  wait_for 100 gone; gone; t "the timer takes everything away" $?; mend $id; t "its packages are whole" $?; [ -s /root/real.conf ] && diff /root/real.conf <(own_conf $id); t "its configuration is as it was" $?
  [ "$1" = container ] || { [ -z "$(card 201)" ] && ! grep -q PENDING "$F/qemu-server/201.conf"; t "the VM has its own card only, and nothing waits" $?; }
  through $id "and the next time just works"
}
declare -F "$1" >/dev/null || { echo "FAIL  no such part: $1"; exit 2; }          # or nothing at all would be "all good"
"$@"; finish
