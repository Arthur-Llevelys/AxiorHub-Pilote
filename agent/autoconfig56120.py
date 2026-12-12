"""5.6.120 (lot M) : messagerie réglée par l'adresse et le mot de passe — découverte des serveurs IMAP et SMTP, test, enregistrement.

L'administrateur saisit l'adresse de la boîte du cabinet et son mot de passe, puis « Trouver et tester ». AxiorHub cherche les serveurs,
s'y connecte (réception puis envoi, sans jamais envoyer de message) et n'enregistre qu'après un test réussi. Sinon : le motif en clair et
« Régler à la main » (formulaire de Paramètres prérempli).

Découverte (cahier 5.6.120, § 1, M1), dans cet ordre ; pour la réception et pour l'envoi, le premier résultat sûr l'emporte :
1. table intégrée des fournisseurs (``FOURNISSEURS``, aucune requête) : chaque valeur relevée sur la page d'aide officielle du fournisseur
   (adresse et date dans ``SOURCES``) ; un fournisseur dont la page officielle n'a pas pu être lue n'y figure pas ;
2. fichier publié par le domaine (format Thunderbird) : ``https://autoconfig.<domaine>/mail/config-v1.1.xml`` puis
   ``https://<domaine>/.well-known/autoconfig/mail/config-v1.1.xml`` ; HTTPS seulement, sans redirection, 64 Kio au plus, XML refusé s'il
   déclare une DTD ou une entité ; l'adresse n'est jamais envoyée (domaine seul) ;
3. DNS : SRV RFC 6186 / RFC 8314 (``_imaps._tcp``, ``_imap._tcp``, ``_submissions._tcp``, ``_submission._tcp``), puis MX : un MX chez un
   fournisseur de la table (OVH, Google, Microsoft 365, Infomaniak, Gandi) désigne ce fournisseur. Résolveur injectable (``RESOLVEUR``) ;
   sans bibliothèque DNS dans la bibliothèque standard de Python, un client DNS minimal (UDP, RFC 1035) interroge les serveurs DNS du
   système (``/etc/resolv.conf`` ; registre sous Windows) : aucune dépendance nouvelle ;
4. base publique de Mozilla (ISPDB, ``https://autoconfig.thunderbird.net/v1.1/<domaine>``) : domaine seul, après
   ``data_policy5689.exiger`` ; jamais en mode local strict (« IA locale uniquement »), même hérité ;
5. noms devinés : ``imap.`` / ``mail.`` (réception), ``smtp.`` / ``mail.`` (envoi), suivis du domaine.

Test (M2) : TLS implicite (993, 465) d'abord, sinon STARTTLS (143, 587) ; certificat vérifié par les autorités du système et
correspondant au nom du serveur ; le mot de passe ne part JAMAIS en clair (STARTTLS absent : refus avant LOGIN) ni vers un certificat
invalide ; une cible DNS SRV hors du domaine de l'adresse n'est essayée qu'après confirmation (une réponse DNS n'est pas authentifiée).
Réception : LOGIN puis LIST (dossiers spéciaux, RFC 6154 puis noms usuels) ; envoi : EHLO, (STARTTLS,) AUTH puis QUIT — jamais MAIL, RCPT
ni DATA. Provenance affichée : « fournisseur connu », « publié par votre domaine », « DNS », « Mozilla », « deviné ».

Échecs (M3) : mot de passe refusé, serveur injoignable, certificat invalide, mot de passe d'application exigé, connexion par mot de passe
désactivée chez le fournisseur, connexion chiffrée absente. Gmail : mot de passe d'application ou assistant Google (``gmail_simple56103``).
Microsoft 365 / Outlook.com : aucun mot de passe n'est essayé ; « Se connecter avec Microsoft » règle la boîte (serveurs, adresse, mode
``microsoft``, aucun secret) puis renvoie vers la connexion Microsoft du lot S2 (``messagerie_microsoft56120``).

Mot de passe : jamais conservé par ce module (ni base, ni journal, ni réponse) ; à l'enregistrement, ``config567.save`` le range dans le
coffre comme tout secret de Paramètres. Essais notés dans ``autoconfig56120_essais`` (serveurs, provenance, résultat), sans secret.
Écritures : administrateur seulement, CSRF, clé d'idempotence, révision de la configuration (409).
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import hashlib
import imaplib
import json
import os
from pathlib import Path
import random
import re
import smtplib
import socket
import ssl
import struct
import time
import uuid
from urllib.parse import urlsplit

from .common import Stop
from . import avocatfr56106 as af        # préréglage @avocat.fr et détection des dossiers spéciaux (RFC 6154 puis noms usuels)
from . import gmail_simple56103 as gs    # révision, champs cachés, dates, motif IMAP

PREFIXE = 'm56120/autoconfig/'
ROUTES_POST = ('trouver', 'enregistrer', 'preparer-microsoft')
CLE = re.compile(r'^[A-Za-z0-9-]{8,64}$')
HOTE = re.compile(r'^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$')
DELAI = 10                 # secondes par connexion de test
BUDGET = 90                # secondes pour tout le test (réception et envoi)
TAILLE_MAX = 64 * 1024     # fichier d'autoconfiguration
ESSAI_VALABLE = timedelta(minutes=30)
ISPDB = 'https://autoconfig.thunderbird.net/v1.1/'
DESTINATION_MOZILLA = 'mozilla_ispdb'
FINALITE = 'configuration_messagerie'
SECURITES = {'ssl': 'SSL/TLS (TLS implicite)', 'starttls': 'STARTTLS'}
PROVENANCES = {'table': 'fournisseur connu', 'domaine': 'publié par votre domaine', 'dns': 'DNS', 'mozilla': 'Mozilla', 'devine': 'deviné'}
ETAPES = {'table': 'Fournisseurs connus', 'domaine': 'Fichier publié par votre domaine', 'srv': 'DNS (enregistrements SRV)', 'mx': 'DNS (MX)',
          'mozilla': 'Base de Mozilla', 'devine': 'Noms usuels (imap., smtp., mail.)'}
INBOX = 'INBOX'

# Points d'injection (tests et parcours seulement ; jamais réglés en service) -------------------------------------------------------
RESOLVEUR = None           # objet avec .srv(nom) -> [(priorité, poids, port, cible)] et .mx(nom) -> [(préférence, hôte)]
LECTEUR_HTTPS = None       # fonction(url) -> octets ; lève Stop si absent
CONTEXTE_TLS = None        # ssl.SSLContext (autorité de test) ; défaut : contexte du système (common._contexte_tls)
REDIRECTIONS = {}          # {(hôte, port): (adresse, port)} : faux serveurs locaux ; le certificat reste vérifié pour « hôte »

# ------------------------------------------------------------------------------------------------ table des fournisseurs (M1, étape 1)
# Chaque valeur relevée sur la page d'aide officielle du fournisseur, le 2026-12-08 (avocat.fr : le 2026-11-16, lot P de la 5.6.106).
# Écartés faute de page officielle lisible : SFR (assistance inaccessible), La Poste (laposte.net : aucune page officielle trouvée),
# Ionos (serveurs publiés pour ionos.com seulement, MX non publiés) — l'autoconfiguration, le DNS, Mozilla ou les noms usuels prennent le relais.
SOURCES = {
    'avocatfr': ('https://auth.avocat.fr/deviceaccounts (aide du CNB, « paramètres imaps/smtps »)', '2026-11-16'),
    'gmail': ('https://knowledge.workspace.google.com/admin/sync/set-up-gmail-with-a-third-party-email-client ; MX : '
              'https://knowledge.workspace.google.com/admin/domains/set-up-mx-records-for-google-workspace', '2026-12-08'),
    'microsoft365': ('https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/pop3-and-imap4/pop3-and-imap4 ; MX : '
                     'https://learn.microsoft.com/en-us/microsoft-365/enterprise/external-domain-name-system-records', '2026-12-08'),
    'outlookcom': ('https://support.microsoft.com/fr-fr/office/paramètres-pop-imap-et-smtp-pour-outlook-com-d088b986-291d-42b8-9564-9c414e2aa040', '2026-12-08'),
    'ovh': ('https://docs.ovhcloud.com/en/guides/web-cloud/email-and-collaborative-solutions/mx-plan/email-generalities ; MX : '
            'https://docs.ovhcloud.com/en/guides/web-cloud/domains/dns-zone-mx', '2026-12-08'),
    'orange': ('https://assistance.orange.fr (« configurer l’accès à votre boîte mail Orange manuellement »)', '2026-12-08'),
    'free': ('https://assistance.free.fr/articles/609', '2026-12-08'),
    'infomaniak': ('https://www.infomaniak.com/en/support/faq/2427 ; MX : https://www.infomaniak.com/en/support/faq/2110', '2026-12-08'),
    'gandi': ('https://docs.gandi.net/en/gandimail/standard_email_settings/ ; MX : https://docs.gandi.net/en/domain_names/faq/record_types/mx_record.html', '2026-12-08'),
    'icloud': ('https://support.apple.com/fr-fr/102525', '2026-12-08'),
    'yahoo': ('https://help.yahoo.com/kb/SLN4075.html', '2026-12-08'),
    'gmx': ('https://support.gmx.fr/pop-imap/imap/server.html', '2026-12-08'),
}
ADRESSE_COMPLETE, PARTIE_LOCALE = '%EMAILADDRESS%', '%EMAILLOCALPART%'
# genre : 'microsoft' (connexion Microsoft, jamais de mot de passe), 'google' (mot de passe d'application ou assistant Google),
#         'applicatif' (mot de passe d'application propre au fournisseur), 'normal'.
FOURNISSEURS = (
    {'id': 'avocatfr', 'nom': 'avocat.fr (CNB)', 'domaines': ('avocat.fr',), 'mx': (), 'genre': 'applicatif',
     'imap': ((af.IMAP['host'], af.IMAP['port'], af.IMAP['security']),), 'smtp': ((af.SMTP['host'], af.SMTP['port'], af.SMTP['security']),)},
    {'id': 'gmail', 'nom': 'Gmail (Google)', 'domaines': ('gmail.com',), 'mx': ('smtp.google.com', 'aspmx.l.google.com', '.aspmx.l.google.com'),
     'genre': 'google', 'imap': (('imap.gmail.com', 993, 'ssl'),), 'smtp': (('smtp.gmail.com', 465, 'ssl'), ('smtp.gmail.com', 587, 'starttls'))},
    {'id': 'microsoft365', 'nom': 'Microsoft 365', 'domaines': (), 'mx': ('.mail.protection.outlook.com',), 'genre': 'microsoft',
     'imap': (('outlook.office365.com', 993, 'ssl'),), 'smtp': (('smtp.office365.com', 587, 'starttls'),)},
    {'id': 'outlookcom', 'nom': 'Outlook.com (Microsoft)', 'domaines': ('outlook.com', 'hotmail.com', 'live.com'), 'mx': (), 'genre': 'microsoft',
     'imap': (('outlook.office365.com', 993, 'ssl'),), 'smtp': (('smtp-mail.outlook.com', 587, 'starttls'),)},
    {'id': 'ovh', 'nom': 'OVHcloud (MX Plan)', 'domaines': (), 'mx': ('mx0.mail.ovh.net', 'mx1.mail.ovh.net'), 'genre': 'normal',
     'imap': (('ssl0.ovh.net', 993, 'ssl'),), 'smtp': (('ssl0.ovh.net', 465, 'ssl'),)},
    {'id': 'orange', 'nom': 'Orange', 'domaines': ('orange.fr',), 'mx': (), 'genre': 'normal',
     'imap': (('imap.orange.fr', 993, 'ssl'),), 'smtp': (('smtp.orange.fr', 465, 'ssl'),)},
    {'id': 'free', 'nom': 'Free', 'domaines': ('free.fr',), 'mx': (), 'genre': 'normal',
     'imap': (('imap.free.fr', 993, 'ssl'),), 'smtp': (('smtp.free.fr', 587, 'starttls'),)},
    {'id': 'infomaniak', 'nom': 'Infomaniak', 'domaines': (), 'mx': ('mta-gw.infomaniak.ch',), 'genre': 'normal',
     'imap': (('mail.infomaniak.com', 993, 'ssl'),), 'smtp': (('mail.infomaniak.com', 587, 'starttls'), ('mail.infomaniak.com', 465, 'ssl'))},
    {'id': 'gandi', 'nom': 'Gandi', 'domaines': (), 'mx': ('spool.mail.gandi.net', 'fb.mail.gandi.net'), 'genre': 'normal',
     'imap': (('mail.gandi.net', 993, 'ssl'),), 'smtp': (('mail.gandi.net', 465, 'ssl'), ('mail.gandi.net', 587, 'starttls'))},
    {'id': 'icloud', 'nom': 'iCloud (Apple)', 'domaines': ('icloud.com',), 'mx': (), 'genre': 'applicatif',
     'imap': (('imap.mail.me.com', 993, 'ssl'),), 'smtp': (('smtp.mail.me.com', 587, 'starttls'),),
     'identifiants_imap': (PARTIE_LOCALE, ADRESSE_COMPLETE)},   # Apple : « en général » la partie avant @, sinon l'adresse complète
    {'id': 'yahoo', 'nom': 'Yahoo', 'domaines': ('yahoo.com', 'yahoo.fr'), 'mx': (), 'genre': 'applicatif',
     'imap': (('imap.mail.yahoo.com', 993, 'ssl'),), 'smtp': (('smtp.mail.yahoo.com', 465, 'ssl'), ('smtp.mail.yahoo.com', 587, 'starttls'))},
    {'id': 'gmx', 'nom': 'GMX', 'domaines': ('gmx.fr', 'gmx.com'), 'mx': (), 'genre': 'normal',
     'imap': (('imap.gmx.com', 993, 'ssl'),), 'smtp': (('mail.gmx.com', 587, 'starttls'), ('mail.gmx.com', 465, 'ssl'))},
)
PAR_ID = {f['id']: f for f in FOURNISSEURS}
LIENS_APPLICATIF = {'avocatfr': af.LIEN_MOT_DE_PASSE, 'icloud': 'https://account.apple.com', 'yahoo': 'https://help.yahoo.com/kb/SLN15241.html'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS autoconfig56120_essais(id TEXT PRIMARY KEY, adresse TEXT NOT NULL, domaine TEXT NOT NULL, fournisseur TEXT NOT NULL DEFAULT '',
  genre TEXT NOT NULL DEFAULT 'normal', reglage TEXT NOT NULL DEFAULT '{}', etapes TEXT NOT NULL DEFAULT '[]', resultat TEXT NOT NULL,
  etape TEXT NOT NULL DEFAULT '', code TEXT NOT NULL DEFAULT '', dossiers TEXT NOT NULL DEFAULT '{}', secret_ref TEXT NOT NULL DEFAULT '',
  par TEXT NOT NULL DEFAULT '', quand TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS autoconfig56120_essais_quand ON autoconfig56120_essais(quand);
'''

MESSAGES = {
    'autoconfig_adresse_invalide': 'Adresse illisible : indiquez l’adresse complète de la boîte du cabinet (avec « @ » et le nom de domaine).',
    'autoconfig_mot_de_passe_requis': 'Saisissez le mot de passe de la boîte (ou son mot de passe d’application).',
    'autoconfig_mot_de_passe_illisible': 'Mot de passe illisible : collez-le sans retour à la ligne.',
    'autoconfig_aucun_serveur': 'Aucun serveur de messagerie n’a été trouvé pour ce domaine : réglez la messagerie à la main (serveurs indiqués par '
                                'votre hébergeur).',
    'autoconfig_mot_de_passe_refuse': 'Le serveur refuse l’adresse ou le mot de passe : vérifiez-les (majuscules, identifiant attendu par votre '
                                      'hébergeur), puis réessayez.',
    'autoconfig_mot_de_passe_application': 'Ce fournisseur exige un mot de passe d’application pour les logiciels de messagerie : créez-en un dans '
                                           'votre compte, puis saisissez-le ici à la place du mot de passe habituel.',
    'autoconfig_mot_de_passe_desactive': 'La connexion par mot de passe est désactivée chez ce fournisseur pour cette boîte (IMAP ou SMTP authentifié '
                                         'coupé) : activez-la dans les réglages de la boîte, ou utilisez la connexion proposée par le fournisseur.',
    'autoconfig_serveur_injoignable': 'Serveur de messagerie injoignable (nom inconnu, port fermé ou délai dépassé) : vérifiez la connexion Internet '
                                      'du serveur AxiorHub, ou réglez la messagerie à la main.',
    'autoconfig_certificat_invalide': 'Le certificat présenté par le serveur n’est pas valide pour son nom : connexion interrompue, le mot de passe '
                                      'n’a pas été transmis.',
    'autoconfig_chiffrement_absent': 'Le serveur ne propose pas de connexion chiffrée : le mot de passe n’a pas été transmis. Réglez la messagerie à '
                                     'la main avec un serveur chiffré (SSL/TLS ou STARTTLS).',
    'autoconfig_tls_echoue': 'La connexion chiffrée (SSL/TLS) a échoué : le mot de passe n’a pas été transmis.',
    'autoconfig_serveur_indisponible': 'Le serveur refuse la connexion pour l’instant : réessayez dans quelques minutes.',
    'autoconfig_smtp_sans_authentification': 'Le serveur d’envoi n’accepte pas d’authentification sur ce port : réglez l’envoi à la main.',
    'autoconfig_dossiers_illisibles': 'Connexion acceptée, mais la liste des dossiers n’a pas pu être lue : réessayez dans quelques minutes.',
    'autoconfig_brouillons_introuvables': 'Connexion acceptée, mais aucun dossier « Brouillons » n’a été trouvé : créez-le dans le webmail, puis '
                                          'relancez, ou réglez la messagerie à la main.',
    'autoconfig_microsoft': 'Boîte hébergée chez Microsoft (Microsoft 365 ou Outlook.com) : AxiorHub s’y connecte par la connexion Microsoft, sans '
                            'mot de passe. Aucun mot de passe n’a été transmis.',
    'autoconfig_confirmation_requise': 'Le DNS de votre domaine désigne un serveur hors de votre domaine : confirmez avant que le mot de passe '
                                       'lui soit transmis.',
    'autoconfig_essai_inconnu': 'Ce résultat a expiré ou n’existe plus : relancez « Trouver et tester ».',
    'autoconfig_essai_non_reussi': 'Seul un test réussi peut être enregistré : relancez « Trouver et tester ».',
    'autoconfig_essai_non_microsoft': 'Ce résultat ne concerne pas une boîte Microsoft.',
    'autoconfig_delai_depasse': 'Le test a pris trop de temps : serveurs trop lents ou injoignables. Réglez la messagerie à la main.',
    'messagerie_existante_remplacer': 'Une autre messagerie est déjà configurée pour le cabinet : cochez « Remplacer la messagerie actuelle » pour '
                                      'confirmer.',
    'configuration_modifiee_recharger': 'La configuration a été modifiée par un autre écran depuis l’affichage : rechargez la page, puis recommencez.',
    'cle_idempotence_requise': 'Page incomplète : rechargez-la.',
    'cle_idempotence_deja_utilisee': 'Cette demande a déjà été traitée avec d’autres valeurs : rechargez la page.',
    'role_insuffisant': 'Réglage réservé à l’administrateur du cabinet.', 'route_inconnue': 'Route inconnue.',
    'configuration_non_inscriptible': 'Le fichier de configuration n’est pas modifiable par le service : voir le guide d’installation.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'route_inconnue': '404 Not Found', 'configuration_modifiee_recharger': '409 Conflict',
           'cle_idempotence_deja_utilisee': '409 Conflict', 'autoconfig_essai_inconnu': '404 Not Found'}
# Motifs des étapes non tentées (affichés tels quels)
NON_TENTE = {'mode_local_strict': 'non consultée : mode local strict (« IA locale uniquement »)',
             'politique_illisible': 'non consultée : politique des données illisible',
             'prestataire_non_admis': 'non consultée : Mozilla n’est pas admis au registre des prestataires du cabinet',
             'destination_non_autorisee': 'non consulté : sortie refusée par la politique des données',
             'resolveur_absent': 'non consulté : aucun serveur DNS trouvé sur ce système'}
# Gravité des échecs : le motif affiché est le plus parlant rencontré
RANG = ('autoconfig_mot_de_passe_application', 'autoconfig_mot_de_passe_desactive', 'autoconfig_mot_de_passe_refuse', 'autoconfig_serveur_indisponible',
        'autoconfig_certificat_invalide', 'autoconfig_chiffrement_absent', 'autoconfig_tls_echoue', 'autoconfig_smtp_sans_authentification',
        'autoconfig_brouillons_introuvables', 'autoconfig_dossiers_illisibles', 'autoconfig_delai_depasse', 'autoconfig_serveur_injoignable')
ARRET = frozenset(RANG[:4])     # le serveur a répondu sur le mot de passe : on ne l'essaie pas ailleurs


def _now():
    return datetime.now(timezone.utc)


def ensure_schema(desk):
    """Création idempotente, au démarrage (``Desk``) seulement."""
    desk.db.executescript(SCHEMA)
    desk.db.commit()


def message(code):
    return MESSAGES.get(code) or af.message(code)


def _stop(code, etape=''):
    erreur = Stop(code)
    erreur.etape = etape
    return erreur


# ------------------------------------------------------------------------------------------------ contrôles
def normaliser_adresse(valeur):
    adresse = str(valeur or '').strip().lower()
    if len(adresse) > 254 or not gs.ADRESSE.fullmatch(adresse):
        raise Stop('autoconfig_adresse_invalide')
    domaine_de(adresse)
    return adresse


def domaine_de(adresse):
    """Domaine de l'adresse, en ASCII (IDNA), validé : jamais une adresse IP, ``localhost`` ni un nom sans point."""
    brut = str(adresse or '').rsplit('@', 1)[-1].strip().lower().rstrip('.')
    try:
        domaine = brut.encode('idna').decode('ascii')
    except UnicodeError:
        raise Stop('autoconfig_adresse_invalide') from None
    if not HOTE.fullmatch(domaine):
        raise Stop('autoconfig_adresse_invalide')
    return domaine


