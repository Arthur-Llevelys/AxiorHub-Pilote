"""5.6.117 (lot G) : parcours P117ga à P117gc du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau ;
fausse messagerie IMAP dans le processus du banc, ``tests/faux_imap56106.py``, préparée comme pour P106l ; faux modèle du banc).

- P117ga (G1) : barre de la liste à 1366 × 768 et 1920 × 950 — « Résumer », « Répondre par IA », « Classer automatiquement » toujours
  visibles, grisés sans sélection (atteignables au clavier : Entrée dit quoi faire), avec le nombre de courriels cochés ; « Traiter (IA) »
  remplacé ; barre de la liste sur une ligne, aucun défilement horizontal ; thème sombre ; 390 px : les trois commandes dans « Plus »,
  « Classer automatiquement » ouvre son volet dans l'onglet Lecteur, sans défilement horizontal.
  5.6.118 : barres ordonnées et alignées à 1920 × 1080 et 1366 × 768, sans sélection et avec un courriel coché (une ligne, boutons de même
  haut et même hauteur à 2 px près, ordre des groupes), « Plus » réutilisé pendant la sélection, « Déplacer vers… » (recherche comprise,
  déplacement réel), 390 px sans débordement horizontal.
- P117gb (G4, G5) : IA en pause, trois courriels cochés : aperçu (deux cas sûrs cochés, un cas « à choisir » jamais coché d'office), dossier
  choisi pour le troisième, « Classer (3) » : courriels réellement déplacés dans les sous-dossiers créés ; bandeau « 3 courriels classés —
  Annuler » : courriels remis, sous-dossiers vides supprimés ; nouveau lot, un courriel déplacé ensuite ailleurs : « Plus › Derniers
  classements › Annuler » le dit « non touché » et ne le bouge pas.
- P117gc (G2, G3) : « Répondre par IA » : service de la 5.6.70, volet de suivi (« En préparation… » puis « Brouillon prêt », lien vers
  « À relire ») ; « Résumer » : résumé de la 5.6.106 (courriel par courriel, synthèse, points à traiter, échéances), « Enregistrer en note ».
Lancement seul : ``python scripts/parcours_p117g.py [--navigateur msedge] [--parcours P117ga] [--sortie DOSSIER]``.
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
NAV = None
SANS_DEFILEMENT_H = 'document.scrollingElement.scrollWidth <= window.innerWidth + 1'
CLES = ('resumer', 'repondre', 'classer')
SYNTHESE = 'Deux courriels fictifs : une demande de pièces DURAND et une relance MARTIN.'


def _nav():
    if NAV is not None:
        return NAV
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _messagerie(banc, n=8):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p106l
    parcours_p106l.NAV = _nav()
    return parcours_p106l.preparer_messagerie(banc, n=n)


def _fin(banc):
    import parcours_p106l
    parcours_p106l.restaurer_messagerie(banc)


def _attendre_liste(p):
    p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000)
    p.wait_for_selector('#bx5625 .g117-barre [data-g117="classer"]', state='attached', timeout=15000)
    p.wait_for_timeout(500)


def _cocher(p, uids):
    for u in uids:
        p.locator('#bx5625-rows .c5670-pick input[data-uid="%s"]' % u).check()
    p.wait_for_timeout(200)


def _hauteur_tete(p):
    return p.evaluate("() => Math.round(document.querySelector('#bx5625 .bx5625-head').getBoundingClientRect().height)")


# ------------------------------------------------------------------------------------------------ P117ga : la barre
def p117ga_barre(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    serveur = _messagerie(banc)
    try:
        s.connecter()
        p118_barres(p, s, sortie, serveur)   # 5.6.118 : barres ordonnées et alignées (avant les contrôles de la 5.6.117)
        for largeur, hauteur in ((1366, 768), (1920, 950)):
            p.set_viewport_size({'width': largeur, 'height': hauteur})
            s.aller('/courriels')
            _attendre_liste(p)
            for cle in CLES:
                b = p.locator('#bx5625 .g117-barre [data-g117="%s"]' % cle)
                verifier(b.is_visible(), '%d px : « %s » absent de la barre de la liste' % (largeur, cle))
                verifier(b.get_attribute('aria-disabled') == 'true', '%d px : « %s » n’est pas grisé sans sélection' % (largeur, cle))
            h = _hauteur_tete(p)
            print('    P117ga %d px : barre de la liste %d px, mode %s' % (largeur, h, p.evaluate("document.querySelector('#bx5625 .bx5625-head').className")))
            verifier(h <= 44, '%d px : barre de la liste sur plusieurs lignes (%d px)' % (largeur, h))
            verifier(p.evaluate(SANS_DEFILEMENT_H), '%d px : défilement horizontal' % largeur)
            verifier(not p.locator('#bx5625 .c5670-traiter').is_visible(), '%d px : l’ancien « Traiter (IA) » est encore affiché' % largeur)
            s.capture(sortie / ('P117ga-barre-%d.png' % largeur))
        verifier('Classer automatiquement' in p.locator('#bx5625 [data-g117="classer"]').inner_text(), '1920 px : libellé entier attendu')
        # clavier : grisé mais atteignable ; Entrée dit quoi faire
        p.locator('#bx5625 [data-g117="resumer"]').focus()
        p.keyboard.press('Tab')
        verifier(p.evaluate("document.activeElement.getAttribute('data-g117')") == 'repondre', 'Tab ne va pas de « Résumer » à « Répondre par IA »')
        p.keyboard.press('Enter')
        p.wait_for_selector('#ax-toast .ax-toast.bad', timeout=5000)
        verifier('Cochez au moins un courriel' in p.locator('#ax-toast').inner_text(), 'sans sélection : aucune explication')
        # sélection : nombre affiché, boutons actifs, barre toujours lisible
        uids = p.evaluate("() => Array.from(document.querySelectorAll('#bx5625-rows .ax-row[data-uid]')).slice(1, 3).map(r => r.getAttribute('data-uid'))")
        _cocher(p, uids)
        for cle in CLES:
            b = p.locator('#bx5625 [data-g117="%s"]' % cle)
            verifier(b.get_attribute('aria-disabled') == 'false' and '(2)' in b.inner_text(), '« %s » sans le nombre de courriels cochés : %r' % (cle, b.inner_text()))
        verifier(not p.locator('#bx5625 .lx56106-v button', has_text='Résumer avec').is_visible(), 'l’ancien « Résumer avec l’IA » est encore affiché')
        verifier(p.evaluate(SANS_DEFILEMENT_H), 'sélection : défilement horizontal')
        s.capture(sortie / 'P117ga-selection-1920.png')
        p.evaluate("() => document.documentElement.setAttribute('data-theme', 'dark')")
        p.wait_for_timeout(200)
        s.capture(sortie / 'P117ga-sombre.png')
        p.evaluate("() => document.documentElement.removeAttribute('data-theme')")
        s.propre('barre de la liste')
        # 390 px : les trois commandes passent dans « Plus »
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/courriels')
        _attendre_liste(p)
        verifier('g117-replie' in (p.locator('#bx5625 .bx5625-head').get_attribute('class') or ''), '390 px : les commandes ne passent pas dans « Plus »')
        verifier(not p.locator('#bx5625 .g117-barre').is_visible(), '390 px : la barre déborde encore')
        verifier(p.evaluate(SANS_DEFILEMENT_H), '390 px : défilement horizontal')
        uids = p.evaluate("() => Array.from(document.querySelectorAll('#bx5625-rows .ax-row[data-uid]')).slice(0, 2).map(r => r.getAttribute('data-uid'))")
        _cocher(p, uids)
        p.locator('#bx5625 details.bx56106-plus > summary').click()
        for cle in CLES:
            item = p.locator('#bx5625 [data-g117-menu="%s"]' % cle)
            verifier(item.is_visible() and '(2)' in item.inner_text(), '390 px : « %s » absent de « Plus » ou sans le nombre' % cle)
        verifier(p.locator('#bx5625 [data-g117-menu="derniers"]').is_visible(), '390 px : « Derniers classements » absent de « Plus »')
        s.capture(sortie / 'P117ga-390-plus.png')
        with p.expect_response(lambda r: '/m56117/courriels/classer/apercu' in r.url):
            p.locator('#bx5625 [data-g117-menu="classer"]').click()
        p.wait_for_selector('#bx5625-panel .g117-lignes', timeout=15000)
        verifier(p.locator('#bx5625-panel .g117-classer').is_visible(), '390 px : le volet du classement n’est pas affiché (onglet Lecteur)')
        verifier(p.evaluate(SANS_DEFILEMENT_H), '390 px : défilement horizontal dans le volet')
        s.capture(sortie / 'P117ga-390-classer.png')
        s.propre('390 px')
    finally:
        _fin(banc)


# ------------------------------------------------------------------------------------------------ P117ga (5.6.118) : barres ordonnées et alignées
# Sans sélection : [tout] titre (au-delà de 1600 px) · Nouveau · Rechercher · Filtrer · ⟳ · ⋯ Plus — groupe IA aligné à droite.
# Avec sélection : [tout] « N coché(s) » · groupe IA · Ranger (Déplacer vers…, Dossier client, Archiver, Supprimer) · ⋯ Plus.
ORDRE_SANS = ('#bx5625 .q116-tout', '#bx5625 #bx5625-title', '#bx5625 .bx5628-new', '#bx5625 .bx5625-search input[name=q]', '#bx5625 [data-q116="filtrer"]',
              '#bx5625 [data-bx56106="actualiser"]', '#bx5625 .bx56106-outils details.bx56106-plus > summary', '#bx5625 .g117-barre [data-g117="resumer"]',
              '#bx5625 .g117-barre [data-g117="repondre"]', '#bx5625 .g117-barre [data-g117="classer"]')
ORDRE_SEL = ('#bx5625 .q116-tout', '#bx56106-actions .bx56106-compte', '#bx56106-actions .g117-barre [data-g117="resumer"]',
             '#bx56106-actions .g117-barre [data-g117="repondre"]', '#bx56106-actions .g117-barre [data-g117="classer"]', '#bx56106-actions .bx56106-deplacer',
             '#bx56106-actions .bx56106-client > summary', '#bx56106-actions [data-action="archive"]', '#bx56106-actions [data-action="trash"]',
             '#bx56106-actions details.bx56106-plus > summary')
TEXTES = ('#bx5625 .q116-tout', '#bx5625 #bx5625-title', '#bx56106-actions .bx56106-compte')   # alignés sur le milieu des commandes (pas des boutons)
BOITES_JS = """(sels) => {
  const h = document.querySelector('#bx5625 .bx5625-head').getBoundingClientRect();
  return {tete: {top: h.top, height: h.height, left: h.left, right: h.right}, el: sels.map(s => {
    const n = document.querySelector(s); if (!n) return {sel: s, visible: false};
    const r = n.getBoundingClientRect(), st = getComputedStyle(n);
    return {sel: s, visible: r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && !n.closest('[hidden]'),
            top: r.top, height: r.height, left: r.left, right: r.right, milieu: r.top + r.height / 2};
  })};
}"""
DEBORDE_JS = """() => ['#bx5625 .bx5625-head', '#bx56106-actions'].filter(s => {
  const n = document.querySelector(s); if (!n || n.closest('[hidden]') || getComputedStyle(n).display === 'none') return false;
  return n.scrollWidth > n.clientWidth + 1 || n.getBoundingClientRect().right > window.innerWidth + 1;
})"""


def _barre_alignee(p, ordre, quoi):
    m = p.evaluate(BOITES_JS, list(ordre))
    el = m['el']
    print('    P118 %s : barre de %.0f px — %s' % (quoi, m['tete']['right'] - m['tete']['left'],
          ', '.join('%s %.0f' % (e['sel'].split(' ')[-1], (e['right'] - e['left']) if e['visible'] else -1) for e in el)))
    absents = [e['sel'] for e in el if not e['visible']]
    verifier(not absents, '%s : commandes absentes ou cachées : %s' % (quoi, absents))
    commandes = [e for e in el if e['sel'] not in TEXTES]
    ref = commandes[0]
    ecarts = ['%s (haut %.1f, hauteur %.1f)' % (e['sel'], e['top'], e['height']) for e in commandes
              if abs(e['top'] - ref['top']) > 2 or abs(e['height'] - ref['height']) > 2]
    verifier(not ecarts, '%s : boutons non alignés sur %s (haut %.1f, hauteur %.1f) : %s' % (quoi, ref['sel'], ref['top'], ref['height'], ecarts))
    decales = [e['sel'] for e in el if e['sel'] in TEXTES and abs(e['milieu'] - ref['milieu']) > 2]
    verifier(not decales, '%s : textes hors de la ligne des boutons : %s' % (quoi, decales))
    desordre = [(a['sel'], b['sel']) for a, b in zip(el, el[1:]) if b['left'] < a['right'] - 1]
    verifier(not desordre, '%s : ordre inattendu : %s' % (quoi, desordre))
    verifier(m['tete']['height'] <= ref['height'] + 8, '%s : barre sur plusieurs lignes (%.0f px)' % (quoi, m['tete']['height']))
    return m


def p118_barres(p, s, sortie, serveur):
    """Barres de la liste ordonnées, sur une ligne et alignées à 1920 et 1366 px (sans sélection, un courriel coché) ; « Déplacer vers… »
    (recherche comprise) déplace réellement ; « Plus » réutilisé pendant la sélection ; 390 px sans débordement horizontal."""
    for nom in ('Expertises', 'Factures', 'Procedures', 'Procedures/MARTIN', 'Procedures/DURAND'):
        if nom not in serveur.boites:
            serveur.creer(nom)
    for largeur, hauteur in ((1920, 1080), (1366, 768)):
        p.set_viewport_size({'width': largeur, 'height': hauteur})
        s.aller('/courriels')
        _attendre_liste(p)
        ordre = ORDRE_SANS if largeur > 1600 else tuple(x for x in ORDRE_SANS if x != '#bx5625 #bx5625-title')   # titre caché sous 1600 px
        m = _barre_alignee(p, ordre, '%d px sans sélection' % largeur)
        classer = m['el'][-1]
        verifier(classer['right'] >= m['tete']['right'] - 4, '%d px : groupe IA non aligné à droite (%.0f / %.0f)' % (largeur, classer['right'], m['tete']['right']))
        haut_sans = m['tete']['height']
        s.capture(sortie / ('P118-barre-%d-sans.png' % largeur))
        uid = p.evaluate("() => document.querySelectorAll('#bx5625-rows .ax-row[data-uid]')[1].getAttribute('data-uid')")
        _cocher(p, [uid])
        m = _barre_alignee(p, ORDRE_SEL, '%d px, 1 coché' % largeur)
        verifier(abs(m['tete']['height'] - haut_sans) <= 2, '%d px : la barre de sélection n’a pas la hauteur de la barre de la liste (%.0f / %.0f)'
                 % (largeur, m['tete']['height'], haut_sans))
        verifier(p.locator('#bx56106-actions .bx56106-compte').inner_text().strip() == '1 coché', '%d px : « 1 coché » attendu' % largeur)
        for sel, quoi in (('#bx5625 .bx5625-search', 'la recherche'), ('#bx5625 .bx5628-new', '« Nouveau »'), ('#bx5625 select.bx56106-deplacer', 'l’ancienne liste « Déplacer… »'),
                          ('#bx56106-actions .c5670-searchbar', 'une recherche de dossier séparée')):
            verifier(not p.locator(sel).is_visible(), '%d px, 1 coché : %s reste affiché' % (largeur, quoi))
        verifier(p.locator('#bx5625 details.bx56106-plus').count() == 1, '« Plus » en double')
        verifier(p.evaluate(SANS_DEFILEMENT_H) and not p.evaluate(DEBORDE_JS), '%d px, 1 coché : débordement horizontal' % largeur)
        print('    P118 %d px : barre %.0f px sans sélection, %.0f px avec ; mode %s' % (largeur, haut_sans, m['tete']['height'],
              p.evaluate("document.querySelector('#bx5625 .bx5625-head').className")))
        s.capture(sortie / ('P118-barre-%d-selection.png' % largeur))
        if largeur == 1920:
            # « Plus » pendant la sélection : Marquer, → Tâche, → Agenda, Imprimer, Enregistrer sous ; Échap referme sur son bouton
            plus = p.locator('#bx56106-actions details.bx56106-plus > summary')
            plus.click()
            for sel, quoi in (('.bx56106-plus-sel .bx56106-marquer-btn', 'Marquer'), ('.bx56106-plus-sel .lx56106-v button:has-text("Tâche")', '→ Tâche'),
                              ('.bx56106-plus-sel .lx56106-v button:has-text("Agenda")', '→ Agenda'), ('.bx56106-plus-sel .lx56106-v button:has-text("Imprimer")', 'Imprimer'),
                              ('.bx56106-plus-sel details.lx56106-menu > summary', 'Enregistrer sous'),
                              ('.bx56106-plus-sel [data-bx56106="actualiser-selection"]', 'Actualiser la liste')):
                verifier(p.locator('#bx56106-actions ' + sel).is_visible(), '« Plus » pendant la sélection : « %s » absent' % quoi)
            p.locator('#bx56106-actions .bx56106-plus-sel .bx56106-marquer-btn').click()
            verifier(p.locator('#bx56106-actions .bx56106-marquer-menu [data-action="lu"]').is_visible(), '« Marquer » ne se déplie pas dans « Plus »')
            p.keyboard.press('Escape')
            verifier(p.locator('#bx56106-actions .bx56106-plus-sel .bx56106-marquer-btn').is_visible(), 'Échap dans « Marquer » referme aussi « Plus »')
            s.capture(sortie / 'P118-plus-selection-1920.png')
            p.keyboard.press('Escape')
            verifier(not p.locator('#bx56106-actions .bx56106-plus-sel').is_visible(), 'Échap ne referme pas « Plus »')
            # « Déplacer vers… » : recherche dans le même panneau, clavier (Échap rend le focus), déplacement réel
            bouton = p.locator('#bx56106-actions .bx56106-deplacer')
            verifier(bouton.bounding_box()['width'] <= 220, '« Déplacer vers… » trop large (%.0f px)' % bouton.bounding_box()['width'])
            bouton.click()
            panneau = p.locator('#bx56106-deplacer-panneau')
            verifier(panneau.is_visible() and bouton.get_attribute('aria-expanded') == 'true', '« Déplacer vers… » ne s’ouvre pas')
            verifier(p.evaluate("document.activeElement.classList.contains('bx56106-deplacer-champ')"), 'le focus n’est pas dans la recherche du dossier')
            p.keyboard.type('durand')
            noms = [t.strip() for t in panneau.locator('.bx56106-cible').all_inner_texts()]
            verifier(noms == ['Procedures › DURAND'], 'recherche « durand » : %r' % noms)
            p.keyboard.press('Escape')
            verifier(not panneau.is_visible() and p.evaluate("document.activeElement.classList.contains('bx56106-deplacer')"), 'Échap ne referme pas sur « Déplacer vers… »')
            bouton.press('ArrowDown')
            p.keyboard.type('procedures/dur')
            s.capture(sortie / 'P118-deplacer-1920.png')
            with p.expect_response(lambda r: '/m56106/boite/actions' in r.url and r.request.method == 'POST') as rep:
                p.keyboard.press('Enter')
            verifier(rep.value.json().get('reussis') == 1, 'déplacement : %s' % rep.value.json().get('message'))
            verifier(len(serveur.boites['Procedures/DURAND']['uids']) == 1 and int(uid) not in serveur.boites['INBOX']['uids'], 'le courriel n’a pas été déplacé')
            _attendre_liste(p)
        s.propre('barres ordonnées %d px' % largeur)
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/courriels')
    _attendre_liste(p)
    verifier(p.evaluate(SANS_DEFILEMENT_H) and not p.evaluate(DEBORDE_JS), '390 px sans sélection : débordement horizontal %s' % p.evaluate(DEBORDE_JS))
    s.capture(sortie / 'P118-barre-390-sans.png')
    uid = p.evaluate("() => document.querySelector('#bx5625-rows .ax-row[data-uid]').getAttribute('data-uid')")
    _cocher(p, [uid])
    verifier(p.locator('#bx56106-actions').is_visible(), '390 px : barre de sélection absente')
    verifier(p.evaluate(SANS_DEFILEMENT_H) and not p.evaluate(DEBORDE_JS), '390 px, 1 coché : débordement horizontal %s' % p.evaluate(DEBORDE_JS))
    s.capture(sortie / 'P118-barre-390-selection.png')
    s.propre('barres ordonnées 390 px')


# ------------------------------------------------------------------------------------------------ P117gb : classer et annuler
def _courriels_gb(serveur):
    from faux_imap56106 import message
    a = serveur.ajouter('INBOX', message(201, objet='Pièces complémentaires', expediteur='Durand <durand@example.test>', corps='Bonjour Maître, voici les pièces.'), {'\\Seen'})
    b = serveur.ajouter('INBOX', message(202, objet='Calendrier DOS-002', expediteur='Greffe <greffe@example.test>', corps='Bonjour Maître, calendrier fictif.'), {'\\Seen'})
    c = serveur.ajouter('INBOX', message(203, objet='Lettre d’information', expediteur='Orlandec <orlandec@example.test>', corps='Bonjour, lettre fictive.'), {'\\Seen'})
    return str(a), str(b), str(c)


def _ou(serveur, n):
    """Dossier de la fausse messagerie qui contient le courriel numéro ``n`` (Message-ID ``<l106-n@example.test>``)."""
    repere = ('<l106-%d@example.test>' % n).encode()
    for nom, boite in serveur.boites.items():
        if any(repere in brut for _, brut, _ in boite['uids'].values()):
            return nom
    return None


def p117gb_classer(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    serveur = _messagerie(banc, n=6)
    a, b, c = _courriels_gb(serveur)
    with banc.desk() as d:                                   # IA en pause : le classement n'en a pas besoin
        d.setting('missions567:pause', True)
    try:
        s.connecter()
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.aller('/courriels')
        _attendre_liste(p)
        _cocher(p, (a, b, c))
        with p.expect_response(lambda r: '/m56117/courriels/classer/apercu' in r.url):
            p.locator('#bx5625 [data-g117="classer"]').click()
        p.wait_for_selector('#bx5625-panel .g117-lignes', timeout=15000)
        ligne = lambda u: p.locator('#bx5625-panel .g117-ligne[data-uid="%s"]' % u)
        for u in (a, b):
            verifier(ligne(u).locator('.g117-coche').is_checked() and 'Sûr' in ligne(u).locator('.g117-confiance').inner_text(), 'cas sûr non coché : %s' % u)
        verifier(not ligne(c).locator('.g117-coche').is_checked() and ligne(c).locator('.g117-coche').is_disabled(), 'cas « à choisir » coché d’office')
        verifier('À choisir' in ligne(c).locator('.g117-confiance').inner_text(), 'cas incertain sans « À choisir »')
        verifier('DURAND - DOS-001' in ligne(a).locator('.g117-cible').inner_text(), 'sous-dossier prévu absent : %r' % ligne(a).locator('.g117-cible').inner_text())
        verifier('correspondant' in ligne(a).locator('.g117-raison').inner_text(), 'raison absente')
        appliquer = p.locator('#bx5625-panel [data-g117="appliquer"]')
        verifier(appliquer.inner_text().strip() == 'Classer (2)', 'bouton « Classer (n) » : %r' % appliquer.inner_text())
        ligne(c).locator('select.g117-dossier').select_option('DOS-003')
        verifier(ligne(c).locator('.g117-coche').is_checked() and appliquer.inner_text().strip() == 'Classer (3)', 'le dossier choisi ne coche pas la ligne')
        s.capture(sortie / 'P117gb-apercu.png')
        with p.expect_response(lambda r: '/m56117/courriels/classer/appliquer' in r.url) as rep:
            appliquer.click()
        verifier(rep.value.status == 200, 'classement refusé : %s' % rep.value.text()[:200])
        p.wait_for_selector('#g117-bandeau [data-g117="annuler-bandeau"]', timeout=10000)
        verifier('3 courriels classés' in p.locator('#g117-bandeau').inner_text(), 'bandeau : %r' % p.locator('#g117-bandeau').inner_text())
        ou = {u: _ou(serveur, n) for u, n in ((a, 201), (b, 202), (c, 203))}
        print('    P117gb classés :', ou)
        verifier(ou[a] == 'Dossiers clients/DURAND - DOS-001' and ou[b] == 'Dossiers clients/MARTIN - DOS-002' and ou[c] == 'Dossiers clients/ZORVAL - DOS-003',
                 'courriels non déplacés dans leurs sous-dossiers : %s' % ou)
        s.capture(sortie / 'P117gb-bandeau.png')
        s.propre('classer automatiquement (IA en pause)')
        with p.expect_response(lambda r: '/m56117/courriels/classements/annuler' in r.url):
            p.locator('#g117-bandeau [data-g117="annuler-bandeau"]').click()
        p.wait_for_timeout(800)
        verifier('remis' in p.locator('#g117-bandeau').inner_text(), 'bandeau après annulation : %r' % p.locator('#g117-bandeau').inner_text())
        ou = {u: _ou(serveur, n) for u, n in ((a, 201), (b, 202), (c, 203))}
        verifier(set(ou.values()) == {'INBOX'}, 'annulation : courriels non remis dans la boîte de réception : %s' % ou)
        verifier(not [n for n in serveur.boites if n.startswith('Dossiers clients/')], 'annulation : sous-dossiers vides non supprimés')
        s.propre('annuler depuis le bandeau')
        # nouveau lot ; un courriel déplacé ensuite par l'avocat ailleurs : « non touché »
        s.aller('/courriels')
        _attendre_liste(p)
        uids = p.evaluate("""() => Object.values(window.axh5625Liste.etat.lignes).filter(m => /Pièces complémentaires|Calendrier DOS-002/.test(m.subject)).map(m => String(m.uid))""")
        verifier(len(uids) == 2, 'courriels remis introuvables dans la liste : %s' % uids)
        _cocher(p, uids)
        with p.expect_response(lambda r: '/m56117/courriels/classer/apercu' in r.url):
            p.locator('#bx5625 [data-g117="classer"]').click()
        p.wait_for_selector('#bx5625-panel .g117-lignes', timeout=15000)
        with p.expect_response(lambda r: '/m56117/courriels/classer/appliquer' in r.url):
            p.locator('#bx5625-panel [data-g117="appliquer"]').click()
        p.wait_for_selector('#g117-bandeau [data-g117="annuler-bandeau"]', timeout=10000)
        sd = serveur.boites['Dossiers clients/DURAND - DOS-001']['uids']
        u = next(iter(sd))
        serveur.ajouter('Archives', sd.pop(u)[1], {'\\Seen'})
        p.locator('#bx5625 details.bx56106-plus > summary').click()
        p.locator('#bx5625 [data-g117-menu="derniers"]').click()
        p.wait_for_selector('#bx5625-panel .g117-lot-ligne', timeout=10000)
        verifier(p.locator('#bx5625-panel .g117-lot-ligne').count() == 2, 'Derniers classements : deux lots attendus')
        verifier('annulé' in p.locator('#bx5625-panel .g117-lot-ligne').nth(1).inner_text(), 'le premier lot n’est pas dit annulé')
        p.locator('#bx5625-panel .g117-lot-ligne').first.locator('summary').click()
        verifier('INBOX' in p.locator('#bx5625-panel .g117-lot-ligne').first.inner_text(), 'journal sans dossier d’origine')
        s.capture(sortie / 'P117gb-derniers.png')
        with p.expect_response(lambda r: '/m56117/courriels/classements/annuler' in r.url):
            p.locator('#bx5625-panel .g117-lot-ligne').first.locator('[data-g117="annuler-lot"]').click()
        p.wait_for_timeout(800)
        texte = p.locator('#bx5625-panel .g117-lot-ligne').first.inner_text()
        verifier('non touché' in texte and '1 courriel remis' in texte, 'annulation partielle non dite : %r' % texte)
        verifier(_ou(serveur, 201) == 'Archives' and _ou(serveur, 202) == 'INBOX',
                 'le courriel déplacé ailleurs a été touché, ou l’autre non remis')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT_H), '390 px : défilement horizontal dans « Derniers classements »')
        s.capture(sortie / 'P117gb-derniers-390.png')
        s.propre('Derniers classements')
    finally:
        with banc.desk() as d:
            d.setting('missions567:pause', False)
        _fin(banc)


# ------------------------------------------------------------------------------------------------ P117gc : répondre et résumer
def reponse_resume(corps):
    for message in corps.get('messages') or []:
        try:
            donnees = json.loads(message.get('content') or '')
        except (TypeError, ValueError):
            continue
        if isinstance(donnees, dict) and isinstance(donnees.get('courriels'), list):
            return json.dumps({'synthese': SYNTHESE, 'courriels': [{'ref': x['ref'], 'demande': 'Demande fictive.', 'actions': ['creer_tache']} for x in donnees['courriels']],
                               'actions': [{'type': 'repondre', 'ref': donnees['courriels'][0]['ref'], 'libelle': 'Accuser réception'}]}, ensure_ascii=False)
    return _nav().reponse_fictive(corps)


def p117gc_repondre_resumer(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    serveur = _messagerie(banc, n=4)                         # (chemin des tests ajouté : faux serveur, dates relatives)
    from faux_imap56106 import message
    from dates_relatives import jour, texte_date
    d1 = str(serveur.ajouter('INBOX', message(301, objet='Demande de pièces', expediteur='Durand <durand@example.test>',
                                              corps='Bonjour Maître, merci de nous transmettre les pièces avant le %s.' % texte_date(jour(20))), {'\\Seen'}))
    d2 = str(serveur.ajouter('INBOX', message(302, objet='Relance du dossier', expediteur='Martin <martin@example.test>', corps='Bonjour, une relance fictive.'), {'\\Seen'}))
    reponse = banc.modele.reponse
    banc.modele.reponse = reponse_resume
    try:
        s.connecter()
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.aller('/courriels')
        _attendre_liste(p)
        _cocher(p, (d1, d2))
        with p.expect_response(lambda r: '/m5670/courriels/traiter' in r.url) as rep:
            p.locator('#bx5625 [data-g117="repondre"]').click()
        corps = rep.value.request.post_data_json
        verifier(sorted(x['uid'] for x in corps['items']) == sorted((d1, d2)), 'Répondre par IA : courriels inattendus %s' % corps)
        p.wait_for_selector('#bx5625-panel .g117-suivi .lx56106-point', timeout=10000)
        verifier(p.locator('#bx5625-panel .g117-suivi .lx56106-point').count() == 2, 'suivi : une ligne par courriel attendue')
        verifier('En préparation' in p.locator('#bx5625-panel .g117-suivi').inner_text(), 'suivi : état initial absent')
        verifier(p.locator('#bx5625-panel [data-g117="a-relire"]').get_attribute('href').endswith('/a-relire'), 'lien vers « À relire » absent')
        with banc.desk() as d:                               # le travail de préparation est essayé ailleurs : ici, son état affiché
            d.db.execute("UPDATE jobs SET status='done', result=? WHERE kind='prepare_reply'", (json.dumps({'projet_prepare': True, 'depot_autorise': True}),))
            d.db.commit()
        p.wait_for_function("() => (document.querySelector('#bx5625-panel .g117-suivi') || {}).innerText.split('Brouillon prêt').length === 3", timeout=20000)
        s.capture(sortie / 'P117gc-suivi.png')
        s.propre('Répondre par IA')
        _cocher(p, (d1, d2))
        with p.expect_response(lambda r: '/m56106/lecteur/resumer' in r.url):
            p.locator('#bx5625 [data-g117="resumer"]').click()
        verifier(p.locator('#bx5625-panel .lx56106-resume').is_visible(), 'volet du résumé absent')
        banc.travailler()
        p.wait_for_selector('#bx5625-panel .lx56106-synthese', timeout=20000)
        texte = p.locator('#bx5625-panel .lx56106-resume').inner_text()
        verifier(SYNTHESE in texte, 'synthèse absente')
        for titre in ('Courriel par courriel', 'Synthèse', 'Points à traiter', 'Échéances'):
            verifier(titre in texte, 'résumé : « %s » absent' % titre)
        verifier(texte.index('Courriel par courriel') < texte.index('Synthèse') < texte.index('Points à traiter'), 'résumé : ordre attendu (courriels, puis synthèse)')
        verifier(texte_date(jour(20)).split()[0] in texte or jour(20).strftime('%d/%m/%Y') in texte, 'échéance repérée absente')
        s.capture(sortie / 'P117gc-resume.png')
        with p.expect_response(lambda r: '/m56113/notes/creer' in r.url) as rep:
            p.locator('#bx5625-panel [data-lx117="note"]').click()
        verifier(rep.value.status == 200, 'note refusée : %s' % rep.value.text()[:200])
        with banc.desk() as d:
            note = d.db.execute("SELECT titre, texte FROM notes56113 ORDER BY id DESC LIMIT 1").fetchone()
        verifier(note and note['titre'].startswith('Résumé de 2 courriels') and SYNTHESE in note['texte'], 'note du résumé absente : %s' % (dict(note) if note else None))
        s.propre('Résumer, Enregistrer en note')
    finally:
        banc.modele.reponse = reponse
        _fin(banc)


PARCOURS = (('P117ga', 'Courriels : Résumer, Répondre par IA, Classer automatiquement toujours visibles (grisés, nombre, clavier, sombre, 390 px)', p117ga_barre),
            ('P117gb', 'Courriels : classer automatiquement (IA en pause, aperçu, sûr / à choisir), bandeau Annuler, Derniers classements, non touché', p117gb_classer),
            ('P117gc', 'Courriels : Répondre par IA (suivi des brouillons), Résumer (synthèse, échéances), Enregistrer en note', p117gc_repondre_resumer))


def main(argv=None):
    """Lancement seul (sans inscription dans ``PARCOURS`` du banc)."""
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p117g'))
    parser.add_argument('--navigateur', default='msedge')
    parser.add_argument('--parcours', default=','.join(i for i, _, _ in PARCOURS))
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    NAV = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(NAV)
    return NAV.lancer(args.navigateur, args.sortie, tuple(x for x in args.parcours.split(',') if x), continuer=True)


if __name__ == '__main__':
    sys.exit(main())
