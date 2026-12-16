"""5.6.120 (lot AV) : parcours P120a du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

P120a — page Aujourd'hui, carte de l'avatar à côté de la météo (faux OpenWeather du lot accueil, prénom fictif Claire) :
- micro simulé dans la page (flux silencieux du navigateur à la place de ``getUserMedia`` : aucun vrai micro, aucune transcription) ; voix
  simulée (``window.axiorhubVoix.speak`` enregistre la phrase et rend « terminé » : aucun moteur de synthèse) ; dictée déclarée active dans la
  configuration du banc (rien n'est transcrit : le flux est muet) ;
- 1920 × 1080, clair : carte à gauche de la météo, témoin « Micro coupé » (diode rouge) ; clic sur l'avatar → phrase d'accueil émise
  (« Bonjour » ou « Bonsoir » selon l'heure du compte, prénom, question), avatar « parle » puis « À l'écoute » (diode verte), fenêtre flottante
  NON ouverte, mode « discussion » ; 5.6.122 : clic sur le micro → écoute coupée (piste muette) sans arrêter la conversation, second clic sur le
  micro → écoute reprise ; second clic sur l'avatar → arrêté (diode rouge), micro coupé (pistes arrêtées) ; « + » → fenêtre flottante de la
  conversation, sans rouvrir le micro ; clavier : Entrée démarre, Espace arrête, focus visible ; contrastes ≥ 4,5:1 ;
- micro refusé : la carte le dit en clair, diode rouge ; dictée absente : la carte le dit, diode rouge ;
- sombre (système) en Classique et en Épuré : contrastes ≥ 4,5:1 ; 390 × 844 : carte sous la salutation, sans défilement horizontal ;
- « Options d'accueil » : la carte se masque, rien n'est plus chargé ; aucune requête externe, aucune erreur JavaScript ni CSP, aucun appel au modèle.
Captures (dossier de sortie du banc) : lot-AV-1920-clair.png, lot-AV-1920-ecoute.png, lot-AV-1920-sombre.png, lot-AV-1920-epure-sombre.png,
lot-AV-390.png, lot-AV-carte-*.png.
"""
import json
from pathlib import Path

FAUX_MICRO = """(() => {
  const md = navigator.mediaDevices || (navigator.mediaDevices = {});
  window.__f120micro = 0; window.__f120pistes = []; window.__f120refus = false;
  md.getUserMedia = async () => {
    if (window.__f120refus) throw new DOMException('Permission denied', 'NotAllowedError');
    const ctx = new AudioContext(), osc = ctx.createOscillator(), gain = ctx.createGain(), dest = ctx.createMediaStreamDestination();
    gain.gain.value = 0; osc.connect(gain); gain.connect(dest); osc.start();      // flux muet : aucune parole détectée, rien n'est transcrit
    window.__f120micro += 1; dest.stream.getTracks().forEach(t => window.__f120pistes.push(t));
    return dest.stream;
  };
})();"""
# Voix simulée et relevé des états de la carte (installés après le chargement : v5694-voix.js est déjà là)
OUTILS = """() => {
  window.__f120dits = []; window.__f120etats = [];
  if (window.axiorhubVoix && !window.axiorhubVoix.__f120) {
    window.axiorhubVoix.speak = async (texte) => { window.__f120dits.push(String(texte)); await new Promise(r => setTimeout(r, 1500)); return {statut: 'termine'}; };
    window.axiorhubVoix.__f120 = true;
  }
  const c = document.querySelector('[data-f120-avatar="carte"]');
  if (c && !c.__f120obs) { c.__f120obs = new MutationObserver(() => window.__f120etats.push(c.dataset.etat)); c.__f120obs.observe(c, {attributes: true, attributeFilter: ['data-etat']}); }
  return Boolean(c);
}"""
ETAT = """() => { const c = document.querySelector('[data-f120-avatar="carte"]'); const t = c.querySelector('[data-f120-temoin]'), b = c.querySelector('[data-f120-parler]');
  const diode = getComputedStyle(c.querySelector('.f120-av-diode')).backgroundColor, barre = c.querySelector('.f120-av-barre');
  const d = document.querySelector('#ws-ai-dock'), v = document.querySelector('#voice568-panel'), m = document.querySelector('#voice568-panel select[aria-label="Mode vocal"]');
  return {carte: c.dataset.etat, temoin: t.dataset.etat, texte: t.innerText.trim(), presse: b.getAttribute('aria-pressed'), diode,
          barre: barre ? getComputedStyle(barre).display !== 'none' : false, message: c.querySelector('[data-f120-etat]').textContent,
          erreur: c.querySelector('[data-f120-etat]').hasAttribute('data-erreur'), dock: d ? !d.hidden : null, volet: v ? !v.hidden : null,
          mode: m ? m.value : '', enCours: Boolean(window.axiorhubVoice && window.axiorhubVoice.running()), micro: window.__f120micro,
          pistes: (window.__f120pistes || []).map(x => x.readyState), dits: window.__f120dits || [], etats: window.__f120etats || []}; }"""