def normaliser_mot_de_passe(valeur):
    brut = str(valeur or '').strip()
    if not brut:
        raise Stop('autoconfig_mot_de_passe_requis')
    if len(brut) > 512 or any(ord(c) < 32 for c in brut):
        raise Stop('autoconfig_mot_de_passe_illisible')
    return brut


def _hote(valeur):
    h = str(valeur or '').strip().lower().rstrip('.')
    return h if HOTE.fullmatch(h) else ''


def _dans_domaine(hote, domaine):
    return hote == domaine or hote.endswith('.' + domaine)


# ------------------------------------------------------------------------------------------------ candidats
def candidat(hote, port, securite, provenance, identifiants=(ADRESSE_COMPLETE,), confiance=True, detail=''):
    return {'host': hote, 'port': int(port), 'security': securite, 'provenance': provenance, 'identifiants': list(identifiants),
            'confiance': bool(confiance), 'detail': detail}


def _depuis_fournisseur(f, provenance, detail=''):
    ids_imap = f.get('identifiants_imap') or (ADRESSE_COMPLETE,)
    return ([candidat(h, p, s, provenance, ids_imap, True, detail) for h, p, s in f['imap']],
            [candidat(h, p, s, provenance, (ADRESSE_COMPLETE,), True, detail) for h, p, s in f['smtp']])


