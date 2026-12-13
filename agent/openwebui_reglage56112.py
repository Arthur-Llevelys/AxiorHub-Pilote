"""5.6.112 : réglage automatique de l'Open WebUI du cabinet d'après les réglages d'AxiorHub Pilote (instance neuve ou existante).

Appelé par ``configure-openwebui.py`` (root, sur le serveur : seul root lit le jeton de l'outil) avec une clé d'API d'un ADMINISTRATEUR
d'Open WebUI saisie à l'invite (jamais enregistrée, jamais affichée). Chaque étape relit l'état d'Open WebUI puis écrit seulement ce qui
manque ou a changé (relancer ne crée aucun doublon) ; rien de ce que le cabinet a réglé lui-même n'est retiré.

Étapes (formes essayées sur Open WebUI 0.13.5, ``ghcr.io/open-webui/open-webui@sha256:e0dc5a8b…``) :
- ``outil`` : outil AxiorHub (``integrations/openwebui/axiorhub_tool.py``) créé ou mis à jour (``/api/v1/tools/create`` ou
  ``/id/axiorhub/update``), ses réglages (adresse de l'API AxiorHub, jeton) posés (``/valves/update``), ouvert à tout le cabinet ;
- ``essentiel`` (5.6.114, B4) : outil « AxiorHub essentiel » (``axiorhub_essentiel``), tiré du même fichier mais réduit à une quinzaine de
  fonctions (``ESSENTIELLES``) : sa description, relue par le modèle à chaque message, est bien plus courte. Mêmes réglages que l'outil
  complet (posés par root, ou recopiés de l'outil complet par le service) ; ouvert à tout le cabinet. L'outil complet reste installé ;
- ``connexions`` : connexions compatibles OpenAI (Mistral, OpenRouter, OpenAI, Anthropic, Gemini) et Ollama d'AxiorHub ajoutées
  (``/openai/config/update``, ``/ollama/config/update``) ; une clé de fournisseur n'est transmise que si la personne l'a accepté ;
- ``mcp`` : connecteurs MCP actifs du registre d'AxiorHub ajoutés aux serveurs d'outils (``/api/v1/configs/tool_servers``, type
  ``mcp``) ; leur jeton suit la même règle que les clés ;
- ``competences`` : compétences approuvées par un avocat dans AxiorHub (texte déclaratif seulement) copiées (``/api/v1/skills``) ;
- ``modele`` : modèle « AxiorHub Avocat » (invite système ``SYSTEM-PROMPT-AXIORHUB.md``, outil et compétences AxiorHub) sur un modèle de
  base réellement proposé par Open WebUI, ouvert à tout le cabinet et choisi par défaut s'il n'y en a aucun (``/api/v1/configs/models``) ;
  5.6.114 (B6) : modèle de base et outil attaché (essentiel par défaut) choisis dans Paramètres › Open WebUI ; « Imposer “AxiorHub Avocat”
  comme modèle par défaut » (case de l'administrateur, décochée par défaut) remplace un modèle par défaut déjà choisi ;
- ``invites`` : invites ``/dossier``, ``/echeances``, ``/courriel``, ``/recherche`` (``/api/v1/prompts``) ;
- ``permissions`` : clés d'API permises aux comptes (``/api/v1/users/default/permissions``) ;
- ``parametres`` : chaque modèle employé par AxiorHub et proposé par Open WebUI reçoit les paramètres de génération d'AxiorHub (fonction
  « assistant », profil Juridique par défaut : température, top_p, top_k, min_p, pénalité de répétition, contexte, sans « réflexion »),
  filtrés comme AxiorHub les transmet au fournisseur ; le modèle « AxiorHub Avocat » reçoit les mêmes ;
- ``voix`` : synthèse (Kokoro ou Chatterbox : même serveur, même voix, même vitesse ; ElevenLabs si sa clé est acceptée ; Brindille et
  eSpeak, propres à AxiorHub : voix du navigateur) et dictée (``/api/v1/audio/config``). 5.6.114 (B3) : la dictée d'Open WebUI
  (faster-whisper intégré, sans carte graphique dans l'image livrée) ne reprend plus la taille de la dictée d'AxiorHub (jusqu'à
  ``large-v3-turbo`` : plusieurs minutes par phrase) : ``base`` par défaut (déjà dans l'image d'Open WebUI : aucun téléchargement),
  ``small`` au plus sans carte graphique, réglable par l'administrateur.
Accès « tout le cabinet » : ``{'principal_type': 'user', 'principal_id': '*', 'permission': 'read'}`` (lecture seule).

5.6.118 (lot M, ``openwebui_integrations56118``) : ce qu'AxiorHub crée porte sa marque et le souvenir de ce qu'il a écrit ; une valeur changée
à la main dans Open WebUI n'est jamais défaite, rien n'est supprimé. ``mcp`` tient à jour les serveurs d'outils (jeton remplacé, connecteur
coupé ou retiré : désactivé) ; sources juridiques et registres jamais recopiés, et aucune requête ne part si elle contient une de leurs clés
(``Client.interdites``) ; ``moteur`` règle la connexion du moteur local retenu (ou la désactive au retour à Ollama) ; ``serveur_mcp`` propose
AxiorHub comme serveur d'outils MCP (désactivé tant que non qualifié) ; ``modele`` rebase « AxiorHub Avocat » sur le modèle retenu, avec la
variante courte de l'invite pour un modèle Qwen du moteur local.
"""
import json
import re
from urllib.parse import quote, urlsplit

from .common import Stop

OUTIL_ID = 'axiorhub'
OUTIL_ESSENTIEL_ID = 'axiorhub_essentiel'
MODELE_ID = 'axiorhub-avocat'
# 5.6.114 (B4) : fonctions de l'outil « AxiorHub essentiel » (dossiers, courriels à traiter, échéances, agenda, tâches, recherche, synthèse
# d'un dossier, brouillon supervisé, tableau de bord, analyse AxiorHub, suivi d'une opération).
ESSENTIELLES = ('afficher_le_tableau_de_bord', 'afficher_les_priorites_du_jour', 'lister_les_signaux_proactifs', 'afficher_le_portefeuille_actif',
                'ouvrir_un_dossier', 'lire_la_chronologie', 'lister_les_courriels_a_traiter', 'lire_l_agenda_sur_une_periode',
                'lister_les_taches_nextcloud', 'rechercher_dans_le_cabinet', 'demander_une_analyse_axiorhub', 'preparer_un_brouillon_de_reponse',
                'confirmer_un_brouillon', 'refuser_un_brouillon', 'verifier_une_operation')
PUBLIC = [{'principal_type': 'user', 'principal_id': '*', 'permission': 'read'}]
COMPATIBLES = {'openai': 'https://api.openai.com/v1', 'mistral': 'https://api.mistral.ai/v1', 'openrouter': 'https://openrouter.ai/api/v1',
               'anthropic': 'https://api.anthropic.com/v1', 'gemini': 'https://generativelanguage.googleapis.com/v1beta/openai'}
INVITES = (
    ('dossier', 'Point sur un dossier', 'Avec l’outil AxiorHub, fais le point sur le dossier {{dossier}} : faits, procédure, échéances, pièces, '
     'dernières correspondances et prochaines actions. Cite les pièces et les dates exactes ; signale ce qui manque.'),
    ('echeances', 'Mes échéances', 'Avec l’outil AxiorHub, liste mes échéances et audiences des {{jours}} prochains jours, dossier par dossier, '
     'de la plus proche à la plus lointaine, avec ce qui reste à préparer.'),
    ('courriel', 'Projet de réponse à un courriel', 'Avec l’outil AxiorHub, prépare un projet de réponse au dernier courriel du dossier {{dossier}}. '
     'Ne l’envoie pas : propose-le à la relecture dans AxiorHub et rappelle les points à vérifier.'),
    ('recherche', 'Recherche juridique', 'Recherche juridique : {{question}}. Donne la règle, la jurisprudence pertinente et les sources exactes '
     '(textes, décisions, dates) ; distingue ce qui est certain de ce qui reste à vérifier.'),
)
ETATS = ('fait', 'a_jour', 'saute', 'echec')


