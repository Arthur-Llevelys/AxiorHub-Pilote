"""5.6.113 (lot 7) : parcours P113s du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun modèle).

P113s — style « Épuré », défaut du produit :
- le banc démarre en « Classique » pour les parcours historiques ; ici le défaut du cabinet est retiré : chaque page porte
  ``<html data-style="epure">``, la police Inter est chargée depuis le serveur du banc, fond blanc (clair) ou #171717 (sombre) ;
- 1920 × 1080 et 390 × 844, clair et sombre : bouton principal noir sur blanc (inversé en sombre) ; textes du menu de gauche, de la
  barre du haut et des boutons lisibles (contraste calculé dans la page, 4,5:1 au moins) ; captures ;
- tour du menu principal et des pages de réglage : aucune erreur JavaScript ni CSP, aucune requête externe ; à 390 px, aucun
  défilement horizontal en Épuré là où la page n'en a pas en Classique ;
- bascule vers « Classique » dans Mon compte (formulaire réel, rechargement) : plus aucun attribut ``data-style`` ; retour à
  « Comme le cabinet » depuis Paramètres › Apparence : Épuré de nouveau.
Mesures dans ``P113s-mesures.json`` (dossier de sortie).
"""
import json

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
ETAT = """async () => {
  try { await document.fonts.load('400 14px "Inter"'); await document.fonts.ready; } catch (e) {}
  const b = document.body, cs = getComputedStyle(b);
  const inter = [...document.fonts].some(f => f.family.replace(/["']/g, '') === 'Inter' && f.status === 'loaded');
  const btn = [...document.querySelectorAll('#ws-main .ax-btn:not(.ghost):not(.warn):not([disabled])')].find(x => x.getBoundingClientRect().height > 0);
  return {style: document.documentElement.dataset.style || '', theme: document.documentElement.dataset.theme || '', carbon: !!b.dataset.carbon,
          police: cs.fontFamily, fond: cs.backgroundColor, inter, bouton: btn ? [getComputedStyle(btn).backgroundColor, getComputedStyle(btn).color] : null};
}"""
# Contraste réel des textes que le style « Épuré » colore lui-même : menu de gauche, barre du haut, boutons du contenu.
CONTRASTES = """() => {
  const rgb = s => { const m = String(s).match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const v = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); return [v[0], v[1], v[2], v.length > 3 ? v[3] : 1]; };
  const lum = c => { const f = x => { x /= 255; return x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }; return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2]); };
  const ratio = (a, b) => { const [h, l] = [lum(a), lum(b)].sort((x, y) => y - x); return (h + .05) / (l + .05); };
  const sombre = document.documentElement.dataset.theme === 'dark';
  const fond = el => { const pile = []; for (let n = el; n && n.nodeType === 1; n = n.parentElement) { const cs = getComputedStyle(n);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') return null; const c = rgb(cs.backgroundColor); if (c && c[3] > 0) { pile.push(c); if (c[3] >= .99) break; } }
    let base = pile.length && pile[pile.length - 1][3] >= .99 ? pile.pop() : (sombre ? [23, 23, 23, 1] : [255, 255, 255, 1]);
    while (pile.length) { const c = pile.pop(); base = [0, 1, 2].map(i => c[i] * c[3] + base[i] * (1 - c[3])).concat(1); } return base; };
  const vus = [...document.querySelectorAll('#ws-sidebar a, #ws-sidebar summary, #ws-sidebar .id106-nom, #ws-sidebar .id106-axiorhub, .ws-topbar a, .ws-topbar button, #ws-main .ax-btn')];
  const fautes = [];
  for (const el of vus) {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (!r.width || !r.height || cs.visibility === 'hidden' || cs.display === 'none' || el.closest('[hidden],[inert]') || el.matches('[disabled],[aria-disabled=true]')) continue;
    const texte = (el.innerText || '').trim(); if (!texte) continue;
    const c = rgb(cs.color), f = fond(el); if (!c || !f || c[3] < .99 || parseFloat(cs.opacity) < .99) continue;
    const v = ratio(c, f);
    if (v < 4.5) fautes.push(texte.slice(0, 30).replace(/\\s+/g, ' ') + ' : ' + v.toFixed(2) + ' (' + cs.color + ' sur rgb(' + f.slice(0, 3).map(Math.round).join(',') + '))');
  }
  return {mesures: vus.length, fautes: fautes.slice(0, 12)};
}"""


LARGEUR_CADRE = """() => { const f = document.querySelector('.cv112-cadre'), z = document.querySelector('#ax-main');
  return f && z ? [f.getBoundingClientRect().width, z.getBoundingClientRect().width] : [0, 1]; }"""


def _nav():
    import __main__ as nav
    return nav


