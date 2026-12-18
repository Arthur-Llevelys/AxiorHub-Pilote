"""5.6.122 (lot HV, HV12) : « Suivi après signature ou jugement » — préparer les suites, garder les conditions en attente, dire la prochaine
diligence.

Relie « Suites et exécution » (``suites56109`` : acte exact, obligations sourcées, actions reliées aux tâches, échéancier) au reste du cabinet :
- **Déclenchement** : une décision (jugement, arrêt, ordonnance, sentence) ou un accord signé (protocole, transaction, contrat signé) déposé
  au dossier et sans suite pour CETTE version est proposé : « Préparer les suites » ouvre la suite et découpe l'acte localement
  (``suites56109.decouper``, sans modèle). Rien n'est confirmé, aucune tâche ni aucun événement n'est créé : l'avocat confirme les obligations
  dans l'onglet Juridiction (« après contrôle »).
- **Condition en attente** : une obligation confirmée dont le départ dépend d'un événement (« à compter de la livraison ») et qui n'a ni
  échéance ni lien vers le moteur de délais reste EN ATTENTE DE SON ÉVÉNEMENT ; aucune date n'est calculée. L'avocat note l'événement survenu
  (date et source) ; l'échéance se fixe ensuite, avec sa source, dans l'onglet.
- **Prochaine diligence** (Aujourd'hui, sous « Travail à reprendre ») : échéances confirmées, actions préparées et leur tâche, lignes
  d'échéancier attendues, conditions en attente ; les retards d'abord, puis par date ; dossiers réservés exclus.

Aucune date inventée, aucun paiement, aucune transmission. API ``m56122/suivi/*`` (POST, CSRF ; préparer : trois rôles ; événement survenu :
avocat et administrateur). Journal : ni le texte de l'acte, ni la source.
"""
from datetime import date
from functools import lru_cache
from html import escape as e
import json
import re
from pathlib import PurePosixPath
from urllib.parse import urlencode

from .common import Stop, fold

PREFIXE = 'm56122/suivi/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROLES_EVENEMENT = ('administrateur', 'avocat')
ROUTES_POST = ('preparer', 'survenu')
LIMITE = 4
DECISION = re.compile(r'\b(jugement|arret|ordonnance|decision|sentence)\b')
ACCORD = re.compile(r'\b(protocole|transaction|accord|contrat|avenant|cession|pacte)\b')
SIGNE = re.compile(r'\b(signe|signee|signes|signees|signature)\b')
DISPOSITIF = re.compile(r'par ces motifs|statuant publiquement|dispositif')
# 5.6.123 (constat de l'avocat : « Préparer les suites » proposé pour des jugements de 2011 et 2014, dossiers terminés depuis dix ans, 1 119
# lignes) : Aujourd'hui ne propose de préparer les suites que d'un acte RÉCENT d'un dossier VIVANT. Un acte ancien reste préparable depuis
# l'onglet Juridiction du dossier (« Suites et exécution »).
ACTE_RECENT_JOURS = 365            # date du fichier et, si elle se lit, date la plus récente écrite dans l'acte
DOSSIER_ACTIF_JOURS = 730          # dossier sans aucun document modifié depuis deux ans : en sommeil
MOIS_FR = {'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8, 'septembre': 9, 'octobre': 10,
           'novembre': 11, 'decembre': 12}
DATE_NUM = re.compile(r'\b(\d{1,2})[/.-](\d{1,2})[/.-]((?:19|20)\d{2})\b')
DATE_ISO = re.compile(r'\b((?:19|20)\d{2})-(\d{2})-(\d{2})\b')
DATE_LETTRES = re.compile(r'\b(\d{1,2})(?:er)?\s+(janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)\s+((?:19|20)\d{2})\b')


def date_de_l_acte(texte):
    """Date la plus récente écrite au début ou à la fin de l'acte (en-tête, dispositif, signature) ; ``None`` si aucune ne se lit."""
    zone = _plier(str(texte or '')[:5000] + ' ' + str(texte or '')[-3000:])
    vues = []
    for j, m, a in DATE_NUM.findall(zone):
        vues.append((int(a), int(m), int(j)))
    for a, m, j in DATE_ISO.findall(zone):
        vues.append((int(a), int(m), int(j)))
    for j, mois, a in DATE_LETTRES.findall(zone):
        vues.append((int(a), MOIS_FR[mois], int(j)))
    dates = []
    for a, m, j in vues:
        try:
            dates.append(date(a, m, j))
        except ValueError:
            continue
    dates = [d for d in dates if d <= date.today()]
    return max(dates) if dates else None


