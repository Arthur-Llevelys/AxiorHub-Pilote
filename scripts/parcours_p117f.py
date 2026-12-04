"""5.6.117 (lot F) : parcours P117fa et P117fb du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Stockage du banc : dossier local (``dav.LocalFolder``) ; trois pièces fictives dans DOS-001 et un sous-dossier « Pièces ».
- P117fa — Dossier › Fichiers : « Par répertoire » ouvert par défaut et en premier ; l'explorateur remplace le tableau ; cases à cocher
  (compte annoncé), Maj+clic ; Ctrl+C dans le dossier, Entrée sur « Pièces », Ctrl+V : copie présente ; Ctrl+Z : copie remise à la corbeille ;
  clic droit : menu des actions ; Suppr : confirmation qui liste, puis corbeille ; « Corbeille de ce dossier » ; « Restaurer » ; signature
  absente sur le banc : message clair ; captures clair, sombre et 390 px (sans défilement horizontal).
- P117fb — page « Explorateur de fichiers » : premier onglet de la famille Dossiers ; arborescence chargée par niveau ; barre d'adresse ;
  Précédent ; Grandes icônes ; repère « Dossier AxiorHub » et « Ouvrir la fiche du dossier » ; corbeille : suppression définitive avec deux
  validations (liste, puis le mot SUPPRIMER) ; 390 px : arborescence repliée dans « Dossiers », aucun défilement horizontal ; captures.
"""
from pathlib import Path
import re

DOSSIER = 'Dossiers/DOS-001 - DURAND c. MARTIN'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _preparer(banc):
    racine = Path(banc.cloud) / DOSSIER
    (racine / 'Pièces').mkdir(parents=True, exist_ok=True)
    for nom, contenu in (('Assignation DURAND.pdf', b'%PDF-1.4 assignation fictive'), ('Bail KERVILAC.pdf', b'%PDF-1.4 bail fictif'),
                         ('Note ZORVAL.txt', 'Note fictive du dossier DOS-001.'.encode())):
        f = racine / nom
        if not f.exists():
            f.write_bytes(contenu)
    return racine


def _capture(banc, s, nom):
    chemin = Path(banc.sortie) / nom
    s.capture(chemin)
    return chemin


def _attendre(p):
    p.wait_for_selector('.x117.x117-pret .x117-ligne', timeout=20000)
    p.wait_for_function('() => { const e = document.querySelector(".x117-etat"); return e && e.textContent && !/^(Chargement|En cours)/.test(e.textContent); }', timeout=20000)


def _etat(p):
    return p.locator('.x117-etat').inner_text().strip()


