#!/bin/sh
# pve-update agent: runs INSIDE a guest or on a Proxmox host.
# Placed by pve-update and started as a separate task, so an update carries on
# when SSH drops or when the guest agent itself is being updated.
umask 022
R=${PVU_ROOT:-}
PATH=${PVU_PATH:-/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin}
HOME=${HOME:-/root}
LC_ALL=C DEBIAN_FRONTEND=noninteractive DEBIAN_PRIORITY=critical
APT_LISTCHANGES_FRONTEND=none UCF_FORCE_CONFFOLD=1
NEEDRESTART_SUSPEND=1 NEEDRESTART_MODE=l
export PATH HOME LC_ALL DEBIAN_FRONTEND DEBIAN_PRIORITY APT_LISTCHANGES_FRONTEND \
  UCF_FORCE_CONFFOLD NEEDRESTART_SUSPEND NEEDRESTART_MODE
unset LANGUAGE

D=$R/var/lib/pve-update
W=$D/work
ALPINE="" PM="" VIA="" FIXED=""
APTO="-y -q -o DPkg::Lock::Timeout=300 -o Acquire::Retries=3 -o Dpkg::Use-Pty=0 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
LISTO=""
LOCKWAIT=${PVU_LOCKWAIT:-10}
LOCKMAX=${PVU_LOCKMAX:-1800}
SETTLE=${PVU_SETTLE:-5}

# Packages that must never disappear unnoticed.
PROTECT='^(proxmox-ve|pve-manager|pve-cluster|qemu-server|pve-container|proxmox-backup-server|proxmox-mailgateway(-container)?|openssh-server|systemd|systemd-sysv|init|udev|ifupdown2?|network-manager|netplan\.io|isc-dhcp-client|dhcpcd-base|sudo|qemu-guest-agent|cloud-init|lvm2|mdadm|cryptsetup(-initramfs)?|zfsutils-linux|linux-image-(amd64|arm64|generic|virtual)|grub-(pc|efi-amd64)|(default-mysql|mysql|mysql-community|mariadb|percona-server)-server.*|mongodb-org(-server)?|postgresql(-[0-9]+)?|docker-ce|docker\.io|containerd\.io|nginx|apache2|php[0-9.]*-fpm|samba|nfs-kernel-server|bind9|redis-server)$'

# What must not go even when chosen on purpose: access, system, kernel, Proxmox, databases and Docker itself.
STAY='^(proxmox-.*|pve-.*|qemu-server|openssh(-(server|client|sftp-server).*)?|dropbear|systemd.*|init|udev|openrc|busybox|musl|libc6|dpkg|apt|apk-tools|alpine-.*|bash|dash|coreutils|util-linux|kmod|lvm2|mdadm|cryptsetup.*|zfsutils-linux|ifupdown.*|network-manager|networkmanager|netplan.*|isc-dhcp-client|dhcpcd.*|iproute2|sudo|doas|qemu-guest-agent|cloud-init|linux-(image|lts|virt|base|modules|generic).*|grub.*|syslinux|initramfs-tools.*|(default-mysql|mysql|mysql-community|mariadb|percona-server)(-server.*)?|postgresql([0-9-].*)?|mongodb.*|redis(-server)?|valkey.*|docker(-ce|-engine|[.]io)?|containerd([.]io)?)$'

have() { command -v "$1" >/dev/null 2>&1; }
# FreeBSD only has base64 since version 14
b64e() { if have base64; then base64 | tr -d '\n'; else openssl base64 -A; fi; }
b64d() { if have base64; then base64 -d; else openssl base64 -d -A; fi; }

# ---------- status ----------
set_s() {
  sk=$1; shift
  { grep -v "^$sk=" "$W/status" 2>/dev/null; printf '%s=%s\n' "$sk" "$*"; } >"$W/status.new" 2>/dev/null
  # Disk full: better an old status than an empty one
  tail -n 1 "$W/status.new" 2>/dev/null | grep -q "^$sk=" && mv -f "$W/status.new" "$W/status"
  return 0
}
log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
warn() {
  printf '%s\n' "$*" | cut -c1-300 >>"$W/warn"
  log "LET OP: $*"
}
phase() { rm -f "$W/prog"; set_s phase "$1"; log "=== $1"; }
changed() { set_s changed 1; }
finish() {
  up_undo
  after_cmd "$1"
  pk_done
  hold_off
  # shellcheck disable=SC2086
  [ -n "$secauto" ] && apt-mark auto $secauto >/dev/null 2>&1
  set_s result "$1"; shift
  set_s msg "$*"
  log "klaar: $*"
  [ -n "$LISTO" ] && rm -rf "$D/lists" "$D/cache"
  set_s state done
  FINISHED=1
  exit 0
}
OOMTEXT="te weinig geheugen, daardoor afgebroken: geef de machine wat meer en probeer het opnieuw"
oom_count() { # how often a program was stopped here because memory ran out
  if [ -r "$R/sys/fs/cgroup/memory.events" ]; then set -- "$R/sys/fs/cgroup/memory.events"
  elif [ "$ROLE" = lxc ]; then return 0     # otherwise it is the counter of the host
  else set -- "$R/proc/vmstat"; fi
  awk '$1=="oom_kill"{n=$2} END{print n+0}' "$1" 2>/dev/null
}
# ---------- what changes: package|old version|new version|security ----------
pk_vers() { # name version
  if is_alpine; then apk info -v 2>/dev/null | sed -nE 's/^(.+)-([0-9][^-]*(-r[0-9]+)?)$/\1 \2/p'
  elif is_rp; then rp_vers
  else dpkg-query -W -f='${db:Status-Abbrev}|${Package} ${Version}\n' 2>/dev/null | sed -n 's/^.i[^|]*|//p'; fi | sort -u
}
pk_ready() { # from the latest simulation, without what is held -> $W/pkr
  touch "$W/sec" "$W/hold"
  awk -v ONLY="$SEC" 'FILENAME==ARGV[1]{s[$1]=1;next} FILENAME==ARGV[2]{h[$1]=1;next}
    /^Inst /{n=$2; sub(/:.*/,"",n); if (n in h) next
      o=""; v=""; x=($2 in s)?1:0
      if ($4=="->") {o=substr($3,2); v=$5; sub(/[)].*/,"",v)}
      else { if ($3 ~ /^\[/) {o=$3; gsub(/[][]/,"",o)}
        if (match($0,/[(][^ )]+/)) v=substr($0,RSTART+1,RLENGTH-1) }
      if ((ONLY!="1" || x) && !d[n]++) print n "|" o "|" v "|" x}' "$W/sec" "$W/hold" "$W/sim" >"$W/pkr"
  is_alpine || is_rp || pk_src
}
# The source package of what is ready: lists of flaws go by that name. Only for updates that come from Debian or Ubuntu itself, not from
# Proxmox or anyone else, and only when both packages count their versions the same way. A kernel counts where it really runs: in a VM.
pk_src() { # -> $W/pks: name|source
  # shellcheck disable=SC2016
  dpkg-query -W -f='${db:Status-Abbrev}|${Package}|${Version}|${source:Package}|${source:Version}\n' 2>/dev/null | awk -F'|' -v ROLE="$ROLE" '
    FILENAME==ARGV[1]{if ($0 ~ /^Inst [^(]*[(][^ ]+ (.*, )?(Debian|Debian-Security|Ubuntu|UbuntuESM|UbuntuESMApps):[0-9]/) {split($0,p," "); sub(/:.*/,"",p[2]); own[p[2]]=1}; next}
    substr($1,2,1)!="i" || !($2 in own) {next}
    $4 ~ /^linux(-signed-.*)?$/ {if (ROLE!="host" && ROLE!="lxc" && $2 ~ /^linux-image-/) print $2 "|linux"; next}
    {sub(/[+]b[0-9]+$/,"",$3); sub(/[+]b[0-9]+$/,"",$5); if ($4!="" && $3==$5) print $2 "|" $4}' "$W/sim" - | sort -u >"$W/pks"
}
pk_done() { # compares with the versions from before the update -> $W/pkd
  [ -s "$W/pk0" ] || return 0
  pk_vers >"$W/pk1"
  [ -s "$W/pk1" ] || return 0
  touch "$W/secd"
  awk 'FILENAME==ARGV[1]{n=$1; sub(/:.*/,"",n); s[n]=1;next} FILENAME==ARGV[2]{a[$1]=$2;next}
    {b[$1]=1; if (!($1 in a)) print $1 "||" $2 "|" (($1 in s)?1:0); else if (a[$1]!=$2) print $1 "|" a[$1] "|" $2 "|" (($1 in s)?1:0)}
    END{for (n in a) if (!(n in b)) print n "|" a[n] "||0"}' "$W/secd" "$W/pk0" "$W/pk1" | sort >"$W/pkd"
  # failed halfway: what is already on it is no longer ready
  [ -s "$W/pkr" ] && awk -F'|' 'FILENAME==ARGV[1]{split($0,p," "); v[p[1]]=p[2];next} v[$1]!=$3' "$W/pk1" "$W/pkr" >"$W/pkr.new" && mv -f "$W/pkr.new" "$W/pkr"
  return 0
}
oom_hit() { [ -s "$W/oom" ] && [ "$(oom_count)" -gt "$(cat "$W/oom")" ]; }
on_exit() {
  [ -n "$FINISHED" ] && return
  up_undo
  after_cmd failed
  pk_done
  hold_off
  m="agent onverwacht gestopt"; oom_hit && m=$OOMTEXT
  set_s result failed; set_s msg "$m"; set_s state done
}

alive() {
  p=$(cat "$W/pid" 2>/dev/null)
  [ -n "$p" ] && kill -0 "$p" 2>/dev/null || return 1
  [ -r "/proc/$p/cmdline" ] || { ps -p "$p" -o command= 2>/dev/null | grep -q 'agent\.sh'; return; }
  tr '\0' ' ' <"/proc/$p/cmdline" | grep -q 'agent\.sh'
}

# Is this switch off? Then only report. A 'repair' chosen on purpose always does everything.
uit() { case ",$OFF," in *",$1,"*) return 0 ;; esac; return 1; }
samen() { printf '%s\n' "$1" | awk '{for(i=1;i<=NF;i++) printf "%s%s",$i,(i<NF-1?", ":i==NF-1?" en ":"")}'; }

# ---------- own command before and after an update ----------
own_cmd() { # code in base64
  if ! printf '%s' "$1" | b64d >"$W/eigen.sh" 2>/dev/null; then     # usually a full disk: then it was not carried out
    log "de eigen opdracht kon niet worden klaargezet"
    return 1
  fi
  [ -s "$W/eigen.sh" ] || return 0
  ([ -z "$VIA" ] || no_proxy_       # that way out is for the updates alone
  if have timeout; then limit 900 sh "$W/eigen.sh"; else sh "$W/eigen.sh"; fi)
}
before_cmd() { # once, just before the first real change
  [ -z "$BEGUN" ] && [ -n "$PRE$POST" ] || return 0
  BEGUN=1
  [ -z "$POST" ] || (umask 077; printf '%s' "$POST" >"$D/post.due")
  POSTDUE=1       # what was stopped beforehand has to be started again no matter what
  [ -n "$PRE" ] || return 0
  phase "eigen opdracht vooraf"
  own_cmd "$PRE"; rc=$?
  [ $rc -eq 0 ] || finish failed "de eigen opdracht vooraf gaf foutcode $rc, niets bijgewerkt"
}
after_cmd() { # result so far
  [ -n "$POSTDUE" ] || return 0
  POSTDUE=""
  [ -n "$POST" ] || return 0
  rm -f "$D/post.due"
  phase "eigen opdracht achteraf"
  own_cmd "$POST"; rc=$?
  [ $rc -eq 0 ] && return 0
  warn "de eigen opdracht achteraf gaf foutcode $rc"
  [ "$1" = failed ] || set_s health bad
}

# ---------- apt helpers ----------
# Runs a command, waits for busy locks. Output: log + $W/out
locked_run() {
  tries=0; lock0=$(date +%s)
  while :; do
    pos=$(wc -c <"$W/log")
    : >"$W/prog"
    "$@" 3>"$W/prog"; rc=$?
    tail -c +$((pos + 1)) "$W/log" >"$W/out"
    if [ $rc -ne 0 ] &&
      grep -qE 'Could not get lock|Unable to lock|Unable to acquire|locked by another process|unable to lock database|Cannot get (a|an) (read|exclusive|advisory) lock' "$W/out"; then
      tries=$((tries + 1))
      [ $(($(date +%s) - lock0)) -lt "$LOCKMAX" ] ||
        finish failed "pakketbeheer is al $((LOCKMAX / 60)) minuten bezet door een ander proces, niets veranderd door Nightshift"
      log "pakketbeheer is bezet door een ander proces, wachten"
      sleep "$LOCKWAIT"
      continue
    fi
    return $rc
  done
}
# shellcheck disable=SC2086
apt_run() { locked_run apt-get $APTO $LISTO "$@"; }
# shellcheck disable=SC2086
sim() {
  apt-get $LISTO -s -o Debug::NoLocking=1 "$@" >"$W/sim" 2>&1; rc=$?
  INST=$(grep -c '^Inst ' "$W/sim")
  REMV=$(grep -cE '^(Remv|Purg) ' "$W/sim")     # Purg: when apt is configured that way
  return $rc
}
# guard MAX: 0 = the simulation removes nothing important and not too much
guard() {
  awk '/^(Remv|Purg) /{print $2}' "$W/sim" >"$W/remv"
  BAD=$(grep -E "$PROTECT" "$W/remv" | tr '\n' ' ')
  n=$(grep -cvE '^(linux|proxmox-kernel|pve-kernel|proxmox-headers|pve-headers)-' "$W/remv")
  [ -z "$BAD" ] && [ "$n" -le "$1" ]
}
broken_pkgs() {
  dpkg-query -W -f='${db:Status-Abbrev}|${binary:Package}\n' 2>/dev/null |
    awk -F'|' 'substr($1,2,1) ~ /[UFHWt]/ || substr($1,3,1)=="R" {print $2}'
}
apt_check_ok() { apt-get -o Debug::NoLocking=1 check >/dev/null 2>&1; }
# A file of the old dselect, 56 MB in the Debian template of Proxmox: dpkg loads all of it with every
# removal, and that does not fit in the memory of a small container
dpkg_light() {
  uit pkgs && return 0
  n=$(wc -c 2>/dev/null <"$R/var/lib/dpkg/available") && [ "$n" -gt 20000000 ] || return 0
  dpkg --clear-avail >/dev/null 2>&1 && log "oude pakketlijst van dselect geleegd ($((n / 1000000)) MB), die kostte veel geheugen"
}
healthy_dpkg() { dpkg-query -W >/dev/null 2>&1 && [ -z "$(broken_pkgs)" ] && apt_check_ok; }

# ---------- held software ----------
# apt only knows a permanent hold. Here it applies only for as long as the update runs.
held_now() { apt-mark showhold 2>/dev/null | sed 's/:.*//'; }       # wine32:i386 is called wine32 in our lists
hold_off() {
  [ -s "$D/hold.mine" ] || return 0
  # shellcheck disable=SC2046
  apt-mark unhold $(cat "$D/hold.mine") >/dev/null 2>&1
  for t in 1 2 3; do      # busy, or a package is gone meanwhile and then apt-mark does nothing: then one by one
    held_now | grep -xFf "$D/hold.mine" >"$W/hold.left" || { rm -f "$D/hold.mine"; return 0; }
    [ "$t" = 1 ] || sleep "$LOCKWAIT"
    while IFS= read -r u; do apt-mark unhold "$u" >/dev/null 2>&1; done <"$W/hold.left"
  done
  held_now | grep -qxFf "$D/hold.mine" || { rm -f "$D/hold.mine"; return 0; }
  log "nog vastgezet, gaat er de volgende keer af: $(tr '\n' ' ' <"$W/hold.left")"      # the list stays there for that
}
hold_list() { # -> $W/hold: what is held and is installed here too
  : >"$W/hold"
  [ -n "$HOLD" ] && printf '%s\n' "$HOLD" | tr , '\n' | sed 's/:.*//' >"$W/hold"      # apt names the hold of nginx:amd64 plain nginx
  # UniFi has its turn among the apps, behind a safety net
  [ "$MODE" = check ] || [ "$MODE" = update ] && has_extra apps && have dpkg-query && dpkg-query -W -f='${db:Status-Abbrev}|\n' unifi 2>/dev/null | grep -q '^.i' && echo unifi >>"$W/hold"
  return 0
}
hold_on() {
  [ -s "$W/hold" ] || return 0
  held_now >"$W/hold.al"
  grep -vxFf "$W/hold.al" "$W/hold" >"$W/hold.new"
  [ -s "$W/hold.new" ] || return 0
  cat "$W/hold.new" >>"$D/hold.mine"      # what an earlier run could not release stays in it
  # shellcheck disable=SC2046
  locked_run apt-mark hold $(cat "$W/hold.new")
  held_now >"$W/hold.al"
  n=$(grep -vxFf "$W/hold.al" "$W/hold.new" | tr '\n' ' ')
  [ -z "$n" ] || finish failed "kon niet vastzetten: $n, daarom is er niets bijgewerkt"
}
held_note() { # from the latest simulation: what an update is ready for
  [ -s "$W/hold" ] || return 0
  h=$(awk 'FILENAME==ARGV[1]{h[$1]=1;next} /^Inst /{n=$2; sub(/:.*/,"",n); if (n in h) print n}' "$W/hold" "$W/sim" | sort -u | { if has_extra apps; then grep -vx unifi; else cat; fi; } | tr '\n' ' ')
  [ -n "$h" ] && warn "vastgezet, dus niet bijgewerkt: $h"
  return 0
}
pulls_held() { # does the simulation also change something that is held?
  [ -s "$W/hold" ] && [ "$(inst_free | grep -c .)" != "$(grep -c '^Inst ' "$W/sim")" ]
}
inst_free() { # Inst lines without what is held
  awk 'FILENAME==ARGV[1]{h[$1]=1;next} /^Inst /{n=$2; sub(/:.*/,"",n); if (!(n in h)) print}' "$W/hold" "$W/sim"
}

# ---------- security only ----------
# A version newer than the installed one that comes from a security repo. Do not only look at the newest
# version: on Ubuntu that may come from -updates while there is a security update below it.
sec_list() { # -> $W/sec, from the latest simulation
  : >"$W/sec"
  inst_free | awk '{print $2}' | sort -u >"$W/inst"
  [ -s "$W/inst" ] || return 0
  # shellcheck disable=SC2046,SC2086
  apt-cache $LISTO policy $(cat "$W/inst") 2>/dev/null | awk '
    /^[^ ].*:$/ {p=substr($0,1,length($0)-1); newer=0; next}
    /^ +Version table:/ {newer=1; next}
    /^ \*\*\* / {newer=0}
    newer && /(-security\/|\/debian-security )/ {print p; newer=0}' | sort -u >"$W/sec"
}

free_mb() { df -Pk "$1" 2>/dev/null | awk 'NR==2{print int($4/1024)}'; }

# ---------- Proxmox repos ----------
# repo_list HOST -> path|suite|components|key|format|file (active lines only)
repo_list() {
  for f in "$R/etc/apt/sources.list" "$R"/etc/apt/sources.list.d/*.list; do
    [ -f "$f" ] || continue
    awk -v F="$f" -v H="$1" '
      /^[ \t]*deb[ \t]/ && index($0, "//" H "/debian/") {
        l=$0; sub(/^[ \t]+/,"",l); sub(/#.*/,"",l); s=""
        if (match(l, /\[[^]]*\]/)) {
          o=substr(l,RSTART+1,RLENGTH-2); l=substr(l,1,RSTART-1) substr(l,RSTART+RLENGTH)
          n=split(o,x,/[ \t]+/)
          for(i=1;i<=n;i++) if (x[i] ~ /^signed-by=/) s=substr(x[i],11)
        }
        n=split(l,a,/[ \t]+/); p=a[2]; sub(/.*\/debian\//,"",p); sub(/\/+$/,"",p)
        c=""; for(i=4;i<=n;i++) if (a[i]!="") c=c a[i] " "
        print p "|" a[3] "|" c "|" s "|list|" F
      }' "$f"
  done
  for f in "$R"/etc/apt/sources.list.d/*.sources; do
    [ -f "$f" ] || continue
    awk -v F="$f" -v H="$1" '
      BEGIN{RS="";FS="\n"}
      { u=s=c=k=""; en=1
        for(i=1;i<=NF;i++){
          l=$i; if (l ~ /^#/) continue
          j=index(l,":"); if (!j) continue
          key=tolower(substr(l,1,j-1)); v=substr(l,j+1); gsub(/^[ \t]+|[ \t\r]+$/,"",v)
          if (key=="uris") u=v; else if (key=="suites") s=v
          else if (key=="components") c=v
          else if (key=="signed-by" && v ~ /^\//) k=v
          else if (key=="enabled" && tolower(v) ~ /^(no|false|0|off|disable|without)$/) en=0
        }
        if (en) { n=split(u,a,/[ \t]+/)
          for(i=1;i<=n;i++) if (index(a[i],"//" H "/debian/")) {
            p=a[i]; sub(/.*\/debian\//,"",p); sub(/\/+$/,"",p)
            print p "|" s "|" c " |" k "|sources|" F } }
      }' "$f"
  done
}
sub_status() {
  case $1 in
    pve) have pvesubscription && pvesubscription get 2>/dev/null | sed -n 's/^status:[ \t]*//p' ;;
    pmg) have pmgsubscription && pmgsubscription get 2>/dev/null | sed -n 's/^status:[ \t]*//p' ;;
    pbs) have proxmox-backup-manager &&
      proxmox-backup-manager subscription get --output-format json 2>/dev/null |
      tr -d ' "' | tr ',{}' '\n\n\n' | sed -n 's/^status://p' ;;
  esac | tr '[:upper:]' '[:lower:]' | head -n 1
}
disable_repo() { # file format path
  mkdir -p "$BK"; chmod 700 "$D/repo-backup"
  [ -e "$BK/$(basename "$1")" ] || cp -p "$1" "$BK/"
  if [ "$2" = list ]; then
    awk -v P="$3" '
      /^[ \t]*deb[ \t]/ && $0 ~ ("//enterprise[.]proxmox[.]com/debian/" P "/*[ \t]") {
        print "# uitgezet door pve-update (geen abonnement): " $0; next }
      { print }' "$1" >"$W/repo.new"
  else
    awk -v P="$3" '
      BEGIN{RS="";FS="\n"}
      { hit=0; multi=0
        for(i=1;i<=NF;i++) if (tolower($i) ~ /^uris:/) {
          v=$i; sub(/^[^:]*:[ \t]*/,"",v); gsub(/[ \t\r]+$/,"",v)
          if (split(v,a,/[ \t]+/) > 1) multi=1
          if (v ~ ("//enterprise[.]proxmox[.]com/debian/" P "/*$")) hit=1 }
        if (NR>1) print ""
        for(i=1;i<=NF;i++) if (!(hit && !multi && tolower($i) ~ /^enabled:/)) print $i
        if (hit && !multi) print "Enabled: no"
      }' "$1" >"$W/repo.new"
  fi
  [ -s "$W/repo.new" ] && cat "$W/repo.new" >"$1"
}
add_nosub() { # path suite key format
  case $1 in ceph-*) comp=no-subscription ;; *) comp=$1-no-subscription ;; esac
  repo_list download.proxmox.com | awk -F'|' -v P="$1" -v S="$2" -v C="$comp" '
    $1==P && $2==S && index(" " $3, " " C " ") {f=1} END{exit !f}' && return 0
  if [ "${1#ceph-}" != "$1" ] &&
    ! dpkg-query -W -f='${db:Status-Abbrev}\n' ceph-base 2>/dev/null | grep -q '^ii'; then
    log "Ceph is hier niet geinstalleerd: geen vervangende Ceph-repo nodig"
    return 0
  fi
  key=$3
  if [ -z "$key" ] && [ "$4" = sources ] && [ -f "$R/usr/share/keyrings/proxmox-archive-keyring.gpg" ]; then
    key=/usr/share/keyrings/proxmox-archive-keyring.gpg
  fi
  new=$R/etc/apt/sources.list.d/pve-update-$1.$4
  if [ "$4" = sources ]; then
    { printf '# toegevoegd door pve-update: geen abonnement gevonden\n'
      printf 'Types: deb\nURIs: http://download.proxmox.com/debian/%s\nSuites: %s\nComponents: %s\n' "$1" "$2" "$comp"
      [ -n "$key" ] && printf 'Signed-By: %s\n' "$key"; } >"$new"
  else
    { printf '# toegevoegd door pve-update: geen abonnement gevonden\n'
      printf 'deb %shttp://download.proxmox.com/debian/%s %s %s\n' "${key:+[signed-by=$key] }" "$1" "$2" "$comp"; } >"$new"
  fi
  chmod 644 "$new"
  log "toegevoegd: $new"
}
fix_enterprise() {
  repo_list enterprise.proxmox.com >"$W/ent"
  [ -s "$W/ent" ] || return 0
  while IFS='|' read -r path suite _ key fmt file; do
    case $path in pve | ceph-*) prod=pve ;; pbs) prod=pbs ;; pmg) prod=pmg ;; *) continue ;; esac
    st=$(sub_status $prod)
    case $st in
      active | new) log "abonnement voor $prod is '$st': enterprise-repo blijft staan"; continue ;;
      notfound | expired) ;;
      *) warn "enterprise-repo '$path': abonnement-status is '${st:-onbekend}', daarom niet aangepast"; continue ;;
    esac
    if uit ent; then
      ENTP=1
      warn "enterprise-repo '$path' zonder geldig abonnement, vanzelf omzetten staat uit"
      continue
    fi
    if [ "$MODE" = check ]; then
      ENTP=1; set_s ent 1
      warn "enterprise-repo '$path' zonder geldig abonnement: 'run' of 'repair' zet deze om naar no-subscription"
      continue
    fi
    changed
    add_nosub "$path" "$suite" "$key" "$fmt"      # first the new one: broken off in between, nobody would ever add it
    disable_repo "$file" "$fmt" "$path"
    if repo_list enterprise.proxmox.com | awk -F'|' -v P="$path" -v F="$file" '$1==P && $6==F {f=1} END{exit !f}'; then
      warn "enterprise-repo '$path' in $file kon niet automatisch worden uitgezet"
      continue
    fi
    warn "enterprise-repo '$path' omgezet naar no-subscription (origineel in $BK)"
  done <"$W/ent"
}

# ---------- third-party repos ----------
# repo_files PATTERN -> files with an active line for that repo
repo_files() {
  for f in "$R/etc/apt/sources.list" "$R"/etc/apt/sources.list.d/*.list; do
    [ -f "$f" ] && awk -v P="$1" '/^[ \t]*deb(-src)?[ \t]/ && $0 ~ P {f=1} END{exit !f}' "$f" && echo "$f"
  done
  for f in "$R"/etc/apt/sources.list.d/*.sources; do
    [ -f "$f" ] && awk -v P="$1" 'BEGIN{RS="";FS="\n"}
      { u=""; en=1
        for(i=1;i<=NF;i++) { l=tolower($i)
          if (l ~ /^uris:/) u=$i
          if (l ~ /^enabled:[ \t]*(no|false|0|off|disable|without)[ \t\r]*$/) en=0 }
        if (en && u!="" && u ~ P) f=1 } END{exit !f}' "$f" && echo "$f"
  done
}
# repo_keys PATTERN -> key files used by the active lines
repo_keys() {
  for f in $(repo_files "$1"); do
    case $f in
      *.sources) awk -v P="$1" 'BEGIN{RS="";FS="\n"}
        { u=k=""
          for(i=1;i<=NF;i++) { l=tolower($i)
            if (l ~ /^uris:/) u=$i
            if (l ~ /^signed-by:[ \t]*\//) { k=$i; sub(/^[^:]*:[ \t]*/,"",k); sub(/[ \t\r]+$/,"",k) } }
          if (k!="" && u ~ P) print k }' "$f" ;;
      *) awk -v P="$1" '/^[ \t]*deb/ && $0 ~ P && match($0, /signed-by=[^] \t]+/) {print substr($0,RSTART+10,RLENGTH-10)}' "$f" ;;
    esac
  done | sort -u
}
keep_copy() {
  mkdir -p "$BK"; chmod 700 "$D/repo-backup"
  [ -e "$BK/$(basename "$1")" ] || cp -p "$1" "$BK/"
}
repo_off() { # PATTERN
  for f in $(repo_files "$1"); do
    keep_copy "$f"
    case $f in
      *.sources) awk -v P="$1" 'BEGIN{RS="";FS="\n"}
        { hit=0
          for(i=1;i<=NF;i++) if (tolower($i) ~ /^uris:/) {
            v=$i; sub(/^[^:]*:[ \t]*/,"",v); sub(/[ \t\r]+$/,"",v)
            n=split(v,a,/[ \t]+/); hit=1
            for(j=1;j<=n;j++) if (a[j] !~ P) hit=0 }
          if (NR>1) print ""
          for(i=1;i<=NF;i++) if (!(hit && tolower($i) ~ /^enabled:/)) print $i
          if (hit) print "Enabled: no" }' "$f" >"$W/repo.new" ;;
      *) awk -v P="$1" '/^[ \t]*deb(-src)?[ \t]/ && $0 ~ P {print "# uitgezet door pve-update: " $0; next} {print}' "$f" >"$W/repo.new" ;;
    esac
    [ -s "$W/repo.new" ] && cat "$W/repo.new" >"$f"
  done
}
# files that still hold that repo, but where nothing is active any more
repo_left() {
  repo_files '' >"$W/active"
  for f in "$R"/etc/apt/sources.list.d/*.list "$R"/etc/apt/sources.list.d/*.sources; do
    [ -f "$f" ] && grep -qE "$1" "$f" && ! grep -qxF "$f" "$W/active" && echo "$f"
  done
}
# Repositories that are really gone. Not found once does not count: only when it stays that way for a day (the server says it
# does not exist) or a week (the name no longer exists), while other repositories do work.
base_repo() { # the distribution itself: without that repo a machine would silently stop getting updates
  case ${1%/} in
    *//ppa.launchpad*.net/*) return 1 ;;
    *//*debian.org/* | *//*ubuntu.com/* | *//*proxmox.com/* | *//*raspbian.org/* | *//*raspberrypi.* | *//*kali.org/* | *//*linuxmint.com/* | *//*devuan.org/*) return 0 ;;
    */debian | */ubuntu | */debian-security | */ubuntu-ports | */raspbian | */kali | */devuan) return 0 ;;
  esac
  return 1
}
repo_gone() { # url suite kind: look once more ourselves, through apt so proxy and sign-in are right
  h=$R/usr/lib/apt/apt-helper
  [ -x "$h" ] || return 1
  case $2 in */) u=${1%/}/$2 ;; *) u=${1%/}/dists/$2/ ;; esac
  for n in InRelease Release; do
    rm -f "$W/gone.get"
    LC_ALL=C "$h" -o Acquire::Retries=0 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 download-file "$u$n" "$W/gone.get" >"$W/gone.out" 2>&1 && return 1
    if [ "$3" = dns ]; then grep -q 'Could not resolve' "$W/gone.out" || return 1
    else grep -qE '(^|[[:space:]])4(04|10)[[:space:]]' "$W/gone.out" || return 1; fi
  done
}
dead_off() { # reads gone.sure (url suite), writes what can be disabled to gone.off; with 'doe' it is really disabled
  : >"$W/gone.off"
  for f in "$R/etc/apt/sources.list" "$R"/etc/apt/sources.list.d/*.list "$R"/etc/apt/sources.list.d/*.sources; do
    [ -f "$f" ] || continue
    : >"$W/gone.hit"
    case $f in
      *.sources) awk -v G="$W/gone.sure" -v H="$W/gone.hit" 'function kaal(x){sub(/\/+$/,"",x);return x}
        BEGIN{while((getline l <G)>0){split(l,p," ");dood[kaal(p[1]) " " p[2]]=1}; RS="";FS="\n"}
        { u="";s="";en=1;vaag=0;vorig=""
          for(i=1;i<=NF;i++) { l=tolower($i); v=$i; sub(/^[^:]*:[ \t]*/,"",v); sub(/[ \t\r]+$/,"",v)
            if ($i ~ /^[ \t]/) { if (vorig ~ /^(uris|suites):/) vaag=1; continue }
            if ($i ~ /^#/) continue
            vorig=l
            if (l ~ /^uris:/) u=v; if (l ~ /^suites:/) s=v
            if (l ~ /^enabled:[ \t]*(no|false|0|off|disable|without)[ \t\r]*$/) en=0 }
          n=split(u,a,/[ \t]+/); m=split(s,b,/[ \t]+/); uit=(en && !vaag && n && m)
          for(i=1;i<=n;i++) for(j=1;j<=m;j++) if (!((kaal(a[i]) " " b[j]) in dood)) uit=0
          if (NR>1) print ""
          for(i=1;i<=NF;i++) if (!(uit && tolower($i) ~ /^enabled:/)) print $i
          if (uit) { print "Enabled: no"; for(i=1;i<=n;i++) for(j=1;j<=m;j++) print kaal(a[i]) " " b[j] >H } }' "$f" >"$W/repo.new" ;;
      *) awk -v G="$W/gone.sure" -v H="$W/gone.hit" 'function kaal(x){sub(/\/+$/,"",x);return x}
        BEGIN{while((getline l <G)>0){split(l,p," ");dood[kaal(p[1]) " " p[2]]=1}}
        /^[ \t]*deb(-src)?[ \t]/ { l=$0; sub(/^[ \t]*deb(-src)?[ \t]+/,"",l); sub(/^\[[^]]*\][ \t]*/,"",l); split(l,p,/[ \t]+/)
          if ((kaal(p[1]) " " p[2]) in dood) { print kaal(p[1]) " " p[2] >H; print "# uitgezet door nightshift: " $0; next } }
        {print}' "$f" >"$W/repo.new" ;;
    esac
    [ -s "$W/gone.hit" ] && [ -s "$W/repo.new" ] || continue
    if [ "$1" = doe ]; then keep_copy "$f"; cat "$W/repo.new" >"$f"; fi
    cat "$W/gone.hit" >>"$W/gone.off"
  done
  sort -u -o "$W/gone.off" "$W/gone.off"
  [ -s "$W/gone.off" ]
}
dead_repos() { # after fetching the lists; what was handled here is in gone.off
  : >"$W/gone.off"
  grep -qE '^(Hit|Get):' "$W/out" || return 0
  { sed -n -e "s/^[A-Za-z]*: The repository '\(https\{0,1\}:[^ ']*\) \([^ ']*\) Release' does not have a Release file.*/\1 \2 http/p" \
      -e "s/^[A-Za-z]*: The repository '\(https\{0,1\}:[^ ']*\) \([^ ']*\) Release' no longer has a Release file.*/\1 \2 http/p" \
      -e "s#^[A-Za-z]*: Failed to fetch \(https\{0,1\}:[^ ]*\)/dists/\([^ ]*\)/InRelease  *Could not resolve .*#\1 \2 dns#p" "$W/out"; } | sort -u >"$W/gone.now"
  now=$(date +%s)
  : >"$W/gone.since"; : >"$W/gone.sure"
  while read -r url suite kind; do
    base_repo "$url" && continue
    since=$(awk -v u="$url" -v s="$suite" -v k="$kind" '$1==u && $2==s && $3==k {print $4}' "$D/dode-repos" 2>/dev/null)
    case $since in '' | *[!0-9]*) since=$now ;; esac
    [ "$since" -le "$now" ] || since=$now
    echo "$url $suite $kind $since" >>"$W/gone.since"
    wait=72000; [ "$kind" = dns ] && wait=561600
    [ $((now - since)) -ge $wait ] && repo_gone "$url" "$suite" "$kind" </dev/null && echo "$url $suite" >>"$W/gone.sure"
  done <"$W/gone.now"
  cat "$W/gone.since" >"$D/dode-repos"
  [ -s "$W/gone.sure" ] && dead_off kijk || { : >"$W/gone.off"; return 0; }
  if ! uit dead && [ "$MODE" != check ]; then changed; dead_off doe; fi
  while read -r url suite; do
    if uit dead; then warn "repository $url ($suite) bestaat niet meer, vanzelf uitzetten staat uit"
    elif [ "$MODE" = check ]; then set_s ent 1; warn "repository $url ($suite) bestaat niet meer: 'run' zet hem uit"
    else warn "repository $url ($suite) uitgezet, die bestaat niet meer"; fi
  done <"$W/gone.off"
}
is_dead() { # line of apt: already handled?
  while read -r url suite; do
    case $1 in *"$url $suite "* | *"$url/ $suite "* | *"$url/dists/$suite/"*) return 0 ;; esac
  done <"$W/gone.off"
  return 1
}