@lru_cache(maxsize=65536)   # 5.6.124 : mêmes dates relues à chaque affichage d'Aujourd'hui (fonction pure)
def _jour_fichier(modifie):
    """Date du fichier : ISO (index local) ou RFC 1123 (« getlastmodified » de WebDAV : « Wed, 16 Dec 2026 10:00:00 GMT »)."""
    s = str(modifie or '').strip()
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(s).date()
    except (TypeError, ValueError, IndexError):
        return None


def dossier_vivant(desk, matter, docs=None):
    """Faux pour un dossier archivé (clôture) ou sans aucun document modifié depuis ``DOSSIER_ACTIF_JOURS``."""
    try:
        from .cloture5697 import est_archive
        if est_archive(desk, matter):
            return False
    except Exception:   # noqa: BLE001 — état de clôture illisible : on s'en tient à l'activité
        pass
    jours = [j for j in (_jour_fichier(m) for _p, _e, m, _t in (docs if docs is not None else _docs(desk, matter))) if j]
    return bool(jours) and (date.today() - max(jours)).days <= DOSSIER_ACTIF_JOURS


def acte_recent(modifie, texte):
    """Vrai si le fichier ET la date écrite dans l'acte (quand elle se lit) ont moins de ``ACTE_RECENT_JOURS``."""
    j, d = _jour_fichier(modifie), date_de_l_acte(texte)
    if j is None and d is None:
        return False                      # aucune date lisible : rien n'est proposé ici (l'onglet Juridiction reste ouvert)
    return all((date.today() - x).days <= ACTE_RECENT_JOURS for x in (j, d) if x is not None)


MESSAGES = {'suivi_document_inconnu': 'Ce document n’est plus proposé : rechargez la page.',
            'suivi_obligation_introuvable': 'Obligation introuvable ou sans condition en attente.',
            'suivi_evenement_requis': 'Indiquez la date de l’événement et sa source (courrier, procès-verbal, accusé…).'}


def _plier(t):
    return fold(str(t or '')).lower().replace('’', "'")


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def nature_acte(chemin, texte):
    """« decision », « accord » ou None : nom du fichier d'abord, puis le texte (dispositif, mentions de signature)."""
    nom, debut = _plier(PurePosixPath(chemin).stem), _plier(texte[:6000])
    if DECISION.search(nom) or (DISPOSITIF.search(_plier(texte[-8000:])) and DECISION.search(debut)):
        return 'decision'
    if re.search(r'\b(projet|brouillon|draft)\b', nom) or re.search(r'\bnon signe', _plier(texte)):
        return None   # un projet n'est pas un accord signé
    if ACCORD.search(nom) and (SIGNE.search(nom) or SIGNE.search(_plier(texte[-4000:]))):
        return 'accord'
    return None


# ---------------------------------------------------------------------------------------------------- candidats
def _docs(desk, matter):
    try:
        from .index import DocumentIndex
        i = DocumentIndex(desk.c['state_dir'])
        try:
            return [(str(r[0]), str(r[1] or ''), str(r[2] or ''), str(r[3] or '')) for r in
                    i.db.execute("SELECT path, etag, modified, text FROM docs WHERE matter=? AND COALESCE(error,'')='' ORDER BY path LIMIT 500", (str(matter),))]
        finally:
            i.db.close()
    except Exception:   # noqa: BLE001 — index absent : aucun candidat
        return []


# 5.6.124 (lenteur d'Aujourd'hui) : la page lisait, pour CHAQUE dossier, l'index ouvert à nouveau et jusqu'à 500 documents AVEC leur texte
# (400 dossiers : 400 ouvertures, des dizaines de mégaoctets lus à chaque affichage). Désormais : une lecture des dates et chemins de tout le
# cabinet, le texte des seuls actes récents non suivis, et la nature de chaque version d'acte retenue pour le processus (même résultat).
_ACTES = {}            # (dossier, chemin, version) -> (nature, date écrite dans l'acte) ; calcul sur le texte, gardé pour le processus
_ACTES_MAX = 20000


