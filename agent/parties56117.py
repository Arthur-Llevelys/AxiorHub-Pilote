"""5.6.117 (lot A, A2) : « Vérifier les parties » — contrôle des parties du dossier auprès des registres, sans IA, en arrière-plan.

Décisions (cahier des charges 5.6.117, A2 ; note de raccordement de l'étude) :

- **Une seule source des parties** : l'onglet Parties (registre unique ``dossier_parties5697``, ``fiche5698.parties``) lu sous le compte
  courant ; le CRM n'est que rapproché (``contact_id``), rien n'est recopié. Les rôles restent ceux du registre (un cocontractant ne
  devient pas un adversaire). Un même SIREN sous plusieurs rôles : une seule lecture, rattachée à chaque partie.
- **Fenêtre unique** (``static/v56117-parties.js``) ouverte par « Vérifier les parties » (Synthèse, onglet Parties) et « Vérifier » (une
  ligne, partie présélectionnée) : parties retenues, SIREN, rôle, sources, dernier contrôle, crédits estimés ; SIREN manquant saisi dans la
  même fenêtre, homonymes proposés (Recherche d'entreprises). Sources : identité par la Recherche d'entreprises (gratuite), Infogreffe
  (crédits) ou l'INPI (à qualifier) ; annonces par le BODACC. Actes et statuts (INPI) et inscription à la veille : options séparées,
  jamais cochées d'office. Un seul accord pour le lot affiché.
- **Lancement** : seuls les identifiants des parties, les sources, les options et une clé d'idempotence viennent du navigateur ; identités,
  rôles, SIREN, versions, droits sont relus côté serveur ; rejouer la même clé rend le même contrôle. Le travail ``parties56117`` passe par
  la file existante (``desk.enqueue``), sans modèle (``arret5643.DETERMINISTIC`` : il tourne IA en pause), et relit droits, partie et
  version au moment de chaque lecture ; ``pause5629.checkpoint`` entre deux parties (une demande d'arrêt est suivie).
- **Résultats** (``resultats_parties56117``) : un par partie et par source, avec son état (lu, aucun avis sur la période, à confirmer,
  lecture partielle, source indisponible, crédits insuffisants, clé refusée, données de test, non couvert, contrôle non applicable, SIREN à
  compléter), sa date, sa source, les champs proposés et les différences avec la fiche. Une panne d'une source ne détruit pas les autres
  résultats. La lecture BODACC ponctuelle n'avance aucun repère de la veille.
- **Appliquer les champs cochés** : seulement depuis un résultat « lu » d'identité (jamais des données de test, jamais l'INPI à qualifier),
  version de la partie identique à celle du contrôle (sinon refus, rien n'est écrasé), puis ``fiche5698.modifier_partie`` avec toutes les
  valeurs actuelles et les seuls champs retenus (commande idempotente, journal du dossier) ; provenance gardée sur le résultat. Les actes
  signés ou transmis ne sont jamais modifiés : s'il en existe dans le dossier, une proposition de correction à relire est notée.
- Personne physique sans SIREN : « contrôle d'entreprise non applicable ». Adresse dans un pays étranger : « non couvert par les
  registres français ». Aucun SIREN n'est inventé.

Limites : appels réels non faits pendant le développement (faux clients) ; la reconnaissance d'une société étrangère repose sur le pays écrit
dans l'adresse ; le schéma de la fiche Infogreffe reste à qualifier (voir ``infogreffe56117``).
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import hashlib
import json
import re
import sqlite3
import uuid

from .common import Stop

SOURCES = {'entreprises': 'Recherche d’entreprises (gratuite)', 'infogreffe': 'Infogreffe, fiche d’identité (crédits)',
           'inpi': 'INPI, identité RNE (à qualifier)', 'bodacc': 'BODACC, annonces (gratuit)'}
SOURCES_IDENTITE = ('entreprises', 'infogreffe', 'inpi')
OPTIONS = {'actes': 'Télécharger les actes et statuts publics dans le dossier (INPI)', 'veille': 'Inscrire ces sociétés à la veille BODACC'}
ETATS = {'en_attente': 'En attente', 'lu': 'Lu', 'aucun_avis': 'Aucun avis sur la période', 'a_confirmer': 'À confirmer', 'partiel': 'Lecture partielle',
         'indisponible': 'Source indisponible', 'credits_insuffisants': 'Crédits insuffisants', 'cle_refusee': 'Clé refusée (Paramètres)',
         'donnees_test': 'Données de test', 'non_couvert': 'Non couvert par les registres français', 'non_applicable': 'Contrôle d’entreprise non applicable',
         'siren_a_completer': 'SIREN à compléter'}
ETATS_CONTROLE = {'en_attente': 'En attente', 'en_cours': 'En cours', 'termine': 'Terminé', 'interrompu': 'Interrompu'}
CHAMPS_APPLICABLES = {'nom': 'Nom ou dénomination', 'adresse': 'Adresse du siège'}
PAYS_ETRANGERS = ('belgique', 'suisse', 'allemagne', 'espagne', 'italie', 'royaume-uni', 'royaume uni', 'luxembourg', 'etats-unis', 'états-unis', 'canada',
                  'pays-bas', 'portugal', 'irlande', 'monaco', 'autriche', 'pologne', 'suede', 'suède', 'danemark', 'norvege', 'norvège', 'maroc', 'tunisie',
                  'algerie', 'algérie', 'chine', 'japon', 'bresil', 'brésil', 'united kingdom', 'germany', 'spain', 'italy', 'usa')
PERIODE_BODACC_JOURS = 730
MAX_PARTIES = 40
ETATS_ACTES = ('validee', 'envoi_en_cours', 'envoyee', 'terminee', 'archivage_a_reprendre', 'archivage_en_echec', 'resultat_a_verifier')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS controles_parties56117(id TEXT PRIMARY KEY, dossier TEXT NOT NULL, auteur TEXT NOT NULL, role TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL, sources_json TEXT NOT NULL, options_json TEXT NOT NULL, parties_json TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL,
  job_id TEXT NOT NULL DEFAULT '', avancement INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0, credits_estimes INTEGER NOT NULL DEFAULT 0,
  cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, connexion_json TEXT NOT NULL DEFAULT '{}', UNIQUE(auteur, cle));
CREATE INDEX IF NOT EXISTS controles_parties56117_d ON controles_parties56117(dossier, cree_le);
CREATE TABLE IF NOT EXISTS resultats_parties56117(id TEXT PRIMARY KEY, controle TEXT NOT NULL, dossier TEXT NOT NULL, partie TEXT NOT NULL, siren TEXT NOT NULL DEFAULT '',
  version_depart INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL, etat TEXT NOT NULL, message TEXT NOT NULL DEFAULT '', lu_le TEXT NOT NULL DEFAULT '',
  source_libelle TEXT NOT NULL DEFAULT '', donnees_json TEXT NOT NULL DEFAULT '{}', champs_json TEXT NOT NULL DEFAULT '[]', donnees_test INTEGER NOT NULL DEFAULT 0,
  applique_le TEXT NOT NULL DEFAULT '', applique_par TEXT NOT NULL DEFAULT '', applique_champs TEXT NOT NULL DEFAULT '', correction_proposee TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS resultats_parties56117_c ON resultats_parties56117(controle);
CREATE INDEX IF NOT EXISTS resultats_parties56117_p ON resultats_parties56117(dossier, partie);
'''
EXPORT = (('dossiers', 'controles_des_parties', 'controles_parties56117', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'resultats_des_controles_des_parties', 'resultats_parties56117', 'desk.sqlite3', 'dossier'))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


_PRET = set()


def ensure_schema(desk):
    """Tables créées une fois par connexion (pas d'écriture du schéma à chaque lecture : la file et les pages partagent la base)."""
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    # 5.6.118 (audit B12) : compte Infogreffe accepté au lancement (identifiant, génération, mode), relu avant chaque lecture payante
    if 'connexion_json' not in {r[1] for r in desk.db.execute('PRAGMA table_info(controles_parties56117)')}:
        desk.db.execute("ALTER TABLE controles_parties56117 ADD COLUMN connexion_json TEXT NOT NULL DEFAULT '{}'")
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte (id) : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


def _plier(texte):
    from .common import fold
    return re.sub(r'\W+', ' ', fold(str(texte or ''))).strip()


# ------------------------------------------------------------------------------------------------ parties lues dans le registre unique
def _parties(desk, acteur, ident):
    from . import fiche5698 as F
    data = F.parties(desk, acteur, ident)            # garde du dossier (absent ou réservé : « introuvable »)
    return data['dossier'], [p for p in data['parties'] if p['role'] not in F.ROLES_AVOCATS and p['role'] != 'juridiction']


def _etranger(p):
    adresse = _plier(p.get('adresse'))
    return bool(adresse) and any(re.search(r'\b%s\b' % re.escape(_plier(pays)), adresse) for pays in PAYS_ETRANGERS)


def applicabilite(p):
    """(applicable, état si non applicable) d'une partie : personne physique sans SIREN, société étrangère, SIREN manquant."""
    siren = re.sub(r'\s', '', str(p.get('siren') or ''))
    if siren:
        return True, ''
    if p.get('type_personne') == 'physique':
        return False, 'non_applicable'
    if _etranger(p):
        return False, 'non_couvert'
    return False, 'siren_a_completer'


def _dernier(desk, did, pid):
    row = desk.db.execute("SELECT r.lu_le, r.source, r.etat FROM resultats_parties56117 r WHERE r.dossier=? AND r.partie=? AND r.lu_le<>'' ORDER BY r.lu_le DESC LIMIT 1",
                          (did, pid)).fetchone()
    return {'le': row['lu_le'], 'source': SOURCES.get(row['source'], row['source']), 'etat': ETATS.get(row['etat'], row['etat'])} if row else None


def _sources_disponibles(desk):
    from . import infogreffe56117 as IG
    out = {'entreprises': {'disponible': True, 'note': 'Gratuite, sans compte.'}, 'bodacc': {'disponible': True, 'note': 'Gratuit, deux dernières années.'}}
    mode = IG.mode_connexion(desk)
    out['infogreffe'] = {'disponible': bool(mode), 'mode': mode,
                         'note': ('Mode Test : données de test, aucune partie confirmée.' if mode == 'test' else
                                  '1 crédit par SIREN.' if mode == 'production' else 'Connexion à régler dans Paramètres › Connexions API.')}
    out['inpi'] = {'disponible': _connexion_inpi(desk) is not None, 'note': 'Identité à qualifier : jamais présentée comme vérifiée.'}
    return out


def _connexion_inpi(desk):
    try:
        from .connexions5652 import _connections_for
        lignes = [r for r in _connections_for(desk, 'registre.identite', 'cabinet') if r['provider'] == 'inpi_rne']
        return lignes[0] if lignes else None
    except Exception:   # noqa: BLE001 — connexions illisibles : source indisponible
        return None


def dialogue(desk, acteur, ident):
    """Contenu de la fenêtre : parties retenues (registre unique, rapprochement CRM), sources, dernier contrôle, crédits connus."""
    from . import infogreffe56117 as IG
    ensure_schema(desk)
    did, parties = _parties(desk, acteur, ident)
    lignes = []
    for p in parties:
        ok, motif = applicabilite(p)
        lignes.append({'id': p['id'], 'nom': p['nom'], 'role': p['role_libelle'], 'type_personne': p.get('type_libelle', ''), 'siren': p.get('siren', ''),
                       'version': p['version'], 'applicable': ok, 'motif': motif, 'motif_libelle': ETATS.get(motif, ''), 'crm': bool(p.get('contact_id')),
                       'dernier_controle': _dernier(desk, did, p['id'])})
    credits = IG.credits_connus(desk)
    recents = [dict(r) for r in desk.db.execute('SELECT id, etat, cree_le, avancement, total FROM controles_parties56117 WHERE dossier=? ORDER BY cree_le DESC LIMIT 3', (did,))]
    from .registres_etrangers56119 import disponibles   # 5.6.119 (C7) : registres étrangers activés, pays choisi par la personne
    return {'dossier': did, 'parties': lignes, 'sources': _sources_disponibles(desk), 'libelles_sources': SOURCES, 'options': OPTIONS,
            'credits_connus': credits, 'credits_par_siren': IG.CREDITS_FICHE, 'controles': recents, 'registres_etrangers': disponibles(desk)}


def registre_etranger(desk, acteur, ident, pid, pays, numero):
    """5.6.119 (C7) : lecture d'un registre étranger pour une partie du dossier (droits relus) ; rien n'est écrit sur la fiche de la partie."""
    from .registres_etrangers56119 import lire
    _, parties = _parties(desk, acteur, ident)
    if not any(p['id'] == str(pid or '') for p in parties):
        raise Stop('introuvable')
    return lire(desk, pays, numero)


def homonymes(desk, acteur, ident, texte):
    """Entreprises proposées pour compléter un SIREN dans la fenêtre (Recherche d'entreprises, gratuite) ; un homonyme reste possible."""
    from . import registres5688 as registres
    _parties(desk, acteur, ident)
    try:
        found = registres.chercher(desk, texte, limit=8)
    except registres.SourceIndisponible:
        return {'etat': 'indisponible', 'resultats': [], 'message': 'L’annuaire public ne répond pas : réessayez plus tard.'}
    return {'etat': 'lu', 'source': found['source'], 'resultats': [{'siren': r['siren'], 'nom': r['nom_complet'] or r['nom'], 'adresse': r['adresse'],
                                                                   'etat': 'Active' if r['etat'] == 'A' else ('Cessée' if r['etat'] == 'C' else '')}
                                                                  for r in found['resultats']]}


def _formulaire_partie(row, **remplace):
    """Toutes les valeurs actuelles exigées par ``fiche5698.modifier_partie`` ; seuls les champs de ``remplace`` changent."""
    from . import fiche5698 as F
    donnees = {k: (row[k] if k in row.keys() and row[k] is not None else '') for k in F.CHAMPS_PARTIE}
    donnees.update(remplace)
    return donnees


def completer_siren(desk, acteur, ident, pid, version, siren, cle):
    """SIREN saisi ou choisi parmi les homonymes, dans la fenêtre : écrit sur la partie (version attendue, clé de Luhn, commande idempotente)."""
    from . import fiche5698 as F
    did, _ = _parties(desk, acteur, ident)
    row = F._partie(desk, did, pid)
    siren = re.sub(r'[\s.]+', '', str(siren or ''))
    remplace = {'siren': siren}
    if not row['type_personne']:
        remplace['type_personne'] = 'morale'
    return F.modifier_partie(desk, acteur, did, pid, version, _formulaire_partie(row, **remplace), cle)


# ------------------------------------------------------------------------------------------------ lancement
def lancer(desk, acteur, ident, data):
    """202 : ``{'controle', 'job', 'etat'}``. Rejouer la même clé rend le même contrôle ; une autre demande sous la même clé : 409."""
    from . import dossiers5697 as D, infogreffe56117 as IG
    ensure_schema(desk)
    a = D._acteur(acteur)
    D._peut_ecrire(a)
    did, parties = _parties(desk, a, ident)
    cle = str(data.get('cle') or '')
    if not D.CLE_OK.fullmatch(cle):
        raise Stop('cle_idempotence_absente')
    ids = list(dict.fromkeys(str(x) for x in (data.get('parties') or []) if isinstance(x, str)))
    index = {p['id']: p for p in parties}
    if not ids or len(ids) > MAX_PARTIES or any(i not in index for i in ids):
        raise Stop('selection_parties_invalide')
    sources = sorted({str(s) for s in (data.get('sources') or []) if isinstance(s, str)})
    if not sources or not set(sources) <= set(SOURCES):
        raise Stop('source_registre_invalide')
    options = sorted({str(o) for o in (data.get('options') or []) if isinstance(o, str) and o in OPTIONS})
    if data.get('accord') is not True:
        raise Stop('accord_requis')
    retenues = [{'id': i, 'version': index[i]['version'], 'role': index[i]['role'], 'siren': index[i].get('siren', ''), 'nom': index[i]['nom']} for i in ids]
    sirens = {re.sub(r'\s', '', p['siren']) for p in retenues if p['siren']}
    credits = len(sirens) * IG.CREDITS_FICHE if 'infogreffe' in sources and IG.mode_connexion(desk) == 'production' else 0
    connexion = IG.connexion(desk) if 'infogreffe' in sources else None
    compte_source = {k: connexion[k] for k in ('id', 'generation', 'environment')} if connexion is not None else {}
    empreinte = hashlib.sha256(json.dumps([did, ids, sources, options], ensure_ascii=False).encode('utf-8')).hexdigest()
    if desk.db.in_transaction:
        desk.db.commit()
    # 5.6.118 (audit B04) : contrôle, travail et journal validés ensemble ; jamais un contrôle « en attente » sans travail
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        deja = desk.db.execute('SELECT * FROM controles_parties56117 WHERE auteur=? AND cle=?', (a.compte, cle)).fetchone()
        if deja is not None:
            if deja['empreinte'] != empreinte or deja['dossier'] != did:
                raise Stop('cle_idempotence_deja_utilisee')
            desk.db.commit()
            if not deja['job_id']:   # reste d'une version antérieure : à reprendre depuis Diagnostic (administrateur)
                raise Stop('controle_sans_travail_a_reprendre')
            return {'controle': deja['id'], 'job': deja['job_id'], 'etat': deja['etat'], 'rejoue': True}
        cid = 'cp-' + uuid.uuid4().hex[:20]
        quand = _now()
        desk.db.execute('INSERT INTO controles_parties56117(id,dossier,auteur,role,etat,sources_json,options_json,parties_json,cle,empreinte,total,credits_estimes,'
                        'cree_le,maj_le,connexion_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (cid, did, a.compte, a.role, 'en_attente', json.dumps(sources), json.dumps(options), json.dumps(retenues, ensure_ascii=False), cle,
                         empreinte, len(retenues), credits, quand, quand, json.dumps(compte_source)))
        job = desk.enqueue('parties56117', {'controle': cid, 'matter': did}, transactional=True, origin='user')
        desk.db.execute('UPDATE controles_parties56117 SET job_id=? WHERE id=?', (str(job), cid))
        D._journal(desk, did, a.compte, 'parties_verification_lancee', {'controle': cid, 'parties': len(retenues), 'sources': sources})
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    desk.notify_queued(job, {'controle': cid, 'matter': did})
    desk.audit('parties56117_lancer', {'controle': cid, 'parties': len(retenues), 'credits_estimes': credits})
    return {'controle': cid, 'job': str(job), 'etat': 'en_attente', 'rejoue': False}


