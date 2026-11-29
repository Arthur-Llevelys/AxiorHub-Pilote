#!/usr/bin/env python3
"""5.6.113 (lot 6) : lanceur ROOT des actions sur l'Open WebUI du cabinet demandées depuis les Paramètres d'AxiorHub.

L'interface d'AxiorHub (compte ``axiorhub-mail``, sans accès à Docker et qui ne doit jamais l'avoir) dépose une demande
(``/var/lib/axiorhub-mail-agent/openwebui/demande.json``) ; ``axiorhub-openwebui-demande.path`` lance ce script en root, copié par
``install-openwebui.py`` hors du dossier du code (``/usr/local/lib/axiorhub-mail-agent/openwebui-root.py``). Il ne fait confiance qu'à une
liste fermée de champs :
- ``action`` ∈ verifier, mettre_a_jour, revenir, redemarrer, appliquer_reglages ;
- ``version`` (``X.Y.Z``) : pour une version du catalogue livré (``openwebui-versions.json``), l'image est TOUJOURS celle du catalogue
  (dépôt officiel, empreinte) ; pour une version plus récente non essayée, seulement avec ``confirmation_non_essayee`` vraie, l'étiquette
  officielle ``ghcr.io/open-webui/open-webui:vX.Y.Z`` est téléchargée et son empreinte est relevée et enregistrée ; jamais une image d'un
  autre dépôt, jamais une empreinte ou une image venue de la demande ; jamais une version plus ancienne que l'actuelle (sauf « revenir ») ;
- ``reglages`` (``appliquer_reglages``) : liste blanche typée, jamais de texte libre, jamais ``WEBUI_SECRET_KEY`` (seulement « régénérer »).
Avant une mise à jour : sauvegarde du volume ; après : réglage d'AxiorHub (``configure-openwebui.py --auto``) et contrôle des routes
employées ; en cas d'échec, le nouveau conteneur est retiré, la SAUVEGARDE DU VOLUME EST RESTAURÉE (la nouvelle version a pu migrer la base)
et l'ancien conteneur repart. « Revenir » restaure la sauvegarde prise avant la dernière mise à jour (les données écrites depuis sont
perdues : l'interface le dit). Verrou partagé avec ``miseajour.py`` : jamais deux opérations root à la fois. État lisible par l'interface :
``etat.json`` (0640, groupe du service), sans secret.

    python3 openwebui-root.py --appliquer-demande        # lancé par systemd
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

BASE = Path('/opt/axiorhub-mail-agent/current')
DOSSIER = Path('/var/lib/axiorhub-mail-agent/openwebui')
VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')   # partagé avec miseajour.py
SERVICE = 'axiorhub-mail'
ACTIONS = ('verifier', 'mettre_a_jour', 'revenir', 'redemarrer', 'appliquer_reglages')
VERSION_RX = re.compile(r'^\d{1,3}\.\d{1,3}\.\d{1,3}$')
EMPREINTE_RX = re.compile(r'^sha256:[0-9a-f]{64}$')
LOCALES = ('fr-FR', 'en-US', 'en-GB', 'de-DE', 'es-ES', 'it-IT')
FUSEAU_RX = re.compile(r'^(UTC|[A-Z][A-Za-z]+(?:/[A-Z][A-Za-z_]+){1,2})$')
URL_RX = re.compile(r'^https://[a-z0-9]+(?:[.-][a-z0-9]+)*\.[a-z]{2,}(?::\d{2,5})?$')
# réglage : (type, contraintes) — liste fermée, jamais de texte libre
REGLAGES_ENV = {'WEBUI_URL': ('url', None), 'DEFAULT_LOCALE': ('choix', LOCALES), 'ENABLE_ADMIN_CHAT_ACCESS': ('bool', None),
                'ENABLE_ADMIN_EXPORT': ('bool', None), 'OFFLINE_MODE': ('bool', None), 'TZ': ('fuseau', None),
                'MEMOIRE_MO': ('entier', (1024, 65536)), 'REGENERER_SECRET': ('bool', None)}
MAX_DEMANDE = 8192


class Refus(Exception):
    pass


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def version_tuple(v):
    return tuple(int(x) for x in str(v).split('.')) if VERSION_RX.fullmatch(str(v or '')) else (0, 0, 0)


# ------------------------------------------------------------------------------------------------ dossiers sans suivre de lien (root)
def ouvrir_dossier(chemin, creer=False, uid=None, gid=None, mode=None):
    """5.6.113 (relecture de sécurité) : dossier ouvert SANS suivre de lien (``O_DIRECTORY|O_NOFOLLOW``), créé au besoin par ``mkdir`` (qui ne
    suit pas un lien final), propriétaire et droits réglés SUR LE DESCRIPTEUR (``fchown``, ``fchmod``) : un lien ou un remplacement préparé par
    un autre compte n'est jamais suivi. Rend le descripteur (``None`` sur une plateforme sans ouverture de dossier : essais sous Windows),
    ou lève ``PermissionError('dossier_refuse')`` si le chemin n'est pas un vrai dossier."""
    chemin = str(chemin)
    if creer:
        try:
            os.mkdir(chemin, 0o700)
        except FileExistsError:
            pass
    st = os.lstat(chemin)
    if not stat.S_ISDIR(st.st_mode):
        raise PermissionError('dossier_refuse')
    if os.name == 'nt' or not hasattr(os, 'O_DIRECTORY'):
        if mode is not None:
            os.chmod(chemin, mode)
        return None
    fd = os.open(chemin, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        st2 = os.fstat(fd)
        if not stat.S_ISDIR(st2.st_mode) or (st2.st_dev, st2.st_ino) != (st.st_dev, st.st_ino):
            raise PermissionError('dossier_refuse')
        if uid is not None or gid is not None:
            os.fchown(fd, -1 if uid is None else uid, -1 if gid is None else gid)
        if mode is not None:
            os.fchmod(fd, mode)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _dans(dossier, dfd, nom):
    """Nom relatif au descripteur du dossier (``dir_fd``), ou chemin complet sans descripteur (essais sous Windows)."""
    return nom if dfd is not None else os.path.join(str(dossier), nom)


# ------------------------------------------------------------------------------------------------ validation (sans effet)
def valider_reglages(brut):
    if not isinstance(brut, dict) or not brut:
        raise Refus('reglages_absents')
    out = {}
    for cle, valeur in brut.items():
        if cle not in REGLAGES_ENV:
            raise Refus('reglage_inconnu')
        genre, contrainte = REGLAGES_ENV[cle]
        ok = ((genre == 'bool' and type(valeur) is bool) or (genre == 'url' and isinstance(valeur, str) and bool(URL_RX.fullmatch(valeur)))
              or (genre == 'choix' and valeur in contrainte) or (genre == 'fuseau' and isinstance(valeur, str) and bool(FUSEAU_RX.fullmatch(valeur)))
              or (genre == 'entier' and type(valeur) is int and contrainte[0] <= valeur <= contrainte[1]))
        if not ok:
            raise Refus('valeur_invalide')
        out[cle] = valeur
    return out


def catalogue(base=None):
    """{version: empreinte} du catalogue livré, contrôlé (dépôt officiel, empreintes de forme valide)."""
    p = Path(base or BASE) / 'openwebui-versions.json'
    data = json.loads(p.read_text(encoding='utf-8'))
    return {str(v['version']): str(v['empreinte']) for v in data.get('versions') or []
            if isinstance(v, dict) and VERSION_RX.fullmatch(str(v.get('version') or '')) and EMPREINTE_RX.fullmatch(str(v.get('empreinte') or ''))}


def lire_demande(dossier, uid_service=None):
    """Demande déposée par l'interface : lue dans le dossier ouvert sans suivre de lien, fichier ordinaire (vérifié sur le descripteur ouvert
    avec ``O_NOFOLLOW|O_NONBLOCK`` : ni lien, ni tube nommé substitué), petite, du compte du service ; retirée aussitôt lue. Un DOSSIER à la
    place de la demande est renommé à l'écart (sinon l'unité ``.path`` reboucle et la demande paraît « en cours » à jamais)."""
    try:
        dfd = ouvrir_dossier(dossier)
    except FileNotFoundError:
        return None
    except OSError:
        raise Refus('dossier_refuse') from None
    nom = _dans(dossier, dfd, 'demande.json')
    try:
        try:
            st = os.stat(nom, dir_fd=dfd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if stat.S_ISDIR(st.st_mode):
            os.rename(nom, _dans(dossier, dfd, '.demande-refusee-%d' % int(time.time() * 1000)), src_dir_fd=dfd, dst_dir_fd=dfd)
            raise Refus('demande_refusee')
        data = None
        try:
            if not stat.S_ISREG(st.st_mode):
                raise Refus('demande_refusee')
            fd = os.open(nom, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0), dir_fd=dfd)
            with os.fdopen(fd, 'rb') as f:
                st2 = os.fstat(f.fileno())
                if (not stat.S_ISREG(st2.st_mode) or st2.st_size > MAX_DEMANDE or (uid_service is not None and st2.st_uid != uid_service)):
                    raise Refus('demande_refusee')
                data = json.loads(f.read(MAX_DEMANDE).decode('utf-8'))
            if not isinstance(data, dict):
                raise Refus('demande_refusee')
        except (OSError, ValueError):
            raise Refus('demande_refusee') from None
        finally:
            try:
                os.unlink(nom, dir_fd=dfd)
            except OSError:
                pass
    finally:
        if dfd is not None:
            os.close(dfd)
    action = data.get('action')
    if action not in ACTIONS:
        raise Refus('action_inconnue')
    propre = {'action': action, 'id': re.sub(r'[^A-Za-z0-9_.:-]', '', str(data.get('id') or ''))[:80],
              'par': re.sub(r'[^\w@.\-]', '', str(data.get('par') or ''))[:80]}
    if action == 'mettre_a_jour':
        if not VERSION_RX.fullmatch(str(data.get('version') or '')):
            raise Refus('version_invalide')
        propre['version'] = str(data['version'])
        propre['confirmation_non_essayee'] = data.get('confirmation_non_essayee') is True
    if action == 'appliquer_reglages':
        propre['reglages'] = valider_reglages(data.get('reglages'))
    return propre   # tout autre champ (empreinte, image, dépôt, commande…) est ignoré


# ------------------------------------------------------------------------------------------------ état
def _ids_service():
    try:
        import pwd
        p = pwd.getpwnam(SERVICE)
        return p.pw_uid, p.pw_gid
    except (ImportError, KeyError):
        return None, None


def ecrire_etat(dossier, etat, gid=None):
    """``etat.json`` : 0640, groupe du service ; aucun secret. Écrit dans le dossier ouvert sans suivre de lien : fichier temporaire créé de
    façon exclusive (un lien préparé à sa place est d'abord retiré, jamais suivi), droits réglés sur le descripteur, puis renommage."""
    dfd = ouvrir_dossier(dossier)
    try:
        tmp, cible = _dans(dossier, dfd, '.etat.tmp'), _dans(dossier, dfd, 'etat.json')
        try:
            os.unlink(tmp, dir_fd=dfd)
        except FileNotFoundError:
            pass
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640, dir_fd=dfd)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            if hasattr(os, 'fchmod'):
                os.fchmod(f.fileno(), 0o640)
                if gid is not None:
                    try:
                        os.fchown(f.fileno(), 0, gid)
                    except OSError:
                        pass
            f.write(json.dumps(etat, ensure_ascii=False))
        os.replace(tmp, cible, src_dir_fd=dfd, dst_dir_fd=dfd)
    finally:
        if dfd is not None:
            os.close(dfd)


