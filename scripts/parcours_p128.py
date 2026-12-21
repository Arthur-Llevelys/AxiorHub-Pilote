"""5.6.128 (P16, P17, P18) : parcours P128m du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Fausse messagerie IMAP du parcours P106r, faux modèle LOCAL du banc (``tests/faux_flux56121``). Déroulé :
- P16 : « Traduire » sur l'en-tête du courriel ouvert : la traduction s'affiche dans un panneau sous l'en-tête, l'original reste affiché ;
  la route de traduction est servie dans la page (réponse figée : le serveur est couvert par les tests unitaires) ;
- P17 : courriel fictif en anglais britannique ; « Rédiger la réponse » : la langue retenue est dite (« Réponse en anglais britannique
  (langue du courriel reçu) ») et la consigne envoyée au modèle demande British English ; « Espagnol » puis « Recommencer » : la consigne
  passe à l'espagnol ; « Traduire le projet » : la traduction est montrée, le projet ne change qu'avec « Insérer à la place du projet » ;
- P18 (1600 px) : poignées entre dossiers et liste et entre liste et lecture ; flèches au clavier : la liste s'élargit, la largeur est
  gardée après rechargement ; double clic : largeur par défaut ; la lecture garde au moins 360 px ; « Aperçu à droite » : la lecture se
  rétrécit au lieu d'être recouverte.
Rien n'est enregistré ni envoyé. Captures : P128m-traduction.png, P128m-langue.png, P128m-colonnes.png, P128m-apercu.png.
"""
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
ANGLAIS = ('Dear Sir,\r\nThank you for your letter. We would like to organise a meeting at our centre next week to discuss the file '
           'of Mr DURAND (fictitious).\r\nKind regards,\r\nJohn FICTIF\r\n')
TRADUCTION = {'traduction': 'Monsieur,\n\nNous vous remercions de votre lettre (traduction fictive du banc).', 'cible': 'fr', 'libelle': 'Français',
              'source': 'en-GB', 'source_libelle': 'Anglais britannique', 'limites': []}


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _courriel():
    lignes = ['From: John FICTIF <john@example.test>', 'To: cabinet@example.test', 'Subject: Meeting about the DURAND file (fictitious)',
              'Message-ID: <p128-1@example.test>', 'Date: Mon, 14 Dec 2026 09:00:00 +0100', 'MIME-Version: 1.0',
              'Content-Type: text/plain; charset=utf-8']
    return ('\r\n'.join(lignes) + '\r\n\r\n' + ANGLAIS).encode('utf-8')


def _consigne(faux):
    return str(faux.requetes[-1]['messages'][0]['content']) if faux.requetes else ''


def _largeur(p, sel):
    return p.evaluate("(s) => { const n = document.querySelector(s); return n ? n.getBoundingClientRect().width : 0; }", sel)


