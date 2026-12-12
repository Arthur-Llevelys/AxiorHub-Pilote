"""5.6.120 (lots G et S1) : assistants pas à pas pour l'application Google et l'application Microsoft Entra DU CABINET.

Décisions du cabinet (2026-12-08, confirmant celle du 15/11/2026) : aucune application Google commune ni secret Google dans le code ; chaque
cabinet crée SA propre application. L'assistant prépare chaque valeur à copier, ouvre la bonne page de la console, vérifie ce qui peut
l'être, et traduit les erreurs de Google ou de Microsoft en action précise. Captures d'écran non reproduites (les consoles changent) : textes
et liens seulement, avec la date de leur relecture (``RELU``).

Une étape par écran, dans l'ordre ; une étape n'est « faite » qu'après sa vérification (format d'un identifiant, choix enregistré, réponse
d'essai de Google ou de Microsoft) ou, pour ce qui ne peut être lu que dans la console du cabinet, la confirmation de la personne : ces
étapes-là sont revérifiées pour de bon par l'essai de connexion final.

Google (``GOOGLE``) — application ``google5697`` (Gmail et agenda) :
1. ``cas`` : Google Workspace du cabinet (audience « Interne » : aucune vérification Google) ou Gmail grand public (« Externe », en
   production, sous 100 utilisateurs : écran d'avertissement seulement) ; Gmail par OAuth seulement si le cabinet le choisit ;
2. ``projet`` : lien direct ; nom proposé ; identifiant du projet collé (format vérifié) → liens suivants propres à ce projet ;
3. ``api`` : API Google Calendar (et API Gmail si choisie) : liens directs ; vérifié par l'appel d'essai final ;
4. ``consentement`` : nom de l'application, adresse d'assistance, domaine autorisé, audience, portées EXACTES demandées par AxiorHub
   (``google5697.PORTEES`` : agenda, et Gmail seulement si choisi) ;
5. ``identifiant`` : serveur → « Application Web » et **adresse de retour exacte de ce serveur** (configuration, ou origine configurée de
   l'interface : jamais l'en-tête Host) avec « Copier » ; poste → « Application de bureau », rien à déclarer ;
6. ``coller`` : identifiant et secret collés ; le secret part au coffre par l'enregistrement commun des réglages (``config567.save``), jamais
   affiché ensuite ; essai immédiat auprès de Google (un code volontairement invalide : ``invalid_grant`` prouve que le client et son secret
   sont reconnus, ``invalid_client`` qu'ils ne le sont pas ; aucun accès obtenu) ;
7. ``verifier`` : connexion d'essai (``google5697.demarrer``, usage « agenda ») puis lecture de la liste des agendas ; chaque erreur
   traduite (``redirect_uri_mismatch`` → adresse exacte à ajouter ; API non activée → lien ; refus de l'administrateur Workspace → texte à
   lui transmettre ; ``org_internal``, mode « Test »…).

Microsoft (``MICROSOFT``) — application publique ``microsoft56103`` (aucun secret) :
1. ``inscription`` : lien direct (Entra › Inscriptions d'applications › Nouvelle inscription), nom proposé, types de comptes ;
2. ``plateforme`` : « Applications mobiles et de bureau », adresse de retour ``http://localhost/axiorhub/microsoft-retour`` (Copier),
   « Autoriser les flux de clients publics » ;
3. ``autorisations`` : Microsoft Graph délégué (``microsoft56103.BASE`` + ``CAPACITES`` choisies) et, pour la messagerie sans mot de passe
   (lot S2), Office 365 Exchange Online ``IMAP.AccessAsUser.All`` et ``SMTP.Send`` ; jamais ``Mail.Send`` ;
4. ``coller`` : identifiant d'application (GUID) collé → ``microsoft56103.client_id`` (prioritaire sur l'application intégrée) ;
   essai immédiat : demande d'un code d'appareil jamais utilisé (application inconnue → AADSTS700016, flux publics refusés…) ;
5. ``verifier`` : connexion d'essai (poste : page Microsoft et retour localhost ; serveur : voir ``transfert_poste56120``) ; erreurs AADSTS
   traduites.

Sorties réseau de l'assistant (essais) : ``data_policy5689.exiger`` (outil ``connexion_compte``, destinations ``google_oauth`` /
``microsoft_entra``) ; transport des modules ``google5697`` / ``microsoft56103`` (origines fixes, faux serveurs en essai).
"""
import json
import re
from urllib.parse import quote, urlsplit

from .common import Stop

