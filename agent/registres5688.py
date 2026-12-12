"""5.6.88 : accès aux registres publics français (BODACC, Recherche d'entreprises), sans clé, sans modèle, sans veille ni interface.

Seul endroit où ces deux sources sont appelées : un SIREN ou un nom n'y part que vers ``HOSTS``, jamais vers le journal ni vers un modèle.
- ``entreprise(desk, siren)`` : fiche normalisée, ou ``None`` si la source répond qu'elle ne connaît pas ce SIREN ;
- ``chercher(desk, texte)`` : entreprises d'après un nom ou un SIREN ;
- ``annonces(desk, siren, familles=None, limit=100)`` : annonces normalisées, les plus récentes d'abord (une page) ;
- ``annonces_completes(desk, siren, …)`` (5.6.117, lot A) : toute la période, page après page, ou « lecture partielle » avec son motif.

Une panne n'est jamais un résultat vide : ``SourceIndisponible`` est levée quand la source ne répond pas, répond une erreur ou un contenu
illisible. Une réponse vide et bien formée signifie « rien à signaler ». Les pannes ne sont pas mises en cache. Le cache (24 h par adresse)
contient des données publiques ; ses lignes sont retirées après 7 jours.
"""
from datetime import datetime, timezone
import hashlib
import json
import re
import time
from urllib.parse import urlencode, urlsplit

from .common import HTTP, Stop

BODACC = 'https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/annonces-commerciales/records'
ENTREPRISES = 'https://recherche-entreprises.api.gouv.fr/search'
HOSTS = frozenset({urlsplit(BODACC).netloc, urlsplit(ENTREPRISES).netloc})
SOURCES = {'bodacc': 'BODACC (bodacc-datadila.opendatasoft.com)', 'entreprises': 'API Recherche d’entreprises (recherche-entreprises.api.gouv.fr)'}
# Valeurs relevées sur la source le 2026-11-01 (regroupement par familleavis) ; « divers » et « inconnue » existent mais ne sont pas filtrables ici.
FAMILLES = frozenset({'collective', 'conciliation', 'retablissement_professionnel', 'radiation', 'modification', 'vente', 'creation', 'immatriculation',
                      'dpc', 'divers'})
TIMEOUT = 15
CACHE_TTL = 86400
CACHE_KEEP = 7 * 86400
MAX_BODY = 4_000_000
MAX_LIMIT = 100
ANNONCE_URL = 'https://www.bodacc.fr/pages/annonces-commerciales-detail/?q.id=id:'
ANNUAIRE_URL = 'https://annuaire-entreprises.data.gouv.fr/entreprise/'     # pages lues par une personne, jamais appelées par le logiciel
INFOGREFFE_URL = 'https://www.infogreffe.fr/entreprise/'                   # simple lien : aucun appel, aucun achat depuis AxiorHub
HTTP_FACTORY = None      # tests : fabrique de faux clients ; jamais de réseau réel dans les tests


class SourceIndisponible(Stop):
    """La source n'a pas répondu de façon exploitable : à ne jamais lire comme « rien à signaler »."""

    def __init__(self, source, hors_ligne=False):
        super().__init__('source_registre_indisponible')
        self.source = source
        self.hors_ligne = bool(hors_ligne)    # 5.6.120 (PV1) : aucune connexion possible (nom introuvable, réseau coupé) : dit comme tel à l'écran


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def norm_siren(value):
    """Neuf chiffres (un SIRET donne son SIREN). 000000000 est refusé : le BODACC l'emploie pour des commerçants sans numéro, sans lien entre eux."""
    digits = re.sub(r'[\s.\-\xa0]', '', str(value or ''))
    if not re.fullmatch(r'\d{9}(\d{5})?', digits) or digits[:9] == '000000000':
        raise Stop('siren_invalide')
    return digits[:9]


def _schema(desk):
    desk.db.execute('CREATE TABLE IF NOT EXISTS registres_cache5688(cle TEXT PRIMARY KEY, source TEXT NOT NULL, lu REAL NOT NULL, corps TEXT NOT NULL)')


def _client(origin):
    return (HTTP_FACTORY or (lambda base: HTTP(base, timeout=TIMEOUT)))(origin)


