"""5.6.117 (lot F, F4) : parcours P117sa à P117sc du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Documenso simulé dans le processus du serveur de test (``connexions5652.HTTP_FACTORY`` : création, distribution, état, téléchargement) :
- P117sa — Dossier › Travail de l'IA › « Signer électroniquement des PDF » : deux PDF cochés, « Signer… » ouvre la fenêtre ; Documenso proposé
  (une seule demande pour les deux PDF) ; adresse invalide refusée à l'écran ; deux signataires, ordre changé ; cadre de signature déplacé au
  clavier ; « Préparer le récapitulatif » (rien n'est transmis), « Valider et envoyer » refusé sans la case, puis accepté (un seul envoi) ;
  « Actualiser l'état » après la fin chez Documenso : « Signé », « … - signé.pdf » rangé à côté de l'original, original intact ;
- P117sb — Paramètres › Connexions (Signer et envoyer) : fiche Certificat24 et ses trois liens (portail, réglages de l'application dans
  Nextcloud, mot de passe d'application) construits sur l'adresse Nextcloud enregistrée ; fiche Documenso ; prestataire par défaut ; 390 px ;
- P117sc — même fenêtre ouverte par ``window.axiorhubSignature.ouvrir`` (contrat de l'explorateur) à 390 px : aucun défilement horizontal,
  boutons du pied visibles, Échap ferme ; thème sombre.
"""
import json
from pathlib import Path
import re

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'
JETON = 'jeton-documenso-banc'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def pdf_fictif(pages=2):
    import io
    try:
        from pypdf import PdfWriter
    except ImportError:
        from agent._vendor.pypdf import PdfWriter
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=595, height=842)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


class FauxDocumenso:
    """Documenso fictif (forme relevée dans la documentation publique le 2026-12-04) ; aucune sortie réseau."""

    def __init__(self):
        self.appels = []
        self.statut = 'PENDING'

    def __call__(self, origin):
        return self

    def request(self, method, url, data=None, headers=None, limit=0):
        from agent.erreurs5634 import http_error
        self.appels.append((method, url))
        if method == 'GET' and '/api/v2/envelope?' in url:
            return json.dumps({'data': [], 'count': 0}).encode()
        if method == 'POST' and url.endswith('/api/v2/envelope/create'):
            return json.dumps({'id': 'envelope_banc1'}).encode()
        if method == 'POST' and url.endswith('/api/v2/envelope/distribute'):
            return b'{}'
        if method == 'GET' and url.endswith('/api/v2/envelope/envelope_banc1'):
            return json.dumps({'status': self.statut, 'completedAt': '2026-12-04T10:00:00Z',
                               'recipients': [{'email': 'paul.martin@example.test', 'signingStatus': 'SIGNED' if self.statut == 'COMPLETED' else 'NOT_SIGNED'}],
                               'envelopeItems': [{'id': 'envelope_item_a', 'order': 1}, {'id': 'envelope_item_b', 'order': 2}]}).encode()
        if method == 'GET' and '/envelope/item/' in url and 'version=signed' in url:
            return b'%PDF-1.4 signe fictif ' + url.split('/item/')[1].split('/')[0].encode()
        raise http_error(404, method, url)

    def creations(self):
        return [u for m, u in self.appels if m == 'POST' and u.endswith('/envelope/create')]


def _preparer(banc):
    """Deux PDF dans le dossier DOS-001, inscrits au registre des documents ; connexion Documenso du cabinet testée (envoi activé)."""
    from datetime import datetime, timezone
    from agent import connexions5652 as cx, modele5651
    faux = FauxDocumenso()
    ancien = cx.HTTP_FACTORY
    cx.HTTP_FACTORY = faux
    m = _nav().MATTERS[0]
    dossier = '/Dossiers/%s - %s c. %s' % (m[0], m[1], m[2])
    contenus = {}
    for nom, pages in (('Convention DURAND.pdf', 2), ('Annexe tarifaire.pdf', 1)):
        brut = pdf_fictif(pages)
        (banc.cloud / dossier.lstrip('/') / nom).write_bytes(brut)
        contenus[nom] = brut
    maintenant = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with banc.desk() as d:
        modele5651.ensure_schema(d)
        for nom in contenus:
            d.db.execute('INSERT OR REPLACE INTO d51_documents(matter,path,name,nature,updated) VALUES(?,?,?,?,?)', (m[0], dossier + '/' + nom, nom, 'autre', maintenant))
        d.db.commit()
        view = cx.save(d, 'cabinet', 'administrateur', {'provider': 'documenso', 'adresse': 'https://signature.example.test', 'jeton': JETON,
                                                       'cap_signature_send_approved': True})
        verifier(cx.test(d, 'cabinet', 'administrateur', view['id'])['ok'], 'connexion Documenso simulée non testée')
    return faux, ancien, m[0], dossier, contenus


