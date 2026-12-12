"""5.6.120 (lot QA) : parcours P120q du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Droit applicable, en administrateur :
1. Paramètres › Cabinet : la section « Droit applicable » montre le droit français ; choisir le droit québécois et « Voir ce qui change »
   affiche l'écran « ce qui change » (fuseau Europe/Paris → America/Toronto, devise EUR → CAD, taxes, jours fériés, registres, formats) et
   « ce qui ne change pas » (dossiers, factures, documents existants) ; rien n'est encore enregistré ;
2. « Confirmer » : le droit du cabinet devient le droit québécois, journalisé ; aucun dossier modifié ;
3. fiche du dossier DOS-001, onglet Juridiction : la carte « Droit applicable » dit que le dossier suit le cabinet (droit québécois) ;
   régler le droit français pour ce dossier (dossier français dans un cabinet québécois) ; la carte le dit après rechargement ;
4. 5.6.120 (lot QA2, § 15.1) : carte « Profil territorial du dossier » — langue des actes « français » et juridiction ontarienne saisies :
   aucun droit n'est rempli d'office (« droits » reste demandé) ; la common law cochée, l'écart avec le droit principal est signalé ;
5. Paramètres › Cabinet › Profil du cabinet : rubriques à compléter affichées ; un numéro de TVQ mal formé est refusé avec le message sous
   le champ (rien d'enregistré) ; puis province d'exercice, langue, avocat (ordre, numéro sans format français), bureau et fuseau,
   inscriptions et compte canadien (sans IBAN) enregistrés et journalisés ; le droit du cabinet ne change pas ;
6. 390 px : les écrans tiennent sans défilement horizontal ; aucune erreur JavaScript, aucune requête du navigateur hors du banc.
Le banc est rétabli à la fin (cabinet français, dossier qui suit le cabinet, profils vidés par une nouvelle version : rien n'est supprimé).
"""
import json
from pathlib import Path
import uuid

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
OUVRIR = """(id) => { let n = document.getElementById(id); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }"""
DEPLIER = """(id) => { const n = document.getElementById(id); if (n) n.querySelectorAll('details').forEach((d) => { d.open = true; }); }"""


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _remettre(banc):
    from agent import juridiction56120 as J
    with banc.desk() as d:
        J.ensure_schema(d)
        if J.droit_cabinet(d) != 'FR':
            J.enregistrer_droit_cabinet(d, 'cabinet', 'administrateur', {'droit': 'FR', 'version': J._etat(d)['version'], 'cle': uuid.uuid4().hex,
                                                                         'confirme': True})
        etat = J.etat_dossier(d, 'DOS-001')
        if etat['droit']:
            J.enregistrer_droit_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'droit': '', 'version': etat['version'], 'cle': uuid.uuid4().hex})
        from agent import profil56120 as P   # 5.6.120 (lot QA2) : profils vidés par une nouvelle version (aucune suppression)
        if P.profil_cabinet(d)['version'] and P.profil_cabinet(d)['province']:
            P.enregistrer_profil_cabinet(d, 'cabinet', 'administrateur', {'version': P.profil_cabinet(d)['version'], 'cle': uuid.uuid4().hex})
        pd = P.profil_dossier(d, 'DOS-001')
        if pd['version'] and (pd['droits'] or pd['langue_actes']):
            P.enregistrer_profil_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'version': pd['version'], 'cle': uuid.uuid4().hex})


