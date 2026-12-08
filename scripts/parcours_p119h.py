"""5.6.119 (lot C, C4) : parcours P119h du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Formulaire officiel « plat » du catalogue (cerfa-12948), dont le vierge est un PDF fictif SANS champs remplissables (cadres, ligne de
saisie, cases ; ``tests/faux_formulaire56119``), « téléchargé » (simulé) et confirmé avant l'ouverture du navigateur. Attendu :
1. Formulaires officiels : « Repérer les zones à remplir » ; l'écran des zones montre l'aperçu (PDF.js embarqué) et six zones superposées ;
   la zone « Nom du client » est déplacée à la souris (ses coordonnées changent dans le tableau), la case « Association » n'est pas gardée ;
   « Valider ces zones » : « 5 zone(s) validée(s) pour ce millésime » ;
2. retour aux formulaires : « Ajuster les zones » et « Remplir depuis le dossier » (DOS-001) : PDF rempli par surimpression déposé dans le
   dossier, nom du client écrit, vierge inchangé ;
3. captures 1920 × 1080 et 390 px, sans défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
import hashlib
from pathlib import Path
import sys

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
FID = 'cerfa-12948'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def p119h_formulaire_zones(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_formulaire56119 as F
    from agent import formulaires5683 as forms
    p = s.page
    sortie = Path(banc.sortie)
    vierge = F.pdf_plat()
    with banc.desk() as d:
        forms.fetch(d, FID, lambda url, limit=0: vierge)
        forms.confirm_version(d, FID, 'cabinet')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()

    # ------------------------------------------------------------------ 1. repérage, ajustement sur l'aperçu, validation
    s.aller('/formulaires')
    lien = p.locator('a.f119-lien[href*="zones=%s"]' % FID)
    verifier(lien.count() == 1 and 'Repérer les zones à remplir' in lien.inner_text(), 'lien « Repérer les zones à remplir » absent')
    with p.expect_navigation():
        lien.click()
    H._nav().attendre_calme(p)
    p.wait_for_selector('#f119-apercu[data-f119-pret="1"]', timeout=30000 * H._nav()._facteur_delai())
    verifier(p.locator('[data-f119-calque]').count() == 6, 'zones superposées : %d au lieu de 6' % p.locator('[data-f119-calque]').count())
    verifier(p.locator('#f119-apercu canvas').count() == 1, 'aperçu du formulaire absent')
    texte = p.inner_text('#f119-zones')
    for morceau in ('Zones du formulaire', 'ajustez-les sur l’aperçu', '6 zone(s)', 'Valider ces zones'):
        verifier(morceau in texte, '« %s » absent : %r' % (morceau, texte[:800]))
    x0 = float(p.input_value('[data-f119-zone="z1"] input[name="x0"]'))
    boite = p.locator('[data-f119-calque="z1"]').bounding_box()
    p.mouse.move(boite['x'] + 10, boite['y'] + boite['height'] / 2)
    p.mouse.down()
    p.mouse.move(boite['x'] + 40, boite['y'] + boite['height'] / 2, steps=6)
    p.mouse.up()
    apres = float(p.input_value('[data-f119-zone="z1"] input[name="x0"]'))
    verifier(apres > x0 + 5, 'la zone déplacée à la souris n’a pas changé de place (%s → %s)' % (x0, apres))
    p.uncheck('[data-f119-zone="z5"] input[name="garder"]')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (zones, 1920 × 1080)')
    p.locator('#f119-zones').screenshot(path=str(sortie / 'P119h-zones-1920.png'))
    with p.expect_response(lambda r: '/m5683/formulaire/zones' in r.url and r.request.method == 'POST') as rep:
        p.click('#f119-form button[type=submit]')
    verifier(rep.value.ok, 'validation refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
    p.wait_for_function('() => (document.querySelector("#f119-form .m5-status") || {}).textContent.includes("pour ce millésime")', timeout=15000)
    verifier('5 zone(s) validée(s) pour ce millésime' in p.inner_text('#f119-form .m5-status'), 'message de validation inattendu')
    with banc.desk() as d:
        gardees = forms.zones_validees(d, vierge)
    verifier(len(gardees) == 5 and gardees[0]['rect'][0] > x0 + 5, 'zones gardées inattendues : %r' % gardees[:2])
    s.propre('Zones repérées, ajustées sur l’aperçu et validées (1920 × 1080)')

    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/formulaires?zones=' + FID)
    p.wait_for_selector('#f119-apercu[data-f119-pret="1"]', timeout=30000 * H._nav()._facteur_delai())
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (zones, 390 px)')
    verifier('Zones validées pour ce millésime' in p.inner_text('#f119-etat'), 'état « Zones validées » absent')
    p.screenshot(path=str(sortie / 'P119h-zones-390.png'))
    s.propre('Écran des zones à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})

    # ------------------------------------------------------------------ 2. remplissage par surimpression depuis le dossier
    s.aller('/formulaires')
    carte = p.locator('li.o83-form', has=p.locator('a.f119-lien[href*="zones=%s"]' % FID))
    verifier('Ajuster les zones' in carte.inner_text(), '« Ajuster les zones » absent après la validation')
    formulaire = carte.locator('form[data-api="m5683/formulaire/generer"]')
    formulaire.locator('select[name="matter"]').select_option('DOS-001')
    with p.expect_response(lambda r: '/m5683/formulaire/generer' in r.url and r.request.method == 'POST') as rep:
        formulaire.locator('button[type=submit]', has_text='Remplir depuis le dossier').click()
    verifier(rep.value.ok, 'remplissage refusé (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
    res = rep.value.json()
    verifier(res.get('format') == 'zones' and res.get('ecrits', 0) >= 1, 'remplissage inattendu : %r' % res)
    depose = banc.cloud / str(res['path']).lstrip('/')
    verifier(depose.is_file(), 'PDF rempli absent du dossier : %s' % res['path'])
    from agent._vendor.pypdf import PdfReader
    import io
    verifier('DURAND' in PdfReader(io.BytesIO(depose.read_bytes())).pages[0].extract_text(), 'nom du client absent du PDF rempli')
    with banc.desk() as d:
        verifier(hashlib.sha256(forms.blank(d, FID)[1]).hexdigest() == hashlib.sha256(vierge).hexdigest(), 'le vierge a été modifié')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (formulaires, 1920 × 1080)')
    carte.screenshot(path=str(sortie / 'P119h-remplissage-1920.png'))
    s.propre('Formulaire rempli par surimpression et déposé dans le dossier (1920 × 1080)')


PARCOURS = (('P119h', 'Formulaire PDF sans champs : zones repérées, déplacées sur l’aperçu, validées pour le millésime, puis remplissage par '
                      'surimpression depuis le dossier (1920, 390 px)', p119h_formulaire_zones),)
