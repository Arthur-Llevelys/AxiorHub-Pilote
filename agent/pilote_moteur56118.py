"""5.6.118 (lot E, point E2, volet 2) : pilotage du processus ``llama-server`` installé par AxiorHub sur le poste (décision 11).

- **Rien ne se lance sans installation par l'administrateur** : sans ``installation.json`` (écrit par ``installation_moteur56118`` après le
  contrôle des empreintes), aucune commande n'existe. L'état voulu (``pilote.json`` : « marche » ou « arrêt ») est posé par l'installation et
  par les boutons « Démarrer le moteur », « Arrêter le moteur » et « Redémarrer le moteur » de l'administrateur ; il vaut aussi pour les démarrages suivants d'AxiorHub.
- **Démarrage avec AxiorHub, arrêt à la fermeture** : le superviseur du poste (``poste.py``) appelle ``surveiller`` à chaque tour (relance
  bornée : 5 en 10 minutes, puis défaut visible) et ``arreter_service`` à la fermeture (processus arrêté, état voulu gardé).
- **Un seul processus** : verrou de fichier (``pilote.verrou``) pendant tout démarrage ou arrêt, et ``processus.json`` (pid, port, génération) ;
  un processus déjà vivant n'est jamais doublé.
- **Port** : ``127.0.0.1:8888`` seulement (bouclage) ; un port déjà occupé par un autre programme est signalé (« port occupé »), rien n'est lancé.
- **Clé** : ``--api-key`` jamais sur la ligne de commande (visible des autres programmes) : la clé, lue au coffre (connexion ``moteur_local``),
  passe par la variable ``LLAMA_API_KEY`` du seul processus enfant ; elle n'est écrite ni dans la configuration, ni dans un journal (les
  lignes du journal de llama-server affichées à l'écran sont en plus masquées).
- **Options de lancement** : ``--offline`` (aucun accès réseau de llama-server), ``--no-webui`` (pas d'application de conversation intégrée),
  ``--no-slots`` ; aucun outil intégré (``--tools`` absent : valeur par défaut « no tools » de llama.cpp, vérifiée dans le README du serveur
  de la publication b13023) ; les variables ``LLAMA_*`` héritées de l'environnement sont retirées.
- **Seconde instance, index de recherche** (décision du 2026-12-06) : quand l'installation a ajouté le modèle d'embeddings
  (``installation.json`` › ``embeddings``), un second ``llama-server`` (``--embeddings --pooling last``, même clé, mêmes options hors ligne)
  écoute sur ``127.0.0.1:8889`` ; il démarre, s'arrête, redémarre et est surveillé avec le premier. Son échec n'arrête jamais le moteur
  principal : l'état le dit (ligne « Index de recherche »), la recherche plein texte continue.
- **État réel** : en marche (``/health`` répond 200), chargement du modèle (503), arrêté, erreur (processus terminé alors qu'il devait
  tourner, avec les dernières lignes du journal), port occupé, non installé.

Aucune écriture pendant l'affichage d'une page (lecture des fichiers d'état seulement) ; aucun appel réseau hors bouclage.
"""
import errno
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import threading
import time

from .common import HTTP, Stop

HOTE = '127.0.0.1'
PORT = 8888
PORT_EMBEDDINGS = 8889         # seconde instance (index de recherche) ; jamais 8888, ni les ports réservés aux essais (8795, 8797, 8799)
INSTANCES = ('principal', 'embeddings')
RELANCES = (5, 600)            # comme le superviseur du poste : au plus 5 relances en 10 minutes, puis défaut visible
DELAI_ARRET = 10
JOURNAL_MAX = 5 * 1024 * 1024
ETATS = {'non_installe': 'Non installé', 'arrete': 'Arrêté', 'chargement': 'Chargement du modèle', 'en_marche': 'En marche',
         'erreur': 'Erreur', 'port_occupe': 'Port occupé', 'veille': 'En veille (mémoire rendue ; redémarre à la prochaine demande)'}
