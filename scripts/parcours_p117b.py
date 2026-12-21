"""5.6.117 (lot B) : parcours P117ba et P117bb du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Index local du banc préparé avec trois pièces fictives du dossier DOS-001 (contrat KERVILAC paginé, scan ZORVAL illisible, avenant Word) ; le
faux modèle du banc répond à la revue par des extraits recopiés de la pièce reçue.
- P117ba — Fichiers › Revue : une ligne par document, colonnes « Conseil », « Document non lu » sur le scan ; « Remplir la revue » met le travail
  en file (aucun appel au modèle dans la requête), le travail tourne, les cellules deviennent « Vérifié dans la source » ; « Voir le passage »
  ouvre le volet du dossier avec le passage surligné et « Citation retrouvée » ; correction d'une cellule avec son motif ; 390 px sans
  défilement horizontal ; aucun code interne à l'écran ;
- P117bb — IA en pause : « Remplissage indisponible », aucun bouton « Remplir la revue », aucun travail en file.
"""
import json
from pathlib import Path
import re

DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN/'
CONTRAT = DOSSIER + 'Contrat KERVILAC.pdf'
SCAN = DOSSIER + 'Scan ZORVAL.pdf'
AVENANT = DOSSIER + 'Avenant KERVILAC.docx'
CLAUSE = 'En cas de changement de contrôle, le contrat pourra être résilié avec un préavis de trois mois.'
DUREE = 'Le contrat est conclu pour une durée de cinq ans à compter de sa signature.'
TEXTE_CONTRAT = ('[Page 1]\nContrat de distribution.\nArticle 1 — Objet : distribution exclusive des produits dans la région.\n' + DUREE + '\n'
                 '[Page 2]\nArticle 7 — Changement de contrôle.\n' + CLAUSE + '\nArticle 8 — Prix annuel fixé par avenant.\n')
TEXTE_AVENANT = 'Avenant n° 1.\nLes parties modifient l’article 8 du contrat. Le prix annuel est porté à cent vingt mille euros hors taxes.\n'
CODE_BRUT = r'\b(?:non_lu|a_relire|a_examiner|ocr_necessaire|lecture_partielle|changement_controle|indetermine)\b'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _preparer(banc):
    from agent.index import DocumentIndex
    idx = DocumentIndex(banc.config['state_dir'])
    try:
        for chemin, texte, etag, erreur in ((CONTRAT, TEXTE_CONTRAT, '"c1"', ''), (SCAN, '', '"s1"', 'pdf_scan_ocr_necessaire'),
                                            (AVENANT, TEXTE_AVENANT, '"a1"', '')):
            idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', chemin, etag, '2026-11-20', texte, erreur))
            idx.db.commit()
            if texte:
                idx.put_source('DOS-001', chemin, texte, etag, '2026-11-20', 'document')
    finally:
        idx.db.close()


def _reponse_revue(precedente):
    def reponse(corps):
        for message in corps.get('messages') or []:
            try:
                charge = json.loads(message.get('content') or '')
            except (TypeError, ValueError):
                continue
            if isinstance(charge, dict) and isinstance(charge.get('questions'), list) and 'texte' in charge:
                texte, out = charge['texte'], []
                for q in charge['questions']:
                    if q['id'] == 'changement_controle' and CLAUSE in texte:
                        out.append({'question': q['id'], 'statut': 'trouve', 'reponse': 'Résiliation possible, préavis de trois mois.', 'extrait': CLAUSE})
                    elif q['id'] == 'duree' and DUREE in texte:
                        out.append({'question': q['id'], 'statut': 'trouve', 'reponse': 'Cinq ans.', 'extrait': DUREE})
                    else:
                        out.append({'question': q['id'], 'statut': 'absent', 'reponse': ''})
                return json.dumps({'reponses': out}, ensure_ascii=False)
        return precedente(corps)
    return reponse


def _revue(s):
    s.aller('/dossier?id=DOS-001&vue=fichiers&sous=revue')
    s.page.wait_for_selector('#r117-revue', timeout=20000)


