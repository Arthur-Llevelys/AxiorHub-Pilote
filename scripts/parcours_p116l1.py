"""5.6.116 (lot L1) : parcours P116a à P116c du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Fausse messagerie IMAP du banc (``tests/faux_imap56106.py``, préparée comme pour P106l), avec BODYSTRUCTURE et lecture par sections :
- P116a — courriel de plus de 25 Mo avec un PDF scanné : il s'ouvre (texte affiché, plus de « message trop volumineux »), la pièce est listée
  avec son nom et sa taille, « Courriel volumineux » est signalé, le PDF se télécharge seul (une lecture IMAP de cette seule partie) ;
- P116b — lettre d'information faite d'une seule image collée par ``font-size:0`` : plus de cadre vide ; « Ce courriel est composé
  d'images », emplacement « Image bloquée — Afficher les images », puis l'image affichée après « Afficher » ; pas de « Texte masqué » ;
- P116c — courriel disparu entre la liste et l'ouverture : message français avec son issue, aucun code interne à l'écran.
"""
from email import policy
from email.message import EmailMessage
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
PNG = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8'
       b'\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82')
CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _entete(m, objet, mid):
    m['From'] = 'Durand <durand@example.test>'
    m['To'] = 'cabinet@example.test'
    m['Subject'] = objet
    m['Message-ID'] = mid
    m['Date'] = 'Mon, 30 Nov 2026 09:00:00 +0100'
    return m


def gros_courriel():
    m = _entete(EmailMessage(), 'Pièces scannées DOS-001 (25 Mo)', '<p116a@example.test>')
    m.set_content('Bonjour Maître, voici les pièces scannées du dossier DOS-001. Cordialement, DURAND.')
    m.add_alternative('<p>Bonjour Maître, voici les <b>pièces scannées</b> du dossier DOS-001.</p>', subtype='html')
    corps = b'%PDF-1.4\n' + (b'0123456789abcdef' * 1_200_000) + b'\n%%EOF'          # 19 Mo, 26 Mo une fois encodé
    m.add_attachment(corps, maintype='application', subtype='pdf', filename='scan-DOS-001.pdf')
    return m.as_bytes(policy=policy.SMTP), len(corps)


def lettre_image():
    m = _entete(EmailMessage(), 'Lettre d’information KERVILAC', '<p116b@example.test>')
    m.set_content('<html><body><table><tr><td style="font-size:0;line-height:0"><img src="https://media.example.test/kervilac.png" width="1" '
                  'height="1"></td></tr></table></body></html>', subtype='html')
    return m.as_bytes(policy=policy.SMTP)


def _cadre(p):
    return next((f for f in p.frames if '/m56106/lecteur/corps' in f.url), None)


def _preparer(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    from parcours_p106l import preparer_messagerie
    serveur = preparer_messagerie(banc, n=4)
    s.connecter()
    s.page.set_viewport_size({'width': 1366, 'height': 900})
    return serveur


def _ouvrir(p, uid):
    from parcours_p106l import attendre_liste
    attendre_liste(p)
    p.locator('#bx5625-rows .ax-row[data-uid="%s"]' % uid).click()
    p.wait_for_selector('#bx5625-panel .lx56106', timeout=20000)
    p.wait_for_timeout(1200)


def p116a_gros_courriel(banc, s):
    from parcours_p106l import restaurer_messagerie
    serveur = _preparer(banc, s)
    try:
        brut, taille_pdf = gros_courriel()
        verifier(len(brut) > 25_000_000, 'le courriel d’essai fait moins de 25 Mo')
        uid = serveur.ajouter('INBOX', brut, set())
        p = s.page
        s.aller('/courriels')
        _ouvrir(p, uid)
        panneau = p.locator('#bx5625-panel').inner_text()
        verifier('trop volumineux' not in panneau and 'message_trop_volumineux' not in panneau, 'le gros courriel est encore refusé')
        p.wait_for_selector('#bx5625-panel .lx56106-piece:has-text("scan-DOS-001.pdf")', timeout=20000)
        piece = p.locator('#bx5625-panel .lx56106-piece:has-text("scan-DOS-001.pdf")')
        verifier('Mo' in piece.inner_text(), 'taille de la pièce absente : %s' % piece.inner_text())
        # 5.6.122 (essais 1 et 4) : la pièce s'affiche dès la liste, le bandeau arrive avec la réponse du serveur (« courriel ») : on l'attend
        try:
            p.wait_for_selector('#bx5625-panel .lx56106-bandeau:has-text("Courriel volumineux")', timeout=20000)
        except Exception:   # noqa: BLE001
            pass
        verifier(p.locator('#bx5625-panel .lx56106-bandeau:has-text("Courriel volumineux")').count() == 1, '« Courriel volumineux » non signalé')
        texte = ''
        for _ in range(60):                                                  # le faux serveur relit 26 Mo à chaque commande : cadre lent
            f = _cadre(p)
            try:
                texte = (f.content() if f is not None else '') + p.locator('#bx5625-panel').inner_text()
            except Exception:   # noqa: BLE001 — cadre en cours de chargement
                texte = ''
            if 'pièces scannées' in texte:
                break
            p.wait_for_timeout(500)
        verifier('pièces scannées' in texte, 'texte du gros courriel non affiché')
        verifier('introuvable' not in texte and 'trop volumineux' not in texte, 'erreur dans le cadre du gros courriel')
        lu = [x for x in serveur.journal if x[0] == 'LU']
        verifier(lu and not any(' BODY[2]' in ' ' + x[2] for x in lu), 'le PDF a été lu à l’ouverture : %s' % lu[-1:])
        lien = piece.locator('a:has-text("Télécharger")')
        adresse = lien.get_attribute('href')
        verifier('partie=2' in adresse, 'adresse de téléchargement sans partie : %s' % adresse)
        taille = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); const b = await r.arrayBuffer(); return [r.status, b.byteLength]; }', adresse)
        verifier(taille == [200, taille_pdf], 'téléchargement du PDF : %s' % taille)
        lu = [x for x in serveur.journal if x[0] == 'LU']
        verifier(lu[-1][2] == 'BODY[2]', 'la pièce n’a pas été lue seule : %s' % (lu[-1:],))
        p.screenshot(path=str(Path(getattr(banc, 'sortie', '.') or '.') / 'P116a-gros-courriel.png'))
        s.propre('lecteur : gros courriel')
    finally:
        restaurer_messagerie(banc)


