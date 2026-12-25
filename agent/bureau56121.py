"""5.6.121 (lot PB, § 10.00 et § 10.4) : « Aujourd'hui », bureau de l'avocat — confier un travail, trois listes, « Terminé » avec preuve.

Principe directeur (§ 10.00, avocat, 2026-12-12) : au lieu de choisir une fonction, l'avocat CONFIE UN TRAVAIL. Le champ unique
« Confiez un travail » d'Aujourd'hui « Essentiel » aboutit à un résultat à relire (brouillon, document ou décision) qui apparaît dans
« À relire » et s'ouvre directement ; les outils restent en coulisse (le plan du lot OT, ``assistant56121``, n'est montré que sur demande).

- **Routage** (``confier``) : l'intention est reconnue par le CODE (motifs, aucune IA) : ``reponse`` (« Prépare ma réponse à ce courriel »),
  ``contrat`` (« Relis ce contrat »), ``point`` (« Fais le point sur le dossier DURAND »), sinon ``travail``. Chaque intention a un POINT
  D'APPEL (``POINTS_D_APPEL``, ``brancher``) : le lot PC y branche « Préparer ma réponse », « Relire ce contrat » et « Faire le point » ;
  sans branchement, la demande part par le moteur des missions existant (``missions567.create`` : classement, dossier, producteurs, contrôles
  de fin ; résultat « Projet à relire »), comme « Confier une mission » du panneau de l'assistant. Rien n'est envoyé, déposé ni facturé.
- **Sans IA prête** (``ia_prete``, lecture locale, aucun réseau) : IA en pause, ou aucun modèle réglé : le champ le dit et donne la marche à
  suivre ; aucune demande n'est enregistrée.
- **Plan sur demande** (``plan``) : « Voir le plan de travail » appelle le planificateur du lot OT (``assistant56121.planifier`` : registre
  ``outils56121``, garde-fous et journal) ; le plan est PROPOSÉ, rien n'est exécuté ; jamais imposé.
- **Trois listes** (``listes``) : À décider (échéances, décisions, dates à vérifier) · À relire (travaux prêts) · Terminé (livrables relus,
  ou travaux finis dont la preuve manque) ; « Ma journée » devient une ligne discrète au-dessus (``aujourdhui56121``).
- **« Terminé » seulement avec preuve** (``preuve_livrable``) : livrable présent dans le registre commun (version courante), RÉOUVERT avec
  succès (fichier relu et conforme après le dépôt : ``production_state`` « verified » et contrôle ``storage.file`` réussi pour CETTE version),
  et AU BON ENDROIT : le chemin relu est sous le dossier attendu, calculé à partir du registre des dossiers (``matter.path`` et ``paths``),
  pas seulement le chemin enregistré. Sinon « Terminé, à vérifier », avec le motif. Les travaux génériques (``missions567``) suivent la même
  règle dans la liste, sans que leurs états propres changent.

Lecture seule à l'affichage : aucune écriture, aucun appel au modèle, aucun accès au réseau ; une source illisible est dite, jamais un zéro.
"""
from datetime import datetime, timedelta, timezone
import re

from .common import Stop, fold, under

INTENTIONS = ('reponse', 'contrat', 'point', 'travail')
LIBELLES = {'reponse': 'Préparer la réponse', 'contrat': 'Relire le contrat', 'point': 'Faire le point sur le dossier', 'travail': 'Travail confié'}
# Motifs sur le texte plié (minuscules, sans accents) ; l'ordre compte : le premier qui correspond l'emporte
MOTIFS = (('point', re.compile(r'\b(?:fais|faire|faites|refais)\s+(?:moi\s+)?le\s+point\b|\bpoint\s+(?:sur|complet)\b|\bou\s+en\s+est\b|\bou\s+en\s+sommes\b')),
          ('contrat', re.compile(r'\b(?:relis|relire|relisez|revois|revoir|revoyez|analyse|analyser|analysez|examine|examiner|verifie|verifier)\b.{0,40}\b(?:contrat|convention|'
                                 r'avenant|bail|cgv|conditions generales|protocole|pacte|accord)s?\b|\brevue\s+(?:de|du)\s+contrat\b')),
          ('contrat', re.compile(r'\b(?:negocie|negocier|negociez)\b.{0,40}\b(?:contrat|clause|convention|bail|pacte|accord)s?\b')),   # 5.6.126 (lot IU)
          # 5.6.126 (lot IU) : « conclusions en réponse », « mémoire en réponse » : un acte à rédiger, jamais une réponse par courriel
          ('reponse', re.compile(r'^(?!.*\b(?:conclusions?|memoire|assignation|requete|note en delibere|dires?)\b.{0,20}\ben reponse\b)'
                                 r'(?:.*\b(?:reponse|reponds|repondre|repondez|repond)\b|.*\b(?:prepare|redige|ecris)\b.{0,30}\b(?:courriel|mail|e mail|message)\b)')))