def _contexte(desk):
    """Index ouvert une fois, dates et chemins de tous les documents (500 par dossier au plus, comme ``_docs``), suites ouvertes par dossier."""
    from . import suites56109
    from .index import DocumentIndex
    suites56109.ensure_schema(desk)
    ouvertes = {}
    for r in desk.db.execute('SELECT matter, document, document_version FROM suites56109'):
        ouvertes.setdefault(str(r['matter']), set()).add((r['document'], r['document_version']))
    meta, conn = {}, None
    try:
        conn = DocumentIndex(desk.c['state_dir']).db
        for r in conn.execute("SELECT matter, path, etag, modified FROM docs WHERE COALESCE(error,'')='' ORDER BY matter, path"):
            liste = meta.setdefault(str(r[0]), [])
            if len(liste) < 500:
                liste.append((str(r[1]), str(r[2] or ''), str(r[3] or ''), ''))
    except Exception:   # noqa: BLE001 — index absent : aucun candidat
        meta = {}
    return {'ouvertes': ouvertes, 'meta': meta, 'conn': conn}


def _fermer(ctx):
    try:
        if ctx.get('conn') is not None:
            ctx['conn'].close()
    except Exception:   # noqa: BLE001
        pass


def _acte(ctx, matter, chemin, version):
    """Nature (« decision », « accord » ou None) et date écrite dans l'acte, lues une fois par version de document."""
    cle = (matter, chemin, version)
    if cle not in _ACTES:
        try:
            row = ctx['conn'].execute('SELECT text FROM docs WHERE matter=? AND path=?', (matter, chemin)).fetchone()
        except Exception:   # noqa: BLE001
            row = None
        texte = str(row[0] or '') if row else ''
        if not texte.strip():
            return None, None          # texte pas encore lu (extraction, OCR) : rien n'est retenu, la page suivante le relira
        if len(_ACTES) >= _ACTES_MAX:
            _ACTES.clear()
        _ACTES[cle] = (nature_acte(chemin, texte), date_de_l_acte(texte))
    return _ACTES[cle]


def _candidats_recents(desk, matter, ctx):
    """``candidats(recents=True)`` sans lire le texte des documents anciens ni de ceux déjà suivis."""
    out, docs, ouvertes = [], ctx['meta'].get(str(matter), []), ctx['ouvertes'].get(str(matter), set())
    if not docs or not dossier_vivant(desk, matter, docs):
        return out
    today = date.today()
    for chemin, etag, modifie, _t in docs:
        j = _jour_fichier(modifie)
        if j is not None and (today - j).days > ACTE_RECENT_JOURS:
            continue
        version = etag or modifie
        if not version or (chemin, version) in ouvertes:
            continue
        kind, d = _acte(ctx, str(matter), chemin, version)
        if not kind or (j is None and d is None) or (d is not None and (today - d).days > ACTE_RECENT_JOURS):
            continue
        out.append({'document': chemin, 'version': version, 'kind': kind, 'nom': PurePosixPath(chemin).name,
                    'nouvelle_version': any(x == chemin for x, _v in ouvertes)})
    return out


def candidats(desk, matter, recents=False):
    """Décisions et accords signés du dossier sans suite pour leur version actuelle. 5.6.123 : ``recents`` (Aujourd'hui) : actes récents
    d'un dossier vivant seulement (``acte_recent``, ``dossier_vivant``)."""
    from . import suites56109
    if recents:
        ctx = _contexte(desk)
        try:
            return _candidats_recents(desk, matter, ctx)
        finally:
            _fermer(ctx)
    suites56109.ensure_schema(desk)
    ouvertes = {(r['document'], r['document_version']) for r in desk.db.execute('SELECT document, document_version FROM suites56109 WHERE matter=?', (matter,))}
    out = []
    docs = _docs(desk, matter)
    if recents and not dossier_vivant(desk, matter, docs):
        return out
    for chemin, etag, modifie, texte in docs:
        if recents and not acte_recent(modifie, texte):
            continue
        version = etag or modifie
        if not version or not texte.strip():
            continue
        kind = nature_acte(chemin, texte)
        if not kind or (chemin, version) in ouvertes:
            continue
        nouvelle = any(d == chemin for d, _v in ouvertes)
        out.append({'document': chemin, 'version': version, 'kind': kind, 'nom': PurePosixPath(chemin).name, 'nouvelle_version': nouvelle})
    return out


