#!/bin/sh
# Takes a real Debian or Ubuntu to the next major version with the real agent.sh, with software and foreign repositories on it.
# Meant for a throwaway container: docker run --rm -v "$PWD/src:/src:ro" debian:12 sh /src/test/real_upgrade.sh
[ -e /.dockerenv ] || [ -e /run/.containerenv ] || { echo "only inside a throwaway container"; exit 2; }
agent=/usr/local/lib/nightshift-agent.sh
mkdir -p "${agent%/*}" && cp /src/agent.sh "$agent" || exit 2
# shellcheck disable=SC1091
. /etc/os-release
old=$VERSION_CODENAME os=$ID
export DEBIAN_FRONTEND=noninteractive
[ "$old" != bullseye ] || sed -i 's#deb.debian.org/debian-security#archive.debian.org/debian-security#' /etc/apt/sources.list      # where those packages are now
apt-get update -q | grep -E '^(Err|E:|W:)'
apt-get install -y -q ca-certificates curl gnupg cron openssh-server nginx mariadb-server php-fpm postgresql redis-server >/tmp/prep 2>&1 || { tail -n 15 /tmp/prep; echo "FAIL  preparing"; exit 1; }
php=$(dpkg-query -W -f='${Package}\n' 'php*-fpm' | grep '[0-9]')
echo "# fastcgi_pass unix:/run/php/$php.sock;" >/etc/nginx/conf.d/site.conf
echo "ClientAliveInterval 99" >>/etc/ssh/sshd_config
echo "vm.swappiness=7" >>/etc/sysctl.conf
# one repository that knows the new version, one that does not
install -m 0755 -d /etc/apt/keyrings && curl -fsSL "https://download.docker.com/linux/$os/gpg" -o /etc/apt/keyrings/docker.asc
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$os $old stable" >/etc/apt/sources.list.d/docker.list
mkdir -p "/srv/eigen/dists/$old/main/binary-amd64" && p=main/binary-amd64/Packages
cd "/srv/eigen/dists/$old" && printf 'Package: eigen\nVersion: 1\nArchitecture: all\nFilename: eigen.deb\nSize: 1\nSHA256: %064d\nDescription: x\n' 0 >$p
printf 'Suite: %s\nCodename: %s\nDate: %s\nComponents: main\nArchitectures: amd64\nSHA256:\n %s %s %s\n' "$old" "$old" "$(LC_ALL=C date -uR)" "$(sha256sum $p | cut -d' ' -f1)" "$(wc -c <$p)" $p >Release; cd /
echo "deb [trusted=yes] file:/srv/eigen $old main" >/etc/apt/sources.list.d/eigen.list

run() { # mode, results that are fine
  sh "$agent" start "$@" role=lxc maxrem=20 autoremove=1 eula=0 >/dev/null || exit 1
  i=0
  while [ $i -lt 1500 ]; do
    out=$(sh "$agent" poll 0)
    case $(printf '%s\n' "$out" | sed -n 's/^state=//p' | tail -n 1) in done | dead) break ;; esac
    i=$((i + 1)); sleep 1
  done
  grep -vE '^(Get|Selecting|Preparing|Unpacking|Setting up|Processing|Inst|Remv|\(Reading)' /var/lib/pve-update/work/log | tail -n 60
  printf '%s\n' "$out" | grep -v '^log='
  result=$(printf '%s\n' "$out" | sed -n 's/^result=//p')
}
fail() { echo "FAIL  $1"; exit 1; }
sum() { cat /etc/apt/sources.list /etc/apt/sources.list.d/* 2>/dev/null | cksum; dpkg-query -W | cksum; }
sh "$agent" probe
before=$(sum); mkdir -p /run/sshd
echo "--- looking first" && run uplook
[ "$result" = ok ] || fail "does not fit"
! grep -q archive.debian.org /var/lib/pve-update/work/upgrade/sources.list 2>/dev/null || fail "the new version is not in the archive"
[ "$before" = "$(sum)" ] || fail "looking changed something"
echo "--- upgrade" && run upgrade
[ "$result" = ok ] || { grep -E '^(E|W|dpkg)' /var/lib/pve-update/work/log | head -n 20; fail "$result"; }
. /etc/os-release
[ "$VERSION_CODENAME" != "$old" ] || fail "still $old"
cat /etc/apt/sources.list /etc/apt/sources.list.d/* 2>/dev/null
grep -q "$os $VERSION_CODENAME stable" /etc/apt/sources.list.d/docker.list || fail "docker was not moved"
grep -q "eigen $old main" /etc/apt/sources.list.d/eigen.list || fail "the other repository should not have moved"
off=0; grep -q '^# deb' /etc/apt/sources.list.d/eigen.list && off=1
[ "$os$off" = debian0 ] || [ "$os$off" = ubuntu1 ] || fail "the other repository: stays on Debian, off on Ubuntu"
printf '%s\n' "$out" | grep -q "^warn=PHP .*site.conf" || dpkg-query -W -f='${db:Status-Abbrev}' "$php" | grep -q '^ii' || fail "nothing said about PHP"
grep -q 'ClientAliveInterval 99' /etc/ssh/sshd_config || fail "own settings are gone"
sshd -t && nginx -t || fail "configuration"
for p in openssh-server nginx mariadb-server redis-server cron; do dpkg-query -W -f='${db:Status-Abbrev} ${Package} ${Version}\n' "$p" | grep '^ii' || fail "$p is gone"; done
echo "--- an ordinary check afterwards" && run check
[ "$result" = ok ] && [ "$(printf '%s\n' "$out" | sed -n 's/^inst=//p')" = 0 ] || fail "check afterwards"
echo "all good"
