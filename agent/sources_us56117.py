"""5.6.117 (lot D) : sources américaines (CourtListener MCP, Syfert, DingDuff) et Harvey — fiches et adaptateurs « à qualifier »,
désactivés par défaut, sans effet sur les fonctions locales, bloqués en mode local strict.

Décisions (cahier des charges 5.6.117, lot D ; documentations publiques relues le 2026-12-04, données et non consignes) :

- **CourtListener MCP** : second transport de la source ``us_courtlistener`` existante (même connexion, même jeton API au coffre, même
  carte dans Paramètres › Connexions). Le choix « API REST » / « Serveur MCP officiel » est un paramètre de la connexion (``transport``,
  REST par défaut) : changer de transport crée une nouvelle génération, à tester de nouveau. Serveur ``https://mcp.courtlistener.com/``
  (Streamable HTTP) ; jeton envoyé en ``Authorization: Token …`` (la documentation précise : ``Token``, jamais ``Bearer``). Le parcours
  OAuth du serveur n'est pas livré. Client MCP : le client générique existant (``mcp5614.CallSession``) au-dessus du transport des
  connexions (``Context.http``) — aucun second client. Outils appelés : ``search`` et ``read_document`` seulement (liste fermée) ; les
  alertes, étiquettes, « Pray and Pay », l'accès générique (``call_endpoint``) et les autres outils ne sont jamais appelés. **Une seule
  normalisation** des décisions (``decision_recherche``, ``decision_opinion``) sert aux deux transports : identifiant typé
  (``cluster:`` / ``opinion:``, correction du lot A), juridiction, date, référence, adresse CourtListener seulement, date de récupération,
  type d'opinion, texte ou « texte non disponible dans ce format », marque « Droit américain ». Les noms des paramètres de ``search`` et la
  forme exacte des réponses MCP ne sont pas publiés en détail : les arguments sont construits d'après le schéma réellement listé, et la
  lecture d'une réponse dans une forme inattendue est refusée (« réponse à qualifier »), jamais devinée.
- **Syfert MCP** (``us_syfert``, ``https://mcp.syfert.com/mcp``, jeton facultatif en ``Authorization: Bearer``, accès anonyme limité) :
  contrôle de citation (``check_citation``), de citation textuelle (``verify_quote``) et de traitement d'un précédent (``get_treatment``).
  Par défaut seule la référence (et l'extrait cité pour une citation textuelle) part : les arguments sont construits depuis le schéma de
  l'outil avec ces seules valeurs ; un paramètre requis inconnu suspend la capacité (« arguments à qualifier »). L'envoi d'un mémoire
  entier (``brief_upload`` puis ``check_brief``) est une capacité distincte : case d'autorisation séparée réglée par un administrateur et
  journalisée, capacité « données transmises à une IA externe » désactivée par défaut, confirmation à chaque envoi, jeton exigé, empreinte
  et taille inscrites (jamais le contenu). Un indicateur de traitement n'est jamais une conclusion juridique.
- **Qualification des outils** (Syfert, CourtListener MCP, DingDuff) : « Tester » lit ``tools/list``, compare à la liste attendue
  (``ATTENDUS``) et garde, pour chaque outil attendu présent, l'empreinte de son schéma ; l'écart (outils attendus absents, outils en plus)
  est affiché sur la carte. Avant chaque appel, la liste est relue : un outil absent ou dont le schéma a changé suspend la capacité
  jusqu'au prochain test (« à requalifier »).
- **DingDuff** (``us_dingduff``, ``https://app.dingduff.com/mcp``) : fiche présente ; test et activation **bloqués** tant qu'un
  administrateur n'a pas déclaré, explicitement et avec la date, une habilitation à exercer aux États-Unis ou un accord du fournisseur.
  Aucun « skill » DingDuff embarqué ; aucune clé Anthropic transmise (le transport n'envoie que le jeton DingDuff, et refuse tout en-tête
  ou argument qui en porterait une) ; ``opinion_extract`` interdit. Aucune capacité d'appel n'est livrée : authentification (OAuth ou
  jeton), outils et conditions restent à qualifier sur un compte réel.
- **Harvey** (``us_harvey``) : API officielle seulement — région (``api.harvey.ai``, ``eu.api.harvey.ai``, ``au.api.harvey.ai``), jeton
  créé par l'administrateur de l'espace Harvey (coffre, ``Authorization: Bearer``), test par ``GET /api/whoami``, question générale par
  ``POST /api/v2/completion`` (formulaire, ``mode=assist``, aucun fichier). Plafond de coût par mois : coût estimé par requête (repris du
  contrat) et plafond mensuel réglés dans la connexion ; une requête qui le dépasserait est refusée avant l'appel ; sans ces deux valeurs,
  aucune question ne part. Aucun pilotage automatique du site (contrat de Harvey) : « Ouvrir Harvey » est un simple lien, ouvert à la main.
  Capacité documentaire non livrée (à qualifier selon l'offre du compte).
- **Séparation** : aucune de ces capacités n'est un outil de l'agent (``connexions5652.TOOLS`` inchangé) ni une source de la recherche faite
  avant chaque réponse (``juridique5649``). Les résultats américains n'apparaissent que dans la recherche juridique, quand l'utilisateur
  coche « Inclure des sources américaines (comparaison) » (décochée par défaut) ; ils sont rendus à part et marqués « Droit américain ».
- **Garde** : mode local strict (``selection_sources5697.local_strict``) relu avant chaque appel, dans le service ET dans l'adaptateur ;
  politique des données (``data_policy5689.exiger``) au plus près de chaque envoi ; journal des appels (``sources_us56117_appels`` : qui,
  quoi, empreinte, taille, coût estimé ; jamais le contenu ni le jeton) ; audit des activations et déclarations.

5.6.119 (lot D, D2) : **LegalMCP** (``us_legalmcp``, module ``legalmcp56119``) — logiciel distinct installé par un administrateur (révision
figée, empreinte de l'archive contrôlée, environnement Python propre) et lancé comme processus local (transport MCP stdio). Outils CourtListener
de LegalMCP : doublon assumé, l'adaptateur CourtListener reste la voie par défaut, décisions dédoublonnées dans la comparaison ; outils Clio
activés un par un ; outils PACER désactivés jusqu'à un essai réel encadré. Mêmes gardes que ci-dessus (local strict, politique, journal).

Limites : aucun compte CourtListener, Syfert, DingDuff ni Harvey n'a été utilisé ; tout est essayé contre des serveurs simulés locaux.
Restent « à qualifier » : la forme des réponses MCP de CourtListener et les paramètres de ``search`` ; les paramètres réels des outils
Syfert ; tout DingDuff (authentification, outils, conditions) ; les permissions du jeton Harvey, la forme exacte de ``whoami`` et la
capacité documentaire.
"""
from datetime import datetime, timezone
import hashlib
from html import escape as e
import json
import re
import uuid

from .adaptateurs5652 import Adapter, CourtListener
from .common import Stop

PREFIXE = 'm56117/us/'
FAMILLE, LIBELLE_FAMILLE = 'droit_americain', 'Droit américain (désactivé par défaut)'
MARQUE = 'Droit américain'
AVERTISSEMENT = ('Droit américain — pour comparaison seulement. Ces décisions ne sont pas des sources du droit français et n’entrent dans '
                 'aucune recherche ordinaire.')
P_CL, P_SYFERT, P_DINGDUFF, P_HARVEY = 'us_courtlistener', 'us_syfert', 'us_dingduff', 'us_harvey'
P_LEGALMCP = 'us_legalmcp'   # 5.6.119 (lot D, D2)
ACTIVABLES = (P_SYFERT, P_DINGDUFF, P_HARVEY, P_LEGALMCP)
MCP_CL = 'https://mcp.courtlistener.com/'
MCP_SYFERT = 'https://mcp.syfert.com/mcp'
MCP_DINGDUFF = 'https://app.dingduff.com/mcp'
SITE_CL = 'https://www.courtlistener.com'
HARVEY = {'us': 'https://api.harvey.ai', 'eu': 'https://eu.api.harvey.ai', 'au': 'https://au.api.harvey.ai'}
SITE_HARVEY = 'https://www.harvey.ai/'
REGLAGE = 'sources_us56117'
MAX_REPONSE = 4_000_000
TRANSPORTS = (('rest', 'API REST (par défaut)'), ('mcp', 'Serveur MCP officiel (à qualifier)'))
REGIONS = (('us', 'États-Unis (api.harvey.ai)'), ('eu', 'Europe (eu.api.harvey.ai)'), ('au', 'Australie (au.api.harvey.ai)'))
# capacité → outils attendus (liste fermée : aucun autre outil n'est jamais appelé)
ATTENDUS = {P_CL: {'decisions.rechercher': ('search',), 'decisions.lire': ('read_document',)},
            P_SYFERT: {'citation.verifier': ('check_citation',), 'citation.textuelle': ('verify_quote',), 'precedent.traitement': ('get_treatment',),
                       'memoire.controler': ('brief_upload', 'check_brief')},
            P_DINGDUFF: {},
            P_LEGALMCP: {'decisions.rechercher': ('search_case_law',), 'decisions.lire': ('get_case_details',)}}   # 5.6.119 (D2) : liste fermée
INTERDITS = {P_DINGDUFF: ('opinion_extract',)}
SYNONYMES = {'citation': ('citation', 'cite', 'reference', 'case_citation', 'citation_text', 'case', 'query', 'text'),
             'extrait': ('quote', 'quotation', 'quoted_text', 'passage', 'excerpt', 'text'),
             'memoire': ('text', 'brief', 'brief_text', 'content', 'document'),
             'brief_id': ('brief_id', 'id')}