class ErreurOpenWebUI(Stop):
    """Code d'erreur public (jamais la réponse d'Open WebUI). 5.6.113 : sous-classe de ``Stop`` — les pages d'AxiorHub la traitent comme
    leurs autres refus (``str(ex)`` est le code)."""


class Client:
    """Client UNIQUE de l'API d'Open WebUI (5.6.113, lot 0.3 : réglage, comptes, conversations) : HTTPS (certificat vérifié, aucune redirection
    suivie) ; HTTP seulement pour une adresse de bouclage (instance de ce serveur). Chaque appel passe d'abord par la passerelle des sorties
    du service (``common.EGRESS_GUARD`` : relevé des destinations, mode « local strict ») ; elle ne reçoit ni la clé, ni les paramètres de
    l'adresse, ni le corps (un mot de passe ou une clé peuvent y être). ``transport`` (ou ``Client.TRANSPORT``, posé pour tout le processus) :
    faux Open WebUI des essais, appelé ``transport(methode, chemin, corps)`` — avec la clé en quatrième argument s'il porte ``recoit_cle``."""
    TRANSPORT = None

    def __init__(self, base, cle, delai=60, transport=None, sans_cle=False, local_seulement=False):
        """5.6.114 (§ 2 point 8) : ``local_seulement`` — Open WebUI de CE poste (adresse de bouclage seulement) : rien ne quitte la machine,
        l'appel n'est pas inscrit au journal des envois vers l'extérieur (la passerelle est tout de même consultée). Ignoré pour une autre
        adresse."""
        p = urlsplit(str(base or '').strip())
        boucle = (p.hostname or '') in ('127.0.0.1', 'localhost', '::1')
        self.local_seulement = bool(local_seulement and boucle)
        if not p.hostname or p.username or p.password or p.query or p.fragment or not (p.scheme == 'https' or (p.scheme == 'http' and boucle)):
            raise ErreurOpenWebUI('adresse_openwebui_invalide')
        if not sans_cle and not re.fullmatch(r'[A-Za-z0-9._\-]{8,512}', str(cle or '')):
            raise ErreurOpenWebUI('cle_admin_invalide')
        cle = '' if sans_cle else cle   # 5.6.114 : lecture publique (``/api/config``) sans aucune clé
        self.p, self.cle, self.delai = p, cle, delai
        self.transport = transport if transport is not None else Client.TRANSPORT
        # 5.6.118 (lot M4) : valeurs des clés des registres et des bases juridiques ; une requête qui en contient une n'est pas envoyée
        self.interdites = frozenset()

    def _controler(self, corps):
        """5.6.118 (lot M4) : aucune clé de registre ni de base juridique ne part vers Open WebUI (contrôle avant tout envoi)."""
        if not self.interdites or corps is None:
            return
        texte = json.dumps(corps, ensure_ascii=False)
        brut = json.dumps(corps)
        if any(v and (v in texte or v in brut) for v in self.interdites):
            raise ErreurOpenWebUI('cle_registre_bloquee')

    def _garde(self, methode, chemin, corps, volume=None):
        from . import common
        if common.EGRESS_GUARD is None:   # hors processus de service (commande de root, essais) : aucune passerelle posée
            return

        class _Garde:
            local_only = self.local_seulement   # 5.6.114 : Open WebUI de ce poste (bouclage) : pas un envoi vers l'extérieur
            volume56113 = (volume if volume is not None else
                           0 if corps is None else len(json.dumps(corps, ensure_ascii=False).encode('utf-8')))   # 5.6.113 : journal des envois (taille seulement)
        url = '%s://%s%s%s' % (self.p.scheme, self.p.netloc, self.p.path.rstrip('/'), chemin.split('?', 1)[0])
        try:
            common.EGRESS_GUARD(_Garde(), methode, url, None if corps is None else '[corps JSON non transmis à la passerelle]')
        except ErreurOpenWebUI:
            raise
        except Stop as ex:
            raise ErreurOpenWebUI(str(ex).split(':')[0]) from None

    def appel(self, methode, chemin, corps=None):
        self._controler(corps)
        self._garde(methode, chemin, corps)
        if self.transport is not None:   # essais : faux Open WebUI
            return self._faux(methode, chemin, corps)
        donnees = None if corps is None else json.dumps(corps, ensure_ascii=False).encode('utf-8')
        return self._http(methode, chemin, donnees, 'application/json' if corps is not None else '')

    def _faux(self, methode, chemin, corps):
        if getattr(self.transport, 'recoit_cle', False):
            return self.transport(methode, chemin, corps, self.cle)
        return self.transport(methode, chemin, corps)

    def envoyer_fichier(self, chemin, nom, octets, type_mime='audio/wav'):
        """5.6.114 (B3) : envoi d'UN fichier (``multipart/form-data``, champ ``file``), par exemple un son de test pour la dictée d'Open WebUI.
        Le faux Open WebUI des essais reçoit ``{'fichier': nom, 'type': type_mime, 'taille': n}``."""
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,80}', nom or '') or not re.fullmatch(r'[a-z]+/[a-z0-9.+-]+', type_mime or ''):
            raise ErreurOpenWebUI('fichier_invalide')
        self._garde('POST', chemin, None, volume=len(octets))
        if self.transport is not None:
            return self._faux('POST', chemin, {'fichier': nom, 'type': type_mime, 'taille': len(octets)})
        import secrets
        borne = 'axiorhub' + secrets.token_hex(16)
        donnees = (('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\nContent-Type: %s\r\n\r\n' % (borne, nom, type_mime))
                   .encode('ascii') + bytes(octets) + ('\r\n--%s--\r\n' % borne).encode('ascii'))
        return self._http('POST', chemin, donnees, 'multipart/form-data; boundary=' + borne)

    def _http(self, methode, chemin, donnees, type_contenu):
        import http.client
        import ssl
        conn = (http.client.HTTPSConnection(self.p.hostname, self.p.port or 443, timeout=self.delai, context=ssl.create_default_context())
                if self.p.scheme == 'https' else http.client.HTTPConnection(self.p.hostname, self.p.port or 80, timeout=self.delai))
        entetes = {'Accept': 'application/json', 'User-Agent': 'AxiorHub-Pilote'}
        if self.cle:
            entetes['Authorization'] = 'Bearer ' + self.cle
        if type_contenu:
            entetes['Content-Type'] = type_contenu
        try:
            conn.request(methode, self.p.path.rstrip('/') + chemin, body=donnees, headers=entetes)
            r = conn.getresponse()
            brut, statut = r.read(20_000_000), r.status
        except (OSError, http.client.HTTPException, ssl.SSLError):
            raise ErreurOpenWebUI('openwebui_injoignable') from None
        finally:
            conn.close()
        try:
            return statut, (json.loads(brut.decode('utf-8')) if brut else None)
        except ValueError:
            return statut, None

    def lire_ndjson(self, chemin, maximum=20_000_000):
        """5.6.114 (§ 2 point 8) : lecture d'une réponse NDJSON (une ligne JSON par élément, ex. ``GET /api/v1/chats/all``). Rend
        ``(statut, liste)`` ; une ligne illisible est ignorée. Le faux Open WebUI des essais rend directement ``(statut, liste)``."""
        self._garde('GET', chemin, None)
        if self.transport is not None:
            return self._faux('GET', chemin, None)
        import http.client
        import ssl
        conn = (http.client.HTTPSConnection(self.p.hostname, self.p.port or 443, timeout=self.delai, context=ssl.create_default_context())
                if self.p.scheme == 'https' else http.client.HTTPConnection(self.p.hostname, self.p.port or 80, timeout=self.delai))
        entetes = {'Accept': 'application/x-ndjson', 'User-Agent': 'AxiorHub-Pilote'}
        if self.cle:
            entetes['Authorization'] = 'Bearer ' + self.cle
        try:
            conn.request('GET', self.p.path.rstrip('/') + chemin, headers=entetes)
            r = conn.getresponse()
            brut, statut = r.read(maximum), r.status
        except (OSError, http.client.HTTPException, ssl.SSLError):
            raise ErreurOpenWebUI('openwebui_injoignable') from None
        finally:
            conn.close()
        out = []
        for ligne in brut.decode('utf-8', 'replace').splitlines():
            try:
                x = json.loads(ligne) if ligne.strip() else None
            except ValueError:
                continue
            if isinstance(x, dict):
                out.append(x)
        return statut, out

    def exiger(self, methode, chemin, corps=None):
        statut, data = self.appel(methode, chemin, corps)
        if statut in (401, 403):
            raise ErreurOpenWebUI('cle_admin_refusee')
        if statut >= 400:
            raise ErreurOpenWebUI('http_%d sur %s' % (statut, chemin.split('?')[0]))
        return data


