"""5.6.97 (lot proteger, B02 et J07) : choix des sources juridiques AVANT tout appel réseau.

Défaut corrigé : ``registre5634.search()`` connaissait la sélection mais appelait ``research_enabled_mcp()`` sans la transmettre ; la boucle des
connecteurs (``extensions364.legal_connector_search``) interrogeait alors tous les connecteurs actifs et le tri venait après l'appel. Une
sélection vide redevenait « tous ».

Règles :
- ``None`` (non précisé) : les sources autorisées par défaut, c'est-à-dire actives pour cette installation et cette capacité ;
- liste vide : aucune source, donc aucun appel ;
- identifiant inconnu : erreur de validation (``fournisseur_juridique_invalide``), avant tout appel ;
- source demandée mais inactive (désactivée, non testée, révoquée) : écartée, aucun appel ;
- zones demandées : seules les sources qui couvrent l'une d'elles ;
- mode local strict de la politique des données (ou politique illisible) : aucune source externe (MCP, API REST). Seule une source dont le
  transport est local (index intégré, ``transport`` ou ``protocol`` = ``local``/``integre``) reste possible.

L'ensemble retenu (``Selection.ids``) est transmis jusqu'à chaque transport : le registre, la recherche MCP, la boucle des connecteurs et
la recherche REST le revérifient juste avant de se connecter. Aucune lecture réseau ici : catalogue et état viennent de la configuration.

5.6.119 (lot C, C6) : choix des sources PAR LE CODE, en deux temps (``choisir``) — la famille d'abord (France, Union européenne, registres et
données publiques, étranger par pays, États-Unis), puis l'outil, par proximité calculée en local sur la question anonymisée (mots-clés, et
index sémantique local s'il est actif) ; le modèle ne choisit pas l'outil. Chaque outil est marqué ``reseau`` ou ``local`` (``acces``) ; en
mode local strict seuls les outils ``local`` sont proposés et aucun appel n'est tenté. L'administrateur active ou désactive des groupes
(familles) et règle « lecture seule » (activé par défaut), qui l'emporte même sur un outil demandé nommément (``outils_permis``).
"""
from collections import namedtuple
import json
import re

from .common import Stop, fold

Selection = namedtuple('Selection', 'ids ecartes local_strict demande')
LOCAUX = frozenset(('local', 'integre', 'index_local'))
MOTIFS = {'fournisseur_juridique_invalide': 'Source juridique inconnue : la recherche n’a pas été lancée.',
          'source_inactive': 'Source désactivée, non testée ou révoquée : elle n’a pas été interrogée.',
          'hors_zone': 'Source sans couverture du territoire demandé : elle n’a pas été interrogée.',
          'mode_local_strict': 'Mode local strict : cette source n’est pas interrogée (seules les bases de droit public le sont, si la politique les admet).',
          'nom_de_partie_dans_la_requete': 'Mode local strict : la requête contient une donnée de dossier (nom de partie, référence) ; elle n’est pas partie. Reformulez-la de façon générique.',
          'aucune_source_choisie': 'Aucune source choisie : aucune recherche n’a été lancée.'}


def normaliser(demande):
    """``None`` reste ``None`` ; une chaîne « a, b » ou une liste devient un tuple d'identifiants en minuscules, sans doublon. Un élément qui
    n'est pas une chaîne est une erreur de validation (jamais ignoré en silence, jamais « tous »)."""
    if demande is None:
        return None
    if isinstance(demande, str):
        demande = [x for x in demande.split(',') if x.strip()]
    if not isinstance(demande, (list, tuple, set, frozenset)):
        raise Stop('fournisseur_juridique_invalide')
    out = []
    for pid in demande:
        if not isinstance(pid, str) or not pid.strip():
            raise Stop('fournisseur_juridique_invalide')
        out.append(pid.strip().lower())
    return tuple(dict.fromkeys(out))


def local_strict(desk):
    """Vrai en mode local strict ; une politique illisible vaut local strict (aucun appel externe par défaut)."""
    from . import data_policy5689
    try:
        return data_policy5689.charger(desk.c.get('state_dir'))['mode'] == 'local_strict'
    except Exception:   # noqa: BLE001 — PolitiqueIllisible ou base inaccessible : bloqué, jamais ouvert
        return True


