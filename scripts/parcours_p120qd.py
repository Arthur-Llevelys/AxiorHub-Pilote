"""5.6.120 (lot QD) : parcours P120qd du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Cabinet de droit québécois (réglé par le banc), en administrateur :
1. Paramètres › Cabinet › Confidentialité : où sont les données, restrictions (IA, OCR, transcription, sauvegardes : « local seulement »),
   aucun flux examiné ; le droit européen reste mentionné ;
2. guide de l'EFVP pas à pas (cinq étapes) pour un fournisseur fictif hébergé ailleurs au Canada, signé et daté : évaluation figée au registre ;
3. « Examiner un flux » : autorisation refusée sans entente écrite (art. 17, ailleurs au Canada compris), message sous le champ ; entente
   enregistrée, puis flux autorisé : la politique des données l'admet, un autre fournisseur reste fermé ;
4. incident à risque sérieux : clôture refusée sans la date de l'avis à la Commission ; inscrit ouvert ; demande d'accès inscrite (échéance 30 jours) ;
5. Paramètres › Recherche juridique : LégisQuébec et CanLII en liens seulement, aucune clé CanLII ; carte « Langue et formats » (Charte, points à revérifier) ;
6. fiche du dossier DOS-001 : constat de registre refusé sans régime (jamais déduit de l'adresse), puis enregistré (REQ, NEQ fictif) ;
7. 390 px : aucun défilement horizontal ; aucune erreur JavaScript ; aucune requête hors du banc.
Le banc est rétabli à la fin (cabinet français) ; les registres de la Loi 25 ne sont jamais supprimés (le fournisseur fictif change à chaque passage).
"""
from pathlib import Path
import uuid

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
OUVRIR = """(id) => { let n = document.getElementById(id); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; }
  const c = document.getElementById(id); if (c) c.querySelectorAll('details').forEach((d) => { d.open = true; }); }"""


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _droit(banc, code):
    from agent import juridiction56120 as J
    with banc.desk() as d:
        J.ensure_schema(d)
        if J.droit_cabinet(d) != code:
            J.enregistrer_droit_cabinet(d, 'cabinet', 'administrateur', {'droit': code, 'version': J._etat(d)['version'], 'cle': uuid.uuid4().hex,
                                                                         'confirme': True})


def _refus_attendu(p, motif, clic, champ, quoi, s):
    with p.expect_response(lambda r: motif in r.url and r.request.method == 'POST', timeout=30000) as attendu:
        clic()
    verifier(attendu.value.status == 422, '%s : refus attendu (HTTP %d)' % (quoi, attendu.value.status))
    p.wait_for_function("(c) => { const z = document.querySelector('[data-erreur=\"' + c + '\"]:not(:empty)'); return !!z; }", arg=champ, timeout=10000)
    s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # seul le refus VOULU est écarté du contrôle de la console
    return p.locator('[data-erreur="%s"]:not(:empty)' % champ).first.inner_text()


