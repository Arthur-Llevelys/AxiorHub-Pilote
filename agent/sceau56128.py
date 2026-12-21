"""5.6.128 (P6) : journal scellé — sceau à clé locale du cabinet sur la chaîne d'audit.

La chaîne ``audit_chain_v290`` (5.6.32, purge ancrée 5.6.102) porte l'empreinte SHA-256 de l'entrée précédente : une ligne modifiée ou retirée
la rompt… sauf si l'on recalcule toutes les empreintes suivantes, ce que n'importe qui peut faire. Le **sceau** ajoute, pour chaque événement,
un code HMAC-SHA-256 calculé avec une **clé locale du cabinet** (fichier privé du dossier d'état, créé au premier événement scellé) et chaîné au
sceau précédent. Sans la clé, une entrée modifiée, supprimée ou insérée ne peut plus être rescellée.

Vérification au démarrage du service, à chaque passage des tests métier et à l'affichage (Diagnostic, Journal d'audit) : rupture = alerte
(« Journal modifié après coup le … »), jamais de réparation silencieuse ; clé absente alors que des sceaux existent = alerte, la clé n'est
jamais recréée. Les événements antérieurs à la 5.6.128 restent couverts par la seule chaîne d'empreintes (« scellé depuis le … »). Limite dite :
la disparition des toutes dernières lignes avec leurs sceaux ne se voit qu'en comparant avec un export daté (empreinte finale).

Export PDF daté du journal d'un dossier (événements dont le contenu nomme le dossier), avec l'état du sceau et l'empreinte finale.
"""
import hashlib
import hmac
import json
import os
from pathlib import Path

FICHIER_CLE = 'journal-sceau56128.key'
SCHEMA = 'CREATE TABLE IF NOT EXISTS journal_sceau56128(seq INTEGER PRIMARY KEY, precedent TEXT NOT NULL, mac TEXT NOT NULL)'
EXPORT_EXCLUES = (('journal_sceau56128', 'Sceaux du journal d’audit (codes calculés avec la clé locale du cabinet), sans contenu propre au cabinet.'),)
ETATS = {'integre': 'Journal intègre', 'modifie': 'Journal modifié après coup', 'cle_absente': 'Clé du sceau absente',
         'non_scelle': 'Journal pas encore scellé'}
MAX_EXPORT = 5000


def _chemin_cle(desk):
    return Path(desk.c['state_dir']) / FICHIER_CLE


def cle(desk, creer=False):
    """Clé locale (octets) ou None ; ``creer`` : créée seulement si absente (32 octets aléatoires, fichier privé)."""
    p = _chemin_cle(desk)
    try:
        if p.is_file():
            brut = json.loads(p.read_text(encoding='utf-8')).get('cle', '')
            return bytes.fromhex(brut) if len(brut) == 64 else None
    except (OSError, ValueError, AttributeError):
        return None
    if not creer:
        return None
    from .common import private_json
    valeur = os.urandom(32)
    private_json(p, {'cle': valeur.hex(), 'usage': 'sceau du journal d’audit AxiorHub (5.6.128) : ne pas supprimer ni copier hors des sauvegardes chiffrées'})
    return valeur


def _schema(desk):
    desk.db.execute(SCHEMA)   # une seule instruction : ne valide pas la transaction ouverte de l'appelant


def _mac(k, precedent, seq, empreinte):
    return hmac.new(k, ('%s\n%d\n%s' % (precedent, int(seq), empreinte)).encode(), hashlib.sha256).hexdigest()


def sceller(desk, seq, empreinte):
    """Scelle l'événement ``seq`` (appelé par ``cabinet_pilot.append_audit``, dans la même transaction). Rend le sceau ou '' :
    - premier sceau : la clé est créée ;
    - des sceaux existent mais la clé est illisible : rien n'est scellé (la vérification le signale ; la clé n'est jamais recréée)."""
    _schema(desk)
    dernier = desk.db.execute('SELECT mac FROM journal_sceau56128 ORDER BY seq DESC LIMIT 1').fetchone()
    k = cle(desk, creer=dernier is None)
    if k is None:
        return ''
    precedent = dernier[0] if dernier else ''
    mac = _mac(k, precedent, seq, empreinte)
    desk.db.execute('INSERT OR REPLACE INTO journal_sceau56128(seq, precedent, mac) VALUES(?,?,?)', (int(seq), precedent, mac))
    return mac


