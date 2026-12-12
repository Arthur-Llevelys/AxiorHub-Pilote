"""5.6.120 (lot AB) : parcours P120b du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

P120b — « Situation du cabinet » et « Situation du dossier », relais à un confrère désigné :
- semis fictif (DOS-001 DURAND c. MARTIN) : échéance confirmée, échéance proposée (« À vérifier »), tâche en retard, document prêt à relire,
  décision du cabinet, partie cliente, procédure, conclusions et jugement classés ;
- 1920 × 1080, clair : bloc « Situation du cabinet » sur Aujourd'hui, quatre rubriques, quatre boutons distincts, la date proposée marquée
  « À vérifier » (jamais « Confirmée ») ; « Vue détaillée » (fenêtre de dialogue, focus sur le titre, Échap ferme, focus rendu) ;
- page du dossier : « Situation du dossier » ; « Préparer une synthèse » : fiche de reprise sourcée (chaque ligne a sa source), IA en pause ;
- Paramètres › Droits et accès : désigner le confrère (compte fictif) ;
- « Organiser un relais » : période → affaires de la période → délégation de DOS-001 au confrère (consulter seulement) ;
- le confrère (second contexte) : Aujourd'hui limité à « Dossiers qui vous sont confiés » (DOS-001 seul), synthèse du dossier, DOS-002
  refusé, messagerie générale refusée ;
- « Consulter les interventions réalisées » : consultations consignées ; « Révoquer maintenant » → le confrère n'a plus accès ;
- sombre : contrastes ≥ 4,5:1 (rubriques, pastilles, fenêtre) ; 390 × 844 : une colonne, aucun défilement horizontal, fenêtre dans l'écran ;
- aucune requête externe, aucune erreur JavaScript ni CSP, aucun appel au modèle.
Captures : lot-AB-1920-clair.png, lot-AB-detail.png, lot-AB-synthese.png, lot-AB-relais.png, lot-AB-confrere.png, lot-AB-interventions.png,
lot-AB-1920-sombre.png, lot-AB-390.png.
"""
from datetime import date, datetime, timedelta
from pathlib import Path
import secrets
from zoneinfo import ZoneInfo

CONFRERE = 'confrere.kervilac@example.test'
# Refus neutres attendus pour un confrère (liste d'autorisation) : ressources refusées comme inexistantes (400 / 404), rien d'autre
REFUS_ATTENDU = lambda x: 'Failed to load resource' in x and ('400' in x or '404' in x)
SANS_DEFILEMENT = 'document.scrollingElement.scrollWidth <= window.innerWidth + 1'
CONTRASTES = r"""(sel) => {
  const lire = c => { const m = (c || '').match(/[\d.]+/g); return m && m.length >= 3 ? [+m[0], +m[1], +m[2], m[3] === undefined ? 1 : +m[3]] : null; };
  const lum = c => { const v = c.slice(0, 3).map(x => { x /= 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const sur = (h, b, a) => [0, 1, 2].map(i => h[i] * a + b[i] * (1 - a)).concat(1);
  const base = lire(getComputedStyle(document.body).backgroundColor) || [255, 255, 255, 1];
  const fondDe = n => { const pile = []; for (let x = n; x; x = x.parentElement) { const c = lire(getComputedStyle(x).backgroundColor); if (c && c[3] > 0) { pile.push(c); if (c[3] >= 1) break; } }
    let f = base[3] >= 1 ? base : [255, 255, 255, 1]; for (let i = pile.length - 1; i >= 0; i--) f = sur(pile[i], f, pile[i][3]); return f; };
  const out = [];
  document.querySelectorAll(sel).forEach(n => { if (!n.getClientRects().length || !n.textContent.trim()) return;
    const f = fondDe(n); let t = lire(getComputedStyle(n).color) || [0, 0, 0, 1]; t = sur(t, f, t[3]);
    const a = lum(t), b = lum(f); out.push({qui: (n.className || n.tagName) + ' ' + n.textContent.trim().slice(0, 30), ratio: Math.round((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) * 100) / 100}); });
  return {faibles: out.filter(x => x.ratio < 4.5), tous: out.length};
}"""
TEXTES = '.ab120-bloc h2, .ab120-sous, .ab120-rubrique h3, .ab120-lignes li, .ab120-pastille, .ab120-de, .ab120-avertir, .ab120-dialogue h2, .ab120-dialogue li, .ab120-dialogue p'