def bases_juridiques_admises(desk):
    """5.6.123 : vrai si les bases de droit public restent consultables en mode local strict (politique des données, ``bases_juridiques``,
    activé par défaut). Une politique illisible : faux (rien ne part)."""
    from . import data_policy5689
    try:
        return bool(data_policy5689.charger(desk.c.get('state_dir')).get('bases_juridiques', True))
    except Exception:   # noqa: BLE001
        return False


def est_base_juridique(entree):
    """Fiche du catalogue d'une base de droit public (catégorie « droit »)."""
    return isinstance(entree, dict) and entree.get('category') == 'droit'


def motif_juridique(desk, requete='', provider=None):
    """5.6.123 : '' si une recherche dans une base de droit public peut partir ; sinon le motif (jamais d'appel ici).
    Hors mode local strict : ''. En local strict : base de droit public du catalogue (``provider`` ; ``None`` = toute base de droit), réglage
    ``bases_juridiques`` actif, et requête GÉNÉRIQUE (aucun nom de partie ni référence de dossier : ``nom_de_partie_dans_la_requete``)."""
    if not local_strict(desk):
        return ''
    if not bases_juridiques_admises(desk):
        return 'mode_local_strict'
    if provider is not None:
        from . import registre5634
        if not est_base_juridique(registre5634.catalog().get(str(provider))):
            return 'mode_local_strict'
    if requete:
        from .data_policy5689 import donnee_de_dossier
        try:
            if donnee_de_dossier(desk.c, requete):
                return 'nom_de_partie_dans_la_requete'
        except Exception:   # noqa: BLE001 — détection impossible : la requête ne part pas
            return 'nom_de_partie_dans_la_requete'
    return ''


def requete_sortante(desk, requete):
    """5.6.124 (audit B123-12, décision de l'avocat « Pseudonymiser et envoyer ») : la requête RÉELLEMENT envoyée à une base de droit
    public — noms (connus ou non), montants, IBAN, numéros et dates précises remplacés par des marqueurs ; jamais bloquée pour autant.
    Rend ``(requete, masques)``."""
    from .requete_pseudo56124 import pseudonymiser
    out = pseudonymiser(getattr(desk, 'c', None) or {}, requete)
    return out['requete'], out['masques']


def est_locale(entree):
    return str(entree.get('transport') or entree.get('protocol') or '').lower() in LOCAUX


def _anciens_connecteurs(desk):
    """Connecteurs actifs installés avant le catalogue (sans champ ``provider``), reconnus à leur nom comme le fait la boucle des connecteurs :
    actifs, testés, envoi externe admis. Lecture de la configuration seulement."""
    from .extensions364 import _legal_provider
    out = []
    for item in (desk.c.get('lawve_extensions') or {}).values():
        if (isinstance(item, dict) and item.get('kind') == 'connector' and item.get('enabled') and item.get('external_data_allowed')
                and (item.get('last_test') or {}).get('status') == 'ok'):
            pid = _legal_provider(item)
            if pid and pid not in out:
                out.append(pid)
    return out


def toutes_locales(ids):
    """Vrai si l'ensemble n'est fait que de sources locales (adaptateurs intégrés) ; un ensemble vide n'est pas « local »."""
    from . import registre5634
    catalogue = registre5634.catalog()
    return bool(ids) and all(pid in catalogue and est_locale(catalogue[pid]) for pid in ids)


def item_local(item, pid):
    """Connecteur réellement local : son transport ET la fiche du catalogue le disent (un connecteur distant d'une fiche « intégrée » ne l'est pas)."""
    from . import registre5634
    entree = registre5634.catalog().get(pid)
    return bool(entree) and est_locale(entree) and str(item.get('transport') or '').lower() in LOCAUX


