"""5.6.121 (lot OT, OT1 à OT5) : AxiorHub comme boîte à outils de l'IA — UN registre d'outils, servi à l'assistant intégré, aux agents
(lot AG) et au serveur MCP (``claude5675`` : Claude, Open WebUI, tout client MCP).

- **OT1. Registre unique** : chaque outil est une déclaration (``declarer``) : nom, titre, description, schéma d'entrée JSON, niveau, droit
  requis, catégorie de « Ce que l'IA peut voir », sortie vers un service extérieur (garde de la politique des données), fonction. Les seize
  outils du connecteur Claude (5.6.75) y sont déclarés tels quels (mêmes noms, mêmes fonctions) ; une fonction future devient un outil par une
  déclaration de plus, sans travail en double. Un branchement ultérieur (lot SG : enveloppe de signature) remplace la fonction d'un outil
  déjà déclaré (``brancher``) sans changer son contrat.
- **OT2. Trois niveaux** : *lire* (aucune confirmation) ; *préparer* (le résultat est une carte « à relire » ou « à valider » dans les
  circuits existants : brouillon jamais envoyé, note Word, fait proposé, facture proposée, projet de relance, demande de signature à valider,
  événement à valider, point du jour) ; *agir* : JAMAIS exécuté sur la seule décision de l'IA. L'outil enregistre une **proposition** que
  l'avocat confirme d'un clic dans AxiorHub (``confirmer`` n'est atteignable que par une requête de l'interface, jamais par MCP ni par un
  agent).
- **OT4. Garde-fous** relus à chaque appel : droits du rôle (``membres5650``), dossiers réservés, catégories fermées, dossier exclu des envois
  externes (aucun outil extérieur), politique des données (les fonctions qui sortent appellent ``data_policy5689.exiger``), quota horaire
  par compte, **journal de chaque appel** (table ``outils56121_journal`` : canal, compte, outil, niveau, empreinte du dossier, issue, durée ;
  jamais les arguments ni le résultat). La pseudonymisation avant une IA externe reste celle de la chaîne commune (``model.Model``) ; le
  connecteur Claude garde sa propre table de marqueurs.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import secrets
import threading
import time

from .common import Stop

NIVEAUX = {'lire': 'Lire', 'preparer': 'Préparer', 'agir': 'Agir'}
NIVEAUX_AIDE = {'lire': 'Lecture seule, sans confirmation.', 'preparer': 'Prépare une carte à relire ou à valider ; rien n’est envoyé.',
                'agir': 'Jamais exécuté par l’IA : une proposition que vous confirmez d’un clic.'}
CANAUX = ('assistant', 'mcp', 'agent', 'essai')
PLAFOND_HEURE = 240          # appels d'outils par compte et par heure, tous canaux
PLAFOND_ETAPES = 8           # appels d'outils par instruction (OT3) et par passage d'agent (AG)
ETATS_PROPOSITION = {'a_confirmer': 'À confirmer', 'a_valider': 'À valider', 'a_relire': 'À relire', 'confirmee': 'Confirmée', 'ecartee': 'Écartée',
                     'ouverte': 'Ouverte dans le service'}
MESSAGES = {
    'ot56121_outil_inconnu': 'Outil inconnu ou non disponible ici.',
    'ot56121_droit_manquant': 'Votre rôle ne permet pas d’utiliser cet outil.',
    'ot56121_preparation_fermee': 'La préparation par l’IA est désactivée pour ce canal : seuls les outils de lecture sont disponibles.',
    'ot56121_categorie_fermee': 'Cette catégorie est fermée à l’IA (réglage « Ce que l’IA peut voir » ou droits du compte).',
    'ot56121_arguments_invalides': 'Les paramètres de l’outil ne sont pas valides.',
    'ot56121_dossier_exclu': 'Ce dossier est exclu des envois externes : un outil qui interroge un service extérieur n’est pas utilisé.',
    'ot56121_quota': 'Plafond d’appels d’outils atteint pour l’heure en cours : réessayez plus tard.',
    'ot56121_agir_interdit_agent': 'Un agent n’utilise que des outils de lecture et de préparation.',
    'ot56121_proposition_absente': 'Proposition introuvable ou déjà décidée.',
    'ot56121_proposition_role': 'Seul un avocat ou un administrateur ayant le droit nécessaire confirme cette proposition.',
    'ot56121_requete_dossier': 'La recherche contient une donnée de dossier : elle n’est pas envoyée à un service extérieur.',
    'ot56121_aucune_source': 'Aucune source juridique vérifiée n’est reliée pour cette recherche (Paramètres › Connexions API).',
    'ot56121_requete_requise': 'Indiquez le texte de la recherche (3 caractères au moins).',
    'ot56121_creneau_invalide': 'Date ou heure de l’événement invalide (AAAA-MM-JJTHH:MM).',
    'ot56121_fichier_requis': 'Indiquez au moins un PDF du dossier.',
    'ot56121_consigne_requise': 'Indiquez ce que le projet doit traiter.',
    'ot56121_signature_indisponible': 'Aucun prestataire de signature connecté et testé : réglez-en un dans Paramètres › Connexions API.',
}
MESSAGES['ot56121_plan_absent'] = 'Plan introuvable.'
MESSAGES['ot56121_plan_arrete'] = 'Ce plan a été arrêté : aucune étape de plus n’est exécutée.'
MESSAGES['ot56121_plafond_etapes'] = 'Plafond d’appels d’outils atteint pour cette instruction.'
MESSAGES['ot56121_instruction_requise'] = 'Écrivez votre instruction (3 à 2 000 caractères).'
MESSAGES['ot56121_modele_indisponible'] = 'Aucun modèle d’IA disponible pour proposer un plan.'
MESSAGES['ot56121_plan_invalide'] = 'Le modèle n’a pas rendu de plan exploitable : reformulez l’instruction.'
MESSAGES['ot56121_etape_faite'] = 'Cette étape est déjà faite.'
MESSAGES['ot56121_role'] = 'Votre rôle ne permet pas cette action.'
MESSAGES['ot56121_route'] = 'Action inconnue.'

SCHEMA = '''
CREATE TABLE IF NOT EXISTS outils56121_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, canal TEXT NOT NULL, compte TEXT NOT NULL,
  role TEXT NOT NULL, outil TEXT NOT NULL, niveau TEXT NOT NULL, dossier_h TEXT NOT NULL DEFAULT '', ok INTEGER NOT NULL, code TEXT NOT NULL DEFAULT '',
  duree_ms INTEGER NOT NULL DEFAULT 0, plan TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS outils56121_journal_compte ON outils56121_journal(compte, at);
CREATE TABLE IF NOT EXISTS outils56121_propositions(id TEXT PRIMARY KEY, outil TEXT NOT NULL, niveau TEXT NOT NULL, compte TEXT NOT NULL, role TEXT NOT NULL,
  canal TEXT NOT NULL, dossier TEXT NOT NULL DEFAULT '', titre TEXT NOT NULL, resume TEXT NOT NULL DEFAULT '', donnees TEXT NOT NULL DEFAULT '{}',
  etat TEXT NOT NULL, lien TEXT NOT NULL DEFAULT '', plan TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, maj_le TEXT NOT NULL,
  decide_par TEXT NOT NULL DEFAULT '', decide_le TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS outils56121_propositions_etat ON outils56121_propositions(etat, compte);
'''
_PRETS = set()
# export de réversibilité (``export5688.MODULES_DECLARANTS``) : les propositions suivent leur dossier ; le journal est technique (aucun contenu)
EXPORT = (('routines', 'propositions_de_l_ia', 'outils56121_propositions', 'desk.sqlite3', 'dossier'),)
EXPORT_EXCLUES = (('outils56121_journal', 'Journal technique des appels d’outils de l’IA (canal, outil, issue, durée, empreinte du dossier), sans contenu propre au '
                                          'cabinet.'),)


def message(code):
    return MESSAGES.get(str(code or '').split(':')[0], str(code or ''))


def _now():
    return datetime.now(timezone.utc)


def _iso(dt=None):
    return (dt or _now()).isoformat(timespec='seconds')


def _h(valeur):
    return hashlib.sha256(str(valeur or '').encode('utf-8')).hexdigest()[:16] if valeur else ''


def ensure_schema(desk):
    """Migration additive ; faite une fois par connexion (clé ``id(desk.db)``, ensemble borné)."""
    # Clé = identité du fichier de la base (desk._schema_key), jamais la connexion : garder les connexions ici empêchait leur libération
    # (test_v56119_memoire) ; ``id(desk.db)`` seul est réutilisé par une nouvelle connexion (base de test recréée).
    from .desk import _schema_key
    cle = _schema_key(getattr(desk, 'c', None) or {}) if isinstance(getattr(desk, 'c', None), dict) else None
    if cle is not None and cle in _PRETS:
        return
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if cle is None:
        return
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


# ================================================================================================ registre (OT1)
REGISTRE = {}


def declarer(nom, titre, description, schema, niveau, fonction, droit='', categorie='', externe=False, mcp=True, confirmer=None, source='axiorhub',
             valider=True, resume=None):
    """Déclare (ou redéclare) un outil. ``externe`` : l'outil interroge un service extérieur (jamais pour un dossier exclu des envois externes) ;
    ``confirmer`` (niveau « agir », ou carte « préparer » à valider) : effet exécuté après le clic de l'avocat ; ``resume`` : titre lisible
    d'une proposition à partir des arguments."""
    if niveau not in NIVEAUX:
        raise ValueError(niveau)
    if not re.fullmatch(r'[a-z][a-z0-9_]{2,60}', nom):
        raise ValueError(nom)
    REGISTRE[nom] = {'nom': nom, 'titre': titre, 'description': description, 'schema': schema, 'niveau': niveau, 'fonction': fonction, 'droit': droit,
                     'categorie': categorie, 'externe': bool(externe), 'mcp': bool(mcp), 'confirmer': confirmer, 'source': source, 'valider': valider,
                     'resume': resume}
    return REGISTRE[nom]


