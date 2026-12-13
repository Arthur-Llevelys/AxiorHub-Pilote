"""5.6.121 (lot SG, cahier § 9.3) : suivi du dépôt e-Barreau par les avis reçus par courriel (messages du RPVA) — AUCUN pilotage du portail.

e-Barreau n'offre pas d'API publique connue : AxiorHub lit les avis que la messagerie du cabinet a déjà relevés (point de montage
``a_l_arrivee``, appelé par le relevé de ``Desk`` pour chaque courriel examiné, comme les routines sur message) et met à jour l'état de l'envoi
préparé (``envoi_portail56111``, portail ``ebarreau``) : **soumis** (l'avocat a transmis lui-même dans le portail) → **accusé** (avis de
réception du RPVA) → **accepté** (avis d'acceptation ou d'enregistrement de la juridiction). Les libellés « soumis » et « accepté » sont ceux
des états d'un acte (``actes_qc56120.LIBELLES``) ; une soumission ou un accusé n'est jamais affiché comme une acceptation ; un état ne recule
jamais ; un avis de rejet est montré comme tel.

- **Reconnaissance d'un avis** (règles, jamais un modèle) : expéditeur inscrit par le cabinet (réglage ``ebarreau56121:expediteurs``) ou
  mention « RPVA » / « e-Barreau » dans l'expéditeur ou l'objet ; nature lue dans l'objet (et le début du texte s'il est donné). Formes réelles
  des avis : **à qualifier** sur de vrais messages (les essais utilisent des avis fictifs construits au test).
- **Rattachement** : numéro RG de l'avis (``association5667.rg_variants``) comparé au RG des envois e-Barreau transmis, puis aux références
  du dossier ; UN seul envoi candidat → rattaché, état mis à jour ; aucun ou plusieurs → l'avis reste **« à rattacher »** et l'avocat le
  rattache (ou l'écarte) d'un geste. Rien n'est déplacé ni supprimé dans la messagerie ; seuls l'objet, l'empreinte de l'expéditeur, le
  Message-ID et les références de la boîte sont gardés.
"""
from datetime import datetime, timezone
import hashlib
import json
import re
import uuid

from .common import Stop, load_matters

CLE_EXPEDITEURS = 'ebarreau56121:expediteurs'
ROLES = ('administrateur', 'avocat')
ORDRE = ('soumis', 'accuse', 'accepte')
NATURES = {'accuse': 'Avis de réception (RPVA)', 'accepte': 'Avis d’acceptation de la juridiction', 'rejete': 'Avis de rejet', 'inconnu': 'Avis du RPVA'}
ETATS_AVIS = {'rattache': 'Rattaché', 'a_rattacher': 'À rattacher', 'ecarte': 'Écarté par l’avocat'}
TRANSMIS = ('a_verifier', 'deposee')        # envois que l'avocat a transmis lui-même dans le portail
MOTS_RPVA = re.compile(r'\brpva\b|e-?barreau', re.I)
MOTS = (('rejete', re.compile(r'rejet|refus|irrecevable|non conforme', re.I)),
        ('accepte', re.compile(r'accept|enregistr|pris en compte|inscrit au r[ôo]le', re.I)),
        ('accuse', re.compile(r'accus[ée] de r[ée]ception|avis de r[ée]ception|bien (?:été )?re[çc]u|r[ée]ception de votre', re.I)))
