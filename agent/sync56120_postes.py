"""5.6.120 (lot PV2) : plusieurs postes sans serveur Linux — compléments de la « Synchronisation des postes » 5.6.108 (``sync56108*``).

Aucun second mécanisme : mêmes opérations signées, même canal chiffré de la liaison (``liaison56103``), mêmes contrôles avant écriture.
Décisions de l'avocat (2026-12-08) : partir de la synchronisation 5.6.108 ; factures numérotées par l'outil de facturation en ligne ;
autorité de secours sur un second poste désigné ; chiffrement du disque recommandé, non exigé ; télétravail par VPN ; fusion automatique des
seuls champs distincts ; Syncthing non intégré ; ordre des étapes 0, 1, 3, 2, 4, 5.

Étape 1 — ne rien perdre :
- **Autorité de secours** : le poste autorité désigne un second poste membre (champ facultatif ``secours`` de ``espace.membres``, signé par
  l'autorité). La **bascule** n'a lieu que par un geste d'administrateur sur le poste de secours (confirmation et motif obligatoires) : il signe
  une nouvelle version des membres dont il est l'autorité, avec un saut de version (``SAUT_BASCULE``) pour l'emporter sur une version
  concurrente de l'ancienne autorité. Chaque poste ne l'accepte que de la part du secours connu ; elle est journalisée des deux côtés
  (``sync56120_bascules`` et journal d'audit).
- **Remplacer un poste perdu** : en un geste de l'autorité, le poste neuf (demande d'adhésion) est accepté et l'ancien retiré ; liste de
  contrôle des secrets à changer.
- **Seul détenteur** : dossiers que ce poste est seul à détenir (non partagés, ou partagés sans copie connue ailleurs) ; date du dernier
  échange réussi avec chaque poste.

Étape 3 — facturation : la numérotation des factures relève de l'outil en ligne ; en mode plusieurs postes, AxiorHub refuse d'émettre un
numéro local (``numerotation_unique_plusieurs_postes``). Les temps passés circulent (``sync56120_domaines``).

Étape 2 — conflits : fusion automatique en trois points (ancêtre commun, versions concurrentes) des seuls champs distincts ; un même champ
modifié des deux côtés (ou un champ sensible du dossier : référence, client, confidentialité) reste un conflit présenté à une personne ; une
suppression face à une modification reste un conflit ; aucune version perdue (le journal garde tout). La fusion n'émet aucune opération :
chaque poste la calcule de façon déterministe à partir des mêmes têtes ; la modification locale suivante les référence toutes.

Étape 5 — sécurité : rôles partagés par personne (champ facultatif ``role`` des personnes d'``espace.membres``, signé par l'autorité : un
poste ne s'élève jamais lui-même) revérifiés à la réception ; journal des réceptions et des détenteurs ; recommandation de chiffrement du
disque (non bloquante) ; plage VPN admise sur décision de l'administrateur (``liaison56103``).

Compatibilité : un champ ou un type nouveau n'est émis que si tous les postes membres annoncent le domaine correspondant (``capables``) ; un
poste 5.6.108 à 5.6.119 n'est donc jamais bloqué par une forme qu'il ne connaît pas.
"""
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
import time

from .common import Stop
from . import sync56108 as S

SAUT_BASCULE = 1000
ROLES_PARTAGES = ('administrateur', 'avocat', 'assistant')
ROLE_PAR_DEFAUT = 'avocat'          # espaces antérieurs (aucun rôle publié) : comportement inchangé
GENRES_FUSION = ('dossier', 'tache', 'evenement', 'contact', 'temps')
SENSIBLES = {'dossier': ('reference', 'client', 'confidentialite')}
CHAMPS_DOSSIER_PROTEGES = ('statut', 'confidentialite', 'reference', 'client')
TYPES_INTERDITS_ASSISTANT = ('dossier.cloture', 'dossier.resolution', 'espace.pause', 'mission.attribution', 'mission.abandon', 'mission.reprise')
MAX_DETENTION = 5000

SCHEMA = '''
CREATE TABLE IF NOT EXISTS sync56120_secours(espace TEXT PRIMARY KEY, secours TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 0,
  maj_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync56120_bascules(id INTEGER PRIMARY KEY AUTOINCREMENT, espace TEXT NOT NULL, ancienne TEXT NOT NULL, nouvelle TEXT NOT NULL,
  version INTEGER NOT NULL, sens TEXT NOT NULL, par TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '', quand TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync56120_fusions(objet TEXT PRIMARY KEY, tetes TEXT NOT NULL, base TEXT NOT NULL DEFAULT '', fusionnable INTEGER NOT NULL DEFAULT 0,
  champs TEXT NOT NULL DEFAULT '[]', conflits TEXT NOT NULL DEFAULT '[]', quand TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync56120_receptions(objet TEXT NOT NULL, origine TEXT NOT NULL, relais TEXT NOT NULL, premiere TEXT NOT NULL,
  derniere TEXT NOT NULL, nombre INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(objet, origine, relais));
CREATE TABLE IF NOT EXISTS sync56120_detenteurs(objet TEXT NOT NULL, poste TEXT NOT NULL, depuis TEXT NOT NULL, maj_le TEXT NOT NULL,
  PRIMARY KEY(objet, poste));
CREATE TABLE IF NOT EXISTS sync56120_temps_annules(objet TEXT PRIMARY KEY, matter TEXT NOT NULL DEFAULT '', ligne TEXT NOT NULL, origine TEXT NOT NULL,
  quand TEXT NOT NULL);
'''

