"""5.6.120 (lot PR) : parcours P120r du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun appel au
modèle tant que personne ne demande rien).

P120r — Produire en cartes, questions en cartes, assistant qui voit l'écran :
- 1920 × 1080, clair : /production en cartes (familles, recherche « cession », onglet « Rédiger » courant, menu « Produire » surligné, barre
  « + Nouveau document / Nouvelle demande » absente) ; dossier en cours DOS-001 ; « Commencer » sur « Un compromis de cession de fonds de commerce » ;
- questions en cartes : une question par carte, progression « 1 sur N », parties du dossier en cartes (KERVILAC SARL, ZORVAL SAS), Suivant ;
  volet de l'assistant : « Je vois : … question 2 sur N : … » mis à jour à chaque carte SANS requête ni appel au modèle ;
- « Cherche dans le dossier » (volet) : valeur trouvée dans un document fictif proposée sur la carte avec sa source, jamais retenue seule ;
  « Retenir cette valeur » la retient ; « Retiens 80 000 euros » (voix, même fonction que la conversation vocale) la PROPOSE sur la carte suivante,
  « Écarter » la retire, « oui » la retient ; « Que dois-je mettre ici ? » envoie la demande au volet avec le contexte d'écran (question, aide,
  réponses non secrètes) ;
- récapitulatif en cartes (une carte rouvre sa question), « Rédiger » : route existante, mission en arrière-plan affichée dans le volet ;
- carte « Rédiger une assignation » (questions converties, réponses gardées dans le navigateur) → « Rédiger » → mission complexe créée ;
- 390 × 844 : cartes et questions sans défilement horizontal, « Reprendre » ; sombre (système) : contrastes ≥ 4,5:1 ; « Nouveau document » sous
  « Produire » ; ancien lien /produire?vue=modeles redirigé.
Captures (dossier de sortie du banc) : lot-PR-1920-cartes.png, lot-PR-1920-question.png, lot-PR-1920-volet.png, lot-PR-1920-proposition.png,
lot-PR-1920-recap.png, lot-PR-1920-mission.png, lot-PR-1920-sombre-cartes.png, lot-PR-1920-sombre-question.png, lot-PR-390-cartes.png,
lot-PR-390-question.png.
"""
import json
from pathlib import Path
import sqlite3

SANS_DEFILEMENT = 'document.scrollingElement.scrollWidth <= window.innerWidth + 1'
CONTRASTES = r"""([seuil, zone]) => {
  const lire = c => { const m = (c || '').match(/[\d.]+/g); return m && m.length >= 3 ? [+m[0], +m[1], +m[2], m[3] === undefined ? 1 : +m[3]] : null; };
  const lum = c => { const v = c.slice(0, 3).map(x => { x /= 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const sur = (h, b, a) => [0, 1, 2].map(i => h[i] * a + b[i] * (1 - a)).concat(1);
  const base = lire(getComputedStyle(document.body).backgroundColor) || lire(getComputedStyle(document.documentElement).backgroundColor) || [255, 255, 255, 1];
  const fondDe = n => { const pile = []; for (let x = n; x; x = x.parentElement) { const c = lire(getComputedStyle(x).backgroundColor); if (c && c[3] > 0) { pile.push(c); if (c[3] >= 1) break; } }
    let f = base[3] >= 1 ? base : [255, 255, 255, 1]; for (let i = pile.length - 1; i >= 0; i--) f = sur(pile[i], f, pile[i][3]); return f; };
  const ratio = n => { const f = fondDe(n); let t = lire(getComputedStyle(n).color) || [0, 0, 0, 1]; t = sur(t, f, t[3]);
    const a = lum(t), b = lum(f); return Math.round((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) * 100) / 100; };
  const out = [];
  document.querySelectorAll(zone).forEach(n => {
    if (!n.getClientRects().length || getComputedStyle(n).visibility === 'hidden') return;
    const texte = [...n.childNodes].some(c => c.nodeType === 3 && c.textContent.trim());
    if (texte) out.push({qui: (n.className || n.tagName) + ' « ' + n.textContent.trim().slice(0, 30) + ' »', ratio: ratio(n)});
  });
  return {faibles: out.filter(x => x.ratio < seuil), nombre: out.length};
}"""
ZONE = ('#p120-produire h2, #p120-produire h3, #p120-produire h4, #p120-produire p, #p120-produire span, #p120-produire a, #p120-produire label span, '
        '#p120-produire button, .p120q-tete h2, .p120q-tete p, .p120q-tete a, .p120-retour a, .p120q-principal h3, .p120q-principal p, .p120q-principal span, '
        '.p120q-principal strong, .p120q-principal button, .p120q-principal a, .p120q-principal q, #p120-vu p, #p120-vu button, '
        '.v109-vues a')