def fournisseur_par_domaine(domaine):
    for f in FOURNISSEURS:
        if domaine in f['domaines']:
            return f
    return None


def fournisseur_par_mx(hote):
    h = str(hote or '').lower().rstrip('.')
    for f in FOURNISSEURS:
        for motif in f['mx']:
            if (motif.startswith('.') and h.endswith(motif)) or h == motif:
                return f
    return None


def _genre_par_hotes(imap, smtp):
    from .messagerie_microsoft56120 import hote_microsoft_imap, hote_microsoft_smtp
    if any(hote_microsoft_imap(c['host']) for c in imap) or any(hote_microsoft_smtp(c['host']) for c in smtp):
        return 'microsoft'
    if any(c['host'] in gs.HOTES_GMAIL for c in imap) or any(c['host'] == 'smtp.gmail.com' for c in smtp):
        return 'google'
    return 'normal'


def identifiant(modele, adresse):
    local, _, domaine = adresse.partition('@')
    return {ADRESSE_COMPLETE: adresse, PARTIE_LOCALE: local}.get(modele, adresse) if '%' in modele else (modele or adresse)


# ------------------------------------------------------------------------------------------------ étape 2 : fichier publié par le domaine
def _lire_https(url):
    if not str(url).startswith('https://'):
        raise Stop('https_obligatoire')
    if LECTEUR_HTTPS is not None:
        return LECTEUR_HTTPS(url)
    from .common import HTTP
    p = urlsplit(url)
    return HTTP('https://' + p.netloc, timeout=8).request('GET', url, limit=TAILLE_MAX)


