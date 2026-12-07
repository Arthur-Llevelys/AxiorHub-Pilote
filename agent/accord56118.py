"""5.6.118 (lot I, I1 — audit E06) : accord de mission, en une phrase, avant le travail.

Au lancement, la carte de la mission dit en une phrase ce que l'assistant va faire (« Je prépare les documents et les brouillons pour le
dossier DOS-001 ») avec un bouton « Prendre en charge » ; le détail replié donne les opérations, les sources, les sites exacts, les
fichiers, la destination des productions, le budget et l'expiration.

- **Un seul système de droits** : l'accord est une ligne de ``poste56109_autorisations`` (``nature = 'mission56118'``), étendue par des
  colonnes ajoutées (``poste56109.COLONNES56118``) ; pause, reprise et révocation passent par ``poste56109.changer_etat`` (révision
  incrémentée : une étape en vol échoue à son contrôle de sortie).
- **Valeurs posées par le code** (``proposition``) à partir de la mission validée par la personne (``missions_v567`` : type, dossier, pièces
  choisies) et des réglages du cabinet (sites autorisés, fournisseurs actifs, plafond de mission). Ni une pièce, ni le texte de la demande,
  ni une sortie du modèle n'y entrent : la personne ne renvoie que l'EMPREINTE de ce qu'elle a vu, et le serveur recalcule la proposition ;
  une proposition qui a changé entre-temps est refusée (« relisez-la »). L'empreinte est recalculée à chaque contrôle : une ligne altérée
  ne couvre plus rien.
- **Les droits du compte et la politique de confidentialité priment** : le contrôle relit le compte (actif, rôle inchangé) et les droits
  sur le dossier ; l'accord ne remplace jamais la politique des données (``data_policy5689``), qui reste appliquée par chaque transport.
- **Bornes relues à chaque effet externe** (``controler``) : état, expiration, intégrité, pause globale, opération, site exact, budget.
  Une opération hors périmètre lève ``HorsPerimetre`` avec l'extension PRÉCISE (opération et site) ; elle est inscrite comme demande
  (``demander_extension``) et seule la personne l'accorde (``decider_extension``). Une action déjà couverte ne demande rien : aucune
  confirmation pour chaque recherche ou clic.
- Pause, Arrêter, Reprendre : l'état affiché est relu de la base après l'action (jamais supposé par l'interface).
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import secrets
import sqlite3

from .common import Stop
from .poste56109 import CLE, MAX_DUREE_MINUTES, Refus

NATURE = 'mission56118'
VERSION = 1
DUREE_MINUTES = 120
ROLES = ('administrateur', 'avocat', 'assistant')
OPERATIONS = {
    'lire_dossier': 'Lire les pièces du dossier',
    'rechercher_dossier': 'Rechercher dans les fichiers du dossier',
    'modele_local': 'Utiliser le modèle local du cabinet',
    'modele_externe': 'Utiliser un modèle externe autorisé par le cabinet (texte pseudonymisé)',
    'preparer_document': 'Préparer des projets de documents (rien n’est envoyé)',
    'brouillon_courriel': 'Préparer un brouillon de courriel (rien n’est envoyé)',
    'navigateur': 'Consulter les sites listés avec le navigateur supervisé',
    'registre': 'Consulter des registres publics d’entreprises',
    'source_juridique': 'Consulter des sources juridiques',
    'recherche_web': 'Faire des recherches sur le web',
    'service_externe': 'Contacter un autre service externe',
}
# outils fermés du médiateur (``poste56109``) → opérations de l'accord
OUTILS = {'lire_fichiers': 'lire_dossier', 'rechercher_fichiers': 'rechercher_dossier', 'navigateur': 'navigateur', 'recherche_web': 'recherche_web',
          'recherche_juridique': 'source_juridique', 'preparer_document': 'preparer_document', 'convertir_copie': 'preparer_document',
          'publier_brouillon': 'preparer_document'}
AVEC_CIBLE = ('navigateur', 'recherche_web')          # opérations bornées à des sites exacts
DESTINATIONS = {'dossier': 'Dossier %s, projets à relire (rien n’est envoyé)', 'brouillons': 'Vos brouillons de messagerie (rien n’est envoyé)',
                'mission': 'Dans cette mission seulement (rien n’est déposé)'}
ETATS = {'active': 'Accord actif', 'suspendue': 'Accord en pause', 'revoquee': 'Accord arrêté', 'expiree': 'Accord expiré'}
MESSAGES = {
    'accord_modifie': 'La proposition a changé depuis son affichage : relisez-la avant de la prendre en charge. Rien n’a été enregistré.',
    'accord_revoque': 'L’accord de cette mission est arrêté : rien d’autre ne sera fait.',
    'accord_suspendu': 'L’accord de cette mission est en pause : « Reprendre » pour continuer.',
    'accord_expire': 'L’accord de cette mission a expiré : prenez-la de nouveau en charge pour continuer.',
    'accord_altere': 'L’accord enregistré ne correspond plus à ce qui a été pris en charge : il ne couvre plus rien.',
    'hors_perimetre': 'Cette opération n’est pas couverte par l’accord : une extension précise est demandée.',
    'budget_accord_atteint': 'Le budget de l’accord est atteint : rien n’a été transmis.',
    'role_change': 'Le rôle du compte a changé depuis la prise en charge : l’accord ne couvre plus rien.',
    'droits_retires_sur_le_dossier': 'Vos droits sur ce dossier ont changé : l’accord ne couvre plus ce dossier.',
    'extension_introuvable': 'Demande d’extension introuvable ou déjà traitée.',
    'mission_terminee': 'Cette mission est terminée : il n’y a plus rien à prendre en charge.',
    'introuvable': 'Élément introuvable, ou action non permise.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'cle_requise': 'Demande incomplète : rechargez la page.', 'cle_reutilisee': 'Cette demande a déjà servi pour une autre action : rechargez la page.',
    'autorisation_revoquee': 'L’accord est déjà arrêté.', 'requete_trop_longue': 'Demande trop longue.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.', 'version_perimee': 'L’accord a changé entre-temps : rechargez la page.',
}
FINALES = ('cancelled', 'abstained')


class HorsPerimetre(Refus):
    """Opération hors de l'accord : ``extension`` décrit exactement ce qui serait à accorder (jamais plus large)."""

    def __init__(self, extension):
        super().__init__('hors_perimetre')
        self.extension = extension


