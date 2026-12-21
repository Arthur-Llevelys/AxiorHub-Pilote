"""5.6.117 (lot B, B3) : revue tabulaire des documents dans la fiche du dossier (sous-vue « Revue » de l'onglet Fichiers).

Décision (cahier 5.6.117, B3, validé le 2026-12-04) : pas de nouvelle page. Dans Fichiers, la sous-vue « Revue » montre une ligne par document
du dossier et une colonne par question du cabinet. Chaque cellule donne une réponse courte, la source qui ouvre le passage dans le lecteur du
dossier (``citations56117``) et un état :

- **Vérifié dans la source** : la réponse s'appuie sur un extrait retrouvé mot pour mot dans la version actuelle de la pièce (contrôle mécanique) ;
- **À relire** : extrait non retrouvé, pièce modifiée depuis la réponse, correction de l'avocat faite sur une version antérieure ;
- **Absent des documents lus** : la pièce, lue EN ENTIER, ne traite pas la question ;
- **Document non lu** : la pièce n'a pas de texte exploitable (reçue, en lecture, OCR nécessaire, erreur : ``etatdoc56117``) ;
- **Indéterminé** : réponse impossible à établir, ou pièce lue en partie (l'absence n'est alors jamais affirmée).

Garanties :
- **jamais « absent » sur un document illisible ou lu en partie** : ni par le modèle (réponse ramenée à « Indéterminé »), ni par une correction
  de l'avocat (refusée avec une explication) ;
- **corrections de l'avocat gardées** : réponse, état, motif obligatoire, auteur, date, version de la pièce ; chaque écriture (remplissage ou
  correction) va dans l'historique (``revue56117_historique``) avec l'avant et l'après. Un nouveau remplissage ne touche jamais une correction ;
- **une nouvelle version d'un document ne remet en cause que les cellules qui en dépendent** : chaque cellule garde la version de SA pièce ;
  l'état se calcule à la lecture (aucune écriture pendant l'affichage) et « Remplir » ne reprend que les documents dont une cellule manque ou
  dépend d'une ancienne version ;
- **remplissage en arrière-plan** par le modèle configuré du dossier (``chaine5689.appeler`` : politique des données, pause, budget, routage),
  travail ``revue56117_remplir`` en file : aucune inférence dans la requête web. IA en pause (cabinet ou dossier), hors horaires ou documents
  fermés à l'IA (« Ce que l'IA peut voir ») : rien n'est lancé et la raison est dite. Une pause survenue pendant le travail le suspend (reprise
  par le moteur des travaux, sans refaire les documents déjà remplis) ;
- **droits** : dossier absent ou réservé : même 404 neutre ; écritures : avocat et administrateur ; POST protégés (origine, CSRF), clé
  d'idempotence, révision attendue (409), audit.

Questions : deux jeux d'exemples (conseil, contentieux), modifiables par le cabinet (une question par ligne, « Question | ce qu'il faut
chercher »). Le jeu du dossier se choisit dans la vue (défaut : contentieux pour un dossier contentieux, conseil sinon). Une question dont le
libellé change devient une nouvelle question : ses anciennes cellules restent en base, non affichées.

Limites : une cellule s'appuie sur une seule pièce (sa ligne) ; le texte transmis au modèle est borné (``LIMITE_TEXTE``) : au-delà, la pièce est
« lue en partie » pour cette réponse ; la qualité des réponses dépend du modèle et n'est pas mesurée ici.
"""
from html import escape as e
import hashlib
import json
from pathlib import PurePosixPath
import re
import sqlite3
import uuid

from .common import Stop, fold
from . import citations56117 as C
from . import etatdoc56117 as ED
from . import paliers56128 as P

PREFIXE = 'm56117/revue/'
JOB = 'revue56117_remplir'
LECTURES = ('grille', 'demande', 'export')   # 5.6.126 (lot RT) : exports Excel et Word
ECRITURES = ('remplir', 'corriger', 'jeu', 'questions')
ROLES_ACTION = ('administrateur', 'avocat')
MAX_POST = 40_000
MAX_LIGNES = 500          # 5.6.126 (lot RT) : 500 pièces par revue (150 avant)
MAX_QUESTIONS = 12
LIMITE_TEXTE = 40_000
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,120}$')

JEUX = {
    'conseil': ('Conseil', (
        ('changement_controle', 'Changement de contrôle', 'Clause de changement de contrôle : existe-t-elle, et que prévoit-elle (agrément, résiliation, information) ?'),
        ('duree', 'Durée', 'Durée du contrat, date d’effet, renouvellement ou tacite reconduction.'),
        ('resiliation', 'Résiliation', 'Conditions et préavis de résiliation, cas de résiliation anticipée.'),
        ('garantie', 'Garantie', 'Garanties données (passif, conformité, vices), plafonds et durées.'),
        ('montant', 'Montant', 'Prix, montant ou rémunération, et modalités de paiement.'))),
    'contentieux': ('Contentieux', (
        ('pretention', 'Prétention', 'Ce que demande la partie qui produit ou rédige la pièce (montants, condamnations).'),
        ('moyen', 'Moyen', 'Fondement juridique ou argument invoqué.'),
        ('piece', 'Pièce probante', 'Ce que la pièce prouve ou tend à prouver.'),
        ('contradiction', 'Contradiction', 'Passage qui contredit une autre pièce ou une déclaration du dossier.'))),
}
def tous_jeux(desk):
    """5.6.126 : jeux d'exemple (modifiables par le cabinet) et revues tabulaires des packs de compétences ACTIVÉS (colonnes d'origine, non
    modifiables ici ; elles disparaissent du choix si le pack est désactivé, le dossier revient alors au jeu par défaut)."""
    jeux = dict(JEUX)
    try:
        from .packs_competences56126 import jeux_revue
        jeux.update(jeux_revue(desk))
    except Exception:   # noqa: BLE001 — packs illisibles : jeux d'exemple seulement
        pass
    return jeux


ETATS = {'verifie': 'Vérifié dans la source', 'a_relire': 'À relire', 'absent': 'Absent des documents lus', 'non_lu': 'Document non lu',
         'indetermine': 'Indéterminé', 'a_examiner': 'Pas encore examiné'}
ETATS_CORRECTION = ('verifie', 'a_relire', 'absent', 'indetermine')
MOTIFS = {'extrait_non_retrouve': 'l’extrait proposé n’a pas été retrouvé dans la pièce',
          'lecture_partielle': 'pièce lue en partie : l’absence ne peut pas être affirmée',
          'nouvelle_version': 'nouvelle version du document depuis cette réponse',
          'correction_ancienne': 'nouvelle version du document depuis la correction de l’avocat',
          'sans_reponse': 'pas de réponse pour cette question',
          'piece_retiree': 'pièce retirée par l’avocat',
          'sans_extrait': 'réponse sans extrait de la pièce',
          'extrait_reformule': 'aucun extrait identique : passage proche de même sens selon l’IA, à vérifier',          # 5.6.128 (P1)
          'reformulation_non_verifiee': 'aucun extrait identique : passage proche que l’IA n’a pas pu juger, à relire',
          'sens_different': 'l’extrait proposé n’a pas été retrouvé et le passage le plus proche ne dit pas la même chose'}
JUGEMENTS_MAX = 3   # 5.6.128 (P1) : extraits non retrouvés soumis au jugement de sens, par document (coût borné sur 500 pièces)
DEMANDES = {'en_file': 'en file', 'en_cours': 'en cours', 'fait': 'terminé', 'bloque': 'non lancé', 'echec': 'échec'}

SYSTEME = ('Tu relis UNE pièce d’un dossier d’avocat pour remplir un tableau de revue. Pour chaque question fournie, rends un objet avec : '
           '« question » (l’identifiant fourni), « statut » (« trouve », « absent » ou « indetermine »), « reponse » (au plus trente mots, en '
           'français) et « extrait » (copie MOT POUR MOT d’un passage de la pièce, au moins une phrase, qui fonde la réponse). Règles : '
           'n’invente rien ; « trouve » seulement avec un extrait recopié exactement ; « absent » si la pièce ne traite pas la question ; '
           '« indetermine » si la pièce est ambiguë ou si le texte transmis est incomplet (champ « texte_incomplet »). Réponds uniquement par '
           'l’objet JSON {"reponses": [...]}.')
SORTIE = {'type': 'object', 'required': ['reponses'], 'properties': {'reponses': {'type': 'array', 'items': {
    'type': 'object', 'required': ['question', 'statut'], 'properties': {
        'question': {'type': 'string'}, 'statut': {'type': 'string', 'enum': ['trouve', 'absent', 'indetermine']},
        'reponse': {'type': 'string'}, 'extrait': {'type': 'string'}}}}}}