def p120q_droit_applicable(banc, s):
    nav = _nav()
    p = s.page
    sortie = Path(banc.sortie)
    _remettre(banc)
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. réglage et écran « ce qui change »
        s.aller('/parametres?rubrique=cabinet#juridiction56120')
        p.evaluate(OUVRIR, 'juridiction56120')
        section = p.locator('#juridiction56120')
        verifier(section.count() == 1, 'section « Droit applicable » absente de Paramètres › Cabinet')
        verifier(section.locator('[data-j120-droit]').get_attribute('data-j120-droit') == 'FR', 'droit du cabinet initial : français attendu')
        section.locator('select[name="droit56120"]').select_option('CA-QC')
        with p.expect_navigation(timeout=30000):
            section.locator('form.j120-choix button[type=submit]').click()
        _nav().attendre_calme(p)
        p.evaluate(OUVRIR, 'juridiction56120')
        apercu = p.locator('#juridiction56120 .j120-apercu')
        verifier(apercu.count() == 1, 'écran « ce qui change » absent')
        texte = apercu.inner_text()
        for morceau in ('Ce qui change', 'Europe/Paris', 'America/Toronto', 'CAD', 'TPS 5 % et TVQ 9,975 %', 'Jours fériés du Québec', '514 555-0100',
                        'H0H 0H0', 'Ce qui ne change pas', 'Dossiers existants', 'Factures déjà émises', 'Documents existants'):
            verifier(morceau in texte, '« %s » absent de l’écran « ce qui change » : %r' % (morceau, texte[:800]))
        with banc.desk() as d:
            from agent import juridiction56120 as J
            verifier(J.droit_cabinet(d) == 'FR', 'le droit a changé avant la confirmation')
        apercu.scroll_into_view_if_needed()
        apercu.screenshot(path=str(sortie / 'P120q-ce-qui-change-1920.png'))
        s.propre('P120q : écran « ce qui change »')
        # ------------------------------------------------------------------ 2. confirmer
        nav.envoyer(p, '/m56120/juridiction/cabinet', lambda: apercu.locator('form.j120-confirmer button[type=submit]').click(), 'la confirmation du droit')
        p.evaluate(OUVRIR, 'juridiction56120')
        verifier(p.locator('#juridiction56120 [data-j120-droit]').get_attribute('data-j120-droit') == 'CA-QC', 'droit québécois non affiché après confirmation')
        with banc.desk() as d:
            from agent import juridiction56120 as J
            verifier(J.droit_cabinet(d) == 'CA-QC', 'droit du cabinet non enregistré')
            verifier(J.fuseau(d) == 'America/Toronto', 'fuseau du cabinet : %s' % J.fuseau(d))
            journal = [json.loads(r['data']) for r in d.db.execute("SELECT data FROM audit WHERE action='juridiction56120_droit_cabinet' ORDER BY id DESC LIMIT 1")]
            verifier(journal and journal[0].get('apres') == 'CA-QC', 'changement non journalisé')
            verifier(J.droit_dossier(d, 'DOS-001') == '', 'un dossier a été modifié par le changement du cabinet')
        s.propre('P120q : confirmation')
        # ------------------------------------------------------------------ 3. champ du dossier
        s.aller('/dossier?id=DOS-001&vue=juridiction')
        carte = p.locator('#juridiction56120-dossier')
        verifier(carte.count() == 1, 'carte « Droit applicable » absente de l’onglet Juridiction')
        verifier(carte.locator('[data-j120-effectif]').get_attribute('data-j120-effectif') == 'CA-QC', 'le dossier ne suit pas le cabinet')
        verifier('Il suit le droit du cabinet' in carte.inner_text(), 'mention « suit le droit du cabinet » absente')
        carte.locator('select[name="droit"]').select_option('FR')
        nav.envoyer(p, '/m56120/juridiction/dossier/', lambda: carte.locator('button[type=submit]').click(), 'le droit du dossier')
        carte = p.locator('#juridiction56120-dossier')
        verifier(carte.locator('[data-j120-effectif]').get_attribute('data-j120-effectif') == 'FR', 'droit du dossier non affiché après l’enregistrement')
        verifier(carte.locator('select[name="droit"]').input_value() == 'FR', 'choix du dossier non repris dans la liste')
        with banc.desk() as d:
            from agent import juridiction56120 as J
            verifier((J.droit(d, 'DOS-001'), J.droit_cabinet(d)) == ('FR', 'CA-QC'), 'dossier français dans un cabinet québécois mal enregistré')
        carte.scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P120q-dossier-1920.png'))
        s.propre('P120q : droit du dossier')
        # ------------------------------------------------------------------ 4. profil territorial du dossier (lot QA2)
        _profil_dossier(banc, s, sortie)
        # ------------------------------------------------------------------ 5. profil du cabinet (lot QA2)
        _profil_cabinet(banc, s, sortie)
        # ------------------------------------------------------------------ 6. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=cabinet&droit56120=FR#juridiction56120')
        p.evaluate(OUVRIR, 'juridiction56120')
        p.wait_for_timeout(300)
        verifier(p.locator('#juridiction56120 .j120-apercu').count() == 1, 'écran « ce qui change » absent à 390 px')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (Paramètres, 390 px)')
        p.locator('#juridiction56120').screenshot(path=str(sortie / 'P120q-parametres-390.png'))
        verifier(p.locator('#profil56120').count() == 1, 'profil du cabinet absent à 390 px')
        p.evaluate(DEPLIER, 'profil56120')
        p.wait_for_timeout(200)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (profil du cabinet déplié, 390 px)')
        p.locator('#profil56120').screenshot(path=str(sortie / 'P120q-profil-cabinet-390.png'))
        s.aller('/dossier?id=DOS-001&vue=juridiction')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (dossier, 390 px)')
        p.evaluate(DEPLIER, 'profil56120-dossier')
        p.wait_for_timeout(200)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (profil du dossier déplié, 390 px)')
        p.locator('#profil56120-dossier').screenshot(path=str(sortie / 'P120q-profil-dossier-390.png'))
        s.propre('P120q : 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        _remettre(banc)


def _profil_dossier(banc, s, sortie):
    """Langue française et juridiction ontarienne saisies : aucun droit rempli d'office ; common law cochée : écart signalé."""
    nav = _nav()
    p = s.page
    s.aller('/dossier?id=DOS-001&vue=juridiction')
    carte = p.locator('#profil56120-dossier')
    verifier(carte.count() == 1, 'carte « Profil territorial du dossier » absente de l’onglet Juridiction')
    verifier('droits' in (carte.locator('[data-p120-manquants]').get_attribute('data-p120-manquants') or ''), 'les droits applicables ne sont pas demandés')
    p.evaluate(DEPLIER, 'profil56120-dossier')
    verifier(carte.locator('.c5670-searchbar').count() == 0, 'recherche de dossier ajoutée par erreur à une liste du profil (province du client)')
    f = carte.locator('form.p120-dossier')
    f.locator('select[name="langue_actes"]').select_option('fr')
    f.locator('select[name="langue_client"]').select_option('fr')
    f.locator('select[name="territoire"]').select_option('ON')
    f.locator('input[name="juridiction"]').fill('Cour supérieure de justice de l’Ontario')
    f.locator('input[name="matiere"]').fill('Civil')
    f.locator('input[name="type_procedure"]').fill('Conclusions')
    nav.envoyer(p, '/m56120/juridiction/profil-dossier/', lambda: f.locator('button[type=submit]').click(), 'le profil du dossier')
    carte = p.locator('#profil56120-dossier')
    verifier(carte.locator('[data-p120-droits]').get_attribute('data-p120-droits') == '', 'un droit a été rempli d’après la langue ou la juridiction')
    manq = carte.locator('[data-p120-manquants]').get_attribute('data-p120-manquants') or ''
    verifier('droits' in manq and 'langue_actes' not in manq, 'champs à compléter inattendus : %s' % manq)
    with banc.desk() as d:
        from agent import juridiction56120 as J, profil56120 as P
        pd = P.profil_dossier(d, 'DOS-001')
        verifier((pd['droits'], pd['langue_actes'], pd['territoire'], pd['type_procedure']) == ([], 'fr', 'ON', 'Conclusions'), 'profil du dossier : %r' % pd)
        verifier(J.droit_dossier(d, 'DOS-001') == 'FR', 'le droit principal du dossier a été modifié par le profil')
    p.evaluate(DEPLIER, 'profil56120-dossier')
    carte.locator('input[name="droits.CA-ON"]').check()
    nav.envoyer(p, '/m56120/juridiction/profil-dossier/', lambda: carte.locator('form.p120-dossier button[type=submit]').click(), 'la common law')
    carte = p.locator('#profil56120-dossier')
    verifier(carte.locator('[data-p120-droits]').get_attribute('data-p120-droits') == 'CA-ON', 'droit coché non repris')
    alertes = ' '.join(carte.locator('[data-p120-alerte]').all_inner_texts())
    verifier('ne figure pas parmi les droits applicables cochés' in alertes and 'Common law' in alertes, 'écart non signalé : %r' % alertes)
    carte.scroll_into_view_if_needed()
    carte.screenshot(path=str(sortie / 'P120q-profil-dossier-1920.png'))
    s.propre('P120q : profil territorial du dossier')


def _profil_cabinet(banc, s, sortie):
    """Rubriques à compléter, refus lisible d'un numéro mal formé, puis enregistrement journalisé ; le droit du cabinet ne change pas."""
    nav = _nav()
    p = s.page
    s.aller('/parametres?rubrique=cabinet#profil56120')
    p.evaluate(OUVRIR, 'profil56120')
    section = p.locator('#profil56120')
    verifier(section.count() == 1, 'section « Profil du cabinet » absente de Paramètres › Cabinet')
    verifier(section.locator('[data-p120-manquants-cabinet]').count() == 1, 'rubriques à compléter non affichées (cabinet québécois)')
    p.evaluate(DEPLIER, 'profil56120')
    f = section.locator('form.p120-cabinet')
    f.locator('input[name="tvq"]').fill('1234567890 RT0001')
    with p.expect_response(lambda r: '/m56120/juridiction/profil-cabinet' in r.url and r.request.method == 'POST', timeout=30000) as attendu:
        f.locator('button[type=submit]').click()
    verifier(attendu.value.status == 422, 'numéro de TVQ mal formé accepté (HTTP %d)' % attendu.value.status)
    p.wait_for_function("() => { const z = document.querySelector('#profil56120 [data-erreur=\"tvq\"]'); return z && z.textContent.trim().length > 0; }",
                        timeout=10000)
    s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # seul le refus VOULU du numéro mal formé est écarté du contrôle de la console
    with banc.desk() as d:
        from agent import profil56120 as P
        verifier(not P.profil_cabinet(d)['province'], 'un profil refusé a été enregistré')
    f.locator('select[name="province"]').select_option('QC')
    f.locator('input[name="langues.fr"]').check()
    f.locator('input[name="avocat_0_nom"]').fill('Me Claire DURAND')
    f.locator('input[name="avocat_0_ordre"]').fill('Barreau du Québec')
    f.locator('input[name="avocat_0_numero"]').fill('Toque B-0042')
    f.locator('input[name="bureau_0_nom"]').fill('Montréal')
    f.locator('select[name="bureau_0_province"]').select_option('QC')
    f.locator('input[name="bureau_0_code_postal"]').fill('h0h0h0')
    f.locator('select[name="bureau_0_fuseau"]').select_option('America/Toronto')
    f.locator('input[name="tvq"]').fill('1234567890TQ0001')
    f.locator('input[name="banque_transit"]').fill('12345')
    f.locator('input[name="banque_institution"]').fill('999')
    f.locator('input[name="banque_compte"]').fill('1234567')
    nav.envoyer(p, '/m56120/juridiction/profil-cabinet', lambda: f.locator('button[type=submit]').click(), 'le profil du cabinet')
    p.evaluate(OUVRIR, 'profil56120')
    section = p.locator('#profil56120')
    verifier(section.locator('[data-p120-province]').get_attribute('data-p120-province') == 'QC', 'province d’exercice non affichée après l’enregistrement')
    with banc.desk() as d:
        from agent import juridiction56120 as J, profil56120 as P
        pc = P.profil_cabinet(d)
        verifier((pc['province'], pc['langues'], pc['inscriptions']['tvq']) == ('QC', ['fr'], '1234567890 TQ0001'), 'profil du cabinet : %r' % pc)
        verifier(any(a['numero'] == 'Toque B-0042' for a in pc['avocats']), 'numéro de membre non conservé tel quel')
        verifier(pc['bureaux'] and pc['bureaux'][0]['code_postal'] == 'H0H 0H0' and pc['bureaux'][0]['fuseau'] == 'America/Toronto', 'bureau : %r' % pc['bureaux'])
        verifier(pc['banque'] == {'transit': '12345', 'institution': '999', 'compte': '1234567'}, 'compte canadien non enregistré')
        verifier(J.droit_cabinet(d) == 'CA-QC', 'le droit du cabinet a changé')
        journal = [json.loads(r['data']) for r in d.db.execute("SELECT data FROM audit WHERE action='profil56120_cabinet' ORDER BY id DESC LIMIT 1")]
        verifier(journal and 'province' in journal[0].get('rubriques', []) and '1234567' not in json.dumps(journal), 'profil non journalisé (ou numéro journalisé)')
    section.scroll_into_view_if_needed()
    section.screenshot(path=str(sortie / 'P120q-profil-cabinet-1920.png'))
    s.propre('P120q : profil du cabinet')


PARCOURS = (('P120q', 'Droit applicable : réglage du cabinet avec l’écran « ce qui change / ce qui ne change pas » (fuseau, devise, taxes, fériés, '
             'registres, formats), confirmation journalisée, champ « Droit applicable » du dossier (dossier français dans un cabinet québécois) ; '
             'lot QA2 : profil territorial du dossier sans déduction (langue, juridiction ontarienne, common law signalée), profil du cabinet '
             '(province, ordre et numéro, bureau et fuseau, inscriptions, compte canadien sans IBAN, refus lisible), 1920 et 390 px',
             p120q_droit_applicable),)
