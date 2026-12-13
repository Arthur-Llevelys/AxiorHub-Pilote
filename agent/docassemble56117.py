"""5.6.117 (lot C, C2) : Docassemble facultatif — connexion à une instance EXISTANTE du cabinet, questionnaires approuvés seulement.

Décision (cahier 5.6.117, C2, validée par l'avocat le 2026-12-04) : connexion à une instance existante. L'administrateur règle la
connexion dans Paramètres › Connexions (fiche « Docassemble » du registre commun ``connexions5652`` : adresse de l'instance, clé API au
coffre chiffré du serveur, « Tester » = lecture ``GET /api/user`` sans effet). Sans Docassemble, tout marche avec le formulaire natif
(``questionnaire56117``) : ce module n'ajoute qu'un panneau facultatif.

5.6.121 (lot DA) : la section dit où est la fiche et y mène par le bouton « Régler la connexion Docassemble » (famille « Questionnaires »,
ancre de la carte) (DA1) ; sur le serveur installé par paquet, l'administrateur peut installer une instance FACULTATIVE par boutons
(``docassemble_serveur56121``, DA2), jamais d'office.

**Questionnaires admis** : seul un administrateur approuve un questionnaire, désigné par son nom d'entretien sur l'instance
(``docassemble.<paquet>:data/questions/<fichier>.yml``) ; AxiorHub relit alors le paquet installé (``GET /api/package`` : nom, version,
type, dépôt et branche) et fige l'approbation par une empreinte (nom, paquet, version, origine, variables reprises). Avant chaque
lancement et chaque reprise, la version installée est relue : un paquet changé, retiré ou illisible bloque (« version modifiée : à
faire réapprouver »). AxiorHub ne reçoit, n'enregistre ni n'exécute aucun YAML : jamais un YAML venu d'un courriel, d'un dépôt ou produit
par l'IA ; le questionnaire vit sur l'instance, relu et installé par l'administrateur de l'instance.

**Appels utilisés** (documentation officielle https://docassemble.org/docs/api.html, relue le 2026-12-04), clé dans l'en-tête
``X-API-Key`` : ``GET /api/user`` (test) ; ``GET /api/package`` (version installée ; privilège admin, developer ou read_packages) ;
``GET /api/session/new`` (``i``) → ``{i, session, encrypted, secret?}`` ; ``GET /api/session/question`` (``i``, ``session``, ``secret``) ;
``POST /api/session`` (``i``, ``session``, ``secret``, ``variables``, ``question_name``, ``event_list``) ; ``GET /api/session`` (variables) ;
``DELETE /api/session`` (``i``, ``session``) → 204. La documentation ne décrit pas en détail le JSON d'une question (« structure variable
selon le type ») : la vue native ne prend en charge que les questions à champs simples (``questionType`` « fields », ``variable_name``,
``label``, ``datatype``, ``choices``) ; toute autre forme est dite « non prise en charge » (rien n'est deviné).

**Sessions** : le secret de chiffrement rendu par l'instance est gardé au coffre du serveur (jamais en base, dans une page, un lien ou un
journal) ; la session est rattachée au dossier, au compte qui l'a ouverte et à l'approbation figée ; un identifiant venu du navigateur ne
suffit jamais à l'ouvrir (compte et droits sur le dossier relus). Les réponses reprises (« Reprendre les réponses ») deviennent une SOURCE
du formulaire natif (« Questionnaire Docassemble ») : elles ne remplacent jamais une réponse de l'avocat. Seules les variables déclarées
à l'approbation sont reprises. Supprimer la session sur l'instance est un geste explicite de l'avocat (aucune suppression automatique).

**À qualifier** : adaptateur essayé contre un service simulé seulement ; aucune instance réelle n'a répondu pendant le développement.
"""
from html import escape as e
import hashlib
import json
from pathlib import Path
import re
import uuid
from urllib.parse import urlencode

from .common import Stop
from .adaptateurs5652 import Adapter

PROVIDER = 'docassemble'
FAMILLE = ('questionnaires', 'Questionnaires')
PREFIXE = 'm56117/docassemble/'
ECRITURES = ('approuver', 'retirer', 'lancer', 'repondre', 'reprendre', 'supprimer')
ADMIN = ('approuver', 'retirer')
ROLES_ACTION = ('administrateur', 'avocat')
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,80}$')
ENTRETIEN = re.compile(r'^(docassemble\.[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*):data/questions/[A-Za-z0-9_\-]+(?:/[A-Za-z0-9_\-]+)*\.ya?ml$')
VARIABLE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,63}$')
FIN = ('deadend', 'restart', 'exit', 'leave', 'logout', 'exit_logout', 'response', 'sendfile', 'redirect', 'new_session', 'signin', 'register')
TYPES_CHAMP = {'text': 'texte', 'area': 'zone', 'email': 'texte', 'date': 'date', 'number': 'nombre', 'integer': 'nombre', 'currency': 'nombre',
               'yesno': 'oui_non', 'noyes': 'oui_non', 'yesnoradio': 'oui_non', 'noyesradio': 'oui_non', 'radio': 'choix', 'dropdown': 'choix', 'combobox': 'choix'}
MAX_POST = 30_000
ETATS = {'en_cours': 'En cours', 'termine': 'Terminé sur l’instance', 'repris': 'Réponses reprises', 'supprimee': 'Session supprimée sur l’instance',
         'non_pris_en_charge': 'Question non prise en charge dans AxiorHub'}