EXPORT = (('dossiers', 'revue_des_documents', 'revue56117_cellules', 'desk.sqlite3', 'matter'),
          ('dossiers', 'historique_de_la_revue', 'revue56117_historique', 'desk.sqlite3', 'matter'),
          ('dossiers', 'jeu_de_questions_des_dossiers', 'revue56117_dossiers', 'desk.sqlite3', 'matter'),
          ('modeles', 'questions_de_revue_du_cabinet', 'revue56117_jeux', 'desk.sqlite3', None))
EXPORT_EXCLUES = (('revue56117_ops', 'Suivi technique du logiciel (reçus d’idempotence de la revue), sans contenu propre au cabinet.'),
                  ('revue56117_demandes', 'Suivi technique des demandes de remplissage (file de travaux) ; les réponses sont exportées avec la revue.'))

SCHEMA = '''
CREATE TABLE IF NOT EXISTS revue56117_jeux(jeu TEXT PRIMARY KEY, questions TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, maj_par TEXT NOT NULL,
  maj_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revue56117_dossiers(matter TEXT PRIMARY KEY, jeu TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, maj_par TEXT NOT NULL,
  maj_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revue56117_cellules(matter TEXT NOT NULL, document TEXT NOT NULL, question TEXT NOT NULL, libelle TEXT NOT NULL DEFAULT '',
  reponse TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
  version_doc TEXT NOT NULL DEFAULT '', lu_en_partie INTEGER NOT NULL DEFAULT 0, modele TEXT NOT NULL DEFAULT '', demande TEXT NOT NULL DEFAULT '',
  rempli_le TEXT NOT NULL DEFAULT '', correction TEXT NOT NULL DEFAULT '', correction_etat TEXT NOT NULL DEFAULT '',
  correction_source TEXT NOT NULL DEFAULT '', correction_motif TEXT NOT NULL DEFAULT '', correction_version TEXT NOT NULL DEFAULT '',
  corrige_par TEXT NOT NULL DEFAULT '', corrige_le TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(matter, document, question));
CREATE TABLE IF NOT EXISTS revue56117_historique(id INTEGER PRIMARY KEY AUTOINCREMENT, matter TEXT NOT NULL, document TEXT NOT NULL DEFAULT '',
  question TEXT NOT NULL DEFAULT '', nature TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0, avant TEXT NOT NULL DEFAULT '{}',
  apres TEXT NOT NULL DEFAULT '{}', acteur TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '', le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS revue56117_historique_cellule ON revue56117_historique(matter, document, question, id);
CREATE TABLE IF NOT EXISTS revue56117_demandes(id TEXT PRIMARY KEY, matter TEXT NOT NULL, acteur TEXT NOT NULL, role TEXT NOT NULL, jeu TEXT NOT NULL,
  documents TEXT NOT NULL DEFAULT '[]', questions TEXT NOT NULL DEFAULT '[]', faits TEXT NOT NULL DEFAULT '[]', etat TEXT NOT NULL DEFAULT 'en_file',
  motif TEXT NOT NULL DEFAULT '', job_id INTEGER NOT NULL DEFAULT 0, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS revue56117_demandes_dossier ON revue56117_demandes(matter, etat);
CREATE TABLE IF NOT EXISTS revue56117_ops(acteur TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL, etat TEXT NOT NULL,
  resultat TEXT NOT NULL DEFAULT '{}', le TEXT NOT NULL, PRIMARY KEY(acteur, cle));
'''
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict',
           'cle_reutilisee': '409 Conflict', 'operation_en_cours': '409 Conflict', 'ia_en_pause': '409 Conflict', 'ia_en_pause_dossier': '409 Conflict',
           'hors_horaires': '409 Conflict', 'documents_fermes_a_ia': '409 Conflict', 'remplissage_en_cours': '409 Conflict',
           'requete_trop_longue': '413 Payload Too Large', 'controle_acces_indisponible': '503 Service Unavailable', 'file_attente_pleine': '503 Service Unavailable'}
MESSAGES = {
    'introuvable': 'Dossier ou document introuvable, ou non accessible avec vos droits.',
    'role_insuffisant': 'Seuls l’avocat et l’administrateur modifient la revue.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.',
    'version_perimee': 'Cette cellule ou ce réglage a changé entre-temps : rechargez la page. Rien n’a été modifié.',
    'cle_reutilisee': 'Cette demande a déjà servi pour une autre action : rechargez la page.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'operation_en_cours': 'Cette action est déjà en cours : patientez puis rechargez la page.',
    'ia_en_pause': 'IA en pause : aucun remplissage n’a été lancé. Reprenez l’IA, puis relancez « Remplir la revue ».',
    'ia_en_pause_dossier': 'IA en pause sur ce dossier : aucun remplissage n’a été lancé.',
    'hors_horaires': 'En dehors des horaires de l’IA fixés par le cabinet : aucun remplissage n’a été lancé.',
    'documents_fermes_a_ia': 'Les documents sont fermés à l’IA (Paramètres › Ce que l’IA peut voir) : aucun remplissage n’a été lancé.',
    'remplissage_en_cours': 'Un remplissage de la revue est déjà en cours pour ce dossier : son avancement s’affiche dans la vue.',
    'aucun_document': 'Aucun document lisible à remplir : les cellules sont déjà à jour, ou les documents ne sont pas encore lus.',
    'jeu_inconnu': 'Jeu de questions inconnu.',
    'questions_requises': 'Indiquez au moins une question (une par ligne).',
    'trop_de_questions': 'Douze questions au plus par jeu.',
    'question_inconnue': 'Question inconnue : rechargez la page.',
    'document_inconnu': 'Document inconnu dans ce dossier : rechargez la page.',
    'etat_invalide': 'État inconnu.',
    'motif_requis': 'Indiquez le motif de la correction (il est conservé avec elle).',
    'reponse_requise': 'Indiquez la réponse corrigée.',
    'absent_interdit': 'Ce document n’a pas été lu en entier : il ne permet pas de conclure à l’absence. Choisissez « Indéterminé » ou « À relire ».',
    'extrait_introuvable': 'Le passage indiqué n’a pas été retrouvé dans la version actuelle de la pièce : copiez-le tel qu’il figure dans le document.',
    'requete_trop_longue': 'Demande trop longue.',
    'controle_acces_indisponible': 'Contrôle des accès indisponible : réessayez dans un instant. Rien n’a été affiché ni modifié.',
    'file_attente_pleine': 'La file des travaux est pleine : réessayez dans un moment.',
}


# ------------------------------------------------------------------------------------------------ schéma, droits, idempotence
def ensure_schema(desk):
    """Démarrage (``Desk._prepare``) ; filet de sécurité des écritures. Sans changement : aucune écriture."""
    C.ensure_schema(desk)
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def message(code):
    return MESSAGES.get(code, 'Demande refusée.')


def _acces(desk, acteur, mid):
    """Acteur normalisé et dossier, ou le même 404 neutre (absent, réservé, registre illisible)."""
    from . import acces5697
    from .dossier5624 import _matter
    mid = str(mid or '')[:80]
    try:
        a = acces5697.exiger(desk, acteur, dossier_id=mid)
        m = _matter(desk, mid)
    except Stop as ex:
        if str(ex) == 'controle_acces_indisponible':
            raise
        raise Stop('introuvable') from None
    return a, m