_PROCS = {}                    # processus lancés par CE processus Python (relève du code de sortie, aucun zombie)
_RELANCES = {}
_VERROU = threading.Lock()


def racine(state_dir):
    return Path(str(state_dir)) / 'moteur56118'


def _lire(chemin):
    try:
        valeur = json.loads(Path(chemin).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return valeur if isinstance(valeur, dict) else {}


def _ecrire(chemin, valeur):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.name + '.%s.tmp' % secrets.token_hex(4))
    tmp.write_text(json.dumps(valeur, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, chemin)


def installation(state_dir):
    """Installation contrôlée (binaire extrait, modèle vérifié) ou ``{}``."""
    inst = _lire(racine(state_dir) / 'installation.json')
    return inst if inst.get('binaire') and inst.get('modele_actif') else {}


def pilotage(state_dir):
    p = _lire(racine(state_dir) / 'pilote.json')
    return {'voulu': p.get('voulu') if p.get('voulu') in ('marche', 'arret') else 'arret', 'generation': int(p.get('generation') or 0),
            'defaut': str(p.get('defaut') or ''), 'le': str(p.get('le') or '')}


def poser(state_dir, **champs):
    p = pilotage(state_dir)
    p.update(champs)
    p['le'] = time.strftime('%Y-%m-%dT%H:%M:%S')
    _ecrire(racine(state_dir) / 'pilote.json', p)
    return p


def _suffixe(instance):
    return '' if instance == 'principal' else '-' + instance


def port_de(instance='principal', state_dir=None):
    """Port de l'instance (lu à chaque appel : les essais le remplacent). 5.6.122 (lot US) : Unsloth Studio garde le port choisi à
    l'installation (premier libre à partir de 8890), écrit dans ``installation.json``."""
    if instance == 'principal' and state_dir is not None:
        inst = installation(state_dir)
        if inst.get('famille') == 'unsloth' and inst.get('port'):
            return int(inst['port'])
    return PORT if instance == 'principal' else PORT_EMBEDDINGS


def famille(state_dir):
    """« unsloth » (Unsloth Studio, 5.6.122) ou « llama_server » (5.6.118)."""
    return 'unsloth' if installation(state_dir).get('famille') == 'unsloth' else 'llama_server'


def sonde_de(state_dir, port=None, delai=2):
    """Sonde adaptée au moteur installé : llama-server répond ``/health`` ; Unsloth Studio répond ``/v1/models`` (401 ou 403 sans clé :
    il écoute et répond, il est donc prêt)."""
    port = int(port or port_de('principal', state_dir))
    if famille(state_dir) != 'unsloth':
        return sonde(port, delai)
    code = _connexion(port, max(3, delai))
    if code != 0:
        return 'absent' if code in REFUS else 'autre'
    try:
        HTTP('http://%s:%d' % (HOTE, port), local_only=True, timeout=delai).request('GET', 'http://%s:%d/v1/models' % (HOTE, port), limit=65536)
        return 'pret'
    except Stop as ex:
        c = str(ex).split(':')[0]
        return 'pret' if c in ('http_401', 'http_403') else ('chargement' if c == 'http_503' else 'autre')


def _cle_proc(state_dir, instance='principal'):
    return str(state_dir) if instance == 'principal' else '%s#%s' % (state_dir, instance)


def _fichier_processus(state_dir, instance='principal'):
    return racine(state_dir) / ('processus%s.json' % _suffixe(instance))


def instances(state_dir):
    """Instances installées : le moteur principal, et l'index de recherche si l'installation l'a ajouté."""
    inst = installation(state_dir)
    if not inst:
        return ()
    return ('principal', 'embeddings') if isinstance(inst.get('embeddings'), dict) and inst['embeddings'].get('fichier') else ('principal',)


def journal_chemin(state_dir, instance='principal'):
    return racine(state_dir) / 'journal' / ('llama-server%s.log' % _suffixe(instance))


# ================================================================================================ commande
def lanceur(binaire):
    """Début de la ligne de commande (remplacé par un faux binaire dans les essais)."""
    return [str(binaire)]


def _cle(state_dir):
    from .moteur56118 import CLE_FOURNISSEUR, _lire_setting
    f = _lire_setting(state_dir, CLE_FOURNISSEUR) or {}
    secret = str(f.get('secret_file') or '') if isinstance(f, dict) else ''
    if not secret:
        raise Stop('moteur_cle_absente')
    from .common import read_secret
    return read_secret(secret)


def commande(state_dir, instance='principal'):
    """``{argv, env, cwd, port}`` du moteur installé ; ``Stop`` si rien n'est installé ou si un fichier manque."""
    inst = installation(state_dir)
    if not inst:
        raise Stop('moteur_non_installe')
    rac = racine(state_dir)
    binaire = (rac / inst['binaire']).resolve()
    if not binaire.is_file() or rac.resolve() not in binaire.parents:
        raise Stop('moteur_binaire_absent')
    if inst.get('famille') == 'unsloth':   # 5.6.122 (lot US) : Unsloth Studio, bouclage seulement, outils coupés par défaut
        port = port_de('principal', state_dir)
        argv = lanceur(binaire) + ['studio', '-H', HOTE, '-p', str(port)] + (['--disable-tools'] if inst.get('outils_coupes', True) else [])
        return {'argv': argv, 'env': _env_unsloth(state_dir, inst), 'cwd': str(binaire.parent), 'port': port}
    if instance == 'embeddings':
        return _commande_embeddings(state_dir, inst, rac, binaire)
    m = (inst.get('modeles') or {}).get(inst['modele_actif']) or {}
    fichiers = [rac / 'modeles' / inst['modele_actif'] / f['nom'] for f in m.get('fichiers') or ()]
    if not fichiers or not all(f.is_file() for f in fichiers):
        raise Stop('moteur_modele_absent')
    argv = lanceur(binaire) + ['-m', str(fichiers[0]), '--alias', str(m.get('alias') or inst['modele_actif']), '--host', HOTE, '--port', str(PORT),
                               '-c', str(int(m.get('contexte') or 8192)), '--no-webui', '--no-slots', '--offline']
    if m.get('vision'):
        projecteur = rac / 'modeles' / inst['modele_actif'] / m['vision']
        if projecteur.is_file():
            argv += ['--mmproj', str(projecteur)]
    argv += [str(x) for x in m.get('options') or ()]
    return {'argv': argv, 'env': _env(state_dir), 'cwd': str(binaire.parent), 'port': PORT}


def _env(state_dir):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('LLAMA_') and not k.startswith(('_PYI', '_MEIPASS'))
           and k not in ('PYTHONHOME', 'PYTHONPATH')}
    env['LLAMA_API_KEY'] = _cle(state_dir)
    return env


