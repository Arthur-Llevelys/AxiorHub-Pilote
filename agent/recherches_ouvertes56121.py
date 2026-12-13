"""5.6.121 (lot OS) : « Recherches ouvertes » — recherches en sources ouvertes (OSINT) encadrées, rattachées à un dossier.

Décisions de l'avocat (cahier 5.6.121, § 4 et § 6 point 3) :
- **Finalité obligatoire**, choisie dans une liste : au départ recouvrement, vérification d'un cocontractant, conflit d'intérêts,
  contrefaçon ; l'administrateur ajoute des finalités (et retire celles qu'il a ajoutées). Sans finalité, ou hors liste : refus, rien ne part.
- **Dossier obligatoire** (relu côté serveur : un dossier réservé ou invisible pour ce compte vaut « introuvable »).
- **Pseudonymes** : prévus mais DÉSACTIVÉS par défaut ; seul l'administrateur les active, après une analyse d'impact (référence et date
  saisies, case de confirmation), en désignant un outil libre installé à part (par exemple Maigret, licence MIT) : chemin, version
  épinglée, empreinte SHA-256. AxiorHub n'installe ni ne télécharge cet outil ; il le lance dans un bac à sable (dossier temporaire,
  environnement vidé, délai, limites de ressources sous Linux et macOS, aucune console) et seulement si l'empreinte du fichier est celle
  qui a été épinglée. Résultats présentés comme des **pistes à vérifier**, jamais comme des faits. Limite dite à l'écran : l'outil fait
  lui-même ses requêtes vers les sites publics (elles ne passent pas par la passerelle des appels sortants d'AxiorHub ; la politique des
  données est appliquée avant son lancement).
- **Interdits** : aucune intégration, aucun lien ni import d'un service qui s'appuie sur des bases de fuites (Better Searcher compris) ;
  aucune base de fuites ni source illicite ; aucune recherche automatique (rien ne part sans le geste « Lancer la recherche », après
  « Voir ce qui part ») ; aucun code copié d'un autre projet (Maigret, SpiderFoot, Wappalyzer : idées seulement, règles écrites ici).

Sources (chacune activable par l'administrateur ; état par défaut entre parenthèses) :
- **Entreprise** (activée) : fiche sourcée réunissant les sources déjà reliées — Annuaire des entreprises (API Recherche d'entreprises) et
  BODACC (``registres5688``), Judilibre et le RNE de l'INPI s'ils sont reliés et vérifiés (``connexions5652``) ; Infogreffe, Pappers et la
  page de l'Annuaire en simples liens (aucun appel, aucun achat de crédit depuis cette page).
- **Web** (activée) : la voie de recherche du cabinet — SearXNG (instance du cabinet, ``searxng56106``) ou la métarecherche intégrée
  (``metarecherche56121`` : moteurs d'index et encyclopédies, sans Tavily ni sources juridiques) ; aucune autre.
- **RDAP** (activée) : protocole officiel de l'enregistrement des noms de domaine (RFC 9082, 9083) ; serveur du registre trouvé par
  l'amorce publique de l'IANA (RFC 9224, ``data.iana.org/rdap/dns.json``, gardée 24 h).
- **Archives du web** (activée) : API publique de disponibilité de la Wayback Machine (Internet Archive, ``archive.org/wayback/available``,
  documentation publique relue le 2026-12-12 ; sans clé) : capture la plus proche d'une date, et la plus ancienne connue.
- **Certificats publics** (DÉSACTIVÉE par défaut) : journaux de transparence des certificats lus par crt.sh (service public de Sectigo,
  ``crt.sh/?q=…&output=json``). Vérifié le 2026-12-12 : aucune condition d'utilisation ni documentation d'API publiée par le service, qui
  limite la charge (refus 429 ou 502) ; d'où l'activation laissée à l'administrateur, une seule requête par recherche, aucune relance.
- **Site visé** (DÉSACTIVÉE par défaut) : UNE requête ``GET https://<domaine>/`` (aucune redirection suivie, adresse résolue contrôlée :
  jamais une adresse privée ou locale), en-têtes, titre, générateur et technologies repérés par des règles écrites ici, empreinte SHA-256
  de la réponse. Le site voit l'adresse du cabinet : l'écran le dit avant l'envoi. Ce n'est pas un constat de commissaire de justice.
- **Pseudonymes** (DÉSACTIVÉE, voir plus haut).

Chaque sortie : refusée d'avance en mode local strict (aucune tentative) ; prestataire inscrit au registre (non admis tant que le cabinet
ne l'a pas qualifié) ; ``data_policy5689.exiger`` au plus près de l'appel, avec le dossier ; journal des envois et, dans une mission,
journal des échanges (passerelle de ``common.HTTP``) ; journal propre de chaque recherche (``osint56121_journal`` : qui, quand, dossier,
finalité, sources interrogées, termes — jamais les résultats). Les résultats ne vivent qu'avec leur dossier (``osint56121_resultats``,
exportés avec lui) et peuvent être rattachés au dossier comme pièce datée (PDF neuf, chaque piste avec sa source et sa date de lecture).
Durée de conservation : catégorie « Recherches ouvertes » du registre de conservation (``conservation56113``) — avertissement seulement,
aucune suppression automatique.
"""
from datetime import date, datetime, timezone
import hashlib
from html import escape as e
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, urlencode, urlsplit
import uuid

from .common import HTTP, Stop

PREFIXE = 'm56121/osint/'
PAGE = '/recherches-ouvertes'
REGLAGES_KEY = 'osint56121:reglages'
AMORCE_KEY = 'osint56121:amorce_rdap'
FINALITE_POLITIQUE = 'recherches_ouvertes'
FINALITES_DEFAUT = (('recouvrement', 'Recouvrement d’une créance'), ('verification_cocontractant', 'Vérification d’un cocontractant'),
                    ('conflit_interets', 'Conflit d’intérêts'), ('contrefacon', 'Contrefaçon'))
NATURES = {'entreprise': 'Entreprise et dirigeants', 'domaine': 'Domaine et site', 'web': 'Web', 'archive': 'Archives du web', 'pseudonyme': 'Pseudonyme'}
SOURCES = {'entreprise': 'Fiche entreprise (Annuaire des entreprises, BODACC, sources reliées)', 'web': 'Web (voie de recherche du cabinet)',
           'rdap': 'RDAP (registres des noms de domaine)', 'archives': 'Archives du web (Wayback Machine)',
           'certificats': 'Certificats publics (crt.sh)', 'site': 'Site visé (une requête)', 'pseudonymes': 'Pseudonymes (outil local en bac à sable)'}
SOURCES_DEFAUT = {'entreprise': True, 'web': True, 'rdap': True, 'archives': True, 'certificats': False, 'site': False}
OPTIONS_DOMAINE = ('rdap', 'certificats', 'site', 'archives')
IANA_RDAP = 'https://data.iana.org/rdap/dns.json'
WAYBACK = 'https://archive.org/wayback/available'
CRTSH = 'https://crt.sh/'
PRESTATAIRES = {   # destination : (nom au registre, hôte)
    'osint_rdap': ('RDAP — serveurs des registres de noms de domaine (amorce IANA)', 'data.iana.org'),
    'osint_wayback': ('Internet Archive — Wayback Machine (API de disponibilité)', 'archive.org'),
    'osint_crtsh': ('crt.sh — journaux de transparence des certificats (Sectigo)', 'crt.sh'),
    'osint_site': ('Site visé par une recherche ouverte (lecture d’une page)', ''),
    'osint_pseudonymes': ('Outil local de recherche de pseudonymes (bac à sable)', ''),
}
DESTINATION = {'rdap': 'osint_rdap', 'archives': 'osint_wayback', 'certificats': 'osint_crtsh', 'site': 'osint_site', 'pseudonymes': 'osint_pseudonymes'}
DOSSIER_PIECES = 'Recherches ouvertes'
TIMEOUT = 15
MAX_REPONSE = 4_000_000
MAX_PAGE = 2_000_000
AMORCE_TTL = 86400
MAX_PISTES = 60
OUTIL_DELAI = 180
OUTIL_SORTIE_MAX = 5_000_000
ARGUMENTS_DEFAUT = ('{pseudo}', '--json', 'simple', '--folderoutput', '{sortie}', '--no-color', '--no-progressbar')
AVERTISSEMENT = ('Pistes à vérifier à la source (lien et date de lecture indiqués). Données publiques, peut-être inexactes ou périmées ; '
                 'aucune conclusion n’est tirée par AxiorHub : elle appartient à l’avocat.')
AVERT_PSEUDO = 'Un même pseudonyme peut appartenir à des personnes différentes : piste à vérifier, jamais un fait.'
AVERT_SITE = 'Lecture technique d’une page à un instant donné : elle ne remplace pas un constat de commissaire de justice.'
# 5.6.121 (lot QC) : vocabulaire et registres selon le droit du dossier (``vocabulaire_qc56120.droit_retenu``) — « commissaire de justice » et
# registres français pour le droit français seulement ; « huissier de justice », REQ et Corporations Canada (liens guidés de
# ``registres_qc56120``, aucun appel) pour le droit québécois et canadien ; présentation neutre pour un autre droit.
AVERT_SITE_PAR_DROIT = {'FR': AVERT_SITE,
                        'CA-QC': 'Lecture technique d’une page à un instant donné : elle ne remplace pas un constat d’huissier de justice.'}
AVERT_SITE_NEUTRE = 'Lecture technique d’une page à un instant donné : elle ne remplace pas un constat officiel.'
REGISTRES_QC = ('req', 'corporations_canada')
GUIDE_SANS_ENVOI = 'aucun envoi : lien guidé vers la recherche officielle, à ouvrir vous-même'
CHAMP_ENTREPRISE = {'FR': 'Nom ou SIREN', 'CA-QC': 'Nom ou NEQ'}


def _droit(desk, dossier):
    from .vocabulaire_qc56120 import droit_retenu
    return droit_retenu(desk, dossier)


def avert_site(droit):
    return AVERT_SITE_PAR_DROIT.get(droit, AVERT_SITE_NEUTRE)


def _envois_quebec(terme_):
    from .registres_qc56120 import REGISTRES
    out = []
    for r in REGISTRES_QC:
        nom, lien = REGISTRES[r]['liens'][0]
        out.append({'source': 'entreprise', 'nom': REGISTRES[r]['nom'], 'hote': urlsplit(lien).hostname or '', 'envoi': GUIDE_SANS_ENVOI,
                    'lien_guide': True, 'registre': r})
    return out