def analyser_autoconfig(brut, adresse, provenance):
    """Fichier ``config-v1.1.xml`` (format Thunderbird) → (candidats IMAP, candidats SMTP). Refus : DTD, entité, taille, XML illisible
    (→ ([], [])). Serveurs « plain » ignorés ; un serveur qui n'admet que OAuth2 est marqué ``oauth`` (jamais de mot de passe)."""
    import xml.etree.ElementTree as ET
    if not isinstance(brut, (bytes, bytearray)) or len(brut) > TAILLE_MAX:
        return [], []
    tete = bytes(brut).lower()
    if b'<!doctype' in tete or b'<!entity' in tete or b'<!element' in tete or b'<!attlist' in tete:
        return [], []
    try:
        racine = ET.fromstring(bytes(brut))
    except ET.ParseError:
        return [], []
    domaine = adresse.partition('@')[2]
    local = adresse.partition('@')[0]
    imap, smtp = [], []

    def texte(noeud, nom):
        x = noeud.find(nom)
        return (x.text or '').strip() if x is not None and x.text else ''

    def remplir(valeur):
        return valeur.replace('%EMAILDOMAIN%', domaine).replace('%EMAILLOCALPART%', local).replace('%EMAILADDRESS%', adresse)

    for fournisseur in racine.iter('emailProvider'):
        for balise, genre, cible in (('incomingServer', 'imap', imap), ('outgoingServer', 'smtp', smtp)):
            for s in fournisseur.findall(balise):
                if (s.get('type') or '').lower() != genre:
                    continue
                hote = _hote(remplir(texte(s, 'hostname')))
                socket_type = texte(s, 'socketType').upper()
                securite = {'SSL': 'ssl', 'STARTTLS': 'starttls'}.get(socket_type)
                try:
                    port = int(texte(s, 'port'))
                except ValueError:
                    continue
                if not hote or not securite or not 1 <= port <= 65535:
                    continue
                methodes = {(a.text or '').strip().lower() for a in s.findall('authentication')}
                modele = texte(s, 'username') or ADRESSE_COMPLETE
                ids = (modele,) if modele in (ADRESSE_COMPLETE, PARTIE_LOCALE) else (ADRESSE_COMPLETE,)
                c = candidat(hote, port, securite, provenance, ids, True)
                if methodes and methodes <= {'oauth2'}:
                    c['oauth'] = True          # connexion par jeton seulement : jamais de mot de passe vers ce serveur
                cible.append(c)
        break                                       # un seul fournisseur par fichier
    return imap[:4], smtp[:4]


def urls_domaine(domaine):
    return ('https://autoconfig.%s/mail/config-v1.1.xml' % domaine, 'https://%s/.well-known/autoconfig/mail/config-v1.1.xml' % domaine)


# ------------------------------------------------------------------------------------------------ étape 3 : DNS (client minimal, RFC 1035)
TYPES = {'MX': 15, 'SRV': 33}


def _encoder_nom(nom):
    out = b''
    for partie in nom.strip('.').split('.'):
        brut = partie.encode('ascii')
        if not 0 < len(brut) < 64:
            raise ValueError('nom')
        out += bytes([len(brut)]) + brut
    return out + b'\0'


def _lire_nom(donnees, pos):
    etiquettes, sauts, fin = [], 0, None
    while True:
        if pos >= len(donnees):
            raise ValueError('tronque')
        n = donnees[pos]
        if n & 0xC0 == 0xC0:
            if pos + 1 >= len(donnees) or sauts > 20:
                raise ValueError('pointeur')
            if fin is None:
                fin = pos + 2
            pos = ((n & 0x3F) << 8) | donnees[pos + 1]
            sauts += 1
            continue
        if n == 0:
            return '.'.join(etiquettes), (fin if fin is not None else pos + 1)
        etiquettes.append(donnees[pos + 1:pos + 1 + n].decode('ascii', 'replace').lower())
        pos += 1 + n


def requete_dns(nom, qtype, ident):
    return struct.pack('>HHHHHH', ident, 0x0100, 1, 0, 0, 0) + _encoder_nom(nom) + struct.pack('>HH', TYPES[qtype], 1)


def analyser_dns(donnees, ident, qtype):
    """Réponse DNS → enregistrements (SRV : (priorité, poids, port, cible) ; MX : (préférence, hôte)). NXDOMAIN : []. Autre erreur : ValueError."""
    if len(donnees) < 12:
        raise ValueError('court')
    rid, drapeaux, qd, an, _ns, _ar = struct.unpack('>HHHHHH', donnees[:12])
    if rid != ident or not drapeaux & 0x8000:
        raise ValueError('identifiant')
    if drapeaux & 0x0200:
        raise ValueError('tronque')
    rcode = drapeaux & 0x000F
    if rcode == 3:
        return []
    if rcode:
        raise ValueError('rcode')
    pos = 12
    for _ in range(qd):
        _, pos = _lire_nom(donnees, pos)
        pos += 4
    out = []
    for _ in range(min(an, 50)):
        _, pos = _lire_nom(donnees, pos)
        rtype, _classe, _ttl, longueur = struct.unpack('>HHIH', donnees[pos:pos + 10])
        pos += 10
        rdata = pos
        pos += longueur
        if rtype != TYPES[qtype]:
            continue
        if qtype == 'SRV':
            prio, poids, port = struct.unpack('>HHH', donnees[rdata:rdata + 6])
            cible, _ = _lire_nom(donnees, rdata + 6)
            out.append((prio, poids, port, cible))
        else:
            pref, = struct.unpack('>H', donnees[rdata:rdata + 2])
            hote, _ = _lire_nom(donnees, rdata + 2)
            out.append((pref, hote))
    return out


def serveurs_dns_systeme():
    """Serveurs DNS du système : ``/etc/resolv.conf`` (Linux, macOS) ou registre (Windows). Adresses IP seulement, trois au plus."""
    import ipaddress
    trouves = []
    if os.name == 'nt':
        try:
            import winreg
            base = r'SYSTEM\CurrentControlSet\Services\Tcpip\Parameters'
            cles = [base] + [base + r'\Interfaces\\' + n for n in _sous_cles(winreg, base + r'\Interfaces')]
            for chemin in cles:
                for valeur in ('NameServer', 'DhcpNameServer'):
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, chemin) as k:
                            trouves += re.split(r'[\s,]+', str(winreg.QueryValueEx(k, valeur)[0] or ''))
                    except OSError:
                        continue
        except ImportError:
            pass
    else:
        try:
            for ligne in Path('/etc/resolv.conf').read_text(encoding='utf-8', errors='replace').splitlines():
                parties = ligne.split()
                if len(parties) >= 2 and parties[0] == 'nameserver':
                    trouves.append(parties[1].split('%')[0])
        except OSError:
            pass
    out = []
    for t in trouves:
        try:
            ip = str(ipaddress.ip_address(t.strip()))
        except ValueError:
            continue
        if ip not in out:
            out.append(ip)
    return out[:3]


def _sous_cles(winreg, chemin):
    noms = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, chemin) as k:
            i = 0
            while i < 64:
                try:
                    noms.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    return noms


class ResolveurUDP:
    """Résolveur minimal : requête UDP vers les serveurs DNS du système (ou ``serveurs`` : [(ip, port)]), réponse contrôlée (identifiant,
    question, adresse d'origine). Aucune dépendance ; aucune résolution récursive faite ici."""

    def __init__(self, serveurs=None, delai=3):
        self.serveurs = list(serveurs) if serveurs is not None else [(ip, 53) for ip in serveurs_dns_systeme()]
        self.delai = delai

    def _demander(self, nom, qtype):
        if not self.serveurs:
            raise Stop('resolveur_absent')
        for ip, port in self.serveurs:
            ident = random.SystemRandom().randrange(1, 65535)
            famille = socket.AF_INET6 if ':' in ip else socket.AF_INET
            s = socket.socket(famille, socket.SOCK_DGRAM)
            try:
                s.settimeout(self.delai)
                s.sendto(requete_dns(nom, qtype, ident), (ip, port))
                fin = time.monotonic() + self.delai
                while time.monotonic() < fin:
                    donnees, origine = s.recvfrom(4096)
                    if origine[0] != ip:
                        continue
                    try:
                        return analyser_dns(donnees, ident, qtype)
                    except ValueError as ex:
                        if str(ex) == 'identifiant':
                            continue
                        break
            except OSError:
                continue
            finally:
                s.close()
        return []

    def srv(self, nom):
        return self._demander(nom, 'SRV')

    def mx(self, nom):
        return self._demander(nom, 'MX')


def _resolveur():
    return RESOLVEUR if RESOLVEUR is not None else ResolveurUDP()


class _Requete:
    """Description d'une requête DNS pour ``sorties56113.noter`` (même journal que ``common.HTTP``) : service imposé, taille de la question."""
    service56113 = 'dns_messagerie'

    def __init__(self, volume):
        self.volume56113 = volume


class ResolveurJournalise:
    """Chaque question SRV ou MX est inscrite au journal des sorties (``sorties56113``) : nom interrogé (domaine, préfixé pour SRV), type,
    nombre de réponses ou erreur ; jamais l'adresse complète ni le mot de passe. Une panne du journal ne bloque rien."""

    def __init__(self, resolveur, config):
        self.resolveur, self.config = resolveur, config or {}

    def _noter(self, qtype, nom, decision, resultat):
        try:
            from .sorties56113 import contexte, noter
            with contexte(fonction='DNS %s — configuration de la messagerie : %s' % (qtype, resultat)):
                noter(self.config, _Requete(len(requete_dns(nom, qtype, 0))), 'DNS', 'dns://%s' % nom, None, decision)
        except Exception:   # noqa: BLE001 — le journal ne bloque ni n'ouvre aucune requête
            pass

    def _demander(self, qtype, nom):
        try:
            reponses = list(getattr(self.resolveur, qtype.lower())(nom) or ())
        except Stop as refus:
            self._noter(qtype, nom, 'refus', 'non envoyée (%s)' % str(refus).split(':')[0])
            raise
        except (OSError, ValueError):
            self._noter(qtype, nom, 'admis', 'erreur (délai dépassé ou réponse illisible)')
            raise
        self._noter(qtype, nom, 'admis', '%d réponse(s)' % len(reponses) if reponses else 'aucune réponse')
        return reponses

    def srv(self, nom):
        return self._demander('SRV', nom)

    def mx(self, nom):
        return self._demander('MX', nom)


