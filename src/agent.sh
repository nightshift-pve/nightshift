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
ALPINE=""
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
  after_cmd failed
  pk_done
  hold_off
  m="agent onverwacht gestopt"; oom_hit && m=$OOMTEXT
  set_s result failed; set_s msg "$m"; set_s state done
}

alive() {
  p=$(cat "$W/pid" 2>/dev/null)
  [ -n "$p" ] && kill -0 "$p" 2>/dev/null || return 1
  [ -r "/proc/$p/cmdline" ] || return 0
  tr '\0' ' ' <"/proc/$p/cmdline" | grep -q 'agent\.sh'
}

# Is this switch off? Then only report. A 'repair' chosen on purpose always does everything.
uit() { case ",$OFF," in *",$1,"*) return 0 ;; esac; return 1; }
samen() { printf '%s\n' "$1" | awk '{for(i=1;i<=NF;i++) printf "%s%s",$i,(i<NF-1?", ":i==NF-1?" en ":"")}'; }

# ---------- own command before and after an update ----------
own_cmd() { # code in base64
  if ! printf '%s' "$1" | base64 -d >"$W/eigen.sh" 2>/dev/null; then     # usually a full disk: then it was not carried out
    log "de eigen opdracht kon niet worden klaargezet"
    return 1
  fi
  [ -s "$W/eigen.sh" ] || return 0
  if have timeout; then timeout 900 sh "$W/eigen.sh"; else sh "$W/eigen.sh"; fi
}
before_cmd() { # once, just before the first real change
  [ -z "$BEGUN" ] && [ -n "$PRE$POST" ] || return 0
  BEGUN=1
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
      grep -qE 'Could not get lock|Unable to lock|Unable to acquire|locked by another process' "$W/out"; then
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
  [ -n "$HOLD" ] && printf '%s\n' "$HOLD" | tr , '\n' >"$W/hold"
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
  h=$(awk 'FILENAME==ARGV[1]{h[$1]=1;next} /^Inst /{n=$2; sub(/:.*/,"",n); if (n in h) print n}' "$W/hold" "$W/sim" | sort -u | tr '\n' ' ')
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
    disable_repo "$file" "$fmt" "$path"
    if repo_list enterprise.proxmox.com | awk -F'|' -v P="$path" -v F="$file" '$1==P && $6==F {f=1} END{exit !f}'; then
      warn "enterprise-repo '$path' in $file kon niet automatisch worden uitgezet"
      continue
    fi
    add_nosub "$path" "$suite" "$key" "$fmt"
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
    if is_alpine; then apk_sim add "$x"; else sim install "$x"; fi
    if [ "$REMV" -gt 0 ] || [ "$INST" -eq 0 ] || pulls_held; then
      warn "$x niet geinstalleerd, zie het log"
      continue
    fi
    changed
    if is_alpine; then apk_run add "$x"; else apt_run install "$x"; fi &&
      ADDED="$ADDED$x " || warn "$x kon niet worden geinstalleerd: $(grep -E '^(ERROR|E):' "$W/out" | head -n 1)"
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
  timeout 60 find "$R/opt" "$R/srv" "$R/home" "$R/root" "$R/var/www" "$R/usr/local" -maxdepth 5 "$@" -name pyvenv.cfg -print >"$W/venv" 2>/dev/null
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
      cat "$c" >"$s/status"
      warn "dpkg-database was beschadigd en is hersteld uit $c"
      return 0
    fi
  done
  return 1
}
repair() {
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

# ---------- health ----------
snap_health() { # suffix
  if have systemctl; then
    systemctl list-units --state=failed --plain --no-legend 2>/dev/null |
      awk '{print $1}' | grep -v -e '^pve-update' -e '^nightshift' | sort -u >"$D/failed.$1"
  elif have rc-status; then rc-status --crashed 2>/dev/null | awk 'NF{print $1}' | sort -u >"$D/failed.$1"
  else : >"$D/failed.$1"; fi
  if have ss || have netstat; then      # busybox only has netstat, with the address in the same column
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
reboot_needed() {
  [ -e "$R/var/run/reboot-required" ] && return 0
  if is_alpine; then
    # A new kernel replaces the folder with modules of the running one
    [ "$ROLE" = lxc ] || [ ! -e "$R/lib/modules" ] || [ -d "$R/lib/modules/$(uname -r)" ] || return 0
    old_in_use
    return
  fi
  [ "$ROLE" = lxc ] && return 1
  [ -e "$R/etc/kernel/proxmox-boot-pin" ] && return 1
  cur=$(uname -r); fl=$(kflavour "$cur")
  newest=$(for k in "$R"/boot/vmlinuz-*; do
    k=${k##*/vmlinuz-}
    [ "$(kflavour "$k")" = "$fl" ] && echo "$k"
  done | sort -V | tail -n 1)
  [ -n "$newest" ] && [ "$newest" != "$cur" ]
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
helper_note() {
  if [ -f "$R/usr/bin/update" ] && grep -qiE 'community-scripts|tteck|ProxmoxVE' "$R/usr/bin/update"; then
    warn "app uit een Proxmox-helper-script: de app zelf werk je bij met het commando 'update' in deze guest"
  fi
}
extra_report() {
  local_list
  if [ "$OLD" != 1 ] && left_find; then     # cleaning up is off: then do show what it would look at
    [ "$MODE" = check ] && set_s left "$(grep -c . "$W/left")"
    warn "$(grep -c . "$W/left") oude bibliotheken van een vorige versie, opruimen staat uit: $(head -n 8 "$W/left" | tr '\n' ' ')"
    awk -F/ 'FILENAME==ARGV[1]{k[$1]=1;next} !($1 in k)' "$W/left" "$W/local" >"$W/local.new" && cat "$W/local.new" >"$W/local"
  fi
  loose_note
  n=$(grep -c . "$W/local")
  if [ "$n" -gt 0 ]; then
    warn "$n pakket(ten) niet uit een repo, worden niet bijgewerkt: $(cut -d/ -f1 "$W/local" | head -n 8 | tr '\n' ' ')"
  fi
  helper_note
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
  local_list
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
      dpkg -S "/opt/$n" >/dev/null 2>&1 && continue
      [ -n "$(find "$p" -maxdepth 3 -type f -perm -100 2>/dev/null | head -n 1)" ] && echo "$n"
    done
    for p in "$R"/usr/local/bin/* "$R"/usr/local/sbin/*; do
      [ -f "$p" ] && [ -x "$p" ] && [ ! -L "$p" ] || continue
      [ "$(head -c 4 "$p" 2>/dev/null | tail -c 3)" = ELF ] || continue
      dpkg -S "${p#"$R"}" >/dev/null 2>&1 || echo "${p##*/}"
    done
  } | sort -u >"$W/loose"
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
  timeout 3600 snap refresh || log "snap refresh gaf een fout"
  left=$(snap_pending)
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
    fp "$s" update --noninteractive -y || log "flatpak update gaf een fout"
    left=$(fp_pending "$s")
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
    { dcomp config --services; dcomp --profile '*' config --services; } 2>/dev/null | sort -u >"$W/dk.svc"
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
dk_state() { # container ids: how each one is doing
  docker inspect -f '{{.Id}}|{{.State.Status}}|{{.RestartCount}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$@" 2>/dev/null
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
        docker inspect -f '{{.State.Status}}|{{.RestartCount}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}' $ids >>"$W/dk.st" 2>/dev/null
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
  if grep -qi 'variable is not set' "$W/dk.cfg"; then
    # Empty is fine, as long as the settings equal those of the running container
    for s in $svcs; do
      want=$(awk -F'|' -v P="$CP" -v S="$s" '$5==P && $6==S{print $10; exit}' "$W/dk.changed")
      have_h=$(dcomp config --hash "$s" 2>/dev/null | awk 'NF{print $NF; exit}')
      if [ "$want" != "$have_h" ]; then
        warn "Docker-project '$CP': variabelen ontbreken in het compose-bestand, daarom niet opnieuw aangemaakt: $svcs"
        return
      fi
    done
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
    if [ -z "$CP" ] || ! dk_files_ok || ! dk_up --force-recreate "$svc" || ! dk_healthy "$CP" "$svc"; then
      set_s health bad
      warn "Docker-container $name deelt het netwerk van een vernieuwde container en moet opnieuw worden aangemaakt"
    fi
  done <"$W/dk.net"
}

extras_check() {
  dk=""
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
  return 0
}

# Images without a name, left behind when a newer version was pulled
prune_images() {
  [ "$ROLE" != host ] && have docker && ! docker --version 2>/dev/null | grep -qi podman && dk_ready || return 0
  n=$(docker images -q -f dangling=true 2>/dev/null </dev/null | sort -u | grep -c .)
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
  helper_note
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
    set_s extra $n
    reboot_needed && set_s reboot 1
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
  cf=$(find "$R/etc" -name '*.apk-new' -newer "$W/start" 2>/dev/null | head -n 8 | tr '\n' ' ')
  [ -n "$cf" ] && warn "nieuwe standaardconfig om te vergelijken: $cf"
  apk_report
  reboot_needed && set_s reboot 1
  health_check "de update"
  if [ $((up + N_DOCKER + N_SNAP + N_FLATPAK)) -gt 0 ] || [ -n "$AGENTS$ADDED" ]; then
    finish ok "$up pakketten$(extras_text)$(added_text)$(agents_text verwijderd)"
  else finish uptodate "al bijgewerkt"; fi
}

# ---------- main task ----------
main() {
  MODE=$1; shift
  ROLE=lxc MAXREM=10 AUTOREMOVE=1 ENTP="" REPAIRED="" FINISHED=""
  AGENTS="" PANEL="" ARKEEP="" BK=$D/repo-backup/$(date +%Y%m%d-%H%M%S)
  GONE="" secauto="" OLDL="" KAPOT="" EXTRAS="" N_DOCKER=0 N_SNAP=0 N_FLATPAK=0 UNKNOWN=0
  OFF="" SEC="" SVC="" TRIM="" PRUNE="" OLD="" RESTC="" LEFT=0 LEFTWHY="" HOLD="" DROP="" NEED="" NEEDI="" PRE="" POST="" POSTDUE="" BEGUN="" ADDED="" HELD=""
  for a; do
    case $a in
      role=*) ROLE=${a#*=} ;; maxrem=*) MAXREM=${a#*=} ;; autoremove=*) AUTOREMOVE=${a#*=} ;;
      extras=*) EXTRAS=${a#*=} ;;
      off=*) OFF=${a#*=} ;; sec=*) SEC=${a#*=} ;; svc=*) SVC=${a#*=} ;; trim=*) TRIM=${a#*=} ;; prune=*) PRUNE=${a#*=} ;; old=*) OLD=${a#*=} ;; rest=*) RESTC=${a#*=} ;;
      hold=*) HOLD=${a#*=} ;; drop=*) DROP=${a#*=} ;; need=*) NEED=${a#*=} ;; needi=*) NEEDI=${a#*=} ;;
      pre=*) PRE=${a#*=} ;; post=*) POST=${a#*=} ;;
      naam=*) PVU_NAAM=${a#*=}; export PVU_NAAM ;; nr=*) PVU_NUMMER=${a#*=}; export PVU_NUMMER ;;
    esac
  done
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
  hold_list
  [ "$MODE" = remove ] && [ -n "$RESTC" ] && [ "$ROLE" != host ] && dk_drop
  is_alpine && apk_main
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
    extra_report
    extras_check
    prune_images
    n=$((N_DOCKER + N_SNAP + N_FLATPAK))
    [ $n -eq 0 ] && [ "$UNKNOWN" = 1 ] && set_s unknown 1
    set_s extra $n
    reboot_needed && set_s reboot 1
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
  extra_report
  reboot_needed && set_s reboot 1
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
      ID="" PRETTY_NAME="" VERSION_CODENAME="" VERSION_ID=""
      [ -r "$R/etc/os-release" ] && . "$R/etc/os-release"
      app=""
      have midclt && app="TrueNAS"
      case $ID in haos | hassos) app="Home Assistant OS" ;; vyos) app="VyOS" ;; esac
      [ -e "$R/etc/unifi-os" ] && app="UniFi OS"
      fam=other
      have apt-get && have dpkg && fam=debian
      is_alpine && fam=alpine
      printf 'os=%s\npretty=%s\nappliance=%s\nfamily=%s\nver=%s\n' "$ID" "$PRETTY_NAME" "$app" "$fam" "${VERSION_CODENAME:-$VERSION_ID}"
    )
    ;;
  software)       # +name: chosen by hand, -name: came along, !name: belongs to the system
    mkdir -p "$D"
    if is_alpine; then
      sed 's/[=<>~@].*//' "$R/etc/apk/world" 2>/dev/null | tr ' ' '\n' | sort -u >"$D/soft.tmp"
      apk info 2>/dev/null | sort -u | awk 'FILENAME==ARGV[1]{w[$1]=1;next}{print "s=" ($1 in w?"+":"-") $1}' "$D/soft.tmp" -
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
    alive && { echo busy; exit 75; }
    rm -rf "$W"; mkdir -p "$W"; chmod 700 "$W"
    : >"$W/log"
    set_s state start
    for a; do case $a in id=*) set_s id "${a#*=}" ;; esac; done
    if [ -d /run/systemd/system ] && have systemd-run &&
      systemd-run --quiet --collect -p KillMode=process --unit="pve-update-agent-$(date +%s)" /bin/sh "$0" main "$@" 2>/dev/null; then
      :
    elif [ -d /run/systemd/system ] && have systemd-run &&     # before 2018 systemd did not know --collect yet
      systemd-run --quiet -p KillMode=process --unit="pve-update-agent-$(date +%s)b" /bin/sh "$0" main "$@" 2>/dev/null; then
      :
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
    if [ -s "$W/prog" ]; then
      tail -n 1 "$W/prog" | awk -F: '$1 ~ "^[0-9]+/[0-9]+$" {split($1,a,"/"); if (a[2]>0) print "pct=" int(a[1]*100/a[2]); exit} {
        for(i=3;i<=NF;i++) if ($i ~ /^[0-9]+([.][0-9]+)?$/) {
          if ($1=="dlstatus") print "pct=" int($i*0.3); else if ($1=="pmstatus") print "pct=" int(30+$i*0.7)
          exit } }'
    fi
    printf 'log='
    tail -c +$(($2 + 1)) "$W/log" | head -c 48000 | base64 | tr -d '\n'
    echo
    ;;
  packs)          # r= is ready, d= has changed
    for x in r d; do [ -f "$W/pk$x" ] && { echo "$x="; head -n 2000 "$W/pk$x" | sed "s/^/$x=/"; }; done
    echo eof=1
    ;;
  users)          # who is signed in and did something in the past hour?
    n=$(LC_ALL=C who -u 2>/dev/null | awk '{i=$5; if ($3 ~ /^([0-9][0-9]:[0-9][0-9]|old|[.?])$/) i=$3      # busybox puts the idle time first
      if (i=="." || i ~ /^00:/) n++} END {print n+0}')
    if [ "$n" = 0 ] && [ -z "$(who 2>/dev/null)" ]; then       # new distributions only keep this in systemd
      for f in "$R"/run/systemd/sessions/*; do
        [ -f "$f" ] && grep -q '^CLASS=user' "$f" || continue
        t=$(sed -n 's/^TTY=//p' "$f")
        [ -n "$t" ] && [ -n "$(find "$R/dev/$t" -amin -60 2>/dev/null)" ] && n=$((n + 1))
      done
    fi
    echo "users=$n"
    ;;
  bootid) echo "$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)-$(awk '{print $22}' /proc/1/stat 2>/dev/null)" ;;
  prereboot)      # baseline, and is a restart needed and safe?
    ROLE=${2#role=}
    mkdir -p "$D"
    if alive || grep -qxE 'dpkg|apt|apt-get|aptitude|apk' "$R"/proc/[0-9]*/comm 2>/dev/null; then echo busy=1; exit 0; fi
    snap_health base
    reboot_needed && echo reboot=1
    echo ready=1
    ;;
  health)
    if compare_health; then echo health=ok; else
      echo health=bad
      [ -n "$F" ] && echo "warn=service omgevallen na reboot: $F"
      [ -n "$P" ] && echo "warn=poort luistert niet meer na reboot: $P"
    fi
    ;;
  *) echo "gebruik: agent.sh probe|start|poll|users|prereboot|health" >&2; exit 2 ;;
esac
exit 0