def _lire(desk, source, url, valide, ttl=CACHE_TTL, force=False):
    """(données, lue en cache ?) ; ``valide`` contrôle la forme de la réponse : hors de cette forme, la source est réputée indisponible."""
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc not in HOSTS:
        raise Stop('origine_http_refusee')
    from .data_policy5689 import exiger
    exiger(desk.c, 'recherche_web', 'registres_publics', finalite='registres', requete=url[:400])   # 5.6.89 : avant la lecture du cache et le transfert
    _schema(desk)
    key = hashlib.sha256(url.encode('utf-8')).hexdigest()
    now = time.time()
    if not force:
        row = desk.db.execute('SELECT lu,corps FROM registres_cache5688 WHERE cle=?', (key,)).fetchone()
        if row and now - float(row[0]) < ttl:
            return json.loads(row[1]), True
    try:
        raw = _client('https://' + parts.netloc).request('GET', url, None, {'Accept': 'application/json'}, MAX_BODY)
        data = json.loads(raw)
        if not valide(data):
            raise ValueError('forme')
    except Exception as ex:   # noqa: BLE001 — quelle que soit la cause (délai, 429, 500, JSON), la réponse n'est pas exploitable
        raise SourceIndisponible(source, hors_ligne=isinstance(ex, Stop) and str(ex) == 'connexion_http_indisponible') from ex
    desk.db.execute('INSERT OR REPLACE INTO registres_cache5688 VALUES(?,?,?,?)', (key, source, now, json.dumps(data, ensure_ascii=False)))
    desk.db.execute('DELETE FROM registres_cache5688 WHERE lu<?', (now - CACHE_KEEP,))
    desk.db.commit()
    return data, False


def decode(value):
    """Champs BODACC livrés en JSON dans une chaîne : dict ou liste si possible, sinon le texte brut sous ``texte``, jamais d'exception."""
    if isinstance(value, (dict, list)):
        return value
    if value in (None, ''):
        return {}
    try:
        out = json.loads(str(value))
    except (ValueError, TypeError):
        return {'texte': str(value)}
    return out if isinstance(out, (dict, list)) else {'texte': str(out)}


def _personnes(raw):
    """Liste de personnes d'un champ ``listepersonnes`` : un objet seul, une liste, ou absent."""
    data = decode(raw)
    data = data.get('personne', data) if isinstance(data, dict) else data
    return [p for p in (data if isinstance(data, list) else [data]) if isinstance(p, dict) and p]


def _sirens(raw):
    values = raw if isinstance(raw, list) else [raw]
    out = []
    for v in values:
        digits = re.sub(r'\D', '', str(v or ''))
        if len(digits) == 9 and digits not in out:
            out.append(digits)
    return out


def _url(rec, ident):
    """Lien officiel : seule l'adresse du BODACC est reprise ; toute autre valeur est reconstruite depuis l'identifiant."""
    url = str(rec.get('url_complete') or '')
    return url if url.startswith('https://www.bodacc.fr/') else (ANNONCE_URL + ident if re.fullmatch(r'[A-Za-z0-9]+', ident) else '')


def _precedent(rec):
    """5.6.117 (lot A) : identifiant de l'avis corrigé par un avis rectificatif ou d'annulation. Relevé sur la source le 2026-12-04 :
    l'identifiant d'une annonce est la lettre de la publication, le numéro de parution et le numéro d'annonce (« A » + « 20260224 » + « 2889 ») ;
    ``parutionavisprecedent`` donne ces trois éléments pour l'avis corrigé. Forme inattendue : vide (l'avis reste une annonce à part)."""
    p = decode(rec.get('parutionavisprecedent'))
    if not isinstance(p, dict):
        return ''
    lettre = str(p.get('nomPublication') or '').strip()[-1:].upper()
    num, ann = str(p.get('numeroParution') or '').strip(), str(p.get('numeroAnnonce') or '').strip()
    if lettre not in ('A', 'B', 'C') or not re.fullmatch(r'\d{8}', num) or not re.fullmatch(r'\d{1,6}', ann):
        return ''
    return lettre + num + ann


