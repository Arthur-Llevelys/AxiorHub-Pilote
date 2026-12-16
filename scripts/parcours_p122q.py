"""5.6.122 (lot FI, FI3) : parcours P122q du banc ``scripts/parcours-navigateur.py`` — interface en finnois.

Vrai navigateur, données fictives (DOS-001), aucun service réel. Le choix de langue (cookie ``axh_lang=fi``) donne des pages en finnois :
- Aujourd'hui : ``<html lang="fi">``, titre « Tänään », menu « Asetukset » ;
- fiche du dossier (onglet Juridiction) et Paramètres : textes finnois ; le choix de la langue montre « Suomi — käännös tarkistamatta » ;
- 390 px : aucun défilement horizontal malgré les mots finnois plus longs.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122q-aujourdhui.png, P122q-dossier.png, P122q-390.png.
"""
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122q_finnois(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p109h as H
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.context.add_cookies([{'name': 'axh_lang', 'value': 'fi', 'url': banc.origine}])

    s.aller('/aujourdhui')
    p.wait_for_timeout(500 * f)
    verifier(p.evaluate('document.documentElement.lang') == 'fi', 'P122q : langue de la page : %s' % p.evaluate('document.documentElement.lang'))
    texte = p.inner_text('body')
    for attendu in ('Tänään', 'Asetukset'):
        verifier(attendu in texte, 'P122q : « %s » absent d’Aujourd’hui' % attendu)
    verifier('Aujourd’hui' not in p.inner_text('h1'), 'P122q : titre resté en français')
    for reste in ('Mon compte', 'prochains jours'):   # 5.6.122 : trous communs à toutes les langues, comblés
        verifier(reste not in texte, 'P122q : « %s » resté en français sur Aujourd’hui' % reste)
    p.screenshot(path=str(Path(banc.sortie) / 'P122q-aujourdhui.png'))
    s.propre('Aujourd’hui (fi)')

    s.aller('/dossier?' + urlencode({'id': 'DOS-001', 'vue': 'juridiction'}))
    p.wait_for_selector('#juridiction56120-dossier', timeout=20000 * f)
    carte = p.inner_text('#juridiction56120-dossier')
    verifier('Droit applicable' not in carte, 'P122q : carte du droit applicable restée en français : %s' % carte[:200])
    for reste in ('relève du', 'Il suit le droit du cabinet'):   # 5.6.122 : phrase composée séparée en deux, chacune traduite
        verifier(reste not in carte, 'P122q : « %s » resté en français : %s' % (reste, carte[:200]))
    p.locator('#juridiction56120-dossier').screenshot(path=str(Path(banc.sortie) / 'P122q-dossier.png'))
    s.propre('dossier (fi)')

    s.aller('/parametres')
    p.wait_for_timeout(500 * f)
    verifier('käännös tarkistamatta' in p.content(), 'P122q : mention « käännös tarkistamatta » absente du choix de la langue')
    s.propre('Paramètres (fi)')

    s.aller('/aujourdhui')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(500 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122q : défilement horizontal à 390 px en finnois')
    p.screenshot(path=str(Path(banc.sortie) / 'P122q-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.context.add_cookies([{'name': 'axh_lang', 'value': 'fr', 'url': banc.origine}])
    s.propre('P122q')


PARCOURS = (('P122q', 'Interface en finnois : Aujourd’hui, fiche du dossier et Paramètres traduits, mention « à relire » dans le choix de la '
                      'langue, 390 px sans défilement horizontal', p122q_finnois),)
