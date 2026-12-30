#!/bin/bash
# Starts a real system in a virtual machine and lets the real agent.sh check, update and check again; with 'upgrade' a Debian or Ubuntu goes to its next major version,
# and with 'app' an older app is updated by the real updater of community-scripts.
# Usage: real_vm.sh image.qcow2 [upgrade | app] (an official cloud image of FreeBSD, Debian or Ubuntu). Needs qemu, ssh and genisoimage; meant for a throwaway computer.
set -u
image=$1; what=${2:-update}; here=$(cd "$(dirname "$0")" && pwd); work=$(mktemp -d)
ssh-keygen -q -t ed25519 -N '' -f "$work/key"
printf 'instance-id: test\nlocal-hostname: test\n' >"$work/meta-data"
printf '#cloud-config\ndisable_root: false\nusers:\n  - name: root\n    ssh_authorized_keys:\n      - %s\n' "$(cat "$work/key.pub")" >"$work/user-data"
# root may not sign in over ssh on FreeBSD out of the box
[ "$what" != update ] || cat >>"$work/user-data" <<'X'
runcmd:
  - sed -i '' 's/^#*PermitRootLogin.*/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config
  - service sshd restart
X
genisoimage -quiet -output "$work/seed.iso" -volid cidata -joliet -rock "$work/user-data" "$work/meta-data" || exit 2
kvm=(); [ -w /dev/kvm ] && kvm=(-enable-kvm -cpu host)
qemu-img resize -q "$image" +6G
qemu-system-x86_64 "${kvm[@]}" -m 3072 -smp 2 -drive "file=$image,if=virtio" -cdrom "$work/seed.iso" -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:2222-:22 -display none -serial "file:$work/console" &
pid=$!
trap 'kill $pid 2>/dev/null; rm -rf "$work"' EXIT
vm() { ssh -q -i "$work/key" -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 -o BatchMode=yes root@127.0.0.1 "$@"; }
for i in $(seq 120); do vm true && break; [ "$i" = 120 ] && { tail -n 60 "$work/console"; echo "FAIL  no answer"; exit 1; }; sleep 5; done
A=/var/lib/pve-update/agent.sh
vm "mkdir -p /var/lib/pve-update && cat >$A" <"$here/../agent.sh"
run() { # mode, results that are fine, more for the agent
  vm "sh $A start $1 role=vm maxrem=20 autoremove=1 ${3:-}" || exit 1
  for _ in $(seq 400); do out=$(vm "sh $A poll 0"); case $out in *state=done* | *state=dead*) break ;; esac; sleep 3; done
  printf '%s\n' "$out" | sed -n 's/^log=//p' | base64 -d; printf '%s\n' "$out" | grep -v '^log='
  result=$(printf '%s\n' "$out" | sed -n 's/^result=//p')
  case " $2 " in *" ${result:-none} "*) echo "ok    $1: $result" ;; *) echo "FAIL  $1: ${result:-no result}"; exit 1 ;; esac
}
vm "sh $A probe; sh $A bootid"
restart() {
  old=$(vm "sh $A bootid"); echo "--- restart"; vm "sh $A prereboot; (sleep 2; $1) >/dev/null 2>&1 </dev/null &"
  for _ in $(seq 60); do sleep 5; new=$(vm "sh $A bootid"); [ -n "$new" ] && [ "$new" != "$old" ] && break; done
  [ -n "$new" ] && [ "$new" != "$old" ] || { tail -n 40 "$work/console"; echo "FAIL  not back"; exit 1; }
}
if [ "$what" != update ]; then       # somebody who is signed in is seen, on a real Debian or Ubuntu
  [ "$(vm "sh $A users")" = users=0 ] || { echo "FAIL  somebody signed in: $(vm "sh $A users; who -u")"; exit 1; }
  vm -tt 'sleep 30' >/dev/null 2>&1 </dev/null & sleep 8
  [ "$(vm "sh $A users")" = users=1 ] || { echo "FAIL  not seen who is signed in: $(vm "sh $A users; who -u; cat /run/systemd/sessions/*")"; exit 1; }
  echo "ok    somebody signed in is seen"
fi
if [ "$what" = upgrade ]; then
  was=$(vm '. /etc/os-release; echo "$VERSION_ID"'); case $was in 12) want=13 ;; 22.04) want=24.04 ;; *) echo "FAIL  nothing to go to from $was"; exit 1 ;; esac
  vm 'apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q nginx mariadb-server postgresql cron unattended-upgrades; systemctl --failed --no-legend' | tail -n 4
  echo "--- looking first" && run uplook ok
  echo "--- upgrade" && run upgrade ok | tail -n 60
  restart "systemctl reboot"
  sleep 20
  h=$(vm "sh $A health"); echo "$h"; vm 'getent hosts deb.debian.org; uname -r; systemctl --failed --no-legend; ss -ltn; ip route; cat /etc/apt/sources.list /etc/apt/sources.list.d/*'
  case $h in *svc=[!\ ]* | *bad*) echo "FAIL  health"; exit 1 ;; esac
  [ "$(vm '. /etc/os-release; echo "$VERSION_ID"')" = "$want" ] || { echo "FAIL  not $want"; exit 1; }
  vm 'systemctl is-active nginx mariadb postgresql cron ssh' || { echo "FAIL  a service is down"; exit 1; }
  echo "--- check again" && run check ok
  echo "all good"; exit 0
fi
if [ "$what" = app ]; then
  # Some GitHub runners send api.github.com to themselves (127.0.0.2). In here that address is this machine, so it asks a DNS server of its own
  vm 'mkdir -p /etc/systemd/resolved.conf.d; printf "[Resolve]\nDNS=1.1.1.1 8.8.8.8\nDomains=~.\n" >/etc/systemd/resolved.conf.d/own.conf; systemctl restart systemd-resolved; sleep 2; getent ahostsv4 api.github.com | head -n 1'
  case $(vm 'getent ahostsv4 api.github.com') in 127.* | '') echo "FAIL  no DNS of its own"; exit 1 ;; esac
  # Gotify 2 the way community-scripts leaves it behind: program, service, stamp with the version and the command 'update'
  vm 'set -e; apt-get update -q >/dev/null; DEBIAN_FRONTEND=noninteractive apt-get install -y -q curl unzip jq >/dev/null
    mkdir -p /opt/gotify; cd /opt/gotify; curl -fsSLo g.zip https://github.com/gotify/server/releases/download/v2.6.1/gotify-linux-amd64.zip; unzip -q g.zip; rm g.zip; chmod 755 gotify-linux-amd64
    printf "[Unit]\nDescription=Gotify\nAfter=network.target\n[Service]\nType=simple\nUser=root\nWorkingDirectory=/opt/gotify\nExecStart=/opt/gotify/gotify-linux-amd64\nRestart=always\nRestartSec=3\n[Install]\nWantedBy=multi-user.target\n" >/etc/systemd/system/gotify.service
    systemctl enable -q --now gotify; echo 2.6.1 >/root/.gotify
    printf "bash -c \"\$(curl -fsSL https://github.com/community-scripts/ProxmoxVE/raw/main/ct/gotify.sh)\"\n" >/usr/bin/update; chmod 755 /usr/bin/update; sleep 5; curl -fsS http://127.0.0.1/version' || { echo "FAIL  preparing"; exit 1; }
  echo; echo "--- check" && run check ok extras=apps
  printf '%s\n' "$out" | grep -q '^appr=gotify|' || { echo "FAIL  the new version was not seen"; exit 1; }
  echo "--- app" && run apps "ok failed" "extras=apps only=gotify"
  if [ "$result" = failed ]; then      # only a lost connection may happen here, and then the run tries again as well
    printf '%s\n' "$out" | grep -q '^appnet=1$' || { echo "FAIL  the app was not updated"; exit 1; }
    sleep 30; run apps ok "extras=apps only=gotify cure=net same=1"
  fi
  sleep 5; now=$(vm 'cat /root/.gotify; systemctl is-active gotify; curl -fsS http://127.0.0.1/version'); echo "$now"
  case $now in 2.6.1*) echo "FAIL  still the old version"; exit 1 ;; *active*version*) ;; *) echo "FAIL  the app does not answer"; exit 1 ;; esac
  echo "--- check again" && run check ok extras=apps
  if printf '%s\n' "$out" | grep -q '^appr=gotify|'; then echo "FAIL  still a new version"; exit 1; fi
  echo "all good"; exit 0
fi
vm 'env ASSUME_ALWAYS_YES=yes pkg install -y htop' | tail -n 3
echo "--- check" && run check ok
echo "--- update" && run update "ok uptodate"
if printf '%s\n' "$out" | grep -q '^reboot=1'; then
  restart "shutdown -r now"
  vm "sh $A health; uname -r; freebsd-version -k -u"
fi
echo "--- check again" && run check ok
left=$(printf '%s\n' "$out" | sed -n 's/^inst=//p')
[ "${left:-0}" = 0 ] || { echo "FAIL  $left updates left after updating"; exit 1; }
vm "sh $A software" | sed -n '1,5p'
echo "all good"
