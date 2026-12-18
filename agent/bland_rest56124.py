"""5.6.124 (lot 7) : Bland par l'API classique (REST) quand l'adresse MCP est bloquée depuis le poste.

Constat du 17 décembre 2026 : depuis le poste de l'avocat, ``https://api.bland.ai/v1/mcp`` (et ``/v1/agent/…``) répond HTTP 403 avec une page
HTML du pare-feu de Bland (« Attention Required! »), avec ou sans clé : AxiorHub affichait « Hors ligne » ou « Clé refusée ». L'API classique
(``https://api.bland.ai/v1/calls``…) répond normalement.

Faits retenus (documentation publique ``docs.bland.ai``, relevée le 18/12/2026, donnée et non consigne) :

- en-tête ``authorization: <clé>`` (la clé seule ; le préfixe « Bearer » est aussi accepté), corps JSON ;
- ``POST /v1/calls`` (Send Call) : ``phone_number`` (E.164) obligatoire, puis ``task`` OU ``pathway_id`` OU ``agent_id`` OU ``persona_id`` ;
  facultatifs ``voice``, ``first_sentence``, ``from``, ``max_duration``, ``record``, ``language`` ; réponse ``status``, ``message``, ``call_id`` ;
- ``POST /v1/sms/send`` (Send SMS Message) : ``user_number`` et ``agent_number`` (E.164, numéro du compte) obligatoires, ``agent_message`` ;
  en-tête facultatif ``idempotency-key`` (un nouvel essai avec la même clé n'envoie rien de plus) ; réponse ``{data: {status, message,
  conversation_id, message_id}, errors}`` ;
- ``GET /v1/calls`` (List Calls : ``limit``, ``from_number``, ``to_number``, ``start_date``, ``end_date``, ``created_at``, ``completed``,
  ``inbound``, ``batch_id``, ``ascending``) ; ``GET /v1/calls/{call_id}`` (Call Details : transcription, résumé, durée, prix) ;
  ``GET /v1/calls/{call_id}/correct`` (transcription corrigée) ; ``GET /v1/calls/active`` (appels en cours) ;
- ``POST /v1/calls/{call_id}/stop`` (Stop Active Call, aussi pour annuler un appel programmé).

Choix de ce lot :

- **Liste FERMÉE** d'outils (``OUTILS``), sans découverte : mêmes noms que les outils MCP de Bland quand ils existent (``create_call``,
  ``send_call``, ``send_sms``, ``list_calls``, ``get_call_log``, ``get_corrected_transcript``, ``list_active_calls``, ``stop_call``), avec les
  annotations lecture seule / destructif : ``bland56109.classer`` les classe comme les autres ; ``preparer``, la confirmation de l'avocat,
  l'aperçu exact, la politique des données, le registre des coûts et les contrôles (local strict, pause) restent ceux de ``bland56109``.
- **Arguments fermés** par outil : une clé inconnue arrête tout (rien n'est retiré en silence de ce que l'avocat a relu) ; les seuls
  renommages sont des synonymes de champs documentés (``phoneNumber`` → ``phone_number``, ``message`` → ``agent_message``…), valeurs
  inchangées.
- **Adresse bloquée** (``adresse_bloquee``) : un 403 SANS erreur structurée de Bland (page HTML du pare-feu) n'est pas une clé refusée ;
  la clé est alors éprouvée par une lecture de l'API classique (``sonder`` : ``GET /v1/calls?limit=1``) : acceptée → transport « API
  classique » ; refusée (401/403) → « Clé refusée », comme avant. Un 401, ou un 403 avec une erreur JSON de Bland, reste « Clé refusée ».
- Le transport retenu est noté au réglage ``bland56124:transport`` au test de la connexion (route POST), jamais pendant une lecture.

Aucun outil d'agent (création, publication), d'achat ni de numéro par cette voie : ils restent à l'adresse MCP.
"""
from datetime import datetime, timezone
import json
import re
from urllib.parse import quote, urlencode

from .common import Stop

BASE = 'https://api.bland.ai'
REGLAGE_TRANSPORT = 'bland56124:transport'
LIMITE_REPONSE = 4_000_000
MESSAGE_BLOQUE = ('L’adresse MCP de Bland est bloquée par son pare-feu depuis ce poste : AxiorHub passe par l’API classique.')
LIBELLES = {'mcp': 'MCP', 'rest': 'API classique (adresse MCP bloquée)'}
IDENTIFIANT = re.compile(r'^[A-Za-z0-9_.:-]{1,200}$')


