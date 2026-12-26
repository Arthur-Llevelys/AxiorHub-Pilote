"""5.6.119 (lot E) : forcer l'IA, les compétences ou les connecteurs depuis la zone d'instruction.

Demande de l'avocat (2026-12-07) : l'utilisateur peut, s'il le souhaite, imposer pour sa demande un modèle d'IA, une ou deux compétences et
un ou plusieurs connecteurs parmi ceux DÉJÀ activés dans le logiciel. Par défaut rien ne change : le Pilote choisit seul.

Règles tenues ici :
- **liste des choix permis calculée côté serveur** (``options``), sans appel externe : seulement les connexions et modèles que
  ``choix_modele56109.verifier_autorise`` et ``verifier_modele`` acceptent pour ce dossier (la liste des modèles d'Ollama est relue sur le
  moteur LOCAL du cabinet, gardée 30 s) ; seulement les compétences activées, approuvées et visibles pour ce compte ; seulement les
  connecteurs que ``selection_sources5697`` retient (actifs, groupes activés, et en mode local strict les seuls outils ``local``) ;
- **contrôle à l'envoi** (``valider``, appelé par ``missions567.create`` avant toute écriture) : un choix non permis est REFUSÉ avec un
  message lisible (table ``MESSAGES``), jamais ignoré en silence. Forcer ne contourne jamais la confidentialité (dossier confidentiel ou
  exclu des envois externes, correspondance entre avocats), le mode local strict ni la lecture seule (décision 9) ;
- **le modèle forcé ne remplace pas le modèle de contrôle** (décision 8) : ``config_forcee`` ne s'applique qu'aux fonctions de rédaction,
  d'analyse et de réponse ; jamais au contrôle (relecture), au navigateur supervisé, au tri, aux embeddings ni à la transcription ;
- **aucun repli** : la configuration rendue ne porte ni secours, ni hybride, ni routeur, ni repli budgétaire ; un modèle forcé qui ne répond
  pas met la mission en attente (« Le modèle forcé ne répond pas »), avec « Réessayer » et « Revenir au choix automatique » ;
- **deux portées** (décision 10) : « Pour cette demande » (défaut) et « Pour toute la conversation » (gardée par le navigateur avec le fil,
  jamais enregistrée comme réglage du cabinet) ;
- **réglage de l'administrateur** ``assistant.forcages`` : ``tous`` (défaut, décision 9), ``avocats`` ou ``aucun`` ;
- **stockage** : table compagne ``missions_forcages56119`` (migration additive), lue par ``au_travail`` pour chaque travail de la mission : une
  reprise garde exactement les mêmes choix, sauf « Revenir au choix automatique », demandé expressément et audité.
"""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from html import escape as e
import json
import re
import sqlite3
import threading
import time

from .common import Stop

# 5.6.119 (lot E) : choix imposés par l'utilisateur pour une mission (modèle, compétences, connecteurs) : trace de gouvernance exportée
EXPORT = (('gouvernance', 'choix_imposes_des_missions', 'missions_forcages56119', 'desk.sqlite3', None),)
EXPORT_EXCLUES = ()

MESSAGES = {
    'forcage_modele_non_permis': 'Ce modèle n’est pas permis pour ce dossier (règles de confidentialité du cabinet).',
    'forcage_modele_absent': 'Ce modèle n’est plus disponible : choisissez-en un autre ou revenez au choix automatique.',
    'forcage_competence_refusee': 'Cette compétence ne peut pas être imposée : elle est désactivée, non approuvée ou non admise pour votre compte.',
    'forcage_trop_de_competences': 'Deux compétences au plus pour une demande.',
    'forcage_connecteur_refuse': 'Ce connecteur ne peut pas être imposé : il est désactivé, non relu, passe par le réseau en mode local strict, '
                                 'ou le réglage « lecture seule » de l’administrateur l’écarte.',
    'forcages_desactives': 'L’administrateur a désactivé le choix forcé de l’IA, des compétences et des connecteurs.',
    'forcages_reserves_avocats': 'Le choix forcé de l’IA, des compétences et des connecteurs est réservé aux avocats et à l’administrateur '
                                 '(réglage du cabinet).',
    'forcages_invalides': 'Choix forcés illisibles : rechargez la page puis recommencez.',
    'forcage_portee_invalide': 'Portée du choix inconnue : « Pour cette demande » ou « Pour toute la conversation ».',
    'forcages_non_applicables': 'Les choix forcés ne s’appliquent pas aux missions complexes ni à la facturation : revenez au choix automatique '
                                'pour cette demande.',
    'forcage_modele_sans_reponse': 'Le modèle forcé ne répond pas. Aucun autre modèle n’a été utilisé : réessayez ou revenez au choix automatique.',
    'forcage_mission_sans_choix': 'Cette mission n’a aucun choix forcé.',
    'forcage_reglage_invalide': 'Réglage inconnu : « tous », « avocats » ou « aucun ».',
}

REGLAGES = {'tous': 'Tous les utilisateurs', 'avocats': 'Avocats et administrateur', 'aucun': 'Personne'}
REGLAGE_DEFAUT = 'tous'                    # décision 9 de l'avocat (2026-12-07)
ROLES_AVOCATS = ('administrateur', 'avocat')
PORTEES = {'demande': 'Pour cette demande', 'conversation': 'Pour toute la conversation'}
PORTEE_DEFAUT = 'demande'                  # décision 10
MAX_CONNECTEURS = 12
# Fonctions de rédaction, d'analyse et de réponse ; jamais « control » (relecture indépendante, décision 8), « browser_navigation »
# (navigateur supervisé, verrou propre), « mail_triage » (tri) ; les embeddings et la transcription ne passent pas par ``routed_config``.
FONCTIONS = frozenset(('assistant', 'voice_conversation', 'mail_drafting', 'legal_analysis', 'hearing', 'document_drafting',
                       'attachment_review', 'roundcube', 'complex', 'fast'))
