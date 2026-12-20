"""5.6.127 (lot FC) : fiche condensée de chaque dossier — le point de départ de chaque travail de l'IA.

Un modèle local lit beaucoup moins de texte à la fois qu'une IA en ligne. La fiche condensée réunit en une page ce qu'un collaborateur
garderait en tête : procédure et prochaine audience, faits enregistrés par l'avocat (distincts des faits seulement proposés), pièces clés
avec leur numéro, échéances à venir, position de l'adversaire (l'essentiel de ses dernières écritures), informations manquantes.

- **Sans IA, toujours à jour** : la fiche est assemblée à la lecture à partir des données structurées du dossier (``modele5651``,
  registre des pièces ``contentieux_pieces5689``, échéances ``deadlines450``, audiences ``audiences5688``, analyses des écritures reçues
  ``delta56100``). Une nouvelle pièce, un fait enregistré ou une échéance apparaissent aussitôt ; rien n'est à recalculer la nuit et le
  répartiteur (lot RP) n'a rien à repousser. Une empreinte du contenu date la dernière modification (« fiche à jour au … »).
- **Date et sources de chaque ligne** : chaque ligne dit d'où elle vient (pièce, saisie de l'avocat, analyse des écritures) et de quand.
- **L'avocat la lit et la corrige** : une ligne se corrige ou s'écarte ; la correction est datée, signée, et passe avant la donnée d'origine
  dans la fiche comme dans ce qui est transmis à l'IA. Rien n'est modifié dans les données d'origine.
- **Transmise à l'IA** : ``pour_ia`` rend un texte court (borné) ajouté au contexte de chaque rédaction (``contexte5651.for_drafting``) :
  échéances, pièces clés, position adverse et corrections de l'avocat — le reste y figure déjà. Les informations tirées d'une
  correspondance confidentielle entre avocats (art. 66-5) n'y figurent pas pour un document destiné à un tiers.

Recette prévue sur le poste minimum (lot IL) : banc BQ avec et sans fiche (temps et note) ; non mesurée ici.
"""
from datetime import date, datetime, timezone
import hashlib
from html import escape as e
import json
import re
from urllib.parse import urlencode

from .common import Stop

# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('dossiers', 'fiche_condensee_mise_a_jour', 'fiche_condensee56127', 'desk.sqlite3', 'matter'),
          ('dossiers', 'fiche_condensee_corrections_de_l_avocat', 'fiche_condensee56127_corrections', 'desk.sqlite3', 'matter'))
SCHEMA = '''CREATE TABLE IF NOT EXISTS fiche_condensee56127(matter TEXT PRIMARY KEY, empreinte TEXT NOT NULL, maj TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fiche_condensee56127_corrections(matter TEXT NOT NULL, cle TEXT NOT NULL, action TEXT NOT NULL CHECK (action IN ('corriger','ecarter')),
  texte TEXT NOT NULL DEFAULT '', origine TEXT NOT NULL DEFAULT '', par TEXT NOT NULL, le TEXT NOT NULL, PRIMARY KEY(matter, cle))'''
SECTIONS = (('procedure', 'Procédure'), ('faits', 'Faits enregistrés par l’avocat'), ('proposes', 'Faits proposés, non contrôlés'),
            ('pieces', 'Pièces clés'), ('echeances', 'Échéances à venir'), ('adverse', 'Position de l’adversaire'),
            ('manquant', 'Informations manquantes'))
MAX = {'faits': 25, 'proposes': 8, 'pieces': 15, 'echeances': 8, 'adverse': 6, 'manquant': 10}
ECHEANCES_OUVERTES = ('a_confirmer', 'confirmee', 'manuel', 'a_completer')
PREFIXE = 'm56127/fiche-condensee/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROLES_CORRECTION = ('administrateur', 'avocat')
MESSAGES = {'introuvable': 'Dossier introuvable.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
            'ligne_inconnue': 'Cette ligne n’existe plus dans la fiche : rechargez la page.', 'texte_invalide': 'Texte vide ou trop long (1 000 caractères au plus).',
            'origine_ou_csrf_refuse': 'Requête refusée : rechargez la page.'}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'ligne_inconnue': '409 Conflict', 'origine_ou_csrf_refuse': '403 Forbidden'}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def schema(desk):
    for instruction in SCHEMA.split(';'):
        if instruction.strip():
            desk.db.execute(instruction)


