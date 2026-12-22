#!/usr/bin/env bash
# AxiorHub Pilote 5.6.129 (lot SV) — ajouter plus tard une option au serveur minimal (depuis la racine du dépôt) :
#
#   sudo bash deploy/minimal56129/ajouter-option.sh nextcloud  [--domaine cloud.<domaine-du-cabinet>]
#   sudo bash deploy/minimal56129/ajouter-option.sh onlyoffice [--domaine office.<domaine-du-cabinet>]
#
# Étapes : contrôle préalable du nouveau nom (DNS) et des ressources avec l'option (mémoire, disque) ; mots de passe de l'option
# générés dans .env (jamais affichés) ; profil ajouté à COMPOSE_PROFILES ; nom HTTPS ajouté à Caddy ; démarrage.
# Retirer une option : enlevez-la de COMPOSE_PROFILES dans .env, puis
#   docker compose -f deploy/minimal56129/compose.yml --env-file deploy/minimal56129/.env up -d --remove-orphans
# (ses données restent dans data/ ; rien n'est effacé).
set -euo pipefail
umask 027

ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RACINE="$(cd "$ICI/../.." && pwd)"
ENV_FILE="$ICI/.env"
COMPOSE=(docker compose -f "$ICI/compose.yml" --env-file "$ENV_FILE" --project-directory "$ICI")

die() { printf '\nErreur : %s\n' "$*" >&2; exit 1; }
titre() { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
lire_env() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1; }
ecrire_env() {
  local cle="$1" val="$2"
  [[ "$val" =~ ^[A-Za-z0-9._:/,@+=-]*$ ]] || die "valeur refusée pour $cle (caractères spéciaux)."
  if grep -q "^$cle=" "$ENV_FILE"; then sed -i "s|^$cle=.*|$cle=$val|" "$ENV_FILE"; else printf '%s=%s\n' "$cle" "$val" >> "$ENV_FILE"; fi
}
secret_si_vide() {
  local cle="$1"
  [ -n "$(lire_env "$cle")" ] || ecrire_env "$cle" "$(python3 -c 'import secrets; print(secrets.token_urlsafe(30))')"
}

OPTION="${1:-}"; shift || true
case "$OPTION" in
  nextcloud) CLE_DOMAINE=AXH_DOMAINE_CLOUD; PREFIXE_NOM=cloud; NOM_OPTION=Nextcloud ;;
  onlyoffice) CLE_DOMAINE=AXH_DOMAINE_OFFICE; PREFIXE_NOM=office; NOM_OPTION=OnlyOffice ;;
  *) die "option attendue : nextcloud ou onlyoffice (exemple : sudo bash deploy/minimal56129/ajouter-option.sh nextcloud)." ;;
esac
NOM=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --domaine) [ "$#" -ge 2 ] || die "valeur attendue après --domaine"; NOM="$2"; shift 2 ;;
    *) die "option inconnue : $1" ;;
  esac
done
[ "$(id -u)" -eq 0 ] || die "lancez ce script avec sudo."
[ -f "$ENV_FILE" ] || die "serveur minimal non installé : lancez d'abord sudo bash deploy/minimal56129/installer.sh"
command -v docker >/dev/null 2>&1 || die "Docker est absent : relancez installer.sh."

MODE="$(lire_env AXH_MODE)"; MODE="${MODE:-caddy}"
TLS_CHOIX="$(lire_env AXH_TLS)"; TLS_CHOIX="${TLS_CHOIX:-acme}"
PRINCIPAL="$(lire_env AXH_DOMAINE)"
PROFILS="$(lire_env COMPOSE_PROFILES)"
NOM="${NOM:-$(lire_env "$CLE_DOMAINE")}"
if [ -z "$NOM" ]; then
  propose="$PREFIXE_NOM.${PRINCIPAL#*.}"
  if [ -t 0 ]; then read -r -p "  Nom du serveur pour $NOM_OPTION [$propose] : " NOM; fi
  NOM="${NOM:-$propose}"
