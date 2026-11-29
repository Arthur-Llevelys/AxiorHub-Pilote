"""5.6.113 (lot 9) : page « Réunions » — enregistrer une réunion (ou importer un fichier audio), la transcrire sur le serveur, en tirer un
compte rendu relu par la personne, puis le ranger dans le dossier. Sans Speakr : identification des intervenants non demandée (décision 10).

- **Audio** : le navigateur enregistre (MediaRecorder, micro ; son de l'onglet en option quand le navigateur le permet) ou décode un fichier
  importé, puis envoie des morceaux WAV 16 kHz mono de 60 s au plus (même conversion que la dictée du poste, ``v56110-dictee.js``). Chaque
  morceau est contrôlé (``dictee56110.lire_wav``) et rangé dans ``<état>/reunions56113/<réunion>/<rang>.wav``, jamais dans un dossier servi.
  Il reste jusqu'à « Supprimer l'audio » ou la suppression de la réunion (décision 9 appliquée aux réunions).
- **Transcription** : travail de fond ``reunions56113_transcrire``, morceau par morceau, par la transcription LOCALE d'AxiorHub
  (``audio.dictate`` : whisper.cpp du poste, ou passerelle Whisper locale — ``local_only``) ; chaque morceau transcrit est validé aussitôt :
  une interruption (arrêt, pause, panne) reprend au premier morceau non transcrit ; l'avancement se lit dans la page. Postes Windows compris.
- **Compte rendu** : travail ``reunions56113_resumer`` (jamais dans une requête web) par l'ordre commun ``chaine5689.appeler`` (autorité, pause,
  politique des données, budget) sous ``modele_local_seul`` : le modèle LOCAL seulement, même si la politique du cabinet autorise un modèle
  externe pour d'autres textes (dit dans la page) ; un modèle externe fixé pour cette fonction est refusé (``modele_local_requis``).
  Résumé, décisions, actions et échéances sont des propositions : la personne les corrige puis valide ; aucune échéance n'est inscrite à l'agenda.
- **Rangement** : document Word par ``notes5666.deposit`` dans le dossier (dossier neutre « A TRAITER » si le dossier est inaccessible) ;
  destination et empreinte notées AVANT l'écriture : une reprise relit le fichier et ne crée jamais de doublon.
- **Droits** : réunion privée à la personne qui l'a créée ; dossier relu à chaque accès (``acces5697``) : absent, d'une autre personne ou d'un
  dossier réservé → même 404 neutre. Écritures : POST, CSRF, corps borné, clé d'idempotence, révision (409).
- **Export et sauvegarde** : tables déclarées à ``export5688`` (``EXPORT``) ; l'audio est sous l'état, donc dans la sauvegarde chiffrée.
"""
import base64
import binascii
from datetime import datetime, timedelta, timezone
import hashlib
from html import escape as e
import json
from pathlib import Path
import re
import secrets
import shutil

from .common import Stop

PREFIXE = 'm56113/reunions/'
LECTURES = ('liste', 'reunion')
ECRITURES = ('creer', 'rattacher', 'morceau', 'terminer', 'note', 'reprendre', 'generer', 'valider', 'ranger', 'supprimer-audio', 'supprimer', 'quota')
ROLES = ('administrateur', 'avocat', 'assistant')
DOSSIER = 'reunions56113'
JOB_TRANSCRIRE, JOB_RESUMER = 'reunions56113_transcrire', 'reunions56113_resumer'
MORCEAU_MAX_S = 61                    # 60 s envoyés, une seconde de marge
MAX_MORCEAUX = 720                    # 12 heures
MAX_CORPS = 2_900_000                 # JSON d'un morceau (base64 d'un WAV de 60 s : 2,56 Mo)
MAX_POST = 120_000
MAX_NOTE = 2_000
MAX_NOTES = 500
LIMITE_PARTIE = 18_000                # caractères de transcription par appel au modèle ; au-delà, résumé par parties puis synthèse
ID = re.compile(r'^[a-f0-9]{24}$')
CLE = re.compile(r'^[A-Za-z0-9_-]{8,80}$')
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
SOURCES = ('micro', 'onglet', 'fichier')
QUOTA_DEFAUT_GO = 5                   # audio gardé par compte (réglable par l'administrateur, 1 à 200 Go)
CLE_QUOTA = 'reunions56113:quota'
MARGE_DISQUE = 2_000_000_000          # espace libre minimal laissé sur le disque de l'état
ABANDON_JOURS = 7                     # « enregistrement » sans nouveau morceau depuis 7 jours : réunion abandonnée
SUPPRESSION_AUDIO_JOURS = 7           # 5.6.113 : délai par défaut avant que l'audio d'une réunion abandonnée soit signalé « à examiner » (jamais effacé seul)
ETATS = {'abandonnee': 'Abandonnée : aucun son reçu depuis 7 jours', 'enregistrement': 'Enregistrement en cours', 'transcription': 'Transcription en cours', 'resume': 'Compte rendu en préparation',
         'a_relire': 'Compte rendu à relire', 'valide': 'Compte rendu validé', 'range': 'Rangé dans le dossier'}
