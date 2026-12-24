"""5.6.132 : parcours P132a, P132f et P132p du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun modèle).

P132a : Paramètres → « Reprendre la configuration », six étapes avec leur état constaté, vérification demandée, lecture automatique suspendue puis
reprise, même page à 380 px et en sombre. P132f : dossier fictif DOS-001, « À valider dans ce dossier » : une ligne simple validée après lecture,
une ligne qui peut faire courir un délai laissée à part, validation annulée.
Captures : P132a-parametres.png, P132a-etapes.png, P132a-sombre.png, P132a-380.png, P132f-avant.png, P132f-apres.png,
P132p-calcul.png, P132p-simulation.png, P132p-sombre.png, P132p-380.png.
"""
from pathlib import Path

from parcours_p130 import SANS_DEFILEMENT, _sombre, verifier


def p132a_etapes(banc, s):
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/parametres')
    carte = p.locator('section:has(h2:has-text("étapes prêtes sur 6"))').first
    carte.wait_for(state='visible', timeout=20000 * f)
    verifier(carte.locator('tbody tr').count() == 6, 'P132a : six étapes attendues dans les Paramètres')
    s.capture(Path(banc.sortie) / 'P132a-parametres.png')
    s.aller('/parametres?rubrique=apercu')
    verifier(p.locator('details.p5660-avances132').get_attribute('open') is None, 'P132a : les réglages avancés sont ouverts d’office')
    carte.locator('a.button').click()
    p.wait_for_selector('.ac129 details#etape-cabinet', state='attached', timeout=20000 * f)
    verifier(p.locator('.ac129 details[id^="etape-"]').count() == 6, 'P132a : six étapes attendues')
    verifier(p.locator('.ac129 details[id^="etape-"][open]').count() <= 1, 'P132a : plusieurs étapes ouvertes')
    verifier(p.evaluate(SANS_DEFILEMENT), 'P132a : défilement horizontal (1 280 px)')
    s.capture(Path(banc.sortie) / 'P132a-etapes.png')
    p.locator('.ac129 button:has-text("Vérifier maintenant")').click()
    p.wait_for_selector('.ac129 [role=status]:has-text("Vérification lancée")', timeout=20000 * f)
    for avant, apres in (('Suspendre', 'Activer'), ('Activer', 'Suspendre')):
        if p.locator('.ac129 details#etape-ia').get_attribute('open') is None:
            p.locator('.ac129 details#etape-ia > summary').click()
        p.locator('.ac129 button:has-text("%s la lecture automatique")' % avant).click()
        p.wait_for_selector('.ac129 button:has-text("%s la lecture automatique")' % apres, state='attached', timeout=20000 * f)
    _sombre(banc, s, 'P132a-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P132a : défilement horizontal (380 px)')
    s.capture(Path(banc.sortie) / 'P132a-380.png')
    s.aller('/parametres')
    verifier(p.evaluate(SANS_DEFILEMENT), 'P132a : défilement horizontal, Paramètres (380 px)')
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.propre('Configurer le cabinet')
    verifier(banc.modele.nombre() == 0, 'P132a : le modèle a été appelé')


LIGNES = (('p132f-1', 'fact', 'Le mur du garage mesure douze mètres.'), ('p132f-2', 'procedural_event', 'Le jugement a été signifié le 3 mars 2026.'))


def _semer(banc):
    with banc.desk() as d:
        from agent import assertions5689 as A, fiches132
        from agent.cabinet_profile5689 import cabinet_id
        A.ensure_schema(d)
        fiches132.schema(d)
        cid, jour = cabinet_id(d), d.now()
        for t in ('case_assertions5689', 'source_versions5689', 'validations_groupees132'):
            d.db.execute("DELETE FROM %s WHERE matter='DOS-001'" % t)
        d.db.execute("DELETE FROM source_segments5689 WHERE version_id='p132f'")
        d.db.execute("INSERT INTO source_versions5689(version_id,cabinet_id,matter,source_id,path,sha256,categorie,importe_le) VALUES('p132f',?,'DOS-001','p132f','/DOS-001/constat-fictif.docx',?,'piece_client',?)", (cid, 'a' * 64, jour))
        for n, (ident, nature, texte) in enumerate(LIGNES):
            d.db.execute("INSERT INTO source_segments5689 VALUES('p132f',?,'docx_paragraph',?,?)", (n, str(n + 1), texte))
            d.db.execute("INSERT INTO case_assertions5689(id,cabinet_id,matter,kind,statement,asserted_by,status,source_id,version_id,sha256,locator_kind,locator,passage,passage_controle,signature,origin,created,updated) "
                         "VALUES(?,?,'DOS-001',?,?,'document','proposed','p132f','p132f',?,'docx_paragraph',?,?,'exact',?,'extraction',?,?)", (ident, cid, nature, texte, 'a' * 64, str(n + 1), texte, ident, jour, jour))
        d.db.commit()


