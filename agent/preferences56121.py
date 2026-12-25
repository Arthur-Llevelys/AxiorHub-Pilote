"""5.6.121 (lot PM, § 10.2 : PM1, PM3, PM4) : le logiciel se règle par des préréglages métier, pas par des paramètres d'IA.

- **PM1. Préréglage « Cabinet individuel · France »** (``PREREGLAGES``, ``proposition``, ``appliquer``) : PROPOSÉ avec ce qui change, appliqué
  seulement sur accord de l'administrateur (case « J'applique ce préréglage », clé d'idempotence) : droit applicable français
  (``juridiction56120``), rôles d'un cabinet d'une personne (l'administrateur garde tous les droits ; les autres comptes éventuels ne sont pas
  modifiés), modèle choisi automatiquement parmi ceux autorisés (``politique5682`` mode « auto » : IA locale, et les connexions externes
  seulement si le cabinet y avait déjà consenti), périmètre de lecture à choisir au premier usage (PM3), et la règle « Prépare sans envoyer,
  déposer ni facturer » AFFICHÉE et FIXE : aucune route ni aucun outil de l'IA ne l'écrit (seule la page, par un geste de l'administrateur,
  applique le préréglage ; la règle est déjà tenue par le code : missions sans envoi, outils « agir » jamais exécutés par l'IA).
- **QA1 (5.6.121, § 13). Préréglage « Cabinet individuel · Québec »** : mêmes réglages sûrs, droit québécois (aucun contrôle propre au droit
  français : SIREN, TVA intracommunautaire ; renseignements personnels : Loi 25). Le droit applicable ne change JAMAIS en silence : quand le
  préréglage choisi n'est pas celui du droit actuel du cabinet, le tableau montre la ligne du droit et l'écran « ce qui change » de
  ``juridiction56120.apercu`` ; l'application exige en plus la case « Je confirme le changement du droit applicable » et la version du réglage
  affichée (``droit_confirme``, ``droit_version``) ; le changement passe par ``juridiction56120.enregistrer_droit_cabinet`` (version attendue,
  journal). La page propose d'abord le préréglage du droit actuel du cabinet (``prereglage_du_droit``) ; sans préréglage nommé, ``appliquer``
  prend lui aussi celui du droit actuel.
- **PM3. Ce que l'assistant peut lire** (``perimetre``, ``choisir_perimetre``, ``courriels_permis``) : un dossier, ou une boîte / un
  dossier IMAP dédié ; « toute la messagerie » seulement sur choix exprès. Un NOUVEAU cabinet (repère ``REPERE_NOUVEAU``, posé par le
  préréglage et par le premier lancement) n'a aucune lecture des courriels tant que le choix n'est pas fait (``vueia5688.blocked`` ferme la
  catégorie « Courriels ») ; un cabinet EXISTANT (sans repère) garde exactement son réglage (« toute la messagerie », comme avant) tant
  que personne ne change rien. La lecture de l'assistant (``acces5683.read_mail``) applique le périmètre : dossier choisi (courriels classés
  dans ce dossier seulement) ou boîte dédiée (cette boîte seulement).
- **PM4. Ce que le logiciel a retenu de vous** (``retenu``, ``modifier``) : une page réunit les préférences retenues — style personnel et
  corrections de dossier (``apprentissage5651``), règles du cabinet et du dossier (``learning410`` : corrections répétées ``corrections56119``,
  habitudes du style du cabinet ``style550``, préférences « À retenir ? » ``memoire5688``, consignes saisies) et consignes permanentes des
  dossiers (``pause5629``) et, 5.6.121 (lot SVB, SV4), préférences apprises des corrections (``qualite56121`` : « Appris de vos corrections »,
  appliquées et annotées, ou proposées en mode « après votre accord ») — chacune corrigeable,
  retirable (et rétablissable), avec sa portée (ce dossier / tout le cabinet / vous seulement) modifiable. Rien n'est retenu sans validation
  (mécanismes existants), sauf, en mode « automatique » du lot SVB (cahier § 11, SV1 et SV4), une préférence tirée d'au moins trois corrections
  concordantes : appliquée par ces mêmes mécanismes ET montrée ici (jamais l'un sans l'autre), retirable à tout moment ; chaque changement passe
  par le mécanisme d'origine (versions, journal) : rien n'est effacé.
"""
from datetime import datetime, timezone
import json
import re

from .common import Stop

PREFIXE = 'm5689/preferences/'
REPERE_NOUVEAU = 'preferences56121:nouveau'          # cabinet installé avec la 5.6.121 (premier lancement, préréglage)
PERIMETRE = 'preferences56121:perimetre'             # {'mode', 'dossier', 'boite', 'par', 'le', 'version'}
PREREGLAGE = 'preferences56121:prereglage'           # {'id', 'par', 'le', 'cle', 'version'}
RETIREES = 'preferences56121:consignes_retirees:'    # + dossier : consignes permanentes retirées, gardées pour « Rétablir »
MODES = {'dossier': 'Un dossier', 'boite': 'Une boîte ou un dossier de la messagerie dédié', 'tout': 'Toute la messagerie (déconseillé)'}
REGLE_FIXE = 'Prépare sans envoyer, déposer ni facturer.'
REGLE_AIDE = ('L’IA prépare des brouillons, des documents et des propositions ; l’envoi, le dépôt et la facturation restent vos gestes. '
              'Cette règle n’est modifiable ni par l’IA ni par une consigne.')
