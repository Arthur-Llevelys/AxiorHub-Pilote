"""5.6.121 (lot CO) : parcours P121l du banc ``scripts/parcours-navigateur.py`` — répartition de la charge et réaffectation en un geste.

Vrai navigateur, données fictives (DOS-001 DURAND, DOS-002 MARTIN, DOS-003 ZORVAL, example.test), aucun service réel, aucun modèle appelé.
Préparés par les services : deux comptes avocats (collaborateur, seconde avocate), trois tâches confiées au collaborateur (dont une en retard),
une échéance inscrite à 3 jours, 2 h 30 de temps validé cette semaine. Dans le navigateur, en administrateur :
1. « Répartition et charge » : seuils d'alerte abaissés (Réglages de la collaboration) ;
2. « Dossiers sans responsable » : DOS-001 et DOS-002 attribués au collaborateur en un geste ; sa ligne affiche 2 dossiers, 3 tâches dont 1 en
   retard, l'échéance à 7 jours, 2 h 30, et des alertes de surcharge ;
3. « Réaffecter des dossiers de … » : DOS-001 confié à la seconde avocate avec ses tâches ouvertes ; journal des réaffectations ; tâches de
   DOS-001 passées à la seconde avocate, celle de DOS-002 restée au collaborateur ;
4. le collaborateur voit la répartition, sans réglages ni réaffectation ;
5. 390 px : page sans défilement horizontal (tableau défilant dans son cadre) ; aucune erreur JavaScript, aucune requête hors du banc.
Captures : P121l-charge-1920.png, P121l-journal-1920.png, P121l-charge-390.png.
"""
from pathlib import Path

COLLAB = 'collaborateur.martin@example.test'
AVOCATE = 'avocate.kervilac@example.test'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _preparer(banc):
    from datetime import timedelta
    from parcours_p121v import compte
    from agent import echeances450, taches5688, time500
    from agent.facturation5653 import _today
    secret = compte(banc, COLLAB, 'Me Collaborateur MARTIN (fictif)')
    compte(banc, AVOCATE, 'Me Avocate KERVILAC (fictive)')
    with banc.desk() as d:
        jour = _today(d)
        echeances450.ensure_schema(d)
        n = d.now()
        d.db.execute('INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)',
                     ('p121l-e1', 'DOS-001', 'conclusions_intime', 'signification', (jour - timedelta(days=20)).isoformat(), (jour + timedelta(days=3)).isoformat(),
                      'confirmee', 'regles', n, n))
        d.db.commit()
        taches = {}
        for titre, mid, ecart in (('Relire les pièces DURAND (fictif)', 'DOS-001', -1), ('Bordereau DURAND (fictif)', 'DOS-001', 5),
                                  ('Note MARTIN (fictive)', 'DOS-002', 4)):
            taches[titre] = taches5688.create(d, {'title': titre, 'matter': mid, 'due': (jour + timedelta(days=ecart)).isoformat(), 'responsable': COLLAB},
                                              'cabinet')['id']
        time500.add_manual(d, 'DOS-001', jour.isoformat(), 150, 'Rédaction (fictive)', '200', COLLAB)
    return secret, taches


