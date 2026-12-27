"""5.6.121 (lot UI) : parcours P121u du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

P121u — Aujourd'hui « Essentiel » (défaut du produit : le banc retire le défaut « Complet » des parcours historiques) et avatar vivant :
- semis : prénom fictif Claire, quatre points à décider (échéances confirmées et date à vérifier), une audience demain à 9 h, un rendez-vous
  dans deux heures, deux documents prêts à relire ;
- 5.6.121 (lot PB, adaptation) : trois listes À décider · À relire · Terminé (deux lignes chacune, la suite dans « Tout voir »), « Ma journée »
  en une ligne, champ « Confiez un travail » en tête ; mêmes contraintes mesurées ;
- 1366 × 768, clair : présentation « Essentiel » par défaut ; aucun défilement (ni vertical ni horizontal) ; au plus 12 éléments cliquables
  visibles dans la page ; première impression (premier affichage avec contenu) < 300 ms × facteur des délais ; aucun décalage de mise en
  page pendant 4 s (CLS nul) et cartes immobiles ; phrase écrite par le code avec les vrais compteurs ; trois cartes ; une ligne de compteurs ;
- « Me résumer ma journée » : lecture vocale simulée (``window.axiorhubVoix.speak`` enregistre le texte) — texte de la phrase et des cartes,
  avatar « réflexion » puis « parole » puis repos, AUCUN micro ouvert ; second clic : arrêt ;
- avatar vivant au repos : respiration (animation CSS), boucle du visage active, regard qui suit le pointeur ; onglet caché : animations
  suspendues et boucle arrêtée ; coût du visage au repos < 5 % d'un cœur ;
- « Tout voir » : le reste de la page (pause de l'IA, Confier une mission, Actuellement, routines, Travail préparé, Situation du cabinet,
  météo, Personnaliser cette page) devient visible : deux clics au plus pour toute fonction ; une ancre vers un bloc masqué le déplie ;
- « Affichage complet » : choix enregistré pour la personne (rechargement : complet, bouton « Essentiel » visible) ; « Essentiel » : retour ;
- sombre : contrastes ≥ 4,5:1 ; 1920 × 1080 et 390 × 844 : sans défilement horizontal (390 px : une colonne) ; « moins d'animations » :
  aucune animation en cours, pas de visage animé ;
- aucune requête externe, aucune erreur JavaScript ni CSP, aucun appel au modèle.
Captures (dossier de sortie du banc) : lot-UI-1366-clair.png, lot-UI-1366-sombre.png, lot-UI-1920-clair.png, lot-UI-390.png, lot-UI-tout-voir.png,
lot-UI-complet.png.
"""
from datetime import datetime, time as dtime, timedelta, timezone
import json
from pathlib import Path
import re

