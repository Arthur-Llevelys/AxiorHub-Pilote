#!/usr/bin/env bash
# AxiorHub Pilote 5.6.129 (lot SV) — serveur minimal en une commande, depuis la racine du dépôt :
#
#   sudo bash deploy/minimal56129/installer.sh
#
# Ce que fait la commande :
#   1. contrôle préalable (agent/preflight56129.py) : système, Docker, nom du serveur, DNS, ports 80/443, mémoire, disque ;
#   2. réparation guidée : pour chaque point en échec, l'explication et, quand c'est sûr, la réparation proposée (avec votre accord) ;
#   3. démarrage : AxiorHub seul derrière Caddy (HTTPS automatique), puis sauvegarde planifiée chaque nuit ;
#   4. le rapport du contrôle est rangé pour la page Paramètres (data/axiorhub/preflight56129.json), sans aucun secret.
# Nextcloud et OnlyOffice ne sont PAS installés : ce sont des options, ajoutables plus tard (ajouter-option.sh).
# Le script peut être relancé : il garde le fichier .env existant et ne régénère aucun secret.
#
# Options :
#   --domaine NOM             nom du serveur (sinon il est demandé)
#   --apache-existant         garder l'Apache déjà présent sur le serveur (exemple : apache-existant.example.conf)
#   --https-automatique       revenir au mode conseillé (Caddy)
#   --tls-interne             certificat interne (serveur joignable seulement depuis le réseau du cabinet)
#   --accepter-letsencrypt    accepter les conditions de Let's Encrypt sans question (https://letsencrypt.org/repository/)
#   --ip-publique ADRESSE     adresse publique du serveur, si elle n'est pas détectée (box, pare-feu)
#   --sans-detection-ip       ne pas interroger un service extérieur pour connaître l'adresse publique du serveur
#   --installer-docker        installer Docker (dépôt officiel de Docker) sans question
#   --controle-seul           seulement le contrôle préalable (rien n'est modifié, hors le rapport)
#   --sans-minuteur           ne pas planifier la sauvegarde nocturne
#   --oui                     réponses par défaut à toutes les questions (sans jamais accepter de conditions à votre place)
set -euo pipefail
umask 027

ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RACINE="$(cd "$ICI/../.." && pwd)"
ENV_FILE="$ICI/.env"
RAPPORT="$ICI/data/axiorhub/preflight56129.json"
COMPOSE=(docker compose -f "$ICI/compose.yml" --env-file "$ENV_FILE" --project-directory "$ICI")
UID_AXIORHUB=10001

DOMAINE=""; MODE=""; TLS_CHOIX=""; IP_PUBLIQUE=""
CONTROLE_SEUL=false; OUI=false; DETECTION_IP=true; INSTALLER_DOCKER=false; ACCEPTE_LE=false; SANS_MINUTEUR=false

titre() { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
die() { printf '\nErreur : %s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,29p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }
valeur() { [ "$#" -ge 2 ] || die "valeur attendue après $1"; }

while [ "$#" -gt 0 ]; do
  case "$1" in
    --domaine) valeur "$@"; DOMAINE="$2"; shift 2 ;;
    --domaine=*) DOMAINE="${1#*=}"; shift ;;
    --apache-existant) MODE=apache; shift ;;
    --https-automatique) MODE=caddy; shift ;;
    --tls-interne) TLS_CHOIX=interne; shift ;;
    --accepter-letsencrypt) ACCEPTE_LE=true; shift ;;
    --ip-publique) valeur "$@"; IP_PUBLIQUE="$2"; shift 2 ;;
    --sans-detection-ip) DETECTION_IP=false; shift ;;
    --installer-docker) INSTALLER_DOCKER=true; shift ;;
    --controle-seul) CONTROLE_SEUL=true; shift ;;
    --sans-minuteur) SANS_MINUTEUR=true; shift ;;
    --oui) OUI=true; shift ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'Option inconnue : %s\n\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
done