# ======================================================================================== outils
def _maintenant():
    return datetime.now(timezone.utc)


def _iso(dt=None):
    return (dt or _maintenant()).isoformat()


def _fin(iso):
    try:
        d = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def empreinte(contenu):
    return hashlib.sha256(_canon({'v': VERSION, **contenu}).encode('utf-8')).hexdigest()


def _hote(valeur):
    """Site exact (hôte, sans schéma, chemin ni paramètre) ; '' si la valeur n'en est pas un."""
    v = str(valeur or '').strip().lower()
    if '://' in v:
        from urllib.parse import urlsplit
        try:
            v = urlsplit(v).hostname or ''
        except ValueError:
            return ''
    v = v.split('/', 1)[0].split('?', 1)[0].rstrip('.')
    return v if re.fullmatch(r'[a-z0-9.-]{1,253}', v) and '.' in v else ''


def _couvre(domaines, hote):
    return bool(hote) and any(hote == d or hote.endswith('.' + d) for d in domaines)


def _json(valeur, defaut):
    try:
        out = json.loads(valeur or '')
    except (TypeError, ValueError):
        return defaut
    return out if isinstance(out, type(defaut)) else defaut


def _ecrire(db):
    if db.in_transaction:
        db.commit()


# ======================================================================================== proposition (posée par le code)
def _externe_possible(desk):
    """Un fournisseur externe actif existe-t-il dans la configuration du cabinet ? (lecture seule, aucun appel)"""
    try:
        from .ai_gateway import provider_registry
        return sorted(k for k, p in provider_registry(desk.c).items() if p.get('type') not in (None, 'ollama') and p.get('enabled', True))
    except Exception:   # noqa: BLE001 — configuration illisible : rien d'externe n'est proposé
        return []


def _plafond_micro(desk):
    from .budget_ledger5689 import micro
    from .politique5682 import normalize
    try:
        return micro(normalize(desk.settings('ai:politique', {}) or {})['plafond_mission_usd'])
    except Exception:   # noqa: BLE001 — plafond illisible : aucun coût externe couvert
        return 0