def selectionner(desk, demande=None, zones=None, capacite='search'):
    """Sources à interroger pour cette demande. Lève ``Stop('fournisseur_juridique_invalide')`` pour un identifiant inconnu."""
    from . import registre5634
    catalogue = registre5634.catalog()
    if demande is None:   # 5.6.119 (lot E3) : connecteurs imposés par l'utilisateur pour cette mission, revérifiés ici comme une demande nommée
        from .forcages56119 import connecteurs_forces
        demande = connecteurs_forces()
    ids = normaliser(demande)
    if ids is not None:
        inconnus = [pid for pid in ids if pid not in catalogue]
        if inconnus:
            raise Stop('fournisseur_juridique_invalide')
    actives = [r['id'] for r in registre5634.available(desk, capacite)]
    actives += [pid for pid in _anciens_connecteurs(desk) if pid in catalogue and pid not in actives]
    zones = {str(z).strip().upper() for z in (zones or ()) if str(z).strip()}
    strict = local_strict(desk)
    gardes, ecartes = [], {}
    for pid in (tuple(actives) if ids is None else ids):
        entree = catalogue[pid]
        if pid not in actives:
            ecartes[pid] = 'source_inactive'
        elif zones and not zones & {str(t).upper() for t in entree.get('territories') or ()}:
            ecartes[pid] = 'hors_zone'
        elif strict and not est_locale(entree) and not (est_base_juridique(entree) and bases_juridiques_admises(desk)):   # 5.6.123 : bases de droit public admises
            ecartes[pid] = 'mode_local_strict'
        else:
            gardes.append(pid)
    return Selection(tuple(dict.fromkeys(gardes)), ecartes, strict, ids)


def autorises(desk, providers):
    """Ensemble autorisé transmis à un transport : ``None`` (appel d'un ancien parcours) = sélection par défaut recalculée ici."""
    if providers is None:
        return frozenset(selectionner(desk).ids)
    return frozenset(normaliser(providers) or ())


def rapports_ecartes(selection):
    """Lignes de rapport lisibles pour les sources écartées (aucun appel n'est parti vers elles)."""
    return [{'provider': pid, 'status': 'skipped', 'error': motif, 'message': MOTIFS.get(motif, motif)} for pid, motif in selection.ecartes.items()]


# ================================================================================================ 5.6.119 (lot C, C6) : choix en deux temps
FAMILLES = {'france': 'France', 'ue': 'Union européenne', 'registres': 'Registres et données publiques', 'etranger': 'Étranger',
            'americain': 'États-Unis'}
PAYS_LIBELLES = {'DE': 'Allemagne', 'ES': 'Espagne', 'GB': 'Royaume-Uni', 'CA': 'Canada', 'US': 'États-Unis', 'FI': 'Finlande'}
CATEGORIES_REGISTRES = frozenset(('entreprises', 'donnees_publiques', 'patrimoine'))
TERRITOIRES_UE = frozenset(('UE', 'CEDH', 'INT'))
# Mots repliés (minuscules, sans accents) qui rapprochent une question d'une famille ; « pays » pour l'étranger.
MOTS_FAMILLES = {
    'france': ('code civil', 'code de commerce', 'code du travail', 'code de procedure', 'code penal', 'code de la consommation', 'cassation',
               'conseil d etat', 'conseil constitutionnel', 'legifrance', 'tribunal judiciaire', 'cour d appel', 'prud', 'juge des referes',
               'loi n', 'decret', 'jorf', 'droit francais', 'en france'),
    'ue': ('directive', 'reglement (ue)', 'reglement ue', 'reglement europeen', 'cjue', 'union europeenne', 'celex', 'eur-lex', 'rgpd', 'tfue',
           'charte des droits fondamentaux', 'cedh', 'convention europeenne', 'droit europeen', 'droit de l union'),
    'registres': ('siren', 'siret', 'kbis', 'rcs', 'bodacc', 'dirigeant', 'beneficiaire effectif', 'societe', 'entreprise', 'immatriculation',
                  'comptes annuels', 'capital social', 'inpi', 'donnees publiques', 'etablissement'),
    'americain': ('etats-unis', 'etats unis', 'americain', 'u.s.c', 'usc', 'federal court', 'court of appeals', 'supreme court', 'delaware',
                  'new york', 'californie', 'cour federale americaine'),
}
MOTS_PAYS = {'DE': ('allemagne', 'allemand', 'bgb', 'hgb', 'bundes', 'gesetz'), 'ES': ('espagne', 'espagnol', 'boe', 'codigo'),
             'GB': ('royaume-uni', 'royaume uni', 'angleterre', 'anglais', 'england', 'legislation.gov', 'act 19', 'act 20'),
             'CA': ('canada', 'canadien', 'quebec', 'quebecois', 'ontario'),
             'FI': ('finlande', 'finlandais', 'suomi', 'finlex')}   # 5.6.122 (lot FI)