def p116b_lettre_image(banc, s):
    from parcours_p106l import restaurer_messagerie
    from agent import lecteur56106
    serveur = _preparer(banc, s)
    telecharger, demandes = lecteur56106._telecharger, []
    lecteur56106._telecharger = lambda url, delai=8: demandes.append(url) or PNG
    try:
        uid = serveur.ajouter('INBOX', lettre_image(), set())
        p = s.page
        s.aller('/courriels')
        _ouvrir(p, uid)
        verifier(p.locator('#bx5625-panel iframe.lx56106-cadre').count() == 1, 'lettre faite d’une image : cadre mis en forme absent')
        f = _cadre(p)
        verifier(f is not None, 'document du cadre non chargé')
        contenu = f.content()
        verifier('Ce courriel est composé d’images.' in contenu, 'repli « Ce courriel est composé d’images » absent')
        verifier(f.locator('.lx-image:has-text("Image bloquée")').count() == 1, 'emplacement « Image bloquée » absent')
        verifier(p.locator('#bx5625-panel .lx56106-alerte:has-text("Texte masqué")').count() == 0, '« Texte masqué retiré » pour une simple mise en page')
        p.screenshot(path=str(Path(getattr(banc, 'sortie', '.') or '.') / 'P116b-lettre-image.png'))
        with p.expect_response(lambda r: '/m56106/lecteur/corps' in r.url and 'images=1' in r.url):
            p.locator('#bx5625-panel .lx56106-bandeau button:has-text("Afficher")').click()
        p.wait_for_timeout(600)
        verifier(demandes == ['https://media.example.test/kervilac.png'], 'image demandée : %s' % demandes)
        verifier(_cadre(p).locator('img[src^="data:image/png"]').count() == 1, 'image non affichée après « Afficher »')
        s.propre('lecteur : lettre faite d’une image')
    finally:
        lecteur56106._telecharger = telecharger
        restaurer_messagerie(banc)


def p116c_erreur_claire(banc, s):
    import re
    from parcours_p106l import attendre_liste, restaurer_messagerie
    serveur = _preparer(banc, s)
    try:
        p = s.page
        s.aller('/courriels')
        attendre_liste(p)
        uid = p.locator('#bx5625-rows .ax-row[data-uid]').first.get_attribute('data-uid')
        del serveur.boites['INBOX']['uids'][int(uid)]                         # supprimé dans la messagerie entre la liste et l'ouverture
        p.locator('#bx5625-rows .ax-row[data-uid="%s"]' % uid).click()
        p.wait_for_timeout(2500)
        texte = p.locator('#bx5625-panel').inner_text()
        verifier('Actualisez la liste' in texte, 'message d’erreur sans issue : %s' % texte[:300])
        verifier(not re.search(CODE_BRUT, texte), 'code interne à l’écran : %s' % texte[:300])
        p.screenshot(path=str(Path(getattr(banc, 'sortie', '.') or '.') / 'P116c-courriel-disparu.png'))
        s.erreurs[:] = [x for x in s.erreurs if '404' not in x]               # 404 attendu : le courriel n'existe plus
        s.propre('lecteur : courriel disparu')
    finally:
        restaurer_messagerie(banc)


PARCOURS = (('P116a', 'Courriels : courriel de 25 Mo avec PDF ouvert, pièce listée et téléchargée seule', p116a_gros_courriel),
            ('P116b', 'Courriels : lettre d’information faite d’une image, repli, image bloquée puis affichée', p116b_lettre_image),
            ('P116c', 'Courriels : courriel disparu, message en français sans code interne', p116c_erreur_claire))