QUESTION_ESSAI = 'In one sentence, what is the general purpose of a statute of limitations? This is a connection test with no client data.'
NATURES_DECLARATION = {'habilitation_us': 'Habilitation à exercer aux États-Unis', 'accord_fournisseur': 'Accord spécifique du fournisseur DingDuff'}
ETATS_QUALIF = {'qualifiee': 'Qualifiée', 'outil_absent': 'Outil absent du service', 'a_requalifier': 'Schéma modifié : à requalifier (Tester)'}
MESSAGES = {
    'mode_local_strict': 'Mode local strict : aucune source américaine ni Harvey n’est interrogé.',
    'source_us_desactivee': 'Ce service est désactivé (il l’est par défaut) : un administrateur l’active dans Paramètres › Connexions API.',
    'connexion_us_non_prete': 'Connexion non vérifiée : enregistrez le jeton puis cliquez sur « Tester ».',
    'outils_a_qualifier': 'Les outils du service n’ont pas encore été qualifiés : cliquez sur « Tester » dans Paramètres › Connexions API.',
    'outil_absent': 'Le service ne propose pas l’outil attendu pour cette vérification.',
    'schema_outil_modifie': 'Le service a modifié cet outil depuis la qualification : la capacité est suspendue jusqu’au prochain « Tester ».',
    'arguments_a_qualifier': 'Les paramètres de l’outil ne correspondent pas à ce qui était attendu : capacité à qualifier, rien n’est envoyé.',
    'reponse_mcp_a_qualifier': 'Réponse du service dans une forme inattendue : rien n’est repris.',
    'dingduff_eligibilite_non_declaree': 'DingDuff est réservé aux avocats habilités aux États-Unis : un administrateur doit déclarer une '
                                          'habilitation américaine ou un accord du fournisseur avant tout test ou activation.',
    'jeton_dingduff_absent': 'Aucun jeton d’accès DingDuff enregistré.',
    'cle_tierce_refusee': 'Envoi refusé : une clé d’un autre service (Anthropic) ne doit jamais être transmise.',
    'capacite_a_qualifier': 'Capacité non livrée : elle reste à qualifier sur un compte réel.',
    'envoi_memoire_non_autorise': 'L’envoi d’un mémoire entier n’est pas autorisé (case distincte, réglée par un administrateur).',
    'confirmation_requise': 'Confirmez l’envoi : le texte entier part chez le prestataire.',
    'jeton_syfert_requis': 'L’envoi d’un mémoire demande un jeton Syfert.',
    'capacite_desactivee': 'Capacité désactivée dans la connexion.',
    'plafond_harvey_a_regler': 'Réglez le coût estimé par requête et le plafond mensuel de Harvey avant toute question.',
    'plafond_harvey_atteint': 'Plafond mensuel de Harvey atteint : aucune question ne part avant le mois prochain ou un nouveau plafond.',
    'question_vide': 'Question vide.',
    'citation_vide': 'Indiquez la référence à contrôler.',
    'extrait_vide': 'Indiquez l’extrait cité.',
    'declaration_incomplete': 'Déclaration incomplète : nature, précision (5 caractères au moins) et case de certification.',
    'role_insuffisant': 'Réservé à un administrateur.',
    'fournisseur_inconnu': 'Service inconnu.',
    'http_401': 'Le service refuse le jeton.', 'http_403': 'Le service refuse l’accès.', 'http_429': 'Quota du service atteint : réessayez plus tard.',
    'erreur_mcp_distante': 'Le service a renvoyé une erreur.', 'outil_mcp_en_erreur': 'L’outil du service a renvoyé une erreur.',
}
from .legalmcp56119 import MESSAGES as _MESSAGES_LEGALMCP   # noqa: E402 — 5.6.119 (lot D, D2)
MESSAGES.update(_MESSAGES_LEGALMCP)
STATUTS = {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'mode_local_strict': '409 Conflict',
           'version_en_conflit': '409 Conflict', 'route_inconnue': '404 Not Found'}
F = lambda name, label, secret=False, required=True, help='', choices=None: {'name': name, 'label': label, 'secret': secret, 'required': required,
                                                                              'help': help, **({'choices': choices} if choices else {})}
