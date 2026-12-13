"""5.6.121 (lot EC2) : espace client — compléments de la version serveur (cahier 5.6.121, § 9.2).

Prolonge ``espace_client56120`` sans second registre ni nouvelle page du cabinet : les écrans du cabinet restent le bloc « Espace client »
de la fiche du dossier, les routes restent sous ``m56120/espace/`` (genres ``notification``, ``fiche``, ``dossier/…/avancement``,
``acces/…/questionnaire``), les pages du client restent ``/espace-client/a/<accès>/…``.

- **Accusé de réception horodaté** de chaque pièce déposée : numéro, date et heure du SERVEUR (UTC et fuseau du cabinet), nom d'origine et nom
  enregistré, taille, empreinte SHA-256 des octets reçus, pièce demandée ; empreinte de l'accusé lui-même. Montré au client (Documents, et
  téléchargeable en texte), gardé au dossier (table ``ec2_accuses56121``, export, historique) ; envoyé par courriel seulement si le cabinet
  l'a réglé, par l'outil « courriel » de la politique des données (``data_policy5689.exiger``) ; sinon visible dans l'espace seulement.
  L'accusé atteste la RÉCEPTION, jamais l'acceptation de la pièce (qui reste en quarantaine jusqu'à la décision d'un avocat).
  Horodatage qualifié en option : point d'appel ``horodatage56121.horodater`` (lot SG) ; module absent : rien n'est fait, rien ne casse.
- **Notifications d'avancement** : chaque étape « faite » d'une mission guidée (``modeles_mission56120``) du dossier produit un PROJET de
  message au client (ton et fréquence réglables), JAMAIS envoyé seul : seul le geste « Valider et envoyer » d'un avocat (personne, droit
  « envoyer ») le publie dans les Échanges du client (et, si le cabinet l'a réglé, par courriel sous la politique des données). Aucun modèle
  de langage : les projets sont des gabarits que l'avocat relit et corrige (tout fonctionne IA en pause).
- **Questionnaire d'accueil** (avant le premier rendez-vous) : joint à l'invitation, rempli par le client dans son espace ; chaque réponse
  reste « déclarée par le client, le … » et devient des PROPOSITIONS pour la fiche du dossier (parties, faits, dates, pièces) que l'avocat
  accepte une à une (corrigée au besoin) ou écarte : partie → onglet Parties (``fiche5698.ajouter_partie``) ; fait, date, pièce → mémoire
  du dossier (``legal_memory``), avec la mention d'origine. Rien n'entre dans la fiche sans ce geste.
- **Chiffrement au repos** des messages et pièces : étudié, NON livré dans cette version (voir le fichier de raccords du lot) ; les échanges
  passent en HTTPS sur le serveur du cabinet.
- **Postes Windows et macOS sans serveur** : pas de BitTorrent ; l'écran explique les deux alternatives (liens de partage chiffrés et datés du
  Nextcloud du cabinet ; petit serveur hébergé installé par le paquet serveur).

Aucune purge ni suppression automatique ; migrations additives seulement.
"""
from datetime import date, datetime, timedelta, timezone
import hashlib
from html import escape as e
import json
import re
import sqlite3
import threading
import uuid

from .common import Stop, fold

REGLAGE = 'espace_client56121:reglages'
DEFAUTS = {'accuse_courriel': False, 'horodatage_qualifie': False, 'notif_courriel': False, 'questionnaire_defaut': True}
FREQUENCES = {'chaque_etape': 'Un projet de message à chaque étape franchie',
              'regroupee': 'Un seul projet en attente par personne, complété à chaque nouvelle étape',
              'aucune': 'Aucun projet de message'}
TONS = {'sobre': 'Sobre', 'chaleureux': 'Chaleureux', 'formel': 'Formel'}
FREQUENCE_DEFAUT, TON_DEFAUT = 'chaque_etape', 'sobre'
GENRES_FICHE = {'partie': 'Partie', 'fait': 'Fait', 'date': 'Date', 'piece': 'Pièce'}
ETATS_FICHE = {'proposee': 'À décider', 'acceptee': 'Acceptée par le cabinet', 'ecartee': 'Écartée'}
ETATS_NOTIFICATION = {'proposee': 'Projet à valider', 'envoi': 'Envoi en cours', 'envoyee': 'Envoyée au client', 'ecartee': 'Écartée'}
QUALITES_NOTIFIEES = ('client', 'representant')        # un tiers concerné ne reçoit pas l'avancement du dossier
QUESTIONNAIRE_VERSION = 1
QUESTIONS = (
    ('objet', 'Pourquoi consultez-vous le cabinet ? (en quelques mots)', 'texte', 'fait'),
    ('faits', 'Que s’est-il passé ? Un fait par ligne ; commencez par la date si vous la connaissez (JJ/MM/AAAA : fait).', 'lignes', 'fait'),
    ('parties', 'Les autres personnes ou sociétés concernées, une par ligne (nom — rôle : partie adverse, employeur, assureur…).', 'lignes', 'partie'),
    ('dates', 'Les dates importantes à venir (audience, délai, échéance), une par ligne : JJ/MM/AAAA — objet.', 'lignes', 'date'),
    ('pieces', 'Les documents que vous avez (contrat, courriers, factures…), un par ligne. Vous pourrez les déposer dans Documents.', 'lignes', 'piece'),
    ('questions', 'Vos questions pour le premier rendez-vous.', 'texte', ''),
)
MAX_LIGNES, MAX_LIGNE, MAX_REPONSE = 30, 400, 4000
PARAGRAPHE_INVITATION = ('Avant notre premier rendez-vous, un court questionnaire d’accueil vous attend dans votre espace : vos réponses nous aideront à '
                         'préparer l’entretien. Elles resteront « déclarées par vous » tant que le cabinet ne les a pas examinées.')
MENTION_ACCUSE = 'Cet accusé atteste la réception du fichier par le serveur du cabinet ; il ne vaut pas acceptation de la pièce, qui reste vérifiée par le cabinet.'
POSTE_TITRE = 'Espace client : un serveur est nécessaire'
POSTE_TEXTE = ('Un espace client doit rester joignable en permanence et protégé : un poste Windows ou macOS éteint, en veille ou hors du réseau '
               'fermerait l’espace de vos clients. AxiorHub ne propose pas de partage par BitTorrent : les pairs y sont publics, les adresses et les '
               'noms des fichiers visibles, aucun accès ne peut être donné ni retiré personne par personne, et l’espace se ferme quand le poste s’éteint.')