# Contraste texte/fond des textes de la carte (même calcul que P119w : fonds composés jusqu'au premier fond opaque)
CONTRASTES = r"""(seuil) => {
  const lire = c => { const m = (c || '').match(/[\d.]+/g); return m && m.length >= 3 ? [+m[0], +m[1], +m[2], m[3] === undefined ? 1 : +m[3]] : null; };
  const lum = c => { const v = c.slice(0, 3).map(x => { x /= 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const sur = (h, b, a) => [0, 1, 2].map(i => h[i] * a + b[i] * (1 - a)).concat(1);
  const base = lire(getComputedStyle(document.documentElement).backgroundColor) || [255, 255, 255, 1];
  const fondDe = n => { const pile = []; for (let x = n; x; x = x.parentElement) { const c = lire(getComputedStyle(x).backgroundColor); if (c && c[3] > 0) { pile.push(c); if (c[3] >= 1) break; } }
    let f = base[3] >= 1 ? base : [255, 255, 255, 1]; for (let i = pile.length - 1; i >= 0; i--) f = sur(pile[i], f, pile[i][3]); return f; };
  const ratio = (n, prop) => { const f = fondDe(n.parentElement || n); let t = lire(getComputedStyle(n)[prop]) || [0, 0, 0, 1]; t = sur(t, f, t[3]);
    const a = lum(t), b = lum(f); return Math.round((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) * 100) / 100; };
  const out = [];
  document.querySelectorAll('#f120-avatar .f120-av-nom, #f120-avatar .f120-av-sous, #f120-avatar .f120-av-temoin-texte, #f120-avatar [data-f120-etat], #f120-avatar .f120-av-plus, .f120-avatar-off a')
    .forEach(n => { if (n.getClientRects().length) out.push({qui: n.className || n.tagName, ratio: ratio(n, 'color')}); });
  const diode = document.querySelector('#f120-avatar .f120-av-diode');   // élément graphique : 3:1 au moins contre le fond de la carte
  if (diode) out.push({qui: 'diode', ratio: ratio(diode, 'backgroundColor'), graphique: true});
  return {seuil, faibles: out.filter(x => x.ratio < (x.graphique ? 3 : seuil)), tous: out};
}"""
SANS_DEFILEMENT = 'document.scrollingElement.scrollWidth <= window.innerWidth + 1'
ROUGE = ('rgb(218, 30, 40)', 'rgb(255, 131, 137)')
VERT = ('rgb(25, 128, 56)', 'rgb(66, 190, 101)')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _regler(banc, mise_a_jour):
    from agent.common import private_json
    cfg = json.loads(Path(banc.config_path).read_text(encoding='utf-8'))
    ancien = cfg.get('audio')
    mise_a_jour(cfg)
    private_json(banc.config_path, cfg)
    return ancien


def _attendre(p, condition, quoi, essais=60):
    from parcours_delai import facteur
    for _ in range(int(essais * facteur())):
        e = p.evaluate(ETAT)
        if condition(e):
            return e
        p.wait_for_timeout(100)
    verifier(False, '%s : état de la carte %s' % (quoi, {k: v for k, v in p.evaluate(ETAT).items() if k != 'etats'}))


def _contraste(p, lieu):
    r = p.evaluate(CONTRASTES, 4.5)
    verifier(r['tous'] and not r['faibles'], '%s : contraste insuffisant %s' % (lieu, r['faibles'] or 'aucun texte mesuré'))
    return r['tous']


def _ouvrir_page(s, p):
    s.aller('/aujourdhui')
    p.wait_for_selector('[data-f120-avatar="carte"]', timeout=10000)
    verifier(p.evaluate(OUTILS), 'carte de l’avatar absente')
    p.wait_for_timeout(300)


