"""5.6.118 (lot K1) : profils de sites du navigateur supervisé — données versionnées livrées avec le logiciel.

Un profil par site (``agent/profils_sites56118/<id>.json``), validé par un schéma FERMÉ au chargement (clé inconnue, type faux, motif
illisible, origine non https ou non publique : le profil est refusé et rien n'est chargé — échec fermé). Il dit :

- **où** : origines exactes (schéma, hôte, port) ; ressources (sous-domaines, CDN) lues en GET seulement (barrière du lot C) ; une origine
  auto-hébergée (Invoice Ninja) vient du réglage du cabinet ET doit être inscrite par l'administrateur (jamais le réseau local en général) ;
- **quoi** : parcours, ce que l'agent peut faire, ce qui est réservé à l'avocat, repères (champs, boutons, champs secrets, boutons de
  création) par rôle, libellé ou sélecteur ;
- **comment** : étapes de connexion HUMAINES (la main est rendue à la personne), preuves attendues (« terminé » ou « à vérifier »), erreurs
  connues, **opérations interdites à l'agent** (libellés, sélecteurs, requêtes), contrôle déterminant, avertissements, société étrangère.

Usage par les autres modules (lecture seule) : ``profil_pour(url, desk)`` → ``Profil`` ou ``None`` ; ``resume(profil)`` → dict ;
``liste()`` ; ``identifiants()``. Le navigateur supervisé (``navigateur5673``) refuse AVANT tout événement envoyé à la page un clic ou un
envoi de formulaire qui correspond à une opération interdite et rend la main ; la barrière (``barriere_reseau56118``) refuse avant envoi
une requête interdite du profil.

Banc d'essai seulement : ``AXIORHUB_PROFILS_ESSAI`` (objet JSON ``{"identifiant": "http://127.0.0.1:port"}``, adresses de bouclage
seulement) rattache une page locale de test à un profil ; ce n'est jamais un réglage.
"""
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import unicodedata
from urllib.parse import urlsplit

from .common import Stop

DOSSIER = Path(__file__).resolve().parent / 'profils_sites56118'
SCHEMA = 1
ESSAI_ENV = 'AXIORHUB_PROFILS_ESSAI'
ETATS = {'page_locale': 'Essayé sur une page locale de test ; à qualifier sur le site réel.',
         'a_qualifier': 'À qualifier : aucun essai sur le site réel, aucune API annoncée.',
         'qualifie': 'Qualifié sur le site réel.'}
GENRES_REPERE = ('champ', 'bouton', 'secret', 'creation')
GENRES_PREUVE = ('page', 'fichier', 'releve')
REGLES = ('politique_donnees', 'sans_doublon', 'rien_emis', 'pas_de_disponibilite', 'societe_n_est_pas_marque', 'notification_n_est_pas_depot',
          'siege_date', 'identite_date_cout')
REGLAGES = ('', 'invoice_ninja.base_url')
METHODES = ('POST', 'PUT', 'PATCH', 'DELETE')
CLES = {'schema', 'id', 'version', 'nom', 'etat', 'origines', 'origine_reglage', 'ressources', 'ressources_relevees', 'parcours', 'agent_peut',
        'reserve_avocat', 'reperes', 'connexion', 'preuves', 'erreurs', 'interdites', 'controle', 'regles', 'avertissements', 'etranger', 'api'}
# 5.6.119 (lot A) : champs FACULTATIFS (un profil 5.6.118 sans eux reste valide) : délais par étape de chargement (A1), mode léger (A2),
# lecture sans navigateur permise (A3), navigateur imposé (A3)
CLES_FACULTATIVES = {'delais', 'leger', 'lecture_http', 'navigateur'}
ETAPES_CHARGEMENT = ('acceptee', 'document', 'charge', 'calme')
DELAI_MAXI = 120
CLES_REPERE = {'id', 'genre', 'role', 'libelle', 'selecteur'}
CLES_ETAPE = {'etape', 'indice'}
CLES_PREUVE = {'id', 'genre', 'libelle'}
CLES_ERREUR = {'motif', 'message'}
CLES_INTERDITE = {'id', 'libelle', 'motifs', 'selecteurs', 'requetes', 'message'}
CLES_REQUETE = {'methode', 'chemin'}
IDENT = re.compile(r'[a-z0-9][a-z0-9-]{1,39}')
VERSION = re.compile(r'\d{1,3}\.\d{1,3}\.\d{1,4}')
SELECTEUR = re.compile(r'[A-Za-z0-9_\-#.\[\]=:"\'() >*^$|~,]{1,200}')