def _env_unsloth(state_dir, inst):
    """Environnement d'Unsloth Studio : dossier propre à AxiorHub (``UNSLOTH_STUDIO_HOME``) ; variables Python du programme AxiorHub retirées."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('LLAMA_', 'UNSLOTH_')) and not k.startswith(('_PYI', '_MEIPASS'))
           and k not in ('PYTHONHOME', 'PYTHONPATH')}
    env['UNSLOTH_STUDIO_HOME'] = str((racine(state_dir) / inst.get('studio', 'unsloth/studio')).resolve())
    return env


def _commande_embeddings(state_dir, inst, rac, binaire):
    """Seconde instance : modèle d'embeddings (Qwen3-Embedding), ``--embeddings`` et regroupement « last » (consigne du dépôt officiel),
    lot égal au contexte (un passage entier par séquence), mêmes options hors ligne, même clé."""
    emb = inst.get('embeddings') if isinstance(inst.get('embeddings'), dict) else {}
    if not emb.get('fichier'):
        raise Stop('moteur_index_non_installe')
    fichier = rac / 'modeles' / 'embeddings' / str(emb['fichier'])
    if not fichier.is_file() or fichier.resolve().parent != (rac / 'modeles' / 'embeddings').resolve():
        raise Stop('moteur_modele_absent')
    contexte = str(int(emb.get('contexte') or 8192))
    pooling = str(emb.get('pooling') or 'last')
    if pooling not in ('last', 'mean', 'cls'):
        raise Stop('moteur_modele_absent')
    port = PORT_EMBEDDINGS
    argv = lanceur(binaire) + ['-m', str(fichier), '--alias', str(emb.get('alias') or 'embeddings'), '--host', HOTE, '--port', str(port),
                               '-c', contexte, '-b', contexte, '-ub', contexte, '--embeddings', '--pooling', pooling,
                               '--no-webui', '--no-slots', '--offline']
    return {'argv': argv, 'env': _env(state_dir), 'cwd': str(binaire.parent), 'port': port}


# ================================================================================================ sondes
REFUS = {errno.ECONNREFUSED, 10061}         # connexion refusée (POSIX, Windows : WSAECONNREFUSED)


def _connexion(port, delai):
    """Code de ``connect_ex`` sur le port de bouclage (0 : un programme écoute). Windows met environ 2 s à refuser une connexion locale."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(delai)
    try:
        return s.connect_ex((HOTE, int(port)))
    except OSError:
        return -1
    finally:
        s.close()


