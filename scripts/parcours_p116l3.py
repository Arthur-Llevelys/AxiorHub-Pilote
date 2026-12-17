"""5.6.116 (lot L3) : parcours P116q à P116u du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau,
aucun modèle ; fausse messagerie IMAP dans le processus du banc, ``tests/faux_imap56106.py``).

- P116q (E1) : à 1366 × 768, la barre du courriel ouvert tient sur une ligne (Répondre ▾, Transférer, Classer…, Archiver, Supprimer, Plus ▾),
  sans seconde barre ni « Déplacer… », recherche ou « Sous-dossier client » visibles ; menus « Répondre ▾ » et « Plus ▾ » au clavier (flèches,
  Échap) ; chaque commande d'origine présente (répondre à tous, plus tard, avec l'IA ; marquer, routine, imprimer, enregistrer sous,
  conversation, tâche, agenda) ; « Créer une tâche » depuis « Plus » ; « Répondre à tous » depuis « Répondre ▾ ».
- P116r (E1, E2) : « Classer… » — recherche d'un dossier de la messagerie (Entrée : courriel réellement déplacé), puis d'un dossier client
  (« Déplacer dans son sous-dossier » : sous-dossier créé sous « Dossiers clients ») ; Échap referme ; courriel sans dossier reconnu :
  « Ignoré par l'agent » et « Dossier : à choisir » remplacés par « Classer dans un dossier ».
- P116s (E2, E3) : liste sans « Ignoré » (mode simple), « À examiner », « Brouillon prêt », « Attention » visibles ; détails techniques :
  états techniques visibles ; case « tout cocher » en tête de liste ; « Traiter (IA) » seulement avec une sélection ; « Filtrer ▾ » (Dans,
  trier, filtrer) ; « Envois programmés » sous « Envoyés » ; barre de la liste sur une ligne.
- P116t (E5) : colonne des dossiers élargie à la souris puis au clavier, largeur gardée après rechargement, double-clic : largeur d'origine ;
  infobulle avec le nom entier ; stockage du navigateur bloqué : aucune erreur.
- P116u (E6) : erreurs du serveur sans message (lecture du courriel, action) : message en clair, jamais le code.
Lancement seul : ``python scripts/parcours_p116l3.py [--navigateur msedge] [--parcours P116q] [--sortie DOSSIER]``.
"""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
NAV = None
REPLI = 'Une erreur est survenue. Réessayez ; si elle persiste, voyez Paramètres › Diagnostic.'
LONG = 'Dossiers clients/KERVILAC ZORVAL - DOS-003 - Succession'
SANS_DEFILEMENT_H = 'document.scrollingElement.scrollWidth <= window.innerWidth + 1'
AFFICHE = "(sel) => { const n = document.querySelector(sel); return !!n && n.getClientRects().length > 0; }"
UNE_LIGNE = """(sel) => { const bar = document.querySelector(sel); if (!bar) return null;
  const vus = Array.from(bar.querySelectorAll(':scope > .q116-zone > .bx5628-btn, :scope > .q116-zone > .q116-slot-rep > .bx5628-btn, :scope > .q116-zone > .q116-menu-racine > .bx5628-btn'))
    .filter(b => b.getClientRects().length);
  const hauts = vus.map(b => Math.round(b.getBoundingClientRect().top));
  const r = bar.getBoundingClientRect();
  return {boutons: vus.length, hauts: Array.from(new Set(hauts)), hauteur: Math.round(r.height), largeur: Math.round(r.width),
          deborde: bar.scrollWidth > bar.clientWidth + 1, droite: Math.max.apply(null, vus.map(b => Math.round(b.getBoundingClientRect().right))),
          bord: Math.round(r.right)}; }"""


def _mode_simple(p):
    """5.6.123 : masque les détails techniques du compte (affichés par défaut), par la même route que Mon compte."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import parcours_p115l1
    parcours_p115l1._details_techniques(p, False)


def _nav():
    if NAV is not None:
        return NAV
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _messagerie(banc):
    """Fausse messagerie du lot L (60 courriels) + un dossier client au nom très long (E5)."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p106l
    parcours_p106l.NAV = _nav()
    serveur = parcours_p106l.preparer_messagerie(banc)
    serveur.creer('Dossiers clients')
    serveur.creer(LONG)
    from faux_imap56106 import message
    serveur.ajouter('Drafts', message(970, objet='Brouillon fictif DOS-001', expediteur='Cabinet <cabinet@example.test>'), {'\\Seen', '\\Draft'})
    serveur.ajouter('Sent', message(971, objet='Pièces DOS-002 (fictif, envoyé)', expediteur='Cabinet <cabinet@example.test>',
                                    destinataire='martin@example.test'), {'\\Seen'})
    return serveur


