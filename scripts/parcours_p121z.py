"""5.6.121 (lot RR) : parcours P121z du banc ``scripts/parcours-navigateur.py`` — « Réponse rapide » dans le panneau de l'assistant.

Vrai navigateur, données fictives (DURAND, MARTIN, DOS-001, example.test), aucun service réel : faux modèle LOCAL qui écrit en flux sur
l'adresse de bouclage (``tests/faux_flux56121``). Déroulé :
- rangée d'envoi : bouton « Réponse rapide (Ctrl+Maj+Entrée) » (icône seule, aria-label et title) juste à gauche d'« Envoyer
  l'instruction », la roue crantée juste avant ce groupe ;
- question dans le dossier DOS-001, « Réponse rapide » : le premier mot apparaît en moins d'une seconde (mesuré dans la page, du clic au
  premier mot), la réponse s'écrit dans le fil du panneau, « Réponse rapide, à vérifier » et le modèle utilisé sous la réponse ; le
  faux modèle reçoit la question et la fiche résumée du dossier, AUCUNE mission n'est créée ;
- Ctrl+Maj+Entrée dans l'instruction : réponse rapide (pas de mission) ;
- « Arrêter » au milieu : plus rien n'arrive et le faux modèle voit la connexion coupée ;
- « Approfondir » : la même demande part par l'envoi normal (mission : même instruction, même dossier) ;
- modèle local injoignable : refus lisible dans la carte, « Approfondir » proposé ;
- 390 px : rangée d'envoi sur une ligne, « Réponse rapide » collée à « Envoyer », aucun défilement horizontal ; mode sombre.
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours. Captures : P121z-reponse.png, P121z-390.png,
P121z-sombre.png.
"""
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
QUESTION = 'Où en est le dossier DURAND ?'      # 5.6.135 : une question de fait ; une règle sans texte lu est désormais retirée de la réponse
REPONSE = ('Le dossier DURAND est ouvert ; le jugement figure parmi les documents.\n\n'
           'Vérifiez la date de signification au dossier.')
LONGUE = ' '.join('Point fictif MARTIN à vérifier dans le dossier.'.split() * 40)


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _ouvrir(p):
    if p.locator('#ws-ai-dock:not([hidden])').count() == 0:
        p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #ws-ai-rapide')


def _carte(p, rang=0):
    return p.locator('#ws-ai-history .rr121-carte').nth(rang)


def _etat_carte(p, etats, delai):
    p.wait_for_function("(e) => { const c = document.querySelector('#ws-ai-history .rr121-carte'); return c && e.indexOf(c.getAttribute('data-rr121-etat')) >= 0; }",
                        arg=list(etats), timeout=delai)


def _texte(p):
    return p.evaluate("() => { const c = document.querySelector('#ws-ai-history .rr121-carte [data-rr121-texte]'); return c ? c.textContent : ''; }")


