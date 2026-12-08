"""5.6.118 (lot P2) : archives ZIP ajoutées aux fichiers à analyser (assistant, missions, courriels reçus, dépôt dans un dossier).

Une archive reçue n'est JAMAIS ignorée ni lue à moitié en silence :
- contrôle par ``fichiers56103.analyser_zip`` AVANT toute écriture (chemins sortants, liens symboliques, entrées chiffrées, doublons de noms,
  nombre d'entrées, taille décompressée, taux de compression) ; une archive imbriquée est contrôlée de la même façon, sur DEUX niveaux au
  plus (l'archive reçue, puis une archive qu'elle contient ; plus profond : listée, non ouverte), avec des limites GLOBALES (entrées et
  taille décompressée cumulées sur tous les niveaux) ;
- extraction dans un NOUVEAU dossier voisin (création exclusive, rien n'est remplacé) : à côté de l'archive pour un dépôt dans un dossier
  (explorateur), dans ``<dossier d'état>/archives56118/<identifiant>/`` pour une pièce de l'assistant ou d'une mission ; un courriel reçu
  est lu en mémoire (la pièce reste dans le courriel) ;
- chaque fichier est lu en texte par MarkItDown quand il est installé (Word, PowerPoint, Excel, HTML, Outlook .msg…), à défaut par les
  lecteurs existants (``documents.extract`` : pypdf, pypdfium2, Word, ODT, Excel, .eml ; images et PDF scannés par la reconnaissance de
  caractères locale) ; doublons reconnus par empreinte sha256 ; aucun programme ni macro n'est lancé (programmes et documents à macros
  listés, jamais ouverts) ;
- chaque fichier garde son origine (« archive X › dossier › fichier ») ; ce qui n'a pas pu être lu est listé avec son motif ;
- le texte lu passe par le bouclier contre les pièces piégées (``bouclier5659`` : caractères cachés retirés, instructions repérées et
  signalées « à vérifier ») ; il rejoint les pièces de la mission ou de la conversation comme toute pièce : pseudonymisé avant un modèle
  externe et protégé par les mêmes garde-fous lors de l'appel au modèle.

Travail de fond : ``BEGIN IMMEDIATE`` → ``desk.enqueue('archive56118', …, transactional=True, origin='user')`` → commit → ``notify_queued`` ;
l'assistant attend au plus quelques secondes la fin du travail avant de rendre la pièce (sinon : « en cours d'analyse »).
"""
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import threading
import time
import uuid
import zipfile

from .common import Stop
from . import fichiers56103 as F

SERVICE = 'archives56118'
JOB = 'archive56118'
NIVEAUX_MAX = 2                     # l'archive reçue (1) et une archive qu'elle contient (2) ; plus profond : listée, non ouverte
ENTREES_TOTAL_MAX = 2 * F.ZIP_ENTREES_MAX
TOTAL_MAX = F.ZIP_TOTAL_MAX         # taille décompressée cumulée sur tous les niveaux
TEXTE_FICHIER_MAX = 2_000_000
TEXTE_PIECE_MAX = 2_000_000         # même plafond qu'une pièce de l'assistant (``improvements36``)
ATTENTE = 20.0                      # secondes d'attente de l'assistant avant de rendre « en cours d'analyse »
PROGRAMMES = {'.exe', '.dll', '.bat', '.cmd', '.com', '.scr', '.msi', '.msp', '.ps1', '.psm1', '.vbs', '.vbe', '.js', '.jse', '.mjs', '.wsf', '.wsh',
              '.hta', '.jar', '.lnk', '.sh', '.bash', '.app', '.apk', '.reg', '.cpl', '.pif', '.py', '.pyw', '.pyc', '.so', '.dylib', '.sys', '.drv',
              '.ocx', '.gadget', '.inf', '.iso', '.img', '.dmg', '.pkg', '.deb', '.rpm', '.appx', '.msix', '.xll', '.xlam', '.ppam', '.chm', '.url'}
