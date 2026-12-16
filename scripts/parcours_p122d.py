"""5.6.122 (lot MT) : parcours P122d du banc ``scripts/parcours-navigateur.py`` — modèles d'actes du cabinet : blancs → formulaire, puis
« prépare les statuts de… » dans l'assistant.

Vrai navigateur, modèle FICTIF construit ici (statuts d'une SAS fictive : pointillés et mots entre crochets ; aucun modèle réel du cabinet),
données fictives (DURAND, KERVILAC, DOS-001), aucun service réel. Déroulé :
- « Importer vos modèles » : import du modèle ; la carte « à relire » annonce les blancs repérés ; « Préparer le formulaire » ouvre le
  tableau par famille ; « Même valeur partout » réunit les deux « Monsieur … » ; « Ignorer cette famille » écarte le lieu ; « Créer les
  zones à remplir » : le modèle devient « à remplir » ; l'avocat l'accepte (droit français) ;
- panneau de l'assistant : « Prépare les statuts de la SAS KERVILAC… » → AUCUNE mission ; une carte « Acte à préparer sur votre modèle »
  avec le formulaire du modèle, capital, dénomination, siège et président repris de la demande ; « Produire le document » (dossier
  DOS-001) : document produit, rouvert et contrôlé, lien « Ouvrir le document » ;
- 390 px : la page d'import et la carte tiennent sans défilement horizontal.
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours. Captures : P122d-tableau.png, P122d-carte.png.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
STATUTS = ['STATUTS DE LA SOCIÉTÉ [DENOMINATION]',
           'Société par actions simplifiée au capital de ........ euros',
           'Siège social : ……………………',
           'Monsieur ............, né le ........ à ........, demeurant ............',
           'Monsieur ............, associé.',
           'La société [DENOMINATION] est immatriculée au RCS de ......',
           'Président : XXX',
           'Fait à ......, le ......',
           'Article 1 — Forme. Texte fixe du modèle, sans blanc.']
DEMANDE = ('Prépare les statuts de la SAS KERVILAC : dénomination : KERVILAC, au capital social de 1 000 euros, siège social à Valbrune, '
           'président DURAND Jean.')
DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _modele():
    sys.path.insert(0, str(ROOT))
    from agent import trames56117 as T
    return T.paquet(T._document([''.join(T._p(p) for p in STATUTS)]))


def p122d_modeles_actes(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p109h as H
    f = _facteur()
    missions, productions = [], []
    p = s.page

    def suivre(r):
        if r.method != 'POST':
            return
        if r.url.endswith('/api440/m567/mission/create'):
            missions.append(r)
        elif '/api440/m56109/modeles/' in r.url and r.url.endswith('/produire'):
            productions.append(r)
    p.on('request', suivre)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='light')
    s.connecter()

    # ---------------------------------------------------------------- 1. import, tableau des blancs, zones, validation
    s.aller('/modeles-cadre')
    p.locator('#mc121-fichiers').set_input_files([{'name': 'Statuts SAS fictifs.docx', 'mimeType': DOCX, 'buffer': _modele()}])
    p.click('form[data-mc121-import] button[type="submit"]')
    p.wait_for_selector('details[data-mc121-blancs]', timeout=30000 * f)
    det = p.locator('details[data-mc121-blancs]')
    verifier('13 blanc(s)' in det.locator('summary').inner_text(), 'blancs annoncés : %r' % det.locator('summary').inner_text())
    det.locator('summary').click()
    p.wait_for_selector('form[data-mc121-blancs-form] tr[data-blanc]', timeout=15000 * f)
    verifier(p.locator('tr[data-blanc]').count() == 13, 'lignes du tableau : %d' % p.locator('tr[data-blanc]').count())
    familles = p.locator('fieldset.mc121-famille')
    noms = [familles.nth(i).locator('legend').inner_text() for i in range(familles.count())]
    verifier(any(n.startswith('Nom — 2') for n in noms), 'famille « Nom » (2 blancs) absente : %r' % noms)
    nom = familles.filter(has_text='Nom — 2')
    nom.get_by_role('button', name='Même valeur partout').click()
    verifier(nom.locator('input[data-nom]').nth(1).input_value() == 'nom', 'regroupement non appliqué')
    lieu = familles.filter(has=p.locator('legend', has_text='Lieu —'))
    lieu.get_by_role('button', name='Ignorer cette famille').click()
    verifier(not lieu.locator('input[data-garder]').first.is_checked(), 'famille « Lieu » non ignorée')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (tableau)')
    det.screenshot(path=str(Path(banc.sortie) / 'P122d-tableau.png'))
    p.get_by_role('button', name='Créer les zones à remplir').click()
    p.wait_for_function("() => document.querySelector('.mc121-carte') && /modèle à remplir/.test(document.querySelector('.mc121-carte').innerText)",
                        timeout=20000 * f)
    carte = p.locator('.mc121-carte')
    verifier('Zones posées' in carte.inner_text(), 'remarque « Zones posées » absente')
    verifier(carte.locator('select[name="type_acte"]').input_value() == 'statuts', 'type proposé : %r' % carte.locator('select[name="type_acte"]').input_value())
    carte.locator('select[name="droit"]').select_option('FR')
    carte.get_by_role('button', name='Accepter ce modèle').click()
    p.wait_for_selector('[data-mc121-vide]', timeout=20000 * f)
    s.propre('modèle importé, zones posées, validé')

    # ---------------------------------------------------------------- 2. « Prépare les statuts… » : carte, formulaire prérempli, production
    s.aller('/dossiers')
    if p.locator('#ws-ai-dock:not([hidden])').count() == 0:
        p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #ws-ai-send')
    p.fill('#ws-ai-question', DEMANDE)
    p.click('#ws-ai-send')
    p.wait_for_selector('#ws-ai-history .mt122-carte[data-mt122-etat="proposition"]', timeout=30000 * f)
    c = p.locator('#ws-ai-history .mt122-carte').first
    valeur = lambda n: c.locator('textarea[data-mt122-champ="%s"]' % n).input_value()
    verifier(valeur('capital') == '1 000 euros', 'capital : %r' % valeur('capital'))
    verifier(valeur('denomination') == 'KERVILAC', 'dénomination : %r' % valeur('denomination'))
    verifier(valeur('siege') == 'Valbrune', 'siège : %r' % valeur('siege'))
    verifier(valeur('dirigeant') == 'DURAND Jean', 'président : %r' % valeur('dirigeant'))
    verifier(c.locator('textarea[data-mt122-champ="lieu"]').count() == 0, 'la famille ignorée est au formulaire')
    p.wait_for_timeout(400)
    verifier(not missions, 'une mission est partie')
    c.screenshot(path=str(Path(banc.sortie) / 'P122d-carte.png'))
    c.locator('select[name="dossier"]').select_option('DOS-001')
    c.locator('[data-mt122="produire"]').click()
    p.wait_for_selector('#ws-ai-history .mt122-carte[data-mt122-etat="produit"]', timeout=30000 * f)
    verifier(len(productions) == 1, 'productions : %d' % len(productions))
    verifier(c.get_by_role('link', name='Ouvrir le document').count() == 1, 'lien « Ouvrir le document » absent')
    verifier('laissée(s) vide(s)' in c.inner_text(), 'questions vides non signalées')
    s.propre('acte produit sur le modèle')

    # ---------------------------------------------------------------- 3. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px (carte)')
    s.aller('/modeles-cadre')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px (import)')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122d')


PARCOURS = (('P122d', 'Modèles d’actes du cabinet : import, blancs → formulaire (familles, même valeur partout, ignorer), zones posées, '
                      'validation ; « prépare les statuts de… » → carte prérempli à partir de la demande, production contrôlée ; 390 px',
             p122d_modeles_actes),)