MESSAGES = {
    'introuvable': 'Avis introuvable.', 'role_insuffisant': 'Réservé aux avocats du cabinet.',
    'envoi_introuvable': 'Envoi e-Barreau introuvable : choisissez un envoi transmis du dossier.',
    'deja_rattache': 'Cet avis est déjà rattaché.', 'expediteur_invalide': 'Adresse d’expéditeur invalide.',
    'procedure_francaise_seulement': 'Le suivi e-Barreau (avis du RPVA) est propre au droit français : il n’est pas proposé pour un dossier ou un '
                                     'cabinet d’un autre droit.',
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS ebarreau_avis56121(id TEXT PRIMARY KEY, cle TEXT NOT NULL UNIQUE, recu_le TEXT NOT NULL DEFAULT '', expediteur_h TEXT NOT NULL DEFAULT '',
  objet TEXT NOT NULL, nature TEXT NOT NULL, rg TEXT NOT NULL DEFAULT '', boite TEXT NOT NULL DEFAULT '', uid TEXT NOT NULL DEFAULT '',
  message_id TEXT NOT NULL DEFAULT '', envoi TEXT NOT NULL DEFAULT '', dossier TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '',
  rattache_par TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ebarreau_avis56121_etat ON ebarreau_avis56121(etat, cree_le);
CREATE TABLE IF NOT EXISTS ebarreau_suivi56121(envoi TEXT PRIMARY KEY, dossier TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, rejete INTEGER NOT NULL DEFAULT 0,
  avis_json TEXT NOT NULL DEFAULT '[]', maj_le TEXT NOT NULL);
'''
EXPORT = (('dossiers', 'avis_rpva_e_barreau', 'ebarreau_avis56121', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'suivi_depots_e_barreau', 'ebarreau_suivi56121', 'desk.sqlite3', 'dossier'))
_PRET = set()


def message(code):
    code = str(code).split(':')[0]
    return MESSAGES.get(code) or 'Action impossible.'


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _h(v):
    return hashlib.sha256(str(v or '').strip().lower().encode('utf-8')).hexdigest()[:24]


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')), id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:
        _PRET.clear()
    _PRET.add(cle)


def applicable(desk, dossier=''):
    """5.6.121 (lot QC) : vrai seulement si le droit retenu (dossier, sinon cabinet) est le droit français."""
    from .vocabulaire_qc56120 import droit_retenu
    return droit_retenu(desk, dossier) == 'FR'


def _exiger_applicable(desk, dossier=''):
    if not applicable(desk, dossier):
        raise Stop('procedure_francaise_seulement')


def libelle_etat(etat):
    if etat == 'accuse':
        return 'Accusé de réception du RPVA — acceptation non constatée'
    from .actes_qc56120 import LIBELLES
    return {'soumis': LIBELLES['soumis'].replace('greffe', 'portail'), 'accepte': LIBELLES['accepte']}.get(etat, etat)


# ================================================================================================ reconnaissance
def expediteurs(desk):
    v = desk.settings(CLE_EXPEDITEURS, []) or []
    return [str(x).strip().lower() for x in v if isinstance(x, str) and '@' in x][:20]


def regler_expediteurs(desk, acteur, adresses):
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    _exiger_applicable(desk)               # réglage du cabinet : droit du cabinet
    out = []
    for a in (adresses if isinstance(adresses, list) else str(adresses or '').replace(',', '\n').splitlines()):
        a = str(a).strip().lower()
        if not a:
            continue
        if not re.fullmatch(r'[^@\s<>]{1,64}@[a-z0-9.-]{3,200}', a):
            raise Stop('expediteur_invalide')
        out.append(a)
    desk.setting(CLE_EXPEDITEURS, out[:20])
    return {'ok': True, 'message': 'Expéditeurs des avis du RPVA enregistrés.'}


def est_avis(desk, expediteur, objet):
    e = str(expediteur or '').strip().lower()
    return (bool(e) and e in expediteurs(desk)) or bool(MOTS_RPVA.search(e + ' ' + str(objet or '')))


def nature(objet, texte=''):
    t = '%s\n%s' % (objet or '', str(texte or '')[:2000])
    return next((n for n, motif in MOTS if motif.search(t)), 'inconnu')


def rgs(objet, texte=''):
    from .association5667 import rg_variants
    vus = []
    for v in rg_variants('%s\n%s' % (objet or '', str(texte or '')[:20000]), in_text=True):
        if '/' in v and v not in vus:
            vus.append(v)
    return vus


# ================================================================================================ rattachement
def _envois_transmis(desk):
    try:
        return [dict(r) for r in desk.db.execute("SELECT * FROM portail_envois56111 WHERE portail='ebarreau' AND etat IN (%s)" % ','.join('?' * len(TRANSMIS)),
                                                 TRANSMIS).fetchall()]
    except Exception:   # noqa: BLE001 — module des envois jamais utilisé : aucune table
        return []


def candidats(desk, rg_avis):
    from .association5667 import rg_variants
    cherches = set()
    for r in rg_avis:
        cherches.update(rg_variants(r))
    if not cherches:
        return []
    envois = _envois_transmis(desk)
    directs = [x for x in envois if set(rg_variants(x['rg'])) & cherches]
    if directs:
        return directs
    try:
        dossiers = {str(m['id']) for m in load_matters(desk.c)
                    if any(set(rg_variants(r)) & cherches for r in [m.get('id', '')] + list(m.get('references') or []))}
    except Stop:
        dossiers = set()
    return [x for x in envois if x['dossier'] in dossiers]


def _suivi(desk, envoi):
    r = desk.db.execute('SELECT * FROM ebarreau_suivi56121 WHERE envoi=?', (envoi['id'],)).fetchone()
    return dict(r) if r else {'envoi': envoi['id'], 'dossier': envoi['dossier'], 'etat': 'soumis', 'rejete': 0, 'avis_json': '[]'}


def _appliquer(desk, envoi, avis_id, nat):
    s = _suivi(desk, envoi)
    etat = s['etat']
    if nat in ('accuse', 'accepte') and ORDRE.index(nat) > ORDRE.index(etat):
        etat = nat                                   # jamais de recul ; un accusé n'est jamais une acceptation
    avis = json.loads(s['avis_json'] or '[]') + [avis_id]
    desk.db.execute('INSERT INTO ebarreau_suivi56121(envoi,dossier,etat,rejete,avis_json,maj_le) VALUES(?,?,?,?,?,?) ON CONFLICT(envoi) DO UPDATE SET '
                    'etat=excluded.etat, rejete=excluded.rejete, avis_json=excluded.avis_json, maj_le=excluded.maj_le',
                    (envoi['id'], envoi['dossier'], etat, 1 if (nat == 'rejete' or s['rejete']) else 0, json.dumps(avis[-50:]), _now()))
    return etat


def traiter(desk, expediteur, objet, texte='', message_id='', boite='', uid='', recu_le=''):
    """Un courriel relevé : avis du RPVA ? → noté (une fois par Message-ID), rattaché s'il désigne UN envoi transmis. Rend l'avis ou None."""
    if not est_avis(desk, expediteur, objet):
        return None
    ensure_schema(desk)
    cle = _h(message_id) if message_id else _h('%s|%s|%s' % (boite, uid, objet))
    deja = desk.db.execute('SELECT * FROM ebarreau_avis56121 WHERE cle=?', (cle,)).fetchone()
    if deja:
        return dict(deja)
    nat = nature(objet, texte)
    liste = rgs(objet, texte)
    cands = candidats(desk, liste)
    aid = 'eb121-' + uuid.uuid4().hex[:20]
    if len(cands) == 1:
        etat, motif, envoi = 'rattache', 'n° RG %s de l’envoi' % liste[0], cands[0]
    else:
        etat, envoi = 'a_rattacher', None
        motif = 'aucun n° RG dans l’avis' if not liste else ('plusieurs envois portent ce n° RG' if cands else 'aucun envoi transmis ne porte ce n° RG')
    desk.db.execute('INSERT INTO ebarreau_avis56121(id,cle,recu_le,expediteur_h,objet,nature,rg,boite,uid,message_id,envoi,dossier,etat,motif,cree_le,maj_le) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (aid, cle, str(recu_le or '')[:40], _h(expediteur), str(objet or '')[:300], nat, liste[0] if liste else '', str(boite or '')[:200],
                     str(uid or '')[:20], str(message_id or '')[:300], envoi['id'] if envoi else '', envoi['dossier'] if envoi else '', etat, motif, _now(), _now()))
    if envoi:
        _appliquer(desk, envoi, aid, nat)
    desk.db.commit()
    desk.audit('ebarreau56121_avis', {'avis': aid, 'nature': nat, 'etat': etat})
    return dict(desk.db.execute('SELECT * FROM ebarreau_avis56121 WHERE id=?', (aid,)).fetchone())


def a_l_arrivee(desk, key, report):
    """Point de montage du relevé de la boîte (comme ``routine_message56106.a_l_arrivee``) : jamais bloquant pour le relevé."""
    try:
        report = report or {}
        if not est_avis(desk, report.get('sender'), report.get('subject')):
            return False
        traiter(desk, report.get('sender'), report.get('subject'), '', report.get('incoming_message_id') or '', report.get('source_mailbox') or '',
                report.get('source_uid') or '', report.get('received_at') or '')
        return True
    except Exception as ex:   # noqa: BLE001 — le relevé des courriels continue toujours
        try:
            desk.db.rollback()
            desk.audit('ebarreau56121_avis_differe', {'cause': type(ex).__name__})
        except Exception:   # noqa: BLE001
            pass
        return False


# ================================================================================================ gestes de l'avocat
def _acteur(acteur):
    if isinstance(acteur, (tuple, list)) and len(acteur) == 2 and acteur[1] in ROLES:
        return str(acteur[0]), str(acteur[1])
    raise Stop('role_insuffisant')


def _masques(desk, acteur):
    from . import membres5650
    try:
        return set(membres5650.hidden_for(desk.c['state_dir'], *acteur)) | set(membres5650.viewer_hidden() or ())
    except Exception:   # noqa: BLE001
        raise Stop('controle_acces_indisponible') from None


def rattacher(desk, acteur, avis_id, envoi_id):
    acteur = _acteur(acteur)
    ensure_schema(desk)
    a = desk.db.execute('SELECT * FROM ebarreau_avis56121 WHERE id=?', (str(avis_id or ''),)).fetchone()
    if a is None:
        raise Stop('introuvable')
    if a['etat'] == 'rattache':
        raise Stop('deja_rattache')
    envoi = next((x for x in _envois_transmis(desk) if x['id'] == str(envoi_id or '')), None)
    if envoi is None or envoi['dossier'] in _masques(desk, acteur):
        raise Stop('envoi_introuvable')
    _exiger_applicable(desk, envoi['dossier'])
    etat = _appliquer(desk, envoi, a['id'], a['nature'])
    desk.db.execute("UPDATE ebarreau_avis56121 SET etat='rattache', envoi=?, dossier=?, motif='rattaché par l’avocat', rattache_par=?, maj_le=? WHERE id=?",
                    (envoi['id'], envoi['dossier'], acteur[0], _now(), a['id']))
    desk.db.commit()
    desk.audit('ebarreau56121_rattache', {'avis': a['id'], 'envoi': envoi['id']})
    return {'ok': True, 'etat': etat, 'message': 'Avis rattaché : %s.' % libelle_etat(etat)}


def ecarter(desk, acteur, avis_id):
    acteur = _acteur(acteur)
    ensure_schema(desk)
    r = desk.db.execute('SELECT dossier FROM ebarreau_avis56121 WHERE id=?', (str(avis_id or ''),)).fetchone()
    _exiger_applicable(desk, r['dossier'] if r is not None else '')
    cur = desk.db.execute("UPDATE ebarreau_avis56121 SET etat='ecarte', rattache_par=?, maj_le=? WHERE id=? AND etat='a_rattacher'",
                          (acteur[0], _now(), str(avis_id or '')))
    desk.db.commit()
    if not cur.rowcount:
        raise Stop('introuvable')
    return {'ok': True, 'message': 'Avis écarté (gardé au journal).'}


def a_rattacher(desk, acteur):
    acteur = _acteur(acteur)
    ensure_schema(desk)
    return [dict(r) for r in desk.db.execute("SELECT id, recu_le, objet, nature, rg, motif FROM ebarreau_avis56121 WHERE etat='a_rattacher' ORDER BY cree_le DESC LIMIT 50")]


def suivis(desk, acteur, dossier=''):
    acteur = _acteur(acteur)
    ensure_schema(desk)
    masques = _masques(desk, acteur)
    out = []
    for x in _envois_transmis(desk):
        if x['dossier'] in masques or (dossier and x['dossier'] != dossier):
            continue
        s = _suivi(desk, x)
        out.append({'envoi': x['id'], 'dossier': x['dossier'], 'objet': x['objet'], 'rg': x['rg'], 'juridiction': x['juridiction'], 'etat': s['etat'],
                    'etat_libelle': libelle_etat(s['etat']), 'rejete': bool(s['rejete'])})
    return out


def section_html(desk, acteur, dossier=''):
    """Carte « Dépôts e-Barreau (avis du RPVA) » de la page « Signature électronique » (lecture seule ; gestes par boutons)."""
    from html import escape as e
    try:
        acteur = _acteur(acteur)
    except Stop:
        return ''
    if not applicable(desk, dossier):      # 5.6.121 (lot QC) : carte affichée pour le droit français seulement
        return ''
    lignes = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        e(s['objet'][:120]), e(s['rg'] or '—'), e(s['etat_libelle']), 'Avis de rejet reçu' if s['rejete'] else '') for s in suivis(desk, acteur, dossier))
    envois = [x for x in _envois_transmis(desk) if x['dossier'] not in _masques(desk, acteur)]
    options = ''.join('<option value="%s">%s — %s</option>' % (e(x['id'], quote=True), e(x['dossier']), e((x['rg'] or x['objet'])[:80])) for x in envois)
    avis = ''.join(
        ('<li class="sg121-avis"><strong>%s</strong> — %s (%s)<form class="m5-form" data-api="m56121/signature/ebarreau/rattacher" data-reload>'
         '<input type="hidden" name="avis" value="%s"><label>Envoi<select name="envoi">%s</select></label><button class="ax-btn" type="submit">Rattacher</button>'
         '<p class="m5-status" role="status"></p></form><form class="m5-form" data-api="m56121/signature/ebarreau/ecarter" data-reload><input type="hidden" name="avis" '
         'value="%s"><button class="ax-btn ghost" type="submit">Écarter</button><p class="m5-status" role="status"></p></form></li>') % (
            e(NATURES.get(a['nature'], a['nature'])), e(a['objet'][:160]), e(a['motif']), e(a['id'], quote=True), options, e(a['id'], quote=True))
        for a in a_rattacher(desk, acteur))
    return ('<section class="ax-card sg121-carte" id="sg121-ebarreau"><h2>Dépôts e-Barreau (avis du RPVA)</h2><p class="sg121-note">AxiorHub lit les avis du RPVA '
            'relevés par la messagerie et met à jour l’état : soumis → accusé → accepté. Il ne pilote jamais le portail. Formes des avis à qualifier sur de '
            'vrais messages.</p>%s%s%s</section>') % (
        ('<div class="table"><table class="vf-table"><thead><tr><th scope="col">Envoi</th><th scope="col">N° RG</th><th scope="col">État</th><th scope="col">'
         'Remarque</th></tr></thead><tbody>%s</tbody></table></div>' % lignes) if lignes else '<p class="sg121-vide">Aucun envoi e-Barreau transmis.</p>',
        ('<h3>Avis à rattacher</h3><ul class="sg121-avis-liste">%s</ul>' % avis) if avis else '',
        ('<details><summary>Expéditeurs des avis du RPVA (administrateur)</summary><form class="m5-form" data-api="m56121/signature/ebarreau/expediteurs" '
         'data-reload><label>Adresses, une par ligne<textarea name="expediteurs" rows="3">%s</textarea></label><button class="ax-btn" type="submit">Enregistrer'
         '</button><p class="m5-status" role="status"></p></form></details>' % e('\n'.join(expediteurs(desk)))) if acteur[1] == 'administrateur' and applicable(desk) else '')