class ProfilInvalide(Stop):
    """Fichier de profil hors schéma : refusé, rien n'est chargé."""


@dataclass(frozen=True)
class Interdite:
    id: str
    libelle: str
    motifs: tuple
    selecteurs: tuple
    requetes: tuple            # ((méthode, motif de chemin compilé), ...)
    message: str


@dataclass(frozen=True)
class Profil:
    id: str
    version: str
    nom: str
    etat: str
    origines: tuple
    origine_reglage: str
    ressources: tuple
    ressources_relevees: bool
    parcours: str
    agent_peut: tuple
    reserve_avocat: tuple
    reperes: tuple             # ({'id', 'genre', 'role', 'libelle' (compilé ou None), 'selecteur'}, ...)
    connexion: tuple           # ({'etape', 'indice' (compilé ou None)}, ...)
    preuves: tuple             # ({'id', 'genre', 'libelle'}, ...)
    erreurs: tuple             # ((motif compilé, message), ...)
    interdites: tuple
    controle: str
    regles: tuple
    avertissements: tuple
    etranger: str
    api: str
    empreinte: str = ''
    brut: dict = field(default_factory=dict, compare=False, repr=False)
    delais: tuple = ()         # 5.6.119 (lot A1) : ((étape, secondes), ...) ; une étape absente garde le délai par défaut
    leger: bool = False        # 5.6.119 (lot A2) : images, polices et vidéos refusées avant envoi pendant que l'agent agit
    lecture_http: bool = False  # 5.6.119 (lot A3) : une page publique de ce site peut être lue sans navigateur
    navigateur: bool = False   # 5.6.119 (lot A3) : le navigateur est imposé (jamais de lecture sans navigateur)

    def delai(self, etape, defaut):
        return dict(self.delais).get(etape, defaut)

    @property
    def marque(self):
        """« identifiant v1.0.0 » : inscrit dans l'historique de la séance (jamais « @ », lu comme une adresse électronique)."""
        return '%s v%s' % (self.id, self.version)


# ================================================================================================ validation (schéma fermé)
def _err(nom, quoi):
    raise ProfilInvalide('profil_invalide:%s:%s' % (nom, quoi))


def _texte(nom, v, cle, maxi=400, vide=False):
    if not isinstance(v, str) or len(v) > maxi or (not vide and not v.strip()) or any(ord(c) < 32 for c in v):
        _err(nom, cle)
    return v


def _textes(nom, v, cle, maxi=12):
    if not isinstance(v, list) or len(v) > maxi:
        _err(nom, cle)
    return tuple(_texte(nom, x, cle) for x in v)


def _motif(nom, v, cle, vide=False):
    _texte(nom, v, cle, 300, vide)
    if not v:
        return None
    try:
        return re.compile(r'(?<!\w)(?:%s)' % v, re.IGNORECASE)
    except re.error:
        _err(nom, cle)


def _cles(nom, v, attendues, cle):
    if not isinstance(v, dict) or set(v) != attendues:
        _err(nom, cle)


def _origine_profil(nom, texte):
    from .barriere_reseau56118 import normaliser_origine, origine
    from . import nav5673 as nav
    try:
        o = normaliser_origine(texte)
    except Stop:
        _err(nom, 'origine')
    s, h, _p = origine(o)
    if s != 'https' or nav.host_kind(h) != 'public':
        _err(nom, 'origine')
    return o


def _ressource(nom, texte):
    from . import nav5673 as nav
    r = _texte(nom, texte, 'ressource', 253).strip().casefold()
    if '://' in r:
        return _origine_profil(nom, r)
    if not re.fullmatch(r'[a-z0-9.-]{3,253}', r) or '.' not in r or nav.host_kind(r) != 'public':
        _err(nom, 'ressource')
    return r


def _delais(nom, v):
    """5.6.119 (lot A1) : ``{"charge": 30}`` — étapes connues, entiers de 1 à 120 secondes."""
    if not isinstance(v, dict) or not v or len(v) > len(ETAPES_CHARGEMENT):
        _err(nom, 'delais')
    out = []
    for etape, secondes in v.items():
        if etape not in ETAPES_CHARGEMENT or isinstance(secondes, bool) or not isinstance(secondes, int) or not 1 <= secondes <= DELAI_MAXI:
            _err(nom, 'delais')
        out.append((etape, secondes))
    return tuple(sorted(out, key=lambda x: ETAPES_CHARGEMENT.index(x[0])))