def p120qd_quebec(banc, s):
    nav = _nav()
    p = s.page
    sortie = Path(banc.sortie)
    fournisseur = 'fictif_' + uuid.uuid4().hex[:6]
    _droit(banc, 'CA-QC')
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. vue « où vont les données »
        s.aller('/parametres?rubrique=cabinet#confidentialite56120')
        p.evaluate(OUVRIR, 'confidentialite56120')
        sec = p.locator('#confidentialite56120')
        verifier(sec.count() == 1, 'section « Confidentialité : où vont les données » absente de Paramètres › Cabinet')
        verifier(sec.locator('[data-l25-profil="CA-QC"]').count() == 1, 'bandeau Loi 25 absent pour un cabinet québécois')
        texte = sec.inner_text()
        for morceau in ('Où sont les données', 'Restrictions appliquées', 'Flux examinés et autorisés', 'obligations européennes restent applicables',
                        'Registre des incidents', 'Demandes d’accès'):
            verifier(morceau in texte, '« %s » absent de la section Confidentialité' % morceau)
        for usage in ('ia', 'ocr', 'transcription', 'sauvegarde'):
            verifier(sec.locator('[data-l25-restriction="%s"]' % usage).count() == 1, 'restriction « %s » absente' % usage)
        verifier('Local seulement' in sec.locator('[data-l25-restriction="ia"]').inner_text(), 'IA externe non dite « local seulement » sans flux examiné')
        s.propre('P120qd : vue de la confidentialité')
        # ------------------------------------------------------------------ 2. guide de l'EFVP
        g = sec.locator('form.l25-guide')
        verifier(g.locator('fieldset.l25-etape').count() == 5, 'le guide n’a pas cinq étapes')
        g.locator('input[name="fournisseur"]').fill(fournisseur)
        g.locator('input[name="fournisseur_nom"]').fill('Service fictif ZORVAL')
        g.locator('textarea[name="finalite"]').fill('Rédaction de projets d’actes à partir d’extraits pseudonymisés.')
        g.locator('input[name="usages.ia"]').check()
        g.locator('input[name="pays_traitement"]').fill('Canada (Ontario)')
        g.locator('input[name="pays_stockage"]').fill('Canada')
        g.locator('select[name="lieu"]').select_option('canada')
        g.locator('textarea[name="sous_traitants"]').fill('aucun')
        g.locator('textarea[name="regime_juridique"]').fill('LPRPDE applicable ; protection jugée équivalente pour cet usage.')
        g.locator('input[name="donnees.extraits_dossiers"]').check()
        g.locator('select[name="sensibilite"]').select_option('moyenne')
        g.locator('select[name="entrainement"]').select_option('non')
        g.locator('input[name="mesures.pseudonymisation"]').check()
        g.locator('input[name="mesures.apercu"]').check()
        g.locator('select[name="conclusion"]').select_option('adequate')
        g.locator('input[name="signataire"]').fill('Me Claire DURAND, avocate')
        g.locator('input[name="signer"]').check()
        g.scroll_into_view_if_needed()
        g.screenshot(path=str(sortie / 'P120qd-guide-efvp-1920.png'))
        nav.envoyer(p, '/m56120/loi25/efvp', lambda: g.locator('button[type=submit]').click(), 'la signature de l’évaluation')
        p.evaluate(OUVRIR, 'confidentialite56120')
        from agent import loi25_56120 as Q
        with banc.desk() as d:
            ev = next((x for x in Q.evaluations(d) if x['fournisseur'] == fournisseur), None)
            verifier(ev is not None and ev['statut'] == 'signee' and len(ev['empreinte']) == 64, 'évaluation non signée au registre : %r' % ev)
            verifier(ev['signe_par'] == 'Me Claire DURAND, avocate' and ev['lieu'] == 'canada', 'signature ou lieu incorrects : %r' % ev)
        verifier(p.locator('[data-l25-efvp="%s"][data-statut="signee"]' % ev['id']).count() == 1, 'évaluation signée absente du tableau')
        s.propre('P120qd : évaluation signée')
        # ------------------------------------------------------------------ 3. flux : entente exigée hors du Québec
        f = p.locator('#confidentialite56120 form.l25-flux')
        f.locator('input[name="fournisseur"]').fill(fournisseur)
        f.locator('select[name="usage"]').select_option('ia')
        f.locator('select[name="decision"]').select_option('autorise')
        msg = _refus_attendu(p, '/m56120/loi25/flux', lambda: f.locator('button[type=submit]').click(), 'entente', 'flux sans entente', s)
        verifier('entente écrite' in msg, 'message de l’entente manquante : %r' % msg)
        with banc.desk() as d:
            from agent import data_policy5689 as dp
            verifier(not dp.evaluer(d.c, 'llm', fournisseur, journal=False)['allowed'], 'flux ouvert sans entente écrite')
        en = p.locator('#confidentialite56120 form.l25-entente')
        en.locator('input[name="fournisseur"]').fill(fournisseur)
        en.locator('select[name="objet"]').select_option('communication_hors_quebec')
        en.locator('select[name="efvp"]').select_option(ev['id'])
        en.locator('input[name="reference"]').fill('Dossier du cabinet / entente ZORVAL signée.pdf')
        en.locator('input[name="signee_le"]').fill('2026-12-01')
        en.locator('input[name="clauses.confidentialite"]').check()
        en.locator('input[name="clauses.non_conservation"]').check()
        nav.envoyer(p, '/m56120/loi25/entente', lambda: en.locator('button[type=submit]').click(), 'l’entente écrite')
        p.evaluate(OUVRIR, 'confidentialite56120')
        f = p.locator('#confidentialite56120 form.l25-flux')
        f.locator('input[name="fournisseur"]').fill(fournisseur)
        f.locator('select[name="usage"]').select_option('ia')
        f.locator('select[name="decision"]').select_option('autorise')
        nav.envoyer(p, '/m56120/loi25/flux', lambda: f.locator('button[type=submit]').click(), 'l’autorisation du flux')
        p.evaluate(OUVRIR, 'confidentialite56120')
        verifier(p.locator('[data-l25-flux="%s:ia"][data-ouvert="1"]' % fournisseur).count() == 1, 'flux autorisé non affiché')
        verifier(fournisseur in p.locator('#confidentialite56120 [data-l25-restriction="ia"]').inner_text(), 'restriction IA non mise à jour')
        with banc.desk() as d:
            from agent import data_policy5689 as dp
            verifier(dp.evaluer(d.c, 'llm', fournisseur, journal=False)['allowed'], 'flux autorisé refusé par la politique des données')
            verifier('loi25_flux_non_examine' in dp.evaluer(d.c, 'llm', 'autre_fictif', journal=False)['denial_reasons'], 'un flux non examiné est ouvert')
        tableau = p.locator('[data-l25-flux="%s:ia"]' % fournisseur).locator('xpath=ancestor::table')
        tableau.scroll_into_view_if_needed()
        tableau.screenshot(path=str(sortie / 'P120qd-flux-1920.png'))
        s.propre('P120qd : flux et entente')
        # ------------------------------------------------------------------ 4. incident et demande
        inc = p.locator('#confidentialite56120 form.l25-incident')
        inc.locator('textarea[name="description"]').fill('Courriel envoyé au mauvais destinataire (dossier DOS-001, fictif).')
        inc.locator('select[name="risque"]').select_option('serieux')
        inc.locator('select[name="statut"]').select_option('clos')
        msg = _refus_attendu(p, '/m56120/loi25/incident', lambda: inc.locator('button[type=submit]').click(), 'avis_cai_le', 'incident clos sans avis', s)
        verifier('Commission d’accès à l’information' in msg, 'message de l’avis manquant : %r' % msg)
        inc.locator('select[name="statut"]').select_option('ouvert')
        nav.envoyer(p, '/m56120/loi25/incident', lambda: inc.locator('button[type=submit]').click(), 'l’incident')
        p.evaluate(OUVRIR, 'confidentialite56120')
        verifier(p.locator('#confidentialite56120 [data-l25-a-faire]').count() == 1, 'rappel « À traiter » absent (incident sérieux sans avis)')
        dem = p.locator('#confidentialite56120 form.l25-demande')
        dem.locator('select[name="type"]').select_option('acces')
        dem.locator('input[name="reference"]').fill('DOS-001 / demande fictive')
        nav.envoyer(p, '/m56120/loi25/demande', lambda: dem.locator('button[type=submit]').click(), 'la demande d’accès')
        with banc.desk() as d:
            r = Q.demandes(d)[0]
            from datetime import date, timedelta
            verifier(r['echeance'] == (date.fromisoformat(r['recue_le']) + timedelta(days=30)).isoformat(), 'échéance de 30 jours : %r' % r)
        s.propre('P120qd : incident et demande')
        # ------------------------------------------------------------------ 5. sources et langue
        verifier(p.locator('#langue56120').count() == 1, 'carte « Langue et formats » absente de Paramètres › Cabinet')
        p.evaluate(OUVRIR, 'langue56120')
        verifier('À revérifier' in p.locator('#langue56120').inner_text(), 'point à revérifier de la Charte non signalé')
        s.aller('/parametres?rubrique=recherche#sources-qc56120')
        p.evaluate(OUVRIR, 'sources-qc56120')
        sq = p.locator('#sources-qc56120')
        verifier(sq.count() == 1, 'section « Sources du Québec et du Canada » absente')
        verifier(sq.locator('[data-sqc-source="legisquebec"] [data-sqc-mode="liens"]').count() == 1, 'LégisQuébec n’est pas en liens seulement')
        verifier(sq.locator('[data-sqc-source="canlii"] [data-sqc-mode="liens"]').count() == 1, 'CanLII n’est pas en liens seulement')
        verifier(sq.locator('[data-sqc-canlii="0"]').count() == 1, 'clé CanLII annoncée alors qu’aucune n’est saisie')
        verifier(sq.locator('[data-sqc-legisquebec="ferme"]').count() == 1, 'fonds LégisQuébec non fermé')
        sq.scroll_into_view_if_needed()
        sq.screenshot(path=str(sortie / 'P120qd-sources-1920.png'))
        s.propre('P120qd : sources')
        # ------------------------------------------------------------------ 6. registres des entreprises (dossier)
        s.aller('/dossier?id=DOS-001&vue=juridiction')
        carte = p.locator('#registres-qc56120')
        verifier(carte.count() == 1, 'carte « Registres des entreprises » absente de l’onglet Juridiction')
        fr = carte.locator('form.rqc-form')
        fr.locator('input[name="partie"]').fill('ZORVAL inc.')
        fr.locator('select[name="registre"]').select_option('req')
        fr.locator('input[name="identifiant"]').fill('1100000000')
        fr.locator('input[name="denomination"]').fill('ZORVAL INC.')
        msg = _refus_attendu(p, '/m56120/registres-qc/constat/', lambda: fr.locator('button[type=submit]').click(), 'regime', 'constat sans régime', s)
        verifier('jamais déduit' in msg, 'message du régime : %r' % msg)
        fr.locator('select[name="regime"]').select_option('quebec')
        nav.envoyer(p, '/m56120/registres-qc/constat/', lambda: fr.locator('button[type=submit]').click(), 'le constat de registre')
        carte = p.locator('#registres-qc56120')
        verifier('ZORVAL INC.' in carte.inner_text() and 'Registraire des entreprises du Québec' in carte.inner_text(), 'constat non affiché')
        carte.scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P120qd-registres-1920.png'))
        s.propre('P120qd : registres')
        # ------------------------------------------------------------------ 7. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        for chemin, ident, nom in (('/parametres?rubrique=cabinet#confidentialite56120', 'confidentialite56120', 'confidentialite'),
                                   ('/parametres?rubrique=cabinet#langue56120', 'langue56120', 'langue'),
                                   ('/parametres?rubrique=recherche#sources-qc56120', 'sources-qc56120', 'sources'),
                                   ('/dossier?id=DOS-001&vue=juridiction', 'registres-qc56120', 'registres')):
            s.aller(chemin)
            p.evaluate(OUVRIR, ident)
            p.wait_for_timeout(300)
            verifier(p.locator('#' + ident).count() == 1, '%s absent à 390 px' % ident)
            verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (%s)' % nom)
            largeur = p.evaluate('(id) => document.getElementById(id).getBoundingClientRect().right', ident)
            verifier(largeur <= 391, 'contenu coupé à 390 px (%s : bord droit à %d px)' % (nom, largeur))
            p.locator('#' + ident).screenshot(path=str(sortie / ('P120qd-%s-390.png' % nom)))
        s.propre('P120qd : 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        _droit(banc, 'FR')


PARCOURS = (('P120qd', 'Version Québec (lot QD) : Confidentialité (où vont les données, restrictions), EFVP pas à pas signée, flux ailleurs au Canada '
             'refusé sans entente écrite puis autorisé, incident sérieux non clos sans avis, demande d’accès à 30 jours ; LégisQuébec et CanLII en liens '
             'seulement, aucune clé CanLII ; langue et Charte ; constat de registre refusé sans régime puis enregistré ; 1920 et 390 px', p120qd_quebec),)