def p121l_charge_reaffectation(banc, s):
    nav = _nav()
    p = s.page
    sortie = Path(banc.sortie)
    secret, taches = _preparer(banc)
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    # ------------------------------------------------------------------ 1. seuils abaissés
    s.aller('/repartition')
    reg = p.locator('form[data-co121-reglages]')
    reg.locator('input[name="seuil_dossiers"]').fill('1')
    reg.locator('input[name="seuil_taches"]').fill('2')
    nav.envoyer(p, '/m56121/collab/reglages', lambda: reg.locator('button[type=submit]').click(), 'les réglages')
    verifier(p.locator('input[name="seuil_dossiers"]').input_value() == '1', 'seuil des dossiers non enregistré')
    # ------------------------------------------------------------------ 2. attribution des dossiers sans responsable
    sans = p.locator('details.co121-sans')
    verifier(sans.count() == 1, 'bloc « Dossiers sans responsable » absent')
    sans.locator('summary').click()
    sans.locator('input[name="dossier:DOS-001"]').check()
    sans.locator('input[name="dossier:DOS-002"]').check()
    sans.locator('select[name="vers"]').select_option(COLLAB)
    nav.envoyer(p, '/m56121/collab/reaffecter', lambda: sans.locator('button[type=submit]').click(), 'l’attribution')
    ligne = p.locator('tr[data-co121-personne="%s"]' % COLLAB)
    cellules = ligne.locator('td').all_inner_texts()
    verifier(cellules[0].strip() == '2' and cellules[1].startswith('3') and 'dont 1 en retard' in cellules[1], 'ligne du collaborateur : %r' % cellules)
    verifier(cellules[2].strip().startswith('1') and '2 h 30' in cellules[3], 'échéances ou temps validé : %r' % cellules)
    verifier('co121-surcharge' in (ligne.get_attribute('class') or '') and 'seuil' in cellules[4], 'alertes de surcharge absentes : %r' % cellules)
    p.locator('#co121-charge').screenshot(path=str(sortie / 'P121l-charge-1920.png'))
    s.propre('P121l : attribution')
    # ------------------------------------------------------------------ 3. réaffectation en un geste, avec les tâches
    bloc = p.locator('details.co121-reaffecter[data-co121-de="%s"]' % COLLAB)
    bloc.locator('summary').click()
    bloc.locator('input[name="dossier:DOS-001"]').check()
    bloc.locator('select[name="vers"]').select_option(AVOCATE)
    verifier(bloc.locator('input[name="avec_taches"]').is_checked(), '« avec leurs tâches ouvertes » non coché par défaut')
    nav.envoyer(p, '/m56121/collab/reaffecter', lambda: bloc.locator('button[type=submit]').click(), 'la réaffectation')
    journal = p.locator('#co121-journal').inner_text()
    verifier('DOS-001' in journal and AVOCATE in journal, 'journal des réaffectations : %r' % journal[:400])
    with banc.desk() as d:
        from agent import taches5688
        resp = {t['id']: t['responsable'] for t in taches5688.open_tasks(d)}
        attendu = {taches['Relire les pièces DURAND (fictif)']: AVOCATE, taches['Bordereau DURAND (fictif)']: AVOCATE, taches['Note MARTIN (fictive)']: COLLAB}
        verifier(all(resp.get(k) == v for k, v in attendu.items()), 'responsables des tâches après réaffectation : %r' % resp)
    p.locator('#co121-journal').screenshot(path=str(sortie / 'P121l-journal-1920.png'))
    s.propre('P121l : réaffectation')
    # ------------------------------------------------------------------ 4. le collaborateur : lecture seule de la répartition
    ctx = s.context.browser.new_context(viewport={'width': 1920, 'height': 1080}, locale='fr-FR')
    autre = nav.Session(banc, ctx)
    try:
        from parcours_p121v import connecter
        connecter(autre, COLLAB, secret)
        autre.aller('/repartition')
        q = autre.page
        verifier(q.locator('#co121-charge').count() == 1, 'répartition absente pour le collaborateur')
        verifier(q.locator('#co121-reglages').count() == 0 and q.locator('details.co121-reaffecter').count() == 0,
                 'réglages ou réaffectation proposés au collaborateur')
        autre.propre('P121l : collaborateur')
    finally:
        ctx.close()
    # ------------------------------------------------------------------ 5. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/repartition')
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (Répartition et charge, 390 px)')
    p.screenshot(path=str(sortie / 'P121l-charge-390.png'))
    s.propre('P121l : 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P121l', 'Répartition et charge du cabinet : seuils d’alerte réglés, dossiers sans responsable attribués en un geste, ligne du collaborateur '
             '(dossiers, tâches dont en retard, échéances, temps validé de la semaine, alertes), réaffectation de DOS-001 avec ses tâches journalisée, '
             'vue du collaborateur sans réglages ni réaffectation ; 1920 et 390 px', p121l_charge_reaffectation),)