# Export de réversibilité (``export5688.MODULES_DECLARANTS``) : journal technique de synchronisation exclu comme celui de 5.6.108 ; temps
# annulés sur un autre poste exportés avec les temps (copie gardée, jamais supprimée).
_SYNC = ('Journal de synchronisation entre postes (autorité de secours, fusions, réceptions et détenteurs) : les objets métier qu’il décrit '
         'sont exportés par leurs propres tables (5.6.120, lot PV2).')
EXPORT = (('temps', 'temps_annules_sur_un_autre_poste', 'sync56120_temps_annules', 'desk.sqlite3', 'matter'),)
EXPORT_EXCLUES = tuple((t, _SYNC) for t in ('sync56120_secours', 'sync56120_bascules', 'sync56120_fusions', 'sync56120_receptions',
                                             'sync56120_detenteurs'))


def ensure_schema(desk):
    if desk.db.in_transaction:
        desk.db.commit()
    if not S.schema_complet(desk.db, SCHEMA):
        desk.db.executescript(SCHEMA)
    desk.db.commit()


def _pret(desk):
    return S._table(desk.db, 'sync56120_secours')


# ------------------------------------------------------------------------------------------------ compatibilité (domaines annoncés)
def _domaines(desk, poste):
    r = desk.db.execute('SELECT domaines FROM sync56108_capacites WHERE poste=?', (poste,)).fetchone()
    try:
        return json.loads(r[0]) if r else []
    except (TypeError, ValueError):
        return []


def capables(desk, espace, domaine):
    """Vrai si tous les autres postes membres actifs de l'espace annoncent ``domaine`` (forme nouvelle émise sans bloquer personne)."""
    moi = S._ident(desk).id
    for r in desk.db.execute('SELECT poste FROM sync56108_membres WHERE espace=? AND retire=0 AND poste<>?', (espace, moi)).fetchall():
        if domaine not in _domaines(desk, r[0]):
            return False
    return True


def postes_a_mettre_a_jour(desk, espace, domaine):
    moi = S._ident(desk).id
    return [r['nom'] or 'Poste' for r in desk.db.execute('SELECT poste, nom FROM sync56108_membres WHERE espace=? AND retire=0 AND poste<>?',
                                                         (espace, moi)).fetchall() if domaine not in _domaines(desk, r['poste'])]


# ------------------------------------------------------------------------------------------------ membres : charge commune
def charge_membres(desk, row, membres, version, secours=None):
    """Charge d'``espace.membres`` (remplace la forme 5.6.108) : rôles et secours seulement si tous les postes les comprennent."""
    espace = row['id']
    roles_ok = capables(desk, espace, 'roles')
    sec = secours_de(desk, espace) if secours is None else secours
    out = []
    for m in membres:
        pers = []
        for p in m['personnes']:
            q = {'gid': p['gid'], 'nom': p['nom']}
            if roles_ok and p.get('role') in ROLES_PARTAGES:
                q['role'] = p['role']
            pers.append(q)
        out.append({'poste': m['poste'], 'cle': m['cle'], 'nom': m['nom'], 'personnes': pers, 'retire': bool(m['retire'])})
    cats = row['categories']
    ch = {'nom': row['nom'], 'parent': row['parent'], 'autorite': row['autorite'], 'dossier': row['dossier'], 'version': int(version),
          'categories': json.loads(cats or '{}') if isinstance(cats, str) else dict(cats or {}), 'membres': out}
    actifs = {m['poste'] for m in out if not m['retire']}
    if sec and sec in actifs and sec != ch['autorite'] and capables(desk, espace, 'secours'):
        ch['secours'] = sec
    return ch


def valider_extension(charge):
    """Champs facultatifs 5.6.120 d'une charge ``espace.membres`` (forme déjà vérifiée par ``sync56108.valider_membres``)."""
    if 'secours' in charge:
        s = charge['secours']
        actifs = [m['poste'] for m in charge['membres'] if not m['retire']]
        if not isinstance(s, str) or not S.POSTE_RE.fullmatch(s) or s not in actifs or s == charge['autorite']:
            raise Stop('operation_invalide')


def _emettre_membres(desk, esp, membres, version, ident, secours=None):
    op = S.emettre(desk, esp['id'], 'espace.membres', esp['id'], charge_membres(desk, esp, sorted(membres, key=lambda m: m['poste']), version, secours),
                   None, ident)
    S._appliquer_membres(desk, op)
    return op


