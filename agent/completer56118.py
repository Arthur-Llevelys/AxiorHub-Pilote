"""5.6.118 (lot H, H1) : une seule carte « Informations à compléter » dans le lecteur commun.

Décision (cahier 5.6.118, lot H, H1, validée par l'avocat le 2026-12-04) : aucune nouvelle page. La carte apparaît dans le lecteur commun
(À relire, Aujourd'hui, Courriels), entre la ligne d'informations et le corps de l'élément ouvert. Elle réunit ce qui manque pour l'étape en
cours, quel que soit le module qui l'a demandé :

- **registre approuvé** (``REGISTRE``) : union des questions du questionnaire de mission (``questionnaire56117.CHAMPS``) et des champs des
  questions ciblées (``decision56109.CHAMPS``) ; deux clés désignant la même donnée sont réunies (``ALIAS`` : « Quel client est concerné ? »
  = nom du client ; « Pour quelle intervention… » = prestation du barème). Les lacunes de la mémoire du dossier (``memoire5651``, table
  ``d51_gaps``) sont rattachées à une clé du registre quand leur libellé la désigne (``LACUNES``), sinon gardées telles quelles ;
- **étapes** : chaque clé dit les étapes qui en dépendent et à quel titre (« Indispensable pour cette étape » / « Facultatif ») — une
  adresse de facturation manquante bloque le devis et la convention, pas la recherche ni la réponse à un courriel ;
- **valeurs et sources** : celles de ``questionnaire56117.etat`` (préremplissage sourcé, calculé à la lecture) ; une valeur contradictoire
  montre ses alternatives avec leurs sources, jamais un choix ; les questions ouvertes viennent de ``decision56109`` et de ``memoire5651`` ;
- **une donnée confirmée n'importe où n'est pas redemandée** : réponse de l'avocat au questionnaire, question ciblée répondue (ou « Je ne sais
  pas »), lacune résolue ou abandonnée, ou valeur unique reprise du dossier ;
- **présentation** : trois à cinq champs d'abord (les indispensables pour l'étape, complétés au besoin), le reste replié ; suggestions en
  boutons et champ libre toujours présent.

Écriture unique (``POST m56118/completer/repondre``) redistribuée vers le module propriétaire (``questionnaire56117.repondre``,
``decision56109.repondre``, ``memoire5651.resolve_gap``), qui garde sa révision attendue (409) ; clé d'idempotence propre à cette route
(même clé, même demande : même reçu ; autre usage : 409). Chaque réponse est inscrite avec son auteur, sa date, sa portée (``mission`` ou
``dossier`` ; ``cabinet`` refusé : une réponse donnée pour une mission ne devient jamais une règle du cabinet) et sa source, dans le JSON
existant des modules propriétaires (aucune migration destructive) et dans le journal ``completer56118_reponses``.

L'IA ne fournit jamais de formulaire : au plus une liste de clés du registre, contrôlée par ``valider_cles`` (sur le modèle de
``decision56109.valider_sortie`` : clé inconnue, doublon, liste trop longue ou donnée déjà connue refusés). Lecture seule à l'affichage ;
aucun appel à un modèle ; IA en pause, la carte fonctionne de la même façon.
"""
import hashlib
import json
import re
import sqlite3
import uuid

from .common import Stop, fold

PREFIXE = 'm56118/completer/'
LECTURES = ('carte',)
ECRITURES = ('repondre',)
ROLES = ('administrateur', 'avocat', 'assistant')
MAX_POST = 12_000
OUVERTS_MIN, OUVERTS_MAX = 3, 5
PORTEES = {'mission': 'Cette mission', 'dossier': 'Ce dossier'}
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,80}$')
LACUNE = re.compile(r'^lacune:[0-9a-f]{8,64}$')
SOURCE = 'carte « Informations à compléter » du lecteur commun'
TITRE = 'Informations à compléter'

ETAPES = {'courriel': 'Réponse au courriel', 'devis': 'Devis', 'convention': 'Convention d’honoraires et lettre de mission',
          'facturation': 'Facturation', 'recherche': 'Recherche', 'redaction': 'Rédaction', 'rendez_vous': 'Rendez-vous'}
