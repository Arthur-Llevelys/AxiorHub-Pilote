"""5.6.134 : parcours de navigateur « Intelligence juridique et performances » (Paramètres › IA)."""
from pathlib import Path
import sys

from parcours_p100 import _nav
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
    p.evaluate("() => { document.querySelector('#intelligence134 form details').open = true; }")
    verifier(p.input_value('#i134-plafond') == '', 'P134i : dépense externe permise d’office')      # 5.6.135
    p.fill('#i134-plafond', '2,5')
    p.click('#intelligence134 button[type=submit]')
    p.wait_for_function("() => document.querySelector('[data-i134-statut]').textContent.includes('enregistrés')", timeout=20000 * facteur())
    ouvrir()
    verifier(p.is_checked('#intelligence134 input[value=fiable]') and p.is_checked('#intelligence134 input[name=second]'), 'P134i : réglage perdu à la réouverture')
    p.evaluate("() => { document.querySelector('#intelligence134 form details').open = true; }")
    verifier(p.input_value('#i134-plafond') == '2,50', 'P134i : plafond externe perdu')
    p.locator('#i134-plafond').scroll_into_view_if_needed()
    s.capture(Path(banc.sortie) / 'P134i-plafond.png')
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


def p134r_recherche(banc, s):
    """Index de recherche : un autre modèle est préparé à côté, comparé, choisi, puis l'ancien revient ; faux Ollama de bouclage."""
    for d in (str(TESTS), str(TESTS.parent)):
        if d not in sys.path:
            sys.path.insert(0, d)
    from faux_ollama56108 import FauxOllama, modele
    import json
    from agent import index134 as X, labo134 as L, reglages134 as R
    from agent.index import DocumentIndex
    from parcours_delai import facteur
    from parcours_p108l import _configurer
    from parcours_p120r import CONTRASTES
    p, sortie, attente = s.page, Path(banc.sortie), 30000 * facteur()
    faux = FauxOllama([modele('qwen3:8b', 8.2, 5.2), modele('qwen3-embedding:0.6b', 0.6, 0.64, ('embedding',), famille='qwen3'),
                       modele('bge-m3:latest', 0.57, 1.2, ('embedding',), famille='bert')])
    try:
        _configurer(banc, faux)

        def desk(faire):
            with banc.desk() as d:
                return faire(d)

        def ecrire(d):
            i = DocumentIndex(d.c['state_dir'], d.c.get('rag'), d.c.get('ollama'))
            try:
                for nom, texte in (('Bail.pdf', '[Page 1]\nLe loyer annuel est de 24 000 euros.'), ('Avenant.pdf', '[Page 1]\nLe loyer est porté à 26 000 euros.')):
                    i.put_source({'id': 'DOS-001', 'path': '/Dossiers/DOS-001', 'name': 'Demo'}, '/Dossiers/DOS-001/' + nom, texte, 'e1', 'Wed, 15 Jul 2026 08:00:00 GMT', 'document', {})
                i.db.commit()
                for (mid,) in i.db.execute('SELECT DISTINCT matter FROM knowledge_chunks').fetchall():
                    while i.ensure_embeddings(mid)['pending']:
                        pass
            finally:
                i.db.close()

        def contraste(nom):
            r = p.evaluate(CONTRASTES, [4.5, '.ac129 *'])
            verifier(r['nombre'] and not r['faibles'], 'P134r : contraste, %s : %s' % (nom, r['faibles'][:5]))
        desk(ecrire)
        p.set_viewport_size({'width': 1280, 'height': 900})
        s.connecter()
        url = '/modele-cabinet?vue=alre134'
        s.aller(url)
        verifier('AxiorHub Legal Retrieval Engine (ALRE)' in p.text_content('.ac129'), 'P134r : nom du moteur absent')
        verifier(p.is_checked('.ac129 input[value=auto]') and not p.is_visible('.ac129 select[name=tours]'), 'P134r : « Automatique » choisi et paramètres avancés repliés attendus')
        carte = p.locator('.ac129 section:has(#colbert134)')      # rien n’est téléchargé ici ; sans moteur de calcul (Mac Intel, machine d’essai), la carte le dit
        verifier(carte.locator('button:text-is("Installer ColBERT")').is_visible() or 'le moteur de calcul manque' in carte.inner_text(), 'P134r : carte ColBERT incomplète')
        contraste('départ')
        s.capture(sortie / 'P134r-depart.png')
        p.check('.ac129 input[value=fiable]')
        p.click('.ac129 summary:has-text("Paramètres avancés")')
        p.select_option('.ac129 select[name=tours]', '2')
        p.click('.ac129 button:text-is("Enregistrer")')
        p.wait_for_selector('.ac129 [role=status]:has-text("Réglages enregistrés")', timeout=attente)
        verifier(p.is_checked('.ac129 input[value=fiable]') and desk(lambda d: R.lire(d)['tours']) == 2, 'P134r : réglages non gardés')
        s.aller(url + '&onglet=diagnostics')
        p.select_option('.ac129 select[name=affaire]', 'DOS-001')
        p.fill('.ac129 input[name=question]', 'Quel est le loyer actuel ?')
        p.fill('.ac129 input[name=attendue]', 'avenant')
        p.click('.ac129 button:text-is("Tester la recherche")')
        p.wait_for_selector('#labo134[data-labo134=attente]', timeout=attente)

        def travailler(d):
            j = d.db.execute("SELECT id,args FROM jobs WHERE kind='labo134' ORDER BY id DESC LIMIT 1").fetchone()
            d.db.execute("UPDATE jobs SET status='done',result=? WHERE id=?", (json.dumps(L.job(d, json.loads(j[1]))), j[0]))
            d.db.commit()
        desk(travailler)
        p.wait_for_selector('#labo134 .passages134 li', timeout=attente)      # la page se met à jour seule
        labo = p.text_content('#labo134')
        verifier('Avenant.pdf' in labo and 'Trouvée. Rang' in labo and 'Total' in labo, 'P134r : essai incomplet : ' + labo[:600])
        contraste('diagnostics')
        s.capture(sortie / 'P134r-diagnostics.png')
        s.aller(url)
        p.select_option('.ac129 select[name=modele]', 'bge-m3:latest')
        p.click('.ac129 button:has-text("Préparer un nouvel index")')
        p.wait_for_selector('.ac129 h2:has-text("Nouvel index")', timeout=attente)
        verifier(desk(lambda d: X.actif(d.c)) == 'qwen3-embedding:0.6b', 'P134r : l’index en service a changé avant le choix')
        for _ in range(20):
            if not (desk(lambda d: X.avancer(d, {'id': 'DOS-001'})) or {}).get('reste'):
                break
        s.aller(url + '&onglet=index')
        p.wait_for_selector('.ac129 button:has-text("Utiliser le nouvel index")', timeout=attente)
        p.select_option('.ac129 select[name=affaire]', 'DOS-001')
        p.fill('.ac129 input[name=question]', 'Quel est le loyer actuel ?')
        p.click('.ac129 button:text-is("Comparer")')
        p.wait_for_selector('.ac129 ol li', timeout=attente)
        verifier(p.locator('.ac129 ol').count() == 2 and 'Avenant.pdf' in p.text_content('.ac129'), 'P134r : deux listes attendues')
        contraste('comparaison')
        s.capture(sortie / 'P134r-comparer.png')
        p.click('.ac129 button:has-text("Utiliser le nouvel index")')
        p.wait_for_selector('.ac129 button:has-text("Revenir à l’index précédent")', timeout=attente)
        verifier(desk(lambda d: X.actif(d.c)) == 'bge-m3:latest', 'P134r : nouvel index non retenu')
        p.click('.ac129 button:has-text("Revenir à l’index précédent")')
        p.wait_for_selector('.ac129 [role=status]:has-text("de nouveau en service")', timeout=attente)
        verifier(desk(lambda d: X.actif(d.c)) == 'qwen3-embedding:0.6b', 'P134r : retour impossible')
        _sombre(banc, s, 'P134r-sombre.png')
        p.set_viewport_size({'width': 380, 'height': 820})
        s.aller(url)
        verifier(p.evaluate(SANS_DEFILEMENT), 'P134r : défilement horizontal (380 px)')
        s.capture(sortie / 'P134r-380.png')
        s.aller(url + '&onglet=diagnostics')
        verifier(p.evaluate(SANS_DEFILEMENT), 'P134r : défilement horizontal, Diagnostics (380 px)')
        s.capture(sortie / 'P134r-380-diagnostics.png')
        s.propre('Recherche dans les pièces')
    finally:
        faux.arreter()



