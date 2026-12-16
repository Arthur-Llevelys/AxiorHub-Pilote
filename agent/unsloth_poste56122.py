"""5.6.122 (lot US) : Unsloth Studio, moteur local par défaut sur le poste (Windows, macOS) ; Ollama reste au choix.

Décisions de l'avocat (2026-12-15) : « Studio partout », installé par le **script officiel** d'Unsloth, **outils coupés** par défaut ; les
cabinets déjà réglés sur Ollama le gardent, avec une proposition de passer à Unsloth (jamais de bascule silencieuse). Contrepartie acceptée :
AxiorHub montre l'empreinte SHA-256 du script avant le clic « Installer » et refuse tout autre script, mais ne peut pas vérifier un à un les
composants que ce script télécharge lui-même.

Même marche que le serveur (``unsloth_serveur56119`` et son lanceur ``configure-moteur-serveur.py``), adaptée au poste, sans droit
d'administration du système :
1. « Préparer l'installation » (administrateur) : script officiel téléchargé (``unsloth.ai`` seulement, taille bornée), gardé dans le dossier
   d'AxiorHub, empreinte calculée ; récapitulatif (script, empreinte, modèle proposé avec sa taille, espace, port, outils coupés) ;
2. « Installer » : la demande porte l'empreinte montrée ; le travail de fond ``unsloth_poste56122`` refuse un script différent, le lance avec
   ``UNSLOTH_STUDIO_HOME`` dans le dossier d'AxiorHub, ``UNSLOTH_NO_TORCH=1`` et ``UNSLOTH_SKIP_AUTOSTART=1`` ; télécharge le modèle GGUF de
   la révision figée (taille et sha256 contrôlés, ``installation_moteur56118``) ; écrit ``installation.json`` (famille « unsloth ») ; le
   pilote du poste (``pilote_moteur56118``) lance ``unsloth studio -H 127.0.0.1 -p <port> --disable-tools`` (bouclage seulement, port libre
   à partir de 8890, jamais les ports des essais ni 8888) et le relance avec AxiorHub ;
3. accès : mot de passe initial remplacé par un mot de passe aléatoire (``reset-password`` sur l'entrée standard, sinon API), rangé au
   coffre ; clé d'accès créée par l'API et rangée au coffre (connexion ``moteur_local``, famille « unsloth ») ; si Unsloth ne le permet pas,
   repli guidé : créer la clé dans Unsloth et la coller ici (``unsloth_serveur56119.coller_cle``) ;
4. modèle chargé par l'API d'Unsloth ; essai fictif ; si la conversation et le JSON passent, rôles Rapide et Complexe sur Unsloth,
   Contrôle sur Ollama (comme sur le serveur).

L'API d'Unsloth Studio autre que ``/v1/models`` et ``/v1/chat/completions`` reste « à vérifier sur une vraie installation » (mêmes
adresses que le lanceur du serveur, ``API_UNSLOTH``) ; chaque étape qui en dépend a son repli guidé et le dit. Rien n'est lancé à
l'affichage d'une page ; aucune écriture pendant une lecture ; les essais remplacent ``OUVRIR`` et ``EXECUTER`` (aucun script réel).
"""
from datetime import datetime, timezone
from html import escape as e
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import urllib.parse
import urllib.request

from .common import HTTP, Stop

JOB = 'unsloth_poste56122'
REGLAGE = 'unsloth56122:poste'
ID_MOT_DE_PASSE = 'unsloth_poste56122'
SCRIPTS = {'windows-x64': ('https://unsloth.ai/install.ps1', 'install.ps1'), 'macos-arm64': ('https://unsloth.ai/install.sh', 'install.sh'),
           'macos-x64': ('https://unsloth.ai/install.sh', 'install.sh'), 'linux-x64': ('https://unsloth.ai/install.sh', 'install.sh')}