def sonde(port=None, delai=2):
    """« pret » (200), « chargement » (503), « autre » (un programme écoute ou répond autrement), « absent » (rien n'écoute). Bouclage."""
    port = int(port or PORT)
    code = _connexion(port, max(3, delai))
    if code != 0:
        return 'absent' if code in REFUS else 'autre'
    try:
        HTTP('http://%s:%d' % (HOTE, port), local_only=True, timeout=delai).request('GET', 'http://%s:%d/health' % (HOTE, port), limit=65536)
        return 'pret'
    except Stop as ex:
        # un programme a accepté la connexion : tout échec de la requête veut dire « occupé par autre chose », jamais « libre »
        return 'chargement' if str(ex).split(':')[0] == 'http_503' else 'autre'


def port_libre(port=None):
    """Rien n'écoute sur le port de bouclage. Voie rapide : l'attache exclusive réussit (personne n'écoute, ni sur 127.0.0.1 ni sur
    0.0.0.0) ; sinon, sonde de connexion : un port resté en attente de fermeture (TIME_WAIT) après un arrêt n'est pas « occupé »."""
    port = int(port or PORT)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif os.name == 'posix':
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((HOTE, port))
        return True
    except OSError:
        pass
    finally:
        s.close()
    return sonde(port, delai=1) == 'absent'


def _vivant(state_dir, pid, instance='principal'):
    proc = _PROCS.get(_cle_proc(state_dir, instance))
    if proc is not None and proc.pid == pid:
        return proc.poll() is None
    from .portable import pid_alive
    return pid_alive(pid)


def processus(state_dir, instance='principal'):
    """(pid, code de sortie connu ou None) du processus enregistré ; pid 0 si aucun processus vivant."""
    info = _lire(_fichier_processus(state_dir, instance))
    pid = int(info.get('pid') or 0)
    if pid and _vivant(state_dir, pid, instance):
        return pid, None
    proc = _PROCS.get(_cle_proc(state_dir, instance))
    return 0, (proc.returncode if proc is not None and proc.pid == pid else None)


def _masquer(texte, cle):
    return texte.replace(cle, '••••') if cle and len(cle) >= 8 else texte


def journal(state_dir, lignes=20, instance='principal'):
    """Dernières lignes du journal de llama-server, clé masquée (elle n'y figure pas, par précaution)."""
    chemin = journal_chemin(state_dir, instance)
    try:
        with open(chemin, 'rb') as f:
            f.seek(0, 2)
            taille = f.tell()
            f.seek(max(0, taille - 32768))
            brut = f.read().decode('utf-8', 'replace')
    except OSError:
        return []
    try:
        cle = _cle(state_dir)
    except Exception:   # noqa: BLE001 — coffre illisible : rien à masquer de plus
        cle = ''
    return [_masquer(x, cle)[:400] for x in brut.splitlines()[-int(lignes):]]


