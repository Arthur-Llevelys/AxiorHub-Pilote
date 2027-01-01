"""5.6.135 : « Vos travaux fréquents » (Rédiger › Modèles) : ce que l'IA suit, lit et contrôle pour chaque travail, et les consignes propres au cabinet.

Lecture seule, sauf le champ « Consignes de votre cabinet », enregistré travail par travail."""
from html import escape as e

from . import travaux135 as T
from .common import Stop

API = 'm5636/travaux'
ROLES = ('administrateur', 'avocat')


def regler(desk, role, data):
    if role not in ROLES:
        raise Stop('droit_insuffisant')
    ident = str(data.get('travail') or '')
    if 'trame' in data:
        texte = T.regler_trame(desk, ident, data.get('trame'))
        return {'message': 'Trame enregistrée.' if texte else 'Trame du cabinet retirée : la trame fournie est suivie.'}
    texte = T.regler(desk, ident, data.get('consignes'))
    return {'message': 'Consignes enregistrées.' if texte else 'Consignes retirées.'}


def _liste(titre, lignes):
    return '<h4>%s</h4><ul>%s</ul>' % (titre, ''.join('<li translate="no">%s</li>' % e(x) for x in lignes)) if lignes else ''


def _textes(f):
    """Articles groupés par code : « Code civil : 1103, 1104 »."""
    par = {}
    for r in f['textes']:
        for code, num in r['articles']:
            if num not in par.setdefault(code, []):
                par[code].append(num)
    return ['%s : %s' % (c, ', '.join(n)) for c, n in par.items()]


def _trames(desk, f, modifiable):
    """La trame que l'IA suit : celle du cabinet si elle existe, sinon celles fournies ; la note d'utilisation reste ici, jamais dans un écrit."""
    d, propre = T.TRAMES.get(f['id']) or {}, T.trame_du_cabinet(desk, f['id'])
    fournies = ''.join('<details class="travaux135-trame"><summary translate="no">%s</summary><pre translate="no">%s</pre></details>' % (e(v['nom']), e(v['texte'])) for v in d.get('variantes') or ())
    note = '<p class="ax-muted" translate="no">%s</p>' % e(d['usage']).replace('\n', '<br>') if d.get('usage') else ''
    champ = ('<form class="m5-form" data-api="%s" data-reload><input type="hidden" name="travail" value="%s"><label><span>Trame de votre cabinet, si vous préférez la vôtre (sans nom de client)</span>'
             '<textarea name="trame" rows="8" maxlength="%d">%s</textarea></label><button class="ax-btn" type="submit">Enregistrer la trame</button></form>' % (
                 API, e(f['id'], quote=True), T.TRAME_MAX, e(propre)) if modifiable else '')
    return '<h4>Trame suivie</h4>%s%s%s%s' % ('<p>La trame de votre cabinet remplace les trames fournies.</p>' if propre else '', note, fournies, champ) if fournies or champ else ''


def _carte(desk, f, modifiable):
    consigne = T.consignes(desk, f['id'])
    proposition = (T.TRAMES.get(f['id']) or {}).get('proposition') or ''
    champ = ('<form class="m5-form" data-api="%s" data-reload><input type="hidden" name="travail" value="%s">'
             '<label><span>Consignes de votre cabinet</span><textarea name="consignes" rows="4" maxlength="%d" placeholder="Exemple : toujours proposer un échéancier avant l’assignation.">%s</textarea></label>%s'
             '<button class="ax-btn" type="submit">Enregistrer</button></form>' % (API, e(f['id'], quote=True), T.CONSIGNES_MAX, e(consigne),
                 '<p class="ax-muted">Proposition à valider, non appliquée tant que vous ne l’écrivez pas ci-dessus : <span translate="no">%s</span></p>' % e(proposition) if proposition and not consigne else '') if modifiable
             else '<h4>Consignes de votre cabinet</h4><p translate="no">%s</p>' % e(consigne) if consigne else '')
    return ('<details class="travaux135-fiche" id="travail-%s"><summary><strong>%s</strong>%s</summary>%s%s%s%s%s%s%s</details>' % (
        e(f['id'], quote=True), e(f['titre']), ' <span class="v109-meta">Consignes du cabinet</span>' if consigne else '', champ, _trames(desk, f, modifiable), _liste('Plan suivi', f['plan']),
        _liste('Points contrôlés', [p['point'] for p in f['points']]), _liste('Renseignements demandés s’ils manquent', [x['nom'] for x in f['informations']]),
        _liste('Textes lus avant d’écrire', _textes(f)), _liste('Jamais dans ce travail', f['interdits'])))


def html(desk, role):
    return ('<section class="ax-card v109-panneau travaux135" id="travaux135" aria-labelledby="t135-titre"><h2 id="t135-titre">Vos travaux fréquents</h2>'
            '<p class="ax-muted">Demandez le travail avec vos mots : l’IA suit la méthode de la fiche, lit les textes indiqués et signale ce qui manque.</p>%s'
            '<h3>Pour tous les travaux</h3>%s</section>') % (
        ''.join(_carte(desk, f, role in ROLES) for f in T.TRAVAUX), ''.join(_carte(desk, f, role in ROLES) for f in T.SOCLE))