DESCRIPTIONS = {'france': 'droit français : codes, lois, décrets, Cour de cassation, Conseil d’État',
                'ue': 'droit de l’Union européenne : directives, règlements, CJUE, CEDH',
                'registres': 'registres d’entreprises et données publiques : SIREN, dirigeants, comptes, BODACC',
                'etranger': 'droit étranger : Allemagne, Espagne, Royaume-Uni, Canada',
                'americain': 'droit américain : décisions fédérales et des États'}
SETTING_REGLAGES = 'selection56119:reglages'
MOTS_ECRITURE = ('create', 'update', 'delete', 'remove', 'write', 'send', 'post', 'submit', 'upload', 'insert', 'modify', 'edit', 'pay', 'order',
                 'publish', 'sign', 'set', 'add', 'put', 'patch', 'creer', 'modifier', 'supprimer', 'envoyer', 'deposer', 'enregistrer', 'ajouter',
                 'payer', 'publier', 'signer', 'commander', 'transmettre')
MOTIFS.update({'groupe_desactive': 'Groupe de sources désactivé par l’administrateur : elle n’a pas été interrogée.',
               'hors_famille': 'Source d’une autre famille que celle de la question : elle n’a pas été interrogée.',
               'outil_lecture_seule': 'Lecture seule : cet outil modifie des données, il n’est pas proposé (même demandé nommément).'})
MESSAGES = {'outil_lecture_seule': MOTIFS['outil_lecture_seule'], 'groupe_inconnu': 'Groupe de sources inconnu.',
            'version_perimee': 'Le réglage a changé depuis l’affichage : rechargez la page.', 'cle_requise': 'Demande incomplète : rechargez la page.',
            'role_insuffisant': 'Votre rôle ne permet pas cette action.', 'introuvable': 'Action introuvable.',
            'reglages_enregistres': 'Réglages des sources enregistrés.'}
PREFIXE = 'm56119/selection/'


def _libelle_droit(code):
    from .juridiction56120 import libelle
    return libelle(code)


def acces(entree):
    """Marquage d'un outil du registre : ``local`` (index intégré, aucun réseau) ou ``reseau``."""
    return 'local' if est_locale(entree) else 'reseau'


def _droit(droit):
    """Droit retenu pour les familles : code donné, sinon le droit par défaut (5.6.120, lot QA : jamais « FR » supposé en dur)."""
    from .juridiction56120 import DROIT_PAR_DEFAUT, PROFILS
    return droit if droit in PROFILS else DROIT_PAR_DEFAUT


def droit_de(desk, matter_id=None):
    """5.6.120 (lot QA) : droit du dossier, sinon celui du cabinet (``juridiction56120.droit``)."""
    from .juridiction56120 import droit
    return droit(desk, matter_id)


def famille_par_defaut(droit=None):
    """(famille, pays) « chez soi » du droit : France pour le droit français, Canada (étranger) pour le droit québécois."""
    from .juridiction56120 import PROFILS
    if droit == 'US':
        return 'americain', 'US'
    return tuple(PROFILS[_droit(droit)]['famille_par_defaut'])


def familles_de(entree, droit=None):
    """``[(famille, pays)]`` d'une entrée du registre : catégorie (registres) puis territoires couverts ; ``pays`` pour l'étranger.
    5.6.120 (lot QA) : ``droit`` (du dossier, sinon du cabinet) donne le pays des registres et la famille d'une entrée sans territoire."""
    out = []
    from .juridiction56120 import PROFILS
    pays_droit = PROFILS[_droit(droit)]['pays']
    if str(entree.get('category') or '') in CATEGORIES_REGISTRES or 'entreprise' in fold(str(entree.get('coverage') or '')):
        zones = {str(z).upper().split('-')[0] for z in entree.get('territories') or () if z}
        out.extend(('registres', z) for z in sorted(zones or {pays_droit}))
    else:
        for t in entree.get('territories') or ():
            t = str(t).upper()
            if t == 'FR':
                f = ('france', 'FR')
            elif t in TERRITOIRES_UE:
                f = ('ue', '')
            elif t.startswith('US'):
                f = ('americain', 'US')
            else:
                f = ('etranger', t.split('-')[0])
            if f not in out:
                out.append(f)
    return out or [famille_par_defaut(droit)]