def verifier_admin(client):
    """La clé est celle d'un administrateur : la lecture des connexions est réservée aux administrateurs."""
    data = client.exiger('GET', '/openai/config')
    if not isinstance(data, dict) or 'OPENAI_API_BASE_URLS' not in data:
        raise ErreurOpenWebUI('reponse_inattendue')
    return True


def _resultat(etape, etat, detail):
    return {'etape': etape, 'etat': etat, 'detail': detail}


# ------------------------------------------------------------------------------------------------ outil AxiorHub
def outil_existant(client):
    """Identifiant de l'outil AxiorHub déjà présent : ``axiorhub``, sinon une copie importée à la main sous un autre identifiant (nom ou
    identifiant contenant « axiorhub » et source portant ``AXIORHUB_API_TOKEN``) ; ``''`` s'il n'y en a pas."""
    statut, actuel = client.appel('GET', '/api/v1/tools/id/' + OUTIL_ID)
    if statut == 200 and isinstance(actuel, dict):
        return OUTIL_ID
    for item in client.exiger('GET', '/api/v1/tools/') or []:
        if not isinstance(item, dict):
            continue
        ident = str(item.get('id') or '')
        if 'axiorhub' not in (ident + ' ' + str(item.get('name') or '')).lower() or not re.fullmatch(r'[A-Za-z0-9_]{1,100}', ident):
            continue
        statut, detail = client.appel('GET', '/api/v1/tools/id/' + ident)
        if statut == 200 and isinstance(detail, dict) and 'AXIORHUB_API_TOKEN' in str(detail.get('content') or ''):
            return ident
    return ''


def outil(client, source, api_url, jeton):
    ident = outil_existant(client)
    if ident:
        actuel = client.exiger('GET', '/api/v1/tools/id/' + ident) or {}
        forme = {'id': ident, 'name': actuel.get('name') or 'AxiorHub Pilote', 'content': source,
                 'meta': actuel.get('meta') or {'description': 'Dossiers, courriels, agenda et documents du cabinet (AxiorHub Pilote)', 'manifest': {}}}
        meme = actuel.get('content') == source
        if not meme:
            client.exiger('POST', '/api/v1/tools/id/%s/update' % ident, forme)
        cree = False
    else:
        ident = OUTIL_ID
        client.exiger('POST', '/api/v1/tools/create', {'id': OUTIL_ID, 'name': 'AxiorHub Pilote', 'content': source,
                                                        'meta': {'description': 'Dossiers, courriels, agenda et documents du cabinet (AxiorHub Pilote)',
                                                                 'manifest': {}}})
        meme, cree = False, True
    valves = client.exiger('GET', '/api/v1/tools/id/%s/valves' % ident) or {}
    voulues = dict(valves) if isinstance(valves, dict) else {}
    voulues.update({'AXIORHUB_API_URL': api_url, 'AXIORHUB_API_TOKEN': jeton})
    if voulues != valves:
        client.exiger('POST', '/api/v1/tools/id/%s/valves/update' % ident, voulues)
    client.exiger('POST', '/api/v1/tools/id/%s/access/update' % ident, {'access_grants': PUBLIC})
    nom = '' if ident == OUTIL_ID else ' (copie déjà importée « %s », mise à jour sans doublon)' % ident
    if cree:
        return _resultat('outil', 'fait', 'Outil AxiorHub installé, relié à %s, ouvert à tout le cabinet.' % api_url)
    if meme and voulues == valves:
        return _resultat('outil', 'a_jour', 'Outil AxiorHub déjà à jour%s.' % nom)
    return _resultat('outil', 'fait', 'Outil AxiorHub mis à jour (version de ce serveur, réglages d’accès à AxiorHub)%s.' % nom)


def source_essentiel(source):
    """Source de l'outil « AxiorHub essentiel » : le fichier de l'outil complet (même code, mêmes garde-fous, même version), titre et
    description changés, réduit aux fonctions ``ESSENTIELLES`` (les autres sont retirées de la classe avant qu'Open WebUI ne la lise)."""
    texte = str(source or '')
    texte = re.sub(r'(?m)^title: .*$', 'title: AxiorHub essentiel', texte, count=1)
    texte = re.sub(r'(?m)^description: .*$', 'description: Dossiers, courriels à traiter, échéances, agenda, recherche et brouillons du cabinet '
                   '(fonctions essentielles, réponses plus rapides).', texte, count=1)
    return texte.rstrip('\n') + (
        '\n\n\n# 5.6.114 (B4) : outil « AxiorHub essentiel » — seules ces fonctions restent ; leur description, relue par le modèle à chaque '
        'message,\n# est bien plus courte que celle de l’outil complet (qui reste installé et peut être ajouté à une conversation).\n'
        '_ESSENTIELLES = %r\n'
        'for _nom in [n for n, f in list(vars(Tools).items()) if callable(f) and not n.startswith("_") and n != "Valves"]:\n'
        '    if _nom not in _ESSENTIELLES:\n'
        '        delattr(Tools, _nom)\n') % (ESSENTIELLES,)