def _rgb(texte):
    import re
    m = re.match(r'rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)', str(texte or ''))
    return tuple(int(float(x)) for x in m.groups()) if m else None


def _pages(s):
    """Menu principal (barre latérale) et pages de réglage personnelles."""
    nav = _nav()
    p, base = s.page, s.banc.url
    s.aller('/aujourdhui')
    liens = []
    for href in p.eval_on_selector_all('#ws-sidebar .ws-primary a[href]', 'els => els.map(e => e.href)'):
        chemin = href.split('#', 1)[0][len(base):] if href.startswith(base + '/') else ''
        if chemin and chemin not in liens and not nav.re.search(r'/(deconnexion|logout|api440|static/|live/)', chemin):
            liens.append(chemin)
    for extra in ('/toutes-les-fonctions', '/parametres?rubrique=apparence', '/parametres?rubrique=interface', '/mon-compte', '/assistant?vue=historique'):
        if extra not in liens:
            liens.append(extra)
    return liens


def p113s_epure(banc, s):
    nav = _nav()
    verifier, p = nav.verifier, s.page
    sortie = banc.sortie
    banc.poser_style(None)                                   # aucun réglage du cabinet : défaut du produit
    s.connecter()
    s.propre('connexion')
    pages = _pages(s)
    verifier(len(pages) >= 8, 'menu trop court : %s' % pages)
    mesures = {'pages': pages, 'vues': {}}

    # ---------------------------------------------------------------- 1920 et 390 px, clair et sombre
    for (largeur, hauteur) in ((1920, 1080), (390, 844)):
        p.set_viewport_size({'width': largeur, 'height': hauteur})
        for schema in ('light', 'dark'):
            p.emulate_media(color_scheme=schema)
            cle = '%d-%s' % (largeur, 'clair' if schema == 'light' else 'sombre')
            s.aller('/aujourdhui')
            etat = p.evaluate(ETAT)
            verifier(etat['style'] == 'epure' and etat['carbon'], '%s : style « Épuré » absent (%s)' % (cle, etat))
            verifier(etat['theme'] == ('dark' if schema == 'dark' else 'light'), '%s : thème %s' % (cle, etat['theme']))
            verifier(etat['inter'] and 'Inter' in etat['police'], '%s : police Inter non chargée (%s)' % (cle, etat['police']))
            attendu = (255, 255, 255) if schema == 'light' else (23, 23, 23)
            verifier(_rgb(etat['fond']) == attendu, '%s : fond %s (attendu rgb%s)' % (cle, etat['fond'], attendu))
            if etat['bouton']:
                fond_btn, texte_btn = _rgb(etat['bouton'][0]), _rgb(etat['bouton'][1])
                sombre_btn = sum(fond_btn) < 3 * 60
                verifier(sombre_btn == (schema == 'light') and (sum(texte_btn) > 3 * 200) == (schema == 'light'),
                         '%s : bouton principal %s (noir sur blanc attendu, inversé en sombre)' % (cle, etat['bouton']))
            contrastes = p.evaluate(CONTRASTES)
            verifier(not contrastes['fautes'], '%s : textes peu lisibles : %s' % (cle, ' | '.join(contrastes['fautes'])))
            verifier(p.evaluate(SANS_DEFILEMENT), '%s : défilement horizontal sur Aujourd’hui' % cle)
            s.capture(sortie / ('P113s-%s-aujourdhui.png' % cle))
            if largeur == 1920:
                for chemin, nom in (('/dossiers', 'dossiers'), ('/courriels', 'courriels'), ('/parametres?rubrique=apparence', 'parametres')):
                    s.aller(chemin)
                    verifier(p.evaluate("() => document.documentElement.dataset.style") == 'epure', '%s : %s sans le style' % (cle, chemin))
                    contrastes = p.evaluate(CONTRASTES)
                    verifier(not contrastes['fautes'], '%s %s : textes peu lisibles : %s' % (cle, chemin, ' | '.join(contrastes['fautes'])))
                    s.capture(sortie / ('P113s-%s-%s.png' % (cle, nom)))
            s.propre(cle)
            mesures['vues'][cle] = {'police': etat['police'][:60], 'fond': etat['fond'], 'bouton': etat['bouton'], 'textes_mesures': contrastes['mesures']}

    # ---------------------------------------------------------------- tour du menu : erreurs, et débordement à 390 px comparé au Classique
    p.emulate_media(color_scheme='light')
    p.set_viewport_size({'width': 390, 'height': 844})
    debordement = {}
    for style in ('classique', None):
        banc.poser_style(style)
        for chemin in pages:
            reponse = s.aller(chemin)
            verifier(reponse is not None and reponse.status == 200, '%s : HTTP %s' % (chemin, reponse.status if reponse else '?'))
            debordement.setdefault(chemin, {})[style or 'epure'] = not p.evaluate(SANS_DEFILEMENT)
            s.propre('%s (%s, 390 px)' % (chemin, style or 'épuré'))
    pires = [c for c, d in debordement.items() if d['epure'] and not d['classique']]
    verifier(not pires, 'défilement horizontal à 390 px en Épuré seulement : %s' % pires)
    mesures['debordement_390'] = debordement
    p.set_viewport_size({'width': 1920, 'height': 1080})
    for schema in ('light', 'dark'):
        p.emulate_media(color_scheme=schema)
        for chemin in pages:
            s.aller(chemin)
            verifier(p.evaluate(SANS_DEFILEMENT), '%s : défilement horizontal à 1920 px (%s)' % (chemin, schema))
            s.propre('%s (épuré, 1920 px, %s)' % (chemin, schema))
    p.emulate_media(color_scheme='light')

    # ---------------------------------------------------------------- 5.6.113 : cadre Open WebUI sur toute la largeur de la zone de contenu
    # (Conversations IA et onglet du dossier ; en 5.6.112, la page Conversations IA gardait la largeur de lecture de 1 180 px)
    owui = 'https://owui.example.test'                       # adresse fictive : le cadre est servi par une route du parcours, rien ne sort
    with banc.desk() as d:
        d.setting('workstation:url:openwebui', owui + '/')
    s.context.route(owui + '/**', lambda route: route.fulfill(status=200, content_type='text/html; charset=utf-8', body='<p>Open WebUI simulé</p>'))
    largeurs = {}
    for style in ('classique', None):
        banc.poser_style(style)
        for largeur, hauteur in ((1920, 1080), (2560, 1440)):
            p.set_viewport_size({'width': largeur, 'height': hauteur})
            for chemin in ('/conversations-ia', '/dossier?id=DOS-001&vue=conversation'):
                s.aller(chemin)
                cadre, zone = p.evaluate(LARGEUR_CADRE)
                lieu = '%s (%s, %d × %d)' % (chemin, style or 'épuré', largeur, hauteur)
                verifier(cadre >= 0.95 * zone, '%s : cadre Open WebUI de %d px pour une zone de contenu de %d px' % (lieu, cadre, zone))
                largeurs[lieu] = round(cadre / zone, 3)
                s.propre(lieu)
    s.context.unroute(owui + '/**')
    with banc.desk() as d:
        d.db.execute("DELETE FROM settings WHERE key='workstation:url:openwebui'")
        d.db.commit()
    banc.poser_style(None)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    mesures['cadre_open_webui'] = largeurs

    # ---------------------------------------------------------------- bascule vers « Classique » dans Mon compte, puis retour
    s.aller('/mon-compte')
    verifier(p.evaluate("() => document.documentElement.dataset.style") == 'epure', 'Mon compte : style « Épuré » attendu avant la bascule')
    p.check('#s113-style input[name=choix][value=classique]')
    nav.envoyer(p, '/apparence/style', lambda: p.click('#s113-style button[type=submit]'), 'le choix « Classique »')
    verifier(p.evaluate("() => document.documentElement.hasAttribute('data-style')") is False, 'Classique : attribut data-style encore présent')
    verifier(p.evaluate("() => !!document.body.dataset.carbon"), 'Classique : thème Carbon perdu')
    verifier(p.is_checked('#s113-style input[name=choix][value=classique]'), 'Mon compte : « Classique » non coché après rechargement')
    s.capture(sortie / 'P113s-mon-compte-classique.png')
    s.aller('/aujourdhui')
    verifier(p.evaluate("() => document.documentElement.hasAttribute('data-style')") is False, 'Classique : Aujourd’hui garde le style « Épuré »')
    s.aller('/parametres?rubrique=apparence')
    p.check('#s113-style-p input[name=choix][value=cabinet]')
    nav.envoyer(p, '/apparence/style', lambda: p.click('#s113-style-p button[type=submit]'), 'le choix « Comme le cabinet »')
    verifier(p.evaluate("() => document.documentElement.dataset.style") == 'epure', 'retour « Comme le cabinet » : style « Épuré » attendu')
    s.propre('bascule')
    (sortie / 'P113s-mesures.json').write_text(json.dumps(mesures, ensure_ascii=False, indent=1), encoding='utf-8')
    print('    %d pages, 4 vues, bascule Classique puis Épuré' % len(pages))


PARCOURS = (('P113s', 'Style « Épuré » : 1920 et 390 px, clair et sombre, Inter, boutons noir et blanc, menu, bascule vers Classique', p113s_epure),)