def p134e_ecriture(banc, s):
    """La réponse s'affiche pendant qu'elle s'écrit, dans la discussion d'un dossier et dans le panneau de l'assistant ; la réponse contrôlée la remplace. Export PDF et Ctrl+K."""
    import json
    from agent import duree135 as D, ecriture134 as E
    from parcours_delai import facteur
    from parcours_p111f import reponse_chat
    p, sortie, attente = s.page, Path(banc.sortie), 20000 * facteur()
    banc.modele.reponse = reponse_chat
    brut = json.dumps({'answer': 'Le constat date du 27 juin 2026.\nLa contestation porte sur deux têtes de lit.\nLe relevé s’arrête là.', 'source_ids': []}, ensure_ascii=False)

    def desk(faire):
        with banc.desk() as d:
            return faire(d)

    def en_cours(d, statut_m, statut_j):
        m = d.db.execute("SELECT id,job_id,thread_id FROM assistant_messages WHERE role='user' ORDER BY id DESC LIMIT 1").fetchone()
        d.db.execute('UPDATE assistant_messages SET status=? WHERE id=?', (statut_m, m[0]))
        d.db.execute('UPDATE jobs SET status=? WHERE id=?', (statut_j, m[1]))
        d.db.commit()
        return tuple(m)

    def ecrire_puis_repondre(zone, capture):
        mid, travail, fil = desk(lambda d: en_cours(d, 'running', 'running'))
        E.retenir(False)      # le banc exécute le travail précédent dans ce même fil
        etat = desk(lambda d: d.c['state_dir'])
        D._poser(D._chemin(etat, 'historique'), {'essai': [{'total': 425, 'etapes': {'lecture': 60, 'pieges': 60, 'redaction': 240, 'controle': 65}}]})      # noqa: SLF001
        chrono = D.compter(etat, travail, 'essai')      # 5.6.135 : temps restant estimé, dans la discussion comme dans le volet
        chrono.__enter__()
        D.etape('redaction')
        suivi = E.Suivi(desk(lambda d: d.c['state_dir']), mid)
        try:
            suivi(brut[:brut.index('porte sur')])
            suivi.ecrire()
            p.wait_for_selector(zone + ':has-text("sera contrôlé") pre:has-text("Le constat date")', timeout=attente)      # l'annonce et le texte ensemble, même si la page se redessine
            suivi(brut[brut.index('porte sur'):])
            suivi.ecrire()
            p.wait_for_selector(zone + ' pre:has-text("deux têtes de lit")', timeout=attente)
            p.wait_for_selector('.v135-duree:visible:has-text("Temps restant estimé") >> text=/≈ 6 min/', timeout=attente)
            debut = p.locator('.v135-duree:visible').first.inner_text()
            p.wait_for_function("t => [...document.querySelectorAll('.v135-duree')].some(z => z.checkVisibility() && z.innerText !== t)", arg=debut, timeout=attente)      # le temps avance entre deux nouvelles du serveur
            verifier('rédaction' in debut and '3/4' in debut, 'P134e : étape absente du temps restant : ' + debut)
            s.capture(sortie / capture)
        finally:
            suivi.fin()
            D.sans_mesure()
            chrono.__exit__(None, None, None)
        desk(lambda d: en_cours(d, 'queued', 'pending'))
        verifier(banc.travailler() >= 1, 'P134e : aucun travail exécuté par le banc')
        p.wait_for_selector(':text("Réponse fictive du banc")', timeout=attente)
        p.wait_for_function("z => ![...document.querySelectorAll(z + ' pre')].some(x => x.offsetParent)", arg=zone, timeout=5000 * facteur())      # effacé au passage suivant de la page
        p.wait_for_function("() => ![...document.querySelectorAll('.v135-duree')].some(z => z.checkVisibility())", timeout=attente)
        return fil
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/dossier?id=DOS-001&vue=missions-ia')
    p.wait_for_selector('#c111')
    p.fill('#c111-saisie', 'Depuis quand le délai PERVENCHE court-il ?')
    p.click('[data-c111-envoyer]')
    p.wait_for_selector('.c111-msg-vous', timeout=attente)
    fil = ecrire_puis_repondre('.c111-msg.v134-ecriture', 'P134e-discussion.png')
    for libelle in ('Exporter la discussion en PDF', 'Exporter en texte'):
        verifier(p.locator('.c111-export a:text-is("%s")' % libelle).count() == 1, 'P134e : lien absent : ' + libelle)
    pdf = p.evaluate("() => fetch(document.querySelector('.c111-export a').href).then(r => r.arrayBuffer()).then(b => String.fromCharCode.apply(null, new Uint8Array(b).slice(0, 5)))")
    verifier(pdf == '%PDF-', 'P134e : export PDF illisible : %r' % pdf)
    p.keyboard.press('Control+k')
    p.keyboard.type('pervenche', delay=30)
    lien = p.locator('a[href*="thread=%s"]' % fil)
    lien.first.wait_for(timeout=attente)
    s.capture(sortie / 'P134e-ctrl-k.png')
    p.keyboard.press('Escape')
    s.aller('/aujourdhui')
    if p.locator('#ws-ai-dock').is_hidden():
        p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #ws-ai-question', timeout=attente)
    p.fill('#ws-ai-question', 'Depuis quand le délai court-il dans ce dossier ?')
    p.click('#ws-ai-send')
    p.wait_for_selector('#ws-ai-current .mission567-card', timeout=attente)
    for _ in range(int(40 * facteur())):
        if desk(lambda d: d.db.execute("SELECT count(*) FROM jobs WHERE kind='assistant_answer' AND status='pending'").fetchone()[0]):
            break
        p.wait_for_timeout(250)
    ecrire_puis_repondre('#ws-ai-current .v134-ecriture', 'P134e-panneau.png')
    s.propre('Réponse au fil de l’écriture')


