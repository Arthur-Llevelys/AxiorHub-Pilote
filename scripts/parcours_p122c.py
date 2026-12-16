"""5.6.122 (lots PT1 à PT4) : parcours P122c du banc ``scripts/parcours-navigateur.py`` — Paramètres rangés par besoin.

Vrai navigateur, données fictives, aucun service réel. Déroulé :
- menu des Paramètres par besoin (Cabinet et accès, Messagerie et agendas, IA et modèles, Droit et recherche, Documents, …) ;
- rubrique « Droit applicable et packs » : droit du cabinet, packs (bouton du catalogue signé, import de fichier), « Désactiver » puis
  « Réactiver » le pack allemand, « Ce que le droit active ou désactive » et son journal, cadrage de l'IA ;
- « Trouver un réglage » : « imap » trouve le réglage lui-même ; le clic mène à sa rubrique, champ mis en évidence ;
- « Essentiel » masque les sections sans réglage essentiel, « Tout » les rend ;
- Interface : présentation par défaut d'Aujourd'hui « Complet » enregistrée, puis la page Aujourd'hui s'ouvre en « Complet » ;
- 390 px : aucun défilement horizontal. Capture : P122c-droit.png.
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


def p122c_parametres(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p109h as H
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/parametres?rubrique=droit')
    menu = p.evaluate("() => document.querySelector('[data-p5660-nav]').textContent")   # textContent : la feuille met les familles en capitales
    for famille in ('Cabinet et accès', 'Messagerie et agendas', 'IA et automatisations', 'Droit et recherche', 'Documents', 'Postes et sauvegarde'):
        verifier(famille in menu, 'famille absente du menu : %s' % famille)
    for ident in ('droit-cabinet', 'packs-droit', 'outils-du-droit', 'cadrage-ia'):
        verifier(p.locator('#' + ident).count() == 1, 'section absente : %s' % ident)
    verifier(p.locator('#packs-droit a[href$="/packs-de-droit"]').count() == 1, 'bouton du catalogue signé absent')
    # ---------------------------------------------------------------- PT1 : désactiver puis réactiver le pack allemand
    p.locator('#packs-droit summary').click()
    ligne = p.locator('#packs-droit tr', has_text='allemand')
    verifier(ligne.count() == 1, 'pack allemand absent de la liste')
    ligne.locator('button', has_text='Désactiver').click()
    p.wait_for_function("() => [...document.querySelectorAll('#packs-droit tr')].some(t => t.textContent.includes('allemand') && t.textContent.includes('désactivé'))",
                        timeout=10000 * f)
    p.locator('#packs-droit summary').click() if not p.locator('#packs-droit[open]').count() else None
    p.locator('#packs-droit tr', has_text='allemand').locator('button', has_text='Réactiver').click()
    p.wait_for_function("() => [...document.querySelectorAll('#packs-droit tr')].some(t => t.textContent.includes('allemand') && t.textContent.includes('actif'))",
                        timeout=10000 * f)
    p.locator('#outils-du-droit summary').click() if not p.locator('#outils-du-droit[open]').count() else None
    verifier('Journal' in p.inner_text('#outils-du-droit'), 'journal absent')
    p.locator('.p5660-main').screenshot(path=str(Path(banc.sortie) / 'P122c-droit.png'))
    s.propre('rubrique Droit applicable et packs')
    # ---------------------------------------------------------------- PT3 : trouver un réglage, Essentiel / Tout
    p.fill('[data-p5660-find]', 'imap')
    p.wait_for_selector('.p122-resultats a', timeout=15000 * f)
    lien = p.locator('.p122-resultats a', has_text='').first
    verifier('rubrique=' in (lien.get_attribute('href') or '') and 'champ=' in (lien.get_attribute('href') or ''), 'lien de résultat : %r' % lien.get_attribute('href'))
    lien.click()
    p.wait_for_selector('.p122-trouve', timeout=10000 * f)
    s.aller('/parametres?rubrique=connexions')
    total = p.locator('details.p5621-section').count()
    p.click('[data-p122-niveau="essentiel"]')
    visibles = p.evaluate("() => [...document.querySelectorAll('details.p5621-section')].filter(d => d.getClientRects().length).length")
    verifier(0 < visibles < total, 'mode Essentiel : %d section(s) visibles sur %d' % (visibles, total))
    p.click('[data-p122-niveau="tout"]')
    verifier(p.evaluate("() => [...document.querySelectorAll('details.p5621-section')].filter(d => d.getClientRects().length).length") == total, 'mode Tout incomplet')
    # ---------------------------------------------------------------- PT2 : présentation par défaut d'Aujourd'hui
    s.aller('/parametres?rubrique=interface#aujourdhui-defaut')
    p.locator('#aujourdhui-defaut summary').click() if not p.locator('#aujourdhui-defaut[open]').count() else None
    p.select_option('#aujourdhui-defaut select[name="presentation"]', 'complet')
    p.click('#aujourdhui-defaut button[type="submit"]')
    p.wait_for_timeout(1200 * f)
    s.aller('/parametres?rubrique=interface')
    verifier(p.input_value('#aujourdhui-defaut select[name="presentation"]') == 'complet', 'présentation par défaut non enregistrée')
    p.select_option('#aujourdhui-defaut select[name="presentation"]', 'essentiel')
    p.click('#aujourdhui-defaut button[type="submit"]')
    p.wait_for_timeout(1200 * f)
    # ---------------------------------------------------------------- 390 px
    s.aller('/parametres?rubrique=droit')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122c')


PARCOURS = (('P122c', 'Paramètres rangés par besoin : « Droit applicable et packs » (désactiver puis réactiver un pack, ce que le droit active ou '
                      'désactive, journal), « Trouver un réglage » au niveau du champ, Essentiel / Tout, présentation par défaut d’Aujourd’hui, 390 px',
             p122c_parametres),)
