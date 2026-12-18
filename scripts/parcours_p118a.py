"""5.6.118 (lot O, cas 2, recette O3) : parcours P118a du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun
service réel).

Dossier fictif DOS-003, société fictive KERVILAC SAS (fiche Corporate du banc). Assistant de la page Missions, dossier DOS-003 :
« Rédige les CGV de la société KERVILAC » →
1. mission complexe (parcours « Acte juridique ») exécutée par le banc (faux modèle local qui répond selon le schéma demandé ; aucun
   connecteur juridique : la recherche est signalée « à vérifier ») ;
2. questions REGROUPÉES dans la carte « Résultat à valider » : clientèle visée (CGV entre professionnels ou aux consommateurs), produits,
   ville du tribunal… ; réponses en un seul envoi ;
3. carte complète : acte Word (modèle du cabinet ou Word générique) et PDF rouvert, « Reste à vérifier » ; fichiers relus sur le disque ;
4. « J'ai tout relu : valider l'ensemble » (empreinte d'ensemble) ; rien n'est envoyé (SMTP interdit pendant le parcours) ;
5. correction ciblée du PDF : seule cette partie est refaite (texte et Word conservés, aucun appel au modèle), nouvelle empreinte.
Captures 1920 × 1080 (questions, résultat, validation, correction) et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni
requête hors du banc.
"""
import shutil
import hashlib
import json
from pathlib import Path

import parcours_p109h as H
import parcours_p118o as O

DOSSIER_ID = 'DOS-003'
DEMANDE = 'Rédige les CGV de la société KERVILAC'
PRODUITS = 'matériel de cuisine professionnel (fictif)'



def _libreoffice_present():
    """5.6.119 (lot 0, 0.8) : même recherche que le produit (portable.which), qui honore AXIORHUB_SANS_OUTILS en essai."""
    from agent.portable import which
    return bool(which('libreoffice') or which('soffice'))

def verifier(condition, message):
    H._nav().verifier(condition, message)


def _corps(corps):
    try:
        contenu = (corps.get('messages') or [{}])[-1].get('content') or ''
        return json.loads(contenu.split('\n\n', 1)[1]) if '\n\n' in contenu else json.loads(contenu)
    except (TypeError, ValueError, IndexError):
        return {}


def reponse_acte(corps):
    """Faux modèle du banc pour la rédaction d'un acte : plan = sections de la trame transmise ; chaque section rédigée avec un texte fictif ;
    contrôleur sans défaut. Rien d'autre n'est inventé."""
    props = (corps.get('format') or {}).get('properties', {}) if isinstance(corps.get('format'), dict) else {}
    donnees = _corps(corps)
    if 'defauts' in props:
        return json.dumps({'defauts': [], 'affirmations_sans_appui': [], 'couverture_complete': True})
    trame = donnees.get('trame_bibliotheque') or {}
    if 'sections' in props and 'nom_fichier' in props:
        titres = trame.get('sections_attendues') or ['Objet', 'Conditions']
        return json.dumps({'titre': 'Conditions générales de vente', 'nom_fichier': 'CGV KERVILAC', 'sections': [{'titre': t, 'objet': 'Article ' + t} for t in titres]})
    if 'paragraphes' in props and 'nom_fichier' not in props:
        titre = (donnees.get('section_a_rediger') or {}).get('titre', 'Section')
        return json.dumps({'paragraphes': [{'style': 'texte', 'texte': 'Stipulation fictive de l’article « %s » pour KERVILAC SAS, reprise de la trame du cabinet.' % titre}],
                           'sources': [], 'a_completer': []})
    if 'paragraphes' in props:
        return json.dumps({'titre': 'Conditions générales de vente', 'nom_fichier': 'CGV KERVILAC',
                           'paragraphes': [{'style': 'texte', 'texte': 'Conditions générales de vente fictives de KERVILAC SAS.'}], 'sources': [], 'a_completer': []})
    return O.reponse_mission(corps)


def preparer(banc):
    from agent import corporate5636 as co
    with banc.desk() as d:
        co.schema(d)
        now = d.now()
        d.db.execute('INSERT OR IGNORE INTO companies5636(id,denomination,forme,capital,nominal,siege,rcs,siren,objet,matter,created,updated) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', ('banc-kervilac', 'KERVILAC', 'SAS', '10000', '1', '12 rue Fictive, 35000 Rennes', 'Rennes', '900000001',
                                                         'Vente de matériel (fictif)', DOSSIER_ID, now, now))
        d.db.commit()