CONFIRMATION = 'supprimer_la_reunion'
LOCAL = ('Tout reste sur le serveur du cabinet : l’audio est transcrit par la transcription locale d’AxiorHub et le compte rendu est rédigé '
         'par le modèle local, même si la politique du cabinet autorise un modèle externe pour d’autres textes.')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS reunions56113(id TEXT PRIMARY KEY, owner TEXT NOT NULL, role TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '', titre TEXT NOT NULL,
  source TEXT NOT NULL, etat TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, morceaux INTEGER NOT NULL DEFAULT 0, duree_ms INTEGER NOT NULL DEFAULT 0,
  proposition TEXT NOT NULL DEFAULT '', compte_rendu TEXT NOT NULL DEFAULT '', chemin TEXT NOT NULL DEFAULT '', empreinte TEXT NOT NULL DEFAULT '',
  emplacement TEXT NOT NULL DEFAULT '', audio_supprime INTEGER NOT NULL DEFAULT 0, erreur TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL,
  abandonnee_le TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS reunions56113_owner ON reunions56113(owner, updated);
CREATE TABLE IF NOT EXISTS reunions56113_morceaux(reunion TEXT NOT NULL, rang INTEGER NOT NULL, debut_ms INTEGER NOT NULL, duree_ms INTEGER NOT NULL,
  octets INTEGER NOT NULL, sha256 TEXT NOT NULL, etat TEXT NOT NULL DEFAULT 'recu', texte TEXT NOT NULL DEFAULT '', essais INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(reunion, rang));
CREATE TABLE IF NOT EXISTS reunions56113_notes(id INTEGER PRIMARY KEY, reunion TEXT NOT NULL, t_ms INTEGER NOT NULL, texte TEXT NOT NULL, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS reunions56113_notes_r ON reunions56113_notes(reunion, t_ms);
CREATE TABLE IF NOT EXISTS reunions56113_recus(compte TEXT NOT NULL, route TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL, reponse TEXT NOT NULL,
  created TEXT NOT NULL, PRIMARY KEY(compte, route, cle));
'''
# export5688 (MODULES_DECLARANTS) : réunions, transcriptions et notes, rattachées au dossier de la réunion ; l'audio n'est pas dans l'export.
EXPORT = (('reunions', 'reunions', 'reunions56113', 'desk.sqlite3', 'matter'),
          ('reunions', 'transcriptions_des_reunions', 'reunions56113_morceaux', 'desk.sqlite3', ('reunion', 'reunions56113', 'id', 'matter')),
          ('reunions', 'notes_des_reunions', 'reunions56113_notes', 'desk.sqlite3', ('reunion', 'reunions56113', 'id', 'matter')))
EXPORT_EXCLUES = (('reunions56113_recus', 'reçus techniques des demandes (réponses déjà rendues), sans contenu propre'),)
MESSAGES = {
    'introuvable': 'Réunion introuvable, ou vous n’y avez pas accès.',
    'dossier_inconnu': 'Dossier introuvable, ou vous n’y avez pas accès.',
    'titre_invalide': 'Donnez un titre à la réunion (120 caractères au plus, sur une ligne).',
    'source_invalide': 'Origine de l’audio inconnue.',
    'participants_non_informes': 'Cochez « Les participants ont été informés de l’enregistrement (et de sa transcription) » avant d’enregistrer ou d’importer.',
    'morceau_invalide': 'Morceau audio refusé : WAV 16 kHz mono de 60 secondes au plus.',
    'morceau_deja_transcrit': 'Ce morceau est déjà transcrit : il ne peut plus être remplacé.',
    'morceaux_manquants': 'Des morceaux de l’enregistrement manquent : la page les renvoie, puis recommencez.',
    'enregistrement_vide': 'Aucun son reçu : rien à transcrire.',
    'trop_long': 'Enregistrement trop long (12 heures au plus).',
    'etat_incompatible': 'Cette action n’est pas possible à cette étape de la réunion.',
    'transcription_inachevee': 'La transcription n’est pas terminée : l’audio est encore nécessaire.',
    'audio_supprime': 'L’audio a été supprimé : la transcription ne peut pas reprendre.',
    'transcription_locale_non_configuree': 'Aucune transcription locale n’est réglée : activez la dictée sur ce poste (Paramètres › Voix).',
    'compte_rendu_invalide': 'Compte rendu incomplet : un résumé est nécessaire ; dates au format AAAA-MM-JJ.',
    'dossier_requis': 'Rattachez d’abord la réunion à un dossier.',
    'confirmation_requise': 'Confirmez la suppression de la réunion.',
    'conflit_de_revision': 'La réunion a changé entre-temps (autre onglet ou autre poste) : rechargez-la. Rien n’a été modifié.',
    'cle_requise': 'Demande incomplète : rechargez la page.', 'cle_reutilisee': 'Cette demande a déjà servi pour une autre action : rechargez la page.',
    'note_invalide': 'Note vide ou trop longue (2 000 caractères au plus).', 'trop_de_notes': 'Trop de notes pour cette réunion (500 au plus).',
    'modele_local_requis': 'Le compte rendu des réunions n’est rédigé que par le modèle local : aucun modèle local n’est disponible pour cette fonction.',
    'requete_trop_longue': 'Envoi trop volumineux.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'quota_audio_atteint': 'Quota d’audio des réunions atteint pour votre compte : supprimez l’audio de réunions déjà transcrites, ou demandez à l’administrateur d’augmenter le quota.',
    'espace_disque_insuffisant': 'Espace disque insuffisant sur le serveur : l’enregistrement est refusé pour ne pas saturer le disque. Prévenez l’administrateur.',
    'quota_invalide': 'Quota invalide : de 1 à 200 Go.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.', 'json_requis': 'Requête invalide.', 'json_invalide': 'Requête invalide.',
    'objet_json_requis': 'Requête invalide.', 'methode_refusee': 'Méthode refusée.', 'parametre_invalide': 'Paramètre invalide.'}
STATUTS = {'introuvable': '404 Not Found', 'dossier_inconnu': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'conflit_de_revision': '409 Conflict', 'cle_reutilisee': '409 Conflict', 'etat_incompatible': '409 Conflict', 'morceau_deja_transcrit': '409 Conflict',
           'transcription_inachevee': '409 Conflict', 'morceaux_manquants': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large',
           'quota_audio_atteint': '507 Insufficient Storage', 'espace_disque_insuffisant': '507 Insufficient Storage',
           'methode_refusee': '405 Method Not Allowed'}
SYSTEME = ('Tu rédiges le compte rendu d’une réunion d’un cabinet d’avocats à partir de sa transcription automatique (qui peut contenir des '
           'erreurs) et des notes prises pendant la réunion. N’invente rien : n’écris que ce que la transcription ou les notes disent. Réponds en '
           'JSON : {"resume": texte de 5 à 15 phrases, "decisions": [textes], "actions": [{"texte", "qui", "echeance" AAAA-MM-JJ ou ""}], '
           '"echeances": [{"date" AAAA-MM-JJ, "objet"}]}. Une date absente ou incertaine reste vide. En français.')
SORTIE = {'type': 'object', 'required': ['resume'], 'properties': {
    'resume': {'type': 'string'}, 'decisions': {'type': 'array', 'items': {'type': 'string'}},
    'actions': {'type': 'array', 'items': {'type': 'object', 'properties': {'texte': {'type': 'string'}, 'qui': {'type': 'string'}, 'echeance': {'type': 'string'}}}},
    'echeances': {'type': 'array', 'items': {'type': 'object', 'properties': {'date': {'type': 'string'}, 'objet': {'type': 'string'}}}}}}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    """``Desk._prepare`` (démarrage) : tables des réunions, idempotent. Jamais appelé pendant une lecture."""
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
    colonnes = {r[1] for r in desk.db.execute('PRAGMA table_info(reunions56113)')}
    if 'abandonnee_le' not in colonnes:   # base créée avant la colonne
        desk.db.execute("ALTER TABLE reunions56113 ADD COLUMN abandonnee_le TEXT NOT NULL DEFAULT ''")
        desk.db.commit()
    for col in ('informes_par', 'informes_le'):   # 5.6.113 (RGPD) : participants informés de l'enregistrement (qui a coché, quand)
        if col not in colonnes:
            desk.db.execute("ALTER TABLE reunions56113 ADD COLUMN %s TEXT NOT NULL DEFAULT ''" % col)
            desk.db.commit()


def schema_present(desk):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reunions56113'").fetchone())


def racine(desk, ident=''):
    base = Path(desk.c['state_dir']) / DOSSIER
    return base / ident if ident else base


# ------------------------------------------------------------------------------------------------ droits
def _acteur(qui):
    from . import acces5697
    try:
        a = acces5697.acteur_de(qui)
    except Stop:
        raise Stop('introuvable') from None
    return a.compte, a.role


def _dossier_lisible(desk, acteur, matter):
    from . import acces5697
    return not matter or acces5697.peut_lire_dossier(desk, acteur, matter)


def _matter(desk, acteur, ident):
    """Dossier existant et lisible par la personne ; sinon le même refus que l'absence."""
    from .common import load_matters
    ident = str(ident or '')[:80]
    if not ident:
        return None
    m = next((x for x in load_matters(desk.c) if str(x['id']) == ident), None)
    if m is None or not _dossier_lisible(desk, acteur, ident):
        raise Stop('dossier_inconnu')
    return m


def charger(desk, qui, ident):
    """Réunion de la personne, dossier lisible ; sinon ``introuvable`` (absente, d'une autre personne, dossier réservé : même réponse)."""
    compte, role = _acteur(qui)
    ident = str(ident or '')
    if not ID.match(ident) or not schema_present(desk):
        raise Stop('introuvable')
    r = desk.db.execute('SELECT * FROM reunions56113 WHERE id=?', (ident,)).fetchone()
    if r is None or r['owner'] != compte or not _dossier_lisible(desk, (compte, role), r['matter']):
        raise Stop('introuvable')
    return dict(r)


def _revision(r, revision):
    try:
        attendue = int(revision)
    except (TypeError, ValueError):
        raise Stop('conflit_de_revision') from None
    if attendue != r['revision']:
        raise Stop('conflit_de_revision')


def _maj(desk, ident, revision_lue, **champs):
    """Écriture avec contrôle de révision (compare-and-swap) ; rend la nouvelle révision."""
    champs['updated'] = _now()
    cur = desk.db.execute('UPDATE reunions56113 SET %s, revision=revision+1 WHERE id=? AND revision=?' % ', '.join(k + '=?' for k in champs),
                          (*champs.values(), ident, revision_lue))
    if cur.rowcount != 1:
        raise Stop('conflit_de_revision')
    return revision_lue + 1


# ------------------------------------------------------------------------------------------------ idempotence
def _executer(desk, compte, route, cle, parametres, faire):
    cle = str(cle or '')
    if not CLE.match(cle):
        raise Stop('cle_requise')
    empreinte = hashlib.sha256(json.dumps([route, parametres], sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    r = desk.db.execute('SELECT empreinte, reponse FROM reunions56113_recus WHERE compte=? AND route=? AND cle=?', (compte, route, cle)).fetchone()
    if r:
        if r[0] != empreinte:
            raise Stop('cle_reutilisee')
        return {**json.loads(r[1]), 'rejoue': True}
    out = faire()
    desk.db.execute('INSERT OR IGNORE INTO reunions56113_recus VALUES(?,?,?,?,?,?)', (compte, route, cle, empreinte, json.dumps(out, ensure_ascii=False), _now()))
    desk.db.commit()
    return out


# ------------------------------------------------------------------------------------------------ création, rattachement, notes
def _titre(valeur):
    if not isinstance(valeur, str):
        raise Stop('titre_invalide')
    valeur = valeur.strip()
    if not valeur or len(valeur) > 120 or any(ord(c) < 32 for c in valeur):
        raise Stop('titre_invalide')
    return valeur


def creer(desk, qui, titre, dossier, source, cle, informes=False):
    """5.6.113 (RGPD) : rien n'est enregistré ni importé sans la case « Les participants ont été informés de l'enregistrement (et de sa
    transcription) » ; la réunion garde qui l'a cochée et quand (repris en tête du compte rendu rangé)."""
    compte, role = _acteur(qui)
    titre = _titre(titre)
    if source not in SOURCES:
        raise Stop('source_invalide')
    if informes is not True:
        raise Stop('participants_non_informes')
    m = _matter(desk, (compte, role), dossier)

    def faire():
        ident = secrets.token_hex(12)
        quand = _now()
        desk.db.execute('INSERT INTO reunions56113(id,owner,role,matter,titre,source,etat,created,updated,informes_par,informes_le) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (ident, compte, role, m['id'] if m else '', titre, source, 'enregistrement', quand, quand, compte, quand))
        desk.db.commit()
        desk.audit('reunions56113_creation', {'reunion': ident, 'matter': m['id'] if m else '', 'source': source, 'participants_informes': True})
        return {'id': ident, 'revision': 1, 'etat': 'enregistrement'}
    return _executer(desk, compte, 'creer', cle, {'t': titre, 'd': m['id'] if m else '', 's': source}, faire)


def rattacher(desk, qui, ident, dossier, revision, cle):
    r = charger(desk, qui, ident)
    m = _matter(desk, _acteur(qui), dossier)
    if r['etat'] == 'range':
        raise Stop('etat_incompatible')

    def faire():
        _revision(r, revision)
        rev = _maj(desk, r['id'], r['revision'], matter=m['id'] if m else '')
        desk.db.commit()
        return {'id': r['id'], 'matter': m['id'] if m else '', 'revision': rev}
    return _executer(desk, r['owner'], 'rattacher', cle, {'i': r['id'], 'd': dossier, 'r': revision}, faire)


def noter(desk, qui, ident, t_ms, texte, cle):
    """Note prise pendant l'enregistrement, horodatée (millisecondes depuis le début) ; gardée dans le compte rendu."""
    r = charger(desk, qui, ident)
    if not isinstance(texte, str) or not texte.strip() or len(texte) > MAX_NOTE:
        raise Stop('note_invalide')
    try:
        t_ms = max(0, min(int(t_ms), MAX_MORCEAUX * 60_000))
    except (TypeError, ValueError):
        raise Stop('parametre_invalide') from None
    if r['etat'] == 'range':
        raise Stop('etat_incompatible')

    def faire():
        if desk.db.execute('SELECT COUNT(*) FROM reunions56113_notes WHERE reunion=?', (r['id'],)).fetchone()[0] >= MAX_NOTES:
            raise Stop('trop_de_notes')
        cur = desk.db.execute('INSERT INTO reunions56113_notes(reunion,t_ms,texte,created) VALUES(?,?,?,?)', (r['id'], t_ms, texte.strip(), _now()))
        desk.db.commit()
        return {'id': cur.lastrowid, 't_ms': t_ms}
    return _executer(desk, r['owner'], 'note', cle, {'i': r['id'], 't': t_ms, 'x': texte}, faire)


# ------------------------------------------------------------------------------------------------ audio
def morceau(desk, qui, ident, rang, debut_ms, donnees, cle):
    """Un morceau WAV 16 kHz mono (60 s au plus), contrôlé puis rangé sous l'état ; renvoyer le même morceau ne change rien."""
    from .dictee56110 import TAUX, lire_wav
    r = charger(desk, qui, ident)
    if r['etat'] != 'enregistrement':
        raise Stop('etat_incompatible')
    try:
        rang, debut_ms = int(rang), int(debut_ms)
        brut = base64.b64decode(str(donnees or ''), validate=True)
    except (TypeError, ValueError, binascii.Error):
        raise Stop('morceau_invalide') from None
    if not 0 <= rang < MAX_MORCEAUX or debut_ms < 0:
        raise Stop('trop_long' if rang >= MAX_MORCEAUX else 'morceau_invalide')
    try:
        pcm = lire_wav(brut)
    except Stop:
        raise Stop('morceau_invalide') from None
    duree_ms = len(pcm) * 1000 // (2 * TAUX)
    if duree_ms > MORCEAU_MAX_S * 1000 or not pcm:
        raise Stop('morceau_invalide')
    sha = hashlib.sha256(brut).hexdigest()

    def faire():
        # 5.6.113 (relecture de sécurité) : la réunion est relue dans une transaction d'écriture AVANT d'écrire le fichier ; une suppression
        # concurrente (qui valide puis efface le dossier) ne peut donc plus être suivie d'un fichier recréé sans ligne en base.
        if not desk.db.in_transaction:
            desk.db.execute('BEGIN IMMEDIATE')
        if desk.db.execute("SELECT 1 FROM reunions56113 WHERE id=? AND etat='enregistrement'", (r['id'],)).fetchone() is None:
            desk.db.rollback()
            raise Stop('introuvable')
        deja = desk.db.execute('SELECT sha256, etat FROM reunions56113_morceaux WHERE reunion=? AND rang=?', (r['id'], rang)).fetchone()
        if deja is not None and deja['sha256'] == sha:
            desk.db.rollback()
            return {'rang': rang, 'recu': True, 'deja': True}
        if deja is not None and deja['etat'] != 'recu':
            desk.db.rollback()
            raise Stop('morceau_deja_transcrit')
        if usage_audio(desk, r['owner']) + len(brut) > quota(desk)['go'] * 1_000_000_000:   # quota du compte (audio gardé)
            desk.db.rollback()
            raise Stop('quota_audio_atteint')
        if _espace_libre(Path(desk.c['state_dir'])) - len(brut) < MARGE_DISQUE:               # disque presque plein : refus clair
            desk.db.rollback()
            raise Stop('espace_disque_insuffisant')
        dossier = racine(desk, r['id'])
        fichier = dossier / ('%05d.wav' % rang)
        try:
            dossier.mkdir(parents=True, exist_ok=True)
            tmp = dossier / ('%05d.wav.part' % rang)
            tmp.write_bytes(brut)
            tmp.replace(fichier)
            desk.db.execute('INSERT OR REPLACE INTO reunions56113_morceaux(reunion,rang,debut_ms,duree_ms,octets,sha256,etat) VALUES(?,?,?,?,?,?,?)',
                            (r['id'], rang, debut_ms, duree_ms, len(brut), sha, 'recu'))
            desk.db.execute('UPDATE reunions56113 SET updated=? WHERE id=?', (_now(), r['id']))   # dernier son reçu (réunions abandonnées)
            desk.db.commit()
        except BaseException:
            if desk.db.in_transaction:
                desk.db.rollback()
            fichier.unlink(missing_ok=True)
            raise
        return {'rang': rang, 'recu': True}
    return _executer(desk, r['owner'], 'morceau', cle, {'i': r['id'], 'r': rang, 'h': sha}, faire)


def quota(desk):
    brut = desk.settings(CLE_QUOTA, None)
    if not isinstance(brut, dict) or type(brut.get('go')) is not int or not 1 <= brut['go'] <= 200:
        return {'go': QUOTA_DEFAUT_GO, 'revision': brut.get('revision', 0) if isinstance(brut, dict) and type(brut.get('revision')) is int else 0}
    return {'go': brut['go'], 'revision': brut.get('revision') if type(brut.get('revision')) is int else 0}


def regler_quota(desk, qui, go, revision):
    from . import acces5697
    if acces5697.acteur_de(qui).role != 'administrateur':
        raise Stop('role_insuffisant')
    try:
        go, attendue = int(go), int(revision)
    except (TypeError, ValueError):
        raise Stop('quota_invalide') from None
    if not 1 <= go <= 200:
        raise Stop('quota_invalide')
    actuel = quota(desk)
    if attendue != actuel['revision']:
        raise Stop('conflit_de_revision')
    desk.setting(CLE_QUOTA, {'go': go, 'revision': actuel['revision'] + 1})
    desk.audit('reunions56113_quota', {'go': go})
    return {'go': go, 'revision': actuel['revision'] + 1, 'message': 'Quota d’audio des réunions : %d Go par compte.' % go}


def usage_audio(desk, owner):
    return desk.db.execute('SELECT COALESCE(SUM(m.octets),0) FROM reunions56113_morceaux m JOIN reunions56113 r ON r.id=m.reunion '
                           'WHERE r.owner=? AND r.audio_supprime=0', (owner,)).fetchone()[0]


def _espace_libre(chemin):
    try:
        return shutil.disk_usage(chemin).free
    except OSError:
        return 0


def terminer(desk, qui, ident, attendus, revision, cle, rangs=None):
    """Fin de l'enregistrement : morceaux attendus tous présents (liste explicite ``rangs`` envoyée par la page, qui omet les segments vides ;
    sinon 0..n-1), puis transcription en tâche de fond (mise en file dans la même transaction). Morceaux absents : refus 409 qui les nomme,
    pour que la page les renvoie."""
    r = charger(desk, qui, ident)
    if rangs is not None:
        if not isinstance(rangs, list) or len(rangs) > MAX_MORCEAUX or any(type(x) is not int or not 0 <= x < MAX_MORCEAUX for x in rangs):
            raise Stop('parametre_invalide')
        voulus = set(rangs)
        attendus = len(voulus)
    else:
        try:
            attendus = int(attendus)
        except (TypeError, ValueError):
            raise Stop('parametre_invalide') from None
        if attendus > MAX_MORCEAUX:
            raise Stop('trop_long')
        voulus = set(range(max(0, attendus)))

    def faire():
        _revision(r, revision)
        if r['etat'] not in ('enregistrement', 'abandonnee') or r['audio_supprime']:   # réunion abandonnée : on transcrit ce qui a été reçu
            raise Stop('etat_incompatible')
        recus = {x[0] for x in desk.db.execute('SELECT rang FROM reunions56113_morceaux WHERE reunion=?', (r['id'],))}
        if not voulus or not recus:
            raise Stop('enregistrement_vide')
        manquants = sorted(voulus - recus)
        if manquants:
            raise Stop('morceaux_manquants:' + ','.join(str(x) for x in manquants[:200]))
        if rangs is None and max(recus) >= attendus:
            raise Stop('morceaux_manquants')
        duree = desk.db.execute('SELECT COALESCE(SUM(duree_ms),0) FROM reunions56113_morceaux WHERE reunion=?', (r['id'],)).fetchone()[0]
        rev = _maj(desk, r['id'], r['revision'], etat='transcription', morceaux=len(recus), duree_ms=duree, erreur='')
        job = desk.enqueue(JOB_TRANSCRIRE, {'reunion': r['id'], 'owner': r['owner']}, priority=0, origin='user', transactional=True)
        desk.db.commit()
        desk.notify_queued(job, {'matter': r['matter']})
        return {'id': r['id'], 'etat': 'transcription', 'revision': rev, 'job': job}
    return _executer(desk, r['owner'], 'terminer', cle, {'i': r['id'], 'n': attendus, 'v': sorted(voulus), 'r': revision}, faire)


def reprendre(desk, qui, ident, revision, cle):
    """Reprise après interruption : transcription depuis le premier morceau non transcrit, ou nouveau compte rendu proposé."""
    r = charger(desk, qui, ident)
    if r['etat'] not in ('transcription', 'resume', 'a_relire'):
        raise Stop('etat_incompatible')

    def faire():
        _revision(r, revision)
        transcription = r['etat'] == 'transcription'
        if transcription and r['audio_supprime']:
            raise Stop('audio_supprime')
        rev = _maj(desk, r['id'], r['revision'], erreur='', etat='transcription' if transcription else 'resume')
        job = desk.enqueue(JOB_TRANSCRIRE if transcription else JOB_RESUMER, {'reunion': r['id'], 'owner': r['owner']}, priority=0, origin='user', transactional=True)
        desk.db.commit()
        desk.notify_queued(job, {'matter': r['matter']})
        return {'id': r['id'], 'revision': rev, 'job': job}
    return _executer(desk, r['owner'], 'reprendre', cle, {'i': r['id'], 'r': revision}, faire)


def supprimer_audio(desk, qui, ident, revision, cle):
    """« Supprimer l'audio » : fichiers effacés ; transcription, notes et compte rendu gardés. Refusé tant que la transcription n'est pas finie."""
    r = charger(desk, qui, ident)
    if r['etat'] in ('enregistrement', 'transcription'):
        raise Stop('transcription_inachevee')

    def faire():
        _revision(r, revision)
        shutil.rmtree(racine(desk, r['id']), ignore_errors=True)
        rev = _maj(desk, r['id'], r['revision'], audio_supprime=1)
        desk.db.commit()
        desk.audit('reunions56113_audio_supprime', {'reunion': r['id']})
        return {'id': r['id'], 'audio_supprime': True, 'revision': rev}
    return _executer(desk, r['owner'], 'supprimer-audio', cle, {'i': r['id'], 'r': revision}, faire)


def supprimer(desk, qui, ident, revision, confirmation, cle):
    """Suppression de la réunion : audio, transcription, notes, propositions. Le document déjà rangé dans le dossier reste (c'est un document du dossier)."""
    r = charger(desk, qui, ident)
    if confirmation != CONFIRMATION:
        raise Stop('confirmation_requise')

    def faire():
        _revision(r, revision)
        if r['etat'] == 'transcription' and _travail_actif(desk, r['id']):
            raise Stop('transcription_inachevee')
        for table, col in (('reunions56113_morceaux', 'reunion'), ('reunions56113_notes', 'reunion'), ('reunions56113', 'id')):
            desk.db.execute('DELETE FROM %s WHERE %s=?' % (table, col), (r['id'],))
        desk.db.commit()
        shutil.rmtree(racine(desk, r['id']), ignore_errors=True)
        desk.audit('reunions56113_suppression', {'reunion': r['id'], 'document_garde': bool(r['chemin'])})
        return {'id': r['id'], 'supprime': True, 'document_garde': r['chemin'] if r['etat'] == 'range' else ''}
    return _executer(desk, r['owner'], 'supprimer', cle, {'i': r['id'], 'r': revision}, faire)


def _travail_actif(desk, ident):
    return desk.db.execute("SELECT 1 FROM jobs WHERE kind IN (?,?) AND status IN ('pending','running','suspended','cancel_requested') AND args LIKE ?",
                           (JOB_TRANSCRIRE, JOB_RESUMER, '%' + ident + '%')).fetchone() is not None


# ------------------------------------------------------------------------------------------------ travail : transcription
def transcrire(desk, args, dicter=None):
    """Travail ``reunions56113_transcrire`` : chaque morceau non transcrit, dans l'ordre, par la transcription locale ; chaque résultat est
    validé aussitôt (reprise au premier morceau restant). À la fin : compte rendu mis en file."""
    from . import pause5629
    from .audio import dictate
    from .dictee56110 import audio_actif
    dicter = dicter or dictate
    ident = str((args or {}).get('reunion') or '')
    r = desk.db.execute('SELECT * FROM reunions56113 WHERE id=?', (ident,)).fetchone() if ID.match(ident) else None
    if r is None or r['etat'] != 'transcription':
        return {'reunion': ident, 'message': 'Rien à transcrire.'}
    if not audio_actif(desk.c):
        desk.db.execute("UPDATE reunions56113 SET erreur=?, updated=? WHERE id=?", (MESSAGES['transcription_locale_non_configuree'], _now(), ident))
        desk.db.commit()
        raise Stop('transcription_locale_non_configuree')
    faits = 0
    for m in desk.db.execute("SELECT * FROM reunions56113_morceaux WHERE reunion=? AND etat IN ('recu','erreur') ORDER BY rang", (ident,)).fetchall():
        pause5629.checkpoint(desk)
        fichier = racine(desk, ident) / ('%05d.wav' % m['rang'])
        if not fichier.is_file():
            desk.db.execute("UPDATE reunions56113 SET erreur=?, updated=? WHERE id=?", (MESSAGES['audio_supprime'], _now(), ident))
            desk.db.commit()
            raise Stop('audio_supprime')
        try:
            texte = str((dicter(desk.c, fichier.read_bytes(), 'audio/wav') or {}).get('text') or '').strip()
        except Stop as ex:
            from .erreurs5634 import explain
            desk.db.execute("UPDATE reunions56113_morceaux SET etat='erreur', essais=essais+1 WHERE reunion=? AND rang=?", (ident, m['rang']))
            desk.db.execute('UPDATE reunions56113 SET erreur=?, updated=? WHERE id=?',
                            ('Transcription interrompue au morceau %d : %s Les morceaux déjà transcrits sont gardés ; « Reprendre » continue.' % (
                                m['rang'] + 1, explain(str(ex).split(':')[0])), _now(), ident))
            desk.db.commit()
            raise
        desk.db.execute('UPDATE reunions56113_morceaux SET etat=?, texte=? WHERE reunion=? AND rang=?', ('transcrit' if texte else 'vide', texte[:40_000], ident, m['rang']))
        desk.db.execute('UPDATE reunions56113 SET updated=? WHERE id=?', (_now(), ident))
        desk.db.commit()
        faits += 1
    reste = desk.db.execute("SELECT COUNT(*) FROM reunions56113_morceaux WHERE reunion=? AND etat NOT IN ('transcrit','vide')", (ident,)).fetchone()[0]
    if reste:
        return {'reunion': ident, 'transcrits': faits, 'reste': reste}
    desk.db.execute("UPDATE reunions56113 SET etat='resume', erreur='', revision=revision+1, updated=? WHERE id=? AND etat='transcription'", (_now(), ident))
    job = desk.enqueue(JOB_RESUMER, {'reunion': ident, 'owner': r['owner']}, priority=0, origin='user', transactional=True)
    desk.db.commit()
    desk.notify_queued(job, {'matter': r['matter']})
    return {'reunion': ident, 'transcrits': faits, 'reste': 0, 'compte_rendu': job}


# ------------------------------------------------------------------------------------------------ travail : compte rendu
def _horodatage(ms):
    s = int(ms) // 1000
    return '%d:%02d:%02d' % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else '%02d:%02d' % (s // 60, s % 60)


def texte_reunion(desk, ident):
    """Transcription horodatée, notes intercalées à leur moment (« Note : … »)."""
    lignes = [(m['debut_ms'], 0, '[%s] %s' % (_horodatage(m['debut_ms']), m['texte'])) for m in
              desk.db.execute("SELECT debut_ms, texte FROM reunions56113_morceaux WHERE reunion=? AND etat='transcrit' ORDER BY rang", (ident,))]
    lignes += [(n['t_ms'], 1, '[%s] Note : %s' % (_horodatage(n['t_ms']), n['texte'])) for n in
               desk.db.execute('SELECT t_ms, texte FROM reunions56113_notes WHERE reunion=? ORDER BY t_ms, id', (ident,))]
    return '\n'.join(x[2] for x in sorted(lignes))


def valider_compte_rendu(data):
    """Compte rendu (proposé par le modèle ou corrigé par la personne) relu : résumé obligatoire, listes bornées, dates AAAA-MM-JJ ou vides."""
    if not isinstance(data, dict) or not isinstance(data.get('resume'), str) or not data['resume'].strip():
        raise Stop('compte_rendu_invalide')

    def texte(v, n=2000):
        return re.sub(r'[\x00-\x08\x0b-\x1f]', '', v).strip()[:n] if isinstance(v, str) else ''

    def date(v):
        v = texte(v, 10)
        if v and not DATE.match(v):
            raise Stop('compte_rendu_invalide')
        return v
    decisions = [texte(x) for x in (data.get('decisions') if isinstance(data.get('decisions'), list) else []) if texte(x)][:40]
    actions = [{'texte': texte(x.get('texte')), 'qui': texte(x.get('qui'), 120), 'echeance': date(x.get('echeance'))}
               for x in (data.get('actions') if isinstance(data.get('actions'), list) else []) if isinstance(x, dict) and texte(x.get('texte'))][:40]
    echeances = [{'date': date(x.get('date')), 'objet': texte(x.get('objet'), 300)}
                 for x in (data.get('echeances') if isinstance(data.get('echeances'), list) else []) if isinstance(x, dict) and texte(x.get('objet'))][:40]
    return {'resume': texte(data['resume'], 12_000), 'decisions': decisions, 'actions': actions, 'echeances': echeances}


def _modele_local(desk, matter):
    from .chaine5689 import destination, modele_pour
    from .model import modele_local_seul
    with modele_local_seul():
        modele = modele_pour(desk, matter, 'assistant')
    if not destination(modele)[1]:
        raise Stop('modele_local_requis')
    return modele


def resumer(desk, args, appeler=None):
    """Travail ``reunions56113_resumer`` : compte rendu proposé par le modèle LOCAL (par parties si la transcription est longue)."""
    from . import chaine5689, horaires_ia5689
    from .model import modele_local_seul
    appeler = appeler or chaine5689.appeler
    ident = str((args or {}).get('reunion') or '')
    r = desk.db.execute('SELECT * FROM reunions56113 WHERE id=?', (ident,)).fetchone() if ID.match(ident) else None
    if r is None or r['etat'] != 'resume':
        return {'reunion': ident, 'message': 'Rien à résumer.'}
    try:
        if desk.settings('missions567:pause', False):
            raise Stop('ia_en_pause')
        code = horaires_ia5689.code_horaire(desk, matter=r['matter'], automatic=False)
        if code:
            raise Stop(code)
        texte = texte_reunion(desk, ident)
        if not texte.strip():
            proposition = {'resume': 'Aucune parole n’a été reconnue dans l’enregistrement.', 'decisions': [], 'actions': [], 'echeances': []}
        else:
            modele = _modele_local(desk, r['matter'])
            parties = [texte[i:i + LIMITE_PARTIE] for i in range(0, len(texte), LIMITE_PARTIE)]
            with modele_local_seul():
                propositions = [valider_compte_rendu(appeler(desk, 'compte_rendu_reunion', SYSTEME, {'titre': r['titre'], 'partie': n + 1, 'parties': len(parties),
                                                                                                    'transcription_et_notes': p}, r['matter'], modele=modele,
                                                                  purpose='assistant', max_tokens=3000, schema=SORTIE, consigne='Compte rendu de réunion',
                                                                  owner=r['owner'], role=r['role'], labels=('dossier',)))
                                for n, p in enumerate(parties)]
                if len(propositions) > 1:
                    proposition = valider_compte_rendu(appeler(desk, 'compte_rendu_reunion', SYSTEME + ' On te donne des comptes rendus partiels : fusionne-les.',
                                                               {'titre': r['titre'], 'comptes_rendus_partiels': propositions}, r['matter'], modele=modele,
                                                               purpose='assistant', max_tokens=3000, schema=SORTIE, consigne='Compte rendu de réunion',
                                                               owner=r['owner'], role=r['role'], labels=('dossier',)))
                else:
                    proposition = propositions[0]
    except Stop as ex:
        from .erreurs5634 import explain
        code = str(ex).split(':')[0]
        desk.db.execute('UPDATE reunions56113 SET erreur=?, updated=? WHERE id=?', (MESSAGES.get(code) or explain(code), _now(), ident))
        desk.db.commit()
        raise
    desk.db.execute("UPDATE reunions56113 SET etat='a_relire', proposition=?, erreur='', revision=revision+1, updated=? WHERE id=? AND etat='resume'",
                    (json.dumps(proposition, ensure_ascii=False), _now(), ident))
    desk.db.commit()
    desk.audit('reunions56113_compte_rendu_propose', {'reunion': ident, 'parties': len(texte) // LIMITE_PARTIE + 1})
    return {'reunion': ident, 'etat': 'a_relire'}


def nettoyer_orphelins(desk):
    """Dossiers d'audio sans réunion en base (suppression concurrente, restauration partielle) ou d'une réunion dont l'audio est supprimé :
    effacés. Seuls les dossiers dont le nom est un identifiant de réunion sont touchés. Rend le nombre de dossiers effacés."""
    base = racine(desk)
    if not base.is_dir() or not schema_present(desk):
        return 0
    gardes = {r[0] for r in desk.db.execute('SELECT id FROM reunions56113 WHERE audio_supprime=0')}
    n = 0
    for d in base.iterdir():
        if d.is_dir() and ID.match(d.name) and d.name not in gardes:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


def abandonner(desk, maintenant=None):
    """« Enregistrement » sans nouveau morceau depuis 7 jours → « abandonnée » (avertissement daté dans la page). 5.6.113 (conservation) :
    l'audio n'est plus jamais effacé automatiquement ; passé le délai du tableau « Données et conservation », il est signalé « à examiner »
    et seule une suppression confirmée (par la personne, ou par l'administrateur) l'efface."""
    if not schema_present(desk):
        return {'abandonnees': 0, 'audio_efface': 0}
    quand = maintenant or datetime.now(timezone.utc)
    limite = (quand - timedelta(days=ABANDON_JOURS)).isoformat(timespec='seconds')
    n = desk.db.execute("UPDATE reunions56113 SET etat='abandonnee', abandonnee_le=?, revision=revision+1 WHERE etat='enregistrement' AND updated<?",
                        (quand.isoformat(timespec='seconds'), limite)).rowcount
    desk.db.commit()
    if n:
        desk.audit('reunions56113_abandon', {'abandonnees': n})
    return {'abandonnees': n, 'audio_efface': 0}


def maintenance(desk, stamp=None):
    """Boucle de maintenance (``activity431``) : réunions abandonnées (marquées, audio gardé et signalé « à examiner »), puis audio orphelin
    (réunion déjà supprimée) effacé."""
    return {**abandonner(desk), 'orphelins': nettoyer_orphelins(desk)}


def perform(desk, kind, args):
    if kind == JOB_TRANSCRIRE:
        return transcrire(desk, args)
    return resumer(desk, args)


# ------------------------------------------------------------------------------------------------ relecture, validation, rangement
def generer(desk, qui, ident, revision, cle):
    """« Proposer un nouveau compte rendu » (après correction des notes, par exemple) : mis en file, jamais calculé dans la requête."""
    r = charger(desk, qui, ident)
    if r['etat'] not in ('a_relire', 'valide'):
        raise Stop('etat_incompatible')

    def faire():
        _revision(r, revision)
        rev = _maj(desk, r['id'], r['revision'], etat='resume', erreur='')
        job = desk.enqueue(JOB_RESUMER, {'reunion': r['id'], 'owner': r['owner']}, priority=0, origin='user', transactional=True)
        desk.db.commit()
        desk.notify_queued(job, {'matter': r['matter']})
        return {'id': r['id'], 'revision': rev, 'job': job}
    return _executer(desk, r['owner'], 'generer', cle, {'i': r['id'], 'r': revision}, faire)


def valider(desk, qui, ident, compte_rendu, revision, cle):
    """Compte rendu relu et corrigé par la personne : c'est cette version, et elle seule, qui est rangée."""
    r = charger(desk, qui, ident)
    if r['etat'] not in ('a_relire', 'valide'):
        raise Stop('etat_incompatible')
    propre = valider_compte_rendu(compte_rendu)

    def faire():
        _revision(r, revision)
        rev = _maj(desk, r['id'], r['revision'], etat='valide', compte_rendu=json.dumps(propre, ensure_ascii=False))
        desk.db.commit()
        desk.audit('reunions56113_compte_rendu_valide', {'reunion': r['id']})
        return {'id': r['id'], 'etat': 'valide', 'revision': rev}
    return _executer(desk, r['owner'], 'valider', cle, {'i': r['id'], 'c': propre, 'r': revision}, faire)


def _date_lisible(quand):
    try:
        return datetime.fromisoformat(quand).astimezone().strftime('%d/%m/%Y à %H:%M')
    except ValueError:
        return quand[:16]


def lignes_document(desk, r):
    from .common import load_matters, matter_display
    cr = json.loads(r['compte_rendu'])
    m = next((x for x in load_matters(desk.c) if str(x['id']) == r['matter']), None)
    informes = ('Participants informés de l’enregistrement le %s (case cochée par %s).' % (_date_lisible(r.get('informes_le') or ''), r.get('informes_par'))
                if r.get('informes_le') else 'Information des participants non consignée (réunion antérieure à la 5.6.113).')
    lignes = [informes, '',
              'Réunion du %s%s — durée %s.' % (r['created'][:10], (' — dossier ' + matter_display(m)) if m else '', _horodatage(r['duree_ms'])),
              'Compte rendu relu et validé par %s.' % r['owner'],   # 5.6.113 : aucune mention d'IA sur le document (décision du cabinet)
              '', 'Résumé', cr['resume']]
    if cr['decisions']:
        lignes += ['', 'Décisions'] + ['• ' + d for d in cr['decisions']]
    if cr['actions']:
        lignes += ['', 'Actions'] + ['• %s%s%s' % (a['texte'], ' — ' + a['qui'] if a['qui'] else '', ' — avant le ' + a['echeance'] if a['echeance'] else '') for a in cr['actions']]
    if cr['echeances']:
        lignes += ['', 'Échéances évoquées (non inscrites à l’agenda)'] + ['• %s : %s' % (x['date'] or 'date à préciser', x['objet']) for x in cr['echeances']]
    notes = desk.db.execute('SELECT t_ms, texte FROM reunions56113_notes WHERE reunion=? ORDER BY t_ms, id', (r['id'],)).fetchall()
    if notes:
        lignes += ['', 'Notes prises pendant la réunion'] + ['[%s] %s' % (_horodatage(n['t_ms']), n['texte']) for n in notes]
    transcription = [m for m in desk.db.execute("SELECT debut_ms, texte FROM reunions56113_morceaux WHERE reunion=? AND etat='transcrit' ORDER BY rang", (r['id'],))]
    if transcription:
        lignes += ['', 'Transcription automatique (à vérifier)'] + ['[%s] %s' % (_horodatage(m['debut_ms']), m['texte']) for m in transcription]
    return lignes


def ranger(desk, qui, ident, revision, cle, client=None):
    """Document Word dans le dossier (``notes5666.deposit``) ; destination et empreinte notées avant l'écriture : une reprise relit le fichier
    déjà écrit et ne crée jamais de second document."""
    from . import notes5666
    from .common import load_matters
    r = charger(desk, qui, ident)
    if r['etat'] not in ('valide', 'range'):
        raise Stop('etat_incompatible')
    if not r['matter']:
        raise Stop('dossier_requis')
    m = next((x for x in load_matters(desk.c) if str(x['id']) == r['matter']), None)
    if m is None:
        raise Stop('dossier_inconnu')
    if client is None:
        from .document_projects import _dav
        client = _dav(desk)

    def faire():
        _revision(r, revision)
        if r['chemin'] and r['empreinte'] and notes5666._proof(client, r['chemin'], r['empreinte']):   # reprise : déjà écrit, rien de nouveau
            rev = _maj(desk, r['id'], r['revision'], etat='range')
            desk.db.commit()
            return {'id': r['id'], 'etat': 'range', 'chemin': r['chemin'], 'emplacement': r['emplacement'], 'revision': rev, 'deja_range': True}

        def reserver(chemin, emplacement, empreinte):
            desk.db.execute('UPDATE reunions56113 SET chemin=?, emplacement=?, empreinte=?, updated=? WHERE id=?', (chemin, emplacement, empreinte, _now(), r['id']))
            desk.db.commit()
        note = notes5666.deposit(desk, client, m, r['titre'], lignes_document(desk, r), label='Compte rendu de réunion', before_put=reserver)
        rev = _maj(desk, r['id'], r['revision'], etat='range', chemin=note['chemin'], emplacement=note['emplacement'])
        desk.db.commit()
        desk.audit('reunions56113_range', {'reunion': r['id'], 'matter': r['matter'], 'emplacement': note['emplacement']})
        return {'id': r['id'], 'etat': 'range', 'chemin': note['chemin'], 'emplacement': note['emplacement'], 'revision': rev}
    return _executer(desk, r['owner'], 'ranger', cle, {'i': r['id'], 'r': revision}, faire)


# ------------------------------------------------------------------------------------------------ lectures
def _vue(desk, r, detail=False):
    from .common import load_matters, matter_display
    m = next((x for x in load_matters(desk.c) if str(x['id']) == r['matter']), None) if r['matter'] else None
    total = r['morceaux'] or desk.db.execute('SELECT COUNT(*) FROM reunions56113_morceaux WHERE reunion=?', (r['id'],)).fetchone()[0]
    faits = desk.db.execute("SELECT COUNT(*) FROM reunions56113_morceaux WHERE reunion=? AND etat IN ('transcrit','vide')", (r['id'],)).fetchone()[0]
    vue = {'id': r['id'], 'titre': r['titre'], 'matter': r['matter'], 'dossier': matter_display(m) if m else 'Sans dossier', 'source': r['source'],
           'etat': r['etat'], 'etat_libelle': ETATS.get(r['etat'], r['etat']), 'revision': r['revision'], 'duree_ms': r['duree_ms'], 'morceaux': total,
           'transcrits': faits, 'avancement': round(100 * faits / total) if total else 0, 'erreur': r['erreur'], 'audio_present': not r['audio_supprime'],
           'chemin': r['chemin'], 'created': r['created'], 'updated': r['updated'], 'audio_efface_le': '',
           'informes_le': r.get('informes_le') or '', 'informes_par': r.get('informes_par') or ''}
    # 5.6.113 (conservation) : plus de date d'effacement automatique ; l'audio reste jusqu'à « Supprimer l'audio »
    if detail:
        vue['notes'] = [dict(n) for n in desk.db.execute('SELECT id, t_ms, texte FROM reunions56113_notes WHERE reunion=? ORDER BY t_ms, id', (r['id'],))]
        vue['transcription'] = [{'rang': x['rang'], 'debut_ms': x['debut_ms'], 'texte': x['texte']} for x in
                                desk.db.execute("SELECT rang, debut_ms, texte FROM reunions56113_morceaux WHERE reunion=? AND etat='transcrit' ORDER BY rang", (r['id'],))]
        vue['recus'] = [x[0] for x in desk.db.execute('SELECT rang FROM reunions56113_morceaux WHERE reunion=? ORDER BY rang', (r['id'],))]
        vue['proposition'] = json.loads(r['proposition']) if r['proposition'] else None
        vue['compte_rendu'] = json.loads(r['compte_rendu']) if r['compte_rendu'] else None
    return vue


def liste(desk, qui):
    compte, role = _acteur(qui)
    if not schema_present(desk):
        return {'reunions': []}
    rows = desk.db.execute('SELECT * FROM reunions56113 WHERE owner=? ORDER BY updated DESC LIMIT 200', (compte,)).fetchall()
    return {'reunions': [_vue(desk, dict(r)) for r in rows if _dossier_lisible(desk, (compte, role), r['matter'])],
            'usage_octets': usage_audio(desk, compte), 'quota_octets': quota(desk)['go'] * 1_000_000_000}


def detail(desk, qui, ident):
    return {'reunion': _vue(desk, charger(desk, qui, ident), detail=True)}


# ------------------------------------------------------------------------------------------------ page
def page_html(desk, auth, prefix, env, args):
    from .dictee56110 import audio_actif
    pret = audio_actif(desk.c)
    etat = ('<p class="r113-etat-moteur" data-r113-moteur="pret">Transcription locale prête.</p>' if pret else
            '<p class="r113-etat-moteur r113-alerte" data-r113-moteur="absent" role="note">Aucune transcription locale n’est réglée : vous pouvez enregistrer, la '
            'transcription commencera quand la dictée sur ce poste sera activée (Paramètres › Voix).</p>')
    return ('<section class="r113" data-r113 data-r113-dossier="%s" aria-labelledby="r113-titre"><h1 id="r113-titre">Réunions</h1>'
            '<p class="r113-local" role="note">%s Les intervenants ne sont pas identifiés. Aucune échéance n’est inscrite à l’agenda sans votre décision.</p>%s'
            '<div class="r113-grille"><div class="r113-liste-zone"><h2>Nouvelle réunion</h2><div data-r113-nouvelle></div><h2>Mes réunions</h2>'
            '<ul class="r113-liste" data-r113-liste aria-live="polite"></ul></div><div class="r113-detail" data-r113-detail tabindex="-1"></div></div>'
            '<p class="r113-statut" role="status" data-r113-statut></p>%s</section><script defer src="%s"></script>') % (
        e(str(args.get('dossier') or '')[:80], quote=True), e(LOCAL), etat, _quota_html(desk, env), e(prefix + '/static/v56113-reunions.js', quote=True))


def _quota_html(desk, env):
    """Administrateur : quota d'audio par compte (défaut 5 Go). Les autres voient leur usage dans la liste."""
    from .web567 import actor
    if actor(env)[1] != 'administrateur':
        return ''
    q = quota(desk)
    return ('<details class="r113-quota"><summary>Quota d’audio des réunions (administrateur)</summary>'
            '<form class="m5-form" data-api="m56113/reunions/quota" data-reload><input type="hidden" name="revision" value="%d">'
            '<label>Audio gardé par compte, en Go<input type="number" name="go" min="1" max="200" value="%d"></label>'
            '<p class="r113-note">Au-delà, un nouvel enregistrement est refusé jusqu’à la suppression d’audio déjà transcrit ; un enregistrement est aussi '
            'refusé si le disque du serveur est presque plein.</p><button class="ax-btn" type="submit">Enregistrer</button><p role="status" class="m5-status"></p>'
            '</form></details>') % (q['revision'], q['go'])


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if role not in ROLES:
        return False
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    if method == 'POST' and reste == 'quota':
        return role == 'administrateur'
    return method == 'POST' and reste in ECRITURES


def _out(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _corps(env, auth, limite):
    import hmac
    if env.get('HTTP_ORIGIN') != auth['origin'] or not hmac.compare_digest(env.get('HTTP_X_CSRF_TOKEN', ''), auth['csrf']):
        raise Stop('origine_ou_csrf_refuse')
    try:
        longueur = int(env.get('CONTENT_LENGTH', '0') or 0)
    except ValueError:
        raise Stop('requete_trop_longue') from None
    if longueur > limite or longueur < 0:
        raise Stop('requete_trop_longue')
    if env.get('CONTENT_TYPE', '').split(';')[0] != 'application/json':
        raise Stop('json_requis')
    try:
        data = json.loads(env['wsgi.input'].read(longueur).decode('utf-8') or '{}')
    except (ValueError, UnicodeError):
        raise Stop('json_invalide') from None
    if not isinstance(data, dict):
        raise Stop('objet_json_requis')
    return data


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    qui = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(qui[1], method, name):
            raise Stop('introuvable' if method in ('GET', 'HEAD') or reste not in ECRITURES else 'role_insuffisant')
        if method in ('GET', 'HEAD'):
            if reste == 'liste':
                return _out(liste(desk, qui))
            return _out(detail(desk, qui, args.get('id')))
        d = _corps(env, auth, MAX_CORPS if reste == 'morceau' else MAX_POST)
        i, rev, cle = d.get('id'), d.get('revision'), d.get('cle')
        if reste == 'creer':
            out = creer(desk, qui, d.get('titre'), d.get('dossier'), d.get('source'), cle, d.get('informes') is True)
        elif reste == 'rattacher':
            out = rattacher(desk, qui, i, d.get('dossier'), rev, cle)
        elif reste == 'morceau':
            out = morceau(desk, qui, i, d.get('rang'), d.get('debut_ms'), d.get('donnees'), cle)
        elif reste == 'terminer':
            out = terminer(desk, qui, i, d.get('morceaux'), rev, cle, d.get('rangs'))
        elif reste == 'note':
            out = noter(desk, qui, i, d.get('t_ms'), d.get('texte'), cle)
        elif reste == 'reprendre':
            out = reprendre(desk, qui, i, rev, cle)
        elif reste == 'generer':
            out = generer(desk, qui, i, rev, cle)
        elif reste == 'valider':
            out = valider(desk, qui, i, d.get('compte_rendu'), rev, cle)
        elif reste == 'ranger':
            out = ranger(desk, qui, i, rev, cle)
        elif reste == 'quota':
            out = regler_quota(desk, qui, d.get('go'), d.get('revision'))
        elif reste == 'supprimer-audio':
            out = supprimer_audio(desk, qui, i, rev, cle)
        else:
            out = supprimer(desk, qui, i, rev, d.get('confirmation'), cle)
        return _out(out)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('acteur_requis', 'dossier_reserve'):
            code = 'introuvable'
        if code in MESSAGES:
            corps = {'error': code, 'message': MESSAGES[code]}
            if code == 'morceaux_manquants':   # rangs à renvoyer par la page
                corps['manquants'] = [int(x) for x in str(ex).split(':', 1)[1].split(',') if x.isdigit()] if ':' in str(ex) else []
            return _out(corps, STATUTS.get(code, '422 Unprocessable Entity'))
        from .erreurs5634 import explain
        return _out({'error': code, 'message': explain(code)}, '422 Unprocessable Entity')
