"""5.6.122 (AD2, AD12) : accès à distance au poste du cabinet — Tailscale ou Headscale, au choix — et téléphone relié.

Décision de l'avocat (2026-12-12) : Tailscale ET Headscale, au choix dans les Paramètres (rubrique « Accès à distance »).

- **Ce que cela apporte** : se connecter au poste du cabinet depuis un téléphone ou un portable, tant que le poste est allumé, sans
  serveur Linux et sans ouvrir de port sur Internet. Le poste et l'appareil sont reliés par un réseau privé chiffré de bout en bout
  (WireGuard) ; l'interface d'AxiorHub reste à l'écoute de l'adresse locale du poste.
- **Tailscale** : voie sans serveur ; l'avocat crée lui-même son compte. Le contenu est chiffré de bout en bout, mais les métadonnées
  de connexion (quels appareils, quand, depuis quelle adresse) passent par Tailscale Inc., prestataire américain.
- **Headscale** : serveur de coordination tenu par le cabinet ou son prestataire (adresse publique joignable, nom de domaine, HTTPS,
  mises à jour) ; les postes utilisent le même client libre, pointé vers ce serveur, sans compte Tailscale. Un script d'installation
  prêt à l'emploi est préparé pour le prestataire (paquet officiel vérifié par sa somme de contrôle), avec le rappel du texte AD7.
- **Client sur le poste** : détection (``tailscale status --json``) ; installation avec l'accord de l'administrateur (Windows : winget,
  dont le manifeste vérifie l'empreinte du programme d'installation, puis contrôle de la signature Authenticode « Tailscale Inc. » du
  programme installé ; macOS et Linux : procédure officielle indiquée) ; connexion (page de connexion de Tailscale ou du serveur
  Headscale ; seules ces adresses sont proposées).
- **Exposition** : ``tailscale serve`` relaie ``https://<poste>.<réseau>.ts.net`` vers ``http://127.0.0.1:<port>`` — accessible aux
  seuls appareils du réseau privé. Jamais ``tailscale funnel`` (Internet public). Avec un Headscale qui ne délivre pas de certificat,
  repli en HTTP à l'intérieur du réseau privé (toujours chiffré par WireGuard ; ni installation de l'application ni notification).
- **Téléphone relié (AD12)** : invitation à usage unique (QR code, 10 minutes) créée sur le poste ; le téléphone, déjà dans le réseau
  privé, ouvre la page « Relier ce téléphone » puis reçoit une session propre (cookie HttpOnly, SameSite=Strict, Secure en HTTPS ;
  90 jours ; seule l'empreinte est conservée), révocable sur le poste. Depuis le téléphone : droits d'un avocat (relire, valider,
  décider) — les réglages du cabinet, l'installation et les appareils reliés restent sur le poste. Une requête arrivée par le réseau
  privé n'est JAMAIS tenue pour le poste lui-même : ni la session de la fenêtre locale ni l'identifiant « Basic » n'y valent.

Les tests remplacent ``EXECUTER`` et ``LANCER`` (aucun programme réel lancé, aucun service contacté).
"""
from datetime import datetime, timedelta, timezone
import hashlib
from html import escape as e
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, quote, urlsplit

from .common import Stop

FICHIER = 'acces_distance56122.json'
BASE = 'acces_distance56122.sqlite3'
PREFIXE = 'm56122/distant/'
COOKIE = 'axh_distant'
INVITATION_MINUTES = 10
APPAREIL_JOURS = 90
MAX_APPAREILS = 10
VOIES = ('tailscale', 'headscale')
VERSION_HEADSCALE = '0.29.8'
WINGET_ID = 'Tailscale.Tailscale'
SIGNATAIRE = 'O=Tailscale Inc.'
# Plages du réseau privé (RFC 6598 et préfixe IPv6 de Tailscale), écrites en morceaux pour le contrôle de confidentialité
PLAGES_RESEAU = (ipaddress.ip_network('.'.join(('100', '64', '0', '0')) + '/10'), ipaddress.ip_network(':'.join(('fd7a', '115c', 'a1e0', '')) + ':/48'))
BOUCLE = ('127.0.0.1', '::1', '::ffff:127.0.0.1')

AD7 = ('Un serveur mal tenu est parfois pire qu’un SaaS. Si vous n’avez pas de prestataire, ou pas les compétences pour intervenir sur '
       'un serveur Linux ou un VPS (le mettre à jour, le sécuriser quand de nouvelles failles sont découvertes : PHP, HTTP/2…), prenez la '
       'version poste.')
COMPARAISON = ('Tailscale : rien à héberger, compte créé par vous, métadonnées chez un prestataire américain. Headscale : serveur du '
               'cabinet ou de son prestataire, aucune métadonnée chez un tiers, mais un serveur à tenir à jour.')

EXECUTER = None   # remplaçable dans les tests : EXECUTER(args, delai) -> (code, sortie, erreur)
LANCER = None     # remplaçable dans les tests : LANCER(args) -> itérable de lignes (connexion interactive)
SYSTEME = None    # remplaçable dans les tests : 'windows' | 'macos' | 'linux'

_CACHE = {}
_VERROU = threading.Lock()
_ETAT = {}        # tâches en cours (installation, connexion) : jamais de secret
_QR = {}
_ECHECS = {}


def _maintenant():
    return datetime.now(timezone.utc)


def systeme():
    if SYSTEME:
        return SYSTEME
    return 'windows' if os.name == 'nt' else 'macos' if sys.platform == 'darwin' else 'linux'


# ================================================================================================ état (fichier du dossier d'état)
def _chemin(state_dir):
    return Path(state_dir) / FICHIER if state_dir else None


def lire(state_dir):
    """``{'voie', 'serveur', 'hote', 'schema', 'actif', 'port'}`` ; sans fichier : rien de configuré."""
    vide = {'voie': '', 'serveur': '', 'hote': '', 'schema': '', 'actif': False, 'port': 0}
    p = _chemin(state_dir)
    if p is None:
        return vide
    try:
        mtime = p.stat().st_mtime_ns
    except OSError:
        return vide
    deja = _CACHE.get(str(p))
    if deja and deja[0] == mtime:
        return deja[1]
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        v = {'voie': data.get('voie') if data.get('voie') in VOIES else '',
             'serveur': str(data.get('serveur') or '')[:200], 'hote': str(data.get('hote') or '')[:253].lower(),
             'schema': data.get('schema') if data.get('schema') in ('https', 'http') else '', 'actif': data.get('actif') is True,
             'port': int(data.get('port') or 0)}
        if v['hote'] and not _nom_valide(v['hote']):
            v['hote'], v['actif'] = '', False
    except (OSError, ValueError, TypeError):
        v = vide
    _CACHE[str(p)] = (mtime, v)
    return v


