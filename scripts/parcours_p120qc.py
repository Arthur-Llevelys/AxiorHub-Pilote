"""5.6.120 (lot QC) : parcours P120qc du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Facturation d'un cabinet québécois et relevé du fidéicommis, en administrateur :
1. Facturation › Réglages : la table des taux de taxes datés montre la TPS (5 %) et la TVQ (9,975 %) avec leur source Revenu Québec ; aucun
   taux de TVH n'est inscrit d'office ;
2. brouillon de facture de DOS-001 (client « Société ZORVAL inc. », province QC) : la facture est bloquée tant que la nature du service n'est
   pas choisie (question précise) ; « Conseil ou services professionnels généraux » choisi puis « Enregistrer et recalculer » : lieu de
   fourniture affiché avec son motif (règle générale, adresse du client), TPS et TVQ calculées, montants en CAD, aucun point bloquant ;
   aperçu sans SIREN ni IBAN, avec les numéros TPS et TVQ ;
3. Facturation › Fidéicommis : encadré « ce que fait ce relevé, et ce qu'il ne fait pas » ; avance de 2 000 $ inscrite (la facture émise reste
   « non réglée » : avance ≠ règlement) ; retrait supérieur au solde refusé avec le solde dans le message, rien d'inscrit ; transfert justifié
   vers la facture : la facture est réglée par un règlement « fidéicommis » ; dépôt corrigé par une contre-écriture (l'écriture d'origine
   n'est pas modifiée, la chaîne d'empreintes reste intacte) ; export CSV (BOM, point-virgule, colonnes documentées) ;
4. 390 px : Réglages, facture et fidéicommis sans défilement horizontal ; aucune erreur JavaScript, aucune requête hors du banc.
Le banc est rétabli à la fin (cabinet français, profil du cabinet vidé par une nouvelle version) ; aucune écriture n'est supprimée.
"""
import json
from pathlib import Path
import uuid

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
TROP_LARGES = """() => { const l = Array.from(document.querySelectorAll('body *')).filter((n) => n.getBoundingClientRect().right > window.innerWidth + 1
    || n.scrollWidth > window.innerWidth + 1).filter((n) => !/^(TH|TD|TR|THEAD|TBODY)$/.test(n.tagName)).slice(0, 12).map((n) => n.tagName + '.' + String(n.className || '').slice(0, 30) + ' d=' + getComputedStyle(n).display + ' r=' + Math.round(
    n.getBoundingClientRect().right) + ' sw=' + n.scrollWidth + ' ov=' + getComputedStyle(n).overflowX);
    return {sw: document.documentElement.scrollWidth, iw: window.innerWidth, larges: l}; }"""
TPS_N, TVQ_N = '123456789 RT0001', '1234567890 TQ0001'
ENTITE_QC = {'nom': 'Cabinet ZORVAL', 'barreau': 'Barreau du Québec', 'adresse_ligne1': '1234, rue Fictive', 'code_postal': 'H0H 0H0', 'ville': 'Montréal',
             'pays': 'CA', 'email': 'cabinet' + '@' + 'example.test', 'delai_paiement_jours': '30', 'modalites': 'Virement ou chèque à 30 jours'}
CLIENT_QC = {'nom': 'Société ZORVAL inc.', 'kind': 'professionnel', 'adresse_ligne1': '1, boulevard Fictif', 'code_postal': 'H0H 0H0', 'ville': 'Québec',
             'email': 'compta' + '@' + 'example.test', 'province': 'QC', 'country': 'CA'}


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _remettre(banc):
    from agent import juridiction56120 as J, profil56120 as P
    with banc.desk() as d:
        J.ensure_schema(d)
        if J.droit_cabinet(d) != 'FR':
            J.enregistrer_droit_cabinet(d, 'cabinet', 'administrateur', {'droit': 'FR', 'version': J._etat(d)['version'], 'cle': uuid.uuid4().hex,
                                                                         'confirme': True})
        pc = P.profil_cabinet(d)
        if pc['version'] and (pc['province'] or any(pc['inscriptions'].values())):
            P.enregistrer_profil_cabinet(d, 'cabinet', 'administrateur', {'version': pc['version'], 'cle': uuid.uuid4().hex})