# Fetch keys of known suppliers again, from their own address
KEYERR='NO_PUBKEY|EXPKEYSIG|KEYEXPIRED|REVKEYSIG|sqv returned an error|is not bound|No binding signature'
key_vendors() {
  echo '//deb[.]nodesource[.]com deb.nodesource.com https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key'
  echo '//download[.]docker[.]com download.docker.com https://download.docker.com/linux/debian/gpg'
  echo '//packages[.]wazuh[.]com packages.wazuh.com https://packages.wazuh.com/key/GPG-KEY-WAZUH'
  echo '//packages[.]broadcom[.]com/artifactory/saltproject packages.broadcom.com https://packages.broadcom.com/artifactory/api/security/keypair/SaltProjectKey/public'
}
fetch() { # url file
  if have curl; then curl -fsSL --max-time 60 -o "$2" "$1"
  elif have wget; then wget -q -T 60 -O "$2" "$1"
  else /usr/lib/apt/apt-helper download-file "$1" "$2"; fi
}
dearmor() {
  if grep -q '^-----BEGIN PGP PUBLIC KEY BLOCK' "$1"; then
    tr -d '\r' <"$1" | awk '/^-----BEGIN/{b=1;next} /^-----END/{exit}
      b==1 {if ($0 ~ /^[ \t]*$/) b=2; next} b==2 && !/^=/ {print}' | base64 -d
  else
    case $(od -An -tx1 -N1 "$1" | tr -d ' ') in 98 | 99 | c5 | c6) cat "$1" ;; esac
  fi
}
fix_keys() { # 0 = a key was replaced
  : >"$W/keys"
  key_vendors | while read -r pat host url; do
    grep -E "$KEYERR" "$W/out" | grep -qF "$host" || continue
    for k in $(repo_keys "$pat"); do
      rm -f "$W/key.get"
      fetch "$url" "$W/key.get" || { log "sleutel niet opgehaald: $url"; continue; }
      case $k in
        *.asc) grep -q '^-----BEGIN PGP PUBLIC KEY BLOCK' "$W/key.get" && cat "$W/key.get" ;;
        *) dearmor "$W/key.get" ;;
      esac >"$W/key.new"
      [ -s "$W/key.new" ] || { log "geen bruikbare sleutel op $url"; continue; }
      cmp -s "$W/key.new" "$R$k" && { log "$k is al de nieuwste sleutel"; continue; }
      changed
      if [ -e "$R$k" ]; then keep_copy "$R$k"; else mkdir -p "$(dirname "$R$k")"; fi
      cat "$W/key.new" >"$R$k"; chmod 644 "$R$k"
      echo "$host $k" >>"$W/keys"
    done
  done
  [ -s "$W/keys" ]
}
keys_done() {
  [ -s "$W/keys" ] || return 0
  while read -r host k; do
    if grep -E "$KEYERR" "$W/out" | grep -qF "$host"; then
      [ -e "$BK/$(basename "$k")" ] && cat "$BK/$(basename "$k")" >"$R$k"
      log "nieuwe sleutel van $host hielp niet, oude teruggezet"
    else warn "sleutel van $host vernieuwd"; fi
  done <"$W/keys"
  : >"$W/keys"
}

# ---------- removing software (only what was chosen for it) ----------
forget_ports() { # their own ports no longer belong to the baseline
  [ -f "$D/ports.base" ] || return 0
  snap_health na
  comm -23 "$D/ports.voor" "$D/ports.na" >"$W/ports.weg"
  comm -23 "$D/ports.base" "$W/ports.weg" >"$W/ports.new"
  cat "$W/ports.new" >"$D/ports.base"
  rm -f "$D/ports.voor" "$D/ports.na" "$D/failed.voor" "$D/failed.na"
}
# Software chosen by hand: the package with its settings. Never take along anything other than parts of it.
drop_pick() { # id -> $W/pk; 1 = nothing to do here
  printf '%s\n' "$DROP" | tr , '\n' | awk -F: -v X="$1" '$1==X{print $2}' >"$W/pk.want"
  grep -xFf "$W/pk.want" "$W/pk.all" >"$W/pk"
  [ -s "$W/pk" ] || return 1
  if grep -qE "$STAY" "$W/pk"; then
    warn "$1 is beschermd en niet verwijderd"
    return 1
  fi
}
drop_others() { # what else would go besides the package and its parts
  awk '/^(Remv|Purg) /{print $2}' "$W/sim" | sort -u >"$W/remv"
  awk 'FILENAME==ARGV[1]{k[$1]=1;next}{ok=0; for(n in k) if ($1==n || index($1,n "-")==1) ok=1; if (!ok) print $1}' "$W/pk" "$W/remv" >"$W/others"
  grep -vxFf "$W/pk" "$W/remv" | grep -E "$PROTECT|$STAY" >>"$W/others"
  sort -u "$W/others" | tr '\n' ' '
}
drop_ids() { printf '%s\n' "$DROP" | tr , '\n' | cut -d: -f1 | sort -u; }
# The own repo of removed software is disabled too, if nothing else here comes from it
repo_index() { # address|file of every repo that is not from the system itself
  # shellcheck disable=SC2016,SC2086
  apt-get $LISTO indextargets --format '$(REPO_URI)|$(FILENAME)' 'Created-By: Packages' 2>/dev/null |
    grep -vE '^[a-z+]*:?/*([^/|]*[.])?(debian[.]org|ubuntu[.]com|proxmox[.]com|raspberrypi[.](org|com))/'
}
repo_names() {
  if [ -x "$R/usr/lib/apt/apt-helper" ]; then "$R/usr/lib/apt/apt-helper" cat-file "$1"; else cat "$1"; fi 2>/dev/null | sed -n 's/^Package: //p'
}
orphans() { # shellcheck disable=SC2086
  apt-get $LISTO -s -o Debug::NoLocking=1 autoremove 2>/dev/null | awk '/^(Remv|Purg) /{print $2}' | sort -u
}
installed() { dpkg-query -W -f='${db:Status-Abbrev}|${Package}\n' 2>/dev/null | awk -F'|' 'substr($1,2,1)=="i" {print $2}' | sort -u; }
repo_mark() { # before the removal
  repo_index | while IFS='|' read -r u f; do repo_names "$f" | grep -qxFf "$W/pk" && echo "$u|$f"; done | sort -u >"$W/repos"
  # shellcheck disable=SC2046
  dpkg -L $(cat "$W/pk") 2>/dev/null | grep -vxF /. | sort -u >"$W/pk.files"
  if [ -s "$W/repos" ]; then orphans >"$W/orphans"; fi
}
repo_clear() { # after it
  if [ -s "$W/repos" ]; then
    # Parts from the same repo that only came along for this
    cut -d'|' -f2- "$W/repos" | while IFS= read -r f; do repo_names "$f"; done | sort -u >"$W/names"
    more=$(orphans | grep -vxFf "$W/orphans" | grep -xFf "$W/names" | grep -vE "$PROTECT|$STAY" | tr '\n' ' ')
    # shellcheck disable=SC2086
    if [ -n "$more" ] && sim purge $more && [ "$REMV" -eq "$(echo "$more" | wc -w)" ]; then apt_run purge $more; fi
    installed >"$W/pk.now"
    for u in $(cut -d'|' -f1 "$W/repos" | sort -u); do
      repo_index | while IFS='|' read -r v f; do [ "$v" = "$u" ] && repo_names "$f"; done | grep -qxFf "$W/pk.now" && continue
      u=${u#*:}; u=${u%/}
      rep="$(printf '%s' "$u" | sed 's/[].[*+?(){}|$\\]/[&]/g')([/ ]|\$)"
      set --
      for f in $(repo_files "$rep"); do
        for k in $(grep -vE '^[[:space:]]*#' "$f" | grep -F "$u" | grep -oE 'signed-by=[^] ,]+' | cut -d= -f2) \
          $(sed -n 's/^[Ss]igned-[Bb]y:[[:space:]]*\(\/[^ ]*\).*/\1/p' "$f"); do set -- "$@" "$k"; done
      done
      repo_off "$rep"
      for f in $(repo_left "$rep"); do keep_copy "$f"; rm -f "$f"; done
      for k; do
        case $k in /etc/apt/keyrings/* | /usr/share/keyrings/* | /etc/apt/trusted.gpg.d/*) ;; *) continue ;; esac
        [ -f "$R$k" ] || continue
        # shellcheck disable=SC2046
        cat /dev/null $(repo_files '') | grep -vE '^[[:space:]]*#' | grep -qF "$k" && continue
        dpkg -S "$k" >/dev/null 2>&1 && continue
        keep_copy "$R$k"; rm -f "$R$k"
      done
      log "repo ${u#//} uitgezet: niets op deze machine komt er nog uit. Bewaard in $BK"
    done
  fi
  # What the package itself does not remove is usually data of your own: leave it and name it
  while IFS= read -r f; do [ -n "$f" ] && [ -d "$R$f" ] && echo "$f"; done <"$W/pk.files" >"$W/dirs"
  [ -s "$W/dirs" ] || return 0
  # shellcheck disable=SC2046
  dpkg -S $(cat "$W/dirs") 2>/dev/null | sed 's/^.*: \//\//' | sort -u >"$W/owned"
  left=$(grep -vxFf "$W/owned" "$W/dirs" | awk '{for(i in k) if (index($0,k[i] "/")==1) next; k[NR]=$0; print}' | tr '\n' ' ')
  [ -n "$left" ] && warn "$x is weg, eigen gegevens staan nog in: ${left% }"
  return 0
}
drop_pkgs() {
  [ -n "$DROP" ] || return 0
  for x in $(drop_ids); do
    dpkg-query -W -f='${db:Status-Abbrev}|${Package}\n' 2>/dev/null |
      awk -F'|' 'substr($1,2,1)!="n" {print $2}' | sort -u >"$W/pk.all"
    drop_pick "$x" || continue
    if [ "$MODE" = check ]; then AGENTS="$AGENTS$x "; continue; fi
    phase "$x verwijderen"
    pk=$(tr '\n' ' ' <"$W/pk")
    # shellcheck disable=SC2086
    sim purge $pk
    others=$(drop_others)
    if [ -n "$others" ]; then
      warn "$x niet verwijderd, want dan verdwijnt ook: $others"
      continue
    fi
    repo_mark
    changed
    [ -f "$D/ports.base" ] && snap_health voor
    # shellcheck disable=SC2086
    apt-mark unhold $pk >/dev/null 2>&1
    # shellcheck disable=SC2086
    if ! apt_run purge $pk; then
      warn "$x kon niet worden verwijderd: $(grep -E '^(ERROR|E):' "$W/out" | head -n 1)"
      repair
      continue
    fi
    repo_clear
    if have systemctl; then
      systemctl daemon-reload >/dev/null 2>&1
      for u in $pk; do systemctl reset-failed "$u.service" >/dev/null 2>&1; done
    fi
    forget_ports
    AGENTS="$AGENTS$x "
  done
}

# ---------- software that has to be everywhere ----------
need_pkgs() { # after fetching the package lists
  [ -n "$NEED" ] || return 0
  miss="" gone=""
  for x in $(printf '%s\n' "$NEED" | tr , ' '); do
    # shellcheck disable=SC2086
    if is_alpine; then apk search -e "$x" 2>/dev/null | grep -q .
    elif is_rp; then rp_plan install "$x"
    else apt-cache $LISTO policy "$x" 2>/dev/null | grep -qE '^ +Candidate: [^(]'; fi && miss="$miss$x " || gone="$gone$x "
  done
  [ -n "$gone" ] && warn "ontbreekt en staat niet in de repo's: $gone"
  [ -n "$miss" ] || return 0
  if [ "$NEEDI" != 1 ]; then
    warn "ontbreekt, vanzelf installeren staat uit: $miss"
    return 0
  fi
  if [ "$MODE" = check ]; then
    set_s need "$(echo "$miss" | wc -w | tr -d ' ')"
    warn "ontbreekt, 'run' installeert het: $miss"
    return 0
  fi
  phase "ontbrekende software installeren"
  for x in $miss; do
    if is_alpine; then apk_sim add "$x"; elif is_rp; then rp_plan install "$x"; else sim install "$x"; fi
    if [ "$REMV" -gt 0 ] || [ "$INST" -eq 0 ] || pulls_held; then
      warn "$x niet geinstalleerd, zie het log"
      continue
    fi
    changed
    if is_alpine; then apk_run add "$x"; elif is_rp; then rp_do install "$x"; else apt_run install "$x"; fi &&
      ADDED="$ADDED$x " || warn "$x kon niet worden geinstalleerd: $(grep -E '^(ERROR|E|Error|error|pkg):' "$W/out" | head -n 1)"
  done
  set_s added "$ADDED"
}
added_text() { [ -n "$ADDED" ] && printf ', %s geinstalleerd' "$(samen "$ADDED")"; return 0; }

remove_agents() {
  drop_pkgs
  AGENTS=${AGENTS% }
  [ -n "$AGENTS" ] && set_s agents "$AGENTS"
  return 0
}
agents_text() { [ -n "$AGENTS" ] && printf ', %s %s' "$(samen "$AGENTS")" "$1"; return 0; }

# ---------- what autoremove has to leave alone ----------
autoremove_rules() {
  ARKEEP=""
  if [ -e "$R/usr/local/cpanel/version" ] || [ -e "$R/usr/local/psa/version" ]; then
    PANEL=1; AUTOREMOVE=0
    log "cPanel of Plesk gevonden: die beheert zijn eigen pakketten, dus geen autoremove"
    return 0
  fi
  [ "$AUTOREMOVE" = 1 ] || [ "$MODE" = check ] || return 0
  # Python versions an app with its own virtualenv still runs on. Skip network folders: those can hang.
  set --
  for m in $(awk '$3 ~ /^(nfs4?|cifs|smb3|ceph|glusterfs|davfs|9p|virtiofs|fuse\..*)$/{print $2}' "$R/proc/mounts" 2>/dev/null); do
    set -- "$@" -path "$R$m" -prune -o
  done
  timeout 60 find "$R/opt" "$R/srv" "$R/home" "$R/root" "$R/var/www" "$R/usr/local" -maxdepth 5 "$@" -name pyvenv.cfg -type f -print >"$W/venv" 2>/dev/null
  if [ $? -ge 124 ]; then       # too slow, or there is no timeout
    ARKEEP="-o APT::NeverAutoRemove::=^python3 -o APT::NeverAutoRemove::=^libpython3"
    log "zoeken naar Python-apps duurde te lang: alle Python-versies blijven staan"
    return 0
  fi
  for v in $(
    while IFS= read -r f; do sed -n 's/^version[a-z_]*[ ]*=[ ]*\([0-9]*\.[0-9]*\).*/\1/p' "$f"; done <"$W/venv" | sort -u); do
    ARKEEP="$ARKEEP -o APT::NeverAutoRemove::=^python$v -o APT::NeverAutoRemove::=^libpython$v"
    log "Python $v is nog in gebruik door een app en blijft staan"
  done
}

# ---------- repair ----------
restore_dpkg_status() {
  s=$R/var/lib/dpkg
  mkdir -p "$W/adm/updates" "$W/adm/info"
  stamp=$(date +%Y%m%d-%H%M%S)
  # Often only a separate update file is broken (power failure) and the database itself is fine
  if [ -s "$s/status" ] && cp "$s/status" "$W/adm/status" && dpkg-query --admindir="$W/adm" -W >/dev/null 2>&1; then
    mkdir -p "$D/dpkg-updates.$stamp"
    changed
    for u in "$s"/updates/*; do [ -f "$u" ] && mv "$u" "$D/dpkg-updates.$stamp/"; done
    dpkg-query -W >/dev/null 2>&1 || return 1
    warn "dpkg-database had beschadigde restbestanden, die zijn opzij gezet in $D/dpkg-updates.$stamp"
    return 0
  fi
  for c in "$s/status-old" "$R/var/backups/dpkg.status.0"; do
    [ -s "$c" ] || continue
    cp "$c" "$W/adm/status"
    if dpkg-query --admindir="$W/adm" -W >/dev/null 2>&1; then
      cp -p "$s/status" "$D/dpkg-status.kapot.$stamp" 2>/dev/null
      changed
      # next to it first: on a full disk half a file would be worse than a broken one
      cp "$c" "$s/status.nightshift" && chmod 644 "$s/status.nightshift" && mv -f "$s/status.nightshift" "$s/status" || { rm -f "$s/status.nightshift"; return 1; }
      warn "dpkg-database was beschadigd en is hersteld uit $c"
      return 0
    fi
  done
  return 1
}
repair() {
  [ -z "$REPAIRED" ] && healthy_dpkg && return 0
  if uit pkgs; then
    healthy_dpkg && return 0
    warn "apt/dpkg is kapot, vanzelf repareren staat uit"
    return 1
  fi
  if ! dpkg-query -W >/dev/null 2>&1; then
    restore_dpkg_status || return 1
  fi
  if [ -n "$(broken_pkgs)" ]; then
    log "half geinstalleerde pakketten: $(broken_pkgs | tr '\n' ' ')"
    changed; REPAIRED=1
    locked_run dpkg --configure -a --force-confdef --force-confold
  fi
  if ! apt_check_ok; then
    changed; REPAIRED=1
    sim -f install
    if guard "$MAXREM"; then
      apt_run -f install
      if ! apt_check_ok && [ "$ROLE" != host ] && grep -q 'trying to overwrite' "$W/out" && uit conflict; then
        warn "bestandsconflict tussen pakketten, vanzelf oplossen staat uit"
      elif ! apt_check_ok && [ "$ROLE" != host ] && grep -q 'trying to overwrite' "$W/out"; then
        warn "bestandsconflict tussen pakketten opgelost met --force-overwrite, zie het log"
        sim -f install
        guard "$MAXREM" && apt_run -o Dpkg::Options::=--force-overwrite -f install
      fi
    else
      warn "reparatie zou te veel of belangrijke pakketten verwijderen: ${BAD:-$REMV stuks}; niet uitgevoerd"
    fi
  fi
  left=$(broken_pkgs)
  if [ -n "$left" ]; then
    log "opnieuw installeren: $left"
    # shellcheck disable=SC2086
    sim --reinstall install $left
    # shellcheck disable=SC2086
    guard "$MAXREM" && apt_run --reinstall install $left
    locked_run dpkg --configure -a --force-confdef --force-confold
  fi
  healthy_dpkg || return 1
  [ -n "$REPAIRED" ] && warn "kapotte apt/dpkg-toestand gerepareerd"
  return 0
}

# ---------- package lists ----------
by_proxy() { # address: everything goes through there, whatever the machine itself has set. For this one task, and nothing of it is kept. See rehearse.py and doors.py
  VIA=$1
  http_proxy=$1 https_proxy=$1 HTTP_PROXY=$1 HTTPS_PROXY=$1
  export http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
  unset no_proxy NO_PROXY all_proxy ALL_PROXY
  APTO="$APTO -o Acquire::http::Proxy=$1 -o Acquire::https::Proxy=$1 -o Acquire::http::Proxy-Auto-Detect=/bin/true -o Acquire::https::Proxy-Auto-Detect=/bin/true"
  rp_kind
  FIXED=""
  [ "$PM" = dnf ] && (umask 077; rm -rf "$W/repos"; mkdir -p "$W/repos" && for f in "$R"/etc/yum.repos.d/*.repo; do if [ -f "$f" ]; then fixed_places "$f" >"$W/repos/${f##*/}" || exit 1; fi; done) && FIXED=$W/repos
  :
}
fixed_places() { # a file with sources of dnf. In place of a list of mirrors, which can name any place, the address that its makers put in a remark next to it: Rocky and AlmaLinux do
  awk 'function out(  i) {
      for (i=1;i<=n;i++) if (!(list[i] && (own || place!=""))) print l[i]
      if (lists && !own && place!="") print "baseurl=" place
      n=own=lists=0; place=""
    }
    /^[ \t]*\[/ {out()}
    {l[++n]=$0; list[n]=0}
    /^[ \t]*(mirrorlist|metalink)[ \t]*=[ \t]*[^ \t]/ {list[n]=lists=1}
    /^[ \t]*baseurl[ \t]*=/ {own=1}
    /^[ \t]*#[ \t]*baseurl[ \t]*=[ \t]*https?:\/\/[A-Za-z0-9.-]+\// && !/:\/\/[^\/]*[.]example\// {place=$0; sub(/^[^=]*=[ \t]*/,"",place); sub(/[ \t\r]+$/,"",place)}
    END {out()}' "$1"
}
no_proxy_() { unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY; }
all_sources() { # the same question for every kind of system. 'mirrors:' in front: only a list that names other places
  rp_kind
  if is_alpine; then cat "$R/etc/apk/repositories" "$R"/etc/apk/repositories.d/*.list 2>/dev/null | sed -nE 's/^[[:space:]]*(@[^[:space:]]+[[:space:]]+)?([a-z]+:[^[:space:]]*).*/\2/p'
  elif [ "$PM" = pacman ]; then pacman-conf --repo-list 2>/dev/null | while IFS= read -r x; do pacman-conf --repo="$x" Server 2>/dev/null; done
  elif [ "$PM" = dnf ]; then
    for f in "$R"/etc/yum.repos.d/*.repo; do if [ -f "$f" ]; then fixed_places "$f"; echo; echo '[]'; fi; done | awk '
      function done_() { if (on) { if (list!="") print "mirrors:" list; else { n=split(base,a,/[ \t,]+/); for (i=1;i<=n;i++) if (a[i]!="") print a[i] } } on=1; list=base=key="" }
      BEGIN {on=0}
      /^[ \t]*[#;]/ {next}
      /^\[/ {done_(); if ($0=="[]") on=0; next}
      /^[ \t]+[^ \t]/ {if (key=="baseurl") base=base " " $0; next}
      {i=index($0,"="); if (!i) next; key=tolower(substr($0,1,i-1)); gsub(/[ \t]/,"",key); v=substr($0,i+1); gsub(/^[ \t]+|[ \t\r]+$/,"",v)
       if (key=="baseurl") base=v; else if (key ~ /^(mirrorlist|metalink)$/ && v!="") list=v; else if (key=="enabled") on=(tolower(v) ~ /^(1|yes|true|on)$/)}'
  elif have apt-get; then sources; fi | sort -u
}
# A network card that is only in this VM for one update, see doors.py. Nothing in here outlives a restart, and nobody else may set that card up
door_card() { # mac: its name
  for i in "$R"/sys/class/net/*; do
    [ -e "$i/address" ] && [ ! -e "$i/master" ] && [ "$(tr 'A-F' 'a-f' <"$i/address")" = "$1" ] && { echo "${i##*/}"; return 0; }
  done
  return 1
}
door_state() { # mac: the ways out and the name servers, without that card
  n=$(door_card "$1") || n=-
  { ip -4 route show default; ip -6 route show default; } 2>/dev/null | grep -vE "dev $n( |\$)" | sed -E 's/ (expires|metric|pref|proto|hoplimit) [^ ]+//g; s/ +$//' | sort -u
  cat "$R/etc/resolv.conf" 2>/dev/null
}
door_hook() { # cloud-init sets up new cards here. It hears of one in only one way: by this rule of udev, which it writes itself when its configuration asks for that
  for f in "$R"/etc/udev/rules.d/*cloud-init*hotplug.rules "$R"/run/udev/rules.d/*cloud-init*hotplug.rules "$R"/usr/lib/udev/rules.d/*cloud-init*hotplug.rules "$R"/lib/udev/rules.d/*cloud-init*hotplug.rules; do
    [ -e "$f" ] && return 0
  done
  return 1
}
door_main() { # before|in|out mac place gate port
  what=$1 mac=$(echo "$2" | tr 'A-F' 'a-f') place=$3 gate=$4 port=$5 net=${3%.*}
  rules=$R/run/udev/rules.d; rule=$rules/00-nightshift-door.rules units=$R/run/systemd/network; unit=$units/00-nightshift-door.network
  case $what in
    before)
      have ip || { echo no=ip; return; }
      for d in etc run lib usr/lib; do
        [ -e "$R/$d/udev/rules.d/75-persistent-net-generator.rules" ] && { echo no=keeps; return; }
      done
      ip -4 -o addr show 2>/dev/null | grep -qF " $net." && { echo no=address; return; }
      ip -4 route show table all 2>/dev/null | grep -qF "$net." && { echo no=address; return; }
      # NetworkManager and the network service of systemd are told that this card is not theirs. The file is for when that service restarts in the middle
      if have udevadm && [ -d "$R/run/udev" ]; then
        mkdir -p "$rules"
        {
          echo "ACTION!=\"remove\", SUBSYSTEM==\"net\", ATTR{address}==\"$mac\", ENV{NM_UNMANAGED}=\"1\", ENV{ID_NET_MANAGED_BY}=\"nightshift\"$(door_hook && echo ', RUN:="/bin/true"')"
          # With := no later rule can start anything for this card any more. That holds when it goes as well, and then this file goes along
          if door_hook; then echo "ACTION==\"remove\", SUBSYSTEM==\"net\", ENV{ID_NET_MANAGED_BY}==\"nightshift\", RUN:=\"/bin/rm -f $rule\""; fi
        } >"$rule"
        if ! udevadm control --reload >/dev/null 2>&1 && door_hook; then rm -f "$rule"; echo no=cloud; return; fi
      elif door_hook; then echo no=cloud; return; fi
      [ -d "$R/run/systemd/system" ] && mkdir -p "$units" && printf '[Match]\nMACAddress=%s\n\n[Link]\nUnmanaged=yes\n' "$mac" >"$unit" && chmod 644 "$unit"
      ;;
    in)
      n=$(door_card "$mac") || { echo no=card; return; }
      if door_hook; then      # did udev really apply that rule to this card?
        udevadm settle --timeout=10 >/dev/null 2>&1
        udevadm info --query=property "/sys/class/net/$n" 2>/dev/null | grep -qx 'ID_NET_MANAGED_BY=nightshift' || { echo no=cloud; return; }
      fi
      grep -rqswF -e "$n" "$R/etc/network/interfaces" "$R/etc/network/interfaces.d" "$R/etc/netplan" "$R/etc/systemd/network" "$R/etc/NetworkManager/system-connections" && { echo no=named; return; }
      [ -e "$R/etc/sysconfig/network-scripts/ifcfg-$n" ] && { echo no=named; return; }
      have nmcli && nmcli dev set "$n" managed no >/dev/null 2>&1
      [ -e "$R/proc/sys/net/ipv6/conf/$n/disable_ipv6" ] && echo 1 >"$R/proc/sys/net/ipv6/conf/$n/disable_ipv6"
      ip link set "$n" up && { ip -4 addr show dev "$n" | grep -qF " $place/" || ip addr add "$place/24" dev "$n"; } || { echo no=set; return; }
      # Somebody else gave this card an address or a way of its own
      ip -4 -o addr show dev "$n" | grep -vqF " $place/" && { echo no=route; return; }
      { ip -4 route show table all dev "$n"; ip -6 route show default dev "$n"; } 2>/dev/null | grep -vE "^((local|broadcast) )?$(echo "$net" | sed 's/[.]/[.]/g')[.][0-9/]+( |\$)" | grep -q . && { echo no=route; return; }
      # Any answer of the gateway will do, also that it does not pass this on
      if have bash; then bash -c 'exec 3<>"/dev/tcp/$1/$2"' bash "$gate" "$port" 2>/dev/null & x=$!; k=0
        while kill -0 $x 2>/dev/null && [ $k -lt 5 ]; do sleep 1; k=$((k + 1)); done
        kill $x 2>/dev/null; if wait $x 2>/dev/null; then echo reach=1; else echo reach=0; fi
      elif have nc; then if nc -w 5 "$gate" "$port" </dev/null >/dev/null 2>&1; then echo reach=1; else echo reach=0; fi
      else echo 'reach=?'; fi
      ;;
    out)
      # An earlier question that took too long may still be running, and would write its files again after this
      for p in $(grep -lF "$2" "$R"/proc/[0-9]*/cmdline 2>/dev/null); do p=${p%/cmdline}; [ "${p##*/}" = $$ ] || kill "${p##*/}" 2>/dev/null; done
      n=$(door_card "$mac") && { ip addr flush dev "$n"; ip link set "$n" down; } >/dev/null 2>&1
      if grep -qsF "$mac" "$unit"; then rm -f "$unit"; fi
      # For cloud-init the rule has to be there until the card is gone and udev is done with that. Then it takes itself away, or this does
      if grep -qsF "$mac" "$rule" && { [ -z "$n" ] || ! door_hook; }; then
        door_hook && udevadm settle --timeout=10 >/dev/null 2>&1
        rm -f "$rule"; udevadm control --reload >/dev/null 2>&1
      fi
      if grep -qsF "$mac" "$unit" "$rule"; then echo left=1; fi
      ;;
  esac
  echo "state=$(door_state "$mac" | cksum | tr ' ' -)"
  echo ok=1
}
sources() { # where the updates come from, one address on every line. A list of mirrors in a file is read as well
  # shellcheck disable=SC2016
  # Without that option only sources of which something was fetched before are named: not a new one, and none at all in a machine that never fetched anything
  apt-get indextargets -o APT::Get::IndexTargets::ReleaseInfo=false --format '$(REPO_URI)' 2>/dev/null | sort -u | while IFS= read -r u; do
    case $u in
      mirror+file:*) f=${u#mirror+file:}; f=/${f#"${f%%[!/]*}"}
        while [ -n "$f" ] && [ ! -f "$R$f" ]; do f=${f%/*}; done        # what follows the name of the file belongs to the source
        if [ -n "$f" ]; then sed -n 's/^[[:space:]]*\([a-z+]*:[^[:space:]]*\).*/\1/p' "$R$f"; else echo "$u"; fi ;;
      *) echo "$u" ;;
    esac
  done | sort -u
}
refresh() {
  extra=""
  for try in 1 2 3; do
    # shellcheck disable=SC2086
    apt_run $extra update; rc=$?
    grep -q '^Err:' "$W/out" || [ $rc -ne 0 ] || { keys_done; rm -f "$D/dode-repos"; return 0; }
    if [ "$MODE" != check ] && [ $try -eq 1 ] && ! uit keys && grep -qE "$KEYERR" "$W/out" && fix_keys; then continue; fi
    # No use repeating when only the known enterprise repo refuses
    if [ -n "$ENTP" ] && ! grep '^Err:' "$W/out" | grep -qv 'enterprise\.proxmox\.com'; then break; fi
    if grep -qE "changed its 'Codename' value" "$W/out"; then
      warn "een repo is overgestapt op een nieuwe hoofdversie; dat vraagt een bewuste upgrade"
      break
    elif grep -qE "changed its '(Suite|Label|Origin)' value" "$W/out"; then
      log "repo kreeg een andere aanduiding (bijv. stable -> oldstable), dat is onschuldig"
      extra="-o Acquire::AllowReleaseInfoChange::Suite=true -o Acquire::AllowReleaseInfoChange::Label=true -o Acquire::AllowReleaseInfoChange::Origin=true"
    elif [ "$MODE" != check ] && grep -qE 'Hash Sum mismatch|Splitting up|Encountered a section|could not be parsed|Unable to parse' "$W/out"; then
      log "beschadigde pakketlijsten: wissen en opnieuw ophalen"
      changed
      rm -rf "$R"/var/lib/apt/lists/*
    elif [ "$MODE" = check ]; then break
    else
      sleep $((LOCKWAIT / 2 * try))
    fi
  done
  keys_done
  dead_repos
  grep -E '^(E|W): ' "$W/out" | sort -u | while IFS= read -r l; do
    is_dead "$l" && continue
    case $l in
      *enterprise.proxmox.com*) [ -n "$ENTP" ] || warn "enterprise-repo weigert toegang: ${l#?: }" ;;
      *NO_PUBKEY* | *EXPKEYSIG* | *KEYEXPIRED* | *REVKEYSIG* | *"sqv returned an error"* | *"is not bound"*)
        if [ "$MODE" = check ] && ! uit keys && key_vendors | awk '{print $2}' | (while read -r h; do case $l in *"$h"*) exit 0 ;; esac; done; exit 1); then
          set_s ent 1
          warn "sleutel van repo is verlopen, 'run' haalt een nieuwe op: ${l#?: }"
        else warn "sleutel van repo ontbreekt of is verlopen: ${l#?: }"; fi ;;
      *"not valid yet"*) warn "de klok van deze machine loopt achter: ${l#?: }" ;;
      *"does not have a Release file"* | *"no longer has a Release file"* | *" 404 "*)
        warn "repo bestaat niet (meer): ${l#?: }" ;;
      *"is expired"*) warn "repo is verouderd, daar komen geen updates meer uit: ${l#?: }" ;;
      *"Failed to fetch"*) warn "repo niet bereikbaar: ${l#?: }" ;;
      *"Some index files failed"*) ;;
      E:*) warn "apt meldt: ${l#?: }" ;;
    esac
  done
  grep -qE '^(Hit|Get):' "$W/out"
}

# ---------- what must work according to the owner ----------
web_code() { # address: the code it answers with, nothing without an answer, ? when there is no way to ask
  no_proxy_
  if have curl; then curl -q -gks -m 10 -o /dev/null -w '%{http_code}' "$1" 2>/dev/null </dev/null | sed 's/^000$//'
  elif have wget; then
    { if have timeout; then limit 15 wget -S -O /dev/null -T 10 --no-check-certificate "$1"; else wget -S -O /dev/null -T 10 --no-check-certificate "$1"; fi; } 2>&1 </dev/null |
      sed -n 's|.*HTTP/[0-9.]* \([1-5][0-9][0-9]\).*|\1|p' | head -n 1
  else echo '?'; fi
}
port_said() { # number: does something listen there? Every list has a heading, so an empty one says nothing
  p=$1
  if [ "$PM" = pkg ] && have sockstat; then l=$(sockstat -46l 2>/dev/null | awk '{print $6}')
  elif have ss; then l=$(ss -ltn 2>/dev/null | awk '{print $4}')
  elif have netstat; then l=$(netstat -ltn 2>/dev/null | awk '{print $4}')
  else        # in there it is hexadecimal
    p=$(printf '%04X' "$1")
    l=$(cat "$R/proc/net/tcp" "$R/proc/net/tcp6" 2>/dev/null | awk 'NR==1 || $4=="0A" {print $2}')
  fi
  if [ -z "$l" ]; then echo '?'
  elif printf '%s\n' "$l" | grep -q ":$p\$"; then echo yes
  else echo no; fi
}
service_runs() { # name
  if have systemctl; then systemctl is-active --quiet -- "$1"
  elif have rc-service; then rc-service "$1" status
  elif [ "$PM" = pkg ]; then service "$1" onestatus
  else service "$1" status; fi
}
service_said() { # name
  if ! have systemctl && ! have rc-service && ! have service; then echo '?'
  elif service_runs "$1" >/dev/null 2>&1 </dev/null; then echo yes
  else echo no; fi
}

# ---------- health ----------
snap_health() { # suffix
  if have systemctl; then
    systemctl list-units --state=failed --plain --no-legend 2>/dev/null |
      awk '{print $1}' | grep -v -e '^pve-update' -e '^nightshift' | sort -u >"$D/failed.$1"
  elif have rc-status; then rc-status --crashed 2>/dev/null | awk 'NF{print $1}' | sort -u >"$D/failed.$1"
  else : >"$D/failed.$1"; fi
  if [ "$PM" = pkg ] && have sockstat; then sockstat -46l 2>/dev/null | awk 'NR>1{n=split($6,a,":"); if (a[n]+0>0 && a[n]+0<32768) print a[n]}' | sort -u >"$D/ports.$1"
  elif have ss || have netstat; then      # busybox only has netstat, with the address in the same column
    { if have ss; then ss -ltn; else netstat -ltn; fi; } 2>/dev/null | awk 'NR>1{n=split($4,a,":"); if (a[n]+0>0 && a[n]+0<32768) print a[n]}' | sort -u >"$D/ports.$1"
  else : >"$D/ports.$1"; fi
}
compare_health() { # sets F and P
  for _ in 1 2 3 4 5 6; do
    snap_health now
    F=$(comm -13 "$D/failed.base" "$D/failed.now" | tr '\n' ' ')
    P=$(comm -23 "$D/ports.base" "$D/ports.now" | tr '\n' ' ')
    [ -z "$F$P" ] && return 0
    sleep "$SETTLE"
  done
  return 1
}
health_check() { # since what
  compare_health && return 0
  set_s health bad
  [ -n "$F" ] && warn "service omgevallen sinds $1: $F"
  [ -n "$P" ] && warn "poort luistert niet meer sinds $1: $P"
  return 0
}
kflavour() { # 6.8.0-45-generic, 6.1.0-0.deb11.13-amd64 and 5.10.0-0.bpo.15-amd64 (backports) and 6.1.0-rpi7-rpi-v8: what comes after the numbers
  printf '%s\n' "$1" | sed -e 's/^[0-9][0-9.+a-z~]*-//' -e 's/^0\.[a-z]*[0-9]*\.[0-9.]*-//' -e 's/^rpi[0-9][0-9]*-//' -e 's/^[0-9][0-9]*-//'
}
# apk restarts nothing by itself: does anything still run with a replaced program or library?
old_in_use() {
  mnt=$(readlink "$R/proc/1/ns/mnt" 2>/dev/null)
  for m in $(grep -lE ' /(usr/)?(lib|bin|sbin|libexec)/.*[(]deleted[)]$' "$R"/proc/[0-9]*/maps 2>/dev/null); do
    m=${m%/maps}
    [ "$(readlink "$m/ns/mnt" 2>/dev/null)" = "$mnt" ] || continue      # a Docker container is something else
    tr '\0' ' ' <"$m/cmdline" 2>/dev/null | grep -q 'agent[.]sh' && continue
    return 0
  done
  return 1
}
# A kernel that waits for a restart. Was there one since, and does the old one still run? Then another restart does not help either: a boot
# loader that is pinned to one version, or a kernel that comes from outside the machine. Otherwise it would restart every night for nothing.
new_kernel() { # what waits; 0 = a restart is what it takes
  BOOTVAIN=""
  b=$(cat "$R/proc/sys/kernel/random/boot_id" 2>/dev/null || sysctl -n kern.boottime 2>/dev/null | sed 's/[^0-9]*\([0-9]*\).*/\1/')
  [ -n "$b" ] || return 0
  if [ "$(sed 1q "$D/boot.want" 2>/dev/null)" != "$1" ]; then printf '%s\n%s\n' "$1" "$b" >"$D/boot.want"; return 0; fi
  o=$(sed -n 2p "$D/boot.want")
  [ "$o" != "$b" ] || return 0
  case $o$b in *[!0-9]*) ;; *) o=$((o - b)); [ "${o#-}" -gt 10800 ] || return 0 ;; esac      # FreeBSD: a time, and that moves along when the clock is set right, by hours when it stood in another zone
  BOOTVAIN="ook na een herstart draait nog de oude kernel $(uname -r): kijk naar de opstartinstellingen, nog een herstart helpt niet"
  return 1
}
reboot_note() { [ -z "$BOOTVAIN" ] || warn "$BOOTVAIN"; }
reboot_needed() {
  kernel_waits; k=$?
  [ $k = 0 ] || [ -n "$BOOTVAIN" ] || rm -f "$D/boot.want"
  [ $k = 0 ] || [ -e "$R/var/run/reboot-required" ] && return 0
  if is_alpine; then old_in_use; return; fi
  if is_rp && [ "$PM" = dnf ] && [ "$ROLE" != lxc ]; then
    dnf_ needs-restarting -r >"$W/boot.raw" 2>&1; [ $? -eq 1 ] && grep -qiE 'reboot (is|should be) (required|.*)|Reboot is required' "$W/boot.raw"
    return
  fi
  return 1
}
kernel_waits() {
  BOOTVAIN=""
  [ "$ROLE" = lxc ] && return 1
  if is_alpine; then
    # A new kernel replaces the folder with modules of the running one
    [ -e "$R/lib/modules" ] && [ ! -d "$R/lib/modules/$(uname -r)" ] && new_kernel "not $(uname -r) but $(ls "$R/lib/modules" | tr '\n' ' ')"
    return
  fi
  if is_rp; then rp_kernel; return; fi
  [ -e "$R/etc/kernel/proxmox-boot-pin" ] && return 1
  cur=$(uname -r); fl=$(kflavour "$cur")
  newest=$(for k in "$R"/boot/vmlinuz-*; do
    k=${k##*/vmlinuz-}
    [ "$(kflavour "$k")" = "$fl" ] && echo "$k"
  done | sort -V | tail -n 1)
  [ -n "$newest" ] && [ "$newest" != "$cur" ] && new_kernel "$newest"
}

# ---------- cleaning up / report ----------
autoremove_safe() {
  # shellcheck disable=SC2086
  sim autoremove $ARKEEP || return 0
  [ "$REMV" -gt 0 ] || return 0
  if guard 25; then
    log "autoremove: $(tr '\n' ' ' <"$W/remv")"
    changed
    # shellcheck disable=SC2086
    if apt_run autoremove $ARKEEP; then     # may run twice: first for /boot, once more later
      GONE="$GONE$(tr '\n' ' ' <"$W/remv")"
      set_s autoremoved "$(echo "$GONE" | wc -w | tr -d ' ')"
      set_s removed "$GONE"
    fi
  else
    warn "autoremove overgeslagen, wil te veel of belangrijke pakketten weghalen: ${BAD:-$REMV stuks}"
  fi
}
# Services that still run on a replaced program or library. Not: what the machine itself relies on,
# and Docker, because then all containers go down too.
NOSVC='^(dbus(-broker)?|systemd-.*|user@.*|(serial-|console-|container-)?getty.*|networking|NetworkManager|ifup@.*|wpa_supplicant|docker|containerd|podman.*|lxc.*|libvirt.*|gdm.*|sddm|lightdm|display-manager|pve-.*|qemu-guest-agent|polkit|cloud-.*|auditd|rc-local|init)[.]service$'
old_services() {
  have systemctl || return 0
  for m in $(grep -lE ' /(usr/)?(lib|bin|sbin|libexec)/.*[(]deleted[)]$' "$R"/proc/[0-9]*/maps 2>/dev/null); do
    # Only real services of this machine; a service with a private folder of its own counts, a container does not
    grep -vE 'libpod|docker-|lxc[.]payload' "${m%/maps}/cgroup" 2>/dev/null |
      sed -n 's|^[^:]*:[^:]*:/system[.]slice/\([^/]*[.]slice/\)*\([^/]*[.]service\).*|\2|p' | tail -n 1
  done | sort -u | grep -vE "$NOSVC"
}
services_step() {
  [ "$ROLE" = host ] && return 0
  s=$(old_services | tr '\n' ' ')
  [ -n "$s" ] || return 0
  if [ "$SVC" != 1 ]; then
    warn "draait nog op een oude versie: $(echo "$s" | sed 's/[.]service//g')"
    return 0
  fi
  if [ "$MODE" = check ]; then
    set_s svc "$(echo "$s" | wc -w | tr -d ' ')"
    return 0
  fi
  phase "diensten herstarten"
  changed
  for u in $s; do log "herstarten: $u"; systemctl try-restart "$u" || log "$u herstarten gaf een fout"; done
  set_s restarted "$(echo "$s" | sed 's/[.]service//g')"
}
unused_note() { # cleaning up is off: then do show what can go
  [ "$AUTOREMOVE" = 1 ] || [ -n "$PANEL" ] && return 0
  # shellcheck disable=SC2086
  sim autoremove $ARKEEP && [ "$REMV" -gt 0 ] && guard 25 && warn "$REMV ongebruikte pakketten kunnen weg, opruimen staat uit"
  return 0
}
room_note() { # only during a check
  f=$(free_mb "$R/var")
  [ "${f:-999}" -lt 500 ] || return 0
  if uit room; then warn "nog maar $f MB vrij, vanzelf ruimte maken staat uit"; else warn "nog maar $f MB vrij, 'run' maakt eerst ruimte"; fi
}
make_room() {
  b=""
  f=$(free_mb "$R/var"); [ -n "$f" ] || return 0
  if [ "$f" -lt 500 ] && uit room; then warn "nog maar $f MB vrij, vanzelf ruimte maken staat uit"
  elif [ "$f" -lt 500 ]; then
    log "nog $f MB vrij: apt-cache en oude journals opruimen"
    apt-get clean
    [ "$ROLE" != host ] && have journalctl && journalctl --vacuum-size=100M >/dev/null 2>&1
    f=$(free_mb "$R/var")
  fi
  if [ "$(df -P "$R/boot" 2>/dev/null | awk 'NR==2{print $1}')" != "$(df -P "$R/" 2>/dev/null | awk 'NR==2{print $1}')" ]; then
    b=$(free_mb "$R/boot")
    if [ -n "$b" ] && [ "$b" -lt 100 ] && [ "$AUTOREMOVE" = 1 ] && ! uit room; then
      log "/boot bijna vol ($b MB): oude kernels opruimen"
      autoremove_safe
    fi
  fi
  r=$(free_mb "$R/")
  BOOTMB=""
  [ -n "$b" ] && BOOTMB=$(free_mb "$R/boot")
  if [ "$f" -lt 150 ] || [ "${r:-999}" -lt 150 ]; then
    finish failed "schijf bijna vol (/var $f MB, / $r MB vrij), niets bijgewerkt"
  fi
}
extra_report() {
  local_list
  if [ "$OLD" != 1 ] && left_find again; then     # cleaning up is off: then do show what it would look at
    [ "$MODE" = check ] && set_s left "$(grep -c . "$W/left")"
    warn "$(grep -c . "$W/left") oude bibliotheken van een vorige versie, opruimen staat uit: $(head -n 8 "$W/left" | tr '\n' ' ')"
    awk -F/ 'FILENAME==ARGV[1]{k[$1]=1;next} !($1 in k)' "$W/left" "$W/local" >"$W/local.new" && cat "$W/local.new" >"$W/local"
  fi
  loose_note
  n=$(grep -c . "$W/local")
  if [ "$n" -gt 0 ]; then
    warn "$n pakket(ten) niet uit een repo, worden niet bijgewerkt: $(cut -d/ -f1 "$W/local" | head -n 8 | tr '\n' ' ')"
  fi
}

# ---------- leftovers of a previous version of Linux ----------
local_list() { # -> $W/local: packages that come from no repo at all
  # shellcheck disable=SC2086
  [ -n "$PANEL" ] ||      # Checkmk and a control panel are deliberately updated outside apt
    apt list $LISTO --installed 2>/dev/null | grep 'installed,local' | grep -vE '^(linux|proxmox-kernel|pve-kernel|check-mk)-' >"$W/local"
  touch "$W/local"
}
# These are looked for dynamically or the system itself depends on them: never remove by itself
LEFTNOT='^lib(ssl|crypto|nss|pam|sasl|c[0-9-]|gcc|stdc|systemd|udev|apt|dpkg|selinux|crypt|pve|proxmox|qb|corosync|nvidia|cuda|amd)'
left_find() { # -> $W/left: old libraries without a repo, of which a newer version is installed already
  : >"$W/left"; : >"$W/left.so"
  [ "$ROLE" != host ] && [ -z "$PANEL" ] || return 1
  [ "$1" = again ] || local_list
  [ -s "$W/local" ] && arch=$(dpkg --print-architecture 2>/dev/null) && [ -n "$arch" ] || return 1
  cut -d/ -f1 "$W/local" | sort -u >"$W/left.loc"
  installed | grep -vxFf "$W/left.loc" >"$W/left.repo"
  apt-mark showhold 2>/dev/null | cat - "$W/hold" 2>/dev/null >"$W/left.hold"
  awk -v A="$arch" '$3==A {sub("/.*","",$1); print $1}' "$W/local" | grep '^lib' | grep -vE "$LEFTNOT|$PROTECT|$STAY" |
    grep -vxFf "$W/left.hold" | sort -u >"$W/left.cand"
  awk 'function cutup(n) { sub(/t64$/,"",n); if (!match(n,/[0-9][0-9.]*$/)) return 0; stem=substr(n,1,RSTART-1); ver=substr(n,RSTART); return stem!="lib" }
         function newer(a,b,  i,n,x,y,p,q) { n=split(a,x,"."); p=split(b,y,"."); q=n>p?n:p; for(i=1;i<=q;i++) { if (x[i]+0>y[i]+0) return 1; if (x[i]+0<y[i]+0) return 0 } return 0 }
         FILENAME==ARGV[1] { if (cutup($1) && (!(stem in top) || newer(ver,top[stem]))) top[stem]=ver; next }
         { if (cutup($1) && stem in top && newer(top[stem],ver)) print $1 }' "$W/left.repo" "$W/left.cand" >"$W/left.try"
  while IFS= read -r p; do      # pure libraries only: no program, service, setting or plugin
    dpkg -L "$p" 2>/dev/null >"$W/left.files" </dev/null
    bad=0; so=""
    while IFS= read -r f; do
      case $f in
        /usr/share/doc/* | /usr/share/lintian/*) ;;
        */*.so.[0-9]*) case ${f%/*} in /lib | /usr/lib | /lib/*-linux-* | /usr/lib/*-linux-*) case ${f#*-linux-} in */*/*) bad=1 ;; *) so="$so ${f##*/}" ;; esac ;; *) bad=1 ;; esac ;;
        *) [ -d "$R$f" ] || bad=1 ;;
      esac
    done <"$W/left.files"
    [ $bad = 0 ] && [ -n "$so" ] || continue
    echo "$p" >>"$W/left"
    for f in $so; do echo "$p $f"; done >>"$W/left.so"
  done <"$W/left.try"
  # Everything else apt would take along stays: then something depends on it
  for _ in 1 2 3 4 5; do
    [ -s "$W/left" ] || return 1
    # shellcheck disable=SC2046
    sim purge $(cat "$W/left") || return 1
    awk '/^(Remv|Purg) /{print $2}' "$W/sim" | sed 's/:.*//' | sort -u >"$W/remv"
    [ -n "$(grep -vxFf "$W/left" "$W/remv")" ] || return 0
    : >"$W/left.ok"
    while IFS= read -r p; do
      sim purge "$p" </dev/null
      awk '/^(Remv|Purg) /{print $2}' "$W/sim" | sed 's/:.*//' | grep -vqxFf "$W/left" || echo "$p" >>"$W/left.ok"
    done <"$W/left"
    cat "$W/left.ok" >"$W/left"
  done
  return 1
}
left_unused() { # takes out of $W/left what is still in use somewhere; 1 = not certain, then remove nothing
  have timeout || return 1
  awk 'FILENAME==ARGV[1]{k[$1]=1;next} $1 in k' "$W/left" "$W/left.so" >"$W/left.names"
  cut -d' ' -f2 "$W/left.names" | sort -u >"$W/left.pat"
  # shellcheck disable=SC2046
  dpkg -L $(cat "$W/left") 2>/dev/null | sort -u >"$W/left.own"
  : >"$W/left.hits"
  grep -hF -f "$W/left.pat" "$R"/proc/[0-9]*/maps 2>/dev/null | sort -u >"$W/left.maps"
  set --
  for m in $(awk '$3 ~ /^(proc|sysfs|tmpfs|devtmpfs|devpts|cgroup2?|overlay|squashfs|nfs4?|cifs|smb3|ceph|glusterfs|davfs|9p|virtiofs|fuse\..*)$/ && $2!="/" {print $2}' "$R/proc/mounts" 2>/dev/null | sort -u); do
    set -- "$@" -path "$R$m" -prune -o
  done
  for m in /proc /sys /dev /run /tmp /var/cache /var/lib/apt /var/lib/dpkg /var/lib/docker /var/lib/containerd /var/lib/pve-update /usr/share; do
    set -- "$@" -path "$R$m" -prune -o
  done
  # Every program and every library on the disk: is the name of such an old library in it?
  timeout "${PVU_SCAN:-300}" nice -n 19 find "$R/" "$@" -type f -size -4194304k \( -perm -100 -o -perm -010 -o -perm -001 -o -name '*.so*' -o -name '*.node' -o -name '*.dll' -o -name '*.py' \) \
    -exec grep -lF -f "$W/left.pat" {} + >"$W/left.hits" 2>/dev/null
  [ $? -lt 124 ] || return 1
  sed "s|^$R/*|/|" "$W/left.hits" | sort -u >"$W/left.use"
  for _ in 1 2 3 4 5 6 7 8 9; do        # an old library that stays also holds on to what it uses itself
    sed 's|^/usr/|/|' "$W/left.own" | sort -u >"$W/left.mine"
    : >"$W/left.busy"
    while IFS= read -r f; do
      printf '%s\n' "$f" | sed 's|^/usr/|/|' | grep -qxFf "$W/left.mine" && continue
      while read -r p n; do grep -qF "$n" "$R$f" 2>/dev/null && echo "$p"; done <"$W/left.names" >>"$W/left.busy"
    done <"$W/left.use"
    while read -r p n; do grep -qF "$n" "$W/left.maps" && echo "$p"; done <"$W/left.names" >>"$W/left.busy"
    [ -s "$W/left.busy" ] || return 0
    sort -u "$W/left.busy" >>"$W/left.stay"
    grep -vxFf "$W/left.busy" "$W/left" >"$W/left.ok"
    cat "$W/left.ok" >"$W/left"
    [ -s "$W/left" ] || return 0
    awk 'FILENAME==ARGV[1]{k[$1]=1;next} $1 in k' "$W/left" "$W/left.names" >"$W/left.ok" && cat "$W/left.ok" >"$W/left.names"
    # shellcheck disable=SC2046
    dpkg -L $(cat "$W/left") 2>/dev/null | sort -u >"$W/left.own"
  done
  return 1
}
left_step() { # also at the end of a check: LEFT = how many can go, or are gone
  LEFT=0 LEFTWHY=""
  [ "$OLD" = 1 ] || return 0
  left_find || { set_s left 0; return 0; }
  phase "oude bibliotheken nakijken"
  : >"$W/left.stay"
  if ! left_unused; then
    LEFTWHY="niet zeker of de oude bibliotheken nog gebruikt worden: ze blijven staan"
    log "$LEFTWHY"
    return 0
  fi
  [ -s "$W/left.stay" ] && warn "$(sort -u "$W/left.stay" | grep -c .) oude bibliotheken blijven staan, nog in gebruik: $(sort -u "$W/left.stay" | head -n 8 | tr '\n' ' ')"
  want=$(grep -c . "$W/left")       # not n, because guard uses that itself
  [ "$MODE" = check ] && set_s left "$want" || set_s left 0
  # shellcheck disable=SC2046
  [ "$want" -gt 0 ] && sim purge $(cat "$W/left") && guard 200 && [ "$REMV" -eq "$want" ] || return 0
  if [ "$MODE" != check ]; then
    phase "oude bibliotheken opruimen"
    b=$D/oude-bibliotheken
    mkdir -p "$b"; chmod 700 "$b"
    # shellcheck disable=SC2046
    dpkg -L $(cat "$W/left") 2>/dev/null | sort -u | while IFS= read -r f; do
      # documentation is often missing in a container
      if [ -f "$R$f" ] || { [ -L "$R$f" ] && [ ! -d "$R$f" ]; }; then printf '%s\n' "${f#/}"; fi
    done >"$W/left.tar"
    c=$b/$(date +%Y%m%d-%H%M%S).tar.gz
    if ! tar czf "$c" -C "$R/" -T "$W/left.tar"; then
      rm -f "$c"
      LEFTWHY="geen kopie kunnen maken: de oude bibliotheken blijven staan"
      log "$LEFTWHY"
      return 0
    fi
    ls -1t "$b"/*.tar.gz 2>/dev/null | tail -n +3 | while IFS= read -r o; do rm -f "$o"; done
    log "oude bibliotheken weg: $(tr '\n' ' ' <"$W/left")"
    log "een kopie staat in $c, terugzetten kan met: tar xzf $c -C / && ldconfig"
    changed
    # shellcheck disable=SC2046
    apt_run purge $(cat "$W/left") || { LEFTWHY="oude bibliotheken opruimen mislukte, zie het log"; warn "$LEFTWHY"; return 0; }
    GONE="$GONE$(tr '\n' ' ' <"$W/left")"
    set_s autoremoved "$(echo "$GONE" | wc -w | tr -d ' ')"
    set_s removed "$GONE"
  fi
  LEFT=$want
}
loose_note() { # programs that were put there outside the package manager: only show them
  [ "$ROLE" = host ] || [ -n "$PANEL" ] && return 0
  {
    for p in "$R"/opt/*/; do
      p=${p%/}; n=${p##*/}
      case $n in '*' | containerd | lost+found) continue ;; esac
      [ -n "$(find "$p" -maxdepth 3 -type f -perm -100 2>/dev/null | head -n 1)" ] && echo "/opt/$n"
    done
    for p in "$R"/usr/local/bin/* "$R"/usr/local/sbin/*; do
      [ -f "$p" ] && [ -x "$p" ] && [ ! -L "$p" ] || continue
      [ "$(head -c 4 "$p" 2>/dev/null | tail -c 3)" = ELF ] || continue
      echo "${p#"$R"}"
    done
  } >"$W/loose.all"
  # Every question goes through the whole list of packages, so all of them in one go
  { [ -s "$W/loose.all" ] && tr '\n' '\0' <"$W/loose.all" | xargs -0 dpkg -S; } 2>/dev/null </dev/null | sed 's/^.*: //' >"$W/loose.own"
  grep -vxFf "$W/loose.own" "$W/loose.all" | sed 's#.*/##' | sort -u >"$W/loose"
  if has_extra apps && [ -s "$W/apps" ]; then      # those go by themselves
    cut -d'|' -f1 "$W/apps" | tr 'A-Z' 'a-z' >"$W/apps.names"
    awk 'FILENAME==ARGV[1]{a[$1]=1;next} {x=tolower($0)} !(x in a) && !(x=="adguardhome" && ("adguard" in a))' "$W/apps.names" "$W/loose" >"$W/loose.new" && mv -f "$W/loose.new" "$W/loose"
  fi
  n=$(grep -c . "$W/loose")
  [ "$n" -gt 0 ] && warn "$n programma's buiten het pakketbeheer, die werk je zelf bij: $(head -n 8 "$W/loose" | tr '\n' ' ')"
  return 0
}