def empreinte(a):
    """5.6.117 (lot A) : empreinte du contenu publié d'une annonce normalisée (le lien et l'ordre des clés n'y entrent pas) : une annonce
    corrigée par le BODACC sous le même identifiant change d'empreinte."""
    champs = {k: a.get(k) for k in ('date', 'famille', 'type', 'commercant', 'ville', 'tribunal', 'sirens', 'jugement', 'depot', 'radiation',
                                    'personnes', 'modifications', 'acte', 'precedents_proprietaires', 'precedents_exploitants', 'precedent')}
    return hashlib.sha256(json.dumps(champs, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:32]


def annonce(rec):
    """Annonce normalisée (``None`` sans identifiant). Les champs JSON sont décodés ; aucun classement ici : il revient à l'appelant."""
    ident = str(rec.get('id') or '').strip()
    if not ident:
        return None
    return {'id': ident, 'precedent': _precedent(rec), 'date': str(rec.get('dateparution') or '')[:10], 'famille': str(rec.get('familleavis') or ''), 'famille_libelle': str(rec.get('familleavis_lib') or ''),
            'type': str(rec.get('typeavis') or ''), 'type_libelle': str(rec.get('typeavis_lib') or ''), 'commercant': str(rec.get('commercant') or ''),
            'ville': str(rec.get('ville') or ''), 'tribunal': str(rec.get('tribunal') or ''), 'sirens': _sirens(rec.get('registre')), 'url': _url(rec, ident),
            'jugement': decode(rec.get('jugement')), 'depot': decode(rec.get('depot')), 'radiation': decode(rec.get('radiationaurcs')),
            'personnes': _personnes(rec.get('listepersonnes')), 'modifications': decode(rec.get('modificationsgenerales')), 'acte': decode(rec.get('acte')),
            'precedents_proprietaires': _personnes(rec.get('listeprecedentproprietaire')), 'precedents_exploitants': _personnes(rec.get('listeprecedentexploitant'))}


def _bodacc_ok(data):
    if not isinstance(data, dict) or not isinstance(data.get('results'), list):
        return False
    return bool(data['results']) or not data.get('total_count')     # un total positif sans ligne n'est pas « rien à signaler »


def annonces(desk, siren, familles=None, limit=100, depuis='', force=False):
    """{'annonces', 'total', 'partiel', 'source', 'date_lecture', 'cache'} ; ``familles`` : valeurs officielles de ``familleavis`` ; ``depuis`` : AAAA-MM-JJ.
    Le filtre ``like`` de la source étant approché, seule une annonce portant ce SIREN exact est gardée. Panne : ``SourceIndisponible``."""
    siren = norm_siren(siren)
    where = ['registre like "%s"' % siren]
    if familles:
        chosen = sorted({str(f) for f in familles})
        if not set(chosen) <= FAMILLES:
            raise Stop('famille_bodacc_invalide')
        where.append('familleavis in (%s)' % ','.join('"%s"' % f for f in chosen))
    if depuis:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(depuis)):
            raise Stop('date_invalide')
        where.append("dateparution>=date'%s'" % depuis)
    limit = max(1, min(int(limit), MAX_LIMIT))
    url = BODACC + '?' + urlencode({'where': ' and '.join(where), 'order_by': 'dateparution desc', 'limit': limit})
    data, cached = _lire(desk, 'bodacc', url, _bodacc_ok, force=force)
    rows = [a for a in (annonce(r) for r in data['results'] if isinstance(r, dict)) if a and siren in a['sirens']]
    total = int(data.get('total_count') or 0)
    return {'annonces': rows, 'total': total, 'partiel': total > limit, 'source': SOURCES['bodacc'], 'date_lecture': _now(), 'cache': cached}


# ------------------------------------------------------------------------------------------------ 5.6.117 (lot A) : lecture complète
PAGE = 100                  # annonces par page (plafond de la source)
OFFSET_MAX = 10000          # Explore v2.1 : position + taille de page bornées à 10 000 ; au-delà, la période est découpée
MAX_PAGES = 60              # pages lues au plus pour une société et un passage (6 000 annonces) : au-delà, lecture partielle
MAX_DECOUPES = 8            # profondeur de découpage de la période
DEBUT_BODACC = '2008-01-01'  # première parution des données ouvertes : borne d'une période découpée sans date de départ
MOTIFS_PARTIELS = {'page_repetee': 'la source a rendu deux fois la même page', 'total_change': 'le nombre d’annonces a changé pendant la lecture',
                   'plafond': 'trop d’annonces pour une seule lecture', 'pause': 'lecture interrompue (pause)'}


class LecturePartielle(Exception):
    def __init__(self, motif):
        super().__init__(motif)
        self.motif = motif


def _page(desk, siren, familles, depuis, jusqua, offset, force):
    where = ['registre like "%s"' % siren]
    if familles:
        where.append('familleavis in (%s)' % ','.join('"%s"' % f for f in familles))
    if depuis:
        where.append("dateparution>=date'%s'" % depuis)
    if jusqua:
        where.append("dateparution<=date'%s'" % jusqua)
    url = BODACC + '?' + urlencode({'where': ' and '.join(where), 'order_by': 'dateparution desc,id desc', 'limit': PAGE, 'offset': offset})
    data, _ = _lire(desk, 'bodacc', url, _bodacc_ok, force=force)
    return data


