#!/usr/bin/env bash
# AxiorHub Pilote 5.6.129 (lot SV) — sauvegarde du serveur minimal, lancée chaque nuit par axiorhub-minimal-sauvegarde.timer
# (installé par installer.sh) ou à la main : sudo bash deploy/minimal56129/sauvegarde.sh [dossier]
#
# Instantané cohérent : services arrêtés le temps de la copie (une à quelques minutes), bases SQLite vérifiées dans l'archive
# (deploy/vps/verify-backup.py), empreintes SHA-256, redémarrage même en cas d'erreur. Options présentes (Nextcloud, OnlyOffice) :
# Nextcloud en maintenance et base MariaDB exportée.
# Les archives contiennent les dossiers du cabinet, la configuration (.env) et les clés du coffre : dossier privé (700), copie hors du
# serveur indispensable. Aucune ancienne sauvegarde n'est supprimée, sauf si AXH_SAUVEGARDE_GARDER (dans .env) vaut plus que 0.
set -euo pipefail
umask 077
ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RACINE="$(cd "$ICI/../.." && pwd)"
ENV_FILE="$ICI/.env"
[ -f "$ENV_FILE" ] || { echo "Erreur : $ENV_FILE absent (lancez d'abord installer.sh)." >&2; exit 1; }
lire_env() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1; }
DEST="${1:-$(lire_env AXH_SAUVEGARDE_DOSSIER)}"; DEST="${DEST:-/var/backups/axiorhub-minimal}"
GARDER="$(lire_env AXH_SAUVEGARDE_GARDER)"; GARDER="${GARDER:-0}"
[[ "$GARDER" =~ ^[0-9]+$ ]] || { echo "Erreur : AXH_SAUVEGARDE_GARDER doit être un nombre." >&2; exit 1; }
STAMP="$(date +%Y-%m-%d_%H%M%S)"
COMPOSE=(docker compose -f "$ICI/compose.yml" --env-file "$ENV_FILE" --project-directory "$ICI")

mkdir -p "$DEST"; chmod 700 "$DEST"
# Place disponible : au moins la taille des données (archive compressée, en pratique plus petite)
besoin=$(du -sk "$ICI/data" 2>/dev/null | awk '{print $1}')
libre=$(df -Pk "$DEST" | awk 'NR==2 {print $4}')
if [ -n "$besoin" ] && [ -n "$libre" ] && [ "$libre" -lt "$besoin" ]; then
  echo "Erreur : place insuffisante dans $DEST ($((libre / 1024)) Mo libres, $((besoin / 1024)) Mo de données). Rien n'a été arrêté." >&2
  exit 1
fi

WORK="$(mktemp -d "$DEST/.instantane-XXXXXX")"
mapfile -t EN_MARCHE < <("${COMPOSE[@]}" ps --status running --services)
ARRETES=()
MAINTENANCE=false
remettre() {
  local rc=$?
  if $MAINTENANCE; then "${COMPOSE[@]}" exec -T -u www-data nextcloud php occ maintenance:mode --off >/dev/null || rc=1; fi
  if ((${#ARRETES[@]})); then "${COMPOSE[@]}" start "${ARRETES[@]}" >/dev/null || rc=1; fi
  if [[ -d "$WORK" ]]; then rm -rf -- "$WORK"; fi
  exit "$rc"
}
trap remettre EXIT
en_marche() { local s; for s in "${EN_MARCHE[@]}"; do [ "$s" = "$1" ] && return 0; done; return 1; }

if en_marche nextcloud; then
  mode="$("${COMPOSE[@]}" exec -T -u www-data nextcloud php occ config:system:get maintenance || true)"
  if [[ "$mode" != true && "$mode" != 1 ]]; then
    "${COMPOSE[@]}" exec -T -u www-data nextcloud php occ maintenance:mode --on >/dev/null
    MAINTENANCE=true
  fi
fi
for s in axiorhub axiorhub-travaux axiorhub-veille nextcloud nextcloud-cron onlyoffice; do
  en_marche "$s" && ARRETES+=("$s")
done
if ((${#ARRETES[@]})); then "${COMPOSE[@]}" stop -t 300 "${ARRETES[@]}"; fi
if en_marche nextcloud-db; then
  "${COMPOSE[@]}" exec -T nextcloud-db sh -c 'exec mariadb-dump --single-transaction -u root -p"$MYSQL_ROOT_PASSWORD" nextcloud' \
    > "$WORK/nextcloud-db.sql"
fi
# Les archives de la sauvegarde intégrée (Paramètres → Données) et les exports ont leur propre rétention : ils ne sont pas recopiés.
parties=(axiorhub)
for d in nextcloud onlyoffice; do [ -d "$ICI/data/$d" ] && parties+=("$d"); done
tar -C "$ICI/data" --exclude='sauvegardes5688' --exclude='exports5688' --exclude='.travail5688' -czf "$WORK/donnees.tar.gz" "${parties[@]}"
cp "$ENV_FILE" "$WORK/env.sauvegarde"
cp "$ICI/compose.yml" "$WORK/compose.sauvegarde.yml"
python3 "$RACINE/deploy/vps/verify-backup.py" "$WORK/donnees.tar.gz" > "$WORK/verification.json"
(cd "$WORK" && sha256sum -- * > SHA256SUMS)
mv "$WORK" "$DEST/$STAMP"
printf 'Sauvegarde vérifiée : %s\n' "$DEST/$STAMP"

if [ "$GARDER" -gt 0 ]; then
  # Seulement les dossiers créés par ce script (nom AAAA-MM-JJ_HHMMSS), les plus anciens au-delà du nombre choisi.
  mapfile -t ANCIENNES < <(find "$DEST" -mindepth 1 -maxdepth 1 -type d -regextype posix-extended \
    -regex '.*/[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}' -printf '%f\n' | sort | head -n -"$GARDER")
  for a in "${ANCIENNES[@]}"; do rm -rf -- "${DEST:?}/$a"; printf 'Ancienne sauvegarde retirée (AXH_SAUVEGARDE_GARDER=%s) : %s\n' "$GARDER" "$a"; done
fi