# ---------- extras: snap, flatpak, docker ----------
has_extra() { case ",$EXTRAS," in *",$1,"*) return 0 ;; esac; return 1; }

snap_ok() { have snap && snap list >/dev/null 2>&1; }
snap_pending() { snap refresh --list 2>/dev/null | awk '/^Name[ \t]/{h=1;next} h&&NF{print $1}'; }
snap_update() {
  p=$(snap_pending); [ -n "$p" ] || return 0
  before_cmd
  phase "snaps bijwerken"; changed
  log "snaps: $(echo "$p" | tr '\n' ' ')"
  bad=""; timeout 3600 snap refresh || { bad=1; log "snap refresh gaf een fout"; }
  left=$(snap_pending); [ -z "$bad" ] || [ -n "$left" ] || left=$p
  N_SNAP=$(($(echo "$p" | grep -c .) - $(echo "$left" | grep -c .)))
  [ "$N_SNAP" -ge 0 ] || N_SNAP=0
  [ -n "$left" ] && warn "snap niet bijgewerkt (app in gebruik of fout, zie het log): $(echo "$left" | tr '\n' ' ')"
}

# Flatpak may be installed for the whole system and per user
fp_scopes() {
  [ -d "$R/var/lib/flatpak/app" ] && echo system
  for h in "$R"/root "$R"/home/*; do
    [ -d "$h/.local/share/flatpak/app" ] && basename "$h"
  done
}
fp() { # system-or-user subcommand options...
  who=$1; sub=$2; shift 2
  if [ "$who" = system ]; then flatpak "$sub" --system "$@"
  elif [ "$who" = root ]; then flatpak "$sub" --user "$@"
  else runuser -u "$who" -- env HOME="/home/$who" flatpak "$sub" --user "$@"; fi </dev/null
}
fp_pending() { fp "$1" remote-ls --updates --columns=application 2>/dev/null | grep -E '^[A-Za-z0-9_-]+\.' | sort -u; }
flatpak_update() {
  for s in $(fp_scopes); do
    p=$(fp_pending "$s"); [ -n "$p" ] || continue
    before_cmd
    phase "flatpaks bijwerken"; changed
    log "flatpaks ($s): $(echo "$p" | tr '\n' ' ')"
    bad=""; fp "$s" update --noninteractive -y || { bad=1; log "flatpak update gaf een fout"; }
    left=$(fp_pending "$s"); [ -z "$bad" ] || [ -n "$left" ] || left=$p
    done_n=$(($(echo "$p" | grep -c .) - $(echo "$left" | grep -c .)))
    [ "$done_n" -gt 0 ] && N_FLATPAK=$((N_FLATPAK + done_n))
    [ -n "$left" ] && warn "flatpak niet bijgewerkt ($s): $(echo "$left" | tr '\n' ' ')"
    [ "$AUTOREMOVE" = 1 ] && fp "$s" uninstall --unused --noninteractive -y
  done
}

# Columns: 1 id, 2 name, 3 image, 4 image id, 5 project, 6 service, 7 folder, 8 files,
# 9 env files, 10 config hash, 11 swarm, 12-14 exclusion labels, 15 one-off, 16 network
DKF='{{.Id}}|{{.Name}}|{{.Config.Image}}|{{.Image}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}|{{index .Config.Labels "com.docker.compose.project.working_dir"}}|{{index .Config.Labels "com.docker.compose.project.config_files"}}|{{index .Config.Labels "com.docker.compose.project.environment_file"}}|{{index .Config.Labels "com.docker.compose.config-hash"}}|{{index .Config.Labels "com.docker.swarm.service.name"}}|{{with index .Config.Labels "nightshift.enable"}}{{.}}{{else}}{{index .Config.Labels "pve-update.enable"}}{{end}}|{{index .Config.Labels "com.centurylinklabs.watchtower.enable"}}|{{index .Config.Labels "com.centurylinklabs.watchtower.monitor-only"}}|{{index .Config.Labels "com.docker.compose.oneoff"}}|{{.HostConfig.NetworkMode}}'
KEEP=pve-update-vorige

dk_ready() {
  have docker || return 1
  docker --version 2>/dev/null | grep -qi podman && return 1
  for _ in 1 2 3 4 5 6; do       # Docker may just have been updated itself
    docker info >/dev/null 2>&1 && return 0
    sleep "$SETTLE"
  done
  return 1
}
dk_scan() {
  : >"$W/dk"
  ids=$(docker ps -q 2>/dev/null)
  # shellcheck disable=SC2086
  [ -n "$ids" ] && docker inspect -f "$DKF" $ids 2>/dev/null | sed 's#|/#|#; s/<no value>//g' >"$W/dk"
  : >"$W/dk.todo"; : >"$W/dk.solo"; : >"$W/dk.swarm"
  awk -F'|' -v T="$W/dk.todo" -v S="$W/dk.solo" -v X="$W/dk.swarm" '
    tolower($15)=="true" {next}
    $11!="" {print $2 >X; next}
    $12=="false" || $13=="false" || $14=="true" {print "uitgesloten via label: " $2; next}
    $3 ~ /@sha256:/ || $3 ~ /^sha256:/ {print "vaste versie, blijft staan: " $2; next}
    $5=="" {print >S; next}
    {print >T}' "$W/dk"
}
dk_local() { # image id: 0 = built here, not from a registry
  [ "$(docker image inspect -f '{{len .RepoDigests}}' "$1" 2>/dev/null)" = 0 ] && return 0
  # Newer versions of Docker give an own image a digest too, but remember where it came from
  o=$(docker image inspect -f '{{json .Identity}}' "$1" 2>/dev/null)
  case $o in *'"Pull":[{'*) return 1 ;; *'"Build":[{'*) return 0 ;; esac
  return 1
}
dk_context() { # line: sets CP, CD, CF and CE for dcomp
  CP=$(printf '%s' "$1" | cut -d'|' -f5)
  CD=$(printf '%s' "$1" | cut -d'|' -f7)
  CF=$(backwards "$(printf '%s' "$1" | cut -d'|' -f8)")
  CE=$(backwards "$(printf '%s' "$1" | cut -d'|' -f9)")
}
# One line per project and set of compose files: a project may consist of several sets
dk_groups() { awk -F'|' '$5!="" && !s[$5 FS $7 FS $8 FS $9]++' "$1"; }
# Does every container still belong to a service in its compose file? Compose refuses the whole project otherwise.
# If the service is only in other files of the same project, then use those.
dk_match() {
  : >"$W/dk.known"; : >"$W/dk.orphan"
  dk_groups "$W/dk" >"$W/dk.ctx"
  while IFS= read -r row; do
    dk_context "$row"
    dk_files_ok || continue
    # Also services behind a profile; old versions of compose do not know '*'
    dcomp --profile '*' config --services 2>/dev/null | sort -u >"$W/dk.svc"
    [ -s "$W/dk.svc" ] || dcomp config --services 2>/dev/null | sort -u >"$W/dk.svc"
    printf '%s\n' "$row" >"$W/dk.row"
    awk -F'|' 'NR==FNR {p=$5; x=$7 FS $8 FS $9; next} NF {print p FS $1 FS x}' "$W/dk.row" "$W/dk.svc" >>"$W/dk.known"
  done <"$W/dk.ctx"
  [ -s "$W/dk.known" ] || return 0
  awk -F'|' -v OFS='|' -v O="$W/dk.orphan" '
    NR==FNR {x=$3 FS $4 FS $5; k[$1 FS $2 FS x]=1; ok[$1 FS x]=1; if (!(($1 FS $2) in any)) any[$1 FS $2]=x; next}
    {x=$7 FS $8 FS $9}
    ($5 FS $6 FS x) in k {print; next}
    ($5 FS $6) in any {split(any[$5 FS $6],n,"|"); $7=n[1]; $8=n[2]; $9=n[3]; print; next}
    ($5 FS x) in ok {print >O; next}
    {print}' "$W/dk.known" "$W/dk.todo" >"$W/dk.tmp"
  mv -f "$W/dk.tmp" "$W/dk.todo"
  while IFS='|' read -r _ name _ _ p svc _; do
    warn "Docker-container $name hoort bij project '$p', maar service '$svc' staat niet meer in het compose-bestand: niet bijgewerkt. Niet meer nodig? docker rm -f $name"
  done <"$W/dk.orphan"
}
# Take out services with 'build:'. Their image name may happen to exist on Docker Hub
# too, and then pulling would replace the own image with that of someone else.
dk_skip_built() {
  if docker compose version >/dev/null 2>&1; then COMPOSE="docker compose"
  elif have docker-compose; then COMPOSE=docker-compose
  else COMPOSE=""; return 0; fi
  dk_match
  : >"$W/dk.built"
  dk_groups "$W/dk.todo" >"$W/dk.ctx"
  while IFS= read -r row; do
    dk_context "$row"
    dk_files_ok || continue
    dcomp config 2>/dev/null | awk -v P="$CP" '
      /^services:/ {s=1; next} /^[^ ]/ {s=0}
      s && /^  [^ ].*:$/ {n=$1; sub(/:$/,"",n); gsub(/["\047]/,"",n)}
      s && /^    build:/ {print P "|" n}' >>"$W/dk.built"
  done <"$W/dk.ctx"
  [ -s "$W/dk.built" ] || return 0
  log "zelf gebouwd via compose, overgeslagen: $(tr '\n' ' ' <"$W/dk.built")"
  awk -F'|' 'NR==FNR {b[$1 "|" $2]=1; next} !(($5 "|" $6) in b)' "$W/dk.built" "$W/dk.todo" >"$W/dk.tmp"
  mv -f "$W/dk.tmp" "$W/dk.todo"
}
# Only asks the registry for the digest of the newest version. That does not count as a download,
# so even with many machines you do not run into the limit of Docker Hub.
dk_digest() { # image
  have curl || return 0
  case ${1##*/} in *:*) tag=${1##*:}; ref=${1%:*} ;; *) tag=latest; ref=$1 ;; esac
  case ${ref%%/*} in
    "$ref") reg=docker.io; repo=$ref ;;
    *.* | *:* | localhost) reg=${ref%%/*}; repo=${ref#*/} ;;
    *) reg=docker.io; repo=$ref ;;
  esac
  case $reg in docker.io | index.docker.io)
    reg=registry-1.docker.io
    case $repo in */*) ;; *) repo=library/$repo ;; esac ;;
  esac
  dk_head >"$W/dk.head" 2>/dev/null
  auth=$(grep -i '^www-authenticate: *bearer' "$W/dk.head" | tail -n 1)
  if [ -n "$auth" ]; then
    realm=$(printf '%s' "$auth" | sed -n 's/.*realm="\([^"]*\)".*/\1/p')
    serv=$(printf '%s' "$auth" | sed -n 's/.*service="\([^"]*\)".*/\1/p')
    case $realm in https://*) ;; *) return 0 ;; esac
    tok=$(curl -gsS --max-time 20 "$realm?service=$serv&scope=repository:$repo:pull" 2>/dev/null </dev/null |
      tr ',{' '\n\n' | sed -n 's/^ *"\(access_\)\{0,1\}token" *: *"\([^"]*\)".*/\2/p' | head -n 1)
    [ -n "$tok" ] || return 0
    dk_head -H "Authorization: Bearer $tok" >"$W/dk.head" 2>/dev/null
  fi
  grep -qE '^HTTP/[0-9.]+ 200' "$W/dk.head" && awk 'tolower($1)=="docker-content-digest:"{d=$2} END{print d}' "$W/dk.head"
}
dk_head() {
  curl -gsSIL --max-time 20 "$@" -H "Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json" \
    "https://$reg/v2/$repo/manifests/$tag" </dev/null | tr -d '\r'
}
dk_newer() { # image image-id: 0 = newer version, 1 = equal, 2 = cannot tell
  now=$(docker image inspect -f '{{.Id}}' "$1" 2>/dev/null)
  [ -n "$now" ] && [ "$now" != "$2" ] && return 0
  dig=$(awk -F'|' -v I="$1" '$1==I{print $2; exit}' "$W/dk.dig" 2>/dev/null)
  if [ -z "$dig" ]; then
    dig=$(dk_digest "$1")
    [ -n "$dig" ] || dig=$(timeout 60 docker buildx imagetools inspect "$1" 2>/dev/null </dev/null | awk '$1=="Digest:"{print $2; exit}')
    printf '%s|%s\n' "$1" "${dig:-geen}" >>"$W/dk.dig"
  fi
  case $dig in sha256:*) ;; *) return 2 ;; esac
  grep -qsxF "$1|$dig" "$D/docker-fout" && return 1      # did not start before: waits for a newer one
  docker image inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' "$2" 2>/dev/null | grep -q "@$dig" && return 1
  return 0
}
# Containers that are in no compose file any more, with what still refers to them. Only one that is named nowhere
# and cannot be reached from outside counts as unused; so when in doubt it does not.
dk_rest() { # -> $W/dk.rest: id|name|image|project|reference
  : >"$W/dk.rest"
  [ -s "$W/dk.orphan" ] || return 0
  # shellcheck disable=SC2086
  docker inspect -f '{{.Id}}|{{.Name}}|{{.HostConfig.NetworkMode}} {{json .HostConfig.VolumesFrom}} {{json .HostConfig.Links}} {{json .Config.Env}} {{json .Config.Cmd}} {{json .Config.Entrypoint}} {{json .Config.Labels}}' $ids 2>/dev/null | sed 's#|/#|#' >"$W/dk.use"
  # shellcheck disable=SC2086
  docker inspect -f '{{.Id}}|{{range $p, $b := .HostConfig.PortBindings}}{{range $b}}{{.HostPort}} {{end}}{{end}}|{{index .Config.Labels "traefik.enable"}}' $ids 2>/dev/null >"$W/dk.port"
  # Settings: the folders of compose, and what other containers read from the host
  # shellcheck disable=SC2086
  { cut -d'|' -f7 "$W/dk"; docker inspect -f '{{range .Mounts}}{{if eq .Type "bind"}}{{println .Source}}{{end}}{{end}}' $ids 2>/dev/null; } |
    grep '^/.' | grep -vE '^/(proc|sys|dev|run|var/run)(/|$)' | sort -u | head -n 200 |
    while IFS= read -r p; do
      timeout 10 find "$p" -maxdepth 3 -type f -size -500 \( -name '*.y*ml' -o -name '*.conf' -o -name '*.cfg' -o -name '*.ini' -o -name '*.toml' -o -name '*.json' -o -name '*.env' -o -name '.env' -o -name 'Caddyfile*' \) 2>/dev/null | head -n 500
    done | sort -u | head -n 3000 >"$W/dk.files"
  while IFS='|' read -r id name img _ proj _; do
    esc=$(printf '%s' "$name" | sed 's/[.]/[.]/g')
    pat="(^|[^A-Za-z0-9_.-])$esc([^A-Za-z0-9_.-]|\$)"
    ref=$(grep -v "^$id|" "$W/dk.use" | awk -F'|' -v P="$pat" -v I="$id" '{x=$0; sub(/^[^|]*[|][^|]*[|]/,"",x); if (x ~ P || index(x,"container:" I)) {print "container:" $2; exit}}')
    if [ -z "$ref" ] && [ -s "$W/dk.files" ]; then
      ref=$(tr '\n' '\0' <"$W/dk.files" | xargs -0 grep -HE -- "$pat" 2>/dev/null | grep -vE '^[^:]*:[[:space:]]*(#|;|//)' | head -n 1 | cut -d: -f1 | awk -F/ '{print (NF>1?$(NF-1) "/":"") $NF}')
    fi
    [ -n "$ref" ] || ref=$(awk -F'|' -v I="$id" '$1==I{split($2,p," "); if (p[1]!="") print "poort:" p[1]; else if ($3=="true") print "traefik:"; exit}' "$W/dk.port")
    printf '%s|%s|%s|%s|%s\n' "$id" "$name" "$img" "$proj" "$(printf '%s' "$ref" | tr -d '|;\n')" >>"$W/dk.rest"
  done <"$W/dk.orphan"
}
dk_drop() { # only remove leftover containers: names, or * for everything that occurs nowhere any more
  phase "restcontainers"
  have docker || finish uptodate "geen restcontainers om weg te halen"
  dk_ready || finish failed "Docker reageert niet, niets weggehaald"
  dk_scan
  : >"$W/dk.orphan"
  dk_skip_built
  dk_rest
  rm -f "$W/warn"     # how things stand follows at the end
  [ "$RESTC" = '*' ] && RESTC=$(awk -F'|' '$5==""{print $2}' "$W/dk.rest" | tr '\n' ',')
  n=0 miss=""
  mkdir -p "$D/containers"; chmod 700 "$D/containers"
  set -f
  for c in $(printf '%s' "$RESTC" | tr , ' '); do
    id=$(awk -F'|' -v N="$c" '$2==N{print $1; exit}' "$W/dk.rest")
    [ -n "$id" ] || { miss=1; warn "container $c hoort weer bij een compose-bestand of is al weg, overgeslagen"; continue; }
    f="$D/containers/$c-$(date +%Y%m%d-%H%M%S).json"
    (umask 077; docker inspect "$id" >"$f" 2>/dev/null)
    [ -s "$f" ] || { miss=1; warn "instellingen van container $c niet te bewaren, daarom blijft hij staan"; continue; }
    changed
    if docker stop "$id" </dev/null >/dev/null && docker rm "$id" </dev/null >/dev/null; then
      n=$((n + 1)); log "container $c weggehaald, instellingen bewaard in $f"
    else miss=1; warn "container $c is niet weg te halen, zie het log"; fi
  done
  set +f
  docker_check
  [ -s "$W/warn" ] && { grep -v 'hoort bij project' "$W/warn" >"$W/warn.new"; mv -f "$W/warn.new" "$W/warn"; }
  [ -z "$miss" ] || [ $n -gt 0 ] || finish failed "geen restcontainers weggehaald, zie LET OP"
  [ $n -gt 0 ] || finish uptodate "geen restcontainers om weg te halen"
  [ $n = 1 ] && n="1 restcontainer weggehaald" || n="$n restcontainers weggehaald"
  finish ok "$n"
}
docker_check() {
  dk_scan
  : >"$W/dk.orphan"
  dk_skip_built
  dk_rest
  set_s dkrest "$(cut -d'|' -f2- "$W/dk.rest" | head -n 40 | tr '\n' ';')"
  unknown=0 DK_NEW="" DK_SOLO=""
  while IFS='|' read -r _ name img iid _; do
    dk_local "$iid" && continue
    dk_newer "$img" "$iid"
    case $? in
      0) N_DOCKER=$((N_DOCKER + 1)); DK_NEW="$DK_NEW$name "; log "nieuwe image: $name ($img)" ;;
      2) unknown=$((unknown + 1)) ;;
    esac
  done <"$W/dk.todo"
  while IFS='|' read -r _ name img iid _; do      # started with 'docker run': do report, cannot come along
    dk_local "$iid" && continue
    dk_newer "$img" "$iid"
    case $? in 0) DK_SOLO="$DK_SOLO$name " ;; 2) unknown=$((unknown + 1)) ;; esac
  done <"$W/dk.solo"
  set_s dkn "$(grep -c . "$W/dk")"
  set_s dknew "$DK_NEW"
  set_s dksolo "$DK_SOLO"
  set_s dkunk "$unknown"
  if [ "$unknown" -gt 0 ]; then
    UNKNOWN=1
    log "van $unknown container(s) is vooraf niet te zien of er een nieuwe image is"
  fi
}