# Codes d'un modèle qui ne répond pas (aucune réponse exploitable) : la mission passe en attente, jamais un autre modèle.
SANS_REPONSE = frozenset(('moteur_ollama_injoignable', 'fournisseur_ia_injoignable', 'generation_ia_delai_depasse', 'connexion_http_indisponible',
                          'delai_http_depasse', 'modele_ollama_absent', 'modele_ou_route_fournisseur_absent', 'quota_fournisseur_depasse',
                          'credit_fournisseur_epuise'))
LIBELLES_TYPES = {'ollama': 'Ollama', 'openai': 'OpenAI', 'mistral': 'Mistral', 'openrouter': 'OpenRouter', 'anthropic': 'Anthropic',
                  'gemini': 'Gemini', 'chatgpt': 'ChatGPT', 'openai_local': 'Moteur local'}
ORIGINE = 'choisi par l’utilisateur'
# 5.6.122 : bouton « Réfléchir » du composeur (réflexion approfondie pour cette mission : plus lent)
LIGNE_REFLEXION = 'Réflexion approfondie demandée'
EFFORTS = {'moyen': 'moyen', 'eleve': 'élevé'}   # 5.6.124 (lot 8) : « Relancer avec une autre IA »
EFFORT_FOURNISSEUR = {'moyen': 'medium', 'eleve': 'high'}   # paramètre « effort » de Claude et de ChatGPT
TYPES_EFFORT = ('anthropic', 'chatgpt')
RESERVE_REFLEXION = 4096                   # jetons de sortie ajoutés pour la réflexion du modèle (au moins le budget de la réponse)
TITRE_REFLECHIR = 'Réflexion approfondie pour une instruction complexe : plus lent'
TABLE = 'missions_forcages56119'
SCHEMA = ('CREATE TABLE IF NOT EXISTS missions_forcages56119(mission TEXT PRIMARY KEY, owner TEXT NOT NULL, forcages TEXT NOT NULL, '
          "portee TEXT NOT NULL, etat TEXT NOT NULL DEFAULT 'actif', cree TEXT NOT NULL, maj TEXT NOT NULL)")
_ID_RX = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,159}')
_PID_RX = re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')
_MISSION_RX = re.compile(r'[A-Za-z0-9_-]{8,80}')
DUREE_LISTE = 30.0                         # liste des modèles d'Ollama relue au plus toutes les 30 s (moteur local du cabinet)

_PRET = set()
_LISTES = {}
_VERROU = threading.Lock()
_etat = threading.local()                  # même mécanisme que ``politique5682.one_provider`` : ce travail, sur ce fil


def message(code):
    return MESSAGES.get(str(code).split(':')[0], 'Choix forcé refusé.')


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ================================================================================================ réglage de l'administrateur (E4)
def reglage(config):
    """``assistant.forcages`` de ``config567`` : ``tous`` (défaut), ``avocats`` ou ``aucun``."""
    brut = ((config or {}).get('assistant') or {}).get('forcages') if isinstance((config or {}).get('assistant'), dict) else None
    brut = str(brut or REGLAGE_DEFAUT).strip().lower()
    return brut if brut in REGLAGES else REGLAGE_DEFAUT


def valider_reglage(value):
    """``config567._validate`` (type ``forcages_reglage``)."""
    value = str(value or '').strip().lower()
    if value not in REGLAGES:
        raise Stop('forcage_reglage_invalide')
    return value


def refus_role(regl, role):
    """Code de refus pour ce rôle selon le réglage, ou ``''`` si le rôle peut forcer."""
    if regl == 'aucun':
        return 'forcages_desactives'
    if regl == 'avocats' and str(role or '') not in ROLES_AVOCATS:
        return 'forcages_reserves_avocats'
    return ''


# ================================================================================================ schéma (migration additive)
def ensure_schema(desk):
    try:
        from .desk import _schema_key
        cle = _schema_key(desk.c)
    except Exception:   # noqa: BLE001
        cle = None
    if cle is not None and cle in _PRET:
        return
    desk.db.execute(SCHEMA)
    if not desk.db.in_transaction:
        desk.db.commit()
    if cle is not None:
        if len(_PRET) >= 256:
            _PRET.clear()
        _PRET.add(cle)


# ================================================================================================ forme des choix envoyés
def normaliser(forcages):
    """``None`` (rien de forcé) ou ``{'modele': {connexion, modele} | None, 'competences': [...], 'connecteurs': [...], 'portee'}``.
    Une forme illisible est un refus (``forcages_invalides``), jamais « rien de forcé »."""
    if forcages in (None, '', {}):
        return None
    if not isinstance(forcages, dict):
        raise Stop('forcages_invalides')
    modele = forcages.get('modele')
    if isinstance(modele, str) and modele:
        if '|' not in modele:
            raise Stop('forcages_invalides')
        connexion, _, nom = modele.partition('|')
        modele = {'connexion': connexion, 'modele': nom}
    if modele in (None, '', {}):
        modele = None
    elif isinstance(modele, dict):
        connexion, nom = str(modele.get('connexion') or '').strip().lower(), str(modele.get('modele') or '').strip()
        if not _PID_RX.fullmatch(connexion) or not _ID_RX.fullmatch(nom):
            raise Stop('forcages_invalides')
        modele = {'connexion': connexion, 'modele': nom}
    else:
        raise Stop('forcages_invalides')

    def liste(cle, borne, rx):
        brut = forcages.get(cle) or []
        if isinstance(brut, str):
            brut = [x for x in brut.split(',') if x.strip()]
        if not isinstance(brut, (list, tuple)) or len(brut) > borne:
            raise Stop('forcages_invalides')
        out = []
        for x in brut:
            if not isinstance(x, str) or not rx.fullmatch(x.strip()):
                raise Stop('forcages_invalides')
            if x.strip() not in out:
                out.append(x.strip())
        return out
    competences = liste('competences', 20, _ID_RX)
    connecteurs = [x.lower() for x in liste('connecteurs', MAX_CONNECTEURS, _ID_RX)]
    portee = str(forcages.get('portee') or PORTEE_DEFAUT)
    if portee not in PORTEES:
        raise Stop('forcage_portee_invalide')
    reflexion = forcages.get('reflexion')   # 5.6.122 : bouton « Réfléchir » (booléen strict ; absent : rien ne change)
    reflexion = False if reflexion is None else reflexion
    if not isinstance(reflexion, bool):
        raise Stop('forcages_invalides')
    effort = forcages.get('effort')   # 5.6.124 (lot 8) : niveau d'effort de « Relancer avec une autre IA » (« eleve » : réflexion approfondie)
    if effort in (None, ''):
        effort = ''
    elif effort not in EFFORTS:
        raise Stop('forcages_invalides')
    if effort == 'eleve':
        reflexion = True
    if modele is None and not competences and not connecteurs and not reflexion and not effort:
        return None
    out = {'modele': modele, 'competences': competences, 'connecteurs': connecteurs, 'portee': portee}
    if reflexion:
        out['reflexion'] = True
    if effort:
        out['effort'] = effort
    return out