SRV = (('_imaps._tcp', 'imap', 'ssl'), ('_imap._tcp', 'imap', 'starttls'), ('_submissions._tcp', 'smtp', 'ssl'), ('_submission._tcp', 'smtp', 'starttls'))


def chercher_srv(resolveur, domaine):
    imap, smtp = [], []
    for prefixe, genre, securite in SRV:
        try:
            reponses = resolveur.srv('%s.%s' % (prefixe, domaine))
        except (OSError, ValueError):
            reponses = []
        for prio, poids, port, cible in sorted(reponses or (), key=lambda r: (r[0], -r[1])):
            hote = _hote(cible)
            if not hote or not 1 <= int(port) <= 65535:     # cible « . » : service explicitement absent (RFC 2782)
                continue
            (imap if genre == 'imap' else smtp).append(candidat(hote, port, securite, 'dns', (ADRESSE_COMPLETE,), _dans_domaine(hote, domaine),
                                                                prefixe + '.' + domaine))
    return imap[:4], smtp[:4]


# ------------------------------------------------------------------------------------------------ étape 4 : Mozilla (domaine seul)
def mozilla_refus(desk):
    """'' si la base de Mozilla peut être consultée ; sinon le motif. Jamais en mode local strict, même hérité de « IA locale uniquement »."""
    from . import data_policy5689 as dp
    cfg = getattr(desk, 'c', None) or {}
    try:
        if dp.charger(cfg.get('state_dir'))['mode'] == 'local_strict':
            return 'mode_local_strict'
    except dp.PolitiqueIllisible:
        return 'politique_illisible'
    try:
        dp.exiger(cfg, 'recherche_web', DESTINATION_MOZILLA, finalite=FINALITE, local=False)
    except Stop as refus:
        return str(refus).split(':')[0]
    return ''


# ------------------------------------------------------------------------------------------------ découverte (M1)
def decouvrir(desk, adresse):
    """Rend {'fournisseur', 'nom', 'genre', 'imap': [...], 'smtp': [...], 'etapes': [(étape, texte)]}. Aucune connexion aux serveurs de
    messagerie ici ; aucune adresse envoyée (domaine seul)."""
    domaine = domaine_de(adresse)
    etapes = []
    out = {'fournisseur': '', 'nom': '', 'genre': 'normal', 'imap': [], 'smtp': [], 'domaine': domaine}

    def completer(imap, smtp, etape, texte):
        if imap and not out['imap']:
            out['imap'] = imap
        if smtp and not out['smtp']:
            out['smtp'] = smtp
        etapes.append((etape, texte))
        return bool(out['imap'] and out['smtp'])

    def fini():
        out['etapes'] = etapes
        if out['genre'] == 'normal':
            out['genre'] = _genre_par_hotes(out['imap'], out['smtp'])
        return out

    # 1. table intégrée
    f = fournisseur_par_domaine(domaine)
    if f:
        out.update(fournisseur=f['id'], nom=f['nom'], genre=f['genre'])
        completer(*_depuis_fournisseur(f, 'table'), 'table', 'trouvé : %s' % f['nom'])
        return fini()
    etapes.append(('table', 'aucun'))
    # 2. fichier publié par le domaine (HTTPS seulement)
    texte = 'aucun fichier'
    for url in urls_domaine(domaine):
        try:
            brut = _lire_https(url)
        except Stop as refus:
            if str(refus).split(':')[0] == 'destination_non_autorisee':
                texte = NON_TENTE['destination_non_autorisee']
                break
            continue
        imap, smtp = analyser_autoconfig(brut, adresse, 'domaine')
        if imap or smtp:
            texte = 'trouvé (%s)' % urlsplit(url).netloc
            if completer(imap, smtp, 'domaine', texte):
                return fini()
            texte = None
            break
    if texte:
        etapes.append(('domaine', texte))
    # 3. DNS : SRV puis MX
    try:
        resolveur = ResolveurJournalise(_resolveur(), getattr(desk, 'c', None))
        imap, smtp = chercher_srv(resolveur, domaine)
        if completer(imap, smtp, 'srv', 'trouvé' if imap or smtp else 'aucun'):
            return fini()
        try:
            mx = sorted(resolveur.mx(domaine) or ())
        except (OSError, ValueError):
            mx = []
        f = next((fournisseur_par_mx(h) for _, h in mx if fournisseur_par_mx(h)), None)
        if f:
            out.update(fournisseur=f['id'], nom=f['nom'], genre=f['genre'])
            if completer(*_depuis_fournisseur(f, 'dns', 'MX'), 'mx', 'MX chez %s' % f['nom']):
                return fini()
        else:
            etapes.append(('mx', 'aucun fournisseur connu' if mx else 'aucun'))
    except Stop as refus:
        etapes.append(('srv', NON_TENTE.get(str(refus).split(':')[0], 'non consulté')))
    # 4. Mozilla (domaine seul)
    refus = mozilla_refus(desk)
    if refus:
        from .data_policy5689 import MOTIFS
        etapes.append(('mozilla', NON_TENTE.get(refus) or ('non consultée : ' + MOTIFS.get(refus, refus))))
    else:
        try:
            imap, smtp = analyser_autoconfig(_lire_https(ISPDB + domaine), adresse, 'mozilla')
        except Stop:
            imap, smtp = [], []
        if completer(imap, smtp, 'mozilla', 'trouvé' if imap or smtp else 'aucun'):
            return fini()
    # 5. noms usuels
    devine_imap = [candidat('%s.%s' % (p, domaine), port, s, 'devine') for p in ('imap', 'mail') for port, s in ((993, 'ssl'), (143, 'starttls'))]
    devine_smtp = [candidat('%s.%s' % (p, domaine), port, s, 'devine') for p in ('smtp', 'mail') for port, s in ((465, 'ssl'), (587, 'starttls'))]
    completer(devine_imap, devine_smtp, 'devine', 'essayés')
    return fini()


# ------------------------------------------------------------------------------------------------ connexions de test (M2)
def _contexte():
    if CONTEXTE_TLS is not None:
        return CONTEXTE_TLS
    from .common import _contexte_tls
    return _contexte_tls()


def _tcp(hote, port, delai):
    cible = REDIRECTIONS.get((hote, int(port)), (hote, int(port)))
    return socket.create_connection(cible, timeout=delai)


class _IMAPS(imaplib.IMAP4_SSL):
    def _create_socket(self, timeout):
        return self.ssl_context.wrap_socket(_tcp(self.host, self.port, timeout), server_hostname=self.host)


class _IMAP(imaplib.IMAP4):
    def _create_socket(self, timeout):
        return _tcp(self.host, self.port, timeout)


class _SMTP(smtplib.SMTP):
    def _get_socket(self, host, port, timeout):
        return _tcp(host, port, timeout)


class _SMTPS(smtplib.SMTP_SSL):
    def _get_socket(self, host, port, timeout):
        return self.context.wrap_socket(_tcp(host, port, timeout), server_hostname=self._host)


def _cause_reseau(erreur):
    if isinstance(erreur, ssl.SSLCertVerificationError):
        return 'autoconfig_certificat_invalide'
    if isinstance(erreur, ssl.SSLError):
        return 'autoconfig_tls_echoue'
    return 'autoconfig_serveur_injoignable'


def classer_refus(texte, genre='normal'):
    t = str(texte or '').lower()
    if 'application-specific password' in t or 'app password' in t or 'application specific password' in t or '5.7.9' in t:
        return 'autoconfig_mot_de_passe_application'
    if ('basic authentication' in t or 'logindisabled' in t or 'imap access is disabled' in t or 'not enabled for imap' in t
            or 'imap is disabled' in t or 'smtpclientauthentication is disabled' in t or '5.7.139' in t or 'authentication is disabled' in t):
        return 'autoconfig_mot_de_passe_desactive'
    if '[unavailable]' in t or 'temporarily unavailable' in t or 'try again later' in t or '[inuse]' in t:
        return 'autoconfig_serveur_indisponible'
    return 'autoconfig_mot_de_passe_refuse'