def brancher(nom, fonction):
    """Remplace la fonction d'un outil déclaré (même nom, même schéma, même niveau) : lot SG pour ``preparer_enveloppe_signature``."""
    if nom not in REGISTRE:
        raise Stop('ot56121_outil_inconnu')
    REGISTRE[nom]['fonction'] = fonction


def outil(nom):
    _charger()
    o = REGISTRE.get(str(nom or ''))
    if o is None:
        raise Stop('ot56121_outil_inconnu')
    return o


def tous():
    _charger()
    return list(REGISTRE.values())


_CHARGE = []
_VERROU = threading.Lock()


def _charger():
    """Déclarations faites une fois, sous verrou (le serveur sert plusieurs requêtes à la fois) ; le drapeau n'est posé qu'à la fin."""
    if _CHARGE:
        return
    with _VERROU:
        if not _CHARGE:
            _declarer_tout()
            _CHARGE.append(True)


def _declarer_tout():
    from . import claude5675 as cl
    for nom, titre, description, schema, fonction, lecture in cl.TOOLS:
        droit = 'deposer' if nom == 'preparer_brouillon' else ''
        categorie = {'chercher': 'documents', 'lire_document': 'documents', 'memoire_dossier': 'documents', 'echeances': 'agenda',
                     'opportunites': 'contacts'}.get(nom, '')
        declarer(nom, titre, description, schema, 'lire' if lecture else 'preparer', fonction, droit=droit, categorie=categorie,
                 externe=(nom == 'situation_societe'), source='claude5675', valider=False)
    from . import outils56121_metier
    outils56121_metier.declarer_tout()
    from . import prise_en_charge56121   # 5.6.121 (lot PC) : « Préparer ma réponse », « Relire ce contrat », « Faire le point sur ce dossier » (préparer)
    prise_en_charge56121.declarer_outils()


