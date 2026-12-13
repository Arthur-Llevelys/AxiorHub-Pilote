"""5.6.121 (lot PI) : marques, dessins et modèles (INPI, EUIPO) et brevets (OEB) recherchés depuis AxiorHub.

Décision de l'avocat (cahier 5.6.121, § 6, point 4) : INPI et EUIPO pour les marques, dessins et modèles, ET brevets de l'OEB dès cette
version. Les serveurs MCP libres repérés (§ 6.1) n'ont servi que d'idées : aucun de leurs codes n'est repris, rien n'en est installé ni
exécuté. Ce module est un client minimal, écrit ici, des API OFFICIELLES ; documentations publiques relues le 2026-12-12 (lecture seule) :

- **INPI — API PI (« Diffusion PI »)** : documentation technique « Utilisation des API PI » v1.0 (inpi.fr). Compte data.inpi.fr, puis accès
  « APIs PI » demandé dans l'espace client et compte technique activé sur ``api-gateway.inpi.fr`` (identifiant et mot de passe). Session :
  jeton XSRF lu par ``GET /services/uaa/api/authenticate`` (témoin ``XSRF-TOKEN``), puis ``POST /auth/login`` (JSON ``username``,
  ``password``) qui pose les témoins ``access_token`` et ``refresh_token`` ; chaque appel les renvoie (témoins et en-tête ``X-XSRF-TOKEN``).
  Recherche : ``POST /services/apidiffusion/api/marques/search`` et ``…/modeles/search`` (``collections``, ``query`` en syntaxe INPI :
  ``[Mark_Exp=…] ET [ClassNumber=(9 OU 42)]``, ``position``, ``size``). Réponse JSON : forme non publiée, lue de façon tolérante (« à qualifier »
  sur une vraie réponse du compte du cabinet).
- **EUIPO — Trademark search 1.1.0 et Design search 1.1.0** (dev.euipo.europa.eu) : application enregistrée sur le portail (identifiant et
  secret client, souscription aux deux API) ; jeton OAuth2 « client_credentials » (portée ``uid``) ; bac à sable
  (``auth-sandbox`` / ``api-sandbox``) et production (``euipo.europa.eu/cas-server-webapp`` / ``api.euipo.europa.eu``) ; en-têtes
  ``Authorization: Bearer`` et ``X-IBM-Client-Id``. Requêtes RSQL (``wordMarkSpecification.verbalElement==…``, ``niceClasses=in=(…)``,
  ``applicants.name==…``, ``locarnoClasses=in=(…)``) ; 429 en cas de limite (``Retry-After``).
- **OEB — Open Patent Services 3.2** (developers.epo.org) : clé et secret du compte, jeton par ``POST /3.2/auth/accesstoken`` (Basic) ;
  recherche ``/rest-services/published-data/search/biblio`` (CQL : ``pn=``, ``ta all``, ``pa=``), données bibliographiques, statut légal
  (``/legal``) et famille (``/family``) ; quota hebdomadaire (refus 403 ou 429). Une recherche sans résultat répond 404 : c'est une liste vide.

Règles (consignes du lot) :
- **Désactivé tant que l'administrateur ne l'a pas réglé** : un office n'est interrogé que si sa connexion du cabinet existe (Paramètres ›
  Connexions API, famille « Propriété industrielle »), avec la capacité cochée ; identifiants saisis là et rangés au coffre (jamais dans le
  code, les tests, la documentation, un journal ni une erreur).
- **Chaque sortie réseau** : refusée d'avance en mode local strict (aucune tentative) ; prestataire inscrit au registre (non admis tant que le
  cabinet ne l'a pas qualifié) ; ``data_policy5689.exiger`` au plus près de l'appel ; journal des envois (``sorties56113``, par la passerelle
  de ``common.HTTP``) et, dans une mission, journal des échanges (``echanges56118``, même passerelle) ; journal propre des recherches.
- **Ce qui part** : seulement les termes de la recherche (signe, classes, titulaire public, numéro, mots-clés), montrés AVANT l'envoi
  (« Voir ce qui part », empreinte exigée par « Lancer la recherche ») ; un terme qui ressemble à une donnée du cabinet (nom d'un client,
  référence de dossier) demande une confirmation expresse ; jamais le texte d'un dossier.
- **Pistes à vérifier** : chaque résultat porte son lien officiel et sa date de lecture ; aucune conclusion (disponibilité d'une marque,
  contrefaçon) n'est écrite comme un fait — elle appartient à l'avocat.
- **Usages** : antériorités d'une marque (signe + classes de Nice ; INPI, EUIPO) ; dessins et modèles (titulaire, classe de Locarno) ;
  brevets (numéro, mots-clés, déposant ; OEB) ; suivi d'un titre (statut, date de fin de protection lue sur le registre, inscrite à l'agenda
  du dossier APRÈS accord) ; rattachement d'un résultat au dossier comme pièce datée (PDF neuf, jamais un fichier remplacé), nommé
  « Recherche d'antériorités … » pour que le modèle de mission « Marque : dépôt et défense » le range parmi les rapports de recherche.

5.6.121 (lot QC) : l'OPIC (Office de la propriété intellectuelle du Canada, office fédéral : marques de commerce, brevets, dessins industriels,
droits d'auteur) est proposé en LIENS GUIDÉS seulement (``pistes_guidees`` ; aucune API, aucun appel) ; il vient en premier pour un dossier
(sinon un cabinet) de droit québécois et canadien ; l'INPI ne vient en premier que pour le droit français ; ordre neutre pour un autre droit.

Limites : aucun appel réel pendant le développement (faux serveurs locaux dans les essais) ; formes des réponses INPI et liens publics des
fiches à qualifier sur le premier essai réel avec les comptes du cabinet. Recherche d'image (similarité de logos) : non proposée.
"""
from datetime import datetime, timedelta, timezone
import base64
import hashlib
from html import escape as e
import json
import re
import threading
import time
from urllib.parse import quote, urlencode
import uuid

from .adaptateurs5652 import Adapter
from .common import Stop

PREFIXE = 'm56121/pi/'
PAGE = '/propriete-industrielle'
FAMILLE = ('propriete_industrielle', 'Propriété industrielle (marques, dessins et modèles, brevets)')
P_INPI, P_EUIPO, P_OEB = 'pi_inpi', 'pi_euipo', 'pi_oeb'
OFFICES = {P_INPI: 'INPI', P_EUIPO: 'EUIPO', P_OEB: 'OEB'}
INPI = 'https://api-gateway.inpi.fr'
EUIPO_API = {'test': 'https://api-sandbox.euipo.europa.eu', 'production': 'https://api.euipo.europa.eu'}
EUIPO_JETON = {'test': 'https://auth-sandbox.euipo.europa.eu/oidc/accessToken', 'production': 'https://euipo.europa.eu/cas-server-webapp/oidc/accessToken'}
OEB = 'https://ops.epo.org/3.2'
HOTES = {P_INPI: 'api-gateway.inpi.fr', P_EUIPO: 'api.euipo.europa.eu', P_OEB: 'ops.epo.org'}
PRESTATAIRES = {P_INPI: 'INPI — API de la propriété industrielle (marques, dessins et modèles)',
                P_EUIPO: 'EUIPO — API de recherche des marques et des dessins ou modèles de l’Union',
                P_OEB: 'OEB — Open Patent Services (brevets)'}
FINALITE = 'recherche_propriete_industrielle'
CAP_MARQUES, CAP_DESSINS, CAP_BREVETS, CAP_TITRE = 'marques.rechercher', 'dessins.rechercher', 'brevets.rechercher', 'titres.suivre'
NATURES = {'marque': 'Antériorités d’une marque', 'dessin': 'Dessins et modèles', 'brevet': 'Brevets', 'titre': 'Suivi d’un titre'}
CAPACITE = {'marque': CAP_MARQUES, 'dessin': CAP_DESSINS, 'brevet': CAP_BREVETS, 'titre': CAP_TITRE}
OFFICES_NATURE = {'marque': (P_INPI, P_EUIPO), 'dessin': (P_INPI, P_EUIPO), 'brevet': (P_OEB,), 'titre': (P_INPI, P_EUIPO, P_OEB)}
MODES_SIGNE = {'exact': 'Signe identique', 'commence': 'Commence par', 'contient': 'Contient'}
MAX_RESULTATS = 20
MAX_REPONSE = 4_000_000
DUREE_SESSION = 600          # secondes : session INPI et jetons gardés en mémoire seulement, jamais écrits
AVERTISSEMENT = ('Pistes à vérifier sur le registre officiel de chaque office (lien et date de lecture indiqués). Aucune conclusion sur la '
                 'disponibilité d’une marque ni sur une contrefaçon : elle appartient à l’avocat.')
SANS_CONCLUSION = 'Conclusion : à apprécier par l’avocat.'
# 5.6.121 (lot QC) : Office de la propriété intellectuelle du Canada (OPIC), office fédéral — marques de commerce, brevets, dessins industriels et
# droits d'auteur. LIENS GUIDÉS seulement (aucune API, aucun appel réseau) : adresses relevées le 2026-12-12 sur la page officielle « Faites une
# recherche dans les bases de données sur la propriété intellectuelle » de l'OPIC. Pour un dossier (sinon un cabinet) de droit québécois et
# canadien, l'OPIC vient en premier ; l'INPI ne vient en premier que pour le droit français.
OPIC = 'OPIC — Office de la propriété intellectuelle du Canada'
OPIC_ACCUEIL = 'https://ised-isde.canada.ca/site/office-propriete-intellectuelle-canada/fr/faites-recherche-dans-bases-donnees-propriete-intellectuelle'
OPIC_LIENS = (('marque', 'Marques de commerce canadiennes', 'https://www.ic.gc.ca/app/opic-cipo/trdmrks/srch/accueil?lang=fra'),
              ('brevet', 'Brevets canadiens', 'https://www.ic.gc.ca/opic-cipo/cpd/fra/recherche/simple.html'),
              ('dessin', 'Dessins industriels canadiens', 'https://www.ic.gc.ca/app/opic-cipo/id/bscSrch.do?lang=fra'),
              ('droit_auteur', 'Droits d’auteur enregistrés au Canada', 'https://www.ic.gc.ca/app/opic-cipo/cpyrghts/dsplySrch.do?lang=fra'))
OPIC_NOTE = ('Liens guidés : ouvrez la recherche officielle de l’OPIC vous-même (nouvel onglet). AxiorHub n’interroge pas l’OPIC et n’envoie '
             'aucun terme ; reportez ce que vous constatez, avec la date de lecture.')
DOSSIER_PIECES = 'Propriété industrielle'
STATUTS = {'REGISTERED': 'Enregistrée', 'APPLICATION_PUBLISHED': 'Demande publiée', 'APPLICATION_RECEIVED': 'Demande reçue', 'EXPIRED': 'Expirée',
           'CANCELLED': 'Annulée', 'SURRENDERED': 'Renoncée', 'WITHDRAWN': 'Retirée', 'REFUSED': 'Refusée', 'OPPOSITION_PENDING': 'Opposition en cours',
           'REGISTERED_AND_FULLY_PUBLISHED': 'Enregistré et publié', 'APPEALED': 'Recours en cours'}
