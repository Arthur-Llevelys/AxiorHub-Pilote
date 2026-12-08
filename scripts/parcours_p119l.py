"""5.6.119 (lot C, C7) : parcours P119l du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

1. Paramètres › Sources : fiches « Registre norvégien » et « Registre tchèque » désactivées par défaut (format du numéro, conditions de la
   source), fiche « Droit fédéral autrichien (RIS) » sous « Autriche — droit fédéral » (adaptateur intégré, synchronisation désactivée) ;
   « Activer » le registre norvégien (administrateur) → « Activé » ; aucun code interne à l'écran ;
2. dossier fictif avec une partie à l'étranger (adresse en Norvège) : « Vérifier » ouvre la fenêtre ; le pays du registre est choisi, le
   numéro saisi, « Lire le registre étranger » affiche la fiche (registre norvégien SIMULÉ dans le processus du banc :
   ``registres5688.HTTP_FACTORY``), avec la mention de la licence, sans rien écrire sur la fiche de la partie ;
3. 390 px sans défilement horizontal (Sources et fenêtre) ; thème sombre ; captures.
"""
import json
from pathlib import Path
import re
import uuid

import parcours_delai

NUMERO = '912345670'
ACTEUR = ('cabinet', 'administrateur')
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


class FauxBrreg:
    """Registre norvégien fictif (forme de l'API ouverte relevée le 2026-12-07) ; aucune sortie réseau."""

    def __init__(self):
        self.urls = []

    def __call__(self, origine):
        return self

    def request(self, methode, url, data=None, headers=None, limit=0):
        from agent.erreurs5634 import http_error
        self.urls.append(url)
        if url.endswith('/%s/roller' % NUMERO):
            return json.dumps({'rollegrupper': [{'roller': [{'type': {'beskrivelse': 'Daglig leder'}, 'person': {'navn': {'fornavn': 'Ola', 'etternavn': 'Zorval'}}}]}]}).encode()
        if url.endswith('/' + NUMERO):
            return json.dumps({'organisasjonsnummer': NUMERO, 'navn': 'KERVILAC NORGE AS', 'organisasjonsform': {'kode': 'AS', 'beskrivelse': 'Aksjeselskap'},
                               'forretningsadresse': {'adresse': ['Fiktivveien 1'], 'postnummer': '0001', 'poststed': 'OSLO', 'land': 'Norge'},
                               'registreringsdatoEnhetsregisteret': '2010-03-04'}).encode()
        raise http_error(404, methode, url)


def _statiques():
    """Feuille du lot servie par le banc tant que le raccord (``web440.STATIC`` et ``shell501.BUNDLE``) n'est pas fait."""
    from agent import web440
    ajoutes = [k for k in ('/static/v56119-sources.css', '/static/v56119-service-public.js') if k not in web440.STATIC]
    web440.STATIC.update({'/static/v56119-sources.css': 'text/css', '/static/v56119-service-public.js': 'text/javascript'})
    return lambda: [web440.STATIC.pop(k, None) for k in ajoutes]


def _feuille(banc, p):
    if not p.evaluate("() => [...document.styleSheets].some(s => (s.href || '').includes('v56119-sources.css') || "
                      "[...(s.cssRules || [])].some(r => (r.selectorText || '').includes('.s119-meta')))"):
        p.add_style_tag(url=banc.url + '/static/v56119-sources.css')


def _envoyer(p, bouton, motif):
    with p.expect_response(lambda r: motif in r.url, timeout=int(15000 * parcours_delai.facteur())) as rep:
        with p.expect_navigation(timeout=int(15000 * parcours_delai.facteur())):
            bouton.click()
    return rep.value