def _organiser(p):
    """5.6.120 : sur Aujourd'hui, les quatre actions sont dans le menu « Organiser le suivi » : l'ouvrir comme un utilisateur."""
    menu = p.locator('#ab120-situation details.ab120-organiser')
    if menu.count() and not menu.evaluate('d => d.open'):
        menu.locator('summary').click()

def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _semer(banc):
    from agent import echeances450, modele5651, memoire5651, livrables5689, situation56120
    jour = datetime.now(ZoneInfo('Europe/Paris')).date()
    n = datetime.now(ZoneInfo('UTC')).isoformat(timespec='seconds')
    m = _nav().MATTERS[0]
    base = '/Dossiers/%s - %s c. %s' % (m[0], m[1], m[2])
    with banc.desk() as d:
        echeances450.ensure_schema(d)
        modele5651.ensure_schema(d)
        d.db.executescript(memoire5651.SCHEMA)
        d.db.executescript(livrables5689.SCHEMA)
        situation56120.ensure_schema(d)
        ech = 'INSERT OR REPLACE INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)'
        d.db.execute(ech, ('p120b-conf', m[0], 'conclusions_intime', 'signification', (jour - timedelta(days=60)).isoformat(), (jour + timedelta(days=3)).isoformat(), 'confirmee', 'regles', n, n))
        d.db.execute(ech, ('p120b-prop', m[0], 'appel_jugement_contentieux', 'signification', (jour - timedelta(days=10)).isoformat(), (jour + timedelta(days=5)).isoformat(), 'a_confirmer', 'ia', n, n))
        d.db.execute('INSERT OR REPLACE INTO tasks(id,matter,title,due,status,created) VALUES(?,?,?,?,?,?)', ('p120b-t1', m[0], 'Relire les pièces adverses %s' % m[2], (jour - timedelta(days=1)).isoformat(), 'open', n))
        d.db.execute("INSERT OR REPLACE INTO prepared_items5689(id,document_id,version_id,matter_id,kind,title,path,source_service,source_object_id,source_version,owner,production_state,review_state,created,updated) "
                     "VALUES('p120b-li','p120b-doc','v1',?,'conclusions','Conclusions %s (projet)',?,'banc','p120b','1','cabinet','verified','to_review',?,?)" % m[1], (m[0], base + '/PROJETS/conclusions.docx', n, n))
        d.db.execute("INSERT OR REPLACE INTO d51_cabinet_decisions(id,matter,kind,subject,text,author,created,updated) VALUES('p120b-dc',?,'choix','appel','Ne pas former d’appel incident','cabinet',?,?)", (m[0], n, n))
        d.db.execute("INSERT OR REPLACE INTO d51_parties(id,matter,kind,display_name,core,client,origin,created,updated) VALUES('p120b-p1',?,'personne',?,?,1,'banc',?,?)", (m[0], m[1], m[1].lower(), n, n))
        d.db.execute("INSERT OR REPLACE INTO d51_procedures(id,matter,juridiction,rg,stade,origin,review,created,updated) VALUES('p120b-pr',?,'Tribunal judiciaire de Valbrune','24/01234','mise en état','banc','valide',?,?)", (m[0], n, n))
        doc = 'INSERT OR REPLACE INTO d51_documents(matter,path,name,nature,doc_date,updated) VALUES(?,?,?,?,?,?)'
        d.db.execute(doc, (m[0], base + '/Conclusions n2.pdf', 'Conclusions n2.pdf', 'conclusions', (jour - timedelta(days=20)).isoformat(), n))
        d.db.execute(doc, (m[0], base + '/Jugement.pdf', 'Jugement.pdf', 'jugement', (jour - timedelta(days=70)).isoformat(), n))
        d.db.commit()
    return jour


def _compte_confrere(banc):
    """Compte fictif du confrère (version serveur), mot de passe d'essai aléatoire jamais affiché ; changement initial levé pour le banc."""
    from agent import connexion5648 as cx
    secret = secrets.token_urlsafe(18)
    db = cx.connect(banc.config['state_dir'])
    try:
        if not db.execute('SELECT 1 FROM users WHERE ident=?', (CONFRERE,)).fetchone():
            cx.add_user(db, 'banc', {'ident': CONFRERE, 'name': 'Me Confrère KERVILAC', 'role': 'avocat', 'password': secret})
        salt = secrets.token_hex(16)
        db.execute('UPDATE users SET salt=?,hash=?,must_change=0 WHERE ident=?', (salt, cx._hash(secret, salt), CONFRERE))
        db.commit()
    finally:
        db.close()
    return secret