HOTES_SCRIPT = ('unsloth.ai',)
HOTES_SORTIE = ('unsloth.ai', 'huggingface.co')
TAILLE_MAX_SCRIPT = 2_000_000
PORT_DEBUT, PORT_FIN = 8890, 8990
PORTS_EXCLUS = frozenset((8795, 8797, 8799, 8888, 8889))     # essais d'AxiorHub ; 8888 souvent pris ; 8889 : index du llama-server
DUREE_SCRIPT = 7200
ESPACE_STUDIO = 6_000_000_000
MESSAGES = {
    'unsloth_poste_preparer_dabord': 'Préparez d’abord l’installation : le script officiel et son empreinte doivent être montrés avant « Installer ».',
    'unsloth_poste_empreinte_differente': 'Le script d’Unsloth a changé depuis le récapitulatif : rien n’est lancé. Préparez de nouveau l’installation.',
    'unsloth_poste_script_trop_gros': 'Le script reçu dépasse la taille attendue : rien n’est gardé ni lancé.',
    'unsloth_poste_hote_refuse': 'Le script doit venir d’unsloth.ai (aucune redirection vers un autre site) : rien n’est gardé ni lancé.',
    'unsloth_poste_installation_echouee': 'Le script officiel d’Unsloth s’est terminé en erreur, ou la commande « unsloth » est introuvable : voir le journal.',
    'unsloth_poste_aucun_port': 'Aucun port libre entre 8890 et 8990 sur ce poste : fermez un programme qui en occupe, puis réessayez.',
    'unsloth_poste_cle_a_coller': 'Unsloth n’a pas créé la clé par son API : ouvrez Unsloth, créez une clé « AxiorHub Pilote » et collez-la ici.',
    'unsloth_poste_seulement_poste': 'Sur le serveur, Unsloth Studio s’installe depuis la section du serveur (lanceur dédié).',
}
OUVRIR = None          # essais : remplace l'ouverture réseau du téléchargement du script
EXECUTER = None        # essais : remplace l'exécution du script officiel et de ``reset-password``


def message(code):
    code = str(code).split(':')[0]
    return MESSAGES.get(code) or code.replace('_', ' ')


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ================================================================================================ chemins et état
def racine(state_dir):
    from .pilote_moteur56118 import racine as r
    return r(state_dir)


def dossier(state_dir):
    return racine(state_dir) / 'unsloth'


def studio(state_dir):
    return dossier(state_dir) / 'studio'


def reglage(desk):
    r = desk.settings(REGLAGE, {}) or {}
    return r if isinstance(r, dict) else {}


def _poser(desk, **champs):
    r = reglage(desk)
    r.update(champs)
    desk.setting(REGLAGE, r)
    return r


def _journal(state_dir, texte):
    try:
        d = racine(state_dir) / 'journal'
        d.mkdir(parents=True, exist_ok=True)
        with open(d / 'installation.log', 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (_now(), str(texte)[:500]))
    except OSError:
        pass


