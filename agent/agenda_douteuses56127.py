"""5.6.127 (lot AP, suite) : dates inscrites ou proposées à l'agenda par l'analyse des avis AVANT le correctif, et douteuses.

Avant la 5.6.127, ``notices440`` pouvait inscrire (autonomie « agir ») ou proposer (« proposer seulement ») à l'agenda :
- des dates tirées d'une **note interne d'AxiorHub** (boucle des notes « (2) », « (3) »…) ;
- des dates tirées d'**écritures ou d'un bordereau** d'une partie pris pour un avis (nom du fichier) — ex. la date d'un bordereau
  devenue « Audience » ;
- des dates d'un document « renvoi après cassation » pris pour un renvoi d'audience ;
- deux dates de **même nature** dans un même avis (« Clôture » donnée à l'audience de plaidoirie).

``lister`` les retrouve dans le journal des avis analysés (``notices440``), sans lire l'agenda (affichage rapide) ; ``retirer`` agit sur
les seules dates cochées par l'avocat ou l'administrateur, après confirmation : une proposition en attente est écartée (rien n'avait
été écrit) ; un événement créé par AxiorHub est retiré de l'agenda Nextcloud (il passe dans la corbeille de l'agenda Nextcloud) ;
un événement d'un tiers n'est jamais touché (``dav.delete_event`` le refuse). Rien n'est fait sans le geste exprès ; tout est journalisé.
"""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import PurePosixPath
import re

from .common import Stop, fold

# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('cabinet', 'agenda_dates_douteuses_retirees', 'agenda_retraits56127', 'desk.sqlite3', None),)
EXPORT_EXCLUES = (('agenda_retraits56127_cles', 'Reçus techniques d’idempotence du retrait des dates douteuses (aucun contenu du cabinet).'),)
SCHEMA = '''CREATE TABLE IF NOT EXISTS agenda_retraits56127(id TEXT PRIMARY KEY, retire_le TEXT NOT NULL, par TEXT NOT NULL, resultat TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agenda_retraits56127_cles(cle TEXT PRIMARY KEY, acteur TEXT NOT NULL, recu TEXT NOT NULL);'''
ROLES = ('administrateur', 'avocat')
MOTIFS = {'production': 'note interne d’AxiorHub, pas un avis', 'ecriture': 'écritures ou bordereau d’une partie, pas un avis',
          'cassation': '« renvoi après cassation » pris pour un renvoi d’audience', 'double': 'deux dates de même nature dans le même avis'}
ETATS = {'cree': 'inscrite à l’agenda', 'a_valider': 'proposée, en attente de validation'}


def schema(desk):
    desk.db.executescript(SCHEMA)


def _ident(row_id, date, titre):
    return hashlib.sha256(('%s|%s|%s' % (row_id, date, titre)).encode('utf-8')).hexdigest()[:24]


def _motif(desk, path):
    from . import productions56127
    nom = PurePosixPath(path).name
    if productions56127.est_production(desk, chemin=path, nom=nom):
        return 'production'
    if productions56127.nature('', nom) in ('ecriture', 'bordereau'):
        return 'ecriture'
    if re.search(r'renvoi[\s_-]*(?:apres|apr)[\s_-]*cass', fold(nom)):
        return 'cassation'
    return ''


def lister(desk):
    """Dates douteuses encore présentes (ni retirées ici, ni déjà relues), du plus récent au plus ancien avis. Sans lecture de l'agenda."""
    from . import notices440
    notices440.ensure_schema(desk)
    schema(desk)
    retirees = {r['id'] for r in desk.db.execute('SELECT id FROM agenda_retraits56127')}
    out = []
    for row in desk.db.execute("SELECT id,matter,path,result,updated FROM notices440 WHERE status='done' ORDER BY updated DESC LIMIT 2000"):
        try:
            res = json.loads(row['result'] or '{}')
        except ValueError:
            continue
        entrees = [c for c in (res.get('calendar') or []) if isinstance(c, dict) and c.get('calendar') in ETATS]
        if not entrees:
            continue
        motif = _motif(desk, row['path'])
        titres = [c.get('title', '') for c in entrees]
        for c in entrees:
            m = motif or ('double' if titres.count(c.get('title', '')) > 1 else '')
            if not m:
                continue
            ident = _ident(row['id'], c.get('date', ''), c.get('title', ''))
            if ident in retirees:
                continue
            out.append({'id': ident, 'matter': row['matter'], 'date': c.get('date', ''), 'time': c.get('time', ''), 'titre': c.get('title', ''),
                        'source': PurePosixPath(row['path']).name, 'path': row['path'], 'etat': c['calendar'], 'etat_libelle': ETATS[c['calendar']],
                        'motif': m, 'motif_libelle': MOTIFS[m]})
    return out


