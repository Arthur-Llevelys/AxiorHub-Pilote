"""5.6.120 (lot PV2, étapes 3 et 4) : temps passés et contacts du cabinet entre postes, par le journal d'opérations de ``sync56108``.

- **Temps passés** (``time500_entries``) : une saisie validée = un objet (``tps-``), partagé avec son dossier (dossier partagé ou reçu) ;
  modification concurrente d'une même saisie : fusion des champs distincts, sinon conflit ; une annulation reçue d'un autre poste garde une
  copie de la ligne (``sync56120_temps_annules``), jamais une perte. Aucune facture n'est numérotée par ce partage : la numérotation relève de
  l'outil de facturation en ligne (décision de l'avocat du 2026-12-08).
- **Contacts** (``contacts5636``) : publiés dans l'espace du cabinet quand l'administrateur du poste l'a choisi (``REGLAGE_CONTACTS``) ;
  jamais un contact relié à un dossier réservé ; fusion des champs distincts ; deux contacts semblables créés séparément ne sont jamais
  fusionnés (« doublon possible » signalé) ; un contact n'est jamais supprimé par la synchronisation (archivé au plus).

Charges validées champ par champ (liste fermée), sans chemin ni identifiant local.
"""
from datetime import datetime
import json
import re
import uuid

from .common import Stop
from . import sync56108 as S

REGLAGE_CONTACTS = 'sync56120:contacts'
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def _texte(v, n):
    return isinstance(v, str) and len(v) <= n and not _CTRL.search(v)


def _entier(v, mini, maxi):
    return type(v) is int and mini <= v <= maxi


def _jour(v):
    try:
        datetime.strptime(str(v), '%Y-%m-%d')
        return isinstance(v, str)
    except ValueError:
        return False


def _kinds():
    from .crm5636 import KINDS, CATEGORIES
    return tuple(KINDS), tuple(CATEGORIES)


TEMPS = {'dossier': lambda v: isinstance(v, str) and re.fullmatch(r'^dos-[0-9a-f]{32}$', v) is not None, 'jour': _jour,
         'minutes': lambda v: _entier(v, 1, 1440), 'taux_cents': lambda v: _entier(v, 0, 10 ** 9), 'montant_cents': lambda v: _entier(v, 0, 10 ** 11),
         'libelle': lambda v: _texte(v, 200), 'origine': lambda v: isinstance(v, str) and re.fullmatch(r'[a-z_]{0,30}', v) is not None,
         'auteur': lambda v: _texte(v, 120)}
CONTACT = {'kind': lambda v: v in _kinds()[0], 'category': lambda v: v in _kinds()[1], 'name': lambda v: _texte(v, 200) and bool(v.strip()),
           'first_name': lambda v: _texte(v, 200), 'company': lambda v: _texte(v, 200), 'function': lambda v: _texte(v, 200),
           'email': lambda v: _texte(v, 200), 'phone': lambda v: _texte(v, 200), 'address': lambda v: _texte(v, 2000), 'siren': lambda v: _texte(v, 200),
           'barreau': lambda v: _texte(v, 200), 'notes': lambda v: _texte(v, 2000), 'archive': lambda v: isinstance(v, bool)}
CHAMPS_CONTACT = ('kind', 'category', 'name', 'first_name', 'company', 'function', 'email', 'phone', 'address', 'siren', 'barreau', 'notes')


def valider_charge(type_, charge):
    """Forme stricte (aucune clé en plus) ; avant toute écriture."""
    genre, action = type_.split('.', 1)
    if not isinstance(charge, dict):
        raise Stop('charge_invalide')
    if charge.get('supprime') is True:
        if action not in ('suppression', 'resolution') or set(charge) != {'supprime'}:
            raise Stop('charge_invalide')
        return
    if action == 'suppression':
        raise Stop('charge_invalide')
    spec = {'temps': TEMPS, 'contact': CONTACT}.get(genre)
    if spec is None or set(charge) != set(spec) or not all(spec[k](charge[k]) for k in spec):
        raise Stop('charge_invalide')


# ------------------------------------------------------------------------------------------------ instantanés
def _colonnes(desk, table):
    return {r[1] for r in desk.db.execute('PRAGMA table_info(%s)' % table)}


def snapshot(desk, genre, local_id):
    from .sync56108_objets import _gid_dossier
    if genre == 'temps':
        if not S._table(desk.db, 'time500_entries'):
            return None
        r = desk.db.execute('SELECT * FROM time500_entries WHERE id=?', (local_id,)).fetchone()
        if not r:
            return None
        return {'dossier': _gid_dossier(desk, r['matter']), 'jour': str(r['day'] or '')[:10], 'minutes': int(r['minutes']),
                'taux_cents': max(0, int(r['rate_cents'] or 0)), 'montant_cents': max(0, int(r['amount_cents'] or 0)), 'libelle': str(r['label'] or '')[:200],
                'origine': re.sub(r'[^a-z_]', '', str(r['origin'] or ''))[:30], 'auteur': str(r['author'] if 'author' in r.keys() else '')[:120]}
    if genre == 'contact':
        if not S._table(desk.db, 'contacts5636'):
            return None
        r = desk.db.execute('SELECT * FROM contacts5636 WHERE id=?', (local_id,)).fetchone()
        if not r:
            return None
        out = {k: str(r[k] or '')[:2000 if k in ('notes', 'address') else 200] for k in CHAMPS_CONTACT}
        out['archive'] = bool(r['archived'])
        return out
    return None