def _preparer(banc):
    """Cabinet québécois (droit, profil, fiche émettrice), client de DOS-001 et un brouillon de facture ; une facture émise pour le transfert."""
    from agent import juridiction56120 as J, profil56120 as P, facturation5653 as F
    with banc.desk() as d:
        J.ensure_schema(d)
        J.enregistrer_droit_cabinet(d, 'cabinet', 'administrateur', {'droit': 'CA-QC', 'version': J._etat(d)['version'], 'cle': uuid.uuid4().hex,
                                                                     'confirme': True})
        P.enregistrer_profil_cabinet(d, 'cabinet', 'administrateur', {
            'version': P.profil_cabinet(d)['version'], 'cle': uuid.uuid4().hex, 'province': 'QC', 'langues': ['fr'], 'tps': TPS_N, 'tvq': TVQ_N,
            'banque_transit': '12345', 'banque_institution': '999', 'banque_compte': '1234567',
            'bureaus': [{'nom': 'Montréal', 'ville': 'Montréal', 'province': 'QC', 'code_postal': 'H0H 0H0', 'fuseau': 'America/Toronto'}]})
        ent = F.entity(d)
        F.save_entity(d, 'cabinet', 'administrateur', {**ENTITE_QC, 'version': ent['version']})
        cli = F.client(d, 'DOS-001')
        F.save_client(d, 'cabinet', 'administrateur', 'DOS-001', {**CLIENT_QC, 'version': cli.get('version') or 0})
        lignes = [{'nature': 'honoraires', 'libelle': 'Services professionnels — Me DURAND', 'quantite': '1', 'prix_unitaire_ht': '1200'}]
        brouillon = F.prepare(d, 'cabinet', 'administrateur', 'facture', 'DOS-001', {'sous_type': 'libre', 'date_prestation': '2026-11-30', 'lignes': lignes}, '')
        emise = F.prepare(d, 'cabinet', 'administrateur', 'facture', 'DOS-001', {'sous_type': 'libre', 'date_prestation': '2026-11-30', 'lignes': lignes}, '')
        emise = F.update(d, 'cabinet', 'administrateur', emise['id'], {'lieu_fourniture': {'nature': 'general'}}, emise['version'])
        emise = F.approve(d, 'cabinet', 'administrateur', emise['id'], emise['version'])
        emise = F.issue(d, 'cabinet', 'administrateur', emise['id'], 'cle-emission-' + uuid.uuid4().hex[:12])
        return brouillon['id'], emise['id']


