"""5.6.130 : parcours P130a et P130n du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun calcul).

Paramètres › « Mon IA entraînée sur mes données » : ordinateur à préparer, dossier fictif DOS-001 coché, relecture par écrit, sélection gardée,
entraînement proposé, IA terminée (états simulés : aucun calcul) ; réglages avancés ; même page à 380 px, sans défilement horizontal.
Captures : P130a-accueil.png, P130a-relire.png, P130a-entrainer.png, P130a-utiliser.png, P130a-sombre.png, P130a-avance.png, P130a-380.png.
"""
from datetime import datetime, timezone
import json
from pathlib import Path


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


SANS_DEFILEMENT = '() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1'


def _sombre(banc, s, nom):
    s.page.emulate_media(color_scheme='dark')
    s.page.evaluate("() => { document.documentElement.dataset.theme = 'dark'; }")
    s.page.wait_for_timeout(300)
    s.capture(Path(banc.sortie) / nom)
    s.page.emulate_media(color_scheme='light')
    s.page.evaluate("() => { delete document.documentElement.dataset.theme; }")


def p130a_atelier(banc, s):
    """Le banc n'a pas de compte de messagerie : un identifiant fictif est inscrit le temps du parcours (aucune connexion, courrier désactivé)."""
    from agent.common import private_json
    avant = banc.config['mail'].get('username', '')
    banc.config['mail']['username'] = 'cabinet'
    private_json(banc.config_path, banc.config)
    try:
        _p130a(banc, s)
    finally:
        banc.config['mail']['username'] = avant
        private_json(banc.config_path, banc.config)