RELU = '2026-12-08'
CONSOLE = 'https://console.cloud.google.com'
ENTRA = 'https://entra.microsoft.com'
CLE = {'google': 'assistant56120:google', 'microsoft': 'assistant56120:microsoft'}
GOOGLE = ('cas', 'projet', 'api', 'consentement', 'identifiant', 'coller', 'verifier')
MICROSOFT = ('inscription', 'plateforme', 'autorisations', 'coller', 'verifier')
TITRES = {'cas': 'Votre compte Google', 'projet': 'Créer le projet', 'api': 'Activer les API', 'consentement': 'Écran de consentement',
          'identifiant': 'Créer l’identifiant OAuth', 'coller': 'Coller l’identifiant', 'verifier': 'Vérifier',
          'inscription': 'Inscrire l’application', 'plateforme': 'Plateforme et adresse de retour', 'autorisations': 'Autorisations'}
PROJET = re.compile(r'^[a-z][a-z0-9-]{4,28}[a-z0-9]$')
CLIENT_GOOGLE = re.compile(r'^[0-9]{6,30}-[a-z0-9]{16,64}\.apps\.googleusercontent\.com$')
GUID = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')
CODE_ESSAI = 'axiorhub-verification-sans-acces'
MESSAGES = {
    'assistant56120_etape_inconnue': 'Étape inconnue : rechargez la page.',
    'assistant56120_etape_precedente': 'Terminez d’abord l’étape précédente.',
    'assistant56120_cas_invalide': 'Choisissez Google Workspace ou Gmail grand public.',
    'assistant56120_projet_invalide': 'Identifiant de projet non reconnu : il figure sous le nom du projet dans la console (6 à 30 caractères : '
                                      'minuscules, chiffres, tirets ; par exemple axiorhub-pilote-123456).',
    'assistant56120_confirmation_requise': 'Cochez la case une fois l’étape faite dans la console.',
    'assistant56120_client_google_invalide': 'Identifiant du client non reconnu : copiez-le en entier depuis la console Google (rubrique Clients).',
    'assistant56120_secret_invalide': 'Secret du client non reconnu : copiez-le d’un seul tenant depuis la console (Clients › votre client).',
    'assistant56120_client_microsoft_invalide': 'Identifiant d’application non reconnu : c’est un GUID (Entra › votre application › Vue d’ensemble › '
                                                'ID d’application (client)).',
    'assistant56120_adresse_serveur_http': 'L’adresse configurée de ce serveur n’est pas en HTTPS : Google refuse une adresse de retour en HTTP '
                                           'hors d’un poste. Ouvrez AxiorHub par son adresse https habituelle.',
    'assistant56120_adresse_serveur_inconnue': 'Adresse publique de ce serveur inconnue : renseignez l’adresse de retour dans Paramètres › Google (Gmail), '
                                               'ou ouvrez AxiorHub par son adresse https habituelle.',
    'assistant56120_google_injoignable': 'Google injoignable pour le moment : réessayez plus tard.',
    'assistant56120_microsoft_injoignable': 'Microsoft injoignable pour le moment : réessayez plus tard.',
    'assistant56120_role': 'Réservé à l’administrateur du cabinet.',
}
# erreurs affichées par Google (page d'erreur ou retour) ou rendues par ses API → action précise
ERREURS_GOOGLE = {
    'redirect_uri_mismatch': 'Google ne connaît pas l’adresse de retour de ce serveur. Dans la console (Clients › votre client › URI de redirection '
                             'autorisés), ajoutez exactement : %s — puis enregistrez et recommencez (quelques minutes peuvent être nécessaires).',
    'invalid_client': 'Identifiant ou secret du client non reconnu par Google : recopiez-les depuis la console (Clients › votre client), ou ajoutez '
                      'un nouveau secret au client et collez-le.',
    'unauthorized_client': 'Ce client n’est pas du bon type : sur un serveur, « Application Web » ; sur un poste, « Application de bureau ».',
    'deleted_client': 'Ce client OAuth a été supprimé dans la console : créez-en un nouveau (étape 5) et collez son identifiant.',
    'disabled_client': 'Ce client OAuth est désactivé dans la console : réactivez-le ou créez-en un nouveau.',
    'invalid_grant': 'Identifiant et secret reconnus par Google.',
    'access_denied': 'Accès refusé sur la page Google : soit vous avez cliqué « Annuler », soit l’application est en mode « Test » et votre adresse '
                     'n’est pas parmi les utilisateurs test (console › Audience : ajoutez-la, ou « Publier l’application »).',
    'admin_policy_enforced': 'L’administrateur Google Workspace du cabinet bloque cette application. Transmettez-lui le texte ci-dessous.',
    'org_internal': 'L’application est « Interne » : seuls les comptes de l’organisation Google Workspace du cabinet peuvent se connecter. '
                    'Connectez-vous avec un compte du cabinet, ou passez l’audience en « Externe ».',
    'invalid_scope': 'Une autorisation demandée n’est pas reconnue : vérifiez que l’API correspondante est activée pour ce projet (étape 3).',
    'SERVICE_DISABLED': 'L’API Google Calendar n’est pas activée pour ce projet : ouvrez %s puis cliquez « Activer » ; réessayez après '
                        'quelques minutes.',
    'accessNotConfigured': 'L’API Google Calendar n’est pas activée pour ce projet : ouvrez %s puis cliquez « Activer » ; réessayez après '
                           'quelques minutes.',
    'insufficientPermissions': 'Google n’a pas accordé l’accès à l’agenda : reconnectez en cochant l’accès à l’agenda sur la page Google.',
    'google_reconnexion_requise': 'Autorisation retirée ou expirée chez Google : reconnectez.',
}
ERREURS_MICROSOFT = {
    'AADSTS700016': 'Microsoft ne trouve pas cette application : vérifiez l’ID d’application (client) collé, et que l’application est inscrite '
                    'pour « Comptes dans un annuaire organisationnel quelconque » (multilocataire).',
    'AADSTS50011': 'L’adresse de retour n’est pas déclarée : dans Entra › votre application › Authentification › « Applications mobiles et de '
                   'bureau », ajoutez exactement http://localhost/axiorhub/microsoft-retour.',
    'AADSTS50194': 'L’application est réservée à votre annuaire : dans Entra › Authentification › Types de comptes pris en charge, choisissez '
                   '« Comptes dans un annuaire organisationnel quelconque (multilocataire) ».',
    'AADSTS7000218': 'Les flux de clients publics ne sont pas autorisés : dans Entra › Authentification › Paramètres avancés, réglez « Autoriser '
                     'les flux de clients publics » sur Oui.',
    'AADSTS65001': 'Le consentement n’a pas encore été donné : reconnectez et acceptez, ou demandez à l’administrateur Microsoft 365 de consentir '
                   'pour l’organisation (texte ci-dessous).',
    'AADSTS90094': 'Un administrateur Microsoft 365 doit donner son consentement pour l’organisation : transmettez-lui le texte ci-dessous.',
    'AADSTS65004': 'Vous avez refusé le consentement sur la page Microsoft : rien n’a été relié.',
    'AADSTS50105': 'Votre compte n’est pas affecté à cette application : demandez à l’administrateur de vous l’attribuer (Entra › Applications '
                   'd’entreprise › Utilisateurs et groupes).',
    'AADSTS53003': 'Une stratégie d’accès conditionnel bloque la connexion depuis cet appareil : voyez avec l’administrateur Microsoft 365.',
    'AADSTS50020': 'Ce compte n’appartient pas à l’annuaire de l’application : connectez-vous avec un compte du cabinet.',
    'invalid_client': 'Les flux de clients publics ne sont pas autorisés, ou l’application attend un secret : réglez « Autoriser les flux de '
                      'clients publics » sur Oui (Entra › Authentification).',
    'unauthorized_client': 'Microsoft refuse ce type de connexion pour l’application : vérifiez la plateforme « Applications mobiles et de bureau » '
                           'et les flux de clients publics.',
}