def etat_public(prive, derniere):
    """Ce que l'interface peut lire : versions, réglages de la liste blanche (jamais le secret), dernière action."""
    pub = {'version': prive.get('version', ''), 'image': prive.get('image', ''), 'maj': maintenant(), 'derniere_action': derniere,
           'precedente': (prive.get('precedent') or {}).get('version', ''), 'reglages': prive.get('reglages') or {},
           'memoire_mo': prive.get('memoire_mo')}
    return pub


@contextmanager
def verrou(chemin=None):
    """Verrou exclusif non bloquant partagé avec ``miseajour.py`` ; occupé : ``Refus('autre_operation_en_cours')``."""
    chemin = Path(chemin or VERROU)
    if not chemin.parent.is_dir():   # pas de /run/lock (essais hors Linux) : pas de verrou
        yield
        return
    f = open(chemin, 'a')
    try:
        import fcntl
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refus('autre_operation_en_cours') from None
        yield
    finally:
        f.close()


# ------------------------------------------------------------------------------------------------ opérations (install-openwebui.py)
def restaurer(ins, sauvegarde, image_outil):
    """Volume remis dans l'état de la sauvegarde (``install-openwebui.restaurer`` : contenu effacé, archive extraite)."""
    try:
        ins.restaurer(sauvegarde, image_outil)
    except RuntimeError:
        raise Refus('sauvegarde_invalide') from None


