"""5.6.134 : parcours de navigateur « Intelligence juridique et performances » (Paramètres › IA)."""
from pathlib import Path
import sys

from parcours_p130 import SANS_DEFILEMENT, _sombre, verifier

TESTS = Path(__file__).resolve().parents[1] / 'tests'


def p134i_modes(banc, s):
    """Quatre modes expliqués, « Avancé » replié ; le mode et l'IA de contrôle s'enregistrent et reviennent à l'ouverture suivante."""
    from parcours_delai import facteur
    p = s.page
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()

    def ouvrir():
        s.aller('/parametres?rubrique=ia')
        p.evaluate("() => { let x = document.querySelector('#intelligence134'); while (x) { if (x.tagName === 'DETAILS') x.open = true; x = x.parentElement; } }")
        p.locator('#intelligence134').scroll_into_view_if_needed()
    ouvrir()
    verifier(p.locator('#intelligence134 input[name=mode]').count() == 4, 'P134i : quatre modes attendus')
    verifier(p.is_checked('#intelligence134 input[value=auto]') and not p.is_checked('#intelligence134 input[name=second]'), 'P134i : réglages de départ')
    verifier(not p.evaluate("() => document.querySelector('#intelligence134 form details').open"), 'P134i : « Avancé » ouvert d’office')
    s.capture(Path(banc.sortie) / 'P134i-ecran.png')
    p.check('#intelligence134 input[value=fiable]')
    p.check('#intelligence134 input[name=second]')
    p.click('#intelligence134 button[type=submit]')
    p.wait_for_function("() => document.querySelector('[data-i134-statut]').textContent.includes('enregistrés')", timeout=20000 * facteur())
    ouvrir()
    verifier(p.is_checked('#intelligence134 input[value=fiable]') and p.is_checked('#intelligence134 input[name=second]'), 'P134i : réglage perdu à la réouverture')
    _sombre(banc, s, 'P134i-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P134i : défilement horizontal (380 px)')
    p.locator('#intelligence134').scroll_into_view_if_needed()
    s.capture(Path(banc.sortie) / 'P134i-380.png')
    s.propre('Intelligence juridique')


def p134c_cartes(banc, s):
    """Sept cartes de Produire : la même carte ouvre la trame du droit du dossier ; sans contenu fiable, le refus est expliqué et rien n'est créé."""
    import uuid
    from agent import juridiction56120 as J
    from parcours_p120r import _attendre_carte, _contraste
    p, sortie = s.page, Path(banc.sortie)

    def droit(code):
        with banc.desk() as d:
            J.ensure_schema(d)
            J.enregistrer_droit_dossier(d, 'cabinet', 'administrateur', 'DOS-001', {'droit': code, 'version': J.etat_dossier(d, 'DOS-001')['version'], 'cle': uuid.uuid4().hex})

    def ouvrir(carte):
        s.aller('/production')
        p.select_option('#p120-dossier', 'DOS-001')
        p.click('.p120-carte[data-carte="%s"] [data-p120-commencer]' % carte)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/production')
    cartes = ('divorce', 'pension_alimentaire', 'protection_majeurs', 'succession', 'execution_mobiliere', 'execution_immobiliere', 'penal')
    absentes = [c for c in cartes if p.locator('.p120-carte[data-carte="%s"]' % c).count() != 1]
    verifier(not absentes, 'P134c : cartes absentes ou en double : %s' % absentes)
    s.capture(sortie / 'P134c-cartes.png')
    try:
        for code, carte, attendus in (('', 'divorce', ('Pour préparer ce document', 'Pièces à réunir')), ('DE', 'succession', ('Pour préparer ce document', 'sechs Wochen'))):
            droit(code)
            ouvrir(carte)
            p.wait_for_selector('.p134-aide', timeout=30000)
            aide = p.text_content('.p134-aide')
            verifier(all(x in aide for x in attendus), 'P134c : aide de %s (%s) : %s' % (carte, code or 'FR', aide[:400]))
            verifier('/production?questionnaire=' in p.url, 'P134c : questionnaire non ouvert : %s' % p.url)
            _attendre_carte(p, 'première question de %s' % carte)
            _contraste(p, 'carte %s, clair' % carte)
            s.capture(sortie / ('P134c-%s.png' % (code or 'FR')))
        _sombre(banc, s, 'P134c-sombre.png')
        p.set_viewport_size({'width': 380, 'height': 820})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'P134c : défilement horizontal (380 px)')
        p.locator('.p134-aide').scroll_into_view_if_needed()
        s.capture(sortie / 'P134c-380.png')
        p.set_viewport_size({'width': 1280, 'height': 900})
        droit('US')
        with banc.desk() as d:
            avant = d.db.execute('SELECT count(*) FROM questionnaires56108').fetchone()[0]
        ouvrir('divorce')
        p.wait_for_selector(':text("pas encore de contenu vérifié pour ce droit")', timeout=20000)
        s.capture(sortie / 'P134c-refus.png')
        with banc.desk() as d:
            verifier(d.db.execute('SELECT count(*) FROM questionnaires56108').fetchone()[0] == avant, 'P134c : un questionnaire a été créé malgré le refus')
    finally:
        droit('')