def p132f_groupe(banc, s):
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    _semer(banc)

    def etats():
        with banc.desk() as d:
            return [d.db.execute('SELECT status FROM case_assertions5689 WHERE id=?', (i,)).fetchone()[0] for i, _, _ in LIGNES]

    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/dossier?id=DOS-001')
    p.locator('#d79-todo a:has-text("lues dans les pièces à valider")').click()
    bloc = p.locator('.d132-valider')
    bloc.wait_for(state='attached', timeout=20000 * f)
    p.evaluate("() => { for (let n = document.querySelector('.d132-valider'); n; n = n.parentElement) if (n.tagName === 'DETAILS') n.open = true; }")
    bloc.scroll_into_view_if_needed()
    verifier(bloc.locator('[data-simples132] input[type=checkbox]').count() == 1, 'P132f : une seule ligne simple attendue')
    verifier('Peut faire courir un délai' in bloc.inner_text(), 'P132f : motif de la ligne sensible absent')
    s.capture(Path(banc.sortie) / 'P132f-avant.png')
    bloc.locator('[data-valider132]').click()
    p.wait_for_selector('.d132-valider [data-annuler132]', state='attached', timeout=20000 * f)
    verifier(etats() == ['validated', 'proposed'], 'P132f : états après validation : %s' % etats())
    p.evaluate("() => { for (let n = document.querySelector('.d132-valider'); n; n = n.parentElement) if (n.tagName === 'DETAILS') n.open = true; }")
    p.locator('.d132-valider').scroll_into_view_if_needed()
    s.capture(Path(banc.sortie) / 'P132f-apres.png')
    p.locator('.d132-valider [data-annuler132]').click()
    p.wait_for_selector('.d132-valider [data-simples132] input[type=checkbox]', state='attached', timeout=20000 * f)
    verifier(etats() == ['proposed', 'proposed'], 'P132f : états après annulation : %s' % etats())
    verifier(banc.modele.nombre() == 0, 'P132f : le modèle a été appelé')


def p132p_pays(banc, s):
    """Belgique : appel signifié pendant les vacances judiciaires ; calcul gardé dans un dossier ; simulation d'un changement de règle."""
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/modele-cabinet?vue=cabinet132&section=pays')
    p.select_option('select[name="fiche"]', 'BE/appel')
    p.locator('button:has-text("Lire la règle")').click()
    p.wait_for_selector('input[name="origine"]', timeout=20000 * f)
    p.fill('input[name="origine"]', '2026-07-01')
    p.locator('button:has-text("Calculer une date indicative")').click()
    p.wait_for_selector('.ac129 [role=status]:has-text("15/09/2026")', timeout=20000 * f)
    verifier('non relue par un avocat du pays' in p.locator('.ac129').first.inner_text(), 'P132p : la mention « à vérifier » manque')
    s.capture(Path(banc.sortie) / 'P132p-calcul.png')
    p.locator('summary:has-text("Garder ce calcul dans un dossier")').click()
    p.locator('select[name="affaire"]').select_option(index=1)
    p.locator('button:has-text("Garder ce calcul")').click()
    p.wait_for_selector('.ac129 [role=status]:has-text("Calcul gardé dans le dossier")', timeout=20000 * f)
    p.locator('summary:has-text("Corriger cette règle")').click()
    p.fill('input[name="nombre"]', '2')
    p.locator('input[name="simuler"]').check()
    p.locator('button:has-text("Enregistrer pour le cabinet")').click()
    p.wait_for_selector('.ac129 :text("Dossiers que ce changement toucherait")', timeout=20000 * f)
    s.capture(Path(banc.sortie) / 'P132p-simulation.png')
    _sombre(banc, s, 'P132p-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    s.capture(Path(banc.sortie) / 'P132p-380.png')
    verifier(p.evaluate(SANS_DEFILEMENT), 'P132p : défilement horizontal (380 px)')
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.propre('Langues et droits')


PARCOURS = (('P132a', 'Paramètres › six étapes : état constaté, vérification, lecture automatique suspendue puis reprise (1 280 et 380 px, sombre)', p132a_etapes),
            ('P132f', 'Dossier › À valider : lignes simples validées ensemble après lecture, ligne sensible à part, annulation', p132f_groupe),
            ('P132p', 'Langues et droits › appel belge pendant les vacances judiciaires, calcul gardé, dossiers touchés par un changement (clair, sombre, 380 px)', p132p_pays))
