"""5.6.118 (lot M) : Open WebUI réglé depuis AxiorHub — connecteurs MCP tenus à jour, AxiorHub dans « Intégrations », clés des registres
jamais recopiées, Open WebUI réglé tout seul sur le moteur local (lot E).

Pas de second mécanisme : ce module complète les étapes de ``openwebui_reglage56112`` (appelées par la synchronisation automatique de
``conversations56112`` et par ``configure-openwebui.py``) et fournit la partie « Connecteurs, AxiorHub et moteur local » de Paramètres ›
Open WebUI.

**Marque d'AxiorHub dans Open WebUI.** Ce qu'AxiorHub crée porte sa marque et le souvenir de ce qu'il a écrit (empreintes, jamais une clé) :
serveur d'outils MCP ``info.id`` « axiorhub-… » et ``info.axiorhub`` ; connexion du moteur local ``OPENAI_API_CONFIGS[i].axiorhub`` ;
connexion Ollama ``OLLAMA_API_CONFIGS[i].axiorhub`` ; modèle « AxiorHub Avocat » ``meta.axiorhub``. Règle unique : AxiorHub n'écrit une
valeur que si SA valeur a changé depuis son dernier passage ET que la valeur d'Open WebUI est encore celle qu'il avait écrite. Un réglage
changé à la main dans Open WebUI n'est donc jamais défait ; relancer ne crée aucun doublon ; rien n'est jamais supprimé (désactivé
seulement). Un objet sans souvenir (créé par la 5.6.112) est repris une fois.

- **M1** : connecteur actif dans AxiorHub → serveur d'outils ajouté ou tenu à jour (adresse, jeton changé → remplacé) ; connecteur coupé ou
  retiré → désactivé ; un serveur ajouté par le cabinet (sans la marque) n'est jamais touché, même à la même adresse.
- **M2** : connecteurs OAuth jamais recopiés (autorisation personnelle) ; Paramètres › Open WebUI dit à chacun lesquels relier, avec
  l'adresse à saisir.
- **M3** : AxiorHub (serveur MCP du connecteur Claude, 5.6.75 : pseudonymisation, dossiers réservés et correspondance entre avocats jamais
  transmis, « préparer, jamais envoyer ») proposé comme serveur d'outils MCP (``info.id`` ``axiorhub.pilote``, OAuth 2.1), à côté de l'outil
  Python qui reste installé ; DÉSACTIVÉ tant que la qualification sur Open WebUI 0.13.5 n'est pas faite. « Préparer la qualification » relève
  ce qui se vérifie d'ici ; le reste (appel des outils par le modèle, droits de chaque compte) se vérifie sur un vrai Open WebUI.
- **M4** : clés des registres et des bases juridiques jamais recopiées : les connecteurs du catalogue des sources juridiques (et tout
  connecteur de registre) ne sont pas recopiés — Open WebUI les interroge par l'outil AxiorHub, sous le mode local strict, l'anonymisation,
  le journal des sorties et les crédits Infogreffe ; et chaque requête vers Open WebUI est contrôlée : une requête qui contiendrait une de ces
  clés n'est pas envoyée (``Client.interdites``).
- **M5** : moteur local retenu pour l'assistant (``choix_modele56109``, fonction « assistant ») → connexion « compatible OpenAI » ajoutée ou
  tenue à jour (adresse vue depuis Open WebUI, comme Ollama ; clé lue au coffre, jamais affichée) ; connexion Ollama ni supprimée ni
  modifiée (désactivée seulement si l'administrateur le choisit) ; « AxiorHub Avocat » rebasé sur le modèle retenu, invite système complétée
  par une variante courte pour les modèles Qwen locaux ; outils intégrés d'Unsloth coupés par les paramètres du modèle (``custom_params`` :
  ``enable_tools: false``). Retour à Ollama : la même synchronisation en sens inverse, rien de supprimé.

Réglages : ``openwebui56118:choix`` (administrateur : proposer AxiorHub, qualification, désactiver Ollama, adresse vue depuis Open WebUI) et
``openwebui56118:etat`` (dernière synchronisation). Aucune table. Aucun appel réseau à l'affichage.
"""
from datetime import datetime, timezone
import hashlib
from html import escape as e
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .common import Stop

CLE_CHOIX = 'openwebui56118:choix'
CLE_ETAT = 'openwebui56118:etat'
MARQUE = 'axiorhub-'
SERVEUR_ID = 'axiorhub.pilote'          # « . » : jamais produit par ``marque`` (aucune collision avec un connecteur)
VERSION_CIBLE = '0.13.5'
# M4 : registres et bases juridiques reconnus aussi par leur nom ou leur adresse (en plus du catalogue ``sources5632``)
REGISTRES = ('pappers', 'infogreffe', 'legifrance', 'judilibre', 'piste.gouv', 'inpi', 'bodacc', 'societe.com', 'annuaire-entreprises',
             'entreprise.api.gouv', 'opencorporates', 'companies-house', 'justicelibre')
CHOIX_DEFAUT = {'proposer': False, 'qualifie': False, 'desactiver_ollama': False, 'adresse_vue': '', 'url_serveur': '', 'revision': 0,
                'qualification': {}}
ADRESSE_RX = re.compile(r'^https?://[A-Za-z0-9.\-\[\]:]{1,200}(?:/v1)?$')
# variante courte de l'invite pour les modèles Qwen locaux (moteur local ou Ollama) : appel des outils, format, raisonnement visible coupé
VARIANTE_QWEN = ('\n\n## Consignes pour un modèle Qwen local\n'
                 '- Appelle un outil AxiorHub dès que la réponse dépend des dossiers, courriels, échéances, agenda ou documents du cabinet ; '
                 'n’invente jamais le résultat d’un outil.\n'
                 '- Un appel d’outil à la fois, avec des arguments exacts ; lis le résultat avant de répondre.\n'
                 '- Réponds en français, en phrases courtes ; titres et listes quand ils aident ; cite les pièces et les dates exactes.\n'
                 '- Ne montre pas ton raisonnement : donne directement la réponse.\n')
MARQUE_VARIANTE = '## Consignes pour un modèle Qwen local'

ETATS = {
    'actif': 'Recopié, actif dans Open WebUI',
    'sans_jeton': 'Recopié, désactivé : jeton à saisir dans Open WebUI',
    'jeton_remplace': 'Recopié, jeton remplacé',
    'garde_cabinet': 'Recopié ; réglage changé à la main dans Open WebUI, gardé',
    'desactive': 'Désactivé dans Open WebUI (coupé ou retiré dans AxiorHub), jamais supprimé',
    'cabinet': 'Déjà présent dans Open WebUI (ajouté par le cabinet), non touché',
    'source': 'Reste dans AxiorHub : source juridique ou registre, interrogé par l’outil AxiorHub',
    'oauth': 'À relier vous-même dans Open WebUI (OAuth)',
    'coupe': 'Coupé dans AxiorHub',
    'non_synchronise': 'Pas encore synchronisé',
}
ETATS_SERVEUR = {'non_propose': 'Non proposé', 'propose': 'Proposé, désactivé tant que la qualification n’est pas faite',
                 'actif': 'Qualifié, actif dans Open WebUI', 'garde_cabinet': 'Réglage changé à la main dans Open WebUI, gardé'}
