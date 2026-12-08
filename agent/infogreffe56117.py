"""5.6.117 (lot A, A3) : Infogreffe en deux connexions — « Greffes » (référentiels open data) et « Identité des entreprises » (API
commerciale DataInfogreffe, fiche d'identité).

Décisions (cahier des charges 5.6.117, A3) :

- **Greffes** (``infogreffe_greffes``) : jeux open data du portail Datainfogreffe (Opendatasoft, Explore v2.1) relevés le 2026-12-04 :
  « Référentiel Communes - Greffes » (``referentiel-communes-greffes`` : commune, code_commune, code_postal, greffe, type_greffe) et
  « Liste des greffes » (``liste-des-greffes``). Adresses publiques préinstallées ; clé du portail facultative, envoyée seulement en en-tête
  ``Authorization: Apikey …`` (le portail réserve le contenu de ces jeux aux comptes connectés : sans clé, une réponse vide le dit). Le code
  INSEE reste un texte (zéros en tête, codes corses 2A / 2B) ; le résultat est le « greffe associé à la commune » d'après l'annuaire, jamais
  une « juridiction compétente » (aucune compétence n'est déduite d'un annuaire).
- **Identité des entreprises** (``infogreffe_identite``) : route ``/api/v1/Entreprise/FicheIdentite/{siren}`` (documentation publique
  Datainfogreffe relue le 2026-12-04 : jeton ``token`` dans l'adresse, 1 crédit en production, test gratuit ; 400 SIREN mal formé, 401 jeton
  invalide, 402 crédits insuffisants, 404 SIREN non trouvé). Deux clés au coffre, Test et Production ; l'environnement de la connexion
  choisit explicitement laquelle sert. La clé n'est ajoutée qu'ici, côté serveur, au dernier moment : jamais dans un lien affiché, un
  journal, une erreur (toute erreur est réduite à son code, sans adresse) ni un export ; aucune redirection n'est suivie (client commun).
  Chaque lecture est inscrite (``infogreffe_appels56117``) avant l'appel, sous une clé d'idempotence : un double clic rend la même
  lecture, une lecture en cours n'est pas relancée, une réponse perdue reste « résultat inconnu » (elle a pu consommer un crédit) et n'est
  jamais rejouée d'office. ``Metadata.CreditsUsed`` / ``CreditsLeft`` sont gardés avec leur date de lecture : un solde affiché est « connu
  au … », pas une lecture en temps réel du compte. Une réponse en mode Test est marquée « Données de test » et ne confirme aucune partie.
- Le **schéma de ``Data``** n'est publié qu'en partie : seuls ``Siren``, ``Denomination`` et ``CodeGreffe`` ont été vus dans un exemple
  de la documentation. Les autres champs sont lus sous plusieurs noms possibles et restent « à qualifier » sur une vraie réponse du compte ;
  la confirmation d'une partie exige que ``Siren`` de la réponse soit le SIREN demandé.

Limites : aucun appel réel pendant le développement (faux clients) ; l'avocat fera le premier essai avec sa clé de test. L'essai de
connexion (« Tester ») n'est proposé qu'en mode Test : en production chaque lecture consomme un crédit.
"""
from datetime import datetime, timezone
from html import escape as e
import json
import re
from urllib.parse import urlencode
import uuid

from .adaptateurs5652 import Adapter
from .common import Stop

PROVIDER_GREFFES = 'infogreffe_greffes'
PROVIDER_IDENTITE = 'infogreffe_identite'
OPEN_DATA = 'https://opendata.datainfogreffe.fr'
API = 'https://api.datainfogreffe.fr'
ROUTE_FICHE = '/api/v1/Entreprise/FicheIdentite/'
LIEN_CLE = 'https://datainfogreffe.fr/'
LIEN_DOC = 'https://datainfogreffe.fr/documentation?item=FicheIdentite'
LIEN_OPEN_DATA = 'https://opendata.datainfogreffe.fr/'
DOC_OPEN_DATA = 'https://opendata.datainfogreffe.fr/api-console/explore/v2.1/'
CAP_COMMUNE, CAP_LISTE, CAP_FICHE = 'greffes.commune', 'greffes.liste', 'identite.fiche'
JEU_COMMUNES, JEU_GREFFES = 'referentiel-communes-greffes', 'liste-des-greffes'
MAX_REPONSE = 2_000_000
FENETRE_DOUBLE_CLIC = 600          # secondes : même SIREN, même mode, même personne → même lecture
CREDITS_FICHE = 1                  # documentation relue le 2026-12-04 : 1 crédit (0,10 € HT) en production ; à réactualiser
SIREN_ESSAI = '000010058'          # SIREN fictif (clé de Luhn valide) lu en mode Test seulement par « Tester »
AVERTISSEMENT_GREFFE = ('Greffe associé à la commune d’après l’annuaire des greffes ; ce n’est pas la juridiction compétente, '
                        'qui dépend de l’affaire et se vérifie à part.')