interactif() { ! $OUI && [ -t 0 ]; }
# demander QUESTION [DÉFAUT] : réponse saisie, ou le défaut sans terminal / avec --oui
demander() {
  local q="$1" def="${2:-}" rep=""
  if ! interactif; then printf '%s' "$def"; return; fi
  read -r -p "  $q${def:+ [$def]} : " rep
  printf '%s' "${rep:-$def}"
}
# oui_non QUESTION DÉFAUT(o|n) : vrai si la réponse est oui
oui_non() {
  local rep
  rep="$(demander "$1 (o/n)" "${2:-n}")"
  case "$rep" in o|O|oui|OUI|Oui|y|Y) return 0 ;; *) return 1 ;; esac
}
lire_env() {
  [ -f "$ENV_FILE" ] || return 0
  sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1
}
ecrire_env() {
  local cle="$1" val="$2"
  [[ "$val" =~ ^[A-Za-z0-9._:/,@+=-]*$ ]] || die "valeur refusée pour $cle (caractères spéciaux)."
  if grep -q "^$cle=" "$ENV_FILE"; then sed -i "s|^$cle=.*|$cle=$val|" "$ENV_FILE"; else printf '%s=%s\n' "$cle" "$val" >> "$ENV_FILE"; fi
}
est_root() { [ "$(id -u)" -eq 0 ]; }
options_actives() { printf '%s' "$(lire_env COMPOSE_PROFILES)" | tr ',' '\n' | grep -xE 'nextcloud|onlyoffice' || true; }
deja_installe() {
  command -v docker >/dev/null 2>&1 && [ -f "$ENV_FILE" ] && [ -n "$("${COMPOSE[@]}" ps -q axiorhub 2>/dev/null || true)" ]
}

command -v python3 >/dev/null 2>&1 || die "python3 est nécessaire au contrôle préalable : sudo apt-get install -y python3"
[ -f "$RACINE/agent/preflight56129.py" ] || die "lancez ce script depuis une copie complète du dépôt AxiorHub Pilote."

# --------------------------------------------------------------------------------------------- réglages (sans rien écrire)
DOMAINE="${DOMAINE:-$(lire_env AXH_DOMAINE)}"
case "$DOMAINE" in *.example.test|"") DOMAINE="" ;; esac
MODE="${MODE:-$(lire_env AXH_MODE)}"; MODE="${MODE:-caddy}"
TLS_CHOIX="${TLS_CHOIX:-$(lire_env AXH_TLS)}"; TLS_CHOIX="${TLS_CHOIX:-acme}"
PORT_AXIORHUB="$(lire_env AXIORHUB_PORT)"; PORT_AXIORHUB="${PORT_AXIORHUB:-8626}"
case "$MODE" in caddy|apache) ;; *) die "AXH_MODE doit valoir caddy ou apache." ;; esac
case "$TLS_CHOIX" in acme|interne) ;; *) die "AXH_TLS doit valoir acme ou interne." ;; esac
[[ "$PORT_AXIORHUB" =~ ^[0-9]+$ ]] && [ "$PORT_AXIORHUB" -ge 1 ] && [ "$PORT_AXIORHUB" -le 65535 ] || die "AXIORHUB_PORT invalide."

titre "AxiorHub Pilote — serveur minimal"
info "AxiorHub seul, HTTPS automatique et sauvegarde planifiée. Nextcloud et OnlyOffice pourront être ajoutés plus tard."
info "Un prestataire reste une précaution utile pour l'exploitation (mises à jour du système, surveillance) ; ce n'est pas un prérequis."
if [ -z "$DOMAINE" ]; then
  interactif || die "nom du serveur requis : --domaine <nom>"
  DOMAINE="$(demander "Nom du serveur (par exemple axiorhub.<domaine-du-cabinet>)")"
fi
DOMAINE="$(printf '%s' "$DOMAINE" | tr 'A-Z' 'a-z' | sed -e 's|^https\{0,1\}://||' -e 's|/.*$||' -e 's|\.$||')"
[[ "$DOMAINE" =~ ^[a-z0-9.-]+$ ]] || die "nom de serveur invalide : $DOMAINE"

if $DETECTION_IP && [ -z "$IP_PUBLIQUE" ] && command -v curl >/dev/null 2>&1; then
  # Seule requête vers un service extérieur : connaître l'adresse publique du serveur (désactivable : --sans-detection-ip).
  IP_PUBLIQUE="$(curl -4fsS --max-time 5 https://api.ipify.org 2>/dev/null || true)"
