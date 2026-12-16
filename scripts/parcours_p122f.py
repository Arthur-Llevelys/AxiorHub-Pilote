"""5.6.122 (AD2, AD12) : parcours P122f du banc ``scripts/parcours-navigateur.py`` — rubrique « Accès à distance ».

Vrai navigateur, données fictives, aucun service réel ; le banc est une version serveur : la rubrique y explique les deux voies et renvoie
aux téléphones associés de la version serveur (le déroulé du poste — détection, connexion, relais, liaison du téléphone, droits depuis
le téléphone — est couvert par ``tests/test_v56122_acces_distance.py`` avec un programme ``tailscale`` fictif). Déroulé :
- la recherche des Paramètres trouve la rubrique par « tailscale » ;
- Paramètres › Cabinet et accès › Accès à distance : ce que cela apporte, comparaison en une ligne, Tailscale (métadonnées chez un
  prestataire américain), Headscale (rappel AD7), jamais publié sur Internet ;
- 390 px : page sans défilement horizontal.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122f_acces_distance(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p109h as H
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/parametres?rubrique=distance')
    texte = p.inner_text('body')
    for t in ('Accès à distance', 'Ce que cela apporte', 'prestataire américain', 'Un serveur mal tenu', 'jamais publié sur Internet',
              'Headscale : serveur du cabinet'):
        verifier(t in texte, 'absent de la rubrique : %s' % t)
    verifier(p.locator('a[aria-current="page"][href*="rubrique=distance"]').count() == 1, 'rubrique non signalée dans le menu')
    verifier(p.locator('a[data-p5660-keys*="tailscale"]').count() >= 1, 'mot-clé « tailscale » absent du menu')
    s.propre('Accès à distance')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/parametres?rubrique=distance')
    p.wait_for_timeout(300 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px : accès à distance')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122f')


PARCOURS = (('P122f', 'Accès à distance : rubrique (deux voies, comparaison, rappel AD7, jamais publié sur Internet), recherche « tailscale », '
                      '390 px', p122f_acces_distance),)