def seulement_reflexion(forcages):
    """5.6.122 : la demande ne porte que « Réfléchir » (aucun modèle, compétence ni connecteur imposé)."""
    f = forcages or {}
    return bool(f.get('reflexion')) and not f.get('modele') and not f.get('competences') and not f.get('connecteurs')


def nombre(forcages):
    f = forcages or {}
    return (1 if f.get('modele') else 0) + len(f.get('competences') or ()) + len(f.get('connecteurs') or ())


# ================================================================================================ modèles
def oublier():
    """Liste des modèles d'Ollama relue au prochain appel (tests, changement d'installation)."""
    with _VERROU:
        _LISTES.clear()


def _modeles_ollama(desk):
    """Modèles installés sur le moteur Ollama LOCAL du cabinet (``economie569.model_profile`` : adresse locale seulement), gardés 30 s ;
    ``None`` si Ollama ne répond pas (aucun modèle local proposé, jamais une liste inventée)."""
    url = str((desk.c.get('ollama') or {}).get('url') or '')
    cle = (str(desk.c.get('state_dir') or ''), url)
    with _VERROU:
        vu = _LISTES.get(cle)
        if vu and time.monotonic() - vu[0] < DUREE_LISTE:
            return vu[1]
    from .choix_modele56109 import _installes
    try:
        noms = _installes(desk)
    except Exception:   # noqa: BLE001 — moteur muet ou illisible : rien de local n'est proposé
        noms = None
    with _VERROU:
        if len(_LISTES) >= 256:
            _LISTES.clear()
        _LISTES[cle] = (time.monotonic(), noms)
    return noms


def libelle_connexion(pid, prov):
    prov = prov if isinstance(prov, dict) else {}
    ptype = str(prov.get('type') or 'ollama')
    if pid == 'ollama':
        return 'Ollama'
    if ptype == 'openai_local':
        if str(prov.get('famille') or '') == 'unsloth':
            return 'Unsloth'
        return str(prov.get('label') or prov.get('name') or 'Moteur local')[:60]
    from .pays_ia134 import avec_pays      # 5.6.134 (J134-28)
    return avec_pays(str(prov.get('label') or prov.get('name') or LIBELLES_TYPES.get(ptype) or pid.capitalize())[:60], pid, prov)


def _local_strict(config):
    try:
        from . import data_policy5689
        return data_policy5689.charger((config or {}).get('state_dir'))['mode'] == 'local_strict'
    except Exception:   # noqa: BLE001 — politique illisible : comme local strict (jamais plus large)
        return True


def dossier_confidentiel(config, matter):
    """Dossier exclu des envois externes ou réservé à des comptes (règle de ``moteur56118``) ; illisible : confidentiel."""
    if not matter:
        return False
    from .moteur56118 import dossier_confidentiel as _conf118
    return _conf118(config, matter)


def _correspondance_avocats(contexte):
    """Correspondance entre avocats visible dans la demande (texte, documents choisis, pièces jointes) : règle de ``confidentiel5664``."""
    contexte = contexte if isinstance(contexte, dict) else {}
    from .confidentiel5664 import TEXT_RX, is_confidential
    if TEXT_RX.search(str(contexte.get('instruction') or '')[:12000]):
        return True
    return any(is_confidential(str(p)) for p in list(contexte.get('selected_documents') or [])[:40])


def controler_connexion(config, pid, prov, matter='', contexte=None, purpose='assistant'):
    """La connexion ``pid`` est-elle permise pour ce dossier ? Rend ``(type, local)`` ; ``Stop`` (code de ce module) sinon."""
    from .choix_modele56109 import verifier_autorise
    from .moteur56118 import est_local, type_politique
    if not prov or not prov.get('enabled', True):
        raise Stop('forcage_modele_absent')
    try:
        ptype = verifier_autorise(config, pid, prov, purpose, choix_utilisateur=True)   # 5.6.124 : choix de l'utilisateur
    except Stop as ex:
        raise Stop('forcage_modele_absent' if str(ex) == 'choix_modele_connexion_inactive' else 'forcage_modele_non_permis') from None
    local = est_local(prov)
    if not local:
        # 5.6.124 (principe de l'avocat du 17 décembre 2026) : en mode local strict, l'IA locale reste la règle, mais l'utilisateur peut CHOISIR
        # une IA externe (avertissement, données pseudonymisées, confirmation au-dessus du niveau 2 : confidentialite56122.garde). Un dossier
        # confidentiel et une correspondance entre avocats restent locaux (garde-fous gardés par l'avocat).
        if dossier_confidentiel(config, matter) or _correspondance_avocats(contexte):
            raise Stop('forcage_modele_non_permis')
    else:
        # mode externe exclusif : ``politique5682.gate`` refuserait l'appel local ; on ne propose donc pas ce qui serait refusé ensuite
        from . import politique5682
        rule = politique5682.current(config)
        kind = type_politique(prov)
        if rule and not politique5682.is_allowed(rule, kind, 'ollama' if kind == 'ollama' else pid):
            raise Stop('forcage_modele_non_permis')
    return ptype, local


