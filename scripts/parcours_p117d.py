"""5.6.117 (lot D) : parcours P117da et P117db du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

- P117da — Paramètres › Connexions API, famille « Droit américain (désactivé par défaut) » : Syfert, DingDuff et Harvey désactivés ;
  DingDuff « Activation bloquée » puis déclaration d'éligibilité enregistrée (formulaire commun, rechargement) ; « Ouvrir Harvey » simple
  lien (nouvel onglet, sans pilotage) ; CourtListener : transport « API REST (par défaut) » / « Serveur MCP officiel (à qualifier) » ;
  aucun code interne à l'écran ; 390 px sans défilement horizontal ; thème sombre ;
- P117db — Recherche juridique : case « Inclure des sources américaines (comparaison) » présente et décochée ; une recherche comparative
  (résultat inscrit dans la file par le banc) affiche la section « Droit américain — comparaison », à part, avec la marque sur chaque
  décision ; 390 px sans défilement horizontal.
"""
import json
from pathlib import Path
import re

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _cartes(p):
    return '\n'.join(p.locator('#cx52-%s' % pid).inner_text() for pid in ('us_syfert', 'us_dingduff', 'us_harvey'))


def p117da_parametres(banc, s):
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.connecter()
    s.aller('/parametres?rubrique=connexions&famille=droit_americain#cx52')
    texte = p.locator('#cx52').inner_text()
    for attendu in ('Droit américain (désactivé par défaut)', 'Syfert — contrôle de citations américaines (MCP)', 'DingDuff — recherche juridique américaine (MCP)',
                    'Harvey — API officielle', 'Activation bloquée', 'Aucun skill DingDuff n’est installé', 'seule la référence est envoyée',
                    'Autoriser l’envoi d’un mémoire entier à Syfert'):
        verifier(attendu in texte, 'Connexions « Droit américain » : « %s » absent' % attendu)
    verifier(texte.count('Désactivé') >= 3, 'les trois services ne sont pas présentés désactivés')
    cartes = _cartes(p)
    verifier(not re.search(CODE_BRUT, cartes), 'code interne à l’écran : %s' % (re.findall(CODE_BRUT, cartes)[:5],))
    lien = p.locator('#cx52-us_harvey a:has-text("Ouvrir Harvey")')
    verifier(lien.count() == 1 and lien.get_attribute('target') == '_blank' and lien.get_attribute('rel') == 'noopener noreferrer', '« Ouvrir Harvey » : lien manuel attendu')
    verifier('ne pilote pas le site de Harvey' in p.locator('#cx52-us_harvey').inner_text(), 'mention du non-pilotage de Harvey absente')
    verifier(p.locator('#cx52-us_dingduff button:has-text("Activer")').count() == 0, 'DingDuff activable sans déclaration')
    s.capture(sortie / 'P117da-droit-americain.png')
    # déclaration d'éligibilité DingDuff (administrateur) : formulaire commun, rechargement
    carte = p.locator('#cx52-us_dingduff')
    carte.locator('summary:has-text("Déclarer l’éligibilité")').click()
    carte.locator('input[name="nature"][value="accord_fournisseur"]').check()
    carte.locator('input[name="precision"]').fill('Accord fictif du fournisseur (essai)')
    carte.locator('input[name="certifie"]').check()
    with p.expect_navigation(timeout=15000):
        carte.locator('button:has-text("Enregistrer la déclaration")').click()
    _nav().attendre_calme(p)
    verifier('Éligibilité déclarée' in p.locator('#cx52-us_dingduff').inner_text(), 'déclaration DingDuff non affichée après enregistrement')
    with banc.desk() as d:
        from agent import sources_us56117 as US
        verifier(US.declaration(d) and US.declaration(d)['nature'] == 'accord_fournisseur', 'déclaration non enregistrée')
        verifier(not US.actif(d, US.P_DINGDUFF), 'la déclaration a activé DingDuff')
    s.propre('Connexions « Droit américain » (1440 px)')
    # CourtListener : choix du transport, REST par défaut
    s.aller('/parametres?rubrique=connexions&q=courtlistener#cx52')
    options = p.locator('#cx52-us_courtlistener select[name="transport"] option')
    verifier(options.count() == 2, 'choix du transport CourtListener absent')
    verifier(options.nth(0).inner_text() == 'API REST (par défaut)' and options.nth(1).inner_text() == 'Serveur MCP officiel (à qualifier)', 'libellés du transport')
    verifier('Droit américain' in p.locator('#cx52-us_courtlistener').inner_text(), 'CourtListener : marque « Droit américain » non annoncée')
    s.propre('CourtListener : transport')
    # 390 px et thème sombre
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/parametres?rubrique=connexions&famille=droit_americain#cx52')
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (Connexions « Droit américain »)')
    s.capture(sortie / 'P117da-390px.png')
    p.emulate_media(color_scheme='dark')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.aller('/parametres?rubrique=connexions&famille=droit_americain#cx52')
    s.capture(sortie / 'P117da-sombre.png')
    p.emulate_media(color_scheme='light')
    s.propre('Connexions « Droit américain » : 390 px et sombre')


