"""5.6.117 (lot A) : parcours P117a à P117c du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Registres publics simulés dans le processus du serveur de test (``registres5688.HTTP_FACTORY`` : annuaire et BODACC fictifs) :
- P117a — onglet Parties : « Vérifier » d'une ligne ouvre la fenêtre avec cette partie seule cochée ; « Vérifier les parties » (en tête)
  les coche toutes ; SIREN manquant complété dans la fenêtre par la liste des homonymes ; accord, « Lancer », travail exécuté par le banc,
  résultats (lu, aucun avis, non applicable), « Appliquer les champs cochés », Fermer → page rechargée à la même position avec la partie
  mise à jour ; 390 px sans défilement horizontal, Fermer et Lancer visibles ; thème sombre ; même fenêtre depuis la Synthèse ;
- P117b — Paramètres › Connexions API : les deux fiches Infogreffe, « Obtenir une clé API Infogreffe », « Documentation de l'API », étapes ;
  INPI « à qualifier » ; 390 px ;
- P117c — Veille des sociétés : lecture partielle → « Lecture partielle, reprise prévue » et prochaine vérification, sans code interne.
"""
import json
from pathlib import Path
import re
import uuid

SIREN_ZORVAL, SIREN_KERVILAC, SIREN_ORLANDEC = '000010058', '000010066', '000010082'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'
ACTEUR = ('cabinet', 'administrateur')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


class FauxRegistres:
    """Annuaire public et BODACC fictifs (même forme que les sources relevées le 2026-11-01) ; aucune sortie réseau."""

    def __init__(self):
        self.urls = []

    def __call__(self, origin):
        return self

    def request(self, method, url, data=None, headers=None, limit=0):
        from urllib.parse import parse_qs, urlsplit
        self.urls.append(url)
        if 'bodacc' in url:
            return json.dumps({'total_count': 0, 'results': []}).encode('utf-8')
        q = parse_qs(urlsplit(url).query).get('q', [''])[0]
        res = []
        if SIREN_ZORVAL in q or 'ZORVAL' in q.upper():
            res.append({'siren': SIREN_ZORVAL, 'nom_complet': 'ZORVAL', 'nom_raison_sociale': 'ZORVAL', 'etat_administratif': 'A',
                        'siege': {'adresse': '12 RUE DES LILAS 35000 VALBRUNE', 'libelle_commune': 'VALBRUNE', 'code_postal': '35000'},
                        'dirigeants': [{'nom': 'DURAND', 'prenoms': 'CLAIRE', 'qualite': 'Présidente'}]})
        if SIREN_ORLANDEC in q or 'ORLANDEC' in q.upper():
            res.append({'siren': SIREN_ORLANDEC, 'nom_complet': 'ORLANDEC', 'nom_raison_sociale': 'ORLANDEC', 'etat_administratif': 'A',
                        'siege': {'adresse': '4 PLACE DU MARCHE 35000 VALBRUNE'}, 'dirigeants': []})
        return json.dumps({'results': res, 'total_results': len(res)}).encode('utf-8')


def _dossier(banc):
    """Dossier fictif du registre avec ses parties (onglet Parties seulement, aucune fiche CRM)."""
    with banc.desk() as d:
        from agent import dossiers5697 as D, fiche5698 as F
        recu = D.creer(d, ACTEUR, {'titre': 'DURAND c/ ZORVAL', 'client': 'DURAND'}, uuid.uuid4().hex)
        ident = recu['id']
        ids = {}
        for cle, donnees in (('zorval', {'nom': 'ZORVAL', 'role': 'adverse', 'siren': SIREN_ZORVAL}),
                             ('kervilac', {'nom': 'KERVILAC', 'role': 'cocontractant', 'siren': SIREN_KERVILAC}),
                             ('orlandec', {'nom': 'ORLANDEC', 'role': 'tiers', 'type_personne': 'morale'}),
                             ('martin', {'nom': 'MARTIN', 'role': 'expert', 'type_personne': 'physique'})):
            ids[cle] = F.ajouter_partie(d, ACTEUR, ident, donnees, uuid.uuid4().hex)['id']
    return ident, ids


