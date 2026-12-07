"""5.6.118 (lot H, H2) : alertes regroupées, sans répétition — une carte par dossier et par événement, dans la file commune.

Aucun nouvel écran : les alertes sont des éléments de la file « À décider / À relire » (``file5651``, producteur ``queue_items``) ; Aujourd'hui
en montre les premières lignes (``accueil56100.classer``, réglage 3 à 5 lignes) et « Voir la suite » ouvre la même file, filtrée par type
d'alerte (``/aujourdhui?vue=file&file=<type>``).

- **Types** (``TYPES``) : nouveau document, changement constaté, date à vérifier, travail prêt. Le type d'un élément est porté par
  ``item['alerte']`` ou déduit de sa classe (``type_de``) : une contradiction de montant est un changement constaté, un projet un travail prêt.
- **Clé stable** : l'objet de la carte ne contient que des identifiants stables (identifiant d'annonce BODACC, dossier) ; ``cle_globale``
  (type, dossier global, sujet) est calculée sur l'identifiant global du dossier quand la synchronisation 5.6.108 lui en a donné un (deux
  postes calculent la même), sinon sur l'identifiant local.
- **Empreinte** (``empreinte``) : JSON canonique des seuls éléments utiles (contenu publié, empreintes des pièces, dates relevées), jamais
  l'heure du contrôle ni une date de mise à jour. Elle sert de révision à la carte : même empreinte, rien ne bouge ; carte écartée et même
  empreinte, elle reste fermée.
- **Regroupement** : une carte de groupe porte ``elements`` (identifiants globaux : empreinte du contenu d'une pièce, version d'un document
  reçu). La décision garde la liste vue (colonne ``elements`` de ``d51_queue``) : une carte écartée ne revient que si un élément
  **nouveau** apparaît (un élément traité ailleurs qui sort du groupe ne la rouvre pas) ; elle revient alors avec sa raison
  (``reouverte``) et la décision précédente reste lisible (auteur, date) avec un lien vers l'écran où elle se consulte.
- **Producteurs** : ``queue_items`` (annonces BODACC de la veille, documents reçus d'un autre poste) ; ``delta56100.queue_items`` (pièces
  reçues : une carte par dossier ; dates relevées : une carte « date à vérifier » par dossier, jamais une échéance).
- **Autre poste** : les annonces et les nouvelles écritures sont calculées sur le poste qui les relève (la veille est une routine partagée
  exécutée par un seul poste) ; un document reçu d'un autre poste n'est compté qu'une fois par version d'opération (une opération rejouée
  est « déjà reçue » : rien n'est écrit, aucune carte). Les décisions de mise à l'écart ne sont pas propagées entre postes : une opération
  de synchronisation d'un type nouveau serait refusée par un poste 5.6.117 et bloquerait la suite de la séquence de son origine.

Lecture seule : aucun producteur n'écrit (la page Aujourd'hui est un GET) ; la décision passe par ``file5651.decide``.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re

TYPES = {'nouveau_document': 'Nouveau document', 'changement': 'Changement constaté', 'date_a_verifier': 'Date à vérifier', 'travail_pret': 'Travail prêt'}
# résumé « Aussi : … » d'Aujourd'hui (singulier, pluriel) ; les dates à vérifier ont déjà leur ligne (``accueil56100.a_verifier_html``)
RESUME = (('changement', 'changement constaté', 'changements constatés'), ('nouveau_document', 'nouveau document', 'nouveaux documents'))
PAR_CLASSE = {'contradiction': 'changement', 'projet': 'travail_pret', 'livrable': 'travail_pret', 'date_a_verifier': 'date_a_verifier',
              'changement': 'changement', 'nouveau_document': 'nouveau_document'}
JOURS_RECUS = 14            # documents reçus d'un autre poste : fenêtre des cartes
MAX_LISTE = 5               # éléments nommés dans une carte de groupe
MAX_ANNONCES = 200
VEILLE = '/contacts-crm?vue=veille'
_POSTE = {}


def canon(valeur):
    return json.dumps(valeur, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str)


def empreinte(champs):
    """Empreinte des seuls éléments utiles (JSON canonique) ; l'appelant n'y met jamais d'heure de contrôle."""
    return hashlib.sha256(canon(champs).encode('utf-8')).hexdigest()[:32]


