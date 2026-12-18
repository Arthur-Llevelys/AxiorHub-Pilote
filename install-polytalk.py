#!/usr/bin/env python3
"""5.6.113 (lot 10) : installer l'ESSAI de PolyTalk (traduction parole vers parole, PolyTalkIO/polytalk, AGPL-3.0) sur le serveur AxiorHub, en root.

    git clone https://github.com/PolyTalkIO/polytalk /opt/polytalk          # l'administrateur choisit et vérifie la version clonée
    sudo python3 install-polytalk.py --source /opt/polytalk                  # construction et démarrage, 127.0.0.1 seulement
    sudo python3 install-polytalk.py --retirer                               # arrêt et retrait (aucune donnée gardée)

Jamais lancé par l'interface web ni par les essais automatiques. Rien n'est téléchargé par ce script : il construit les conteneurs depuis
le dépôt cloné par l'administrateur (``docker compose build``), avec un fichier de surcharge écrit ici, qui :
- publie PolyTalk sur **127.0.0.1** seulement (port 9100, sinon le premier libre jusqu'à 9119) et retire la publication des services
  internes (reconnaissance vocale, synthèses vocales) : ils ne sont joignables que par PolyTalk, sur le réseau privé de Docker ;
- pointe la traduction vers **Ollama sur ce serveur** (API compatible OpenAI, ``host.docker.internal:11434``) avec le modèle local
  d'AxiorHub (``ollama.model`` de la configuration, ou ``--modele``) : aucune donnée ne part chez un fournisseur ;
- **désactive le contexte visuel** (``VISUAL_CONTEXT_ENABLED=false``) ;
- range les fichiers audio produits par PolyTalk dans un **tmpfs** (mémoire, effacés à chaque arrêt) et règle ``save_media: false`` dans
  ``config/config.yaml`` du dépôt cloné (copié depuis l'exemple s'il manque) ;
- n'accepte que l'origine ``http://127.0.0.1:<port>`` (``ALLOWED_ORIGINS``) : AxiorHub est son seul client ;
- force la transcription et la synthèse sur les services locaux de PolyTalk (``WHISPER_BASE_URL=http://stt:8000``, sans clé) ;
- ferme les réseaux : services internes sur un réseau Docker ``internal`` (aucune sortie), conteneur ``polytalk`` relié en plus à un
  pont sans traduction d'adresse vers le serveur (Ollama, publication sur 127.0.0.1) : aucun paquet ne sort vers Internet. Au premier
  lancement seulement, un démarrage de préparation télécharge les modèles de voix, avant toute activation dans AxiorHub.

Exigences : Docker et Docker Compose 2.24.4 ou plus (balises ``!override`` et ``!reset``) ; Ollama joignable depuis Docker (même réglage
que pour Open WebUI). Enfin, l'administrateur active la page dans AxiorHub (Paramètres › IA et automatisations › Traduction en direct).
L'état (port, révision du dépôt, date) est écrit dans ``/etc/axiorhub-mail-agent/polytalk.json`` ; AxiorHub ne lit que ce fichier.

5.6.124 (lot 5) : ``configure-polytalk-serveur.py`` (installation par les boutons des Paramètres) importe ce module et reprend ses fonctions
(``contenu_surcharge``, ``preparer_config``, ``compose``, ``sain``, ``modele_local``, ``version_compose``) : toute modification vaut pour les deux.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import urllib.request

PROJET = 'axiorhub-polytalk'
PORTS = tuple(range(9100, 9120))
ETAT = Path('/etc/axiorhub-mail-agent/polytalk.json')
SURCHARGE = Path('/etc/axiorhub-mail-agent/polytalk-compose.override.yml')
CONFIG_AXIORHUB = Path('/etc/axiorhub-mail-agent/config.json')
MARQUE = '# AxiorHub Pilote — essai PolyTalk (install-polytalk.py). Ne pas modifier : relancer le script.'
COMPOSE_MINI = (2, 24, 4)
DELAI_DEMARRAGE = 1800                       # première construction : modèles de reconnaissance et de voix
SERVICES_INTERNES = ('stt', 'tts', 'supertonic-tts')


def lancer(args, delai=600, verifier=True):
    """Toute commande passe par ici (arguments en liste, délai) ; remplacée dans les essais."""
    r = subprocess.run(args, capture_output=True, text=True, timeout=delai)
    if verifier and r.returncode:
        raise RuntimeError('%s : %s' % (' '.join(args[:3]), (r.stderr or r.stdout).strip()[-300:]))
    return r


def version_compose(texte):
    m = re.search(r'(\d+)\.(\d+)\.(\d+)', texte or '')
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def port_libre(ports=PORTS):
    for port in ports:
        with socket.socket() as s:
            try:
                s.bind(('127.0.0.1', port))
                return port
            except OSError:
                continue
    raise RuntimeError('Aucun port libre entre %d et %d sur 127.0.0.1.' % (ports[0], ports[-1]))


def modele_local(argument=''):
    if argument:
        modele = argument
    else:
        try:
            modele = str((json.loads(CONFIG_AXIORHUB.read_text(encoding='utf-8')).get('ollama') or {}).get('model') or '')
        except (OSError, ValueError):
            modele = ''
    if not re.fullmatch(r'[A-Za-z0-9._:/-]{1,120}', modele):
        raise RuntimeError('Modèle local introuvable : indiquez --modele (nom d’un modèle Ollama de ce serveur).')
    return modele


def contenu_surcharge(port, modele, source, preparation=False):
    """Surcharge Docker Compose : 127.0.0.1 seulement, services internes non publiés, transcription et synthèse forcées sur les services
    locaux de PolyTalk, traduction par l'Ollama du serveur, contexte visuel éteint, audio en mémoire (tmpfs).

    Réseaux (``preparation=False``, fonctionnement normal) : les services de PolyTalk ne sont reliés qu'au réseau ``polytalk-network`` rendu
    **interne** (aucune sortie) ; seul le conteneur ``polytalk`` est aussi relié à ``axiorhub-polytalk-hote``, pont SANS traduction d'adresse
    (``enable_ip_masquerade`` à faux) : il joint le serveur (Ollama par ``host.docker.internal``) et reçoit la publication sur 127.0.0.1,
    mais aucun paquet ne peut sortir vers Internet. ``preparation=True`` : premier démarrage seulement, pour télécharger les modèles de
    reconnaissance et de voix dans leurs volumes, avant toute activation dans AxiorHub (aucune donnée du cabinet n'existe encore)."""
    if not (1024 <= int(port) <= 65535) or not re.fullmatch(r'[A-Za-z0-9._:/-]{1,120}', modele):
        raise RuntimeError('Port ou modèle invalide.')
    lignes = [MARQUE, 'services:', '  polytalk:', '    ports: !override', '      - "127.0.0.1:%d:8000"' % port,
              '    networks:', '      - polytalk-network', '      - axiorhub-polytalk-hote', '    environment:',
              '      WHISPER_BASE_URL: "http://stt:8000"', '      WHISPER_API_KEY: ""', '      WHISPER_WS_ENDPOINT: "/v1/stream/transcriptions"',
              '      TTS_BASE_URL: "http://tts:5000"', '      SUPERTONIC_TTS_BASE_URL: "http://supertonic-tts:7788"',
              '      VISUAL_CONTEXT_BASE_URL: "http://host.docker.internal:11434"', '      VISUAL_CONTEXT_API_KEY: ""',
              '      TRANSLATION_API_FORMAT: "openai_chat"', '      TRANSLATION_BASE_URL: "http://host.docker.internal:11434"',
              '      TRANSLATION_ENDPOINT: "/v1/chat/completions"', '      TRANSLATION_API_KEY: "ollama-local"', '      TRANSLATION_MODEL: "%s"' % modele,
              '      TRANSLATEGAMMA_BASE_URL: "http://host.docker.internal:11434"', '      TRANSLATEGAMMA_MODEL: "%s"' % modele,
              '      VISUAL_CONTEXT_ENABLED: "false"', '      ALLOWED_ORIGINS: "http://127.0.0.1:%d"' % port, '      APP_WORKERS: "1"',
              '      LOG_LEVEL: "WARNING"', '    volumes: !override', '      - "%s:/app/config:ro"' % (Path(source) / 'config').as_posix(),
              '      - type: tmpfs', '        target: /app/media/output']
    for service in SERVICES_INTERNES:
        lignes += ['  %s:' % service, '    ports: !reset []']
    lignes += ['networks:', '  polytalk-network:', '    internal: %s' % ('false' if preparation else 'true'), '  axiorhub-polytalk-hote:', '    driver: bridge']
    if not preparation:
        lignes += ['    driver_opts:', '      com.docker.network.bridge.enable_ip_masquerade: "false"']
    return '\n'.join(lignes) + '\n'


def preparer_config(source):
    """``config/config.yaml`` du dépôt : copié depuis l'exemple s'il manque ; ``save_media`` mis à faux (aucun fichier audio gardé)."""
    dossier = Path(source) / 'config'
    cible, exemple = dossier / 'config.yaml', dossier / 'config.yaml.example'
    if not cible.is_file():
        if not exemple.is_file():
            raise RuntimeError('config/config.yaml.example absent : est-ce bien le dépôt PolyTalk ?')
        cible.write_text(exemple.read_text(encoding='utf-8'), encoding='utf-8')
    texte = cible.read_text(encoding='utf-8')
    nouveau = re.sub(r'(?m)^(\s*save_media:\s*)true\b', r'\1false', texte)
    if nouveau != texte:
        cible.write_text(nouveau, encoding='utf-8')
    return 'save_media: false' in nouveau or 'save_media:false' in nouveau


def compose(source, *args):
    return ['docker', 'compose', '-p', PROJET, '--project-directory', str(source), '-f', str(Path(source) / 'docker-compose.yml'), '-f', str(SURCHARGE)] + list(args)


def sain(port, delai=DELAI_DEMARRAGE, pause=10, ouvrir=urllib.request.urlopen):
    fin = time.time() + delai
    while time.time() < fin:
        try:
            with ouvrir('http://127.0.0.1:%d/api/health' % port, timeout=10) as r:
                if r.status == 200 and json.loads(r.read().decode('utf-8')).get('status') == 'healthy':
                    return True
        except (OSError, ValueError):
            pass
        time.sleep(pause)
    return False


def main(argv=None, sortie=print, racine=None):
    p = argparse.ArgumentParser(description='Essai PolyTalk sur le serveur AxiorHub (Docker, 127.0.0.1 seulement)')
    p.add_argument('--source', default='', help='dépôt PolyTalk cloné par l’administrateur (ex. /opt/polytalk)')
    p.add_argument('--modele', default='', help='modèle Ollama de ce serveur pour la traduction (défaut : celui d’AxiorHub)')
    p.add_argument('--retirer', action='store_true', help='arrêter et retirer l’essai (aucune donnée gardée)')
    args = p.parse_args(argv)
    if (os.geteuid() if racine is None else racine) != 0:
        raise RuntimeError('Exécuter avec sudo python3 install-polytalk.py')
    etat = json.loads(ETAT.read_text(encoding='utf-8')) if ETAT.exists() else {}
    source = Path(args.source or etat.get('source') or '')
    if args.retirer:
        if source and SURCHARGE.exists():
            lancer(compose(source, 'down', '--volumes'), delai=600, verifier=False)
        for f in (ETAT, SURCHARGE):
            if f.exists():
                f.unlink()
        sortie('Essai PolyTalk retiré. Désactivez aussi la page dans AxiorHub si ce n’est pas fait.')
        return 0
    if not source or not (source / 'docker-compose.yml').is_file() or not (source / 'app' / 'main.py').is_file():
        raise RuntimeError('Indiquez --source : le dossier du dépôt PolyTalk cloné (docker-compose.yml et app/main.py attendus).')
    if lancer(['docker', 'version', '--format', '{{.Server.Version}}'], delai=30, verifier=False).returncode:
        raise RuntimeError('Docker absent ou arrêté.')
    if version_compose(lancer(['docker', 'compose', 'version', '--short'], delai=30, verifier=False).stdout) < COMPOSE_MINI:
        raise RuntimeError('Docker Compose 2.24.4 ou plus est nécessaire (balises !override et !reset de la surcharge).')
    modele = modele_local(args.modele)
    port = int(etat.get('port') or 0) or port_libre()
    revision = lancer(['git', '-C', str(source), 'rev-parse', 'HEAD'], delai=30, verifier=False).stdout.strip()[:40]
    preparer_config(source)
    SURCHARGE.parent.mkdir(parents=True, exist_ok=True)
    if not etat:   # premier démarrage : modèles téléchargés une fois (avant toute activation dans AxiorHub), puis réseaux fermés
        SURCHARGE.write_text(contenu_surcharge(port, modele, source, preparation=True), encoding='utf-8')
        os.chmod(SURCHARGE, 0o644)
        lancer(compose(source, 'config', '--quiet'), delai=120)
        sortie('Préparation : construction et téléchargement des modèles de reconnaissance et de voix (plusieurs minutes)…')
        lancer(compose(source, 'up', '-d', '--build'), delai=7200)
        if not sain(port):
            raise RuntimeError('Préparation de PolyTalk inachevée : docker compose -p %s logs' % PROJET)
        lancer(compose(source, 'down'), delai=600)
    SURCHARGE.write_text(contenu_surcharge(port, modele, source), encoding='utf-8')
    os.chmod(SURCHARGE, 0o644)
    lancer(compose(source, 'config', '--quiet'), delai=120)                      # surcharge comprise et valide avant toute construction
    sortie('Démarrage de PolyTalk, réseaux fermés (aucune sortie vers Internet)…')
    lancer(compose(source, 'up', '-d', '--build', '--force-recreate'), delai=7200)
    if not sain(port):
        raise RuntimeError('PolyTalk ne répond pas sur http://127.0.0.1:%d/api/health : docker compose -p %s logs' % (port, PROJET))
    ETAT.write_text(json.dumps({'port': port, 'revision': revision, 'source': str(source), 'modele': modele,
                                'installe_le': datetime.now(timezone.utc).isoformat(timespec='seconds')}, ensure_ascii=False) + '\n', encoding='utf-8')
    os.chmod(ETAT, 0o644)
    sortie('PolyTalk en service sur http://127.0.0.1:%d/ (révision %s). Activez la page dans AxiorHub : Paramètres › IA et automatisations.' % (
        port, revision or 'inconnue'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