def etat(state_dir):
    """État réel, en lecture seule : ``{etat, libelle, pid, port, voulu, defaut, journal}``."""
    inst = installation(state_dir)
    p = pilotage(state_dir)
    out = {'etat': 'non_installe', 'pid': 0, 'port': port_de('principal', state_dir), 'voulu': p['voulu'], 'defaut': p['defaut'], 'code': None,
           'journal': [], 'famille': famille(state_dir)}
    if not inst:
        out['libelle'] = ETATS['non_installe']
        return out
    pid, code = processus(state_dir)
    out['pid'], out['code'] = pid, code
    if pid:
        s = sonde_de(state_dir)
        out['etat'] = 'en_marche' if s == 'pret' else 'chargement'
    elif (racine(state_dir) / 'veille56127.json').exists():   # 5.6.127 (lot RP) : mémoire rendue après inactivité
        out['etat'] = 'veille'
    elif not port_libre(out['port']):
        out['etat'] = 'port_occupe'
    elif p['defaut'] or p['voulu'] == 'marche':
        out['etat'] = 'erreur'                       # il devait tourner : arrêté seul (journal à l'écran)
    else:
        out['etat'] = 'arrete'
    if out['etat'] in ('erreur', 'chargement', 'en_marche', 'arrete'):
        out['journal'] = journal(state_dir)
    out['libelle'] = ETATS[out['etat']]
    if 'embeddings' in instances(state_dir):
        out['embeddings'] = etat_instance(state_dir, 'embeddings', p)
    return out


def etat_instance(state_dir, instance, p=None):
    """État réel d'une instance secondaire (index de recherche), en lecture seule."""
    p = p or pilotage(state_dir)
    port = port_de(instance)
    pid, code = processus(state_dir, instance)
    out = {'pid': pid, 'port': port, 'code': code, 'journal': []}
    if pid:
        out['etat'] = 'en_marche' if sonde(port) == 'pret' else 'chargement'
    elif not port_libre(port):
        out['etat'] = 'port_occupe'
    elif p['voulu'] == 'marche':
        out['etat'] = 'erreur'
    else:
        out['etat'] = 'arrete'
    if out['etat'] in ('erreur', 'chargement'):
        out['journal'] = journal(state_dir, 10, instance)
    out['libelle'] = ETATS[out['etat']]
    return out


# ================================================================================================ démarrage, arrêt
class _Verrou:
    def __init__(self, state_dir):
        self.chemin = racine(state_dir) / 'pilote.verrou'
        self.f = None

    def __enter__(self):
        from .portable import fcntl
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.chemin, 'a')
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.f.close()
            raise Stop('moteur_operation_en_cours') from None
        return self

    def __exit__(self, *_a):
        from .portable import fcntl
        try:
            fcntl.flock(self.f, fcntl.LOCK_UN)
        except OSError:
            pass
        self.f.close()


def _ouvrir_journal(state_dir, instance='principal'):
    chemin = journal_chemin(state_dir, instance)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    try:
        if chemin.stat().st_size > JOURNAL_MAX:
            os.replace(chemin, chemin.with_name(chemin.name + '.1'))
    except OSError:
        pass
    return open(chemin, 'ab')


def demarrer(state_dir, par='', relance=False):
    """Lance llama-server (un seul processus par instance). Rend ``{pid, deja}`` du moteur principal, et ``embeddings`` (``{pid, deja}``
    ou ``{erreur}``) quand l'index de recherche est installé. ``Stop`` : non installé, port occupé, opération en cours (moteur principal)."""
    with _VERROU, _Verrou(state_dir):
        pid, _code = processus(state_dir)
        if pid:
            poser(state_dir, voulu='marche')
            out = {'pid': pid, 'deja': True}
        else:
            if not port_libre(port_de('principal', state_dir)):
                poser(state_dir, voulu='marche', defaut='port_occupe')
                raise Stop('moteur_port_occupe')
            out = _lancer(state_dir, 'principal', par, relance)
            poser(state_dir, voulu='marche', defaut='')
        if 'embeddings' in instances(state_dir):
            out['embeddings'] = _demarrer_secondaire(state_dir, 'embeddings', par, relance)
        return out


