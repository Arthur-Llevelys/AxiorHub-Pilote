"""5.6.121 (lot FA) : parcours P121f du banc ``scripts/parcours-navigateur.py`` — onglet « Facturation » du dossier et facture proposée.

Vrai navigateur, données fictives (DOS-001 DURAND, client « SAS KERVILAC (fictive) », example.test), aucun service réel, aucun modèle appelé.
Préparés par les services : fiche du cabinet et du client, un temps validé du mois précédent (proposition « mois écoulé ») et un temps validé
du mois en cours. Dans le navigateur, en administrateur :
1. Paramètres › Cabinet : « Barème des diligences » prérempli, « à confirmer » ; la durée des conclusions passe à 300 minutes, puis
   « Enregistrer et confirmer le barème » : valeurs confirmées ;
2. fiche du dossier, onglet « Facturation » (onglet courant) : carte « Facture prête à relire » (mois écoulé, total calculé par le code),
   en-tête de la convention avec la source de chaque valeur, tableau des éléments (états, totaux) ;
3. « Ajuster » le temps du mois en cours (réduction de 20 €, motif conservé) : montant recalculé, motif affiché ;
4. « Préparer le brouillon » de la carte : un brouillon de facture est inscrit au registre (non numéroté, rien d'émis) ; la carte disparaît ;
5. « Préparer la facture » : le temps ajusté part dans un second brouillon au montant ajusté ; aucun élément n'est facturé deux fois ;
6. diligence du barème « Mise en demeure » : durée préremplie (60 min) par la page, ajoutée par l'avocat → temps validé de 200 € HT ;
7. « Fiche de pré-facturation » : document interne à relire (avertissement) ;
8. 390 px : onglet sans défilement horizontal (les tableaux défilent dans leur cadre) ; aucune erreur JavaScript, aucune requête hors du banc.
Captures : P121f-bareme-1920.png, P121f-onglet-1920.png, P121f-fiche-1920.png, P121f-onglet-390.png.
"""
from datetime import date, timedelta
from pathlib import Path
import uuid

ADMIN = ('cabinet', 'administrateur')
MID = 'DOS-001'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
TROP_LARGES = """() => { const l = Array.from(document.querySelectorAll('body *')).filter((n) => n.getBoundingClientRect().right > window.innerWidth + 1
    || n.scrollWidth > window.innerWidth + 1).filter((n) => !/^(TH|TD|TR|THEAD|TBODY|TABLE)$/.test(n.tagName) && !n.closest('.fa121-defile')).slice(0, 12)
    .map((n) => n.tagName + '.' + String(n.className || '').slice(0, 30) + ' r=' + Math.round(n.getBoundingClientRect().right) + ' sw=' + n.scrollWidth);
    return {sw: document.documentElement.scrollWidth, iw: window.innerWidth, larges: l}; }"""
OUVRIR = """(id) => { let n = document.getElementById(id); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }"""
ENTITE = {'nom': 'Cabinet Valbrune (fictif)', 'barreau': 'Valbrune', 'adresse_ligne1': '3 place du Palais', 'code_postal': '75001', 'ville': 'Valbrune',
          'pays': 'FR', 'siren': '000010017', 'tva': 'FR00000010017', 'email': 'cabinet' + '@' + 'example.test', 'iban': 'FR7600000000000000000000000',
          'regime_cabinet': 'normal', 'categorie_entreprise': 'micro', 'delai_paiement_jours': '30'}
CLIENT = {'nom': 'SAS KERVILAC (fictive)', 'kind': 'professionnel', 'adresse_ligne1': '12 rue des Lilas', 'code_postal': '69001', 'ville': 'Valbrune',
          'country': 'FR', 'siren': '000010025', 'email': 'durand' + '@' + 'example.test'}


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def preparer_cabinet(d, mid=MID, client=None):
    """Fiche du cabinet et du client du dossier (services de la facturation) ; partagé par P121f, P121r et P121b."""
    from agent import facturation5653 as F
    ent = F.entity(d)
    F.save_entity(d, ADMIN[0], ADMIN[1], {**ENTITE, 'version': ent['version']})
    cli = F.client(d, mid)
    F.save_client(d, ADMIN[0], ADMIN[1], mid, {**(client or CLIENT), 'version': cli.get('version') or 0})