def _ecarter_proposition(desk, item):
    from . import autonomy480
    autonomy480.ensure_schema(desk)
    marque = '« %s »' % item['source']
    for p in desk.db.execute("SELECT id,payload FROM autonomy_pending480 WHERE task='agenda_avis' AND status='pending'").fetchall():
        try:
            payload = json.loads(p['payload'])
        except ValueError:
            continue
        if marque in str(payload.get('description') or '') and str(payload.get('start') or '').startswith(item['date']):
            autonomy480.pending_decide(desk, p['id'], 'dismiss')
            return 'proposition_ecartee'
    return 'proposition_deja_traitee'


def _retirer_evenement(desk, item, dav):
    from . import juridiction56120
    urls = (desk.c.get('calendar') or {}).get('urls') or []
    if not urls:
        return 'agenda_non_configure'
    if dav is None:
        from .dav import DAV
        dav = DAV(desk.c['nextcloud'])
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(juridiction56120.fuseau(desk))
    jour = datetime.fromisoformat(item['date']).replace(tzinfo=tz)
    marque = '« %s »' % item['source']
    for ev in dav.events(urls, jour - timedelta(days=1), jour + timedelta(days=2), juridiction56120.fuseau(desk)):
        if marque in str(ev.get('description') or '') and str(ev.get('start') or '').startswith(item['date']) \
                and str(ev.get('uid') or '').startswith('axiorhub-'):
            dav.delete_event(ev['source_url'], ev['uid'], ev.get('etag') or '')
            return 'retiree_de_l_agenda'
    return 'absente_de_l_agenda'


def retirer(desk, acteur, data, dav=None):
    """Retire les dates cochées (``ids``), après confirmation (``confirme``). Clé d'idempotence ; journalisé ; aucun envoi."""
    compte, role = str(acteur[0]), str(acteur[1])
    if role not in ROLES:
        raise Stop('role_insuffisant')
    if not data.get('confirme'):
        raise Stop('confirmation_requise')
    cle = str(data.get('cle') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,128}', cle):
        raise Stop('cle_invalide')
    schema(desk)
    deja = desk.db.execute('SELECT * FROM agenda_retraits56127_cles WHERE cle=?', (cle,)).fetchone()
    if deja:
        if deja['acteur'] != compte:
            raise Stop('cle_idempotence_deja_utilisee')
        return json.loads(deja['recu'])
    voulus = {str(x) for x in (data.get('ids') or []) if isinstance(x, str)}
    items = [i for i in lister(desk) if i['id'] in voulus]
    if not items:
        raise Stop('aucune_date_a_retirer')
    resultats = []
    for item in items:
        try:
            res = _ecarter_proposition(desk, item) if item['etat'] == 'a_valider' else _retirer_evenement(desk, item, dav)
        except Stop as ex:
            res = 'erreur:' + str(ex)[:60]
        if not res.startswith('erreur') and res != 'agenda_non_configure':
            desk.db.execute('INSERT OR REPLACE INTO agenda_retraits56127(id,retire_le,par,resultat) VALUES(?,?,?,?)', (item['id'], desk.now(), compte, res))
        desk.audit('agenda56127_date_retiree', {'matter': item['matter'], 'date': item['date'], 'titre': item['titre'][:120], 'source': item['source'][:160],
                                                'motif': item['motif'], 'resultat': res, 'par': compte})
        resultats.append({'id': item['id'], 'date': item['date'], 'titre': item['titre'], 'resultat': res})
    faits = sum(1 for r in resultats if r['resultat'] in ('retiree_de_l_agenda', 'proposition_ecartee', 'absente_de_l_agenda', 'proposition_deja_traitee'))
    recu = {'ok': True, 'resultats': resultats,
            'message': '%d date(s) traitée(s) sur %d : retirées de l’agenda (corbeille de l’agenda Nextcloud) ou propositions écartées.' % (faits, len(resultats))}
    desk.db.execute('INSERT INTO agenda_retraits56127_cles(cle,acteur,recu) VALUES(?,?,?)', (cle, compte, json.dumps(recu, ensure_ascii=False)))
    desk.db.commit()
    return recu
