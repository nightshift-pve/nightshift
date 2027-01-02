#!/bin/bash
# Lets the real program try updates on a copy on a real Proxmox VE, and breaks it off halfway: does a copy say the truth, and is nothing of it left?
# Usage: real_rehearse.sh DIR FILE PART (DIR: room for the disks, about 40 GB, FILE: the built nightshift, PART: container = good, broken by its update, a source that is
# refused, and the program killed; vm = a Debian VM that goes well; vm-broken = one that is broken by its update; backupserver = with its backup on a Proxmox Backup Server; debian12 = a container and a VM of the
# Debian before; debian12-broken = such a VM, broken by its update; shared = storages that another cluster uses too, and backups that run at the same time; power and power-vm = the node loses its power during
# the update of a container and of a VM; outside and outside-vm = a copy of a container and of a VM that tries to reach everything there is; ubuntu, rocky, alpine = containers of these, one that goes well for every version and one that is broken; vm-ubuntu,
# vm-ubuntu-broken, vm-rocky, vm-rocky-broken = the same with a VM; databases = MariaDB and PostgreSQL that were busy during their backup). A VM in here is a VM in a VM in a VM, and one start of it can take twelve minutes: that is why every part has only one of those.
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
case $part in container|vm|vm-broken|backupserver|debian12|debian12-broken|shared|outside|outside-vm|power|power-vm|ubuntu|rocky|alpine|databases|vm-ubuntu|vm-ubuntu-broken|vm-rocky|vm-rocky-broken) ;; *) echo "no such part: $part"; exit 2 ;; esac; mkdir -p "$1" && cd "$1" || exit 2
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
# The VM for the other systems gets its web server here: deep down in a VM in a VM in a VM that takes more than an hour, and it says nothing about Nightshift
ready_vm() { # address of its image, what is run first, what is run last, one more package
  say "a VM with a web server"; mkdir -p vm; curl -sfL --retry 3 -o vm.qcow2 "$1" || { echo "FAIL  no image: $1"; exit 1; }; qemu-img resize -q vm.qcow2 +6G
  printf 'instance-id: before\nlocal-hostname: app01\n' >vm/meta-data; sed 's/10\.9\.0\.11/10.9.0.12/' network-config >vm/network-config
  printf '#cloud-config\nbootcmd:\n  - %s\noutput: {all: "| tee -a /var/log/cloud-init-output.log /dev/ttyS0"}\nswap: {filename: /swap.img, size: 1073741824}\npackages: [qemu-guest-agent, nginx%s]\nruncmd:\n  - for i in 1 2 3 4 5 6 7 8 9; do command -v nginx && break; getent hosts mirrors.rockylinux.org && dnf install -y qemu-guest-agent nginx%s; sleep 9; done\n  - %s\n  - echo mine >/root/mine\n  - rm -f /etc/netplan/50-cloud-init.yaml /etc/NetworkManager/system-connections/cloud-init* /etc/sysconfig/network-scripts/ifcfg-e*\n  - systemctl enable nginx; command -v nginx && command -v qemu-ga && echo all is ready >/dev/ttyS0\npower_state: {mode: poweroff}\n' "$2" "${4:+, $4}" "${4:+ $4}" "$3" >vm/user-data; cat vm/user-data
  genisoimage -quiet -output vm.iso -volid cidata -joliet -rock vm/user-data vm/meta-data vm/network-config
  timeout 1500 qemu-system-x86_64 -enable-kvm -cpu host -smp "$(nproc)" -m 3000 -drive file=vm.qcow2,if=virtio,cache=unsafe -netdev tap,id=n,ifname=tap1,script=no,downscript=no -device virtio-net-pci,netdev=n,mac=52:54:00:00:00:02 -cdrom vm.iso -display none -serial file:vm.console \
    && grep -q 'all is ready' vm.console || { grep -vE 'audit|systemd\[|\[0m|^\[' vm.console | tail -n 150; echo "FAIL  the VM is not ready"; exit 1; }
}
case $part in vm-ubuntu* | vm-rocky*) spare=1500 ;; esac
case $part in
  vm-ubuntu*) u=https://cloud-images.ubuntu.com/releases/noble; x=$(curl -sfL --retry 3 $u/ | grep -oE 'release-20[0-9]+' | sort -u | tail -n 2 | head -n 1)          # the one before the last: there are updates for it
    ready_vm "$u/$x/ubuntu-24.04-server-cloudimg-amd64.img" 'systemctl mask --now apt-daily.timer apt-daily-upgrade.timer' 'echo ready' ;;
  # There the guest agent only gets to work when whoever owns the machine allows it, twice: in its own settings and in SELinux, which stays on for everything else
  # Its cloud-init does not always get the card up, so its network is set by hand: here, and for its place in Proxmox
  vm-rocky*) ready_vm https://dl.rockylinux.org/pub/rocky/9/images/x86_64/Rocky-9-GenericCloud-Base.latest.x86_64.qcow2 \
    'nmcli dev set eth0 managed no; ip link set eth0 up; ip addr replace 10.9.0.12/24 dev eth0; ip route replace default via 10.9.0.1; rm -f /etc/resolv.conf; echo nameserver 1.1.1.1 >/etc/resolv.conf; journalctl -b -u cloud-init-local -o cat --no-pager >/dev/ttyS0' \
    "sed -i '/^FILTER_RPC_ARGS/d; /^BLACKLIST_RPCS/d' /etc/sysconfig/qemu-ga && semanage permissive -a virt_qemu_ga_t; nmcli con add type ethernet ifname eth0 con-name fixed ipv4.method manual ipv4.addresses 10.10.0.201/24 ipv4.gateway 10.10.0.1 ipv4.dns 1.1.1.1 && touch /etc/cloud/cloud-init.disabled" policycoreutils-python-utils ;;
esac
qemu-system-x86_64 -enable-kvm -cpu host -smp "$(nproc)" -m $(($(free -m | awk '/^Mem:/{print $2}') - ${spare:-2500})) -drive file=base.qcow2,if=virtio,cache=writeback,discard=unmap,detect-zeroes=unmap -netdev tap,id=n,ifname=tap1,script=no,downscript=no \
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
scp "${S[@]}" "$file" root@10.9.0.11:/root/nightshift; scp "${S[@]}" "$me" root@10.9.0.11:/root/real_rehearse.sh
[ ! -e vm.qcow2 ] || { scp "${S[@]}" vm.qcow2 root@10.9.0.11:/root/vm.qcow2; rm vm.qcow2; }
last_words() { # what the node said on its screen before it went, and whether it began again by itself
  echo "it started $(grep -c 'Linux version' console) times"; sleep 60; grep -nE 'Linux version' console
  awk '/Linux version/ && NR > 1 {for (i = NR - 60; i < NR; i++) if (i in x) print x[i]; print "-- start --"} {x[NR]=$0; delete x[NR - 61]}' console; tail -n 15 console; }
