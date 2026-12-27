"""5.6.119 (lot C, C1) : parcours P119e du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Mission de conclusions fictive (dossier DOS-001 « DURAND c. MARTIN », mêmes pièces fictives que P118o) dont le faux modèle INVENTE une
décision (« Cass. civ. 1re, 12 mars 2020, n° 19-99.999 ») dans la discussion ; aucun connecteur juridique n'est actif, donc aucune source
juridique n'est récupérée. Attendu :
1. la carte « Résultat à valider » marque la phrase « À relire » et liste la référence inventée dans « Ce qui n'a pas pu être vérifié »
   (reste à vérifier, toujours affiché) ;
2. la carte (API) porte la section ``citations`` : contrôle incomplet, référence motivée « absente des sources récupérées » ;
3. aucune référence absente des sources n'apparaît sans marque (le contrôle relit tout le texte de l'acte) ;
4. captures 1920 × 1080 et 390 px, sans défilement horizontal ; aucune erreur JavaScript ni requête hors du banc ; aucun envoi SMTP.
"""
from pathlib import Path

import parcours_p109h as H
import parcours_p118o as O

INVENTEE = 'Cass. civ. 1re, 12 mars 2020, n° 19-99.999'
TEXTE_SECTION = ('Conclusions pour DURAND, demandeur, RG n° 24/01234. Faits et procédure : le contrat (pièce n° 1) et la facture (pièce n° 2) sont '
                 'produits. Discussion : la jurisprudence retient que le prestataire doit sa facture dès la livraison (%s). '
                 'PAR CES MOTIFS, condamner MARTIN au paiement et aux dépens. Bordereau des pièces communiquées ci-après.' % INVENTEE)


def verifier(condition, message):
    H._nav().verifier(condition, message)


def reponse_mission(corps):
    """Faux modèle de la mission : comme P118o, mais la section rédigée cite une décision inventée (absente de toute source)."""
    import json
    props = (corps.get('format') or {}).get('properties', {}) if isinstance(corps.get('format'), dict) else {}
    if 'paragraphes' in props:
        try:
            donnees = json.loads((corps.get('messages') or [{}])[-1].get('content') or '{}')
        except (TypeError, ValueError):
            donnees = {}
        return json.dumps({'titre': str(donnees.get('section') or 'Section'), 'paragraphes': [{'style': 'texte', 'texte': TEXTE_SECTION, 'source_ids': []}],
                           'a_completer': [], 'summary': 'Section rédigée'})
    return O.reponse_mission(corps)