MESSAGES = {
    'mode_local_strict': 'Mode local strict : aucune recherche n’est envoyée aux offices (INPI, EUIPO, OEB).',
    'inpi_non_regle': 'INPI non réglé : l’administrateur saisit le compte technique des API PI dans Paramètres › Connexions API › Propriété industrielle.',
    'euipo_non_regle': 'EUIPO non réglé : l’administrateur saisit l’identifiant et le secret de l’application dans Paramètres › Connexions API › Propriété industrielle.',
    'oeb_non_regle': 'OEB non réglé : l’administrateur saisit la clé et le secret d’Open Patent Services dans Paramètres › Connexions API › Propriété industrielle.',
    'inpi_identifiants_absents': 'Aucun identifiant INPI n’est enregistré : saisissez l’identifiant et le mot de passe du compte technique dans Paramètres › Connexions API.',
    'euipo_identifiants_absents': 'Aucun identifiant EUIPO n’est enregistré : saisissez l’identifiant et le secret de l’application dans Paramètres › Connexions API.',
    'oeb_cle_absente': 'Aucune clé OEB n’est enregistrée : saisissez la clé et le secret d’Open Patent Services dans Paramètres › Connexions API.',
    'inpi_identifiants_refuses': 'L’INPI refuse les identifiants du compte technique : vérifiez-les dans Paramètres › Connexions API.',
    'euipo_identifiants_refuses': 'L’EUIPO refuse les identifiants de l’application (ou la souscription à l’API manque) : vérifiez-les sur le portail des développeurs de l’EUIPO.',
    'oeb_identifiants_refuses': 'L’OEB refuse la clé ou le secret d’Open Patent Services : vérifiez-les dans Paramètres › Connexions API.',
    'oeb_refus_ou_quota': 'L’OEB refuse la demande : quota hebdomadaire atteint ou accès non autorisé. Réessayez plus tard ; rien n’est relancé d’office.',
    'pi_quota_atteint': 'Quota de l’office atteint : réessayez plus tard. Rien n’est relancé d’office.',
    'pi_requete_refusee': 'L’office refuse la demande telle qu’elle est formulée : simplifiez les termes et relancez.',
    'pi_office_indisponible': 'L’office ne répond pas correctement pour le moment : réessayez plus tard.',
    'pi_office_injoignable': 'L’office est injoignable (délai dépassé ou réseau coupé) : réessayez plus tard.',
    'pi_reponse_inattendue': 'Réponse de l’office dans une forme inattendue : rien n’est repris.',
    'pi_titre_introuvable': 'Ce numéro n’est pas trouvé dans le registre de l’office.',
    'pi_signe_requis': 'Indiquez le signe recherché (2 à 120 caractères).',
    'pi_classes_invalides': 'Classes de Nice invalides : des nombres de 1 à 45, séparés par des virgules.',
    'pi_locarno_invalide': 'Classe de Locarno invalide : par exemple 14 ou 14.04.',
    'pi_titulaire_ou_classe_requis': 'Indiquez un titulaire ou une classe de Locarno.',
    'pi_brevet_critere_requis': 'Indiquez un numéro de publication, des mots-clés ou un déposant.',
    'pi_numero_invalide': 'Numéro invalide pour cet office.',
    'pi_terme_invalide': 'Terme trop long ou caractères non admis.',
    'pi_office_requis': 'Choisissez au moins un office.',
    'pi_nature_inconnue': 'Type de recherche inconnu.',
    'pi_apercu_requis': 'Affichez d’abord « Voir ce qui part » : la recherche n’est lancée que sur ce qui a été montré.',
    'pi_donnee_dossier_a_confirmer': 'Ces termes ressemblent à une donnée du cabinet (nom d’un client, référence d’un dossier) : confirmez expressément l’envoi, ou changez les termes.',
    'pi_recherche_introuvable': 'Recherche introuvable.',
    'pi_rien_a_rattacher': 'Choisissez au moins un résultat à rattacher.',
    'pi_dossier_requis': 'Choisissez le dossier auquel rattacher la pièce.',
    'pi_dossier_sans_dossier_documents': 'Ce dossier n’a pas d’emplacement de documents : la pièce ne peut pas y être rangée.',
    'pi_echeance_sans_date': 'Aucune date de fin de protection n’est lue sur le registre pour ce titre : rien à inscrire.',
    'pi_accord_requis': 'Confirmez l’inscription à l’agenda du dossier.',
    'pi_role_insuffisant': 'Cette action est réservée aux avocats et aux administrateurs.',
    'pi_introuvable': 'Adresse inconnue.',
    'pi_requete_trop_longue': 'Demande trop longue.',
    'prestataire_non_admis': 'Cet office n’est pas admis au registre des prestataires du cabinet : l’administrateur le qualifie dans Paramètres › Données et conservation.',
}

F = lambda name, label, secret=False, required=True, help='': {'name': name, 'label': label, 'secret': secret, 'required': required, 'help': help}
_CAPS = lambda *cs: {c: ({CAP_MARQUES: 'Rechercher des marques', CAP_DESSINS: 'Rechercher des dessins et modèles', CAP_BREVETS: 'Rechercher des brevets',
                          CAP_TITRE: 'Suivre un titre (statut, dates lues sur le registre)'}[c], 'lecture', None) for c in cs}