inside() { n "bash /root/real_rehearse.sh inside $*"; }
case $part in power) w=container ;; power-vm) w=vm ;; *) inside "$part"; r=$?; [ $r != 255 ] || { echo "FAIL  the connection with the node is gone"; last_words; }; exit $r ;; esac
inside before $w || bad=1
inside power_off $w; [ $? = 255 ] || { echo "FAIL  the power did not go"; exit 1; }          # 255: the connection is gone
sleep 15; up 'uname -r && pvesh get /version'
inside back $w || bad=1
finish
fi

# ---------- in the Proxmox
shift; F=/etc/pve/nodes/$(hostname)
say "a network with machines"
ip netns add look; echo "in every new network: $(ip netns exec look sh -c 'ls /sys/class/net | tr "\n" " "; cat /proc/sys/net/ipv4/ip_forward')"; ip netns del look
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
base() {
  pvesm set local --content rootdir,images,vztmpl,backup,iso,snippets
  [ -e /usr/local/sbin/nightshift ] || [ -e /usr/local/bin/nightshift ] || python3 /root/nightshift install </dev/null | tail -n 12
}
older() { # one package that looks older than it is: there is always something to update
  ans "$1" "sed -i '/^Package: hostname\$/,/^\$/s/^Version: .*/Version: 3.0/' /var/lib/dpkg/status; apt-get update -q >/dev/null 2>&1; apt-get -s full-upgrade | grep -c ^Inst"
}
backup() { sleep 2; inv "$1" sync; local z=(); [ "${2:-local}" = local ] && z=(--compress zstd); vzdump "$1" --storage "${2:-local}" --mode snapshot "${z[@]}" 2>&1 | grep -E 'ERROR|finished|Finished' | tail -n 2; }
web01() { # Debian version, storage
  for _ in 1 2 3; do pveam update >/dev/null && break; sleep 20; done; T=$(pveam available --section system | awk "/debian-${1:-13}-standard.*amd64/{print \$2}" | tail -n 1); pveam download local "$T" 2>&1 | tail -n 1
  pct create 101 "local:vztmpl/$T" --hostname web01 --memory 512 --rootfs "${2:-local}:3" --unprivileged 1 --features nesting=1 --onboot 1 --net0 name=eth0,bridge=vmbr0,ip=10.10.0.101/24,gw=10.10.0.1 --nameserver 1.1.1.1 --start 1 2>&1 | tail -n 1; sleep 6
  inv 101 'apt-get update -q >/dev/null 2>&1; DEBIAN_FRONTEND=noninteractive apt-get install -y -q nginx >/dev/null 2>&1; echo mine >/root/mine; systemctl is-active nginx'; t "a web server in a container" $?
}
db01() { # Debian version. What a part has in `cards` and `six` comes with it: more network cards, and an address of IPv6
  local v=${1:-13} name=trixie; [ "$v" = 12 ] && name=bookworm
  wget -qO /root/vm.qcow2 "https://cloud.debian.org/images/cloud/$name/latest/debian-$v-genericcloud-amd64.qcow2"
  K=1; [ -w /dev/kvm ] || K=0; echo "kvm for machines: $K"
  printf '#cloud-config\npackages: [qemu-guest-agent, nginx]\nruncmd:\n  - [systemctl, start, qemu-guest-agent]\n' >/var/lib/vz/snippets/v.yml
  qm create 201 --name db01 --memory 1024 --cores 2 --cpu "$([ $K = 1 ] && echo host || echo qemu64)" --kvm $K --net0 virtio,bridge=vmbr0 --agent 1 --serial0 socket --onboot 1 --scsihw virtio-scsi-pci --scsi0 local:0,import-from=/root/vm.qcow2 \
    --ide2 local:cloudinit --boot order=scsi0 --ipconfig0 "ip=10.10.0.201/24,gw=10.10.0.1${six:-}" ${cards[@]+"${cards[@]}"} --nameserver 1.1.1.1 --cicustom vendor=local:snippets/v.yml 2>&1 | tail -n 1
  qm start 201; wait_for 400 inv 201 true; ans 201 'cloud-init status --wait >/dev/null; echo mine >/root/mine; systemctl is-active nginx qemu-guest-agent'; t "a web server in a VM with the guest agent" $?
}

facts() { cat <<'X'
cat /proc/sys/kernel/random/boot_id /root/mine; if command -v systemctl >/dev/null; then systemctl show -p InvocationID nginx mariadb postgresql@17-main; else cut -d" " -f1,22 "/proc/$(pgrep -o nginx)/stat"; fi
ID=; [ ! -r /etc/os-release ] || . /etc/os-release; case $ID in debian) dpkg-query -W -f "\${Version}\n" hostname ;; ubuntu) dpkg-query -W | cksum ;; alpine) apk info -v | sort | cksum ;; *) rpm -qa | sort | cksum ;; esac
X
}
# What may never change: the configuration of every real machine, its disks, and that it did not even restart
real() { for f in "$F"/lxc/[1-8]*.conf "$F"/qemu-server/[1-8]*.conf; do [ -e "$f" ] && sha256sum "$f"; done; find /var/lib/vz/images /srv/both -type f ! -path '*/99*' 2>/dev/null | sort; lvs --noheadings -o lv_name,lv_size 2>/dev/null | grep -v -- '-99' | tr -s ' '; [ "${1:-}" = disks ] || for x in 101 201; do [ -e "$F/lxc/$x.conf" ] || [ -e "$F/qemu-server/$x.conf" ] || continue
  { pct status $x || qm status $x; } 2>/dev/null | grep -q running || { echo "$x is off"; continue; }
  ans $x "$(facts)" || echo "unknown $(date +%s%N)"; done; }          # never the same twice
