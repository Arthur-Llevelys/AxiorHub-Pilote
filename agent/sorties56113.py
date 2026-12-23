"""5.6.113 (RGPD) : sous-traitants et transferts hors UE ; journal des envois vers l'extérieur.

- ``SERVICES`` : chaque service externe que le logiciel peut contacter (liste dressée à partir des connecteurs et des adresses présentes dans le
  code, sortie par ``passerelle5689``) : pays ou lieu connu (fait public stable, sinon « à vérifier » — jamais inventé), nature des données
  envoyées, garanties (pseudonymisation d'AxiorHub, accord du cabinet), lien vers la politique du fournisseur quand il est connu ;
  activé ou non dans ce cabinet (configuration lue sans appel réseau, puis dernier envoi relevé au journal).
- Journal ``sorties56113`` : date, service, hôte, fonction, dossier(s) (référence), volume en octets, pseudonymisé ou non, décision.
  JAMAIS le contenu, ni chemin, ni paramètre d'adresse. Alimenté au point unique de la passerelle des sorties (``passerelle5689.garde_http``,
  par où passent ``common.HTTP`` et les transports qui s'y présentent : Open WebUI, abonnement ChatGPT, lecture de pages, mise à jour…).
  Une panne du journal ne bloque ni n'ouvre aucun envoi.
- Fonction et dossiers : posés par le contrôle de la politique des données juste avant l'envoi (``data_policy5689.exiger`` →
  ``memoriser``), pour le fil d'exécution courant et deux minutes au plus ; « pseudonymisé » : posé par le modèle au moment de l'envoi
  externe (``contexte``), toujours pseudonymisé (5.4.0).
- Conservation : AUCUNE purge automatique. ``a_purger`` dit combien de lignes dépassent la durée indicative réglée dans « Données et
  conservation » (catégorie ``traces_envois_externes``) ; ``purger`` ne s'exécute qu'à la demande expresse de l'administrateur.
"""
from contextlib import contextmanager
import csv
from datetime import datetime, timedelta, timezone
from html import escape as e
import io
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from urllib.parse import urlencode, urlsplit

from .common import Stop

TABLE = 'sorties56113'
SCHEMA = ('CREATE TABLE IF NOT EXISTS sorties56113(id INTEGER PRIMARY KEY, at TEXT NOT NULL, service TEXT NOT NULL, hote TEXT NOT NULL, '
          "fonction TEXT NOT NULL DEFAULT '', dossiers TEXT NOT NULL DEFAULT '', volume INTEGER, pseudonymise INTEGER, decision TEXT NOT NULL);\n"
          'CREATE INDEX IF NOT EXISTS sorties56113_at ON sorties56113(at);\n'
          'CREATE INDEX IF NOT EXISTS sorties56113_service ON sorties56113(service, at);\n')
CATEGORIE = 'traces_envois_externes'   # catégorie de durée de « Données et conservation » (réglage de l'agent Interface, informatif)
REGLAGE_CONSERVATION = 'conservation56113'   # {catégorie: {'jours': N, ...}} ; lu seulement pour avertir, jamais pour purger seul
EXPIRE = 120
PAGE = 50
CSV_MAX = 50_000
AVERIFIER = 'À vérifier'
CABINET = 'Serveur du cabinet (auto-hébergé)'
DECISIONS = {'admis': 'Envoi admis', 'refus': 'Refusé (rien n’est parti)'}