def essentiel(client, source, api_url='', jeton=''):
    """Outil « AxiorHub essentiel » créé ou mis à jour à côté de l'outil complet. Réglages : ceux donnés par root (adresse, jeton), sinon
    recopiés de l'outil complet déjà réglé (le service ne lit jamais le jeton ailleurs que dans Open WebUI)."""
    if not api_url or not jeton:
        complet = outil_existant(client)
        if not complet:
            return _resultat('essentiel', 'saute', 'Outil AxiorHub complet absent : lancez d’abord sudo axiorhub-mail openwebui sur le serveur.')
        v = client.exiger('GET', '/api/v1/tools/id/%s/valves' % complet) or {}
        api_url, jeton = str(v.get('AXIORHUB_API_URL') or ''), str(v.get('AXIORHUB_API_TOKEN') or '')
        if not jeton:
            return _resultat('essentiel', 'saute', 'Outil AxiorHub complet sans jeton : lancez sudo axiorhub-mail openwebui sur le serveur.')
        reprises = {k: v[k] for k in ('TIMEOUT_SECONDS', 'JOB_WAIT_SECONDS', 'APPEL_MAX_SECONDS') if k in v}
    else:
        reprises = {}
    forme = {'id': OUTIL_ESSENTIEL_ID, 'name': 'AxiorHub essentiel', 'content': source,
             'meta': {'description': 'Fonctions essentielles d’AxiorHub Pilote : dossiers, courriels à traiter, échéances, agenda, recherche, brouillons',
                      'manifest': {}}}
    statut, actuel = client.appel('GET', '/api/v1/tools/id/' + OUTIL_ESSENTIEL_ID)
    cree = not (statut == 200 and isinstance(actuel, dict))
    meme = (not cree) and actuel.get('content') == source
    if cree:
        client.exiger('POST', '/api/v1/tools/create', forme)
    elif not meme:
        client.exiger('POST', '/api/v1/tools/id/%s/update' % OUTIL_ESSENTIEL_ID, dict(forme, meta=actuel.get('meta') or forme['meta']))
    valves = client.exiger('GET', '/api/v1/tools/id/%s/valves' % OUTIL_ESSENTIEL_ID) or {}
    voulues = dict(valves) if isinstance(valves, dict) else {}
    voulues.update(reprises)
    voulues.update({'AXIORHUB_API_URL': api_url, 'AXIORHUB_API_TOKEN': jeton})
    if voulues != valves:
        client.exiger('POST', '/api/v1/tools/id/%s/valves/update' % OUTIL_ESSENTIEL_ID, voulues)
    client.exiger('POST', '/api/v1/tools/id/%s/access/update' % OUTIL_ESSENTIEL_ID, {'access_grants': PUBLIC})
    if cree:
        return _resultat('essentiel', 'fait', 'Outil « AxiorHub essentiel » installé (%d fonctions), ouvert à tout le cabinet.' % len(ESSENTIELLES))
    if meme and voulues == valves:
        return _resultat('essentiel', 'a_jour', 'Outil « AxiorHub essentiel » déjà à jour.')
    return _resultat('essentiel', 'fait', 'Outil « AxiorHub essentiel » mis à jour.')


def outil_essentiel_present(client):
    statut, actuel = client.appel('GET', '/api/v1/tools/id/' + OUTIL_ESSENTIEL_ID)
    return statut == 200 and isinstance(actuel, dict)


# ------------------------------------------------------------------------------------------------ connexions IA
def fournisseurs_compatibles(registre):
    """Connexions d'AxiorHub reprises par Open WebUI : (id, type, adresse, modèle, fichier de clé). ChatGPT (abonnement) et Ollama à part."""
    out = []
    for pid, cfg in sorted((registre or {}).items()):
        if not isinstance(cfg, dict) or cfg.get('type') not in COMPATIBLES or cfg.get('enabled') is False:
            continue
        url = str(cfg.get('url') or '').strip().rstrip('/') or COMPATIBLES[cfg['type']]
        if cfg['type'] == 'gemini':
            url = COMPATIBLES['gemini']
        out.append({'id': pid, 'type': cfg['type'], 'url': url, 'modele': str(cfg.get('model') or ''), 'secret_file': str(cfg.get('secret_file') or '')})
    return out


def connexions(client, fournisseurs, cles, ollama_url=''):
    """``cles`` : {id: clé} pour les seuls fournisseurs dont la personne a accepté la transmission ; sans clé, la connexion est ajoutée
    désactivée (à compléter dans Open WebUI)."""
    faites = []
    config = client.exiger('GET', '/openai/config') or {}
    urls = list(config.get('OPENAI_API_BASE_URLS') or [])
    keys = list(config.get('OPENAI_API_KEYS') or [])
    confs = dict(config.get('OPENAI_API_CONFIGS') or {})
    while len(keys) < len(urls):
        keys.append('')
    change = False
    for f in fournisseurs:
        cle = cles.get(f['id'], '')
        if f['url'] in urls:
            i = urls.index(f['url'])
            if cle and keys[i] != cle:
                keys[i] = cle
                confs.setdefault(str(i), {})['enable'] = True
                change = True
                faites.append('%s : clé mise à jour' % f['id'])
            continue
        urls.append(f['url'])
        keys.append(cle)
        confs[str(len(urls) - 1)] = {'enable': bool(cle), 'tags': [], 'prefix_id': '', 'model_ids': [f['modele']] if f['modele'] else [],
                                     'connection_type': 'external'}
        change = True
        faites.append('%s : %s' % (f['id'], 'ajoutée' if cle else 'ajoutée désactivée, clé à saisir dans Open WebUI'))
    if change:
        client.exiger('POST', '/openai/config/update', {'ENABLE_OPENAI_API': True if any(confs.get(str(i), {}).get('enable', True) and keys[i]
                                                                                        for i in range(len(urls))) else bool(config.get('ENABLE_OPENAI_API')),
                                                        'OPENAI_API_BASE_URLS': urls, 'OPENAI_API_KEYS': keys, 'OPENAI_API_CONFIGS': confs})
    if ollama_url:
        oc = client.exiger('GET', '/ollama/config') or {}
        ourls = list(oc.get('OLLAMA_BASE_URLS') or [])
        if ollama_url not in ourls or not oc.get('ENABLE_OLLAMA_API'):
            if ollama_url not in ourls:
                ourls.append(ollama_url)
            client.exiger('POST', '/ollama/config/update', {'ENABLE_OLLAMA_API': True, 'OLLAMA_BASE_URLS': ourls,
                                                             'OLLAMA_API_CONFIGS': dict(oc.get('OLLAMA_API_CONFIGS') or {})})
            faites.append('Ollama (%s) : ajouté' % ollama_url)
    if not faites:
        return _resultat('connexions', 'a_jour', 'Connexions IA déjà présentes.')
    return _resultat('connexions', 'fait', 'Connexions IA : ' + ' ; '.join(faites) + '.')


def registre_fournisseurs(config):
    from .ai_gateway import provider_registry
    return provider_registry(config)


# ------------------------------------------------------------------------------------------------ connecteurs MCP
def connecteurs_mcp(extensions):
    """Connecteurs actifs recopiés vers Open WebUI ; OAuth écartés (à relier par chacun). 5.6.118 (lot M4) : les sources juridiques et
    registres (catalogue ``sources5632``, adaptateurs intégrés, Pappers, Infogreffe, Légifrance, Judilibre…) ne sont jamais recopiés :
    Open WebUI les interroge par l'outil AxiorHub (``openwebui_integrations56118.est_source_juridique``)."""
    from .openwebui_integrations56118 import est_source_juridique
    out, ecartes = [], []
    for item in (extensions or {}).values():
        if not isinstance(item, dict) or item.get('kind') != 'connector' or not item.get('enabled') or not item.get('endpoint'):
            continue
        if est_source_juridique(item):
            continue
        if item.get('auth_type') not in ('none', 'bearer', None, ''):
            ecartes.append(str(item.get('name') or item.get('id')))   # OAuth : à relier dans Open WebUI (l'autorisation est personnelle)
            continue
        out.append({'id': str(item.get('id') or ''), 'nom': str(item.get('name') or item.get('id') or ''), 'url': str(item['endpoint']),
                    'auth': 'bearer' if item.get('auth_type') == 'bearer' else 'none', 'secret_file': str(item.get('secret_file') or '')})
    return out, ecartes


def mcp(client, connecteurs, cles, ecartes=()):
    """5.6.118 (lot M1) : serveurs d'outils tenus à jour (marque ``info.id`` « axiorhub-… » : jeton changé → remplacé ; connecteur coupé ou
    retiré → désactivé, jamais supprimé ; serveur ajouté par le cabinet jamais touché) : ``openwebui_integrations56118.mcp``."""
    from .openwebui_integrations56118 import mcp as tenir_a_jour
    return tenir_a_jour(client, connecteurs, cles, ecartes)


# ------------------------------------------------------------------------------------------------ compétences
def competences_axiorhub(extensions):
    out = []
    for item in (extensions or {}).values():
        if (isinstance(item, dict) and item.get('kind') in ('skill', 'plugin') and item.get('enabled') and item.get('reviewed')
                and str(item.get('skill_text') or '').strip()):
            ident = 'axiorhub-' + re.sub(r'[^a-z0-9_-]', '-', str(item.get('id') or '').lower())[:60]
            out.append({'id': ident, 'nom': str(item.get('name') or item.get('id')), 'texte': str(item['skill_text'])[:80_000]})
    return out