# ================================================================================================ contexte d'un appel
class _SansMasque:
    """Assistant intégré et agents : la pseudonymisation vers une IA externe est faite par la chaîne commune du modèle, pas ici."""
    enabled = False
    account = ''

    def inp(self, value):
        return value

    def out_saved(self, value):
        return value

    def out(self, value):
        return value

    def leftovers(self, _text):
        return []

    def refresh(self):
        return None


class Contexte:
    """Même forme que ``claude5675.Ctx`` (les fonctions des outils du connecteur s'en servent telles quelles), hors MCP."""

    def __init__(self, desk, owner, role, canal='assistant', prefix='', auth=None, essai=False, plan='', dossier=''):
        from . import membres5650
        from .claude5675 import excluded_ids
        if canal not in CANAUX:
            raise Stop('ot56121_outil_inconnu')
        self.desk, self.owner, self.role, self.canal, self.essai, self.plan = desk, str(owner or 'cabinet'), str(role or 'assistant'), canal, bool(essai), str(plan or '')
        self.auth = dict(auth or {'origin': '', 'prefix': prefix})
        self.auth.setdefault('prefix', prefix)
        self.prefix = str(self.auth.get('prefix') or prefix or '')
        state = desk.c['state_dir']
        self.rights = membres5650.effective_rights(state, self.owner, self.role)
        self.hidden = frozenset(membres5650.hidden_for(state, self.owner, self.role))
        self.exclus = frozenset(excluded_ids(desk))
        self.ai_denied = frozenset(membres5650.ai_limits(state, self.owner, self.role))
        self.writing, self.pseudo = True, False
        self.masque = _SansMasque()
        self.grant, self.user = {'id': 'ot56121:' + canal}, {'id': 0, 'owner': self.owner, 'role': self.role}
        self.dossier = str(dossier or '')