def p117fa_dossier(banc, s):
    racine = _preparer(banc)
    p = s.page
    s.connecter()
    p.set_viewport_size({'width': 1440, 'height': 900})
    s.aller('/dossier?id=DOS-001&vue=fichiers')
    onglets = p.locator('.d98-sousonglets [role="tab"]')
    verifier([onglets.nth(i).inner_text().strip() for i in range(onglets.count())][:2] == ['Par répertoire', 'Par type'], 'sous-onglets dans le mauvais ordre')
    verifier(p.locator('#d98-sous-repertoire[aria-selected="true"]').count() == 1, '« Par répertoire » n’est pas la vue par défaut')
    _attendre(p)
    verifier(p.locator('[data-x117-repli]').is_hidden(), 'le tableau du serveur reste affiché sous l’explorateur')
    texte = p.locator('#d98-fichiers-panneau').inner_text()
    verifier('utilisez Nextcloud' not in texte and 'Lecture seule' not in texte, 'mention « Lecture seule… Nextcloud » encore affichée')
    for libelle in ('Ouvrir', 'Nouveau', 'Renommer', 'Copier', 'Couper', 'Coller', 'Déplacer vers…', 'Supprimer', 'Annuler', 'Compresser en .zip',
                    'Convertir', 'Partager par lien', 'Signer électroniquement'):
        verifier(p.locator('.x117-barre button', has_text=libelle).count() >= 1, 'bouton « %s » absent de la barre' % libelle)
    lignes = p.locator('.x117-table tbody .x117-ligne')
    verifier(lignes.count() == 4, 'quatre éléments attendus dans le répertoire : %d' % lignes.count())
    # cases à cocher et Maj+clic
    p.locator('.x117-ligne:has-text("Assignation DURAND.pdf") [data-x117-case]').check()
    verifier('1 élément sélectionné' in p.locator('.x117-compte').inner_text(), 'nombre d’éléments sélectionnés non annoncé')
    p.locator('.x117-ligne:has-text("Note ZORVAL.txt") .x117-col-taille').click(modifiers=['Shift'])
    verifier('3 éléments sélectionnés' in p.locator('.x117-compte').inner_text(), 'Maj+clic ne sélectionne pas la plage : %s' % p.locator('.x117-compte').inner_text())
    verifier(p.locator('.x117-barre [data-x117="signer"]').is_disabled(), 'signature active avec un fichier texte sélectionné')
    # copier, ouvrir le sous-dossier au clavier, coller, annuler
    p.locator('.x117-ligne:has-text("Bail KERVILAC.pdf") .x117-col-type').click()
    verifier(p.locator('.x117-barre [data-x117="signer"]').is_enabled(), 'signature inactive pour un PDF seul')
    p.keyboard.press('Control+c')
    verifier('copié' in _etat(p), 'Ctrl+C sans effet : %s' % _etat(p))
    p.locator('.x117-ligne:has-text("Pièces") .x117-col-type').click()
    p.keyboard.press('Enter')
    p.wait_for_function('() => document.querySelector(".x117-miette-courante") && document.querySelector(".x117-miette-courante").textContent === "Pièces"', timeout=15000)
    p.keyboard.press('Control+v')
    p.wait_for_selector('.x117-ligne:has-text("Bail KERVILAC.pdf")', timeout=15000)
    verifier((racine / 'Pièces' / 'Bail KERVILAC.pdf').read_bytes() == b'%PDF-1.4 bail fictif', 'la copie n’est pas dans « Pièces »')
    verifier((racine / 'Bail KERVILAC.pdf').exists(), 'Ctrl+V a déplacé l’original au lieu de le copier')
    p.keyboard.press('Control+z')
    p.wait_for_function('() => /Annulé/.test(document.querySelector(".x117-etat").textContent)', timeout=15000)
    verifier(not (racine / 'Pièces' / 'Bail KERVILAC.pdf').exists(), 'Ctrl+Z n’a pas retiré la copie')
    verifier((racine / 'Pièces' / '.axiorhub-corbeille').is_dir(), 'la copie annulée n’est pas dans la corbeille du dossier')
    # retour au parent (Retour arrière), menu clic droit, suppression vers la corbeille
    p.locator('[data-x117="parent"]').click()
    p.wait_for_selector('.x117-ligne:has-text("Note ZORVAL.txt")', timeout=15000)
    p.locator('.x117-ligne:has-text("Note ZORVAL.txt") .x117-col-type').click(button='right')
    menu = p.locator('.x117-menu')
    verifier(menu.is_visible() and menu.locator('[data-x117="supprimer"]').count() == 1, 'menu du clic droit absent ou incomplet')
    s.capture(Path(banc.sortie) / 'P117fa-menu-clic-droit.png')
    p.keyboard.press('Escape')
    verifier(menu.is_hidden(), 'Échap ne ferme pas le menu')
    p.locator('.x117-ligne:has-text("Note ZORVAL.txt")').focus()
    p.keyboard.press('Delete')
    dlg = p.locator('dialog.x117-dlg[open]')
    verifier(dlg.count() == 1 and 'Note ZORVAL.txt' in dlg.inner_text(), 'la confirmation ne liste pas l’élément à mettre à la corbeille')
    dlg.locator('button', has_text='Mettre à la corbeille').click()
    p.wait_for_function('() => /corbeille/.test(document.querySelector(".x117-etat").textContent) && !document.querySelector(".x117-ligne[data-chemin$=\\"Note ZORVAL.txt\\"]")', timeout=15000)
    verifier(not (racine / 'Note ZORVAL.txt').exists(), 'le fichier n’a pas quitté le dossier')
    # corbeille du dossier, restauration
    p.locator('.x117-liens [data-x117="corbeille"]').click()
    p.wait_for_selector('.x117-table-corbeille .x117-ligne:has-text("Note ZORVAL.txt")', timeout=15000)
    verifier('Emplacement d’origine' in p.locator('.x117-table-corbeille thead').inner_text(), 'colonne « Emplacement d’origine » absente')
    verifier(p.locator('.x117-barre [data-x117="corbeille-supprimer"]').count() == 1, 'administrateur sans « Supprimer définitivement »')
    s.capture(Path(banc.sortie) / 'P117fa-corbeille-dossier.png')
    p.locator('.x117-table-corbeille .x117-ligne:has-text("Note ZORVAL.txt") [data-x117-case]').check()
    p.locator('.x117-barre [data-x117="corbeille-restaurer"]').click()
    p.wait_for_function('() => /restauré/.test(document.querySelector(".x117-etat").textContent)', timeout=15000)
    verifier((racine / 'Note ZORVAL.txt').read_bytes() == 'Note fictive du dossier DOS-001.'.encode(), 'le fichier n’est pas revenu à sa place')
    # signature : script absent sur le banc → message clair
    p.locator('[data-x117="corbeille-retour"]').click()
    p.wait_for_selector('.x117-ligne:has-text("Bail KERVILAC.pdf")', timeout=15000)
    p.locator('.x117-ligne:has-text("Bail KERVILAC.pdf") .x117-col-type').click()
    with p.expect_response(lambda r: 'v56117-signature.js' in r.url):
        p.locator('.x117-barre [data-x117="signer"]').click()
    # 5.6.117 (réunion F1/F4) : la fenêtre de signature est livrée ; elle s'ouvre sur le PDF choisi (sinon : message clair)
    p.wait_for_function('() => !!document.querySelector("dialog.v117s-dialogue[open]") || /signature électronique/.test(document.querySelector(".x117-etat").textContent)', timeout=10000)
    verifier(p.locator('dialog.v117s-dialogue[open]').count() == 1, 'la fenêtre « Signer électroniquement » ne s’ouvre pas : %s' % _etat(p))
    try:
        p.wait_for_function('() => !/Lecture des PDF/.test((document.querySelector("dialog.v117s-dialogue[open]") || {}).textContent || "")', timeout=15000)
    except Exception:   # noqa: BLE001 — vérifié juste après, avec le texte affiché
        pass
    texte = p.locator('dialog.v117s-dialogue[open]').inner_text()
    verifier('Bail KERVILAC.pdf' in texte, 'le PDF choisi n’est pas dans la fenêtre de signature : %s' % texte[:300])
    p.keyboard.press('Escape')
    p.wait_for_function('() => !document.querySelector("dialog.v117s-dialogue[open]")', timeout=5000)
    verifier(not re.search(CODE_BRUT, p.locator('.x117').inner_text()), 'code interne affiché dans l’explorateur')
    # captures : clair, sombre, 390 px
    _capture(banc, s, 'P117fa-dossier-clair.png')
    p.emulate_media(color_scheme='dark')
    p.evaluate('document.documentElement.setAttribute("data-theme", "dark")')
    _capture(banc, s, 'P117fa-dossier-sombre.png')
    p.evaluate('document.documentElement.removeAttribute("data-theme")')
    p.emulate_media(color_scheme='light')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/dossier?id=DOS-001&vue=fichiers')
    _attendre(p)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (vue du dossier)')
    _capture(banc, s, 'P117fa-dossier-390.png')
    p.set_viewport_size({'width': 1440, 'height': 900})
    s.propre('Dossier › Fichiers : explorateur')