def _cle(*parts):
    return hashlib.sha256('\x1f'.join(str(p) for p in parts).encode()).hexdigest()[:16]


def _jour(desk):
    """Jour du cabinet (fuseau du cabinet), jamais la date de la machine."""
    from .catalogue56109 import jour_cabinet
    return jour_cabinet(desk)


def _table(desk, nom):
    return desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone() is not None


def _nom(chemin):
    return str(chemin or '').rstrip('/').rsplit('/', 1)[-1]


def _ligne(section, cle, texte, sources=(), quand='', origine='', marque=''):
    return {'section': section, 'cle': cle, 'texte': str(texte or '').strip(), 'sources': [s for s in sources if s][:3], 'date': str(quand or '')[:10],
            'origine': origine, 'marque': marque}


# ---------------------------------------------------------------------------------------------------------------- sources
def _procedure(desk, mid):
    from . import modele5651
    out = []
    try:
        proc = modele5651.reference_procedure(desk, mid)
    except Exception:   # noqa: BLE001 — section vide plutôt qu'une fiche en échec
        proc = None
    if proc:
        texte = ' · '.join(str(proc[k]) for k in ('juridiction', 'chambre', 'rg', 'nature', 'stade') if proc.get(k))
        if texte:
            out.append(_ligne('procedure', _cle('procedure', proc.get('id') or ''), texte, (), proc.get('updated') or '',
                              'saisie de l’avocat' if proc.get('origin') == 'avocat' else 'relevé dans les actes'))
    if _table(desk, 'audiences5688'):
        row = desk.db.execute("SELECT id, starts, juridiction, chambre, type_audience, updated FROM audiences5688 WHERE matter=? AND statut='a_venir' "
                              "AND starts>=? ORDER BY starts LIMIT 1", (mid, _jour(desk))).fetchone()
        if row:
            texte = 'Prochaine audience : %s%s' % (row['starts'][:16].replace('T', ' à '), (' — ' + row['juridiction']) if row['juridiction'] else '')
            out.append(_ligne('procedure', _cle('audience', row['id']), texte, (), row['updated'], 'agenda du cabinet'))
    return out


def _faits(desk, mid, confidential):
    from . import modele5651
    from .confidentiel5664 import source_is_confidential
    faits, proposes, n_proposes = [], [], 0
    try:
        rows = modele5651.assertions(desk, mid, reviews=('enregistre', 'propose', 'a_verifier'), current_only=True)
    except Exception:   # noqa: BLE001
        rows = []
    for a in sorted(rows, key=lambda a: (a['date_value'] == '', a['date_value'], a['updated'])):
        sources = a['sources'] or []
        if any(source_is_confidential(s) for s in sources) and not confidential:
            continue
        noms = [_nom(s.get('path') or s.get('label') or '') + (' p. %s' % s['page'] if s.get('page') else '') for s in sources]
        texte = ((a['date_value'] + ' — ') if a['date_value'] else '') + a['text']
        if a['review'] == 'enregistre':
            if len(faits) < MAX['faits']:
                faits.append(_ligne('faits', _cle('fait', a['id']), texte, noms, a['review_at'] or a['updated'],
                                    'saisie de l’avocat' if a['origin'] == 'avocat' else 'pièce, enregistré par l’avocat'))
        else:
            n_proposes += 1
            proposes.append(_ligne('proposes', _cle('propose', a['id']), texte, noms, a['updated'], 'proposé, non contrôlé',
                                   'à vérifier' if a['review'] == 'a_verifier' else 'proposé'))
    proposes = sorted(proposes, key=lambda x: x['date'], reverse=True)[:MAX['proposes']]
    return faits, proposes, n_proposes


def _pieces(desk, mid):
    if not _table(desk, 'contentieux_exhibits5689'):
        return []
    out = []
    from .contentieux_pieces5689 import ordre_numero
    rows = desk.db.execute("SELECT * FROM contentieux_exhibits5689 WHERE matter=? AND statut='actif'", (mid,)).fetchall()
    rows = sorted(rows, key=lambda r: (('cabinet', 'adverse', 'commun').index(r['cote']) if r['cote'] in ('cabinet', 'adverse', 'commun') else 3,
                                       ordre_numero(r['numero'])))
    for r in rows[:MAX['pieces']]:
        cote = {'cabinet': 'notre pièce', 'adverse': 'pièce adverse', 'commun': 'pièce commune'}.get(r['cote'], 'pièce')
        texte = '%s n° %s — %s' % (cote.capitalize(), r['numero'], r['titre'] or _nom(r['path']))
        out.append(_ligne('pieces', _cle('piece', r['id']), texte, (_nom(r['path']),), r['updated'] if 'updated' in r.keys() else '',
                          'registre des pièces'))
    return out