def _noms(desk, pid, prov):
    ptype = str(prov.get('type') or 'ollama')
    if pid == 'ollama' or ptype == 'ollama':
        from .choix_modele56109 import _nuage
        return [n for n in (_modeles_ollama(desk) or []) if not _nuage(n)], _modeles_ollama(desk) is not None
    if ptype == 'openai_local':
        from .moteur56118 import modeles_connus
        return list(modeles_connus(desk.c) or []), True
    from .modeles_catalogue56109 import connus
    return sorted(connus(desk.c.get('state_dir'), pid) or [], key=str.lower), True


def _qualifications(desk):
    try:
        from .qualification56118 import profils_courants
        return profils_courants(desk)
    except Exception:   # noqa: BLE001 — mesures illisibles : aucun avertissement (jamais un blocage)
        return {}


def _non_qualifie(profils, prov, model, local):
    """Avertissement (pas un blocage) : un modèle local dont la rédaction n'est pas « testée » par ``qualification56118``."""
    if not local:
        return False
    from .qualification56118 import etat_groupe
    moteur = 'moteur_local' if str(prov.get('type') or '') == 'openai_local' else 'ollama'
    d = profils.get((moteur, model)) or {}
    taches = ((d.get('profil') or {}).get('taches') or {}) if isinstance(d.get('profil'), dict) else {}
    return etat_groupe(taches, ('redaction',)) != 'teste'


def modeles(desk, matter='', contexte=None):
    """Modèles permis pour ce dossier, groupés par connexion : ``[{connexion, libelle, acces, unsloth, modeles: [{modele, libelle,
    non_qualifie}]}]`` et notes lisibles (Ollama muet). Aucun appel externe."""
    from .ai_gateway import provider_registry
    registry = provider_registry(desk.c)
    groupes, notes = [], []
    profils = _qualifications(desk)
    for pid, prov in sorted(registry.items(), key=lambda kv: (kv[0] != 'ollama', kv[0])):
        if not prov.get('enabled', True):
            continue
        try:
            ptype, local = controler_connexion(desk.c, pid, prov, matter, contexte)
        except Stop:
            continue
        noms, lisible = _noms(desk, pid, prov)
        if not lisible:
            notes.append('Ollama ne répond pas : les modèles locaux ne peuvent pas être proposés pour le moment.')
            continue
        lib = libelle_connexion(pid, prov)
        lignes = [{'modele': n, 'libelle': '%s | %s' % (lib, n), 'non_qualifie': _non_qualifie(profils, prov, n, local)} for n in noms]
        if lignes:
            groupes.append({'connexion': pid, 'libelle': lib, 'acces': 'local' if local else 'externe', 'type': ptype,
                            'unsloth': ptype == 'openai_local' and str(prov.get('famille') or '') == 'unsloth', 'modeles': lignes})
    if any(g['acces'] == 'externe' for g in groupes):
        from .pays_ia134 import EXPLICATION
        notes.append(EXPLICATION)
    return groupes, notes


def _valider_modele(desk, choix, matter, contexte):
    from .ai_gateway import provider_registry
    from .choix_modele56109 import verifier_modele
    pid, nom = choix['connexion'], choix['modele']
    prov = provider_registry(desk.c).get(pid)
    if not prov:
        raise Stop('forcage_modele_absent')
    ptype, local = controler_connexion(desk.c, pid, prov, matter, contexte)
    try:
        if ptype == 'ollama':
            from .choix_modele56109 import _local_present, _nuage
            if _nuage(nom):
                raise Stop('forcage_modele_non_permis')
            installes = _modeles_ollama(desk)
            if installes is None or not _local_present(nom, installes):
                raise Stop('forcage_modele_absent')
        else:
            verifier_modele(desk, pid, ptype, nom)
    except Stop as ex:
        if str(ex).startswith('forcage_'):
            raise
        raise Stop('forcage_modele_absent') from None
    return {'connexion': pid, 'modele': nom, 'type': ptype, 'acces': 'local' if local else 'externe',
            'libelle': '%s | %s' % (libelle_connexion(pid, prov), nom)}


# ================================================================================================ compétences
def competences(desk, owner):
    """Compétences activées, approuvées (contenu conforme à la version épinglée), visibles pour ce compte, prérequis réunis, non périmées."""
    from . import competences5632 as c
    from .competences56109 import contenu_epingle
    out = []
    try:
        rows = c.listing(desk, owner)
    except Exception:   # noqa: BLE001 — compétences illisibles : rien n'est proposé
        return out
    for s in rows:
        if not s.get('enabled') or s.get('missing'):
            continue
        try:
            row = c._row(desk, s['id'], s['version'])
            if c.perimee(json.loads(row['manifest'] or '{}')):
                continue
            contenu_epingle(desk, s['id'], s['version'])
        except Exception:   # noqa: BLE001 — modifiée depuis l'approbation ou illisible : non proposée
            continue
        out.append({'id': s['id'], 'nom': s.get('name') or s['id'], 'description': str(s.get('description') or '')[:240]})
    return out


# ================================================================================================ connecteurs
def _item_connecteur(desk, pid):
    from . import registre5634
    entree = registre5634.catalog().get(pid) or {}
    ext = desk.c.get('lawve_extensions') or {}
    return ext.get(entree.get('connector') or '') or next((x for x in ext.values() if isinstance(x, dict) and x.get('provider') == pid), None)