def p119e_citations(banc, s):
    import smtplib
    p = s.page
    sortie = Path(banc.sortie)
    O.preparer(banc)
    avant_modele = banc.modele.reponse
    banc.modele.reponse = reponse_mission
    smtp = smtplib.SMTP, smtplib.SMTP_SSL

    def interdit(*_a, **_k):
        raise AssertionError('P119e : envoi SMTP tenté')
    smtplib.SMTP = smtplib.SMTP_SSL = interdit
    try:
        # ------------------------------------------------------------------ 1. mission confiée depuis l'assistant
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/missions')
        p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-dock:not([hidden])')
        p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 3', timeout=15000)
        p.select_option('#ws-ai-matter', 'DOS-001')
        p.fill('#ws-ai-question', O.DEMANDE)
        with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'demande refusée (HTTP %d)' % rep.value.status)
        cree = rep.value.json()
        verifier(cree.get('kind') == 'mission5614' and cree.get('resultat118'), 'la demande n’a pas créé une mission complète : %s' % str(cree)[:300])
        mission = cree['resultat118']['mission']
        p.wait_for_selector('#ws-ai-current .mission567-card .r118-carte', timeout=20000)

        # ------------------------------------------------------------------ 2. exécution et questions regroupées (comme P118o)
        verifier(O._travailler(banc) >= 5, 'les tâches de la mission n’ont pas été exécutées')
        for _ in range(4):
            p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte .r118-etat"); return c && ["questions", "a_valider"].includes(c.dataset.etat); }',
                                timeout=60000)
            if O._etat(p) == 'a_valider' and not p.locator('#ws-ai-current .r118-carte form.r118-questions').count():
                break
            # 5.6.122 (essai 2) : la carte peut passer « à valider » pendant l'attente des questions (rafraîchissement) ; on attend l'un ou l'autre
            p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte"); if (!c) return false;'
                                ' if (c.querySelector("form.r118-questions fieldset")) return true;'
                                ' const e = c.querySelector(".r118-etat"); return !!e && e.dataset.etat === "a_valider" && !c.querySelector("form.r118-questions"); }',
                                timeout=40000)
            if not p.locator('#ws-ai-current .r118-carte form.r118-questions fieldset').count():
                break
            p.wait_for_timeout(600)
            O._repondre(p, O._carte(p))
            O._travailler(banc)
        O._attendre_etat(p, 'a_valider')
        s.propre('Mission exécutée, résultat à valider (1920 × 1080)')

        # ------------------------------------------------------------------ 3. la décision inventée est marquée dans la carte
        p.wait_for_selector('#ws-ai-current .r118-carte .r118-elements', timeout=20000)
        # 5.6.129 (essai 1) : la carte peut être redessinée au moment de la lecture (texte vide) : attendre qu'elle porte son titre
        # 5.6.134 (essai 12) : elle peut l'être encore entre l'attente et la lecture ; l'attente rend donc le texte qu'elle a vu
        texte = p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte"); const t = c ? c.innerText : ""; '
                                    'return ["Résultat à valider", "19-99.999", "absente des sources récupérées"].every((x) => t.includes(x)) ? t : null; }',
                                    timeout=20000).json_value()
        for morceau in ('Résultat à valider', 'Reste à vérifier', 'À relire : « ', 'Ce qui n’a pas pu être vérifié : « ', '19-99.999',
                        'absente des sources récupérées pendant la mission'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:2000]))
        rep = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return [r.status, await r.json()]; }',
                         banc.url + '/api440/m56118/resultat/carte?mission=' + mission)
        verifier(rep[0] == 200, 'carte illisible (HTTP %s)' % rep[0])
        cit = rep[1].get('citations') or {}
        verifier(cit and cit.get('complet') is False, 'section « citations » absente ou complète : %s' % str(cit)[:400])
        inventees = [x for x in cit.get('non_verifie') or [] if '19-99.999' in x.get('reference', '')]
        verifier(inventees and inventees[0]['motif'] == 'absente_des_sources', 'décision inventée non listée : %s' % str(cit)[:400])
        verifier(any('19-99.999' in ' '.join(a.get('references') or []) for a in cit.get('a_relire') or []), 'phrase de la décision inventée non marquée')
        verifier(any('19-99.999' in x and x.startswith('Ce qui n’a pas pu être vérifié') for x in rep[1]['reste_a_verifier']),
                 'la référence inventée n’est pas dans le reste à vérifier')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, résultat (1920 × 1080)')
        O._voir(p, '.r118-reste')
        s.capture(sortie / 'P119e-a-relire-1920.png')
        s.propre('Référence inventée marquée « À relire » (1920 × 1080)')

        # ------------------------------------------------------------------ 4. même carte à 390 px
        p.set_viewport_size({'width': 390, 'height': 1800})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        deborde = p.evaluate('() => { const c = document.querySelector("#ws-ai-current .r118-carte"); return c ? c.scrollWidth - c.clientWidth : -1; }')
        verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
        verifier('Ce qui n’a pas pu être vérifié' in O._texte(p), 'liste des références non vérifiées absente à 390 px')
        O._carte(p).locator('.r118-tete').scroll_into_view_if_needed()
        O._capture_390(p, sortie / 'P119e-a-relire-390.png')
        s.propre('Carte du résultat à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        smtplib.SMTP, smtplib.SMTP_SSL = smtp
        banc.modele.reponse = avant_modele


PARCOURS = (('P119e', 'Mission de conclusions dont le faux modèle invente une décision → phrase « À relire » et référence listée dans « Ce qui n’a '
             'pas pu être vérifié » dans la carte « Résultat à valider » (1920, 390 px)', p119e_citations),)