def _echeances(desk, mid):
    if not _table(desk, 'deadlines450'):
        return []
    out = []
    try:
        from .echeances450 import public
    except Exception:   # noqa: BLE001
        public = dict
    rows = desk.db.execute("SELECT * FROM deadlines450 WHERE matter=? AND status IN (%s) AND due<>'' AND due>=? ORDER BY due LIMIT ?"
                           % ','.join('?' * len(ECHEANCES_OUVERTES)), (mid, *ECHEANCES_OUVERTES, _jour(desk), MAX['echeances'])).fetchall()
    for r in rows:
        p = public(r)
        texte = '%s — %s%s' % (p.get('due_label') or r['due'], p.get('rule_label') or r['rule_id'],
                               '' if r['status'] in ('confirmee', 'manuel') else ' (%s)' % (p.get('status_label') or r['status']).lower())
        out.append(_ligne('echeances', _cle('echeance', r['id']), texte, (_nom(r['source_path']),), r['updated'], 'échéancier du dossier'))
    return out


_ESSENTIEL = re.compile(r'L[’\']essentiel\s*:\s*\n((?:- .*\n?)+)')


def _adverse(desk, mid):
    if not _table(desk, 'delta56100_resultats'):
        return []
    out = []
    for r in desk.db.execute("SELECT id, partie, titre, note, note_modifiee, created FROM delta56100_resultats WHERE dossier=? AND remplace_par='' "
                             "AND etat<>'ecarte' ORDER BY created DESC LIMIT 2", (mid,)):
        note = r['note_modifiee'] or r['note'] or ''
        m = _ESSENTIEL.search(note)
        if not m:
            continue
        for i, phrase in enumerate(x[2:].strip() for x in m.group(1).splitlines() if x.startswith('- ')):
            if len(out) >= MAX['adverse']:
                break
            out.append(_ligne('adverse', _cle('adverse', r['id'], i), phrase, (r['titre'],), r['created'],
                              'analyse des écritures de %s' % (r['partie'] or 'l’adversaire'), 'à vérifier sur la pièce'))
    return out


def _manquant(desk, mid):
    from . import memoire5651
    try:
        gaps = memoire5651.gaps(desk, mid)
    except Exception:   # noqa: BLE001
        return []
    return [_ligne('manquant', _cle('lacune', g['id']), g['expected'], (), g.get('updated') or g.get('created') or '', 'information manquante')
            for g in gaps[:MAX['manquant']]]


# ---------------------------------------------------------------------------------------------------------------- fiche
def corrections(desk, mid):
    schema(desk)
    return {r['cle']: dict(r) for r in desk.db.execute('SELECT * FROM fiche_condensee56127_corrections WHERE matter=?', (mid,))}


def construire(desk, mid, confidential=True):
    """``{sections: [(cle, titre, lignes)], maj, propose_total}`` ; corrections de l'avocat appliquées (ligne corrigée, ligne écartée)."""
    schema(desk)
    faits, proposes, n_proposes = _faits(desk, mid, confidential)
    brutes = {'procedure': _procedure(desk, mid), 'faits': faits, 'proposes': proposes, 'pieces': _pieces(desk, mid),
              'echeances': _echeances(desk, mid), 'adverse': _adverse(desk, mid), 'manquant': _manquant(desk, mid)}
    corr = corrections(desk, mid)
    sections = []
    for cle, titre in SECTIONS:
        lignes = []
        for l in brutes[cle]:
            c = corr.get(l['cle'])
            if c and c['action'] == 'ecarter':
                continue
            if c and c['action'] == 'corriger':
                l = dict(l, texte=c['texte'], origine='corrigé par l’avocat', date=c['le'][:10], marque='', corrige=True, avant=l['texte'])
            lignes.append(l)
        sections.append((cle, titre, lignes))
    empreinte = hashlib.sha256(json.dumps([[l['cle'], l['texte'], l['date']] for _k, _t, ls in sections for l in ls],
                                          ensure_ascii=False).encode()).hexdigest()
    row = desk.db.execute('SELECT empreinte, maj FROM fiche_condensee56127 WHERE matter=?', (mid,)).fetchone()
    if row and row['empreinte'] == empreinte:
        maj = row['maj']
    else:
        maj = _now()
        if hasattr(desk, 'soft_write'):
            desk.soft_write('INSERT OR REPLACE INTO fiche_condensee56127 VALUES (?,?,?)', (mid, empreinte, maj))
        else:
            desk.db.execute('INSERT OR REPLACE INTO fiche_condensee56127 VALUES (?,?,?)', (mid, empreinte, maj))
    return {'sections': sections, 'maj': maj, 'propose_total': n_proposes}


