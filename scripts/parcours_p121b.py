"""5.6.121 (lot FA) : parcours P121b du banc ``scripts/parcours-navigateur.py`` — tableau de bord, relevé bancaire et rapprochement.

Vrai navigateur, données fictives, aucun service réel : le relevé est un fichier CSV ou OFX fictif choisi dans la page (aucune banque
contactée). Préparés par les services : une facture émise de DOS-001 (900,00 € TTC) et deux heures validées. Dans le navigateur :
1. Facturation › « Pilotage et banque » : tuiles du tableau de bord, chacune avec sa définition ; temps par dossier ;
2. import d'un relevé CSV (fichier choisi) : trois opérations, aucun règlement enregistré ; le crédit portant le numéro de la facture est
   « Proposé » (certitude forte, motifs) ; un crédit sans facture correspondante n'est rapproché de rien ;
3. « Valider le rapprochement » : la facture est réglée (règlement « BANQUE-… ») ; la trésorerie du dossier montre l'encaissement ;
4. le même relevé importé de nouveau : opérations déjà connues, rien en double ;
5. relevé OFX : lu (opérations nouvelles) ;
6. 390 px : page sans défilement horizontal ; aucune erreur JavaScript, aucune requête hors du banc.
Captures : P121b-pilotage-1920.png, P121b-banque-1920.png, P121b-pilotage-390.png.
"""
from datetime import timedelta
from pathlib import Path
import uuid

import parcours_p121f as F121

ADMIN = F121.ADMIN
MID = 'DOS-001'


def verifier(condition, message):
    F121.verifier(condition, message)


def _preparer(banc):
    from agent import facturation5653 as F, time500
    from agent.facturation5653 import _today
    with banc.desk() as d:
        F121.preparer_cabinet(d, MID)
        today = _today(d)
        time500.add_manual(d, MID, (today - timedelta(days=2)).isoformat(), 120, 'Préparation de l’audience (fictive)', '200', ADMIN[0])
        doc = F.prepare(d, ADMIN[0], ADMIN[1], 'facture', MID, {'sous_type': 'libre', 'date_prestation': (today - timedelta(days=5)).isoformat(),
                                                               'lignes': [{'nature': 'honoraires', 'libelle': 'Consultation (fictive)', 'quantite': '1',
                                                                           'prix_unitaire_ht': '750'}]}, '')
        doc = F.approve(d, ADMIN[0], ADMIN[1], doc['id'], doc['version'])
        doc = F.issue(d, ADMIN[0], ADMIN[1], doc['id'], 'cle-emission-' + uuid.uuid4().hex[:12])
        return doc, today


def _csv(numero, jour):
    j = jour.strftime('%d/%m/%Y')
    return ('Relevé de compte fictif\nDate;Libellé;Débit;Crédit;Référence\n%s;VIR SEPA SAS KERVILAC %s;;900,00;VIR-FICTIF-1\n%s;PRLV FOURNISSEUR FICTIF;45,10;;\n'
            '%s;VIR INCONNU FICTIF;;77,77;\n' % (j, numero, j, j))


def _ofx(jour):
    d = jour.strftime('%Y%m%d') + '120000'
    return ('OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\n\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>EUR<BANKACCTFROM><BANKID>00000<ACCTID>00000FICTIF'
            '</BANKACCTFROM><BANKTRANLIST><STMTTRN><TRNTYPE>CREDIT<DTPOSTED>%s<TRNAMT>12.34<FITID>FIT-FICTIF-1<NAME>VIREMENT FICTIF</STMTTRN></BANKTRANLIST>'
            '</STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>' % d)


def _importer(nav, p, nom, contenu, mime):
    form = p.locator('form[data-api="m5653/fa56121/banque/importer"]')
    form.locator('input[type=file]').set_input_files({'name': nom, 'mimeType': mime, 'buffer': contenu.encode('utf-8')})
    p.wait_for_function("() => (document.querySelector('form[data-api=\"m5653/fa56121/banque/importer\"] input[name=contenu]') || {}).value.length > 20",
                        timeout=10000)
    nav.envoyer(p, '/m5653/fa56121/banque/importer', lambda: form.locator('button[type=submit]').click(), 'l’import du relevé %s' % nom)