EXEMPLES = ('Prépare ma réponse à ce courriel', 'Relis ce contrat', 'Fais le point sur le dossier DURAND')
TEXTE_MIN, TEXTE_MAX = 3, 2000
JOURS_TERMINES = 7                    # « Terminé » : travaux des sept derniers jours
LIMITE_TERMINES = 40
LIGNES = {'decider': 2, 'relire': 1, 'termine': 1}   # 5.6.133 (ACC-05) : douze liens et boutons au plus en « Essentiel », raccourcis du jour compris
PAGE_IA = '/parametres?rubrique=ia#ia-locale56108'
TERMINE, A_VERIFIER = 'Terminé', 'Terminé, à vérifier'
RESTRICTIONS = 'Rien n’est envoyé, déposé ni facturé sans votre geste.'
MESSAGES = {
    'bureau_travail_requis': 'Décrivez le travail en quelques mots (3 à 2 000 caractères).',
    'bureau_cle_invalide': 'Demande non reconnue : rechargez la page puis confiez de nouveau le travail.',
    'bureau_ia_en_pause': 'L’IA est en pause : aucun travail ne peut être confié pour l’instant.',
    'bureau_ia_absente': 'Aucune IA n’est encore prête sur ce poste : aucun travail ne peut être confié pour l’instant.',
    'bureau_mission_absente': 'Ce travail est introuvable ou n’attend plus de précision.',
    'bureau_dossier_absent': 'Ce dossier n’existe pas ou ne vous est pas accessible.',
    'bureau_plan_indisponible': 'Le plan de travail n’a pas pu être établi pour l’instant ; le travail confié n’est pas concerné.',
}
SUITES = {'bureau_ia_en_pause': ('Reprendre l’IA : « Tout voir », puis « IA en pause — reprendre ».', ''),
          'bureau_ia_absente': ('Marche à suivre : installer l’IA locale en un clic, ou indiquer l’adresse de l’IA du cabinet.', PAGE_IA)}
STATUTS = {'bureau_mission_absente': '404 Not Found', 'bureau_dossier_absent': '404 Not Found'}

POINTS_D_APPEL = {k: None for k in INTENTIONS}


def brancher(intention, fonction):
    """Point d'appel d'une intention (lot PC : « Préparer ma réponse », « Relire ce contrat », « Faire le point ») :
    ``fonction(desk, owner, role, demande) -> dict`` où ``demande`` = {texte, dossier, cle, intention, prefix, auth}. Le dictionnaire rendu
    suit ``resultat`` (``message``, ``etat`` : « a_relire », « en_cours », « question » ; ``ouvrir`` : adresse du résultat ; ``choix`` :
    dossiers proposés ; ``mission`` : identifiant). ``None`` rétablit le chemin par défaut (moteur des missions)."""
    if intention not in INTENTIONS:
        raise ValueError('intention inconnue : %s' % intention)
    POINTS_D_APPEL[intention] = fonction


def detecter(texte):
    """Intention reconnue par le code (jamais par le modèle) : ``reponse``, ``contrat``, ``point`` ou ``travail``."""
    f = ' '.join(fold(str(texte or '')).replace('’', ' ').replace("'", ' ').split())
    for cle, motif in MOTIFS:
        if motif.search(f):
            return cle
    return 'travail'


def message(code):
    return MESSAGES.get(code, '')