def p121z_rapide(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_flux56121 import FauxFlux
    from parcours_p119w import UNE_LIGNE
    import parcours_p109h as H
    faux = FauxFlux(texte=REPONSE, delai_premier=0.05, delai=0.02)
    from agent.common import private_json
    ancien = dict(banc.config['ollama'])
    banc.config['ollama'] = dict(ancien, url=faux.url)
    private_json(banc.config_path, banc.config)
    f = _facteur()
    missions = []
    arrete = False
    try:
        p = s.page
        p.on('request', lambda r: missions.append(r) if r.url.endswith('/api440/m567/mission/create') and r.method == 'POST' else None)
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.emulate_media(color_scheme='light')
        s.connecter()
        s.aller('/dossiers')
        _ouvrir(p)
        # ---------------------------------------------------------------- 1. bouton juste à gauche d'Envoyer
        b = p.locator('#ws-ai-rapide')
        verifier(b.count() == 1, 'bouton « Réponse rapide » absent')
        verifier(b.get_attribute('aria-label') == 'Réponse rapide (Ctrl+Maj+Entrée)', 'aria-label : %r' % b.get_attribute('aria-label'))
        verifier(b.get_attribute('title') == 'Réponse rapide (Ctrl+Maj+Entrée)', 'title : %r' % b.get_attribute('title'))
        verifier(p.locator('#ws-ai-rapide svg').count() == 1 and not p.inner_text('#ws-ai-rapide').strip(), 'le bouton n’est pas une icône seule')
        voisins = p.evaluate("() => [...document.querySelector('#ws-ai-rapide').parentElement.children].filter(n => n.getClientRects().length).map(n => n.id || n.className)")
        i = voisins.index('ws-ai-rapide')
        verifier(voisins[i + 1:i + 2] == ['ws-ai-send'], '« Réponse rapide » n’est pas juste à gauche d’« Envoyer » : %r' % voisins)
        verifier('ws-ai-forcer' not in voisins or [v for v in voisins if v != 'ws-ai-employe'].index('ws-ai-forcer') == i - 1 - voisins.count('ws-ai-employe'), 'la roue n’est pas juste avant le groupe : %r' % voisins)
        ligne = p.evaluate(UNE_LIGNE, '#ws-ai-dock .ws-ai-sendrow')
        verifier(ligne['ok'], 'rangée d’envoi sur plusieurs lignes à 1920 px : %s' % ligne)
        p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 1', timeout=15000 * f)
        p.select_option('#ws-ai-matter', 'DOS-001')
        travaux = len(banc.travaux())
        s.propre('volet ouvert, bouton Réponse rapide')

        # ---------------------------------------------------------------- 2. réponse rapide en direct, premier mot < 1 s, aucune mission
        p.fill('#ws-ai-question', QUESTION)
        b.click()
        p.wait_for_function("() => { const c = document.querySelector('#ws-ai-history .rr121-carte'); return c && c.hasAttribute('data-rr121-premier-mot-ms'); }",
                            timeout=10000 * f)
        premier = int(_carte(p).get_attribute('data-rr121-premier-mot-ms'))
        print('P121z : premier mot affiché en %d ms (faux modèle local du banc)' % premier, flush=True)
        verifier(premier < 1000 * f, 'premier mot en %d ms (1 s au plus)' % premier)
        _etat_carte(p, ('termine',), 15000 * f)
        verifier(_texte(p) == REPONSE, 'réponse incomplète : %r' % _texte(p)[:200])
        mention = _carte(p).locator('.rr121-mention').inner_text()
        verifier('Réponse rapide, à vérifier' in mention and 'banc-local' in mention, 'mention ou modèle absents : %r' % mention)
        verifier(QUESTION in _carte(p).locator('.rr121-question').inner_text(), 'question absente de la carte')
        verifier(p.input_value('#ws-ai-question') == '', 'l’instruction n’a pas été vidée après la réponse rapide')
        charge = json.loads(faux.requetes[-1]['messages'][-1]['content'])
        verifier(charge.get('question') == QUESTION and (charge.get('dossier') or {}).get('dossier') == 'DOS-001', 'contexte transmis : %r' % charge)
        verifier(faux.requetes[-1].get('stream') is True and 'tools' not in faux.requetes[-1], 'requête au modèle : %r' % {k: v for k, v in faux.requetes[-1].items() if k != 'messages'})
        verifier(not missions, 'une mission a été créée par la réponse rapide')
        verifier(len(banc.travaux()) == travaux, 'un travail a été mis en file par la réponse rapide')
        s.capture(Path(banc.sortie) / 'P121z-reponse.png')
        s.propre('réponse rapide terminée')

        # ---------------------------------------------------------------- 3. Ctrl+Maj+Entrée : réponse rapide, pas de mission
        n = p.locator('#ws-ai-history .rr121-carte').count()
        p.fill('#ws-ai-question', 'Question fictive MARTIN par le clavier ?')
        p.focus('#ws-ai-question')
        p.keyboard.press('Control+Shift+Enter')
        p.wait_for_function('(n) => document.querySelectorAll("#ws-ai-history .rr121-carte").length > n', arg=n, timeout=10000 * f)
        _etat_carte(p, ('termine',), 15000 * f)
        p.wait_for_timeout(300)
        verifier(not missions, 'Ctrl+Maj+Entrée a créé une mission')
        verifier('MARTIN par le clavier' in _carte(p).locator('.rr121-question').inner_text(), 'carte du raccourci clavier absente')

        # ---------------------------------------------------------------- 4. Arrêter au milieu
        faux.texte, faux.delai = LONGUE, 0.03
        p.fill('#ws-ai-question', 'Résume le dossier fictif DOS-001.')
        b.click()
        p.wait_for_function("() => (document.querySelector('#ws-ai-history .rr121-carte [data-rr121-texte]') || {}).textContent.length > 60", timeout=10000 * f)
        _carte(p).locator('[data-rr121="arreter"]').click()
        p.wait_for_function("() => document.querySelector('#ws-ai-history .rr121-carte').getAttribute('data-rr121-arret') === 'fait'", timeout=5000 * f)
        apres = len(_texte(p))
        p.wait_for_timeout(800)
        verifier(len(_texte(p)) == apres and apres < len(LONGUE), 'le texte grandit encore après « Arrêter »')
        verifier(_carte(p).locator('[data-rr121="arreter"]').is_hidden(), '« Arrêter » encore visible après l’arrêt')
        fin = time.monotonic() + 5 * f
        while not faux.coupures and time.monotonic() < fin:
            p.wait_for_timeout(100)
        verifier(faux.coupures, 'le faux modèle n’a pas vu la connexion coupée')
        s.propre('réponse rapide arrêtée')

        # ---------------------------------------------------------------- 5. Approfondir : même demande en mission complète
        premiere = p.locator('#ws-ai-history .rr121-carte', has_text=QUESTION).first
        p.select_option('#ws-ai-matter', '')                  # autre choix entre-temps : « Approfondir » reprend le dossier de la question
        with p.expect_request(lambda r: r.url.endswith('/api440/m567/mission/create') and r.method == 'POST', timeout=15000 * f) as req:
            premiere.locator('[data-rr121="approfondir"]').click()
        corps = req.value.post_data_json or {}
        verifier(corps.get('instruction') == QUESTION, 'instruction de la mission : %r' % corps.get('instruction'))
        verifier(corps.get('matter') == 'DOS-001', 'dossier de la mission : %r' % corps.get('matter'))
        verifier(premiere.get_attribute('data-rr121-approfondi') == '1', 'carte non marquée « approfondie »')
        p.wait_for_function("() => { const c = document.querySelector('#ws-ai-current .mission567-card'); return !!c; }", timeout=15000 * f)
        verifier(len(missions) == 1, '« Approfondir » a créé %d mission(s)' % len(missions))
        s.propre('Approfondir')

        # ---------------------------------------------------------------- 6. modèle injoignable : refus lisible
        faux.arreter()
        arrete = True
        p.fill('#ws-ai-question', 'Question fictive KERVILAC sans modèle ?')
        b.click()
        _etat_carte(p, ('indisponible', 'occupe', 'erreur'), 15000 * f)
        etat = _carte(p).locator('.rr121-etat').inner_text()
        verifier('ne répond pas' in etat and 'Approfondir' in etat, 'refus peu lisible : %r' % etat)
        verifier(_carte(p).locator('[data-rr121="approfondir"]').is_visible(), '« Approfondir » absent du refus')
        s.propre('modèle injoignable')

        # ---------------------------------------------------------------- 7. 390 px et mode sombre
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(500 * f)
        ligne = p.evaluate(UNE_LIGNE, '#ws-ai-dock .ws-ai-sendrow')
        verifier(ligne['ok'], 'rangée d’envoi sur plusieurs lignes à 390 px : %s' % ligne)
        ecart = p.evaluate("() => document.querySelector('#ws-ai-send').getBoundingClientRect().left - document.querySelector('#ws-ai-rapide').getBoundingClientRect().right")
        verifier(-1 <= ecart <= 12, '« Réponse rapide » n’est pas collée à « Envoyer » à 390 px (écart %s px)' % ecart)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px')
        H._visible(p, '#ws-ai-rapide', 'volet à 390 px')
        H._visible(p, '#ws-ai-send', 'volet à 390 px')
        p.locator('#ws-ai-dock').screenshot(path=str(Path(banc.sortie) / 'P121z-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.evaluate("() => { try { localStorage.setItem('axiorhub-theme-v320', 'dark'); } catch (e) {} }")
        p.emulate_media(color_scheme='dark')
        s.aller('/dossiers')
        _ouvrir(p)
        H._visible(p, '#ws-ai-rapide', 'volet sombre')
        p.locator('#ws-ai-dock').screenshot(path=str(Path(banc.sortie) / 'P121z-sombre.png'))
        p.evaluate("() => { try { localStorage.removeItem('axiorhub-theme-v320'); } catch (e) {} }")
        p.emulate_media(color_scheme='light')
        s.propre('P121z')
    finally:
        banc.config['ollama'] = ancien
        private_json(banc.config_path, banc.config)
        if not arrete:
            faux.arreter()


PARCOURS = (('P121z', 'Panneau de l’assistant : « Réponse rapide » — bouton à gauche d’Envoyer, premier mot < 1 s, réponse en direct dans le fil '
                      'avec « à vérifier » et le modèle, aucune mission, Ctrl+Maj+Entrée, Arrêter, Approfondir (mission), refus lisible, 390 px, sombre',
             p121z_rapide),)
