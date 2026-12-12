"""5.6.120 (lot PV5) : parcours P120pv5 du banc ``scripts/parcours-navigateur.py`` — de la demande au règlement, IA en pause, à la main.

Vrai navigateur, données fictives (dossier DOS-001, SAS KERVILAC, example.test), aucun service réel : messagerie simulée (faux IMAP de
``tests/fake_imap440``, SMTP interdit), stockage local du banc, aucun modèle appelé (IA en pause pendant tout le parcours).

Préparés par les services (déjà parcourus par P120xa et le test de la mission Conseil) : une mission Prospect validée (lettre de mission,
PDF joint au brouillon) et une mission Conseil dont le projet attend la remise. Dans le navigateur, la carte de la mission (page Missions)
montre « De la demande au règlement » et UN geste à la fois :
- Prospect : « Inscrire l’accord d’honoraires » → lettre de mission inscrite au registre de facturation, « À compléter dans Honoraires et
  facturation » avec le lien ; mentions complétées par l’avocat (services de l’écran Honoraires et facturation) → « Approuver l’accord
  d’honoraires » → preuve de signature saisie dans la carte → accord « Fait » ;
- Conseil : « Déclarer la version remise » (preuve) → version remise conservée et inscrite au registre des remises ; forfait en jalon prévu →
  « Rendre le forfait facturable » → « Préparer la facture » → lien vers le brouillon dans Honoraires et facturation (écran ouvert) ;
  émission et règlement par l’avocat (services de Honoraires et facturation) → « Règlement : Fait », engagements restants affichés ;
- 390 px : carte et suite sans défilement horizontal.
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours.
Captures : P120pv5-prospect-1920.png, P120pv5-accord-1920.png, P120pv5-conseil-1920.png, P120pv5-facturation-1920.png, P120pv5-regle-1920.png,
P120pv5-390.png.
"""
from datetime import date
import hashlib
import json
from pathlib import Path
import uuid

import parcours_p109h as H
import parcours_p120x as X

ADMIN = ('cabinet', 'administrateur')
MID = 'DOS-001'
DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN'
CONTRAT = DOSSIER + '/10_Pieces/CGV KERVILAC (client).docx'
CLAUSES = ['CONDITIONS GÉNÉRALES DE VENTE', 'Article 1 – Objet : les présentes conditions générales de vente régissent les ventes de la société KERVILAC.',
           'Article 2 – Prix : les prix sont payables à trente jours.', 'Article 3 – Livraison : les délais sont indicatifs.']
ENTITE = {'nom': 'Cabinet Valbrune (fictif)', 'barreau': 'Valbrune', 'adresse_ligne1': '3 place du Palais', 'code_postal': '75001', 'ville': 'Valbrune',
          'pays': 'FR', 'siren': '000010017', 'tva': 'FR00000010017', 'email': 'cabinet@example.test', 'iban': 'FR7600000000000000000000000',
          'regime_cabinet': 'normal', 'categorie_entreprise': 'micro', 'delai_paiement_jours': '30'}
CLIENT = {'nom': 'SAS KERVILAC (fictive)', 'kind': 'professionnel', 'adresse_ligne1': '12 rue des Lilas', 'code_postal': '69001', 'ville': 'Valbrune',
          'country': 'FR', 'siren': '000010025', 'email': 'durand@example.test'}


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _texte(p, sel):
    return p.evaluate('(s) => (document.querySelector(s) || {}).innerText || ""', sel)


def _cle():
    return uuid.uuid4().hex


def _retenir(d, carte):
    from agent import modeles_mission56120 as MM
    qs = [q for q in carte['modele120']['manque']['questions'] if q['proposition'] is not None]
    if not qs:
        return carte
    return MM.repondre(d, ADMIN[0], ADMIN[1], carte['id'], carte['modele120']['revision'], {q['champ']: {'retenir': True} for q in qs})


