"""5.6.120 (lot QB) : parcours P120qb du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Dossier québécois DOS-001 (cabinet québécois ; profil territorial saisi : droit québécois, Cour supérieure, district de Montréal, matière
civile, dossier de la cour ouvert le 2026-01-15), onglet Juridiction :
1. carte « Délais (registre québécois) » : règle de l'art. 173 C.p.c. avec sa source et sa période ; calcul depuis le 2026-12-19 → lundi
   21 juin 2027 (samedi reporté), « calculée — à confirmer » ;
2. ordonnance du dossier (protocole de l'instance, date fixée au 2027-03-15, pièce au dossier) puis nouveau calcul : l'ordonnance PRIME ;
   « Confirmer cette date » par l'avocat → « Confirmée par l'avocat » ;
3. carte « Actes et dépôt au greffe » : circuit Lexius (dossier ouvert depuis le 1er décembre 2025), acte préparé sans signature, signifié
   (huissier de justice, procès-verbal), soumis au greffe → « acceptation non constatée » ; « accepté » SANS preuve : refus lisible, rien
   d'enregistré ; puis accepté avec l'avis d'acceptation ;
4. carte « Ouverture de mandat » : client, représentant autorisé et sa qualité, périmètre, honoraires enregistrés et journalisés ;
5. carte « Dépôts au greffe » : e-Barreau et Portalis masqués ;
6. 390 px : aucune barre de défilement horizontale ; aucune erreur JavaScript, aucune requête hors du banc.
Le banc est rétabli à la fin (cabinet français, profil du dossier vidé par une nouvelle version : rien n'est supprimé).
"""
import json
from pathlib import Path
import uuid

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
DEPLIER = """(id) => { const n = document.getElementById(id); if (n) n.querySelectorAll('details').forEach((d) => { d.open = true; }); }"""
PROFIL = {'droits': ['CA-QC'], 'territoire': 'QC', 'juridiction': 'Cour supérieure', 'district': 'Montréal', 'matiere': 'Civil',
          'type_procedure': 'Demande introductive d’instance', 'langue_actes': 'fr', 'langue_client': 'fr', 'date_introduction': '2026-01-15'}


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _poser(banc):
    from agent import juridiction56120 as J, profil56120 as P
    with banc.desk() as d:
        J.ensure_schema(d)
        P.ensure_schema(d)
        if J.droit_cabinet(d) != 'CA-QC':
            J.enregistrer_droit_cabinet(d, 'cabinet', 'administrateur', {'droit': 'CA-QC', 'version': J._etat(d)['version'], 'cle': uuid.uuid4().hex,
                                                                         'confirme': True})
        etat = J.etat_dossier(d, 'DOS-001')
        if etat['droit']:
            J.enregistrer_droit_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'droit': '', 'version': etat['version'], 'cle': uuid.uuid4().hex})
        P.enregistrer_profil_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'version': P.profil_dossier(d, 'DOS-001')['version'],
                                                                                  'cle': uuid.uuid4().hex, **PROFIL})


def _remettre(banc):
    from agent import juridiction56120 as J, profil56120 as P
    with banc.desk() as d:
        J.ensure_schema(d)
        if J.droit_cabinet(d) != 'FR':
            J.enregistrer_droit_cabinet(d, 'cabinet', 'administrateur', {'droit': 'FR', 'version': J._etat(d)['version'], 'cle': uuid.uuid4().hex,
                                                                         'confirme': True})
        pd = P.profil_dossier(d, 'DOS-001')
        if pd['version'] and (pd['droits'] or pd['territoire']):
            P.enregistrer_profil_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'version': pd['version'], 'cle': uuid.uuid4().hex})


def _carte(s, ident):
    p = s.page
    p.evaluate(DEPLIER, ident)
    carte = p.locator('#' + ident)
    verifier(carte.count() == 1, 'carte %s absente de l’onglet Juridiction' % ident)
    return carte


def _refus(s, carte, form, motif, attendu):
    """Envoi d'un formulaire que le serveur doit REFUSER : statut 422, message lisible sous le formulaire, page non rechargée."""
    p = s.page
    with p.expect_response(lambda r: motif in r.url and r.request.method == 'POST', timeout=30000) as rep:
        form.locator('button[type=submit]').click()
    verifier(rep.value.status == 422, 'refus attendu (HTTP %d)' % rep.value.status)
    p.wait_for_function("(f) => { const z = f.querySelector('.d97-statut'); return z && z.textContent.trim().length > 0; }", arg=form.element_handle(),
                        timeout=10000)
    texte = form.locator('.d97-statut').inner_text()
    verifier(attendu in texte, 'message de refus inattendu : %r' % texte)
    s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # seul le refus VOULU est écarté du contrôle de la console