def _connecter(s, ident, secret):
    p = s.page
    s.aller('/connexion')
    p.fill('#cx48-ident', ident)
    p.fill('#cx48-pass', secret)
    with p.expect_navigation(timeout=60000):
        p.click('form.cx48-form button[type=submit]')
    _nav().attendre_calme(p)


def _dialogue_ouvert(p):
    p.wait_for_selector('dialog[data-ab120-dialogue][open]', timeout=10000)
    p.wait_for_function("() => { const s = document.querySelector('dialog[open] [data-ab120-statut]'); return s && !/Chargement/.test(s.textContent); }", timeout=15000)


def _contraste(p, lieu):
    r = p.evaluate(CONTRASTES, TEXTES)
    verifier(r['tous'] and not r['faibles'], '%s : contraste insuffisant %s' % (lieu, r['faibles'][:5] or 'aucun texte mesuré'))


def p120b_situation(banc, s):
    nav = _nav()
    from agent import arret5643
    p, sortie = s.page, Path(banc.sortie or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    jour = _semer(banc)
    secret = _compte_confrere(banc)
    m1, m2 = nav.MATTERS[0][0], nav.MATTERS[1][0]
    with banc.desk() as d:
        d.setting(arret5643.PAUSE_GLOBAL, True)                       # IA en pause pendant tout le parcours : rien ne doit en dépendre
    autre = None
    try:
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        # ------------------------------------------------------------------ 1. bloc « Situation du cabinet »
        s.aller('/aujourdhui')
        p.wait_for_selector('#ab120-situation', timeout=10000)
        verifier(p.locator('#ab120-bloc-titre').inner_text().strip() == 'Situation du cabinet', 'titre du bloc')
        verifier(p.locator('#ab120-situation .ab120-rubrique').count() == 4, 'quatre rubriques attendues')
        boutons = p.locator('#ab120-situation [data-ab120-action]').all_text_contents()   # actions du menu « Organiser le suivi » (fermé) comprises
        for attendu in ('Vue détaillée', 'Préparer une synthèse', 'Organiser un relais', 'Transmettre un dossier à un confrère', 'Consulter les interventions réalisées'):
            verifier(attendu in [b.strip() for b in boutons], 'bouton absent : %s (%s)' % (attendu, boutons))
        texte = p.locator('#ab120-situation').inner_text()
        verifier('À vérifier' in texte, 'date proposée non marquée « À vérifier » : %s' % texte[:400])
        for interdit in ('Préparer mon absence', 'Passer la main'):
            verifier(interdit not in p.content(), 'ancien titre encore affiché : %s' % interdit)
        p.locator('#ab120-situation').screenshot(path=str(sortie / 'lot-AB-1920-clair.png'))
        s.propre('bloc Situation du cabinet')
        # ------------------------------------------------------------------ 2. vue détaillée : dialogue accessible
        p.click('#ab120-situation [data-ab120-action="detail"]')
        _dialogue_ouvert(p)
        verifier(p.evaluate("document.activeElement && document.activeElement.id") == 'ab120-titre', 'focus non posé sur le titre de la fenêtre')
        verifier(p.locator('dialog[open] .ab120-rubrique').count() == 4, 'vue détaillée : quatre rubriques')
        verifier(p.locator('dialog[open] .ab120-a_verifier').count() >= 1, 'vue détaillée : pastille « À vérifier » absente')
        p.locator('dialog[open]').screenshot(path=str(sortie / 'lot-AB-detail.png'))
        p.keyboard.press('Escape')
        p.wait_for_timeout(200)
        verifier(p.locator('dialog[data-ab120-dialogue][open]').count() == 0, 'Échap ne ferme pas la fenêtre')
        verifier(p.evaluate("document.activeElement && document.activeElement.getAttribute('data-ab120-action')") == 'detail', 'focus non rendu au bouton')
        s.propre('vue détaillée')
        # ------------------------------------------------------------------ 3. dossier : situation et synthèse sourcée (IA en pause)
        s.aller('/dossier?id=' + m1)
        p.wait_for_selector('#ab120-situation-dossier', timeout=10000)
        p.click('#ab120-situation-dossier [data-ab120-action="synthese"]')
        _dialogue_ouvert(p)
        p.wait_for_selector('dialog[open] .ab120-fiche', timeout=10000)
        lignes = p.locator('dialog[open] .ab120-fiche .ab120-lignes li:not(.ab120-vide)')
        verifier(lignes.count() >= 6, 'synthèse trop courte : %d lignes' % lignes.count())
        sans_source = p.evaluate("[...document.querySelectorAll('dialog[open] .ab120-fiche .ab120-lignes li:not(.ab120-vide)')].filter(li => !li.querySelector('.ab120-source')).length")
        verifier(sans_source == 0, '%d ligne(s) de la synthèse sans source' % sans_source)
        fiche = p.locator('dialog[open]').inner_text()
        for attendu in ('Ne pas former d’appel incident', 'Tribunal judiciaire de Valbrune', 'Documents à transmettre', 'Dossier de reprise (ZIP'):
            verifier(attendu in fiche, 'synthèse : « %s » absent' % attendu)
        p.locator('dialog[open]').screenshot(path=str(sortie / 'lot-AB-synthese.png'))
        p.click('dialog[open] [data-ab120-fermer]')
        s.propre('synthèse du dossier')
        # ------------------------------------------------------------------ 4. Paramètres : désigner le confrère
        s.aller('/parametres/droits')
        p.wait_for_selector('[data-ab120-designer]', timeout=10000)
        p.select_option('#ab120-compte', CONFRERE)
        p.fill('#ab120-ordre', 'Barreau du Québec, membre no 123456-7')     # ordre d'un autre pays : texte libre, aucun format imposé
        with p.expect_response(lambda r: '/m56120/situation/confrere/designer' in r.url) as rep:
            p.click('[data-ab120-designer] button[type=submit]')
        verifier(rep.value.ok, 'désignation : HTTP %d' % rep.value.status)
        p.wait_for_load_state('load')
        nav.attendre_calme(p)
        liste = p.locator('#confreres-designes').inner_text()
        verifier(CONFRERE in liste and 'Barreau du Québec, membre no 123456-7' in liste, 'confrère ou ordre professionnel non listé après désignation')
        s.propre('désignation')
        # ------------------------------------------------------------------ 5. organiser un relais : période, affaires, délégation
        s.aller('/aujourdhui')
        _organiser(p); p.click('#ab120-situation [data-ab120-action="relais"]')
        _dialogue_ouvert(p)
        if p.locator('dialog[open] input[name=debut]').count():
            p.fill('dialog[open] input[name=debut]', jour.isoformat())
            p.fill('dialog[open] input[name=fin]', (jour + timedelta(days=7)).isoformat())
            p.click('dialog[open] form button[type=submit]')
        p.wait_for_selector('dialog[open] select[name=ab120-conf]', timeout=15000)
        verifier('1. Affaires nécessitant une intervention' in p.locator('dialog[open]').inner_text(), 'affaires de la période absentes')
        verifier(p.locator('dialog[open] .ab120-a_verifier').count() >= 1, 'relais : date proposée non marquée « À vérifier »')
        p.select_option('dialog[open] select[name=ab120-conf]', CONFRERE)
        for case in p.locator('dialog[open] input[name=ab120-dlg]').all():
            case.set_checked(case.get_attribute('value') == m1)
        with p.expect_response(lambda r: '/m56120/situation/deleguer' in r.url) as rep:
            p.click('dialog[open] button:has-text("Déléguer ces dossiers")')
        verifier(rep.value.ok, 'délégation : HTTP %d %s' % (rep.value.status, rep.value.text()[:200]))
        p.wait_for_selector('dialog[open] button:has-text("Révoquer maintenant")', timeout=10000)
        p.locator('dialog[open]').screenshot(path=str(sortie / 'lot-AB-relais.png'))
        p.click('dialog[open] [data-ab120-fermer]')
        s.propre('relais')
        # ------------------------------------------------------------------ 6. le confrère : seulement le dossier délégué
        ctx = s.context.browser.new_context(viewport={'width': 1920, 'height': 1080}, locale='fr-FR')
        autre = nav.Session(banc, ctx)
        _connecter(autre, CONFRERE, secret)
        autre.aller('/aujourdhui')
        q = autre.page
        q.wait_for_selector('[data-ab120-confrere]', timeout=10000)
        bloc = q.locator('[data-ab120-confrere]').inner_text()
        verifier('Dossiers qui vous sont confiés' in bloc and m1 in q.locator('[data-ab120-confrere]').inner_html(), 'confrère : bloc %s' % bloc[:300])
        verifier(m2 not in q.content(), 'le confrère voit un dossier non délégué')
        q.click('[data-ab120-fiche="%s"]' % m1)
        _dialogue_ouvert(q)
        q.wait_for_selector('dialog[open] .ab120-fiche', timeout=10000)
        verifier('Dossier de reprise (ZIP' not in q.locator('dialog[open]').inner_text(), 'le confrère se voit proposer l’export')
        q.screenshot(path=str(sortie / 'lot-AB-confrere.png'))
        q.click('dialog[open] [data-ab120-fermer]')
        verifier(autre.aller('/dossier?id=' + m1).status == 200, 'confrère : dossier délégué refusé')
        verifier(autre.aller('/dossier?id=' + m2).status == 404, 'confrère : dossier non délégué ouvert (ou refus non neutre)')
        verifier(autre.aller('/courriels').status == 404, 'confrère : messagerie générale ouverte (ou refus non neutre)')
        autre.erreurs[:] = [x for x in autre.erreurs if not REFUS_ATTENDU(x)]
        autre.console[:] = []
        autre.propre('confrère')
        # ------------------------------------------------------------------ 7. interventions réalisées, puis révocation immédiate
        s.aller('/aujourdhui')
        _organiser(p); p.click('#ab120-situation [data-ab120-action="interventions"]')
        _dialogue_ouvert(p)
        p.click('dialog[open] .ab120-liste button >> nth=0')
        p.wait_for_selector('dialog[open] .ab120-journal', timeout=10000)
        resume = p.locator('dialog[open] .ab120-resume').inner_text()
        cr = p.locator('dialog[open]').inner_text()
        for attendu in ('Dossiers suivis', 'Accès accordés', 'Documents transmis', 'Interventions réalisées', 'Barreau du Québec'):
            verifier(attendu in cr, 'compte rendu : « %s » absent' % attendu)
        verifier('consultation(s) consignée(s)' in resume and not resume.split('—')[-1].strip().startswith('0 '), 'consultations non consignées : %s' % resume)
        p.locator('dialog[open]').screenshot(path=str(sortie / 'lot-AB-interventions.png'))
        p.click('dialog[open] [data-ab120-fermer]')
        _organiser(p); p.click('#ab120-situation [data-ab120-action="relais"]')
        _dialogue_ouvert(p)
        with p.expect_response(lambda r: '/m56120/situation/revoquer' in r.url) as rep:
            p.click('dialog[open] button:has-text("Révoquer maintenant")')
        verifier(rep.value.ok, 'révocation : HTTP %d' % rep.value.status)
        p.click('dialog[open] [data-ab120-fermer]')
        verifier(autre.aller('/dossier?id=' + m1).status == 404, 'révocation sans effet immédiat')
        autre.erreurs[:] = [x for x in autre.erreurs if not REFUS_ATTENDU(x)]
        autre.propre('après révocation')
        s.propre('interventions et révocation')
        # ------------------------------------------------------------------ 8. sombre
        p.emulate_media(color_scheme='dark')
        s.aller('/aujourdhui')
        p.wait_for_selector('#ab120-situation', timeout=10000)
        _contraste(p, 'sombre, bloc')
        p.click('#ab120-situation [data-ab120-action="detail"]')
        _dialogue_ouvert(p)
        _contraste(p, 'sombre, vue détaillée')
        p.screenshot(path=str(sortie / 'lot-AB-1920-sombre.png'))
        p.keyboard.press('Escape')
        p.emulate_media(color_scheme='light')
        s.aller('/aujourdhui')
        _contraste(p, 'clair, bloc')
        s.propre('sombre')
        # ------------------------------------------------------------------ 9. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/aujourdhui')
        p.wait_for_selector('#ab120-situation', timeout=10000)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px')
        colonnes = p.evaluate("getComputedStyle(document.querySelector('#ab120-situation .ab120-rubriques')).gridTemplateColumns.split(' ').length")
        verifier(colonnes == 1, '390 px : %d colonnes' % colonnes)
        _organiser(p); p.click('#ab120-situation [data-ab120-action="synthese"]')
        _dialogue_ouvert(p)
        boite = p.locator('dialog[open]').bounding_box()
        verifier(boite['x'] >= 0 and boite['x'] + boite['width'] <= 391, '390 px : fenêtre hors de l’écran %s' % boite)
        p.screenshot(path=str(sortie / 'lot-AB-390.png'))
        p.keyboard.press('Escape')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('390 px')
        verifier(banc.modele.nombre() == 0, 'le modèle a été appelé (%d)' % banc.modele.nombre())
    finally:
        p.emulate_media(color_scheme='light')
        if autre is not None:
            autre.context.close()
        with banc.desk() as d:
            d.setting(arret5643.PAUSE_GLOBAL, False)


PARCOURS = (('P120b', 'Situation du cabinet et du dossier : quatre rubriques, vue détaillée accessible, synthèse sourcée IA en pause, confrère désigné, '
             'relais et délégation, confrère limité au dossier délégué, interventions consignées, révocation immédiate, sombre, 390 px', p120b_situation),)
