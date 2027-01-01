"""5.6.21 : concentrateur des réglages — une page « Paramètres » à six rubriques, chaque réglage à un seul endroit.

Les formulaires existants sont réutilisés tels quels (mêmes identifiants, mêmes scripts) : les pages d'origine sont rendues avec
un « shell » capturant leur corps, puis composées par rubrique. Les doublons sont retirés par composition : la voix n'est réglée
que dans « Voix », le rôle par dossier que dans « Documents et procédure », Ollama que dans « Connexions », etc.
Les anciennes adresses (/parametres/connexions, /parametres/assistant, /parametres/proactivite, /ia-externe, /confort,
/atelier/reglages, /parametres/agendas) affichent la rubrique correspondante.
"""
from html import escape as e
import re
from urllib.parse import urlencode

# 5.6.60 : rubriques regroupées en cinq familles (menu latéral), vue d'ensemble, recherche d'un réglage, sommaire et sections repliables.
# Aucun réglage n'est retiré : les mêmes formulaires sont composés autrement ; les anciennes adresses et rubriques restent servies.
RUBRIQUES = (
    ('apercu', 'Vue d’ensemble', 'État des réglages, premiers pas et accès rapide à chaque rubrique'),
    ('demarrage', 'Démarrage du cabinet', 'Assistant en quatre étapes : identité, outils et authentification, modèles et compétences, mission de démonstration'),
    ('connexions', 'Connexions', 'Nextcloud, messagerie (IMAP, SMTP), agendas, Ollama, Invoice Ninja, services externes, Talk, Microsoft 365'),
    ('stockage', 'Stockage des documents', 'Nextcloud, Google Drive, SharePoint, OneDrive ou Dropbox : choix, copie, nommage et cloisonnement'),
    ('messagerie', 'Courriels et accueil', 'Adresses du cabinet, signature, police, copie cachée, règles de classement, envoi, accueil téléphonique et WhatsApp'),
    ('ia', 'Modèles d’IA', 'Profil des modèles, routage, régime économe, consommation, IA externe, fournisseurs, connecteurs'),
    ('openwebui', 'Open WebUI', 'Conversations IA du cabinet : adresse et liaison, test de l’affichage, synchronisation, comptes, réglages, copie des instructions, mise à jour, mot de passe des administrateurs'),   # 5.6.113
    ('horaires', 'Horaires de fonctionnement', 'Pauses programmées de l’IA : plages, jours, fuseau du cabinet, dérogation temporaire'),
    ('voix', 'Voix', 'Synthèse, dictée, conversation, vitesse, mode discret, assistant, tests'),
    ('recherche', 'Recherche juridique et veille', 'Sources juridiques (JusticeLibre, OpenLegi, GoodLegal…), veille : thèmes, flux, fréquence, Tavily'),
    ('routines', 'Routines et automatismes', 'Heures, jours, signature, exclusions, briefing, rôles, automatismes, agents documentaires'),
    ('documents', 'Documents et procédure', 'Éditeur de documents, brouillons, avis de procédure, rôle par dossier, agendas, modèles Word'),
    ('agenda', 'Agenda', 'Rendez-vous proposés par l’IA : jours, heures, durée, délai, nombre de créneaux ; agendas consultés'),   # 5.6.116 (C2)
    ('droit', 'Droit applicable et packs', 'Droit du cabinet, packs de droit (télécharger, mettre à jour, désactiver), ce que le droit active ou désactive (compétences, connecteurs, connaissances), cadrage de l’IA'),   # 5.6.122 (lots PT1, PT4)
    ('cabinet', 'Cabinet, comptes et confidentialité', 'Comptes et mots de passe, cabinet et utilisateurs, confidentialité, droits et sécurité'),
    ('distance', 'Accès à distance', 'Tailscale ou Headscale : relier le poste à un réseau privé, ouvrir l’accès aux appareils, relier un téléphone'),   # 5.6.122 (AD2, AD12)
    ('donnees', 'Données et conservation', 'Durées de conservation indicatives, données à examiner, purge automatique facultative, documents RGPD du cabinet'),   # 5.6.113 (RGPD)
    ('deontologie', 'Déontologie et sécurité', 'Secret professionnel, conservation, sous-traitance et IA par juridiction ; contrat de sous-traitance ; retours de cabinets'),   # 5.6.129 (lots DE, PR4)
    ('reseaux', 'Réseaux du cabinet', 'LinkedIn, Google Business Profile, Facebook : connexions, publications validées une à une, contrôle déontologique, avis et messages'),   # 5.6.129 (lot CS)
    ('integrations', 'Intégrations', 'Logiciels de gestion de cabinet (export, aperçu puis import) ; IA juridiques du cabinet, service par service'),   # 5.6.129 (lot IN)
    ('poste', 'Confort et maintenance', 'Mobile, recherche, raccourcis clavier, sauvegarde et export, maintenance, diagnostic de l’agent'),
    ('interface', 'Interface', 'Présentation Carbon, nouvelle page Aujourd’hui, anciennes vues'),
    ('apparence', 'Apparence', 'Couleur du menu de gauche (clair et sombre), mode d’affichage, épingler Discussions IA'),   # 5.6.109 (lot H, F10)
)
# 5.6.122 (lot PT3) : familles rangées par besoin (cabinet et accès, messagerie et agendas, IA, droit, documents, postes, apparence) ;
# « IA et automatisations » garde son nom (les messages de l'application y renvoient)
FAMILIES = (('Démarrer', ('apercu', 'demarrage')), ('Cabinet et accès', ('cabinet', 'distance', 'donnees', 'deontologie', 'reseaux', 'integrations')), ('Messagerie et agendas', ('connexions', 'messagerie', 'agenda')),
            ('IA et automatisations', ('ia', 'openwebui', 'horaires', 'voix', 'routines')), ('Droit et recherche', ('droit', 'recherche')),
            ('Documents', ('documents', 'stockage')), ('Postes et sauvegarde', ('poste',)), ('Apparence', ('interface', 'apparence')))
KEYWORDS = {'droit': 'droit applicable pack packs telecharger github catalogue signe mettre a jour desactiver quebec canada allemand espagnol anglais americain belge suisse competences skills connecteurs mcp connaissances cadrage',   # 5.6.122
            'distance': 'acces a distance teletravail tailscale headscale vpn reseau prive wireguard telephone mobile relier appareil qr serve',   # 5.6.122 (AD2)
            'demarrage': 'assistant demarrage profil cabinet identite alias adresses propres qualification preuves preparation demonstration fictive hebergement',
            'stockage': 'stockage cloud nextcloud google drive sharepoint onedrive dropbox copie migration nommage rangement cloisonnement partage oauth',
            'connexions': 'imap smtp mot de passe serveur nextcloud webdav caldav agenda google outlook ollama invoice ninja talk api connexion',
            'messagerie': 'signature police bcc copie cachee regles tri envoyer envoi whatsapp telephone twilio identites adresses',
            'ia': 'unsloth ollama llama local moteur studio modele profil temperature contexte mistral openai openrouter anthropic economie quota hybride externe pseudonymisation claude connecteur mcp reponse rapide direct modeles cadre importer playbook',
            'openwebui': 'open webui conversations ia chat comptes synchronisation outil reglages copie instructions mise a jour retour mot de passe administrateurs',   # 5.6.113
            'horaires': 'horaires pause programmee nuit plage fuseau derogation planning arret ia soir matin',
            'voix': 'dictee transcription synthese kokoro espeak whisper micro vitesse',
            'recherche': 'legifrance judilibre justicelibre openlegi goodlegal librejustice tavily flux rss themes veille jurisprudence internet recherche publique assistant',
            'routines': 'conduite plan dossier etape preparation briefing matin bilan heures jours exclusions roles automatismes initiatives agents',
            'documents': 'word onlyoffice collabora brouillon versions procedure role dossier modeles agendas conversion pandoc markdown odt rtf html',
            'agenda': 'agenda rendez-vous rdv creneaux disponibilites horaires duree delai jours heures nextcloud caldav',   # 5.6.116 (C2)
            'cabinet': 'compte administrateur identifiant mot de passe utilisateurs confidentialite droits acces securite',
            'donnees': 'postgresql base conduite rgpd donnees conservation duree purge suppression anonymiser exporter examiner registre traitements aipd analyse impact clause lettre mission',   # 5.6.113
            'deontologie': 'deontologie secret professionnel rin brao sra abogacia quebec conservation sous-traitance dpa contrat article 28 43e avis retours ia',   # 5.6.129
            'reseaux': 'linkedin facebook google business profile publication calendrier avis messages reseaux sociaux communication deontologie rin',   # 5.6.129
            'integrations': 'integrations secib septeo jurisoft export import csv logiciel gestion ordalie haiku lexis legora genial hector ia juridique conditions',   # 5.6.129
            'interface': 'theme carbon clair sombre accueil aujourdhui ancienne interface retour anciennes vues cockpit essentiel',
            'apparence': 'apparence couleur menu gauche barre laterale contraste clair sombre theme epingler discussions ia historique',   # 5.6.109 (lot H, F10)
            'poste': 'mobile telephone smartphone telephones associes qr appareil notification clavier raccourcis maintenance purge sauvegarde chiffree restauration phrase export reversibilite manifeste webdav s3 diagnostic blocage file etat systeme '
                     'charge serveur frequence surveillance documents requetes nextcloud'}
# 5.6.113 : rubriques réservées à l'administrateur (absentes du menu des autres rôles, refusées par 403 ; web440 et ``refuse``)
ADMIN_ONLY = ('openwebui', 'donnees', 'distance')   # 5.6.122 : accès à distance (administrateur)
RUBRIQUE_ALIASES = {'sources': 'recherche', 'veille': 'recherche', 'comptes': 'cabinet'}   # anciennes rubriques fusionnées
ALIASES = {'/parametres/connexions': 'connexions', '/parametres/assistant': 'voix', '/parametres/proactivite': 'routines',
           '/ia-externe': 'ia', '/confort': 'poste', '/atelier/reglages': 'documents', '/parametres/agendas': 'documents'}
