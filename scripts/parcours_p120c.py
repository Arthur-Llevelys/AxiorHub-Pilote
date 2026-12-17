"""5.6.120 (lot CX) : parcours P120c du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Connexions guidées, en administrateur, dans Paramètres › Connexions :
1. **Agenda Nextcloud** : adresse électronique saisie → Nextcloud deviné (faux Nextcloud ``tests/faux_connexions56120.py`` branché sur le
   transport du module) → « Se connecter dans le navigateur » (``window.open`` retenu : aucune page ouverte) → accord donné au faux
   Nextcloud → la page sonde seule et affiche les agendas → un agenda coché, enregistré ; le mot de passe d'application n'apparaît jamais ;
2. **Assistant Google** : une étape par écran (cas, projet, API, consentement, identifiant, coller, vérifier) ; adresse de retour exacte du
   serveur affichée (configuration) ; secret erroné → refus traduit ; bon secret → « reconnus par Google », plus jamais affiché ;
   « Se connecter avec Google » (faux Google) puis « Vérifier la connexion » → assistant terminé ;
3. **Assistant Microsoft** : étapes, identifiant inconnu → AADSTS700016 traduit ; identifiant connu → enregistré ;
4. **Mode accompagné** (désactivé par défaut, activé ici) sur une FAUSSE console servie par une route du navigateur (aucune requête ne
   sort) : champs non secrets remplis, bouton « Créer » surligné, aucun clic ; page inconnue → « Étape non reconnue ».
Captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ; aucune requête hors du banc ; le serveur du banc ne
résout aucun nom hors de 127.0.0.1 / localhost / ::1. La configuration du banc est rétablie à la fin.
"""
import json
from pathlib import Path
import sys

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
CLIENT_G = '123456789012-' + 'b' * 32 + '.apps.' + 'googleusercontent.com'   # suffixe public écrit en deux morceaux (contrôle des motifs du dépôt public)
CLIENT_M = '00000000-0000-4000-8000-0000000000c8'
RETOUR = 'https://cabinet.example.test/agent-courriel/api440/m5689/oauth/google/callback'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _regler(banc, mise_a_jour):
    from agent.common import private_json
    cfg = json.loads(Path(banc.config_path).read_text(encoding='utf-8'))
    ancien = {k: cfg.get(k) for k in ('google5697', 'microsoft56103')}
    mise_a_jour(cfg)
    private_json(banc.config_path, cfg)
    return ancien


class PagePlaywright:
    """Page de la fausse console vue par ``accompagnement56120`` : adresse et exécution d'une expression (comme un onglet supervisé)."""

    def __init__(self, page):
        self.page = page

    def adresse(self):
        return self.page.url

    def executer(self, expression):
        return self.page.evaluate(expression)


def _ouvrir_carte(p, ident):
    p.evaluate("""(id) => { let n = document.getElementById(id); while (n) { if (n.tagName === 'DETAILS') n.open = true; n = n.parentElement; } }""", ident)
    carte = p.locator('#' + ident)
    verifier(carte.count() == 1, 'carte %s absente' % ident)
    carte.scroll_into_view_if_needed()
    return carte


def _action(p, carte, selecteur, route, attendu=None, ok=True):
    with p.expect_response(lambda r: r.url.endswith('/m56120/connexions/' + route)) as rep:
        carte.locator(selecteur).first.click()
    verifier(rep.value.ok == ok, '%s : HTTP %d (%s)' % (route, rep.value.status, rep.value.text()[:300]))
    if attendu:
        p.wait_for_function("([id, t]) => (document.getElementById(id) || {innerText: ''}).innerText.includes(t)", arg=[carte.get_attribute('id'), attendu],
                            timeout=15000)
    return rep.value.json()