def pour_ia(desk, mid, confidential=False, budget=4000):
    """Texte court ajouté au contexte d'une rédaction : échéances, pièces clés, position adverse, corrections de l'avocat (le reste du
    dossier est déjà transmis par ``contexte5651``). Vide si rien d'utile."""
    try:
        fiche = construire(desk, mid, confidential)
    except Exception:   # noqa: BLE001 — jamais d'échec de rédaction pour ce complément
        return ''
    morceaux, utilise = [], 0
    for cle, titre, lignes in fiche['sections']:
        retenues = [l for l in lignes if cle in ('echeances', 'pieces', 'adverse') or l.get('corrige')]
        if not retenues:
            continue
        bloc = [titre + ' :'] + ['- %s%s%s' % (l['texte'], (' [%s]' % ', '.join(l['sources'])) if l['sources'] else '',
                                              ' (%s)' % l['marque'] if l['marque'] else (' (corrigé par l’avocat)' if l.get('corrige') else ''))
                                 for l in retenues]
        texte = '\n'.join(bloc)
        if utilise + len(texte) > budget:
            morceaux.append('(fiche condensée bornée à %d caractères)' % budget)
            break
        morceaux.append(texte)
        utilise += len(texte)
    if not morceaux:
        return ''
    return 'Fiche condensée du dossier (à jour au %s ; corrections de l’avocat prioritaires) :\n%s' % (fiche['maj'][:10], '\n\n'.join(morceaux))


def corriger(desk, acteur, mid, cle, action, texte=''):
    owner, role = acteur
    if role not in ROLES_CORRECTION:
        raise Stop('role_insuffisant')
    action = str(action or '')
    cle = str(cle or '')[:32]
    if action == 'retablir':
        schema(desk)
        desk.db.execute('DELETE FROM fiche_condensee56127_corrections WHERE matter=? AND cle=?', (mid, cle))
        desk.db.commit()
        return {'ok': True, 'message': 'Ligne rétablie telle qu’elle vient du dossier.'}
    if action not in ('corriger', 'ecarter'):
        raise Stop('texte_invalide')
    lignes = {l['cle']: l for _k, _t, ls in construire(desk, mid)['sections'] for l in ls}
    if cle not in lignes and cle not in corrections(desk, mid):
        raise Stop('ligne_inconnue')
    texte = ' '.join(str(texte or '').split())
    if action == 'corriger' and not 1 <= len(texte) <= 1000:
        raise Stop('texte_invalide')
    origine = (lignes.get(cle) or {}).get('avant') or (lignes.get(cle) or {}).get('texte') or ''
    desk.db.execute('INSERT OR REPLACE INTO fiche_condensee56127_corrections VALUES (?,?,?,?,?,?,?)',
                    (mid, cle, action, texte if action == 'corriger' else '', origine[:1000], str(owner)[:120], _now()))
    desk.db.commit()
    desk.audit('fiche_condensee56127_' + action, {'dossier': mid, 'ligne': cle})
    return {'ok': True, 'message': 'Correction enregistrée : elle passe avant la donnée d’origine.' if action == 'corriger' else 'Ligne écartée de la fiche.'}


# ---------------------------------------------------------------------------------------------------------------- page
def _dossier(desk, a, ident):
    from . import documents5697
    try:
        return documents5697.dossier(desk, a, str(ident or '')[:80])
    except Stop as ex:
        if str(ex) in ('controle_acces_indisponible', 'stockage_injoignable'):
            raise
        raise Stop('introuvable') from None


def _date_fr(iso):
    try:
        return date.fromisoformat(str(iso)[:10]).strftime('%d/%m/%Y')
    except ValueError:
        return ''