# ------------------------------------------------------------------------------------------------ exécution (travail sans modèle)
def _resultat(desk, c, p, source, etat, message='', donnees=None, champs=None, lu_le='', libelle='', test=False):
    desk.db.execute('INSERT INTO resultats_parties56117(id,controle,dossier,partie,siren,version_depart,source,etat,message,lu_le,source_libelle,donnees_json,champs_json,donnees_test) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', ('rp-' + uuid.uuid4().hex[:20], c['id'], c['dossier'], p['id'], re.sub(r'\s', '', p.get('siren') or ''),
                                                           int(p.get('version') or 0), source, etat, message[:500], lu_le, libelle[:200],
                                                           json.dumps(donnees or {}, ensure_ascii=False, default=str), json.dumps(champs or [], ensure_ascii=False),
                                                           1 if test else 0))


def _champs(p, identite):
    """Différences entre la fiche de la partie et l'identité lue (seuls le nom et l'adresse sont des champs de la partie)."""
    out = []
    for champ, cle in (('nom', 'denomination'), ('adresse', 'adresse')):
        propose = str(identite.get(cle) or '').strip()
        if not propose:
            continue
        actuel = str(p.get(champ) or '').strip()
        out.append({'champ': champ, 'libelle': CHAMPS_APPLICABLES[champ], 'actuel': actuel, 'propose': propose, 'different': _plier(actuel) != _plier(propose)})
    return out