fi
[[ -z "$IP_PUBLIQUE" || "$IP_PUBLIQUE" =~ ^[0-9a-fA-F:.]+$ ]] || IP_PUBLIQUE=""

# ------------------------------------------------------------------------------------------------------ contrôle préalable
TMP_RAPPORT="$(mktemp)"
trap 'rm -f "$TMP_RAPPORT"' EXIT
controle() {
  local args=(--domaine "$DOMAINE" --mode "$MODE" --tls "$TLS_CHOIX" --port-axiorhub "$PORT_AXIORHUB" --ecrire "$TMP_RAPPORT")
  local o rc=0
  [ -n "$IP_PUBLIQUE" ] && args+=(--ip-publique "$IP_PUBLIQUE")
  deja_installe && args+=(--deja-installe)
  for o in $(options_actives); do args+=(--option "$o"); done
  (cd "$RACINE" && python3 -m agent.preflight56129 "${args[@]}") || rc=$?
  [ "$rc" -le 1 ] || die "le contrôle préalable n'a pas pu s'exécuter (code $rc)."
  if est_root; then
    mkdir -p "$(dirname "$RAPPORT")"
    install -m 600 -o "$UID_AXIORHUB" -g "$UID_AXIORHUB" "$TMP_RAPPORT" "$RAPPORT"
  fi
  return "$rc"
}
a_reparer() {   # lignes « id niveau » des contrôles qui ne sont pas OK
  (cd "$RACINE" && python3 -c 'import json,sys
from agent.preflight56129 import ids_a_reparer
print(ids_a_reparer(json.load(open(sys.argv[1], encoding="utf-8"))))' "$TMP_RAPPORT")
}

installer_docker() {
  . /etc/os-release
  case "${ID:-}" in debian|ubuntu) ;; *) die "installation automatique de Docker prévue pour Debian et Ubuntu seulement : https://docs.docker.com/engine/install/" ;; esac
  titre "Installation de Docker (dépôt officiel de Docker)"
  apt-get update -qq
  apt-get install -y -qq ca-certificates curl >/dev/null
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/%s %s stable\n' \
    "$(dpkg --print-architecture)" "$ID" "$VERSION_CODENAME" > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin >/dev/null
  systemctl enable --now docker >/dev/null
}

reparer() {   # vrai si au moins une réparation a été faite (le contrôle est alors relancé)
  local fait=false bloque=false id niveau
  # liste lue sur le descripteur 3 : l'entrée standard reste au terminal pour les questions
  while read -r id niveau <&3; do
    [ -n "$id" ] || continue
    case "$id:$niveau" in
      systeme:echec) bloque=true ;;
      docker:echec)
        if est_root && { $INSTALLER_DOCKER || oui_non "Installer ou réparer Docker maintenant ?" o; }; then
          if command -v docker >/dev/null 2>&1 && ! docker version >/dev/null 2>&1; then systemctl enable --now docker >/dev/null || true
          else installer_docker; fi
          fait=true
        else bloque=true; fi ;;
      domaine:echec)
        if interactif; then
          DOMAINE="$(demander "Autre nom de serveur")"
          DOMAINE="$(printf '%s' "$DOMAINE" | tr 'A-Z' 'a-z')"; [[ "$DOMAINE" =~ ^[a-z0-9.-]+$ ]] || die "nom de serveur invalide."
          fait=true
        else bloque=true; fi ;;
      dns:echec)
        info "Le DNS se corrige chez le gestionnaire du domaine (voir « Réparation » ci-dessus)."
        if interactif; then
          case "$(demander "r = réessayer après correction, i = certificat interne (réseau du cabinet seulement), q = quitter" q)" in
            r|R) fait=true ;;
            i|I) TLS_CHOIX=interne; fait=true ;;
            *) bloque=true ;;
          esac
        else bloque=true; fi ;;
      port_80:echec|port_443:echec)
        if [ "$MODE" = caddy ] && systemctl is-active --quiet apache2 2>/dev/null; then
          info "Apache est déjà installé et actif sur ce serveur."
          case "$(demander "1 = garder Apache et y brancher AxiorHub, 2 = arrêter Apache, q = quitter" 1)" in
            1) MODE=apache; fait=true ;;
            2) if est_root; then systemctl disable --now apache2; fait=true; else bloque=true; fi ;;
            *) bloque=true ;;
          esac
          break   # les ports 80 et 443 relèvent du même choix
        elif interactif && oui_non "Le port est-il libéré (programme arrêté) ? Relancer le contrôle" n; then fait=true
        else bloque=true; fi ;;
      port_*:echec) bloque=true ;;
      memoire:attention)
        if est_root && [ ! -e /swapfile ] && [ "$(awk '/^SwapTotal:/ {print $2}' /proc/meminfo)" = 0 ] \
           && oui_non "Créer un fichier d'échange de 2 Go (/swapfile) ?" o; then
          fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
          grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
          fait=true
        fi ;;
      *:echec) bloque=true ;;
    esac
  done 3< <(a_reparer)
  if $bloque && ! $fait; then return 1; fi
  $fait
}