# ================================================================================================ téléchargement du script officiel
class _SansRedirectionAilleurs(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _hote_permis(newurl):
            raise Stop('unsloth_poste_hote_refuse')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _hote_permis(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme == 'https' and (p.hostname or '').lower() in HOTES_SCRIPT and not p.username and not p.password


def telecharger_script(url, cible):
    """Script officiel (https, unsloth.ai seulement, taille bornée) écrit dans ``cible`` ; rend (empreinte, taille)."""
    if not _hote_permis(url):
        raise Stop('unsloth_poste_hote_refuse')
    from .passerelle5689 import presenter
    presenter('GET', url, None, 0)   # point unique des sorties : journal des envois (sans contenu)
    if OUVRIR is not None:
        brut = OUVRIR(url)
    else:
        opener = urllib.request.build_opener(_SansRedirectionAilleurs())
        with opener.open(urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote'}), timeout=60) as r:
            if not _hote_permis(r.geturl()):
                raise Stop('unsloth_poste_hote_refuse')
            brut = r.read(TAILLE_MAX_SCRIPT + 1)
    if len(brut) > TAILLE_MAX_SCRIPT:
        raise Stop('unsloth_poste_script_trop_gros')
    cible.parent.mkdir(parents=True, exist_ok=True)
    tmp = cible.with_name('.%s.%s.tmp' % (cible.name, secrets.token_hex(4)))
    tmp.write_bytes(brut)
    os.replace(tmp, cible)
    return hashlib.sha256(brut).hexdigest(), len(brut)


def _empreinte(chemin):
    try:
        return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()
    except OSError:
        return ''


# ================================================================================================ contrôles
def sortie_permise(desk):
    """(permis, code) : mode local strict → unsloth.ai et Hugging Face doivent être admis au registre ; puis politique de sortie."""
    from .selection_sources5697 import local_strict
    if local_strict(desk):
        try:
            from .passerelle5689 import _admis
            if not set(HOTES_SORTIE) <= _admis(desk.c.get('state_dir'))[0]:
                return False, 'telechargement_local_strict'
        except Exception:   # noqa: BLE001 — registre illisible : refus
            return False, 'telechargement_local_strict'
    try:
        from .data_policy5689 import exiger
        for h in HOTES_SORTIE:
            exiger(desk.c, 'mise_a_jour', h, finalite='installation_moteur_poste', local=False)
    except Stop as ex:
        return False, str(ex).split(':')[0]
    return True, ''


def _admin(role):
    if role != 'administrateur':
        raise Stop('role_insuffisant')


def _poste(desk):
    from .moteur56118 import version_installation
    if version_installation(desk.c) == 'serveur':
        raise Stop('unsloth_poste_seulement_poste')


def port_choisi(occupe=None):
    """Premier port libre de 8890 à 8990, hors ports des essais et 8888 ; ``Stop`` s'il n'y en a aucun."""
    from .pilote_moteur56118 import port_libre
    occupe = occupe or (lambda p: not port_libre(p))
    for p in range(PORT_DEBUT, PORT_FIN + 1):
        if p not in PORTS_EXCLUS and not occupe(p):
            return p
    raise Stop('unsloth_poste_aucun_port')


def modele_propose(desk):
    from . import installation_moteur56118 as I
    props = I.proposes(desk)
    return next((k for k, d in props if d), props[0][0] if props else 'qwen3.5-9b')


def _fichiers_modele(desk, cle):
    """Éléments vérifiés du modèle (taille, sha256, révision figée) : ceux du catalogue du poste, sans l'archive de llama.cpp."""
    from . import installation_moteur56118 as I
    plat = I.plateforme(desk.c) or 'linux-x64'
    return [el for el in I.elements(cle, False, plat, False) if el['id'] not in ('llama', 'embeddings')]


# ================================================================================================ 1. préparer (récapitulatif)
def preparer(desk, owner, role):
    from . import installation_moteur56118 as I
    _admin(role)
    _poste(desk)
    permis, code = sortie_permise(desk)
    if not permis:
        raise Stop(code)
    plat = I.plateforme(desk.c)
    if plat not in SCRIPTS:
        raise Stop('moteur_plateforme_non_prise_en_charge')
    url, nom = SCRIPTS[plat]
    state_dir = desk.c['state_dir']
    empreinte, taille = telecharger_script(url, dossier(state_dir) / 'script' / nom)
    cle = modele_propose(desk)
    modele = sum(el['taille'] for el in _fichiers_modele(desk, cle))
    recap = {'le': _now(), 'plateforme': plat, 'script': url, 'empreinte': empreinte, 'taille_script': taille, 'modele': cle,
             'modele_octets': modele, 'espace_requis': ESPACE_STUDIO + modele, 'espace_libre': I._espace_libre(racine(state_dir)),
             'outils_coupes': True, 'par': str(owner)[:120]}
    _poser(desk, recapitulatif=recap)
    _journal(state_dir, 'Script officiel d’Unsloth téléchargé (%d octets), empreinte SHA-256 %s.' % (taille, empreinte))
    desk.audit('unsloth56122_preparation', {'plateforme': plat, 'empreinte': empreinte, 'par': str(owner)[:80]})
    return {'ok': True, 'recapitulatif': recap,
            'message': 'Script officiel d’Unsloth prêt. Empreinte SHA-256 : %s. Vérifiez le récapitulatif, puis « Installer ».' % empreinte}


# ================================================================================================ 2. installer (travail de fond)
def _en_cours(desk):
    return desk.db.execute("SELECT id FROM jobs WHERE kind=? AND status IN ('pending','running','suspended','cancel_requested') ORDER BY id DESC LIMIT 1",
                           (JOB,)).fetchone()


def demander(desk, owner, role, data):
    _admin(role)
    _poste(desk)
    recap = reglage(desk).get('recapitulatif') or {}
    if not recap.get('empreinte'):
        raise Stop('unsloth_poste_preparer_dabord')
    if str(data.get('empreinte') or '') != recap['empreinte']:
        raise Stop('unsloth_poste_empreinte_differente')
    if recap['espace_libre'] < recap['espace_requis']:
        raise Stop('moteur_espace_insuffisant')
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        if _en_cours(desk):
            raise Stop('moteur_installation_en_cours')
        job = desk.enqueue(JOB, {'empreinte': recap['empreinte'], 'modele': recap['modele'], 'plateforme': recap['plateforme'],
                                 'par': str(owner)[:120]}, transactional=True, origin='user')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.notify_queued(job, {'modele': recap['modele']})
    _poser(desk, travail={'job': job, 'etat': 'en_file', 'etape': 'en_file', 'debut': _now(), 'fin': '', 'erreur': ''})
    desk.audit('unsloth56122_installation_demandee', {'empreinte': recap['empreinte'], 'modele': recap['modele'], 'par': str(owner)[:80]})
    return {'ok': True, 'job': job, 'message': 'Installation d’Unsloth Studio mise en file : vous pouvez continuer à travailler.'}


def _executer(argv, env, entree=None, delai=DUREE_SCRIPT, journal=None):
    """(code, sortie) d'une commande ; sortie bornée ; aucune fenêtre sous Windows."""
    if EXECUTER is not None:
        return EXECUTER(argv, env=env, entree=entree, delai=delai)
    extra = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)} if os.name == 'nt' else {}
    try:
        r = subprocess.run(argv, env=env, input=entree, capture_output=True, text=True, timeout=delai, **extra)
    except (OSError, subprocess.TimeoutExpired) as ex:
        return 1, type(ex).__name__
    return r.returncode, ((r.stdout or '') + (r.stderr or ''))[-20000:]


def _env_installation(state_dir):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('UNSLOTH_', 'LLAMA_')) and not k.startswith(('_PYI', '_MEIPASS'))
           and k not in ('PYTHONHOME', 'PYTHONPATH')}
    env.update(UNSLOTH_STUDIO_HOME=str(studio(state_dir).resolve()), UNSLOTH_NO_TORCH='1', UNSLOTH_SKIP_AUTOSTART='1')
    return env