# ------------------------------------------------------------------------------------------------ autorité de secours
def secours_de(desk, espace):
    if not _pret(desk):
        return ''
    r = desk.db.execute('SELECT secours FROM sync56120_secours WHERE espace=?', (espace,)).fetchone()
    return r[0] if r else ''


def noter_secours(desk, espace, secours, version):
    """Dans la transaction d'application d'une version des membres (plus récente) : secours désigné par cette version (vide : aucun)."""
    if not _pret(desk):
        return
    desk.db.execute('INSERT INTO sync56120_secours(espace,secours,version,maj_le) VALUES(?,?,?,?) ON CONFLICT(espace) DO UPDATE SET '
                    'secours=excluded.secours, version=excluded.version, maj_le=excluded.maj_le WHERE excluded.version>=sync56120_secours.version',
                    (espace, str(secours or ''), int(version), S._maintenant()))


def bascule_admise(desk, esp, op):
    """Version des membres signée par le poste de secours connu, qui s'y déclare autorité : seule bascule acceptée."""
    ch = op.get('charge') if isinstance(op.get('charge'), dict) else {}
    sec = secours_de(desk, esp['id'])
    return bool(sec) and op.get('origine') == sec and ch.get('autorite') == sec and sec != esp['autorite']


def noter_bascule(desk, espace, ancienne, nouvelle, version, par='', motif=''):
    if not _pret(desk):
        return
    sens = 'emise' if nouvelle == S._ident(desk).id else 'recue'
    desk.db.execute('INSERT INTO sync56120_bascules(espace,ancienne,nouvelle,version,sens,par,motif,quand) VALUES(?,?,?,?,?,?,?,?)',
                    (espace, ancienne, nouvelle, int(version), sens, str(par)[:80], str(motif)[:300], S._maintenant()))


def _espaces_autorite(desk, ident):
    """Espace du cabinet et sous-espaces dont ce poste est l'autorité."""
    return desk.db.execute("SELECT * FROM sync56108_espaces WHERE autorite=? AND etat='actif' ORDER BY parent, cree_le", (ident.id,)).fetchall()


def designer_secours(desk, poste, par=''):
    """Poste autorité : désigne (ou retire, ``poste`` vide) l'autorité de secours dans l'espace du cabinet et dans les sous-espaces dont il est
    l'autorité et où ce poste est membre."""
    esp = S.espace_cabinet(desk)
    ident = S._ident(desk)
    if esp is None or esp['autorite'] != ident.id:
        raise Stop('autorite_requise')
    poste = str(poste or '')
    if poste:
        if poste == ident.id or not S.membre_actif(desk, esp['id'], poste):
            raise Stop('secours_invalide')
        if not capables(desk, esp['id'], 'secours'):
            raise Stop('postes_a_mettre_a_jour')
    n = 0
    for e in _espaces_autorite(desk, ident):
        if poste and not S.membre_actif(desk, e['id'], poste):
            continue
        if secours_de(desk, e['id']) == poste:
            continue
        with S._tx(desk):
            _emettre_membres(desk, e, S._membres_actuels(desk, e['id']), e['version'] + 1, ident, poste)
        n += 1
    desk.audit('sync56120_secours_designe', {'poste': poste, 'espaces': n, 'par': str(par)[:80]})
    return {'secours': poste, 'espaces': n}


def basculer(desk, par='', motif='', confirme=False, retirer_ancien=False):
    """Poste de secours, geste d'administrateur : devient l'autorité des espaces où il est désigné secours. Journalisé ; jamais automatique."""
    if confirme is not True:
        raise Stop('confirmation_bascule_requise')
    motif = S._nom(motif, 300)
    if len(motif) < 3:
        raise Stop('motif_bascule_requis')
    ident = S._ident(desk)
    cibles = [e for e in desk.db.execute("SELECT * FROM sync56108_espaces WHERE etat='actif' AND autorite<>? ORDER BY parent, cree_le",
                                         (ident.id,)).fetchall() if secours_de(desk, e['id']) == ident.id]
    if not cibles:
        raise Stop('secours_non_designe')
    faites = []
    for e in cibles:
        ancienne = e['autorite']
        membres = [dict(m, retire=True) if (retirer_ancien and m['poste'] == ancienne) else m for m in S._membres_actuels(desk, e['id'])]
        row = dict(e)
        row['autorite'] = ident.id
        version = e['version'] + SAUT_BASCULE
        with S._tx(desk):
            op = S.emettre(desk, e['id'], 'espace.membres', e['id'], charge_membres(desk, row, membres, version, ''), None, ident)
            S._appliquer_membres(desk, op)
            desk.db.execute('UPDATE sync56120_bascules SET par=?, motif=? WHERE id=(SELECT MAX(id) FROM sync56120_bascules WHERE espace=?)',
                            (str(par)[:80], motif, e['id']))
        faites.append({'espace': e['id'], 'ancienne': ancienne, 'version': version})
    desk.audit('sync56120_bascule_autorite', {'espaces': len(faites), 'anciennes': sorted({f['ancienne'] for f in faites}), 'retire': bool(retirer_ancien),
                                              'motif': motif, 'par': str(par)[:80]})
    return {'espaces': len(faites), 'retire': bool(retirer_ancien)}