def p120a_avatar(banc, s):
    nav = _nav()
    from agent import assistant567, meteo5696
    from zoneinfo import ZoneInfo
    from datetime import datetime
    p, sortie = s.page, Path(banc.sortie or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    nav._accueil96(banc)                                          # prénom Claire, météo réglée (faux OpenWeather), échéances fictives
    with banc.desk() as d:                                        # micro brut (sans Alkove) : aucun modèle de voix à charger pendant l'essai
        avant = {k: assistant567.profile(d, 'cabinet')[k] for k in ('voice_isolation', 'stop_on_silence')}
        assistant567.save_profile(d, {'voice_isolation': False, 'stop_on_silence': False}, 'cabinet')
    ancien_audio = _regler(banc, lambda cfg: cfg.update({'audio': dict(cfg.get('audio') or {}, enabled=True)}))
    s.context.add_init_script(FAUX_MICRO)
    try:
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        _ouvrir_page(s, p)
        p.wait_for_selector('[data-f96-meteo][data-statut="ok"]', timeout=10000)
        # ------------------------------------------------------------------ 1. carte au repos, à gauche de la météo
        carte, meteo = p.locator('#f120-avatar').bounding_box(), p.locator('#f96-meteo').bounding_box()
        verifier(carte['x'] + carte['width'] <= meteo['x'] + 1 and abs(carte['y'] - meteo['y']) < 40, 'carte pas à gauche de la météo : %s / %s' % (carte, meteo))
        verifier(carte['x'] > 900, 'carte de l’avatar pas à droite de l’en-tête : %s' % carte)
        for bouton in ('#a92-pause', '.a89-mission'):
            boite = p.locator(bouton).bounding_box()
            verifier(boite and nav._sans_recouvrement(carte, boite), 'la carte de l’avatar recouvre %s' % bouton)
        verifier(p.locator('#f120-avatar img, #f120-avatar svg.v96-portrait, #f120-avatar canvas').count() >= 1, 'avatar non affiché')
        e = p.evaluate(ETAT)
        verifier((e['carte'], e['temoin'], e['texte'], e['presse'], e['barre']) == ('arrete', 'arrete', 'Micro coupé', 'false', True), 'repos : %s' % e)
        verifier(e['diode'] in ROUGE, 'diode non rouge au repos : %s' % e['diode'])
        verifier(e['micro'] == 0 and not e['enCours'], 'micro ouvert sans geste : %s' % e)     # aucun démarrage automatique
        _contraste(p, 'clair')
        p.locator('.f96-tete').screenshot(path=str(sortie / 'lot-AV-1920-clair.png'))
        p.locator('#f120-avatar').screenshot(path=str(sortie / 'lot-AV-carte-repos.png'))
        s.propre('carte au repos')

        # ------------------------------------------------------------------ 2. clic : accueil dit, écoute, fenêtre flottante non ouverte
        fuseau = p.evaluate("document.querySelector('#f96-bandeau')?.dataset.fuseau || ''") or 'Europe/Paris'   # fuseau du compte (bandeau)
        heure = datetime.now(ZoneInfo(fuseau)).hour
        p.click('[data-f120-parler]')
        e = _attendre(p, lambda x: x['dits'], 'phrase d’accueil')
        dit = e['dits'][0]
        verifier(dit.endswith(', sur quel dossier ou quelle question voulez-vous travailler ?') and ' Claire, ' in dit, 'phrase d’accueil : %r' % dit)
        attendu = 'Bonsoir' if (heure >= 18 or heure < 5) else 'Bonjour'
        verifier(dit.split(' ')[0] in ('Bonjour', 'Bonsoir'), 'salutation : %r' % dit)
        if heure not in (4, 5, 17, 18):                                # à la frontière d'une heure, la seconde peut basculer
            verifier(dit.startswith(attendu), 'salutation %r à %d h (attendu %s)' % (dit, heure, attendu))
        e = _attendre(p, lambda x: x['carte'] == 'parole', 'avatar qui parle')
        verifier(e['temoin'] == 'ecoute' and e['diode'] in VERT, 'pendant l’accueil : témoin %s, diode %s' % (e['temoin'], e['diode']))
        p.locator('#f120-avatar').screenshot(path=str(sortie / 'lot-AV-carte-parole.png'))
        e = _attendre(p, lambda x: x['carte'] == 'ecoute', 'à l’écoute')
        verifier((e['temoin'], e['texte'], e['presse'], e['barre']) == ('ecoute', 'À l’écoute', 'true', False), 'écoute : %s' % e)
        verifier(e['diode'] in VERT, 'diode non verte à l’écoute : %s' % e['diode'])
        verifier(e['dock'] is False and e['volet'] is False, 'la fenêtre flottante s’est ouverte : dock %s, volet %s' % (e['dock'], e['volet']))
        verifier(e['mode'] == 'conversation' and e['enCours'] and e['micro'] == 1, 'conversation non démarrée en discussion : %s' % e)
        verifier('parole' in e['etats'] and len(e['dits']) == 1, 'états relevés : %s ; phrases : %s' % (e['etats'], e['dits']))
        _contraste(p, 'clair, à l’écoute')
        p.locator('.f96-tete').screenshot(path=str(sortie / 'lot-AV-1920-ecoute.png'))
        p.locator('#f120-avatar').screenshot(path=str(sortie / 'lot-AV-carte-ecoute.png'))
        s.propre('démarrage par l’avatar')

        # ------------------------------------------------------------------ 2 bis. 5.6.122 : le micro coupe l'ÉCOUTE seulement, la conversation continue
        pistes_actives = "() => (window.__f120pistes || []).filter(t => t.readyState === 'live').map(t => t.enabled)"
        p.click('[data-f120-micro]')
        e = _attendre(p, lambda x: x['temoin'] == 'arrete', 'micro coupé par le bouton du micro')
        verifier(e['enCours'] and e['presse'] == 'true' and e['texte'] == 'Micro coupé' and e['diode'] in ROUGE,
                 'le micro a arrêté la conversation ou le témoin ne le dit pas : %s' % e)
        verifier(p.evaluate(pistes_actives) == [False], 'micro non rendu muet : %s' % p.evaluate(pistes_actives))
        verifier(p.get_attribute('[data-f120-micro]', 'aria-pressed') == 'false', 'état du bouton du micro non annoncé')
        p.click('[data-f120-micro]')
        e = _attendre(p, lambda x: x['temoin'] == 'ecoute', 'écoute reprise par le bouton du micro')
        verifier(e['enCours'] and e['diode'] in VERT and p.evaluate(pistes_actives) == [True], 'écoute non reprise : %s' % e)
        s.propre('micro coupé puis repris')

        # ------------------------------------------------------------------ 3. second clic : arrêté, micro coupé
        p.click('[data-f120-parler]')
        e = _attendre(p, lambda x: x['temoin'] == 'arrete' and not x['enCours'], 'arrêt')
        verifier(e['presse'] == 'false' and e['diode'] in ROUGE and e['barre'] and e['texte'] == 'Micro coupé', 'arrêt : %s' % e)
        verifier(e['pistes'] and all(x == 'ended' for x in e['pistes']), 'micro non coupé : %s' % e['pistes'])
        verifier('micro coupé' in e['message'], 'message d’arrêt : %r' % e['message'])
        s.propre('arrêt par l’avatar')

        # ------------------------------------------------------------------ 4. « + » : fenêtre flottante, sans rouvrir le micro
        p.click('[data-f120-ouvrir]')
        p.wait_for_timeout(400)
        e = p.evaluate(ETAT)
        verifier(e['dock'] and e['volet'], '« + » n’ouvre pas la fenêtre de la conversation vocale : %s' % e)
        verifier(e['micro'] == 1 and not e['enCours'], '« + » a rouvert le micro : %s' % e)
        p.click('#ws-ai-close')
        p.wait_for_timeout(300)
        verifier(p.evaluate(ETAT)['dock'] is False, 'fenêtre non refermée')
        s.propre('« + »')

        # ------------------------------------------------------------------ 5. clavier : Entrée démarre, Espace arrête, focus visible
        p.locator('[data-f120-ouvrir]').focus()
        p.keyboard.press('Shift+Tab')       # 5.6.122 : le bouton du micro, entre l'avatar et « + », reçoit d'abord le focus (visible)
        micro = p.evaluate("() => { const b = document.activeElement; return {micro: b.matches('[data-f120-micro]'), visible: b.matches(':focus-visible'), "
                           "contour: getComputedStyle(b).outlineStyle}; }")
        verifier(micro['micro'] and micro['visible'] and micro['contour'] != 'none', 'focus du micro : %s' % micro)
        p.keyboard.press('Shift+Tab')
        focus = p.evaluate("""() => { const b = document.activeElement; const cs = getComputedStyle(b);
            return {avatar: b.matches('[data-f120-parler]'), visible: b.matches(':focus-visible'), contour: cs.outlineStyle + ' ' + cs.outlineWidth}; }""")
        verifier(focus['avatar'] and focus['visible'] and not focus['contour'].startswith('none'), 'focus de l’avatar : %s' % focus)
        p.evaluate('() => { window.__f120dits = []; }')
        p.keyboard.press('Enter')
        e = _attendre(p, lambda x: x['dits'] and x['carte'] == 'ecoute', 'Entrée sur l’avatar', essais=80)   # accueil dit, puis écoute
        verifier(len(e['dits']) == 1 and e['dock'] is False, 'Entrée : %s' % e)
        p.keyboard.press('Space')
        _attendre(p, lambda x: x['temoin'] == 'arrete' and not x['enCours'], 'Espace sur l’avatar')
        s.propre('clavier')

        # ------------------------------------------------------------------ 6. micro refusé : dit en clair, diode rouge
        p.evaluate('() => { window.__f120refus = true; }')
        p.click('[data-f120-parler]')
        e = _attendre(p, lambda x: x['erreur'], 'micro refusé')
        verifier(e['message'].startswith('Micro refusé') and e['temoin'] == 'arrete' and e['diode'] in ROUGE, 'micro refusé : %s' % e)
        verifier('Permission denied' not in e['message'], 'texte brut du navigateur affiché : %r' % e['message'])
        p.evaluate('() => { window.__f120refus = false; }')
        s.erreurs[:] = [x for x in s.erreurs if 'NotAllowedError' not in x and 'Permission denied' not in x]
        s.propre('micro refusé')

        # ------------------------------------------------------------------ 6 bis. largeurs intermédiaires (125 %, portable, tablette) : rien ne se chevauche
        for largeur, hauteur in ((1536, 760), (1280, 800), (1024, 768), (800, 900)):
            p.set_viewport_size({'width': largeur, 'height': hauteur})
            p.wait_for_timeout(250)
            verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à %d px' % largeur)
            c, m, b = (p.locator(x).bounding_box() for x in ('#f120-avatar', '#f96-meteo', '#f96-bandeau'))
            verifier(nav._sans_recouvrement(c, m) and nav._sans_recouvrement(c, b), '%d px : carte %s, météo %s, bandeau %s' % (largeur, c, m, b))
            for bouton in ('#a92-pause', '.a89-mission'):
                boite = p.locator(bouton).bounding_box()
                verifier(not boite or nav._sans_recouvrement(c, boite), '%d px : la carte recouvre %s' % (largeur, bouton))
            if largeur in (1280, 1024):
                p.locator('.f96-tete').screenshot(path=str(sortie / ('lot-AV-largeur-%d.png' % largeur)))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('largeurs intermédiaires')

        # ------------------------------------------------------------------ 7. sombre (système), Classique puis Épuré
        for style in ('classique', 'epure'):
            banc.poser_style(style)
            p.emulate_media(color_scheme='dark')
            _ouvrir_page(s, p)
            verifier(p.evaluate('document.documentElement.dataset.theme') == 'dark', 'thème sombre non appliqué (%s)' % style)
            p.click('[data-f120-parler]')
            _attendre(p, lambda x: x['carte'] == 'ecoute', 'écoute en sombre (%s)' % style, essais=80)
            _contraste(p, 'sombre %s, à l’écoute' % style)
            p.locator('.f96-tete').screenshot(path=str(sortie / ('lot-AV-1920-sombre.png' if style == 'classique' else 'lot-AV-1920-epure-sombre.png')))
            p.click('[data-f120-parler]')
            e = _attendre(p, lambda x: x['temoin'] == 'arrete' and not x['enCours'], 'arrêt en sombre (%s)' % style)
            verifier(e['diode'] in ROUGE, 'diode rouge en sombre : %s' % e['diode'])
            _contraste(p, 'sombre %s, arrêté' % style)
            s.propre('sombre %s' % style)
        p.emulate_media(color_scheme='light')
        _ouvrir_page(s, p)
        _contraste(p, 'clair épuré')
        p.locator('.f96-tete').screenshot(path=str(sortie / 'lot-AV-1920-epure-clair.png'))
        banc.poser_style('classique')

        # ------------------------------------------------------------------ 8. 390 px : sous la salutation, sans défilement horizontal
        p.set_viewport_size({'width': 390, 'height': 844})
        _ouvrir_page(s, p)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px')
        b, c, m = (p.locator(x).bounding_box() for x in ('#f96-bandeau', '#f120-avatar', '#f96-meteo'))
        verifier(c['y'] > b['y'] and c['x'] >= 0 and c['x'] + c['width'] <= 391 and m['y'] >= c['y'] + c['height'] - 1, '390 px : bandeau %s, carte %s, météo %s' % (b, c, m))
        verifier(nav._sans_recouvrement(c, p.locator('#a92-pause').bounding_box()), '390 px : la carte couvre la pause')
        plus = p.locator('[data-f120-ouvrir]').bounding_box()
        verifier(plus['x'] + plus['width'] <= c['x'] + c['width'] + 1 and plus['y'] + plus['height'] <= c['y'] + c['height'] + 1, '« + » hors de la carte à 390 px')
        p.click('[data-f120-parler]')
        _attendre(p, lambda x: x['carte'] == 'ecoute', 'écoute à 390 px', essais=80)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px pendant l’écoute')
        p.screenshot(path=str(sortie / 'lot-AV-390.png'))
        p.click('[data-f120-parler]')
        _attendre(p, lambda x: not x['enCours'], 'arrêt à 390 px')
        s.propre('390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})

        # ------------------------------------------------------------------ 9. dictée absente : la carte le dit, diode rouge
        _regler(banc, lambda cfg: cfg.update({'audio': dict(cfg.get('audio') or {}, enabled=False)}))
        _ouvrir_page(s, p)
        if p.evaluate("document.querySelector('meta[name=\"axiorhub-audio\"]')?.content") == 'disabled':
            e = p.evaluate(ETAT)
            verifier(e['erreur'] and 'indisponible' in e['message'] and e['diode'] in ROUGE, 'dictée absente : %s' % e)
            p.click('[data-f120-parler]')
            p.wait_for_timeout(300)
            verifier(p.evaluate(ETAT)['micro'] == 0, 'micro ouvert alors que la dictée est absente')
            p.locator('#f120-avatar').screenshot(path=str(sortie / 'lot-AV-carte-indisponible.png'))
        else:
            print('    dictée du poste active sur ce banc : cas « dictée absente » non exercé')
        _regler(banc, lambda cfg: cfg.update({'audio': dict(cfg.get('audio') or {}, enabled=True)}))
        s.propre('dictée absente')

        # ------------------------------------------------------------------ 10. « Options d'accueil » : carte masquée, plus rien de chargé
        _ouvrir_page(s, p)
        p.click('details.f96-options > summary')
        p.locator('form[data-f96-options] [name=avatar_visible]').uncheck()
        with p.expect_response(lambda r: '/accueil/options' in r.url) as rep:
            p.click('form[data-f96-options] button[type=submit]')
        verifier(rep.value.ok, 'masquer la carte : HTTP %d' % rep.value.status)
        p.wait_for_timeout(int(1500 * __import__('parcours_delai').facteur()))
        _nav().attendre_calme(p)
        demandes = []
        p.on('request', lambda r: demandes.append(r.url) if 'v56120-avatar.js' in r.url else None)
        s.aller('/aujourdhui')
        verifier(p.locator('[data-f120-avatar]').count() == 0 and not demandes, 'carte masquée encore affichée ou chargée : %s' % demandes)
        verifier(p.locator('[data-f96-meteo]').count() == 1, 'la météo a disparu avec la carte de l’avatar')
        s.propre('carte masquée')
        verifier(banc.modele.nombre() == 0, 'le modèle a été appelé (%d)' % banc.modele.nombre())
    finally:
        p.emulate_media(color_scheme='light')
        with banc.desk() as d:
            assistant567.save_profile(d, dict(avant, avatar_accueil_masque=False), 'cabinet')
        _regler(banc, lambda cfg: cfg.update({'audio': ancien_audio}) if ancien_audio is not None else cfg.pop('audio', None))
        meteo5696.HTTP_FACTORY = None
        meteo5696.vider_cache()


PARCOURS = (('P120a', 'Aujourd’hui : carte de l’avatar — clic (accueil dit, à l’écoute, fenêtre flottante non ouverte), second clic (micro coupé), « + », '
             'clavier, micro refusé, dictée absente, sombre Classique et Épuré, contrastes, 390 px, masquée par les options', p120a_avatar),)
