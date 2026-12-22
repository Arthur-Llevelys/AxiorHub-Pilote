"""5.6.129 (lot CS) : réseaux du cabinet — LinkedIn, Google Business Profile, Facebook ; calendrier de publication ; échanges publics.

Décisions de l'avocat (22 décembre 2026) : D1 « tout le cahier » ; **D2** « oui, validée une à une » : une publication validée UNE À UNE
par l'avocat part SEULE à l'heure choisie. C'est une nouvelle exception, bornée, à la règle « rien n'est envoyé sans geste », sur le
modèle du message d'absence (D10 de la 5.6.127, ``absence_locale56127``) :

- **jamais de publication non validée** : seul l'état ``validee`` est publiable, et seulement si l'empreinte du contenu (plateforme,
  texte, heure) est identique à celle relevée au moment de la validation ; une publication modifiée après validation redevient
  « à valider » ;
- **une à une** : la validation porte sur UN identifiant ; une liste est refusée (``validation_une_a_une``) ; rien n'est groupé ;
- **annulable jusqu'au départ** : « Annuler » est possible tant que la publication n'est pas ``en_cours`` ;
- **journal** de chaque geste et de ce qui est parti (``reseaux56129_journal``), sans jeton ni réponse brute ;
- **jamais en retard sans le dire** : une publication dont l'heure est dépassée de plus de ``RETARD_MAX`` (poste éteint) n'est pas
  publiée ; elle passe « expirée » et l'avocat la replanifie ;
- **jamais deux fois** : la publication est réservée (``validee`` → ``en_cours``) avant l'appel ; une issue incertaine (délai dépassé,
  coupure) devient ``incertaine`` et n'est JAMAIS relancée seule : l'avocat vérifie sur la plateforme.

Connexion : par l'API OFFICIELLE de chaque plateforme seulement (``PLATEFORMES``, hôtes ``HOTES_OFFICIELS``) ; le jeton est saisi par
l'avocat lui-même, rangé au coffre (``vault567``), jamais en base, jamais affiché, jamais journalisé. Le transport de production passe
par ``common.HTTP`` (donc par la passerelle des sorties ``passerelle5689.garde_http`` et le journal ``sorties56113``) ; en test, un
transport simulé est injecté. Aucun identifiant de connexion (mot de passe) n'est jamais demandé ni saisi par AxiorHub.

Contrôle déontologique (``controle``, fonction pure) : il AVERTIT, il n'interdit pas ; l'avocat décide. Références relues le
22 décembre 2026 (``REFERENCES``) ; ce qui n'a pas été relu porte « [à vérifier] ».

Échanges publics (CS3) : avis Google et messages de la page Facebook, relevés à la demande de l'avocat (geste « Relever ») ; une fiche
du CRM peut être PROPOSÉE (même nom), mais rien n'est écrit dans le CRM (``contacts5636``) sans un geste de l'avocat (« Rattacher » à
une fiche existante : seule la table du présent module change ; « Créer la fiche » : ``crm5636.save``).

Points d'entrée vérifiés sur la documentation officielle le 22 décembre 2026 : voir ``PLATEFORMES`` et ``docs/RESEAUX.md``.
"""
from datetime import datetime, timedelta, timezone
import hashlib
from html import escape as e
import json
from pathlib import Path
import re
import uuid
from urllib.parse import quote, urlsplit

from .common import Stop

PREFIXE = 'm56129/reseaux/'
ROLES = ('administrateur', 'avocat', 'collaborateur', 'assistant')       # lecture, propositions, annulation
ROLES_DECISION = ('administrateur', 'avocat')                             # connexion, validation, relevé et rattachement des échanges
A_VERIFIER = '[à vérifier]'
RETARD_MAX = timedelta(hours=6)          # au-delà, une publication non partie expire (poste éteint à l'heure choisie)
EN_COURS_MAX = timedelta(minutes=15)     # une réservation plus ancienne (processus arrêté pendant l'appel) devient « incertaine »
PAR_PASSAGE = 10
TEXTE_MAX = 3000
ETATS = {'a_valider': 'À valider', 'validee': 'Validée — partira seule à l’heure choisie', 'en_cours': 'En cours d’envoi',
         'publiee': 'Publiée', 'annulee': 'Annulée', 'echec': 'Échec (rien n’est parti)', 'expiree': 'Expirée (heure dépassée, non publiée)',
         'incertaine': 'Issue incertaine : vérifier sur la plateforme'}
MODIFIABLES = ('a_valider', 'validee', 'echec', 'expiree', 'annulee')
VALIDABLES = ('a_valider',)
ANNULABLES = ('a_valider', 'validee', 'echec', 'expiree')

# Sources consultées le 22 décembre 2026 (documentation publique, lecture seule).
DOC_LINKEDIN = 'https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api?view=li-lms-2026-11'
DOC_LINKEDIN_DROITS = 'https://learn.microsoft.com/en-us/linkedin/marketing/increasing-access?view=li-lms-2026-11'
DOC_FACEBOOK = 'https://developers.facebook.com/documentation/pages-api/posts'
DOC_FACEBOOK_MESSAGES = 'https://developers.facebook.com/documentation/business-messaging/messenger-platform/conversations/'
DOC_GOOGLE = 'https://developers.google.com/my-business/reference/rest/v4/accounts.locations.localPosts/create'
DOC_GOOGLE_AVIS = 'https://developers.google.com/my-business/reference/rest'

PLATEFORMES = {
    'linkedin': {
        'nom': 'LinkedIn', 'hote': 'api.linkedin.com',
        'publication': 'POST https://api.linkedin.com/rest/posts (en-têtes Linkedin-Version AAAAMM et X-Restli-Protocol-Version 2.0.0)',
        'autorisations': 'w_member_social (profil de l’avocat) ou w_organization_social (page du cabinet, administrateur de la page)',
        'identifiant': 'URN de l’auteur : urn:li:person:… ou urn:li:organization:…',
        'motif_identifiant': r'^urn:li:(?:person|organization):[A-Za-z0-9_-]{1,64}$',
        'version_defaut': '202611', 'echanges': '',
        'sources': (DOC_LINKEDIN, DOC_LINKEDIN_DROITS),
        'a_verifier': ('durée de validité du jeton et renouvellement', 'longueur maximale du texte (3 000 caractères retenus)',
                       'identifiant de la publication renvoyé dans l’en-tête x-restli-id', 'versions Linkedin-Version encore actives'),
    },
    'facebook': {
        'nom': 'Facebook (page)', 'hote': 'graph.facebook.com',
        'publication': 'POST https://graph.facebook.com/{version}/{page-id}/feed (champ message), jeton de page',
        'autorisations': 'pages_manage_posts et pages_read_engagement ; messages : pages_messaging, pages_manage_metadata, '
                         'pages_read_engagement (tâche MESSAGING ou MODERATE sur la page)',
        'identifiant': 'identifiant numérique de la page',
        'motif_identifiant': r'^\d{1,30}$',
        'version_defaut': 'v27.0', 'echanges': 'messages de la page (GET /{page-id}/conversations?platform=messenger)',
        'sources': (DOC_FACEBOOK, DOC_FACEBOOK_MESSAGES),
        'a_verifier': ('jeton passé dans l’en-tête Authorization: Bearer (au lieu du paramètre access_token)',
                       'durée de validité du jeton de page', 'champs demandés pour les messages (participants, messages{message,from,created_time})',
                       'accès avancé exigé pour les conversations avec des personnes sans rôle sur l’application'),
    },
    'google': {
        'nom': 'Google Business Profile', 'hote': 'mybusiness.googleapis.com',
        'publication': 'POST https://mybusiness.googleapis.com/v4/{accounts/*/locations/*}/localPosts (languageCode, summary, '
                       'topicType STANDARD)',
        'autorisations': 'portée OAuth https://www.googleapis.com/auth/business.manage',
        'identifiant': 'accounts/{numéro}/locations/{numéro}',
        'motif_identifiant': r'^accounts/\d{1,30}/locations/\d{1,30}$',
        'version_defaut': 'v4', 'echanges': 'avis (GET /v4/{accounts/*/locations/*}/reviews)',
        'sources': (DOC_GOOGLE, DOC_GOOGLE_AVIS),
        'a_verifier': ('durée de validité du jeton d’accès (courte : à ressaisir) et renouvellement', 'longueur maximale du résumé',
                       'noms des champs d’un avis (reviewId, reviewer.displayName, starRating, comment, createTime)',
                       'migration annoncée vers la nouvelle API des avis (v1alpha)'),
    },
}
HOTES_OFFICIELS = frozenset(p['hote'] for p in PLATEFORMES.values())

