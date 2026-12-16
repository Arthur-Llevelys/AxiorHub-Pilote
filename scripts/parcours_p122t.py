"""5.6.122 (lot HV, HV9) : parcours P122t du banc ``scripts/parcours-navigateur.py`` — « Vérification du raisonnement juridique ».

Vrai navigateur, données fictives (ZORVAL, MARTIN, DOS-001 ; décision n° 19-23.456 rédigée pour l'essai), aucun service réel, aucun modèle.
Déroulé :
- les conclusions fictives citent « le retard caractérise la faute » en l'attribuant à la Cour ; la décision, déposée au dossier, ne le dit
  que dans le moyen d'un pourvoi qu'elle rejette ;
- « Relire comme le confrère adverse » : objection critique « La décision citée écarte la thèse que l'acte lui prête » ; trois lignes
  distinctes : Présence (passage retrouvé), Portée (thèse écartée), Sources contraires (non examinées) ; la décision à prendre remonte ;
- « J'ai examiné les sources contraires » avec une note : la troisième ligne change, les deux premières non ;
- 390 px : aucun défilement horizontal ; thème sombre lisible.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122t-raisonnement.png, P122t-390.png.
"""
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


def p122t_raisonnement(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import test_v56122_hv1 as T
    import test_v56122_hv9 as T9
    from agent import bibliotheque5639 as L
    from agent.index import DocumentIndex
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    (dossier / NOM).write_bytes(L.build_docx([(x, 'normal') for x in T.LIGNES], notice=False))
    chemin = '/Dossiers/%s/%s' % (dossier.name, NOM)
    with banc.desk() as d:   # la décision déposée au dossier, telle que l'indexation l'a lue
        i = DocumentIndex(d.c['state_dir'])
        i.db.execute('INSERT OR REPLACE INTO docs(matter,path,etag,modified,text,error) VALUES(?,?,?,?,?,?)',
                     ('DOS-001', '/Dossiers/%s/Arrêt fictif 19-23.456.pdf' % dossier.name, 'e1', '', T9.REJET, ''))
        i.db.commit()
        i.db.close()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()

    s.aller('/documents/edit?' + urlencode({'vue': 'adverse', 'path': chemin, 'matter': 'DOS-001'}))
    p.wait_for_selector('[data-ra122-liste] .ra122-hv9', timeout=20000 * f)
    obj = p.locator('.ra122-obj', has=p.locator('.ra122-hv9')).first
    texte = obj.inner_text()
    for attendu in ('Critique', 'La décision citée écarte la thèse que l’acte lui prête', 'Passage retrouvé dans la décision',
                    'Thèse écartée par la juridiction', 'Sources contraires non examinées'):
        verifier(attendu in texte, 'P122t : « %s » absent : %s' % (attendu, texte[:400]))
    lignes = obj.locator('.ra122-hv9 dt').all_inner_texts()
    verifier(lignes == ['Présence', 'Portée', 'Sources contraires'], 'P122t : trois contrôles distincts attendus : %s' % lignes)
    verifier('Ne prêter à la juridiction' in p.inner_text('[data-ra122-decisions]'), 'P122t : la décision à prendre n’est pas présentée')
    obj.locator('summary', has_text='Voir la preuve').click()
    verifier('selon le moyen' in obj.inner_text(), 'P122t : passage de la décision non montré')
    obj.screenshot(path=str(Path(banc.sortie) / 'P122t-raisonnement.png'))
    s.propre('contresens détecté')

    obj.locator('summary', has_text='J’ai examiné les sources contraires').click()
    obj.locator('textarea[name="note"]').fill('Recherche fictive du 15 décembre 2026 : aucune décision contraire.')
    obj.locator('button', has_text='Déclarer examinées').click()
    p.wait_for_function("() => [...document.querySelectorAll('.ra122-hv9')].some(n => n.textContent.includes('examinées par l’avocat'))", timeout=10000 * f)
    obj = p.locator('.ra122-obj', has=p.locator('.ra122-hv9')).first
    texte = obj.inner_text()
    verifier('Thèse écartée par la juridiction' in texte and 'Recherche fictive' in texte, 'P122t : déclaration non affichée : %s' % texte[:300])
    s.propre('sources contraires déclarées')

    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122t : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122t-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300 * f)
    couleur = p.evaluate("() => getComputedStyle(document.querySelector('.ra122-hv9 dt')).color")
    fond = p.evaluate("() => getComputedStyle(document.querySelector('.ra122-obj')).backgroundColor")
    verifier(couleur != fond, 'P122t : contrôles illisibles en thème sombre (%s sur %s)' % (couleur, fond))
    p.emulate_media(color_scheme='light')
    s.propre('P122t')


PARCOURS = (('P122t', 'Vérification du raisonnement : jurisprudence citée à contresens (thèse écartée par la décision déposée au dossier), présence, '
                      'portée et sources contraires distinctes, déclaration de l’avocat, 390 px, sombre', p122t_raisonnement),)