PREREGLAGES = {'individuel_fr': {'titre': 'Cabinet individuel · France', 'droit': 'FR',
                                 'resume': 'Pour un avocat qui exerce seul en France : réglages sûrs pour commencer, modifiables ensuite.'},
               # 5.6.121 (lot QA, QA1) : mêmes réglages sûrs, adaptés au Québec (contrôles français non appliqués, Loi 25)
               'individuel_qc': {'titre': 'Cabinet individuel · Québec', 'droit': 'CA-QC',
                                 'resume': 'Pour un avocat qui exerce seul au Québec : réglages sûrs pour commencer, modifiables ensuite.',
                                 'infos': ({'quoi': 'Renseignements personnels', 'apres': 'Loi 25 (Québec)'},
                                           {'quoi': 'Contrôles propres au droit français (SIREN, TVA intracommunautaire)', 'apres': 'Non appliqués'})}}
PAYS_DROIT = {'FR': 'France', 'CA-QC': 'Québec'}
ORIGINES = {'consignes5629': 'Consigne permanente', 'corrections56119': 'Correction apprise', 'correction5651': 'Correction apprise', 'style550': 'Style du cabinet', 'memoire5688': 'Retenu après un échange',
            'pilote5613': 'Retenu après un échange', 'manual': 'Consigne saisie', 'preferences56121': 'Corrigé par vous',
            'qualite56121': 'Appris de vos corrections'}
APPRIS = 'Appris de vos corrections'
PORTEES = {'personne': 'Vous seulement', 'cabinet': 'Tout le cabinet', 'dossier': 'Ce dossier'}
MESSAGES = {
    'pm56121_role': 'Seul l’administrateur du cabinet modifie ce réglage.',
    'pm56121_accord_requis': 'Cochez « J’applique ce préréglage » pour l’appliquer : rien n’est changé sans votre accord.',
    'pm56121_prereglage_inconnu': 'Préréglage inconnu.',
    'pm56121_cle': 'Demande non reconnue : rechargez la page puis recommencez.',
    'pm56121_mode': 'Choisissez un dossier, une boîte dédiée ou, expressément, toute la messagerie.',
    'pm56121_dossier': 'Choisissez un dossier existant.',
    'pm56121_boite': 'Indiquez le nom de la boîte ou du dossier de la messagerie (120 caractères au plus).',
    'pm56121_tout_confirme': 'Toute la messagerie : cochez la confirmation (l’assistant pourra lire tous les courriels du cabinet).',
    'pm56121_perimetre_a_choisir': 'Choisissez d’abord ce que l’assistant peut lire (un dossier ou une boîte dédiée) : Préréglages du cabinet.',
    'pm56121_hors_dossier': 'Ce dossier n’est pas dans le périmètre de lecture de l’assistant (réglage « Ce que l’assistant peut lire »).',
    'pm56121_hors_boite': 'Seule la boîte dédiée est dans le périmètre de lecture de l’assistant (réglage « Ce que l’assistant peut lire »).',
    'pm56121_preference_absente': 'Préférence introuvable ou déjà retirée.',
    'pm56121_preference_droit': 'Vous ne pouvez pas modifier cette préférence (elle appartient à une autre personne ou exige le droit de valider).',
    'pm56121_texte': 'Le texte de la préférence doit compter de 3 à 1 000 caractères.',
    'pm56121_portee': 'Portée impossible pour cette préférence.',
    'pm56121_portee_faits': 'Une correction de faits ne peut pas devenir une préférence de style : elle reste propre à son dossier.',
    'pm56121_action': 'Action inconnue.',
    'pm56121_version': 'La préférence a changé depuis l’affichage de la page : rechargez-la.',
    # 5.6.121 (lot QA, QA1) : le droit applicable ne change jamais sans être vu et confirmé
    'pm56121_droit_a_confirmer': 'Ce préréglage change le droit applicable du cabinet : lisez « ce qui change » puis cochez « Je confirme le changement '
                                 'du droit applicable ». Rien n’a été modifié.',
    'pm56121_droit_version': 'Le droit applicable du cabinet a changé depuis l’affichage de la page : rechargez-la. Rien n’a été modifié.',
}
try:   # 5.6.121 (lot SVB) : refus de l'apprentissage automatique (réglages, préférences proposées), même table de messages pour la page
    from .qualite56121 import MESSAGES as _MQ, STATUTS as _SQ
    MESSAGES.update({k: v for k, v in _MQ.items() if k not in MESSAGES})
except ImportError:   # pragma: no cover
    _SQ = {}
STATUTS = {'pm56121_role': '403 Forbidden', 'pm56121_preference_droit': '403 Forbidden', 'pm56121_preference_absente': '404 Not Found',
           'pm56121_version': '409 Conflict', 'pm56121_droit_version': '409 Conflict', **_SQ}


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _cle_ok(cle):
    return bool(re.fullmatch(r'[A-Za-z0-9-]{16,80}', str(cle or '')))


