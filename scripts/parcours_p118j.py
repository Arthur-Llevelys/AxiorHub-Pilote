"""5.6.118 (lot J, J1 et J2) : parcours P118j du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

J1 — Paramètres › IA : le modèle du banc (« banc-local », faux Ollama de bouclage) est « À tester » pour chaque groupe de tâches, dans
« Qualification des modèles par tâche » et dans le tableau « Modèles locaux et routage » ; l'administrateur clique « Mesurer sur les
cinquante cas » ; le banc exécute le travail de fond (le faux modèle répond juste, au format fermé) ; le profil affiche « Testé pour
classement et extraction », « Testé pour choix d'outil », « Testé pour rédaction d'actes », l'empreinte, la machine, le contexte réellement
testé et les limites ; aucun appel hors du banc.

J2 — Guide de démarrage : carte « Essayer avec un dossier fictif », écran de l'essai (cinq étapes « Pas encore lancé », prérequis détectés),
« Lancer l'essai » : cinq étapes réussies avec services simulés (conversion PDF simulée : aucun LibreOffice exigé sur le banc), chaque preuve
ouverte (HTTP 200, bon type), « Vérifier ma vraie connexion » (liste des modèles du faux Ollama, aucune génération), étape refaite IA en
pause, « Quitter l'essai » (retour au guide, espace d'essai conservé). Captures 1920 × 1080 et 390 px, aucun défilement horizontal.
"""
from pathlib import Path
import sys
from unittest.mock import patch

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _sans_defilement(p, lieu):
    verifier(p.evaluate(H.SANS_DEFILEMENT), '%s : défilement horizontal' % lieu)


def _envoyer(p, motif, clic, quoi, delai=30.0):
    H._nav().envoyer(p, motif, clic, quoi, delai)


def _section(p, ident):
    p.evaluate("(i) => { const s = document.getElementById(i); let d = s && s.closest('details'); while (d) { d.open = true; "
               "d = d.parentElement && d.parentElement.closest('details'); } }", ident)
    p.locator('#' + ident).scroll_into_view_if_needed()
    return p.locator('#' + ident)