def catalogue_marque(droit=None):
    """Registre enrichi : ``acces`` (``reseau``/``local``), ``familles`` et ``pays`` de chaque source (lecture de la configuration seule)."""
    from . import registre5634
    out = {}
    for pid, e in registre5634.catalog().items():
        fam = familles_de(e, droit)
        out[pid] = {**e, 'acces': acces(e), 'familles': sorted({f for f, _ in fam}), 'pays': sorted({p for _, p in fam if p})}
    return out


def _compte(texte, mots):
    t = ' ' + re.sub(r'\s+', ' ', fold(texte).replace('’', ' ').replace("'", ' ')) + ' '
    return sum(1 for m in mots if (' ' + m) in t or (len(m) > 4 and m in t))


def semantique_locale(desk):
    """Proximité par l'index sémantique LOCAL s'il est actif (empreintes Ollama ou moteur local, adresse locale imposée par ``rag.Embedder``) ;
    ``None`` s'il est inactif ou indisponible : les mots-clés suffisent alors, sans erreur."""
    rag = desk.c.get('rag') or {}
    if not rag.get('enabled'):
        return None
    try:
        from .rag import Embedder, cosine
        emb = Embedder({**(desk.c.get('ollama') or {}), 'state_dir': desk.c.get('state_dir', '')}, rag, desk.c.get('state_dir', ''))
    except Exception:   # noqa: BLE001 — index sémantique indisponible : mots-clés seuls
        return None

    def mesurer(question, textes):
        try:
            vecteurs = emb.embed([question] + list(textes))
        except Exception:   # noqa: BLE001
            return [0.0] * len(textes)
        return [max(0.0, cosine(vecteurs[0], v)) for v in vecteurs[1:]]
    return mesurer


def scores_familles(question, semantique=None):
    """Score local de chaque famille pour la question anonymisée : mots-clés (1 par mot trouvé), plus la proximité sémantique locale (0 à 1)
    si elle est fournie. Rend ``({famille: score}, {pays: score})``."""
    scores = {f: float(_compte(question, MOTS_FAMILLES.get(f, ()))) for f in FAMILLES}
    pays = {p: float(_compte(question, m)) for p, m in MOTS_PAYS.items()}
    scores['etranger'] = max(pays.values()) if pays else 0.0
    if semantique is not None:
        familles = list(FAMILLES)
        for f, s in zip(familles, semantique(question, [DESCRIPTIONS[f] for f in familles])):
            scores[f] += round(float(s), 4)
    return scores, pays


NEGATION = re.compile(
    r"\b(?:ne\s+(?:pas|jamais)\s+(?:utiliser|citer|retenir|mobiliser|appliquer|invoquer|consulter|interroger|chercher\s+dans)"
    r"|n'(?:utilise|utilisez|applique|appliquez|invoque|invoquez|consulte|consultez)\s+(?:pas|jamais)"
    r"|sans\s+(?:recourir\s+(?:a|aux?)|utiliser|appliquer|invoquer|consulter|se\s+referer\s+(?:a|aux?))"
    r"|a\s+l'exclusion\s+(?:de|des|du)|en\s+excluant|ni|except(?:e|ing)?|excluding|do\s+not\s+use|without|ohne)\b[^.;:!?\n]*")