def _matters(desk, unfiltered=False):
    from .common import load_matters
    return {str(m['id']): m for m in load_matters(desk.c, unfiltered=unfiltered)}


def _libelle_dossier(desk, mid):
    from .common import matter_display
    m = _matters(desk, True).get(str(mid or ''))
    return matter_display(m) if m else str(mid or '')


# ================================================================================================ PM3 : ce que l'assistant peut lire
def marquer_nouveau(desk):
    """Nouveau cabinet : aucune lecture des courriels par l'assistant tant que le périmètre n'est pas choisi (idempotent ; sans effet si un
    périmètre est déjà choisi)."""
    if not isinstance(desk.settings(PERIMETRE, None), dict) and not desk.settings(REPERE_NOUVEAU, False):
        desk.setting(REPERE_NOUVEAU, True)
        desk.audit('preferences56121_nouveau_cabinet', {})


def perimetre(desk):
    """``{'mode', 'dossier', 'boite', 'origine'}`` ; ``mode`` : dossier, boite, tout ou a_choisir. Réglage illisible : le plus étroit."""
    try:
        v = desk.settings(PERIMETRE, None)
        nouveau = bool(desk.settings(REPERE_NOUVEAU, False))
    except Exception:   # noqa: BLE001 — base illisible : rien n'est ouvert
        return {'mode': 'a_choisir', 'dossier': '', 'boite': '', 'origine': 'illisible'}
    if isinstance(v, dict) and v.get('mode') in MODES:
        return {'mode': v['mode'], 'dossier': str(v.get('dossier') or ''), 'boite': str(v.get('boite') or ''), 'origine': 'choisi',
                'par': str(v.get('par') or ''), 'le': str(v.get('le') or ''), 'version': int(v.get('version') or 0)}
    if v is not None or nouveau:
        return {'mode': 'a_choisir', 'dossier': '', 'boite': '', 'origine': 'nouveau', 'version': 0}
    return {'mode': 'tout', 'dossier': '', 'boite': '', 'origine': 'existant', 'version': 0}


def courriels_fermes(desk):
    """Vrai si la catégorie « Courriels » est fermée à l'IA parce qu'un nouveau cabinet n'a pas encore choisi son périmètre."""
    return perimetre(desk)['mode'] == 'a_choisir'


def courriels_permis(desk, matter='', dossier_imap='inbox'):
    """Lecture des courriels par l'assistant : ``{'refus': message, 'dossier': dossier imposé, 'boite': boîte imposée}``."""
    p = perimetre(desk)
    if p['mode'] == 'tout':
        return {'refus': '', 'dossier': '', 'boite': ''}
    if p['mode'] == 'a_choisir':
        return {'refus': MESSAGES['pm56121_perimetre_a_choisir'], 'dossier': '', 'boite': ''}
    if p['mode'] == 'dossier':
        if (matter and str(matter) != p['dossier']) or dossier_imap != 'inbox':
            return {'refus': MESSAGES['pm56121_hors_dossier'], 'dossier': '', 'boite': ''}
        return {'refus': '', 'dossier': p['dossier'], 'boite': ''}
    if dossier_imap != 'inbox':
        return {'refus': MESSAGES['pm56121_hors_boite'], 'dossier': '', 'boite': ''}
    return {'refus': '', 'dossier': '', 'boite': p['boite']}


def choisir_perimetre(desk, owner, role, data):
    """Administrateur ; ``mode`` (dossier, boite, tout), ``dossier`` ou ``boite`` ; « tout » exige ``confirme``. Versionné, journalisé."""
    if role != 'administrateur':
        raise Stop('pm56121_role')
    mode = str(data.get('mode') or '')
    if mode not in MODES:
        raise Stop('pm56121_mode')
    valeur = {'mode': mode, 'dossier': '', 'boite': ''}
    if mode == 'dossier':
        mid = str(data.get('dossier') or '')
        if mid not in _matters(desk):
            raise Stop('pm56121_dossier')
        valeur['dossier'] = mid
    elif mode == 'boite':
        boite = ' '.join(str(data.get('boite') or '').split())
        if not 1 <= len(boite) <= 120 or any(ord(c) < 32 for c in boite) or '"' in boite or '\\' in boite:
            raise Stop('pm56121_boite')
        valeur['boite'] = boite
    elif data.get('confirme') is not True:
        raise Stop('pm56121_tout_confirme')
    avant = perimetre(desk)
    valeur.update(par=str(owner or '')[:120], le=_maintenant(), version=int(avant.get('version') or 0) + 1)
    desk.setting(PERIMETRE, valeur)
    desk.audit('preferences56121_perimetre', {'avant': avant['mode'], 'apres': mode, 'version': valeur['version']})
    return {'ok': True, 'perimetre': perimetre(desk), 'message': 'Périmètre de lecture enregistré.'}