def _preparer(banc):
    from agent import facturation56121 as FA, time500
    from agent.facturation5653 import _today
    with banc.desk() as d:
        preparer_cabinet(d)
        today = _today(d)
        mois_precedent = (today.replace(day=1) - timedelta(days=4)).isoformat()
        ancien = time500.add_manual(d, MID, mois_precedent, 90, 'Analyse du bail commercial (fictive)', '200', ADMIN[0])['entry_id']
        courant = time500.add_manual(d, MID, today.isoformat(), 60, 'Rédaction d’une note au client (fictive)', '200', ADMIN[0])['entry_id']
        FA.detecter(d)
    return ancien, courant


def p121f_facturation_dossier(banc, s):
    nav = _nav()
    p = s.page
    sortie = Path(banc.sortie)
    ancien, courant = _preparer(banc)
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    # ------------------------------------------------------------------ 1. barème des diligences
    s.aller('/parametres?rubrique=cabinet#bareme56121')
    p.evaluate(OUVRIR, 'bareme56121')                 # section repliable de Paramètres : ouverte comme le ferait un clic
    section = p.locator('#bareme56121')
    verifier(section.count() == 1, 'section « Barème des diligences » absente de Paramètres › Cabinet')
    verifier('à confirmer' in section.inner_text(), 'valeurs du barème non signalées « à confirmer »')
    libelles = section.locator('input[name$="_libelle"]').evaluate_all('(l) => l.map((x) => x.value)')
    for morceau in ('Mise en demeure', 'Conclusions récapitulatives', 'Audience de plaidoirie (préparation comprise)', 'Déplacement'):
        verifier(morceau in libelles, '« %s » absent du barème : %r' % (morceau, libelles))
    ligne = section.locator('tr[data-fa121-ligne="conclusions"]')
    ligne.locator('input[name$="_minutes"]').fill('300')
    form = section.locator('form[data-api="m5653/fa56121/bareme"]')
    nav.envoyer(p, '/m5653/fa56121/bareme', lambda: form.locator('button[type=submit]').first.click(), 'le barème')
    p.evaluate(OUVRIR, 'bareme56121')
    section = p.locator('#bareme56121')
    verifier('Barème confirmé' in section.inner_text(), 'barème non confirmé après l’enregistrement')
    with banc.desk() as d:
        from agent import facturation56121 as FA
        b = FA.bareme(d)
        verifier(b['confirme'] and next(l for l in b['lignes'] if l['id'] == 'conclusions')['minutes'] == 300, 'barème enregistré : %r' % b['lignes'][:3])
    section.screenshot(path=str(sortie / 'P121f-bareme-1920.png'))
    s.propre('P121f : barème des diligences')
    # ------------------------------------------------------------------ 2. onglet Facturation
    s.aller('/dossier?id=%s&vue=facturation' % MID)
    verifier(p.locator('nav.d79-tabs a[aria-current="page"]').inner_text().strip() == 'Facturation', 'onglet « Facturation » non courant')
    carte = p.locator('[data-fa121-declencheur="mensuel"]')
    verifier(carte.count() == 1, 'carte « Facture prête à relire » (mois écoulé) absente')
    verifier('300,00' in carte.inner_text().replace(' ', ' ').replace('\xa0', ' '), 'total de la carte : %r' % carte.inner_text()[:400])
    verifier(p.locator('.fa121-entete .fa121-source').count() >= 5, 'sources de l’en-tête absentes')
    verifier(p.locator('tr[data-fa121-element="%s"][data-fa121-etat="valide"]' % courant).count() == 1, 'temps du mois en cours absent du tableau')
    # ------------------------------------------------------------------ 3. ajuster
    rangee = p.locator('tr[data-fa121-element="%s"]' % courant)
    rangee.locator('details.fa121-ajuster').evaluate('(d) => { d.open = true; }')
    rangee.locator('select[name="forme"]').select_option('montant')
    rangee.locator('input[name="valeur"]').fill('20')
    rangee.locator('input[name="motif"]').fill('Note courte (geste fictif)')
    nav.envoyer(p, '/m5653/fa56121/ajuster', lambda: rangee.locator('form[data-api="m5653/fa56121/ajuster"] button[type=submit]').click(), 'l’ajustement')
    rangee = p.locator('tr[data-fa121-element="%s"]' % courant)
    t = rangee.inner_text().replace(' ', ' ').replace('\xa0', ' ')
    verifier('180,00' in t and 'Note courte' in t, 'ligne ajustée : %r' % t[:300])
    p.locator('.fa121').screenshot(path=str(sortie / 'P121f-onglet-1920.png'))
    # ------------------------------------------------------------------ 4. préparer le brouillon de la carte
    carte = p.locator('[data-fa121-declencheur="mensuel"]')
    nav.envoyer(p, '/m5653/fa56121/proposition/preparer', lambda: carte.locator('form[data-api="m5653/fa56121/proposition/preparer"] button').click(),
                'le brouillon de la carte')
    verifier(p.locator('[data-fa121-declencheur="mensuel"]').count() == 0, 'la carte reste affichée après la préparation')
    with banc.desk() as d:
        rows = d.db.execute("SELECT source_kind, source_id, document FROM b53_allocations").fetchall()
        verifier([(r[0], r[1]) for r in rows] == [('temps', ancien)], 'réservations après la carte : %r' % [tuple(r) for r in rows])
        doc = d.db.execute('SELECT state, number FROM b53_documents WHERE id=?', (rows[0][2],)).fetchone()
        verifier(doc['state'] == 'brouillon' and doc['number'] is None, 'le brouillon a été émis : %r' % (tuple(doc),))
    # ------------------------------------------------------------------ 5. préparer la facture (temps ajusté)
    form = p.locator('form[data-api="m5653/fa56121/preparer"]')
    nav.envoyer(p, '/m5653/fa56121/preparer', lambda: form.locator('button[type=submit]').click(), 'la facture')
    with banc.desk() as d:
        import json as _json
        rows = {r[1]: r[2] for r in d.db.execute('SELECT source_kind, source_id, document FROM b53_allocations')}
        verifier(set(rows) == {ancien, courant} and len(set(rows.values())) == 2, 'réservations : %r' % rows)
        snap = _json.loads(d.db.execute('SELECT snapshot_json FROM b53_documents WHERE id=?', (rows[courant],)).fetchone()[0])
        verifier(snap['totaux']['ht_cents'] == 18000, 'montant du brouillon ajusté : %r' % snap['totaux'])
    verifier(p.locator('tr[data-fa121-element="%s"][data-fa121-etat="reserve"]' % courant).count() == 1, 'le temps ajusté n’est pas marqué réservé')
    # ------------------------------------------------------------------ 6. diligence du barème
    d_form = p.locator('form[data-api="m5653/fa56121/diligence"]')
    d_form.locator('select[name="ligne"]').select_option('mise_en_demeure')
    p.wait_for_function("() => (document.querySelector('[data-fa121-minutes]') || {}).value === '60'", timeout=5000)
    nav.envoyer(p, '/m5653/fa56121/diligence', lambda: d_form.locator('button[type=submit]').click(), 'la diligence du barème')
    with banc.desk() as d:
        row = d.db.execute("SELECT minutes, amount_cents FROM time500_entries WHERE matter=? AND label LIKE 'Mise en demeure%'", (MID,)).fetchone()
        verifier(row is not None and (row[0], row[1]) == (60, 20000), 'diligence ajoutée : %r' % (tuple(row) if row else None,))
    s.propre('P121f : onglet Facturation')
    # ------------------------------------------------------------------ 7. fiche de pré-facturation
    s.aller('/dossier?id=%s&vue=facturation&fiche=1' % MID)
    fiche = p.locator('.fa121-fiche')
    verifier(fiche.count() == 1 and 'ce n’est pas une facture' in fiche.inner_text(), 'fiche de pré-facturation absente ou sans avertissement')
    fiche.screenshot(path=str(sortie / 'P121f-fiche-1920.png'))
    s.propre('P121f : fiche de pré-facturation')
    # ------------------------------------------------------------------ 8. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/dossier?id=%s&vue=facturation' % MID)
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (onglet Facturation, 390 px) : %r' % p.evaluate(TROP_LARGES))
    p.screenshot(path=str(sortie / 'P121f-onglet-390.png'))
    s.propre('P121f : 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P121f', 'Onglet « Facturation » du dossier : barème des diligences prérempli « à confirmer » puis confirmé (Paramètres › Cabinet), carte '
             '« Facture prête à relire » du mois écoulé (total par le code), en-tête de la convention avec ses sources, ajustement motivé, brouillon '
             'préparé depuis la carte puis facture du temps ajusté (aucune double facturation, rien d’émis), diligence du barème préremplie, fiche de '
             'pré-facturation ; 1920 et 390 px', p121f_facturation_dossier),)