def _lie_a_un_reserve(desk, contact):
    if not (S._table(desk.db, 'contact_links5636') and S._table(desk.db, 'dossiers5697')):
        return False
    return desk.db.execute("SELECT 1 FROM contact_links5636 l JOIN dossiers5697 d ON d.id=l.matter WHERE l.contact=? AND d.confidentialite='reserve'",
                           (contact,)).fetchone() is not None


def espace_pour(desk, genre, local_id, snap):
    from .sync56108_objets import _partage_de, objet_de
    if genre == 'temps':
        r = desk.db.execute('SELECT matter FROM time500_entries WHERE id=?', (local_id,)).fetchone()
        return _partage_de(desk, r[0]) if r and r[0] else None
    if genre == 'contact':
        if _lie_a_un_reserve(desk, local_id):
            return None   # jamais un contact d'un dossier réservé dans l'espace de tout le cabinet
        o = objet_de(desk, 'contact', local_id)
        if o is not None:
            return o['espace']
        esp = S.espace_cabinet(desk)
        return esp['id'] if esp is not None and desk.settings(REGLAGE_CONTACTS, False) is True else None
    return None


def publier_contacts(desk, actif, par=''):
    """Administrateur : publier les contacts de ce poste dans l'espace du cabinet (les fiches existantes partent au prochain échange)."""
    desk.setting(REGLAGE_CONTACTS, bool(actif))
    n = 0
    if actif and S._table(desk.db, 'contacts5636') and S.espace_cabinet(desk) is not None:
        for (cid,) in desk.db.execute('SELECT id FROM contacts5636 WHERE archived=0').fetchall():
            desk.db.execute("INSERT OR IGNORE INTO sync56108_capture(genre,local_id,quand) VALUES('contact',?,?)", (cid, S._maintenant()))
            n += 1
        desk.db.commit()
    desk.audit('sync56120_contacts_publies', {'actif': bool(actif), 'contacts': n, 'par': str(par)[:80]})
    return {'actif': bool(actif), 'contacts': n}


# ------------------------------------------------------------------------------------------------ projections
def _projeter_temps(desk, op, local_id, o, suites):
    from .sync56108_objets import _local_dossier
    ch = op['charge']
    if ch.get('supprime'):
        if local_id:
            row = desk.db.execute('SELECT * FROM time500_entries WHERE id=?', (local_id,)).fetchone()
            if row:   # annulée sur un autre poste : copie gardée (exportée), puis retirée des temps de ce poste
                desk.db.execute('INSERT OR REPLACE INTO sync56120_temps_annules(objet,matter,ligne,origine,quand) VALUES(?,?,?,?,?)',
                                (op['objet'], row['matter'], json.dumps(dict(row), ensure_ascii=False, default=str), op['origine'], S._maintenant()))
                desk.db.execute('DELETE FROM time500_entries WHERE id=?', (local_id,))
        return None
    matter = _local_dossier(desk, ch['dossier'])
    stamp = S._maintenant()
    auteur = 'author' in _colonnes(desk, 'time500_entries')
    if not local_id:
        local_id = 'sync56120-' + uuid.uuid4().hex
        cols = ['id', 'matter', 'day', 'minutes', 'rate_cents', 'amount_cents', 'label', 'origin', 'proposal_id', 'validated_at', 'created']
        vals = [local_id, matter, ch['jour'], ch['minutes'], ch['taux_cents'], ch['montant_cents'], ch['libelle'], ch['origine'] or 'synchronisation', '',
                stamp, stamp]
        if auteur:
            cols.append('author')
            vals.append(ch['auteur'])
        desk.db.execute('INSERT INTO time500_entries(%s) VALUES(%s)' % (','.join(cols), ','.join('?' for _ in cols)), vals)
    else:
        desk.db.execute('UPDATE time500_entries SET matter=?, day=?, minutes=?, rate_cents=?, amount_cents=?, label=?, origin=? WHERE id=?',
                        (matter, ch['jour'], ch['minutes'], ch['taux_cents'], ch['montant_cents'], ch['libelle'], ch['origine'] or 'synchronisation', local_id))
        if auteur:
            desk.db.execute('UPDATE time500_entries SET author=? WHERE id=?', (ch['auteur'], local_id))
    return local_id


def _projeter_contact(desk, op, local_id, o, suites):
    ch = op['charge']
    stamp = S._maintenant()
    if ch.get('supprime'):
        if local_id:   # jamais supprimé par la synchronisation : archivé
            desk.db.execute('UPDATE contacts5636 SET archived=1, updated=? WHERE id=?', (stamp, local_id))
        return local_id
    vals = [ch[k] for k in CHAMPS_CONTACT]
    if not local_id:
        local_id = uuid.uuid4().hex
        doublon = bool(ch['email']) and desk.db.execute('SELECT 1 FROM contacts5636 WHERE email=? AND archived=0', (ch['email'].lower(),)).fetchone()
        desk.db.execute('INSERT INTO contacts5636(id,%s,source,archived,created,updated) VALUES(?,%s,?,?,?,?)' % (
            ','.join(CHAMPS_CONTACT), ','.join('?' for _ in CHAMPS_CONTACT)), [local_id] + vals + ['synchronisation', int(ch['archive']), stamp, stamp])
        if doublon:   # même courriel déjà présent ici : jamais fusionné, signalé
            objet = op['objet']
            suites.append(lambda: (desk.db.execute("UPDATE sync56108_objets SET motif='doublon_possible' WHERE objet=?", (objet,)), desk.db.commit()))
    else:
        desk.db.execute('UPDATE contacts5636 SET %s, archived=?, updated=? WHERE id=?' % ','.join('%s=?' % k for k in CHAMPS_CONTACT),
                        vals + [int(ch['archive']), stamp, local_id])
    return local_id


PROJECTIONS = {'temps': _projeter_temps, 'contact': _projeter_contact}