def _ecriture_seule(desk, pid):
    """Connecteur dont tous les outils connus modifient des données (« lecture seule » de l'administrateur l'écarte, même forcé)."""
    from .selection_sources5697 import outil_en_ecriture
    item = _item_connecteur(desk, pid) or {}
    test = item.get('last_test') or {}
    outils = list(test.get('tool_specs') or []) or [{'name': str(x)} for x in test.get('tools') or []]
    return bool(outils) and all(outil_en_ecriture(t) for t in outils)


def connecteurs(desk):
    """Connecteurs et sources intégrées retenables : actifs (activés, relus, testés), groupe activé, outil local en mode local strict,
    pas exclusivement en écriture sous « lecture seule ». ``[{id, nom, acces: local | reseau}]``. Lecture de la configuration seule."""
    from .selection_sources5697 import catalogue_marque, droit_de, reglages, selectionner
    try:
        sel = selectionner(desk)
    except Stop:
        return []
    regl = reglages(desk)
    cat = catalogue_marque(droit_de(desk))   # 5.6.120 (lot QA) : familles selon le droit du cabinet
    out = []
    for pid in sel.ids:
        entree = cat.get(pid)
        if not entree or not any(regl['groupes'].get(f, True) for f in entree['familles']):
            continue
        if regl['lecture_seule'] and _ecriture_seule(desk, pid):
            continue
        out.append({'id': pid, 'nom': entree['name'], 'acces': entree['acces']})
    return out


def _valider_connecteurs(desk, ids, owner='', role=''):
    from .mcp_perso134 import pour_forcage   # 5.6.134 (lot MCP) : connecteurs de la personne, à côté de ceux du catalogue
    permis = {c['id']: c for c in connecteurs(desk) + pour_forcage(desk, owner, role)}
    for pid in ids:
        if pid not in permis:
            raise Stop('forcage_connecteur_refuse')
    return [permis[pid] for pid in ids]


# ================================================================================================ E2 : options et contrôle à l'envoi
def options(desk, owner, role, matter=''):
    """Les trois listes de la roue crantée, calculées côté serveur (``GET m567/forcages?matter=…``). Rien n'est écrit."""
    regl = reglage(desk.c)
    code = refus_role(regl, role)
    out = {'actif': not code, 'reglage': regl, 'motif': code, 'message': message(code) if code else '', 'max_competences': _max(),
           'local_strict': _local_strict(desk.c), 'dossier_confidentiel': bool(matter) and dossier_confidentiel(desk.c, matter),
           'portees': [{'code': k, 'libelle': v} for k, v in PORTEES.items()], 'portee_defaut': PORTEE_DEFAUT,
           'groupes': [], 'competences': [], 'connecteurs': [], 'notes': []}
    if code:
        return out
    out['groupes'], out['notes'] = modeles(desk, matter)
    out['competences'] = competences(desk, owner)
    from .mcp_perso134 import pour_forcage   # 5.6.134 (lot MCP)
    out['connecteurs'] = connecteurs(desk) + pour_forcage(desk, owner, role)
    return out


def _max():
    from .competences5632 import MAX_SELECTED
    return int(MAX_SELECTED)


def valider(desk, owner, role, forcages, matter='', portee=None, contexte=None):
    """Contrôle à l'envoi (``missions567.create``, avant toute écriture). Rend les choix validés et leurs libellés (``None`` : rien de
    forcé) ; refuse avec un code de ``MESSAGES`` tout choix non permis, jamais en l'ignorant."""
    f = normaliser(forcages)
    if f is None:
        return None
    portee = str(portee or f['portee'])
    if portee not in PORTEES:
        raise Stop('forcage_portee_invalide')
    code = refus_role(reglage(desk.c), role)
    if code and not seulement_reflexion(f):   # 5.6.122 : « Réfléchir » seul n'impose ni IA, ni compétence, ni connecteur
        raise Stop(code)
    libelles = {'modele': '', 'competences': [], 'connecteurs': []}
    modele = None
    if f['modele']:
        modele = _valider_modele(desk, f['modele'], matter, contexte)
        libelles['modele'] = modele['libelle']
    if len(f['competences']) > _max():
        raise Stop('forcage_trop_de_competences')
    if f['competences']:
        permises = {c['id']: c for c in competences(desk, owner)}
        for sid in f['competences']:
            if sid not in permises:
                raise Stop('forcage_competence_refusee')
        libelles['competences'] = [permises[sid]['nom'] for sid in f['competences']]
    if f['connecteurs']:
        libelles['connecteurs'] = [c['nom'] for c in _valider_connecteurs(desk, f['connecteurs'], owner, role)]
    out = {'modele': {k: modele[k] for k in ('connexion', 'modele', 'type', 'acces')} if modele else None, 'competences': f['competences'],
           'connecteurs': f['connecteurs'], 'portee': portee, 'role': str(role or ''), 'libelles': libelles}
    if f.get('reflexion'):
        out['reflexion'] = True
    if f.get('effort'):
        out['effort'] = f['effort']
    return out


# ================================================================================================ stockage (table compagne)
def enregistrer(desk, mission, owner, forcages):
    """Dans la transaction de création de la mission (aucun ``commit`` ici)."""
    if not forcages:
        return
    stamp = _maintenant()
    desk.db.execute('INSERT OR REPLACE INTO missions_forcages56119(mission,owner,forcages,portee,etat,cree,maj) VALUES (?,?,?,?,?,?,?)',
                    (str(mission), str(owner), json.dumps(forcages, ensure_ascii=False), forcages.get('portee', PORTEE_DEFAUT), 'actif', stamp, stamp))


def _ligne(db, mission):
    try:
        return db.execute('SELECT * FROM missions_forcages56119 WHERE mission=?', (str(mission),)).fetchone()
    except sqlite3.Error:   # table absente (aucune mission forcée sur cette base) : rien de forcé
        return None