def _lire_entreprises(desk, siren):
    from . import registres5688 as registres
    try:
        ent = registres.entreprise(desk, siren)
    except registres.SourceIndisponible:
        return 'indisponible', 'L’annuaire public ne répond pas.', {}, False
    if ent is None:
        return 'a_confirmer', 'L’annuaire public ne connaît pas ce SIREN : vérifiez-le.', {}, False
    rep = ' ; '.join(('%s : %s' % (d['qualite'], (d['nom'] + ' ' + d['prenoms']).strip())) if d['qualite'] else (d['nom'] + ' ' + d['prenoms']).strip()
                     for d in ent.get('dirigeants') or [] if d.get('nom'))
    return 'lu', '', {'siren': ent['siren'], 'denomination': ent['nom'], 'adresse': ent['adresse'], 'forme_juridique': ent.get('forme_juridique') or ent.get('nature_juridique', ''),
                      'etat': {'A': 'Active', 'C': 'Cessée'}.get(ent.get('etat', ''), ''), 'representants': rep[:1500], 'rcs': ent.get('rcs', ''),
                      'source': ent['source'], 'lu_le': ent['date_lecture']}, False


def _lire_infogreffe(desk, c, siren):
    from . import infogreffe56117 as IG
    try:
        attendue = json.loads(c['connexion_json'] or '{}')   # 5.6.118 (audit B12) : le compte accepté, pas celui réglé depuis
        courante = IG.connexion(desk)
        if not attendue or courante is None or any(courante[k] != attendue.get(k) for k in ('id', 'generation', 'environment')):
            return 'indisponible', 'Connexion Infogreffe modifiée depuis votre accord : rien n’a été lu ; relancez le contrôle.', {}, False
        out = IG.lire_identite(desk, siren, c['auteur'], c['dossier'], cle='parties:%s:%s' % (c['id'], siren), role=c['role'])
    except Stop as ex:
        code = str(ex).split(':')[0]
        return 'indisponible', IG.MESSAGES.get(code, 'Infogreffe indisponible.'), {}, False
    r = out['resultat']
    if out['etat'] == 'lu':
        ident = dict(r.get('identite') or {}, source=r.get('source', ''), lu_le=r.get('lu_le', ''), credits_restants=r.get('credits_restants'))
        if r.get('donnees_test'):
            return 'donnees_test', 'Données de test : elles ne confirment aucune partie réelle.', ident, True
        if not r.get('siren_confirme'):
            return 'a_confirmer', 'La fiche lue ne porte pas le SIREN demandé.', ident, False
        return 'lu', '', ident, False
    code = out['code']
    etat = {'credits_insuffisants': 'credits_insuffisants', 'cle_refusee': 'cle_refusee', 'siren_non_trouve': 'a_confirmer', 'quota_atteint': 'indisponible'}.get(code, 'indisponible')
    return etat, IG.MESSAGES.get(code, 'Infogreffe indisponible.'), {}, False


