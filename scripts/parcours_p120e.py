"""5.6.120 (lot EC) : parcours P120e du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Espace client, de bout en bout :
1. cabinet (administrateur, 1920 × 1080) : espace activé, contrat fictif DOS-001 relu et validé ; fiche du dossier, onglet Correspondances,
   bloc « Espace client » : « Inviter le client » (contact DURAND du dossier, rubriques), courriel d'invitation relu, « afficher le lien à
   transmettre » (aucun courriel : lien rendu une seule fois), « Publier une version » (version exacte) ;
2. client (autre contexte du navigateur, 390 × 844) : lien d'activation, mot de passe, double authentification OBLIGATOIRE (QR code dans la
   page, premier code), codes de secours, Accueil (quatre réponses), Documents, version publiée téléchargée = empreinte publiée ;
   fichier piégé (exécutable nommé .pdf) refusé avec un message lisible ; mode sombre ; 1920 px ;
3. cloisonnement : le cookie du client n'ouvre aucune page ni API du cabinet ; l'accès d'une autre personne (MARTIN, DOS-002) donne la page
   neutre ; « Voir comme ce client » dans la fiche ; révocation : la page suivante du client est la page neutre.
Aucun défilement horizontal (390 et 1920 px), aucune erreur JavaScript ni requête hors du banc ; résolution de nom hors du banc refusée.
"""
import hashlib
from pathlib import Path
import re
import socket

import parcours_p109h as H