def _retour(ins, ancien, sauvegarde, image_ancienne, etape):
    """Échec après bascule : nouveau conteneur retiré, volume restauré, ancien conteneur remis sous son nom et redémarré."""
    etape('Retour à la version précédente' + (' : restauration des données sauvegardées' if sauvegarde else ''))
    nouveau = ins.conteneur()
    if nouveau and nouveau['id'] != ancien['id']:
        ins.lancer(['docker', 'rm', '-f', nouveau['id']], delai=120, verifier=False)
    restauree = False
    try:
        if sauvegarde:   # changement de réglages seulement (même version) : les données n'ont pas été migrées
            restaurer(ins, sauvegarde, image_ancienne)
        restauree = True
    except (Refus, RuntimeError, OSError, subprocess.TimeoutExpired):
        restauree = False
    finally:   # 5.6.113 (seconde relecture, F) : même si la restauration échoue, l'ancien conteneur reprend son nom et redémarre
        ins.lancer(['docker', 'rename', ancien['id'], ins.NOM], delai=60, verifier=False)
        ins.lancer(['docker', 'start', ancien['id']], delai=120, verifier=False)
    if not restauree:
        raise Refus('restauration_echouee')


def _basculer(ins, image, port, memoire_mo, controler, etape, image_ancienne=None, sauvegarde=None):
    """Sauvegarde (sauf ``sauvegarde`` fournie), arrêt et renommage de l'ancien conteneur, nouveau conteneur, contrôle ; retour sinon."""
    ancien = ins.conteneur()
    if not ancien or not ancien['nous']:
        raise Refus('openwebui_non_installe')
    if sauvegarde is None:
        etape('Sauvegarde des données d’Open WebUI')
        sauvegarde = ins.sauvegarder(ancien, sortie=etape)
    ins.lancer(['docker', 'stop', ancien['id']], delai=120)
    ins.lancer(['docker', 'rename', ancien['id'], ins.NOM + '-precedent'], delai=60)
    try:
        ins.lancer(ins.arguments_run(port or ancien['port'], image=image, memoire_mo=memoire_mo), delai=300)
        etape('Contrôle de santé et des fonctions employées par AxiorHub')
        ok = ins.sain(port or ancien['port']) and controler(port or ancien['port'])
    except Exception:   # noqa: BLE001 — lancement impossible : même retour
        ok = False
    if not ok:
        _retour(ins, ancien, sauvegarde, image_ancienne or ancien['image_id'] or ancien['image'], etape)
        raise Refus('controle_echoue_retour_effectue')
    ins.lancer(['docker', 'rm', ancien['id']], delai=120, verifier=False)
    return sauvegarde, ancien