def libelle_perimetre_html(desk, p=None):
    """Même libellé, chaque morceau fixe dans sa balise (traduit à la sortie) ; le nom du dossier ou de la boîte à part."""
    from html import escape as e
    p = p or perimetre(desk)
    if p['mode'] == 'dossier':
        return '<span>le dossier</span> <strong>%s</strong>' % e(_libelle_dossier(desk, p['dossier']))
    if p['mode'] == 'boite':
        return '<span>la boîte</span> <strong>« %s »</strong>' % e(p['boite'])
    return '<span>%s</span>' % e(libelle_perimetre(desk, p))


def libelle_perimetre(desk, p=None):
    p = p or perimetre(desk)
    if p['mode'] == 'dossier':
        return 'le dossier %s' % _libelle_dossier(desk, p['dossier'])
    if p['mode'] == 'boite':
        return 'la boîte « %s »' % p['boite']
    if p['mode'] == 'tout':
        return 'toute la messagerie'
    return 'à choisir (aucun courriel n’est lu en attendant)'


# ================================================================================================ PM1 : préréglage « Cabinet individuel · France »
def _registre(desk):
    from .ai_gateway import provider_registry
    return provider_registry(desk.c)


def _locaux(desk):
    from .ia_locale56108 import est_locale
    out = []
    for pid, p in _registre(desk).items():
        if p.get('type') == 'ollama':
            out.append(pid)
            continue
        try:
            if p.get('enabled', True) and not p.get('external_data_allowed') and est_locale(str(p.get('url') or p.get('base_url') or '')):
                out.append(pid)
        except Exception:   # noqa: BLE001
            continue
    return sorted(set(out))


def _fournisseurs_autorises(desk):
    """Modèles autorisés : l'IA locale, et les connexions externes déjà consenties par la politique actuelle (jamais une nouvelle)."""
    from .politique5682 import normalize, KEY
    actuelle = normalize(desk.settings(KEY, {}) or {})
    autorises = _locaux(desk)
    externes = []
    if actuelle['consentement'] and actuelle['mode'] == 'auto':
        registre = _registre(desk)
        externes = [p for p in actuelle['fournisseurs'] if p in registre and p not in autorises]
    return autorises + externes, bool(externes), actuelle


def prereglage_du_droit(desk):
    """5.6.121 (lot QA, QA1) : préréglage qui correspond au droit actuel du cabinet (celui que la page propose en premier)."""
    from .juridiction56120 import droit_cabinet
    droit = droit_cabinet(desk)
    return next((k for k, v in PREREGLAGES.items() if v['droit'] == droit), 'individuel_fr')


def ordre_prereglages(desk):
    """Identifiants des préréglages, celui du droit actuel du cabinet d'abord."""
    premier = prereglage_du_droit(desk)
    return [premier] + [k for k in PREREGLAGES if k != premier]


def proposition(desk, ident='individuel_fr'):
    """Ce que le préréglage change, ligne par ligne (actuel → après), sans rien écrire. 5.6.121 (lot QA, QA1) : ``droit`` dit si le droit
    applicable du cabinet change ; s'il change, ``droit['apercu']`` est l'écran « ce qui change » de ``juridiction56120`` et ``droit['version']``
    la version du réglage affichée (à renvoyer avec la confirmation)."""
    if ident not in PREREGLAGES:
        raise Stop('pm56121_prereglage_inconnu')
    from .juridiction56120 import apercu, droit_cabinet, libelle_affiche as libelle, _etat
    from .politique5682 import LABELS
    pr = PREREGLAGES[ident]
    droit = droit_cabinet(desk)
    fournisseurs, externes, actuelle = _fournisseurs_autorises(desk)
    p = perimetre(desk)
    lignes = [
        {'quoi': 'Droit applicable du cabinet', 'actuel': libelle(droit), 'apres': libelle(pr['droit']), 'change': droit != pr['droit']},
        {'quoi': 'Rôles et droits', 'actuel': 'Réglage actuel des comptes',
         'apres': 'Vous : administrateur, avec tous les droits ; les autres comptes éventuels ne sont pas modifiés', 'change': False},
        {'quoi': 'Choix du modèle', 'actuel': LABELS.get(actuelle['mode'], actuelle['mode']),
         'apres': 'Automatique parmi les modèles autorisés (IA locale et connexions déjà autorisées)' if externes else 'Automatique parmi les modèles autorisés (IA locale)',
         'change': not (actuelle['mode'] == 'auto' and sorted(actuelle['fournisseurs']) == sorted(fournisseurs)) and bool(fournisseurs)},
        {'quoi': 'Ce que l’assistant peut lire', 'actuel': libelle_perimetre(desk, p),
         'apres': libelle_perimetre(desk, p) if p['origine'] == 'choisi' else 'À choisir au premier usage : un dossier ou une boîte dédiée',
         'change': p['origine'] != 'choisi' and p['mode'] != 'a_choisir'},
        {'quoi': 'Règle fixe', 'actuel': '', 'apres': REGLE_FIXE, 'change': False, 'fixe': True},
    ]
    for info in pr.get('infos') or ():   # conséquences du droit, affichées (aucun réglage de plus n'est écrit)
        lignes.insert(-1, {'quoi': info['quoi'], 'actuel': '', 'apres': info['apres'], 'change': False, 'info': True})
    change = droit != pr['droit']
    applique = desk.settings(PREREGLAGE, None)
    return {'id': ident, 'titre': pr['titre'], 'resume': pr['resume'], 'lignes': lignes, 'regle': REGLE_FIXE, 'regle_aide': REGLE_AIDE,
            'applique': applique if isinstance(applique, dict) and applique.get('id') == ident else None, 'sans_modele_local': not fournisseurs,
            'droit': {'actuel': droit, 'apres': pr['droit'], 'actuel_libelle': libelle(droit), 'apres_libelle': libelle(pr['droit']), 'change': change,
                      'apercu': apercu(desk, pr['droit']) if change else None, 'version': _etat(desk)['version']},
            'propose': ident == prereglage_du_droit(desk)}