def page_html(desk, a, prefix, args):
    d = _dossier(desk, a, args.get('d'))
    fiche = construire(desk, d['id'], confidential=True)
    peut = a.role in ROLES_CORRECTION
    blocs = []
    for cle, titre, lignes in fiche['sections']:
        if cle == 'proposes' and fiche['propose_total'] > len(lignes):
            titre += ' (%d au total, les plus récents ici)' % fiche['propose_total']
        items = ''
        for l in lignes:
            meta = ' · '.join(x for x in (l['origine'], ', '.join(l['sources']), _date_fr(l['date'])) if x)
            outils = ''
            if peut:
                outils = ('<details class="fc127-corriger"><summary>Corriger</summary><form data-fc127-corriger data-cle="%s">'
                          '<textarea name="texte" rows="2" maxlength="1000" required>%s</textarea> '
                          '<button type="submit" class="ax-btn ghost">Enregistrer</button> '
                          '<button type="button" class="ax-btn ghost" data-fc127-action="ecarter">Écarter cette ligne</button>%s'
                          '</form></details>') % (e(l['cle'], quote=True), e(l['texte']),
                                                   ' <button type="button" class="ax-btn ghost" data-fc127-action="retablir">Rétablir l’origine</button>'
                                                   if l.get('corrige') else '')
            items += '<li data-fc127-ligne="%s"><span>%s</span>%s <small class="ax-muted">%s</small>%s%s</li>' % (
                e(l['cle'], quote=True), e(l['texte']), (' <em>(%s)</em>' % e(l['marque'])) if l['marque'] else '', e(meta),
                ('<br><small>Avant correction : %s</small>' % e(l['avant'])) if l.get('corrige') else '', outils)
        blocs.append('<section class="fc127-section"><h2>%s</h2>%s</section>' % (
            e(titre), ('<ul>%s</ul>' % items) if items else '<p class="ax-muted">Rien pour le moment.</p>'))
    retour = prefix + '/dossier?' + urlencode({'id': d['id']})
    return ('<div class="fc127" data-fc127 data-d="%s"><p><a class="ax-btn ghost" href="%s">Retour au dossier</a></p>'
            '<h1>Fiche condensée — %s</h1>'
            '<p>Ce que l’IA lit en premier pour chaque travail sur ce dossier. Fiche à jour au %s, sans IA, à partir des données du dossier. '
            'Une ligne corrigée ou écartée ici passe avant la donnée d’origine, qui reste inchangée.</p>'
            '<p role="status" data-fc127-statut></p>%s</div>') % (
        e(d['id'], quote=True), e(retour, quote=True), e(d.get('libelle') or d['id']), e(_date_fr(fiche['maj'])), ''.join(blocs))


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    head = '<script defer src="%s/static/v56127-fiche.js"></script>' % e(prefix, quote=True)
    try:
        try:
            if role not in ROLES:
                raise Stop('introuvable')
            from .whatsapp_import56127 import _acteur
            corps = page_html(desk, _acteur((owner, role)), prefix, args)
            out = page_out(shell('Fiche condensée', corps, prefix, auth['csrf'], '/dossiers', head))
        except Stop as ex:
            code = str(ex).split(':')[0]
            out = page_out(shell('Fiche condensée', '<div class="fc127"><p class="notice">%s</p><p><a class="ax-btn ghost" href="%s">Retour aux dossiers</a></p></div>' % (
                e(MESSAGES.get(code, code)), e(prefix + '/dossiers', quote=True)), prefix, auth['csrf'], '/dossiers'))
            out['status'] = '404 Not Found' if code == 'introuvable' else '400 Bad Request'
        out.setdefault('headers', []).append(('Cache-Control', 'private, no-store'))
        return out
    finally:
        try:
            desk.db.close()
        except Exception:   # noqa: BLE001
            pass


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and route == 'corriger' and role in ROLES_CORRECTION


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        if not allowed(role, method, name):
            raise Stop('introuvable')
        from .web440 import check_post
        from .whatsapp_import56127 import _acteur
        data = check_post(env, auth)
        d = _dossier(desk, _acteur((owner, role)), data.get('d'))
        return _out(corriger(desk, (owner, role), d['id'], data.get('cle'), data.get('action'), data.get('texte')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': MESSAGES.get(code, code)}, STATUTS.get(code, '400 Bad Request'))
