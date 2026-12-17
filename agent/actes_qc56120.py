"""5.6.120 (lot QB, cahier Québec § 15.3 et § 10) : états d'un acte de procédure et circuit de dépôt choisi selon le dossier.

**États d'un acte**, distincts et justifiés, dans cet ordre : préparé → signé (si une signature est nécessaire) → signifié ou notifié → soumis
au greffe → **accepté** → justificatif conservé. Chaque état porte sa PREUVE (pièce, accusé ou envoi préparé, date, auteur) :

- signé : document signé (pièce du dossier) et date ;
- signifié ou notifié : mode (signification par huissier de justice, notification par moyen technologique avec bordereau d'envoi, autre mode
  approprié), preuve (procès-verbal ou rapport de signification, bordereau d'envoi, accusé de réception) et date — C.p.c., art. 110, 133, 134 ;
- soumis au greffe : circuit du dossier et preuve de SOUMISSION (envoi préparé avec ``envoi_portail56111`` dont la confirmation est
  enregistrée, ou pièce de confirmation de soumission) et date ;
- accepté : preuve d'ACCEPTATION distincte de la preuve de soumission (avis ou confirmation d'acceptation du greffe, acte portant la mention
  de son acceptation) et date. **Une soumission n'est jamais affichée ni enregistrée comme une acceptation** : sans preuve propre, refus ;
- justificatif conservé : pièce rangée dans le dossier.

Un retour en arrière exige un motif et est journalisé (``actes_qc56120_journal`` : rien n'est effacé, les preuves antérieures restent
lisibles). Aucun état n'est atteint sans le geste d'une personne ; l'IA ne fait passer aucun acte d'un état à l'autre.

**Circuit** (``circuit``) choisi selon le dossier (droit, province de la juridiction, juridiction, date d'introduction de l'instance du profil
territorial), jamais selon la langue ou l'adresse : Lexius (dossiers ouverts depuis le 1er décembre 2025, et ouverture d'un dossier) ou Greffe
numérique judiciaire du Québec (dossiers ouverts avant), chacun avec son périmètre, ses formats et ses restrictions, marqués « à revérifier »
quand l'annexe le dit. Ces portails n'ont AUCUNE API : AxiorHub prépare (``envoi_portail56111`` : texte exact, pièces du registre,
confirmation, accusé) et n'effectue aucun dépôt ; aucun portail n'est piloté (aucun écran qualifié) ; il n'y a pas de portail universel.
Dossier de droit français : portails français inchangés. Common law : aucun circuit pris en charge.

Tables additives ``actes_qc56120`` et ``actes_qc56120_journal`` (déclarées à l'export). Tout fonctionne IA en pause.
"""
from datetime import date, datetime, timezone as _tz
import json
import re
import uuid

from .common import Stop

ETATS = (('prepare', 'Préparé'), ('signe', 'Signé'), ('signifie', 'Signifié ou notifié'),
         ('soumis', 'Soumis au greffe — acceptation non constatée'), ('accepte', 'Accepté par le greffe'), ('justificatif', 'Justificatif conservé'))
LIBELLES = dict(ETATS)
ORDRE = [k for k, _ in ETATS]
MODES_NOTIFICATION = {'signification': 'Signification par huissier de justice', 'notification_technologique': 'Notification par moyen technologique '
                      '(bordereau d’envoi)', 'autre_mode': 'Autre mode approprié permettant de prouver la remise', 'sans_objet': 'Sans objet pour cet acte '
                      '(motif obligatoire)'}
NATURES_ACCEPTATION = {'avis_acceptation': 'Avis ou confirmation d’acceptation du greffe', 'acte_estampille': 'Acte portant la mention de son acceptation '
                       'par le greffe'}
VALIDEURS = ('administrateur', 'avocat')
ROLES = ('administrateur', 'avocat', 'assistant')
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,80}$')
DATE_LEXIUS = date(2025, 12, 1)