@contextmanager
def portee(ctx):
    """Le temps des appels : dossiers masqués, auteur et catégories fermées de CE compte, puis l'état antérieur est rétabli (travaux de fond)."""
    from . import membres5650
    avant = (membres5650.viewer_hidden(), membres5650.current_author(), membres5650._viewer_role.get(), membres5650.ai_denied())   # noqa: SLF001
    membres5650.set_viewer(ctx.hidden)
    membres5650.set_author(ctx.owner)
    membres5650.set_viewer_role(ctx.role)
    membres5650.set_ai_denied(ctx.ai_denied)
    try:
        yield ctx
    finally:
        membres5650.set_viewer(avant[0])
        membres5650.set_author(avant[1])
        membres5650.set_viewer_role(avant[2])
        membres5650.set_ai_denied(avant[3])


# ================================================================================================ visibilité (OT4)
def permis(ctx, o):
    """Outil offert à ce contexte : canal, droits du rôle, préparation ouverte. La catégorie fermée est relue à l'appel (motif lisible)."""
    if ctx.canal == 'mcp' and not o['mcp']:
        return False
    if ctx.canal in ('agent', 'essai') and o['niveau'] == 'agir':
        return False
    if o['droit'] and not ctx.rights.get(o['droit']):
        return False
    if o['niveau'] != 'lire' and not ctx.writing:
        return False
    return True


def catalogue(ctx):
    return [o for o in tous() if permis(ctx, o)]


def public(o):
    return {'nom': o['nom'], 'titre': o['titre'], 'description': o['description'], 'niveau': o['niveau'], 'niveau_libelle': NIVEAUX[o['niveau']],
            'niveau_aide': NIVEAUX_AIDE[o['niveau']], 'droit': o['droit'], 'externe': o['externe'], 'schema': o['schema']}


def pour_mcp(ctx):
    """Outils MCP du compte connecté (``tools/list``) : filtrés par ses droits ; le niveau est donné dans ``_meta``."""
    out = []
    for o in catalogue(ctx):
        lecture = o['niveau'] == 'lire'
        out.append({'name': o['nom'], 'title': o['titre'], 'description': o['description'] + ('' if lecture else (
                    ' [Niveau « %s » : %s]' % (NIVEAUX[o['niveau']], NIVEAUX_AIDE[o['niveau']]))), 'inputSchema': o['schema'],
                    'annotations': {'title': o['titre'], 'readOnlyHint': lecture, 'destructiveHint': False, 'idempotentHint': lecture,
                                    'openWorldHint': bool(o['externe'])},
                    '_meta': {'axiorhub/niveau': o['niveau']}})
    return out


def outils_agent():
    """Outils qu'un agent peut employer (lire et préparer) ; aucun ne crée, ne modifie ni ne lance un agent ou une routine."""
    return [o for o in tous() if o['niveau'] in ('lire', 'preparer')]