def lire_mission(desk, mission, tous=False):
    """Choix forcés en vigueur pour cette mission (``None`` : aucun, ou « Revenir au choix automatique » demandé)."""
    if not mission:
        return None
    row = _ligne(desk.db, mission)
    if not row or (row['etat'] != 'actif' and not tous):
        return None
    try:
        f = json.loads(row['forcages'] or '{}')
    except ValueError:
        return None
    return dict(f, etat=row['etat']) if isinstance(f, dict) else None


def lignes_carte(f):
    """Lignes de traçabilité de la carte de la mission (E3)."""
    if not f:
        return []
    lib = f.get('libelles') or {}
    out = []
    if lib.get('modele'):
        out.append('IA forcée : ' + lib['modele'])
    if lib.get('competences'):
        out.append('Compétences imposées : ' + ', '.join(lib['competences']))
    if lib.get('connecteurs'):
        out.append('Connecteurs imposés : ' + ', '.join(lib['connecteurs']))
    if f.get('effort'):
        out.append('Effort demandé : ' + EFFORTS.get(f['effort'], f['effort']))
    elif f.get('reflexion'):
        out.append(LIGNE_REFLEXION)
    return out


def carte_mission(desk, owner, admin, mission):
    """``GET m567/forcages/mission?id=…`` : lignes de la carte et état « en attente » (modèle forcé muet). Droits de la mission relus."""
    from . import missions567
    vide = {'mission': '', 'lignes': [], 'attente': False, 'etat': ''}
    if not _MISSION_RX.fullmatch(str(mission or '')):
        return vide
    try:
        row = missions567._row(desk, str(mission), owner, admin)
    except Stop:
        # carte d'une autre sorte de mission (mission5614…) ou mission d'un autre membre : aucun choix imposé à montrer, même réponse
        # que pour une mission sans choix (rien n'est révélé)
        return vide
    f = lire_mission(desk, row['id'], tous=True)
    if not f:
        return {'mission': row['id'], 'lignes': [], 'attente': False, 'etat': ''}
    attente = False
    if f.get('etat') == 'actif' and row['job_id']:
        job = desk.db.execute('SELECT status,result FROM jobs WHERE id=?', (row['job_id'],)).fetchone()
        try:
            resultat = json.loads(job['result'] or '{}') if job else {}
        except (ValueError, TypeError):
            resultat = {}
        code = str((resultat or {}).get('erreur') or '') if isinstance(resultat, dict) else ''
        attente = bool(job) and job['status'] == 'error' and code.split(':')[0] == 'forcage_modele_sans_reponse'
    if not attente and f.get('etat') == 'actif':
        try:
            exc = json.loads(row['exceptions'] or '[]')
        except ValueError:
            exc = []
        attente = any(isinstance(x, dict) and str(x.get('code') or '').split(':')[0] == 'forcage_modele_sans_reponse' for x in exc)
    return {'mission': row['id'], 'lignes': lignes_carte(f) if f.get('etat') == 'actif' else ['Choix automatique rétabli pour cette mission.'],
            'attente': attente, 'etat': f.get('etat', ''), 'message': message('forcage_modele_sans_reponse') if attente else '',
            'portee': f.get('portee', PORTEE_DEFAUT)}


def revenir_automatique(desk, owner, admin, mission):
    """« Revenir au choix automatique » : les choix de CETTE mission sont abandonnés (audité), puis la mission reprend."""
    from . import missions567
    if not _MISSION_RX.fullmatch(str(mission or '')):
        raise Stop('mission_absente')
    row = missions567._row(desk, str(mission), owner, admin)
    if not lire_mission(desk, row['id']):
        raise Stop('forcage_mission_sans_choix')
    desk.db.execute("UPDATE missions_forcages56119 SET etat='abandonne', maj=? WHERE mission=?", (_maintenant(), row['id']))
    desk.db.commit()
    desk.audit('forcages56119_abandon', {'mission': row['id'], 'owner': owner})
    return missions567.control(desk, {'id': row['id'], 'action': 'resume'}, owner, admin, fond=True)


# ================================================================================================ E3 : application pendant la mission
@contextmanager
def un_modele(provider_id, model, matter=''):
    """``politique5682.one_model`` : ce modèle seul, le temps de ce travail et sur ce fil."""
    avant = getattr(_etat, 'modele', None)
    _etat.modele = (str(provider_id), str(model), str(matter or ''))
    try:
        yield
    finally:
        _etat.modele = avant


def modele_impose():
    return getattr(_etat, 'modele', None)


@contextmanager
def reflexion(active=True):
    """5.6.122 : « Réfléchir » demandé pour cette mission, le temps de ce travail et sur ce fil (même mécanisme que ``un_modele``)."""
    avant = getattr(_etat, 'reflexion', False)
    _etat.reflexion = bool(active)
    try:
        yield
    finally:
        _etat.reflexion = avant


@contextmanager
def un_effort(code):
    """5.6.124 (lot 8) : effort demandé pour ce travail (« moyen » ou « eleve »), sur ce fil (même mécanisme que ``un_modele``)."""
    avant = getattr(_etat, 'effort', '')
    _etat.effort = str(code or '')
    try:
        yield
    finally:
        _etat.effort = avant


def effort_impose():
    return getattr(_etat, 'effort', '')


def reflexion_imposee(purpose=None):
    """Réflexion approfondie demandée pour ce travail. Avec ``purpose`` : seulement pour les fonctions de rédaction, d'analyse et de
    réponse (``FONCTIONS``) ; jamais pour le contrôle, le navigateur supervisé ni le tri."""
    if not getattr(_etat, 'reflexion', False):
        return False
    return purpose is None or purpose in FONCTIONS