DOC = ('Compromis fictif entre KERVILAC SARL et ZORVAL SAS. Le prix total de cession est fixé à 120 000 euros, payable à la signature. '
       'Aucune autre stipulation : document d’essai du banc.')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _semer(banc):
    """Parties du dossier DOS-001 (onglet Parties) et un document indexé contenant le prix (recherche sans modèle)."""
    from agent import dossiers5697
    quand = '2026-12-08T09:00:00+00:00'
    with banc.desk() as d:
        dossiers5697.ensure_schema(d)
        d.db.execute('INSERT OR REPLACE INTO dossiers5697(id,cabinet_id,ref,ref_norm,titre,juridiction,rg,chemin,cree_le,modifie_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                     ('DOS-001', 'cabinet', 'DOS-001', 'dos001', 'DURAND c/ MARTIN', '', '', '/Dossiers/DOS-001 - DURAND c. MARTIN', quand, quand))
        for pid, nom, role in (('p120r1', 'KERVILAC SARL', 'client'), ('p120r2', 'ZORVAL SAS', 'adverse')):
            d.db.execute('INSERT OR REPLACE INTO dossier_parties5697(id,dossier_id,nom,nom_norm,role,courriel,cree_le) VALUES(?,?,?,?,?,?,?)',
                         (pid, 'DOS-001', nom, nom.lower(), role, '', quand))
        d.db.commit()
        base = Path(d.c['state_dir']) / 'documents.sqlite3'
    db = sqlite3.connect(str(base))
    try:
        db.execute('CREATE TABLE IF NOT EXISTS docs (matter TEXT,path TEXT,etag TEXT,modified TEXT,text TEXT,error TEXT,PRIMARY KEY(matter,path))')
        db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', '/Dossiers/DOS-001 - DURAND c. MARTIN/Compromis KERVILAC.pdf', 'e1', quand, DOC, ''))
        db.commit()
    finally:
        db.close()


def _contraste(p, lieu):
    r = p.evaluate(CONTRASTES, [4.5, ZONE])
    verifier(r['nombre'] and not r['faibles'], '%s : contraste insuffisant %s' % (lieu, r['faibles'][:6] or 'aucun texte mesuré'))


def _champ(p):
    return p.evaluate("document.querySelector('#p120q-carte')?.dataset.champ || (document.querySelector('.p120-recap') ? '#recap' : '')")


def _attendre_carte(p, quoi):
    p.wait_for_selector('#p120q-carte, .p120-recap', timeout=15000)
    _nav().attendre_calme(p)
    verifier(_champ(p), '%s : aucune carte affichée' % quoi)


def _suivant_jusqu_a(p, champ, maximum=40):
    for _ in range(maximum):
        if _champ(p) == champ:
            return
        p.click('[data-p120-suivant]')
        _nav().attendre_calme(p)
        p.wait_for_timeout(80)
    verifier(False, 'carte « %s » jamais atteinte (dernière : %s)' % (champ, _champ(p)))


def _vu(p):
    return p.evaluate("document.querySelector('#p120-vu [data-p120-vu]')?.textContent || ''")


def p120r_produire(banc, s):
    nav = _nav()
    p, sortie = s.page, Path(banc.sortie or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    _semer(banc)
    demandes = {'missions': [], 'repondre': 0}
    p.on('request', lambda r: demandes['missions'].append(r.post_data) if r.method == 'POST' and r.url.endswith('/api440/m567/mission/create') else None)
    try:
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        modele_avant = banc.modele.nombre()
        # ------------------------------------------------------------------ 1. /production en cartes
        s.aller('/production')
        verifier(p.locator('#p120-produire').count() == 1, 'page des cartes absente de /production')
        verifier(p.locator('.p120-famille:not(.mm120-famille)').count() == 5, 'cinq familles de cartes attendues')
        verifier(p.locator('.p120-famille.mm120-famille').count() == 1, 'famille « Missions guidées » (lot MM) absente ou en double')
        verifier(p.locator('.v109-vues a[aria-current="page"]').inner_text().strip() == 'Rédiger', 'onglet « Rédiger » non courant')
        verifier(p.locator('#ws-sidebar a[aria-current="page"][href$="/production"], nav a[aria-current="page"][href$="/production"]').count() >= 1, 'menu « Produire » non surligné')
        verifier(p.locator('.m97-boutons').count() == 0, 'barre « + Nouveau document / Nouvelle demande » encore dans Produire')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 1920 px')
        _contraste(p, 'cartes, clair')
        s.capture(sortie / 'lot-PR-1920-cartes.png')
        p.fill('#p120-recherche', 'cession')
        p.wait_for_timeout(150)
        visibles = p.evaluate("[...document.querySelectorAll('.p120-carte')].filter(c => !c.hidden).map(c => c.dataset.carte)")
        verifier({'compromis_fonds', 'acte_cession_fonds', 'protocole_cession'} <= set(visibles) and 'cgv_pro' not in visibles, 'recherche « cession » : %s' % visibles)
        p.fill('#p120-recherche', '')
        s.propre('cartes')

        # ------------------------------------------------------------------ 2. Commencer sans dossier, puis avec DOS-001
        carte = '.p120-carte[data-carte="compromis_fonds"] [data-p120-commencer]'
        p.select_option('#p120-dossier', '')
        p.click(carte)
        # 5.6.122 : le message est sur la carte elle-même (« Cette carte se rédige dans un dossier… ») et le choix du dossier reçoit le focus
        requis = p.locator('.p120-carte[data-carte="compromis_fonds"] [data-p120-requis]')
        verifier(requis.is_visible() and 'dossier' in requis.inner_text() and p.evaluate("document.activeElement && document.activeElement.id") == 'p120-dossier',
                 'Commencer sans dossier : le choix du dossier n’est pas demandé')
        p.select_option('#p120-dossier', 'DOS-001')
        with p.expect_navigation(timeout=20000):
            p.click(carte)
        verifier('/production?questionnaire=' in p.url, 'questions non ouvertes : %s' % p.url)
        _attendre_carte(p, 'première question')
        verifier(_champ(p) == 'cedant', 'première carte : %s' % _champ(p))
        pos = p.locator('#p120q-pos').inner_text()
        total = int(pos.rsplit(' ', 1)[-1])
        verifier(pos.startswith('Question 1 sur ') and total > 10, 'progression : %r' % pos)
        verifier(p.locator('progress.p120-barre').count() == 1, 'barre de progression absente')
        parties = p.locator('.p120-parties .p120-choix').all_inner_texts()
        verifier(any('KERVILAC SARL' in x for x in parties) and any('ZORVAL SAS' in x for x in parties), 'parties du dossier en cartes : %s' % parties)
        for libelle in ('Je ne sais pas', 'Plus tard', 'Précédent', 'Suivant'):
            verifier(p.get_by_role('button', name=libelle, exact=True).count() >= 1, 'bouton « %s » absent' % libelle)
        _contraste(p, 'question, clair')
        s.capture(sortie / 'lot-PR-1920-question.png')
        p.locator('.p120-parties .p120-choix', has_text='KERVILAC SARL').click()
        with p.expect_response(lambda r: '/questionnaire/repondre' in r.url) as rep:
            p.click('[data-p120-suivant]')
        verifier(rep.value.ok, 'réponse refusée : HTTP %d' % rep.value.status)
        _attendre_carte(p, 'deuxième question')
        verifier(_champ(p) == 'cessionnaire' and p.locator('#p120q-pos').inner_text() == 'Question 2 sur %d' % total, 'après Suivant : %s' % _champ(p))
        s.propre('questions en cartes')

        # ------------------------------------------------------------------ 3. volet : « Je vois », sans requête ni modèle
        verifier(p.locator('#c530-pilot-slot #ws-ai-dock.ws-ai-dock--embedded:not([hidden])').count() == 1, 'assistant non monté à côté de la carte')
        verifier(p.locator('.s5636-backdrop:not([hidden])').count() == 0, 'assistant modal : la carte n’est plus utilisable')
        p.wait_for_selector('#p120-vu', timeout=5000)
        vu = _vu(p)
        verifier(vu.startswith('Je vois : Un compromis de cession de fonds de commerce') and ('question 2 sur %d : cessionnaire' % total) in vu, 'volet : %r' % vu)
        p.click('[data-p120-precedent]')
        verifier('question 1 sur' in _vu(p), 'volet non mis à jour au retour : %r' % _vu(p))
        p.click('[data-p120-suivant]')
        _nav().attendre_calme(p)
        _suivant_jusqu_a(p, 'prix')
        verifier(('question %d sur %d : prix total' % (p.evaluate("+document.querySelector('#p120q-pos').textContent.split(' ')[1]"), total)) in _vu(p), 'volet sur le prix : %r' % _vu(p))
        verifier(banc.modele.nombre() == modele_avant and not demandes['missions'], 'requête ou modèle appelé en changeant de carte (%d, %d)' % (
            banc.modele.nombre() - modele_avant, len(demandes['missions'])))
        p.locator('.p120q-grille').screenshot(path=str(sortie / 'lot-PR-1920-volet.png'))
        s.propre('volet qui voit l’écran')

        # ------------------------------------------------------------------ 4. « Cherche dans le dossier » : proposée, jamais retenue seule
        with p.expect_response(lambda r: '/m56120/produire/chercher' in r.url) as rep:
            p.click('[data-p120-rapide="chercher"]')
        verifier(rep.value.ok, 'recherche refusée : HTTP %d' % rep.value.status)
        p.wait_for_selector('.p120-prop-liste .p120-prop', timeout=10000)
        prop = p.locator('.p120-prop-liste .p120-prop').first.inner_text()
        verifier('120' in prop and '000,00' in prop and 'Compromis KERVILAC.pdf' in prop, 'proposition sourcée : %r' % prop)
        verifier(p.locator('.p120-marque-ok').count() == 0, 'la valeur trouvée a été retenue sans geste')
        p.locator('.p120-q').screenshot(path=str(sortie / 'lot-PR-1920-proposition.png'))
        with p.expect_response(lambda r: '/questionnaire/repondre' in r.url) as rep:
            p.get_by_role('button', name='Retenir cette valeur').first.click()
        verifier(rep.value.ok, 'Retenir refusé : HTTP %d' % rep.value.status)
        p.wait_for_selector('.p120-marque-ok', timeout=8000)
        verifier('120' in p.locator('.p120-marque-ok').inner_text() and _champ(p) == 'prix', 'valeur retenue ou carte changée : %s' % _champ(p))
        s.propre('cherche dans le dossier')

        # ------------------------------------------------------------------ 5. « Retiens » (voix) : proposé, Écarter, puis « oui »
        p.click('[data-p120-suivant]')
        _attendre_carte(p, 'prix des éléments incorporels')
        verifier(_champ(p) == 'prix_incorporels', 'carte suivante : %s' % _champ(p))
        dit = p.evaluate("window.axiorhubEcran56120.intercepter('Retiens 80 000 euros', 'voix')")
        verifier(dit.startswith('Je propose 80') and 'oui' in dit, 'réponse à « Retiens » : %r' % dit)
        attente = p.locator('.p120-prop-attente').inner_text()
        verifier('Proposé à la voix' in attente and '80' in attente and p.locator('.p120-marque-ok').count() == 0, 'proposition à la voix : %r' % attente)
        p.locator('.p120-prop-attente').get_by_role('button', name='Écarter').click()
        verifier(p.locator('.p120-prop-attente').count() == 0, '« Écarter » n’a pas retiré la proposition')
        verifier(p.evaluate("window.axiorhubEcran56120.intercepter('oui', 'voix')") == '', '« oui » sans proposition a été pris pour la carte')
        p.evaluate("window.axiorhubEcran56120.intercepter('Retiens 80 000 euros', 'voix')")
        with p.expect_response(lambda r: '/questionnaire/repondre' in r.url) as rep:
            dit = p.evaluate("window.axiorhubEcran56120.intercepter('oui', 'voix')")
        verifier(rep.value.ok and dit.startswith('C’est retenu'), '« oui » : %r' % dit)
        p.wait_for_selector('.p120-marque-ok', timeout=8000)
        verifier(_champ(p) == 'prix_incorporels', '« oui » a changé de question : %s' % _champ(p))
        s.propre('retiens à la voix')

        # ------------------------------------------------------------------ 6. « Que dois-je mettre ici ? » : demande avec le contexte d'écran
        p.click('[data-p120-suivant]')
        _attendre_carte(p, 'prix des éléments corporels')
        with p.expect_response(lambda r: r.url.endswith('/api440/m567/mission/create')) as rep:
            p.click('[data-p120-rapide="remplir"]')
        verifier(rep.value.ok, 'demande au volet refusée : HTTP %d' % rep.value.status)
        corps = json.loads(demandes['missions'][-1])
        ecran = corps['context'].get('ecran56120') or {}
        verifier(corps['instruction'].startswith('Que dois-je mettre ici ?') and ecran.get('question', {}).get('libelle') == 'Prix des éléments corporels',
                 'contexte d’écran joint : %s' % corps['context'])
        verifier(any(r['libelle'].startswith('Cédant') and r['valeur'] == 'KERVILAC SARL' for r in ecran.get('reponses', [])), 'réponses déjà données absentes : %s' % ecran)
        verifier(corps['matter'] == 'DOS-001', 'dossier de la demande : %s' % corps['matter'])
        s.propre('question au volet')

        # ------------------------------------------------------------------ 7. récapitulatif en cartes, puis « Rédiger »
        _suivant_jusqu_a(p, '#recap', maximum=60)
        verifier(p.locator('.p120-recap-carte').count() == total, 'récapitulatif : %d cartes sur %d' % (p.locator('.p120-recap-carte').count(), total))
        p.locator('.p120-recap-carte', has_text='Prix total').click()
        verifier(_champ(p) == 'prix', 'une carte du récapitulatif ne rouvre pas sa question : %s' % _champ(p))
        _suivant_jusqu_a(p, '#recap', maximum=60)
        _contraste(p, 'récapitulatif, clair')
        s.capture(sortie / 'lot-PR-1920-recap.png')
        with p.expect_response(lambda r: '/questionnaire/rediger' in r.url) as rep:
            p.click('[data-p120-rediger]')
        verifier(rep.value.ok, '« Rédiger » refusé : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:200]))
        p.wait_for_function("document.querySelector('[data-p120q-etat]').textContent.length > 10", timeout=10000)
        p.wait_for_selector('#ws-ai-current .mission567-card', timeout=15000)
        s.propre('rédiger')

        # ------------------------------------------------------------------ 8. carte « Rédiger une assignation » : questions converties → mission
        s.aller('/production?carte=assignation&dossier=DOS-001')
        _attendre_carte(p, 'assignation')
        p.evaluate("() => { try { Object.keys(localStorage).filter(k => k.startsWith('ax120:mission:')).forEach(k => localStorage.removeItem(k)); } catch (e) {} }")
        s.aller('/production?carte=assignation&dossier=DOS-001')
        _attendre_carte(p, 'assignation')
        verifier(_champ(p) == 'demandeur', 'première question de l’assignation : %s' % _champ(p))
        p.locator('.p120-parties .p120-choix', has_text='KERVILAC SARL').click(); p.click('[data-p120-suivant]')
        p.locator('.p120-parties .p120-choix', has_text='ZORVAL SAS').click(); p.click('[data-p120-suivant]')
        verifier(_champ(p) == 'juridiction', 'juridiction attendue : %s' % _champ(p))
        p.get_by_role('button', name='Tribunal judiciaire').click(); p.click('[data-p120-suivant]')
        p.get_by_role('button', name='Au fond').click(); p.click('[data-p120-suivant]')
        p.locator('[data-p120-statut="inconnu"]').click()                                  # représentation : « Je ne sais pas »
        p.fill('[data-p120-saisie]', '12 000'); p.click('[data-p120-suivant]')
        p.fill('[data-p120-saisie]', 'Loyers impayés du bail commercial fictif DURAND.'); p.click('[data-p120-suivant]')
        verifier(_champ(p) == '#recap', 'récapitulatif de l’assignation non atteint : %s' % _champ(p))
        with p.expect_response(lambda r: '/mission5614/create' in r.url) as rep:
            p.click('[data-p120-rediger]')
        verifier(rep.value.ok, 'mission refusée : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:200]))
        envoi = json.loads(rep.value.request.post_data)
        verifier((envoi['parcours'], envoi['juridiction'], envoi['voie'], envoi.get('representation'), envoi['montant_cents'], envoi['matter']) ==
                 ('assignation', 'tj', 'fond', None, 1200000, 'DOS-001'), 'demande de mission : %s' % envoi)
        p.wait_for_selector('.p120q a[href*="/missions-complexes?id="]', timeout=8000)
        s.capture(sortie / 'lot-PR-1920-mission.png')
        s.propre('assignation en cartes')

        # ------------------------------------------------------------------ 9. anciens liens, « Nouveau document » sous « Produire »
        s.aller('/produire?vue=modeles')
        verifier('/production?vue=modeles' in p.url, 'ancien lien non redirigé : %s' % p.url)
        s.aller('/nouveau-document?dossier=DOS-001')
        verifier(p.locator('#ws-sidebar a[aria-current="page"][href$="/production"], nav a[aria-current="page"][href$="/production"]').count() >= 1,
                 '« Nouveau document » ne surligne pas « Produire »')
        s.propre('anciens liens')

        # ------------------------------------------------------------------ 9 bis. une autre carte commencée : elle apparaît dans « Reprendre »
        s.aller('/production')
        verifier(p.locator('#p120-dossier').input_value() == 'DOS-001', 'dossier en cours non gardé par le navigateur')
        with p.expect_navigation(timeout=20000):
            p.click('.p120-carte[data-carte="cgv_pro"] [data-p120-commencer]')
        _attendre_carte(p, 'CGV')
        s.aller('/production')
        reprises = p.locator('.p120-reprise a').all_inner_texts()
        verifier(any('Des CGV pour professionnels' in x for x in reprises) and any('Rédaction demandée' in x for x in reprises), '« Reprendre » : %s' % reprises)
        verifier(p.locator('.p120-recents .p120-puce').count() >= 2, '« Mes récents » absent')
        s.propre('reprendre')

        # ------------------------------------------------------------------ 10. sombre (système) : contrastes ≥ 4,5:1
        p.emulate_media(color_scheme='dark')
        s.aller('/production')
        _contraste(p, 'cartes, sombre')
        s.capture(sortie / 'lot-PR-1920-sombre-cartes.png')
        p.locator('.p120-reprise a').first.click()
        _attendre_carte(p, 'reprise en sombre')
        _contraste(p, 'question, sombre')
        p.wait_for_selector('#p120-vu', timeout=5000)
        _contraste(p, 'volet, sombre')
        s.capture(sortie / 'lot-PR-1920-sombre-question.png')
        s.propre('sombre')
        p.emulate_media(color_scheme='light')

        # ------------------------------------------------------------------ 11. 390 px : sans défilement horizontal, « Reprendre »
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/production')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (cartes)')
        largeurs = p.evaluate("[...document.querySelectorAll('.p120-carte')].slice(0, 3).map(c => Math.round(c.getBoundingClientRect().width))")
        verifier(all(l > 300 for l in largeurs), 'cartes pas sur une colonne à 390 px : %s' % largeurs)
        s.capture(sortie / 'lot-PR-390-cartes.png')
        verifier(p.locator('.p120-reprise a').count() >= 1, '« Reprendre » absent alors qu’un questionnaire est en cours')
        p.locator('.p120-reprise a').first.click()
        _attendre_carte(p, 'reprise à 390 px')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (question)')
        s.capture(sortie / 'lot-PR-390-question.png')
        s.propre('390 px')
        verifier(banc.modele.nombre() == modele_avant, 'le modèle a été appelé pendant le parcours (%d)' % (banc.modele.nombre() - modele_avant))
    finally:
        p.emulate_media(color_scheme='light')
        p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P120r', 'Produire en cartes : carte → questions en cartes (parties, progression, conditions) → récapitulatif → mission ; volet « Je vois », '
             '« Cherche dans le dossier » sourcé, « Retiens » à la voix confirmé par « oui », contexte d’écran joint à la demande ; assignation en cartes ; '
             'anciens liens ; 1920 et 390 px, clair et sombre, contrastes', p120r_produire),)
