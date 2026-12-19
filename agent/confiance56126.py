"""5.6.126 (lot AC) : une autonomie qui grandit avec la confiance — mesurée, proposée, jamais prise.

Base existante : ``autonomy480`` (niveaux par tâche, actions qui ne sont JAMAIS autonomes : envoyer, déposer, signer, payer, facturer,
supprimer) et ``qualite56121`` (distance entre le brouillon prêt et le texte réellement utilisé : 0 = utilisé tel quel).

- **Mesure** (``mesures``), par type de travail : brouillons utilisés, utilisés sans retouche (distance ≤ 0,05, seuil du banc de qualité),
  série en cours d'utilisations sans retouche, retouches substantielles (distance > 0,25) parmi les cinq dernières.
- **Préparation d'office** (``niveau``) pour les travaux que la revue nocturne peut lancer seule : ``mission`` (actes pour une échéance,
  réponse à des écritures adverses) et ``reponse`` (réponse à un client resté sans réponse). « D'office » : la nuit, le travail est préparé
  et attend « À relire » ; « sur demande » : la nuit, il est seulement proposé (une question, une réponse en un clic).
- **Monter** : après 10 utilisations consécutives sans retouche (réglable), AxiorHub PROPOSE de passer « d'office » ; l'avocat (ou
  l'administrateur) accepte d'un clic. Jamais de montée automatique.
- **Redescendre** : deux retouches substantielles parmi les cinq dernières → retour automatique à « sur demande », noté au journal et dit.
- Page Autonomie : « Ce que je fais seul, ce que je prépare, ce que je ne fais jamais ».
"""
from datetime import datetime, timezone
from html import escape as e
import json

from .common import Stop

NIVEAUX = {'d_office': 'Préparé d’office (la nuit, à relire)', 'sur_demande': 'Sur demande (proposé, vous décidez)'}
AUTO = {'mission': 'Actes pour une échéance et réponses aux écritures adverses', 'reponse': 'Réponses aux clients restés sans réponse'}
DEFAUTS = {'mission': 'd_office', 'reponse': 'd_office'}   # demande de l'avocat du 18 décembre 2026 : la revue nocturne prépare
LIBELLES = {'reponse': 'Préparer ma réponse', 'contrat': 'Relire ce contrat', 'point': 'Faire le point', 'reponse_directe': 'Réponse en direct',
            'mission': 'Missions'}
SANS_RETOUCHE = 0.05
SUBSTANTIELLE = 0.25
SERIE = 10
REGLAGE = 'confiance56126:niveaux'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS confiance56126_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, le TEXT NOT NULL, travail TEXT NOT NULL, avant TEXT NOT NULL,
    apres TEXT NOT NULL, motif TEXT NOT NULL, auteur TEXT NOT NULL DEFAULT '');