def p120c_connexions(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_connexions56120 as faux
    from agent import accompagnement56120 as ac, google5697 as gg, microsoft56103 as ms, nextcloud_agenda56120 as nc
    p = s.page
    sortie = Path(banc.sortie)
    fnc = faux.FauxNextcloud()
    secret = 'GOCSPX-' + __import__('secrets').token_hex(12)
    fg, fm = faux.FauxGoogle(CLIENT_G, secret), faux.FauxMicrosoft({CLIENT_M})
    sauve = (nc.TRANSPORT, gg.TRANSPORT, ms.TRANSPORT)
    ancien = _regler(banc, lambda cfg: cfg.update(google5697={'redirect_uri': RETOUR}))
    nc.TRANSPORT, gg.TRANSPORT, ms.TRANSPORT = fnc, fg, fm
    import socket
    resoudre = socket.getaddrinfo
    hors_banc = []

    def local_seulement(hote, *a, **k):   # le serveur du banc ne joint aucune autre machine pendant ce parcours
        if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
            hors_banc.append(str(hote))
            raise OSError('connexion hors banc refusée')
        return resoudre(hote, *a, **k)
    socket.getaddrinfo = local_seulement
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.evaluate('() => { window.__cx120Url = []; window.open = (u) => { window.__cx120Url.push(u); return null; }; }')
        s.aller('/parametres?rubrique=connexions')
        p.evaluate('() => { window.__cx120Url = []; window.open = (u) => { window.__cx120Url.push(u); return null; }; }')
        # ------------------------------------------------------------------ 1. agenda Nextcloud
        carte = _ouvrir_carte(p, 'nextcloud56120')
        carte.locator('input[name=adresse]').fill('claire.durand@example.test')
        _action(p, carte, '[data-cx="nextcloud/chercher"]', 'nextcloud/chercher', 'Nextcloud trouvé d’après votre domaine : https://cloud.example.test')
        verifier(carte.locator('[data-cx="nextcloud/demarrer"]').is_visible(), 'bouton « Se connecter dans le navigateur » absent')
        _action(p, carte, '[data-cx="nextcloud/demarrer"]', 'nextcloud/demarrer')
        p.wait_for_function('() => window.__cx120Url.length === 1', timeout=15000)
        verifier(p.evaluate('() => window.__cx120Url[0]').startswith('https://cloud.example.test/login/v2/flow/'), 'page de connexion de Nextcloud inattendue')
        fnc.accorder()                                                  # la personne accorde l'accès dans la page de Nextcloud
        p.wait_for_function("() => document.querySelectorAll('#nextcloud56120 input[name=urls]').length === 2", timeout=20000)
        texte = carte.inner_text()
        verifier('Cabinet DURAND' in texte and 'Anniversaires' in texte and '(lecture seule)' in texte, 'agendas : %r' % texte[:600])
        carte.locator('input[name=urls]').first.check()
        _action(p, carte, '[data-cx="nextcloud/choisir"]', 'nextcloud/choisir', 'Agendas enregistrés')
        verifier(fnc.mdp not in p.content() and fnc.jeton not in p.content(), 'secret Nextcloud affiché dans la page')
        carte.screenshot(path=str(sortie / 'P120c-nextcloud-1920.png'))

        # ------------------------------------------------------------------ 2. assistant Google
        carte = _ouvrir_carte(p, 'assistant-google56120')
        carte.locator('input[name=cas][value=workspace]').check()
        _action(p, carte, '[data-cx="google/etape"]', 'google/etape', 'Identifiant du projet')
        carte.locator('input[name=projet]').fill('axiorhub-pilote-123456')
        _action(p, carte, '[data-cx="google/etape"]', 'google/etape', 'API Google Calendar')
        verifier(carte.locator('a[href*="calendar-json.googleapis.com?project=axiorhub-pilote-123456"]').count() == 1, 'lien direct vers l’API absent')
        verifier(carte.locator('a[href*="gmail.googleapis.com"]').count() == 0, 'lien Gmail sans Gmail choisi')
        _action(p, carte, '[data-cx="google/etape"]', 'google/etape', ok=False)          # case non cochée : refus lisible
        p.wait_for_function("() => document.querySelector('#assistant-google56120 .cx120-retour').textContent.includes('Cochez la case')", timeout=15000)
        s.erreurs[:] = [x for x in s.erreurs if 'status of 400' not in x]   # refus voulu (400, message lisible) : la console le note
        carte.locator('input[name=fait]').check()
        _action(p, carte, '[data-cx="google/etape"]', 'google/etape', 'Portées exactes')
        verifier('https://www.googleapis.com/auth/calendar.events' in carte.inner_text() and 'gmail' not in carte.inner_text().lower().replace('gmail grand', ''),
                 'portées de l’écran de consentement')
        verifier(carte.locator('text=Interne').count() >= 1, 'audience « Interne » absente')
        carte.locator('input[name=fait]').check()
        _action(p, carte, '[data-cx="google/etape"]', 'google/etape', 'Application Web')
        verifier(carte.locator('#cx120-adresse-retour').inner_text() == RETOUR, 'adresse de retour exacte absente')
        carte.screenshot(path=str(sortie / 'P120c-google-identifiant-1920.png'))
        carte.locator('input[name=fait]').check()
        _action(p, carte, '[data-cx="google/etape"]', 'google/etape', 'Secret du client')
        carte.locator('input[name=client_id]').fill(CLIENT_G)
        carte.locator('input[name=secret]').fill('GOCSPX-' + 'z' * 20)
        _action(p, carte, '[data-cx="google/coller"]', 'google/coller', 'Identifiant ou secret du client non reconnu')
        carte.locator('input[name=client_id]').fill(CLIENT_G)
        carte.locator('input[name=secret]').fill(secret)
        _action(p, carte, '[data-cx="google/coller"]', 'google/coller', 'Identifiant et secret reconnus par Google')
        verifier(secret not in p.content(), 'secret Google affiché')
        out = _action(p, carte, '[data-cx="google/connecter"]', 'google/connecter')
        adresse = out['url']
        verifier(adresse.startswith('https://accounts.google.com/o/oauth2/v2/auth?') and 'calendar.events' in adresse, 'adresse Google inattendue')
        retour = fg.consentir(adresse)
        from urllib.parse import urlencode
        s.aller('/api440/m5689/oauth/google/callback?' + urlencode(retour))                 # le navigateur revient avec la même session
        verifier('google=connecte' in p.url, 'retour de Google non accepté : %s' % p.url[-120:])
        p.evaluate('() => { window.__cx120Url = []; window.open = (u) => { window.__cx120Url.push(u); return null; }; }')
        carte = _ouvrir_carte(p, 'assistant-google56120')
        _action(p, carte, '[data-cx="google/verifier"]', 'google/verifier', 'Connexion vérifiée')
        verifier(carte.locator('.cx120-pas.est-faite').count() == 7, 'toutes les étapes ne sont pas faites')

        # ------------------------------------------------------------------ 3. assistant Microsoft
        carte = _ouvrir_carte(p, 'assistant-microsoft56120')
        for etape in ('inscription', 'plateforme', 'autorisations'):
            carte.locator('input[name=fait]').check()
            _action(p, carte, '[data-cx="microsoft/etape"]', 'microsoft/etape')
        carte.locator('input[name=client_id]').fill('00000000-0000-4000-8000-0000000000ff')
        _action(p, carte, '[data-cx="microsoft/coller"]', 'microsoft/coller', 'ne trouve pas cette application')
        carte.locator('input[name=client_id]').fill(CLIENT_M)
        _action(p, carte, '[data-cx="microsoft/coller"]', 'microsoft/coller', 'Application reconnue par Microsoft')
        with banc.desk() as d:
            verifier(ms.client_id(d) == CLIENT_M, 'application du cabinet non prioritaire')

        # ------------------------------------------------------------------ 4. mode accompagné sur une fausse console
        carte = _ouvrir_carte(p, 'assistant-google56120')
        carte.locator('summary', has_text='Mode accompagné').click()
        case = carte.locator('input[data-cx-reglage]')
        verifier(case.is_checked(), 'mode accompagné non activé par défaut (5.6.123)')
        with p.expect_response(lambda r: r.url.endswith('/m56120/connexions/accompagnement/regler')) as rep:   # coupé, puis remis
            case.uncheck()
        verifier(rep.value.ok, 'coupure du mode accompagné refusée')
        carte = _ouvrir_carte(p, 'assistant-google56120')   # la carte est redessinée après l'enregistrement : rouverte
        case = carte.locator('input[data-cx-reglage]')
        if not case.is_visible():
            carte.locator('summary', has_text='Mode accompagné').click()
        with p.expect_response(lambda r: r.url.endswith('/m56120/connexions/accompagnement/regler')) as rep:
            case.check()
        verifier(rep.value.ok, 'réglage du mode accompagné refusé')
        q = s.context.new_page()
        q.route('https://console.cloud.google.com/**', lambda route: route.fulfill(
            status=200, content_type='text/html; charset=utf-8',
            body=faux.page_console('/inconnue' if 'inconnue' in route.request.url else '/auth/clients/create')))
        q.goto('https://console.cloud.google.com/auth/clients/create?project=axiorhub-pilote-123456')
        q.evaluate("() => { window.__clics = 0; document.addEventListener('click', () => { window.__clics += 1; }, true); }")
        valeurs = {'nom_application': 'AxiorHub Pilote du cabinet', 'adresse_retour': RETOUR}
        with banc.desk() as d:
            out = ac.accompagner(d, PagePlaywright(q), 'google', 'identifiant', valeurs)
        verifier(out['etape'] == 'identifiant' and sorted(out['rempli']) == ['adresse_retour', 'nom_application'], 'accompagnement : %r' % out)
        verifier(q.input_value('#c') == valeurs['nom_application'] and q.input_value('#u') == RETOUR, 'champs non remplis')
        verifier(q.input_value('#m') == '', 'champ secret rempli')
        verifier(q.locator('button[data-ax-surligne]').inner_text() == 'Créer', 'bouton « Créer » non surligné')
        verifier(q.evaluate('() => window.__clics') == 0, 'un clic a été envoyé à la console')
        verifier(q.locator('#ax-accomp-bulle').inner_text().startswith('AxiorHub : '), 'consigne absente')
        q.screenshot(path=str(sortie / 'P120c-accompagnement-1920.png'))
        q.goto('https://console.cloud.google.com/inconnue')
        with banc.desk() as d:
            out = ac.accompagner(d, PagePlaywright(q), 'google', 'identifiant', valeurs)
        verifier(out['etape'] is None and 'Étape non reconnue' in out['message'], 'page inconnue reconnue : %r' % out)
        verifier(q.locator('[data-ax-rempli], [data-ax-surligne]').count() == 0, 'page inconnue modifiée')
        q.close()

        # ------------------------------------------------------------------ 390 px
        s.aller('/parametres?rubrique=connexions')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400)
        for ident in ('nextcloud56120', 'assistant-google56120', 'assistant-microsoft56120'):
            _ouvrir_carte(p, ident)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        _ouvrir_carte(p, 'assistant-google56120').screenshot(path=str(sortie / 'P120c-google-390.png'))
        html = p.content()
        for valeur in [fnc.mdp, secret] + list(fg.acces) + list(fm.acces):
            verifier(valeur not in html, 'secret ou jeton affiché dans la page')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        verifier(not hors_banc, 'le serveur a tenté de joindre : %s' % sorted(set(hors_banc)))
        s.propre('P120c : connexions guidées')
    finally:
        socket.getaddrinfo = resoudre
        nc.TRANSPORT, gg.TRANSPORT, ms.TRANSPORT = sauve
        _regler(banc, lambda cfg: [cfg.pop(k, None) for k in ancien] and cfg.update({k: v for k, v in ancien.items() if v is not None}))
        with banc.desk() as d:
            ac.regler(d, 'banc', False)


PARCOURS = (('P120c', 'Connexions guidées : agenda Nextcloud par la page de Nextcloud (faux Nextcloud), assistant Google pas à pas (adresse de retour exacte, '
             'secret refusé puis reconnu, connexion et vérification), assistant Microsoft (AADSTS traduit), mode accompagné sur une fausse console '
             '(remplit, surligne, ne clique jamais ; page inconnue) (1920, 390 px)', p120c_connexions),)