POSTE_ALTERNATIVES = ('Liens de partage du Nextcloud du cabinet : chiffrés pendant le transfert, datés (date d’expiration), révocables, depuis '
                      '« Partager avec le client » dans l’onglet Correspondances du dossier.',
                      'Un petit serveur hébergé (VPS) installé par le paquet serveur d’AxiorHub : l’espace client complet (double authentification, '
                      'dépôt avec accusé de réception, échanges), joignable même quand vos postes sont éteints.')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS ec2_accuses56121(id TEXT PRIMARY KEY, quarantaine_id TEXT NOT NULL UNIQUE, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL,
  personne_id TEXT NOT NULL, numero TEXT NOT NULL, nom TEXT NOT NULL, nom_enregistre TEXT NOT NULL, taille INTEGER NOT NULL, sha256 TEXT NOT NULL CHECK(length(sha256)=64),
  recu_le TEXT NOT NULL, fuseau TEXT NOT NULL DEFAULT '', demande TEXT NOT NULL DEFAULT '', empreinte_accuse TEXT NOT NULL, courriel TEXT NOT NULL DEFAULT '',
  courriel_le TEXT NOT NULL DEFAULT '', horodatage TEXT NOT NULL DEFAULT '', horodatage_json TEXT NOT NULL DEFAULT '{}', horodatage_essais INTEGER NOT NULL DEFAULT 0,
  cree_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ec2_accuses56121_acces ON ec2_accuses56121(acces_id, recu_le);
CREATE TABLE IF NOT EXISTS ec2_notifications56121(id TEXT PRIMARY KEY, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL, personne_id TEXT NOT NULL,
  mission_id TEXT NOT NULL DEFAULT '', etapes TEXT NOT NULL DEFAULT '[]', objet TEXT NOT NULL, texte TEXT NOT NULL, ton TEXT NOT NULL DEFAULT 'sobre',
  etat TEXT NOT NULL CHECK(etat IN ('proposee','envoi','envoyee','ecartee')), cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, decide_par TEXT NOT NULL DEFAULT '',
  decide_le TEXT NOT NULL DEFAULT '', message_id TEXT NOT NULL DEFAULT '', courriel TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS ec2_notifications56121_dossier ON ec2_notifications56121(matter_id, etat);
CREATE TABLE IF NOT EXISTS ec2_etapes_vues56121(mission_id TEXT NOT NULL, etape_id TEXT NOT NULL, acces_id TEXT NOT NULL, vu_le TEXT NOT NULL,
  notification_id TEXT NOT NULL DEFAULT '', PRIMARY KEY(mission_id, etape_id, acces_id));
CREATE TABLE IF NOT EXISTS ec2_questionnaires56121(id TEXT PRIMARY KEY, acces_id TEXT NOT NULL UNIQUE, matter_id TEXT NOT NULL, personne_id TEXT NOT NULL,
  invitation_id TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL CHECK(etat IN ('envoye','repondu')), schema_version INTEGER NOT NULL DEFAULT 1,
  reponses TEXT NOT NULL DEFAULT '{}', empreinte TEXT NOT NULL DEFAULT '', origine TEXT NOT NULL DEFAULT 'client', joint_par TEXT NOT NULL, joint_le TEXT NOT NULL,
  repondu_le TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS ec2_propositions_fiche56121(id TEXT PRIMARY KEY, questionnaire_id TEXT NOT NULL, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL,
  genre TEXT NOT NULL CHECK(genre IN ('partie','fait','date','piece')), rang INTEGER NOT NULL, source TEXT NOT NULL, valeur TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}',
  mention TEXT NOT NULL, etat TEXT NOT NULL CHECK(etat IN ('proposee','acceptee','ecartee')), cree_le TEXT NOT NULL, decide_par TEXT NOT NULL DEFAULT '',
  decide_le TEXT NOT NULL DEFAULT '', cible TEXT NOT NULL DEFAULT '', cible_id TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS ec2_propositions_fiche56121_dossier ON ec2_propositions_fiche56121(matter_id, etat);
'''
TABLES = ('ec2_accuses56121', 'ec2_notifications56121', 'ec2_etapes_vues56121', 'ec2_questionnaires56121', 'ec2_propositions_fiche56121')
EXPORT = (('espace_client', 'accuses_de_reception_des_depots', 'ec2_accuses56121', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'notifications_d_avancement', 'ec2_notifications56121', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'questionnaires_d_accueil', 'ec2_questionnaires56121', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'propositions_pour_la_fiche', 'ec2_propositions_fiche56121', 'desk.sqlite3', 'matter_id'))
EXPORT_EXCLUES = (('ec2_etapes_vues56121', 'Repères techniques des étapes de mission déjà proposées au client (aucun contenu propre ; les projets sont exportés).'),)

STATUTS = {'notification_sans_canal': '409 Conflict', 'dossier_hors_registre': '409 Conflict', 'role_partie_inconnu': '422 Unprocessable Entity', 'partie_en_double': '409 Conflict',
           'reponses_requises': '422 Unprocessable Entity', 'questionnaire_deja_joint': '409 Conflict'}
MESSAGES = {
    'notification_sans_canal': 'Cet accès n’a pas la rubrique Échanges et l’envoi par courriel n’est pas réglé : ouvrez Échanges pour cette personne '
                               '(« Droits et fin de mission ») ou réglez l’envoi par courriel. Rien n’est parti.',
    'role_partie_inconnu': 'Choisissez le rôle de la partie.',
    'partie_en_double': 'Cette personne figure déjà dans le dossier avec ce rôle : rien n’a été ajouté.',
    'partie_invalide': 'Partie refusée par la fiche du dossier : vérifiez le nom (160 caractères au plus).',
    'dossier_hors_registre': 'Ce dossier n’est pas encore dans le registre des dossiers (onglet Parties indisponible) : importez-le '
                             '(« Import des dossiers existants »), puis acceptez la partie. Rien n’a été ajouté.',
    'date_requise': 'Indiquez la date (JJ/MM/AAAA) avant d’accepter.',
    'valeur_requise': 'Indiquez la valeur à reprendre dans la fiche.',
    'reponses_requises': 'Répondez au moins à une question.',
    'questionnaire_deja_joint': 'Un questionnaire d’accueil est déjà joint à cet accès.',
    'reglage_invalide': 'Réglage invalide.',
}


# ================================================================================================ outils
_PRET = set()
_PRET_VERROU = threading.Lock()


def _E():
    from . import espace_client56120
    return espace_client56120


def ensure_schema(desk):
    """Tables du lot (migration additive, rejouable) ; clé par connexion ouverte, ensemble borné ; jamais ``st_ctime``."""
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()
    with _PRET_VERROU:
        if len(_PRET) > 256:
            _PRET.clear()
        _PRET.add(cle)


def maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(texte_):
    return hashlib.sha256(str(texte_).encode('utf-8')).hexdigest()


def _canon(valeur):
    return json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def _id(prefixe):
    return prefixe + '-' + uuid.uuid4().hex[:24]


def reglages(desk):
    v = desk.settings(REGLAGE, {}) or {}
    out = dict(DEFAUTS)
    out.update({k: v[k] is True for k in DEFAUTS if k in v})
    out['notif_frequence'] = v.get('notif_frequence') if v.get('notif_frequence') in FREQUENCES else FREQUENCE_DEFAUT
    out['notif_ton'] = v.get('notif_ton') if v.get('notif_ton') in TONS else TON_DEFAUT
    return out


def enregistrer_reglages(desk, a, data):
    """Appelé par ``espace_client56120.enregistrer_reglages`` (administrateur déjà contrôlé) : seules les clés du lot présentes sont lues."""
    out = reglages(desk)
    change = False
    for k in DEFAUTS:
        if k in data:
            out[k] = data[k] is True
            change = True
    for k, choix in (('notif_frequence', FREQUENCES), ('notif_ton', TONS)):
        if k in data:
            if str(data[k]) not in choix:
                raise Stop('reglage_invalide')
            out[k] = str(data[k])
            change = True
    if change:
        desk.setting(REGLAGE, out)
    return out


def est_poste():
    """Poste de travail (application Windows ou macOS, poste Ubuntu) : pas de serveur joignable en permanence pour un espace client."""
    try:
        from .maj5661 import platform
        return platform() in ('windows', 'poste', 'macos')
    except Exception:   # noqa: BLE001 — dans le doute, version serveur
        return False


def poste_html():
    """Explication affichée sur un poste sans serveur (fiche du dossier, Paramètres) : pas de BitTorrent ; deux alternatives."""
    return ('<div class="ec121-poste" role="note"><h3>%s</h3><p>%s</p><ul>%s</ul></div>') % (
        e(POSTE_TITRE), e(POSTE_TEXTE), ''.join('<li>%s</li>' % e(x) for x in POSTE_ALTERNATIVES))


def _fuseau(desk):
    tz = _E()._P().tz(desk)
    return str(getattr(tz, 'key', '') or tz)


# ================================================================================================ accusé de réception
def _module_horodatage():
    """Point d'appel facultatif du lot SG : ``horodatage56121.horodater(desk, acteur, empreinte, dossier=…)``. Absent : None."""
    try:
        from . import horodatage56121 as H
    except ImportError:
        return None
    return H if callable(getattr(H, 'horodater', None)) else None


def accuse_de(desk, qid):
    row = desk.db.execute('SELECT * FROM ec2_accuses56121 WHERE quarantaine_id=?', (str(qid),)).fetchone()
    return dict(row) if row else None


def contenu_accuse(row):
    """Champs attestés par l'accusé (ordre fixe) ; son empreinte est calculée sur leur forme canonique."""
    return {'numero': row['numero'], 'dossier': row['matter_id'], 'acces': row['acces_id'], 'personne': row['personne_id'], 'nom': row['nom'],
            'nom_enregistre': row['nom_enregistre'], 'taille': int(row['taille']), 'sha256': row['sha256'], 'recu_le': row['recu_le'], 'fuseau': row['fuseau'],
            'demande': row['demande']}


def accuser_reception(desk, qid):
    """Accusé de réception d'un dépôt de l'espace client (idempotent : un dépôt, un accusé). Date et heure : celles du serveur, au moment où le
    fichier a été écrit en quarantaine ; empreinte SHA-256 relue dans la quarantaine (celle des octets reçus). Rend la ligne de l'accusé."""
    ensure_schema(desk)
    deja = accuse_de(desk, qid)
    if deja:
        return deja
    q = desk.db.execute('SELECT * FROM partages_client_quarantaine56109 WHERE id=?', (str(qid),)).fetchone()
    if not q:
        raise Stop('introuvable')
    prov = json.loads(q['provenance'] or '{}')
    personne_id = str(prov.get('personne') or '')
    try:
        jour = datetime.fromisoformat(q['recu_le']).astimezone(_E()._P().tz(desk)).strftime('%Y%m%d')
    except ValueError:
        jour = q['recu_le'][:10].replace('-', '')
    row = {'id': _id('ecar'), 'quarantaine_id': q['id'], 'acces_id': q['partage_id'], 'matter_id': q['matter_id'], 'personne_id': personne_id,
           'numero': 'AR-%s-%s' % (jour, q['id'][3:11].upper()), 'nom': str(q['nom_origine'] or q['nom_neutralise'])[:300], 'nom_enregistre': q['nom_neutralise'],
           'taille': int(q['taille']), 'sha256': q['sha256'], 'recu_le': q['recu_le'], 'fuseau': _fuseau(desk), 'demande': q['demande_id'] or ''}
    row['empreinte_accuse'] = _sha(_canon(contenu_accuse(row)))
    reg = reglages(desk)
    row['horodatage'] = 'attente' if reg['horodatage_qualifie'] and _module_horodatage() else ''
    row['courriel'] = 'a_envoyer' if reg['accuse_courriel'] else 'non_regle'
    row['cree_le'] = maintenant()
    cols = ('id', 'quarantaine_id', 'acces_id', 'matter_id', 'personne_id', 'numero', 'nom', 'nom_enregistre', 'taille', 'sha256', 'recu_le', 'fuseau', 'demande',
            'empreinte_accuse', 'horodatage', 'courriel', 'cree_le')
    try:
        desk.db.execute('INSERT INTO ec2_accuses56121(%s) VALUES(%s)' % (','.join(cols), ','.join('?' * len(cols))), tuple(row[c] for c in cols))
    except sqlite3.IntegrityError:
        desk.db.rollback()
        return accuse_de(desk, qid)
    _E()._journal(desk, row['matter_id'], row['acces_id'], personne_id, 'serveur', 'accuse_reception', row['id'],
                  {'numero': row['numero'], 'sha256': row['sha256'], 'taille': row['taille']}, commit=False)
    desk.db.commit()
    return accuse_de(desk, qid)


def envoyer_accuse(desk, accuse):
    """Courriel de l'accusé, seulement si le cabinet l'a réglé, sous la politique des données (outil « courriel ») ; refus ou échec : noté,
    jamais d'erreur pour le client (l'accusé reste visible dans son espace)."""
    if accuse['courriel'] != 'a_envoyer':
        return accuse['courriel']
    from . import data_policy5689
    from .connexion5648 import send_mail
    p = desk.db.execute('SELECT courriel FROM ec_personnes56120 WHERE id=?', (accuse['personne_id'],)).fetchone()
    etat = 'echec'
    if p:
        try:
            data_policy5689.exiger(desk.c, 'courriel', 'messagerie_cabinet', finalite='accuse_reception_espace_client', dossiers=(accuse['matter_id'],),
                                   labels=('dossier',))
        except Stop as ex:
            etat = 'refuse:' + str(ex).split(':')[0]
        else:
            try:
                ok = send_mail(desk.c, p['courriel'], 'Accusé de réception — %s' % accuse['numero'], texte_accuse(desk, accuse))
            except Exception:   # noqa: BLE001 — l'échec est dit sans détail du serveur
                ok = False
            etat = 'envoye' if ok else 'echec'
    desk.db.execute('UPDATE ec2_accuses56121 SET courriel=?, courriel_le=? WHERE id=?', (etat, maintenant(), accuse['id']))
    _E()._journal(desk, accuse['matter_id'], accuse['acces_id'], accuse['personne_id'], 'serveur', 'accuse_courriel', accuse['id'], {'etat': etat.split(':')[0]})
    return etat


def apres_depot(desk, qid):
    """Point d'appel de ``espace_client56120.deposer`` (après l'écriture en quarantaine) : accusé, puis courriel si réglé. Jamais bloquant."""
    try:
        acc = accuser_reception(desk, qid)
    except (Stop, sqlite3.Error):
        if desk.db.in_transaction:
            desk.db.rollback()
        return None
    try:
        envoyer_accuse(desk, acc)
    except (Stop, sqlite3.Error):
        if desk.db.in_transaction:
            desk.db.rollback()
    return accuse_de(desk, qid)


def _heure_lisible(desk, iso):
    try:
        d = datetime.fromisoformat(iso).astimezone(_E()._P().tz(desk))
    except ValueError:
        return iso
    return d.strftime('%d/%m/%Y à %H h %M min %S s')


def _libelle_demande(desk, ref):
    if not ref:
        return ''
    try:
        _, demande, item = ref.split(':', 2)
        from . import parcours5657
        req = parcours5657.request(desk, demande)
        return next((str(it['label']) for it in req['items'] if str(it['item']) == item), '')
    except (ValueError, Stop, sqlite3.Error, KeyError):
        return ''


def _horodatage_texte(row):
    if row['horodatage'] == 'fait':
        h = json.loads(row['horodatage_json'] or '{}')
        return 'joint (%s, %s)' % (h.get('prestataire') or 'prestataire d’horodatage', h.get('heure') or '')
    return {'attente': 'demandé, en attente', 'indisponible': 'indisponible (l’accusé reste valable avec l’heure du serveur)'}.get(row['horodatage'], 'non demandé')


def texte_accuse(desk, row):
    """Accusé en texte (téléchargé par le client, envoyé par courriel si réglé)."""
    E = _E()
    m = E._registre(desk, row['matter_id'])
    demande = _libelle_demande(desk, row['demande'])
    lignes = ['ACCUSÉ DE RÉCEPTION — ESPACE CLIENT', '',
              'Cabinet : %s' % E._nom_cabinet(desk),
              'Dossier : %s' % (E._titre_dossier(m) if m else row['matter_id']),
              'Numéro : %s' % row['numero'],
              'Reçu le : %s (heure du serveur du cabinet, %s) — %s (UTC)' % (_heure_lisible(desk, row['recu_le']), row['fuseau'], row['recu_le']),
              'Fichier : %s' % row['nom'],
              'Nom enregistré : %s' % row['nom_enregistre'],
              'Taille : %d octets' % int(row['taille']),
              'Empreinte SHA-256 du fichier reçu : %s' % row['sha256'],
              'Pièce demandée : %s' % (demande or 'dépôt libre'),
              'Horodatage qualifié : %s' % _horodatage_texte(row), '',
              MENTION_ACCUSE, '',
              'Empreinte SHA-256 de cet accusé : %s' % row['empreinte_accuse']]
    return '\n'.join(lignes) + '\n'


def accuse_client(desk, acces, aid):
    """Accusé visible par CETTE personne, sur CET accès (« inexistant » et « interdit » : même refus neutre)."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', str(aid or '')):
        raise Stop('introuvable')
    row = desk.db.execute('SELECT * FROM ec2_accuses56121 WHERE id=? AND acces_id=? AND personne_id=? AND matter_id=?',
                          (str(aid), acces['id'], acces['personne_id'], acces['matter_id'])).fetchone()
    if not row:
        raise Stop('introuvable')
    return dict(row)


def accuses_acces(desk, acces_id):
    return {r['quarantaine_id']: dict(r) for r in desk.db.execute('SELECT * FROM ec2_accuses56121 WHERE acces_id=? ORDER BY recu_le DESC', (str(acces_id),))}


def horodater_en_attente(desk, limite=5):
    """Horodatage qualifié des accusés en attente (option ; module du lot SG présent seulement) : l'empreinte de l'accusé est horodatée. Trois
    essais au plus ; ensuite « indisponible » (l'accusé reste valable avec l'heure du serveur). Rien n'est supprimé."""
    H = _module_horodatage()
    if H is None or not reglages(desk)['horodatage_qualifie']:
        return 0
    fait = 0
    for r in desk.db.execute("SELECT * FROM ec2_accuses56121 WHERE horodatage='attente' ORDER BY recu_le LIMIT ?", (int(limite),)).fetchall():
        try:
            # interface du lot SG : horodater(desk, acteur, empreinte en octets, dossier) → {'jeton', 'verification', 'prestataire', 'qualifie_declare'}
            out = H.horodater(desk, ('cabinet', 'administrateur'), bytes.fromhex(str(r['empreinte_accuse'])), dossier=r['matter_id'])
            if not isinstance(out, dict) or not out.get('jeton'):
                raise ValueError('jeton_absent')
            import base64 as _b64
            v = out.get('verification') or {}
            brut = out['jeton']
            info = {'prestataire': str(out.get('prestataire') or v.get('prestataire') or '')[:400], 'heure': str(v.get('date') or '')[:64],
                    'jeton': (_b64.b64encode(bytes(brut)).decode('ascii') if isinstance(brut, (bytes, bytearray)) else str(brut))[:4000],
                    'qualifie': 'oui' if out.get('qualifie_declare') else 'non', 'reference': str(v.get('niveau') or '')[:64]}
            desk.db.execute("UPDATE ec2_accuses56121 SET horodatage='fait', horodatage_json=? WHERE id=?", (_canon(info), r['id']))
            _E()._journal(desk, r['matter_id'], r['acces_id'], r['personne_id'], 'serveur', 'accuse_horodate', r['id'], {'prestataire': info['prestataire']}, commit=False)
            fait += 1
        except Exception:   # noqa: BLE001 — prestataire indisponible ou refus : nouvel essai plus tard, puis « indisponible »
            if desk.db.in_transaction:
                desk.db.rollback()
            desk.db.execute("UPDATE ec2_accuses56121 SET horodatage_essais=horodatage_essais+1, horodatage=CASE WHEN horodatage_essais+1>=3 THEN 'indisponible' "
                            "ELSE 'attente' END WHERE id=?", (r['id'],))
        desk.db.commit()
    return fait


# ================================================================================================ notifications d'avancement
def _missions_table(desk):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='modeles_mission56120'").fetchone())


def _acces_notifies(desk, mid):
    E = _E()
    jour = E._aujourdhui(desk)
    out = []
    for r in desk.db.execute("SELECT a.*, p.nom AS p_nom, p.courriel AS p_courriel, p.etat AS p_etat FROM ec_acces56120 a JOIN ec_personnes56120 p ON p.id=a.personne_id "
                             "WHERE a.matter_id=? AND a.etat='actif' AND p.etat IN ('invitee','active') AND p.cabinet=?", (str(mid), E.cabinet(desk))):
        if r['qualite'] in QUALITES_NOTIFIEES and E.phase_acces(r, jour) == 'ouvert':
            out.append(dict(r))
    return out


def _texte_notification(desk, ton, acces, titre, mission, etapes):
    E = _E()
    et = desk.db.execute('SELECT prochaine FROM ec_etat_dossier56120 WHERE acces_id=?', (acces['id'],)).fetchone()
    prochaine = et['prochaine'] if et and et['prochaine'] else ''
    liste = '\n'.join('– %s' % x for x in etapes)
    nom = acces.get('p_nom') or ''
    if ton == 'formel':
        texte_ = ('Madame, Monsieur,\n\nNous vous informons de l’avancement de votre dossier « %s » (%s). Les étapes suivantes sont achevées :\n%s' % (titre, mission, liste))
        fin = 'Nous vous prions d’agréer, Madame, Monsieur, l’expression de nos salutations distinguées.'
    elif ton == 'chaleureux':
        texte_ = 'Bonjour %s,\n\nBonne nouvelle : votre dossier « %s » avance (%s). Voici ce qui vient d’être fait :\n%s' % (nom, titre, mission, liste)
        fin = 'Nous restons à votre écoute. Bien cordialement,'
    else:
        texte_ = 'Bonjour %s,\n\nVotre dossier « %s » avance (%s). Étapes terminées :\n%s' % (nom, titre, mission, liste)
        fin = 'Cordialement,'
    if prochaine:
        texte_ += '\n\nProchaine étape : %s' % prochaine
    texte_ += '\n\nVous retrouvez le suivi de votre dossier dans votre espace client.\n\n%s\n%s' % (fin, E._nom_cabinet(desk))
    return 'Avancement de votre dossier — %s' % titre, texte_


def detecter_etapes(desk, mid=None):
    """Étapes « faites » des missions guidées du dossier depuis l'ouverture de l'accès : un PROJET de message par personne (client ou représentant
    autorisé), selon la fréquence réglée ; une étape n'est proposée qu'une fois par personne. Rien n'est envoyé ici. Rend le nombre de projets
    créés ou complétés."""
    ensure_schema(desk)
    reg = reglages(desk)
    if reg['notif_frequence'] == 'aucune' or not _missions_table(desk):
        return 0
    from . import modeles_mission56120 as MM
    E = _E()
    sql, args = "SELECT id, modele, dossier, etapes_json FROM modeles_mission56120 WHERE dossier<>''", []
    if mid:
        sql += ' AND dossier=?'
        args.append(str(mid))
    n = 0
    for row in desk.db.execute(sql + ' ORDER BY cree_le', args).fetchall():
        try:
            modele = MM.modele(row['modele'])
            etapes = json.loads(row['etapes_json'] or '{}')
        except (Stop, ValueError, KeyError):
            continue
        destinataires = _acces_notifies(desk, row['dossier'])
        if not destinataires:
            continue
        m = E._registre(desk, row['dossier'])
        titre = E._titre_dossier(m) if m else row['dossier']
        for acces in destinataires:
            nouvelles = []
            for spec in modele['etapes']:
                st = etapes.get(spec['id']) or {}
                if st.get('etat') != 'fait':
                    continue
                if desk.db.execute('SELECT 1 FROM ec2_etapes_vues56121 WHERE mission_id=? AND etape_id=? AND acces_id=?', (row['id'], spec['id'], acces['id'])).fetchone():
                    continue
                desk.db.execute('INSERT INTO ec2_etapes_vues56121(mission_id,etape_id,acces_id,vu_le) VALUES(?,?,?,?)', (row['id'], spec['id'], acces['id'], maintenant()))
                if str(st.get('le') or '') >= acces['cree_le']:          # étape franchie depuis l'ouverture de l'accès (les anciennes ne sont pas proposées)
                    nouvelles.append((spec['id'], str(spec['libelle'])))
            if not nouvelles:
                desk.db.commit()
                continue
            nid = _proposer(desk, reg, acces, row['id'], str(modele['libelle']), titre, nouvelles)
            desk.db.executemany('UPDATE ec2_etapes_vues56121 SET notification_id=? WHERE mission_id=? AND etape_id=? AND acces_id=?',
                                [(nid, row['id'], ident, acces['id']) for ident, _ in nouvelles])
            desk.db.commit()
            n += 1
    return n


def _proposer(desk, reg, acces, mission_id, mission, titre, nouvelles):
    E = _E()
    quand = maintenant()
    if reg['notif_frequence'] == 'regroupee':
        old = desk.db.execute("SELECT * FROM ec2_notifications56121 WHERE acces_id=? AND etat='proposee' ORDER BY cree_le DESC LIMIT 1", (acces['id'],)).fetchone()
        if old:
            etapes = json.loads(old['etapes'] or '[]') + [{'mission': mission_id, 'etape': i, 'libelle': lib} for i, lib in nouvelles]
            objet, texte_ = _texte_notification(desk, reg['notif_ton'], acces, titre, mission, [x['libelle'] for x in etapes])
            desk.db.execute('UPDATE ec2_notifications56121 SET etapes=?, objet=?, texte=?, ton=?, maj_le=?, version=version+1 WHERE id=?',
                            (_canon(etapes), objet, texte_, reg['notif_ton'], quand, old['id']))
            E._journal(desk, acces['matter_id'], acces['id'], acces['personne_id'], 'serveur', 'notification_completee', old['id'], {'etapes': len(etapes)}, commit=False)
            return old['id']
    etapes = [{'mission': mission_id, 'etape': i, 'libelle': lib} for i, lib in nouvelles]
    objet, texte_ = _texte_notification(desk, reg['notif_ton'], acces, titre, mission, [lib for _, lib in nouvelles])
    nid = _id('ecnot')
    desk.db.execute('INSERT INTO ec2_notifications56121(id,acces_id,matter_id,personne_id,mission_id,etapes,objet,texte,ton,etat,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (nid, acces['id'], acces['matter_id'], acces['personne_id'], mission_id, _canon(etapes), objet, texte_, reg['notif_ton'], 'proposee', quand, quand))
    E._journal(desk, acces['matter_id'], acces['id'], acces['personne_id'], 'serveur', 'notification_proposee', nid, {'etapes': len(etapes)}, commit=False)
    return nid


def _notification(desk, a, nid):
    E = _E()
    if not E.IDENT.fullmatch(str(nid or '')):
        raise Stop('introuvable')
    n = desk.db.execute('SELECT * FROM ec2_notifications56121 WHERE id=?', (str(nid),)).fetchone()
    if not n:
        raise Stop('introuvable')
    r = E._acces_cabinet(desk, a, n['acces_id'])
    return dict(n), r


def valider_notification(desk, acteur_, nid, data):
    """« Valider et envoyer » : geste d'une personne du cabinet (avocat ou administrateur, droit « envoyer »), sur la version affichée (objet et
    texte relus, corrigés au besoin). Publie le message dans les Échanges du client ; par courriel en plus si le cabinet l'a réglé (politique des
    données). Un refus ou un échec du courriel : rien n'est parti, le projet reste à valider."""
    from . import gestion5697 as g
    E = _E()
    a = E._acteur(acteur_)
    E._personne(desk, a)
    E._valideur(a)
    n, r = _notification(desk, a, nid)
    if n['etat'] != 'proposee':
        raise Stop('deja_decide')
    E._version(n, data.get('version'))
    if r['etat'] != 'actif':
        raise Stop('acces_revoque')
    g.droit(desk, a, 'envoyer')
    objet = E.texte(data.get('objet') if data.get('objet') is not None else n['objet'], 200)
    corps = E.texte(data.get('texte') if data.get('texte') is not None else n['texte'], 6000)
    if not corps:
        raise Stop('texte_requis')
    rub = json.loads(r['rubriques'] or '{}')
    par_espace = bool(rub.get('echanges'))
    par_courriel = reglages(desk)['notif_courriel'] and data.get('canal') != 'espace'
    if not par_espace and not par_courriel:
        raise Stop('notification_sans_canal')
    from .collab56121 import exiger_validation, empreinte_texte   # 5.6.121 (lot CO) : texte exact validé au dernier niveau du circuit (inactif sans circuit)
    exiger_validation(desk, 'espace_client', r['matter_id'], [empreinte_texte(corps)], a.compte, objet='notification_avancement')
    if par_courriel:
        from . import data_policy5689
        try:
            data_policy5689.exiger(desk.c, 'courriel', 'messagerie_cabinet', finalite='avancement_espace_client', dossiers=(r['matter_id'],), labels=('dossier',),
                                   acteur=a.compte, role=a.role)
        except Stop as ex:
            E._journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'notification_refusee_politique', n['id'], {'motif': str(ex).split(':')[0]})
            raise Stop('courriel_refuse:' + str(ex).split(':')[0]) from None
    # réservation (aucun double envoi) : « envoi » enregistré avant le courriel, rendu à « proposée » s'il échoue
    if desk.db.execute("UPDATE ec2_notifications56121 SET etat='envoi', version=version+1 WHERE id=? AND etat='proposee' AND version=?",
                       (n['id'], n['version'])).rowcount != 1:
        desk.db.rollback()
        raise Stop('version_perimee')
    desk.db.commit()
    etat_courriel = ''
    if par_courriel:
        from .connexion5648 import send_mail
        try:
            ok = send_mail(desk.c, r['p_courriel'], objet, corps)
        except Exception:   # noqa: BLE001 — l'échec d'envoi est dit sans détail du serveur
            ok = False
        if not ok:
            desk.db.execute("UPDATE ec2_notifications56121 SET etat='proposee', version=version+1 WHERE id=? AND etat='envoi'", (n['id'],))
            desk.db.commit()
            raise Stop('envoi_courriel_non_configure')
        etat_courriel = 'envoye'
    quand = maintenant()
    msg_id = ''
    try:
        if par_espace:
            msg_id = E._nouvel_id('ecm')
            desk.db.execute('INSERT INTO ec_messages56120(id,acces_id,matter_id,personne_id,sens,genre,texte,etat,brouillon,auteur,cree_le,envoye_par,envoye_le) '
                            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (msg_id, r['id'], r['matter_id'], r['personne_id'], 'cabinet', 'texte', corps, '', 0, a.compte, quand,
                                                               a.compte, quand))
        desk.db.execute("UPDATE ec2_notifications56121 SET etat='envoyee', objet=?, texte=?, decide_par=?, decide_le=?, message_id=?, courriel=?, maj_le=?, "
                        "version=version+1 WHERE id=? AND etat='envoi'", (objet, corps, a.compte, quand, msg_id, etat_courriel, quand, n['id']))
        E._journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'notification_envoyee', n['id'], {'espace': par_espace, 'courriel': bool(etat_courriel)})
    except sqlite3.Error:
        desk.db.rollback()
        if not etat_courriel:                                          # rien n'est parti : le projet redevient « à valider »
            desk.db.execute("UPDATE ec2_notifications56121 SET etat='proposee', version=version+1 WHERE id=? AND etat='envoi'", (n['id'],))
        else:                                                          # courriel parti : noté comme tel, jamais renvoyé
            desk.db.execute("UPDATE ec2_notifications56121 SET etat='envoyee', courriel='envoye', motif='message de l’espace non enregistré', decide_par=?, "
                            "decide_le=?, version=version+1 WHERE id=? AND etat='envoi'", (a.compte, quand, n['id']))
        desk.db.commit()
        raise Stop('registre_occupe') from None
    canaux = ' et '.join(x for x in ('dans son espace' if par_espace else '', 'par courriel' if etat_courriel else '') if x)
    return {'id': n['id'], 'etat': 'envoyee', 'message': 'Message d’avancement envoyé %s.' % canaux}


def ecarter_notification(desk, acteur_, nid, data):
    E = _E()
    a = E._acteur(acteur_)
    E._personne(desk, a)
    E._valideur(a)
    n, r = _notification(desk, a, nid)
    if n['etat'] != 'proposee':
        raise Stop('deja_decide')
    E._version(n, data.get('version'))
    desk.db.execute("UPDATE ec2_notifications56121 SET etat='ecartee', decide_par=?, decide_le=?, maj_le=?, version=version+1 WHERE id=? AND etat='proposee'",
                    (a.compte, maintenant(), maintenant(), n['id']))
    E._journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'notification_ecartee', n['id'], {})
    return {'id': n['id'], 'etat': 'ecartee', 'message': 'Projet de message écarté : rien n’est parti.'}


def rechercher_avancement(desk, acteur_, mid):
    """Bouton « Rechercher les étapes franchies » de la fiche : même détection que la tâche périodique, pour CE dossier. Rien n'est envoyé."""
    E = _E()
    a = E._acteur(acteur_)
    E._valideur(a)
    m = E._dossier_cabinet(desk, a, mid)
    n = detecter_etapes(desk, m['id'])
    return {'projets': n, 'message': ('%d projet(s) de message préparé(s) : relisez-les avant tout envoi.' % n) if n else 'Aucune nouvelle étape franchie.'}


def notifications(desk, acces_id, limite=20):
    return [dict(r) for r in desk.db.execute('SELECT * FROM ec2_notifications56121 WHERE acces_id=? ORDER BY cree_le DESC LIMIT ?', (str(acces_id), int(limite)))]


# ================================================================================================ questionnaire d'accueil
def joindre_questionnaire(desk, acces_id, mid, personne_id, invitation_id, auteur, commit=True):
    """Questionnaire d'accueil joint à un accès (un par accès ; déjà joint : rien ne change). Rend son identifiant."""
    ensure_schema(desk)
    old = desk.db.execute('SELECT id FROM ec2_questionnaires56121 WHERE acces_id=?', (str(acces_id),)).fetchone()
    if old:
        return old['id']
    qid = _id('ecqa')
    desk.db.execute('INSERT INTO ec2_questionnaires56121(id,acces_id,matter_id,personne_id,invitation_id,etat,schema_version,joint_par,joint_le) VALUES(?,?,?,?,?,?,?,?,?)',
                    (qid, str(acces_id), str(mid), str(personne_id), str(invitation_id or ''), 'envoye', QUESTIONNAIRE_VERSION, str(auteur)[:160], maintenant()))
    _E()._journal(desk, mid, acces_id, personne_id, auteur, 'questionnaire_accueil_joint', qid, {}, commit=False)
    if commit:
        desk.db.commit()
    return qid


def joindre_a_acces(desk, acteur_, acid, data):
    """« Joindre le questionnaire d'accueil » à un accès existant (client ou représentant autorisé)."""
    E = _E()
    a = E._acteur(acteur_)
    E._personne(desk, a)
    E._valideur(a)
    r = E._acces_cabinet(desk, a, acid)
    if r['etat'] != 'actif':
        raise Stop('acces_revoque')
    if r['qualite'] == 'tiers':
        raise Stop('action_reservee_au_client')
    if questionnaire(desk, r['id']):
        raise Stop('questionnaire_deja_joint')
    joindre_questionnaire(desk, r['id'], r['matter_id'], r['personne_id'], '', a.compte)
    return {'id': r['id'], 'message': 'Questionnaire d’accueil joint : la personne le trouve dans « Ce que je dois faire ».'}


def questionnaire(desk, acces_id):
    row = desk.db.execute('SELECT * FROM ec2_questionnaires56121 WHERE acces_id=?', (str(acces_id),)).fetchone()
    if not row:
        return None
    out = dict(row)
    out['reponses'] = json.loads(row['reponses'] or '{}')
    return out


_DATE_FR = re.compile(r'^\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\s*(?:[:—–-]\s*)?(.*)$')
_DATE_ISO = re.compile(r'^\s*(\d{4})-(\d{2})-(\d{2})\s*(?:[:—–-]\s*)?(.*)$')


def _date_ligne(ligne):
    """(« AAAA-MM-JJ », reste) si la ligne commence par une date valide ; sinon ('', ligne)."""
    for rx, ordre in ((_DATE_FR, (2, 1, 0)), (_DATE_ISO, (0, 1, 2))):
        m = rx.match(ligne)
        if m:
            g = m.groups()
            try:
                d = date(int(g[ordre[0]]), int(g[ordre[1]]), int(g[ordre[2]]))
            except ValueError:
                return '', ligne.strip()
            return d.isoformat(), g[3].strip()
    return '', ligne.strip()


ROLES_DEVINES = (('assur', 'assureur'), ('notaire', 'notaire'), ('expert', 'expert'), ('huissier', 'commissaire_justice'), ('commissaire', 'commissaire_justice'),
                 ('avocat', 'conseil_adverse'), ('contractant', 'cocontractant'), ('fournisseur', 'cocontractant'), ('temoin', 'autre'), ('autre', 'autre'))


def _partie_ligne(ligne):
    nom, qualite = ligne, ''
    for sep in (' — ', ' – ', ' - ', ' : ', ':'):
        if sep in ligne:
            nom, _, qualite = ligne.partition(sep)
            break
    role = 'adverse'
    q = fold(qualite)
    for mot, r in ROLES_DEVINES:
        if mot in q:
            role = r
            break
    return nom.strip(), {'role': role, 'qualite_declaree': qualite.strip()[:160]}


def propositions_depuis(reponses):
    """Réponses → propositions (genre, valeur, détail), dans l'ordre du questionnaire ; aucune interprétation au-delà de la date en tête de ligne
    et du rôle deviné d'une partie (que l'avocat corrige)."""
    out = []
    for cle, _, forme, genre in QUESTIONS:
        brut = str(reponses.get(cle) or '').strip()
        if not genre or not brut:
            continue
        lignes = [brut] if forme == 'texte' else [x.strip() for x in brut.split('\n') if x.strip()][:MAX_LIGNES]
        for ligne in lignes:
            ligne = ligne[:MAX_LIGNE] if forme == 'lignes' else ligne[:MAX_REPONSE]
            if genre == 'partie':
                nom, detail = _partie_ligne(ligne)
                if nom:
                    out.append((genre, cle, nom[:160], detail))
            elif genre in ('fait', 'date'):
                jour, reste = _date_ligne(ligne) if forme == 'lignes' else ('', ligne)
                valeur = (('Motif de la consultation : ' + reste) if cle == 'objet' else reste) or ligne
                out.append((genre, cle, valeur, {'date': jour}))
            else:
                out.append((genre, cle, ligne, {}))
    return out


def repondre_questionnaire(desk, personne_, acces_id, champs):
    """Réponses du client (ou de son représentant autorisé), une fois ; gardées telles quelles avec leur origine, puis découpées en propositions
    pour la fiche, que l'avocat accepte une à une. Rien n'entre dans la fiche ici."""
    E = _E()
    a = E._controle_client(desk, personne_, acces_id, None, reserve=True)
    q = questionnaire(desk, a['id'])
    if not q:
        raise Stop('introuvable')
    if q['etat'] == 'repondu':
        raise Stop('deja_fait')
    reponses = {}
    for cle, _, _, _ in QUESTIONS:
        v = E.texte(champs.get(cle), MAX_REPONSE)
        if v:
            reponses[cle] = v
    if not reponses:
        raise Stop('reponses_requises')
    quand = maintenant()
    mention = E.mention(a['qualite'], E._date_lisible(desk, quand))
    n = desk.db.execute("UPDATE ec2_questionnaires56121 SET etat='repondu', reponses=?, empreinte=?, origine=?, repondu_le=? WHERE id=? AND etat='envoye'",
                        (_canon(reponses), _sha(_canon(reponses)), a['qualite'], quand, q['id'])).rowcount
    if n != 1:
        desk.db.rollback()
        raise Stop('deja_fait')
    for rang, (genre, source, valeur, detail) in enumerate(propositions_depuis(reponses)):
        desk.db.execute('INSERT INTO ec2_propositions_fiche56121(id,questionnaire_id,acces_id,matter_id,genre,rang,source,valeur,detail,mention,etat,cree_le) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (_id('ecpf'), q['id'], a['id'], a['matter_id'], genre, rang, source, valeur, _canon(detail), mention, 'proposee', quand))
    E._journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'questionnaire_accueil_repondu', q['id'], {'questions': sorted(reponses)}, commit=False)
    desk.db.commit()
    return q['id']


def propositions_fiche(desk, acces_id):
    return [dict(r) for r in desk.db.execute('SELECT * FROM ec2_propositions_fiche56121 WHERE acces_id=? ORDER BY rang', (str(acces_id),))]


def decider_fiche(desk, acteur_, pid, data, decision):
    """Une valeur déclarée par le client, acceptée (corrigée au besoin) ou écartée par un avocat. Accepter écrit dans la fiche du dossier :
    partie → onglet Parties ; fait, date, pièce → mémoire du dossier, avec la mention d'origine. Une valeur à la fois ; rien en lot."""
    from . import dossiers5697 as D, fiche5698
    E = _E()
    a = E._acteur(acteur_)
    E._personne(desk, a)
    E._valideur(a)
    if not E.IDENT.fullmatch(str(pid or '')):
        raise Stop('introuvable')
    p = desk.db.execute('SELECT * FROM ec2_propositions_fiche56121 WHERE id=?', (str(pid),)).fetchone()
    if not p:
        raise Stop('introuvable')
    r = E._acces_cabinet(desk, a, p['acces_id'])
    if p['etat'] != 'proposee':
        raise Stop('deja_decide')
    E._version(p, data.get('version'))
    quand = maintenant()
    if decision == 'ecarter':
        desk.db.execute("UPDATE ec2_propositions_fiche56121 SET etat='ecartee', decide_par=?, decide_le=?, version=version+1 WHERE id=? AND etat='proposee'",
                        (a.compte, quand, p['id']))
        E._journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'fiche_valeur_ecartee', p['id'], {'genre': p['genre']})
        return {'id': p['id'], 'etat': 'ecartee', 'message': 'Valeur écartée : rien n’entre dans la fiche du dossier.'}
    valeur = E.texte(data.get('valeur') if data.get('valeur') is not None else p['valeur'], MAX_REPONSE)
    if not valeur:
        raise Stop('valeur_requise')
    detail = json.loads(p['detail'] or '{}')
    if p['genre'] == 'partie':
        role = str(data.get('role') or detail.get('role') or '')
        if role not in D.ROLES_PARTIES or role == 'juridiction':
            raise Stop('role_partie_inconnu')
        if not D.resoudre(desk, r['matter_id']):
            raise Stop('dossier_hors_registre')                  # onglet Parties : registre unique des dossiers seulement
        try:
            out = fiche5698.ajouter_partie(desk, acteur_, r['matter_id'], {'nom': valeur[:160], 'role': role, 'note': p['mention'][:1000]}, 'ec2-' + p['id'])
        except D.Refus as ex:
            raise Stop('partie_en_double' if str(ex) == 'partie_en_double' else 'partie_invalide') from None
        cible, cible_id, libelle = 'partie', str(out.get('id') or ''), 'Partie ajoutée à l’onglet Parties'
        detail['role'] = role
    else:
        from .legal_memory import upsert_record
        jour = E._jour(data.get('date') if data.get('date') is not None else detail.get('date'))
        if p['genre'] == 'date' and not jour:
            raise Stop('date_requise')
        genre_memoire = {'fait': 'event' if jour else 'other', 'date': 'deadline' if jour and jour >= E._aujourdhui(desk).isoformat() else 'event',
                         'piece': 'document'}[p['genre']]
        prefixe = {'fait': '', 'date': 'Date déclarée : ', 'piece': 'Document détenu par le client : '}[p['genre']]
        sid = 'ec2-' + p['id']
        source = {'id': sid, 'kind': 'lawyer_validated_fact', 'path': 'espace-client/questionnaire-accueil/' + p['questionnaire_id'], 'modified': quand,
                  'excerpt': valeur}
        cible_id = upsert_record(desk, r['matter_id'], {'record_type': genre_memoire, 'title': (prefixe + valeur)[:500],
                                                        'content': '%s : %s%s' % (p['mention'], prefixe, valeur), 'event_date': jour, 'source_ids': [sid],
                                                        'confidence': 'medium', 'status': 'confirmed'}, [source], origin='espace_client56121')
        cible, libelle = 'memoire', 'Repris dans la mémoire du dossier (Faits), avec la mention « déclaré par le client »'
        detail['date'] = jour
    desk.db.execute("UPDATE ec2_propositions_fiche56121 SET etat='acceptee', valeur=?, detail=?, decide_par=?, decide_le=?, cible=?, cible_id=?, version=version+1 "
                    "WHERE id=? AND etat='proposee'", (valeur, _canon(detail), a.compte, quand, cible, cible_id, p['id']))
    E._journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'fiche_valeur_acceptee', p['id'], {'genre': p['genre'], 'cible': cible})
    return {'id': p['id'], 'etat': 'acceptee', 'cible': cible, 'cible_id': cible_id, 'message': libelle + '.'}


# ================================================================================================ tâche périodique
def traiter(desk):
    """Appelé par ``espace_client56120.traiter_en_attente`` : projets d'avancement (jamais envoyés), horodatages qualifiés en attente."""
    ensure_schema(desk)
    out = {}
    for nom, fn in (('notifications', detecter_etapes), ('horodatages', horodater_en_attente)):
        try:
            out[nom] = fn(desk)
        except (Stop, sqlite3.Error, ValueError):
            if desk.db.in_transaction:
                desk.db.rollback()
            out[nom] = 0
    return out


# ================================================================================================ rendu : client
def a_faire(desk, acces):
    """Entrée de « Ce que je dois faire » : le questionnaire d'accueil à remplir (client ou représentant autorisé)."""
    if acces['phase'] != 'ouvert' or acces['qualite'] == 'tiers':
        return []
    q = questionnaire(desk, acces['id'])
    if q and q['etat'] == 'envoye':
        return [{'genre': 'questionnaire', 'libelle': 'Répondre au questionnaire d’accueil', 'echeance': '', 'cible': 'questionnaire'}]
    return []


def accuse_ligne_html(desk, ctx, acces, depot, accuses):
    """Ligne « Accusé de réception » d'un dépôt (rubrique Documents, « Reçus de vous »)."""
    acc = accuses.get(depot['id'])
    if not acc:
        return ''
    E = _E()
    lien = E._lien(ctx, '/a/%s/accuse/%s' % (acces['id'], acc['id']), 'Télécharger l’accusé')
    return ('<div class="ec121-accuse"><p><strong>Accusé de réception n° %s</strong> — reçu le %s (heure du serveur du cabinet)</p>'
            '<p class="ec120-empreinte">Empreinte SHA-256 : <code data-ec121="sha256">%s</code></p><p>%s</p></div>') % (
        e(acc['numero']), e(_heure_lisible(desk, acc['recu_le'])), e(acc['sha256']), lien)


def accuse_notice_html(desk, ctx, acces, aid):
    """Encadré affiché après un dépôt : l'accusé complet (numéro, heure du serveur, nom, taille, empreinte)."""
    try:
        acc = accuse_client(desk, acces, aid)
    except Stop:
        return ''
    E = _E()
    demande = _libelle_demande(desk, acc['demande'])
    lignes = (('Numéro', acc['numero']), ('Reçu le', '%s (heure du serveur du cabinet, %s)' % (_heure_lisible(desk, acc['recu_le']), acc['fuseau'])),
              ('Fichier', acc['nom']), ('Taille', '%d octets' % int(acc['taille'])), ('Empreinte SHA-256', acc['sha256']),
              ('Pièce demandée', demande or 'Dépôt libre'))
    dl = ''.join('<div class="ec120-ligne"><dt>%s</dt><dd>%s</dd></div>' % (e(k), ('<code data-ec121="sha256">%s</code>' % e(v)) if k == 'Empreinte SHA-256' else e(v))
                 for k, v in lignes)
    courriel = {'envoye': 'Une copie vous a été envoyée par courriel.'}.get(acc['courriel'].split(':')[0], '')
    return ('<section class="ec120-carte ec121-accuse-carte" id="accuse" role="status" aria-labelledby="ec121-accuse-t"><h2 id="ec121-accuse-t">Accusé de réception</h2>'
            '<dl class="ec120-champs">%s</dl><p class="ec120-muted">%s</p>%s<p>%s</p></section>') % (
        dl, e(MENTION_ACCUSE), ('<p class="ec120-muted">%s</p>' % e(courriel)) if courriel else '',
        E._lien(ctx, '/a/%s/accuse/%s' % (acces['id'], acc['id']), 'Télécharger l’accusé', 'ec120-btn ec120-secondaire'))


def questionnaire_html(desk, ctx, acces):
    """Page du questionnaire d'accueil (client) : questions, ou réponses déjà envoyées (lecture)."""
    E = _E()
    q = questionnaire(desk, acces['id'])
    if not q or acces['qualite'] == 'tiers':
        return E._neutre_html()
    intro = ('<p>%s</p><p class="ec120-muted">Vos réponses sont transmises au cabinet comme des informations « déclarées par vous » ; '
             'l’avocat les vérifie avant de les reprendre dans votre dossier.</p>') % e('Ce questionnaire prépare votre premier rendez-vous. Répondez à ce que vous savez ; '
                                                                                     'vous pourrez compléter lors de l’entretien.')
    if q['etat'] == 'repondu':
        lignes = ''.join('<div class="ec120-ligne"><dt>%s</dt><dd>%s</dd></div>' % (e(lib), e(q['reponses'].get(cle, '')) or '—') for cle, lib, _, _ in QUESTIONS
                         if q['reponses'].get(cle))
        return ('<section class="ec120-carte ec120-large" aria-labelledby="ec121-qa-t"><h1 id="ec121-qa-t">Questionnaire d’accueil</h1>'
                '<p class="ec120-ok" role="status">Réponses envoyées le %s. Merci : le cabinet les examine avant votre rendez-vous.</p>'
                '<dl class="ec120-champs">%s</dl><p class="ec120-muted">%s</p></section>') % (
            e(E._date_lisible(desk, q['repondu_le'])), lignes, e(E.mention(q['origine'], E._date_lisible(desk, q['repondu_le']))))
    if acces['phase'] != 'ouvert':
        return E._neutre_html()
    champs = ''
    for cle, lib, forme, _ in QUESTIONS:
        ident = 'ec121-q-' + cle
        champs += '<label for="%s">%s</label><textarea id="%s" name="%s" rows="%d" maxlength="%d"></textarea>' % (
            ident, e(lib), ident, cle, 3 if forme == 'texte' else 5, MAX_REPONSE)
    form = E._formulaire(ctx, '/a/%s/questionnaire' % acces['id'], champs, 'Envoyer mes réponses au cabinet', 'ec120-btn ec120-principal',
                         confirmer='Envoyer vos réponses ? Vous ne pourrez plus les modifier ici (vous pourrez compléter lors du rendez-vous).')
    return ('<section class="ec120-carte ec120-large" aria-labelledby="ec121-qa-t"><h1 id="ec121-qa-t">Questionnaire d’accueil</h1>%s%s</section>') % (intro, form)


# ================================================================================================ rendu : cabinet (fiche du dossier)
def _form(route, champs, bouton, cls='ax-btn ghost', confirmer='', extra=''):
    return _E()._form_cabinet(route, champs, bouton, cls, confirmer, extra)


def bloc_acces_html(desk, a, x, peut):
    """Compléments de la carte d'un accès (fiche du dossier) : accusés de réception, projets d'avancement, questionnaire d'accueil."""
    E = _E()
    out = ''
    # accusés de réception
    accs = list(accuses_acces(desk, x['id']).values())
    if accs:
        lignes = ''.join('<li>%s — %s — %s · %s · <code>%s</code> · %s</li>' % (
            e(r['numero']), e(_heure_lisible(desk, r['recu_le'])), e(r['nom_enregistre']), e(E._taille(r['taille'])), e(r['sha256']),
            e({'envoye': 'envoyé par courriel', 'non_regle': 'visible dans l’espace', 'echec': 'courriel non parti (visible dans l’espace)',
               'a_envoyer': 'courriel en attente'}.get(r['courriel'].split(':')[0], 'courriel refusé par la politique des données (visible dans l’espace)')))
            for r in accs[:30])
        out += '<details class="d79-fold"><summary>Accusés de réception (%d)</summary><ul class="ec121-accuses">%s</ul></details>' % (len(accs), lignes)
    # projets d'avancement
    nots = notifications(desk, x['id'])
    if nots:
        lignes = ''
        for n in nots:
            etapes = ', '.join(str(s.get('libelle') or '') for s in json.loads(n['etapes'] or '[]'))
            if n['etat'] == 'proposee' and peut and x['etat'] == 'actif':
                action = _form('notification/%s/valider' % n['id'], {'version': n['version']}, 'Valider et envoyer au client', 'ax-btn',
                               'Envoyer ce message d’avancement au client ?', extra=(
                                   '<label>Objet <input name="objet" maxlength="200" value="%s"></label>'
                                   '<label>Message <textarea name="texte" rows="8" maxlength="6000">%s</textarea></label>') % (e(n['objet'], quote=True), e(n['texte'])))
                action += _form('notification/%s/ecarter' % n['id'], {'version': n['version']}, 'Écarter')
            else:
                action = '<p class="ax-muted">%s%s</p>' % (e(ETATS_NOTIFICATION.get(n['etat'], n['etat'])),
                                                          (' — %s, %s' % (e(n['decide_par']), e(E._date_lisible(desk, n['decide_le'])))) if n['decide_le'] else '')
            lignes += '<li class="ec121-notification"><p><strong>%s</strong> <span class="ax-muted">— étapes : %s ; projet du %s</span></p>%s</li>' % (
                e(ETATS_NOTIFICATION.get(n['etat'], '')), e(etapes), e(E._date_lisible(desk, n['cree_le'])), action)
        attente = sum(1 for n in nots if n['etat'] == 'proposee')
        out += ('<details class="d79-fold"%s><summary>Avancement : projets de message (%d à valider)</summary><p class="ax-muted">Rien ne part sans votre '
                'validation ; corrigez le texte au besoin.</p><ul>%s</ul></details>') % (' open' if attente else '', attente, lignes)
    # questionnaire d'accueil
    q = questionnaire(desk, x['id'])
    if q:
        if q['etat'] == 'envoye':
            out += '<p class="ax-muted ec121-qa">Questionnaire d’accueil joint le %s : en attente des réponses.</p>' % e(E._date_lisible(desk, q['joint_le']))
        else:
            props = propositions_fiche(desk, x['id'])
            lignes = ''.join(_proposition_html(desk, p, peut and x['etat'] == 'actif') for p in props)
            questions = q['reponses'].get('questions', '')
            a_decider = sum(1 for p in props if p['etat'] == 'proposee')
            out += ('<details class="d79-fold ec121-qa"%s><summary>Questionnaire d’accueil : %d valeur(s) à décider</summary><p class="ax-muted">%s</p>'
                    '<p class="ax-muted">Chaque valeur entre dans la fiche du dossier seulement si vous l’acceptez.</p>%s<ul class="ec121-propositions">%s</ul></details>') % (
                ' open' if a_decider else '', a_decider, e(E.mention(q['origine'], E._date_lisible(desk, q['repondu_le']))),
                ('<p><strong>Questions du client pour le rendez-vous :</strong> %s</p>' % e(questions)) if questions else '', lignes)
    elif peut and x['etat'] == 'actif' and x.get('qualite', 'client') != 'tiers':
        out += _form('acces/%s/questionnaire' % x['id'], {}, 'Joindre le questionnaire d’accueil')
    return out


def _proposition_html(desk, p, peut):
    from .dossiers5697 import ROLES_PARTIES
    detail = json.loads(p['detail'] or '{}')
    tete = '<strong>%s</strong> · %s' % (e(GENRES_FICHE.get(p['genre'], p['genre'])), e(p['valeur']))
    if detail.get('date'):
        tete += ' · %s' % e(_E()._date_lisible(desk, detail['date']))
    if detail.get('qualite_declaree'):
        tete += ' · « %s »' % e(detail['qualite_declaree'])
    if p['etat'] != 'proposee' or not peut:
        return '<li class="ec121-proposition">%s <span class="ax-muted">— %s</span></li>' % (tete, e(ETATS_FICHE.get(p['etat'], p['etat'])))
    extra = '<label>Valeur reprise <input name="valeur" maxlength="400" value="%s"></label>' % e(p['valeur'], quote=True)
    if p['genre'] == 'partie':
        extra += '<label>Rôle <select name="role">%s</select></label>' % ''.join(
            '<option value="%s"%s>%s</option>' % (k, ' selected' if k == detail.get('role') else '', e(v)) for k, v in ROLES_PARTIES.items() if k != 'juridiction')
    elif p['genre'] in ('fait', 'date'):
        extra += '<label>Date <input type="date" name="date" value="%s"></label>' % e(detail.get('date') or '', quote=True)
    return '<li class="ec121-proposition" data-ec121-genre="%s"><p>%s</p>%s%s</li>' % (
        e(p['genre'], quote=True), tete, _form('fiche/%s/accepter' % p['id'], {'version': p['version']}, 'Accepter dans la fiche', 'ax-btn', extra=extra),
        _form('fiche/%s/ecarter' % p['id'], {'version': p['version']}, 'Écarter'))


def bloc_dossier_html(desk, m, peut):
    """En tête du bloc « Espace client » : recherche des étapes franchies (avocat, administrateur)."""
    if not peut:
        return ''
    return _form('dossier/%s/avancement' % m['id'], {}, 'Rechercher les étapes franchies (projets d’avancement)')


def reglages_html(desk):
    """Compléments de Paramètres › Espace client (administrateur)."""
    r = reglages(desk)
    cases = ''.join('<label class="ec120-case"><input type="checkbox" name="%s"%s> %s</label>' % (k, ' checked' if r[k] else '', e(lib)) for k, lib in (
        ('questionnaire_defaut', 'Joindre le questionnaire d’accueil aux invitations (case cochée par défaut)'),
        ('accuse_courriel', 'Envoyer aussi l’accusé de réception d’un dépôt par courriel (sinon : visible dans l’espace seulement)'),
        ('notif_courriel', 'Envoyer aussi par courriel les messages d’avancement validés'),
        ('horodatage_qualifie', 'Horodatage qualifié des accusés de réception (si le service d’horodatage est réglé)')))
    freq = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if r['notif_frequence'] == k else '', e(v)) for k, v in FREQUENCES.items())
    tons = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if r['notif_ton'] == k else '', e(v)) for k, v in TONS.items())
    return cases + ('<label>Notifications d’avancement <select name="notif_frequence">%s</select></label><label>Ton des projets <select name="notif_ton">%s</select></label>'
                    '<p class="ax-muted">Les courriels passent par la politique des données du cabinet (outil « Courriel »). Un projet de message n’est jamais '
                    'envoyé sans votre validation.</p>') % (freq, tons)


# ================================================================================================ routes du cabinet (sous ``m56120/espace/``)
ECRITURES = {('notification', 'valider'): ('administrateur', 'avocat'), ('notification', 'ecarter'): ('administrateur', 'avocat'),
             ('fiche', 'accepter'): ('administrateur', 'avocat'), ('fiche', 'ecarter'): ('administrateur', 'avocat'),
             ('dossier', 'avancement'): ('administrateur', 'avocat'), ('acces', 'questionnaire'): ('administrateur', 'avocat')}


def api(desk, a, parts, data):
    """Écritures du lot (rôle déjà contrôlé par ``espace_client56120.allowed``) ; None si la route n'est pas du lot."""
    genre, ident, verbe = parts
    if genre == 'notification':
        return (valider_notification if verbe == 'valider' else ecarter_notification)(desk, a, ident, data)
    if genre == 'fiche':
        return decider_fiche(desk, a, ident, data, 'accepter' if verbe == 'accepter' else 'ecarter')
    if (genre, verbe) == ('dossier', 'avancement'):
        return rechercher_avancement(desk, a, ident)
    if (genre, verbe) == ('acces', 'questionnaire'):
        return joindre_a_acces(desk, a, ident, data)
    return None