POINTS = {'version': 'Version d’Open WebUI', 'verification': 'Open WebUI joint le serveur MCP d’AxiorHub',
          'connecteur': 'Serveur MCP d’AxiorHub activé (connecteur Claude)', 'retour': 'Adresse de retour OAuth d’Open WebUI admise',
          'outils': 'Appel des outils par le modèle', 'droits': 'Droits de chaque compte respectés'}
ETATS_POINT = {'ok': 'vérifié', 'echec': 'non conforme', 'manuel': 'à vérifier sur un vrai Open WebUI 0.13.5'}
DETAILS = {
    'version_ok': 'Open WebUI 0.13.5, version de la qualification.',
    'version_autre': 'Autre version d’Open WebUI : la qualification porte sur la 0.13.5.',
    'version_inconnue': 'Version d’Open WebUI non lue.',
    'verification_ok': 'Open WebUI a joint l’adresse du serveur MCP d’AxiorHub.',
    'verification_echec': 'Open WebUI n’a pas pu joindre le serveur MCP d’AxiorHub.',
    'connecteur_ok': 'Le serveur MCP d’AxiorHub répond en HTTPS sur ce serveur.',
    'connecteur_inactif': 'Serveur MCP d’AxiorHub non activé (Paramètres › Modèles d’IA, connecteur Claude) ou version poste.',
    'retour_ok': 'L’adresse de retour d’Open WebUI est admise par AxiorHub.',
    'retour_refuse': 'Le serveur MCP d’AxiorHub n’admet aujourd’hui que les adresses de retour de Claude : celle d’Open WebUI reste à ouvrir après qualification.',
    'manuel_outils': 'Dans Open WebUI, un modèle doit appeler un outil d’AxiorHub et recevoir une réponse pseudonymisée.',
    'manuel_droits': 'Avec deux comptes, chacun ne doit voir que ses dossiers ; dossiers réservés et correspondance entre avocats jamais transmis.',
}
MESSAGES = {
    'valeur_invalide': 'Valeur refusée pour ce réglage.',
    'adresse_invalide': 'Adresse refusée : de la forme http://hôte:port ou https://hôte:port, sans identifiant ni paramètre.',
    'conflit_de_revision': 'Les réglages ont changé depuis l’affichage de la page : rechargez-la.',
    'qualification_incomplete': 'Qualification incomplète : lancez « Préparer la qualification » ; chaque point vérifiable d’ici doit être conforme.',
    'serveur_non_disponible': 'Le serveur MCP d’AxiorHub n’existe que sur la version serveur, publiée en HTTPS.',
}
STATUTS = {'valeur_invalide': '400 Bad Request', 'adresse_invalide': '400 Bad Request', 'conflit_de_revision': '409 Conflict',
           'qualification_incomplete': '409 Conflict', 'serveur_non_disponible': '409 Conflict'}