titre "1/4 · Contrôle préalable"
if $CONTROLE_SEUL; then
  rc=0; controle || rc=$?
  est_root && info "Rapport rangé pour la page Paramètres : $RAPPORT"
  exit "$rc"
fi
est_root || die "lancez l'installation avec les droits d'administration : sudo bash deploy/minimal56129/installer.sh"

essai=1
until controle; do
  titre "Réparation guidée (essai $essai)"
  if ! reparer; then
    titre "Installation suspendue"
    info "Corrigez les points en échec ci-dessus, puis relancez : sudo bash deploy/minimal56129/installer.sh"
    info "Le rapport est aussi visible dans AxiorHub (Paramètres) une fois le serveur démarré : $RAPPORT"
    exit 1
  fi
  essai=$((essai + 1))
  [ "$essai" -le 5 ] || die "toujours des points en échec après 5 essais ; relancez le script une fois corrigés."
  titre "Contrôle préalable (de nouveau)"
done

# ------------------------------------------------------------------------------------------------------------- réglages
titre "2/4 · Réglages (.env)"
if [ ! -f "$ENV_FILE" ]; then install -m 600 "$ICI/env.example" "$ENV_FILE"; info "Fichier .env créé (droits 600)."; fi
chmod 600 "$ENV_FILE"
if [ "$MODE" = caddy ] && [ "$TLS_CHOIX" = acme ] && ! $ACCEPTE_LE; then
  info "Caddy va demander à Let's Encrypt un certificat pour $DOMAINE, ce qui suppose d'accepter les conditions de Let's Encrypt :"
  info "https://letsencrypt.org/repository/"
  if ! { interactif && oui_non "Acceptez-vous ces conditions ?" n; }; then
    if interactif && oui_non "Utiliser plutôt un certificat interne (serveur joignable depuis le réseau du cabinet seulement) ?" n; then
      TLS_CHOIX=interne
    else
      die "conditions non acceptées : relancez avec --accepter-letsencrypt, ou avec --tls-interne."
    fi
  fi
fi
profils=""
[ "$MODE" = caddy ] && profils="https"
for o in $(options_actives); do profils="${profils:+$profils,}$o"; done
ecrire_env AXH_DOMAINE "$DOMAINE"
ecrire_env AXIORHUB_PUBLIC_URL "https://$DOMAINE"
ecrire_env AXH_MODE "$MODE"
ecrire_env AXH_TLS "$TLS_CHOIX"
ecrire_env COMPOSE_PROFILES "$profils"
if [ "$MODE" = apache ]; then ecrire_env AXH_PROXY_DE_CONFIANCE auto-gateway
else ecrire_env AXH_PROXY_DE_CONFIANCE "$(lire_env AXH_CADDY_IP)"; fi
info "Nom : $DOMAINE · mode : $MODE · certificat : $TLS_CHOIX · profils : ${profils:-aucun}"

# ------------------------------------------------------------------------------------------------------------- démarrage
titre "3/4 · Démarrage (construction d'AxiorHub : plusieurs minutes la première fois)"
mkdir -p "$ICI/data/axiorhub" "$ICI/data/caddy/data" "$ICI/data/caddy/config" "$ICI/data/caddy-options"
chown -R "$UID_AXIORHUB:$UID_AXIORHUB" "$ICI/data/axiorhub"
chmod 700 "$ICI/data"
if [ "$MODE" = caddy ]; then
  for o in $(options_actives); do install -m 644 "$ICI/modeles-caddy/$o.caddy" "$ICI/data/caddy-options/$o.caddy"; done