def _lire_inpi(desk, siren):
    row = _connexion_inpi(desk)
    if row is None:
        return 'indisponible', 'Connexion INPI non réglée (Paramètres › Connexions API).', {}, False
    try:
        from .connexions5652 import adapter
        out = adapter(desk, row).call('registre.identite', {'siren': siren})
    except Stop:
        return 'indisponible', 'L’INPI ne répond pas pour l’instant.', {}, False
    # capacité « à qualifier » : jamais présentée comme une identité vérifiée, jamais appliquée à la fiche
    return 'a_confirmer', 'Identité INPI à qualifier : à comparer, pas une confirmation.', dict(out, lu_le=_now()), False


def _lire_bodacc(desk, siren):
    from . import registres5688 as registres
    depuis = (datetime.now(timezone.utc) - timedelta(days=PERIODE_BODACC_JOURS)).date().isoformat()
    try:
        from .pause5629 import checkpoint   # 5.6.118 (audit B06) : la pause arrête la pagination entre deux pages
        got = registres.annonces_completes(desk, siren, depuis=depuis, controle=lambda: checkpoint(desk))
    except registres.SourceIndisponible:
        return 'indisponible', 'Le BODACC ne répond pas.', {}, False
    annonces = [{'id': a['id'], 'date': a['date'], 'famille': a['famille_libelle'] or a['famille'], 'type': a['type_libelle'], 'url': a['url']} for a in got['annonces']][:50]
    donnees = {'annonces': annonces, 'depuis': depuis, 'source': got['source'], 'lu_le': got['date_lecture']}
    if not got['complet']:
        return 'partiel', 'Lecture partielle (%s) : à reprendre.' % got['motif_libelle'], donnees, False
    return ('lu' if annonces else 'aucun_avis'), ('' if annonces else 'Aucun avis publié depuis le %s.' % depuis), donnees, False