def competences(client, liste):
    faites, ids = [], []
    for c in liste:
        forme = {'id': c['id'], 'name': c['nom'], 'description': 'Compétence approuvée dans AxiorHub Pilote', 'content': c['texte']}
        statut, actuel = client.appel('GET', '/api/v1/skills/id/' + quote(c['id'], safe=''))
        if statut == 200 and isinstance(actuel, dict):
            if actuel.get('content') != c['texte'] or actuel.get('name') != c['nom']:
                client.exiger('POST', '/api/v1/skills/id/%s/update' % quote(c['id'], safe=''), forme)
                faites.append(c['nom'] + ' (mise à jour)')
        else:
            client.exiger('POST', '/api/v1/skills/create', forme)
            faites.append(c['nom'])
        client.exiger('POST', '/api/v1/skills/id/%s/access/update' % quote(c['id'], safe=''), {'access_grants': PUBLIC})
        ids.append(c['id'])
    if not liste:
        return _resultat('competences', 'saute', 'Aucune compétence approuvée dans AxiorHub.'), ids
    if not faites:
        return _resultat('competences', 'a_jour', 'Compétences déjà à jour.'), ids
    return _resultat('competences', 'fait', 'Compétences copiées : ' + ', '.join(faites) + '.'), ids


# ------------------------------------------------------------------------------------------------ modèle AxiorHub Avocat
def modeles_disponibles(client):
    data = client.exiger('GET', '/api/models') or {}
    return [str(m.get('id')) for m in (data.get('data') or []) if isinstance(m, dict) and m.get('id') and m.get('id') != MODELE_ID]


def proprietaires(client):
    """{modèle: « ollama » ou « openai »} d'après Open WebUI (``owned_by``)."""
    data = client.exiger('GET', '/api/models') or {}
    return {str(m.get('id')): str(m.get('owned_by') or '') for m in (data.get('data') or []) if isinstance(m, dict) and m.get('id')}


def choisir_base(disponibles, prefere=''):
    if prefere and prefere in disponibles:
        return prefere
    return disponibles[0] if disponibles else ''


def modele(client, systeme, base, competences_ids=(), defaut=True, params=None, outil_id=OUTIL_ID, outils=None, imposer=False):
    """``params`` : paramètres de génération d'AxiorHub pour ce modèle de base (``parametres_axiorhub``), posés avec l'invite système.
    5.6.114 (B6) : ``outils`` (liste des outils attachés, l'outil essentiel par défaut ; sinon ``[outil_id]``) ; ``imposer`` : « AxiorHub
    Avocat » devient le modèle par défaut de tout le cabinet même si un autre avait été choisi (case de l'administrateur)."""
    from .openwebui_integrations56118 import MARQUE_VARIANTE, _ecrire_si, empreinte
    outils = [x for x in (outils or [outil_id]) if x]
    if not base:
        return _resultat('modele', 'saute', 'Aucun modèle proposé par Open WebUI : ajoutez une connexion IA, puis relancez ce réglage.')
    voulus = dict(params or {})
    voulus['system'] = systeme
    # 5.6.118 (lot M5) : souvenir de ce qu'AxiorHub a écrit (``meta.axiorhub``, empreintes) : une valeur changée à la main dans Open WebUI
    # (invite système, paramètre, modèle de base, outils) n'est jamais défaite ; une valeur qu'AxiorHub change l'est si Open WebUI a
    # encore la précédente. Modèle sans souvenir (5.6.112 à 5.6.117) : repris une fois.
    souvenir_neuf = {'base': empreinte(base), 'toolIds': empreinte(list(outils)), 'skillIds': empreinte(list(competences_ids))}
    souvenir_neuf.update({'p:' + k: empreinte(v) for k, v in voulus.items()})
    forme = {'id': MODELE_ID, 'base_model_id': base, 'name': 'AxiorHub Avocat',
             'meta': {'description': 'Assistant du cabinet relié à AxiorHub Pilote (dossiers, courriels, agenda)', 'toolIds': list(outils),
                      'skillIds': list(competences_ids), 'axiorhub': souvenir_neuf}, 'params': voulus}
    statut, actuel = client.appel('GET', '/api/v1/models/model?id=' + MODELE_ID)
    gardes = []
    if statut == 200 and isinstance(actuel, dict) and actuel.get('id') == MODELE_ID:
        meta = dict(actuel.get('meta') or {})
        souvenir = dict(meta['axiorhub']) if isinstance(meta.get('axiorhub'), dict) else None
        p_act = dict(actuel.get('params') or {})
        p_new, memoire = dict(p_act), dict(souvenir or {})
        for k, v in voulus.items():
            ecrire, g = _ecrire_si(p_act.get(k), v, souvenir, 'p:' + k)
            if ecrire:
                p_new[k] = v
            if g:
                gardes.append(k)
            else:
                memoire['p:' + k] = empreinte(v)
        base_new = actuel.get('base_model_id')
        ecrire, g = _ecrire_si(base_new, base, souvenir, 'base')
        if ecrire:
            base_new = base
        if g:
            gardes.append('base_model_id')
        else:
            memoire['base'] = empreinte(base)
        meta_new = dict(meta)
        for cle_m, voulu in (('toolIds', list(outils)), ('skillIds', list(competences_ids))):
            ecrire, g = _ecrire_si(list(meta.get(cle_m) or []), voulu, souvenir, cle_m)
            if ecrire:
                meta_new[cle_m] = voulu
            if g:
                gardes.append(cle_m)
            else:
                memoire[cle_m] = empreinte(voulu)
        meta_new['axiorhub'] = memoire
        pareil = p_new == p_act and base_new == actuel.get('base_model_id') and meta_new == meta
        if not pareil:
            client.exiger('POST', '/api/v1/models/model/update?id=' + MODELE_ID,
                          {'id': MODELE_ID, 'base_model_id': base_new, 'name': actuel.get('name') or 'AxiorHub Avocat', 'meta': meta_new, 'params': p_new})
        cree = False
        base_effective, systeme_effectif = base_new, p_new.get('system')
    else:
        client.exiger('POST', '/api/v1/models/create', forme)
        pareil, cree = False, True
        base_effective, systeme_effectif = base, systeme
    client.exiger('POST', '/api/v1/models/model/access/update', {'id': MODELE_ID, 'access_grants': PUBLIC})
    impose = False
    if defaut or imposer:
        conf = client.exiger('GET', '/api/v1/configs/models') or {}
        # un modèle par défaut choisi par le cabinet est gardé, sauf si l'administrateur a coché « Imposer “AxiorHub Avocat” » (5.6.114)
        if not conf.get('DEFAULT_MODELS') or (imposer and conf.get('DEFAULT_MODELS') != MODELE_ID):
            conf = dict(conf)
            conf['DEFAULT_MODELS'] = MODELE_ID
            client.exiger('POST', '/api/v1/configs/models', conf)
            pareil, impose = False, True
    note = ' ; outil%s : %s' % ('s' if len(outils) > 1 else '', ', '.join(outils))
    if impose and imposer:
        note += ' ; imposé comme modèle par défaut de tout le cabinet'
    garde = (' Réglages changés à la main dans Open WebUI, gardés : %s.' % ', '.join('invite système' if g == 'system' else g for g in gardes)) if gardes else ''
    if cree:
        r = _resultat('modele', 'fait', 'Modèle « AxiorHub Avocat » créé sur %s, ouvert à tout le cabinet%s%s.'
                      % (base, '' if not (defaut or imposer) else ' (choisi par défaut s’il n’y en avait aucun)', note))
    else:
        r = _resultat('modele', 'a_jour' if pareil else 'fait', 'Modèle « AxiorHub Avocat » ' + ('déjà à jour.' if pareil else 'mis à jour (base %s%s).'
                                                                                              % (base_effective, note)) + garde)
    r['modele'] = {'base': str(base_effective or ''), 'gardes': gardes, 'systeme_garde': 'system' in gardes,
                   'variante_qwen': MARQUE_VARIANTE in str(systeme_effectif or '')}
    return r