def _qualification(banc, s, sortie):
    p = s.page
    s.aller('/parametres?rubrique=ia')
    sec = _section(p, 'qualification56118')
    ligne = sec.locator('tr[data-q118-modele="banc-local"]')
    verifier(ligne.count() == 1, 'modèle du banc absent de la qualification')
    texte = ligne.inner_text()
    for morceau in ('À tester pour classement et extraction', 'À tester pour choix d’outil', 'À tester pour rédaction d’actes'):
        verifier(morceau in texte, '« %s » absent avant la mesure : %r' % (morceau, texte))
    verifier('Aucun chiffre n’est annoncé avant une mesure' in sec.inner_text(), 'mention « aucun chiffre » absente')
    _section(p, 'ia5613-local')   # 5.6.122 (PT1-PT4) : carte rangée dans une section repliable
    resume = p.locator('#ia5613-local .q118-resume')
    verifier(resume.count() == 1 and 'À tester pour rédaction d’actes' in resume.inner_text(), 'qualification absente du tableau « Modèles locaux et routage »')
    _sans_defilement(p, 'Paramètres › IA avant la mesure (1920)')
    sec.screenshot(path=str(sortie / 'P118j-qualification-avant-1920.png'))
    s.propre('Qualification : modèles « À tester » (1920)')
    form = sec.locator('form.q118-form')
    form.locator('select[name="moteur"]').select_option('ollama')
    form.locator('input[name="modele"]').fill('banc-local')
    _envoyer(p, '/m56118/qualification/mesurer', lambda: form.locator('button[type=submit]').click(), 'Mesurer sur les cinquante cas')
    sec = _section(p, 'qualification56118')
    verifier('Mesure en file' in sec.inner_text(), 'mesure en file non affichée : %r' % sec.inner_text()[:600])
    avant = banc.modele.nombre()
    pris = banc.travailler(5)
    verifier(pris >= 1, 'travail de qualification non exécuté')
    travail = banc.travaux('qualification56118')
    verifier(travail and travail[-1]['status'] == 'done', 'qualification non terminée : %r' % travail)
    verifier(banc.modele.nombre() - avant >= 50, 'le faux modèle a reçu trop peu de demandes : %d' % (banc.modele.nombre() - avant))
    s.aller('/parametres?rubrique=ia')
    sec = _section(p, 'qualification56118')
    ligne = sec.locator('tr[data-q118-modele="banc-local"]')
    texte = ligne.inner_text()
    for morceau in ('Testé pour classement et extraction', 'Testé pour choix d’outil', 'Testé pour rédaction d’actes'):
        verifier(morceau in texte, '« %s » absent après la mesure : %r' % (morceau, texte))
    ligne.locator('details.q118-detail > summary').click()
    texte = ligne.inner_text()
    for morceau in ('Empreinte', 'Quantification', 'Machine', 'Contexte réellement testé', 'Jeu de cas', '50 cas fictifs', 'Limites',
                    'Rapport de la mesure (JSON)'):
        verifier(morceau in texte, '« %s » absent du profil : %r' % (morceau, texte[:1500]))
    lien = ligne.locator('a[download]').get_attribute('href')
    rep = p.request.get(banc.origine + lien)
    verifier(rep.ok and len(rep.json().get('cas') or []) == 50, 'rapport de la mesure illisible')
    _section(p, 'ia5613-local')   # 5.6.122 (PT1-PT4) : carte rangée dans une section repliable
    resume = p.locator('#ia5613-local .q118-resume')
    verifier('Testé pour rédaction d’actes' in resume.inner_text(), 'tableau « Modèles locaux et routage » non mis à jour')
    _sans_defilement(p, 'Paramètres › IA après la mesure (1920)')
    sec.screenshot(path=str(sortie / 'P118j-qualification-profil-1920.png'))
    resume.screenshot(path=str(sortie / 'P118j-routage-qualification-1920.png'))
    s.propre('Qualification : profil mesuré (1920)')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/parametres?rubrique=ia')
    sec = _section(p, 'qualification56118')
    _sans_defilement(p, 'Paramètres › IA (390 px)')
    sec.screenshot(path=str(sortie / 'P118j-qualification-390.png'))
    s.propre('Qualification (390 px)')
    p.set_viewport_size({'width': 1920, 'height': 1080})


def _etats(p):
    return {x['n']: x['e'] for x in p.evaluate("() => Array.from(document.querySelectorAll('[data-e118-etape]')).map(n => ({n: n.dataset.e118Etape, e: n.dataset.e118Etat}))")}