def executer(desk, args):
    """Travail ``parties56117`` : lit les sources choisies pour chaque partie retenue ; droits et parties relus ici ; aucun modèle."""
    from . import fiche5698 as F
    from .pause5629 import checkpoint
    ensure_schema(desk)
    c = desk.db.execute('SELECT * FROM controles_parties56117 WHERE id=?', (str((args or {}).get('controle') or ''),)).fetchone()
    if c is None or c['etat'] in ('termine', 'interrompu'):
        return {'etat': 'introuvable' if c is None else c['etat']}
    acteur = (c['auteur'], c['role'] or 'avocat')
    try:
        did, parties = _parties(desk, acteur, c['dossier'])     # droits relus : un compte révoqué ou un dossier devenu réservé arrête tout
    except Stop:
        desk.db.execute("UPDATE controles_parties56117 SET etat='interrompu', maj_le=? WHERE id=?", (_now(), c['id']))
        desk.db.commit()
        return {'etat': 'interrompu'}
    desk.db.execute("UPDATE controles_parties56117 SET etat='en_cours', maj_le=? WHERE id=?", (_now(), c['id']))
    desk.db.commit()
    sources, options = json.loads(c['sources_json']), json.loads(c['options_json'])
    retenues = json.loads(c['parties_json'])
    index = {p['id']: p for p in parties}
    lus, fait = {}, 0
    try:
        for r in retenues:
            checkpoint(desk)
            _, actuelles = _parties(desk, acteur, c['dossier'])    # 5.6.118 : droits et parties relus avant chaque partie
            index = {x['id']: x for x in actuelles}
            p = index.get(r['id'])
            if p is None:                                          # partie retirée entre-temps
                fait += 1
                continue
            if p['version'] != r['version']:                       # partie modifiée depuis l'accord : rien n'est lu pour elle
                _resultat(desk, c, p, 'registre', 'a_confirmer', 'Partie modifiée depuis votre accord : relancez le contrôle.', lu_le=_now())
                fait += 1
                desk.db.execute('UPDATE controles_parties56117 SET avancement=?, maj_le=? WHERE id=?', (fait, _now(), c['id']))
                desk.db.commit()
                continue
            ok, motif = applicabilite(p)
            if not ok:
                _resultat(desk, c, p, 'registre', motif, ETATS[motif], lu_le=_now())
            else:
                siren = re.sub(r'\s', '', p['siren'])
                for source in sources:
                    checkpoint(desk)
                    _, courantes = _parties(desk, acteur, c['dossier'])
                    actuelle = next((x for x in courantes if x['id'] == p['id']), None)
                    if actuelle is None or actuelle['version'] != r['version']:
                        _resultat(desk, c, p, 'registre', 'a_confirmer', 'Partie modifiée pendant le contrôle : relancez le contrôle.', lu_le=_now())
                        break
                    if (siren, source) not in lus:                 # même SIREN sous plusieurs rôles : une seule lecture
                        lecteur = {'entreprises': lambda: _lire_entreprises(desk, siren), 'infogreffe': lambda: _lire_infogreffe(desk, c, siren),
                                   'inpi': lambda: _lire_inpi(desk, siren), 'bodacc': lambda: _lire_bodacc(desk, siren)}[source]
                        lus[(siren, source)] = lecteur()
                    etat, message, donnees, test = lus[(siren, source)]
                    champs = _champs(p, donnees) if source in SOURCES_IDENTITE and donnees else []
                    _resultat(desk, c, p, source, etat, message, donnees, champs, donnees.get('lu_le') or _now(), donnees.get('source') or SOURCES[source], test)
            fait += 1
            desk.db.execute('UPDATE controles_parties56117 SET avancement=?, maj_le=? WHERE id=?', (fait, _now(), c['id']))
            desk.db.commit()
        checkpoint(desk)                                           # 5.6.118 : options (veille, actes) après relecture des droits et de la pause
        _, actuelles = _parties(desk, acteur, c['dossier'])
        index = {x['id']: x for x in actuelles}
        _options(desk, c, did, [index[r['id']] for r in retenues if r['id'] in index and index[r['id']]['version'] == r['version']], options)
    except Stop:
        desk.db.execute("UPDATE controles_parties56117 SET etat='interrompu', maj_le=? WHERE id=?", (_now(), c['id']))
        desk.db.commit()
        raise
    desk.db.execute("UPDATE controles_parties56117 SET etat='termine', avancement=total, maj_le=? WHERE id=?", (_now(), c['id']))
    desk.db.commit()
    F.D._journal(desk, did, c['auteur'], 'parties_verification_terminee', {'controle': c['id']})
    desk.db.commit()
    return {'etat': 'termine', 'controle': c['id'], 'parties': fait}


