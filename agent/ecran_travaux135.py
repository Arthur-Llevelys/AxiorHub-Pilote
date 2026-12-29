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
    texte = T.regler(desk, str(data.get('travail') or ''), data.get('consignes'))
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


def _carte(desk, f, modifiable):
    consigne = T.consignes(desk, f['id'])
    champ = ('<form class="m5-form" data-api="%s" data-reload><input type="hidden" name="travail" value="%s">'
             '<label><span>Consignes de votre cabinet</span><textarea name="consignes" rows="4" maxlength="%d" placeholder="Exemple : toujours proposer un échéancier avant l’assignation.">%s</textarea></label>'
             '<button class="ax-btn" type="submit">Enregistrer</button></form>' % (API, e(f['id'], quote=True), T.CONSIGNES_MAX, e(consigne)) if modifiable
             else '<h4>Consignes de votre cabinet</h4><p translate="no">%s</p>' % e(consigne) if consigne else '')
    return ('<details class="travaux135-fiche" id="travail-%s"><summary><strong>%s</strong>%s</summary>%s%s%s%s%s%s</details>' % (
        e(f['id'], quote=True), e(f['titre']), ' <span class="v109-meta">Consignes du cabinet</span>' if consigne else '', champ, _liste('Plan suivi', f['plan']),
        _liste('Points contrôlés', [p['point'] for p in f['points']]), _liste('Renseignements demandés s’ils manquent', [x['nom'] for x in f['informations']]),
        _liste('Textes lus avant d’écrire', _textes(f)), _liste('Jamais dans ce travail', f['interdits'])))


def html(desk, role):
    return ('<section class="ax-card v109-panneau travaux135" id="travaux135" aria-labelledby="t135-titre"><h2 id="t135-titre">Vos travaux fréquents</h2>'
            '<p class="ax-muted">Demandez le travail avec vos mots : l’IA suit la méthode de la fiche, lit les textes indiqués et signale ce qui manque.</p>%s'
            '<h3>Pour tous les travaux</h3>%s</section>') % (
        ''.join(_carte(desk, f, role in ROLES) for f in T.TRAVAUX), ''.join(_carte(desk, f, role in ROLES) for f in T.SOCLE))