NIVEAUX = {'I': 'indispensable', 'F': 'facultatif'}
NIVEAUX_LIBELLES = {'indispensable': 'Indispensable pour cette étape', 'facultatif': 'Facultatif'}

# Étapes dont dépend chaque clé : « I » indispensable, « F » facultatif ; une étape absente : la clé n'a pas d'objet pour elle.
_ETAPES_CHAMPS = {
    'client_nom': {'devis': 'I', 'convention': 'I', 'facturation': 'I', 'redaction': 'I', 'rendez_vous': 'F'},
    'client_type': {'devis': 'F', 'convention': 'I', 'facturation': 'F'},
    'client_forme': {'convention': 'F', 'facturation': 'F'},
    'client_siren': {'convention': 'F', 'facturation': 'I'},
    'client_adresse': {'devis': 'I', 'convention': 'I', 'facturation': 'I'},
    'client_courriel': {'courriel': 'F', 'devis': 'F', 'convention': 'F', 'rendez_vous': 'F'},
    'client_representant': {'convention': 'F'},
    'objet_mission': {'devis': 'I', 'convention': 'I', 'redaction': 'F', 'recherche': 'F', 'courriel': 'F'},
    'perimetre': {'devis': 'F', 'convention': 'I'},
    'exclusions': {'convention': 'F'},
    'date_debut': {'convention': 'F'},
    'droit_applicable': {'convention': 'F', 'recherche': 'F'},
    'prestation': {'devis': 'I', 'convention': 'F'},
    'honoraires_mode': {'devis': 'I', 'convention': 'I', 'facturation': 'F'},
    'honoraires_montant': {'devis': 'I', 'convention': 'I', 'facturation': 'I'},
    'honoraires_detail': {'devis': 'F', 'convention': 'F'},
    'honoraires_tva': {'devis': 'F', 'convention': 'F', 'facturation': 'F'},
    'provision': {'convention': 'F'},
    'modalites_paiement': {'convention': 'F', 'facturation': 'F'},
    'cabinet_nom': {'convention': 'I', 'devis': 'F'},
    'cabinet_barreau': {'convention': 'F'},
    'cabinet_adresse': {'convention': 'F', 'devis': 'F'},
    'avocat_nom': {'convention': 'I'},
    'lieu_signature': {'convention': 'F'},
    # champs propres aux questions ciblées (decision56109)
    'juridiction': {'recherche': 'I', 'redaction': 'I', 'devis': 'F'},
    'nombre_enfants': {'devis': 'F', 'redaction': 'F'},
    'bien_immobilier': {'devis': 'F', 'redaction': 'F'},
    'date_souhaitee': {'rendez_vous': 'I'},
    'objectif': {'recherche': 'I', 'redaction': 'I', 'courriel': 'F', 'devis': 'F'},
}
# Deux clés pour une même donnée : la clé du questionnaire fait foi (une seule question, jamais deux).
ALIAS = {'identite_client': 'client_nom', 'type_intervention': 'prestation'}
# Lacune de la mémoire du dossier → clé du registre, d'après son libellé (texte plié, sans accents) ; la première règle qui convient.
LACUNES = (
    (re.compile(r'courriel|e-?mail|adresse electronique'), 'client_courriel'),
    (re.compile(r'adresse.{0,40}cabinet'), 'cabinet_adresse'),
    (re.compile(r'adresse'), 'client_adresse'),
    (re.compile(r'\bsiren\b|\bsiret\b'), 'client_siren'),
    (re.compile(r'forme juridique'), 'client_forme'),
    (re.compile(r'represente par|representant'), 'client_representant'),
    (re.compile(r'juridiction|tribunal'), 'juridiction'),
    (re.compile(r'honoraire|montant du devis|prix'), 'honoraires_montant'),
    (re.compile(r'objet de la mission'), 'objet_mission'),
    (re.compile(r'droit applicable'), 'droit_applicable'),
    (re.compile(r'enfant'), 'nombre_enfants'),
    (re.compile(r'bien immobilier|immeuble'), 'bien_immobilier'),
    (re.compile(r'rendez-?vous|creneau'), 'date_souhaitee'),
    (re.compile(r'nom du client|identite du client|client concerne'), 'client_nom'),
)
# Type d'élément du lecteur (et nature d'un document) → étape par défaut.
ETAPES_TYPES = {'proposition': 'courriel', 'imap': 'courriel', 'gmail': 'courriel', 'note_ia': 'redaction'}
ETAPES_NATURES = {'convention': 'convention', 'conclusions': 'redaction', 'assignation': 'redaction', 'courrier': 'redaction',
                  'contrat': 'redaction', 'conditions_generales': 'redaction', 'note': 'recherche', 'courriel': 'courriel', 'devis': 'devis',
                  'facture': 'facturation'}