def _options(desk, c, did, parties, options):
    """Options cochées explicitement : veille BODACC, actes et statuts (INPI). Rien n'est fait sans elles."""
    sirens = {}
    for p in parties:
        if p.get('siren'):
            sirens.setdefault(re.sub(r'\s', '', p['siren']), p['nom'])
    if 'veille' in options:
        from . import crm5688
        for siren, nom in sirens.items():
            try:
                crm5688.suivre(desk, c['auteur'], {'siren': siren, 'nom': nom, 'evenements': list(crm5688.EVENEMENTS)})
            except Stop:
                continue
    if 'actes' in options:
        from . import inpi5688
        for siren in sirens:
            try:
                inpi5688.demander(desk, siren, did)
            except Stop:
                continue


# ------------------------------------------------------------------------------------------------ lecture et application
def _garde(desk, acteur, ident):
    """Garde du dossier en lecture seule (relue à chaque suivi, sans les migrations de la fiche) : absent ou réservé → « introuvable »."""
    from . import dossiers5697 as D
    a = D._acteur(acteur)
    courant = D.resoudre(desk, ident)
    if not courant or not D._visible(desk, a, courant):
        raise Stop('introuvable')
    return courant


def controle(desk, acteur, ident, cid):
    """État et résultats d'un contrôle de CE dossier (un identifiant d'un autre dossier rend « introuvable »)."""
    ensure_schema(desk)
    did = _garde(desk, acteur, ident)
    c = desk.db.execute('SELECT * FROM controles_parties56117 WHERE id=? AND dossier=?', (str(cid or ''), did)).fetchone()
    if c is None:
        raise Stop('controle_parties_introuvable')
    resultats = []
    for r in desk.db.execute('SELECT * FROM resultats_parties56117 WHERE controle=? ORDER BY partie, source', (c['id'],)):
        d = json.loads(r['donnees_json'] or '{}')
        resultats.append({'id': r['id'], 'partie': r['partie'], 'siren': r['siren'], 'version_depart': r['version_depart'], 'source': r['source'], 'source_libelle': r['source_libelle'] or SOURCES.get(r['source'], ''),
                          'etat': r['etat'], 'etat_libelle': ETATS.get(r['etat'], r['etat']), 'message': r['message'], 'lu_le': r['lu_le'], 'donnees': d,
                          'champs': json.loads(r['champs_json'] or '[]'), 'donnees_test': bool(r['donnees_test']),
                          'applicable': r['etat'] == 'lu' and r['source'] in ('entreprises', 'infogreffe') and not r['donnees_test'] and not r['applique_le'],
                          'applique_le': r['applique_le'], 'applique_par': r['applique_par'], 'correction_proposee': r['correction_proposee']})
    noms = {p['id']: p['nom'] for p in json.loads(c['parties_json'])}
    return {'controle': c['id'], 'etat': c['etat'], 'etat_libelle': ETATS_CONTROLE.get(c['etat'], c['etat']), 'avancement': c['avancement'], 'total': c['total'],
            'credits_estimes': c['credits_estimes'], 'noms': noms, 'resultats': resultats}


