"""5.6.119 (lot C, C2) : un article de loi à deux dates, côte à côte.

Décision (cahier 5.6.119, § 4 C2, accord du 2026-12-06) : ``comparer(desk, reference, date_a, date_b)`` récupère les deux versions d'un
article par la MÊME voie que la vérification officielle, puis montre les différences mot par mot.

- **Droit français** : lecture de l'article à la date demandée par la source configurée qui déclare l'outil « lire un article à une date »
  (``controle5632.Checker``, capacité ``law`` : code, numéro, date), puis preuve sur l'hôte officiel : le lien rendu doit être sur un hôte
  officiel (``legal_research.OFFICIAL_HOSTS`` et hôtes ajoutés par le cabinet), la page officielle est relue (``legal_research._fetch_official``)
  et le début du texte doit y figurer. Sortie réseau : contrôle ``data_policy5689.exiger`` (même outil et même destination que la recherche
  juridique, donc même registre des prestataires et même journal des échanges) ; **en mode local strict, aucune tentative d'appel**.
- **Droits étrangers** : index local du fonds (``mcp_internationaux5697.citation`` à la date utile), sans aucun réseau ; « citable » seulement
  si la version en vigueur à la date est prouvée par l'index.
- Chaque version porte son identifiant officiel, sa période de vigueur (début, fin) et son lien ; une version non prouvée par l'hôte officiel
  (ou par l'index) est une « Piste à vérifier », avec sa raison en clair. Aucun texte n'est inventé : une version introuvable reste vide.
- Différences par mot (``difflib``, sans jonque automatique) : suppressions (colonne de la première date) et ajouts (colonne de la seconde).

Limites : la comparaison montre ce qui a changé dans la rédaction ; elle ne dit pas quelle version s'applique au dossier (droit transitoire,
date du fait générateur) : l'avocat en juge. Les sources qui ne publient pas de lecture à une date ne permettent pas la comparaison.
"""
import difflib
import json
from datetime import date
from pathlib import Path
import re
import unicodedata

from .common import Stop

