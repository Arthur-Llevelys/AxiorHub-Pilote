"""5.6.122 (lot HV, HV7) : parcours P122r du banc ``scripts/parcours-navigateur.py`` — « Vérifier avant remise » dans la vue scindée.

Vrai navigateur, données fictives (DOS-001, KERVILAC), aucun service réel, aucun modèle. Un Word fictif porte un commentaire, une
suppression suivie (« plafond interne ») et une propriété « auteur ». Déroulé :
- vue scindée ouverte ; « Vérifier avant remise » : panneau « Ce qui partira » (le fichier), puis les points bloquants en premier
  (commentaires, révisions suivies) et la propriété à confirmer ; aucun bouton de validation (contrôle du fichier seul) ;
- 390 px : aucun défilement horizontal ; thème sombre lisible.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122r-verification.png, P122r-390.png.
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


def p122r_verifier_avant_remise(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import test_v56122_hv7 as T
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    base = '/Dossiers/%s' % dossier.name
    (dossier / 'Lettre fictive KERVILAC.docx').write_bytes(T.docx_avec(commentaires=True, revisions=True, auteur=True))
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/documents/edit?' + urlencode({'vue': 'scindee', 'path': base + '/Lettre fictive KERVILAC.docx', 'matter': 'DOS-001'}))
    p.wait_for_function("() => (document.querySelector('[data-vs122-etat]') || {}).textContent && "
                        "document.querySelector('[data-vs122-etat]').textContent.includes('Document ouvert')", timeout=20000 * f)
    p.locator('[data-ce122-ouvrir]').click()
    p.wait_for_selector('[data-ce122] .ce122-constat', timeout=15000 * f)
    texte = p.inner_text('[data-ce122]')
    for attendu in ('Ce qui partira', 'Lettre fictive KERVILAC.docx', 'Commentaires dans le Word (1)', 'Révisions suivies dans le Word',
                    'Propriétés du document Word'):
        verifier(attendu in texte, 'P122r : « %s » absent du panneau : %s' % (attendu, texte[:400]))
    graves = p.eval_on_selector_all('[data-ce122] .ce122-constat', 'ns => ns.map(n => n.className)')
    verifier('ce122-bloquant' in graves[0], 'P122r : les points bloquants ne viennent pas en premier : %s' % graves)
    verifier(p.locator('[data-ce122-valider]').count() == 0, 'P122r : validation proposée pour un simple contrôle de fichier')
    p.locator('[data-ce122]').screenshot(path=str(Path(banc.sortie) / 'P122r-verification.png'))
    s.propre('vérification')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122r : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122r-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300 * f)
    couleur = p.evaluate("() => getComputedStyle(document.querySelector('.ce122-libelle')).color")
    fond = p.evaluate("() => getComputedStyle(document.querySelector('.ce122')).backgroundColor")
    verifier(couleur != fond, 'P122r : libellé illisible en thème sombre (%s sur %s)' % (couleur, fond))
    p.emulate_media(color_scheme='light')
    s.propre('P122r')


PARCOURS = (('P122r', 'Vérifier avant remise : contrôle du Word de la vue scindée (commentaires, révisions suivies, propriétés), points '
                      'bloquants en premier, sans validation pour un simple fichier, 390 px, sombre', p122r_verifier_avant_remise),)