ERREURS_HTTP = {'http_400': 'requete_refusee', 'http_401': 'cle_refusee', 'http_403': 'cle_refusee', 'http_402': 'credits_insuffisants',
                'http_404': 'siren_non_trouve', 'http_429': 'quota_atteint'}
SANS_CONSOMMATION = ('requete_refusee', 'cle_refusee', 'credits_insuffisants', 'quota_atteint', 'cle_infogreffe_absente',
                     'connexion_infogreffe_modifiee')   # 5.6.118 : aucune requête partie, nouvel essai possible
MESSAGES = {
    'cle_refusee': 'Infogreffe refuse la clé : vérifiez-la dans Paramètres › Connexions API › Infogreffe.',
    'credits_insuffisants': 'Crédits Infogreffe insuffisants : rechargez le compte sur datainfogreffe.fr, puis relancez.',
    'siren_non_trouve': 'Infogreffe ne connaît pas ce SIREN.',
    'quota_atteint': 'Quota Infogreffe atteint : réessayez plus tard.',
    'requete_refusee': 'Infogreffe refuse la demande (SIREN mal formé).',
    'cle_infogreffe_absente': 'Aucune clé Infogreffe pour ce mode : saisissez la clé de test ou de production dans Paramètres › Connexions API.',
    'essai_production_payant': 'En production, chaque lecture consomme un crédit : faites l’essai en mode Test ; la première vraie fiche se lit depuis « Vérifier les parties ».',
    'lecture_infogreffe_non_confirmee': 'Réponse d’Infogreffe perdue : la lecture a pu consommer un crédit. Elle n’est pas relancée d’office.',
    'lecture_infogreffe_en_cours': 'Cette fiche est déjà en cours de lecture.',
    'schema_infogreffe_a_qualifier': 'Réponse d’Infogreffe dans une forme inattendue : rien n’est repris.',
    'code_insee_invalide': 'Code INSEE invalide : cinq caractères (2A ou 2B pour la Corse).',
    'donnees_greffes_reservees': 'Le portail open data ne montre ce jeu qu’aux comptes connectés : ajoutez la clé du portail dans la connexion « Greffes ».',
    'connexion_infogreffe_modifiee': 'La connexion Infogreffe a changé pendant la demande : rien n’a été lu ; relancez.',
    'connexion_infogreffe_absente': 'Connexion Infogreffe « Identité des entreprises » non réglée : Paramètres › Connexions API.',
}
F = lambda name, label, secret=False, required=True, help='': {'name': name, 'label': label, 'secret': secret, 'required': required, 'help': help}
SPEC_GREFFES = {
    'label': 'Infogreffe — Greffes (open data)', 'family': 'droit', 'sans_bac_a_sable': True,
    'auth': 'Aucune clé exigée par AxiorHub ; clé facultative du portail open data Datainfogreffe (en-tête « Authorization: Apikey »)',
    'access': LIEN_OPEN_DATA, 'docs': DOC_OPEN_DATA, 'access_label': 'Ouvrir le portail open data', 'docs_label': 'Documentation de l’API',
    'fields': [F('api_key', 'Clé du portail open data (facultative)', True, False)],
    'caps': {CAP_COMMUNE: ('Greffe associé à une commune (code INSEE)', 'lecture', None), CAP_LISTE: ('Liste des greffes des tribunaux de commerce', 'lecture', None)},
    'usage': 'Retrouver le greffe associé à une commune et les coordonnées des greffes. Ce n’est jamais la juridiction compétente.',
    'note': 'Données publiques (Licence ouverte). Le portail réserve le contenu de ces jeux aux comptes connectés : la clé du portail suffit.'}