def preparer(desk, acteur, matter, document):
    """Ouvre la suite de l'acte et y inscrit les passages proposés (découpage local) ; rien n'est confirmé."""
    from . import suites56109
    from .closing56109 import dossier_visible
    mid = dossier_visible(desk, acteur, matter)
    c = next((x for x in candidats(desk, mid) if x['document'] == str(document or '')), None)
    if not c:
        raise Stop('suivi_document_inconnu')
    texte = next(t for p, _e, _m, t in _docs(desk, mid) if p == c['document'])
    s = suites56109.creer(desk, acteur, {'dossier': mid, 'source_kind': c['kind'], 'document': c['document'], 'document_version': c['version'],
                                         'libelle': c['nom']})
    n = 0
    if not s.get('deja'):
        r = suites56109.proposer(desk, acteur, {'suite': s['suite'], 'texte': texte[:suites56109.MAX_TEXTE]})
        n = int(r.get('ajoutees') or 0)
    desk.audit('suivi56122_preparer', {'matter': mid, 'suite': s['suite'], 'kind': c['kind']})
    return {'message': 'Suites préparées : confirmez les obligations dans l’onglet Juridiction. Aucune tâche ni échéance n’a été créée.',
            'suite': s['suite'], 'propositions': n, 'url': '/dossier?' + urlencode({'id': mid, 'vue': 'juridiction'})}


# ---------------------------------------------------------------------------------------------------- conditions en attente
def en_attente(desk, matter):
    if not _table(desk, 'suites_obligations56109'):
        return []
    return [dict(r) for r in desk.db.execute(
        """SELECT o.id, o.passage, o.condition_depart, o.fait_generateur, s.matter, s.libelle FROM suites_obligations56109 o JOIN suites56109 s ON s.id=o.suite
           WHERE s.matter=? AND s.etat='ouverte' AND o.statut='confirmee' AND o.condition_depart<>'' AND o.echeance='' AND o.echeance_lien_id=''
           ORDER BY o.cree_le""", (matter,))]


def survenu(desk, acteur, oid, jour, source):
    """L'événement d'une condition est survenu : date et source notées (fait générateur) ; l'échéance se fixe ensuite avec sa source."""
    from . import suites56109
    from .closing56109 import acteur_de, dossier_visible, maintenant
    a = acteur_de(acteur)
    if a.role not in ROLES_EVENEMENT:
        raise Stop('role_insuffisant')
    row = desk.db.execute("""SELECT o.id, o.suite, s.matter FROM suites_obligations56109 o JOIN suites56109 s ON s.id=o.suite
        WHERE o.id=? AND o.statut='confirmee' AND o.condition_depart<>'' AND o.echeance='' AND o.echeance_lien_id=''""", (str(oid or ''),)).fetchone()
    if not row:
        raise Stop('suivi_obligation_introuvable')
    dossier_visible(desk, acteur, row['matter'])
    jour, source = str(jour or '').strip(), ' '.join(str(source or '').split())[:300]
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', jour) or not source:
        raise Stop('suivi_evenement_requis')
    desk.db.execute('UPDATE suites_obligations56109 SET fait_generateur=?, version=version+1, modifie_le=? WHERE id=?',
                    ('%s — %s' % (jour, source), maintenant(), row['id']))
    suites56109._journal(desk, row['suite'], row['id'], 'evenement_survenu', a.compte, {'jour': jour})
    desk.db.commit()
    desk.audit('suivi56122_evenement', {'matter': row['matter'], 'suite': row['suite']})
    return {'message': 'Événement noté. Fixez maintenant l’échéance avec sa source dans l’onglet Juridiction : aucune date n’est calculée.'}