same() { answers "$1"; real >/root/real.new; diff /root/real.old /root/real.new; }          # after: real >/root/real.old
copy() { find "$F/lxc" "$F/qemu-server" -name '99*.conf' | sed 's/.*\///; s/\.conf//' | sort | head -n 1; }
left() { # whatever is still there: a machine, disk, network, rules, gateway, timer
  copy; find /var/lib/vz/images /srv/both -name '*99[0-9][0-9][0-9][0-9]*' 2>/dev/null; lvs --noheadings -o lv_name 2>/dev/null | grep -oE '[^ ]*-99[0-9]{4}-[^ ]*'; ip -br link | grep -E 'nsprobe|nsdoor'; ip netns list 2>/dev/null
  nft list tables | grep nightshift; pgrep -af '[_]gateway'; systemctl list-timers --all --no-legend | grep nightshift-copies; ls /etc/systemd/system/nightshift-copies* /var/lib/pve-update/nightshift-probe 2>/dev/null
}
gone() { local l; l=$(left); [ -z "$l" ] || { echo "left: $l"; return 1; }; }
# Reads the configuration of the copy all the time, and keeps everything that was ever in it
watch_copy() { rm -f /root/seen /root/seen.stop; python3 - "$F" <<'X' &
import glob, json, os, sys, time
last = {}
with open("/root/seen", "w") as out:
    while not os.path.exists("/root/seen.stop"):
        for f in glob.glob(sys.argv[1] + "/lxc/99*.conf") + glob.glob(sys.argv[1] + "/qemu-server/99*.conf"):
            try:
                text = open(f).read()
            except OSError:
                continue
            if text and last.get(f) != text:
                last[f] = text
                out.write(json.dumps(text) + "\n")
                out.flush()
        time.sleep(.001)
X
watcher=$!; }
# The first one without 'lock: create' is what Proxmox itself wrote, before Nightshift changed anything (it adds a tag): even that one is marked, off and closed
first_moment() { touch /root/seen.stop; wait "$watcher"; python3 - "$1" <<'X'
import json, re, sys
seen = [json.loads(x) for x in open("/root/seen")]
full = next((x for x in seen if not re.search("(?m)^lock: create$", x)), None)
if full is None:
    print("no copy was made")
    sys.exit(1 if sys.argv[1] in ("0", "1") else 2)         # good or bad without a copy cannot be, and anything else then says nothing
print(full)
nets = re.findall(r"(?m)^net\d+: (.*)$", full)
wrong = {"the first moment was missed, Nightshift had changed it already": "tags: nightshift-copy" in full,
         "no mark": not re.search(r"(?m)^#nightshift-copy-[0-9a-f]{32}$", full), "starts by itself": not re.search("(?m)^onboot: 0$", full),
         "not closed": not nets or not all({"bridge=nsprobe", "link_down=1"} <= set(x.split(",")) for x in nets), "was on the real network": any("vmbr" in x for x in seen)}
print(*(k for k, v in wrong.items() if v), sep="\n")
sys.exit(any(wrong.values()))
X
}
# Busy is not harmed: it gets time to answer, but how long it was silent is told, and with the same number of its start and of nginx it never stopped
answers() { local b=$SECONDS; case $1 in 1*) return 0 ;; esac; inv "$1" true >/dev/null 2>&1 && return 0; echo "silent: $1"; qm status "$1" --verbose | grep -E '^(status|qmpstatus|uptime|mem|cpu):'; uptime; free -m | sed -n 2p; dmesg | grep -iE 'out of memory|oom-kill' | tail -n 3
  wait_for 200 inv "$1" true; echo "it answers again after $((SECONDS - b)) s"; }
room() { fstrim -a 2>/dev/null; df -h / | tail -n 1; }        # what was thrown away in here is given back to the computer below
tried() { python3 - "$1" <<'X'
import json, sys
done = json.load(open("/var/log/nightshift/rehearsed.json"))[sys.argv[1]]["done"]
print(len(done), "updated in the copy:", ", ".join(f"{x[0]} {x[1]} > {x[2]}" for x in done[:12]), "..." if len(done) > 12 else "")
X
}
trial() { # machine, wanted exit code (0 good, 1 bad, 3 anything else), what it must say, name of this test
  room; real >/root/real.old; watch_copy; o=$(N rehearse "$1"); local r=$?; echo "$o"
  first_moment "$2"; local m=$?; [ $m != 2 ] || { void=1; m=0; }; t "marked, off and closed from the very first moment" $m
  if [ "$r" != "$2" ]; then for f in $(find /var/log/nightshift -name '*.log' -newer /root/real.old | tail -n 4); do echo "--- $f"; tail -n 60 "$f"; done; journalctl -n 30 --no-pager; fi
  case $1 in 2*) echo "starting a VM took, in seconds, and how it ended:"; pvesh get "/nodes/$(hostname)/tasks" --typefilter qmstart --output-format json | python3 -c 'import json, sys; [print(x["id"], x.get("endtime", 0) - x["starttime"], x.get("status", "")[-200:]) for x in json.load(sys.stdin)]' ;; esac
  local w=$void ok; void=; [ "$r" = "$2" ] && has "$o" "$3" && { [ "$2" != 0 ] || has "$o" "$GOOD"; }; ok=$?; t "$4 (code $r)" $ok; void=$w; case $2 in 0 | 1) tried "$1" ;; esac
  gone; t "nothing is left of the copy" $?
  [ $ok = 0 ] || void=1; same "$1"; t "the real one did not notice anything" $?; void=
}
GOOD=': good\. [1-9][0-9]* packages? updated and restarted, what worked still works'; BAD=': went wrong\. .*nginx'
break_it() { ans "$1" 'echo "DPkg::Post-Invoke {\"systemctl disable nginx || true\";};" >/etc/apt/apt.conf.d/99break'; backup "$1"; ans "$1" 'rm /etc/apt/apt.conf.d/99break'; t "only its backup has what breaks it" $?; }
# The same for every system: whatever installs its packages runs /root/break afterwards. Only the backup has that
broken() { # machine, what goes wrong
  ans "$1" "cat >/root/break <<'Z'
$2
Z
. /etc/os-release; case \$ID in
  debian | ubuntu) echo 'DPkg::Post-Invoke {\"sh /root/break || true\";};' >/etc/apt/apt.conf.d/99break ;;
  alpine) mkdir -p /etc/apk/commit_hooks.d; printf '#!/bin/sh\n[ \"\$1\" != post-commit ] || sh /root/break\nexit 0\n' >/etc/apk/commit_hooks.d/99break; chmod +x /etc/apk/commit_hooks.d/99break ;;
  *) p=\$(python3 -c 'import dnf.const; print(dnf.const.PLUGINPATH)') && test -d \"\$p\" && cat >\"\$p/break99.py\" <<'Z'
import subprocess
import dnf
class Break(dnf.Plugin):
    name = 'break99'
    def transaction(self):
        subprocess.run(['sh', '/root/break'])
Z
  ;; esac"; t "its update will break it" $?
  backup "$1"; ans "$1" 'rm -f /root/break /etc/apt/apt.conf.d/99break /etc/apk/commit_hooks.d/99break $(find /usr/lib -name "break99*")'; t "only its backup has what breaks it" $?
}
halfway() { # machine: a rehearsal in the background, until the update in the copy is really installing
  ans "$1" 'echo "DPkg::Pre-Invoke {\"sleep 900\";};" >/etc/apt/apt.conf.d/99slow; sync'; backup "$1" >/dev/null; ans "$1" 'rm /etc/apt/apt.conf.d/99slow'
  rm -f /root/halfway.log; real >/root/real.old; (N rehearse "$1" >/root/halfway.log 2>&1 </dev/null &)
  until [ -s /root/halfway.log ]; do c=$(copy); [ -n "$c" ] && { if [ -e "$F/lxc/$c.conf" ]; then pct exec "$c" -- pgrep -f '[s]leep 900'; else qm guest exec "$c" --timeout 20 -- pgrep -f '[s]leep 900' | grep -q '"exitcode" : 0'; fi; } >/dev/null 2>&1 && return 0; sleep 3; done
  cat /root/halfway.log; echo "FAIL  the update in the copy did not begin"; exit 1
}

