"""5.6.117 (lot E) : parcours P117ea et P117eb du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

- P117ea — Paramètres › Voix : galerie de l'avatar (18 vignettes : aucun, portraits dessinés A et B, neuf portraits, trois « style
  animation », deux robots, « Mon image »), images chargées ; choix à la souris puis au clavier (flèches), enregistré aussitôt ; prénom
  sous chaque vignette, « Renommer » (prénom refusé puis accepté) et « Rétablir le prénom d'origine » ; « Mon image » : un SVG est refusé
  avant tout envoi, un PNG est importé, choisi, montré puis retiré après confirmation ; thèmes clair et sombre ; 390 px sans défilement.
- P117eb — volet de la conversation vocale : « Options › Avatar » ouvre la même galerie ; le portrait dessiné A cligne des yeux ; un robot
  choisi apparaît avec son halo et sa respiration (aucune avec « moins d'animations ») ; le titre du volet porte le prénom ; « Renommer »
  dans le volet change ce titre ; une phrase commençant par le prénom (« Hé … ») est reconnue comme adressée à l'assistant.
La bouche qui suit une vraie lecture Brindille n'est pas exercée ici. Les captures sont écrites dans le dossier de sortie du banc.
"""
from pathlib import Path
import struct
import zlib

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def png_fictif(cote=160):
    """PNG fictif (dégradé bleu-vert), fabriqué ici : aucune photographie."""
    def morceau(nom, donnees):
        return struct.pack('>I', len(donnees)) + nom + donnees + struct.pack('>I', zlib.crc32(nom + donnees) & 0xFFFFFFFF)
    lignes = b''.join(b'\x00' + b''.join(bytes((40 + x // 2, 90 + y // 3, 160)) for x in range(cote)) for y in range(cote))
    return (b'\x89PNG\r\n\x1a\n' + morceau(b'IHDR', struct.pack('>IIBBBBB', cote, cote, 8, 2, 0, 0, 0)) + morceau(b'IDAT', zlib.compress(lignes))
            + morceau(b'IEND', b''))


def _sortie(banc):
    d = Path(getattr(banc, 'sortie', None) or '.')
    d.mkdir(parents=True, exist_ok=True)
    return d


def _attendre_vignettes(p, racine, n, quoi):
    """Vignettes chargées : images livrées (balise img décodée) et portraits dessinés A et B."""
    compte = '() => [...document.querySelectorAll(%r)].filter(i => i.complete && i.naturalWidth > 0).length' % (racine + ' .v117-image img')
    for _ in range(80):
        if p.evaluate(compte) >= n:
            return
        p.wait_for_timeout(100)
    verifier(False, '%s : %d images chargées sur %d' % (quoi, p.evaluate(compte), n))


def _profil(p):
    return p.evaluate('fetch(document.querySelector(\'meta[name="axiorhub-prefix"]\').content + "/api440/m567/profile").then(r => r.json())')


def p117ea_galerie_parametres(banc, s):
    p = s.page
    p.on('dialog', lambda d: d.accept())
    s.connecter()
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.aller('/parametres?rubrique=voix')
    g = '[data-v117-galerie]'
    verifier(p.locator(g).count() == 1, 'galerie de l’avatar absente de Paramètres › Voix')
    repli = p.locator('details:has([data-v117-galerie]) > summary')
    if repli.count() and not p.locator(g).is_visible():
        repli.first.click()
    verifier(p.locator(g + ' input[name="avatar"]').count() == 18, 'la galerie n’a pas 18 choix')
    _attendre_vignettes(p, g, 14, 'galerie')
    verifier(p.locator(g + ' .v117-image > svg.v96-portrait').count() >= 2, 'les deux portraits dessinés d’origine ne sont pas affichés')
    for legende in ('Portraits', 'Style animation', 'Robots', 'Mon image'):
        verifier(p.locator(g + ' legend', has_text=legende).count() >= 1, 'groupe « %s » absent' % legende)
    verifier(p.locator(g + ' .v117-vignette[data-v117-cle="robot_01"] .v117-nom').inner_text() == 'Alix', 'prénom absent sous la vignette')
    verifier(p.locator(g + ' input[value="robot_01"]').is_checked(), 'le robot n’est pas l’avatar par défaut')        # demande de l'avocat
    verifier(p.locator('[data-v117-saisie-prenom]').input_value() == 'Alix', 'le prénom du robot par défaut n’est pas proposé')
    # choix à la souris : enregistré aussitôt, aperçu
    with p.expect_response(lambda r: '/api440/m567/profile' in r.url and r.request.method == 'POST') as rep:
        p.locator(g + ' .v117-vignette[data-v117-cle="portrait_01"]').click()
    verifier(rep.value.ok, 'choix du portrait refusé (HTTP %d)' % rep.value.status)
    p.wait_for_timeout(500)
    verifier('Samir' in p.locator('[data-v117-statut]').inner_text(), 'aucun message après le choix : %s' % p.locator('[data-v117-statut]').inner_text())
    apercu = p.locator('[data-v94-apercu-avatar] .v117-photo img')
    verifier(apercu.count() == 1 and p.evaluate('(i) => i.complete && i.naturalWidth === 512', apercu.element_handle()), 'aperçu de l’image choisie absent')
    # clavier : flèche droite → portrait suivant (règle native des boutons radio)
    p.locator(g + ' input[value="portrait_01"]').focus()
    with p.expect_response(lambda r: '/api440/m567/profile' in r.url and r.request.method == 'POST'):
        p.keyboard.press('ArrowRight')
    verifier(p.locator(g + ' input[value="portrait_02"]').is_checked(), 'la flèche du clavier ne change pas le portrait')
    p.wait_for_timeout(400)
    verifier(_profil(p).get('avatar') == 'portrait_02', 'choix non enregistré dans le profil')
    # prénom : refusé, puis renommé, puis rétabli
    verifier(p.locator('[data-v117-saisie-prenom]').input_value() == 'Julien', 'le prénom d’origine n’est pas proposé')
    p.fill('[data-v117-saisie-prenom]', 'R2D2')
    p.click('[data-v117-renommer-ok]')
    p.wait_for_timeout(200)
    verifier('refusé' in p.locator('[data-v117-statut]').inner_text(), 'prénom invalide non refusé')
    p.fill('[data-v117-saisie-prenom]', 'Jules-Émile')
    with p.expect_response(lambda r: '/api440/m567/profile' in r.url and r.request.method == 'POST') as rep:
        p.click('[data-v117-renommer-ok]')
    verifier(rep.value.ok, 'renommage refusé')
    p.wait_for_timeout(400)
    verifier(p.locator(g + ' .v117-vignette[data-v117-cle="portrait_02"] .v117-nom').inner_text() == 'Jules-Émile', 'le prénom affiché n’a pas changé')
    verifier(_profil(p).get('prenom_vocal') == 'Jules-Émile', 'prénom non enregistré pour le compte')
    sortie = _sortie(banc)
    p.locator('.v94-reglages').screenshot(path=str(sortie / 'P117ea-galerie-clair.png'))
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300)
    p.locator('.v94-reglages').screenshot(path=str(sortie / 'P117ea-galerie-sombre.png'))
    p.emulate_media(color_scheme='light')
    with p.expect_response(lambda r: '/api440/m567/profile' in r.url and r.request.method == 'POST'):
        p.click('[data-v117-retablir]')
    p.wait_for_timeout(400)
    verifier(p.locator('[data-v117-saisie-prenom]').input_value() == 'Julien' and _profil(p).get('prenom_vocal') == 'Julien', 'prénom d’origine non rétabli')
    s.propre('galerie et prénom de l’avatar')
    # « Mon image » : SVG refusé avant tout envoi ; PNG importé, choisi, montré, puis retiré
    verifier(not p.locator('[data-v117-retirer]').is_visible(), '« Retirer mon image » affiché alors qu’aucune image n’est importée')
    envois = []
    p.on('request', lambda r: envois.append(r.url) if '/voix/avatar/image' in r.url and r.method == 'POST' else None)
    p.set_input_files('[data-v117-importer]', files=[{'name': 'dessin.svg', 'mimeType': 'image/svg+xml', 'buffer': b'<svg xmlns="http://www.w3.org/2000/svg"/>'}])
    p.wait_for_timeout(400)
    verifier('JPEG ou PNG' in p.locator('[data-v117-statut]').inner_text() and not envois, 'SVG non refusé avant l’envoi')
    with p.expect_response(lambda r: '/m5689/voix/avatar/image' in r.url and r.request.method == 'POST') as rep:
        p.set_input_files('[data-v117-importer]', files=[{'name': 'photo.png', 'mimeType': 'image/png', 'buffer': png_fictif()}])
    verifier(rep.value.ok, 'import refusé (HTTP %d)' % rep.value.status)
    p.wait_for_timeout(1200)
    verifier(p.locator(g + ' input[value="mon_image"]').is_checked(), '« Mon image » n’est pas choisie après l’import')
    image = p.locator('[data-v94-apercu-avatar] .v117-photo img')
    verifier(image.count() == 1 and p.evaluate('(i) => i.complete && i.naturalWidth === 160', image.element_handle()), 'image importée non affichée')
    verifier(p.locator('[data-v117-saisie-prenom]').input_value() == 'Assistant', '« Mon image » n’a pas le prénom « Assistant » par défaut')
    p.locator('.v94-reglages').screenshot(path=str(sortie / 'P117ea-mon-image.png'))
    with p.expect_response(lambda r: '/voix/avatar/image/retirer' in r.url):
        p.locator('[data-v117-retirer]').click()
    p.wait_for_timeout(500)
    verifier(p.locator(g + ' input[value="mon_image"]').is_disabled() and p.locator(g + ' input[value="robot_01"]').is_checked(), 'retrait de l’image : retour au robot par défaut attendu')
    s.propre('Mon image')
    # 390 px : aucune barre de défilement horizontale
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/parametres?rubrique=voix')
    if repli.count() and not p.locator(g).is_visible():
        repli.first.click()
    _attendre_vignettes(p, g, 14, 'galerie à 390 px')
    largeur = p.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    verifier(largeur <= 1, 'défilement horizontal à 390 px : %d px' % largeur)
    p.locator(g).screenshot(path=str(sortie / 'P117ea-galerie-390.png'))
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.propre('galerie à 390 px')


MONTRER_VOLET = """() => { document.querySelector('#ws-ai-launcher')?.click(); const v = document.querySelector('#ws-ai-voice'); if (v) v.hidden = false;
  const p = document.querySelector('#voice568-panel'); if (p) p.hidden = false; return !!p; }"""


def _choisir_dans_volet(p, cle):
    with p.expect_response(lambda r: '/api440/m567/profile' in r.url and r.request.method == 'POST'):
        p.locator('#voice568-panel .v117-vignette[data-v117-cle="%s"]' % cle).click()


def _respire(p):
    return p.evaluate('() => { const n = document.querySelector("#voice568-panel .v96-portrait-zone .v117-photo"); return n ? getComputedStyle(n).animationName : ""; }')


def p117eb_volet_vocal(banc, s):
    p = s.page
    s.connecter()
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.aller('/aujourdhui')
    verifier(p.evaluate(MONTRER_VOLET), 'volet de la conversation vocale introuvable')
    p.locator('#voice568-panel .v96-options > summary').click()
    with p.expect_response(lambda r: '/m5689/voix/etat' in r.url):
        p.locator('#voice568-panel .v117-choix > summary').click()
    _attendre_vignettes(p, '#voice568-panel', 14, 'galerie du volet')
    # portrait dessiné A : clignement
    _choisir_dans_volet(p, 'portrait_a')
    cligne = False
    for _ in range(90):
        if p.evaluate('() => [...document.querySelectorAll("#voice568-panel .v96-portrait-zone [data-cligne]")].some(n => n.hasAttribute("transform") || n.hasAttribute("visibility"))'):
            cligne = True
            break
        p.wait_for_timeout(100)
    verifier(cligne, 'les yeux du portrait A ne clignent pas')
    # robot : image, halo et respiration ; prénom dans le titre du volet
    _choisir_dans_volet(p, 'robot_01')
    for _ in range(40):
        if p.evaluate('() => { const i = document.querySelector("#voice568-panel .v96-portrait-zone .v117-photo img"); return !!(i && i.complete && i.naturalWidth === 512); }'):
            break
        p.wait_for_timeout(100)
    verifier(p.evaluate('() => { const i = document.querySelector("#voice568-panel .v96-portrait-zone .v117-photo img"); return !!(i && i.complete && i.naturalWidth === 512); }'),
             'l’image du robot n’apparaît pas dans le volet')
    verifier(_respire(p) == 'v117-respire', 'pas de respiration sur l’image : %s' % _respire(p))
    verifier(p.locator('#voice568-panel header strong').inner_text().startswith('Alix'), 'le titre du volet ne porte pas le prénom')
    verifier('Alix' in p.locator('#voice568-panel .v117-choix > summary').inner_text(), 'le résumé « Avatar » ne nomme pas l’avatar')
    # Renommer dans le volet
    p.fill('#voice568-panel .v117-prenom', 'Bip')
    with p.expect_response(lambda r: '/api440/m567/profile' in r.url and r.request.method == 'POST'):
        p.locator('#voice568-panel .v117-renommer button', has_text='Renommer').click()
    p.wait_for_timeout(400)
    verifier(p.locator('#voice568-panel header strong').inner_text().startswith('Bip'), 'le titre ne suit pas le nouveau prénom')
    appel = p.evaluate('() => window.axiorhubAppel117("Hé Bip, quelles sont mes échéances ?", "Bip")')
    verifier(appel == {'adresse': True, 'reste': 'quelles sont mes échéances ?'}, 'interpellation par le prénom non reconnue : %s' % appel)
    sortie = _sortie(banc)
    verifier(p.locator('#voice568-panel .v96-portrait-zone figcaption').inner_text() == 'Bip', 'la légende du portrait ne suit pas le prénom')
    p.evaluate('() => document.querySelector("#voice568-panel .v117-galerie").scrollIntoView({block: "start"})')
    p.wait_for_timeout(300)
    p.screenshot(path=str(sortie / 'P117eb-galerie-volet.png'),             # vue de la fenêtre (le volet défile dans la page), compte masqué
                 mask=[p.locator(m) for m in ('.cx48-user', '.ws-user', '#cx48-ident', '#cx48-pass')])
    p.locator('#voice568-panel .v117-choix > summary').click()                          # galerie repliée : le portrait reste
    p.locator('#voice568-panel .v96-portrait-zone').scroll_into_view_if_needed()
    p.wait_for_timeout(200)
    p.locator('#voice568-panel').screenshot(path=str(sortie / 'P117eb-volet-clair.png'))
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300)
    p.locator('#voice568-panel').screenshot(path=str(sortie / 'P117eb-volet-sombre.png'))
    p.emulate_media(color_scheme='light')
    s.propre('volet vocal, avatar et prénom')
    # « moins d'animations » : ni respiration ni halo animé
    p.emulate_media(reduced_motion='reduce')
    s.aller('/aujourdhui')
    p.evaluate(MONTRER_VOLET)
    for _ in range(40):
        if p.locator('#voice568-panel .v96-portrait-zone .v117-photo img').count():
            break
        p.wait_for_timeout(100)
    verifier(p.locator('#voice568-panel .v96-portrait-zone .v117-photo img').count() == 1, 'image absente au rechargement (choix non gardé)')
    verifier(_respire(p) == 'none', 'respiration malgré « moins d’animations » : %s' % _respire(p))
    verifier(p.locator('#voice568-panel header strong').inner_text().startswith('Bip'), 'prénom non gardé au rechargement')
    p.emulate_media(reduced_motion='no-preference')
    s.propre('moins d’animations')


VISAGE_ACTIF = """() => (window.axiorhubVisage117 ? window.axiorhubVisage117.actifs() : []).filter(c => c.element.isConnected && c.element.closest('#voice568-panel'))"""
# 5.6.117 : a1 / a2 / ap = variantes du produit (entrouverte, ouverte, pensif) ; ouv = déformation (sans variantes)
ETATS_CAPTURES = (('repos', {}), ('ecoute', {'sourcilG': 0.6, 'sourcilD': 0.6, 'sourire': 0.25}), ('reflexion', {'sourcilG': 0.95, 'sourcilD': 0.2, 'sourire': 0.08, 'ap': 1}),
                  ('parole', {'ouv': 0.75, 'sourire': 0.45, 'a2': 1}), ('yeux_fermes', {'paupiereG': 1, 'paupiereD': 1}))


def _visage_pret(p, quoi):
    for _ in range(80):
        if p.evaluate('() => (%s)().length' % VISAGE_ACTIF) >= 1:
            return
        p.wait_for_timeout(100)
    verifier(False, '%s : visage animé non prêt' % quoi)


def _variante_fabriquee(source, autre=None):
    """Variante de test : le portrait, bouche repeinte (ouverte), décalé de (8, -5) pixels et agrandi de 2 % — ou un autre visage."""
    import io
    from PIL import Image, ImageChops, ImageDraw
    dossier = ROOT / 'agent' / 'static' / 'avatars117'
    im = Image.open(dossier / ((autre or source) + '.webp')).convert('RGB')
    if not autre:
        ImageDraw.Draw(im).ellipse([0.445 * 512, 0.43 * 512, 0.555 * 512, 0.485 * 512], fill=(52, 18, 20))
        im = ImageChops.offset(im.resize((522, 522)).crop((5, 5, 517, 517)), 8, -5)
    tampon = io.BytesIO()
    im.save(tampon, 'PNG')
    return tampon.getvalue()


def p117ec_visage_et_variantes(banc, s):
    try:
        import PIL   # noqa: F401 — fabrication des images de test
    except ImportError:
        print('    variantes non exercées : Pillow absent du poste de vérification')
        return
    from PIL import Image
    import io
    p = s.page
    p.on('dialog', lambda d: d.accept())
    s.connecter()
    p.set_viewport_size({'width': 1366, 'height': 900})
    sortie = _sortie(banc)
    # B. variantes (administrateur) : une image recalée est acceptée, un autre visage refusé
    s.aller('/parametres?rubrique=voix')
    section = '[data-v117-variantes]'
    verifier(p.locator(section).count() == 1, 'section « Variantes des portraits » absente pour l’administrateur')
    p.locator(section + ' details.v117-variantes-portrait:has([data-v117-avatar="portrait_03"]) > summary').click()
    ligne = section + ' .v117-variante[data-v117-avatar="portrait_03"][data-v117-variante="bouche_ouverte"]'
    with p.expect_response(lambda r: '/m5689/voix/avatar/variante' in r.url and r.request.method == 'POST', timeout=60000) as rep:
        p.set_input_files(ligne + ' [data-v117-variante-fichier]', files=[{'name': 'variante.png', 'mimeType': 'image/png', 'buffer': _variante_fabriquee('portrait-03')}])
    verifier(rep.value.ok, 'variante recalée refusée (HTTP %d) : %s' % (rep.value.status, p.locator(section + ' [data-v117-variantes-statut]').inner_text()))
    p.wait_for_timeout(300)
    verifier('Présente' in p.locator(ligne + ' [data-v117-variante-etat]').inner_text(), 'état de la variante non mis à jour')
    autre = section + ' .v117-variante[data-v117-avatar="portrait_03"][data-v117-variante="bouche_o"]'
    p.set_input_files(autre + ' [data-v117-variante-fichier]', files=[{'name': 'autre.png', 'mimeType': 'image/png', 'buffer': _variante_fabriquee('portrait-03', 'portrait-05')}])
    for _ in range(100):
        if 'ne se superpose pas' in p.locator(section + ' [data-v117-variantes-statut]').inner_text():
            break
        p.wait_for_timeout(100)
    verifier('ne se superpose pas au portrait' in p.locator(section + ' [data-v117-variantes-statut]').inner_text(), 'autre visage non refusé')
    p.set_input_files(autre + ' [data-v117-variante-fichier]', files=[{'name': 'dessin.svg', 'mimeType': 'image/svg+xml', 'buffer': b'<svg xmlns="http://www.w3.org/2000/svg"/>'}])
    p.wait_for_timeout(400)
    verifier('SVG' in p.locator(section + ' [data-v117-variantes-statut]').inner_text(), 'SVG non refusé')
    p.locator(section).screenshot(path=str(sortie / 'P117ec-variantes.png'))
    s.erreurs[:] = [x for x in s.erreurs if '422' not in x]
    s.propre('variantes des portraits')
    # A. états du visage sur trois portraits, une animation et un robot, thèmes clair et sombre
    s.aller('/aujourdhui')
    verifier(p.evaluate(MONTRER_VOLET), 'volet de la conversation vocale introuvable')
    p.locator('#voice568-panel .v96-options > summary').click()
    with p.expect_response(lambda r: '/m5689/voix/etat' in r.url):
        p.locator('#voice568-panel .v117-choix > summary').click()
    _attendre_vignettes(p, '#voice568-panel', 14, 'galerie du volet')
    cles = ('portrait_01', 'portrait_03', 'portrait_08', 'animation_03', 'robot_02')
    planches = {'clair': [], 'sombre': []}
    rendus = {}
    for cle in cles:
        _choisir_dans_volet(p, cle)
        for _ in range(40):
            if p.locator('#voice568-panel .v96-portrait-zone figure[data-v117-cle="%s"] canvas.v117-visage' % cle).count():
                break
            p.wait_for_timeout(100)
        _visage_pret(p, cle)
        rendus[cle] = p.evaluate('() => (%s)().pop().rendu' % VISAGE_ACTIF)
        if cle == 'portrait_03':
            origines = p.evaluate('() => (%s)().pop().origineVariantes()' % VISAGE_ACTIF)
        p.locator('#voice568-panel .v117-choix > summary').click()                    # galerie repliée : portrait visible
        p.evaluate('() => document.querySelector("#voice568-panel .v96-portrait-zone").scrollIntoView({block: "center"})')
        p.emulate_media(reduced_motion='reduce')       # respiration (CSS) arrêtée pendant les captures : images stables ; le visage reste figé à la main
        p.wait_for_timeout(150)
        for theme in ('clair', 'sombre'):
            p.emulate_media(color_scheme='dark' if theme == 'sombre' else 'light')
            ligne_images = []
            for etat, valeurs in ETATS_CAPTURES:
                p.evaluate('(v) => (%s)().pop().figer(v)' % VISAGE_ACTIF, valeurs)
                p.wait_for_timeout(80)
                im = Image.open(io.BytesIO(p.locator('#voice568-panel .v96-portrait-zone .v117-photo').screenshot())).convert('RGB')
                ligne_images.append(im.resize((im.width * 2, im.height * 2)))   # agrandi pour la relecture à l'œil
            planches[theme].append(ligne_images)
        p.emulate_media(color_scheme='light', reduced_motion='no-preference')
        p.locator('#voice568-panel .v117-choix > summary').click()
    verifier(all(r in ('webgl', '2d', 'robot') for r in rendus.values()), 'rendu inattendu : %s' % rendus)
    verifier(all(r in ('2d', 'robot') for r in rendus.values()), 'avec les variantes du produit, les portraits passent au rendu des variantes : %s' % rendus)
    verifier(origines.get('bouche_ouverte') == 'deposee' and origines.get('bouche_entrouverte') == 'produit' and origines.get('pensif') == 'produit',
             'la variante déposée doit primer sur celle du produit : %s' % origines)
    for theme, lignes in planches.items():
        L, H = max(i.width for l in lignes for i in l), max(i.height for l in lignes for i in l)
        planche = Image.new('RGB', (L * len(ETATS_CAPTURES), H * len(lignes)), 'white')
        for j, l in enumerate(lignes):
            for k, im in enumerate(l):
                planche.paste(im, (k * L, j * H))
        planche.save(str(sortie / ('P117ec-etats-%s.png' % theme)))
    s.propre('états du visage')
    # coût en parole (niveau de voix simulé toutes les 80 ms pendant 3 s) et arrêt quand le volet est caché
    _choisir_dans_volet(p, 'portrait_01')
    _visage_pret(p, 'portrait_01')
    mesure = p.evaluate("""async () => { const c = (%s)().pop(); c.vivant(true); c.etat('parole');
      const t = setInterval(() => c.niveau(0.2 + Math.random() * 0.8), 80); await new Promise(r => setTimeout(r, 3200)); clearInterval(t);
      return Object.assign(c.mesure(), {boucle: c.enBoucle()}); }""" % VISAGE_ACTIF)
    print('    coût du visage en parole : %s ms de rendu par seconde (%s images/s, rendu %s)' % (mesure['ms_par_s'], mesure['images_par_s'], mesure['rendu']))
    verifier(mesure['boucle'] and mesure['images_par_s'] > 10, 'la boucle d’animation ne tourne pas en parole : %s' % mesure)
    verifier(mesure['ms_par_s'] < 50, 'coût du visage supérieur à 5 %% d’un cœur : %s ms/s' % mesure['ms_par_s'])
    arret = p.evaluate("""async () => { const c = (%s)().pop(); document.querySelector('#voice568-panel').hidden = true;
      await new Promise(r => setTimeout(r, 400)); const b = c.enBoucle(); document.querySelector('#voice568-panel').hidden = false; return b; }""" % VISAGE_ACTIF)
    verifier(arret is False, 'la boucle continue quand le volet est caché')
    s.propre('coût et arrêt')
    # « moins d'animations » : aucun visage animé
    p.emulate_media(reduced_motion='reduce')
    s.aller('/aujourdhui')
    p.evaluate(MONTRER_VOLET)
    p.wait_for_timeout(1500)
    verifier(p.locator('#voice568-panel .v96-portrait-zone canvas.v117-visage').count() == 0, 'visage animé malgré « moins d’animations »')
    p.emulate_media(reduced_motion='no-preference')
    s.propre('moins d’animations')


PARCOURS = (('P117ea', 'Paramètres › Voix : galerie (souris, clavier), prénom renommé puis rétabli, Mon image importée puis retirée, clair, sombre, 390 px', p117ea_galerie_parametres),
            ('P117eb', 'Volet vocal : Options › Avatar, clignement du portrait A, robot avec halo et respiration, prénom, Renommer, interpellation', p117eb_volet_vocal),
            ('P117ec', 'Visage animé : variantes déposées (recalée acceptée, autre visage refusé), états sur 5 portraits clair/sombre, coût, arrêt, moins d’animations', p117ec_visage_et_variantes))