def argv_script(plat, script):
    if plat.startswith('windows'):
        return ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(script)]
    return ['sh', str(script)]


def commande_unsloth(state_dir):
    """Commande ``unsloth`` installée dans le dossier d'AxiorHub (``bin`` ou ``Scripts``), sinon None (jamais une commande du PATH)."""
    base = studio(state_dir)
    for rel in ('bin/unsloth.exe', 'bin/unsloth.cmd', 'bin/unsloth', 'Scripts/unsloth.exe', 'Scripts/unsloth.cmd', 'venv/Scripts/unsloth.exe',
                'venv/bin/unsloth', '.venv/Scripts/unsloth.exe', '.venv/bin/unsloth'):
        c = base / rel
        if c.is_file() and not c.is_symlink():
            return c
    return None


def _api(port, nom, corps=None, jeton='', delai=30):
    """(statut, données) d'un appel à l'API d'Unsloth (adresses du lanceur du serveur : à vérifier sur une vraie installation)."""
    from .unsloth_serveur56119 import racine as lanceur
    methode, chemin = lanceur().API_UNSLOTH[nom]
    entetes = {'Content-Type': 'application/json'}
    if jeton:
        entetes['Authorization'] = 'Bearer ' + jeton
    base = 'http://127.0.0.1:%d' % int(port)
    try:
        brut = HTTP(base, local_only=True, timeout=delai).request(methode, base + chemin, None if corps is None else json.dumps(corps).encode(), entetes, 2_000_000)
    except Stop as ex:
        code = str(ex).split(':')[0]
        return (int(code[5:]) if code.startswith('http_') and code[5:].isdigit() else 0), None
    try:
        return 200, json.loads(brut or b'{}')
    except ValueError:
        return 200, None