def valider(d, nom='profil'):
    """Profil validé (``Profil``) d'après son contenu JSON ; hors schéma : ``ProfilInvalide``."""
    if not isinstance(d, dict) or not CLES <= set(d) or not set(d) <= CLES | CLES_FACULTATIVES:
        _err(nom, 'cles')
    for cle in ('leger', 'lecture_http', 'navigateur'):
        if cle in d and not isinstance(d[cle], bool):
            _err(nom, cle)
    if d.get('lecture_http') and d.get('navigateur'):
        _err(nom, 'lecture_http_et_navigateur')
    delais = _delais(nom, d['delais']) if 'delais' in d else ()
    if d['schema'] != SCHEMA:
        _err(nom, 'schema')
    ident = _texte(nom, d['id'], 'id', 40)
    if not IDENT.fullmatch(ident):
        _err(nom, 'id')
    version = _texte(nom, d['version'], 'version', 16)
    if not VERSION.fullmatch(version):
        _err(nom, 'version')
    if d['etat'] not in ETATS:
        _err(nom, 'etat')
    if not isinstance(d['origines'], list) or not 1 <= len(d['origines']) <= 20:
        _err(nom, 'origines')
    origines = tuple(dict.fromkeys(_origine_profil(nom, x) for x in d['origines']))
    if d['origine_reglage'] not in REGLAGES:
        _err(nom, 'origine_reglage')
    if not isinstance(d['ressources'], list) or len(d['ressources']) > 30 or not isinstance(d['ressources_relevees'], bool):
        _err(nom, 'ressources')
    ressources = tuple(dict.fromkeys(_ressource(nom, x) for x in d['ressources']))
    reperes = []
    if not isinstance(d['reperes'], list) or len(d['reperes']) > 30:
        _err(nom, 'reperes')
    for r in d['reperes']:
        _cles(nom, r, CLES_REPERE, 'repere')
        if r['genre'] not in GENRES_REPERE or not IDENT.fullmatch(str(r['id'])):
            _err(nom, 'repere')
        sel = _texte(nom, r['selecteur'], 'selecteur', 200, vide=True)
        if sel and not SELECTEUR.fullmatch(sel):
            _err(nom, 'selecteur')
        libelle = _motif(nom, r['libelle'], 'repere', vide=True)
        role = _texte(nom, r['role'], 'role', 120, vide=True)
        if role and not re.fullmatch(r'[a-z]+(\|[a-z]+)*', role):
            _err(nom, 'role')
        if not (libelle or sel):
            _err(nom, 'repere_sans_libelle_ni_selecteur')
        reperes.append({'id': r['id'], 'genre': r['genre'], 'role': tuple(role.split('|')) if role else (), 'libelle': libelle, 'selecteur': sel})
    if not isinstance(d['connexion'], list) or not 1 <= len(d['connexion']) <= 8:
        _err(nom, 'connexion')
    connexion = []
    for x in d['connexion']:
        _cles(nom, x, CLES_ETAPE, 'connexion')
        connexion.append({'etape': _texte(nom, x['etape'], 'connexion'), 'indice': _motif(nom, x['indice'], 'indice', vide=True)})
    if not isinstance(d['preuves'], list) or len(d['preuves']) > 6:
        _err(nom, 'preuves')
    preuves = []
    for x in d['preuves']:
        _cles(nom, x, CLES_PREUVE, 'preuve')
        if x['genre'] not in GENRES_PREUVE or not IDENT.fullmatch(str(x['id'])):
            _err(nom, 'preuve')
        preuves.append({'id': x['id'], 'genre': x['genre'], 'libelle': _texte(nom, x['libelle'], 'preuve')})
    if not isinstance(d['erreurs'], list) or len(d['erreurs']) > 12:
        _err(nom, 'erreurs')
    erreurs = []
    for x in d['erreurs']:
        _cles(nom, x, CLES_ERREUR, 'erreur')
        erreurs.append((_motif(nom, x['motif'], 'erreur'), _texte(nom, x['message'], 'erreur')))
    if not isinstance(d['interdites'], list) or not 1 <= len(d['interdites']) <= 12:
        _err(nom, 'interdites')
    interdites = []
    for x in d['interdites']:
        _cles(nom, x, CLES_INTERDITE, 'interdite')
        if not IDENT.fullmatch(str(x['id'])) or not isinstance(x['motifs'], list) or not 1 <= len(x['motifs']) <= 20:
            _err(nom, 'interdite')
        if not isinstance(x['selecteurs'], list) or len(x['selecteurs']) > 10 or not isinstance(x['requetes'], list) or len(x['requetes']) > 10:
            _err(nom, 'interdite')
        sels = tuple(_texte(nom, s, 'selecteur', 200) for s in x['selecteurs'])
        if any(not SELECTEUR.fullmatch(s) for s in sels):
            _err(nom, 'selecteur')
        requetes = []
        for q in x['requetes']:
            _cles(nom, q, CLES_REQUETE, 'requete')
            if q['methode'] not in METHODES:
                _err(nom, 'requete')
            _texte(nom, q['chemin'], 'requete', 200)
            try:
                requetes.append((q['methode'], re.compile(q['chemin'], re.IGNORECASE)))
            except re.error:
                _err(nom, 'requete')
        interdites.append(Interdite(x['id'], _texte(nom, x['libelle'], 'interdite', 120), tuple(_motif(nom, m, 'motif') for m in x['motifs']),
                                    sels, tuple(requetes), _texte(nom, x['message'], 'interdite')))
    if len({i.id for i in interdites}) != len(interdites):
        _err(nom, 'interdite_double')
    if not isinstance(d['regles'], list) or any(r not in REGLES for r in d['regles']):
        _err(nom, 'regles')
    return Profil(ident, version, _texte(nom, d['nom'], 'nom', 80), d['etat'], origines, d['origine_reglage'], ressources, d['ressources_relevees'],
                  _texte(nom, d['parcours'], 'parcours'), _textes(nom, d['agent_peut'], 'agent_peut'), _textes(nom, d['reserve_avocat'], 'reserve_avocat'),
                  tuple(reperes), tuple(connexion), tuple(preuves), tuple(erreurs), tuple(interdites), _texte(nom, d['controle'], 'controle'),
                  tuple(d['regles']), _textes(nom, d['avertissements'], 'avertissements'), _texte(nom, d['etranger'], 'etranger', vide=True),
                  _texte(nom, d['api'], 'api'), brut=d, delais=delais, leger=bool(d.get('leger')), lecture_http=bool(d.get('lecture_http')),
                  navigateur=bool(d.get('navigateur')))