def essayer_imap(c, adresse, mot_de_passe, genre='normal'):
    """Connexion chiffrée, LOGIN (un ou deux identifiants), LIST : rend (identifiant retenu, dossiers spéciaux). Lève ``Stop`` (code clair).
    Le mot de passe n'est remis qu'après la poignée de main TLS (certificat vérifié pour le nom)."""
    from .common import release_before_network
    from .setup import mailbox_names
    release_before_network('imap')
    try:
        if c['security'] == 'ssl':
            conn = _IMAPS(c['host'], c['port'], ssl_context=_contexte(), timeout=DELAI)
        else:
            conn = _IMAP(c['host'], c['port'], timeout=DELAI)
            if 'STARTTLS' not in conn.capabilities:
                try:
                    conn.shutdown()
                except OSError:
                    pass
                raise _stop('autoconfig_chiffrement_absent', 'imap')
            conn.starttls(ssl_context=_contexte())
    except Stop:
        raise
    except (OSError, imaplib.IMAP4.error, ssl.SSLError) as erreur:
        raise _stop(_cause_reseau(erreur), 'imap') from None
    try:
        if 'LOGINDISABLED' in conn.capabilities:
            raise _stop('autoconfig_mot_de_passe_desactive', 'imap')
        retenu, code = '', ''
        for modele in c['identifiants'][:2]:
            nom = identifiant(modele, adresse)
            try:
                statut, _ = conn.login(nom, mot_de_passe)
            except imaplib.IMAP4.error as erreur:
                code = classer_refus(erreur, genre)
                if code != 'autoconfig_mot_de_passe_refuse':
                    break
                continue
            except OSError:
                raise _stop('autoconfig_serveur_injoignable', 'imap') from None
            if statut == 'OK':
                retenu = nom
                break
            code = 'autoconfig_mot_de_passe_refuse'
        if not retenu:
            if code == 'autoconfig_mot_de_passe_refuse' and genre in ('google', 'applicatif'):
                code = 'autoconfig_mot_de_passe_application'
            raise _stop(code or 'autoconfig_mot_de_passe_refuse', 'imap')
        try:
            dossiers = af.dossiers_speciaux(mailbox_names(gs._Boite(conn)))
        except (Stop, imaplib.IMAP4.error, OSError):
            raise _stop('autoconfig_dossiers_illisibles', 'imap') from None
        if 'drafts' not in dossiers:
            raise _stop('autoconfig_brouillons_introuvables', 'imap')
        return retenu, dossiers
    finally:
        try:
            conn.logout()
        except (imaplib.IMAP4.error, OSError, AttributeError):
            pass


def essayer_smtp(c, adresse, mot_de_passe, genre='normal'):
    """EHLO, (STARTTLS,) AUTH puis QUIT : jamais MAIL, RCPT ni DATA (aucun message envoyé). Rend l'identifiant retenu."""
    from .common import release_before_network
    release_before_network('smtp')
    client = None
    try:
        if c['security'] == 'ssl':
            client = _SMTPS(c['host'], c['port'], timeout=DELAI, context=_contexte())
            client.ehlo()
        else:
            client = _SMTP(c['host'], c['port'], timeout=DELAI)
            client.ehlo()
            if not client.has_extn('starttls'):
                raise _stop('autoconfig_chiffrement_absent', 'smtp')
            client.starttls(context=_contexte())
            client.ehlo()
        if not client.has_extn('auth'):
            raise _stop('autoconfig_smtp_sans_authentification', 'smtp')
        nom = identifiant(c['identifiants'][0] if c['identifiants'] else ADRESSE_COMPLETE, adresse)
        client.login(nom, mot_de_passe)
        return nom
    except Stop:
        raise
    except smtplib.SMTPAuthenticationError as erreur:
        texte = '%s %s' % (erreur.smtp_code, erreur.smtp_error.decode('utf-8', 'replace') if isinstance(erreur.smtp_error, bytes) else erreur.smtp_error)
        code = classer_refus(texte, genre)
        if code == 'autoconfig_mot_de_passe_refuse' and genre in ('google', 'applicatif'):
            code = 'autoconfig_mot_de_passe_application'
        raise _stop(code, 'smtp') from None
    except smtplib.SMTPNotSupportedError:
        raise _stop('autoconfig_smtp_sans_authentification', 'smtp') from None
    except smtplib.SMTPResponseException as erreur:
        raise _stop('autoconfig_serveur_indisponible' if 400 <= int(erreur.smtp_code or 0) < 500 else 'autoconfig_mot_de_passe_refuse', 'smtp') from None
    except (smtplib.SMTPException, OSError, ssl.SSLError) as erreur:
        raise _stop(_cause_reseau(erreur), 'smtp') from None
    finally:
        if client is not None:
            try:
                client.quit()
            except (smtplib.SMTPException, OSError):
                try:
                    client.close()
                except OSError:
                    pass


def _pire(codes):
    for code in RANG:
        if code in codes:
            return code
    return 'autoconfig_serveur_injoignable'


def tester(decouverte, adresse, mot_de_passe, horloge=time.monotonic):
    """Réception puis envoi, sur les candidats dans l'ordre. Un refus du mot de passe arrête (aucun autre serveur ne le reçoit). Rend
    {'imap': candidat retenu, 'smtp': candidat retenu, 'dossiers'} ou lève ``Stop`` (code le plus parlant, ``etape``)."""
    fin = horloge() + BUDGET
    genre = decouverte.get('genre', 'normal')
    retenus = {}
    for etape, fonction in (('imap', essayer_imap), ('smtp', essayer_smtp)):
        codes = []
        for c in decouverte[etape]:
            if horloge() > fin:
                codes.append('autoconfig_delai_depasse')
                break
            if c.get('oauth'):                 # serveur à jeton seulement (OAuth2) : le mot de passe ne lui est jamais remis
                codes.append('autoconfig_mot_de_passe_desactive')
                continue
            try:
                res = fonction(c, adresse, mot_de_passe, genre)
            except Stop as erreur:
                code = str(erreur).split(':')[0]
                codes.append(code)
                if code in ARRET:
                    break
                continue
            if etape == 'imap':
                retenus['imap'] = dict(c, identifiant=res[0])
                retenus['dossiers'] = res[1]
            else:
                retenus['smtp'] = dict(c, identifiant=res)
            break
        if etape not in retenus:
            raise _stop(_pire(codes) if codes else 'autoconfig_aucun_serveur', etape)
    return retenus


# ------------------------------------------------------------------------------------------------ état et écritures
def _public(c):
    return {k: c.get(k) for k in ('host', 'port', 'security', 'provenance', 'detail', 'identifiant')} if c else None


def _vue(c):
    if not c:
        return None
    return {'host': c['host'], 'port': c['port'], 'security': c['security'], 'securite': SECURITES.get(c['security'], c['security']),
            'provenance': c.get('provenance', ''), 'origine': PROVENANCES.get(c.get('provenance', ''), ''), 'identifiant': c.get('identifiant', '')}


def _etapes_vue(etapes):
    return [{'etape': ETAPES.get(k, k), 'resultat': v} for k, v in etapes]


def _noter(desk, adresse, d, resultat, reglage=None, etape='', code='', dossiers=None, par=''):
    ident = uuid.uuid4().hex
    desk.db.execute('INSERT INTO autoconfig56120_essais(id,adresse,domaine,fournisseur,genre,reglage,etapes,resultat,etape,code,dossiers,par,quand) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, adresse, d['domaine'], d.get('fournisseur', ''), d.get('genre', 'normal'), json.dumps(reglage or {}, ensure_ascii=False),
                     json.dumps(d.get('etapes', []), ensure_ascii=False), resultat, etape, code, json.dumps(dossiers or {}, ensure_ascii=False),
                     str(par)[:120], _now().isoformat(timespec='seconds')))
    desk.db.commit()
    desk.audit('autoconfig56120_essai', {'domaine': d['domaine'], 'fournisseur': d.get('fournisseur', ''), 'resultat': resultat, 'etape': etape, 'code': code})
    return ident


def _essai(desk, ident):
    row = desk.db.execute('SELECT * FROM autoconfig56120_essais WHERE id=?', (str(ident or '')[:64],)).fetchone()
    if not row:
        raise Stop('autoconfig_essai_inconnu')
    try:
        quand = datetime.fromisoformat(row['quand'])
    except ValueError:
        raise Stop('autoconfig_essai_inconnu') from None
    if _now() - quand > ESSAI_VALABLE:
        raise Stop('autoconfig_essai_inconnu')
    out = dict(row)
    for cle in ('reglage', 'dossiers', 'etapes'):
        try:
            out[cle] = json.loads(out[cle] or '{}')
        except ValueError:
            out[cle] = {}
    return out


def _mail(desk):
    return dict(desk.c.get('mail') or {})


def _smtp_cfg(desk):
    mail = _mail(desk)
    return dict(mail.get('smtp') or desk.c.get('smtp') or {})


def autre_messagerie(desk, adresse=''):
    """Une messagerie réelle est-elle déjà réglée pour une autre adresse ? (valeurs d'exemple ignorées)"""
    mail = _mail(desk)
    hote, utilisateur = str(mail.get('host') or ''), str(mail.get('username') or '').strip().lower()
    if not hote or 'example.com' in hote or mail.get('enabled') is False or not utilisateur:
        return False                     # messagerie désactivée ou jamais réglée : rien à remplacer
    return utilisateur != adresse


