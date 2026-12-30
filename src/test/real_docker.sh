#!/bin/sh
# The real agent.sh with a real Docker and Compose: projects whose files belong to an ordinary user. Compose runs as root, so these are only made again
# when nothing changed. That must never stop an ordinary project, whatever is in it, and always stop one that was changed.
# Meant for the throwaway machine of GitHub: sudo sh src/test/real_docker.sh
[ "$GITHUB_ACTIONS" = true ] && [ "$(id -u)" = 0 ] || { echo "only on a throwaway machine of GitHub, as root"; exit 2; }
agent=/usr/local/lib/nightshift-agent.sh app=127.0.0.1:5000/app:latest P=/srv/project bad=0
cp "${0%/*}/../agent.sh" "$agent" || exit 2
t() { if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAIL  $1"; bad=1; fi; }
make() { printf 'FROM busybox:1.36\nRUN echo %s >/v\nCMD ["%s", "99999"]\n' "$1" "${2:-sleep}" | docker build -q -t "$app" - >/dev/null && docker push -q "$app" >/dev/null || exit 1; }
run() { # mode
  sh "$agent" start "$1" role=ext extras=docker maxrem=0 autoremove=0 eula=0 || exit 1
  i=0
  while [ $i -lt 300 ]; do
    out=$(sh "$agent" poll 0)
    case $(printf '%s\n' "$out" | sed -n 's/^state=//p' | tail -n 1) in done | dead) break ;; esac
    i=$((i + 1)); sleep 1
  done
  printf '%s\n' "$out" | sed -n 's/^log=//p' | base64 -d | tail -n 25
  printf '%s\n' "$out" | grep -E '^(warn|result|msg)='
}

# only Docker has something to do here
dpkg-query -W -f '${Package}\n' | xargs apt-mark hold >/dev/null
docker version --format 'Docker {{.Server.Version}}'; docker compose version
useradd -m plain && ! id -Gn plain | grep -qE 'docker|sudo' || exit 1
docker run -d -p 127.0.0.1:5000:5000 --name registry registry:2 >/dev/null || exit 1
sleep 3; make 1
mkdir -p $P/data && cd $P || exit 1
echo 'WHO=me' >app.env; echo 'TAG=latest' >.env; echo hello >conf.txt
cat >compose.yml <<X
services:
  web:
    image: 127.0.0.1:5000/app:\${TAG}
    env_file: [app.env]
    environment: {A: "\${TAG}", B: "2"}
    ports: ["127.0.0.1:18080:80"]
    volumes: ["./data:/data", "named:/named"]
    configs: [{source: conf, target: /conf.txt}]
    restart: unless-stopped
    stop_grace_period: 1s
    depends_on: {db: {condition: service_healthy}}
  side:
    image: 127.0.0.1:5000/app:latest
    network_mode: "service:web"
    stop_grace_period: 1s
  shares:
    image: 127.0.0.1:5000/app:latest
    volumes_from: [web]
    pid: "service:web"
    stop_grace_period: 1s
  tool:
    image: 127.0.0.1:5000/app:latest
    profiles: [tools]
    stop_grace_period: 1s
  db:
    image: 127.0.0.1:5000/app:latest
    stop_grace_period: 1s
    healthcheck: {test: ["CMD", "true"], interval: 2s}
configs: {conf: {file: ./conf.txt}}
volumes: {named: {}}
X
chown -R plain:plain $P
docker compose --profile tools up -d --quiet-pull 2>&1 | tail -n 3
all() { for s in web side shares tool db; do docker compose --profile tools exec -T $s cat /v 2>/dev/null || echo none; done | tr '\n' ' '; }
[ "$(all)" = "1 1 1 1 1 " ]; t "everything runs the first version: $(all)" $?

make 2; run update
[ "$(all)" = "2 2 2 2 2 " ]; t "an unchanged project of an ordinary user is updated as a whole: $(all)" $?
! printf '%s\n' "$out" | grep -q "^warn=Docker-project"; t "and without a warning" $?

su plain -c "sed -i 's/^    restart: unless-stopped/    restart: unless-stopped\n    privileged: true/' $P/compose.yml"
grep -q privileged $P/compose.yml || exit 1
make 3; run update
[ "$(all)" = "2 2 2 2 2 " ]; t "one that was changed is left alone: $(all)" $?
[ "$(docker inspect -f '{{.HostConfig.Privileged}}' "$(docker compose ps -q web)")" = false ]; t "so nobody got more rights" $?
printf '%s\n' "$out" | grep -q 'gewone gebruiker (plain)'; t "and it says why" $?

docker compose --profile tools up -d 2>&1 | tail -n 1
make 4; run update
[ "$(all)" = "4 4 4 4 4 " ]; t "after somebody did it by hand it goes on: $(all)" $?

printf '#!/bin/sh\nid >/tmp/started\necho "{}"\n' >/tmp/program; chmod 755 /tmp/program
su plain -c "sed -i 's|^  tool:|  extra:\n    provider: {type: /tmp/program}\n  tool:|' $P/compose.yml"
make 5; run update
[ "$(all)" = "4 4 4 4 4 " ] && [ ! -e /tmp/started ]; t "a file that has Compose start a program is not even tried: $(all)" $?
su plain -c "sed -i '/^  extra:/,/provider/d' $P/compose.yml"
run update
[ "$(all)" = "5 5 5 5 5 " ]; t "and without it everything goes on: $(all)" $?

make 6 false; run update
[ "$(all)" = "5 5 5 5 5 " ]; t "a new version that does not keep running: the previous one is back: $(all)" $?
printf '%s\n' "$out" | grep -q 'vorige versie draait weer'; t "and it says so" $?
[ $bad = 0 ] && echo "all good"
exit $bad