EXPORT = (('dossiers', 'informations_completees', 'completer56118_reponses', 'desk.sqlite3', 'matter'),)
EXPORT_EXCLUES = (('completer56118_recus', 'Suivi technique du logiciel (reçus d’idempotence de la carte « Informations à compléter »), sans contenu propre au cabinet.'),)
SCHEMA = '''
CREATE TABLE IF NOT EXISTS completer56118_reponses(id TEXT PRIMARY KEY, matter TEXT NOT NULL, champ TEXT NOT NULL, module TEXT NOT NULL,
  valeur TEXT NOT NULL DEFAULT '', portee TEXT NOT NULL, mission TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '', auteur TEXT NOT NULL,
  le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS completer56118_reponses_m ON completer56118_reponses(matter, champ, le);
CREATE TABLE IF NOT EXISTS completer56118_recus(compte TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL, reponse TEXT NOT NULL,
  quand TEXT NOT NULL, PRIMARY KEY(compte, cle));
'''
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict',
           'cle_reutilisee': '409 Conflict', 'cle_deja_utilisee': '409 Conflict', 'deja_confirme': '409 Conflict', 'operation_en_cours': '409 Conflict',
           'requete_trop_longue': '413 Payload Too Large', 'controle_acces_indisponible': '503 Service Unavailable', 'controle_indisponible': '503 Service Unavailable'}
MESSAGES = {
    'introuvable': 'Dossier introuvable, ou non accessible avec vos droits.',
    'role_insuffisant': 'Votre rôle ne permet pas de répondre à cette question.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.',
    'version_perimee': 'Cette information a changé entre-temps : rechargez l’élément. Rien n’a été modifié.',
    'cle_reutilisee': 'Cette demande a déjà servi pour une autre réponse : rechargez l’élément.',
    'cle_requise': 'Demande incomplète : rechargez l’élément.',
    'champ_inconnu': 'Question inconnue : rechargez l’élément.',
    'deja_confirme': 'Cette information est déjà confirmée : elle n’est pas redemandée.',
    'portee_refusee': 'Une réponse vaut pour cette mission ou pour ce dossier ; elle ne devient jamais une règle du cabinet.',
    'mission_requise': 'Aucune mission n’est rattachée à cet élément : choisissez « Ce dossier ».',
    'aucune_reponse': 'Aucune réponse saisie.',
    'valeur_invalide': 'Valeur invalide : vérifiez la saisie.',
    'precision_invalide': 'Précisez en 200 caractères au plus, sans donnée secrète.',
    'requete_trop_longue': 'Demande trop longue.',
    'controle_acces_indisponible': 'Contrôle des accès indisponible : réessayez dans un instant.',
    'controle_indisponible': 'Contrôle des droits momentanément indisponible : rien n’a été enregistré.',
}


# ------------------------------------------------------------------------------------------------ registre approuvé
def _registre():
    """{clé: {libelle, module, etapes}} : questions du questionnaire de mission, puis champs propres aux questions ciblées."""
    from . import decision56109 as DQ, questionnaire56117 as Q
    out = {}
    for c in Q.CHAMPS:
        out[c['cle']] = {'libelle': c['libelle'], 'module': 'questionnaire', 'etapes': dict(_ETAPES_CHAMPS.get(c['cle'], {}))}
    for champ in DQ.CHAMPS:
        cle = ALIAS.get(champ, champ)
        if cle not in out:
            out[cle] = {'libelle': DQ.QUESTIONS[champ], 'module': 'decision', 'etapes': dict(_ETAPES_CHAMPS.get(cle, {}))}
    return out


REGISTRE = _registre()


def cle_canonique(champ):
    return ALIAS.get(str(champ or ''), str(champ or ''))