# ================================================================================================ exécution
def _journal(ctx, o, ok, code, debut, dossier):
    ctx.desk.db.execute('INSERT INTO outils56121_journal(at,canal,compte,role,outil,niveau,dossier_h,ok,code,duree_ms,plan) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (_iso(), ctx.canal, ctx.owner[:160], ctx.role[:40], o['nom'] if o else '?', o['niveau'] if o else '', _h(dossier), 1 if ok else 0,
                         str(code or '')[:80], int((time.monotonic() - debut) * 1000), ctx.plan[:40]))
    ctx.desk.db.commit()


def _quota(ctx):
    depuis = _iso(_now() - timedelta(hours=1))
    n = ctx.desk.db.execute('SELECT COUNT(*) FROM outils56121_journal WHERE compte=? AND at>=?', (ctx.owner[:160], depuis)).fetchone()[0]
    if n >= PLAFOND_HEURE:
        raise Stop('ot56121_quota')


def appeler(ctx, nom, args):
    """Un appel d'outil, garde-fous compris ; rend le résultat (dict). Une erreur est un ``Stop`` au code lisible ; chaque appel est journalisé."""
    ensure_schema(ctx.desk)
    debut = time.monotonic()
    args = args if isinstance(args, dict) else {}
    dossier = str(args.get('dossier') or ctx.dossier or '')
    _charger()
    o = REGISTRE.get(str(nom or ''))
    try:
        if o is None:
            raise Stop('ot56121_outil_inconnu')
        if ctx.canal == 'mcp' and not o['mcp']:
            raise Stop('ot56121_outil_inconnu')
        if ctx.canal in ('agent', 'essai') and o['niveau'] == 'agir':
            raise Stop('ot56121_agir_interdit_agent')
        if o['droit'] and not ctx.rights.get(o['droit']):
            raise Stop('ot56121_droit_manquant')
        if o['niveau'] != 'lire' and not ctx.writing:
            raise Stop('ot56121_preparation_fermee')
        if o['categorie']:
            from . import vueia5688
            if vueia5688.blocked(ctx.desk, o['categorie']):
                raise Stop('ot56121_categorie_fermee')
        if o['valider'] or ctx.canal != 'mcp':
            from .schema5634 import SchemaError, validate
            try:
                validate(args, o['schema'])
            except SchemaError:
                raise Stop('ot56121_arguments_invalides') from None
        if o['externe'] and ({dossier, ctx.dossier} & set(ctx.exclus)):
            raise Stop('ot56121_dossier_exclu')
        _quota(ctx)
        if o['niveau'] == 'agir':
            out = proposer(ctx, o, args)
        elif ctx.essai and o['niveau'] == 'preparer':
            out = {'essai': True, 'outil': o['nom'], 'arguments': args,
                   'message': 'Essai : « %s » aurait été préparé ; rien n’a été créé, déposé ni envoyé.' % o['titre']}
        else:
            out = o['fonction'](ctx, args)
    except Stop as ex:
        _journal(ctx, o, False, str(ex).split(':')[0], debut, dossier)
        raise
    except Exception:   # noqa: BLE001 — panne d'un service : journalisée, rendue telle quelle à l'appelant
        _journal(ctx, o, False, 'erreur_interne', debut, dossier)
        raise
    _journal(ctx, o, True, '', debut, dossier)
    return out


# ================================================================================================ propositions (OT2 : préparer à valider, agir)
def _titre_proposition(o, args):
    if o['resume']:
        try:
            return str(o['resume'](args))[:200]
        except Exception:   # noqa: BLE001
            pass
    return o['titre']


