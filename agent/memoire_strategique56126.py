"""5.6.126 (lot MS) : mémoire stratégique du cabinet — ce qu'un collaborateur sait des dossiers précédents, tiré des SEULS dossiers du cabinet.

Pour le dossier ouvert, deux encadrés :

- **Confrère adverse** (``dossier_parties5697``, rôle ``conseil_adverse``, nom comparé après pliage, jamais par proximité) : autres
  dossiers du cabinet où il est intervenu, écritures adverses reçues (``delta56100_events``), intervalle moyen entre deux écritures, et ce
  que nos analyses de ses écritures ont relevé, PAR GENRE seulement (contradictions, pièces manquantes, éléments nouveaux).
- **Juridiction et chambre** (``audiences5688``) : dossiers du cabinet, audiences tenues, renvois (audiences au-delà de la première dans un
  même dossier), intervalle moyen entre deux audiences d'un même dossier.

Règles : calcul pour la personne qui consulte, sur les seuls dossiers qu'elle peut lire (``acces5697.peut_lire_dossier``) ; aucun fait,
aucune phrase, aucune pièce d'un autre dossier (règle D3 du 18 décembre 2026) — des comptes, des genres et des liens vers les dossiers
lisibles ; les issues de décision ne sont pas structurées dans AxiorHub : l'encadré le dit au lieu de les deviner.
"""
from datetime import date, datetime, timezone
from html import escape as e
import json

from .common import fold

GENRES = {'contradiction': 'contradictions relevées', 'piece_manquante': 'pièces manquantes relevées', 'nouveau': 'éléments nouveaux',
          'incertain': 'points incertains'}


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def _lisibles(desk, acteur, ids):
    from .acces5697 import peut_lire_dossier
    return [i for i in dict.fromkeys(ids) if peut_lire_dossier(desk, acteur, i)]


