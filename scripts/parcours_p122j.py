"""5.6.122 (lot IE) : parcours P122j du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun fournisseur réel).

1. Paramètres › Intelligence artificielle : section « Confidentialité et secret professionnel » — encadré permanent, recommandation
   (Mistral, conservation zéro), cinq niveaux, préservation de la pertinence juridique, relevé sans copie du texte par défaut ;
2. refus « niveau de confidentialité » affiché dans une page (texte du service) : le bouton rouge « Confier quand même, sous ma
   responsabilité » apparaît dessous ; l'engagement est confirmé ; la dérogation est enregistrée pour le fournisseur du dernier refus ;
3. « Autoriser durablement ce fournisseur » (avertissement renforcé) puis « Retirer » dans les Paramètres ;
4. 390 px sans défilement horizontal ; thème sombre ; captures.
"""
from pathlib import Path

import parcours_delai

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _delai(ms):
    return int(ms * parcours_delai.facteur())


def _ouvrir(p):
    pli = p.locator('details:has(#confidentialite56122)')
    if pli.count() == 1 and pli.get_attribute('open') is None:
        pli.locator(':scope > summary').click()
    p.wait_for_selector('#confidentialite56122', state='visible', timeout=_delai(5000))


def _refus(banc, fournisseur):
    """Refus fictif, tel que le moteur le note avant tout envoi (aucun contenu gardé)."""
    from agent import confidentialite56122 as IE
    with banc.desk() as d:
        IE._schema(d.db)
        d.db.execute('INSERT INTO confidentialite56122_refus(at,compte,fournisseur,niveau,plafond,motifs) VALUES(?,?,?,?,?,?)',
                     (IE._maintenant().isoformat(), 'cabinet', fournisseur, 4, 2, '[]'))
        d.db.commit()


def p122j_confidentialite(banc, s):
    from agent import confidentialite56122 as IE
    from agent.erreurs5634 import explain
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    dialogues = []
    p.on('dialog', lambda d: (dialogues.append(d.message), d.accept()))
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.connecter()

    # ------------------------------------------------------------------ 1. section des Paramètres
    s.aller('/parametres?rubrique=ia')
    _ouvrir(p)
    texte = p.locator('#confidentialite56122').inner_text()
    for attendu in ('Utilisation d’une intelligence artificielle externe', 'Mistral API', 'Analyse stratégique confidentielle',
                    'Préservation de la pertinence juridique', 'Préserver les montants nécessaires aux calculs', 'sans le texte',
                    'Aucune dérogation en cours'):
        verifier(attendu in texte, 'section confidentialité : « %s » absent' % attendu)
    s.capture(sortie / 'P122j-parametres-1440.png')
    s.propre('Paramètres › Confidentialité et secret professionnel')

    # ------------------------------------------------------------------ 2. bouton rouge sous le refus
    _refus(banc, 'fournisseur-fictif')
    p.evaluate("(t) => { const x = document.createElement('p'); x.className = 'ax-alert'; x.id = 'refus-fictif'; x.textContent = t; "
               "document.querySelector('main').prepend(x); }", explain('confidentialite_niveau_insuffisant'))
    p.wait_for_selector('#refus-fictif + .v122-derogation-bloc [data-v122-deroger]', timeout=_delai(5000))
    bouton = p.locator('[data-v122-deroger]')
    couleur = bouton.evaluate("b => getComputedStyle(b).backgroundColor")
    verifier(couleur.replace(' ', '') in ('rgb(179,38,30)',), 'bouton « Confier quand même » non rouge : %s' % couleur)
    s.capture(sortie / 'P122j-refus-1440.png')
    with p.expect_response(lambda r: '/m56122/confidentialite/deroger' in r.url, timeout=_delai(15000)) as rep:
        bouton.click()
    verifier(rep.value.ok, 'dérogation refusée : %s' % rep.value.text()[:200])
    verifier(dialogues and 'sous ma seule responsabilité' in dialogues[-1], 'engagement non affiché avant la dérogation')
    p.wait_for_function("() => (document.querySelector('.v122-derogation-sortie') || {}).innerText.includes('pendant 60 minutes')", timeout=_delai(5000))
    with banc.desk() as d:
        actives = IE.derogations(d)
        verifier(len(actives) == 1 and actives[0]['fournisseur'] == 'fournisseur-fictif', 'dérogation non enregistrée : %r' % actives)
    s.propre('Refus : « Confier quand même, sous ma responsabilité »')

    # ------------------------------------------------------------------ 3. autorisation durable puis retrait
    _refus(banc, 'fournisseur-fictif')
    s.aller('/parametres?rubrique=ia')
    _ouvrir(p)
    p.evaluate("(t) => { const x = document.createElement('p'); x.id = 'refus-fictif-2'; x.textContent = t; document.querySelector('main').prepend(x); }",
               explain('confidentialite_niveau_insuffisant'))
    p.wait_for_selector('#refus-fictif-2 + .v122-derogation-bloc .v122-derogation-durable', timeout=_delai(5000))
    with p.expect_response(lambda r: '/m56122/confidentialite/deroger' in r.url, timeout=_delai(15000)) as rep:
        p.locator('#refus-fictif-2 + .v122-derogation-bloc .v122-derogation-durable').click()
    verifier(rep.value.ok, 'autorisation durable refusée : %s' % rep.value.text()[:200])
    verifier('jusqu’à ce que vous retiriez cette autorisation' in dialogues[-1], 'avertissement renforcé non affiché')
    s.aller('/parametres?rubrique=ia')
    _ouvrir(p)
    verifier('autorisation durable, jusqu’à son retrait' in p.locator('#confidentialite56122').inner_text(), 'autorisation durable non listée')
    s.capture(sortie / 'P122j-durable-1440.png')
    n = p.locator('[data-v122-retirer]').count()
    with p.expect_response(lambda r: '/m56122/confidentialite/retirer' in r.url, timeout=_delai(15000)) as rep:
        p.locator('[data-v122-retirer]').first.click()
    verifier(rep.value.ok, 'retrait refusé : %s' % rep.value.text()[:200])
    p.wait_for_function("(n) => document.querySelectorAll('[data-v122-retirer]').length === n - 1", arg=n, timeout=_delai(5000))
    s.propre('Autorisation durable puis retrait')

    # ------------------------------------------------------------------ 4. 390 px et sombre
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (confidentialité)')
    s.capture(sortie / 'P122j-390.png')
    p.emulate_media(color_scheme='dark')
    p.set_viewport_size({'width': 1440, 'height': 950})
    p.wait_for_timeout(200)
    s.capture(sortie / 'P122j-sombre.png')
    p.emulate_media(color_scheme='light')
    s.propre('Confidentialité : 390 px et sombre')


PARCOURS = (('P122j', 'Confidentialité et secret professionnel : encadré, niveaux, pertinence juridique ; refus suivi du bouton rouge « Confier '
             'quand même » ; autorisation durable puis retrait ; 390 px, sombre', p122j_confidentialite),)