# ------------------------------------------------------------------------------------------------ IA prête (lecture locale, aucun réseau)
def ia_prete(desk):
    """``{'prete', 'code', 'message', 'suite', 'lien'}`` : IA en pause (réglage de l'administrateur), ou aucun modèle réglé (ni modèle local,
    ni connexion choisie par la politique) ; lu dans la base et la configuration, sans sonder le moteur (affichage < 300 ms)."""
    try:
        if desk.settings('missions567:pause', False):
            code = 'bureau_ia_en_pause'
        else:
            from .modeles5667 import current
            modeles = [m for m in current(desk).values() if str(m or '').strip()]
            politique = desk.settings('ai:politique', {}) or {}
            mode = politique.get('mode') if isinstance(politique, dict) else ''
            externe = mode in ('chatgpt', 'mistral', 'anthropic') or (mode == 'auto' and bool(politique.get('fournisseurs')))
            code = '' if (modeles or externe) else 'bureau_ia_absente'
    except Exception:   # noqa: BLE001 — réglage illisible : le champ reste utilisable ; le moteur des missions dira la panne
        code = ''
    if not code:
        return {'prete': True, 'code': '', 'message': '', 'suite': '', 'lien': ''}
    suite, lien = SUITES[code]
    return {'prete': False, 'code': code, 'message': MESSAGES[code], 'suite': suite, 'lien': lien}


# ------------------------------------------------------------------------------------------------ confier un travail
def _cle(data):
    cle = str(data.get('cle') or '')
    if not re.fullmatch(r'[A-Za-z0-9-]{16,80}', cle):
        raise Stop('bureau_cle_invalide')
    return cle


def resultat(brut, intention, prefix=''):
    """Réponse commune du champ, quelle que soit la voie : jamais le nom d'un outil ni d'un modèle."""
    brut = brut if isinstance(brut, dict) else {}
    etat = brut.get('etat') or 'en_cours'
    out = {'ok': True, 'intention': intention, 'libelle': LIBELLES[intention], 'etat': etat, 'mission': str(brut.get('mission') or ''),
           'message': str(brut.get('message') or ''), 'ouvrir': str(brut.get('ouvrir') or ''), 'choix': list(brut.get('choix') or [])[:8],
           'relire': prefix + '/aujourdhui', 'restrictions': RESTRICTIONS}
    if not out['message']:
        out['message'] = {'question': 'Une précision est nécessaire pour continuer.',
                          'a_relire': 'C’est prêt : le résultat est dans « À relire ».'}.get(etat, 'Travail confié. Le résultat apparaîtra dans « À relire », prêt à être relu.')
    return out


def par_mission(desk, owner, role, demande):
    """Voie par défaut : le moteur des missions existant (même entrée que « Confier une mission »). Un dossier à choisir devient UNE
    question (dossiers proposés) ; la demande reste enregistrée et repart, sans nouvelle saisie, dès le choix (``preciser``)."""
    from . import missions567
    data = {'instruction': demande['texte'], 'request_key': demande['cle'], 'intent': 'auto'}
    if demande.get('dossier'):
        data['matter'] = demande['dossier']
    m = missions567.create(desk, data, owner, role)
    return _depuis_mission(m, demande.get('prefix', ''))


def _depuis_mission(m, prefix):
    m = m if isinstance(m, dict) else {}
    etat, choix, texte = 'en_cours', [], ''
    exceptions = m.get('exceptions') or []
    if m.get('state') == 'decision' and exceptions:
        e0 = exceptions[0] if isinstance(exceptions[0], dict) else {}
        etat, texte = 'question', str(e0.get('message') or '')
        choix = [{'id': str(c.get('id') or ''), 'label': str(c.get('label') or '')} for c in (e0.get('candidates') or []) if isinstance(c, dict) and c.get('id')]
    elif m.get('state') in ('prepared', 'verified', 'answered'):
        etat = 'a_relire'
    ouvrir = str(((m.get('result') or {}) if isinstance(m.get('result'), dict) else {}).get('open_url') or '')
    if ouvrir and not ouvrir.startswith(prefix + '/'):
        ouvrir = ''
    return {'etat': etat, 'message': texte, 'choix': choix, 'mission': str(m.get('id') or ''), 'ouvrir': ouvrir}