def _registres():
    from agent import registres5688
    ancien = registres5688.HTTP_FACTORY
    faux = FauxRegistres()
    registres5688.HTTP_FACTORY = faux
    return faux, ancien


def _dialogue(p):
    p.wait_for_selector('dialog.v117-dialogue[open] input[name="v117-partie"]', timeout=15000)
    return p.locator('dialog.v117-dialogue[open]')


def _coches(p):
    return p.evaluate('() => [...document.querySelectorAll(\'dialog[open] input[name="v117-partie"]\')].filter(x => x.checked).map(x => x.value)')


def _visible_dans_l_ecran(p, selecteur):
    return p.evaluate('''(s) => { const n = document.querySelector(s); if (!n) return false; const r = n.getBoundingClientRect();
        return r.width > 0 && r.top >= 0 && r.bottom <= window.innerHeight + 1 && r.left >= 0 && r.right <= window.innerWidth + 1; }''', selecteur)


def p117a_verifier_les_parties(banc, s):
    from agent import registres5688
    faux, ancien = _registres()
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    try:
        p.set_viewport_size({'width': 1440, 'height': 950})
        s.connecter()
        ident, ids = _dossier(banc)
        s.aller('/dossier?id=%s&vue=parties' % ident)
        verifier(p.locator('button.v117-verifier:has-text("Vérifier les parties")').count() == 1, '« Vérifier les parties » absent de l’onglet Parties')
        verifier(p.locator('button.v117-verifier-ligne').count() == 5, 'un « Vérifier » par partie (client compris, avocats exceptés) attendu')
        p.evaluate('window.scrollTo(0, 120)')
        # « Vérifier » d'une ligne : cette partie seule cochée ; Fermer garde l'écran
        p.locator('button[data-v117-partie="%s"]' % ids['kervilac']).click()
        _dialogue(p)
        verifier(_coches(p) == [ids['kervilac']], 'la ligne choisie n’est pas seule présélectionnée : %s' % _coches(p))
        verifier(p.locator('dialog[open] input[name="v117-option"]:checked').count() == 0, 'une option est cochée d’office')
        p.locator('dialog[open] button:has-text("Fermer")').click()
        verifier(p.locator('dialog.v117-dialogue').count() == 0, 'la fenêtre ne s’est pas fermée')
        verifier(p.evaluate('window.scrollY') >= 100, 'Fermer a changé la position de la page')
        # « Vérifier les parties » : toutes les parties contrôlables cochées ; SIREN manquant complété par les homonymes
        p.locator('button.v117-verifier').click()
        boite = _dialogue(p)
        verifier(set(_coches(p)) == {ids['zorval'], ids['kervilac']}, 'présélection du bouton de tête : %s' % _coches(p))
        texte = boite.inner_text()
        verifier('Contrôle d’entreprise non applicable' in texte, 'personne physique sans SIREN : état absent')
        verifier('Crédits' in texte or 'crédit' in texte, 'crédits estimés non affichés')
        zone = boite.locator('.v117-partie:has(input[value="%s"])' % ids['orlandec'])
        zone.locator('button:has-text("Chercher les homonymes")').click()
        p.wait_for_selector('dialog[open] .v117-homonymes button:has-text("ORLANDEC")', timeout=15000)
        s.capture(sortie / 'P117a-homonymes.png')
        with p.expect_response(lambda r: '/m56117/parties/' in r.url and r.url.endswith('/siren') and r.request.method == 'POST') as rep:
            zone.locator('.v117-homonymes button:has-text("ORLANDEC")').click()
        verifier(rep.value.ok, 'SIREN choisi refusé (HTTP %s)' % rep.value.status)
        p.wait_for_selector('dialog[open] input[name="v117-partie"][value="%s"]' % ids['orlandec'], timeout=15000)
        p.wait_for_function('() => [...document.querySelectorAll("dialog[open] .v117-meta")].some(n => /Tiers · SIREN 000010082/.test(n.textContent))', timeout=15000)
        # accord, lancement, travail exécuté par le banc, résultats
        coches = set(_coches(p))
        verifier({ids['zorval'], ids['kervilac'], ids['orlandec']} <= coches, 'sélection perdue après le SIREN complété : %s' % coches)
        for pid in (ids['kervilac'], ids['orlandec']):
            p.locator('dialog[open] input[name="v117-partie"][value="%s"]' % pid).uncheck()
        p.locator('dialog[open] input[name="v117-partie"][value="%s"]' % ids['martin']).check()
        verifier(set(_coches(p)) == {ids['zorval'], ids['martin']}, 'sélection avant lancement : %s' % _coches(p))
        p.locator('dialog[open] button:has-text("Lancer")').click()
        verifier('accord' in p.locator('dialog[open] .v117-statut').first.inner_text(), 'lancement sans accord non refusé à l’écran')
        p.locator('#v117-accord').check()
        with p.expect_response(lambda r: r.url.endswith('/controles') and r.request.method == 'POST') as rep:
            p.locator('dialog[open] button:has-text("Lancer")').click()
        verifier(rep.value.status == 202, 'lancement : HTTP %s' % rep.value.status)
        verifier(banc.travailler() >= 1, 'le travail « Vérifier les parties » n’a pas été exécuté')
        p.wait_for_function('() => /Contrôle terminé/.test(document.querySelector("dialog[open] .v117-resultats").innerText)', timeout=20000)
        resultats = p.locator('dialog[open] .v117-resultats').inner_text()
        for attendu in ('Lu', 'Aucun avis sur la période', 'Contrôle d’entreprise non applicable', 'Présidente : DURAND CLAIRE'):
            verifier(attendu in resultats, 'résultat attendu absent : %s' % attendu)
        verifier(not re.search(CODE_BRUT, resultats), 'code interne à l’écran : %s' % resultats[:400])
        s.capture(sortie / 'P117a-resultats.png')
        p.locator('dialog[open] input[name^="v117-champ-"][value="adresse"]').first.check()
        with p.expect_response(lambda r: r.url.endswith('/appliquer') and r.request.method == 'POST') as rep:
            p.locator('dialog[open] button:has-text("Appliquer les champs cochés")').first.click()
        verifier(rep.value.ok, 'application refusée (HTTP %s)' % rep.value.status)
        p.wait_for_function('() => /Partie mise à jour/.test(document.querySelector("dialog[open]").innerText)', timeout=15000)
        with p.expect_navigation(timeout=15000):
            p.locator('dialog[open] button:has-text("Fermer")').click()
        _nav().attendre_calme(p)
        verifier('12 RUE DES LILAS' in p.locator('#d98-parties').inner_text(), 'adresse appliquée absente de l’onglet Parties')
        s.propre('Vérifier les parties (1440 px)')
        # 390 px : aucun défilement horizontal, Fermer et Lancer visibles ; thème sombre
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/dossier?id=%s&vue=parties' % ident)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (onglet Parties)')
        p.locator('button.v117-verifier').click()
        _dialogue(p)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (fenêtre)')
        verifier(_visible_dans_l_ecran(p, 'dialog[open] .v117-pied button.ax-btn:not(.ghost)'), 'Lancer hors de l’écran à 390 px')
        verifier(_visible_dans_l_ecran(p, 'dialog[open] .v117-pied button.ghost'), 'Fermer hors de l’écran à 390 px')
        s.capture(sortie / 'P117a-390px.png')
        p.keyboard.press('Escape')
        verifier(p.locator('dialog.v117-dialogue').count() == 0, 'Échap ne ferme pas la fenêtre')
        p.emulate_media(color_scheme='dark')
        p.locator('button.v117-verifier').click()
        _dialogue(p)
        s.capture(sortie / 'P117a-sombre-390px.png')
        p.locator('dialog[open] button:has-text("Fermer")').click()
        p.emulate_media(color_scheme='light')
        p.set_viewport_size({'width': 1440, 'height': 950})
        # même fenêtre depuis la Synthèse
        s.aller('/dossier?id=%s' % ident)
        verifier(p.locator('button.v117-verifier').count() >= 1, '« Vérifier les parties » absent de la Synthèse')
        p.locator('button.v117-verifier').first.click()
        _dialogue(p)
        p.locator('dialog[open] button:has-text("Fermer")').click()
        verifier(all(u.startswith(('https://recherche-entreprises.api.gouv.fr/', registres5688.BODACC)) for u in faux.urls), 'source inattendue : %s' % faux.urls[-1:])
        s.propre('Vérifier les parties (390 px, sombre, Synthèse)')
    finally:
        registres5688.HTTP_FACTORY = ancien
        p.emulate_media(color_scheme='light')