# Références déontologiques relues le 22 décembre 2026.
RIN_CNB = 'RIN consolidé publié par le CNB au 5/11/2026 (version non officielle : font foi les décisions publiées au JO), lu par Justicelibre'
LEGIFRANCE = 'Légifrance, version en vigueur (lue par LibreJustice, 22/12/2026)'
REFERENCES = {
    'rin_10_1': {'texte': 'RIN, art. 10.1', 'objet': 'définition de la publicité personnelle et de la sollicitation personnalisée '
                 '(communication destinée à une personne déterminée)', 'source': RIN_CNB, 'verifie': True},
    'rin_10_2': {'texte': 'RIN, art. 10.2', 'objet': 'toute communication : qualité d’avocat et barreau identifiables, information sincère ; '
                 'prohibées : publicité mensongère ou trompeuse, mention comparative ou dénigrante ; mots « spécialiste », '
                 '« spécialisé » réservés aux titulaires d’un certificat', 'source': RIN_CNB, 'verifie': True},
    'rin_10_3': {'texte': 'RIN, art. 10.3', 'objet': 'publicité et sollicitation personnalisée permises si information sincère ; publicité '
                 'communiquée sans délai au conseil de l’Ordre', 'source': RIN_CNB, 'verifie': True},
    'rin_10_5': {'texte': 'RIN, art. 10.5', 'objet': 'l’avocat participant à un blog ou à un réseau social en ligne respecte les principes '
                 'essentiels de la profession', 'source': RIN_CNB, 'verifie': True},
    'decret_15': {'texte': 'Décret n° 2023-552 du 30 juin 2023, art. 15', 'objet': 'publicité et sollicitation personnalisée : information '
                  'sincère, principes essentiels, aucun élément comparatif ou dénigrant', 'source': LEGIFRANCE, 'verifie': True},
    'decret_4': {'texte': 'Décret n° 2023-552 du 30 juin 2023, art. 4', 'objet': 'secret professionnel d’ordre public, absolu, général et '
                 'illimité dans le temps ; aucune divulgation', 'source': LEGIFRANCE, 'verifie': True},
    'rin_2': {'texte': 'RIN, art. 2', 'objet': 'le secret couvre notamment le nom des clients et l’agenda de l’avocat', 'source': RIN_CNB,
              'verifie': True},
    'resultats': {'texte': 'Mention de résultats chiffrés', 'objet': 'aucune interdiction expresse relevée dans l’art. 10 du RIN ni dans '
                  'l’art. 15 du décret ; signalé au titre de l’information sincère et de la publicité trompeuse ; usages des Ordres',
                  'source': '', 'verifie': False},
}

