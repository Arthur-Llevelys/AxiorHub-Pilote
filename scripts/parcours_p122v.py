"""5.6.122 (lot HV, HV11) : parcours P122v du banc ``scripts/parcours-navigateur.py`` — « Mémoire des négociations ».

Vrai navigateur, contrat FICTIF (ZORVAL / KERVILAC, DOS-001), aucun service réel, aucun modèle. Déroulé :
- page « Mémoire des négociations » du contrat revenu : noter un refus (renonciation à tout plafond de responsabilité) ;
- choisir la version envoyée comme référence, « Examiner ce document » : le refus réapparu dans une annexe vient en tête (critique), la clause
  de paiement restée identique est signalée parce que la définition du « Prix » a changé ; le résumé dit que ces points ne sont PAS réglés ;
- 390 px : aucun défilement horizontal ; thème sombre lisible.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122v-retour.png, P122v-390.png.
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


def p122v_negociation(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import test_v56122_hv11 as T
    from agent.index import DocumentIndex
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    envoye, revenu = 'Contrat fictif ZORVAL v3.docx', 'Contrat fictif ZORVAL v3 - retour KERVILAC.docx'
    lignes = list(T.V3)
    lignes[2] = '« Prix » désigne la somme forfaitaire de 120 000 € hors taxes, déduction faite des remises consenties.'
    (dossier / envoye).write_bytes(T.docx(T.V3))
    (dossier / revenu).write_bytes(T.docx(lignes + ['Annexe 4 — Stipulations complémentaires', T.REFUS]))
    with banc.desk() as d:   # les deux documents tels que l'indexation du dossier les connaît
        i = DocumentIndex(d.c['state_dir'])
        for nom in (envoye, revenu):
            i.db.execute('INSERT OR REPLACE INTO docs(matter,path,etag,modified,text,error) VALUES(?,?,?,?,?,?)',
                         ('DOS-001', '/Dossiers/%s/%s' % (dossier.name, nom), 'e-' + nom[-8:], '', 'contrat fictif', ''))
        i.db.commit()
        i.db.close()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/documents/edit?' + urlencode({'vue': 'negociation', 'path': '/Dossiers/%s/%s' % (dossier.name, revenu), 'matter': 'DOS-001'}))
    p.wait_for_selector('[data-ng122-positions] li', timeout=15000 * f)

    p.locator('.ng122-ajout summary').click()
    form = p.locator('[data-ng122-noter]')
    form.locator('select[name="nature"]').select_option('refus')
    form.locator('input[name="sujet"]').fill('Plafond de responsabilité')
    form.locator('textarea[name="texte"]').fill(T.REFUS)
    form.locator('button[type="submit"]').click()
    p.wait_for_function("() => document.querySelector('[data-ng122-positions]').textContent.includes('Plafond de responsabilité')", timeout=10000 * f)
    s.propre('refus noté')

    examen = p.locator('[data-ng122-examiner]')
    examen.locator('select[name="reference"]').select_option(label=envoye)
    examen.locator('button[type="submit"]').click()
    p.wait_for_selector('[data-ng122-resultat] .ra122-obj', timeout=15000 * f)
    resultat = p.inner_text('[data-ng122-resultat]')
    verifier('ne sont pas réglés' in resultat, 'P122v : le résumé ne dit pas que les points restent à régler : %s' % resultat[:200])
    premier = p.locator('[data-ng122-resultat] .ra122-obj').first
    verifier('Un refus déjà opposé réapparaît' in premier.inner_text() and 'ra122-critique' in premier.get_attribute('class'),
             'P122v : le refus réapparu n’est pas en tête : %s' % premier.inner_text()[:200])
    verifier('Dans une annexe' in premier.inner_text(), 'P122v : la place du refus (annexe) n’est pas dite')
    verifier('Clause inchangée, mais définition modifiée' in resultat and 'payable à trente jours' in resultat,
             'P122v : la clause identique dont la définition a changé n’est pas signalée')
    p.locator('.ng122').screenshot(path=str(Path(banc.sortie) / 'P122v-retour.png'))
    s.propre('contrat revenu examiné')

    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122v : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122v-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300 * f)
    couleur = p.evaluate("() => getComputedStyle(document.querySelector('.ra122-objection')).color")
    fond = p.evaluate("() => getComputedStyle(document.querySelector('.ra122-obj')).backgroundColor")
    verifier(couleur != fond, 'P122v : constat illisible en thème sombre (%s sur %s)' % (couleur, fond))
    p.emulate_media(color_scheme='light')
    s.propre('P122v')


PARCOURS = (('P122v', 'Mémoire des négociations : refus noté, contrat revenu comparé à la version envoyée, refus réapparu en annexe en tête, '
                      'clause identique à définition modifiée, résumé « pas réglés », 390 px, sombre', p122v_negociation),)
