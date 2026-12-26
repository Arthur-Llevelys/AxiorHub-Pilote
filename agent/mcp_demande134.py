"""5.6.134 (lot MCP) : « Ajoute le connecteur MCP de X », « trouve-moi un MCP pour Y » dans une discussion.

Le catalogue intégré d'abord. Sinon le navigateur supervisé du poste (``navigateur5673`` : une séance, vue en direct, prise de main, arrêt)
cherche la page du fournisseur. Aucune IA ne conduit cette séance ni ne lit ces pages : le programme relève des adresses par motifs, sur le
site même du fournisseur, et l'avocat confirme le site avant tout ajout. Le reste d'une page — y compris des ordres — n'est ni suivi, ni
affiché, ni gardé.

Compte, mot de passe, conditions, paiement et captcha : l'avocat, dans la fenêtre. Étape de la clé : vue en direct coupée (``Ecran.couper``) ;
au clic « Enregistrer cette clé », le programme lit la sélection ou le champ désigné et le range au coffre. La clé n'est ni montrée, ni
journalisée, ni gardée dans la séance."""
from datetime import datetime, timezone
import json
import re
import threading
from urllib.parse import parse_qs, quote, urlsplit

from . import mcp_perso134 as P
from .common import Stop
from .ordalie56113 import PiloteNavigateur

ATTENTE = 30 * 60
MAX_SITES, MAX_PAGES = 3, 5
MOTEUR = 'https://duckduckgo.com/html/?q='
SCHEMA = """CREATE TABLE IF NOT EXISTS demandes134_mcp(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, role TEXT NOT NULL, fil TEXT NOT NULL DEFAULT '',
 service TEXT NOT NULL, sorte TEXT NOT NULL, adresse TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '',
 trouve TEXT NOT NULL DEFAULT '{}', connecteur TEXT NOT NULL DEFAULT '', seance TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL, modifie TEXT NOT NULL)"""
EXPORT_EXCLUES = (('demandes134_mcp', 'Suivi technique des recherches de connecteurs ; les connecteurs ajoutés sont exportés.'),)
FINIS = ('ajoute', 'refusee', 'arretee', 'echec')
ETATS = {'a_lancer': 'Dans quelques secondes', 'en_cours': 'Recherche en cours', 'cle_attendue': 'Clé à enregistrer', 'compte_attendu': 'Compte à connecter',
         'ajoute': 'Connecteur ajouté', 'refusee': 'Abandonné : rien n’est ajouté', 'arretee': 'Arrêté', 'echec': 'Non trouvé'}
MESSAGES = {
    'demande134_absente': 'Cette recherche est introuvable.',
    'demande134_finie': 'Cette étape est déjà terminée.',
    'demande134_ailleurs': 'La fenêtre du navigateur n’est plus ouverte. Collez la clé dans le champ ci-dessous.',
    'recherche134_vide': 'Aucune page officielle n’a été trouvée. Écrivez « ajoute le connecteur MCP de » suivi de l’adresse du site, ou ajoutez-le vous-même dans « Mes connecteurs ».',
    'recherche134_sans_adresse': 'Aucune adresse de connecteur n’a été trouvée sur ce site. Demandez-la au fournisseur, puis ajoutez-la dans « Mes connecteurs ».',
    'recherche134_autre_site': 'La page donne une adresse sur un autre site. Par prudence, elle n’est pas reprise. Vérifiez-la auprès du fournisseur, puis ajoutez-la dans « Mes connecteurs ».',
    'cle134_non_lue': 'Aucune clé n’a été lue. Dans la fenêtre du navigateur, sélectionnez la clé entière ou cliquez dans son champ, puis recommencez.',
    'cle134_mot_de_passe': 'Ce champ est masqué comme un mot de passe : il n’a pas été lu. Affichez la clé, sélectionnez-la, puis recommencez.',
    'cle134_autre_site': 'La fenêtre n’est pas sur le site confirmé : rien n’a été lu. Revenez sur la page de la clé, puis recommencez.',
    'arrete_par_l_avocat': 'Vous avez arrêté la recherche.',
    'delai_de_decision_depasse': 'Aucune réponse pendant trente minutes : la recherche s’est fermée.',
    'service_redemarre': 'L’application a été fermée pendant la recherche.',
    'ia_en_pause': 'L’assistant est en pause. Reprenez-le, puis redemandez.',
}


def message(code):
    code = str(code or '').split(':')[0]
    return MESSAGES.get(code) or P.message(code)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    desk.db.execute(SCHEMA)
    desk.db.commit()