def choisir_famille(question, zones=None, semantique=None, droit=None):
    """(famille, pays, scores, motif) : zone demandée d'abord (elle fixe la famille), sinon la meilleure proximité ; aucune proximité : famille
    du droit du dossier ou du cabinet (France pour un cabinet français, Canada pour le droit québécois), motif ``famille_par_defaut``."""
    zones = [str(z).strip().upper() for z in (zones or ()) if str(z).strip()]
    # L'instruction de langue concerne la sortie, jamais le territoire.
    q = re.sub(r'\b(?:en|in|auf)\s+(?:anglais|espagnol|allemand|francais|english|spanish|german|french|deutsch|englisch)\b', ' ', fold(question or ''))
    # 5.6.122 (CJ7) : un territoire écarté par l'avocat (« ne pas utiliser la fiscalité espagnole », « ni le droit allemand », « sans
    # recourir au droit espagnol ») ne compte jamais pour lui ; la proposition niée est retirée jusqu'à la ponctuation suivante.
    q = NEGATION.sub(' ', q)
    scores, pays = scores_familles(q, semantique)
    if zones:
        f, p = familles_de({'territories': zones}, droit)[0]
        return f, p, scores, 'zone_demandee'
    chez_soi, pays_soi = famille_par_defaut(droit)
    meilleur = max(FAMILLES, key=lambda f: (scores[f], f == chez_soi))
    if scores[meilleur] <= 0:
        return chez_soi, pays_soi, scores, 'famille_par_defaut'
    p = ''
    if meilleur == 'etranger':
        p = pays_soi if chez_soi == 'etranger' and pays.get(pays_soi, 0) >= max(pays.values()) else max(pays, key=lambda k: pays[k])
    elif meilleur == 'france':
        p = 'FR'
    elif meilleur == 'registres':
        from .juridiction56120 import PROFILS
        p = PROFILS[_droit(droit)]['pays']
    elif meilleur == 'americain':
        p = 'US'
    return meilleur, p, scores, 'proximite_locale'


def reglages(desk):
    """``{'groupes': {famille: actif}, 'lecture_seule', 'version', ...}`` ; défaut : tous les groupes actifs, lecture seule ACTIVÉE."""
    try:
        brut = desk.settings(SETTING_REGLAGES, None)
    except Exception:   # noqa: BLE001 — réglage illisible : défaut prudent
        brut = None
    brut = brut if isinstance(brut, dict) else {}
    groupes = brut.get('groupes') if isinstance(brut.get('groupes'), dict) else {}
    return {'groupes': {f: bool(groupes.get(f, True)) for f in FAMILLES}, 'lecture_seule': brut.get('lecture_seule', True) is not False,
            'version': int(brut.get('version') or 0) if str(brut.get('version') or '0').isdigit() else 0, 'cle': str(brut.get('cle') or ''),
            'modifie_par': str(brut.get('modifie_par') or ''), 'modifie_le': str(brut.get('modifie_le') or '')}