def p134s_sources(banc, s):
    """Paramètres › Recherche juridique : vrai niveau de chaque source ; « Essayer » lit une source en entier, puis une clé refusée est dite en clair. Services simulés."""
    from unittest.mock import patch
    from parcours_delai import facteur
    from parcours_p120r import CONTRASTES
    if str(TESTS) not in sys.path:
        sys.path.insert(0, str(TESTS))
    from test_v56134_connecteurs import Serveur
    from agent import extensions364 as ext, sources5632 as S
    p, sortie, serveur = s.page, Path(banc.sortie), Serveur()
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()

    def ouvrir():
        s.aller('/parametres?rubrique=recherche')
        p.evaluate("() => { let x = document.querySelector('#niveaux134'); while (x) { if (x.tagName === 'DETAILS') x.open = true; x = x.parentElement; } }")
        p.locator('#niveaux134').scroll_into_view_if_needed()

    def essayer(attendu):
        ouvrir()
        p.click('#niveaux134 tr[data-essai=justicelibre] button:has-text("Essayer")')
        p.wait_for_selector(attendu, state='attached', timeout=30000 * facteur())
    with patch.object(ext, '_mcp_call', serveur):
        with banc.desk() as d:
            S.connect(d, 'justicelibre', '', allow_external=True)
            verifier(S.verify(d, 'justicelibre')['status'] == 'ok', 'P134s : source simulée non reliée')
            S.enable(d, 'justicelibre')
        essayer('#niveaux134 tr[data-source=justicelibre][data-niveau="Opérationnel"]')
        ouvrir()
        ligne = p.locator('#niveaux134 tr[data-source=justicelibre]')
        verifier(ligne.get_attribute('data-niveau') == 'Opérationnel', 'P134s : niveau : %s' % ligne.inner_text())
        r = p.evaluate(CONTRASTES, [4.5, '#niveaux134 *'])
        verifier(r['nombre'] and not r['faibles'], 'P134s : contraste : %s' % r['faibles'][:5])
        p.locator('#niveaux134').screenshot(path=str(sortie / 'P134s-operationnel.png'))
        serveur.etat['justicelibre'] = 'http_401'
        essayer('#niveaux134 :text("clé est refusée")')
        ouvrir()
        verifier(p.locator('#niveaux134 [role=alert]').count() == 1, 'P134s : source en panne non signalée')
        p.locator('#niveaux134').screenshot(path=str(sortie / 'P134s-panne.png'))
        p.set_viewport_size({'width': 380, 'height': 820})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'P134s : défilement horizontal (380 px)')
        p.locator('#niveaux134').screenshot(path=str(sortie / 'P134s-380.png'))