def _demarrer_secondaire(state_dir, instance, par='', relance=False):
    """Instance secondaire : jamais d'exception (le moteur principal tourne sans elle) ; l'erreur est rendue et visible dans l'état."""
    pid, _code = processus(state_dir, instance)
    if pid:
        return {'pid': pid, 'deja': True}
    if not port_libre(port_de(instance)):
        return {'erreur': 'moteur_port_occupe_index'}
    try:
        return _lancer(state_dir, instance, par, relance)
    except Stop as ex:
        return {'erreur': str(ex).split(':')[0]}


def _lancer(state_dir, instance, par, relance):
    """Popen d'une instance (verrous déjà pris) ; journal propre à l'instance ; ``processus*.json`` écrit."""
    cmd = commande(state_dir, instance)
    journal_f = _ouvrir_journal(state_dir, instance)
    try:
        journal_f.write(('\n=== %s : démarrage du moteur local%s (port %d)%s ===\n' % (
            time.strftime('%Y-%m-%dT%H:%M:%S'), ', index de recherche' if instance != 'principal' else '', cmd['port'],
            ', relance automatique' if relance else '')).encode('utf-8'))
        journal_f.flush()
        if os.name == 'posix':
            extra = {'start_new_session': True}
        else:
            extra = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)}
        proc = subprocess.Popen(cmd['argv'], cwd=cmd['cwd'], env=cmd['env'], stdin=subprocess.DEVNULL, stdout=journal_f,
                                stderr=subprocess.STDOUT, **extra)
    finally:
        journal_f.close()
    _PROCS[_cle_proc(state_dir, instance)] = proc
    p = pilotage(state_dir)
    _ecrire(_fichier_processus(state_dir, instance), {'pid': proc.pid, 'port': cmd['port'], 'generation': p['generation'],
                                                      'debut': time.strftime('%Y-%m-%dT%H:%M:%S'), 'par': str(par)[:120]})
    return {'pid': proc.pid, 'deja': False}


def _terminer(state_dir, pid, instance='principal'):
    proc = _PROCS.get(_cle_proc(state_dir, instance))
    if os.name == 'posix':
        try:
            os.killpg(pid, signal.SIGTERM)           # arrêt propre du groupe : llama-server libère le modèle et le port
        except OSError:
            pass
        fin = time.monotonic() + DELAI_ARRET
        while time.monotonic() < fin and _vivant(state_dir, pid, instance):
            time.sleep(0.2)
        if _vivant(state_dir, pid, instance):
            try:
                os.killpg(pid, getattr(signal, 'SIGKILL', signal.SIGTERM))
            except OSError:
                pass
    else:
        if proc is not None and proc.pid == pid:
            proc.terminate()
        from .portable import kill_tree
        if _vivant(state_dir, pid, instance):
            kill_tree(pid)                            # Windows : arbre de processus (aucun descendant oublié)
    if proc is not None and proc.pid == pid:
        try:
            proc.wait(DELAI_ARRET)
        except subprocess.TimeoutExpired:
            pass


def arreter(state_dir, voulu='arret'):
    """Arrête le processus enregistré ; ``voulu`` reste « marche » à la fermeture d'AxiorHub (redémarrage au prochain lancement)."""
    with _VERROU, _Verrou(state_dir):
        arretes = []
        for instance in INSTANCES:                   # les deux instances, installées ou non (aucun processus orphelin)
            pid, _code = processus(state_dir, instance)
            if pid:
                _terminer(state_dir, pid, instance)
                arretes.append(instance)
            try:
                _fichier_processus(state_dir, instance).unlink()
            except OSError:
                pass
        pid = 'principal' in arretes
        if voulu in ('marche', 'arret'):
            poser(state_dir, voulu=voulu, defaut='' if voulu == 'arret' else pilotage(state_dir)['defaut'])
        return {'arrete': bool(pid)}


