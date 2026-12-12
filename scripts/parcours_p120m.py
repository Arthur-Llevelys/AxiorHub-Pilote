"""5.6.120 (lot M) : parcours P120m du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Messagerie réglée par l'adresse et le mot de passe, en administrateur :
1. Paramètres › Connexions : la carte « Messagerie : adresse et mot de passe » est en tête des choix de messagerie (avant @avocat.fr) ;
2. mauvais mot de passe : « Trouver et tester » affiche les serveurs trouvés (« publié par votre domaine »), le motif en clair (« Le serveur
   refuse l'adresse ou le mot de passe ») ; « Régler à la main » préremplit le formulaire de Paramètres (serveur, port, sécurité,
   identifiant) ; rien n'est enregistré ;
3. bon mot de passe : test réussi (IMAP en TLS implicite, SMTP en STARTTLS : faux serveurs locaux, certificats d'une autorité de test),
   « Enregistrer » : la configuration du banc porte les serveurs trouvés, le mot de passe est au coffre et n'apparaît pas dans la page ;
   aucun message envoyé (ni MAIL, ni RCPT, ni DATA) ;
4. adresse Outlook.com : aucun mot de passe essayé ; « Se connecter avec Microsoft (sans mot de passe) » règle la boîte et mène à la
   section de la connexion Microsoft (lot S2) ;
5. guide de mise en service, étape « Messagerie » : la même carte, en tête ;
6. 1920 × 1080 et 390 px sans défilement horizontal ; aucune erreur JavaScript, aucune requête du navigateur hors du banc, et aucun nom
   d'hôte extérieur résolu par le serveur du banc (``socket.getaddrinfo`` limité à 127.0.0.1 / localhost / ::1 pendant tout le parcours).
La configuration de la messagerie du banc est rétablie à la fin.
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
ADRESSE = 'claire.durand' + '@' + 'example.test'
MDP = 'Fictif-Banc-0042-Valbrune'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
OUVRIR = """(id) => { let n = document.getElementById(id); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }"""


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _lire_cfg(banc):
    return json.loads(Path(banc.config_path).read_text(encoding='utf-8'))


def _trouver(p, carte, adresse, mot_de_passe, attendu):
    carte.locator('input[name="adresse"]').fill(adresse)
    carte.locator('input[name="mot_de_passe"]').fill(mot_de_passe)
    with p.expect_response(lambda r: r.url.endswith('/m56120/autoconfig/trouver'), timeout=90000) as rep:
        carte.locator('form[data-ac120="trouver"] button[type=submit]').click()
    verifier(rep.value.ok, 'trouver : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:300]))
    p.wait_for_function("(v) => (document.querySelector('#autoconfig56120 .ac120-resultat') || {}).getAttribute('data-ac120-resultat') === v",
                        arg=attendu, timeout=30000)
    return json.loads(rep.value.text())


def p120m_autoconfig(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    import socket
    import faux_messagerie56120 as faux
    from agent import autoconfig56120 as ac
    from agent.common import private_json, read_secret
    p = s.page
    sortie = Path(banc.sortie)
    pem, certs, _ = faux.autorite(['imap.example.test', 'smtp.example.test'])
    imap = faux.FauxIMAP(certs['imap.example.test'], True, ADRESSE, MDP)
    smtp = faux.FauxSMTP(certs['smtp.example.test'], False, MDP)          # envoi en STARTTLS (587)
    lecteur = faux.FauxLecteur({'https://autoconfig.example.test/mail/config-v1.1.xml': faux.xml_autoconfig(
        'imap.example.test', 'smtp.example.test', socket_smtp='STARTTLS', port_smtp=587)})
    sauve = (ac.RESOLVEUR, ac.LECTEUR_HTTPS, ac.CONTEXTE_TLS, dict(ac.REDIRECTIONS))
    ancien = {k: v for k, v in _lire_cfg(banc).items() if k in ('mail', 'smtp')}
    ac.RESOLVEUR, ac.LECTEUR_HTTPS, ac.CONTEXTE_TLS = faux.FauxResolveur(), lecteur, faux.contexte_client(pem)
    ac.REDIRECTIONS.update({('imap.example.test', 993): ('127.0.0.1', imap.port), ('smtp.example.test', 587): ('127.0.0.1', smtp.port)})
    resoudre, hors_banc = socket.getaddrinfo, []

    def local_seulement(hote, *a, **k):   # le serveur du banc ne résout aucun nom extérieur pendant ce parcours
        if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
            hors_banc.append(str(hote))
            raise socket.gaierror('résolution hors banc refusée')
        return resoudre(hote, *a, **k)
    socket.getaddrinfo = local_seulement
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. carte en tête des choix de messagerie
        s.aller('/parametres?rubrique=connexions')
        p.evaluate(OUVRIR, 'autoconfig56120')
        carte = p.locator('#autoconfig56120')
        verifier(carte.count() == 1, 'carte « Messagerie : adresse et mot de passe » absente')
        ordre = p.evaluate("(() => { const a = document.getElementById('autoconfig56120'), b = document.getElementById('avocatfr56106');"
                           " return !b || !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING); })()")
        verifier(ordre, 'la carte n’est pas avant la carte @avocat.fr')
        verifier(carte.locator('input[name="mot_de_passe"][type="password"]').count() == 1, 'mot de passe non masqué')
        # ------------------------------------------------------------------ 2. mauvais mot de passe → motif, « Régler à la main »
        out = _trouver(p, carte, ADRESSE, 'Mauvais-Fictif-0000', 'echec')
        verifier(out['error'] == 'autoconfig_mot_de_passe_refuse', 'motif inattendu : %s' % out.get('error'))
        texte = carte.locator('.ac120-resultat').inner_text()
        for morceau in ('Le serveur refuse l’adresse ou le mot de passe', 'imap.example.test', 'publié par votre domaine'):
            verifier(morceau in texte, '« %s » absent du résultat : %r' % (morceau, texte[:600]))
        verifier(_lire_cfg(banc)['mail'].get('host') != 'imap.example.test', 'configuration modifiée par un test raté')
        carte.locator('.ac120-resultat').scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P120m-echec-1920.png'))
        carte.locator('button[data-ac120="manuel"]').click()
        p.wait_for_function("() => { const c = document.querySelector('#connections567-form [data-config567=\"mail.host\"]'); return c && c.value === 'imap.example.test'; }",
                            timeout=10000)
        valeurs = p.evaluate("""() => { const f = document.getElementById('connections567-form'); const v = (k) => (f.querySelector('[data-config567="' + k + '"]') || {}).value;
                                 return {port: v('mail.port'), securite: v('mail.security'), ident: v('mail.username'), smtp: v('smtp.host'), smtp_port: v('smtp.port')}; }""")
        verifier(valeurs == {'port': '993', 'securite': 'ssl', 'ident': ADRESSE, 'smtp': 'smtp.example.test', 'smtp_port': '587'},
                 'formulaire mal prérempli : %s' % valeurs)
        s.propre('P120m : échec et réglage à la main')
        # ------------------------------------------------------------------ 3. bon mot de passe → test réussi → Enregistrer
        s.aller('/parametres?rubrique=connexions')
        p.evaluate(OUVRIR, 'autoconfig56120')
        carte = p.locator('#autoconfig56120')
        out = _trouver(p, carte, ADRESSE, MDP, 'ok')
        verifier(out['imap']['securite'] == 'SSL/TLS (TLS implicite)' and out['smtp']['securite'] == 'STARTTLS', 'sécurités : %s' % out)
        verifier(all(c for _, _, c in imap.identifiants + smtp.identifiants), 'mot de passe transmis sans chiffrement')
        remplacer = carte.locator('input[name="remplacer"]')
        if remplacer.count():
            remplacer.check()
        carte.locator('.ac120-resultat').scroll_into_view_if_needed()
        carte.screenshot(path=str(sortie / 'P120m-reussi-1920.png'))
        with p.expect_response(lambda r: r.url.endswith('/m56120/autoconfig/enregistrer'), timeout=90000) as rep:
            carte.locator('button[data-ac120="enregistrer"]').click()
        verifier(rep.value.ok, 'enregistrer : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:300]))
        p.wait_for_load_state('load')
        p.wait_for_timeout(2500)
        cfg = _lire_cfg(banc)
        verifier((cfg['mail']['host'], cfg['mail']['username'], cfg['smtp']['host'], cfg['smtp']['port']) ==
                 ('imap.example.test', ADRESSE, 'smtp.example.test', 587), 'configuration enregistrée : %s' % {k: cfg.get(k) for k in ('mail', 'smtp')})
        verifier(read_secret(cfg['mail']['password_file']) == MDP, 'mot de passe absent du coffre')
        verifier(MDP not in p.content(), 'mot de passe réaffiché dans la page')
        verifier(not {'MAIL', 'RCPT', 'DATA'} & set(smtp.journal), 'message envoyé : %s' % smtp.journal)
        s.propre('P120m : test réussi et enregistrement')
        # ------------------------------------------------------------------ 4. Outlook.com → connexion Microsoft, aucun mot de passe
        avant = (imap.connexions, smtp.connexions)
        s.aller('/parametres?rubrique=connexions')
        p.evaluate(OUVRIR, 'autoconfig56120')
        carte = p.locator('#autoconfig56120')
        out = _trouver(p, carte, 'durand.essai' + '@' + 'outlook.com', '', 'microsoft')
        verifier((imap.connexions, smtp.connexions) == avant, 'connexion tentée pour une boîte Microsoft')
        verifier('Se connecter avec Microsoft' in carte.locator('.ac120-actions').inner_text(), 'bouton Microsoft absent')
        remplacer = carte.locator('input[name="remplacer"]')
        if remplacer.count():
            remplacer.check()
        with p.expect_response(lambda r: r.url.endswith('/m56120/autoconfig/preparer-microsoft'), timeout=30000) as rep:
            carte.locator('button[data-ac120="preparer-microsoft"]').click()
        verifier(rep.value.ok, 'preparer-microsoft : HTTP %d (%s)' % (rep.value.status, rep.value.text()[:300]))
        p.wait_for_function("() => location.hash === '#messagerie56120'", timeout=15000)
        p.wait_for_load_state('load')
        p.wait_for_timeout(1500)
        cfg = _lire_cfg(banc)
        verifier((cfg['mail']['host'], cfg['mail'].get('authentification')) == ('outlook.office365.com', 'microsoft'), 'boîte Microsoft non réglée : %s' % cfg['mail'])
        p.evaluate(OUVRIR, 'messagerie56120')
        verifier(p.locator('#messagerie56120').count() == 1, 'section de la connexion Microsoft absente')
        s.propre('P120m : boîte Microsoft')
        # ------------------------------------------------------------------ 5. guide de mise en service, étape « Messagerie »
        s.aller('/guide-installation')
        depart = p.locator('button.g5631-start[data-mode="verifier"]')
        if depart.count():
            depart.click()
            p.wait_for_selector('#g5631[data-session]', timeout=10000)
        session = p.get_attribute('#g5631', 'data-session')
        s.aller('/guide-installation?session=%s&etape=messagerie' % session)
        guide = p.locator('#autoconfig56120')
        verifier(guide.count() == 1 and guide.get_attribute('data-ac120-guide') == '1', 'carte absente de l’étape « Messagerie » du guide')
        ordre = p.evaluate("(() => { const a = document.getElementById('autoconfig56120'), b = document.getElementById('avocatfr56106');"
                           " return !b || !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING); })()")
        verifier(ordre, 'carte du guide après @avocat.fr')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (guide, 1920)')
        s.capture(sortie / 'P120m-guide-1920.png')
        s.propre('P120m : guide, étape Messagerie')
        # ------------------------------------------------------------------ 6. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=connexions')
        p.evaluate(OUVRIR, 'autoconfig56120')
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        _trouver(p, p.locator('#autoconfig56120'), 'durand.essai' + '@' + 'outlook.com', '', 'microsoft')   # résultat (tableau des serveurs) à 390 px
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (390 px, résultat affiché)')
        p.locator('#autoconfig56120').scroll_into_view_if_needed()
        p.locator('#autoconfig56120').screenshot(path=str(sortie / 'P120m-carte-390.png'))
        s.propre('P120m : 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        verifier(not hors_banc, 'le serveur a tenté de résoudre : %s' % sorted(set(hors_banc)))
    finally:
        socket.getaddrinfo = resoudre
        ac.RESOLVEUR, ac.LECTEUR_HTTPS, ac.CONTEXTE_TLS = sauve[:3]
        ac.REDIRECTIONS.clear()
        ac.REDIRECTIONS.update(sauve[3])
        cfg = _lire_cfg(banc)
        for k in ('mail', 'smtp'):
            if k in ancien:
                cfg[k] = ancien[k]
            else:
                cfg.pop(k, None)
        private_json(banc.config_path, cfg)
        imap.arreter()
        smtp.arreter()


PARCOURS = (('P120m', 'Messagerie par adresse et mot de passe : serveurs trouvés (fichier du domaine), motif d’un refus, réglage à la main prérempli, '
             'test réussi (TLS implicite et STARTTLS) puis enregistrement, boîte Outlook.com vers la connexion Microsoft, carte du guide (1920, 390 px)',
             p120m_autoconfig),)