MACROS = {'.docm', '.dotm', '.xlsm', '.xltm', '.xlsb', '.pptm', '.potm', '.ppsm', '.sldm'}
IMAGES = {'.png', '.jpg', '.jpeg', '.tif', '.tiff'}
MARKITDOWN = {'.docx', '.pptx', '.xlsx', '.html', '.htm', '.msg', '.pdf', '.epub', '.ipynb'}
TEXTES = {'.txt', '.md', '.csv', '.json', '.xml', '.log'}
ETATS = {'lu': 'Lu', 'doublon': 'Doublon', 'illisible': 'Non lu', 'archive': 'Archive ouverte'}
ETATS_FIN = ('fait', 'partiel', 'refuse', 'echec')
MOTIFS = {'programme_jamais_lance': 'programme : jamais lancé ni ouvert', 'document_a_macros_non_ouvert': 'document à macros : jamais ouvert',
          'format_non_lu': 'format non pris en charge', 'aucun_texte_lisible': 'aucun texte lisible',
          'archive_imbriquee_trop_profonde': 'archive imbriquée au-delà de deux niveaux : non ouverte',
          'limite_entrees_globale': 'au-delà de la limite d’entrées de l’ensemble des archives',
          'limite_taille_globale': 'au-delà de la limite de taille décompressée de l’ensemble des archives',
          'ocr_indisponible': 'image ou PDF scanné : reconnaissance de caractères non installée',
          'texte_non_joint_limite': 'lu, mais au-delà de la limite de texte d’une pièce (2 000 000 caractères)'}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS archives56118(id TEXT PRIMARY KEY, acteur TEXT NOT NULL, role TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL,
  origine TEXT NOT NULL, dossier TEXT NOT NULL DEFAULT '', portee TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '{}', nom TEXT NOT NULL,
  sha256 TEXT NOT NULL DEFAULT '', taille INTEGER NOT NULL DEFAULT 0, etat TEXT NOT NULL DEFAULT 'en_file', motif TEXT NOT NULL DEFAULT '',
  destination TEXT NOT NULL DEFAULT '', piece TEXT NOT NULL DEFAULT '', resume TEXT NOT NULL DEFAULT '{}', job INTEGER, cree_le TEXT NOT NULL,
  maj_le TEXT NOT NULL, UNIQUE(acteur, cle));
CREATE INDEX IF NOT EXISTS archives56118_p ON archives56118(piece);
CREATE TABLE IF NOT EXISTS archives56118_fichiers(archive TEXT NOT NULL, rang INTEGER NOT NULL, dossier TEXT NOT NULL DEFAULT '',
  origine TEXT NOT NULL, chemin TEXT NOT NULL DEFAULT '', nom TEXT NOT NULL, taille INTEGER NOT NULL DEFAULT 0, sha256 TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '', lecteur TEXT NOT NULL DEFAULT '', caracteres INTEGER NOT NULL DEFAULT 0,
  alerte TEXT NOT NULL DEFAULT '', PRIMARY KEY(archive, rang));