# ------------------------------------------------------------------------------------------------ invites
def invites(client, liste=INVITES):
    existantes = {str(x.get('command')): x for x in (client.exiger('GET', '/api/v1/prompts/') or []) if isinstance(x, dict)}
    faites = []
    for commande, nom, texte in liste:
        forme = {'command': commande, 'name': nom, 'content': texte}
        actuelle = existantes.get(commande)
        if actuelle:
            if actuelle.get('content') == texte and actuelle.get('name') == nom:
                continue
            ident = str(actuelle.get('id'))
            client.exiger('POST', '/api/v1/prompts/id/%s/update' % quote(ident, safe=''), forme)
        else:
            ident = str((client.exiger('POST', '/api/v1/prompts/create', forme) or {}).get('id') or '')
        if ident:
            client.exiger('POST', '/api/v1/prompts/id/%s/access/update' % quote(ident, safe=''), {'access_grants': PUBLIC})
        faites.append('/' + commande)
    if not faites:
        return _resultat('invites', 'a_jour', 'Invites déjà à jour.')
    return _resultat('invites', 'fait', 'Invites installées : ' + ', '.join(faites) + '.')


# ------------------------------------------------------------------------------------------------ permissions des comptes
def permissions(client):
    """Clés d'API permises aux utilisateurs (« Conversations IA » : conversation propre au dossier, compte créé par AxiorHub)."""
    perm = client.exiger('GET', '/api/v1/users/default/permissions') or {}
    if (perm.get('features') or {}).get('api_keys') is True:
        return _resultat('permissions', 'a_jour', 'Clés d’API déjà permises aux comptes du cabinet.')
    perm = json.loads(json.dumps(perm))
    perm.setdefault('features', {})['api_keys'] = True
    client.exiger('POST', '/api/v1/users/default/permissions', perm)
    return _resultat('permissions', 'fait', 'Clés d’API permises aux comptes du cabinet (conversation propre à chaque dossier).')


# 5.6.113 (essai réel) : Open WebUI 0.13.5 refuse (403 « A human administrator session is required to change MFA settings ») toute écriture
# de /api/v1/auths/admin/config faite avec une clé d'API dès que le corps contient un champ de la double authentification, même inchangé ;
# un champ absent du corps n'est pas modifié. Ces champs ne sont donc jamais renvoyés : la double authentification reste l'affaire d'une
# session d'administrateur dans Open WebUI.
CHAMPS_MFA = ('ENABLE_MFA', 'MFA_ALLOW_OAUTH_BYPASS', 'MFA_ALLOW_TRUSTED_HEADER_BYPASS')
# 5.6.121 (lot OW3) : réglages d'administration d'Open WebUI (noms relevés dans les sources de la 0.14.0, ``routers/auths.py`` et
# ``config.py``) des fonctions qui doublent AxiorHub : synchronisation CalDAV des agendas dans les deux sens, automatisations programmables
# et leurs déclencheurs par webhook, tâches des dossiers, équipes (partage). Les mêmes noms servent de variables d'environnement au premier
# démarrage (``install-openwebui.py``).
DOUBLONS_AXIORHUB = ('ENABLE_CALENDAR_CALDAV', 'ENABLE_AUTOMATIONS', 'ENABLE_AUTOMATION_WEBHOOKS', 'ENABLE_TASKS', 'ENABLE_TEAMS')


def config_admin_a_ecrire(conf):
    """Corps d'écriture de /api/v1/auths/admin/config : l'objet relu, sans les champs de la double authentification ni la réponse
    ``sessions_revoked`` (jamais un réglage)."""
    return {k: v for k, v in dict(conf or {}).items() if k not in CHAMPS_MFA and not str(k).startswith('MFA_') and k != 'sessions_revoked'}


def administration(client, fermer_inscription=False, choix_cabinet=None):
    """Clés d'API activées (comptes créés par AxiorHub) ; inscription publique fermée si le cabinet l'a accepté (AxiorHub crée les comptes).
    Lecture puis écriture du réglage complet : rien d'autre n'est changé. 5.6.113 : un réglage choisi depuis les Paramètres
    (``choix_cabinet``, ``openwebui_parametres56113``) n'est jamais défait."""
    conf = client.exiger('GET', '/api/v1/auths/admin/config') or {}
    voulu = {'ENABLE_API_KEYS': True}
    if fermer_inscription:
        voulu['ENABLE_SIGNUP'] = False
    # 5.6.121 (lot OW3) : fonctions d'Open WebUI qui doublent AxiorHub (agendas synchronisés dans les deux sens, automatisations, tâches des
    # dossiers, équipes) éteintes par défaut, seulement si la version installée les a (réglage présent) ; l'administrateur les rallume
    # depuis Paramètres › Open WebUI (choix du cabinet, jamais défait ici).
    voulu.update({k: False for k in DOUBLONS_AXIORHUB if k in conf})
    voulu = {k: v for k, v in voulu.items() if k not in (choix_cabinet or {})}
    if all(conf.get(k) == v for k, v in voulu.items()):
        return _resultat('administration', 'a_jour', 'Réglages d’administration déjà conformes.')
    eteintes = [k for k in DOUBLONS_AXIORHUB if k in voulu and conf.get(k) is not False]
    conf = dict(conf)
    conf.update(voulu)
    client.exiger('POST', '/api/v1/auths/admin/config', config_admin_a_ecrire(conf))
    return _resultat('administration', 'fait', 'Clés d’API activées' + (' ; inscription publique fermée (AxiorHub crée les comptes du cabinet)'
                                                                     if fermer_inscription else '') +
                     (' ; fonctions qui doublent AxiorHub éteintes : ' + ', '.join(eteintes) if eteintes else '') + '.')


# ------------------------------------------------------------------------------------------------ paramètres de génération
PARAMS_OPENWEBUI = ('temperature', 'top_p', 'top_k', 'min_p', 'repeat_penalty', 'repeat_last_n', 'seed')


def _params_identiques(actuels, voulus):
    return all(actuels.get(k) == v for k, v in voulus.items())


def vu_depuis_conteneur(url):
    """Une adresse de bouclage d'AxiorHub n'est pas joignable depuis le conteneur d'Open WebUI : host.docker.internal à la place."""
    p = urlsplit(url or '')
    if not p.hostname:
        return ''
    if p.hostname in ('127.0.0.1', 'localhost', '::1'):
        return '%s://host.docker.internal%s%s' % (p.scheme or 'http', (':%d' % p.port) if p.port else '', p.path.rstrip('/'))
    return str(url).rstrip('/')


def parametres_axiorhub(config, fournisseur='ollama'):
    """Paramètres de la fonction « assistant » d'AxiorHub (profil choisi : Juridique par défaut), filtrés comme AxiorHub les transmet à ce
    fournisseur (``profil5634.provider_options`` : un paramètre non pris en charge n'est pas posé ; Mistral à température 0 : top_p 1)."""
    from . import profil5634
    r = profil5634.resolve(config, 'assistant', 'complex')
    envoyes, _ = profil5634.provider_options(fournisseur, r['temperature'], r['sampling'])
    out = {k: v for k, v in envoyes.items() if k in PARAMS_OPENWEBUI}
    if fournisseur == 'openai_local':   # 5.6.118 (lot M5) : moteur local — outils intégrés d'Unsloth et raisonnement visible coupés
        from .openwebui_integrations56118 import params_moteur
        propres = params_moteur(config)
        if propres:
            out['custom_params'] = propres
    if fournisseur == 'ollama':
        out['num_ctx'] = profil5634.context_window(r)
        if (config.get('ollama') or {}).get('disable_thinking', True):
            out['think'] = False                       # comme AxiorHub : pas de « réflexion » longue pour Qwen et les modèles qui la proposent
    return out