def p117ba_revue(banc, s):
    _preparer(banc)
    banc.modele.reponse = _reponse_revue(banc.modele.reponse)
    s.connecter()
    p = s.page
    _revue(s)
    onglets = p.locator('.d98-sousonglets [role="tab"]')
    verifier([onglets.nth(i).inner_text().strip() for i in range(onglets.count())] == ['Par répertoire', 'Par type', 'Revue'], 'sous-onglets inattendus')
    verifier(p.locator('#d98-sous-revue[aria-selected="true"]').count() == 1, 'sous-onglet « Revue » non sélectionné')
    lignes = p.locator('.r117-table tbody tr')
    verifier(lignes.count() == 3, 'une ligne par document attendue : %d' % lignes.count())
    entetes = p.locator('.r117-table thead th').evaluate_all('ns => ns.map(n => n.textContent.trim())')
    for attendu in ('Document', 'État de lecture', 'Changement de contrôle', 'Durée', 'Résiliation', 'Garantie', 'Montant'):
        verifier(attendu in entetes, 'colonne absente : %s (%s)' % (attendu, entetes))
    scan = p.locator('.r117-table tbody tr', has_text='Scan ZORVAL.pdf')
    verifier('OCR nécessaire' in scan.inner_text() and 'Document non lu' in scan.inner_text(), 'scan illisible mal signalé : %s' % scan.inner_text()[:300])
    verifier('Absent des documents lus' not in scan.inner_text(), '« absent » affiché sur un document illisible')
    appels = banc.modele.nombre()
    with p.expect_response(lambda r: '/api440/m56117/revue/remplir' in r.url) as rep:
        p.locator('.r117-form-remplir button[type=submit]').click()
    verifier(rep.value.status == 200, 'remplissage refusé : %s' % rep.value.text()[:300])
    verifier(banc.modele.nombre() == appels, 'le modèle a été appelé dans la requête web')
    p.wait_for_timeout(900)
    _nav().attendre_calme(p)
    verifier(p.locator('[data-r117-suivi]').count() == 1, 'suivi du remplissage absent après la demande')
    pris = banc.travailler()
    verifier(pris >= 1, 'aucun travail exécuté')
    verifier(banc.modele.nombre() == appels + 2, 'deux pièces lisibles attendues au modèle : %d appels' % (banc.modele.nombre() - appels))
    p.wait_for_timeout(4500)                                 # le suivi relit l'état toutes les 3 s, puis recharge la page
    _nav().attendre_calme(p)
    if p.locator('[data-r117-suivi]').count():
        _revue(s)
    contrat = p.locator('.r117-table tbody tr', has_text='Contrat KERVILAC.pdf')
    verifier(contrat.locator('.r117-c-verifie').count() == 2, 'cellules vérifiées attendues : %s' % contrat.inner_text()[:400])
    verifier('Absent des documents lus' in contrat.inner_text(), 'absence non dite sur une pièce lue en entier')
    texte = p.locator('#r117-revue').inner_text()
    verifier(not re.search(CODE_BRUT, texte), 'code interne à l’écran : %s' % re.findall(CODE_BRUT, texte)[:3])
    s.capture(Path(getattr(banc, 'sortie', '.') or '.') / 'P117ba-revue.png')
    # ---- « Voir le passage » : volet du dossier, passage surligné, libellé du contrôle mécanique
    with p.expect_response(lambda r: '/api440/m56117/citations/passage' in r.url):
        contrat.locator('.r117-c-verifie a.c117-source').first.click()
    p.wait_for_selector('#d79-preview:not([hidden]) mark.c117-mark', timeout=15000)
    volet = p.locator('#d79-preview')
    verifier(CLAUSE in volet.locator('mark.c117-mark').inner_text() or DUREE in volet.locator('mark.c117-mark').inner_text(), 'passage non surligné')
    texte_volet = volet.inner_text()   # 5.6.128 (P1) : paliers « Citation exacte » / « retrouvée à la typographie près »
    verifier(any(x in texte_volet for x in ('Citation exacte', 'Citation retrouvée')), '« Citation exacte » absent du volet')
    verifier(volet.locator('form.c117-valider').count() == 1, 'formulaire « Valider l’argument » absent pour l’avocat')
    s.capture(Path(getattr(banc, 'sortie', '.') or '.') / 'P117ba-passage.png')
    p.locator('[data-d79-close]').click()
    # ---- correction d'une cellule, avec motif
    cel = contrat.locator('td.r117-cel').nth(2)                 # Résiliation
    cel.locator('details.r117-corriger > summary').click()
    cel.locator('textarea[name="reponse"]').fill('Résiliation avec préavis de trois mois (article 7).')
    cel.locator('select[name="etat"]').select_option('verifie')
    cel.locator('textarea[name="extrait"]').fill(CLAUSE)
    cel.locator('input[name="motif"]').fill('Clause relue par l’avocat.')
    with p.expect_response(lambda r: '/api440/m56117/revue/corriger' in r.url) as rep:
        cel.locator('button[type=submit]').click()
    verifier(rep.value.status == 200, 'correction refusée : %s' % rep.value.text()[:300])
    p.wait_for_timeout(900)
    _nav().attendre_calme(p)
    contrat = p.locator('.r117-table tbody tr', has_text='Contrat KERVILAC.pdf')
    verifier('Corrigé par' in contrat.inner_text() and 'Clause relue par l’avocat.' in contrat.inner_text(), 'correction ou motif non affichés')
    with banc.desk() as d:
        n = d.db.execute("SELECT COUNT(*) FROM revue56117_historique WHERE nature='correction'").fetchone()[0]
    verifier(n == 1, 'historique de la correction absent')
    s.propre('revue : remplissage, passage, correction')
    # ---- 390 px : cartes, sans défilement horizontal
    p.set_viewport_size({'width': 390, 'height': 844})
    _revue(s)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px')
    verifier(p.locator('.r117-table thead').evaluate('t => getComputedStyle(t).display') == 'none', 'tableau non replié en cartes à 390 px')
    s.capture(Path(getattr(banc, 'sortie', '.') or '.') / 'P117ba-390.png')
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.propre('revue : 390 px')


def p117bb_pause(banc, s):
    _preparer(banc)
    with banc.desk() as d:
        d.setting('missions567:pause', True)
    s.connecter()
    p = s.page
    _revue(s)
    verifier('Remplissage indisponible' in p.locator('#r117-revue').inner_text(), 'message de pause absent')
    verifier(p.locator('.r117-form-remplir').count() == 0, 'bouton « Remplir la revue » proposé pendant la pause')
    verifier(not banc.travaux('revue56117_remplir'), 'travail mis en file pendant la pause')
    s.capture(Path(getattr(banc, 'sortie', '.') or '.') / 'P117bb-pause.png')
    s.propre('revue : IA en pause')


PARCOURS = (('P117ba', 'Fichiers › Revue : remplissage en arrière-plan, cellules sourcées, passage surligné, correction motivée, 390 px', p117ba_revue),
            ('P117bb', 'Fichiers › Revue : IA en pause, rien n’est lancé et la raison est dite', p117bb_pause))