def _fin(banc):
    import parcours_p106l
    parcours_p106l.restaurer_messagerie(banc)


def _attendre_liste(p):
    p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000)
    p.wait_for_timeout(400)


def _etats(banc, p, etats):
    """États de l'agent posés sur les premières lignes (clé lue dans la liste affichée), comme le moteur les inscrit."""
    from agent.state import State
    lignes = p.evaluate("() => Array.from(document.querySelectorAll('#bx5625-rows .ax-row[data-uid]')).map(r => { const m = window.axh5625Liste.etat.lignes[r.getAttribute('data-uid')]; return [m.uid, m.key, m.subject]; })")
    st = State(banc.config['state_dir'])
    poses = {}
    for (uid, cle, _objet), statut in zip(lignes, etats):
        st.set(cle, '<l116-%s@example.test>' % uid, 't-%s' % uid, statut, 'essai')
        poses[str(uid)] = statut
    return poses


def _ouvrir(p, index=0, uid=None):
    ligne = p.locator('#bx5625-rows .ax-row[data-uid="%s"]' % uid) if uid else p.locator('#bx5625-rows .ax-row[data-uid]').nth(index)
    uid = ligne.get_attribute('data-uid')
    ligne.click()
    p.wait_for_selector('#bx5625-panel .q116-barre [data-q116="plus"]', timeout=15000)
    p.wait_for_selector('#bx5625-panel .q116-menu-plus [data-q116="tache"]', state='attached', timeout=15000)
    p.wait_for_timeout(300)
    return uid