def _actes_signes(desk, *dossiers):
    """Le dossier a-t-il des actes signés ou transmis (opérations de signature ou d'envoi validées) ?"""
    try:
        from .connexions5652 import ensure_schema as cx
        cx(desk)
        ids = tuple(sorted({str(d) for d in dossiers if d}))
        n = desk.db.execute('SELECT COUNT(*) FROM connexion_ops5652 WHERE matter IN (%s) AND state IN (%s)' % (','.join('?' * len(ids)), ','.join('?' * len(ETATS_ACTES))),
                            ids + ETATS_ACTES).fetchone()[0]
        return n > 0
    except Exception:   # noqa: BLE001 — registre des opérations illisible : prudence, une proposition de correction est notée
        return True


def appliquer(desk, acteur, ident, cid, data):
    """« Appliquer les champs cochés » : seuls les champs retenus changent ; version contrôlée ; provenance gardée sur le résultat."""
    from . import fiche5698 as F, dossiers5697 as D
    ensure_schema(desk)
    a = D._acteur(acteur)
    D._peut_ecrire(a)
    did, _ = _parties(desk, a, ident)
    r = desk.db.execute('SELECT r.* FROM resultats_parties56117 r JOIN controles_parties56117 c ON c.id=r.controle WHERE r.id=? AND r.controle=? AND c.dossier=?',
                        (str(data.get('resultat') or ''), str(cid or ''), did)).fetchone()
    if r is None:
        raise Stop('controle_parties_introuvable')
    if r['donnees_test']:
        raise Stop('donnees_de_test')
    if r['etat'] != 'lu' or r['source'] not in ('entreprises', 'infogreffe'):
        raise Stop('resultat_non_applicable')
    retenus = [c for c in (data.get('champs') or []) if c in CHAMPS_APPLICABLES]
    if not retenus:
        raise Stop('aucun_champ_retenu')
    row = F._partie(desk, did, r['partie'])
    version = F._version(data.get('version'))
    if version != r['version_depart'] or row['version'] != version:
        raise Stop('version_perimee')                       # partie modifiée pendant le contrôle : rien n'est écrasé
    propositions = {c['champ']: c['propose'] for c in json.loads(r['champs_json'] or '[]')}
    remplace = {c: propositions[c] for c in retenus if c in propositions}
    if not remplace:
        raise Stop('aucun_champ_retenu')
    recu = F.modifier_partie(desk, a, did, r['partie'], version, _formulaire_partie(row, **remplace), data.get('cle'))
    correction = ''
    if _actes_signes(desk, did, ident):
        correction = 'Des actes signés ou transmis existent dans ce dossier : ils ne sont pas modifiés. Correction proposée à relire : %s.' % ', '.join(
            '%s → %s' % (CHAMPS_APPLICABLES[k], v) for k, v in remplace.items())
    desk.db.execute('UPDATE resultats_parties56117 SET applique_le=?, applique_par=?, applique_champs=?, correction_proposee=? WHERE id=?',
                    (_now(), a.compte, ','.join(sorted(remplace)), correction, r['id']))
    desk.db.commit()
    desk.audit('parties56117_appliquer', {'resultat': r['id'], 'champs': sorted(remplace), 'source': r['source']})
    return {**recu, 'champs': sorted(remplace), 'source': r['source_libelle'], 'lu_le': r['lu_le'], 'correction_proposee': correction,
            'message': 'Partie mise à jour (%s) d’après %s, lu le %s.' % (', '.join(CHAMPS_APPLICABLES[k] for k in sorted(remplace)), r['source_libelle'], r['lu_le'][:10])}