def _dialogue(p):
    p.wait_for_selector('dialog.v117s-dialogue[open] #v117s-prestataire', timeout=20000)
    return p.locator('dialog.v117s-dialogue[open]')


def _visible_dans_l_ecran(p, selecteur):
    return p.evaluate('''(s) => { const n = document.querySelector(s); if (!n) return false; const r = n.getBoundingClientRect();
        return r.width > 0 && r.top >= 0 && r.bottom <= window.innerHeight + 1 && r.left >= 0 && r.right <= window.innerWidth + 1; }''', selecteur)


def _ouvrir_depuis_travaux(p, s, mid):
    s.aller('/dossier?id=%s&vue=travail' % mid)
    p.locator('summary:has-text("signature et envois")').first.click()
    p.locator('summary:has-text("Signer électroniquement des PDF")').click()
    for case in p.locator('[data-v117s-fichier]').all():
        case.check()
    p.locator('[data-v117s-ouvrir]').click()
    return _dialogue(p)


def p117sa_signer(banc, s):
    from agent import connexions5652 as cx
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    faux, ancien, mid, dossier, contenus = _preparer(banc)
    try:
        p.set_viewport_size({'width': 1440, 'height': 950})
        s.connecter()
        boite = _ouvrir_depuis_travaux(p, s, mid)
        texte = boite.inner_text()
        for attendu in ('2 PDF sélectionnés', 'Convention DURAND.pdf', 'Annexe tarifaire.pdf', 'Une seule demande pour les 2 PDF', 'Faire signer', 'Je signe'):
            verifier(attendu in texte, 'fenêtre de signature : « %s » absent' % attendu)
        verifier(p.locator('#v117s-prestataire option[value="documenso"]').count() == 1, 'Documenso non proposé')
        # adresse invalide refusée, deux signataires, ordre changé
        def saisir(prenom, nom, courriel):
            champs = boite.locator('.v117s-ajout .v117s-grille input')
            champs.nth(0).fill(prenom)
            champs.nth(1).fill(nom)
            champs.nth(2).fill(courriel)
            boite.locator('.v117s-ajout button:has-text("Ajouter ce signataire")').click()
        saisir('Paul', 'MARTIN', 'pas-une-adresse')
        verifier('invalide' in p.locator('dialog[open] .v117s-statut').inner_text(), 'adresse invalide non refusée à l’écran')
        saisir('Paul', 'MARTIN', 'paul.martin@example.test')
        saisir('Anne', 'DURAND', 'anne.durand@example.test')
        verifier(p.locator('dialog[open] .v117s-liste li').count() == 2, 'deux signataires attendus')
        p.locator('dialog[open] .v117s-liste li').nth(1).locator('button:has-text("Monter")').click()
        verifier('DURAND' in p.locator('dialog[open] .v117s-liste li').nth(0).inner_text(), 'ordre des signataires non changé')
        # emplacement déplacé au clavier (dernière page par défaut)
        cadre = p.locator('dialog[open] .v117s-cadre-sig').first
        p.wait_for_selector('dialog[open] .v117s-cadre-sig', timeout=10000)
        avant = cadre.evaluate('n => parseFloat(n.style.left)')
        cadre.focus()
        for _ in range(5):
            p.keyboard.press('ArrowLeft')
        apres = p.locator('dialog[open] .v117s-cadre-sig').first.evaluate('n => parseFloat(n.style.left)')
        verifier(apres < avant - 3, 'le cadre de signature n’a pas bougé au clavier (%s → %s)' % (avant, apres))
        s.capture(sortie / 'P117sa-fenetre.png')
        # récapitulatif : rien n'est transmis
        with p.expect_response(lambda r: r.url.endswith('/m56117/signature/preparer') and r.request.method == 'POST') as rep:
            p.locator('dialog[open] button:has-text("Préparer le récapitulatif")').click()
        verifier(rep.value.ok, 'préparation refusée (HTTP %s) : %s' % (rep.value.status, rep.value.text()[:200]))
        p.wait_for_selector('dialog[open] h3:has-text("Récapitulatif à relire")', timeout=15000)
        recap = p.locator('dialog[open] .v117s-corps').inner_text()
        for attendu in ('Documenso', 'signature électronique simple', '1. Anne DURAND', '2. Paul MARTIN', 'Empreinte'):
            verifier(attendu in recap, 'récapitulatif : « %s » absent' % attendu)
        verifier(not faux.creations(), 'un envoi est parti avant la validation')
        p.locator('dialog[open] button:has-text("Valider et envoyer")').click()
        verifier('Cochez' in p.locator('dialog[open] .v117s-statut').inner_text(), 'validation sans relecture non refusée')
        p.locator('dialog[open] .v117s-accord input').first.check()
        with p.expect_response(lambda r: r.url.endswith('/m56117/signature/valider') and r.request.method == 'POST') as rep:
            p.locator('dialog[open] button:has-text("Valider et envoyer")').click()
        verifier(rep.value.ok, 'validation refusée (HTTP %s) : %s' % (rep.value.status, rep.value.text()[:200]))
        p.wait_for_selector('dialog[open] h3:has-text("Suivi de la demande")', timeout=15000)
        verifier(len(faux.creations()) == 1, 'une seule enveloppe attendue : %s' % faux.creations())
        verifier('En cours de signature' in p.locator('dialog[open] .v117s-corps').inner_text(), 'état « En cours de signature » absent')
        # fin chez Documenso : état relu, PDF signés rangés à côté
        faux.statut = 'COMPLETED'
        with p.expect_response(lambda r: r.url.endswith('/m56117/signature/actualiser') and r.request.method == 'POST'):
            p.locator('dialog[open] button:has-text("Actualiser l’état")').click()
        p.wait_for_function('() => /PDF signé rangé/.test(document.querySelector("dialog[open] .v117s-corps").innerText)', timeout=15000)
        corps = p.locator('dialog[open] .v117s-corps').inner_text()
        verifier('Signé' in corps, 'état « Signé » absent')
        verifier(not re.search(CODE_BRUT, corps.replace('envelope_', '')), 'code interne à l’écran : %s' % corps[:300])
        rep_dossier = banc.cloud / dossier.lstrip('/')
        verifier((rep_dossier / 'Convention DURAND - signé.pdf').read_bytes().startswith(b'%PDF'), 'PDF signé non rangé à côté de l’original')
        verifier((rep_dossier / 'Annexe tarifaire - signé.pdf').is_file(), 'second PDF signé absent')
        verifier((rep_dossier / 'Convention DURAND.pdf').read_bytes() == contenus['Convention DURAND.pdf'], 'original modifié')
        verifier(all(JETON not in u for _, u in faux.appels), 'jeton dans une adresse')
        s.capture(sortie / 'P117sa-suivi.png')
        with p.expect_navigation(timeout=15000):
            p.locator('dialog[open] button:has-text("Fermer")').click()
        _nav().attendre_calme(p)
        s.propre('Signature électronique (Documenso, deux PDF)')
    finally:
        cx.HTTP_FACTORY = ancien


