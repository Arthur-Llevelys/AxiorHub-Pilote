"""5.6.122 (CJ6, R29) : parcours P122k du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Dossier › Fichiers › Par répertoire, volet d'aperçu :
1. une pièce choisie : « Pièce 1 sur 3 » (le sous-dossier n'est pas compté), « Pièce précédente » inactive ; « Pièce suivante » passe à la
   deuxième pièce dans l'ordre affiché, la liste et son tri restent en place ; une pièce sans aperçu ne bloque pas la suivante ;
2. « Ajouter au bordereau » : numéro proposé, intitulé tiré du nom ; la pièce entre au registre des pièces du dossier (cote du cabinet),
   rien n'est communiqué ;
3. 390 px sans défilement horizontal ; thème sombre ; captures.
"""
from pathlib import Path

import parcours_delai

DOSSIER = 'Dossiers/DOS-001 - DURAND c. MARTIN'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _delai(ms):
    return int(ms * parcours_delai.facteur())


def _preparer(banc):
    racine = Path(banc.cloud) / DOSSIER
    (racine / 'Pièces').mkdir(parents=True, exist_ok=True)
    for nom, contenu in (('Assignation DURAND.pdf', b'%PDF-1.4 assignation fictive'), ('Bail KERVILAC.pdf', b'%PDF-1.4 bail fictif'),
                         ('Note ZORVAL.txt', 'Note fictive du dossier DOS-001.'.encode())):
        f = racine / nom
        if not f.exists():
            f.write_bytes(contenu)
    return racine


def _attendre(p):
    p.wait_for_selector('.x117.x117-pret .x117-ligne', timeout=_delai(20000))
    p.wait_for_function('() => { const e = document.querySelector(".x117-etat"); return e && e.textContent && !/^(Chargement|En cours)/.test(e.textContent); }',
                        timeout=_delai(20000))


def p122k_pieces(banc, s):
    _preparer(banc)
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    s.connecter()
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.aller('/dossier?id=DOS-001&vue=fichiers')
    _attendre(p)

    # ------------------------------------------------------------------ 1. naviguer dans les pièces
    p.locator('.x117-ligne:has-text("Assignation DURAND.pdf")').first.click()
    p.locator('.x117-barre button', has_text='Volet d’aperçu').first.click()
    p.wait_for_selector('.x117-apercu .x122-nav-pieces', timeout=_delai(5000))
    rang = p.locator('.x122-rang').inner_text()
    verifier(rang == 'Pièce 1 sur 3', 'rang inattendu : %r' % rang)
    verifier(p.locator('[data-x122-precedente]').is_disabled(), '« Pièce précédente » active sur la première pièce')
    ordre = [p.locator('.x117-table tbody .x117-ligne').nth(i).get_attribute('data-chemin') for i in range(p.locator('.x117-table tbody .x117-ligne').count())]
    p.locator('[data-x122-suivante]').click()
    p.wait_for_function("() => (document.querySelector('.x117-apercu-titre') || {}).textContent === 'Bail KERVILAC.pdf'", timeout=_delai(5000))
    verifier(p.locator('.x122-rang').inner_text() == 'Pièce 2 sur 3', 'rang non mis à jour après « Pièce suivante »')
    apres = [p.locator('.x117-table tbody .x117-ligne').nth(i).get_attribute('data-chemin') for i in range(p.locator('.x117-table tbody .x117-ligne').count())]
    verifier(ordre == apres, 'la liste ou son tri ont changé pendant la navigation')
    p.locator('[data-x122-suivante]').click()
    p.wait_for_function("() => (document.querySelector('.x117-apercu-titre') || {}).textContent === 'Note ZORVAL.txt'", timeout=_delai(5000))
    verifier(p.locator('[data-x122-suivante]').is_disabled(), '« Pièce suivante » active sur la dernière pièce')
    s.capture(sortie / 'P122k-navigation-1440.png')
    s.propre('Volet d’aperçu : pièce précédente et suivante')

    # ------------------------------------------------------------------ 2. ajouter au bordereau
    p.locator('[data-x122-precedente]').click()
    p.wait_for_function("() => (document.querySelector('.x117-apercu-titre') || {}).textContent === 'Bail KERVILAC.pdf'", timeout=_delai(5000))
    p.locator('[data-x122-bordereau]').click()
    p.wait_for_selector('dialog.x117-dlg input[name="numero"]', timeout=_delai(5000))
    verifier(p.locator('dialog.x117-dlg input[name="titre"]').input_value() == 'Bail KERVILAC', 'intitulé non tiré du nom du fichier')
    with p.expect_response(lambda r: '/contentieux/pieces/ajouter' in r.url, timeout=_delai(15000)) as rep:
        p.locator('dialog.x117-dlg button', has_text='Ajouter').click()
    verifier(rep.value.ok, 'ajout au bordereau refusé : %s' % rep.value.text()[:300])
    p.wait_for_function("() => (document.querySelector('.x117-etat') || {}).textContent.includes('ajoutée au bordereau')", timeout=_delai(5000))
    with banc.desk() as d:
        lignes = d.db.execute("SELECT numero, titre, cote FROM contentieux_exhibits5689 WHERE matter='DOS-001' AND statut='actif'").fetchall()
    verifier([tuple(x) for x in lignes] == [('1', 'Bail KERVILAC', 'cabinet')], 'registre des pièces inattendu : %r' % [tuple(x) for x in lignes])
    s.capture(sortie / 'P122k-bordereau-1440.png')
    s.propre('« Ajouter au bordereau » depuis l’aperçu')

    # ------------------------------------------------------------------ 3. 390 px et sombre
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (volet d’aperçu)')
    s.capture(sortie / 'P122k-390.png')
    p.emulate_media(color_scheme='dark')
    p.set_viewport_size({'width': 1440, 'height': 950})
    p.wait_for_timeout(200)
    s.capture(sortie / 'P122k-sombre.png')
    p.emulate_media(color_scheme='light')
    s.propre('Pièces : 390 px et sombre')


PARCOURS = (('P122k', 'Volet d’aperçu : pièce précédente et suivante dans l’ordre affiché, liste conservée ; « Ajouter au bordereau » '
             '(registre des pièces) ; 390 px, sombre', p122k_pieces),)