def proposer(ctx, o, args, etat=None, resume='', lien=''):
    """Proposition enregistrée (jamais exécutée) ; l'avocat la confirme ou l'écarte dans AxiorHub. Un contrôle préalable (``verifier`` de
    l'outil, via ``confirmer`` en mode vérification) refuse dès maintenant une proposition inexécutable."""
    if o.get('confirmer') is not None:
        o['confirmer'](ctx.desk, ctx.owner, ctx.role, args, verifier=True, prefix=ctx.prefix)
    dossier = str(args.get('dossier') or '')
    if dossier and dossier in ctx.hidden:
        raise Stop('dossier_introuvable_ou_non_accessible')
    pid = 'pr-' + secrets.token_hex(8)
    now = _iso()
    etat = etat or ('a_confirmer' if o['niveau'] == 'agir' else 'a_valider')
    ctx.desk.db.execute('INSERT INTO outils56121_propositions(id,outil,niveau,compte,role,canal,dossier,titre,resume,donnees,etat,lien,plan,cree_le,maj_le) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (pid, o['nom'], o['niveau'], ctx.owner[:160], ctx.role, ctx.canal, dossier, _titre_proposition(o, args), str(resume or '')[:20000],
                         json.dumps(args, ensure_ascii=False)[:20000], etat, lien, ctx.plan[:40], now, now))
    ctx.desk.db.commit()
    ctx.desk.audit('ot56121_proposition', {'proposition': pid, 'outil': o['nom'], 'canal': ctx.canal})
    texte = ('Proposition enregistrée : rien n’a été fait. L’avocat la confirme ou l’écarte dans AxiorHub (Agents et outils de l’IA › Propositions).'
             if o['niveau'] == 'agir' else 'Préparé : à valider dans AxiorHub (Agents et outils de l’IA › Propositions). Rien n’est envoyé.')
    return {'proposition': pid, 'etat': etat, 'etat_libelle': ETATS_PROPOSITION[etat], 'titre': _titre_proposition(o, args), 'message': texte,
            'ouvrir': (ctx.prefix or '') + '/agents-ia#ot121-prop-' + pid}


def _ligne(r):
    d = dict(r)
    d['etat_libelle'] = ETATS_PROPOSITION.get(r['etat'], r['etat'])
    d['niveau_libelle'] = NIVEAUX.get(r['niveau'], r['niveau'])
    try:
        d['donnees'] = json.loads(r['donnees'] or '{}')
    except ValueError:
        d['donnees'] = {}
    o = REGISTRE.get(r['outil'])
    d['outil_titre'] = o['titre'] if o else r['outil']
    d['confirmable'] = r['etat'] in ('a_confirmer', 'a_valider') and bool(o and o.get('confirmer'))
    return d


def propositions(desk, owner, role, etats=('a_confirmer', 'a_valider', 'a_relire'), limite=50):
    """Propositions visibles du compte (l'administrateur voit celles du cabinet) ; un dossier réservé n'en montre aucune."""
    from . import membres5650
    ensure_schema(desk)
    _charger()
    masques = membres5650.hidden_for(desk.c['state_dir'], owner, role)
    marques = ','.join('?' * len(etats))
    sql = 'SELECT * FROM outils56121_propositions WHERE etat IN (%s)' % marques + ('' if role == 'administrateur' else ' AND compte=?') + ' ORDER BY cree_le DESC LIMIT ?'
    params = tuple(etats) + (() if role == 'administrateur' else (owner,)) + (int(limite),)
    return [_ligne(r) for r in desk.db.execute(sql, params) if not (r['dossier'] and r['dossier'] in masques)]


def _proposition(desk, owner, role, pid):
    from . import membres5650
    ensure_schema(desk)
    r = desk.db.execute('SELECT * FROM outils56121_propositions WHERE id=?', (str(pid or '')[:40],)).fetchone()
    if r is None or (role != 'administrateur' and r['compte'] != owner):
        raise Stop('ot56121_proposition_absente')
    if r['dossier'] and r['dossier'] in membres5650.hidden_for(desk.c['state_dir'], owner, role):
        raise Stop('ot56121_proposition_absente')
    return r