def manuel(adresse, d=None, retenus=None):
    """Valeurs (sans secret) pour préremplir le formulaire de Paramètres (``data-config567``)."""
    domaine = adresse.partition('@')[2]
    i = (retenus or {}).get('imap') or ((d or {}).get('imap') or [None])[0] or candidat('imap.' + domaine, 993, 'ssl', 'devine')
    s = (retenus or {}).get('smtp') or ((d or {}).get('smtp') or [None])[0] or candidat('smtp.' + domaine, 465, 'ssl', 'devine')
    return {'mail.host': i['host'], 'mail.port': i['port'], 'mail.security': i['security'], 'mail.username': i.get('identifiant') or identifiant(
        (i.get('identifiants') or [ADRESSE_COMPLETE])[0], adresse), 'mail.from_address': adresse, 'smtp.enabled': True, 'smtp.host': s['host'],
        'smtp.port': s['port'], 'smtp.security': s['security'], 'smtp.username': s.get('identifiant') or adresse, 'smtp.from_address': adresse}


def _liens(prefix, d, code=''):
    out = []
    if d.get('genre') == 'google':
        out.append({'libelle': 'Mot de passe d’application ou assistant Google', 'href': prefix + '/parametres?rubrique=connexions#gmail56103'})
    lien = LIENS_APPLICATIF.get(d.get('fournisseur', ''))
    if lien and code in ('autoconfig_mot_de_passe_application', 'autoconfig_mot_de_passe_refuse'):
        out.append({'libelle': 'Créer un mot de passe d’application (%s)' % PAR_ID[d['fournisseur']]['nom'], 'href': lien, 'externe': True})
    return out


def trouver(desk, prefix, owner, role, data):
    """« Trouver et tester » : découverte puis test réel ; rien n'est enregistré dans la configuration."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    adresse = normaliser_adresse(data.get('adresse'))
    d = decouvrir(desk, adresse)
    base = {'noreload': True, 'adresse': adresse, 'fournisseur': d.get('nom', ''), 'genre': d['genre'], 'etapes': _etapes_vue(d['etapes']),
            'remplacer_requis': autre_messagerie(desk, adresse)}
    if d['genre'] == 'microsoft':
        reglage = {'imap': _public(dict(d['imap'][0], identifiant=adresse)) if d['imap'] else None,
                   'smtp': _public(dict(d['smtp'][0], identifiant=adresse)) if d['smtp'] else None}
        ident = _noter(desk, adresse, d, 'microsoft', reglage, par=owner)
        return dict(base, ok=False, resultat='microsoft', essai=ident, error='autoconfig_microsoft', message=message('autoconfig_microsoft'),
                    imap=_vue(reglage['imap']), smtp=_vue(reglage['smtp']),
                    microsoft=prefix + '/parametres?rubrique=connexions#messagerie56120')
    if not d['imap'] or not d['smtp']:
        ident = _noter(desk, adresse, d, 'echec', code='autoconfig_aucun_serveur', par=owner)
        return dict(base, ok=False, resultat='echec', essai=ident, error='autoconfig_aucun_serveur', message=message('autoconfig_aucun_serveur'),
                    manuel=manuel(adresse, d))
    confirmes = {str(h).lower() for h in (data.get('confirmer') or []) if isinstance(h, str)}
    a_confirmer = sorted({c['host'] for c in d['imap'] + d['smtp'] if not c['confiance'] and c['host'] not in confirmes})
    if a_confirmer:   # aucune connexion tant que la personne n'a pas confirmé : le mot de passe n'est pas transmis
        return dict(base, ok=False, resultat='a_confirmer', error='autoconfig_confirmation_requise', message=message('autoconfig_confirmation_requise'),
                    hotes=a_confirmer, imap=_vue(d['imap'][0]), smtp=_vue(d['smtp'][0]), manuel=manuel(adresse, d))
    mot_de_passe = normaliser_mot_de_passe(data.get('mot_de_passe'))
    try:
        retenus = tester(d, adresse, mot_de_passe)
    except Stop as erreur:
        code, etape = str(erreur).split(':')[0], getattr(erreur, 'etape', '')
        ident = _noter(desk, adresse, d, 'echec', etape=etape, code=code, par=owner)
        return dict(base, ok=False, resultat='echec', essai=ident, error=code, etape=etape, message=message(code), liens=_liens(prefix, d, code),
                    imap=_vue(d['imap'][0]), smtp=_vue(d['smtp'][0]), manuel=manuel(adresse, d))
    reglage = {'imap': _public(retenus['imap']), 'smtp': _public(retenus['smtp'])}
    ident = _noter(desk, adresse, d, 'ok', reglage, dossiers=retenus['dossiers'], par=owner)
    return dict(base, ok=True, resultat='ok', essai=ident, imap=_vue(retenus['imap']), smtp=_vue(retenus['smtp']), dossiers=retenus['dossiers'],
                manuel=manuel(adresse, d, retenus),
                message='Connexion réussie : réception (IMAP) et envoi (SMTP) acceptés. %s. Aucun message n’a été envoyé et rien n’est encore '
                        'enregistré : cliquez sur « Enregistrer ».' % af._phrase_dossiers(retenus['dossiers']))


def _sauver(desk, env, valeurs, revision):
    from .config567 import save
    resultat = save(desk, {'revision': revision, 'values': valeurs}, env)
    try:   # configuration en mémoire alignée sur le fichier enregistré
        cfg = json.loads(Path(env['axiorhub.config_path']).read_text(encoding='utf-8'))
        for section in ('mail', 'smtp'):
            gardes = {k.split('.', 1)[1]: v for k, v in valeurs.items() if k.startswith(section + '.') and not k.endswith('password_file')}
            gardes['password_file'] = str(((cfg.get(section) or {}).get('password_file')) or (desk.c.get(section) or {}).get('password_file') or '')
            desk.c.setdefault(section, {}).update(gardes)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return resultat


def enregistrer(desk, env, owner, role, data):
    """Test refait sur les serveurs trouvés (mot de passe renvoyé par la page, jamais conservé), puis enregistrement par ``config567``."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    essai = _essai(desk, data.get('essai'))
    if essai['resultat'] != 'ok':
        raise Stop('autoconfig_essai_non_reussi')
    revision = gs._revision(data)
    adresse = essai['adresse']
    if autre_messagerie(desk, adresse) and data.get('remplacer') is not True:
        raise Stop('messagerie_existante_remplacer')
    mot_de_passe = normaliser_mot_de_passe(data.get('mot_de_passe'))
    i, s = essai['reglage']['imap'], essai['reglage']['smtp']
    d = {'imap': [dict(i, identifiants=[i['identifiant']], confiance=True)], 'smtp': [dict(s, identifiants=[s['identifiant']], confiance=True)],
         'genre': essai['genre']}
    retenus = tester(d, adresse, mot_de_passe)          # le serveur a pu changer depuis : rien n'est enregistré sans un test réussi
    dossiers = retenus['dossiers']
    valeurs = {'mail.enabled': True, 'mail.host': i['host'], 'mail.port': i['port'], 'mail.security': i['security'], 'mail.username': i['identifiant'],
               'mail.authentification': 'mot_de_passe', 'mail.inbox': INBOX, 'mail.drafts': dossiers['drafts'], 'mail.from_address': adresse,
               'smtp.enabled': True, 'smtp.host': s['host'], 'smtp.port': s['port'], 'smtp.security': s['security'], 'smtp.username': s['identifiant'],
               'smtp.from_address': adresse, 'mail.password_file': mot_de_passe, 'smtp.password_file': mot_de_passe}
    if dossiers.get('sent'):
        valeurs['mail.sent'] = dossiers['sent']
    resultat = _sauver(desk, env, valeurs, revision)
    ref = str((desk.c.get('mail') or {}).get('password_file') or '')
    desk.db.execute('UPDATE autoconfig56120_essais SET secret_ref=? WHERE id=?', (ref, essai['id']))
    desk.db.commit()
    desk.audit('autoconfig56120_enregistre', {'domaine': essai['domaine'], 'fournisseur': essai['fournisseur'], 'imap': i['host'], 'smtp': s['host'],
                                              'revision': resultat.get('revision')})
    return {'ok': True, 'revision': resultat.get('revision'), 'dossiers': dossiers,
            'message': ('Messagerie %s enregistrée : réception par %s, envoi par %s (toujours sur votre confirmation explicite). %s. Le mot de passe est '
                        'rangé dans le coffre.' % (adresse, i['host'], s['host'], af._phrase_dossiers(dossiers)))}