def reserve_reflexion(max_tokens, place=None):
    """Jetons de sortie ajoutés quand la réflexion est demandée (la réflexion du modèle consomme le même budget que la réponse),
    bornés par la place restante de la fenêtre (``place``) : jamais un dépassement qui ferait refuser l'appel."""
    extra = max(RESERVE_REFLEXION, int(max_tokens or 0))
    if place is not None:
        extra = min(extra, max(0, int(place)))
    return int(extra)


@contextmanager
def des_connecteurs(ids):
    avant = getattr(_etat, 'connecteurs', None)
    _etat.connecteurs = tuple(ids) if ids is not None else None
    try:
        yield
    finally:
        _etat.connecteurs = avant


def connecteurs_forces():
    """``selection_sources5697.selectionner`` : ensemble imposé (à la place de la sélection automatique) ou ``None``."""
    return getattr(_etat, 'connecteurs', None)


@contextmanager
def des_competences(ids):
    avant = getattr(_etat, 'competences', ())
    _etat.competences = tuple(ids or ())
    try:
        yield
    finally:
        _etat.competences = avant


def competences_imposees():
    """``integration.answer_question`` : compétences imposées (la question d'égalité de C5 n'a pas lieu d'être)."""
    return getattr(_etat, 'competences', ())


def config_forcee(config, purpose, role=''):
    """``model.routed_config``, après le verrou du navigateur et avant l'épingle de l'administrateur : configuration verrouillée du modèle
    forcé, ou ``None`` (rien de forcé, ou fonction non concernée : contrôle, navigateur, tri). Aucun repli ; ``Stop`` si interdit."""
    f = modele_impose()
    if not f or 'ollama' not in (config or {}) or purpose not in FONCTIONS or role == 'control':
        return None
    pid, model, matter = f
    from .ai_gateway import PURPOSES, provider_registry
    from .choix_modele56109 import REPLIS, _nuage
    provider = provider_registry(config).get(pid)
    ptype, local = controler_connexion(config, pid, provider, matter, None, purpose if purpose in PURPOSES else 'assistant')
    from .model import local_seul_actif, pseudo_sources
    if not local and local_seul_actif():
        raise Stop('forcage_modele_non_permis')     # contenu qui exige le local (Gmail) : refus dit, jamais une substitution
    if ptype == 'ollama' and _nuage(model):
        raise Stop('forcage_modele_non_permis')
    base = dict(provider)
    for cle in REPLIS:
        base.pop(cle, None)
    role = role or (PURPOSES[purpose][1] if purpose in PURPOSES else purpose)
    base.update({'model': model, 'provider_id': pid, 'provider_type': ptype, 'purpose': purpose})
    from .profil5634 import resolve as _resolve_profile
    params = _resolve_profile(config, purpose, role)
    base.update({'temperature': params['temperature'], 'sampling': params['sampling'], 'profile': params['profile'],
                 'profile_version': params['profile_version'], 'subprofile': params['subprofile']})
    if ptype == 'ollama':
        base['context_mode'] = params['context_mode']
        if params['context_mode'] == 'fixe':
            base['num_ctx'] = params['num_ctx']
    base['external_policy_config'] = config
    if not local:
        from .hybrid400 import policy as hybrid_policy
        base['max_context_chars'] = max(8000, min(int(base.get('max_context_chars') or 65000),
                                                  int(hybrid_policy(config).get('max_external_characters') or 120000) - 15000))
    if config.get('state_dir'):
        base['state_dir'] = config['state_dir']
    base['pseudo'] = pseudo_sources(config)
    from .extensions364 import active_skill_instructions
    base['skill_instructions'] = active_skill_instructions(config, purpose)
    base['display_provider'], base['display_model'] = pid, model
    base['forcage56119'] = {'connexion': pid, 'modele': model, 'type': ptype, 'fonction': purpose, 'origine': ORIGINE}
    effort = effort_impose()
    if effort in EFFORT_FOURNISSEUR and ptype in TYPES_EFFORT:   # 5.6.124 (lot 8) : sinon le modèle forcé partait sans effort réglé
        base['effort5682'] = EFFORT_FOURNISSEUR[effort]
        base['forcage56119']['effort'] = effort
    return base


def sans_reponse(code):
    code = str(code or '').split(':')[0]
    return code in SANS_REPONSE or code.startswith('http_5')


@contextmanager
def au_travail(desk, row, args):
    """``Desk.work_once`` (avant ``competences5632.for_job``) : choix forcés de la mission du travail, relus dans la table compagne. Les
    compétences passent par le chemin manuel existant (``args['skills']``) ; le modèle et les connecteurs par ce fil. Un modèle forcé qui
    ne répond pas : ``forcage_modele_sans_reponse`` (mission en attente), jamais un autre modèle."""
    mission = str(args.get('mission_id') or args.get('forcages134') or '') if isinstance(args, dict) else ''   # 5.6.134 (lot MCP) : question reprise après un envoi confirmé
    f = lire_mission(desk, mission) if mission else None
    if not f:
        yield None
        return
    if f.get('competences') and isinstance(args, dict):
        args['skills'] = list(f['competences'])
    piles = ExitStack()
    if f.get('modele'):
        piles.enter_context(un_modele(f['modele']['connexion'], f['modele']['modele'], str(args.get('matter') or '')))
    if f.get('connecteurs'):
        from . import mcp_perso134   # 5.6.134 (lot MCP) : les connecteurs de la personne ne passent pas par la sélection du catalogue
        catalogue = [x for x in f['connecteurs'] if not x.startswith(mcp_perso134.FORCAGE)]
        if catalogue:
            piles.enter_context(des_connecteurs(catalogue))
        piles.enter_context(mcp_perso134.imposes(f['connecteurs']))
    if f.get('competences'):
        piles.enter_context(des_competences(f['competences']))
    if f.get('effort'):
        piles.enter_context(un_effort(f['effort']))   # 5.6.124 (lot 8) : effort de la relance (Claude, ChatGPT) ; « eleve » porte aussi la réflexion
    if f.get('reflexion'):
        piles.enter_context(reflexion(True))   # 5.6.122 : « Réfléchir » : réflexion du modèle et budget de sortie relevé (model.py)
    try:
        from . import trace480
        trace480.note(forcage56119={'mission': mission, 'nombre': nombre(f), 'origine': ORIGINE, **({'reflexion': True} if f.get('reflexion') else {}),
                                    **({'effort': f['effort']} if f.get('effort') else {})})
    except Exception:   # noqa: BLE001 — la trace ne change jamais l'issue
        pass
    try:
        with piles:
            yield f
    except Stop as ex:
        if f.get('modele') and sans_reponse(str(ex)):
            raise Stop('forcage_modele_sans_reponse') from ex
        raise