def _sites(desk):
    from .navigateur5673 import sites
    return sorted({h for h in (_hote(x) for x in sites(desk)) if h})


def _phrase(kind, matter):
    cible = ('pour le dossier %s' % matter) if matter else 'pour le cabinet (sans dossier)'
    if kind == 'mail':
        return 'Je prépare le brouillon de réponse ' + cible
    if kind == 'question':
        return ('Je recherche la réponse dans le dossier %s' % matter) if matter else 'Je recherche la réponse dans les dossiers que vous pouvez consulter'
    return 'Je prépare les documents et les brouillons ' + cible


def contenu_proposition(desk, mission):
    """Contenu de l'accord pour une mission (``missions_v567``, ligne lue par le serveur). Rien ne vient du texte de la demande, d'une pièce
    ni d'une sortie du modèle : seulement le type de la mission, son dossier, les pièces choisies par la personne et les réglages du cabinet."""
    kind, matter = str(mission.get('kind') or ''), str(mission.get('matter') or '')
    ctx = mission.get('context')
    ctx = ctx if isinstance(ctx, dict) else _json(ctx, {})
    operations = ['modele_local']
    if matter:
        operations += ['lire_dossier', 'rechercher_dossier']
    if kind == 'mail':
        operations.append('brouillon_courriel')
        destination = 'brouillons'
    elif kind == 'question':
        destination = 'mission'
    else:
        if matter:
            operations.append('preparer_document')
        destination = 'dossier' if matter else 'mission'
    externes = _externe_possible(desk)
    if externes:
        operations.append('modele_externe')
    domaines = _sites(desk)
    if domaines:
        operations.append('navigateur')
    fichiers = sorted({str(x)[:300] for x in list(ctx.get('selected_documents') or []) + list(ctx.get('attachments') or []) if str(x).strip()})[:50]
    return {'mission': str(mission['id']), 'phrase': _phrase(kind, matter), 'operations': sorted(set(operations)),
            'sources': [matter] if matter else [], 'sorties': ['brouillon:' + matter] if matter and destination == 'dossier' else [],
            'domaines': domaines, 'fichiers': fichiers, 'destination': destination,
            'budget_micro': _plafond_micro(desk) if externes else 0, 'budget_devise': 'USD', 'duree': DUREE_MINUTES}


def _contenu_de_ligne(row):
    return {'mission': row['mission'], 'phrase': row['phrase'], 'operations': _json(row['operations'], []), 'sources': _json(row['sources'], []),
            'sorties': _json(row['sorties'], []), 'domaines': _json(row['domaines'], []), 'fichiers': _json(row['fichiers'], []),
            'destination': row['destination'], 'budget_micro': row['budget_micro'], 'budget_devise': row['budget_devise'], 'duree': row['duree_minutes']}


def _mission(desk, acteur, mission_id):
    from . import missions567
    compte, role = acteur
    try:
        return missions567._row(desk, str(mission_id or ''), compte, role == 'administrateur')
    except Stop:
        raise Stop('introuvable') from None


def _montant(micro_, devise):
    if micro_ is None:
        return ''
    from decimal import Decimal
    valeur = (Decimal(int(micro_)) / Decimal(1_000_000)).quantize(Decimal('0.01'))
    return ('%s %s' % (valeur, devise)).replace('.', ',')