FAUX_MICRO = """(() => {
  const md = navigator.mediaDevices || (navigator.mediaDevices = {});
  window.__u121micro = 0;
  md.getUserMedia = async () => { window.__u121micro += 1; throw new DOMException('Micro interdit pendant ce parcours', 'NotAllowedError'); };
  window.__u121cls = 0;
  try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) { window.__u121cls += e.value; (window.__u121bouge = window.__u121bouge || []).push([Math.round(e.startTime), +e.value.toFixed(4), (e.sources || []).map(s => (s.node && (s.node.id || s.node.className || s.node.nodeName)) + ' ' + Math.round(s.previousRect.y) + '→' + Math.round(s.currentRect.y))]); } }).observe({type: 'layout-shift', buffered: true}); } catch (e) { /* navigateur sans mesure */ }
})();"""
FAUSSE_VOIX = """() => {
  window.__u121dits = []; window.__u121etats = [];
  const V = window.axiorhubVoix;
  if (V && !V.__u121) {
    let parle = false;
    V.speak = async (texte) => { window.__u121dits.push(String(texte)); parle = true; await new Promise(r => setTimeout(r, 2500)); parle = false; return {statut: 'termine'}; };
    V.speaking = () => parle; V.niveau = () => 0; V.moteur = () => (parle ? 'serveur' : ''); V.stop = () => { parle = false; };
    V.__u121 = true;
  }
  const c = document.querySelector('[data-f120-avatar="carte"]');
  if (c && !c.__u121obs) { c.__u121obs = new MutationObserver(() => window.__u121etats.push(c.dataset.etat)); c.__u121obs.observe(c, {attributes: true, attributeFilter: ['data-etat']}); }
  return Boolean(V);
}"""
MESURES = """() => {
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const fcp = performance.getEntriesByName('first-contentful-paint')[0];
  const racine = document.querySelector('#c530');
  const visible = n => { const r = n.getBoundingClientRect(), cs = getComputedStyle(n);
    return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth && cs.visibility !== 'hidden' && !n.closest('[hidden]') && (!n.checkVisibility || n.checkVisibility()) && !n.closest('[data-jour132], .u121-surveiller'); };
  const cliquables = [...racine.querySelectorAll('a[href], button, summary, input:not([type=hidden]), select, textarea, [tabindex]:not([tabindex="-1"])')].filter(visible);
  return {presentation: racine.dataset.u121Presentation, ttfb: Math.round(nav.responseStart || 0), html: Math.round(nav.responseEnd || 0),
    dcl: Math.round(nav.domContentLoadedEventEnd || 0), fcp: fcp ? Math.round(fcp.startTime) : null, cls: window.__u121cls || 0,
    hauteur: document.scrollingElement.scrollHeight, fenetre: innerHeight, largeur: document.scrollingElement.scrollWidth, fenetreL: innerWidth,
    cliquables: cliquables.filter(n => n.matches('a, button')).length,      // 5.6.133 : liens et boutons, raccourcis compris
    liste: cliquables.map(n => (n.tagName + ' ' + (n.innerText || n.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ')).slice(0, 60)),
    cartes: [...document.querySelectorAll('.u121-carte')].map(n => n.id), phrase: (document.querySelector('[data-u121-phrase]') || {}).innerText || '',
    situation: (document.querySelector('.u121-situation') || {}).innerText || '', h1: [...document.querySelectorAll('h1')].filter(visible).length};
}"""
BOITES = """() => [...document.querySelectorAll('.u121-phrase, .u121-carte, .u121-situation, .u121-plus')].map(n => { const r = n.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })"""
CONTRASTES = r"""(seuil) => {
  const lire = c => { const m = (c || '').match(/[\d.]+/g); return m && m.length >= 3 ? [+m[0], +m[1], +m[2], m[3] === undefined ? 1 : +m[3]] : null; };
  const lum = c => { const v = c.slice(0, 3).map(x => { x /= 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const sur = (h, b, a) => [0, 1, 2].map(i => h[i] * a + b[i] * (1 - a)).concat(1);
  const fondDe = n => { const pile = []; for (let x = n; x; x = x.parentElement) { const c = lire(getComputedStyle(x).backgroundColor); if (c && c[3] > 0) { pile.push(c); if (c[3] >= 1) break; } }
    let f = [255, 255, 255, 1]; if (pile.length && pile[pile.length - 1][3] >= 1) f = pile[pile.length - 1]; for (let i = pile.length - 1; i >= 0; i--) f = sur(pile[i], f, pile[i][3]); return f; };
  const out = [];
  document.querySelectorAll('.u121 h1, .u121 h2, .u121-phrase span, .u121-dossier, .u121-raison, .u121-quand, .u121-quoi, .u121-vide, .u121-situation span, .u121-plus-aide, .u121 a, .u121 button, .u121 .f120-av-nom, .u121 .f120-av-sous, .u121 .f120-av-temoin-texte, .u121 [data-f120-etat]')
    .forEach(n => { if (!n.getClientRects().length || !(n.innerText || '').trim()) return; const f = fondDe(n); let t = lire(getComputedStyle(n).color) || [0, 0, 0, 1]; t = sur(t, f, t[3]);
      const a = lum(t), b = lum(f); out.push({qui: (n.className || n.tagName) + ' « ' + n.innerText.trim().slice(0, 30) + ' »', ratio: Math.round((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) * 100) / 100}); });
  return {faibles: out.filter(x => x.ratio < seuil), nombre: out.length};
}"""
VISAGE = """() => (window.axiorhubVisage117 ? window.axiorhubVisage117.actifs() : []).filter(c => c.element.isConnected && c.element.closest('#f120-avatar'))"""
TOUS_LES_ACCES = ('#a92-pause', '.a89-mission', '#ax95-actuellement', '#c5614-routines', '#a89-travail', '#ab120-situation', '#f96-decider', 'details.f96-options > summary')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _semer(banc):
    """Points à décider, audience, rendez-vous, documents prêts (dates relatives, heure du cabinet)."""
    from zoneinfo import ZoneInfo
    from agent import audiences5688
    nav = _nav()
    nav._accueil96(banc)                                   # Claire, échéance confirmée du jour (DOS-002), date à vérifier (DOS-001), document, météo
    semis = nav._semis5695()
    z = ZoneInfo('Europe/Paris')
    jour = nav._jour_du_cabinet()
    maintenant = datetime.now(timezone.utc)
    with banc.desk() as d:
        semis.schemas(d)
        semis.echeance(d, 'banc-u121-demain', 'DOS-003', (jour + timedelta(days=1)).isoformat(), 'confirmee')
        semis.echeance(d, 'banc-u121-semaine', 'DOS-001', (jour + timedelta(days=5)).isoformat(), 'confirmee')
        semis.evenement(d, 'banc-u121-rdv', 'Rendez-vous client fictif', maintenant + timedelta(hours=2), 60, 'DOS-001')
        semis.prepare(d, 'u121-note', 'Note fictive à relire', 'note', 'DOS-002')
        audiences5688.schema(d)
        debut = datetime.combine(jour + timedelta(days=1), dtime(9, 0), z).astimezone(timezone.utc)
        horodate = maintenant.isoformat(timespec='seconds')
        d.db.execute('INSERT INTO audiences5688(id,matter,juridiction,type_audience,title,starts,ends,statut,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)',
                     ('banc-u121-aud', 'DOS-003', 'Tribunal judiciaire fictif', 'autre', 'Audience fictive', debut.isoformat(), (debut + timedelta(hours=1)).isoformat(),
                      'a_venir', horodate, horodate))
        d.db.commit()