# (id, nom, motifs d'hôte, pays ou lieu connu, données envoyées, garanties, politique)
SERVICES = (
    ('openai', 'OpenAI (API)', ('api.openai.com',), 'États-Unis (société américaine) ; lieu de traitement : à vérifier selon l’offre',
     'Texte des demandes à l’IA (pièces et courriels cités)', 'Pseudonymisé par AxiorHub avant l’envoi ; seulement si le cabinet a activé ce fournisseur',
     'https://openai.com/policies/privacy-policy/'),
    ('chatgpt', 'ChatGPT (abonnement)', ('chatgpt.com', 'auth.openai.com'), 'États-Unis (société américaine) ; lieu de traitement : à vérifier selon l’offre',
     'Texte des demandes à l’IA ; connexion du compte', 'Pseudonymisé par AxiorHub avant l’envoi ; seulement après connexion du compte par le cabinet',
     'https://openai.com/policies/privacy-policy/'),
    ('anthropic', 'Anthropic (Claude, API)', ('api.anthropic.com',), 'États-Unis (société américaine) ; lieu de traitement : à vérifier selon l’offre',
     'Texte des demandes à l’IA', 'Pseudonymisé par AxiorHub avant l’envoi ; seulement si le cabinet a activé ce fournisseur', 'https://www.anthropic.com/legal/privacy'),
    ('mistral', 'Mistral AI (API)', ('api.mistral.ai',), 'France (société française) ; lieu d’hébergement : à vérifier selon l’offre',
     'Texte des demandes à l’IA', 'Pseudonymisé par AxiorHub avant l’envoi ; seulement si le cabinet a activé ce fournisseur', 'https://mistral.ai/terms'),
    ('openrouter', 'OpenRouter', ('openrouter.ai',), 'États-Unis (société américaine) ; le modèle choisi peut être servi ailleurs : à vérifier',
     'Texte des demandes à l’IA', 'Pseudonymisé par AxiorHub avant l’envoi ; fournisseurs sans conservation exigés si le cabinet l’a réglé',
     'https://openrouter.ai/privacy'),
    ('google', 'Google (Gmail, Agenda, Drive, Gemini)', ('googleapis.com', 'accounts.google.com', 'google.com'),
     'États-Unis (société mère) ; centres de données : à vérifier selon le compte', 'Courriels, événements, fichiers du compte relié ; demandes à l’IA (Gemini)',
     'Accès donné par le cabinet (connexion du compte) ; demandes à l’IA pseudonymisées', 'https://policies.google.com/privacy'),
    ('microsoft', 'Microsoft 365 (Outlook, agenda, OneDrive)', ('graph.microsoft.com', 'login.microsoftonline.com', 'microsoft.com', 'office.com'),
     'États-Unis (société mère) ; centres de données : à vérifier selon le contrat', 'Courriels, événements, fichiers du compte relié',
     'Accès donné par le cabinet (connexion du compte)', 'https://privacy.microsoft.com/'),
    ('openweather', 'OpenWeather (météo)', ('openweathermap.org',), AVERIFIER, 'Position (ville) et unités ; aucune donnée de dossier',
     'Désactivé par défaut ; refusé en mode local strict', ''),
    ('ordalie', 'Ordalie', ('ordalie.com',), AVERIFIER, 'Question juridique et documents choisis par la personne',
     'Pseudonymisation proposée par AxiorHub ; envoi à la demande de la personne', ''),
    ('haiku', 'Haiku', ('haiku.fr',), AVERIFIER, 'Demande écrite par la personne',   # 5.6.130 (lot NS)
     'Pseudonymisation obligatoire ; texte exact montré, envoi autorisé un par un', 'https://www.haiku.fr/cgu'),
    ('hector', 'Hector AI', ('hector.legal',), 'France, modèles dans l’UE (selon l’éditeur)', 'Demande écrite par la personne',
     'Pseudonymisation obligatoire ; texte exact montré, envoi autorisé un par un', 'https://www.hector.legal/cgu.html'),
    ('nextcloud', 'Nextcloud du cabinet', (), CABINET, 'Documents et agendas du cabinet', 'Service du cabinet', ''),
    ('openwebui', 'Open WebUI du cabinet', (), CABINET, 'Comptes, réglages, copies des instructions données à l’agent', 'Service du cabinet', ''),
    ('legifrance', 'Légifrance, Judilibre (PISTE)', ('piste.gouv.fr', 'legifrance.gouv.fr', 'courdecassation.fr'), 'France (services de l’État)',
     'Termes de recherche juridique', 'Recherche générique : aucun nom de partie en mode local strict', ''),
    ('sources_juridiques', 'Sources juridiques connectées (JusticeLibre, OpenLegi, LibreJustice, GoodLegal…)',
     ('justicelibre.org', 'openlegi.fr', 'librejustice.fr', 'goodlegal.fr', 'legaldatahunter.com', 'eulex.ai', 'lawve.ai', 'canlii.org',
      'courtlistener.com'), AVERIFIER, 'Termes de recherche juridique', 'Recherche générique ; activées par le cabinet', ''),
    ('propriete_industrielle', 'Offices de propriété industrielle (INPI, EUIPO, OEB)', ('api-gateway.inpi.fr', 'euipo.europa.eu', 'epo.org'),
     'France (INPI) ; Espagne, Alicante (EUIPO) ; Allemagne et Pays-Bas (OEB, organisation européenne)',
     'Termes de recherche de marques, dessins et modèles ou brevets (signe, classes, titulaire, numéro, mots-clés)',
     'Désactivé tant que l’administrateur ne l’a pas réglé ; jamais en mode local strict ; ce qui part est montré avant l’envoi', ''),   # 5.6.121 (lot PI) : avant « registres » (motif inpi.fr)
    ('recherches_ouvertes', 'Recherches ouvertes (RDAP, Wayback Machine, crt.sh, site visé)', ('data.iana.org', 'archive.org', 'crt.sh', 'rdap.nic.fr'),
     'Selon la source : IANA et Internet Archive (États-Unis) ; crt.sh (Sectigo, Royaume-Uni) ; registre du domaine (selon l’extension)',
     'Nom de domaine, adresse d’une page ou terme de recherche choisi pour un dossier', 'Finalité obligatoire ; ce qui part est montré avant l’envoi ; jamais en mode local strict', ''),   # 5.6.121 (lot OS)
    ('registres', 'Registres d’entreprises (Pappers, Annuaire des entreprises, INPI, BODACC…)',
     ('pappers.fr', 'pappers.in', 'recherche-entreprises.api.gouv.fr', 'inpi.fr', 'bodacc.fr', 'data.gouv.fr', 'infogreffe.fr', 'opencorporates.com',
      'company-information.service.gov.uk', 'sec.gov'), 'Selon le registre : France pour Pappers, l’Annuaire des entreprises, l’INPI et le BODACC ; à vérifier pour les autres',
     'Nom ou numéro d’une société', 'Données publiques ; activés par le cabinet', ''),
    ('tavily', 'Tavily (recherche web)', ('tavily.com',), AVERIFIER, 'Termes de recherche', 'Recherche générique ; activé par le cabinet', ''),
    ('elevenlabs', 'ElevenLabs (voix)', ('elevenlabs.io',), AVERIFIER, 'Texte à lire à voix haute', 'Activé par le cabinet', ''),
    ('bland', 'Bland (téléphonie par IA)', ('bland.ai',), AVERIFIER, 'Consignes de l’agent vocal, numéros appelés', 'Activé par le cabinet', ''),
    ('twilio', 'Twilio (téléphonie, SMS)', ('twilio.com',), 'États-Unis (société américaine)', 'Numéros, messages', 'Activé par le cabinet', ''),
    ('recommande', 'Lettres recommandées électroniques (AR24, Maileva, La Poste)', ('ar24.fr', 'maileva.com', 'laposte.fr'), 'France',
     'Destinataire et document envoyé', 'Envoi décidé par une personne du cabinet', ''),
    ('facturation', 'Facturation (Pennylane, Axonaut, SuperPDP, B2BRouter…)', ('pennylane.com', 'axonaut.com', 'superpdp.tech', 'b2brouter.net'),
     'France pour Pennylane et Axonaut ; à vérifier pour les autres', 'Clients et factures', 'Activé par le cabinet', ''),
    ('github', 'GitHub (mises à jour d’AxiorHub)', ('github.com', 'githubusercontent.com'), 'États-Unis (société américaine)',
     'Aucune donnée du cabinet (téléchargement de la mise à jour)', 'Lecture seule', 'https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement'),
    ('pypi', 'PyPI et PyTorch (installation d’Open WebUI sur un poste)', ('pypi.org', 'pythonhosted.org', 'download.pytorch.org'), 'États-Unis (Python Software Foundation ; Linux Foundation pour PyTorch)',
     'Aucune donnée du cabinet (téléchargement de logiciels)', 'Lecture seule ; à la demande de l’administrateur du poste',
     'https://policies.python.org/pypi.org/Privacy-Notice/'),   # 5.6.114 (lot L4)
    ('modeles_locaux', 'Téléchargement de modèles (Hugging Face, Ollama)', ('huggingface.co', 'ollama.com'), AVERIFIER,
     'Aucune donnée du cabinet (téléchargement d’un modèle)', 'Lecture seule', ''),
)
SERVICES += (('mozilla_ispdb', 'Mozilla (base de configuration des messageries, ISPDB)', ('autoconfig.thunderbird.net',), AVERIFIER,
               'Nom de domaine de l’adresse de messagerie (jamais l’adresse ni le mot de passe)',
               'À la demande de l’administrateur (« Trouver et tester ») ; jamais en mode local strict', 'https://www.mozilla.org/privacy/'),
             ('dns_messagerie', 'DNS (recherche des serveurs de messagerie)', (), 'Serveurs DNS du système (fournisseur d’accès ou réseau du cabinet)',
              'Nom de domaine de l’adresse de messagerie, préfixé (SRV) ou non (MX) ; jamais l’adresse ni le mot de passe',
              'À la demande de l’administrateur (« Trouver et tester ») ; enregistrements SRV et MX seulement', ''),)   # 5.6.120 (lot M)