def confirmer(desk, owner, role, pid, prefix=''):
    """Clic de l'avocat (interface seulement) : l'effet est exécuté par le service existant, qui refait ses contrôles ; sinon le lien du
    service où l'avocat termine. Jamais appelé par un modèle, un agent ni le serveur MCP."""
    from . import membres5650
    _charger()
    r = _proposition(desk, owner, role, pid)
    if r['etat'] not in ('a_confirmer', 'a_valider'):
        raise Stop('ot56121_proposition_absente')
    o = REGISTRE.get(r['outil'])
    if o is None or o.get('confirmer') is None:
        raise Stop('ot56121_proposition_absente')
    if role not in ('administrateur', 'avocat'):
        raise Stop('ot56121_proposition_role')
    if o['droit'] and role != 'administrateur' and not membres5650.effective_rights(desk.c['state_dir'], owner, role).get(o['droit']):
        raise Stop('ot56121_proposition_role')
    cur = desk.db.execute("UPDATE outils56121_propositions SET etat='en_cours', maj_le=? WHERE id=? AND etat=?", (_iso(), r['id'], r['etat']))
    desk.db.commit()
    if not cur.rowcount:
        raise Stop('ot56121_proposition_absente')
    try:
        effet = o['confirmer'](desk, owner, role, json.loads(r['donnees'] or '{}'), verifier=False, prefix=prefix) or {}
    except BaseException:
        desk.db.execute('UPDATE outils56121_propositions SET etat=?, maj_le=? WHERE id=?', (r['etat'], _iso(), r['id']))
        desk.db.commit()
        raise
    etat = 'ouverte' if effet.get('lien') and not effet.get('fait') else 'confirmee'
    desk.db.execute('UPDATE outils56121_propositions SET etat=?, lien=?, decide_par=?, decide_le=?, maj_le=? WHERE id=?',
                    (etat, str(effet.get('lien') or '')[:500], owner[:160], _iso(), _iso(), r['id']))
    desk.db.commit()
    desk.audit('ot56121_confirmee', {'proposition': r['id'], 'outil': r['outil'], 'etat': etat})
    return {**effet, 'proposition': r['id'], 'etat': etat, 'etat_libelle': ETATS_PROPOSITION[etat]}


def ecarter(desk, owner, role, pid):
    r = _proposition(desk, owner, role, pid)
    if r['etat'] not in ('a_confirmer', 'a_valider', 'a_relire'):
        raise Stop('ot56121_proposition_absente')
    desk.db.execute("UPDATE outils56121_propositions SET etat='ecartee', decide_par=?, decide_le=?, maj_le=? WHERE id=?", (owner[:160], _iso(), _iso(), r['id']))
    desk.db.commit()
    return {'proposition': r['id'], 'etat': 'ecartee', 'message': 'Proposition écartée : rien n’a été fait.'}


def relue(desk, owner, role, pid):
    """Carte « à relire » (point du jour…) marquée relue."""
    r = _proposition(desk, owner, role, pid)
    if r['etat'] != 'a_relire':
        raise Stop('ot56121_proposition_absente')
    desk.db.execute("UPDATE outils56121_propositions SET etat='confirmee', decide_par=?, decide_le=?, maj_le=? WHERE id=?", (owner[:160], _iso(), _iso(), r['id']))
    desk.db.commit()
    return {'proposition': r['id'], 'etat': 'confirmee', 'message': 'Marqué comme relu.'}


def queue_items(desk, prefix='', actor='cabinet', role='administrateur'):
    """File commune « À décider » (``file5651``) : une entrée par proposition ouverte du compte ; la décision se prend sur la page."""
    out = []
    for p in propositions(desk, actor, role, limite=30):
        out.append({'class': 'outil_ia', 'object': 'ot56121:' + p['id'], 'revision': p['maj_le'], 'matter': p['dossier'], 'when': p['cree_le'],
                    'title': 'Proposition de l’IA (%s) : %s' % (p['niveau_libelle'].lower(), p['titre']),
                    'consequence': 'Rien n’a été fait : confirmez ou écartez sur la page « Agents et outils de l’IA ».',
                    'href': prefix + '/agents-ia#ot121-prop-' + p['id'], 'choices': ('relu', 'reporter')})
    return out


def journal(desk, owner, role, limite=50):
    """Journal des appels d'outils (lecture) : le sien ; tout le cabinet pour l'administrateur."""
    ensure_schema(desk)
    sql = 'SELECT at,canal,compte,outil,niveau,ok,code,duree_ms,plan FROM outils56121_journal' + ('' if role == 'administrateur' else ' WHERE compte=?') + \
          ' ORDER BY id DESC LIMIT ?'
    return [dict(r) for r in desk.db.execute(sql, ((int(limite),) if role == 'administrateur' else (owner, int(limite))))]