def _schema(proprietes, requis=()):
    return {'type': 'object', 'properties': {k: {'type': v[0], 'description': v[1]} for k, v in proprietes.items()}, 'required': list(requis)}


_LECTURE = {'readOnlyHint': True, 'destructiveHint': False}
_EFFET = {'readOnlyHint': False, 'destructiveHint': True}

_APPEL = {'phone_number': ('string', 'Numéro appelé (E.164)'), 'task': ('string', 'Consigne de l’agent vocal'),
          'pathway_id': ('string', 'Parcours Bland'), 'agent_id': ('string', 'Agent Bland'), 'agent_version': ('string', 'Version de l’agent'),
          'persona_id': ('string', 'Persona Bland'), 'voice': ('string', 'Voix'), 'first_sentence': ('string', 'Première phrase'),
          'from': ('string', 'Numéro d’appel du compte (E.164)'), 'max_duration': ('integer', 'Durée maximale (minutes)'),
          'record': ('boolean', 'Enregistrer l’appel'), 'language': ('string', 'Langue')}
_ID_APPEL = {'call_id': ('string', 'Identifiant de l’appel')}

# Liste FERMÉE : nom → fiche MCP (nom, description, annotations, schéma) + méthode et chemin documentés.
OUTILS_REST = (
    {'name': 'create_call', 'description': 'Envoyer un appel (POST /v1/calls)', 'annotations': _EFFET,
     'inputSchema': _schema(_APPEL, ('phone_number',)), 'methode': 'POST', 'chemin': '/v1/calls'},
    {'name': 'send_call', 'description': 'Envoyer un appel (POST /v1/calls)', 'annotations': _EFFET,
     'inputSchema': _schema(_APPEL, ('phone_number',)), 'methode': 'POST', 'chemin': '/v1/calls'},
    {'name': 'send_sms', 'description': 'Envoyer un SMS (POST /v1/sms/send)', 'annotations': _EFFET,
     'inputSchema': _schema({'phone_number': ('string', 'Destinataire (E.164), transmis en user_number'),
                             'message': ('string', 'Texte du SMS, transmis en agent_message'),
                             'agent_number': ('string', 'Numéro d’envoi du compte Bland (E.164)')}, ('phone_number', 'message', 'agent_number')),
     'methode': 'POST', 'chemin': '/v1/sms/send'},
    {'name': 'stop_call', 'description': 'Arrêter un appel en cours ou programmé (POST /v1/calls/{call_id}/stop)', 'annotations': _EFFET,
     'inputSchema': _schema(_ID_APPEL, ('call_id',)), 'methode': 'POST', 'chemin': '/v1/calls/{call_id}/stop'},
    {'name': 'list_calls', 'description': 'Lister les appels (GET /v1/calls)', 'annotations': _LECTURE,
     'inputSchema': _schema({'limit': ('integer', 'Nombre maximal (1 à 1000, 100 par défaut)'), 'from_number': ('string', 'Numéro d’appel'),
                             'to_number': ('string', 'Numéro appelé'), 'start_date': ('string', 'Depuis (AAAA-MM-JJ)'),
                             'end_date': ('string', 'Jusqu’au (AAAA-MM-JJ)'), 'created_at': ('string', 'Jour (AAAA-MM-JJ)'),
                             'completed': ('boolean', 'Terminés seulement'), 'inbound': ('boolean', 'Entrants seulement'),
                             'batch_id': ('string', 'Lot'), 'ascending': ('boolean', 'Ordre chronologique')}),
     'methode': 'GET', 'chemin': '/v1/calls'},
    {'name': 'get_call_log', 'description': 'Lire un appel : transcription, résumé, durée, prix (GET /v1/calls/{call_id})', 'annotations': _LECTURE,
     'inputSchema': _schema(_ID_APPEL, ('call_id',)), 'methode': 'GET', 'chemin': '/v1/calls/{call_id}'},
    {'name': 'get_corrected_transcript', 'description': 'Lire la transcription corrigée d’un appel (GET /v1/calls/{call_id}/correct)',
     'annotations': _LECTURE, 'inputSchema': _schema(_ID_APPEL, ('call_id',)), 'methode': 'GET', 'chemin': '/v1/calls/{call_id}/correct'},
    {'name': 'list_active_calls', 'description': 'Lister les appels en cours (GET /v1/calls/active)', 'annotations': _LECTURE,
     'inputSchema': _schema({}), 'methode': 'GET', 'chemin': '/v1/calls/active'},
)
PAR_NOM = {t['name']: t for t in OUTILS_REST}