def verifier(desk):
    """État du sceau : {'etat', 'libelle', 'rompu_a', 'le', 'depuis', 'compte', 'empreinte', 'message'} — lecture seule, jamais de réparation."""
    from .cabinet_pilot import _anchor, chain_check
    _schema(desk)
    debut, _, _ = _anchor(desk)
    chaine = chain_check(desk, 1)
    lignes = desk.db.execute('SELECT seq, at, event_hash FROM audit_chain_v290 WHERE seq>? ORDER BY seq', (debut,)).fetchall()
    sceaux = {r[0]: (r[1], r[2]) for r in desk.db.execute('SELECT seq, precedent, mac FROM journal_sceau56128 WHERE seq>? ORDER BY seq', (debut,))}
    quand = {r[0]: r[1] for r in lignes}

    def sortie(etat, message, rompu=None, depuis='', compte=0, empreinte=''):
        return {'etat': etat, 'libelle': ETATS[etat], 'rompu_a': rompu, 'le': quand.get(rompu, '') if rompu else '', 'depuis': depuis,
                'compte': compte, 'empreinte': empreinte, 'message': message}
    if not chaine['valid']:
        return sortie('modifie', 'La chaîne d’empreintes est rompue à l’événement n° %s : une ligne a été modifiée ou retirée.' % chaine['broken_at'],
                      chaine['broken_at'])
    if not sceaux:
        return sortie('non_scelle', 'Aucun événement scellé pour l’instant (le sceau commence au prochain événement).', compte=len(lignes))
    k = cle(desk)
    if k is None:
        return sortie('cle_absente', 'La clé locale du sceau est absente ou illisible : le journal ne peut pas être vérifié. Restaurez-la depuis une '
                      'sauvegarde ; elle n’est jamais recréée.', compte=len(lignes))
    premier = min(sceaux)
    precedent, compte = None, 0
    connus = set()
    for seq, at, empreinte in lignes:
        if seq < premier:
            continue
        connus.add(seq)
        s = sceaux.get(seq)
        if s is None:
            return sortie('modifie', 'Événement n° %d sans sceau : il a été ajouté sans la clé du cabinet.' % seq, seq)
        if (precedent is not None and s[0] != precedent) or not hmac.compare_digest(s[1], _mac(k, s[0], seq, empreinte)):
            return sortie('modifie', 'Sceau de l’événement n° %d invalide : l’entrée a été modifiée après coup.' % seq, seq)
        precedent, compte = s[1], compte + 1
    orphelins = sorted(set(sceaux) - connus)
    if orphelins:
        return sortie('modifie', 'Événement n° %d retiré du journal (son sceau subsiste).' % orphelins[0], orphelins[0])
    return sortie('integre', 'Journal intègre : %d événement(s) scellé(s) vérifié(s).' % compte, depuis=quand.get(premier, ''), compte=compte,
                  empreinte=precedent or '')


def au_demarrage(config):
    """Vérification au démarrage du service (fil séparé, jamais bloquant) ; une rupture est écrite au journal pour l'alerte."""
    import threading

    def faire():
        try:
            from .desk import Desk
            d = Desk(config)
            try:
                v = verifier(d)
                d.setting('sceau56128:dernier', {'etat': v['etat'], 'rompu_a': v['rompu_a'], 'le': v['le'], 'a': d.now()})
                if v['etat'] in ('modifie', 'cle_absente'):
                    d.audit('sceau56128_alerte', {'etat': v['etat'], 'rompu_a': v['rompu_a']})
            finally:
                d.db.close()
        except Exception:   # noqa: BLE001 — le service démarre toujours
            pass
    threading.Thread(target=faire, name='sceau56128', daemon=True).start()


def _date(valeur):
    from .securite5688 import _when
    return _when(valeur) if valeur else ''