# Runs compose for the project in CP, CD, CF (files) and CE (env files).
# CF and CE are in reverse order, because every option is added at the front.
backwards() { printf '%s' "$1" | awk -F, '{for(i=NF;i>0;i--) printf "%s%s",$i,(i>1?",":"")}'; }
dcomp() {
  (
    cd "$CD" || exit 1
    set -f; old=$IFS; IFS=,
    for e in $CE; do set -- --env-file "$e" "$@"; done
    for f in $CF; do set -- -f "$f" "$@"; done
    IFS=$old
    $COMPOSE -p "$CP" --project-directory "$CD" "$@"
  ) </dev/null
}
dk_files_ok() {
  (
    cd "$CD" 2>/dev/null || exit 1
    set -f; IFS=,
    [ -n "$CF" ] || exit 1
    for f in $CF $CE; do [ -r "$f" ] || exit 1; done
  )
}
dk_up() { # options/services
  # shellcheck disable=SC2086
  dcomp up -d --no-deps --no-build $NOPULL $SCALE "$@"
}
dk_ids() { # project service
  docker ps -aq --filter "label=com.docker.compose.project=$1" --filter "label=com.docker.compose.service=$2" --filter "label=com.docker.compose.oneoff=False" 2>/dev/null
}
dk_scale() { # project "services": sets SCALE, otherwise compose goes back to the number in the file
  SCALE=""
  for s in $2; do
    n=$(dk_ids "$1" "$s" | grep -c .)
    [ "$n" -gt 1 ] && SCALE="$SCALE --scale $s=$n"
  done
  return 0
}
# Without a health check the key is not there at all, and asking for .State.Health then gives an error and not a single line
dk_state() { # container ids: how each one is doing
  docker inspect -f '{{.Id}}|{{.State.Status}}|{{.RestartCount}}|{{with index .State "Health"}}{{.Status}}{{end}}' "$@" 2>/dev/null
}
dk_sick() { # project "services": the ones that already did not work before the update
  for s in $2; do
    # shellcheck disable=SC2046
    dk_state $(dk_ids "$1" "$s") | awk -F'|' 'NR==FNR {n[$1]=$3; next} $2!="running" || $4=="unhealthy" || ($1 in n) && $3+0>n[$1]+0 {f=1}
      END{exit !f}' "$W/dk.was" - && printf '%s ' "$s"
  done
}
dk_healthy() { # project "services": waits until everything runs and keeps running
  good=0 bad=0 rc0="" SLOW=""
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36; do
    sleep "$SETTLE"
    : >"$W/dk.st"
    for s in $2; do
      ids=$(dk_ids "$1" "$s")
      if [ -n "$ids" ]; then
        # shellcheck disable=SC2086
        docker inspect -f '{{.State.Status}}|{{.RestartCount}}|{{with index .State "Health"}}{{.Status}}{{end}}' $ids >>"$W/dk.st" 2>/dev/null
      else echo 'weg|0|' >>"$W/dk.st"; fi
    done
    grep -q '|unhealthy$' "$W/dk.st" && return 1
    # Starting again once is fine (the database was not there yet), restarting over and over is not
    rcs=$(awk -F'|' '{n+=$2} END{print n+0}' "$W/dk.st"); [ -n "$rc0" ] || rc0=$rcs
    if grep -qv '^running|' "$W/dk.st" || [ "$rcs" != "$rc0" ]; then
      rc0=$rcs; good=0; bad=$((bad + 1))
      [ $bad -ge 6 ] && return 1
    elif grep -q '|starting$' "$W/dk.st"; then good=0
    else
      good=$((good + 1))
      [ $good -ge 3 ] && { [ "$rcs" = 0 ] || [ $good -ge 9 ]; } && return 0
    fi
  done
  [ $good -gt 0 ] || [ $bad -lt 3 ] || return 1
  SLOW=1
  return 0
}
dk_running() { # are all containers from dk.rows still running, so was nothing replaced?
  # shellcheck disable=SC2046
  docker inspect -f '{{.State.Status}}' $(cut -d'|' -f1 "$W/dk.rows") >"$W/dk.st" 2>/dev/null || return 1
  [ -s "$W/dk.st" ] && ! grep -qv '^running' "$W/dk.st"
}
# Compose runs as root, so whoever may write in its files is root as soon as we create the containers again. Somebody with rights here can do
# that anyway, but for another ordinary user the project has to be what it was when the containers were made.
dk_other() { # who that is, or nothing
  (set -f; IFS=,
    for p in $CF $CE .env; do
      case $p in /*) ;; *) p=$CD/$p ;; esac
      for f in "$p" "$(readlink -f "$p" 2>/dev/null)"; do      # behind a link the folders are others
        while [ -n "$f" ]; do      # the folders above it too: whoever owns one can put another in its place
          ls -ldnL "$f" 2>/dev/null
          case $f in */*) f=${f%/*} ;; *) f="" ;; esac
        done
      done
    done) | awk 'substr($1,9,1)=="w" && substr($1,10,1) !~ /[tT]/ {print "-"} {print $3}' | sort -u | while read -r u; do
    [ "$u" != - ] || { echo "iedereen mag erin schrijven"; continue; }
    u=$(awk -F: -v U="$u" '$3==U && U!=0 {print $1; exit}' "$R/etc/passwd" 2>/dev/null)
    [ -n "$u" ] || continue       # nobody can sign in with that number
    id -Gn "$u" 2>/dev/null </dev/null | tr ' ' '\n' | grep -qxE 'root|docker|sudo|wheel|admin|lxd|incus-admin' && continue
    cat "$R/etc/sudoers" "$R"/etc/sudoers.d/* 2>/dev/null </dev/null | awk -v U="$u" '$1==U {f=1} END {exit !f}' && continue
    echo "$u"
  done | head -n 1
}
dk_same() { # services: does Compose leave the running containers as they are, with the image they have now?
  if ! $COMPOSE --help 2>/dev/null </dev/null | grep -q -- '--dry-run'; then
    for s in $1; do
      want=$(awk -F'|' -v P="$CP" -v S="$s" '$5==P && $6==S && tolower($15)!="true" {print $10; exit}' "$W/dk")
      # with every profile, otherwise Compose does not know a service that has one
      now=$({ dcomp --profile '*' config --hash "$s" || dcomp config --hash "$s"; } 2>/dev/null | awk -v S="$s" '$1==S {print $NF; exit}')
      [ "$want" = "$now" ] || return 1
    done
    return 0
  fi
  # 'config --hash' knows nothing of the containers, so with network_mode or volumes_from it differs from what they were made with.
  # What a provider is gets started even when only trying, as root
  dcomp --profile '*' config >"$W/dk.full" 2>/dev/null || return 1
  ! grep -qE '^ +"?provider"?:' "$W/dk.full" || return 1
  for s in $1; do
    awk -F'|' -v OFS='|' -v P="$CP" -v S="$s" '$5==P && $6==S && tolower($15)!="true" {print $3, $4; exit}' "$W/dk" >"$W/dk.one"
    IFS='|' read -r img iid <"$W/dk.one" || return 1
    new=$(docker image inspect -f '{{.Id}}' "$img" 2>/dev/null)
    docker tag "$iid" "$img" || return 1
    dk_scale "$CP" "$s"
    # shellcheck disable=SC2086
    dcomp --dry-run up -d --no-deps --no-build $NOPULL $SCALE "$s" >"$W/dk.dry" 2>&1; rc=$?
    [ -z "$new" ] || docker tag "$new" "$img"
    # Every line has to say that it runs already; a network or volume that would be made again says something else
    [ $rc = 0 ] && awk '/DRY-RUN/ {if (/ Running *$/) n++; else f=1} /^ *[?]/ {f=1} END {exit !(n && !f)}' "$W/dk.dry" ||
      { log "Docker-project '$CP', wat Compose met '$s' zou doen: $(grep -v ' Running *$' "$W/dk.dry" | head -n 3 | tr '\n' ' ')"; return 1; }
  done
}
dk_refuse() { # services
  warn "Docker-project '$CP': een gewone gebruiker ($other) kan het compose-bestand aanpassen en het is niet meer hetzelfde als toen de containers zijn gemaakt, daarom niet bijgewerkt. Kijk het na en voer daar docker compose up -d uit: $1"
}
dk_project() { # line from dk.groups
  dk_context "$1"
  printf '%s\n' "$1" >"$W/dk.row"
  awk -F'|' 'NR==FNR {k=$5 FS $7 FS $8 FS $9; next} $5 FS $7 FS $8 FS $9==k' "$W/dk.row" "$W/dk.changed" >"$W/dk.rows"
  svcs=$(cut -d'|' -f6 "$W/dk.rows" | sort -u | tr '\n' ' ')
  svcs=${svcs% }
  if ! dk_files_ok; then
    warn "Docker-project '$CP': compose-bestand staat niet op deze machine (bijv. Portainer), werk het daar bij: $svcs"
    return
  fi
  if ! dcomp config -q >"$W/dk.cfg" 2>&1; then
    warn "Docker-project '$CP': compose-bestand is ongeldig: $(tail -n 1 "$W/dk.cfg")"
    return
  fi
  other=$(dk_other)
  if [ -n "$other" ]; then
    # What shares the network of these is made again as well, see the end of docker_update
    along=$(awk -F'|' 'FILENAME==ARGV[1] {g[$1]=1; g[$2]=1; k=$5 FS $7 FS $8 FS $9; next}
      $5 FS $7 FS $8 FS $9==k && $16 ~ /^container:/ && substr($16,11) in g {print $6}' "$W/dk.rows" "$W/dk" | sort -u | tr '\n' ' ')
    dk_same "$svcs $along" || { dk_refuse "$svcs"; return; }
  elif grep -qi 'variable is not set' "$W/dk.cfg" && ! dk_same "$svcs"; then      # empty is fine, as long as the settings equal those of the running container
    warn "Docker-project '$CP': variabelen ontbreken in het compose-bestand, daarom niet opnieuw aangemaakt: $svcs"
    return
  fi
  changed
  log "Docker-project '$CP': $svcs"
  while IFS='|' read -r _ _ img iid _; do
    t=${iid#sha256:}; docker tag "$iid" "$KEEP:$(printf '%.12s' "$t")"
  done <"$W/dk.rows"
  # What already did not work says nothing about the new version, and may not send the rest back
  sick=$(dk_sick "$CP" "$svcs"); fit=""
  for s in $svcs; do case " $sick" in *" $s "*) ;; *) fit="$fit$s " ;; esac; done
  [ -z "$sick" ] || warn "Docker-project '$CP': werkte voor de update al niet goed: ${sick% }"
  dk_scale "$CP" "$svcs"
  # shellcheck disable=SC2086
  dk_up $svcs >"$W/dk.up" 2>&1; rc=$?
  cat "$W/dk.up"
  if [ $rc != 0 ] && dk_running; then     # compose refused: no verdict on the new version
    while IFS='|' read -r _ _ img iid _; do docker tag "$iid" "$img"; done <"$W/dk.rows"
    warn "Docker-project '$CP' niet bijgewerkt, alles draait nog op de vorige versie. Compose meldt: $(grep . "$W/dk.up" | tail -n 1)"
    return
  fi
  if [ $rc = 0 ] && dk_healthy "$CP" "$fit"; then
    N_DOCKER=$((N_DOCKER + $(echo "$svcs" | wc -w)))
    [ -n "$SLOW" ] && warn "Docker-project '$CP' is na 3 minuten nog aan het opstarten: $svcs"
    cat "$W/dk.rows" >>"$W/dk.gone"
    return
  fi
  log "nieuwe versie werkt niet, vorige images terugzetten"
  for s in $svcs; do dcomp logs --tail 15 --no-color "$s" 2>&1; done
  while IFS='|' read -r _ _ img iid _; do
    printf '%s|%s\n' "$img" "$(docker image inspect -f '{{.Id}}' "$img" 2>/dev/null)" >>"$D/docker-fout"
    docker image inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' "$img" 2>/dev/null </dev/null | awk -F@ -v I="$img" 'NF>1{print I "|" $NF}' >>"$D/docker-fout"
    docker tag "$iid" "$img"
  done <"$W/dk.rows"
  cat "$W/dk.rows" >>"$W/dk.gone"
  # shellcheck disable=SC2086
  if dk_up $svcs && dk_healthy "$CP" "$fit"; then
    warn "Docker-project '$CP': nieuwe versie startte niet goed, vorige versie draait weer: $svcs"
  else
    set_s health bad
    warn "Docker-project '$CP' werkt niet na de update, ook niet met de vorige versie: $svcs"
  fi
}
docker_update() {
  dk_scan
  dk_skip_built
  [ -s "$W/dk.swarm" ] && warn "Docker Swarm-services worden niet bijgewerkt: $(sort -u "$W/dk.swarm" | head -n 5 | tr '\n' ' ')"
  [ -s "$W/dk.todo" ] || [ -s "$W/dk.solo" ] || return 0
  phase "Docker-images ophalen"
  # shellcheck disable=SC2046
  dk_state $(cut -d'|' -f1 "$W/dk") >"$W/dk.was"
  room=$(free_mb "$(docker info -f '{{.DockerRootDir}}' 2>/dev/null)")
  if [ "${room:-9999}" -lt 2048 ]; then
    warn "Docker overgeslagen: nog maar $room MB vrij voor nieuwe images"
    return 0
  fi
  rm -f "$D/docker-bad"       # up to 5.15 good versions ended up in here too
  touch "$D/docker-fout"
  awk -F'|' '{print $3 "|" $4}' "$W/dk.todo" "$W/dk.solo" | sort -u >"$W/dk.img"
  pulled=" "
  while IFS='|' read -r img iid; do
    case $pulled in *" $img "*) continue ;; esac
    pulled="$pulled$img "
    room=$(free_mb "$(docker info -f '{{.DockerRootDir}}' 2>/dev/null)")
    if [ "${room:-9999}" -lt 2048 ]; then
      warn "nog maar $room MB vrij, de overige Docker-images volgen als er weer ruimte is"
      break
    fi
    if dk_local "$iid"; then log "zelf gebouwd, overgeslagen: $img"; continue; fi
    if ! timeout 1800 docker pull -q "$img" </dev/null >"$W/dk.out" 2>&1; then
      cat "$W/dk.out"
      if grep -qi 'toomanyrequests\|rate limit' "$W/dk.out"; then
        warn "limiet van het Docker-register bereikt, de overige images volgen een volgende keer"
        break
      fi
      warn "Docker-image niet opgehaald: $img: $(tail -n 1 "$W/dk.out")"
    fi
  done <"$W/dk.img"

  : >"$W/dk.changed"; : >"$W/dk.gone"
  while IFS= read -r row; do
    img=$(printf '%s' "$row" | cut -d'|' -f3); iid=$(printf '%s' "$row" | cut -d'|' -f4)
    new=$(docker image inspect -f '{{.Id}}' "$img" 2>/dev/null)
    [ -n "$new" ] && [ "$new" != "$iid" ] || continue
    if grep -qxF "$img|$new" "$D/docker-fout"; then
      docker tag "$iid" "$img"
      warn "Docker-image $img: deze versie startte eerder niet goed, wacht op een nieuwere"
      continue
    fi
    printf '%s\n' "$row" >>"$W/dk.changed"
  done <"$W/dk.todo"
  solo=""
  while IFS='|' read -r _ name img iid _; do
    new=$(docker image inspect -f '{{.Id}}' "$img" 2>/dev/null)
    [ -n "$new" ] && [ "$new" != "$iid" ] && solo="$solo$name "
  done <"$W/dk.solo"
  [ -n "$solo" ] && warn "met 'docker run' gestart, nieuwe image staat klaar maar container zelf opnieuw aanmaken: $solo"

  [ -s "$W/dk.changed" ] || return 0
  if [ -z "$COMPOSE" ]; then
    warn "docker compose ontbreekt, containers niet bijgewerkt"
    return 0
  fi
  before_cmd
  NOPULL="" SCALE=""
  $COMPOSE up --help 2>/dev/null </dev/null | grep -q -- '--pull' && NOPULL="--pull never"
  if [ "$AUTOREMOVE" = 1 ]; then     # the spare images of the previous time
    for t in $(docker images --format '{{.Repository}}:{{.Tag}}' "$KEEP" 2>/dev/null); do docker rmi "$t" >/dev/null 2>&1; done
  fi
  phase "Docker-containers bijwerken"
  dk_groups "$W/dk.changed" >"$W/dk.ctx"
  while IFS= read -r row; do dk_project "$row"; done <"$W/dk.ctx"

  # Containers that share the network of a renewed container (behind a VPN for example)
  # lose their connection and have to be recreated too
  dk_scan >/dev/null
  awk -F'|' 'NR==FNR {g[$1]=1; g[$2]=1; next}
    $16 ~ /^container:/ {r=substr($16,11); if (r in g) print}' "$W/dk.gone" "$W/dk" >"$W/dk.net"
  while IFS='|' read -r _ name _ _ CP svc CD files envs _; do
    CF=$(backwards "$files"); CE=$(backwards "$envs")
    log "$name deelt het netwerk van een vernieuwde container: opnieuw aanmaken"
    [ -z "$CP" ] || dk_scale "$CP" "$svc"
    other=""; [ -z "$CP" ] || other=$(dk_other)
    if [ -n "$other" ] && ! dk_same "$svc"; then set_s health bad; dk_refuse "$svc"; continue; fi
    if [ -z "$CP" ] || ! dk_files_ok || ! dk_up --force-recreate "$svc" || ! dk_healthy "$CP" "$svc"; then
      set_s health bad
      warn "Docker-container $name deelt het netwerk van een vernieuwde container en moet opnieuw worden aangemaakt"
    fi
  done <"$W/dk.net"
}

extras_check() {
  [ -z "$VIA" ] || return 0       # those come from other places than the sources of the packages
  dk=""
  app_step
  for x in docker snap flatpak; do
    has_extra $x || continue
    case $x in
      docker) dk_ready && docker_check; dk=1 ;;
      snap) snap_ok && N_SNAP=$(snap_pending | grep -c .) ;;
      flatpak) have flatpak && for s in $(fp_scopes); do N_FLATPAK=$((N_FLATPAK + $(fp_pending "$s" | grep -c .))); done ;;
    esac
  done
  hint=""
  # Also when Docker does not come along: show what is ready
  if [ -z "$dk" ] && [ "$ROLE" != host ] && have docker && [ -n "$(docker ps -q 2>/dev/null)" ] && ! docker --version | grep -qi podman; then
    n0=$N_DOCKER u0=$UNKNOWN
    docker_check
    N_DOCKER=$n0 UNKNOWN=$u0
    [ -n "$DK_NEW" ] || [ "$unknown" -gt 0 ] && hint="$hint docker"
  fi
  has_extra snap || { snap_ok && [ -n "$(snap_pending)" ] && hint="$hint snap"; }
  has_extra flatpak || { have flatpak && [ -n "$(fp_scopes)" ] && hint="$hint flatpak"; }
  [ -n "$APPHINT" ] && hint="$hint apps"
  hint=$(echo $hint | tr ' ' ',')
  [ -n "$hint" ] && [ "$ROLE" != host ] && warn "ook aanwezig, maar gaat niet mee zonder --extras $hint"
  return 0
}
extras_update() {
  if [ "$SEC" = 1 ]; then         # security only: Docker, Snap and Flatpak do not say what that is
    [ -n "$EXTRAS" ] && log "alleen beveiliging: Docker, Snap en Flatpak wachten"
    return 0
  fi
  if has_extra snap && snap_ok; then snap_update; fi
  if has_extra flatpak && have flatpak; then flatpak_update; fi
  if has_extra docker && have docker; then
    if dk_ready; then
      docker_update
      n0=$N_DOCKER u0=$UNKNOWN
      docker_check >/dev/null 2>&1      # how things stand now
      N_DOCKER=$n0 UNKNOWN=$u0
    else warn "Docker reageert niet (of is Podman), containers niet bijgewerkt"; fi
  fi
}
extras_text() {
  [ "$N_DOCKER" -gt 0 ] && printf ', %s Docker' "$N_DOCKER"
  [ "$N_SNAP" -gt 0 ] && printf ', %s snap' "$N_SNAP"
  [ "$N_FLATPAK" -gt 0 ] && printf ', %s flatpak' "$N_FLATPAK"
  [ "$MODE" = check ] && [ "$N_APP" -gt 0 ] && if [ "$N_APP" = 1 ]; then printf ', 1 app'; else printf ', %s apps' "$N_APP"; fi
  return 0
}

# Images without a name, left behind when a newer version was pulled
prune_images() {
  [ "$ROLE" != host ] && have docker && ! docker --version 2>/dev/null | grep -qi podman && dk_ready || return 0
  # Docker leaves an image that a container still uses, so that one is not left behind
  docker ps -aq 2>/dev/null </dev/null | xargs docker inspect -f '{{.Image}}' >"$W/dk.inuse" 2>/dev/null
  n=$(docker images -q --no-trunc -f dangling=true 2>/dev/null </dev/null | sort -u | awk 'FILENAME==ARGV[1]{k[$0]=1;next} NF && !($0 in k){n++} END{print n+0}' "$W/dk.inuse" -)
  [ "$n" -gt 0 ] || return 0
  if [ "$PRUNE" != 1 ]; then warn "Docker: $n oude images kunnen weg, opruimen staat uit"
  elif [ "$MODE" = check ]; then set_s prune "$n"
  else changed; docker image prune -f </dev/null; fi
}
trim_disk() { # for a container the host does this itself, with pct fstrim
  [ "$TRIM" = 1 ] && [ "$ROLE" = vm ] && have fstrim || return 0
  log "vrije ruimte teruggeven aan de opslag"
  fstrim -av || log "fstrim lukt hier niet, dat is niet erg"
}

# ---------- apps: software that was put here next to the package manager ----------
# Containers made with a script of community-scripts.org carry an updater of their own: the ct script of that app. It is read
# first, because it tells which version is newest, how much memory a build needs and whether it can run without anyone there.
# A few apps have a better command of their own. $W/apps: name|installed|newest|state|kind|processors|memory
# States: new, same, look (no version to compare: once a week), pkgs (comes with the packages), self, ask, full, major, gone, off
APPH=$R/root
APPMAX=${PVU_APPMAX:-7200}
TICK=1; [ "$SETTLE" = 0 ] && TICK=.1
CSMAIN=https://raw.githubusercontent.com/community-scripts/ProxmoxVE/main
# Not a wget as well: what is looked up here is always on a machine that has curl, because its updater needs it
web() { curl -fsSL --proto '=https' --connect-timeout 10 --max-time "${2:-30}" "$1" 2>/dev/null </dev/null; }
gh_latest() { # owner/repo -> newest version, from the address GitHub sends us to: its API only answers 60 questions an hour
  curl -fsSI --proto '=https' --connect-timeout 10 --max-time 30 -o /dev/null -w '%{redirect_url}' "https://github.com/$1/releases/latest" 2>/dev/null </dev/null |
    sed -n 's|^https://github.com/.*/releases/tag/||p' | sed 's/%2[Ff]/\//g; s/%2[Bb]/+/g; s/%40/@/g'
}
gl_latest() { web "https://gitlab.com/api/v4/projects/$(printf '%s' "$1" | sed 's|/|%2F|g')/releases?per_page=1" | sed -n 's/.*"tag_name":"\([^"]*\)".*/\1/p' | head -n 1; }
cb_latest() { web "https://codeberg.org/api/v1/repos/$1/releases/latest" | sed -n 's/.*"tag_name":"\([^"]*\)".*/\1/p' | head -n 1; }
vnum() { printf '%s\n' "$1" | sed 's/^.*@//; s|^.*/||; s/^[^0-9]*//; s/[[:space:]]*$//'; }     # v1.2.3, n8n@1.2.3 and release/1.2.3 are 1.2.3
clean_word() { printf '%s' "$1" | tr -cd 'A-Za-z0-9.+_~:@ -' | cut -c1-60; }
app_row() { # name installed newest state kind [processors memory]
  printf '%s|%s|%s|%s|%s|%s|%s\n' "$(clean_word "$1")" "$(clean_word "$2")" "$(clean_word "$3")" "$4" "$5" "$6" "$7" >>"$W/apps"
}
app_cmp() { # name installed newest kind [processors memory]
  st=look; [ -n "$(vnum "$2")" ] && [ -n "$(vnum "$3")" ] && { st=new; [ "$(vnum "$2")" = "$(vnum "$3")" ] && st=same; }
  app_row "$1" "$2" "$3" $st "$4" "$5" "$6"
}

# --- the updater of community-scripts
cs_entry() { # sets CSN (name of the script), CSS (name of the app) and CSB (where it comes from)
  f=$R/usr/bin/update
  [ -f "$f" ] && grep -qiE 'community-scripts|tteck|ProxmoxVE' "$f" || return 1
  CSN=$(sed -n 's/^export UPDATE_SCRIPT_NAME="\([A-Za-z0-9._-]*\)".*/\1/p' "$f" | head -n 1)
  CSS=$(sed -n 's/^export SCRIPT_SLUG="\([A-Za-z0-9._-]*\)".*/\1/p' "$f" | head -n 1)
  CSB=$(sed -n 's/^export COMMUNITY_SCRIPTS_URL="\([^"]*\)".*/\1/p' "$f" | head -n 1)
  u=$(grep -oE 'https?://[^") ]+/ct/[A-Za-z0-9._-]+\.sh' "$f" | head -n 1)
  [ -n "$CSN" ] || { CSN=${u##*/}; CSN=${CSN%.sh}; }
  [ -n "$CSN" ] || CSN=$CSS
  [ -n "$CSB" ] || CSB=${u%/ct/*}
  case $CSB in
    *//git.community-scripts.org/*)       # that server is gone, the same files are at GitHub
      CSB=https://raw.githubusercontent.com/$(printf '%s' "${CSB#*//git.community-scripts.org/}" | sed -E 's,/raw/(branch|tag|commit)/,/,') ;;
    *tteck/Proxmox* | "") CSB=$CSMAIN ;;  # the project this came from has stopped
  esac
  CSB=${CSB%/}
  [ -n "$CSN" ]
}
cs_fetch() { # -> $W/app.sh
  : >"$W/app.sh"
  case $CSB in https://*) ;; *) return 1 ;; esac
  # Scripts get another name sometimes; a container keeps the one it was made with
  for b in "$CSB" "$CSMAIN"; do
    for n in "$CSN" "${CSN#alpine-}" "$(printf '%s' "$CSN" | sed -E 's/-v[0-9]+$//')" "$([ "$CSN" = pbs ] && echo proxmox-backup-server)"; do
      [ -n "$n" ] && web "$b/ct/$n.sh" >"$W/app.sh" && grep -q 'update_script' "$W/app.sh" || continue
      CSN=$n CSB=$b
      return 0
    done
  done
  return 1
}
cs_body() { # only the part that updates
  awk '/^(function +)?update_[a-z_]+ *\(\)|^function +update_/{on=1} /^start *$/{exit} on' "$W/app.sh"
}
cs_need() { # cpu or ram: Alpine comes first in the scripts that have both
  sed -n "s/^ *var_$1=\"\${var_$1:-\([0-9]*\)}\".*/\1/p" "$W/app.sh" | if is_alpine; then head -n 1; else tail -n 1; fi
}
cs_versions() { # -> $W/app.ver: name|installed|newest, of every part the script compares
  : >"$W/app.ver"
  grep -oE 'check_for_(gh|gl|codeberg)_release +"?[^" ]+"? +"?[^" ]+"?( +"[^"]*")?' "$W/body" | tr -d '"' | sort -u | while read -r c n r pin; do
    case $n$r in *'$'*) continue ;; esac
    s=$APPH/.$(printf '%s' "$n" | tr 'A-Z' 'a-z')
    [ -s "$s" ] || continue
    case $pin in         # the script holds this one at a version of its own choice
      '${'*:-*) pin="" ;;
      '$'*) v=$(printf '%s' "$pin" | tr -d '${}'); pin=$(sed -n "s/^ *$v=\"\([^\"\$]*\)\".*/\1/p" "$W/app.sh" | tail -n 1) ;;
      *[0-9]*) ;;
      *) pin="" ;;
    esac
    if [ -z "$pin" ]; then case $c in *_gh_*) pin=$(gh_latest "$r") ;; *_gl_*) pin=$(gl_latest "$r") ;; *) pin=$(cb_latest "$r") ;; esac; fi
    printf '%s|%s|%s\n' "$n" "$(head -n 1 "$s")" "$pin" >>"$W/app.ver"
  done
}
cs_find() {
  cs_entry || return 0
  case $CSN in pihole | iobroker | octoprint | adguard) grep -q "|$CSN\$" "$W/apps.own" && return 0 ;; pterodactyl-*) grep -q '|ptero\|wings' "$W/apps.own" && return 0 ;; esac
  if ! cs_fetch; then app_row "${CSS:-$CSN}" "" "" gone cs; return 0; fi
  cs_body >"$W/body"
  cpu=$(cs_need cpu); ram=$(cs_need ram); name=${CSS:-$CSN}
  if grep -qiE "built-in updater|(user|web) ?interface|provide an? update|no update function|updates itself|use the .* manager|create a new container|updated? via" "$W/body" &&
    ! grep -qE 'fetch_and_deploy|check_for_' "$W/body"; then app_row "$name" "" "" self cs; return 0; fi
  # Without any of this the script only updates packages, and that has been done already
  grep -vE '^ *(#|msg_|echo|header_info|check_container)' "$W/body" |
    grep -qE 'fetch_and_deploy|check_for_|curl|wget|pip3? |npm|npx|uv |git |setup_|docker|podman|composer|cargo|steamcmd|--update|upgrade_packages|tools upgrade|clp-update|dietpi-update|[a-z]-ctl |setcap|_FORCE=|dotnet |create_backup|\.sh( |$)' ||
    { app_row "$name" "" "" pkgs cs; return 0; }
  # A question without an answer for when nobody is there
  if ! grep -qE 'is_unattended|PHS_SILENT' "$W/body" && grep -qE '(^|[;&|[:space:]])read( -[a-z]+)* -[a-z]*p|whiptail|/dev/tty' "$W/body"; then app_row "$name" "" "" ask cs; return 0; fi
  cs_versions
  l=$(awk -F'|' -v OFS='|' 'function v(x){sub(/^.*@/,"",x); sub(/^.*\//,"",x); sub(/^[^0-9]*/,"",x); return x}
    $3!="" && v($2)!=v($3) {print $2, $3, "new"; f=1; exit} $3!="" && one=="" {one=$2 OFS $3 OFS "same"} END{if (!f && one!="") print one}' "$W/app.ver")
  [ -n "$l" ] || l="||look"
  st=${l##*|}; l=${l%|*}
  # Above 80% the updater refuses, whatever the size of the disk
  use=$(df -P "$R/" 2>/dev/null | awk 'NR==2{print $5+0}')
  [ "$st" != same ] && [ "${use:-0}" -gt 80 ] && st=full
  app_row "$name" "${l%%|*}" "${l#*|}" $st cs "$cpu" "$ram"
}
cs_run() {
  cs_entry && cs_fetch || { WHY=net; return 1; }
  mkdir -p "$W/bin"; printf '#!/bin/sh\nexit 0\n' >"$W/bin/clear"; chmod 755 "$W/bin/clear"
  # Nobody is there to answer: PHS_SILENT is how these scripts know. And they do not have to report anything about us.
  for try in 1 2 3; do
    WHY="" SAID=""
    app_exec env -u APT_LISTCHANGES_FRONTEND PATH="$W/bin:$PATH" TERM=dumb LC_ALL=C.UTF-8 PHS_SILENT=1 DIAGNOSTICS=no SCRIPT_SLUG="${CSS:-$CSN}" UPDATE_SCRIPT_NAME="$CSN" \
      COMMUNITY_SCRIPTS_URL="$CSB" bash -c "$(cat "$W/app.sh")"; rc=$?
    # The script fetches its own functions first. Without those it does nothing at all, and says that all went well
    grep -qE ' (start|variables|catch_errors|color|header_info|msg_[a-z]+|check_container_[a-z]+): command not found' "$W/out" || return $rc
    WHY=net SAID="de functies van community-scripts waren niet op te halen"
    grep -q ' start: command not found' "$W/out" || return 1       # it did begin: only from a clean state again
    [ $try = 3 ] || { log "$SAID, zo nog een keer"; sleep $((LOCKWAIT * try * 2)); }
  done
  return 1
}

# --- apps with a command of their own
adguard_bin() { for x in "$R/opt/AdGuardHome/AdGuardHome" "$R/usr/local/AdGuardHome/AdGuardHome"; do [ -x "$x" ] && { echo "$x"; return 0; }; done; return 1; }
adguard_find() { b=$(adguard_bin) && app_cmp adguard "$("$b" --version 2>/dev/null </dev/null | grep -oE 'v[0-9]+\.[0-9][^ ,]*' | head -n 1)" "$(gh_latest AdguardTeam/AdGuardHome)" adguard; }
adguard_run() { app_exec "$(adguard_bin)" --no-check-update --update; }

pihole_find() {
  have pihole && [ -d "$R/etc/pihole" ] || return 1
  app_quiet pihole updatechecker
  l=$(tmo pihole -v 2>/dev/null </dev/null | sed -nE 's/.*[Vv]ersion is (v[0-9][^ ]*) \(Latest: (v[0-9][^ )]*)\).*/\1|\2/p' | awk -F'|' 'NR==1{f=$0} $1!=$2{print; g=1; exit} END{if(!g && f!="") print f}')
  app_cmp pihole "${l%%|*}" "${l#*|}" pihole
}
pihole_run() { app_exec env TERM=dumb pihole -up; }

limit() { # SECONDS COMMAND: and not a minute longer, also when it does not listen
  if timeout -k 1 5 true 2>/dev/null; then timeout -k 60 "$@"; else timeout "$@"; fi
}
tmo() { if have timeout; then limit "${TMO:-300}" "$@"; else "$@"; fi; }      # looking never takes this long
ib() { if grep -qs 'allow-root' "$R/opt/iobroker/iobroker" "$R"/opt/iobroker/node_modules/iobroker.js-controller/build/*/lib/setup.js "$R/usr/bin/iobroker"; then tmo iobroker "$@" --allow-root; else tmo iobroker "$@"; fi; }
iobroker_find() {
  have iobroker && [ -d "$R/opt/iobroker/iobroker-data" ] || return 1
  app_quiet ib update
  ib update --updatable 2>/dev/null </dev/null | sed -nE 's/^ *(Adapter|Controller) +"([^"]+)" *: *([0-9][^ ,]*) *, installed +([0-9][^ ]*).*[Uu]pdat.*/\2|\4|\3/p' >"$W/ib"
  if [ ! -s "$W/ib" ]; then v=$(ib version 2>/dev/null </dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | tail -n 1); app_row iobroker "$v" "$v" same iobroker; return 0; fi
  while IFS='|' read -r n a b; do app_cmp "iobroker.${n#iobroker.}" "$a" "$b" iobroker; done <"$W/ib"
}
iobroker_run() {
  [ -n "$APPDID_ib" ] && return 0       # one command updates every part
  APPDID_ib=1
  app_exec sh -c "$(ib_sh)"
}
ib_sh() { # the parts first, and the core only while everything stands still
  r=""; grep -qs 'allow-root' "$R/opt/iobroker/iobroker" "$R"/opt/iobroker/node_modules/iobroker.js-controller/build/*/lib/setup.js "$R/usr/bin/iobroker" && r=" --allow-root"
  [ "$CURE" = other ] && have curl && echo "iobroker fix$r || true"
  # Each one by name: what is held or has to wait stays as it is
  sed -nE 's/^iobroker[.]([A-Za-z0-9._-]+)[|].*/\1/p' "$W/todo" | grep -vx js-controller | while read -r x; do echo "iobroker upgrade $x --yes$r || exit 1"; done
  grep -q '^iobroker[.]js-controller|' "$W/todo" && printf 'iobroker stop%s || true\niobroker upgrade self --yes%s; rc=$?\niobroker start%s\nexit $rc\n' "$r" "$r" "$r"
}

octo_pip() { for x in "$R/opt/octoprint/bin/pip" "$R/opt/octopi/oprint/bin/pip" "$R"/home/*/oprint/bin/pip "$R"/home/*/OctoPrint/venv/bin/pip "$R/root/OctoPrint/venv/bin/pip"; do [ -x "$x" ] && { echo "$x"; return 0; }; done; return 1; }
octo_user() { # sets p and u: the owner of the folder runs it, never root. Anybody may put a file in their own home
  p=$(octo_pip) || return 1
  case ${p#"$R"} in
    /home/*) x=${p#"$R/home/"}; u=$(stat -c %U "$R/home/${x%%/*}" 2>/dev/null); [ -n "$u" ] || return 1 ;;
    *) u=$(stat -c %U "$p" 2>/dev/null) ;;
  esac
  case ${u:-root} in root | "$(id -un)") u=""; return 0 ;; esac
  have runuser
}
octoprint_find() {
  octo_user || return 1
  app_cmp octoprint "$(tmo ${u:+runuser -u "$u" --} "$p" show octoprint 2>/dev/null </dev/null | sed -n 's/^Version: *//p')" "$(web https://pypi.org/pypi/OctoPrint/json 60 | grep -oE '"version": *"[^"]+"' | tail -n 1 | cut -d'"' -f4)" octoprint
}
octo_busy() { # its log tells what the printer is doing
  for x in "$R"/root/.octoprint/logs "$R"/home/*/.octoprint/logs "$R"/opt/octoprint/.octoprint/logs; do
    l=$(for y in "$x"/octoprint.log.20* "$x/octoprint.log"; do [ -f "$y" ] && cat "$y"; done 2>/dev/null | grep -a 'Changing monitoring state from' | tail -n 1)
    printf '%s' "$l" | grep -qE "to ['\"](Printing|Starting|Paus|Resuming|Cancelling|Finishing|Transferring)" && return 0
  done
  return 1
}
octoprint_run() {
  octo_busy && { WHY=busy SAID="er wordt nog geprint"; return 1; }
  octo_user || { SAID="de eigenaar van de map is niet te bepalen"; return 1; }
  if [ -n "$u" ]; then app_exec runuser -u "$u" -- env HOME="$(getent passwd "$u" | cut -d: -f6)" "$p" install --disable-pip-version-check --upgrade octoprint
  else app_exec "$p" install --disable-pip-version-check --upgrade octoprint; fi || return 1
  for x in octoprint OctoPrint; do have systemctl && systemctl is-enabled --quiet "$x" 2>/dev/null && { systemctl restart "$x"; break; }; done
  return 0
}

ptero_dir() { for x in /var/www/pterodactyl /opt/pterodactyl-panel /var/www/panel; do [ -f "$R$x/artisan" ] && grep -qs pterodactyl "$R$x/composer.json" && { echo "$R$x"; return 0; }; done; return 1; }
ptero_find() {
  d=$(ptero_dir) || return 1
  v=$(sed -n "s/.*'version' *=> *'\([0-9][^']*\)'.*/\1/p" "$d/config/app.php" | head -n 1)
  l=$(web https://github.com/pterodactyl/panel/releases.atom | grep -oE '/releases/tag/v[0-9][0-9.]*"' | grep -oE '[0-9][0-9.]*' | sort -Vr)
  m=$(printf '%s\n' "$l" | grep "^${v%%.*}\." | head -n 1); [ -n "$m" ] || m=$v
  # From one major version to the next takes their guide: unpacking one over the other leaves the panel offline
  t=$(printf '%s\n' "$l" | head -n 1)
  [ -n "$v" ] && [ -n "$t" ] && [ "${t%%.*}" != "${v%%.*}" ] && [ "$v" = "$m" ] && { app_row pterodactyl "$v" "$t" major ptero; return 0; }
  app_cmp pterodactyl "$v" "$m" ptero
}
ptero_run() { # newest
  d=$(ptero_dir); u=$(stat -c %U "$d/public" 2>/dev/null); g=$(stat -c %G "$d/public" 2>/dev/null)
  app_exec env COMPOSER_ALLOW_SUPERUSER=1 sh -c 'cd "$1" && php artisan p:upgrade --no-interaction --user="$2" --group="$3" --release="$4"; rc=$?; php artisan up; exit $rc' sh "$d" "${u:-www-data}" "${g:-www-data}" "$1"
}
wings_find() { [ -x "$R/usr/local/bin/wings" ] && app_cmp wings "$("$R/usr/local/bin/wings" --version 2>/dev/null </dev/null | grep -oE 'v?[0-9]+\.[0-9]+\.[0-9]+' | head -n 1)" "$(gh_latest pterodactyl/wings)" wings; }
wings_run() { # newest
  case $(uname -m) in x86_64) a=amd64 ;; aarch64) a=arm64 ;; *) SAID="geen versie voor deze processor"; return 1 ;; esac
  u=https://github.com/pterodactyl/wings/releases/download/v$(vnum "$1") n=wings_linux_$a
  web "$u/$n" 900 >"$W/$n" && web "$u/checksums.txt" >"$W/sums" || { WHY=net; SAID="niet te downloaden"; return 1; }
  s=$(sha256sum "$W/$n" | cut -d' ' -f1)
  grep -q "^$s  *[*]\{0,1\}$n\$" "$W/sums" || { WHY=net; SAID="download klopt niet met de controlesom"; return 1; }
  chmod 755 "$W/$n" && "$W/$n" --version >/dev/null 2>&1 </dev/null || { SAID="de nieuwe versie start hier niet"; return 1; }
  cp "$W/$n" "$R/usr/local/bin/.wings.new" && chmod 755 "$R/usr/local/bin/.wings.new" && mv -f "$R/usr/local/bin/.wings.new" "$R/usr/local/bin/wings" || return 1
  have systemctl && systemctl restart wings      # the game servers themselves run on
}