def message(code):
    return MESSAGES.get(code, '')


def _etat(desk, quel):
    v = desk.settings(CLE[quel], {}) or {}
    return v if isinstance(v, dict) else {}


def _garder(desk, quel, etat):
    desk.setting(CLE[quel], etat)


def _exiger_sortie(desk, destination):
    from . import data_policy5689 as dp
    dp.exiger(getattr(desk, 'c', None) or {}, 'connexion_compte', destination, finalite='connexion_compte', local=False)


# ================================================================================================ Google
def poste(desk):
    from .google5697 import poste_local
    return poste_local(desk.c) is not None


def adresse_retour_google(desk, auth):
    """Adresse de retour exacte de CE serveur pour ``google5697`` : réglage existant (``google5697.redirect_uri`` si utilisable), sinon
    calculée depuis l'origine CONFIGURÉE de l'interface (``auth['origin']`` + préfixe) ; sur un poste, l'adresse de bouclage calculée.
    Rend ``(adresse, provenance)`` ; provenance ``configuree``, ``calculee`` (poste) ou ``origine`` (serveur, à enregistrer)."""
    from . import google5697 as gg
    brute = str((desk.c.get('google5697') or {}).get('redirect_uri') or '')
    try:
        return gg.adresse_retour(desk.c, brute, gg.RETOUR, gg.CHEMIN_POSTE)
    except Stop:
        pass
    origine = str((auth or {}).get('origin') or '').rstrip('/')
    p = urlsplit(origine)
    if not p.scheme or not p.hostname or p.path not in ('', '/') or p.query or p.fragment:
        raise Stop('assistant56120_adresse_serveur_inconnue')
    if p.scheme != 'https':
        raise Stop('assistant56120_adresse_serveur_http')
    prefixe = str((auth or {}).get('prefix') or '/agent-courriel').rstrip('/')
    if not re.fullmatch(r'(/[A-Za-z0-9._-]+)*', prefixe):
        raise Stop('assistant56120_adresse_serveur_inconnue')
    return origine + prefixe + gg.CHEMIN_POSTE, 'origine'


