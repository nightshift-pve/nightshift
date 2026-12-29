#!/bin/sh
# Runs the real agent.sh on a real distribution, without anything pretended: check, update, check again.
# Meant for a throwaway container: docker run --rm -v "$PWD/src:/src:ro" debian:13 sh /src/test/real_linux.sh
# It updates the system it runs on, so it only starts inside a container.
[ -e /.dockerenv ] || [ -e /run/.containerenv ] || { echo "only inside a throwaway container"; exit 2; }
agent=/usr/local/lib/nightshift-agent.sh
mkdir -p "${agent%/*}" && cp /src/agent.sh "$agent" || exit 2

run() { # mode, results that are fine
  sh "$agent" start "$1" role=lxc maxrem=20 autoremove=1 eula=0 || exit 1
  i=0
  while [ $i -lt 300 ]; do
    out=$(sh "$agent" poll 0)
    case $(printf '%s\n' "$out" | sed -n 's/^state=//p' | tail -n 1) in done | dead) break ;; esac
    i=$((i + 1))
    sleep 1
  done
  printf '%s\n' "$out" | sed -n 's/^log=//p' | base64 -d
  printf '%s\n' "$out" | grep -v '^log='
  result=$(printf '%s\n' "$out" | sed -n 's/^result=//p')
  case " $2 " in *" ${result:-none} "*) echo "ok    $1: $result" ;; *) echo "FAIL  $1: ${result:-no result}"; exit 1 ;; esac
}
sh "$agent" probe || exit 1
echo "--- check" && run check "ok"
# The mark "being attacked now" needs the source package of what waits, from the real apt and dpkg
packs=$(sh "$agent" packs)
if command -v apt-get >/dev/null && printf '%s\n' "$packs" | grep -q '^r=[^|]*|[^|]'; then
  printf '%s\n' "$packs" | grep -qE '^rel=(debian|ubuntu):[a-z]+$' && printf '%s\n' "$packs" | grep -qE '^s=[^|]+[|][^|]+$' || { echo "FAIL  no source packages"; printf '%s\n' "$packs"; exit 1; }
  echo "ok    source packages: $(printf '%s\n' "$packs" | grep -c '^s=')"
fi
echo "--- update" && run update "ok uptodate"
echo "--- check again" && run check "ok"
left=$(printf '%s\n' "$out" | sed -n 's/^inst=//p')
[ "${left:-0}" = 0 ] || { echo "FAIL  $left updates left after updating"; exit 1; }
[ -n "$(sh "$agent" software | sed -n 2p)" ] || { echo "FAIL  no software list"; exit 1; }
# Which ports listen: every distribution has other tools to see that
[ "$(sh "$agent" works tcp:1)" = w=no ] || { echo "FAIL  ports: $(sh "$agent" works tcp:1)"; exit 1; }
echo "all good"