def enregistrer_reglages(desk, owner, role, data):
    """Administrateur ; version attendue (409) ; clé d'idempotence ; point de contrôle de pause ; journal d'audit. ``data`` : ``groupes``
    (liste des familles actives ou dictionnaire), ``lecture_seule`` (booléen), ``version``, ``cle``."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    cle = str(data.get('cle') or '')
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', cle):
        raise Stop('cle_requise')
    actuel = reglages(desk)
    if actuel['cle'] == cle:
        return actuel
    try:
        attendue = int(data.get('version'))
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != actuel['version']:
        raise Stop('version_perimee')
    g = data.get('groupes', [f for f, v in actuel['groupes'].items() if v])
    if isinstance(g, str):
        g = [x for x in g.split(',') if x.strip()]
    if isinstance(g, dict):
        g = [f for f, v in g.items() if v]
    if not isinstance(g, (list, tuple)) or any(str(f) not in FAMILLES for f in g):
        raise Stop('groupe_inconnu')
    lecture = data.get('lecture_seule', actuel['lecture_seule'])
    lecture = lecture if isinstance(lecture, bool) else str(lecture).lower() in ('1', 'true', 'oui', 'on')
    from .pause5629 import checkpoint
    checkpoint(desk)
    from datetime import datetime, timezone
    nouveau = {'groupes': {f: f in g for f in FAMILLES}, 'lecture_seule': lecture, 'version': actuel['version'] + 1, 'cle': cle,
               'modifie_par': str(owner or '')[:120], 'modifie_le': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (SETTING_REGLAGES, json.dumps(nouveau, ensure_ascii=False)))
    desk.db.commit()
    desk.audit('selection56119_reglages', {'groupes': [f for f in FAMILLES if f in g], 'lecture_seule': lecture, 'version': nouveau['version'], 'owner': owner})
    return reglages(desk)


def _mots_outil(entree):
    return ' '.join(str(entree.get(k) or '') for k in ('id', 'name', 'coverage', 'category')) + ' ' + ' '.join(entree.get('capabilities') or ())


def choisir(desk, question, capacite='search', demande=None, zones=None, semantique=None, matter_id=None):
    """Choix des sources par le code, en deux temps, AVANT tout appel (le modèle ne choisit pas l'outil).

    1. famille (``choisir_famille`` sur la question ANONYMISÉE) ; 2. outils de cette famille parmi ceux que ``selectionner`` retient (actifs,
    zone, local strict : seuls les outils ``local``), groupes désactivés écartés même demandés nommément ; classés par proximité locale entre la
    question et la fiche de l'outil (ordre du registre à égalité). Rend ``{famille, famille_libelle, pays, pays_libelle, motif, scores, ids,
    outils, ecartes, local_strict, explication}`` ; ``ids`` est l'ensemble à transmettre aux transports (``Selection.ids``)."""
    droit = droit_de(desk, matter_id)          # 5.6.120 (lot QA) : droit du dossier, sinon celui du cabinet
    famille, pays, scores, motif = choisir_famille(question, zones, semantique, droit)
    sel = selectionner(desk, demande, zones, capacite)
    regl = reglages(desk)
    cat = catalogue_marque(droit)
    ecartes = dict(sel.ecartes)
    candidats = []
    for pid in sel.ids:
        e = cat[pid]
        fam = familles_de(e, droit)
        if not any(regl['groupes'].get(f, True) for f, _ in fam):
            ecartes[pid] = 'groupe_desactive'
        elif sel.demande is None and not any(f == famille and (not pays or not p or p == pays) for f, p in fam):
            ecartes[pid] = 'hors_famille'   # une source demandée nommément n'est jamais écartée pour sa famille, seulement par les règles
        else:
            candidats.append(pid)
    q = question or ''
    ordre = list(cat)
    classes = sorted(candidats, key=lambda pid: (-_compte(q, [m for m in re.findall(r'[a-z0-9]{4,}', fold(_mots_outil(cat[pid])))]), ordre.index(pid)))
    outils = [{'id': pid, 'nom': cat[pid]['name'], 'acces': cat[pid]['acces'], 'familles': cat[pid]['familles']} for pid in classes]
    libelle = FAMILLES[famille] + (' — ' + PAYS_LIBELLES.get(pays, pays) if famille == 'etranger' and pays else '')
    defaut = 'aucun indice : droit français par défaut' if droit == 'FR' else 'aucun indice : %s par défaut' % _libelle_droit(droit).lower()
    explication = ('Famille retenue : %s (%s). ' % (libelle, {'zone_demandee': 'territoire demandé', 'famille_par_defaut': defaut,
                                                           'proximite_locale': 'proximité calculée sur ce poste'}[motif])
                   + ('Sources : %s.' % ', '.join(o['nom'] for o in outils) if outils else 'Aucune source utilisable : aucune recherche ne part.')
                   + (' Mode local strict : seules les sources locales sont proposées.' if sel.local_strict else ''))
    return {'famille': famille, 'famille_libelle': libelle, 'pays': pays, 'pays_libelle': PAYS_LIBELLES.get(pays, pays), 'motif': motif, 'scores': scores,
            'ids': tuple(classes), 'outils': outils, 'ecartes': ecartes, 'local_strict': sel.local_strict, 'explication': explication,
            'selection': Selection(tuple(classes), ecartes, sel.local_strict, sel.demande)}


def outil_en_ecriture(outil):
    """Vrai si un outil MCP modifie des données : annotation ``destructiveHint``, ou absence de ``readOnlyHint`` avec un nom d'action
    d'écriture (créer, modifier, supprimer, envoyer, déposer, payer…). Un outil annoté ``readOnlyHint`` et non destructif est une lecture."""
    outil = outil if isinstance(outil, dict) else {'name': str(outil or '')}
    ann = outil.get('annotations') if isinstance(outil.get('annotations'), dict) else {}
    if ann.get('destructiveHint') is True:
        return True
    if ann.get('readOnlyHint') is True:
        return False
    nom = re.sub(r'([a-z])([A-Z])', r'\1_\2', str(outil.get('name') or '')).lower()
    mots = [m for m in re.split(r'[^a-z0-9]+', fold(nom)) if m]
    return any(m in MOTS_ECRITURE for m in mots)