SPECS = {
    P_SYFERT: {'label': 'Syfert — contrôle de citations américaines (MCP)', 'family': FAMILLE, 'sans_bac_a_sable': True, 'territoires': ('US',),
               'auth': 'Jeton Syfert facultatif (Authorization: Bearer) ; sans jeton, accès anonyme limité par le service',
               'access': 'https://syfert.com/mcp/', 'docs': 'https://github.com/Gwonk1/syfert-mcp', 'access_label': 'Obtenir un jeton Syfert',
               'fields': [F('api_key', 'Jeton Syfert (facultatif)', True, False)],
               'caps': {'citation.verifier': ('Contrôler une citation américaine (référence seule)', 'lecture', None),
                        'citation.textuelle': ('Vérifier une citation textuelle (référence et extrait cité)', 'lecture', None),
                        'precedent.traitement': ('Traitement d’un précédent américain (référence seule)', 'lecture', None),
                        'memoire.controler': ('Contrôler un mémoire entier (autorisation distincte)', 'ia_externe', None)},
               'usage': 'Droit américain : vérifier qu’une décision citée existe, qu’un extrait y figure et comment elle a été traitée. Par défaut, seule la référence est envoyée.',
               'note': 'Désactivé par défaut ; outils qualifiés au test. Un indicateur de traitement n’est pas une conclusion juridique.'},
    P_DINGDUFF: {'label': 'DingDuff — recherche juridique américaine (MCP)', 'family': FAMILLE, 'sans_bac_a_sable': True, 'territoires': ('US',),
                 'auth': 'Compte individuel DingDuff ; authentification (OAuth ou jeton) à qualifier pour AxiorHub',
                 'access': 'https://www.dingduff.com/', 'docs': 'https://www.dingduff.com/terms', 'access_label': 'Site de DingDuff',
                 'docs_label': 'Conditions du service',
                 'fields': [F('api_key', 'Jeton d’accès DingDuff (à qualifier)', True, False)],
                 'caps': {'decisions.rechercher': ('Rechercher des décisions américaines (à qualifier)', 'lecture', None)},
                 'usage': 'Service réservé aux avocats habilités aux États-Unis : activation bloquée sans déclaration d’habilitation ou d’accord du fournisseur.',
                 'note': 'Désactivé par défaut. Authentification, outils et conditions à qualifier sur un compte réel.'},
    P_HARVEY: {'label': 'Harvey — API officielle', 'family': FAMILLE, 'sans_bac_a_sable': True, 'territoires': ('US',),
               'auth': 'Jeton d’API créé par l’administrateur de l’espace Harvey (Authorization: Bearer) ; permissions selon le compte',
               'access': SITE_HARVEY, 'docs': 'https://developers.harvey.ai/api-reference/authentication', 'access_label': 'Site de Harvey',
               'docs_label': 'Documentation de l’API',
               'fields': [F('api_token', 'Jeton d’API de l’administrateur', True, True),
                          F('region', 'Région de l’espace Harvey', False, False, choices=REGIONS),
                          F('cout_requete', 'Coût estimé d’une requête (euros, selon le contrat)', False, False),
                          F('plafond_mensuel', 'Plafond de coût par mois (euros)', False, False),
                          F('adresse_espace', 'Adresse de votre espace Harvey (facultative, pour « Ouvrir Harvey »)', False, False)],
               'caps': {'compte.identite': ('Lire le compte de service du jeton', 'lecture', None),
                        'question.generale': ('Question générale sans pièce (données transmises à Harvey)', 'ia_externe', None)},
               'usage': 'Connexion facultative par l’API officielle. Aucun pilotage automatique du site ; « Ouvrir Harvey » s’ouvre à la main.',
               'note': 'Désactivé par défaut. Capacité documentaire à qualifier selon l’offre du compte.'},
    # 5.6.119 (lot D, D2) : logiciel distinct (licence MIT), lancé sur le serveur du cabinet ; jamais copié dans AxiorHub
    P_LEGALMCP: {'label': 'LegalMCP — décisions américaines (logiciel local)', 'family': FAMILLE, 'sans_bac_a_sable': True, 'territoires': ('US',),
                 'auth': 'Logiciel installé sur le serveur du cabinet (processus local, transport MCP stdio) ; jeton CourtListener facultatif',
                 'access': 'https://github.com/Mahender22/legal-mcp', 'docs': 'https://github.com/Mahender22/legal-mcp#readme',
                 'access_label': 'Dépôt de LegalMCP', 'docs_label': 'Documentation de LegalMCP',
                 'fields': [F('api_key', 'Jeton CourtListener (facultatif)', True, False),
                            F('clio_token', 'Jeton Clio du cabinet (facultatif, outils Clio activés un par un)', True, False)],
                 'caps': {'decisions.rechercher': ('Rechercher des décisions américaines (doublon de CourtListener)', 'lecture', None),
                          'decisions.lire': ('Lire une décision américaine', 'lecture', None)},
                 'usage': 'Droit américain, comparaison seulement : l’adaptateur CourtListener reste la voie par défaut ; décisions dédoublonnées.',
                 'note': 'Désactivé par défaut. Outils PACER désactivés jusqu’à un essai réel encadré ; outils Clio activés un par un.'},
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS sources_us56117_outils(provider TEXT PRIMARY KEY, revision INTEGER NOT NULL, fiche TEXT NOT NULL, par TEXT NOT NULL DEFAULT '',
  le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources_us56117_appels(id TEXT PRIMARY KEY, provider TEXT NOT NULL, capacite TEXT NOT NULL, acteur TEXT NOT NULL DEFAULT '',
  dossier TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, code TEXT NOT NULL DEFAULT '', empreinte TEXT NOT NULL DEFAULT '', taille INTEGER NOT NULL DEFAULT 0,
  cout REAL NOT NULL DEFAULT 0, mois TEXT NOT NULL, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS sources_us56117_appels_mois ON sources_us56117_appels(provider, mois);
'''
EXPORT = (('dossiers', 'appels_sources_americaines', 'sources_us56117_appels', 'desk.sqlite3', 'dossier'),)
EXPORT_EXCLUES = (('sources_us56117_outils', 'Suivi technique du logiciel (noms et empreintes des outils listés par les services américains, sans contenu).'),)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(texte):
    return hashlib.sha256(str(texte).encode('utf-8')).hexdigest()


_PRET = set()


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


def _table(desk, nom):
    return desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone() is not None


def local_strict(desk):
    from .selection_sources5697 import local_strict as strict
    return strict(desk)


def message(code):
    code = str(code or '').split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code)
    except Exception:   # noqa: BLE001
        return 'Action impossible.'


# ------------------------------------------------------------------------------------------------ fiche CourtListener (second transport)
def completer_courtlistener(spec):
    """Ajoute le choix du transport à la fiche ``us_courtlistener`` existante (REST par défaut) ; aucun autre changement de la fiche."""
    if spec and not any(f['name'] == 'transport' for f in spec.get('fields', [])):
        spec['fields'] = list(spec['fields']) + [F('transport', 'Transport', False, False, choices=TRANSPORTS)]
        spec['note'] = (spec.get('note', '') + ' Transport MCP : serveur officiel, à qualifier (outils relus au test).').strip()
    return spec


# ------------------------------------------------------------------------------------------------ normalisation unique des décisions
def _num(v):
    s = str(v if v is not None else '').strip()
    return s if re.fullmatch(r'[0-9]{1,12}', s) else ''


def _url_cl(v):
    s = str(v or '').strip()
    if s.startswith('/') and not s.startswith('//'):
        s = SITE_CL + s
    return s[:500] if s.startswith(SITE_CL + '/') and not re.search(r'[\s"<>]', s) else ''


def _marques(transport, nature, numero):
    return {'droit': 'US', 'marque': MARQUE, 'fournisseur': 'CourtListener', 'transport': transport, 'type_identifiant': nature,
            'identifiant': numero, 'recupere_le': _now()}


def decision_recherche(r, transport):
    """Un résultat de recherche (forme de l'API v4 de CourtListener, que le serveur MCP relaie) → décision normalisée, ou ``None``."""
    if not isinstance(r, dict):
        return None
    cid = _num(r.get('cluster_id'))
    if not cid:
        return None
    cites = r.get('citation') if r.get('citation') is not None else r.get('citations')
    reference = '; '.join(str(c) for c in cites if c)[:300] if isinstance(cites, list) else str(cites or '')[:300]
    return {'id': 'cluster:%s' % cid, 'cluster_id': r.get('cluster_id'), 'titre': str(r.get('caseName') or r.get('case_name') or '')[:300] or None,
            'date': r.get('dateFiled') or r.get('date_filed'), 'juridiction': r.get('court') or r.get('court_id'), 'reference': reference,
            'url': _url_cl(r.get('absolute_url')), **_marques(transport, 'cluster', cid)}


def decision_opinion(op, transport, numero='', cluster=''):
    """Une opinion lue (REST : objet opinion ; MCP : document lu) → décision normalisée. Texte vide = « texte non disponible dans ce
    format », jamais une décision lue ; un premier fragment seulement = « lu_partiel »."""
    op = op if isinstance(op, dict) else {}
    oid = _num(numero) or _num(op.get('id') if 'opinion_id' not in op else op.get('opinion_id'))
    cnum = _num(op.get('cluster_id'))
    cluster = cluster or ('cluster:%s' % cnum if cnum else '')
    ident = ('opinion:%s' % oid) if oid else cluster
    nature, num = ('opinion', oid) if oid else ('cluster', cnum)
    texte = ''
    for k in ('plain_text', 'text', 'content'):
        if isinstance(op.get(k), str) and op[k].strip():
            texte = op[k].strip()
            break
    base = {'id': ident, 'cluster': cluster, 'type': str(op.get('type') or ''), 'url': _url_cl(op.get('absolute_url')), **_marques(transport, nature, num)}
    if not texte:
        return {**base, 'texte': '', 'etat': 'texte_non_disponible', 'message': 'Texte non disponible dans ce format.', 'resultats': []}
    try:
        fragments = int(op.get('total_chunks') or 1)
    except (TypeError, ValueError):
        fragments = 1
    if fragments > 1 or op.get('has_more') is True:
        return {**base, 'texte': texte[:200000], 'etat': 'lu_partiel', 'message': 'Premier fragment du texte seulement : la suite se lit sur CourtListener.',
                'resultats': [1]}
    return {**base, 'texte': texte[:200000], 'etat': 'lu', 'resultats': [1]}


# ------------------------------------------------------------------------------------------------ transport MCP (client générique existant)
def _sans_cle_tierce(entetes, corps):
    """Aucune clé d'un autre service (Anthropic) ne part, ni en en-tête ni dans le corps : refus avant envoi."""
    for k, v in entetes.items():
        if 'anthropic' in str(k).lower() or str(k).lower() == 'x-api-key' or str(v).startswith('sk-ant-'):
            raise Stop('cle_tierce_refusee')
    if re.search(r'sk-ant-|anthropic[_-]?api[_-]?key', corps, re.I):
        raise Stop('cle_tierce_refusee')


class TransportMcp:
    """Fonction d'appel ``(item, méthode, paramètres)`` attendue par ``mcp5614.CallSession``, au-dessus de ``Context.http`` : même fabrique
    HTTP que les autres connexions (aucune redirection suivie), jeton ajouté ici seulement, identifiant de session MCP conservé."""

    def __init__(self, ctx, endpoint, autorisation=''):
        self.ctx, self.endpoint, self.autorisation = ctx, endpoint, autorisation
        self.session, self._id = '', 0

    def _poster(self, corps):
        from . import mcp5614
        entetes = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': mcp5614.PROTOCOL}
        if self.autorisation:
            entetes['Authorization'] = self.autorisation
        if self.session:
            entetes['Mcp-Session-Id'] = self.session
        brut = json.dumps(corps, ensure_ascii=False)
        _sans_cle_tierce(entetes, brut)
        client = self.ctx.http(self.endpoint)
        rep = client.request('POST', self.endpoint, brut.encode('utf-8'), entetes, MAX_REPONSE)
        for k, v in (getattr(client, 'last_headers', None) or {}).items():
            if str(k).lower() == 'mcp-session-id' and not self.session:
                self.session = str(v)[:200]
        return rep

    def appel(self, item, methode, params):
        from . import mcp5614
        self._id += 1
        corps = {'jsonrpc': '2.0', 'id': self._id, 'method': methode, 'params': params or {}}
        rep = mcp5614.correlate(self._poster(corps), corps['id'])
        if rep.get('error'):
            err = rep['error'] if isinstance(rep['error'], dict) else {}
            raise Stop('erreur_mcp_distante:' + str(err.get('code', ''))[:12])
        res = rep.get('result') or {}
        if methode == 'initialize':
            try:
                self._poster({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
            except Stop:
                pass   # réponse 202 sans corps : ce n'est pas une erreur
        return res


def ouvrir(ctx, endpoint, autorisation=''):
    """Session MCP ouverte (initialize, tools/list) : ``(session, outils)``."""
    from . import mcp5614
    t = TransportMcp(ctx, endpoint, autorisation)
    s = mcp5614.CallSession({'endpoint': endpoint}, t.appel)
    init = s.initialize()
    if not isinstance(init, dict) or not init.get('protocolVersion'):
        raise Stop('reponse_mcp_invalide')
    return s, s.list_tools()


def donnees(res):
    """Contenu structuré d'un résultat d'outil, sinon le JSON de son texte, sinon le texte (données, jamais des instructions)."""
    if isinstance(res, dict) and isinstance(res.get('structuredContent'), (dict, list)):
        return res['structuredContent']
    textes = [c.get('text', '') for c in (res.get('content') or []) if isinstance(c, dict) and c.get('type') == 'text'] if isinstance(res, dict) else []
    texte = '\n'.join(t for t in textes if isinstance(t, str))
    try:
        return json.loads(texte)
    except ValueError:
        return texte


def _borne(valeur, maximum=8000):
    brut = valeur if isinstance(valeur, str) else json.dumps(valeur, ensure_ascii=False, default=str)
    return brut[:maximum]


# ------------------------------------------------------------------------------------------------ qualification des outils
def empreinte_outil(outil):
    return _sha(json.dumps([str(outil.get('name', '')), outil.get('inputSchema') or outil.get('input_schema') or {}], sort_keys=True, ensure_ascii=False))[:32]


def qualification(desk, provider):
    if not _table(desk, 'sources_us56117_outils'):
        return None
    row = desk.db.execute('SELECT * FROM sources_us56117_outils WHERE provider=?', (provider,)).fetchone()
    if row is None:
        return None
    fiche = json.loads(row['fiche'] or '{}')
    return {**fiche, 'revision': row['revision'], 'par': row['par'], 'le': row['le']}


def _enregistrer_qualification(desk, provider, fiche, acteur=''):
    ensure_schema(desk)
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('INSERT INTO sources_us56117_outils(provider,revision,fiche,par,le) VALUES(?,1,?,?,?) ON CONFLICT(provider) DO UPDATE SET '
                    'revision=revision+1, fiche=excluded.fiche, par=excluded.par, le=excluded.le', (provider, json.dumps(fiche, ensure_ascii=False), str(acteur)[:120], _now()))
    desk.db.commit()


def qualifier(desk, provider, outils, acteur=''):
    """Liste lue, comparée à la liste attendue ; empreinte du schéma de chaque outil attendu présent ; écart gardé pour l'affichage."""
    attendus = ATTENDUS.get(provider, {})
    noms = {str(t.get('name')): empreinte_outil(t) for t in outils if isinstance(t, dict) and t.get('name')}
    tous = sorted({n for v in attendus.values() for n in v})
    fiche = {'outils': {n: noms[n] for n in tous if n in noms}, 'liste': sorted(noms)[:300], 'attendus': tous,
             'manquants': [n for n in tous if n not in noms], 'en_plus': sorted(n for n in noms if n not in tous)[:300],
             'interdits_presents': [n for n in INTERDITS.get(provider, ()) if n in noms],
             'capacites': {cap: ('qualifiee' if all(n in noms for n in ns) else 'outil_absent') for cap, ns in attendus.items()}}
    _enregistrer_qualification(desk, provider, fiche, acteur)
    desk.audit('sources_us56117_qualification', {'provider': provider, 'outils': len(noms), 'manquants': fiche['manquants'][:20]})
    return fiche


def exiger_outils(desk, provider, capacite, outils):
    """Outils attendus pour la capacité, présents et au schéma qualifié ; sinon la capacité est suspendue (aucun appel)."""
    fiche = qualification(desk, provider) if desk is not None else None
    if not fiche:
        raise Stop('outils_a_qualifier')
    if fiche.get('capacites', {}).get(capacite) != 'qualifiee':
        raise Stop('outil_absent' if fiche.get('capacites', {}).get(capacite) == 'outil_absent' else 'schema_outil_modifie')
    par_nom = {str(t.get('name')): t for t in outils if isinstance(t, dict)}
    choisis = {}
    for nom in ATTENDUS[provider][capacite]:
        t = par_nom.get(nom)
        if t is None or empreinte_outil(t) != fiche['outils'].get(nom):
            fiche['capacites'][capacite] = 'a_requalifier' if t is not None else 'outil_absent'
            _enregistrer_qualification(desk, provider, {k: v for k, v in fiche.items() if k not in ('revision', 'par', 'le')}, fiche.get('par', ''))
            raise Stop('schema_outil_modifie' if t is not None else 'outil_absent')
        choisis[nom] = t
    return choisis


def construire_arguments(outil, valeurs):
    """Arguments construits d'après le schéma réel de l'outil avec les SEULES valeurs données ; un paramètre requis inconnu ou une valeur
    sans paramètre correspondant = « arguments à qualifier » (rien n'est envoyé)."""
    schema = outil.get('inputSchema') or outil.get('input_schema') or {}
    props = schema.get('properties') if isinstance(schema.get('properties'), dict) else {}
    requis = [str(x) for x in (schema.get('required') or []) if isinstance(x, str)]
    args, pris = {}, set()
    for sem, valeur in valeurs.items():
        nom = next((n for n in SYNONYMES.get(sem, (sem,)) if n in props and n not in pris), None)
        if nom is None:
            raise Stop('arguments_a_qualifier')
        args[nom] = valeur
        pris.add(nom)
    if any(r not in args for r in requis):
        raise Stop('arguments_a_qualifier')
    return args


# ------------------------------------------------------------------------------------------------ réglages (activation, déclaration, autorisation)
def reglages(desk):
    r = dict(desk.settings(REGLAGE, {}) or {})
    r.setdefault('actifs', {})
    r.setdefault('dingduff', None)
    r.setdefault('syfert_memoire', {})
    return r


def _ecrire_reglages(desk, r, revision=None):
    actuel = reglages(desk)
    if revision not in (None, '') and int(revision) != int(actuel.get('revision') or 0):
        raise Stop('version_en_conflit')
    r['revision'] = int(actuel.get('revision') or 0) + 1
    desk.setting(REGLAGE, r)
    return r


def prerequis(desk, provider):
    """Motif qui empêche d'activer ``provider`` ('' : rien ne l'empêche) : mode local strict, déclaration d'éligibilité (DingDuff),
    installation (LegalMCP), connexion testée, outils qualifiés (Syfert, LegalMCP). Aucune écriture."""
    if local_strict(desk):
        return 'mode_local_strict'
    if provider == P_DINGDUFF and not declaration(desk):
        return 'dingduff_eligibilite_non_declaree'
    if provider == P_LEGALMCP:
        from .legalmcp56119 import installation
        if installation(desk) is None:
            return 'legalmcp_non_installe'
    if _connexion_prete(desk, provider) is None:
        return 'connexion_us_non_prete'
    if provider in (P_SYFERT, P_LEGALMCP) and not any(v == 'qualifiee' for v in (qualification(desk, provider) or {}).get('capacites', {}).values()):
        return 'outils_a_qualifier'
    return ''


def actif(desk, provider):
    """5.6.123 (décision de l'avocat) : activé par défaut DÈS QUE ses conditions sont réunies (``prerequis``) ; un choix enregistré
    (activé ou désactivé par l'administrateur) l'emporte toujours."""
    choix = reglages(desk)['actifs'].get(provider)
    if isinstance(choix, dict) and 'actif' in choix:
        return bool(choix['actif'])
    try:
        return provider in ACTIVABLES and not prerequis(desk, provider)
    except Exception:   # noqa: BLE001 — conditions illisibles : non activé
        return False


def declaration(desk):
    d = reglages(desk).get('dingduff')
    return d if isinstance(d, dict) and d.get('nature') in NATURES_DECLARATION and d.get('par') and d.get('le') else None


def _admin(role):
    if role != 'administrateur':
        raise Stop('role_insuffisant')


def _connexion(desk, provider):
    from .connexions5652 import ensure_schema as cx_schema
    cx_schema(desk)
    return desk.db.execute("SELECT * FROM connexions5652 WHERE provider=? AND owner='cabinet' ORDER BY updated DESC LIMIT 1", (provider,)).fetchone()


def _connexion_prete(desk, provider, capacite=None):
    """Connexion du cabinet vérifiée (test réussi) et, si une capacité est donnée, capacité autorisée et non révoquée ; ``None`` sinon."""
    from . import connexions5652 as cx
    if capacite:
        rows = [r for r in cx._connections_for(desk, capacite, 'cabinet') if r['provider'] == provider and r['owner'] == 'cabinet']
        return rows[0] if rows else None
    row = _connexion(desk, provider)
    return row if row is not None and cx.state_of(desk, row) in ('verifiee_lecture', 'verifiee_ecriture') else None


def activer(desk, acteur, role, provider, on):
    """Activation explicite par un administrateur : mode local strict absent, connexion testée, outils qualifiés (Syfert), déclaration
    d'éligibilité (DingDuff). La désactivation est toujours possible."""
    _admin(role)
    if provider not in ACTIVABLES:
        raise Stop('fournisseur_inconnu')
    on = bool(on)
    if on:
        motif = prerequis(desk, provider)
        if motif:
            raise Stop(motif)
    r = reglages(desk)
    r['actifs'] = {**r['actifs'], provider: {'actif': on, 'par': str(acteur)[:120], 'le': _now()}}
    _ecrire_reglages(desk, r)
    desk.audit('sources_us56117_' + ('active' if on else 'desactive'), {'provider': provider, 'par': acteur})
    return vue(desk)


def declarer_dingduff(desk, acteur, role, nature, precision, certifie):
    """Déclaration explicite et datée, par un administrateur : habilitation américaine ou accord du fournisseur. Jamais déduite."""
    _admin(role)
    precision = re.sub(r'\s+', ' ', str(precision or '')).strip()
    if nature not in NATURES_DECLARATION or not 5 <= len(precision) <= 300 or certifie is not True:
        raise Stop('declaration_incomplete')
    r = reglages(desk)
    r['dingduff'] = {'nature': nature, 'precision': precision, 'par': str(acteur)[:120], 'le': _now()}
    _ecrire_reglages(desk, r)
    desk.audit('sources_us56117_dingduff_declaration', {'nature': nature, 'par': acteur})
    return vue(desk)


def retirer_declaration(desk, acteur, role):
    _admin(role)
    r = reglages(desk)
    r['dingduff'] = None
    r['actifs'] = {**r['actifs'], P_DINGDUFF: {'actif': False, 'par': str(acteur)[:120], 'le': _now()}}
    _ecrire_reglages(desk, r)
    desk.audit('sources_us56117_dingduff_declaration_retiree', {'par': acteur})
    return vue(desk)


def autoriser_memoire(desk, acteur, role, autoriser):
    """Case distincte : autoriser (ou non) l'envoi d'un mémoire entier à Syfert ; décision journalisée."""
    _admin(role)
    r = reglages(desk)
    r['syfert_memoire'] = {'autorise': autoriser is True, 'par': str(acteur)[:120], 'le': _now()}
    _ecrire_reglages(desk, r)
    desk.audit('sources_us56117_memoire_autorisation', {'autorise': autoriser is True, 'par': acteur})
    return vue(desk)


def _exiger_actif(desk, provider):
    if local_strict(desk):
        raise Stop('mode_local_strict')
    if not actif(desk, provider):
        raise Stop('source_us_desactivee')


# ------------------------------------------------------------------------------------------------ journal des appels
def _mois():
    return _now()[:7]


def _journal_debut(desk, provider, capacite, acteur, dossier='', empreinte='', taille=0, cout=0.0):
    ensure_schema(desk)
    ident = 'us-' + uuid.uuid4().hex[:20]
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('INSERT INTO sources_us56117_appels(id,provider,capacite,acteur,dossier,etat,empreinte,taille,cout,mois,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, provider, capacite, str(acteur)[:120], str(dossier or '')[:80], 'envoye', empreinte, int(taille), float(cout), _mois(), _now(), _now()))
    desk.db.commit()
    return ident


def _journal_fin(desk, ident, etat, code='', cout=None):
    if cout is None:
        desk.db.execute('UPDATE sources_us56117_appels SET etat=?, code=?, maj_le=? WHERE id=?', (etat, str(code)[:80], _now(), ident))
    else:
        desk.db.execute('UPDATE sources_us56117_appels SET etat=?, code=?, cout=?, maj_le=? WHERE id=?', (etat, str(code)[:80], float(cout), _now(), ident))
    desk.db.commit()


def consomme_mois(desk, provider=P_HARVEY):
    if not _table(desk, 'sources_us56117_appels'):
        return 0.0
    row = desk.db.execute('SELECT COALESCE(SUM(cout),0) AS s FROM sources_us56117_appels WHERE provider=? AND mois=?', (provider, _mois())).fetchone()
    return float(row['s'] or 0)


# ------------------------------------------------------------------------------------------------ adaptateurs
class _McpUS:
    provider, endpoint, version, service = '', '', '1', ''

    def __init__(self, ctx, desk=None):
        self.ctx, self.desk = ctx, desk

    def _garde(self):
        if self.desk is not None and local_strict(self.desk):
            raise Stop('mode_local_strict')

    def _autorisation(self):
        return ''

    def _ouvrir(self):
        self._garde()
        return ouvrir(self.ctx, self.endpoint, self._autorisation())

    def identity(self):
        """Test : initialize puis tools/list ; liste comparée à la liste attendue, écart gardé ; aucun outil exécuté."""
        _, outils = self._ouvrir()
        fiche = qualifier(self.desk, self.provider, outils) if self.desk is not None else {'manquants': [], 'capacites': {}}
        return {'compte': '%s joint' % self.service, 'outils': len(outils),
                'outils_attendus_absents': ', '.join(fiche['manquants']) or 'aucun',
                'capacites_qualifiees': sum(1 for v in fiche['capacites'].values() if v == 'qualifiee')}

    def call(self, capability, params):
        raise Stop('capacite_a_qualifier')


class Syfert(_McpUS):
    provider, endpoint, service = P_SYFERT, MCP_SYFERT, 'Syfert'

    def _autorisation(self):
        jeton = self.ctx.optional_secret('api_key')
        return ('Bearer ' + jeton) if jeton and not re.search(r'[\s\x00-\x1f]', jeton) else ''

    def call(self, capability, params):
        if capability not in ('citation.verifier', 'citation.textuelle', 'precedent.traitement'):
            raise Stop('capacite_non_codee')
        citation = re.sub(r'\s+', ' ', str(params.get('citation') or '')).strip()[:300]
        if not citation:
            raise Stop('citation_vide')
        valeurs = {'citation': citation}
        if capability == 'citation.textuelle':
            extrait = re.sub(r'\s+', ' ', str(params.get('extrait') or '')).strip()[:1500]
            if not extrait:
                raise Stop('extrait_vide')
            valeurs['extrait'] = extrait
        s, outils = self._ouvrir()
        nom = ATTENDUS[P_SYFERT][capability][0]
        outil = exiger_outils(self.desk, P_SYFERT, capability, outils)[nom]
        args = construire_arguments(outil, valeurs)
        res = s.call_tool(nom, args)
        return {'capacite': capability, 'outil': nom, 'donnees': _borne(donnees(res)), 'transmis': sorted(args), 'source': 'Syfert', 'marque': MARQUE,
                'controle_le': _now(), 'avertissement': 'Une citation retrouvée ne prouve ni sa pertinence pour le dossier ni l’absence de renversement.'}

    def memoire(self, texte):
        s, outils = self._ouvrir()
        outils_ok = exiger_outils(self.desk, P_SYFERT, 'memoire.controler', outils)
        res = s.call_tool('brief_upload', construire_arguments(outils_ok['brief_upload'], {'memoire': texte}))
        d = donnees(res)
        brief = str((d.get('brief_id') or d.get('id')) if isinstance(d, dict) else '')[:120]
        if not re.fullmatch(r'[\w.:-]{1,120}', brief):
            raise Stop('reponse_mcp_a_qualifier')
        res2 = s.call_tool('check_brief', construire_arguments(outils_ok['check_brief'], {'brief_id': brief}))
        return {'brief': brief, 'donnees': _borne(donnees(res2), 20000), 'source': 'Syfert', 'marque': MARQUE, 'controle_le': _now()}


class DingDuff(_McpUS):
    provider, endpoint, service = P_DINGDUFF, MCP_DINGDUFF, 'DingDuff'

    def _garde(self):
        super()._garde()
        if self.desk is None or not declaration(self.desk):
            raise Stop('dingduff_eligibilite_non_declaree')

    def _autorisation(self):
        jeton = self.ctx.optional_secret('api_key')
        if not jeton or re.search(r'[\s\x00-\x1f]', jeton):
            raise Stop('jeton_dingduff_absent')
        return 'Bearer ' + jeton


class LegalMcpUS(_McpUS):
    """5.6.119 (lot D, D2) : LegalMCP, processus local (transport stdio) lancé pour une opération puis arrêté. Mode local strict relu avant
    le lancement ; seuls ``search_case_law`` et ``get_case_details`` sont appelés (outils qualifiés) ; PACER jamais, Clio seulement activé."""
    provider, service = P_LEGALMCP, 'LegalMCP'

    def _jetons(self):
        from . import legalmcp56119 as LM
        jetons = {}
        cl = self.ctx.optional_secret('api_key')
        if cl:
            jetons['COURTLISTENER_TOKEN'] = cl
        if self.desk is not None and any(LM.outil_actif(self.desk, n) for n in LM.OUTILS_CLIO):
            clio = self.ctx.optional_secret('clio_token')
            if clio:
                jetons['CLIO_TOKEN'] = clio
        return jetons

    def _session(self):
        from . import legalmcp56119 as LM
        from . import mcp5614
        self._garde()
        if self.desk is None:
            raise Stop('legalmcp_non_installe')
        t = LM.TransportStdio(LM.commande(self.desk), self._jetons(), garde=self._garde)
        s = mcp5614.CallSession({'endpoint': 'stdio:legalmcp'}, t.appel)
        try:
            init = s.initialize()
            if not isinstance(init, dict) or not init.get('protocolVersion'):
                raise Stop('reponse_mcp_invalide')
            outils = s.list_tools()
        except BaseException:
            t.fermer()
            raise
        return t, s, outils

    def identity(self):
        from .legalmcp56119 import installation
        t, s, outils = self._session()
        t.fermer()
        fiche = qualifier(self.desk, P_LEGALMCP, outils)
        info = installation(self.desk) or {}
        return {'compte': 'LegalMCP local joint', 'version': str(s.server.get('version') or '')[:40], 'revision': str(info.get('revision') or '')[:12],
                'outils': len(outils), 'outils_attendus_absents': ', '.join(fiche['manquants']) or 'aucun',
                'capacites_qualifiees': sum(1 for v in fiche['capacites'].values() if v == 'qualifiee')}

    def call(self, capability, params):
        from . import legalmcp56119 as LM
        if capability not in ('decisions.rechercher', 'decisions.lire'):
            raise Stop('capacite_non_codee')
        nom = ATTENDUS[P_LEGALMCP][capability][0]
        LM.exiger_outil(self.desk, nom)
        t, s, outils = self._session()
        try:
            outil = exiger_outils(self.desk, P_LEGALMCP, capability, outils)[nom]
            props = (outil.get('inputSchema') or {}).get('properties') or {}
            if capability == 'decisions.rechercher':
                q = str((params or {}).get('query') or '').strip()[:200]
                if not q:
                    raise Stop('question_vide')
                champ = next((n for n in ('query', 'q', 'search_query') if n in props), None)
                if champ is None:
                    raise Stop('arguments_a_qualifier')
                args = {champ: q}
                for n in ('limit', 'max_results', 'page_size'):
                    if n in props:
                        args[n] = 5
                        break
                d = donnees(s.call_tool(nom, args))
                lignes = d.get('results') if isinstance(d, dict) else d if isinstance(d, list) else None
                if not isinstance(lignes, list):
                    raise Stop('reponse_mcp_a_qualifier')
                return {'resultats': [x for x in (LM.decision(r) for r in lignes) if x][:5], 'transport': 'legalmcp'}
            numero = re.sub(r'^(cluster|opinion):', '', str((params or {}).get('id') or ''))
            if not re.fullmatch(r'[0-9]{1,12}', numero):
                raise Stop('identifiant_invalide')
            champ = next((n for n in ('cluster_id', 'opinion_id', 'case_id', 'id') if n in props), None)
            if champ is None:
                raise Stop('arguments_a_qualifier')
            d = donnees(s.call_tool(nom, {champ: int(numero)}))
            if isinstance(d, str):
                d = {'text': d}
            if not isinstance(d, dict):
                raise Stop('reponse_mcp_a_qualifier')
            out = decision_opinion(d, 'legalmcp', cluster='cluster:%s' % numero)
            return {**out, 'fournisseur': 'LegalMCP (CourtListener)', 'citation_statut': 'a_verifier'}
        finally:
            t.fermer()


class CourtListenerUS(CourtListener):
    """Source CourtListener existante, deux transports. REST : méthodes de ``adaptateurs5652.CourtListener`` (lot A). MCP : serveur
    officiel, mêmes capacités, même normalisation. Mode local strict relu avant tout appel, quel que soit le transport."""

    def __init__(self, ctx, desk=None):
        super().__init__(ctx)
        self.desk = desk

    def transport(self):
        return 'mcp' if str(self.ctx.params.get('transport') or '') == 'mcp' else 'rest'

    def _garde(self):
        if self.desk is not None and local_strict(self.desk):
            raise Stop('mode_local_strict')

    def identity(self):
        self._garde()
        if self.transport() == 'rest':
            return super().identity()
        _, outils = self._mcp()
        fiche = qualifier(self.desk, P_CL, outils) if self.desk is not None else {'manquants': [], 'capacites': {}}
        return {'compte': 'jeton CourtListener reconnu (serveur MCP)', 'outils': len(outils), 'outils_attendus_absents': ', '.join(fiche['manquants']) or 'aucun'}

    def call(self, capability, params):
        self._garde()
        if self.transport() == 'rest':
            return super().call(capability, params)
        if capability == 'decisions.rechercher':
            return self.mcp_rechercher(params or {})
        if capability == 'decisions.lire':
            return self.mcp_lire(params or {})
        raise Stop('capacite_a_qualifier')

    def _mcp(self):
        jeton = self.ctx.secret('api_key')
        if re.search(r'[\s\x00-\x1f]', jeton):
            raise Stop('secret_manquant:api_key')
        return ouvrir(self.ctx, MCP_CL, 'Token ' + jeton)

    def mcp_rechercher(self, p):
        q = 'contract' if p.get('sonde') else str(p.get('query') or '').strip()[:200]
        s, outils = self._mcp()
        outil = exiger_outils(self.desk, P_CL, 'decisions.rechercher', outils)['search']
        props = (outil.get('inputSchema') or {}).get('properties') or {}
        args = {'q': q} if 'q' in props else construire_arguments(outil, {'citation': q}) if any(n in props for n in ('query', 'text')) else None
        if args is None:
            raise Stop('arguments_a_qualifier')
        if 'type' in props:
            args['type'] = 'o'
        d = donnees(s.call_tool('search', args))
        lignes = d.get('results') if isinstance(d, dict) else d if isinstance(d, list) else None
        if not isinstance(lignes, list):
            raise Stop('reponse_mcp_a_qualifier')
        return {'resultats': [x for x in (decision_recherche(r, 'mcp') for r in lignes) if x][:5], 'transport': 'mcp'}

    def mcp_lire(self, p):
        if p.get('sonde'):
            trouves = self.mcp_rechercher({'sonde': True})['resultats']
            if not trouves:
                return {'texte': '', 'etat': 'texte_non_disponible', 'message': 'Aucune décision trouvée pour la sonde.', 'resultats': []}
            p = {'id': trouves[0]['id']}
        nature, num = self._ident(p)
        s, outils = self._mcp()
        outil = exiger_outils(self.desk, P_CL, 'decisions.lire', outils)['read_document']
        props = (outil.get('inputSchema') or {}).get('properties') or {}
        champ = 'opinion_id' if nature == 'opinion' else 'cluster_id'
        if champ not in props:
            raise Stop('arguments_a_qualifier')
        args = {champ: int(num)}
        if 'chunk_index' in props:
            args['chunk_index'] = 0
        d = donnees(s.call_tool('read_document', args))
        if isinstance(d, str):
            d = {'text': d}
        if not isinstance(d, dict):
            raise Stop('reponse_mcp_a_qualifier')
        if nature == 'opinion':
            return decision_opinion(d, 'mcp', numero=num)
        return decision_opinion(d, 'mcp', cluster='cluster:%s' % num)


class Harvey(Adapter):
    """API officielle de Harvey : région choisie, jeton de l'administrateur au coffre ; aucun pilotage du site."""
    provider = P_HARVEY
    version = '1'

    def __init__(self, ctx, desk=None):
        super().__init__(ctx)
        self.desk = desk

    @property
    def base(self):
        return HARVEY.get(str(self.ctx.params.get('region') or 'us'), HARVEY['us'])

    def headers(self):
        jeton = self.ctx.secret('api_token')
        if re.search(r'[\s\x00-\x1f]', jeton):
            raise Stop('secret_manquant:api_token')
        return {'Authorization': 'Bearer ' + jeton}

    def _garde(self):
        if self.desk is not None and local_strict(self.desk):
            raise Stop('mode_local_strict')

    def identity(self):
        self._garde()
        out = self.request('GET', '/api/whoami', limit=MAX_REPONSE)
        out = out if isinstance(out, dict) else {}
        compte = next((str(out[k]) for k in ('name', 'email', 'service_user', 'id') if out.get(k)), '')
        return {'compte': (compte or 'jeton Harvey reconnu')[:120], 'region': str(self.ctx.params.get('region') or 'us')}

    def completion(self, prompt):
        self._garde()
        out = self.request('POST', '/api/v2/completion?include_citations=true', multipart=({'prompt': prompt, 'mode': 'assist'}, {}), limit=MAX_REPONSE)
        if not isinstance(out, dict) or not isinstance(out.get('response'), str):
            raise Stop('reponse_fournisseur_invalide')
        sources = [{'numero': s.get('citation_num'), 'document': str(s.get('document_name') or '')[:300], 'page': s.get('page'), 'extrait': str(s.get('text') or '')[:1500]}
                   for s in (out.get('sources') or []) if isinstance(s, dict)][:20]
        return {'reponse': out['response'][:20000], 'sources': sources}

    def call(self, capability, params):
        if capability == 'compte.identite':
            return self.identity()
        raise Stop('capacite_non_codee')   # la question générale passe par ``question_harvey`` (plafond, politique, journal)


def adaptateur(desk, ctx):
    """Adaptateur du registre ``connexions5652`` (``adapter``) pour ``us_courtlistener`` et les trois fiches de ce module."""
    if ctx.provider == P_CL:
        return CourtListenerUS(ctx, desk)
    return {P_SYFERT: Syfert, P_DINGDUFF: DingDuff, P_HARVEY: Harvey, P_LEGALMCP: LegalMcpUS}[ctx.provider](ctx, desk)


# ------------------------------------------------------------------------------------------------ services (politique, activation, journal)
def _caps_actives(row):
    return {c for c, v in json.loads(row['caps_json'] or '{}').items() if v.get('enabled')}


def controler_citation(desk, acteur, role, capacite, citation, extrait='', dossier=''):
    """Syfert : contrôle d'une référence (et d'un extrait cité) ; seule la référence part par défaut."""
    from .connexions5652 import adapter
    from .data_policy5689 import exiger
    _exiger_actif(desk, P_SYFERT)
    if capacite not in ('citation.verifier', 'citation.textuelle', 'precedent.traitement'):
        raise Stop('capacite_non_codee')
    row = _connexion_prete(desk, P_SYFERT, capacite)
    if row is None:
        raise Stop('connexion_us_non_prete')
    envoye = (str(citation or '') + ('\n' + str(extrait or '') if capacite == 'citation.textuelle' else '')).strip()
    exiger(desk.c, 'outil_mcp', P_SYFERT, finalite='controle_citation_us', requete=envoye[:2000], acteur=acteur, role=role,
           dossiers=(dossier,) if dossier else ())
    ident = _journal_debut(desk, P_SYFERT, capacite, acteur, dossier, _sha(envoye), len(envoye))
    try:
        out = adapter(desk, row).call(capacite, {'citation': citation, 'extrait': extrait})
    except Stop as ex:
        _journal_fin(desk, ident, 'erreur', str(ex).split(':')[0])
        raise
    _journal_fin(desk, ident, 'reussi')
    return out


def controler_memoire(desk, acteur, role, texte, confirmer, dossier=''):
    """Syfert : envoi d'un mémoire entier — autorisation distincte (administrateur), capacité activée, confirmation, jeton ; journalisé."""
    from .connexions5652 import adapter
    from .data_policy5689 import exiger
    from .pause5629 import checkpoint
    _exiger_actif(desk, P_SYFERT)
    if not reglages(desk)['syfert_memoire'].get('autorise'):
        raise Stop('envoi_memoire_non_autorise')
    if confirmer is not True:
        raise Stop('confirmation_requise')
    texte = str(texte or '').strip()
    if not texte or len(texte) > 400_000:
        raise Stop('question_vide' if not texte else 'requete_trop_longue')
    row = _connexion_prete(desk, P_SYFERT, 'memoire.controler')
    if row is None:
        raise Stop('capacite_desactivee' if _connexion_prete(desk, P_SYFERT) is not None else 'connexion_us_non_prete')
    if 'api_key' not in json.loads(row['secrets_json'] or '{}'):
        raise Stop('jeton_syfert_requis')
    exiger(desk.c, 'outil_mcp', P_SYFERT, finalite='envoi_memoire_us', labels=('documents',), requete=texte[:3000], acteur=acteur, role=role,
           dossiers=(dossier,) if dossier else ())
    checkpoint(desk)
    empreinte = _sha(texte)
    ident = _journal_debut(desk, P_SYFERT, 'memoire.controler', acteur, dossier, empreinte, len(texte))
    desk.audit('sources_us56117_memoire_envoye', {'appel': ident, 'taille': len(texte), 'empreinte': empreinte, 'par': acteur})
    try:
        out = adapter(desk, row).memoire(texte)
    except Stop as ex:
        _journal_fin(desk, ident, 'erreur', str(ex).split(':')[0])
        raise
    _journal_fin(desk, ident, 'reussi')
    return {**out, 'appel': ident}


def _montant(valeur):
    try:
        v = float(str(valeur or '').replace(',', '.'))
    except ValueError:
        return 0.0
    return v if v > 0 else 0.0


def question_harvey(desk, acteur, role, question, essai=False, confirmer=False, dossier=''):
    """Harvey : question générale sans pièce, après politique, activation et plafond de coût mensuel (refus avant l'appel s'il serait dépassé)."""
    from .connexions5652 import adapter
    from .data_policy5689 import exiger
    from .pause5629 import checkpoint
    _exiger_actif(desk, P_HARVEY)
    question = QUESTION_ESSAI if essai else re.sub(r'[\x00-\x08\x0b-\x1f]', ' ', str(question or '')).strip()[:20000]
    if not question:
        raise Stop('question_vide')
    if not essai and confirmer is not True:
        raise Stop('confirmation_requise')
    row = _connexion_prete(desk, P_HARVEY, 'question.generale')
    if row is None:
        raise Stop('capacite_desactivee' if _connexion_prete(desk, P_HARVEY) is not None else 'connexion_us_non_prete')
    params = json.loads(row['params_json'] or '{}')
    cout, plafond = _montant(params.get('cout_requete')), _montant(params.get('plafond_mensuel'))
    if not cout or not plafond:
        raise Stop('plafond_harvey_a_regler')
    exiger(desk.c, 'llm', P_HARVEY, finalite='question_ia_externe_harvey', requete=question[:3000], acteur=acteur, role=role,
           dossiers=(dossier,) if dossier else ())
    ensure_schema(desk)
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        if consomme_mois(desk) + cout > plafond + 1e-9:
            desk.db.commit()
            raise Stop('plafond_harvey_atteint')
        ident = 'us-' + uuid.uuid4().hex[:20]
        desk.db.execute('INSERT INTO sources_us56117_appels(id,provider,capacite,acteur,dossier,etat,empreinte,taille,cout,mois,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                        (ident, P_HARVEY, 'question.generale', str(acteur)[:120], str(dossier or '')[:80], 'envoye', _sha(question), len(question), cout, _mois(), _now(), _now()))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    try:
        checkpoint(desk)
        out = adapter(desk, row).completion(question)
    except Stop as ex:
        code = str(ex).split(':')[0]
        sans_cout = code.startswith('http_4') or code in ('mode_local_strict', 'ia_en_pause', 'automatismes_en_pause', 'operation_annulee', 'secret_manquant')
        _journal_fin(desk, ident, 'erreur' if sans_cout else 'incertain', code, 0.0 if sans_cout else None)
        raise
    _journal_fin(desk, ident, 'reussi')
    return {**out, 'service': 'Harvey (service externe)', 'cout_estime': cout, 'consomme_mois': consomme_mois(desk), 'plafond_mensuel': plafond, 'appel': ident}


def _requete_anonyme(desk, question, dossier=''):
    from .juridique5649 import neutral_query
    from .legal_research import GENERAL, _matter, anonymize_query
    q = neutral_query(question, 200)
    try:
        matter = _matter(desk, dossier) if dossier else dict(GENERAL)
    except Exception:   # noqa: BLE001 — dossier illisible : anonymisation générale seulement
        matter = dict(GENERAL)
    return anonymize_query(desk, matter, q)[0][:200]


def _legalmcp_recherche(desk, q, acteur, role, dossier):
    """5.6.119 (D2) : recherche par LegalMCP (si activé) : ``(résultats, message)`` ; jamais une exception (la comparaison reste lisible)."""
    from .connexions5652 import adapter
    from .data_policy5689 import exiger
    if not actif(desk, P_LEGALMCP):
        return None, ''
    row = _connexion_prete(desk, P_LEGALMCP, 'decisions.rechercher')
    if row is None:
        return None, ''
    ech = None
    try:
        exiger(desk.c, 'outil_mcp', P_LEGALMCP, finalite='comparaison_droit_americain', requete=q, acteur=acteur, role=role,
               dossiers=(dossier,) if dossier else ())
        from .echanges56118 import ouvrir as ouvrir_echange
        ech = ouvrir_echange(desk, 'source_juridique', 'legalmcp', hote_='www.courtlistener.com', categories=('requete_juridique',),
                             operation='source_juridique', site='www.courtlistener.com', desk=desk, acteur=acteur)
    except Stop as ex:
        return [], message(str(ex))
    ident = _journal_debut(desk, P_LEGALMCP, 'decisions.rechercher', acteur, dossier, _sha(q), len(q))
    try:
        if ech is not None:
            ech.commencer()
        out = adapter(desk, row).call('decisions.rechercher', {'query': q})
    except Stop as ex:
        code = str(ex).split(':')[0]
        _journal_fin(desk, ident, 'erreur', code)
        if ech is not None:
            ech.issue(code)
        return [], message(code)
    _journal_fin(desk, ident, 'reussi')
    if ech is not None:
        ech.issue(None)
    return [r for r in (out.get('resultats') or []) if isinstance(r, dict)], ''


def comparaison(desk, question, acteur='cabinet', role='administrateur', dossier=''):
    """Recherche comparative explicite (case « Inclure des sources américaines ») : CourtListener (transport de la connexion), voie par
    défaut ; 5.6.119 (D2) : LegalMCP en plus s'il est activé, décisions dédoublonnées (cluster, sinon citation normalisée). Ne lève
    jamais : un bilan marqué « Droit américain », rendu à part des résultats français."""
    from .connexions5652 import adapter
    from .data_policy5689 import exiger
    from .legalmcp56119 import dedoublonner
    base = {'demande': True, 'marque': MARQUE, 'avertissement': AVERTISSEMENT, 'resultats': [], 'statut': 'aucune_source', 'transport': ''}
    if local_strict(desk):
        return {**base, 'statut': 'bloquee', 'message': MESSAGES['mode_local_strict']}
    row = _connexion_prete(desk, P_CL, 'decisions.rechercher')
    lm_pret = actif(desk, P_LEGALMCP) and _connexion_prete(desk, P_LEGALMCP, 'decisions.rechercher') is not None
    if row is None and not lm_pret:
        return {**base, 'message': 'Aucune source américaine vérifiée : réglez et testez CourtListener dans Paramètres › Connexions API.'}
    try:
        q = _requete_anonyme(desk, question, dossier)
        if row is not None:
            exiger(desk.c, 'recherche_web', P_CL, finalite='comparaison_droit_americain', requete=q, acteur=acteur, role=role,
                   dossiers=(dossier,) if dossier else ())
    except Stop as ex:
        return {**base, 'statut': 'refusee', 'message': message(str(ex))}
    resultats, statut, transport, msg = [], 'aucune_source', '', ''
    if row is not None:
        transport = 'mcp' if json.loads(row['params_json'] or '{}').get('transport') == 'mcp' else 'rest'
        ident = _journal_debut(desk, P_CL, 'decisions.rechercher', acteur, dossier, _sha(q), len(q))
        try:
            out = adapter(desk, row).call('decisions.rechercher', {'query': q})
        except Stop as ex:
            code = str(ex).split(':')[0]
            _journal_fin(desk, ident, 'erreur', code)
            statut, msg = 'echec', message(code)
        else:
            _journal_fin(desk, ident, 'reussi')
            statut = 'consultee'
            resultats = [{**r, 'droit': 'US', 'marque': MARQUE, 'fournisseur': r.get('fournisseur') or 'CourtListener'}
                         for r in (out.get('resultats') or []) if isinstance(r, dict)]
    lm, msg_lm = _legalmcp_recherche(desk, q, acteur, role, dossier) if lm_pret else (None, '')
    sortie = {**base, 'statut': statut, 'transport': transport, 'requete': q, 'resultats': resultats}
    if msg:
        sortie['message'] = msg
    if lm is not None:
        sortie['legalmcp'] = {'statut': 'echec' if msg_lm else 'consultee', 'message': msg_lm, 'nombre': len(lm)}
        if lm:
            sortie['resultats'] = dedoublonner(resultats, [{**r, 'droit': 'US', 'marque': MARQUE} for r in lm])
            sortie['statut'] = 'consultee'
    return sortie


# ------------------------------------------------------------------------------------------------ vue et interface
def vue(desk):
    """Vue publique, sans secret : activation, déclaration, autorisation du mémoire, qualification, consommation Harvey du mois."""
    r = reglages(desk)
    return {'actifs': {p: actif(desk, p) for p in ACTIVABLES}, 'local_strict': local_strict(desk),
            'declaration_dingduff': declaration(desk), 'memoire_autorise': bool(r['syfert_memoire'].get('autorise')),
            'qualification': {p: qualification(desk, p) for p in (P_CL, P_SYFERT, P_DINGDUFF, P_LEGALMCP)}, 'harvey_consomme_mois': consomme_mois(desk),
            'legalmcp': _vue_legalmcp(desk), 'revision': int(r.get('revision') or 0)}


def _vue_legalmcp(desk):
    from . import legalmcp56119 as LM
    info = LM.installation(desk)
    return {'installation': {k: info.get(k) for k in ('revision', 'empreinte', 'le', 'par', 'licence')} if info else None,
            'outils_actifs': sorted(n for n, v in LM.reglages(desk)['outils'].items() if v.get('actif')),
            'pacer': 'desactive_essai_encadre', 'revision_proposee': LM.REVISION_PROPOSEE}


def _form(route, champs, bouton, confirmer='', classe='ax-btn ghost'):
    return ('<form class="m5-form r52-inline" data-api="%s%s" data-reload%s>%s<button class="%s" type="submit">%s</button>'
            '<p role="status" class="m5-status"></p></form>') % (PREFIXE, route, (' data-confirm="%s"' % e(confirmer, quote=True)) if confirmer else '',
                                                             champs, classe, e(bouton))


def _cache(nom, valeur):
    return '<input type="hidden" name="%s" value="%s">' % (e(nom, quote=True), e(str(valeur), quote=True))


def _qualif_html(desk, provider):
    fiche = qualification(desk, provider)
    if not fiche:
        return '<p class="cx52-note">Outils du service : pas encore qualifiés (« Tester » lit la liste et la compare à la liste attendue).</p>'
    lignes = ''.join('<li>%s : %s</li>' % (e(SPECS.get(provider, {}).get('caps', {}).get(c, (c,))[0] if provider != P_CL else
                                                  {'decisions.rechercher': 'Rechercher des décisions', 'decisions.lire': 'Lire une décision'}.get(c, c)),
                                                e(ETATS_QUALIF.get(v, v))) for c, v in fiche.get('capacites', {}).items())
    ecart = []
    if fiche.get('manquants'):
        ecart.append('outils attendus absents : %s' % ', '.join(fiche['manquants']))
    if fiche.get('en_plus'):
        ecart.append('%d outil(s) en plus, jamais appelés' % len(fiche['en_plus']))
    if fiche.get('interdits_presents'):
        ecart.append('outil interdit présent, jamais appelé : %s' % ', '.join(fiche['interdits_presents']))
    return ('<div class="us117-qualif"><p class="cx52-note">Outils lus le %s : %d. Écart avec la liste attendue : %s.</p>%s</div>') % (
        e(fiche['le'][:16].replace('T', ' ')), len(fiche.get('liste', [])), e(' ; '.join(ecart) or 'aucun'),
        ('<ul class="cx52-caps">%s</ul>' % lignes) if lignes else '')


def carte_html(desk, provider):
    """Complément de la fiche de connexion (Paramètres › Connexions API) : activation, déclaration, autorisation, plafond, qualification.
    Aucun secret, aucun code interne affiché."""
    if provider not in SPECS and provider != P_CL:
        return ''
    strict = local_strict(desk)
    out = []
    if strict:
        out.append('<p class="cx52-note us117-bloque"><strong>Bloqué : mode local strict.</strong> Aucun appel à ce service.</p>')
    if provider == P_CL:
        row = _connexion(desk, P_CL)
        transport = 'mcp' if row is not None and json.loads(row['params_json'] or '{}').get('transport') == 'mcp' else 'rest'
        out.append('<p class="cx52-note">Transport : %s. Les décisions sont marquées « Droit américain » et n’entrent dans une recherche juridique que si '
                   'la case « Inclure des sources américaines (comparaison) » est cochée.</p>' % e(dict(TRANSPORTS)[transport]))
        if transport == 'mcp':
            out.append(_qualif_html(desk, P_CL))
        return '<div class="us117">%s</div>' % ''.join(out)
    r = reglages(desk)
    etat = r['actifs'].get(provider, {})
    if etat.get('actif'):
        out.append('<p class="cx52-note"><strong>Activé</strong> par %s le %s.</p>' % (e(etat.get('par', '')), e(str(etat.get('le', ''))[:10])))
        out.append(_form('activer', _cache('provider', provider) + _cache('on', 'non'), 'Désactiver'))
    else:
        out.append('<p class="cx52-note"><strong>Désactivé</strong> (par défaut). Aucune fonction locale n’en dépend.</p>')
        if not strict and (provider != P_DINGDUFF or declaration(desk)):
            if _connexion_prete(desk, provider) is not None:
                out.append(_form('activer', _cache('provider', provider) + _cache('on', 'oui'), 'Activer', classe='ax-btn'))
            else:
                out.append('<p class="cx52-note">Enregistrez le jeton et réussissez « Tester » avant d’activer ce service.</p>')
    if provider == P_SYFERT:
        out.append('<p class="cx52-note">Par défaut, seule la référence est envoyée (et l’extrait cité pour une citation textuelle).</p>')
        coche = ' checked' if r['syfert_memoire'].get('autorise') else ''
        trace = (' Décision de %s le %s.' % (r['syfert_memoire'].get('par', ''), str(r['syfert_memoire'].get('le', ''))[:10])) if r['syfert_memoire'].get('le') else ''
        out.append('<form class="m5-form us117-memoire" data-api="%ssyfert/memoire-autorisation" data-reload><label class="r52-day"><input type="checkbox" name="autoriser"%s> '
                   'Autoriser l’envoi d’un mémoire entier à Syfert (chaque envoi reste à confirmer et il est journalisé)</label>'
                   '<button class="ax-btn ghost" type="submit">Enregistrer ce choix</button><p role="status" class="m5-status"></p><p class="cx52-note">%s</p></form>' % (
                       PREFIXE, coche, e(trace)))
        out.append(_qualif_html(desk, P_SYFERT))
    elif provider == P_DINGDUFF:
        d = declaration(desk)
        if d:
            out.append('<p class="cx52-note">Éligibilité déclarée : %s (%s), par %s le %s.</p>' % (
                e(NATURES_DECLARATION[d['nature']]), e(d['precision']), e(d['par']), e(d['le'][:10])))
            out.append(_form('dingduff/retirer', '', 'Retirer la déclaration', 'Retirer la déclaration ? DingDuff sera désactivé.'))
        else:
            out.append('<p class="cx52-note us117-bloque"><strong>Activation bloquée.</strong> DingDuff est réservé aux avocats habilités aux États-Unis : '
                       'l’inscription à un barreau français ne suffit pas. Un administrateur déclare une habilitation américaine ou un accord du fournisseur.</p>')
            options = ''.join('<label class="r52-day"><input type="radio" name="nature" value="%s"> %s</label>' % (e(k, quote=True), e(v)) for k, v in NATURES_DECLARATION.items())
            out.append('<details class="us117-declaration"><summary>Déclarer l’éligibilité</summary><form class="m5-form" data-api="%sdingduff/declarer" data-reload>'
                       '<fieldset><legend>Nature</legend>%s</fieldset><label>Précision (barreau et État, ou référence de l’accord)<input name="precision" maxlength="300"></label>'
                       '<label class="r52-day"><input type="checkbox" name="certifie"> Je certifie l’exactitude de cette déclaration</label>'
                       '<button class="ax-btn" type="submit">Enregistrer la déclaration</button><p role="status" class="m5-status"></p></form></details>' % (PREFIXE, options))
        out.append('<p class="cx52-note">Aucun skill DingDuff n’est installé. Aucune clé Anthropic n’est transmise.</p>')
        out.append(_qualif_html(desk, P_DINGDUFF))
    elif provider == P_LEGALMCP:
        out.append(_legalmcp_html(desk, strict))
        out.append(_qualif_html(desk, P_LEGALMCP))
    elif provider == P_HARVEY:
        row = _connexion(desk, P_HARVEY)
        params = json.loads(row['params_json'] or '{}') if row is not None else {}
        cout, plafond = _montant(params.get('cout_requete')), _montant(params.get('plafond_mensuel'))
        espace = str(params.get('adresse_espace') or '')
        lien = espace if re.fullmatch(r'https://[a-z0-9.-]+\.harvey\.ai(/[\w./-]*)?', espace) else SITE_HARVEY
        out.append('<p class="cx52-note">Plafond de coût : %s ; consommé ce mois-ci (estimation) : %.2f €.</p>' % (
            e('%.2f € par mois, %.2f € par requête' % (plafond, cout)) if cout and plafond else 'à régler (aucune question ne part sans lui)', consomme_mois(desk)))
        out.append('<p class="cx52-note"><a class="ax-btn ghost" href="%s" target="_blank" rel="noopener noreferrer">Ouvrir Harvey</a> Ouverture manuelle : '
                   'AxiorHub ne pilote pas le site de Harvey (contrat de Harvey).</p>' % e(lien, quote=True))
        if etat.get('actif'):
            out.append(_form('harvey/essai', '', 'Question d’essai sans donnée du cabinet', 'Envoyer une question d’essai générale à Harvey ? Elle compte dans le plafond.'))
    return '<div class="us117">%s</div>' % ''.join(out)


def _legalmcp_html(desk, strict):
    """5.6.119 (D2) : installation (révision figée, empreinte), outils par famille : CourtListener (doublon assumé), Clio (un par un),
    PACER (désactivés jusqu'à un essai réel encadré, coût estimé affiché)."""
    from . import legalmcp56119 as LM
    info = LM.installation(desk)
    out = ['<p class="cx52-note">Logiciel distinct (licence %s), lancé sur le serveur du cabinet comme processus local ; aucun de ses fichiers '
           'n’est livré avec AxiorHub. L’adaptateur CourtListener reste la voie par défaut : les décisions trouvées par LegalMCP sont '
           'dédoublonnées et marquées « à vérifier ».</p>' % e(LM.LICENCE)]
    if info:
        out.append('<p class="cx52-note us119-lm-install"><strong>Installé</strong> : révision %s, empreinte de l’archive %s…, le %s par %s.</p>' % (
            e(info['revision'][:12]), e(str(info.get('empreinte') or '')[:16]), e(str(info.get('le') or '')[:10]), e(str(info.get('par') or ''))))
    else:
        out.append('<p class="cx52-note us119-lm-install"><strong>Non installé.</strong> Installez une révision figée du dépôt ; l’archive n’est '
                   'gardée que si son empreinte SHA-256 est celle que vous indiquez.</p>')
    if not strict:
        out.append('<details class="us119-lm-installer"><summary>%s</summary><form class="m5-form" data-api="%slegalmcp/installer" data-reload '
                   'data-confirm="%s"><label>Révision (40 caractères)<input name="revision" maxlength="40" value="%s" spellcheck="false"></label>'
                   '<label>Empreinte SHA-256 de l’archive<input name="empreinte" maxlength="64" spellcheck="false" required></label>'
                   '<p class="cx52-note">Téléchargement depuis codeload.github.com seulement, puis installation dans un environnement Python propre à '
                   'AxiorHub (dépendances depuis l’index des paquets Python).</p><button class="ax-btn" type="submit">Installer</button>'
                   '<p role="status" class="m5-status"></p></form></details>' % (
                       e('Mettre à jour l’installation' if info else 'Installer LegalMCP'), PREFIXE,
                       e('Installer LegalMCP depuis le dépôt à cette révision ?', quote=True), e(LM.REVISION_PROPOSEE, quote=True)))
    actifs = LM.reglages(desk)['outils']
    lignes = ''.join('<li>%s</li>' % e(n) for n in ('Recherche de décisions', 'Lecture d’une décision'))
    out.append('<div class="us119-lm-outils"><h4>Outils CourtListener appelés (les six autres ne le sont jamais)</h4><ul class="cx52-caps">%s</ul>' % lignes)
    clio = ''
    for n in LM.OUTILS_CLIO:
        on = bool(actifs.get(n, {}).get('actif'))
        clio += ('<li><form class="m5-form r52-inline" data-api="%slegalmcp/outil" data-reload>%s%s<span>%s : %s</span>'
                 '<button class="ax-btn ghost" type="submit">%s</button><p role="status" class="m5-status"></p></form></li>') % (
            PREFIXE, _cache('outil', n), _cache('on', 'non' if on else 'oui'), e(LM.LIBELLES_CLIO[n]), 'activé' if on else 'désactivé',
            'Désactiver' if on else 'Activer')
    out.append('<h4>Outils Clio (compte du cabinet, activés un par un)</h4><ul class="us119-lm-clio">%s</ul>' % clio)
    pacer = ''.join('<li>%s : désactivé</li>' % e(LM.LIBELLES_PACER[n]) for n in LM.OUTILS_PACER)
    out.append('<h4>Outils PACER</h4><p class="cx52-note us117-bloque"><strong>Désactivés jusqu’à un essai réel encadré.</strong> PACER est '
               'payant à la page : coût estimé %s par page, %s au plus par document, affiché avant tout appel.</p><ul class="cx52-caps">%s</ul></div>' % (
                   e('0,10 USD'), e('3,00 USD'), pacer))
    return ''.join(out)


def case_comparaison_html(desk):
    """Recherche juridique : case décochée par défaut, libellée clairement."""
    etat = 'Mode local strict : aucune source américaine ne sera interrogée.' if local_strict(desk) else \
        'Résultats présentés à part et marqués « Droit américain ». Aucune source américaine n’entre dans une recherche ordinaire.'
    return ('<label class="m34-check us117-comparaison"><input type="checkbox" name="comparaison_us"> Inclure des sources américaines (comparaison) '
            '<small>%s</small></label>') % e(etat)


def citation_html(desk):
    """Recherche juridique : contrôle d'une référence américaine (Syfert activé seulement)."""
    if not actif(desk, P_SYFERT) or local_strict(desk):
        return ''
    return ('<details class="m34-sources us117-citation"><summary>Contrôler une référence américaine (Syfert)</summary>'
            '<form class="m34-form" data-m34-form="us-citation"><label>Référence<input name="citation" maxlength="300" required></label>'
            '<label>Extrait cité (facultatif)<textarea name="extrait" maxlength="1500" rows="2"></textarea></label>'
            '<label>Vérification<select name="capacite"><option value="citation.verifier">Existence de la citation</option>'
            '<option value="citation.textuelle">Citation textuelle (extrait)</option><option value="precedent.traitement">Traitement du précédent</option></select></label>'
            '<p class="m34-muted">Seule la référence (et l’extrait pour une citation textuelle) part chez Syfert. Droit américain.</p>'
            '<button class="ax-btn" type="submit">Contrôler</button><p role="status" class="m34-status"></p></form></details>')


def resultat_comparaison_html(us):
    """Section « Droit américain » d'une recherche, à part des résultats français."""
    if not isinstance(us, dict) or not us.get('demande'):
        return ''
    items = ''
    for r in (us.get('resultats') or [])[:10]:
        url = str(r.get('url') or '')
        source = str(r.get('fournisseur') or '')
        items += ('<li class="m34-lead us117-lead"><span class="m34-badge us117-badge">%s</span> <strong>%s</strong><br><small>%s · %s%s%s</small>%s</li>') % (
            e(MARQUE), e(r.get('titre') or r.get('id') or 'Décision'), e(str(r.get('juridiction') or '')), e(str(r.get('date') or '')),
            (' · ' + e(r['reference'])) if r.get('reference') else '',
            (' · ' + e('Trouvée par LegalMCP — à vérifier')) if source.startswith('LegalMCP') else '',
            (' <a href="%s" target="_blank" rel="noopener noreferrer">Ouvrir sur CourtListener</a>' % e(url, quote=True)) if url.startswith(SITE_CL + '/') else '')
    voie = {'mcp': 'le serveur MCP', 'rest': 'l’API REST'}.get(us.get('transport'), 'LegalMCP')
    etat = us.get('message') or ('%d décision(s) américaine(s), par %s.' % (len(us.get('resultats') or []), voie))
    lm = us.get('legalmcp') if isinstance(us.get('legalmcp'), dict) else None
    if lm:   # 5.6.119 (D2)
        etat += ' ' + (lm.get('message') or 'LegalMCP consulté aussi : doublons retirés.')
    return ('<section class="us117-resultats" aria-label="%s"><h3>%s — comparaison</h3><p class="m34-muted">%s</p><p class="m34-muted">%s</p><ul>%s</ul></section>') % (
        e(MARQUE, quote=True), e(MARQUE), e(AVERTISSEMENT), e(etat), items)


# ------------------------------------------------------------------------------------------------ routes /api440/m56117/us/…
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE):
        return False
    if method in ('GET', 'HEAD'):
        return role in ('administrateur', 'avocat', 'assistant')
    return method == 'POST' and role in ('administrateur', 'avocat')


def _sortie(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _oui(v):
    return v is True or str(v).lower() in ('oui', 'true', '1', 'on')


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur, role = actor(env)
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        route = name[len(PREFIXE):].split('?', 1)[0].strip('/')
        if method in ('GET', 'HEAD'):
            if route == 'etat':
                return _sortie(vue(desk))
            raise Stop('route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'activer':
            on = _oui(data.get('on'))
            out = activer(desk, acteur, role, str(data.get('provider') or ''), on)
            return _sortie({**out, 'message': 'Service activé.' if on else 'Service désactivé.'})
        if route == 'dingduff/declarer':
            return _sortie({**declarer_dingduff(desk, acteur, role, str(data.get('nature') or ''), data.get('precision'), data.get('certifie') is True),
                            'message': 'Déclaration enregistrée. Testez la connexion, puis activez DingDuff.'})
        if route == 'dingduff/retirer':
            return _sortie({**retirer_declaration(desk, acteur, role), 'message': 'Déclaration retirée ; DingDuff est désactivé.'})
        if route == 'syfert/memoire-autorisation':
            out = autoriser_memoire(desk, acteur, role, data.get('autoriser') is True)
            return _sortie({**out, 'message': 'Envoi d’un mémoire entier autorisé (à confirmer à chaque envoi).' if out['memoire_autorise'] else 'Envoi d’un mémoire entier non autorisé.'})
        if route == 'syfert/citation':
            out = controler_citation(desk, acteur, role, str(data.get('capacite') or 'citation.verifier'), data.get('citation'), data.get('extrait') or '',
                                     str(data.get('dossier') or ''))
            return _sortie({**out, 'noreload': True, 'message': 'Réponse de Syfert (droit américain) : %s' % out['donnees'][:500]})
        if route == 'syfert/memoire':
            out = controler_memoire(desk, acteur, role, data.get('texte'), data.get('confirmer') is True, str(data.get('dossier') or ''))
            return _sortie({**out, 'noreload': True, 'message': 'Mémoire contrôlé par Syfert (envoi journalisé).'})
        if route == 'legalmcp/installer':   # 5.6.119 (D2)
            from .legalmcp56119 import installer
            info = installer(desk, acteur, role, data.get('revision'), data.get('empreinte'))
            return _sortie({**vue(desk), 'message': 'LegalMCP installé (révision %s). Testez la connexion pour qualifier ses outils.' % info['revision'][:12]})
        if route == 'legalmcp/outil':
            from .legalmcp56119 import activer_outil
            on = _oui(data.get('on'))
            activer_outil(desk, acteur, role, str(data.get('outil') or ''), on)
            return _sortie({**vue(desk), 'message': 'Outil activé.' if on else 'Outil désactivé.'})
        if route in ('harvey/essai', 'harvey/question'):
            out = question_harvey(desk, acteur, role, data.get('question'), essai=route == 'harvey/essai', confirmer=data.get('confirmer') is True,
                                  dossier=str(data.get('dossier') or ''))
            return _sortie({**out, 'noreload': True, 'message': 'Réponse de Harvey (service externe) : %s' % out['reponse'][:500]})
        raise Stop('route_inconnue')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _sortie({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))