def cle_de_lacune(texte):
    """Clé du registre désignée par le libellé d'une lacune, sinon ``None`` (la lacune reste une question à part)."""
    plie = re.sub(r'\s+', ' ', fold(str(texte or '')))
    for motif, cle in LACUNES:
        if motif.search(plie):
            return cle
    return None


def etape_de(type_element, nature=''):
    """Étape de l'élément ouvert dans le lecteur : nature du document si elle est connue, sinon le type de l'élément."""
    if type_element == 'document':
        return ETAPES_NATURES.get(str(nature or ''), 'redaction')
    return ETAPES_TYPES.get(str(type_element or ''), 'courriel')


def valider_cles(sortie, demandables):
    """Clés proposées par un modèle (JSON : liste de clés, au plus ``OUVERTS_MAX``) : seules des clés du registre, sans doublon, encore à
    demander. Le modèle choisit parmi les questions du schéma approuvé ; il ne crée ni question, ni libellé, ni formulaire."""
    if isinstance(sortie, str):
        if len(sortie.encode('utf-8')) > 2048:
            raise Stop('sortie_trop_grande')
        try:
            sortie = json.loads(sortie)
        except ValueError:
            raise Stop('json_invalide') from None
    if isinstance(sortie, dict) and set(sortie) == {'cles'}:
        sortie = sortie['cles']
    if not isinstance(sortie, list) or len(sortie) > OUVERTS_MAX or any(not isinstance(x, str) for x in sortie) or len(set(sortie)) != len(sortie):
        raise Stop('cles_invalides')
    cles = [cle_canonique(x) for x in sortie]
    if any(x not in REGISTRE and not LACUNE.match(x) for x in cles):
        raise Stop('champ_inconnu')
    if not set(cles) <= set(demandables):   # le serveur, pas le modèle, dit ce qui manque encore
        raise Stop('champ_deja_connu')
    return cles


# ------------------------------------------------------------------------------------------------ schéma, accès
def ensure_schema(desk):
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()


def message(code):
    return MESSAGES.get(code, 'Demande refusée.')


def _acces(desk, acteur, mid):
    """Acteur normalisé ; dossier absent, réservé ou illisible : le même 404 neutre (droits relus à chaque appel)."""
    from . import acces5697
    from .recherche5695 import dossiers_masques
    mid = str(mid or '')[:120]
    try:
        a = acces5697.exiger(desk, acteur, dossier_id=mid)
    except Stop as ex:
        if str(ex) == 'controle_acces_indisponible':
            raise
        raise Stop('introuvable') from None
    if not mid or mid in dossiers_masques(desk, a.compte, a.role):
        raise Stop('introuvable')
    return a


# ------------------------------------------------------------------------------------------------ lecture : état réuni des modules
def _questionnaire(desk, a, mid):
    from . import questionnaire56117 as Q
    try:
        return Q.etat(desk, a, mid, lecture=True)   # aucune écriture pendant l'affichage, pas même une migration
    except (Stop, sqlite3.Error):   # dossier hors du registre des dossiers ou questionnaire illisible : ses questions ne sont pas posées
        return None


def _questions_ciblees(desk, a, mid):
    from . import decision56109 as DQ
    try:
        if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_questions56109'").fetchone():
            return []                               # module jamais ouvert : aucune question, rien n'est créé pendant l'affichage
        liste = DQ.questions(desk, a.compte, a.role, etats=tuple(DQ.ETATS_QUESTION))
    except (Stop, sqlite3.Error):
        return []
    return [q for q in liste if q.get('dossier') == mid]


def _lacunes(desk, mid):
    from . import memoire5651
    try:
        if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='d51_gaps'").fetchone():
            return []
        return memoire5651.gaps(desk, mid, state=None)
    except (Stop, sqlite3.Error):
        return []


ETAPES_ENGAGEMENT = ('devis', 'convention', 'facturation')   # ce qu'une lacune « bloque l'engagement » bloque réellement


def _niveau_lacune(g, etape):
    """Une lacune n'est indispensable que pour les étapes qu'elle vise : ses étapes citées d'abord ; « bloque l'engagement » → devis,
    convention et facturation seulement (jamais une réponse à un courriel ni une recherche) ; « paragraphe » → rédaction ; sinon facultative."""
    etapes = {re.sub(r'[^a-z]+', '_', fold(str(x))).strip('_') for x in g.get('steps') or [] if str(x).strip()}
    if etapes:
        return 'I' if etape in etapes else 'F'
    if g.get('blocking') == 'engagement':
        return 'I' if etape in ETAPES_ENGAGEMENT else 'F'
    if g.get('blocking') == 'paragraphe':
        return 'I' if etape == 'redaction' else 'F'
    return 'F'