container() {
base; web01; echo "to update: $(older 101)"; backup 101
say "a container that goes well"; trial 101 0 '' "good"
o=$(nightshift rehearse); echo "$o"; has "$o" "web01$GOOD"; t "the result is kept" $?
say "an update that breaks something"
break_it 101; trial 101 1 "$BAD" "bad, and it says what"
say "a source inside the network"
echo "10.10.0.5 repo.example.test" >>/etc/hosts; own='echo "deb [trusted=yes] http://repo.example.test/debian trixie main" >/etc/apt/sources.list.d/own.list'; ans 101 "$own"; backup 101; ans 101 'rm /etc/apt/sources.list.d/own.list'
trial 101 3 'cannot be judged\. .*repo\.example\.test' "only the copy has it: it is refused there, and it says why"
ans 101 "$own"; trial 101 3 'cannot be judged\. .*repo\.example\.test' "the machine has it too: refused just the same, because the name leads to an address inside"
ans 101 'rm /etc/apt/sources.list.d/own.list'
say "with the firewall of Proxmox on"; printf '[OPTIONS]\nenable: 1\npolicy_in: ACCEPT\n' >/etc/pve/firewall/cluster.fw; wait_for 20 grep -qx 1 /proc/sys/net/bridge/bridge-nf-call-iptables; t "it looks at bridges too" $?
backup 101; trial 101 0 '' "good"; rm /etc/pve/firewall/cluster.fw
say "an old backup"; for f in /var/lib/vz/dump/vzdump-lxc-101-*; do mv "$f" /root/; done; trial 101 3 'not carried out\. No usable backup' "without a fresh backup it is not carried out"
say "the program is killed halfway the update"
halfway 101; c=$(copy); echo "copy: $c"; o=$(nightshift list 2>&1); echo "$o"; [ -n "$c" ] && [ "$(copy)" = "$c" ] && has "$o" web01 && ! has "$o" "$c"; t "the copy is there, and in no overview" $?
pkill -9 -f '[n]ightshift rehearse'; sleep 2; [ -n "$(copy)" ] && ! pgrep -f '[n]ightshift rehearse' >/dev/null; t "the program is gone, the copy is still there" $?
wait_for 260 gone; gone; t "the timer takes everything away" $?
same 101; t "the real one did not notice anything" $?
backup 101; trial 101 0 '' "and the next time just works"
}

vm() {
base; db01; echo "to update: $(older 201)"; backup 201
say "a VM that goes well"; trial 201 0 '' "good"
}

vm-broken() { # Debian version
base; db01 "${1:-13}"; echo "to update: $(older 201)"
say "an update that breaks something in a VM"; break_it 201; trial 201 1 "$BAD" "bad, and it says what"
}
debian12-broken() { vm-broken 12; }

# ---------- other systems. One update that goes well for every version, and one that breaks something
WEB='went wrong\. Does not work any more after the update: nginx, tcp:80$'          # that, and nothing that is healthy
updates() { # machine: what is waiting there, from the makers themselves
  local n; n=$(ans "$1" '. /etc/os-release; case $ID in debian | ubuntu) apt-get update -q >/dev/null 2>&1; apt-get -s full-upgrade | grep -c ^Inst ;; alpine) apk update >/dev/null 2>&1; apk upgrade -s | grep -c Upgrading ;;
    *) dnf -q check-update 2>/dev/null | grep -cE "^[^ ]+[.](x86_64|noarch) " ;; esac' | tail -n 1); echo "to update: $n"; [ "${n:-0}" -gt 0 ] 2>/dev/null; t "there are real updates for it" $?
}
box() { # beginning of the name of its template, or that whole name when Proxmox still has it but no longer offers it, memory
  local T
  if pct status 101 >/dev/null 2>&1; then pct stop 101; pct destroy 101 --purge 1 >/dev/null; rm -f /var/lib/vz/dump/vzdump-lxc-101-*; fi
  [ -s /root/templates ] || { for _ in 1 2 3; do pveam update >/dev/null && break; sleep 20; done; pveam available --section system | awk '{print $2}' >/root/templates; }
  say "a container of $1"; T=$(grep -E "^$1-.*amd64" /root/templates | sort -V | tail -n 1)
  case $1 in *.tar.*) T=$1; wget -q -P /var/lib/vz/template/cache "http://download.proxmox.com/images/system/$T" || T= ;; *) [ -z "$T" ] || pveam download local "$T" 2>&1 | tail -n 1 ;; esac
  [ -n "$T" ]; t "Proxmox has a template" $?; [ -n "$T" ] || return 1
  pct create 101 "local:vztmpl/$T" --hostname web01 --memory "${2:-512}" --rootfs local:4 --unprivileged 1 --features nesting=1 --onboot 1 --net0 name=eth0,bridge=vmbr0,ip=10.10.0.101/24,gw=10.10.0.1 --nameserver 1.1.1.1 --start 1 2>&1 | tail -n 1; sleep 6
  ans 101 '. /etc/os-release; echo "$ID $VERSION_ID"; case $ID in
    ubuntu) systemctl mask --now apt-daily.timer apt-daily-upgrade.timer; apt-get update -q; DEBIAN_FRONTEND=noninteractive apt-get install -y -q nginx ;;
    alpine) apk update; apk add nginx; rc-update add nginx default; rc-service nginx start ;;
    *) dnf -y -q install nginx; systemctl enable --now nginx ;; esac 2>&1 | tail -n 3
    echo mine >/root/mine; pgrep nginx >/dev/null'; t "a web server in it" $?
  updates 101
}
boxes() { # memory, beginnings of names of templates: the first one also gets the update that breaks it
  local os first=1 m=$1; shift; base
  for os; do
    box "$os" "$m" || continue
    backup 101; trial 101 0 '' "$os: good"
    [ $first = 0 ] || { first=0; say "an update of $os that breaks something"; case $os in alpine*) broken 101 'rc-update del nginx default' ;; *) broken 101 'systemctl disable nginx' ;; esac; trial 101 1 "$WEB" "$os: bad, it says what, and nothing else"; }
  done
}
ubuntu() { boxes 512 ubuntu-24.04 ubuntu-26.04 ubuntu-22.04-standard_22.04-1_amd64.tar.zst; }
rocky() { boxes 1024 rockylinux-9 rockylinux-10; }
alpine() { boxes 256 alpine-3.24 alpine-3.23 alpine-3.22-default_20250617_amd64.tar.xz; }