def remplacer_poste(desk, ancien, nouveau, par='', role=None):
    """Poste autorité : un seul geste — la demande d'adhésion du poste neuf est acceptée ET l'ancien poste (perdu ou volé) est retiré, dans une
    même version des membres du cabinet ; puis retrait de l'ancien dans les sous-espaces dont ce poste est l'autorité."""
    esp = S.espace_cabinet(desk)
    ident = S._ident(desk)
    if esp is None or esp['autorite'] != ident.id:
        raise Stop('autorite_requise')
    ancien, nouveau = str(ancien or ''), str(nouveau or '')
    if ancien == ident.id or not S.membre_actif(desk, esp['id'], ancien):
        raise Stop('introuvable')
    a = desk.db.execute("SELECT * FROM sync56108_adhesions WHERE poste=? AND etat='en_attente'", (nouveau,)).fetchone()
    if not a:
        raise Stop('introuvable')
    from .liaison56103 import _poste
    import base64
    lp = _poste(desk, nouveau)
    if not lp:
        raise Stop('poste_non_appaire')
    personne = {'gid': a['personne'], 'nom': a['personne_nom']}
    if role in ROLES_PARTAGES:
        personne['role'] = role
    membres = [dict(m, retire=True) if m['poste'] == ancien else m for m in S._membres_actuels(desk, esp['id']) if m['poste'] != nouveau]
    membres.append({'poste': nouveau, 'cle': base64.b64encode(bytes(lp['cle_signature'])).decode('ascii'), 'nom': S._nom(lp['nom'], 80),
                    'personnes': [personne], 'retire': False})
    sec = secours_de(desk, esp['id'])
    with S._tx(desk):
        _emettre_membres(desk, esp, membres, esp['version'] + 1, ident, '' if sec == ancien else None)
        desk.db.execute("UPDATE sync56108_adhesions SET etat='acceptee',decide_le=? WHERE poste=?", (S._maintenant(), nouveau))
    for e in _espaces_autorite(desk, ident):
        if e['parent'] and S.membre_actif(desk, e['id'], ancien):
            with S._tx(desk):
                ms = [dict(m, retire=True) if m['poste'] == ancien else m for m in S._membres_actuels(desk, e['id'])]
                _emettre_membres(desk, e, ms, e['version'] + 1, ident, '' if secours_de(desk, e['id']) == ancien else None)
    controle = liste_controle_retrait(desk, ancien)
    desk.audit('sync56120_poste_remplace', {'ancien': ancien, 'nouveau': nouveau, 'par': str(par)[:80]})
    return {'nouveau': a['nom_poste'], 'personne': a['personne_nom'], 'controle': controle}


def liste_controle_retrait(desk, poste):
    """Après le retrait d'un poste : ce qu'il faut changer (ses copies déjà reçues ne s'effacent pas à distance)."""
    out = ['Changez le mot de passe de la session Windows ou Ubuntu de la personne et révoquez ses accès en ligne (messagerie, outil de facturation).',
           'Changez les mots de passe des boîtes de messagerie qui étaient réglées sur ce poste.',
           'Si le poste a été volé : déclarez-le, et considérez comme connus les dossiers qu’il avait reçus.']
    if S._table(desk.db, 'liaison56103_diffusions'):
        for r in desk.db.execute('SELECT libelle, etats FROM liaison56103_diffusions ORDER BY cree_le DESC LIMIT 50').fetchall():
            try:
                etats = json.loads(r['etats'] or '{}')
            except ValueError:
                etats = {}
            if poste in etats:
                out.append('Réglage partagé « %s » reçu par ce poste : changez les clés ou mots de passe qu’il contient.' % (r['libelle'] or 'sans nom'))
    return out


# ------------------------------------------------------------------------------------------------ rôles partagés (étape 5)
def role_de(desk, espace, gid):
    """Rôle publié par l'autorité pour cette personne (espace, puis espace parent) ; ``ROLE_PAR_DEFAUT`` si aucun rôle n'est publié."""
    vus = set()
    e = espace
    while e and e not in vus:
        vus.add(e)
        for r in desk.db.execute('SELECT personnes FROM sync56108_membres WHERE espace=?', (e,)).fetchall():
            try:
                pers = json.loads(r[0] or '[]')
            except ValueError:
                pers = []
            for p in pers:
                if p.get('gid') == gid and p.get('role') in ROLES_PARTAGES:
                    return p['role']
        row = desk.db.execute('SELECT parent FROM sync56108_espaces WHERE id=?', (e,)).fetchone()
        e = row[0] if row else ''
    return ROLE_PAR_DEFAUT