def cle_globale(type_, dossier, sujet):
    return hashlib.sha256(canon([type_, dossier, sujet]).encode('utf-8')).hexdigest()[:32]


def _table(desk, nom):
    try:
        from .affichage5696 import table_presente
        return table_presente(desk.db, nom)
    except Exception:   # noqa: BLE001
        return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def dossier_global(desk, mid):
    """Identifiant global du dossier (synchronisation 5.6.108) s'il existe, sinon l'identifiant local préfixé. Lecture seule."""
    if not mid:
        return ''
    try:
        if _table(desk, 'sync56108_objets'):
            r = desk.db.execute("SELECT objet FROM sync56108_objets WHERE genre='dossier' AND local_id=?", (str(mid),)).fetchone()
            if r:
                return r[0]
    except Exception:   # noqa: BLE001
        pass
    return 'local:' + str(mid)


def type_de(item):
    """Type d'alerte d'un élément de la file ('' : pas une alerte)."""
    valeur = str(item.get('alerte') or item.get('_alerte') or '')
    if valeur in TYPES:
        return valeur
    return PAR_CLASSE.get(str(item.get('class') or item.get('_classe') or ''), '')


def jour(iso):
    try:
        moment = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return ''
    return moment.strftime('%d/%m/%Y')


def raison_nouveaux(type_, n):
    """Raison d'une carte de groupe rouverte (texte fixe ; le nombre est une variable du dictionnaire des écrans)."""
    if type_ == 'date_a_verifier':
        return 'Alerte rouverte : %d nouvelle(s) date(s) relevée(s) depuis votre décision' % n
    if type_ == 'nouveau_document':
        return 'Alerte rouverte : %d nouvel(s) élément(s) reçu(s) depuis votre décision' % n
    return 'Alerte rouverte : %d nouvel(s) élément(s) depuis votre décision' % n


def reouverture(item, row, anciens):
    """Carte décidée sur une autre révision, affichée de nouveau : raison et décision précédente (``file5651._items``)."""
    nouveaux = [x for x in (item.get('elements') or ()) if x not in set(anciens or ())]
    if nouveaux:
        modele = item.get('raison_nouveaux')
        raison = (modele % len(nouveaux)) if modele else raison_nouveaux(type_de(item), len(nouveaux))
    else:
        raison = item.get('raison_changement') or 'Rouverte : contenu modifié depuis votre décision'
    return {'raison': raison, 'etat': row['state'], 'par': row['author'], 'le': row['at'], 'motif': row['motif'] or '',
            'href': item.get('href_historique') or item.get('href') or ''}


# ------------------------------------------------------------------------------------------------ producteurs
def queue_items(desk, prefix='', actor='cabinet', role='administrateur'):
    """Producteur de la file commune : annonces BODACC non traitées, documents reçus d'un autre poste. Lecture seule ; une source
    illisible ne produit rien (les autres sources restent servies)."""
    out = []
    for producteur in (_bodacc, _documents_recus):
        try:
            out += producteur(desk, prefix, actor, role)
        except Exception:   # noqa: BLE001 — table absente ou illisible : aucune carte de cette source
            if desk.db.in_transaction:
                desk.db.rollback()
    return out


def _noms(desk):
    from .common import load_matters, matter_display
    return {str(m['id']): matter_display(m) for m in load_matters(desk.c)}


def _chiffres(valeur):
    return re.sub(r'\D', '', str(valeur or ''))


def dossiers_par_siren(desk):
    """SIREN → dossiers : parties du dossier (registre unique) puis contacts reliés au dossier. Lecture seule."""
    out = {}
    if _table(desk, 'dossier_parties5697'):
        cols = {r[1] for r in desk.db.execute('PRAGMA table_info(dossier_parties5697)')}
        if 'siren' in cols:
            for r in desk.db.execute("SELECT dossier_id, siren FROM dossier_parties5697 WHERE siren<>''"):
                if _chiffres(r[1]):
                    out.setdefault(_chiffres(r[1]), set()).add(str(r[0]))
    if _table(desk, 'contacts5636') and _table(desk, 'contact_links5636'):
        for r in desk.db.execute("SELECT c.siren, l.matter FROM contacts5636 c JOIN contact_links5636 l ON l.contact=c.id WHERE c.siren<>'' AND c.archived=0"):
            if _chiffres(r[0]) and r[1]:
                out.setdefault(_chiffres(r[0]), set()).add(str(r[1]))
    return out