ALERTES = {   # code : (libellé, références)
    'resultats_chiffres': ('Résultats chiffrés (taux, montants obtenus, nombre d’affaires gagnées) : risque d’information non sincère '
                           'ou trompeuse.', ('rin_10_2', 'decret_15', 'resultats')),
    'comparaison': ('Comparaison ou dénigrement (« meilleur », « n° 1 », « mieux que »…).', ('rin_10_2', 'decret_15')),
    'sollicitation': ('Message adressé à une personne déterminée (mention @, interpellation nominative) : c’est une sollicitation '
                      'personnalisée.', ('rin_10_1', 'rin_10_3', 'decret_15')),
    'nom_client': ('Nom d’un client du cabinet (fiche Client des Contacts) : le nom des clients est couvert par le secret.',
                   ('decret_4', 'rin_2')),
    'secret': ('Élément d’un dossier (« mon client », numéro RG, audience, « confidentiel ») : risque d’atteinte au secret professionnel.',
               ('decret_4', 'rin_2')),
    'trompeuse': ('Promesse ou titre à vérifier (« garanti », « 100 % », « spécialiste », « expert »…) : publicité trompeuse ; '
                  '« spécialiste » réservé au titulaire d’un certificat.', ('rin_10_2', 'decret_15')),
    'identification': ('La qualité d’avocat n’apparaît pas : toute communication doit permettre d’identifier l’avocat et son barreau.',
                       ('rin_10_2',)),
}
_MOTIFS = (
    ('resultats_chiffres', re.compile(r'\d+(?:[.,]\d+)?\s?%|\b\d[\d\s.]*\s?(?:€|euros?\b|k€|M€)|taux de (?:réussite|succès)|'
                                      r'\b\d+\s+(?:dossiers|affaires|procès|litiges|victoires|clients)\s+(?:gagnés|gagnées|remportés|'
                                      r'remportées|obtenus|traités)', re.I)),
    ('comparaison', re.compile(r'\b(?:meilleure?s?|n°\s?1|numéro un|leader|premier cabinet|mieux que|moins cher|imbattables?|'
                               r'plus (?:efficaces?|rapides?|compétents?|expérimentés?) que|contrairement aux autres)\b', re.I)),
    ('sollicitation', re.compile(r'(?<![\w.])@[A-Za-zÀ-ÿ][\w.-]{1,40}|\b(?:cher|chère)\s+(?:monsieur|madame|maître)?\s*[A-ZÀ-Ý][a-zà-ÿ]+',
                                 re.I)),
    ('secret', re.compile(r'\b(?:mon|ma|notre|nos|mes)\s+client(?:e|s|es)?\b|\bRG\s*(?:n°\s*)?\d|\baudience du\b|\bconfidentiel(?:le)?\b|'
                          r'\bpour le compte de\b|\bnous avons (?:défendu|représenté|assisté)\b', re.I)),
    ('trompeuse', re.compile(r'\b(?:garanti(?:e|s|es)?|100\s?%|sans risque|succès assuré|résultat assuré|toujours gagn\w*|'
                             r'spécialistes?|spécialisée?s?|experts?\s+en)\b', re.I)),
)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS reseaux56129_publications(id TEXT PRIMARY KEY, plateforme TEXT NOT NULL, texte TEXT NOT NULL,
  heure TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL DEFAULT 'a_valider', origine TEXT NOT NULL DEFAULT '', origine_titre TEXT NOT NULL DEFAULT '',
  origine_url TEXT NOT NULL DEFAULT '', controle TEXT NOT NULL DEFAULT '[]', empreinte TEXT NOT NULL DEFAULT '', valide_par TEXT NOT NULL DEFAULT '',
  valide_le TEXT NOT NULL DEFAULT '', avertissements_lus INTEGER NOT NULL DEFAULT 0, cree_par TEXT NOT NULL, cree_le TEXT NOT NULL,
  modifie_le TEXT NOT NULL, publie_le TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', erreur TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS reseaux56129_publications_du ON reseaux56129_publications(etat, heure);
CREATE TABLE IF NOT EXISTS reseaux56129_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, publication TEXT NOT NULL, le TEXT NOT NULL,
  action TEXT NOT NULL, par TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS reseaux56129_echanges(id TEXT PRIMARY KEY, plateforme TEXT NOT NULL, sorte TEXT NOT NULL,
  reference TEXT NOT NULL, auteur TEXT NOT NULL DEFAULT '', texte TEXT NOT NULL DEFAULT '', note INTEGER, date TEXT NOT NULL DEFAULT '',
  releve_le TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '', rattache_par TEXT NOT NULL DEFAULT '', rattache_le TEXT NOT NULL DEFAULT '',
  UNIQUE(plateforme, sorte, reference));
'''
# Export de réversibilité : à activer en ajoutant 'reseaux56129' à export5688.MODULES_DECLARANTS.
EXPORT = (('cabinet', 'reseaux_publications', 'reseaux56129_publications', 'desk.sqlite3', None),
          ('cabinet', 'reseaux_journal', 'reseaux56129_journal', 'desk.sqlite3', None),
          ('contacts', 'reseaux_echanges_publics', 'reseaux56129_echanges', 'desk.sqlite3', None))
CLE_CONNEXION = 'reseaux56129:connexion:'
CLE_SIGNATURE = 'reseaux56129:signature'
MESSAGES = {'role_insuffisant': 'Réservé à l’avocat ou à l’administrateur.', 'plateforme_inconnue': 'Plateforme inconnue.',
            'identifiant_invalide': 'Identifiant de compte ou de page invalide pour cette plateforme.',
            'jeton_invalide': 'Jeton invalide (une seule ligne, sans espace).', 'connexion_absente': 'Connectez d’abord cette plateforme.',
            'texte_vide': 'Écrivez le texte de la publication.', 'texte_trop_long': 'Texte trop long pour cette plateforme.',
            'heure_invalide': 'Heure invalide.', 'heure_passee': 'Choisissez une heure à venir.',
            'publication_inconnue': 'Publication introuvable.', 'etat_incompatible': 'Cette action n’est plus possible dans cet état.',
            'validation_une_a_une': 'Une publication à la fois : chaque publication se valide séparément.',
            'avertissements_a_lire': 'Lisez les avertissements déontologiques et cochez la case avant de valider.',
            'element_veille_inconnu': 'Élément de veille introuvable.', 'echange_inconnu': 'Échange introuvable.',
            'contact_absent': 'Fiche de contact introuvable.', 'releve_indisponible': 'Cette plateforme ne fournit pas d’échanges à relever.',
            'reseaux_hote_refuse': 'Destination refusée : seule l’API officielle de la plateforme est appelée.',
            'introuvable': 'Action inconnue.'}


class Incertain(Exception):
    """Le transport ne sait pas si la requête est partie (délai dépassé, coupure) : jamais relancée seule."""


# --------------------------------------------------------------------------------------------------------------------- outils
def schema(desk):
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)


def _utc(maintenant=None):
    if maintenant is None:
        return datetime.now(timezone.utc)
    if isinstance(maintenant, (int, float)):
        return datetime.fromtimestamp(maintenant, timezone.utc)
    return maintenant if maintenant.tzinfo else maintenant.replace(tzinfo=timezone.utc)


def _iso(dt):
    return _utc(dt).astimezone(timezone.utc).isoformat(timespec='seconds')


def _zone(desk):
    from .juridiction56120 import zone
    return zone(desk)   # ne lève jamais : fuseau du droit par défaut si le réglage est illisible


def heure_utc(desk, valeur):
    """« AAAA-MM-JJTHH:MM » saisi à l'heure du cabinet (ou avec fuseau) → ISO UTC."""
    try:
        dt = datetime.fromisoformat(str(valeur or '').strip())
    except ValueError:
        raise Stop('heure_invalide') from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_zone(desk))
    return _iso(dt)


def heure_locale(desk, iso, saisie=False):
    if not iso:
        return ''
    try:
        dt = datetime.fromisoformat(iso).astimezone(_zone(desk))
    except (ValueError, TypeError):
        return ''
    return dt.strftime('%Y-%m-%dT%H:%M') if saisie else dt.strftime('%d/%m/%Y %H:%M')


def _plateforme(code):
    code = str(code or '').strip().lower()
    if code not in PLATEFORMES:
        raise Stop('plateforme_inconnue')
    return code


def _journal(desk, publication, action, par, detail=''):
    desk.db.execute('INSERT INTO reseaux56129_journal(publication, le, action, par, detail) VALUES(?,?,?,?,?)',
                    (publication, _iso(None), action, str(par or 'cabinet')[:80], str(detail or '')[:300]))


def _audit(desk, action, detail):
    f = getattr(desk, 'audit', None)
    if callable(f):
        try:
            f(action, detail)
        except Exception:   # noqa: BLE001 — le journal propre du module reste écrit
            pass


def empreinte(plateforme, texte, heure):
    return hashlib.sha256(json.dumps([plateforme, texte, heure], ensure_ascii=False).encode('utf-8')).hexdigest()


# --------------------------------------------------------------------------------------------------------------------- connexions
def _chemin_jeton(desk, plateforme):
    return Path(desk.c['state_dir']) / 'vault' / 'reseaux56129' / (plateforme + '.secret')


def connexion(desk, plateforme):
    """Réglage de connexion SANS le jeton : {identifiant, version, configure, le, par}."""
    r = desk.settings(CLE_CONNEXION + plateforme, None)
    if not isinstance(r, dict) or not r.get('identifiant'):
        return None
    return {'identifiant': r['identifiant'], 'version': r.get('version') or PLATEFORMES[plateforme]['version_defaut'],
            'langue': r.get('langue') or 'fr', 'configure': bool(r.get('coffre')), 'le': r.get('le', ''), 'par': r.get('par', '')}


def enregistrer_connexion(desk, par, data):
    """Identifiant du compte ou de la page et jeton saisis par l'avocat ; le jeton part au coffre, jamais en base ni en réponse."""
    p = _plateforme(data.get('plateforme'))
    identifiant = str(data.get('identifiant') or '').strip()
    if not re.match(PLATEFORMES[p]['motif_identifiant'], identifiant):
        raise Stop('identifiant_invalide')
    version = str(data.get('version') or '').strip() or PLATEFORMES[p]['version_defaut']
    if not re.match(r'^(?:\d{6}|v\d{1,3}(?:\.\d{1,2})?)$', version):
        raise Stop('identifiant_invalide')
    ancien = desk.settings(CLE_CONNEXION + p, None) or {}
    jeton = str(data.get('jeton') or '').strip()
    coffre = ancien.get('coffre') if isinstance(ancien, dict) else ''
    if jeton:
        if not 8 <= len(jeton) <= 4000 or re.search(r'\s', jeton):
            raise Stop('jeton_invalide')
        from .vault567 import write
        coffre = write(_chemin_jeton(desk, p), jeton, limit=4096)
    if not coffre:
        raise Stop('jeton_invalide')
    desk.setting(CLE_CONNEXION + p, {'identifiant': identifiant, 'version': version, 'langue': 'fr', 'coffre': str(coffre),
                                     'le': _iso(None), 'par': str(par)[:80]})
    _audit(desk, 'reseaux56129_connexion', {'plateforme': p, 'jeton': 'remplacé' if jeton else 'inchangé', 'par': str(par)[:80]})
    return {'plateforme': p, 'connexion': connexion(desk, p), 'message': 'Connexion %s enregistrée (jeton au coffre).' % PLATEFORMES[p]['nom']}


def retirer_connexion(desk, par, plateforme):
    p = _plateforme(plateforme)
    chemin = _chemin_jeton(desk, p)
    if chemin.is_file():
        chemin.unlink()
    desk.setting(CLE_CONNEXION + p, None)
    _audit(desk, 'reseaux56129_connexion_retiree', {'plateforme': p, 'par': str(par)[:80]})
    return {'plateforme': p, 'message': 'Connexion retirée ; le jeton est effacé du coffre.'}


def _jeton(desk, plateforme):
    r = desk.settings(CLE_CONNEXION + plateforme, None)
    chemin = Path(str((r or {}).get('coffre') or '')) if isinstance(r, dict) else None
    if not chemin or not chemin.is_file():
        raise Stop('connexion_absente')
    from .vault567 import decrypt
    return decrypt(chemin, chemin.read_text(encoding='utf-8').strip())


# --------------------------------------------------------------------------------------------------------------------- contrôle
def noms_clients(desk):
    """Noms des fiches « Client » des Contacts (lecture seule) ; vide si le CRM n'existe pas."""
    try:
        if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='contacts5636'").fetchone():
            return []
        rows = desk.db.execute("SELECT name, first_name, company FROM contacts5636 WHERE category='client' AND archived=0").fetchall()
    except Exception:   # noqa: BLE001 — contrôle rendu sans cette vérification
        return []
    noms = set()
    for r in rows:
        nom, prenom, societe = (str(x or '').strip() for x in tuple(r)[:3])
        for v in ((prenom + ' ' + nom).strip(), nom if len(nom) >= 4 else '', societe):
            if len(v) >= 3:
                noms.add(v)
    return sorted(noms)


def controle(texte, clients=()):
    """Fonction pure : avertissements déontologiques [{code, message, extrait, references}] ; n'interdit rien."""
    t = str(texte or '')
    out = []
    for code, motif in _MOTIFS:
        m = motif.search(t)
        if m:
            out.append(_alerte(code, m.group(0)))
    for nom in clients or ():
        m = re.search(r'(?<!\w)' + re.escape(nom) + r'(?!\w)', t, re.I)
        if m:
            out.append(_alerte('nom_client', m.group(0)))
            break
    if not re.search(r'\bavocat(?:e|s|es)?\b', t, re.I):
        out.append(_alerte('identification', ''))
    return out


def _alerte(code, extrait):
    libelle, refs = ALERTES[code]
    return {'code': code, 'message': libelle, 'extrait': str(extrait or '')[:80], 'references': [libelle_reference(r) for r in refs]}


def libelle_reference(cle):
    r = REFERENCES[cle]
    return r['texte'] + ('' if r['verifie'] else ' ' + A_VERIFIER)


# --------------------------------------------------------------------------------------------------------------------- publications
def _texte(plateforme, texte):
    t = re.sub(r'[ \t]+\n', '\n', str(texte or '').replace('\r', '')).strip()
    if not t:
        raise Stop('texte_vide')
    if len(t) > TEXTE_MAX:
        raise Stop('texte_trop_long')
    if any(ord(c) < 32 and c not in '\n\t' for c in t):
        raise Stop('texte_vide')
    return t


def _ligne(desk, ident):
    schema(desk)
    if isinstance(ident, (list, tuple, set)) or ',' in str(ident or ''):
        raise Stop('validation_une_a_une')
    cur = desk.db.execute('SELECT * FROM reseaux56129_publications WHERE id=?', (str(ident or ''),))
    r = cur.fetchone()
    if r is None:
        raise Stop('publication_inconnue')
    return dict(zip([c[0] for c in cur.description], tuple(r)))


def proposer(desk, par, plateforme, texte, heure='', origine=None):
    """Nouvelle publication « à valider » (jamais publiable avant la validation de l'avocat)."""
    schema(desk)
    p = _plateforme(plateforme)
    t = _texte(p, texte)
    h = heure_utc(desk, heure) if str(heure or '').strip() else ''
    o = origine or {}
    ident = uuid.uuid4().hex
    maintenant = _iso(None)
    desk.db.execute('INSERT INTO reseaux56129_publications(id, plateforme, texte, heure, etat, origine, origine_titre, origine_url, controle, '
                    'cree_par, cree_le, modifie_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, p, t, h, 'a_valider', str(o.get('id') or '')[:80], str(o.get('titre') or '')[:300], str(o.get('url') or '')[:500],
                     json.dumps(controle(t, noms_clients(desk)), ensure_ascii=False), str(par)[:80], maintenant, maintenant))
    _journal(desk, ident, 'proposee', par, 'veille' if o else 'saisie')
    desk.db.commit()
    return publication(desk, ident)


def sujets_veille(desk, limite=30):
    """Éléments de la veille juridique (``veille5632``), lus sans rien modifier ; vide si la veille n'existe pas."""
    try:
        if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='veille_items5632'").fetchone():
            return []
        cur = desk.db.execute("SELECT id, title, summary, url, source, theme, published FROM veille_items5632 WHERE status IN ('new','saved','read') "
                              "ORDER BY COALESCE(NULLIF(published,''), consulted) DESC LIMIT ?", (int(limite),))
    except Exception:   # noqa: BLE001
        return []
    noms = [c[0] for c in cur.description]
    return [dict(zip(noms, tuple(r))) for r in cur.fetchall()]


def brouillon_depuis_veille(item, signature=''):
    """Fonction pure : texte proposé à partir d'un élément de veille (titre, résumé court, source, signature de l'avocat)."""
    titre = re.sub(r'\s+', ' ', str(item.get('title') or '')).strip()
    resume = re.sub(r'\s+', ' ', str(item.get('summary') or '')).strip()
    if len(resume) > 600:
        resume = resume[:600].rsplit(' ', 1)[0] + '…'
    blocs = ['Veille juridique — ' + titre if titre else 'Veille juridique', resume]
    if item.get('url'):
        blocs.append('Source : ' + str(item['url']))
    blocs.append(signature or '[Nom], avocat au barreau de [ville]')
    return '\n\n'.join(b for b in blocs if b)


def proposer_depuis_veille(desk, par, item_id, plateforme):
    item = next((i for i in sujets_veille(desk, 500) if str(i['id']) == str(item_id or '')), None)
    if item is None:
        raise Stop('element_veille_inconnu')
    texte = brouillon_depuis_veille(item, str(desk.settings(CLE_SIGNATURE, '') or ''))
    return proposer(desk, par, plateforme, texte, '', {'id': item['id'], 'titre': item.get('title'), 'url': item.get('url')})


def modifier(desk, par, ident, data):
    """Texte, heure ou plateforme modifiés : la publication redevient « à valider » (validation et empreinte effacées)."""
    p = _ligne(desk, ident)
    if p['etat'] not in MODIFIABLES:
        raise Stop('etat_incompatible')
    plateforme = _plateforme(data.get('plateforme') or p['plateforme'])
    texte = _texte(plateforme, data['texte']) if data.get('texte') is not None else p['texte']
    heure = heure_utc(desk, data['heure']) if str(data.get('heure') or '').strip() else p['heure']
    cur = desk.db.execute("UPDATE reseaux56129_publications SET plateforme=?, texte=?, heure=?, etat='a_valider', empreinte='', valide_par='', "
                          "valide_le='', avertissements_lus=0, erreur='', controle=?, modifie_le=? WHERE id=? AND etat=?",
                          (plateforme, texte, heure, json.dumps(controle(texte, noms_clients(desk)), ensure_ascii=False), _iso(None), p['id'],
                           p['etat']))
    if not cur.rowcount:
        desk.db.rollback()
        raise Stop('etat_incompatible')
    _journal(desk, p['id'], 'modifiee', par, 'validation à refaire' if p['etat'] == 'validee' else '')
    desk.db.commit()
    return publication(desk, p['id'])


def valider(desk, par, ident, avertissements_lus=False, maintenant=None):
    """Geste de l'avocat sur UNE publication : elle partira seule à l'heure choisie (décision D2)."""
    p = _ligne(desk, ident)
    if p['etat'] not in VALIDABLES:
        raise Stop('etat_incompatible')
    if not p['heure']:
        raise Stop('heure_invalide')
    if datetime.fromisoformat(p['heure']) <= _utc(maintenant):
        raise Stop('heure_passee')
    if connexion(desk, p['plateforme']) is None:
        raise Stop('connexion_absente')
    alertes = controle(p['texte'], noms_clients(desk))
    if alertes and not avertissements_lus:
        raise Stop('avertissements_a_lire')
    cur = desk.db.execute("UPDATE reseaux56129_publications SET etat='validee', empreinte=?, valide_par=?, valide_le=?, avertissements_lus=?, "
                          "controle=?, modifie_le=? WHERE id=? AND etat='a_valider' AND texte=? AND heure=? AND plateforme=?",
                          (empreinte(p['plateforme'], p['texte'], p['heure']), str(par)[:80], _iso(maintenant), 1 if alertes else 0,
                           json.dumps(alertes, ensure_ascii=False), _iso(maintenant), p['id'], p['texte'], p['heure'], p['plateforme']))
    if not cur.rowcount:
        desk.db.rollback()
        raise Stop('etat_incompatible')
    _journal(desk, p['id'], 'validee', par, '%d avertissement(s) lu(s)' % len(alertes) if alertes else '')
    desk.db.commit()
    _audit(desk, 'reseaux56129_validee', {'publication': p['id'], 'plateforme': p['plateforme'], 'heure': p['heure'], 'par': str(par)[:80]})
    out = publication(desk, p['id'])
    out['message'] = 'Validée : partira seule sur %s le %s (annulable jusqu’au départ).' % (
        PLATEFORMES[p['plateforme']]['nom'], heure_locale(desk, p['heure']))
    return out


def annuler(desk, par, ident):
    p = _ligne(desk, ident)
    if p['etat'] not in ANNULABLES:
        raise Stop('etat_incompatible')
    cur = desk.db.execute("UPDATE reseaux56129_publications SET etat='annulee', modifie_le=? WHERE id=? AND etat=?", (_iso(None), p['id'], p['etat']))
    if not cur.rowcount:      # partie entre-temps : trop tard
        desk.db.rollback()
        raise Stop('etat_incompatible')
    _journal(desk, p['id'], 'annulee', par)
    desk.db.commit()
    return dict(publication(desk, p['id']), message='Publication annulée : elle ne partira pas.')


def publication(desk, ident):
    p = _ligne(desk, ident)
    p['controle'] = json.loads(p['controle'] or '[]')
    p['etat_libelle'] = ETATS.get(p['etat'], p['etat'])
    p.pop('empreinte', None)
    return p


def liste(desk, limite=200):
    schema(desk)
    cur = desk.db.execute('SELECT id FROM reseaux56129_publications ORDER BY CASE WHEN heure=\'\' THEN 1 ELSE 0 END, heure DESC, cree_le DESC LIMIT ?',
                          (int(limite),))
    return [publication(desk, r[0]) for r in cur.fetchall()]


def journal(desk, limite=100):
    schema(desk)
    cur = desk.db.execute('SELECT publication, le, action, par, detail FROM reseaux56129_journal ORDER BY id DESC LIMIT ?', (int(limite),))
    return [dict(zip(('publication', 'le', 'action', 'par', 'detail'), tuple(r))) for r in cur.fetchall()]


# --------------------------------------------------------------------------------------------------------------------- envoi
def requete(plateforme, cnx, texte, jeton):
    """Fonction pure : (méthode, url, en-têtes, corps) de la publication par l'API officielle. Le jeton n'est jamais journalisé."""
    p = _plateforme(plateforme)
    entetes = {'Authorization': 'Bearer ' + jeton, 'Content-Type': 'application/json'}
    if p == 'linkedin':
        entetes.update({'X-Restli-Protocol-Version': '2.0.0', 'Linkedin-Version': cnx['version']})
        corps = {'author': cnx['identifiant'], 'commentary': texte, 'visibility': 'PUBLIC',
                 'distribution': {'feedDistribution': 'MAIN_FEED', 'targetEntities': [], 'thirdPartyDistributionChannels': []},
                 'lifecycleState': 'PUBLISHED', 'isReshareDisabledByAuthor': False}
        url = 'https://api.linkedin.com/rest/posts'
    elif p == 'facebook':
        corps = {'message': texte}
        url = 'https://graph.facebook.com/%s/%s/feed' % (quote(cnx['version'], safe='.'), quote(cnx['identifiant'], safe=''))
    else:
        corps = {'languageCode': cnx.get('langue') or 'fr', 'summary': texte, 'topicType': 'STANDARD'}
        url = 'https://mybusiness.googleapis.com/v4/%s/localPosts' % cnx['identifiant']
    return 'POST', url, entetes, json.dumps(corps, ensure_ascii=False).encode('utf-8')


def transport_officiel(methode, url, entetes, corps):
    """Transport de production : ``common.HTTP`` (passerelle des sorties et journal ``sorties56113``), API officielles seulement.

    Renvoie (statut, en-têtes, corps) ; lève ``Incertain`` si l'on ne sait pas si la requête est partie ; ``Stop`` si elle a été refusée
    avant l'envoi (passerelle, mode Bunker, local strict)."""
    parts = urlsplit(str(url or ''))
    if parts.scheme != 'https' or (parts.hostname or '') not in HOTES_OFFICIELS or parts.username or parts.password:
        raise Stop('reseaux_hote_refuse')
    from .common import HTTP
    client = HTTP('https://' + parts.hostname, timeout=30)
    try:
        brut = client.request(methode, url, data=corps, headers=entetes, limit=2_000_000)
    except Stop as ex:
        code = str(ex).split(':')[0]
        m = re.match(r'^http_(\d{3})$', code)
        if m:
            return int(m.group(1)), {}, b''
        if code in ('delai_http_depasse', 'connexion_http_indisponible'):
            raise Incertain(code) from None
        raise
    return 200, dict(client.last_headers or {}), brut


def _reference(plateforme, entetes, corps):
    try:
        donnees = json.loads(corps.decode('utf-8')) if corps else {}
    except (ValueError, UnicodeError, AttributeError):
        donnees = {}
    if plateforme == 'linkedin':
        for k, v in (entetes or {}).items():
            if str(k).lower() in ('x-restli-id', 'x-linkedin-id'):
                return str(v)[:200]
        return str(donnees.get('id') or '')[:200]
    if plateforme == 'facebook':
        return str(donnees.get('id') or '')[:200]
    return str(donnees.get('name') or '')[:200]


def _fixer(desk, ident, etat, **champs):
    sets = ', '.join('%s=?' % k for k in champs)
    desk.db.execute('UPDATE reseaux56129_publications SET etat=?, modifie_le=?%s WHERE id=?' % ((', ' + sets) if sets else ''),
                    [etat, _iso(None)] + list(champs.values()) + [ident])


def tick(desk, maintenant=None, transport=None, limite=PAR_PASSAGE):
    """Appelé par la boucle des automatismes (``activity431.maintenance``) : publie ce qui est dû, rien d'autre.

    Seules partent les publications ``validee`` dont l'heure est atteinte, dont l'empreinte n'a pas changé depuis la validation, et
    dont le retard ne dépasse pas ``RETARD_MAX``. Chaque publication est réservée avant l'appel (un seul départ). Renvoie le compte rendu."""
    schema(desk)
    t = _utc(maintenant)
    envoi = transport or transport_officiel
    rendu = []
    # réservations orphelines (processus arrêté pendant l'appel) : issue inconnue, jamais relancée seule
    for (ident,) in desk.db.execute("SELECT id FROM reseaux56129_publications WHERE etat='en_cours' AND modifie_le<?",
                                    (_iso(t - EN_COURS_MAX),)).fetchall():
        _fixer(desk, ident, 'incertaine', erreur='envoi_interrompu')
        _journal(desk, ident, 'incertaine', 'automatisme', 'envoi interrompu : vérifier sur la plateforme')
        rendu.append({'id': ident, 'etat': 'incertaine'})
    desk.db.commit()
    dues = desk.db.execute("SELECT id FROM reseaux56129_publications WHERE etat='validee' AND heure<>'' AND heure<=? ORDER BY heure LIMIT ?",
                           (_iso(t), int(limite))).fetchall()
    for (ident,) in dues:
        p = _ligne(desk, ident)
        if not p['empreinte'] or p['empreinte'] != empreinte(p['plateforme'], p['texte'], p['heure']):
            _fixer(desk, ident, 'a_valider', empreinte='', valide_par='', valide_le='')
            _journal(desk, ident, 'invalidee', 'automatisme', 'contenu différent de celui validé : validation à refaire')
            desk.db.commit()
            rendu.append({'id': ident, 'etat': 'a_valider'})
            continue
        if t - datetime.fromisoformat(p['heure']) > RETARD_MAX:
            _fixer(desk, ident, 'expiree')
            _journal(desk, ident, 'expiree', 'automatisme', 'heure dépassée de plus de %d h : non publiée' % (RETARD_MAX.seconds // 3600))
            desk.db.commit()
            rendu.append({'id': ident, 'etat': 'expiree'})
            continue
        cnx = connexion(desk, p['plateforme'])
        if cnx is None:
            _fixer(desk, ident, 'echec', erreur='connexion_absente')
            _journal(desk, ident, 'echec', 'automatisme', 'connexion absente : rien n’est parti')
            desk.db.commit()
            rendu.append({'id': ident, 'etat': 'echec'})
            continue
        cur = desk.db.execute("UPDATE reseaux56129_publications SET etat='en_cours', modifie_le=? WHERE id=? AND etat='validee' AND empreinte=?",
                              (_iso(t), ident, p['empreinte']))
        desk.db.commit()
        if not cur.rowcount:          # annulée ou modifiée à l'instant : ne part pas
            continue
        try:
            methode, url, entetes, corps = requete(p['plateforme'], cnx, p['texte'], _jeton(desk, p['plateforme']))
            statut, reponse_entetes, reponse = envoi(methode, url, entetes, corps)
        except Incertain as ex:
            _fixer(desk, ident, 'incertaine', erreur=str(ex)[:80])
            _journal(desk, ident, 'incertaine', 'automatisme', 'réponse non reçue : vérifier sur la plateforme avant toute nouvelle publication')
            desk.db.commit()
            rendu.append({'id': ident, 'etat': 'incertaine'})
            continue
        except Stop as ex:
            _fixer(desk, ident, 'echec', erreur=str(ex).split(':')[0][:80])
            _journal(desk, ident, 'echec', 'automatisme', 'refusé avant l’envoi (%s) : rien n’est parti' % str(ex).split(':')[0][:60])
            desk.db.commit()
            rendu.append({'id': ident, 'etat': 'echec'})
            continue
        if 200 <= int(statut) < 300:
            ref = _reference(p['plateforme'], reponse_entetes, reponse)
            _fixer(desk, ident, 'publiee', publie_le=_iso(t), reference=ref, erreur='')
            _journal(desk, ident, 'publiee', 'automatisme', '%s ; validée par %s' % (PLATEFORMES[p['plateforme']]['nom'], p['valide_par']))
            desk.db.commit()
            _audit(desk, 'reseaux56129_publiee', {'publication': ident, 'plateforme': p['plateforme'], 'reference': ref})
            rendu.append({'id': ident, 'etat': 'publiee'})
        else:
            _fixer(desk, ident, 'echec', erreur='http_%d' % int(statut))
            _journal(desk, ident, 'echec', 'automatisme', 'refusé par la plateforme (HTTP %d)' % int(statut))
            desk.db.commit()
            rendu.append({'id': ident, 'etat': 'echec'})
    return rendu


def prochaine(desk):
    """Prochaine publication validée (pour l'écran « Aujourd'hui ») ou None."""
    schema(desk)
    r = desk.db.execute("SELECT id FROM reseaux56129_publications WHERE etat='validee' ORDER BY heure LIMIT 1").fetchone()
    return publication(desk, r[0]) if r else None


# --------------------------------------------------------------------------------------------------------------------- échanges (CS3)
NOTES = {'ONE': 1, 'TWO': 2, 'THREE': 3, 'FOUR': 4, 'FIVE': 5}


def lire_avis_google(donnees):
    """Fonction pure : avis d'une réponse ``reviews.list`` (v4) → [{reference, auteur, texte, note, date}]."""
    out = []
    for a in (donnees or {}).get('reviews') or []:
        ref = str(a.get('reviewId') or a.get('name') or '')
        if not ref:
            continue
        out.append({'sorte': 'avis', 'reference': ref[:200], 'auteur': str((a.get('reviewer') or {}).get('displayName') or '')[:120],
                    'texte': str(a.get('comment') or '')[:2000], 'note': NOTES.get(str(a.get('starRating') or '').upper()),
                    'date': str(a.get('createTime') or '')[:40]})
    return out


def lire_messages_facebook(donnees, page_id=''):
    """Fonction pure : messages reçus d'une réponse ``/{page-id}/conversations`` → [{reference, auteur, texte, date}] (ceux de la page exclus)."""
    out = []
    for conv in (donnees or {}).get('data') or []:
        for msg in ((conv.get('messages') or {}).get('data') or []):
            de = msg.get('from') or {}
            if not msg.get('id') or str(de.get('id') or '') == str(page_id):
                continue
            out.append({'sorte': 'message', 'reference': str(msg['id'])[:200], 'auteur': str(de.get('name') or '')[:120],
                        'texte': str(msg.get('message') or '')[:2000], 'note': None, 'date': str(msg.get('created_time') or '')[:40]})
    return out


def enregistrer_echanges(desk, plateforme, echanges):
    """Ajoute les échanges nouveaux (même référence : ignoré). N'écrit RIEN dans le CRM. Renvoie le nombre d'ajouts."""
    schema(desk)
    p = _plateforme(plateforme)
    n = 0
    for x in echanges:
        cur = desk.db.execute('INSERT OR IGNORE INTO reseaux56129_echanges(id, plateforme, sorte, reference, auteur, texte, note, date, releve_le) '
                              'VALUES(?,?,?,?,?,?,?,?,?)', (uuid.uuid4().hex, p, x['sorte'], x['reference'], x['auteur'], x['texte'], x['note'],
                                                            x['date'], _iso(None)))
        n += cur.rowcount
    desk.db.commit()
    return n


def relever(desk, par, plateforme, transport=None):
    """Geste de l'avocat : relève les avis (Google) ou les messages (Facebook) par l'API officielle (lecture seule)."""
    p = _plateforme(plateforme)
    if p == 'linkedin':
        raise Stop('releve_indisponible')
    cnx = connexion(desk, p)
    if cnx is None:
        raise Stop('connexion_absente')
    entetes = {'Authorization': 'Bearer ' + _jeton(desk, p)}
    if p == 'google':
        url = 'https://mybusiness.googleapis.com/v4/%s/reviews' % cnx['identifiant']
    else:
        url = ('https://graph.facebook.com/%s/%s/conversations?platform=messenger&fields=participants,messages%%7Bmessage,from,created_time%%7D'
               % (quote(cnx['version'], safe='.'), quote(cnx['identifiant'], safe='')))
    try:
        statut, _entetes, corps = (transport or transport_officiel)('GET', url, entetes, None)
    except Incertain:
        raise Stop('connexion_http_indisponible') from None
    if not 200 <= int(statut) < 300:
        raise Stop('http_%d' % int(statut))
    try:
        donnees = json.loads(corps.decode('utf-8'))
    except (ValueError, UnicodeError, AttributeError):
        raise Stop('json_http_invalide') from None
    lus = lire_avis_google(donnees) if p == 'google' else lire_messages_facebook(donnees, cnx['identifiant'])
    n = enregistrer_echanges(desk, p, lus)
    _audit(desk, 'reseaux56129_releve', {'plateforme': p, 'lus': len(lus), 'nouveaux': n, 'par': str(par)[:80]})
    return {'plateforme': p, 'lus': len(lus), 'nouveaux': n, 'message': '%d échange(s) lu(s), %d nouveau(x). Rien n’est écrit dans les Contacts '
                                                                      'sans votre geste.' % (len(lus), n)}


def _contacts_existe(desk):
    return desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='contacts5636'").fetchone() is not None


def contact_propose(desk, auteur):
    """Fiche du CRM au même nom (lecture seule), proposée à l'avocat ; jamais rattachée d'office."""
    a = re.sub(r'\s+', ' ', str(auteur or '')).strip().lower()
    if len(a) < 3 or not _contacts_existe(desk):
        return None
    r = desk.db.execute("SELECT id, name, first_name FROM contacts5636 WHERE archived=0 AND (lower(trim(first_name||' '||name))=? OR "
                        "lower(trim(name||' '||first_name))=? OR lower(company)=?) LIMIT 1", (a, a, a)).fetchone()
    if r is None:
        return None
    from .crm5636 import _restricted
    if _restricted(desk, r[0]):      # fiche reliée à un dossier réservé : jamais proposée à ce lecteur
        return None
    return {'id': r[0], 'libelle': (str(r[2] or '') + ' ' + str(r[1] or '')).strip()}


def echanges(desk, contact=None, limite=200):
    schema(desk)
    if contact:
        cur = desk.db.execute('SELECT * FROM reseaux56129_echanges WHERE contact=? ORDER BY date DESC LIMIT ?', (str(contact), int(limite)))
    else:
        cur = desk.db.execute('SELECT * FROM reseaux56129_echanges ORDER BY date DESC LIMIT ?', (int(limite),))
    noms = [c[0] for c in cur.description]
    out = []
    for r in cur.fetchall():
        x = dict(zip(noms, tuple(r)))
        x['propose'] = None if x['contact'] else contact_propose(desk, x['auteur'])
        out.append(x)
    return out


def _echange(desk, ident):
    schema(desk)
    cur = desk.db.execute('SELECT * FROM reseaux56129_echanges WHERE id=?', (str(ident or ''),))
    r = cur.fetchone()
    if r is None:
        raise Stop('echange_inconnu')
    return dict(zip([c[0] for c in cur.description], tuple(r)))


def rattacher(desk, par, ident, contact):
    """Geste : rattache l'échange à une fiche EXISTANTE ; seule la table de ce module change (le CRM n'est pas modifié)."""
    x = _echange(desk, ident)
    if not _contacts_existe(desk) or not desk.db.execute('SELECT 1 FROM contacts5636 WHERE id=?', (str(contact or ''),)).fetchone():
        raise Stop('contact_absent')
    from .crm5636 import _guard
    _guard(desk, str(contact))          # dossier réservé : refusé comme dans les Contacts
    desk.db.execute('UPDATE reseaux56129_echanges SET contact=?, rattache_par=?, rattache_le=? WHERE id=?', (str(contact), str(par)[:80], _iso(None), x['id']))
    desk.db.commit()
    return {'id': x['id'], 'contact': str(contact), 'message': 'Échange rattaché à la fiche.'}


def detacher(desk, par, ident):
    x = _echange(desk, ident)
    desk.db.execute("UPDATE reseaux56129_echanges SET contact='', rattache_par=?, rattache_le=? WHERE id=?", (str(par)[:80], _iso(None), x['id']))
    desk.db.commit()
    return {'id': x['id'], 'contact': '', 'message': 'Échange détaché.'}


def creer_contact(desk, par, ident):
    """Geste : crée une fiche « À classer » au nom de l'auteur (``crm5636.save``) puis y rattache l'échange."""
    x = _echange(desk, ident)
    from . import crm5636
    fiche = crm5636.save(desk, {'kind': 'personne', 'category': 'a_classer', 'name': x['auteur'] or 'Auteur inconnu',
                                'notes': 'Créée depuis %s (%s du %s).' % (PLATEFORMES[x['plateforme']]['nom'], x['sorte'], x['date'][:10])},
                         owner=par, source='reseaux56129')
    return dict(rattacher(desk, par, x['id'], fiche['id']), message='Fiche créée (catégorie « À classer ») et échange rattaché.')


# ------------------------------------------------------------------------------------------------------------------- écran
def _references_html():
    lignes = ''.join('<li>%s — %s%s</li>' % (e(r['texte']), e(r['objet']), '' if r['verifie'] else ' ' + e(A_VERIFIER))
                     for r in REFERENCES.values())
    return '<details><summary>Règles de communication de la profession</summary><ul>%s</ul></details>' % lignes


def _connexions_html(desk, decideur):
    blocs = []
    for code, p in PLATEFORMES.items():
        c = connexion(desk, code)
        etat = ('Connectée : %s (jeton au coffre)' % e(c['identifiant'])) if c else 'Non connectée'
        doc = ' '.join('<a href="%s" rel="noopener noreferrer" target="_blank">documentation</a>' % e(s, quote=True) for s in p['sources'][:1])
        form = ''
        if decideur:
            form = ('<form class="m5-form" data-api="%sconnexion" data-reload="1" autocomplete="off"><input type="hidden" name="plateforme" value="%s">'
                    '<label>Identifiant (%s) <input name="identifiant" value="%s" required></label>'
                    '<label>Version de l’API <input name="version" value="%s"></label>'
                    '<label>Jeton d’accès (saisi par vous, jamais affiché) <input type="password" name="jeton" autocomplete="new-password"></label>'
                    '<button class="ax-btn" type="submit">Enregistrer</button></form>') % (
                e(PREFIXE, quote=True), e(code, quote=True), e(p['identifiant']), e(c['identifiant'] if c else '', quote=True),
                e(c['version'] if c else p['version_defaut'], quote=True))
            if c:
                form += ('<form class="m5-form m5-inline" data-api="%sconnexion/retirer" data-reload="1" data-confirm="Retirer la connexion et effacer '
                         'le jeton ?"><input type="hidden" name="plateforme" value="%s"><button class="ax-btn ghost" type="submit">Retirer</button>'
                         '</form>') % (e(PREFIXE, quote=True), e(code, quote=True))
        blocs.append('<details data-plateforme="%s"><summary>%s — %s</summary><p class="ax-muted">Autorisations : %s. %s</p>'
                     '<p class="ax-muted">%s %s</p>%s</details>' % (
                         e(code, quote=True), e(p['nom']), etat, e(p['autorisations']), doc, e(A_VERIFIER),
                         e(' ; '.join(p['a_verifier'])), form))
    return '<h3>Connexions (API officielles)</h3>' + ''.join(blocs)


def _publication_html(desk, p, decideur):
    alertes = ''.join('<li>%s%s <span class="ax-muted">(%s)</span></li>' % (
        e(a['message']), (' « %s »' % e(a['extrait'])) if a['extrait'] else '', e(' ; '.join(a['references']))) for a in p['controle'])
    alertes = ('<ul class="ax-alert" role="status">%s</ul>' % alertes) if alertes else '<p class="ax-muted">Aucun avertissement.</p>'
    gestes = ''
    api = e(PREFIXE, quote=True)
    if p['etat'] in MODIFIABLES:
        options = ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == p['plateforme'] else '', e(v['nom']))
                          for k, v in PLATEFORMES.items())
        gestes += ('<form class="m5-form" data-api="%smodifier" data-reload="1"><input type="hidden" name="id" value="%s">'
                   '<label>Plateforme <select name="plateforme">%s</select></label><label>Texte <textarea name="texte" rows="6" maxlength="%d">%s'
                   '</textarea></label><label>Heure de publication <input type="datetime-local" name="heure" value="%s"></label>'
                   '<button class="ax-btn ghost" type="submit">Enregistrer (à valider de nouveau)</button></form>') % (
            api, e(p['id'], quote=True), options, TEXTE_MAX, e(p['texte']), e(heure_locale(desk, p['heure'], saisie=True), quote=True))
    if decideur and p['etat'] in VALIDABLES:
        case = ('<label><input type="checkbox" name="avertissements_lus" value="oui" required> J’ai lu les avertissements ; je décide de publier.'
                '</label>') if p['controle'] else ''
        gestes += ('<form class="m5-form m5-inline" data-api="%svalider" data-reload="1" data-confirm="Cette publication partira SEULE sur %s le %s. '
                   'Vous pourrez l’annuler jusqu’au départ. Valider ?"><input type="hidden" name="id" value="%s">%s<button class="ax-btn" '
                   'type="submit">Valider cette publication</button></form>') % (
            api, e(PLATEFORMES[p['plateforme']]['nom'], quote=True), e(heure_locale(desk, p['heure']) or '?', quote=True), e(p['id'], quote=True), case)
    if p['etat'] in ANNULABLES:
        gestes += ('<form class="m5-form m5-inline" data-api="%sannuler" data-reload="1"><input type="hidden" name="id" value="%s">'
                   '<button class="ax-btn ghost" type="submit">Annuler</button></form>') % (api, e(p['id'], quote=True))
    return ('<article class="ax-card" data-publication="%s" data-etat="%s"><h4>%s — %s</h4><p><strong>%s</strong>%s</p><pre class="ax-pre">%s</pre>'
            '%s%s</article>') % (
        e(p['id'], quote=True), e(p['etat'], quote=True), e(PLATEFORMES[p['plateforme']]['nom']), e(heure_locale(desk, p['heure']) or 'heure à choisir'),
        e(p['etat_libelle']), (' — validée par %s' % e(p['valide_par'])) if p['valide_par'] else '', e(p['texte']), alertes, gestes)


def _echanges_html(desk, decideur):
    lignes = []
    for x in echanges(desk, limite=100):
        geste = ''
        if decideur and not x['contact']:
            if x['propose']:
                geste += ('<form class="m5-form m5-inline" data-api="%sechanges/rattacher" data-reload="1"><input type="hidden" name="id" value="%s">'
                          '<input type="hidden" name="contact" value="%s"><button class="ax-btn ghost" type="submit">Rattacher à %s</button></form>') % (
                    e(PREFIXE, quote=True), e(x['id'], quote=True), e(x['propose']['id'], quote=True), e(x['propose']['libelle']))
            geste += ('<form class="m5-form m5-inline" data-api="%sechanges/creer-contact" data-reload="1"><input type="hidden" name="id" value="%s">'
                      '<button class="ax-btn ghost" type="submit">Créer la fiche</button></form>') % (e(PREFIXE, quote=True), e(x['id'], quote=True))
        elif decideur:
            geste = ('<form class="m5-form m5-inline" data-api="%sechanges/detacher" data-reload="1"><input type="hidden" name="id" value="%s">'
                     '<button class="ax-btn ghost" type="submit">Détacher</button></form>') % (e(PREFIXE, quote=True), e(x['id'], quote=True))
        lignes.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(PLATEFORMES[x['plateforme']]['nom']), e(x['date'][:10]), e(x['auteur']), e(('%d/5 — ' % x['note']) if x['note'] else '') + e(x['texte'][:300]),
            'fiche rattachée' if x['contact'] else '—', geste))
    releve = ''
    if decideur:
        releve = ''.join(('<form class="m5-form m5-inline" data-api="%sechanges/relever" data-reload="1"><input type="hidden" name="plateforme" '
                          'value="%s"><button class="ax-btn ghost" type="submit">Relever les %s</button></form>') % (
            e(PREFIXE, quote=True), code, 'avis Google' if code == 'google' else 'messages de la page') for code in ('google', 'facebook'))
    return ('<h3>Échanges publics</h3><p class="ax-muted">Avis et messages relevés à votre demande ; rien n’est écrit dans les Contacts sans votre '
            'geste.</p>%s<table class="vf-table"><thead><tr><th>Plateforme</th><th>Date</th><th>Auteur</th><th>Contenu</th><th>Contact</th><th></th>'
            '</tr></thead><tbody>%s</tbody></table>') % (releve, ''.join(lignes) or '<tr><td colspan="6">Aucun échange relevé.</td></tr>')


def section_html(desk, prefix, role):
    if role not in ROLES:
        return ''
    decideur = role in ROLES_DECISION
    api = e(PREFIXE, quote=True)
    options = ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e(v['nom'])) for k, v in PLATEFORMES.items())
    sujets = ''.join('<option value="%s">%s</option>' % (e(str(i['id']), quote=True), e(str(i.get('title') or '')[:120])) for i in sujets_veille(desk))
    proposer_html = ('<h3>Proposer une publication</h3><form class="m5-form" data-api="%sproposer-veille" data-reload="1"><label>Depuis la veille '
                     'juridique <select name="item" required>%s</select></label><label>Plateforme <select name="plateforme">%s</select></label>'
                     '<button class="ax-btn ghost" type="submit">Préparer le brouillon</button></form>' % (api, sujets, options)) if sujets else ''
    proposer_html += ('<form class="m5-form" data-api="%sproposer" data-reload="1"><label>Plateforme <select name="plateforme">%s</select></label>'
                      '<label>Texte <textarea name="texte" rows="5" maxlength="%d" required></textarea></label><label>Heure <input type="datetime-local" '
                      'name="heure"></label><button class="ax-btn ghost" type="submit">Proposer</button></form>') % (api, options, TEXTE_MAX)
    pubs = ''.join(_publication_html(desk, p, decideur) for p in liste(desk))
    jr = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (e(heure_locale(desk, j['le'])), e(j['action']), e(j['par']), e(j['detail']))
                 for j in journal(desk, 50))
    return ('<section class="ax-card" id="reseaux56129"><h2>Réseaux du cabinet</h2><p class="ax-muted">Une publication ne part qu’après votre '
            'validation, une à une ; elle part alors seule à l’heure choisie et reste annulable jusqu’au départ. Le contrôle déontologique '
            'avertit, il n’interdit pas : vous décidez.</p>%s%s%s<h3>Calendrier de publication</h3>%s<h3>Journal</h3><table class="vf-table"><thead>'
            '<tr><th>Quand</th><th>Action</th><th>Par</th><th>Détail</th></tr></thead><tbody>%s</tbody></table>%s</section>') % (
        _references_html(), _connexions_html(desk, decideur), proposer_html, pubs or '<p>Aucune publication.</p>',
        jr or '<tr><td colspan="4">Rien pour l’instant.</td></tr>', _echanges_html(desk, decideur))


def bloc_contact_html(desk, contact):
    """Échanges publics rattachés à une fiche (pour la fiche Contacts)."""
    lignes = ''.join('<li>%s, %s — %s : %s</li>' % (e(PLATEFORMES[x['plateforme']]['nom']), e(x['date'][:10]), e(x['sorte']), e(x['texte'][:300]))
                     for x in echanges(desk, contact=contact, limite=50))
    return ('<section class="ax-card" id="reseaux56129-contact"><h3>Échanges publics</h3><ul>%s</ul></section>' % lignes) if lignes else ''


# -------------------------------------------------------------------------------------------------------------------- route
POST_TOUS = ('proposer', 'proposer-veille', 'modifier', 'annuler', 'controler')
POST_DECISION = ('connexion', 'connexion/retirer', 'valider', 'echanges/relever', 'echanges/rattacher', 'echanges/detacher', 'echanges/creer-contact')


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return reste == 'liste' and role in ROLES
    if method != 'POST':
        return False
    if reste in POST_TOUS:
        return role in ROLES
    return reste in POST_DECISION and role in ROLES_DECISION


def _json(out, statut='200 OK'):
    return {'status': statut, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False),
            'headers': [('Cache-Control', 'private, no-store')]}


def _vrai(x):
    return x is True or str(x).strip().lower() in ('1', 'true', 'on', 'oui', 'yes')


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            return _json({'publications': liste(desk), 'journal': journal(desk), 'echanges': echanges(desk),
                          'connexions': {k: connexion(desk, k) for k in PLATEFORMES}})
        from .web440 import check_post
        d = check_post(env, auth)
        if reste == 'proposer':
            out = proposer(desk, owner, d.get('plateforme'), d.get('texte'), d.get('heure') or '')
        elif reste == 'proposer-veille':
            out = proposer_depuis_veille(desk, owner, d.get('item'), d.get('plateforme'))
        elif reste == 'modifier':
            out = modifier(desk, owner, d.get('id'), d)
        elif reste == 'annuler':
            out = annuler(desk, owner, d.get('id'))
        elif reste == 'controler':
            out = {'avertissements': controle(d.get('texte'), noms_clients(desk))}
        elif reste == 'connexion':
            out = enregistrer_connexion(desk, owner, d)
        elif reste == 'connexion/retirer':
            out = retirer_connexion(desk, owner, d.get('plateforme'))
        elif reste == 'valider':
            out = valider(desk, owner, d.get('id'), _vrai(d.get('avertissements_lus')))
        elif reste == 'echanges/relever':
            out = relever(desk, owner, d.get('plateforme'))
        elif reste == 'echanges/rattacher':
            out = rattacher(desk, owner, d.get('id'), d.get('contact'))
        elif reste == 'echanges/detacher':
            out = detacher(desk, owner, d.get('id'))
        else:
            out = creer_contact(desk, owner, d.get('id'))
        return _json(out)
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'role_insuffisant': '403 Forbidden', 'publication_inconnue': '404 Not Found', 'echange_inconnu': '404 Not Found',
                  'contact_absent': '404 Not Found', 'element_veille_inconnu': '404 Not Found', 'etat_incompatible': '409 Conflict',
                  'avertissements_a_lire': '409 Conflict'}.get(code, '422 Unprocessable Entity')
        message = MESSAGES.get(code)
        if message is None:
            try:
                from .erreurs5634 import explain
                message = explain(code)
            except Exception:   # noqa: BLE001
                message = 'Demande refusée.'
        return _json({'error': code, 'message': message}, statut)
