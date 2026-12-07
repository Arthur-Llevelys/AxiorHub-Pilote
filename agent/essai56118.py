"""5.6.118 (lot J2, évolution E10) : « Essayer avec un dossier fictif » depuis le guide de démarrage.

Principe (lot O : une mission, un résultat complet à valider) : l'avocat voit, sur un dossier fictif, la chaîne complète qu'il utilisera
— connexion, document ouvert, PDF produit et rouvert, projet de courriel avec sa pièce jointe, reprise après une fermeture — avec, pour
chaque étape, un état (Réussi, À configurer, Échec), un bouton utile et une preuve à ouvrir.

Règles tenues ici :
- **Espace de données séparé** : ``<dossier d'état>/essai56118/`` (sa propre base ``essai.sqlite3``, ses documents, ses preuves). La base
  réelle du cabinet n'est jamais ouverte en écriture par l'essai : aucun dossier, client, réglage ni travail n'y est créé (seules trois
  lignes du journal d'audit disent qui a lancé, quitté ou retiré l'essai). Client fictif (M. DURAND), dossier fictif (DOS-001).
- **Services simulés** : l'IA de l'étape 1 est un service simulé sur l'adresse de bouclage, interrogé par le transport réel du logiciel
  (``common.HTTP``) ; le courriel est un projet ``.eml`` non envoyé (« X-Unsent ») ; rien ne sort du poste, aucun modèle n'est appelé :
  l'essai reste disponible quand l'IA est en pause.
- **Vraie connexion vérifiée à part** (« Vérifier ma vraie connexion ») : liste des modèles d'Ollama et du moteur local (aucun texte
  envoyé, aucun crédit consommé) ; un fournisseur externe n'est jamais contacté : sa clé est seulement constatée.
- **Prérequis** détectés sans réseau et expliqués : Docker, Open WebUI, éditeurs, Ollama ou moteur local, LibreOffice, Pandoc (lot P).
- « Quitter l'essai » rend l'état réel (l'essai n'a rien changé) ; l'espace d'essai n'est **jamais supprimé automatiquement** :
  l'administrateur peut le retirer sur clic, après confirmation.
"""
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime
import hashlib
from html import escape as e
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import sqlite3
import threading
import time

from .common import HTTP, Stop

NOM_ESPACE = 'essai56118'
PREFIXE = 'm56118/essai/'
LECTURES = ('etat', 'preuve')
ECRITURES = ('lancer', 'etape', 'verifier_connexion', 'quitter', 'retirer')
MAX_POST = 4_000
ETAPES = (('connexion', 'Connexion disponible'), ('document', 'Ouverture d’un document'), ('pdf', 'PDF produit et rouvert'),
          ('courriel', 'Projet de courriel avec sa pièce jointe'), ('recuperation', 'Récupération après fermeture'))
ETATS = {'reussi': 'Réussi', 'a_configurer': 'À configurer', 'echec': 'Échec', 'a_faire': 'Pas encore lancé'}
ETATS_PREREQUIS = {'detecte': 'Détecté', 'absent': 'Absent', 'a_verifier': 'Réglé, à vérifier'}
ETATS_CONNEXION = {'reussi': 'Réussi', 'a_configurer': 'À configurer', 'echec': 'Échec', 'configuree': 'Configurée, non contactée'}
CLIENT = {'id': 'CLI-ESSAI', 'nom': 'M. DURAND', 'courriel': 'durand@example.test'}
DOSSIER = {'id': 'DOS-001', 'intitule': 'DURAND contre ZORVAL (dossier fictif)'}
MARQUE = 'ESSAI-FICTIF-DOS-001'
DOCX = 'Courrier-DURAND-DOS-001.docx'
PDF = 'Courrier-DURAND-DOS-001.pdf'
EML = 'Projet-courriel-DOS-001.eml'
PREUVES = {'connexion': ('preuves', '1-connexion.json'), 'document': ('documents', DOCX), 'pdf': ('documents', PDF), 'courriel': ('documents', EML),
           'recuperation': ('preuves', '5-recuperation.txt')}
TYPES = {'.json': 'application/json; charset=utf-8', '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
         '.pdf': 'application/pdf', '.eml': 'message/rfc822', '.txt': 'text/plain; charset=utf-8'}