def raison_bodacc(correction):
    """Raison fixe d'une annonce rouverte (jamais le texte de l'annonce)."""
    c = str(correction or '').lower()
    if 'annulation' in c:
        return 'Alerte rouverte : avis d’annulation publié au BODACC'
    if 'rectific' in c:
        return 'Alerte rouverte : avis rectificatif publié au BODACC'
    return 'Alerte rouverte : annonce modifiée par le BODACC'


def _bodacc(desk, prefix, actor, role):
    """Une carte par annonce et par dossier concerné (SIREN des parties ou des contacts reliés) ; sans dossier : une carte du cabinet.
    L'annonce est l'identifiant global (même annonce lue dix fois : une seule ligne ``annonces5688``, une seule carte). Une annonce vue
    (``vu_le``) n'a plus de carte ; un avis rectificatif ou une correction importante la rouvre (``veille56117.enregistrer``)."""
    if not _table(desk, 'annonces5688'):
        return []
    from . import crm5688
    noms = _noms(desk)
    par_siren = dossiers_par_siren(desk)
    out = []
    for a in crm5688.alertes(desk, limite=MAX_ANNONCES):
        sirens = sorted(s for s in str(a['sirens']).split(',') if s)
        dossiers = sorted({d for s in sirens for d in par_siren.get(_chiffres(s), ())})
        evenements = ', '.join(crm5688.EVENEMENTS.get(x, x) for x in a['evenements'])
        nature = a.get('famille_libelle') or evenements or 'Annonce'
        revision = empreinte({'annonce': a['annonce'], 'contenu': a.get('empreinte') or '', 'version': int(a.get('version') or 1)})
        reouverte = None
        if a.get('corrigee_le') and a.get('precedente_vue'):
            avant = a['precedente_vue']
            reouverte = {'raison': raison_bodacc(a.get('correction')), 'etat': 'vue', 'par': avant.get('vu_par') or '', 'le': avant.get('vu_le') or '',
                         'motif': '', 'href': prefix + VEILLE}
        for mid in dossiers or ['']:
            it = {'class': 'changement', 'alerte': 'changement', 'object': 'bodacc:' + a['annonce'], 'revision': revision, 'matter': mid,
                  'matter_name': noms.get(mid, mid) if mid else 'Cabinet', 'when': a.get('corrigee_le') or a.get('releve') or '',
                  'title': 'BODACC — %s : %s' % (a['nom'], nature),
                  'consequence': 'Annonce publiée le %s%s. Prenez-en connaissance ; rien n’est modifié dans le dossier.' % (
                      jour(a['date']) or a['date'], (' (version %d)' % int(a['version'])) if int(a.get('version') or 1) > 1 else ''),
                  'href': prefix + VEILLE, 'href_historique': prefix + VEILLE, 'choices': ('ouvrir', 'approuver'), 'annonce': a['annonce'],
                  'raison_changement': raison_bodacc(a.get('correction')), 'cle_globale': cle_globale('changement', dossier_global(desk, mid), a['annonce'])}
            if reouverte:
                it['reouverte'] = dict(reouverte)
            out.append(it)
    return out


def _moi(desk):
    """Identifiant de ce poste (clés de la liaison, jamais créées ici) ; mis en cache par répertoire d'état."""
    cle = str(desk.c.get('state_dir'))
    if cle not in _POSTE:
        from .liaison56103 import identite
        _POSTE[cle] = identite(cle, creer=False).id
    return _POSTE[cle]


