"""5.6.117 (lot H) : parcours P117ha et P117hb du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Stockage du banc : dossier local ; DOS-001 reçoit des conclusions fictives (Word, bordereau de sept pièces dont « 1 bis », une pièce regroupée
« courriels des 2, 5 et 9 mars 2025 », une pièce ambiguë, une manquante, une note interne) et les fichiers des pièces (PDF, courriels .eml).
- P117ha — Missions › assistant, dossier DOS-001 : « Est-ce que tu peux préparer les pièces au soutien des conclusions devant le Conseil de
  prud'hommes ? » → carte « Pièces au soutien des conclusions » (aucune mission de rédaction) → derniers actes proposés → « Lire le bordereau »
  → tableau à valider (trouvée, doute, manquante, exclue) ; « Valider » refusé tant qu'un doute reste ; choix du fichier ; validation ; question
  « Sous quel format souhaitez-vous recevoir les 5 pièces du bordereau ? » (trois choix, recommandé coché) ; « Préparer les pièces » ; travail
  exécuté par le banc ; compte rendu ; fichiers vérifiés sur le disque (nombre de pages, signets, tampon, pagination, bordereau, compte rendu),
  originaux intacts, « Préparer la communication » et « Signer… » présents ; aucun code interne à l'écran.
- P117hb — même carte à 390 px en thème sombre : tableau lisible sans défilement horizontal, boutons visibles ; capture.
"""
from email.message import EmailMessage
import hashlib
import io
from pathlib import Path
import re
import zipfile

DOSSIER = 'Dossiers/DOS-001 - DURAND c. MARTIN'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'
DEMANDE = 'Est-ce que tu peux préparer les pièces au soutien des conclusions devant le Conseil de prud\'hommes ?'
BORDEREAU = [('1', 'Contrat de travail du 3 janvier 2020'), ('1 bis', 'Avenant au contrat de travail'), ('2', 'Bulletins de salaire 2024'),
             ('3', 'Courriels des 2, 5 et 9 mars 2025'), ('4', 'Attestation de M. MARTIN'), ('5', 'Note sur les heures supplémentaires'),
             ('6', 'Attestation Pôle emploi')]


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _pdf(*lignes, pages=1):
    from agent import pieces56117 as P
    from agent._vendor import pypdf
    brut = P.pdf_texte([(False, 11.0, l) for l in lignes])
    w = pypdf.PdfWriter()
    for _ in range(pages):
        for pg in pypdf.PdfReader(io.BytesIO(brut)).pages:
            w.add_page(pg)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def _courriel(jour):
    m = EmailMessage()
    m['From'] = 'Service RH <rh@example.test>'
    m['To'] = 'durand@example.test'
    m['Subject'] = 'Planning du %d mars 2025' % jour
    m.set_content('Planning modifié, heures supplémentaires (fictif).')
    return bytes(m)


def preparer(banc):
    """Acte et pièces fictifs dans DOS-001 (une seule fois par banc) ; rend la racine du dossier et les empreintes des originaux."""
    racine = Path(banc.cloud) / DOSSIER
    fichiers = {
        'Actes/Conclusions DURAND 2026-11-20.docx': _nav().docx_fictif(
            'CONSEIL DE PRUD’HOMMES DE VALBRUNE', 'RG n° 25/00123', 'CONCLUSIONS POUR Monsieur Paul DURAND', 'CONTRE la société ZORVAL',
            'Le salarié produit son contrat (pièce n° 1).', 'Sous toutes réserves', 'Fait à Valbrune, le 20 novembre 2026',
            'BORDEREAU DES PIÈCES COMMUNIQUÉES', *['Pièce n° %s : %s' % x for x in BORDEREAU]),
        'Pièces/01 - Contrat de travail 03-01-2020.pdf': _pdf('CONTRAT DE TRAVAIL fictif', pages=2),
        'Pièces/01 bis - Avenant au contrat.pdf': _pdf('AVENANT fictif'),
        'Pièces/02 - Bulletins de salaire 2024.pdf': _pdf('BULLETINS DE SALAIRE 2024 fictifs', pages=3),
        'Courriels/Courriel planning 2025-03-02.eml': _courriel(2),
        'Courriels/Courriel planning 2025-03-05.eml': _courriel(5),
        'Courriels/Courriel planning 2025-03-09.eml': _courriel(9),
        'Attestations/Attestation MARTIN.pdf': _pdf('ATTESTATION de M. MARTIN (fictive)'),
        'Attestations/Attestation MARTIN signée.pdf': _pdf('ATTESTATION signée de M. MARTIN (fictive)'),
        'Notes/05 - Note interne heures supplementaires.pdf': _pdf('Note interne fictive'),
    }
    for rel, data in fichiers.items():
        f = racine / rel
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
    return racine, {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in racine.rglob('*') if p.is_file() and 'Pièces – ' not in str(p)}