LEGACY_TABS = {'connexions': 'connexions', 'ia': 'ia', 'extensions': 'ia', 'modeles': 'documents', 'automatismes': 'routines',
               'cabinet': 'cabinet', 'confidentialite': 'cabinet', 'maintenance': 'poste'}
VOICE_GROUPS = ('Voix', 'Synthèse vocale')


class Capture:
    """Shell de capture : garde le corps d'une page existante et ses scripts d'en-tête."""

    def __init__(self):
        self.titles, self.head = [], ''

    def __call__(self, title, body, prefix, csrf, active='', head=''):
        self.titles.append(title)
        self.head += head or ''
        return body


def _section(html, title=None, strip=(), keep=None):
    """Isole ou retire des <section> par le texte de leur <h2> ; convertit un éventuel <h1> en <h2>."""
    html = html or ''
    for heading in strip:
        html = re.sub(r'<section[^>]*>\s*<h2>' + re.escape(heading) + r'</h2>.*?</section>', '', html, count=1, flags=re.S)
    if keep is not None:
        m = re.search(r'<section[^>]*>\s*<h2>' + re.escape(keep) + r'</h2>.*?</section>', html, flags=re.S)
        html = m.group(0) if m else ''
    html = re.sub(r'<h1>(.*?)</h1>', r'<h2>\1</h2>', html, count=1, flags=re.S)
    if title:
        html = '<h2>' + e(title) + '</h2>' + html
    # 5.6.60 : section repliable ; son premier titre devient l'intitulé (le titre d'origine reste dans la page, masqué)
    m = re.search(r'<h2(\s[^>]*)?>(.*?)</h2>', html, flags=re.S)
    if not m or m.start() > 400:
        return '<div class="p5621-section">' + html + '</div>'
    label = re.sub(r'<[^>]+>', '', m.group(2)).strip()
    html = html[:m.start()] + '<i class="p5660-h" aria-hidden="true"></i>' + html[m.start():]   # le titre d'origine reste intact, masqué en CSS
    slug = 's-' + re.sub(r'[^a-z0-9]+', '-', re.sub(r'[̀-ͯ]', '', __import__('unicodedata').normalize('NFD', label.lower()))).strip('-')[:60]
    return ('<details class="p5621-section p5660-sec" id="%s"><summary>%s</summary><div class="p5660-body">%s</div></details>'
            % (e(slug, quote=True), e(label), html))


def _repliee(html):
    """5.6.113 : section repliée par défaut (``<details>`` fermé, titre cliquable) même quand son titre est un ``<h3>`` — ``_section`` ne replie
    que les sections titrées ``<h2>`` ; contenu inchangé. Un lien vers une ancre intérieure l'ouvre (``v5660.js``)."""
    html = html or ''
    m = re.search(r'<h([23])(\s[^>]*)?>(.*?)</h\1>', html, flags=re.S)
    if not m or m.start() > 400:
        return _section(html)
    label = re.sub(r'<[^>]+>', '', m.group(3)).strip()
    html = html[:m.start()] + '<i class="p5660-h" aria-hidden="true"></i>' + html[m.start():]
    slug = 's-' + re.sub(r'[^a-z0-9]+', '-', re.sub(r'[̀-ͯ]', '', __import__('unicodedata').normalize('NFD', label.lower()))).strip('-')[:60]
    return ('<details class="p5621-section p5660-sec" id="%s"><summary>%s</summary><div class="p5660-body">%s</div></details>'
            % (e(slug, quote=True), e(label), html))


def _helpers(prefix, csrf):
    def url(p, /, **kw):
        return prefix + p + ('?' + urlencode(kw) if kw else '')

    def form(action, label, fields=None, extra=''):
        hidden = {'csrf': csrf, 'action': action, **(fields or {})}
        return ('<form method="post" enctype="application/x-www-form-urlencoded" action="' + e(url('/action'), quote=True) + '">'
                + ''.join('<input type="hidden" name="' + e(k, quote=True) + '" value="' + e(str(v), quote=True) + '">' for k, v in hidden.items())
                + extra + '<button>' + e(label) + '</button></form>')

    def link(p, label, /, **kw):
        return '<a href="' + e(url(p, **kw), quote=True) + '">' + e(label) + '</a>'
    return url, form, link


def _legacy(desk, prefix, csrf, tab):
    """Onglet de l'ancienne page Paramètres (automatismes, extensions, modèles, cabinet, confidentialité, maintenance) sans sa barre d'onglets."""
    from .workstation32_ui import settings_page
    _, form, link = _helpers(prefix, csrf)
    html = settings_page(desk, {'tab': tab}, form, link)
    return re.sub(r'<nav class="ws-tabs".*?</nav>', '', html, count=1, flags=re.S)


def _links(prefix, items):
    return '<p class="p5621-links">' + ' '.join('<a class="ax-btn ghost" href="' + e(prefix + p, quote=True) + '">' + e(label) + '</a>' for p, label in items) + '</p>'


