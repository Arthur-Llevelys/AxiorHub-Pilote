"""5.6.122 (lot DM) : parcours P122p du banc ``scripts/parcours-navigateur.py`` — deux droits applicables.

Vrai navigateur, données fictives (DOS-001), aucun service réel, aucun modèle. Déroulé :
- Paramètres › Cabinet : « Droits pratiqués » ; l'administrateur coche le droit espagnol et enregistre ; après rechargement, le droit
  principal reste le droit français et « Droits secondaires : Droit espagnol » s'affiche ;
- fiche du dossier, onglet Juridiction : « Second droit (dossier mixte) » réglé sur le droit espagnol ; après rechargement, la mention
  « Dossier mixte » s'affiche ;
- Recherche juridique du dossier : le territoire « Droits du dossier (…), un groupe par droit » est proposé et choisi par défaut ;
- 390 px : aucun défilement horizontal sur la fiche ; thème sombre lisible.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122p-pratiques.png, P122p-dossier.png, P122p-390.png.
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


def p122p_deux_droits(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p109h as H
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()

    # ---------------------------------------------------------------- 1. droits pratiqués du cabinet
    s.aller('/parametres?rubrique=cabinet#juridiction56120')
    p.wait_for_selector('#droits-pratiques56122 input[name="pratique.ES"]', timeout=20000 * f)
    verifier('Aucun droit secondaire.' in p.inner_text('#droits-pratiques56122'), 'P122p : état initial des droits pratiqués')
    p.check('#droits-pratiques56122 input[name="pratique.ES"]')
    with p.expect_response(lambda r: 'juridiction/pratiques' in r.url, timeout=15000 * f) as rep:
        p.locator('#droits-pratiques56122 button', has_text='Enregistrer les droits pratiqués').click()
    verifier(rep.value.status == 200, 'P122p : enregistrement des droits pratiqués : %s' % rep.value.status)
    p.wait_for_function("() => (document.querySelector('[data-j122-pratiques]') || {}).dataset && "
                        "document.querySelector('[data-j122-pratiques]').dataset.j122Pratiques === 'FR,ES'", timeout=15000 * f)
    texte = p.inner_text('#droits-pratiques56122')
    verifier('Droit principal' in texte and 'espagnol' in texte, 'P122p : droits pratiqués après enregistrement : %s' % texte[:200])
    p.locator('#droits-pratiques56122').screenshot(path=str(Path(banc.sortie) / 'P122p-pratiques.png'))
    s.propre('droits pratiqués')

    # ---------------------------------------------------------------- 2. dossier mixte
    s.aller('/dossier?' + urlencode({'id': 'DOS-001', 'vue': 'juridiction'}))
    p.wait_for_selector('form.j120-dossier select[name="secondaire"]', timeout=20000 * f)
    p.select_option('form.j120-dossier select[name="secondaire"]', 'ES')
    with p.expect_response(lambda r: 'juridiction/dossier/' in r.url, timeout=15000 * f) as rep:
        p.locator('form.j120-dossier button[type=submit]').click()
    verifier(rep.value.status == 200, 'P122p : enregistrement du second droit : %s' % rep.value.status)
    p.wait_for_selector('[data-j122-second="ES"]', timeout=15000 * f)
    verifier('Dossier mixte' in p.inner_text('#juridiction56120-dossier'), 'P122p : mention « Dossier mixte » absente')
    p.locator('#juridiction56120-dossier').screenshot(path=str(Path(banc.sortie) / 'P122p-dossier.png'))
    s.propre('dossier mixte')

    # ---------------------------------------------------------------- 3. recherche rangée par droit
    s.aller('/recherche-juridique?' + urlencode({'matter': 'DOS-001'}))
    p.wait_for_selector('select[name="territoire"]', timeout=20000 * f)
    choisi = p.eval_on_selector('select[name="territoire"]', 's => [s.value, s.options[s.selectedIndex].textContent]')
    verifier(choisi[0] == 'DOSSIER' and 'un groupe par droit' in choisi[1], 'P122p : territoire proposé : %s' % choisi)
    s.propre('recherche')

    # ---------------------------------------------------------------- 4. 390 px et thème sombre
    s.aller('/dossier?' + urlencode({'id': 'DOS-001', 'vue': 'juridiction'}))
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122p : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122p-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300 * f)
    couleur = p.evaluate("() => getComputedStyle(document.querySelector('[data-j122-second]')).color")
    fond = p.evaluate("() => getComputedStyle(document.querySelector('#juridiction56120-dossier')).backgroundColor")
    verifier(couleur != fond, 'P122p : mention illisible en thème sombre (%s sur %s)' % (couleur, fond))
    p.emulate_media(color_scheme='light')
    s.propre('P122p')


PARCOURS = (('P122p', 'Deux droits applicables : droits pratiqués du cabinet (droit principal et droit secondaire), dossier mixte sur la fiche, '
                      'recherche rangée par droit proposée, 390 px, sombre', p122p_deux_droits),)