SERVICES += (('vie_privee_ca', 'movahedi.ca (vie privée au Canada, contenu éducatif)', ('movahedi.ca',), AVERIFIER,
              'Demandes générales (liste de contrôle de la Loi 25, glossaire, décisions, nom d’un témoin) ; jamais une donnée de dossier',
              'Désactivée par défaut ; jamais en mode local strict ; une demande contenant une donnée de dossier est refusée par le serveur',
              'https://movahedi.ca/api/v1/terms'),)   # 5.6.121 (lot QL)
SERVICES += (('linkedin', 'LinkedIn (API officielle)', ('api.linkedin.com',), AVERIFIER,
              'Texte des publications validées ; identifiant du compte ou de la page',
              'Seulement après validation une à une par l’avocat ; jeton saisi par l’avocat', ''),
             ('meta_pages', 'Facebook (API Graph, pages)', ('graph.facebook.com',), AVERIFIER,
              'Texte des publications validées ; identifiant de la page ; relevé des messages de la page à la demande',
              'Seulement après validation une à une par l’avocat ; jeton saisi par l’avocat', ''),)   # 5.6.129 (lot CS)
INDEX = {s[0]: s for s in SERVICES}
_local = threading.local()


# ------------------------------------------------------------------------------------------------ contexte de l'envoi (fil d'exécution)
def memoriser(outil, finalite='', dossiers=(), local=False):
    """Appelé par ``data_policy5689.exiger`` juste avant un transfert admis : fonction et dossiers de l'envoi qui suit (deux minutes)."""
    if local:
        return
    from .data_policy5689 import LIBELLES_OUTIL
    nom = LIBELLES_OUTIL.get(str(outil), str(outil or ''))
    fonction = (nom + (' — ' + str(finalite)[:60] if finalite else ''))[:120]
    refs = sorted({str(x)[:80] for x in ([dossiers] if isinstance(dossiers, str) else (dossiers or ())) if str(x)})[:20]
    _local.decision = {'fonction': fonction, 'dossiers': refs, 't': time.monotonic()}