def acces(desk, state_dir, port, commande, par):
    """Mot de passe initial remplacé (rangé au coffre) et clé créée (rangée au coffre) ; rend {'mot_de_passe', 'cle'} (états)."""
    from .ai_gateway import save_secret_version
    from .unsloth_serveur56119 import racine as lanceur
    out = {'mot_de_passe': 'a_changer', 'cle': 'a_coller'}
    bootstrap = studio(state_dir) / 'auth' / '.bootstrap_password'
    ancien = ''
    try:
        if bootstrap.is_file() and not bootstrap.is_symlink() and bootstrap.stat().st_size < 4096:
            ancien = bootstrap.read_text(encoding='utf-8').strip()
    except OSError:
        ancien = ''
    nouveau = secrets.token_urlsafe(24)
    courant = ancien
    if ancien:
        code, _s = _executer([str(commande), 'studio', 'reset-password', '--password-stdin'], _env_installation(state_dir), nouveau + '\n', 120)
        if code != 0:
            statut, d = _api(port, 'connexion', {'username': lanceur().UTILISATEUR_UNSLOTH, 'password': ancien})
            jeton = (d or {}).get('access_token') if statut == 200 and isinstance(d, dict) else ''
            if jeton:
                code = 0 if _api(port, 'mot_de_passe', {'current_password': ancien, 'new_password': nouveau}, jeton)[0] in (200, 204) else 1
        if code == 0:
            courant, out['mot_de_passe'] = nouveau, 'remplace'
        save_secret_version(desk, ID_MOT_DE_PASSE, courant)
    if courant:
        statut, d = _api(port, 'connexion', {'username': lanceur().UTILISATEUR_UNSLOTH, 'password': courant})
        jeton = (d or {}).get('access_token') if statut == 200 and isinstance(d, dict) else ''
        cle = ''
        if jeton:
            statut, d = _api(port, 'cle', {'name': 'AxiorHub Pilote'}, jeton)
            cle = (d or {}).get('key') if statut in (200, 201) and isinstance(d, dict) else ''
        if isinstance(cle, str) and re.fullmatch(r'sk-unsloth-[A-Za-z0-9_-]{8,200}', cle):
            from . import moteur56118 as M
            M.noter_installation(desk, par, 'unsloth', 'http://127.0.0.1:%d' % port, cle, 'Unsloth Studio')
            out['cle'] = 'creee'
    return out


def charger_modele(desk, state_dir, port, cle_modele):
    """Modèle GGUF vérifié chargé par l'API d'Unsloth (repli : le choisir dans Unsloth) ; True si accepté."""
    from . import installation_moteur56118 as I
    from .pilote_moteur56118 import _cle
    try:
        cle_api = _cle(state_dir)
    except Stop:
        return False
    m = I.GGUF[cle_modele]
    fichiers = [racine(state_dir) / 'modeles' / cle_modele / el['nom'] for el in _fichiers_modele(desk, cle_modele)]
    statut, _d = _api(port, 'charger', {'model_path': str(fichiers[0]), 'mmproj_path': None, 'n_ctx': int(m.get('contexte') or 16384),
                                       'n_parallel': 1, 'n_gpu_layers': -1}, cle_api, delai=600)
    return statut in (200, 201, 202)


