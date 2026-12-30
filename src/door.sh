#!/bin/sh
# The only thing the account nightshift may start on a machine outside Proxmox, as root through sudo.
# It takes a few fixed words. A command of your own, removing software or a new agent without the signature of
# Nightshift does not get through, not even when someone has taken over the Proxmox node this came from.
R=${PVU_ROOT:-}
PATH=${PVU_PATH:-/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin}
LC_ALL=C
export PATH LC_ALL
unset ENV BASH_ENV CDPATH
umask 022
set -f
L=$R/usr/local/lib/nightshift D=$R/var/lib/pve-update good="" old=""

no() { echo "niet toegestaan met het beperkte account" >&2; exit 77; }
agent() { exec sh "$D/agent.sh" "$@"; }

# A new agent and a new door, only out of a whole version of Nightshift that was signed when it was released
renew() {
  command -v openssl >/dev/null 2>&1 || { echo "openssl ontbreekt op de machine" >&2; exit 1; }
  mkdir -p "$D"
  T=$(mktemp -d "$L/new.XXXXXX") || exit 1      # next to the door: from another disk it would be copied, and a power cut leaves half a door
  trap 'rm -rf "${T:?}"' EXIT
  trap 'exit 1' HUP INT TERM
  IFS= read -r sig
  head -c 3000000 >"$T/all"
  printf '%s' "$sig" | openssl base64 -d -A >"$T/sig" 2>/dev/null
  set +f
  for k in "$L"/*.pub; do
    openssl dgst -sha256 -verify "$k" -signature "$T/sig" "$T/all" >/dev/null 2>&1 && good=1
  done
  set -f
  [ -n "$good" ] || { echo "geen geldige handtekening" >&2; exit 1; }
  new=$(sed -n 's/^VERSION = "\([0-9.]*\)"$/\1/p' "$T/all" | head -n 1)
  # never back to an older one: that is signed too, with the mistakes that were in it
  printf '%s\n%s\n' "$(cat "$L/version")" "$new" | awk -F. 'NR == 1 {a = $1 + 0; b = $2 + 0; c = $3 + 0; next}
    {x = $1 + 0; y = $2 + 0; z = $3 + 0; ok = x > a || x == a && (y > b || y == b && z >= c)} END {exit !ok}' || { echo "dat is een oudere versie" >&2; exit 1; }
  for x in AGENT_SH DOOR_SH SIGNER_KEYS; do
    awk -v from="$x = r" -v q="'" 'BEGIN {q = q q q} $0 == from q {on = 1; next} on && $0 == q {done = 1; exit} on {print} END {exit !done}' "$T/all" >"$T/$x" &&
      [ -s "$T/$x" ] && { [ $x = SIGNER_KEYS ] || sh -n "$T/$x"; } || { echo "onvolledig" >&2; exit 1; }
  done
  # the keys as well: one that was added counts here from now on, and one that is gone does not any more
  n=0
  while IFS= read -r k; do
    { echo "-----BEGIN PUBLIC KEY-----"; echo "$k" | fold -w 64; echo "-----END PUBLIC KEY-----"; } >"$T/$n.pub"
    openssl rsa -pubin -in "$T/$n.pub" -noout 2>/dev/null || { echo "onvolledig" >&2; exit 1; }
    n=$((n + 1))
  done <"$T/SIGNER_KEYS"
  mv -f "$T/AGENT_SH" "$D/agent.sh" && chmod 755 "$T/DOOR_SH" && mv -f "$T/DOOR_SH" "$L/door" || exit 1
  set +f
  for k in "$L"/*.pub; do [ -e "$T/${k##*/}" ] || old="$old ${k##*/}"; done
  mv -f "$T"/*.pub "$L/" && for k in $old; do rm -f "$L/$k"; done && echo "$new" >"$T/version" && mv -f "$T/version" "$L/version" || exit 1
  set -f
  echo "nightshift-door=$new"
}

[ $# = 1 ] || no
case $1 in *[!A-Za-z0-9\ @%+=:,./_-]*) no ;; esac      # nothing a shell gives a meaning to
# shellcheck disable=SC2086
set -- $1
[ "$1 $2" = "sudo -n" ] && shift 2
if [ "$1" = sh ] && [ "$2" = /var/lib/pve-update/agent.sh ]; then
  shift 2
  case $1 in
    probe | packs | users | bootid | health | pulse | software) [ $# = 1 ] || no; agent "$1" ;;
    poll) [ $# = 2 ] || no; case $2 in *[!0-9]*) no ;; esac; agent poll "$2" ;;
    prereboot) agent prereboot role=ext ;;
    works)      # a port or a service, never an address: this must not become a way to look around in the network
      shift
      [ $# -gt 0 ] || no
      for a; do
        case $a in
          tcp: | tcp:*[!0-9]* | service: | service:[!A-Za-z0-9_]* | service:*[!A-Za-z0-9_.@-]*) no ;;
          tcp:* | service:*) ;;
          *) no ;;
        esac
      done
      agent works "$@" ;;
    start)
      case $2 in check | update | repair) ;; *) no ;; esac
      mode=$2
      shift 2
      for a; do
        case $a in
          *[=,:]-*) no ;;       # never something a program takes for an option
          role=ext | drop= | need= | needi=0) ;;
          id=* | maxrem=* | autoremove=* | eula=* | extras=* | source=* | off=* | sec=* | svc=* | trim=* | prune=* | old=* | hold=* | appoff=*) ;;
          *) no ;;
        esac
      done
      agent start "$mode" "$@" ;;
  esac
  no
fi
[ $# = 1 ] || no
case $1 in
  true) echo "nightshift-door=$(cat "$L/version")" ;;
  renew) renew ;;
  reboot)
    (sleep 2; systemctl reboot || { [ "$(uname)" = FreeBSD ] && shutdown -r now; } || reboot) >/dev/null 2>&1 </dev/null &
    ;;
  *) no ;;
esac
