"""5.6.122 (lot HV, HV8) : parcours P122s du banc ``scripts/parcours-navigateur.py`` — « Recommandation stratégique ».

Vrai navigateur, données fictives (ZORVAL, MARTIN, DOS-001, example.test), fausse messagerie (APPEND), aucun service réel, aucun modèle.
Déroulé :
- Synthèse du dossier : carte « Objectif et mandat » (objectif, limite, instruction qui fait foi) enregistrée, puis « Renseigné » ;
- « Relire comme le confrère adverse » : au plus trois décisions, la plus lourde de conséquence en tête, rappel de l'objectif et de
  l'instruction (la limite n'y est jamais écrite) ; « Voir les passages » ne montre que les objections de la décision ;
- « Préparer la demande au client » : brouillon écrit avec le contexte du dossier, déposé dans les brouillons (un seul), rien d'envoyé ;
  la décision disparaît ;
- 390 px : aucun défilement horizontal ; thème sombre lisible.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122s-decisions.png, P122s-390.png.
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


def p122s_strategie(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import test_v56122_hv1 as T
    from agent import bibliotheque5639 as L
    from parcours_p106r import preparer, restaurer
    f = _facteur()
    serveur = preparer(banc)
    try:
        dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
        (dossier / NOM).write_bytes(L.build_docx([(x, 'normal') for x in T.LIGNES], notice=False))
        chemin = '/Dossiers/%s/%s' % (dossier.name, NOM)
        with banc.desk() as d:   # le dossier enregistré par l'ancien chemin entre au registre unique (migration ordinaire)
            from agent import dossiers5697 as D
            from agent.common import load_matters
            if not D.resoudre(d, 'DOS-001'):
                D.importer_un(d, next(m for m in load_matters(d.c) if m.get('id') == 'DOS-001'))
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()

        # ---------------------------------------------------------------- 1. objectif et mandat dans la Synthèse
        s.aller('/dossier?' + urlencode({'id': 'DOS-001'}))
        carte = p.locator('[data-hv8-cadre]')
        verifier(carte.count() == 1, 'P122s : carte « Objectif et mandat » absente de la Synthèse')
        if not carte.evaluate('d => d.open'):
            carte.locator('summary').click()
        carte.locator('textarea[name="objectif"]').fill('Obtenir le paiement intégral des factures ZORVAL')
        carte.locator('textarea[name="limite"]').fill('Ne pas descendre sous 3 000 €')
        carte.locator('textarea[name="instruction"]').fill('Courriel de ZORVAL du 2 décembre 2026')
        with p.expect_navigation(timeout=15000 * f):
            carte.locator('button[type="submit"]').click()
        carte = p.locator('[data-hv8-cadre]')
        verifier('Renseigné' in carte.locator('summary').inner_text(), 'P122s : carte non renseignée après l’enregistrement')
        verifier(carte.locator('textarea[name="limite"]').input_value() == 'Ne pas descendre sous 3 000 €', 'P122s : limite non relue')
        s.propre('objectif et mandat')

        # ---------------------------------------------------------------- 2. décisions en tête de la relecture
        s.aller('/documents/edit?' + urlencode({'vue': 'adverse', 'path': chemin, 'matter': 'DOS-001'}))
        p.wait_for_selector('[data-ra122-decisions] .ra122-dec', timeout=20000 * f)
        decs = p.locator('[data-ra122-decisions] .ra122-dec')
        verifier(1 <= decs.count() <= 3, 'P122s : %d décisions' % decs.count())
        verifier('ra122-critique' in decs.first.get_attribute('class'), 'P122s : la décision la plus lourde n’est pas en tête')
        panneau = p.inner_text('[data-ra122-decisions]')
        for attendu in ('Décisions à prendre', 'Obtenir le paiement intégral', 'Courriel de ZORVAL', 'Objection la plus sérieuse',
                        'Ce qui pourrait faire changer cette proposition'):
            verifier(attendu in panneau, 'P122s : « %s » absent du panneau : %s' % (attendu, panneau[:300]))
        verifier('3 000' not in panneau.split('Objection la plus sérieuse')[0], 'P122s : la limite du client est affichée dans la relecture')
        p.locator('[data-ra122-decisions]').screenshot(path=str(Path(banc.sortie) / 'P122s-decisions.png'))
        s.propre('décisions affichées')

        # « Voir les passages » : seules les objections de la décision restent visibles
        nombre = int(decs.first.locator('.ra122-tete span').nth(1).inner_text().split()[0])
        decs.first.locator('button', has_text='Voir les passages').click()
        visibles = p.eval_on_selector_all('[data-ra122-liste] .ra122-obj', 'ns => ns.filter(n => !n.hidden).length')
        verifier(visibles == nombre, 'P122s : %d objection(s) visibles pour %d passage(s)' % (visibles, nombre))
        p.locator('[data-ra122-filtres] button', has_text='Tous').click()

        # ---------------------------------------------------------------- 3. demande de pièce → brouillon, rien d'envoyé
        demande = p.locator('[data-ra122-decisions] .ra122-dec', has=p.locator('button', has_text='Préparer la demande au client'))
        verifier(demande.count() == 1, 'P122s : aucune décision ne propose de demander une pièce au client')
        recommandation = demande.locator('.ra122-recommandation').inner_text()
        demande.locator('button', has_text='Préparer la demande au client').click()
        p.wait_for_selector('.ra122-demande textarea[name="corps"]', timeout=10000 * f)
        corps = p.locator('.ra122-demande textarea[name="corps"]').input_value()
        verifier(NOM in corps and 'justificatif' in corps, 'P122s : contexte absent du brouillon : %r' % corps[:200])
        verifier('3 000 € ' not in corps and 'descendre' not in corps, 'P122s : la limite figure dans le brouillon')
        if not p.locator('.ra122-demande input[name="a"]').input_value():
            p.locator('.ra122-demande input[name="a"]').fill('zorval@example.test')
        avant = len(serveur.boites['Drafts']['uids'])
        p.locator('.ra122-demande button', has_text='Déposer dans mes brouillons').click()
        p.wait_for_function("() => document.querySelector('[data-ra122-etat]').textContent.includes('Rien n’a été envoyé')", timeout=15000 * f)
        verifier(len(serveur.boites['Drafts']['uids']) == avant + 1, 'P122s : un seul brouillon attendu')
        brut = list(serveur.boites['Drafts']['uids'].values())[-1][1].decode('utf-8', 'replace')
        verifier('strategie56122' in brut, 'P122s : origine du brouillon absente')
        p.wait_for_function("t => ![...document.querySelectorAll('[data-ra122-decisions] .ra122-recommandation')].some(n => n.textContent === t)",
                            arg=recommandation, timeout=10000 * f)
        s.propre('demande de pièce déposée')

        # ---------------------------------------------------------------- 4. 390 px et thème sombre
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400 * f)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122s : défilement horizontal à 390 px')
        p.screenshot(path=str(Path(banc.sortie) / 'P122s-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.emulate_media(color_scheme='dark')
        p.wait_for_timeout(300 * f)
        couleur = p.evaluate("() => getComputedStyle(document.querySelector('.ra122-recommandation')).color")
        fond = p.evaluate("() => getComputedStyle(document.querySelector('.ra122-decisions')).backgroundColor")
        verifier(couleur != fond, 'P122s : recommandation illisible en thème sombre (%s sur %s)' % (couleur, fond))
        p.emulate_media(color_scheme='light')
        s.propre('P122s')
    finally:
        restaurer(banc)


PARCOURS = (('P122s', 'Recommandation stratégique : objectif et mandat dans la Synthèse, au plus trois décisions triées par conséquence en tête de la '
                      'relecture adverse, passages de la décision, demande de pièce déposée en brouillon (rien d’envoyé), 390 px, sombre', p122s_strategie),)