def appliquer(desk, owner, role, data):
    """Sur accord de l'administrateur seulement ; chaque réglage passe par son mécanisme d'origine (versions, journal) ; idempotent par clé."""
    if role != 'administrateur':
        raise Stop('pm56121_role')
    ident = str(data.get('prereglage') or prereglage_du_droit(desk))   # sans préréglage nommé : celui du droit actuel (aucun changement de droit)
    if ident not in PREREGLAGES:
        raise Stop('pm56121_prereglage_inconnu')
    if data.get('accord') is not True:
        raise Stop('pm56121_accord_requis')
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('pm56121_cle')
    deja = desk.settings(PREREGLAGE, None)
    if isinstance(deja, dict) and deja.get('cle') == cle:
        return {'ok': True, 'message': 'Préréglage « %s » déjà appliqué.' % PREREGLAGES[ident]['titre'], 'faits': deja.get('faits', [])}
    pr = PREREGLAGES[ident]
    faits = []
    from . import juridiction56120 as jur
    if jur.droit_cabinet(desk) != pr['droit']:
        # 5.6.121 (lot QA, QA1) : jamais en silence — la confirmation expresse du changement de droit, et la version du réglage AFFICHÉE
        # (pas celle relue ici) ; avant toute autre écriture : un refus ne change rien
        if data.get('droit_confirme') is not True:
            raise Stop('pm56121_droit_a_confirmer')
        try:
            jur.enregistrer_droit_cabinet(desk, owner, role, {'droit': pr['droit'], 'version': data.get('droit_version'), 'cle': cle, 'confirme': True})
        except Stop as ex:
            if str(ex).split(':')[0] == 'version_perimee':
                raise Stop('pm56121_droit_version') from None
            raise
        faits.append('Droit applicable du cabinet : %s.' % PAYS_DROIT.get(pr['droit'], jur.libelle(pr['droit'])))
    fournisseurs, externes, actuelle = _fournisseurs_autorises(desk)
    if fournisseurs and not (actuelle['mode'] == 'auto' and sorted(actuelle['fournisseurs']) == sorted(fournisseurs) and actuelle['preference'] == 'auto'):
        from .politique5682 import save
        save(desk, {'mode': 'auto', 'preference': 'auto', 'fournisseurs': fournisseurs, 'consentement': bool(externes and actuelle['consentement'])}, owner)
        faits.append('Choix du modèle : automatique parmi les modèles autorisés.')
    elif not fournisseurs:
        faits.append('Aucun modèle local n’est encore réglé : le choix du modèle sera automatique dès qu’il le sera.')
    if perimetre(desk)['origine'] != 'choisi':
        marquer_nouveau(desk)
        faits.append('Ce que l’assistant peut lire : à choisir au premier usage (aucun courriel n’est lu en attendant).')
    faits.append('Règle fixe affichée : ' + REGLE_FIXE)
    valeur = {'id': ident, 'par': str(owner or '')[:120], 'le': _maintenant(), 'cle': cle, 'faits': faits,
              'version': int((deja or {}).get('version') or 0) + 1 if isinstance(deja, dict) else 1}
    desk.setting(PREREGLAGE, valeur)
    desk.audit('preferences56121_prereglage', {'id': ident, 'version': valeur['version']})
    return {'ok': True, 'message': 'Préréglage « %s » appliqué.' % pr['titre'], 'faits': faits}


# ================================================================================================ PM4 : ce que le logiciel a retenu de vous
def _droits(desk, owner, role):
    try:
        from .membres5650 import effective_rights
        return effective_rights(desk.c['state_dir'], owner, role)
    except Exception:   # noqa: BLE001 — droits illisibles : aucune modification possible
        return {}


def _table(desk, nom):
    try:
        return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())
    except Exception:   # noqa: BLE001
        return False


