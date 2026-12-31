HELP = {
    "commando's": """COMMANDO'S
 Uitvoeren
  check DOEL...            tonen wat er zou gebeuren, wijzigt niets
  run DOEL...              bijwerken
  reboot DOEL...           herstarten, alleen waar nodig
  repair DOEL...           kapot pakketbeheer, repo's of Windows Update fixen
  remove WAT DOEL...       software verwijderen
  upgrade MACHINE...       Debian of Ubuntu naar de volgende hoofdversie
  agent DOEL...            guest agent installeren en aanzetten in VM's
  hosts                    Proxmox-hosts één voor één herstarten
  power on|off DOEL...     aanzetten (en controleren), uitzetten, of restart
 Volgen
  watch                    meekijken met de lopende run
  stop                     lopende run netjes stoppen
  report                   tabel van de laatste run
  changes [MACHINE]        welke versies er veranderden of klaarstaan
 Beheer
  list [DOEL...]           alle guests, met status en backup
  software [ZOEKTERM]      welke software op welke machines staat
  rollback ID              terug naar de snapshot
  cleanup                  oude eigen snapshots en logs verwijderen
  timer                    run op vaste dagen instellen
  pause, resume            het hele cluster pauzeren, en weer verder
  round, rehearse          patchronde per maand; eerst proberen op een kopie
  config                   actieve instellingen
  external                 machines buiten Proxmox: backup en toegang
  gateway                  updates voor een machine zonder internet
  mail                     mailserver instellen en een testbericht sturen
  install                  installeren of bijwerken op deze node
  self-update              nieuwste versie plaatsen (--check: alleen kijken)
  uninstall                alles weer weghalen
  web                      webinterface (on, off)
  api                      andere programma's toegang geven (on, off)
  connect                  meekijken vanaf een centraal overzicht
  checkmk                  updates van alle machines in Checkmk (on, off)
  version                  versienummer
  help [ONDERWERP]         alles, of één onderwerp
""",
    "doel": """DOEL (meer dan één mag)
  103  pihole  'web*'      op nummer, naam of patroon
  linux  windows           op besturingssysteem (niet herkend: onbekend)
  lxc  vm  external        op soort; external = buiten Proxmox
  all                      alle guests, zonder de hosts
  node:pve1                alles op één node
  tag:web                  alles met deze Proxmox-tag
  host                     alle Proxmox-hosts
  host:pve1                één Proxmox-host
""",
    "opties": """OPTIES (run, check, repair)
 Selectie
  --not DOEL...            overslaan; zet het doel ervoor: run all --not 105 106
  --start-stopped          uitgezette guests ook doen, daarna weer uit
 Vangnet
  --snapshot               eerst een snapshot maken
  --backup                 eerst een nieuwe backup maken
  --backup-always          ook een backup als er niets bij te werken is
  --auto-rollback          bij problemen vanzelf terug naar de snapshot
  --no-safety-net KEUZE    als die snapshot niet kan en er geen verse backup is:
    backup                 eerst een backup maken [standaard: deze]
    skip                   guest overslaan
    continue               toch bijwerken
  --with-backup            guests zonder verse backup overslaan
  --backup-max-age TIJD    zo oud mag die backup zijn [standaard: 24h]
 Wat er meegaat (de eerste drie: niet bij repair)
  --extras LIJST           docker,snap,flatpak of all, en apps [standaard: none]
                           over apps: nightshift help apps
  --security-only          alleen beveiliging; hosts en --extras wachten dan
  --remove LIJST           deze software verwijderen [standaard: none]
  --windows-source BRON    waar Windows-updates vandaan komen:
    microsoft              rechtstreeks bij Microsoft [standaard: deze]
    wsus                   via je eigen WSUS-server
  --no-autoremove          ongebruikte pakketten laten staan
  --on LIJST  --off LIJST  schakelaars voor deze keer, zie: nightshift config
  --reboot                 daarna herstarten waar nodig, hosts nooit
 Verloop
  --parallel N             tegelijk per node [standaard: 2, check 8, upgrade 1]
  --max-failures N         stoppen na zoveel mislukkingen [standaard: 3 of 5%]
  --rest-now               run: niet wachten op de testgroep (tag canary)
  --until UU:MM            daarna begint er niets nieuws meer
  --preview                run: alleen tonen hoe lang het duurt en wie herstart
  --plain                  tekstregels in plaats van het live scherm
 Volgorde
  --sort KOLOM             id, naam, node, soort, status, reboot, backup of
                           opmerking [standaard: id]
  --reverse                omgekeerde volgorde
""",
    "herstarten": """HERSTARTEN (reboot DOEL...)
  - alleen guests met 'reboot nodig', Linux en Windows
  - werkt niets bij
  - controleert daarna diensten en poorten
  - dns01 en dns02 nooit tegelijk; gaat één mis, dan blijft de ander staan
  - Windows: wie is aangemeld, wordt afgemeld
  - na een update en volgens schema wacht een herstart op wie nog werkt,
    zie wait_users bij: nightshift help config
  - Proxmox-hosts herstart je met: nightshift hosts restart
 Opties
  --not DOEL...            overslaan; zonder doel telt dan al het andere mee
  --also DOEL...           deze erbij, ook als het daar niet nodig is
  --always                 alles herstarten, ook als het niet nodig is
  --parallel  --max-failures  --until  --plain  --sort  --reverse
""",
    "verwijderen": """VERWIJDEREN (remove WAT DOEL...)
  zabbix-agent             elk programma uit: nightshift software
  'zabbix*'                alles wat zo begint
  zabbix                   ook zabbix-agent, nooit de server
  all                      de lijst uit de instellingen
  old-libraries            oude bibliotheken van een vorige Linux-versie, alleen
                           wat niets meer gebruikt; er blijft een kopie bewaard
  leftover-containers      Docker-containers die in geen compose-bestand meer
                           staan en die niets meer gebruikt; volumes blijven
  - werkt niets bij en herstart niets
  - verdwijnt er dan ook iets anders, dan gebeurt er niets
  - kan nooit: SSH, guest agent, kernel, databases, Docker en Proxmox
  - een eigen repo gaat ook uit, als niets anders die nog gebruikt
  - eerst kijken kan met: check DOEL... --remove WAT
 Opties
  --containers ID:NAAM...  precies deze restcontainers, ook als er nog iets naar
                           verwijst
  --not  --snapshot  --backup  --start-stopped
  --parallel  --max-failures  --until
  --plain  --sort  --reverse
""",
    "agent": """GUEST AGENT (agent DOEL...)
  - zet de optie aan in Proxmox
  - installeert het programma via SSH, als dat adres bij [ssh] staat
  - Windows: legt de virtio-win-ISO in het cd-station, het bestand
    guest-agent\\qemu-ga-x86_64.msi open je daar één keer zelf
  - werkt de agent, dan volgt meteen een controle en gaat de cd er weer uit
  - containers hebben geen agent nodig
 Opties
  --restart                nu uit en weer aan; anders werkt de agent pas na de
                           volgende keer uit en aan (herstarten telt niet)
  --not  --parallel  --max-failures  --until  --plain  --sort  --reverse
""",
    "hosts": """HOSTS HERSTARTEN (één voor één)
  hosts                    wat er per host gebeurt, en hoe het nu staat
  hosts restart            alle hosts waar dat nodig is
  hosts restart pve1 ...   deze hosts, ook als het niet nodig is
  hosts stop               de host die bezig is afmaken, daarna stoppen
  hosts down [NODE...]     wat er gebeurt als een host herstart of uitvalt: wie
                           verhuist, wie uitgaat, en of quorum en Ceph blijven
  hosts ready [NODE...]    klaar voor Proxmox 9? Kijkt alleen (pve8to9 --full)
 Per host
  1  machines eraf         VM's zonder onderbreking, containers met een korte
                           herstart; wat niet weg kan, gaat zolang uit
  2  herstarten            en wachten tot hij terug is
  3  nakijken              diensten, opslag, quorum en Ceph
  4  machines terug        containers weer met een korte herstart
  - gaat er iets mis, dan stopt het en blijven de andere hosts zoals ze zijn
  - de host waar Nightshift op draait gaat als laatste en gaat zelf verder
  - met HA staat een host zolang in de onderhoudsstand van Proxmox. Er verhuist
    niets naar een host die jij daar zelf in zette. Komt een host niet goed
    terug, dan blijft hij erin tot jij hem eruit haalt
  - een VM in HA die niet weg kan en niet afsluit, zet Proxmox na een uur hard
    uit
  - niet weg kan: lokale opslag (ook in een snapshot), hardware of mappen van
    de host
 Opties
  --skip-fixed             host overslaan als er iets niet weg kan
  --leave                  machines daarna niet terugzetten
  --ceph-stop              ook als Ceph daardoor opslag stilzet
""",
    "overig": """OPTIES VAN ANDERE COMMANDO'S
  software --all           ook wat niemand zelf heeft geïnstalleerd
  list --not DOEL...       guests weglaten
  list --sort KOLOM        ook op os, bereikbaar of tags
  report --full            alle details en uitleg van de laatste run
  report --sort KOLOM      tabel op een andere volgorde
  report --json            alles van de laatste run, voor eigen scripts
  watch --sort KOLOM       live scherm op een andere volgorde
  watch --plain            tekstregels in plaats van het live scherm
  stop --force             meteen stoppen; een update die al loopt gaat door in
                           de machine zelf, zonder controle; geeft ook de lock
                           vrij van een node die is uitgevallen
  rollback ID --from-backup
                           nieuwste backup terugzetten; alles van daarna is weg.
                           Een backup van een andere machine wordt geweigerd
  rollback ID --to NAAM    een bepaalde eigen snapshot in plaats van de nieuwste
  rollback ID --release    weer meenemen in de planning; die slaat een
                           teruggezette machine over tot je hem vrijgeeft
  cleanup --all            ook recente eigen snapshots verwijderen
  timer 06:00 run DOEL...  elke dag om 06:00, met alle opties van run
  timer 06:00 DAGEN run DOEL...
                           alleen dan: mon,thu of 1,15,last (van de maand) of
                           2-tue (tweede dinsdag) of last-sun; 2-tue+3 is
                           3 dagen na de updatedag van Microsoft
  timer                    alle schema's, ook die uit de webinterface
  timer off                alle schema's weg
  - loopt er al een run, dan wacht een schema tot die klaar is
  pause [DATUM]            niets begint meer vanzelf, tot en met die datum of
                           tot resume: geen schema's, patchronde of herstart
                           van hosts. Controles gaan door, zelf starten kan
    --why TEKST            waarom, dat staat er dan bij
  resume                   weer verder
""",
    "ronde": """PATCHRONDE (elke maand één weekend alles bijwerken)
  round                    wat er wanneer gebeurt, en hoe het nu staat
  round on                 aanzetten, met de opties hieronder
  round set                alleen opties aanpassen
  round off                uitzetten
 Golven, na elkaar
  1  Testgroep             tag canary, een paar dagen eerder
  2  Gewoon                alles zonder tag
  3  Belangrijk            tag important
  4  Proxmox-hosts         één voor één, herstarten met: nightshift hosts
  - gaat er in de testgroep iets mis, of doet er niemand van mee, dan blijft de
    rest staan tot jij kiest
 Opties bij on en set
  --week N                 1 t/m 4, of 5 = laatste weekend [standaard: 3]
  --after N                of: het eerste weekend minstens N dagen na de
                           updatedag van Microsoft (tweede dinsdag)
  --from UU:MM             begin op zaterdag [standaard: 22:00]
  --to UU:MM               daarna niets nieuws meer [standaard: 12:00]
  --test-days N            testgroep zoveel dagen eerder [standaard: 2]
  --test-to UU:MM          zo laat mag die nog beginnen [standaard: 06:00]
  --approve on|off         pas verder na jouw akkoord [standaard: off]
  --hosts  --reboot  --snapshot  --backup  --auto-rollback  --extras  --apps
                           ook on of off
  --ahead on|off           de dag ervoor een bericht: wat er in de weg staat
                           [standaard: on]
  --mail end|waves         bericht na afloop of na elke golf [standaard: end]
  --rehearse off           niet meer in de nachten ervoor eerst proberen op een
                           kopie; vanzelf hoort bij Nightshift Business, en
                           gaat daar aan. Met de hand: rehearse ID
  --rehearse-from  --rehearse-until UU:MM
                           die nachten van en tot [standaard: 01:00 en 06:00]
 Kiezen
  round ok                 akkoord na de testgroep
  round again              opnieuw proberen wat misging
  round go                 toch doorgaan met de rest
  round test               testgroep nu meteen
  round pause  resume      stilzetten en weer verder
  round skip  unskip       deze maand niet, of toch wel
  round move 2027-01-23    deze keer een andere zaterdag
""",
    "proef": """ Eerst proberen op een kopie, voor de echte machine de updates krijgt
  rehearse                 de laatste uitslag van elke machine
  rehearse ID              nu proberen, één machine tegelijk
  rehearse ID --go         deze mag zonder proef worden bijgewerkt
  rehearse --stop          stoppen, de kopie wordt eerst opgeruimd
 Wat er gebeurt
  1  de nieuwste backup wordt teruggezet onder een nummer vanaf 990001
  2  die kopie start in een gesloten netwerk: hij kan alleen bij de bronnen
     van zijn updates, en niets kan bij hem
  3  hij wordt bijgewerkt en herstart, en vergeleken met zichzelf van ervoor
  4  de kopie wordt weer weggehaald
 Welke machines
  containers               Debian 12 en 13, Ubuntu LTS, Rocky 9 en 10, Alpine
  VM's                     Debian 12 en 13, Ubuntu 24.04, Rocky 9
  - Rocky houdt in een VM de guest agent tegen, in /etc/sysconfig/qemu-ga en in
    SELinux: sta hem daar eerst toe
  - van de rest zegt Nightshift dat het nog niet kan
 In de nachten voor elke patchronde, één voor één
  - vanzelf hoort bij Nightshift Business, en gaat daar aan
  - met de hand kan altijd: nightshift rehearse ID
  - uitzetten kan hier altijd: nightshift round set --rehearse off
 Uitslag
  goed                     bijgewerkt, en wat werkte werkt nog
  ging mis                 de update of iets wat werkte, twee keer achter elkaar
  niet te beoordelen       wel geprobeerd, maar te weinig bewijs
  niet uitgevoerd          er is niets geprobeerd: geen backup of geen plek
  kan niet                 deze machine kan nog niet op een kopie
  - goed is geen garantie: alleen de services, poorten en adressen die erbij
    staan zijn bekeken, los van je netwerk en je andere machines
  - in de patchronde wacht alles wat niet goed is tot jij kiest. Wat niet op
    een kopie kan gaat gewoon mee
  - goed geldt 14 dagen, voor de versies die zijn geprobeerd
  - gegevens buiten de backup, zoals een map van de host, zijn er niet bij:
    dan is goed niet mogelijk
  - ook niet als een service van de echte machine in de kopie nooit draait
  - Docker, apps en je eigen opdrachten worden niet geprobeerd
 Nodig
  nft op de host, een backup van hooguit rehearse_age oud, en genoeg vrij
  geheugen. De opslag mag met de kopie erbij tot 90% vol raken
  Een bron in je eigen netwerk zet je in rehearse_sources
 Exitcode
  0                        goed
  1                        ging mis
  3                        niet te beoordelen of niet uitgevoerd
""",
    "gateway": """ Updates via de host, voor een machine zonder internet
  gateway                  welke machines dit gebruiken, en hun bronnen
  gateway ID on            aanzetten, of off
 Wat er gebeurt
  - alleen tijdens het bijwerken of controleren is er een weg naar buiten, en
    alleen naar de pakketbronnen die in de machine zelf staan
  - een container: de doorgang luistert in de container op 127.0.0.1
  - een VM: een tijdelijke tweede netwerkkaart, zonder route en zonder DNS
  - daarna gaat alles weer weg, ook als Nightshift of de node uitvalt
 Goed om te weten
  - een bron die er later bij komt, werkt pas als je dit uit en weer aan zet:
    anders kiest wie in de machine zit zelf een weg naar buiten
  - een bron in je eigen netwerk zet je in gateway_sources, als naam:poort
  - bij https wordt alleen naar de naam gekeken, er wordt niets opengemaakt
  - in de VM moet het netwerk er tijdens het draaien bij kunnen (hotplug)
  - er begint geen update van een VM terwijl er een backup loopt
  - Docker, Snap, Flatpak, apps en Windows gaan zo niet mee
  - de host zelf heeft wel internet nodig, en voor een VM ook nft
""",
    "tags": """PROXMOX-TAGS (op een guest)
  noupdate                 overslaan, behalve als je hem zelf noemt
  canary                   testgroep, als eerste; gaat het mis, dan stopt de run
                           met test_days wacht de rest zoveel dagen
  important                in de patchronde na de gewone machines
  last                     als laatste, één voor één
  snapshot                 altijd eerst een snapshot
  backup-first             altijd eerst een nieuwe backup
  group-xyz                zelfde group-tag: nooit tegelijk
  - dns01 en dns02 gaan ook zonder tag nooit tegelijk
  - gaat het bij de eerste mis, dan blijft de tweede zoals hij is
  - is de een al stuk of uit, dan blijft de ander ook zoals hij is, tenzij je
    hem zelf noemt; uitzetten: pair_check = false
  - is dat niet te zien, dan gaat de ander door en staat dat in het verslag;
    met pair_strict = true blijft hij dan ook zoals hij is
""",
    "apps": """APPS (--extras apps)
  - apps uit een script van community-scripts.org: met hun eigen updater, zonder
    vragen, precies zoals het commando 'update' in die machine
  - ook Pi-hole, AdGuard Home, ioBroker, OctoPrint, Pterodactyl en UniFi
  - 'all' neemt apps niet mee; samen mag wel: --extras all,apps
  - check laat altijd zien welke apps een nieuwere versie hebben
 Zo blijft het veilig
  1  altijd eerst een eigen snapshot, of een backup als dat niet kan
  2  daarna moeten versie, diensten, poorten en webpagina kloppen
  3  mislukt het? Terug, de oorzaak wegnemen en nog één keer
  4  mislukt het weer? Terug, en de planning laat die versie een week met rust
  - te weinig geheugen of processor: de container krijgt tijdelijk meer
 Wordt niet gedaan
  - apps die iets willen vragen, of waarvan de maker zegt: met de hand
  - apps op een machine buiten Proxmox, want daar is geen vangnet
""",
    "systemen": """SYSTEMEN
 Bijwerken
  Debian, Ubuntu en familie, Alpine, Windows, Home Assistant OS
  Fedora, Red Hat, Rocky, AlmaLinux, CentOS Stream, Oracle, Amazon Linux
  Arch Linux
  FreeBSD, ook het systeem zelf; een nieuwe hoofdversie niet
 Firewalls: pfSense en OPNsense
  - altijd gecontroleerd, alleen bijgewerkt met de instelling firewalls
  - met de updater van de maker, en nooit zonder snapshot of backup
  - herstart als dat bij de update hoort, en kijkt daarna of alles klaar is
 Alleen gemeld
  openSUSE, SLES, Gentoo, NixOS, VyOS en appliances met een eigen interface
""",
    "buiten": """MACHINES BUITEN PROXMOX (via SSH)
 Zet in nightshift.toml:
    [external]
    vps = "root@203.0.113.5"
    nas = "beheer@nas.lan:2222 canary"
  - de naam kies je zelf, achter het adres mogen dezelfde tags als in Proxmox
  - deze node moet er met een sleutel in kunnen: ssh-copy-id root@203.0.113.5
  - een andere gebruiker dan root heeft sudo zonder wachtwoord nodig
  - alleen Linux en FreeBSD
  - kiezen met: vps, ext:vps of external; ze horen ook bij all en linux
 Eerst een backup
  - Nightshift kan er zelf geen maken, daarom werkt hij pas bij als jij
    zegt dat er een is: nightshift external confirm vps (--undo: toch niet)
  - dat geldt 7 dagen, instellen met: external_backup = "14d", of "off"
  - of laat je eigen backupscript dit doen als het klaar is:
      touch /var/lib/nightshift-backup
 Een account dat alleen Nightshift mag starten
    nightshift external setup vps
  - maakt daar de gebruiker nightshift, die alleen kan controleren,
    bijwerken, repareren en herstarten; op de machine moet sudo staan
  - geen eigen commando's, geen software verwijderen of toevoegen
  - een nieuwe versie neemt de machine alleen aan met onze handtekening
  --via GEBRUIKER@ADRES    langs deze weg naar binnen om het te maken
  --close-old              daarna de sleutels van dit cluster daar weghalen
  --print                  alleen het script tonen, om daar zelf te draaien
""",
    "hoofdversie": """NIEUWE HOOFDVERSIE (upgrade MACHINE...)
  Debian 11 naar 12, en 12 naar 13
  Ubuntu Server 22.04 naar 24.04
  - alleen met de hand, en je noemt elke machine zelf
 Zo gaat het
  1  eerst uitrekenen of het past, zonder iets te veranderen
  2  een snapshot, of een backup als dat niet kan
  3  bijwerken binnen de oude versie, dan de repo's om, dan de upgrade
  4  herstarten en nakijken: diensten, poorten en netwerk
  - gaat er iets mis, dan komt de snapshot vanzelf terug
  - repo's van anderen gaan mee als zij de nieuwe versie hebben. Zo niet, dan
    blijven ze bij Debian staan en gaan ze bij Ubuntu uit; je leest welke
  - eigen instellingen blijven, de nieuwe standaard komt ernaast te staan
  - de snapshot blijft staan: nightshift rollback ID
 Dit houdt het tegen
  vastgezette pakketten, een kapotte apt, te weinig ruimte, of een Proxmox die
  de nieuwe versie nog niet in een container kan starten
  - bij Ubuntu ook: een bureaublad, RabbitMQ, of ufw naast iptables-persistent
 Opties
  --not  --parallel  --max-failures  --until  --plain  --sort  --reverse
""",
    "docker": """DOCKER (--extras docker)
  - check laat altijd zien welke containers een nieuwere versie hebben
  - haalt nieuwe images op en vernieuwt draaiende Compose-containers
  - start de nieuwe versie niet, dan komt de vorige terug
 Wordt overgeslagen
  - containers van 'docker run', Swarm of Portainer
  - zelf gebouwde images en images met @sha256
  - containers met label nightshift.enable=false
""",
    "windows": """WINDOWS
  - beveiligings- en kwaliteitsupdates, rechtstreeks van Microsoft
  - geen drivers, previews of nieuwe Windows-versies
  - herstart alleen met --reboot of het commando reboot
  - via je eigen WSUS-server: --windows-source wsus
 Update mislukt: leest de foutcode en herstelt stap voor stap
  - services, updatecache, DISM en sfc, passend bij de fout
  - mist DISM bestanden: van een Windows-ISO in je Proxmox-opslag
  - repair loopt alles na en werkt daarna meteen bij
  - lukt het niet: noemt het kapotte onderdeel en de volgende stap
  - nodig: QEMU guest agent van de virtio-win-iso
""",
    "config": """INSTELLINGEN
 Bestand
  {cfg:<30} hele cluster
  {local:<30} alleen deze node, gaat voor
  - opties op de commandoregel gaan altijd voor
 Instelling en standaardwaarde
{settings} Voorbeeld van het bestand
    extras = ["docker"]
    notify = "ntfy:https://ntfy.sh/mijn-kanaal"
    remove = ["zabbix-agent"]
    hold = ["mariadb*"]
    [ssh]
    "120" = "root@10.0.0.5"
    [machines.120]
    fix_packages = false
    before = "systemctl stop mijn-app"
 Voor en na een update (before, after)
  - alleen op Linux-machines, en alleen als er iets wordt bijgewerkt
  - elk hoogstens 15 minuten
  - gaat 'before' mis, dan wordt de machine niet bijgewerkt
  - 'after' draait altijd als 'before' aan de beurt was
 Wat moet werken (must_work), per machine
    [machines.120]
    must_work = ["https://10.0.0.5/login", "tcp:5432", "service:nginx"]
  - een webadres moet een code onder 400 geven, een eigen certificaat mag.
    Gevraagd vanaf de host. Komt die er niet bij, dan in de machine zelf,
    net als een adres met localhost. Er wordt niet doorgestuurd
  - tcp:POORT luistert op de machine zelf, service:NAAM draait
  - werkt het na een update of herstart niet meer, dan is de machine niet in
    orde. Met --auto-rollback gaat hij terug naar de snapshot
  - het krijgt 5 minuten om op te komen, Windows 10
  - wat vooraf al niet werkte, wordt alleen gemeld
  - het adres kan in het verslag staan, dus zet er geen sleutel in
""",
    "mail": """MAIL EN MELDINGEN
  mail to ADRES[,ADRES]    wie het verslag krijgt
  mail to ntfy:URL         liever naar ntfy, of met webhook:URL naar Teams,
                           Slack, Discord, Mattermost of eigen software
  mail test                testbericht sturen, met het antwoord van de server
  mail                     hoe het nu staat, en hoe het laatste bericht afliep
 Hoe mail de deur uit gaat
  mail server ADRES        je eigen mailserver
    --port N               standaard 587, 465 of 25, past bij de beveiliging
    --security KEUZE       starttls [standaard: deze], tls of none
    --user NAAM            het wachtwoord wordt daarna gevraagd
    --from ADRES           afzender [standaard: die van Proxmox]
    --no-check             ook een eigen, onbekend certificaat goedvinden
  mail proxmox [NAAM]      het SMTP-doel dat in Proxmox al is ingesteld
  mail host                het mailprogramma van deze host
  mail auto                Proxmox als daar SMTP staat, anders deze host
  - het wachtwoord staat apart in /etc/pve/priv, alleen leesbaar voor root
  - lukt versturen niet, dan staat dat ook in de webinterface
""",
    "installeren": """INSTALLEREN (één node per cluster is genoeg)
  python3 nightshift install      vanuit de map waar het bestand staat
 Dat regelt
  - het script op /usr/local/sbin/nightshift, dus overal te gebruiken
  - het korte commando update: 'update run linux' = 'nightshift run linux'
  - een oude pve-update verhuist helemaal, het oude commando blijft werken
  - elke dag om 06:00 een controle; een eigen planning blijft staan
  - de webinterface, en Checkmk als de agent op deze node staat
 Nieuwere versie? nightshift self-update, of dit commando met het nieuwe bestand
  --time UU:MM             andere tijd voor de dagelijkse controle
  --no-timer               geen dagelijkse controle instellen
  --no-web                 geen webinterface
 Verwijderen
  uninstall                haalt alles hierboven weer weg
  uninstall --purge        ook instellingen en logs, niet terug te halen
""",
    "web": """WEBINTERFACE (bijwerken, herstarten, planning en instellingen)
  web on                   aanzetten als service, op https poort 8008
  web on POORT             op een andere poort
  web                      status en adres
  web off                  uitzetten, iedereen is dan afgemeld
 Veilig
  - versleuteld, met het certificaat van Proxmox zelf
  - alleen bereikbaar vanaf het eigen netwerk (privé-adressen)
  - aanmelden met je Proxmox-account, met 2FA als dat daar aanstaat
  - heeft Proxmox een realm met OpenID (Entra, Authentik, Keycloak), dan
    staat die er als knop bij. Zet bij je aanbieder ook het adres van
    Nightshift bij de toegestane adressen: https://node:8008
  - rechten komen uit Proxmox, voor wie ze op het hele cluster heeft:
    Administrator beheert, PVEVMAdmin voert uit, PVEAuditor kijkt
  - of zet iemand in Proxmox in een van deze groepen:
    nightshift-view        alleen kijken
    nightshift-operate     ook controleren, bijwerken en herstarten
    nightshift-admin       ook hosts, planning, instellingen, terugzetten
  - wie wat deed staat in het logboek, bij Toegang
  - het adres zie je ook bij het inloggen op deze node
  - nieuwe versie: Instellingen, Versie en update. Een bestand uploaden
    kan alleen als root@pam
  - toont runs die op deze node zijn gestart

CHECKMK (via piggyback)
  checkmk on               de Checkmk-agent op deze node geeft alles door
  checkmk show             precies wat Checkmk krijgt
  checkmk names            hoe elke machine in Checkmk heet
  checkmk off              uitzetten
 Per machine
  Updates                  WARN bij updates, CRIT als het misging,
                           UNKNOWN als hij niet uit te lezen is
  Herstart                 WARN als dat nodig is
  Backup                   CRIT zonder backup, WARN na 8 dagen
 Heet een machine daar anders? Zet dit in nightshift.toml:
    [checkmk]
    name = "{{name}}.klant.nl"
    lower = true
    [checkmk.names]
    "112" = "web02.klant.nl"
 Verder onder [checkmk]
  warn = 1                 WARN vanaf zoveel updates
  reboot = true            WARN als een herstart nodig is
  backup = "8d"            WARN als de backup ouder is
  max_age = "26h"          UNKNOWN als de controle ouder is
  unreadable = true        ook machines die niet uit te lezen zijn
  stopped = false          ook uitgezette machines
""",
    "api": """API (andere programma's laten kijken en opdrachten geven)
  api                      staat hij aan, en welke sleutels zijn er
  api on, off              aan- of uitzetten [standaard: uit]
  api new NAAM             sleutel maken, die zie je maar één keer
    --role ROL             view kijkt, operate voert uit, admin beheert
    --only WAT             alleen deze machines of tags: 101,web,tag:klant
    --from ADRES           alleen vanaf dit adres: 10.0.0.5 of 10.0.0.0/24
    --until DATUM          geldig tot en met: 2027-01-23
    --hook ADRES           hierheen melden wat klaar of mislukt is
    --no-check             daar ook een eigen certificaat goedvinden
  api renew NAAM           nieuwe sleutel, de oude werkt meteen niet meer
  api take NAAM            overnemen van wie hem maakte
  api remove NAAM          intrekken
  api test NAAM            proefbericht naar het adres voor terugmelden
  api docs                 alle adressen; ook op /api/v1/openapi.json
  - voor een dashboard: summary geeft de stand in een paar getallen
    (Home Assistant), metrics per machine (Prometheus). view is genoeg
  - sleutels maken en een nieuwe versie plaatsen kan nooit via de API
  - een sleutel mag nooit meer dan wie hem maakte of overnam
  - wat een sleutel laat doen staat met zijn naam in het logboek
  - is het cluster gepauzeerd, dan doet de API alleen controles
""",
    "koppelen": """CENTRAAL OVERZICHT (meer clusters op één scherm)
  connect                  staat de koppeling, en wat mag het
  connect CODE             koppelen met een code die je daar maakt
    --allow-updates        vandaar ook controleren, bijwerken, stoppen en
                           de patchronde goedkeuren, en eerst proberen op
                           een kopie aan- of uitzetten
    --yes                  niet vragen of het klopt
  connect --allow-updates  dat alsnog toestaan
  connect --view-only      weer alleen meekijken
  connect --hours 22:00-06:00  alleen dan vandaar bijwerken [standaard: altijd]
                           off haalt dat weg
  connect --address ADRES  dezelfde server op een ander adres: 192.0.2.20 of
                           192.0.2.20:8443 [standaard: poort 8443]
  connect --through on     updates daar ophalen, voor een cluster dat verder
                           nergens bij kan; off zet het weer uit
  connect off              verbreken
  - dit cluster belt zelf, er hoeft geen poort open
  - een IP-adres is genoeg, er is geen naam of DNS nodig
  - wat het mag bepaal je hier, en dat wordt bij elke opdracht nagekeken
  - hosts, terugzetten, uitzetten en andere instellingen kan daar nooit
  - per run gaat mee welke beveiligingsupdates zijn geplaatst, sinds wanneer
    die wachtten en welke aangevallen lekken ze dichten
  - ook hoe de patchronde ervoor staat, of het cluster gepauzeerd is, en de
    uitslag van het proberen op een kopie
  - daar ophalen: de pakketten van je hosts, van machines met gateway aan, de
    lijsten van aangevallen lekken en een nieuwe Nightshift. Alleen van namen
    waar daar iemand akkoord op gaf. Elke host moet er bij poort 8443 en 8444
    kunnen. Meldingen gaan niet mee, en Docker en apps ook niet
  - er gaan geen wachtwoorden, sleutels, accounts of logboeken heen
  - elke opdracht staat hier in het logboek, ook een geweigerde
""",
    "voorbeelden": """VOORBEELDEN
 Eerst kijken
  nightshift check all host                 alle machines en Proxmox-hosts
 Machines bijwerken
  nightshift run 103                        één machine
  nightshift run 103 105 pihole             meer machines, op nummer of naam
  nightshift run linux                      alleen Linux
  nightshift run windows                    alleen Windows
  nightshift run all                        Linux en Windows
 Machines overslaan
  nightshift run all --not 105              alles behalve één
 Proxmox-hosts bijwerken
  nightshift run host:pve1                  één host
  nightshift run host                       alle hosts
 Herstarten waar nodig
  nightshift reboot 103 105                 deze machines
  nightshift reboot all                     Linux en Windows
  nightshift run windows --reboot           bijwerken en daarna herstarten
 Meer
  nightshift run all --security-only        alleen beveiligingsupdates
  nightshift software zabbix                waar staat dit programma
  nightshift remove zabbix-agent all        dit programma overal weghalen
  nightshift run 103 --extras docker        ook Docker-containers bijwerken
  nightshift timer 06:00 run linux          elke dag om 06:00
""",
    "scherm": """TIJDENS EEN RUN
 Muis en toetsen
  pijltjes  PgUp  PgDn     scrollen
  Home  End                begin of einde van de lijst
  klik op een kolomkop     sorteren, nog een keer = omdraaien
  muiswiel                 scrollen
  Shift + slepen           tekst selecteren
  s                        sorteren zonder muis: volgende kolom (S = vorige)
  r                        volgorde omdraaien
  Esc                      gewone weergave, actieve machines vooraan
  Ctrl+C                   scherm sluiten, de run gaat door
  q                        scherm sluiten als de run klaar is
 Als een machine hangt
  20 minuten stil          de volgende machine begint alvast (Windows: 40)
  40 minuten stil          en verder niets meer bezig: 'mislukt' (Windows: 80)
  - bij check is dat al na 5 en 10 minuten (Windows: 10 en 20)
 Exitcode
  0                        goed
  1                        iets mislukt, te controleren of voortijdig gestopt
  2                        verkeerd gebruikt
  130                      scherm gesloten met Ctrl+C
 Logs
  {log}
""",
}
@@HELP_EN@@
SHORT_HELP = ("commando's", "doel", "voorbeelden")
HELP_FOR = {    # command or topic -> parts of the help
    **dict.fromkeys(("run", "check", "repair"), ("doel", "opties", "tags", "voorbeelden", "scherm")),
    "reboot": ("doel", "herstarten", "tags", "voorbeelden"),
    "upgrade": ("hoofdversie",), "apps": ("apps",), "extras": ("docker", "apps"), "systems": ("systemen",), "external": ("buiten",),
    "remove": ("doel", "verwijderen", "tags", "voorbeelden"), "agent": ("doel", "agent"), "hosts": ("hosts",),
    "power": ("commando's", "doel"), "changes": ("doel",),
    "list": ("doel", "overig"), "software": ("verwijderen",),
    **dict.fromkeys(("watch", "stop", "report", "rollback", "cleanup", "timer", "pause", "resume"), ("overig",)),
    "round": ("ronde",), "rehearse": ("proef",), "gateway": ("gateway",), "ronde": ("ronde",), "mail": ("mail",), "api": ("api",), "connect": ("koppelen",), "notify": ("mail",), **dict.fromkeys(("install", "uninstall", "self-update", "version"), ("installeren",)), "web": ("web",), "checkmk": ("web",), "config": ("config",), "tags": ("tags",), "docker": ("docker",), "windows": ("windows",)}
