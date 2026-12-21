"""5.6.118 (lot A, audit B04/B05) : « Travaux sans suite » dans Diagnostic, réservé à l'administrateur.

Avant la 5.6.118, un contrôle des parties ou un remplissage de la revue pouvait être enregistré sans son travail (panne entre les deux
validations) : il restait « en attente » pour toujours et bloquait parfois les demandes suivantes (« remplissage déjà en cours »).

- ``plan`` : simulation en lecture seule. Pour chaque demande vivante sans travail vivant : « rattacher » (un seul travail vivant la
  désigne), « signaler l'interruption » (aucun travail, ou travail terminé sans suite) ou « examen manuel » (plusieurs travaux).
- ``appliquer`` : refait le plan sous verrou d'écriture et n'applique que s'il est identique à celui que l'administrateur a vu (empreinte).
  Rien n'est supprimé, aucun appel distant n'est relancé, aucun résultat n'est marqué réussi : une demande interrompue se relance à la main.
"""
import hashlib
import json

from .common import Stop

VIVANTS = ('pending', 'running', 'suspended', 'cancel_requested')
# table, états vivants, colonne du travail, valeur « sans travail », sorte de travail, clé dans les arguments, état d'interruption, libellé
REGISTRES = (
    ('controles_parties56117', ('en_attente', 'en_cours'), 'job_id', '', 'parties56117', 'controle', 'interrompu', 'Vérifier les parties'),
    ('revue56117_demandes', ('en_file', 'en_cours'), 'job_id', 0, 'revue56117_remplir', 'demande', 'echec', 'Remplir la revue'),
    ('preuve56128_demandes', ('en_file', 'en_cours'), 'job_id', 0, 'preuve56128_verifier', 'demande', 'echec', 'Grille de preuve'),   # 5.6.128 (P3)
)
ACTIONS = {'rattacher': 'Rattacher au travail en file', 'signaler_interruption': 'Marquer « interrompu » (à relancer à la main)',
           'examen_manuel': 'Examen manuel (plusieurs travaux) : rien n’est changé'}


def _tables(db):
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _travaux(db, kind, champ, ident):
    out = []
    for row in db.execute('SELECT id, status, args FROM jobs WHERE kind=?', (kind,)):
        try:
            args = json.loads(row[2] or '{}')
        except ValueError:
            continue
        if isinstance(args, dict) and str(args.get(champ) or '') == str(ident):
            out.append((int(row[0]), str(row[1] or '')))
    return out


def plan(desk):
    """Propositions triées (table, identifiant) ; aucune écriture."""
    db = desk.db
    tables = _tables(db)
    if 'jobs' not in tables:
        return []
    out = []
    for table, vivants, col, vide, kind, champ, echec, libelle in REGISTRES:
        if table not in tables:
            continue
        marks = ','.join('?' * len(vivants))
        for ident, etat, job in db.execute('SELECT id, etat, %s FROM %s WHERE etat IN (%s) ORDER BY id' % (col, table, marks), vivants).fetchall():
            if job not in (None, '', 0, '0'):
                ligne = db.execute('SELECT status FROM jobs WHERE id=?', (int(job),)).fetchone()
                if ligne is not None and str(ligne[0]) in VIVANTS:
                    continue                                   # demande saine : son travail est vivant
                action, valeur = 'signaler_interruption', echec    # travail disparu ou terminé sans mettre la demande à jour
            else:
                travaux = _travaux(db, kind, champ, ident)
                actifs = [t for t in travaux if t[1] in VIVANTS]
                if len(travaux) == 1 and len(actifs) == 1:
                    action, valeur = 'rattacher', actifs[0][0]
                elif not actifs and len(travaux) <= 1:
                    action, valeur = 'signaler_interruption', echec
                else:
                    action, valeur = 'examen_manuel', None
            out.append({'table': table, 'id': str(ident), 'demande': libelle, 'etat': etat, 'job': job if job not in (None, '') else '',
                        'action': action, 'valeur': valeur, 'libelle': ACTIONS[action]})
    return out


def empreinte(propositions):
    return hashlib.sha256(json.dumps(propositions, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:32]


def simuler(desk, role):
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    props = plan(desk)
    return {'propositions': props, 'empreinte': empreinte(props), 'a_changer': sum(p['action'] != 'examen_manuel' for p in props),
            'message': ('%d demande(s) sans suite trouvée(s) : relisez la liste, puis « Appliquer ».' % len(props)) if props
                       else 'Aucune demande sans suite.'}


def appliquer(desk, role, owner, attendue):
    """Applique le plan vu par l'administrateur (même empreinte), sous verrou ; sinon ``plan_modifie`` (refaire la simulation)."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    db = desk.db
    if db.in_transaction:
        db.commit()
    db.execute('BEGIN IMMEDIATE')
    try:
        props = plan(desk)
        if not attendue or empreinte(props) != str(attendue):
            raise Stop('plan_modifie')
        faits = 0
        for p in props:
            reg = next(r for r in REGISTRES if r[0] == p['table'])
            table, vivants, col = reg[0], reg[1], reg[2]
            marks = ','.join('?' * len(vivants))
            if p['action'] == 'rattacher':
                cur = db.execute('UPDATE %s SET %s=? WHERE id=? AND etat IN (%s)' % (table, col, marks), (p['valeur'] if table != 'controles_parties56117'
                                                                                                        else str(p['valeur']), p['id'], *vivants))
            elif p['action'] == 'signaler_interruption':
                cur = db.execute('UPDATE %s SET etat=?, maj_le=? WHERE id=? AND etat IN (%s)' % (table, marks), (p['valeur'], desk.now(), p['id'], *vivants))
            else:
                continue
            faits += cur.rowcount
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    desk.audit('reprise56118_travaux_sans_suite', {'par': str(owner)[:80], 'corrigees': faits, 'examen_manuel': sum(p['action'] == 'examen_manuel' for p in props)})
    return {'corrigees': faits, 'message': '%d demande(s) corrigée(s). Les demandes marquées « interrompu » se relancent depuis leur page.' % faits}