def retenu(desk, owner, role, hidden=frozenset()):
    """Préférences retenues visibles par cette personne : ``{'actives', 'retirees', 'en_attente'}`` ; chaque élément : ``id`` (``s:<id>`` pour
    l'apprentissage, ``r:<id>`` pour une règle), texte, portée, dossier, origine, état, version, droits (corriger, retirer, portée)."""
    admin = role == 'administrateur'
    valider = admin or bool(_droits(desk, owner, role).get('valider'))
    out = []
    if _table(desk, 'd51_learned'):
        from .apprentissage5651 import CATEGORIES, STYLE_CATEGORIES
        rows = desk.db.execute("SELECT * FROM d51_learned WHERE status IN ('active','desactivee','annulee') AND ((scope='style' AND scope_value=?) "
                               "OR scope='dossier') ORDER BY updated DESC LIMIT 300", (owner,)).fetchall()
        for r in rows:
            if r['scope'] == 'dossier' and (r['matter'] in hidden or not (admin or r['owner'] == owner)):
                continue
            portee = 'personne' if r['scope'] == 'style' else 'dossier'
            out.append({'id': 's:' + r['id'], 'texte': r['instruction'], 'portee': portee, 'portee_libelle': PORTEES[portee], 'dossier': r['matter'] if portee == 'dossier' else '',
                        'origine': 'Correction apprise' if portee == 'dossier' else 'Votre style', 'categorie': CATEGORIES.get(r['category'], r['category']),
                        'etat': 'active' if r['status'] == 'active' else 'retiree', 'version': r['version'], 'modifiable': True,
                        'portees': ['dossier'] + (['personne'] if r['category'] in STYLE_CATEGORIES else []), 'quand': r['updated']})
    if _table(desk, 'business_rules_v410'):
        rows = desk.db.execute("SELECT * FROM business_rules_v410 WHERE status IN ('active','paused','archived') AND scope IN ('cabinet','matter') "
                               "AND origin NOT IN ('correction5651') ORDER BY updated DESC LIMIT 300").fetchall()
        for r in rows:
            if r['scope'] == 'matter' and r['scope_value'] in hidden:
                continue
            portee = 'cabinet' if r['scope'] == 'cabinet' else 'dossier'
            out.append({'id': 'r:%d' % r['id'], 'texte': r['instruction'], 'portee': portee, 'portee_libelle': PORTEES[portee],
                        'dossier': r['scope_value'] if portee == 'dossier' else '', 'origine': ORIGINES.get(r['origin'], 'Règle du cabinet'), 'categorie': '',
                        'etat': 'active' if r['status'] == 'active' else 'retiree', 'version': r['version'], 'modifiable': valider,
                        'portees': ['cabinet', 'dossier'], 'quand': r['updated']})
    # consignes permanentes du dossier (``pause5629`` : suivies par chaque travail sur ce dossier) ; retirées : gardées pour « Rétablir »
    consignes = role in ('administrateur', 'avocat')
    for cle, valeur in desk.db.execute("SELECT key, value FROM settings WHERE key LIKE 'consignes5629:%' OR key LIKE ?", (RETIREES + '%',)).fetchall():
        retiree = cle.startswith(RETIREES)
        mid = cle[len(RETIREES):] if retiree else cle[len('consignes5629:'):]
        try:
            texte = json.loads(valeur) if valeur else ''
        except ValueError:
            texte = valeur
        texte = str(texte or '').strip()
        if not texte or mid in hidden or mid not in _matters(desk):
            continue
        out.append({'id': 'c:' + mid + (':retiree' if retiree else ''), 'texte': texte, 'portee': 'dossier', 'portee_libelle': PORTEES['dossier'], 'dossier': mid,
                    'origine': 'Consigne permanente', 'categorie': '', 'etat': 'retiree' if retiree else 'active', 'version': 0, 'modifiable': consignes,
                    'portees': ['cabinet', 'dossier'], 'quand': ''})
    # 5.6.121 (lot SVB, SV4) : préférences apprises des corrections (appliquées : annotées ; proposées : à décider ici)
    from . import qualite56121 as qa
    apprises = qa.appris(desk)
    for x in out:
        p = apprises.get(x['id'])
        if p:
            x['origine'] = APPRIS
            x['categorie'] = qa.NATURES.get(p['nature'], '')
            x['appris'] = {'occurrences': p['occurrences'], 'nature': p['nature'], 'preference': p['id']}
    proposees = []
    for p in qa.proposees(desk, owner, role, hidden):
        portees = ['personne', 'dossier'] + (['cabinet'] if valider else [])
        proposees.append({'id': 'q:' + p['id'], 'texte': p['texte'], 'portee': p['portee'], 'portee_libelle': PORTEES[p['portee']], 'dossier': p['dossier'],
                          'origine': APPRIS, 'categorie': qa.NATURES.get(p['nature'], ''), 'etat': 'proposee', 'version': p['version'],
                          'modifiable': p['modifiable'], 'portees': portees, 'quand': p['propose_le'],
                          'appris': {'occurrences': p['occurrences'], 'nature': p['nature'], 'preference': p['id']}})
    for x in out + proposees:
        x['dossier_libelle'] = _libelle_dossier(desk, x['dossier']) if x['dossier'] else ''
    attente = 0
    try:
        from .memoire5688 import en_attente
        attente = len(en_attente(desk, owner, hidden=hidden, limit=100))
    except Exception:   # noqa: BLE001
        pass
    out.sort(key=lambda x: x['quand'], reverse=True)
    resultat = {'actives': [x for x in out if x['etat'] == 'active'], 'retirees': [x for x in out if x['etat'] != 'active'][:50], 'en_attente': attente,
                'proposees': proposees, 'progres': qa.progres(desk, owner)}
    try:   # 5.6.122 (HV13) : fiche de chaque règle du cabinet (auteur, champ, source, réexamen)
        from .apprentissage56122 import completer_retenu
        completer_retenu(desk, resultat)
    except Exception:   # noqa: BLE001
        pass
    return resultat