def job(desk, args):
    """Travail ``unsloth_poste56122`` : script contrôlé, installation, modèle vérifié, lancement, accès, chargement, essai."""
    from . import installation_moteur56118 as I
    from . import moteur56118 as M
    from . import pilote_moteur56118 as P
    from .pause5629 import checkpoint
    state_dir = desk.c['state_dir']
    par = str(args.get('par') or 'administrateur')[:120]
    plat = str(args.get('plateforme') or '')
    cle_modele = str(args.get('modele') or '')
    if plat not in SCRIPTS or cle_modele not in I.GGUF:
        raise Stop('moteur_plateforme_non_prise_en_charge')

    def etape(nom, texte):
        checkpoint(desk)
        _poser(desk, travail=dict(reglage(desk).get('travail') or {}, etat='en_cours', etape=nom))
        _journal(state_dir, texte)
    try:
        permis, code = sortie_permise(desk)
        if not permis:
            raise Stop(code)
        script = dossier(state_dir) / 'script' / SCRIPTS[plat][1]
        empreinte = _empreinte(script)
        if not empreinte or empreinte != args.get('empreinte') or empreinte != (reglage(desk).get('recapitulatif') or {}).get('empreinte'):
            raise Stop('unsloth_poste_empreinte_differente')
        etape('script', 'Installation officielle d’Unsloth Studio (empreinte contrôlée %s, sans PyTorch), dossier propre à AxiorHub.' % empreinte)
        studio(state_dir).mkdir(parents=True, exist_ok=True)
        code, sortie = _executer(argv_script(plat, script), _env_installation(state_dir))
        _journal(state_dir, 'Script terminé (code %d) : %s' % (code, ' | '.join(str(sortie).splitlines()[-5:])[:400]))
        commande = commande_unsloth(state_dir)
        if code != 0 or commande is None:
            raise Stop('unsloth_poste_installation_echouee')
        etape('modele', 'Modèle %s : révision figée, taille et empreinte contrôlées.' % I.GGUF[cle_modele]['nom'])
        rac = racine(state_dir)
        for el in _fichiers_modele(desk, cle_modele):
            I.telecharger(rac, el, lambda: checkpoint(desk))
        port = port_choisi()
        P.arreter(state_dir, voulu='arret')
        etape('demarrage', 'Unsloth Studio lancé sur 127.0.0.1:%d, outils coupés (--disable-tools).' % port)
        m = I.GGUF[cle_modele]
        I._ecrire_installation(rac, {'famille': 'unsloth', 'binaire': str(commande.relative_to(rac)).replace('\\', '/'), 'modele_actif': cle_modele,
                                     'studio': 'unsloth/studio', 'port': port, 'outils_coupes': True, 'empreinte_script': empreinte,
                                     'modeles': {cle_modele: {'alias': m['alias'], 'contexte': m['contexte'], 'quantification': m['quantification'],
                                                              'fichiers': [{'nom': el['nom'], 'sha256': el['sha256'], 'taille': el['taille']}
                                                                           for el in _fichiers_modele(desk, cle_modele)]}},
                                     'le': _now(), 'par': par})
        p = P.pilotage(state_dir)
        P.poser(state_dir, voulu='marche', generation=p['generation'] + 1, defaut='')
        P.demarrer(state_dir, par)
        P.attendre_pret(state_dir, delai=300, verifier=lambda: checkpoint(desk))
        etape('acces', 'Mot de passe initial remplacé et clé d’accès créée (coffre d’AxiorHub).')
        a = acces(desk, state_dir, port, commande, par)
        charge = a['cle'] == 'creee' and charger_modele(desk, state_dir, port, cle_modele)
        essai_erreur = ''
        if a['cle'] == 'creee':
            etape('essai', 'Essai avec une question fictive.')
            try:
                res = M.essai(desk, par)
                fx = (res.get('resultat') or {}).get('fonctions') or {}
                if fx.get('conversation') and fx.get('json'):
                    for role in ('rapide', 'complexe'):
                        M.appliquer_role(desk, par, {'role': role, 'moteur': M.ID, 'modele': m['alias']})
                    M.appliquer_role(desk, par, {'role': 'controle', 'moteur': 'ollama', 'modele': ''})
            except Stop as ex:
                essai_erreur = str(ex).split(':')[0]
        _poser(desk, installe=True, port=port, acces=a, modele_charge=charge, essai_erreur=essai_erreur,
               travail=dict(reglage(desk).get('travail') or {}, etat='termine', etape='termine', fin=_now()))
        desk.audit('unsloth56122_installe', {'port': port, 'modele': cle_modele, 'cle': a['cle'], 'mot_de_passe': a['mot_de_passe'],
                                             'charge': bool(charge), 'essai_erreur': essai_erreur, 'par': par[:80]})
        return {'installe': True, 'port': port, 'cle': a['cle'], 'modele_charge': bool(charge), 'essai_erreur': essai_erreur}
    except Stop as ex:
        code = str(ex).split(':')[0]
        _poser(desk, travail=dict(reglage(desk).get('travail') or {}, etat='echec', etape='echec', erreur=code, fin=_now()))
        _journal(state_dir, 'Installation interrompue : %s' % message(code))
        raise