def _essai(banc, s, sortie):
    from agent import essai56118 as T
    p = s.page
    s.aller('/guide-installation')
    carte = p.locator('#essai56118-carte')
    verifier(carte.count() == 1, 'carte « Essayer avec un dossier fictif » absente du guide')
    carte.locator('a.ax-btn').click()
    p.wait_for_selector('#essai56118')
    H._nav().attendre_calme(p)
    verifier(set(_etats(p).values()) == {'a_faire'}, 'étapes inattendues avant l’essai : %r' % _etats(p))
    for morceau in ('Mode essai', 'Prérequis détectés', 'Docker', 'Open WebUI', 'Éditeurs de documents', 'Ollama ou moteur local', 'LibreOffice', 'Pandoc',
                    'Vérifier ma vraie connexion'):
        verifier(morceau in p.text_content('#essai56118'), '« %s » absent de l’écran de l’essai' % morceau)
    s.propre('Essai : écran avant lancement')
    avant = banc.modele.nombre()
    _envoyer(p, '/m56118/essai/lancer', lambda: p.click('form.e118-lancer button[type=submit]'), 'Lancer l’essai', 60)
    p.wait_for_selector('#essai56118')
    etats = _etats(p)
    verifier(etats == dict.fromkeys(dict(T.ETAPES), 'reussi'), 'étapes de l’essai : %r' % etats)
    liens = p.evaluate("() => Array.from(document.querySelectorAll('[data-e118-preuve]')).map(a => [a.dataset.e118Preuve, a.getAttribute('href')])")
    verifier(len(liens) == 5, 'preuves manquantes : %r' % liens)
    types = {'connexion': 'application/json', 'document': 'application/vnd.openxmlformats', 'pdf': 'application/pdf', 'courriel': 'message/rfc822',
             'recuperation': 'text/plain'}
    for nom, href in liens:
        rep = p.request.get(banc.origine + href)
        verifier(rep.ok and rep.headers.get('content-type', '').startswith(types[nom]), 'preuve « %s » : HTTP %d %s' % (nom, rep.status, rep.headers.get('content-type')))
    verifier(banc.modele.nombre() == avant, 'un modèle a été appelé pendant l’essai')
    _sans_defilement(p, 'essai réussi (1920)')
    p.locator('#essai56118').screenshot(path=str(sortie / 'P118j-essai-1920.png'))
    s.propre('Essai : cinq étapes réussies (1920)')
    _envoyer(p, '/m56118/essai/verifier_connexion', lambda: p.click('#essai56118-verification button[type=submit]'), 'Vérifier ma vraie connexion')
    ligne = p.locator('[data-e118-connexion="ollama"]')
    verifier(ligne.count() == 1 and ligne.get_attribute('data-e118-etat') == 'reussi', 'vraie connexion Ollama non vérifiée')
    verifier(banc.modele.nombre() == avant, 'la vérification de la vraie connexion a appelé un modèle')
    p.locator('#essai56118-verification').screenshot(path=str(sortie / 'P118j-vraie-connexion-1920.png'))
    with banc.desk() as d:
        d.setting('missions567:pause', True)
    try:
        s.aller('/guide-installation?essai=1')
        verifier('L’IA est en pause : l’essai reste disponible' in p.text_content('#essai56118'), 'mention de la pause absente')
        etape = p.locator('[data-e118-etape="courriel"]')
        _envoyer(p, '/m56118/essai/etape', lambda: etape.locator('button[type=submit]').click(), 'Refaire l’étape (IA en pause)')
        verifier(_etats(p)['courriel'] == 'reussi', 'étape refaite IA en pause : %r' % _etats(p))
        s.propre('Essai : étape refaite IA en pause')
    finally:
        with banc.desk() as d:
            d.setting('missions567:pause', False)
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/guide-installation?essai=1')
    _sans_defilement(p, 'essai (390 px)')
    p.screenshot(path=str(sortie / 'P118j-essai-390.png'), full_page=True)
    s.propre('Essai (390 px)')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/guide-installation?essai=1')
    _envoyer(p, '/m56118/essai/quitter', lambda: p.click('#essai56118 .e118-bandeau button[type=submit]'), 'Quitter l’essai')
    verifier('essai=1' not in p.url and p.locator('#essai56118').count() == 0, 'toujours dans l’essai après « Quitter » : %s' % p.url)
    verifier((Path(banc.config['state_dir']) / 'essai56118' / 'documents').is_dir(), 'espace d’essai supprimé à la sortie')
    s.propre('Essai quitté : retour au guide')


def p118j_qualification_essai(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_qualification56118 import repondre_ollama
    from agent import demo56107, essai56118 as T, qualification56118 as Q
    sortie = Path(banc.sortie)
    jeu = Q.charger_jeu()
    ancienne = banc.modele.reponse
    banc.modele.reponse = lambda corps: repondre_ollama(corps, jeu)
    pdf = demo56107.pdf('Essai', ['Courrier fictif DURAND', 'Reference de controle : %s' % T.MARQUE])
    rustines = [patch.object(T, 'convertir_pdf', return_value=pdf), patch.object(T, '_libreoffice', return_value=True),
                patch.object(Q, '_machine', return_value={'classe': 'moyenne', 'ram_go': 16})]
    for r in rustines:
        r.start()
    try:
        s.connecter()
        s.page.set_viewport_size({'width': 1920, 'height': 1080})
        _qualification(banc, s, sortie)
        _essai(banc, s, sortie)
    finally:
        for r in reversed(rustines):
            r.stop()
        banc.modele.reponse = ancienne


PARCOURS = (('P118j', 'Qualification des modèles par tâche (Paramètres › IA, mesure en travail de fond, profil) et essai guidé avec un dossier '
                      'fictif (guide de démarrage : cinq étapes, preuves, vraie connexion, IA en pause, quitter) (1920, 390 px)', p118j_qualification_essai),)