SPEC = {'label': 'Docassemble (instance du cabinet)', 'family': FAMILLE[0],
        'auth': 'Clé API (en-tête X-API-Key) créée dans le profil d’un compte de l’instance ; lire les paquets installés demande le privilège '
                'admin, developer ou read_packages',
        'access': 'https://docassemble.org/docs/api.html#manage_api', 'docs': 'https://docassemble.org/docs/api.html',
        'fields': [{'name': 'base_url', 'label': 'Adresse de l’instance (https://…)', 'secret': False, 'required': True, 'help': ''},
                   {'name': 'api_key', 'label': 'Clé API', 'secret': True, 'required': True, 'help': ''}],
        'sans_bac_a_sable': True,
        'caps': {'questionnaire.read': ('Lire le compte et les paquets installés (approbation des questionnaires)', 'lecture', None),
                 'questionnaire.session': ('Mener un questionnaire approuvé (sessions sur l’instance, valeurs connues du dossier transmises)', 'brouillon', None)},
        'usage': 'Questionnaires longs à embranchements, sur une instance déjà installée par le cabinet. Facultatif : le formulaire natif suffit sans elle.',
        'note': 'À qualifier : essayé contre un service simulé seulement. AxiorHub n’exécute aucun YAML ; seuls les questionnaires approuvés par un '
                'administrateur (version figée) sont lancés. Sur le serveur du cabinet, une instance peut être installée (facultatif) depuis la section '
                '« Questionnaires Docassemble ».'}

EXPORT = (('dossiers', 'reponses_reprises_de_docassemble', 'docassemble56117_resultats', 'desk.sqlite3', 'matter'),
          ('dossiers', 'sessions_docassemble', 'docassemble56117_sessions', 'desk.sqlite3', 'matter'),
          ('modeles', 'questionnaires_docassemble_approuves', 'docassemble56117_questionnaires', 'desk.sqlite3', None))