# ------------------------------------------------------------------------------------------------ routes /api440/m56117/parties/<dossier>/…
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    if not reste.startswith('m56117/parties/'):
        return False
    if method in ('GET', 'HEAD'):
        return role in ('administrateur', 'avocat', 'assistant')
    return method == 'POST' and role in ('administrateur', 'avocat', 'assistant')


STATUTS = {'introuvable': '404 Not Found', 'controle_parties_introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict', 'cle_idempotence_deja_utilisee': '409 Conflict',
           'partie_en_double': '409 Conflict', 'lecture_infogreffe_en_cours': '409 Conflict'}
MESSAGES_ROUTE = {'introuvable': 'Dossier introuvable.', 'version_perimee': 'La partie a été modifiée entre-temps : rien n’a été écrasé. Relancez la vérification.',
                  'resultat_non_applicable': 'Ce résultat ne peut pas être appliqué (source à qualifier ou lecture incomplète).',
                  'aucun_champ_retenu': 'Cochez au moins un champ à appliquer.', 'champs_invalides': 'Valeur refusée : vérifiez le SIREN (neuf chiffres, clé de contrôle).',
                  'cle_idempotence_absente': 'Requête incomplète : rechargez la page.', 'cle_idempotence_deja_utilisee': 'Cette demande a déjà servi : rechargez la page.',
                  'recherche_trop_courte': 'Saisissez au moins trois caractères.'}


def _routes(name):
    reste = name[len('m56117/parties/'):].split('?', 1)[0].strip('/')
    return [x for x in reste.split('/') if x]


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    acteur = actor(env)
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant')
        parts = _routes(name)
        if not parts:
            raise Stop('route_inconnue')
        did = parts[0]
        if method in ('GET', 'HEAD'):
            if len(parts) == 1:
                return out(dialogue(desk, acteur, did))
            if parts[1:] == ['homonymes']:
                return out(homonymes(desk, acteur, did, args.get('q', '')))
            if len(parts) == 3 and parts[1] == 'controles':
                return out(controle(desk, acteur, did, parts[2]))
            raise Stop('route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        if parts[1:] == ['siren']:
            return out(completer_siren(desk, acteur, did, str(data.get('partie') or ''), data.get('version'), data.get('siren'), data.get('cle')))
        if parts[1:] == ['controles']:
            return out(lancer(desk, acteur, did, data), '202 Accepted')
        if parts[1:] == ['registre-etranger']:   # 5.6.119 (C7)
            try:
                return out(registre_etranger(desk, acteur, did, str(data.get('partie') or ''), str(data.get('pays') or ''), data.get('numero')))
            except Stop as ex:
                from .registres5688 import MESSAGES as messages_registres
                code = str(ex).split(':')[0]
                if code in messages_registres:
                    return out({'error': code, 'message': messages_registres[code]}, '409 Conflict' if code == 'mode_local_strict' else '422 Unprocessable Entity')
                raise
        if len(parts) == 4 and parts[1] == 'controles' and parts[3] == 'appliquer':
            return out(appliquer(desk, acteur, did, parts[2], data))
        raise Stop('route_inconnue')
    except sqlite3.OperationalError:   # base momentanément occupée par le travail en cours : le navigateur réessaie
        return out({'error': 'base_occupee', 'message': 'Contrôle en cours d’écriture : nouvel essai dans un instant.'}, '503 Service Unavailable')
    except Stop as ex:
        code = str(ex).split(':')[0]
        from .erreurs5634 import explain
        corps = {'error': code, 'message': MESSAGES_ROUTE.get(code) or explain(code)}
        detail = getattr(ex, 'detail', None)
        if isinstance(detail, dict) and detail:
            corps['champs'] = detail
        return out(corps, STATUTS.get(code, '422 Unprocessable Entity'))


# ------------------------------------------------------------------------------------------------ points d'accroche de l'interface
def _ressources(prefix):
    return ('<link rel="stylesheet" href="%s"><script defer src="%s"></script>' % (
        e(prefix + '/static/v56117-parties.css', quote=True), e(prefix + '/static/v56117-parties.js', quote=True)))


def bouton_html(prefix, dossier, classe='ax-btn ghost'):
    """« Vérifier les parties » (Synthèse, onglet Parties) : ouvre la fenêtre ; aucun crédit n'est consommé au clic."""
    return ('<button type="button" class="%s v117-verifier" data-v117-parties="%s" aria-haspopup="dialog">Vérifier les parties</button>%s' % (
        e(classe, quote=True), e(str(dossier), quote=True), _ressources(prefix)))


def bouton_ligne_html(dossier, partie):
    """« Vérifier » sur une ligne de l'onglet Parties : même fenêtre, cette partie présélectionnée."""
    return ('<button type="button" class="ax-btn ghost v117-verifier-ligne" data-v117-parties="%s" data-v117-partie="%s" aria-haspopup="dialog" '
            'aria-label="Vérifier %s auprès des registres">Vérifier</button>') % (
        e(str(dossier), quote=True), e(str(partie.get('id') or ''), quote=True), e(str(partie.get('nom') or ''), quote=True))