def modeles_axiorhub(config):
    """{modèle: type de fournisseur} des modèles qu'AxiorHub emploie (routes des fonctions, modèles rapide, complexe et de contrôle)."""
    from .ai_gateway import provider_registry
    registre = provider_registry(config)
    routage = config.get('model_routing') or {}
    out = {}
    for cle in ('fast_model', 'complex_model', 'control_model'):
        if routage.get(cle):
            out[str(routage[cle])] = 'ollama'
    if (config.get('ollama') or {}).get('model'):
        out.setdefault(str(config['ollama']['model']), 'ollama')
    for route in routage.values():
        if isinstance(route, dict) and route.get('model'):
            out[str(route['model'])] = str((registre.get(str(route.get('provider') or 'ollama')) or {}).get('type') or 'ollama')
    for cfg in registre.values():
        if isinstance(cfg, dict) and cfg.get('model') and cfg.get('type') in COMPATIBLES and cfg.get('enabled') is not False:
            out.setdefault(str(cfg['model']), str(cfg['type']))
    from .openwebui_integrations56118 import moteur_retenu   # 5.6.118 (lot M5) : modèle retenu du moteur local
    m = moteur_retenu(config)
    if m.get('actif') and m.get('modele'):
        out[m['modele']] = 'openai_local'
    return out


def parametres(client, modeles, config):
    """Chaque modèle d'AxiorHub proposé par Open WebUI reçoit les mêmes paramètres de génération que dans AxiorHub (réglage du modèle de
    base dans Open WebUI) ; un modèle qu'Open WebUI ne propose pas n'est pas créé."""
    proposes = set(modeles_disponibles(client))
    faits, deja, absents = [], [], []
    for ident, genre in sorted(modeles.items()):
        if ident not in proposes:
            absents.append(ident)
            continue
        voulus = parametres_axiorhub(config, genre)
        statut, actuel = client.appel('GET', '/api/v1/models/model?id=' + quote(ident, safe=''))
        if statut == 200 and isinstance(actuel, dict) and actuel.get('id') == ident:
            if _params_identiques(actuel.get('params') or {}, voulus):
                deja.append(ident)
                continue
            forme = {'id': ident, 'base_model_id': actuel.get('base_model_id'), 'name': actuel.get('name') or ident,
                     'meta': actuel.get('meta') or {}, 'params': dict(actuel.get('params') or {}, **voulus)}
            client.exiger('POST', '/api/v1/models/model/update?id=' + quote(ident, safe=''), forme)
        else:
            client.exiger('POST', '/api/v1/models/create', {'id': ident, 'base_model_id': None, 'name': ident, 'meta': {}, 'params': voulus})
            client.exiger('POST', '/api/v1/models/model/access/update', {'id': ident, 'access_grants': PUBLIC})
        faits.append('%s (%s)' % (ident, ', '.join('%s %s' % (k, v) for k, v in voulus.items())))
    note = (' Non proposés par Open WebUI : %s.' % ', '.join(absents)) if absents else ''
    if not faits:
        return _resultat('parametres', 'a_jour' if deja else 'saute', ('Paramètres déjà identiques à AxiorHub.' if deja else
                                                                       'Aucun modèle d’AxiorHub proposé par Open WebUI.') + note)
    return _resultat('parametres', 'fait', 'Paramètres alignés sur AxiorHub : ' + ' ; '.join(faits) + '.' + note)


# ------------------------------------------------------------------------------------------------ voix (synthèse et dictée)
WHISPER = {'rapide': 'base', 'equilibre': 'small', 'precis': 'large-v3-turbo'}   # tailles des modèles de dictée d'AxiorHub (whisper.cpp)
# 5.6.114 (B3) : tailles admises pour la dictée intégrée d'Open WebUI (faster-whisper). Sans carte graphique : ``small`` au plus ; ``base`` par
# défaut (fourni dans l'image d'Open WebUI : aucun téléchargement au premier usage).
WHISPER_SANS_CARTE = ('tiny', 'base', 'small')
WHISPER_AVEC_CARTE = WHISPER_SANS_CARTE + ('medium', 'large-v3-turbo')
WHISPER_DEFAUT = 'base'


def whisper_openwebui(reglage=None):
    """Taille du modèle de dictée d'Open WebUI d'après le réglage de l'administrateur (``openwebui_reglage56114``), plafonnée."""
    reglage = reglage if isinstance(reglage, dict) else {}
    permis = WHISPER_AVEC_CARTE if reglage.get('carte_graphique') is True else WHISPER_SANS_CARTE
    taille = str(reglage.get('dictee') or WHISPER_DEFAUT)
    return taille if taille in permis else (permis[-1] if taille in WHISPER_AVEC_CARTE else WHISPER_DEFAUT)


def voix_axiorhub(config, dictee=None, vitesse=1.0, cle_voix='', reglage=None):
    """(réglage TTS, réglage STT, remarques) d'Open WebUI correspondant aux voix d'AxiorHub. ``cle_voix`` : clé ElevenLabs acceptée.
    5.6.114 (B3) : ``dictee`` (réglage de la dictée d'AxiorHub) ne fixe plus la taille du modèle de dictée d'Open WebUI : ``reglage``
    (administrateur, ``openwebui_reglage56114``) la fixe, plafonnée (``whisper_openwebui``)."""
    from .voix5694 import fournisseur
    sp = config.get('speech568') or {}
    choix = fournisseur(config)
    notes = []
    if choix in ('kokoro', 'chatterbox'):
        tts = {'ENGINE': 'openai', 'OPENAI_API_BASE_URL': vu_depuis_conteneur(str(sp.get('url') or 'http://127.0.0.1:8880')) + '/v1',
               'OPENAI_API_KEY': '', 'MODEL': str(sp.get('model') or choix),
               'VOICE': str(sp.get('voice') or ('ff_siwis' if choix == 'kokoro' else 'default')), 'OPENAI_PARAMS': {'speed': float(vitesse)}}
        notes.append('voix %s « %s » (même serveur de voix qu’AxiorHub)' % (choix, tts['VOICE']))
    elif choix == 'elevenlabs' and cle_voix:
        tts = {'ENGINE': 'elevenlabs', 'API_KEY': cle_voix, 'VOICE': str(sp.get('voice') or ''), 'MODEL': str(sp.get('model') or 'eleven_multilingual_v2')}
        notes.append('voix ElevenLabs « %s »' % tts['VOICE'])
    else:
        tts = {'ENGINE': ''}
        notes.append({'brindille': 'la voix Brindille d’AxiorHub ne tourne que dans AxiorHub : Open WebUI lit avec la voix française du navigateur',
                      'espeak': 'eSpeak n’a pas d’interface pour Open WebUI : Open WebUI lit avec la voix française du navigateur',
                      'elevenlabs': 'clé ElevenLabs non transmise : Open WebUI lit avec la voix du navigateur'}.get(
                          choix, 'voix du navigateur'))
    modele = whisper_openwebui(reglage)
    stt = {'ENGINE': '', 'WHISPER_MODEL': modele}
    notes.append('dictée Whisper « %s » %s' % (modele, 'déjà fournie par Open WebUI' if modele == 'base' else
                                                 '(téléchargée par Open WebUI au premier usage)'))
    return tts, stt, notes