def _preparer(banc):
    """Missions préparées par les services, IA en pause : Prospect validée, Conseil en attente de la remise."""
    from agent import facturation5653 as F, modele_docx56109 as M, modeles_mission56120 as MM, questionnaire56117 as Q, trames56117 as T
    f = banc.cloud / CONTRAT.lstrip('/')
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(T.paquet(T._document([T._p(x) for x in CLAUSES])))
    with banc.desk() as d:
        d.setting('missions567:pause', True)
        X._preparer_cabinet(d)
        for t in ('lettre_mission',):
            m = Q.importer_trame(d, ADMIN, t, _cle())['modele']
            M.valider(d, ADMIN[0], ADMIN[1], {'valider_modele': True}, m['id'], M.modele(d, m['id'])['sha256'], _cle())
        m = MM.importer_trame_contrat(d, ADMIN[0], ADMIN[1], _cle())
        M.valider(d, ADMIN[0], ADMIN[1], {'valider_modele': True}, m['id'], M.modele(d, m['id'])['sha256'], _cle())
        F.save_entity(d, *ADMIN, ENTITE)
        F.save_client(d, *ADMIN, MID, CLIENT)
        cle = hashlib.sha256(b'courriel-prospect-p120pv5').hexdigest()
        rapports = Path(d.c['state_dir']) / 'reports'
        rapports.mkdir(exist_ok=True)
        (rapports / (cle + '.json')).write_text(json.dumps({'sender': 'durand@example.test', 'subject': 'Refonte de nos conditions générales de vente',
                                                            'message_id': '<demande-p120pv5@example.test>'}), encoding='utf-8')
        c = MM.lancer(d, ADMIN[0], ADMIN[1], {'modele': 'prospect', 'request_key': _cle(), 'dossier': MID, 'origine': 'courriel', 'context': {'mail_key': cle}})
        c = MM.repondre(d, ADMIN[0], ADMIN[1], c['id'], c['modele120']['revision'], {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        c = _retenir(d, c)
        manque = {q['champ'] for q in c['modele120']['manque']['questions']}
        reponses = {k: v for k, v in (('client_adresse', '12 rue des Lilas, Valbrune'), ('avocat_nom', 'Maître Claire DURAND'), ('client_nom', 'SAS KERVILAC'),
                                      ('cabinet_nom', 'Cabinet Valbrune')) if k in manque}
        c = MM.repondre(d, ADMIN[0], ADMIN[1], c['id'], c['modele120']['revision'], reponses)
        verifier(c['modele120']['etat'] == 'a_valider', 'Prospect non prête : %s' % [(x['id'], x['etat'], x['message']) for x in c['modele120']['etapes']])
        prospect = MM.valider(d, ADMIN[0], ADMIN[1], c['id'], c['modele120']['empreinte'])['id']
        c = MM.lancer(d, ADMIN[0], ADMIN[1], {'modele': 'conseil', 'request_key': _cle(), 'dossier': MID, 'origine': 'dossier', 'documents': [CONTRAT],
                                               'instruction': 'Refonte des CGV de KERVILAC : clause de prix à revoir'})
        c = _retenir(d, c)
        c = MM.repondre(d, ADMIN[0], ADMIN[1], c['id'], c['modele120']['revision'], {'client_nom': 'SAS KERVILAC', 'position_client': 'Vendeur ou prestataire',
                                                                                    'niveau': 'Standard', 'points_prioritaires': 'Pénalités de retard',
                                                                                    'droit_applicable': 'Droit français'})
        c = _retenir(d, c)
        verifier(c['modele120']['etat'] == 'geste', 'Conseil : la remise n’attend pas le geste : %s' % [(x['id'], x['etat'], x['message']) for x in c['modele120']['etapes']])
        return prospect, c['id']


def _ouvrir(s, ident, delai):
    p = s.page
    s.aller('/missions#mission-' + ident)
    p.reload(wait_until='load')          # même adresse à l'ancre près : sans rechargement, la carte resterait celle du dernier geste
    ligne = '#mission567-list li[data-mission-id="%s"] .mission115-choisir' % ident
    detail = '#mission115-detail .mission567-card[data-mission-id="%s"] .mm120-carte' % ident
    p.wait_for_selector(ligne, state='attached', timeout=delai)
    p.wait_for_timeout(400)
    if not p.locator(detail).count():
        p.locator(ligne).scroll_into_view_if_needed()
        p.locator(ligne).click()
    p.wait_for_selector(detail + ' .mm120-suite', timeout=delai)
    return detail


def _geste(p, detail, code, delai, preuve=None):
    sel = detail + ' .mm120-suite [data-geste="%s"]' % code
    verifier(p.locator(sel).count() >= 1, 'geste « %s » absent de la suite : %r' % (code, _texte(p, detail + ' .mm120-suite')[:1200]))
    if preuve is not None:
        p.locator(detail + ' .mm120-geste-suite[data-geste="%s"] input' % code).fill(preuve)
        bouton = p.locator(detail + ' .mm120-geste-suite[data-geste="%s"] button' % code).first
    else:
        bouton = p.locator(sel).first
    with p.expect_response(lambda r: '/m56120/mm/gestion' in r.url, timeout=delai) as rep:
        bouton.click()
    X._reponse_ok(rep.value, 'geste %s' % code)
    p.wait_for_timeout(400)
    return rep.value.json()


def _etape(out, code):
    return next(e for e in out['modele120']['continuite']['etapes'] if e['code'] == code)


def p120pv5_continuite(banc, s):
    from agent import facturation5653 as F, modeles_mission56120 as MM
    p = s.page
    sortie = Path(banc.sortie)
    delai = int(30000 * _facteur())
    with X.Messagerie(banc) as mel:
        prospect, conseil = _preparer(banc)
        depots = mel.depots()
        # ------------------------------------------------------------------ 1. Prospect : la suite, l'accord d'honoraires
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        detail = _ouvrir(s, prospect, delai)
        texte = _texte(p, detail + ' .mm120-suite')
        for morceau in ('De la demande au règlement', 'Demande', 'Transmission', 'Accord d’honoraires', 'Facturation selon l’accord et les diligences',
                        'Règlement', 'Engagements restants', 'rien n’est envoyé'):
            verifier(morceau in texte, '« %s » absent de la suite : %r' % (morceau, texte[:1500]))
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Prospect, 1920 px)')
        p.evaluate('(s) => document.querySelector(s)?.scrollIntoView({block: "start"})', detail + ' .mm120-suite')
        s.capture(sortie / 'P120pv5-prospect-1920.png')
        out = _geste(p, detail, 'accord', delai)
        accord = _etape(out, 'accord')
        verifier(accord['etat'] == 'en_cours' and 'À compléter dans Honoraires et facturation' in accord['detail'], 'accord : %s' % accord)
        p.wait_for_selector(detail + ' .mm120-suite li[data-etape="accord"] a.mm120-lien', timeout=delai)
        verifier('/facturation?document=' in (p.locator(detail + ' .mm120-suite li[data-etape="accord"] a.mm120-lien').get_attribute('href') or ''),
                 'lien vers Honoraires et facturation absent')
        s.propre('Prospect : accord inscrit au registre de facturation, à compléter')
        with banc.desk() as d:                     # l'avocat complète les mentions de la lettre dans Honoraires et facturation
            a = MM._accord(d, MID)
            doc = F.get(d, a['id'])
            manquants = set(F._report(d, doc)['variables_manquantes']) - {'signature_avocat', 'signature_client', 'date_acceptation'}
            maj = F.update(d, *ADMIN, doc['id'], {'textes': {k: 'Mention fictive convenue (%s)' % k for k in manquants}}, doc['version'])
            reste = F._report(d, maj)['bloquants']
            verifier(not reste, 'mentions encore à compléter après la saisie de l’avocat : %s (état %s, manquants saisis %s)' % (reste, maj['state'], sorted(manquants)))
        detail = _ouvrir(s, prospect, delai)
        _geste(p, detail, 'accord', delai)
        out = _geste(p, detail, 'signature', delai, preuve='Lettre de mission signée reçue par courriel (fictif)')
        verifier(_etape(out, 'accord')['etat'] == 'fait', 'accord non signé : %s' % _etape(out, 'accord'))
        p.wait_for_function('(s) => /Signée \\(preuve/.test((document.querySelector(s) || {}).innerText || "")', arg=detail + ' .mm120-suite', timeout=delai)
        s.capture(sortie / 'P120pv5-accord-1920.png')
        s.propre('Prospect : accord approuvé puis signé (preuve)')

        # ------------------------------------------------------------------ 2. Conseil : version remise, forfait facturable, facture préparée
        detail = _ouvrir(s, conseil, delai)
        verifier(p.locator(detail + ' .mm120-remise').count() == 1, 'formulaire de la version remise absent')
        p.fill(detail + ' .mm120-remise input', 'Remis au client par courriel (fictif)')
        with p.expect_response(lambda r: '/m56120/mm/remise' in r.url, timeout=delai * 2) as rep:
            p.click(detail + ' .mm120-declarer')
        X._reponse_ok(rep.value, 'remise')
        out = rep.value.json()
        verifier(_etape(out, 'remise')['etat'] == 'fait' and 'registre des remises' in _etape(out, 'remise')['detail'], 'remise : %s' % _etape(out, 'remise'))
        verifier(_etape(out, 'accord')['etat'] == 'fait', 'l’accord signé ne suit pas la mission Conseil')
        p.wait_for_selector(detail + ' .mm120-suite [data-geste="jalon_atteint"]', timeout=delai)
        out = _geste(p, detail, 'jalon_atteint', delai)
        out = _geste(p, detail, 'facture', delai)
        fac = _etape(out, 'facturation')
        verifier(fac['etat'] == 'en_cours' and fac['href'].startswith('/facturation?document='), 'facture : %s' % fac)
        p.wait_for_selector(detail + ' .mm120-suite li[data-etape="facturation"] a.mm120-lien', timeout=delai)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Conseil, 1920 px)')
        p.evaluate('(s) => document.querySelector(s)?.scrollIntoView({block: "start"})', detail + ' .mm120-suite')
        s.capture(sortie / 'P120pv5-conseil-1920.png')
        s.propre('Conseil : remise conservée, forfait facturable, facture en brouillon')
        lien = p.locator(detail + ' .mm120-suite li[data-etape="facturation"] a.mm120-lien').get_attribute('href')
        prefixe = banc.url[len(banc.origine):]
        reponse = s.aller(lien[len(prefixe):] if prefixe and lien.startswith(prefixe) else lien)
        verifier(reponse is None or reponse.ok, 'Honoraires et facturation ne s’ouvre pas (HTTP %s)' % (reponse.status if reponse else '?'))
        s.capture(sortie / 'P120pv5-facturation-1920.png')
        s.propre('Honoraires et facturation : brouillon ouvert depuis la carte')

        # ------------------------------------------------------------------ 3. émission et règlement par l'avocat, puis la suite à jour
        with banc.desk() as d:
            fid = fac['href'].split('document=')[1]
            b = F.get(d, fid)
            appr = F.approve(d, *ADMIN, b['id'], b['version'])
            facture = F.issue(d, *ADMIN, appr['id'], _cle())
            ttc = facture['snapshot']['totaux']['ttc_cents']
            F.record_payment(d, *ADMIN, facture['id'], '%d.%02d' % divmod(ttc, 100), date.today().isoformat(), 'virement', 'VIR-KERVILAC-P120PV5')
        detail = _ouvrir(s, conseil, delai)
        texte = _texte(p, detail + ' .mm120-suite')
        verifier('Facture %s émise' % facture['number'] in texte and 'Facture %s réglée' % facture['number'] in texte, 'facture et règlement absents : %r' % texte[:1500])
        verifier('Engagements restants (' in texte and 'diligence(s) de préfacturation' in texte, 'engagements restants absents : %r' % texte[:1500])
        p.evaluate('(s) => document.querySelector(s)?.scrollIntoView({block: "start"})', detail + ' .mm120-suite')
        s.capture(sortie / 'P120pv5-regle-1920.png')
        s.propre('Conseil : facture émise et réglée, engagements restants')

        # ------------------------------------------------------------------ 4. 390 px
        p.set_viewport_size({'width': 390, 'height': 1600})
        detail = _ouvrir(s, conseil, delai)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        p.evaluate('(s) => document.querySelector(s)?.scrollIntoView({block: "start"})', detail + ' .mm120-suite')
        s.capture(sortie / 'P120pv5-390.png')
        s.propre('Suite de la mission à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        verifier(mel.depots() == depots, 'un dépôt de messagerie a eu lieu pendant la gestion (%d → %d)' % (depots, mel.depots()))
        verifier(not mel.FakeIMAP.folders.get('Sent'), 'un message a été envoyé')
        with banc.desk() as d:
            verifier(d.settings('missions567:pause', False), 'l’IA n’est plus en pause')


PARCOURS = (('P120pv5', 'De la demande au règlement (PV5), IA en pause, à la main : accord d’honoraires inscrit puis signé, version remise conservée au '
             'registre des remises, forfait rendu facturable, facture préparée et ouverte dans Honoraires et facturation, émise et réglée, engagements '
             'restants ; 1920 et 390 px, aucun hôte extérieur', p120pv5_continuite),)
