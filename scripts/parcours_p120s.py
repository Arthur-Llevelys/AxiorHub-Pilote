"""5.6.120 (lot S2) : parcours P120s du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Messagerie Microsoft 365 / Outlook.com sans mot de passe, en administrateur :
1. boîte réglée par mot de passe sur ``outlook.office365.com`` / ``smtp.office365.com`` : l'avertissement « Microsoft coupe cet envoi par mot
   de passe fin décembre 2026 : passer à la connexion Microsoft » s'affiche dans Paramètres › Connexions (avec le bouton et le texte pour
   l'administrateur Microsoft 365) et dans « État du système » ;
2. « Se connecter avec Microsoft pour la messagerie » : l'adresse de la page Microsoft est retenue (``window.open`` remplacé : aucune page
   de Microsoft n'est ouverte) ; le FAUX Microsoft du banc (``tests/faux_xoauth2_56120.py``) consent pour la boîte et le retour arrive sur
   l'écoute locale du poste, comme le ferait le navigateur ; la page affiche « Connecté » ;
3. « Tester la lecture » (faux IMAP qui exige XOAUTH2) puis « Tester l'envoi » (faux SMTP qui exige XOAUTH2) : réussis, aucun message
   envoyé (ni MAIL, ni RCPT, ni DATA) ;
4. « Utiliser la connexion Microsoft pour la messagerie » : le réglage ``mail.authentification`` passe à ``microsoft`` ; l'avertissement
   disparaît ; aucun jeton dans la page.
Captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc. La configuration de la
messagerie du banc est rétablie à la fin.
"""
import json
from pathlib import Path
import sys
import urllib.request

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
BOITE = 'cabinet@example.test'
CLIENT = '00000000-0000-4000-8000-0000000000c3'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _regler(banc, mise_a_jour):
    from agent.common import private_json
    cfg = json.loads(Path(banc.config_path).read_text(encoding='utf-8'))
    ancien = {k: cfg.get(k) for k in ('mail', 'microsoft56103')}
    mise_a_jour(cfg)
    private_json(banc.config_path, cfg)
    return ancien