def _texte(valeur):
    t = re.sub(r'\s+', ' ', str(valeur or '')).strip()
    if not 3 <= len(t) <= 1000:
        raise Stop('pm56121_texte')
    return t


def modifier(desk, owner, role, data, hidden=frozenset()):
    """``id`` (s:… ou r:…), ``action`` (corriger, retirer, retablir, portee), ``texte``, ``portee`` (personne, cabinet, dossier), ``dossier``,
    ``version`` attendue. Chaque changement passe par le mécanisme d'origine ; l'ancienne version est gardée (archivée), jamais effacée."""
    ident = str(data.get('id') or '')
    action = str(data.get('action') or '')
    if action not in ('corriger', 'retirer', 'retablir', 'portee', 'appliquer'):
        raise Stop('pm56121_action')
    if ident.startswith('q:'):   # 5.6.121 (lot SVB) : préférence apprise proposée (mode « après votre accord »)
        from .qualite56121 import decider
        if action == 'retablir':
            raise Stop('pm56121_action')
        out = decider(desk, owner, role, ident[2:], action, data, hidden)
        return _dire_contraire(desk, owner, role, out, hidden)
    if action == 'appliquer':
        raise Stop('pm56121_action')
    if ident.startswith(('s:', 'r:')):
        out = (_modifier_apprentissage if ident.startswith('s:') else _modifier_regle)(desk, owner, role, ident[2:], action, data, hidden)
        from .qualite56121 import apres_modification   # préférence apprise : suit sa règle (corrigée, déplacée, retirée, rétablie) ; jamais bloquant
        apres_modification(desk, ident, action, out.get('id', ''))
        return out if action == 'retirer' else _dire_contraire(desk, owner, role, {'id': ident, **out}, hidden)
    if ident.startswith('c:'):
        return _modifier_consigne(desk, owner, role, ident[2:].split(':', 1)[0], action, data, hidden)
    raise Stop('pm56121_preference_absente')


def _dire_contraire(desk, owner, role, out, hidden):
    """5.6.133 (COR-02) : la consigne est enregistrée ; si elle en contredit une autre, le message le dit et la page demande laquelle suivre."""
    from .consignes133 import avis
    suite = avis(desk, owner, role, out.get('id', ''), hidden) if out.get('id') else ''
    return {**out, 'message': suite} if suite else out


def _modifier_consigne(desk, owner, role, mid, action, data, hidden):
    """Consignes permanentes d'un dossier (``pause5629``) : corriger ; retirer (texte gardé pour « Rétablir », rien n'est perdu) ;
    portée « tout le cabinet » (règle du cabinet ``learning410``) ou un autre dossier (ajoutées à ses consignes)."""
    from . import pause5629
    if role not in ('administrateur', 'avocat'):
        raise Stop('pm56121_preference_droit')
    if mid in hidden or mid not in _matters(desk):
        raise Stop('pm56121_preference_absente')
    actuel = pause5629.consignes(desk, mid).strip()
    garde = str(desk.settings(RETIREES + mid, '') or '').strip()
    if action == 'retablir':
        if not garde:
            raise Stop('pm56121_preference_absente')
        pause5629.set_consignes(desk, mid, (actuel + '\n' + garde).strip() if actuel else garde, owner)
        desk.setting(RETIREES + mid, '')
        return {'ok': True, 'message': 'Préférence rétablie.'}
    if not actuel:
        raise Stop('pm56121_preference_absente')
    if action == 'corriger':
        pause5629.set_consignes(desk, mid, _texte(data.get('texte')), owner)
        return {'ok': True, 'id': 'c:' + mid, 'message': 'Préférence corrigée.'}
    nouvel_id = ''
    if action == 'portee':
        cible = str(data.get('portee') or '')
        if cible == 'cabinet':
            from .learning410 import save_rule
            nouvel_id = 'r:%d' % save_rule(desk, 'cabinet', '', 'all', 'other', actuel[:2000], 'preferences56121', 'c:' + mid)['id']
        elif cible == 'dossier':
            autre = str(data.get('dossier') or '')
            if autre == mid or autre not in _matters(desk) or autre in hidden:
                raise Stop('pm56121_dossier')
            existant = pause5629.consignes(desk, autre).strip()
            pause5629.set_consignes(desk, autre, (existant + '\n' + actuel).strip() if existant else actuel, owner)
            nouvel_id = 'c:' + autre
        else:
            raise Stop('pm56121_portee')
    desk.setting(RETIREES + mid, (garde + '\n' + actuel).strip() if garde else actuel)   # gardé, jamais perdu
    pause5629.set_consignes(desk, mid, '', owner)
    desk.audit('preferences56121_preference', {'source': 'consignes', 'action': action, 'dossier': mid, 'nouvelle': nouvel_id})
    if action == 'retirer':
        return {'ok': True, 'message': 'Préférence retirée : elle ne s’applique plus (elle reste dans « Retirées »).'}
    return {'ok': True, 'id': nouvel_id, 'message': 'Portée changée.'}