# ---------------------------------------------------------------------------------------------------- prochaine diligence
def prochaines(desk, acteur, limite=LIMITE):
    """Diligences d'exécution des dossiers visibles : retards d'abord, puis par date ; conditions en attente et suites à préparer ensuite."""
    from .common import load_matters, matter_display
    from . import suites56109
    from .closing56109 import acteur_de
    from .acces5697 import peut_lire_dossier
    a = acteur_de(acteur)
    noms = {str(m['id']): matter_display(m) for m in load_matters(desk.c)}
    visibles = {mid for mid in noms if peut_lire_dossier(desk, a, mid)}
    aujourdhui = date.today().isoformat()
    out = []
    if _table(desk, 'suites56109'):
        for o in desk.db.execute("""SELECT o.id, o.passage, o.echeance, o.echeance_source, s.matter FROM suites_obligations56109 o JOIN suites56109 s ON s.id=o.suite
                WHERE s.etat='ouverte' AND o.statut='confirmee' AND o.echeance<>'' AND NOT EXISTS(SELECT 1 FROM suites_actions56109 x WHERE x.obligation=o.id AND x.etat='accomplie')"""):
            if o['matter'] in visibles:
                out.append({'genre': 'echeance', 'jour': o['echeance'], 'titre': o['passage'], 'detail': 'Échéance : %s (%s)' % (o['echeance'], o['echeance_source']), 'matter': o['matter']})
        for r in desk.db.execute("""SELECT x.libelle, x.task_id, s.matter FROM suites_actions56109 x JOIN suites56109 s ON s.id=x.suite WHERE s.etat='ouverte' AND x.etat='preparee'"""):
            if r['matter'] not in visibles:
                continue
            t = desk.db.execute('SELECT due, status FROM tasks WHERE id=?', (r['task_id'],)).fetchone() if r['task_id'] else None
            if t and str(t['status'] or '') in ('done', 'fait', 'completed'):
                continue
            jour = str(t['due'] or '')[:10] if t else ''
            out.append({'genre': 'action', 'jour': jour, 'titre': r['libelle'], 'detail': ('Tâche pour le %s' % jour) if jour else 'Action préparée, sans date', 'matter': r['matter']})
        for r in desk.db.execute("""SELECT l.*, s.matter FROM suites_echeancier56109 l JOIN suites56109 s ON s.id=l.suite WHERE s.etat='ouverte'"""):
            if r['matter'] not in visibles:
                continue
            st, _recu = suites56109.statut_ligne(desk, acteur, r, date.today())
            if st in ('attendu', 'partiel', 'en_retard'):
                out.append({'genre': 'paiement', 'jour': r['jour'], 'titre': 'Paiement de %s' % _montant(r['montant_minor'], r['devise']),
                            'detail': '%s (%s)' % (suites56109.STATUTS_LIGNE[st], r['jour_source']), 'matter': r['matter']})
    for x in out:
        x['retard'] = bool(x['jour'] and x['jour'] < aujourdhui)
    datees = sorted((x for x in out if x['jour']), key=lambda x: (not x['retard'], x['jour']))
    sans_date = [x for x in out if not x['jour']]
    attente, a_preparer = [], []
    ctx = _contexte(desk)   # 5.6.124 : une lecture pour tous les dossiers (voir ``_ACTES``)
    try:
        conditions = {}
        if _table(desk, 'suites_obligations56109'):
            for o in desk.db.execute(
                    """SELECT o.id, o.passage, o.condition_depart, o.fait_generateur, s.matter, s.libelle FROM suites_obligations56109 o JOIN suites56109 s ON s.id=o.suite
                       WHERE s.etat='ouverte' AND o.statut='confirmee' AND o.condition_depart<>'' AND o.echeance='' AND o.echeance_lien_id=''
                       ORDER BY o.cree_le"""):
                conditions.setdefault(str(o['matter']), []).append(dict(o))
        a_parcourir = [(mid, conditions.get(mid, []), _candidats_recents(desk, mid, ctx)) for mid in sorted(visibles)]
    finally:
        _fermer(ctx)
    for mid, conds, cands in a_parcourir:
        for o in conds:
            attente.append({'genre': 'condition', 'jour': '', 'retard': False, 'titre': o['passage'], 'oid': o['id'],
                            'detail': 'En attente de son événement : %s' % (o['fait_generateur'] or o['condition_depart']), 'matter': mid,
                            'survenu': bool(o['fait_generateur'])})
        for c in cands:   # 5.6.123 : actes récents de dossiers vivants
            a_preparer.append({'genre': 'preparer', 'jour': '', 'retard': False, 'titre': c['nom'], 'document': c['document'], 'matter': mid,
                               'detail': ('Nouvelle version d’un acte déjà suivi' if c['nouvelle_version'] else
                                          ('Décision au dossier, sans suite' if c['kind'] == 'decision' else 'Accord signé au dossier, sans suite'))})
    tout = datees + sans_date + attente + a_preparer
    for x in tout:
        x['dossier'] = noms.get(x['matter'], '')
        x['titre'] = ' '.join(str(x['titre']).split())[:180]
    return tout[:limite], max(0, len(tout) - limite)