def domaine_autorise(adresse):
    """Domaine à déclarer dans « Domaines autorisés » : domaine enregistré de l'adresse de retour (deux derniers éléments, trois pour un
    suffixe en deux parties courant : .co.uk, .com.au…). Vide pour une adresse de bouclage (poste)."""
    hote = (urlsplit(adresse).hostname or '').lower()
    if not hote or hote in ('127.0.0.1', '::1', 'localhost') or re.fullmatch(r'[0-9.]+|[0-9a-f:]+', hote):
        return ''
    parties = hote.split('.')
    n = 3 if len(parties) >= 3 and parties[-2] in ('co', 'com', 'org', 'net', 'gouv', 'ac', 'asso') and len(parties[-1]) == 2 else 2
    return '.'.join(parties[-n:])


def portees_google(gmail):
    from .google5697 import PORTEES
    caps = ['agenda.lecture', 'agenda.ecriture'] + (['gmail.lecture', 'gmail.brouillons'] if gmail else [])
    return [PORTEES[c] for c in caps]


def _lien(chemin, projet):
    return CONSOLE + chemin + ('?project=' + quote(projet, safe='') if projet else '')


def liens_google(projet, gmail):
    out = {'projet': CONSOLE + '/projectcreate', 'api_agenda': _lien('/apis/library/calendar-json.googleapis.com', projet),
           'marque': _lien('/auth/branding', projet), 'audience': _lien('/auth/audience', projet), 'portees': _lien('/auth/scopes', projet),
           'client': _lien('/auth/clients/create', projet), 'clients': _lien('/auth/clients', projet)}
    if gmail:
        out['api_gmail'] = _lien('/apis/library/gmail.googleapis.com', projet)
    return out


def texte_admin_workspace(client_id=''):
    return ('Bonjour,\n\nPour que le cabinet utilise AxiorHub Pilote avec son agenda Google, merci d’autoriser son application dans la console '
            'd’administration Google Workspace (admin.google.com) : Sécurité › Accès et contrôle des données › Commandes des API › Gérer l’accès '
            'des applications tierces › Configurer une nouvelle application, identifiant client : %s — puis « Approuvée » (ou « Fiable »).\n\n'
            'Portées demandées : agenda (événements) et, si le cabinet l’a choisi, Gmail en lecture et brouillons ; jamais d’envoi direct ni de '
            'modification de la boîte.\n\nMerci.') % (client_id or '(identifiant du client OAuth du cabinet)')


def valeurs_google(desk, auth):
    """Valeurs à copier préparées (aucun secret)."""
    e = _etat(desk, 'google')
    gmail = bool(e.get('gmail'))
    try:
        adresse, provenance = adresse_retour_google(desk, auth)
        erreur_adresse = ''
    except Stop as ex:
        adresse, provenance, erreur_adresse = '', '', str(ex)
    cabinet = str(desk.settings('cabinet5631:cabinet', '') or '').strip()[:60]
    contact = str((desk.c.get('mail') or {}).get('from_address') or '')
    return {'nom_projet': 'axiorhub-pilote', 'nom_application': ('AxiorHub Pilote · ' + cabinet) if cabinet else 'AxiorHub Pilote du cabinet',
            'assistance': contact, 'contact': contact, 'domaine': domaine_autorise(adresse) if provenance != 'calculee' else '',
            'audience': 'Interne' if e.get('cas') == 'workspace' else 'Externe', 'portees': portees_google(gmail),
            'type_client': 'Application de bureau' if provenance == 'calculee' else 'Application Web', 'adresse_retour': adresse,
            'provenance_adresse': provenance, 'erreur_adresse': erreur_adresse, 'gmail': gmail, 'poste': provenance == 'calculee',
            'liens': liens_google(str(e.get('projet') or ''), gmail), 'relu': RELU}