def p117fb_explorateur(banc, s):
    racine = _preparer(banc)
    p = s.page
    s.connecter()
    p.set_viewport_size({'width': 1440, 'height': 900})
    s.aller('/fichiers')
    barre = p.locator('nav.f101-onglets[data-f101-famille="dossiers"] a')
    verifier(barre.count() >= 2 and barre.first.inner_text().strip() == 'Explorateur de fichiers', 'l’explorateur n’est pas le premier onglet de la famille Dossiers')
    verifier(p.locator('nav.f101-onglets a[aria-current="page"]').inner_text().strip() == 'Explorateur de fichiers', 'onglet actif inattendu')
    p.wait_for_selector('.x117-arbre [data-x117-noeud]', timeout=20000)
    p.wait_for_selector('.x117-ligne', timeout=20000)
    noeud = p.locator('.x117-arbre [data-x117-noeud="/Dossiers"] .x117-deplier')
    if noeud.count():
        noeud.click()
    p.wait_for_selector('.x117-arbre [data-x117-noeud="/%s"]' % DOSSIER, timeout=15000)
    p.locator('.x117-arbre [data-x117-noeud="/%s"] > .x117-noeud-ligne .x117-noeud-nom' % DOSSIER).click()
    p.wait_for_selector('.x117-ligne:has-text("Assignation DURAND.pdf")', timeout=15000)
    verifier('DOS-001' in p.locator('.x117-repere').inner_text() and p.locator('.x117-repere a', has_text='Ouvrir la fiche du dossier').count() == 1,
             'repère « Dossier AxiorHub » ou « Ouvrir la fiche du dossier » absent')
    verifier('DOS-001 - DURAND c. MARTIN' in p.locator('.x117-adresse').inner_text(), 'barre d’adresse sans le dossier affiché')
    # chemin tapé dans la barre d'adresse, puis Précédent
    p.locator('[data-x117="taper"]').click()
    p.fill('.x117-taper input', '/%s/Pièces' % DOSSIER)
    p.keyboard.press('Enter')
    p.wait_for_function('() => document.querySelector(".x117-miette-courante") && document.querySelector(".x117-miette-courante").textContent === "Pièces"', timeout=15000)
    p.locator('[data-x117="precedent"]').click()
    p.wait_for_selector('.x117-ligne:has-text("Assignation DURAND.pdf")', timeout=15000)
    # grandes icônes, puis retour aux détails
    p.locator('.x117-barre [data-x117="vue"]').click()
    verifier(p.locator('.x117-grille .x117-tuile').count() == 4, 'affichage « Grandes icônes » absent')
    _capture(banc, s, 'P117fb-grandes-icones.png')
    p.locator('.x117-barre [data-x117="vue"]').click()
    # corbeille : suppression définitive en deux validations
    p.locator('.x117-ligne:has-text("Bail KERVILAC.pdf") .x117-col-type').click()
    p.keyboard.press('Delete')
    p.locator('dialog.x117-dlg[open] button', has_text='Mettre à la corbeille').click()
    p.wait_for_function('() => !document.querySelector(".x117-ligne[data-chemin$=\\"Bail KERVILAC.pdf\\"]")', timeout=15000)
    p.locator('.x117-arbre [data-x117="corbeille"]').click()
    p.wait_for_selector('.x117-table-corbeille .x117-ligne:has-text("Bail KERVILAC.pdf")', timeout=15000)
    p.locator('.x117-table-corbeille .x117-ligne:has-text("Bail KERVILAC.pdf") [data-x117-case]').check()
    p.locator('.x117-barre [data-x117="corbeille-supprimer"]').click()
    dlg = p.locator('dialog.x117-dlg[open]')
    dlg.wait_for(timeout=10000)
    verifier('définitive et ne pourra pas être annulée' in dlg.inner_text() and 'Bail KERVILAC.pdf' in dlg.inner_text(), 'première validation incomplète')
    dlg.locator('button', has_text='Continuer').click()
    dlg = p.locator('dialog.x117-dlg[open]')
    dlg.wait_for(timeout=10000)
    bouton = dlg.locator('button', has_text='Supprimer définitivement')
    verifier(bouton.is_disabled(), 'le bouton final est actif sans le mot SUPPRIMER')
    dlg.locator('input[name="mot"]').fill('supprimer')
    verifier(bouton.is_disabled(), 'le mot en minuscules suffit')
    dlg.locator('input[name="mot"]').fill('SUPPRIMER')
    verifier('se ferme d’elle-même' in dlg.inner_text(), 'compte à rebours de la seconde validation absent')
    s.capture(Path(banc.sortie) / 'P117fb-seconde-validation.png')
    bouton.click()
    p.wait_for_function('() => /supprimé définitivement/.test(document.querySelector(".x117-etat").textContent)', timeout=15000)
    poubelle = racine / '.axiorhub-corbeille'
    verifier(not poubelle.exists() or not any(x.name.startswith('Bail KERVILAC.pdf') for x in poubelle.iterdir()), 'le fichier est encore dans la corbeille')
    p.locator('[data-x117="corbeille-retour"]').click()
    p.wait_for_selector('.x117-ligne:has-text("Assignation DURAND.pdf")', timeout=15000)
    verifier(not re.search(CODE_BRUT, p.locator('.x117').inner_text()), 'code interne affiché dans l’explorateur')
    _capture(banc, s, 'P117fb-explorateur-clair.png')
    p.emulate_media(color_scheme='dark')
    p.evaluate('document.documentElement.setAttribute("data-theme", "dark")')
    _capture(banc, s, 'P117fb-explorateur-sombre.png')
    p.evaluate('document.documentElement.removeAttribute("data-theme")')
    p.emulate_media(color_scheme='light')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/fichiers?s=nextcloud&p=' + '/%s' % DOSSIER)
    p.wait_for_selector('.x117-ligne', timeout=20000)
    verifier(p.locator('.x117-arbre').is_hidden() and p.locator('.x117-bdossiers').is_visible(), 'à 390 px, l’arborescence n’est pas repliée dans « Dossiers »')
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (explorateur)')
    _capture(banc, s, 'P117fb-explorateur-390.png')
    p.locator('.x117-bdossiers').click()
    verifier(p.locator('.x117-arbre').is_visible(), '« Dossiers » n’ouvre pas l’arborescence')
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px, arborescence ouverte')
    _capture(banc, s, 'P117fb-explorateur-390-dossiers.png')
    p.set_viewport_size({'width': 1440, 'height': 900})
    s.propre('Explorateur de fichiers')


PARCOURS = (('P117fa', 'Dossier › Fichiers : « Par répertoire » par défaut, cases, Ctrl+C / Ctrl+V / Ctrl+Z, clic droit, corbeille, restaurer, 390 px', p117fa_dossier),
            ('P117fb', 'Explorateur de fichiers : famille Dossiers, arborescence, adresse, icônes, suppression définitive en deux validations, 390 px', p117fb_explorateur))
