"""5.6.122 (lot RW2) : parcours P122b du banc ``scripts/parcours-navigateur.py`` — vue scindée « Rédiger à deux », sans serveur de documents.

Vrai navigateur, données fictives (DURAND, MARTIN, ZORVAL, DOS-001), aucun service réel ; le document Word est un fichier du stockage local
du banc (CGV aux consommateurs SANS formulaire de rétractation). Déroulé :
- ``/documents/edit?vue=scindee&path=…`` : instructions à gauche, document à droite ;
- « vérifie que le formulaire de rétractation est annexé et le cas échéant ajoute-le » : contrôle daté (texte consulté le 2026-12-13) et
  proposition du formulaire officiel ; aucune mission, aucun modèle ;
- « Appliquer » : le formulaire apparaît dans le document en texte inséré (révision) ; « Rejeter » sur une autre proposition ;
- « ajoute une clause de confidentialité renforcée » puis « Appliquer », puis « Annuler la dernière modification » : la clause disparaît ;
- « Enregistrer une nouvelle version » : nouveau fichier « … (révisé …).docx » à côté, l'original intact (octets identiques) ;
- « Exporter en Word » : un vrai fichier Word ;
- 390 px : colonnes empilées, aucun défilement horizontal.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122b-scinde.png, P122b-390.png.
"""
import hashlib
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN'
NOM = 'CGV fictives DURAND.docx'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122b_scinde(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    from agent import bibliotheque5639 as L, bibliotheque_droits56108 as BD
    f = _facteur()
    t = next(x for x in BD.FR56111 if x['id'] == 'fr_cgv_consommateurs')
    texte = L.plain_text(L.render(t, {k: '[%s]' % k for k, _l, _d in t['variables']}, {c[0]: c[2] for c in t['clauses']}))
    lignes = [x for x in texte.split('ANNEXE')[0].split('\n') if x.strip()]
    stockage = banc.base / 'donnees' / 'stockage' / DOSSIER.lstrip('/')
    original = L.build_docx([(x, 'normal') for x in lignes], notice=False)
    (stockage / NOM).write_bytes(original)
    missions = []
    p = s.page
    p.on('request', lambda r: missions.append(r) if r.url.endswith('/api440/m567/mission/create') else None)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/documents/edit?' + urlencode({'vue': 'scindee', 'path': DOSSIER + '/' + NOM}))
    p.wait_for_selector('[data-vs122-document] .vs122-p', timeout=15000 * f)
    verifier(p.locator('[data-vs122-document] .vs122-p').count() >= 10, 'document non affiché')
    verifier('Document ouvert' in p.inner_text('[data-vs122-etat]'), 'état : %r' % p.inner_text('[data-vs122-etat]'))
    s.propre('vue scindée ouverte')

    # ---------------------------------------------------------------- 1. contrôle et formulaire officiel
    p.fill('[data-vs122-demande] textarea', 'Vérifie que le formulaire de rétractation est bien annexé et le cas échéant ajoute-le')
    p.click('[data-vs122-envoyer]')
    p.wait_for_selector('[data-vs122-propositions] .vs122-proposee', timeout=10000 * f)
    reponse = p.inner_text('[data-vs122-reponse]')
    verifier('consulté le 2026-12-13' in reponse and 'Formulaire type' in reponse, 'réponse du contrôle : %r' % reponse[:400])
    contraste = p.evaluate("() => getComputedStyle(document.querySelector('[data-vs122-reponse] p:nth-child(2)')).color")
    verifier(contraste not in ('rgb(216, 231, 237)',) and sum(int(x) for x in contraste[4:-1].split(',')[:3]) < 450, 'résumé peu lisible : %s' % contraste)
    formulaire = p.locator('[data-vs122-propositions] .vs122-proposee', has_text='Rayez la mention inutile').first
    verifier(formulaire.count() == 1, 'proposition du formulaire officiel absente')
    formulaire.locator('[data-vs122-decision="appliquer"]').click()
    p.wait_for_function("() => [...document.querySelectorAll('[data-vs122-document] ins.vs122-ins')].some(n => n.textContent.includes('Rayez la mention inutile'))",
                        timeout=10000 * f)
    autres = p.locator('[data-vs122-propositions] .vs122-proposee')
    if autres.count():
        autres.first.locator('[data-vs122-decision="rejeter"]').click()
        p.wait_for_selector('[data-vs122-propositions] .vs122-rejetee', timeout=10000 * f)
    verifier(not missions, 'une mission a été créée')
    p.locator('.vs122').screenshot(path=str(Path(banc.sortie) / 'P122b-scinde.png'))

    # ---------------------------------------------------------------- 2. clause, puis annulation
    p.fill('[data-vs122-demande] textarea', 'ajoute une clause de confidentialité renforcée')
    p.click('[data-vs122-envoyer]')
    p.wait_for_selector('[data-vs122-propositions] .vs122-proposee', timeout=10000 * f)
    p.locator('[data-vs122-propositions] .vs122-proposee').first.locator('[data-vs122-decision="appliquer"]').click()
    p.wait_for_function("() => document.querySelector('[data-vs122-document]').textContent.includes('Confidentialité renforcée')", timeout=10000 * f)
    p.click('[data-vs122="annuler"]')
    p.wait_for_function("() => !document.querySelector('[data-vs122-document]').textContent.includes('Confidentialité renforcée')", timeout=10000 * f)
    verifier('Rayez la mention inutile' in p.inner_text('[data-vs122-document]'), 'l’annulation a retiré plus que la dernière modification')

    # ---------------------------------------------------------------- 3. nouvelle version, original intact, export Word
    p.click('[data-vs122="enregistrer"]')
    p.wait_for_function("() => document.querySelector('[data-vs122-etat]').textContent.includes('Nouvelle version enregistrée')", timeout=15000 * f)
    nouveaux = [x for x in stockage.iterdir() if x.name.startswith('CGV fictives DURAND (révisé ')]
    verifier(len(nouveaux) == 1, 'nouvelle version : %r' % [x.name for x in stockage.iterdir()])
    verifier(hashlib.sha256((stockage / NOM).read_bytes()).hexdigest() == hashlib.sha256(original).hexdigest(), 'l’original a été modifié')
    verifier(b'<w:ins ' in __import__('zipfile').ZipFile(nouveaux[0]).read('word/document.xml'), 'aucune révision dans la nouvelle version')
    lien = p.get_attribute('[data-vs122-export="docx"]', 'href')
    rep = p.request.get(lien if lien.startswith('http') else banc.origine + lien)
    verifier(rep.status == 200 and rep.body()[:2] == b'PK', 'export Word : %s' % rep.status)
    s.propre('vue scindée : version enregistrée')

    # ---------------------------------------------------------------- 4. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122b-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122b')


PARCOURS = (('P122b', 'Vue scindée « Rédiger à deux » sans serveur de documents : contrôle daté des CGV et formulaire officiel proposé, Appliquer en '
                      'révision, Rejeter, clause puis annulation, nouvelle version à côté de l’original intact, export Word, 390 px', p122b_scinde),)
