"""5.6.126 (lot TV, priorité 2) : textes vérifiés à la date utile, pour toutes les productions et tous les modèles.

Décision de l'avocat du 18 décembre 2026 (D2) : une référence qu'on ne peut pas vérifier reçoit la mention visible « [à vérifier] » et un
constat dans « Vérifier avant remise », SANS bloquer la remise.

Après la rédaction (et la barrière des références, ``references56108``, désormais étendue par défaut à tous les modèles), chaque référence
du texte produit (``references56108.extraire``) est relue par le programme :
- **article** : lu dans sa version EN VIGUEUR À LA DATE UTILE (connecteur JusticeLibre, outil « article à une date ») puis comparé à la
  version d'aujourd'hui ; statut « vérifié » (source, version, date), « version différente à la date utile » (la rédaction applicable n'est
  pas celle d'aujourd'hui), « numérotation changée » (le numéro porte, à la date utile, un autre texte qu'avant une renumérotation : 1382
  du code civil après 2016), « non en vigueur à la date utile » (pas encore créé, ou abrogé), « non retrouvé » ;
- **décision** : retrouvée par sa référence (pourvoi, numéro) ; sinon « non retrouvé » ;
- connecteur refusé par la politique des données (mode local strict) ou en panne : « non vérifiable » — jamais présenté comme vérifié ;
  aucun connecteur activé : la vérification datée n'a pas lieu, la barrière des références (sources récupérées) reste seule juge et le manque
  est dit (``SANS_CONNECTEUR``).
Dans le texte : « [à vérifier] » après chaque référence non vérifiée (non retrouvée, non en vigueur, non vérifiable) ; « [à vérifier :
version au JJ/MM/AAAA] » pour une version différente ; rien après une référence vérifiée. La fiche du résultat garde le détail.

**Date utile** (``date_utile``) : écrite dans la demande (« faits du 12 mars 2024 », « instance introduite le 2025-06-01 », « délivrance
prévue le … »), sinon celle réglée sur la fiche du dossier (``REGLAGE_DOSSIER``), sinon aujourd'hui.

**Requêtes** (règle B123-12) : uniquement le code, le numéro d'article et la date, ou le numéro de la décision et sa juridiction —
jamais le récit des faits ni un nom. Bornées en nombre (``MAX_REFERENCES``) et en durée ; une panne du connecteur rend « non vérifiable ».
"""
from datetime import date, datetime
import json
import re
import time

from .common import Stop, fold

MARQUE = '[à vérifier]'
STATUTS = {'verifie': 'vérifié', 'version_differente': 'version différente à la date utile', 'renumerote': 'numérotation changée (autre texte sous ce numéro)',
           'non_en_vigueur': 'non en vigueur à la date utile', 'non_retrouve': 'non retrouvé', 'non_verifiable': 'non vérifiable'}
A_VERIFIER = ('version_differente', 'renumerote', 'non_en_vigueur', 'non_retrouve', 'non_verifiable')
MAX_REFERENCES = 30
SANS_CONNECTEUR = ('Références non relues à la date utile : aucun connecteur juridique activé (JusticeLibre, page Connecteurs MCP) ; seule la '
                   'barrière des références (sources récupérées) s’applique.')
DELAI = 60.0
REGLAGE_DOSSIER = 'textes_verifies56126:date_utile:'
COURS = {'pourvoi': 'CASS', 'ce': 'CE', 'cc': 'CONSTIT'}
_MOIS = {'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8, 'septembre': 9, 'octobre': 10,
         'novembre': 11, 'decembre': 12}
_DATE_ISO = re.compile(r'(?:faits?|date des faits|survenu\w*|sign\w*|conclu\w*|d[ée]livr\w*|introdu\w*|instance|acte)\D{0,30}?(\d{4}-\d{2}-\d{2})', re.I)
_DATE_FR = re.compile(r'(?:faits?|date des faits|survenu\w*|sign\w*|conclu\w*|d[ée]livr\w*|introdu\w*|instance|acte)[^.\n]{0,30}?\b(\d{1,2})(?:er)?\s+'
                      r'(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+(\d{4})', re.I)