def _francais(desk, mid):
    """5.6.120 (lot QA2) : contrôles propres au droit français pour ce dossier (``juridiction56120.controles_francais``) ; panne : vrai."""
    try:
        from .juridiction56120 import controles_francais
        return controles_francais(desk, mid)
    except Exception:   # noqa: BLE001
        return True


def entrees(desk, a, mid, etape):
    """État réuni des trois modules pour un dossier : ({clé: entrée à demander}, {clé: donnée confirmée ou connue}, révision du
    questionnaire). Lecture seule."""
    et = _questionnaire(desk, a, mid)
    confirmes, candidats = {}, {}
    if et:
        for v in et['champs']:
            if v['origine'] == 'avocat':
                confirmes[v['cle']] = {'module': 'questionnaire', 'valeur': v['affichage'], 'par': v.get('par', ''), 'le': v.get('le', ''), 'confirme': True}
            elif v['origine'] == 'source':
                confirmes[v['cle']] = {'module': 'questionnaire', 'valeur': v['affichage'], 'sources': v['groupes'][0]['sources'] if v['groupes'] else [],
                                       'confirme': False}
            elif v['origine'] in ('manquant', 'contradiction'):
                candidats[v['cle']] = v
    ouvertes = {}
    for q in _questions_ciblees(desk, a, mid):
        cle = cle_canonique(q['champ'])
        if q['etat'] in ('repondue', 'inconnu'):
            confirmes.setdefault(cle, {'module': 'decision', 'valeur': q['etat'], 'confirme': True})
        elif cle not in ouvertes:
            ouvertes[cle] = q
    lacunes_cle, lacunes_libres = {}, []
    for g in _lacunes(desk, mid):
        if g.get('kind') == 'fichier_illisible':   # une pièce illisible n'est pas une information à saisir
            continue
        cle = cle_de_lacune(g['expected'])
        if g['state'] in ('resolue', 'abandonnee'):
            if cle:
                confirmes.setdefault(cle, {'module': 'lacune', 'valeur': g.get('answer') or '', 'confirme': True})
            continue
        if g['state'] != 'ouverte':
            continue
        if cle:
            lacunes_cle.setdefault(cle, []).append(g)
        else:
            lacunes_libres.append(g)
    out = {}
    for cle, spec in REGISTRE.items():
        if cle in confirmes:                       # confirmée n'importe où (ou reprise sans contradiction) : jamais redemandée
            continue
        v, q, gs = candidats.get(cle), ouvertes.get(cle), lacunes_cle.get(cle, [])
        if not (v or q or gs):
            continue
        niveau = spec['etapes'].get(etape)
        if cle == 'client_siren' and niveau == 'I' and not _francais(desk, mid):
            niveau = 'F'                           # 5.6.120 (lot QA2) : un dossier canadien n'est jamais bloqué faute de SIREN
        if not niveau:
            if not (q or gs):                       # question du questionnaire sans objet pour cette étape
                continue
            niveau = 'I' if any(_niveau_lacune(g, etape) == 'I' for g in gs) else 'F'
        elif any(_niveau_lacune(g, etape) == 'I' for g in gs):
            niveau = 'I'
        e = {'cle': cle, 'libelle': spec['libelle'], 'niveau': NIVEAUX[niveau], 'etapes': sorted(spec['etapes'], key=list(ETAPES).index),
             'etat': 'manquant', 'suggestions': [], 'type': 'texte', 'maxi': 300, 'cibles': []}
        if v and et:
            options = v.get('options') or {}
            e.update(type=v['type'], maxi=v['maxi'], aide=v.get('aide') or '')
            if v['origine'] == 'contradiction':
                e['etat'] = 'contradiction'
                e['suggestions'] = [{'valeur': g['valeur'], 'libelle': options.get(g['valeur'], g['valeur']) if v['type'] in ('choix', 'prestation') else g['valeur'],
                                     'sources': list(g['sources'])} for g in v['groupes']]
            elif v['type'] in ('choix', 'prestation'):
                e['suggestions'] = [{'valeur': k, 'libelle': l, 'sources': []} for k, l in options.items()]
            e['cibles'].append({'module': 'questionnaire', 'version': et['revision']})
        if q:
            if not e['cibles']:
                e['libelle'] = q['question']
                e['suggestions'] = [{'valeur': o['id'], 'libelle': o['libelle'], 'sources': []} for o in q['options'] if o['id'] != 'autre']
                e['maxi'] = 200
                e['etat'] = 'question'
            e['cibles'].append({'module': 'decision', 'id': q['id'], 'version': q['version'], 'champ': q['champ'], 'mission': q.get('mission', '')})
        for g in gs:
            e['cibles'].append({'module': 'lacune', 'id': g['id']})
        out[cle] = e
    for g in lacunes_libres:
        cle = 'lacune:' + g['id']
        out[cle] = {'cle': cle, 'libelle': g['expected'], 'niveau': NIVEAUX[_niveau_lacune(g, etape)], 'etapes': [], 'etat': 'manquant',
                    'suggestions': [], 'type': 'zone', 'maxi': 2000, 'aide': '', 'cibles': [{'module': 'lacune', 'id': g['id']}]}
    return out, confirmes, (et['revision'] if et else None)