def p117sb_parametres(banc, s):
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.connecter()
    s.aller('/parametres?rubrique=connexions&famille=signer_envoyer#cx52')
    texte = p.locator('#cx52').inner_text()
    for attendu in ('Certificat24 (Certificate24 dans Nextcloud)', 'Créer ou gérer mon compte Certificate24', 'Réglages de Certificate24 dans Nextcloud',
                    'Créer un mot de passe d’application', 'Clé d’accès d’AxiorHub', 'Documenso', 'Signature électronique : prestataire par défaut'):
        verifier(attendu in texte, 'Paramètres › Connexions : « %s » absent' % attendu)
    carte = p.locator('#cx52-certificat24')
    lien = carte.locator('a:has-text("Réglages de Certificate24 dans Nextcloud")')
    verifier(lien.get_attribute('href') == 'https://cloud.example.test/index.php/settings/admin/certificate24', 'lien des réglages Certificate24 incorrect')
    verifier(carte.locator('a:has-text("Créer un mot de passe d’application")').get_attribute('href') == 'https://cloud.example.test/index.php/settings/user/security',
             'lien du mot de passe d’application incorrect')
    verifier(carte.locator('a:has-text("Créer ou gérer mon compte Certificate24")').first.get_attribute('rel') == 'noopener noreferrer', 'lien du portail sans noopener')
    s.capture(sortie / 'P117sb-certificat24.png')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/parametres?rubrique=connexions&famille=signer_envoyer#cx52')
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (Connexions, signature)')
    s.capture(sortie / 'P117sb-390px.png')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.propre('Paramètres › Connexions (signature)')