def p117db_recherche(banc, s):
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.connecter()
    s.aller('/recherche-juridique')
    case = p.locator('input[name="comparaison_us"]')
    verifier(case.count() == 1, 'case « Inclure des sources américaines (comparaison) » absente')
    verifier(not case.is_checked(), 'la case des sources américaines est cochée par défaut')
    verifier('Inclure des sources américaines (comparaison)' in p.locator('label.us117-comparaison').inner_text(), 'libellé de la case')
    case.focus()
    p.keyboard.press('Space')
    verifier(case.is_checked(), 'la case ne se coche pas au clavier')
    # résultat d'une recherche comparative (bilan normalisé, données fictives), inscrit comme le fait le travail de recherche
    from agent import sources_us56117 as US
    decision = {**US.decision_recherche({'cluster_id': 501, 'caseName': 'Durand v. Martin', 'dateFiled': '2020-01-02', 'court': 'scotus',
                                         'citation': ['1 U.S. 1'], 'absolute_url': '/opinion/501/durand-v-martin/'}, 'rest')}
    resultat = {'leads': [{'title': 'Cass. civ. 3e, décision fictive', 'identifier': 'fictif-1', 'provider': 'banc'}], 'verified_authorities': [], 'reports': [],
                'droit_americain': {'demande': True, 'marque': US.MARQUE, 'avertissement': US.AVERTISSEMENT, 'statut': 'consultee', 'transport': 'rest',
                                    'resultats': [decision]}}
    with banc.desk() as d:
        d.db.execute("INSERT INTO jobs(kind,args,status,result,finished) VALUES('recherche5634',?,?,?,?)",
                     (json.dumps({'question': 'Clause pénale (comparaison)', 'comparaison_us': True}), 'done', json.dumps(resultat), '2026-12-04T10:00:00'))
        d.db.commit()
    s.aller('/recherche-juridique')
    section = p.locator('section.us117-resultats')
    verifier(section.count() == 1, 'section « Droit américain » absente du résultat')
    texte = section.inner_text()
    for attendu in ('Droit américain — comparaison', 'Durand v. Martin', 'n’entrent dans aucune recherche ordinaire', 'Ouvrir sur CourtListener'):
        verifier(attendu in texte, 'section américaine : « %s » absent' % attendu)
    verifier(section.locator('.us117-badge:has-text("Droit américain")').count() == 1, 'marque « Droit américain » absente de la décision')
    verifier(not re.search(CODE_BRUT, texte), 'code interne à l’écran : %s' % texte[:300])
    s.capture(sortie / 'P117db-recherche.png')
    s.propre('Recherche juridique : comparaison américaine')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/recherche-juridique')
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (Recherche juridique)')
    s.capture(sortie / 'P117db-390px.png')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.propre('Recherche juridique : 390 px')


PARCOURS = (('P117da', 'Paramètres › Connexions : Droit américain désactivé par défaut, DingDuff bloqué puis déclaré, Ouvrir Harvey manuel, transport CourtListener, 390 px, sombre',
             p117da_parametres),
            ('P117db', 'Recherche juridique : case des sources américaines décochée, résultats à part marqués « Droit américain », 390 px', p117db_recherche))