PREFIXE = 'm56119/versions/'
ROLES = ('administrateur', 'avocat', 'assistant')
PROUVEE, PISTE = 'prouvee', 'piste_a_verifier'
STATUTS_LIBELLES = {PROUVEE: 'Version prouvée par l’hôte officiel', PISTE: 'Piste à vérifier'}
RAISONS = {
    'mode_local_strict': 'Mode local strict : aucune source externe n’a été interrogée.',
    'lecture_article_indisponible': 'Aucune source configurée ne publie la lecture d’un article à une date.',
    'version_introuvable': 'La source n’a rendu aucun texte pour cette date.',
    'periode_de_vigueur_incoherente': 'La période de vigueur rendue ne couvre pas la date demandée.',
    'lien_non_officiel': 'Le lien rendu n’est pas sur un hôte officiel.',
    'identifiant_officiel_absent': 'Aucun identifiant officiel n’accompagne cette version.',
    'texte_non_retrouve_sur_l_hote_officiel': 'Le texte rendu n’a pas été retrouvé sur la page officielle.',
    'introuvable_sur_l_hote_officiel': 'Introuvable sur la source officielle.',
    'source_indisponible': 'Non vérifié (source indisponible).',
    'version_prouvee': 'Version relue sur l’hôte officiel.',
    'version_prouvee_a_la_date_utile': 'Version en vigueur à cette date, prouvée par l’index officiel local.',
    # droits étrangers (raisons rendues par ``mcp_internationaux5697.citation``)
    'identifiant_officiel_invalide': 'Identifiant du texte étranger non reconnu.',
    'langue_non_officielle': 'Langue non officielle pour ce texte.',
    'index_absent': 'Index local absent : aucune donnée de ce pays sur ce serveur.',
    'reference_introuvable': 'Texte absent de l’index local.',
    'article_introuvable': 'Article absent de l’index local.',
    'version_anterieure_non_prouvee': 'Aucune version prouvée à cette date (antérieure à la première version de l’index).',
    'version_norme_non_verifiee': 'Aucune version en vigueur à cette date dans l’index.',
    'index_anterieur_a_la_date_utile': 'L’index local est plus ancien que cette date : il ne prouve rien après sa consolidation.',
    'traduction_non_officielle': 'Traduction non officielle.',
    'hors_perimetre_territorial': 'Disposition hors du territoire couvert.',
    'modifications_non_appliquees': 'Modifications connues non encore intégrées au texte.',
    'texte_non_relu_sur_hote_officiel': 'Texte importé à la main : il n’a pas été relu sur l’hôte officiel (synchronisez la source).',   # 5.6.119 (C7)
}
MESSAGES = {
    'reference_article_invalide': 'Indiquez l’article et le texte (code ou loi) auquel il appartient, par exemple « article 1240 du code civil ».',
    'date_comparaison_invalide': 'Choisissez deux dates valides (jour, mois, année).',
    'deux_dates_identiques': 'Choisissez deux dates différentes.',
    'fonds_inconnu': 'Source étrangère inconnue.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'introuvable': 'Action introuvable.',
    'requete_trop_longue': 'Demande trop volumineuse.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'introuvable': '404 Not Found', 'requete_trop_longue': '413 Payload Too Large'}
EXTRAIT_PREUVE = 160
TEXTE_MAX = 60_000


# ------------------------------------------------------------------------------------------------ référence et dates
def _date(valeur):
    v = str(valeur or '').strip()[:10]
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise Stop('date_comparaison_invalide') from None


def normaliser_reference(reference):
    """``{'nature': 'fr', 'code', 'article', 'libelle'}`` ou ``{'nature': 'etranger', 'fonds', 'identifiant', 'article', 'libelle'}``.

    Accepte un dictionnaire (``code`` + ``article``, ou ``fonds`` + ``identifiant`` + ``article``) ou un texte « article 1240 du code civil ».
    Un article sans texte nommé est refusé (aucun rattachement deviné)."""
    from .refs470 import canonical_code, extract_articles, normalize_number
    if isinstance(reference, dict) and reference.get('fonds'):
        from .mcp_internationaux5697 import FONDS
        pid = str(reference.get('fonds') or '').strip()
        if pid not in FONDS:
            raise Stop('fonds_inconnu')
        ident, art = str(reference.get('identifiant') or '').strip()[:80], str(reference.get('article') or '').strip()[:40]
        if not ident or not art:
            raise Stop('reference_article_invalide')
        return {'nature': 'etranger', 'fonds': pid, 'identifiant': ident, 'article': art, 'libelle': '%s, art. %s' % (ident, art)}
    if isinstance(reference, dict):
        code = canonical_code(str(reference.get('code') or ''))
        art = normalize_number(str(reference.get('article') or reference.get('numero') or '').strip()) if (reference.get('article') or reference.get('numero')) else ''
    else:
        refs = [r for r in extract_articles(str(reference or '')[:400]) if r.get('code')]
        code, art = (refs[0]['code'], refs[0]['number']) if refs else ('', '')
    if not code or not art or not re.fullmatch(r'[LRD]?\d{1,4}(?:-\d{1,4}){0,4}(?:-(?:bis|ter|quater|quinquies|sexies|septies))?', art):
        raise Stop('reference_article_invalide')
    return {'nature': 'fr', 'code': code, 'article': art, 'libelle': 'Article %s du %s' % (art, code[:1].lower() + code[1:])}


# ------------------------------------------------------------------------------------------------ versions
def _version_vide(d, raison, **extra):
    return {'date': d, 'texte': '', 'identifiant_officiel': '', 'debut': '', 'fin': '', 'lien': '', 'statut': PISTE, 'statut_libelle': STATUTS_LIBELLES[PISTE],
            'raison': raison, 'raison_libelle': RAISONS.get(raison, raison), 'source': extra.pop('source', ''), **extra}


def _plat(texte):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(texte or ''))).strip()


def _code_source(code):
    """Nom du code attendu par l'outil « law » des sources (forme de ``controle5632.CODES`` : minuscules, accents gardés)."""
    return str(code or '').lower().replace("'", '’')