def _ouvrir(s, p):
    s.aller('/aujourdhui')
    p.wait_for_selector('[data-u121]', timeout=int(10000 * _facteur()))
    verifier(p.evaluate(FAUSSE_VOIX), 'lecture vocale (window.axiorhubVoix) absente de la page')


def _sortie(banc):
    sortie = Path(getattr(banc, 'sortie', None) or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    return sortie


def _capture(s, chemin):
    p = s.page
    p.screenshot(path=str(chemin), mask=[p.locator(m) for m in ('.cx48-user', '.ws-user', '#cx48-ident', '#cx48-pass')])


def p121u_essentiel(banc, s):
    p, sortie, f = s.page, _sortie(banc), _facteur()
    banc.poser_presentation(None)                          # défaut du produit : « Essentiel » pour tous les comptes
    _semer(banc)
    s.context.add_init_script(FAUX_MICRO)
    # 5.6.124 : l'apparition est notée dès qu'elle commence (l'attribut est retiré après 1,6 s ; sur une machine lente la page met plus longtemps à se calmer)
    s.context.add_init_script("""(() => { window.__u121Entree = false;
      const vu = () => { const r = document.documentElement; if (r && r.hasAttribute('data-u121-entree')) window.__u121Entree = true; };
      new MutationObserver(vu).observe(document, {attributes: true, subtree: true, attributeFilter: ['data-u121-entree']}); })();""")
    p.set_viewport_size({'width': 1366, 'height': 768})
    s.connecter()
    _ouvrir(s, p)                                          # premier passage (cache du navigateur chaud pour la mesure)
    _ouvrir(s, p)
    p.wait_for_timeout(int(1800 * f))                      # fin de l'apparition éventuelle
    m = mesure = p.evaluate(MESURES)
    print('    1366 × 768 : présentation %s, FCP %s ms (HTML reçu à %s ms, DOMContentLoaded %s ms), cliquables %d, hauteur %d/%d, largeur %d/%d' % (
        m['presentation'], m['fcp'], m['html'], m['dcl'], m['cliquables'], m['hauteur'], m['fenetre'], m['largeur'], m['fenetreL']))
    print('    cliquables : %s' % ' | '.join(m['liste']))
    verifier(m['presentation'] == 'essentiel', 'Essentiel n’est pas la présentation par défaut : %s' % m['presentation'])
    verifier(m['hauteur'] <= m['fenetre'] + 1, 'défilement vertical en Essentiel à 1366 × 768 : %d > %d' % (m['hauteur'], m['fenetre']))
    verifier(m['largeur'] <= m['fenetreL'] + 1, 'défilement horizontal à 1366 × 768')
    verifier(m['cliquables'] <= 12, 'plus de 12 éléments cliquables au premier écran : %d (%s)' % (m['cliquables'], m['liste']))
    verifier(m['fcp'] is not None and m['fcp'] < 300 * f, 'première impression trop lente : %s ms' % m['fcp'])
    verifier(m['h1'] == 1, 'un seul titre de niveau 1 visible attendu : %d' % m['h1'])
    # 5.6.121 (lot PB) : trois listes À décider · À relire · Terminé ; « Ma journée » devient une ligne discrète au-dessus
    verifier(m['cartes'] == ['u121-decider', 'u121-relire', 'u121-termine'], 'cartes inattendues : %s' % m['cartes'])
    phrase = m['phrase']
    verifier(phrase.startswith('Bonjour Claire.') or phrase.startswith('Bon après-midi Claire.') or phrase.startswith('Bonsoir Claire.'), 'phrase : %r' % phrase)
    verifier('4 décisions vous attendent' in phrase, 'nombre de décisions faux dans la phrase : %r' % phrase)
    verifier('une audience demain à 9 h' in phrase, 'prochaine audience absente de la phrase : %r' % phrase)
    verifier('2 points urgents.' in phrase, 'urgences (échéances du jour et du lendemain) : %r' % phrase)
    verifier(p.locator('#u121-decider .u121-ligne').count() == 2 and 'et 2 de plus dans « Tout voir »' in p.locator('#u121-decider').inner_text(),
             'carte À décider : deux lignes et la suite')
    journee = p.locator('#u121-journee').inner_text()
    verifier('Rendez-vous client fictif' in journee and 'Audience demain à 9 h' in journee and '1 échéance confirmée aujourd’hui' in journee, 'ligne Ma journée : %r' % journee)
    verifier(p.locator('#u121-relire .u121-ligne').count() == 1 and 'de plus dans « Tout voir »' in p.locator('#u121-relire').inner_text(), 'liste À relire : un document et la suite')
    verifier('Situation du cabinet' in m['situation'] and 'échéance' in m['situation'], 'ligne de la Situation du cabinet : %r' % m['situation'])
    verifier(p.locator('#u121-reste').is_hidden(), 'le reste de la page est visible en Essentiel')
    # rien ne bouge sans raison : mêmes boîtes 4 s plus tard, aucun décalage de mise en page
    avant = p.evaluate(BOITES)
    p.wait_for_timeout(int(4000 * f))
    apres = p.evaluate(BOITES)
    verifier(avant == apres, 'des blocs ont bougé sans action : %s → %s' % (avant, apres))
    cls = p.evaluate('() => window.__u121cls || 0')
    verifier(cls < 0.001, 'décalage de mise en page mesuré (CLS %.4f) : %s' % (cls, p.evaluate('() => JSON.stringify(window.__u121bouge || [])')))
    _capture(s, sortie / 'lot-UI-1366-clair.png')
    s.propre('Essentiel 1366 × 768')

    # ------------------------------------------------------------------ avatar vivant au repos : respiration, visage, regard ; onglet caché
    portrait = '#f120-avatar .f120-av-portrait'
    verifier(p.locator('#u121 #f120-avatar').count() == 1, 'l’avatar n’est pas dans l’en-tête Essentiel')
    verifier(p.evaluate('(s) => getComputedStyle(document.querySelector(s)).animationName', portrait) == 'u121-souffle', 'pas de respiration au repos')
    for _ in range(int(80 * f)):
        if p.evaluate('() => (%s)().length' % VISAGE):
            break
        p.wait_for_timeout(100)
    vivant = p.evaluate('() => { const c = (%s)().pop(); return c ? c.enBoucle() : null; }' % VISAGE)
    verifier(vivant is True, 'le visage ne vit pas au repos (boucle : %s)' % vivant)
    cout = p.evaluate("""async () => { const c = (%s)().pop(); await new Promise(r => setTimeout(r, 3200)); return c.mesure(); }""" % VISAGE)
    print('    coût du visage au repos : %s ms de rendu par seconde (%s images/s, rendu %s)' % (cout['ms_par_s'], cout['images_par_s'], cout['rendu']))
    verifier(cout['ms_par_s'] < 50, 'coût du visage au repos supérieur à 5 %% d’un cœur : %s ms/s' % cout['ms_par_s'])
    boite = p.locator(portrait).bounding_box()
    p.mouse.move(boite['x'] + boite['width'] + 500, boite['y'] + 300)
    p.wait_for_timeout(200)
    regard = p.evaluate('(s) => getComputedStyle(document.querySelector(s)).getPropertyValue("--u121-rx")', portrait)
    verifier(regard.strip() not in ('', '0', '0px', '0.00px'), 'le regard ne suit pas le pointeur : %r' % regard)
    cache = p.evaluate("""async (s) => {
      Object.defineProperty(document, 'hidden', {value: true, configurable: true}); Object.defineProperty(document, 'visibilityState', {value: 'hidden', configurable: true});
      document.dispatchEvent(new Event('visibilitychange')); await new Promise(r => setTimeout(r, 400));
      const c = (%s)().pop(); const r = {marque: document.documentElement.hasAttribute('data-u121-cache'), etat: getComputedStyle(document.querySelector(s)).animationPlayState, boucle: c ? c.enBoucle() : null};
      delete document.hidden; delete document.visibilityState; document.dispatchEvent(new Event('visibilitychange')); return r; }""" % VISAGE, portrait)
    verifier(cache['marque'] and cache['etat'] == 'paused' and cache['boucle'] is False, 'onglet caché : animation non suspendue %s' % cache)
    p.wait_for_timeout(300)
    s.propre('avatar vivant')

    # ------------------------------------------------------------------ « Me résumer ma journée » : lecture seule, jamais de micro
    p.evaluate(FAUSSE_VOIX)
    p.click('[data-u121-resumer]')
    p.wait_for_timeout(int(1200 * f))
    verifier(p.get_attribute('[data-u121-resumer]', 'aria-pressed') == 'true', 'le bouton ne dit pas la lecture en cours')
    for _ in range(int(60 * f)):
        if p.get_attribute('[data-u121-resumer]', 'aria-pressed') == 'false':
            break
        p.wait_for_timeout(100)
    etat = p.evaluate('() => ({dits: window.__u121dits, etats: window.__u121etats, micro: window.__u121micro, carte: document.querySelector("#f120-avatar").dataset.etat})')
    print('    résumé lu (%d caractères) : %s' % (len(etat['dits'][0]) if etat['dits'] else 0, (etat['dits'] or [''])[0][:220]))
    verifier(len(etat['dits']) == 1, 'résumé non lu (ou lu plusieurs fois) : %s' % etat['dits'])
    dit = etat['dits'][0]
    verifier(dit.startswith(' '.join(phrase.split())) and 'À décider.' in dit and 'DOS-002' in dit and 'Rendez-vous client fictif' in dit
             and re.search(r'\d+ documents? prêts? à relire\.', dit), 'résumé incomplet : %r' % dit)
    verifier(35 <= len(dit.split()) <= 80, 'résumé hors de la durée visée (environ 20 s) : %d mots' % len(dit.split()))
    verifier('reflexion' in etat['etats'] and 'parole' in etat['etats'] and etat['carte'] == 'arrete', 'états de l’avatar pendant la lecture : %s' % etat)
    verifier(etat['micro'] == 0, 'le micro a été demandé pendant le résumé (%d)' % etat['micro'])
    p.click('[data-u121-resumer]')                          # second clic : arrêt
    p.wait_for_timeout(300)
    p.click('[data-u121-resumer]')
    p.wait_for_timeout(200)
    verifier(p.get_attribute('[data-u121-resumer]', 'aria-pressed') == 'false', 'second clic : lecture non arrêtée')
    verifier(p.evaluate('() => window.__u121micro') == 0, 'micro demandé')
    s.propre('Me résumer ma journée')

    # ------------------------------------------------------------------ sombre : contrastes ; captures
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300)
    c = p.evaluate(CONTRASTES, 4.5)
    verifier(c['nombre'] > 20 and not c['faibles'], 'sombre : contrastes insuffisants %s' % c['faibles'][:6])
    _capture(s, sortie / 'lot-UI-1366-sombre.png')
    p.emulate_media(color_scheme='light')
    p.wait_for_timeout(200)
    c = p.evaluate(CONTRASTES, 4.5)
    verifier(c['nombre'] > 20 and not c['faibles'], 'clair : contrastes insuffisants %s' % c['faibles'][:6])
    s.propre('contrastes')

    # ------------------------------------------------------------------ « Tout voir » : toute fonction à deux clics au plus
    p.click('[data-u121-tout]')
    p.wait_for_timeout(int(600 * f))
    verifier(p.get_attribute('[data-u121-tout]', 'aria-expanded') == 'true', '« Tout voir » : état non annoncé')
    absents = [sel for sel in TOUS_LES_ACCES if not p.locator(sel).first.is_visible()]
    verifier(not absents, '« Tout voir » : accès encore cachés %s' % absents)
    p.locator('#ax95-actuellement').scroll_into_view_if_needed()
    _capture(s, sortie / 'lot-UI-tout-voir.png')
    p.click('[data-u121-tout]')
    p.wait_for_timeout(300)
    verifier(p.locator('#u121-reste').is_hidden(), '« Masquer le détail » sans effet')
    s.aller('/aujourdhui#a89-travail')                      # une ancre vers un bloc masqué le déplie
    p.wait_for_timeout(int(500 * f))
    verifier(p.locator('#a89-travail').is_visible(), 'ancre vers « Travail préparé » : bloc toujours masqué')
    s.propre('Tout voir')

    # ------------------------------------------------------------------ « Affichage complet » mémorisé pour la personne, retour « Essentiel »
    s.aller('/aujourdhui')
    with p.expect_response(lambda r: '/accueil/presentation' in r.url) as rep:
        p.click('a[data-u121-bascule="complet"]')
    verifier(rep.value.ok, 'choix « Affichage complet » refusé : HTTP %d' % rep.value.status)
    p.wait_for_selector('#c530[data-u121-presentation="complet"]', timeout=int(10000 * f))
    _nav().attendre_calme(p)
    verifier(p.locator('a[data-u121-bascule="essentiel"]').is_visible(), 'bouton « Essentiel » absent de la présentation complète')
    # 5.6.124 : page rendue en « Essentiel » : bascule sur place (cartes repliées, présentation complète montrée), sans rechargement
    verifier(p.locator('.u121-cartes').is_hidden() and p.locator('.f96-rang').is_visible(), 'présentation complète inattendue')
    s.aller('/aujourdhui')
    verifier(p.locator('#u121').count() == 0 and p.locator('.f96-rang').is_visible(), 'présentation complète inattendue après rechargement')
    verifier(p.get_attribute('#c530', 'data-u121-presentation') == 'complet', 'choix « Complet » non mémorisé')
    with banc.desk() as d:
        from agent import aujourdhui56121
        verifier(d.settings(aujourdhui56121.CLE + 'cabinet') == 'complet', 'choix non enregistré pour la personne')
    p.set_viewport_size({'width': 1366, 'height': 900})
    _capture(s, sortie / 'lot-UI-complet.png')
    p.set_viewport_size({'width': 1366, 'height': 768})
    with p.expect_response(lambda r: '/accueil/presentation' in r.url):
        p.click('a[data-u121-bascule="essentiel"]')
    p.wait_for_selector('#c530[data-u121-presentation="essentiel"]', timeout=int(10000 * f))
    _nav().attendre_calme(p)
    refus = p.evaluate("""async () => { const r = await fetch(document.querySelector('a[data-u121-bascule]').dataset.url, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': document.querySelector('meta[name="axiorhub-csrf"]').content}, body: JSON.stringify({presentation: 'tout'})});
      return {statut: r.status, corps: await r.json()}; }""")
    verifier(refus['statut'] == 400 and 'Présentation inconnue' in refus['corps'].get('message', ''), 'valeur inconnue : refus illisible %s' % refus)
    s.console[:] = []
    s.erreurs[:] = [x for x in s.erreurs if '400' not in x]
    s.propre('Affichage complet puis Essentiel')

    # ------------------------------------------------------------------ 1920 × 1080, 390 px
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/aujourdhui')
    m = p.evaluate(MESURES)
    verifier(m['hauteur'] <= m['fenetre'] + 1 and m['largeur'] <= m['fenetreL'] + 1, '1920 × 1080 : défilement %s' % {k: m[k] for k in ('hauteur', 'fenetre', 'largeur')})
    _capture(s, sortie / 'lot-UI-1920-clair.png')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/aujourdhui')
    m = p.evaluate(MESURES)
    verifier(m['largeur'] <= m['fenetreL'] + 1, '390 px : défilement horizontal (%d)' % m['largeur'])
    colonnes = p.evaluate("() => getComputedStyle(document.querySelector('.u121-cartes')).gridTemplateColumns.split(' ').length")
    verifier(colonnes == 1, '390 px : les cartes ne sont pas en une colonne (%d)' % colonnes)
    p.screenshot(path=str(sortie / 'lot-UI-390.png'), full_page=True, mask=[p.locator(x) for x in ('.cx48-user', '.ws-user')])
    s.propre('1920 et 390 px')

    # ------------------------------------------------------------------ « moins d'animations » : aucun mouvement
    p.set_viewport_size({'width': 1366, 'height': 768})
    p.emulate_media(reduced_motion='reduce')
    p.evaluate('() => sessionStorage.removeItem("axiorhub-u121-vu")')     # même la première ouverture n'anime rien
    s.aller('/aujourdhui')
    p.wait_for_timeout(int(1500 * f))
    anim = p.evaluate("""() => document.getAnimations().filter(a => a.playState === 'running' && a.effect && a.effect.target && a.effect.target.closest &&
      a.effect.target.closest('.u121, #f120-avatar')).map(a => a.animationName || a.constructor.name)""")
    verifier(not anim, 'animations malgré « moins d’animations » : %s' % anim)
    verifier(not p.evaluate('() => window.__u121Entree === true || document.documentElement.hasAttribute("data-u121-entree")'), 'apparition malgré « moins d’animations »')
    verifier(p.locator('#f120-avatar canvas.v117-visage').count() == 0, 'visage animé malgré « moins d’animations »')
    p.mouse.move(10, 10)
    p.wait_for_timeout(100)
    verifier(p.evaluate('() => getComputedStyle(document.querySelector("#f120-avatar .f120-av-portrait")).translate') in ('none', '0px', '0px 0px'), 'le regard bouge malgré « moins d’animations »')
    p.emulate_media(reduced_motion='no-preference')
    s.propre('moins d’animations')
    # ------------------------------------------------------------------ première ouverture de la session : apparition une fois, puis plus
    p.evaluate('() => sessionStorage.removeItem("axiorhub-u121-vu")')
    s.aller('/aujourdhui')
    premiere = p.evaluate('() => window.__u121Entree === true')
    s.aller('/aujourdhui')
    seconde = p.evaluate('() => window.__u121Entree === true || document.documentElement.hasAttribute("data-u121-entree")')
    verifier(premiere and not seconde, 'apparition : première ouverture %s, suivante %s (attendu : une seule fois)' % (premiere, seconde))
    s.propre('apparition une fois')
    verifier(banc.modele.nombre() == 0, 'le modèle a été appelé (%d)' % banc.modele.nombre())
    (sortie / 'lot-UI-mesures.json').write_text(json.dumps({k: mesure[k] for k in ('fcp', 'html', 'dcl', 'cliquables', 'hauteur', 'fenetre', 'liste')} | {'cout_visage_repos': cout}, ensure_ascii=False), encoding='utf-8')


PARCOURS = (('P121u', 'Aujourd’hui « Essentiel » par défaut : sans défilement à 1366 × 768, 12 éléments cliquables au plus, première impression < 300 ms, '
             'rien qui bouge ; phrase et cartes ; Me résumer ma journée (sans micro) ; avatar vivant (onglet caché, coût) ; Tout voir ; Affichage complet '
             'mémorisé ; sombre, 1920, 390 px ; moins d’animations', p121u_essentiel),)