fi
"${COMPOSE[@]}" up -d --build --remove-orphans
etat=""
for _ in $(seq 1 60); do
  id_axiorhub="$("${COMPOSE[@]}" ps -q axiorhub 2>/dev/null || true)"
  etat="$(docker inspect -f '{{.State.Health.Status}}' "$id_axiorhub" 2>/dev/null || true)"
  [ "$etat" = healthy ] && break
  sleep 5
done
[ "$etat" = healthy ] && info "AxiorHub a démarré." || info "AxiorHub n'est pas encore prêt : suivez « docker compose -f $ICI/compose.yml logs -f axiorhub »."
if [ "$MODE" = caddy ]; then
  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active" \
     && oui_non "Le pare-feu (ufw) est actif : ouvrir les ports 80 et 443 ?" o; then
    ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ufw allow 443/udp >/dev/null
  fi
  k=""; [ "$TLS_CHOIX" = interne ] && k="-k"
  ok_https=false
  for _ in $(seq 1 24); do
    if curl -fsS $k --max-time 10 --resolve "$DOMAINE:443:127.0.0.1" "https://$DOMAINE/healthz" >/dev/null 2>&1; then ok_https=true; break; fi
    sleep 5
  done
  $ok_https && info "HTTPS en service pour https://$DOMAINE" \
    || info "Le certificat n'est pas encore obtenu : vérifiez le DNS et suivez « docker compose -f $ICI/compose.yml logs caddy »."
else
  info "Mode Apache existant : branchez AxiorHub dans votre Apache avec l'exemple $ICI/apache-existant.example.conf"
  info "(AxiorHub écoute sur 127.0.0.1:$PORT_AXIORHUB ; rien n'a été modifié dans la configuration d'Apache)."
fi
controle >/dev/null || true   # rapport à jour (installation en place) pour la page Paramètres

# -------------------------------------------------------------------------------------------------------------- sauvegarde
titre "4/4 · Sauvegarde planifiée"
if ! $SANS_MINUTEUR && oui_non "Sauvegarder AxiorHub chaque nuit (03 h 15) dans $(lire_env AXH_SAUVEGARDE_DOSSIER) ?" o; then
  [[ "$ICI" =~ ^[A-Za-z0-9/._-]+$ ]] || die "chemin d'installation avec des caractères spéciaux : planifiez sauvegarde.sh à la main."
  sed "s|__ICI__|$ICI|g" "$ICI/axiorhub-minimal-sauvegarde.service" > /etc/systemd/system/axiorhub-minimal-sauvegarde.service
  install -m 644 "$ICI/axiorhub-minimal-sauvegarde.timer" /etc/systemd/system/axiorhub-minimal-sauvegarde.timer
  systemctl daemon-reload
  systemctl enable --now axiorhub-minimal-sauvegarde.timer >/dev/null
  info "Minuteur actif : systemctl list-timers axiorhub-minimal-sauvegarde.timer"
else
  info "Sauvegarde non planifiée ; à la main : sudo bash $ICI/sauvegarde.sh"
fi

titre "Installation terminée"
cat <<EOF
  AxiorHub : https://$DOMAINE
    Créez le compte administrateur sur /signup avec le code privé rangé dans $ICI/data/axiorhub/auth/bootstrap-token
    (lecture : sudo cat ; ne le publiez pas), puis suivez l'assistant d'installation (messagerie, IA, agenda).
  Contrôle préalable : Paramètres → Serveur (rapport du dernier contrôle) ; relancer : sudo bash $ICI/installer.sh --controle-seul
  Options, quand vous le souhaitez : sudo bash $ICI/ajouter-option.sh nextcloud | onlyoffice
  Sauvegardes : $(lire_env AXH_SAUVEGARDE_DOSSIER) — copiez-les régulièrement hors du serveur ; la sauvegarde chiffrée intégrée
    (Paramètres → Données) peut s'y ajouter.
  Documentation : docs/SERVEUR-MINIMAL.md
EOF