def _dans_vigueur(d, debut, fin):
    debut, fin = str(debut or '')[:10], str(fin or '')[:10]
    if debut and d < debut:
        return False
    if fin and not fin.startswith('2999') and d >= fin:
        return False
    return True


def version_fr(desk, ref, d, checker=None, fetcher=None):
    """Version française de l'article à la date ``d`` (voir l'en-tête). ``checker`` (essais) : objet ``available(capacite)`` / ``run(capacite,
    arguments)`` ; ``fetcher`` (essais) : lecture de la page officielle, ``url -> octets``."""
    from .selection_sources5697 import motif_juridique
    if motif_juridique(desk):   # 5.6.123 : lecture d'un article de loi (référence seule) : admise en local strict si la politique admet les bases juridiques
        return _version_vide(d, 'mode_local_strict')
    if checker is None:
        from .controle5632 import Checker
        try:
            checker = Checker(desk)
        except Stop:
            return _version_vide(d, 'source_indisponible')
    if not getattr(checker, 'item', True) or not checker.available('law'):
        return _version_vide(d, 'lecture_article_indisponible')
    source = str(((getattr(checker, 'item', None) or {}).get('provider')) or '')
    try:
        got = checker.run('law', {'code': _code_source(ref['code']), 'num': ref['article'], 'date': d})
    except Stop:
        return _version_vide(d, 'source_indisponible', source=source)
    texte = _plat((got or {}).get('texte') or (got or {}).get('text'))[:TEXTE_MAX]
    if (got or {}).get('error') or not texte:
        return _version_vide(d, 'version_introuvable', source=source)
    out = {'date': d, 'texte': texte, 'identifiant_officiel': str(got.get('legiarti') or got.get('id') or '')[:80], 'debut': str(got.get('date_debut') or '')[:10],
           'fin': str(got.get('date_fin') or '')[:10], 'lien': str(got.get('source_url') or got.get('url') or '')[:500], 'etat_source': str(got.get('etat') or '')[:40],
           'source': source, 'statut': PISTE, 'statut_libelle': STATUTS_LIBELLES[PISTE]}

    def piste(raison):
        out.update(raison=raison, raison_libelle=RAISONS.get(raison, raison))
        return out
    if not _dans_vigueur(d, out['debut'], out['fin']):
        return piste('periode_de_vigueur_incoherente')
    if not out['identifiant_officiel']:
        return piste('identifiant_officiel_absent')
    from urllib.parse import urlsplit
    from .legal_research import _fetch_official, _host_allowed, _text
    configures = (desk.c.get('legal_research') or {}).get('official_hosts', [])
    u = urlsplit(out['lien'])
    if u.scheme != 'https' or not _host_allowed((u.hostname or '').lower(), configures):
        return piste('lien_non_officiel')
    from .data_policy5689 import exiger
    try:
        exiger(desk.c, 'recherche_web', 'sources_juridiques', finalite='recherche_juridique', requete=ref['libelle'])   # même contrôle que la recherche juridique
        raw = fetcher(out['lien']) if fetcher else _fetch_official(out['lien'], configures)
        officiel = _plat(_text(raw))
    except Stop as ex:
        from .qualite_sources56109 import etat_officiel
        e = etat_officiel({'legiarti': out['identifiant_officiel'], 'official_url': out['lien']}, ex)
        return piste('introuvable_sur_l_hote_officiel' if e['etat'] == 'introuvable' else 'source_indisponible')
    if _plat(texte)[:EXTRAIT_PREUVE] not in officiel:
        return piste('texte_non_retrouve_sur_l_hote_officiel')
    out.update(statut=PROUVEE, statut_libelle=STATUTS_LIBELLES[PROUVEE], raison='version_prouvee', raison_libelle=RAISONS['version_prouvee'])
    return out