def _peut(a, e):
    from . import decision56109 as DQ, questionnaire56117 as Q
    module = e['cibles'][0]['module'] if e['cibles'] else ''
    if module == 'questionnaire':
        return a.role in Q.ROLES_ACTION
    if module == 'decision':
        return a.role in DQ.ROLES
    return a.role in ROLES


def _public(a, e):
    cible = e['cibles'][0] if e['cibles'] else {}
    return {'cle': e['cle'], 'libelle': e['libelle'], 'niveau': e['niveau'], 'niveau_libelle': NIVEAUX_LIBELLES[e['niveau']],
            'etapes': [ETAPES[x] for x in e['etapes']], 'etat': e['etat'], 'suggestions': e['suggestions'][:12], 'libre': True,
            'type': e['type'], 'maxi': e['maxi'], 'aide': e.get('aide', ''), 'module': cible.get('module', ''), 'version': cible.get('version', 0),
            'peut_repondre': _peut(a, e)}


def carte(desk, acteur, mid, etape='', mission='', cles_proposees=None):
    """Carte du lecteur pour un dossier et une étape (``None`` : rien à compléter, ou pas de dossier). Lecture seule, jamais mise en cache.
    ``cles_proposees`` : clés choisies par un modèle dans le registre (``valider_cles``) ; elles passent devant, rien d'autre."""
    mid = str(mid or '')
    if not mid:
        return None
    a = _acces(desk, acteur, mid)
    etape = etape if etape in ETAPES else 'courriel'
    tout, _confirmes, _revision = entrees(desk, a, mid, etape)
    if not tout:
        return None
    ordre = list(tout)
    choisies = valider_cles(cles_proposees, ordre) if cles_proposees else []
    rang = {k: i for i, k in enumerate(ordre)}

    def cle_tri(k):   # clés choisies (registre), puis questions ouvertes par un module (classement, lacune), puis ordre du registre
        return (k not in choisies, choisies.index(k) if k in choisies else 0,
                not any(c['module'] != 'questionnaire' for c in tout[k]['cibles']), rang[k])
    indispensables = sorted((k for k in ordre if tout[k]['niveau'] == 'indispensable'), key=cle_tri)
    facultatifs = sorted((k for k in ordre if tout[k]['niveau'] == 'facultatif'), key=cle_tri)
    if not indispensables and not any(c['module'] != 'questionnaire' for e in tout.values() for c in e['cibles']):
        return None   # seulement des champs facultatifs du questionnaire : rien n'est demandé pour cette étape (pas de carte à chaque courriel)
    ouverts = indispensables[:OUVERTS_MAX]
    if len(ouverts) < OUVERTS_MIN:   # trois champs utiles au moins d'abord, quand il y en a
        ouverts += facultatifs[:OUVERTS_MIN - len(ouverts)]
    autres = [k for k in indispensables + facultatifs if k not in ouverts]
    mission = str(mission or '')[:120]
    return {'titre': TITRE, 'dossier': mid, 'etape': etape, 'etape_libelle': ETAPES[etape], 'mission': mission,
            'portees': [{'valeur': k, 'libelle': v} for k, v in PORTEES.items() if k == 'dossier' or mission],
            'portee': 'mission' if mission else 'dossier', 'champs': [_public(a, tout[k]) for k in ouverts],
            'autres': [_public(a, tout[k]) for k in autres], 'total': len(tout),
            'indispensables': len(indispensables)}