# ================================================================================================ défaut : Unsloth, Ollama au choix
def moteur_par_defaut(desk):
    """« unsloth » (défaut depuis la 5.6.122) ou « ollama » (choix de l'administrateur, ou cabinet déjà réglé sur Ollama)."""
    r = reglage(desk)
    if r.get('choix') in ('unsloth', 'ollama'):
        return r['choix']
    return 'ollama' if cabinet_sur_ollama(desk) else 'unsloth'


def cabinet_sur_ollama(desk):
    """Cabinet déjà au travail avec Ollama (modèle réglé) et sans moteur local installé : il le garde (décision du 2026-12-15)."""
    from . import moteur56118 as M
    from .pilote_moteur56118 import installation
    if installation(desk.c['state_dir']) or M.fournisseur(desk.c):
        return False
    o = (desk.c.get('ai_providers') or {}).get('ollama') or {}
    return bool(o.get('model') or (desk.c.get('model_routing') or {}).get('fast_model') or (desk.c.get('ollama') or {}).get('model'))


def choisir(desk, owner, role, data):
    """« Garder Ollama » ou « Passer à Unsloth Studio » (administrateur) : choix noté, rien n'est installé ni retiré ici."""
    _admin(role)
    choix = str(data.get('choix') or '')
    if choix not in ('unsloth', 'ollama'):
        raise Stop('choix_invalide')
    _poser(desk, choix=choix, choix_le=_now(), choix_par=str(owner)[:120])
    desk.audit('unsloth56122_choix', {'choix': choix, 'par': str(owner)[:80]})
    return {'ok': True, 'message': 'Moteur local par défaut : %s.' % ('Unsloth Studio' if choix == 'unsloth' else 'Ollama')}


# ================================================================================================ écran (Paramètres › IA)
def _nom_modele(cle):
    from .installation_moteur56118 import GGUF
    m = GGUF.get(cle) or {}
    return ('%s %s' % (m.get('nom', cle), m.get('quantification', ''))).strip()


def _go(n):
    return '%.1f Go' % (int(n or 0) / 1e9)