# ------------------------------------------------------------------------------------------------ intention
_POLI = r"(?:(?:bonjour|merci|svp|s'il\s+(?:te|vous)\s+plait|ok|alors|et|puis|maintenant)[\s,.:!]+)*(?:(?:peux-tu|pouvez-vous|pourrais-tu|pourriez-vous|tu\s+peux|vous\s+pouvez|je\s+(?:veux|voudrais|souhaite))\s+(?:me\s+|m')?)?"
_OBJET = r"(?:(?:le|un|ce|mon|notre|du)\s+)?(?:nouveau\s+)?(?:(?:connecteur|serveur|outil)\s+mcp|mcp|connecteur)"
_AJOUTER = re.compile(r"^" + _POLI + r"(?:ajoute[rsz]?|installe[rsz]?|branche[rsz]?|configure[rsz]?|connecte[rsz]?|enregistre[rsz]?)(?:-(?:moi|nous))?\s+" + _OBJET + r"\s*(?:de\s+la\s+|de\s+l'|du\s+|des\s+|de\s+|d'|pour\s+|:\s*)?(?P<x>.*)$")
_TROUVER = re.compile(r"^" + _POLI + r"(?:trouve[rsz]?|cherche[rsz]?|recherche[rsz]?|deniche[rsz]?|propose[rsz]?)(?:-(?:moi|nous))?\s+(?P<force>quand\s+meme\s+)?" + _OBJET + r"\s+(?:pour|qui|de\s+la|de\s+l'|du|des|de|d')\s*(?P<x>.+)$")
_FIN = re.compile(r"\s*(?:,|;|\.(?:\s|$)|!|\?|\bs'il\s+(?:te|vous)\s+plait\b|\bsvp\b|\bmerci\b|\bdans\s+(?:axiorhub|le\s+logiciel|mes\s+connecteurs|le\s+navigateur)\b|\b(?:avec|via)\s+le\s+navigateur\b|\bet\s+(?:enregistre|obtiens|recupere|ajoute|installe|demande)\w*\b|\ba\s+mes\s+connecteurs\b).*$")
_ADRESSE = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,24}(?:/[^\s,;»\"']*)?", re.I)


def intention(texte):
    """``{'sorte': 'ajouter'|'trouver', 'service', 'adresse', 'force'}`` ou ``None``. Seul un ordre clair compte, en tête de message : une
    question sur les MCP (« à quoi sert… », « faut-il ajouter… ») ne déclenche rien."""
    brut = re.sub(r'\s+', ' ', str(texte or '').replace('’', "'")).strip()
    if not 6 <= len(brut) <= 400:
        return None
    p = ''.join((P.plier(c) or ' ')[:1] for c in brut)
    sorte, m = 'ajouter', _AJOUTER.match(p)
    if not m:
        sorte, m = 'trouver', _TROUVER.match(p)
    if not m or not m.group('x').strip():
        return None
    x = brut[m.start('x'):m.end('x')]
    adresse = _ADRESSE.search(x)
    if adresse:
        url = adresse.group(0).rstrip('.')
        url = url if '://' in url else 'https://' + url
        return {'sorte': 'ajouter', 'service': (urlsplit(url).hostname or '')[:80], 'adresse': url, 'force': True}
    service = brut[m.start('x'):m.start('x') + len(_FIN.sub('', p[m.start('x'):m.end('x')]))].strip(' «»"“”:')
    if not 2 <= len(service) <= 80 or not re.search(r'\w{2}', service) or re.match(r"(?:dossier|note|document|la\s+note|mon\s+dossier)\b", P.plier(service)):
        return None
    if sorte == 'ajouter' and 'mcp' not in p and not re.search(r"\bconnecteur\s+(?:de|d'|du|des|pour)\b", p):
        return None
    return {'sorte': sorte, 'service': service, 'adresse': '', 'force': bool(re.search(r"quand\s+meme|dans\s+le\s+navigateur|avec\s+le\s+navigateur", p))}


_VIDES = frozenset(('pour', 'avec', 'dans', 'les', 'des', 'une', 'mes', 'sur', 'aux', 'par', 'droit', 'recherche', 'rechercher', 'gerer', 'acceder', 'donnees', 'base', 'service', 'outil', 'site'))


def au_catalogue(service):
    """Connecteurs du catalogue intégré qui répondent à la demande (nom ou couverture)."""
    from .registre5634 import catalog
    vu = P.plier(service)
    mots = {m for m in re.findall(r'\w{4,}', vu)} - _VIDES
    out = []
    for pid, c in catalog().items():
        nom = P.plier(c.get('name', ''))
        court = re.sub(r'\W', '', vu)
        if (len(court) >= 4 and (court in re.sub(r'\W', '', nom) or court == re.sub(r'\W', '', pid))) or (len(nom) >= 4 and re.search(r'\b%s\b' % re.escape(nom), vu)):
            out.insert(0, c['name'])
        elif mots and mots <= set(re.findall(r'\w{4,}', P.plier(c.get('coverage', '')) + ' ' + nom)):
            out.append(c['name'])
    return list(dict.fromkeys(out))[:4]


def depuis_l_agent(desk, auteur, texte, fil='', role=''):
    """Réponse immédiate de l'assistant, sans modèle, ou ``None``. Le travail se fait ensuite dans le navigateur du poste."""
    from .navigation133 import poste_present
    from .requete_pseudo56124 import pseudonymiser
    d = intention(texte)
    if not d:
        return None
    owner = str(auteur or 'cabinet')
    acteur = (owner, role or P._role(desk, owner))
    page = 'Ouvrez « Mes connecteurs » (%s).' % P.PAGE
    try:
        P._peut_ajouter(desk, acteur)
    except Stop as ex:
        return message(ex)
    deja = next((f for f in P.liste(desk, acteur) if P.plier(f['nom']) == P.plier(d['service'])), None)
    if deja and not d['force']:
        return 'Le connecteur « %s » est déjà dans vos connecteurs. %s' % (deja['nom'], page)
    catalogue = [] if d['force'] else au_catalogue(d['service'])
    if catalogue:
        return ('Le catalogue d’AxiorHub propose déjà : %s. Un administrateur le branche dans « Sources juridiques » (/sources). '
                'Si cela ne convient pas, écrivez : « trouve quand même un MCP pour %s ».') % (', '.join(catalogue), d['service'])
    if not d['adresse'] and pseudonymiser(desk.c, d['service'])['masques']:
        return 'Cette demande contient un nom ou un numéro protégé : rien n’est parti. Écrivez seulement le nom public du service.'
    if not poste_present(desk):
        return ('La recherche dans le navigateur fonctionne seulement dans l’application installée sur votre poste. Vous pouvez ajouter ce connecteur vous-même : '
                'demandez au fournisseur l’adresse de son serveur MCP. %s') % page
    ensure_schema(desk)
    if desk.db.execute("SELECT 1 FROM demandes134_mcp WHERE owner=? AND etat IN ('a_lancer','en_cours')", (owner,)).fetchone():
        return 'Une recherche de connecteur est déjà en cours. Terminez-la d’abord dans le cadre « Connecteurs » de cette discussion.'
    ici = _now()
    cur = desk.db.execute("INSERT INTO demandes134_mcp(owner,role,fil,service,sorte,adresse,etat,cree,modifie) VALUES(?,?,?,?,?,?,'a_lancer',?,?)",
                          (owner, acteur[1], str(fil or ''), d['service'], d['sorte'], d['adresse'], ici, ici))
    desk.db.commit()
    desk.audit('connecteur134_recherche', {'demande': cur.lastrowid, 'par': owner})
    return ('Je cherche le connecteur de « %s » dans le navigateur de votre poste. Je vous montrerai le site exact avant tout ajout. '
            'Compte, mot de passe et conditions : c’est toujours vous. Suivez les étapes dans le cadre « Connecteurs » de cette discussion.') % d['service']


# ------------------------------------------------------------------------------------------------ lecture des pages : adresses par motifs, rien d'autre
RELEVE_JS = r'''(() => { const l = []; for (const a of document.querySelectorAll('a[href]')) { l.push([(a.innerText || a.getAttribute('aria-label') || '').trim().slice(0, 120), a.href]);
  if (l.length >= 400) break; } return {url: location.href, titre: document.title, texte: (document.body && document.body.innerText || '').slice(0, 60000), liens: l}; })()'''
CLE_JS = r'''(() => { const s = String(window.getSelection ? window.getSelection() : '').trim(); if (s && !/^[•●*]+$/.test(s)) return {url: location.href, v: s.slice(0, 5000)};
  const a = document.activeElement; if (!a) return {url: location.href, v: ''};
  if ((a.type || '').toLowerCase() === 'password' || /password|one-time-code|cc-/.test((a.autocomplete || '').toLowerCase())) return {url: location.href, v: '', secret: true};
  return {url: location.href, v: /^(INPUT|TEXTAREA)$/.test(a.tagName) ? String(a.value || '').trim().slice(0, 5000) : (/^(CODE|PRE)$/.test(a.tagName) ? a.innerText.trim().slice(0, 5000) : '')}; })()'''
EFFACER_JS = "(() => { try { window.getSelection().removeAllRanges(); } catch (e) {} location.replace('about:blank'); return true; })()"
_ECARTES = ('github.com', 'gitlab.com', 'npmjs.com', 'pypi.org', 'smithery.ai', 'glama.ai', 'mcp.so', 'pulsemcp.com', 'mcpservers.org', 'reddit.com', 'youtube.com', 'medium.com',
            'wikipedia.org', 'linkedin.com', 'x.com', 'twitter.com', 'facebook.com', 'duckduckgo.com', 'bing.com', 'google.com', 'modelcontextprotocol.io', 'stackoverflow.com', 'dev.to', 'docker.com')
_DOUBLES = frozenset(('co', 'com', 'org', 'net', 'gouv', 'gov', 'ac', 'asso', 'avocat', 'or', 'ne'))
# hébergements partagés : chaque sous-domaine y a son propre titulaire, il fait partie du nom du site
_PARTAGES = ('github.io', 'gitlab.io', 'vercel.app', 'netlify.app', 'pages.dev', 'workers.dev', 'herokuapp.com', 'onrender.com', 'fly.dev', 'railway.app', 'web.app', 'firebaseapp.com',
             'azurewebsites.net', 'cloudfront.net', 'amazonaws.com', 'run.app', 'ngrok.app', 'ngrok-free.app', 'replit.app', 'hf.space', 'notion.site', 'readthedocs.io', 'gitbook.io', 'wordpress.com',
             'blogspot.com', 'wixsite.com', 'webflow.io', 'lovable.app', 'surge.sh', 'deno.dev', 'streamlit.app')
_URL = re.compile(r"https://[a-z0-9.-]+(?::443)?(?:/[A-Za-z0-9._~%/-]*)?", re.I)


def domaine(url):
    """Site du fournisseur : ``exemple.fr`` pour ``https://docs.exemple.fr/…``, ``exemple.co.uk`` conservé."""
    hote = (urlsplit(str(url or '')).hostname or '').lower().rstrip('.')
    bouts = hote.split('.')
    if len(bouts) < 2 or not re.fullmatch(r'[a-z0-9.-]{4,253}', hote) or re.fullmatch(r'[\d.]+', hote):
        return ''
    partage = next((x for x in _PARTAGES if hote == x or hote.endswith('.' + x)), '')
    if partage:
        return hote if hote != partage else ''
    return '.'.join(bouts[-3:] if len(bouts) > 2 and len(bouts[-1]) == 2 and bouts[-2] in _DOUBLES else bouts[-2:])


def du_site(url, site):
    hote = (urlsplit(str(url or '')).hostname or '').lower()
    return bool(site) and urlsplit(str(url or '')).scheme == 'https' and (hote == site or hote.endswith('.' + site))


def classer(resultats, service):
    """Sites candidats, du plus probable au moins probable : le nom du service dans le domaine d'abord ; annuaires et réseaux écartés."""
    noyau, notes = re.sub(r'\W', '', P.plier(service)), {}
    for rang, r in enumerate(resultats):
        url, site = str(r.get('url') or ''), domaine(r.get('url'))
        if urlsplit(url).scheme != 'https' or not site or any(site == x or site.endswith('.' + x) for x in _ECARTES):
            continue
        marque, t = re.sub(r'\W', '', site.split('.')[0]), P.plier(url + ' ' + str(r.get('titre') or r.get('title') or ''))
        note = (6 if len(marque) >= 3 and (marque in noyau or noyau in marque) else 0) + (3 if re.search(r'\bmcp\b', t) else 0) + (1 if re.search(r'\bdocs?\b|developer', t) else 0) - rang / 100
        if site not in notes or note > notes[site][0]:
            notes[site] = (note, url)
    return [(site, url) for site, (note, url) in sorted(notes.items(), key=lambda x: -x[1][0]) if note > 0][:MAX_SITES]


def _candidate(url):
    p = urlsplit(url)
    return bool(re.search(r'(?:^|[.-])mcp(?:[.-]|$)', p.hostname or '') and p.path in ('', '/') or re.search(r'/(?:mcp|sse)/?$', p.path, re.I))


def relever(page, site):
    """Ce que le programme retient d'une page du site : adresses de serveur, mode de connexion, page des clés, pages à lire ensuite."""
    texte, liens = str(page.get('texte') or ''), [x for x in page.get('liens') or [] if isinstance(x, (list, tuple)) and len(x) == 2]
    ecrites = [u.rstrip('.,;:)') for u in _URL.findall(texte)]
    ici = str(page.get('url') or '').split('#')[0].rstrip('/')
    lu = [u for u in dict.fromkeys(ecrites + [str(h).split('#')[0] for _t, h in liens]) if _candidate(u) and u.rstrip('/') != ici]
    pages = [u for u in lu if re.search(r'^(?:docs?|developers?|help|support|blog|learn)\.|/(?:docs?|blog|learn|help|guides?|integrations?|developers?)/', (urlsplit(u).hostname or '') + urlsplit(u).path + '/', re.I)
             or (u not in ecrites and not re.match(r'(?:mcp|api)[.-]', urlsplit(u).hostname or ''))]      # page qui PARLE du serveur : à lire, pas à brancher
    serveurs = [u for u in lu if u not in pages]
    cles, suite = [], []
    for t, h in liens:
        h, vu = str(h).split('#')[0], P.plier('%s %s' % (t, urlsplit(str(h)).path))
        if not du_site(h, site):
            continue
        if re.search(r"api[\s_-]*(?:key|token)s?|cles?[\s_-]*(?:d'|d[\s-])?api|access[\s_-]*tokens?|jetons?[\s_-]*d'acces", vu):
            cles.append(h)
        if re.search(r'\bmcp\b', vu):
            suite.insert(0, h)
        elif re.search(r'\b(?:docs?|documentation|developers?|developpeurs?|integrations?|api)\b', vu):
            suite.append(h)
    plie = P.plier(texte)
    mode = ('compte' if re.search(r'\boauth\b', plie) else '') or ('cle' if re.search(r"api[\s_-]?key|cle d'api|bearer|x-api-key|access token|jeton d'acces", plie) else '')
    entete = re.search(r"\b(X-[A-Za-z-]{0,20}(?:Key|Token))\b\s*[:\"']", texte)
    return {'serveurs': [u for u in serveurs if du_site(u, site)], 'ailleurs': [u for u in serveurs if not du_site(u, site) and urlsplit(u).scheme == 'https'],
            'cles': cles, 'suite': list(dict.fromkeys(pages + suite)), 'mode': mode, 'entete': entete.group(1) if entete else ''}


# ------------------------------------------------------------------------------------------------ séance
class Pilote(PiloteNavigateur):
    def relever(self):
        v = self.tab.evaluate(RELEVE_JS, timeout=30)
        return v if isinstance(v, dict) else {}

    def cle(self):
        v = self.tab.evaluate(CLE_JS, timeout=10)
        return v if isinstance(v, dict) else {}

    def quitter(self):
        self.derniere = ''
        self.tab.evaluate(EFFACER_JS, timeout=10)


class Mission:
    def __init__(self, cfg, ident, seance, pilote=None):
        self.cfg, self.ident, self.s, self.pilote = cfg, int(ident), seance, pilote

    def _desk(self):
        from .desk import Desk
        return Desk(self.cfg)

    def avec(self, f, *a, **k):
        d = self._desk()
        try:
            return f(d, *a, **k)
        finally:
            d.db.close()

    def garde(self):
        """Avant chaque geste : arrêt, main à l'avocat, puis droits, pause et arrêt d'urgence relus."""
        from .integrations56129 import arret_enclenche
        while self.s.hold and not self.s.stop_flag:
            threading.Event().wait(0.3)
        if self.s.stop_flag:
            raise Stop('arrete_par_l_avocat')

        def lire(d):
            P._peut_ajouter(d, (self.row['owner'], P._role(d, self.row['owner'])))
            if d.settings('missions567:pause', False):
                raise Stop('ia_en_pause')
            if arret_enclenche(d):
                raise Stop('arret_urgence')
        self.avec(lire)

    def noter(self, **champs):
        def ecrire(d):
            d.db.execute('UPDATE demandes134_mcp SET %s,modifie=? WHERE id=?' % ','.join(k + '=?' for k in champs), (*champs.values(), _now(), self.ident))
            d.db.commit()
        self.avec(ecrire)
        self.row.update(champs)

    def demander(self, kind, question, detail, **plus):
        self.s.note('Main à l’avocat', question)
        r = self.s.wait({'kind': kind, 'question': question, 'description': detail, 'demande134': self.ident, **plus}, delai=ATTENTE)
        self.s.state = 'en_cours'
        self.garde()
        choix = str((r or {}).get('choix') or '') if isinstance(r, dict) else str(r or '')
        if choix == 'refuser' and kind in ('connexion', 'cle134'):
            raise Stop('refus')
        return choix

    # ---- pages
    def permis(self, site):
        """Site ouvert seulement s'il est dans la liste du cabinet ou accepté maintenant par l'avocat."""
        from . import navigateur5673 as nv
        from .nav5673 import site_allowed
        if site in self.s.sites_seance or self.avec(lambda d: site_allowed('https://%s/' % site, nv.sites(d))):
            return True
        choix = self.demander('site', 'Ouvrir le site %s pour y chercher le connecteur ?' % site, 'Le programme y lit seulement les adresses utiles. Rien n’est ajouté.', site=site)
        if choix == 'toujours':
            self.avec(lambda d: nv.save_sites(d, self.row['owner'], ' '.join(nv.sites(d) + [site])))
        elif choix not in ('autoriser', 'reprendre'):
            return False
        self.s.sites_seance.add(site)
        return True

    def ouvrir(self, url, site):
        """Page du site, lue ; une redirection hors du site n'est pas lue. Une vérification du site revient à l'avocat."""
        self.garde()
        self.p.ouvrir(url)
        self.s.url = url
        if self.p.verification():
            self.demander('connexion', 'Vérification demandée par le site', 'Répondez-y vous-même dans la fenêtre du navigateur, puis « Reprendre ».')
        self.s.url = self.p.adresse()
        if not du_site(self.s.url, site):
            self.s.note('Écarté', 'Page hors du site')
            return None
        self.s.note('Lecture', site)
        return self.p.relever()

    def chercher(self):
        service = self.row['service']
        if self.row['adresse']:
            url = self.row['adresse']
            return [(domaine(url), url)] if domaine(url) else []
        requete = '%s MCP server documentation' % service

        def meta(d):
            from .metarecherche56121 import rechercher
            r = rechercher(d, requete, max_results=10, acteur=self.row['owner'])
            return r.get('resultats') or [] if r.get('ok') else []
        try:
            trouves = classer(self.avec(meta), service)
        except Exception:   # noqa: BLE001 — recherche du cabinet absente ou en panne : le navigateur cherche
            trouves = []
        if trouves or not self.permis('duckduckgo.com'):
            return trouves
        page = self.ouvrir(MOTEUR + quote(requete), 'duckduckgo.com') or {}
        liens = []
        for t, h in [x for x in page.get('liens') or [] if isinstance(x, (list, tuple)) and len(x) == 2]:
            cible = parse_qs(urlsplit(str(h)).query).get('uddg', [''])[0] or str(h)
            liens.append({'url': cible, 'titre': str(t)})
        return classer(liens, service)

    def explorer(self, site, url):
        """Quelques pages du site, jusqu'à une adresse de serveur."""
        bilan = {'serveurs': [], 'ailleurs': [], 'cles': [], 'mode': '', 'entete': '', 'page': ''}
        if self.row['adresse'] and _candidate(url):         # adresse écrite par l'avocat : reprise telle quelle, sans la visiter
            bilan.update(serveurs=[url], page='votre message')
            return bilan
        file, lues = [url, 'https://%s/' % site], set()
        while file and len(lues) < MAX_PAGES:
            u = file.pop(0)
            if u.rstrip('/') in lues or not du_site(u, site):
                continue
            lues.add(u.rstrip('/'))
            page = self.ouvrir(u, site)
            if not page:
                continue
            r = relever({**page, 'url': self.s.url}, site)
            for k in ('serveurs', 'ailleurs', 'cles'):
                bilan[k] += [x for x in r[k] if x not in bilan[k]]
            for k in ('mode', 'entete'):
                bilan[k] = bilan[k] or r[k]
            if r['serveurs'] and not bilan['page']:
                bilan['page'] = self.s.url.split('?')[0]
            if bilan['serveurs'] and (bilan['mode'] or len(lues) >= 3):
                break
            file = r['suite'][:MAX_PAGES] + file
        return bilan

    def trouver(self):
        motif = 'recherche134_vide'
        for site, url in self.chercher():
            if not self.permis(site):
                motif = 'refus'
                continue
            b = self.explorer(site, url)
            adresse = ''
            for u in b['serveurs'][:5]:
                try:
                    self.avec(lambda d, u=u: P.adresses(d.c, u))
                    adresse = u
                    break
                except Stop as ex:
                    motif = str(ex)
            if not adresse:
                motif = motif if b['serveurs'] else 'recherche134_autre_site' if b['ailleurs'] else 'recherche134_sans_adresse'
                continue
            acces = b['mode'] or 'aucune'
            detail = ('Adresse du serveur : %s. Trouvée ici : %s. Façon de se connecter annoncée : %s. Vérifiez que « %s » est bien le site officiel du service.'
                      % (adresse, b['page'], P.ACCES[acces].lower(), site))
            if self.demander('consequence', 'Est-ce bien ce service ? %s' % site, detail, site=site, oui='Oui, c’est ce service', non='Non') == 'autoriser':
                return {'site': site, 'url': adresse, 'page': b['page'], 'acces': acces, 'entete': b['entete'] if acces == 'cle' else '', 'cles': (b['cles'] or [''])[0]}
            motif = 'refus'
        raise Stop(motif)

    # ---- ajout, clé, essai
    def installer(self, t):
        acteur = (self.row['owner'], self.avec(lambda d: P._role(d, self.row['owner'])))
        nom = self.row['service'] if not self.row['adresse'] else t['site'].split('.')[0].capitalize()

        def ajouter(d):
            pris = {P.plier(f['nom']) for f in P.liste(d, acteur)}
            libre = next(n for n in [nom] + ['%s %d' % (nom, i) for i in range(2, 60)] if P.plier(n) not in pris)
            return P.ajouter(d, acteur, {'nom': libre, 'url': t['url'], 'acces': t['acces'], 'entete': t['entete']}, 'discussion')
        ident = self.avec(ajouter)
        self.noter(connecteur=ident)
        acces = t['acces']
        if acces == 'aucune':                       # rien d'annoncé : l'essai dit si une clé ou un compte est demandé
            try:
                self.avec(P.essayer, acteur, ident, True)
                return 'ajoute'
            except Stop as ex:
                if str(ex).split(':')[0] not in ('http_401', 'http_403'):
                    raise
            acces = 'compte'
        if acces == 'compte':
            from . import mcp_compte134
            try:
                self.avec(lambda d: mcp_compte134.decouvrir(d.c, t['url']))
            except Stop:
                acces = 'cle'
        self.avec(P.modifier, acteur, ident, {'acces': acces, 'entete': t['entete']})
        if acces == 'compte':
            return 'compte_attendu'                 # la connexion se fait dans le navigateur habituel, depuis la carte
        self.cle(t, ident, acteur)
        self.avec(P.essayer, acteur, ident, True)
        return 'ajoute'

    def cle(self, t, ident, acteur):
        from .vue_directe56124 import ecran_de
        page = t['cles'] or 'https://%s/' % t['site']
        self.garde()
        self.p.ouvrir(page)
        self.s.url = page
        self.demander('connexion', 'Connectez-vous à %s' % t['site'], 'Ouvrez votre compte ou créez-le vous-même, puis allez à la page des clés (« API keys »). N’affichez pas encore la clé. '
                      'Cliquez ensuite « Reprendre ».')
        ecran = ecran_de(self.s.manager)
        ecran.couper(True)                          # plus aucune image de la page jusqu'à la fin de l'étape
        detail = 'La vue en direct est coupée. Dans la fenêtre du navigateur, affichez la clé, sélectionnez-la en entier, puis cliquez « Enregistrer cette clé ».'
        try:
            while not self.avec(P.a_une_cle, ident):
                self.demander('cle134', 'Enregistrez la clé de %s' % t['site'], detail, libelle='Enregistrer cette clé')
                if self.avec(P.a_une_cle, ident):    # collée entre-temps dans le champ masqué
                    break
                try:
                    lu = self.p.cle()
                    if not du_site(lu.get('url'), t['site']):
                        raise Stop('cle134_autre_site')
                    if lu.get('secret'):
                        raise Stop('cle134_mot_de_passe')
                    if not lu.get('v') or re.search(r'\s', str(lu['v'])):
                        raise Stop('cle134_non_lue')
                    self.avec(P.ranger_cle, ident, lu['v'])
                except Stop as ex:
                    detail = message(ex) if str(ex).split(':')[0] in MESSAGES or str(ex).startswith('cle134') else MESSAGES['cle134_non_lue']
                finally:
                    lu = None
            self.avec(lambda d: P._ecrire(d, ident, etat='a_essayer', motif=''))
            self.avec(lambda d: d.audit('connecteur134_cle_enregistree', {'connecteur': ident, 'site': t['site'], 'par': acteur[0]}))
        finally:
            try:
                self.p.quitter()                    # la page de la clé est quittée avant que la vue en direct ne reprenne
                ecran.couper(False)
            except Exception:   # noqa: BLE001 — page peut-être encore affichée : la vue reste coupée jusqu'à la fin de la séance
                pass

    def executer(self):
        etat, motif = 'echec', ''
        self.row = self.avec(lambda d: dict(d.db.execute('SELECT * FROM demandes134_mcp WHERE id=?', (self.ident,)).fetchone()))
        try:
            self.p = self.pilote or self._pilote_reel()
            self.s.state = 'en_cours'
            self.s.note('Démarrage', 'Recherche d’un connecteur')
            trouve = self.trouver()
            self.noter(trouve=json.dumps(trouve, ensure_ascii=False))
            etat = self.installer(trouve)
        except Stop as ex:
            motif = str(ex).split(':')[0]
            etat = {'arrete_par_l_avocat': 'arretee', 'refus': 'refusee'}.get(motif, 'echec')
        except Exception as ex:   # noqa: BLE001 — la séance s'arrête proprement ; le motif ne porte que le type de l'erreur
            motif = type(ex).__name__
        if self.row.get('connecteur') and etat in ('echec', 'arretee', 'refusee') and self.avec(self._sans_cle):
            etat = 'cle_attendue'                   # le connecteur reste, sa clé se colle dans la carte
        try:
            self.avec(conclure, self.ident, etat, motif)
        finally:
            self.s.pending, self.s.hold = None, False
            self.s.summary = ETATS[etat] + '.'
            self.s.error = motif if etat == 'echec' else ''
            self.s.state = {'echec': 'erreur', 'arretee': 'arrete'}.get(etat, 'termine')
            self.s.manager.persist(self.s)
            if getattr(self.s.manager, 'ecran124', None) is not None:
                self.s.manager.ecran124.lacher()
                self.s.manager.ecran124.couper(False)

    def _sans_cle(self, d):
        r = d.db.execute('SELECT acces FROM connecteurs134 WHERE id=?', (self.row['connecteur'],)).fetchone()
        return bool(r) and r['acces'] == 'cle' and not P.a_une_cle(d, self.row['connecteur'])

    def _pilote_reel(self):
        from . import navigateur5673 as nv
        from .vue_directe56124 import ecran_de
        browser = self.s.manager._browser()
        tab = nv.Tab(browser.cdp)
        tab.ecran124 = ecran_de(self.s.manager)
        tab.ecran124.suivre(tab)
        return Pilote(tab, browser, self.s.manager)


def bilan(desk, row, etat, motif=''):
    """Message laissé dans la discussion : ce qui est fait, ou quoi faire à la main."""
    page = '« Mes connecteurs » (%s)' % P.PAGE
    if etat == 'ajoute':
        f = P._fiche(desk.db.execute('SELECT * FROM connecteurs134 WHERE id=?', (row['connecteur'],)).fetchone())
        permis = [o['titre'] for o in f['outils'] if o['permis']]
        if not permis:
            return 'Connecteur « %s » ajouté. Aucun de ses outils n’est une simple lecture : choisissez ceux que vous permettez dans %s.' % (f['nom'], page)
        return 'Connecteur « %s » ajouté (%s). Outils permis, en lecture seulement : %s. Pour l’utiliser, écrivez : « avec le connecteur %s, … ». Les autres outils se choisissent dans %s.' % (
            f['nom'], f['hote'], ', '.join(permis[:8]) + ('…' if len(permis) > 8 else ''), f['nom'], page)
    if etat == 'cle_attendue':
        return 'Le connecteur est préparé, mais sa clé n’est pas enregistrée. Créez une clé sur le site du service, puis collez-la dans le cadre « Connecteurs » ou dans %s.' % page
    if etat == 'compte_attendu':
        return 'Le connecteur est préparé. Il reste à connecter votre compte : ouvrez %s, puis « Connecter mon compte ».' % page
    if etat == 'refusee':
        return 'Rien n’est ajouté. Si vous connaissez l’adresse du serveur MCP, ajoutez-la vous-même dans %s.' % page
    return 'Le connecteur n’est pas prêt. %s Vous pouvez aussi l’ajouter ou le corriger dans %s.' % (message(motif), page)


def conclure(desk, ident, etat, motif=''):
    desk.db.execute('UPDATE demandes134_mcp SET etat=?,motif=?,modifie=? WHERE id=?', (etat, motif[:120], _now(), ident))
    desk.db.commit()
    row = desk.db.execute('SELECT * FROM demandes134_mcp WHERE id=?', (ident,)).fetchone()
    if row['fil']:
        from .fils134 import dire, fils
        if fils(desk).execute('SELECT 1 FROM assistant_threads WHERE id=?', (row['fil'],)).fetchone():
            dire(desk, row['fil'], bilan(desk, row, etat, motif))
    desk.audit('connecteur134_recherche_fin', {'demande': ident, 'etat': etat, 'motif': motif[:60], 'connecteur': row['connecteur'], 'par': row['owner']})


def lancer_en_attente(cfg, pilote=None):
    """Fil du service du poste (``ordalie56113.demarrer_lanceur``) : une demande part dès que le navigateur est libre."""
    from . import navigateur5673 as nv
    from .desk import Desk
    mgr = nv.manager(cfg)
    d = Desk(cfg)
    try:
        if not d.db.execute("SELECT 1 FROM sqlite_master WHERE name='demandes134_mcp'").fetchone():
            return None
        vive = mgr.session.id if mgr.session is not None and mgr.session.state not in nv.FINALS else ''
        for r in d.db.execute("SELECT id FROM demandes134_mcp WHERE etat='en_cours' AND seance<>?", (vive,)).fetchall():
            conclure(d, r['id'], 'echec', 'service_redemarre')
        row = d.db.execute("SELECT * FROM demandes134_mcp WHERE etat='a_lancer' ORDER BY id LIMIT 1").fetchone()
        if row is None or d.settings('missions567:pause', False):
            return None
        with mgr.lock:
            if vive or mgr.normale_ouverte() or (mgr.session is not None and mgr.session.state not in nv.FINALS):
                return None
            s = nv.Session(mgr, row['owner'], 'Recherche du connecteur « %s »' % row['service'], '', row['role'])
            n = d.db.execute("UPDATE demandes134_mcp SET etat='en_cours',seance=?,modifie=? WHERE id=? AND etat='a_lancer'", (s.id, _now(), row['id'])).rowcount
            d.db.commit()
            if n != 1:
                return None
            mgr.session = s
            mission = Mission(cfg, row['id'], s, pilote)
            mgr.thread = threading.Thread(target=mission.executer, name='mcp134', daemon=True)
            mgr.thread.start()
        return s.id
    finally:
        d.db.close()


# ------------------------------------------------------------------------------------------------ carte de la discussion
def _sienne(desk, acteur, ident):
    ensure_schema(desk)
    r = desk.db.execute('SELECT * FROM demandes134_mcp WHERE id=? AND owner=?', (int(ident) if str(ident or '').isdigit() else 0, acteur[0])).fetchone()
    if not r:
        raise Stop('demande134_absente')
    return r


def _vivante(desk, row):
    from . import navigateur5673 as nv
    s = nv.manager(desk.c).session
    return s if s is not None and row['seance'] and s.id == row['seance'] and s.state not in nv.FINALS else None


def etat(desk, acteur, fil=''):
    """Demandes en cours ou récentes de cette personne ; ``attente`` : la question posée maintenant par la séance."""
    ensure_schema(desk)
    out = []
    for r in desk.db.execute("SELECT * FROM demandes134_mcp WHERE owner=? AND (?='' OR fil=?) ORDER BY id DESC LIMIT 3", (acteur[0], fil, fil)):
        s = _vivante(desk, r) if r['etat'] == 'en_cours' else None
        x = {'id': r['id'], 'fil': r['fil'], 'service': r['service'], 'etat': r['etat'], 'etat_libelle': ETATS[r['etat']], 'modifie': r['modifie'],
             'message': message(r['motif']) if r['etat'] == 'echec' else '', 'connecteur': None, 'attente': None}
        if s is not None and s.pending and s.pending.get('demande134') == r['id']:
            x['attente'] = {k: s.pending.get(k) for k in ('kind', 'question', 'description', 'libelle', 'oui', 'non')}
        if r['connecteur'] and r['etat'] in ('ajoute', 'compte_attendu', 'cle_attendue'):
            try:
                f = P.lire(desk, acteur, r['connecteur'], True)
            except Stop:
                continue                            # connecteur retiré depuis : la carte disparaît
            x['connecteur'] = {'id': f['id'], 'nom': f['nom'], 'hote': f['hote'], 'outils': [o['titre'] for o in f['outils'] if o['permis']]}
            if r['etat'] != 'ajoute' and f['etat'] == 'pret':
                x.update(etat='ajoute', etat_libelle=ETATS['ajoute'])
        out.append(x)
    return out


def repondre(desk, acteur, ident, choix):
    from . import navigateur5673 as nv
    r = _sienne(desk, acteur, ident)
    mgr, s = nv.manager(desk.c), _vivante(desk, r)
    if choix == 'arreter':
        if s is not None:
            mgr.stop(s.id)
        elif r['etat'] == 'a_lancer':
            conclure(desk, r['id'], 'arretee', 'arrete_par_l_avocat')
        else:
            raise Stop('demande134_finie')
        return {'message': 'Recherche arrêtée.'}
    if s is None or not s.pending or s.pending.get('demande134') != r['id']:
        raise Stop('demande134_finie')
    if choix not in ('autoriser', 'toujours', 'refuser', 'reprendre'):
        raise Stop('demande134_finie')
    mgr.decide(s.id, choix)
    return {'message': 'C’est noté.'}


def coller_cle(desk, acteur, ident, valeur):
    """Repli : clé collée dans le champ masqué de la carte. Rangée au coffre ; la séance encore ouverte continue seule."""
    r = _sienne(desk, acteur, ident)
    P._peut_ajouter(desk, acteur)
    if not r['connecteur'] or r['etat'] not in ('en_cours', 'cle_attendue'):
        raise Stop('demande134_finie')
    f = P.lire(desk, acteur, r['connecteur'], True)
    if f['acces'] != 'cle':
        raise Stop('demande134_finie')
    P.ranger_cle(desk, f['id'], valeur)
    P._ecrire(desk, f['id'], etat='a_essayer', motif='')
    desk.audit('connecteur134_cle_enregistree', {'connecteur': f['id'], 'par': acteur[0]})
    s = _vivante(desk, r)
    if s is not None:
        from . import navigateur5673 as nv
        if s.pending:
            nv.manager(desk.c).decide(s.id, 'reprendre')
        return {'message': 'Clé enregistrée. L’essai commence.'}
    P.essayer(desk, acteur, f['id'], True)
    conclure(desk, r['id'], 'ajoute')
    return {'message': 'Clé enregistrée. Connecteur ajouté.'}
