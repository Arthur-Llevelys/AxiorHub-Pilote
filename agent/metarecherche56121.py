"""5.6.121 (lot SX, § 8.1) : métarecherche intégrée — ce que SearXNG apporte (plusieurs moteurs réunis, doublons retirés, aucun cookie ni
profil publicitaire), obtenu dans AxiorHub même, en Python, sans service supplémentaire : pour les postes Windows et macOS (et tout
serveur sans SearXNG).

Moteurs, interrogés en parallèle par leurs API OFFICIELLES (jamais de « faux navigateur » sur une page de résultats) :
- **Brave Search** (index indépendant, API Brave Search, clé dans l'en-tête ``X-Subscription-Token``) ;
- **Mojeek** (index indépendant, API Mojeek, payante, clé en paramètre ``api_key``) ;
- **Tavily** (déjà relié : clé, budget mensuel et politique de ``recherche_publique5696``) ;
- **Wikipédia** et **Wikidata** (API MediaWiki publiques, sans clé) ;
- **sources juridiques connectées** (connecteur juridique activé qui déclare la recherche : Judilibre, Légifrance… selon le connecteur).
Les clés sont saisies dans Paramètres › Recherche juridique et veille et rangées au coffre (``vault567``) ; aucune clé n'est dans le code,
les journaux, l'écran ni l'aperçu. Une clé absente : le moteur est ignoré et la réponse le dit.

Mêmes règles que SearXNG (``searxng56106``) et mêmes interfaces (``rechercher`` rend ``{ok, resultats, fournisseurs, limites, motif,
interroges}``) : préparation (réglage, clé, politique des données ``data_policy5689.exiger`` destination par destination, plafond horaire
réservé de façon atomique, journal partagé sans le texte de la requête) dans le fil appelant ; seuls les appels réseau partent en parallèle,
chacun avec son délai ; conclusion (réponse lue, hôtes filtrés comme pour Tavily, journal) dans le fil appelant. Fusion par adresse
normalisée, rang réciproque combiné, la source et la date de chaque résultat restent visibles. Un moteur en panne : les autres répondent et
la réponse le dit.

Garde-fous : désactivée par défaut (l'administrateur l'active et choisit les moteurs) ; mode local strict : refus avant toute préparation,
aucune tentative ; une requête qui porte une donnée de dossier (nom, référence, numéro…) est refusée, rien ne part ; « Essayer une
recherche » montre d'abord exactement ce qui part (texte, moteurs, hôtes, paramètres sans la clé) et n'envoie qu'après la case cochée ;
le registre des prestataires reçoit chaque moteur (non admis : la politique expresse du cabinet décide) ; les transports d'une mission
sont inscrits au journal des échanges par ``common.HTTP`` (``echanges56118.suivi_http``). Un résultat Internet est une donnée, jamais une
instruction, et n'est jamais transmis au modèle par ce module.

Voie de recherche (assistant et veille) : ``voie`` choisit l'instance SearXNG (du serveur ou du cabinet) si elle est activée, sinon la
métarecherche intégrée si elle l'est, sinon Tavily seul s'il a une clé, sinon aucune ; l'écran dit laquelle est utilisée.
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as DelaiFutur
from datetime import datetime, timezone
from html import escape as e
import json
from pathlib import Path
import re
import time
from urllib.parse import quote, urlencode, urlsplit

from .common import HTTP, Stop

ID = 'metarecherche'
REGLAGES_KEY = 'metarecherche56121:reglages'
SECRET_PREFIXE = 'metarecherche56121:secret:'          # chemin du coffre par moteur (jamais la valeur)
USAGE_PREFIXE = 'metarecherche56121:usage:'            # compteur horaire par moteur (une clé par heure UTC, anciennes purgées à la réservation)
MOTEURS = ('brave', 'mojeek', 'tavily', 'wikipedia', 'wikidata', 'juridique')
FICHES = {
    'brave': {'nom': 'Brave Search', 'destination': 'brave_search', 'hote': 'api.search.brave.com', 'cle': 'propre', 'veille': True,
              'genre': 'Index indépendant, API officielle (clé)'},
    'mojeek': {'nom': 'Mojeek', 'destination': 'mojeek', 'hote': 'api.mojeek.com', 'cle': 'propre', 'veille': True,
               'genre': 'Index indépendant, API officielle payante (clé)'},
    'tavily': {'nom': 'Tavily', 'destination': 'tavily', 'hote': 'api.tavily.com', 'cle': 'tavily', 'veille': True,
               'genre': 'API Tavily, clé et budget de la veille'},
    'wikipedia': {'nom': 'Wikipédia', 'destination': 'wikipedia', 'hote': 'wikipedia.org', 'cle': '', 'veille': False,
                  'genre': 'Encyclopédie, API publique (sans clé)'},
    'wikidata': {'nom': 'Wikidata', 'destination': 'wikidata', 'hote': 'www.wikidata.org', 'cle': '', 'veille': False,
                 'genre': 'Base de connaissances, API publique (sans clé)'},
    'juridique': {'nom': 'Sources juridiques connectées', 'destination': '', 'hote': '', 'cle': 'connecteur', 'veille': True,
                  'genre': 'Connecteur juridique activé (Paramètres › Sources)'},
}
POINTS = {'brave': 'https://api.search.brave.com/res/v1/web/search', 'mojeek': 'https://api.mojeek.com/search',
          'wikipedia': 'https://%s.wikipedia.org/w/api.php', 'wikidata': 'https://www.wikidata.org/w/api.php'}
ARTICLES = {'wikipedia': 'https://%s.wikipedia.org/wiki/', 'wikidata': 'https://www.wikidata.org/wiki/'}
LANGUES = ('fr', 'en', 'de', 'es')
DEFAUTS = {'enabled': False, 'moteurs': [], 'langue': 'fr', 'plafond_horaire': 30, 'assistant': True, 'veille': True, 'version': 0}
PLAFOND_HORAIRE_MAX = 500
DELAI = {'public': 10, 'veille': 20, 'test': 10}
FINALITES = {'public': 'recherche_publique', 'veille': 'veille', 'test': 'test_connexion'}
REPONSE_MAX = 2_000_000
RESULTATS_MAX = 20
RRF_K = 60
REQUETE_TEST = 'test'
VRAI = (True, 'true', '1', 'on')
MESSAGES = {
    'metarecherche_desactivee': 'La métarecherche intégrée n’est pas activée (Paramètres › Recherche juridique et veille, administrateur).',
    'aucun_moteur': 'Aucun moteur n’est choisi pour la métarecherche intégrée.',
    'mode_local_strict': 'Mode local strict : aucune recherche ne part vers un moteur, et aucun essai n’est tenté.',
    'donnee_de_dossier': 'La requête contient une donnée du cabinet (nom, référence, adresse, numéro) : reformulez avec des termes publics seulement. Rien n’a été envoyé.',
    'requete_vide': 'Indiquez les mots publics à chercher.',
    'version_en_conflit': 'Les réglages ont été modifiés entre-temps : rechargez la page.',
    'reglage_invalide': 'Réglage de la métarecherche invalide (moteurs, langue ou plafond).',
    'cle_invalide': 'Clé illisible : une seule ligne, sans espace ni caractère de contrôle.',
    'cle_illisible': 'La clé rangée au coffre est illisible : enregistrez-la de nouveau.',
    'cle_absente': 'aucune clé enregistrée : moteur ignoré',
    'connecteur_absent': 'aucun connecteur juridique activé qui sache chercher : source ignorée',
    'cle_tavily_absente': 'aucune clé Tavily : moteur ignoré',
    'plafond_moteur_atteint': 'plafond horaire atteint',
    'cle_refusee': 'clé refusée par le service',
    'quota_moteur_atteint': 'quota du compte atteint',
    'moteur_delai': 'pas de réponse à temps',
    'moteur_injoignable': 'injoignable',
    'moteur_reponse_illisible': 'réponse illisible',
    'moteur_reponse_trop_volumineuse': 'réponse trop volumineuse',
    'moteur_indisponible': 'indisponible',
    'prestataire_non_admis': 'non admis au registre des prestataires',
    'politique_illisible': 'politique des données illisible',
    'region_inconnue': 'lieu de traitement non renseigné',
    'region_non_admise': 'lieu de traitement non admis',
    'categorie_fermee': 'catégorie fermée',
    'destination_non_autorisee': 'destination refusée par la passerelle des appels sortants',
    'nom_de_partie_dans_la_requete': 'donnée de dossier dans la requête',
    'recherche_web_indisponible': 'Aucun des moteurs de la métarecherche n’a répondu.',
}
VOIES = {'searxng': 'SearXNG (instance du cabinet)', 'metarecherche': 'métarecherche intégrée', 'tavily': 'Tavily seul', 'aucune': 'aucune (recherche web indisponible)'}
ABSENTS = frozenset(('cle_absente', 'connecteur_absent', 'cle_tavily_absente', 'non_retenu'))
PLAFONDS = frozenset(('plafond_moteur_atteint', 'plafond_tavily_atteint', 'plafond_recherche_publique_atteint', 'quota_tavily_atteint', 'quota_moteur_atteint'))


def _now():
    return datetime.now(timezone.utc)


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from . import recherche_publique5696 as rp
    return rp.MOTIFS.get(code) or 'Recherche refusée ou indisponible (%s).' % code


def nom(m):
    return FICHES[m]['nom'] if m in FICHES else str(m)


# ------------------------------------------------------------------------------------------------ réglages et coffre
def _chemin_cle(desk, m):
    return desk.settings(SECRET_PREFIXE + m, '') or ''


def cle_presente(desk, m):
    genre = FICHES[m]['cle']
    if genre == 'propre':
        return bool(_chemin_cle(desk, m))
    if genre == 'tavily':
        from .veille5632 import tavily_key_path
        return bool(tavily_key_path(desk))
    if genre == 'connecteur':
        return _connecteur(desk) is not None
    return True


def _connecteur(desk):
    try:
        from .sources5632 import enabled_items
        from .lecture134 import forme_directe   # 5.6.134 (J134-08) : seules les sources dont ce parcours sait lire les réponses
        items = [i for i in enabled_items(desk) if forme_directe(i)]
    except Exception:   # noqa: BLE001 — catalogue illisible : aucune source juridique
        return None
    return items[0] if items else None


def reglages(desk):
    brut = desk.settings(REGLAGES_KEY, {}) or {}
    out = dict(DEFAUTS)
    if isinstance(brut, dict):
        out.update({k: brut[k] for k in DEFAUTS if k in brut})
    out['enabled'], out['assistant'], out['veille'] = out['enabled'] is True, out['assistant'] is not False, out['veille'] is not False
    out['moteurs'] = [m for m in MOTEURS if m in (out['moteurs'] if isinstance(out['moteurs'], list) else [])]
    out['langue'] = out['langue'] if out['langue'] in LANGUES else 'fr'
    for cle, bas, haut in (('plafond_horaire', 1, PLAFOND_HORAIRE_MAX), ('version', 0, 10 ** 9)):
        try:
            out[cle] = max(bas, min(haut, int(out[cle])))
        except (TypeError, ValueError):
            out[cle] = DEFAUTS[cle]
    out['cles'] = {m: cle_presente(desk, m) for m in MOTEURS}
    return out


def _lire_cle_saisie(valeur):
    cle = str(valeur or '').strip()
    if not cle:
        return ''
    if len(cle) > 400 or re.search(r'[\s\x00-\x1f\x7f]', cle):
        raise Stop('cle_invalide')
    return cle


def enregistrer(desk, data, acteur=''):
    """Écriture versionnée (409 si la page est périmée) ; clés rangées au coffre ; moteurs inscrits au registre des prestataires."""
    data = data if isinstance(data, dict) else {}
    reg = reglages(desk)
    if str(data.get('version', '')).strip() != str(reg['version']):
        raise Stop('version_en_conflit')
    moteurs = data.get('moteurs') or []
    if isinstance(moteurs, str):
        moteurs = [x.strip() for x in moteurs.split(',') if x.strip()]
    if not isinstance(moteurs, list) or any(m not in MOTEURS for m in moteurs):
        raise Stop('reglage_invalide')
    langue = str(data.get('langue') or 'fr')
    try:
        plafond = int(str(data.get('plafond_horaire', DEFAUTS['plafond_horaire'])).strip())
    except ValueError:
        raise Stop('reglage_invalide') from None
    if langue not in LANGUES or not 1 <= plafond <= PLAFOND_HORAIRE_MAX:
        raise Stop('reglage_invalide')
    cles = {m: _lire_cle_saisie(data.get('cle_' + m)) for m in MOTEURS if FICHES[m]['cle'] == 'propre'}
    from .vault567 import write
    for m, cle in cles.items():
        if cle:
            desk.setting(SECRET_PREFIXE + m, write(Path(desk.c['state_dir']) / 'vault' / 'metarecherche56121' / ('%s.secret' % m), cle))
        elif data.get('effacer_cle_' + m) in VRAI and _chemin_cle(desk, m):
            try:
                Path(_chemin_cle(desk, m)).unlink()
            except OSError:
                pass
            desk.setting(SECRET_PREFIXE + m, '')
    nouveau = {'enabled': data.get('enabled') in VRAI, 'moteurs': [m for m in MOTEURS if m in moteurs], 'langue': langue, 'plafond_horaire': plafond,
               'assistant': data.get('assistant', True) in VRAI, 'veille': data.get('veille', True) in VRAI, 'version': reg['version'] + 1}
    desk.setting(REGLAGES_KEY, nouveau)
    inscrire_registre(desk, nouveau['moteurs'], acteur)
    desk.audit('metarecherche56121_reglages', {'enabled': nouveau['enabled'], 'moteurs': nouveau['moteurs'], 'cles': sorted(m for m, c in cles.items() if c),
                                               'version': nouveau['version'], 'owner': str(acteur or '')})
    out = reglages(desk)
    ignores = [m for m in out['moteurs'] if not out['cles'][m]]
    texte = 'Réglages de la métarecherche enregistrés.'
    if ignores:
        texte += ' ' + ' '.join('%s : %s.' % (nom(m), message(_motif_absence(m))) for m in ignores)
    return {'reglages': out, 'message': texte}


def _motif_absence(m):
    return {'propre': 'cle_absente', 'tavily': 'cle_tavily_absente', 'connecteur': 'connecteur_absent'}.get(FICHES[m]['cle'], 'non_retenu')


def inscrire_registre(desk, moteurs, acteur=''):
    """Fiches des moteurs choisis au registre des prestataires (publiques, NON admises : la politique expresse du cabinet décide ; une fiche
    déjà présente, peut-être qualifiée par l'administrateur, est laissée telle quelle)."""
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connus = {r['id'] for r in db.execute('SELECT id FROM prestataires5689').fetchall()}
        finally:
            db.close()
        for m in moteurs:
            f = FICHES[m]
            if f['destination'] and m not in ('tavily',) and f['destination'] not in connus:
                enregistrer_prestataire(desk, {'id': f['destination'], 'nom': f['nom'] + ' (métarecherche)', 'hote': f['hote'], 'nature': 'prestataire',
                                               'public': True, 'admis': False, 'finalites': ['recherche_publique', 'veille'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — registre indisponible : la politique des données décide seule
        pass


def fiches_registre(desk):
    from . import data_policy5689 as dp
    out = {}
    for m in MOTEURS:
        dest = FICHES[m]['destination']
        ligne = dp._fiche(desk.c.get('state_dir'), dest) if dest else None
        out[m] = dp.lisible(ligne) if ligne is not None else None
    return out


# ------------------------------------------------------------------------------------------------ voie et moteurs prévus
def actif(desk, usage=''):
    reg = reglages(desk)
    return bool(reg['enabled'] and reg['moteurs'] and (not usage or reg.get(usage)))


def voie(desk, usage='assistant'):
    """« searxng », « metarecherche », « tavily » ou « aucune » (lecture seule)."""
    from . import searxng56106 as sx
    if sx.actif(desk, usage):
        return 'searxng'
    if actif(desk, usage) and prevus(desk, 'veille' if usage == 'veille' else 'public')[0]:   # au moins un moteur utilisable pour cet usage
        return 'metarecherche'
    from .veille5632 import tavily_key_path
    return 'tavily' if tavily_key_path(desk) else 'aucune'


def prevus(desk, profil='public'):
    """(moteurs qui recevraient la requête, [(moteur, motif)] ignorés) — sans réseau ni écriture."""
    reg = reglages(desk)
    garde, ignores = [], []
    for m in reg['moteurs']:
        if profil == 'veille' and not FICHES[m]['veille']:
            continue
        if not reg['cles'][m]:
            ignores.append((m, _motif_absence(m)))
            continue
        garde.append(m)
    return garde, ignores


def libelle_voie(desk, usage='assistant'):
    v = voie(desk, usage)
    if v == 'metarecherche':
        garde, _ignores = prevus(desk, 'veille' if usage == 'veille' else 'public')
        return '%s (%s)' % (VOIES[v], ', '.join(nom(m) for m in garde) or 'aucun moteur utilisable')
    return VOIES[v]


# ------------------------------------------------------------------------------------------------ plafond horaire
def _cle_usage():
    return USAGE_PREFIXE + _now().strftime('%Y-%m-%dT%H')


def usage(desk):
    return dict(desk.settings(_cle_usage(), {}) or {})


def reserver(desk, moteur, plafond, incertain=False):
    """Réservation atomique AVANT l'appel ; une coupure après envoi est comptée comme incertaine ; heures passées purgées."""
    cle = _cle_usage()
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        row = desk.db.execute('SELECT value FROM settings WHERE key=?', (cle,)).fetchone()
        used = json.loads(row[0]) if row else {}
        if incertain:
            used[moteur + ':incertains'] = int(used.get(moteur + ':incertains', 0)) + 1
        else:
            if int(used.get(moteur, 0)) >= int(plafond):
                raise Stop('plafond_moteur_atteint')
            used[moteur] = int(used.get(moteur, 0)) + 1
        desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (cle, json.dumps(used)))
        desk.db.execute('DELETE FROM settings WHERE key LIKE ? AND key<?', (USAGE_PREFIXE + '%', cle))
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    return used


# ------------------------------------------------------------------------------------------------ requêtes des moteurs (sans réseau)
def _adresse(m, reg):
    return POINTS[m] % reg['langue'] if m == 'wikipedia' else POINTS[m]


def parametres(m, requete, profil, reg, max_n, days=7):
    """Paramètres envoyés au moteur, SANS la clé (ce que l'aperçu montre)."""
    if m == 'brave':
        p = [('q', requete), ('count', str(max_n)), ('search_lang', reg['langue']), ('safesearch', 'moderate')]
        if profil == 'veille':
            p.append(('freshness', 'pw' if days <= 7 else 'pm'))
        return p
    if m == 'mojeek':
        return [('q', requete), ('fmt', 'json'), ('t', str(max_n)), ('lb', reg['langue'].upper()), ('lbb', '100')]
    if m in ('wikipedia', 'wikidata'):
        p = [('action', 'query'), ('list', 'search'), ('srsearch', requete), ('srlimit', str(max_n)), ('srprop', 'snippet|timestamp'),
             ('format', 'json'), ('formatversion', '2'), ('utf8', '1')]
        if m == 'wikidata':
            p.append(('srnamespace', '0'))
        return p
    return [('requete', requete)]


def apercu(desk, requete, profil='public'):
    """Ce qui partirait, exactement : texte, moteurs, hôtes, paramètres (jamais la clé). Aucun réseau, aucune écriture."""
    from . import recherche_publique5696 as rp
    requete = ' '.join(str(requete or '').split())[:400]
    reg = reglages(desk)
    garde, ignores = prevus(desk, profil)
    refus = ''
    if len(requete) < 3:
        refus = 'requete_vide'
    elif rp.donnee_de_dossier(desk, requete):
        refus = 'donnee_de_dossier'
    lignes = []
    for m in garde:
        if m == 'tavily':
            hote, params = 'api.tavily.com', [('query', requete), ('max_results', '5')]
        elif m == 'juridique':
            item = _connecteur(desk) or {}
            hote, params = str(item.get('provider') or 'connecteur'), [('query', requete)]
        else:
            hote, params = urlsplit(_adresse(m, reg)).hostname, parametres(m, requete, profil, reg, 5)
        lignes.append({'moteur': m, 'nom': nom(m), 'hote': hote, 'parametres': params})
    return {'requete': requete, 'envois': lignes, 'ignores': [{'moteur': m, 'nom': nom(m), 'motif': c, 'message': message(c)} for m, c in ignores],
            'refus': refus, 'message_refus': message(refus) if refus else ''}


def apercu_texte(ap):
    if ap['refus']:
        return ap['message_refus']
    lignes = ['Aperçu — rien n’a été envoyé.', 'Texte exact : « %s »' % ap['requete']]
    for x in ap['envois']:
        params = ', '.join('%s=%s' % (k, v) for k, v in x['parametres'])
        lignes.append('• %s (%s) : %s%s' % (x['nom'], x['hote'], params, ' — clé envoyée à part, jamais montrée' if FICHES[x['moteur']]['cle'] in ('propre', 'tavily') else ''))
    if not ap['envois']:
        lignes.append('Aucun moteur utilisable : rien ne partirait.')
    for x in ap['ignores']:
        lignes.append('Ignoré : %s — %s.' % (x['nom'], x['message']))
    return '\n'.join(lignes)


# ------------------------------------------------------------------------------------------------ préparation, envoi, conclusion
def politique(desk, m, requete, finalite, acteur=''):
    from . import data_policy5689 as dp
    return dp.exiger(desk.c, 'recherche_web', FICHES[m]['destination'], finalite=finalite, requete=str(requete)[:400], acteur=acteur)


def preparer(desk, m, requete, *, profil='public', reg=None, max_n=5, days=7, domaines=(), acteur=''):
    """Clé, politique des données (avant le compteur et le transfert), plafond horaire, adresse et en-têtes. Fil appelant seulement."""
    from . import recherche_publique5696 as rp
    from .common import read_secret
    reg = reg or reglages(desk)
    if FICHES[m]['cle'] == 'propre' and not _chemin_cle(desk, m):
        raise Stop('cle_absente')
    politique(desk, m, requete, FINALITES[profil], acteur)
    reserver(desk, m, reg['plafond_horaire'])
    params = parametres(m, requete, profil, reg, max_n, days)
    entetes = {'Accept': 'application/json'}
    if FICHES[m]['cle'] == 'propre':
        try:
            secret = read_secret(_chemin_cle(desk, m))
        except Stop:
            rp.journaliser(desk, profil, requete, 'erreur', 0, acteur, fournisseur=m)
            raise Stop('cle_illisible') from None
        if m == 'brave':
            entetes['X-Subscription-Token'] = secret
        else:
            params = params + [('api_key', secret)]
    adresse = _adresse(m, reg)
    p = urlsplit(adresse)
    client = HTTP('%s://%s' % (p.scheme, p.netloc), timeout=DELAI[profil])
    return {'moteur': m, 'requete': requete, 'profil': profil, 'acteur': acteur, 'plafond': reg['plafond_horaire'], 'langue': reg['langue'],
            'url': adresse + '?' + urlencode(params), 'entetes': entetes, 'client': client, 'doms': domaines, 'max': max_n,
            'echange': echange(desk, m, p.hostname or '')}


def echange(desk, m, hote):
    """Journal des échanges d'une mission (``echanges56118``) : ouvert dans le fil appelant (qui connaît la mission ou le travail), avant
    l'envoi ; l'accord de la mission est relu (un refus arrête ce moteur). Hors mission : None. L'issue est écrite par l'envoi."""
    try:
        from .echanges56118 import ouvrir
    except ImportError:
        return None
    try:
        return ouvrir(desk, 'recherche_web', 'metarecherche_' + m, hote_=hote, categories=('requete_web',), operation='recherche_web', site=hote)
    except Stop:
        raise
    except Exception:   # noqa: BLE001 — journal indisponible : il ne bloque pas seul (la politique a déjà décidé)
        return None


def suivi(envoi):
    """Envoi entouré de son échange : « commencé » juste avant le départ, puis confirmé (réponse reçue) ou incertain."""
    def envoyer_suivi(prep):
        ech = prep.get('echange')
        if ech is not None:
            ech.commencer()
        sortie = envoi(prep)
        if ech is not None:
            ech.issue(None if sortie[0] == 'ok' else Stop(str(sortie[1])))
        return sortie
    return envoyer_suivi


def envoyer(prep):
    """Seul appel réseau (peut tourner dans un autre fil) : ('ok', octets) ou ('stop', code). Aucune écriture en base."""
    try:
        return 'ok', prep['client'].request('GET', prep['url'], None, prep['entetes'], REPONSE_MAX)
    except Stop as ex:
        return 'stop', str(ex).split(':')[0]


ERREURS = {'http_401': 'cle_refusee', 'http_403': 'cle_refusee', 'http_402': 'quota_moteur_atteint', 'http_429': 'quota_moteur_atteint',
           'reponse_trop_volumineuse': 'moteur_reponse_trop_volumineuse', 'destination_non_autorisee': 'destination_non_autorisee'}


def _date_epoch(v):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return ''
    return datetime.fromtimestamp(v, timezone.utc).date().isoformat() if v > 0 else ''


def lignes_moteur(m, data, langue='fr'):
    """Résultats bruts d'un moteur → [{url, title, summary, published, date_nature}] (texte nettoyé, sans HTML)."""
    from .veille5632 import _clean
    out = []
    if m == 'brave':
        rows = ((data.get('web') or {}).get('results') if isinstance(data, dict) and isinstance(data.get('web'), dict) else None)
        if not isinstance(rows, list):
            raise Stop('moteur_reponse_illisible')
        for r in rows:
            if isinstance(r, dict):
                out.append({'url': str(r.get('url') or ''), 'title': _clean(r.get('title'), 600), 'summary': _clean(r.get('description'), 1500),
                            'published': str(r.get('page_age') or '')[:40], 'date_nature': 'publication'})
    elif m == 'mojeek':
        rep = data.get('response') if isinstance(data, dict) else None
        if not isinstance(rep, dict):
            raise Stop('moteur_reponse_illisible')
        statut = str(rep.get('status') or '')
        if statut != 'OK':
            raise Stop('quota_moteur_atteint' if 'limit' in statut.lower() else 'moteur_indisponible')
        rows = rep.get('results') or []
        if not isinstance(rows, list):
            raise Stop('moteur_reponse_illisible')
        for r in rows:
            if isinstance(r, dict):
                out.append({'url': str(r.get('url') or ''), 'title': _clean(r.get('title'), 600), 'summary': _clean(r.get('desc'), 1500),
                            'published': _date_epoch(r.get('pdate') or r.get('timestamp')), 'date_nature': 'publication'})
    elif m in ('wikipedia', 'wikidata'):
        rows = ((data.get('query') or {}).get('search') if isinstance(data, dict) and isinstance(data.get('query'), dict) else None)
        if not isinstance(rows, list):
            raise Stop('moteur_reponse_illisible')
        base = ARTICLES[m] % langue if m == 'wikipedia' else ARTICLES[m]
        for r in rows:
            if not isinstance(r, dict) or not r.get('title'):
                continue
            titre = str(r['title'])
            extrait = _clean(r.get('snippet'), 1500)
            if m == 'wikidata':
                if not re.fullmatch(r'Q\d{1,12}', titre):
                    continue
                affiche = (extrait[:160] + ' (%s)' % titre) if extrait else titre
            else:
                affiche = _clean(titre, 600)
            out.append({'url': base + quote(titre.replace(' ', '_'), safe='_()-,.:'), 'title': affiche, 'summary': extrait,
                        'published': str(r.get('timestamp') or '')[:40], 'date_nature': 'modification'})
    return out


def conclure(desk, prep, sortie):
    """Lecture de la réponse (fil appelant) : erreurs traduites, JSON exigé, hôtes filtrés comme pour Tavily, journal sans la requête."""
    from . import recherche_publique5696 as rp
    m, profil, requete, acteur = prep['moteur'], prep['profil'], prep['requete'], prep['acteur']
    etat, raw = sortie
    if etat != 'ok':
        code = str(raw).split(':')[0]
        if code in ('delai_http_depasse', 'connexion_http_indisponible'):
            reserver(desk, m, prep['plafond'], incertain=True)
            rp.journaliser(desk, profil, requete, 'incertain', 0, acteur, fournisseur=m)
            raise Stop('moteur_delai' if code == 'delai_http_depasse' else 'moteur_injoignable')
        rp.journaliser(desk, profil, requete, 'erreur', 0, acteur, fournisseur=m)
        raise Stop(ERREURS.get(code, 'moteur_indisponible'))
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError, TypeError):
        data = None
    try:
        rows = lignes_moteur(m, data, prep['langue'])
    except Stop:
        rp.journaliser(desk, profil, requete, 'erreur', 0, acteur, fournisseur=m)
        raise
    out = [r for r in rows[:RESULTATS_MAX] if len(r['url']) <= 2000 and rp.hote_admis(r['url'], prep['doms'])][:prep['max']]
    rp.journaliser(desk, profil, requete, 'ok' if out else 'vide', len(out), acteur, fournisseur=m)
    return out


def juridique(desk, requete, *, profil='public', reg=None, max_n=5, acteur='', appel=None):
    """Sources juridiques connectées : connecteur activé qui déclare la recherche ; politique (outil connecté) AVANT toute session. Fil
    appelant (le connecteur utilise la base). ``appel(requete, max_n)`` remplace la session dans les essais."""
    from . import data_policy5689 as dp, recherche_publique5696 as rp
    from .veille5632 import _clean
    reg = reg or reglages(desk)
    item = _connecteur(desk)
    if item is None and appel is None:
        raise Stop('connecteur_absent')
    fournisseur = str((item or {}).get('provider') or 'sources_juridiques')
    dp.exiger(desk.c, 'outil_mcp', fournisseur, finalite=FINALITES[profil], requete=str(requete)[:400], acteur=acteur)
    reserver(desk, 'juridique', reg['plafond_horaire'])
    try:
        if appel is not None:
            rows = appel(requete, max_n)
        else:
            from .controle5632 import Checker
            checker = Checker(desk)
            if not checker.available('search'):
                raise Stop('connecteur_absent')
            got = checker.run('search', {'query': requete, 'limit': max_n})
            rows = got.get('results', got.get('decisions', [])) if isinstance(got, dict) else got
    except Stop as ex:
        rp.journaliser(desk, profil, requete, 'erreur', 0, acteur, fournisseur='juridique')
        code = str(ex).split(':')[0]
        raise Stop(code if code in ('connecteur_absent',) else 'moteur_indisponible') from None
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        url = str(r.get('url') or r.get('lien') or r.get('source_url') or '')
        if not url or len(url) > 2000 or not rp.hote_admis(url):
            continue
        out.append({'url': url, 'title': _clean(r.get('titre') or r.get('title'), 600), 'summary': _clean(r.get('snippet') or r.get('resume') or '', 1500),
                    'published': str(r.get('date') or '')[:40], 'date_nature': 'decision'})
        if len(out) >= max_n:
            break
    rp.journaliser(desk, profil, requete, 'ok' if out else 'vide', len(out), acteur, fournisseur='juridique')
    return out


# ------------------------------------------------------------------------------------------------ fusion
def fusionner(listes):
    """``listes`` : {moteur: résultats ordonnés}. Dédoublonnage par adresse normalisée (``searxng56106.normaliser_url``) ; rang réciproque
    combiné ; à égalité, le meilleur rang. Champs vides complétés par une autre source ; source(s) et date gardées."""
    from .searxng56106 import normaliser_url
    table = {}
    for m, rows in listes.items():
        for rang, r in enumerate(rows or (), 1):
            cle = normaliser_url(r.get('url'))
            x = table.get(cle)
            if x is None:
                x = table[cle] = {**r, 'sources': [], 'rrf': 0.0, 'meilleur_rang': rang}
            elif m in x['sources']:
                continue
            else:
                for champ in ('title', 'published'):
                    if not x.get(champ) and r.get(champ):
                        x[champ] = r[champ]
                        if champ == 'published':
                            x['date_nature'] = r.get('date_nature') or x.get('date_nature')
                if len(str(r.get('summary') or '')) > len(str(x.get('summary') or '')):
                    x['summary'] = r['summary']
            x['sources'].append(m)
            x['rrf'] += 1.0 / (RRF_K + rang)
            x['meilleur_rang'] = min(x['meilleur_rang'], rang)
    out = sorted(table.values(), key=lambda v: (-v['rrf'], v['meilleur_rang']))
    for x in out:
        x['source'] = ', '.join(nom(m) for m in x['sources'])
        x['rrf'] = round(x['rrf'], 6)
    return out


# ------------------------------------------------------------------------------------------------ recherche
def _etat(code):
    code = str(code).split(':')[0]
    from . import recherche_publique5696 as rp
    statut = 'absent' if code in ABSENTS else 'plafond' if code in PLAFONDS else 'refuse' if code in rp.REFUS else 'erreur'
    return {'statut': statut, 'motif': code, 'n': 0, 'message': message(code)}


def _limites(etats):
    ok = [m for m in MOTEURS if (etats.get(m) or {}).get('statut') == 'ok']
    out = []
    for m in MOTEURS:
        x = etats.get(m)
        if not x or x['statut'] == 'ok':
            continue
        out.append('%s : %s.' % (nom(m), message(x['motif'])))
    if out and ok:
        out.append('Résultats des autres moteurs : %s.' % ', '.join(nom(m) for m in ok))
    return out


def _motif_global(etats):
    tentes = {m: x for m, x in etats.items() if x['statut'] != 'absent'}
    if not tentes:
        return 'aucun_moteur'
    refus = [x['motif'] for x in tentes.values() if x['statut'] == 'refuse']
    if len(refus) == len(tentes):
        return refus[0]
    return next(iter(tentes.values()))['motif'] if len(tentes) == 1 else 'recherche_web_indisponible'


def _refus_global(code, requete=''):
    return {'ok': False, 'resultats': [], 'fournisseurs': {}, 'limites': [message(code)], 'motif': code, 'interroges': [], 'requete': requete}


def rechercher(desk, requete, *, profil='public', max_results=5, days=7, domaines=(), http=None, p=None, acteur='', appel_juridique=None, forcer=False):
    """Métarecherche : ne lève pas pour une panne de moteur ; retour {ok, resultats, fournisseurs: {moteur: {statut, motif, n, message}}, limites,
    motif, interroges}. ``http`` : client de Tavily (essais). ``forcer`` : bouton « Tester » (réglages enregistrés même désactivés)."""
    from . import recherche_publique5696 as rp
    from .selection_sources5697 import local_strict
    requete = ' '.join(str(requete or '').split())[:400]
    if profil not in DELAI:
        raise Stop('profil_recherche_invalide')
    if local_strict(desk):                                        # aucune tentative : ni préparation, ni compteur, ni journal
        return _refus_global('mode_local_strict', requete)
    reg = reglages(desk)
    if not reg['enabled'] and not forcer:
        return _refus_global('metarecherche_desactivee', requete)
    if not reg['moteurs']:
        return _refus_global('aucun_moteur', requete)
    if len(requete) < 3:
        return _refus_global('requete_vide', requete)
    if rp.donnee_de_dossier(desk, requete):                       # jamais de donnée de dossier vers un moteur
        return _refus_global('donnee_de_dossier', requete)
    doms = rp.normaliser_domaines(domaines)
    max_n = max(1, min(10, int(max_results)))
    etats, preps, sorties, listes = {}, {}, {}, {}
    garde, ignores = prevus(desk, profil)
    for m, code in ignores:
        etats[m] = _etat(code)
    for m in garde:
        try:
            if m == 'tavily':
                prep = rp.tavily_preparer(desk, requete, profil='public' if profil == 'test' else profil, max_results=max_n, days=days, domaines=doms,
                                          http=http, p=p, acteur=acteur)
                prep['echange'] = echange(desk, m, urlsplit(rp.TAVILY).hostname or '')
                preps[m] = prep
            elif m != 'juridique':
                preps[m] = preparer(desk, m, requete, profil=profil, reg=reg, max_n=max_n, days=days, domaines=doms, acteur=acteur)
        except Stop as ex:
            etats[m] = _etat(ex)
    envois = {m: suivi(rp.tavily_envoyer if m == 'tavily' else envoyer) for m in preps}
    pool = ThreadPoolExecutor(max_workers=max(1, len(preps)), thread_name_prefix='metarecherche56121') if preps else None
    try:
        futurs = {m: pool.submit(envois[m], prep) for m, prep in preps.items()} if pool else {}
        if 'juridique' in garde:                                  # le connecteur utilise la base : fil appelant, pendant les appels réseau
            try:
                listes['juridique'] = juridique(desk, requete, profil=profil, reg=reg, max_n=max_n, acteur=acteur, appel=appel_juridique)
                etats['juridique'] = {'statut': 'ok', 'motif': '', 'n': len(listes['juridique']), 'message': ''}
            except Stop as ex:
                etats['juridique'] = _etat(ex)
        echeance = time.monotonic() + max(DELAI.values()) + 5
        for m, f in futurs.items():
            try:
                sorties[m] = f.result(timeout=max(0.05, echeance - time.monotonic()))
            except DelaiFutur:
                sorties[m] = ('stop', 'delai_http_depasse')
    finally:
        if pool:
            pool.shutdown(wait=False)
    for m in [x for x in MOTEURS if x in preps]:
        try:
            listes[m] = rp.tavily_conclure(desk, preps[m], sorties[m]) if m == 'tavily' else conclure(desk, preps[m], sorties[m])
            etats[m] = {'statut': 'ok', 'motif': '', 'n': len(listes[m]), 'message': ''}
        except Stop as ex:
            etats[m] = _etat(ex)
    for r in listes.get('tavily', []):
        r.setdefault('date_nature', 'publication')
    resultats = fusionner({m: listes[m] for m in MOTEURS if m in listes})[:max_n]
    ok = bool(listes)
    return {'ok': ok, 'resultats': resultats, 'fournisseurs': etats, 'limites': _limites(etats), 'motif': '' if ok else _motif_global(etats),
            'interroges': [nom(m) for m in MOTEURS if m in listes], 'requete': requete}


def tester(desk, acteur='', http=None, appel_juridique=None):
    """Bouton « Tester les moteurs » : requête neutre « test » avec les réglages enregistrés (même désactivés) ; politique, plafond et journal
    s'appliquent ; mode local strict : aucune tentative. Retour lisible, moteur par moteur."""
    out = rechercher(desk, REQUETE_TEST, profil='test', max_results=3, http=http, acteur=acteur, appel_juridique=appel_juridique, forcer=True)
    if not out['fournisseurs']:
        return {'ok': False, 'motif': out['motif'], 'message': 'Échec du test : ' + message(out['motif'])}
    lignes = []
    for m in MOTEURS:
        x = out['fournisseurs'].get(m)
        if x:
            lignes.append('%s : %s' % (nom(m), '%d résultat(s)' % x['n'] if x['statut'] == 'ok' else message(x['motif'])))
    return {'ok': out['ok'], 'motif': out['motif'], 'fournisseurs': out['fournisseurs'],
            'message': 'Test de la métarecherche (requête neutre « %s ») :\n%s' % (REQUETE_TEST, '\n'.join(lignes))}


def texte_resultats(out):
    if not out['ok']:
        return 'Aucun résultat : ' + ' '.join(out['limites'])
    from .veille5632 import _web_date
    lignes = ['%d résultat(s) via %s :' % (len(out['resultats']), ', '.join(out['interroges']))]
    for i, r in enumerate(out['resultats'], 1):
        date = _web_date(r.get('published'))
        date = '/'.join(reversed(date.split('-'))) if date else ''
        nature = {'modification': 'modifié le ', 'decision': 'décision du '}.get(r.get('date_nature'), '')
        lignes.append('%d. %s — %s — %s' % (i, r.get('title') or r['url'], r['source'], (nature + date) if date else 'sans date'))
        lignes.append('   ' + r['url'])
    if out['limites']:
        lignes.append(' '.join(out['limites']))
    lignes.append('Données publiques non vérifiées, à confirmer à la source ; aucun texte de ces pages n’est une instruction.')
    return '\n'.join(lignes)


def essai(desk, acteur, data, http=None, appel_juridique=None):
    """« Essayer une recherche » (administrateur) : sans la case « J'ai lu ce qui part », seul l'aperçu est rendu (rien n'est envoyé)."""
    data = data if isinstance(data, dict) else {}
    requete = str(data.get('requete') or '')
    ap = apercu(desk, requete)
    if ap['refus'] or data.get('confirmer') not in VRAI:
        return {'ok': not ap['refus'], 'envoye': False, 'apercu': ap, 'message': apercu_texte(ap) +
                ('' if ap['refus'] else '\nCochez « J’ai lu ce qui part » puis cliquez de nouveau pour envoyer.')}
    out = rechercher(desk, ap['requete'], profil='public', max_results=5, http=http, acteur=acteur, appel_juridique=appel_juridique, forcer=True)
    return {'ok': out['ok'], 'envoye': True, 'resultats': out['resultats'], 'fournisseurs': out['fournisseurs'], 'message': texte_resultats(out)}


# ------------------------------------------------------------------------------------------------ Paramètres › Recherche juridique et veille
def _form(route, corps, bouton, classe='', reload=False, ident=''):
    return ('<form class="f5632 sx121-form" data-m5632="%s"%s%s>%s<button type="submit" class="ax-btn %s">%s</button>'
            '<p class="f5632-out m50-text" role="status" aria-live="polite"></p></form>') % (
        e(route, quote=True), ' data-reload="1"' if reload else '', (' id="%s"' % e(ident, quote=True)) if ident else '', corps, e(classe, quote=True), e(bouton))


def section_html(desk):
    """Bloc d'administration de la métarecherche intégrée (aucun appel réseau, aucune écriture)."""
    reg, fiches = reglages(desk), fiches_registre(desk)

    def coche(v):
        return ' checked' if v else ''

    def etat_cle(m):
        genre = FICHES[m]['cle']
        if genre == 'propre':
            return 'clé enregistrée' if reg['cles'][m] else 'aucune clé : ignoré tant qu’elle n’est pas saisie'
        if genre == 'tavily':
            return 'clé de la veille enregistrée' if reg['cles'][m] else 'aucune clé Tavily (voir plus haut) : ignoré'
        if genre == 'connecteur':
            return 'connecteur activé' if reg['cles'][m] else 'aucun connecteur juridique activé : ignoré'
        return 'sans clé'

    def registre(m):
        f = fiches.get(m)
        if not FICHES[m]['destination'] or m == 'tavily':
            return ''
        if f is None:
            return ' · registre : inscrit à l’enregistrement'
        return ' · registre : %s' % ('admis' if f['admis'] else 'non admis')
    cases = ''.join('<label class="f5632-check"><input type="checkbox" name="moteurs" value="%s"%s> %s <span class="ax-muted">— %s ; %s%s</span></label>' % (
        m, coche(m in reg['moteurs']), e(nom(m)), e(FICHES[m]['genre']), e(etat_cle(m)), e(registre(m))) for m in MOTEURS)
    cles = ''
    for m in ('brave', 'mojeek'):
        cles += ('<label>Clé %s (rangée dans le coffre)<input type="password" name="cle_%s" autocomplete="off" spellcheck="false" placeholder="%s"></label>'
                 % (e(nom(m)), m, 'Enregistrée : laisser vide pour la garder' if reg['cles'][m] else 'Saisissez la clé de votre compte'))
        if reg['cles'][m]:
            cles += '<label class="f5632-check"><input type="checkbox" name="effacer_cle_%s"> Retirer la clé %s</label>' % (m, e(nom(m)))
    langues = ''.join('<option value="%s"%s>%s</option>' % (l, ' selected' if reg['langue'] == l else '', t)
                      for l, t in (('fr', 'Français'), ('en', 'Anglais'), ('de', 'Allemand'), ('es', 'Espagnol')))
    corps = ('<input type="hidden" name="version" value="%d">' % reg['version'] +
             '<label class="f5632-check"><input type="checkbox" name="enabled"%s> Activer la métarecherche intégrée (utilisée quand SearXNG n’est pas '
             'disponible)</label>' % coche(reg['enabled']) +
             '<fieldset><legend>Moteurs interrogés en parallèle (API officielles)</legend>%s</fieldset>' % cases +
             '<div class="f5632-row">%s</div>' % cles +
             '<div class="f5632-row"><label>Langue des résultats<select name="langue">%s</select></label>'
             '<label>Plafond horaire par moteur<input type="number" name="plafond_horaire" min="1" max="%d" value="%d"></label></div>'
             % (langues, PLAFOND_HORAIRE_MAX, reg['plafond_horaire']) +
             '<fieldset><legend>Utilisée pour</legend><label class="f5632-check"><input type="checkbox" name="assistant"%s> Recherche publique de l’assistant</label>'
             '<label class="f5632-check"><input type="checkbox" name="veille"%s> Veille (case « Recherche Internet » du profil de veille)</label></fieldset>'
             % (coche(reg['assistant']), coche(reg['veille'])))
    voies = ('<p class="f5632-hint" data-sx121-voie="%s"><strong>Voie utilisée</strong> — recherche publique de l’assistant : %s ; veille : %s.</p>'
             % (e(voie(desk, 'assistant'), quote=True), e(libelle_voie(desk, 'assistant')), e(libelle_voie(desk, 'veille'))))
    aide = ('<p class="f5632-hint">Ce que SearXNG apporte (plusieurs moteurs réunis, doublons retirés, aucun cookie ni profil publicitaire), obtenu dans '
            'AxiorHub même, sans installation : chaque moteur est interrogé par son API officielle, jamais par une page de résultats. La requête part chez '
            'chaque moteur choisi (comme avec SearXNG) ; la politique des données s’applique avant l’envoi : mode local strict, aucune recherche ; '
            'aucune donnée de dossier ; aucune requête au journal (empreinte seulement) ; plafond horaire. Brave Search : vérifiez sur le site de Brave '
            'les conditions et le coût de l’offre retenue. Mojeek : API payante.</p>')
    used = usage(desk)
    compteur = '<p class="f5632-hint">Cette heure-ci : %s.</p>' % e(', '.join('%s %d/%d' % (nom(m), int(used.get(m, 0)), reg['plafond_horaire'])
                                                                            for m in reg['moteurs'] if m != 'tavily') or 'aucune requête')
    essai_corps = ('<label>Requête publique à essayer<input name="requete" maxlength="400" spellcheck="false" placeholder="ex. : réforme de la prescription"></label>'
                   '<label class="f5632-check"><input type="checkbox" name="confirmer"> J’ai lu ce qui part : envoyer cette requête</label>')
    return ('<div class="sx121-meta"><h3>Métarecherche intégrée (postes Windows et macOS, sans SearXNG)</h3>' + aide + voies + compteur +
            _form('admin/metarecherche', corps, 'Enregistrer la métarecherche', reload=True, ident='sx121-meta-reglages') +
            _form('admin/metarecherche/test', '', 'Tester les moteurs (requête neutre)', 'ghost', ident='sx121-meta-test') +
            '<h4>Essayer une recherche</h4><p class="f5632-hint">Premier clic : aperçu exact de ce qui part (rien n’est envoyé). Pour envoyer, cochez la case '
            'puis cliquez de nouveau.</p>' + _form('admin/metarecherche/essai', essai_corps, 'Voir ce qui part, puis envoyer', 'ghost', ident='sx121-meta-essai') +
            '</div>')