@contextmanager
def contexte(fonction='', dossiers=(), pseudonymise=None):
    """Envoi en cours (posé par celui qui envoie) : fonction, dossiers, pseudonymisé ; retiré à la sortie."""
    avant = getattr(_local, 'envoi', None)
    _local.envoi = {'fonction': str(fonction or '')[:120], 'dossiers': sorted({str(x)[:80] for x in (dossiers or ()) if str(x)})[:20],
                    'pseudonymise': pseudonymise}
    try:
        yield
    finally:
        _local.envoi = avant


def _contexte_courant():
    out = {'fonction': '', 'dossiers': [], 'pseudonymise': None}
    d = getattr(_local, 'decision', None)
    if d and time.monotonic() - d['t'] < EXPIRE:
        out.update(fonction=d['fonction'], dossiers=d['dossiers'])
    envoi = getattr(_local, 'envoi', None)
    if envoi:
        for k in ('fonction', 'dossiers'):
            if envoi.get(k):
                out[k] = envoi[k]
        if envoi.get('pseudonymise') is not None:
            out['pseudonymise'] = bool(envoi['pseudonymise'])
    return out


# ------------------------------------------------------------------------------------------------ service d'un hôte
def service_de(config, hote):
    hote = str(hote or '').lower().rstrip('.')
    nc = urlsplit(str(((config or {}).get('nextcloud') or {}).get('url') or '')).hostname or ''
    if nc and hote == nc.lower():
        return 'nextcloud'
    ow = _openwebui_hote(config)
    if ow and hote == ow:
        return 'openwebui'
    for ident, _nom, motifs, *_ in SERVICES:
        if any(hote == m or hote.endswith('.' + m) for m in motifs):
            return ident
    return 'autre'


def _openwebui_hote(config):
    """Hôte de l'Open WebUI du cabinet, lu dans la configuration (``interfaces``) ou le réglage, sans ouvrir de connexion réseau."""
    url = str(((config or {}).get('interfaces') or {}).get('openwebui') or '')
    if not url and (config or {}).get('state_dir'):
        try:
            db = sqlite3.connect(Path(str(config['state_dir'])) / 'desk.sqlite3', timeout=2)
            try:
                r = db.execute("SELECT value FROM settings WHERE key='workstation:url:openwebui'").fetchone()
                url = json.loads(r[0]) if r and r[0] else ''
            finally:
                db.close()
        except (sqlite3.Error, ValueError, TypeError):
            url = ''
    return (urlsplit(str(url or '')).hostname or '').lower()