def _periode(desk, siren, familles, depuis, jusqua, force, controle, etat, profondeur):
    """Lit [depuis, jusqua] entièrement (tri stable : date puis identifiant) ou lève ``LecturePartielle``. Panne : ``SourceIndisponible``."""
    from datetime import date as _date, timedelta as _td
    if controle:
        try:
            controle()
        except Stop:
            raise LecturePartielle('pause') from None
    premiere = _page(desk, siren, familles, depuis, jusqua, 0, force)
    etat['pages'] += 1
    total = int(premiere.get('total_count') or 0)
    if total > OFFSET_MAX:                        # au-delà de ce que la pagination atteint : la période est coupée en deux
        debut = _date.fromisoformat(depuis or DEBUT_BODACC)
        fin = _date.fromisoformat(jusqua) if jusqua else datetime.now(timezone.utc).date()
        if profondeur >= MAX_DECOUPES or fin <= debut:
            raise LecturePartielle('plafond')
        milieu = debut + (fin - debut) // 2
        _periode(desk, siren, familles, debut.isoformat(), milieu.isoformat(), force, controle, etat, profondeur + 1)
        _periode(desk, siren, familles, (milieu + _td(days=1)).isoformat(), fin.isoformat(), force, controle, etat, profondeur + 1)
        return
    vus = set()
    page, offset = premiere, 0
    while True:
        ids = [str(r.get('id') or '') for r in page['results'] if isinstance(r, dict)]
        if offset and ids and all(i in vus for i in ids):
            raise LecturePartielle('page_repetee')
        if int(page.get('total_count') or 0) != total:
            raise LecturePartielle('total_change')
        for r in page['results']:
            if isinstance(r, dict) and str(r.get('id') or '') not in vus:
                vus.add(str(r.get('id') or ''))
                etat['brutes'].append(r)
        offset += PAGE
        if offset >= total or not page['results']:
            break
        if etat['pages'] >= MAX_PAGES:
            raise LecturePartielle('plafond')
        if controle:
            try:
                controle()
            except Stop:
                raise LecturePartielle('pause') from None
        page = _page(desk, siren, familles, depuis, jusqua, offset, force)
        etat['pages'] += 1
    if len(vus) != total:                         # lignes manquantes ou en double : la période n'est pas lue entièrement
        raise LecturePartielle('total_change')


def annonces_completes(desk, siren, familles=None, depuis='', jusqua='', force=False, controle=None):
    """5.6.117 (lot A, A1) : toutes les annonces de la période, page après page (tri stable par date puis identifiant), période découpée
    au-delà de ce que la pagination atteint. ``{'annonces', 'total', 'complet', 'motif', 'motif_libelle', 'pages', 'source', 'date_lecture'}``.

    ``complet`` n'est vrai que si chaque annonce annoncée par la source a été lue une fois : page répétée, total qui change, plafond de
    pages atteint ou pause (``controle`` lève ``Stop``) donnent ``complet`` faux avec le motif, et les annonces déjà lues (à ne jamais
    prendre pour la liste entière). Une panne reste ``SourceIndisponible``. Un total qui change est relu une fois sans le cache."""
    siren = norm_siren(siren)
    chosen = sorted({str(f) for f in familles}) if familles else []
    if not set(chosen) <= FAMILLES:
        raise Stop('famille_bodacc_invalide')
    for d in (depuis, jusqua):
        if d and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(d)):
            raise Stop('date_invalide')
    for essai in (0, 1):
        etat = {'pages': 0, 'brutes': []}
        try:
            _periode(desk, siren, chosen, depuis, jusqua, force or bool(essai), controle, etat, 0)
            motif = ''
        except LecturePartielle as ex:
            motif = ex.motif
        if motif != 'total_change' or force or essai:
            break
    rows, vus = [], set()
    for r in etat['brutes']:
        a = annonce(r)
        if a and siren in a['sirens'] and a['id'] not in vus:
            vus.add(a['id'])
            rows.append(a)
    return {'annonces': rows, 'total': len(etat['brutes']), 'complet': not motif, 'motif': motif, 'motif_libelle': MOTIFS_PARTIELS.get(motif, ''),
            'pages': etat['pages'], 'source': SOURCES['bodacc'], 'date_lecture': _now()}


def _texte(*values):
    return ' '.join(str(v).strip() for v in values if v not in (None, '') and str(v).strip())


def _dirigeant(d):
    if d.get('denomination'):
        return {'nom': str(d['denomination']), 'prenoms': '', 'qualite': str(d.get('qualite') or ''), 'type': 'personne morale', 'siren': str(d.get('siren') or '')}
    return {'nom': str(d.get('nom') or ''), 'prenoms': str(d.get('prenoms') or ''), 'qualite': str(d.get('qualite') or ''), 'type': 'personne physique', 'siren': ''}


def _entreprise(r):
    siege = r.get('siege') if isinstance(r.get('siege'), dict) else {}
    voie = _texte(*(siege.get(k) for k in ('numero_voie', 'indice_repetition', 'type_voie', 'libelle_voie')))
    return {'siren': str(r.get('siren') or ''), 'nom': str(r.get('nom_raison_sociale') or r.get('nom_complet') or ''), 'nom_complet': str(r.get('nom_complet') or ''),
            'sigle': str(r.get('sigle') or ''), 'nature_juridique': str(r.get('nature_juridique') or ''), 'etat': str(r.get('etat_administratif') or ''),
            'date_creation': str(r.get('date_creation') or ''), 'date_fermeture': str(r.get('date_fermeture') or ''), 'activite': str(r.get('activite_principale') or ''),
            'siret_siege': str(siege.get('siret') or ''), 'adresse': str(siege.get('adresse') or ''), 'adresse_ligne1': voie, 'code_postal': str(siege.get('code_postal') or ''),
            'ville': str(siege.get('libelle_commune') or ''),
            'dirigeants': [_dirigeant(d) for d in (r.get('dirigeants') or []) if isinstance(d, dict)][:20]}