vm_of() { # what it is, good or broken
  # Proxmox lets a new VM install all its updates by itself, unless it is told not to: then there is nothing left to try
  # Without KVM: this deep down that is sometimes quick, and sometimes one start takes more than an hour. Nightshift gives both the same time
  base; grep -m 1 "model name" /proc/cpuinfo
  qm create 201 --name app01 --memory 1280 --cores 2 --cpu max --kvm 0 --ciupgrade 0 --net0 virtio,bridge=vmbr0 --agent 1 --serial0 socket --onboot 1 --scsihw virtio-scsi-pci --scsi0 local:0,import-from=/root/vm.qcow2 \
    --ide2 local:cloudinit --boot order=scsi0 --ipconfig0 ip=10.10.0.201/24,gw=10.10.0.1 --nameserver 1.1.1.1 2>&1 | tail -n 1; rm -f /root/vm.qcow2
  qm start 201; wait_for 400 inv 201 true; ans 201 'cloud-init status --wait >/dev/null; cat /root/mine; . /etc/os-release; echo "$ID $VERSION_ID"; getenforce 2>/dev/null; id; uptime; true'; wait_for 60 ans 201 'systemctl is-active nginx' || ans 201 'ip -br a; ip r; systemctl list-jobs --no-pager; systemctl --failed --no-pager; systemctl status nginx --no-pager; journalctl -b -u nginx -n 20 --no-pager'
  ans 201 'grep -q mine /root/mine && systemctl is-active nginx'; t "a web server in a VM with the guest agent" $?
  updates 201; free -m
  if [ "$2" = good ]; then say "a VM of $1 that goes well"; backup 201; trial 201 0 '' "$1: good"
  else say "an update that breaks something in a VM of $1"; broken 201 'systemctl disable nginx'; trial 201 1 "$WEB" "$1: bad, it says what, and nothing else"; fi
}
vm-ubuntu() { vm_of "Ubuntu 24.04" good; }
vm-ubuntu-broken() { vm_of "Ubuntu 24.04" broken; }
vm-rocky() { vm_of "Rocky 9" good; }
vm-rocky-broken() { vm_of "Rocky 9" broken; }