def redemarrer(state_dir, par=''):
    arreter(state_dir, voulu='marche')
    p = pilotage(state_dir)
    poser(state_dir, generation=p['generation'] + 1, defaut='')
    _RELANCES.pop(str(state_dir), None)
    _RELANCES.pop(_cle_proc(state_dir, 'embeddings'), None)
    return demarrer(state_dir, par)


def attendre_pret(state_dir, delai=600, verifier=None, instance='principal'):
    """Attend que ``/health`` réponde 200 ; ``Stop`` si le processus s'arrête (journal à l'écran) ou si le délai passe."""
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if verifier:
            verifier()
        pid, _code = processus(state_dir, instance)
        if not pid:
            raise Stop('moteur_arrete_au_demarrage')
        if (sonde_de(state_dir) if instance == 'principal' else sonde(port_de(instance))) == 'pret':
            return True
        time.sleep(0.5)
    raise Stop('moteur_demarrage_trop_long')


# ================================================================================================ superviseur du poste (poste.py)
def _state_dir(config_path):
    try:
        return json.loads(Path(config_path).read_text(encoding='utf-8'))['state_dir']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def surveiller(config_path):
    """À chaque tour du superviseur : moteur installé et voulu « en marche », mais arrêté → relancé (5 fois en 10 minutes au plus, puis
    défaut visible) ; voulu « arrêt » → rien. Ne lève jamais d'exception."""
    state_dir = _state_dir(config_path)
    if not state_dir:
        return None
    try:
        if not installation(state_dir):
            return None
        p = pilotage(state_dir)
        if p['voulu'] != 'marche' or p['defaut']:
            return None
        if (racine(state_dir) / 'veille56127.json').exists():   # 5.6.127 (lot RP) : mis en veille par le répartiteur, relancé à la demande
            return None
        pid, _code = processus(state_dir)
        if pid:
            if 'embeddings' in instances(state_dir) and not processus(state_dir, 'embeddings')[0]:
                _relancer_secondaire(state_dir, 'embeddings')
            return pid
        maintenant = time.time()
        histoire = [t for t in _RELANCES.get(str(state_dir), []) if maintenant - t < RELANCES[1]]
        if len(histoire) >= RELANCES[0]:
            poser(state_dir, defaut='arrets_repetes')
            return None
        histoire.append(maintenant)
        _RELANCES[str(state_dir)] = histoire
        return demarrer(state_dir, 'superviseur', relance=len(histoire) > 1)['pid']
    except Stop:
        return None
    except Exception:   # noqa: BLE001 — le superviseur ne doit jamais tomber à cause du moteur
        return None


def _relancer_secondaire(state_dir, instance):
    """Index de recherche arrêté seul : relancé avec les mêmes bornes (5 en 10 minutes), sans toucher au moteur principal."""
    cle = _cle_proc(state_dir, instance)
    maintenant = time.time()
    histoire = [t for t in _RELANCES.get(cle, []) if maintenant - t < RELANCES[1]]
    if len(histoire) >= RELANCES[0]:
        return None
    histoire.append(maintenant)
    _RELANCES[cle] = histoire
    try:
        with _VERROU, _Verrou(state_dir):
            return _demarrer_secondaire(state_dir, instance, 'superviseur', relance=len(histoire) > 1)
    except Stop:
        return None


def arreter_service(config_path):
    """Fermeture d'AxiorHub : processus arrêté, état voulu gardé (il redémarrera avec AxiorHub). Ne lève jamais d'exception."""
    state_dir = _state_dir(config_path)
    if not state_dir:
        return
    try:
        if installation(state_dir):
            arreter(state_dir, voulu=None)
    except Exception:   # noqa: BLE001
        pass