def _entreprises_ok(data):
    return isinstance(data, dict) and isinstance(data.get('results'), list)


def chercher(desk, texte, limit=5, force=False):
    """{'resultats', 'source', 'date_lecture', 'cache'} d'après un nom ou un SIREN. Un nom part vers cette source publique : à n'appeler que sur demande d'une personne."""
    texte = re.sub(r'\s+', ' ', str(texte or '')).strip()[:120]
    if len(texte) < 3:
        raise Stop('recherche_trop_courte')
    limit = max(1, min(int(limit), 10))
    url = ENTREPRISES + '?' + urlencode({'q': texte, 'page': 1, 'per_page': limit})
    data, cached = _lire(desk, 'entreprises', url, _entreprises_ok, force=force)
    return {'resultats': [_entreprise(r) for r in data['results'] if isinstance(r, dict) and r.get('siren')],
            'source': SOURCES['entreprises'], 'date_lecture': _now(), 'cache': cached}


def _complements(rows, siren):
    """Capital et RCS : la personne désignée par CE SIREN dans l'annonce la plus récente qui les donne (une vente cite aussi l'autre partie)."""
    out = {'capital': None, 'rcs': '', 'forme_juridique': '', 'annonce_id': '', 'annonce_date': ''}
    for a in rows:
        for p in a['personnes']:
            imm = p.get('numeroImmatriculation') if isinstance(p.get('numeroImmatriculation'), dict) else {}
            if re.sub(r'\D', '', str(imm.get('numeroIdentification') or '')) != siren:
                continue
            found = False
            cap = p.get('capital') if isinstance(p.get('capital'), dict) else {}
            amount = cap.get('montantCapital') or cap.get('montant')
            if amount and out['capital'] is None:
                out['capital'] = {'montant': str(amount), 'devise': str(cap.get('devise') or 'EUR')}
                found = True
            if imm.get('nomGreffeImmat') and not out['rcs']:
                out['rcs'] = '%s %s %s %s' % (str(imm.get('codeRCS') or 'RCS'), imm['nomGreffeImmat'], siren[:3] + ' ' + siren[3:6], siren[6:])
                found = True
            if p.get('formeJuridique') and not out['forme_juridique']:
                out['forme_juridique'] = str(p['formeJuridique'])
                found = True
            if found and not out['annonce_id']:
                out['annonce_id'], out['annonce_date'] = a['id'], a['date']
        if out['capital'] is not None and out['rcs'] and out['forme_juridique']:
            break
    return out


def entreprise(desk, siren, force=False):
    """Fiche normalisée ; ``None`` si l'annuaire répond sans ce SIREN ; ``SourceIndisponible`` si l'annuaire ne répond pas.
    Capital, RCS et forme juridique viennent du BODACC quand il les donne ; une panne de ce seul complément laisse la fiche utilisable et
    se signale par ``complements_indisponibles`` : True (capital et RCS restent alors inconnus, pas absents)."""
    siren = norm_siren(siren)
    url = ENTREPRISES + '?' + urlencode({'q': siren, 'page': 1, 'per_page': 5})
    data, cached = _lire(desk, 'entreprises', url, _entreprises_ok, force=force)
    match = next((r for r in data['results'] if isinstance(r, dict) and str(r.get('siren')) == siren), None)
    if match is None:
        return None
    out = _entreprise(match)
    out.update({'source': SOURCES['entreprises'], 'date_lecture': _now(), 'cache': cached, 'complements_indisponibles': False,
                'capital': None, 'rcs': '', 'forme_juridique': '', 'annonce_id': '', 'annonce_date': '', 'source_complements': ''})
    try:
        rows = annonces(desk, siren, familles=('immatriculation', 'modification', 'creation', 'vente'), limit=30, force=force)['annonces']
        out.update(_complements(rows, siren))
        out['source_complements'] = SOURCES['bodacc'] if out['annonce_id'] else ''
    except SourceIndisponible:
        out['complements_indisponibles'] = True
    return out