'''
EXPORT = (('documents', 'archives_zip_analysees', 'archives56118', 'desk.sqlite3', 'dossier'),
          ('documents', 'fichiers_des_archives_zip', 'archives56118_fichiers', 'desk.sqlite3', 'dossier'))
_PRET = set()
_MD = {'instance': None}
_VERROU_MD = threading.Lock()


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')), id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte (id) : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


def motif_lisible(code):
    code = str(code or '')
    if code.startswith('archive_refusee:'):
        from .fichiers_web56103 import ARCHIVE
        raison = code.split(':', 1)[1]
        return 'archive refusée : %s' % ARCHIVE.get(raison, raison.replace('_', ' '))
    return MOTIFS.get(code) or code.replace('_', ' ')


# ------------------------------------------------------------------------------------------------ lecture d'un fichier
def markitdown_present():
    import importlib.util
    try:
        return importlib.util.find_spec('markitdown') is not None
    except (ImportError, ValueError):
        return False


def _markitdown(raw, ext):
    """Texte par MarkItDown (dépendance installée, aucune extension tierce chargée, aucune adresse suivie) ; '' en cas d'échec."""
    with _VERROU_MD:
        if _MD['instance'] is None:
            from markitdown import MarkItDown
            _MD['instance'] = MarkItDown(enable_plugins=False)
        md = _MD['instance']
        from markitdown import StreamInfo
        res = md.convert_stream(io.BytesIO(raw), stream_info=StreamInfo(extension=ext))
    return str(getattr(res, 'markdown', None) or getattr(res, 'text_content', '') or '')


def lire_fichier(raw, nom):
    """(texte, lecteur) d'un fichier extrait ; ``Stop(motif)`` s'il n'est pas lu. Rien n'est exécuté."""
    ext = PurePosixPath(str(nom)).suffix.lower()
    if ext in PROGRAMMES:
        raise Stop('programme_jamais_lance')
    if ext in MACROS:
        raise Stop('document_a_macros_non_ouvert')
    texte, lecteur = '', ''
    if ext in MARKITDOWN and markitdown_present():
        try:
            texte, lecteur = _markitdown(raw, ext), 'markitdown'
        except Exception:   # noqa: BLE001 — format non couvert par les extras installés, document abîmé : lecteurs existants
            texte = ''
    if not texte.strip():
        from .documents import SUPPORTED, extract
        if ext in SUPPORTED:
            try:
                t = extract(raw, 'piece' + ext, {'max_file_bytes': TOTAL_MAX, 'max_document_chars': TEXTE_FICHIER_MAX, 'ocr': True})
            except Stop as ex:
                code = str(ex).split(':')[0]
                raise Stop('ocr_indisponible' if ('ocr' in code or 'scan' in code) else code) from None
            texte = t if isinstance(t, str) else t.get('text', '')
            lecteur = 'ocr' if ext in IMAGES else 'lecteur_existant'
        elif ext in ('.html', '.htm'):
            from .conversion56118 import _texte_html
            texte, lecteur = _texte_html(raw), 'lecteur_existant'
        elif ext == '.rtf':
            from .conversion56118 import _texte_rtf
            texte, lecteur = _texte_rtf(raw), 'lecteur_existant'
        elif ext in TEXTES:
            try:
                texte = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                texte = raw.decode('cp1252', errors='replace')
            lecteur = 'lecteur_existant'
        else:
            raise Stop('format_non_lu')
    texte = str(texte or '')
    if not texte.strip():
        raise Stop('aucun_texte_lisible')
    return texte[:TEXTE_FICHIER_MAX], lecteur


# ------------------------------------------------------------------------------------------------ parcours d'une archive
class Parcours:
    """Parcours borné d'une archive et de ses archives imbriquées. ``ecrire(parties, octets)`` (facultatif) écrit chaque fichier dans la
    destination et rend son chemin ; ``verifier()`` (facultatif) relit la pause entre deux fichiers."""

    def __init__(self, nom, ecrire=None, verifier=None, connus=None):
        self.nom, self.ecrire, self.verifier = PurePosixPath(str(nom)).name, ecrire, verifier
        self.fichiers, self.vus, self.entrees, self.total, self.archives = [], dict(connus or {}), 0, 0, 0
        self.arret = ''

    def _noter(self, **x):
        x.setdefault('texte', '')
        x.setdefault('lecteur', '')
        x.setdefault('alerte', '')
        x.setdefault('chemin', '')
        x.setdefault('motif', '')
        self.fichiers.append(x)
        return x

    def lancer(self, raw):
        zf, membres = F.analyser_zip(raw)          # archive reçue : un refus arrête tout, rien n'est écrit
        self._archive(zf, membres, [self.nom], [], 1)
        return self

    def _archive(self, zf, membres, origine, prefixe, niveau):
        for rel, info, dossier in membres:
            if dossier:
                continue
            parties = rel.split('/')
            orig = ' › '.join(origine + parties)
            if self.arret:
                self._noter(origine=orig, nom=parties[-1], taille=info.file_size, sha256='', etat='illisible', motif=self.arret)
                continue
            if self.verifier:
                self.verifier()
            self.entrees += 1
            if self.entrees > ENTREES_TOTAL_MAX:
                self.arret = 'limite_entrees_globale'
                self._noter(origine=orig, nom=parties[-1], taille=info.file_size, sha256='', etat='illisible', motif=self.arret)
                continue
            if self.total + info.file_size > TOTAL_MAX:
                self.arret = 'limite_taille_globale'
                self._noter(origine=orig, nom=parties[-1], taille=info.file_size, sha256='', etat='illisible', motif=self.arret)
                continue
            with zf.open(info) as f:
                data = f.read(info.file_size + 1)
            if len(data) != info.file_size:
                raise Stop('archive_refusee:taille_annoncee_fausse')
            self.total += len(data)
            sha = hashlib.sha256(data).hexdigest()
            chemin = self.ecrire(prefixe + parties, data) if self.ecrire else ''
            if sha in self.vus:
                self._noter(origine=orig, nom=parties[-1], taille=len(data), sha256=sha, etat='doublon', chemin=chemin,
                            motif='même contenu que « %s »' % self.vus[sha])
                continue
            self.vus[sha] = orig
            if PurePosixPath(parties[-1]).suffix.lower() == '.zip':
                self.archives += 1
                if niveau >= NIVEAUX_MAX:
                    self._noter(origine=orig, nom=parties[-1], taille=len(data), sha256=sha, etat='illisible', chemin=chemin,
                                motif='archive_imbriquee_trop_profonde')
                    continue
                try:
                    zf2, membres2 = F.analyser_zip(data)   # mêmes contrôles à chaque niveau
                except Stop as ex:
                    self._noter(origine=orig, nom=parties[-1], taille=len(data), sha256=sha, etat='illisible', chemin=chemin, motif=str(ex))
                    continue
                self._noter(origine=orig, nom=parties[-1], taille=len(data), sha256=sha, etat='archive', chemin=chemin,
                            motif='%d entrée(s)' % len([m for m in membres2 if not m[2]]))
                stem = PurePosixPath(parties[-1]).stem.strip() or 'Archive'
                self._archive(zf2, membres2, origine + parties, prefixe + parties[:-1] + ['%s (contenu)' % stem], niveau + 1)
                continue
            try:
                texte, lecteur = lire_fichier(data, parties[-1])
            except Stop as ex:
                self._noter(origine=orig, nom=parties[-1], taille=len(data), sha256=sha, etat='illisible', chemin=chemin, motif=str(ex).split(':')[0]
                            if not str(ex).startswith('archive_refusee:') else str(ex))
                continue
            from . import bouclier5659
            propre = bouclier5659.clean(texte)[0]
            alerte = bouclier5659.inspect(texte, orig)['level']
            self._noter(origine=orig, nom=parties[-1], taille=len(data), sha256=sha, etat='lu', chemin=chemin, texte=propre, lecteur=lecteur,
                        alerte=alerte if alerte in ('moyen', 'eleve') else '')

    def resume(self):
        compte = {k: sum(1 for f in self.fichiers if f['etat'] == k) for k in ETATS}
        return {'lus': compte['lu'], 'doublons': compte['doublon'], 'illisibles': compte['illisible'], 'archives': compte['archive'],
                'alertes': sum(1 for f in self.fichiers if f['alerte']), 'entrees': self.entrees, 'octets': self.total, 'arret': self.arret}


def lire_en_memoire(raw, nom, connus=None):
    """Archive lue sans rien écrire (pièce d'un courriel reçu) ; ``Stop('archive_refusee:…')`` si l'archive reçue est refusée."""
    return Parcours(nom, connus=connus).lancer(raw)


def sources_courriel(raw, nom, index, places, plafond, modifie=''):
    """Pièce ZIP d'un courriel reçu (``boite5625.attachment_report``) : (sources, lues, non lues). Chaque fichier lu devient une source
    « pièce jointe » nommée par son origine ; ce qui n'est pas lu (ou dépasse la limite de pièces lues) est listé avec son motif."""
    try:
        p = lire_en_memoire(raw, nom)
    except Stop as ex:
        return [], [], [{'nom': nom, 'motif': motif_lisible(str(ex)), 'code': str(ex).split(':')[0]}]
    sources, lues, non_lues = [], [], []
    for k, f in enumerate(p.fichiers, 1):
        if f['etat'] == 'lu':
            if len(sources) >= max(0, places):
                non_lues.append({'nom': f['origine'], 'motif': 'au-delà de la limite de pièces lues', 'code': 'limite_pieces'})
                continue
            sid = 'piece-jointe-%d-%d' % (index + 1, k)
            sources.append({'id': sid, 'kind': 'email_attachment', 'path': f['origine'], 'filename': f['nom'], 'title': f['origine'],
                            'excerpt': f['texte'][:plafond], 'partial': len(f['texte']) > plafond, 'modified': modifie})
            lues.append({'nom': f['origine'], 'source_id': sid, 'partielle': len(f['texte']) > plafond})
        elif f['etat'] == 'illisible':
            non_lues.append({'nom': f['origine'], 'motif': motif_lisible(f['motif']), 'code': str(f['motif']).split(':')[0]})
        elif f['etat'] == 'doublon':
            non_lues.append({'nom': f['origine'], 'motif': 'doublon (%s)' % f['motif'], 'code': 'doublon'})
    return sources, lues, non_lues


def inventaire(nom, parcours):
    """Texte d'inventaire placé en tête des textes lus : ce qui a été lu, ce qui ne l'a pas été (et pourquoi)."""
    r = parcours.resume()
    lignes = ['[Archive « %s » : %d fichier%s lu%s, %d non lu%s, %d doublon%s%s]' % (
        nom, r['lus'], 's' if r['lus'] > 1 else '', 's' if r['lus'] > 1 else '', r['illisibles'], 's' if r['illisibles'] > 1 else '',
        r['doublons'], 's' if r['doublons'] > 1 else '', ', %d texte(s) à vérifier (instructions repérées)' % r['alertes'] if r['alertes'] else '')]
    for f in parcours.fichiers:
        if f['etat'] == 'illisible':
            lignes.append('- Non lu : %s (%s)' % (f['origine'], motif_lisible(f['motif'])))
        elif f['etat'] == 'doublon':
            lignes.append('- Doublon : %s (%s)' % (f['origine'], f['motif']))
    return '\n'.join(lignes)


# ------------------------------------------------------------------------------------------------ destinations
def _ecrire_local(racine):
    """Écrit sous ``racine`` (dossier neuf, propre à cette archive) : création exclusive, chemin résolu contenu dans la racine."""
    racine = Path(racine)

    def ecrire(parties, data):
        cible = racine.joinpath(*[F.nom_valide(p) for p in parties])
        if racine.resolve() not in cible.resolve().parents:
            raise Stop('archive_refusee:chemin_sortant')
        cible.parent.mkdir(parents=True, exist_ok=True)
        n, essai = 1, cible
        while True:
            try:
                with open(essai, 'xb') as out:
                    out.write(data)
                break
            except FileExistsError:
                n += 1
                essai = cible.with_name('%s (%d)%s' % (cible.stem, n, cible.suffix))
                if n > 50:
                    raise Stop('destination_occupee') from None
        return essai.relative_to(racine).as_posix()
    return ecrire


def _ecrire_source(desk, s, acteur, base):
    """Écrit sous ``base`` d'une source de l'explorateur : dossiers créés au besoin, fichiers créés EXCLUSIVEMENT (jamais de remplacement)."""
    crees = {base}

    def ecrire(parties, data):
        courant = base
        for p in parties[:-1]:
            courant = F._joindre(courant, F.nom_valide(p))
            if courant not in crees:
                F._effet(desk)
                try:
                    s.creer_dossier(courant)
                except Stop as ex:
                    if str(ex) != 'deja_existant':
                        raise
                crees.add(courant)
        cible = s.autoriser(F._joindre(courant, F.nom_valide(parties[-1])), acteur)
        F._effet(desk)
        s.ecrire(cible, data)
        return cible
    return ecrire


def _dossier_voisin(desk, s, acteur, chemin):
    parent, base = F._parent(chemin), PurePosixPath(F._nom(chemin)).stem.strip() or 'Archive'
    for n in range(1, 21):
        essai = s.autoriser(F._joindre(parent, F.nom_valide(base if n == 1 else '%s (%d)' % (base, n))), acteur)
        try:
            F._effet(desk)
            s.creer_dossier(essai)
            return essai
        except Stop as ex:
            if str(ex) != 'deja_existant':
                raise
    raise Stop('destination_occupee')


# ------------------------------------------------------------------------------------------------ demandes (mise en file)
def _mettre_en_file(desk, ident, args):
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        job_id = desk.enqueue(JOB, dict(args, id=ident), transactional=True, origin='user')
        desk.db.execute('UPDATE archives56118 SET job=?, maj_le=? WHERE id=?', (job_id, _maintenant(), ident))
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.notify_queued(job_id, {'archive': ident})
    return job_id


def _inserer(desk, acteur, role, cle, origine, nom, raw_sha, taille, dossier='', portee='', source=None, piece=''):
    ensure_schema(desk)
    ident = uuid.uuid4().hex
    quand = _maintenant()
    desk.db.execute('INSERT INTO archives56118(id,acteur,role,cle,origine,dossier,portee,source,nom,sha256,taille,etat,piece,cree_le,maj_le) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (ident, str(acteur)[:120], str(role)[:40], cle, origine, str(dossier or ''), portee,
                                                             json.dumps(source or {}, ensure_ascii=False), nom, raw_sha, taille, 'en_file', piece, quand, quand))
    desk.db.commit()
    return ident


def _dossier_de_chemin(desk, chemin):
    from .common import load_matters, under
    try:
        for m in load_matters(desk.c):
            if m.get('path') and under(chemin, m['path']):
                return str(m['id'])
    except (Stop, OSError, ValueError):
        pass
    return ''


def analyser_depot(desk, auth, acteur, ident, chemin, cle, sources_=None):
    """Explorateur (« Analyser l'archive ») : contrôle immédiat des droits et de l'archive, puis travail de fond."""
    acteur = F._acteur(acteur)
    s, chemin = F.ouvrir(desk, auth, acteur, ident, chemin, sources_)
    if not chemin.lower().endswith('.zip'):
        raise Stop('archive_zip_requise')
    cle = str(cle or '')
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', cle):
        raise Stop('cle_requise')
    ensure_schema(desk)
    deja = desk.db.execute('SELECT * FROM archives56118 WHERE acteur=? AND cle=?', (acteur[0], cle)).fetchone()
    if deja is not None:
        return vue(desk, deja)
    raw = s.lire(chemin, F.ZIP_ARCHIVE_MAX)
    F.analyser_zip(raw)                         # refus immédiat (rien n'est mis en file ni écrit)
    poste = s.ident == 'local'
    aid = _inserer(desk, acteur[0], acteur[1], cle, 'explorateur', F._nom(chemin), hashlib.sha256(raw).hexdigest(), len(raw),
                   dossier=_dossier_de_chemin(desk, chemin), source={'s': s.ident, 'p': chemin, 'poste': poste})
    _mettre_en_file(desk, aid, {})
    desk.audit('archives56118_demande', {'archive': aid, 'origine': 'explorateur', 'source': s.ident})
    return vue(desk, _ligne(desk, aid))


def recevoir_assistant(desk, raw, nom, matter='', key='', owner='cabinet', role=''):
    """Pièce ZIP envoyée à l'assistant ou à une mission : contrôle immédiat, copie dans un dossier propre à cette archive, travail de fond ;
    la pièce (un identifiant de l'assistant) porte l'inventaire et les textes lus avec leur origine. Rend la pièce prête, ou « en cours »."""
    from .workspace import chat_scope
    from .improvements36 import attachment_schema
    nom = PurePosixPath(str(nom or '').replace('\\', '/')).name
    if not nom or len(nom) > 150 or not nom.lower().endswith('.zip'):
        raise Stop('format_piece_assistant_invalide')
    F.analyser_zip(raw)
    scope, _, _ = chat_scope(desk.c, {'matter': matter, 'key': key})
    attachment_schema(desk)
    piece = secrets.token_hex(16)
    aid = _inserer(desk, owner, role, 'piece-' + piece, 'mission' if matter else 'assistant', nom, hashlib.sha256(raw).hexdigest(), len(raw),
                   dossier=matter, portee=scope, piece=piece)
    d = racine(desk) / aid
    d.mkdir(parents=True, exist_ok=False)
    with open(d / F.nom_valide(nom), 'xb') as out:
        out.write(raw)
    _mettre_en_file(desk, aid, {})
    desk.audit('archives56118_demande', {'archive': aid, 'origine': 'assistant', 'dossier': matter})
    fin = time.monotonic() + max(0.0, ATTENTE)
    row = _ligne(desk, aid)
    while row['etat'] not in ETATS_FIN and time.monotonic() < fin:
        time.sleep(0.4)
        row = _ligne(desk, aid)
    return reponse_piece(desk, row)


def reponse_piece(desk, row):
    r = json.loads(row['resume'] or '{}')
    base = {'attachment_id': row['piece'], 'name': row['nom'], 'archive': vue(desk, row, textes=False)}
    if row['etat'] in ('fait', 'partiel'):
        return {**base, 'partial': row['etat'] == 'partiel', 'extracted_characters': int(r.get('caracteres') or 0), 'parts': int(r.get('parties') or 1)}
    if row['etat'] in ('refuse', 'echec'):
        raise Stop(row['motif'] or 'archive_illisible')
    return {**base, 'partial': False, 'extracted_characters': 0, 'parts': 0, 'en_cours': True,
            'message': 'Archive en cours d’analyse : elle sera jointe à votre demande dès que ses fichiers auront été lus.'}


def racine(desk):
    return Path(desk.c['state_dir']) / 'archives56118'


def _ligne(desk, aid):
    row = desk.db.execute('SELECT * FROM archives56118 WHERE id=?', (str(aid),)).fetchone()
    if not row:
        raise Stop('archive_introuvable')
    return row


def etat_piece(desk, piece):
    """``improvements36.attachment_source`` : pièce ZIP encore en analyse → ``Stop('archive_en_cours_d_analyse')`` (sinon rien)."""
    try:
        ensure_schema(desk)
        row = desk.db.execute('SELECT etat, motif FROM archives56118 WHERE piece=?', (str(piece),)).fetchone()
    except Exception:   # noqa: BLE001
        return
    if row and row['etat'] not in ETATS_FIN:
        raise Stop('archive_en_cours_d_analyse')
    if row and row['etat'] in ('refuse', 'echec'):
        raise Stop(row['motif'] or 'archive_illisible')


# ------------------------------------------------------------------------------------------------ travail de fond
def _maj(desk, aid, **champs):
    champs['maj_le'] = _maintenant()
    desk.db.execute('UPDATE archives56118 SET %s WHERE id=?' % ', '.join(k + '=?' for k in champs), tuple(champs.values()) + (aid,))
    desk.db.commit()


def _enregistrer_fichiers(desk, aid, dossier, parcours):
    desk.db.execute('DELETE FROM archives56118_fichiers WHERE archive=?', (aid,))   # reprise du même travail : la liste est réécrite entière
    desk.db.executemany('INSERT INTO archives56118_fichiers(archive,rang,dossier,origine,chemin,nom,taille,sha256,etat,motif,lecteur,caracteres,alerte) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        [(aid, n, dossier, f['origine'][:1000], str(f['chemin'] or '')[:1000], f['nom'][:300], int(f['taille'] or 0), f['sha256'],
                          f['etat'], str(f['motif'] or '')[:300], f['lecteur'], len(f['texte'] or ''), f['alerte']) for n, f in enumerate(parcours.fichiers, 1)])
    desk.db.commit()


def _piece_assistant(desk, row, parcours):
    """Pièce de l'assistant : inventaire puis texte de chaque fichier lu, sous son origine ; plafond d'une pièce respecté (au-delà : dit)."""
    from .improvements36 import attachment_schema, split_document
    attachment_schema(desk)
    morceaux, taille = [inventaire(row['nom'], parcours)], 0
    for f in parcours.fichiers:
        if f['etat'] != 'lu':
            continue
        bloc = '\n\n=== Fichier : %s ===\n%s' % (f['origine'], f['texte'])
        if taille + len(bloc) > TEXTE_PIECE_MAX - len(morceaux[0]) - 2000:
            f['etat'], f['motif'] = 'illisible', 'texte_non_joint_limite'
            continue
        morceaux.append(bloc)
        taille += len(bloc)
    morceaux[0] = inventaire(row['nom'], parcours)   # inventaire relu : les fichiers écartés par la limite y figurent
    texte = '\n'.join(morceaux)
    parties = split_document(texte)
    sha_archive = row['sha256']
    desk.db.execute('DELETE FROM assistant_attachment_parts_v363 WHERE attachment_id=?', (row['piece'],))
    desk.db.execute('DELETE FROM assistant_attachment_meta_v363 WHERE attachment_id=?', (row['piece'],))
    desk.db.execute('DELETE FROM assistant_attachments_v360 WHERE id=?', (row['piece'],))
    desk.db.execute('INSERT INTO assistant_attachments_v360 VALUES(?,?,?,?,?,?,?)',
                    (row['piece'], row['portee'], row['nom'], sha_archive, texte[:12000], 0, desk.now()))
    desk.db.execute('INSERT INTO assistant_attachment_meta_v363 VALUES(?,?,?,?)',
                    (row['piece'], len(texte), len(parties), hashlib.sha256(texte.encode()).hexdigest()))
    desk.db.executemany('INSERT INTO assistant_attachment_parts_v363 VALUES(?,?,?,?,?,?)',
                        [(row['piece'], n, a, b, t, hashlib.sha256(t.encode()).hexdigest()) for n, (a, b, t) in enumerate(parties, 1)])
    desk.db.commit()
    return len(texte), len(parties)


def job(desk, args):
    """Travail « archive56118 » : extraction contrôlée dans un nouveau dossier, lecture de chaque fichier, inventaire, pièce ou liste."""
    from .pause5629 import checkpoint
    ensure_schema(desk)
    row = _ligne(desk, args.get('id'))
    if row['etat'] in ETATS_FIN:
        return {'archive': row['id'], 'etat': row['etat']}
    _maj(desk, row['id'], etat='en_cours')
    source = json.loads(row['source'] or '{}')
    acteur = (row['acteur'], row['role'] or 'assistant')
    try:
        if row['origine'] == 'explorateur':
            toutes = {}
            cfg = desk.c.get('nextcloud') or {}
            if source.get('s') == 'nextcloud' and (cfg.get('url') or cfg.get('local_path') or cfg.get('stockage_cloud') or cfg.get('webdav_url')):
                toutes['nextcloud'] = F.SourceNextcloud(desk)
            elif source.get('s') == 'local' and source.get('poste'):
                toutes['local'] = F.SourceLocale(desk)
            s, chemin = F.ouvrir(desk, None, acteur, source.get('s'), source.get('p'), toutes)   # droits relus au moment du travail
            raw = s.lire(chemin, F.ZIP_ARCHIVE_MAX)
            if hashlib.sha256(raw).hexdigest() != row['sha256']:
                raise Stop('archive_modifiee_depuis_la_demande')
            F.analyser_zip(raw)
            destination = row['destination'] or _dossier_voisin(desk, s, acteur, chemin)
            _maj(desk, row['id'], destination=destination)
            parcours = Parcours(row['nom'], ecrire=_ecrire_source(desk, s, acteur, destination), verifier=lambda: checkpoint(desk))
        else:
            d = racine(desk) / row['id']
            raw = (d / F.nom_valide(row['nom'])).read_bytes()
            if hashlib.sha256(raw).hexdigest() != row['sha256']:
                raise Stop('archive_modifiee_depuis_la_demande')
            stem = PurePosixPath(row['nom']).stem.strip() or 'Archive'
            dest = d / F.nom_valide(stem)
            n = 1
            while dest.exists():                                 # reprise après coupure : nouveau dossier, jamais un dossier rempli à moitié
                n += 1
                dest = d / F.nom_valide('%s (%d)' % (stem, n))
            dest.mkdir()
            _maj(desk, row['id'], destination=str(dest))
            connus = {}
            parcours = Parcours(row['nom'], ecrire=_ecrire_local(dest), verifier=lambda: checkpoint(desk), connus=connus)
        try:
            parcours.lancer(raw)
            arret = ''
        except Stop as ex:
            code = str(ex)
            if not code.startswith('archive_refusee:'):
                raise
            arret = code                     # entrée qui ment sur sa taille : arrêt, ce qui a été lu reste listé
        except (zipfile.BadZipFile, RuntimeError, OSError):
            arret = 'archive_refusee:archive_illisible'
        resume = parcours.resume()
        caracteres, parties = 0, 0
        if row['origine'] != 'explorateur':
            caracteres, parties = _piece_assistant(desk, row, parcours)
        _enregistrer_fichiers(desk, row['id'], row['dossier'], parcours)
        resume.update({'caracteres': caracteres, 'parties': parties, 'arret': arret or resume['arret']})
        etat = 'partiel' if (arret or resume['arret']) else 'fait'
        _maj(desk, row['id'], etat=etat, motif=arret, resume=json.dumps(resume, ensure_ascii=False))
        desk.audit('archives56118_analysee', {'archive': row['id'], 'origine': row['origine'], 'etat': etat, 'lus': resume['lus'],
                                              'illisibles': resume['illisibles'], 'doublons': resume['doublons'], 'alertes': resume['alertes']})
        return {'archive': row['id'], 'etat': etat, **{k: resume[k] for k in ('lus', 'illisibles', 'doublons')}}
    except Stop as ex:
        from .arret5643 import STOP_CODES
        code = str(ex) if str(ex).startswith('archive_refusee:') else str(ex).split(':')[0]
        if code in STOP_CODES:                    # pause ou arrêt demandé : le travail reprendra, rien n'est conclu
            _maj(desk, row['id'], etat='en_file')
            raise
        _maj(desk, row['id'], etat='refuse' if code.startswith('archive_refusee:') else 'echec', motif=code)
        desk.audit('archives56118_refusee', {'archive': row['id'], 'motif': code[:80]})
        return {'archive': row['id'], 'etat': 'refuse', 'motif': code}


# ------------------------------------------------------------------------------------------------ vue et routes
def vue(desk, row, textes=False):
    fichiers = [dict(r) for r in desk.db.execute('SELECT origine, chemin, nom, taille, etat, motif, lecteur, caracteres, alerte FROM archives56118_fichiers '
                                                 'WHERE archive=? ORDER BY rang', (row['id'],))]
    for f in fichiers:
        f['etat_libelle'] = ETATS.get(f['etat'], f['etat'])
        f['motif_libelle'] = motif_lisible(f['motif']) if f['etat'] == 'illisible' else f['motif']
    r = json.loads(row['resume'] or '{}')
    fini = row['etat'] in ETATS_FIN
    notes = []   # phrases séparées (chacune traduite telle quelle à l'écran)
    if row['etat'] == 'refuse':
        msg = 'Archive refusée, rien n’a été lu.'
        notes.append(motif_lisible(row['motif']))
    elif row['etat'] == 'echec':
        msg = 'Analyse impossible.'
        notes.append(motif_lisible(row['motif']))
    elif fini:
        msg = '%d fichier(s) lu(s), %d non lu(s), %d doublon(s).' % (r.get('lus', 0), r.get('illisibles', 0), r.get('doublons', 0))
        if row['etat'] == 'partiel':
            notes += ['Analyse arrêtée avant la fin : les fichiers suivants n’ont pas été lus.', motif_lisible(r.get('arret') or row['motif'])]
        if r.get('alertes'):
            notes.append('%d texte(s) à vérifier : instructions adressées à une IA repérées (elles ne seront jamais suivies).' % r['alertes'])
    else:
        msg = 'Analyse en cours : extraction contrôlée puis lecture de chaque fichier.'
    return {'id': row['id'], 'nom': row['nom'], 'etat': row['etat'], 'fini': fini, 'destination': row['destination'], 'resume': r,
            'fichiers': fichiers, 'message': msg, 'notes': notes}


PREFIXE = 'm56118/archives/'


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0][len(PREFIXE):].strip('/')
    if role not in ('administrateur', 'avocat', 'assistant'):
        return False
    return (method in ('GET', 'HEAD') and reste == 'etat') or (method == 'POST' and reste == 'analyser')


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post, json_out
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')

    def prive(out):
        out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
        return out
    try:
        if reste not in ('etat', 'analyser'):
            raise Stop('introuvable')
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            ensure_schema(desk)
            row = desk.db.execute('SELECT * FROM archives56118 WHERE id=? AND acteur=?', (str(args.get('id') or ''), acteur[0])).fetchone()
            if not row:
                raise Stop('introuvable')
            return prive(json_out(vue(desk, row)))
        d = check_post(env, auth)
        return prive(json_out(analyser_depot(desk, auth, acteur, str(d.get('s') or ''), str(d.get('p') or ''), d.get('cle'))))
    except Stop as ex:
        code = str(ex) if str(ex).startswith('archive_refusee:') else str(ex).split(':')[0]
        if code == 'dossier_reserve':
            code = 'introuvable'
        from .fichiers_web56103 import STATUTS, message
        texte = message(code) if code != 'archive_zip_requise' else 'Choisissez une archive .zip.'
        return prive(json_out({'error': code.split(':')[0], 'message': texte}, STATUTS.get(code.split(':')[0], '422 Unprocessable Entity')))
