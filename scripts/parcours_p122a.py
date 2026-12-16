"""5.6.122 (lot AGD) : parcours P122a du banc ``scripts/parcours-navigateur.py`` — « inscris dans mon agenda … » depuis le panneau.

Vrai navigateur, données fictives (DURAND, MARTIN, ZORVAL, DOS-001, example.test), aucun service réel, aucun modèle appelé pour
l'inscription. Déroulé :
- la demande de l'avocat (signalement du 2026-12-13, noms remplacés) envoyée par « Envoyer » : AUCUNE mission, aucune réponse rapide ; une
  carte compacte « Événement à inscrire » (titre tiré de la demande, date proposée, heure, durée, agenda local, mention « à vérifier ») ;
- « Inscrire dans l'agenda » : événement enregistré (Agenda personnel), résumé « ✓ Inscrit », suites proposées (courriel, lettre
  recommandée, frais à refacturer) ; une suite met sa demande dans la zone de saisie sans rien envoyer ;
- « Annuler l'inscription » : événement annulé (conservé dans l'historique) ;
- Ctrl+Entrée sur « Ajoute un rendez-vous avec M. MARTIN demain à 10 h 30 dans mon agenda » : carte (demain, 10:30) ; « Ce n'est pas une
  inscription » : la demande part en mission, comme d'habitude ;
- une QUESTION sur l'agenda (« Qu'ai-je dans mon agenda demain ? ») part en mission, sans carte ; dans le volet, accord, dossier et
  échanges de la carte de mission sont repliés sous « Détails de la mission » (5.6.122, lot assistant ; « Prendre en charge » reste visible) ;
- 390 px : la carte tient sans défilement horizontal.
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours. Captures : P122a-carte.png, P122a-inscrit.png,
P122a-390.png.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
DEMANDE = ("inscrire dans mon agenda l'évenement d'envoyer les pièces à Mme DURAND par e mail et voie postale en LRAR en refacturant les "
           "frais postaux (11 € ) au client (ZORVAL) via invoice ninja. Mme DURAND : 1 rue de l'Exemple ; durand@example.test")
TITRE = 'Envoyer les pièces à Mme DURAND par e mail et voie postale en LRAR'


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
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #ws-ai-send')


def p122a_agenda(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p109h as H
    f = _facteur()
    missions, rapides, inscriptions = [], [], []
    p = s.page

    def suivre(r):
        if r.method != 'POST':
            return
        if r.url.endswith('/api440/m567/mission/create'):
            missions.append(r)
        elif '/api440/m56121/rapide/demarrer' in r.url:
            rapides.append(r)
        elif r.url.endswith('/api440/m5689/agenda/evenements'):
            inscriptions.append(r)
    p.on('request', suivre)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='light')
    s.connecter()
    s.aller('/dossiers')
    _ouvrir(p)
    travaux = len(banc.travaux())

    # ---------------------------------------------------------------- 1. la demande de l'avocat : carte, aucune mission
    p.fill('#ws-ai-question', DEMANDE)
    p.click('#ws-ai-send')
    p.wait_for_selector('#ws-ai-history .ag122-carte[data-ag122-etat="proposition"]', timeout=10000 * f)
    carte = p.locator('#ws-ai-history .ag122-carte').first
    verifier(carte.locator('input[name="titre"]').input_value() == TITRE, 'titre proposé : %r' % carte.locator('input[name="titre"]').input_value())
    jour = carte.locator('input[name="date"]').input_value()
    verifier(len(jour) == 10 and jour[4] == '-', 'date proposée : %r' % jour)
    verifier(carte.locator('input[name="heure"]').input_value() == '09:00', 'heure proposée')
    verifier(carte.locator('select[name="calendrier"]').input_value() == 'local', 'agenda proposé')
    verifier('prochain jour ouvré' in carte.inner_text(), 'la date proposée n’est pas annoncée « à vérifier »')
    verifier(carte.locator('.ag122-suites').is_hidden(), 'les suites sont visibles avant l’inscription')
    verifier(p.input_value('#ws-ai-question') == '', 'l’instruction n’a pas été vidée')
    p.wait_for_timeout(400)
    verifier(not missions and not rapides, 'une mission ou une réponse rapide est partie : %d / %d' % (len(missions), len(rapides)))
    verifier(len(banc.travaux()) == travaux, 'un travail a été mis en file')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal')
    carte.screenshot(path=str(Path(banc.sortie) / 'P122a-carte.png'))
    s.propre('carte « Événement à inscrire »')

    # ---------------------------------------------------------------- 2. inscrire, suites, annuler
    carte.locator('[data-ag122="inscrire"]').click()
    p.wait_for_selector('#ws-ai-history .ag122-carte[data-ag122-etat="inscrit"]', timeout=10000 * f)
    verifier(len(inscriptions) == 1, 'inscriptions envoyées : %d' % len(inscriptions))
    texte = carte.inner_text()
    verifier('Inscrit' in texte and TITRE in texte and 'Agenda personnel' in texte, 'résumé de l’inscription : %r' % texte[:300])
    verifier(carte.locator('.ag122-suites').is_visible(), 'suites absentes après l’inscription')
    libelles = carte.locator('[data-ag122-suite]').all_inner_texts()
    verifier(libelles == ['Préparer le courriel', 'Préparer la lettre recommandée', 'Noter le frais à refacturer (11 €)'], 'suites : %r' % libelles)
    carte.screenshot(path=str(Path(banc.sortie) / 'P122a-inscrit.png'))
    carte.locator('[data-ag122-suite="frais"]').click()
    verifier('11 €' in p.input_value('#ws-ai-question'), 'la suite n’a pas mis sa demande dans la zone de saisie')
    p.wait_for_timeout(300)
    verifier(not missions, 'la suite a envoyé une mission sans geste')
    p.fill('#ws-ai-question', '')
    carte.locator('[data-ag122="annuler"]').click()
    p.wait_for_selector('#ws-ai-history .ag122-carte[data-ag122-etat="annule"]', timeout=10000 * f)
    verifier('annulée' in carte.inner_text(), 'annulation non dite')
    s.propre('inscription puis annulation')

    # ---------------------------------------------------------------- 3. Ctrl+Entrée, puis « Ce n'est pas une inscription »
    p.fill('#ws-ai-question', 'Ajoute un rendez-vous avec M. MARTIN demain à 10h30 dans mon agenda')
    p.focus('#ws-ai-question')
    p.keyboard.press('Control+Enter')
    p.wait_for_function('() => document.querySelectorAll("#ws-ai-history .ag122-carte").length === 2', timeout=10000 * f)
    deux = p.locator('#ws-ai-history .ag122-carte').first
    verifier(deux.locator('input[name="heure"]').input_value() == '10:30', 'heure lue')
    verifier(deux.locator('input[name="titre"]').input_value() == 'Rendez-vous avec M. MARTIN', 'titre : %r' % deux.locator('input[name="titre"]').input_value())
    verifier(not missions, 'Ctrl+Entrée a créé une mission')
    deux.locator('[data-ag122="envoyer"]').click()
    p.wait_for_function('() => document.querySelectorAll("#ws-ai-history .ag122-carte").length === 1', timeout=5000 * f)
    p.wait_for_timeout(800)
    verifier(len(missions) == 1, '« Ce n’est pas une inscription » n’a pas envoyé la demande en mission (%d)' % len(missions))

    # ---------------------------------------------------------------- 4. une question sur l'agenda part en mission ; volet compact
    p.wait_for_function('() => !document.querySelector("#ws-ai-send").disabled', timeout=30000 * f)
    p.fill('#ws-ai-question', 'Qu’ai-je dans mon agenda demain ?')
    p.click('#ws-ai-send')
    p.wait_for_timeout(800)
    verifier(len(missions) == 2, 'la question sur l’agenda n’est pas partie en mission (%d)' % len(missions))
    verifier(p.locator('#ws-ai-history .ag122-carte').count() == 1, 'une carte d’inscription est apparue pour une question')
    p.wait_for_selector('#ws-ai-dock .mission567-card[data-mission-id]', timeout=15000 * f)
    p.wait_for_timeout(1500)
    hors = p.evaluate("() => [...document.querySelectorAll('#ws-ai-dock .mission567-card[data-mission-id]')].map(c => [...c.children].filter(n => "
                      "n.matches('.n56118-echanges, .mission115-dossier-carte, .n56118-accord:not(:has(.n56118-extension, [data-accord56118=\"prendre\"]))')).length).reduce((a, b) => a + b, 0)")
    verifier(hors == 0, 'accord, dossier ou échanges hors du pli « Détails de la mission » dans le volet (%d)' % hors)

    # ---------------------------------------------------------------- 5. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px')
    p.locator('#ws-ai-dock').screenshot(path=str(Path(banc.sortie) / 'P122a-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122a')


PARCOURS = (('P122a', 'Panneau de l’assistant : « inscris dans mon agenda … » — carte « Événement à inscrire » sans mission ni modèle, '
                      'inscription, suites sans envoi, annulation, Ctrl+Entrée, « Ce n’est pas une inscription », question sur l’agenda en '
                      'mission, volet compact (« Détails de la mission »), 390 px', p122a_agenda),)