def version_etrangere(desk, ref, d):
    """Version d'un article étranger à la date ``d`` lue dans l'index local du fonds (aucun réseau)."""
    from .mcp_internationaux5697 import RACINE, STATUT_CITABLE, citation
    c = citation(Path(desk.c['state_dir']) / RACINE, ref['fonds'], ref['identifiant'], ref['article'], date_utile=d)
    prouvee = c.get('statut') == STATUT_CITABLE
    raison = c.get('raison') or ''
    libelle = RAISONS.get(raison, raison)
    return {'date': d, 'texte': _plat(c.get('texte'))[:TEXTE_MAX], 'identifiant_officiel': c.get('identifiant_officiel') or '', 'debut': c.get('debut') or '',
            'fin': c.get('fin') or '', 'lien': c.get('lien') or '', 'source': ref['fonds'], 'langue': c.get('langue') or '', 'reference': c.get('reference') or '',
            'statut': PROUVEE if prouvee else PISTE, 'statut_libelle': ('Version prouvée par l’index officiel local' if prouvee else STATUTS_LIBELLES[PISTE]),
            'raison': raison, 'raison_libelle': libelle}


# ------------------------------------------------------------------------------------------------ différences
def _jetons(texte):
    """Mots (apostrophes et traits d'union compris) et signes de ponctuation, chacun avec ses blancs suivants : « condamné, » donne
    « condamné » et « , » (une virgule ajoutée ne fait pas paraître le mot entier comme modifié)."""
    return re.findall(r"\s+|[\w’'-]+\s*|[^\w\s]\s*", str(texte or ''))


def differences(texte_a, texte_b):
    """Différences mot par mot : ``{'a': [{type, texte}], 'b': [...], 'supprimes', 'ajoutes'}`` ; types ``egal``, ``supprime`` (colonne A),
    ``ajoute`` (colonne B). Les blancs ne comptent pas comme une différence."""
    ja, jb = _jetons(texte_a), _jetons(texte_b)
    sm = difflib.SequenceMatcher(None, [j.strip() for j in ja], [j.strip() for j in jb], autojunk=False)
    a, b, supprimes, ajoutes = [], [], 0, 0

    def pousser(col, typ, morceaux):
        t = ''.join(morceaux)
        if not t:
            return
        if col and col[-1]['type'] == typ:
            col[-1]['texte'] += t
        else:
            col.append({'type': typ, 'texte': t})
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal':
            pousser(a, 'egal', ja[i1:i2])
            pousser(b, 'egal', jb[j1:j2])
            continue
        if op in ('delete', 'replace'):
            pousser(a, 'supprime', ja[i1:i2])
            supprimes += i2 - i1
        if op in ('insert', 'replace'):
            pousser(b, 'ajoute', jb[j1:j2])
            ajoutes += j2 - j1
    return {'a': a, 'b': b, 'supprimes': supprimes, 'ajoutes': ajoutes}


def comparer(desk, reference, date_a, date_b, checker=None, fetcher=None):
    """Deux versions d'un article et leurs différences (voir l'en-tête). Rend ``{reference, versions: [A, B], differences, identiques,
    pistes, avertissement}`` ; chaque version : date, texte, identifiant officiel, début et fin de vigueur, lien, statut et raison."""
    ref = normaliser_reference(reference)
    da, db = _date(date_a), _date(date_b)
    if da == db:
        raise Stop('deux_dates_identiques')
    if ref['nature'] == 'fr':
        va, vb = version_fr(desk, ref, da, checker, fetcher), version_fr(desk, ref, db, checker, fetcher)
    else:
        va, vb = version_etrangere(desk, ref, da), version_etrangere(desk, ref, db)
    diff = differences(va['texte'], vb['texte']) if va['texte'] and vb['texte'] else {'a': [{'type': 'egal', 'texte': va['texte']}] if va['texte'] else [],
                                                                                     'b': [{'type': 'egal', 'texte': vb['texte']}] if vb['texte'] else [],
                                                                                     'supprimes': 0, 'ajoutes': 0}
    identiques = bool(va['texte'] and vb['texte']) and not diff['supprimes'] and not diff['ajoutes']
    meme_version = bool(va['identifiant_officiel']) and va['identifiant_officiel'] == vb['identifiant_officiel']
    try:
        desk.audit('versions_texte56119_comparaison', {'nature': ref['nature'], 'reference': ref['libelle'][:120], 'dates': [da, db],
                                                        'statuts': [va['statut'], vb['statut']]})
    except Exception:   # noqa: BLE001 — lecture seule : le journal indisponible ne bloque pas la comparaison
        pass
    return {'reference': ref, 'versions': [va, vb], 'differences': diff, 'identiques': identiques, 'meme_version': meme_version,
            'pistes': [v['date'] for v in (va, vb) if v['statut'] != PROUVEE],
            'avertissement': 'La comparaison montre les changements de rédaction ; elle ne dit pas quelle version s’applique au dossier.'}