def outils_permis(desk, outils, nomme=None):
    """Outils proposables. « Lecture seule » (réglage de l'administrateur, activé par défaut) l'emporte sur tout : les outils d'écriture sont
    retirés, et un outil d'écriture demandé nommément est refusé (``Stop('outil_lecture_seule')``), jamais appelé."""
    outils = list(outils or ())
    if not reglages(desk)['lecture_seule']:
        return outils
    if nomme:
        cible = next((t for t in outils if (t.get('name') if isinstance(t, dict) else str(t)) == nomme), {'name': nomme})
        if outil_en_ecriture(cible):
            raise Stop('outil_lecture_seule')
    return [t for t in outils if not outil_en_ecriture(t)]


# ------------------------------------------------------------------------------------------------ Paramètres › Sources juridiques
def section_html(desk, role='administrateur'):
    """Bloc « Choix des sources » : groupes activables, lecture seule, marquage réseau/local de chaque source. GET sans écriture."""
    from html import escape as e
    import secrets
    r = reglages(desk)
    cat = catalogue_marque(droit_de(desk))
    lignes = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (
        e(x['name']), e(', '.join(FAMILLES[f] for f in x['familles'])), 'Sur ce serveur (local)' if x['acces'] == 'local' else 'Par le réseau')
        for x in cat.values())
    form = ''
    if role == 'administrateur':
        cases = ''.join('<label class="m5-check"><input type="checkbox" name="groupes" value="%s"%s> %s</label>' % (f, ' checked' if r['groupes'][f] else '', e(l))
                        for f, l in FAMILLES.items())
        form = ('<form class="m5-form" data-api="%sreglages" data-reload><input type="hidden" name="version" value="%d"><input type="hidden" name="cle" value="%s">'
                '<fieldset><legend>Groupes de sources proposés</legend>%s</fieldset>'
                '<label class="m5-check"><input type="checkbox" name="lecture_seule" value="1"%s> Lecture seule : aucun outil qui modifie des données, même demandé nommément</label>'
                '<button class="ax-btn" type="submit">Enregistrer</button><p role="status" class="m5-status"></p></form>') % (
            PREFIXE, r['version'], secrets.token_hex(12), cases, ' checked' if r['lecture_seule'] else '')
    return ('<section class="ax-card s56119" id="selection56119"><h2>Choix des sources</h2><p class="ax-muted">Le logiciel choisit lui-même la famille '
            'de sources (France, Union européenne, registres, étranger, États-Unis) puis l’outil, d’après la question anonymisée ; le modèle ne choisit '
            'pas l’outil. En mode local strict, seules les sources marquées « Sur ce serveur » sont proposées.</p>%s'
            '<table class="vf-table"><caption>Sources du registre</caption><thead><tr><th scope="col">Source</th><th scope="col">Famille</th>'
            '<th scope="col">Accès</th></tr></thead><tbody>%s</tbody></table></section>') % (form, lignes)


def message(code):
    from .erreurs5634 import explain
    return MESSAGES.get(code) or MOTIFS.get(code) or explain(code)


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ('administrateur', 'avocat', 'assistant'):
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action == 'catalogue'
    return method == 'POST' and action == 'reglages' and role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    """Routes ``/api440/m56119/selection/<action>`` : ``catalogue`` (GET, trois rôles : marquage et réglages) ; ``reglages`` (POST,
    administrateur, CSRF, version, clé d'idempotence)."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('catalogue', 'reglages'):
            raise Stop('introuvable')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            r = reglages(desk)
            return out({'sources': [{'id': k, 'nom': v['name'], 'acces': v['acces'], 'familles': v['familles'], 'pays': v['pays']} for k, v in catalogue_marque(droit_de(desk)).items()],
                        'groupes': r['groupes'], 'lecture_seule': r['lecture_seule'], 'version': r['version'], 'familles': FAMILLES})
        length = int(env.get('CONTENT_LENGTH') or 0) if str(env.get('CONTENT_LENGTH') or '0').isdigit() else 0
        if length > 4000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        r = enregistrer_reglages(desk, owner, role, check_post(env, auth))
        return out({'groupes': r['groupes'], 'lecture_seule': r['lecture_seule'], 'version': r['version'], 'message': MESSAGES['reglages_enregistres']})
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': message(code)}, {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
                                                               'version_perimee': '409 Conflict', 'introuvable': '404 Not Found'}.get(code, '422 Unprocessable Entity'))