def _etat_connu(desk, objet):
    r = desk.db.execute('SELECT etat FROM sync56108_objets WHERE objet=?', (objet,)).fetchone()
    try:
        etat = json.loads(r[0]) if r and r[0] else {}
    except ValueError:
        etat = {}
    return {k: v for k, v in etat.items() if not k.startswith('_')}


def permis(role, type_, charge, avant):
    """Ce qu'un rôle peut faire circuler (liste fermée ; administrateur et avocat : tout)."""
    if role in ('administrateur', 'avocat'):
        return True
    if role != 'assistant':
        return False
    genre = type_.split('.', 1)[0]
    if type_ in TYPES_INTERDITS_ASSISTANT or genre == 'temps':
        return False
    if genre == 'dossier':
        if not avant:
            return charge.get('confidentialite') != 'reserve' and charge.get('statut') != 'archive'
        return all(charge.get(k) == avant.get(k) for k in CHAMPS_DOSSIER_PROTEGES)
    return True


def verifier_role(desk, op, esp):
    """Réception : le rôle de l'acteur (publié et signé par l'autorité) permet-il cette opération ? ``role_refuse`` sinon, avant toute écriture."""
    if op['type'] == 'espace.membres':
        return
    role = role_de(desk, op['espace'], op['acteur'])
    if not permis(role, op['type'], op['charge'], _etat_connu(desk, op['objet'])):
        raise Stop('role_refuse')


def verifier_role_local(desk, espace, type_, charge, objet):
    """Émission : un poste ne fait jamais circuler ce que son rôle publié ne permet pas (la modification reste locale, motif visible)."""
    p = S.personne_locale(desk)
    if not p or type_ == 'espace.membres':
        return
    if not permis(role_de(desk, espace, p['gid']), type_, charge, _etat_connu(desk, objet) if objet else {}):
        raise Stop('role_insuffisant_partage')


def definir_role(desk, personne, role, par=''):
    """Poste autorité : rôle d'une personne (publié dans les espaces dont ce poste est l'autorité). Seule l'autorité le fait."""
    esp = S.espace_cabinet(desk)
    ident = S._ident(desk)
    if esp is None or esp['autorite'] != ident.id:
        raise Stop('autorite_requise')
    if role not in ROLES_PARTAGES or not S.PERS_RE.fullmatch(str(personne or '')):
        raise Stop('role_invalide')
    if not capables(desk, esp['id'], 'roles'):
        raise Stop('postes_a_mettre_a_jour')
    n = 0
    for e in _espaces_autorite(desk, ident):
        membres = S._membres_actuels(desk, e['id'])
        trouve = False
        for m in membres:
            for p in m['personnes']:
                if p['gid'] == personne:
                    trouve = True
                    p['role'] = role
        if not trouve:
            continue
        with S._tx(desk):
            _emettre_membres(desk, e, membres, e['version'] + 1, ident)
        n += 1
    if not n:
        raise Stop('introuvable')
    desk.audit('sync56120_role_defini', {'personne': personne, 'role': role, 'par': str(par)[:80]})
    return {'role': role, 'espaces': n}


# ------------------------------------------------------------------------------------------------ plusieurs postes, facturation (étape 3)
def plusieurs_postes(desk):
    """Ce poste partage un espace actif avec au moins un autre poste membre (synchronisation non désactivée)."""
    try:
        if S.desactivee(desk):
            return False
        esp = S.espace_cabinet(desk)
        if esp is None:
            return False
        moi = S._ident(desk).id
        return desk.db.execute('SELECT 1 FROM sync56108_membres WHERE espace=? AND retire=0 AND poste<>?', (esp['id'], moi)).fetchone() is not None
    except Exception:   # noqa: BLE001 — schéma absent : poste seul
        return False


def numerotation_a_regler(desk):
    """Plusieurs postes ET autorité de numérotation interne : la numérotation doit être confiée à l'outil de facturation en ligne."""
    if not plusieurs_postes(desk):
        return False
    if not S._table(desk.db, 'b53_entities'):   # lecture seule (jamais de schéma créé pendant l'affichage) : réglage par défaut, interne
        return True
    r = desk.db.execute("SELECT authority FROM b53_entities WHERE id='cabinet'").fetchone()
    return not r or r[0] == 'interne'


# ------------------------------------------------------------------------------------------------ ne rien perdre (étape 1)
def seul_detenteur(desk):
    """Ce que ce poste est seul à détenir : dossiers actifs non partagés, ou partagés sans copie connue sur un autre poste."""
    out = {'non_partages': 0, 'sans_copie': 0, 'temps_non_partages': 0}
    if not S._table(desk.db, 'dossiers5697'):
        return out
    out['non_partages'] = desk.db.execute(
        "SELECT COUNT(*) FROM dossiers5697 WHERE statut='actif' AND id NOT IN (SELECT dossier FROM sync56108_partages) AND id NOT IN "
        "(SELECT local_id FROM sync56108_objets WHERE genre='dossier' AND local_id IS NOT NULL)").fetchone()[0]
    if _pret(desk):
        out['sans_copie'] = desk.db.execute(
            "SELECT COUNT(*) FROM sync56108_objets o WHERE o.genre='dossier' AND o.local_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM sync56120_detenteurs d "
            "WHERE d.objet=o.objet) AND NOT EXISTS (SELECT 1 FROM sync56120_receptions r WHERE r.objet=o.objet)").fetchone()[0]
    if S._table(desk.db, 'time500_entries'):
        out['temps_non_partages'] = desk.db.execute(
            "SELECT COUNT(*) FROM time500_entries WHERE id NOT IN (SELECT local_id FROM sync56108_objets WHERE genre='temps' AND local_id IS NOT NULL)").fetchone()[0]
    return out