# ------------------------------------------------------------------------------------------------ journal (point unique : passerelle)
def noter(config, client, methode, url, corps, decision):
    """Une ligne par envoi (ou tentative refusée) : jamais de contenu, ni chemin, ni paramètre. Appelé par ``passerelle5689.garde_http``."""
    state_dir = (config or {}).get('state_dir')
    base = Path(str(state_dir or '')) / 'desk.sqlite3'
    if not state_dir or not base.is_file():
        return
    hote = (urlsplit(str(url or '')).hostname or '').lower()[:200]
    volume = getattr(client, 'volume56113', None)
    if volume is None:
        volume = len(corps) if isinstance(corps, (bytes, bytearray)) else (len(corps.encode('utf-8')) if isinstance(corps, str) else (0 if corps is None else None))
    if decision != 'admis':
        volume = 0
    c = _contexte_courant()
    try:
        db = sqlite3.connect(base, timeout=3)
        try:
            for ligne in SCHEMA.strip().split(';\n'):
                if ligne.strip():
                    db.execute(ligne)
            db.execute('INSERT INTO sorties56113(at,service,hote,fonction,dossiers,volume,pseudonymise,decision) VALUES(?,?,?,?,?,?,?,?)',
                       (datetime.now(timezone.utc).isoformat(timespec='seconds'), getattr(client, 'service56113', None) or service_de(config, hote), hote, c['fonction'] or str(methode or '').upper()[:10],
                        ','.join(c['dossiers']), volume, None if c['pseudonymise'] is None else int(c['pseudonymise']), decision))
            db.commit()
        finally:
            db.close()
    except sqlite3.Error:
        pass


def ensure_schema(desk):
    for ligne in SCHEMA.strip().split(';\n'):
        if ligne.strip():
            desk.db.execute(ligne)


# ------------------------------------------------------------------------------------------------ lecture, filtre, export
def _filtre(args):
    a = args or {}
    out = {}
    service = str(a.get('service') or '')
    if service in INDEX or service == 'autre':
        out['service'] = service
    for cle in ('depuis', 'jusque'):
        v = str(a.get(cle) or '')
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
            out[cle] = v
    dossier = str(a.get('dossier') or '').strip()
    if dossier and re.fullmatch(r'[A-Za-z0-9_.:\-]{1,80}', dossier):
        out['dossier'] = dossier
    if str(a.get('pseudonymise') or '') in ('oui', 'non'):
        out['pseudonymise'] = str(a['pseudonymise'])
    if str(a.get('decision') or '') in DECISIONS:
        out['decision'] = str(a['decision'])
    return out


def _requete(f):
    sql, params = [], []
    if 'service' in f:
        sql.append('service=?')
        params.append(f['service'])
    if 'depuis' in f:
        sql.append('at>=?')
        params.append(f['depuis'])
    if 'jusque' in f:
        sql.append('at<?')
        params.append((datetime.fromisoformat(f['jusque']) + timedelta(days=1)).strftime('%Y-%m-%d'))
    if 'dossier' in f:
        sql.append("(','||dossiers||',') LIKE ?")
        params.append('%,' + f['dossier'] + ',%')
    if 'pseudonymise' in f:
        sql.append('pseudonymise=1' if f['pseudonymise'] == 'oui' else '(pseudonymise IS NULL OR pseudonymise=0)')
    if 'decision' in f:
        sql.append('decision=?')
        params.append(f['decision'])
    return (' WHERE ' + ' AND '.join(sql)) if sql else '', params