PREMIER_PLAN = """(zone) => { const c = document.querySelector(zone), r = c.querySelector('.h109-riche'), q = r.getBoundingClientRect(), vus = n => n.checkVisibility() && n.getClientRects().length;
  return {taille: getComputedStyle(r).fontSize, tailles: [...new Set([...r.querySelectorAll('p, li, td, th, strong, h4, h5, h6')].map(n => getComputedStyle(n).fontSize))],
    brut: r.textContent.includes('**') || r.textContent.includes('|--'), haut: q.top,
    avant: [...c.querySelectorAll('button, select, input, textarea, a, summary')].filter(n => vus(n) && n.getBoundingClientRect().bottom <= q.top).map(n => n.textContent.trim().slice(0, 40) || n.name)}; }"""


TEXTE134 = ('**Deux courriels attendent une réponse.**\n\n## À traiter d’abord\n\n1. **Me PERVENCHE** : projet de protocole, réponse demandée pour le 29 décembre.\n'
            '2. **Greffe fictif** : pièce manquante.\n\n| Courriel | Reçu le |\n|---|---|\n| Protocole | 22 décembre |\n| Pièce manquante | 23 décembre |\n\nRien d’autre n’appelle de réponse.')


def _poser134(banc, s, question, attente):
    """Demande envoyée depuis le volet, jusqu'à sa mise en file : (mission, travail)."""
    from parcours_delai import facteur
    p = s.page
    s.aller('/aujourdhui')
    if p.locator('#ws-ai-dock').is_hidden():
        p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #ws-ai-question', timeout=attente)
    p.fill('#ws-ai-question', question)
    p.click('#ws-ai-send')
    p.wait_for_selector('#ws-ai-current .mission567-card[data-mission-id]', timeout=attente)
    for _ in range(int(60 * facteur())):
        with banc.desk() as d:
            r = d.db.execute("SELECT id,job_id FROM missions_v567 WHERE job_id IS NOT NULL ORDER BY created DESC LIMIT 1").fetchone()
            if r and d.db.execute("SELECT 1 FROM jobs WHERE id=? AND status='pending'", (r[1],)).fetchone():
                return r[0], r[1]
        p.wait_for_timeout(250)
    verifier(False, 'P134l : demande jamais mise en file')


def _reponse134(banc):
    import json
    banc.modele.reponse = lambda corps: json.dumps({'answer': TEXTE134, 'source_ids': [], 'limits': [], 'proposed_actions': []}, ensure_ascii=False)