def _executer(desk, compte, cle, parametres, fn):
    """Une commande = un effet : même clé et mêmes paramètres → même reçu ; autre usage de la clé → ``cle_reutilisee`` (409)."""
    cle = str(cle or '')
    if not CLE.match(cle):
        raise Stop('cle_requise')
    trace = hashlib.sha256(json.dumps(parametres, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    row = desk.db.execute('SELECT empreinte, etat, resultat FROM revue56117_ops WHERE acteur=? AND cle=?', (compte, cle)).fetchone()
    if row:
        if row[0] != trace:
            raise Stop('cle_reutilisee')
        if row[1] == 'fait':
            return {**json.loads(row[2]), 'rejoue': True}
        raise Stop('operation_en_cours')
    desk.db.execute("INSERT INTO revue56117_ops(acteur,cle,empreinte,etat,le) VALUES(?,?,?,'en_cours',?)", (compte, cle, trace, desk.now()))
    desk.db.commit()
    try:
        out = fn()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        desk.db.execute('DELETE FROM revue56117_ops WHERE acteur=? AND cle=?', (compte, cle))   # refus : rien n'a été fait, la clé reste utilisable
        desk.db.commit()
        raise
    desk.db.execute("UPDATE revue56117_ops SET etat='fait', resultat=? WHERE acteur=? AND cle=?", (json.dumps(out, ensure_ascii=False, default=str), compte, cle))
    desk.db.commit()
    return out


def _historique(desk, mid, document, question, nature, revision, avant, apres, acteur, motif=''):
    desk.db.execute('INSERT INTO revue56117_historique(matter,document,question,nature,revision,avant,apres,acteur,motif,le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (mid, document, question, nature, int(revision or 0), json.dumps(avant or {}, ensure_ascii=False, default=str),
                     json.dumps(apres or {}, ensure_ascii=False, default=str), acteur, motif[:1000], desk.now()))


# ------------------------------------------------------------------------------------------------ questions du cabinet
def _slug(texte):
    return re.sub(r'[^a-z0-9]+', '_', fold(texte)).strip('_')[:30] or 'question'


def questions(desk, jeu):
    """(questions effectives du jeu [{id, libelle, consigne}], révision) : celles du cabinet si elles ont été modifiées, sinon les exemples."""
    jeux = tous_jeux(desk)
    if jeu not in jeux:
        raise Stop('jeu_inconnu')
    row = None
    if _table(desk, 'revue56117_jeux'):
        row = desk.db.execute('SELECT questions, revision FROM revue56117_jeux WHERE jeu=?', (jeu,)).fetchone()
    if row:
        try:
            liste = [q for q in json.loads(row['questions']) if isinstance(q, dict) and q.get('id') and q.get('libelle')]
        except ValueError:
            liste = []
        if liste:
            return liste, int(row['revision'])
    return [{'id': i, 'libelle': l, 'consigne': c} for i, l, c in jeux[jeu][1]], 0


def _texte_questions(liste):
    return '\n'.join('%s | %s' % (q['libelle'], q.get('consigne') or '') if q.get('consigne') else q['libelle'] for q in liste)


def lire_questions_saisies(texte, anciennes, jeu):
    """Lignes « Question | ce qu'il faut chercher » → questions ; un libellé inchangé garde son identifiant (ses cellules restent liées)."""
    connues = {fold(q['libelle']).strip(): q['id'] for q in anciennes}
    out, vus = [], set()
    for ligne in str(texte or '').splitlines():
        if not ligne.strip():
            continue
        libelle, _, consigne = ligne.partition('|')
        libelle, consigne = re.sub(r'\s+', ' ', libelle).strip()[:80], re.sub(r'\s+', ' ', consigne).strip()[:300]
        if not libelle:
            continue
        ident = connues.get(fold(libelle).strip()) or '%s_%s_%s' % (jeu[:3], _slug(libelle), hashlib.sha256(libelle.encode()).hexdigest()[:6])
        if ident in vus:
            continue
        vus.add(ident)
        out.append({'id': ident, 'libelle': libelle, 'consigne': consigne})
    if not out:
        raise Stop('questions_requises')
    if len(out) > MAX_QUESTIONS:
        raise Stop('trop_de_questions')
    return out


def enregistrer_questions(desk, acteur, jeu, texte, revision, cle, retablir=False):
    """POST : questions du cabinet pour un jeu (révision attendue ; l'ancienne liste va dans l'historique, rien n'est supprimé)."""
    from . import acces5697
    a = acces5697.acteur_de(acteur)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    if jeu not in JEUX:
        raise Stop('jeu_inconnu')
    ensure_schema(desk)
    anciennes, rev = questions(desk, jeu)
    nouvelles = [{'id': i, 'libelle': l, 'consigne': c} for i, l, c in JEUX[jeu][1]] if retablir else lire_questions_saisies(texte, anciennes, jeu)

    def faire():
        actuelles, courante = questions(desk, jeu)
        if str(revision) != str(courante):
            raise Stop('version_perimee')
        quand = desk.now()
        desk.db.execute('INSERT INTO revue56117_jeux(jeu,questions,revision,maj_par,maj_le) VALUES(?,?,?,?,?) ON CONFLICT(jeu) DO UPDATE SET '
                        'questions=excluded.questions, revision=revue56117_jeux.revision+1, maj_par=excluded.maj_par, maj_le=excluded.maj_le',
                        (jeu, json.dumps(nouvelles, ensure_ascii=False), courante + 1, a.compte, quand))
        _historique(desk, '', '', '', 'questions_' + jeu, courante + 1, {'questions': actuelles}, {'questions': nouvelles}, a.compte)
        desk.db.commit()
        desk.audit('revue56117_questions', {'jeu': jeu, 'questions': len(nouvelles), 'par': a.compte})
        return {'jeu': jeu, 'questions': len(nouvelles), 'message': 'Questions du cabinet enregistrées (%s).' % JEUX[jeu][0].lower()}
    return _executer(desk, a.compte, cle, {'n': 'questions', 'j': jeu, 'q': nouvelles, 'r': str(revision)}, faire)


def jeu_du_dossier(desk, acteur, mid):
    """(jeu, révision) : celui choisi pour le dossier, sinon contentieux pour un dossier contentieux, conseil sinon."""
    if _table(desk, 'revue56117_dossiers'):
        row = desk.db.execute('SELECT jeu, revision FROM revue56117_dossiers WHERE matter=?', (mid,)).fetchone()
        if row and row['jeu'] in tous_jeux(desk):
            return row['jeu'], int(row['revision'])
    try:
        from .dossiers5697 import lire
        nature = lire(desk, acteur, mid).get('nature')
    except Exception:   # noqa: BLE001 — dossier hors registre : jeu conseil par défaut
        nature = ''
    return ('contentieux' if nature == 'contentieux' else 'conseil'), 0


def choisir_jeu(desk, acteur, mid, jeu, revision, cle):
    a, m = _acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    jeux = tous_jeux(desk)
    if jeu not in jeux:
        raise Stop('jeu_inconnu')
    ensure_schema(desk)

    def faire():
        _, courante = jeu_du_dossier(desk, a, m['id'])
        if str(revision) != str(courante):
            raise Stop('version_perimee')
        desk.db.execute('INSERT INTO revue56117_dossiers(matter,jeu,revision,maj_par,maj_le) VALUES(?,?,?,?,?) ON CONFLICT(matter) DO UPDATE SET '
                        'jeu=excluded.jeu, revision=revue56117_dossiers.revision+1, maj_par=excluded.maj_par, maj_le=excluded.maj_le',
                        (m['id'], jeu, courante + 1, a.compte, desk.now()))
        desk.db.commit()
        desk.audit('revue56117_jeu', {'matter': m['id'], 'jeu': jeu, 'par': a.compte})
        return {'jeu': jeu, 'message': 'Questions « %s » retenues pour ce dossier.' % jeux[jeu][0]}
    return _executer(desk, a.compte, cle, {'n': 'jeu', 'd': m['id'], 'j': jeu, 'r': str(revision)}, faire)


# ------------------------------------------------------------------------------------------------ état des cellules (calculé à la lecture)
def _json_ou(valeur, defaut):
    try:
        v = json.loads(valeur) if valeur else defaut
    except ValueError:
        return defaut
    return v if isinstance(v, type(defaut)) else defaut


def cellules(desk, mid):
    if not _table(desk, 'revue56117_cellules'):
        return {}
    return {(r['document'], r['question']): dict(r) for r in desk.db.execute('SELECT * FROM revue56117_cellules WHERE matter=?', (mid,))}


def etat_cellule(cel, st, retiree=False):
    """État affiché d'une cellule, d'après la cellule enregistrée et l'état ACTUEL de sa pièce. Rend un dict : ``etat``, ``libelle``,
    ``motif``, ``reponse``, ``source`` (citation ancrée ou None), ``correction`` (dict ou None), ``revision``."""
    out = {'etat': 'a_examiner', 'motif': '', 'reponse': '', 'source': None, 'correction': None, 'revision': int(cel['revision']) if cel else 0,
           'remplie': bool(cel and cel.get('etat'))}
    version = (st or {}).get('version') or ''
    if cel and cel.get('correction_etat'):
        out['correction'] = {'reponse': cel['correction'], 'etat': cel['correction_etat'], 'motif': cel['correction_motif'], 'par': cel['corrige_par'],
                             'le': cel['corrige_le'], 'source': _json_ou(cel.get('correction_source'), {}) or None,
                             'a_jour': bool(version) and cel['correction_version'] == version}
    if not st or not st.get('lisible'):
        out.update(etat='non_lu', motif=(st or {}).get('motif') or ((st or {}).get('libelle') or 'document non lu').lower())
        return _libelle(out)
    if retiree:
        out.update(etat='a_relire', motif=MOTIFS['piece_retiree'])
        return _libelle(out)
    corr = out['correction']
    if corr:
        if corr['a_jour']:
            out.update(etat=corr['etat'], reponse=corr['reponse'], source=corr['source'], motif='')
            if corr['etat'] == 'absent' and not st.get('complet'):
                out.update(etat='indetermine', motif=MOTIFS['lecture_partielle'])
            return _libelle(out)
        out.update(etat='a_relire', motif=MOTIFS['correction_ancienne'], reponse=cel.get('reponse') or corr['reponse'])
        return _libelle(out)
    if not out['remplie']:
        return _libelle(out)
    out.update(reponse=cel['reponse'], etat=cel['etat'], motif=MOTIFS.get(cel['motif'], cel['motif']))
    source = _json_ou(cel.get('source'), {}) or None
    out['source'] = source
    if cel['version_doc'] != version:
        out.update(etat='a_relire', motif=MOTIFS['nouvelle_version'])
    elif out['etat'] == 'absent' and (not st.get('complet') or cel.get('lu_en_partie')):
        out.update(etat='indetermine', motif=MOTIFS['lecture_partielle'])
    return _libelle(out)


def _libelle(out):
    out['libelle'] = ETATS[out['etat']]
    return out


def grille(desk, acteur, mid, index=None):
    """GET : la revue du dossier (lecture seule) : jeu, questions, une ligne par document avec son état de lecture et ses cellules."""
    a, m = _acces(desk, acteur, mid)
    from .recherche5695 import pieces_ecartees
    jeu, rev_jeu = jeu_du_dossier(desk, a, m['id'])
    qs, rev_q = questions(desk, jeu)
    etats = ED.etats_dossier(desk, m['id'], index)
    ecartees = pieces_ecartees(desk, m['id'])
    cels = cellules(desk, m['id'])
    lignes = []
    for chemin, st in list(etats.items())[:MAX_LIGNES]:
        lignes.append({'document': st, 'cellules': [{'question': q['id'], **etat_cellule(cels.get((chemin, q['id'])), st, chemin in ecartees)} for q in qs]})
    return {'dossier': m['id'], 'jeu': jeu, 'jeu_libelle': tous_jeux(desk)[jeu][0], 'revision_jeu': rev_jeu, 'questions': qs, 'revision_questions': rev_q,
            'lignes': lignes, 'total': len(etats), 'tronque': len(etats) > MAX_LIGNES, 'demande': demande_en_cours(desk, m['id']),
            'empechement': empechement(desk, m['id'])}


# ------------------------------------------------------------------------------------------------ remplissage (demande, puis travail en file)
def empechement(desk, mid=''):
    """Raison connue avant tout lancement ('' : rien n'empêche) : pause de l'IA, pause du dossier, horaires, documents fermés à l'IA."""
    from . import pause5629
    if desk.settings(pause5629.PAUSE_IA, False):
        return 'ia_en_pause'
    if mid and pause5629.is_paused(desk, mid):
        return 'ia_en_pause_dossier'
    try:
        from .horaires_ia5689 import code_horaire
        if code_horaire(desk, matter=str(mid or ''), automatic=False):
            return 'hors_horaires'
    except Exception:   # noqa: BLE001 — planning illisible : pas de blocage horaire (comme les autres demandes de la personne)
        pass
    from .vueia5688 import blocked
    if blocked(desk, 'documents'):
        return 'documents_fermes_a_ia'
    return ''


def demande_en_cours(desk, mid):
    if not _table(desk, 'revue56117_demandes'):
        return None
    r = desk.db.execute("SELECT * FROM revue56117_demandes WHERE matter=? ORDER BY cree_le DESC, rowid DESC LIMIT 1", (mid,)).fetchone()
    return _public_demande(r) if r else None


def _public_demande(r):
    docs, faits = _json_ou(r['documents'], []), _json_ou(r['faits'], [])
    return {'id': r['id'], 'etat': r['etat'], 'etat_libelle': DEMANDES.get(r['etat'], r['etat']), 'motif': r['motif'], 'documents': len(docs),
            'faits': len(faits), 'cree_le': r['cree_le'], 'maj_le': r['maj_le'], 'job_id': int(r['job_id'] or 0)}


def a_remplir(desk, mid, qs, etats, mode='manquantes'):
    """Documents lisibles à (re)remplir : tous (« tout reprendre »), ou ceux dont une cellule manque ou dépend d'une ancienne version."""
    cels = cellules(desk, mid)
    out = []
    for chemin, st in etats.items():
        if not st['lisible']:
            continue
        if mode == 'tout' or any((chemin, q['id']) not in cels or not cels[(chemin, q['id'])]['etat']
                                 or cels[(chemin, q['id'])]['version_doc'] != st['version'] for q in qs):
            out.append(chemin)
    return out


def remplir(desk, acteur, mid, mode, documents, cle):
    """POST « Remplir la revue » : demande enregistrée puis travail en file (aucun appel au modèle ici). IA en pause : rien n'est lancé."""
    a, m = _acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    mode = 'tout' if mode == 'tout' else 'manquantes'
    choisis = [str(x)[:1000] for x in documents][:MAX_LIGNES] if isinstance(documents, list) else []

    def faire():
        code = empechement(desk, m['id'])
        if code:
            raise Stop(code)
        vivante = desk.db.execute("SELECT id FROM revue56117_demandes WHERE matter=? AND etat IN ('en_file','en_cours')", (m['id'],)).fetchone()
        if vivante:
            raise Stop('remplissage_en_cours')
        jeu, _ = jeu_du_dossier(desk, a, m['id'])
        qs, _ = questions(desk, jeu)
        etats = ED.etats_dossier(desk, m['id'], avec_signalements=False)
        if choisis and any(c not in etats for c in choisis):
            raise Stop('document_inconnu')
        docs = [c for c in a_remplir(desk, m['id'], qs, {k: v for k, v in etats.items() if not choisis or k in choisis}, mode)][:MAX_LIGNES]
        if not docs:
            raise Stop('aucun_document')
        ident = uuid.uuid4().hex
        quand = desk.now()
        # 5.6.118 (audit B05) : demande et travail validés ensemble, contrôle « déjà en cours » refait sous verrou d'écriture
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.execute('BEGIN IMMEDIATE')
        try:
            if desk.db.execute("SELECT 1 FROM revue56117_demandes WHERE matter=? AND etat IN ('en_file','en_cours')", (m['id'],)).fetchone():
                raise Stop('remplissage_en_cours')
            desk.db.execute("INSERT INTO revue56117_demandes(id,matter,acteur,role,jeu,documents,questions,etat,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,'en_file',?,?)",
                            (ident, m['id'], a.compte, a.role, jeu, json.dumps(docs, ensure_ascii=False), json.dumps([q['id'] for q in qs]), quand, quand))
            job = desk.enqueue(JOB, {'demande': ident, 'matter': m['id']}, priority=0, origin='user', transactional=True)
            desk.db.execute('UPDATE revue56117_demandes SET job_id=? WHERE id=?', (int(job or 0), ident))
            desk.db.commit()
        except BaseException:
            if desk.db.in_transaction:
                desk.db.rollback()
            raise
        desk.notify_queued(job, {'demande': ident, 'matter': m['id']})
        desk.audit('revue56117_remplissage_demande', {'matter': m['id'], 'id': ident, 'documents': len(docs), 'questions': len(qs), 'par': a.compte})
        return {'id': ident, 'etat': 'en_file', 'documents': len(docs),
                'message': 'Remplissage lancé en arrière-plan pour %d document%s : l’avancement s’affiche dans la vue.' % (len(docs), '' if len(docs) == 1 else 's')}
    return _executer(desk, a.compte, cle, {'n': 'remplir', 'd': m['id'], 'm': mode, 'c': choisis}, faire)


def lire_demande(desk, acteur, mid, ident):
    a, m = _acces(desk, acteur, mid)
    if not _table(desk, 'revue56117_demandes'):
        raise Stop('introuvable')
    r = desk.db.execute('SELECT * FROM revue56117_demandes WHERE id=? AND matter=?', (str(ident or ''), m['id'])).fetchone()
    if not r:
        raise Stop('introuvable')
    return _public_demande(r)


def _modele(desk, matter):
    from .chaine5689 import modele_pour
    return modele_pour(desk, matter, 'legal_analysis')


def interpreter(data, qs, texte, version, chemin, complet, lu_en_partie, juge=None):
    """Sortie du modèle relue : questions connues seulement, statut fermé ; « trouvé » seulement avec un extrait retrouvé mot pour mot (sinon
    « à relire ») ; « absent » seulement sur une pièce lue en entier (sinon « indéterminé »). Rend {question: cellule}.

    5.6.128 (P1) : l'extrait retrouvé porte son palier (``exacte`` ou ``typographie``, ``paliers56128.ancrer_palier``). Un extrait non
    retrouvé dont un passage proche existe est soumis à ``juge(systeme, charge)`` (au plus ``JUGEMENTS_MAX`` par document) : la cellule
    reste « à relire », avec le passage proche montré et le motif « reformulé », « non jugé » ou « sens différent »."""
    attendues = {q['id'] for q in qs}
    jugements = [0]
    out = {}
    items = data.get('reponses') if isinstance(data, dict) and isinstance(data.get('reponses'), list) else []
    for item in items:
        if not isinstance(item, dict) or item.get('question') not in attendues or item['question'] in out:
            continue
        statut = item.get('statut') if item.get('statut') in ('trouve', 'absent', 'indetermine') else 'indetermine'
        reponse = re.sub(r'\s+', ' ', str(item.get('reponse') or '') if isinstance(item.get('reponse'), str) else '').strip()[:400]
        extrait = str(item.get('extrait') or '')[:C.EXTRAIT_MAX] if isinstance(item.get('extrait'), str) else ''
        cel = {'reponse': reponse, 'etat': 'indetermine', 'motif': '', 'source': None}
        if statut == 'trouve':
            anc = P.ancrer_palier(texte, extrait) if extrait else None   # 5.6.128 (P1) : exacte ou à la typographie près (code)
            if anc:
                pos = (anc['debut'], anc['fin'])
                cel.update(etat='verifie', source={'document': chemin, 'version': version, 'page': C.page_de(texte, pos[0]), 'debut': pos[0],
                                                    'fin': pos[1], 'extrait': texte[pos[0]:pos[1]][:C.EXTRAIT_MAX], 'palier': anc['palier']})
                cel['reponse'] = reponse or re.sub(r'\s+', ' ', texte[pos[0]:pos[1]])[:200]
            else:
                cel.update(etat='a_relire', motif='extrait_non_retrouve' if extrait else 'sans_extrait')
                proche = P.passage_proche(texte, extrait) if extrait else None
                if proche and juge is not None and jugements[0] < JUGEMENTS_MAX:
                    jugements[0] += 1
                    palier = P.palier_reformulation(P.juger(juge, extrait, proche['extrait']))
                    cel['motif'] = {'reformulee': 'extrait_reformule', 'non_verifiee': 'reformulation_non_verifiee'}.get(palier, 'sens_different')
                    if palier != 'introuvable':   # le passage proche est montré, jamais « vérifié »
                        cel['source'] = {'document': chemin, 'version': version, 'page': C.page_de(texte, proche['debut']),
                                         'debut': proche['debut'], 'fin': proche['fin'], 'extrait': extrait[:C.EXTRAIT_MAX], 'palier': palier}
        elif statut == 'absent':
            if complet and not lu_en_partie:
                cel.update(etat='absent', reponse=reponse or 'Non traité dans ce document.')
            else:
                cel.update(etat='indetermine', motif='lecture_partielle')
        out[item['question']] = cel
    for q in qs:
        out.setdefault(q['id'], {'reponse': '', 'etat': 'indetermine', 'motif': 'sans_reponse', 'source': None})
    return out


def _ecrire_cellules(desk, mid, chemin, qs, resultat, version, lu_en_partie, modele, demande, acteur):
    quand = desk.now()
    for q in qs:
        cel = resultat[q['id']]
        avant = desk.db.execute('SELECT * FROM revue56117_cellules WHERE matter=? AND document=? AND question=?', (mid, chemin, q['id'])).fetchone()
        source = json.dumps(cel['source'], ensure_ascii=False) if cel['source'] else ''
        desk.db.execute('INSERT INTO revue56117_cellules(matter,document,question,libelle,reponse,etat,motif,source,version_doc,lu_en_partie,modele,demande,rempli_le) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(matter,document,question) DO UPDATE SET libelle=excluded.libelle, '
                        'reponse=excluded.reponse, etat=excluded.etat, motif=excluded.motif, source=excluded.source, version_doc=excluded.version_doc, '
                        'lu_en_partie=excluded.lu_en_partie, modele=excluded.modele, demande=excluded.demande, rempli_le=excluded.rempli_le, '
                        'revision=revue56117_cellules.revision+1',
                        (mid, chemin, q['id'], q['libelle'], cel['reponse'], cel['etat'], cel['motif'], source, version, int(bool(lu_en_partie)),
                         modele[:120], demande, quand))
        rev = int(avant['revision']) + 1 if avant else 1
        _historique(desk, mid, chemin, q['id'], 'remplissage', rev,
                    {k: avant[k] for k in ('reponse', 'etat', 'motif', 'version_doc')} if avant else {},
                    {'reponse': cel['reponse'], 'etat': cel['etat'], 'motif': cel['motif'], 'version_doc': version}, acteur)


def _clore(desk, ident, etat, motif=''):
    if desk.db.in_transaction:
        desk.db.rollback()
    desk.db.execute('UPDATE revue56117_demandes SET etat=?, motif=?, maj_le=? WHERE id=?', (etat, motif[:500], desk.now(), ident))
    desk.db.commit()
    return {'demande': ident, 'etat': etat, 'motif': motif}


def job(desk, args):
    """Travail ``revue56117_remplir`` : droits de la personne relus, empêchements, puis une lecture de chaque pièce par le modèle configuré
    (ordre commun ``chaine5689.appeler``). Une pièce non lisible n'est pas envoyée (ses cellules restent « Document non lu »)."""
    from . import chaine5689, membres5650, pause5629
    from .index import DocumentIndex
    from .recherche5695 import pieces_ecartees
    from .reprise56109 import arret_central
    ensure_schema(desk)
    ident = str((args or {}).get('demande') or '')
    r = desk.db.execute('SELECT * FROM revue56117_demandes WHERE id=?', (ident,)).fetchone()
    if not r:
        raise Stop('demande_absente')
    if r['etat'] in ('fait', 'bloque', 'echec'):
        return {'demande': ident, 'etat': r['etat'], 'message': 'Demande déjà traitée ; aucune nouvelle inférence.'}
    compte, role, mid = r['acteur'], r['role'], r['matter']
    membres5650.set_viewer(membres5650.hidden_for(desk.c['state_dir'], compte, role))
    membres5650.set_author(compte)
    membres5650.set_viewer_role(role)
    index = None
    try:
        try:
            a, m = _acces(desk, (compte, role), mid)
        except Stop:
            return _clore(desk, ident, 'echec', 'Le dossier n’est plus accessible à la personne qui a demandé la revue.')
        desk.db.execute("UPDATE revue56117_demandes SET etat='en_cours', maj_le=? WHERE id=?", (desk.now(), ident))
        desk.db.commit()
        code = empechement(desk, mid)
        if code:
            return _clore(desk, ident, 'bloque', message(code))
        voulues = set(_json_ou(r['questions'], []))
        qs = [q for q in questions(desk, r['jeu'])[0] if q['id'] in voulues]
        if not qs:
            return _clore(desk, ident, 'echec', 'Les questions de la revue ont changé depuis la demande : relancez le remplissage.')
        etats = ED.etats_dossier(desk, mid, avec_signalements=False)
        ecartees = pieces_ecartees(desk, mid)
        faits = _json_ou(r['faits'], [])
        index = DocumentIndex(desk.c['state_dir'])
        modele = _modele(desk, mid)
        nom_modele = str((getattr(modele, 'cfg', None) or {}).get('model') or (getattr(modele, 'cfg', None) or {}).get('provider_id') or '')
        envoyes = 0
        for chemin in _json_ou(r['documents'], []):
            if chemin in faits:
                continue                                           # reprise après une pause : document déjà rempli par ce travail
            pause5629.checkpoint(desk)
            st = etats.get(chemin)
            doc = C.document_indexe(index, mid, chemin) if st and st['lisible'] and chemin not in ecartees else None
            if doc and doc[0]:
                texte, version = doc[0], doc[1]
                lu_en_partie = len(texte) > LIMITE_TEXTE
                charge = {'document': PurePosixPath(chemin).name, 'texte_incomplet': lu_en_partie or not st['complet'],
                          'texte': texte[:LIMITE_TEXTE], 'questions': [{'id': q['id'], 'question': q['libelle'], 'a_chercher': q.get('consigne') or ''} for q in qs]}
                data = chaine5689.appeler(desk, 'revue_documents', SYSTEME, charge, mid, modele=modele, purpose='legal_analysis', max_tokens=3000,
                                          schema=SORTIE, consigne='Revue des documents du dossier', owner=compte, role=role, labels=('dossier',))
                def juge(systeme, charge_juge):   # 5.6.128 (P1) : même chemin que la lecture (politique des données, pause, budget)
                    return chaine5689.appeler(desk, 'revue_reformulation', systeme, charge_juge, mid, modele=modele, purpose='legal_analysis',
                                              max_tokens=200, schema=P.SCHEMA_JUGE, consigne='Revue des documents : sens d’une citation',
                                              owner=compte, role=role, labels=('dossier',))
                resultat = interpreter(data, qs, texte, version, chemin, st['complet'], lu_en_partie, juge=juge)
                _ecrire_cellules(desk, mid, chemin, qs, resultat, version, lu_en_partie, nom_modele, ident, compte)
                envoyes += 1
            faits.append(chemin)
            desk.db.execute('UPDATE revue56117_demandes SET faits=?, maj_le=? WHERE id=?', (json.dumps(faits, ensure_ascii=False), desk.now(), ident))
            desk.db.commit()
        _clore(desk, ident, 'fait', '%d document%s lu%s par l’IA.' % (envoyes, '' if envoyes == 1 else 's', '' if envoyes == 1 else 's'))
        desk.audit('revue56117_remplissage_fait', {'matter': mid, 'id': ident, 'documents': envoyes})
        return {'demande': ident, 'etat': 'fait', 'documents': envoyes}
    except Stop as ex:
        if arret_central(ex):                                     # pause, annulation, horaires : le moteur suspend et reprendra ce travail
            if desk.db.in_transaction:
                desk.db.rollback()
            raise
        code = str(ex).split(':')[0]
        return _clore(desk, ident, 'bloque' if code in MESSAGES and code.startswith(('ia_', 'hors_', 'documents_')) else 'echec',
                      MESSAGES.get(code) or 'Remplissage interrompu : %s.' % ED.motif_lisible(code))
    except Exception as ex:   # noqa: BLE001 — la demande ne reste jamais « en cours » : la personne voit l'échec
        desk.audit('revue56117_remplissage_erreur', {'id': ident, 'cause': type(ex).__name__})
        return _clore(desk, ident, 'echec', 'Remplissage interrompu par une erreur interne : relancez-le.')
    finally:
        if index is not None:
            index.db.close()
        membres5650.clear()


# ------------------------------------------------------------------------------------------------ correction de l'avocat
def corriger(desk, acteur, mid, document, question, reponse, etat, motif, extrait, revision, cle, index=None):
    """POST : correction d'une cellule par l'avocat (réponse, état, motif obligatoire, passage facultatif relu dans la pièce). La révision de
    la cellule est contrôlée (409) ; « absent » est refusé sur une pièce qui n'a pas été lue en entier ; l'historique garde l'avant et l'après."""
    a, m = _acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    if etat not in ETATS_CORRECTION:
        raise Stop('etat_invalide')
    reponse = re.sub(r'\s+', ' ', str(reponse or '')).strip()[:400]
    motif = re.sub(r'\s+', ' ', str(motif or '')).strip()[:500]
    extrait = str(extrait or '').strip()[:C.EXTRAIT_MAX]
    if not motif:
        raise Stop('motif_requis')
    if etat in ('verifie', 'a_relire') and not reponse:
        raise Stop('reponse_requise')
    ensure_schema(desk)

    def faire():
        jeu, _ = jeu_du_dossier(desk, a, m['id'])
        qs = {q['id']: q for q in questions(desk, jeu)[0]}
        if question not in qs:
            raise Stop('question_inconnue')
        etats = ED.etats_dossier(desk, m['id'], index, chemins=[document])
        if document not in etats:
            raise Stop('document_inconnu')
        st = etats[document]
        if etat == 'absent' and not st['complet']:
            raise Stop('absent_interdit')
        source = None
        if extrait:
            idx, ferme = C._index(desk, index)
            try:
                source = C.ancrer(idx, m['id'], document, extrait)
            finally:
                C._fermer(idx, ferme)
            if not source:
                raise Stop('extrait_introuvable')
        avant = desk.db.execute('SELECT * FROM revue56117_cellules WHERE matter=? AND document=? AND question=?', (m['id'], document, question)).fetchone()
        courante = int(avant['revision']) if avant else 0
        if str(revision) != str(courante):
            raise Stop('version_perimee')
        quand = desk.now()
        desk.db.execute('INSERT INTO revue56117_cellules(matter,document,question,libelle,correction,correction_etat,correction_source,correction_motif,'
                        'correction_version,corrige_par,corrige_le) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(matter,document,question) DO UPDATE SET '
                        'correction=excluded.correction, correction_etat=excluded.correction_etat, correction_source=excluded.correction_source, '
                        'correction_motif=excluded.correction_motif, correction_version=excluded.correction_version, corrige_par=excluded.corrige_par, '
                        'corrige_le=excluded.corrige_le, revision=revue56117_cellules.revision+1',
                        (m['id'], document, question, qs[question]['libelle'], reponse, etat, json.dumps(source, ensure_ascii=False) if source else '',
                         motif, st.get('version') or '', a.compte, quand))
        _historique(desk, m['id'], document, question, 'correction', courante + 1,
                    {k: avant[k] for k in ('reponse', 'etat', 'correction', 'correction_etat', 'correction_motif', 'correction_version')} if avant else {},
                    {'correction': reponse, 'correction_etat': etat, 'correction_version': st.get('version') or '', 'source': source}, a.compte, motif)
        desk.db.commit()
        desk.audit('revue56117_correction', {'matter': m['id'], 'document': document, 'question': question, 'etat': etat, 'par': a.compte})
        return {'revision': courante + 1, 'etat': etat, 'message': 'Correction enregistrée avec son motif.'}
    return _executer(desk, a.compte, cle, {'n': 'corriger', 'd': m['id'], 'doc': document, 'q': question, 'r': reponse, 'e': etat, 'm': motif,
                                           'x': extrait, 'v': str(revision)}, faire)


def historique(desk, mid, document, question, limite=20):
    if not _table(desk, 'revue56117_historique'):
        return []
    return [dict(r) for r in desk.db.execute('SELECT nature, revision, avant, apres, acteur, motif, le FROM revue56117_historique WHERE matter=? AND document=? '
                                             'AND question=? ORDER BY id DESC LIMIT ?', (mid, document, question, int(limite)))]


# ------------------------------------------------------------------------------------------------ affichage (sous-vue « Revue »)
def _cle():
    return uuid.uuid4().hex


def _api(route):
    return e(PREFIXE + route, quote=True)


def _date(valeur):
    try:
        from .dossiers_ui5697 import _date_fr
        return _date_fr(valeur)
    except Exception:   # noqa: BLE001
        return str(valeur or '')[:10]


def _formulaire(route, corps, bouton, cls='', apres='recharger', secondaire=False):
    return ('<form class="d97-form r117-form%s" data-d97-api="%s" data-d97-apres="%s" novalidate><input type="hidden" name="cle" value="%s">%s'
            '<div class="r117-actions"><button class="ax-btn%s" type="submit">%s</button><span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (
        (' ' + cls) if cls else '', _api(route), apres, _cle(), corps, ' ghost' if secondaire else '', e(bouton))


def _erreur(champ):
    return '<span class="d97-erreur" data-erreur="%s" role="alert"></span>' % e(champ, quote=True)


def _cellule_html(prefix, mid, chemin, q, c, peut, st):
    lignes = []
    if c['reponse']:
        lignes.append('<p class="r117-rep">%s</p>' % e(c['reponse']))
    palier = (c['source'] or {}).get('palier') or ''   # 5.6.128 (P1)
    precision = {'exacte': ' — citation exacte', 'typographie': ' — à la typographie près'}.get(palier, '') if c['etat'] == 'verifie' else ''
    meta = '<span class="r117-etat r117-e-%s%s">%s%s</span>' % (e(c['etat'], quote=True), (' r117-p-' + e(palier, quote=True)) if palier else '',
                                                              e(c['libelle']), e(precision))
    if c['source'] and c['etat'] in ('verifie', 'a_relire'):
        quoi = 'Voir le passage proche' if palier in ('reformulee', 'non_verifiee') else 'Voir le passage'
        meta += ' · ' + C.lien(prefix, mid, c['source'], '%s%s' % (quoi, (' (p. %d)' % c['source']['page']) if isinstance(c['source'].get('page'), int) else ''))
    lignes.append('<p class="r117-meta">%s</p>' % meta)
    if c['motif']:
        lignes.append('<p class="r117-motif">%s</p>' % e(c['motif'][:1].upper() + c['motif'][1:]))
    corr = c['correction']
    if corr:
        lignes.append('<p class="r117-corr">%s par %s le %s — motif : %s%s</p>' % (
            'Corrigé' if corr['a_jour'] else 'Correction sur une version antérieure', e(corr['par']), e(_date(corr['le'])), e(corr['motif']),
            '' if corr['a_jour'] else ' (« %s »)' % e(corr['reponse'][:200])))
    if peut and st and st.get('version') is not None:
        options = ''.join('<option value="%s"%s%s>%s</option>' % (
            k, ' selected' if k == (c['etat'] if c['etat'] in ETATS_CORRECTION else 'verifie') else '',
            ' disabled' if k == 'absent' and not st.get('complet') else '', e(ETATS[k])) for k in ETATS_CORRECTION)
        ident = 'r117-%s' % hashlib.sha256(('%s|%s' % (chemin, q['id'])).encode()).hexdigest()[:10]
        corps = ('<input type="hidden" name="d" value="%s"><input type="hidden" name="document" value="%s"><input type="hidden" name="question" value="%s">'
                 '<input type="hidden" name="version" value="%d">'
                 '<label class="r117-champ" for="%s-r">Réponse<textarea id="%s-r" name="reponse" rows="2" maxlength="400">%s</textarea>%s</label>'
                 '<label class="r117-champ" for="%s-e">État<select id="%s-e" name="etat">%s</select>%s</label>'
                 '<label class="r117-champ" for="%s-x">Passage de la pièce (facultatif, copié tel quel)<textarea id="%s-x" name="extrait" rows="2" maxlength="2000"></textarea>%s</label>'
                 '<label class="r117-champ" for="%s-m">Motif de la correction<input id="%s-m" name="motif" maxlength="500" autocomplete="off" required>%s</label>') % (
            e(mid, quote=True), e(chemin, quote=True), e(q['id'], quote=True), c['revision'], ident, ident, e(c['reponse']), _erreur('reponse'),
            ident, ident, options, _erreur('etat'), ident, ident, _erreur('extrait'), ident, ident, _erreur('motif'))
        if not st.get('complet'):
            corps += '<p class="r117-note">Document non lu en entier : « Absent des documents lus » n’est pas proposé.</p>'
        lignes.append('<details class="r117-corriger"><summary>Corriger</summary>%s</details>' % _formulaire('corriger', corps, 'Enregistrer la correction'))
    return '<td class="r117-cel r117-c-%s" data-label="%s">%s</td>' % (e(c['etat'], quote=True), e(q['libelle'], quote=True), ''.join(lignes))


def _lecture_html(st):
    out = '<span class="r117-lecture r117-l-%s" title="%s">%s</span>' % (e(st['etat'], quote=True), e(st['aide'], quote=True), e(st['libelle']))
    if st['motif']:
        out += '<span class="r117-motif">%s</span>' % e(st['motif'][:1].upper() + st['motif'][1:])
    if st['signalements']:
        out += '<ul class="r117-signal">%s</ul>' % ''.join('<li>%s</li>' % e(s['libelle']) for s in st['signalements'])
    return out


def _demande_html(dem, mid):
    if not dem:
        return ''
    vivante = dem['etat'] in ('en_file', 'en_cours')
    texte = {'en_file': 'Remplissage en attente de démarrage (%(documents)d document(s)).', 'en_cours': 'Remplissage en cours : %(faits)d document(s) sur %(documents)d.',
             'fait': 'Dernier remplissage terminé : %(motif)s', 'bloque': 'Dernier remplissage non lancé : %(motif)s',
             'echec': 'Dernier remplissage interrompu : %(motif)s'}[dem['etat']] % dem
    return '<p class="r117-suivi r117-s-%s" role="status" aria-live="polite"%s>%s</p>' % (
        e(dem['etat'], quote=True), (' data-r117-suivi="%s" data-r117-d="%s"' % (e(dem['id'], quote=True), e(mid, quote=True))) if vivante else '', e(texte))


def _questions_html(desk, peut):
    blocs = []
    for jeu, (nom, _) in JEUX.items():
        qs, rev = questions(desk, jeu)
        liste = '<ol class="r117-qliste">%s</ol>' % ''.join('<li><strong>%s</strong>%s</li>' % (e(q['libelle']), (' — ' + e(q['consigne'])) if q.get('consigne') else '') for q in qs)
        form = ''
        if peut:
            ident = 'r117-q-' + jeu
            corps = ('<input type="hidden" name="jeu" value="%s"><input type="hidden" name="version" value="%d">'
                     '<label class="r117-champ" for="%s">Une question par ligne : « Question | ce qu’il faut chercher »<textarea id="%s" name="questions" rows="6" '
                     'maxlength="5000">%s</textarea>%s</label>'
                     '<label class="r117-case"><input type="checkbox" name="retablir"> Rétablir les questions d’exemple</label>') % (
                e(jeu, quote=True), rev, ident, ident, e(_texte_questions(qs)), _erreur('questions'))
            form = _formulaire('questions', corps, 'Enregistrer les questions', secondaire=True)
        blocs.append('<div class="r117-jeu"><h4>%s%s</h4>%s%s</div>' % (e(nom), '' if rev else ' <span class="ax-muted">(exemples)</span>', liste, form))
    return ('<details class="r117-questions"><summary>Questions du cabinet</summary><p class="ax-muted">Les colonnes de la revue. Le cabinet peut les '
            'modifier ; une question renommée devient une nouvelle colonne (les anciennes réponses restent dans l’historique).</p>%s</details>') % ''.join(blocs)


def vue_html(desk, acteur, prefix, m, args=None):
    """Sous-vue « Revue » de l'onglet Fichiers (point d'accroche de ``fiche_ui5698``). Ne lève jamais : un défaut n'empêche pas la fiche."""
    try:
        return _vue_html(desk, acteur, prefix, m)
    except Stop as ex:
        if str(ex) in ('introuvable', 'controle_acces_indisponible'):
            return '<p class="d97-avis" role="status">%s</p>' % e(message(str(ex)))
        return '<p class="d97-avis" role="status">Revue momentanément indisponible.</p>'
    except Exception:   # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception('revue56117 : sous-vue Revue')
        return '<p class="d97-avis" role="status">Revue momentanément indisponible.</p>'


def _vue_html(desk, acteur, prefix, m):
    from . import acces5697
    a = acces5697.acteur_de(acteur)
    g = grille(desk, a, m['id'])
    mid = g['dossier']
    peut = a.role in ROLES_ACTION
    statiques = ('<link rel="stylesheet" href="%s/static/v56117-revue.css"><script defer src="%s/static/v56117-revue.js"></script>') % (e(prefix, quote=True), e(prefix, quote=True))
    tete = ['<div class="r117-tete"><h2 id="r117-titre">Revue des documents</h2>'
            '<p class="ax-muted">Une ligne par document, une colonne par question du cabinet. « Vérifié dans la source » : l’extrait a été retrouvé '
            'mot pour mot dans la pièce (contrôle mécanique) ; seul l’avocat valide l’argument.</p>']
    if peut:
        choix = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == g['jeu'] else '', e(v[0])) for k, v in tous_jeux(desk).items())
        tete.append('<div class="r117-commandes">')
        tete.append(_formulaire('jeu', '<input type="hidden" name="d" value="%s"><input type="hidden" name="version" value="%d">'
                                '<label class="r117-champ r117-inline" for="r117-jeu">Questions<select id="r117-jeu" name="jeu">%s</select>%s</label>' % (
                                    e(mid, quote=True), g['revision_jeu'], choix, _erreur('jeu')), 'Appliquer', 'r117-form-jeu', secondaire=True))
        if g['empechement']:
            tete.append('<p class="r117-avis" role="status"><strong>Remplissage indisponible.</strong> %s</p>' % e(message(g['empechement'])))
        else:
            try:   # 5.6.126 (lot RT) : nombre de pièces, modèle et coût annoncés AVANT le lancement
                from .revue_echelle56126 import annonce
                etats_ = ED.etats_dossier(desk, mid, avec_signalements=False)
                qs_ = g['questions']
                tete.append('<p class="r117-annonce ax-muted" role="note">%s</p>' % e(annonce(desk, mid, len(a_remplir(desk, mid, qs_, etats_)[:MAX_LIGNES]),
                                                                                             LIMITE_TEXTE)['texte']))
            except Exception:   # noqa: BLE001 — l'annonce n'empêche jamais la vue
                pass
            tete.append(_formulaire('remplir', '<input type="hidden" name="d" value="%s"><label class="r117-case"><input type="checkbox" name="tout"> '
                                    'Tout reprendre (sinon : seulement les cellules vides ou à mettre à jour)</label>' % e(mid, quote=True),
                                    'Remplir la revue', 'r117-form-remplir'))
        tete.append('</div>')
    else:
        tete.append('<p class="ax-muted">Questions : %s. Seuls l’avocat et l’administrateur remplissent et corrigent la revue.</p>' % e(g['jeu_libelle']))
    tete.append(_demande_html(g['demande'], mid))
    if g['lignes']:   # 5.6.126 (lot RT) : exports et filtres (état, question, mot) ; le filtrage se fait dans la page
        tete.append(('<div class="r126-outils"><button type="button" class="ax-btn ghost" data-r126-export="xlsx">Exporter en Excel</button> '
                    '<button type="button" class="ax-btn ghost" data-r126-export="docx">Exporter en Word (synthèse)</button>'
                    '<label class="r117-champ r117-inline">État <select data-r126-filtre="etat"><option value="">tous</option>%s</select></label>'
                    '<label class="r117-champ r117-inline">Question <select data-r126-filtre="question"><option value="">toutes</option>%s</select></label>'
                    '<label class="r117-champ r117-inline">Mot <input type="search" data-r126-filtre="mot" placeholder="dans les réponses"></label>'
                    '<span class="ax-muted" data-r126-compte role="status"></span></div>') % (
            ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in ETATS.items()),
            ''.join('<option value="%d">%s</option>' % (i, e(q['libelle'])) for i, q in enumerate(g['questions']))))
        from .revue_echelle56126 import points_saillants, texte_points
        tete.append('<details class="r126-points"><summary>Points saillants (cellules vérifiées dans la source seulement)</summary><ul>%s</ul></details>' % ''.join(
            '<li>%s</li>' % e(x) for x in texte_points(points_saillants(g))))
    tete.append('</div>')
    if not g['lignes']:
        tableau = ('<p class="ax-muted" role="status">Aucun document lu pour ce dossier. Lancez « Analyser le dossier » : les documents apparaîtront '
                   'ici avec leur état de lecture.</p>')
    else:
        entetes = ''.join('<th scope="col" title="%s">%s</th>' % (e(q.get('consigne') or '', quote=True), e(q['libelle'])) for q in g['questions'])
        lignes = []
        for ligne in g['lignes']:
            st = ligne['document']
            from .fiche460 import doc_href
            nom = '<a class="d79-doc" href="%s" data-d79-doc="%s">%s</a>' % (e(prefix + doc_href(st['chemin'], mid), quote=True), e(st['chemin'], quote=True), e(st['nom']))
            cels = ''.join(_cellule_html(prefix, mid, st['chemin'], q, c, peut, st) for q, c in zip(g['questions'], ligne['cellules']))
            lignes.append('<tr><th scope="row" class="r117-doc" data-label="Document">%s</th><td class="r117-lu" data-label="État de lecture">%s</td>%s</tr>' % (
                nom, _lecture_html(st), cels))
        tableau = ('<div class="r117-defile" role="region" aria-labelledby="r117-titre" tabindex="0"><table class="r117-table"><caption class="sr-only">Revue des '
                   'documents du dossier : une ligne par document, une colonne par question</caption><thead><tr><th scope="col">Document</th>'
                   '<th scope="col">État de lecture</th>%s</tr></thead><tbody>%s</tbody></table></div>') % (entetes, ''.join(lignes))
        if g['tronque']:
            tableau += '<p class="ax-muted">%d documents : seuls les %d premiers sont affichés.</p>' % (g['total'], MAX_LIGNES)
    legende = ('<p class="r117-legende ax-muted">États : <strong>Vérifié dans la source</strong> (extrait retrouvé dans la version actuelle) · <strong>À relire</strong> · '
               '<strong>Absent des documents lus</strong> (seulement pour une pièce lue en entier) · <strong>Document non lu</strong> · <strong>Indéterminé</strong>. '
               'Une nouvelle version d’une pièce remet ses seules cellules « À relire ».</p>')
    return '<section class="r117" id="r117-revue" aria-labelledby="r117-titre" data-r117-d="%s">%s%s%s%s</section>%s' % (
        e(mid, quote=True), ''.join(tete), tableau, legende, _questions_html(desk, peut), statiques)


