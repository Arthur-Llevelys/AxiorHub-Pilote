"""5.6.113 : parcours P113w du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun modèle).

P113w — rubrique « Paramètres › Open WebUI » et sections repliées de Paramètres › Connexions :
- adresse fictive d'Open WebUI posée (``https://ia.example.test/``, jamais jointe : aucune requête ne sort du banc) ;
- Paramètres › Connexions : renvoi court vers la rubrique ; les sections « Compte Microsoft (Outlook, agenda, OneDrive) », « Météo
  d'Aujourd'hui (OpenWeather) », « Nextcloud Talk » et « Agenda Microsoft 365 (Outlook) » sont des ``<details>`` fermés ; un clic sur
  le titre de « Nextcloud Talk » l'ouvre (contenu visible) ; une adresse visant l'ancre ``#microsoft5636`` ouvre sa section ;
- la rubrique « Open WebUI » est ouverte DEPUIS LE MENU DES RUBRIQUES (clic, pas d'adresse tapée) : carte « Open WebUI du cabinet »
  visible, adresse de l'instance, « Tester l'affichage dans AxiorHub », commandes d'installation et de réglage ;
- page Conversations IA : le bouton « Réglages » mène à cette même rubrique ;
- aucune erreur JavaScript ni CSP, aucune requête hors du banc ; captures.
"""
from pathlib import Path

OWUI = 'https://ia.example.test/'
REPLIEES = ('Compte Microsoft (Outlook, agenda, OneDrive)', 'Météo d’Aujourd’hui (OpenWeather)', 'Nextcloud Talk', 'Agenda Microsoft 365 (Outlook)')
ETAT_SECTIONS = """titres => titres.map(t => {
  const d = [...document.querySelectorAll('details.p5660-sec')].find(x => (x.querySelector(':scope > summary') || {}).textContent === t);
  return d ? {titre: t, ouverte: d.open} : {titre: t, absente: true};
})"""


def _nav():
    import __main__ as nav
    return nav


def p113w_rubrique(banc, s):
    nav = _nav()
    verifier = nav.verifier
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    with banc.desk() as d:
        d.setting('workstation:url:openwebui', OWUI)
    s.connecter()
    s.aller('/parametres?rubrique=connexions')
    verifier(p.locator('#renvoi-openwebui a[href$="/parametres?rubrique=openwebui"]').count() == 1, 'P113w : pas de renvoi vers la rubrique Open WebUI dans Connexions')
    etats = p.evaluate(ETAT_SECTIONS, list(REPLIEES))
    verifier(not [x for x in etats if x.get('absente')], 'P113w : section absente de Connexions : %s' % [x['titre'] for x in etats if x.get('absente')])
    verifier(not [x for x in etats if x.get('ouverte')], 'P113w : section dépliée par défaut : %s' % [x['titre'] for x in etats if x.get('ouverte')])
    talk = p.locator('details.p5660-sec', has=p.locator(':scope > summary', has_text='Nextcloud Talk')).first
    verifier(not talk.locator('#talk5643').is_visible(), 'P113w : contenu de « Nextcloud Talk » visible section repliée')
    talk.locator(':scope > summary').click()
    verifier(talk.evaluate('d => d.open') and talk.locator('#talk5643').is_visible(), 'P113w : « Nextcloud Talk » ne s’ouvre pas au clic sur son titre')
    s.propre('Connexions, sections repliées')
    s.aller('/parametres?rubrique=connexions#microsoft5636')
    p.wait_for_function("() => { const t = document.getElementById('microsoft5636'); return t && t.closest('details').open; }", timeout=5000)
    s.propre('Connexions, ancre vers une section repliée')
    s.capture(sortie / 'P113w-connexions.png')
    lien = p.locator('[data-p5660-nav] a[href$="/parametres?rubrique=openwebui"]')
    verifier(lien.count() == 1 and lien.inner_text().strip() == 'Open WebUI', 'P113w : rubrique « Open WebUI » absente du menu des rubriques')
    with p.expect_navigation():
        lien.click()
    _nav().attendre_calme(p)
    verifier(p.url.endswith('/parametres?rubrique=openwebui'), 'P113w : la rubrique ne s’ouvre pas depuis le menu (%s)' % p.url.replace(banc.origine, ''))
    verifier(p.locator('[data-p5660-nav] a[aria-current=page]').inner_text().strip() == 'Open WebUI', 'P113w : rubrique courante inattendue')
    carte = p.locator('#cv112-openwebui')
    verifier(carte.is_visible(), 'P113w : carte « Open WebUI du cabinet » absente ou masquée')
    texte = carte.inner_text()
    for attendu in ('Open WebUI du cabinet', OWUI, 'install-openwebui.py', 'sudo axiorhub-mail openwebui', 'Tester l’affichage dans AxiorHub'):
        verifier(attendu in texte, 'P113w : « %s » absent de la carte' % attendu)
    verifier(p.locator('#cv113-adresse input[name=value]').input_value() == OWUI, 'P113w : adresse de l’instance absente du champ')
    # 5.6.114 (B3, B6, B9) : modèle de base, défaut imposé (décoché), outil essentiel, dictée « base », adresses des postes
    reglage = p.locator('#cv114-openwebui')
    verifier(reglage.is_visible(), 'P114 : carte « Modèle, outil et dictée d’Open WebUI » absente ou masquée')
    verifier(not reglage.locator('input[name=imposer]').is_checked(), 'P114 : « Imposer “AxiorHub Avocat” » cochée par défaut')
    verifier(reglage.locator('select[name=outil]').input_value() == 'essentiel', 'P114 : outil essentiel non choisi par défaut')
    verifier(reglage.locator('select[name=dictee]').input_value() == 'base', 'P114 : dictée « base » non choisie par défaut')
    verifier('http://127.0.0.1:8769' in reglage.locator('textarea[name=adresses]').input_value(), 'P114 : adresse des postes absente')
    synchro = p.locator('#cv114-synchro')   # 5.6.114 (L5) : synchronisation poste → cabinet
    verifier(synchro.is_visible() and 'Synchroniser maintenant' in synchro.inner_text(), 'P114 : carte de synchronisation absente')
    verifier(not synchro.locator('input[name=supprimer_copie]').is_checked(), 'P114 : « Supprimer aussi la copie du cabinet » cochée par défaut')
    largeur = p.evaluate('() => [document.documentElement.scrollWidth, window.innerWidth]')
    verifier(largeur[0] <= largeur[1] + 1, 'P114 : la carte élargit la page (%s)' % largeur)
    s.propre('rubrique Open WebUI')
    s.capture(sortie / 'P113w-rubrique.png')
    # le cadre de Conversations IA charge l'instance : servie ici par une page fictive (requête traitée par le parcours, jamais sortie)
    s.context.route(OWUI + '**', lambda route: route.fulfill(status=200, content_type='text/html', body='<!doctype html><title>Open WebUI fictive</title>'))
    s.aller('/conversations-ia')
    reglages = p.locator('a.ax-btn', has_text='Réglages').first
    with p.expect_navigation():
        reglages.click()
    _nav().attendre_calme(p)
    verifier(p.url.endswith('/parametres?rubrique=openwebui') and p.locator('#cv112-openwebui').is_visible(),
             'P113w : « Réglages » de Conversations IA ne mène pas à la carte (%s)' % p.url.replace(banc.origine, ''))
    s.propre('Conversations IA › Réglages')


PARCOURS = (('P113w', 'Paramètres › Open WebUI depuis le menu des rubriques ; sections repliées de Connexions', p113w_rubrique),)