def lignes(desk, args=None, page=1, taille=PAGE):
    ensure_schema(desk)
    f = _filtre(args)
    where, params = _requete(f)
    total = desk.db.execute('SELECT count(*) FROM sorties56113' + where, params).fetchone()[0]
    page = max(1, int(page or 1))
    rows = [dict(r) for r in desk.db.execute('SELECT * FROM sorties56113' + where + ' ORDER BY at DESC, id DESC LIMIT ? OFFSET ?',
                                             params + [taille, (page - 1) * taille])]
    return {'filtre': f, 'total': total, 'page': page, 'pages': max(1, (total + taille - 1) // taille), 'lignes': rows}


def csv_texte(desk, args=None):
    ensure_schema(desk)
    where, params = _requete(_filtre(args))
    sortie = io.StringIO()
    w = csv.writer(sortie, delimiter=';')
    w.writerow(['date', 'service', 'hote', 'fonction', 'dossiers', 'volume_octets', 'pseudonymise', 'decision'])
    for r in desk.db.execute('SELECT * FROM sorties56113' + where + ' ORDER BY at DESC, id DESC LIMIT ?', params + [CSV_MAX]):
        w.writerow([r['at'], r['service'], r['hote'], r['fonction'], r['dossiers'], '' if r['volume'] is None else r['volume'],
                    '' if r['pseudonymise'] is None else ('oui' if r['pseudonymise'] else 'non'), r['decision']])
    return sortie.getvalue()


# ------------------------------------------------------------------------------------------------ conservation (jamais automatique)
def duree_indicative(desk):
    v = (desk.settings(REGLAGE_CONSERVATION, {}) or {}).get(CATEGORIE) if isinstance(desk.settings(REGLAGE_CONSERVATION, {}), dict) else None
    if v is None:   # durée réglée dans Paramètres › Données et conservation (catégorie du même nom ; None = jusqu'à suppression)
        try:
            from .conservation56113 import reglage
            v = reglage(desk)['durees'].get(CATEGORIE)
        except Exception:   # noqa: BLE001
            v = None
    try:
        jours = int((v or {}).get('jours') if isinstance(v, dict) else v)
    except (TypeError, ValueError):
        return None
    return jours if jours > 0 else None


def a_purger(desk):
    """Lignes plus anciennes que la durée indicative (avertissement) ; ``None`` sans durée réglée. Rien n'est supprimé ici."""
    jours = duree_indicative(desk)
    if not jours:
        return None
    ensure_schema(desk)
    limite = (datetime.now(timezone.utc) - timedelta(days=jours)).isoformat(timespec='seconds')
    return desk.db.execute('SELECT count(*) FROM sorties56113 WHERE at<?', (limite,)).fetchone()[0]


def purger(desk, qui, jours, confirmation):
    """Suppression des lignes plus anciennes que ``jours``, à la demande expresse de l'administrateur seulement (phrase de confirmation)."""
    if qui[1] != 'administrateur':
        raise Stop('role_insuffisant')
    try:
        jours = int(jours)
    except (TypeError, ValueError):
        raise Stop('duree_invalide') from None
    if jours < 1:
        raise Stop('duree_invalide')
    if str(confirmation or '').strip().upper() != 'SUPPRIMER':
        raise Stop('confirmation_requise')
    ensure_schema(desk)
    limite = (datetime.now(timezone.utc) - timedelta(days=jours)).isoformat(timespec='seconds')
    n = desk.db.execute('DELETE FROM sorties56113 WHERE at<?', (limite,)).rowcount
    desk.db.commit()
    desk.audit('sorties56113_purge', {'jours': jours, 'lignes': n, 'par': qui[0]})
    return {'supprimees': n, 'message': '%d ligne(s) du journal des envois supprimée(s), à votre demande.' % n}


# ------------------------------------------------------------------------------------------------ état de chaque service dans ce cabinet
def _configures(desk):
    """Services configurés dans ce cabinet, lus sans aucun appel réseau ; une lecture impossible n'en ajoute aucun."""
    out = set()
    try:
        from .ai_gateway import provider_registry
        for item in provider_registry(desk.c).values():
            t = str(item.get('type') or '')
            if t in ('openai', 'anthropic', 'mistral', 'openrouter', 'chatgpt') and item.get('enabled', True) is not False:
                out.add(t)
            if t == 'gemini' and item.get('enabled', True) is not False:
                out.add('google')
    except Exception:   # noqa: BLE001
        pass
    nc = str((desk.c.get('nextcloud') or {}).get('url') or '')
    if nc and 'example.' not in nc:
        out.add('nextcloud')
    try:
        from .conversations56112 import adresse
        if adresse(desk):
            out.add('openwebui')
    except Exception:   # noqa: BLE001
        pass
    try:
        r = desk.settings('ordalie56113:reglages', None)
        if isinstance(r, dict) and r.get('actif'):
            out.add('ordalie')
    except Exception:   # noqa: BLE001
        pass
    try:   # 5.6.130 (lot NS)
        from .seances56130 import actifs
        out |= set(actifs(desk))
    except Exception:   # noqa: BLE001
        pass
    try:
        from .data_policy5689 import _ouvrir
        db = _ouvrir(desk.c['state_dir'])
        try:
            admis = {r[0] for r in db.execute('SELECT id FROM prestataires5689 WHERE admis=1')}
        finally:
            db.close()
        correspondance = {'openweathermap': 'openweather', 'tavily': 'tavily', 'elevenlabs': 'elevenlabs', 'sources_juridiques': 'sources_juridiques',
                          'registres_publics': 'registres', 'recherche_entreprises': 'registres'}
        out |= {correspondance[x] for x in admis if x in correspondance}
    except Exception:   # noqa: BLE001
        pass
    return out


def etat_services(desk):
    ensure_schema(desk)
    derniers = {r[0]: (r[1], r[2]) for r in desk.db.execute(
        "SELECT service, max(at), sum(CASE WHEN decision='admis' THEN 1 ELSE 0 END) FROM sorties56113 GROUP BY service")}
    configures = _configures(desk)
    out = []
    for ident, nom, _motifs, pays, donnees, garanties, politique in SERVICES:
        dernier, envois = derniers.get(ident, (None, 0))
        etat = 'configure' if ident in configures else ('utilise' if envois else 'inactif')
        out.append({'id': ident, 'nom': nom, 'pays': pays, 'donnees': donnees, 'garanties': garanties, 'politique': politique,
                    'etat': etat, 'dernier_envoi': dernier})
    return out


ETATS = {'configure': 'Activé dans ce cabinet', 'utilise': 'Utilisé (envoi relevé au journal)', 'inactif': 'Non activé'}


# ------------------------------------------------------------------------------------------------ affichage
# 5.6.121 (lot PF, constats G16 et M7) : prestataires propres au droit français, rattachés à leur fonction logique du pack de droit
FRANCAIS = {'recommande': 'lre_fr', 'facturation': 'efacture_fr', 'registres': 'registres_fr'}


def _francais_hors_droit(desk, s):
    """Vrai pour un prestataire français non activé quand le pack du droit du cabinet masque sa fonction (regroupé, replié)."""
    if s['id'] not in FRANCAIS or s['etat'] != 'inactif':
        return False
    try:
        from .packs56121 import fonction_disponible
        return not fonction_disponible(desk, FRANCAIS[s['id']])
    except Exception:   # noqa: BLE001
        return False


def carte_html(desk, prefix, args=None):
    """Carte « Sous-traitants et envois vers l'extérieur » (administrateur) : tableau des services, puis journal filtrable, exportable."""
    def ligne(s):
        return '<tr><th scope="row">%s</th><td>%s%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(s['nom']), e(ETATS[s['etat']]), ('<br><small>Dernier envoi : %s</small>' % e(s['dernier_envoi'][:16].replace('T', ' '))) if s['dernier_envoi'] else '',
            e(s['pays']), e(s['donnees']), e(s['garanties']),
            ('<a href="%s" target="_blank" rel="noopener noreferrer">Politique du fournisseur</a>' % e(s['politique'], quote=True)) if s['politique'] else 'Lien à vérifier')
    etats = etat_services(desk)
    francais = [s for s in etats if _francais_hors_droit(desk, s)]
    lignes_services = ''.join(ligne(s) for s in etats if s not in francais)
    repli = ('<details class="s113-francais" data-pf121-francais><summary>Prestataires français (non activés, non proposés pour le droit du cabinet) : %d</summary>'
             '<div class="s113-tableau"><table><thead><tr><th scope="col">Service</th><th scope="col">Dans ce cabinet</th><th scope="col">Pays ou lieu</th>'
             '<th scope="col">Données envoyées</th><th scope="col">Garanties</th><th scope="col">Politique</th></tr></thead><tbody>%s</tbody></table></div></details>') % (
        len(francais), ''.join(ligne(s) for s in francais)) if francais else ''
    j = lignes(desk, args, (args or {}).get('page') or 1)
    f = j['filtre']
    options = ''.join('<option value="%s"%s>%s</option>' % (e(i, quote=True), ' selected' if f.get('service') == i else '', e(n))
                      for i, n, *_ in SERVICES) + '<option value="autre"%s>Autre hôte</option>' % (' selected' if f.get('service') == 'autre' else '')
    noms = {s[0]: s[1] for s in SERVICES}
    corps = ''.join(
        '<tr><td>%s</td><td>%s<br><small>%s</small></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(r['at'][:19].replace('T', ' ')), e(noms.get(r['service'], 'Autre hôte')), e(r['hote']), e(r['fonction']), e(r['dossiers'] or '—'),
            '—' if r['volume'] is None else e('%d o' % r['volume']),
            'oui' if r['pseudonymise'] else ('non' if r['pseudonymise'] == 0 else 'sans objet'), e(DECISIONS.get(r['decision'], r['decision'])))
        for r in j['lignes'])
    q = {k: v for k, v in f.items()}
    lien_csv = prefix + '/api440/m56113/sorties/csv' + (('?' + urlencode(q)) if q else '')

    def page_lien(n):
        return prefix + '/envois-externes?' + urlencode(dict(q, page=n))
    pages = ''
    if j['pages'] > 1:
        pages = '<p class="s113-pages">Page %d sur %d %s %s</p>' % (
            j['page'], j['pages'], ('<a href="%s">Précédente</a>' % e(page_lien(j['page'] - 1), quote=True)) if j['page'] > 1 else '',
            ('<a href="%s">Suivante</a>' % e(page_lien(j['page'] + 1), quote=True)) if j['page'] < j['pages'] else '')
    reste = a_purger(desk)
    avert = ('<p class="ax-alert" role="status">%d ligne(s) dépassent la durée indicative réglée dans « Données et conservation ». Rien n’est '
             'supprimé automatiquement.</p>' % reste) if reste else ''
    return ('<section class="ax-card s113-sorties" id="s113-sorties"><h2>Sous-traitants et envois vers l’extérieur</h2>'
            '<p>Services externes que le logiciel peut contacter. Le pays indiqué est un fait public connu, sinon « à vérifier » : '
            'consultez la politique du fournisseur et votre contrat avant de conclure à un transfert hors de l’Union européenne.</p>'
            '<div class="s113-tableau"><table><thead><tr><th scope="col">Service</th><th scope="col">Dans ce cabinet</th><th scope="col">Pays ou lieu</th>'
            '<th scope="col">Données envoyées</th><th scope="col">Garanties</th><th scope="col">Politique</th></tr></thead><tbody>%s</tbody></table></div>%s'
            '<h3>Journal des envois vers l’extérieur</h3><p>Date, service, fonction, dossier, volume, pseudonymisation : jamais le contenu envoyé. '
            'Relevé à la passerelle des sorties, par où passe tout envoi.</p>%s'
            '<form method="get" action="%s" class="s113-filtre"><label>Service <select name="service"><option value="">Tous</option>%s</select></label>'
            '<label>Depuis <input type="date" name="depuis" value="%s"></label><label>Jusqu’au <input type="date" name="jusque" value="%s"></label>'
            '<label>Dossier <input type="text" name="dossier" maxlength="80" value="%s"></label>'
            '<label>Pseudonymisé <select name="pseudonymise"><option value="">Tous</option><option value="oui"%s>Oui</option><option value="non"%s>Non</option></select></label>'
            '<button class="ax-btn ghost" type="submit">Filtrer</button></form>'
            '<p>%d envoi(s) relevé(s). <a class="ax-btn ghost" href="%s">Exporter en CSV</a></p>'
            '<div class="s113-tableau"><table><thead><tr><th scope="col">Date (UTC)</th><th scope="col">Service</th><th scope="col">Fonction</th>'
            '<th scope="col">Dossier</th><th scope="col">Volume</th><th scope="col">Pseudonymisé</th><th scope="col">Décision</th></tr></thead><tbody>%s</tbody></table></div>%s'
            '</section>') % (lignes_services, repli, avert, e(prefix + '/envois-externes', quote=True), options, e(f.get('depuis', ''), quote=True),
                             e(f.get('jusque', ''), quote=True), e(f.get('dossier', ''), quote=True), ' selected' if f.get('pseudonymise') == 'oui' else '',
                             ' selected' if f.get('pseudonymise') == 'non' else '', j['total'], e(lien_csv, quote=True),
                             corps or '<tr><td colspan="7">Aucun envoi relevé.</td></tr>', pages)