def section_html(desk, prefix, role):
    """Section « Unsloth Studio (moteur local par défaut) » du poste ; formulaires « m5-form » (``data-api``) ; lecture seule."""
    from .moteur56118 import version_installation
    if version_installation(desk.c) == 'serveur':
        return ''
    admin = role == 'administrateur'
    r = reglage(desk)
    defaut = moteur_par_defaut(desk)
    api = 'm56122/unsloth/'
    morceaux = ['<section class="ax-card us122" id="unsloth56122" aria-labelledby="us122-titre"><h3 id="us122-titre">Unsloth Studio, moteur local par défaut</h3>',
                ('<p><span>Moteur local proposé par défaut sur ce poste :</span> <strong>Unsloth Studio</strong> <span>Ollama reste disponible : vous '
                 'pouvez le choisir à la place.</span></p>') if defaut == 'unsloth' else
                ('<p><span>Moteur local de ce poste :</span> <strong>Ollama</strong> <span>(choix gardé). Unsloth Studio peut être installé ci-dessous.</span></p>')]
    if defaut == 'ollama' and not r.get('choix') and cabinet_sur_ollama(desk):
        morceaux.append('<p class="ax-alert us122-proposition" data-us122-proposition>Votre cabinet travaille déjà avec Ollama : il le garde. '
                        'Vous pouvez passer à Unsloth Studio quand vous le souhaitez ; rien ne change sans votre choix.</p>')
    if r.get('installe'):
        a = r.get('acces') or {}
        morceaux.append('<p data-us122-etat="installe"><span>Unsloth Studio installé, outils coupés.</span> <span>Port :</span> <strong>%d</strong> '
                        '<span>Clé d’accès :</span> <strong>%s</strong> <span>Modèle chargé :</span> <strong>%s</strong>%s</p>' % (
            int(r.get('port') or 0), 'au coffre' if a.get('cle') == 'creee' else 'à coller dans la section du moteur',
            'oui' if r.get('modele_charge') else 'à choisir dans Unsloth', (' <span>Essai :</span> <span>%s</span>' % e(message(r['essai_erreur']))) if r.get('essai_erreur') else ''))
    recap = r.get('recapitulatif') or {}
    if admin:
        morceaux.append('<form class="m5-form m5-inline" data-api="%s" data-reload="1"><button class="ax-btn%s" type="submit">Préparer l’installation</button></form>' % (
                            e(api + 'preparer', quote=True), ' ghost' if recap.get('empreinte') else ''))
        if recap.get('empreinte'):
            morceaux.append(
                '<dl class="us122-recap" data-us122-recap><dt>Script officiel</dt><dd><code>%s</code> · %d <span>octets</span></dd><dt>Empreinte SHA-256</dt>'
                '<dd><code>%s</code></dd><dt>Modèle</dt><dd>%s · %s · <span>révision figée, empreinte contrôlée</span></dd><dt>Espace requis</dt>'
                '<dd>%s · <span>libre :</span> %s</dd><dt>Outils d’Unsloth</dt><dd>coupés (recherche web et exécution de code)</dd></dl>'
                '<p class="ax-muted">AxiorHub refuse tout script différent de celui-ci ; il ne peut pas vérifier un à un les composants que ce script '
                'télécharge lui-même (décision du cabinet).</p>'
                '<form class="m5-form" data-api="%s" data-reload="1"><input type="hidden" name="empreinte" value="%s">'
                '<button class="ax-btn" type="submit">Installer Unsloth Studio</button></form>' % (
                    e(recap['script']), int(recap['taille_script']), e(recap['empreinte']), e(_nom_modele(recap['modele'])), _go(recap['modele_octets']),
                    _go(recap['espace_requis']), _go(recap['espace_libre']), e(api + 'installer', quote=True), e(recap['empreinte'], quote=True)))
        morceaux.append('<form class="m5-form m5-inline us122-choix" data-api="%s" data-reload="1"><label>Moteur local par défaut '
                        '<select name="choix"><option value="unsloth"%s>Unsloth Studio</option><option value="ollama"%s>Ollama</option></select></label>'
                        '<button class="ax-btn ghost" type="submit">Enregistrer</button></form>' % (
                            e(api + 'choisir', quote=True), ' selected' if defaut == 'unsloth' else '', ' selected' if defaut == 'ollama' else ''))
    else:
        morceaux.append('<p class="ax-muted">L’administrateur installe et règle le moteur local.</p>')
    morceaux.append('</section>')
    return ''.join(morceaux)


# ================================================================================================ API
def allowed(role, method, reste):
    return role == 'administrateur' and method == 'POST' and reste in ('preparer', 'installer', 'choisir')


def api(env, desk, auth, prefix, reste, method, acteur):
    """``/api440/m56122/unsloth/<preparer|installer|choisir>`` (administrateur, POST)."""
    from .web440 import check_post, json_out
    owner, role = acteur
    if not allowed(role, method, reste):
        raise Stop('role_insuffisant')
    data = check_post(env, auth)
    if reste == 'preparer':
        return json_out(preparer(desk, owner, role))
    if reste == 'installer':
        return json_out(demander(desk, owner, role, data))
    return json_out(choisir(desk, owner, role, data))