def _montant(minor, devise='EUR'):
    try:
        v = int(minor)
    except (TypeError, ValueError):
        return ''
    return '%s,%02d %s' % (format(v // 100, ',').replace(',', ' '), v % 100, '€' if devise == 'EUR' else devise)


GENRES = {'echeance': 'Échéance', 'action': 'Action', 'paiement': 'Paiement', 'condition': 'Condition', 'preparer': 'À préparer'}


def bloc_html(desk, acteur, prefix):
    """« Prochaines diligences d'exécution » (Aujourd'hui) ; vide s'il n'y a rien."""
    items, autres = prochaines(desk, acteur)
    if not items:
        return ''
    lignes = []
    for x in items:
        url = prefix + '/dossier?' + urlencode({'id': x['matter'], 'vue': 'juridiction'})
        if x['genre'] == 'condition' and not x.get('survenu'):
            action = ('<a class="ax-btn ghost c530-small" href="%s">Ouvrir les suites</a><details class="hv12-survenu"><summary>L’événement est survenu</summary>'
                      '<form data-hv12-survenu="%s"><label>Date<input type="date" name="jour" required></label><label>Source<input name="source" maxlength="300" '
                      'required placeholder="Procès-verbal de livraison du…"></label><button type="submit" class="ax-btn c530-small">Noter</button></form></details>') % (
                e(url, quote=True), e(x['oid'], quote=True))
        elif x['genre'] == 'preparer':
            action = '<button type="button" class="ax-btn ghost c530-small" data-hv12-preparer="%s" data-hv12-dossier="%s">Préparer les suites</button>' % (
                e(x['document'], quote=True), e(x['matter'], quote=True))
        else:
            action = '<a class="ax-btn ghost c530-small" href="%s">Ouvrir les suites</a>' % e(url, quote=True)
        lignes.append(('<li class="hv10-item hv12-%s%s"><p class="hv10-tete"><span class="hv10-genre">%s</span> <strong class="notranslate">%s</strong>%s</p>'
                       '<p class="hv10-explication">%s%s</p><div class="hv10-actions">%s</div></li>') % (
            x['genre'], ' hv12-retard' if x['retard'] else '', e(GENRES[x['genre']]), e(x['titre']),
            (' <span class="ax-muted notranslate">· %s</span>' % e(x['dossier'])) if x['dossier'] else '',
            '<strong>En retard</strong> · ' if x['retard'] else '', e(x['detail']), action))
    return ('<div class="hv10 hv12" data-hv12><h3 class="hv10-titre">Prochaines diligences d’exécution <span class="ax-muted">(%d)</span></h3>'
            '<ul class="hv10-liste">%s</ul><p class="ax-muted hv10-statut" role="status" aria-live="polite" data-hv12-statut></p></div>'
            '<script defer src="%s/static/v56122-continuite.js"></script>') % (len(items) + autres, ''.join(lignes), e(prefix, quote=True))


# ---------------------------------------------------------------------------------------------------- API
def allowed(role, method, api_):
    route = str(api_ or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from .erreurs5634 import explain

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_POST else 'route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'preparer':
            r = preparer(desk, (owner, role), data.get('dossier'), data.get('document'))
            r['url'] = prefix + r['url']
            return out(r)
        return out(survenu(desk, (owner, role), data.get('obligation'), data.get('jour'), data.get('source')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        corps = {'error': code, 'message': MESSAGES.get(code) or explain(code)}
        if getattr(ex, 'detail', None):
            corps['champs'] = ex.detail
        return out(corps, {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'route_inconnue': '404 Not Found',
                           'introuvable': '404 Not Found', 'suivi_document_inconnu': '409 Conflict'}.get(code, '422 Unprocessable Entity'))