EXPORT_EXCLUES = (('docassemble56117_ops', 'Suivi technique du logiciel (reçus d’idempotence), sans contenu propre au cabinet.'),)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS docassemble56117_questionnaires(id TEXT PRIMARY KEY, entretien TEXT NOT NULL, titre TEXT NOT NULL, paquet TEXT NOT NULL,
  version_paquet TEXT NOT NULL, origine TEXT NOT NULL DEFAULT '{}', variables TEXT NOT NULL DEFAULT '[]', empreinte TEXT NOT NULL,
  etat TEXT NOT NULL DEFAULT 'approuve', approuve_par TEXT NOT NULL, approuve_le TEXT NOT NULL, retire_par TEXT NOT NULL DEFAULT '',
  retire_le TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS docassemble56117_sessions(id TEXT PRIMARY KEY, matter TEXT NOT NULL, compte TEXT NOT NULL, questionnaire_id TEXT NOT NULL,
  entretien TEXT NOT NULL, empreinte TEXT NOT NULL, session_distante TEXT NOT NULL, chiffree INTEGER NOT NULL DEFAULT 0, etat TEXT NOT NULL,
  question TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 1, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS docassemble56117_sessions_m ON docassemble56117_sessions(matter, cree_le);
CREATE TABLE IF NOT EXISTS docassemble56117_resultats(session_id TEXT PRIMARY KEY, matter TEXT NOT NULL, questionnaire_id TEXT NOT NULL, titre TEXT NOT NULL,
  empreinte TEXT NOT NULL, variables TEXT NOT NULL DEFAULT '{}', lu_par TEXT NOT NULL, lu_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS docassemble56117_resultats_m ON docassemble56117_resultats(matter, lu_le);
CREATE TABLE IF NOT EXISTS docassemble56117_ops(acteur TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL, etat TEXT NOT NULL,
  resultat TEXT NOT NULL DEFAULT '{}', le TEXT NOT NULL, PRIMARY KEY(acteur, cle));
'''
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict',
           'cle_reutilisee': '409 Conflict', 'operation_en_cours': '409 Conflict', 'version_modifiee': '409 Conflict', 'non_configure': '409 Conflict',
           'session_terminee': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large', 'instance_indisponible': '502 Bad Gateway'}
MESSAGES = {
    'introuvable': 'Élément introuvable, ou non accessible avec vos droits.',
    'role_insuffisant': 'Action réservée (approbation : administrateur ; questionnaire : avocat ou administrateur).',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.',
    'version_perimee': 'Cet élément a changé entre-temps : rechargez la page.',
    'cle_reutilisee': 'Cette demande a déjà servi pour une autre action : rechargez la page.', 'cle_requise': 'Demande incomplète : rechargez la page.',
    'operation_en_cours': 'Cette action est déjà en cours : patientez puis rechargez la page.',
    'non_configure': 'Docassemble n’est pas réglé (Paramètres › Connexions), ou la capacité nécessaire n’est pas activée.',
    'entretien_invalide': 'Nom d’entretien attendu : docassemble.<paquet>:data/questions/<fichier>.yml (questionnaire installé sur l’instance).',
    'titre_invalide': 'Indiquez un titre (120 caractères au plus).', 'relecture_requise': 'Confirmez avoir relu ce questionnaire sur l’instance.',
    'paquet_absent': 'Le paquet de ce questionnaire n’est pas installé sur l’instance.',
    'version_non_verifiable': 'La clé API ne permet pas de lire les paquets installés (privilège admin, developer ou read_packages) : version non vérifiable, rien n’est lancé.',
    'version_modifiee': 'Le paquet installé sur l’instance a changé depuis l’approbation : faites réapprouver le questionnaire par un administrateur.',
    'questionnaire_retire': 'Ce questionnaire a été retiré par un administrateur.',
    'reponse_invalide': 'Réponse invalide pour cette question.', 'variable_inconnue': 'Question inconnue : rechargez la page.',
    'session_terminee': 'Cette session n’accepte plus de réponse.',
    'instance_indisponible': 'Instance Docassemble injoignable ou en erreur : rien n’a été modifié dans AxiorHub.',
    'acces_refuse_instance': 'L’instance a refusé la clé API (Paramètres › Connexions).',
    'requete_trop_longue': 'Demande trop longue.',
}


# ------------------------------------------------------------------------------------------------ adaptateur (registre ``connexions5652``)
class Adaptateur(Adapter):
    """API Docassemble de l'instance réglée ; clé lue au coffre au dernier moment, en en-tête seulement ; aucune redirection suivie."""
    provider = PROVIDER
    version = '1'

    @property
    def base(self):
        url = str(self.ctx.params.get('base_url') or '').strip().rstrip('/')
        if not re.fullmatch(r'https?://[A-Za-z0-9.\-]+(?::\d{1,5})?(?:/[A-Za-z0-9._~\-/]*)?', url):
            raise Stop('adresse_instance_invalide')
        return url

    def headers(self):
        return {'X-API-Key': self.ctx.secret('api_key')}

    def identity(self):
        u = self.request('GET', '/api/user')
        if not isinstance(u, dict):
            raise Stop('reponse_fournisseur_invalide')
        return {'compte': str(u.get('email') or '')[:160], 'droits': [str(x)[:40] for x in (u.get('privileges') or [])][:10]}

    def paquets(self):
        out = self.request('GET', '/api/package')
        return out if isinstance(out, list) else []

    def nouvelle_session(self, entretien):
        out = self.request('GET', '/api/session/new?' + urlencode({'i': entretien}))
        if not isinstance(out, dict) or not out.get('session'):
            raise Stop('reponse_fournisseur_invalide')
        return out

    def question(self, entretien, session, secret=''):
        q = {'i': entretien, 'session': session}
        if secret:
            q['secret'] = secret
        out = self.request('GET', '/api/session/question?' + urlencode(q))
        return out if isinstance(out, dict) else {}

    def poser(self, entretien, session, secret, variables, question_name='', event_list=None):
        corps = {'i': entretien, 'session': session, 'variables': variables}
        if secret:
            corps['secret'] = secret
        if question_name:
            corps['question_name'] = question_name
        if event_list:
            corps['event_list'] = event_list
        out = self.request('POST', '/api/session', body=corps)
        return out if isinstance(out, dict) else {}

    def variables(self, entretien, session, secret=''):
        q = {'i': entretien, 'session': session}
        if secret:
            q['secret'] = secret
        out = self.request('GET', '/api/session?' + urlencode(q))
        return out if isinstance(out, dict) else {}

    def cap_questionnaire_read(self, p):
        """Qualification de la capacité (lecture sans effet) : nombre de paquets installés lisibles avec cette clé."""
        return {'paquets': len(self.paquets()), 'source': 'Docassemble', 'limites': 'lecture des paquets installés seulement'}

    def cap_questionnaire_session(self, p):
        """Qualification sans effet : compte de la clé relu ; une session ne s'ouvre que depuis un dossier, pour un questionnaire approuvé."""
        return {**self.identity(), 'source': 'Docassemble', 'limites': 'aucune session ouverte par la qualification'}

    def supprimer(self, entretien, session):
        self.request('DELETE', '/api/session?' + urlencode({'i': entretien, 'session': session}), raw=True)


def enregistrer():
    """Inscrit l'adaptateur au registre des adaptateurs (appelé par ``connexions5652`` avec la fiche) ; idempotent."""
    from . import adaptateurs5652
    adaptateurs5652.ADAPTERS.setdefault(PROVIDER, Adaptateur)


# ------------------------------------------------------------------------------------------------ schéma, connexion, idempotence
def ensure_schema(desk):
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()


def message(code):
    return MESSAGES.get(code, 'Demande refusée.')


def connexion(desk):
    """Connexion du cabinet (une seule, propriétaire « cabinet ») ou ``None`` : aucune connexion personnelle n'est utilisée ici."""
    from . import connexions5652 as CX
    CX.ensure_schema(desk)
    return desk.db.execute("SELECT * FROM connexions5652 WHERE provider=? AND owner='cabinet' AND disconnected=0 ORDER BY updated DESC LIMIT 1",
                           (PROVIDER,)).fetchone()


def capacite_active(row, cap):
    try:
        return bool(json.loads(row['caps_json'] or '{}').get(cap, {}).get('enabled'))
    except (ValueError, TypeError):
        return False


def configure(desk, cap='questionnaire.session'):
    """Vrai si la connexion du cabinet existe, a sa clé, a passé un test réel et si la capacité demandée est activée."""
    row = connexion(desk)
    if not row or not row['last_test'] or row['last_error']:
        return False
    return capacite_active(row, cap)


def _adaptateur(desk, cap):
    from . import connexions5652 as CX
    enregistrer()
    row = connexion(desk)
    if not row or not capacite_active(row, cap):
        raise Stop('non_configure')
    return CX.adapter(desk, row)


def _distant(fn, *args, **kw):
    """Appel à l'instance : erreurs traduites en codes stables, sans adresse ni secret."""
    try:
        return fn(*args, **kw)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('http_401', 'http_403'):
            raise Stop('acces_refuse_instance') from None
        if code in ('adresse_instance_invalide', 'secret_manquant', 'https_obligatoire', 'url_invalide'):
            raise Stop('non_configure') from None
        raise Stop('instance_indisponible') from None


def _executer(desk, compte, cle, parametres, fn):
    cle = str(cle or '')
    if not CLE.match(cle):
        raise Stop('cle_requise')
    trace = hashlib.sha256(json.dumps(parametres, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    row = desk.db.execute('SELECT empreinte, etat, resultat FROM docassemble56117_ops WHERE acteur=? AND cle=?', (compte, cle)).fetchone()
    if row:
        if row[0] != trace:
            raise Stop('cle_reutilisee')
        if row[1] == 'fait':
            return {**json.loads(row[2]), 'rejoue': True}
        raise Stop('operation_en_cours')
    desk.db.execute("INSERT INTO docassemble56117_ops(acteur,cle,empreinte,etat,le) VALUES(?,?,?,'en_cours',?)", (compte, cle, trace, desk.now()))
    desk.db.commit()
    try:
        out = fn()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        desk.db.execute('DELETE FROM docassemble56117_ops WHERE acteur=? AND cle=?', (compte, cle))
        desk.db.commit()
        raise
    desk.db.execute("UPDATE docassemble56117_ops SET etat='fait', resultat=? WHERE acteur=? AND cle=?", (json.dumps(out, ensure_ascii=False, default=str), compte, cle))
    desk.db.commit()
    return out


def _acteur(acteur):
    from .acces5697 import acteur_de
    return acteur_de(acteur)


# ------------------------------------------------------------------------------------------------ approbation (administrateur)
def _empreinte(entretien, paquet, version, origine, variables):
    return hashlib.sha256(json.dumps({'entretien': entretien, 'paquet': paquet, 'version': version, 'origine': origine, 'variables': sorted(variables)},
                                     sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _paquet_installe(ad, paquet):
    """Paquet tel qu'installé sur l'instance (version, type, dépôt, branche) ; lève si absent ou illisible."""
    try:
        liste = ad.paquets()
    except Stop as ex:
        if str(ex).split(':')[0] in ('http_401', 'http_403'):
            raise Stop('version_non_verifiable') from None
        raise
    for p in liste:
        if isinstance(p, dict) and p.get('name') == paquet:
            origine = {k: str(p.get(k) or '')[:300] for k in ('type', 'git_url', 'branch', 'zip_file_number') if p.get(k) not in (None, '')}
            return str(p.get('version') or ''), origine
    raise Stop('paquet_absent')


def variables_admises():
    from .questionnaire56117 import CALCULEES, ZONES
    return tuple(k for k in ZONES if k not in CALCULEES)


def approuver(desk, acteur, entretien, titre, variables, relu, cle):
    """Approbation par un administrateur : version installée relue sur l'instance et figée par une empreinte. Aucun YAML reçu ni stocké."""
    a = _acteur(acteur)
    if a.role != 'administrateur':
        raise Stop('role_insuffisant')
    entretien = str(entretien or '').strip()
    m = ENTRETIEN.fullmatch(entretien)
    if not m:
        raise Stop('entretien_invalide')
    titre = re.sub(r'\s+', ' ', str(titre or '')).strip()
    if not titre or len(titre) > 120:
        raise Stop('titre_invalide')
    if relu is not True:
        raise Stop('relecture_requise')
    admises = variables_admises()
    variables = sorted({str(v) for v in (variables or []) if str(v) in admises})
    ensure_schema(desk)
    ad = _adaptateur(desk, 'questionnaire.read')

    def faire():
        version, origine = _paquet_ou_erreur(ad, m.group(1))
        empreinte = _empreinte(entretien, m.group(1), version, origine, variables)
        quand, qid = desk.now(), uuid.uuid4().hex
        desk.db.execute("UPDATE docassemble56117_questionnaires SET etat='remplace', revision=revision+1 WHERE entretien=? AND etat='approuve'", (entretien,))
        desk.db.execute('INSERT INTO docassemble56117_questionnaires(id,entretien,titre,paquet,version_paquet,origine,variables,empreinte,approuve_par,approuve_le) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?)', (qid, entretien, titre, m.group(1), version, json.dumps(origine, sort_keys=True), json.dumps(variables),
                                                        empreinte, a.compte, quand))
        desk.db.commit()
        desk.audit('docassemble56117_approuve', {'questionnaire': qid, 'entretien': entretien, 'version': version, 'empreinte': empreinte, 'par': a.compte})
        return {'id': qid, 'version_paquet': version, 'empreinte': empreinte,
                'message': 'Questionnaire approuvé (paquet %s, version %s ; empreinte %s…).' % (m.group(1), version or '?', empreinte[:12])}
    return _executer(desk, a.compte, cle, {'op': 'approuver', 'i': entretien, 't': titre, 'v': variables}, faire)


def _paquet_ou_erreur(ad, paquet):
    """``_paquet_installe`` avec les erreurs de transport traduites comme pour tout appel à l'instance."""
    try:
        return _paquet_installe(ad, paquet)
    except Stop as ex:
        if str(ex) in ('version_non_verifiable', 'paquet_absent'):
            raise
        code = str(ex).split(':')[0]
        if code in ('adresse_instance_invalide', 'secret_manquant', 'https_obligatoire', 'url_invalide'):
            raise Stop('non_configure') from None
        raise Stop('instance_indisponible') from None


def retirer(desk, acteur, qid, version, cle):
    a = _acteur(acteur)
    if a.role != 'administrateur':
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM docassemble56117_questionnaires WHERE id=?', (str(qid or ''),)).fetchone()
    if not row:
        raise Stop('introuvable')

    def faire():
        cur = desk.db.execute("UPDATE docassemble56117_questionnaires SET etat='retire', retire_par=?, retire_le=?, revision=revision+1 WHERE id=? AND revision=? "
                              "AND etat='approuve'", (a.compte, desk.now(), row['id'], int(version or 0)))
        if not cur.rowcount:
            raise Stop('version_perimee')
        desk.db.commit()
        desk.audit('docassemble56117_retire', {'questionnaire': row['id'], 'par': a.compte})
        return {'id': row['id'], 'message': 'Questionnaire retiré : il ne peut plus être lancé.'}
    return _executer(desk, a.compte, cle, {'op': 'retirer', 'q': row['id'], 'v': version}, faire)


def approuves(desk):
    ensure_schema(desk)
    return [dict(r) for r in desk.db.execute("SELECT * FROM docassemble56117_questionnaires WHERE etat='approuve' ORDER BY titre LIMIT 50")]


def _verifier_version(ad, q):
    version, origine = _paquet_ou_erreur(ad, q['paquet'])
    if _empreinte(q['entretien'], q['paquet'], version, origine, json.loads(q['variables'] or '[]')) != q['empreinte']:
        raise Stop('version_modifiee')


# ------------------------------------------------------------------------------------------------ sessions (avocat)
def _coffre(desk, sid):
    return Path(desk.c['state_dir']) / 'vault' / 'docassemble56117' / (re.sub(r'[^a-f0-9]', '', sid) + '.secret')


def _secret(desk, sid):
    from .common import read_secret
    p = _coffre(desk, sid)
    return read_secret(str(p)) if p.is_file() else ''


def _texte(valeur, limite):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]*>', ' ', str(valeur or ''))).strip()[:limite]


def normaliser_question(q):
    """Question de l'instance réduite à ce que la vue native sait afficher ; tout le reste est « non pris en charge » (rien n'est deviné)."""
    q = q if isinstance(q, dict) else {}
    t = str(q.get('questionType') or '')
    base = {'type': t, 'texte': _texte(q.get('questionText'), 600), 'sous_texte': _texte(q.get('subquestionText'), 2000),
            'question_name': str(q.get('questionName') or '')[:200], 'event_list': [str(x)[:200] for x in (q.get('event_list') or [])][:20]}
    if t in FIN:
        return {**base, 'fin': True, 'pris_en_charge': True, 'champs': []}
    champs = []
    if t == 'fields':
        for f in q.get('fields') or []:
            if not isinstance(f, dict):
                continue
            nom = f.get('variable_name')
            if not nom:
                continue                       # note ou texte sans variable : seulement affiché par l'instance
            dt = str(f.get('datatype') or 'text')
            if not isinstance(nom, str) or not VARIABLE.fullmatch(nom) or dt not in TYPES_CHAMP:
                return {**base, 'fin': False, 'pris_en_charge': False, 'champs': []}
            choix = []
            for c in f.get('choices') or []:
                if isinstance(c, dict) and isinstance(c.get('value'), (str, int)):
                    choix.append({'valeur': str(c['value'])[:200], 'libelle': _texte(c.get('label') or c['value'], 200)})
            if TYPES_CHAMP[dt] == 'choix' and not choix:
                return {**base, 'fin': False, 'pris_en_charge': False, 'champs': []}
            champs.append({'nom': nom, 'libelle': _texte(f.get('label') or nom, 300), 'type': TYPES_CHAMP[dt], 'choix': choix[:50],
                           'requis': f.get('required', True) is not False})
    if not champs:
        return {**base, 'fin': False, 'pris_en_charge': False, 'champs': []}
    return {**base, 'fin': False, 'pris_en_charge': True, 'champs': champs[:40]}


def _session(desk, a, sid):
    """Session du compte, sur un dossier qu'il voit encore ; sinon le même 404 neutre (un identifiant seul n'ouvre rien)."""
    from . import acces5697
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM docassemble56117_sessions WHERE id=?', (str(sid or '')[:40],)).fetchone()
    if not row or row['compte'] != a.compte:
        raise Stop('introuvable')
    try:
        acces5697.exiger(desk, a, dossier_id=row['matter'])
    except Stop as ex:
        if str(ex) == 'controle_acces_indisponible':
            raise
        raise Stop('introuvable') from None
    return dict(row)


def _questionnaire(desk, qid):
    row = desk.db.execute('SELECT * FROM docassemble56117_questionnaires WHERE id=?', (str(qid or ''),)).fetchone()
    if not row:
        raise Stop('introuvable')
    if row['etat'] != 'approuve':
        raise Stop('questionnaire_retire')
    return dict(row)


def _maj(desk, sid, **champs):
    champs['maj_le'] = desk.now()
    desk.db.execute('UPDATE docassemble56117_sessions SET %s, revision=revision+1 WHERE id=?' % ', '.join(k + '=?' for k in champs), tuple(champs.values()) + (sid,))
    desk.db.commit()


def _apres_question(desk, sid, brut):
    q = normaliser_question(brut)
    etat = 'termine' if q['fin'] else ('en_cours' if q['pris_en_charge'] else 'non_pris_en_charge')
    _maj(desk, sid, question=json.dumps(q, ensure_ascii=False), etat=etat)
    return q, etat


def _garde_sortie(desk, a, dossier):
    """5.6.118 (audit B11) : politique de sortie du cabinet relue juste avant chaque échange qui porte des données du dossier."""
    from . import data_policy5689 as dp
    dp.exiger(desk.c, 'outil_mcp', PROVIDER, finalite='questionnaire_document', dossiers=(dossier,) if dossier else (),
              labels=('dossier', 'documents'), acteur=a.compte, role=a.role)


def lancer(desk, acteur, mid, qid, cle):
    """Nouvelle session d'un questionnaire APPROUVÉ (version relue), valeurs connues du dossier transmises pour les variables déclarées."""
    from . import questionnaire56117 as Q
    a, did, _dossier = Q._acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    q = _questionnaire(desk, qid)
    ad = _adaptateur(desk, 'questionnaire.session')
    et = Q.etat(desk, a, did)
    connues = {v['cle']: v['affichage'] for v in et['champs'] if v['cle'] in json.loads(q['variables'] or '[]') and v['valeur']}

    def faire():
        _garde_sortie(desk, a, did)
        _verifier_version(ad, q)
        nouv = _distant(ad.nouvelle_session, q['entretien'])
        sid = uuid.uuid4().hex
        secret = str(nouv.get('secret') or '')
        if secret:
            from .vault567 import write
            write(_coffre(desk, sid), secret)
        quand = desk.now()
        desk.db.execute("INSERT INTO docassemble56117_sessions(id,matter,compte,questionnaire_id,entretien,empreinte,session_distante,chiffree,etat,cree_le,maj_le) "
                        "VALUES(?,?,?,?,?,?,?,?,'en_cours',?,?)", (sid, did, a.compte, q['id'], q['entretien'], q['empreinte'], str(nouv['session'])[:200],
                                                                   int(bool(nouv.get('encrypted'))), quand, quand))
        desk.db.commit()
        brut = _distant(ad.poser, q['entretien'], nouv['session'], secret, connues) if connues else _distant(ad.question, q['entretien'], nouv['session'], secret)
        question, etat = _apres_question(desk, sid, brut)
        desk.audit('docassemble56117_session', {'session': sid, 'dossier': did, 'questionnaire': q['id'], 'transmis': sorted(connues), 'par': a.compte})
        return {'session': sid, 'etat': etat, 'question': question, 'transmis': sorted(connues),
                'message': 'Questionnaire ouvert sur l’instance%s.' % (' (valeurs connues transmises : %d)' % len(connues) if connues else '')}
    return _executer(desk, a.compte, cle, {'op': 'lancer', 'd': did, 'q': q['id']}, faire)


def _valeur(champ, brut):
    if champ['type'] == 'oui_non':
        if brut in (True, 'oui', 'true', 'on', '1'):
            return True
        if brut in (False, 'non', 'false', '0'):
            return False
        raise Stop('reponse_invalide')
    texte = str(brut if brut is not None else '').strip()
    if not texte:
        if champ['requis']:
            raise Stop('reponse_invalide')
        return ''
    if len(texte) > 2000 or any(ord(c) < 32 and c not in '\n\t' for c in texte):
        raise Stop('reponse_invalide')
    if champ['type'] == 'nombre':
        if not re.fullmatch(r'-?\d{1,12}(?:[.,]\d{1,4})?', texte):
            raise Stop('reponse_invalide')
        return float(texte.replace(',', '.')) if re.search(r'[.,]', texte) else int(texte)
    if champ['type'] == 'date' and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', texte):
        raise Stop('reponse_invalide')
    if champ['type'] == 'choix' and texte not in {c['valeur'] for c in champ['choix']}:
        raise Stop('reponse_invalide')
    return texte


def repondre(desk, acteur, sid, reponses, version, cle):
    """Réponses à la question COURANTE (variables de cette question seulement, typées), transmises à l'instance ; question suivante relue."""
    a = _acteur(acteur)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    s = _session(desk, a, sid)
    if s['etat'] != 'en_cours':
        raise Stop('session_terminee')
    if int(version or 0) != s['revision']:
        raise Stop('version_perimee')
    q = _questionnaire(desk, s['questionnaire_id'])
    question = json.loads(s['question'] or '{}')
    champs = {c['nom']: c for c in question.get('champs') or []}
    reponses = reponses if isinstance(reponses, dict) else {}
    if set(reponses) - set(champs):
        raise Stop('variable_inconnue')
    variables = {nom: _valeur(c, reponses.get(nom)) for nom, c in champs.items()}
    ad = _adaptateur(desk, 'questionnaire.session')

    def faire():
        _garde_sortie(desk, a, s['matter'])
        _verifier_version(ad, q)
        brut = _distant(ad.poser, s['entretien'], s['session_distante'], _secret(desk, s['id']), variables, question.get('question_name', ''),
                        question.get('event_list'))
        if not brut.get('questionType'):
            brut = _distant(ad.question, s['entretien'], s['session_distante'], _secret(desk, s['id']))
        nouvelle, etat = _apres_question(desk, s['id'], brut)
        return {'session': s['id'], 'etat': etat, 'question': nouvelle, 'message': 'Réponse transmise à l’instance.'}
    return _executer(desk, a.compte, cle, {'op': 'repondre', 's': s['id'], 'r': s['revision'], 'v': variables}, faire)


def reprendre(desk, acteur, sid, cle):
    """Variables de la session relues sur l'instance ; seules les variables déclarées à l'approbation, de type simple, sont reprises et
    deviennent une source du formulaire natif (jamais une réponse de l'avocat)."""
    a = _acteur(acteur)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    s = _session(desk, a, sid)
    if s['etat'] == 'supprimee':
        raise Stop('session_terminee')
    q = _questionnaire(desk, s['questionnaire_id'])
    declarees = json.loads(q['variables'] or '[]')
    ad = _adaptateur(desk, 'questionnaire.session')

    def faire():
        _garde_sortie(desk, a, s['matter'])
        _verifier_version(ad, q)
        brut = _distant(ad.variables, s['entretien'], s['session_distante'], _secret(desk, s['id']))
        reprises = {}
        for k in declarees:
            v = brut.get(k)
            if isinstance(v, bool):
                reprises[k] = 'oui' if v else 'non'
            elif isinstance(v, (str, int, float)) and str(v).strip():
                reprises[k] = str(v).strip()[:4000]
        quand = desk.now()
        desk.db.execute('INSERT OR REPLACE INTO docassemble56117_resultats(session_id,matter,questionnaire_id,titre,empreinte,variables,lu_par,lu_le) '
                        'VALUES(?,?,?,?,?,?,?,?)', (s['id'], s['matter'], q['id'], q['titre'], q['empreinte'], json.dumps(reprises, ensure_ascii=False), a.compte, quand))
        desk.db.commit()
        _maj(desk, s['id'], etat='repris')
        desk.audit('docassemble56117_repris', {'session': s['id'], 'dossier': s['matter'], 'variables': sorted(reprises), 'par': a.compte})
        return {'session': s['id'], 'reprises': sorted(reprises), 'message': '%d réponse(s) reprise(s) comme source du formulaire.' % len(reprises)}
    return _executer(desk, a.compte, cle, {'op': 'reprendre', 's': s['id'], 'r': s['revision']}, faire)


def supprimer_session(desk, acteur, sid, cle):
    """Suppression de la session SUR L'INSTANCE, sur geste explicite de l'avocat ; les réponses déjà reprises restent dans AxiorHub."""
    a = _acteur(acteur)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    s = _session(desk, a, sid)
    if s['etat'] == 'supprimee':
        return {'session': s['id'], 'message': 'Session déjà supprimée.', 'rejoue': True}
    ad = _adaptateur(desk, 'questionnaire.session')

    def faire():
        _distant(ad.supprimer, s['entretien'], s['session_distante'])
        p = _coffre(desk, s['id'])
        if p.is_file():
            p.unlink()                         # secret d'une session supprimée sur l'instance : plus d'usage
        _maj(desk, s['id'], etat='supprimee', question='{}')
        desk.audit('docassemble56117_session_supprimee', {'session': s['id'], 'dossier': s['matter'], 'par': a.compte})
        return {'session': s['id'], 'message': 'Session supprimée sur l’instance. Les réponses reprises restent dans le dossier.'}
    return _executer(desk, a.compte, cle, {'op': 'supprimer', 's': s['id']}, faire)


def valeurs_dossier(desk, did):
    """Pour ``questionnaire56117.candidats`` : (champ, valeur, détail de source) des réponses reprises du dossier (dernière lecture par session)."""
    ensure_schema(desk)
    out = []
    for r in desk.db.execute('SELECT * FROM docassemble56117_resultats WHERE matter=? ORDER BY lu_le DESC LIMIT 5', (did,)):
        detail = '« %s », version approuvée %s…, lu le %s' % (r['titre'], r['empreinte'][:8], str(r['lu_le'])[:10])
        for k, v in json.loads(r['variables'] or '{}').items():
            out.append((k, v, detail))
    return out


def sessions(desk, did, compte):
    ensure_schema(desk)
    return [dict(r) for r in desk.db.execute('SELECT * FROM docassemble56117_sessions WHERE matter=? AND compte=? ORDER BY cree_le DESC LIMIT 5', (did, compte))]


# ------------------------------------------------------------------------------------------------ interface
def _cle():
    return uuid.uuid4().hex


def _formulaire(route, corps, bouton, secondaire=False, confirmer=''):
    return ('<form class="d97-form q117-form" data-d97-api="%s" data-d97-apres="recharger"%s novalidate><input type="hidden" name="cle" value="%s">%s'
            '<div class="q117-actions"><button class="ax-btn%s" type="submit">%s</button><span class="d97-statut" role="status" aria-live="polite"></span>'
            '</div></form>') % (e(PREFIXE + route, quote=True), (' data-q117-confirmer="%s"' % e(confirmer, quote=True)) if confirmer else '', _cle(), corps,
                                ' ghost' if secondaire else '', e(bouton))


def _champ_html(c, sid):
    ident = 'da117-%s-%s' % (sid[:8], c['nom'])
    nom = 'reponses.' + c['nom']
    if c['type'] == 'oui_non':
        champ = '<select id="%s" name="%s"><option value="">Choisir…</option><option value="oui">Oui</option><option value="non">Non</option></select>' % (ident, nom)
    elif c['type'] == 'choix':
        champ = '<select id="%s" name="%s"><option value="">Choisir…</option>%s</select>' % (
            ident, nom, ''.join('<option value="%s">%s</option>' % (e(x['valeur'], quote=True), e(x['libelle'])) for x in c['choix']))
    elif c['type'] == 'zone':
        champ = '<textarea id="%s" name="%s" rows="3" maxlength="2000"></textarea>' % (ident, nom)
    else:
        champ = '<input id="%s" name="%s" type="%s" maxlength="200">' % (ident, nom, {'date': 'date', 'nombre': 'text'}.get(c['type'], 'text'))
    return '<div class="q117-q"><label for="%s">%s%s</label>%s</div>' % (ident, e(c['libelle']), '' if c['requis'] else ' (facultatif)', champ)


def panneau_html(desk, prefix, et):
    """Panneau facultatif de la vue ``mission-conseil`` : rien si Docassemble n'est pas réglé ou si aucun questionnaire n'est approuvé."""
    if not configure(desk):
        return ''
    qs = approuves(desk)
    if not qs:
        return ''
    mid = et['dossier']
    corps = ['<section class="q117-bloc q117-da" aria-labelledby="q117-t-da"><h3 id="q117-t-da">Questionnaire long (Docassemble)</h3>'
             '<p class="ax-muted">Facultatif. Les réponses reprises deviennent une source du formulaire ci-dessus ; elles ne remplacent jamais vos '
             'réponses. Seuls les questionnaires approuvés par un administrateur, en version figée, peuvent être lancés.</p>']
    if et['peut_agir']:
        opts = ''.join('<option value="%s">%s</option>' % (e(q['id'], quote=True), e(q['titre'])) for q in qs)
        corps.append(_formulaire('lancer', '<input type="hidden" name="d" value="%s"><label for="da117-q">Questionnaire<select id="da117-q" name="questionnaire">%s'
                                 '</select></label>' % (e(mid, quote=True), opts), 'Ouvrir le questionnaire', secondaire=True))
    for s in sessions(desk, mid, et['compte']):
        q = json.loads(s['question'] or '{}')
        bloc = ['<article class="q117-da-session"><p><strong>%s</strong> — %s</p>' % (e(next((x['titre'] for x in qs if x['id'] == s['questionnaire_id']), 'Questionnaire')),
                                                                                 e(ETATS.get(s['etat'], s['etat'])))]
        if s['etat'] == 'en_cours' and q.get('champs'):
            texte = ''.join('<p>%s</p>' % e(t) for t in (q.get('texte'), q.get('sous_texte')) if t)
            bloc.append(_formulaire('repondre', '<input type="hidden" name="session" value="%s"><input type="hidden" name="version" value="%d">%s%s' % (
                e(s['id'], quote=True), s['revision'], texte, ''.join(_champ_html(c, s['id']) for c in q['champs'])), 'Répondre'))
        elif s['etat'] == 'non_pris_en_charge':
            bloc.append('<p class="q117-note" role="note">Cette question de l’instance n’a pas une forme prise en charge par AxiorHub : terminez-la sur l’instance, '
                        'puis reprenez les réponses.</p>')
        if s['etat'] in ('en_cours', 'termine', 'non_pris_en_charge', 'repris'):
            bloc.append(_formulaire('reprendre', '<input type="hidden" name="session" value="%s">' % e(s['id'], quote=True), 'Reprendre les réponses', secondaire=True))
            bloc.append(_formulaire('supprimer', '<input type="hidden" name="session" value="%s">' % e(s['id'], quote=True), 'Supprimer la session sur l’instance',
                                    secondaire=True, confirmer='Supprimer cette session sur l’instance Docassemble ? Les réponses déjà reprises restent dans AxiorHub.'))
        bloc.append('</article>')
        corps.append(''.join(bloc))
    corps.append('</section>')
    return ''.join(corps)


def section_html(desk, prefix, owner, role):
    """Paramètres › Connexions : questionnaires Docassemble approuvés (version figée) ; approbation et retrait par l'administrateur."""
    ensure_schema(desk)
    row = connexion(desk)
    if row and row['last_test'] and not row['last_error']:
        etat = 'Connexion testée le %s.' % e(str(row['last_test'])[:16].replace('T', ' '))
    elif row:
        etat = 'Connexion enregistrée, pas encore testée avec succès : utilisez « Tester » sur la fiche Docassemble.'
    else:
        etat = ('Aucune instance réglée : le formulaire natif suffit. Pour une instance existante, réglez la fiche « Docassemble » (Paramètres › '
                'Connexions API, famille « Questionnaires »).')
    lignes = []
    for q in approuves(desk):
        retirer_html = ''
        if role == 'administrateur':
            retirer_html = _formulaire('retirer', '<input type="hidden" name="questionnaire" value="%s"><input type="hidden" name="version" value="%d">' % (
                e(q['id'], quote=True), q['revision']), 'Retirer', secondaire=True)
        lignes.append('<li><strong>%s</strong> <code>%s</code><br><span class="ax-muted">paquet %s, version %s · empreinte %s… · approuvé par %s le %s · '
                      'variables reprises : %s</span>%s</li>' % (e(q['titre']), e(q['entretien']), e(q['paquet']), e(q['version_paquet'] or '?'), e(q['empreinte'][:12]),
                                                                e(q['approuve_par']), e(str(q['approuve_le'])[:10]), e(', '.join(json.loads(q['variables'] or '[]')) or 'aucune'),
                                                                retirer_html))
    form = ''
    if role == 'administrateur' and row:
        from .questionnaire56117 import PAR_CLE
        cases = ''.join('<label class="q117-case"><input type="checkbox" name="var_%s"> %s <code>%s</code></label>' % (k, e(PAR_CLE[k]['libelle']), e(k))
                        for k in variables_admises())
        form = ('<details><summary>Approuver un questionnaire de l’instance</summary>%s</details>' % _formulaire(
            'approuver', '<label for="da117-i">Nom de l’entretien sur l’instance<input id="da117-i" name="entretien" maxlength="200" '
            'placeholder="docassemble.cabinet:data/questions/mission.yml"></label><label for="da117-t">Titre<input id="da117-t" name="titre" maxlength="120"></label>'
            '<fieldset><legend>Variables reprises dans le formulaire (même nom côté Docassemble)</legend>%s</fieldset>'
            '<label class="q117-case"><input type="checkbox" name="relu"> J’ai relu ce questionnaire sur l’instance ; il y est installé par l’administrateur '
            'de l’instance (aucun fichier n’est transmis à AxiorHub).</label>' % cases, 'Approuver (version installée relue sur l’instance)'))
    # 5.6.121 (lot DA, DA1) : bouton direct vers la fiche (Paramètres › Connexions API, famille « Questionnaires », ancre de la carte)
    from . import docassemble_serveur56121 as DS
    regler = '<p class="da121-regler"><a class="ax-btn ghost" id="da121-regler-fiche" href="%s">Régler la connexion Docassemble</a></p>' % e(DS.lien_fiche(prefix), quote=True)
    installation = ''
    if role == 'administrateur':   # 5.6.121 (lot DA, DA2) : installation facultative sur le serveur ; aucun appel réseau ni écriture au rendu
        try:
            installation = DS.section_html(desk, prefix)
        except Exception:   # noqa: BLE001 — la section reste utilisable ; l'absence est dite
            installation = '<div class="da121-serveur"><p class="ax-alert" role="status">Installation de Docassemble : état indisponible pour le moment.</p></div>'
    return ('<section class="ax-card" id="docassemble56117"><h2>Questionnaires Docassemble (facultatif)</h2><p class="ax-muted">%s Seuls les questionnaires '
            'approuvés ici, en version figée, peuvent être lancés depuis un dossier ; un paquet modifié sur l’instance doit être réapprouvé. AxiorHub '
            'n’exécute aucun fichier de questionnaire. Connexion à qualifier (essayée contre un service simulé seulement).</p>%s'
            '<ul class="q117-approuves">%s</ul>%s%s</section>') % (etat, regler, ''.join(lignes) or '<li class="ax-muted">Aucun questionnaire approuvé.</li>',
                                                               form, installation)


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method != 'POST' or reste not in ECRITURES:
        return False
    return role == 'administrateur' if reste in ADMIN else role in ROLES_ACTION


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if reste not in ECRITURES or method != 'POST':
            raise Stop('introuvable')
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant')
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        d = check_post(env, auth)
        cle = d.get('cle')
        if reste == 'approuver':
            variables = d.get('variables') if isinstance(d.get('variables'), list) else [k[4:] for k, v in d.items() if k.startswith('var_') and v is True]
            return _json(approuver(desk, acteur, d.get('entretien'), d.get('titre'), variables, d.get('relu'), cle))
        if reste == 'retirer':
            return _json(retirer(desk, acteur, d.get('questionnaire'), d.get('version'), cle))
        if reste == 'lancer':
            return _json(lancer(desk, acteur, d.get('d'), d.get('questionnaire'), cle))
        if reste == 'repondre':
            return _json(repondre(desk, acteur, d.get('session'), d.get('reponses'), d.get('version'), cle))
        if reste == 'reprendre':
            return _json(reprendre(desk, acteur, d.get('session'), cle))
        return _json(supprimer_session(desk, acteur, d.get('session'), cle))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('dossier_reserve', 'dossier_absent', 'acteur_requis'):
            code = 'introuvable'
        return _json({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))
