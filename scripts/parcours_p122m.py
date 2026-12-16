"""5.6.122 (lot HV, HV1) : parcours P122m du banc ``scripts/parcours-navigateur.py`` — « Relire comme le confrère adverse ».

Vrai navigateur, données fictives (DURAND, MARTIN, ZORVAL, DOS-001), aucun service réel ; le document Word est un fichier du stockage local
du banc (conclusions fictives avec un total de décompte faux, une pièce absente du bordereau, une demande hors dispositif). Déroulé :
- l'aperçu du document (``/dossier/apercu``) propose « Relire comme le confrère adverse » ;
- ``/documents/edit?vue=adverse&path=…`` : objections classées, critiques en tête, filtre par contrôle ;
- « Voir la preuve », « Voir le raisonnement adverse » ;
- « Conserver avec un motif interne » sans motif : refus lisible ; avec motif : retenu ;
- « Modifier » sur le total du décompte (texte proposé, 3 500 €) puis « Appliquer dans Word » : vue scindée reprise sur la session, la
  correction y est une proposition ; « Appliquer » l'écrit en révision ; l'original reste intact (octets identiques) ;
- 390 px : aucun défilement horizontal ; thème sombre lisible.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122m-adverse.png, P122m-390.png.
"""
import hashlib
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
NOM = 'Conclusions fictives ZORVAL.docx'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122m_adverse(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import test_v56122_hv1 as T
    from agent import bibliotheque5639 as L
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    original = L.build_docx([(x, 'normal') for x in T.LIGNES], notice=False)
    (dossier / NOM).write_bytes(original)
    chemin = '/Dossiers/%s/%s' % (dossier.name, NOM)
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()

    # ---------------------------------------------------------------- 0. bouton dans l'aperçu du document
    apercu = p.evaluate("u => fetch(u, {credentials: 'same-origin'}).then(r => r.json())",
                        banc.url + '/dossier/apercu?' + urlencode({'matter': 'DOS-001', 'path': chemin}))
    verifier('vue=adverse' in str(apercu.get('adverse_url', '')), 'P122m : l’aperçu ne propose pas la relecture adverse : %s' % {k: apercu.get(k) for k in ('adverse_url', 'error')})

    # ---------------------------------------------------------------- 1. relecture, critiques en tête, filtre
    s.aller('/documents/edit?' + urlencode({'vue': 'adverse', 'path': chemin, 'matter': 'DOS-001'}))
    p.wait_for_selector('[data-ra122-liste] .ra122-obj', timeout=20000 * f)
    gravites = p.eval_on_selector_all('[data-ra122-liste] .ra122-obj', 'ns => ns.map(n => n.dataset.gravite)')
    verifier(gravites[:2] == ['critique', 'critique'], 'P122m : critiques pas en tête : %s' % gravites[:4])
    rangs = {'critique': 0, 'important': 1, 'suggestion': 2}
    verifier([rangs[g] for g in gravites] == sorted(rangs[g] for g in gravites), 'P122m : ordre des gravités : %s' % gravites)
    controles = set(p.eval_on_selector_all('[data-ra122-liste] .ra122-obj', 'ns => ns.map(n => n.dataset.controle)'))
    verifier(controles == {'faits', 'fondement', 'jurisprudence', 'demandes'}, 'P122m : contrôles : %s' % controles)
    verifier('Relecture terminée' in p.inner_text('[data-ra122-etat]'), 'P122m : état : %r' % p.inner_text('[data-ra122-etat]'))
    s.propre('relecture adverse affichée')
    p.locator('[data-ra122-filtres] button', has_text='Demandes').click()
    visibles = p.eval_on_selector_all('[data-ra122-liste] .ra122-obj', 'ns => ns.filter(n => !n.hidden).map(n => n.dataset.controle)')
    verifier(visibles and set(visibles) == {'demandes'}, 'P122m : filtre « Demandes » : %s' % visibles)
    p.locator('[data-ra122-filtres] button', has_text='Tous').click()

    # ---------------------------------------------------------------- 2. preuve et raisonnement
    piece = p.locator('.ra122-obj', has_text='Pièce citée absente du bordereau').first
    piece.locator('summary', has_text='Voir la preuve').click()
    piece.locator('summary', has_text='Voir le raisonnement adverse').click()
    verifier('écartée des débats' in piece.inner_text(), 'P122m : raisonnement adverse absent')
    verifier('paragraphe 6' in piece.inner_text(), 'P122m : passage de l’acte non situé')

    # ---------------------------------------------------------------- 3. conserver : motif interne exigé
    affirmation = p.locator('.ra122-obj', has_text='Affirmation catégorique sans pièce').first
    affirmation.locator('summary', has_text='Proposer une correction').click()
    affirmation.locator('input[name="decision"][value="conserver"]').check()
    affirmation.locator('button', has_text='Retenir').click()
    p.wait_for_function("() => document.querySelector('[data-ra122-etat]').textContent.includes('motif interne')", timeout=10000 * f)
    attendues = [x for x in s.erreurs if '422' in x]       # refus attendu (motif interne exigé), dit à l'écran
    verifier(len(attendues) == 1, 'P122m : refus du motif absent : %s' % s.erreurs[:3])
    s.erreurs[:] = [x for x in s.erreurs if '422' not in x]
    affirmation.locator('textarea[name="motif"]').fill('Point admis à la réunion fictive avec MARTIN.')
    affirmation.locator('button', has_text='Retenir').click()
    p.wait_for_function("() => document.querySelector('[data-ra122-etat]').textContent.includes('jamais écrit')", timeout=10000 * f)
    p.wait_for_function("() => [...document.querySelectorAll('.ra122-statut')].some(n => n.textContent.includes('Conserver avec un motif interne'))", timeout=10000 * f)
    affirmation = p.locator('.ra122-obj', has_text='Affirmation catégorique sans pièce').first
    verifier(affirmation.locator('details.ra122-correction').evaluate('d => d.open'), 'P122m : volet de correction refermé après la décision')
    verifier(not affirmation.locator('textarea[name="texte"]').is_visible(), 'P122m : champ « Texte » visible pour « Conserver »')

    # ---------------------------------------------------------------- 4. modifier le total, appliquer dans Word
    total = p.locator('.ra122-obj', has_text='Total du décompte').first
    total.locator('summary', has_text='Proposer une correction').click()
    zone = total.locator('textarea[name="texte"]')
    verifier(zone.input_value() == 'Total : 3 500 €', 'P122m : texte proposé : %r' % zone.input_value())
    total.locator('button', has_text='Retenir').click()
    p.wait_for_selector('[data-ra122-pied]:not([hidden])', timeout=10000 * f)
    p.locator('.ra122').screenshot(path=str(Path(banc.sortie) / 'P122m-adverse.png'))
    s.propre('corrections retenues')
    with p.expect_navigation(timeout=20000 * f):
        p.click('[data-ra122-appliquer]')
    verifier('vue=scindee' in p.url and 'session=' in p.url, 'P122m : vue scindée non ouverte : %s' % p.url)
    p.wait_for_selector('[data-vs122-propositions] .vs122-proposee', timeout=15000 * f)
    prop = p.locator('[data-vs122-propositions] .vs122-proposee').first
    verifier('Total du décompte' in prop.inner_text(), 'P122m : proposition : %r' % prop.inner_text()[:200])
    verifier(hashlib.sha256((dossier / NOM).read_bytes()).hexdigest() == hashlib.sha256(original).hexdigest(), 'P122m : fichier modifié avant « Appliquer »')
    prop.locator('[data-vs122-decision="appliquer"]').click()
    p.wait_for_function("() => [...document.querySelectorAll('[data-vs122-document] ins.vs122-ins')].some(n => n.textContent.includes('3 500'))",
                        timeout=10000 * f)
    verifier('Point admis' not in p.inner_text('[data-vs122-document]'), 'P122m : le motif interne apparaît dans le document')
    verifier(hashlib.sha256((dossier / NOM).read_bytes()).hexdigest() == hashlib.sha256(original).hexdigest(), 'P122m : l’original a été modifié')
    s.propre('correction appliquée en révision')

    # ---------------------------------------------------------------- 5. 390 px et thème sombre
    s.aller('/documents/edit?' + urlencode({'vue': 'adverse', 'path': chemin, 'matter': 'DOS-001'}))
    p.wait_for_selector('[data-ra122-liste] .ra122-obj', timeout=20000 * f)
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122m : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122m-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300 * f)
    couleur = p.evaluate("() => getComputedStyle(document.querySelector('.ra122-objection')).color")
    fond = p.evaluate("() => getComputedStyle(document.querySelector('.ra122-obj')).backgroundColor")
    verifier(couleur != fond, 'P122m : objection illisible en thème sombre (%s sur %s)' % (couleur, fond))
    p.emulate_media(color_scheme='light')
    s.propre('P122m')


PARCOURS = (('P122m', 'Relire comme le confrère adverse : bouton dans l’aperçu, objections classées et filtrées, preuve et raisonnement adverse, motif '
                      'interne exigé, correction du décompte appliquée en révision dans la vue scindée, original intact, 390 px, sombre', p122m_adverse),)