def _repondre(p, carte):
    repliees = carte.locator('details.r118-repliees')
    if repliees.count():
        repliees.locator('summary').click()
    for q in carte.locator('fieldset.r118-question').all():
        legende = q.locator('legend').inner_text()
        if q.locator('input[type="radio"]').count():
            libelles = [l.inner_text() for l in q.locator('label.r118-choix').all()]
            cible = next((i for i, t in enumerate(libelles) if 'professionnels' in t or t.strip() == 'Oui'), 0)
            q.locator('input[type="radio"]').nth(cible).check()
        elif 'Produits' in legende:
            q.locator('input[type="text"]').fill(PRODUITS)
        elif 'tribunal' in legende:
            q.locator('input[type="text"]').fill('Rennes')
    with p.expect_response(lambda r: '/m56118/resultat/repondre' in r.url) as rep:
        carte.locator('form.r118-questions button[type="submit"]').click()
    verifier(rep.value.ok, 'réponses refusées (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))


def p118a_acte(banc, s):
    import smtplib
    p = s.page
    sortie = Path(banc.sortie)
    preparer(banc)
    avant_modele = banc.modele.reponse
    banc.modele.reponse = reponse_acte
    smtp = smtplib.SMTP, smtplib.SMTP_SSL

    def interdit(*_a, **_k):
        raise AssertionError('P118a : envoi SMTP tenté')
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
        p.select_option('#ws-ai-matter', DOSSIER_ID)
        p.fill('#ws-ai-question', DEMANDE)
        with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'demande refusée (HTTP %d)' % rep.value.status)
        cree = rep.value.json()
        verifier(cree.get('kind') == 'mission5614' and cree.get('resultat118'), 'la demande n’a pas créé une mission complète : %s' % str(cree)[:300])
        mission = cree['resultat118']['mission']
        with banc.desk() as d:
            verifier(d.db.execute('SELECT parcours FROM missions5614 WHERE id=?', (mission,)).fetchone()['parcours'] == 'acte', 'parcours « acte » attendu')
        p.wait_for_selector('#ws-ai-current .mission567-card .r118-carte', timeout=20000)

        # ------------------------------------------------------------------ 2. questions regroupées
        verifier(O._travailler(banc) >= 3, 'les tâches de la mission n’ont pas été exécutées')
        premieres = None
        for _ in range(3):
            p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte .r118-etat"); return c && ["questions", "a_valider"].includes(c.dataset.etat); }',
                                timeout=60000)
            if O._etat(p) == 'a_valider' and not p.locator('#ws-ai-current .r118-carte form.r118-questions').count():
                break
            p.wait_for_selector('#ws-ai-current .r118-carte form.r118-questions fieldset', timeout=20000)
            p.wait_for_timeout(600)
            texte = O._texte(p)
            if premieres is None:
                for morceau in ('Questions à trancher', 'Indispensable pour cette étape', 'Clientèle visée', 'Clients professionnels (CGV B2B)',
                                'Consommateurs (CGV B2C)', 'Produits ou services'):
                    verifier(morceau in texte, '« %s » absent des questions : %r' % (morceau, texte[:900]))
                with banc.desk() as d:
                    verifier(not d.db.execute("SELECT COUNT(*) FROM tasks5614 WHERE mission=? AND task_type='acte_redaction' AND artifact<>''", (mission,)).fetchone()[0],
                             'l’acte a été rédigé avant les réponses')
                verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, questions (1920 × 1080)')
                O._voir(p, 'form.r118-questions')
                s.capture(sortie / 'P118a-questions-1920.png')
                premieres = True
            _repondre(p, O._carte(p))
            O._travailler(banc)
        O._attendre_etat(p, 'a_valider')
        s.propre('Mission « acte » et questions regroupées (1920 × 1080)')

        # ------------------------------------------------------------------ 3. carte complète
        p.wait_for_selector('#ws-ai-current .r118-carte .r118-elements', timeout=20000)
        # 5.6.124 : la carte peut être redessinée une dernière fois (la partie « Résultat à valider » se relit à part) : on attend son contenu
        p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte"); return c && c.innerText.includes("Résultat à valider") && '
                            'c.innerText.includes("Acte (Word)"); }', timeout=30000)
        p.wait_for_timeout(600)
        texte = O._texte(p)
        for morceau in ('Résultat à valider', 'Acte (Word)', 'Acte (PDF', 'Conditions générales de vente (professionnels)', 'Reste à vérifier',
                        'Aucune référence juridique vérifiée', 'J’ai tout relu : valider l’ensemble', 'Rien n’a été envoyé, déposé ni signé'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1500]))
        rep = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return [r.status, await r.json()]; }',
                         banc.url + '/api440/m56118/resultat/carte?mission=' + mission)
        verifier(rep[0] == 200, 'carte illisible (HTTP %s)' % rep[0])
        donnees = rep[1]
        verifier([e['role'] for e in donnees['elements']] == ['acte_word', 'acte_pdf'], 'éléments : %s' % [e['role'] for e in donnees['elements']])
        verifier({x['code'] for x in donnees['parties']} == {'acte_texte', 'acte_word', 'acte_pdf'}, 'parties : %s' % donnees['parties'])
        for e in donnees['elements']:
            if e['chemin']:
                f = Path(banc.cloud) / e['chemin'].lstrip('/')
                verifier(f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == e['sha256'], 'fichier absent ou différent : %s' % e['chemin'])
        word = donnees['elements'][0]
        servi = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); const b = new Uint8Array(await r.arrayBuffer()); '
                           'const h = await crypto.subtle.digest("SHA-256", b); return [r.status, [...new Uint8Array(h)].map(x => x.toString(16).padStart(2, "0")).join("")]; }',
                           banc.url + '/api440/m56118/resultat/fichier?mission=%s&n=%d' % (mission, word['n']))
        verifier(servi[0] == 200 and servi[1] == word['sha256'], 'Word servi différent : %s' % servi)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, résultat (1920 × 1080)')
        O._voir(p, '.r118-elements')
        s.capture(sortie / 'P118a-resultat-1920.png')
        s.propre('Acte complet à valider (1920 × 1080)')

        # ------------------------------------------------------------------ 4. même carte à 390 px
        p.set_viewport_size({'width': 390, 'height': 1800})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        deborde = p.evaluate('() => { const c = document.querySelector("#ws-ai-current .r118-carte"); return c ? c.scrollWidth - c.clientWidth : -1; }')
        verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
        bouton = O._carte(p).locator('button.r118-valider')
        bouton.scroll_into_view_if_needed()
        verifier(bouton.is_visible(), '« J’ai tout relu : valider l’ensemble » invisible à 390 px')
        O._carte(p).locator('.r118-tete').scroll_into_view_if_needed()
        O._capture_390(p, sortie / 'P118a-resultat-390.png')
        s.propre('Carte de l’acte à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.wait_for_timeout(300)

        # ------------------------------------------------------------------ 5. validation de l'ensemble
        with p.expect_response(lambda r: '/m56118/resultat/valider' in r.url) as rep:
            O._carte(p).locator('button.r118-valider').click()
        verifier(rep.value.ok, 'validation refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        valide = rep.value.json()
        verifier(valide['etat'] == 'validee' and valide['validation']['sha256'] == donnees['empreinte'], 'validation : %s' % str(valide)[:300])
        verifier(valide['envoye'] is False, 'la carte annonce un envoi')
        O._attendre_etat(p, 'validee', 20000)
        O._voir(p, '.r118-tete')
        s.capture(sortie / 'P118a-valide-1920.png')
        s.propre('Acte validé (1920 × 1080)')

        # ------------------------------------------------------------------ 6. correction ciblée du PDF
        with banc.desk() as d:
            avant = {r['code']: r['artifact'] for r in d.db.execute('SELECT code, artifact FROM tasks5614 WHERE mission=?', (mission,))}
        appels = banc.modele.nombre()
        carte = O._carte(p)
        carte.locator('details.r118-correction summary').click()
        carte.locator('select.r118-partie').select_option('acte_pdf')
        carte.locator('input.r118-consigne').fill('Refaire le PDF de l’acte')
        with p.expect_response(lambda r: '/m56118/resultat/corriger' in r.url) as rep:
            carte.locator('button.r118-corriger').click()
        verifier(rep.value.ok, 'correction refusée (HTTP %d)' % rep.value.status)
        O._travailler(banc)
        O._attendre_etat(p, 'a_valider')
        with banc.desk() as d:
            apres = {r['code']: r['artifact'] for r in d.db.execute('SELECT code, artifact FROM tasks5614 WHERE mission=?', (mission,))}
        for code in ('A01', 'A02', 'A03', 'A05', 'A06'):
            verifier(apres[code] == avant[code], 'la correction du PDF a refait la tâche %s' % code)
        verifier(apres['A07'] != avant['A07'], 'le PDF n’a pas été refait')
        verifier(banc.modele.nombre() == appels, 'la correction du PDF a appelé le modèle (%d)' % (banc.modele.nombre() - appels))
        rep = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return await r.json(); }',
                         banc.url + '/api440/m56118/resultat/carte?mission=' + mission)
        verifier(rep['validable'], 'ensemble non validable après la correction')
        if _libreoffice_present():   # sans LibreOffice, le PDF reste « non produit » : même contenu, même empreinte
            verifier(rep['empreinte'] != donnees['empreinte'], 'nouvelle empreinte attendue après la correction')
        O._voir(p, '.r118-elements')
        s.capture(sortie / 'P118a-correction-1920.png')
        s.propre('Correction ciblée du PDF de l’acte (1920 × 1080)')
    finally:
        smtplib.SMTP, smtplib.SMTP_SSL = smtp
        banc.modele.reponse = avant_modele


PARCOURS = (('P118a', 'Mission « Rédige les CGV de la société KERVILAC » → questions regroupées → acte complet à valider (Word et PDF rouvert, reste à '
             'vérifier) → validation de l’ensemble → correction ciblée du PDF (1920, 390 px)', p118a_acte),)