def preparer_microsoft(desk, env, owner, role, data):
    """Boîte Microsoft : serveurs, adresse et mode « connexion Microsoft » enregistrés, AUCUN secret ; la connexion se fait ensuite dans la
    section du lot S2 (``#messagerie56120``)."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    essai = _essai(desk, data.get('essai'))
    if essai['resultat'] != 'microsoft':
        raise Stop('autoconfig_essai_non_microsoft')
    revision = gs._revision(data)
    adresse = essai['adresse']
    if autre_messagerie(desk, adresse) and data.get('remplacer') is not True:
        raise Stop('messagerie_existante_remplacer')
    i = essai['reglage'].get('imap') or {'host': 'outlook.office365.com', 'port': 993, 'security': 'ssl'}
    s = essai['reglage'].get('smtp') or {'host': 'smtp.office365.com', 'port': 587, 'security': 'starttls'}
    valeurs = {'mail.enabled': True, 'mail.host': i['host'], 'mail.port': i['port'], 'mail.security': i['security'], 'mail.username': adresse,
               'mail.authentification': 'microsoft', 'mail.inbox': INBOX, 'mail.from_address': adresse,
               'smtp.enabled': True, 'smtp.host': s['host'], 'smtp.port': s['port'], 'smtp.security': s['security'], 'smtp.username': adresse,
               'smtp.from_address': adresse}
    resultat = _sauver(desk, env, valeurs, revision)
    desk.audit('autoconfig56120_microsoft', {'domaine': essai['domaine'], 'revision': resultat.get('revision')})
    return {'ok': True, 'revision': resultat.get('revision'), 'aller': '/parametres?rubrique=connexions#messagerie56120',
            'message': 'Boîte %s réglée pour la connexion Microsoft (aucun mot de passe). Étape suivante : « Se connecter avec Microsoft pour la '
                       'messagerie ».' % adresse}


# ------------------------------------------------------------------------------------------------ routes /api440/m56120/autoconfig/*
def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return role == 'administrateur' and method == 'POST' and route in ROUTES_POST


def _out(value, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(value, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    try:
        return _api(env, desk, auth, prefix, name, args, method)
    except Stop as erreur:
        code = str(erreur).split(':')[0]
        corps = {'error': code, 'message': message(code)}
        if getattr(erreur, 'etape', ''):
            corps['etape'] = erreur.etape
        return _out(corps, STATUTS.get(code, '400 Bad Request'))


def _api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from .assistant56103 import recu, garder
    owner, role = actor(env)
    route = name.split('?', 1)[0][len(PREFIXE):] if name.startswith(PREFIXE) else ''
    if route not in ROUTES_POST or method != 'POST':
        raise Stop('route_inconnue')
    if role != 'administrateur':
        raise Stop('role_insuffisant')       # contrôle avant tout corps
    from .web440 import check_post
    data = check_post(env, auth)
    if route == 'trouver':                   # simple vérification : toujours refaite, jamais rejouée depuis un reçu
        return _out(trouver(desk, prefix, owner, role, data))
    cle = str(data.get('cle') or '')
    if not CLE.fullmatch(cle):
        raise Stop('cle_idempotence_requise')
    publics = {k: v for k, v in data.items() if k not in ('mot_de_passe', 'cle')}    # empreinte SANS le mot de passe (jamais conservé, même haché)
    empreinte = hashlib.sha256(json.dumps([route, publics], sort_keys=True, default=str).encode()).hexdigest()
    ancien = recu(desk, owner, 'autoconfig/' + route, cle, empreinte)
    if ancien is not None:
        return _out(ancien)
    out = (enregistrer if route == 'enregistrer' else preparer_microsoft)(desk, env, owner, role, data)
    garder(desk, owner, 'autoconfig/' + route, cle, empreinte, out)
    return _out(out)


# ------------------------------------------------------------------------------------------------ présentation
def _champ(nom, libelle, valeur='', type_='text', aide='', auto='off', extra=''):
    ident = 'ac120-%s-%s' % (nom, uuid.uuid4().hex[:8])
    return ('<div class="ui89-champ"><label for="%s">%s</label><input id="%s" name="%s" type="%s" value="%s" autocomplete="%s"%s%s>%s</div>') % (
        ident, e(libelle), ident, e(nom, quote=True), e(type_, quote=True), e(valeur, quote=True), e(auto, quote=True),
        (' aria-describedby="%s-a"' % ident) if aide else '', extra, ('<span class="ui89-aide" id="%s-a">%s</span>' % (ident, e(aide))) if aide else '')


def etat_texte(desk):
    mail = _mail(desk)
    hote = str(mail.get('host') or '')
    if not hote or 'example.com' in hote or mail.get('enabled') is False:
        return 'absent', 'Aucune messagerie n’est encore réglée pour le cabinet.'
    return 'ok', 'Messagerie actuelle : %s (réception par %s).' % (str(mail.get('username') or '—'), hote)


def section_html(desk, prefix, owner, role, env=None, guide=False):
    """Carte « Messagerie : adresse et mot de passe » (Paramètres › Connexions et étape « Messagerie » du guide). Aucun appel réseau au
    rendu, aucune écriture."""
    env = env or {}
    titre = '<h2 id="autoconfig56120-t">Messagerie : adresse et mot de passe</h2>' if not guide else '<h3 id="autoconfig56120-t">Messagerie : adresse et mot de passe</h3>'
    statut, phrase = etat_texte(desk)
    corps = '<p class="%s" role="status">%s</p>' % ('ax-muted', e(phrase))
    corps += ('<p>Saisissez l’adresse de la boîte du cabinet et son mot de passe : AxiorHub trouve les serveurs de réception (IMAP) et d’envoi '
              '(SMTP), les teste sans envoyer de message, et n’enregistre qu’après un test réussi.</p>')
    if role != 'administrateur':
        corps += '<p class="ax-muted">Réglage du cabinet : demandez à l’administrateur de le faire.</p>'
        return '<section class="ax-card" id="autoconfig56120" aria-labelledby="autoconfig56120-t">%s%s</section>' % (titre, corps)
    remplacer = ('<div class="ui89-champ ac120-remplacer"><label class="m5-check"><input type="checkbox" name="remplacer"> <span>Remplacer la '
                 'messagerie actuelle</span></label></div>') if autre_messagerie(desk) else ''
    corps += ('<form class="ac120-form" data-ac120="trouver" novalidate>%s%s%s%s%s<div class="cx96-boutons"><button class="ax-btn" type="submit">Trouver '
              'et tester</button></div></form>') % (
        gs._cache('revision', gs._revision_config(env, desk)), gs._cache('cle', uuid.uuid4().hex),
        _champ('adresse', 'Adresse de la boîte', '', 'email', '', 'username', ' required placeholder="Adresse complète de la boîte"'),
        _champ('mot_de_passe', 'Mot de passe', '', 'password', 'Gmail, iCloud, Yahoo, avocat.fr : mot de passe d’application. Microsoft 365 et '
               'Outlook.com : aucun mot de passe (connexion Microsoft).', 'current-password'), remplacer)
    corps += '<div class="ac120-resultat" role="status" aria-live="polite"></div>'
    corps += ('<details class="ac120-ordre"><summary>Comment AxiorHub cherche les serveurs</summary><ol><li>Fournisseurs connus (avocat.fr, Gmail, '
              'Microsoft 365, Outlook.com, OVHcloud, Orange, Free, Infomaniak, Gandi, iCloud, Yahoo, GMX) : aucune requête.</li><li>Fichier de '
              'configuration publié par votre domaine (HTTPS seulement).</li><li>DNS de votre domaine (SRV, puis MX).</li><li>Base publique de '
              'Mozilla : le nom de domaine seul, jamais l’adresse ; jamais en mode local strict.</li><li>Noms usuels (imap., smtp., mail.).</li></ol>'
              '<p class="ax-muted">Le mot de passe n’est transmis qu’au serveur trouvé, par une connexion chiffrée dont le certificat correspond à '
              'son nom ; il n’est jamais conservé par la recherche. À l’enregistrement, il est rangé dans le coffre.</p></details>')
    return ('<section class="ax-card" id="autoconfig56120" aria-labelledby="autoconfig56120-t" data-ac120-guide="%s">%s%s'
            '<script defer src="%s"></script></section>') % ('1' if guide else '0', titre, corps, e(prefix + '/static/v56120-autoconfig.js', quote=True))


def carte_guide(desk, env, prefix, admin=False, owner=''):
    """Carte de l'étape « Messagerie » du guide de mise en service (``guide5631.CARTES['autoconfig']``), en tête de l'étape."""
    from .web567 import actor
    owner = owner or actor(env or {})[0]
    return '<section class="g5631-sub ac120-guide">%s</section>' % section_html(desk, prefix, owner, 'administrateur' if admin else 'avocat', env, guide=True)


carte_guide.avec_compte = True   # guide5631._carte : le compte de la personne est transmis