def _connexions(desk, auth, prefix, env, cap):
    from . import web567
    html = web567.connections_page(desk, auth, prefix, env, shell=cap, exclude=VOICE_GROUPS + ('Profil du modèle',))
    from .integration5636 import settings_html as _app_nextcloud   # 5.6.36 : comptes Nextcloud reliés (clés personnelles révocables)
    from .microsoft5636 import settings_html as _microsoft   # 5.6.36 : agenda Microsoft 365 (Outlook)
    from .talk5643 import settings_html as _talk   # 5.6.43 (§ 22) : page Talk facultative, propre à chaque utilisateur
    owner, role52 = web567.actor(env)
    from .connexions5652 import settings_html as _connexions52   # 5.6.52 (I01 à I15) : connexions API utilisables par l'IA
    from .microsoft5636 import redirect_uri as _ms_redirect
    from urllib.parse import parse_qs
    _args52 = {k: v[0] for k, v in parse_qs(env.get('QUERY_STRING', '')).items()}
    _retour52 = _ms_redirect(env, prefix).rsplit('/', 1)[0] + '/connexions-retour'
    from .accueil_web5696 import reglages_html as _meteo96   # 5.6.96 (F03) : météo d'Aujourd'hui (OpenWeather), administrateur seulement
    from .gmail_web5697 import section_html as _gmail97   # 5.6.97 (lot gmail) : Paramètres › Connexions › Gmail (désactivé par défaut) et guide de l'administrateur
    from .rendezvous5697 import reglages_html as _agenda97   # 5.6.97 (lot agenda) : salons Talk, Google Agenda (désactivés par défaut), adresse Speakr
    try:   # 5.6.103 (lot G) : étapes facultatives de la mise en service (reprendre plus tard) et Gmail simple (mot de passe d'application, application interne)
        from .assistant56103 import section_html as _mise103
        from .gmail_simple56103 import section_html as _gmail103
        _g103 = _section(_mise103(desk, prefix, owner, role52, env)) + _section(_gmail103(desk, prefix, owner, role52, env))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _g103 = _section('<section class="ax-card" id="mise56103"><h2>Comptes Google et Microsoft</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.103 (lot M) : compte Microsoft par l'application intégrée (courrier, agenda, OneDrive) ; aucun appel à Microsoft au rendu
        from .microsoft_web56103 import section_html as _ms103
        _g103 += _repliee(_ms103(desk, prefix, owner, env))   # 5.6.113 : repliée par défaut
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _g103 += _section('<section class="ax-card" id="microsoft56103"><h2>Compte Microsoft</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.106 (lot P) : adresse @avocat.fr (CNB), en tête des choix de messagerie : adresse proposée, mot de passe applicatif, test sans envoi
        from .avocatfr56106 import section_html as _avocat106
        _af106 = _section(_avocat106(desk, prefix, owner, role52, env))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _af106 = _section('<section class="ax-card" id="avocatfr56106"><h2>Adresse @avocat.fr (CNB)</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.120 (lot S2) : messagerie Microsoft 365 / Outlook.com sans mot de passe (IMAP et SMTP par jeton), juste après @avocat.fr ; aucun appel au rendu
        from .messagerie_microsoft_web56120 import section_html as _mm120
        _af106 += _section(_mm120(desk, prefix, owner, role52, env))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _af106 += _section('<section class="ax-card" id="messagerie56120"><h2>Messagerie Microsoft 365 / Outlook.com sans mot de passe</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.120 (lot CX) : agenda Nextcloud sans adresse (chacun), assistants Google et Microsoft de l'application du cabinet (administrateur) ; aucun appel au rendu
        from .connexions_web56120 import carte_nextcloud as _nc120, carte_google as _gg120, carte_microsoft as _ms120
        from .connexions_web56120 import carte_caldav as _cd123   # 5.6.123 : agendas CalDAV de tout fournisseur (chacun pour lui-même)
        _af106 += _section(_nc120(desk, prefix, owner, role52, env)) + _section(_cd123(desk, prefix, owner, role52, env)) + _section(_gg120(desk, prefix, owner, role52, env)) + _section(_ms120(desk, prefix, owner, role52, env))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _af106 += _section('<section class="ax-card" id="nextcloud56120"><h2>Agenda Nextcloud</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.120 (lot M) : messagerie par adresse et mot de passe (serveurs trouvés et testés), en tête des choix de messagerie ; aucun appel au rendu
        from .autoconfig56120 import section_html as _ac120
        _af106 = _section(_ac120(desk, prefix, owner, role52, env)) + _af106
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _af106 = _section('<section class="ax-card" id="autoconfig56120"><h2>Messagerie : adresse et mot de passe</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>') + _af106
    _i106 = _g103.find('<details class="p5621-section', 1)   # juste après la carte « Mise en service » (première section, seule ouverte), avant Gmail et Microsoft
    _g103 = _g103[:_i106] + _af106 + _g103[_i106:] if _i106 > 0 else _g103 + _af106
    try:   # 5.6.108 (lot Z) : SignaturePDF, signature par lien (version serveur) ; aucun appel au service au rendu
        from .signaturepdf56108 import reglages_html as _signature108
        _z108 = _section(_signature108(desk, prefix, role52, env.get('axiorhub.auth') if isinstance(env, dict) else None))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _z108 = _section('<section class="ax-card" id="signaturepdf56108"><h2>SignaturePDF (signature par lien)</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.120 (lot EC) : espace client (version serveur) — activation, code par courriel en secours, paiement, conservation des publications ; administrateur seulement
        from .espace_client56120 import reglages_html as _ec120
        _z108 += _section(_ec120(desk, owner, role52))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _z108 += _section('<section class="ax-card" id="espace-client56120"><h2>Espace client</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.117 (lot C, C2) : questionnaires Docassemble approuvés (facultatif) ; aucun appel à l'instance au rendu
        from .docassemble56117 import section_html as _da117
        _z108 += _section(_da117(desk, prefix, owner, role52))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        _z108 += _section('<section class="ax-card" id="docassemble56117"><h2>Questionnaires Docassemble (facultatif)</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    return (_g103 +_section(_gmail97(desk, prefix, owner, role52, _args52)) +_section(_connexions52(desk, prefix, owner, role52, _args52, _retour52)) + _z108 + (_repliee(_meteo96(desk, prefix, role52)) if role52 == 'administrateur' else '') +
            _section(html) + _fonoster119(desk, prefix, role52, env) + (_renvoi_openwebui(prefix) if role52 == 'administrateur' else '') + _section(_app_nextcloud(desk, prefix, auth)) + _repliee(_talk(desk, owner, prefix)) +
            _section(_agenda97(desk, owner, role52, prefix)) + _repliee(_microsoft(desk, prefix, env)) +   # 5.6.113 : Talk et Agenda Microsoft 365 repliés par défaut
            _section(_links(prefix, (('/mise-en-service', 'Mise en service : contrôles des services réels'),)), 'Vérifier'))


def _fonoster119(desk, prefix, role, env=None):
    """5.6.120 (lot FO) : carte « Accueil téléphonique » (moteur, ligne SIP, jeton de liaison, voix, état, appel d'essai, installation),
    juste après les réglages ; les anciens champs du téléphone ne sont plus montrés dans la section repliée « Accueil administratif »."""
    try:
        from .fonoster56119 import section_html
        return _section(section_html(desk, prefix, role, env))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        return _section('<section class="ax-card" id="telephonie56120"><h2>Accueil téléphonique</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')


def _renvoi_openwebui(prefix):
    """5.6.113 : renvoi court de Connexions vers la rubrique Open WebUI (administrateur)."""
    return ('<div class="p5621-section" id="renvoi-openwebui"><p class="p5621-links">Open WebUI du cabinet (adresse et liaison, comptes, réglages, '
            'copie des instructions, mise à jour) : <a class="ax-btn ghost" href="%s">Paramètres › Open WebUI</a></p></div>'
            % e(prefix + '/parametres?rubrique=openwebui', quote=True))


def _openwebui(desk, auth, prefix, env, cap):
    """5.6.113 : rubrique Open WebUI (administrateur) — adresse de l'instance puis carte complète « Open WebUI du cabinet »."""
    from .web567 import actor
    if actor(env)[1] != 'administrateur':
        return '<div class="p5621-section"><p class="ax-alert" role="alert">Rubrique réservée à l’administrateur du cabinet.</p></div>'
    from .conversations56112 import adresse_html, carte_admin_html
    _, form, _link = _helpers(prefix, auth['csrf'])
    poste114 = ''
    try:   # 5.6.114 (lot L4) : « Open WebUI sur ce poste » (poste et administrateur seulement ; rien sur un serveur)
        from .openwebui_poste56114 import carte_html as _poste114
        poste114 = _poste114(desk, prefix, auth, 'administrateur')
        if poste114:
            poste114 = '<div class="p5621-section" id="openwebui-poste">' + poste114 + '</div>'
            cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v56114-openwebui-poste.js"></script>'
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        poste114 = ''
    return (poste114 + '<div class="p5621-section" id="openwebui-adresse">' + adresse_html(desk, prefix, form, 'openwebui') + '</div>'
            '<div class="p5621-section" id="openwebui-carte">' + carte_admin_html(desk, prefix) + '</div>')


def _donnees(desk, auth, prefix, env, cap):
    """5.6.113 (RGPD) : rubrique « Données et conservation » (administrateur) — durées indicatives, données à examiner, documents."""
    from .web567 import actor
    if actor(env)[1] != 'administrateur':
        return '<div class="p5621-section"><p class="ax-alert" role="alert">Rubrique réservée à l’administrateur du cabinet.</p></div>'
    from .conservation56113 import section_html
    base = _section('<p>Plans des dossiers et projets préparés : base intégrée ou PostgreSQL.</p>' + _links(prefix, (('/conduite?vue=base', 'Base de la conduite'),)),
                    'Base de la conduite des dossiers')   # 5.6.134 (lot AZ)
    return '<div class="p5621-section" id="donnees">' + section_html(desk, prefix, 'administrateur') + '</div>' + base


def _stockage(desk, auth, prefix, env, cap):   # 5.6.88 : stockages cloud, copie, nommage, cloisonnement
    from .web_cloud5688 import section_html
    body = _section(section_html(desk, auth, prefix, env))
    try:   # 5.6.129 (lot SV2) : dernier rapport du contrôle préalable du serveur (lecture seule, administrateur)
        from .preflight56129 import section_html as _pf129
        from .web567 import actor as _apf129
        body += _section(_pf129(desk, prefix, _apf129(env)[1]))
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        pass
    return body


def _ia(desk, auth, prefix, env, cap):
    from . import ia540, web5634
    body = web5634.profile_panel(desk, prefix)   # 5.6.34 : Modèles locaux, profil Juridique, Tester, Restaurer
    try:   # 5.6.122 (lot IE) : « Confidentialité et secret professionnel » — encadré permanent, niveaux, fiches des fournisseurs, pertinence, relevé
        from .confidentialite56122 import section_html as _confidentialite122
        from .web567 import actor as _actor122ie
        body = _section(_confidentialite122(desk, prefix, _actor122ie(env)[1])) + body
    except Exception:   # noqa: BLE001 — l'encadré s'affiche toujours, même si le reste de la section est indisponible
        from .confidentialite56122 import ENCADRE as _encadre122
        body = _section('<section class="ax-card" id="confidentialite56122"><h2>Confidentialité et secret professionnel</h2>%s</section>' % ''.join('<p>%s</p>' % e(x) for x in _encadre122)) + body
    try:   # 5.6.124 : « IA locale : Ollama ou Unsloth Studio », en tête (visible en « Essentiel »), mène aux sections repliées
        from .ia_locale_choix56124 import section_html as _choix124
        body = _section(_choix124(desk, prefix)) + body
        cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v56124-parametres.js"></script>'
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    try:   # 5.6.122 (lot HN) : moteur de conduite des travaux (interne ; Harness en préversion) et mesures par moteur
        from .conduite56122 import reglage_html as _conduite122
        from .web567 import actor as _actor122hn
        body += _section(_conduite122(desk, prefix, _actor122hn(env)[1]))
    except Exception:   # noqa: BLE001 — la section IA s'affiche toujours
        pass
    try:   # 5.6.134 (J134-14) : « Intelligence juridique et performances » : quatre modes, IA de contrôle en option
        from .intelligence134 import section_html as _intelligence134
        from .web567 import actor as _actor134
        body += _section(_intelligence134(desk, prefix, _actor134(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    try:   # 5.6.127 (lot RP) : « Ce que fait l'IA » — demandes de l'avocat d'abord, travaux lourds à la nuit ou aux temps morts, mémoire rendue
        from .repartiteur56127 import section_html as _repartiteur127
        from .web567 import actor as _actor127rp
        body += _section(_repartiteur127(desk, prefix, _actor127rp(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="repartiteur56127"><h2>Ce que fait l’IA</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.67 (point 6) : répartition recommandée et banc d'essai sur les cas du cabinet
        from .modeles5667 import html as _models_html
        from .web567 import actor as _actor67
        body += _models_html(desk, prefix, _actor67(env)[1] == 'administrateur')
    except Exception:   # noqa: BLE001
        pass
    body += _section(ia540.page(desk, prefix, cap, auth['csrf']))
    body += _section('<section class="ax-card" id="prereglages56121"><h2>Préréglages métier</h2><p>Réglez le logiciel par votre métier '
                     'plutôt que par des paramètres d’IA.</p><p><a class="ax-btn ghost" href="%s">Préréglages du cabinet</a> '
                     '<a class="ax-btn ghost" href="%s">Ce que le logiciel a retenu de vous</a></p></section>' % (
                         e(prefix + '/prereglages', quote=True), e(prefix + '/ce-que-je-retiens', quote=True)))   # 5.6.121 (lot PM)
    try:   # 5.6.121 (lot CJ, CJ3) : « Cadrage de l'IA (avancé) », administrateur seulement (rien pour les autres rôles)
        from .cadrage56121 import section_html as _cadrage121
        from .web567 import actor as _actor121cj
        _bloc121cj = _cadrage121(prefix, _actor121cj(env)[1])
        if _bloc121cj:
            body += _section(_bloc121cj)
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    # 5.6.108 (lot L) : assistant « Configurer l'IA locale » (détection, machine, modèles, suggestions, téléchargement confirmé, réglages),
    # placé après « Intelligence artificielle », qui reste la section ouverte de la page (cartes des fournisseurs, dont Mistral)
    try:
        from .ia_locale56108 import section_html as _ia_locale108
        from .web567 import actor as _actor108l
        body += _section(_ia_locale108(desk, prefix, _actor108l(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="ia-locale56108"><h2>Configurer l’IA locale</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.118 (lot E) : moteur local compatible OpenAI (llama-server sur les postes, Unsloth Studio sur le serveur), à côté d'Ollama
        from .moteur56118 import section_html as _moteur118
        from .web567 import actor as _actor118e
        body += _section(_moteur118(desk, prefix, _actor118e(env)[1]))
        cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v56118-moteur.js"></script>'   # E2 (volet 2) : progression de l'installation
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="moteur56118"><h2>Moteur local compatible OpenAI</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.121 (lot P12, PL6) : « IA du serveur pour les postes » (serveur seulement : partage du modèle local, file et plafonds par poste)
        from .moteur_serveur56121 import section_html as _ms121
        from .web567 import actor as _actor121ms
        body += _section(_ms121(desk, prefix, _actor121ms(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="moteur-serveur56121"><h2>IA du serveur pour les postes</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.121 (lot RR) : modèle de la réponse rapide du panneau (local par défaut ; local installé ; externe seulement s'il est choisi, dans les limites du dossier)
        from .reponse_rapide56121 import section_html as _rr121
        from .web567 import actor as _actor121rr
        body += _section(_rr121(desk, prefix, *_actor121rr(env)))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="rapide56121"><h2>Réponse rapide du panneau de l’assistant</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.118 (lot J1) : qualification des modèles par tâche (profils, cinquante cas fictifs, mesure en travail de fond par l'administrateur)
        from .qualification56118 import section_html as _qualification118
        from .web567 import actor as _actor118j
        body += _section(_qualification118(desk, prefix, _actor118j(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="qualification56118"><h2>Qualification des modèles par tâche</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.95 (G04) : routage mesuré (mesures réelles par étape, choix actuel et choix mesuré, mode conseil ou actif)
        from .routage5695 import section_html as _routage5695
        body += _section(_routage5695(desk, prefix, env))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite, jamais un faux tableau vide
        body += _section('<section class="ax-card" id="routage5695"><h2>Routage mesuré</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.106 (lot I) : images pour les modèles capables de voir (vision par modèle, masquage avant envoi externe, journal sans image)
        from .vision56106 import reglages_html as _vision106
        from .web567 import actor as _actor106i
        body += _section(_vision106(desk, prefix, _actor106i(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="vision56106"><h2>Images pour les modèles capables de voir</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.106 (lot W) : lecture des scans (outils intégrés, langues installées, espagnol et allemand en option)
        from .outils_ocr56106 import section_html as _ocr106
        from .web567 import actor as _actor106w
        body += _section(_ocr106(desk, prefix, _actor106w(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="ocr56106"><h2>Lecture des scans (OCR)</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.108 (lot K) : conseil de modèles (préréglages détectés en lecture seule, choix de l'administrateur par POST)
        from .conseil56108 import reglages_html as _conseil108
        from .web567 import actor as _actor108k
        body += _section(_conseil108(desk, prefix, _actor108k(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="conseil56108"><h2>Conseil de modèles</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.109 (lot K, F07) : « Organisation locale des demandes » (désactivée par défaut ; observation ; activée), questions ciblées en attente
        from .decision56109 import section_html as _decision109
        from .web567 import actor as _actor109k
        body += _section(_decision109(desk, prefix, _actor109k(env)[1], _actor109k(env)[0]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="decision56109"><h2>Organisation locale des demandes</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.119 (lot C, C1) : « Recherche dans les documents » — seuil de proximité des passages (0,35 par défaut)
        from .citations56119 import section_html as _citations119
        from .web567 import actor as _actor119c
        body += _section(_citations119(desk, prefix, _actor119c(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="citations56119"><h2>Recherche dans les documents</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.113 (lot 11) : socle de valeurs de l'IA, en tête de la consigne de tous les appels aux modèles et d'Open WebUI
        from .valeurs56113 import reglage_html as _valeurs113
        from .web567 import actor as _actor113v
        body += _section(_valeurs113(desk, _actor113v(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="v113-valeurs"><h2>Valeurs et déontologie de l’IA</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.113 : « Navigateur supervisé » (sites autorisés, Ordalie, modèle du navigateur, accès à ce poste), déplacés de la page du navigateur
        from .web5673 import reglages_html as _navigateur113
        body += _section(_navigateur113(desk, prefix, env, auth))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="navigateur-supervise"><h2>Navigateur supervisé</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.118 (lot K1) : « Profils de sites » du navigateur supervisé (lecture seule : version, ce que l'agent peut faire, ce qui est réservé à l'avocat)
        from .profils_web56118 import section_html as _profils118
        from .web567 import actor as _actor118k
        body += _section(_profils118(desk, prefix, _actor118k(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="profils-sites"><h2>Profils de sites</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.119 (lot A4) : « Enregistrer un parcours » (administrateur) : brouillon de profil, comparaison, nouvelle version jamais activée
        from .enregistrement56119 import section_html as _enregistrement119
        from .web567 import actor as _actor119e
        body += _section(_enregistrement119(desk, prefix, _actor119e(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="enregistrement-parcours"><h2>Enregistrer un parcours</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.113 (lot 10) : traduction en direct, essai PolyTalk (désactivée par défaut ; installation par commande d'administration)
        from .traduction56113 import reglage_html as _traduction113
        from .web567 import actor as _actor113t
        body += _section(_traduction113(desk, _actor113t(env)[1], prefix))   # 5.6.124 (lot 5) : adresse absolue du script de la phrase d'essai
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    try:   # 5.6.102 (lot M) : « Pilote dans la messagerie instantanée » (réglage du cabinet, activé par défaut)
        from .pilote_messagerie56102 import reglage_html as _pilote102
        from .web567 import actor as _actor102
        body += _section(_pilote102(desk, prefix, _actor102(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    try:   # 5.6.62 : ChatGPT avec l'abonnement de l'utilisateur (sans clé API)
        from .chatgpt5662 import html as _chatgpt
        from .web5662 import local_browser
        from .web567 import actor as _actor
        body += _section(_chatgpt(desk, prefix, _actor(env)[1], local_browser(env)))
    except Exception:   # noqa: BLE001
        pass
    try:   # 5.6.75 : connecteur Claude (MCP distant, version serveur)
        from .claude5675 import settings_html as _claude
        body += _section(_claude(desk.c['state_dir'], auth, env.get('axiorhub.user')))
    except Exception:   # noqa: BLE001
        pass
    body += _section(_legacy(desk, prefix, auth['csrf'], 'ia'), 'Fournisseurs : état et tests')
    body += _section(_legacy(desk, prefix, auth['csrf'], 'extensions'), 'Connecteurs et extensions')
    body += _section('<p>L’adresse et le modèle Ollama se règlent dans la rubrique <a href="' + e(prefix + '/parametres?rubrique=connexions') + '">Connexions</a> (locale ou réseau du cabinet).</p>')
    body += _section(_links(prefix, (('/modeles-cadre', 'Importer vos modèles'),)), 'Vos modèles comme cadre de l’IA')   # 5.6.121 (lot MC)
    return body


def _voix(desk, auth, prefix, env, cap):
    from . import web567, web568, web490
    from .voix_web5694 import section_html as _voix5694
    from .web567 import actor
    # 5.6.94 (V08) : section Carbon en tête (choix de la voix, essai d'écoute, vitesse, Alkove, guide Kokoro, licences) ; les autres
    # réglages restent en dessous. La voix et sa voix de repli, la vitesse ne se règlent qu'à un endroit : ôtés des formulaires repris.
    cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v5694-voix-page.js"></script>'
    from .avatar5696 import illustre as _illustre5696, script as _avatar5696
    if not _illustre5696(desk.c, actor(env)[0]):   # 5.6.96 (V06) : aperçu des portraits avant le choix (déjà déclaré si un portrait est choisi)
        cap.head += _avatar5696(prefix, desk.c, actor(env)[0], toujours=True)
    body = ''
    try:   # 5.6.128 (P12) : « Installer la voix » en tête (dictée et voix selon le poste et l'avatar, taille annoncée, essai guidé)
        from .voix56128 import section_html as _voix128
        cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v56128-voix.js"></script>'
        body += _section(_voix128(desk, prefix, actor(env)[1], actor(env)[0]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable sans la carte
        pass
    body += _section(_voix5694(desk, prefix, *actor(env), env))
    try:   # 5.6.122 (lot « Ma voix ») : voix de l'assistant remplacée par la voix de la personne (Chatterbox local), juste après la voix
        from .ma_voix56122 import section_html as _ma_voix122
        cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v56122-ma-voix.js"></script>'
        body += _section(_ma_voix122(desk, prefix, *actor(env)))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="v122-ma-voix"><h2>Ma voix (voix clonée)</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.124 (lots 1 et 2) : « M'appeler » (briefing, mission bloquée) et « Pilotage de l'ordinateur » (arrêt d'urgence)
        from .assistant_web56124 import section_html as _assistant124
        body += _section(_assistant124(desk, prefix, *actor(env)))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    if actor(env)[1] == 'administrateur':
        try:   # 5.6.124 (lot 6) : Réunions — Speakr installé par boutons (intervenants identifiés)
            from .speakr_serveur56124 import section_html as _speakr124
            body += _section(_speakr124(desk))
        except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
            body += _section('<section class="ax-card" id="speakr56124"><h2>Réunions : intervenants identifiés (Speakr)</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.111 (lot U, B6) : « Précontrôle du poste », juste avant la dictée : ce qui manque (moteur, Visual C++, libgomp1, micro, lecteur)
        from .precontrole56111 import section_html as _precontrole111
        body += _section(_precontrole111(desk, prefix, actor(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable sans le précontrôle
        pass
    try:   # 5.6.135 : moteur de dictée de ce poste (TinyASR par défaut, Whisper, service du navigateur)
        from .tinyasr135 import section_html as _moteurs135
        body += _section(_moteurs135(desk))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable sans ce choix
        pass
    try:   # 5.6.110 (lot D) : « Dictée sur ce poste », au-dessus des moteurs de voix (moteur whisper.cpp, modèle, essai)
        from .dictee56110 import section_html as _dictee110
        cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v56110-dictee-carte.js"></script>'
        _carte110 = _section(_dictee110(desk, prefix, actor(env)[1]))
        if 'data-en-cours="1"' in _carte110:   # téléchargement en cours : section dépliée, la progression se voit au retour sur la page
            _carte110 = _carte110.replace('<details class="p5621-section', '<details open class="p5621-section', 1)
        body += _carte110
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="dictee56110"><h2>Dictée sur ce poste</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    connexions = _section(web567.connections_page(desk, auth, prefix, env, shell=cap, groups=VOICE_GROUPS, tests=('voice',),
                                                  heading='Moteurs de voix : dictée, transcription et synthèse'))
    connexions = re.sub(r'<label>[^<]*<input[^>]*data-config567="speech568\.(?:provider|fallback_provider)"[^>]*></label>', '', connexions)
    body += re.sub(r'<details><summary>Variables Docker.*?</details>', '', connexions, count=1, flags=re.S)
    preferences = _section(web567.preferences_page(desk, auth, prefix, env, shell=cap), strip=('Accueil téléphonique et WhatsApp',))
    body += re.sub(r'<label>Vitesse<input name="speech_rate"[^>]*></label>', '', preferences, count=1)
    body += _section(web568.preferences(desk, auth, prefix, env, shell=cap), keep='Voix et conversation rapide')
    body += _section(web490.confort_sections(desk, auth, prefix, {}).get('voix', ''))
    return body


def _routines(desk, auth, prefix, env, cap):
    from . import web568, web520
    _, form, _ = _helpers(prefix, auth['csrf'])
    essentiel = web520.today_html(desk, prefix, form)
    m = re.search(r'<details class="t520-frame"[^>]*><summary><h2>Réglages des routines</h2></summary>.*?</details>', essentiel, flags=re.S)
    routines = (m.group(0).replace('<details class="t520-frame"', '<details class="t520-frame" open', 1) if m else essentiel)
    body = _section('<div class="t520">' + routines + '</div>', 'Routines du cabinet : heures, jours, signature et exclusions')
    body += _section(web568.preferences(desk, auth, prefix, env, shell=cap), strip=('Voix et conversation rapide', 'Mes agents documentaires'))
    body += _section(_legacy(desk, prefix, auth['csrf'], 'automatismes'), 'Automatismes')
    from .live430 import settings_html
    body += _section(settings_html(desk, prefix, auth['csrf']))
    body += _section('<p>Étape, prochaine action et date limite de chaque dossier ; préparation automatique ou simple observation.</p>'
                     + _links(prefix, (('/conduite', 'Plan des dossiers'),)), 'Conduite des dossiers')   # 5.6.134 (lot AZ)
    body += _section(_links(prefix, (('/parametres/agents', 'Agents et règles'), ('/agents-documents', 'Résultats des agents'))), 'Agents documentaires')
    return body


def _auto_versions_html(desk):
    """5.6.57 : autorisation des nouvelles versions de brouillon (création de fichiers de travail seulement)."""
    on = bool(desk.settings('documents5657:brouillons_auto', False))
    return ('<section class="ax-card" id="brouillons5657"><h2>Nouvelles versions de brouillon</h2><p class="ax-muted">Autorisez une fois l’agent à créer '
            'lui-même la nouvelle version de travail d’un projet (conclusions, courrier, contrat…) dans le sous-dossier de brouillons du dossier. '
            'Il ne remplace jamais un fichier, n’envoie rien, ne dépose rien et ne signe rien ; le contenu reste à relire.</p>'
            '<form class="m5-form" data-api="m5657/documents/auto" data-reload><label class="r52-day"><input type="checkbox" name="actif"%s> '
            'Créer automatiquement les nouvelles versions de brouillon</label><button class="ax-btn" type="submit">Enregistrer</button>'
            '<p role="status" class="m5-status"></p></form></section>') % (' checked' if on else '')


def _documents(desk, auth, prefix, env, cap):
    from . import web440, web_rules568
    body = ''
    try:   # 5.6.128 (P13, D4) : « Mise en forme du cabinet » tirée d'un document de référence, montrée, validée, appliquée aux actes
        from .style56128 import section_html as _style128
        from .web567 import actor as _actor128s
        body += _section(_style128(desk, prefix, _actor128s(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    body += _section(web440.settings_page(desk, auth, prefix, {}, render=cap))
    try:   # 5.6.128 (P11) : lecture fine des tableaux (docling facultatif)
        from .lecture_fine56128 import section_html as _lecture128
        from .web567 import actor as _actor128l
        body += _section(_lecture128(desk, prefix, _actor128l(env)[1]))
    except Exception:   # noqa: BLE001
        pass
    try:   # 5.6.110 (lot S) : « Serveur de documents sur ce poste » en tête de la section 1 (poste et administrateur seulement ; rien sur un serveur)
        from .documents56110 import inserer_carte as _documents110
        from .web567 import actor as _actor110s
        _avant110 = body
        body = _documents110(body, desk, auth, prefix, _actor110s(env)[1])
        if body != _avant110:
            cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v56110-documents.js"></script>'
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; le guide reste la voie
        pass
    body += _section(_auto_versions_html(desk))                 # 5.6.57 : nouvelles versions de brouillon
    try:   # 5.6.118 (lot P1) : conversions de formats — Pandoc téléchargé à la demande (installer, retirer : administrateur)
        from .conversion56118 import section_html as _conversions118
        from .web567 import actor as _actor118p
        body += _section(_conversions118(desk, prefix, _actor118p(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable sans ce bloc
        pass
    body += _section(web_rules568.agendas(desk, auth, prefix, {}, shell=cap))
    body += _section(_legacy(desk, prefix, auth['csrf'], 'modeles'), 'Modèles Word')
    body += _section(_links(prefix, (('/modeles-word', 'Documents du cabinet'), ('/modeles', 'Modèles et livrables'))))
    return body


def _cabinet(desk, auth, prefix, env, cap):
    """5.6.60 : comptes (ancienne rubrique « Comptes »), cabinet et utilisateurs, confidentialité, droits et sécurité."""
    body = _comptes(desk, auth, prefix, env, cap)
    for tab, title in (('cabinet', 'Cabinet et utilisateurs'), ('confidentialite', 'Confidentialité')):
        body += _section(_legacy(desk, prefix, auth['csrf'], tab), title)
    try:   # 5.6.120 (lot QD, Q7) : Confidentialité — où vont les données, fournisseurs, flux examinés, restrictions ; Loi 25 pour un cabinet québécois
        from urllib.parse import parse_qs as _pq120qd
        from .loi25_56120 import section_html as _loi25
        from .web567 import actor as _acteur120qd
        _args120qd = {k: v[0] for k, v in _pq120qd(env.get('QUERY_STRING', ''), max_num_fields=20).items()}
        body += _section(_loi25(desk, prefix, _acteur120qd(env)[1], _args120qd))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="confidentialite56120"><h2>Confidentialité : où vont les données</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.120 (lot QA, Q0.1) : Paramètres › Cabinet › Droit applicable (administrateur ; écran « ce qui change » avant d'enregistrer)
        from urllib.parse import parse_qs as _pq120
        from .juridiction56120 import section_html as _juridiction120
        from .web567 import actor as _acteur120
        _args120 = {k: v[0] for k, v in _pq120(env.get('QUERY_STRING', ''), max_num_fields=20).items()}
        body += _section(_juridiction120(desk, prefix, _acteur120(env)[1], _args120))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="juridiction56120"><h2>Droit applicable</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.109 (lot D, F05) : Paramètres › Cabinet › Prestations et honoraires (catalogue du cabinet, conditions, publication, simulation)
        from urllib.parse import parse_qs
        from .catalogue56109 import section_html as _catalogue109
        from .web567 import actor as _actor109
        _args109 = {k: v[0] for k, v in parse_qs(env.get('QUERY_STRING', ''), max_num_fields=20).items()}
        body += _section(_catalogue109(desk, prefix, *_actor109(env), _args109))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="catalogue56109"><h2>Prestations et honoraires</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.121 (lot FA, FA10) : Paramètres › Cabinet › Barème des diligences (durées et montants par défaut, « à confirmer » jusqu'à l'enregistrement)
        from .facturation_web56121 import section_bareme_html as _bareme121
        from .web567 import actor as _acteur121fa
        body += _section(_bareme121(desk, prefix, *_acteur121fa(env)))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="bareme56121"><h2>Barème des diligences</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.109 (lot H, F09) : Paramètres › Cabinet › Discussions IA (suppression, partage interne, durée de la corbeille : administrateur)
        from .discussions56109 import politique_html as _politique109
        from .web567 import actor as _acteur109
        body += _politique109(desk, prefix, _acteur109(env)[1])
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    body += _section(_links(prefix, (('/parametres/droits', 'Droits et accès des comptes'), ('/securite-ia', 'Sécurité de l’IA'),
                                     ('/parametres/ia-visible', 'Ce que l’IA peut voir'), ('/parametres/gouvernance', 'Données et budget de l’IA'), ('/banc-essai', 'Banc d’essai et état des fonctions'), ('/parametres/journal-audit', 'Journal d’audit'),
                                     ('/tracabilite', 'Traçabilité : données vues par le modèle'))), 'Droits, sécurité et traçabilité')
    from .web567 import actor as _actor70
    if _actor70(env)[1] == 'administrateur':   # 5.6.88 : option du cabinet et état de la double authentification de chaque compte
        from .securite5688 import admin_block as _admin88
        body += _admin88(desk, auth, prefix)
    if _actor70(env)[1] == 'administrateur':   # 5.6.70 : blocage des accès suspects et correctifs PHP du serveur
        from .garde5670 import section_html as _garde, client_ip
        from .php5670 import host_status, settings_html as _php
        try:
            body += _section(_garde(desk.c['state_dir'], client_ip(env)))
        except Exception:   # noqa: BLE001 — la page s'affiche toujours
            pass
        body += _section(_php(host_status()))
    return body


def _poste(desk, auth, prefix, env, cap):
    """5.6.60 : confort (mobile, recherche, clavier), maintenance et diagnostic de l'agent."""
    from . import web490
    sections = web490.confort_sections(desk, auth, prefix, {})
    body = ''
    for key in ('mobile', 'recherche', 'clavier'):
        body += _section(sections.get(key, ''))
        if key == 'mobile':   # 5.6.74 : téléphones associés par QR code
            from .appareils5674 import settings_html as _ap74
            body += _section(_ap74(desk.c['state_dir'], auth, env.get('axiorhub.user')))
    from .contexte56109 import section_html as _local109   # 5.6.109 (lot Q, F13) : « Fichiers de ce poste » (emplacements autorisés, lecture seule)
    from .web567 import actor as _actor109l
    body += _section(_local109(desk, _actor109l(env), prefix, auth))
    try:   # 5.6.103 (lot L) : liaison entre postes du cabinet (poste de travail seulement ; désactivée par défaut)
        from .liaison_web56103 import section_html as _liaison103
        body += _section(_liaison103(desk, auth, prefix, env))
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        pass
    try:   # 5.6.108 (lot S) : synchronisation des postes (poste de travail seulement ; aucune écoute sans espace et poste appairé)
        from .sync56108_web import section_html as _sync108
        body += _section(_sync108(desk, auth, prefix, env))
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        pass
    try:   # 5.6.129 (lot PO) : relier un poste en un geste, Tailscale guidé
        from .postes56129 import section_html as _postes129
        from .web567 import actor as _a129
        body += _section(_postes129(desk, prefix, _a129(env)[1], auth))
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        pass
    from .web567 import actor as _actor88
    if _actor88(env)[1] == 'administrateur':   # 5.6.88 : sauvegarde automatique, export intégral, vérification d'un export
        try:
            from .reversibilite5688 import sections as _rev88
            for part in _rev88(desk, prefix):
                body += _section(part)
        except Exception:   # noqa: BLE001 — la page s'affiche toujours
            pass
    try:   # 5.6.120 (lots PV3, PV6) : méthodes du cabinet — exporter, importer (aperçu), paquets de parcours (administrateur, avocat)
        from .methodes56120 import section_html as _methodes120
        body += _section(_methodes120(desk, prefix, *_actor88(env)))
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        pass
    body += _section(_legacy(desk, prefix, auth['csrf'], 'maintenance'), 'Maintenance')
    try:   # 5.6.93 : charge du serveur (travaux, requêtes au stockage, dernier tour des documents) et fréquence de surveillance
        from .charge_web5693 import section_html as _charge93
        body += _section(_charge93(desk, prefix, *_actor88(env)))
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        pass
    try:   # 5.6.61 : avis de nouvelle version et mise à jour signée
        from .maj5661 import html as _maj
        from .web567 import actor as _actor
        body += _section(_maj(desk, prefix, _actor(env)[1]))
    except Exception:   # noqa: BLE001
        pass
    try:
        from .blocage5660 import html as _blocages
        diag = _blocages(desk, prefix)
    except Exception:   # noqa: BLE001
        diag = ''
    body += _section(diag + _links(prefix, (('/diagnostic', 'Pourquoi rien n’est produit ?'), ('/etat-systeme', 'État du système'),
                                            ('/mise-en-service', 'Mise en service'))), 'Diagnostic de l’agent')
    body += _section(_links(prefix, (('/accueil-administratif', 'Accueil administratif'), ('/a-propos', 'À propos'))), 'Autres pages')
    return body


def _recherche(desk, auth, prefix, env, cap):
    """5.6.60 : sources juridiques et veille (anciennes rubriques « Sources juridiques » et « Veille et recherche Internet »)."""
    from .fonds_juridique56109 import section_html as _fonds109   # 5.6.109 (lot Q, G23) : « Fonds juridique local » (aucune nouvelle page)
    from .web567 import actor as _actor109q
    return _sources(desk, auth, prefix, env, cap) + _section(_fonds109(desk, prefix, _actor109q(env)[1])) + _veille(desk, auth, prefix, env, cap)


def _status_rows(desk):
    """Vue d'ensemble : état lisible de chaque domaine, d'après la configuration enregistrée (aucun test réseau)."""
    c = desk.c
    mail = c.get('mail') or {}
    nc = c.get('nextcloud') or {}
    ollama = c.get('ollama') or {}
    rows = [('connexions', 'Messagerie', ('Configurée — ' + str(mail.get('host'))) if mail.get('host') and mail.get('enabled', True) is not False else 'Non configurée (facultative)'),
            ('stockage', 'Dossiers du cabinet', 'Stockage cloud : ' + str((nc.get('stockage_cloud') or {}).get('provider')).replace('cloud_', '').replace('_', ' ')) if nc.get('stockage_cloud') else
            ('connexions', 'Dossiers du cabinet', 'Dossier local : ' + str(nc.get('local_path')) if nc.get('local_path') else
             ('Nextcloud : ' + str(nc.get('url')) if nc.get('url') and 'example.com' not in str(nc.get('url')) else 'À configurer')),
            ('ia', 'Modèle d’IA local', (str(ollama.get('model')) + ((' — ' + str(ollama.get('url'))) if ollama.get('url') else '')) if ollama.get('model') else 'À configurer')]
    try:
        from .veille5632 import profile
        themes = profile(desk, 'cabinet').get('themes') or []
        rows.append(('recherche', 'Veille juridique', ('%d thème(s) suivi(s)' % len(themes)) if themes else 'Aucun thème suivi'))
    except Exception:   # noqa: BLE001
        pass
    try:
        from .blocage5660 import diagnose
        blocking = [f for f in diagnose(desk.db, c['state_dir']) if f['severity'] == 'bloquant']
        rows.append(('poste', 'File de travail de l’agent', ('%d blocage(s) : %s' % (len(blocking), blocking[0]['title'])) if blocking else 'Aucun blocage détecté'))
    except Exception:   # noqa: BLE001
        pass
    try:   # 5.6.88 : sauvegarde automatique
        from .reversibilite5688 import apercu
        rows.append(('poste', 'Sauvegarde', apercu(desk)))
    except Exception:   # noqa: BLE001
        pass
    try:   # 5.6.61 : mises à jour
        from .maj5661 import available, installed_version
        new = available(desk)
        rows.append(('poste', 'Version d’AxiorHub', ('%s — nouvelle version %s disponible' % (installed_version(), new)) if new else installed_version()))
    except Exception:   # noqa: BLE001
        pass
    try:
        from .bouclier5659 import counts
        n = counts(desk)['a_examiner']
        rows.append(('cabinet', 'Sécurité de l’IA', ('%d alerte(s) à examiner' % n) if n else 'Aucune alerte à examiner'))
    except Exception:   # noqa: BLE001
        pass
    return rows


def _apercu(desk, auth, prefix, env, cap):
    rows = ''.join('<tr><th scope="row">%s</th><td>%s</td><td><a href="%s">Régler</a></td></tr>' % (
        e(label), e(value), e(prefix + '/parametres?rubrique=' + key, quote=True)) for key, label, value in _status_rows(desk))
    cards = ''
    from .web567 import actor as _actor113a
    admin113 = _actor113a(env)[1] == 'administrateur'
    for family, keys in FAMILIES[1:]:
        keys = tuple(k for k in keys if admin113 or k not in ADMIN_ONLY)   # 5.6.113 : rubriques de l'administrateur
        cards += '<section class="p5660-card"><h3>%s</h3><ul>%s</ul></section>' % (e(family), ''.join(
            '<li><a href="%s"><strong>%s</strong></a><span class="ax-muted">%s</span></li>' % (
                e(prefix + '/parametres?rubrique=' + k, quote=True), e(dict((r[0], r[1]) for r in RUBRIQUES)[k]), e(dict((r[0], r[2]) for r in RUBRIQUES)[k]))
            for k in keys))
    etat = _section('<table class="p5660-status"><tbody>%s</tbody></table>' % rows, 'État des réglages')
    if not admin113:
        return etat + '<div class="p5660-cards">%s</div>' % cards
    from .etapes132 import resume_html as _etapes132   # 5.6.132 (lot PM) : les six étapes d'abord, tout le reste sous « Réglages avancés »
    return _etapes132(desk, prefix) + etat + '<details class="p5660-avances132"><summary>Réglages avancés : toutes les rubriques</summary><div class="p5660-cards">%s</div></details>' % cards


# Pages qui gardent leur propre écran (outillage, diagnostics, apprentissage) : accessibles depuis chaque rubrique.
RELATED = (('/mise-en-service', 'Mise en service'), ('/parametres/agents', 'Agents et règles'), ('/apprentissage', 'Apprentissage métier'),
           ('/evaluations', 'Banc juridique'), ('/routage-hybride', 'Routage hybride'), ('/mcp', 'Connecteurs MCP'),
           ('/regles', 'Règles et autonomie'), ('/etat-systeme', 'État du système'), ('/accueil-administratif', 'Accueil administratif'))

def _messagerie(desk, auth, prefix, env, cap):
    from .web5632 import courrier_section
    from .envoi5636 import settings_html
    from urllib.parse import parse_qs
    from .sens5643 import identities_html                      # 5.6.56 (audit 5.6.55, § 3.1)
    args = {k: v[0] for k, v in parse_qs(env.get('QUERY_STRING', ''), max_num_fields=10).items()}
    body = _section(identities_html(desk.c.get('mail', {}), args) + settings_html(desk, prefix) + courrier_section(desk, prefix))
    from .fraude56106 import recommandation_html as _reco107   # 5.6.107 (lot F2) : serveur sans SPF/DKIM/DMARC : recommandation unique (lecture seule)
    body = _reco107(desk) + body
    try:   # 5.6.129 (lot B, étape 1) : comptes de messagerie en tête (registre, migration du compte historique, préférences de rédaction)
        from .comptes56129 import section_html as _comptes129
        from .web567 import actor as _actor129
        body = _section(_comptes129(desk, prefix, *_actor129(env))) + body
        from .pgp56129 import section_html as _pgp129   # étape 5 : clés OpenPGP du cabinet
        body += _section(_pgp129(desk, prefix, _actor129(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        pass
    # 5.6.60 : l'envoi et l'accueil téléphonique rejoignent les courriels (venus de l'ancienne rubrique « Cabinet et accueil »)
    from . import web567, web490
    body += _section(web490.confort_sections(desk, auth, prefix, {}).get('envoi', ''))
    body += _section(web567.preferences_page(desk, auth, prefix, env, shell=cap), keep='Accueil téléphonique et WhatsApp')
    from .visio5670 import settings_html as _visio   # 5.6.70 : visioconférence Jitsi du cabinet
    from .web567 import actor as _actor70
    body += _section(_visio(desk, prefix, _actor70(env)[1]))
    if _actor70(env)[1] == 'administrateur':   # 5.6.71 : réponses « sans dossier » automatiques
        from .web5671 import settings_html as _sans_dossier
        body += _section(_sans_dossier(desk))
    from .courriels_web5696 import reglage_html as _vue5696   # 5.6.96 : vue « À traiter avec le Pilote » (désactivée par défaut)
    body += _section(_vue5696(desk, *_actor70(env)))
    try:   # 5.6.121 (lot RD) : modèle de la rédaction en direct (local par défaut ; externe seulement s'il est choisi, dans les limites du dossier)
        from .redaction56121 import section_html as _rd121
        body += _section(_rd121(desk, prefix, *_actor70(env)))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        body += _section('<section class="ax-card" id="redaction56121"><h2>Rédaction en direct des réponses</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    for _mc127 in ('smime56127', 'sieve56127', 'chrono_diligences56127', 'whatsapp_business56127'):   # 5.6.127 (lot MC) : S/MIME, absence et règles Sieve, chronomètre
        try:
            import importlib as _imp127
            _m127 = _imp127.import_module('.' + _mc127, __package__)
            _owner127, _role127 = _actor70(env)
            _html127 = _m127.section_html(desk, prefix, _owner127, _role127) if _mc127 == 'chrono_diligences56127' else _m127.section_html(desk, prefix, _role127)
            if _html127:
                body += _section(_html127)
        except Exception:   # noqa: BLE001 — la rubrique reste utilisable
            pass
    # 5.6.115 (E1, E3) : « Pourquoi peu de brouillons ? » (7 jours) et l'état des sources d'À relire, retirés de la page À relire
    from .web520 import mail_pipeline_html as _pipeline115
    from .relecture56100 import etat_sources_html as _sources115
    body += _section(_pipeline115(desk, prefix) + _sources115(desk))
    return body


def _veille(desk, auth, prefix, env, cap):
    from .web5632 import veille_settings
    from .web567 import actor
    return _section(veille_settings(desk, env, prefix, admin=actor(env)[1] == 'administrateur'))


def _sources(desk, auth, prefix, env, cap):
    from .web5632 import sources_section
    from .web567 import actor as _actor135
    corps = _section(sources_section(desk, role=_actor135(env)[1]))
    try:   # 5.6.119 (lot C, C6) : choix des sources par le code — familles, marquage réseau/local, groupes, lecture seule prioritaire
        from .selection_sources5697 import section_html as _selection119
        from .web567 import actor as _actor119s
        corps += _section(_selection119(desk, _actor119s(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        corps += _section('<section class="ax-card" id="selection56119"><h2>Choix des sources</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    try:   # 5.6.120 (lot QD, Q5) : sources du Québec et du Canada — liens seulement pour LégisQuébec et CanLII, clé CanLII au coffre, fonds fédéral
        from .sources_qc56120 import section_html as _sources120qd
        from .web567 import actor as _actor120qd
        corps += _section(_sources120qd(desk, prefix, _actor120qd(env)[1]))
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable ; l'absence est dite
        corps += _section('<section class="ax-card" id="sources-qc56120"><h2>Sources du Québec et du Canada</h2><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>')
    return corps


def _comptes(desk, auth, prefix, env, cap):
    from .comptes5642 import section_html   # 5.6.42 : administration du compte de l'interface
    return _section(section_html(desk, auth, prefix))


def _agenda(desk, auth, prefix, env, cap):   # 5.6.116 (C2) : Travail de l'agent › Agenda : rendez-vous proposés par l'IA
    from .creneaux56116 import section_html
    from .web567 import actor
    return (_section(section_html(desk, prefix, actor(env)[1])) +
            _links(prefix, (('/parametres?rubrique=documents#doc568-calendars', 'Agendas reliés (Nextcloud, CalDAV, Google)'), ('/agenda', 'Ouvrir l’agenda'))))


def _horaires(desk, auth, prefix, env, cap):   # 5.6.89 : IA et automatisations › Horaires de fonctionnement
    from .horaires_web5689 import section_html
    from .web567 import actor
    cap.head += '<script defer src="' + e(prefix, quote=True) + '/static/v5689-horaires.js"></script>'
    return section_html(desk, prefix, *actor(env))


def _demarrage(desk, auth, prefix, env, cap):   # 5.6.89 : assistant de démarrage du cabinet
    from .cabinet_web5689 import settings_html
    from .identite56106 import section_html as _logo106   # 5.6.106 (lot D) : logo carré du cabinet (administrateur), affiché en tête de la barre latérale
    from .web567 import actor as _actor106
    from .socle56122 import section_html as _socle122   # 5.6.122 (AD5, AD6) : socle et fonctions à activer, maturité de chacune
    from .desactivees56123 import section_html as _desactivees123   # 5.6.123 : tableau « Fonctions désactivées »
    try:   # 5.6.127 (lot QF) : « Maturité des fonctions » — qualification en conditions réelles, avec l'avocat
        from .qualification_reelle56127 import section_html as _qf127
        _maturite127 = _qf127(desk, prefix, _actor106(env)[1])
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        _maturite127 = ''
    try:   # 5.6.127 (lot MO) : « Objectifs mesurés » — trois objectifs du 15 décembre, mesurés sur des dossiers fictifs, jamais affirmés
        from .objectifs56127 import section_html as _mo127
        _maturite127 += _mo127(desk, prefix, _actor106(env)[1])
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        pass
    try:   # 5.6.128 (lot A) : « Configuration intelligente » en tête (identité, documents, découverte, revue, validation)
        from .configuration56128 import section_html as _configuration128
        _configuration = _section(_configuration128(desk, prefix, _actor106(env)[1]))
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        _configuration = ''
    try:   # 5.6.129 (lot RC) : fonctions peu utilisées ou fragiles, liste proposée (rien n'est retiré sans geste)
        from .surface56129 import section_html as _surface129
        _rc129 = _section(_surface129(desk, prefix, _actor106(env)[1]))
    except Exception:   # noqa: BLE001 — la page s'affiche toujours
        _rc129 = ''
    return (_configuration + _section(_logo106(desk, prefix, _actor106(env)[1])) + _socle122(desk.c, prefix, _actor106(env)[1]) + _maturite127 +
            _rc129 + _desactivees123(desk, prefix, *_actor106(env)) +
            _section(settings_html(desk, auth, prefix, env)))


def _interface(desk, auth, prefix, env, cap):   # 5.6.89 : drapeaux de la nouvelle interface, anciennes vues rangées
    from .ui_drapeaux5689 import anciennes_vues_html, reglages_html
    from .web567 import actor
    from .reactivite56100 import section_cabinet   # 5.6.100 (lot F) : nouvelle interface pour le cabinet (administrateur), le reste dans Mon compte
    from .apparence56109 import section_style_cabinet   # 5.6.113 (lot 7) : style d'affichage proposé par le cabinet (Épuré par défaut)
    return (_aujourdhui_defaut(desk, actor(env)[0]) + section_style_cabinet(desk, actor(env)[1]) + section_cabinet(desk, prefix, actor(env)[1])
            + reglages_html(desk, actor(env)[1] == 'administrateur') + anciennes_vues_html(prefix))


def _aujourdhui_defaut(desk, owner):   # 5.6.122 (lot PT2) : présentation par défaut de la page Aujourd'hui, choisie par chaque personne
    from .aujourdhui56121 import enregistree
    from html import escape as _e
    actuelle = enregistree(desk, owner)
    options = ''.join('<option value="%s"%s>%s</option>' % (v, ' selected' if v == actuelle else '', _e(l)) for v, l in (('essentiel', 'Essentiel'), ('complet', 'Complet')))
    return ('<details class="p5621-section p5660-sec" id="aujourdhui-defaut"><summary>Page Aujourd’hui : présentation par défaut</summary><section class="ax-card">'
            '<form class="m5-form" data-api="m5689/accueil/presentation" data-reload><label>Présentation à l’ouverture d’Aujourd’hui <select name="presentation">%s</select></label>'
            '<button class="ax-btn" type="submit">Enregistrer pour moi</button></form><p class="ax-muted">« Essentiel » : l’essentiel de la journée en trois '
            'cartes ; « Complet » : toutes les listes. Par défaut : Essentiel. Le bouton de la page Aujourd’hui change aussi ce choix.</p></section></details>') % options


def _apparence(desk, auth, prefix, env, cap):   # 5.6.109 (lot H, F10) : couleur du menu de gauche, mode, épingle « Discussions IA » (préférence du compte)
    from .apparence56109 import section_html, section_style_compte
    from .web567 import actor
    return ('<details open class="p5621-section p5660-sec" id="style-affichage"><summary>Style d’affichage</summary>' + section_style_compte(desk, actor(env)[0], 's113-style-p') + '</details>'   # 5.6.113 (lot 7)
            '<details class="p5621-section p5660-sec" id="apparence"><summary>Couleur du menu et affichage</summary>' + section_html(desk, prefix, actor(env)[0]) + '</details>')


def _distance(desk, auth, prefix, env, cap):   # 5.6.122 (AD2, AD12) : Tailscale ou Headscale, téléphones reliés au poste
    from .acces_distance56122 import section_html
    from .web567 import actor
    return section_html(desk, auth, prefix, actor(env)[1])


def _droit(desk, auth, prefix, env, cap):   # 5.6.122 (lots PT1, PT4) : droit du cabinet, packs, outils réglés par le droit, cadrage
    from .droit56122 import section_html
    from .web567 import actor
    return section_html(desk, prefix, actor(env)[1])


def _deontologie(desk, auth, prefix, env, cap):   # 5.6.129 (lots DE, PR4) : déontologie par juridiction, contrat de sous-traitance, avis anonymes
    from .web567 import actor
    import importlib
    role = actor(env)[1]
    body = ''
    for nom in ('deontologie56129', 'avis56129'):
        try:
            body += importlib.import_module('.' + nom, __package__).section_html(desk, prefix, role)
        except Exception:   # noqa: BLE001 — la rubrique reste utilisable
            body += '<section class="ax-card"><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>'
    return '<div class="p5621-section" id="deontologie">' + body + '</div>'


def _reseaux(desk, auth, prefix, env, cap):   # 5.6.129 (lot CS) : réseaux du cabinet
    from .web567 import actor
    try:
        from .reseaux56129 import section_html
        return '<div class="p5621-section" id="reseaux">' + section_html(desk, prefix, actor(env)[1]) + '</div>'
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        return '<section class="ax-card"><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>'


def _integrations(desk, auth, prefix, env, cap):   # 5.6.129 (lot IN) : logiciels de gestion, IA juridiques du cabinet
    from .web567 import actor
    try:
        from .integrations56129 import section_html
        return '<div class="p5621-section" id="integrations">' + section_html(desk, prefix, actor(env)[1]) + '</div>'
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        return '<section class="ax-card"><p class="ax-alert" role="status">Section indisponible pour le moment.</p></section>'


BUILDERS = {'integrations': _integrations, 'reseaux': _reseaux, 'deontologie': _deontologie, 'distance': _distance, 'droit': _droit, 'openwebui': _openwebui, 'donnees': _donnees, 'apercu': _apercu, 'interface': _interface, 'apparence': _apparence, 'demarrage': _demarrage, 'connexions': _connexions, 'stockage': _stockage, 'ia': _ia, 'horaires': _horaires, 'agenda': _agenda, 'voix': _voix, 'routines': _routines, 'documents': _documents,
            'cabinet': _cabinet, 'poste': _poste, 'recherche': _recherche, 'messagerie': _messagerie}


def rubrique_for(path, args):
    if path in ALIASES:
        return ALIASES[path]
    wanted = str(args.get('rubrique') or LEGACY_TABS.get(str(args.get('tab') or ''), '') or 'connexions')
    wanted = RUBRIQUE_ALIASES.get(wanted, wanted)
    return wanted if wanted in BUILDERS else 'connexions'


def refuse(env, path, args):
    """5.6.113 : rubrique réservée à l'administrateur demandée par un autre rôle (web440 répond 403)."""
    from .web567 import actor
    return rubrique_for(path, args) in ADMIN_ONLY and actor(env)[1] != 'administrateur'


def _sidebar(prefix, current, admin=True):
    """Menu latéral par familles, avec une recherche qui filtre les rubriques par mots-clés (libellé, description, mots usuels)."""
    labels = {k: (l, d) for k, l, d in RUBRIQUES}
    groups = ''
    for family, keys in FAMILIES:
        keys = tuple(k for k in keys if admin or k not in ADMIN_ONLY)   # 5.6.113 : rubriques de l'administrateur absentes du menu des autres
        links = ''.join('<a href="%s"%s data-p5660-keys="%s" title="%s">%s</a>' % (
            e(prefix + '/parametres?rubrique=' + k, quote=True), ' aria-current="page"' if k == current else '',
            e((labels[k][0] + ' ' + labels[k][1] + ' ' + KEYWORDS.get(k, '')).lower(), quote=True), e(labels[k][1], quote=True), e(labels[k][0]))
            for k in keys)
        groups += '<div class="p5660-family"><p class="p5660-family-title">%s</p>%s</div>' % (e(family), links)
    tools = ''.join('<a href="%s">%s</a>' % (e(prefix + p, quote=True), e(label)) for p, label in RELATED)
    return ('<aside class="p5660-side"><label class="p5660-find">Trouver un réglage<input type="search" data-p5660-find '
            'placeholder="Ex. signature, Ollama"></label><nav class="p5621-tabs" data-p5660-nav aria-label="Rubriques des paramètres">%s</nav>'
            '<details class="p5660-tools"><summary>Autres pages de réglage et d’outillage</summary>'
            # 5.6.62 : pas de <nav> ici — les règles du menu latéral sombre (« nav a », « aside nav a ») rendaient ces liens blancs sur blanc
            '<div class="p5662-tools" role="navigation" aria-label="Autres pages">%s</div></details></aside>'
            % (groups, tools))


def _toc(body):
    found = re.findall(r'<details class="p5621-section p5660-sec" id="([^"]+)"><summary>(.*?)</summary>', body)
    if len(found) < 2:
        return ''
    return ('<nav class="p5660-toc" aria-label="Sur cette page"><span>Sur cette page :</span>%s'
            '<button type="button" class="ax-btn ghost" data-p5660-all>Tout déplier</button></nav>' % ''.join(
                '<a href="#%s">%s</a>' % (ident, label) for ident, label in found))


def page(desk, auth, prefix, env, args, path='/parametres'):
    from .web440 import shell
    current = rubrique_for(path, args)
    cap = Capture()
    label, desc = next((l, d) for k, l, d in RUBRIQUES if k == current)
    from .i18n5631 import th
    guides = ('<div class="p5631-guides"><a class="button" href="' + e(prefix + '/guide-installation', quote=True) + '">' + th('fn.guide_installation.label') +
              '</a><a class="button ghost" href="' + e(prefix + '/guide-utilisation', quote=True) + '">' + th('fn.guide_utilisation.label') + '</a></div>')   # 5.6.31 (GI01, GU01)
    from .premier56121 import lien_html as _premier121
    guides += _premier121(prefix)   # 5.6.121 (lot PL2) : lien discret vers le premier écran (dossier fictif, ouvrir un dossier, configurer)
    body = '<p class="p5621-intro"><strong>' + e(label) + '</strong> — ' + e(desc) + '</p>'
    nc = desk.c.get('nextcloud') or {}
    if current == 'connexions' and not nc.get('local_path') and 'example.com' in str(nc.get('url', 'example.com')):   # 5.6.24 (F19)
        body += ('<section class="p5621-first" role="note"><h2>Premier lancement : trois étapes</h2>'
                 '<p>Pour un premier document sans rien régler : <a href="' + e(prefix + '/premiers-pas', quote=True) + '">essayez sur un dossier fictif</a>.</p><ol>'
                 '<li><strong>Dossiers</strong> — dans « Nextcloud », cliquez sur <em>📁 Choisir…</em> à côté de « Dossier de travail local » et désignez le dossier de vos dossiers clients '
                 '(ou renseignez l’adresse Nextcloud) ; mettez « / » comme racine si vos dossiers clients sont directement dedans.</li>'
                 '<li><strong>Intelligence artificielle</strong> — vérifiez l’adresse Ollama (locale ou du réseau du cabinet) et le modèle.</li>'
                 '<li><strong>Enregistrer</strong>, puis « Tester Nextcloud / agendas » et « Tester Ollama ».</li></ol>'
                 '<p>La messagerie, les agendas et Invoice Ninja sont facultatifs : leurs fonctions restent inactives tant qu’ils ne sont pas configurés. '
                 'Ce guide disparaît dès qu’un dossier de travail ou Nextcloud est enregistré.</p></section>')
    from .web567 import actor as _actor132
    if path == '/parametres' and not args.get('rubrique') and not args.get('tab') and _actor132(env)[1] == 'administrateur':
        from .etapes132 import resume_html as _etapes132   # 5.6.132 (lot PM) : page d'arrivée des Paramètres
        body = _etapes132(desk, prefix) + body
    content = BUILDERS[current](desk, auth, prefix, env, cap)
    from .reglages56122 import ajouter_aides as _aides122, bascule_html as _bascule122, marquer_avances as _avances122
    content = _aides122(content, current)   # 5.6.122 (lot PT3) : une phrase d'aide sous chaque réglage
    content = content.replace('<details class="p5621-section p5660-sec"', '<details open class="p5621-section p5660-sec"', 1)   # la première ouverte
    # 5.6.122 (lot PT3) : sections sans réglage essentiel masquées en mode « Essentiel » (marquées après la table des matières)
    body += _bascule122() + _toc(content.replace('<details open class=', '<details class=', 1)) + _avances122(content)
    from .web567 import actor as _actor113
    if _actor113(env)[1] == 'administrateur':
        guides = ('<p class="p5631-guides"><a class="button" href="' + e(prefix + '/modele-cabinet?vue=cabinet132', quote=True) + '">Configurer le cabinet en six étapes</a>'   # 5.6.132 (lot PM) : une seule entrée principale
                  '<a class="button ghost" href="' + e(prefix + '/modele-cabinet', quote=True) + '">Mon IA entraînée sur mes données</a>'
                  '<a class="button ghost" href="' + e(prefix + '/modele-cabinet?vue=cabinet132&section=pays', quote=True) + '">Consulter et corriger les règles de délai</a></p>') + guides
    page_html = ('<h1>Paramètres</h1>' + guides + '<div class="p5660-layout">' + _sidebar(prefix, current, _actor113(env)[1] == 'administrateur') +
                 '<div class="p5660-main">' + body + '</div></div>')
    head = cap.head + '<script defer src="' + e(prefix, quote=True) + '/static/v5660.js"></script>'
    head += '<script defer src="' + e(prefix, quote=True) + '/static/v56122-reglages.js"></script>'   # 5.6.122 (lot PT3) : recherche réglage par réglage, Essentiel / Tout
    return shell('Paramètres · ' + label, page_html, prefix, auth['csrf'], '/parametres', head)