def _carte(p):
    return p.locator('#ws-ai-current .mission567-card .p117h').first


def _demander(banc, s, largeur=1440, hauteur=950):
    p = s.page
    p.set_viewport_size({'width': largeur, 'height': hauteur})
    s.connecter()
    s.aller('/missions')
    p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 3', timeout=15000)
    p.select_option('#ws-ai-matter', 'DOS-001')
    p.fill('#ws-ai-question', DEMANDE)
    with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
        p.click('#ws-ai-send')
    verifier(rep.value.ok, 'demande refusée (HTTP %d)' % rep.value.status)
    p.wait_for_selector('#ws-ai-current .mission567-card .p117h .p117h-actes', timeout=20000)
    return p


def _lire_tableau(p):
    carte = _carte(p)
    texte = carte.inner_text()
    verifier('Conclusions DURAND 2026-11-20.docx' in texte, 'acte du dossier non proposé : %s' % texte[:300])
    with p.expect_response(lambda r: '/m56117/pieces/demandes/' in r.url and r.request.method == 'POST'):
        carte.locator('button', has_text='Lire le bordereau').click()
    p.wait_for_selector('#ws-ai-current .p117h-lignes .p117h-ligne', timeout=20000)
    return _carte(p)


def p117ha(banc, s):
    from agent._vendor import pypdf
    racine, originaux = preparer(banc)
    p = _demander(banc, s)
    with banc.desk() as d:
        verifier(not d.db.execute("SELECT 1 FROM sqlite_master WHERE name='missions_v567'").fetchone() or
                 not d.db.execute('SELECT COUNT(*) FROM missions_v567').fetchone()[0], 'une mission de rédaction a été créée')
    titre = p.locator('#ws-ai-current .mission567-card .mission567-state').inner_text()
    verifier('Pièces au soutien des conclusions' in titre, 'carte non reconnue : %s' % titre)
    carte = _lire_tableau(p)
    # 5.6.134 (essai 13) : la carte ne doit jamais être blanche pendant une mise à jour ; chaque passage à vide est compté
    p.evaluate('() => { window.vides134 = 0; new MutationObserver(() => { const c = document.querySelector("#ws-ai-current .p117h-corps"); '
               'if (!c || !c.textContent.trim()) window.vides134++; }).observe(document.querySelector("#ws-ai-current"), {childList: true, subtree: true}); }')
    etats = {}
    for i in range(carte.locator('.p117h-ligne').count()):
        li = carte.locator('.p117h-ligne').nth(i)
        etats[li.locator('h4').inner_text().split(' – ')[0]] = li.get_attribute('data-etat')
    verifier(etats == {'Pièce n° 1': 'trouvee', 'Pièce n° 1 bis': 'trouvee', 'Pièce n° 2': 'trouvee', 'Pièce n° 3': 'trouvee', 'Pièce n° 4': 'doute',
                       'Pièce n° 5': 'exclue', 'Pièce n° 6': 'manquante'}, 'états du tableau inattendus : %s' % etats)
    verifier('3 documents' in carte.inner_text() or carte.locator('.p117h-ligne[data-rang="4"] .p117h-fichiers li').count() == 3, 'pièce regroupée : trois courriels attendus')
    verifier(not re.search(CODE_BRUT, carte.inner_text()), 'code interne à l’écran : %s' % carte.inner_text()[:300])
    s.capture(Path(banc.sortie) / 'P117ha-tableau.png')
    from parcours_p117v import CONTRASTE
    c = p.evaluate(CONTRASTE, '#ws-ai-current .p117h-entete')
    verifier(c is not None and c >= 4.5, 'texte de la carte illisible : contraste %s' % c)
    carte.locator('button', has_text='Valider le tableau').click()
    p.wait_for_function('() => /pièce en doute/.test(document.querySelector("#ws-ai-current .p117h-statut").textContent)', timeout=10000)
    verifier(not list(racine.glob('Pièces – *')), 'des fichiers ont été produits avant la validation')
    doute = carte.locator('.p117h-ligne[data-etat="doute"]')
    with p.expect_response(lambda r: r.url.endswith('/modifier')):
        doute.locator('button', has_text='signée').click()
    p.wait_for_selector('#ws-ai-current .p117h-ligne[data-rang="5"][data-etat="trouvee"]', timeout=10000)
    with p.expect_response(lambda r: r.url.endswith('/valider')):
        _carte(p).locator('button', has_text='Valider le tableau').click()
    p.wait_for_selector('#ws-ai-current .p117h-format', timeout=10000)
    carte = _carte(p)
    question = carte.locator('.p117h-format legend').inner_text()
    verifier(question == 'Sous quel format souhaitez-vous recevoir les 5 pièces du bordereau ?', 'question du format : %s' % question)
    choix = [carte.locator('.p117h-format label').nth(i).inner_text() for i in range(carte.locator('.p117h-format label').count())]
    verifier(len(choix) == 3 and 'PDF séparés et dossier fusionné (recommandé)' in choix[0] and 'PDF séparés uniquement' in choix[1] and 'Un seul PDF' in choix[2],
             'trois choix attendus : %s' % choix)
    verifier(carte.locator('.p117h-format input[value="separes_et_fusionne"]').is_checked(), 'le choix recommandé n’est pas proposé par défaut')
    s.capture(Path(banc.sortie) / 'P117ha-format.png')
    with p.expect_response(lambda r: r.url.endswith('/produire')) as rep:
        carte.locator('button', has_text='Préparer les pièces').click()
    verifier(rep.value.status == 202, 'lancement : HTTP %d' % rep.value.status)
    verifier(banc.travailler() >= 1, 'le travail de préparation n’a pas été exécuté')
    p.wait_for_selector('#ws-ai-current .p117h-crees', timeout=20000)
    carte = _carte(p)
    texte = carte.inner_text()
    for attendu in ('Pièces préparées', 'Pièces produites (5)', 'Pièces manquantes, à fournir (1)', 'Pièces exclues (1)', 'Rien n’a été envoyé ni déposé'):
        verifier(attendu in texte, '« %s » absent du compte rendu affiché' % attendu)
    verifier(carte.locator('a', has_text='Préparer la communication').count() == 1, 'lien « Préparer la communication » absent')
    verifier(carte.locator('button', has_text='Signer').count() == 1, 'bouton « Signer… » absent')
    verifier(not re.search(CODE_BRUT, texte), 'code interne à l’écran : %s' % texte[:300])
    verifier(p.evaluate('() => window.vides134') == 0, 'la carte a été blanche %s fois pendant ses mises à jour' % p.evaluate('() => window.vides134'))
    s.capture(Path(banc.sortie) / 'P117ha-resultat.png')
    # fichiers produits, vérifiés sur le disque du banc
    sorties = list(racine.glob('Pièces – *'))
    verifier(len(sorties) == 1 and sorties[0].name == 'Pièces – Conclusions du 20 novembre 2026', 'dossier de sortie : %s' % [x.name for x in sorties])
    sortie = sorties[0]
    noms = sorted(x.name for x in sortie.glob('*.pdf'))
    for nom in ('Pièce 01 - Contrat de travail du 3 janvier 2020.pdf', 'Pièce 01 bis - Avenant au contrat de travail.pdf', 'Pièce 03 - Courriels des 2, 5 et 9 mars 2025.pdf'):
        verifier(nom in noms, '%s absent : %s' % (nom, noms))
    trois = pypdf.PdfReader(str(sortie / 'Pièce 03 - Courriels des 2, 5 et 9 mars 2025.pdf'))
    verifier(len(trois.pages) == 3 and 'PIÈCE N° 3' in trois.pages[0].extract_text(), 'pièce 3 : trois pages et tampon attendus')
    fusion = pypdf.PdfReader(str(next(sortie.glob('*dossier complet.pdf'))))
    pages = 2 + 1 + 3 + 3 + 1
    verifier(len(fusion.pages) == pages + 5, 'dossier fusionné : %d pages au lieu de %d' % (len(fusion.pages), pages + 5))
    verifier('Page 1 / %d' % len(fusion.pages) in fusion.pages[0].extract_text(), 'pagination continue absente')
    signets = [o.title for o in fusion.outline if not isinstance(o, list)]
    verifier([t.split(' – ')[0] for t in signets] == ['Pièce n° 1', 'Pièce n° 1 bis', 'Pièce n° 2', 'Pièce n° 3', 'Pièce n° 4'], 'signets : %s' % signets)
    b = zipfile.ZipFile(next(sortie.glob('Bordereau*.docx'))).read('word/document.xml').decode()
    verifier('1 bis' in b and 'Attestation Pôle emploi' in b, 'bordereau Word incomplet')
    verifier(list(sortie.glob('Bordereau*.pdf')), 'bordereau PDF absent')
    cr = (sortie / 'Compte rendu de préparation.txt').read_text(encoding='utf-8')
    verifier('PIÈCES MANQUANTES (à fournir) (1)' in cr and 'SHA-256' in cr, 'compte rendu incomplet')
    verifier({x: hashlib.sha256(x.read_bytes()).hexdigest() for x in originaux} == originaux, 'un original a été modifié')
    s.propre('pièces au soutien des conclusions')