def p117b_infogreffe(banc, s):
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.connecter()
    s.aller('/parametres?rubrique=connexions&famille=droit&q=infogreffe#cx52')
    texte = p.locator('#cx52').inner_text()
    for attendu in ('Infogreffe — Greffes (open data)', 'Infogreffe — Identité des entreprises (API)', 'Obtenir une clé API Infogreffe',
                    'Documentation de l’API', 'Copier la clé de test'):
        verifier(attendu in texte, 'Paramètres › Connexions : « %s » absent' % attendu)
    lien = p.locator('#cx52-infogreffe_identite a:has-text("Obtenir une clé API Infogreffe")')
    verifier(lien.get_attribute('href') == 'https://datainfogreffe.fr/' and lien.get_attribute('rel') == 'noopener noreferrer', 'lien Infogreffe incorrect')
    s.capture(sortie / 'P117b-infogreffe.png')
    s.aller('/parametres?rubrique=connexions&famille=droit&q=inpi#cx52')
    verifier('à qualifier' in p.locator('#cx52').inner_text(), 'capacité d’identité INPI non marquée « à qualifier »')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/parametres?rubrique=connexions&famille=droit&q=infogreffe#cx52')
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (Connexions Infogreffe)')
    s.capture(sortie / 'P117b-infogreffe-390px.png')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.propre('Paramètres › Connexions Infogreffe')