def p120s_messagerie(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    import time
    import faux_xoauth2_56120 as faux
    from agent import microsoft56103 as ms, send490
    import imaplib
    p = s.page
    sortie = Path(banc.sortie)
    idp = faux.FauxIdentite(time.time)
    smtp, imap = faux.FauxSMTP(idp), faux.FauxIMAP(idp)
    from agent import messagerie_microsoft56120 as mm
    sauve = {'transport': ms.TRANSPORT, 'mode': ms.mode_pour, 'imap': imaplib.IMAP4_SSL, 'smtp': send490.smtp_factory, 'fabrique': mm.FABRIQUE_SMTP}

    def boite_microsoft(cfg):
        cfg['mail'] = {**cfg['mail'], 'enabled': True, 'host': 'outlook.office365.com', 'port': 993, 'security': 'ssl', 'username': BOITE,
                       'authentification': 'mot_de_passe', 'smtp': {'host': 'smtp.office365.com', 'port': 587, 'security': 'starttls', 'enabled': True}}
        cfg['microsoft56103'] = {'client_id': CLIENT}
    ancien = _regler(banc, boite_microsoft)
    ms.TRANSPORT, ms.mode_pour = idp, (lambda env: 'pkce')
    imaplib.IMAP4_SSL, send490.smtp_factory = imap.classe(), smtp.fabrique()
    mm.FABRIQUE_SMTP = send490.smtp_factory
    import socket
    resoudre = socket.getaddrinfo
    hors_banc = []

    def local_seulement(hote, *a, **k):   # le serveur du banc ne joint aucune autre machine pendant ce parcours (Microsoft compris)
        if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
            hors_banc.append(str(hote))
            raise OSError('connexion hors banc refusée')
        return resoudre(hote, *a, **k)
    socket.getaddrinfo = local_seulement
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. avertissement (Paramètres et État du système)
        s.aller('/etat-systeme')
        bandeau = p.locator('[data-mm120="avertissement"]')
        verifier(bandeau.count() == 1, 'avertissement absent de « État du système »')
        verifier('Microsoft coupe cet envoi par mot de passe fin décembre 2026' in bandeau.inner_text(), 'texte de l’avertissement : %r' % bandeau.inner_text()[:300])
        s.aller('/parametres?rubrique=connexions')
        p.evaluate("""() => { let n = document.getElementById('messagerie56120'); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }""")
        section = p.locator('#messagerie56120')
        verifier(section.count() == 1, 'section « Messagerie Microsoft » absente')
        texte = section.inner_text()
        for morceau in ('Microsoft coupe cet envoi par mot de passe fin décembre 2026 : passer à la connexion Microsoft',
                        'Se connecter avec Microsoft pour la messagerie', 'Texte à transmettre à l’administrateur Microsoft 365'):
            verifier(morceau in texte, '« %s » absent de la section : %r' % (morceau, texte[:800]))
        verifier('SmtpClientAuthenticationDisabled' in section.locator('textarea.mm120-texte').input_value(), 'texte pour l’administrateur incomplet')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        section.scroll_into_view_if_needed()
        section.screenshot(path=str(sortie / 'P120s-avertissement-1920.png'))

        # ------------------------------------------------------------------ 2. connexion (faux Microsoft, retour sur l'écoute locale)
        p.evaluate('() => { window.__mm120Url = ""; window.open = (u) => { window.__mm120Url = u; return null; }; }')
        with p.expect_response(lambda r: r.url.endswith('/m56120/messagerie/connexion')) as rep:
            section.locator('form[data-mm120="connexion"] button[type=submit]').click()
        verifier(rep.value.ok, 'connexion : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:300]))
        p.wait_for_function('() => !!window.__mm120Url', timeout=15000)
        adresse = p.evaluate('() => window.__mm120Url')
        verifier(adresse.startswith(faux.LOGIN + 'authorize?'), 'adresse Microsoft inattendue')
        verifier('graph.microsoft.com' not in adresse and 'User.Read' not in adresse, 'portée Graph demandée pour la messagerie')
        retour = idp.consentir(adresse, BOITE)
        from urllib.parse import parse_qs, urlsplit, urlencode
        redirect = parse_qs(urlsplit(adresse).query)['redirect_uri'][0]
        with urllib.request.urlopen(redirect + '?' + urlencode(retour), timeout=15) as r:      # le navigateur reviendrait ici (écoute locale)
            verifier('Messagerie Microsoft reliée' in r.read().decode('utf-8'), 'retour de Microsoft non accepté')
        s.aller('/parametres?rubrique=connexions')
        p.evaluate("""() => { let n = document.getElementById('messagerie56120'); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }""")
        section = p.locator('#messagerie56120')
        verifier(section.locator('[data-mm120-etat="active"]').count() == 1, 'état « Connecté » absent : %r' % section.inner_text()[:600])

        # ------------------------------------------------------------------ 3. tests sans effet
        for route, attendu in (('tester/lecture', 'Lecture par Microsoft réussie'), ('tester/envoi', 'aucun message n’a été envoyé')):
            with p.expect_response(lambda r, route=route: r.url.endswith('/m56120/messagerie/' + route)) as rep:
                section.locator('button[data-mm120="%s"]' % route).click()
            verifier(rep.value.ok, '%s : HTTP %d (%s)' % (route, rep.value.status, rep.value.text()[:300]))
            p.wait_for_function("(t) => (document.querySelector('#messagerie56120 .mm120-retour') || {}).textContent.includes(t)", arg=attendu, timeout=15000)
        verifier(imap.essais and all(ok for ok, _ in imap.essais) and 'LOGIN' not in imap.journal, 'lecture IMAP sans XOAUTH2')
        verifier('AUTH XOAUTH2' in smtp.journal and not {'MAIL', 'RCPT', 'DATA'} & set(smtp.journal), 'test d’envoi : %s' % smtp.journal)
        verifier(smtp.messages == [], 'le test d’envoi a envoyé un message')
        section.scroll_into_view_if_needed()
        section.screenshot(path=str(sortie / 'P120s-connecte-1920.png'))

        # ------------------------------------------------------------------ 4. choix du mode « connexion Microsoft »
        with p.expect_response(lambda r: r.url.endswith('/m56120/messagerie/mode')) as rep:
            section.locator('button[data-mm120="mode"][data-mm120-valeur="microsoft"]').click()
        verifier(rep.value.ok, 'mode : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:300]))
        with banc.desk() as d:
            verifier((d.c.get('mail') or {}).get('authentification') == 'microsoft', 'réglage non enregistré')
        s.aller('/parametres?rubrique=connexions')
        p.evaluate("""() => { let n = document.getElementById('messagerie56120'); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }""")
        section = p.locator('#messagerie56120')
        verifier('connexion Microsoft (sans mot de passe)' in section.inner_text(), 'mode Microsoft non affiché')
        verifier(p.locator('[data-mm120="avertissement"]').count() == 0, 'avertissement encore affiché en mode Microsoft')
        html = p.content()
        for jeton in list(idp.acces) + list(idp.renouvellements):
            verifier(jeton not in html, 'jeton affiché dans la page')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        section.scroll_into_view_if_needed()
        section.screenshot(path=str(sortie / 'P120s-mode-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        verifier(not hors_banc, 'le serveur a tenté de joindre : %s' % sorted(set(hors_banc)))
        s.propre('P120s : messagerie Microsoft sans mot de passe')
    finally:
        socket.getaddrinfo = resoudre
        ms.TRANSPORT, ms.mode_pour = sauve['transport'], sauve['mode']
        imaplib.IMAP4_SSL, send490.smtp_factory, mm.FABRIQUE_SMTP = sauve['imap'], sauve['smtp'], sauve['fabrique']
        _regler(banc, lambda cfg: cfg.update({k: v for k, v in ancien.items() if v is not None}) or [cfg.pop(k) for k, v in ancien.items() if v is None and k in cfg])
        smtp.arreter()
        imap.arreter()


PARCOURS = (('P120s', 'Messagerie Microsoft 365 sans mot de passe : avertissement (Paramètres, État du système), connexion par le faux Microsoft '
             '(retour local), tests de lecture et d’envoi par XOAUTH2 sans aucun message, passage au mode Microsoft (1920, 390 px)', p120s_messagerie),)