def voix(client, tts, stt, notes=()):
    actuel = client.exiger('GET', '/api/v1/audio/config') or {}
    t, s = dict(actuel.get('tts') or {}), dict(actuel.get('stt') or {})
    if all(t.get(k) == v for k, v in tts.items()) and all(s.get(k) == v for k, v in stt.items()):
        return _resultat('voix', 'a_jour', 'Voix déjà alignées sur AxiorHub : ' + ' ; '.join(notes) + '.')
    t.update(tts)
    s.update(stt)
    statut, _ = client.appel('POST', '/api/v1/audio/config/update', {'tts': t, 'stt': s})
    if statut in (401, 403):
        raise ErreurOpenWebUI('cle_admin_refusee')
    relu = client.exiger('GET', '/api/v1/audio/config') or {}   # 0.13.5 : réglage enregistré puis erreur 500 si Whisper ne peut se charger
    ok = (all((relu.get('tts') or {}).get(k) == v for k, v in tts.items()) and all((relu.get('stt') or {}).get(k) == v for k, v in stt.items()))
    if not ok:
        return _resultat('voix', 'echec', 'Open WebUI n’a pas enregistré les réglages de voix (http_%d).' % statut)
    return _resultat('voix', 'fait', 'Voix alignées sur AxiorHub : ' + ' ; '.join(notes) + '.')


# ------------------------------------------------------------------------------------------------ enchaînement
# 5.6.118 (lot M) : ``moteur`` (M5 : moteur local retenu, ou retour à Ollama) et ``serveur_mcp`` (M3 : AxiorHub proposé comme serveur
# d'outils MCP) ; sans leur entrée (``moteur``, ``serveur_mcp``), ces étapes ne disent rien.
ETAPES = ('administration', 'permissions', 'outil', 'essentiel', 'connexions', 'moteur', 'mcp', 'serveur_mcp', 'competences', 'parametres', 'modele',
          'invites', 'voix')
REFUS_LISIBLES = {'cle_registre_bloquee': 'Étape bloquée : une clé de registre ou de base juridique figurait dans la requête ; rien n’a été envoyé '
                                          'à Open WebUI.'}


def _base_modele(client, entrees, reglage):
    """(modèle de base, genre) de « AxiorHub Avocat ». Choix de l'administrateur (Paramètres) s'il est proposé ; 5.6.118 (lot M5) : moteur
    local retenu → son modèle (jamais un autre modèle pris au hasard s'il n'est pas encore proposé : ``''``) ; sinon modèle de l'assistant."""
    disponibles = modeles_disponibles(client)
    entrees['_modeles_vus'] = list(disponibles)
    choisi = str(reglage.get('base') or '')   # modèle de base choisi dans les Paramètres, s'il est encore proposé
    m = entrees.get('moteur') if isinstance(entrees.get('moteur'), dict) else {}
    if choisi in disponibles:
        base = choisi
    elif m.get('actif') and m.get('modele'):
        base = m['modele'] if m['modele'] in disponibles else ''
        if base:
            return base, 'openai_local'
        entrees['_moteur_absent'] = m['modele']
        return '', ''
    else:
        base = choisir_base(disponibles, entrees.get('modele_prefere') or '')
    if m.get('actif') and base and base == m.get('modele'):
        return base, 'openai_local'
    genre = (modeles_axiorhub(entrees.get('config') or {}).get(base)
             or ('ollama' if proprietaires(client).get(base) == 'ollama' else 'openai'))
    return base, genre


def regler(client, entrees, etapes=ETAPES, journal=None):
    """``entrees`` : source, api_url, jeton, systeme, fournisseurs, cles_fournisseurs, ollama_url, connecteurs, cles_mcp, ecartes_mcp,
    competences, modele_prefere, config (AxiorHub, pour les paramètres et les voix), tts, stt, notes_voix ; 5.6.114 : ``reglage114``
    (Paramètres › Open WebUI : modèle de base, défaut imposé, outil attaché, dictée). Une étape en échec n'arrête pas les suivantes (sauf
    la clé refusée ou Open WebUI injoignable) ; le résultat la dit. Les modèles proposés par Open WebUI sont rendus dans
    ``entrees['_modeles_vus']`` (liste du formulaire des Paramètres)."""
    reglage = entrees.get('reglage114') if isinstance(entrees.get('reglage114'), dict) else {}
    out, ids = [], []
    interdites = entrees.get('_interdites')
    if interdites:   # 5.6.118 (lot M4) : clés des registres et des bases juridiques, jamais envoyées à Open WebUI
        client.interdites = frozenset(str(v) for v in interdites if v)
    from . import openwebui_integrations56118 as R118
    for nom in etapes:
        try:
            if nom == 'administration':
                r = administration(client, bool(entrees.get('fermer_inscription')), entrees.get('choix_cabinet'))
            elif nom == 'permissions':
                r = permissions(client)
            elif nom == 'parametres':
                r = parametres(client, modeles_axiorhub(entrees.get('config') or {}), entrees.get('config') or {})
            elif nom == 'voix':
                if not entrees.get('tts'):
                    continue
                tts = {k: v for k, v in entrees['tts'].items() if 'tts.' + k not in (entrees.get('choix_cabinet') or {})}   # 5.6.113 : voix choisie dans les Paramètres gardée
                r = voix(client, tts, entrees['stt'], entrees.get('notes_voix') or ())
            elif nom == 'outil':
                r = outil(client, entrees['source'], entrees['api_url'], entrees['jeton'])
            elif nom == 'essentiel':
                if not entrees.get('source'):
                    continue
                r = essentiel(client, source_essentiel(entrees['source']), entrees.get('api_url') or '', entrees.get('jeton') or '')
            elif nom == 'connexions':
                r = connexions(client, entrees.get('fournisseurs') or [], entrees.get('cles_fournisseurs') or {}, entrees.get('ollama_url') or '')
            elif nom == 'moteur':   # 5.6.118 (lot M5)
                if 'moteur' not in entrees:
                    continue
                r = R118.moteur(client, entrees['moteur'], entrees.get('ollama_url') or '')
                if r is None:
                    continue
            elif nom == 'mcp':
                r = mcp(client, entrees.get('connecteurs') or [], entrees.get('cles_mcp') or {}, entrees.get('ecartes_mcp') or ())
            elif nom == 'serveur_mcp':   # 5.6.118 (lot M3)
                if 'serveur_mcp' not in entrees:
                    continue
                r = R118.serveur_mcp(client, entrees['serveur_mcp'])
                if r is None:
                    continue
            elif nom == 'competences':
                r, ids = competences(client, entrees.get('competences') or [])
            elif nom == 'modele':
                base, genre = _base_modele(client, entrees, reglage)
                if not base and entrees.get('_moteur_absent'):
                    r = _resultat('modele', 'saute', 'Modèle du moteur local « %s » pas encore proposé par Open WebUI : « AxiorHub Avocat » garde sa '
                                  'base ; vérifiez la connexion du moteur local, puis relancez la synchronisation.' % entrees['_moteur_absent'])
                else:
                    complet = outil_existant(client) or OUTIL_ID
                    outils = ([OUTIL_ESSENTIEL_ID] if reglage.get('outil', 'essentiel') != 'complet' and outil_essentiel_present(client)
                              else [complet])
                    r = modele(client, R118.systeme_adapte(entrees['systeme'], base, genre), base, ids,
                               params=parametres_axiorhub(entrees['config'], genre) if entrees.get('config') else None,
                               outil_id=complet, outils=outils, imposer=reglage.get('imposer') is True)
            elif nom == 'invites':
                r = invites(client)
            else:
                continue
        except ErreurOpenWebUI as ex:
            if str(ex) in ('cle_admin_refusee', 'openwebui_injoignable'):
                raise
            r = _resultat(nom, 'echec', REFUS_LISIBLES.get(str(ex), 'Open WebUI a refusé cette étape (%s).' % ex))
        out.append(r)
        if journal:
            journal(r)
    return out