def ligne_html(desk, prefix=''):
    """Ligne « Journal intègre » (ou « Journal modifié après coup le … ») de la page Diagnostic et du Journal d'audit."""
    from html import escape as e
    try:
        v = verifier(desk)
    except Exception:   # noqa: BLE001 — jamais d'erreur sur la page ; jamais « intègre » non plus
        return '<p class="m88-bad" role="alert"><strong>Sceau du journal non vérifiable</strong> (lecture impossible).</p>'
    if v['etat'] == 'integre':
        return ('<p class="m88-ok" role="status"><strong>Journal intègre</strong> : %d événement(s) scellé(s) depuis le %s, aucune ligne modifiée, '
                'supprimée ni ajoutée sans la clé du cabinet.</p>') % (v['compte'], e(_date(v['depuis'])))
    if v['etat'] == 'non_scelle':
        return '<p class="ax-muted">%s</p>' % e(v['message'])
    titre = ('Journal modifié après coup le %s' % _date(v['le'])) if v['etat'] == 'modifie' and v['le'] else v['libelle']
    return ('<p class="m88-bad" role="alert"><strong>%s</strong> : %s Conservez une copie de la base, ne réparez rien et cherchez la cause '
            '(<a href="%s/parametres/journal-audit">Journal d’audit</a>).</p>') % (e(titre), e(v['message']), e(prefix, quote=True))


def evenements_dossier(desk, mid):
    out = []
    for r in desk.db.execute('SELECT seq, at, action, payload, event_hash FROM audit_chain_v290 ORDER BY seq'):
        try:
            data = json.loads(r['payload'])
        except ValueError:
            continue
        if isinstance(data, dict) and str(mid) in {str(data.get(k) or '') for k in ('matter', 'dossier', 'mid', 'dossier_id')}:
            out.append(dict(r))
            if len(out) >= MAX_EXPORT:
                break
    return out


def exporter_pdf(desk, mid, libelle=''):
    """PDF daté du journal du dossier : événements (date, action, auteur), état du sceau, empreinte finale du journal du cabinet."""
    from .document_projects import _pdf
    v = verifier(desk)
    evs = evenements_dossier(desk, mid)
    lignes = ['Journal du dossier %s' % (libelle or mid), 'Exporté le %s par AxiorHub — document interne du cabinet.' % _date(desk.now()), '',
              'État du journal : %s. %s' % (v['libelle'], v['message']),
              'Empreinte finale du journal scellé : %s' % (v['empreinte'] or 'aucune (journal non scellé ou non intègre)'), '',
              '%d événement(s) concernant ce dossier :' % len(evs)]
    for x in evs:
        try:
            auteur = json.loads(x['payload']).get('auteur') or json.loads(x['payload']).get('par') or 'système'
        except (ValueError, AttributeError):
            auteur = 'système'
        lignes.append('n° %d — %s — %s — %s' % (x['seq'], _date(x['at']), x['action'].replace('_', ' '), auteur))
    if len(evs) >= MAX_EXPORT:
        lignes.append('(liste limitée aux %d premiers événements)' % MAX_EXPORT)
    lignes += ['', 'Empreinte de l’export : comparez-la avec un export ultérieur pour vérifier que rien n’a disparu.']
    return _pdf(lignes)


# ------------------------------------------------------------------------------------------------ route (export du journal d'un dossier)
PREFIXE = 'm56128/journal/'
ROLES_EXPORT = ('administrateur', 'avocat')


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    return reste == PREFIXE + 'pdf' and method in ('GET', 'HEAD') and role in ROLES_EXPORT


def api(env, desk, auth, prefix, name, args, method):
    from urllib.parse import quote
    from .common import Stop
    from .web567 import actor
    acteur = actor(env)
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('introuvable')
        from . import acces5697
        from .dossier5624 import _matter
        mid = str(args.get('d') or '')[:80]
        try:
            acces5697.exiger(desk, acteur, dossier_id=mid)
            m = _matter(desk, mid)
        except Stop as ex:
            if str(ex) == 'controle_acces_indisponible':
                raise
            raise Stop('introuvable') from None
        data = exporter_pdf(desk, m['id'], m.get('label') or m.get('libelle') or m['id'])
        desk.audit('sceau56128_journal_exporte', {'matter': m['id'], 'par': acteur[0]})
        nom = 'Journal du dossier %s - %s.pdf' % (m['id'], desk.now()[:10])
        return {'status': '200 OK', 'kind': 'application/pdf', 'body': data if method == 'GET' else b'',
                'headers': [('Content-Disposition', "attachment; filename*=UTF-8''" + quote(nom)), ('Cache-Control', 'private, no-store')]}
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {'status': '404 Not Found' if code == 'introuvable' else '503 Service Unavailable', 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': code, 'message': 'Dossier introuvable.' if code == 'introuvable' else 'Export indisponible.'}),
                'headers': [('Cache-Control', 'private, no-store')]}