def p117hb(banc, s):
    preparer(banc)
    p = _demander(banc, s, 390, 844)
    p.evaluate("() => { document.documentElement.dataset.theme = 'dark'; }")
    _lire_tableau(p)
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px')
    largeur = p.evaluate('() => { const c = document.querySelector("#ws-ai-current .p117h"); return c ? c.scrollWidth - c.clientWidth : -1; }')
    verifier(largeur <= 1, 'la carte déborde à 390 px (%s px)' % largeur)
    bouton = p.locator('#ws-ai-current .p117h button', has_text='Valider le tableau')
    bouton.scroll_into_view_if_needed()
    verifier(bouton.is_visible(), '« Valider le tableau » invisible à 390 px')
    from parcours_p117v import CONTRASTE
    for sel in ('#ws-ai-current .p117h-entete', '#ws-ai-current .p117h-titre', '#ws-ai-current .p117h-raison'):
        c = p.evaluate(CONTRASTE, sel)
        verifier(c is not None and c >= 4.5, '%s illisible en thème sombre : contraste %s' % (sel, c))
    s.capture(Path(banc.sortie) / 'P117hb-390-sombre.png')
    s.propre('carte des pièces à 390 px')


PARCOURS = (('P117ha', 'Assistant : préparer les pièces au soutien des conclusions (bordereau, tableau, validation, format, fichiers produits)', p117ha),
            ('P117hb', 'Assistant : carte des pièces à 390 px en thème sombre, sans défilement horizontal', p117hb))