def exporter(desk, acteur, mid, format_, env=None, prefix=''):
    """5.6.126 (lot RT) : la revue du dossier en Excel ou en Word (lecture seule, mêmes droits que la vue) ; rien n'est écrit dans le dossier."""
    import base64
    from . import revue_echelle56126 as RE
    if format_ not in ('xlsx', 'docx'):
        raise Stop('introuvable')
    g = grille(desk, acteur, mid)
    nom = 'revue-%s.%s' % (re.sub(r'[^A-Za-z0-9_-]+', '-', str(g['dossier']))[:40], format_)
    if format_ == 'xlsx':
        base = ''
        try:
            from .office5636 import base_url
            base = base_url(env or {}, prefix) if env else ''
        except Exception:   # noqa: BLE001
            base = ''
        from .fiche460 import doc_href
        raw = RE.xlsx(g, (lambda chemin: base + doc_href(chemin, g['dossier'])) if base else None)
        mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    else:
        raw = RE.docx(g)
        mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    desk.audit('revue56126_export', {'matter': g['dossier'], 'format': format_, 'lignes': len(g['lignes'])})
    return {'download': {'filename': nom, 'mime': mime, 'base64': base64.b64encode(raw).decode('ascii')}}


def statiques():
    return {'/static/v56117-revue.js': 'text/javascript', '/static/v56117-revue.css': 'text/css'}


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api):
    """``standalone_auth.allowed`` : lectures pour tout rôle authentifié (dossier relu par le service) ; écritures : avocat et administrateur."""
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    return method == 'POST' and reste in ECRITURES and role in ROLES_ACTION


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if reste not in LECTURES + ECRITURES:
            raise Stop('introuvable')
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant' if method == 'POST' and reste in ECRITURES else 'introuvable')
        if method in ('GET', 'HEAD'):
            mid = str(args.get('d') or '')
            if reste == 'grille':
                return _json(grille(desk, acteur, mid))
            if reste == 'export':
                return _json(exporter(desk, acteur, mid, str(args.get('format') or ''), env, prefix))
            return _json(lire_demande(desk, acteur, mid, args.get('id')))
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        d = check_post(env, auth)
        mid, cle = str(d.get('d') or ''), d.get('cle')
        if reste == 'remplir':
            return _json(remplir(desk, acteur, mid, 'tout' if d.get('tout') is True or d.get('mode') == 'tout' else 'manquantes', d.get('documents'), cle))
        if reste == 'corriger':
            return _json(corriger(desk, acteur, mid, str(d.get('document') or ''), str(d.get('question') or ''), d.get('reponse'), str(d.get('etat') or ''),
                                  d.get('motif'), d.get('extrait'), d.get('version'), cle))
        if reste == 'jeu':
            return _json(choisir_jeu(desk, acteur, mid, str(d.get('jeu') or ''), d.get('version'), cle))
        return _json(enregistrer_questions(desk, acteur, str(d.get('jeu') or ''), d.get('questions'), d.get('version'), cle, d.get('retablir') is True))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('dossier_reserve', 'dossier_absent', 'acteur_requis'):
            code = 'introuvable'
        champs = {'motif_requis': 'motif', 'reponse_requise': 'reponse', 'absent_interdit': 'etat', 'etat_invalide': 'etat', 'extrait_introuvable': 'extrait',
                  'questions_requises': 'questions', 'trop_de_questions': 'questions', 'jeu_inconnu': 'jeu'}
        corps = {'error': code, 'message': message(code)}
        if code in champs:
            corps['champs'] = {champs[code]: message(code)}
        return _json(corps, STATUTS.get(code, '422 Unprocessable Entity'))