CLIENT = 'durand@example.test'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def p120e_espace_client(banc, s):
    from agent import espace_client56120 as E, livrables5689 as liv, totp5688 as T
    nav = H._nav()
    p = s.page
    sortie = Path(banc.sortie)
    resoudre = socket.getaddrinfo
    hors_banc = []

    def local_seulement(hote, *a, **k):
        if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
            hors_banc.append(str(hote))
            raise OSError('connexion hors banc refusée')
        return resoudre(hote, *a, **k)
    socket.getaddrinfo = local_seulement
    contexte = None
    try:
        with banc.desk() as d:
            E.ensure_schema(d)
            d.setting(E.REGLAGE, {'actif': True})
        doc = banc.semer_livrable()
        with banc.desk() as d:
            row = liv.charger(d, doc['document_id'])
            liv.relire(d, doc['document_id'], row['version_id'], 'valide', banc.ident, 'administrateur')
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. cabinet : inviter, relire, lien rendu une fois, publier
        s.aller('/dossier?id=DOS-001&vue=echanges')
        section = p.locator('section.ec120-section')
        verifier(section.count() == 1, 'bloc « Espace client » absent de la fiche du dossier')
        section.locator('details.ec120-panneau > summary', has_text='Inviter le client').click()
        form = section.locator('form[data-api$="/inviter"]')
        form.locator('select[name=courriel]').select_option(CLIENT)
        nav.envoyer(p, '/inviter', lambda: form.locator('button[type=submit]').click(), 'la préparation de l’invitation')
        section = p.locator('section.ec120-section')
        relire = section.locator('form[data-api*="/envoyer"]')
        verifier(relire.count() == 1, 'courriel d’invitation à relire absent')
        verifier('{lien}' in relire.locator('textarea[name=corps]').input_value(), 'le courriel ne réserve pas la place du lien')
        relire.locator('input[name=canal_lien]').check()
        p.once('dialog', lambda dialog: dialog.accept())
        with p.expect_response(lambda r: '/envoyer' in r.url and r.request.method == 'POST') as rep:
            relire.locator('button[type=submit]').click()
        verifier(rep.value.ok, 'envoi de l’invitation refusé (HTTP %d)' % rep.value.status)
        champ = p.locator('input[aria-label="Lien d’activation"]')
        champ.wait_for(timeout=10000 * nav._facteur_delai())
        lien = champ.input_value()
        verifier('/espace-client/activer?j=' in lien and lien.startswith(banc.origine), 'lien d’activation inattendu')
        section.screenshot(path=str(sortie / 'P120e-invitation-1920.png'))
        s.aller('/dossier?id=DOS-001&vue=echanges')
        section = p.locator('section.ec120-section')
        section.locator('details.ec120-panneau > summary', has_text='Publier une version').first.click()
        pub = section.locator('form[data-api$="/publier"]').first
        options = pub.locator('select[name=version_choisie] option')
        verifier(options.count() >= 1 and options.first.get_attribute('value'), 'aucune version approuvée proposée')
        nav.envoyer(p, '/publier', lambda: pub.locator('button[type=submit]').click(), 'la publication')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (fiche, 1920 × 1080)')
        s.propre('P120e : fiche du dossier')

        # ------------------------------------------------------------------ 2. client : activation, double authentification, espace
        contexte = s.context.browser.new_context(viewport={'width': 390, 'height': 844}, locale='fr-FR', accept_downloads=True)
        erreurs, sorties = [], []
        hote = banc.origine.split('//', 1)[1]
        contexte.on('request', lambda r: sorties.append(r.url) if not r.url.startswith(('data:', 'blob:')) and r.url.split('//', 1)[-1].split('/', 1)[0] != hote else None)
        c = contexte.new_page()
        c.on('pageerror', lambda ex: erreurs.append(str(ex)[:200]))
        c.on('console', lambda m: erreurs.append(m.text[:200]) if m.type == 'error' else None)
        c.goto(lien)
        c.fill('#ec120-p1', 'Valbrune-fictif-2026-cle')
        c.fill('#ec120-p2', 'Valbrune-fictif-2026-cle')
        with c.expect_navigation():
            c.click('form.ec120-form button[type=submit]')
        verifier('/espace-client/activation' in c.url, 'la double authentification n’est pas demandée après le mot de passe : %s' % c.url)
        verifier(c.locator('.ec120-qr svg').count() == 1, 'QR code absent')
        verifier(not any(x['name'] == E.COOKIE for x in contexte.cookies()), 'session ouverte avant le code')
        with banc.desk() as d:
            personne = d.db.execute('SELECT id FROM ec_personnes56120 WHERE courriel=?', (CLIENT,)).fetchone()['id']
        db = E.comptes(banc.config['state_dir'])
        try:
            code = T.totp(T.key_of(T._read_secret(db, E.proprietaire(personne))))
        finally:
            db.close()
        c.fill('#ec120-code', code)
        c.click('form.ec120-form button[type=submit]')
        c.wait_for_selector('.ec120-codes li')
        verifier(c.locator('.ec120-codes li').count() == 10, 'codes de secours absents')
        cookie = next((x for x in contexte.cookies() if x['name'] == E.COOKIE), None)
        verifier(cookie and cookie['httpOnly'] and cookie['path'].endswith('/espace-client') and cookie['sameSite'] == 'Strict', 'cookie du client mal borné : %s' % cookie)
        with c.expect_navigation():
            c.click('a.ec120-btn.ec120-principal')
        verifier('/accueil' in c.url, 'l’espace ne s’ouvre pas sur l’Accueil : %s' % c.url)
        texte = c.inner_text('main')
        for titre in ('Où en est mon dossier', 'Ce que je dois faire', 'La prochaine étape côté cabinet', 'Nouveau depuis ma dernière visite'):
            verifier(titre in texte, '« %s » absent de l’Accueil' % titre)
        verifier(c.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Accueil, 390 px)')
        c.screenshot(path=str(sortie / 'P120e-accueil-390.png'), full_page=True)
        acces = re.search(r'/a/([A-Za-z0-9_-]+)/accueil', c.url).group(1)
        c.goto(banc.url + '/espace-client/a/%s/documents' % acces)
        lien_doc = c.locator('.ec120-doc a').first
        verifier(lien_doc.count() == 1, 'document publié absent de Documents')
        with c.expect_navigation():
            lien_doc.click()
        reponse = c.request.get(banc.url + '/espace-client/a/%s/doc/%s/fichier?mode=telecharger' % (acces, c.url.rsplit('/', 1)[1]))
        verifier(reponse.ok and hashlib.sha256(reponse.body()).hexdigest() == doc['sha256'], 'la version téléchargée n’est pas la version publiée')
        verifier(c.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (document, 390 px)')
        c.screenshot(path=str(sortie / 'P120e-document-390.png'), full_page=True)
        # fichier piégé : exécutable nommé .pdf
        c.goto(banc.url + '/espace-client/a/%s/documents' % acces)
        c.set_input_files('#ec120-libre', files=[{'name': 'facture.pdf', 'mimeType': 'application/pdf', 'buffer': b'MZ\x90\x00 executable fictif'}])
        with c.expect_navigation():
            c.locator('#ec120-libre').locator('xpath=ancestor::form').locator('button[type=submit]').click()
        verifier('Type de fichier refusé' in c.inner_text('main'), 'fichier piégé : refus non affiché')
        with banc.desk() as d:
            verifier(d.db.execute('SELECT COUNT(*) FROM partages_client_quarantaine56109').fetchone()[0] == 0, 'fichier piégé gardé en quarantaine')
        c.emulate_media(color_scheme='dark')
        c.goto(banc.url + '/espace-client/a/%s/accueil' % acces)
        fond = c.evaluate("getComputedStyle(document.body).backgroundColor")
        verifier(fond.replace(' ', '') in ('rgb(18,22,27)',), 'mode sombre non appliqué : %s' % fond)
        c.screenshot(path=str(sortie / 'P120e-accueil-sombre-390.png'), full_page=True)
        c.emulate_media(color_scheme='light')
        c.set_viewport_size({'width': 1920, 'height': 1080})
        c.goto(banc.url + '/espace-client/a/%s/documents' % acces)
        verifier(c.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Documents, 1920 px)')
        c.screenshot(path=str(sortie / 'P120e-documents-1920.png'), full_page=True)

        # ------------------------------------------------------------------ 3. cloisonnement, aperçu, révocation
        r = c.request.get(banc.url + '/aujourdhui', max_redirects=0)
        verifier(r.status == 303 and '/connexion' in (r.headers.get('location') or ''), 'le cookie du client ouvre une page du cabinet (HTTP %d)' % r.status)
        r = c.request.get(banc.url + '/api440/m56120/espace/dossier/DOS-001', max_redirects=0)
        verifier(r.status == 401, 'le cookie du client ouvre une API du cabinet (HTTP %d)' % r.status)
        neutre = c.request.get(banc.url + '/espace-client/a/ecacc-000000000000000000000000/accueil').text()
        with banc.desk() as d:
            autre = E.inviter(d, (banc.ident, 'administrateur'), 'DOS-002', {'courriel': 'martin@example.test', 'rubriques': {'accueil': True}}, 'cle-banc-p120e-0001')
        r = c.request.get(banc.url + '/espace-client/a/%s/accueil' % autre['acces_id'])
        verifier(r.status == 404 and r.text() == neutre, 'l’accès d’une autre personne n’est pas refusé comme un accès inexistant')
        s.aller('/dossier?id=DOS-001&vue=echanges')
        p.locator('details.ec120-voir > summary').first.click()
        apercu = p.locator('details.ec120-voir .ec120-apercu').first
        verifier('Où en est mon dossier' in apercu.inner_text() and apercu.locator('form').count() == 0, 'aperçu « Voir comme ce client » incomplet')
        apercu.screenshot(path=str(sortie / 'P120e-voir-comme-1920.png'))
        with banc.desk() as d:
            row = d.db.execute('SELECT version FROM ec_acces56120 WHERE id=?', (acces,)).fetchone()
            E.revoquer_acces(d, (banc.ident, 'administrateur'), acces, {'version': row['version'], 'motif': 'Essai du banc'})
        verifier(not erreurs, 'erreurs dans l’espace client : %s' % erreurs[:3])
        reponse = c.goto(banc.url + '/espace-client/a/%s/accueil' % acces)     # page neutre attendue (404) : seule erreur de console admise
        verifier(reponse.status == 404 and 'Page introuvable' in c.inner_text('main'), 'accès révoqué encore ouvert')
        verifier(all('404' in x for x in erreurs), 'erreurs dans l’espace client : %s' % erreurs[:3])
        verifier(not sorties, 'requêtes hors du banc depuis l’espace client : %s' % sorties[:3])
        verifier(not hors_banc, 'le serveur a tenté de joindre : %s' % sorted(set(hors_banc)))
        s.propre('P120e : espace client')
    finally:
        socket.getaddrinfo = resoudre
        if contexte is not None:
            contexte.close()
        with banc.desk() as d:
            d.setting(E.REGLAGE, {})


PARCOURS = (('P120e', 'Espace client : invitation relue et lien rendu une fois, publication d’une version exacte, activation avec double authentification '
             'obligatoire, Accueil et Documents (390 et 1920 px, sombre), fichier piégé refusé, cloisonnement du cookie, accès d’autrui neutre, '
             '« Voir comme ce client », révocation', p120e_espace_client),)