def charger(dossier=None):
    """Tous les profils du dossier (``*.json``), validés ; un seul hors schéma, deux identifiants ou deux origines identiques :
    ``ProfilInvalide`` (rien n'est chargé)."""
    base = Path(dossier) if dossier else DOSSIER
    out, origines = [], {}
    for chemin in sorted(base.glob('*.json')):
        brut = chemin.read_bytes()
        try:
            d = json.loads(brut.decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            raise ProfilInvalide('profil_invalide:%s:json' % chemin.stem) from None
        p = valider(d, chemin.stem)
        if p.id != chemin.stem:
            _err(chemin.stem, 'nom_de_fichier')
        for o in p.origines:
            if o in origines:
                _err(chemin.stem, 'origine_double')
            origines[o] = p.id
        out.append(Profil(**{**{k: getattr(p, k) for k in p.__dataclass_fields__ if k not in ('empreinte', 'brut')},
                             'empreinte': hashlib.sha256(brut).hexdigest(), 'brut': p.brut}))
    if not out:
        raise ProfilInvalide('profil_invalide:aucun')
    return tuple(out)


_CACHE = {'profils': None}
_VERROU = threading.Lock()


def tous():
    """Profils livrés (lus une fois par processus). Illisibles : ``ProfilInvalide`` (l'appelant échoue fermé)."""
    with _VERROU:
        if _CACHE['profils'] is None:
            _CACHE['profils'] = charger()
        return _CACHE['profils']


def recharger(dossier=None):
    """Essais : relit les profils (``dossier`` : profils d'essai)."""
    with _VERROU:
        _CACHE['profils'] = charger(dossier)
        return _CACHE['profils']


def identifiants():
    return tuple(p.id for p in tous())


def par_id(ident):
    return next((p for p in tous() if p.id == ident), None)


# ================================================================================================ correspondance d'une adresse
def _origine(url):
    from .barriere_reseau56118 import origine, origine_texte
    o = origine(url)
    return origine_texte(o) if o else ''


def essais():
    """Banc d'essai : {origine de bouclage: identifiant} (``AXIORHUB_PROFILS_ESSAI``) ; jamais une adresse hors de ce poste."""
    brut = os.environ.get(ESSAI_ENV, '').strip()
    if not brut:
        return {}
    try:
        d = json.loads(brut)
    except ValueError:
        return {}
    out = {}
    for ident, adresse in (d.items() if isinstance(d, dict) else ()):
        adresse = str(adresse or '')
        if re.fullmatch(r'http://(127\.0\.0\.1|localhost):\d{2,5}/?', adresse):
            o = _origine(adresse)
            if o:
                out[o] = str(ident)
    return out


def _origine_reglage(p, desk):
    """Origine auto-hébergée prise au réglage du cabinet : https public, ou origine inscrite par l'administrateur (lot C)."""
    if not p.origine_reglage or desk is None:
        return ''
    section, cle = p.origine_reglage.split('.', 1)
    try:
        cfg = desk.c.get(section) if isinstance(desk.c.get(section), dict) else {}
        url = str(cfg.get(cle) or '')
    except Exception:   # noqa: BLE001 — réglage illisible : aucune origine de plus
        return ''
    o = _origine(url)
    if not o:
        return ''
    from .barriere_reseau56118 import origines_cabinet
    from . import nav5673 as nav
    hote = urlsplit(o).hostname or ''
    if o.startswith('https://') and nav.host_kind(hote) == 'public':
        return o
    return o if o in origines_cabinet(desk) else ''


def origines_de(p, desk=None):
    """Toutes les origines rattachées à un profil : livrées, réglage du cabinet (si admis), banc d'essai."""
    out = list(p.origines)
    r = _origine_reglage(p, desk)
    if r:
        out.append(r)
    out.extend(o for o, ident in essais().items() if ident == p.id)
    return tuple(dict.fromkeys(out))


def profil_pour(url, desk=None):
    """Profil de l'origine EXACTE de ``url`` (schéma, hôte, port), ou None. Lecture seule."""
    o = _origine(url)
    if not o:
        return None
    for p in tous():
        if o in p.origines:
            return p
    ident = essais().get(o)
    if ident:
        return par_id(ident)
    for p in tous():
        if p.origine_reglage and _origine_reglage(p, desk) == o:
            return p
    return None


# ================================================================================================ contrôles
def _norme(texte):
    t = unicodedata.normalize('NFKC', str(texte or '')).replace('’', '’')
    return re.sub(r'\s+', ' ', t).strip().casefold()


def operation_interdite(p, nom='', soumission='', selecteurs_vus=()):
    """Opération interdite du profil qui correspond au libellé du contrôle (``nom``), au libellé du bouton d'envoi du formulaire
    (``soumission``, quand l'action enverrait le formulaire) ou à un sélecteur constaté (``selecteurs_vus``). ``Interdite`` ou None."""
    if p is None:
        return None
    textes = [t for t in (_norme(nom), _norme(soumission)) if t]
    vus = set(selecteurs_vus or ())
    for op in p.interdites:
        if any(m.search(t) for m in op.motifs for t in textes) or any(s in vus for s in op.selecteurs):
            return op
    return None


def selecteurs_interdits(p):
    return tuple(dict.fromkeys(s for op in (p.interdites if p else ()) for s in op.selecteurs))


def requete_interdite(p, methode, url):
    """Requête interdite par le profil (méthode d'envoi et chemin) : ``Interdite`` ou None."""
    if p is None:
        return None
    methode = str(methode or '').upper()
    chemin = urlsplit(str(url or '')).path or '/'
    for op in p.interdites:
        if any(m == methode and rx.search(chemin) for m, rx in op.requetes):
            return op
    return None


def regles_requetes(desk=None):
    """Pour la barrière : ((origine, méthode, motif de chemin, identifiant du profil, identifiant de l'opération), ...)."""
    out = []
    for p in tous():
        for o in origines_de(p, desk):
            for op in p.interdites:
                for m, rx in op.requetes:
                    out.append((o, m, rx.pattern, p.id, op.id))
    return tuple(out)


def _repere(p, genre, nom, role=''):
    n, r = _norme(nom), str(role or '').casefold()
    for x in (p.reperes if p else ()):
        if x['genre'] == genre and x['libelle'] is not None and x['libelle'].search(n) and (not x['role'] or not r or r in x['role']):
            return x
    return None


def champ_secret(p, nom, role=''):
    """Champ déclaré secret par le profil (code PIN, mot de passe du certificat) : jamais saisi par l'agent."""
    return _repere(p, 'secret', nom, role) is not None


def bouton_creation(p, nom, role=''):
    """Bouton qui crée un enregistrement (brouillon, fiche) : surveillé contre les doublons après coupure."""
    return _repere(p, 'creation', nom, role) is not None


def etapes_connexion(p, url='', titre=''):
    """Étapes de connexion humaines du profil si la page en montre l'indice (adresse ou titre), sinon ()."""
    if p is None:
        return ()
    cible = _norme('%s %s' % (urlsplit(str(url or '')).path, titre))
    if any(x['indice'] is not None and x['indice'].search(cible) for x in p.connexion):
        return tuple(x['etape'] for x in p.connexion)
    return ()


def erreur_connue(p, texte):
    for rx, message in (p.erreurs if p else ()):
        if rx.search(_norme(texte)[:20000]):
            return message
    return ''


def preuves_exigees(profils):
    """Genres de preuve exigés par les profils parcourus (``page``, ``fichier``, ``releve``)."""
    return tuple(dict.fromkeys(x['genre'] for p in profils if p is not None for x in p.preuves))


def controle_saisie(p, texte, config):
    """Règle « même politique de données pour la requête, la page et le modèle » : un texte saisi dans un site de recherche passe le
    même filtre que ce qui part vers un modèle externe (pseudonymisation du cabinet) ; il est refusé s'il contient une donnée
    identifiante (nom connu du cabinet, numéro). Rend '' (permis) ou un motif. Filtre illisible : refus (échec fermé)."""
    if p is None or 'politique_donnees' not in p.regles or not str(texte or '').strip():
        return ''
    try:
        from .pseudo540 import Pseudonymizer
        ps = Pseudonymizer(config)
        ps.text(str(texte)[:2000])
    except Exception:   # noqa: BLE001 — filtre indisponible : rien ne part
        return 'filtre_indisponible'
    return 'donnees_identifiantes' if ps.back else ''


def ressources_pour(sites, desk=None):
    """Ressources déclarées des profils dont une origine est un site autorisé (``sites`` : liste du cabinet, accord, séance)."""
    from . import nav5673 as nav
    out = []
    for p in tous():
        if any(nav.site_allowed(o + '/', sites) for o in p.origines) or any(o in essais() for o in origines_de(p, desk) if o not in p.origines):
            out.extend(p.ressources)
    return tuple(dict.fromkeys(out))


def origines_legeres(desk=None):
    """5.6.119 (lot A2) : origines des profils en mode léger (images, polices, vidéos refusées avant envoi pendant que l'agent agit)."""
    return tuple(dict.fromkeys(o for p in tous() if p.leger for o in origines_de(p, desk)))


def origines_strictes(desk=None):
    """Origines des profils dont les ressources ont été relevées sur le site : une sous-ressource non déclarée y est refusée."""
    return tuple(dict.fromkeys(o for p in tous() if p.ressources_relevees for o in origines_de(p, desk)))


# ================================================================================================ lecture seule (affichage, autres modules)
def resume(p):
    """Résumé lisible d'un profil (aucune expression régulière, aucun secret) : affichage et autres modules."""
    if p is None:
        return None
    return {'id': p.id, 'version': p.version, 'marque': p.marque, 'nom': p.nom, 'etat': p.etat, 'etat_lisible': ETATS[p.etat],
            'origines': list(p.origines), 'ressources': list(p.ressources), 'ressources_relevees': p.ressources_relevees,
            'parcours': p.parcours, 'agent_peut': list(p.agent_peut), 'reserve_avocat': list(p.reserve_avocat),
            'connexion': [x['etape'] for x in p.connexion], 'preuves': [{'genre': x['genre'], 'libelle': x['libelle']} for x in p.preuves],
            'interdites': [{'id': op.id, 'libelle': op.libelle} for op in p.interdites], 'controle': p.controle, 'regles': list(p.regles),
            'avertissements': list(p.avertissements), 'etranger': p.etranger, 'api': p.api, 'empreinte': p.empreinte[:16],
            'delais': dict(p.delais), 'leger': p.leger, 'lecture_http': p.lecture_http, 'navigateur': p.navigateur}


def liste():
    return [resume(p) for p in tous()]