def p117sc_etroit_sombre(banc, s):
    from agent import connexions5652 as cx
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    faux, ancien, mid, dossier, contenus = _preparer(banc)
    try:
        s.connecter()
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/dossier?id=%s&vue=travail' % mid)
        p.wait_for_function('() => !!window.axiorhubSignature', timeout=15000)
        p.evaluate('([d, c]) => window.axiorhubSignature.ouvrir({dossier: d, fichiers: [{source: "nextcloud", chemin: c + "/Convention DURAND.pdf", nom: "Convention DURAND.pdf"}]})',
                   [mid, dossier])
        _dialogue(p)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (fenêtre de signature)')
        verifier(_visible_dans_l_ecran(p, 'dialog[open] .v117s-pied button.ax-btn:not(.ghost)'), 'Préparer hors de l’écran à 390 px')
        verifier(_visible_dans_l_ecran(p, 'dialog[open] .v117s-pied button.ghost'), 'Fermer hors de l’écran à 390 px')
        largeur = p.evaluate('() => { const d = document.querySelector("dialog[open] .v117s-corps"); return d.scrollWidth <= d.clientWidth + 1; }')
        verifier(largeur, 'défilement horizontal dans la fenêtre à 390 px')
        s.capture(sortie / 'P117sc-390px.png')
        p.keyboard.press('Escape')
        verifier(p.locator('dialog.v117s-dialogue').count() == 0, 'Échap ne ferme pas la fenêtre')
        p.emulate_media(color_scheme='dark')
        p.evaluate('([d, c]) => window.axiorhubSignature.ouvrir({dossier: d, fichiers: [{source: "nextcloud", chemin: c + "/Annexe tarifaire.pdf"}]})', [mid, dossier])
        _dialogue(p)
        s.capture(sortie / 'P117sc-sombre-390px.png')
        p.locator('dialog[open] button:has-text("Fermer")').click()
        verifier(p.locator('dialog.v117s-dialogue').count() == 0, 'Fermer ne ferme pas la fenêtre')
        s.propre('Signature électronique (390 px, sombre)')
    finally:
        cx.HTTP_FACTORY = ancien
        p.emulate_media(color_scheme='light')
        p.set_viewport_size({'width': 1440, 'height': 950})


PARCOURS = (('P117sa', 'Dossier › Travail : signer deux PDF avec Documenso (signataires, emplacement au clavier, récapitulatif, validation, signé rangé)',
             p117sa_signer),
            ('P117sb', 'Paramètres › Connexions : Certificat24 (portail, réglages Nextcloud, mot de passe d’application), Documenso, défaut, 390 px', p117sb_parametres),
            ('P117sc', 'Fenêtre de signature ouverte par l’explorateur : 390 px sans défilement, Échap, thème sombre', p117sc_etroit_sombre))
