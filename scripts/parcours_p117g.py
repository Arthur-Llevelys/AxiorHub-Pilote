"""5.6.117 (lot G) : parcours P117ga à P117gc du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau ;
fausse messagerie IMAP dans le processus du banc, ``tests/faux_imap56106.py``, préparée comme pour P106l ; faux modèle du banc).

- P117ga (G1) : barre de la liste à 1366 × 768 et 1920 × 950 — « Résumer », « Répondre par IA », « Classer automatiquement » toujours
  visibles, grisés sans sélection (atteignables au clavier : Entrée dit quoi faire), avec le nombre de courriels cochés ; « Traiter (IA) »
  remplacé ; barre de la liste sur une ligne, aucun défilement horizontal ; thème sombre ; 390 px : les trois commandes dans « Plus »,
  « Classer automatiquement » ouvre son volet dans l'onglet Lecteur, sans défilement horizontal.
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
    _messagerie(banc)
    try:
        s.connecter()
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