def etat_google(desk, auth):
    e = _etat(desk, 'google')
    faites = [x for x in e.get('faites') or [] if x in GOOGLE]
    courante = next((x for x in GOOGLE if x not in faites), GOOGLE[-1])
    from . import google5697 as gg
    conf = gg.etat_configuration(desk, 'agenda')
    return {'etapes': [{'id': x, 'titre': TITRES[x], 'faite': x in faites} for x in GOOGLE], 'courante': e.get('vue') if e.get('vue') in GOOGLE else courante,
            'cas': e.get('cas', ''), 'gmail': bool(e.get('gmail')), 'projet': e.get('projet', ''), 'configure': bool(conf.get('configure')),
            'client': conf.get('client', ''), 'essai': e.get('essai') or {}, 'valeurs': valeurs_google(desk, auth)}


def _precedentes_faites(etapes, faites, etape):
    i = etapes.index(etape)
    return all(x in faites for x in etapes[:i])


def avancer_google(desk, auth, etape, donnees):
    """Valide une étape (vérification propre à l'étape) et passe à la suivante. ``donnees`` : champs de l'écran, jamais un secret ici."""
    if etape not in GOOGLE or etape in ('coller', 'verifier'):
        raise Stop('assistant56120_etape_inconnue')
    e = _etat(desk, 'google')
    faites = [x for x in e.get('faites') or [] if x in GOOGLE]
    if not _precedentes_faites(GOOGLE, faites, etape):
        raise Stop('assistant56120_etape_precedente')
    if etape == 'cas':
        cas = str(donnees.get('cas') or '')
        if cas not in ('workspace', 'grand_public'):
            raise Stop('assistant56120_cas_invalide')
        e.update(cas=cas, gmail=donnees.get('gmail') is True)
    elif etape == 'projet':
        projet = str(donnees.get('projet') or '').strip().lower()
        if not PROJET.match(projet):
            raise Stop('assistant56120_projet_invalide')
        e['projet'] = projet
    else:
        if donnees.get('fait') is not True:
            raise Stop('assistant56120_confirmation_requise')
        if etape == 'identifiant':
            adresse_retour_google(desk, auth)          # une adresse utilisable est exigée avant de dire « fait »
    if etape not in faites:
        faites.append(etape)
    e['faites'] = faites
    e['vue'] = next((x for x in GOOGLE if x not in faites), 'verifier')
    _garder(desk, 'google', e)
    return e['vue']


def voir_google(desk, etape):
    if etape not in GOOGLE:
        raise Stop('assistant56120_etape_inconnue')
    e = _etat(desk, 'google')
    faites = [x for x in e.get('faites') or [] if x in GOOGLE]
    if not _precedentes_faites(GOOGLE, faites, etape):
        raise Stop('assistant56120_etape_precedente')
    e['vue'] = etape
    _garder(desk, 'google', e)
    return etape


def recommencer(desk, quel):
    _garder(desk, quel, {})