_SOURCES_PORTAILS = ['Conditions d’utilisation de Lexius et du Greffe numérique judiciaire du Québec (mise à jour indiquée : 2026-11-25), consultées le '
                     '2026-12-08', 'Page « action collective » de Québec.ca (mise à jour du 2026-09-10), consultée le 2026-12-08']
_COMMUN = ['Aucune API ni accès par logiciel tiers : portail web seulement ; le dépôt est fait par l’avocat lui-même.',
           'Authentification des avocats par le partenaire de connexion du Barreau du Québec, avec le courriel professionnel.',
           'Frais judiciaires payés en ligne par l’avocat ; AxiorHub ne paie rien.']
CIRCUITS = {
    'lexius': {'libelle': 'Lexius', 'portail': 'lexius',
               'perimetre': 'Cour supérieure, Cour du Québec et Tribunal des droits de la personne (restrictions pour la Cour d’appel) ; dossiers ouverts '
                            'depuis le 1er décembre 2025, et ouverture d’un dossier (réservée à l’avocat).',
               'formats': 'Actes de procédure en PDF ; pièces en PDF, images, audio ou vidéo, jusqu’à 1 Go par fichier.',
               'restrictions': _COMMUN,
               'a_reverifier': ['Généralisation à toutes les matières du dépôt par Lexius pour les dossiers ouverts depuis le 1er décembre 2025 : constatée '
                                'pour l’action collective seulement.', 'Restrictions propres à la Cour d’appel : non détaillées.'],
               'sources': _SOURCES_PORTAILS},
    'gnjq': {'libelle': 'Greffe numérique judiciaire du Québec', 'portail': 'gnjq',
             'perimetre': 'Cour supérieure, Cour du Québec et Tribunal des droits de la personne (restrictions pour la Cour d’appel) ; dossiers ouverts '
                          'avant le 1er décembre 2025.',
             'formats': 'PDF uniquement, 100 Mo au total par envoi.',
             'restrictions': _COMMUN,
             'a_reverifier': ['Maintien du Greffe numérique pour les dossiers ouverts avant le 1er décembre 2025 dans toutes les matières : à revérifier.',
                              'Restrictions propres à la Cour d’appel : non détaillées.'],
             'sources': _SOURCES_PORTAILS},
}
# 5.6.124 : portail officiel « Services judiciaires numériques » du ministère de la Justice (Lexius et Greffe numérique judiciaire du Québec),
# ouvert par l'avocat dans un nouvel onglet ; AxiorHub n'y envoie rien.
PORTAIL = 'https://lexius-gnjq.justice.gouv.qc.ca/fr/Accueil'
JURIDICTIONS_COUVERTES = ('cour superieure', 'cour du quebec', 'tribunal des droits de la personne')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS actes_qc56120(id TEXT PRIMARY KEY, matter TEXT NOT NULL, cle TEXT NOT NULL, titre TEXT NOT NULL, type_acte TEXT NOT NULL DEFAULT '',
  signature_requise INTEGER NOT NULL DEFAULT 1, circuit TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, preuves_json TEXT NOT NULL DEFAULT '{}',
  version INTEGER NOT NULL DEFAULT 1, cree_par TEXT NOT NULL, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, UNIQUE(matter, cle));
CREATE INDEX IF NOT EXISTS actes_qc56120_m ON actes_qc56120(matter, cree_le);
CREATE TABLE IF NOT EXISTS actes_qc56120_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, acte TEXT NOT NULL, matter TEXT NOT NULL, action TEXT NOT NULL,
  de TEXT NOT NULL DEFAULT '', vers TEXT NOT NULL DEFAULT '', preuve_json TEXT NOT NULL DEFAULT '{}', motif TEXT NOT NULL DEFAULT '', auteur TEXT NOT NULL,
  quand TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS actes_qc56120_journal_a ON actes_qc56120_journal(acte, id);