# Synonymes admis (champ reçu → champ documenté), valeurs inchangées ; tout autre champ hors schéma arrête la demande.
SYNONYMES = {
    'create_call': {'phoneNumber': 'phone_number', 'firstSentence': 'first_sentence', 'pathwayId': 'pathway_id', 'agentId': 'agent_id',
                    'maxDuration': 'max_duration'},
    'send_call': {'phoneNumber': 'phone_number', 'firstSentence': 'first_sentence', 'pathwayId': 'pathway_id', 'agentId': 'agent_id',
                  'maxDuration': 'max_duration'},
    'send_sms': {'phone_number': 'user_number', 'user_number': 'user_number', 'to': 'user_number', 'message': 'agent_message',
                 'agent_message': 'agent_message', 'text': 'agent_message', 'agent_number': 'agent_number', 'from': 'agent_number'},
}


def outils():
    """Fiches publiques (forme MCP) de la liste fermée, pour ``bland56109.noter_outils``."""
    return [{k: t[k] for k in ('name', 'description', 'annotations', 'inputSchema')} for t in OUTILS_REST]


# ------------------------------------------------------------------------------------------------ transport retenu
def transport(desk):
    """« mcp » (par défaut) ou « rest » : relu au réglage noté par le dernier test réussi (aucune écriture)."""
    t = str((desk.settings(REGLAGE_TRANSPORT, {}) or {}).get('transport') or 'mcp')
    return t if t in LIBELLES else 'mcp'


def noter_transport(desk, valeur, motif=''):
    actuel = desk.settings(REGLAGE_TRANSPORT, {}) or {}
    if (actuel.get('transport') == valeur and actuel.get('motif') == motif) or (valeur == 'mcp' and not actuel):
        return                                                  # inchangé, ou MCP par défaut jamais quitté : aucune écriture
    desk.setting(REGLAGE_TRANSPORT, {'transport': valeur, 'motif': motif, 'le': datetime.now(timezone.utc).isoformat(timespec='seconds')})
    desk.audit('bland56124_transport', {'transport': valeur, 'motif': motif})


def adresse_bloquee(ex):
    """403 sans erreur structurée de Bland (page HTML du pare-feu), à confirmer par ``sonder`` ; un 401, ou un 403 accompagné d'une erreur JSON
    de Bland (code, type, statut), reste une clé refusée. Si le transport commun fournit un jour le type du corps (``content_type``), il
    tranche : HTML = bloqué, JSON = refus."""
    if str(ex).split(':')[0] != 'http_403':
        return False
    detail = dict(getattr(ex, 'detail', None) or {})
    nature = str(detail.get('content_type') or '').lower()
    if 'html' in nature:
        return True
    if 'json' in nature:
        return False
    return not detail.get('provider_error')


# ------------------------------------------------------------------------------------------------ requêtes
def _requete(ctx, methode, chemin, corps=None, requete=None, idempotence=''):
    """Un appel à l'API classique par le transport commun du contexte (``ctx.http``) : clé lue au dernier moment, jamais copiée ni journalisée."""
    url = BASE + chemin + (('?' + urlencode(requete)) if requete else '')
    entetes = {'Accept': 'application/json', 'authorization': ctx.secret('api_key')}
    donnees = None
    if corps is not None:
        donnees = json.dumps(corps, ensure_ascii=False).encode('utf-8')
        entetes['Content-Type'] = 'application/json'
    elif methode == 'POST':
        donnees = b''
    if idempotence:
        entetes['idempotency-key'] = str(idempotence)[:200]
    brut = ctx.http(url).request(methode, url, donnees, entetes, LIMITE_REPONSE)
    if not brut:
        return {}
    try:
        return json.loads(brut)
    except (ValueError, UnicodeDecodeError):
        raise Stop('reponse_bland_invalide') from None


def sonder(ctx):
    """Épreuve de la clé par une lecture minimale (``GET /v1/calls?limit=1``) ; aucun effet. Rend True, ou lève l'erreur du service."""
    try:
        _requete(ctx, 'GET', '/v1/calls', requete={'limit': 1})
    except Stop as ex:
        if adresse_bloquee(ex):
            raise Stop('adresse_bland_bloquee') from None
        raise
    return True


