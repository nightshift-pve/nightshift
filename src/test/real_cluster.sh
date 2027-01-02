#!/bin/bash
# Builds a real Proxmox VE cluster of three nodes on one throwaway computer, with shared storage, containers and a VM, and lets Nightshift loose on it.
# Usage: real_cluster.sh DIR FILE PART (DIR: room for the disks, FILE: the built nightshift, PART: hosts = update everything and restart every host,
# safety = what happens when something goes wrong, away = HA, and a host that does not come back, ceph = hosts with Ceph on them). Needs root, /dev/kvm, qemu, genisoimage, nfs-kernel-server, dnsmasq.
# Changes the network and the exports of the computer it runs on: only for a throwaway one.
set -u
here=$(dirname "$(realpath "$0")"); dir=$1; file=$(realpath "$2"); part=${3:-hosts}; bad=0; t0=$SECONDS
[ "$(id -u)" = 0 ] && [ -w /dev/kvm ] || { echo "needs root and /dev/kvm"; exit 2; }
mkdir -p "$dir/share" && cd "$dir" || exit 2
say() { printf '\n=== %s (%s s)\n' "$1" $((SECONDS - t0)); }
t() { if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAIL  $1"; bad=$((bad + 1)); fi; }
has() { grep -qE -- "$2" <<<"$1"; }
SSH=(-q -A -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 -o ServerAliveInterval=10)
n() { local h=$1; shift; ssh "${SSH[@]}" "root@10.9.0.1$h" "$@"; }
up() {
  for _ in $(seq "${3:-40}"); do n "$1" "$2" >/dev/null 2>&1 && return 0; sleep 3; done
  echo "FAIL  no answer from $1: $2"; ping -c 1 -W 2 "10.9.0.1$1" | tail -n 2; n "$1" "$2; echo rc=\$?" 2>&1 | tail -n 5; ssh "${SSH[@]}" -v "root@10.9.0.1$1" true 2>&1 | grep -v "^debug1: \(Reading\|identity\|/etc\)" | tail -n 12
  tr -d '\r' <"$dir/console$1" | grep -aE "Linux version|FAILED|^tell" | head -n 130; exit 1
}
trap 'jobs -p | xargs -r kill 2>/dev/null' EXIT

say "network and shared storage"
ssh-keygen -q -t ed25519 -N '' -f key; eval "$(ssh-agent)" >/dev/null; ssh-add -q key
ip link add br0 type bridge && ip addr add 10.9.0.1/24 dev br0 && ip link set br0 up
sysctl -qw net.ipv4.ip_forward=1 net.bridge.bridge-nf-call-iptables=0 2>/dev/null
iptables -t nat -A POSTROUTING -s 10.9.0.0/24 ! -o br0 -j MASQUERADE; iptables -I FORWARD -i br0 -j ACCEPT; iptables -I FORWARD -o br0 -j ACCEPT
echo "$dir/share 10.9.0.0/24(rw,async,no_root_squash,no_subtree_check)" >/etc/exports; exportfs -ra; systemctl restart nfs-kernel-server
dnsmasq --interface=br0 --bind-interfaces --except-interface=lo --port=0 --dhcp-range=10.9.0.100,10.9.0.200 --dhcp-option=6,1.1.1.1,8.8.8.8 --dhcp-host=bc:24:11:00:00:c9,10.9.0.201 --dhcp-range=10.9.0.201,static
vm() { # number, disk, memory, more
  ip tuntap add "tap$1" mode tap 2>/dev/null; ip link set "tap$1" master br0 up
  qemu-system-x86_64 -enable-kvm -cpu host -smp 3 -m "$3" -drive "file=$2,if=virtio,cache=unsafe" -netdev "tap,id=n,ifname=tap$1,script=no,downscript=no" \
    -device "virtio-net-pci,netdev=n,mac=52:54:00:00:00:0$1" -smbios "type=1,serial=node$1" -display none -serial "file:$dir/console$1" "${@:4}" &
  echo $! >"$dir/pid$1"
}

say "one Debian with Proxmox VE"
curl -sfL --retry 3 -o base.qcow2 https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2 || exit 2
qemu-img resize -q base.qcow2 14G
printf 'instance-id: base\nlocal-hostname: base\n' >meta-data
printf 'version: 2\nethernets:\n  a:\n    match: {name: "e*"}\n    addresses: [10.9.0.19/24]\n    routes: [{to: default, via: 10.9.0.1}]\n    nameservers: {addresses: [1.1.1.1, 8.8.8.8]}\n' >network-config
printf '#cloud-config\ndisable_root: false\nmanage_etc_hosts: false\nusers:\n  - name: root\n    ssh_authorized_keys:\n      - %s\n' "$(cat key.pub)" >user-data
genisoimage -quiet -output seed.iso -volid cidata -joliet -rock user-data meta-data network-config
vm 9 base.qcow2 6000 -cdrom seed.iso
up 9 true
n 9 bash -s "$(cat key.pub | base64 -w0)" "$part" <<'X' || { echo "FAIL  installing Proxmox VE"; exit 1; }
set -e; export DEBIAN_FRONTEND=noninteractive
echo "10.9.0.19 base.test base" >>/etc/hosts
wget -qO /usr/share/keyrings/proxmox-archive-keyring.gpg https://enterprise.proxmox.com/debian/proxmox-archive-keyring-trixie.gpg
printf 'Types: deb\nURIs: http://download.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-no-subscription\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n' >/etc/apt/sources.list.d/pve.sources
printf 'postfix postfix/main_mailer_type select Local only\ngrub-pc grub-pc/install_devices multiselect /dev/vda\n' | debconf-set-selections
apt-get update -q >/dev/null; apt-get full-upgrade -y -q >/dev/null 2>&1
apt-get install -y -q proxmox-ve postfix open-iscsi chrony >/root/install.log 2>&1 || { tail -n 40 /root/install.log; exit 1; }
rm -f /etc/apt/sources.list.d/pve-enterprise.sources /etc/apt/sources.list.d/ceph.sources
# every node becomes itself at its first start: the serial number says which one it is
mkdir -p /etc/ssh/sshd_config.d; echo "$1" | base64 -d >/etc/ssh/own_keys
printf 'AuthorizedKeysFile .ssh/authorized_keys /etc/ssh/own_keys\nPermitRootLogin prohibit-password\n' >/etc/ssh/sshd_config.d/00-test.conf
cat >/usr/local/sbin/become <<'Y'
#!/bin/sh
i=$(sed 's/node//' /sys/class/dmi/id/product_serial)
rm -f /etc/network/interfaces.new
hostname "pve$i"; echo "pve$i" >/etc/hostname
{ echo "127.0.0.1 localhost"; for x in 1 2 3; do echo "10.9.0.1$x pve$x.test pve$x"; done; } >/etc/hosts
printf 'auto lo\niface lo inet loopback\n\niface eth0 inet manual\n\nauto vmbr0\niface vmbr0 inet static\n\taddress 10.9.0.1%s/24\n\tgateway 10.9.0.1\n\tbridge-ports eth0\n\tbridge-stp off\n\tbridge-fd 0\n' "$i" >/etc/network/interfaces
rm -f /etc/resolv.conf; printf 'search test\nnameserver 1.1.1.1\nnameserver 8.8.8.8\n' >/etc/resolv.conf
rm -f /etc/ssh/ssh_host_*; ssh-keygen -A
systemctl disable become
Y
chmod 755 /usr/local/sbin/become
printf '[Unit]\nDefaultDependencies=no\nAfter=local-fs.target systemd-udev-settle.service pvenetcommit.service\nBefore=network-pre.target networking.service ssh.service pve-cluster.service\nWants=network-pre.target\n[Service]\nType=oneshot\nExecStart=/usr/local/sbin/become\n[Install]\nWantedBy=multi-user.target\n' >/etc/systemd/system/become.service
printf '[Unit]\nAfter=multi-user.target\n[Service]\nType=oneshot\nExecStart=/bin/sh -c "sleep 5; ip -br a | grep -q ^vmbr0 || { ls -la /etc/network; cat /etc/network/interfaces; cat /etc/default/networking; dpkg -l ifupdown2; ifreload -a -v; } 2>&1 | tail -n 90 | sed s/^/tell:/ >/dev/ttyS0; { uname -r; ip -br a; ip r; systemctl --failed --no-legend; journalctl -b -q -u networking -u ssh -u become --no-pager | tail -n 25; } 2>&1 | sed s/^/tell:/ >/dev/ttyS0"\n[Install]\nWantedBy=graphical.target\n' >/etc/systemd/system/tell.service
systemctl enable -q become networking tell; systemctl disable -q systemd-networkd systemd-networkd.socket systemd-resolved 2>/dev/null || true
touch /etc/cloud/cloud-init.disabled; rm -f /etc/netplan/*
sed -i 's/^GRUB_CMDLINE_LINUX=.*/GRUB_CMDLINE_LINUX="net.ifnames=0 console=ttyS0"/' /etc/default/grub; rm -f /etc/default/grub.d/*cloud*; update-grub >/dev/null 2>&1
systemctl stop pve-ha-lrm pve-ha-crm pvestatd pvedaemon pveproxy pvescheduler pve-cluster 2>/dev/null
rm -rf /var/lib/pve-cluster/config.db* /root/.ssh/* /var/lib/pve-manager/apl-info/*; : >/etc/machine-id
if [ "$2" = ceph ]; then
  printf 'Types: deb\nURIs: http://download.proxmox.com/debian/ceph-squid\nSuites: trixie\nComponents: no-subscription\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n' >/etc/apt/sources.list.d/ceph.sources
  apt-get update -q >/dev/null; apt-get install -y -q ceph ceph-common ceph-fuse ceph-mds ceph-volume gdisk nvme-cli >/root/ceph.log 2>&1 || { tail -n 30 /root/ceph.log; exit 1; }
fi
pveversion; ls /boot/vmlinuz-*; df -h / | tail -n 1
X
n 9 'systemctl poweroff' ; for _ in $(seq 60); do kill -0 "$(cat pid9)" 2>/dev/null || break; sleep 1; done; kill "$(cat pid9)" 2>/dev/null

say "three nodes, one cluster"
for i in 1 2 3; do qemu-img create -q -f qcow2 -b base.qcow2 -F qcow2 "disk$i.qcow2"; more=()
  [ "$part$i" = away3 ] && more=(-no-reboot)          # pve3 goes off when it restarts, and stays off
  [ "$part" = ceph ] && qemu-img create -q -f qcow2 "osd$i.qcow2" 12G && more=(-drive "file=osd$i.qcow2,if=virtio,cache=unsafe")
  vm "$i" "disk$i.qcow2" 3700 "${more[@]}"
done
for i in 1 2 3; do up "$i" 'uname -r | grep -q pve && pvesh get /version'; done
n 1 'uname -r; pvecm create test' | tail -n 3
for i in 2 3; do
  up 1 'pvecm status | grep -q "Quorate: *Yes" && touch /etc/pve/writable && rm /etc/pve/writable'       # right after a change the cluster files are read-only for a moment
  n "$i" 'cat /root/.ssh/id_rsa.pub' | n 1 'cat >>/etc/pve/priv/authorized_keys'
  n "$i" 'ssh-keyscan -H 10.9.0.11 >>/root/.ssh/known_hosts 2>/dev/null; pvecm add 10.9.0.11 --use_ssh </dev/null' 2>&1 | tail -n 4
  up "$i" 'pvecm status | grep -q "Quorate: *Yes" && touch /etc/pve/writable && rm /etc/pve/writable'
done
n 1 'pvecm nodes; pvesm add nfs shared --server 10.9.0.1 --export '"$dir"'/share --content rootdir,images,vztmpl,backup,iso --prune-backups keep-last=2'
[ "$(n 1 'pvecm nodes | grep -c " pve[123]"')" = 3 ]; t "three real Proxmox nodes in one cluster" $?

say "machines"
up 1 'pvesm status | grep -q "shared.*active"'
n 1 'for _ in 1 2 3; do pveam update >/dev/null && break; sleep 20; done; for x in debian-13-standard alpine; do pveam download shared "$(pveam available --section system | awk "/$x.*amd64/{print \$2}" | tail -n 1)" | tail -n 1; done; pveam list shared'
n 1 'D=$(pveam list shared | awk "/debian/{print \$1}"); A=$(pveam list shared | awk "/alpine/{print \$1}")
ct() { pct create "$1" "$3" --hostname "$2" --memory 384 --cores 1 --rootfs shared:2 --unprivileged 1 --features nesting=1 --onboot 1 --net0 "name=eth0,bridge=vmbr0,ip=10.9.0.$1/24,gw=10.9.0.1" --nameserver 1.1.1.1 >/dev/null && echo "made $2"; }
ct 101 web01 "$D"; ct 102 dns01 "$D"; ct 103 dns02 "$D"; ct 104 files "$A"
curl -sfL -o /tmp/c.img https://download.cirros-cloud.net/0.6.3/cirros-0.6.3-x86_64-disk.img
qm create 201 --name tiny --memory 256 --cpu qemu64 --kvm 0 --net0 virtio=BC:24:11:00:00:C9,bridge=vmbr0 --serial0 socket --vga serial0 --onboot 1 && qm set 201 --scsihw virtio-scsi-pci --scsi0 shared:0,import-from=/tmp/c.img,format=qcow2 >/dev/null && qm set 201 --boot order=scsi0 >/dev/null
for x in 101 104; do pct start $x; done; qm start 201; pct migrate 102 pve2; pct migrate 103 pve3; pct migrate 104 pve2 --restart' 2>&1 | grep -v '^$' | tail -n 30
n 2 'pct start 102'; n 3 'pct start 103'; sleep 10; o=$(n 1 'pvesh get /cluster/resources --type vm --output-format json' | python3 -c 'import json,sys; [print(x["vmid"],x["name"],x["node"],x["status"]) for x in json.load(sys.stdin)]'); echo "$o"
[ "$(grep -c running <<<"$o")" = 5 ] || { echo "FAIL  not every machine is on"; exit 1; }

say "Nightshift"
scp "${SSH[@]}" "$file" root@10.9.0.11:/root/nightshift
n 1 'python3 /root/nightshift install </dev/null' | tail -n 25
N() { # Nightshift looks by itself at machines that were just turned on; while it does, another run has to wait
  local o; for _ in $(seq 40); do o=$(n 1 "nightshift $*" 2>&1); has "$o" 'Error: a run .* is already active' || break; sleep 5; done; echo "$o"
}
start() { n 1 "(for i in \$(seq 40); do nightshift run $1 --plain >/root/halfway.log 2>&1; grep -q 'is already active' /root/halfway.log || break; sleep 5; done) >/dev/null 2>&1 </dev/null &"; }
N list
o=$(N check all --plain); echo "$o" | tail -n 25; has "$o" 'web01.*[0-9]+ updates?|web01.*up to date'; t "it finds and checks the machines" $?

# how many updates wait; asked again when the count itself did not make it, for so small a container sometimes runs out of memory
left() { local k o; for k in 1 2 3; do o=$(n "$1" "pct exec $2 -- sh -c 'apt-get update -q >/dev/null && apt-get -s full-upgrade >/run/left && grep -c ^Inst /run/left'"); [ -n "$o" ] && break; sleep 5; done; echo "$o"; }
where() { n 1 'pvesh get /cluster/resources --type vm --output-format json' | python3 -c 'import json,sys; print(sorted((x["vmid"],x["node"],x["status"]) for x in json.load(sys.stdin)))'; }
really() { # the same, but asked of each host itself: the list of the cluster runs up to ten seconds behind, and then says that what just started is still off
  for i in 1 2 3; do n "$i" 'pct list; qm list' 2>/dev/null | awk -v h="pve$i" '$1 ~ /^[0-9]+$/ { print $1, h, / running / ? "running" : "stopped" }'; done | python3 -c 'import sys; print(sorted((int(a), b, c) for a, b, c in map(str.split, sys.stdin)))'
}
halfway() { # node, container: until its update is really installing packages
  n "$1" "pct exec $2 -- sh -c 'for i in \$(seq 150); do pgrep -f \"[d]pkg .*--(unpack|configure)\" >/dev/null && exit 0; sleep 1; done; exit 1'" && return 0
  echo "FAIL  the update in $2 did not begin"; n 1 'tail -n 40 /root/halfway.log; nightshift list; ls -t /var/log/nightshift | head -n 4'; n "$1" "pct status $2; pct exec $2 -- ps ax" | tail -n 25; exit 1
}
rest() { # node, container: until nothing in it is updating any more
  for _ in $(seq 80); do n "$1" "pct exec $2 -- sh -c 'pgrep -x dpkg || pgrep -x apt-get || pgrep -f \"[p]ve-update/agent.sh\"'" >/dev/null || return 0; sleep 3; done
}
whole() { [ "$(left "$1" "$2")" = 0 ] && [ -z "$(n "$1" "pct exec $2 -- dpkg --audit")" ]; }
finish() { echo; [ "$bad" = 0 ] && echo "all good"; exit "$bad"; }

faster() { # waits for a host that does not answer take minutes instead of half an hour
  for i in 1 2 3; do n "$i" 'mkdir -p /etc/systemd/system/nightshift-hosts.service.d; printf "[Service]\nEnvironment=PVU_POLL=0.6\n" >/etc/systemd/system/nightshift-hosts.service.d/t.conf; systemctl daemon-reload'; done
}
hosts() { # restart these hosts and wait until it is finished
  local b; b=$(N hosts restart "$@"); for _ in $(seq 200); do sleep 6; o=$(N hosts); has "$o" '^HOSTS' && break; done; o="$b"$'\n'"$o"; echo "$o"
}
boots() { for i in 1 2 3; do n "$i" 'cat /proc/sys/kernel/random/boot_id' || echo "none$i"; done; }

if [ "$part" = away ]; then
say "HA, and a host that does not come back"
faster; n 1 'ha-manager add ct:102 --state started; ha-manager add vm:201 --state started'
up 1 'ha-manager status | grep -q "service ct:102 (pve2, started)"'; up 1 'ha-manager status | grep -q "service vm:201 (pve1, started)"'; n 1 'ha-manager status'
# HA wants this one on pve2 and puts it straight back, unless that host is in maintenance
n 1 'ha-manager rules add node-affinity home --resources ct:102 --nodes pve2:2,pve1:1,pve3:1; cat /etc/pve/ha/rules.cfg'
care() { n 1 'python3 -c "import json; print(*(n for n, x in json.load(open(\"/etc/pve/ha/manager_status\"))[\"node_status\"].items() if x == \"maintenance\"))"'; }
boots >boot.old; where | tee where.old
(while sleep 2; do care 2>/dev/null; done >care.seen) & w=$!
hosts pve2 pve3 pve1; kill $w; boots >boot.new; really | tee where.new; n 1 'ha-manager status; grep -h " pve2\| pve3" /var/log/nightshift/hosts.log 2>/dev/null | tail -n 30; journalctl -u pve-ha-crm --no-pager -n 40'
grep -q pve2 care.seen; t "HA has the host in maintenance as long as it restarts" $?
# A host that is off stays in it until it is back. What counts is that nobody asks for it any more
o2=$(n 1 'cat /etc/pve/ha/manager_status'); echo "$o2"; ! has "$o2" '"maintenance": *1' && ! has "$(care)" 'pve[12]' && ! has "$o" 'has this host in maintenance'; t "and none is asked for afterwards, also not for the one that stayed away" $?
has "$o" 'pve2 +done' && [ "$(sed -n 2p boot.old)" != "$(sed -n 2p boot.new)" ]; t "a host with a machine in HA restarts" $?
has "$(cat where.new)" "102, 'pve2', 'running'"; t "the machine in HA is home again" $?
has "$o" 'pve3.*not back.*Still on another host: dns02'; t "pve3 stays away: it says so, and where its machine is now" $?
[ "$(sed -n 1p boot.old)" = "$(sed -n 1p boot.new)" ]; t "no other host is restarted after that" $?
[ "$(grep -o running where.new | wc -l)" = 5 ]; t "every machine still runs" $?
vm 3 disk3.qcow2 3700; up 3 'pvecm status | grep -q "Quorate: *Yes" && touch /etc/pve/writable && rm /etc/pve/writable' 80
boots >boot.old; hosts pve3; boots >boot.new; really | tee where.new
[ "$(sed -n 3p boot.old)" != "$(sed -n 3p boot.new)" ] && ! has "$o" 'failed' && [ "$(grep -o running where.new | wc -l)" = 5 ]; t "pve3 is on again: restarting it works, and every machine runs" $?
o2=$(care); echo "in maintenance now: $o2"; [ -z "$o2" ]; t "and no host is in maintenance any more" $?

say "a host that an administrator has in maintenance"
n 1 'ha-manager crm-command node-maintenance enable pve3'; up 1 'grep -q "\"pve3\": *\"maintenance\"" /etc/pve/ha/manager_status'
boots >boot.old; (while sleep 1; do where 2>/dev/null; done >where.seen) & w=$!
hosts pve2; kill $w; boots >boot.new; really | tee where.new; o2=$(care); echo "in maintenance now: $o2"
# pve1 may have no room for them, then they are off for a while: that is fine, as long as they do not go to pve3
[ "$(sed -n 2p boot.old)" != "$(sed -n 2p boot.new)" ] && [ -s where.seen ] && ! grep -q "'pve3'" where.seen && [ "$(grep -o running where.new | wc -l)" = 5 ]; t "pve2 restarts, nothing moves to pve3, and every machine runs" $?
[ "$o2" = pve3 ]; t "pve3 stays in maintenance, and pve2 does not" $?
hosts pve3; boots >boot.old; o2=$(care); echo "in maintenance now: $o2"; [ "$(sed -n 3p boot.old)" != "$(sed -n 3p boot.new)" ] && [ "$o2" = pve3 ]; t "also when pve3 itself is restarted" $?
finish
fi

if [ "$part" = ceph ]; then
say "Ceph on all three hosts"
n 1 'pveceph init --network 10.9.0.0/24'
for i in 1 2 3; do n "$i" 'pveceph mon create && { ceph config set osd osd_memory_target 939524096; pveceph osd create /dev/vdb; }' 2>&1 | tail -n 4; done
n 2 'pveceph mgr create' | tail -n 2; n 1 'pveceph pool create fast --add_storages 1 --pg_num 32' | tail -n 3
up 1 'ceph status | grep -q "3 up.*3 in" && ceph status | grep -q "active+clean" && ! ceph status | grep -qE "peering|unknown|degraded"' 80
n 1 'ceph status; free -m | head -n 2; pct create 106 "$(pveam list shared | awk "/alpine/{print \$1}")" --hostname store --memory 128 --rootfs fast:1 --unprivileged 1 --net0 name=eth0,bridge=vmbr0,ip=10.9.0.106/24,gw=10.9.0.1 >/dev/null && pct start 106 && pct status 106'
faster; boots >boot.old
(while sleep 2; do n 3 'ceph osd dump | grep -c "^flags.*noout"' 2>/dev/null; done >noout.seen) & w=$!
hosts pve2; kill $w; boots >boot.new; n 1 'ceph status'
[ "$(sed -n 2p boot.old)" != "$(sed -n 2p boot.new)" ]; t "a host with Ceph restarts" $?
grep -q 1 noout.seen; t "Ceph is told to wait for it" $?
has "$(n 1 'ceph osd dump | grep ^flags')" noout; [ $? = 1 ]; t "and not any more afterwards" $?
has "$(n 1 'ceph status')" '3 up.*3 in'; t "all disks are back" $?
n 3 'systemctl stop ceph-osd@2; ceph osd down 2' ; sleep 10
hosts pve2; [ "$(sed -n 2p boot.new)" = "$(boots | sed -n 2p)" ] && has "$o" 'Ceph'; t "a disk is missing: no host is restarted" $?
finish
fi

if [ "$part" = safety ]; then
say "one of a pair goes wrong"
# a service on dns01 that does not survive the update
n 2 'pct exec 102 -- sh -c "printf \"[Unit]\nDescription=demo\n[Service]\nExecStart=/bin/sleep infinity\n[Install]\nWantedBy=multi-user.target\n\" >/etc/systemd/system/demo.service; systemctl enable -q --now demo
  echo \"DPkg::Post-Invoke {\\\"systemctl kill -s KILL demo || true\\\";};\" >/etc/apt/apt.conf.d/99demo"'
was=$(left 3 103); echo "dns02 has $was updates"; [ "${was:-0}" -gt 0 ]; t "there is something to update" $?
o=$(N run 102 103 --plain); echo "$o" | tail -n 30
has "$o" 'dns02.*(not touched|dns01)'; t "dns01 goes wrong: dns02 is left alone, and it says why" $?
[ "$(left 3 103)" = "$was" ]; t "nothing changed on dns02" $?
n 2 'pct exec 102 -- sh -c "rm -f /etc/apt/apt.conf.d/99demo; systemctl restart demo"'

say "one of a pair was already broken"
N check all --plain >/dev/null; N check all --plain | grep dns01
n 2 'pct exec 102 -- systemctl stop demo'
o=$(N run linux --not 101 104 --plain); echo "$o" | tail -n 25
has "$o" 'not touched, because dns01 lacks service demo.service since' && [ "$(left 3 103)" = "$was" ]; t "dns01 was broken before the run: dns02 stays as it is" $?
n 2 'pct exec 102 -- systemctl start demo'
o=$(N run linux --not 101 104 --plain); echo "$o" | tail -n 25
[ "$(left 3 103)" = 0 ]; t "dns01 works again: dns02 is updated" $?

say "back to the snapshot, and back to a backup"
n 1 'truncate -s 6G /var/tank.img && zpool create -f tank /var/tank.img && pvesm add zfspool tank --pool tank --content rootdir,images --nodes pve1
pct create 105 "$(pveam list shared | awk "/debian/{print \$1}")" --hostname app01 --memory 384 --cores 1 --rootfs tank:2 --unprivileged 1 --features nesting=1 --net0 name=eth0,bridge=vmbr0,ip=10.9.0.105/24,gw=10.9.0.1 --nameserver 1.1.1.1 >/dev/null && pct start 105 && sleep 8
pct exec 105 -- sh -c "echo mine >/root/mine; printf \"[Unit]\nDescription=demo\n[Service]\nExecStart=/bin/sleep infinity\n[Install]\nWantedBy=multi-user.target\n\" >/etc/systemd/system/demo.service; systemctl enable -q --now demo
  echo \"DPkg::Post-Invoke {\\\"systemctl kill -s KILL demo || true\\\";};\" >/etc/apt/apt.conf.d/99demo"' 2>&1 | tail -n 5
was=$(left 1 105); echo "app01 has $was updates"
o=$(N run 105 --snapshot --auto-rollback --plain); echo "$o" | tail -n 25
up 1 'pct exec 105 -- true'; [ "${was:-0}" -gt 0 ] && [ "$(left 1 105)" = "$was" ] && n 1 'pct exec 105 -- systemctl is-active -q demo'; t "the update broke app01: it is put back by itself, and runs again" $?
n 1 'pct exec 105 -- rm /etc/apt/apt.conf.d/99demo'
o=$(N run 105 --backup --plain); echo "$o" | tail -n 25
[ "$(left 1 105)" = 0 ] && n 1 'pvesm list shared --content backup --vmid 105 | grep -q vzdump'; t "backup first, then updated" $?
n 1 'pct exec 105 -- rm /root/mine'; N rollback 105 --from-backup | tail -n 5
n 1 'pct start 105 2>/dev/null'; up 1 'pct exec 105 -- true'; sleep 5
[ "$(n 1 'pct exec 105 -- cat /root/mine')" = mine ] && [ "$(left 1 105)" = "$was" ]; t "back to the backup: everything is there again" $?

say "Nightshift itself is killed halfway"
echo "web01 has $(left 1 101) updates"
start 101
halfway 1 101; n 1 'pgrep -af "[n]ightshift.* _worker" && pkill -9 -f "[n]ightshift.* _worker"'; k=$?; sleep 2
[ "$k" = 0 ] && [ -z "$(n 1 'pgrep -f "[n]ightshift.* _worker"')" ] && n 1 "pct exec 101 -- sh -c 'pgrep -x dpkg || pgrep -x apt-get'" >/dev/null; t "Nightshift is gone, the update in web01 goes on" $?
o=$(N report); echo "$o" | tail -n 12; has "$o" 'web01.*cut off'; t "the report says web01 was cut off" $?
rest 1 101; whole 1 101; t "web01 finished its update without Nightshift" $?
o=$(N run 101 --plain); echo "$o" | tail -n 8; has "$o" 'web01.*(up to date|updated)'; t "the next run just works" $?

say "no room for a machine on the other hosts"
n 1 'qm stop 201 && qm migrate 201 pve2' | tail -n 1; n 2 'qm set 201 --memory 2800 && qm start 201 && qm status 201'; n 2 'cat /proc/sys/kernel/random/boot_id' >boot.old
for _ in $(seq 20); do where | grep -q "201, 'pve2', 'running'" && break; sleep 3; done          # Proxmox tells the other nodes a little later
o=$(N hosts); echo "$o"; has "$o" 'memory of the other hosts'; t "it says beforehand that the VM fits nowhere" $?
N hosts restart pve2 --skip-fixed
for _ in $(seq 60); do sleep 5; o=$(N hosts); has "$o" '^HOSTS' && break; done; echo "$o" | tail -n 15
[ "$(n 2 'cat /proc/sys/kernel/random/boot_id')" = "$(cat boot.old)" ] && n 2 'qm status 201 | grep -q running && pct status 102 | grep -q running'; t "the host is not restarted, and its machines stay on" $?
n 2 'qm stop 201; qm set 201 --memory 256 >/dev/null'

say "the power fails on the host with Nightshift, halfway an update elsewhere"
n 3 'pct stop 103; pct destroy 103; pct create 103 "$(pveam list shared | awk "/debian/{print \$1}")" --hostname dns02 --memory 384 --cores 1 --rootfs shared:2 --unprivileged 1 --features nesting=1 --onboot 1 --net0 name=eth0,bridge=vmbr0,ip=10.9.0.103/24,gw=10.9.0.1 --nameserver 1.1.1.1 >/dev/null && pct start 103 && sleep 8'
start 103
halfway 3 103; kill -9 "$(cat pid1)"; echo "pve1 has no power"
rest 3 103; whole 3 103; t "dns02 finished its update" $?
vm 1 disk1.qcow2 3700; up 1 'pvecm status | grep -q "Quorate: *Yes" && touch /etc/pve/writable && rm /etc/pve/writable && systemctl is-active nightshift-web' 80
o=$(N run 103 --plain); echo "$o" | tail -n 8; has "$o" 'dns02.*(up to date|updated)'; t "after the power is back the next run just works" $?
finish
fi

say "signing in through OpenID"
n 1 'pveum realm add sso --type openid --issuer-url http://10.9.0.1:9000 --client-id nightshift --client-key test --username-claim preferred_username && pveum user add anna@sso && pveum acl modify / --users anna@sso --roles PVEAuditor && nightshift web'
python3 "$here/real_openid.py" 9000 https://10.9.0.11:8008; t "signing in through OpenID, by way of Proxmox itself" $?

say "updating everything"
o=$(N run linux --plain); echo "$o" | tail -n 30
for x in "1 101" "2 102" "3 103"; do c=$(left $x); [ "$c" = 0 ]; t "machine ${x#* } has nothing left to update ($c)" $?; done

say "restarting all hosts, one by one"
for i in 1 2 3; do n "$i" 'cat /proc/sys/kernel/random/boot_id'; done >boot.old
n 2 'pct set 104 --onboot 0; pct shutdown 104'          # what is off has to stay off; with onboot Proxmox itself would start it again
for _ in $(seq 20); do where | grep -q "104, 'pve2', 'stopped'" && break; sleep 3; done
really | tee where.old; N hosts
from=$(date +%s); watching=(); for a in 101 102 103 201; do (while :; do ping -c 1 -W 1 "10.9.0.$a" >/dev/null 2>&1 && date +%s.%N; sleep .5; done >"seen$a") & watching+=($!); done
N hosts restart pve1 pve2 pve3
for _ in $(seq 150); do sleep 6; o=$(N hosts); has "$o" '^HOSTS' && break; done      # no answer, or a connection that is closed: pve1 is restarting itself
sleep 60; to=$(date +%s); kill "${watching[@]}" 2>/dev/null; echo "$o"; n 1 'cat /var/log/nightshift/hosts.json 2>/dev/null || ls /var/log/nightshift' | head -c 1500; echo
for i in 1 2 3; do n "$i" 'cat /proc/sys/kernel/random/boot_id'; done >boot.new
[ "$(sort boot.old boot.new | uniq | wc -l)" = 6 ]; t "every host really restarted" $?
really | tee where.new; cmp -s where.old where.new && [ "$(grep -o running where.new | wc -l)" = 4 ]; t "every machine is home again, and what was off is still off" $?
n 2 'dmesg | grep -i mmp | tail -n 3'
# the longest time without an answer, also before the first and after the last one: a machine that never answered was away all the time
gap() { awk -v p="$from" -v to="$to" '$1-p>m {m=$1-p} {p=$1} END {if (to-p>m) m=to-p; printf "%d\n", m+.5}' "seen$1"; }
for a in 101 102 103 201; do echo "10.9.0.$a: away for at most $(gap $a) s"; done
[ "$(gap 201)" -lt 15 ]; t "the VM stayed on while it moved" $?
[ "$(gap 102)" -gt 0 ] && [ "$(gap 102)" -lt 90 ]; t "a container was only away for a moment" $?

say "a node drops out"
kill -9 "$(cat pid3)"; up 1 'pvesh get /nodes --output-format json | grep -q "\"offline\""'
o=$(N check all --plain); echo "$o" | tail -n 25
has "$o" 'web01.*up to date' && has "$o" 'node pve3 is offline'; t "a node drops out: the rest is still checked" $?
finish