def p117c_veille_partielle(banc, s):
    from datetime import datetime, timezone
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.connecter()
    with banc.desk() as d:
        from agent import crm5688
        crm5688.suivre(d, 'cabinet', {'siren': SIREN_ZORVAL, 'nom': 'ZORVAL', 'evenements': ['radiation', 'procedure_collective']})
        maintenant = datetime.now(timezone.utc).isoformat(timespec='seconds')
        d.db.execute("UPDATE societes5688 SET dernier_essai=?, echecs=1, panne_depuis=?, partiel_motif='page_repetee', partiel_depuis=? WHERE siren=?",
                     (maintenant, maintenant, maintenant, SIREN_ZORVAL))
        d.db.commit()
    s.aller('/contacts-crm?vue=veille')
    texte = p.locator('main, #ws-main').first.inner_text()
    for attendu in ('Lecture partielle, reprise prévue', 'Prochaine vérification', 'Lecture BODACC incomplète ou indisponible'):
        verifier(attendu in texte, 'Veille : « %s » absent' % attendu)
    verifier('page_repetee' not in texte, 'code interne à l’écran (Veille)')
    s.capture(sortie / 'P117c-veille-partielle.png')
    s.propre('Veille : lecture partielle')


PARCOURS = (('P117a', 'Dossier : « Vérifier les parties » (ligne, tête, homonymes, lancement, résultats, appliquer, 390 px, sombre, Synthèse)',
             p117a_verifier_les_parties),
            ('P117b', 'Paramètres › Connexions : deux fiches Infogreffe, liens de clé et de documentation, INPI à qualifier, 390 px', p117b_infogreffe),
            ('P117c', 'Veille des sociétés : lecture partielle, reprise prévue et prochaine vérification', p117c_veille_partielle))