# UniFi is an ordinary package, but it asks whether there is a backup and stops when nobody answers: so it waits for the safety net
unifi_find() {
  have dpkg-query || return 1
  v=$(dpkg-query -W -f='${db:Status-Abbrev}|${Version}\n' unifi 2>/dev/null | sed -n 's/^.i[^|]*|//p'); [ -n "$v" ] || return 1
  # shellcheck disable=SC2086
  app_cmp unifi "$v" "$(apt-cache $LISTO policy unifi 2>/dev/null | sed -n 's/^ *Candidate: *//p')" unifi
}
unifi_run() {
  have debconf-set-selections && echo 'unifi unifi/has_backup boolean true' | debconf-set-selections
  sim install --only-upgrade unifi && guard 0 || { SAID="apt wil daarvoor iets verwijderen: ${BAD:-$REMV pakketten}"; return 1; }
  apt_run install --only-upgrade unifi && healthy_dpkg
}

# WordPress with its own command line tool; without that it updates itself, or on the page
wp() { u=$(stat -c %U "$WPD/wp-config.php" 2>/dev/null); [ "${u:-root}" != root ] || u=$(stat -c %U "$WPD/wp-includes/version.php" 2>/dev/null)
  if [ "${u:-root}" != root ] && have runuser; then tmo runuser -u "$u" -- env HOME=/nonexistent wp --path="$WPD" "$@"; else tmo wp --allow-root --skip-plugins --skip-themes --path="$WPD" "$@"; fi; }
wordpress_find() {
  have wp || return 1
  for x in /var/www/html/wordpress /var/www/html /var/www/wordpress; do [ -f "$R$x/wp-includes/version.php" ] && { WPD=$R$x; break; }; done
  [ -n "$WPD" ] || return 1
  v=$(sed -n "s/^\$wp_version *= *'\([^']*\)'.*/\1/p" "$WPD/wp-includes/version.php")
  n=$(wp core check-update --field=version 2>/dev/null </dev/null | grep -E '^[0-9.]+$' | sort -V | tail -n 1)
  app_cmp wordpress "$v" "${n:-$v}" wordpress
}
wordpress_run() { TMO=$APPMAX; app_exec wp core update && app_exec wp core update-db; }