def p128m_messagerie(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    from parcours_p106r import preparer, restaurer
    from parcours_p127 import _courriel_mc
    from faux_flux56121 import FauxFlux
    from agent.common import private_json
    serveur = preparer(banc)
    serveur.ajouter('INBOX', _courriel(), set())
    uid_pieces = serveur.ajouter('INBOX', _courriel_mc(28), set())
    faux = FauxFlux(texte='Dear Mr FICTIF,\n\nThank you for your letter.\n\nKind regards,', delai_premier=0.02, delai=0.01)
    ancien = dict(banc.config['ollama'])
    banc.config['ollama'] = dict(ancien, url=faux.url)
    private_json(banc.config_path, banc.config)
    f = _facteur()
    gestes = []
    try:
        p = s.page
        p.on('request', lambda r: gestes.append(r.url) if any(x in r.url for x in ('/m5628/brouillon', '/m5628/envoyer', '/m5625/boite/repondre')) else None)
        p.route('**/m56121/redaction/traduire', lambda route: route.fulfill(status=200, content_type='application/json', body=json.dumps(TRADUCTION)))
        p.set_viewport_size({'width': 1600, 'height': 950})
        s.connecter()
        s.aller('/courriels')
        p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000 * f)
        p.locator('#bx5625-rows .ax-row[data-uid]', has_text='Meeting about the DURAND file').first.click()
        # ---------------------------------------------------------------- P16 : traduire le courriel reçu
        bouton = p.locator('#bx5625-panel [data-tr128]')
        bouton.wait_for(state='visible', timeout=15000 * f)
        p.locator('#bx5625-panel select.tr128-langue').first.select_option('fr')
        bouton.click()
        panneau = p.locator('#bx5625-panel .tr128-panneau:not([hidden])').first
        panneau.wait_for(state='visible', timeout=10000 * f)
        verifier('traduction fictive du banc' in panneau.inner_text(), 'traduction absente du panneau')
        verifier('Thank you for your letter' in p.locator('#bx5625-panel').inner_text(), 'l’original n’est plus affiché')
        s.capture(Path(banc.sortie) / 'P128m-traduction.png')
        panneau.locator('button:has-text("Fermer la traduction")').click()
        # ---------------------------------------------------------------- P17 : réponse dans la langue reçue
        ouvrir = p.locator('#bx5625-panel [data-rd121-ouvrir]')
        ouvrir.wait_for(state='attached', timeout=15000 * f)
        if ouvrir.get_attribute('data-q116') == 'rediger':
            p.locator('#bx5625-panel [data-q116="repondre-menu"]').click()
        ouvrir.wait_for(state='visible', timeout=5000 * f)
        ouvrir.click()
        zone = p.locator('[data-rd121-zone]')
        zone.wait_for(state='visible', timeout=15000 * f)
        verifier(zone.locator('#rd128-langue').count() == 1, 'choix « Langue de la réponse » absent')
        zone.locator('[data-rd121="rediger"]').click()
        p.wait_for_function("() => /Réponse en anglais britannique/.test((document.querySelector('.rd128-info') || {}).textContent || '')",
                            timeout=15000 * f)
        verifier('langue du courriel reçu' in zone.locator('.rd128-info').inner_text(), 'origine de la langue non dite')
        p.wait_for_function("() => { const c = document.querySelector('[data-rd121-texte]'); return c && /Kind regards/.test(c.innerText); }",
                            timeout=15000 * f)
        verifier('British English' in _consigne(faux), 'consigne sans langue anglaise : %r' % _consigne(faux)[-300:])
        verifier('Écris seulement le corps du message, en français' not in _consigne(faux), 'la consigne impose encore le français')
        s.capture(Path(banc.sortie) / 'P128m-langue.png')
        p.wait_for_function("() => document.querySelector('[data-rd121-zone]').getAttribute('data-rd121-etat') !== 'ecriture'", timeout=15000 * f)
        n_avant = len(faux.requetes)
        zone.locator('#rd128-langue').select_option('es')
        zone.locator('[data-rd121="recommencer"]').click()
        p.wait_for_function("() => /Réponse en espagnol \\(choisie\\)/.test((document.querySelector('.rd128-info') || {}).textContent || '')",
                            timeout=15000 * f)
        fin = time.monotonic() + 10 * f
        while len(faux.requetes) <= n_avant and time.monotonic() < fin:   # la langue s'affiche avant que la requête parte au modèle
            time.sleep(0.05)
        verifier('español' in _consigne(faux), 'la langue choisie n’est pas transmise au modèle : %r' % _consigne(faux)[-300:])
        p.wait_for_function("() => document.querySelector('[data-rd121-zone]').getAttribute('data-rd121-etat') !== 'ecriture'", timeout=15000 * f)
        # ---------------------------------------------------------------- P16 : traduire le projet, insertion au choix
        avant = p.evaluate("() => document.querySelector('[data-rd121-texte]').innerText")
        zone.locator('[data-rd128="traduire"]').click()
        tp = zone.locator('.tr128-panneau:not([hidden])')
        tp.wait_for(state='visible', timeout=10000 * f)
        verifier(p.evaluate("() => document.querySelector('[data-rd121-texte]').innerText") == avant, 'le projet a changé sans « Insérer »')
        tp.locator('button:has-text("Insérer à la place du projet")').click()
        p.wait_for_function("() => /traduction fictive du banc/.test(document.querySelector('[data-rd121-texte]').innerText)", timeout=5000 * f)
        # ---------------------------------------------------------------- P18 : colonnes
        box = '#bx5625.bx56106'
        etat = p.evaluate("""() => { const b = document.querySelector('#bx5625'); if (!b) return 'pas de #bx5625';
            return {classes: b.className, attr: b.getAttribute('data-bx128'), largeur: window.innerWidth, script: !!window.axh56128Traduire,
                    poignees: Array.from(b.querySelectorAll('.bx128-poignee')).map(h => [h.getAttribute('data-bx128'), h.hidden, h.style.left,
                      JSON.stringify(h.getBoundingClientRect())])}; }""")
        verifier(p.locator(box + ' .bx128-poignee[data-bx128="dossiers"]').is_visible(), 'poignée dossiers/liste absente : %r' % (etat,))
        poignee = p.locator(box + ' .bx128-poignee[data-bx128="liste"]')
        verifier(poignee.is_visible(), 'poignée liste/lecture absente')
        w0 = _largeur(p, box + ' .bx5625-rows')
        poignee.focus()
        p.keyboard.press('ArrowRight')
        p.keyboard.press('Shift+ArrowRight')
        p.wait_for_timeout(200)
        w1 = _largeur(p, box + ' .bx5625-rows')
        verifier(w1 >= w0 + 60, 'la liste ne s’élargit pas au clavier (%d → %d)' % (w0, w1))
        verifier(_largeur(p, box + ' .bx5625-panel') >= 360, 'la lecture passe sous 360 px')
        garde = json.loads(p.evaluate("() => localStorage.getItem('axh128:colonnes') || '{}'"))
        verifier(abs(garde.get('liste', 0) - w1) <= 2, 'largeur non gardée : %r' % garde)
        s.capture(Path(banc.sortie) / 'P128m-colonnes.png')
        p.reload()
        p.wait_for_selector(box + ' .bx128-poignee[data-bx128="liste"]', state='attached', timeout=15000 * f)
        w2 = _largeur(p, box + ' .bx5625-rows')
        verifier(abs(w2 - w1) <= 2, 'largeur perdue au rechargement (%d au lieu de %d)' % (w2, w1))
        p.locator(box + ' .bx128-poignee[data-bx128="liste"]').dblclick()
        p.wait_for_timeout(200)
        verifier('liste' not in json.loads(p.evaluate("() => localStorage.getItem('axh128:colonnes') || '{}'")), 'double clic sans retour au défaut')
        # ---------------------------------------------------------------- P18 : l'aperçu à droite réserve sa place
        p.wait_for_selector('#bx5625-rows .ax-row[data-uid="%s"]' % uid_pieces, timeout=15000 * f)
        p.locator('#bx5625-rows .ax-row[data-uid="%s"]' % uid_pieces).click()
        p.wait_for_selector('#bx5625-panel .lx56106 [data-mc127-droite]', timeout=15000 * f)
        p.locator('#bx5625-panel .lx56106 [data-mc127-droite]').first.click()
        p.wait_for_selector('#bx5625-panel .mc127-droite .p109-apercu:not([hidden])', timeout=10000 * f)
        p.wait_for_timeout(400)
        recouvre = p.evaluate("""() => { const a = document.querySelector('.mc127-droite .p109-apercu').getBoundingClientRect();
            const l = document.querySelector('#bx5625 .bx5625-panel').getBoundingClientRect(); return l.right - a.left; }""")
        verifier(recouvre <= 2, 'l’aperçu recouvre la lecture de %d px' % recouvre)
        lecture = _largeur(p, box + ' .bx5625-panel')
        verifier(lecture >= 355, 'la lecture est écrasée par l’aperçu à droite (%d px)' % lecture)
        verifier(p.locator('.bx128-poignee[data-bx128="apercu"]').is_visible(), 'poignée de l’aperçu absente')
        s.capture(Path(banc.sortie) / 'P128m-apercu.png')
        verifier(not gestes, 'enregistrement ou envoi sans geste : %r' % gestes)
    finally:
        banc.config['ollama'] = ancien
        private_json(banc.config_path, banc.config)
        faux.arreter()
        restaurer(banc)


PARCOURS = (('P128m', 'Courriels : réponse dans la langue du courriel reçu, langue choisie, « Traduire » le courriel et le projet, '
                      'colonnes redimensionnables gardées, aperçu à droite sans recouvrement', p128m_messagerie),)