def confier(desk, owner, role, data, prefix='', auth=None):
    """« Confiez un travail » : contrôle, IA prête, intention, point d'appel (lot PC) ou moteur des missions ; réponse en mots de travail."""
    texte = ' '.join(str((data or {}).get('texte') or '').split())
    if not TEXTE_MIN <= len(texte) <= TEXTE_MAX:
        raise Stop('bureau_travail_requis')
    cle = _cle(data or {})
    etat = ia_prete(desk)
    if not etat['prete']:
        raise Stop(etat['code'])
    dossier = str((data or {}).get('dossier') or '')[:80]
    intention = detecter(texte)
    demande = {'texte': texte, 'dossier': dossier, 'cle': cle, 'intention': intention, 'prefix': prefix, 'auth': auth}
    fonction = POINTS_D_APPEL.get(intention)
    if fonction is None and intention in ('reponse', 'contrat', 'point'):   # 5.6.121 : « Prendre en charge » (lot PC) par défaut pour ses trois travaux
        try:
            from .prise_en_charge56121 import pour_bureau
            fonction = pour_bureau(intention)
        except ImportError:
            fonction = None
    fonction = fonction or par_mission
    brut = fonction(desk, owner, role, demande)
    try:
        desk.audit('bureau56121_travail_confie', {'intention': intention, 'voie': 'mission' if fonction is par_mission else 'point_d_appel',
                                                   'mission': str((brut or {}).get('mission') or '')[:40]})
    except Exception:   # noqa: BLE001 — le journal ne bloque jamais le travail confié
        pass
    out = resultat(brut, intention, prefix)
    try:   # 5.6.126 (lot IU) : « Ce que j'ai fait et pourquoi » (repliable à l'écran ; lecture seule, sans modèle)
        from .instruction56126 import expliquer
        out['explication'] = expliquer(desk, owner, role, texte, dossier, intention)
    except Exception:   # noqa: BLE001 — l'explication ne bloque jamais le travail confié
        pass
    from . import premisses56123   # 5.6.123 : prémisses fragiles signalées tout de suite (sans IA ; le travail n'est jamais bloqué)
    points = premisses56123.reperer(texte)
    if points:
        out['premisses'] = points
        out['suite'] = premisses56123.message(points)
    return out


def preciser(desk, owner, role, data, prefix=''):
    """Réponse à la question (dossier) : la même demande repart dans le dossier choisi (``missions567.control``, action « resolve »)."""
    from . import missions567
    ident = str((data or {}).get('mission') or '')[:64]
    dossier = str((data or {}).get('dossier') or '')[:80]
    if not re.fullmatch(r'[0-9a-f]{32}', ident):
        raise Stop('bureau_mission_absente')
    try:
        m = missions567.control(desk, {'id': ident, 'action': 'resolve', 'matter': dossier}, owner, role == 'administrateur', fond=True)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('mission_sans_question', 'mission_absente', 'mission_introuvable'):
            raise Stop('bureau_mission_absente') from None
        if code == 'dossier_absent':
            raise Stop('bureau_dossier_absent') from None
        raise
    return resultat(_depuis_mission(m, prefix), 'travail', prefix)


def plan(desk, owner, role, data, prefix='', auth=None):
    """Plan de travail SUR DEMANDE : planificateur du lot OT (proposé, rien n'est exécuté). Étapes dites en mots de travail."""
    texte = ' '.join(str((data or {}).get('texte') or '').split())
    if not TEXTE_MIN <= len(texte) <= TEXTE_MAX:
        raise Stop('bureau_travail_requis')
    etat = ia_prete(desk)
    if not etat['prete']:
        raise Stop(etat['code'])
    from . import assistant56121
    try:
        p = assistant56121.planifier(desk, owner, role, texte, str((data or {}).get('dossier') or ''), prefix, auth)
    except Stop as ex:
        if str(ex).split(':')[0].startswith('ot56121_'):
            raise Stop('bureau_plan_indisponible') from None
        raise
    etapes = [{'rang': x['rang'], 'quoi': x['titre'], 'pourquoi': x.get('pourquoi', ''), 'niveau': x['niveau_libelle']} for x in p.get('etapes') or []]
    return {'ok': True, 'explication': p.get('explication', ''), 'etapes': etapes, 'page': prefix + '/agents-ia',
            'message': 'Plan proposé : rien n’a été exécuté.' if etapes else (p.get('explication') or 'Aucune étape proposée.')}