'''
EXPORT = (('procedure', 'actes_et_leurs_etats_quebec', 'actes_qc56120', 'desk.sqlite3', 'matter'),
          ('procedure', 'journal_des_etats_des_actes_quebec', 'actes_qc56120_journal', 'desk.sqlite3', 'matter'))

MESSAGES = {
    'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'validation_avocat_requise': 'Cette étape est réservée à un avocat ou à un administrateur.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'cle_reutilisee': 'Cette demande a déjà servi pour un autre contenu : rechargez la page.',
    'titre_requis': 'Indiquez le titre de l’acte.',
    'acte_introuvable': 'Acte introuvable dans ce dossier.',
    'version_perimee': 'L’acte a changé depuis l’affichage : rechargez la page. Rien n’a été modifié.',
    'etat_inconnu': 'État inconnu.',
    'etape_sautee': 'Les états se suivent dans l’ordre : préparé, signé (si nécessaire), signifié ou notifié, soumis au greffe, accepté, justificatif '
                    'conservé. Franchissez d’abord l’état précédent.',
    'preuve_requise': 'Chaque état porte sa preuve : indiquez la pièce (ou l’accusé) et la date.',
    'mode_notification_requis': 'Indiquez le mode : signification par huissier de justice, notification par moyen technologique, autre mode ou sans objet.',
    'motif_obligatoire': 'Indiquez un motif (trois caractères au moins).',
    'preuve_soumission_requise': 'Soumis au greffe : joignez la confirmation de soumission fournie par le portail (envoi préparé avec son accusé '
                                 'enregistré, ou pièce du dossier).',
    'envoi_introuvable': 'Envoi préparé introuvable pour ce dossier.',
    'envoi_non_transmis': 'Cet envoi préparé n’a pas encore été transmis ni confirmé par le portail : il ne prouve pas une soumission.',
    'preuve_acceptation_requise': 'Accepté : la preuve d’acceptation du greffe est obligatoire (avis ou confirmation d’acceptation, acte portant la mention '
                                  'de son acceptation). Une confirmation de soumission ne suffit pas.',
    'soumission_n_est_pas_acceptation': 'Cette pièce est la preuve de la soumission : elle ne prouve pas l’acceptation par le greffe. Joignez l’avis '
                                        'd’acceptation.',
    'nature_acceptation_requise': 'Précisez la nature de la preuve d’acceptation.',
    'piece_hors_dossier': 'Le justificatif doit être rangé dans le répertoire du dossier.',
    'retour_impossible': 'Un retour en arrière vise un état antérieur à l’état actuel.',
    'circuit_non_pris_en_charge': 'Aucun circuit de dépôt n’est pris en charge pour ce dossier.',
    'date_invalide': 'Date attendue au format AAAA-MM-JJ.',
    'date_future': 'La date d’une preuve ne peut pas être postérieure à aujourd’hui.',
}

_PRETS = set()


def _cle_schema(desk):
    return getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))


def ensure_schema(desk):
    cle = _cle_schema(desk)
    if cle in _PRETS:
        return
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


def _maintenant():
    return datetime.now(_tz.utc).isoformat(timespec='seconds')


def _plier(t):
    import unicodedata
    t = unicodedata.normalize('NFKD', str(t or '').replace('’', "'"))
    return ''.join(c for c in t if not unicodedata.combining(c)).lower()


# ------------------------------------------------------------------------------------------------ circuit du dossier
def circuit(desk, matter_id):
    """Circuit de dépôt du dossier : ``{'circuit': 'lexius'|'gnjq'|'fr'|'', 'motif', 'questions', ...}``. Lit le droit et le profil territorial
    (province de la juridiction, juridiction, date d'introduction de l'instance), jamais la langue ni l'adresse."""
    from . import delais_qc56120 as Q, profil56120 as P
    m = Q.moteur(desk, matter_id)
    if m['moteur'] == 'FR':
        return {'circuit': 'fr', 'libelle': 'Portails français (e-Barreau, Portalis)', 'motif': 'Dossier de droit français : portails français inchangés.',
                'questions': [], 'a_reverifier': []}
    if m['moteur'] != Q.TERRITOIRE:
        return {'circuit': '', 'libelle': '', 'motif': Q.MESSAGES[m['code']], 'questions': [], 'a_reverifier': [], 'code': m['code']}
    p = P.profil_dossier(desk, matter_id)
    if p.get('sans_juridiction'):
        return {'circuit': '', 'libelle': '', 'motif': 'Dossier de conseil sans juridiction : aucun dépôt au greffe.', 'questions': [], 'a_reverifier': []}
    if p.get('territoire') and p['territoire'] != 'QC':
        return {'circuit': '', 'libelle': '', 'motif': Q.MESSAGES['juridiction_hors_quebec'], 'questions': [], 'a_reverifier': [],
                'code': 'juridiction_hors_quebec'}
    questions = []
    if not p.get('territoire'):
        questions.append('Dans quelle province ou quel pays siège la juridiction ?')
    juri = _plier(p.get('juridiction'))
    if not juri:
        questions.append('Devant quelle juridiction le dossier est-il ou sera-t-il porté ?')
    elif 'cour d\'appel' in juri or 'cour d appel' in juri:
        return {'circuit': '', 'libelle': '', 'questions': questions, 'motif': 'Cour d’appel : les portails Lexius et Greffe numérique s’y appliquent avec '
                'des restrictions non détaillées — à revérifier ; déposez selon les directives de la Cour.', 'a_reverifier': ['Cour d’appel']}
    elif not any(x in juri for x in JURIDICTIONS_COUVERTES):
        return {'circuit': '', 'libelle': '', 'questions': questions, 'motif': 'Juridiction hors du périmètre connu de Lexius et du Greffe numérique '
                '(Cour supérieure, Cour du Québec, Tribunal des droits de la personne) : circuit à vérifier.', 'a_reverifier': ['Juridiction']}
    ouverture = str(p.get('date_introduction') or '')
    if not ouverture:
        questions.append('À quelle date le dossier de la cour a-t-il été ouvert (date d’introduction de l’instance) ? Elle choisit entre Lexius et le '
                         'Greffe numérique.')
    if questions:
        return {'circuit': '', 'libelle': '', 'motif': 'Circuit à déterminer : renseignez le profil territorial du dossier.', 'questions': questions,
                'a_reverifier': []}
    code = 'lexius' if date.fromisoformat(ouverture) >= DATE_LEXIUS else 'gnjq'
    c = CIRCUITS[code]
    motif = ('Dossier de la cour ouvert le %s, %s le 1er décembre 2025.' % (ouverture, 'depuis' if code == 'lexius' else 'avant'))
    return {'circuit': code, 'libelle': c['libelle'], 'motif': motif, 'questions': [], 'perimetre': c['perimetre'], 'formats': c['formats'], 'portail_url': PORTAIL,
            'restrictions': list(c['restrictions']), 'a_reverifier': list(c['a_reverifier']), 'sources': list(c['sources']),
            'droit_confirme': m['confirme']}


# ------------------------------------------------------------------------------------------------ actes et états
def _acteur(acteur):
    from .acces5697 import acteur_de
    return acteur_de(acteur)


def _dossier(desk, a, matter_id):
    from .juridiction56120 import _acces_dossier
    return _acces_dossier(desk, a.compte, a.role, matter_id)


def _texte(v, maxi):
    return re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()[:maxi]


def _jour(v):
    t = str(v or '').strip()
    try:
        d = date.fromisoformat(t[:10])
    except ValueError:
        raise Stop('date_invalide') from None
    if d > date.today():
        raise Stop('date_future')
    return d.isoformat()


def _ligne(desk, mid, ident):
    row = desk.db.execute('SELECT * FROM actes_qc56120 WHERE id=? AND matter=?', (str(ident or ''), mid)).fetchone()
    if not row:
        raise Stop('acte_introuvable')
    return row


def _journal(desk, acte, mid, action, de, vers, preuve, motif, auteur):
    desk.db.execute('INSERT INTO actes_qc56120_journal(acte,matter,action,de,vers,preuve_json,motif,auteur,quand) VALUES(?,?,?,?,?,?,?,?,?)',
                    (acte, mid, action, de, vers, json.dumps(preuve or {}, ensure_ascii=False), motif, auteur, _maintenant()))


def vue(desk, row):
    out = {k: row[k] for k in row.keys() if k != 'preuves_json'}
    out['preuves'] = json.loads(row['preuves_json'] or '{}')
    out['etat_libelle'] = LIBELLES.get(row['etat'], row['etat'])
    out['accepte'] = ORDRE.index(row['etat']) >= ORDRE.index('accepte') if row['etat'] in ORDRE else False
    out['suivant'] = suivant(row)
    out['journal'] = [dict(j) | {'preuve': json.loads(j['preuve_json'] or '{}')} for j in
                      desk.db.execute('SELECT * FROM actes_qc56120_journal WHERE acte=? ORDER BY id', (row['id'],))]
    for j in out['journal']:
        j.pop('preuve_json', None)
    return out


def suivant(row):
    """État suivant attendu (la signature est sautée si elle n'est pas nécessaire) ; ``''`` au dernier état."""
    i = ORDRE.index(row['etat'])
    if i + 1 >= len(ORDRE):
        return ''
    nxt = ORDRE[i + 1]
    if nxt == 'signe' and not row['signature_requise']:
        nxt = ORDRE[i + 2]
    return nxt


def creer(desk, acteur, matter_id, data):
    """Acte préparé (état initial) : titre, type d'acte (terme repris tel quel, jamais renommé), signature nécessaire ou non, pièce éventuelle."""
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    cle = str(data.get('cle') or '')
    if not CLE.fullmatch(cle):
        raise Stop('cle_requise')
    titre = _texte(data.get('titre'), 200)
    if not titre:
        raise Stop('titre_requis')
    row = desk.db.execute('SELECT * FROM actes_qc56120 WHERE matter=? AND cle=?', (mid, cle)).fetchone()
    if row:
        if row['titre'] != titre:
            raise Stop('cle_reutilisee')
        return {**vue(desk, row), 'rejoue': True}
    sig = data.get('signature_requise', True)
    sig = 1 if (sig is True or str(sig).lower() in ('1', 'true', 'on', 'oui')) else 0
    c = circuit(desk, mid)
    preuve = {'piece': _texte(data.get('piece'), 400), 'auteur': a.compte, 'date': date.today().isoformat()}
    ident, quand = 'aq-' + uuid.uuid4().hex[:20], _maintenant()
    from .pause5629 import checkpoint
    checkpoint(desk)
    desk.db.execute('INSERT INTO actes_qc56120(id,matter,cle,titre,type_acte,signature_requise,circuit,etat,preuves_json,cree_par,cree_le,maj_le) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (ident, mid, cle, titre, _texte(data.get('type_acte'), 120), sig, c.get('circuit') or '', 'prepare',
                                                        json.dumps({'prepare': preuve}, ensure_ascii=False), a.compte, quand, quand))
    _journal(desk, ident, mid, 'creation', '', 'prepare', preuve, '', a.compte)
    desk.db.commit()
    desk.audit('actes_qc56120_cree', {'matter': mid, 'acte': ident, 'circuit': c.get('circuit') or '', 'owner': a.compte})
    return {**vue(desk, _ligne(desk, mid, ident)), 'rejoue': False, 'message': 'Acte préparé.'}


def _preuve_soumission(desk, mid, data, preuve):
    """Preuve de SOUMISSION : envoi préparé (``envoi_portail56111``) transmis avec sa confirmation enregistrée, ou pièce du dossier."""
    envoi = _texte(data.get('envoi'), 40)
    if envoi:
        try:
            row = desk.db.execute('SELECT id, etat, dossier, portail FROM portail_envois56111 WHERE id=?', (envoi,)).fetchone()
        except Exception:   # noqa: BLE001 — table des envois absente : aucun envoi préparé
            row = None
        if not row or row['dossier'] != mid:
            raise Stop('envoi_introuvable')
        if row['etat'] not in ('deposee', 'a_verifier'):
            raise Stop('envoi_non_transmis')
        if row['etat'] == 'a_verifier' and not preuve['piece']:
            raise Stop('preuve_soumission_requise')   # transmis sans confirmation enregistrée : la pièce de confirmation est exigée
        preuve.update(envoi=row['id'], portail=row['portail'], envoi_etat=row['etat'])
        try:
            acc = desk.db.execute('SELECT sha256, chemin FROM portail_accuses56111 WHERE envoi=? ORDER BY cree_le DESC LIMIT 1', (row['id'],)).fetchone()
        except Exception:   # noqa: BLE001
            acc = None
        if acc:
            preuve.update(accuse_sha256=acc['sha256'], accuse_chemin=acc['chemin'])
    elif not preuve['piece']:
        raise Stop('preuve_soumission_requise')


def changer_etat(desk, acteur, matter_id, data):
    """Fait passer l'acte à l'état SUIVANT avec sa preuve. Refus : étape sautée, preuve absente, acceptation sans preuve propre."""
    a = _acteur(acteur)
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    row = _ligne(desk, mid, data.get('id'))
    if str(data.get('version', row['version'])) != str(row['version']):
        raise Stop('version_perimee')
    cible = str(data.get('etat') or '')
    if cible not in ORDRE:
        raise Stop('etat_inconnu')
    if cible != suivant(row):
        raise Stop('etape_sautee')
    if a.role not in (VALIDEURS if cible in ('signe', 'accepte') else ROLES):
        raise Stop('validation_avocat_requise')
    preuves = json.loads(row['preuves_json'] or '{}')
    preuve = {'piece': _texte(data.get('piece'), 400), 'reference': _texte(data.get('reference'), 200), 'auteur': a.compte}
    if cible == 'signifie':
        mode = str(data.get('mode') or '')
        if mode not in MODES_NOTIFICATION:
            raise Stop('mode_notification_requis')
        preuve['mode'] = mode
        if mode == 'sans_objet':
            motif = _texte(data.get('motif'), 500)
            if len(motif) < 3:
                raise Stop('motif_obligatoire')
            preuve['motif'] = motif
        elif not preuve['piece']:
            raise Stop('preuve_requise')
    elif cible == 'soumis':
        c = circuit(desk, mid)
        preuve['circuit'] = c.get('circuit') or row['circuit']
        _preuve_soumission(desk, mid, data, preuve)
    elif cible == 'accepte':
        if not preuve['piece']:
            raise Stop('preuve_acceptation_requise')
        nature = str(data.get('nature') or '')
        if nature not in NATURES_ACCEPTATION:
            raise Stop('nature_acceptation_requise')
        soumis = preuves.get('soumis') or {}
        if preuve['piece'] in {soumis.get('piece'), soumis.get('accuse_chemin')} - {'', None}:
            raise Stop('soumission_n_est_pas_acceptation')
        preuve['nature'] = nature
    elif cible == 'justificatif':
        if not preuve['piece']:
            raise Stop('preuve_requise')
        racine = _racine(desk, mid)
        if racine and preuve['piece'].startswith('/'):   # un chemin relatif se lit dans le répertoire du dossier ; un chemin absolu doit y être
            from .common import under
            if not under(preuve['piece'], racine):
                raise Stop('piece_hors_dossier')
        elif '..' in preuve['piece'].replace(chr(92), '/').split('/'):
            raise Stop('piece_hors_dossier')
    elif not preuve['piece']:
        raise Stop('preuve_requise')
    preuve['date'] = _jour(data.get('date'))
    from .pause5629 import checkpoint
    checkpoint(desk)
    preuves[cible] = preuve
    cur = desk.db.execute('UPDATE actes_qc56120 SET etat=?, preuves_json=?, version=version+1, maj_le=? WHERE id=? AND version=?',
                          (cible, json.dumps(preuves, ensure_ascii=False), _maintenant(), row['id'], row['version']))
    if not cur.rowcount:
        desk.db.rollback()
        raise Stop('version_perimee')
    _journal(desk, row['id'], mid, 'etat', row['etat'], cible, preuve, '', a.compte)
    desk.db.commit()
    desk.audit('actes_qc56120_etat', {'matter': mid, 'acte': row['id'], 'de': row['etat'], 'vers': cible, 'owner': a.compte})
    return {**vue(desk, _ligne(desk, mid, row['id'])), 'message': 'Acte : %s.' % LIBELLES[cible]}


def revenir(desk, acteur, matter_id, data):
    """Retour à un état ANTÉRIEUR : motif obligatoire, journalisé ; les preuves des états quittés restent au journal (jamais effacées)."""
    a = _acteur(acteur)
    if a.role not in VALIDEURS:
        raise Stop('validation_avocat_requise')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    row = _ligne(desk, mid, data.get('id'))
    if str(data.get('version', row['version'])) != str(row['version']):
        raise Stop('version_perimee')
    cible = str(data.get('etat') or '')
    if cible not in ORDRE or ORDRE.index(cible) >= ORDRE.index(row['etat']):
        raise Stop('retour_impossible')
    motif = _texte(data.get('motif'), 500)
    if len(motif) < 3:
        raise Stop('motif_obligatoire')
    preuves = json.loads(row['preuves_json'] or '{}')
    quittes = {k: preuves.pop(k) for k in list(preuves) if k in ORDRE and ORDRE.index(k) > ORDRE.index(cible)}
    from .pause5629 import checkpoint
    checkpoint(desk)
    desk.db.execute('UPDATE actes_qc56120 SET etat=?, preuves_json=?, version=version+1, maj_le=? WHERE id=?',
                    (cible, json.dumps(preuves, ensure_ascii=False), _maintenant(), row['id']))
    _journal(desk, row['id'], mid, 'retour', row['etat'], cible, {'preuves_quittees': quittes}, motif, a.compte)
    desk.db.commit()
    desk.audit('actes_qc56120_retour', {'matter': mid, 'acte': row['id'], 'de': row['etat'], 'vers': cible, 'motif': motif, 'owner': a.compte})
    return {**vue(desk, _ligne(desk, mid, row['id'])), 'message': 'Retour à l’état « %s » journalisé (motif conservé).' % LIBELLES[cible]}


def _racine(desk, mid):
    try:
        from .common import load_matters
        for m in load_matters(desk.c, unfiltered=True):
            if str(m.get('id')) == mid:
                return str(m.get('path') or '')
    except Exception:   # noqa: BLE001
        pass
    return ''


def liste(desk, matter_id):
    ensure_schema(desk)
    return [vue(desk, r) for r in desk.db.execute('SELECT * FROM actes_qc56120 WHERE matter=? ORDER BY cree_le DESC LIMIT 100', (str(matter_id),))]


def etat_envoi_qc(etat):
    """Libellé d'un envoi préparé (``envoi_portail56111``) pour un dossier québécois : une confirmation du portail est une SOUMISSION."""
    return {'deposee': 'Confirmation de soumission enregistrée — acceptation par le greffe non constatée',
            'a_verifier': 'Transmis selon vous — confirmation de soumission à enregistrer'}.get(etat, '')