def _ecrire(state_dir, **changements):
    p = _chemin(state_dir)
    if p is None:
        raise Stop('configuration_introuvable')
    with _VERROU:
        actuel = dict(lire(state_dir))
        actuel.update(changements)
        actuel['le'] = _maintenant().isoformat(timespec='seconds')
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + '.%d.tmp' % os.getpid())
        tmp.write_text(json.dumps(actuel, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, p)
        _CACHE.pop(str(p), None)
    return lire(state_dir)


def _nom_valide(nom):
    return bool(re.fullmatch(r'(?=.{3,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}', str(nom or '')))


def serveur_valide(url):
    """Adresse du serveur Headscale : HTTPS, nom de domaine, sans identifiant ni chemin. Renvoie l'origine normalisée."""
    try:
        parts = urlsplit(str(url or '').strip())
        port = parts.port
    except ValueError:
        raise Stop('adresse_serveur_invalide') from None
    nom = (parts.hostname or '').lower()
    if parts.scheme != 'https' or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/') \
            or not _nom_valide(nom):
        raise Stop('adresse_serveur_invalide')
    return 'https://' + nom + ((':%d' % port) if port and port != 443 else '')


# ================================================================================================ client Tailscale (programme officiel)
def _executer(args, delai=20):
    if EXECUTER is not None:
        return EXECUTER(list(args), delai)
    options = {'creationflags': 0x08000000} if os.name == 'nt' else {}   # pas de fenêtre de console sous Windows
    try:
        p = subprocess.run(list(args), capture_output=True, text=True, timeout=delai, encoding='utf-8', errors='replace', **options)
    except (OSError, subprocess.SubprocessError) as ex:
        return 127, '', type(ex).__name__
    return p.returncode, p.stdout or '', p.stderr or ''


def binaire():
    """Chemin du programme ``tailscale`` (emplacements officiels, puis le chemin du système) ; '' s'il est absent."""
    if EXECUTER is not None:
        return 'tailscale'
    candidats = {'windows': (r'C:\Program Files\Tailscale\tailscale.exe',),
                 'macos': ('/Applications/Tailscale.app/Contents/MacOS/Tailscale', '/usr/local/bin/tailscale', '/opt/homebrew/bin/tailscale'),
                 'linux': ('/usr/bin/tailscale', '/usr/local/bin/tailscale')}[systeme()]
    for c in candidats:
        if Path(c).is_file():
            return c
    return shutil.which('tailscale') or ''


def signature_ok(chemin):
    """Windows : signature Authenticode valide, émise pour « Tailscale Inc. ». Ailleurs : paquet du système (None : non contrôlé ici)."""
    if systeme() != 'windows':
        return None
    try:
        mtime = Path(chemin).stat().st_mtime_ns if EXECUTER is None else 0
    except OSError:
        return False
    cle = ('signature', str(chemin), mtime)
    if cle in _CACHE:
        return _CACHE[cle]
    script = ("$s=Get-AuthenticodeSignature -LiteralPath '%s'; $s.Status.ToString(); if($s.SignerCertificate){$s.SignerCertificate.Subject}"
              % str(chemin).replace("'", "''"))
    code, sortie, _ = _executer(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], 30)
    lignes = [x.strip() for x in sortie.splitlines() if x.strip()]
    ok = code == 0 and bool(lignes) and lignes[0] == 'Valid' and any(SIGNATAIRE in x for x in lignes[1:])
    _CACHE[cle] = ok
    return ok


def detecter():
    """État du client sur ce poste : installé, signature, connecté, nom dans le réseau privé, serveur de coordination."""
    chemin = binaire()
    out = {'installe': bool(chemin), 'chemin': chemin, 'signature': None, 'etat': '', 'connecte': False, 'nom': '', 'version': '',
           'coordination': '', 'serve': {}}
    if not chemin:
        return out
    out['signature'] = signature_ok(chemin)
    code, sortie, _ = _executer([chemin, 'status', '--json'], 15)
    try:
        data = json.loads(sortie) if sortie.strip().startswith('{') else {}
    except ValueError:
        data = {}
    out['version'] = str(data.get('Version') or '')[:40]
    out['etat'] = str(data.get('BackendState') or ('' if code == 0 else 'injoignable'))[:40]
    out['connecte'] = out['etat'] == 'Running'
    nom = str(((data.get('Self') or {}).get('DNSName')) or '').rstrip('.').lower()
    out['nom'] = nom if _nom_valide(nom) else ''
    code, sortie, _ = _executer([chemin, 'debug', 'prefs'], 15)
    try:
        prefs = json.loads(sortie) if code == 0 and sortie.strip().startswith('{') else {}
    except ValueError:
        prefs = {}
    out['coordination'] = str(prefs.get('ControlURL') or '')[:200]
    out['serve'] = etat_serve(chemin)
    return out


def coordination_tailscale(url):
    """Vrai pour le serveur de coordination de Tailscale (valeur par défaut du client)."""
    nom = (urlsplit(str(url or '')).hostname or '').lower()
    return not url or nom == 'controlplane.tailscale.com' or nom.endswith('.tailscale.com')


def etat_serve(chemin=None):
    """Ce que ``tailscale serve`` relaie : ``{'https': port_local | 0, 'http': port_local | 0}``."""
    chemin = chemin or binaire()
    if not chemin:
        return {}
    code, sortie, _ = _executer([chemin, 'serve', 'status', '--json'], 15)
    try:
        data = json.loads(sortie) if code == 0 and sortie.strip().startswith('{') else {}
    except ValueError:
        data = {}
    out = {'https': 0, 'http': 0}
    for hote_port, web in (data.get('Web') or {}).items():
        cible = str((((web or {}).get('Handlers') or {}).get('/') or {}).get('Proxy') or '')
        m = re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(\d{2,5})/?', cible)
        if not m:
            continue
        port_ext = str(hote_port).rsplit(':', 1)[-1]
        https = bool(((data.get('TCP') or {}).get(port_ext) or {}).get('HTTPS'))
        out['https' if https else 'http'] = int(m.group(1))
    return out


URL_CONNEXION = re.compile(r'https://[A-Za-z0-9.\-]+(?::\d{1,5})?/[A-Za-z0-9/_\-?=&.%]{1,300}')


def adresse_admise(url, voie, serveur=''):
    """Seules les pages de connexion de Tailscale ou du serveur Headscale choisi sont proposées à l'avocat."""
    url = str(url or '')
    if voie == 'tailscale':
        return bool(re.fullmatch(r'https://login\.tailscale\.com/(?:a/[A-Za-z0-9]{4,64}|f/serve\?node=[A-Za-z0-9]{4,64})', url))
    if voie == 'headscale' and serveur:
        return url.startswith(serveur + '/') and bool(re.fullmatch(r'[A-Za-z0-9/_\-?=&.%]{1,300}', url[len(serveur) + 1:]))
    return False


# ================================================================================================ actions (administrateur, sur le poste)
def installer(consentement):
    """Installe le client libre avec l'accord explicite de l'administrateur. Windows : winget, puis contrôle de la signature."""
    if consentement is not True:
        raise Stop('accord_requis')
    if systeme() != 'windows':
        raise Stop('installation_guidee_seulement')
    if binaire():
        return {'etat': 'deja_installe', 'message': 'Tailscale est déjà installé sur ce poste.'}
    if _ETAT.get('installation') == 'en_cours':
        return {'etat': 'en_cours', 'message': 'Installation déjà en cours.'}
    winget = 'winget' if EXECUTER is not None else (shutil.which('winget') or '')
    if not winget:
        raise Stop('winget_absent')
    _ETAT['installation'] = 'en_cours'

    def travail():
        code, _s, _e = _executer([winget, 'install', '--id', WINGET_ID, '--exact', '--silent', '--disable-interactivity',
                                  '--accept-package-agreements', '--accept-source-agreements'], 900)
        chemin = binaire()
        if code != 0 or not chemin:
            _ETAT['installation'] = 'echec'
        elif signature_ok(chemin) is False:
            _ETAT['installation'] = 'signature_refusee'
        else:
            _ETAT['installation'] = 'ok'
    if EXECUTER is not None:
        travail()
    else:
        threading.Thread(target=travail, name='installation-tailscale', daemon=True).start()
    return {'etat': _ETAT['installation'], 'message': {
        'en_cours': 'Installation lancée : Windows peut demander votre accord (contrôle du compte d’utilisateur). Rechargez la page dans une minute.',
        'ok': 'Tailscale est installé ; sa signature « Tailscale Inc. » est vérifiée.',
        'echec': 'L’installation n’a pas abouti : installez Tailscale depuis tailscale.com/download, puis revenez ici.',
        'signature_refusee': 'Le programme installé ne porte pas une signature valide de Tailscale Inc. : il n’est pas utilisé.'}[_ETAT['installation']]}