def page_html(desk, auth, prefix, env, args):
    """Page « Envois vers l'extérieur » (administrateur ; aussi carte de la rubrique « Données et conservation »)."""
    from .web567 import actor
    if actor(env)[1] != 'administrateur':
        raise Stop('role_insuffisant')
    from .releve56121 import section_html as _releve56121   # 5.6.121 (lot PS, PS2) : relevé « ce qui part », exportable (CSV, PDF), avec empreinte
    return '<h1>Envois vers l’extérieur</h1>' + carte_html(desk, prefix, args) + _releve56121(desk, prefix, args)


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api):
    return role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import json_out
    from .web567 import actor
    owner, role = actor(env)
    route = name[len('m56113/sorties/'):].split('?', 1)[0]
    try:
        if role != 'administrateur':
            raise Stop('role_insuffisant')
        if method == 'GET' and route == 'csv':
            desk.audit('sorties56113_export_csv', {'par': owner})
            return {'status': '200 OK', 'kind': 'text/csv; charset=utf-8', 'body': '﻿' + csv_texte(desk, args),
                    'headers': [('Content-Disposition', 'attachment; filename="envois-externes.csv"'), ('Cache-Control', 'no-store')]}
        if method == 'GET' and route == 'journal':
            return json_out(lignes(desk, args, args.get('page') or 1))
        if method == 'POST' and route == 'purger':
            from .web440 import check_post
            data = check_post(env, auth) or {}
            return json_out(purger(desk, (owner, role), data.get('jours'), data.get('confirmation')))
        raise Stop('introuvable')
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found'}.get(code, '400 Bad Request')
        return json_out({'error': code, 'message': MESSAGES.get(code, code.replace('_', ' '))}, statut)


MESSAGES = {'role_insuffisant': 'Réservé à l’administrateur du cabinet.', 'introuvable': 'Opération inconnue.',
            'duree_invalide': 'Durée invalide (en jours, au moins 1).',
            'confirmation_requise': 'Tapez SUPPRIMER pour confirmer : la suppression est définitive.'}