@contextmanager
def modele_de_requete(desk, owner, role, valeur, matter=''):
    """``moteur56118._conversation_api`` : la confirmation Unsloth de 3 s (``AX118.avantEnvoi``) suit aussi le modèle forcé. Un choix non
    permis ne change rien (la demande sera refusée à l'envoi, avec son message)."""
    try:
        f = normaliser({'modele': str(valeur or '')}) if valeur else None
        choix = valider(desk, owner, role, f, matter) if f else None
    except Stop:
        choix = None
    if not choix or not choix.get('modele'):
        yield None
        return
    with un_modele(choix['modele']['connexion'], choix['modele']['modele'], matter):
        yield choix


def noter_echange(state_dir, ident):
    """``echanges56118.pour_modele`` : l'appel au modèle forcé est noté « choisi par l'utilisateur » dans le journal des échanges."""
    from pathlib import Path
    path = Path(str(state_dir or '')) / 'desk.sqlite3'
    if not ident or not path.is_file():
        return
    db = None
    try:
        db = sqlite3.connect(str(path), timeout=2)
        db.execute("UPDATE echanges56118 SET motif='choisi_par_utilisateur' WHERE id=? AND motif=''", (str(ident),))
        db.commit()
    except sqlite3.Error:
        pass   # une panne du journal ne bloque ni n'ouvre aucun envoi
    finally:
        if db is not None:
            db.close()


def elements_pourquoi(desk, mission):
    """« Pourquoi cette proposition ? » (``pourquoi56118.pour_lecteur``) : compétences et sources imposées par l'utilisateur."""
    f = lire_mission(desk, mission)
    if not f:
        return []
    lib = f.get('libelles') or {}
    out = []
    for nom in lib.get('competences') or []:
        out.append({'libelle': 'Compétence imposée par l’utilisateur : %s' % nom, 'passage': None})
    for nom in lib.get('connecteurs') or []:
        out.append({'libelle': 'Source imposée par l’utilisateur : %s' % nom, 'passage': None})
    if lib.get('modele'):
        out.append({'libelle': 'IA imposée par l’utilisateur : %s' % lib['modele'], 'passage': None})
    return out


# ================================================================================================ E1 : bouton de la ligne d'envoi
ROUE = ('<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path fill="currentColor" d="M19.14 12.94a7.07 7.07 0 0 0 '
        '.05-.94 7.07 7.07 0 0 0-.05-.94l2.03-1.58a.5.5 0 0 0 .12-.64l-1.92-3.32a.5.5 0 0 0-.6-.22l-2.39.96a7 7 0 0 0-1.63-.94l-.36-2.54A.5.5 0 0 0 '
        '13.9 2h-3.8a.5.5 0 0 0-.49.42l-.36 2.54c-.59.24-1.13.55-1.63.94l-2.39-.96a.5.5 0 0 0-.6.22L2.71 8.48a.5.5 0 0 0 .12.64l2.03 1.58a7.07 7.07 0 0 0 '
        '0 1.88l-2.03 1.58a.5.5 0 0 0-.12.64l1.92 3.32c.13.22.39.3.6.22l2.39-.96c.5.39 1.04.7 1.63.94l.36 2.54c.04.24.25.42.49.42h3.8c.24 0 .45-.18.49-.42'
        'l.36-2.54c.59-.24 1.13-.56 1.63-.94l2.39.96c.22.08.47 0 .6-.22l1.92-3.32a.5.5 0 0 0-.12-.64l-2.03-1.58ZM12 15.5A3.5 3.5 0 1 1 12 8.5a3.5 3.5 0 0 1 '
        '0 7Z"/></svg>')
TITRE_BOUTON = 'Forcer l’IA, les compétences ou les connecteurs'


def bouton_html():
    """Roue crantée placée juste avant « Envoyer l'instruction » (``ui_helpers``) ; le panneau est construit par ``v56119-forcages.js``."""
    return ('<button type="button" id="ws-ai-forcer" class="ax119f-roue" aria-label="%s" title="%s" aria-expanded="false" aria-controls="ws-ai-forcages" '
            'aria-haspopup="dialog">%s<span class="ax119f-pastille" hidden></span></button>') % (e(TITRE_BOUTON, quote=True), e(TITRE_BOUTON, quote=True), ROUE)


# ================================================================================================ routes (web567)
def api(desk, owner, role, admin, name, args, method, data=None):
    """``web567.api`` : ``GET m567/forcages``, ``GET m567/forcages/mission``, ``POST m567/forcages/automatique``."""
    if method == 'GET' and name == 'm567/forcages':
        matter = str((args or {}).get('matter') or '')
        if matter:
            from .common import load_matters
            if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', matter) or not any(m['id'] == matter for m in load_matters(desk.c)):
                raise Stop('dossier_absent')
        return options(desk, owner, role, matter)
    if method == 'GET' and name == 'm567/forcages/mission':
        return carte_mission(desk, owner, admin, str((args or {}).get('id') or ''))
    if method == 'POST' and name == 'm567/forcages/automatique':
        return revenir_automatique(desk, owner, admin, str((data or {}).get('id') or ''))
    raise Stop('route_inconnue')