# ================================================================================================ 5.6.119 (lot C, C7) : registres étrangers
# Registre norvégien des entités (Brønnøysundregistrene, Enhetsregisteret, API ouverte ; licence NLOD 2.0, relue le 2026-12-07) et registre
# tchèque ARES (ministère des Finances ; services ouverts à tous dans le respect des conditions de fonctionnement — limites de requêtes —,
# informations sans valeur de preuve devant un tribunal ; relu le 2026-12-07). Désactivés par défaut : un administrateur les active un par un.
# Jamais en mode local strict (relu avant toute lecture, cache compris). Politique des données (``data_policy5689.exiger``) au plus près de
# l'appel ; chaque registre est une fiche du registre des prestataires ; un appel pendant une mission est inscrit au journal des échanges
# par le transport HTTP commun. Une réponse « inconnu » de la source (404, ou 410 « retiré pour raisons juridiques ») rend ``None`` ; une
# panne lève ``SourceIndisponible`` (jamais un faux « inconnu »).
BRREG = 'https://data.brreg.no/enhetsregisteret/api/enheter'
ARES = 'https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty'
ETRANGERS = {
    'NO': {'source': 'no_brreg', 'pays': 'Norvège', 'libelle': 'Registre norvégien des entités (Brønnøysundregistrene)', 'hote': 'data.brreg.no',
           'numero': r'\d{9}', 'format': '9 chiffres (organisasjonsnummer)', 'licence': 'NLOD 2.0',
           'mention': 'Contient des données sous licence NLOD mises à disposition par Brønnøysundregistrene.',
           'conditions': 'https://data.brreg.no/enhetsregisteret/api/dokumentasjon/no/index.html'},
    'CZ': {'source': 'cz_ares', 'pays': 'Tchéquie', 'libelle': 'Registre tchèque ARES (ministère des Finances)', 'hote': 'ares.gov.cz',
           'numero': r'\d{8}', 'format': '8 chiffres (IČO)', 'licence': 'Conditions de fonctionnement d’ARES',
           'mention': 'Source : ARES, ministère des Finances de la République tchèque ; information sans valeur de preuve devant un tribunal.',
           'conditions': 'https://mf.gov.cz/cs/ministerstvo/informacni-systemy/ares'},
}
SOURCES.update({v['source']: '%s (%s)' % (v['libelle'], v['hote']) for v in ETRANGERS.values()})
HOSTS_ETRANGERS = frozenset(v['hote'] for v in ETRANGERS.values())
REGLAGE_ETRANGERS = 'registres_etrangers56119'
MESSAGES = {
    'pays_registre_inconnu': 'Pays sans registre étranger pris en charge (Norvège, Tchéquie).',
    'numero_etranger_invalide': 'Numéro d’entreprise invalide pour ce registre.',
    'registre_etranger_desactive': 'Ce registre étranger est désactivé (il l’est par défaut) : un administrateur l’active dans Paramètres › Sources.',
    'mode_local_strict': 'Mode local strict : aucun registre étranger n’est interrogé.',
    'source_registre_indisponible': 'Le registre ne répond pas : réessayez plus tard (ce n’est pas une absence d’inscription).',
    'source_registre_hors_ligne': 'Recherche dans les registres indisponible : ce poste n’a pas accès à Internet. Le reste du logiciel fonctionne ; '
                                  'réessayez une fois la connexion rétablie (ce n’est pas une absence d’inscription).',
    'recherche_trop_courte': 'Indiquez au moins trois caractères.',
    'role_insuffisant': 'Réservé à un administrateur.',
}


def _pays(pays):
    pays = str(pays or '').strip().upper()
    if pays not in ETRANGERS:
        raise Stop('pays_registre_inconnu')
    return pays


def numero_etranger(pays, numero):
    """Numéro contrôlé : 9 chiffres pour la Norvège (espaces tolérés), 8 chiffres pour l'IČO tchèque (zéros de tête compris)."""
    info = ETRANGERS[_pays(pays)]
    n = re.sub(r'[\s.\-\xa0]', '', str(numero or ''))
    if not re.fullmatch(info['numero'], n) or set(n) == {'0'}:
        raise Stop('numero_etranger_invalide')
    return n


def reglages_etrangers(desk):
    r = desk.settings(REGLAGE_ETRANGERS, {}) or {}
    return {p: dict(r.get(p) or {}) for p in ETRANGERS}


def etranger_actif(desk, pays):
    return bool(reglages_etrangers(desk)[_pays(pays)].get('actif'))


def _local_strict(desk):
    from .selection_sources5697 import local_strict
    return local_strict(desk)