def _p130a(banc, s):
    from agent.common import private_json
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    with banc.desk() as d:
        from agent.common import digest
        from agent.memory import SentMemory
        compte = d.c['mail']['username'] + '@' + d.c['mail']['host']
        memoire = SentMemory(d.c)
        for i in range(12):
            memoire.db.execute('INSERT OR REPLACE INTO examples_v2 VALUES (?,?,?,?,?,?,?,?,?,?)', (
                'p130a-%d' % i, 'DOS-001@' + digest('/DOS-001'), '[]', datetime.now(timezone.utc).isoformat(),
                'Madame,\n\nVoici une réponse fictive, variante %s.\n\nBien cordialement,\nMe Exemple' % ('ABCDEFGHIJKL'[i]), '', '{}', 'sent_example',
                digest(compte), json.dumps([['cliente@exemple.test', 'client']])))
        memoire.db.commit()
        memoire.db.close()
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/parametres')
    p.locator('a:has-text("Mon IA entraînée sur mes données")').first.click()
    p.wait_for_selector('.ac129 button:has-text("Préparer mon ordinateur")', timeout=20000 * f)
    verifier(p.locator('.ac129 .etape130').count() == 5, 'P130a : cinq étapes attendues')
    verifier(p.evaluate(SANS_DEFILEMENT), 'P130a : défilement horizontal (1 280 px)')
    s.capture(Path(banc.sortie) / 'P130a-accueil.png')
    p.locator('.ac129 .liste130 input[name=dossier][value="DOS-001"]').check()
    p.locator('.ac129 button:has-text("Voir ce qui sera appris")').click()
    p.wait_for_selector('.ac129 button:has-text("Garder cette sélection")', timeout=30000 * f)
    groupes = p.locator('.ac129 input[name=groupe]')
    verifier(groupes.count() >= 1, 'P130a : aucun texte proposé')
    verifier(all(groupes.nth(i).is_checked() for i in range(groupes.count())), 'P130a : textes non cochés d’avance')
    p.locator('.ac129 summary:has-text("Relire et écarter des passages")').last.click()
    texte = p.locator('.ac129').first.inner_text()
    verifier('réponse fictive' in texte and 'Me Exemple' not in texte, 'P130a : courriel ou signature inattendus : %r' % texte[:400])
    s.capture(Path(banc.sortie) / 'P130a-relire.png')
    verifier(p.locator('.ac129 input[name=relu]').first.get_attribute('required') is not None, 'P130a : relecture non demandée')
    p.locator('.ac129 input[name=relu]').first.check()                      # 5.6.131 : relecture confirmée avant l'apprentissage
    p.locator('.ac129 button:has-text("Garder cette sélection")').click()
    p.wait_for_selector('.ac129 .etape130:has-text("Préparez d’abord l’ordinateur")', timeout=30000 * f)
    verifier(p.locator('.ac129 button:has-text("Entraîner")').count() == 0, 'P130a : entraînement proposé sans ordinateur préparé')
    from agent import equipement130 as Q                                    # ordinateur préparé, état simulé
    essai = dict(ok=True, conversion=True, signature='essai', carte='Carte fictive', secondes=2.5)
    Q.poser(banc.config['state_dir'], etape='pret', modele='q35-4', essais={'q35-4': essai})
    p.reload()
    p.wait_for_selector('.ac129 button:has-text("Entraîner cette nuit")', timeout=20000 * f)
    s.capture(Path(banc.sortie) / 'P130a-entrainer.png')
    ident = p.locator('.ac129 input[name=version]').first.get_attribute('value')
    # Fin d'un entraînement, états simulés : aucune carte, aucun calcul dans le banc.
    d = Path(banc.config['state_dir']) / 'atelier129' / ident
    private_json(d / 'scores.json', dict(avant=2.4, apres=0.3))
    private_json(d / 'etat.json', dict(phase='termine', modele='axh-cabinet-' + ident))
    s.aller('/modele-cabinet?version=' + ident)
    p.wait_for_selector('.ac129 button:has-text("Comparer avec le texte de référence")', timeout=20000 * f)
    verifier(p.locator('.ac129 button:has-text("Utiliser mon IA dans AxiorHub")').count() == 0, 'P130a : mise en service sans comparaison')
    private_json(d / 'comparaison130.json', dict(modele='axh-cabinet-' + ident, numero=0, empreinte=''))   # comparaison faite, état simulé
    p.reload()
    p.wait_for_selector('.ac129 button:has-text("Utiliser mon IA dans AxiorHub")', timeout=20000 * f)
    verifier('inventer une réponse' in p.locator('.ac129').first.inner_text(), 'P130a : mise en garde absente')
    s.capture(Path(banc.sortie) / 'P130a-utiliser.png')
    _sombre(banc, s, 'P130a-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P130a : défilement horizontal, IA terminée (380 px)')
    p.locator('.ac129 a:has-text("Entraîner une nouvelle IA")').click()
    p.wait_for_selector('.ac129 button:has-text("Voir ce qui sera appris")', timeout=20000 * f)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P130a : défilement horizontal, accueil (380 px)')
    s.capture(Path(banc.sortie) / 'P130a-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    p.locator('.ac129 a:has-text("Réglages avancés")').click()
    p.wait_for_selector('.ac129 h2:has-text("Choisir les sources")', timeout=20000 * f)
    s.capture(Path(banc.sortie) / 'P130a-avance.png')
    s.propre('Mon IA entraînée sur mes données')
    verifier(banc.modele.nombre() == 0, 'P130a : le modèle a été appelé')


def p131a_pieces(banc, s):
    """5.6.131 : « Vérifier dans les pièces » (extraits exacts, dates divergentes signalées, abstention) et « Pénal sensible » sans Ollama local."""
    from agent.index import DocumentIndex
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    index = DocumentIndex(banc.config['state_dir'], rag={'enabled': False})
    try:
        for nom, texte in (('p131-1.txt', 'Le solde exigible de la facture fictive F2026-031 est de 9 157 euros au 1er mars 2026.'),
                           ('p131-2.txt', 'Le solde exigible de la facture fictive F2026-031 est de 9 400 euros au 01/03/2026.')):
            index.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', nom, 'v1', '', texte, ''))
            index.put_source('DOS-001', nom, texte, 'v1')
        index.db.commit()
    finally:
        index.db.close()

    def chercher(question):
        p.locator('.ac129 select[name=affaire]').select_option('DOS-001')
        p.fill('.ac129 input[name=question]', question)
        p.locator('.ac129 button:has-text("Rechercher les passages")').click()
        p.wait_for_selector('.ac129 section h2', timeout=20000 * f)
        return p.locator('.ac129').first.inner_text()

    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/modele-cabinet?vue=pieces131')
    texte = chercher('solde exigible de la facture')
    verifier('9 157 euros' in texte and '9 400 euros' in texte, 'P131a : extraits exacts absents : %r' % texte[:400])
    verifier('Plusieurs dates ou montants distincts' in texte, 'P131a : montants divergents non signalés')
    s.capture(Path(banc.sortie) / 'P131a-pieces.png')
    verifier('Aucun extrait assez précis' in chercher('subrogation du transporteur maritime'), 'P131a : réponse sans source')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P131a : défilement horizontal (380 px)')
    s.capture(Path(banc.sortie) / 'P131a-pieces-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    from unittest.mock import patch
    from agent import penal130
    with patch.object(penal130, 'catalogue', return_value={'modele-fictif:latest': 'a' * 64}):
        s.aller('/modele-cabinet?vue=penal')
        p.wait_for_selector('.ac129 button:has-text("Tester sur le cas fictif")', timeout=20000 * f)
        s.capture(Path(banc.sortie) / 'P131a-penal.png')
    s.propre('vérifier dans les pièces')
    verifier(banc.modele.nombre() == 0, 'P131a : le modèle a été appelé')


def p130n_seances(banc, s):
    """Haiku et Hector AI (lot NS) : service SIMULÉ en local (``tests/faux_ia_juridique56130.py``), jamais un vrai site ; navigateur supervisé
    lancé sans fenêtre, comme pour P113o."""
    import os
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tests'))
    from faux_ia_juridique56130 import FauxService
    from agent import integrations56129 as IG, membres5650, navigateur5673 as nv, seances56130 as S
    service = FauxService(connecte=False)
    anciens = {k: os.environ.get(k) for k in (S.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI')}
    os.environ[S.ESSAI_ENV], os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = service.url, '1'
    disponible, nv._MANAGER = nv.available, None
    nv.available = lambda auth=None: True          # le banc joue le poste de l'avocat
    try:
        _p130n(banc, s, service, IG, membres5650)
    finally:
        if nv._MANAGER is not None:
            nv._MANAGER.close_browser()
        nv._MANAGER, nv.available = None, disponible
        membres5650.set_reserve(banc.config['state_dir'], 'DOS-002', [])
        for k, v in anciens.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        service.arreter()


def _p130n(banc, s, service, IG, membres5650):
    from parcours_delai import facteur
    f = facteur()
    p = s.page

    def demandes():
        with banc.desk() as d:
            return [dict(r) for r in d.db.execute('SELECT * FROM seances56130_demandes ORDER BY id')]

    def preparer(question):
        p.locator('#seances56130 select[name=dossier]').first.select_option('DOS-001')
        p.fill('#seances56130 textarea[name=question]', question)
        p.click('#seances56130 button:has-text("Préparer")')
        p.wait_for_selector('.se130-demande[data-etat=a_autoriser] .se130-texte', timeout=20000 * f)

    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/navigateur')
    verifier(p.locator('#seances56130').count() == 0, 'P130n : carte affichée sans service activé')
    with banc.desk() as d:
        IG.accepter(d, 'cabinet', 'administrateur', 'haiku', IG.empreinte_conditions('haiku'), True)
    membres5650.set_reserve(banc.config['state_dir'], 'DOS-002', ['cabinet'])
    s.aller('/navigateur')
    options = p.eval_on_selector_all('#seances56130 select[name=dossier] option', 'os => os.map(o => o.value)')
    verifier('DOS-001' in options and 'DOS-002' not in options, 'P130n : dossiers proposés : %s' % options)
    verifier(p.locator('#seances56130 select[name=service] option').count() == 1, 'P130n : service non activé proposé')

    preparer('Question refusée ?')
    p.click('.se130-demande[data-etat=a_autoriser] button:has-text("Refuser")')
    p.wait_for_selector('.se130-demande[data-etat=refusee]', state='attached', timeout=20000 * f)
    preparer('Quel est le délai fictif pour DURAND ?')
    texte = p.inner_text('.se130-demande[data-etat=a_autoriser] .se130-texte')
    verifier('délai fictif' in texte and 'DURAND' not in texte, 'P130n : nom du dossier non remplacé : %r' % texte)
    s.capture(Path(banc.sortie) / 'P130n-autoriser.png')
    verifier(not service.envois, 'P130n : une demande est partie sans accord')

    p.click('.se130-demande[data-etat=a_autoriser] button:has-text("Autoriser cet envoi")')
    reprendre = '#n5673 button:has-text("Reprendre"):not([disabled])'
    p.wait_for_selector('#n5673 :text("Ouvrez une nouvelle conversation")', timeout=60000 * f)
    s.capture(Path(banc.sortie) / 'P130n-main.png')
    p.click(reprendre)                                                     # l'avocat a oublié de se connecter : la main lui est rendue
    p.wait_for_selector('#n5673 :text("Connectez-vous à Haiku")', timeout=30000 * f)
    verifier(not service.envois, 'P130n : demande écrite sur la page de connexion')
    service.connecte = True                                                # l'avocat se connecte dans la fenêtre du navigateur
    from agent import navigateur5673 as nv
    nv.Tab(nv._MANAGER.browser.cdp).navigate(service.url)
    p.wait_for_timeout(1000)
    p.click(reprendre)
    p.wait_for_selector('.se130-demande[data-etat=a_relire] textarea', timeout=90000 * f)
    verifier(service.envois == [texte], 'P130n : envoi différent du texte montré, ou répété : %r' % service.envois)
    reponse = p.input_value('.se130-demande[data-etat=a_relire] textarea')
    verifier(reponse.strip() == 'Le délai fictif est de cinq ans.\nSource fictive à vérifier.', 'P130n : réponse relevée : %r' % reponse)
    s.capture(Path(banc.sortie) / 'P130n-relire.png')
    _sombre(banc, s, 'P130n-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P130n : défilement horizontal (380 px)')
    p.locator('#seances56130').scroll_into_view_if_needed()
    s.capture(Path(banc.sortie) / 'P130n-380.png')
    p.fill('.se130-demande[data-etat=a_relire] textarea', reponse + '\nRelu.')
    p.click('.se130-demande[data-etat=a_relire] button:has-text("Ranger dans le dossier")')
    p.wait_for_selector('.se130-demande[data-etat=rangee]', state='attached', timeout=20000 * f)
    verifier([x['etat'] for x in demandes()] == ['refusee', 'rangee'], 'P130n : états : %s' % [x['etat'] for x in demandes()])
    with banc.desk() as d:
        notes = [dict(r) for r in d.db.execute("SELECT * FROM notes56113 WHERE dossier='DOS-001'")]
    verifier(any('Haiku' in str(n) and 'Relu.' in str(n) for n in notes), 'P130n : note du dossier absente')
    s.propre('Haiku et Hector AI')


PARCOURS = (('P130a', 'Paramètres › Mon IA entraînée sur mes données : cinq étapes, dossier relu, entraînement, mise en service (1 280 et 380 px)',
             p130a_atelier),
            ('P131a', 'Mon IA › Vérifier dans les pièces : extraits exacts, montants divergents, abstention ; Pénal sensible (1 280 et 380 px)', p131a_pieces),
            ('P130n', 'Navigateur supervisé › Haiku (site simulé) : texte montré, refus, accord, connexion par l’avocat, un seul envoi, réponse relue puis rangée',
             p130n_seances))