# ------------------------------------------------------------------------------------------------ écran
def dates_proposees(desk, matter=''):
    """Choix offerts : date des faits du dossier (fiche de l'affaire, si renseignée), date du jour, date libre."""
    from .acces5683 import today_of
    out = {'jour': str(today_of(desk)[0])[:10], 'faits': ''}
    if matter:
        try:
            from .common import load_matters
            m = next((x for x in load_matters(desk.c) if x.get('id') == matter), None)
            for cle in ('date_faits', 'facts_date', 'date_des_faits', 'fait_generateur'):
                if m and m.get(cle):
                    out['faits'] = _date(m[cle])
                    break
        except Stop:
            out['faits'] = ''
    return out


def composant_html(reference, matter='', date_faits='', libelle='Comparer avec une autre date'):
    """Point d'ancrage du bouton « Comparer avec une autre date » (lecteur d'une citation d'article, recherche juridique) ; le script
    ``v56119-versions.js`` ajoute le choix des dates et l'affichage en deux colonnes. Aucun HTML venant d'une source n'y est injecté."""
    from html import escape as e
    ref = reference if isinstance(reference, dict) else {'texte': str(reference or '')}
    attrs = ' '.join('data-%s="%s"' % (k, e(str(v), quote=True)) for k, v in (('code', ref.get('code', '')), ('article', ref.get('article', '')),
                                                                              ('fonds', ref.get('fonds', '')), ('identifiant', ref.get('identifiant', '')),
                                                                              ('texte', ref.get('texte', '')), ('dossier', matter), ('date-faits', date_faits)) if v)
    return '<div class="v119v" data-v56119-versions %s data-libelle="%s"></div>' % (attrs, e(libelle, quote=True))


def section_html(desk, matter=''):
    """Bloc de la recherche juridique : saisie d'un article (texte nommé) et comparaison à deux dates."""
    d = dates_proposees(desk, matter)
    return ('<section class="ax-card v119v-section" id="versions56119"><h2>Un article à deux dates</h2>'
            '<p class="ax-muted">Comparez la rédaction d’un article à deux dates (date des faits du dossier, date du jour ou date libre). '
            'Chaque version vient de la source officielle ; une version non prouvée est signalée « Piste à vérifier ».</p>%s</section>') % (
        composant_html({}, matter, d['faits'], 'Comparer un article à deux dates'))


def message(code):
    from .erreurs5634 import explain
    return MESSAGES.get(code) or explain(code)


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    return (method in ('GET', 'HEAD') and action == 'dates') or (method == 'POST' and action == 'comparer')


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    """Routes ``/api440/m56119/versions/<action>`` : ``dates`` (GET : dates proposées pour un dossier) et ``comparer`` (POST, CSRF : la
    comparaison peut interroger la source officielle, donc jamais en GET). Trois rôles ; aucune écriture hors du journal d'audit."""
    from .web567 import actor
    _owner, role = actor(env)
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('dates', 'comparer'):
            raise Stop('introuvable')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            matter = str((args or {}).get('dossier') or '')[:80]
            if matter:
                from .recherche5695 import dossiers_masques
                if matter in dossiers_masques(desk, _owner, role):
                    matter = ''
            return _json(dates_proposees(desk, matter))
        length = int(env.get('CONTENT_LENGTH') or 0) if str(env.get('CONTENT_LENGTH') or '0').isdigit() else 0
        if length > 4000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        ref = {k: data.get(k) for k in ('code', 'article', 'fonds', 'identifiant') if data.get(k)} or str(data.get('texte') or '')
        return _json(comparer(desk, ref, data.get('date_a'), data.get('date_b')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))