def detail(contenu, expire=''):
    """Détail lisible (replié dans la carte) : opérations, sources, sites exacts, fichiers, destination, budget, expiration."""
    ops = [OPERATIONS.get(o, o) for o in contenu['operations']]
    sources = ['Dossier %s' % s for s in contenu['sources']] or ['Aucun dossier (demande générale)']
    sites = list(contenu['domaines']) or ['Aucun site']
    fichiers = [str(f).rstrip('/').rsplit('/', 1)[-1] for f in contenu['fichiers']] or ['Aucun fichier joint']
    dest = DESTINATIONS.get(contenu['destination'], contenu['destination'])
    if '%s' in dest:
        dest = dest % (contenu['sources'][0] if contenu['sources'] else '')
    budget = ('Plafond de la mission : %s' % _montant(contenu['budget_micro'], contenu['budget_devise'])) if contenu['budget_micro'] \
        else 'Aucun coût externe (modèle local)'
    fin = ('Jusqu’au %s' % expire) if expire else ('%d h après la prise en charge' % max(1, int(contenu['duree']) // 60))
    return [{'cle': 'operations', 'titre': 'Opérations', 'valeurs': ops}, {'cle': 'sources', 'titre': 'Sources', 'valeurs': sources},
            {'cle': 'sites', 'titre': 'Sites exacts', 'valeurs': sites}, {'cle': 'fichiers', 'titre': 'Fichiers', 'valeurs': fichiers},
            {'cle': 'destination', 'titre': 'Destination des productions', 'valeurs': [dest]}, {'cle': 'budget', 'titre': 'Budget', 'valeurs': [budget]},
            {'cle': 'expiration', 'titre': 'Expiration', 'valeurs': [fin]}]


def proposition(desk, acteur, mission_id):
    row = _mission(desk, acteur, mission_id)
    contenu = contenu_proposition(desk, row)
    return {'mission': row['id'], 'phrase': contenu['phrase'], 'detail': detail(contenu), 'empreinte': empreinte(contenu)}


# ======================================================================================== prise en charge
def _ligne(db, ident):
    db.row_factory = sqlite3.Row
    return db.execute('SELECT * FROM poste56109_autorisations WHERE id=?', (str(ident or '')[:64],)).fetchone()


def dernier_accord(db, mission):
    """Dernier accord (toute situation) d'une mission ``missions_v567`` ; None s'il n'y en a pas."""
    db.row_factory = sqlite3.Row
    try:
        return db.execute('SELECT * FROM poste56109_autorisations WHERE mission=? AND nature=? ORDER BY cree_le DESC, rowid DESC LIMIT 1',
                          (str(mission or ''), NATURE)).fetchone()
    except sqlite3.OperationalError:          # table ou colonnes absentes (base jamais migrée) : aucun accord
        return None


def prendre_en_charge(desk, acteur, mission_id, empreinte_vue, cle):
    """« Prendre en charge » : la personne a vu la proposition ; le serveur la recalcule et l'enregistre si elle est identique."""
    from . import poste56109 as P
    compte, role = acteur
    if role not in ROLES:
        raise Stop('role_insuffisant')
    if not CLE.match(str(cle or '')):
        raise Stop('cle_requise')
    P.ensure_schema(desk)
    row = _mission(desk, acteur, mission_id)
    if str(row.get('state') or '') in FINALES:
        raise Stop('mission_terminee')
    contenu = contenu_proposition(desk, row)
    signe = empreinte(contenu)
    if str(empreinte_vue or '') != signe:
        raise Stop('accord_modifie')
    deja = desk.db.execute('SELECT * FROM poste56109_autorisations WHERE utilisateur=? AND cle=?', (compte, cle)).fetchone()
    if deja:
        if deja['empreinte'] != signe or deja['mission'] != row['id']:
            raise Stop('cle_reutilisee')
        return {**etat_accord(desk, deja), 'rejoue': True}
    courant = dernier_accord(desk.db, row['id'])
    if courant is not None and courant['etat'] != 'revoquee' and (_fin(courant['expire']) or _maintenant()) > _maintenant() \
            and courant['empreinte'] == signe:
        return {**etat_accord(desk, courant), 'rejoue': True}       # déjà pris en charge, même contenu : aucun doublon
    for mid in contenu['sources']:
        from .acces5697 import peut_lire_dossier
        if not peut_lire_dossier(desk, acteur, mid):
            raise Stop('introuvable')
    ident, quand = secrets.token_hex(16), _maintenant()
    duree = max(5, min(int(contenu['duree']), MAX_DUREE_MINUTES))
    poste, cabinet = P.identite_poste(desk), P._cabinet(desk)     # lus AVANT la transaction (la clé du poste peut être créée)
    _ecrire(desk.db)
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        _inserer(desk, row, contenu, ident, quand, duree, compte, role, poste, cabinet, cle, signe)
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.audit('accord56118_pris', {'accord': ident, 'mission': row['id'], 'par': str(compte)[:120]})
    return etat_accord(desk, _ligne(desk.db, ident))


def _inserer(desk, row, contenu, ident, quand, duree, compte, role, poste, cabinet, cle, signe):
    # un accord précédent de la même mission (contenu différent : réglages changés depuis) est remplacé, jamais laissé actif à côté
    desk.db.execute("UPDATE poste56109_autorisations SET etat='revoquee', revision=revision+1, maj_le=? WHERE mission=? AND nature=? AND etat!='revoquee'",
                    (_iso(quand), row['id'], NATURE))
    desk.db.execute('INSERT INTO poste56109_autorisations(id,mission,utilisateur,role,cabinet,poste,revision,etat,expire,sources,sorties,domaines,'
                    'connecteurs,reseau_interdit,limite_etapes,etapes,catalogue,cle,cree_le,maj_le,nature,phrase,operations,fichiers,destination,'
                    'budget_micro,budget_devise,duree_minutes,extensions,empreinte) VALUES(?,?,?,?,?,?,1,?,?,?,?,?,?,0,40,0,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, row['id'], compte, role, cabinet, poste, 'active', _iso(quand + timedelta(minutes=duree)),
                     json.dumps(contenu['sources']), json.dumps(contenu['sorties']), json.dumps(contenu['domaines']), '[]', '{}', cle, _iso(quand),
                     _iso(quand), NATURE, contenu['phrase'], json.dumps(contenu['operations']), json.dumps(contenu['fichiers'], ensure_ascii=False),
                     contenu['destination'], contenu['budget_micro'], contenu['budget_devise'], duree, '[]', signe))
    from . import missions567
    missions567._inscrire(desk, row['id'], 'accord56118_pris', {'accord': ident, 'operations': len(contenu['operations']), 'sites': len(contenu['domaines'])})


# ======================================================================================== état réel, pause, reprise, arrêt
def _etat_reel(row):
    if row['etat'] == 'revoquee':
        return 'revoquee'
    fin = _fin(row['expire'])
    if fin is None or fin <= _maintenant():
        return 'expiree'
    return row['etat']


def integre(row):
    return not row['empreinte'] or row['empreinte'] == empreinte(_contenu_de_ligne(row))


def etat_accord(desk, row):
    contenu = _contenu_de_ligne(row)
    etat = _etat_reel(row)
    fin = _fin(row['expire'])
    exts = _json(row['extensions'], [])
    return {'id': row['id'], 'mission': row['mission'], 'etat': etat, 'libelle': ETATS.get(etat, etat), 'revision': row['revision'],
            'phrase': row['phrase'], 'expire': row['expire'], 'integre': integre(row),
            'detail': detail(contenu, fin.astimezone().strftime('%d/%m/%Y %H:%M') if fin else ''),
            'extensions': [{'id': x.get('id'), 'texte': texte_extension(x), 'etat': x.get('etat')} for x in exts if isinstance(x, dict)],
            'actions': (['pause', 'arreter'] if etat == 'active' else (['reprendre', 'arreter'] if etat == 'suspendue' else []))}


def _accord_de(desk, acteur, ident):
    from . import poste56109 as P
    P.ensure_schema(desk)
    row = _ligne(desk.db, ident)
    compte, role = acteur
    if not row or row['nature'] != NATURE or (row['utilisateur'] != compte and role != 'administrateur'):
        raise Stop('introuvable')
    return row


def changer(desk, acteur, ident, action, version=None):
    """Pause (aucun nouvel effet), Reprendre, Arrêter (définitif) : par ``poste56109.changer_etat`` ; l'état rendu est relu de la base."""
    from . import poste56109 as P
    row = _accord_de(desk, acteur, ident)
    cible = {'pause': 'suspendue', 'reprendre': 'active', 'arreter': 'revoquee'}.get(str(action))
    if cible is None:
        raise Stop('etat_invalide')
    if cible == 'active' and _etat_reel(row) == 'expiree':
        raise Stop('accord_expire')
    P.changer_etat(desk, acteur, row['id'], cible, version)
    return etat_accord(desk, _ligne(desk.db, row['id']))


# ======================================================================================== contrôle à chaque effet externe
def controler(db, ident, operation, cible='', *, desk=None, acteur=None, engage_micro=None):
    """Bornes de l'accord relues MAINTENANT, juste avant l'effet. Lève ``Refus`` (motif) ou ``HorsPerimetre`` (extension précise).
    ``desk`` et ``acteur`` (quand on les a) : le compte et les droits sur le dossier sont relus aussi — ils priment sur l'accord."""
    row = _ligne(db, ident)
    if not row:
        raise Refus('accord_revoque')
    etat = _etat_reel(row)
    if etat == 'revoquee':
        raise Refus('accord_revoque')
    if row['nature'] == NATURE and not integre(row):
        raise Refus('accord_altere')
    if etat == 'suspendue':
        raise Refus('accord_suspendu')
    if etat == 'expiree':
        raise Refus('accord_expire')
    if desk is not None:
        from .arret5643 import reason_to_stop
        try:
            pause = reason_to_stop((getattr(desk, 'c', None) or {}).get('state_dir'))
        except Stop as ex:
            pause = str(ex).split(':')[0] or 'controle_pause_indisponible'
        if pause:
            raise Refus(pause)
    if acteur is not None and desk is not None:
        _droits(desk, acteur, row)
    if row['nature'] != NATURE:          # autorisation d'étape plus ancienne (lot O) : ses propres bornes, relues par le médiateur
        return {'couvert': True, 'accord': row['id'], 'revision': row['revision']}
    operations = set(_json(row['operations'], []))
    accordees = [x for x in _json(row['extensions'], []) if isinstance(x, dict) and x.get('etat') == 'accordee']
    hote = _hote(cible)
    if operation not in operations and not any(x.get('operation') == operation and (not x.get('cible') or x.get('cible') == hote) for x in accordees):
        raise HorsPerimetre({'operation': operation, 'cible': hote if operation in AVEC_CIBLE else ''})
    if operation in AVEC_CIBLE:
        domaines = set(_json(row['domaines'], [])) | {x.get('cible') for x in accordees if x.get('operation') == operation and x.get('cible')}
        if not _couvre(domaines, hote):
            raise HorsPerimetre({'operation': operation, 'cible': hote})
    if operation == 'modele_externe' and row['budget_micro'] is not None and engage_micro is not None and int(engage_micro) >= int(row['budget_micro']):
        raise Refus('budget_accord_atteint')
    return {'couvert': True, 'accord': row['id'], 'revision': row['revision']}


def _droits(desk, acteur, row):
    """Le compte et ses droits priment : désactivé, rôle changé, dossier retiré → l'accord ne couvre plus rien."""
    from .comptes56108 import compte_actuel
    owner, role = acteur
    try:
        compte = compte_actuel(desk, owner)
    except Stop as ex:
        raise Refus(str(ex).split(':')[0]) from None
    if compte.get('role') and row['role'] and compte['role'] != row['role'] and compte['role'] != 'administrateur':
        raise Refus('role_change')
    from .acces5697 import peut_lire_dossier
    for mid in _json(row['sources'], []):
        if not peut_lire_dossier(desk, (owner, compte.get('role') or role), mid):
            raise Refus('droits_retires_sur_le_dossier')


def controler_etape(desk, acteur, ident, action):
    """Étape du médiateur du poste (``poste56109.executer``) : outil → opération ; hors périmètre → extension demandée, puis refus."""
    operation = OUTILS.get(getattr(action, 'outil', ''), 'service_externe')
    cible = getattr(action, 'url', '') if operation in AVEC_CIBLE else ''
    try:
        return controler(desk.db, ident, operation, cible, desk=desk, acteur=acteur)
    except HorsPerimetre as ex:
        demander_extension(desk.db, ident, ex.extension)
        raise


# ======================================================================================== extensions précises
def texte_extension(ext):
    op, cible = str(ext.get('operation') or ''), str(ext.get('cible') or '')
    if cible:
        return ('Consulter le site %s' % cible) if op == 'navigateur' else ('Rechercher sur %s' % cible)
    return OPERATIONS.get(op, op)


def demander_extension(db, ident, extension):
    """Inscrit la demande d'extension PRÉCISE (opération, site) ; une même demande en attente n'est pas dupliquée. Rien n'est accordé ici."""
    op = str((extension or {}).get('operation') or '')
    if op not in OPERATIONS:
        return None
    cible = _hote((extension or {}).get('cible')) if op in AVEC_CIBLE else ''
    db.row_factory = sqlite3.Row
    row = db.execute('SELECT extensions FROM poste56109_autorisations WHERE id=?', (ident,)).fetchone()
    if not row:
        return None
    exts = _json(row['extensions'], [])
    for x in exts:
        if isinstance(x, dict) and x.get('operation') == op and x.get('cible', '') == cible and x.get('etat') in ('demandee', 'refusee', 'accordee'):
            return x
    x = {'id': secrets.token_hex(6), 'operation': op, 'cible': cible, 'etat': 'demandee', 'demandee_le': _iso()}
    exts.append(x)
    db.execute('UPDATE poste56109_autorisations SET extensions=?, maj_le=? WHERE id=?', (json.dumps(exts[-50:], ensure_ascii=False), _iso(), ident))
    db.commit()
    return x


def decider_extension(desk, acteur, ident, extension_id, accorder):
    """Seule la personne qui a pris la mission en charge (ou un administrateur) accorde ou refuse l'extension demandée, telle quelle."""
    row = _accord_de(desk, acteur, ident)
    if _etat_reel(row) == 'revoquee':
        raise Stop('autorisation_revoquee')
    exts = _json(row['extensions'], [])
    cible = next((x for x in exts if isinstance(x, dict) and x.get('id') == str(extension_id or '') and x.get('etat') == 'demandee'), None)
    if cible is None:
        raise Stop('extension_introuvable')
    cible.update(etat='accordee' if accorder else 'refusee', par=str(acteur[0])[:120], le=_iso())
    desk.db.execute('UPDATE poste56109_autorisations SET extensions=?, maj_le=? WHERE id=?', (json.dumps(exts, ensure_ascii=False), _iso(), row['id']))
    from . import missions567
    missions567._inscrire(desk, row['mission'], 'accord56118_extension', {'accord': row['id'], 'operation': cible['operation'], 'accordee': bool(accorder)})
    desk.db.commit()
    desk.audit('accord56118_extension', {'accord': row['id'], 'operation': cible['operation'], 'accordee': bool(accorder), 'par': str(acteur[0])[:120]})
    return etat_accord(desk, _ligne(desk.db, row['id']))


def accorder_site_navigateur(desk, ident, site, par):
    """Navigateur supervisé : l'avocat a répondu « Autoriser » à la question sur CE site ; l'extension précise est inscrite à l'accord."""
    row = _ligne(desk.db, ident)
    if not row or row['nature'] != NATURE:
        return
    x = demander_extension(desk.db, ident, {'operation': 'navigateur', 'cible': site})
    if x and x.get('etat') == 'demandee':
        decider_extension(desk, (row['utilisateur'], row['role']), ident, x['id'], True)


# ======================================================================================== navigateur supervisé
def pour_navigateur(desk, acteur, accord_id='', mission_id='', site=''):
    """Accord à remettre à la séance du navigateur (``web5673`` → ``navigateur5673.start(autorisation=...)``). '' sans accord."""
    from . import poste56109 as P
    P.ensure_schema(desk)
    row = None
    if accord_id:
        row = _accord_de(desk, acteur, accord_id)
    elif mission_id:
        _mission(desk, acteur, mission_id)
        row = dernier_accord(desk.db, mission_id)
        if row is None:
            return ''
    else:
        return ''
    if site:                      # site choisi au lancement : il doit être dans l'accord, sinon l'extension précise est demandée
        try:
            controler(desk.db, row['id'], 'navigateur', site, desk=desk, acteur=acteur)
        except HorsPerimetre as ex:
            demander_extension(desk.db, row['id'], ex.extension)
            raise
    else:
        controler(desk.db, row['id'], 'modele_local', desk=desk, acteur=acteur)     # état, intégrité, pause, compte et droits
        etat_navigateur(desk, row['id'], acteur[0], acteur[1])                      # opération « navigateur » couverte
    return row['id']


def etat_navigateur(desk, ident, owner, role):
    """Relu à chaque pas du navigateur (``navigateur5673._accord``) : rend (domaines, accord_strict). Révoqué, altéré ou d'un autre compte :
    ``Stop`` ; suspendu ou expiré : ``Refus`` avec le motif (la séance passe « À reprendre »)."""
    row = _ligne(desk.db, ident)
    if not row or row['etat'] == 'revoquee' or (str(row['utilisateur']) != owner and role != 'administrateur'):
        raise Stop('accord_revoque')
    if row['nature'] != NATURE:
        return None
    if not integre(row):
        raise Stop('accord_altere')
    etat = _etat_reel(row)
    if etat == 'suspendue':
        raise Refus('accord_suspendu')
    if etat == 'expiree':
        raise Refus('accord_expire')
    operations = set(_json(row['operations'], []))
    accordees = [x for x in _json(row['extensions'], []) if isinstance(x, dict) and x.get('etat') == 'accordee' and x.get('operation') == 'navigateur']
    if 'navigateur' not in operations and not accordees:
        raise Stop('operation_hors_accord')
    domaines = list(_json(row['domaines'], [])) + [x['cible'] for x in accordees if x.get('cible')]
    return {'domaines': [str(x) for x in dict.fromkeys(domaines) if str(x).strip()], 'mission': row['mission']}


# ======================================================================================== carte de la mission
def pour_carte(desk, mission):
    """Bloc de la carte : proposition (« Prendre en charge ») ou accord en cours (état réel, actions, extensions demandées)."""
    from . import poste56109 as P
    try:
        P.migrer56118(desk.db)
    except sqlite3.Error:
        return None
    row = dernier_accord(desk.db, mission['id'])
    if row is not None and _etat_reel(row) in ('active', 'suspendue'):
        return {'accord': etat_accord(desk, row)}
    if str(mission.get('state') or '') in FINALES + ('prepared', 'verified', 'answered', 'decision'):   # « Choix requis » : dossier d'abord
        return {'accord': etat_accord(desk, row)} if row is not None else None
    contenu = contenu_proposition(desk, mission)
    out = {'proposition': {'mission': mission['id'], 'phrase': contenu['phrase'], 'detail': detail(contenu), 'empreinte': empreinte(contenu)}}
    if row is not None:
        out['accord'] = etat_accord(desk, row)
    return out


# ======================================================================================== routes m56118/accord/
PREFIXE = 'm56118/accord/'
LECTURES = ('etat',)
ECRITURES = ('prendre', 'pause', 'reprendre', 'arreter', 'extension')
MAX_POST = 8_000
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'accord_modifie': '409 Conflict', 'cle_reutilisee': '409 Conflict', 'autorisation_revoquee': '409 Conflict', 'version_perimee': '409 Conflict',
           'accord_expire': '409 Conflict', 'extension_introuvable': '409 Conflict', 'mission_terminee': '409 Conflict',
           'requete_trop_longue': '413 Payload Too Large'}


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if role not in ROLES:
        return False
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    return method == 'POST' and reste in ECRITURES