def p121b_rapprochement(banc, s):
    nav = F121._nav()
    p = s.page
    sortie = Path(banc.sortie)
    doc, today = _preparer(banc)
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    # ------------------------------------------------------------------ 1. tableau de bord
    # sans période, le tableau part du 1er janvier : le temps fictif d'avant-hier n'y serait pas les deux premiers jours de l'année
    s.aller('/facturation?vue=pilotage&du=%s' % (today - timedelta(days=30)).isoformat())
    tuiles = p.locator('[data-fa121-indicateur]')
    verifier(tuiles.count() >= 5, 'tuiles du tableau de bord absentes (%d)' % tuiles.count())
    verifier(p.locator('[data-fa121-indicateur] .fa121-def').count() == tuiles.count(), 'une tuile sans définition')
    verifier('2 h 00' in p.locator('#fa121-tableau').inner_text(), 'temps par dossier absent du tableau de bord')
    p.locator('#fa121-tableau').screenshot(path=str(sortie / 'P121b-pilotage-1920.png'))
    s.propre('P121b : tableau de bord')
    # ------------------------------------------------------------------ 2. import CSV et proposition
    _importer(nav, p, 'releve-fictif.csv', _csv(doc['number'], today), 'text/csv')
    with banc.desk() as d:
        verifier(d.db.execute('SELECT COUNT(*) FROM fa56121_operations').fetchone()[0] == 3, 'opérations importées')
        verifier(d.db.execute('SELECT COUNT(*) FROM b53_payments').fetchone()[0] == 0, 'un règlement a été enregistré sans validation')
    rang = p.locator('tr[data-fa121-operation]', has_text=doc['number'])
    verifier(rang.count() == 1, 'opération portant le numéro de la facture absente')
    t = rang.inner_text()
    verifier('Proposé : facture %s' % doc['number'] in t and 'forte' in t, 'proposition de rapprochement : %r' % t[:400])
    inconnu = p.locator('tr[data-fa121-operation]', has_text='VIR INCONNU FICTIF')
    verifier('Aucune facture ouverte ne correspond' in inconnu.inner_text(), 'crédit inconnu rapproché : %r' % inconnu.inner_text()[:300])
    p.locator('#fa121-banque').screenshot(path=str(sortie / 'P121b-banque-1920.png'))
    # ------------------------------------------------------------------ 3. valider
    nav.envoyer(p, '/m5653/fa56121/banque/valider', lambda: rang.locator('form[data-api="m5653/fa56121/banque/valider"] button[type=submit]').click(),
                'la validation du rapprochement')
    with banc.desk() as d:
        from agent import facturation5653 as F
        f = F.get(d, doc['id'])
        verifier(f['payment_state'] == 'reglee' and f['payments'][0]['reference'].startswith('BANQUE-'), 'règlement après validation : %r' % f['payments'])
    ligne = p.locator('tr[data-fa121-tresorerie="%s"]' % MID)
    verifier(ligne.count() == 1 and '900,00' in ligne.inner_text().replace(' ', ' ').replace('\xa0', ' '), 'trésorerie du dossier : %r' % (
        ligne.all_inner_texts()[:1],))
    s.propre('P121b : rapprochement validé')
    # ------------------------------------------------------------------ 4. même relevé : aucun doublon
    _importer(nav, p, 'releve-fictif.csv', _csv(doc['number'], today), 'text/csv')
    with banc.desk() as d:
        verifier(d.db.execute('SELECT COUNT(*) FROM fa56121_operations').fetchone()[0] == 3, 'opérations importées deux fois')
    # ------------------------------------------------------------------ 5. relevé OFX
    _importer(nav, p, 'releve-fictif.ofx', _ofx(today), 'application/x-ofx')
    with banc.desk() as d:
        verifier(d.db.execute("SELECT COUNT(*) FROM fa56121_operations WHERE fitid='FIT-FICTIF-1'").fetchone()[0] == 1, 'relevé OFX non lu')
    s.propre('P121b : relevés CSV et OFX')
    # ------------------------------------------------------------------ 6. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/facturation?vue=pilotage')
    p.wait_for_timeout(300)
    verifier(p.evaluate(F121.SANS_DEFILEMENT), 'défilement horizontal (Pilotage, 390 px) : %r' % p.evaluate(F121.TROP_LARGES))
    p.screenshot(path=str(sortie / 'P121b-pilotage-390.png'))
    s.propre('P121b : 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P121b', 'Pilotage et banque : tableau de bord (définitions affichées, temps par dossier), relevé CSV importé sans règlement présumé, '
             'rapprochement proposé (numéro de facture, montant, date) puis validé par l’avocat (règlement BANQUE-…), trésorerie du dossier, relevé '
             're-importé sans doublon, relevé OFX ; 1920 et 390 px', p121b_rapprochement),)
