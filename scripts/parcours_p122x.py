"""5.6.122 (lot HV, HV13) : parcours P122x du banc ``scripts/parcours-navigateur.py`` — « Apprentissage du cabinet ».

Vrai navigateur, données fictives (DOS-001), aucun service réel, aucun modèle. Le banc reçoit une règle du cabinet retenue depuis « À retenir ? »
(fiche posée) et une règle plus ancienne sans fiche. Déroulé :
- « Ce que le logiciel a retenu de vous » : la règle retenue montre son auteur, son champ, sa source et sa date de réexamen ; l'ancienne est
  « À documenter » ; « Compléter la fiche » l'enregistre ;
- « Mémoire des négociations » : un refus noté est « Proposé comme règle du cabinet » : la proposition attend la décision (« À retenir ? ») ;
- 390 px : aucun défilement horizontal.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122x-fiches.png, P122x-390.png.
"""
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122x_apprentissage(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import test_v56122_hv11 as T11
    from agent import learning410, memoire5688
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/dossier?id=DOS-001')   # compte de la session (point de reprise)
    with banc.desk() as d:
        compte = d.db.execute("SELECT owner FROM p57_trail WHERE kind='dossier' ORDER BY at DESC LIMIT 1").fetchone()[0]
        memoire5688.ensure_schema(d)
        learning410.ensure_schema(d)
        ident = memoire5688.proposer_regle(d, compte, 'cabinet', 'Écrire « Maître » en toutes lettres dans les courriers fictifs.', 'corr:p122x', 'corr:p122x')
        if ident:
            memoire5688.decider(d, compte, 'administrateur', ident, 'retenir')
        ancienne = learning410.save_rule(d, 'cabinet', '', 'all', 'style', 'Dater les courriers fictifs en toutes lettres.', 'manual', '')['id']
    s.aller('/ce-que-je-retiens')
    retenue = p.locator('.pm121-pref', has_text='Maître')
    verifier(retenue.count() >= 1 and 'Retenue par' in retenue.first.inner_text() and 'Réexamen le' in retenue.first.inner_text(),
             'P122x : fiche absente de la règle retenue')
    vieille = p.locator('[data-pm121-pref="r:%d"]' % ancienne)
    verifier('À documenter' in vieille.inner_text(), 'P122x : la règle ancienne n’est pas « À documenter »')
    p.locator('.pm121').first.screenshot(path=str(Path(banc.sortie) / 'P122x-fiches.png'))
    vieille.locator('summary', has_text='Compléter la fiche').click()
    vieille.locator('input[name="champ"]').fill('Courriers aux clients')
    vieille.locator('input[name="source"]').fill('Usage du cabinet (réunion fictive)')
    vieille.locator('input[name="reexamen"]').fill('2030-01-01')
    with p.expect_navigation(timeout=15000 * f):
        vieille.locator('button', has_text='Enregistrer la fiche').click()
    vieille = p.locator('[data-pm121-pref="r:%d"]' % ancienne)
    verifier('Réexamen le 2030-01-01' in vieille.inner_text() and 'Courriers aux clients' in vieille.inner_text(), 'P122x : fiche non enregistrée')
    s.propre('fiches des règles')

    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    chemin = '/Dossiers/%s/Contrat fictif P122x.docx' % dossier.name
    (dossier / 'Contrat fictif P122x.docx').write_bytes(T11.docx(T11.V3))
    s.aller('/documents/edit?' + urlencode({'vue': 'negociation', 'path': chemin, 'matter': 'DOS-001'}))
    p.wait_for_selector('[data-ng122-positions] li', timeout=15000 * f)
    p.locator('.ng122-ajout summary').click()
    form = p.locator('[data-ng122-noter]')
    form.locator('select[name="nature"]').select_option('refus')
    form.locator('input[name="sujet"]').fill('Pénalités fictives')
    form.locator('textarea[name="texte"]').fill('Aucune pénalité supérieure à 5 000 € par mois de retard.')
    form.locator('button[type="submit"]').click()
    p.wait_for_function("() => document.querySelector('[data-ng122-positions]').textContent.includes('Pénalités fictives')", timeout=10000 * f)
    pos = p.locator('.ng122-position', has_text='Pénalités fictives')
    pos.locator('summary', has_text='Proposer comme règle du cabinet').click()
    pos.locator('input[name="champ"]').fill('contrats de prestation')
    pos.locator('button', has_text='Proposer').click()
    p.wait_for_function("() => document.querySelector('[data-ng122-etat]').textContent.includes('À retenir')", timeout=10000 * f)
    with banc.desk() as d:
        row = d.db.execute("SELECT texte, etat FROM memoire5688 WHERE fil LIKE 'hv11:%' ORDER BY cree DESC LIMIT 1").fetchone()
        verifier(row is not None and row['etat'] == 'proposee' and '5 000' not in row['texte'], 'P122x : proposition absente, appliquée ou non expurgée')
    s.propre('position proposée comme règle')

    s.aller('/ce-que-je-retiens')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122x : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122x-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    with banc.desk() as d:   # le banc reste propre : les règles d'essai sont retirées
        learning410.set_rule_status(d, ancienne, 'archived')
        for r in d.db.execute("SELECT id FROM business_rules_v410 WHERE instruction LIKE '%courriers fictifs%' AND status='active'").fetchall():
            learning410.set_rule_status(d, r[0], 'archived')
    s.propre('P122x')


PARCOURS = (('P122x', 'Apprentissage du cabinet : fiche des règles (auteur, champ, source, réexamen), règle ancienne « À documenter » complétée, refus de '
                      'négociation proposé comme règle du cabinet (expurgé, en attente de décision), 390 px', p122x_apprentissage),)