# ------------------------------------------------------------------------------------------------ « Terminé » seulement avec preuve
def racines(matter):
    """Emplacements attendus d'un dossier, d'après le registre des dossiers (jamais d'après le chemin enregistré du livrable)."""
    if not isinstance(matter, dict):
        return []
    out = [str(matter.get('path') or '')] + [str(p) for p in (matter.get('paths') or []) if p]
    return [r for r in out if r.startswith('/')]


def _au_bon_endroit(chemin, matter):
    try:
        return any(under(chemin, r) for r in racines(matter))
    except Stop:            # chemin refusé (caractères, « .. ») : jamais « au bon endroit »
        return False


def _reouvert(desk, row):
    if row.get('production_state') != 'verified' or not row.get('sha256'):
        return False
    try:
        r = desk.db.execute("SELECT state FROM document_checks5689 WHERE document_id=? AND version_id=? AND check_id='storage.file'",
                            (row['document_id'], row['version_id'])).fetchone()
    except Exception:   # noqa: BLE001 — table des contrôles absente : aucune preuve de réouverture
        return False
    return bool(r) and r[0] == 'passed'


def preuve_livrable(desk, row, matters):
    """{'termine', 'libelle', 'motifs'} d'un livrable (ligne ``prepared_items5689`` ou ``None``). ``matters`` : {id: dossier}."""
    if not row:
        return {'termine': False, 'libelle': A_VERIFIER, 'motifs': ['Livrable introuvable dans le registre des documents']}
    row = dict(row)
    motifs = []
    if row.get('lifecycle') not in ('current',):
        motifs.append('Ce n’est plus la version courante du document')
    if not _reouvert(desk, row):
        motifs.append('Réouverture du fichier non vérifiée' if row.get('production_state') != 'failed' else 'Fichier absent ou différent après le dépôt')
    matter = matters.get(str(row.get('matter_id') or ''))
    if not row.get('matter_id'):
        motifs.append('Aucun dossier indiqué : emplacement attendu inconnu')
    elif matter is None:
        motifs.append('Dossier introuvable dans le registre des dossiers')
    elif not _au_bon_endroit(str(row.get('path') or ''), matter):
        motifs.append('Hors de l’emplacement attendu du dossier')
    return {'termine': not motifs, 'libelle': TERMINE if not motifs else A_VERIFIER, 'motifs': motifs}


def _matters(desk):
    from .common import load_matters
    return {str(m['id']): m for m in load_matters(desk.c)}


def _table(desk, nom):
    from .affichage5696 import table_presente
    return table_presente(desk.db, nom)


def _ligne_livrable(prefix, row, preuve, labels):
    ident = str(row['id'])
    return {'nature': 'document', 'cle': ident, 'href': prefix + '/livrables/' + ident, 'objet': str(row['title'] or row['label'] or 'Document'),
            'dossier': labels.get(str(row['matter_id'] or ''), str(row['matter_id'] or '')), 'termine': preuve['termine'], 'libelle': preuve['libelle'],
            'motifs': preuve['motifs'], 'quand': str(row['updated'] or '')}


def termines(desk, prefix, owner, role, hidden=frozenset(), maintenant=None, jours=JOURS_TERMINES):
    """Liste « Terminé » (récent d'abord) et ``complet`` : livrables relus ou sans relecture requise (version courante), et travaux du moteur
    des missions finis dont le livrable manque ou n'est pas prouvé (« Terminé, à vérifier »). Un livrable encore « À relire » n'y figure pas
    (il est dans « À relire »). Lecture seule."""
    depuis = ((maintenant or datetime.now(timezone.utc)) - timedelta(days=jours)).isoformat()
    out, complet, vus = [], True, set()
    try:
        matters = _matters(desk)
        from .livrables5689 import _labels
        labels = _labels(desk)[0]
    except Exception:   # noqa: BLE001
        return [], False
    try:
        if _table(desk, 'prepared_items5689'):
            rows = desk.db.execute("SELECT * FROM prepared_items5689 WHERE lifecycle='current' AND review_state IN ('reviewed','not_required') AND updated>=? "
                                   "ORDER BY updated DESC, id LIMIT ?", (depuis, LIMITE_TERMINES)).fetchall()
            for r in rows:
                if str(r['matter_id'] or '') in hidden:
                    continue
                vus.add(str(r['id']))
                out.append(_ligne_livrable(prefix, r, preuve_livrable(desk, r, matters), labels))
    except Exception:   # noqa: BLE001 — une source illisible est dite
        complet = False
    try:
        out += _missions_finies(desk, prefix, owner, role, hidden, depuis, matters, labels, vus)
    except Exception:   # noqa: BLE001
        complet = False
    out.sort(key=lambda x: x['quand'], reverse=True)
    return out[:LIMITE_TERMINES], complet