def _documents_recus(desk, prefix, actor, role):
    """Documents reçus d'un autre poste (``sync56108_documents``) ces derniers jours : une carte par dossier. Chaque version est un
    élément global (objet + opération) : une opération rejouée est « déjà reçue » et n'ajoute rien."""
    if not _table(desk, 'sync56108_documents') or not _table(desk, 'sync56108_operations'):
        return []
    from . import sync56108 as S
    if S.espace_cabinet(desk) is None:
        return []
    moi = _moi(desk)
    depuis = (datetime.now(timezone.utc) - timedelta(days=JOURS_RECUS)).isoformat(timespec='seconds')
    rows = desk.db.execute("SELECT d.objet, d.version, d.nom, d.dossier, d.maj_le FROM sync56108_documents d JOIN sync56108_operations o ON o.id=d.version "
                           "WHERE o.origine<>? AND d.supprime=0 AND d.maj_le>=? ORDER BY d.maj_le DESC, d.version LIMIT 500", (moi, depuis)).fetchall()
    if not rows:
        return []
    from .sync56108_objets import local_de
    noms = _noms(desk)
    groupes = {}
    for r in rows:
        mid = local_de(desk, r['dossier']) if r['dossier'] else ''
        groupes.setdefault((mid, r['dossier']), []).append(r)
    out = []
    for (mid, gid), lot in groupes.items():
        elements = sorted({'%s@%s' % (r['objet'], r['version']) for r in lot})
        n = len(elements)
        titre = ('Document reçu d’un autre poste : %s' % lot[0]['nom']) if n == 1 else '%d documents reçus d’un autre poste' % n
        liste = ' ; '.join(dict.fromkeys(r['nom'] for r in lot))
        noms_liste = liste if len(lot) <= MAX_LISTE else ' ; '.join(list(dict.fromkeys(r['nom'] for r in lot))[:MAX_LISTE]) + ' …'
        href = (prefix + '/dossier?id=' + mid) if mid else prefix + '/fichiers'
        out.append({'class': 'nouveau_document', 'alerte': 'nouveau_document', 'object': 'recus56108:' + (gid or 'sans-dossier'), 'revision': empreinte(elements),
                    'elements': elements, 'matter': mid, 'matter_name': noms.get(mid, mid) if mid else 'Cabinet', 'when': lot[0]['maj_le'], 'title': titre,
                    'consequence': ('Déposé(s) dans le dossier par la synchronisation des postes : %s.' % noms_liste) if n > 1 else
                    'Déposé dans le dossier par la synchronisation des postes ; à classer ou à relire.',
                    'href': href, 'choices': ('ouvrir', 'approuver', 'reporter'), 'cle_globale': cle_globale('nouveau_document', gid or 'sans-dossier', 'recus56108')})
    return out


# ------------------------------------------------------------------------------------------------ décision
def apres_decision(desk, item, state, owner):
    """Après ``file5651.decide`` : une annonce BODACC prise en compte ou écartée est « vue » pour tout le cabinet (même état que « Marquer
    comme vue » de la page Veille). Une panne n'annule jamais la décision enregistrée dans la file."""
    if state not in ('approuve', 'refuse') or not item.get('annonce'):
        return
    try:
        from . import crm5688
        crm5688.vu(desk, owner, item['annonce'])
    except Exception:   # noqa: BLE001 — annonce retirée entre-temps : la décision de la file suffit
        if desk.db.in_transaction:
            desk.db.rollback()


# ------------------------------------------------------------------------------------------------ Aujourd'hui
def resume_html(prefix, actions, affichees):
    """« Aussi : 2 changements constatés · 1 nouveau document » : alertes hors des premières lignes, chacune vers la file filtrée par son type."""
    from html import escape as e
    from .accueil56100 import suite_href
    vues = {id(a) for a in affichees}
    liens = []
    for type_, un, plusieurs in RESUME:
        n = sum(1 for a in actions if a.get('alerte') == type_ and id(a) not in vues)
        if n:
            liens.append('<a href="%s">%d %s</a>' % (e(suite_href(prefix, type_), quote=True), n, e(un if n == 1 else plusieurs)))
    if not liens:
        return ''
    return '<p class="f118-alertes">Aussi : %s</p>' % ' · '.join(liens)