SPECS = {
    P_INPI: {'label': 'INPI — Marques, dessins et modèles (API PI)', 'family': FAMILLE[0], 'sans_bac_a_sable': True,
             'auth': 'Compte technique des « APIs PI » de l’INPI (identifiant et mot de passe créés sur api-gateway.inpi.fr après la demande d’accès sur data.inpi.fr)',
             'access': 'https://data.inpi.fr/', 'docs': 'https://data.inpi.fr/content/editorial/apis_pi', 'access_label': 'Demander l’accès sur data.inpi.fr',
             'docs_label': 'Documentation des API PI',
             'fields': [F('identifiant', 'Identifiant du compte technique', True), F('mot_de_passe', 'Mot de passe du compte technique', True)],
             'caps': _CAPS(CAP_MARQUES, CAP_DESSINS, CAP_TITRE),
             'usage': 'Antériorités de marques françaises, de l’Union et internationales ; dessins et modèles français et internationaux ; suivi d’une marque.',
             'note': 'Données publiques de l’INPI. Seuls les termes de la recherche partent ; les résultats sont des pistes à vérifier.',
             'etapes': ('Créer un compte sur data.inpi.fr, puis demander l’accès « APIs PI » (marques, dessins et modèles) dans « Mon espace client ».',
                        'Activer le compte technique reçu par courriel (mot de passe choisi sur api-gateway.inpi.fr).',
                        'Saisir ci-dessous l’identifiant et le mot de passe de ce compte technique, cocher les capacités, puis « Tester ».')},
    P_EUIPO: {'label': 'EUIPO — Marques et dessins ou modèles de l’Union', 'family': FAMILLE[0],
              'auth': 'Application du portail des développeurs de l’EUIPO (identifiant et secret client, OAuth2 « client_credentials ») ; bac à sable puis production',
              'access': 'https://dev.euipo.europa.eu/', 'docs': 'https://dev.euipo.europa.eu/product/trademark-search_110/api/trademark-search',
              'access_label': 'Ouvrir le portail des développeurs', 'docs_label': 'Documentation de l’API',
              'fields': [F('client_id', 'Identifiant de l’application (client)', True), F('client_secret', 'Secret de l’application', True)],
              'caps': _CAPS(CAP_MARQUES, CAP_DESSINS, CAP_TITRE),
              'usage': 'Antériorités de marques de l’Union ; dessins ou modèles de l’Union ; suivi d’une marque de l’Union.',
              'note': 'Le bac à sable contient des données figées et des lignes d’essai : les vraies recherches se font en production.',
              'etapes': ('S’inscrire sur dev.euipo.europa.eu (et dev-sandbox pour le bac à sable), créer une application.',
                         'Souscrire aux API « Trademark search » et « Design search ».',
                         'Saisir l’identifiant et le secret de l’application, choisir l’environnement, cocher les capacités, puis « Tester ».')},
    P_OEB: {'label': 'OEB — Brevets (Open Patent Services)', 'family': FAMILLE[0], 'sans_bac_a_sable': True,
            'auth': 'Clé et secret d’Open Patent Services (compte gratuit sur developers.epo.org, quota hebdomadaire)',
            'access': 'https://developers.epo.org/', 'docs': 'https://www.epo.org/en/searching-for-patents/data/web-services/ops',
            'access_label': 'Ouvrir le portail des développeurs de l’OEB', 'docs_label': 'Documentation d’OPS',
            'fields': [F('cle', 'Clé (consumer key)', True), F('secret', 'Secret (consumer secret)', True)],
            'caps': _CAPS(CAP_BREVETS, CAP_TITRE),
            'usage': 'Brevets européens et mondiaux : recherche par numéro, mots-clés ou déposant ; statut légal et famille d’un brevet.',
            'note': 'Quota hebdomadaire du compte : une recherche lit au plus vingt résultats. Les annuités sont à vérifier sur le registre de l’office.',
            'etapes': ('Créer un compte sur developers.epo.org et une application « OPS ».', 'Copier la clé et le secret de l’application ci-dessous.',
                       'Cocher les capacités, puis « Tester ».')},
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS pi56121_recherches(id TEXT PRIMARY KEY, nature TEXT NOT NULL, offices TEXT NOT NULL DEFAULT '[]', termes TEXT NOT NULL DEFAULT '{}',
  envoye TEXT NOT NULL DEFAULT '[]', dossier TEXT NOT NULL DEFAULT '', acteur TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, resultats TEXT NOT NULL DEFAULT '[]',
  erreurs TEXT NOT NULL DEFAULT '[]', confirme INTEGER NOT NULL DEFAULT 0, cree_le TEXT NOT NULL, lu_le TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS pi56121_recherches_acteur ON pi56121_recherches(acteur, cree_le);
CREATE TABLE IF NOT EXISTS pi56121_pieces(id TEXT PRIMARY KEY, cle TEXT NOT NULL UNIQUE, recherche TEXT NOT NULL, dossier TEXT NOT NULL, chemin TEXT NOT NULL DEFAULT '',
  sha256 TEXT NOT NULL DEFAULT '', nombre INTEGER NOT NULL DEFAULT 0, etat TEXT NOT NULL, cree_par TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pi56121_echeances(id TEXT PRIMARY KEY, cle TEXT NOT NULL UNIQUE, recherche TEXT NOT NULL, dossier TEXT NOT NULL, office TEXT NOT NULL,
  numero TEXT NOT NULL, date TEXT NOT NULL, evenement TEXT NOT NULL DEFAULT '', cree_par TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL);
'''
# export de réversibilité (``export5688.MODULES_DECLARANTS``) : recherches, pièces et échéances suivent leur dossier (aucun secret)
EXPORT = (('dossiers', 'recherches_propriete_industrielle', 'pi56121_recherches', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'pieces_propriete_industrielle', 'pi56121_pieces', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'echeances_propriete_industrielle', 'pi56121_echeances', 'desk.sqlite3', 'dossier'))
_PRET = set()
_MEMOIRE = {}                # jetons et sessions en mémoire seulement (clé : empreinte des identifiants) ; borné
_VERROU = threading.Lock()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(*parts):
    return hashlib.sha256('\x1f'.join(str(p) for p in parts).encode('utf-8')).hexdigest()


def ensure_schema(desk):
    """Tables créées une fois par connexion à la base (clé : dossier d'état et ``id(desk.db)``) ; ensemble borné."""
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
    from .erreurs5634 import explain
    return explain(code)


# ================================================================================================ termes de la recherche (validés ici)
_INTERDITS = re.compile(r'[\x00-\x1f\x7f\[\]{}()<>=;"\\*?|~^`]')


def terme(valeur, maximum=120, minimum=0, code='pi_terme_invalide'):
    """Texte libre réduit à ce qui part : espaces normalisés, aucun caractère de syntaxe des offices (crochets, parenthèses, guillemets,
    jokers, opérateurs), longueur bornée."""
    v = re.sub(r'\s+', ' ', str(valeur or '')).strip()
    v = _INTERDITS.sub(' ', v)
    v = re.sub(r'\s+', ' ', v).strip()
    if len(v) > maximum or (minimum and len(v) < minimum):
        raise Stop(code)
    return v


def classes_nice(valeur):
    brut = valeur if isinstance(valeur, (list, tuple)) else re.split(r'[\s,;]+', str(valeur or '').strip())
    out = []
    for x in brut:
        x = str(x).strip()
        if not x:
            continue
        if not re.fullmatch(r'\d{1,2}', x) or not 1 <= int(x) <= 45:
            raise Stop('pi_classes_invalides')
        if int(x) not in out:
            out.append(int(x))
    return sorted(out)


def classe_locarno(valeur):
    v = str(valeur or '').strip()
    if not v:
        return ''
    m = re.fullmatch(r'(\d{1,2})(?:[.\-]?(\d{2}))?', v)
    if not m or not 1 <= int(m.group(1)) <= 32:
        raise Stop('pi_locarno_invalide')
    return '%02d' % int(m.group(1)) + ('.' + m.group(2) if m.group(2) else '')


def numero_marque(office, valeur):
    v = re.sub(r'[\s.\-/]', '', str(valeur or '')).upper()
    if office == P_EUIPO:
        if re.fullmatch(r'W\d{8}[A-Z]?', v):
            return v
        v = v[2:] if v.startswith('EU') else v
        if re.fullmatch(r'\d{1,9}', v):
            return v.zfill(9)
        raise Stop('pi_numero_invalide')
    m = re.fullmatch(r'(FR|EU|WO)?(\d{5,10})', v)
    if not m:
        raise Stop('pi_numero_invalide')
    return (m.group(1) or 'FR') + m.group(2)


def numero_brevet(valeur):
    """« EP 1 000 000 A1 » → ``('EP1000000', 'A1')`` (format epodoc, code de nature facultatif)."""
    v = re.sub(r'[\s.\-/,]', '', str(valeur or '')).upper()
    m = re.fullmatch(r'([A-Z]{2})(\d{4,12})([A-Z]\d?)?', v)
    if not m:
        raise Stop('pi_numero_invalide')
    return m.group(1) + m.group(2), m.group(3) or ''


# ================================================================================================ requêtes de chaque office (texte qui part)
def _neutre_inpi(texte):
    """Les opérateurs de la syntaxe INPI (ET, OU, SAUF) écrits dans un terme deviennent des mots ordinaires (minuscules)."""
    return re.sub(r'\b(ET|OU|SAUF)\b', lambda m: m.group(1).lower(), str(texte or ''))


def requete_inpi_marques(signe, classes, mode='exact'):
    signe = _neutre_inpi(signe)
    if mode == 'contient':
        q = '[NGram_Mark=%s]' % signe
    elif mode == 'commence':
        q = '[Mark_Exp=%s*]' % signe
    else:
        q = '[Mark_Exp=%s]' % signe
    if classes:
        q += ' ET [ClassNumber=(%s)]' % ' OU '.join(str(c) for c in classes)
    return q


def requete_inpi_dessins(titulaire, locarno):
    titulaire = _neutre_inpi(titulaire)
    parts = []
    if titulaire:
        parts.append('[(DEPOSANT OU DEPOTIT)=(%s)]' % titulaire)
    if locarno:
        parts.append('[ClassNumber=%s]' % locarno.replace('.', ''))
    return ' ET '.join(parts)


def _rsql(valeur):
    return '"%s"' % str(valeur).replace('\\', '\\\\').replace('"', '\\"')


def requete_euipo_marques(signe, classes, mode='exact'):
    motif = {'contient': '*%s*', 'commence': '%s*'}.get(mode, '%s') % signe
    q = 'wordMarkSpecification.verbalElement==%s' % _rsql(motif)
    if classes:
        q += ' and niceClasses=in=(%s)' % ','.join(str(c) for c in classes)
    return q


def requete_euipo_dessins(titulaire, locarno):
    parts = []
    if titulaire:
        parts.append('applicants.name==%s' % _rsql('*%s*' % titulaire))
    if locarno:
        parts.append('locarnoClasses=in=(%s)' % locarno)
    return ' and '.join(parts)


def requete_oeb(numero='', mots='', deposant=''):
    parts = []
    if numero:
        parts.append('pn=%s' % numero)
    if mots:
        parts.append('ta all "%s"' % mots)
    if deposant:
        parts.append('pa="%s"' % deposant)
    return ' and '.join(parts)


# ================================================================================================ lecture tolérante des réponses
def _t(x):
    """Texte d'une valeur JSON d'office : ``{'$': …}`` (OPS), liste (premier élément lisible), nombre ou texte ; jamais un objet brut."""
    if isinstance(x, dict):
        for k in ('$', 'value', 'name', 'text'):
            if k in x:
                return _t(x[k])
        return ''
    if isinstance(x, list):
        for y in x:
            t = _t(y)
            if t:
                return t
        return ''
    if x is None or isinstance(x, bool):
        return ''
    return re.sub(r'\s+', ' ', str(x)).strip()[:400]


def _liste(x):
    return x if isinstance(x, list) else ([x] if isinstance(x, dict) else [])


def date_iso(valeur):
    v = _t(valeur)
    m = re.match(r'^(\d{4})-?(\d{2})-?(\d{2})', v)
    if not m:
        return ''
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date().isoformat()
    except ValueError:
        return ''


def _lien_inpi(collection_numero, genre='marques'):
    return 'https://data.inpi.fr/%s/%s' % (genre, quote(collection_numero, safe=''))


def lien_euipo(numero, genre='trademarks'):
    return 'https://euipo.europa.eu/eSearch/#details/%s/%s' % (genre, quote(numero, safe='-'))


def lien_oeb(numero_epodoc, nature=''):
    return 'https://worldwide.espacenet.com/patent/search?q=' + quote('pn=' + numero_epodoc + nature, safe='')


def _inpi_resultats(obj):
    if isinstance(obj, list):
        return obj, len(obj)
    if not isinstance(obj, dict):
        return None, 0
    total = obj.get('metadata', {}).get('count') if isinstance(obj.get('metadata'), dict) else obj.get('total') or obj.get('count')
    for k in ('results', 'result', 'documents', 'hits', 'items'):
        v = obj.get(k)
        if isinstance(v, dict):
            for k2 in ('results', 'hits', 'documents', 'items'):
                if isinstance(v.get(k2), list):
                    return v[k2], total if isinstance(total, int) else len(v[k2])
        if isinstance(v, list):
            return v, total if isinstance(total, int) else len(v)
    return None, 0


def _inpi_champs(item):
    out = {}
    if not isinstance(item, dict):
        return out
    champs = item.get('fields')
    if isinstance(champs, list):
        for f in champs:
            if isinstance(f, dict) and 'name' in f:
                out[str(f['name'])] = f.get('value', f.get('values'))
    elif isinstance(champs, dict):
        out.update(champs)
    for k, v in item.items():
        if k != 'fields':
            out.setdefault(k, v)
    return out


def _classes(valeur):
    vals = valeur if isinstance(valeur, list) else re.split(r'[\s,;]+', _t(valeur))
    return [str(_t(x)) for x in vals if _t(x)][:45]


def _piste(office, genre, numero, intitule, lien, lu_le, **extra):
    p = {'office': OFFICES[office], 'source': office, 'type': genre, 'numero': str(numero)[:40], 'intitule': str(intitule or '')[:300], 'lien': lien,
         'lu_le': lu_le, 'classes': [], 'titulaire': '', 'statut': '', 'depot': '', 'enregistrement': '', 'expiration': '', 'evenements': [], 'famille': []}
    p.update({k: v for k, v in extra.items() if v not in (None, '')})
    return p


# ================================================================================================ adaptateurs (hôtes fixés, secrets au dernier moment)
def _code_http(ex):
    return str(ex).split(':')[0]


def _jeton_memoire(cle):
    with _VERROU:
        v = _MEMOIRE.get(cle)
        if v and v[1] > time.monotonic():
            return v[0]
        _MEMOIRE.pop(cle, None)
        return None


def _garder(cle, valeur, duree):
    with _VERROU:
        if len(_MEMOIRE) > 64:
            _MEMOIRE.clear()
        _MEMOIRE[cle] = (valeur, time.monotonic() + max(30, duree - 30))


def oublier_jetons():
    with _VERROU:
        _MEMOIRE.clear()


class _Office(Adapter):
    """Base commune : garde de sortie (local strict, registre, politique) avant tout réseau ; erreurs réduites à un code lisible."""
    version = '1'
    absent = 'pi_identifiants_absents'
    refuse = 'pi_identifiants_refuses'

    def __init__(self, ctx, desk=None):
        super().__init__(ctx)
        self.desk = desk
        self.acteur, self.role, self.dossiers, self.requete = 'cabinet', '', (), ''
        self.gardee = False

    def garde(self, finalite=FINALITE):
        """Refus AVANT toute tentative : mode local strict, puis politique des données (prestataire inscrit au registre)."""
        if self.desk is None:
            raise Stop('pi_office_indisponible')
        from .selection_sources5697 import local_strict
        if local_strict(self.desk):
            raise Stop('mode_local_strict')
        inscrire_prestataires(self.desk)
        from .data_policy5689 import exiger
        exiger(self.desk.c, 'outil_mcp', self.provider, finalite=finalite, requete=self.requete, acteur=self.acteur, role=self.role,
               dossiers=tuple(x for x in self.dossiers if x))
        self.gardee = True

    def _secret(self, nom):
        v = self.ctx.optional_secret(nom)
        if not v or re.search(r'[\x00-\x1f]', v):
            raise Stop(self.absent)
        return v

    def _http(self, methode, url, corps=None, entetes=None):
        if not self.gardee:
            self.garde()
        try:
            client = self.ctx.http(url)
            brut = client.request(methode, url, corps, entetes or {}, MAX_REPONSE)
            return brut, client
        except Stop as ex:
            raise Stop(self._traduire(_code_http(ex))) from None
        except AssertionError:   # essais : adresse inattendue signalée par le faux client, jamais masquée
            raise
        except Exception:   # noqa: BLE001 — aucune adresse ni secret ne remonte
            raise Stop('pi_office_injoignable') from None

    def _traduire(self, code):
        if code in ('http_401', 'http_403'):
            return self.refuse
        if code == 'http_429':
            return 'pi_quota_atteint'
        if code in ('http_400', 'http_422'):
            return 'pi_requete_refusee'
        if code == 'http_404':
            return 'pi_titre_introuvable'
        if code.startswith('http_5'):
            return 'pi_office_indisponible'
        if code in ('delai_http_depasse', 'connexion_http_indisponible'):
            return 'pi_office_injoignable'
        if code in MESSAGES or code in ('mode_local_strict', 'reponse_trop_volumineuse'):
            return code
        return 'pi_office_indisponible'

    @staticmethod
    def _json(brut):
        try:
            return json.loads(brut or b'{}')
        except (ValueError, UnicodeError, TypeError):
            raise Stop('pi_reponse_inattendue') from None


class OfficeInpi(_Office):
    provider = P_INPI
    absent, refuse = 'inpi_identifiants_absents', 'inpi_identifiants_refuses'

    @property
    def base(self):
        return INPI

    def _session(self, nouvelle=False):
        ident, mdp = self._secret('identifiant'), self._secret('mot_de_passe')
        cle = ('inpi', _sha(ident, mdp))
        s = None if nouvelle else _jeton_memoire(cle)
        if s:
            return s
        _, client = self._http('GET', INPI + '/services/uaa/api/authenticate', None, {'Accept': 'application/json'})
        xsrf = _temoins(client).get('XSRF-TOKEN', '')
        if not xsrf:
            raise Stop('pi_reponse_inattendue')
        corps = json.dumps({'username': ident, 'password': mdp, 'rememberMe': True}).encode('utf-8')
        _, client = self._http('POST', INPI + '/auth/login', corps, {'Content-Type': 'application/json', 'Accept': 'application/json, text/plain, */*',
                                                                    'X-XSRF-TOKEN': xsrf, 'Cookie': 'XSRF-TOKEN=' + xsrf})
        t = _temoins(client)
        if not t.get('access_token'):
            raise Stop(self.refuse)
        s = {'xsrf': t.get('XSRF-TOKEN') or xsrf, 'access': t['access_token'], 'refresh': t.get('refresh_token', '')}
        _garder(cle, s, DUREE_SESSION)
        return s

    def _entetes(self, s):
        temoins = 'XSRF-TOKEN=%s; access_token=%s' % (s['xsrf'], s['access']) + ('; session_token=%s' % s['refresh'] if s['refresh'] else '')
        return {'Accept': 'application/json', 'Content-Type': 'application/json', 'X-XSRF-TOKEN': s['xsrf'], 'Cookie': temoins}

    def _chercher(self, genre, corps):
        url = INPI + '/services/apidiffusion/api/%s/search' % genre
        donnees = json.dumps(corps).encode('utf-8')
        ident, mdp = self._secret('identifiant'), self._secret('mot_de_passe')
        en_memoire = _jeton_memoire(('inpi', _sha(ident, mdp))) is not None
        try:
            brut, _ = self._http('POST', url, donnees, self._entetes(self._session()))
        except Stop as ex:
            if str(ex) != self.refuse or not en_memoire:
                raise
            brut, _ = self._http('POST', url, donnees, self._entetes(self._session(nouvelle=True)))   # session gardée expirée : une seule reprise
        items, total = _inpi_resultats(self._json(brut))
        if items is None:
            raise Stop('pi_reponse_inattendue')
        return items, total

    def identity(self):
        self._session(nouvelle=True)
        return {'compte': 'compte technique des API PI reconnu'}

    def marques(self, signe, classes, mode, lu_le, taille=MAX_RESULTATS):
        q = requete_inpi_marques(signe, classes, mode)
        items, total = self._chercher('marques', {'collections': ['FR', 'EU', 'WO'], 'query': q, 'position': 0, 'size': taille})
        return [self._marque(i, lu_le) for i in items[:taille]], total

    def _marque(self, item, lu_le):
        c = _inpi_champs(item)
        num = _t(c.get('ApplicationNumber'))
        ukey = _t(c.get('ukey') or c.get('documentId') or c.get('id'))
        coll = re.match(r'^(FR|EU|WO)', ukey or '')
        ref = ukey if ukey and coll else ('FR' + num if num else '')
        return _piste(P_INPI, 'marque', ref or num, _t(c.get('Mark')), _lien_inpi(ref) if ref else 'https://data.inpi.fr/', lu_le,
                      classes=_classes(c.get('ClassNumber')), titulaire=_t(c.get('DEPOSANT') or c.get('DEPOTIT')),
                      statut=_t(c.get('MarkCurrentStatusCode')), depot=date_iso(c.get('ApplicationDate')), expiration=date_iso(c.get('ExpiryDate')))

    def dessins(self, titulaire, locarno, lu_le, taille=MAX_RESULTATS):
        q = requete_inpi_dessins(titulaire, locarno)
        items, total = self._chercher('modeles', {'collections': ['FR', 'WO'], 'query': q, 'position': 0, 'size': taille})
        out = []
        for i in items[:taille]:
            c = _inpi_champs(i)
            num = _t(c.get('DesignApplicationNumber'))
            ref = _t(c.get('DesignReference'))
            ident = (num + ('-' + ref if ref else '')) if num else _t(c.get('ukey'))
            out.append(_piste(P_INPI, 'dessin', ident, _t(c.get('DesignTitle')), _lien_inpi(ident, 'modeles') if ident else 'https://data.inpi.fr/', lu_le,
                              classes=_classes(c.get('ClassNumber')), titulaire=_t(c.get('DEPOSANT') or c.get('DEPOTIT')),
                              depot=date_iso(c.get('DesignApplicationDate')), enregistrement=date_iso(c.get('PublicationDate'))))
        return out, total

    def titre(self, numero, lu_le):
        coll, chiffres = numero[:2], numero[2:]
        items, _ = self._chercher('marques', {'collections': [coll], 'query': '[ApplicationNumber=%s]' % chiffres, 'position': 0, 'size': 5,
                                              'fields': ['ApplicationNumber', 'Mark', 'ClassNumber', 'MarkCurrentStatusCode', 'DEPOSANT', 'ApplicationDate',
                                                         'ExpiryDate', 'ukey']})
        pistes = [self._marque(i, lu_le) for i in items]
        pistes = [p for p in pistes if p['numero'].endswith(chiffres)] or pistes[:1]
        if not pistes:
            raise Stop('pi_titre_introuvable')
        return pistes[0]


def _temoins(client):
    """Témoins posés par la dernière réponse (``Set-Cookie``), nom → valeur ; jamais journalisés."""
    out = {}
    for ligne in list(getattr(client, 'last_cookies', None) or []):
        nom, _, reste = str(ligne).partition('=')
        if nom.strip() and reste:
            out[nom.strip()] = reste.split(';', 1)[0].strip()
    return out


class OfficeEuipo(_Office):
    provider = P_EUIPO
    absent, refuse = 'euipo_identifiants_absents', 'euipo_identifiants_refuses'

    @property
    def base(self):
        return EUIPO_API['production' if self.ctx.env == 'production' else 'test']

    def _jeton(self):
        env = 'production' if self.ctx.env == 'production' else 'test'
        cid, sec = self._secret('client_id'), self._secret('client_secret')
        cle = ('euipo', env, _sha(cid, sec))
        j = _jeton_memoire(cle)
        if j:
            return cid, j
        form = urlencode({'client_id': cid, 'client_secret': sec, 'grant_type': 'client_credentials', 'scope': 'uid'}).encode()
        brut, _ = self._http('POST', EUIPO_JETON[env], form, {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'})
        tok = self._json(brut)
        if not isinstance(tok, dict) or not tok.get('access_token'):
            raise Stop(self.refuse)
        try:
            duree = int(tok.get('expires_in') or 600)
        except (TypeError, ValueError):
            duree = 600
        _garder(cle, str(tok['access_token']), duree)
        return cid, str(tok['access_token'])

    def _get(self, chemin, params=None):
        cid, jeton = self._jeton()
        url = self.base + chemin + ('?' + urlencode(params) if params else '')
        brut, _ = self._http('GET', url, None, {'Accept': 'application/json', 'Authorization': 'Bearer ' + jeton, 'X-IBM-Client-Id': cid})
        return self._json(brut)

    def identity(self):
        self._get('/trademark-search/trademarks', {'page': 0, 'size': 10})
        return {'compte': 'application reconnue', 'environnement': 'production' if self.ctx.env == 'production' else 'bac à sable'}

    def _marque(self, t, lu_le):
        num = _t(t.get('applicationNumber'))
        noms = '; '.join(x for x in (_t(a.get('name')) for a in _liste(t.get('applicants'))) if x)
        return _piste(P_EUIPO, 'marque', num, _t((t.get('wordMarkSpecification') or {}).get('verbalElement')) or '(signe non verbal)',
                      lien_euipo(num) if num else 'https://euipo.europa.eu/eSearch/', lu_le, classes=_classes(t.get('niceClasses')), titulaire=noms,
                      statut=STATUTS.get(_t(t.get('status')), _t(t.get('status'))), depot=date_iso(t.get('applicationDate')),
                      enregistrement=date_iso(t.get('registrationDate')), expiration=date_iso(t.get('expiryDate')))

    def marques(self, signe, classes, mode, lu_le, taille=MAX_RESULTATS):
        try:
            obj = self._get('/trademark-search/trademarks', {'query': requete_euipo_marques(signe, classes, mode), 'page': 0, 'size': taille})
        except Stop as ex:
            if str(ex) == 'pi_titre_introuvable':
                return [], 0
            raise
        if not isinstance(obj, dict) or not isinstance(obj.get('trademarks'), list):
            raise Stop('pi_reponse_inattendue')
        return [self._marque(t, lu_le) for t in obj['trademarks'][:taille] if isinstance(t, dict)], int(obj.get('totalElements') or 0)

    def dessins(self, titulaire, locarno, lu_le, taille=MAX_RESULTATS):
        try:
            obj = self._get('/design-search/designs', {'query': requete_euipo_dessins(titulaire, locarno), 'page': 0, 'size': taille})
        except Stop as ex:
            if str(ex) == 'pi_titre_introuvable':
                return [], 0
            raise
        if not isinstance(obj, dict) or not isinstance(obj.get('designs'), list):
            raise Stop('pi_reponse_inattendue')
        out = []
        for d in obj['designs'][:taille]:
            if not isinstance(d, dict):
                continue
            num = _t(d.get('designNumber'))
            termes = [_t(x.get('description')) for x in _liste(d.get('locarnoClassification'))]
            noms = '; '.join(x for x in (_t(a.get('name')) for a in _liste(d.get('applicants'))) if x)
            out.append(_piste(P_EUIPO, 'dessin', num, ', '.join(t for t in termes if t) or _t(d.get('verbalElement')),
                              lien_euipo(num, 'designs') if num else 'https://euipo.europa.eu/eSearch/', lu_le, classes=_classes(d.get('locarnoClasses')),
                              titulaire=noms, statut=STATUTS.get(_t(d.get('status')), _t(d.get('status'))), depot=date_iso(d.get('applicationDate')),
                              enregistrement=date_iso(d.get('registrationDate')), expiration=date_iso(d.get('expiryDate'))))
        return out, int(obj.get('totalElements') or 0)

    def titre(self, numero, lu_le):
        obj = self._get('/trademark-search/trademarks/' + quote(numero, safe=''))
        if not isinstance(obj, dict) or not obj.get('applicationNumber'):
            raise Stop('pi_reponse_inattendue')
        return self._marque(obj, lu_le)


class OfficeOeb(_Office):
    provider = P_OEB
    absent, refuse = 'oeb_cle_absente', 'oeb_identifiants_refuses'

    @property
    def base(self):
        return OEB

    def _traduire(self, code):
        if code == 'http_403':
            return 'oeb_refus_ou_quota'
        if code == 'http_401':
            return self.refuse
        return super()._traduire(code)

    def _jeton(self, nouvelle=False):
        cle_, sec = self._secret('cle'), self._secret('secret')
        cle = ('oeb', _sha(cle_, sec))
        j = None if nouvelle else _jeton_memoire(cle)
        if j:
            return j
        basic = base64.b64encode(('%s:%s' % (cle_, sec)).encode('utf-8')).decode('ascii')
        try:
            brut, _ = self._http('POST', OEB + '/auth/accesstoken', urlencode({'grant_type': 'client_credentials'}).encode(),
                                 {'Authorization': 'Basic ' + basic, 'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'})
        except Stop as ex:
            raise Stop(self.refuse if str(ex) == 'pi_requete_refusee' else str(ex)) from None
        tok = self._json(brut)
        if not isinstance(tok, dict) or not tok.get('access_token'):
            raise Stop(self.refuse)
        try:
            duree = int(tok.get('expires_in') or 1200)
        except (TypeError, ValueError):
            duree = 1200
        _garder(cle, str(tok['access_token']), duree)
        return str(tok['access_token'])

    def _get(self, chemin, params=None, entetes=None):
        url = OEB + '/rest-services' + chemin + ('?' + urlencode(params) if params else '')
        hdr = {'Accept': 'application/json', 'Authorization': 'Bearer ' + self._jeton(), **(entetes or {})}
        brut, client = self._http('GET', url, None, hdr)
        self.throttling = str((getattr(client, 'last_headers', None) or {}).get('X-Throttling-Control') or '')[:200]
        return self._json(brut)

    def identity(self):
        self._jeton(nouvelle=True)
        return {'compte': 'clé Open Patent Services reconnue'}

    @staticmethod
    def _doc(ex, lu_le):
        doc = ex.get('exchange-document') if isinstance(ex.get('exchange-document'), dict) else ex
        cc, num, kind = _t(doc.get('@country')), _t(doc.get('@doc-number')), _t(doc.get('@kind'))
        biblio = doc.get('bibliographic-data') if isinstance(doc.get('bibliographic-data'), dict) else {}
        titres = _liste(biblio.get('invention-title'))
        titre = next((_t(x) for x in titres if isinstance(x, dict) and x.get('@lang') == 'fr'), '') or next((_t(x) for x in titres if _t(x)), '')
        deposants = []
        for a in _liste(((biblio.get('parties') or {}).get('applicants') or {}).get('applicant')):
            nom = _t(((a.get('applicant-name') or {}).get('name')))
            if nom and (a.get('@data-format') in (None, 'epodoc', 'docdba') or not deposants) and nom not in deposants:
                deposants.append(nom)
        date_pub = ''
        for d in _liste((biblio.get('publication-reference') or {}).get('document-id')):
            date_pub = date_pub or date_iso(d.get('date'))
        cib = [_t(x.get('text')) for x in _liste((biblio.get('classifications-ipcr') or {}).get('classification-ipcr'))]
        epodoc = cc + num
        return _piste(P_OEB, 'brevet', epodoc + kind, titre or '(titre non communiqué)', lien_oeb(epodoc, kind), lu_le,
                      titulaire='; '.join(deposants[:5]), enregistrement=date_pub, classes=[x.split()[0] for x in cib if x][:8])

    def brevets(self, numero, mots, deposant, lu_le, taille=MAX_RESULTATS):
        try:
            obj = self._get('/published-data/search/biblio', {'q': requete_oeb(numero, mots, deposant)}, {'X-OPS-Range': '1-%d' % taille})
        except Stop as ex:
            if str(ex) == 'pi_titre_introuvable':   # OPS : 404 = aucun résultat
                return [], 0
            raise
        racine = (obj.get('ops:world-patent-data') or {}) if isinstance(obj, dict) else {}
        recherche = racine.get('ops:biblio-search')
        if not isinstance(recherche, dict):
            raise Stop('pi_reponse_inattendue')
        try:
            total = int(recherche.get('@total-result-count') or 0)
        except (TypeError, ValueError):
            total = 0
        docs = _liste(((recherche.get('ops:search-result') or {}).get('exchange-documents')))
        return [self._doc(d, lu_le) for d in docs[:taille] if isinstance(d, dict)], total

    def titre(self, numero, nature, lu_le):
        obj = self._get('/published-data/publication/epodoc/%s/biblio' % quote(numero, safe=''))
        docs = _liste((((obj.get('ops:world-patent-data') or {}) if isinstance(obj, dict) else {}).get('exchange-documents')))
        if not docs:
            raise Stop('pi_reponse_inattendue')
        choisi = next((d for d in docs if nature and _t((d.get('exchange-document') or {}).get('@kind')) == nature), docs[0])
        piste = self._doc(choisi, lu_le)
        try:
            piste['evenements'] = evenements_oeb(self._get('/legal/publication/epodoc/%s' % quote(numero, safe='')))
        except Stop as ex:
            if str(ex) != 'pi_titre_introuvable':
                raise
        try:
            piste['famille'] = famille_oeb(self._get('/family/publication/epodoc/%s' % quote(numero, safe='')))
        except Stop as ex:
            if str(ex) != 'pi_titre_introuvable':
                raise
        piste['statut'] = piste['evenements'][0]['libelle'] if piste['evenements'] else ''
        return piste


def _parcourir(x):
    if isinstance(x, dict):
        yield x
        for v in x.values():
            yield from _parcourir(v)
    elif isinstance(x, list):
        for v in x:
            yield from _parcourir(v)


def evenements_oeb(obj, maximum=30):
    """Événements du statut légal (INPADOC) : code, libellé, date ; les plus récents d'abord. Forme lue de façon tolérante."""
    out = []
    for d in _parcourir(obj):
        if '@code' in d and '@desc' in d:
            date = ''
            for k, v in d.items():
                if 'L007' in str(k) or k == '@date':
                    date = date_iso(v)
                    if date:
                        break
            if not date:
                for v in d.values():
                    date = date_iso(v) if isinstance(v, (dict, str)) else ''
                    if date:
                        break
            ligne = {'code': _t(d.get('@code'))[:20], 'libelle': _t(d.get('@desc'))[:200], 'date': date}
            if ligne not in out:
                out.append(ligne)
    out.sort(key=lambda x: x['date'], reverse=True)
    return out[:maximum]


def famille_oeb(obj, maximum=40):
    out = []
    for d in _parcourir(obj):
        if 'publication-reference' in d and isinstance(d['publication-reference'], dict):
            for i in _liste(d['publication-reference'].get('document-id')):
                if i.get('@document-id-type') in (None, 'docdb'):
                    n = _t(i.get('country')) + _t(i.get('doc-number')) + _t(i.get('kind'))
                    if n and n not in out:
                        out.append(n)
    return out[:maximum]


ADAPTATEURS = {P_INPI: OfficeInpi, P_EUIPO: OfficeEuipo, P_OEB: OfficeOeb}


def adaptateur(desk, ctx):
    """Fabrique appelée par ``connexions5652.adapter`` (le bureau est transmis : la garde de sortie le lit)."""
    return ADAPTATEURS[ctx.provider](ctx, desk)


# ================================================================================================ registre, connexions
def inscrire_prestataires(desk):
    """Les trois offices au registre des prestataires : non admis tant que le cabinet ne les a pas qualifiés (aucune valeur inventée)."""
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connus = {r['id'] for r in db.execute('SELECT id FROM prestataires5689 WHERE id IN (?,?,?)', tuple(PRESTATAIRES))}
        finally:
            db.close()
        for pid, nom in PRESTATAIRES.items():
            if pid not in connus:
                enregistrer_prestataire(desk, {'id': pid, 'nom': nom, 'hote': HOTES[pid], 'nature': 'source_publique', 'public': True, 'admis': False,
                                               'finalites': [FINALITE], 'categories': []}, 'cabinet')
    except Exception:   # noqa: BLE001 — registre indisponible : la politique de sortie décide seule
        pass


def connexion(desk, provider, capacite):
    """Connexion du cabinet réglée pour cet office, non déconnectée, capacité cochée ; ``None`` sinon (office désactivé)."""
    from .connexions5652 import ensure_schema as cx_schema
    cx_schema(desk)
    for row in desk.db.execute("SELECT * FROM connexions5652 WHERE provider=? AND owner='cabinet' AND disconnected=0 ORDER BY updated DESC", (provider,)):
        caps = json.loads(row['caps_json'] or '{}')
        if caps.get(capacite, {}).get('enabled', False):
            return row
    return None


def etat_offices(desk):
    from .selection_sources5697 import local_strict
    strict = local_strict(desk)
    out = {}
    for pid, nom in OFFICES.items():
        caps = {n: connexion(desk, pid, c) is not None for n, c in CAPACITE.items() if pid in OFFICES_NATURE[n]}
        out[pid] = {'office': nom, 'regle': any(caps.values()), 'natures': caps,
                    'message': '' if any(caps.values()) else message(nom.lower() + '_non_regle')}
    return {'local_strict': strict, 'offices': out, 'message': message('mode_local_strict') if strict else ''}


# ================================================================================================ « ce qui part », recherche, journal
def _offices_demandes(nature, data):
    permis = OFFICES_NATURE[nature]
    brut = data.get('offices')
    if nature == 'titre':
        brut = [data.get('office')]
    if nature == 'brevet':
        brut = [P_OEB]
    choisis = [o for o in (brut if isinstance(brut, (list, tuple)) else [brut]) if o in permis]
    if not choisis:
        raise Stop('pi_office_requis')
    return sorted(set(choisis), key=list(OFFICES).index)


def preparer(data):
    """Termes validés et, pour chaque office, le texte exact qui part (aucun secret, aucun identifiant de dossier)."""
    nature = str(data.get('nature') or '')
    if nature not in NATURES:
        raise Stop('pi_nature_inconnue')
    offices = _offices_demandes(nature, data)
    termes, envois = {}, []
    if nature == 'marque':
        termes['signe'] = terme(data.get('signe'), 120, 2, 'pi_signe_requis')
        termes['classes'] = classes_nice(data.get('classes'))
        termes['mode'] = data.get('mode') if data.get('mode') in MODES_SIGNE else 'exact'
        for o in offices:
            q = (requete_inpi_marques if o == P_INPI else requete_euipo_marques)(termes['signe'], termes['classes'], termes['mode'])
            envois.append({'office': o, 'envoi': q})
    elif nature == 'dessin':
        termes['titulaire'] = terme(data.get('titulaire'), 120)
        termes['locarno'] = classe_locarno(data.get('locarno'))
        if not termes['titulaire'] and not termes['locarno']:
            raise Stop('pi_titulaire_ou_classe_requis')
        for o in offices:
            q = (requete_inpi_dessins if o == P_INPI else requete_euipo_dessins)(termes['titulaire'], termes['locarno'])
            envois.append({'office': o, 'envoi': q})
    elif nature == 'brevet':
        num = str(data.get('numero') or '').strip()
        termes['numero'] = numero_brevet(num)[0] if num else ''
        termes['mots'] = terme(data.get('mots'), 200)
        termes['deposant'] = terme(data.get('deposant'), 120)
        if not any(termes.values()):
            raise Stop('pi_brevet_critere_requis')
        envois.append({'office': P_OEB, 'envoi': requete_oeb(termes['numero'], termes['mots'], termes['deposant'])})
    else:
        o = offices[0]
        if o == P_OEB:
            termes['numero'], termes['nature_doc'] = numero_brevet(data.get('numero'))
            envois.append({'office': o, 'envoi': 'Numéro %s (données bibliographiques, statut légal, famille)' % termes['numero']})
        else:
            termes['numero'] = numero_marque(o, data.get('numero'))
            envois.append({'office': o, 'envoi': ('[ApplicationNumber=%s]' % termes['numero'][2:]) if o == P_INPI else 'Numéro %s' % termes['numero']})
    for x in envois:
        x['nom'] = OFFICES[x['office']]
        x['hote'] = HOTES[x['office']]
    return nature, offices, termes, envois


def _texte_termes(termes):
    return ' '.join(str(v) for k, v in sorted(termes.items()) if k not in ('mode', 'classes', 'nature_doc') and v)


CATEGORIES_CABINET = ('PERSONNE', 'SOCIETE', 'REFERENCE', 'COURRIEL', 'DOSSIER', 'TELEPHONE', 'ADRESSE')


def donnee_du_cabinet(config, texte):
    """Vrai si les termes contiennent une donnée connue du cabinet : référence ou nom d'un dossier, nom d'un client, d'une partie ou d'un
    contact (liste des entités connues, sans la détection générale des majuscules : un signe écrit en capitales n'est pas un nom de client).
    Registre illisible : vrai (prudence)."""
    texte = str(texte or '').strip()
    if not texte:
        return False
    from .policy567 import matter_ids
    if matter_ids(config or {}, [texte]):
        return True
    try:
        from .model import pseudo_sources
        from .pseudo540 import known_entities
        connues = list(known_entities(pseudo_sources(config or {})))
    except Exception:   # noqa: BLE001 — une panne de lecture ne laisse jamais partir un nom sans confirmation
        return True
    for valeur, categorie in connues:
        v = str(valeur or '').strip()
        if categorie in CATEGORIES_CABINET and len(v) >= 3 and re.search(r'(?<![\w-])' + re.escape(v) + r'(?![\w-])', texte, re.I):
            return True
    return False


def apercu(desk, owner, role, data):
    """« Voir ce qui part » : rien n'est envoyé ; empreinte à rendre telle quelle par « Lancer la recherche »."""
    nature, offices, termes, envois = preparer(data)
    sensible = donnee_du_cabinet(desk.c, _texte_termes(termes))
    etat = etat_offices(desk)
    dossier = _dossier_visible(desk, owner, role, data.get('dossier'))
    return {'nature': nature, 'nature_libelle': NATURES[nature], 'envois': envois, 'empreinte': _sha(nature, json.dumps(envois, sort_keys=True), dossier),
            'donnee_dossier': sensible, 'local_strict': etat['local_strict'],
            'offices': {o: etat['offices'][o] for o in offices}, 'avertissement': AVERTISSEMENT,
            'note': 'Seuls ces termes partent, vers l’hôte indiqué. Les identifiants du compte restent au coffre ; le dossier choisi n’est pas transmis.'}


def _dossier_visible(desk, owner, role, mid):
    mid = str(mid or '').strip()
    if not mid:
        return ''
    from .juridiction56120 import _acces_dossier
    return _acces_dossier(desk, owner, role, mid)


def _executer(desk, row, nature, termes, envoi_office, lu_le, owner, role, dossier):
    from .connexions5652 import adapter
    ad = adapter(desk, row)
    ad.acteur, ad.role, ad.dossiers, ad.requete = owner, role, (dossier,) if dossier else (), envoi_office
    if nature == 'marque':
        return ad.marques(termes['signe'], termes['classes'], termes['mode'], lu_le)
    if nature == 'dessin':
        return ad.dessins(termes['titulaire'], termes['locarno'], lu_le)
    if nature == 'brevet':
        return ad.brevets(termes['numero'], termes['mots'], termes['deposant'], lu_le)
    if row['provider'] == P_OEB:
        return [ad.titre(termes['numero'], termes.get('nature_doc', ''), lu_le)], 1
    return [ad.titre(termes['numero'], lu_le)], 1


def rechercher(desk, owner, role, data):
    """Recherche sur les offices choisis. Refus d'avance (rien ne part) : mode local strict, empreinte différente de « ce qui part », donnée du
    cabinet non confirmée. Chaque office est interrogé seulement si sa connexion est réglée ; une erreur d'un office n'empêche pas les autres."""
    ensure_schema(desk)
    nature, offices, termes, envois = preparer(data)
    dossier = _dossier_visible(desk, owner, role, data.get('dossier'))
    if str(data.get('empreinte') or '') != _sha(nature, json.dumps(envois, sort_keys=True), dossier):
        raise Stop('pi_apercu_requis')
    from .selection_sources5697 import local_strict
    if local_strict(desk):
        raise Stop('mode_local_strict')
    confirme = data.get('confirmer_donnee_dossier') is True
    if donnee_du_cabinet(desk.c, _texte_termes(termes)) and not confirme:
        raise Stop('pi_donnee_dossier_a_confirmer')
    ident = 'pi-' + uuid.uuid4().hex[:20]
    desk.db.execute('INSERT INTO pi56121_recherches(id,nature,offices,termes,envoye,dossier,acteur,etat,confirme,cree_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (ident, nature, json.dumps(offices), json.dumps(termes, ensure_ascii=False), json.dumps(envois, ensure_ascii=False), dossier,
                     str(owner)[:120], 'en_cours', int(confirme), _now()))
    desk.db.commit()
    pistes, erreurs, totaux = [], [], {}
    lu_le = _now()
    for x in envois:
        o = x['office']
        row = connexion(desk, o, CAPACITE[nature])
        if row is None:
            erreurs.append({'office': OFFICES[o], 'code': OFFICES[o].lower() + '_non_regle', 'message': message(OFFICES[o].lower() + '_non_regle')})
            continue
        try:
            trouvees, total = _executer(desk, row, nature, termes, x['envoi'], lu_le, owner, role, dossier)
        except Stop as ex:
            code = str(ex).split(':')[0]
            if code == 'pi_titre_introuvable' and nature != 'titre':
                trouvees, total = [], 0
            else:
                erreurs.append({'office': OFFICES[o], 'code': code, 'message': message(code)})
                continue
        except AssertionError:
            raise
        except Exception:   # noqa: BLE001 — réponse illisible d'un office : les autres continuent, rien n'est inventé
            erreurs.append({'office': OFFICES[o], 'code': 'pi_reponse_inattendue', 'message': message('pi_reponse_inattendue')})
            continue
        totaux[OFFICES[o]] = total
        pistes.extend(trouvees)
    etat = 'erreur' if erreurs and not totaux else ('partiel' if erreurs else 'fait')
    for i, p in enumerate(pistes):
        p['rang'] = i
    desk.db.execute('UPDATE pi56121_recherches SET etat=?, resultats=?, erreurs=?, lu_le=? WHERE id=?',
                    (etat, json.dumps(pistes, ensure_ascii=False), json.dumps(erreurs, ensure_ascii=False), lu_le, ident))
    desk.db.commit()
    desk.audit('pi56121_recherche', {'id': ident, 'nature': nature, 'offices': offices, 'etat': etat, 'resultats': len(pistes),
                                     'erreurs': [x['code'] for x in erreurs], 'dossier': dossier})
    return {'id': ident, 'nature': nature, 'etat': etat, 'pistes': pistes, 'erreurs': erreurs, 'totaux': totaux, 'lu_le': lu_le,
            'avertissement': AVERTISSEMENT, 'conclusion': SANS_CONCLUSION, 'dossier': dossier}


def _recherche(desk, owner, role, ident):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM pi56121_recherches WHERE id=?', (str(ident or ''),)).fetchone()
    if row is None or (row['acteur'] != owner and role != 'administrateur'):
        raise Stop('pi_recherche_introuvable')
    return row


# ================================================================================================ pièce datée, échéance (après accord)
def _date_fr(iso):
    try:
        d = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
    except ValueError:
        return str(iso or '')
    if d.tzinfo is not None:
        try:
            from .juridiction56120 import FUSEAU_PAR_DEFAUT
            from zoneinfo import ZoneInfo
            d = d.astimezone(ZoneInfo(FUSEAU_PAR_DEFAUT))
        except Exception:   # noqa: BLE001
            pass
    mois = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')
    return '%d %s %d' % (d.day, mois[d.month - 1], d.year) + (' à %02d h %02d' % (d.hour, d.minute) if 'T' in str(iso) else '')


def titre_piece(nature, termes, lu_le):
    jour = str(lu_le)[:10]
    if nature == 'marque':
        return 'Recherche d’antériorités — %s — lue le %s' % (termes.get('signe', ''), jour)
    if nature == 'dessin':
        return 'Recherche de dessins et modèles — %s — lue le %s' % (termes.get('titulaire') or 'classe ' + termes.get('locarno', ''), jour)
    if nature == 'brevet':
        return 'Recherche de brevets — %s — lue le %s' % (termes.get('numero') or termes.get('deposant') or termes.get('mots', ''), jour)
    return 'Suivi du titre %s — lu le %s' % (termes.get('numero', ''), jour)


def contenu_piece(row, choisies):
    termes = json.loads(row['termes'] or '{}')
    envois = json.loads(row['envoye'] or '[]')
    blocs = [(True, 14, titre_piece(row['nature'], termes, row['lu_le'])),
             (False, 9, 'Pièce établie par AxiorHub à partir des registres officiels, lus le %s. %s' % (_date_fr(row['lu_le']), AVERTISSEMENT)),
             (True, 11, 'Termes envoyés aux offices')]
    for x in envois:
        blocs.append((False, 9, '%s (%s) : %s' % (x.get('nom', ''), x.get('hote', ''), x.get('envoi', ''))))
    blocs.append((True, 11, 'Pistes relevées (%d)' % len(choisies)))
    for p in choisies:
        lignes = ['%s — %s n° %s : %s' % (p['office'], {'marque': 'marque', 'dessin': 'dessin ou modèle', 'brevet': 'brevet'}.get(p['type'], p['type']),
                                           p['numero'], p['intitule'])]
        if p.get('classes'):
            lignes.append('Classes : ' + ', '.join(p['classes']))
        if p.get('titulaire'):
            lignes.append('Titulaire ou déposant : ' + p['titulaire'])
        if p.get('statut'):
            lignes.append('Statut lu sur le registre : ' + p['statut'])
        dates = [(l, p.get(k)) for l, k in (('dépôt', 'depot'), ('enregistrement ou publication', 'enregistrement'), ('fin de protection', 'expiration')) if p.get(k)]
        if dates:
            lignes.append('Dates : ' + ' ; '.join('%s %s' % (l, v) for l, v in dates))
        for ev in p.get('evenements', [])[:10]:
            lignes.append('Statut légal %s : %s (%s)' % (ev.get('date', ''), ev.get('libelle', ''), ev.get('code', '')))
        if p.get('famille'):
            lignes.append('Famille : ' + ', '.join(p['famille'][:20]))
        lignes.append('Lien officiel : ' + p['lien'])
        lignes.append('Lu le : ' + _date_fr(p.get('lu_le') or row['lu_le']))
        blocs.append((False, 9, '\n'.join(lignes)))
    blocs.append((True, 10, SANS_CONCLUSION))
    return blocs


def _deposer(client, chemin, data):
    base, ext = chemin.rsplit('.', 1)
    for n in range(1, 8):
        cible = chemin if n == 1 else '%s (%d).%s' % (base, n, ext)
        try:
            return client.put_archive(cible, data, 10_000_000, 'application/pdf')
        except Stop as ex:
            if str(ex).split(':')[0] != 'http_412' or n >= 7:
                raise
    raise Stop('depot_impossible')


def _nom_sur(texte):
    return re.sub(r'\s+', ' ', re.sub(r'[^\w .,()\'’—-]+', ' ', str(texte or ''))).strip()[:150] or 'Recherche'


def rattacher(desk, owner, role, data):
    """Résultats choisis rangés dans le dossier comme pièce datée (PDF neuf, jamais un fichier remplacé). Même demande deux fois : même pièce."""
    if role not in ('avocat', 'administrateur'):
        raise Stop('pi_role_insuffisant')
    row = _recherche(desk, owner, role, data.get('recherche'))
    mid = str(data.get('dossier') or row['dossier'] or '').strip()
    if not mid:
        raise Stop('pi_dossier_requis')
    mid = _dossier_visible(desk, owner, role, mid)
    pistes = json.loads(row['resultats'] or '[]')
    rangs = sorted({int(x) for x in (data.get('rangs') or []) if str(x).isdigit() and int(x) < len(pistes)})
    if not rangs:
        raise Stop('pi_rien_a_rattacher')
    cle = _sha(row['id'], mid, ','.join(map(str, rangs)))
    deja = desk.db.execute("SELECT * FROM pi56121_pieces WHERE cle=? AND etat='classee'", (cle,)).fetchone()
    if deja is not None:
        return {'ok': True, 'chemin': deja['chemin'], 'deja': True, 'message': 'Pièce déjà rangée dans le dossier : %s' % deja['chemin']}
    from .common import clean_path, load_matters, under
    from . import document_projects
    from .pieces56117 import pdf_texte
    m = next((x for x in load_matters(desk.c) if str(x.get('id')) == mid), None)
    if m is None or not m.get('path'):
        raise Stop('pi_dossier_sans_dossier_documents')
    termes = json.loads(row['termes'] or '{}')
    titre = titre_piece(row['nature'], termes, row['lu_le'])
    data_pdf = pdf_texte(contenu_piece(row, [pistes[i] for i in rangs]), titre)
    dossier = clean_path('%s/%s' % (m['path'], DOSSIER_PIECES))
    if not under(dossier, m['path']):
        raise Stop('pi_dossier_sans_dossier_documents')
    client = document_projects._dav(desk)
    client.ensure_folder(dossier, m['path'])
    ident = 'pp-' + uuid.uuid4().hex[:20]
    desk.db.execute('INSERT OR REPLACE INTO pi56121_pieces(id,cle,recherche,dossier,etat,nombre,cree_par,cree_le) VALUES(?,?,?,?,?,?,?,?)',
                    (ident, cle, row['id'], mid, 'en_cours', len(rangs), str(owner)[:120], _now()))
    desk.db.commit()
    try:
        chemin = _deposer(client, clean_path('%s/%s.pdf' % (dossier, _nom_sur(titre))), data_pdf)
    except Stop:
        desk.db.execute("UPDATE pi56121_pieces SET etat='echec' WHERE id=?", (ident,))
        desk.db.commit()
        raise
    sha = hashlib.sha256(data_pdf).hexdigest()
    desk.db.execute("UPDATE pi56121_pieces SET etat='classee', chemin=?, sha256=? WHERE id=?", (chemin, sha, ident))
    desk.db.commit()
    desk.audit('pi56121_piece', {'id': ident, 'recherche': row['id'], 'dossier': mid, 'nombre': len(rangs), 'sha256': sha})
    return {'ok': True, 'chemin': chemin, 'sha256': sha, 'deja': False, 'message': 'Pièce datée rangée dans le dossier : %s' % chemin}


def proposition_echeance(row, rang):
    pistes = json.loads(row['resultats'] or '[]')
    if row['nature'] != 'titre' or not 0 <= rang < len(pistes):
        raise Stop('pi_recherche_introuvable')
    p = pistes[rang]
    if p['type'] != 'marque' or not p.get('expiration'):
        raise Stop('pi_echeance_sans_date')
    return {'titre': 'Fin de protection de la marque %s (%s n° %s) : renouvellement à examiner' % (p['intitule'], p['office'], p['numero']),
            'date': p['expiration'], 'office': p['office'], 'numero': p['numero'], 'lien': p['lien'], 'lu_le': p.get('lu_le') or row['lu_le'],
            'description': ('Date de fin de protection lue sur le registre de l’%s le %s (%s). À vérifier sur le registre avant toute démarche ; les délais '
                            'de renouvellement sont à apprécier par l’avocat.') % (p['office'], _date_fr(p.get('lu_le') or row['lu_le']), p['lien'])}


def inscrire_echeance(desk, owner, role, data):
    """Échéance du titre suivi inscrite à l'agenda du dossier, seulement avec l'accord exprès (``accord: true``) d'un avocat ou d'un
    administrateur. La date est celle lue sur le registre (aucune n'est calculée). Même titre, même date, même dossier : une seule fois."""
    if role not in ('avocat', 'administrateur'):
        raise Stop('pi_role_insuffisant')
    row = _recherche(desk, owner, role, data.get('recherche'))
    try:
        rang = int(data.get('rang') or 0)
    except (TypeError, ValueError):
        raise Stop('pi_recherche_introuvable') from None
    prop = proposition_echeance(row, rang)
    mid = str(data.get('dossier') or row['dossier'] or '').strip()
    if not mid:
        raise Stop('pi_dossier_requis')
    mid = _dossier_visible(desk, owner, role, mid)
    if data.get('accord') is not True:
        return {'ok': False, 'a_confirmer': True, 'proposition': {**prop, 'dossier': mid}, 'message': message('pi_accord_requis')}
    cle = _sha(mid, prop['office'], prop['numero'], prop['date'])
    deja = desk.db.execute('SELECT * FROM pi56121_echeances WHERE cle=?', (cle,)).fetchone()
    if deja is not None:
        return {'ok': True, 'deja': True, 'evenement': deja['evenement'], 'message': 'Échéance déjà inscrite à l’agenda du dossier.'}
    from . import agenda5634
    out = agenda5634.create(desk, {'title': prop['titre'][:200], 'kind': 'echeance', 'matter': mid, 'all_day': True, 'start': prop['date'],
                                   'description': prop['description']}, owner=str(owner), source='pi56121')
    desk.db.execute('INSERT INTO pi56121_echeances(id,cle,recherche,dossier,office,numero,date,evenement,cree_par,cree_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    ('pe-' + uuid.uuid4().hex[:20], cle, row['id'], mid, prop['office'], prop['numero'], prop['date'], out['id'], str(owner)[:120], _now()))
    desk.db.commit()
    desk.audit('pi56121_echeance', {'recherche': row['id'], 'dossier': mid, 'office': prop['office'], 'date': prop['date']})
    return {'ok': True, 'deja': False, 'evenement': out['id'], 'message': 'Échéance inscrite à l’agenda du dossier au %s.' % _date_fr(prop['date'])}


def historique(desk, owner, role, limite=10):
    ensure_schema(desk)
    sql = 'SELECT id,nature,offices,termes,dossier,etat,lu_le,cree_le,resultats FROM pi56121_recherches'
    args = ()
    if role != 'administrateur':
        sql, args = sql + ' WHERE acteur=?', (owner,)
    out = []
    for r in desk.db.execute(sql + ' ORDER BY cree_le DESC LIMIT ?', args + (int(limite),)):
        out.append({'id': r['id'], 'nature': NATURES.get(r['nature'], r['nature']), 'offices': [OFFICES.get(o, o) for o in json.loads(r['offices'] or '[]')],
                    'titre': titre_piece(r['nature'], json.loads(r['termes'] or '{}'), r['lu_le'] or r['cree_le']), 'etat': r['etat'],
                    'resultats': len(json.loads(r['resultats'] or '[]')), 'dossier': r['dossier'], 'lu_le': r['lu_le']})
    return out


# ================================================================================================ page
def _options_dossiers(desk, owner, role, choisi):
    from .common import load_matters, matter_display
    from . import acces5697
    out = ['<option value="">Aucun dossier</option>']
    try:
        a = acces5697.acteur_de((owner, role))
        visibles = [m for m in load_matters(desk.c) if acces5697.peut_lire_dossier(desk, a, m.get('id'))]
    except Stop:
        visibles = []
    for m in visibles[:500]:
        out.append('<option value="%s"%s>%s</option>' % (e(str(m['id']), quote=True), ' selected' if str(m['id']) == choisi else '', e(matter_display(m))))
    return ''.join(out)


def pistes_guidees(desk, dossier=''):
    """5.6.121 (lot QC) : offices à proposer selon le droit retenu (dossier, sinon cabinet) — ``ordre`` des offices et liens guidés de l'OPIC.
    Aucun réseau. Droit français : INPI en premier ; droit québécois et canadien : OPIC en premier ; autre droit : ordre neutre."""
    from .vocabulaire_qc56120 import droit_retenu
    droit = droit_retenu(desk, dossier)
    if droit == 'FR':
        ordre = ('INPI', 'EUIPO', 'OEB', 'OPIC')
    elif droit == 'CA-QC':
        ordre = ('OPIC', 'EUIPO', 'OEB', 'INPI')
    else:
        ordre = ('EUIPO', 'INPI', 'OEB', 'OPIC')
    return {'droit': droit, 'ordre': list(ordre), 'opic_en_premier': ordre[0] == 'OPIC', 'opic': {
        'office': OPIC, 'accueil': OPIC_ACCUEIL, 'note': OPIC_NOTE, 'mode': 'lien_guide',
        'liens': [{'type': t, 'libelle': l, 'lien': u} for t, l, u in OPIC_LIENS]}}


def _opic_html(p):
    liens = ''.join('<li data-pi121-opic="%s"><a href="%s" target="_blank" rel="noopener noreferrer">%s</a></li>' % (
        e(x['type'], quote=True), e(x['lien'], quote=True), e(x['libelle'])) for x in p['opic']['liens'])
    return ('<section class="pi121-opic" data-pi121-opic-section data-premier="%s" aria-labelledby="pi121-opic-titre"><h2 id="pi121-opic-titre">%s — '
            'liens guidés</h2><p class="ax-muted">%s</p><ul>%s</ul><p class="ax-muted"><a href="%s" target="_blank" rel="noopener noreferrer">Toutes les bases '
            'de données de l’OPIC</a></p></section>') % (
        '1' if p['opic_en_premier'] else '0', e(OPIC), e(p['opic']['note']), liens, e(p['opic']['accueil'], quote=True))


def page_html(desk, prefix, args, owner, role):
    etat = etat_offices(desk)
    choisi = ''
    if args.get('dossier'):
        try:
            choisi = _dossier_visible(desk, owner, role, args.get('dossier'))
        except Stop:
            choisi = ''
    pg = pistes_guidees(desk, choisi)
    fr = pg['droit'] == 'FR'
    intro = {'FR': 'Recherches dans les registres officiels de l’INPI, de l’EUIPO et de l’OEB.',
             'CA-QC': 'Recherches dans les registres officiels de l’OPIC (office fédéral du Canada, liens guidés), puis de l’EUIPO, de l’OEB et de l’INPI.'}.get(
        pg['droit'], 'Recherches dans les registres officiels de l’EUIPO, de l’INPI et de l’OEB ; OPIC (Canada) en liens guidés.')

    def cases(nom):
        inpi = '<label><input type="checkbox" name="%s" value="pi_inpi"%s> INPI</label>' % (nom, ' checked' if fr else '')
        euipo = '<label><input type="checkbox" name="%s" value="pi_euipo" checked> EUIPO</label>' % nom
        return (inpi + ' ' + euipo) if fr else (euipo + ' ' + inpi)
    titre_offices = ('<option value="pi_inpi">INPI (marque)</option><option value="pi_euipo">EUIPO (marque)</option><option value="pi_oeb">OEB (brevet)</option>'
                     if fr else '<option value="pi_euipo">EUIPO (marque)</option><option value="pi_oeb">OEB (brevet)</option><option value="pi_inpi">INPI (marque)</option>')
    lignes = ''.join('<li data-pi121-office="%s" data-regle="%s"><strong>%s</strong> — <span>%s</span></li>' % (
        e(pid, quote=True), '1' if v['regle'] else '0', e(v['office']), e('réglé' if v['regle'] else v['message'])) for pid, v in etat['offices'].items())
    bandeau = ('<p class="ax-alert pi121-strict" role="status">%s</p>' % e(etat['message'])) if etat['local_strict'] else ''
    peut_ranger = role in ('avocat', 'administrateur')
    classes = ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in MODES_SIGNE.items())
    hist = historique(desk, owner, role, 8)
    hist_html = ''.join('<li><span>%s</span> <span class="ax-muted">%s</span> <span class="ax-muted">%s</span> <span class="ax-muted">%d piste(s)</span></li>' % (
        e(h['titre']), e(', '.join(h['offices'])), e({'fait': 'faite', 'partiel': 'partielle', 'erreur': 'en erreur', 'en_cours': 'en cours'}.get(h['etat'], h['etat'])),
        h['resultats']) for h in hist) or '<li class="ax-muted">Aucune recherche pour le moment.</li>'
    return ('<section class="pi121" data-pi121 data-prefixe="%(api)s" data-ranger="%(ranger)s" aria-labelledby="pi121-titre">'
            '<h1 id="pi121-titre">Marques, dessins et modèles, brevets</h1>'
            '<p class="ax-muted"><span>%(intro)s</span> <span>%(avert)s</span></p>%(bandeau)s%(opic_avant)s'
            '<details class="pi121-offices"><summary>Offices réglés par l’administrateur</summary><ul>%(lignes)s</ul>'
            '<p class="ax-muted">Les identifiants se saisissent dans <a href="%(prefix)s/parametres?rubrique=connexions&amp;famille=%(fam)s#cx52">Paramètres › Connexions API</a> '
            'et sont rangés au coffre.</p></details>'
            '<form class="pi121-form" data-pi121-form novalidate autocomplete="off">'
            '<div class="pi121-ligne"><label class="pi121-champ">Dossier<select name="dossier" data-pi121-dossier>%(dossiers)s</select></label>'
            '<label class="pi121-champ">Recherche<select name="nature" data-pi121-nature>'
            '<option value="marque">Antériorités d’une marque</option><option value="dessin">Dessins et modèles</option>'
            '<option value="brevet">Brevets (OEB)</option><option value="titre">Suivi d’un titre</option></select></label></div>'
            '<fieldset data-pi121-pour="marque"><legend>Antériorités d’une marque</legend>'
            '<div class="pi121-ligne"><label class="pi121-champ">Signe<input name="signe" maxlength="120" data-pi121-signe></label>'
            '<label class="pi121-champ">Classes de Nice<input name="classes" maxlength="140" placeholder="9, 42" inputmode="numeric"></label>'
            '<label class="pi121-champ">Recherche<select name="mode">%(modes)s</select></label></div>'
            '<p class="pi121-cases">%(cases_marque)s</p></fieldset>'
            '<fieldset data-pi121-pour="dessin" hidden><legend>Dessins et modèles</legend>'
            '<div class="pi121-ligne"><label class="pi121-champ">Titulaire<input name="titulaire" maxlength="120"></label>'
            '<label class="pi121-champ">Classe de Locarno<input name="locarno" maxlength="5" placeholder="14.04"></label></div>'
            '<p class="pi121-cases">%(cases_dessin)s</p></fieldset>'
            '<fieldset data-pi121-pour="brevet" hidden><legend>Brevets (OEB)</legend>'
            '<div class="pi121-ligne"><label class="pi121-champ">Numéro de publication<input name="numero_brevet" maxlength="30" placeholder="EP 1 000 000"></label>'
            '<label class="pi121-champ">Mots-clés (titre ou abrégé)<input name="mots" maxlength="200"></label>'
            '<label class="pi121-champ">Déposant<input name="deposant" maxlength="120"></label></div></fieldset>'
            '<fieldset data-pi121-pour="titre" hidden><legend>Suivi d’un titre</legend>'
            '<div class="pi121-ligne"><label class="pi121-champ">Office<select name="office">%(titre_offices)s</select></label>'
            '<label class="pi121-champ">Numéro<input name="numero" maxlength="30"></label></div></fieldset>'
            '<div class="pi121-actions"><button class="ax-btn" type="button" data-pi121="apercu">Voir ce qui part</button>'
            '<span class="pi121-statut" role="status" aria-live="polite" data-pi121-statut></span></div></form>'
            '<section class="pi121-apercu" data-pi121-apercu hidden aria-labelledby="pi121-apercu-titre"><h2 id="pi121-apercu-titre">Ce qui part</h2>'
            '<ul data-pi121-envois></ul><p class="ax-muted" data-pi121-note></p>'
            '<p class="pi121-sensible" data-pi121-sensible hidden><label><input type="checkbox" data-pi121-confirmer> Ces termes ressemblent à une donnée du '
            'cabinet (nom d’un client, référence d’un dossier) : je confirme expressément leur envoi.</label></p>'
            '<button class="ax-btn ax-btn-primary" type="button" data-pi121="lancer">Lancer la recherche</button></section>'
            '<section class="pi121-resultats" data-pi121-resultats hidden aria-labelledby="pi121-res-titre"><h2 id="pi121-res-titre">Pistes à vérifier</h2>'
            '<p class="pi121-avert" data-pi121-avert></p><div data-pi121-erreurs></div><ol class="pi121-liste" data-pi121-liste></ol>'
            '<div class="pi121-actions">%(ranger_btn)s<span class="pi121-statut" role="status" aria-live="polite" data-pi121-statut-res></span></div></section>'
            '%(opic_apres)s<section class="pi121-historique" aria-labelledby="pi121-hist-titre"><h2 id="pi121-hist-titre">Recherches récentes</h2><ul>%(hist)s</ul></section>'
            '</section>') % {
        'api': e(PREFIXE, quote=True), 'ranger': '1' if peut_ranger else '0', 'avert': e(AVERTISSEMENT), 'bandeau': bandeau, 'lignes': lignes,
        'prefix': e(prefix, quote=True), 'fam': e(FAMILLE[0], quote=True), 'dossiers': _options_dossiers(desk, owner, role, choisi), 'modes': classes,
        'ranger_btn': ('<button class="ax-btn" type="button" data-pi121="rattacher">Rattacher au dossier comme pièce datée</button>' if peut_ranger else
                       '<p class="ax-muted">Le rattachement au dossier est réservé aux avocats et aux administrateurs.</p>'),
        'hist': hist_html, 'intro': e(intro), 'cases_marque': cases('offices'), 'cases_dessin': cases('offices_dessin'), 'titre_offices': titre_offices,
        'opic_avant': _opic_html(pg) if pg['opic_en_premier'] else '', 'opic_apres': '' if pg['opic_en_premier'] else _opic_html(pg)}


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
    head = '<script defer src="%s/static/v56121-pi.js"></script>' % e(prefix, quote=True)
    if 'v56121-pi.css' not in BUNDLE:   # tant que la feuille n'est pas réunie (raccord BUNDLE), elle est servie à part
        head += '<link rel="stylesheet" href="%s/static/v56121-pi.css">' % e(prefix, quote=True)
    out = page_out(shell('Marques, dessins et modèles, brevets', corps, prefix, auth['csrf'], PAGE, head=head))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out


# ================================================================================================ Paramètres › Connexions API (carte)
def carte_html(desk, provider):
    spec = SPECS.get(provider)
    if not spec:
        return ''
    etapes = ''.join('<li>%s</li>' % e(x) for x in spec.get('etapes', ()))
    return (('<ol class="cx52-etapes">%s</ol>' % etapes) if etapes else '') + (
        '<p class="cx52-note">%s</p>' % e('Seuls les termes de la recherche partent vers l’office ; les identifiants restent au coffre. Résultats : pistes à vérifier, '
                                         'jamais une conclusion de disponibilité.'))


# ================================================================================================ routes
LECTURES = ('etat', 'historique')
ECRITURES = ('apercu', 'rechercher', 'rattacher', 'echeance')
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
    return role in ('avocat', 'administrateur') if action in ('rattacher', 'echeance') else True


def api(env, desk, auth, prefix, name, args, method):
    """``/api440/m56121/pi/<action>`` : ``etat``, ``historique`` (GET, trois rôles) ; ``apercu``, ``rechercher`` (POST, trois rôles) ;
    ``rattacher``, ``echeance`` (POST, avocat et administrateur ; dossier relu). CSRF, no-store, refus lisibles."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in LECTURES + ECRITURES:
            raise Stop('pi_introuvable')
        if not allowed(role, method, name):
            raise Stop('pi_role_insuffisant')
        if method in ('GET', 'HEAD'):
            if action == 'etat':
                dossier = ''
                if args.get('dossier'):
                    dossier = _dossier_visible(desk, owner, role, args.get('dossier'))
                return out({**etat_offices(desk), 'pistes_guidees': pistes_guidees(desk, dossier)})
            return out({'recherches': historique(desk, owner, role)})
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 16000:
            raise Stop('pi_requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        fn = {'apercu': apercu, 'rechercher': rechercher, 'rattacher': rattacher, 'echeance': inscrire_echeance}[action]
        return out(fn(desk, owner, role, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'pi_role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'pi_introuvable': '404 Not Found',
                  'introuvable': '404 Not Found', 'pi_recherche_introuvable': '404 Not Found', 'pi_requete_trop_longue': '413 Payload Too Large',
                  'mode_local_strict': '409 Conflict', 'pi_apercu_requis': '409 Conflict', 'pi_donnee_dossier_a_confirmer': '409 Conflict'}.get(code, '422 Unprocessable Entity')
        return out({'error': code, 'message': message(code)}, statut)