def p134l_lecture(banc, s):
    """La réponse au premier plan : mise en forme, une seule taille de texte, un geste au plus avant elle (volet, page Missions, page Assistant)."""
    from parcours_delai import facteur
    p, sortie, attente = s.page, Path(banc.sortie), int(20000 * facteur())
    _reponse134(banc)

    def lire(zone, ou, permis):
        v = p.evaluate(PREMIER_PLAN, zone)
        verifier(not v['brut'], 'P134l : marques brutes dans la réponse (%s)' % ou)
        verifier(v['taille'] == '16px' and v['tailles'] == ['16px'], 'P134l : tailles de texte (%s) : %s' % (ou, v))
        verifier(len(v['avant']) <= permis, 'P134l : trop de commandes avant la réponse (%s) : %s' % (ou, v['avant']))
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    mission, travail = _poser134(banc, s, 'Quels points du dossier appellent une réponse ?', attente)
    verifier(banc.travailler() >= 1, 'P134l : aucun travail exécuté')
    p.wait_for_selector('#ws-ai-current .mission115-reponse table', timeout=attente)
    s.capture(sortie / 'P134l-volet.png')
    lire('#ws-ai-current .mission567-card', 'volet', 1)
    s.aller('/missions#mission-' + mission)
    p.wait_for_selector('#mission115-detail .mission115-reponse table', timeout=attente)
    s.capture(sortie / 'P134l-missions.png')
    lire('#mission115-detail .mission567-card', 'Missions', 1)
    verifier(p.locator('#mission115-detail .mission567-card > .v122-details').count() == 1, 'P134l : pas de pli unique dans Missions')
    with banc.desk() as d:
        fil = d.db.execute('SELECT thread_id FROM assistant_messages WHERE job_id=? LIMIT 1', (travail,)).fetchone()[0]
    s.aller('/assistant?vue=historique&thread=' + fil)
    p.wait_for_selector('.h109-detail .h109-riche table', timeout=attente)
    s.capture(sortie / 'P134l-assistant.png')
    lire('.h109-detail', 'Assistant', 2)
    p.click('.h134-options > summary')
    p.wait_for_selector('.h134-options .h109-barre button:has-text("Renommer")', timeout=attente)
    verifier(p.locator('.h134-options a:has-text("Exporter en PDF")').is_visible(), 'P134l : export absent des options')
    p.click('.h134-options > summary')
    _sombre(banc, s, 'P134l-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    s.aller('/assistant?vue=historique&thread=' + fil)
    p.wait_for_selector('.h109-detail .h109-riche table', timeout=attente)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P134l : défilement horizontal (380 px)')
    p.locator('.h109-riche').first.scroll_into_view_if_needed()
    s.capture(sortie / 'P134l-380.png')
    s.propre('Réponse au premier plan')


def p134v_volet(banc, s):
    """Volet de l'assistant : réponse sans cadre, loupes gardées, IA et outils employés à côté de la roue, document Word affiché à côté et repliable."""
    import hashlib
    import json
    import secrets
    from parcours_delai import facteur
    p, sortie, attente = s.page, Path(banc.sortie), int(20000 * facteur())
    _reponse134(banc)
    p.set_viewport_size({'width': 1440, 'height': 900})
    s.connecter()
    mission, travail = _poser134(banc, s, 'Quels points du dossier appellent une réponse ?', attente)
    verifier(banc.travailler() >= 1, 'P134v : aucun travail exécuté')
    p.wait_for_selector('#ws-ai-current .mission115-reponse table', timeout=attente)
    fond = p.evaluate("""() => { const r = getComputedStyle(document.querySelector('#ws-ai-result')), c = getComputedStyle(document.querySelector('#ws-ai-current > .mission567-card'));
      return [r.backgroundColor, r.paddingLeft, c.borderTopWidth, c.paddingLeft]; }""")
    verifier(fond == ['rgba(0, 0, 0, 0)', '0px', '0px', '0px'], 'P134v : la réponse garde un cadre : %s' % fond)
    # IA, compétences et connecteurs employés, à côté de la roue crantée
    p.wait_for_function("() => document.querySelector('[data-v134-ia]').textContent.startsWith('IA : ')", timeout=attente)
    p.wait_for_function("() => document.querySelector('[data-v134-outils]').textContent === 'Compétence : Assistant juridique'", timeout=attente)   # méthode réellement transmise
    boites = p.evaluate("""() => { const b = q => document.querySelector(q).getBoundingClientRect(), i = b('#ws-ai-employe'), r = b('#ws-ai-forcer'), e = b('#ws-ai-send');
      return [i.left >= r.right, i.right <= e.left, Math.abs((i.top + i.bottom) / 2 - (r.top + r.bottom) / 2) < 8]; }""")
    verifier(boites == [True, True, True], 'P134v : la ligne n’est pas entre la roue et l’envoi : %s' % boites)
    s.capture(sortie / 'P134v-reponse.png')
    # loupes
    plus, moins = p.locator('[aria-label="Agrandir le texte de 10 %"]'), p.locator('[aria-label="Réduire le texte de 10 %"]')
    for _ in range(3):
        plus.click()
    verifier(p.inner_text('.v134-taille') == '130 %', 'P134v : taille annoncée : ' + p.inner_text('.v134-taille'))
    verifier(p.evaluate("() => getComputedStyle(document.querySelector('#ws-ai-result')).zoom") == '1.3', 'P134v : le texte n’a pas grandi')
    verifier(p.evaluate(SANS_DEFILEMENT), 'P134v : défilement horizontal à 130 %')
    s.capture(sortie / 'P134v-130.png')
    moins.click()
    s.aller('/missions')
    if p.locator('#ws-ai-dock').is_hidden():
        p.click('#ws-ai-launcher')
    verifier(p.inner_text('.v134-taille') == '120 %', 'P134v : taille oubliée au changement de page : ' + p.inner_text('.v134-taille'))
    p.click('.v134-taille')
    verifier(p.inner_text('.v134-taille') == '100 %', 'P134v : retour à 100 % sans effet')
    # document Word produit : à côté, repliable, à droite ou à gauche
    m = _nav().MATTERS[0]
    chemin = '/Dossiers/%s - %s c. %s/PROJETS/Courrier %s.docx' % (m[0], m[1], m[2], m[1])
    brut = _nav().docx_fictif('Courrier fictif PERVENCHE.', *['Paragraphe fictif numéro %d, assez long pour occuper une ligne entière du document affiché.' % i for i in range(40)])
    fichier = banc.cloud / chemin.lstrip('/')
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_bytes(brut)
    sha, req = hashlib.sha256(brut).hexdigest(), 'banc-' + secrets.token_hex(6)
    with banc.desk() as d:
        from agent import docrequest520
        docrequest520.ensure_schema(d)
        d.db.execute('INSERT INTO docreq520(id,matter,request,kind,status,path,result,created,updated) VALUES(?,?,?,?,?,?,?,?,?)',
                     (req, m[0], 'Courrier fictif', 'courrier', 'cree', chemin, json.dumps({'title': 'Courrier', 'sha256': sha, 'readback_sha256': sha}), d.now(), d.now()))
        d.db.execute("UPDATE missions_v567 SET kind='document', ref=?, matter=? WHERE id=?", ('docreq:' + req, m[0], mission))
        d.db.commit()
    p.evaluate('id => window.axh567Relire(id)', mission)
    p.wait_for_selector('#v134-doc .v134-doc-page', timeout=attente)
    verifier('Courrier fictif PERVENCHE.' in p.inner_text('.v134-doc-page'), 'P134v : texte du document absent')

    def places():
        return p.evaluate("""() => { const b = q => document.querySelector(q).getBoundingClientRect(), d = b('#v134-doc'), c = b('#ws-ai-dock .ws-ai-body'), f = b('#ws-ai-dock .ws-ai-composeur');
          return {doc: [Math.round(d.left), Math.round(d.right), Math.round(d.width), Math.round(d.height)], corps: [Math.round(c.left), Math.round(c.right), Math.round(c.width)], pied: Math.round(f.bottom), haut: innerHeight}; }""")
    v = places()
    verifier(v['doc'][0] >= v['corps'][1] - 1 and v['doc'][2] > 500 and v['corps'][2] > 350 and v['pied'] <= v['haut'], 'P134v : document mal placé à droite : %s' % v)
    s.capture(sortie / 'P134v-document.png')
    p.click('[aria-label="Afficher à gauche"]')
    v = places()
    verifier(v['doc'][1] <= v['corps'][0] + 1, 'P134v : document mal placé à gauche : %s' % v)
    s.capture(sortie / 'P134v-gauche.png')
    p.click('[aria-label="Afficher à droite"]')
    p.click('[aria-label="Replier le document"]')
    p.wait_for_timeout(400)
    v = places()
    verifier(v['doc'][0] - v['corps'][0] < 1040 and p.locator('#v134-doc [aria-label^="Afficher à"]').is_hidden(), 'P134v : volet encore élargi une fois le document replié : %s' % v)
    verifier(p.locator('#ws-ai-history > .ws-ai-turn:visible').count() == 0, 'P134v : la demande affichée est répétée dessous')
    verifier(v['doc'][2] <= 60 and p.locator('#v134-doc-corps').is_hidden(), 'P134v : document mal replié : %s' % v)
    s.capture(sortie / 'P134v-replie.png')
    p.evaluate('id => window.axh567Relire(id)', mission)
    p.wait_for_timeout(500)
    verifier(p.locator('#v134-doc-corps').is_hidden(), 'P134v : le document replié s’est rouvert seul')
    p.click('[aria-label="Déplier le document"]')
    p.wait_for_selector('#v134-doc .v134-doc-page', timeout=attente)
    _sombre(banc, s, 'P134v-sombre.png')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P134v : défilement horizontal (390 px)')
    s.capture(sortie / 'P134v-390.png')
    p.set_viewport_size({'width': 1440, 'height': 900})
    p.click('#h109-nouvelle')
    p.wait_for_selector('#v134-doc', state='hidden', timeout=attente)
    s.propre('Volet de l’assistant')


def p134k_echec(banc, s):
    """Modèle imposé muet : le motif et les gestes au même endroit, dans la carte de la mission comme dans la discussion ; la demande repart d'un clic."""
    import json
    from parcours_delai import facteur
    p, sortie, attente = s.page, Path(banc.sortie), int(20000 * facteur())
    _reponse134(banc)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    mission, travail = _poser134(banc, s, 'Quels points restent ouverts dans le dossier ?', attente)
    with banc.desk() as d:
        from agent import forcages56119 as F
        F.ensure_schema(d)
        F.enregistrer(d, mission, 'cabinet', {'modele': {'connexion': 'fictif', 'modele': 'fictif'}, 'libelles': {'modele': 'Modèle fictif'}})
        d.db.execute("UPDATE jobs SET status='error',result=? WHERE id=?", (json.dumps({'erreur': 'forcage_modele_sans_reponse'}), travail))
        d.db.execute("UPDATE assistant_messages SET status='error' WHERE job_id=? AND role='user'", (travail,))
        d.db.commit()
        fil = d.db.execute('SELECT thread_id FROM assistant_messages WHERE job_id=? LIMIT 1', (travail,)).fetchone()[0]
    s.aller('/missions#mission-' + mission)
    p.wait_for_selector('#mission115-detail [data-ax119f-automatique]', timeout=attente)
    s.capture(sortie / 'P134k-echec-mission.png')
    verifier(p.locator('#mission115-detail [data-mission-control="resume"]:visible').count() == 1, 'P134k : deux boutons « Relancer » montrés ensemble')
    s.aller('/assistant?vue=historique&thread=' + fil)
    p.wait_for_selector('.h134-echec', timeout=attente)
    verifier('ne répond pas' in p.inner_text('.h134-echec'), 'P134k : motif absent : ' + p.inner_text('.h134-echec'))
    s.capture(sortie / 'P134k-echec.png')
    with p.expect_navigation(timeout=attente):
        p.click('[data-h134-automatique]')
    p.wait_for_selector('.h134-echec', state='detached', timeout=attente)
    verifier(banc.travailler() >= 1, 'P134k : la demande relancée n’est pas repartie')
    s.aller('/assistant?vue=historique&thread=' + fil)
    p.wait_for_selector('.h109-detail .h109-riche table', timeout=attente)
    s.propre('Échec expliqué et relancé')


def p134q_equipe(banc, s):
    """« Mon équipe » : sept agents d'origine, un agent renommé, déplacé et ajouté, enregistré puis retrouvé ; « Confier à mon équipe » annonce puis part d'un dossier."""
    from parcours_delai import facteur
    p, attente, sortie = s.page, int(10000 * facteur()), Path(banc.sortie)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/mon-equipe')
    lignes = p.locator('[data-eq134-lignes] > [data-eq134-agent]')
    verifier(lignes.count() == 7, 'P134q : sept agents attendus : %d' % lignes.count())
    verifier(p.evaluate("() => getComputedStyle(document.querySelector('[data-eq134-agent]')).display") == 'table-row', 'P134q : un tableau est attendu à 1 280 px')
    s.capture(sortie / 'P134q-equipe.png')
    verifier(p.locator('.eq134-pretes li').count() == 6, 'P134q : six équipes prêtes attendues')
    p.locator('.eq134-pretes').screenshot(path=str(sortie / 'P134q-pretes.png'))
    s.aller('/dossier?id=DOS-001&vue=missions-ia')              # rien de personnel encore : AxiorHub choisit d'après le travail demandé
    p.wait_for_selector('#c111')
    p.fill('#c111-saisie', 'Relis ce contrat SaaS PERVENCHE dans l’intérêt du client.')
    p.click('#c111 [data-eq134-confier]')
    p.wait_for_selector('[data-eq134-carte]', timeout=attente)
    verifier('Numérique et RGPD' in p.text_content('[data-eq134-carte] p') and p.locator('[data-eq134-carte] option').count() == 7, 'P134q : choix automatique : ' + p.text_content('[data-eq134-carte]'))
    s.capture(sortie / 'P134q-choix.png')
    p.select_option('[data-eq134-carte] select', label='Contrats')
    p.wait_for_function("() => /« Contrats »/.test(document.querySelector('[data-eq134-carte] p')?.textContent || '')", timeout=attente)
    p.click('[data-eq134-carte] button:text-is("Annuler")')
    # sans « Confier à mon équipe » : l'équipe est proposée d'après le travail demandé, puis refusée ; réglage retrouvé dans Mon équipe
    from agent.index import DocumentIndex

    def piece(sql, *valeurs):
        with banc.desk() as d:
            index = DocumentIndex(d.c['state_dir'])
            index.db.execute(sql, valeurs)
            index.db.commit()
            index.db.close()
    piece('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', 'DOS-001', '/Dossiers/DEMO/Contrat.pdf', 'e1', '2026-11-20', 'Le loyer est de 1 250 € par mois.', '')
    p.fill('#c111-saisie', 'Prépare la requête PERVENCHE et une chronologie des faits du dossier.')
    p.click('#c111 [data-c111-envoyer]')
    p.wait_for_selector('.c111-msg-vous', timeout=attente)
    verifier(banc.travailler(12) >= 1, 'P134q : la question n’a pas été prise')
    p.wait_for_selector('[data-eq134-conduire="accepter"]', timeout=attente + 8000)
    verifier('plusieurs documents' in p.inner_text('[data-eq134-travail]'), 'P134q : raison absente : ' + p.inner_text('[data-eq134-travail]'))
    s.capture(sortie / 'P134q-proposee.png')
    p.set_viewport_size({'width': 380, 'height': 800})
    verifier(p.evaluate(SANS_DEFILEMENT), 'P134q : proposition trop large (380 px)')
    p.locator('[data-eq134-travail]').screenshot(path=str(sortie / 'P134q-proposee-380.png'))
    p.set_viewport_size({'width': 1280, 'height': 900})
    p.click('[data-eq134-conduire="refuser"]')
    p.wait_for_selector('[data-eq134-travail]', state='detached', timeout=attente)
    piece("DELETE FROM docs WHERE path='/Dossiers/DEMO/Contrat.pdf'")
    with banc.desk() as d:                                     # la suite du parcours compte ses propres travaux
        d.db.execute("DELETE FROM equipes134_travaux WHERE etat='refuse'")
        d.db.commit()
    s.aller('/mon-equipe')
    p.check('[data-eq134-autonomie] input[value="propose"]')
    p.wait_for_function("() => /enregistr/i.test(document.querySelector('[data-eq134-autonomie] [role=status]')?.textContent || '')", timeout=attente)
    s.aller('/mon-equipe')
    verifier(p.is_checked('[data-eq134-autonomie] input[value="propose"]'), 'P134q : choix non retrouvé')
    p.locator('[data-eq134-autonomie]').screenshot(path=str(sortie / 'P134q-autonomie.png'))
    nom = p.locator('[data-eq134-champ="nom"]')
    nom.nth(0).fill('Lecteur PERVENCHE')
    lignes.nth(0).locator('[data-eq134-geste="descendre"]').click()
    verifier(nom.nth(1).input_value() == 'Lecteur PERVENCHE', 'P134q : agent non déplacé')
    p.select_option('[data-eq134-role]', index=1)
    verifier(lignes.count() == 8, 'P134q : agent non ajouté')
    roles = p.evaluate("() => [...document.querySelectorAll('[data-eq134-lignes] > tr')].map(x => x.dataset.role)")
    verifier(roles.index('redacteur') > max(i for i, x in enumerate(roles) if x == 'lecteur'), 'P134q : lecteur ajouté après le Rédacteur : %s' % roles)
    p.click('[data-eq134-form] button[type=submit]')
    p.wait_for_url('**/mon-equipe?equipe=*', timeout=attente)      # première équipe enregistrée : la page se rouvre à son nom
    s.aller('/mon-equipe')
    verifier(lignes.count() == 8 and nom.nth(1).input_value() == 'Lecteur PERVENCHE', 'P134q : équipe non retrouvée')
    _sombre(banc, s, 'P134q-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 800})
    s.aller('/mon-equipe')
    verifier(p.evaluate(SANS_DEFILEMENT), 'P134q : défilement horizontal (380 px)')
    s.capture(sortie / 'P134q-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.aller('/dossier?id=DOS-001&vue=missions-ia')
    p.wait_for_selector('#c111')
    p.fill('#c111-saisie', 'Prépare la réponse au retard PERVENCHE.')
    p.click('#c111 [data-eq134-confier]')
    p.wait_for_selector('[data-eq134-carte]', timeout=attente)
    s.capture(sortie / 'P134q-confier.png')
    p.click('[data-eq134-carte] button:text-is("Confier")')
    p.wait_for_selector('.c111-msg-vous:has-text("réponse au retard")', timeout=attente)
    for _ in range(12):                                        # la question met l'équipe au travail ; l'équipe, elle, attend encore son tour
        if banc.travaux('equipe134'):
            break
        verifier(banc.travailler(1) == 1, 'P134q : la question n’a pas été prise')
    p.wait_for_selector('[data-eq134-travail]', timeout=attente)
    p.click('[data-eq134-travail] summary')
    verifier(p.locator('[data-eq134-travail] li').count() == 5, 'P134q : agents suivis : ' + p.inner_text('[data-eq134-travail]'))
    s.capture(sortie / 'P134q-suivi.png')
    p.click('[data-eq134-conduire="suspendre"]')
    p.wait_for_selector('[data-eq134-conduire="reprendre"]', timeout=attente)
    verifier(banc.travailler() == 0 or not [x for x in banc.travaux('equipe134') if x['status'] == 'done'], 'P134q : l’équipe a travaillé malgré la suspension')
    p.set_viewport_size({'width': 380, 'height': 800})
    s.aller('/dossier?id=DOS-001&vue=missions-ia')              # rouverte sur un téléphone : le travail suspendu s'y retrouve
    p.wait_for_selector('[data-eq134-conduire="reprendre"]', timeout=attente)
    p.click('[data-eq134-travail] summary')
    verifier(p.evaluate(SANS_DEFILEMENT), 'P134q : défilement horizontal, suivi (380 px)')
    largeurs = p.evaluate("() => { const out = []; for (let x = document.querySelector('[data-eq134-travail]'); x && x !== document.body; x = x.parentElement) out.push([x.id || x.className, Math.round(x.getBoundingClientRect().left), Math.round(x.getBoundingClientRect().right)]); return out; }")
    verifier(largeurs[0][2] <= 380, 'P134q : suivi coupé à droite (380 px) : %s' % largeurs[:8])
    depasse = p.evaluate("() => [...document.querySelectorAll('.c111-bas *')].filter(x => x.offsetParent && !x.closest('.sr-only') && x.getBoundingClientRect().right > 380).map(x => [x.tagName, x.className, x.textContent.trim().slice(0, 40), Math.round(x.getBoundingClientRect().right)])")
    verifier(not depasse, 'P134q : zone de saisie coupée à droite (380 px) : %s' % depasse[:8])
    p.locator('[data-eq134-travail]').screenshot(path=str(sortie / 'P134q-suivi-380.png'))
    p.click('[data-eq134-conduire="reprendre"]')
    p.wait_for_selector('[data-eq134-conduire="suspendre"]', timeout=attente)
    verifier(banc.travailler() >= 1, 'P134q : aucun travail exécuté par le banc')
    with banc.desk() as d:
        verifier(d.db.execute('SELECT count(*) FROM equipes134_travaux').fetchone()[0] == 1, 'P134q : travail non confié')
        import json
        ident, _ = d.db.execute('SELECT id,contenu FROM equipes134_travaux').fetchone()      # un travail rendu, puis une pièce arrivée depuis (données fictives)
        rendu = {'texte': 'Le loyer est de 1 250 € par mois.', 'exigences': [], 'calculs': [], 'controle': {}, 'a_verifier': [], 'constats': [], 'refaits': []}
        fil, message = d.db.execute('SELECT fil,message FROM equipes134_travaux').fetchone()
        base = {'rendu': rendu, 'droit': [], 'reperes': {}, 'connues': {}, 'tache': {'matter': 'DOS-001', 'auteur': 'cabinet', 'fil133': fil, 'message133': message}}
        d.db.execute("UPDATE equipes134_travaux SET etat='fait',contenu=? WHERE id=?", (json.dumps({'resultats': [{'cle': 'fictif', 'nom': 'Rédacteur', 'role': 'redacteur', 'etat': 'fait', 'motif': '', 'ia': 'IA',
                                                                                                                 'duree': 60, 'notes': '', 'lignes': []}], 'base': base}), ident))
        d.db.commit()
        index = DocumentIndex(d.c['state_dir'])
        index.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', '/Dossiers/DEMO/Avenant.pdf', 'e1', '2026-11-20', 'Le loyer est porté à 1 300 € par mois.', ''))
        index.db.commit()
        index.db.close()
    with banc.desk() as d:                                     # l'IA d'un agent ne répond pas : attente dite, agent nommé
        x = d.db.execute('SELECT id,equipe,etat FROM equipes134_travaux').fetchone()
        eq = json.loads(x['equipe'])
        eq['agents'][0]['ia'] = {'connexion': 'ollama', 'modele': 'absente:7b'}
        d.db.execute("UPDATE equipes134_travaux SET etat='en_cours',reponse=NULL,equipe=? WHERE id=?", (json.dumps(eq), x['id']))
        d.db.commit()
    s.aller('/dossier?id=DOS-001&vue=missions-ia')
    p.wait_for_selector('[data-eq134-conduire="remplacer"]', timeout=attente)
    verifier('Agent arrêté' in p.inner_text('[data-eq134-travail]'), 'P134q : agent arrêté non nommé')
    p.locator('[data-eq134-travail]').screenshot(path=str(sortie / 'P134q-ia-absente.png'))
    with banc.desk() as d:
        d.db.execute("UPDATE equipes134_travaux SET etat='fait',reponse=1,equipe=? WHERE id=?", (x['equipe'], x['id']))
        d.db.commit()
    s.aller('/dossier?id=DOS-001&vue=missions-ia')
    p.wait_for_selector('[data-eq134-travail] textarea', timeout=attente)
    verifier('depuis ce travail' in p.inner_text('[data-eq134-travail]'), 'P134q : pièce nouvelle non annoncée')
    p.set_viewport_size({'width': 380, 'height': 800})
    verifier(p.evaluate(SANS_DEFILEMENT), 'P134q : défilement horizontal, mise à jour (380 px)')
    p.locator('[data-eq134-travail]').screenshot(path=str(sortie / 'P134q-maj-380.png'))
    p.set_viewport_size({'width': 1280, 'height': 900})
    if p.locator('[data-eq134-maj]').count():
        p.locator('[data-eq134-maj]').first.click()
        verifier(p.locator('[data-eq134-travail] textarea').count() == 1, 'P134q : deux cartes pour le même travail')
    p.locator('[data-eq134-travail] textarea').fill('Le loyer est de 1 300 €.')
    p.locator('[data-eq134-travail] .ax-btn:not(.ghost)').click()
    p.wait_for_selector('[data-eq134-conduire="suspendre"]', timeout=attente)
    verifier(len(banc.travaux('equipe134')) >= 2, 'P134q : mise à jour non lancée')
    banc.travailler()
    s.propre('Mon équipe')


def p134m_connecteurs(banc, s):
    """« Mes connecteurs » : ajout avec clé, clé refusée dite, outils choisis ; dans la discussion, le texte exact est montré avant le premier envoi. Faux service, clé fictive."""
    import socket
    from unittest.mock import patch
    from parcours_delai import facteur
    from parcours_p120r import CONTRASTES
    if str(TESTS) not in sys.path:
        sys.path.insert(0, str(TESTS))
    from test_v56134_mcp import CLE, PUBLIC, URL, Serveur
    from agent import mcp_perso134 as M
    p, attente, sortie, serveur, vraie = s.page, int(10000 * facteur()), Path(banc.sortie), Serveur(CLE), socket.getaddrinfo
    p.on('dialog', lambda d: d.accept())

    def adresses(hote, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (PUBLIC, port))] if str(hote).endswith('.test') else vraie(hote, port, *a, **k)

    def lisible(nom, zone):
        r = p.evaluate(CONTRASTES, [4.5, zone + ' *'])
        verifier(r['nombre'] and not r['faibles'], 'P134m : contraste, %s : %s' % (nom, r['faibles'][:5]))

    def envoyer(etat):
        with p.expect_navigation(timeout=attente):           # la page se recharge après chaque geste
            p.click(etat)
        p.wait_for_selector('.m134-carte', timeout=attente)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    with patch.object(M, 'OUVRIR', lambda d, f: serveur(d, f)), patch.object(M.socket, 'getaddrinfo', adresses):
        s.aller('/mes-connecteurs')
        verifier(p.locator('#ajouter[open]').count() == 1, 'P134m : formulaire d’ajout fermé alors qu’il n’y a aucun connecteur')
        verifier(not p.is_visible('#ajouter input[name=cle]'), 'P134m : clé demandée pour un accès sans clé')
        s.capture(sortie / 'P134m-vide.png')
        p.fill('#ajouter input[name=nom]', 'Lexia PERVENCHE')
        p.fill('#ajouter input[name=url]', URL)
        p.select_option('#ajouter select[name=acces]', 'cle')
        p.fill('#ajouter input[name=cle]', 'cle-fictive-fausse')
        envoyer('#ajouter > form button[type=submit]')
        verifier(p.locator('.m134-carte .m134-alerte').count() >= 1, 'P134m : clé refusée non dite : ' + p.inner_text('.m134-carte'))
        s.capture(sortie / 'P134m-refus.png')
        p.click('.m134-carte summary:text-is("Modifier")')
        p.fill('.m134-carte form[data-m134=modifier] input[name=cle]', CLE)
        envoyer('.m134-carte form[data-m134=modifier] button[type=submit]')
        cases = p.locator('.m134-carte input[name=permis]')
        verifier(cases.count() == 3, 'P134m : trois outils attendus : ' + p.inner_text('.m134-carte'))
        coches = p.evaluate("() => [...document.querySelectorAll('.m134-carte input[name=permis]:checked')].map(x => x.value)")
        verifier('send_letter' not in coches and 'search_cases' in coches, 'P134m : cases proposées : %s' % coches)
        verifier(CLE not in p.content(), 'P134m : la clé est revenue dans la page')
        lisible('outils', '.m134')
        s.capture(sortie / 'P134m-outils.png')
        envoyer('.m134-carte form[data-m134=outils] button[type=submit]')
        if p.locator('.m134-carte button:text-is("Activer")').count():
            envoyer('.m134-carte button:text-is("Activer")')
        verifier('écrivez par exemple' in p.inner_text('.m134-carte'), 'P134m : connecteur non prêt : ' + p.inner_text('.m134-carte'))
        _sombre(banc, s, 'P134m-sombre.png')
        p.set_viewport_size({'width': 380, 'height': 820})
        s.aller('/mes-connecteurs')
        verifier(p.evaluate(SANS_DEFILEMENT), 'P134m : défilement horizontal (380 px)')
        s.capture(sortie / 'P134m-380.png')
        p.set_viewport_size({'width': 1280, 'height': 900})
        s.aller('/dossier?id=DOS-001&vue=missions-ia')
        p.wait_for_selector('#c111')
        p.fill('#c111-saisie', 'Avec le connecteur Lexia PERVENCHE, cherche la jurisprudence sur le bail commercial')
        p.click('#c111 [data-c111-envoyer]')
        p.wait_for_selector('.c111-msg-vous:has-text("bail commercial")', timeout=attente)
        verifier(banc.travailler(12) >= 1, 'P134m : la question n’a pas été prise')
        p.wait_for_selector('#c111 .m134-suivi textarea', timeout=attente + 25000)
        verifier(not serveur.recus, 'P134m : une question est partie sans accord')
        verifier('bail commercial' in p.input_value('#c111 .m134-suivi textarea'), 'P134m : texte exact non montré')
        lisible('envoi', '#c111 .m134-suivi')
        VISIBLE = ("(zone) => { const b = [...document.querySelectorAll(zone + ' .m134-suivi button')].find(x => x.textContent === 'Envoyer'); b.scrollIntoView({block: 'nearest'}); "
                   "const r = b.getBoundingClientRect(), dessus = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return b === dessus || b.contains(dessus); }")
        verifier(p.evaluate(VISIBLE, '#c111'), 'P134m : bouton d’envoi caché (1 280 px)')
        s.capture(sortie / 'P134m-envoi.png')
        p.set_viewport_size({'width': 380, 'height': 820})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'P134m : défilement horizontal, envoi (380 px)')
        depasse = p.evaluate("() => [...document.querySelectorAll('#c111 .m134-suivi *')].filter(x => x.offsetParent && x.getBoundingClientRect().right > 380).map(x => x.tagName)")
        verifier(not depasse, 'P134m : carte coupée à droite (380 px) : %s' % depasse)
        verifier(p.evaluate(VISIBLE, '#c111'), 'P134m : bouton d’envoi caché (380 px)')
        p.screenshot(path=str(sortie / 'P134m-envoi-380.png'))
        with banc.desk() as d:
            fil = d.db.execute('SELECT thread_id FROM assistant_messages ORDER BY id DESC LIMIT 1').fetchone()[0]
        for largeur in (1280, 380):                          # la même carte dans « Discussions IA » et dans le volet de l'assistant
            p.set_viewport_size({'width': largeur, 'height': 900 if largeur == 1280 else 820})
            s.aller('/assistant?vue=historique&thread=' + fil)
            p.wait_for_selector('.h109-detail .m134-suivi textarea', timeout=attente)
            verifier(p.evaluate(VISIBLE, '.h109-detail'), 'P134m : bouton d’envoi caché, Discussions IA (%d px)' % largeur)
            verifier(p.evaluate(SANS_DEFILEMENT), 'P134m : défilement horizontal, Discussions IA (%d px)' % largeur)
            p.screenshot(path=str(sortie / ('P134m-discussions-%d.png' % largeur)))
            s.aller('/aujourdhui')
            if p.locator('#ws-ai-dock').is_hidden():
                p.click('#ws-ai-launcher')
            p.wait_for_selector('#ws-ai-dock .m134-suivi textarea', timeout=attente)
            verifier(p.evaluate(VISIBLE, '#ws-ai-dock'), 'P134m : bouton d’envoi caché, volet (%d px)' % largeur)
            coupes = p.evaluate("() => { const d = document.querySelector('.ws-ai-sendrow').getBoundingClientRect(); return [...document.querySelectorAll('.ws-ai-sendrow > *')]"
                                ".filter(x => x.offsetParent && x.getBoundingClientRect().right > d.right + 1).map(x => x.id || x.className); }")
            verifier(not coupes, 'P134m : bouton du volet coupé à droite (%d px) : %s' % (largeur, coupes))
            p.screenshot(path=str(sortie / ('P134m-volet-%d.png' % largeur)))
        s.aller('/dossier?id=DOS-001&vue=missions-ia')
        p.wait_for_selector('#c111 .m134-suivi textarea', timeout=attente)
        p.click('#c111 .m134-suivi button:text-is("Envoyer")')
        p.wait_for_selector('#c111 .m134-suivi', state='detached', timeout=attente)
        verifier(banc.travailler(12) >= 1, 'P134m : l’envoi confirmé n’a pas été fait')
        verifier(len(serveur.recus) == 1 and serveur.recus[0][0] == 'search_cases', 'P134m : appels reçus : %s' % serveur.recus)
        p.set_viewport_size({'width': 1280, 'height': 900})
        s.aller('/mes-connecteurs')
        with p.expect_navigation(timeout=attente):
            p.click('.m134-carte button:text-is("Retirer")')
        p.wait_for_selector('#ajouter', timeout=attente)
        verifier(p.locator('.m134-carte').count() == 0, 'P134m : connecteur non retiré')
    s.propre('Mes connecteurs')


PARCOURS = (('P134m', 'Mes connecteurs : clé refusée puis acceptée, outils choisis, texte montré avant le premier envoi (faux service, 1 280 et 380 px, sombre)', p134m_connecteurs),
            ('P134q', 'Mon équipe : tableau des agents modifié et retrouvé, travail confié depuis un dossier (1 280 et 380 px, sombre)', p134q_equipe),
            ('P134l', 'Réponse au premier plan : mise en forme, une seule taille, réglages repliés (volet, Missions, Assistant, 380 px, sombre)', p134l_lecture),
            ('P134k', 'Demande en échec : motif, « Relancer » et « Revenir au choix automatique » sur place (Missions, Assistant)', p134k_echec),
            ('P134v', 'Volet de l’assistant : réponse sans cadre, loupes, IA et outils employés, document Word à côté et repliable (1 440 et 390 px, sombre)', p134v_volet),
            ('P134e', 'Réponse affichée pendant qu’elle s’écrit (discussion et panneau), export PDF, discussions dans Ctrl+K', p134e_ecriture),
            ('P134i', 'Paramètres › IA › Intelligence juridique et performances : quatre modes, IA de contrôle en option (1 280 et 380 px, sombre)', p134i_modes),
            ('P134c', 'Produire › sept cartes : trame du droit du dossier (France, Allemagne), refus expliqué (États-Unis) (1 280 et 380 px, sombre)', p134c_cartes),
            ('P134s', 'Paramètres › Recherche juridique : vrai niveau d’une source, essai réussi puis clé refusée (services simulés, 1 280 et 380 px)', p134s_sources),
            ('P134a', 'Conduite des dossiers : choix de la base, plan d’un impayé, montants, validation, voie (1 280 et 380 px, sombre)', p134a_conduite),
            ('P134r', 'Recherche dans les pièces : quatre modes, laboratoire, nouvel index préparé à côté, comparé, choisi, puis retour (faux Ollama, 1 280 et 380 px, sombre)', p134r_recherche))