_DATE_NUM = re.compile(r'(?:faits?|date des faits|survenu\w*|sign\w*|conclu\w*|d[ée]livr\w*|introdu\w*|instance|acte)\D{0,30}?\b(\d{1,2})/(\d{1,2})/(\d{4})', re.I)


# ------------------------------------------------------------------------------------------------ date utile
def _jour(a, m, j):
    try:
        return date(int(a), int(m), int(j))
    except ValueError:
        return None


def date_de_la_demande(texte):
    texte = str(texte or '')
    m = _DATE_ISO.search(texte)
    if m:
        d = _jour(*m.group(1).split('-'))
        if d:
            return d
    m = _DATE_FR.search(texte)
    if m:
        d = _jour(m.group(3), _MOIS[fold(m.group(2))], m.group(1))
        if d:
            return d
    m = _DATE_NUM.search(texte)
    if m:
        return _jour(m.group(3), m.group(2), m.group(1))
    return None


def date_utile(desk, matter='', demande='', aujourdhui=None):
    """``(date, origine)`` : origine ``demande``, ``dossier`` ou ``aujourdhui``."""
    d = date_de_la_demande(demande)
    if d:
        return d, 'demande'
    if matter and desk is not None:
        for cle in (REGLAGE_DOSSIER + str(matter), 'sources470:fact_date:' + str(matter)):   # réglage du lot TV, puis date des faits du dossier
            brut = desk.settings(cle, None)
            if isinstance(brut, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', brut):
                d = _jour(*brut.split('-'))
                if d:
                    return d, 'dossier'
    return aujourdhui or date.today(), 'aujourdhui'


def regler_date_dossier(desk, owner, role, matter, valeur):
    if role not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')
    valeur = str(valeur or '').strip()
    if valeur and not (re.fullmatch(r'\d{4}-\d{2}-\d{2}', valeur) and _jour(*valeur.split('-'))):
        raise Stop('date_invalide')
    desk.setting(REGLAGE_DOSSIER + str(matter), valeur)
    desk.audit('textes_verifies56126_date', {'dossier': str(matter), 'date': valeur, 'par': owner})
    return {'ok': True, 'date_utile': valeur}


# ------------------------------------------------------------------------------------------------ requêtes minimales
def requete(ref, jour=None):
    """Arguments transmis au connecteur : la référence seule (code, numéro, date) — jamais une phrase du texte."""
    if ref['type'] == 'article':
        q = {'code': ref['code'], 'num': ref['numero']}
        if jour:
            q['date'] = jour.isoformat()
        return q
    genre, numero = (ref['cle'].split(':', 1) + [''])[:2]
    q = {'numero': numero}
    if genre in COURS:
        q['court'] = COURS[genre]
    return q


def _date_fr(iso):
    try:
        return datetime.strptime(str(iso)[:10], '%Y-%m-%d').strftime('%d/%m/%Y')
    except ValueError:
        return str(iso)


# ------------------------------------------------------------------------------------------------ vérification
def _article(connecteur, ref, jour, aujourdhui):
    if not ref['code']:
        return {'statut': 'non_verifiable', 'detail': 'article cité sans son code : non rattaché'}
    a_la_date = connecteur.article(requete(ref, jour))
    if a_la_date is None:
        return {'statut': 'non_retrouve', 'detail': 'article introuvable dans ce code'}
    if a_la_date.get('hors_date') or a_la_date.get('erreur') == 'not_in_force_at_date':
        return {'statut': 'non_en_vigueur', 'detail': 'pas encore en vigueur le %s' % _date_fr(jour.isoformat())}
    fin = str(a_la_date.get('date_fin') or '')
    if str(a_la_date.get('etat') or '').upper().startswith('ABROG') and fin and fin <= jour.isoformat():
        return {'statut': 'non_en_vigueur', 'detail': 'abrogé le %s' % _date_fr(fin)}
    from .chiffres56128 import texte_article
    info = {'source': str(a_la_date.get('source_url') or ''), 'version': str(a_la_date.get('legiarti') or ''),
            'depuis': str(a_la_date.get('date_debut') or ''), 'renumerotation': str(a_la_date.get('info_numero') or ''),
            'texte_article': texte_article(a_la_date)}   # 5.6.128 (P2) : texte à la date utile, pour le contrôle des chiffres
    if a_la_date.get('rupture_numerotation'):   # ce numéro porte, à la date utile, un autre texte que sous l'ancienne numérotation
        return {'statut': 'renumerote', 'detail': info['renumerotation'] or 'numérotation changée', **info}
    if jour != aujourdhui:
        actuel = connecteur.article(requete(ref, None))
        if actuel is None or str(actuel.get('legiarti') or '') != info['version']:
            return {'statut': 'version_differente', 'detail': 'rédaction en vigueur le %s différente de celle d’aujourd’hui' % _date_fr(jour.isoformat()),
                    **info}
    return {'statut': 'verifie', 'detail': 'version en vigueur le %s' % _date_fr(jour.isoformat()), **info}


def _decision(connecteur, ref):
    trouvee = connecteur.decision(requete(ref))
    if not trouvee:
        return {'statut': 'non_retrouve', 'detail': 'décision introuvable par sa référence'}
    from .decisions56128 import TEXTE_MAX, zones_de   # 5.6.128 (P10) : texte et zones gardés pour le contrôle des citations
    texte = str(trouvee.get('texte') or '')[:TEXTE_MAX]
    return {'statut': 'verifie', 'detail': 'décision retrouvée', 'source': str(trouvee.get('source_url') or trouvee.get('url') or ''),
            'version': str(trouvee.get('id') or ''), 'texte_decision': texte, 'zones': zones_de(trouvee, texte) if texte else []}


def verifier(refs, jour, connecteur, aujourdhui=None, delai=DELAI, horloge=time.monotonic):
    """Statut de chaque référence (``refs`` : sortie de ``references56108.extraire``), une seule vérification par référence distincte."""
    aujourdhui = aujourdhui or date.today()
    vues, out, debut = {}, [], horloge()
    for ref in refs:
        cle = ref['cle']
        if cle not in vues:
            if connecteur is None:
                vues[cle] = {'statut': 'non_verifiable', 'detail': 'aucun connecteur utilisable (ou mode local strict)'}
            elif len(vues) >= MAX_REFERENCES or horloge() - debut > delai:
                vues[cle] = {'statut': 'non_verifiable', 'detail': 'limite de nombre ou de durée atteinte'}
            else:
                try:
                    vues[cle] = _article(connecteur, ref, jour, aujourdhui) if ref['type'] == 'article' else _decision(connecteur, ref)
                except Stop as ex:
                    if str(ex).split(':')[0] in ('mission_annulee', 'preparation_suspendue'):
                        raise
                    vues[cle] = {'statut': 'non_verifiable', 'detail': 'connecteur indisponible'}
                except Exception:   # noqa: BLE001 — une panne n'est jamais un « vérifié »
                    vues[cle] = {'statut': 'non_verifiable', 'detail': 'connecteur indisponible'}
        out.append({**ref, **vues[cle], 'date_utile': jour.isoformat()})
    return out


def marque(r):
    if r['statut'] == 'version_differente':
        return '[à vérifier : version au %s]' % _date_fr(r['date_utile'])
    if r['statut'] == 'renumerote':
        return '[à vérifier : numérotation changée]'
    return MARQUE if r['statut'] in A_VERIFIER else ''


def annoter(texte, resultats):
    """Mention après chaque référence à vérifier (une seule par emplacement ; la marque de la barrière est remplacée)."""
    from .references56108 import MARQUE as ANCIENNE
    texte = str(texte or '')
    for r in sorted(resultats, key=lambda x: x['fin'], reverse=True):
        m = marque(r)
        if not m:
            continue
        suite = texte[r['fin']:r['fin'] + 80].lstrip()
        if suite.startswith('[à vérifier'):
            continue
        if suite.startswith(ANCIENNE):
            pos = texte.index(ANCIENNE, r['fin'])
            texte = texte[:pos] + m + texte[pos + len(ANCIENNE):]
            continue
        texte = texte[:r['fin']] + ' ' + m + texte[r['fin']:]
    return texte


def fiche(resultats):
    """Lignes de la fiche : une par référence distincte, dans l'ordre du texte."""
    vues, out = set(), []
    for r in resultats:
        if r['cle'] in vues:
            continue
        vues.add(r['cle'])
        ligne = {'reference': r['brut'], 'statut': r['statut'], 'libelle': STATUTS[r['statut']], 'detail': r.get('detail', ''),
                 'source': r.get('source', ''), 'version': r.get('version', ''), 'date_utile': r['date_utile']}
        if r.get('renumerotation'):
            ligne['renumerotation'] = r['renumerotation']
        out.append(ligne)
    return out


def verifier_texte(texte, jour, connecteur, aujourdhui=None):
    """``{'texte', 'references', 'a_verifier', 'limites'}`` pour un texte produit."""
    from .references56108 import extraire
    resultats = verifier(extraire(texte), jour, connecteur, aujourdhui)
    lignes = fiche(resultats)
    a_verifier = [x for x in lignes if x['statut'] in A_VERIFIER]
    limites = []
    if a_verifier:
        limites.append('Références à vérifier (%d sur %d) : marquées « [à vérifier] » dans le texte ; date utile %s.' % (
            len(a_verifier), len(lignes), _date_fr(jour.isoformat())))
    from .chiffres56128 import controler   # 5.6.128 (P2) : délais, montants et taux absents de l'article cité à la date utile
    chiffres = controler(texte, resultats)
    limites.extend(c['message'] + '.' for c in chiffres)
    from .decisions56128 import controler as controler_citations   # 5.6.128 (P10) : citation d'un moyen présentée comme la motivation
    decisions = controler_citations(texte, resultats)
    limites.extend(c['message'] + '.' for c in decisions)
    return {'texte': annoter(texte, resultats), 'references': lignes, 'a_verifier': a_verifier, 'limites': limites, 'chiffres': chiffres,
            'citations_decisions': decisions}


# ------------------------------------------------------------------------------------------------ connecteur du cabinet
class Connecteur:
    """Connecteur JusticeLibre activé par le cabinet (outils « article à une date » et « décision ») ; chaque appel passe par la politique
    des données (``data_policy5689.evaluer``) avec la seule requête minimale."""
    def __init__(self, desk, item):
        self.desk, self.item = desk, item

    def _appel(self, capacite, args):
        from . import sources5632 as S
        from .data_policy5689 import evaluer
        decision = evaluer(self.desk.c, 'recherche_web', 'sources_juridiques', finalite='verification_references',
                           requete=' '.join(str(v) for v in args.values()))
        if not decision['allowed']:
            raise Stop('politique_des_donnees')
        brut = S.call(self.item, capacite, args)
        try:
            data = json.loads(brut) if isinstance(brut, str) else brut
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def article(self, args):
        data = self._appel('law', args)
        if not data:
            return None
        if data.get('error') or data.get('error_category'):
            if 'not_in_force' in json.dumps(data):
                return {'erreur': 'not_in_force_at_date'}
            return None
        return data

    def decision(self, args):
        data = self._appel('text', args)
        if not data or data.get('error') or data.get('error_category'):
            return None
        from .chiffres56128 import texte_article   # 5.6.128 (P10) : texte et zones de la décision, s'ils sont fournis
        return {'id': data.get('id') or data.get('numero') or '', 'source_url': data.get('source_url') or data.get('url') or '',
                'texte': texte_article(data) or str(data.get('full_text') or ''), 'zones': data.get('zones') if isinstance(data.get('zones'), dict) else None}


def connecteur_du_cabinet(desk):
    """Connecteur utilisable, ou ``None`` (aucun connecteur JusticeLibre activé). 5.6.126 (lot BK) : en mode Bunker, ou sans JusticeLibre,
    la copie locale des codes (``legi56126``) quand elle existe."""
    try:
        from . import bunker56126, legi56126
        from . import jurisprudence56128   # 5.6.128 (P5) : la copie des décisions suffit aussi à créer le connecteur local
        local = legi56126.ConnecteurLocal(desk.c) if legi56126.etat(desk.c)['articles'] or jurisprudence56128.present(desk.c) else None
        if bunker56126.actif(desk.c.get('state_dir')):
            return local
    except Exception:   # noqa: BLE001
        local = None
    try:
        from . import sources5632 as S
        for item in S.enabled_items(desk):
            if item.get('provider') == 'justicelibre':
                return Connecteur(desk, item)
    except Exception:   # noqa: BLE001
        return local
    return local