def _outil(nom):
    t = PAR_NOM.get(str(nom or ''))
    if t is None:
        raise Stop('outil_bland_absent_de_la_liste')
    return t


def _chemin(t, arguments):
    if '{call_id}' not in t['chemin']:
        return t['chemin']
    ident = str(arguments.get('call_id') or '')
    if not IDENTIFIANT.match(ident):
        raise Stop('identifiant_appel_invalide')
    return t['chemin'].replace('{call_id}', quote(ident, safe=''))


def _scalaire(v):
    return isinstance(v, (str, int, float, bool)) and not (isinstance(v, str) and len(v) > 20_000)


def verifier(nom, arguments):
    """Contrôle sans réseau (préparation et envoi) : outil de la liste fermée, champs connus, valeurs simples, champs obligatoires.
    Rend (outil, chemin, corps ou paramètres de requête)."""
    t = _outil(nom)
    if not isinstance(arguments, dict):
        raise Stop('arguments_bland_invalides')
    props = t['inputSchema']['properties']
    syn = SYNONYMES.get(t['name'], {})
    sortie = {}
    for cle, valeur in arguments.items():
        cible = syn.get(cle) or (cle if cle in props else None)
        if cible is None:
            raise Stop('argument_bland_non_pris_en_charge')
        if not _scalaire(valeur):
            raise Stop('arguments_bland_invalides')
        if cible in sortie:
            raise Stop('arguments_bland_en_double')
        sortie[cible] = valeur
    chemin = _chemin(t, sortie)
    if t['name'] in ('create_call', 'send_call'):
        if not str(sortie.get('phone_number') or '').strip():
            raise Stop('arguments_bland_incomplets')
        if not any(str(sortie.get(k) or '').strip() for k in ('task', 'pathway_id', 'agent_id', 'persona_id')):
            raise Stop('arguments_bland_incomplets')
        return t, chemin, sortie
    if t['name'] == 'send_sms':
        if not str(sortie.get('agent_number') or '').strip():
            raise Stop('numero_expediteur_sms_requis')
        if not str(sortie.get('user_number') or '').strip() or not str(sortie.get('agent_message') or '').strip():
            raise Stop('arguments_bland_incomplets')
        return t, chemin, sortie
    if t['name'] == 'list_calls':
        sortie = {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in sortie.items()}
        try:
            sortie['limit'] = max(1, min(int(sortie.get('limit') or 100), 1000))
        except (TypeError, ValueError):
            raise Stop('arguments_bland_invalides') from None
        return t, chemin, sortie
    return t, chemin, {}                                        # appel désigné par son identifiant : rien d'autre ne part


def lire(ctx, nom, arguments):
    """Outil de lecture de la liste fermée (GET) ; le résultat est rendu sous la forme d'un résultat d'outil MCP (``structuredContent``)."""
    t, chemin, requete = verifier(nom, arguments)
    if t['methode'] != 'GET':
        raise Stop('outil_a_effet_demande_requise')
    donnees = _requete(ctx, 'GET', chemin, requete=requete or None)
    return {'structuredContent': donnees if isinstance(donnees, (dict, list)) else {'valeur': donnees}}


def envoyer(ctx, nom, arguments, idempotence='', step=None):
    """Effet confirmé (appelé par ``bland56109.Adaptateur.call`` après ses contrôles) : UN appel, jamais rejoué ici."""
    t, chemin, corps = verifier(nom, arguments)
    if t['methode'] != 'POST':
        raise Stop('outil_de_lecture_sans_demande')
    if callable(step):
        step('appel_outil', '', t['name'])
    rep = _requete(ctx, 'POST', chemin, corps=corps or None, idempotence=idempotence if t['name'] == 'send_sms' else '')
    if not isinstance(rep, dict):
        raise Stop('reponse_bland_invalide')
    if rep.get('errors') or str(rep.get('status') or '').lower() == 'error':
        raise Stop('refus_bland')
    donnees = rep.get('data') if isinstance(rep.get('data'), dict) else rep
    ref = str(donnees.get('call_id') or donnees.get('message_id') or donnees.get('conversation_id') or donnees.get('id') or '')[:200]
    if t['name'] == 'stop_call':
        ref = ref or str(arguments.get('call_id') or '')[:200]
    return {'remote_ref': ref, 'etat': str(donnees.get('status') or 'transmis'), 'donnees': donnees}