def p120qc_quebec_factures(banc, s):
    nav = _nav()
    p = s.page
    sortie = Path(banc.sortie)
    _remettre(banc)
    try:
        brouillon, emise = _preparer(banc)
        from agent import profil56120 as P, taxes_ca56120 as TX
        with banc.desk() as d:
            total = P.montant(d, 137970)
            avance = P.montant(d, 200000)
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. taux datés
        s.aller('/facturation?vue=reglages')
        section = p.locator('#q120-taux')
        verifier(section.count() == 1, 'section « Taux de taxes datés » absente de Facturation › Réglages')
        texte = section.inner_text()
        for morceau in ('TPS', 'TVQ', '9,975', 'Revenu Québec', 'vérifié sur la source officielle'):
            verifier(morceau in texte, '« %s » absent de la table des taux : %r' % (morceau, texte[:600]))
        verifier(section.locator('tbody tr').count() == 2 and 'TVH\t' not in texte, 'un taux de TVH est inscrit d’office')
        section.scroll_into_view_if_needed()
        section.screenshot(path=str(sortie / 'P120qc-taux-1920.png'))
        s.propre('P120qc : taux datés')
        # ------------------------------------------------------------------ 2. lieu de fourniture et taxes
        s.aller('/facturation?document=' + brouillon)
        bloquants = ' '.join(p.locator('.b53-issues li.ko').all_inner_texts())
        verifier(TX.QUESTIONS['nature'][:40] in bloquants, 'question sur la nature du service absente : %r' % bloquants[:400])
        lieu = p.locator('fieldset.q120-lieu')
        verifier(lieu.count() == 1, 'champ « Lieu de fourniture et taxes canadiennes » absent')
        verifier(p.locator('legend', has_text='TVA de ce document').count() == 0, 'questions de TVA française sur une facture québécoise')
        lieu.locator('select[name="lieu_nature"]').select_option('general')
        form = p.locator('form[data-api="m5653/document/modifier"]')
        nav.envoyer(p, '/m5653/document/modifier', lambda: form.locator('button[type=submit]').click(), 'le lieu de fourniture')
        motif = p.locator('[data-q120-motif]').inner_text()
        verifier('Québec — règle générale' in motif and 'adresse du client' in motif, 'motif du lieu de fourniture : %r' % motif)
        totaux = p.locator('.b53-totals').inner_text()
        verifier('Taxes' in totaux and total in totaux and '€' not in totaux, 'totaux de la facture : %r' % totaux)
        verifier(p.locator('.b53-issues li.ko').count() == 0, 'points bloquants restants : %r' % p.locator('.b53-issues li.ko').all_inner_texts())
        apercu = p.locator('.b53-preview').inner_text()
        verifier(TPS_N in apercu and TVQ_N in apercu and 'SIREN' not in apercu and 'IBAN' not in apercu, 'aperçu : %r' % apercu[:800])
        p.locator('.b53-doc').screenshot(path=str(sortie / 'P120qc-facture-1920.png'))
        s.propre('P120qc : lieu de fourniture et taxes')
        # ------------------------------------------------------------------ 3. fidéicommis
        s.aller('/facturation?vue=fideicommis')
        couv = p.locator('[data-q120-couverture]')
        verifier(couv.count() == 1, 'encadré de couverture absent')
        ct = couv.inner_text()
        for morceau in ('AxiorHub ne fait pas', 'rapprochement bancaire', 'Barreau', 'Aucun mouvement d’argent', 'comptabilité en fidéicommis conforme'):
            verifier(morceau in ct, '« %s » absent de l’encadré : %r' % (morceau, ct[:600]))
        f = p.locator('form[data-api="m5653/fideicommis/inscrire"]')

        def remplir(nature, montant, mode, tiers, objet, justificatif='', cheque=''):
            f.locator('select[name="dossier"]').select_option('DOS-001')
            f.locator('select[name="nature"]').select_option(nature)
            f.locator('input[name="montant"]').fill(montant)
            f.locator('input[name="tiers"]').fill(tiers)
            f.locator('input[name="objet"]').fill(objet)
            f.locator('select[name="mode"]').select_option(mode)
            f.locator('input[name="justificatif"]').fill(justificatif)
            f.locator('input[name="numero_cheque"]').fill(cheque)
        remplir('avance', '2000', 'virement', 'Société ZORVAL inc.', 'Avance d’honoraires', 'Avis de virement fictif n° 1')
        nav.envoyer(p, '/m5653/fideicommis/inscrire', lambda: f.locator('button[type=submit]').click(), 'l’avance')
        ligne = p.locator('tr[data-q120-dossier="DOS-001"]')
        verifier(ligne.count() == 1 and avance in ligne.inner_text(), 'solde du dossier après l’avance : %r' % (ligne.all_inner_texts()[:1],))
        with banc.desk() as d:
            from agent import facturation5653 as F
            fe = F.get(d, emise)
            verifier(fe['payment_state'] == 'impayee' and not fe['payments'], 'l’avance a été comptée comme paiement de la facture')
        f = p.locator('form[data-api="m5653/fideicommis/inscrire"]')
        remplir('remboursement', '5000', 'cheque', 'Société ZORVAL inc.', 'Remboursement', cheque='000101')
        with p.expect_response(lambda r: '/m5653/fideicommis/inscrire' in r.url and r.request.method == 'POST', timeout=30000) as attendu:
            f.locator('button[type=submit]').click()
        verifier(attendu.value.status >= 400, 'retrait supérieur au solde accepté (HTTP %d)' % attendu.value.status)
        p.wait_for_function("() => document.body.innerText.indexOf('Retrait supérieur au solde') >= 0", timeout=10000)   # message rendu (avis ou statut)
        refus = p.evaluate("() => { const t = document.body.innerText; const i = t.indexOf('Retrait supérieur au solde'); return t.slice(i, i + 200); }")
        verifier(avance in refus, 'le solde connu n’est pas dit dans le refus : %r' % refus)
        s.erreurs[:] = [x for x in s.erreurs if 'status of 400' not in x]   # seul le refus VOULU du retrait est écarté du contrôle de la console
        with banc.desk() as d:
            from agent import fideicommis56120 as FID
            verifier(FID.solde_dossier(d, 'DOS-001') == 200000, 'un retrait refusé a été inscrit')
        s.aller('/facturation?vue=fideicommis')
        t = p.locator('form[data-api="m5653/fideicommis/transfert"]')
        t.locator('select[name="facture"]').select_option(emise)
        t.locator('input[name="montant"]').fill('1379,70')
        t.locator('input[name="justificatif"]').fill('Avis de virement fictif n° 2')
        nav.envoyer(p, '/m5653/fideicommis/transfert', lambda: t.locator('button[type=submit]').click(), 'le transfert vers la facture')
        with banc.desk() as d:
            from agent import facturation5653 as F, fideicommis56120 as FID
            fe = F.get(d, emise)
            verifier(fe['payment_state'] == 'reglee' and [(x['amount_cents'], x['method']) for x in fe['payments']] == [(137970, 'fidéicommis')],
                     'règlement de la facture après le transfert : %r' % fe['payments'])
            verifier(FID.solde_dossier(d, 'DOS-001') == 200000 - 137970, 'solde du dossier après le transfert')
        f = p.locator('form[data-api="m5653/fideicommis/inscrire"]')
        remplir('depot', '50', 'virement', 'MARTIN', 'Somme reçue par erreur', 'Avis fictif n° 3')
        nav.envoyer(p, '/m5653/fideicommis/inscrire', lambda: f.locator('button[type=submit]').click(), 'le dépôt')
        with banc.desk() as d:
            depot = dict(d.db.execute("SELECT * FROM fideicommis56120_ecritures WHERE nature='depot' ORDER BY numero DESC LIMIT 1").fetchone())
        rangee = p.locator('tr[data-q120-ecriture="%s"]' % depot['id'])
        rangee.locator('details.q120-corriger').evaluate('(d) => { d.open = true; }')
        rangee.locator('input[name="motif"]').fill('Somme versée sur le mauvais dossier (essai)')
        nav.envoyer(p, '/m5653/fideicommis/contre-ecriture', lambda: rangee.locator('button[type=submit]').click(), 'la contre-écriture')
        with banc.desk() as d:
            apres = dict(d.db.execute('SELECT * FROM fideicommis56120_ecritures WHERE id=?', (depot['id'],)).fetchone())
            verifier(apres == depot, 'l’écriture corrigée a été modifiée')
            from agent import fideicommis56120 as FID
            verifier(FID.verifier_chaine(d)['ok'], 'chaîne d’empreintes rompue')
        verifier(p.locator('[data-q120-chaine="ok"]').count() == 1, 'état de la chaîne non affiché')
        verifier('corrigée par n°' in p.locator('tr[data-q120-ecriture="%s"]' % depot['id']).inner_text(), 'correction non signalée sur l’écriture d’origine')
        lien = p.locator('[data-q120-export]').get_attribute('href')
        lu = p.evaluate("""async (h) => { const r = await fetch(h, {credentials: 'same-origin'}); const b = new Uint8Array(await r.arrayBuffer());
            return {status: r.status, bom: b[0] === 0xEF && b[1] === 0xBB && b[2] === 0xBF, entete: new TextDecoder().decode(b.slice(3, 400)).split(String.fromCharCode(13, 10))[0]}; }""", lien)
        verifier(lu['status'] == 200 and lu['bom'], 'export CSV : %r' % lu)
        verifier(lu['entete'].startswith('compte;numero;date;sens;nature;recette;debours'), 'en-tête du CSV : %r' % lu['entete'])
        p.locator('#q120-journal').screenshot(path=str(sortie / 'P120qc-fideicommis-1920.png'))
        s.propre('P120qc : fidéicommis')
        # ------------------------------------------------------------------ 4. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        for chemin, nom in (('/facturation?vue=fideicommis', 'fideicommis'), ('/facturation?document=' + brouillon, 'facture'),
                            ('/facturation?vue=reglages', 'reglages')):
            s.aller(chemin)
            p.wait_for_timeout(300)
            verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (%s, 390 px) : %r' % (nom, p.evaluate(TROP_LARGES)))
            p.screenshot(path=str(sortie / ('P120qc-%s-390.png' % nom)))
        s.propre('P120qc : 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        _remettre(banc)


PARCOURS = (('P120qc', 'Facturation d’un cabinet québécois : taux de taxes datés et sourcés, lieu de fourniture choisi par facture (question précise, '
             'motif affiché), TPS et TVQ calculées en CAD sans SIREN ni IBAN ; fidéicommis : encadré de couverture, avance non comptée comme '
             'paiement, retrait au-delà du solde refusé, transfert justifié vers la facture, contre-écriture sans modification, export CSV '
             'documenté ; 1920 et 390 px', p120qc_quebec_factures),)