def _jour(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _intervalle(dates):
    dates = sorted(d for d in dates if d)
    if len(dates) < 2:
        return None
    return round(sum((b - a).days for a, b in zip(dates, dates[1:])) / (len(dates) - 1))


def confreres(desk, dossier):
    if not _table(desk, 'dossier_parties5697'):
        return []
    return sorted({r['nom'] for r in desk.db.execute("SELECT nom FROM dossier_parties5697 WHERE dossier_id=? AND role='conseil_adverse'", (dossier,))})


def par_confrere(desk, acteur, nom, sauf=''):
    cle = fold(nom).strip()
    ids = [r['dossier_id'] for r in desk.db.execute("SELECT dossier_id, nom FROM dossier_parties5697 WHERE role='conseil_adverse'")
           if fold(r['nom']).strip() == cle and r['dossier_id'] != sauf]
    ids = _lisibles(desk, acteur, ids)
    out = {'nom': nom, 'dossiers': _titres(desk, ids), 'ecritures': 0, 'intervalle_jours': None, 'genres': {}}
    if ids and _table(desk, 'delta56100_events'):
        marques = ','.join('?' * len(ids))
        par_dossier = {}
        for r in desk.db.execute('SELECT dossier, created FROM delta56100_events WHERE dossier IN (%s) AND etat NOT IN (\'remplace\',\'annule\')' % marques, ids):
            par_dossier.setdefault(r['dossier'], []).append(datetime.fromtimestamp(int(r['created']), timezone.utc).date())
        out['ecritures'] = sum(len(v) for v in par_dossier.values())
        moyennes = [x for x in (_intervalle(v) for v in par_dossier.values()) if x is not None]
        out['intervalle_jours'] = round(sum(moyennes) / len(moyennes)) if moyennes else None
        if _table(desk, 'delta56100_resultats'):
            for r in desk.db.execute("SELECT points FROM delta56100_resultats WHERE dossier IN (%s) AND etat IN ('a_relire','retenu')" % marques, ids):
                try:
                    for p in json.loads(r['points'] or '[]'):
                        g = p.get('type') if isinstance(p, dict) else None
                        if g in GENRES:
                            out['genres'][g] = out['genres'].get(g, 0) + 1
                except ValueError:
                    continue
    return out


def _titres(desk, ids):
    if not ids or not _table(desk, 'dossiers5697'):
        return [{'id': i, 'titre': i, 'statut': ''} for i in ids]
    marques = ','.join('?' * len(ids))
    rows = {r['id']: r for r in desk.db.execute('SELECT id, titre, statut FROM dossiers5697 WHERE id IN (%s)' % marques, ids)}
    return [{'id': i, 'titre': (rows[i]['titre'] if i in rows else i), 'statut': (rows[i]['statut'] if i in rows else '')} for i in ids]


def juridictions(desk, dossier):
    if not _table(desk, 'audiences5688'):
        return []
    return sorted({(r['juridiction'], r['chambre']) for r in desk.db.execute("SELECT juridiction, chambre FROM audiences5688 WHERE matter=? AND juridiction<>''",
                                                                              (dossier,))})


def par_juridiction(desk, acteur, juridiction, chambre, aujourdhui=None):
    aujourdhui = (aujourdhui or date.today()).isoformat()
    par_dossier = {}
    for r in desk.db.execute('SELECT matter, starts FROM audiences5688 WHERE juridiction=? AND chambre=? AND matter<>\'\'', (juridiction, chambre)):
        par_dossier.setdefault(r['matter'], []).append(r['starts'])
    ids = _lisibles(desk, acteur, list(par_dossier))
    tenues = {i: [_jour(s) for s in par_dossier[i] if str(s)[:10] <= aujourdhui and _jour(s)] for i in ids}
    moyennes = [x for x in (_intervalle(v) for v in tenues.values()) if x is not None]
    return {'juridiction': juridiction, 'chambre': chambre, 'dossiers': len(ids), 'audiences': sum(len(v) for v in tenues.values()),
            'renvois': sum(max(0, len(v) - 1) for v in tenues.values()), 'intervalle_jours': round(sum(moyennes) / len(moyennes)) if moyennes else None}


def section_html(desk, prefix, acteur, dossier):
    try:
        blocs = []
        for nom in confreres(desk, dossier)[:3]:
            c = par_confrere(desk, acteur, nom, sauf=dossier)
            if not c['dossiers']:
                blocs.append('<li><strong>%s</strong> : aucun autre dossier du cabinet (que vous pouvez lire).</li>' % e(nom))
                continue
            liens = ', '.join('<a href="%s">%s</a>' % (e('%s/dossiers/%s' % (prefix, d['id']), quote=True), e(d['titre'])) for d in c['dossiers'][:6])
            genres = ', '.join('%d %s' % (n, GENRES[g]) for g, n in sorted(c['genres'].items(), key=lambda x: -x[1]))
            blocs.append('<li><strong>%s</strong> : %d autre(s) dossier(s) — %s ; %d écriture(s) reçue(s)%s%s.</li>' % (
                e(nom), len(c['dossiers']), liens, c['ecritures'],
                (', une tous les %d jours en moyenne' % c['intervalle_jours']) if c['intervalle_jours'] else '',
                ('. Nos analyses de ses écritures : %s' % e(genres)) if genres else ''))
        for j, ch in juridictions(desk, dossier)[:3]:
            s = par_juridiction(desk, acteur, j, ch)
            blocs.append('<li><strong>%s%s</strong> : %d dossier(s) du cabinet, %d audience(s) tenue(s), %d renvoi(s)%s. Issues des décisions : à lire dans '
                         'les dossiers (non structurées).</li>' % (e(j), (' — ' + e(ch)) if ch else '', s['dossiers'], s['audiences'], s['renvois'],
                                                                   (', %d jours en moyenne entre deux audiences' % s['intervalle_jours']) if s['intervalle_jours'] else ''))
    except Exception:   # noqa: BLE001 — la page du dossier s'affiche toujours
        return ''
    if not blocs:
        return ''
    return ('<section class="ax-card ms126"><h2>Ce que le cabinet sait déjà</h2><p class="vf-note">Tiré des seuls dossiers du cabinet que vous pouvez '
            'lire : des comptes et des liens, jamais les faits d’un autre dossier.</p><ul>%s</ul></section>' % ''.join(blocs))