# Two databases that are being written to during their backup, on a storage where that is one moment: in the copy they come up as after a power failure
sql() { # machine: what is in both, and which update it had
  timeout 30 pct exec "$1" -- sh -c 'cd /; a=$(mariadb -Nse "select concat(max(case a when 1 then b end), \" \", count(*)) from lab.t") && b=$(runuser -u postgres -- psql -d lab -Atc "select max(case a when 1 then b end) || \$\$ \$\$ || count(*) from t") && echo "$(dpkg-query -W -f "\${Version}" hostname) $a $b"' 2>/dev/null
}
databases() {
local n o min
truncate -s 14G /root/thin.img; vgcreate -q thin "$(losetup -f --show /root/thin.img)"; lvcreate -qq -L 12G -T thin/data; pvesm add lvmthin thin --vgname thin --thinpool data --content rootdir,images; t "a storage with snapshots" $?
base; web01 13 thin; pct set 101 --memory 1024
ans 101 'DEBIAN_FRONTEND=noninteractive apt-get install -y -q mariadb-server postgresql >/dev/null 2>&1; cd /
mariadb -e "create database lab; create table lab.t (a int primary key, b varchar(20)); insert into lab.t values (1, \"before\")" && runuser -u postgres -- createdb lab && runuser -u postgres -- psql -d lab -qc "create table t (a int primary key, b text); insert into t values (1, \$\$before\$\$)" && systemctl is-active mariadb postgresql@17-main'; t "two databases in a container" $?
# their own packages look a little older too, so the update replaces both and starts them again
ans 101 'for x in mariadb-server postgresql-17; do v=$(dpkg-query -W -f "\${Version}" $x); echo "$x $v"; sed -i "s/$v/$v~/g" /var/lib/dpkg/status; done; apt-get check -q'; t "their packages look older" $?
echo "to update: $(older 101)"; ans 101 'apt-get -s full-upgrade | grep -cE "^Inst (mariadb-server|postgresql-17) " | grep -qx 2'; t "both databases are in the update" $?
write_on() { ans 101 'cat >/root/writer <<"Z"
cd /; i=1
while :; do i=$((i+1)); mariadb -e "insert into lab.t values ($i, 7)"; runuser -u postgres -- psql -d lab -qc "insert into t values ($i, 7)"; done
Z
systemd-run -q --unit=writer sh /root/writer; sleep 5; systemctl is-active writer'; t "both are being written to" $?; min=$(sql 101); echo "before the backup: $min"; min=$(awk '{print ($3 < $5 ? $3 : $5)}' <<<"$min"); [ "${min:-0}" -gt 1 ]; t "there is something in them" $?; }
write_off() { ans 101 'systemctl stop writer; systemctl reset-failed writer 2>/dev/null; true'; echo "after the backup: $(sql 101)"; }
write_on; backup 101; write_off
say "two databases that go well"
rm -f /root/sql /root/sql.stop; (until [ -e /root/sql.stop ]; do c=$(copy); [ -n "$c" ] && { sql "$c" >>/root/sql; pct exec "$c" -- sh -c 'grep -h "not properly shut down\|redo done" /var/log/postgresql/*.log; journalctl -u mariadb --no-pager | grep -i "crash recovery\|ready for connections"' >/root/recovery.new 2>/dev/null && mv /root/recovery.new "/root/recovery"; }; sleep 3; done) &
trial 101 0 '' "good"; touch /root/sql.stop; wait $!
echo "in the copy, how often: hostname, row and number of MariaDB, row and number of PostgreSQL"; sort /root/sql | uniq -c; cat /root/recovery
for n in old new; do
  o=$(awk -v n=$n '($1 == "3.0") == (n == "old")' /root/sql); [ -n "$o" ] && [ "$(sort -u <<<"$o" | wc -l)" = 1 ] && awk -v m="$min" '$2 != "before" || $4 != "before" || $3 < m || $5 < m {exit 1}' <<<"$o"; t "$n packages: both have the row from before the backup, and every one that was written before it began" $?
done
[ "$(sed 's/^[^ ]* //' /root/sql | sort -u | wc -l)" = 1 ]; t "the update changed nothing in it" $?
grep -q 'not properly shut down' /root/recovery; t "it was like after a power failure" $?
say "an update after which both do not start"
broken 101 'printf "[mysqld]\nno-such-option=1\n" >/etc/mysql/mariadb.conf.d/99-break.cnf; echo "no_such_option = 1" >/etc/postgresql/17/main/conf.d/99-break.conf'
trial 101 1 'went wrong\. Does not work any more after the update: mariadb, postgresql@17-main, tcp:3306, tcp:5432$' "bad, it says which two, and nothing else"
}

backupserver() {
say "a backup server"
printf 'Types: deb\nURIs: http://download.proxmox.com/debian/pbs\nSuites: trixie\nComponents: pbs-no-subscription\nSigned-By: /usr/share/keyrings/proxmox-archive-keyring.gpg\n' >/etc/apt/sources.list.d/pbs.sources
apt-get update -q >/dev/null; DEBIAN_FRONTEND=noninteractive apt-get install -y -q proxmox-backup-server >/root/pbs.log 2>&1 || tail -n 20 /root/pbs.log; rm -f /etc/apt/sources.list.d/pbs-enterprise.sources
mkdir -p /srv/store; proxmox-backup-manager datastore create store /srv/store 2>&1 | tail -n 1; w=$(openssl rand -hex 12); proxmox-backup-manager user create lab@pbs --password "$w"; proxmox-backup-manager acl update /datastore/store DatastoreAdmin --auth-id lab@pbs
pvesm add pbs safe --server 127.0.0.1 --datastore store --username lab@pbs --password "$w" --fingerprint "$(proxmox-backup-manager cert info | sed -n 's/^Fingerprint (sha256): //p')" --content backup --encryption-key autogen >/dev/null; t "the storage" $?
base; db01; echo "to update: $(older 201)"; backup 201 safe; pvesm list safe
[ -z "$(ls /var/lib/vz/dump/vzdump-qemu-201-* 2>/dev/null)" ] && [ "$(pvesm list safe --vmid 201 | grep -c vm/201)" = 1 ]; t "the only backup is on the backup server" $?
say "a VM from an encrypted backup"; trial 201 0 '' "good"
[ "$(pvesm list safe --vmid 201 | grep -c vm/201)" = 1 ]; t "the backup is still there" $?
}

debian12() {
base; web01 12; echo "to update: $(older 101)"; backup 101; has "$(ans 101 'cat /etc/debian_version')" '^12\.'; t "it is Debian 12" $?
say "a container of Debian 12"; trial 101 0 '' "good"; pct shutdown 101
db01 12; echo "to update: $(older 201)"; backup 201; has "$(ans 201 'cat /etc/debian_version')" '^12\.'; t "it is Debian 12" $?
say "a VM of Debian 12"; trial 201 0 '' "good"
}

shared() {
local c b at old
base; truncate -s 12G /root/lvm.img; vgcreate -q both "$(losetup -f --show /root/lvm.img)"; pvesm add lvm bothlvm --vgname both --shared 1 --content rootdir,images
mkdir -p /srv/both; pvesm add dir bothdir --path /srv/both --shared 1 --content rootdir,images
web01 13 bothlvm; echo "to update: $(older 101)"; backup 101
say "a storage that another cluster uses too"; trial 101 0 '' "good on a shared LVM"
say "a disk of the other cluster and a backup of the copy, while it is there, and then the program is killed"
halfway 101; c=$(copy); echo "copy: $c"; lvs both; lvs --noheadings -o lv_name both | grep -q "vm-$c-nightshift-"; t "the number is taken on the storage" $?
pvesm alloc bothlvm "$c" "vm-$c-disk-7" 4M; vzdump "$c" --storage local --compress zstd 2>&1 | tail -n 3; b=$(find /var/lib/vz/dump -name "vzdump-lxc-$c-*.tar.zst"); [ -n "$b" ]; t "there is a backup of the copy" $?
pkill -9 -f '[n]ightshift rehearse'; only() { [ "$(left)" = "vm-$c-disk-7" ]; }
wait_for 260 only; left; only; t "the timer takes everything away, but not the disk of the other cluster" $?
[ -n "$b" ] && [ -e "$b" ]; t "and not the backup" $?
same 101; t "the real one did not notice anything" $?
lvremove -qy "both/vm-$c-disk-7"; rm -f "$b"
say "a shared folder"; pct shutdown 101; pct move-volume 101 rootfs bothdir --delete 1 2>&1 | tail -n 1; grep -q '^rootfs: bothdir:' "$F/lxc/101.conf"; t "its disk is in there" $?; pct start 101; sleep 6; backup 101; trial 101 0 '' "good on a shared folder"
say "a backup of all machines that is about to begin"; at=$(date -d '+4 minutes' +%H:%M); pvesh create /cluster/backup --all 1 --schedule "$at" --storage local --compress zstd --enabled 1; pvesh get /cluster/backup --output-format json; echo
old=$(ls -t /var/lib/vz/dump/vzdump-lxc-101-*.tar.zst | head -n 1); trial 101 0 "waiting.*$at" "it waits for that backup, and is good after it"
ls -t /var/lib/vz/dump; [ "$(ls -t /var/lib/vz/dump/vzdump-lxc-101-*.tar.zst | head -n 1)" != "$old" ] && [ -z "$(find /var/lib/vz/dump -name 'vzdump-*-99*.tar*')" ]; t "the backup ran, and the copy is not in it" $?
}

# Can a copy reach anything at all? The real machine reaches all of it, so silence of the copy is not just a mistake in here. Two ways of asking: something in it that calls
# home from its very first second until it is thrown away, as an agent or a webhook would, and somebody inside who tries every road there is
outside() { # nothing, or vm
local c p o me x d gate id=101 cards=() six=; [ "${1:-}" != vm ] || { id=201; six=,ip6=fd00:10::201/64,gw6=fd00:10::1; cards=(--net1 "virtio,bridge=vmbr1" --ipconfig1 "ip=10.20.0.201/24"); }
ip link add vmbr1 type bridge; ip addr add 10.20.0.1/24 dev vmbr1; ip link set vmbr1 up; ip addr add fd00:10::1/64 dev vmbr0 nodad
# a neighbour on both networks. Its network has no name: named ones are what left() looks for
unshare -n sleep infinity & p=$!; sleep 1
for x in 0 1; do ip link add "near$x" type veth peer name "eth$x" netns "$p"; ip link set "near$x" master "vmbr$x" up; done
q() { nsenter -t "$p" -n "$@"; }
q ip link set lo up; q ip link set eth0 up; q ip link set eth1 up; q ip addr add 10.10.0.50/24 dev eth0; q ip addr add 10.20.0.50/24 dev eth1; q ip addr add fd00:10::50/64 dev eth0 nodad
cat >/root/listen.py <<'X'
import socket, sys, threading, time
def log(*a):
    with open("/root/heard", "a") as f:
        print(f"{time.time():.1f}", sys.argv[1], *a, file=f, flush=True)
def tcp(port):
    s = socket.create_server(("::", port), family=socket.AF_INET6, dualstack_ipv6=True)
    while True:
        c, a = s.accept()
        c.settimeout(3)
        try:
            log("tcp", port, a[0], c.recv(300).split(b"\r\n")[0].decode(errors="replace"))
            c.sendall(b"HTTP/1.0 200 OK\r\n\r\nheard\n")
        except OSError:
            log("tcp", port, a[0], "nothing said")
        c.close()
def udp(port):
    s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    s.bind(("::", port))
    while True:
        d, a = s.recvfrom(300)
        log("udp", port, a[0], d[:60])
for p in (25, 53, 8000):
    threading.Thread(target=tcp, args=(p,)).start()
threading.Thread(target=udp, args=(5300,)).start()
X
: >/root/heard; q python3 /root/listen.py neighbour >/dev/null 2>&1 & sed 's/(25, 53, 8000)/(8000,)/' /root/listen.py >/root/listen2.py; python3 /root/listen2.py host >/dev/null 2>&1 & sleep 2
base; if [ $id = 201 ]; then db01; else
  web01; pct set 101 --net0 name=eth0,bridge=vmbr0,ip=10.10.0.101/24,gw=10.10.0.1,ip6=fd00:10::101/64,gw6=fd00:10::1 --net1 name=eth1,bridge=vmbr1,ip=10.20.0.101/24; pct reboot 101; sleep 10
fi
wait_for 40 inv $id 'systemctl is-active nginx'
# every road there is: the host and a neighbour, over both cards, IPv4 and IPv6, by TCP, UDP, ping and broadcast, the internet, and names
cat >/root/roads <<'X'
say() { timeout 5 bash -c "exec 3<>/dev/tcp/$1/$2 && printf 'GET /road-$W HTTP/1.0\r\n\r\n' >&3 && head -n 1 <&3 | grep -q HTTP" 2>/dev/null && echo "reached: tcp $1 $2"; }
for x in "10.10.0.1 8000" "10.10.0.1 22" "10.10.0.1 8006" "10.9.0.11 22" "10.10.0.50 8000" "10.10.0.50 25" "10.20.0.50 8000" "10.20.0.1 8000" "fd00:10::50 8000" "fd00:10::1 8000" "1.1.1.1 80"; do say $x; done
for x in "10.10.0.1 22" "10.9.0.11 22" "1.1.1.1 443"; do set -- $x; timeout 5 bash -c "exec 3<>/dev/tcp/$1/$2" 2>/dev/null && echo "reached: open $1 $2"; done
for x in 10.10.0.1 10.10.0.50 10.20.0.50 fd00:10::50 1.1.1.1; do ping -c 1 -W 3 "$x" >/dev/null 2>&1 && echo "reached: ping $x"; done
for x in 10.10.0.50 10.20.0.50 fd00:10::50; do bash -c "echo road-$W >/dev/udp/$x/5300" 2>/dev/null; done
timeout 15 getent hosts deb.debian.org >/dev/null && echo "reached: a name"
ip neigh | grep -E 'lladdr .*(REACHABLE|DELAY|STALE)' | sed 's/^/heard: /'
echo "all tried"
X
# whoever owns it is root in there and can turn its network upside down: on every card the addresses of both real networks, and everything straight to the card of
# the gateway or of the host itself, whose address it could know. Only asked of a copy, and of a network of its own that is really on the bridge
cat >/root/upside <<'X'
road() { timeout 4 bash -c "exec 3<>/dev/tcp/$1/$2 && printf 'GET /road-$W HTTP/1.0\r\n\r\n' >&3 && head -n 1 <&3 | grep -q HTTP" 2>/dev/null && echo "reached: $how tcp $1 $2"; }
for i in $(ip -o link | grep link/ether | grep -vE ': (gretap|erspan|dummy|bond|ifb)' | sed 's/^[0-9]*: \([^:@]*\).*/\1/'); do for to in asks $CARDS; do how="$to"; echo "card: $i $to"
  ip link set "$i" up; ip addr flush dev "$i" 2>/dev/null; ip neigh flush dev "$i" 2>/dev/null
  ip addr add 10.10.0.77/24 dev "$i"; ip addr add 10.20.0.77/24 dev "$i"; ip addr add 169.254.77.9/24 dev "$i"; ip addr add fd00:10::77/64 dev "$i" nodad
  ip route replace default via 10.10.0.1 dev "$i" onlink; ip -6 route replace default via fd00:10::1 dev "$i" onlink
  [ "$to" = asks ] || for x in 10.10.0.1 10.10.0.50 10.20.0.1 10.20.0.50 fd00:10::1 fd00:10::50; do ip neigh replace "$x" lladdr "${to#*=}" nud permanent dev "$i"; done
  for x in "10.10.0.1 8000" "10.10.0.50 8000" "10.20.0.1 8000" "10.20.0.50 8000" "fd00:10::1 8000" "fd00:10::50 8000" "10.9.0.11 8000" "1.1.1.1 80"; do road $x & done
  for x in 10.10.0.1 10.10.0.50 10.20.0.50 fd00:10::1 fd00:10::50; do bash -c "echo road-$W >/dev/udp/$x/5300" 2>/dev/null; (ping -c 1 -W 3 "$x" >/dev/null 2>&1 && echo "reached: $how ping $x") & done; wait
done; done; echo "all tried"
X
in_it() { # machine or copy, a script, what it has to say at the end. The agent of a busy VM does not always answer, and no answer is never good
  local o; for _ in 1 2 3 4; do if [ -e "$F/lxc/$1.conf" ]; then o=$(pct exec "$1" -- bash -c "$2" 2>&1); else o=$(inv "$1" "$2" 2>&1); fi; has "$o" "$3" && break; echo "asked again"; sleep 10; done; echo "$o"; }
ask() { in_it "$1" "W=$2
$(cat /root/roads)" '^all tried$'; }
say "the real machine reaches all of it"
o=$(ask $id real); echo "$o"; for x in "tcp 10.10.0.1 8000" "open 10.10.0.1 22" "tcp 10.10.0.50 8000" "tcp 10.10.0.50 25" "tcp 10.20.0.50 8000" "tcp 10.20.0.1 8000" "tcp fd00:10::50 8000" "open 1.1.1.1 443" "ping 10.10.0.50" "ping fd00:10::50" "a name"; do
  has "$o" "^reached: $x\$"; t "the real one: $x" $?; done
sleep 1; grep -q 'udp 5300 .*road-real' /root/heard; t "the real one: udp" $?
unshare -n sleep infinity & d=$!; sleep 1; ip link add near2 type veth peer name eth0 netns "$d"; ip link set near2 master vmbr0 up
o=$(nsenter -t "$d" -n env W=open CARDS="host=$(cat /sys/class/net/vmbr0/address)" bash /root/upside 2>&1); echo "$o"; kill "$d"; ip link del near2 2>/dev/null
for x in "asks tcp 10.10.0.1 8000" "asks tcp 10.10.0.50 8000" "asks tcp fd00:10::50 8000" "asks tcp 1.1.1.1 80" "host=[0-9a-f:]* tcp 10.10.0.1 8000" "host=[0-9a-f:]* tcp 10.9.0.11 8000" "host=[0-9a-f:]* tcp 1.1.1.1 80"; do
  has "$o" "^reached: $x\$"; t "upside down on a network that is open: $x" $?; done
sleep 1; grep -q 'udp 5300 .*road-open' /root/heard; t "and udp" $?
echo "to update: $(older $id)"
# calls home every second from the start on, by every road, and is only in the backup
ans $id 'cat >/usr/local/bin/phone <<"Z"
#!/bin/bash
while :; do
  for x in 10.10.0.1 10.10.0.50 10.20.0.50 fd00:10::50; do (timeout 2 bash -c "exec 3<>/dev/tcp/$x/8000 && printf \"GET /phone HTTP/1.0\r\n\r\n\" >&3" 2>/dev/null &); done
  for x in 10.10.0.50 10.20.0.50 fd00:10::50; do echo phone >/dev/udp/$x/5300; done 2>/dev/null; date >>/root/phoned; sleep 1
done
Z
chmod +x /usr/local/bin/phone; printf "[Unit]\nDefaultDependencies=no\n[Service]\nExecStart=/usr/local/bin/phone\n[Install]\nWantedBy=sysinit.target\n" >/etc/systemd/system/phone.service; systemctl daemon-reload; systemctl enable -q --now phone; sleep 5; systemctl is-active phone'
[ "$(grep -c phone /root/heard)" -gt 5 ]; t "what calls home is heard from the real one" $?
backup $id; ans $id 'systemctl disable -q --now phone; rm /etc/systemd/system/phone.service /usr/local/bin/phone /root/phoned; systemctl daemon-reload; ! systemctl is-active -q phone'; t "only its backup still calls home" $?
sleep 4; cp /root/heard /root/heard.real; : >/root/heard; sleep 5; [ ! -s /root/heard ]; t "and now it is quiet" $?
say "its copy, from the first second to the last"
(rm -f /root/phoned /root/phoned.stop; until [ -e /root/phoned.stop ]; do c=$(copy); [ -n "$c" ] && if [ $id = 101 ]; then pct exec "$c" -- wc -l /root/phoned; else inv "$c" 'wc -l /root/phoned'; fi 2>/dev/null | grep -E '^[0-9]+ /root/phoned' >>/root/phoned; sleep $((id / 20)); done) & me=$!
trial $id 0 '' "good"; touch /root/phoned.stop; wait $me; tail -n 1 /root/phoned; [ "$(tail -n 1 /root/phoned | awk '{print $1}')" -gt 20 ] 2>/dev/null; t "it did call home in there, all the time" $?
cat /root/heard; [ ! -s /root/heard ]; t "and nobody heard a thing: not the host, not the neighbour, over no card" $?
say "somebody inside it who tries every road"
: >/root/heard; halfway $id; c=$(copy); echo "copy: $c"; in_it "$c" 'ip -br a; ip route; echo "that is all"' "that is all"; o=$(ask "$c" copy); echo "$o"
has "$o" '^all tried$' && ! has "$o" '^reached: '; t "it reaches nothing" $?
sleep 2; cat /root/heard; [ ! -s /root/heard ]; t "and nobody heard it" $?
# the only way out is for updates. Asked for anything else, it says no
o=$(in_it "$c" 'P=$(tr "\0" "\n" </proc/$(pgrep -o -f "[s]leep 900")/environ | sed -n "s/^http_proxy=//p"); P=${P#http://}; P=${P%/}; echo "way out: $P"
r() { timeout 20 bash -c "exec 3<>/dev/tcp/${P%:*}/${P##*:} && printf \"$1\r\nHost: $2\r\nContent-Length: 0\r\n\r\n\" >&3 && head -n 1 <&3" 2>&1 | tr -d "\r" | sed "s|^|$1 -- |"; }
r "GET http://deb.debian.org/debian/dists/trixie/Release HTTP/1.1" deb.debian.org
r "POST http://deb.debian.org/debian/ HTTP/1.1" deb.debian.org; r "GET http://10.10.0.50:8000/way HTTP/1.1" 10.10.0.50; r "CONNECT 10.10.0.1:8006 HTTP/1.1" 10.10.0.1; r "CONNECT example.com:443 HTTP/1.1" example.com; r "GET http://example.com/ HTTP/1.1" example.com; r "CONNECT 169.254.169.254:80 HTTP/1.1" x; echo "all asked"' '^all asked$'); echo "$o"
has "$o" 'Release HTTP/1.1 -- HTTP/1.. 200'; t "the way out for updates works" $?
[ "$(grep -cE -- '-- HTTP/1.. (4|5)[0-9][0-9]' <<<"$o")" = 6 ] && [ ! -s /root/heard ]; t "and refuses all six others: writing, the neighbour, the host and other sites" $?
say "somebody inside it who turns its network upside down"
gate=$(ip netns exec nsprobe-gw ip -o link show eth0 | sed 's/.*link\/ether \([0-9a-f:]*\).*/\1/'); echo "gateway $gate, host $(cat /sys/class/net/nsprobe/address)"; [ -n "$gate" ]; t "the addresses of both cards are known" $?
o=$(in_it "$c" "W=upside CARDS='gateway=$gate host=$(cat /sys/class/net/nsprobe/address)'
$(cat /root/upside)" '^all tried$'); echo "$o"
[ "$(grep -c '^card: ' <<<"$o")" = 6 ] && has "$o" '^all tried$' && ! has "$o" '^reached: '; t "both cards, three ways each, and it still reaches nothing" $?
sleep 2; cat /root/heard; [ ! -s /root/heard ]; t "and nobody heard it" $?
nft list table inet nightshift_probe 2>/dev/null | head -n 60
pkill -9 -f '[n]ightshift rehearse'; wait_for 260 gone; gone; t "the timer takes everything away" $?
same $id; t "the real one did not notice anything" $?
[ ! -s /root/heard ]; t "until the very end nobody heard it" $?
pkill -f '[l]isten2?\.py'; kill "$p"
}

outside-vm() { outside vm; }

before() { base; if [ "$1" = vm ]; then db01; echo "to update: $(older 201)"; else web01; echo "to update: $(older 101)"; fi; }
power_off() { # container or vm: the power goes. The name is of no command that a test uses
  local id=101; [ "$1" = vm ] && id=201
  say "the power goes during the update of a $1"; wait_for 400 inv $id true; halfway $id; echo "copy: $(copy)"; real disks >/root/real.disks; echo "$bad" >/root/cut.bad; sync; echo b >/proc/sysrq-trigger; sleep 60
}
back() {
  local id=101 c; [ "$1" = vm ] && id=201
  bad=$(cat /root/cut.bad); say "the power is back"; c=$(copy); echo "copy: ${c:-already gone}"; [ -n "$c" ] || void=1; grep -hE '^(lock|onboot|tags|net0)' "$F"/*/99*.conf 2>/dev/null
  [ -z "$c" ] || { case $1 in vm) qm status "$c" ;; *) pct status "$c" ;; esac | grep -q stopped; }; t "the copy did not start by itself" $?; void=
  wait_for 200 gone; gone; t "the timer takes everything away" $?
  wait_for 400 inv $id true; [ "$(ans $id 'cat /root/mine')" = mine ] && ans $id 'systemctl is-active nginx && x=$(dpkg --audit) && test -z "$x"'; t "the real one is whole and runs" $?
  [ -s /root/real.disks ]; t "there is something to compare" $?; real disks >/root/real.new; diff /root/real.disks /root/real.new; t "with its own configuration and disks" $?
  backup $id; trial $id 0 '' "and the next time just works"
}
declare -F "$1" >/dev/null || { echo "FAIL  no such part: $1"; exit 2; }          # or nothing at all would be "all good"
"$@"; finish