def _version(row, data):
    attendue = data.get('version')
    if attendue not in (None, '') and str(attendue) != str(row['version']):
        raise Stop('pm56121_version')


def _modifier_apprentissage(desk, owner, role, ident, action, data, hidden):
    from . import apprentissage5651 as ap
    admin = role == 'administrateur'
    ap.ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM d51_learned WHERE id=?', (ident,)).fetchone()
    if not row or row['scope'] not in ('style', 'dossier') or (row['scope'] == 'dossier' and row['matter'] in hidden):
        raise Stop('pm56121_preference_absente')
    if (row['scope'] == 'style' and row['scope_value'] != owner) or (row['scope'] == 'dossier' and not (admin or row['owner'] == owner)):
        raise Stop('pm56121_preference_droit')
    _version(row, data)
    mid = row['matter'] if row['scope'] == 'dossier' else None
    if action == 'retirer':
        ap.set_status(desk, ident, owner, 'annulee', admin, mid, row['version'])
        return {'ok': True, 'message': 'Préférence retirée : elle ne s’applique plus (elle reste dans « Retirées »).'}
    if action == 'retablir':
        ap.set_status(desk, ident, owner, 'active', admin, mid, row['version'])
        return {'ok': True, 'message': 'Préférence rétablie.'}
    if action == 'corriger':
        texte = _texte(data.get('texte'))
        portee, dossier = ('style', '') if row['scope'] == 'style' else ('dossier', row['matter'])
    else:
        cible = str(data.get('portee') or '')
        texte = row['instruction']
        if cible == 'personne':
            if row['category'] not in ap.STYLE_CATEGORIES:
                raise Stop('pm56121_portee_faits')
            portee, dossier = 'style', row['matter']
        elif cible == 'dossier':
            dossier = str(data.get('dossier') or '')
            if dossier not in _matters(desk) or dossier in hidden:
                raise Stop('pm56121_dossier')
            portee = 'dossier'
        else:
            raise Stop('pm56121_portee')
    try:
        neuve = ap.learn(desk, owner, {'portee': portee, 'categorie': row['category'], 'consigne': texte, 'matter': dossier,
                                       'avant': row['before'], 'apres': row['after'] if action == 'portee' else ''})
    except Stop as ex:
        if str(ex) == 'correction_factuelle_hors_style':
            raise Stop('pm56121_portee_faits') from None
        raise
    ap.set_status(desk, ident, owner, 'annulee', admin, mid, row['version'])
    desk.audit('preferences56121_preference', {'source': 'apprentissage', 'action': action, 'ancienne': ident, 'nouvelle': neuve['id']})
    return {'ok': True, 'id': 's:' + neuve['id'], 'message': 'Préférence corrigée.' if action == 'corriger' else 'Portée changée.'}


def _modifier_regle(desk, owner, role, ident, action, data, hidden):
    from . import learning410 as lr
    if role != 'administrateur' and not _droits(desk, owner, role).get('valider'):
        raise Stop('pm56121_preference_droit')
    lr.ensure_schema(desk)
    try:
        row = desk.db.execute('SELECT * FROM business_rules_v410 WHERE id=?', (int(ident),)).fetchone()
    except ValueError:
        row = None
    if not row or row['scope'] not in ('cabinet', 'matter') or (row['scope'] == 'matter' and row['scope_value'] in hidden):
        raise Stop('pm56121_preference_absente')
    _version(row, data)
    if action == 'retirer':
        lr.set_rule_status(desk, row['id'], 'archived')
        return {'ok': True, 'message': 'Préférence retirée : elle ne s’applique plus (elle reste dans « Retirées »).'}
    if action == 'retablir':
        lr.set_rule_status(desk, row['id'], 'active')
        return {'ok': True, 'message': 'Préférence rétablie.'}
    scope, valeur, texte = row['scope'], row['scope_value'], row['instruction']
    if action == 'corriger':
        texte = _texte(data.get('texte'))
    else:
        cible = str(data.get('portee') or '')
        if cible == 'cabinet':
            scope, valeur = 'cabinet', ''
        elif cible == 'dossier':
            valeur = str(data.get('dossier') or '')
            if valeur not in _matters(desk) or valeur in hidden:
                raise Stop('pm56121_dossier')
            scope = 'matter'
        else:
            raise Stop('pm56121_portee')
    neuve = lr.save_rule(desk, scope, valeur, row['purpose'], row['rule_type'], texte, 'preferences56121', 'r:%d' % row['id'])
    if neuve['id'] != row['id']:
        lr.set_rule_status(desk, row['id'], 'archived')
    desk.audit('preferences56121_preference', {'source': 'regle', 'action': action, 'ancienne': row['id'], 'nouvelle': neuve['id']})
    return {'ok': True, 'id': 'r:%d' % neuve['id'], 'message': 'Préférence corrigée.' if action == 'corriger' else 'Portée changée.'}
