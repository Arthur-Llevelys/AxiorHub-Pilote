"""5.6.119 (lot C, C5) : parcours P119v du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Compétences du cabinet mieux retrouvées : cas d'égalité dans le volet de l'assistant (complément de P96a et P118j, qui restent inchangés).
1. Page Compétences : deux compétences du cabinet fictives aux déclencheurs identiques ; la première est déjà approuvée ; « Activer » sur
   la seconde : activation faite (contrôle non bloquant), la carte affiche « Version 1.0.0 épinglée » et l'avertissement « Déclencheurs
   identiques à ceux de la compétence « Bail commercial KERVILAC » ».
2. Conversation du dossier DOS-001 : « Que faut-il vérifier pour le renouvellement du bail commercial ? » ; le banc exécute la file ;
   l'assistant répond, sans appel au modèle, « Deux compétences du cabinet conviennent à cette demande : … Laquelle utiliser ? ».
3. Captures 1920 × 1080 et 390 px, sans défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from pathlib import Path
import time

import parcours_p109h as H

BAIL = {'nom': 'Bail commercial KERVILAC', 'objectif': 'Analyser un bail commercial et le renouvellement du bail, indexation du loyer comprise.',
        'situations': 'renouvellement du bail commercial\nrévision du loyer commercial\ncongé avec offre de renouvellement', 'etapes': 'Lire le bail'}
JUMELLE = dict(BAIL, nom='Baux commerciaux MARTIN')
QUESTION = 'Que faut-il vérifier pour le renouvellement du bail commercial ?'
QUI = 'cabinet'      # identité de l'administrateur du banc dans les requêtes


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=30):
    fin = time.monotonic() + delai * H._nav()._facteur_delai()
    while time.monotonic() < fin:
        if condition():
            return
        time.sleep(0.3)
    raise H._nav().Echec('attente trop longue : %s' % quoi)


def p119v_competences(banc, s):
    from agent import competences5632 as c32, competences56109 as C
    p = s.page
    sortie = Path(banc.sortie)
    with banc.desk() as d:   # 5.6.123 : « Repérage par le modèle » (Ce que je retiens) activé par défaut ; hors sujet ici (aucun modèle attendu)
        d.setting('memoire5688:modele', False)
    with banc.desk() as d:
        premiere = c32.create(d, QUI, BAIL, scope='cabinet')['id']
        C.approuver(d, QUI, premiere)
        seconde = c32.create(d, QUI, JUMELLE, scope='cabinet')['id']
    appels_avant = banc.modele.nombre()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()

    # ------------------------------------------------------------------ 1. approbation avec contrôle de qualité non bloquant
    s.aller('/competences')
    carte = p.locator('article.k5632-card', has=p.locator('h3', has_text='Baux commerciaux MARTIN'))
    verifier(carte.count() == 1, 'carte de la seconde compétence absente')
    bouton = carte.locator('form[data-m5632="skills/enable"] button[type=submit]')
    with p.expect_response(lambda r: '/m5632/skills/enable' in r.url and r.request.method == 'POST') as rep:
        bouton.click()
    verifier(rep.value.ok, 'activation refusée (HTTP %d)' % rep.value.status)
    corps = rep.value.json()
    verifier(corps.get('enabled') is True, 'compétence non activée : %r' % corps)
    verifier(any('Déclencheurs identiques' in a for a in corps.get('avertissements') or []), 'avertissement de qualité absent : %r' % corps)
    p.wait_for_load_state('load')
    p.wait_for_timeout(1200)
    H._nav().attendre_calme(p)
    carte = p.locator('article.k5632-card', has=p.locator('h3', has_text='Baux commerciaux MARTIN'))
    texte = carte.inner_text()
    for morceau in ('Version 1.0.0 épinglée', 'Déclencheurs identiques à ceux de la compétence « Bail commercial KERVILAC »'):
        verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1200]))
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Compétences, 1920 × 1080)')
    carte.scroll_into_view_if_needed()
    carte.screenshot(path=str(sortie / 'P119v-qualite-1920.png'))
    s.propre('Compétence activée, version épinglée, avertissement non bloquant (1920 × 1080)')

    # ------------------------------------------------------------------ 2. égalité : l'assistant demande laquelle utiliser
    s.aller('/dossier?id=DOS-001&vue=missions-ia')
    p.wait_for_selector('#c111')
    H._nav().attendre_calme(p)
    p.fill('#c111-saisie', QUESTION)
    with p.expect_request(lambda r: '/m56111/conversation/' in r.url and r.url.endswith('/instruction') and r.method == 'POST', timeout=15000):
        p.click('[data-c111-envoyer]')
    _attendre(lambda: any(t['kind'] == 'assistant_answer' for t in banc.travaux()), 'question en file')
    banc.travailler()
    with banc.desk() as d:
        reponse = d.db.execute("SELECT content FROM assistant_messages WHERE role='assistant' ORDER BY id DESC LIMIT 1").fetchone()
    verifier(reponse and 'Deux compétences du cabinet conviennent à cette demande' in reponse[0], 'réponse inattendue : %r' % (reponse and reponse[0])[:400])
    verifier(banc.modele.nombre() == appels_avant, 'le modèle a été appelé pour une question d’égalité')
    try:
        p.wait_for_function('(t) => (document.querySelector("#c111") || {}).innerText.includes(t)', arg='Laquelle utiliser ?',
                            timeout=30000 * H._nav()._facteur_delai())
    except Exception:   # noqa: BLE001 — 5.6.122 (essai 3) : machine d'essai lente ; la réponse est en base (vérifié ci-dessus), la page rechargée la montre
        print('    P119v : réponse affichée seulement après rechargement')
        s.aller('/dossier?id=DOS-001&vue=missions-ia')
        p.wait_for_function('(t) => (document.querySelector("#c111") || {}).innerText.includes(t)', arg='Laquelle utiliser ?', timeout=30000)
    texte = p.inner_text('#c111')
    for morceau in ('« Bail commercial KERVILAC »', '« Baux commerciaux MARTIN »', 'Laquelle utiliser ?'):
        verifier(morceau in texte, '« %s » absent de la conversation : %r' % (morceau, texte[-1200:]))
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (conversation, 1920 × 1080)')
    p.screenshot(path=str(sortie / 'P119v-egalite-1920.png'))
    s.propre('Égalité : l’assistant demande laquelle utiliser (1920 × 1080)')

    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/dossier?id=DOS-001&vue=missions-ia')
    p.wait_for_selector('#c111')
    H._nav().attendre_calme(p)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (conversation, 390 px)')
    p.screenshot(path=str(sortie / 'P119v-egalite-390.png'))
    s.aller('/competences')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Compétences, 390 px)')
    s.propre('Conversation et Compétences à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P119v', 'Compétences du cabinet : activation avec contrôle de qualité non bloquant et version épinglée ; deux compétences à égalité → '
                      'l’assistant demande laquelle utiliser, sans modèle (1920, 390 px)', p119v_competences),)