HTTP_FACTORY = None      # essais : fabrique de faux clients (adresses officielles → faux serveurs locaux) ; jamais de réseau réel
TRANSPORT_SITE = None    # essais : transport du site visé (faux serveur local) ; par défaut ``searxng56106._transport_page``
RESOUDRE = None          # essais : résolution du nom du site visé ; par défaut ``recherche_publique5696._resoudre``
MESSAGES = {
    'mode_local_strict': 'Mode local strict : aucune recherche ouverte n’est envoyée, et aucune tentative n’est faite.',
    'osint_finalite_requise': 'Choisissez la finalité de la recherche : elle est obligatoire.',
    'osint_finalite_inconnue': 'Cette finalité ne fait pas partie de la liste autorisée par le cabinet.',
    'osint_dossier_requis': 'Choisissez le dossier auquel la recherche est rattachée : il est obligatoire.',
    'osint_nature_inconnue': 'Type de recherche inconnu.',
    'osint_source_desactivee': 'Cette source est désactivée par l’administrateur (réglages de la page Recherches ouvertes).',
    'osint_pseudonymes_desactives': 'La recherche de pseudonymes est désactivée. L’administrateur peut l’activer après une analyse d’impact.',
    'osint_pseudonymes_role': 'La recherche de pseudonymes est réservée aux avocats et aux administrateurs.',
    'osint_aipd_requise': 'Pour activer la recherche de pseudonymes : référence et date de l’analyse d’impact, et confirmation expresse.',
    'osint_outil_invalide': 'Outil de pseudonymes mal désigné : chemin absolu d’un fichier existant, version, empreinte SHA-256 (64 caractères).',
    'osint_outil_empreinte': 'L’empreinte de l’outil ne correspond plus à celle qui a été épinglée : il n’est pas lancé. L’administrateur vérifie l’outil.',
    'osint_outil_delai': 'L’outil de pseudonymes n’a pas fini à temps : il a été arrêté, aucun résultat n’est repris.',
    'osint_outil_echec': 'L’outil de pseudonymes s’est arrêté sur une erreur : aucun résultat n’est repris.',
    'osint_outil_sortie_illisible': 'La sortie de l’outil de pseudonymes est illisible : aucun résultat n’est repris.',
    'osint_terme_requis': 'Indiquez ce qu’il faut chercher.',
    'osint_registres_droit': 'Aucun registre des entreprises n’est proposé pour le droit de ce dossier : consultez le registre officiel du pays concerné.',
    'osint_terme_invalide': 'Terme trop long ou caractères non admis.',
    'osint_domaine_invalide': 'Nom de domaine invalide (par exemple : exemple.fr), sans adresse IP ni nom local.',
    'osint_url_invalide': 'Adresse invalide : une adresse web publique (https://…) ou un nom de domaine.',
    'osint_date_invalide': 'Date invalide (AAAA-MM-JJ, pas dans le futur).',
    'osint_pseudo_invalide': 'Pseudonyme invalide : 2 à 40 caractères, lettres, chiffres, point, tiret ou tiret bas.',
    'osint_options_requises': 'Choisissez au moins une source pour ce domaine.',
    'osint_apercu_requis': 'Affichez d’abord « Voir ce qui part » : la recherche n’est lancée que sur ce qui a été montré.',
    'osint_donnee_dossier_a_confirmer': 'Ces termes contiennent une donnée du cabinet (nom d’un client ou d’une partie, référence) : confirmez expressément leur envoi pour cette finalité.',
    'osint_recherche_introuvable': 'Recherche introuvable.',
    'osint_rien_a_rattacher': 'Choisissez au moins un résultat à rattacher.',
    'osint_dossier_sans_documents': 'Ce dossier n’a pas d’emplacement de documents : la pièce ne peut pas y être rangée.',
    'osint_role_insuffisant': 'Cette action n’est pas ouverte à ce compte.',
    'osint_introuvable': 'Adresse inconnue.',
    'osint_requete_trop_longue': 'Demande trop longue.',
    'osint_libelle_invalide': 'Libellé de finalité invalide (3 à 80 caractères).',
    'osint_finalite_existante': 'Cette finalité existe déjà.',
    'osint_finalite_protegee': 'Les finalités d’origine décidées par l’avocat ne se retirent pas ici.',
    'osint_web_indisponible': 'Aucune voie web utilisable : activez SearXNG ou la métarecherche intégrée (Paramètres › Recherche juridique et veille).',
    'osint_source_injoignable': 'Source injoignable (délai dépassé ou réseau coupé) : réessayez plus tard.',
    'osint_source_indisponible': 'La source ne répond pas correctement pour le moment : réessayez plus tard.',
    'osint_source_quota': 'La source limite le nombre de demandes : réessayez plus tard. Rien n’est relancé d’office.',
    'osint_reponse_illisible': 'Réponse de la source dans une forme inattendue : rien n’est repris.',
    'osint_rdap_inconnu': 'Aucun serveur RDAP n’est publié par l’IANA pour cette extension.',
    'osint_site_adresse_privee': 'Ce nom désigne une adresse privée, locale ou réservée : le site n’est pas lu.',
    'osint_site_injoignable': 'Le site visé ne répond pas (ou refuse la connexion sécurisée).',
    'version_en_conflit': 'Les réglages ont été modifiés entre-temps : rechargez la page.',
    'introuvable': 'Dossier introuvable ou réservé.',
    'prestataire_non_admis': 'Cette source n’est pas admise au registre des prestataires du cabinet : l’administrateur la qualifie dans Paramètres › Données et conservation.',
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS osint56121_journal(id TEXT PRIMARY KEY, dossier TEXT NOT NULL, finalite TEXT NOT NULL, nature TEXT NOT NULL, sources TEXT NOT NULL DEFAULT '[]',
  termes TEXT NOT NULL DEFAULT '{}', envoye TEXT NOT NULL DEFAULT '[]', acteur TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL,
  erreurs TEXT NOT NULL DEFAULT '[]', nombre INTEGER NOT NULL DEFAULT 0, confirme INTEGER NOT NULL DEFAULT 0, cree_le TEXT NOT NULL, lu_le TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS osint56121_journal_dossier ON osint56121_journal(dossier, cree_le);
CREATE INDEX IF NOT EXISTS osint56121_journal_cree ON osint56121_journal(cree_le);
CREATE TABLE IF NOT EXISTS osint56121_resultats(recherche TEXT PRIMARY KEY, dossier TEXT NOT NULL, resultats TEXT NOT NULL DEFAULT '[]', lu_le TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS osint56121_pieces(id TEXT PRIMARY KEY, cle TEXT NOT NULL UNIQUE, recherche TEXT NOT NULL, dossier TEXT NOT NULL, chemin TEXT NOT NULL DEFAULT '',
  sha256 TEXT NOT NULL DEFAULT '', nombre INTEGER NOT NULL DEFAULT 0, etat TEXT NOT NULL, cree_par TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL);
'''
# export de réversibilité (``export5688.MODULES_DECLARANTS``) : journal, résultats et pièces suivent leur dossier (aucun secret)
EXPORT = (('dossiers', 'journal_recherches_ouvertes', 'osint56121_journal', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'resultats_recherches_ouvertes', 'osint56121_resultats', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'pieces_recherches_ouvertes', 'osint56121_pieces', 'desk.sqlite3', 'dossier'))
_PRET = set()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(*parts):
    return hashlib.sha256('\x1f'.join(str(p) for p in parts).encode('utf-8')).hexdigest()


def ensure_schema(desk):
    """Tables créées une fois par connexion à la base (clé : dossier d'état et ``id(desk.db)``) ; ensemble borné ; migration additive."""
    cle = (str((getattr(desk, 'c', None) or {}).get('state_dir') or ''), id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:
        _PRET.clear()
    _PRET.add(cle)


def message(code):
    code = str(code or '').split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from .data_policy5689 import MOTIFS
    if code in MOTIFS:
        return MOTIFS[code]
    from .erreurs5634 import explain
    return explain(code)


# ================================================================================================ réglages (administrateur)
def reglages(desk):
    brut = desk.settings(REGLAGES_KEY, {}) or {}
    brut = brut if isinstance(brut, dict) else {}
    sources = dict(SOURCES_DEFAUT)
    for k, v in (brut.get('sources') or {}).items():
        if k in SOURCES_DEFAUT:
            sources[k] = v is True
    ajoutees = [f for f in (brut.get('finalites') or []) if isinstance(f, dict) and re.fullmatch(r'[a-z0-9_]{3,40}', str(f.get('cle') or ''))]
    p = brut.get('pseudonymes') if isinstance(brut.get('pseudonymes'), dict) else {}
    outil = p.get('outil') if isinstance(p.get('outil'), dict) else {}
    try:
        version = max(0, int(brut.get('version') or 0))
    except (TypeError, ValueError):
        version = 0
    return {'version': version, 'sources': sources, 'finalites_ajoutees': ajoutees,
            'pseudonymes': {'actif': p.get('actif') is True, 'aipd_reference': str(p.get('aipd_reference') or ''), 'aipd_date': str(p.get('aipd_date') or ''),
                            'par': str(p.get('par') or ''), 'le': str(p.get('le') or ''),
                            'outil': {'executable': str(outil.get('executable') or ''), 'interpreteur': str(outil.get('interpreteur') or ''),
                                      'version': str(outil.get('version') or ''), 'sha256': str(outil.get('sha256') or ''),
                                      'arguments': [str(x) for x in (outil.get('arguments') or ARGUMENTS_DEFAUT)]}}}


def finalites(desk):
    """Finalités autorisées : celles d'origine (décision de l'avocat) puis celles ajoutées et actives."""
    out = [{'cle': c, 'libelle': l, 'origine': True} for c, l in FINALITES_DEFAUT]
    for f in reglages(desk)['finalites_ajoutees']:
        if f.get('actif', True) is not False:
            out.append({'cle': f['cle'], 'libelle': str(f.get('libelle') or f['cle'])[:80], 'origine': False})
    return out


def _admin(role):
    if role != 'administrateur':
        raise Stop('osint_role_insuffisant')


def _cle_finalite(libelle):
    import unicodedata
    s = unicodedata.normalize('NFKD', re.sub(r"['’]", ' ', libelle)).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '_', s).strip('_')[:40]


def _outil_valide(outil):
    exe = str(outil.get('executable') or '').strip()
    interp = str(outil.get('interpreteur') or '').strip()
    version = str(outil.get('version') or '').strip()
    empreinte = str(outil.get('sha256') or '').strip().lower()
    args = outil.get('arguments') or list(ARGUMENTS_DEFAUT)
    if isinstance(args, str):
        args = [x for x in args.split('\n') if x.strip()]
    if (not exe or not os.path.isabs(exe) or not Path(exe).is_file() or (interp and (not os.path.isabs(interp) or not Path(interp).is_file()))
            or not re.fullmatch(r'[A-Za-z0-9._+-]{1,40}', version) or not re.fullmatch(r'[0-9a-f]{64}', empreinte)
            or not isinstance(args, list) or not 1 <= len(args) <= 30 or not any('{pseudo}' in str(a) for a in args)
            or any(len(str(a)) > 200 or re.search(r'[\x00-\x1f]', str(a)) for a in args)):
        raise Stop('osint_outil_invalide')
    return {'executable': exe, 'interpreteur': interp, 'version': version, 'sha256': empreinte, 'arguments': [str(a).strip() for a in args]}


def enregistrer_reglages(desk, owner, role, data):
    """Écriture versionnée (409 si la page est périmée), administrateur seulement. ``action`` : ``sources``, ``ajouter_finalite``,
    ``retirer_finalite``, ``pseudonymes`` (activer après analyse d'impact, ou désactiver)."""
    _admin(role)
    reg = reglages(desk)
    if str(data.get('version', '')).strip() != str(reg['version']):
        raise Stop('version_en_conflit')
    brut = dict(desk.settings(REGLAGES_KEY, {}) or {})
    action = str(data.get('action') or '')
    trace = {'action': action}
    if action == 'sources':
        choisies = data.get('sources') if isinstance(data.get('sources'), list) else []
        brut['sources'] = {k: k in choisies for k in SOURCES_DEFAUT}
        trace['sources'] = sorted(k for k in SOURCES_DEFAUT if k in choisies)
        inscrire_prestataires(desk, owner)
    elif action == 'ajouter_finalite':
        libelle = ' '.join(str(data.get('libelle') or '').split())
        cle = _cle_finalite(libelle)
        if not 3 <= len(libelle) <= 80 or len(cle) < 3:
            raise Stop('osint_libelle_invalide')
        if any(f['cle'] == cle for f in finalites(desk)) or cle in dict(FINALITES_DEFAUT):
            raise Stop('osint_finalite_existante')
        ajoutees = [f for f in reg['finalites_ajoutees'] if f['cle'] != cle] + [{'cle': cle, 'libelle': libelle, 'actif': True, 'par': str(owner)[:120], 'le': _now()}]
        brut['finalites'] = ajoutees
        trace['finalite'] = cle
    elif action == 'retirer_finalite':
        cle = str(data.get('cle') or '')
        if cle in dict(FINALITES_DEFAUT):
            raise Stop('osint_finalite_protegee')
        if not any(f['cle'] == cle for f in reg['finalites_ajoutees']):
            raise Stop('osint_finalite_inconnue')
        brut['finalites'] = [dict(f, actif=False) if f['cle'] == cle else f for f in reg['finalites_ajoutees']]
        trace['finalite'] = cle
    elif action == 'pseudonymes':
        if data.get('actif') is True:
            from .selection_sources5697 import local_strict
            if local_strict(desk):
                raise Stop('mode_local_strict')
            ref = ' '.join(str(data.get('aipd_reference') or '').split())[:120]
            jour = str(data.get('aipd_date') or '').strip()
            try:
                ok_date = date.fromisoformat(jour) <= date.today()
            except ValueError:
                ok_date = False
            if len(ref) < 3 or not ok_date or data.get('aipd_confirme') is not True:
                raise Stop('osint_aipd_requise')
            outil = _outil_valide(data.get('outil') if isinstance(data.get('outil'), dict) else {})
            brut['pseudonymes'] = {'actif': True, 'aipd_reference': ref, 'aipd_date': jour, 'par': str(owner)[:120], 'le': _now(), 'outil': outil}
            inscrire_prestataires(desk, owner)
            trace.update(actif=True, aipd_date=jour, outil_version=outil['version'], outil_sha256=outil['sha256'])
        else:
            ancien = dict(brut.get('pseudonymes') or {})
            ancien.update(actif=False, par=str(owner)[:120], le=_now())
            brut['pseudonymes'] = ancien
            trace['actif'] = False
    else:
        raise Stop('osint_introuvable')
    brut['version'] = reg['version'] + 1
    desk.setting(REGLAGES_KEY, brut)
    desk.audit('osint56121_reglages', {**trace, 'version': brut['version'], 'par': str(owner)[:120]})
    return {'ok': True, 'reglages': reglages(desk), 'finalites': finalites(desk), 'message': 'Réglages des recherches ouvertes enregistrés.'}


def inscrire_prestataires(desk, acteur='cabinet'):
    """Sources propres de la page au registre des prestataires : publiques, NON admises tant que le cabinet ne les a pas qualifiées ; une fiche
    déjà présente (peut-être qualifiée) est laissée telle quelle."""
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connus = {r['id'] for r in db.execute('SELECT id FROM prestataires5689').fetchall()}
        finally:
            db.close()
        for pid, (nom, hote) in PRESTATAIRES.items():
            if pid not in connus:
                enregistrer_prestataire(desk, {'id': pid, 'nom': nom, 'hote': hote, 'nature': 'outil_local' if pid == 'osint_pseudonymes' else 'source_publique',
                                               'public': True, 'admis': False, 'finalites': [FINALITE_POLITIQUE], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — registre indisponible : la politique des données décide seule
        pass


# ================================================================================================ termes (validés ici)
_INTERDITS = re.compile(r'[\x00-\x1f\x7f<>{}\\`]')


def terme(valeur, maximum=120, code='osint_terme_invalide'):
    v = ' '.join(str(valeur or '').split())
    if not v:
        raise Stop('osint_terme_requis')
    if len(v) > maximum or len(v) < 2 or _INTERDITS.search(v):
        raise Stop(code)
    return v


def domaine(valeur):
    """Nom de domaine public en ASCII (IDNA) : au moins deux étiquettes, ni adresse IP, ni nom local ; protocole et chemin retirés."""
    v = str(valeur or '').strip().lower()
    if '//' in v:
        v = urlsplit(v).hostname or ''
    v = v.split('/')[0].rstrip('.')
    if v.startswith('www.'):
        v = v[4:]
    try:
        v = v.encode('idna').decode('ascii') if v else ''
    except UnicodeError:
        raise Stop('osint_domaine_invalide') from None
    etiquettes = v.split('.')
    if (not v or len(v) > 253 or len(etiquettes) < 2 or re.fullmatch(r'[0-9.]+', v) or ':' in v
            or v.endswith(('.local', '.localhost', '.internal', '.lan', '.home', '.arpa', '.intranet', '.corp')) or v == 'localhost'
            or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', x) for x in etiquettes)):
        raise Stop('osint_domaine_invalide')
    return v


def adresse_web(valeur):
    v = str(valeur or '').strip()
    if not v:
        raise Stop('osint_terme_requis')
    if '//' not in v:
        v = 'https://' + v
    p = urlsplit(v)
    if p.scheme not in ('http', 'https') or p.username or p.password or len(v) > 500 or _INTERDITS.search(v):
        raise Stop('osint_url_invalide')
    try:
        hote = domaine(p.hostname or '')
    except Stop:
        raise Stop('osint_url_invalide') from None
    return '%s://%s%s%s' % (p.scheme, hote, p.path or '/', ('?' + p.query) if p.query else '')


def jour_iso(valeur):
    v = str(valeur or '').strip()
    if not v:
        return ''
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise Stop('osint_date_invalide') from None
    if d > date.today():
        raise Stop('osint_date_invalide')
    return d.isoformat()


def pseudo(valeur):
    v = str(valeur or '').strip()
    if not v:
        raise Stop('osint_terme_requis')
    if not re.fullmatch(r'[A-Za-z0-9._-]{2,40}', v):
        raise Stop('osint_pseudo_invalide')
    return v


def norm_siren(v):
    chiffres = re.sub(r'[\s.\-\xa0]', '', str(v or ''))
    return chiffres[:9] if re.fullmatch(r'\d{9}(\d{5})?', chiffres) and chiffres[:9] != '000000000' else ''


# ================================================================================================ « ce qui part »
def _connexion_verifiee(desk, capacite, owner, provider=None):
    try:
        from .connexions5652 import _connections_for
        rows = _connections_for(desk, capacite, owner)
    except Exception:   # noqa: BLE001 — registre des connexions illisible : source non reliée
        return None
    rows = [r for r in rows if provider is None or r['provider'] == provider]
    return rows[0] if rows else None


def _voie_web(desk):
    from . import metarecherche56121 as mr
    v = mr.voie(desk, 'assistant')
    if v == 'metarecherche':
        garde = [m for m in mr.prevus(desk, 'public')[0] if m not in ('tavily', 'juridique')]
        return ('metarecherche', garde) if garde else ('aucune', [])
    return (v, []) if v == 'searxng' else ('aucune', [])


def _amorce_lue(desk):
    brut = desk.settings(AMORCE_KEY, {}) or {}
    if isinstance(brut, dict) and isinstance(brut.get('services'), list) and time.time() - float(brut.get('lu') or 0) < AMORCE_TTL:
        return brut['services']
    return None


def serveur_rdap(services, dom):
    """Adresse de base du serveur RDAP du registre (amorce IANA, RFC 9224) : étiquette la plus longue qui correspond ; https préféré."""
    meilleur, base = -1, ''
    for entree in services or ():
        if not (isinstance(entree, list) and len(entree) >= 2 and isinstance(entree[0], list) and isinstance(entree[1], list)):
            continue
        for suffixe in entree[0]:
            s = str(suffixe).lower().strip('.')
            if s and (dom == s or dom.endswith('.' + s)) and len(s) > meilleur:
                urls = [str(u) for u in entree[1] if str(u).startswith('https://')] or [str(u) for u in entree[1] if str(u).startswith('http')]
                if urls:
                    meilleur, base = len(s), urls[0] if urls[0].endswith('/') else urls[0] + '/'
    return base


def preparer(desk, data, owner='cabinet', role='administrateur'):
    """Termes validés, finalité et dossier relus, et pour chaque source le texte exact qui part (aucun secret, aucun identifiant de dossier)."""
    nature = str(data.get('nature') or '')
    if nature not in NATURES:
        raise Stop('osint_nature_inconnue')
    fin = str(data.get('finalite') or '').strip()
    if not fin:
        raise Stop('osint_finalite_requise')
    if fin not in {f['cle'] for f in finalites(desk)}:
        raise Stop('osint_finalite_inconnue')
    if not str(data.get('dossier') or '').strip():
        raise Stop('osint_dossier_requis')
    dossier = _dossier_visible(desk, owner, role, data.get('dossier'))
    termes, envois = {}, []
    droit_dossier = _droit(desk, dossier)
    if nature == 'entreprise' and droit_dossier != 'FR':
        if droit_dossier != 'CA-QC':
            raise Stop('osint_registres_droit')
        termes['terme'] = terme(data.get('terme'), 120)
        envois.extend(_envois_quebec(termes['terme']))
    elif nature == 'entreprise':
        t = terme(data.get('terme'), 120)
        siren = norm_siren(t)
        termes['terme'] = siren or t
        envois.append({'source': 'entreprise', 'nom': 'Annuaire des entreprises', 'hote': 'recherche-entreprises.api.gouv.fr',
                       'envoi': 'q=%s' % termes['terme']})
        envois.append({'source': 'entreprise', 'nom': 'BODACC', 'hote': 'bodacc-datadila.opendatasoft.com',
                       'envoi': 'registre like "%s" (annonces récentes)' % (siren or 'SIREN trouvé par l’Annuaire')})
        if _connexion_verifiee(desk, 'case_law.search', owner) is not None:
            envois.append({'source': 'entreprise', 'nom': 'Jurisprudence (connecteur relié)', 'hote': 'connecteur vérifié du cabinet',
                           'envoi': 'query=%s' % ('dénomination trouvée par l’Annuaire' if siren else t)})
        if _connexion_verifiee(desk, 'registre.identite', 'cabinet', 'inpi_rne') is not None:
            envois.append({'source': 'entreprise', 'nom': 'INPI — RNE (identité, à qualifier)', 'hote': 'registre-national-entreprises.inpi.fr',
                           'envoi': 'siren=%s' % (siren or 'SIREN trouvé par l’Annuaire')})
    elif nature == 'web':
        termes['requete'] = terme(data.get('requete'), 300)
        voie, moteurs = _voie_web(desk)
        if voie == 'searxng':
            from . import searxng56106 as sx
            reg = sx.reglages(desk)
            envois.append({'source': 'web', 'nom': 'SearXNG (instance du cabinet)', 'hote': sx.hote_de(reg['url']),
                           'envoi': 'q=%s, format=json, language=%s' % (termes['requete'], reg['langue'])})
        elif voie == 'metarecherche':
            from . import metarecherche56121 as mr
            reg = mr.reglages(desk)
            for m in moteurs:
                params = ', '.join('%s=%s' % kv for kv in mr.parametres(m, termes['requete'], 'public', reg, 10))
                envois.append({'source': 'web', 'nom': mr.nom(m), 'hote': urlsplit(mr._adresse(m, reg)).hostname or '',
                               'envoi': params + (' — clé envoyée à part, jamais montrée' if mr.FICHES[m]['cle'] == 'propre' else '')})
        else:
            raise Stop('osint_web_indisponible')
    elif nature == 'domaine':
        termes['domaine'] = domaine(data.get('domaine'))
        options = data.get('options') if isinstance(data.get('options'), list) else []
        options = [o for o in OPTIONS_DOMAINE if o in options]
        if not options:
            raise Stop('osint_options_requises')
        termes['options'] = options
        d = termes['domaine']
        for o in options:
            if o == 'rdap':
                base = serveur_rdap(_amorce_lue(desk), d)
                envois.append({'source': 'rdap', 'nom': 'IANA — amorce RDAP', 'hote': 'data.iana.org', 'envoi': 'GET /rdap/dns.json (aucun terme)'})
                envois.append({'source': 'rdap', 'nom': 'RDAP du registre', 'hote': urlsplit(base).hostname if base else 'serveur du registre lu dans l’amorce IANA',
                               'envoi': 'GET domain/%s' % d})
            elif o == 'certificats':
                envois.append({'source': 'certificats', 'nom': 'crt.sh', 'hote': 'crt.sh', 'envoi': 'q=%s, output=json' % d})
            elif o == 'site':
                envois.append({'source': 'site', 'nom': 'Site visé', 'hote': d,
                               'envoi': 'GET https://%s/ (une seule requête, aucune redirection suivie ; le site voit l’adresse du cabinet)' % d})
            elif o == 'archives':
                envois.append({'source': 'archives', 'nom': 'Wayback Machine', 'hote': 'archive.org', 'envoi': 'url=%s (capture la plus récente)' % d})
                envois.append({'source': 'archives', 'nom': 'Wayback Machine', 'hote': 'archive.org', 'envoi': 'url=%s, timestamp=19960101 (plus ancienne)' % d})
    elif nature == 'archive':
        termes['url'] = adresse_web(data.get('url'))
        termes['date'] = jour_iso(data.get('date'))
        envois.append({'source': 'archives', 'nom': 'Wayback Machine', 'hote': 'archive.org', 'envoi': 'url=%s (capture la plus récente)' % termes['url']})
        envois.append({'source': 'archives', 'nom': 'Wayback Machine', 'hote': 'archive.org', 'envoi': 'url=%s, timestamp=19960101 (plus ancienne)' % termes['url']})
        if termes['date']:
            envois.append({'source': 'archives', 'nom': 'Wayback Machine', 'hote': 'archive.org',
                           'envoi': 'url=%s, timestamp=%s (la plus proche de cette date)' % (termes['url'], termes['date'].replace('-', ''))})
    else:
        termes['pseudo'] = pseudo(data.get('pseudo'))
        outil = reglages(desk)['pseudonymes']['outil']
        envois.append({'source': 'pseudonymes', 'nom': 'Outil local (version %s), bac à sable' % (outil['version'] or '—'), 'hote': 'poste ou serveur du cabinet',
                       'envoi': 'pseudonyme « %s » ; l’outil interroge lui-même des sites publics, hors de la passerelle d’AxiorHub' % termes['pseudo']})
    return nature, fin, dossier, termes, envois


def _sources(envois):
    return sorted({x['source'] for x in envois}, key=list(SOURCES).index)


def _texte_termes(termes):
    return ' '.join(str(v) for k, v in sorted(termes.items()) if k not in ('options', 'date') and v)


def donnee_du_cabinet(config, texte):
    """Termes qui contiennent une donnée connue du cabinet (référence ou nom d'un dossier, client, partie, contact) : même règle que la page
    « Marques, dessins et modèles, brevets » (registre illisible : vrai, par prudence)."""
    from .pi56121 import donnee_du_cabinet as _pi
    return _pi(config, texte)


def _refus_sources(desk, role, sources):
    reg = reglages(desk)
    out = {}
    for s in sources:
        if s == 'pseudonymes':
            if not reg['pseudonymes']['actif']:
                out[s] = 'osint_pseudonymes_desactives'
            elif role not in ('avocat', 'administrateur'):
                out[s] = 'osint_pseudonymes_role'
        elif not reg['sources'].get(s, False):
            out[s] = 'osint_source_desactivee'
    return out


def apercu(desk, owner, role, data):
    """« Voir ce qui part » : rien n'est envoyé ; empreinte à rendre telle quelle par « Lancer la recherche »."""
    nature, fin, dossier, termes, envois = preparer(desk, data, owner, role)
    from .selection_sources5697 import local_strict
    empreinte = _sha(nature, json.dumps(envois, sort_keys=True, ensure_ascii=False), dossier, fin)
    refus = _refus_sources(desk, role, _sources(envois))
    for x in envois:
        if x['source'] in refus:
            x['refus'] = message(refus[x['source']])
    return {'nature': nature, 'nature_libelle': NATURES[nature], 'finalite': fin, 'dossier': dossier, 'envois': envois, 'empreinte': empreinte,
            'donnee_dossier': (not all(x.get('lien_guide') for x in envois)) and donnee_du_cabinet(desk.c, _texte_termes(termes)),
            'local_strict': local_strict(desk) and not all(x.get('lien_guide') for x in envois),
            'avertissement': AVERTISSEMENT + (' ' + AVERT_PSEUDO if nature == 'pseudonyme' else ''),
            'note': 'Seuls ces termes partent, vers les hôtes indiqués. Le dossier et la finalité restent dans le journal du cabinet ; ils ne sont pas transmis.'}


def _dossier_visible(desk, owner, role, mid):
    from .juridiction56120 import _acces_dossier
    return _acces_dossier(desk, owner, role, mid)


# ================================================================================================ transports et sources
def _client(origine):
    return (HTTP_FACTORY or (lambda base: HTTP(base, timeout=TIMEOUT)))(origine)


def _politique(desk, ctx, destination, texte):
    from .data_policy5689 import exiger
    exiger(desk.c, 'recherche_web', destination, finalite=FINALITE_POLITIQUE + ':' + ctx['finalite'], dossiers=(ctx['dossier'],),
           requete=str(texte)[:400], acteur=ctx['owner'], role=ctx['role'])


def _traduire(code):
    if code == 'http_429':
        return 'osint_source_quota'
    if code.startswith('http_5') or code in ('http_403', 'http_401', 'http_400'):
        return 'osint_source_indisponible'
    if code in ('delai_http_depasse', 'connexion_http_indisponible'):
        return 'osint_source_injoignable'
    if code in MESSAGES or code in ('mode_local_strict', 'reponse_trop_volumineuse', 'destination_non_autorisee'):
        return code
    return 'osint_source_indisponible'


def _get_json(url, absent_404=False):
    p = urlsplit(url)
    try:
        brut = _client('%s://%s' % (p.scheme, p.netloc)).request('GET', url, None, {'Accept': 'application/json, application/rdap+json'}, MAX_REPONSE)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if absent_404 and code == 'http_404':
            return None
        raise Stop(_traduire(code)) from None
    except AssertionError:   # essais : adresse inattendue signalée par le faux client, jamais masquée
        raise
    except Exception:   # noqa: BLE001 — aucune adresse ni détail ne remonte
        raise Stop('osint_source_injoignable') from None
    try:
        return json.loads(brut or b'null')
    except (ValueError, UnicodeError, TypeError):
        raise Stop('osint_reponse_illisible') from None


def _piste(source, type_, intitule, lien, lu_le, details=(), date_fait=''):
    return {'source': source, 'type': type_, 'intitule': str(intitule)[:300], 'lien': lien if str(lien).startswith(('https://', 'http://')) else '',
            'lu_le': lu_le, 'details': [str(x)[:500] for x in details if x][:40], 'date': str(date_fait or '')[:25]}


# ---------------------------------------------------------------------------------------- entreprise
def _ligne_dirigeant(d):
    nom = ' '.join(x for x in (d.get('prenoms'), d.get('nom')) if x)
    return '%s%s' % (nom, (' — ' + d['qualite']) if d.get('qualite') else '')


def _source_entreprise_quebec(termes, lu_le):
    """Droit québécois et canadien : REQ (Québec) et Corporations Canada (fédéral) en liens guidés ; rien n'est lu ni envoyé."""
    from .registres_qc56120 import REGISTRES
    pistes = []
    for r in REGISTRES_QC:
        reg = REGISTRES[r]
        for nom, lien in reg['liens'][:1]:
            pistes.append(_piste(reg['nom'] + ' (lien guidé)', 'lien', '%s — « %s »' % (nom, termes.get('terme', '')), lien, lu_le,
                                 list(reg['guide']) + [reg['licence'], 'Lien seulement : rien n’a été lu ni envoyé depuis AxiorHub. Constat à reporter sur '
                                                       'la fiche du dossier (registres du Québec et du Canada).']))
    return pistes, []


def source_entreprise(desk, ctx, termes, lu_le):
    from . import registres5688 as R
    if _droit(desk, ctx['dossier']) == 'CA-QC':
        return _source_entreprise_quebec(termes, lu_le)
    pistes, erreurs = [], []
    t = termes['terme']
    siren = norm_siren(t)
    _politique(desk, ctx, 'registres_publics', t)
    try:
        if siren:
            fiche = R.entreprise(desk, siren)
            candidats = [fiche] if fiche else []
        else:
            candidats = R.chercher(desk, t, limit=5)['resultats']
            fiche = R.entreprise(desk, candidats[0]['siren']) if len(candidats) == 1 else None
    except R.SourceIndisponible:
        return pistes, [{'source': 'Annuaire des entreprises', 'code': 'osint_source_indisponible', 'message': message('osint_source_indisponible')}]
    annuaire = 'Annuaire des entreprises (API Recherche d’entreprises)'
    if fiche is None:
        for c in candidats:
            pistes.append(_piste(annuaire, 'candidat', '%s — SIREN %s' % (c['nom'] or c['nom_complet'], c['siren']), R.ANNUAIRE_URL + c['siren'], lu_le,
                                 ['Homonyme possible : relancez avec ce SIREN pour la fiche complète.', c.get('adresse'), 'État : ' + (c.get('etat') or 'inconnu')]))
        if not candidats:
            pistes.append(_piste(annuaire, 'candidat', 'Aucune entreprise trouvée pour « %s »' % t, '', lu_le))
        return pistes, erreurs
    s = fiche['siren']
    details = ['SIREN : %s' % s, 'Forme juridique : %s' % (fiche.get('forme_juridique') or fiche.get('nature_juridique') or 'non lue'),
               'Adresse du siège : %s' % (fiche.get('adresse') or 'non lue'), 'Activité (code) : %s' % (fiche.get('activite') or 'non lue'),
               'Date de création : %s' % (fiche.get('date_creation') or 'non lue'), 'État administratif : %s' % (fiche.get('etat') or 'non lu')]
    if fiche.get('date_fermeture'):
        details.append('Date de fermeture : %s' % fiche['date_fermeture'])
    if fiche.get('capital'):
        details.append('Capital (BODACC) : %s %s' % (fiche['capital']['montant'], fiche['capital']['devise']))
    if fiche.get('rcs'):
        details.append('Immatriculation (BODACC) : %s' % fiche['rcs'])
    if fiche.get('complements_indisponibles'):
        details.append('Capital et RCS : BODACC indisponible, inconnus (pas absents).')
    for d in fiche.get('dirigeants') or []:
        details.append('Dirigeant : ' + _ligne_dirigeant(d))
    pistes.append(_piste(annuaire, 'entreprise', '%s — SIREN %s' % (fiche.get('nom') or fiche.get('nom_complet'), s), R.ANNUAIRE_URL + s, lu_le, details,
                         fiche.get('date_creation')))
    try:
        for a in R.annonces(desk, s, limit=10)['annonces']:
            pistes.append(_piste(R.SOURCES['bodacc'], 'annonce', 'BODACC du %s — %s' % (a['date'], a['famille_libelle'] or a['type_libelle'] or a['famille']),
                                 a['url'], lu_le, [a.get('tribunal'), a.get('ville')], a['date']))
    except R.SourceIndisponible:
        erreurs.append({'source': 'BODACC', 'code': 'osint_source_indisponible', 'message': message('osint_source_indisponible')})
    denomination = fiche.get('nom') or fiche.get('nom_complet') or ''
    if _connexion_verifiee(desk, 'case_law.search', ctx['owner']) is not None and denomination:
        try:
            from .connexions5652 import call_tool
            out = call_tool(desk, ctx['owner'], ctx['role'], 'jurisprudence.rechercher', {'query': denomination, 'limit': 5}, ctx['dossier'])
            res = out.get('resultat')
            rows = res.get('results', res.get('decisions', [])) if isinstance(res, dict) else (res or [])
            for r in rows[:5]:
                if isinstance(r, dict):
                    pistes.append(_piste(out.get('source') or 'Jurisprudence', 'decision', str(r.get('titre') or r.get('title') or r.get('id') or 'Décision')[:200],
                                         str(r.get('url') or r.get('lien') or ''), lu_le, [str(r.get('juridiction') or r.get('jurisdiction') or '')],
                                         str(r.get('date') or r.get('decision_date') or '')[:10]))
        except Stop as ex:
            erreurs.append({'source': 'Jurisprudence', 'code': str(ex).split(':')[0], 'message': message(ex)})
    row = _connexion_verifiee(desk, 'registre.identite', 'cabinet', 'inpi_rne')
    if row is not None:
        try:
            from .connexions5652 import adapter
            from .data_policy5689 import exiger
            exiger(desk.c, 'outil_mcp', 'inpi_rne', finalite=FINALITE_POLITIQUE + ':' + ctx['finalite'], dossiers=(ctx['dossier'],), requete=s,
                   acteur=ctx['owner'], role=ctx['role'])
            ident = adapter(desk, row).call('registre.identite', {'siren': s})
            lignes = ['%s : %s' % (k, v) for k, v in (ident.items() if isinstance(ident, dict) else []) if isinstance(v, (str, int, float)) and str(v)][:15]
            pistes.append(_piste('INPI — registre national des entreprises (à qualifier)', 'entreprise', 'Identité lue au RNE — SIREN %s' % s,
                                 'https://data.inpi.fr/entreprises/' + s, lu_le, ['Lecture à qualifier : jamais présentée comme vérifiée.'] + lignes))
        except Stop as ex:
            erreurs.append({'source': 'INPI — RNE', 'code': str(ex).split(':')[0], 'message': message(ex)})
    for nom, lien in (('Infogreffe (lien, aucun appel ni achat)', R.INFOGREFFE_URL + s), ('Pappers (lien, aucun appel)', 'https://www.pappers.fr/entreprise/' + s)):
        pistes.append(_piste(nom, 'lien', 'Page publique à ouvrir soi-même — SIREN %s' % s, lien, lu_le, ['Lien seulement : rien n’a été lu ni acheté depuis AxiorHub.']))
    return pistes, erreurs


# ---------------------------------------------------------------------------------------- web
def source_web(desk, ctx, termes, lu_le):
    voie, moteurs = _voie_web(desk)
    q = termes['requete']
    pistes, erreurs = [], []
    if voie == 'searxng':
        from . import searxng56106 as sx
        _politique(desk, ctx, sx.ID, q)
        try:
            rows = sx.chercher(desk, q, profil='public', max_results=10, acteur=ctx['owner'])
        except Stop as ex:
            return [], [{'source': 'SearXNG', 'code': str(ex).split(':')[0], 'message': sx.message(str(ex).split(':')[0])}]
        for r in rows:
            pistes.append(_piste('SearXNG (%s)' % ', '.join(r.get('moteurs') or []) if r.get('moteurs') else 'SearXNG', 'web', r.get('title') or r['url'], r['url'],
                                 lu_le, [r.get('summary')], r.get('published')))
        return pistes, erreurs
    if voie != 'metarecherche':
        raise Stop('osint_web_indisponible')
    from . import metarecherche56121 as mr
    reg = mr.reglages(desk)
    listes = {}
    for m in moteurs:
        try:
            _politique(desk, ctx, mr.FICHES[m]['destination'], q)
            prep = mr.preparer(desk, m, q, profil='public', reg=reg, max_n=10, acteur=ctx['owner'])
            listes[m] = mr.conclure(desk, prep, mr.envoyer(prep))
        except Stop as ex:
            erreurs.append({'source': mr.nom(m), 'code': str(ex).split(':')[0], 'message': mr.message(ex)})
    for r in mr.fusionner(listes)[:20]:
        pistes.append(_piste(r['source'], 'web', r.get('title') or r['url'], r['url'], lu_le, [r.get('summary')], r.get('published')))
    return pistes, erreurs


# ---------------------------------------------------------------------------------------- RDAP
def _vcard(entite):
    out = {}
    v = entite.get('vcardArray') if isinstance(entite, dict) else None
    if isinstance(v, list) and len(v) == 2 and isinstance(v[1], list):
        for prop in v[1]:
            if isinstance(prop, list) and len(prop) >= 4 and prop[0] in ('fn', 'org', 'kind'):
                val = prop[3]
                out[prop[0]] = ' '.join(str(x) for x in val) if isinstance(val, list) else str(val)
    return out


def lire_rdap(obj, dom):
    """Réponse RDAP (RFC 9083) → lignes lisibles : statut, dates, bureau d'enregistrement, titulaire tel que publié, serveurs de noms, DNSSEC."""
    if not isinstance(obj, dict) or obj.get('objectClassName') not in (None, 'domain'):
        raise Stop('osint_reponse_illisible')
    lignes, dates = [], {}
    if obj.get('status'):
        lignes.append('Statut : ' + ', '.join(str(x) for x in obj['status'][:10]))
    for ev in obj.get('events') or []:
        if isinstance(ev, dict) and ev.get('eventAction') and ev.get('eventDate'):
            dates[str(ev['eventAction'])] = str(ev['eventDate'])[:25]
    for action, libelle in (('registration', 'Enregistré le'), ('last changed', 'Modifié le'), ('expiration', 'Expire le'), ('transfer', 'Transféré le')):
        if action in dates:
            lignes.append('%s : %s' % (libelle, dates[action][:10]))
    for ent in obj.get('entities') or []:
        if not isinstance(ent, dict):
            continue
        roles = [str(r) for r in ent.get('roles') or []]
        carte = _vcard(ent)
        nom = carte.get('org') or carte.get('fn') or ''
        if 'registrar' in roles:
            ids = [str(p.get('identifier')) for p in ent.get('publicIds') or [] if isinstance(p, dict) and p.get('identifier')]
            lignes.append('Bureau d’enregistrement : %s%s' % (nom or ent.get('handle') or 'non publié', (' (IANA %s)' % ids[0]) if ids else ''))
        if 'registrant' in roles:
            lignes.append('Titulaire tel que publié par le registre : %s' % (nom or 'non publié (données protégées)'))
    ns = [str(n.get('ldhName')).lower() for n in obj.get('nameservers') or [] if isinstance(n, dict) and n.get('ldhName')]
    if ns:
        lignes.append('Serveurs de noms : ' + ', '.join(ns[:8]))
    sec = obj.get('secureDNS')
    if isinstance(sec, dict) and 'delegationSigned' in sec:
        lignes.append('DNSSEC : %s' % ('oui' if sec['delegationSigned'] else 'non'))
    lien = next((str(l.get('href')) for l in obj.get('links') or [] if isinstance(l, dict) and l.get('rel') == 'self' and str(l.get('href', '')).startswith('https://')), '')
    return lignes, dates.get('registration', ''), lien


def source_rdap(desk, ctx, termes, lu_le):
    dom = termes['domaine']
    _politique(desk, ctx, 'osint_rdap', dom)
    services = _amorce_lue(desk)
    if services is None:
        amorce = _get_json(IANA_RDAP)
        if not isinstance(amorce, dict) or not isinstance(amorce.get('services'), list):
            raise Stop('osint_reponse_illisible')
        services = amorce['services']
        desk.setting(AMORCE_KEY, {'lu': time.time(), 'services': services})
    base = serveur_rdap(services, dom)
    if not base:
        raise Stop('osint_rdap_inconnu')
    url = base + 'domain/' + quote(dom)
    obj = _get_json(url, absent_404=True)
    source = 'RDAP — %s' % (urlsplit(base).hostname or 'registre')
    if obj is None:
        return [_piste(source, 'domaine', 'Domaine %s inconnu du registre (réponse 404)' % dom, url, lu_le, ['Le registre répond qu’il ne connaît pas ce nom.'])], []
    lignes, cree, lien = lire_rdap(obj, dom)
    return [_piste(source, 'domaine', 'Domaine %s — données d’enregistrement' % dom, lien or url, lu_le, lignes, cree)], []


# ---------------------------------------------------------------------------------------- archives du web
def _ts_iso(ts):
    ts = str(ts or '')
    if not re.fullmatch(r'\d{8,14}', ts):
        return ''
    ts = ts.ljust(14, '0')
    return '%s-%s-%sT%s:%s:%sZ' % (ts[:4], ts[4:6], ts[6:8], ts[8:10], ts[10:12], ts[12:14])


def lire_wayback(obj):
    if not isinstance(obj, dict) or not isinstance(obj.get('archived_snapshots'), dict):
        raise Stop('osint_reponse_illisible')
    c = obj['archived_snapshots'].get('closest')
    if not isinstance(c, dict) or c.get('available') is False or not c.get('url'):
        return None
    url = str(c['url'])
    if url.startswith('http://web.archive.org/'):
        url = 'https://' + url[len('http://'):]
    if not url.startswith('https://web.archive.org/'):
        return None
    return {'url': url, 'date': _ts_iso(c.get('timestamp')), 'statut': str(c.get('status') or '')}


def source_archives(desk, ctx, termes, lu_le):
    cible = termes.get('url') or termes['domaine']
    _politique(desk, ctx, 'osint_wayback', cible)
    demandes = [('Capture la plus récente', {'url': cible}), ('Capture la plus ancienne connue', {'url': cible, 'timestamp': '19960101'})]
    if termes.get('date'):
        demandes.append(('Capture la plus proche du %s' % termes['date'], {'url': cible, 'timestamp': termes['date'].replace('-', '')}))
    pistes, vus = [], set()
    for libelle, params in demandes:
        snap = lire_wayback(_get_json(WAYBACK + '?' + urlencode(params)))
        if snap is None:
            if not pistes and libelle.startswith('Capture la plus récente'):
                pistes.append(_piste('Internet Archive — Wayback Machine', 'archive', 'Aucune capture connue pour %s' % cible, '', lu_le))
                break
            continue
        if snap['url'] in vus:
            continue
        vus.add(snap['url'])
        pistes.append(_piste('Internet Archive — Wayback Machine', 'archive', '%s : %s' % (libelle, snap['date'][:10] or 'date non lue'), snap['url'], lu_le,
                             ['Page capturée le %s (code HTTP à la capture : %s)' % (snap['date'] or 'date non lue', snap['statut'] or 'non lu'),
                              'La capture date la page telle que l’archive l’a vue ; elle ne dit rien des autres jours.'], snap['date']))
    return pistes, []


# ---------------------------------------------------------------------------------------- certificats publics
def source_certificats(desk, ctx, termes, lu_le):
    dom = termes['domaine']
    _politique(desk, ctx, 'osint_crtsh', dom)
    rows = _get_json(CRTSH + '?' + urlencode({'q': dom, 'output': 'json'}))
    if not isinstance(rows, list):
        raise Stop('osint_reponse_illisible')
    certs, noms, emetteurs = {}, set(), {}
    for r in rows[:5000]:
        if not isinstance(r, dict) or not str(r.get('id') or '').isdigit():
            continue
        certs.setdefault(str(r['id']), r)
        for n in str(r.get('name_value') or '').split('\n'):
            n = n.strip().lower()
            if n and len(n) <= 253 and re.fullmatch(r'[a-z0-9*._-]+', n):
                noms.add(n)
        em = re.search(r'O=([^,]+)', str(r.get('issuer_name') or ''))
        if em:
            emetteurs[em.group(1).strip('" ')] = emetteurs.get(em.group(1).strip('" '), 0) + 1
    if not certs:
        return [_piste('crt.sh — journaux de transparence', 'certificat', 'Aucun certificat public journalisé pour %s' % dom, '', lu_le)], []
    tries = sorted(certs.values(), key=lambda r: str(r.get('not_before') or ''))
    premier = str(tries[0].get('not_before') or '')[:10]
    pistes = [_piste('crt.sh — journaux de transparence', 'certificat', '%d certificat(s) public(s) pour %s, le premier valable dès le %s' % (len(certs), dom, premier or '—'),
                     'https://crt.sh/?' + urlencode({'q': dom}), lu_le,
                     ['Noms couverts : ' + ', '.join(sorted(noms)[:40]), 'Autorités émettrices : ' + ', '.join('%s (%d)' % kv for kv in sorted(emetteurs.items())[:10])],
                     premier)]
    for r in tries[-10:][::-1]:
        pistes.append(_piste('crt.sh — journaux de transparence', 'certificat', 'Certificat n° %s — %s' % (r['id'], str(r.get('common_name') or '')[:120]),
                             'https://crt.sh/?id=' + str(r['id']), lu_le,
                             ['Valable du %s au %s' % (str(r.get('not_before') or '')[:10], str(r.get('not_after') or '')[:10]),
                              'Émetteur : ' + str(r.get('issuer_name') or '')[:200]], str(r.get('not_before') or '')[:10]))
    return pistes, []


# ---------------------------------------------------------------------------------------- site visé (une requête)
REGLES_TECHNO = (   # (motif, où chercher : entete:<nom> | cookie | html, technologie) — règles écrites ici, idée seulement
    (r'wordpress|/wp-content/|/wp-includes/', 'html', 'WordPress'), (r'wordpress_|wp-settings', 'cookie', 'WordPress'),
    (r'cdn\.shopify\.com|shopify\.theme', 'html', 'Shopify'), (r'_shopify', 'cookie', 'Shopify'),
    (r'prestashop', 'html', 'PrestaShop'), (r'prestashop-', 'cookie', 'PrestaShop'),
    (r'/sites/default/files|drupal-settings-json|drupal\.settings', 'html', 'Drupal'), (r'joomla', 'html', 'Joomla'),
    (r'static\.wixstatic\.com|wix\.com', 'html', 'Wix'), (r'squarespace', 'html', 'Squarespace'), (r'/_next/static/', 'html', 'Next.js'),
    (r'/_nuxt/', 'html', 'Nuxt'), (r'magento|mage/cookies', 'html', 'Magento'), (r'webflow', 'html', 'Webflow'),
    (r'googletagmanager\.com', 'html', 'Google Tag Manager (mesure d’audience)'), (r'google-analytics\.com|gtag\(', 'html', 'Google Analytics (mesure d’audience)'),
    (r'matomo|piwik', 'html', 'Matomo (mesure d’audience)'), (r'jquery', 'html', 'jQuery'),
    (r'phpsessid', 'cookie', 'PHP'), (r'jsessionid', 'cookie', 'Java'), (r'asp\.net_sessionid', 'cookie', 'ASP.NET'), (r'laravel_session', 'cookie', 'Laravel'),
    (r'.+', 'entete:x-powered-by', None), (r'.+', 'entete:x-generator', None), (r'cloudflare', 'entete:server', 'Cloudflare'),
    (r'.', 'entete:cf-ray', 'Cloudflare'), (r'.', 'entete:x-shopid', 'Shopify'), (r'nginx', 'entete:server', 'nginx'), (r'apache', 'entete:server', 'Apache'),
    (r'microsoft-iis', 'entete:server', 'IIS'), (r'litespeed', 'entete:server', 'LiteSpeed'), (r'.', 'entete:x-vercel-id', 'Vercel'),
    (r'.', 'entete:x-amz-cf-id', 'Amazon CloudFront'), (r'ovh', 'entete:server', 'OVHcloud'),
)
ENTETES_GARDES = ('server', 'x-powered-by', 'x-generator', 'content-type', 'last-modified', 'strict-transport-security', 'content-security-policy',
                  'x-frame-options', 'location', 'via')


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titre, self.generateur, self.mentions, self._dans_titre, self._lien = '', '', [], False, None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or '') for k, v in attrs}
        if tag == 'title':
            self._dans_titre = True
        elif tag == 'meta' and a.get('name', '').lower() == 'generator':
            self.generateur = a.get('content', '')[:120]
        elif tag == 'a':
            self._lien = a.get('href', '')
            if re.search(r'mentions[-_ ]?l[ée]gales|legal[-_ ]?notice|impressum|cgv|conditions', self._lien, re.I) and len(self.mentions) < 5:
                self.mentions.append(self._lien[:300])

    def handle_endtag(self, tag):
        if tag == 'title':
            self._dans_titre = False
        elif tag == 'a':
            self._lien = None

    def handle_data(self, data):
        if self._dans_titre and len(self.titre) < 200:
            self.titre += data
        if self._lien is not None and re.search(r'mentions\s+l[ée]gales|impressum|legal notice', data, re.I) and len(self.mentions) < 5 \
                and self._lien[:300] not in self.mentions:
            self.mentions.append(self._lien[:300])


def technologies(entetes, cookies, html):
    out = []
    for motif, ou, nom in REGLES_TECHNO:
        if ou == 'html':
            texte = html
        elif ou == 'cookie':
            texte = cookies
        else:
            texte = entetes.get(ou.split(':', 1)[1], '')
        if texte and re.search(motif, texte, re.I):
            libelle = nom or '%s : %s' % (ou.split(':', 1)[1], texte[:80])
            if libelle not in out:
                out.append(libelle)
    return out


def _adresse_publique(adresse):
    from .searxng56106 import _publique
    return _publique(adresse)


def source_site(desk, ctx, termes, lu_le):
    dom = termes['domaine']
    url = 'https://%s/' % dom
    from . import recherche_publique5696 as rp, searxng56106 as sx
    if not rp.hote_admis(url):
        raise Stop('osint_domaine_invalide')
    _politique(desk, ctx, 'osint_site', dom)
    adresses = list((RESOUDRE or rp._resoudre)(dom) or ())
    if not adresses or not all(_adresse_publique(a) for a in adresses):
        raise Stop('osint_site_adresse_privee' if adresses else 'osint_site_injoignable')
    try:
        statut, entetes, corps, tronque = (TRANSPORT_SITE or sx._transport_page)(adresses[0], url, TIMEOUT, MAX_PAGE)
    except Stop as ex:
        code = str(ex).split(':')[0]
        raise Stop(code if code in ('destination_non_autorisee',) else 'osint_site_injoignable') from None
    entetes = {str(k).lower(): str(v)[:400] for k, v in (entetes or {}).items()}
    cookies = ' '.join(re.findall(r'(?:^|,\s*)([^=;,\s]+)=', entetes.get('set-cookie', '')))
    html = bytes(corps or b'').decode('utf-8', 'replace') if 'html' in entetes.get('content-type', 'text/html') else ''
    page = _Page()
    try:
        page.feed(html[:MAX_PAGE])
    except Exception:   # noqa: BLE001 — page mal formée : ce qui a été lu reste
        pass
    details = ['Réponse HTTP : %d%s' % (int(statut), ' (redirection non suivie)' if 300 <= int(statut) < 400 else '')]
    details += ['En-tête %s : %s' % (k, entetes[k]) for k in ENTETES_GARDES if entetes.get(k)]
    if page.generateur:
        details.append('Générateur déclaré par la page : ' + page.generateur)
    techs = technologies(entetes, cookies, html)
    if techs:
        details.append('Technologies repérées (indices) : ' + ', '.join(techs))
    for m in page.mentions:
        details.append('Lien vers des mentions légales ou conditions : ' + m)
    empreinte = hashlib.sha256(bytes(corps or b'')).hexdigest()
    details.append('Empreinte SHA-256 de la réponse lue : %s%s' % (empreinte, ' (page tronquée)' if tronque else ''))
    details.append(avert_site(_droit(desk, ctx['dossier'])))
    titre = ' '.join(page.titre.split())[:150]
    return [_piste('Site visé — %s' % dom, 'site', 'Page d’accueil de %s%s' % (dom, (' — « %s »' % titre) if titre else ''), url, lu_le, details)], []


# ---------------------------------------------------------------------------------------- pseudonymes (outil local, bac à sable)
def _empreinte_fichier(chemin):
    h = hashlib.sha256()
    with open(chemin, 'rb') as f:
        for bloc in iter(lambda: f.read(1 << 20), b''):
            h.update(bloc)
    return h.hexdigest()


def _limites_posix():   # pragma: no cover — exécuté dans le processus enfant, Linux et macOS seulement
    import resource
    for nom, valeur in (('RLIMIT_CPU', OUTIL_DELAI), ('RLIMIT_FSIZE', 50 * 1024 * 1024), ('RLIMIT_NOFILE', 256), ('RLIMIT_CORE', 0), ('RLIMIT_AS', 2 * 1024 ** 3)):
        try:
            resource.setrlimit(getattr(resource, nom), (valeur, valeur))
        except (ValueError, OSError, AttributeError):
            pass


def lire_sortie_outil(brut):
    """Sortie de l'outil (forme à qualifier sur l'outil réel) : objet {site: {url_user|url, status: {status} | status}} ou liste
    [{site|name, url}] ; seules les adresses web et les statuts « trouvé » sont gardés."""
    try:
        data = json.loads(brut)
    except (ValueError, UnicodeError, TypeError):
        raise Stop('osint_outil_sortie_illisible') from None
    out = []
    lignes = data.items() if isinstance(data, dict) else ((str(x.get('site') or x.get('name') or ''), x) for x in data if isinstance(x, dict)) if isinstance(data, list) else None
    if lignes is None:
        raise Stop('osint_outil_sortie_illisible')
    for site, v in lignes:
        if not isinstance(v, dict):
            continue
        url = str(v.get('url_user') or v.get('url') or '')
        statut = v.get('status')
        statut = statut.get('status') if isinstance(statut, dict) else statut
        if statut is not None and str(statut).lower() not in ('claimed', 'found', 'exists', 'trouve'):
            continue
        if re.match(r'https?://[^\s/]+', url) and len(url) <= 500:
            out.append({'site': str(site)[:80], 'url': url})
        if len(out) >= MAX_PISTES:
            break
    return out


def lancer_outil(outil, valeur):
    """Lance l'outil épinglé dans un bac à sable : empreinte relue, dossier temporaire, environnement vidé, délai, limites de ressources
    (Linux et macOS), aucune console (Windows), aucun interpréteur de commandes. Rend la liste des pistes brutes."""
    exe = outil['executable']
    if not Path(exe).is_file() or _empreinte_fichier(exe) != outil['sha256']:
        raise Stop('osint_outil_empreinte')
    with tempfile.TemporaryDirectory(prefix='axh-osint-') as tmp:
        sortie = Path(tmp) / 'sortie'
        sortie.mkdir()
        args = [a.replace('{pseudo}', valeur).replace('{sortie}', str(sortie)) for a in outil['arguments']]
        commande = ([outil['interpreteur']] if outil['interpreteur'] else []) + [exe] + args
        env = {'HOME': tmp, 'TMPDIR': tmp, 'TEMP': tmp, 'TMP': tmp, 'LANG': 'C.UTF-8', 'PYTHONIOENCODING': 'utf-8', 'PYTHONDONTWRITEBYTECODE': '1',
               'NO_COLOR': '1', 'PATH': os.defpath}
        options = {}
        if os.name == 'nt':
            env['SYSTEMROOT'] = os.environ.get('SYSTEMROOT', r'C:\Windows')
            options['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        else:
            options['preexec_fn'] = _limites_posix
            options['start_new_session'] = True
        try:
            proc = subprocess.Popen(commande, cwd=tmp, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, shell=False, **options)
        except OSError:
            raise Stop('osint_outil_echec') from None
        try:
            brut, _ = proc.communicate(timeout=OUTIL_DELAI)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise Stop('osint_outil_delai') from None
        if proc.returncode != 0:
            raise Stop('osint_outil_echec')
        brut = (brut or b'')[:OUTIL_SORTIE_MAX]
        if not brut.strip():
            fichiers = sorted(p for p in sortie.rglob('*.json') if p.is_file() and p.stat().st_size <= OUTIL_SORTIE_MAX)
            brut = fichiers[0].read_bytes() if fichiers else b''
        return lire_sortie_outil(brut)


def source_pseudonymes(desk, ctx, termes, lu_le):
    reg = reglages(desk)['pseudonymes']
    if not reg['actif']:
        raise Stop('osint_pseudonymes_desactives')
    _politique(desk, ctx, 'osint_pseudonymes', termes['pseudo'])   # avant le lancement : l'outil sort ensuite par ses propres moyens
    trouves = lancer_outil(reg['outil'], termes['pseudo'])
    source = 'Outil de pseudonymes (version %s, épinglé)' % reg['outil']['version']
    pistes = [_piste(source, 'pseudonyme', 'Compte possible « %s » sur %s' % (termes['pseudo'], t['site'] or urlsplit(t['url']).hostname), t['url'], lu_le, [AVERT_PSEUDO])
              for t in trouves]
    if not pistes:
        pistes.append(_piste(source, 'pseudonyme', 'Aucun compte trouvé par l’outil pour « %s »' % termes['pseudo'], '', lu_le, [AVERT_PSEUDO]))
    return pistes, []


EXECUTANTS = {'entreprise': source_entreprise, 'web': source_web, 'rdap': source_rdap, 'archives': source_archives, 'certificats': source_certificats,
              'site': source_site, 'pseudonymes': source_pseudonymes}


# ================================================================================================ recherche
def rechercher(desk, owner, role, data):
    """Recherche après « Voir ce qui part ». Refus d'avance (rien ne part) : finalité absente ou hors liste, dossier absent ou invisible, mode
    local strict, empreinte différente de l'aperçu, source désactivée, pseudonymes désactivés, donnée du cabinet non confirmée. Chaque source
    passe la politique des données juste avant son appel ; une source en erreur n'empêche pas les autres."""
    ensure_schema(desk)
    nature, fin, dossier, termes, envois = preparer(desk, data, owner, role)
    from .selection_sources5697 import local_strict
    if local_strict(desk) and not all(x.get('lien_guide') for x in envois):   # liens guidés seuls : rien ne part
        raise Stop('mode_local_strict')
    if str(data.get('empreinte') or '') != _sha(nature, json.dumps(envois, sort_keys=True, ensure_ascii=False), dossier, fin):
        raise Stop('osint_apercu_requis')
    sources = _sources(envois)
    refus = _refus_sources(desk, role, sources)
    if refus:
        raise Stop(next(iter(refus.values())))
    confirme = data.get('confirmer_donnee_dossier') is True
    guides = all(x.get('lien_guide') for x in envois)
    if not guides and donnee_du_cabinet(desk.c, _texte_termes(termes)) and not confirme:
        raise Stop('osint_donnee_dossier_a_confirmer')
    inscrire_prestataires(desk, owner)
    ident = 'os-' + uuid.uuid4().hex[:20]
    lu_le = _now()
    desk.db.execute('INSERT INTO osint56121_journal(id,dossier,finalite,nature,sources,termes,envoye,acteur,role,etat,confirme,cree_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, dossier, fin, nature, json.dumps(sources), json.dumps(termes, ensure_ascii=False), json.dumps(envois, ensure_ascii=False),
                     str(owner)[:120], str(role)[:40], 'en_cours', int(confirme), lu_le))
    desk.db.commit()
    ctx = {'owner': owner, 'role': role, 'dossier': dossier, 'finalite': fin}
    pistes, erreurs, faites = [], [], []
    for s in sources:
        try:
            trouvees, errs = EXECUTANTS[s](desk, ctx, termes, lu_le)
            pistes.extend(trouvees)
            erreurs.extend(errs)
            faites.append(s)
        except AssertionError:
            raise
        except Stop as ex:
            code = str(ex).split(':')[0]
            erreurs.append({'source': SOURCES[s], 'code': code, 'message': message(code)})
        except Exception:   # noqa: BLE001 — réponse inattendue d'une source : les autres continuent, rien n'est inventé
            erreurs.append({'source': SOURCES[s], 'code': 'osint_reponse_illisible', 'message': message('osint_reponse_illisible')})
    pistes = pistes[:MAX_PISTES]
    for i, p in enumerate(pistes):
        p['rang'] = i
    etat = 'erreur' if erreurs and not faites else ('partiel' if erreurs else 'fait')
    desk.db.execute('UPDATE osint56121_journal SET etat=?, erreurs=?, nombre=?, lu_le=? WHERE id=?',
                    (etat, json.dumps([{k: x[k] for k in ('source', 'code')} for x in erreurs], ensure_ascii=False), len(pistes), lu_le, ident))
    desk.db.execute('INSERT OR REPLACE INTO osint56121_resultats(recherche,dossier,resultats,lu_le) VALUES(?,?,?,?)',
                    (ident, dossier, json.dumps(pistes, ensure_ascii=False), lu_le))
    desk.db.commit()
    desk.audit('osint56121_recherche', {'id': ident, 'dossier': dossier, 'finalite': fin, 'nature': nature, 'sources': sources, 'etat': etat,
                                        'nombre': len(pistes), 'termes_sha256': _sha(_texte_termes(termes))[:16]})
    return {'id': ident, 'nature': nature, 'etat': etat, 'pistes': pistes, 'erreurs': erreurs, 'lu_le': lu_le, 'dossier': dossier, 'finalite': fin,
            'avertissement': AVERTISSEMENT + (' ' + AVERT_PSEUDO if nature == 'pseudonyme' else '')}


def _recherche(desk, owner, role, ident):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM osint56121_journal WHERE id=?', (str(ident or ''),)).fetchone()
    if row is None or (row['acteur'] != owner and role != 'administrateur'):
        raise Stop('osint_recherche_introuvable')
    _dossier_visible(desk, owner, role, row['dossier'])
    return row


def _libelle_finalite(desk, cle):
    return next((f['libelle'] for f in finalites(desk) + [{'cle': x['cle'], 'libelle': x.get('libelle', x['cle'])} for x in reglages(desk)['finalites_ajoutees']]
                 if f['cle'] == cle), cle)


def journal(desk, owner, role, dossier='', limite=20):
    """Journal des recherches (qui, quand, dossier, finalité, sources, termes) ; jamais les résultats. Administrateur : tout le cabinet."""
    ensure_schema(desk)
    sql, args = 'SELECT * FROM osint56121_journal WHERE 1=1', []
    if role != 'administrateur':
        sql += ' AND acteur=?'
        args.append(owner)
    if dossier:
        sql += ' AND dossier=?'
        args.append(dossier)
    out = []
    for r in desk.db.execute(sql + ' ORDER BY cree_le DESC LIMIT ?', args + [int(limite)]):
        out.append({'id': r['id'], 'quand': r['cree_le'], 'qui': r['acteur'], 'dossier': r['dossier'], 'finalite': _libelle_finalite(desk, r['finalite']),
                    'nature': NATURES.get(r['nature'], r['nature']), 'sources': [SOURCES.get(s, s) for s in json.loads(r['sources'] or '[]')],
                    'termes': _texte_termes(json.loads(r['termes'] or '{}')), 'etat': r['etat'], 'nombre': r['nombre']})
    return out


def elements_conservation(desk, limite):
    """Registre de conservation (``conservation56113``) : recherches plus anciennes que ``limite`` — identifiants, dates, dossier ; jamais le contenu."""
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='osint56121_journal'").fetchone():
        return []
    return [{'id': r['id'], 'cle': r['id'], 'date': r['cree_le'], 'dossier': r['dossier']}
            for r in desk.db.execute('SELECT id, dossier, cree_le FROM osint56121_journal WHERE cree_le<? ORDER BY cree_le LIMIT 500', (limite,))]


# ================================================================================================ pièce datée
def titre_piece(nature, termes, lu_le):
    return 'Recherches ouvertes — %s — %s — lue le %s' % (NATURES.get(nature, nature), _texte_termes(termes)[:80], str(lu_le)[:10])


def contenu_piece(desk, row, choisies):
    from .pi56121 import _date_fr
    termes = json.loads(row['termes'] or '{}')
    envois = json.loads(row['envoye'] or '[]')
    blocs = [(True, 14, titre_piece(row['nature'], termes, row['lu_le'])),
             (False, 9, 'Pièce établie par AxiorHub à partir de sources ouvertes lues le %s, pour le dossier %s. Finalité : %s. Recherche faite par %s.'
              % (_date_fr(row['lu_le']), row['dossier'], _libelle_finalite(desk, row['finalite']), row['acteur'])),
             (False, 9, AVERTISSEMENT), (True, 11, 'Termes envoyés')]
    for x in envois:
        blocs.append((False, 9, '%s (%s) : %s' % (x.get('nom', ''), x.get('hote', ''), x.get('envoi', ''))))
    blocs.append((True, 11, 'Résultats retenus (%d)' % len(choisies)))
    for p in choisies:
        lignes = ['%s — %s' % (p['source'], p['intitule'])] + list(p.get('details') or [])
        if p.get('date'):
            lignes.append('Date du fait selon la source : ' + str(p['date'])[:25])
        if p.get('lien'):
            lignes.append('Source : ' + p['lien'])
        lignes.append('Lu le : ' + _date_fr(p.get('lu_le') or row['lu_le']))
        blocs.append((False, 9, '\n'.join(lignes)))
    blocs.append((True, 10, 'Conclusion : à apprécier par l’avocat.'))
    return blocs


def rattacher(desk, owner, role, data):
    """Résultats choisis rangés dans le dossier de la recherche comme pièce datée (PDF neuf, jamais un fichier remplacé). Même demande deux fois :
    même pièce."""
    if role not in ('avocat', 'administrateur'):
        raise Stop('osint_role_insuffisant')
    row = _recherche(desk, owner, role, data.get('recherche'))
    mid = row['dossier']
    res = desk.db.execute('SELECT resultats FROM osint56121_resultats WHERE recherche=?', (row['id'],)).fetchone()
    pistes = json.loads(res['resultats'] if res else '[]')
    rangs = sorted({int(x) for x in (data.get('rangs') or []) if str(x).isdigit() and int(x) < len(pistes)})
    if not rangs:
        raise Stop('osint_rien_a_rattacher')
    cle = _sha(row['id'], mid, ','.join(map(str, rangs)))
    deja = desk.db.execute("SELECT * FROM osint56121_pieces WHERE cle=? AND etat='classee'", (cle,)).fetchone()
    if deja is not None:
        return {'ok': True, 'chemin': deja['chemin'], 'deja': True, 'message': 'Pièce déjà rangée dans le dossier : %s' % deja['chemin']}
    from .common import clean_path, load_matters, under
    from . import document_projects
    from .pieces56117 import pdf_texte
    from .pi56121 import _deposer, _nom_sur
    m = next((x for x in load_matters(desk.c) if str(x.get('id')) == mid), None)
    if m is None or not m.get('path'):
        raise Stop('osint_dossier_sans_documents')
    titre = titre_piece(row['nature'], json.loads(row['termes'] or '{}'), row['lu_le'])
    data_pdf = pdf_texte(contenu_piece(desk, row, [pistes[i] for i in rangs]), titre)
    dossier = clean_path('%s/%s' % (m['path'], DOSSIER_PIECES))
    if not under(dossier, m['path']):
        raise Stop('osint_dossier_sans_documents')
    client = document_projects._dav(desk)
    client.ensure_folder(dossier, m['path'])
    ident = 'op-' + uuid.uuid4().hex[:20]
    desk.db.execute('INSERT OR REPLACE INTO osint56121_pieces(id,cle,recherche,dossier,etat,nombre,cree_par,cree_le) VALUES(?,?,?,?,?,?,?,?)',
                    (ident, cle, row['id'], mid, 'en_cours', len(rangs), str(owner)[:120], _now()))
    desk.db.commit()
    try:
        chemin = _deposer(client, clean_path('%s/%s.pdf' % (dossier, _nom_sur(titre))), data_pdf)
    except Stop:
        desk.db.execute("UPDATE osint56121_pieces SET etat='echec' WHERE id=?", (ident,))
        desk.db.commit()
        raise
    sha = hashlib.sha256(data_pdf).hexdigest()
    desk.db.execute("UPDATE osint56121_pieces SET etat='classee', chemin=?, sha256=? WHERE id=?", (chemin, sha, ident))
    desk.db.commit()
    desk.audit('osint56121_piece', {'id': ident, 'recherche': row['id'], 'dossier': mid, 'nombre': len(rangs), 'sha256': sha})
    return {'ok': True, 'chemin': chemin, 'sha256': sha, 'deja': False, 'message': 'Pièce datée rangée dans le dossier : %s' % chemin}


# ================================================================================================ page
def _options_dossiers(desk, owner, role, choisi):
    from .pi56121 import _options_dossiers as _pi
    return _pi(desk, owner, role, choisi).replace('<option value="">Aucun dossier</option>', '<option value="">Choisir le dossier</option>', 1)


def etat(desk, owner, role):
    from .selection_sources5697 import local_strict
    reg = reglages(desk)
    voie, moteurs = _voie_web(desk)
    return {'local_strict': local_strict(desk), 'sources': reg['sources'], 'pseudonymes': reg['pseudonymes']['actif'], 'finalites': finalites(desk),
            'voie_web': voie, 'message': message('mode_local_strict') if local_strict(desk) else ''}


def _reglages_html(desk):
    reg = reglages(desk)
    cases = ''.join('<label class="os121-case"><input type="checkbox" name="sources" value="%s"%s> %s</label>' % (
        k, ' checked' if reg['sources'][k] else '', e(SOURCES[k])) for k in SOURCES_DEFAUT)
    ajoutees = ''.join('<li data-os121-finalite="%s">%s <button type="button" class="ax-btn ghost" data-os121="retirer" data-cle="%s">Retirer</button></li>' % (
        e(f['cle'], quote=True), e(f.get('libelle') or f['cle']), e(f['cle'], quote=True)) for f in reg['finalites_ajoutees'] if f.get('actif', True) is not False)
    p = reg['pseudonymes']
    etat_p = ('activée le %s (analyse d’impact %s du %s ; outil version %s)' % (p['le'][:10], p['aipd_reference'], p['aipd_date'], p['outil']['version'])
              if p['actif'] else 'désactivée')
    return ('<details class="os121-reglages" data-os121-reglages data-version="%(v)d"><summary>Réglages (administrateur)</summary>'
            '<form data-os121-form-sources><fieldset><legend>Sources ouvertes</legend>%(cases)s</fieldset>'
            '<p class="ax-muted">Certificats publics (crt.sh) : le service ne publie ni conditions d’utilisation ni documentation d’API (vérifié le 12 décembre 2026) '
            'et limite la charge ; site visé : le site voit l’adresse du cabinet. Toutes deux désactivées par défaut.</p>'
            '<button type="button" class="ax-btn" data-os121="sources">Enregistrer les sources</button></form>'
            '<form data-os121-form-finalite><fieldset><legend>Finalités ajoutées par l’administrateur</legend><ul>%(ajoutees)s</ul>'
            '<label class="os121-champ">Nouvelle finalité<input name="libelle" maxlength="80"></label>'
            '<button type="button" class="ax-btn" data-os121="ajouter">Ajouter la finalité</button></fieldset></form>'
            '<form data-os121-form-pseudo><fieldset><legend>Recherche de pseudonymes : %(etat_p)s</legend>'
            '<p class="ax-muted">Désactivée par défaut. Activation après une analyse d’impact. AxiorHub n’installe ni ne télécharge l’outil (par exemple Maigret, '
            'licence MIT) : il lance le fichier désigné dans un bac à sable, seulement si son empreinte est celle épinglée. L’outil interroge lui-même des sites publics. '
            'Résultats : des pistes à vérifier.</p>'
            '<div class="os121-ligne"><label class="os121-champ">Référence de l’analyse d’impact<input name="aipd_reference" maxlength="120"></label>'
            '<label class="os121-champ">Date de l’analyse<input name="aipd_date" type="date"></label></div>'
            '<div class="os121-ligne"><label class="os121-champ">Programme (chemin absolu)<input name="executable" maxlength="300"></label>'
            '<label class="os121-champ">Interpréteur (facultatif, chemin absolu)<input name="interpreteur" maxlength="300"></label></div>'
            '<div class="os121-ligne"><label class="os121-champ">Version épinglée<input name="version" maxlength="40"></label>'
            '<label class="os121-champ">Empreinte SHA-256 du programme<input name="sha256" maxlength="64" spellcheck="false"></label></div>'
            '<label class="os121-case"><input type="checkbox" name="aipd_confirme"> L’analyse d’impact a été menée et conclut que la recherche de pseudonymes peut être activée.</label>'
            '<div class="os121-actions"><button type="button" class="ax-btn" data-os121="pseudo-activer">Activer la recherche de pseudonymes</button>'
            '<button type="button" class="ax-btn ghost" data-os121="pseudo-desactiver">Désactiver</button></div></fieldset></form>'
            '<p class="os121-statut" role="status" aria-live="polite" data-os121-statut-reglages></p></details>') % {
        'v': reg['version'], 'cases': cases, 'ajoutees': ajoutees or '<li class="ax-muted">Aucune.</li>', 'etat_p': e(etat_p)}


def page_html(desk, prefix, args, owner, role):
    st = etat(desk, owner, role)
    choisi = ''
    if args.get('dossier'):
        try:
            choisi = _dossier_visible(desk, owner, role, args.get('dossier'))
        except Stop:
            choisi = ''
    droit = _droit(desk, choisi)
    fins = '<option value="">Choisir la finalité</option>' + ''.join('<option value="%s">%s</option>' % (e(f['cle'], quote=True), e(f['libelle'])) for f in st['finalites'])
    pseudo_ok = st['pseudonymes'] and role in ('avocat', 'administrateur')
    natures = ''.join('<option value="%s"%s>%s</option>' % (k, '' if (k != 'pseudonyme' or pseudo_ok) else ' disabled',
                                                          e(v + ('' if (k != 'pseudonyme' or pseudo_ok) else ' (désactivée)'))) for k, v in NATURES.items())

    def option(o):
        actif = st['sources'].get(o, False)
        return '<label class="os121-case"><input type="checkbox" name="options" value="%s"%s%s> %s%s</label>' % (
            o, ' checked' if actif and o in ('rdap', 'archives') else '', '' if actif else ' disabled', e(SOURCES[o]), '' if actif else ' — désactivée')
    bandeau = ('<p class="ax-alert os121-strict" role="status">%s</p>' % e(st['message'])) if st['local_strict'] else ''
    hist = journal(desk, owner, role, choisi, 10)
    hist_html = ''.join('<li data-os121-journal="%s"><span>%s</span> <span class="ax-muted">%s · %s · %s · %s · %s</span></li>' % (
        e(h['id'], quote=True), e(h['termes']), e(h['quand'][:16].replace('T', ' ')), e(h['qui']), e(h['dossier']), e(h['finalite']), e(', '.join(h['sources'])))
        for h in hist) or '<li class="ax-muted">Aucune recherche pour le moment.</li>'
    ranger = role in ('avocat', 'administrateur')
    return ('<section class="os121" data-os121 data-prefixe="%(api)s" data-ranger="%(ranger)s" aria-labelledby="os121-titre">'
            '<h1 id="os121-titre">Recherches ouvertes</h1>'
            '<p class="ax-muted"><span>Recherches en sources ouvertes et officielles, rattachées à un dossier, avec une finalité obligatoire et un journal.</span> '
            '<span>%(avert)s</span> <span>Aucune base de fuites ni source illicite ; rien ne part sans « Voir ce qui part » puis « Lancer la recherche ».</span></p>%(bandeau)s'
            '<form class="os121-form" data-os121-form novalidate autocomplete="off">'
            '<div class="os121-ligne"><label class="os121-champ">Dossier<select name="dossier" required data-os121-dossier>%(dossiers)s</select></label>'
            '<label class="os121-champ">Finalité<select name="finalite" required data-os121-finalite>%(fins)s</select></label>'
            '<label class="os121-champ">Recherche<select name="nature" data-os121-nature>%(natures)s</select></label></div>'
            '<fieldset data-os121-pour="entreprise"><legend>Entreprise et dirigeants</legend>'
            '<label class="os121-champ">%(champ_entreprise)s<input name="terme" maxlength="120" data-os121-terme></label>%(note_entreprise)s</fieldset>'
            '<fieldset data-os121-pour="domaine" hidden><legend>Domaine et site</legend>'
            '<label class="os121-champ">Nom de domaine<input name="domaine" maxlength="253" placeholder="exemple.fr" data-os121-domaine></label>'
            '<p class="os121-cases">%(opts)s</p></fieldset>'
            '<fieldset data-os121-pour="web" hidden><legend>Web</legend>'
            '<label class="os121-champ">Requête<input name="requete" maxlength="300"></label></fieldset>'
            '<fieldset data-os121-pour="archive" hidden><legend>Archives du web</legend><div class="os121-ligne">'
            '<label class="os121-champ">Adresse de la page<input name="url" maxlength="500" placeholder="https://exemple.fr/page"></label>'
            '<label class="os121-champ">Date à approcher (facultative)<input name="date" type="date"></label></div></fieldset>'
            '<fieldset data-os121-pour="pseudonyme" hidden><legend>Pseudonyme</legend>'
            '<label class="os121-champ">Pseudonyme<input name="pseudo" maxlength="40"></label>'
            '<p class="ax-muted">%(avert_pseudo)s</p></fieldset>'
            '<div class="os121-actions"><button class="ax-btn" type="button" data-os121="apercu">Voir ce qui part</button>'
            '<span class="os121-statut" role="status" aria-live="polite" data-os121-statut></span></div></form>'
            '<section class="os121-apercu" data-os121-apercu hidden aria-labelledby="os121-apercu-titre"><h2 id="os121-apercu-titre">Ce qui part</h2>'
            '<ul data-os121-envois></ul><p class="ax-muted" data-os121-note></p>'
            '<p class="os121-sensible" data-os121-sensible hidden><label><input type="checkbox" data-os121-confirmer> Ces termes contiennent une donnée du '
            'cabinet (nom d’un client ou d’une partie, référence) : je confirme expressément leur envoi pour la finalité choisie.</label></p>'
            '<button class="ax-btn ax-btn-primary" type="button" data-os121="lancer">Lancer la recherche</button></section>'
            '<section class="os121-resultats" data-os121-resultats hidden aria-labelledby="os121-res-titre"><h2 id="os121-res-titre">Pistes à vérifier</h2>'
            '<p class="os121-avert" data-os121-avert></p><div data-os121-erreurs></div><ol class="os121-liste" data-os121-liste></ol>'
            '<div class="os121-actions">%(ranger_btn)s<span class="os121-statut" role="status" aria-live="polite" data-os121-statut-res></span></div></section>'
            '<section class="os121-journal" aria-labelledby="os121-journal-titre"><h2 id="os121-journal-titre">Journal des recherches</h2>'
            '<p class="ax-muted">Qui, quand, dossier, finalité, sources et termes ; jamais les résultats. Durée de conservation : Paramètres › Données et conservation '
            '(aucune suppression automatique).</p><ul>%(hist)s</ul></section>%(reglages)s</section>') % {
        'api': e(PREFIXE, quote=True), 'ranger': '1' if ranger else '0', 'avert': e(AVERTISSEMENT), 'bandeau': bandeau,
        'dossiers': _options_dossiers(desk, owner, role, choisi), 'fins': fins, 'natures': natures, 'opts': ''.join(option(o) for o in OPTIONS_DOMAINE),
        'avert_pseudo': e(AVERT_PSEUDO), 'champ_entreprise': e(CHAMP_ENTREPRISE.get(droit, 'Nom de l’entreprise')),
        'note_entreprise': ('<p class="ax-muted" data-os121-registres="CA-QC">Registraire des entreprises du Québec (REQ) et Corporations Canada (fédéral) : '
                            'liens guidés vers la recherche officielle ; rien n’est envoyé.</p>') if droit == 'CA-QC' else '',
        'ranger_btn': ('<button class="ax-btn" type="button" data-os121="rattacher">Rattacher au dossier comme pièce datée</button>' if ranger else
                       '<p class="ax-muted">Le rattachement au dossier est réservé aux avocats et aux administrateurs.</p>'),
        'hist': hist_html, 'reglages': _reglages_html(desk) if role == 'administrateur' else ''}


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .shell501 import BUNDLE
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    try:
        corps = page_html(desk, prefix, args, owner, role)
    finally:
        desk.db.close()
    head = '<script defer src="%s/static/v56121-osint.js"></script>' % e(prefix, quote=True)
    if 'v56121-osint.css' not in BUNDLE:   # tant que la feuille n'est pas réunie (raccord BUNDLE), elle est servie à part
        head += '<link rel="stylesheet" href="%s/static/v56121-osint.css">' % e(prefix, quote=True)
    out = page_out(shell('Recherches ouvertes', corps, prefix, auth['csrf'], PAGE, head=head))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out


# ================================================================================================ routes
LECTURES = ('etat', 'journal')
ECRITURES = ('apercu', 'rechercher', 'rattacher', 'reglages')
ROLES = ('administrateur', 'avocat', 'assistant')


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action in LECTURES
    if method != 'POST' or action not in ECRITURES:
        return False
    if action == 'reglages':
        return role == 'administrateur'
    return role in ('avocat', 'administrateur') if action == 'rattacher' else True


def api(env, desk, auth, prefix, name, args, method):
    """``/api440/m56121/osint/<action>`` : ``etat``, ``journal`` (GET, trois rôles) ; ``apercu``, ``rechercher`` (POST, trois rôles ; pseudonymes :
    avocat et administrateur) ; ``rattacher`` (POST, avocat et administrateur) ; ``reglages`` (POST, administrateur). CSRF, no-store, refus lisibles."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in LECTURES + ECRITURES:
            raise Stop('osint_introuvable')
        if not allowed(role, method, name):
            raise Stop('osint_role_insuffisant')
        if method in ('GET', 'HEAD'):
            if action == 'etat':
                return out(etat(desk, owner, role))
            dossier = ''
            if args.get('dossier'):
                dossier = _dossier_visible(desk, owner, role, args.get('dossier'))
            return out({'recherches': journal(desk, owner, role, dossier)})
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 16000:
            raise Stop('osint_requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        data = data if isinstance(data, dict) else {}
        fn = {'apercu': apercu, 'rechercher': rechercher, 'rattacher': rattacher, 'reglages': enregistrer_reglages}[action]
        return out(fn(desk, owner, role, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'osint_role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'osint_pseudonymes_role': '403 Forbidden',
                  'osint_introuvable': '404 Not Found', 'introuvable': '404 Not Found', 'osint_recherche_introuvable': '404 Not Found',
                  'osint_requete_trop_longue': '413 Payload Too Large', 'mode_local_strict': '409 Conflict', 'osint_apercu_requis': '409 Conflict',
                  'osint_donnee_dossier_a_confirmer': '409 Conflict', 'version_en_conflit': '409 Conflict'}.get(code, '422 Unprocessable Entity')
        return out({'error': code, 'message': message(code)}, statut)