def inscrire_prestataires_etrangers(desk, acteur):
    """Fiches des deux registres au registre des prestataires (publiques, non admises d'office : le cabinet décide)."""
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connus = {r['id'] for r in db.execute('SELECT id FROM prestataires5689').fetchall()}
        finally:
            db.close()
        for info in ETRANGERS.values():
            if info['source'] not in connus:
                enregistrer_prestataire(desk, {'id': info['source'], 'nom': info['libelle'], 'hote': info['hote'], 'nature': 'registre_public',
                                               'public': True, 'admis': False, 'finalites': ['registres_etrangers'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — registre indisponible : la politique de sortie décide seule
        pass


def activer_etranger(desk, acteur, role, pays, on):
    """Activation par un administrateur (désactivé par défaut) ; refusée en mode local strict ; la désactivation est toujours possible."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    pays = _pays(pays)
    on = bool(on)
    if on and _local_strict(desk):
        raise Stop('mode_local_strict')
    if on:
        inscrire_prestataires_etrangers(desk, acteur)
    r = desk.settings(REGLAGE_ETRANGERS, {}) or {}
    r[pays] = {'actif': on, 'par': str(acteur)[:120], 'le': _now()}
    desk.setting(REGLAGE_ETRANGERS, r)
    desk.audit('registres_etrangers56119_' + ('active' if on else 'desactive'), {'pays': pays, 'par': acteur})
    return reglages_etrangers(desk)


def _lire_etranger(desk, pays, url, valide, methode='GET', corps=None, force=False):
    """(données ou ``None`` si la source répond « inconnu », lue en cache ?) ; mêmes cache et bornes que ``_lire``."""
    info = ETRANGERS[pays]
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc != info['hote']:
        raise Stop('origine_http_refusee')
    if _local_strict(desk):
        raise Stop('mode_local_strict')
    if not etranger_actif(desk, pays):
        raise Stop('registre_etranger_desactive')
    from .data_policy5689 import exiger
    exiger(desk.c, 'recherche_web', info['source'], finalite='registres_etrangers', requete=(url + ' ' + (corps or ''))[:400])
    _schema(desk)
    key = hashlib.sha256((methode + ' ' + url + ' ' + (corps or '')).encode('utf-8')).hexdigest()
    now = time.time()
    if not force:
        row = desk.db.execute('SELECT lu,corps FROM registres_cache5688 WHERE cle=?', (key,)).fetchone()
        if row and now - float(row[0]) < CACHE_TTL:
            return json.loads(row[1]), True
    try:
        raw = _client('https://' + parts.netloc).request(methode, url, corps.encode('utf-8') if corps is not None else None,
                                                         {'Accept': 'application/json', **({'Content-Type': 'application/json'} if corps is not None else {})}, MAX_BODY)
        data = json.loads(raw)
        if not valide(data):
            raise ValueError('forme')
    except Stop as ex:
        if str(ex).split(':')[0] in ('http_404', 'http_410'):
            return None, False                    # la source répond explicitement qu'elle ne connaît pas ce numéro
        raise SourceIndisponible(info['source']) from ex
    except Exception as ex:   # noqa: BLE001 — délai, 5xx, JSON illisible : la réponse n'est pas exploitable
        raise SourceIndisponible(info['source']) from ex
    desk.db.execute('INSERT OR REPLACE INTO registres_cache5688 VALUES(?,?,?,?)', (key, info['source'], now, json.dumps(data, ensure_ascii=False)))
    desk.db.execute('DELETE FROM registres_cache5688 WHERE lu<?', (now - CACHE_KEEP,))
    desk.db.commit()
    return data, False


def _fiche_etrangere(pays, numero, denomination, forme, adresse, etat, immatriculation, dirigeants=(), cache=False):
    info = ETRANGERS[pays]
    return {'pays': pays, 'pays_libelle': info['pays'], 'numero': numero, 'denomination': denomination, 'forme': forme, 'adresse': adresse,
            'etat': etat, 'date_immatriculation': immatriculation, 'dirigeants': list(dirigeants)[:20], 'source': SOURCES[info['source']],
            'mention': info['mention'], 'date_lecture': _now(), 'cache': cache}


def _brreg(e, roles=None, cache=False):
    adr = e.get('forretningsadresse') if isinstance(e.get('forretningsadresse'), dict) else (e.get('postadresse') if isinstance(e.get('postadresse'), dict) else {})
    lignes = [str(x) for x in (adr.get('adresse') or []) if x] if isinstance(adr.get('adresse'), list) else []
    adresse = ', '.join(lignes + [_texte(adr.get('postnummer'), adr.get('poststed')), str(adr.get('land') or '')]).strip(', ')
    forme = e.get('organisasjonsform') if isinstance(e.get('organisasjonsform'), dict) else {}
    if e.get('slettedato'):
        etat = 'Radiée le %s' % str(e['slettedato'])[:10]
    elif e.get('konkurs'):
        etat = 'En faillite (konkurs)'
    elif e.get('underTvangsavviklingEllerTvangsopplosning'):
        etat = 'En liquidation forcée'
    elif e.get('underAvvikling'):
        etat = 'En liquidation'
    else:
        etat = 'Active'
    dirigeants = []
    for groupe in (roles or {}).get('rollegrupper') or []:
        for r in (groupe.get('roller') or []) if isinstance(groupe, dict) else []:
            if not isinstance(r, dict) or r.get('fratraadt') or r.get('avregistrert'):
                continue
            qualite = str(((r.get('type') or {}).get('beskrivelse')) or '')
            personne = r.get('person') if isinstance(r.get('person'), dict) else None
            enhet = r.get('enhet') if isinstance(r.get('enhet'), dict) else None
            if personne:
                navn = personne.get('navn') if isinstance(personne.get('navn'), dict) else {}
                nom = _texte(navn.get('fornavn'), navn.get('mellomnavn'), navn.get('etternavn'))
                dirigeants.append({'nom': nom, 'qualite': qualite, 'type': 'personne physique'})   # jamais la date de naissance
            elif enhet:
                dirigeants.append({'nom': ' '.join(str(x) for x in (enhet.get('navn') or []) if x) if isinstance(enhet.get('navn'), list) else str(enhet.get('navn') or ''),
                                   'qualite': qualite, 'type': 'personne morale'})
    return _fiche_etrangere('NO', str(e.get('organisasjonsnummer') or ''), str(e.get('navn') or ''),
                            _texte(forme.get('beskrivelse'), '(%s)' % forme['kode'] if forme.get('kode') else ''), adresse, etat,
                            str(e.get('registreringsdatoEnhetsregisteret') or e.get('stiftelsesdato') or '')[:10], dirigeants, cache)


def _ares(e, cache=False):
    sidlo = e.get('sidlo') if isinstance(e.get('sidlo'), dict) else {}
    adresse = str(sidlo.get('textovaAdresa') or '') or _texte(sidlo.get('nazevUlice'), sidlo.get('cisloDomovni'), sidlo.get('psc'), sidlo.get('nazevObce'))
    if sidlo.get('nazevStatu') and str(sidlo.get('nazevStatu')) not in adresse:
        adresse = _texte(adresse + ',', sidlo.get('nazevStatu')).strip(', ')
    etat = ('Radiée le %s' % str(e['datumZaniku'])[:10]) if e.get('datumZaniku') else 'Active'
    return _fiche_etrangere('CZ', str(e.get('ico') or ''), str(e.get('obchodniJmeno') or ''), ('Forme juridique (code %s)' % e['pravniForma']) if e.get('pravniForma') else '',
                            adresse, etat, str(e.get('datumVzniku') or '')[:10], (), cache)


def entreprise_etrangere(desk, pays, numero, force=False):
    """Fiche normalisée d'une entreprise étrangère (dénomination, forme, adresse du siège, état, date d'immatriculation, dirigeants si la
    source les donne) ; ``None`` si la source répond qu'elle ne connaît pas ce numéro ; ``SourceIndisponible`` en cas de panne."""
    pays = _pays(pays)
    numero = numero_etranger(pays, numero)
    if pays == 'NO':
        data, cache = _lire_etranger(desk, pays, '%s/%s' % (BRREG, numero), lambda d: isinstance(d, dict) and str(d.get('organisasjonsnummer') or '') == numero, force=force)
        if data is None:
            return None
        try:
            roles, _ = _lire_etranger(desk, pays, '%s/%s/roller' % (BRREG, numero), lambda d: isinstance(d, dict), force=force)
        except SourceIndisponible:
            roles = None                          # identité utilisable ; dirigeants inconnus (pas absents)
        out = _brreg(data, roles or {}, cache)
        out['dirigeants_indisponibles'] = roles is None
        return out
    data, cache = _lire_etranger(desk, pays, '%s/%s' % (ARES, numero), lambda d: isinstance(d, dict) and str(d.get('ico') or '').zfill(8) == numero, force=force)
    if data is None:
        return None
    out = _ares(data, cache)
    out['dirigeants_indisponibles'] = True        # ARES (fiche de base) ne donne pas les dirigeants : inconnus, pas absents
    return out


def chercher_etrangere(desk, pays, texte, limit=5, force=False):
    """{'resultats', 'source', 'date_lecture', 'cache'} d'après un nom (à n'appeler que sur demande d'une personne)."""
    pays = _pays(pays)
    texte = re.sub(r'\s+', ' ', str(texte or '')).strip()[:120]
    if len(texte) < 3:
        raise Stop('recherche_trop_courte')
    limit = max(1, min(int(limit), 10))
    if pays == 'NO':
        url = BRREG + '?' + urlencode({'navn': texte, 'size': limit})
        data, cache = _lire_etranger(desk, pays, url, lambda d: isinstance(d, dict) and (isinstance((d.get('_embedded') or {}).get('enheter'), list)
                                                                                        or isinstance(d.get('page'), dict)), force=force)
        lignes = ((data or {}).get('_embedded') or {}).get('enheter') or []
        resultats = [_brreg(e, None, cache) for e in lignes if isinstance(e, dict) and e.get('organisasjonsnummer')][:limit]
    else:
        corps = json.dumps({'obchodniJmeno': texte, 'start': 0, 'pocet': limit}, ensure_ascii=False)
        data, cache = _lire_etranger(desk, pays, ARES + '/vyhledat', lambda d: isinstance(d, dict) and isinstance(d.get('ekonomickeSubjekty', []), list),
                                     methode='POST', corps=corps, force=force)
        resultats = [_ares(e, cache) for e in ((data or {}).get('ekonomickeSubjekty') or []) if isinstance(e, dict) and e.get('ico')][:limit]
    for r in resultats:
        r.pop('dirigeants', None)
    return {'resultats': resultats, 'source': SOURCES[ETRANGERS[pays]['source']], 'date_lecture': _now(), 'cache': bool(cache) if resultats else False}