TEXTES = {
    'enregistre': 'Réglages enregistrés.',
    'enregistre_applique': 'Réglages enregistrés et appliqués dans Open WebUI.',
    'enregistre_plus_tard': 'Réglages enregistrés : ils seront appliqués à la prochaine synchronisation.',
    'qualification_preparee': 'Qualification préparée : voir chaque point ci-dessous.',
}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def empreinte(valeur):
    """Empreinte courte d'une valeur écrite dans Open WebUI (le souvenir ne garde jamais une clé ni un texte long)."""
    return hashlib.sha256(json.dumps(valeur, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:16]


def marque(cid):
    """Identifiant ``info.id`` d'un connecteur recopié (même forme que la 5.6.112 : les serveurs déjà créés sont reconnus)."""
    return MARQUE + re.sub(r'[^a-z0-9-]', '-', str(cid or '').lower())[:40]


# ================================================================================================ connecteurs (M1, M2, M4)
def est_source_juridique(item):
    """M4 : connecteur du catalogue des sources juridiques (``sources5632``), adaptateur intégré, ou registre reconnu à son nom ou son adresse."""
    if not isinstance(item, dict):
        return False
    point = str(item.get('endpoint') or '')
    if point.startswith('integre:'):
        return True
    try:
        from .sources5632 import PROVIDERS
        if str(item.get('provider') or item.get('slug') or '') in PROVIDERS:
            return True
    except Exception:   # noqa: BLE001 — catalogue illisible : le nom et l'adresse suffisent
        pass
    texte = ' '.join(str(item.get(k) or '') for k in ('id', 'name', 'provider', 'slug')).lower() + ' ' + (urlsplit(point).hostname or '').lower()
    return any(r in texte for r in REGISTRES)


def _auth(item):
    a = str(item.get('auth_type') or '')
    return 'none' if a in ('', 'none') else 'bearer' if a == 'bearer' else 'oauth'


def inventaire(extensions):
    """Tous les connecteurs d'AxiorHub qui ont une adresse, avec leur sort dans Open WebUI : ``recopie`` (actif, recopié), ``oauth`` (à relier
    soi-même), ``source`` (reste dans AxiorHub), ``coupe`` (coupé dans AxiorHub). Aucun secret."""
    out = []
    for item in (extensions or {}).values():
        if not isinstance(item, dict) or item.get('kind') != 'connector' or not item.get('endpoint'):
            continue
        genre = ('source' if est_source_juridique(item) else 'coupe' if not item.get('enabled') else
                 'oauth' if _auth(item) == 'oauth' else 'recopie')
        out.append({'id': str(item.get('id') or ''), 'nom': str(item.get('name') or item.get('id') or ''), 'url': str(item['endpoint']),
                    'auth': _auth(item), 'genre': genre})
    return sorted(out, key=lambda x: (x['nom'].lower(), x['id']))


def oauth(extensions):
    """M2 : connecteurs OAuth actifs, à relier par chacun dans Open WebUI (nom et adresse à saisir)."""
    return [{'id': c['id'], 'nom': c['nom'], 'url': c['url']} for c in inventaire(extensions) if c['genre'] == 'oauth']


def _souvenir(objet):
    s = objet.get('axiorhub') if isinstance(objet, dict) else None
    return dict(s) if isinstance(s, dict) else None


def _ecrire_si(actuel, voulu, souvenir, cle):
    """Règle unique : (écrire ?, gardé à la main ?). Sans souvenir : repris (écrit). Avec souvenir : écrit seulement si la valeur
    d'Open WebUI est encore celle écrite par AxiorHub ; sinon gardée."""
    if souvenir is None or cle not in souvenir:
        return actuel != voulu, False
    if empreinte(actuel) != souvenir[cle]:
        return False, True
    return actuel != voulu, False


def mcp(client, connecteurs, cles, ecartes=()):
    """M1 : serveurs d'outils MCP d'Open WebUI tenus à jour d'après les connecteurs actifs d'AxiorHub (voir l'en-tête du module).
    ``connecteurs`` : ``openwebui_reglage56112.connecteurs_mcp`` (actifs, ni OAuth, ni source juridique) ; ``cles`` : jetons acceptés."""
    from .openwebui_reglage56112 import _resultat
    data = client.exiger('GET', '/api/v1/configs/tool_servers') or {}
    liste = [dict(x) if isinstance(x, dict) else x for x in (data.get('TOOL_SERVER_CONNECTIONS') or [])]
    marques = {}
    for i, x in enumerate(liste):
        ident = str(((x or {}).get('info') or {}).get('id') or '') if isinstance(x, dict) else ''
        if ident.startswith(MARQUE) and ident != SERVEUR_ID and ident not in marques:
            marques[ident] = i
    cabinet = {str(x.get('url')) for x in liste if isinstance(x, dict) and not str((x.get('info') or {}).get('id') or '').startswith(MARQUE)}
    elements, ajouts, changes, desactives = {}, [], [], []
    voulus = set()
    for c in connecteurs:
        ident = marque(c['id'])
        voulus.add(ident)
        cle = cles.get(c['id'], '') if c['auth'] == 'bearer' else ''
        if ident not in marques:
            if c['url'] in cabinet:
                elements[c['id']] = {'etat': 'cabinet', 'actif': True}
                continue
            enable = c['auth'] == 'none' or bool(cle)
            souvenir = {'url': empreinte(c['url']), 'key': empreinte(cle), 'enable': empreinte(enable)}
            liste.append({'url': c['url'], 'path': '', 'type': 'mcp', 'auth_type': 'bearer' if cle else 'none', 'key': cle,
                          'config': {'enable': enable},
                          'info': {'id': ident, 'name': c['nom'], 'description': 'Connecteur MCP repris d’AxiorHub Pilote', 'axiorhub': souvenir}})
            ajouts.append(c['nom'] + ('' if enable else ' (désactivé : jeton à saisir dans Open WebUI)'))
            elements[c['id']] = {'etat': 'actif' if enable else 'sans_jeton', 'actif': enable}
            continue
        x = liste[marques[ident]]
        info = dict(x.get('info') or {})
        souvenir = _souvenir(info)
        config = dict(x.get('config') or {})
        nouveau = dict(souvenir or {})
        modifie, garde, etat = False, False, ''
        ecrire, g = _ecrire_si(str(x.get('url') or ''), c['url'], souvenir, 'url')
        garde = garde or g
        if ecrire:
            x['url'] = c['url']
            modifie = True
        if not g:
            nouveau['url'] = empreinte(x['url'])
        if cle:   # jeton connu d'AxiorHub (accord donné) : jeton changé dans AxiorHub → remplacé, sauf jeton changé à la main dans Open WebUI
            ecrire, g = _ecrire_si(str(x.get('key') or ''), cle, souvenir, 'key')
            garde = garde or g
            if ecrire:
                x['key'], x['auth_type'] = cle, 'bearer'
                modifie, etat = True, 'jeton_remplace'
            if not g:
                nouveau['key'] = empreinte(cle)
        enable = c['auth'] == 'none' or bool(cle) or bool(x.get('key'))   # sans jeton transmis, un jeton saisi dans Open WebUI est gardé
        ecrire, g = _ecrire_si(config.get('enable', True) is not False, enable, souvenir, 'enable')
        garde = garde or g
        if ecrire:
            config['enable'] = enable
            x['config'] = config
            modifie = True
        if not g:
            nouveau['enable'] = empreinte(enable)
        if nouveau != souvenir:
            info['axiorhub'] = nouveau
            x['info'] = info
            modifie = True
        actif = config.get('enable', True) is not False
        if modifie:
            changes.append(c['nom'])
        elements[c['id']] = {'etat': 'garde_cabinet' if garde else (etat or ('actif' if actif else 'sans_jeton')), 'actif': actif}
    retires = []
    for ident, i in marques.items():   # connecteur coupé ou retiré dans AxiorHub (ou devenu source juridique, M4) : désactivé, jamais supprimé
        if ident in voulus:
            continue
        x = liste[i]
        info = dict(x.get('info') or {})
        souvenir = _souvenir(info)
        config = dict(x.get('config') or {})
        ecrire, g = _ecrire_si(config.get('enable', True) is not False, False, souvenir, 'enable')
        if ecrire:
            config['enable'] = False
            x['config'] = config
            desactives.append(str(info.get('name') or ident))
        if not g and (souvenir or {}).get('enable') != empreinte(False):
            info['axiorhub'] = dict(souvenir or {}, enable=empreinte(False))
            x['info'] = info
            if not ecrire:
                changes.append(str(info.get('name') or ident))
        retires.append({'id': ident, 'nom': str(info.get('name') or ident), 'actif': config.get('enable', True) is not False,
                        'etat': 'garde_cabinet' if g else 'desactive'})
    if ajouts or changes or desactives:
        client.exiger('POST', '/api/v1/configs/tool_servers', {'TOOL_SERVER_CONNECTIONS': liste})
    note = (' Connecteurs OAuth à relier dans Open WebUI : %s.' % ', '.join(ecartes)) if ecartes else ''
    if desactives:
        note = ' Désactivés (coupés ou retirés dans AxiorHub, jamais supprimés) : %s.' % ', '.join(desactives) + note
    if ajouts:
        r = _resultat('mcp', 'fait', 'Connecteurs MCP ajoutés : ' + ', '.join(ajouts) + '.' + (' Mis à jour : %s.' % ', '.join(changes) if changes else '') + note)
    elif changes or desactives:
        r = _resultat('mcp', 'fait', ('Connecteurs MCP mis à jour : %s.' % ', '.join(changes) if changes else 'Connecteurs MCP tenus à jour.') + note)
    elif connecteurs or marques:
        r = _resultat('mcp', 'a_jour', 'Connecteurs MCP déjà à jour.' + note)
    else:
        r = _resultat('mcp', 'saute', 'Aucun connecteur MCP actif dans AxiorHub.' + note)
    r['elements'], r['retires'] = elements, retires
    return r


# ================================================================================================ AxiorHub comme serveur MCP (M3)
def serveur_mcp(client, s):
    """Entrée ``axiorhub.pilote`` des serveurs d'outils : ajoutée si l'administrateur la propose, ACTIVÉE seulement une fois qualifiée ;
    retirée de la proposition : désactivée (jamais supprimée). ``None`` quand rien n'existe ni n'est proposé."""
    from .openwebui_reglage56112 import _resultat
    s = s if isinstance(s, dict) else {}
    propose, url = bool(s.get('proposer')) and bool(s.get('url')), str(s.get('url') or '')
    data = client.exiger('GET', '/api/v1/configs/tool_servers') or {}
    liste = [dict(x) if isinstance(x, dict) else x for x in (data.get('TOOL_SERVER_CONNECTIONS') or [])]
    i = next((n for n, x in enumerate(liste) if isinstance(x, dict) and str((x.get('info') or {}).get('id') or '') == SERVEUR_ID), None)
    enable = propose and bool(s.get('qualifie'))
    if i is None:
        if not propose:
            return None
        liste.append({'url': url, 'path': '', 'type': 'mcp', 'auth_type': 'oauth_2.1', 'key': '', 'config': {'enable': enable},
                      'info': {'id': SERVEUR_ID, 'name': 'AxiorHub Pilote (serveur MCP)',
                               'description': 'Dossiers du cabinet par le serveur MCP d’AxiorHub (pseudonymisation, préparer sans jamais envoyer)',
                               'axiorhub': {'url': empreinte(url), 'enable': empreinte(enable)}}})
        client.exiger('POST', '/api/v1/configs/tool_servers', {'TOOL_SERVER_CONNECTIONS': liste})
        r = _resultat('serveur_mcp', 'fait', 'AxiorHub proposé comme serveur d’outils MCP d’Open WebUI (%s), à côté de l’outil AxiorHub%s.'
                      % (url, '' if enable else ', désactivé tant que la qualification n’est pas faite'))
        r['serveur'] = {'etat': 'actif' if enable else 'propose', 'actif': enable}
        return r
    x = liste[i]
    info = dict(x.get('info') or {})
    souvenir = _souvenir(info)
    config = dict(x.get('config') or {})
    nouveau, modifie, garde = dict(souvenir or {}), False, False
    if propose:
        ecrire, g = _ecrire_si(str(x.get('url') or ''), url, souvenir, 'url')
        garde = garde or g
        if ecrire:
            x['url'], modifie = url, True
        if not g:
            nouveau['url'] = empreinte(url)
    ecrire, g = _ecrire_si(config.get('enable', True) is not False, enable, souvenir, 'enable')
    garde = garde or g
    if ecrire:
        config['enable'], x['config'], modifie = enable, config, True
    if not g:
        nouveau['enable'] = empreinte(enable)
    if nouveau != souvenir:
        info['axiorhub'], x['info'], modifie = nouveau, info, True
    actif = config.get('enable', True) is not False
    etat = 'garde_cabinet' if garde else ('actif' if actif else ('propose' if propose else 'non_propose'))
    if modifie:
        client.exiger('POST', '/api/v1/configs/tool_servers', {'TOOL_SERVER_CONNECTIONS': liste})
        r = _resultat('serveur_mcp', 'fait', 'Serveur MCP d’AxiorHub dans Open WebUI : %s.' % ETATS_SERVEUR[etat].lower())
    else:
        r = _resultat('serveur_mcp', 'a_jour', 'Serveur MCP d’AxiorHub dans Open WebUI déjà à jour (%s).' % ETATS_SERVEUR[etat].lower())
    r['serveur'] = {'etat': etat, 'actif': actif}
    return r


# ================================================================================================ moteur local (M5)
def moteur_retenu(config):
    """``{'connu', 'actif', 'famille', 'modele', 'url', 'secret_file', 'reflexion'}`` : le moteur local est « retenu » quand il est activé ET
    choisi pour la fonction « assistant » (tableau « Modèles locaux et routage »). Aucun appel réseau, aucune clé lue."""
    try:
        from . import moteur56118 as M
        f = M.fournisseur(config)
    except Exception:   # noqa: BLE001
        f = None
    if not f:
        return {'connu': False, 'actif': False}
    try:
        from .choix_modele56109 import choix_de
        choix = choix_de(config, 'assistant') or {}
    except Exception:   # noqa: BLE001 — choix illisible : Ollama (jamais plus large)
        choix = {}
    actif = bool(f.get('enabled')) and choix.get('connexion') == 'moteur_local'
    return {'connu': True, 'actif': actif, 'famille': str(f.get('famille') or ''), 'modele': str(choix.get('modele') or f.get('model') or ''),
            'url': str(f.get('url') or ''), 'secret_file': str(f.get('secret_file') or ''), 'reflexion': str(f.get('reflexion') or 'desactivee')}


def adresse_vue(url, imposee=''):
    """Adresse du moteur vue depuis Open WebUI (``…/v1``) : celle donnée par l'administrateur, sinon le même traitement que pour Ollama
    (une adresse de bouclage d'AxiorHub n'est pas celle du conteneur d'Open WebUI : host.docker.internal)."""
    from .openwebui_reglage56112 import vu_depuis_conteneur
    base = str(imposee or '').strip().rstrip('/') or vu_depuis_conteneur(url)
    if not base:
        return ''
    return base if base.endswith('/v1') else base + '/v1'


def params_moteur(config):
    """Paramètres propres au moteur local posés sur ses modèles dans Open WebUI (``custom_params``, valeurs JSON en texte comme les saisit
    Open WebUI) : outils intégrés d'Unsloth coupés (Open WebUI n'a pas le « Refuser » d'AxiorHub : décisions 5 et 6 appliquées par la
    connexion), raisonnement visible coupé si AxiorHub le coupe."""
    m = moteur_retenu(config)
    if not m.get('connu'):
        return {}
    out = {}
    if m['reflexion'] != 'activee':
        out['chat_template_kwargs'] = '{"enable_thinking": false}'
    if m['famille'] == 'unsloth':
        out['enable_tools'] = 'false'
        if m['reflexion'] != 'activee':
            out['enable_thinking'] = 'false'
    return out


def entrees_moteur(config, choix=None):
    """Entrée ``moteur`` de la synchronisation : adresse vue depuis Open WebUI et clé lue au coffre (jamais affichée, jamais dans le
    souvenir ni l'empreinte de la synchronisation)."""
    m = moteur_retenu(config)
    choix = choix if isinstance(choix, dict) else {}
    if not m.get('connu'):
        return {'connu': False, 'actif': False, 'desactiver_ollama': bool(choix.get('desactiver_ollama'))}
    cle = ''
    if m['secret_file']:
        try:
            from .common import read_secret
            cle = read_secret(m['secret_file'])
        except (Stop, OSError):
            cle = ''
    return {'connu': True, 'actif': m['actif'], 'famille': m['famille'], 'modele': m['modele'], 'url': adresse_vue(m['url'], choix.get('adresse_vue')),
            'cle': cle, 'desactiver_ollama': bool(choix.get('desactiver_ollama'))}


def moteur(client, m, ollama_url=''):
    """Étape ``moteur`` : connexion « compatible OpenAI » du moteur local tenue à jour (actif) ou désactivée (retour à Ollama) ; connexion
    Ollama désactivée seulement sur choix de l'administrateur, réactivée au retour si AxiorHub l'avait désactivée. ``None`` : rien à faire."""
    from .openwebui_reglage56112 import _resultat
    m = m if isinstance(m, dict) else {}
    actif = bool(m.get('actif')) and bool(m.get('url'))
    config = client.exiger('GET', '/openai/config') or {}
    urls = list(config.get('OPENAI_API_BASE_URLS') or [])
    keys = list(config.get('OPENAI_API_KEYS') or [])
    confs = {str(k): dict(v) if isinstance(v, dict) else v for k, v in dict(config.get('OPENAI_API_CONFIGS') or {}).items()}
    while len(keys) < len(urls):
        keys.append('')
    i = next((n for n in range(len(urls)) if (_souvenir(confs.get(str(n)) or {}) or {}).get('id') == 'moteur_local'), None)
    faites, garde, change = [], False, False
    connexion = ''
    if actif:
        url, cle = str(m['url']), str(m.get('cle') or '')
        if i is None and url in urls:
            connexion = 'cabinet'      # même adresse ajoutée par le cabinet : gardée telle quelle, pas de doublon
            faites.append('connexion à la même adresse déjà ajoutée par le cabinet, gardée telle quelle')
        elif i is None:
            urls.append(url)
            keys.append(cle)
            confs[str(len(urls) - 1)] = {'enable': True, 'tags': [], 'prefix_id': '', 'model_ids': [], 'connection_type': 'local',
                                         'axiorhub': {'id': 'moteur_local', 'url': empreinte(url), 'key': empreinte(cle), 'enable': empreinte(True)}}
            change, connexion = True, 'ajoutee'
            faites.append('connexion compatible OpenAI ajoutée (adresse vue depuis Open WebUI : %s ; clé lue au coffre d’AxiorHub)' % url)
        else:
            c = dict(confs.get(str(i)) or {})
            souvenir = _souvenir(c)
            nouveau = dict(souvenir or {})
            champs = [('url', urls[i], url), ('enable', c.get('enable', True) is not False, True)]
            if cle:   # clé illisible au coffre : celle d'Open WebUI est gardée (jamais remplacée par une absence)
                champs.insert(1, ('key', keys[i], cle))
            for cle_s, actuel, voulu in champs:
                ecrire, g = _ecrire_si(actuel, voulu, souvenir, cle_s)
                garde = garde or g
                if ecrire:
                    change = True
                    if cle_s == 'url':
                        urls[i] = url
                    elif cle_s == 'key':
                        keys[i] = cle
                    else:
                        c['enable'] = True
                if not g:
                    nouveau[cle_s] = empreinte(voulu)
            if nouveau != souvenir:
                c['axiorhub'] = dict(nouveau, id='moteur_local')
                change = True
            confs[str(i)] = c
            connexion = 'garde_cabinet' if garde else ('mise_a_jour' if change else 'a_jour')
            if change:
                faites.append('connexion compatible OpenAI mise à jour (adresse vue depuis Open WebUI : %s)' % urls[i])
        if change and not config.get('ENABLE_OPENAI_API'):
            config['ENABLE_OPENAI_API'] = True
    elif i is not None:
        c = dict(confs.get(str(i)) or {})
        souvenir = _souvenir(c)
        ecrire, g = _ecrire_si(c.get('enable', True) is not False, False, souvenir, 'enable')
        if ecrire:
            c['enable'] = False
            faites.append('connexion du moteur local désactivée (retour à Ollama, rien de supprimé)')
        if not g and (souvenir or {}).get('enable') != empreinte(False):
            c['axiorhub'] = dict(souvenir or {}, enable=empreinte(False), id='moteur_local')
        if c != confs.get(str(i)):
            confs[str(i)], change = c, True
        connexion = 'garde_cabinet' if g else 'desactivee'
    if change:
        client.exiger('POST', '/openai/config/update', {'ENABLE_OPENAI_API': bool(config.get('ENABLE_OPENAI_API')), 'OPENAI_API_BASE_URLS': urls,
                                                        'OPENAI_API_KEYS': keys, 'OPENAI_API_CONFIGS': confs})
    ollama = _ollama(client, ollama_url, actif and bool(m.get('desactiver_ollama')), faites)
    if not actif and i is None and ollama is None:
        return None
    if actif:
        tete = 'Moteur local retenu (modèle %s)' % (m.get('modele') or '?')
    else:
        tete = 'Retour à Ollama'
    if ollama in (None, 'gardee'):
        faites.append('connexion Ollama gardée telle quelle')
    r = _resultat('moteur', 'fait' if (change or ollama in ('desactivee', 'reactivee')) else 'a_jour', tete + ' : ' + ' ; '.join(faites) + '.')
    r['moteur'] = {'actif': actif, 'famille': str(m.get('famille') or ''), 'modele': str(m.get('modele') or ''), 'url_vue': str(m.get('url') or ''),
                   'connexion': connexion, 'ollama': ollama or 'gardee'}
    return r


def _ollama(client, ollama_url, desactiver, faites):
    """Connexion Ollama d'AxiorHub dans Open WebUI : désactivée seulement si l'administrateur l'a choisi (moteur local retenu), réactivée si
    AxiorHub l'avait désactivée et qu'elle l'est encore ; jamais supprimée ni modifiée autrement. Rend l'état, ou None sans connexion."""
    if not ollama_url:
        return None
    oc = client.exiger('GET', '/ollama/config') or {}
    ourls = list(oc.get('OLLAMA_BASE_URLS') or [])
    if ollama_url not in ourls:
        return None
    j = ourls.index(ollama_url)
    confs = {str(k): dict(v) if isinstance(v, dict) else v for k, v in dict(oc.get('OLLAMA_API_CONFIGS') or {}).items()}
    c = dict(confs.get(str(j)) or {})
    souvenir = _souvenir(c) or {}
    active = c.get('enable', True) is not False
    etat = 'gardee'
    if desactiver and not souvenir.get('desactivee'):
        if active:
            c['enable'] = False
            c['axiorhub'] = {'desactivee': True}
            etat = 'desactivee'
            faites.append('connexion Ollama désactivée (choix de l’administrateur, jamais supprimée)')
        else:
            etat = 'desactivee_cabinet'
    elif desactiver:
        etat = 'desactivee' if not active else 'gardee'
    elif souvenir.get('desactivee'):
        c['axiorhub'] = {'desactivee': False}
        if not active:
            c['enable'] = True
            etat = 'reactivee'
            faites.append('connexion Ollama réactivée (AxiorHub l’avait désactivée)')
    if c != (confs.get(str(j)) or {}):
        confs[str(j)] = c
        client.exiger('POST', '/ollama/config/update', {'ENABLE_OLLAMA_API': bool(oc.get('ENABLE_OLLAMA_API', True)), 'OLLAMA_BASE_URLS': ourls,
                                                        'OLLAMA_API_CONFIGS': confs})
    return etat


def systeme_adapte(systeme, base, genre):
    """Invite système de « AxiorHub Avocat » : même base (serment et engagements, ``SYSTEM-PROMPT-AXIORHUB.md``), complétée par la variante
    courte pour un modèle Qwen servi par le moteur local (llama-server, Unsloth), choisie d'après le modèle de base."""
    systeme = str(systeme or '')
    if genre == 'openai_local' and re.search(r'qwen', str(base or ''), re.I) and MARQUE_VARIANTE not in systeme:
        return systeme.rstrip('\n') + VARIANTE_QWEN
    return systeme


# ================================================================================================ clés jamais recopiées (M4)
def cles_registres(state_dir, config=None):
    """Valeurs des clés des registres et des bases juridiques (coffre des connexions API, accès PISTE, sources juridiques, recherche
    juridique) : gardées en mémoire le temps d'une synchronisation pour vérifier qu'aucune requête vers Open WebUI ne les contient. Jamais
    écrites, jamais rendues."""
    from .common import read_secret
    racine = Path(str(state_dir or ''))
    chemins = []
    if state_dir:
        coffre = racine / 'vault' / 'connexions5652'
        if coffre.is_dir():
            chemins += [p for p in coffre.rglob('*.secret') if p.is_file() and not p.is_symlink()]
        chemins.append(racine / 'secrets' / 'piste_client_secret')
    cfg = config if isinstance(config, dict) else {}
    for item in (cfg.get('lawve_extensions') or {}).values():
        if isinstance(item, dict) and item.get('kind') == 'connector' and est_source_juridique(item):
            chemins += [Path(str(x)) for x in (item.get('secret_file'), (item.get('candidate') or {}).get('file')) if x]
    for p in ((cfg.get('legal_research') or {}).get('providers') or {}).values():
        if isinstance(p, dict) and p.get('api_key_file'):
            chemins.append(Path(str(p['api_key_file'])))
    out = set()
    for p in chemins[:500]:
        try:
            if p.is_file():
                v = read_secret(p)
                if len(v) >= 8:
                    out.add(v)
        except (Stop, OSError, ValueError):
            continue
    return out


def garde(desk, entrees):
    """Pose ``_interdites`` (M4) dans les entrées d'une synchronisation ; jamais d'erreur (aucune clé lue : aucune à interdire)."""
    try:
        entrees['_interdites'] = cles_registres(desk.c.get('state_dir'), entrees.get('config') or desk.c)
    except Exception:   # noqa: BLE001
        entrees.setdefault('_interdites', set())
    return entrees


# ================================================================================================ choix de l'administrateur
def lire_choix(desk):
    try:
        brut = desk.settings(CLE_CHOIX, None)
    except Exception:   # noqa: BLE001
        brut = None
    brut = brut if isinstance(brut, dict) else {}
    out = dict(CHOIX_DEFAUT)
    for k in ('proposer', 'qualifie', 'desactiver_ollama'):
        if type(brut.get(k)) is bool:
            out[k] = brut[k]
    for k in ('adresse_vue', 'url_serveur'):
        if isinstance(brut.get(k), str) and (brut[k] == '' or ADRESSE_RX.match(brut[k]) or brut[k].startswith('https://')):
            out[k] = brut[k]
    out['revision'] = brut.get('revision') if type(brut.get('revision')) is int else 0
    out['qualification'] = brut.get('qualification') if isinstance(brut.get('qualification'), dict) else {}
    return out


def _booleen(v):
    if type(v) is bool:
        return v
    if v in (None, '', '0', 'false', 'off', 0):
        return False
    if v in ('1', 'true', 'on', 1):
        return True
    raise Stop('valeur_invalide')


def _adresse(texte):
    texte = str(texte or '').strip().rstrip('/')
    if not texte:
        return ''
    try:
        p = urlsplit(texte)
        port = p.port
    except ValueError:
        raise Stop('adresse_invalide') from None
    if (p.scheme not in ('http', 'https') or not p.hostname or p.username or p.password or p.query or p.fragment
            or p.path not in ('', '/v1') or len(texte) > 200):
        raise Stop('adresse_invalide')
    hote = ('[%s]' % p.hostname) if ':' in p.hostname else p.hostname
    return '%s://%s%s/v1' % (p.scheme, hote, (':%d' % port) if port else '')


def url_serveur(auth):
    """Adresse du serveur MCP d'AxiorHub (connecteur Claude, 5.6.75) telle qu'Open WebUI la joint : adresse publique HTTPS de ce serveur."""
    try:
        from . import claude5675
        if not claude5675.available(auth):
            return ''
        return claude5675.urls(auth)['resource']
    except Exception:   # noqa: BLE001
        return ''


def points_ok(qualification):
    points = {p.get('id'): p.get('etat') for p in ((qualification or {}).get('points') or []) if isinstance(p, dict)}
    return all(points.get(k) == 'ok' for k in ('version', 'verification', 'connecteur', 'retour'))


def enregistrer_choix(desk, qui, data, auth=None):
    """Formulaire de Paramètres › Open WebUI (administrateur) ; contrôle complet avant toute écriture, révision (409 pour un vieil onglet) ;
    appliqué aussitôt par une synchronisation si Open WebUI est relié."""
    actuel = lire_choix(desk)
    brut = data.get('revision')
    revision = int(brut) if isinstance(brut, str) and brut.isdigit() else brut
    if revision not in (None, '') and revision != actuel['revision']:
        raise Stop('conflit_de_revision')
    proposer, qualifie = _booleen(data.get('proposer')), _booleen(data.get('qualifie'))
    nouveau = dict(actuel, proposer=proposer, qualifie=qualifie and proposer, desactiver_ollama=_booleen(data.get('desactiver_ollama')),
                   adresse_vue=_adresse(data.get('adresse_vue')), revision=actuel['revision'] + 1)
    if proposer:
        url = url_serveur(auth) or actuel['url_serveur']
        if not url:
            raise Stop('serveur_non_disponible')
        nouveau['url_serveur'] = url
    if nouveau['qualifie'] and not actuel['qualifie'] and not points_ok(actuel['qualification']):
        raise Stop('qualification_incomplete')
    desk.setting(CLE_CHOIX, nouveau)
    desk.audit('openwebui56118_choix', {k: nouveau[k] for k in ('proposer', 'qualifie', 'desactiver_ollama')} |
               {'adresse_vue': bool(nouveau['adresse_vue']), 'auteur': str((qui or ('',))[0])[:120]})
    out = {'revision': nouveau['revision']}
    from . import conversations56112 as CV
    if not (CV.adresse(desk) and CV.cle_admin(desk)):
        out['message'] = TEXTES['enregistre_plus_tard']
        return out
    try:
        res = CV.synchroniser(desk)
    except Stop:
        out['message'] = TEXTES['enregistre_plus_tard']
        return out
    echecs = [r for r in res if r['etat'] == 'echec']
    out['message'] = TEXTES['enregistre_applique'] if not echecs else TEXTES['enregistre_plus_tard']
    out['resultats'] = res
    return out


def qualifier(desk, auth=None, client=None):
    """« Préparer la qualification » (M3) : ce qui se vérifie d'ici, avec la clé d'administrateur gardée ; le reste est dit « à vérifier sur
    un vrai Open WebUI 0.13.5 ». Rien n'est écrit dans Open WebUI."""
    from . import conversations56112 as CV
    from . import openwebui_reglage56112 as R
    choix = lire_choix(desk)
    url = url_serveur(auth) or choix['url_serveur']
    base, admin = CV.adresse(desk), CV.cle_admin(desk)
    if not base:
        raise Stop('openwebui_non_configure')
    if not admin:
        raise Stop('cle_admin_absente')
    client = client or CV.client(base, admin, 30)
    points = []
    try:
        statut, v = client.appel('GET', '/api/version')
        version = str((v or {}).get('version') or '') if isinstance(v, dict) and statut == 200 else ''
    except R.ErreurOpenWebUI:
        version = ''
    points.append({'id': 'version', 'etat': 'ok' if version == VERSION_CIBLE else 'echec',
                   'detail': 'version_ok' if version == VERSION_CIBLE else ('version_autre' if version else 'version_inconnue'), 'valeur': version[:40]})
    if url:
        try:
            statut, _ = client.appel('POST', '/api/v1/configs/tool_servers/verify', {'url': url, 'path': '', 'type': 'mcp', 'auth_type': 'oauth_2.1',
                                                                                    'key': '', 'config': {'enable': False}})
        except R.ErreurOpenWebUI:
            statut = 0
        points.append({'id': 'verification', 'etat': 'ok' if statut == 200 else 'echec',
                       'detail': 'verification_ok' if statut == 200 else 'verification_echec', 'valeur': str(statut or '')})
    else:
        points.append({'id': 'verification', 'etat': 'echec', 'detail': 'connecteur_inactif', 'valeur': ''})
    actif = False
    try:
        from . import claude5675
        if claude5675.available(auth):
            db = claude5675.connect(desk.c['state_dir'])
            try:
                actif = claude5675.setting(db, 'actif')
            finally:
                db.close()
    except Exception:   # noqa: BLE001
        actif = False
    points.append({'id': 'connecteur', 'etat': 'ok' if actif else 'echec', 'detail': 'connecteur_ok' if actif else 'connecteur_inactif', 'valeur': ''})
    retour = False
    try:
        from . import claude5675
        o = urlsplit(base)
        retour = claude5675.redirect_allowed('%s://%s/oauth/clients/%s/callback' % (o.scheme, o.netloc, SERVEUR_ID))
    except Exception:   # noqa: BLE001
        retour = False
    points.append({'id': 'retour', 'etat': 'ok' if retour else 'echec', 'detail': 'retour_ok' if retour else 'retour_refuse', 'valeur': ''})
    points.append({'id': 'outils', 'etat': 'manuel', 'detail': 'manuel_outils', 'valeur': ''})
    points.append({'id': 'droits', 'etat': 'manuel', 'detail': 'manuel_droits', 'valeur': ''})
    qualification = {'at': _now(), 'points': points}
    nouveau = dict(choix, qualification=qualification, revision=choix['revision'] + 1)
    if url:
        nouveau['url_serveur'] = url
    desk.setting(CLE_CHOIX, nouveau)
    desk.audit('openwebui56118_qualification', {p['id']: p['etat'] for p in points})
    return {'message': TEXTES['qualification_preparee'], 'points': points, 'revision': nouveau['revision']}


# ================================================================================================ dernière synchronisation
def noter_synchronisation(desk, resultats):
    """Garde ce que la synchronisation a fait (liste des connecteurs, serveur MCP, moteur, modèle), sans aucune clé."""
    etat = {'at': _now()}
    try:
        avant = desk.settings(CLE_ETAT, {}) or {}
    except Exception:   # noqa: BLE001
        avant = {}
    for r in resultats or ():
        if r.get('etape') == 'mcp' and r.get('etat') != 'echec':
            etat['mcp'] = r.get('elements') or {}
            etat['retires'] = r.get('retires') or []
        elif r.get('etape') == 'serveur_mcp' and r.get('serveur'):
            etat['serveur'] = r['serveur']
        elif r.get('etape') == 'moteur' and r.get('moteur'):
            etat['moteur'] = r['moteur']
        elif r.get('etape') == 'modele' and r.get('modele'):
            etat['modele'] = r['modele']
    for k in ('mcp', 'retires', 'serveur', 'moteur', 'modele'):
        if k not in etat and isinstance(avant, dict) and k in avant:
            etat[k] = avant[k]
    try:
        desk.setting(CLE_ETAT, etat)
    except Exception:   # noqa: BLE001 — liste des Paramètres seulement
        pass


# ================================================================================================ Paramètres › Open WebUI
def _etat(desk):
    try:
        v = desk.settings(CLE_ETAT, {}) or {}
    except Exception:   # noqa: BLE001
        v = {}
    return v if isinstance(v, dict) else {}


def _extensions(desk):
    cfg = {'state_dir': desk.c.get('state_dir'), 'lawve_extensions': dict(desk.c.get('lawve_extensions') or {})}
    try:
        from . import extensions364
        extensions364.load_config_settings(cfg)
    except Exception:   # noqa: BLE001
        pass
    return cfg.get('lawve_extensions') or {}


def carte_html(desk, prefix):
    """Partie « Connecteurs, AxiorHub et moteur local » de Paramètres › Open WebUI (administrateur), affichée sans appeler Open WebUI."""
    from .conversations56112 import PREFIXE
    etat, choix = _etat(desk), lire_choix(desk)
    inv = inventaire(_extensions(desk))
    vus = etat.get('mcp') if isinstance(etat.get('mcp'), dict) else {}
    quand = str(etat.get('at') or '')[:16].replace('T', ' ')
    lignes = []
    for c in inv:
        if c['genre'] == 'recopie':
            code = str((vus.get(c['id']) or {}).get('etat') or 'non_synchronise')
        else:
            code = c['genre']
        lignes.append('<li data-cv118-connecteur="%s" data-cv118-etat="%s"><strong>%s</strong> <code>%s</code> <span class="cv118-etat">%s</span></li>'
                      % (e(c['id'], quote=True), e(code, quote=True), e(c['nom']), e(c['url']), e(ETATS.get(code, ETATS['non_synchronise']))))
    connus = {marque(c['id']) for c in inv}
    for x in etat.get('retires') or []:
        if isinstance(x, dict) and x.get('id') not in connus:
            lignes.append('<li data-cv118-connecteur="%s" data-cv118-etat="desactive"><strong>%s</strong> <span class="cv118-etat">%s</span></li>'
                          % (e(str(x.get('id')), quote=True), e(str(x.get('nom') or x.get('id'))), e(ETATS['garde_cabinet' if x.get('etat') == 'garde_cabinet' else 'desactive'])))
    liste = ('<ul class="cv118-liste" data-cv118-liste>' + ''.join(lignes) + '</ul>') if lignes else '<p class="cv112-aide">Aucun connecteur MCP dans AxiorHub.</p>'
    a_relier = [c for c in inv if c['genre'] == 'oauth']
    relier = ''
    if a_relier:
        relier = ('<h4>À relier vous-même dans Open WebUI</h4><p class="cv112-aide">Connecteurs OAuth : l’autorisation est personnelle, ils ne sont pas '
                  'recopiés. Chacun les relie dans Open WebUI (Réglages › Outils › Ajouter une connexion, type MCP, authentification OAuth) avec '
                  'l’adresse indiquée.</p><ul class="cv118-liste" data-cv118-oauth>' +
                  ''.join('<li><strong>%s</strong> — Adresse à saisir : <code>%s</code></li>' % (e(c['nom']), e(c['url'])) for c in a_relier) + '</ul>')
    date = ('<p class="cv112-aide" data-cv118-date>Dernière synchronisation : %s (UTC).</p>' % e(quand)) if quand else \
        '<p class="cv112-aide" data-cv118-date>Pas encore synchronisé.</p>'
    return ('<section class="cv112-admin cv118" id="cv118-openwebui" data-cv118><h3>Connecteurs, AxiorHub et moteur local dans Open WebUI</h3>'
            '<p class="cv118-registres" data-cv118-registres>Les clés des registres et des bases juridiques (Pappers, Infogreffe, Légifrance, Judilibre…) ne '
            'sont jamais recopiées dans Open WebUI : il les interroge par l’outil AxiorHub, pour que le mode local strict, l’anonymisation, le '
            'journal des sorties et les crédits Infogreffe s’appliquent à chaque appel.</p>' + date +
            '<h4>Connecteurs MCP d’AxiorHub</h4><p class="cv112-aide">Un connecteur coupé ou retiré dans AxiorHub est désactivé dans Open WebUI, jamais '
            'supprimé ; un serveur d’outils ajouté par le cabinet dans Open WebUI n’est jamais touché.</p>' + liste + relier +
            _serveur_html(choix, etat) + _moteur_html(desk, choix, etat) + _formulaire(choix, PREFIXE) + '</section>')


def _serveur_html(choix, etat):
    s = etat.get('serveur') if isinstance(etat.get('serveur'), dict) else {}
    code = str(s.get('etat') or ('propose' if choix['proposer'] else 'non_propose'))
    points = ''
    q = choix.get('qualification') or {}
    if q.get('points'):
        items = []
        for p in q['points']:
            if not isinstance(p, dict) or p.get('id') not in POINTS:
                continue
            items.append('<li data-cv118-point="%s" data-cv118-point-etat="%s"><strong>%s</strong> : <span>%s</span> — <span>%s</span></li>'
                         % (e(p['id'], quote=True), e(str(p.get('etat')), quote=True), e(POINTS[p['id']]), e(ETATS_POINT.get(str(p.get('etat')), '')),
                            e(DETAILS.get(str(p.get('detail')), ''))))
        points = ('<p class="cv112-aide">Qualification préparée le %s (UTC) :</p>' % e(str(q.get('at') or '')[:16].replace('T', ' '))
                  + '<ul class="cv118-liste" data-cv118-points>' + ''.join(items) + '</ul>')
    adresse = ('<p class="cv112-aide">Adresse déclarée à Open WebUI : <code>%s</code></p>' % e(choix['url_serveur'])) if choix['url_serveur'] else ''
    return ('<h4>AxiorHub comme serveur d’outils MCP d’Open WebUI</h4><p class="cv112-aide">À côté de l’outil AxiorHub actuel, qui reste installé. '
            'Proposé désactivé tant que la qualification sur Open WebUI 0.13.5 n’est pas faite : mode de connexion (OAuth 2.1, compte de chacun), '
            'appel des outils par le modèle, droits de chaque compte.</p>'
            '<p data-cv118-serveur="%s">État : <strong>%s</strong></p>' % (e(code, quote=True), e(ETATS_SERVEUR.get(code, ETATS_SERVEUR['non_propose']))) +
            adresse + points)


LIBELLES_OLLAMA = {'gardee': 'Connexion Ollama : gardée telle quelle.', 'desactivee': 'Connexion Ollama : désactivée (choix de l’administrateur), jamais supprimée.',
                   'desactivee_cabinet': 'Connexion Ollama : déjà désactivée dans Open WebUI.', 'reactivee': 'Connexion Ollama : réactivée au retour à Ollama.'}


def _moteur_html(desk, choix, etat):
    m = moteur_retenu(desk.c)
    vu = etat.get('moteur') if isinstance(etat.get('moteur'), dict) else {}
    lignes = []
    if m.get('actif'):
        from .moteur56118 import FAMILLES
        lignes.append('<li data-cv118-moteur="actif">Moteur local retenu : <strong>%s</strong></li>' % e(FAMILLES.get(m['famille'], m['famille'])))
        lignes.append('<li>Modèle de base de « AxiorHub Avocat » : <code>%s</code></li>' % e(m['modele'] or '?'))
        url = str(vu.get('url_vue') or adresse_vue(m['url'], choix.get('adresse_vue')))
        lignes.append('<li>Adresse vue depuis Open WebUI : <code>%s</code></li>' % e(url))
        lignes.append('<li>Clé : lue au coffre d’AxiorHub, jamais affichée.</li>')
        lignes.append('<li data-cv118-ollama>%s</li>' % e(LIBELLES_OLLAMA.get(str(vu.get('ollama') or 'gardee'), LIBELLES_OLLAMA['gardee'])))
        if m['famille'] == 'unsloth':
            lignes.append('<li data-cv118-outils>Outils intégrés d’Unsloth (recherche web, exécution de code) : « enable_tools: false » est envoyé par les '
                          'paramètres du modèle (paramètre personnalisé d’Open WebUI). Si Open WebUI ne le transmet pas, l’instance d’Unsloth servie à '
                          'Open WebUI doit tourner outils coupés (--disable-tools) : à qualifier sur Open WebUI 0.13.5.</li>')
        else:
            lignes.append('<li data-cv118-outils>llama-server n’a pas d’outils intégrés : rien à couper.</li>')
    else:
        lignes.append('<li data-cv118-moteur="ollama">Ollama en usage : « AxiorHub Avocat » suit le modèle de l’assistant d’AxiorHub.</li>')
        if vu.get('connexion') == 'desactivee':
            lignes.append('<li>Connexion du moteur local : désactivée au retour à Ollama, jamais supprimée.</li>')
    mod = etat.get('modele') if isinstance(etat.get('modele'), dict) else {}
    if mod.get('systeme_garde'):
        lignes.append('<li data-cv118-invite>Invite système modifiée par l’administrateur dans Open WebUI : gardée telle quelle.</li>')
    elif mod.get('variante_qwen'):
        lignes.append('<li data-cv118-invite>Invite système : base du cabinet complétée par la variante courte pour les modèles Qwen locaux (appel des '
                      'outils, format, raisonnement visible coupé).</li>')
    return '<h4>Moteur local dans Open WebUI</h4><ul class="cv118-liste" data-cv118-moteur-liste>' + ''.join(lignes) + '</ul>'


def _formulaire(choix, prefixe):
    case = lambda nom, coche, texte: ('<label class="cv114-case"><input type="checkbox" name="%s"%s> %s</label>' % (nom, ' checked' if coche else '', e(texte)))
    return ('<form class="m5-form cv114-form" data-api="' + prefixe + 'integrations" data-reload autocomplete="off">'
            '<input type="hidden" name="revision" value="%d">' % choix['revision'] +
            case('proposer', choix['proposer'], 'Proposer AxiorHub comme serveur d’outils MCP d’Open WebUI (désactivé tant que non qualifié)') +
            case('qualifie', choix['qualifie'], 'Qualification faite sur Open WebUI 0.13.5 : appel des outils et droits de chaque compte vérifiés') +
            case('desactiver_ollama', choix['desactiver_ollama'], 'Désactiver la connexion Ollama d’Open WebUI quand le moteur local est retenu') +
            '<label>Adresse du moteur local vue depuis Open WebUI (vide : automatique)<input type="text" name="adresse_vue" maxlength="200" '
            'spellcheck="false" value="%s" placeholder="http://host.docker.internal:8888"></label>' % e(choix['adresse_vue'], quote=True) +
            '<button class="ax-btn" type="submit">Enregistrer et appliquer</button></form>'
            '<form class="m5-form cv112-test" data-api="' + prefixe + 'qualifier-mcp" data-reload><button class="ax-btn ghost" type="submit">Préparer la '
            'qualification</button></form>')


# ================================================================================================ routes (aiguillées par conversations56112.api)
def api(desk, action, qui, data, auth=None):
    if action == 'integrations':
        return enregistrer_choix(desk, qui, data, auth)
    if action == 'qualifier-mcp':
        return qualifier(desk, auth)
    raise Stop('introuvable')