fi
NOM="$(printf '%s' "$NOM" | tr 'A-Z' 'a-z')"
[[ "$NOM" =~ ^[a-z0-9.-]+$ ]] || die "nom de serveur invalide : $NOM"
[ "$NOM" != "$PRINCIPAL" ] || die "$NOM_OPTION a besoin de son propre nom, distinct de $PRINCIPAL."

titre "Contrôle préalable ($NOM_OPTION sur $NOM)"
PORT_AXIORHUB="$(lire_env AXIORHUB_PORT)"; PORT_AXIORHUB="${PORT_AXIORHUB:-8626}"
args=(--domaine "$NOM" --mode "$MODE" --tls "$TLS_CHOIX" --deja-installe --port-axiorhub "$PORT_AXIORHUB")
for o in $(printf '%s' "$PROFILS" | tr ',' '\n' | grep -xE 'nextcloud|onlyoffice' || true) "$OPTION"; do args+=(--option "$o"); done
if ! (cd "$RACINE" && python3 -m agent.preflight56129 "${args[@]}"); then
  die "corrigez les points en échec ci-dessus (souvent : l'enregistrement DNS de $NOM), puis relancez ce script."
fi

titre "Réglages de $NOM_OPTION"
ecrire_env "$CLE_DOMAINE" "$NOM"
if [ "$OPTION" = nextcloud ]; then
  secret_si_vide NEXTCLOUD_ADMIN_PASSWORD; secret_si_vide MYSQL_PASSWORD; secret_si_vide MYSQL_ROOT_PASSWORD
  mkdir -p "$ICI/data/nextcloud" "$ICI/data/mariadb"
else
  secret_si_vide ONLYOFFICE_JWT_SECRET
  mkdir -p "$ICI/data/onlyoffice/data" "$ICI/data/onlyoffice/logs"
fi
case ",$PROFILS," in *",$OPTION,"*) ;; *) PROFILS="${PROFILS:+$PROFILS,}$OPTION" ;; esac
ecrire_env COMPOSE_PROFILES "$PROFILS"
chmod 600 "$ENV_FILE"
if [ "$MODE" = caddy ]; then
  mkdir -p "$ICI/data/caddy-options"
  install -m 644 "$ICI/modeles-caddy/$OPTION.caddy" "$ICI/data/caddy-options/$OPTION.caddy"
fi
info "Mots de passe générés dans $ENV_FILE (lecture : sudo grep ; jamais affichés ici)."

titre "Démarrage de $NOM_OPTION (téléchargement de l'image : quelques minutes)"
"${COMPOSE[@]}" up -d

titre "$NOM_OPTION ajouté"
if [ "$MODE" = apache ]; then
  modele=nextcloud.conf; [ "$OPTION" = onlyoffice ] && modele=office.conf
  info "Mode Apache existant : ajoutez l'hôte virtuel à partir de $RACINE/deploy/vps/apache/$modele (__DOMAIN__ → $NOM),"
  info "puis le certificat avec votre outil habituel (par exemple certbot --apache -d $NOM)."
fi
if [ "$OPTION" = nextcloud ]; then
  cat <<EOF
  Nextcloud : https://$NOM — compte « $(lire_env NEXTCLOUD_ADMIN_USER) », mot de passe : NEXTCLOUD_ADMIN_PASSWORD dans $ENV_FILE.
  Dans Nextcloud, créez un compte technique « axiorhub » et un mot de passe d'application, puis renseignez-les dans
  AxiorHub (Paramètres → Connexions → Nextcloud).
EOF
else
  cat <<EOF
  OnlyOffice : https://$NOM — secret partagé : ONLYOFFICE_JWT_SECRET dans $ENV_FILE.
  Renseignez l'adresse et ce secret dans AxiorHub (voir docs/INSTALLATION-EDITEUR-DOCUMENTS.md) et, si Nextcloud est présent,
  dans son application ONLYOFFICE.
EOF
fi