def _sortie(data, status='200 OK'):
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
            mission = _mission(desk, acteur, str(args.get('mission') or ''))
            return _sortie(pour_carte(desk, mission) or {})
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        d = check_post(env, auth)
        if not CLE.match(str(d.get('cle') or '')):
            raise Stop('cle_requise')
        if reste == 'prendre':      # seule l'empreinte de ce que la personne a vu est reçue : aucune valeur de l'accord ne vient du navigateur
            out = prendre_en_charge(desk, acteur, d.get('mission'), d.get('empreinte'), d.get('cle'))
            return _sortie({'accord': out, 'message': 'Mission prise en charge : l’accord est enregistré.'})
        if reste == 'extension':
            out = decider_extension(desk, acteur, d.get('id'), d.get('extension'), d.get('accorder') is True)
            return _sortie({'accord': out, 'message': 'Extension accordée.' if d.get('accorder') is True else 'Extension refusée.'})
        out = changer(desk, acteur, d.get('id'), reste, d.get('version'))
        return _sortie({'accord': out, 'message': {'pause': 'Accord en pause : aucun nouvel effet.', 'reprendre': 'Accord repris.',
                                                   'arreter': 'Accord arrêté : le prochain effet est refusé.'}[reste]})
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('mission_absente', 'mission_invalide', 'dossier_reserve', 'dossier_absent'):
            code = 'introuvable'
        return _sortie({'error': code, 'message': MESSAGES.get(code, 'Demande refusée (%s).' % code)}, STATUTS.get(code, '422 Unprocessable Entity'))