# --- what they have in common
app_quiet() { if have timeout && [ "$1" != ib ]; then timeout 300 "$@"; else "$@"; fi >/dev/null 2>&1 </dev/null; }
app_exec() { # runs a command; what it says goes into the log while it runs, without colours. Afterwards also in $W/out
  : >"$W/app.on"; : >"$W/app.raw"; rm -f "$W/app.rc"
  pos=$(wc -c <"$W/log"); shown=0
  # Through a file and not a pipe: a program that an updater leaves running in the background would hold a pipe open forever
  {
    case $1 in wp) "$@" ;; *) if have timeout; then limit "$APPMAX" "$@"; else "$@"; fi ;; esac
    echo $? >"$W/app.rc"
  } >"$W/app.raw" 2>&1 </dev/null &
  ap=$!
  while [ ! -s "$W/app.rc" ] && kill -0 $ap 2>/dev/null; do sleep "$TICK"; app_say; done
  wait $ap 2>/dev/null
  app_say
  rm -f "$W/app.on"
  tail -c +$((pos + 1)) "$W/log" >"$W/out"
  return "$(cat "$W/app.rc" 2>/dev/null || echo 1)"
}
app_say() { # what came in since the last time
  size=$(wc -c <"$W/app.raw"); size=$((size))
  [ "$size" -gt "$shown" ] || return 0
  tail -c +$((shown + 1)) "$W/app.raw" | head -c $((size - shown)) |
    awk '{sub(/\r+$/,""); sub(/^.*\r/,""); gsub(/\033\[[0-9;?]*[A-Za-z]/,""); gsub(/[\001-\010\013-\037]/,""); sub(/[ \t]+$/,"")} $0!="" && $0!=was {print substr($0,1,500)} {was=$0}'
  shown=$size
}
app_find() { # -> $W/apps
  : >"$W/apps"
  [ "$ROLE" != host ] || return 0
  for x in adguard pihole iobroker octoprint ptero wings unifi wordpress; do ${x}_find; done
  cut -d'|' -f5 "$W/apps" | sed 's/^/|/' >"$W/apps.own"
  if have curl; then cs_find; elif cs_entry; then app_row "${CSS:-$CSN}" "" "" gone cs; fi
  # What is on hold in the settings stays as it is, apps too
  if [ -n "$APPOFF" ]; then
    printf '%s\n' "$APPOFF" | tr , '\n' >"$W/app.off"
    awk -F'|' -v OFS='|' 'FILENAME==ARGV[1]{if (sub(/[%*]$/,"",$1)) p[$1]=1; else h[$1]=1; next}      # a name that ends in % is a beginning
      {off=($1 in h); for (x in p) if (index($1,x)==1) off=1; if (off) $4="off"; print}' "$W/app.off" "$W/apps" >"$W/apps.new" && mv -f "$W/apps.new" "$W/apps"
  fi
  return 0
}
app_due() { # no version to compare with: let the updater itself look once a week
  t=$(awk -v N="$1" '$1==N{t=$2} END{print t+0}' "$D/app.last" 2>/dev/null)
  [ $(($(date +%s) - ${t:-0})) -gt 561600 ]
}
app_todo() { # -> $W/todo: what a run would do; ONLY limits it
  while IFS='|' read -r n a b st k cpu ram; do
    case $st in new) ;; look) app_due "$n" || continue; b='?' ;; *) continue ;; esac
    [ -n "$ONLY" ] && case ",$ONLY," in *",$n,"*) ;; *) continue ;; esac
    printf '%s|%s|%s|%s|%s|%s\n' "$n" "$a" "$b" "$k" "$cpu" "$ram"
  done <"$W/apps" >"$W/todo"
}
app_report() { # tells the run what is ready, and the reader what does not happen by itself
  app_find; app_todo
  N_APP=$(awk -F'|' '$3!="?"' "$W/todo" | grep -c .)
  set_s appr "$(awk -F'|' '{printf "%s%s|%s|%s|%s|%s", (NR>1?";":""), $1, $2, $3, $5, $6}' "$W/todo" | head -c 4000)"
  awk -F'|' '$3!="?"{print "app " $1 ": " $2 " -> " $3}' "$W/todo"
  while IFS='|' read -r n a b st k cpu ram; do
    case $st in
      self) warn "app $n gaat niet vanzelf: die werk je bij via de eigen interface" ;;
      ask) warn "app $n gaat niet vanzelf: de updater stelt vragen, geef zelf 'update' in deze machine" ;;
      gone) warn "app $n: de updater is niet op te halen bij community-scripts" ;;
      full) warn "app $n wacht: de schijf is voor meer dan 80% vol en dan weigert de updater, maak de schijf groter" ;;
      major) warn "app $n heeft een nieuwe hoofdversie ($b), die stap doe je met de handleiding van de maker" ;;
    esac
  done <"$W/apps"
  awk -F'|' '$3!="?"{print $1 "|" $2 "|" $3 "|0"}' "$W/todo" >>"$W/pkr"
}
app_step() { # during a check, and at the end of an update
  [ "$ROLE" != host ] || return 0
  if has_extra apps && [ "$SEC" != 1 ]; then app_report; return 0; fi
  if cs_entry || adguard_bin >/dev/null || octo_pip >/dev/null || ptero_dir >/dev/null || have pihole || have iobroker || [ -x "$R/usr/local/bin/wings" ]; then APPHINT=1; fi
}
app_marks() { # every place where a version is kept: file|contents
  for x in "$APPH"/.[a-z0-9]* "$R"/opt/*_version.txt; do
    [ -f "$x" ] && [ "$(wc -c <"$x")" -lt 100 ] && printf '%s|%s\n' "$x" "$(head -n 1 "$x" | tr -cd 'A-Za-z0-9.+_~:@ -')"
  done
}
app_web() { # which ports answer like a web page: port, one per line
  have curl || return 0
  head -n 12 "$D/ports.$1" 2>/dev/null | while read -r p; do
    case $(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://127.0.0.1:$p/" 2>/dev/null </dev/null) in 2?? | 3?? | 401 | 403 | 404) echo "$p" ;; esac
  done | sort -u
}
app_units() { # services that run now and also start by themselves
  if have systemctl; then
    systemctl list-units --type=service --state=running --plain --no-legend 2>/dev/null | awk '{print $1}' | grep -vE '^(pve-update|nightshift|user@|getty|serial-getty|console-getty|container-getty|apt-|systemd-)' | while read -r u; do
      systemctl is-enabled --quiet "$u" 2>/dev/null && echo "$u"
    done | sort -u
  elif have rc-status; then rc-status -a 2>/dev/null | awk '/\[ *started/{print $1}' | sort -u; fi
}
app_wake() { # an updater that stopped halfway leaves its service off
  app_units >"$W/units.now"
  comm -23 "$W/units.base" "$W/units.now" | while read -r u; do
    log "$u draait niet meer, starten"
    if have systemctl; then systemctl reset-failed "$u" 2>/dev/null; systemctl start "$u"; else rc-service "$u" start; fi </dev/null
  done
}
app_well() { # does everything that ran before still run, and does every page still answer? Sets ILL
  app_wake
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
    snap_health now; app_units >"$W/units.now"; app_web now >"$W/web.now"
    F=$(comm -13 "$D/failed.base" "$D/failed.now" | tr '\n' ' ')
    P=$(comm -23 "$D/ports.base" "$D/ports.now" | tr '\n' ' ')
    U=$(comm -23 "$W/units.base" "$W/units.now" | tr '\n' ' ')
    H=$(comm -23 "$W/web.base" "$W/web.now" | tr '\n' ' ')
    ILL=""
    [ -n "$F$U" ] && ILL="service draait niet meer: $(printf '%s\n' $F $U | sort -u | tr '\n' ' ')"
    [ -z "$ILL" ] && [ -n "$P" ] && ILL="poort luistert niet meer: $P"
    [ -z "$ILL" ] && [ -n "$H" ] && ILL="de webpagina geeft een fout op poort $H"
    ILL=${ILL% }
    [ -z "$ILL" ] && return 0
    sleep $((SETTLE * 2))
  done
  return 1
}
# What a program says when a server could not be reached. Only what leaves no doubt
NONET="no connection|no route to|failed to connect|(could not|couldn.t|cannot|unable to) connect to|could not resolve|temporary failure in name|name resolution|connection (timed out|refused|reset)|network is unreachable|ETIMEDOUT|ECONNRESET|ECONNREFUSED|ENOTFOUND|EAI_AGAIN|rate limit"
app_why() { # exit code -> WHY (what may help) and SAID (what it said itself)
  o=$W/out
  [ -s "$o" ] || : >"$o"
  if [ -z "$SAID" ]; then
    SAID=$(find "$APPH" "$R/tmp" -maxdepth 1 -name '*.errinfo' -type f -newer "$W/start" -exec sed -n 's/^MESSAGE=//p' {} + 2>/dev/null | tail -n 1 | tr -d '"')
    [ -n "$SAID" ] || SAID=$(grep -iE 'error|fail|✘|✖|cannot|denied|refus' "$o" | grep -viE '^ *(at|in) ' | tail -n 1)
    [ -n "$SAID" ] || SAID=$(tail -n 1 "$o")
    SAID=$(printf '%s' "$SAID" | sed 's/^[^A-Za-z0-9]*//' | cut -c1-160)
  fi
  [ -z "$WHY" ] || return 0
  if [ "$1" = 124 ]; then WHY=slow SAID="na $((APPMAX / 60)) minuten nog niet klaar"
  elif [ "$1" = 75 ]; then WHY=ask SAID="deze stap vraagt om een keuze van jou"
  elif grep -qi 'blocked by a breaking change' "$o"; then WHY=ask SAID="er is een ingrijpende wijziging, lees die eerst op community-scripts.org"
  elif [ "$1" = 113 ]; then WHY=mem SAID="de updater wil meer geheugen of processors: $(grep -i 'Required:' "$o" | tail -n 1 | sed 's/^.*Required: *//' | cut -c1-90)"
  elif [ "$1" = 137 ] || oom_hit || grep -qiE 'heap out of memory|cannot allocate memory|signal: 9|SIGKILL|out of memory' "$o"; then WHY=mem SAID="te weinig geheugen"
  elif [ "$1" = 114 ] || grep -qiE 'no space left on device|ENOSPC' "$o"; then WHY=room SAID="te weinig ruimte op de schijf"
  elif grep -qiE "$NONET|timed out|(error|status|HTTP)[^0-9]{0,12}(403|429|5[0-9][0-9])|network" "$o"; then WHY=net
  elif grep -qiE 'dpkg was interrupted|unmet dependencies|held broken|could not get lock|unable to locate package|dpkg: error' "$o"; then WHY=pkgs
  else WHY=other; fi
}
app_cure() { # second attempt: first take away what went wrong
  phase "repareren"
  case $CURE in
    room)
      if is_alpine; then apk cache clean; elif is_apt; then apt-get clean; fi >/dev/null 2>&1
      have journalctl && journalctl --vacuum-size=50M >/dev/null 2>&1
      rm -rf "$APPH/.npm/_cacache" "$APPH/.cache/pip" "$APPH/.cache/uv" "$APPH/.cache/yarn" "$APPH/.cache/go-build" "$APPH/.cache/node-gyp" "$APPH/.cargo/registry" "$R/usr/local/share/.cache" ;;       # all of it is fetched again when needed
    net) log "even wachten, het netwerk of een server gaf geen antwoord"; sleep $((LOCKWAIT * 6)) ;;
    pkgs) if is_alpine; then apk_repair; elif is_rp; then rp_repair; else repair; refresh; fi ;;
    mem) ;;       # the host gave this container more meanwhile
  esac
}
app_main() {
  phase "apps bekijken"
  if [ -n "$CURE" ] && [ "$SAME" = 1 ]; then      # no snapshot went back: then the updater would think the new version is already here
    for x in "$D"/app.marks/*; do [ -f "$x" ] && cp -p "$x" "$APPH/$(basename "$x" | sed 's/^_/./')"; done
  fi
  app_find; app_todo
  if ! is_apt && [ -s "$W/hold" ] && grep -q '|cs|' "$W/todo"; then      # only apt can hold something while the script of somebody else updates everything
    grep -v '|cs|' "$W/todo" >"$W/todo.new"; mv -f "$W/todo.new" "$W/todo"
    warn "apps van community-scripts wachten: hun updater werkt hier ook bij wat vaststaat"
  fi
  again=""
  if [ -n "$CURE" ] && [ "$SAME" = 1 ] && [ -s "$D/app.first/todo" ]; then      # how it was before the first attempt, not how that one left it
    again=1
    for x in units.base web.base marks.base; do cp "$D/app.first/$x" "$W/$x"; done
    cp "$D/app.first/failed.base" "$D/app.first/ports.base" "$D/"
  else
    [ -s "$W/todo" ] || finish uptodate "geen nieuwe versies van apps"
    snap_health base; app_units >"$W/units.base"; app_web base >"$W/web.base"; app_marks >"$W/marks.base"
    rm -rf "$D/app.first"; mkdir -p "$D/app.first"; chmod 700 "$D/app.first"      # the marks can hold a password: they are the first line of every small file of root
    cp "$W/todo" "$W/units.base" "$W/web.base" "$W/marks.base" "$D/failed.base" "$D/ports.base" "$D/app.first/"
  fi
  touch "$W/start"
  if [ -n "$CURE" ]; then app_cure
  else
    rm -rf "$D/app.marks"; mkdir -p "$D/app.marks"
    app_marks | cut -d'|' -f1 | while read -r x; do case $x in "$APPH"/.*) cp -p "$x" "$D/app.marks/$(basename "$x" | sed 's/^\./_/')" ;; esac; done
  fi
  f=$(free_mb "$R/")
  [ "${f:-9999}" -ge 300 ] || { set_s appwhy room; finish failed "te weinig ruimte voor een app ($f MB vrij), niets bijgewerkt"; }
  N_APP=0 APPDID_ib="" DID="" HELDBACK="" LOST="" UNSEEN=""; : >"$W/pkd"
  if is_apt; then hold_on; fi      # an updater often runs a full apt upgrade itself
  before_cmd
  while IFS='|' read -r AN AV AB AK _; do
    phase "app $AN bijwerken"
    [ "$AB" = '?' ] || log "$AN: $AV -> $AB"
    WHY="" SAID=""
    changed
    ${AK}_run "$AB"; rc=$?; early=$WHY
    if [ $rc -ne 0 ] || grep -qi 'blocked by a breaking change' "$W/out" 2>/dev/null; then
      app_why $rc
      app_wake
      set_s appwhy "$WHY"; set_s appbad "$AN|$AB"
      if [ "$early" = net ] || { [ "$WHY" = net ] && grep -qiE "$NONET" "$W/out"; }; then set_s appnet 1; fi        # nothing wrong with this version
      finish failed "app $AN niet bijgewerkt: $SAID"
    fi
    if grep -qiE "$NONET" "$W/out" 2>/dev/null; then LOST="$LOST $AN "; fi        # an updater without a connection may still say that all went well
    { grep -v "^$AN " "$D/app.last" 2>/dev/null; echo "$AN $(date +%s)"; } >"$W/last" && cp "$W/last" "$D/app.last"
    DID="$DID$AN "
  done <"$W/todo"
  [ -z "$again" ] || { cp "$D/app.first/todo" "$W/todo"; DID=$(cut -d'|' -f1 "$W/todo" | tr '\n' ' '); }
  after_cmd ok
  phase "nacontrole"
  if ! app_well; then
    set_s appwhy other; set_s appbad "$(head -n 1 "$W/todo" | awk -F'|' '{print $1 "|" $3}')"
    finish failed "app $(samen "$DID") werkt niet goed na de update: $ILL"
  fi
  # What really changed: the version of the app itself, or else the marks the updater keeps
  cp "$W/todo" "$W/todo.was"; cp "$W/apps" "$W/apps.was"
  app_find
  app_marks >"$W/marks.now"
  while IFS='|' read -r AN AV AB AK _; do
    v=$(awk -F'|' -v N="$AN" '$1==N{print $2; exit}' "$W/apps")
    gone=$(awk -F'|' -v N="$AN" '$1==N && $4=="gone"{print 1; exit}' "$W/apps")
    case $AK in iobroker) [ -n "$v" ] || v=$AB ;; esac
    if [ -n "$v" ] && [ "$(vnum "$v")" != "$(vnum "$AV")" ]; then printf '%s|%s|%s|0\n' "$AN" "$AV" "$v" >>"$W/pkd"
    elif [ "$AB" != '?' ] && [ -z "$gone" ] && case $LOST in *" $AN "*) true ;; *) false ;; esac; then UNSEEN="$AN|$AB"
    elif [ "$AB" != '?' ] && [ -z "$gone" ]; then HELDBACK="$HELDBACK$AN|$AB;"; warn "app $AN staat nog op $AV: de updater slaat versie $AB over"
    else
      x=$(awk -F'|' 'FILENAME==ARGV[1]{a[$1]=$2;next} a[$1]!=$2{print a[$1] "|" $2; exit}' "$W/marks.base" "$W/marks.now")
      if [ -n "$x" ]; then printf '%s|%s|0\n' "$AN" "$x" >>"$W/pkd"; elif [ "$AB" != '?' ]; then UNSEEN="$AN|$AB"
      else log "$AN: geen nieuwe versie"; fi
    fi
  done <"$W/todo.was"
  if [ -n "$UNSEEN" ]; then
    set_s appwhy net; set_s appbad "$UNSEEN"; set_s appnet 1
    finish failed "app ${UNSEEN%%|*} niet bijgewerkt: de updater kreeg geen verbinding"
  fi
  N_APP=$(grep -c . "$W/pkd")
  awk -F'|' '{split($2,a,"."); split($3,b,"."); gsub(/[^0-9]/,"",a[1]); gsub(/[^0-9]/,"",b[1]); if (a[1]!="" && b[1]!="" && a[1]!=b[1] && length(b[1])<4) print $1 " van " $2 " naar " $3}' "$W/pkd" >"$W/big"
  while read -r x; do warn "nieuwe hoofdversie, kijk de app even na: $x"; done <"$W/big"
  set_s apphold "$HELDBACK"
  set_s updated "$N_APP"
  rm -rf "$D/app.marks" "$D/app.first"
  [ "$N_APP" -gt 0 ] || finish uptodate "geen nieuwe versies van apps"
  finish ok "$(samen "$(cut -d'|' -f1 "$W/pkd" | tr '\n' ' ')") bijgewerkt"
}

# ---------- Alpine: the same steps with apk ----------
is_alpine() {
  [ -n "$ALPINE" ] || {
    ALPINE=0
    have apk && [ -e "$R/etc/alpine-release" ] && ALPINE=1
  }
  [ "$ALPINE" = 1 ]
}
apk_run() { locked_run apk "$@"; }
# Simulation in the form guard knows: Inst = added or newer, Remv = goes away
apk_sim() {
  apk "$@" -s >"$W/sim.raw" 2>&1; rc=$?
  sed -nE 's/^\( *[0-9]+\/[0-9]+\) Purging ([^ @]+).*/Remv \1/p
    s/^\( *[0-9]+\/[0-9]+\) (Upgrading|Installing|Replacing|Downgrading|Reinstalling) ([^ @]+)[^ ]* ?(.*)/Inst \2 \3/p' "$W/sim.raw" >"$W/sim"
  INST=$(grep -c '^Inst ' "$W/sim")
  REMV=$(grep -c '^Remv ' "$W/sim")
  return $rc
}
apk_error() { grep '^ERROR: ' "$1" | head -n 1 | cut -c8-; }
apk_broken() { apk info >/dev/null 2>&1 || return 0; apk_sim fix && [ "$INST" -gt 0 ]; }
apk_repair() {
  if uit pkgs; then
    apk_broken || return 0
    warn "apk is kapot, vanzelf repareren staat uit"
    return 1
  fi
  apk info >/dev/null 2>&1 || return 1
  apk_broken || return 0
  log "half geinstalleerd: $(awk '{print $2}' "$W/sim" | tr '\n' ' ')"
  guard "$MAXREM" || return 1
  changed
  apk_run fix || return 1
  apk_broken && return 1
  warn "kapotte pakketten gerepareerd met 'apk fix'"
}
apk_repos() { cat "$R/etc/apk/repositories" "$R"/etc/apk/repositories.d/*.list 2>/dev/null | grep -E '^[ \t]*(@|https?:|ftp:|/)'; }
apk_refresh() { # 0 = at least one repo answered
  for try in 1 2 3; do
    apk_run update && return 0
    [ "$MODE" = check ] && break
    sleep $((LOCKWAIT / 2 * try))
  done
  grep -E '^(WARNING|ERROR): .*(https?|ftp)://' "$W/out" | sed 's/^[A-Z]*: //' | sort -u >"$W/repo.err"
  while IFS= read -r l; do
    case $l in
      *UNTRUSTED* | *untrusted*) warn "sleutel van repo ontbreekt of is verlopen: $l" ;;
      *"No such file"* | *"not found"* | *"Not Found"* | *" 404"*) warn "repo bestaat niet (meer): $l" ;;
      *) warn "repo niet bereikbaar: $l" ;;
    esac
  done <"$W/repo.err"
  [ "$(grep -c . "$W/repo.err")" -lt "$(apk_repos | grep -cE '(https?|ftp)://')" ]
}
apk_drop() {
  [ -n "$DROP" ] || return 0
  for x in $(drop_ids); do
    apk info 2>/dev/null | sort -u >"$W/pk.all"
    drop_pick "$x" || continue
    if [ "$MODE" = check ]; then AGENTS="$AGENTS$x "; continue; fi
    phase "$x verwijderen"
    pk=$(tr '\n' ' ' <"$W/pk")
    # shellcheck disable=SC2086
    apk_sim del $pk
    guard 60; n=$(grep -cvxFf "$W/pk" "$W/remv")      # what was installed only for this goes along
    if [ "$n" -gt 60 ]; then warn "$x niet verwijderd, want dan verdwijnen ook $n andere pakketten"; continue; fi
    BAD=$(grep -vxFf "$W/pk" "$W/remv" | grep -E "$PROTECT|$STAY" | tr '\n' ' ')
    if [ -n "$BAD" ] || [ "$REMV" -eq 0 ]; then
      warn "$x niet verwijderd${BAD:+, want dan verdwijnt ook: $BAD}"
      continue
    fi
    # shellcheck disable=SC2086
    apk policy $pk 2>/dev/null | sed -n 's/^ *\(@[^ ]* \)\{0,1\}\(https\{0,1\}:[^ ]*\)$/\2/p' | grep -vF alpinelinux.org | sort -u >"$W/repos"
    changed
    [ -f "$D/ports.base" ] && snap_health voor
    # shellcheck disable=SC2086
    for u in $pk; do have rc-service && rc-service --ifexists "$u" stop; have rc-update && rc-update del "$u"; done >/dev/null 2>&1
    # shellcheck disable=SC2086
    apk_run del --purge $pk
    if apk info 2>/dev/null | grep -qxFf "$W/pk"; then
      warn "$x kon niet worden verwijderd: $(apk_error "$W/out")"
      continue
    fi
    if [ -s "$W/repos" ]; then     # own repo off as well, if nothing else here comes from it
      # shellcheck disable=SC2046
      apk policy $(apk info 2>/dev/null) 2>/dev/null >"$W/policy"
      while IFS= read -r u; do
        grep -qF "$u" "$W/policy" && continue
        keep_copy "$R/etc/apk/repositories"
        awk -v U="$u" 'index($0,U) && $0 !~ /^[ \t]*#/ {print "# uitgezet door pve-update: " $0; next} {print}' "$R/etc/apk/repositories" >"$W/repo.new"
        [ -s "$W/repo.new" ] && cat "$W/repo.new" >"$R/etc/apk/repositories"
        log "repo $u uitgezet: niets op deze machine komt er nog uit"
      done <"$W/repos"
    fi
    forget_ports
    AGENTS="$AGENTS$x "
  done
}
# apk knows no hold: then only update the names that are not held
apk_free() { # -> $W/free
  : >"$W/free"
  [ -s "$W/hold" ] || return 0
  inst_free | awk '{print $2}' | sort -u >"$W/free"
}
apk_upgrade_sim() { # sets HELD if something was skipped
  HELD=""
  apk_sim upgrade || return 1
  [ -s "$W/hold" ] && held_note
  apk_free
  [ -s "$W/hold" ] && [ "$(grep -c . "$W/free")" -lt "$INST" ] || return 0
  HELD=1
  if [ ! -s "$W/free" ]; then INST=0 REMV=0; : >"$W/sim"; return 0; fi
  # shellcheck disable=SC2046
  apk_sim upgrade $(cat "$W/free") || return 1
  pulls_held || return 0
  : >"$W/free.ok"; h=""        # some of these need a newer version of what is held: those wait too
  while IFS= read -r u; do
    if apk_sim upgrade "$u" && ! pulls_held; then echo "$u" >>"$W/free.ok"; else h="$h$u "; fi
  done <"$W/free"
  mv -f "$W/free.ok" "$W/free"
  warn "wacht op een vastgezet pakket: $h"
  if [ -s "$W/free" ]; then
    # shellcheck disable=SC2046
    apk_sim upgrade $(cat "$W/free") || return 1
    pulls_held || return 0
    : >"$W/free"
  fi
  INST=0 REMV=0; : >"$W/sim"
}
apk_upgrade() {
  # shellcheck disable=SC2046
  if [ -n "$HELD" ]; then apk_run --progress-fd 3 upgrade $(cat "$W/free"); else apk_run --progress-fd 3 upgrade; fi
}
apk_agents() {
  apk_drop
  AGENTS=${AGENTS% }
  [ -n "$AGENTS" ] && set_s agents "$AGENTS"
  return 0
}
apk_report() {
  pin=$(grep -E '[=<>~]' "$R/etc/apk/world" 2>/dev/null | tr '\n' ' ')
  [ -n "$pin" ] && warn "op hold gezet: $pin"
}
apk_main() {
  PROTECT='^(alpine-base|alpine-baselayout.*|apk-tools|busybox|musl|openrc|mkinitfs|linux-(lts|virt)|syslinux|grub.*|openssh(-server.*)?|dropbear|qemu-guest-agent|cloud-init|dhcpcd|ifupdown-ng|networkmanager|sudo|doas|docker(-engine)?|containerd|nginx|apache2|php[0-9]*-fpm|mariadb|mysql|postgresql[0-9]*|redis|valkey|samba|bind)$'
  ram=$(awk '$2=="/"{t=$3} END{if (t=="tmpfs") print 1}' "$R/proc/mounts" 2>/dev/null)
  ramtext="Alpine draait hier vanuit het geheugen, updates zijn na een herstart weer weg"

  if [ "$MODE" = check ]; then
    phase "controleren"
    [ -n "$ram" ] && warn "$ramtext"
    apk_agents
    room_note
    if apk_broken; then
      if uit pkgs; then warn "apk is kapot, vanzelf repareren staat uit"
      else set_s broken 1; warn "apk is kapot: 'run' of 'repair' probeert dit te herstellen"; fi
    fi
    apk_refresh || finish failed "geen enkele repo bereikbaar"
    need_pkgs
    apk_upgrade_sim || finish failed "apk kan geen upgrade berekenen: $(apk_error "$W/sim.raw")"
    up=$INST; rem=$REMV
    pk_ready
    set_s inst "$up"
    guard "$MAXREM" || warn "upgrade wil te veel of belangrijke pakketten verwijderen: ${BAD:-$rem stuks}"
    set_s upremoved "$(tr '\n' ' ' <"$W/remv")"
    log "beschikbaar:"; grep '^Inst ' "$W/sim"
    apk_report
    extras_check
    prune_images
    n=$((N_DOCKER + N_SNAP + N_FLATPAK))
    [ $n -eq 0 ] && [ "$UNKNOWN" = 1 ] && set_s unknown 1
    set_s extra $((n + N_APP))
    set_s apn $N_APP
    reboot_needed && set_s reboot 1
    reboot_note
    finish ok "$up updates$(extras_text) beschikbaar$(agents_text "te verwijderen")"
  fi

  snap_health base
  pk_vers >"$W/pk0"
  if [ "$MODE" = remove ]; then
    MODE=check; apk_agents; MODE=remove
    found=$AGENTS; AGENTS=""
    set_s agents ""
    [ -n "$found" ] || finish uptodate "staat hier niet op"
    rm -f "$W/warn"
    apk_agents
    phase "nacontrole"
    health_check "het verwijderen"
    [ "$AGENTS" = "$found" ] || finish failed "niet alles kon worden verwijderd, zie LET OP"
    finish ok "$(samen "$AGENTS") verwijderd"
  fi

  phase "repareren"
  [ -n "$ram" ] && finish failed "$ramtext; niets bijgewerkt"
  f=$(free_mb "$R/")
  if [ "${f:-999}" -lt 150 ] && uit room; then finish failed "schijf bijna vol (/ $f MB vrij) en vanzelf ruimte maken staat uit, niets bijgewerkt"
  elif [ "${f:-999}" -lt 150 ]; then
    apk cache clean >/dev/null 2>&1
    f=$(free_mb "$R/")
    [ "${f:-999}" -lt 100 ] && finish failed "schijf bijna vol (/ $f MB vrij), niets bijgewerkt"
  fi
  apk_repair; repair_rc=$?
  [ $repair_rc -ne 0 ] && uit pkgs && finish failed "apk is kapot en vanzelf repareren staat uit: kies Repareren"
  [ "$MODE" = update ] && [ $repair_rc -eq 0 ] && apk_agents
  phase "pakketlijsten"
  apk_refresh || finish failed "geen enkele repo bereikbaar"
  if [ $repair_rc -ne 0 ]; then
    phase "repareren"
    apk_repair || finish failed "apk kon niet worden gerepareerd, zie het log"
    [ "$MODE" = update ] && apk_agents
  fi
  [ "$MODE" = repair ] && finish ok "apk en repo's in orde"
  need_pkgs
  [ "$SEC" = 1 ] && warn "Alpine kent geen aparte beveiligingsupdates, daarom gaat alles mee"

  phase "simuleren"
  apk_upgrade_sim || finish failed "apk kan geen upgrade berekenen: $(apk_error "$W/sim.raw")"
  up=$INST
  pk_ready
  guard "$MAXREM" || finish failed "upgrade wil te veel of belangrijke pakketten verwijderen: ${BAD:-$REMV stuks}; niets bijgewerkt"
  uprem=$(tr '\n' ' ' <"$W/remv")
  cat "$W/sim"
  if grep -qE '^Inst linux-(lts|virt) ' "$W/sim" &&
    [ "$(df -P "$R/boot" 2>/dev/null | awk 'NR==2{print $1}')" != "$(df -P "$R/" 2>/dev/null | awk 'NR==2{print $1}')" ]; then
    b=$(free_mb "$R/boot")
    [ "${b:-999}" -lt 50 ] && finish failed "te weinig ruimte op /boot ($b MB) voor een nieuwe kernel, niets bijgewerkt"
  fi
  touch "$W/start"
  find "$R/etc" -name '*.apk-new' >"$W/apknew" 2>/dev/null
  if [ "$up" -gt 0 ]; then
    before_cmd
    phase "updaten"
    changed
    if ! apk_upgrade; then
      err=$(apk_error "$W/out")
      phase "repareren"
      log "upgrade mislukt, repareren en nog een keer proberen"
      apk_repair
      phase "updaten"
      apk_upgrade_sim || finish failed "upgrade mislukt: ${err:-zie het log}"
      guard "$MAXREM" || finish failed "upgrade mislukt, een tweede poging zou verwijderen: ${BAD:-$REMV pakketten}"
      apk_upgrade || finish failed "upgrade mislukt: ${err:-zie het log}"
    fi
    apk_broken && finish failed "apk is na de upgrade niet in orde, zie het log"
  fi
  set_s updated "$up"
  [ "$up" -gt 0 ] && set_s upremoved "$uprem"
  [ "$AUTOREMOVE" = 1 ] && [ -e "$R/etc/apk/cache" ] && apk cache clean >/dev/null 2>&1

  extras_update
  prune_images
  trim_disk
  after_cmd ok

  phase "nacontrole"
  apk_upgrade_sim
  pk_ready
  [ "$INST" -gt 0 ] && warn "$INST pakket(ten) nog niet bijgewerkt (tegengehouden of gefaseerd): $(awk '/^Inst /{print $2}' "$W/sim" | head -n 8 | tr '\n' ' ')"
  cf=$(find "$R/etc" -name '*.apk-new' 2>/dev/null | awk 'FILENAME==ARGV[1]{k[$0]=1;next} !($0 in k)' "$W/apknew" - | head -n 8 | tr '\n' ' ')       # apk gives them the date of the package
  [ -n "$cf" ] && warn "nieuwe standaardconfig om te vergelijken: $cf"
  apk_report
  has_extra apps && app_step
  reboot_needed && set_s reboot 1
  reboot_note
  health_check "de update"
  if [ $((up + N_DOCKER + N_SNAP + N_FLATPAK)) -gt 0 ] || [ -n "$AGENTS$ADDED" ]; then
    finish ok "$up pakketten$(extras_text)$(added_text)$(agents_text verwijderd)"
  else finish uptodate "al bijgewerkt"; fi
}

# ---------- Fedora, Red Hat and family, Arch and FreeBSD: the same steps once more, with dnf, pacman or pkg ----------
rp_kind() { # sets PM: dnf, pacman, pkg or nothing. Debian can have dnf installed as well, but then rpm does not know itself
  [ -z "$PM" ] || return 0
  PM=-
  if [ "$(uname -s)" = FreeBSD ]; then PM=pkg
  elif is_alpine; then :
  elif have dnf && have rpm && rpm -q --quiet rpm 2>/dev/null; then PM=dnf
  elif have dnf && [ -e "$R/etc/redhat-release" ]; then PM=dnf      # the database itself is broken
  elif have pacman && [ -d "$R/var/lib/pacman/local" ]; then PM=pacman; fi
}
is_rp() { rp_kind; [ "$PM" != - ]; }
is_apt() { ! is_alpine && ! is_rp; }
dnf_() { COLUMNS=400 dnf '--setopt=*.skip_if_unavailable=True' ${VIA:+"--setopt=proxy=$VIA" "--setopt=*.proxy=$VIA"} ${FIXED:+"--setopt=reposdir=$FIXED"} "$@"; }
pac_() { # shellcheck disable=SC2086
  pacman --noconfirm --noprogressbar --color never $PACX "$@"; }
fpkg() { ASSUME_ALWAYS_YES=yes BATCH=yes pkg "$@"; }
rp_vers() { # name version, of everything that is installed
  case $PM in
    dnf) rpm -qa --qf '%{INSTALLTIME} %{NAME} %|EPOCH?{%{EPOCH}:}:{}|%{VERSION}-%{RELEASE}\n' 2>/dev/null | sort -n | awk '$2!="gpg-pubkey"{v[$2]=$3} END{for (n in v) print n, v[n]}' ;;      # several kernels: the last one
    pacman) pacman -Q 2>/dev/null ;;
    pkg) pkg query -a '%n %v' 2>/dev/null ;;
  esac
}
# What would happen? The answer of each of the three becomes lines 'I name version' and 'R name', and from there the form guard knows
rp_plan() { # upgrade [names] | install name | remove names
  act=$1; shift
  : >"$W/plan"
  case $PM in
    dnf)
      case $act in upgrade) set -- $DNFX $RPX "$@" ;; esac
      dnf_ --assumeno "$act" "$@" >"$W/sim.raw" 2>&1; rc=$?
      awk '
        function name(x) { sub(/[.](x86_64(_v[0-9])?|aarch64|noarch|i[3-6]86|ppc64le|s390x|armv7hl|riscv64)$/,"",x); return x }
        function arch(x) { return x ~ /^(x86_64(_v[0-9])?|aarch64|noarch|i[3-6]86|ppc64le|s390x|armv7hl|riscv64)$/ }
        /^(Transaction Summary|Total|Is this ok)/ {k=""}
        /^[A-Z].*:[ ]*$/ {k=($0 ~ /^(Upgrading|Installing|Downgrading|Reinstalling)/) ? "I" : ($0 ~ /^(Removing|Obsoleting)/) ? "R" : ""; p=""; next}
        k=="" || !/^ / {next}
        $1=="replacing" {n=name($2); if (n!=last) print "R " n; next}
        p!="" && arch($1) {print k " " p " " $2; last=p; p=""; next}      # a long name gets a line of its own
        NF==1 {p=$1; next}
        arch($2) {print k " " $1 " " $3; last=$1}' "$W/sim.raw" >"$W/plan"
      [ -s "$W/plan" ] || [ $rc -eq 0 ] || return 1
      # Several kernels stay next to each other: the oldest leaves when a new one comes, that is not a removal
      awk 'NR==FNR{if ($1=="I") i[$2]=1; next} !($1=="R" && ($2 in i))' "$W/plan" "$W/plan" >"$W/plan.new" && mv -f "$W/plan.new" "$W/plan" ;;
    pacman)
      case $act in
        upgrade) if [ $# = 0 ]; then set -- -Su $RPX; else set -- -S --needed "$@"; fi; f='I %n %v' ;;
        install) set -- -S --needed "$@"; f='I %n %v' ;;
        remove) set -- -R "$@"; f='R %n %v' ;;
      esac
      pac_ "$@" --print --print-format "$f" >"$W/sim.raw" 2>&1; rc=$?
      grep -E '^[IR] [^ ]+ [^ ]+$' "$W/sim.raw" >"$W/plan"
      [ $rc -eq 0 ] || return 1 ;;
    pkg)
      case $act in remove) act=delete ;; esac
      fpkg "$act" -n "$@" >"$W/sim.raw" 2>&1
      awk '
        /to be (UPGRADED|INSTALLED|REINSTALLED|DOWNGRADED)/ {k="I"; next} /to be (REMOVED|DEINSTALLED)|^Deinstallation has been requested/ {k="R"; next}
        !/^[ \t]/ {k=""; next}
        k=="" {next}
        {n=$1; sub(/:$/,"",n); v=$2; for(i=2;i<NF;i++) if ($i=="->") v=$(i+1); if ($1 !~ /:$/) {v=n; sub(/^.*-/,"",v); sub(/-[^-]*$/,"",n)}; print k " " n " " v}' "$W/sim.raw" >"$W/plan"
      [ -s "$W/plan" ] || ! grep -E '^pkg(-static)?: |^Unable to|rror' "$W/sim.raw" | grep -qv 'pkg: No packages' || return 1 ;;
  esac
  rp_vers >"$W/pk.cur"
  awk 'FILENAME==ARGV[1]{v[$1]=$2;next} {sub(/^0:/,"",$3)} s[$0]++{next} $1=="I"{print "Inst " $2 ($2 in v?" [" v[$2] "]":"") " (" $3 " )"} $1=="R"{print "Remv " $2}' "$W/pk.cur" "$W/plan" >"$W/sim"
  INST=$(grep -c '^Inst ' "$W/sim")
  REMV=$(grep -c '^Remv ' "$W/sim")
  return 0
}
rp_do() { # the same, but for real
  act=$1; shift
  case $PM in
    dnf) case $act in upgrade) set -- $DNFX $RPX "$@" ;; esac
      locked_run dnf_ -y "$act" "$@" ;;
    pacman)
      case $act in
        upgrade) if [ $# = 0 ]; then set -- -Su $RPX; else set -- -S --needed "$@"; fi ;;
        install) set -- -S --needed "$@" ;;
        remove) set -- -Rn "$@" ;;
      esac
      locked_run pac_ "$@" ;;
    pkg) case $act in remove) act=delete ;; esac; locked_run fpkg "$act" -y "$@" ;;
  esac
}
rp_error() { # the most telling line
  grep -aE '^ *(Error|error|Problem|pkg|pkg-static|E): |^ *- |[Ff]ailed to |exists in filesystem|conflict' "$1" 2>/dev/null | grep -avE '^ *(error|Error):? *$|Operation aborted' | head -n 1 | sed -e 's/^ *- *//' -e 's/^ *//' | cut -c1-200
}
rp_busy() { cat "$R"/proc/[0-9]*/comm 2>/dev/null | grep -qxE 'pacman|yay|paru|pamac.*|packagekitd'; }
rp_broken() { # KAP says what
  KAP=""
  case $PM in
    dnf) rpm -q --quiet rpm 2>/dev/null || KAP="de database van rpm" ;;
    pacman) if [ -e "$R/var/lib/pacman/db.lck" ] && ! rp_busy; then KAP="een slot dat is blijven staan"
      elif ! pacman -Q >/dev/null 2>&1; then KAP="de database van pacman"; fi ;;
    pkg) pkg -N >/dev/null 2>&1 || KAP="pkg zelf" ;;
  esac
  [ -n "$KAP" ]
}
rp_repair() {
  rp_broken || return 0
  if uit pkgs; then warn "$PM is kapot ($KAP), vanzelf repareren staat uit"; return 1; fi
  log "$PM is kapot: $KAP"
  was=$KAP
  changed
  case $PM in
    dnf) rpm --rebuilddb ;;
    pacman) rp_busy || rm -f "$R/var/lib/pacman/db.lck" ;;
    pkg) ASSUME_ALWAYS_YES=yes pkg-static install -f pkg || ASSUME_ALWAYS_YES=yes /usr/sbin/pkg bootstrap -f ;;
  esac
  rp_broken && return 1
  warn "$PM gerepareerd: $was"
}
rp_refresh() { # 0 = at least one repo answered
  for try in 1 2 3; do
    case $PM in
      dnf) locked_run dnf_ -y makecache --refresh ;;
      pacman) if [ "$MODE" = check ]; then      # lists of our own: fetching the real ones without updating is what breaks an Arch system
          mkdir -p "$D/pacdb/sync"; [ -e "$D/pacdb/local" ] || ln -s "$R/var/lib/pacman/local" "$D/pacdb/local"
          rm -f "$D/pacdb/db.lck"
          PACX="$PACBOX --dbpath $D/pacdb --logfile /dev/null"
        fi
        locked_run pac_ -Sy ;;
      pkg) locked_run fpkg update ;;
    esac
    rc=$?
    if [ "$PM" = pacman ] && grep -qiE 'landlock|sandbox' "$W/out" && [ -z "$PACBOX" ]; then      # not every container allows it
      PACBOX=--disable-sandbox PACX="$PACX --disable-sandbox"; continue
    fi
    [ $rc -eq 0 ] && break
    [ "$MODE" = check ] && break
    [ "$PM" = dnf ] && { changed; dnf_ clean metadata >/dev/null 2>&1; }
    sleep $((LOCKWAIT / 2 * try))
  done
  case $PM in
    dnf) { sed -nE "s/.*for repo(sitory)? ['\"]([^'\"]+)['\"].*/\2/p" "$W/out"; sed -n 's/^Ignoring repositories: //p' "$W/out" | tr -d ' ' | tr , '\n'; } | sort -u >"$W/repo.err"
      n=$(dnf_ -q repolist --enabled 2>/dev/null | tail -n +2 | grep -c .)
      [ "$n" -gt 0 ] || { warn "er staat geen enkele repo aan, bij Red Hat komen die met subscription-manager register"; return 1; } ;;
    pacman) sed -nE "s/^error: failed (retrieving file '([^']+)[.]db'|to update ([^ ]+)).*/\2\3/p" "$W/out" | sort -u >"$W/repo.err"; n=0
      if [ $rc -eq 0 ]; then : >"$W/repo.err"; n=1; fi ;;
    pkg) sed -nE 's/^Unable to update repository ([^ ]+).*/\1/p' "$W/out" | sort -u >"$W/repo.err"
      n=$(grep -cE 'repository is up to date|repository update completed|^Unable to update repository' "$W/out") ;;
  esac
  while IFS= read -r l; do warn "repo niet bereikbaar: $l"; done <"$W/repo.err"
  [ "$(grep -c . "$W/repo.err")" -lt "$n" ]
}
rp_sec() { # -> $W/sec; 1 = this system does not say what security is
  : >"$W/sec"
  case $PM in
    dnf) dnf_ -q updateinfo list --security 2>/dev/null | tr ' \t' '\n\n' | sed -nE 's/^(.+)-[^-]+-[^-]+[.](x86_64|x86_64_v2|aarch64|noarch|i[3-6]86|ppc64le|s390x)$/\1/p' | sort -u >"$W/sec.all"
      [ -s "$W/sec.all" ] || dnf_ -q updateinfo list --all 2>/dev/null | grep -q . || return 1 ;;
    pkg) fpkg audit -F -q 2>/dev/null | sed 's/-[^-]*$//' | sort -u >"$W/sec.all"; [ -z "$BASE" ] || echo freebsd-base >>"$W/sec.all" ;;
    *) return 1 ;;
  esac
  inst_free | awk '{print $2}' | sort -u >"$W/inst"
  grep -xFf "$W/sec.all" "$W/inst" >"$W/sec"
  return 0
}
rp_upgrade_plan() { # everything there is, without what is held; NAMES says which ones when it is not everything
  NAMES=""
  RPX=""
  if ! rp_plan upgrade; then
    [ "$PM" = dnf ] && [ -z "$DNFX" ] || return 1
    DNFX="--setopt=best=False --skip-broken"      # one package that does not fit must not hold up the rest
    rp_plan upgrade || return 1
    warn "niet alles past bij elkaar, dat deel wacht: $(rp_error "$W/sim.raw")"
  fi
  fb_plan
  [ -s "$W/hold" ] || return 0
  held_note
  h=$(inst_free | grep -c .)
  [ "$h" -lt "$INST" ] || return 0
  case $PM in
    dnf) RPX="--exclude=$(tr '\n' , <"$W/hold" | sed 's/,$//')" ;;
    pacman) RPX="--ignore $(tr '\n' , <"$W/hold" | sed 's/,$//')" ;;
    pkg) NAMES=$(inst_free | awk '{print $2}' | grep -vx freebsd-base | tr '\n' ' ')
      if [ -z "$NAMES" ]; then INST=0 REMV=0 NAMES=-; : >"$W/sim"; fb_plan; return 0; fi ;;
  esac
  # shellcheck disable=SC2086
  rp_plan upgrade $NAMES || return 1
  fb_plan
  pulls_held || return 0
  warn "wacht op een vastgezet pakket: $(inst_free | awk '{print $2}' | head -n 8 | tr '\n' ' ')"
  INST=0 REMV=0 NAMES=-; : >"$W/sim"; fb_plan
}
rp_only_sec() { # keeps the security updates out of the plan
  up=$INST
  rp_sec || { warn "dit systeem geeft niet door wat beveiliging is, daarom gaat alles mee"; return 0; }
  nsec=$(grep -c . "$W/sec")
  later=$((up - nsec))
  [ "$later" -gt 0 ] || return 0
  NAMES=$(grep -vx freebsd-base "$W/sec" | tr '\n' ' ')
  # shellcheck disable=SC2086
  if [ -n "$NAMES" ]; then rp_plan upgrade $NAMES || return 1; else NAMES=- INST=0 REMV=0; : >"$W/sim"; fi
  if pulls_held; then
    warn "wacht op een vastgezet pakket: $(inst_free | awk '{print $2}' | head -n 8 | tr '\n' ' ')"
    NAMES=- INST=0 REMV=0; : >"$W/sim"
  fi
  fb_plan
}

# FreeBSD itself does not come from pkg, but from freebsd-update. New versions with packages for the system do.
fb_fetch() { # -> BASE: the version that is ready
  BASE=""
  [ "$PM" = pkg ] && [ -z "$FW" ] && have freebsd-update && [ "$(sysctl -n security.jail.jailed 2>/dev/null)" != 1 ] || return 0
  pkg info -q FreeBSD-runtime 2>/dev/null && return 0
  case $(freebsd-version 2>/dev/null) in *-RELEASE*) ;; *) return 0 ;; esac
  PAGER="cat" freebsd-update --not-running-from-cron fetch >"$W/base.raw" 2>&1 </dev/null || warn "freebsd-update kan niet zien of er een nieuwe versie van het systeem is: $(grep -E 'rror|ailed|annot|No mirrors' "$W/base.raw" | tail -n 1)"
  grep -E 'WARNING|rror|updating to' "$W/base.raw"
  grep -q 'End-of-Life' "$W/base.raw" && warn "deze versie van FreeBSD krijgt binnenkort of nu al geen updates meer: ga naar een nieuwere"
  freebsd-update updatesready >/dev/null 2>&1 || return 0
  BASE=$(sed -nE 's/.*updating to ([^ :]+).*/\1/p' "$W/base.raw" | tail -n 1)
  BASE=${BASE:-klaar}
}
fb_plan() {
  [ -n "$BASE" ] || return 0
  echo "Inst freebsd-base [$(freebsd-version 2>/dev/null)] ($BASE )" >>"$W/sim"
  INST=$((INST + 1))
}