# ------------------------------------------------------------------------------------------------ écriture unique, redistribuée
def _empreinte(valeur):
    return hashlib.sha256(json.dumps(valeur, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _recu(desk, compte, cle, empreinte):
    if not CLE.match(str(cle or '')):
        raise Stop('cle_requise')
    r = desk.db.execute('SELECT empreinte, reponse FROM completer56118_recus WHERE compte=? AND cle=?', (compte, cle)).fetchone()
    if r and r['empreinte'] != empreinte:
        raise Stop('cle_reutilisee')
    return json.loads(r['reponse']) if r else None


def _cle_module(compte, cle, module):
    """Clé transmise au module propriétaire, dérivée de la clé de la carte et du compte (même geste = même clé)."""
    return 'c118-%s' % hashlib.sha256(('%s|%s|%s' % (compte, cle, module)).encode()).hexdigest()[:40]


def _texte(valeur, maxi):
    if valeur is None:
        return ''
    if not isinstance(valeur, (str, int, float)) or isinstance(valeur, bool):
        raise Stop('valeur_invalide')
    texte = str(valeur).replace('\r\n', '\n').strip()
    if len(texte) > maxi:
        raise Stop('valeur_invalide')
    return texte


def repondre(desk, acteur, data):
    """Réponse à une question de la carte : clé du registre (ou lacune), suggestion choisie ou saisie libre, portée (mission ou dossier),
    version attendue de la question. Redistribuée vers le module propriétaire ; la carte renvoyée est recalculée (jamais celle du reçu)."""
    data = data if isinstance(data, dict) else {}
    mid = str(data.get('d') or '')[:120]
    a = _acces(desk, acteur, mid)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    champ = str(data.get('champ') or '')
    if champ not in REGISTRE and not LACUNE.match(champ):
        raise Stop('champ_inconnu')                 # aucune question hors du registre approuvé
    mission = _texte(data.get('mission'), 120)
    portee = str(data.get('portee') or ('mission' if mission else 'dossier'))
    if portee not in PORTEES:
        raise Stop('portee_refusee')                # « cabinet » ou autre : jamais une règle du cabinet
    if portee == 'mission' and not mission:
        raise Stop('mission_requise')
    valeur, texte = _texte(data.get('valeur'), 4000), _texte(data.get('texte'), 4000)
    if not valeur and not texte:
        raise Stop('aucune_reponse')
    etape = str(data.get('etape') or '')
    etape = etape if etape in ETAPES else 'courriel'
    parametres = {'d': mid, 'c': champ, 'v': valeur, 't': texte, 'p': portee, 'm': mission, 'n': str(data.get('version', ''))}
    cle = str(data.get('cle') or '')
    deja = _recu(desk, a.compte, cle, _empreinte(parametres))
    if deja is not None:
        return {**deja, 'rejoue': True, 'carte': carte(desk, a, mid, etape, mission)}
    tout, _confirmes, _rev = entrees(desk, a, mid, etape)
    if champ not in tout:
        # une autre étape peut poser la question : on la cherche sans filtre d'étape avant de dire « déjà confirmée »
        for autre in ETAPES:
            tout, _c, _r = entrees(desk, a, mid, autre)
            if champ in tout:
                break
        else:
            raise Stop('deja_confirme')
    e = tout[champ]
    principale = e['cibles'][0]
    if str(data.get('version', '')) not in ('', str(principale.get('version', 0))):   # même défaut que la carte (``_public``)
        raise Stop('version_perimee')
    meta = {'portee': portee, 'mission': mission, 'source': SOURCE, 'origine': 'suggestion' if valeur and not texte else 'saisie'}
    reponse = texte or valeur
    if principale['module'] == 'questionnaire':
        from . import questionnaire56117 as Q
        valeurs, autres = ({champ: valeur}, {}) if valeur and not texte else ({}, {champ: texte})
        Q.repondre(desk, a, mid, valeurs, autres, principale['version'], _cle_module(a.compte, cle, 'q'), meta=meta)
        if valeur and not texte:
            reponse = next((s['libelle'] for s in e['suggestions'] if s['valeur'] == valeur), valeur)
    elif principale['module'] == 'decision':
        from . import decision56109 as DQ
        options = {s['valeur'] for s in e['suggestions']}
        if valeur and not texte and valeur in options:
            corps = {'id': principale['id'], 'version': principale['version'], 'valeur': valeur}
            reponse = next((s['libelle'] for s in e['suggestions'] if s['valeur'] == valeur), valeur)
        else:
            corps = {'id': principale['id'], 'version': principale['version'], 'valeur': 'autre', 'texte': texte or valeur}
        DQ.repondre(desk, a.compte, a.role, corps, meta=meta)
    else:
        from . import memoire5651
        memoire5651.resolve_gap(desk, mid, principale['id'], a.compte, reponse[:2000])
    _suites(desk, a, mid, e, champ, reponse, meta)
    quand = desk.now()
    desk.db.execute('INSERT INTO completer56118_reponses(id,matter,champ,module,valeur,portee,mission,source,auteur,le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (uuid.uuid4().hex, mid, champ, principale['module'], str(reponse)[:4000], portee, mission, SOURCE, a.compte, quand))
    out = {'ok': True, 'dossier': mid, 'champ': champ, 'module': principale['module'], 'portee': portee, 'mission': mission, 'par': a.compte, 'le': quand,
           'message': 'Réponse enregistrée ; elle ne sera pas redemandée.'}
    desk.db.execute('INSERT OR IGNORE INTO completer56118_recus VALUES(?,?,?,?,?)', (a.compte, cle, _empreinte(parametres), json.dumps(out, ensure_ascii=False), quand))
    desk.db.commit()
    desk.audit('completer56118_reponse', {'dossier': mid, 'champ': champ, 'module': principale['module'], 'portee': portee, 'par': a.compte})
    return {**out, 'carte': carte(desk, a, mid, etape, mission)}


def _suites(desk, a, mid, e, champ, reponse, meta):
    """Mêmes données ailleurs : question ciblée sur la même donnée et lacunes rattachées, closes avec la réponse (au mieux : un refus d'un
    module secondaire n'annule pas la réponse enregistrée chez le propriétaire)."""
    from . import decision56109 as DQ, memoire5651
    for c in e['cibles'][1:]:
        try:
            if c['module'] == 'decision':
                DQ.repondre(desk, a.compte, a.role, {'id': c['id'], 'version': c['version'], 'valeur': 'autre', 'texte': str(reponse)[:200]}, meta=meta)
            elif c['module'] == 'lacune':
                memoire5651.resolve_gap(desk, mid, c['id'], a.compte, str(reponse)[:2000])
        except Stop:
            continue


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api):
    """``standalone_auth.allowed`` : trois rôles ; dossier, question et droits relus par le service."""
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if role not in ROLES:
        return False
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    return method == 'POST' and reste in ECRITURES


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
            raise Stop('role_insuffisant' if method == 'POST' and reste in ECRITURES and acteur[1] in ROLES else 'introuvable')
        if method in ('GET', 'HEAD'):
            return _json({'carte': carte(desk, acteur, str(args.get('d') or ''), str(args.get('etape') or ''), str(args.get('mission') or ''))})
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        return _json(repondre(desk, acteur, check_post(env, auth)))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('dossier_reserve', 'dossier_absent', 'acteur_requis'):
            code = 'introuvable'
        if code == 'cle_deja_utilisee':
            code = 'cle_reutilisee'
        return _json({'error': code, 'message': message(code) if code in MESSAGES else _message_module(code)}, STATUTS.get(code, '422 Unprocessable Entity'))


def _message_module(code):
    """Refus d'un module propriétaire, dit avec ses propres mots."""
    from . import decision56109 as DQ, questionnaire56117 as Q
    if code in Q.MESSAGES:
        return Q.message(code)
    return DQ.MESSAGES.get(code, message(code))