KINDS_DOCUMENT = ('document', 'conseil', 'assistance')


def _missions_finies(desk, prefix, owner, role, hidden, depuis, matters, labels, vus):
    """Travaux génériques (``missions567``) finis (travail « done ») et qui devaient produire un document : leur livrable est cherché dans le
    registre commun par son producteur ; prouvé et encore « À relire » : dans « À relire » ; prouvé et relu : déjà listé ; sinon « Terminé,
    à vérifier ». Les états des missions ne changent pas (lecture seule)."""
    if not (_table(desk, 'missions_v567') and _table(desk, 'jobs')):
        return []
    sql = ("SELECT m.id, m.owner, m.matter, m.kind, m.ref, m.instruction, m.updated FROM missions_v567 m JOIN jobs j ON j.id=m.job_id "
           "WHERE j.status='done' AND m.state NOT IN ('cancelled','cancel_requested') AND m.updated>=? AND m.kind IN (%s) ORDER BY m.updated DESC LIMIT ?"
           % ','.join('?' * len(KINDS_DOCUMENT)))
    rows = desk.db.execute(sql, (depuis,) + KINDS_DOCUMENT + (LIMITE_TERMINES,)).fetchall()
    out = []
    for m in rows:
        if role != 'administrateur' and m['owner'] != owner:
            continue
        if str(m['matter'] or '') in hidden:
            continue
        livrable = None
        if str(m['ref'] or '').startswith('docreq:') and _table(desk, 'prepared_items5689'):
            livrable = desk.db.execute("SELECT * FROM prepared_items5689 WHERE source_service='docrequest520' AND source_object_id=? ORDER BY updated DESC LIMIT 1",
                                       (str(m['ref'])[7:],)).fetchone()
        if livrable is not None:
            if str(livrable['id']) in vus:
                continue
            preuve = preuve_livrable(desk, livrable, matters)
            if preuve['termine'] and livrable['review_state'] in ('to_review', 'changes_requested'):
                continue                     # prouvé, à relire : il est dans « À relire »
            vus.add(str(livrable['id']))
            out.append(_ligne_livrable(prefix, livrable, preuve, labels))
            continue
        from .file5657 import titre_lisible
        out.append({'nature': '', 'cle': '', 'href': prefix + '/missions', 'objet': titre_lisible(str(m['instruction'] or ''))[:120] or 'Travail',
                    'dossier': labels.get(str(m['matter'] or ''), str(m['matter'] or '')), 'termine': False, 'libelle': A_VERIFIER,
                    'motifs': ['Livrable introuvable dans le registre des documents'], 'quand': str(m['updated'] or '')})
    return out


def en_preparation(desk, owner):
    """Nombre de travaux confiés par cette personne encore en préparation (moteur des missions) ; 0 si la source est illisible."""
    try:
        if not (_table(desk, 'missions_v567') and _table(desk, 'jobs')):
            return 0
        depuis = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        r = desk.db.execute("SELECT COUNT(*) FROM missions_v567 m LEFT JOIN jobs j ON j.id=m.job_id WHERE m.owner=? AND m.updated>=? AND "
                            "m.state IN ('creating','queued','running') AND (j.id IS NULL OR j.status IN ('pending','running'))", (owner, depuis)).fetchone()
        return int(r[0] or 0)
    except Exception:   # noqa: BLE001
        return 0