def p120qb_quebec(banc, s):
    nav = _nav()
    p = s.page
    sortie = Path(banc.sortie)
    _poser(banc)
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. délais : règle sourcée, calcul avec report
        s.aller('/dossier?id=DOS-001&vue=juridiction')
        carte = _carte(s, 'qb-delais')
        verifier(carte.locator('[data-qb-moteur="CA-QC"][data-qb-confirme="1"]').count() == 1, 'droit québécois confirmé non affiché')
        regle = carte.locator('tr[data-qb-regle="qc_cpc_173_mise_en_etat"]')
        verifier(regle.count() == 1 and 'art. 173' in regle.inner_text() and '2016-01-01' in regle.inner_text(), 'règle de l’art. 173 sans source ni période')
        form = carte.locator('form[data-d97-api*="delais/calculer"]')
        form.locator('select[name="regle"]').select_option('qc_cpc_173_mise_en_etat')
        form.locator('input[name="date_evenement"]').fill('2026-12-19')
        nav.envoyer(p, '/m56120/qb/delais/calculer/', lambda: form.locator('button[type=submit]').click(), 'le calcul de l’échéance')
        carte = _carte(s, 'qb-delais')
        calc = carte.locator('li[data-qb-statut="calculee"]')
        verifier(calc.count() == 1 and 'lundi 21 juin 2027' in calc.first.inner_text(), 'échéance calculée absente : %r' % carte.inner_text()[:600])
        s.propre('P120qb : calcul')
        # ------------------------------------------------------------------ 2. ordonnance du dossier qui prime, puis confirmation
        form = carte.locator('form[data-d97-api*="/qb/ordonnance/"]')
        form.locator('select[name="type"]').select_option('protocole')
        form.locator('select[name="objet"]').select_option('mise_en_etat')
        form.locator('input[name="date_ordonnance"]').fill('2026-12-01')
        form.locator('select[name="mode"]').select_option('date')
        form.locator('input[name="date_fixee"]').fill('2027-03-15')
        form.locator('input[name="piece"]').fill('Procédure/protocole-instance.pdf')
        nav.envoyer(p, '/m56120/qb/ordonnance/', lambda: form.locator('button[type=submit]').click(), 'l’ordonnance du dossier')
        carte = _carte(s, 'qb-delais')
        form = carte.locator('form[data-d97-api*="delais/calculer"]')
        form.locator('select[name="regle"]').select_option('qc_cpc_173_mise_en_etat')
        form.locator('input[name="date_evenement"]').fill('2026-12-19')
        nav.envoyer(p, '/m56120/qb/delais/calculer/', lambda: form.locator('button[type=submit]').click(), 'le nouveau calcul')
        carte = _carte(s, 'qb-delais')
        prime = carte.locator('li[data-qb-statut="calculee"]').filter(has=p.locator('[data-qb-origine="ordonnance"]'))
        verifier(prime.count() == 1 and '15 mars 2027' in prime.inner_text(), 'l’ordonnance du dossier ne prime pas : %r' % carte.inner_text()[:800])
        nav.envoyer(p, '/m56120/qb/delais/confirmer/', lambda: prime.locator('form[data-d97-api*="delais/confirmer"] button[type=submit]').click(),
                    'la confirmation de la date')
        carte = _carte(s, 'qb-delais')
        verifier(carte.locator('li[data-qb-statut="confirmee"]').count() == 1, 'date non confirmée')
        with banc.desk() as d:
            journal = [json.loads(r['data']) for r in d.db.execute("SELECT data FROM audit WHERE action='delais_qc56120_confirmee' ORDER BY id DESC LIMIT 1")]
            verifier(journal and journal[0].get('date') == '2027-03-15', 'confirmation non journalisée')
        carte.scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P120qb-delais-1920.png'))
        s.propre('P120qb : ordonnance et confirmation')
        # ------------------------------------------------------------------ 3. actes : états et preuves, soumission ≠ acceptation
        carte = _carte(s, 'qb-actes')
        verifier(carte.locator('[data-qb-circuit="lexius"]').count() == 1, 'circuit Lexius non choisi pour un dossier ouvert depuis le 1er décembre 2025')
        verifier('à revérifier' in carte.inner_text().lower(), 'points à revérifier du circuit non affichés')
        form = carte.locator('form[data-d97-api*="/qb/acte/"]')
        form.locator('input[name="titre"]').fill('Demande introductive d’instance — DURAND c. MARTIN')
        form.locator('input[name="type_acte"]').fill('Demande introductive d’instance')
        form.locator('input[name="signature_requise"]').uncheck()
        nav.envoyer(p, '/m56120/qb/acte/', lambda: form.locator('button[type=submit]').click(), 'la préparation de l’acte')

        def etape(champs, quoi):
            c = _carte(s, 'qb-actes')
            f = c.locator('li[data-qb-acte] form[data-d97-api*="acte/etat"]').first
            for nom, valeur in champs.items():
                champ = f.locator('[name="%s"]' % nom)
                if champ.evaluate('(n) => n.tagName') == 'SELECT':
                    champ.select_option(valeur)
                else:
                    champ.fill(valeur)
            nav.envoyer(p, '/m56120/qb/acte/etat/', lambda: f.locator('button[type=submit]').click(), quoi)
        etape({'mode': 'signification', 'piece': 'Procédure/pv-signification.pdf', 'date': '2026-12-02'}, 'la signification')
        etape({'piece': 'Procédure/confirmation-soumission.pdf', 'date': '2026-12-03'}, 'la soumission au greffe')
        carte = _carte(s, 'qb-actes')
        acte = carte.locator('li[data-qb-acte]').first
        verifier(acte.get_attribute('data-qb-etat') == 'soumis' and 'acceptation non constatée' in acte.inner_text(),
                 'la soumission est affichée comme une acceptation : %r' % acte.inner_text()[:400])
        f = acte.locator('form[data-d97-api*="acte/etat"]')
        f.locator('select[name="nature"]').select_option('avis_acceptation')
        f.locator('input[name="date"]').fill('2026-12-04')
        _refus(s, carte, f, '/m56120/qb/acte/etat/', 'preuve d’acceptation')
        with banc.desk() as d:
            verifier(d.db.execute("SELECT etat FROM actes_qc56120 WHERE matter='DOS-001' ORDER BY cree_le DESC LIMIT 1").fetchone()[0] == 'soumis',
                     'un acte a été dit accepté sans preuve')
        f.locator('input[name="piece"]').fill('Procédure/avis-acceptation.pdf')
        nav.envoyer(p, '/m56120/qb/acte/etat/', lambda: f.locator('button[type=submit]').click(), 'l’acceptation')
        carte = _carte(s, 'qb-actes')
        verifier(carte.locator('li[data-qb-acte]').first.get_attribute('data-qb-etat') == 'accepte', 'acceptation non enregistrée')
        carte.scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P120qb-actes-1920.png'))
        s.propre('P120qb : états de l’acte')
        # ------------------------------------------------------------------ 4. ouverture de mandat
        carte = _carte(s, 'qb-mandat')
        form = carte.locator('form[data-d97-api*="/qb/mandat/"]')
        form.locator('input[name="client"]').fill('DURAND')
        form.locator('input[name="representant"]').fill('MARTIN')
        form.locator('input[name="representant_qualite"]').fill('Mandataire')
        form.locator('input[name="tiers"]').fill('KERVILAC inc.')
        form.locator('textarea[name="perimetre"]').fill('Demande introductive d’instance et mise en état')
        form.locator('select[name="mode_honoraires"]').select_option('horaire')
        nav.envoyer(p, '/m56120/qb/mandat/', lambda: form.locator('button[type=submit]').click(), 'le mandat')
        carte = _carte(s, 'qb-mandat')
        manq = carte.locator('[data-qb-manquants]').get_attribute('data-qb-manquants') or ''
        verifier('Client du mandat' not in manq and 'Vérification de l’identité du client' in manq, 'rubriques à compléter inattendues : %s' % manq)
        with banc.desk() as d:
            from agent import mandat_qc56120 as M
            m = M.mandat(d, 'DOS-001')
            verifier((m['client'], m['representant'], m['tiers']) == ('DURAND', 'MARTIN', 'KERVILAC inc.'), 'mandat mal enregistré : %r' % m)
        s.propre('P120qb : mandat')
        # ------------------------------------------------------------------ 5. services français masqués
        titre = p.locator('#p111-portail h2')
        if titre.count():
            verifier('Dépôts au greffe' in titre.inner_text() and 'e-Barreau' not in titre.inner_text(), 'e-Barreau affiché pour un dossier québécois')
        verifier('Portalis' not in p.locator('#d98-juridiction').inner_text(), 'Portalis affiché pour un dossier québécois')
        # ------------------------------------------------------------------ 6. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/dossier?id=DOS-001&vue=juridiction')
        for ident in ('qb-delais', 'qb-actes', 'qb-mandat', 'qb-modeles'):
            _carte(s, ident)
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (onglet Juridiction déplié, 390 px)')
        p.locator('#qb-delais').screenshot(path=str(sortie / 'P120qb-delais-390.png'))
        p.locator('#qb-actes').screenshot(path=str(sortie / 'P120qb-actes-390.png'))
        s.propre('P120qb : 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        _remettre(banc)


PARCOURS = (('P120qb', 'Version Québec (lot QB) : délais du registre québécois (art. 173 C.p.c., source et période, report du samedi), ordonnance du '
             'dossier qui prime, confirmation par l’avocat ; acte préparé, signifié, soumis (acceptation non constatée), « accepté » refusé sans preuve '
             'puis accepté avec l’avis ; circuit Lexius ; ouverture de mandat ; e-Barreau et Portalis masqués ; 1920 et 390 px', p120qb_quebec),)