def jours_depuis(iso):
    try:
        t = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return max(0, int((datetime.now(timezone.utc) - t).total_seconds() // 86400))


# ------------------------------------------------------------------------------------------------ journal des réceptions et détenteurs
def noter_reception(desk, op, relais):
    """Dans la transaction de réception : qui a transmis quel objet, et quand (« qui détient une copie du dossier DOS-001 ? »)."""
    if not _pret(desk):
        return
    q = S._maintenant()
    desk.db.execute('INSERT INTO sync56120_receptions(objet,origine,relais,premiere,derniere,nombre) VALUES(?,?,?,?,?,1) ON CONFLICT(objet,origine,relais) '
                    'DO UPDATE SET derniere=excluded.derniere, nombre=nombre+1', (op['objet'], op['origine'], relais, q, q))


def noter_detention(desk, poste, curs):
    """Avant l'enregistrement des curseurs accusés par un pair : les objets qu'il détient désormais (accusé durable de sa part)."""
    if not _pret(desk):
        return
    q = S._maintenant()
    for e, origines in curs.items():
        for o, s in origines.items():
            r = desk.db.execute('SELECT seq FROM sync56108_pairs WHERE poste=? AND espace=? AND origine=?', (poste, e, o)).fetchone()
            avant = r[0] if r else 0
            if s <= avant:
                continue
            for (objet,) in desk.db.execute('SELECT DISTINCT objet FROM sync56108_operations WHERE espace=? AND origine=? AND seq>? AND seq<=? LIMIT ?',
                                            (e, o, avant, s, MAX_DETENTION)).fetchall():
                desk.db.execute('INSERT INTO sync56120_detenteurs(objet,poste,depuis,maj_le) VALUES(?,?,?,?) ON CONFLICT(objet,poste) DO UPDATE SET '
                                'maj_le=excluded.maj_le', (objet, poste, q, q))


def detenteurs(desk, objet):
    """Postes connus pour détenir une copie de l'objet : accusés directs vers ce poste, et postes dont ce poste l'a reçu."""
    if not _pret(desk):
        return []
    noms = {r['poste']: r['nom'] for r in desk.db.execute('SELECT poste, nom FROM sync56108_membres')}
    out = {}
    for r in desk.db.execute('SELECT poste, depuis FROM sync56120_detenteurs WHERE objet=?', (objet,)):
        out[r['poste']] = {'poste': r['poste'], 'nom': noms.get(r['poste']) or 'Poste', 'depuis': r['depuis'], 'comment': 'accuse'}
    for r in desk.db.execute('SELECT origine, relais, premiere FROM sync56120_receptions WHERE objet=?', (objet,)):
        for p in (r['origine'], r['relais']):
            out.setdefault(p, {'poste': p, 'nom': noms.get(p) or 'Poste', 'depuis': r['premiere'], 'comment': 'transmis'})
    return sorted(out.values(), key=lambda x: x['nom'])


# ------------------------------------------------------------------------------------------------ fusion par champ (étape 2)
def _brut(desk, oid):
    r = desk.db.execute('SELECT brut FROM sync56108_operations WHERE id=?', (oid,)).fetchone()
    return json.loads(r[0]) if r else None


def _ancetres(desk, oid, limite=20000):
    vus, pile = set(), [oid]
    while pile and len(vus) < limite:
        x = pile.pop()
        if x in vus:
            continue
        vus.add(x)
        r = desk.db.execute('SELECT parents FROM sync56108_operations WHERE id=?', (x,)).fetchone()
        if r:
            pile.extend(json.loads(r[0] or '[]'))
    return vus


def ancetres_communs(desk, tetes_):
    """Ancêtres communs les plus récents des têtes (souvent un seul ; plusieurs après une fusion automatique suivie de modifications
    concurrentes, qui référencent toutes les têtes fusionnées)."""
    ensembles = [_ancetres(desk, h) for h in tetes_]
    commun = set.intersection(*ensembles) if ensembles else set()
    if not commun:
        return []
    anc = {x: _ancetres(desk, x) - {x} for x in commun}
    return sorted(x for x in commun if not any(x in anc[y] for y in commun if y != x))


def base_commune(desk, tetes_):
    """Ancêtre commun le plus récent des têtes s'il est unique ; None sinon."""
    maxi = ancetres_communs(desk, tetes_)
    return maxi[0] if len(maxi) == 1 else None


def calculer_fusion(desk, objet):
    """Fusion en trois points des têtes d'un objet. Rend ``{'fusionnable', 'charge', 'champs', 'conflits', 'base', 'tetes'}`` :
    ``champs`` = champs pris automatiquement d'une version ; ``conflits`` = champs à trancher par une personne."""
    return _fusion_de(desk, S.GENRES.get(objet[:3], ''), S.tetes(desk, objet))


def _fusion_de(desk, genre, hs, profondeur=0):
    out = {'fusionnable': False, 'charge': None, 'champs': [], 'conflits': [], 'base': '', 'tetes': hs}
    if len(hs) < 2 or genre not in GENRES_FUSION:
        return out
    maxi = ancetres_communs(desk, hs)
    if len(maxi) == 1:
        base = _brut(desk, maxi[0])['charge']
    elif len(maxi) > 1 and profondeur < 3:   # ancêtres déjà fusionnés automatiquement : leur fusion (déterministe) sert d'ancêtre
        sous = _fusion_de(desk, genre, maxi, profondeur + 1)
        base = sous['charge'] if sous['fusionnable'] else None
    else:
        base = None
    if base is None:
        out['conflits'] = ['*']
        return out
    out['base'] = '+'.join(maxi)
    charges = [_brut(desk, h)['charge'] for h in hs]
    modifiees = [c for c in charges if S.canon(c) != S.canon(base)]
    if len(modifiees) <= 1:                       # une seule version s'écarte de l'ancêtre : elle l'emporte sans conflit
        out.update(fusionnable=True, charge=dict(modifiees[0] if modifiees else base),
                   champs=sorted(k for k in (modifiees[0] if modifiees else {}) if S.canon((modifiees[0]).get(k)) != S.canon(base.get(k))))
        return out
    if base.get('supprime') is True:
        out['conflits'] = ['supprime']
        return out
    supp = [c.get('supprime') is True for c in modifiees]
    if any(supp):
        if all(supp):
            out.update(fusionnable=True, charge={'supprime': True}, champs=['supprime'])
        else:
            out['conflits'] = ['supprime']   # supprimée d'un côté, modifiée de l'autre : jamais de choix silencieux
        return out
    fusion, auto, conflits = {}, [], []
    sensibles = SENSIBLES.get(genre, ())
    for k in sorted(set(base) | {k for c in modifiees for k in c}):
        vb = S.canon(base.get(k))
        changes = {S.canon(c.get(k)) for c in modifiees if S.canon(c.get(k)) != vb}
        if not changes:
            fusion[k] = base.get(k)
        elif len(changes) == 1 and k not in sensibles:
            fusion[k] = json.loads(changes.pop())
            auto.append(k)
        else:
            fusion[k] = base.get(k)
            conflits.append(k)
    out.update(charge=fusion, champs=auto, conflits=conflits)
    if not conflits:
        try:
            from .sync56108_objets import valider_charge
            valider_charge(genre + '.modification', fusion)
            out['fusionnable'] = True
        except Stop:
            out['conflits'] = ['*']
    return out


def _noter_fusion(desk, objet, f):
    if not _pret(desk):
        return
    desk.db.execute('INSERT INTO sync56120_fusions(objet,tetes,base,fusionnable,champs,conflits,quand) VALUES(?,?,?,?,?,?,?) ON CONFLICT(objet) DO UPDATE SET '
                    'tetes=excluded.tetes, base=excluded.base, fusionnable=excluded.fusionnable, champs=excluded.champs, conflits=excluded.conflits, '
                    'quand=excluded.quand', (objet, json.dumps(f['tetes']), f['base'] or '', int(f['fusionnable']), json.dumps(f['champs']),
                                             json.dumps(f['conflits']), S._maintenant()))


def fusion_auto(desk, op):
    """Dans la transaction (réception ou émission locale) : si les têtes de l'objet sont fusionnables, projette la fusion (déclencheurs muets),
    lève le conflit et rend les suites ; sinon note les champs en conflit et rend None (conflit présenté à une personne)."""
    f = calculer_fusion(desk, op['objet'])
    if len(f['tetes']) < 2:
        return None
    _noter_fusion(desk, op['objet'], f)
    if not f['fusionnable']:
        return None
    from .sync56108_objets import projeter
    synth = dict(op, charge=f['charge'])
    suites = projeter(desk, synth)
    desk.db.execute('UPDATE sync56108_objets SET conflit=0, maj_le=? WHERE objet=?', (S._maintenant(), op['objet']))
    objet, champs = op['objet'], list(f['champs'])
    suites.append(lambda: desk.audit('sync56120_fusion_automatique', {'objet': objet, 'champs': champs[:20]}))
    return suites


def parents_fusion(desk, objet):
    """Têtes fusionnées automatiquement (toujours les têtes actuelles) : parents de la modification locale suivante, qui clôt la fusion."""
    if not _pret(desk):
        return None
    r = desk.db.execute('SELECT tetes, fusionnable FROM sync56120_fusions WHERE objet=?', (objet,)).fetchone()
    if not r or not r['fusionnable']:
        return None
    hs = S.tetes(desk, objet)
    return hs if len(hs) > 1 and json.loads(r['tetes']) == hs else None


def info_conflit(desk, objet):
    """Pour l'écran : champs déjà fusionnés et champs à trancher (calcul sans écriture)."""
    try:
        f = calculer_fusion(desk, objet)
    except Exception:   # noqa: BLE001 — affichage : à défaut, comparaison complète
        return {'champs': [], 'conflits': []}
    return {'champs': f['champs'], 'conflits': [] if f['conflits'] == ['*'] else f['conflits']}


def charge_resolution(desk, objet, choix):
    """Résolution : valeurs de la version retenue pour les champs en conflit, champs distincts déjà fusionnés conservés."""
    choisie = _brut(desk, choix)['charge']
    f = calculer_fusion(desk, objet)
    if (f['base'] and f['charge'] and f['conflits'] and not set(f['conflits']) & {'*', 'supprime'} and not choisie.get('supprime')
            and not f['charge'].get('supprime')):
        ch = dict(f['charge'])
        for k in f['conflits']:
            ch[k] = choisie.get(k)
        return ch
    return dict(choisie)


# ------------------------------------------------------------------------------------------------ chiffrement du disque (recommandé, non exigé)
_CHIFFREMENT = {}
DUREE_CACHE = 3600


def _executer(args, delai=8):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=delai, check=False,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0)
        return r.stdout or ''
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _sonder(chemin):
    """Sonde locale (aucune élévation, aucun réseau) : BitLocker (Windows), LUKS / dm-crypt (Linux), FileVault (macOS)."""
    chemin = os.path.abspath(str(chemin or '.'))
    if os.name == 'nt':
        lettre = os.path.splitdrive(chemin)[0] or 'C:'
        if not re.fullmatch(r'[A-Za-z]:', lettre):
            return {'etat': 'inconnu', 'methode': 'BitLocker'}
        sortie = _executer(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                            "(New-Object -ComObject Shell.Application).NameSpace('%s\\').Self.ExtendedProperty('System.Volume.BitLockerProtection')" % lettre])
        valeur = (sortie or '').strip()
        if valeur in ('1', '3', '5', '6'):
            return {'etat': 'chiffre', 'methode': 'BitLocker'}
        if valeur in ('0', '2', '8'):
            return {'etat': 'non_chiffre', 'methode': 'BitLocker'}
        return {'etat': 'inconnu', 'methode': 'BitLocker'}
    if sys.platform == 'darwin':
        sortie = _executer(['fdesetup', 'isactive'])
        if sortie is None:
            return {'etat': 'inconnu', 'methode': 'FileVault'}
        return {'etat': 'chiffre' if sortie.strip() == 'true' else 'non_chiffre', 'methode': 'FileVault'}
    source = (_executer(['findmnt', '-n', '-o', 'SOURCE', '--target', chemin]) or '').strip().split('[')[0]
    if not source.startswith('/dev/'):
        return {'etat': 'inconnu', 'methode': 'LUKS'}
    types = _executer(['lsblk', '-n', '-s', '-o', 'TYPE', source])
    if types is None:
        return {'etat': 'inconnu', 'methode': 'LUKS'}
    return {'etat': 'chiffre' if 'crypt' in types.split() else 'non_chiffre', 'methode': 'LUKS'}