def essai_client_google(desk, client_id, secret, adresse):
    """Essai sans accès : échange d'un code volontairement invalide. ``invalid_grant`` = client et secret reconnus ; ``invalid_client`` =
    non reconnus ; autre = dit tel quel. Rend le code d'erreur OAuth de Google (jamais le secret, jamais la réponse brute)."""
    from urllib.parse import urlencode
    from . import google5697 as gg
    _exiger_sortie(desk, 'google_oauth')
    corps = urlencode({'code': CODE_ESSAI, 'client_id': client_id, 'client_secret': secret, 'redirect_uri': adresse,
                       'grant_type': 'authorization_code'}).encode()
    try:
        statut, _e, brut = gg._transport('POST', gg.JETON, {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'}, corps)
    except Stop as ex:
        if str(ex).startswith(('delai_http', 'connexion_http')):
            raise Stop('assistant56120_google_injoignable') from None
        raise
    try:
        out = json.loads(brut or b'{}')
    except (ValueError, UnicodeError):
        out = {}
    code = str(out.get('error') or '') if isinstance(out, dict) else ''
    if statut < 400:
        return 'invalid_grant'                       # impossible en pratique : un code inventé n'est jamais accepté
    return code if re.fullmatch(r'[a-z_]{3,40}', code) else 'http_%d' % statut


def coller_google(desk, env, auth, client_id, secret):
    """Étape 6 : formats vérifiés, essai sans accès auprès de Google, puis enregistrement commun (secret au coffre, révision 409)."""
    e = _etat(desk, 'google')
    faites = [x for x in e.get('faites') or [] if x in GOOGLE]
    if not _precedentes_faites(GOOGLE, faites, 'coller'):
        raise Stop('assistant56120_etape_precedente')
    client_id, secret = str(client_id or '').strip(), str(secret or '').strip()
    if not CLIENT_GOOGLE.match(client_id):
        raise Stop('assistant56120_client_google_invalide')
    if not 10 <= len(secret) <= 200 or any(ord(c) < 33 for c in secret):
        raise Stop('assistant56120_secret_invalide')
    adresse, provenance = adresse_retour_google(desk, auth)
    code = essai_client_google(desk, client_id, secret, adresse)
    if code != 'invalid_grant':
        e['essai'] = {'etape': 'coller', 'code': code, 'texte': traduire_google(code, desk, auth)}
        _garder(desk, 'google', e)
        return {'ok': False, 'code': code, 'message': e['essai']['texte']}
    valeurs = {'google5697.client_id': client_id, 'google5697.client_secret_file': secret}
    if provenance == 'origine':
        valeurs['google5697.redirect_uri'] = adresse
    from .config567 import catalog, save
    save(desk, {'values': valeurs, 'revision': int(catalog(desk, env)['revision'])}, env)
    desk.c.setdefault('google5697', {}).update({k.split('.', 1)[1]: v for k, v in valeurs.items() if not k.endswith('_file')})
    faites.append('coller')
    e.update(faites=faites, vue='verifier', essai={'etape': 'coller', 'code': code, 'texte': 'Identifiant et secret reconnus par Google, enregistrés '
                                                   '(le secret est au coffre, il ne sera plus affiché).'})
    _garder(desk, 'google', e)
    desk.audit('assistant56120_google_client', {'client': client_id[:6] + '…', 'adresse': provenance})
    return {'ok': True, 'code': code, 'message': e['essai']['texte']}


def traduire_google(code, desk=None, auth=None):
    code = str(code or '')
    texte = ERREURS_GOOGLE.get(code)
    if texte is None:
        return 'Réponse de Google : %s. Reprenez l’étape concernée ; si l’erreur persiste, recommencez l’assistant.' % (code or 'inconnue')
    adresse, lien = '', ''
    if desk is not None:
        try:
            adresse = adresse_retour_google(desk, auth)[0]
        except Stop:
            adresse = '(adresse de retour à configurer)'
        lien = liens_google(str(_etat(desk, 'google').get('projet') or ''), False)['api_agenda']
    return texte.replace('%s', lien if code in ('SERVICE_DISABLED', 'accessNotConfigured') else adresse) if '%s' in texte else texte


def connecter_google(desk, owner, session):
    """Étape 7 : départ de la connexion d'essai (usage « agenda », lecture et écriture) ; rend l'adresse de la page Google."""
    from . import google5697 as gg
    e = _etat(desk, 'google')
    if not _precedentes_faites(GOOGLE, [x for x in e.get('faites') or [] if x in GOOGLE], 'verifier'):
        raise Stop('assistant56120_etape_precedente')
    _exiger_sortie(desk, 'google_oauth')
    return gg.demarrer(desk, owner, 'agenda', session, ['agenda.lecture', 'agenda.ecriture'])


def verifier_google(desk, owner, auth):
    """Étape 7 : lecture d'essai de la liste des agendas avec la connexion de la personne ; erreur traduite. Rien n'est écrit chez Google."""
    from . import google5697 as gg
    e = _etat(desk, 'google')
    row = gg.connexion(desk, owner, 'agenda')
    if not row or row.get('etat') != 'active':
        out = {'ok': False, 'code': 'non_connecte', 'message': 'Connectez d’abord le compte Google du cabinet (bouton « Se connecter avec Google »).'}
        if row and row.get('etat') == 'a_reconnecter':
            out.update(code='google_reconnexion_requise', message=traduire_google('google_reconnexion_requise'))
        return out
    _exiger_sortie(desk, 'google_oauth')
    try:
        acces = gg.jeton(desk, row['id'])
        statut, _h, brut = gg._transport('GET', gg.ORIGINES[2] + '/calendar/v3/users/me/calendarList?maxResults=1',
                                         {'Authorization': 'Bearer ' + acces, 'Accept': 'application/json'}, None)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code.startswith(('delai_http', 'connexion_http')):
            code = 'assistant56120_google_injoignable'
        out = {'ok': False, 'code': code, 'message': MESSAGES.get(code) or traduire_google(code, desk, auth)}
    else:
        if statut < 400:
            out = {'ok': True, 'code': 'ok', 'message': 'Connexion vérifiée : AxiorHub lit la liste des agendas du compte %s. L’assistant est terminé.'
                   % (row.get('adresse') or 'Google')}
            faites = [x for x in e.get('faites') or [] if x in GOOGLE]
            if 'verifier' not in faites:
                faites.append('verifier')
            e['faites'] = faites
        else:
            code = raison_google(brut) or 'http_%d' % statut
            out = {'ok': False, 'code': code, 'message': traduire_google(code, desk, auth)}
    e['essai'] = {'etape': 'verifier', 'code': out['code'], 'texte': out['message']}
    _garder(desk, 'google', e)
    return out


def raison_google(brut):
    """Raison d'une erreur d'API Google (``SERVICE_DISABLED``, ``accessNotConfigured``…), lue dans le corps structuré ; jamais le message libre."""
    try:
        out = json.loads(brut or b'{}')
    except (ValueError, UnicodeError):
        return ''
    if not isinstance(out, dict):
        return ''
    err = out.get('error')
    if isinstance(err, dict):
        for d in list(err.get('details') or []) + list(err.get('errors') or []):
            r = str(d.get('reason') or '') if isinstance(d, dict) else ''
            if re.fullmatch(r'[A-Za-z_]{3,60}', r):
                return r
        return ''
    raison = str(out.get('raison') or '')            # transport réel de ``google5697`` : raison structurée seule (``erreurs5634.provider_error``)
    if re.fullmatch(r'[A-Za-z_]{3,60}', raison):
        return raison
    return err if isinstance(err, str) and re.fullmatch(r'[a-z_]{3,40}', err) else ''


# ================================================================================================ Microsoft (S1)
def valeurs_microsoft(desk):
    from . import microsoft56103 as ms
    e = _etat(desk, 'microsoft')
    caps = [c for c in (e.get('capacites') or ['courrier', 'agenda']) if c in ms.CAPACITES and c != 'sharepoint']
    graph = list(ms.BASE) + sorted({p for c in caps for p in ms.CAPACITES[c]})
    exchange = []
    if e.get('messagerie'):
        from . import messagerie_microsoft56120 as mm
        exchange = [mm.PORTEE_IMAP.rsplit('/', 1)[-1], mm.PORTEE_SMTP.rsplit('/', 1)[-1]]
    cabinet = str(desk.settings('cabinet5631:cabinet', '') or '').strip()[:60]
    return {'nom_application': ('AxiorHub Pilote · ' + cabinet) if cabinet else 'AxiorHub Pilote du cabinet',
            'types_comptes': 'Comptes dans un annuaire organisationnel quelconque (tout annuaire Microsoft Entra ID - multilocataire)',
            'plateforme': 'Applications mobiles et de bureau', 'adresse_retour': ms.REDIRECTION_INSCRITE, 'flux_publics': 'Oui',
            'graph': graph, 'exchange': exchange, 'capacites': caps, 'messagerie': bool(e.get('messagerie')),
            'liens': {'inscription': ENTRA + '/#view/Microsoft_AAD_RegisteredApps/CreateApplicationBlade',
                      'applications': ENTRA + '/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade'},
            'relu': RELU}


def etat_microsoft(desk):
    from . import microsoft56103 as ms
    e = _etat(desk, 'microsoft')
    faites = [x for x in e.get('faites') or [] if x in MICROSOFT]
    courante = next((x for x in MICROSOFT if x not in faites), MICROSOFT[-1])
    propre = str((desk.c.get('microsoft56103') or {}).get('client_id') or '').strip()
    return {'etapes': [{'id': x, 'titre': TITRES[x], 'faite': x in faites} for x in MICROSOFT],
            'courante': e.get('vue') if e.get('vue') in MICROSOFT else courante, 'client_propre': bool(GUID.match(propre)),
            'client': (propre[:8] + '…') if GUID.match(propre) else '', 'integree': ms.CLIENT_ID_INTEGRE[:8] + '…',
            'essai': e.get('essai') or {}, 'valeurs': valeurs_microsoft(desk)}


def avancer_microsoft(desk, etape, donnees):
    from . import microsoft56103 as ms
    if etape not in MICROSOFT or etape in ('coller', 'verifier'):
        raise Stop('assistant56120_etape_inconnue')
    e = _etat(desk, 'microsoft')
    faites = [x for x in e.get('faites') or [] if x in MICROSOFT]
    if not _precedentes_faites(MICROSOFT, faites, etape):
        raise Stop('assistant56120_etape_precedente')
    if etape == 'inscription':
        caps = [str(c) for c in (donnees.get('capacites') or []) if str(c) in ms.CAPACITES and str(c) != 'sharepoint'][:3]
        e.update(capacites=caps or ['courrier', 'agenda'], messagerie=donnees.get('messagerie') is True)
    if donnees.get('fait') is not True:
        raise Stop('assistant56120_confirmation_requise')
    if etape not in faites:
        faites.append(etape)
    e.update(faites=faites, vue=next((x for x in MICROSOFT if x not in faites), 'verifier'))
    _garder(desk, 'microsoft', e)
    return e['vue']


def voir_microsoft(desk, etape):
    if etape not in MICROSOFT:
        raise Stop('assistant56120_etape_inconnue')
    e = _etat(desk, 'microsoft')
    if not _precedentes_faites(MICROSOFT, [x for x in e.get('faites') or [] if x in MICROSOFT], etape):
        raise Stop('assistant56120_etape_precedente')
    e['vue'] = etape
    _garder(desk, 'microsoft', e)
    return etape


def aadsts(texte):
    m = re.search(r'AADSTS\d{4,8}', str(texte or ''))
    return m.group(0) if m else ''


def essai_client_microsoft(desk, client_id):
    """Essai sans accès : demande d'un code d'appareil (jamais présenté ni utilisé ; il expire seul). Rend ``ok`` ou le code AADSTS / OAuth."""
    from urllib.parse import urlencode
    from . import microsoft56103 as ms
    _exiger_sortie(desk, 'microsoft_entra')
    corps = urlencode({'client_id': client_id, 'scope': ' '.join(ms.BASE)}).encode()
    try:
        statut, _e, brut = ms._transport('POST', '%s/%s/oauth2/v2.0/devicecode' % (ms.LOGIN, ms.AUTORITE),
                                         {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'}, corps)
    except Stop as ex:
        if str(ex).startswith(('delai_http', 'connexion_http')):
            raise Stop('assistant56120_microsoft_injoignable') from None
        raise
    if statut < 400:
        return 'ok'
    try:
        out = json.loads(brut or b'{}')
    except (ValueError, UnicodeError):
        out = {}
    if not isinstance(out, dict):
        out = {}
    codes = [str(x) for x in out.get('error_codes') or [] if re.fullmatch(r'\d{4,8}', str(x))]
    code = aadsts(out.get('error_description')) or ('AADSTS' + codes[0] if codes else '')
    return code or (str(out.get('error') or '') if re.fullmatch(r'[a-z_]{3,40}', str(out.get('error') or '')) else 'http_%d' % statut)


def traduire_microsoft(code):
    texte = ERREURS_MICROSOFT.get(str(code or ''))
    return texte or 'Réponse de Microsoft : %s. Reprenez l’étape concernée de l’assistant.' % (code or 'inconnue')


def coller_microsoft(desk, env, client_id):
    e = _etat(desk, 'microsoft')
    faites = [x for x in e.get('faites') or [] if x in MICROSOFT]
    if not _precedentes_faites(MICROSOFT, faites, 'coller'):
        raise Stop('assistant56120_etape_precedente')
    client_id = str(client_id or '').strip().lower()
    if not GUID.match(client_id):
        raise Stop('assistant56120_client_microsoft_invalide')
    code = essai_client_microsoft(desk, client_id)
    if code != 'ok':
        e['essai'] = {'etape': 'coller', 'code': code, 'texte': traduire_microsoft(code)}
        _garder(desk, 'microsoft', e)
        return {'ok': False, 'code': code, 'message': e['essai']['texte']}
    from .config567 import catalog, save
    save(desk, {'values': {'microsoft56103.client_id': client_id}, 'revision': int(catalog(desk, env)['revision'])}, env)
    desk.c.setdefault('microsoft56103', {})['client_id'] = client_id
    faites.append('coller')
    e.update(faites=faites, vue='verifier', essai={'etape': 'coller', 'code': 'ok', 'texte': 'Application reconnue par Microsoft et enregistrée : '
                                                   'elle remplace l’application intégrée pour ce cabinet.'})
    _garder(desk, 'microsoft', e)
    desk.audit('assistant56120_microsoft_client', {'client': client_id[:8] + '…'})
    return {'ok': True, 'code': 'ok', 'message': e['essai']['texte']}


def verifier_microsoft(desk, owner):
    """Étape 5 : la connexion Microsoft de la personne (``microsoft56103``) est-elle active avec l'application du cabinet ?"""
    from . import microsoft56103 as ms
    e = _etat(desk, 'microsoft')
    row = ms.connexion(desk, owner)
    cid = ms.client_id(desk)
    if row and row.get('etat') == 'active' and str(row.get('client') or cid) == cid:
        out = {'ok': True, 'code': 'ok', 'message': 'Connexion vérifiée avec l’application du cabinet (%s). L’assistant est terminé.' % (row.get('compte') or 'Microsoft')}
        faites = [x for x in e.get('faites') or [] if x in MICROSOFT]
        if 'verifier' not in faites:
            faites.append('verifier')
        e['faites'] = faites
    elif row and row.get('etat') == 'a_reconnecter':
        out = {'ok': False, 'code': 'a_reconnecter', 'message': ms.MESSAGES['microsoft56103_reconnexion_requise']}
    else:
        out = {'ok': False, 'code': 'non_connecte', 'message': 'Connectez-vous avec Microsoft (bouton ci-dessous), puis vérifiez.'}
    e['essai'] = {'etape': 'verifier', 'code': out['code'], 'texte': out['message']}
    _garder(desk, 'microsoft', e)
    return out