SPEC_IDENTITE = {
    'label': 'Infogreffe — Identité des entreprises (API)', 'family': 'droit',
    'auth': 'Clé API Datainfogreffe : une clé de test (gratuite) et une clé de production (payante, 1 crédit par fiche) ; l’environnement choisit la clé',
    'access': LIEN_CLE, 'docs': LIEN_DOC, 'access_label': 'Obtenir une clé API Infogreffe', 'docs_label': 'Documentation de l’API',
    'fields': [F('cle_test', 'Clé de test', True, False), F('cle_production', 'Clé de production', True, False)],
    'caps': {CAP_FICHE: ('Fiche d’identité d’une entreprise (1 crédit en production)', 'lecture', None)},
    'usage': 'Identité d’une société (dénomination, siège, forme, greffe) pour « Vérifier les parties ». Une réponse en mode Test ne confirme aucune partie.',
    'note': 'Chaque fiche lue en production consomme un crédit du compte Infogreffe. Un double clic ne lit qu’une fois.',
    'etapes': ('Créer un compte sur datainfogreffe.fr et souscrire l’offre API.', 'Copier la clé de test, puis la clé de production, dans les champs ci-dessous.',
               'Choisir l’environnement : Test pour l’essai, Production pour les vraies fiches.', 'Cliquer sur « Tester » (mode Test), puis lire une fiche depuis « Vérifier les parties ».')}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS infogreffe_appels56117(id TEXT PRIMARY KEY, cle TEXT NOT NULL UNIQUE, siren TEXT NOT NULL, mode TEXT NOT NULL, dossier TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL, code TEXT NOT NULL DEFAULT '', credits_utilises INTEGER, credits_restants INTEGER, resultat TEXT NOT NULL DEFAULT '{}',
  demande_par TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS infogreffe_appels56117_siren ON infogreffe_appels56117(siren, mode, maj_le);
'''
EXPORT = (('dossiers', 'lectures_infogreffe', 'infogreffe_appels56117', 'desk.sqlite3', 'dossier'),)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


_PRET = set()


def ensure_schema(desk):
    """Tables créées une fois par connexion (pas d'écriture du schéma à chaque lecture : la file et les pages partagent la base)."""
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte (id) : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


def siren_exact(value):
    v = re.sub(r'[\s.\-\xa0]', '', str(value or ''))
    if not re.fullmatch(r'[0-9]{9}', v) or v == '000000000':
        raise Stop('siren_invalide')
    return v


def code_insee(value):
    """Code INSEE d'une commune, gardé en texte : cinq chiffres (zéros en tête conservés) ou 2A / 2B suivis de trois chiffres (Corse)."""
    v = str(value if value is not None else '').strip().upper()
    if not re.fullmatch(r'(?:[0-9]{5}|2[AB][0-9]{3})', v):
        raise Stop('code_insee_invalide')
    return v


def _code(ex):
    code = str(ex).split(':')[0]
    return ERREURS_HTTP.get(code, code)


# ------------------------------------------------------------------------------------------------ adaptateurs
class InfogreffeGreffes(Adapter):
    """Référentiels open data (lecture seule) ; clé du portail facultative, en en-tête seulement."""
    provider = PROVIDER_GREFFES
    version = '1'

    @property
    def base(self):
        return OPEN_DATA + '/api/explore/v2.1/catalog/datasets'

    def headers(self):
        cle = self.ctx.optional_secret('api_key')
        if cle and not re.search(r'[\s\x00-\x1f]', cle):
            return {'Authorization': 'Apikey ' + cle}
        return {}

    def _records(self, jeu, where='', limit=100, offset=0):
        q = {'limit': max(1, min(int(limit), 100)), 'offset': max(0, int(offset))}
        if where:
            q['where'] = where
        try:
            out = self.request('GET', '/%s/records?%s' % (jeu, urlencode(q)), limit=MAX_REPONSE)
        except Stop as ex:
            raise Stop(_code(ex)) from None
        if not isinstance(out, dict) or not isinstance(out.get('results'), list):
            raise Stop('reponse_fournisseur_invalide')
        if not out['results'] and not self.headers():
            raise Stop('donnees_greffes_reservees')
        return out

    def identity(self):
        self._records(JEU_GREFFES, limit=1)
        return {'compte': 'portail open data joint' + (' avec la clé du portail' if self.headers() else '')}

    def cap_greffes_commune(self, p):
        code = code_insee(p.get('code_insee'))
        out = self._records(JEU_COMMUNES, where='code_commune="%s"' % code, limit=20)
        greffes = []
        for r in out['results']:
            if isinstance(r, dict) and str(r.get('code_commune') or '').upper() == code:
                ligne = {k: str(r.get(k) or '') for k in ('commune', 'code_postal', 'greffe', 'type_greffe')}
                if ligne not in greffes:
                    greffes.append(ligne)
        return {'code_insee': code, 'greffes': greffes, 'nature': 'greffe_associe_a_la_commune', 'avertissement': AVERTISSEMENT_GREFFE,
                'source': 'Datainfogreffe, Référentiel Communes - Greffes', 'date': _now()[:10]}

    def cap_greffes_liste(self, p):
        greffes, offset = [], 0
        while offset < 1000:
            out = self._records(JEU_GREFFES, limit=100, offset=offset)
            for r in out['results']:
                if isinstance(r, dict):
                    greffes.append({k: str(r.get(k) or '') for k in ('greffe', 'code_greffe', 'numero_voie', 'type_voie', 'voie', 'complement_adresse',
                                                                      'code_postal', 'bureau_distributeur', 'telephone', 'site_web')})
            offset += 100
            if offset >= int(out.get('total_count') or 0) or not out['results']:
                break
        return {'greffes': greffes, 'source': 'Datainfogreffe, Liste des greffes', 'date': _now()[:10]}


def _texte(valeur):
    if isinstance(valeur, dict):
        return ' '.join(_texte(v) for v in valeur.values() if v not in (None, '')).strip()
    if isinstance(valeur, list):
        return ' ; '.join(_texte(v) for v in valeur if v not in (None, '')).strip()
    return re.sub(r'\s+', ' ', str(valeur if valeur is not None else '')).strip()


def _premier(data, *cles):
    for k in cles:
        v = _texte(data.get(k))
        if v:
            return v[:500]
    return ''


def normaliser(data):
    """Champs repris de ``Data`` (noms possibles ; schéma à qualifier sur une vraie réponse). Aucun champ inventé : absent = vide."""
    reps = data.get('Representants') or data.get('Dirigeants') or []
    representants = []
    for r in reps if isinstance(reps, list) else []:
        if isinstance(r, dict):
            nom = _premier(r, 'Denomination', 'Nom', 'NomPrenom')
            prenom = _premier(r, 'Prenom', 'Prenoms')
            qualite = _premier(r, 'Qualite', 'Fonction')
            if nom:
                representants.append(('%s : %s' % (qualite, (nom + ' ' + prenom).strip())) if qualite else (nom + ' ' + prenom).strip())
    try:   # 5.6.118 (audit B03) : SIREN exact ou vide, jamais tronqué à neuf chiffres
        siren = siren_exact(_premier(data, 'Siren'))
    except Stop:
        siren = ''
    return {'siren': siren, 'denomination': _premier(data, 'Denomination', 'RaisonSociale'),
            'forme_juridique': _premier(data, 'FormeJuridique', 'LibelleFormeJuridique'), 'adresse': _premier(data, 'AdresseSiege', 'Adresse', 'AdressePostale'),
            'capital': _premier(data, 'Capital', 'CapitalSocial'), 'greffe': _premier(data, 'LibelleGreffe', 'Greffe', 'CodeGreffe'),
            'date_immatriculation': _premier(data, 'DateImmatriculation'), 'etat': _premier(data, 'Etat', 'StatutEntreprise', 'Statut'),
            'representants': ' ; '.join(representants)[:1500]}


class InfogreffeIdentite(Adapter):
    """Fiche d'identité (API commerciale). Clé de l'environnement choisi, ajoutée au dernier moment ; erreurs réduites à leur code."""
    provider = PROVIDER_IDENTITE
    version = '1'

    @property
    def base(self):
        return API

    def mode(self):
        return 'production' if self.ctx.env == 'production' else 'test'

    def _cle(self):
        cle = self.ctx.optional_secret('cle_production' if self.mode() == 'production' else 'cle_test')
        if not cle or re.search(r'[\s\x00-\x1f]', cle):
            raise Stop('cle_infogreffe_absente')
        return cle

    def fiche(self, siren):
        siren = siren_exact(siren)
        url = API + ROUTE_FICHE + siren + '?' + urlencode({'token': self._cle()})
        try:
            corps = self.ctx.http(API).request('GET', url, None, {'Accept': 'application/json'}, MAX_REPONSE)
        except Stop as ex:
            code = _code(ex)
            raise Stop(code if code in ERREURS_HTTP.values() or code in ('delai_http_depasse', 'connexion_http_indisponible')
                       else 'source_indisponible') from None
        except Exception:   # noqa: BLE001 — aucune adresse (donc aucune clé) ne remonte
            raise Stop('lecture_infogreffe_non_confirmee') from None
        try:
            obj = json.loads(corps)
        except (ValueError, UnicodeError, TypeError):
            raise Stop('schema_infogreffe_a_qualifier') from None
        if not isinstance(obj, dict) or not isinstance(obj.get('Data'), dict):
            raise Stop('schema_infogreffe_a_qualifier')
        meta = obj.get('Metadata') if isinstance(obj.get('Metadata'), dict) else {}
        credit = lambda v: v if type(v) is int and v >= 0 else None
        ident = normaliser(obj['Data'])
        return {'mode': self.mode(), 'donnees_test': self.mode() != 'production', 'identite': ident, 'siren_demande': siren,
                'siren_confirme': ident['siren'] == siren, 'credits_utilises': credit(meta.get('CreditsUsed')), 'credits_restants': credit(meta.get('CreditsLeft')),
                'source': 'Infogreffe (Datainfogreffe, fiche d’identité)' + (' — données de test' if self.mode() != 'production' else ''), 'lu_le': _now()}

    def identity(self):
        if self.mode() == 'production':
            raise Stop('essai_production_payant')
        try:
            out = self.fiche(SIREN_ESSAI)
        except Stop as ex:
            if str(ex) == 'siren_non_trouve':   # la clé est acceptée ; le SIREN fictif n'existe pas
                return {'compte': 'clé de test reconnue', 'mode': 'test'}
            raise
        return {'compte': 'clé de test reconnue', 'mode': 'test', **({'credits_restants': out['credits_restants']} if out['credits_restants'] is not None else {})}

    def cap_identite_fiche(self, p):
        return self.fiche(p.get('siren'))


ADAPTATEURS = {PROVIDER_GREFFES: InfogreffeGreffes, PROVIDER_IDENTITE: InfogreffeIdentite}
SPECS = {PROVIDER_GREFFES: SPEC_GREFFES, PROVIDER_IDENTITE: SPEC_IDENTITE}


# ------------------------------------------------------------------------------------------------ lectures journalisées (crédits)
def connexion(desk, provider=PROVIDER_IDENTITE, capacite=CAP_FICHE):
    """Connexion du cabinet réglée pour ce fournisseur et dont la capacité est autorisée ; ``None`` sinon."""
    from .connexions5652 import ensure_schema as cx_schema
    cx_schema(desk)
    # 5.6.118 (audit B02) : connexion déconnectée écartée ; capacité absente = non autorisée (l'enregistrement l'écrit toujours)
    for row in desk.db.execute("SELECT * FROM connexions5652 WHERE provider=? AND owner='cabinet' AND disconnected=0 ORDER BY updated DESC", (provider,)):
        caps = json.loads(row['caps_json'] or '{}')
        if caps.get(capacite, {}).get('enabled', False):
            return row
    return None


def mode_connexion(desk):
    row = connexion(desk)
    return (row['environment'] if row else '') or ''


def credits_connus(desk):
    """Dernier solde connu (production) avec sa date de lecture, ou ``None`` : jamais présenté comme une lecture en temps réel."""
    ensure_schema(desk)
    row = desk.db.execute("SELECT credits_restants, maj_le FROM infogreffe_appels56117 WHERE mode='production' AND credits_restants IS NOT NULL "
                          "ORDER BY maj_le DESC LIMIT 1").fetchone()
    return {'credits': row['credits_restants'], 'le': row['maj_le']} if row else None


def _garde_sortie(desk, acteur, role, dossier):
    from . import data_policy5689 as dp
    dp.exiger(desk.c, 'outil_mcp', PROVIDER_IDENTITE, finalite='identite_entreprise', dossiers=(dossier,) if dossier else (),
              labels=('contacts',), acteur=str(acteur), role=role)


def lire_identite(desk, siren, acteur, dossier='', cle='', role=''):
    """Fiche d'identité, inscrite avant l'appel sous une clé d'idempotence (par défaut : même personne, même SIREN, même mode, même fenêtre de
    dix minutes). Rend ``{'etat': lu | erreur | incertain, 'code', 'resultat', 'rejoue'}`` ; jamais la clé, jamais l'adresse."""
    from .connexions5652 import adapter
    from .pause5629 import checkpoint
    ensure_schema(desk)
    siren = siren_exact(siren)
    row = connexion(desk)
    if row is None:
        raise Stop('connexion_infogreffe_absente')
    _garde_sortie(desk, acteur, role, dossier)   # 5.6.118 (audit B01) : politique de sortie avant toute inscription ou appel
    mode = 'production' if row['environment'] == 'production' else 'test'
    tranche = int(datetime.now(timezone.utc).timestamp() // FENETRE_DOUBLE_CLIC)
    cle = str(cle or '') or 'fiche:%s:%s:%s:%s' % (acteur, mode, siren, tranche)
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        deja = desk.db.execute('SELECT * FROM infogreffe_appels56117 WHERE cle=?', (cle,)).fetchone()
        if deja is not None and not (deja['etat'] == 'erreur' and deja['code'] in SANS_CONSOMMATION):
            desk.db.commit()
            if deja['etat'] == 'en_cours':
                raise Stop('lecture_infogreffe_en_cours')
            return {'etat': deja['etat'], 'code': deja['code'], 'resultat': json.loads(deja['resultat'] or '{}'), 'rejoue': True, 'id': deja['id']}
        ident = deja['id'] if deja is not None else 'ig-' + uuid.uuid4().hex[:20]
        desk.db.execute('INSERT OR REPLACE INTO infogreffe_appels56117(id,cle,siren,mode,dossier,etat,code,resultat,demande_par,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (ident, cle, siren, mode, str(dossier or '')[:80], 'en_cours', '', '{}', str(acteur)[:120], _now(), _now()))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    etat, code, resultat = 'lu', '', {}
    appel = False   # 5.6.118 : un refus avant l'appel ne consomme rien (« erreur »), jamais « incertain »
    try:
        checkpoint(desk)
        courante = connexion(desk)   # 5.6.118 (audit B01) : connexion et politique relues juste avant l'appel payant
        if (courante is None or courante['id'] != row['id'] or courante['generation'] != row['generation']
                or courante['environment'] != row['environment']):
            raise Stop('connexion_infogreffe_modifiee')
        _garde_sortie(desk, acteur, role, dossier)
        appel = True
        resultat = adapter(desk, courante).fiche(siren)
    except Stop as ex:
        code = str(ex).split(':')[0]
        etat = 'erreur' if not appel or code in SANS_CONSOMMATION or code in ('siren_non_trouve', 'schema_infogreffe_a_qualifier', 'ia_en_pause', 'automatismes_en_pause',
                                                                  'operation_annulee') else 'incertain'
    except Exception:   # noqa: BLE001 — réponse perdue : peut-être un crédit consommé ; jamais rejouée d'office
        etat, code = 'incertain', 'lecture_infogreffe_non_confirmee'
    desk.db.execute('UPDATE infogreffe_appels56117 SET etat=?, code=?, credits_utilises=?, credits_restants=?, resultat=?, maj_le=? WHERE id=?',
                    (etat, code, resultat.get('credits_utilises'), resultat.get('credits_restants'), json.dumps(resultat, ensure_ascii=False), _now(), ident))
    desk.db.commit()
    desk.audit('infogreffe56117_fiche', {'appel': ident, 'mode': mode, 'etat': etat, 'code': code})
    return {'etat': etat, 'code': code, 'resultat': resultat, 'rejoue': False, 'id': ident}


def confirmer_utilisable(resultat, siren):
    """Une réponse ne peut confirmer une partie réelle que si elle vient de la production et porte le SIREN demandé."""
    return bool(resultat) and resultat.get('mode') == 'production' and not resultat.get('donnees_test') and resultat.get('identite', {}).get('siren') == siren


def carte_html(desk, provider):
    """Complément de la fiche de connexion (Paramètres) : étapes, crédits connus et leur date. Aucun secret."""
    spec = SPECS.get(provider)
    if not spec:
        return ''
    etapes = ''.join('<li>%s</li>' % e(x) for x in spec.get('etapes', ()))
    out = ('<ol class="cx52-etapes">%s</ol>' % etapes) if etapes else ''
    if provider == PROVIDER_IDENTITE:
        c = credits_connus(desk)
        out += '<p class="cx52-note">%s</p>' % (e('Crédits restants connus : %s (lus le %s ; ce n’est pas une lecture en temps réel du compte).' % (
            c['credits'], c['le'][:16].replace('T', ' '))) if c else 'Crédits restants : pas encore connus (ils se lisent avec la première fiche en production).')
    return out