def _image_officielle(ins, version, confirmation, cat):
    """Image à installer : celle du catalogue ; sinon (non essayée, confirmée) l'étiquette officielle, dont l'empreinte est relevée."""
    if version in cat:
        return ins.DEPOT + '@' + cat[version], True
    if not confirmation:
        raise Refus('confirmation_requise')
    etiquette = ins.DEPOT + ':v' + version
    ins.lancer(['docker', 'pull', etiquette], delai=7200)
    r = ins.lancer(['docker', 'image', 'inspect', '--format', '{{json .RepoDigests}}', etiquette], delai=30)
    try:
        digests = json.loads(r.stdout or '[]')
    except ValueError:
        digests = []
    for d in digests if isinstance(digests, list) else []:
        depot, _, empreinte = str(d).partition('@')
        if depot == ins.DEPOT and EMPREINTE_RX.fullmatch(empreinte):
            return ins.DEPOT + '@' + empreinte, False
    raise Refus('image_hors_depot_officiel')


def lire_secret_sans_lien(chemin, racine):
    """Secret du coffre du service lu par root SANS suivre de lien : chaque dossier depuis ``racine`` ouvert avec ``O_NOFOLLOW``, fichier ouvert
    avec ``O_NOFOLLOW|O_NONBLOCK`` puis vérifié sur le descripteur (fichier ordinaire, petit) ; clé du coffre (``.master.key``) lue de même.
    Rend ``''`` si quoi que ce soit ne va pas (relecture de sécurité 5.6.113)."""
    racine, chemin = Path(racine), Path(chemin)
    try:
        parties = chemin.relative_to(racine).parts
    except ValueError:
        return ''
    if os.name == 'nt' or not hasattr(os, 'O_DIRECTORY'):
        return ''   # lecture réservée à root sous Linux
    fds = []
    try:
        fd = os.open(str(racine), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        fds.append(fd)
        for p in parties[:-1]:
            fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            fds.append(fd)

        def lire(nom, limite):
            f = os.open(nom, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fds[-1])
            try:
                st = os.fstat(f)
                if not stat.S_ISREG(st.st_mode) or st.st_size > limite or st.st_mode & 0o077 and nom == '.master.key':
                    raise PermissionError('secret_refuse')
                return os.read(f, limite)
            finally:
                os.close(f)
        valeur = lire(parties[-1], 16384).decode('utf-8').strip()
        if valeur.startswith('AXIORHUB-VAULT-V1:'):
            from cryptography.fernet import Fernet
            valeur = Fernet(lire('.master.key', 4096).strip()).decrypt(valeur[len('AXIORHUB-VAULT-V1:'):].encode()).decode()
        return valeur if re.fullmatch(r'[A-Za-z0-9._\-]{8,512}', valeur) else ''
    except Exception:   # noqa: BLE001 — lien, droits, coffre illisible : pas de clé (la santé seule est contrôlée)
        return ''
    finally:
        for f in reversed(fds):
            os.close(f)


def _http_local(port, chemin, cle):
    """Appel HTTP à l'instance de ce serveur (127.0.0.1), sans le code d'AxiorHub (root n'importe pas ``agent``)."""
    import http.client
    conn = http.client.HTTPConnection('127.0.0.1', int(port), timeout=30)
    try:
        conn.request('GET', chemin, headers={'Authorization': 'Bearer ' + cle, 'Accept': 'application/json'})
        r = conn.getresponse()
        brut = r.read(2_000_000)
        try:
            return r.status, json.loads(brut.decode('utf-8')) if brut else None
        except ValueError:
            return r.status, None
    finally:
        conn.close()


def controle_par_defaut(ins, port, etat_service=Path('/var/lib/axiorhub-mail-agent')):
    """Réglage d'AxiorHub (``configure-openwebui.py --auto``, code vérifié par ``droits_du_code``) puis routes employées, avec la clé
    d'administrateur gardée par AxiorHub (lue sans suivre de lien)."""
    r = ins.lancer(['/usr/bin/python3', '-I', '-B', str(BASE / 'configure-openwebui.py'), '--auto', '--url', 'http://127.0.0.1:%d' % port],
                   delai=600, verifier=False)
    if r.returncode != 0:
        return False
    cle = lire_secret_sans_lien(Path(etat_service) / 'secrets' / 'openwebui56112' / 'administrateur.secret', etat_service)
    if not cle:
        return True   # pas encore relié à AxiorHub : la santé suffit
    statut, conf = _http_local(port, '/openai/config', cle)
    if statut != 200 or not isinstance(conf, dict) or 'OPENAI_API_BASE_URLS' not in conf:
        return False
    statut, _ = _http_local(port, '/api/v1/chats/?page=1', cle)
    return statut == 200


def _contenu_env(ins, actuel, reglages):
    """Nouveau fichier d'environnement : secret et politique d'affichage gardés, réglages de la liste blanche posés ; rien d'autre."""
    lignes, vus = [], set()
    secret = ins.secret_existant()
    if reglages.get('REGENERER_SECRET'):
        import secrets as _s
        secret = _s.token_urlsafe(48)
    for ligne in actuel.splitlines():
        cle = ligne.split('=', 1)[0]
        if cle == 'WEBUI_SECRET_KEY':
            lignes.append('WEBUI_SECRET_KEY=' + secret)
            vus.add(cle)
        elif cle in REGLAGES_ENV and cle in reglages:
            continue
        elif ligne.strip():
            lignes.append(ligne)
    if 'WEBUI_SECRET_KEY' not in vus:
        lignes.insert(0, 'WEBUI_SECRET_KEY=' + secret)
    for cle, valeur in reglages.items():
        if cle in ('MEMOIRE_MO', 'REGENERER_SECRET'):
            continue
        lignes.append('%s=%s' % (cle, ('true' if valeur else 'false') if type(valeur) is bool else valeur))
    return '\n'.join(lignes) + '\n'


def traiter(demande, ins, prive, controler=None, cat=None, etape=print):
    """Exécute une demande déjà validée ; rend le nouvel état privé (root). ``Refus`` : rien n'a changé, ou le retour arrière a été fait."""
    controler = controler or (lambda port: controle_par_defaut(ins, port))
    prive = dict(prive)
    action = demande['action']
    if action == 'verifier':
        c = ins.conteneur()
        etape('Conteneur %s, santé %s' % ('présent' if c else 'absent', 'bonne' if (c and ins.sain(c['port'], delai=30)) else 'à vérifier'))
        return prive
    if action == 'redemarrer':
        c = ins.conteneur()
        if not c or not c['nous']:
            raise Refus('openwebui_non_installe')
        ins.lancer(['docker', 'restart', c['id']], delai=300)
        if not ins.sain(c['port']):
            raise Refus('openwebui_ne_repond_pas')
        return prive
    if action == 'mettre_a_jour':
        cat = catalogue() if cat is None else cat
        version = demande['version']
        actuelle = str(prive.get('version') or '')
        if version_tuple(version) <= version_tuple(actuelle):
            raise Refus('version_plus_ancienne_ou_identique')
        image, essayee = _image_officielle(ins, version, demande.get('confirmation_non_essayee'), cat)
        if not ins.image_presente(image):
            etape('Téléchargement de l’image Open WebUI %s' % version)
            ins.lancer(['docker', 'pull', image], delai=7200)
        avant = {'version': actuelle, 'image': prive.get('image') or ''}
        sauvegarde, _ancien = _basculer(ins, image, prive.get('port'), prive.get('memoire_mo'), controler, etape)
        prive.update(version=version, image=image, essayee=essayee, precedent=dict(avant, sauvegarde=str(sauvegarde)), installe=maintenant())
        return prive
    if action == 'revenir':
        prec = prive.get('precedent') or {}
        if not prec.get('image') or not prec.get('sauvegarde') or not Path(prec['sauvegarde']).is_file():
            raise Refus('aucune_version_precedente')
        if not ins.image_presente(prec['image']):
            raise Refus('image_precedente_absente')
        ancien = ins.conteneur()
        if not ancien or not ancien['nous']:
            raise Refus('openwebui_non_installe')
        etape('Sauvegarde des données actuelles, puis restauration de celles d’avant la mise à jour')
        actuelle = ins.sauvegarder(ancien, sortie=etape)
        ins.lancer(['docker', 'stop', ancien['id']], delai=120)
        ins.lancer(['docker', 'rename', ancien['id'], ins.NOM + '-precedent'], delai=60)
        try:
            restaurer(ins, prec['sauvegarde'], prec['image'])
            ins.lancer(ins.arguments_run(prive.get('port') or ancien['port'], image=prec['image'], memoire_mo=prive.get('memoire_mo')), delai=300)
            ok = ins.sain(prive.get('port') or ancien['port']) and controler(prive.get('port') or ancien['port'])
        except Exception:   # noqa: BLE001
            ok = False
        if not ok:
            _retour(ins, ancien, actuelle, ancien['image_id'] or ancien['image'], etape)
            raise Refus('controle_echoue_retour_effectue')
        ins.lancer(['docker', 'rm', ancien['id']], delai=120, verifier=False)
        prive.update(version=prec.get('version', ''), image=prec['image'], precedent={}, installe=maintenant())
        return prive
    if action == 'appliquer_reglages':
        reglages = demande['reglages']
        avant = ins.ENV.read_text(encoding='utf-8') if ins.ENV.is_file() else ''
        ins.ecrire_prive(ins.ENV, _contenu_env(ins, avant, reglages))
        memoire = reglages.get('MEMOIRE_MO', prive.get('memoire_mo'))
        try:
            c = ins.conteneur()
            _basculer(ins, prive.get('image') or (c or {}).get('image') or ins.IMAGE, prive.get('port'), memoire, lambda port: True, etape,
                      sauvegarde='')
        except Refus:
            ins.ecrire_prive(ins.ENV, avant)   # retour à l'ancien fichier
            raise
        publics = dict(prive.get('reglages') or {})
        publics.update({k: v for k, v in reglages.items() if k not in ('REGENERER_SECRET', 'MEMOIRE_MO')})
        prive.update(reglages=publics, memoire_mo=memoire)
        return prive
    raise Refus('action_inconnue')


def droits_du_code(base=None, lstat=os.lstat, exiger_root=None, limite=20):
    """Tout ce que root exécute ou importe (``install-openwebui.py``, ``configure-openwebui.py`` et le code qu'il charge, le catalogue) : la
    version installée entière et chacun de ses dossiers parents doivent appartenir à root et n'être modifiables ni par le groupe ni par les
    autres (lien ``current`` compris). Rend la liste des problèmes (vide : bon)."""
    exiger_root = hasattr(os, 'geteuid') if exiger_root is None else exiger_root
    if not exiger_root:
        return []
    base = Path(base or BASE)
    problemes = []

    def voir(p):
        try:
            st = lstat(str(p))
        except OSError:
            problemes.append('%s : illisible' % p)
            return
        if st.st_uid != 0 or (st.st_mode & 0o022 and not stat.S_ISLNK(st.st_mode)):
            problemes.append('%s : propriétaire %d, droits %o' % (p, st.st_uid, st.st_mode & 0o7777))
    voir(base)
    reel = Path(os.path.realpath(str(base)))
    for parent in [reel] + list(reel.parents):
        voir(parent)
    for dossier, dossiers, fichiers in os.walk(str(reel)):
        for n in dossiers + fichiers:
            voir(Path(dossier) / n)
            if len(problemes) >= limite:
                return problemes
    return problemes


def charger_install(base=None):
    """``install-openwebui.py`` de la version installée, seulement si tout le code exécuté par root est à root (``droits_du_code``)."""
    p = Path(base or BASE) / 'install-openwebui.py'
    if droits_du_code(base):
        raise Refus('code_modifiable_par_un_autre_compte')
    st = os.lstat(p)
    if stat.S_ISLNK(st.st_mode):
        raise Refus('code_modifiable_par_un_autre_compte')
    import importlib.util
    spec = importlib.util.spec_from_file_location('install_openwebui_root', str(p))
    ins = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ins)
    return ins