def p119l_sources_etrangeres(banc, s):
    from agent import registres5688 as R
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    ancien, faux = R.HTTP_FACTORY, FauxBrreg()
    R.HTTP_FACTORY = faux
    remettre = _statiques()
    try:
        # ------------------------------------------------------------------ 1. Paramètres › Sources
        p.set_viewport_size({'width': 1440, 'height': 950})
        s.connecter()
        s.aller('/parametres?rubrique=recherche&etape=1')
        _feuille(banc, p)
        section = p.locator('section.s119-registres')
        verifier(section.count() == 1, 'section « Registres d’entreprises étrangers » absente de Paramètres › Sources')
        texte = section.inner_text()
        for attendu in ('Registre norvégien', 'Registre tchèque', 'Désactivé', '9 chiffres', '8 chiffres', 'NLOD 2.0', 'Activer'):
            verifier(attendu in texte, 'registres étrangers : « %s » absent' % attendu)
        verifier(not re.search(CODE_BRUT, texte), 'code interne à l’écran : %s' % (re.findall(CODE_BRUT, texte)[:5],))
        autriche = p.locator('[data-provider="at_ris"]')
        verifier(autriche.count() == 1, 'fiche « Droit fédéral autrichien (RIS) » absente')
        verifier('Droit fédéral autrichien (RIS)' in autriche.inner_text(), 'titre de la fiche autrichienne')
        verifier('Autriche' in p.locator('section.s5697-zone[data-zone="AT-BUND"] > h3').inner_text(), 'zone « Autriche » absente')
        s.capture(sortie / 'P119l-sources-1440.png')
        rep = _envoyer(p, p.locator('#s119-registre-no button:has-text("Activer")'), '/m5632/admin/sources56119/registre')
        verifier(rep.ok, 'activation refusée (HTTP %d)' % rep.status)
        _nav().attendre_calme(p)
        verifier('Activé' in p.locator('#s119-registre-no').inner_text(), 'registre norvégien non affiché « Activé »')
        with banc.desk() as d:
            verifier(R.etranger_actif(d, 'NO') and not R.etranger_actif(d, 'CZ'), 'activation : un registre à la fois')
        verifier(faux.urls == [], 'un registre a été interrogé à l’activation')
        s.propre('Paramètres › Sources : registres étrangers (1440 px)')

        # ------------------------------------------------------------------ 2. Vérifier les parties : pays choisi, fiche lue
        with banc.desk() as d:
            from agent import dossiers5697 as D, fiche5698 as F
            ident = D.creer(d, ACTEUR, {'titre': 'DURAND c/ KERVILAC NORGE', 'client': 'DURAND'}, uuid.uuid4().hex)['id']
            partie = F.ajouter_partie(d, ACTEUR, ident, {'nom': 'KERVILAC NORGE', 'role': 'adverse', 'type_personne': 'morale',
                                                         'adresse': 'Fiktivveien 1, Oslo, Norvège'}, uuid.uuid4().hex)
        s.aller('/dossier?id=%s&vue=parties' % ident)
        p.locator('button.v117-verifier-ligne[data-v117-partie="%s"]' % partie['id']).click()
        p.wait_for_selector('dialog.v117-dialogue[open] .v119-etranger select', timeout=int(15000 * parcours_delai.facteur()))
        dialogue = p.locator('dialog.v117-dialogue[open]')
        choix = dialogue.locator('.v119-etranger select')
        verifier(choix.locator('option').count() == 1 and 'Norvège' in choix.inner_text(), 'seul le registre activé doit être proposé')
        verifier('Numéro : 9 chiffres' in dialogue.inner_text(), 'format du numéro non indiqué')
        dialogue.locator('.v119-etranger input').fill('912 345 670')
        with p.expect_response(lambda r: '/registre-etranger' in r.url, timeout=int(15000 * parcours_delai.facteur())) as rep:
            dialogue.locator('button:has-text("Lire le registre étranger")').click()
        verifier(rep.value.ok, 'lecture refusée : %s' % rep.value.text()[:200])
        p.wait_for_function("() => (document.querySelector('dialog[open] .v119-registre-etranger') || {}).innerText.includes('KERVILAC NORGE AS')",
                            timeout=int(10000 * parcours_delai.facteur()))
        resultat = dialogue.locator('.v119-registre-etranger').inner_text()
        for attendu in ('Aksjeselskap (AS)', 'Fiktivveien 1, 0001 OSLO, Norge', 'Ola Zorval (Daglig leder)', 'NLOD', 'À reporter vous-même'):
            verifier(attendu in resultat, 'fiche lue : « %s » absent (%r)' % (attendu, resultat[:400]))
        with banc.desk() as d:
            from agent import fiche5698 as F
            apres = next(x for x in F.parties(d, ACTEUR, ident)['parties'] if x['id'] == partie['id'])
            verifier(apres['version'] == partie['version'], 'la fiche de la partie a été modifiée par une simple lecture')
        s.capture(sortie / 'P119l-parties-1440.png')
        s.propre('Vérifier les parties : registre étranger')

        # ------------------------------------------------------------------ 3. 390 px et thème sombre
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (fenêtre Vérifier les parties)')
        s.capture(sortie / 'P119l-parties-390.png')
        s.aller('/parametres?rubrique=recherche&etape=2')
        _feuille(banc, p)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (Paramètres › Sources)')
        p.locator('section.s119-registres').scroll_into_view_if_needed()
        s.capture(sortie / 'P119l-sources-390.png')
        p.emulate_media(color_scheme='dark')
        p.set_viewport_size({'width': 1440, 'height': 950})
        s.aller('/parametres?rubrique=recherche&etape=3')
        _feuille(banc, p)
        p.locator('section.s119-registres').scroll_into_view_if_needed()
        s.capture(sortie / 'P119l-sources-sombre.png')
        p.emulate_media(color_scheme='light')
        s.propre('Registres étrangers : 390 px et sombre')
    finally:
        R.HTTP_FACTORY = ancien
        remettre()


PARCOURS = (('P119l', 'Sources étrangères : registres norvégien et tchèque désactivés puis activés, droit autrichien (RIS), registre étranger lu '
             'depuis « Vérifier les parties » (pays choisi), 390 px, sombre', p119l_sources_etrangeres),)