QUESTION = 'Question fictive : quel est le dossier de M. DURAND ?'
REPONSE = 'Réponse simulée : le dossier fictif DOS-001 (M. DURAND contre la société ZORVAL).'
BROUILLON = 'Brouillon fictif du dossier DOS-001 : réponse à la société ZORVAL, à relire.'
DEMARRAGE = time.time()                      # repère du processus : une fermeture réelle change ce repère
EXPORT_EXCLUES = (
    ('essai56118_clients', 'Espace d’essai fictif (base séparée essai.sqlite3, hors de la base du cabinet) : client fictif de démonstration.'),
    ('essai56118_dossiers', 'Espace d’essai fictif (base séparée essai.sqlite3, hors de la base du cabinet) : dossier fictif de démonstration.'),
    ('essai56118_brouillons', 'Espace d’essai fictif (base séparée essai.sqlite3, hors de la base du cabinet) : brouillon fictif de l’essai de récupération.'),
)
MESSAGES = {
    'introuvable': 'Élément introuvable.',
    'role_insuffisant': 'Réservé à l’administrateur (guide de démarrage).',
    'requete_trop_longue': 'Demande trop longue.',
    'essai_etape_inconnue': 'Étape inconnue.',
    'essai_absent': 'Aucun espace d’essai : lancez d’abord l’essai.',
    'essai_preuve_absente': 'Aucune preuve pour cette étape : lancez-la d’abord.',
    'essai_espace_invalide': 'L’espace d’essai n’est pas à l’emplacement attendu : rien n’a été touché.',
}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def message(code):
    return MESSAGES.get(str(code).split(':')[0], 'Action refusée (%s).' % code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


# ================================================================================================ espace séparé
def racine(desk_ou_config):
    cfg = desk_ou_config.c if hasattr(desk_ou_config, 'c') else desk_ou_config
    state = Path(str(cfg.get('state_dir') or ''))
    if not str(cfg.get('state_dir') or ''):
        raise Stop('essai_espace_invalide')
    return state / NOM_ESPACE


def _garde(rac, desk):
    """L'espace d'essai est le sous-dossier ``essai56118`` du dossier d'état, jamais le dossier d'état lui-même ni la base du cabinet."""
    state = Path(str(desk.c.get('state_dir'))).resolve()
    r = Path(rac).resolve() if Path(rac).exists() else Path(rac).absolute()
    if r.name != NOM_ESPACE or r.parent != state or r == state:
        raise Stop('essai_espace_invalide')
    return r


def _base(rac):
    db = sqlite3.connect(str(Path(rac) / 'essai.sqlite3'), timeout=5)
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''CREATE TABLE IF NOT EXISTS essai56118_clients(id TEXT PRIMARY KEY, nom TEXT NOT NULL, courriel TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS essai56118_dossiers(id TEXT PRIMARY KEY, client TEXT NOT NULL, intitule TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS essai56118_brouillons(id INTEGER PRIMARY KEY AUTOINCREMENT, dossier TEXT NOT NULL, texte TEXT NOT NULL, empreinte TEXT NOT NULL,
  processus TEXT NOT NULL, le TEXT NOT NULL);''')
    return db


def preparer(rac):
    """Crée l'espace (dossiers, base séparée, client et dossier fictifs) ; répétable."""
    rac = Path(rac)
    for sous in ('documents', 'preuves'):
        (rac / sous).mkdir(parents=True, exist_ok=True)
    db = _base(rac)
    try:
        db.execute('INSERT OR IGNORE INTO essai56118_clients(id,nom,courriel) VALUES(?,?,?)', (CLIENT['id'], CLIENT['nom'], CLIENT['courriel']))
        db.execute('INSERT OR IGNORE INTO essai56118_dossiers(id,client,intitule) VALUES(?,?,?)', (DOSSIER['id'], CLIENT['id'], DOSSIER['intitule']))
        db.commit()
    finally:
        db.close()
    return rac


def lire_etat(rac):
    try:
        d = json.loads((Path(rac) / 'etat.json').read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire_etat(rac, etat):
    p = Path(rac) / 'etat.json'
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, p)


def _resultat(etat, detail, preuve=None, raw=None, **extra):
    d = {'etat': etat, 'detail': detail, 'le': _now()}
    if preuve and raw is not None:
        d.update({'preuve': '/'.join(preuve), 'sha256': _sha(raw)})
    d.update(extra)
    return d


# ================================================================================================ étape 1 : connexion (service simulé)
class _ServiceSimule:
    """IA simulée de l'essai, sur l'adresse de bouclage seulement, le temps de l'étape : ``/essai/modeles`` et ``/essai/question`` (réponse
    fixe). Ce n'est pas un modèle : aucun texte n'est généré, seule la chaîne de transport du logiciel est éprouvée."""

    def __init__(self):
        service = self
        self.recus = []

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _repondre(self, corps):
                raw = json.dumps(corps, ensure_ascii=False).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self._repondre({'models': [{'name': 'essai-fictif', 'size': 0}]} if self.path == '/essai/modeles' else {})

            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                try:
                    corps = json.loads(self.rfile.read(min(n, 100_000)) or b'{}')
                except ValueError:
                    corps = {}
                service.recus.append(corps)
                self._repondre({'model': 'essai-fictif', 'message': {'role': 'assistant', 'content': REPONSE}, 'done': True})

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.serveur.daemon_threads = True
        self.url = 'http://127.0.0.1:%d' % self.serveur.server_address[1]
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


def etape_connexion(rac):
    debut = time.monotonic()
    service = _ServiceSimule()
    try:
        http = HTTP(service.url, local_only=True, timeout=10)
        tags = http.json('GET', '/essai/modeles')
        rep = http.json('POST', '/essai/question', {'model': 'essai-fictif', 'stream': False, 'messages': [{'role': 'user', 'content': QUESTION}]})
    finally:
        service.arreter()
    texte = str((rep.get('message') or {}).get('content') or '')
    preuve = {'service': 'IA simulée de l’essai (adresse de bouclage, le temps de l’étape)', 'adresse': service.url,
              'modeles': [m.get('name') for m in tags.get('models') or []], 'question': QUESTION, 'reponse': texte,
              'duree_ms': int((time.monotonic() - debut) * 1000), 'envoye_hors_du_poste': False, 'credit_consomme': False, 'le': _now()}
    raw = json.dumps(preuve, ensure_ascii=False, indent=1).encode('utf-8')
    (Path(rac) / PREUVES['connexion'][0] / PREUVES['connexion'][1]).write_bytes(raw)
    if texte != REPONSE:
        return _resultat('echec', 'Le service simulé n’a pas rendu la réponse attendue.', PREUVES['connexion'], raw)
    return _resultat('reussi', 'Le transport du logiciel a joint le service simulé et reçu sa réponse. Rien n’est sorti du poste.',
                     PREUVES['connexion'], raw)


# ================================================================================================ étape 2 : document
def _docx():
    from . import bibliotheque5639
    paras = [('Cabinet (essai) — dossier fictif DOS-001', 'titre'), ('Objet : réponse à la société ZORVAL', 'texte'),
             ('Monsieur DURAND, vous trouverez ci-dessous le projet de réponse fictif préparé pour l’essai du logiciel.', 'texte'),
             ('Référence de contrôle : %s' % MARQUE, 'texte')]
    return bibliotheque5639.build_docx(paras, 'fr', notice=True)


def etape_document(rac, cfg=None):
    from .documents import extract
    raw = _docx()
    p = Path(rac) / 'documents' / DOCX
    p.write_bytes(raw)
    relu = p.read_bytes()
    texte = extract(relu, DOCX, dict(cfg or {}))
    if MARQUE not in texte or 'DURAND' not in texte:
        return _resultat('echec', 'Le document a été écrit mais sa lecture n’a pas rendu le texte attendu.', PREUVES['document'], relu)
    return _resultat('reussi', 'Document Word fictif écrit puis rouvert par le lecteur du logiciel : texte retrouvé.', PREUVES['document'], relu,
                     caracteres=len(texte))


# ================================================================================================ étape 3 : PDF produit et rouvert
def _libreoffice():
    from .portable import which
    return bool(which('libreoffice') or which('soffice'))


def convertir_pdf(raw_docx):
    """Conversion réelle du logiciel (LibreOffice) ; remplacée dans les essais automatiques."""
    from .pieces510 import docx_to_pdf
    return docx_to_pdf(raw_docx)


def etape_pdf(rac):
    p = Path(rac) / 'documents' / DOCX
    raw = p.read_bytes() if p.is_file() else _docx()
    if not p.is_file():
        p.write_bytes(raw)
    if not _libreoffice():
        return _resultat('a_configurer', 'LibreOffice n’est pas installé sur ce poste ou ce serveur : la production de PDF n’est pas disponible.',
                         action='libreoffice')
    pdf = convertir_pdf(raw)
    if not pdf:
        return _resultat('echec', 'LibreOffice n’a pas produit le PDF (délai dépassé ou conversion refusée).')
    cible = Path(rac) / 'documents' / PDF
    cible.write_bytes(pdf)
    relu = cible.read_bytes()
    from .conversion56118 import _texte_pdf
    texte = _texte_pdf(relu)
    if MARQUE not in texte.replace('\n', ' ').replace(' ', '') and MARQUE not in texte:
        return _resultat('echec', 'Le PDF a été produit mais sa relecture ne retrouve pas le texte du document.', PREUVES['pdf'], relu)
    return _resultat('reussi', 'PDF produit par LibreOffice, enregistré puis rouvert : texte retrouvé.', PREUVES['pdf'], relu)


# ================================================================================================ étape 4 : projet de courriel
def etape_courriel(rac):
    docs = Path(rac) / 'documents'
    piece = docs / PDF if (docs / PDF).is_file() else docs / DOCX
    if not piece.is_file():
        (docs / DOCX).write_bytes(_docx())
        piece = docs / DOCX
    pj = piece.read_bytes()
    msg = EmailMessage(policy=policy.SMTP)
    msg['From'] = 'Cabinet (essai) <essai@cabinet.example.test>'
    msg['To'] = CLIENT['courriel']
    msg['Subject'] = 'Projet — dossier fictif DOS-001'
    msg['Date'] = format_datetime(datetime.now(timezone.utc))
    msg['X-Unsent'] = '1'
    msg['X-AxiorHub-Essai'] = 'essai56118'
    msg.set_content('Monsieur DURAND,\n\nVeuillez trouver ci-joint le document du dossier fictif DOS-001.\n\nProjet de l’essai : jamais envoyé.\n')
    sous = ('application', 'pdf') if piece.suffix == '.pdf' else ('application', 'vnd.openxmlformats-officedocument.wordprocessingml.document')
    msg.add_attachment(pj, maintype=sous[0], subtype=sous[1], filename=piece.name)
    raw = msg.as_bytes()
    cible = docs / EML
    cible.write_bytes(raw)
    relu = BytesParser(policy=policy.default).parsebytes(cible.read_bytes())
    pieces = [x for x in relu.iter_attachments()]
    if len(pieces) != 1 or _sha(pieces[0].get_content()) != _sha(pj) or relu['X-Unsent'] != '1':
        return _resultat('echec', 'Le projet de courriel a été écrit mais sa pièce jointe n’a pas été retrouvée intacte.', PREUVES['courriel'], raw)
    return _resultat('reussi', 'Projet de courriel (.eml, non envoyé) rouvert : pièce jointe %s retrouvée intacte.' % piece.name, PREUVES['courriel'],
                     raw, piece=piece.name)


# ================================================================================================ étape 5 : récupération après fermeture
def etape_recuperation(rac):
    """Un brouillon est enregistré, la base est fermée (connexion abandonnée, mémoire du logiciel effacée), puis rouverte par une
    connexion neuve : le brouillon doit revenir intact. Après une vraie fermeture du logiciel, la même vérification le dit."""
    rac = Path(rac)
    processus = '%d-%d' % (os.getpid(), int(DEMARRAGE))
    db = _base(rac)
    precedent = db.execute('SELECT texte,empreinte,processus,le FROM essai56118_brouillons ORDER BY id DESC LIMIT 1').fetchone()
    db.close()
    reel = bool(precedent and precedent[2] != processus and _sha(precedent[0].encode('utf-8')) == precedent[1])
    texte = BROUILLON
    empreinte = _sha(texte.encode('utf-8'))
    db = _base(rac)
    db.execute('INSERT INTO essai56118_brouillons(dossier,texte,empreinte,processus,le) VALUES(?,?,?,?,?)', (DOSSIER['id'], texte, empreinte, processus, _now()))
    db.commit()
    ident = db.execute('SELECT last_insert_rowid()').fetchone()[0]
    db.close()                                  # fermeture : plus aucune connexion ni copie en mémoire
    del db
    db = _base(rac)
    try:
        row = db.execute('SELECT texte,empreinte FROM essai56118_brouillons WHERE id=?', (ident,)).fetchone()
    finally:
        db.close()
    ok = bool(row) and _sha(row[0].encode('utf-8')) == empreinte == row[1]
    lignes = ['Essai de récupération après fermeture — dossier fictif DOS-001', 'Brouillon : %s' % texte, 'Empreinte enregistrée : %s' % empreinte,
              'Empreinte relue après fermeture : %s' % (_sha(row[0].encode('utf-8')) if row else 'aucune'),
              'Résultat : %s' % ('brouillon retrouvé intact' if ok else 'brouillon perdu ou altéré')]
    if precedent:
        lignes.append('Brouillon précédent (%s) : %s' % (precedent[3], 'retrouvé intact après une vraie fermeture du logiciel' if reel else
                                                         'même session du logiciel' if precedent[2] == processus else 'altéré'))
    raw = ('\n'.join(lignes) + '\n').encode('utf-8')
    (rac / PREUVES['recuperation'][0] / PREUVES['recuperation'][1]).write_bytes(raw)
    if not ok:
        return _resultat('echec', 'Le brouillon n’a pas été retrouvé intact après la fermeture.', PREUVES['recuperation'], raw)
    detail = 'Brouillon enregistré, base fermée puis rouverte : brouillon retrouvé intact.'
    if reel:
        detail += ' Vérifié aussi après une vraie fermeture du logiciel.'
    else:
        detail += ' Pour le vérifier après une vraie fermeture, quittez puis rouvrez le logiciel et refaites cette étape.'
    return _resultat('reussi', detail, PREUVES['recuperation'], raw, apres_redemarrage=reel)


FONCTIONS = {'connexion': lambda rac, cfg: etape_connexion(rac), 'document': etape_document, 'pdf': lambda rac, cfg: etape_pdf(rac),
             'courriel': lambda rac, cfg: etape_courriel(rac), 'recuperation': lambda rac, cfg: etape_recuperation(rac)}


def _executer(rac, nom, cfg):
    try:
        return FONCTIONS[nom](rac, cfg)
    except Stop as ex:
        return _resultat('echec', 'Étape interrompue : %s.' % str(ex).split(':')[0])
    except (OSError, ValueError, sqlite3.Error) as ex:
        return _resultat('echec', 'Étape interrompue : %s.' % type(ex).__name__)


# ================================================================================================ actions
def _admin(role):
    if role != 'administrateur':
        raise Stop('role_insuffisant')


def _cfg_lecture(desk):
    """Copie en lecture des réglages utiles au lecteur de documents (aucune écriture dans la configuration du cabinet)."""
    return {k: v for k, v in desk.c.items() if k.startswith('max_')}


def lancer(desk, owner, role):
    _admin(role)
    rac = _garde(racine(desk), desk)
    preparer(rac)
    etat = lire_etat(rac)
    etat.update({'actif': True, 'cree_le': etat.get('cree_le') or _now(), 'lance_le': _now(), 'par': str(owner)[:120]})
    etapes = etat.setdefault('etapes', {})
    cfg = _cfg_lecture(desk)
    for nom, _lib in ETAPES:
        etapes[nom] = _executer(rac, nom, cfg)
    _ecrire_etat(rac, etat)
    desk.audit('essai56118_lance', {'par': str(owner)[:80], 'etats': {k: v['etat'] for k, v in etapes.items()}})
    n = sum(1 for v in etapes.values() if v['etat'] == 'reussi')
    return {'ok': True, 'etapes': etapes, 'message': 'Essai terminé : %d étape(s) réussie(s) sur 5. Chaque étape a sa preuve à ouvrir.' % n}


def refaire(desk, owner, role, nom):
    _admin(role)
    if nom not in dict(ETAPES):
        raise Stop('essai_etape_inconnue')
    rac = _garde(racine(desk), desk)
    preparer(rac)
    etat = lire_etat(rac)
    etat.update({'actif': True, 'cree_le': etat.get('cree_le') or _now()})
    etat.setdefault('etapes', {})[nom] = r = _executer(rac, nom, _cfg_lecture(desk))
    _ecrire_etat(rac, etat)
    return {'ok': True, 'etape': nom, 'resultat': r, 'message': 'Étape « %s » : %s.' % (dict(ETAPES)[nom], ETATS[r['etat']])}


def verifier_connexion(desk, owner, role):
    """Vérification d'une VRAIE connexion, séparée de l'essai : rien n'est envoyé (listes de modèles seulement), aucun crédit consommé ;
    un fournisseur externe n'est pas contacté."""
    _admin(role)
    out = []
    o = desk.c.get('ollama') if isinstance(desk.c.get('ollama'), dict) else {}
    if not o.get('url'):
        out.append({'cle': 'ollama', 'libelle': 'Ollama', 'etat': 'a_configurer', 'detail': 'Adresse d’Ollama non réglée.'})
    else:
        try:
            tags = HTTP(str(o['url']), local_only=True, timeout=5).json('GET', '/api/tags')
            n = len([m for m in (tags or {}).get('models') or [] if isinstance(m, dict)])
            out.append({'cle': 'ollama', 'libelle': 'Ollama', 'etat': 'reussi' if n else 'a_configurer',
                        'detail': ('%d modèle(s) installé(s) ; liste lue, aucun texte envoyé.' % n) if n else 'Ollama répond mais aucun modèle n’est installé.'})
        except Stop as ex:
            out.append({'cle': 'ollama', 'libelle': 'Ollama', 'etat': 'echec', 'detail': 'Ollama ne répond pas (%s).' % str(ex).split(':')[0]})
    try:
        from . import moteur56118
        f = moteur56118.fournisseur(desk.c)
        if f:
            try:
                noms = moteur56118.lister_modeles(f, moteur56118.client(f, 5))
                out.append({'cle': 'moteur_local', 'libelle': 'Moteur local compatible OpenAI', 'etat': 'reussi' if noms else 'a_configurer',
                            'detail': '%d modèle(s) ; liste lue, aucun texte envoyé.' % len(noms)})
            except Stop as ex:
                out.append({'cle': 'moteur_local', 'libelle': 'Moteur local compatible OpenAI', 'etat': 'echec',
                            'detail': 'Le moteur local ne répond pas (%s).' % str(ex).split(':')[0]})
    except ImportError:
        pass
    try:
        from .ai_gateway import provider_registry
        for pid, p in sorted(provider_registry(desk.c).items()):
            if pid == 'ollama' or p.get('type') in ('ollama', 'openai_local') or not p.get('enabled'):
                continue
            cle = bool(p.get('secret_file') and Path(str(p['secret_file'])).is_file())
            out.append({'cle': pid, 'libelle': pid, 'etat': 'configuree' if cle else 'a_configurer',
                        'detail': 'Clé enregistrée ; service externe non contacté (aucun envoi, aucun crédit).' if cle else 'Clé absente.'})
    except Exception:   # noqa: BLE001 — registre illisible : seules les connexions locales sont dites
        pass
    rac = racine(desk)
    if (rac / 'etat.json').is_file():
        etat = lire_etat(rac)
        etat['verification'] = {'le': _now(), 'resultats': out}
        _ecrire_etat(rac, etat)
    ok = [x for x in out if x['etat'] == 'reussi']
    return {'ok': True, 'resultats': out,
            'message': ('Vraie connexion vérifiée : %s. Rien n’a été envoyé.' % ', '.join(x['libelle'] for x in ok)) if ok else
                       'Aucune connexion d’IA locale ne répond : voir le détail. Rien n’a été envoyé.'}


def quitter(desk, owner, role):
    _admin(role)
    rac = racine(desk)
    if (rac / 'etat.json').is_file():
        etat = lire_etat(rac)
        etat['actif'] = False
        etat['quitte_le'] = _now()
        _ecrire_etat(rac, etat)
    desk.audit('essai56118_quitte', {'par': str(owner)[:80]})
    return {'ok': True, 'goto': '?', 'message': 'Essai quitté : vous retrouvez l’état réel du cabinet, que l’essai n’a pas modifié. L’espace d’essai est conservé.'}


def retirer(desk, owner, role):
    """Retrait de l'espace d'essai, sur clic de l'administrateur après confirmation (jamais automatique)."""
    _admin(role)
    rac = racine(desk)
    if not rac.exists():
        raise Stop('essai_absent')
    rac = _garde(rac, desk)
    shutil.rmtree(rac)
    desk.audit('essai56118_retire', {'par': str(owner)[:80]})
    return {'ok': True, 'goto': '?', 'message': 'Espace d’essai retiré. Les dossiers réels n’ont pas été touchés.'}


def preuve(desk, role, nom):
    _admin(role)
    if nom not in PREUVES:
        raise Stop('essai_etape_inconnue')
    rac = racine(desk)
    r = (lire_etat(rac).get('etapes') or {}).get(nom) or {}
    sous, fichier = PREUVES[nom]
    p = rac / sous / fichier
    if not r.get('sha256') or not p.is_file():
        raise Stop('essai_preuve_absente')
    raw = p.read_bytes()
    if _sha(raw) != r['sha256']:
        raise Stop('essai_preuve_absente')
    return fichier, raw, TYPES[p.suffix]


# ================================================================================================ prérequis (sans réseau)
def prerequis(desk):
    out = []

    def ajouter(cle, libelle, etat, detail, explication):
        out.append({'cle': cle, 'libelle': libelle, 'etat': etat, 'detail': detail, 'explication': explication})
    try:
        from .documents56110 import executable as _docker
        docker = _docker()
    except Exception:   # noqa: BLE001
        docker = None
    ajouter('docker', 'Docker', 'detecte' if docker else 'absent', 'Client Docker trouvé.' if docker else 'Client Docker introuvable.',
            'Sert à Open WebUI et à certains services facultatifs (voix, Docassemble) ; inutile pour l’essai.')
    try:
        from .conversations56112 import adresse as _owui
        owui = _owui(desk)
    except Exception:   # noqa: BLE001
        owui = ''
    ajouter('openwebui', 'Open WebUI', 'a_verifier' if owui else 'absent', 'Adresse réglée.' if owui else 'Aucune adresse réglée.',
            'Interface de conversation facultative ; se règle dans Paramètres › Open WebUI.')
    editeurs = []
    try:
        from .office440 import settings as _office
        if _office(desk).get('enabled'):
            editeurs.append('OnlyOffice / Euro-Office')
    except Exception:   # noqa: BLE001
        pass
    if _libreoffice():
        editeurs.append('LibreOffice')
    if os.name == 'nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe'):
                editeurs.append('Microsoft Word')
        except OSError:
            pass
    ajouter('editeurs', 'Éditeurs de documents', 'detecte' if editeurs else 'absent', ', '.join(editeurs) if editeurs else 'Aucun éditeur détecté.',
            'Ouvrent et modifient les documents Word produits ; l’étape 2 lit le document sans éditeur.')
    o = desk.c.get('ollama') if isinstance(desk.c.get('ollama'), dict) else {}
    moteur = ''
    try:
        from .moteur56118 import etat_installation
        moteur = etat_installation(desk)
    except Exception:   # noqa: BLE001
        pass
    if o.get('url') or moteur in ('regle', 'actif'):
        detail = ' · '.join(x for x in (('Ollama : %s' % o['url']) if o.get('url') else '',
                                        {'regle': 'Moteur local : réglé', 'actif': 'Moteur local : actif'}.get(moteur, '')) if x)
        ajouter('ia_locale', 'Ollama ou moteur local', 'a_verifier', detail, 'IA locale du cabinet ; « Vérifier ma vraie connexion » la contrôle sans rien envoyer.')
    else:
        ajouter('ia_locale', 'Ollama ou moteur local', 'absent', 'Aucune IA locale réglée.', 'Se règle dans Paramètres › IA (Configurer l’IA locale ou moteur local).')
    lo = _libreoffice()
    ajouter('libreoffice', 'LibreOffice', 'detecte' if lo else 'absent', 'Trouvé.' if lo else 'Introuvable.',
            'Produit les PDF (étape 3) et les conversions Word, ODT et RTF.')
    try:
        from .pandoc56118 import disponible
        pandoc = bool(disponible(desk))
    except Exception:   # noqa: BLE001
        pandoc = False
    ajouter('pandoc', 'Pandoc', 'detecte' if pandoc else 'absent', 'Installé.' if pandoc else 'Non installé.',
            'Conversions Markdown, HTML et Word (Paramètres › Documents et procédure › Conversions) ; facultatif.')
    return out


# ================================================================================================ affichage (guide de démarrage)
def carte_html(prefix):
    return ('<section class="ax-card e118-carte" id="essai56118-carte"><h2>Essayer avec un dossier fictif</h2>'
            '<p>Un client fictif, un dossier fictif et des services simulés, dans un espace de données séparé : rien ne touche les dossiers réels '
            'du cabinet et rien n’est envoyé. Cinq étapes, chacune avec sa preuve.</p>'
            '<p><a class="ax-btn" href="%s">Essayer avec un dossier fictif</a></p></section>') % e(prefix + '/guide-installation?essai=1', quote=True)


_BOUTONS = {'libreoffice': ('/parametres?rubrique=documents', 'Conversions et LibreOffice'), 'diagnostic': ('/diagnostic', 'Diagnostic')}


def _etape_html(prefix, i, nom, libelle, r):
    etat = r.get('etat') or 'a_faire'
    preuve_lien = ''
    if r.get('preuve'):
        preuve_lien = '<a class="ax-btn ghost m5-mini" href="%s" target="_blank" rel="noopener" data-e118-preuve="%s">Ouvrir la preuve</a>' % (
            e('%s/api440/%spreuve?etape=%s' % (prefix, PREFIXE, nom), quote=True), nom)
    utile = ''
    action = r.get('action') or ('diagnostic' if etat == 'echec' and nom == 'connexion' else '')
    if action in _BOUTONS:
        utile = '<a class="ax-btn ghost m5-mini" href="%s">%s</a>' % (e(prefix + _BOUTONS[action][0], quote=True), e(_BOUTONS[action][1]))
    refaire_lib = 'Vérifier après fermeture' if nom == 'recuperation' and etat == 'reussi' and not r.get('apres_redemarrage') else (
        'Lancer cette étape' if etat == 'a_faire' else 'Refaire l’étape')
    form = ('<form class="m5-form m5-inline" data-api="%setape" data-reload="1"><input type="hidden" name="etape" value="%s">'
            '<button class="ax-btn ghost m5-mini" type="submit">%s</button></form>') % (PREFIXE, nom, e(refaire_lib))
    return ('<li class="e118-etape" data-e118-etape="%s" data-e118-etat="%s"><div class="e118-tete"><span class="e118-num">%d</span>'
            '<strong>%s</strong><span class="e118-badge e118-%s">%s</span></div><p class="e118-detail">%s</p><div class="e118-actions">%s%s%s</div></li>') % (
        nom, etat, i, e(libelle), etat, e(ETATS[etat]), e(r.get('detail') or 'Cette étape n’a pas encore été lancée.'), preuve_lien, utile, form)


def ecran_html(desk, prefix, role):
    """Écran de l'essai, dans le guide de démarrage. Lecture seule (aucune écriture, aucun réseau)."""
    rac = racine(desk)
    etat = lire_etat(rac)
    etapes = etat.get('etapes') or {}
    try:
        from .pause5629 import PAUSE_IA
        pause = bool(desk.settings(PAUSE_IA, False))
    except Exception:   # noqa: BLE001
        pause = False
    tete = ('<div class="e118-bandeau" role="status"><strong>Mode essai</strong> <span>Dossier fictif DOS-001 · client fictif M. DURAND</span> '
            '<span class="ax-muted">Espace séparé : <code>%s</code></span>'
            '<form class="m5-form m5-inline" data-api="%squitter" data-reload="1"><button class="ax-btn ghost" type="submit">Quitter l’essai</button></form></div>') % (
        e(NOM_ESPACE), PREFIXE)
    pause_html = ('<p class="e118-pause">%s</p>' % e('L’IA est en pause : l’essai reste disponible, aucun modèle n’est appelé.')) if pause else ''
    lancer_html = ('<form class="m5-form m5-inline e118-lancer" data-api="%slancer" data-reload="1"><button class="ax-btn" type="submit">%s</button></form>'
                   '<p class="ax-muted">%s</p>') % (PREFIXE, e('Relancer les cinq étapes' if etapes else 'Lancer l’essai'),
                                                   e('Services simulés : aucune donnée ne sort du poste, aucun crédit n’est consommé, aucun modèle n’est appelé.'))
    liste = ''.join(_etape_html(prefix, i, nom, lib, etapes.get(nom) or {}) for i, (nom, lib) in enumerate(ETAPES, 1))
    verif = etat.get('verification') or {}
    lignes_v = ''.join('<li data-e118-connexion="%s" data-e118-etat="%s"><strong>%s</strong> <span class="e118-badge e118-%s">%s</span> <span>%s</span></li>' % (
        e(x['cle'], quote=True), x['etat'], e(x['libelle']), 'reussi' if x['etat'] == 'reussi' else ('echec' if x['etat'] == 'echec' else 'a_configurer'),
        e(ETATS_CONNEXION.get(x['etat'], x['etat'])), e(x['detail'])) for x in verif.get('resultats') or [])
    verif_html = ('<section class="e118-verif" id="essai56118-verification"><h3>Vérifier ma vraie connexion</h3>'
                  '<p>%s</p><form class="m5-form m5-inline" data-api="%sverifier_connexion" data-reload="1"><button class="ax-btn ghost" type="submit">'
                  'Vérifier ma vraie connexion</button></form>%s</section>') % (
        e('Séparée de l’essai : la liste des modèles d’Ollama et du moteur local est lue, rien n’est envoyé et aucun crédit n’est consommé. '
          'Un fournisseur externe n’est pas contacté : sa clé est seulement constatée.'), PREFIXE,
        ('<ul class="e118-liste">%s</ul><p class="ax-muted">%s</p>' % (lignes_v, e('Vérifié le %s' % str(verif.get('le') or '')[:16].replace('T', ' ')))) if lignes_v else '')
    pre = ''.join('<tr data-e118-prerequis="%s"><th scope="row">%s</th><td><span class="e118-badge e118-%s">%s</span></td><td>%s</td><td>%s</td></tr>' % (
        e(x['cle'], quote=True), e(x['libelle']), 'reussi' if x['etat'] == 'detecte' else ('a_configurer' if x['etat'] == 'a_verifier' else 'absent'),
        e(ETATS_PREREQUIS[x['etat']]), e(x['detail']), e(x['explication'])) for x in prerequis(desk))
    pre_html = ('<section class="e118-prerequis" id="essai56118-prerequis"><h3>Prérequis détectés</h3><div class="table"><table class="vf-table e118-table">'
                '<thead><tr><th scope="col">Élément</th><th scope="col">État</th><th scope="col">Détail</th><th scope="col">À quoi il sert</th></tr></thead>'
                '<tbody>%s</tbody></table></div></section>') % pre
    retrait = ''
    if role == 'administrateur' and rac.exists():
        retrait = ('<form class="m5-form m5-inline e118-retirer" data-api="%sretirer" data-reload="1" data-confirm="%s"><button class="ax-btn ghost danger" '
                   'type="submit">Retirer l’espace d’essai</button></form><p class="ax-muted">%s</p>') % (
            PREFIXE, e('Retirer l’espace d’essai et ses preuves ? Les dossiers réels ne sont pas touchés.', quote=True),
            e('L’espace d’essai n’est jamais supprimé automatiquement.'))
    return ('<div class="e118" id="essai56118"><h1>Essayer avec un dossier fictif</h1>%s%s<p>%s</p>%s<ol class="e118-etapes">%s</ol>%s%s%s'
            '<p><a href="%s">Retour au guide de démarrage</a></p></div>') % (
        tete, pause_html, e('Cinq étapes vérifient la chaîne complète sur un dossier fictif. Chacune donne un état, un bouton utile et une preuve à ouvrir.'),
        lancer_html, liste, verif_html, pre_html, retrait, e(prefix + '/guide-installation', quote=True))


# ================================================================================================ routes m56118/essai/
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'requete_trop_longue': '413 Payload Too Large', 'essai_preuve_absente': '404 Not Found', 'essai_absent': '404 Not Found'}


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return reste in LECTURES and role == 'administrateur'
    return method == 'POST' and reste in ECRITURES and role == 'administrateur'


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if reste not in LECTURES + ECRITURES:
            raise Stop('introuvable')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant' if method == 'POST' else 'introuvable')
        if method in ('GET', 'HEAD'):
            if reste == 'preuve':
                fichier, raw, genre = preuve(desk, role, str((args or {}).get('etape') or ''))
                dispo = 'inline' if genre.startswith(('application/pdf', 'text/plain', 'application/json')) else 'attachment'
                return {'status': '200 OK', 'kind': genre, 'body': raw, 'headers': [
                    ('Cache-Control', 'private, no-store'), ('X-Content-Type-Options', 'nosniff'),
                    ('Content-Disposition', '%s; filename="%s"' % (dispo, fichier))]}
            rac = racine(desk)
            return _json({'etat': lire_etat(rac), 'prerequis': prerequis(desk)})
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        d = check_post(env, auth)
        if reste == 'lancer':
            return _json(lancer(desk, owner, role))
        if reste == 'etape':
            return _json(refaire(desk, owner, role, str(d.get('etape') or '')))
        if reste == 'verifier_connexion':
            return _json(verifier_connexion(desk, owner, role))
        if reste == 'quitter':
            return _json(quitter(desk, owner, role))
        return _json(retirer(desk, owner, role))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))