def appliquer_demande(dossier=None, ins=None, controler=None, cat=None, uid_service=None, gid_service=None, verrou_chemin=None):
    """Lancé par ``axiorhub-openwebui-demande.service``. Rend le rapport de la dernière action (écrit aussi dans ``etat.json``)."""
    dossier = Path(dossier or DOSSIER)
    if uid_service is None and gid_service is None and hasattr(os, 'geteuid'):
        uid_service, gid_service = _ids_service()
    rapport = {'action': '', 'etat': 'refusee', 'debut': maintenant(), 'etapes': []}
    prive = {}
    try:
        demande = lire_demande(dossier, uid_service)
        if demande is None:
            return {'etat': 'aucune_demande'}
        rapport.update(action=demande['action'], demande=demande['id'], par=demande['par'])
        ins = ins or charger_install()
        prive = json.loads(ins.ETAT.read_text(encoding='utf-8')) if ins.ETAT.is_file() else {}

        def etape(texte):
            rapport['etapes'].append('%s %s' % (maintenant()[11:19], str(texte)[:300]))
            ecrire_etat(dossier, etat_public(prive, dict(rapport, etat='en_cours')), gid_service)
        with verrou(verrou_chemin):
            neuf = traiter(demande, ins, prive, controler, cat, etape)
        if neuf != prive:
            ins.ETAT.write_text(json.dumps(neuf, ensure_ascii=False) + '\n', encoding='utf-8')
            try:
                os.chmod(ins.ETAT, 0o600)
            except OSError:
                pass
            prive = neuf
        rapport.update(etat='reussie', fin=maintenant())
    except Refus as ex:
        rapport.update(etat='echec' if str(ex) in ('controle_echoue_retour_effectue', 'restauration_echouee') else 'refusee', motif=str(ex),
                       fin=maintenant())
    except Exception as ex:   # noqa: BLE001 — tout échec est rapporté sans détail technique sensible
        rapport.update(etat='echec', motif=type(ex).__name__, fin=maintenant())
    try:
        ecrire_etat(dossier, etat_public(prive, rapport), gid_service)
    except OSError:   # dossier remplacé par un lien ou autre chose : rien n'est écrit
        rapport['etat_non_ecrit'] = True
    return rapport


def main(argv=None):
    p = argparse.ArgumentParser(description='Actions root sur l’Open WebUI du cabinet, demandées depuis AxiorHub (liste fermée).')
    p.add_argument('--appliquer-demande', action='store_true')
    a = p.parse_args(argv)
    os.umask(0o027)
    if not a.appliquer_demande:
        p.print_help()
        return 2
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        sys.exit('Lancé par systemd en root (axiorhub-openwebui-demande.service).')
    r = appliquer_demande()
    return 0 if r.get('etat') in ('reussie', 'aucune_demande') else 1


if __name__ == '__main__':
    sys.exit(main())