# ------------------------------------------------------------------------------------------------ P116q : barre sur une ligne
def p116q_barre(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    _messagerie(banc)
    try:
        s.connecter()
        for largeur, hauteur in ((1366, 768), (1920, 950)):
            p.set_viewport_size({'width': largeur, 'height': hauteur})
            s.aller('/courriels')
            _attendre_liste(p)
            _ouvrir(p, 1)
            m = p.evaluate(UNE_LIGNE, '#bx5625-panel .bx5628-bar')
            print('    P116q %d × %d :' % (largeur, hauteur), json.dumps(m))
            verifier(m and m['boutons'] >= 7, '%d px : barre incomplète %s' % (largeur, m))
            verifier(len(m['hauts']) == 1 and m['hauteur'] <= 52, '%d px : la barre du courriel tient sur plusieurs lignes %s' % (largeur, m))
            verifier(not m['deborde'] and m['droite'] <= m['bord'] + 1, '%d px : la barre du courriel déborde %s' % (largeur, m))
            verifier(p.evaluate(SANS_DEFILEMENT_H), '%d px : défilement horizontal' % largeur)
            for cle in ('repondre', 'repondre-menu', 'transferer', 'classer', 'archiver', 'supprimer', 'plus'):
                verifier(p.locator('#bx5625-panel .q116-barre [data-q116="%s"]' % cle).is_visible(), '%d px : « %s » absent de la barre' % (largeur, cle))
            for sel, quoi in (('#bx5625-panel .lx56106-barre', 'seconde barre'), ('#bx5625-panel select.bx5628-move', '« Déplacer… »'),
                              ('#bx5625-panel .c5670-find', 'champ de recherche'), ('#bx5625-panel .c5670-go', '« Rechercher »'),
                              ('#bx5625-panel .bx5625-classer-btn', '« Classer dans un dossier » du bas')):
                verifier(not p.evaluate(AFFICHE, sel), '%d px : %s encore affiché' % (largeur, quoi))
            verifier(p.locator('#bx5625-panel .q116-barre button:visible', has_text='Sous-dossier client').count() == 0, '« Sous-dossier client » encore affiché')
            s.capture(sortie / ('P116q-barre-%d.png' % largeur))
        # menu « Répondre ▾ » au clavier
        fleche = p.locator('#bx5625-panel [data-q116="repondre-menu"]')
        verifier(fleche.get_attribute('aria-haspopup') == 'menu' and fleche.get_attribute('aria-expanded') == 'false', '« Répondre ▾ » : rôles ARIA absents')
        fleche.focus()
        p.keyboard.press('ArrowDown')
        menu = p.locator('#bx5625-panel .q116-menu-repondre')
        verifier(menu.is_visible() and fleche.get_attribute('aria-expanded') == 'true', '« Répondre ▾ » ne s’ouvre pas au clavier')
        for cle in ('repondre-tous', 'plus-tard', 'repondre-ia'):
            verifier(menu.locator('[data-q116="%s"]' % cle).is_visible(), '« Répondre ▾ » : « %s » absent' % cle)
        ordre = menu.evaluate("m => Array.from(m.children).map(x => x.getAttribute('data-q116'))")
        verifier(ordre[:3] == ['repondre-tous', 'plus-tard', 'repondre-ia'], 'ordre du menu « Répondre ▾ » : %s' % ordre)
        verifier(p.evaluate("document.activeElement.getAttribute('data-q116')") == 'repondre-tous', 'le focus n’entre pas dans « Répondre ▾ »')
        p.keyboard.press('ArrowDown')
        verifier(p.evaluate("document.activeElement.getAttribute('data-q116')") == 'plus-tard', 'flèche bas sans effet dans « Répondre ▾ »')
        p.keyboard.press('Escape')
        verifier(not menu.is_visible() and p.evaluate("document.activeElement.getAttribute('data-q116')") == 'repondre-menu', 'Échap ne referme pas « Répondre ▾ » sur son bouton')
        verifier(p.evaluate("() => window.axh56116Courriels && typeof window.axh56116Courriels.repondreIA === 'function'"), 'point d’accroche « Répondre avec l’IA » absent')
        # 5.6.116 (réunion des lots) : « Répondre ▾ › Répondre avec l'IA » ouvre la fenêtre guidée du lot L2
        fleche.click()
        menu.locator('[data-q116="repondre-ia"]').click()
        p.wait_for_selector('[data-r116] [data-r116-choix="rendez_vous"]', timeout=10000)
        verifier(p.locator('[data-r116] [data-r116-choix="rendez_vous"]').is_visible(), '« Répondre avec l’IA » n’ouvre pas la fenêtre guidée')
        p.keyboard.press('Escape')
        verifier(p.locator('[data-r116]').count() == 0, 'Échap ne ferme pas la fenêtre guidée')
        # menu « Plus ▾ » : commandes d'origine, clavier, « Créer une tâche »
        plus = p.locator('#bx5625-panel [data-q116="plus"]')
        plus.click()
        mp = p.locator('#bx5625-panel .q116-menu-plus')
        verifier(mp.is_visible() and plus.get_attribute('aria-expanded') == 'true', '« Plus ▾ » ne s’ouvre pas')
        for cle in ('marquer', 'routine', 'imprimer', 'enregistrer', 'conversation', 'tache', 'agenda'):
            verifier(mp.locator('[data-q116="%s"]' % cle).is_visible(), '« Plus ▾ » : « %s » absent' % cle)
        verifier(p.evaluate("document.activeElement.closest('.q116-menu-plus') !== null"), 'le focus n’entre pas dans « Plus ▾ »')
        p.keyboard.press('End')
        p.keyboard.press('Home')
        p.keyboard.press('ArrowDown')
        verifier(p.evaluate("document.activeElement.closest('.q116-menu-plus') !== null"), 'flèches hors du menu « Plus ▾ »')
        # « Enregistrer sous » : sous-menu ; Échap ferme d'abord le sous-menu, puis le menu
        mp.locator('[data-q116="enregistrer"] > summary').click()
        verifier(mp.locator('[data-q116="enregistrer"] .lx56106-menu-corps button').first.is_visible(), '« Enregistrer sous » ne se déplie pas dans « Plus »')
        mp.locator('[data-q116="enregistrer"] .lx56106-menu-corps button').first.focus()
        p.keyboard.press('Escape')
        verifier(mp.is_visible() and not mp.locator('[data-q116="enregistrer"]').evaluate('d => d.open'), 'Échap : sous-menu « Enregistrer sous » non refermé seul')
        p.keyboard.press('Escape')
        verifier(not mp.is_visible() and p.evaluate("document.activeElement.getAttribute('data-q116')") == 'plus', 'Échap ne referme pas « Plus ▾ » sur son bouton')
        # « Marquer » dans « Plus » : sous-menu au clavier
        plus.click()
        mp.locator('[data-q116="marquer"] .bx56106-marquer-btn').click()
        verifier(mp.locator('.bx56106-marquer-menu [data-action="epingler"]').is_visible(), '« Marquer » ne se déplie pas dans « Plus »')
        p.keyboard.press('Escape')
        verifier(mp.is_visible(), 'Échap dans « Marquer » referme tout le menu « Plus »')
        p.keyboard.press('Escape')
        plus.click()
        mp.locator('[data-q116="tache"]').click()
        p.wait_for_selector('#bx5625-panel form.lx56106-formulaire', timeout=10000)
        p.wait_for_timeout(200)                        # le menu se referme juste après la commande (tâche suivante du navigateur)
        verifier(not mp.is_visible(), '« Plus ▾ » reste ouvert après « Créer une tâche »')
        verifier(p.locator('#bx5625-panel form.lx56106-formulaire input').first.input_value() != '', 'tâche non préremplie depuis « Plus »')
        s.propre('menus Répondre et Plus')
        # « Répondre à tous » depuis le menu : la rédaction s'ouvre
        p.locator('#bx5625-panel [data-q116="repondre-menu"]').click()
        p.locator('#bx5625-panel [data-q116="repondre-tous"]').click()
        p.wait_for_selector('form.bx5628-compose .bx5628-editor', timeout=15000)
        verifier('Répondre à tous' in p.locator('form.bx5628-compose .bx5628-compose-head h2').inner_text(), '« Répondre à tous » n’ouvre pas la bonne rédaction')
        s.propre('Répondre à tous depuis le menu')
        # brouillon (« Modifier » en plus) puis message envoyé (« Relancer… » dans « Plus ») : toujours une ligne à 1366 × 768
        p.set_viewport_size({'width': 1366, 'height': 768})
        for role, cle in (('drafts', 'modifier'), ('sent', 'relancer')):
            s.aller('/courriels')
            _attendre_liste(p)
            with p.expect_response(lambda r: '/m5625/boite/liste' in r.url):
                p.locator('#bx5625-flist .bx5625-folder[data-role="%s"]' % role).click()
            _attendre_liste(p)
            _ouvrir(p, 0)
            m = p.evaluate(UNE_LIGNE, '#bx5625-panel .bx5628-bar')
            print('    P116q %s :' % role, json.dumps(m))
            verifier(len(m['hauts']) == 1 and not m['deborde'] and m['droite'] <= m['bord'] + 1, '%s : la barre du courriel ne tient pas sur une ligne %s' % (role, m))
            verifier(p.locator('#bx5625-panel .bx5628-bar [data-q116="%s"]' % cle).count() == 1, '%s : « %s » absent' % (role, cle))
        s.propre('barre d’un brouillon et d’un message envoyé')
    finally:
        _fin(banc)


# ------------------------------------------------------------------------------------------------ P116r : « Classer… »
def p116r_classer(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    serveur = _messagerie(banc)
    try:
        s.connecter()
        _mode_simple(p)   # 5.6.123 : détails techniques affichés par défaut ; ce parcours éprouve le mode simple
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.aller('/courriels')
        _attendre_liste(p)
        uid = _ouvrir(p, 2)
        classer = p.locator('#bx5625-panel [data-q116="classer"]')
        classer.click()
        dlg = p.locator('#bx5625-panel .q116-classer')
        verifier(dlg.is_visible() and classer.get_attribute('aria-expanded') == 'true', '« Classer… » ne s’ouvre pas')
        verifier(p.evaluate("document.activeElement.classList.contains('q116-classer-champ')"), 'le curseur n’est pas dans la recherche de « Classer… »')
        p.wait_for_selector('#bx5625-panel .q116-classer [data-matter="DOS-002"]', timeout=10000)
        verifier(dlg.locator('[data-dossier="Archives"]').count() == 1, 'dossier de la messagerie absent de « Classer… »')
        p.keyboard.type('archi')
        verifier(dlg.locator('.q116-cible').count() == 1 and dlg.locator('[data-dossier="Archives"]').is_visible(), 'la recherche ne filtre pas les dossiers')
        s.capture(sortie / 'P116r-classer.png')
        with p.expect_response(lambda r: '/m56106/boite/actions' in r.url and r.request.method == 'POST') as rep:
            p.keyboard.press('Enter')
        corps = rep.value.request.post_data_json
        verifier(corps.get('action') == 'move' and corps.get('cible') == 'Archives' and [x['uid'] for x in corps['items']] == [uid], 'déplacement inattendu : %s' % corps)
        p.wait_for_timeout(800)
        verifier(int(uid) not in serveur.boites['INBOX']['uids'] and len(serveur.boites['Archives']['uids']) == 1, 'le courriel n’a pas été déplacé dans Archives')
        verifier(not dlg.is_visible(), '« Classer… » reste ouvert après le déplacement')
        s.propre('Classer… vers un dossier de la messagerie')
        # dossier client : sous-dossier de messagerie créé au besoin
        _attendre_liste(p)
        uid = _ouvrir(p, 1)                            # (le premier, « Note interne fictive », sert plus bas)
        p.locator('#bx5625-panel [data-q116="classer"]').click()
        p.wait_for_selector('#bx5625-panel .q116-classer [data-matter="DOS-002"]', timeout=10000)
        p.keyboard.type('martin')
        dlg.locator('[data-matter="DOS-002"]').click()
        verifier(dlg.locator('.q116-choix').is_visible() and 'MARTIN' in dlg.locator('.q116-choix').inner_text(), 'choix du dossier client non affiché')
        with p.expect_response(lambda r: '/m56106/boite/actions' in r.url and r.request.method == 'POST') as rep:
            dlg.locator('[data-q116="sous-dossier"]').click()
        corps = rep.value.request.post_data_json
        verifier(corps.get('action') == 'sous_dossier' and corps.get('matter') == 'DOS-002', 'sous-dossier : demande inattendue %s' % corps)
        p.wait_for_timeout(1000)
        sous = [n for n in serveur.boites if n.startswith('Dossiers clients/') and 'DOS-002' in n]
        verifier(sous and len(serveur.boites[sous[0]]['uids']) == 1, 'sous-dossier du dossier client non créé ou vide : %s' % sous)
        s.propre('Classer… vers le sous-dossier du dossier client')
        # Échap referme et rend le focus ; clic ailleurs referme
        _attendre_liste(p)
        _ouvrir(p, 0)
        p.locator('#bx5625-panel [data-q116="classer"]').click()
        p.keyboard.press('Escape')
        verifier(not dlg.is_visible() and p.evaluate("document.activeElement.getAttribute('data-q116')") == 'classer', 'Échap ne referme pas « Classer… » sur son bouton')
        # courriel sans dossier reconnu, ignoré par l'agent : un seul bouton « Classer dans un dossier »
        temoin = p.evaluate("() => { const m = Object.values(window.axh5625Liste.etat.lignes).find(x => x.subject === 'Note interne fictive'); return m ? [m.uid, m.key] : null; }")
        verifier(temoin, 'courriel témoin absent de la liste')
        from agent.state import State
        State(banc.config['state_dir']).set(temoin[1], '<l116-t@example.test>', 't-t', 'ignored', 'essai')
        s.aller('/courriels')
        _attendre_liste(p)
        _ouvrir(p, uid=str(temoin[0]))
        p.wait_for_selector('#bx5625-panel .q116-classer-tete', timeout=10000)
        tete = p.locator('#bx5625-panel .lx56106-tete')
        texte = tete.inner_text()
        verifier('Ignoré' not in texte and 'à choisir' not in texte, 'en-tête du lecteur : « Ignoré » ou « à choisir » encore affiché : %r' % texte)
        p.locator('#bx5625-panel .q116-classer-tete').click()
        verifier(dlg.is_visible(), '« Classer dans un dossier » (en-tête) n’ouvre pas le panneau')
        s.capture(sortie / 'P116r-classer-tete.png')
        p.keyboard.press('Escape')
        s.propre('Classer dans un dossier (en-tête)')
    finally:
        _fin(banc)


# ------------------------------------------------------------------------------------------------ P116s : liste et sa barre
def p116s_liste(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    _messagerie(banc)
    try:
        s.connecter()
        _mode_simple(p)   # 5.6.123 : détails techniques affichés par défaut ; ce parcours éprouve le mode simple
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.aller('/courriels')
        _attendre_liste(p)
        poses = _etats(banc, p, ['ignored', 'review', 'ignored', 'drafted', 'error', 'ignored', 'observed'])
        s.aller('/courriels')
        _attendre_liste(p)
        p.wait_for_timeout(300)
        etats = p.evaluate("""() => Array.from(document.querySelectorAll('#bx5625-rows .ax-row[data-uid]')).slice(0, 7).map(r => {
          const e = r.querySelector('.bx56106-etat'); return [r.getAttribute('data-uid'), e ? (e.getClientRects().length ? e.textContent : '') : null]; })""")
        print('    P116s états :', etats, poses)
        vus = dict(etats)
        attendus = {'review': 'À examiner', 'drafted': 'Brouillon prêt', 'error': 'Attention', 'ignored': '', 'observed': ''}
        for uid, statut in poses.items():
            verifier(vus.get(uid) == attendus[statut], 'état « %s » : %r affiché au lieu de %r' % (statut, vus.get(uid), attendus[statut]))
        verifier('Ignoré' not in p.locator('#bx5625-rows').inner_text(), '« Ignoré » encore visible dans la liste')
        # barre de la liste : Nouveau, recherche, Filtrer ▾ ; ancien bouton « Tout cocher » et « Traiter (IA) » absents sans sélection
        tete = p.locator('#bx5625 .bx5625-head')
        verifier(tete.bounding_box()['height'] <= 44, 'barre de la liste sur plusieurs lignes (%d px)' % tete.bounding_box()['height'])
        verifier(p.locator('.bx5628-new').is_visible() and p.locator('.bx5625-search input[name=q]').is_visible(), '« Nouveau » ou la recherche absents')
        verifier(not p.locator('.c5670-traiter').is_visible() and not p.locator('.c5670-all').is_visible(), '« Traiter (IA) » ou « Tout cocher » visibles sans sélection')
        verifier(p.evaluate("() => { const b = document.querySelector('#bx5625 .bx5625-search button[type=submit]'); return !b || b.getBoundingClientRect().width <= 1; }"),
                 '« Rechercher » encore affiché')
        verifier(not p.locator('#bx5625 .bx5625-head .e106-ouvrir').count(), '« Envois programmés » encore dans la barre de la liste')
        s.capture(sortie / 'P116s-liste.png')
        # case « tout cocher » en tête de liste
        tout = p.locator('#bx5625 .bx5625-head #q116-tout')
        verifier(tout.is_visible(), 'case « tout cocher » absente en tête de liste')
        case1 = p.locator('#bx5625-rows .c5670-pick input').first.bounding_box()
        bt = tout.bounding_box()
        verifier(bt['y'] < case1['y'] and abs(bt['x'] - case1['x']) <= 4, 'case « tout cocher » pas au-dessus de la colonne des cases : %s / %s' % (bt, case1))
        tout.check()
        n = p.locator('#bx5625-rows .c5670-pick input').count()
        verifier(p.locator('#bx5625-rows .c5670-pick input:checked').count() == n, '« tout cocher » ne coche pas toutes les lignes')
        # 5.6.117 (lot G) : « Traiter (IA) » devient « Répondre par IA », toujours visible dans la barre (grisé sans sélection)
        verifier(p.locator('#bx56106-actions').is_visible() and p.locator('[data-g117="repondre"]').get_attribute('aria-disabled') == 'false',
                 'actions groupées ou « Répondre par IA » absents avec la sélection')
        p.locator('#bx5625-rows .c5670-pick input').first.uncheck()
        verifier(tout.evaluate('c => c.indeterminate && !c.checked'), 'case « tout cocher » : état partiel non montré')
        tout.check()
        tout.uncheck()
        verifier(p.locator('#bx5625-rows .c5670-pick input:checked').count() == 0 and p.locator('[data-g117="repondre"]').get_attribute('aria-disabled') == 'true',
                 '« tout décocher » sans effet')
        # « Filtrer ▾ » : Dans, trier, filtrer
        filtrer = p.locator('#bx5625 [data-q116="filtrer"]')
        filtrer.click()
        corps = p.locator('#bx5625 .q116-filtrer-corps')
        verifier(corps.is_visible(), '« Filtrer ▾ » ne s’ouvre pas')
        for sel, quoi in (('input[name=dans][value=corps]', 'Rechercher dans'), ('select.bx56106-tri', 'Trier'), ('input[name=non_lus]', 'Non lus'), ('input[name=du]', 'Période')):
            verifier(corps.locator(sel).is_visible(), '« Filtrer ▾ » : %s absent' % quoi)
        corps.locator('input[name=non_lus]').check()
        with p.expect_response(lambda r: '/m5625/boite/liste' in r.url and 'non_lus=1' in r.url):
            corps.locator('button[type=submit]').click()
        verifier(not corps.is_visible(), '« Filtrer ▾ » reste ouvert après « Appliquer »')
        verifier('bx56106-actif' in (filtrer.get_attribute('class') or ''), '« Filtrer ▾ » ne montre pas le filtre actif')
        filtrer.click()
        p.keyboard.press('Escape')
        verifier(not corps.is_visible(), 'Échap ne referme pas « Filtrer ▾ »')
        filtrer.click()
        with p.expect_response(lambda r: '/m5625/boite/liste' in r.url and 'non_lus' not in r.url):
            corps.locator('button[type=reset]').click()
        p.keyboard.press('Escape')
        # recherche : Entrée
        _attendre_liste(p)
        with p.expect_response(lambda r: '/m5625/boite/liste' in r.url and 'q=Note' in r.url):
            p.locator('.bx5625-search input[name=q]').fill('Note')
            p.locator('.bx5625-search input[name=q]').press('Enter')
        s.propre('barre de la liste')
        # « Envois programmés » sous « Envoyés »
        env = p.locator('#bx5625-flist .q116-envois')
        verifier(env.is_visible(), '« Envois programmés » absent de la colonne des dossiers')
        verifier(env.evaluate("b => { const v = b.previousElementSibling; return !!v && v.getAttribute('data-role') === 'sent'; }"), '« Envois programmés » n’est pas sous « Envoyés »')
        with p.expect_response(lambda r: '/m56106/envoi/liste' in r.url):
            env.click()
        p.wait_for_selector('#e106-liste:not([hidden]) .p108-commandes', timeout=10000)
        env.click()
        s.propre('Envois programmés dans la colonne des dossiers')
        # avec « Afficher les détails techniques » : les états techniques reviennent
        p.evaluate("() => document.body.setAttribute('data-details-techniques', '')")
        p.locator('.bx5625-search input[name=q]').fill('')
        with p.expect_response(lambda r: '/m5625/boite/liste' in r.url):
            p.locator('.bx5625-search input[name=q]').press('Enter')
        _attendre_liste(p)
        p.wait_for_timeout(300)
        verifier(p.locator('#bx5625-rows .bx56106-etat[data-q116="technique"]').first.is_visible(), 'détails techniques : état « Ignoré » non affiché')
        s.propre('détails techniques')
    finally:
        _fin(banc)


# ------------------------------------------------------------------------------------------------ P116t : colonne des dossiers
def p116t_colonne(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    _messagerie(banc)
    try:
        s.connecter()
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.aller('/courriels')
        _attendre_liste(p)
        p.evaluate("() => { try { localStorage.removeItem('axh-q116-dossiers'); } catch (e) {} }")
        nav = p.locator('#bx5625 .bx5625-folders')
        avant = nav.bounding_box()['width']
        long_ = p.locator('#bx5625-flist .bx5625-folder[data-dossier="%s"]' % LONG)
        verifier(long_.count() == 1, 'dossier client au nom long absent')
        verifier(long_.get_attribute('title') == LONG.replace('/', ' › '), 'infobulle sans le nom entier : %r' % long_.get_attribute('title'))
        tronque = long_.evaluate("b => { const s = b.querySelector('span:last-child'); return s.scrollWidth > s.clientWidth; }")
        poignee = p.locator('#bx5625 .q116-poignee')
        verifier(poignee.is_visible() and poignee.get_attribute('role') == 'separator', 'poignée de la colonne des dossiers absente')
        b = poignee.bounding_box()
        p.mouse.move(b['x'] + b['width'] / 2, b['y'] + 200)
        p.mouse.down()
        p.mouse.move(b['x'] + b['width'] / 2 + 180, b['y'] + 200, steps=8)
        p.mouse.up()
        p.wait_for_timeout(200)
        apres = nav.bounding_box()['width']
        print('    P116t largeur : %d → %d (nom tronqué avant : %s)' % (avant, apres, tronque))
        verifier(abs(apres - avant - 180) <= 6, 'la colonne ne suit pas la souris : %d → %d' % (avant, apres))
        verifier(p.evaluate(SANS_DEFILEMENT_H), 'défilement horizontal après l’élargissement')
        verifier(not long_.evaluate("b => { const s = b.querySelector('span:last-child'); return s.scrollWidth > s.clientWidth; }"), 'nom du dossier client encore tronqué après l’élargissement')
        s.capture(sortie / 'P116t-colonne.png')
        s.aller('/courriels')
        _attendre_liste(p)
        verifier(abs(nav.bounding_box()['width'] - apres) <= 2, 'largeur de la colonne non gardée après rechargement')
        poignee.focus()
        p.keyboard.press('ArrowLeft')
        verifier(abs(nav.bounding_box()['width'] - (apres - 16)) <= 2, 'flèche gauche sans effet sur la colonne')
        poignee.dblclick()
        verifier(abs(nav.bounding_box()['width'] - avant) <= 2, 'double-clic : largeur d’origine non rendue')
        verifier(p.evaluate("() => { try { return localStorage.getItem('axh-q116-dossiers'); } catch (e) { return 'x'; } }") is None, 'largeur encore mémorisée après le double-clic')
        s.propre('colonne des dossiers redimensionnable')
        # stockage du navigateur bloqué : la page fonctionne, sans erreur
        p.add_init_script("Object.defineProperty(window, 'localStorage', { configurable: true, get: function () { throw new Error('stockage bloqué (essai)'); } });")
        s.aller('/courriels')
        _attendre_liste(p)
        b = poignee.bounding_box()
        p.mouse.move(b['x'] + b['width'] / 2, b['y'] + 200)
        p.mouse.down()
        p.mouse.move(b['x'] + b['width'] / 2 + 60, b['y'] + 200, steps=4)
        p.mouse.up()
        verifier(nav.bounding_box()['width'] > avant + 40, 'stockage bloqué : la colonne ne s’élargit plus')
        s.propre('stockage du navigateur bloqué')
    finally:
        _fin(banc)


# ------------------------------------------------------------------------------------------------ P116u : erreurs en clair
def p116u_erreurs(banc, s):
    p = s.page
    _messagerie(banc)
    try:
        s.connecter()
        _mode_simple(p)   # 5.6.123 : détails techniques affichés par défaut ; ce parcours éprouve le mode simple
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.aller('/courriels')
        _attendre_liste(p)
        code = 'erreur_interne_simulee'
        p.route('**/api440/m5625/boite/courriel?*', lambda route: route.fulfill(status=200, content_type='application/json', body=json.dumps({'error': code})))
        p.locator('#bx5625-rows .ax-row[data-uid]').nth(3).click()
        p.wait_for_selector('#bx5625-panel .ax-alert', timeout=10000)
        p.wait_for_timeout(200)
        texte = p.locator('#bx5625-panel').inner_text()
        verifier(REPLI in texte and code not in texte, 'lecture : code affiché au lieu du message : %r' % texte[:300])
        p.unroute('**/api440/m5625/boite/courriel?*')
        # action refusée sans message : notification en clair
        _ouvrir(p, 4)
        p.route('**/api440/m5628/action', lambda route: route.fulfill(status=200, content_type='application/json', body=json.dumps({'error': 'conflit_simule'})))
        with p.expect_response(lambda r: '/m5628/action' in r.url):
            p.locator('#bx5625-panel [data-q116="archiver"]').click()
        p.wait_for_timeout(300)
        notes = p.locator('#ax-toast').inner_text()
        verifier(REPLI in notes and 'conflit_simule' not in notes, 'action : code affiché au lieu du message : %r' % notes)
        p.unroute('**/api440/m5628/action')
        # message du serveur présent : gardé tel quel
        p.route('**/api440/m56106/boite/actions', lambda route: route.fulfill(status=200, content_type='application/json',
                                                                              body=json.dumps({'error': 'boite_reindexee', 'message': 'La boîte a changé : rechargez la liste.'})))
        p.locator('#bx5625-panel [data-q116="classer"]').click()
        p.wait_for_selector('#bx5625-panel .q116-classer [data-dossier="Archives"]', timeout=10000)
        with p.expect_response(lambda r: '/m56106/boite/actions' in r.url):
            p.locator('#bx5625-panel .q116-classer [data-dossier="Archives"]').click()
        p.wait_for_timeout(300)
        verifier('La boîte a changé : rechargez la liste.' in p.locator('#ax-toast').inner_text(), 'message clair du serveur remplacé')
        p.unroute('**/api440/m56106/boite/actions')
        s.propre('erreurs en clair')
    finally:
        _fin(banc)


PARCOURS = (('P116q', 'Courriels : barre du courriel sur une ligne à 1366 × 768, menus « Répondre ▾ » et « Plus ▾ » au clavier', p116q_barre),
            ('P116r', 'Courriels : « Classer… » (dossier de la messagerie, sous-dossier du dossier client), « Classer dans un dossier »', p116r_classer),
            ('P116s', 'Courriels : liste sans « Ignoré », tout cocher, Traiter (IA) avec sélection, Filtrer, Envois programmés', p116s_liste),
            ('P116t', 'Courriels : colonne des dossiers redimensionnable et mémorisée, infobulle, stockage bloqué', p116t_colonne),
            ('P116u', 'Courriels : erreurs du serveur en clair, jamais par leur code', p116u_erreurs))


def main(argv=None):
    """Lancement seul (sans inscription dans ``PARCOURS`` du banc)."""
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p116l3'))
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