def p134a_conduite(banc, s):   # noqa: C901
    """Conduite des dossiers : poste neuf sans PostgreSQL (choix de la base), plan d'un impayé préparé, montants confirmés, étape validée, voie choisie."""
    import uuid
    from parcours_delai import facteur
    from parcours_p120r import CONTRASTES
    if str(TESTS) not in sys.path:
        sys.path.insert(0, str(TESTS))
    from test_v56134_az_parcours import PIECES
    from agent import base134 as B, dossiers5697 as D, execution134 as X
    from agent.index import DocumentIndex
    p, sortie, attente = s.page, Path(banc.sortie), 30000 * facteur()
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()

    def contraste(nom):
        r = p.evaluate(CONTRASTES, [4.5, '.c134 *'])
        verifier(r['nombre'] and not r['faibles'], 'P134a : contraste, %s : %s' % (nom, r['faibles'][:5]))

    def tourner():
        with banc.desk() as d:
            X.executer(d)
    with banc.desk() as d:
        B.noter_choix(d, {'moteur': 'postgresql', 'etat': 'a_regler', 'origine': 'neuve'})
    s.aller('/conduite')
    verifier(p.locator('.c134-panne').count() == 1 and 'Choisissez la base' in p.text_content('.c134-panne'), 'P134a : choix de la base non proposé sur un poste neuf')
    s.capture(sortie / 'P134a-choix.png')
    verifier(p.locator('.c134-panne button:has-text("Utiliser la base intégrée")').count() == 1, 'P134a : la base intégrée doit se choisir en un clic')
    p.click('.c134-panne a:has-text("Régler PostgreSQL")')
    p.wait_for_selector('button:has-text("Utiliser la base intégrée")', timeout=attente)
    contraste('base')
    s.capture(sortie / 'P134a-base.png')
    p.click('button:has-text("Utiliser la base intégrée")')
    p.wait_for_selector('.c134 :text("Elle répond.")', timeout=attente)
    with banc.desk() as d:
        verifier(B.choix(d)['moteur'] == 'sqlite', 'P134a : base intégrée non retenue')
        mid = D.creer(d, ('cabinet', 'administrateur'), {'titre': 'ALPHA / BETA — facture impayée', 'client': 'ALPHA', 'nature': 'contentieux'}, uuid.uuid4().hex)['id']
        d.db.commit()
        idx = DocumentIndex(d.c['state_dir'])
        for nom, texte in PIECES.items():
            chemin = '/Dossiers/%s/%s' % (mid, nom)
            idx.put_source(mid, chemin, texte, 'e1', 'Wed, 15 Jul 2026 08:00:00 GMT')
            idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (mid, chemin, 'e1', 'Wed, 15 Jul 2026 08:00:00 GMT', texte, ''))
        idx.db.commit()
        idx.db.close()
    tourner()
    s.aller('/conduite')
    verifier(p.locator('.c134-table a:has-text("facture impayée")').count() == 1, 'P134a : dossier absent de la liste')
    contraste('liste')
    s.capture(sortie / 'P134a-liste.png')
    p.click('.c134-table a:has-text("facture impayée")')
    p.wait_for_selector('#e-ouverture', timeout=attente)
    contraste('plan')
    s.capture(sortie / 'P134a-plan.png')
    for _ in range(2):
        n = p.locator('.c134 button:text-is("Confirmer")').count()
        p.locator('.c134 button:text-is("Confirmer")').first.click()
        p.wait_for_function("n => [...document.querySelectorAll('.c134 button')].filter(b => b.textContent === 'Confirmer').length === n", arg=n - 1, timeout=attente)
    verifier('9\u202f000,00' in p.text_content('.c134'), 'P134a : solde confirmé attendu')
    tourner()
    s.aller('/conduite?id=' + mid)
    p.click('#e-ouverture button:text-is("Valider")')
    p.wait_for_selector('#e-ouverture :text("Validée par")', timeout=attente)
    p.click('#e-strategie button:text-is("Voie amiable")') if p.locator('#e-strategie button:text-is("Voie amiable")').count() else p.locator('#e-strategie .c134-gestes button').nth(1).click()
    p.wait_for_selector('#e-acte-amiable', timeout=attente)
    s.capture(sortie / 'P134a-voie.png')
    _sombre(banc, s, 'P134a-sombre.png')
    for url, nom in (('/conduite?id=' + mid, 'plan'), ('/conduite', 'liste')):
        p.set_viewport_size({'width': 380, 'height': 820})
        s.aller(url)
        verifier(p.evaluate(SANS_DEFILEMENT), 'P134a : défilement horizontal, %s (380 px)' % nom)
        coupes = p.evaluate("() => [...document.querySelectorAll('.c134 *')].filter(n => !n.closest('.c134-table, details:not([open]) > :not(summary)') && n.getClientRects().length && n.getBoundingClientRect().right > innerWidth + 1).map(n => n.tagName + ' ' + n.textContent.trim().slice(0, 40)).slice(0, 5)")
        verifier(not coupes, 'P134a : texte coupé à droite, %s (380 px) : %s' % (nom, coupes))
        s.capture(sortie / ('P134a-380-%s.png' % nom))
    s.propre('Conduite des dossiers')


PARCOURS = (('P134i', 'Paramètres › IA › Intelligence juridique et performances : quatre modes, IA de contrôle en option (1 280 et 380 px, sombre)', p134i_modes),
            ('P134c', 'Produire › sept cartes : trame du droit du dossier (France, Allemagne), refus expliqué (États-Unis) (1 280 et 380 px, sombre)', p134c_cartes),
            ('P134s', 'Paramètres › Recherche juridique : vrai niveau d’une source, essai réussi puis clé refusée (services simulés, 1 280 et 380 px)', p134s_sources),
            ('P134a', 'Conduite des dossiers : choix de la base, plan d’un impayé, montants, validation, voie (1 280 et 380 px, sombre)', p134a_conduite))