rp_drop() {
  [ -n "$DROP" ] || return 0
  for x in $(drop_ids); do
    rp_vers | awk '{print $1}' | sort -u >"$W/pk.all"
    drop_pick "$x" || continue
    if [ "$MODE" = check ]; then AGENTS="$AGENTS$x "; continue; fi
    phase "$x verwijderen"
    pk=$(tr '\n' ' ' <"$W/pk")
    # shellcheck disable=SC2086
    if ! rp_plan remove $pk; then warn "$x niet verwijderd: $(rp_error "$W/sim.raw")"; continue; fi
    guard 60; n=$(grep -cvxFf "$W/pk" "$W/remv")
    if [ "$n" -gt 60 ]; then warn "$x niet verwijderd, want dan verdwijnen ook $n andere pakketten"; continue; fi
    BAD=$(grep -vxFf "$W/pk" "$W/remv" | grep -E "$PROTECT|$STAY" | tr '\n' ' ')
    if [ -n "$BAD" ] || [ "$REMV" -eq 0 ]; then
      warn "$x niet verwijderd${BAD:+, want dan verdwijnt ook: $BAD}"
      continue
    fi
    changed
    [ -f "$D/ports.base" ] && snap_health voor
    # shellcheck disable=SC2086
    for u in $pk; do if have systemctl; then systemctl disable --now "$u"; elif have service; then service "$u" onestop; fi; done >/dev/null 2>&1
    # shellcheck disable=SC2086
    rp_do remove $pk
    if rp_vers | awk '{print $1}' | grep -qxFf "$W/pk"; then
      warn "$x kon niet worden verwijderd: $(rp_error "$W/out")"
      continue
    fi
    forget_ports
    AGENTS="$AGENTS$x "
  done
}
rp_agents() {
  rp_drop
  AGENTS=${AGENTS% }
  [ -n "$AGENTS" ] && set_s agents "$AGENTS"
  return 0
}
rp_pins() { # what someone fixed here on purpose
  case $PM in
    dnf) p=$({ sed -n '/^[^#!]/p' "$R/etc/dnf/plugins/versionlock.list"; sed -nE 's/^name *= *"(.*)"/\1/p' "$R/etc/dnf/versionlock.toml"; sed -nE 's/^(exclude|excludepkgs) *= *//p' "$R/etc/dnf/dnf.conf"; } 2>/dev/null | tr '\n' ' ') ;;
    pacman) p=$(sed -nE 's/^ *IgnorePkg *= *//p' "$R/etc/pacman.conf" 2>/dev/null | tr '\n' ' ') ;;
    pkg) p=$(pkg lock -l 2>/dev/null | sed -n '/^Currently/d; s/-[^-]*$//p' | tr '\n' ' ') ;;
  esac
  [ -n "$p" ] && warn "op hold gezet: $p"
  if [ "$PM" = dnf ]; then      # broken off halfway: the old and the new version stand next to each other, and for dnf there is nothing left to do
    p=$(rpm -qa --qf '%{NAME}.%{ARCH}\n' 2>/dev/null | grep -vE '^(kernel|kmod|gpg-pubkey)' | sort | uniq -d | head -n 8 | tr '\n' ' ')
    [ -n "$p" ] && warn "een eerdere update is halverwege afgebroken, hiervan staan er twee versies op (zie: dnf check): $p"
  fi
  return 0
}
rp_kernel() {
  case $PM in
    dnf) k=$(rpm -qf --qf '%{NAME}\n' "/lib/modules/$(uname -r)/vmlinuz" 2>/dev/null | grep -xE 'kernel[a-z0-9-]*' | head -n 1)      # Oracle and ELRepo have one of their own next to it
      n=$(rpm -q --qf '%{INSTALLTIME} %{VERSION}-%{RELEASE}.%{ARCH}\n' "${k:-kernel-core}" 2>/dev/null | grep -E '^[0-9]' | sort -n | tail -n 1 | cut -d' ' -f2)
      k=$(uname -r); [ -n "$n" ] && [ "$n" != "${k%%+*}" ] && new_kernel "$n" ;;      # some kinds add +rt or +64k
    pacman) [ -d "$R/usr/lib/modules" ] && [ ! -d "$R/usr/lib/modules/$(uname -r)" ] && new_kernel "not $(uname -r) but $(ls "$R/usr/lib/modules" | tr '\n' ' ')" ;;
    pkg) k=$(freebsd-version -k 2>/dev/null); [ -n "$k" ] && [ "$k" != "$(uname -r)" ] && new_kernel "$k" ;;
  esac
}
rp_first() { # keys and the package manager itself go first, otherwise the rest may not work
  case $PM in
    pacman) k=$(awk '/^Inst .*-keyring /{print $2}' "$W/sim" | tr '\n' ' ') ;;
    pkg) k=$(awk '$1=="Inst" && $2=="pkg"{print $2}' "$W/sim") ;;
    *) k="" ;;
  esac
  [ -n "$k" ] || return 0
  # shellcheck disable=SC2086
  rp_do upgrade $k
  # shellcheck disable=SC2086
  if [ "$NAMES" = - ]; then return 0; fi
  up0=$INST
  # shellcheck disable=SC2086
  rp_plan upgrade $NAMES && fb_plan
  [ "$INST" -ge "$up0" ] && [ "$PM" = pkg ] && up=$((INST + 1))      # an old pkg does not see everything yet
  return 0
}
rp_go() {
  if [ "$NAMES" != - ] && [ $((INST - $([ -n "$BASE" ] && echo 1 || echo 0))) -gt 0 ]; then
    # shellcheck disable=SC2086
    rp_do upgrade $NAMES || return 1
  fi
  [ -n "$BASE" ] || return 0
  log "FreeBSD zelf: $BASE"
  PAGER="cat" locked_run freebsd-update --not-running-from-cron install && BASE=""
}
rp_mend() { # what an update most often trips over
  case $PM in
    dnf) dnf_ clean packages >/dev/null 2>&1; dnf_ -y makecache --refresh >/dev/null 2>&1 ;;
    pacman) rp_busy || rm -f "$R/var/lib/pacman/db.lck"
      if grep -qE 'signature|PGP|corrupted|keyring' "$W/out"; then
        log "sleutels van pacman opnieuw inlezen"
        pacman-key --init; pacman-key --populate
        find "$R/var/cache/pacman/pkg" -type f -newer "$W/start" -delete 2>/dev/null
      fi ;;
    pkg) fpkg clean >/dev/null 2>&1; fpkg update -f >/dev/null 2>&1 ;;
  esac
  rp_repair
}
rp_main() {
  PROTECT='^(filesystem|setup|glibc|systemd.*|util-linux.*|coreutils|bash|rpm|dnf5?|yum|kernel(-core)?|grub2.*|shim-.*|(fedora|redhat|rocky|almalinux|centos|oracle)(linux)?-(stream-)?release.*|base|pacman|linux(-(lts|zen|hardened))?|mkinitcpio|grub|archlinux-keyring|pkg|FreeBSD-.*|openssh(-server|-portable)?|sudo|doas|qemu-guest-agent|cloud-init|NetworkManager|networkmanager|dhcpcd|lvm2|cryptsetup|docker(-ce)?|moby-engine|podman|containerd(.io)?|nginx.*|httpd|apache(24)?|php.*-fpm|(mariadb|mysql|mysql-community|postgresql|mongodb-org|percona-server|redis|valkey)[0-9.]*(-server.*)?|samba.*|bind[0-9]*)$'
  STAY="$STAY|$PROTECT|^(kernel.*|linux-.*|selinux-policy.*|libselinux|openssl.*|pam|shadow.*|dbus.*|firewalld|iptables.*|nftables|e2fsprogs|xfsprogs|btrfs-progs|dracut.*)$"
  [ "$PM" = pacman ] && { mkdir -p "$D"; [ "$MODE" = check ] || rm -rf "$D/pacdb"; }
  [ -n "$FW" ] && fw_main

  if [ "$MODE" = check ]; then
    phase "controleren"
    rp_agents
    room_note
    if rp_broken; then
      if uit pkgs; then warn "$PM is kapot ($KAP), vanzelf repareren staat uit"
      else set_s broken 1; warn "$PM is kapot ($KAP): 'run' of 'repair' probeert dit te herstellen"; fi
    fi
    rp_refresh || finish failed "geen enkele repo bereikbaar"
    fb_fetch
    need_pkgs
    rp_upgrade_plan || finish failed "$PM kan geen upgrade berekenen: $(rp_error "$W/sim.raw")"
    rest=0
    if [ "$SEC" = 1 ]; then
      rp_only_sec || finish failed "$PM kan geen upgrade berekenen: $(rp_error "$W/sim.raw")"
      [ "${later:-0}" -gt 0 ] && set_s later "$later"
    else rp_sec; fi
    set_s sec "$(grep -c . "$W/sec")"
    up=$INST; rem=$REMV
    SEC0=$SEC; SEC=""; pk_ready; SEC=$SEC0
    set_s inst "$up"
    guard "$MAXREM" || warn "upgrade wil te veel of belangrijke pakketten verwijderen: ${BAD:-$rem stuks}"
    set_s upremoved "$(tr '\n' ' ' <"$W/remv")"
    log "beschikbaar:"; grep '^Inst ' "$W/sim"
    rp_pins
    services_step
    extras_check
    prune_images
    n=$((N_DOCKER + N_SNAP + N_FLATPAK))
    [ $n -eq 0 ] && [ "$UNKNOWN" = 1 ] && set_s unknown 1
    set_s extra $((n + N_APP))
    set_s apn $N_APP
    reboot_needed && set_s reboot 1
    reboot_note
    if [ "$SEC" = 1 ]; then finish ok "$up beveiligingsupdates beschikbaar$(agents_text "te verwijderen")"; fi
    finish ok "$up updates$(extras_text) beschikbaar$(agents_text "te verwijderen")"
  fi

  snap_health base
  pk_vers >"$W/pk0"
  if [ "$MODE" = remove ]; then
    MODE=check; rp_agents; MODE=remove
    found=$AGENTS; AGENTS=""
    set_s agents ""
    [ -n "$found" ] || finish uptodate "staat hier niet op"
    rm -f "$W/warn"
    rp_agents
    phase "nacontrole"
    health_check "het verwijderen"
    [ "$AGENTS" = "$found" ] || finish failed "niet alles kon worden verwijderd, zie LET OP"
    finish ok "$(samen "$AGENTS") verwijderd"
  fi

  phase "repareren"
  f=$(free_mb "$R/")
  if [ "${f:-999}" -lt 500 ] && uit room; then warn "nog maar $f MB vrij, vanzelf ruimte maken staat uit"
  elif [ "${f:-999}" -lt 500 ]; then
    log "nog $f MB vrij: oude pakketten en journals opruimen"
    case $PM in dnf) dnf_ clean packages ;; pacman) rm -f "$R"/var/cache/pacman/pkg/*.pkg.tar.* ;; pkg) fpkg clean -a ;; esac >/dev/null 2>&1
    have journalctl && journalctl --vacuum-size=100M >/dev/null 2>&1
    f=$(free_mb "$R/")
  fi
  [ "${f:-999}" -ge 150 ] || finish failed "schijf bijna vol (/ $f MB vrij), niets bijgewerkt"
  rp_repair; repair_rc=$?
  [ $repair_rc -ne 0 ] && uit pkgs && finish failed "$PM is kapot en vanzelf repareren staat uit: kies Repareren"
  [ $repair_rc -eq 0 ] || finish failed "$PM kon niet worden gerepareerd, zie het log"
  phase "pakketlijsten"
  rp_refresh || finish failed "geen enkele repo bereikbaar"
  [ "$MODE" = repair ] && finish ok "$PM en repo's in orde"
  rp_agents
  fb_fetch
  need_pkgs

  phase "simuleren"
  rp_upgrade_plan || finish failed "$PM kan geen upgrade berekenen: $(rp_error "$W/sim.raw")"
  if [ "$SEC" = 1 ]; then
    rp_only_sec || finish failed "$PM kan geen upgrade berekenen: $(rp_error "$W/sim.raw")"
    [ "${later:-0}" -gt 0 ] && warn "$later gewone updates wachten, alleen beveiliging is bijgewerkt"
  else rp_sec; fi
  cp "$W/sec" "$W/secd"
  up=$INST
  SEC0=$SEC; SEC=""; pk_ready; SEC=$SEC0
  guard "$MAXREM" || finish failed "upgrade wil te veel of belangrijke pakketten verwijderen: ${BAD:-$REMV stuks}; niets bijgewerkt"
  uprem=$(tr '\n' ' ' <"$W/remv")
  cat "$W/sim"
  if grep -qE '^Inst (kernel-core|linux(-lts|-zen|-hardened)?) ' "$W/sim" &&
    [ "$(df -P "$R/boot" 2>/dev/null | awk 'NR==2{print $1}')" != "$(df -P "$R/" 2>/dev/null | awk 'NR==2{print $1}')" ]; then
    b=$(free_mb "$R/boot")
    [ "${b:-999}" -lt 100 ] && finish failed "te weinig ruimte op /boot ($b MB) voor een nieuwe kernel, niets bijgewerkt: verwijder eerst oude kernels"
  fi
  touch "$W/start"
  if [ "$up" -gt 0 ]; then
    before_cmd
    phase "updaten"
    changed
    rp_first
    if ! rp_go; then
      err=$(rp_error "$W/out")
      phase "repareren"
      log "upgrade mislukt, repareren en nog een keer proberen"
      rp_mend
      phase "updaten"
      if [ "$NAMES" != - ]; then
        # shellcheck disable=SC2086
        rp_plan upgrade $NAMES && fb_plan || finish failed "upgrade mislukt: ${err:-zie het log}"
        guard "$MAXREM" || finish failed "upgrade mislukt, een tweede poging zou verwijderen: ${BAD:-$REMV pakketten}"
      fi
      rp_go || finish failed "upgrade mislukt: ${err:-zie het log}"
    fi
    rp_broken && finish failed "$PM is na de upgrade niet in orde, zie het log"
  fi
  set_s updated "$up"
  [ "$up" -gt 0 ] && set_s upremoved "$uprem"
  if [ "$AUTOREMOVE" = 1 ]; then
    case $PM in dnf) dnf_ clean packages ;; pkg) fpkg clean ;; pacman) have paccache && paccache -rk2 ;; esac >/dev/null 2>&1
  fi

  extras_update
  prune_images
  trim_disk
  services_step
  after_cmd ok

  phase "nacontrole"
  BASE=""
  rm -f "$W/warn.keep"; cp "$W/warn" "$W/warn.keep" 2>/dev/null
  if rp_upgrade_plan; then
    if [ -e "$W/warn.keep" ]; then mv -f "$W/warn.keep" "$W/warn"; else rm -f "$W/warn"; fi
    rp_sec
    pk_ready
    [ "$SEC" != 1 ] && [ "$(inst_free | grep -c .)" -gt 0 ] && warn "$INST pakket(ten) nog niet bijgewerkt (tegengehouden of gefaseerd): $(inst_free | awk '{print $2}' | head -n 8 | tr '\n' ' ')"
  fi
  cf=$(find "$R/etc" "$R/usr/local/etc" \( -name '*.rpmnew' -o -name '*.rpmsave' -o -name '*.pacnew' -o -name '*.pkgnew' \) -cnewer "$W/start" 2>/dev/null | head -n 8 | tr '\n' ' ')
  [ -n "$cf" ] && warn "nieuwe standaardconfig om te vergelijken: $cf"
  rp_pins
  has_extra apps && app_step
  reboot_needed && set_s reboot 1
  reboot_note
  health_check "de update"
  if [ $((up + N_DOCKER + N_SNAP + N_FLATPAK)) -gt 0 ] || [ -n "$AGENTS$ADDED" ]; then
    finish ok "$up pakketten$(extras_text)$(added_text)$(agents_text verwijderd)"
  else finish uptodate "al bijgewerkt"; fi
}

# ---------- firewalls: pfSense and OPNsense, each with the updater the maker made for it ----------
fw_kind() { # sets FW
  FW=""
  if have opnsense-update; then FW=OPNsense
  elif have pfSense-upgrade; then FW=pfSense; fi
  [ -n "$FW" ]
}
fw_now() { case $FW in OPNsense) opnsense-version -v 2>/dev/null ;; *) cat "$R/etc/version" 2>/dev/null ;; esac | head -n 1; }
fw_look() { # -> $W/sim and FWBASE
  FWBASE=""; : >"$W/sim"
  case $FW in
    OPNsense)
      rp_refresh || return 1
      rp_plan upgrade || return 1
      if opnsense-update -bk -c >/dev/null 2>&1; then FWBASE=1; echo "Inst opnsense-base [$(opnsense-version -v base 2>/dev/null)] (nieuw )" >>"$W/sim"; fi ;;
    pfSense)
      pfSense-upgrade -c >"$W/sim.raw" 2>&1; rc=$?
      cat "$W/sim.raw"
      v=$(sed -nE 's/^([^ ]+) version of pfSense is available.*/\1/p' "$W/sim.raw" | tail -n 1)
      if [ -n "$v" ]; then echo "Inst pfSense [$(fw_now)] ($v )" >"$W/sim"
      elif ! grep -q 'up to date' "$W/sim.raw" && [ $rc -ne 0 ]; then return 1; fi ;;
  esac
  INST=$(grep -c '^Inst ' "$W/sim")
  REMV=0
}
fw_main() {
  : >"$W/sec"
  if [ "$MODE" = check ] || [ "$MODE" = repair ]; then
    phase "controleren"
    fw_look || finish failed "$FW kan niet zien of er updates zijn: $(rp_error "$W/sim.raw")"
    SEC=""; pk_ready
    [ "$MODE" = check ] || finish ok "$PM en repo's in orde"
    set_s inst "$INST"
    log "beschikbaar:"; cat "$W/sim"
    reboot_needed && set_s reboot 1
    reboot_note
    finish ok "$INST updates beschikbaar"
  fi
  [ "$MODE" = update ] || finish uptodate "staat hier niet op"
  if [ "$SEC" = 1 ]; then warn "$FW geeft niet door wat beveiliging is, daarom is er met alleen beveiligingsupdates niets bijgewerkt"; finish uptodate "alleen beveiliging: niets bijgewerkt"; fi
  snap_health base
  pk_vers >"$W/pk0"
  phase "simuleren"
  fw_look || finish failed "$FW kan niet zien of er updates zijn: $(rp_error "$W/sim.raw")"
  up=$INST
  pk_ready
  cat "$W/sim"
  [ "$up" -gt 0 ] || { reboot_needed && set_s reboot 1; reboot_note; finish uptodate "al bijgewerkt"; }
  f=$(free_mb "$R/")
  [ "${f:-999}" -ge 500 ] || finish failed "schijf bijna vol (/ $f MB vrij), niets bijgewerkt"
  touch "$W/start"
  before_cmd
  phase "updaten"
  changed
  was=$(fw_now)
  case $FW in
    OPNsense)
      t=$(pluginctl -g system.firmware.type 2>/dev/null)
      locked_run opnsense-update -pt "opnsense${t:+-$t}" || finish failed "upgrade mislukt: $(rp_error "$W/out")"
      "$R/usr/local/etc/rc.restart_webgui" >/dev/null 2>&1
      if [ -n "$FWBASE" ]; then
        locked_run opnsense-update -bk || finish failed "upgrade mislukt: $(rp_error "$W/out")"
        set_s mustboot 1; set_s reboot 1
      fi ;;
    pfSense)      # the second half happens while it starts, so without a restart it is only half done
      locked_run pfSense-upgrade -y -R || finish failed "upgrade mislukt: $(rp_error "$W/out")"
      set_s mustboot 1; set_s reboot 1 ;;
  esac
  set_s updated "$up"
  after_cmd ok
  phase "nacontrole"
  health_check "de update"
  new=$(fw_now)
  finish ok "$up pakketten$([ "$was" != "$new" ] && printf ', %s van %s naar %s' "$FW" "$was" "$new")"
}

