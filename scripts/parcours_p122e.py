"""5.6.122 (§ 0 Adoption, AD5, AD6, AD11) : parcours P122e du banc ``scripts/parcours-navigateur.py`` — garanties, socle et maturité.

Vrai navigateur, données fictives, aucun service réel. Déroulé :
- « Nos garanties » : les huit engagements, l'état réel des sauvegardes, de la pause et du mode local (ou « non disponible ») ;
- lien « Nos garanties » au pied de « Toutes les fonctions » ;
- Paramètres › Démarrer › « Fonctions du cabinet » : socle toujours actif, fonctions à activer avec leur maturité ; « Enregistrer le
  socle » (aucune case cochée) : le panneau n'affiche plus les fonctions hors socle et propose « N autre(s) fonction(s) à activer » ;
  « Tout afficher » : retour à l'état d'origine ;
- 390 px : pages sans défilement horizontal.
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


def p122e_adoption(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p109h as H
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/garanties')
    verifier(p.locator('section.gar122').count() == 8, 'engagements : %d' % p.locator('section.gar122').count())
    texte = p.inner_text('body')
    for t in ('« je ne sais pas »', 'Reprise propre après une coupure', 'Vos données restent chez vous'):
        verifier(t in texte, 'absent de la page : %s' % t)
    verifier(p.locator('.gar122-etat').count() >= 3, 'états du poste absents')
    s.propre('Nos garanties')

    s.aller('/parametres?rubrique=demarrage#fonctions-cabinet')
    sec = p.locator('#fonctions-cabinet')
    if not sec.evaluate('e => e.open'):
        sec.locator('summary').click()
    verifier(sec.locator('input[name="f:corporate"]').count() == 1, 'case « corporate » absente')
    verifier(sec.locator('input[name="f:courriels"]').count() == 0, 'le socle se décoche')
    verifier('Expérimental' in sec.inner_text(), 'maturité absente')
    for c in sec.locator('input[type=checkbox][name^="f:"]').all():
        if c.is_checked():
            c.uncheck()
    sec.locator('button[data-extra="mode=socle"]').click()
    p.wait_for_timeout(1500 * f)
    s.aller('/aujourdhui')
    p.click('#f5631-toggle')
    panneau = p.locator('#f5631-all')
    verifier('à activer selon vos besoins' in panneau.inner_text(), 'mention des fonctions à activer absente')
    verifier(panneau.locator('a[href$="/garanties"]').count() >= 1, 'lien « Nos garanties » absent du panneau')
    s.aller('/parametres?rubrique=demarrage#fonctions-cabinet')
    sec = p.locator('#fonctions-cabinet')
    if not sec.evaluate('e => e.open'):
        sec.locator('summary').click()
    sec.locator('button[data-extra="mode=tout"]').click()
    p.wait_for_timeout(1500 * f)
    s.aller('/aujourdhui')
    p.click('#f5631-toggle')
    verifier('à activer selon vos besoins' not in p.locator('#f5631-all').inner_text(), 'mode « tout » non rétabli')
    p.set_viewport_size({'width': 390, 'height': 844})
    for chemin in ('/garanties', '/parametres?rubrique=demarrage'):
        s.aller(chemin)
        p.wait_for_timeout(300 * f)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px : %s' % chemin)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122e')


PARCOURS = (('P122e', 'Adoption : « Nos garanties » (engagements, état du poste), socle et fonctions à activer avec leur maturité, panneau allégé '
                      'puis « Tout afficher », 390 px', p122e_adoption),)