def etat_chiffrement(chemin, rafraichir=False):
    """État du chiffrement du disque qui porte ``chemin`` (mis en cache une heure). Jamais bloquant : une recommandation."""
    cle = os.path.splitdrive(os.path.abspath(str(chemin or '.')))[0] or '/'
    vu = _CHIFFREMENT.get(cle)
    if vu and not rafraichir and time.time() - vu[0] < DUREE_CACHE:
        return dict(vu[1])
    etat = _sonder(chemin)
    if len(_CHIFFREMENT) > 32:
        _CHIFFREMENT.clear()
    _CHIFFREMENT[cle] = (time.time(), etat)
    return dict(etat)


def recommandation_chiffrement(desk):
    """Phrase affichée (et ajoutée aux messages d'appairage) si le disque n'est pas chiffré ; vide sinon."""
    try:
        e = etat_chiffrement(desk.c['state_dir'])
    except Exception:   # noqa: BLE001
        return ''
    if e['etat'] == 'chiffre':
        return ''
    if e['etat'] == 'non_chiffre':
        return ('Recommandation : le disque de ce poste n’est pas chiffré. Les dossiers reçus des autres postes y sont stockés en clair : activez '
                'BitLocker (Windows) ou le chiffrement LUKS (Ubuntu). Ce n’est pas bloquant.')
    return ('Recommandation : vérifiez que le disque de ce poste est chiffré (BitLocker sous Windows, LUKS sous Ubuntu) ; AxiorHub n’a pas pu le '
            'déterminer. Ce n’est pas bloquant.')