# ---------- a new major version of Debian or Ubuntu ----------
# First everything is calculated next to the system, with sources and lists of our own. Only when that fits something changes.
# Ubuntu recommends do-release-upgrade, and calls it an interactive process: https://ubuntu.com/server/docs/how-to/software/upgrade-your-release/
# Without somebody at the keyboard it says yes to every question, also about what it removes, it cannot calculate without changing anything, and
# small containers do not have it. So Ubuntu goes the same way as Debian, and what that tool checks and arranges for a server is done here too (up_ubuntu).
up_next() { case $1 in bullseye) echo bookworm ;; bookworm) echo trixie ;; jammy) echo noble ;; esac; }
up_pairs() { # DIR -> "url suite" of every active entry that belongs to the old version; what cannot be read goes to up.odd
  : >"$W/up.odd"
  for f in "$1/sources.list" "$1"/sources.list.d/*.list "$1"/sources.list.d/*.sources; do
    [ -f "$f" ] || continue
    case $f in
      *.sources) awk -v O="$UPOLD" -v F="$W/up.odd" 'BEGIN{RS="";FS="\n"}
        { u="";s="";en=1;odd=0;last=""
          for(i=1;i<=NF;i++) { l=tolower($i); v=$i; sub(/^[^:]*:[ \t]*/,"",v); sub(/[ \t\r]+$/,"",v)
            if ($i ~ /^#/) continue
            if ($i ~ /^[ \t]/) { if (last ~ /^(uris|suites):/) odd=1; continue }
            last=l
            if (l ~ /^uris:/) u=v; if (l ~ /^suites:/) s=v
            if (l ~ /^enabled:[ \t]*(no|false|0|off|disable|without)[ \t\r]*$/) en=0 }
          if (!en) next
          if (odd) { print FILENAME >F; next }
          n=split(u,a,/[ \t]+/); m=split(s,b,/[ \t]+/)
          for(i=1;i<=n;i++) for(j=1;j<=m;j++) print a[i] " " b[j] }' "$f" ;;
      *) awk '/^[ \t]*deb(-src)?[ \t]/ { sub(/^[ \t]*deb(-src)?[ \t]+/,""); sub(/^\[[^]]*\][ \t]*/,""); if ($0 !~ /^cdrom:/) print $1 " " $2 }' "$f" ;;
    esac
  done | sort -u
}
up_has() { # url suite: does that version exist there?
  h=$R/usr/lib/apt/apt-helper
  for n in InRelease Release; do
    LC_ALL=C "$h" -o Acquire::Retries=1 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20 download-file "${1%/}/dists/$2/$n" "$W/up.get" >/dev/null 2>&1 && return 0
  done
  return 1
}
up_sources() { # DIR: changes the sources there. What does not have the new version yet stays as it is
  : >"$W/up.map"; UPSTAY=""
  up_pairs "$1" >"$W/up.all"
  if [ -s "$W/up.odd" ]; then UPWHY="een repo-instelling is te bijzonder om vanzelf aan te passen: $(head -n 1 "$W/up.odd")"; return 1; fi
  main=""
  while read -r url suite; do
    to=""
    case $suite in "$UPOLD") to=$UPNEW ;; "$UPOLD"-*) to=$UPNEW-${suite#"$UPOLD"-} ;; "$UPOLD"/?*) to=$UPNEW/${suite#"$UPOLD"/} ;; esac
    real=$url
    case $url in mirror+file:*) real=$(sed -nE 's/^[[:space:]]*(https?:[^[:space:]]+).*/\1/p' "$R/${url#*file:}" 2>/dev/null | head -n 1) ;; mirror+http*) real=${url#mirror+} ;; esac      # the cloud images of Debian have a list of mirrors
    if [ -z "$UPUB" ] && base_repo "$real/"; then
      case $suite in stable | oldstable) to=$UPNEW ;; stable-* | oldstable-*) to=$UPNEW-${suite#*stable-} ;; esac
    fi
    case $real/ in
      *//*debian.org/* | *//archive.ubuntu.com/* | *//*.archive.ubuntu.com/* | *//security.ubuntu.com/* | *//ports.ubuntu.com/* | *//mirrors.ubuntu.com/*) ;;
      *) if [ -n "$to" ] && ! up_has "$real" "$to" </dev/null; then      # an address that ends in /debian may be of anybody
          to=""
          if [ -n "$UPUB" ]; then     # Ubuntu turns off what does not come along. Its own mirror is known by its updates, and without that one it does not go on
            if grep -qxF -e "$url $UPOLD-updates" -e "$url $UPOLD-security" "$W/up.all"; then UPWHY="de server met pakketten heeft $suite nog niet voor $UPNEW: $real"; return 1; fi
            to=-
          fi
          UPSTAY="$UPSTAY$(echo "$real" | sed -e 's#^[a-z+]*://##' -e 's#/.*##') "
        fi ;;
    esac
    [ "$to" = "$UPNEW" ] && base_repo "$real/" && main=1
    [ -n "$to" ] && echo "$url $suite $to" >>"$W/up.map"
  done <"$W/up.all"
  [ -n "$main" ] || { UPWHY="de repo van $UPNAME zelf is niet gevonden in de instellingen van apt"; return 1; }
  for f in "$1/sources.list" "$1"/sources.list.d/*.list "$1"/sources.list.d/*.sources; do
    [ -f "$f" ] || continue
    case $f in
      *.sources) awk -v M="$W/up.map" -v FW="$UPFW" 'BEGIN{while((getline l <M)>0){split(l,p," ");to[p[1] " " p[2]]=p[3]}; RS="";FS="\n"}
        { u="";s="";c=""
          for(i=1;i<=NF;i++) { l=tolower($i); v=$i; sub(/^[^:]*:[ \t]*/,"",v); sub(/[ \t\r]+$/,"",v); if (l ~ /^uris:/) u=v; if (l ~ /^suites:/) s=v }
          n=split(u,a,/[ \t]+/); m=split(s,b,/[ \t]+/); new=""; hit=0; off=0
          for(j=1;j<=m;j++) { t=b[j]; good=1; for(i=1;i<=n;i++) { x=to[a[i] " " b[j]]; if (x == "") good=0; if (x == "-") off=1; if (good) y=x }
            if (good && n) { t=y; hit=1 }
            new=new (j>1?" ":"") t }
          if (NR>1) print ""
          if (off) { print "Enabled: no"; for(i=1;i<=NF;i++) if (tolower($i) !~ /^enabled:/) print $i; next }
          for(i=1;i<=NF;i++) { l=tolower($i)
            if (hit && l ~ /^uris:/) { x=$i; gsub(/archive\.debian\.org/,"deb.debian.org",x); print x }      # the new version is not in the archive
            else if (hit && l ~ /^suites:/) print "Suites: " new
            else if (hit && FW && l ~ /^components:/ && l ~ /non-free/ && l !~ /non-free-firmware/ && u ~ /debian/) print $i " non-free-firmware"
            else print $i } }' "$f" >"$W/up.new" ;;
      *) awk -v M="$W/up.map" -v FW="$UPFW" 'BEGIN{while((getline l <M)>0){split(l,p," ");to[p[1] " " p[2]]=p[3]}}
        /^[ \t]*deb(-src)?[ \t]+(\[[^]]*\][ \t]*)?cdrom:/ {print "# " $0; next}
        /^[ \t]*deb(-src)?[ \t]/ { l=$0; match(l,/^[ \t]*deb(-src)?[ \t]+(\[[^]]*\][ \t]*)?/); h=substr(l,1,RLENGTH); r=substr(l,RLENGTH+1); split(r,p,/[ \t]+/)
          k=p[1] " " p[2]
          if (to[k] == "-") { print "# " $0; next }
          if (k in to && to[k] != "") { rest=substr(r,length(p[1])+1); sub(/^[ \t]+/,"",rest); rest=substr(rest,length(p[2])+1)
            if (FW && p[1] ~ /debian/ && rest ~ /non-free/ && rest !~ /non-free-firmware/) sub(/non-free/,"non-free non-free-firmware",rest)
            sub(/archive\.debian\.org/,"deb.debian.org",p[1]); print h p[1] " " to[k] rest; next } }
        {print}' "$f" >"$W/up.new" ;;
    esac
    [ -s "$W/up.new" ] && ! cmp -s "$W/up.new" "$f" || continue
    [ "$1" = "$R/etc/apt" ] && keep_copy "$f"
    cat "$W/up.new" >"$f"
  done
}
up_guard() { # is anything important leaving that does not come back under a new name?
  awk '/^(Remv|Purg) /{print $2}' "$W/sim" >"$W/remv"
  awk '/^Inst /{print $2}' "$W/sim" | sed -E 's/[-]?[0-9][0-9.]*//' | sort -u >"$W/up.in"      # php8.2-fpm becomes php8.4-fpm
  BAD=""
  for p in $(grep -E "$PROTECT" "$W/remv"); do
    grep -qxF -e "$(echo "$p" | sed -E 's/[-]?[0-9][0-9.]*//')" "$W/up.in" || BAD="$BAD$p "
  done
  [ -z "$BAD" ]
}
up_room() { # MB that the upgrade takes: what is fetched, what it adds, and half a GB to move
  # shellcheck disable=SC2086
  apt-get $LISTO -q -o Debug::NoLocking=1 --assume-no full-upgrade $UPADD 2>/dev/null | awk '
    function mb(n,u) { gsub(/,/,"",n); return u ~ /^k/ ? n/1000 : u ~ /^G/ ? n*1000 : u ~ /^M/ ? n : 0 }
    /^Need to get/ { g=mb($4,$5); sub(/^.*\//,"",$5); hit=1 }
    /^After this operation/ && /will be used/ { e=mb($4,$5) }
    END { printf "%d", hit ? g+e+500 : 3000 }'
}
up_check() { # everything that has to be right beforehand; UPWHY says what is not
  UPWHY=""
  UPNAME="" UPUB="" UPADD=""
  case $ID in debian) UPNAME=Debian ;; ubuntu) UPNAME=Ubuntu UPUB=1 ;; *) UPWHY="dit is geen Debian of Ubuntu"; return 1 ;; esac
  UPNEW=$(up_next "$UPOLD")
  [ -n "$UPNEW" ] || { UPWHY="voor deze versie van $UPNAME is er geen upgrade"; return 1; }
  [ -x "$R/usr/lib/apt/apt-helper" ] || { UPWHY="apt is niet compleet"; return 1; }
  UPFW=""; [ "$UPNEW" = bookworm ] && UPFW=1
  [ "$UPNEW" = trixie ] && [ "$(dpkg --print-architecture 2>/dev/null)" = i386 ] && { UPWHY="Debian 13 bestaat niet meer voor 32 bits (i386)"; return 1; }
  p=$(dpkg-query -W -f='${db:Status-Abbrev}|${Package}\n' 2>/dev/null | sed -nE 's/^ii *\|(pve-manager|proxmox-ve|proxmox-backup-server|proxmox-mailgateway(-container)?|pmg-api|proxmox-datacenter-manager)$/\1/p' | head -n 1)
  [ -z "$p" ] || { UPWHY="$p heeft een eigen handleiding voor een nieuwe hoofdversie"; return 1; }
  [ -z "$PANEL" ] || { UPWHY="cPanel of Plesk bepaalt zelf op welk systeem het draait"; return 1; }
  healthy_dpkg || { UPWHY="apt/dpkg is kapot, kies eerst Repareren"; return 1; }
  p=$(held_now | tr '\n' ' ')
  [ -z "$p" ] || { UPWHY="pakketten staan vast en houden de upgrade tegen: $p"; return 1; }
  [ -z "$HOLD" ] || { UPWHY="de instellingen houden software vast op deze machine: $HOLD"; return 1; }
  p=$(grep -lsE "^[^#]*(n=|a=)?($UPOLD|oldstable)" "$R/etc/apt/preferences" "$R"/etc/apt/preferences.d/* 2>/dev/null | head -n 1)
  [ -z "$p" ] || { UPWHY="${p#"$R"} legt de oude versie van $UPNAME vast"; return 1; }
  [ -z "$UPUB" ] || up_ubuntu
}
up_ubuntu() { # what the release upgrader of Ubuntu refuses or adds for a server, see DistUpgradeQuirks.py in it
  in_=$(installed)
  p=$(echo "$in_" | grep -xE '([a-z]*ubuntu[a-z]*|ubuntu-[a-z]+)-desktop(-minimal)?' | head -n 1)
  [ -z "$p" ] || { UPWHY="dit kan alleen met Ubuntu Server, hier staat ook een bureaublad op: $p"; return 1; }
  if echo "$in_" | grep -qx rabbitmq-server; then UPWHY="RabbitMQ start niet vanzelf in de nieuwe versie, zet dat eerst zelf over"; return 1; fi
  if echo "$in_" | grep -qx ufw && echo "$in_" | grep -qxE 'iptables-persistent|netfilter-persistent'; then      # one of the two would leave, and with it a firewall
    UPWHY="ufw en iptables-persistent gaan in de nieuwe versie niet samen, verwijder er eerst een van de twee"; return 1
  fi
  for x in bin sbin lib; do
    [ ! -d "$R/$x" ] || [ -L "$R/$x" ] || { UPWHY="deze machine heeft nog een oude indeling van mappen, installeer eerst het pakket usrmerge"; return 1; }
  done
  for x in /var/lib/docker/aufs /var/snap/docker/common/var-lib-docker/aufs; do
    [ ! -d "$R$x" ] || { UPWHY="Docker gebruikt hier nog aufs, dat bestaat niet meer in de nieuwe versie: $x"; return 1; }
  done
  # The DNS resolver is a package of its own since then. Where it is in use it has to come along at once, or no name is found any more
  if systemctl is-enabled systemd-resolved 2>/dev/null | grep -qx enabled; then UPADD=systemd-resolved; fi
}
up_ready() { # right before the new packages come, also from the release upgrader of Ubuntu
  if [ -r "$R/etc/cloud/build.info" ] && installed | grep -qx grub-pc; then      # a cloud image has no disk chosen for the boot loader, and nobody to ask
    printf 'grub-pc grub-efi/cloud_style_installation boolean true\ngrub-pc grub-pc/cloud_style_installation boolean true\n' | debconf-set-selections || true
  fi
  [ -n "$UPADD" ] && systemctl is-active --quiet systemd-resolved || return 0
  # Names have to be found while the resolver itself is replaced: until the restart straight from the DNS server
  mkdir -p "$R/run/systemd/resolved.conf.d" && printf '[Resolve]\nDNSStubListener=no\n' >"$R/run/systemd/resolved.conf.d/nightshift.conf" && systemctl restart systemd-resolved || true
}
up_plan() { # with the sources and lists that LISTO points to: does it fit?
  # shellcheck disable=SC2086
  sim full-upgrade $UPADD || { UPWHY="apt kan de upgrade niet berekenen: $(grep -E '^(E:| .* : )' "$W/sim" | head -n 2 | tr '\n' ' ')"; return 1; }
  grep -qE "^Inst base-files .*\(" "$W/sim" || { UPWHY="de repo van $UPNAME $UPNEW geeft geen nieuw systeem"; return 1; }
  up_guard || { UPWHY="de upgrade zou verwijderen: $BAD"; return 1; }
  need=$(up_room); f=$(free_mb "$R/var"); g=$(free_mb "$R/")
  [ "${g:-999999}" -ge "${f:-999999}" ] || f=$g
  [ "${f:-999999}" -ge "${need:-3000}" ] || { UPWHY="te weinig ruimte: de upgrade vraagt ongeveer $need MB en er is $f MB vrij"; return 1; }
  if grep -qE '^Inst linux-image-' "$W/sim" && [ "$(df -P "$R/boot" 2>/dev/null | awk 'NR==2{print $1}')" != "$(df -P "$R/" 2>/dev/null | awk 'NR==2{print $1}')" ]; then
    b=$(free_mb "$R/boot")
    [ "${b:-999}" -ge 200 ] || { UPWHY="te weinig ruimte op /boot ($b MB) voor een nieuwe kernel"; return 1; }
  fi
}
up_run() { # one step, with a second attempt after repairing
  phase "updaten"
  apt_run -o APT::Status-Fd=3 "$@" && return 0
  UPWHY=$(grep -E '^E: |^dpkg: error' "$W/out" | head -n 1)
  phase "repareren"
  log "upgrade mislukt, repareren en nog een keer proberen"
  repair
  phase "updaten"
  sim "$@" && up_guard && apt_run -o APT::Status-Fd=3 "$@"
}
# The originals are kept apart. Nothing changed yet? Then they go back at once. Broken off halfway? Then $D/upgrade.open tells where they are:
# ordinary updates wait, and the next attempt starts from them.
up_orig() { # DIR: puts the originals in DIR
  for f in "$UPBK"/*; do
    case $f in */sources.list) cat "$f" >"$1/sources.list" ;; *.list | *.sources) [ -f "$f" ] && cat "$f" >"$1/sources.list.d/${f##*/}" ;; esac      # keys are kept there too
  done
}
up_undo() {
  [ -n "$UPDUE" ] || return 0
  UPDUE=""
  up_orig "$R/etc/apt"
  rm -f "$D/upgrade.undo"
}
up_open() { # is there one that was broken off? Sets UPBK
  UPBK=""
  [ -s "$D/upgrade.open" ] || return 1
  read -r x UPBK <"$D/upgrade.open"
  [ -d "$UPBK" ]
}
up_after() { # what the release notes warn about; x is the new version
  if grep -qsE '^[^#[:space:]]' "$R/etc/crypttab" && [ "$x" = trixie ] && ! dpkg-query -W -f='${db:Status-Abbrev}' systemd-cryptsetup 2>/dev/null | grep -q '^ii'; then
    apt_run install systemd-cryptsetup || return 1
  fi
  if [ "$x" = trixie ] && grep -qsE '^[^#;[:space:]]' "$R/etc/sysctl.conf" && [ ! -e "$R/etc/sysctl.d/99-sysctl.conf" ]; then
    ln -sf ../sysctl.conf "$R/etc/sysctl.d/99-sysctl.conf"      # systemd no longer reads that file by itself
  fi
  return 0
}
up_wait() { # ordinary updates of a system that is still the old one, with the sources of the new one, would do the upgrade without its precautions
  up_open || return 0
  if [ "$(sed -nE 's/^VERSION_CODENAME="?([a-z]+).*/\1/p' "$R/etc/os-release")" = "$x" ]; then
    [ "$MODE" = check ] && return 0
    up_after && rm -f "$D/upgrade.open"
    return 0
  fi
  case $MODE in
    check) warn "de upgrade naar $x is halverwege gestopt, start hem opnieuw om hem af te maken" ;;
    repair) ;;
    *) finish failed "de upgrade naar $x is halverwege gestopt, start hem opnieuw om hem af te maken" ;;
  esac
}
up_main() {
  ID="" VERSION_CODENAME="" VERSION_ID="" PRETTY_NAME=""
  # shellcheck disable=SC1091
  . "$R/etc/os-release"
  UPOLD=${VERSION_CODENAME:-$(sed -nE 's/^VERSION=.*\(([a-z]+)\).*/\1/p' "$R/etc/os-release")}
  look=""; [ "$MODE" = uplook ] && look=1
  autoremove_rules
  phase "controleren"
  open=""; up_open && { open=1; [ -n "$look" ] || healthy_dpkg || repair; }
  up_check || finish failed "$UPWHY"
  UPX=""; [ -z "$UPUB" ] || UPX="-o APT::Get::Always-Include-Phased-Updates=true"      # half of an update that is spread out does not fit together
  # 1. next to the system, nothing changes here
  X=$D/upgrade; rm -rf "$X"; mkdir -p "$X/etc" "$X/lists/partial" "$X/cache/archives/partial"
  f=$(free_mb "$D")
  [ "${f:-999999}" -ge 1000 ] || finish failed "te weinig ruimte: er is $f MB vrij"
  cp -p "$R/etc/apt/sources.list" "$X/etc/" 2>/dev/null; mkdir -p "$X/etc/sources.list.d"; cp -p "$R"/etc/apt/sources.list.d/* "$X/etc/sources.list.d/" 2>/dev/null
  [ -z "$open" ] || up_orig "$X/etc"
  up_sources "$X/etc" || { rm -rf "$X"; finish failed "$UPWHY"; }
  LISTO="-o Dir::Etc::sourcelist=$X/etc/sources.list -o Dir::Etc::sourceparts=$X/etc/sources.list.d -o Dir::State::lists=$X/lists -o Dir::Cache=$X/cache $UPX"
  mode0=$MODE; MODE=check       # looking repairs nothing
  refresh || { rm -rf "$X"; finish failed "geen enkele repo bereikbaar"; }
  MODE=$mode0
  up_plan; rc=$?
  up=$INST
  LISTO=$UPX
  rm -rf "$X"
  [ $rc -eq 0 ] || finish failed "$UPWHY"
  if [ -n "$UPSTAY" ] && [ -n "$UPUB" ]; then warn "nog geen versie voor $UPNEW, deze repo gaat uit: $UPSTAY"
  elif [ -n "$UPSTAY" ]; then warn "nog geen versie voor $UPNEW, deze repo blijft op $UPOLD staan: $UPSTAY"; fi
  set_s inst "$up"; set_s upto "$UPNEW"
  [ -n "$look" ] && finish ok "$up pakketten, van $UPOLD naar $UPNEW"

  # 2. everything of the old version first, that is how Debian wants it. Its repo may be gone already, that does no harm
  snap_health base
  pk_vers >"$W/pk0"
  touch "$W/start"
  before_cmd
  changed
  dpkg_light
  phase "pakketlijsten"
  if [ -z "$open" ] && refresh; then
    if sim full-upgrade && guard "$MAXREM" && [ "$INST" -gt 0 ] && ! up_run full-upgrade; then
      healthy_dpkg || finish failed "upgrade mislukt: ${UPWHY:-zie het log}"
      log "niet alles van de oude versie is nog op te halen, dat houdt de upgrade niet tegen"
    fi
  fi
  # 3. now for real
  phase "pakketlijsten"
  if [ -n "$open" ]; then up_orig "$R/etc/apt"; else UPBK=$BK-upgrade; rm -rf "$UPBK"; mkdir -p "$UPBK"; fi
  BK=$UPBK UPDUE=1
  echo "$UPBK" >"$D/upgrade.undo"      # a power cut from here on: the next task puts the sources back
  up_sources "$R/etc/apt" || finish failed "$UPWHY"
  refresh || finish failed "geen enkele repo bereikbaar"
  phase "simuleren"
  up_plan || finish failed "$UPWHY"
  grep -E '^(Inst|Remv|Purg) ' "$W/sim"
  cp "$W/remv" "$W/up.remv"
  echo "$UPNEW $UPBK" >"$D/upgrade.open"; UPDUE=""; rm -f "$D/upgrade.undo"
  [ -z "$UPUB" ] || up_ready
  up_run upgrade --without-new-pkgs || log "de eerste, kleine stap lukte niet helemaal: ${UPWHY:-}"
  # shellcheck disable=SC2086
  up_run full-upgrade $UPADD || finish failed "upgrade mislukt: ${UPWHY:-zie het log}"
  sim full-upgrade
  if [ "$INST" -gt 0 ] && up_guard; then up_run full-upgrade; fi
  healthy_dpkg || finish failed "apt/dpkg is na de upgrade niet in orde, zie het log"
  # 4. what the release notes warn about
  x=$UPNEW; up_after || finish failed "systemd-cryptsetup ontbreekt, zonder dat pakket gaat een versleutelde schijf niet open"
  VERSION_CODENAME=""
  # shellcheck disable=SC1091
  . "$R/etc/os-release"
  [ "$VERSION_CODENAME" = "$UPNEW" ] || finish failed "na de upgrade is dit nog steeds $VERSION_CODENAME"
  rm -f "$D/upgrade.open"
  apt-get clean >/dev/null 2>&1
  uprem=$(while read -r p; do dpkg-query -W -f='${db:Status-Abbrev}' "$p" 2>/dev/null | grep -q '^ii' || printf '%s ' "$p"; done <"$W/up.remv")      # some only leave for a moment, to come back newer
  set_s updated "$up"; set_s upremoved "$uprem"
  for p in $(echo "$uprem" | tr ' ' '\n' | sed -nE 's/^php([0-9.]+)-fpm$/\1/p'); do      # the site still points to the socket of the old version
    f=$(grep -rlsE "php$p-fpm" "$R/etc/nginx" "$R/etc/apache2" "$R/etc/caddy" "$R/etc/lighttpd" 2>/dev/null | grep -v -e '-available/' | head -n 4 | tr '\n' ' ')
    [ -n "$f" ] && warn "PHP $p is vervangen, maar hier staat hij nog: $f"
  done
  p=$(dpkg-query -W -f='${db:Status-Abbrev}|${Package}\n' 2>/dev/null | sed -nE 's/^ii *\|(postgresql-[0-9]+)$/\1/p' | tr '\n' ' ')
  case $p in *' '*' '*) warn "PostgreSQL draait door op de oude versie, zet hem zelf over met pg_upgradecluster: $p" ;; esac
  cf=$(find "$R/etc" \( -name '*.dpkg-dist' -o -name '*.ucf-dist' \) -cnewer "$W/start" 2>/dev/null | head -n 8 | tr '\n' ' ')
  [ -n "$cf" ] && warn "nieuwe standaardconfig om te vergelijken: $cf"
  after_cmd ok
  set_s mustboot 1; set_s reboot 1       # whether all is well only shows after the restart
  finish ok "van $UPOLD naar $UPNEW, $up pakketten"
}

# ---------- main task ----------
main() {
  MODE=$1; shift
  ROLE=lxc MAXREM=10 AUTOREMOVE=1 ENTP="" REPAIRED="" FINISHED=""
  AGENTS="" PANEL="" ARKEEP="" BK=$D/repo-backup/$(date +%Y%m%d-%H%M%S)
  GONE="" secauto="" OLDL="" KAPOT="" EXTRAS="" N_DOCKER=0 N_SNAP=0 N_FLATPAK=0 UNKNOWN=0
  UPDUE="" UPBK="" PACX="" PACBOX="" DNFX="" RPX="" NAMES="" BASE="" FW="" KAP="" later=0
  N_APP=0 APPHINT="" APPOFF="" ONLY="" CURE="" SAME=""
  OFF="" SEC="" SVC="" TRIM="" PRUNE="" OLD="" RESTC="" LEFT=0 LEFTWHY="" HOLD="" DROP="" NEED="" NEEDI="" PRE="" POST="" POSTDUE="" BEGUN="" ADDED="" HELD=""
  for a; do
    case $a in
      role=*) ROLE=${a#*=} ;; maxrem=*) MAXREM=${a#*=} ;; autoremove=*) AUTOREMOVE=${a#*=} ;;
      extras=*) EXTRAS=${a#*=} ;;
      off=*) OFF=${a#*=} ;; sec=*) SEC=${a#*=} ;; svc=*) SVC=${a#*=} ;; trim=*) TRIM=${a#*=} ;; prune=*) PRUNE=${a#*=} ;; old=*) OLD=${a#*=} ;; rest=*) RESTC=${a#*=} ;;
      hold=*) HOLD=${a#*=} ;; drop=*) DROP=${a#*=} ;; need=*) NEED=${a#*=} ;; needi=*) NEEDI=${a#*=} ;;
      appoff=*) APPOFF=${a#*=} ;; only=*) ONLY=${a#*=} ;; cure=*) CURE=${a#*=} ;; same=*) SAME=${a#*=} ;;
      pre=*) PRE=${a#*=} ;; post=*) POST=${a#*=} ;;
      proxy=*) by_proxy "${a#*=}" ;;
      naam=*) PVU_NAAM=${a#*=}; export PVU_NAAM ;; nr=*) PVU_NUMMER=${a#*=}; export PVU_NUMMER ;;
    esac
  done
  PRE=${PRE:-$(cat "$W/pre" 2>/dev/null)} POST=${POST:-$(cat "$W/post" 2>/dev/null)}
  [ "$MODE" = repair ] && OFF=""
  [ "$ROLE" = host ] && EXTRAS=""     # on a Proxmox host only apt
  trap '' HUP
  trap 'exit 143' TERM INT
  trap on_exit EXIT
  exec >>"$W/log" 2>&1 </dev/null
  echo $$ >"$W/pid"
  set_s state running
  oom_count >"$W/oom"
  hold_off            # from a previous time that was broken off halfway
  if [ -s "$D/upgrade.undo" ]; then UPBK=$(cat "$D/upgrade.undo"); UPDUE=1; up_undo; fi
  if [ -s "$D/post.due" ]; then p=$POST; POST=$(cat "$D/post.due"); POSTDUE=1; after_cmd ok; POST=$p; fi
  hold_list
  [ "$MODE" = remove ] && [ -n "$RESTC" ] && [ "$ROLE" != host ] && dk_drop
  [ "$MODE" = apps ] && app_main
  case $MODE in uplook | upgrade) up_main ;; esac
  is_alpine && apk_main
  is_rp && { [ "$PM" = pkg ] && fw_kind; rp_main; }
  up_wait
  autoremove_rules

  if [ "$MODE" = check ]; then
    mkdir -p "$D/lists/partial" "$D/cache/archives/partial"
    # Start with the lists that are already there, then apt only fetches what is new
    if ! ls "$D"/lists/*_* >/dev/null 2>&1; then
      room=$(free_mb "$D")
      [ "${room:-999}" -lt 400 ] && OLDL=1
      [ "${room:-0}" -gt 1024 ] && cp -p "$R"/var/lib/apt/lists/*_* "$D/lists/" 2>/dev/null
    fi
    # Looking only does not have to wait long for a repo that does not answer
    APTO="$APTO -o Acquire::Retries=1 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15"
    LISTO="-o Dir::State::lists=$D/lists -o Dir::Cache=$D/cache"
    if [ -n "$OLDL" ]; then     # own lists would fill up the disk
      LISTO="-o Dir::Cache=$D/cache"
      warn "nog maar $room MB vrij, gekeken met de pakketlijsten die er al stonden"
    fi
    phase "controleren"
    fix_enterprise
    remove_agents
    room_note
    if ! healthy_dpkg; then
      KAPOT=1
      if uit pkgs; then warn "apt/dpkg is kapot, vanzelf repareren staat uit"
      else set_s broken 1; warn "apt/dpkg is kapot: 'run' of 'repair' probeert dit te herstellen"; fi
    fi
    [ -n "$OLDL" ] || refresh || finish failed "geen enkele repo bereikbaar"
    need_pkgs
    if ! sim full-upgrade && [ -z "$KAPOT" ]; then
      finish failed "apt kan geen upgrade berekenen: $(grep '^E:' "$W/sim" | head -n 1)"
    fi
    rem=$REMV
    held_note
    up=$(inst_free | grep -c .)
    sec_list
    nsec=$(grep -c . "$W/sec")
    set_s sec "$nsec"
    rest=0
    if [ "$SEC" = 1 ]; then rest=$((up - nsec)); up=$nsec; set_s later "$rest"; fi
    set_s inst "$up"
    pk_ready
    guard "$MAXREM" || warn "upgrade wil te veel of belangrijke pakketten verwijderen: ${BAD:-$rem stuks}"
    set_s upremoved "$(awk '/^(Remv|Purg) /{print $2}' "$W/sim" | tr '\n' ' ')"
    log "beschikbaar:"; grep '^Inst ' "$W/sim"
    clean=""
    # shellcheck disable=SC2086
    if [ "$AUTOREMOVE" = 1 ] && sim autoremove $ARKEEP && [ "$REMV" -gt 0 ]; then
      if guard 25; then
        set_s autorem "$REMV"
        set_s removed "$(tr '\n' ' ' <"$W/remv")"
        clean=", $REMV op te ruimen"
      else
        warn "autoremove wordt overgeslagen, wil te veel of belangrijke pakketten weghalen: ${BAD:-$REMV stuks}"
      fi
    fi
    unused_note
    left_step
    if [ "$LEFT" -gt 0 ]; then
      k=$(sed -n 's/^autorem=//p' "$W/status")
      set_s removed "$([ -n "$k" ] && sed -n 's/^removed=//p' "$W/status")$(tr '\n' ' ' <"$W/left")"
      set_s autorem $((${k:-0} + LEFT))
      clean=", $((${k:-0} + LEFT)) op te ruimen"
    fi
    [ "$OLD" = 1 ] && phase "controleren"
    services_step
    extras_check
    extra_report
    prune_images
    n=$((N_DOCKER + N_SNAP + N_FLATPAK))
    [ $n -eq 0 ] && [ "$UNKNOWN" = 1 ] && set_s unknown 1
    set_s extra $((n + N_APP))
    set_s apn $N_APP
    reboot_needed && set_s reboot 1
    reboot_note
    if [ "$SEC" = 1 ]; then finish ok "$up beveiligingsupdates beschikbaar$clean$(agents_text "te verwijderen")"; fi
    finish ok "$up updates$(extras_text) beschikbaar$clean$(agents_text "te verwijderen")"
  fi

  snap_health base
  pk_vers >"$W/pk0"
  dpkg_light
  if [ "$MODE" = remove ]; then     # only remove software, nothing else
    MODE=check; remove_agents; MODE=remove
    found=$AGENTS; AGENTS=""
    set_s agents ""
    [ -n "$found" ] || [ "$OLD" = 1 ] || finish uptodate "staat hier niet op"
    rm -f "$W/warn"
    phase "repareren"
    repair || finish failed "apt/dpkg is kapot en kon niet worden gerepareerd, niets verwijderd"
    remove_agents
    if [ "$OLD" = 1 ]; then     # with fresh lists, otherwise a package wrongly seems to have no repo
      phase "pakketlijsten"
      refresh || finish failed "geen enkele repo bereikbaar"
      left_step
    fi
    phase "nacontrole"
    health_check "het verwijderen"
    [ "$AGENTS" = "$found" ] || finish failed "niet alles kon worden verwijderd, zie LET OP"
    [ -z "$LEFTWHY" ] || finish failed "$LEFTWHY"
    if [ "$LEFT" -gt 0 ]; then
      [ "$LEFT" = 1 ] && n="1 oude bibliotheek weggehaald" || n="$LEFT oude bibliotheken weggehaald"
      finish ok "$n${AGENTS:+, $(samen "$AGENTS") verwijderd}"
    fi
    [ -n "$found" ] || finish uptodate "geen oude bibliotheken om weg te halen"
    finish ok "$(samen "$AGENTS") verwijderd"
  fi
  if [ "$ROLE" = host ]; then
    phase "configuratie bewaren"
    mkdir -p "$D/host-backup"; chmod 700 "$D/host-backup"
    (umask 077; tar czf "$D/host-backup/etc-$(date +%Y%m%d-%H%M%S).tar.gz" -C "$R/" etc 2>/dev/null
     dpkg-query -W >"$D/host-backup/pakketten-$(date +%Y%m%d-%H%M%S).txt")
    for pat in etc pakketten; do
      ls -1t "$D/host-backup/$pat"-* 2>/dev/null | tail -n +6 | while IFS= read -r o; do rm -f "$o"; done
    done
  fi

  phase "repareren"
  make_room
  fix_enterprise
  repair; repair_rc=$?
  [ $repair_rc -ne 0 ] && uit pkgs && finish failed "apt/dpkg is kapot en vanzelf repareren staat uit: kies Repareren"
  [ "$MODE" = update ] && [ $repair_rc -eq 0 ] && remove_agents
  phase "pakketlijsten"
  if ! refresh; then
    finish failed "geen enkele repo bereikbaar"
  fi
  # Sometimes repairing only works with fresh package lists
  if [ $repair_rc -ne 0 ]; then
    phase "repareren"
    repair || finish failed "apt/dpkg kon niet worden gerepareerd, zie het log"
    [ "$MODE" = update ] && remove_agents
  fi
  [ "$MODE" = repair ] && finish ok "apt/dpkg en repo's in orde"
  if [ -s "$W/hold" ]; then      # before anything is installed: new software may pull along what is held
    sim full-upgrade
    held_note
    hold_on
  fi
  need_pkgs

  phase "simuleren"
  sim full-upgrade || finish failed "apt kan geen upgrade berekenen: $(grep '^E:' "$W/sim" | head -n 1)"
  up=$INST
  set -- full-upgrade
  if ! guard "$MAXREM"; then
    if [ "$ROLE" = host ]; then
      finish failed "upgrade wil belangrijke pakketten verwijderen: ${BAD:-$REMV stuks}; host niet bijgewerkt"
    fi
    warn "volledige upgrade zou verwijderen: ${BAD:-$REMV pakketten}; alleen veilige updates gedaan"
    set -- upgrade --with-new-pkgs
    sim "$@"; up=$INST
  fi
  secauto=""
  if [ "$SEC" = 1 ]; then
    all=$up
    sec_list
    up=0
    if [ -s "$W/sec" ]; then
      # shellcheck disable=SC2046
      set -- install --only-upgrade $(cat "$W/sec")
      sim "$@" || finish failed "apt kan geen beveiligingsupdates berekenen: $(grep '^E:' "$W/sim" | head -n 1)"
      guard "$MAXREM" || finish failed "beveiligingsupdates willen te veel of belangrijke pakketten verwijderen: ${BAD:-$REMV stuks}; niets bijgewerkt"
      up=$INST
      # Whoever is named here must not suddenly look installed by hand to apt
      secauto=$(apt-mark showauto 2>/dev/null | grep -xFf "$W/sec" | tr '\n' ' ')
    fi
    [ $((all - up)) -gt 0 ] && warn "$((all - up)) gewone updates wachten, alleen beveiliging is bijgewerkt"
  fi
  grep -E '^(Inst|Remv|Purg) ' "$W/sim"
  if [ -n "$BOOTMB" ] && [ "$BOOTMB" -lt 100 ] && grep -qE '^Inst (linux-image|proxmox-kernel|pve-kernel)-' "$W/sim"; then
    finish failed "te weinig ruimte op /boot ($BOOTMB MB) voor een nieuwe kernel, niets bijgewerkt: verwijder eerst oude kernels"
  fi
  uprem=$(awk '/^(Remv|Purg) /{print $2}' "$W/sim" | tr '\n' ' ')
  [ "$SEC" = 1 ] || sec_list
  cp "$W/sec" "$W/secd"
  pk_ready
  touch "$W/start"

  if [ "$up" -gt 0 ]; then
    # All packages together, plus the largest one unpacked next to the old version
    # shellcheck disable=SC2086
    need=$(apt-get $LISTO -qq -o Debug::NoLocking=1 --print-uris "$@" 2>/dev/null | awk '$3 ~ /^[0-9]+$/{s+=$3; if ($3>m) m=$3} END{printf "%d", (s+4*m)/1048576}')
    f=$(free_mb "$R/var")
    [ "${f:-999999}" -ge "${need:-0}" ] || finish failed "te weinig ruimte: deze updates vragen ongeveer $need MB en er is $f MB vrij, niets bijgewerkt"
    before_cmd
    phase "updaten"
    changed
    if ! apt_run -o APT::Status-Fd=3 "$@"; then
      err=$(grep -E '^E: |^dpkg: error' "$W/out" | head -n 1)
      phase "repareren"
      log "upgrade mislukt, repareren en nog een keer proberen"
      repair
      phase "updaten"
      # After half an upgrade apt may choose another solution: check again
      sim "$@" || finish failed "upgrade mislukt: ${err:-zie het log}"
      guard "$MAXREM" || finish failed "upgrade mislukt, een tweede poging zou verwijderen: ${BAD:-$REMV pakketten}"
      uprem="$uprem$(tr '\n' ' ' <"$W/remv")"
      apt_run -o APT::Status-Fd=3 "$@" || finish failed "upgrade mislukt: ${err:-zie het log}"
    fi
    healthy_dpkg || finish failed "apt/dpkg is na de upgrade niet in orde, zie het log"
  fi
  set_s updated "$up"
  [ "$up" -gt 0 ] && set_s upremoved "$uprem"

  phase "opruimen"
  [ "$AUTOREMOVE" = 1 ] && autoremove_safe
  left_step
  [ "$OLD" = 1 ] && phase "opruimen"
  apt-get autoclean >/dev/null 2>&1

  extras_update
  prune_images
  trim_disk
  services_step
  after_cmd ok

  phase "nacontrole"
  sim full-upgrade
  sec_list
  pk_ready
  [ "$INST" -gt 0 ] && [ "$SEC" != 1 ] && warn "$INST pakket(ten) nog niet bijgewerkt (tegengehouden of gefaseerd): $(awk '/^Inst /{print $2}' "$W/sim" | head -n 8 | tr '\n' ' ')"
  unused_note
  touch "$D/hold.mine"
  hold=$(held_now | grep -vxFf "$D/hold.mine" | tr '\n' ' ')
  [ -n "$hold" ] && warn "op hold gezet: $hold"
  cf=$(find "$R/etc" \( -name '*.dpkg-dist' -o -name '*.ucf-dist' \) -cnewer "$W/start" 2>/dev/null | head -n 8 | tr '\n' ' ')
  [ -n "$cf" ] && warn "nieuwe standaardconfig om te vergelijken: $cf"
  has_extra apps && app_step
  extra_report
  reboot_needed && set_s reboot 1
  reboot_note
  health_check "de update"
  if [ "$ROLE" = host ]; then
    for s in pve-cluster pvedaemon pveproxy pvestatd; do
      systemctl is-active --quiet $s || { set_s health bad; warn "service $s draait niet"; }
    done
  fi
  if [ $((up + N_DOCKER + N_SNAP + N_FLATPAK)) -gt 0 ] || [ -n "$AGENTS$ADDED" ]; then
    finish ok "$up pakketten$(extras_text)$(added_text)$(agents_text verwijderd)${GONE:+, $(echo "$GONE" | wc -w | tr -d ' ') opgeruimd}"
  else finish uptodate "al bijgewerkt${GONE:+, $(echo "$GONE" | wc -w | tr -d ' ') opgeruimd}"; fi
}

case $1 in
  probe)
    (
      ID="" PRETTY_NAME="" VERSION_CODENAME="" VERSION_ID="" SUPPORT_END=""
      [ -r "$R/etc/os-release" ] && . "$R/etc/os-release"
      app=""
      have midclt && app="TrueNAS"
      [ -e "$R/run/ostree-booted" ] && app="${PRETTY_NAME:-$ID} (ostree)"
      case $ID in haos | hassos) app="Home Assistant OS" ;; vyos) app="VyOS" ;; esac
      [ -e "$R/etc/unifi-os" ] && app="UniFi OS"
      fam=other
      have apt-get && have dpkg && fam=debian
      is_alpine && fam=alpine
      if is_rp; then
        case $PM in dnf) fam=rpm ;; pacman) fam=arch ;; pkg) fam=bsd
          fw_kind && { fam=firewall; PRETTY_NAME="$FW $(fw_now)"; ID=$FW; }
          PRETTY_NAME=${PRETTY_NAME:-FreeBSD $(freebsd-version 2>/dev/null)} ;; esac
      fi
      printf 'os=%s\npretty=%s\nappliance=%s\nfamily=%s\nver=%s\nend=%s\n' "$ID" "$PRETTY_NAME" "$app" "$fam" "${VERSION_CODENAME:-$VERSION_ID}" "$SUPPORT_END"
      m=$R/var/lib/nightshift-backup          # touched by the backup script of whoever owns the machine
      [ -e "$m" ] && t=$(stat -c %Y "$m" 2>/dev/null || stat -f %m "$m" 2>/dev/null) && echo "saved=$(($(date +%s) - t))"
      grep -qsxE 'samba(:.*)?' "$R"/proc/[0-9]*/comm && echo dc=1         # only a domain controller runs this one, a file server has smbd
      :
    )
    ;;
  software)       # +name: chosen by hand, -name: came along, !name: belongs to the system
    mkdir -p "$D"
    if is_alpine; then
      sed 's/[=<>~@].*//' "$R/etc/apk/world" 2>/dev/null | tr ' ' '\n' | sort -u >"$D/soft.tmp"
      apk info 2>/dev/null | sort -u | awk 'FILENAME==ARGV[1]{w[$1]=1;next}{print "s=" ($1 in w?"+":"-") $1}' "$D/soft.tmp" -
    elif is_rp; then
      case $PM in
        dnf) dnf_ -q -C repoquery --userinstalled --qf '%{name}\n' 2>/dev/null || dnf_ -q repoquery --userinstalled --qf '%{name}\n' 2>/dev/null ;;
        pacman) pacman -Qeq 2>/dev/null ;;
        pkg) pkg query -e '%a = 0' '%n' 2>/dev/null ;;
      esac | sort -u >"$D/soft.tmp"
      rp_vers | awk '{print $1}' | sort -u | awk 'FILENAME==ARGV[1]{w[$1]=1;next}{print "s=" ($1 ~ /^(glibc.*|filesystem|setup|basesystem|kernel.*|linux|linux-firmware.*|systemd.*|rpm.*|dnf.*|base|FreeBSD-.*|(fedora|redhat|rocky|almalinux|centos)-.*)$/?"!":$1 in w?"+":"-") $1}' "$D/soft.tmp" -
    else
      apt-mark showmanual 2>/dev/null | sort -u >"$D/soft.tmp"
      dpkg-query -W -f='${db:Status-Abbrev}|${Package}|${Priority}|${Essential}\n' 2>/dev/null |
        awk -F'|' 'FILENAME!="-"{w[$1]=1;next} substr($1,2,1)=="i" {
          print "s=" ($4=="yes" || $3 ~ /^(required|important)$/ ? "!" : $2 in w ? "+" : "-") $2}' "$D/soft.tmp" - | sort -u
    fi
    rm -f "$D/soft.tmp"
    echo eof=1
    ;;
  start)
    shift
    n=0         # the round before has said it is done, but its process is not gone yet: that takes a moment on a slow machine
    while [ $n -lt 10 ] && alive && grep -q '^state=done' "$W/status" 2>/dev/null; do sleep 1; n=$((n + 1)); done
    alive && { echo busy; exit 75; }
    rm -rf "$W"; mkdir -p "$W"; chmod 700 "$W"
    : >"$W/log"
    set_s state start
    for a; do       # what you run yourself may hold a password: not in the list of processes for as long as the update takes
      shift
      case $a in
        pre=*) printf '%s' "${a#*=}" >"$W/pre" ;;
        post=*) printf '%s' "${a#*=}" >"$W/post" ;;
        stdin=1) while IFS= read -r x; do case $x in pre=*) printf '%s' "${x#*=}" >"$W/pre" ;; post=*) printf '%s' "${x#*=}" >"$W/post" ;; esac; done ;;
        *) set -- "$@" "$a" ;;
      esac
    done
    for a; do case $a in id=*) set_s id "${a#*=}" ;; esac; done
    if [ -d /run/systemd/system ] && have systemd-run &&
      systemd-run --quiet --collect -p KillMode=process --unit="pve-update-agent-$(date +%s)" /bin/sh "$0" main "$@" 2>/dev/null; then
      :
    elif [ -d /run/systemd/system ] && have systemd-run &&     # before 2018 systemd did not know --collect yet
      systemd-run --quiet -p KillMode=process --unit="pve-update-agent-$(date +%s)b" /bin/sh "$0" main "$@" 2>/dev/null; then
      :
    elif [ "$(uname -s)" = FreeBSD ] && have daemon; then
      daemon -f /bin/sh "$0" main "$@"
    elif have setsid; then
      setsid /bin/sh "$0" main "$@" >/dev/null 2>&1 </dev/null &
    else
      nohup /bin/sh "$0" main "$@" >/dev/null 2>&1 </dev/null &
    fi
    echo started
    ;;
  main) shift; main "$@" ;;
  poll)
    [ -f "$W/status" ] || { echo state=none; exit 0; }
    if ! grep -q '^state=done' "$W/status" && [ -s "$W/pid" ] && ! alive; then     # an empty pid file: still starting
      sleep 1
      alive || grep -q '^state=done' "$W/status" || dead=1
    fi
    cat "$W/status"
    [ -n "$dead" ] && oom_hit && echo oom=1
    [ -n "$dead" ] && echo state=dead       # do not save: that fails on a full disk
    [ -s "$W/warn" ] && sed 's/^/warn=/' "$W/warn"
    [ -e "$W/app.on" ] && echo "beat=$(($(date +%s) / 60))"      # building an app can be silent for a long time; it has a limit of its own
    if [ -s "$W/prog" ]; then
      tail -n 1 "$W/prog" | awk -F: '$1 ~ "^[0-9]+/[0-9]+$" {split($1,a,"/"); if (a[2]>0) print "pct=" int(a[1]*100/a[2]); exit} {
        for(i=3;i<=NF;i++) if ($i ~ /^[0-9]+([.][0-9]+)?$/) {
          if ($1=="dlstatus") print "pct=" int($i*0.3); else if ($1=="pmstatus") print "pct=" int(30+$i*0.7)
          exit } }'
    fi
    printf 'log='
    tail -c +$(($2 + 1)) "$W/log" | head -c 48000 | b64e
    echo
    ;;
  packs)          # r= is ready, d= has changed, s= source package of what is ready, rel= which Debian or Ubuntu
    for x in r d; do [ -f "$W/pk$x" ] && { echo "$x="; head -n 2000 "$W/pk$x" | sed "s/^/$x=/"; }; done
    if [ -s "$W/pks" ] || [ -s "$W/pkd" ]; then (ID="" VERSION_CODENAME=""; . "$R/etc/os-release" && echo "rel=$ID:$VERSION_CODENAME") 2>/dev/null; fi
    [ -s "$W/pks" ] && head -n 2000 "$W/pks" | sed 's/^/s=/'
    echo eof=1
    ;;
  users)          # who is signed in and did something in the past hour?
    # The idle time comes right after the time of signing in, busybox puts it before. That time is "Dec 25 14:02" or "2026-12-25 14:02"
    n=$(LC_ALL=C who -u 2>/dev/null | LC_ALL=C awk '
      match($0, / ([A-Z][a-z][a-z] +[0-9][0-9]?|[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) +[0-9][0-9]:[0-9][0-9](:[0-9][0-9])?( |$)/) {
        k = split(substr($0, 1, RSTART), b, " "); split(substr($0, RSTART + RLENGTH), a, " "); i = a[1]
        if (k > 2 && b[k] ~ /^([0-9][0-9]:[0-9][0-9]|old|[.?])$/) i = b[k]
        if (i == "." || i ~ /^00:[0-9][0-9]$/) n++
      } END {print n+0}')
    if [ "$n" = 0 ] && [ -z "$(who 2>/dev/null)" ]; then       # new distributions only keep this in systemd
      for f in "$R"/run/systemd/sessions/*; do
        [ -f "$f" ] && grep -q '^CLASS=user' "$f" || continue
        t=$(sed -n 's/^TTY=//p' "$f")
        [ -n "$t" ] && [ -n "$(find "$R/dev/$t" -amin -60 2>/dev/null)" ] && n=$((n + 1))
      done
    fi
    echo "users=$n"
    ;;
  bootid) if [ "$(uname -s)" = FreeBSD ]; then echo "bsd-$(sysctl -n kern.boottime | sed 's/[^0-9]*\([0-9]*\).*/\1/')"; exit 0; fi
    echo "$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)-$(awk '{print $22}' /proc/1/stat 2>/dev/null)" ;;
  prereboot)      # baseline, and is a restart needed and safe?
    ROLE=${2#role=}
    mkdir -p "$D"
    if alive || grep -qxE 'dpkg|apt|apt-get|aptitude|apk|dnf|dnf5|yum|rpm|pacman' "$R"/proc/[0-9]*/comm 2>/dev/null || { [ "$(uname -s)" = FreeBSD ] && pgrep -qx 'pkg|pkg-static|freebsd-update|pfSense-upgrade|opnsense-update'; }; then echo busy=1; exit 0; fi
    rp_kind
    snap_health base
    mkdir -p "$W"
    reboot_needed && echo reboot=1
    [ -z "$BOOTVAIN" ] || echo "warn=$BOOTVAIN"
    echo ready=1
    ;;
  pulse)          # what runs here now, to compare later: ports and services. And what is broken, still starting, or not meant to run all the time
    mkdir -p "$D"
    rp_kind
    snap_health pulse
    sed 's/^/port=/' "$D/ports.pulse"
    sed 's/^/failed=/' "$D/failed.pulse"
    if have systemctl; then
      systemctl list-units --type=service --state=running --plain --no-legend 2>/dev/null | awk '{print $1}' |
        grep -vE '^(user|[a-z-]*getty|session)[@-]|^(systemd-|packagekit|polkit|udisks2|upower|fwupd|apt-|dbus|nightshift|pve-update)' >"$D/units.pulse"
      sed 's/^/unit=/' "$D/units.pulse"
      systemctl list-units --type=service --state=activating --plain --no-legend 2>/dev/null | awk '{print $1}' >"$D/busy.pulse"
      sed 's/^/busy=/' "$D/busy.pulse"
      systemctl list-jobs --plain --no-legend 2>/dev/null | awk '$3 == "start" && $4 == "waiting" && $2 ~ /[.]service$/ {print "wait=" $2}'
      # Ran since the start, ended well by itself, and its socket is open: it comes back as soon as somebody asks for it, like snapd without snaps
      # shellcheck disable=SC2046
      set -- $(systemctl list-units --all --type=service --state=inactive --plain --no-legend 2>/dev/null | awk '{print $1}')
      [ $# = 0 ] || systemctl show -p Id -p Result -p TriggeredBy -p ExecMainExitTimestampMonotonic -- "$@" 2>/dev/null | awk -F= '
        function say() {if (v["Result"] == "success" && v["ExecMainExitTimestampMonotonic"] + 0 > 0 && v["TriggeredBy"] ~ /[.]socket/) print v["Id"], v["TriggeredBy"]; split("", v)}
        /^$/ {say()} {v[$1] = $2} END {say()}' | while read -r u x; do
        for y in $x; do case $y in *.socket) systemctl is-active --quiet "$y" </dev/null && { echo "rest=$u"; break; } ;; esac; done
      done
      # shellcheck disable=SC2046
      systemctl show -p Id -p Type -p TriggeredBy -p UnitFileState -p NRestarts -- $(cat "$D/units.pulse" "$D/busy.pulse" "$D/failed.pulse") 2>/dev/null | awk -F= '
        function say() {
          if (v["Id"] != "") {
            if (v["TriggeredBy"] ~ /[.]timer/ || v["Type"] == "dbus" && v["UnitFileState"] == "static") print "job=" v["Id"]
            else if (v["UnitFileState"] ~ /^(disabled|transient)?$/) print "hand=" v["Id"]
            if (v["NRestarts"] + 0 > 0) print "again=" v["NRestarts"] + 0 " " v["Id"]
          }
          split("", v)
        }
        /^$/ {say()} {v[$1] = $2} END {say()}'
    elif have rc-status; then rc-status -a 2>/dev/null | awk '/started/{print "unit=" $1}' | sort -u; fi
    rm -f "$D"/*.pulse
    echo pulse=1
    ;;
  sources)        # where the updates come from
    all_sources | head -n 200 | sed 's/^/src=/'
    echo eof=1
    ;;
  door) shift; door_main "$@" ;;
  works)          # one line for every word: a code, yes, no, or ? when there is no way to tell
    shift
    rp_kind
    for a; do
      case $a in
        http://* | https://*) echo "w=$(web_code "$a")" ;;
        tcp:*) echo "w=$(port_said "${a#tcp:}")" ;;
        service:*) echo "w=$(service_said "${a#service:}")" ;;
        *) echo 'w=?' ;;
      esac
    done
    ;;
  health)
    rp_kind
    if [ -s "$D/boot.want" ]; then ROLE=vm; kernel_waits; [ -z "$BOOTVAIN" ] || echo "warn=$BOOTVAIN"; fi      # never there in a container
    if compare_health; then echo health=ok; else
      echo health=bad
      [ -n "$F" ] && echo "warn=service omgevallen na reboot: $F"
      [ -n "$P" ] && echo "warn=poort luistert niet meer na reboot: $P"
    fi
    ;;
  *) echo "gebruik: agent.sh probe|start|poll|users|prereboot|pulse|sources|door|works|health" >&2; exit 2 ;;
esac
exit 0