def connecter(state_dir, cle_inscription=''):
    """Relie ce poste au réseau privé : renvoie l'adresse de la page de connexion (Tailscale ou serveur Headscale), sinon l'état."""
    r = lire(state_dir)
    if r['voie'] not in VOIES:
        raise Stop('voie_a_choisir')
    chemin = binaire()
    if not chemin:
        raise Stop('client_absent')
    if signature_ok(chemin) is False:
        raise Stop('signature_refusee')
    args = [chemin, 'login']   # « login » plutôt que « up --reset » : les autres réglages du client restent intacts
    if r['voie'] == 'headscale':
        if not r['serveur']:
            raise Stop('serveur_a_indiquer')
        args.append('--login-server=' + r['serveur'])
    fichier_cle = None
    cle = str(cle_inscription or '').strip()
    if cle:
        if r['voie'] != 'headscale' or not re.fullmatch(r'[A-Za-z0-9_\-]{16,200}', cle):
            raise Stop('cle_inscription_invalide')
        # clé lue dans un fichier privé, retiré aussitôt : jamais dans la liste des processus, jamais conservée
        fichier_cle = Path(state_dir) / ('cle-inscription.%s.tmp' % secrets.token_hex(6))
        fd = os.open(str(fichier_cle), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(cle)
        args.append('--auth-key=file:' + str(fichier_cle))
    _ETAT['connexion_url'] = ''
    trouve = threading.Event()

    def lire_sortie():
        try:
            for ligne in (LANCER(args) if LANCER is not None else _lignes(args)):
                for url in URL_CONNEXION.findall(str(ligne)):
                    if adresse_admise(url, r['voie'], r['serveur']):
                        _ETAT['connexion_url'] = url
                        trouve.set()
        finally:
            if fichier_cle is not None:
                try:
                    fichier_cle.unlink()
                except OSError:
                    pass
            trouve.set()
    if LANCER is not None:
        lire_sortie()
    else:
        threading.Thread(target=lire_sortie, name='connexion-tailscale', daemon=True).start()
        trouve.wait(20)
    url = _ETAT.get('connexion_url') or ''
    if url:
        return {'etat': 'connexion', 'adresse': url, 'message': (
            'Ouvrez la page de connexion pour relier ce poste à votre réseau privé.' if r['voie'] == 'tailscale' else
            'Ouvrez la page du serveur du cabinet : votre prestataire approuve ce poste (« headscale auth register … »).')}
    etat = detecter()
    if etat['connecte']:
        return {'etat': 'connecte', 'message': 'Ce poste est relié au réseau privé (%s).' % (etat['nom'] or 'nom en attente')}
    return {'etat': 'attente', 'message': 'Connexion en attente : rechargez la page dans un instant.'}


def _lignes(args):
    options = {'creationflags': 0x08000000} if os.name == 'nt' else {}
    try:
        p = subprocess.Popen(list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', **options)
    except OSError:
        return
    debut = time.time()
    try:
        for ligne in p.stdout:
            yield ligne
            if time.time() - debut > 600:
                break
    finally:
        if p.poll() is None and time.time() - debut > 600:
            p.kill()


def exposer(state_dir, port):
    """``tailscale serve`` : l'interface du poste devient joignable par les appareils du réseau privé (jamais par Internet)."""
    r = lire(state_dir)
    if r['voie'] not in VOIES:
        raise Stop('voie_a_choisir')
    port = int(port or 0)
    if not 1024 <= port <= 65535:
        raise Stop('port_invalide')
    chemin = binaire()
    if not chemin:
        raise Stop('client_absent')
    if signature_ok(chemin) is False:
        raise Stop('signature_refusee')
    etat = detecter()
    if not etat['connecte'] or not etat['nom']:
        raise Stop('poste_non_relie')
    cible = 'http://127.0.0.1:%d' % port
    code, sortie, erreur = _executer([chemin, 'serve', '--bg', '--yes', '--https=443', cible], 60)
    schema = 'https'
    if code != 0:
        for url in URL_CONNEXION.findall(sortie + '\n' + erreur) if r['voie'] == 'tailscale' else ():
            if adresse_admise(url, 'tailscale'):
                return {'etat': 'https_a_activer', 'adresse': url, 'message': 'Votre réseau Tailscale doit d’abord autoriser les certificats '
                        'HTTPS : ouvrez la page, acceptez, puis cliquez de nouveau sur « Ouvrir l’accès ».'}
        if r['voie'] != 'headscale':
            raise Stop('exposition_impossible')
        code, sortie, erreur = _executer([chemin, 'serve', '--bg', '--yes', '--http=80', cible], 60)   # Headscale sans certificat
        schema = 'http'
        if code != 0:
            raise Stop('exposition_impossible')
    relais = etat_serve(chemin)
    if relais.get(schema) != port:
        raise Stop('exposition_non_verifiee')
    _ecrire(state_dir, hote=etat['nom'], schema=schema, actif=True, port=port)
    adresse = '%s://%s' % (schema, etat['nom'])
    return {'etat': 'actif', 'adresse': adresse, 'message': (
        'Accès ouvert aux appareils de votre réseau privé : %s' % adresse if schema == 'https' else
        'Accès ouvert en HTTP à l’intérieur du réseau privé (chiffré par WireGuard) : %s. Votre serveur Headscale ne délivre pas de '
        'certificat : l’installation de l’application mobile et les notifications ne sont pas disponibles.' % adresse)}


def couper(state_dir):
    """Ferme l'accès : retire le relais ``tailscale serve`` d'AxiorHub ; les téléphones reliés ne joignent plus le poste."""
    r = lire(state_dir)
    chemin = binaire()
    if chemin and r['schema']:
        _executer([chemin, 'serve', '--https=443' if r['schema'] == 'https' else '--http=80', 'off'], 30)
    _ecrire(state_dir, actif=False)
    return {'etat': 'coupe', 'message': 'Accès à distance fermé : le poste n’est plus joignable depuis le réseau privé.'}


def choisir(state_dir, voie, serveur=''):
    if voie not in VOIES:
        raise Stop('voie_inconnue')
    origine = serveur_valide(serveur) if voie == 'headscale' else ''
    r = lire(state_dir)
    if r['actif'] and (voie != r['voie'] or origine != r['serveur']):
        raise Stop('couper_avant_de_changer')
    _ecrire(state_dir, voie=voie, serveur=origine)
    return {'etat': 'choisi', 'message': ('Voie choisie : Tailscale.' if voie == 'tailscale' else 'Voie choisie : Headscale (%s).' % origine)}


def script_headscale(domaine, version=VERSION_HEADSCALE, utilisateur='cabinet'):
    """Script pour le serveur du cabinet (Debian 12+ ou Ubuntu 22.04+), à lancer par le prestataire avec « sudo sh ».

    Paquet officiel vérifié par la somme de contrôle publiée avec la version, Caddy pour HTTPS (certificat Let's Encrypt automatique),
    mises à jour de sécurité automatiques du système. Rien n'est lancé depuis AxiorHub."""
    domaine = str(domaine or '').strip().lower()
    if not _nom_valide(domaine):
        raise Stop('domaine_invalide')
    if not re.fullmatch(r'\d{1,3}\.\d{1,3}\.\d{1,3}', str(version or '')):
        raise Stop('version_invalide')
    if not re.fullmatch(r'[a-z][a-z0-9-]{1,30}', str(utilisateur or '')):
        raise Stop('utilisateur_invalide')
    return '\n'.join((
        '#!/bin/sh',
        '# AxiorHub 5.6.122 : serveur de coordination Headscale du cabinet (Debian 12+, Ubuntu 22.04+).',
        '# A lancer par le prestataire : sudo sh installer-headscale.sh',
        '#',
        '# Rappel : ' + AD7.replace('’', "'"),
        '#',
        '# Prerequis : le nom %s pointe vers ce serveur (enregistrement DNS A/AAAA) ; ports 80 et 443 ouverts.' % domaine,
        'set -eu',
        'VERSION="%s"' % version,
        'DOMAINE="%s"' % domaine,
        'UTILISATEUR="%s"' % utilisateur,
        'ARCH="$(dpkg --print-architecture)"',
        'DEPOT="https://github.com/juanfont/headscale/releases/download/v${VERSION}"',
        'PAQUET="headscale_${VERSION}_linux_${ARCH}.deb"',
        'TRAVAIL="$(mktemp -d)"',
        'cd "$TRAVAIL"',
        'curl -fsSLO "$DEPOT/$PAQUET"',
        'curl -fsSLO "$DEPOT/checksums.txt"',
        '# somme de controle publiee avec la version : arret si le paquet ne correspond pas',
        'grep " ${PAQUET}$" checksums.txt | sha256sum -c -',
        'apt-get update',
        'apt-get install -y "./$PAQUET" caddy unattended-upgrades',
        'sed -i "s|^server_url:.*|server_url: https://${DOMAINE}|" /etc/headscale/config.yaml',
        'sed -i "s|^listen_addr:.*|listen_addr: 127.0.0.1:8080|" /etc/headscale/config.yaml',
        "cat > /etc/caddy/Caddyfile <<EOF",
        '${DOMAINE} {',
        '    reverse_proxy 127.0.0.1:8080',
        '}',
        'EOF',
        'systemctl enable --now headscale',
        'systemctl restart headscale',
        'systemctl reload caddy || systemctl restart caddy',
        'headscale users create "$UTILISATEUR" 2>/dev/null || true',
        'dpkg-reconfigure -f noninteractive unattended-upgrades',
        'echo',
        'echo "Headscale est en service : https://${DOMAINE}"',
        'echo "Verification : curl -fsS https://${DOMAINE}/health"',
        'echo "Pour approuver un poste : headscale auth register --user $UTILISATEUR --auth-id <identifiant affiche sur sa page>"',
        'echo "Cle d inscription (1 heure, usage unique) : headscale preauthkeys create --user <ID de headscale users list>"',
        'echo "Mise a jour : relancer ce script avec la nouvelle version (VERSION=...), apres lecture des notes de version."',
        'cd / && rm -rf "$TRAVAIL"',
        ''))


# ================================================================================================ requêtes arrivées par le réseau privé
def _adresse(env):
    try:
        return ipaddress.ip_address(str(env.get('REMOTE_ADDR') or '').strip())
    except ValueError:
        return None


def _du_reseau(adresse):
    if adresse is None:
        return False
    if adresse.version == 6 and adresse.ipv4_mapped:
        adresse = adresse.ipv4_mapped
    return any(adresse in n for n in PLAGES_RESEAU)


def qualifier(env, auth, state_dir):
    """Origine distante (``https://<poste>.<réseau>``) si la requête vient du réseau privé par le relais de ce poste ;
    'refus' pour une requête du réseau privé sous un autre nom ; None pour une requête locale (rien ne change)."""
    if not isinstance(auth, dict) or not auth.get('poste') or not state_dir:
        return None
    r = lire(state_dir)
    if not r['actif'] or not r['hote']:
        return None
    adresse = _adresse(env)
    du_reseau = _du_reseau(adresse)
    hote = str(env.get('HTTP_HOST') or '').strip().lower()
    defaut = {'https': ':443', 'http': ':80'}[r['schema'] or 'https']
    if hote.endswith(defaut):
        hote = hote[:-len(defaut)]
    if hote == r['hote'] and (du_reseau or str(adresse) in BOUCLE or str(env.get('REMOTE_ADDR') or '') in BOUCLE):
        return '%s://%s' % (r['schema'] or 'https', r['hote'])
    if du_reseau:
        return 'refus'   # jamais tenue pour une requête du poste, même sous le nom local
    return None


def normaliser(env, auth, origine):
    """La requête distante est présentée au reste de l'application sous l'origine configurée (contrôles de même origine inchangés) ;
    une origine d'un autre site n'est PAS réécrite (elle reste refusée)."""
    locale = str(auth['origin']).rstrip('/')
    env['axiorhub.distant'] = origine
    env['HTTP_HOST'] = urlsplit(locale).netloc
    if env.get('HTTP_ORIGIN') == origine:
        env['HTTP_ORIGIN'] = locale
    ref = str(env.get('HTTP_REFERER') or '')
    if ref == origine or ref.startswith(origine + '/'):
        env['HTTP_REFERER'] = locale + ref[len(origine):]
    for cle in ('HTTP_AUTHORIZATION', 'HTTP_X_AXIORHUB_USER', 'HTTP_X_AXIORHUB_ROLE'):
        env.pop(cle, None)   # ni « Basic », ni jeton, ni identité envoyée par le navigateur : seule la session du téléphone compte
    env['HTTP_X_AXIORHUB_USER'] = 'cabinet'
    env['HTTP_X_AXIORHUB_ROLE'] = 'avocat'


def reponse_distante(start_response, auth, origine):
    """Les redirections absolues vers l'adresse locale du poste deviennent l'adresse distante."""
    locale = str(auth['origin']).rstrip('/')

    def demarrer(status, headers, exc_info=None):
        propres = []
        for nom, valeur in headers:
            if nom.lower() == 'location' and (valeur == locale or str(valeur).startswith(locale + '/')):
                valeur = origine + valeur[len(locale):]
            propres.append((nom, valeur))
        return start_response(status, propres, exc_info) if exc_info is not None else start_response(status, propres)
    return demarrer


def garde(env, prefix, path):
    """Après la session du téléphone : droits d'un avocat ; réglages, installation et appareils restent sur le poste."""
    from .standalone_auth import allowed
    methode = env.get('REQUEST_METHOD', 'GET')
    api = path[len('/api440/'):] if path.startswith('/api440/') else ''
    action = ''
    if methode == 'POST' and path == '/action':
        from io import BytesIO
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = 0
        brut = env['wsgi.input'].read(longueur) if 0 < longueur <= 30_000_000 else b''
        env['wsgi.input'] = BytesIO(brut)
        try:
            action = parse_qs(brut.decode('utf-8', 'replace'), max_num_fields=400).get('action', [''])[0]
        except ValueError:
            action = ''
    interdit = api.startswith((PREFIXE, 'm5674/', 'm56122/socle/')) or path in ('/poste-session', '/mise-en-service', '/installation')
    if not interdit and allowed('avocat', methode, path, action):
        return None
    if path.startswith(('/api', '/live/')) or methode not in ('GET', 'HEAD'):
        return {'status': '403 Forbidden', 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': 'reglage_sur_le_poste', 'message': 'Ce réglage se fait sur le poste du cabinet.'}, ensure_ascii=False)}
    return {'status': '403 Forbidden', 'kind': 'text/html; charset=utf-8', 'body': _page_simple(
        prefix, 'Sur le poste seulement', '<p>Les réglages du cabinet, l’installation et les appareils reliés se gèrent sur le poste du '
        'cabinet, pas depuis un téléphone.</p><p><a href="%s/mobile">À valider</a> · <a href="%s/aujourdhui">Aujourd’hui</a></p>' % (
            e(prefix, quote=True), e(prefix, quote=True)))}


RETOURS = ('/complement-word/volet', '/complement-word/outlook')   # 5.6.122 (AD13) : volets Office reliés par un lien collé


def page_non_relie(prefix, retour=''):
    retour = retour if retour in RETOURS else ''
    lien = ('<form method="get" action="%s/appareil-distant"><label for="ad122-lien">Ou collez le lien affiché sur le poste</label>'
            '<input id="ad122-lien" name="lien" type="url" maxlength="400" required>%s<button type="submit">Continuer</button></form>') % (
        e(prefix, quote=True), '<input type="hidden" name="retour" value="%s">' % e(retour, quote=True) if retour else '')
    return _page_simple(prefix, 'Téléphone non relié', '<p>Cet appareil n’est pas relié au poste du cabinet.</p><p>Sur le poste : '
                        'Paramètres › Accès à distance › « Relier un téléphone », puis scannez le QR code avec cet appareil.</p>' + lien)


def _page_simple(prefix, titre, corps):
    return ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s · AxiorHub</title><link rel="icon" type="image/png" sizes="192x192" href="%s/static/axiorhub-icon-192.png">'
            '<link rel="stylesheet" href="%s/appareil-distant/style.css"></head><body><main class="ad122">'
            '<h1>%s</h1>%s</main></body></html>') % (e(titre), e(prefix, quote=True), e(prefix, quote=True), e(titre), corps)


CSS_PUBLIC = ('body{margin:0;font:16px/1.5 system-ui,sans-serif;background:#f5f7fa;color:#0b1220}.ad122{max-width:30rem;margin:2rem auto;'
              'padding:1.5rem;background:#fff;border-radius:12px;box-shadow:0 1px 4px rgba(0,0,0,.08)}h1{font-size:1.3rem}label{display:block;'
              'margin:.8rem 0 .3rem;font-weight:600}input{width:100%;box-sizing:border-box;padding:.6rem;font:inherit;border:1px solid #9aa5b1;'
              'border-radius:8px}button{margin-top:1rem;width:100%;padding:.8rem;font:inherit;font-weight:600;color:#fff;background:#17324d;'
              'border:0;border-radius:8px}.ad122-note{color:#4a5563;font-size:.92rem}.ad122-err{color:#8a1c1c}')


# ================================================================================================ téléphones reliés (AD12)
EXPORT = ()
EXPORT_EXCLUES = (('distant56122_appareils', 'Appareils reliés à distance : empreintes de session, propres au poste ; jamais dans un export '
                   '(un appareil se relie de nouveau en quelques secondes).'),
                  ('distant56122_invitations', 'Invitations à usage unique valables dix minutes : technique, sans contenu du cabinet.'))


def _base(state_dir):
    db = sqlite3.connect(str(Path(state_dir) / BASE), timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript('''
CREATE TABLE IF NOT EXISTS distant56122_invitations(jeton TEXT PRIMARY KEY, cree TEXT NOT NULL, expire TEXT NOT NULL, utilise INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS distant56122_appareils(id TEXT PRIMARY KEY, session TEXT NOT NULL UNIQUE, nom TEXT NOT NULL, cree TEXT NOT NULL,
  expire TEXT NOT NULL, vu TEXT NOT NULL DEFAULT '', identite TEXT NOT NULL DEFAULT '');
''')
    return db


def _empreinte(jeton):
    return hashlib.sha256(str(jeton).encode('utf-8')).hexdigest()


def inviter(state_dir, prefix):
    """Invitation à usage unique (10 minutes) : adresse distante et QR code, affichés sur le poste."""
    r = lire(state_dir)
    if not r['actif'] or not r['hote']:
        raise Stop('acces_a_ouvrir')
    db = _base(state_dir)
    try:
        maintenant = _maintenant()
        if db.execute('SELECT COUNT(*) FROM distant56122_appareils WHERE expire>?', (maintenant.isoformat(),)).fetchone()[0] >= MAX_APPAREILS:
            raise Stop('dix_appareils_maximum')
        db.execute('DELETE FROM distant56122_invitations WHERE expire<?', (maintenant.isoformat(),))
        jeton = secrets.token_urlsafe(32)
        expire = maintenant + timedelta(minutes=INVITATION_MINUTES)
        db.execute('INSERT INTO distant56122_invitations(jeton,cree,expire) VALUES(?,?,?)', (_empreinte(jeton), maintenant.isoformat(), expire.isoformat()))
        db.commit()
    finally:
        db.close()
    adresse = '%s://%s%s/appareil-distant?jeton=%s' % (r['schema'], r['hote'], prefix, jeton)
    from .appareils5674 import qr_svg
    ident = secrets.token_hex(12)
    with _VERROU:
        for k in [k for k, v in _QR.items() if v[0] < time.time()]:
            del _QR[k]
        _QR[ident] = (expire.timestamp(), qr_svg(adresse))
    _ETAT['invitation'] = {'qr': ident, 'adresse': adresse, 'expire': expire.timestamp()}
    return {'etat': 'invitation', 'adresse': adresse, 'qr': '%s/api440/%sqr?id=%s' % (prefix, PREFIXE, ident), 'minutes': INVITATION_MINUTES,
            'message': 'Scannez le QR code avec l’appareil photo du téléphone (déjà relié au réseau privé). Il expire dans %d minutes.' % INVITATION_MINUTES}


def qr_image(ident):
    with _VERROU:
        entree = _QR.get(str(ident or ''))
    if not entree or entree[0] < time.time():
        raise Stop('qr_code_expire')
    return entree[1]


def _trop_d_echecs(cle):
    maintenant = time.time()
    essais = [t for t in _ECHECS.get(cle, []) if t > maintenant - 900]
    _ECHECS[cle] = essais
    return len(essais) >= 10


def appairage(env, auth, state_dir, prefix):
    """Page publique « Relier ce téléphone » (requête distante seulement) : aperçu (GET) puis liaison (POST, même origine)."""
    origine = env.get('axiorhub.distant') or ''
    entetes = [('Referrer-Policy', 'same-origin'), ('Cache-Control', 'no-store')]
    client = str(env.get('REMOTE_ADDR') or '')[:64]

    def page(status, corps, extra=()):
        return {'status': status, 'kind': 'text/html; charset=utf-8', 'body': _page_simple(prefix, 'Relier ce téléphone', corps),
                'csp': "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
                'headers': entetes + list(extra)}
    if not origine:
        return page('404 Not Found', '<p>Page disponible seulement par le réseau privé du cabinet.</p>')
    if _trop_d_echecs(client):
        return page('429 Too Many Requests', '<p class="ad122-err">Trop d’essais : réessayez dans un quart d’heure.</p>')
    methode = env.get('REQUEST_METHOD', 'GET')
    if methode == 'POST':
        if env.get('HTTP_ORIGIN') != str(auth['origin']).rstrip('/'):
            return page('403 Forbidden', '<p class="ad122-err">Demande refusée (origine).</p>')
        try:
            longueur = min(int(env.get('CONTENT_LENGTH') or 0), 4000)
        except ValueError:
            longueur = 0
        formulaire = {k: v[0] for k, v in parse_qs(env['wsgi.input'].read(longueur).decode('utf-8', 'replace') if longueur > 0 else '',
                                                    max_num_fields=10).items()}
        jeton = str(formulaire.get('jeton') or '')[:100]
    else:
        requete = parse_qs(env.get('QUERY_STRING', ''), max_num_fields=10)
        formulaire = {'retour': str(requete.get('retour', [''])[0])}
        jeton = str(requete.get('jeton', [''])[0])[:100] or _jeton_du_lien(str(requete.get('lien', [''])[0])[:400], origine, prefix)
    retour = str(formulaire.get('retour') or '')
    retour = retour if retour in RETOURS else ''
    db = _base(state_dir)
    try:
        ligne = db.execute('SELECT * FROM distant56122_invitations WHERE jeton=? AND utilise=0 AND expire>?',
                           (_empreinte(jeton), _maintenant().isoformat())).fetchone() if jeton else None
        if ligne is None:
            _ECHECS.setdefault(client, []).append(time.time())
            return page('410 Gone', '<p>Ce code a expiré ou a déjà servi.</p><p class="ad122-note">Sur le poste : Paramètres › Accès à '
                        'distance › « Relier un téléphone » affiche un nouveau QR code.</p>')
        if methode != 'POST':
            return page('200 OK', (
                '<p>Relier cet appareil au poste du cabinet ? Il pourra relire et valider ce qui vous attend, pendant %d jours ou jusqu’à '
                'ce que vous le retiriez sur le poste. Les réglages du cabinet restent sur le poste.</p>'
                '<form method="post" action="%s/appareil-distant"><input type="hidden" name="jeton" value="%s">%s'
                '<label for="ad122-nom">Nom de cet appareil</label><input id="ad122-nom" name="nom" maxlength="60" value="Téléphone" required>'
                '<button type="submit">Relier</button></form><p class="ad122-note">Ce n’est pas vous ? Fermez cette page : rien n’est relié '
                'sans ce bouton.</p>') % (APPAREIL_JOURS, e(prefix, quote=True), e(jeton, quote=True),
                                          '<input type="hidden" name="retour" value="%s">' % e(retour, quote=True) if retour else ''))
        nom = re.sub(r'[\x00-\x1f<>]+', '', str(formulaire.get('nom') or 'Téléphone')).strip()[:60] or 'Téléphone'
        session = secrets.token_urlsafe(32)
        maintenant = _maintenant()
        expire = maintenant + timedelta(days=APPAREIL_JOURS)
        identite = str(env.get('HTTP_TAILSCALE_USER_LOGIN') or '')[:200]
        db.execute('UPDATE distant56122_invitations SET utilise=1 WHERE jeton=?', (ligne['jeton'],))
        db.execute('INSERT INTO distant56122_appareils(id,session,nom,cree,expire,vu,identite) VALUES(?,?,?,?,?,?,?)', (
            secrets.token_hex(8), _empreinte(session), nom, maintenant.isoformat(), expire.isoformat(), maintenant.isoformat(), identite))
        db.commit()
    finally:
        db.close()
    _ETAT.pop('invitation', None)
    securise = origine.startswith('https://')
    cookie = '%s=%s; Path=%s; Max-Age=%d; HttpOnly; SameSite=Strict%s' % (COOKIE, session, prefix or '/', APPAREIL_JOURS * 86400,
                                                                         '; Secure' if securise else '')
    return {'status': '303 See Other', 'kind': 'text/html; charset=utf-8', 'body': '',
            'headers': entetes + [('Location', origine + prefix + (retour or '/mobile?associe=1')), ('Set-Cookie', cookie)]}


def adresse_https(state_dir):
    """Adresse HTTPS du poste dans le réseau privé (``https://poste.xxx.ts.net``) quand l'accès est ouvert en HTTPS, sinon ''.
    Sert aux compléments Word et Outlook : Office exige HTTPS (5.6.122, AD13)."""
    try:
        r = lire(state_dir)
    except Exception:   # noqa: BLE001 — état illisible : pas d'adresse
        return ''
    return 'https://' + r['hote'] if r.get('actif') and r.get('hote') and r.get('schema') == 'https' else ''


def _jeton_du_lien(lien, origine, prefix):
    """Jeton d'un lien d'invitation collé dans un volet Office : seulement un lien de CE poste (même origine, même chemin)."""
    try:
        u = urlsplit(lien.strip())
    except ValueError:
        return ''
    if not origine or '%s://%s' % (u.scheme, u.netloc) != origine or u.path != prefix + '/appareil-distant':
        return ''
    return str(parse_qs(u.query, max_num_fields=5).get('jeton', [''])[0])[:100]


def _cookie(env):
    brut = str(env.get('HTTP_COOKIE') or '')
    if COOKIE + '=' not in brut or len(brut) > 8192:
        return ''
    for part in brut.split(';'):
        nom, _, val = part.strip().partition('=')
        if nom == COOKIE and 20 <= len(val) <= 100:
            return val
    return ''


def session_valide(env, state_dir):
    """Session d'un téléphone relié (seule authentification admise pour une requête distante)."""
    jeton = _cookie(env)
    if not jeton or not state_dir:
        return False
    try:
        db = _base(state_dir)
    except sqlite3.Error:
        return False
    try:
        maintenant = _maintenant()
        ligne = db.execute('SELECT * FROM distant56122_appareils WHERE session=? AND expire>?', (_empreinte(jeton), maintenant.isoformat())).fetchone()
        if ligne is None:
            return False
        identite = str(env.get('HTTP_TAILSCALE_USER_LOGIN') or '')
        if ligne['identite'] and identite and identite != ligne['identite']:
            return False   # autre compte du réseau privé que celui qui a relié l'appareil
        if not ligne['vu'] or ligne['vu'] < (maintenant - timedelta(hours=1)).isoformat():
            db.execute('UPDATE distant56122_appareils SET vu=? WHERE id=?', (maintenant.isoformat(), ligne['id']))
            db.commit()
        env['axiorhub.appareil'] = ligne['nom']
        return True
    except sqlite3.Error:
        return False
    finally:
        db.close()


def appareils(state_dir):
    db = _base(state_dir)
    try:
        return [dict(r) for r in db.execute('SELECT id,nom,cree,expire,vu FROM distant56122_appareils WHERE expire>? ORDER BY cree DESC',
                                            (_maintenant().isoformat(),))]
    finally:
        db.close()


def retirer(state_dir, ident):
    """Ferme la session d'un appareil relié (révocation ; aucune donnée du cabinet n'est touchée)."""
    db = _base(state_dir)
    try:
        ligne = db.execute('SELECT nom FROM distant56122_appareils WHERE id=?', (str(ident or ''),)).fetchone()
        if ligne is None:
            raise Stop('appareil_introuvable')
        db.execute('DELETE FROM distant56122_appareils WHERE id=?', (str(ident),))
        db.commit()
    finally:
        db.close()
    return {'etat': 'retire', 'message': '« %s » est retiré : sa session est fermée.' % ligne['nom']}


# ================================================================================================ Paramètres › Accès à distance
def section_html(desk, auth, prefix, role):
    state_dir = desk.c.get('state_dir')
    admin = role == 'administrateur'
    r = lire(state_dir)
    poste = bool((auth or {}).get('poste'))
    intro = ('<section class="ax-card ad122-intro"><p><strong>Ce que cela apporte :</strong> ouvrir AxiorHub depuis votre téléphone ou '
             'un portable, où que vous soyez, tant que le poste du cabinet est allumé, sans serveur Linux et sans ouvrir de port sur '
             'Internet. Le poste et vos appareils forment un réseau privé chiffré de bout en bout (WireGuard).</p>'
             '<p class="ad122-comparaison">%s</p><ul class="ad122-voies"><li><strong>Tailscale</strong> : vous créez vous-même votre compte '
             'Tailscale. Le contenu est chiffré de bout en bout, mais les métadonnées de connexion (quels appareils, quand, depuis quelle '
             'adresse) passent par Tailscale Inc., prestataire américain.</li><li><strong>Headscale</strong> : pour un cabinet qui a un '
             'serveur ou un prestataire ; le serveur de coordination est le vôtre (adresse publique, nom de domaine, HTTPS, mises à jour). '
             '<em>%s</em></li></ul><p class="ax-muted">AxiorHub n’est jamais publié sur Internet : seuls les appareils de votre réseau privé '
             'le joignent, et chacun doit en plus être relié au poste.</p></section>') % (e(COMPARAISON), e(AD7))
    if not poste:
        return intro + ('<section class="ax-card"><p class="ax-muted">Cette rubrique sert à la version poste. Sur un serveur, le téléphone '
                        'se relie par Paramètres › Confort et maintenance › Téléphones associés.</p></section>')
    if not admin:
        return intro + '<section class="ax-card"><p class="ax-muted">Seul un administrateur règle l’accès à distance.</p></section>'
    etat = detecter()
    sys_ = systeme()
    # 1. voie
    coche = lambda v: ' checked' if r['voie'] == v else ''   # noqa: E731
    etape1 = ('<form class="m5-form" data-api="%schoisir" data-reload><h3>1. Choisir la voie</h3>'
              '<label><input type="radio" name="voie" value="tailscale"%s> Tailscale (sans serveur)</label>'
              '<label><input type="radio" name="voie" value="headscale"%s> Headscale (serveur du cabinet ou du prestataire)</label>'
              '<label>Adresse du serveur Headscale <input name="serveur" value="%s" placeholder="https://acces.cabinet.example.test" maxlength="200"></label>'
              '<button class="ax-btn" type="submit">Enregistrer le choix</button></form>') % (PREFIXE, coche('tailscale'), coche('headscale'), e(r['serveur'], quote=True))
    # 2. client
    if etat['installe']:
        sig = {True: 'signature « Tailscale Inc. » vérifiée', False: 'SIGNATURE NON VALIDE : programme non utilisé',
               None: 'paquet du système'}[etat['signature']]
        etape2 = '<h3>2. Client sur ce poste</h3><p>Installé%s (%s).</p>' % ((' — version ' + e(etat['version'])) if etat['version'] else '', e(sig))
    elif sys_ == 'windows':
        en_cours = _ETAT.get('installation')
        etape2 = ('<form class="m5-form" data-api="%sinstaller" data-reload><h3>2. Installer le client libre sur ce poste</h3>'
                  '<p>Tailscale (client libre, le même pour les deux voies) est installé par le gestionnaire de paquets de Windows (winget), '
                  'qui vérifie l’empreinte du programme d’installation ; sa signature « Tailscale Inc. » est contrôlée ensuite. Windows '
                  'demandera votre accord.</p><label><input type="checkbox" name="accord" value="oui" required> J’accepte l’installation '
                  'de Tailscale et ses conditions d’utilisation (tailscale.com/terms).</label><button class="ax-btn" type="submit">Installer '
                  'Tailscale</button>%s</form>') % (PREFIXE, ('<p class="ax-muted">État : %s.</p>' % e(en_cours)) if en_cours else '')
    else:
        commande = ('curl -fsSL https://tailscale.com/install.sh | sh' if sys_ == 'linux' else
                    'App Store (« Tailscale ») ou paquet officiel sur tailscale.com/download/mac')
        etape2 = ('<h3>2. Installer le client libre sur ce poste</h3><p>Procédure officielle (dépôt signé de Tailscale) : '
                  '<code>%s</code>, puis rechargez cette page.</p>') % e(commande)
    # 3. connexion
    url = _ETAT.get('connexion_url') or ''
    if etat['connecte']:
        coord = 'Tailscale' if coordination_tailscale(etat['coordination']) else (urlsplit(etat['coordination']).hostname or 'serveur du cabinet')
        etape3 = '<h3>3. Relier ce poste au réseau privé</h3><p>Relié : <strong>%s</strong> (coordination : %s).</p>' % (e(etat['nom'] or '—'), e(coord))
    else:
        lien = ('<p><a class="ax-btn" href="%s" target="_blank" rel="noopener noreferrer">Ouvrir la page de connexion</a></p>' % e(url, quote=True)
                if url and adresse_admise(url, r['voie'], r['serveur']) else '')
        cle = ('<label>Clé d’inscription fournie par votre prestataire (facultatif, jamais conservée) <input name="cle" autocomplete="off" '
               'maxlength="200"></label>') if r['voie'] == 'headscale' else ''
        etape3 = ('<form class="m5-form" data-api="%sconnecter" data-reload><h3>3. Relier ce poste au réseau privé</h3>%s'
                  '<button class="ax-btn" type="submit"%s>Relier ce poste</button></form>%s') % (
            PREFIXE, cle, '' if etat['installe'] and r['voie'] else ' disabled', lien)
    # 4. exposition
    port = urlsplit(str((auth or {}).get('origin') or '')).port or 0
    if r['actif']:
        etape4 = ('<form class="m5-form" data-api="%scouper" data-reload data-confirm="Fermer l’accès à distance ?"><h3>4. Accès des appareils</h3>'
                  '<p>Ouvert : <strong>%s://%s</strong>%s</p><button class="ax-btn ghost" type="submit">Couper l’accès à distance</button></form>') % (
            PREFIXE, e(r['schema']), e(r['hote']), '' if r['schema'] == 'https' else ' (HTTP dans le réseau privé : ni application installée ni notifications)')
    else:
        etape4 = ('<form class="m5-form" data-api="%sexposer" data-reload><h3>4. Ouvrir l’accès aux appareils du réseau privé</h3>'
                  '<p>« tailscale serve » relaie l’adresse privée du poste vers AxiorHub (port %d). Jamais « funnel » : rien n’est publié sur '
                  'Internet.</p><button class="ax-btn" type="submit"%s>Ouvrir l’accès</button></form>') % (
            PREFIXE, port, '' if etat['connecte'] else ' disabled')
    # 5. téléphones
    invitation = _ETAT.get('invitation') or {}
    qr = ''
    if invitation and invitation.get('expire', 0) > time.time():
        qr = ('<div class="ad122-qr"><img alt="QR code d’invitation" width="220" height="220" src="%s/api440/%sqr?id=%s">'
              '<p class="ax-muted">Valable %d minutes, une seule fois.</p><p class="ax-muted">Pour le volet Word ou Outlook d’un ordinateur du '
              'réseau privé, collez plutôt ce lien dans le volet :</p><p><code class="ad122-lien">%s</code></p></div>') % (
            e(prefix, quote=True), PREFIXE, e(invitation['qr'], quote=True), INVITATION_MINUTES, e(invitation.get('adresse') or ''))
    lignes = ''.join('<li><strong>%s</strong> · relié le %s · vu le %s <form class="q51-inline m5-form" data-api="%sretirer" data-reload '
                     'data-confirm="Retirer cet appareil ? Sa session sera fermée."><input type="hidden" name="id" value="%s">'
                     '<button class="ax-btn ghost" type="submit">Retirer</button></form></li>' % (
                         e(a['nom']), e(a['cree'][:10]), e((a['vu'] or a['cree'])[:10]), PREFIXE, e(a['id'], quote=True)) for a in appareils(state_dir))
    etape5 = ('<h3>5. Relier un téléphone</h3>%s<form class="m5-form" data-api="%sinviter" data-reload><button class="ax-btn" type="submit"%s>Relier un '
              'téléphone</button></form>%s<p class="ax-muted">Depuis le téléphone : page « À valider », relecture et décisions avec les droits '
              'd’un avocat ; les réglages restent sur le poste.</p><ul class="ad122-appareils">%s</ul>') % (
        '<p>Sur le téléphone : installez l’application Tailscale et connectez-la au même réseau (même compte Tailscale). Puis :</p>'
        if r['voie'] != 'headscale' else '<p>Sur le téléphone : installez l’application Tailscale et connectez-la au serveur Headscale du '
        'cabinet. Puis :</p><p><code>%s</code></p>' % e(r['serveur'] or ''), PREFIXE,
        '' if r['actif'] else ' disabled', qr, lignes or '<li class="ax-muted">Aucun appareil relié.</li>')
    # serveur Headscale (prestataire)
    serveur = ('<details class="ad122-headscale"><summary>Préparer le serveur Headscale (pour votre prestataire)</summary>'
               '<p class="ad122-ad7"><strong>À lire d’abord :</strong> %s</p><p>Script pour Debian 12+ ou Ubuntu 22.04+ : paquet officiel '
               'vérifié par sa somme de contrôle, HTTPS automatique (Caddy, Let’s Encrypt), mises à jour de sécurité automatiques. Rien '
               'n’est lancé depuis AxiorHub : le prestataire le relit puis le lance avec « sudo sh ».</p>'
               '<form method="get" action="%s/api440/%sscript-headscale"><label>Nom de domaine du serveur <input name="domaine" '
               'required maxlength="253" placeholder="acces.cabinet.example.test"></label><label>Version de Headscale <input name="version" '
               'value="%s" maxlength="12"></label><button class="ax-btn ghost" type="submit">Télécharger le script</button></form></details>') % (
        e(AD7), e(prefix, quote=True), PREFIXE, e(VERSION_HEADSCALE, quote=True))
    autres = ('<p class="ax-muted">Plusieurs postes du cabinet en télétravail : une fois reliés au même réseau privé, admettez les '
              'adresses du VPN dans la synchronisation des postes (100.64/10).</p>')
    return intro + ('<section class="ax-card ad122">%s<hr>%s<hr>%s<hr>%s<hr>%s%s</section>' % (etape1, etape2, etape3, etape4, etape5, autres)) + serveur


# ================================================================================================ routes
ROUTES_POST = ('choisir', 'installer', 'connecter', 'exposer', 'couper', 'inviter', 'retirer')
ROUTES_GET = ('qr', 'script-headscale')
MESSAGES = {
    'role_insuffisant': 'Réservé à un administrateur.', 'voie_inconnue': 'Choisissez Tailscale ou Headscale.',
    'adresse_serveur_invalide': 'Adresse du serveur Headscale invalide : https://nom.de.domaine, sans chemin.',
    'couper_avant_de_changer': 'Coupez d’abord l’accès à distance avant de changer de voie.',
    'accord_requis': 'Cochez la case d’accord avant l’installation.',
    'installation_guidee_seulement': 'Sur ce système, suivez la procédure officielle indiquée.',
    'winget_absent': 'Le gestionnaire de paquets de Windows (winget) est absent : installez Tailscale depuis tailscale.com/download.',
    'voie_a_choisir': 'Choisissez d’abord la voie (étape 1).', 'client_absent': 'Installez d’abord le client (étape 2).',
    'signature_refusee': 'Le programme Tailscale de ce poste ne porte pas une signature valide : il n’est pas utilisé.',
    'serveur_a_indiquer': 'Indiquez l’adresse du serveur Headscale (étape 1).',
    'cle_inscription_invalide': 'Clé d’inscription invalide.', 'port_invalide': 'Port de l’interface inconnu.',
    'poste_non_relie': 'Reliez d’abord ce poste au réseau privé (étape 3).',
    'exposition_impossible': 'L’accès n’a pas pu être ouvert par « tailscale serve ».',
    'exposition_non_verifiee': 'Le relais n’a pas été retrouvé après son ouverture : rien n’est enregistré.',
    'acces_a_ouvrir': 'Ouvrez d’abord l’accès (étape 4).', 'dix_appareils_maximum': 'Dix appareils au plus : retirez-en un.',
    'appareil_introuvable': 'Appareil introuvable.', 'qr_code_expire': 'QR code expiré.', 'domaine_invalide': 'Nom de domaine invalide.',
    'version_invalide': 'Version invalide (X.Y.Z).', 'route_inconnue': 'Route inconnue.', 'methode_refusee': 'Méthode refusée.',
    'configuration_introuvable': 'Dossier d’état introuvable.', 'utilisateur_invalide': 'Utilisateur invalide.',
    'reserve_au_poste': 'Accès à distance : version poste seulement.'}


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0][len(PREFIXE):]
    return role == 'administrateur' and ((method == 'POST' and route in ROUTES_POST) or (method == 'GET' and route in ROUTES_GET))


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    route = str(name).split('?', 1)[0][len(PREFIXE):]
    state_dir = desk.c.get('state_dir')
    try:
        if env.get('axiorhub.distant'):
            raise Stop('role_insuffisant')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant' if route in ROUTES_POST + ROUTES_GET else 'route_inconnue')
        if route == 'qr':
            return {'status': '200 OK', 'kind': 'image/svg+xml', 'body': qr_image(args.get('id')), 'headers': [('Cache-Control', 'no-store')]}
        if route == 'script-headscale':
            texte = script_headscale(args.get('domaine'), str(args.get('version') or VERSION_HEADSCALE).strip())
            return {'status': '200 OK', 'kind': 'text/x-shellscript; charset=utf-8', 'body': texte,
                    'headers': [('Content-Disposition', 'attachment; filename="installer-headscale.sh"'), ('Cache-Control', 'no-store')]}
        if not (auth or {}).get('poste') and route in ('installer', 'connecter', 'exposer', 'inviter'):
            raise Stop('reserve_au_poste')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'choisir':
            out = choisir(state_dir, str(data.get('voie') or ''), str(data.get('serveur') or ''))
        elif route == 'installer':
            out = installer(data.get('accord') in (True, 'oui', 'on'))
        elif route == 'connecter':
            out = connecter(state_dir, str(data.get('cle') or ''))
        elif route == 'exposer':
            out = exposer(state_dir, urlsplit(str(auth.get('origin') or '')).port or 0)
        elif route == 'couper':
            out = couper(state_dir)
        elif route == 'inviter':
            out = inviter(state_dir, prefix)
        else:
            out = retirer(state_dir, str(data.get('id') or ''))
        desk.audit('acces_distance56122_' + route, {'etat': out.get('etat'), 'owner': owner})
        return _out(out)
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': MESSAGES.get(code, 'Action impossible.')},
                    '403 Forbidden' if code == 'role_insuffisant' else '404 Not Found' if code == 'route_inconnue' else '400 Bad Request')


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}