'''
EXPORT = (('reglages', 'journal_de_l_autonomie', 'confiance56126_journal', 'desk.sqlite3', None),)


def schema(desk):
    desk.db.executescript(SCHEMA)
    desk.db.commit()


def _niveaux(desk):
    r = desk.settings(REGLAGE, {}) or {}
    return {k: (r.get(k) if isinstance(r, dict) and r.get(k) in NIVEAUX else DEFAUTS[k]) for k in AUTO}


def niveau(desk, travail):
    return _niveaux(desk).get(travail, 'sur_demande')


def _changer(desk, travail, nouveau, motif, auteur=''):
    schema(desk)
    n = _niveaux(desk)
    avant = n[travail]
    if avant == nouveau:
        return False
    n[travail] = nouveau
    desk.setting(REGLAGE, n)
    desk.db.execute('INSERT INTO confiance56126_journal(le,travail,avant,apres,motif,auteur) VALUES(?,?,?,?,?,?)',
                    (datetime.now(timezone.utc).isoformat(timespec='seconds'), travail, avant, nouveau, motif, auteur))
    desk.db.commit()
    return True


def regler(desk, owner, role, travail, nouveau):
    if role not in ('administrateur', 'avocat'):
        raise Stop('droit_insuffisant')
    if travail not in AUTO or nouveau not in NIVEAUX:
        raise Stop('reglage_invalide')
    _changer(desk, travail, nouveau, 'choix de l’avocat', owner)
    return {'travail': travail, 'niveau': nouveau, 'message': 'Réglé : %s — %s.' % (AUTO[travail], NIVEAUX[nouveau])}


def _table(desk):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qualite56121_brouillons'").fetchone())


def mesures(desk):
    out = {}
    if not _table(desk):
        return {t: {'utilises': 0, 'sans_retouche': 0, 'serie': 0, 'substantielles_5': 0} for t in LIBELLES}
    for t in LIBELLES:
        d = [r[0] for r in desk.db.execute("SELECT distance FROM qualite56121_brouillons WHERE travail=? AND etat='utilise' AND banc=0 "
                                           "AND distance IS NOT NULL ORDER BY utilise_le DESC", (t,))]
        serie = 0
        for x in d:
            if x > SANS_RETOUCHE:
                break
            serie += 1
        out[t] = {'utilises': len(d), 'sans_retouche': sum(1 for x in d if x <= SANS_RETOUCHE), 'serie': serie,
                  'substantielles_5': sum(1 for x in d[:5] if x > SUBSTANTIELLE)}
    return out


def propositions(desk, seuil=SERIE):
    m, n = mesures(desk), _niveaux(desk)
    return [{'travail': t, 'libelle': AUTO[t], 'serie': m[t]['serie']} for t in AUTO if n[t] == 'sur_demande' and m[t]['serie'] >= seuil]


def reevaluer(desk):
    """Deux retouches substantielles parmi les cinq dernières : retour à « sur demande » (dit dans la page et le compte rendu)."""
    m, faits = mesures(desk), []
    for t in AUTO:
        if niveau(desk, t) == 'd_office' and m[t]['substantielles_5'] >= 2:
            if _changer(desk, t, 'sur_demande', '%d retouches substantielles sur les 5 derniers brouillons' % m[t]['substantielles_5']):
                faits.append(t)
    return faits


def journal(desk, n=20):
    schema(desk)
    return [dict(r) for r in desk.db.execute('SELECT * FROM confiance56126_journal ORDER BY id DESC LIMIT ?', (n,))]


def section_html(desk, prefix, role):
    try:
        from .autonomy480 import LOCKED
        m, n = mesures(desk), _niveaux(desk)
        props = {p['travail'] for p in propositions(desk)}
        lignes = ''.join('<tr><td>%s</td><td>%d</td><td>%d</td><td>%d</td><td>%d</td></tr>' % (e(LIBELLES[t]), x['utilises'], x['sans_retouche'], x['serie'],
                                                                                         x['substantielles_5']) for t, x in m.items())
        seul = ''.join('<li><strong>%s</strong> — %s%s%s</li>' % (
            e(AUTO[t]), e(NIVEAUX[n[t]]),
            (' <em>Proposition : %d utilisations de suite sans retouche, je peux préparer ce travail d’office.</em>' % m[t]['serie']) if t in props else '',
            ('' if role not in ('administrateur', 'avocat') else ' <button type="button" class="ax-btn ghost m5-post" data-api="m5636/confiance/regler" '
             'data-corps="%s">%s</button>' % (e(json.dumps({'travail': t, 'niveau': 'sur_demande' if n[t] == 'd_office' else 'd_office'}), quote=True),
                                               'Repasser sur demande' if n[t] == 'd_office' else 'Préparer d’office')))
            for t in AUTO)
        jamais = ''.join('<li>%s</li>' % e(lab) for _k, lab in LOCKED)
        hist = ''.join('<li>%s — %s : %s → %s (%s)</li>' % (e(j['le'][:16].replace('T', ' ')), e(AUTO.get(j['travail'], j['travail'])), e(NIVEAUX.get(j['avant'], '')),
                                                          e(NIVEAUX.get(j['apres'], '')), e(j['motif'])) for j in journal(desk, 8))
    except Exception:   # noqa: BLE001 — la page reste disponible
        return ''
    return ('<section class="vf-panel ac126"><h2>Ce que je fais seul, ce que je prépare, ce que je ne fais jamais</h2>'
            '<h3>Ce que je prépare la nuit</h3><ul>%s</ul>'
            '<p class="vf-note">Après %d utilisations de suite sans retouche, je propose de préparer un travail d’office ; je ne le décide jamais seul. '
            'Deux retouches importantes sur les cinq derniers brouillons me font revenir « sur demande ».</p>'
            '<h3>Ce que je ne fais jamais</h3><ul>%s</ul>'
            '<h3>Confiance mesurée</h3><table class="vf-table"><thead><tr><th>Travail</th><th>Brouillons utilisés</th><th>Sans retouche</th>'
            '<th>Série en cours</th><th>Retouches importantes (5 derniers)</th></tr></thead><tbody>%s</tbody></table>%s</section>'
            % (seul, SERIE, jamais, lignes, ('<h3>Changements</h3><ul>%s</ul>' % hist) if hist else ''))
