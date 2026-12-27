#!/bin/sh
# Makes the restricted account on a real distribution and comes in through a real SSH server, the way Nightshift does.
# /door holds setup.sh (from door_script.py), the private key "key" and "nightshift" with "nightshift.sig" of the latest release.
# Only for a throwaway container: docker run --rm -v "$PWD/src:/src:ro" -v "$PWD/door:/door:ro" debian:13 sh /src/test/real_door.sh
[ -e /.dockerenv ] || [ -e /run/.containerenv ] || { echo "only inside a throwaway container"; exit 2; }
sh /door/setup.sh >/tmp/out 2>&1
command -v sudo >/dev/null 2>&1 || grep -q '^error=sudo$' /tmp/out || { cat /tmp/out; echo "FAIL  without sudo it has to say so"; exit 1; }
if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q && { apt-get install -y -q sudo openssh-server openssl ||       # the security updates of an old version are not kept forever
    { sed -i '/security/d' /etc/apt/sources.list; apt-get update -q; apt-get install -y -q --allow-downgrades sudo openssh-server openssl; }; }
elif command -v apk >/dev/null; then apk add sudo openssh openssl
elif command -v dnf >/dev/null; then dnf -y -q install sudo openssh-server openssh-clients openssl
elif command -v pacman >/dev/null; then pacman -Syu --noconfirm sudo openssh openssl; fi >/tmp/install 2>&1 || { tail -n 30 /tmp/install; exit 1; }
bad=0
t() { if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAIL  $1"; cat /tmp/out; bad=1; fi; }
for n in first second; do sh /door/setup.sh >/tmp/out 2>&1; grep -q '^done=1$' /tmp/out; t "making the account, $n time" $?; done
ssh-keygen -A >/dev/null 2>&1
mkdir -p /run/sshd /var/empty; rm -f /run/nologin      # some images are forever "booting up" and then only let root in
"$(command -v sshd)" -p 2222 -o PasswordAuthentication=no || exit 1
sleep 1
cp /door/key /tmp/key && chmod 600 /tmp/key
in_() { ssh -T -n -i /tmp/key -p 2222 -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o LogLevel=ERROR nightshift@127.0.0.1 "$@" >/tmp/out 2>&1; }
A="sh /var/lib/pve-update/agent.sh"
in_ sudo -n true; grep -qE '^nightshift-door=[0-9.]+$' /tmp/out; t "comes in" $?
in_ sudo -n $A probe; grep -q '^family=' /tmp/out; t "looks as root" $?
in_ sudo -n $A start check id=abc role=ext maxrem=20 autoremove=1 eula=0 extras= source=microsoft off= drop= need= needi=0; t "starts a check" $?
i=0
while [ $i -lt 240 ]; do
  in_ sudo -n $A poll 0
  grep -qE '^state=(done|dead)$' /tmp/out && break
  i=$((i + 1)); sleep 1
done
grep -q '^result=ok$' /tmp/out; t "the check is good" $?
for x in "id" "sh -c id" "sudo -n sh" "sudo -n $A start remove drop=bash" "sudo -n $A start update pre=aWQK" "sudo -n $A start check hold=-x" "sudo -n $A probe; id" "sudo -n $A probe \$(id)" "sudo -n cat /etc/shadow"; do
  in_ "$x"; [ $? = 77 ] && ! grep -q 'uid=' /tmp/out; t "refused: $x" $?
done
in_; [ $? = 77 ]; t "refused: a shell" $?
ssh -N -i /tmp/key -p 2222 -o BatchMode=yes -o ExitOnForwardFailure=yes -o LogLevel=ERROR -R 2299:127.0.0.1:22 nightshift@127.0.0.1 >/tmp/out 2>&1 &
sleep 2; if kill $! 2>/dev/null; then false; fi; t "refused: a tunnel" $?
su -s /bin/sh nightshift -c 'sudo -n id' >/tmp/out 2>&1; [ $? != 0 ] && ! grep -q 'uid=0' /tmp/out; t "refused: anything else through sudo" $?
su -s /bin/sh nightshift -c 'echo x >>/home/nightshift/.ssh/authorized_keys || echo x >/usr/local/lib/nightshift/door' >/tmp/out 2>&1; [ $? != 0 ]; t "cannot give itself more" $?
# renewing: a real release is older than this one or the same, and something that was tampered with never counts
r() { ssh -T -i /tmp/key -p 2222 -o BatchMode=yes -o LogLevel=ERROR nightshift@127.0.0.1 "sudo -n renew" >/tmp/out 2>&1; }
if [ -s /door/nightshift.sig ]; then
  { base64 </door/nightshift.sig | tr -d '\n'; echo; cat /door/nightshift; } | r; grep -qE 'oudere versie|^nightshift-door=' /tmp/out; t "the signature of a real release is right" $?
  { base64 </door/nightshift.sig | tr -d '\n'; echo; cat /door/nightshift; echo "# more"; } | r; grep -q 'geen geldige handtekening' /tmp/out; t "refused: a release somebody changed" $?
fi
[ $bad = 0 ] && echo "all good"
exit $bad
