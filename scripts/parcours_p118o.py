"""5.6.118 (lot O, cas 1, recette O3) : parcours P118o du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun
service réel).

Dossier fictif DOS-001 « DURAND c. MARTIN » : nos conclusions, des conclusions adverses fictives de MARTIN et des pièces fictives (dont deux
fichiers portant le n° 4). Assistant de la page Missions, dossier DOS-001 : « Réponds aux dernières conclusions de MARTIN » →
1. mission complexe (parcours « Conclusions en réponse ») exécutée par le banc (faux modèle local qui répond selon le schéma demandé ; aucun
   connecteur juridique : la recherche est signalée « à vérifier ») ;
2. questions REGROUPÉES dans la carte « Résultat à valider » : pièce n° 4 en doute (deux fichiers), destinataire du projet RPVA (et, si le
   dossier compte plusieurs conclusions, le choix des écritures) ; réponses en un seul envoi ;
3. carte complète : conclusions Word, PDF rouvert, bordereau Word et PDF, pièces numérotées et tamponnées, dossier fusionné, projet de message
   RPVA (état « projet », aucun code émis), « Reste à vérifier » ; fichiers relus sur le disque (empreintes) ;
4. « J'ai tout relu : valider l'ensemble » (empreinte d'ensemble) ; rien n'est envoyé (SMTP interdit pendant le parcours) ;
5. correction ciblée du PDF : seule cette partie est refaite (conclusions, bordereau et pièces conservés), nouvelle empreinte à valider.
Captures 1920 × 1080 (questions, résultat, validation, correction) et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni
requête hors du banc.
"""
import shutil
import hashlib
import json
from pathlib import Path

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
DOSSIER = 'Dossiers/DOS-001 - DURAND c. MARTIN'
DEMANDE = 'Réponds aux dernières conclusions de MARTIN'
DESTINATAIRE = 'Maître KERVILAC, avocat de MARTIN'
TEXTE_SECTION = ('Conclusions pour DURAND, demandeur, RG n° 24/01234. Faits et procédure : le contrat (pièce n° 1) et la facture (pièce n° 2) sont '
                 'produits. Discussion : l’attestation (pièce n° 4) répond aux moyens adverses ; les prétentions antérieures sont maintenues. '
                 'PAR CES MOTIFS, condamner MARTIN au paiement, au titre de l’article 700 et aux dépens. Bordereau des pièces communiquées ci-après.')



def _libreoffice_present():
    """5.6.119 (lot 0, 0.8) : même recherche que le produit (portable.which), qui honore AXIORHUB_SANS_OUTILS en essai."""
    from agent.portable import which
    return bool(which('libreoffice') or which('soffice'))

def verifier(condition, message):
    H._nav().verifier(condition, message)


def reponse_mission(corps):
    """Faux modèle du banc pour la mission : répond selon le schéma demandé (cadrage, analyses, sections, contrôle), sans rien inventer
    d'autre que le texte fictif de la section."""
    props = (corps.get('format') or {}).get('properties', {}) if isinstance(corps.get('format'), dict) else {}
    try:
        donnees = json.loads((corps.get('messages') or [{}])[-1].get('content') or '{}')
    except (TypeError, ValueError):
        donnees = {}
    if 'objectif' in props:
        return json.dumps({'objectif': 'Répondre aux conclusions de MARTIN', 'pretentions_envisagees': ['paiement de la facture'], 'delai': '', 'juridiction': 'tj',
                           'voie': 'fond', 'representation': 'avocat', 'champs_manquants': [], 'summary': 'Cadrage fait'})
    if 'defauts' in props:
        return json.dumps({'defauts': [], 'affirmations_sans_appui': [], 'couverture_complete': True})
    if 'sections' in props:
        return json.dumps({'sections': [], 'summary': 'Aucune correction'})
    if 'paragraphes' in props:
        return json.dumps({'titre': str(donnees.get('section') or 'Section'), 'paragraphes': [{'style': 'texte', 'texte': TEXTE_SECTION, 'source_ids': []}],
                           'a_completer': [], 'summary': 'Section rédigée'})
    if 'items' in props:
        return json.dumps({'items': [{'texte': 'Moyen adverse : la facture serait contestée', 'statut': 'allegue', 'source_ids': []}], 'champs_manquants': [], 'notes': [],
                           'summary': '1 élément'})
    return H._nav().reponse_fictive(corps)


def _pdf(*lignes):
    from agent import pieces56117 as P
    return P.pdf_texte([(False, 11.0, l) for l in lignes])


def preparer(banc):
    racine = Path(banc.cloud) / DOSSIER
    docx = H._nav().docx_fictif
    fichiers = {
        'Procédure/Conclusions DURAND 2026-10-01.docx': docx('CONCLUSIONS pour DURAND', 'RG n° 24/01234', 'Nous demandons le paiement de la facture (fictif).'),
        'Procédure/Conclusions adverses MARTIN 2026-11-25.docx': docx('CONCLUSIONS pour MARTIN (fictives)', 'La facture serait contestée.', 'PAR CES MOTIFS débouter DURAND.'),
        'Pièces/01 - Contrat de prestation.pdf': _pdf('CONTRAT DE PRESTATION fictif entre DURAND et MARTIN'),
        'Pièces/02 - Facture KERVILAC.pdf': _pdf('FACTURE fictive KERVILAC'),
        'Pièces/04 - Attestation ZORVAL.pdf': _pdf('ATTESTATION fictive de M. ZORVAL'),
        'Pièces/04 - Attestation ZORVAL signée.pdf': _pdf('ATTESTATION signée fictive de M. ZORVAL'),
    }
    for rel, data in fichiers.items():
        f = racine / rel
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
    return racine


def _carte(p):
    return p.locator('#ws-ai-current .mission567-card .r118-carte').first


def _travailler(banc, tours=12):
    total = 0
    for _ in range(tours):
        n = banc.travailler(limite=40)
        total += n
        if not n:
            break
    return total


def _etat(p):
    return p.evaluate('() => (document.querySelector("#ws-ai-current .r118-carte .r118-etat") || {dataset: {}}).dataset.etat || ""')


def _texte(p):
    """Texte de la carte lu d'un seul coup dans la page (la carte peut être redessinée entre deux lectures)."""
    # 5.6.134 (essai 12) : pendant qu'elle se redessine, la carte est absente ou vide un instant ; on attend son texte, cinq secondes au plus
    return p.evaluate("""async () => {
        const lire = () => (document.querySelector("#ws-ai-current .r118-carte") || {}).innerText || "";
        for (let n = 0; n < 50 && !lire().trim(); n++) await new Promise((r) => setTimeout(r, 100));
        return lire();
    }""")


def _attendre_etat(p, etat, delai=60000):
    p.wait_for_function('(e) => { const c = document.querySelector("#ws-ai-current .r118-carte .r118-etat"); return c && c.dataset.etat === e; }', arg=etat, timeout=delai)


def _voir(p, selecteur):
    """Fait défiler jusqu'à l'élément de la carte (la carte peut être redessinée par l'actualisation du volet : sélecteur relu à chaque fois)."""
    p.wait_for_selector('#ws-ai-current .r118-carte ' + selecteur, timeout=20000)
    p.evaluate('(s) => { const n = document.querySelector("#ws-ai-current .r118-carte " + s); if (n) n.scrollIntoView({block: "start"}); }', selecteur)
    p.wait_for_timeout(300)


def _capture_390(p, chemin):
    p.evaluate("() => document.querySelectorAll('.cx48-user, .ws-user, #cx48-ident, #cx48-pass').forEach(n => { n.style.visibility = 'hidden'; })")
    p.screenshot(path=str(chemin), full_page=True)


def _repondre(p, carte):
    """Répond à toutes les questions affichées : pièce en doute → le fichier « signée » ; destinataire RPVA ; écritures → nos conclusions
    du 2026-10-01 et les conclusions adverses de MARTIN."""
    repliees = carte.locator('details.r118-repliees')
    if repliees.count():
        repliees.locator('summary').click()
    for q in carte.locator('fieldset.r118-question').all():
        legende = q.locator('legend').inner_text()
        if q.locator('input[type="radio"]').count():
            libelles = [l.inner_text() for l in q.locator('label.r118-choix').all()]
            if 'Pièce n°' in legende:
                cible = next(i for i, t in enumerate(libelles) if 'signée' in t)
            elif 'adverses' in legende:
                cible = next(i for i, t in enumerate(libelles) if 'adverses MARTIN' in t)
            elif 'Nos dernières' in legende:
                cible = next(i for i, t in enumerate(libelles) if 'DURAND 2026-10-01' in t)
            else:
                cible = 0
            q.locator('input[type="radio"]').nth(cible).check()
        elif 'Destinataire' in legende:
            q.locator('input[type="text"]').fill(DESTINATAIRE)
            # 5.6.134 (essai 14) : la carte relue pendant la frappe garde le champ, le texte et le curseur ; rien ne part dans la zone de question
            p.evaluate('() => window.axh567Relire(document.querySelector("#ws-ai-current").firstElementChild.dataset.missionId)')
            p.wait_for_timeout(1000)
            p.keyboard.type('X')
            p.keyboard.press('Backspace')
            etat = p.evaluate('() => { const a = document.activeElement; return [!!a.closest(".r118-carte"), a.value || "", document.querySelector("#ws-ai-question").value]; }')
            verifier(etat == [True, DESTINATAIRE, ''], 'saisie perdue pendant une mise à jour de la carte : %s' % etat)
    with p.expect_response(lambda r: '/m56118/resultat/repondre' in r.url) as rep:
        carte.locator('form.r118-questions button[type="submit"]').click()
    verifier(rep.value.ok, 'réponses refusées (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))


def p118o_conclusions(banc, s):
    import smtplib
    p = s.page
    sortie = Path(banc.sortie)
    racine = preparer(banc)
    avant_modele = banc.modele.reponse
    banc.modele.reponse = reponse_mission
    smtp = smtplib.SMTP, smtplib.SMTP_SSL

    def interdit(*_a, **_k):
        raise AssertionError('P118o : envoi SMTP tenté')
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
        p.fill('#ws-ai-question', DEMANDE)
        with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'demande refusée (HTTP %d)' % rep.value.status)
        cree = rep.value.json()
        verifier(cree.get('kind') == 'mission5614' and cree.get('resultat118'), 'la demande n’a pas créé une mission complète : %s' % str(cree)[:300])
        verifier(cree.get('kind') != 'pieces56117', 'la demande a été captée par la carte des pièces')
        mission = cree['resultat118']['mission']
        p.wait_for_selector('#ws-ai-current .mission567-card .r118-carte', timeout=20000)

        # ------------------------------------------------------------------ 2. questions regroupées
        appels = banc.modele.nombre()
        verifier(_travailler(banc) >= 5, 'les tâches de la mission n’ont pas été exécutées')
        verifier(banc.modele.nombre() > appels, 'le faux modèle n’a pas été appelé')
        premieres = None
        for tour in range(4):
            p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte .r118-etat"); return c && ["questions", "a_valider"].includes(c.dataset.etat); }',
                                timeout=60000)
            if _etat(p) == 'a_valider' and not p.locator('#ws-ai-current .r118-carte form.r118-questions').count():
                break
            p.wait_for_selector('#ws-ai-current .r118-carte form.r118-questions fieldset', timeout=20000)
            p.wait_for_timeout(600)
            texte = _texte(p)
            for _essai in range(40):        # 5.6.127 : carte redessinée pendant la lecture (texte vide sur GitHub) : relue jusqu'à 10 s
                if texte.strip() and p.locator('#ws-ai-current .r118-carte form.r118-questions fieldset').count():
                    break
                p.wait_for_timeout(250)
                texte = _texte(p)
            if premieres is None or 'Pièce n° 4' in texte:
                verifier('Questions à trancher' in texte and 'Indispensable pour cette étape' in texte, 'questions non regroupées : %r' % texte[:600])
                if 'Pièce n° 4' in texte:
                    verifier('Destinataire du message RPVA' in texte, 'le destinataire RPVA n’est pas dans la même carte : %r' % texte[:800])
                    verifier('Exclure cette pièce' in texte, 'choix « Exclure cette pièce » absent')
                    verifier(not list(racine.glob('Pièces – *')), 'des pièces ont été produites avant les réponses')
                    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, questions (1920 × 1080)')
                    _voir(p, 'form.r118-questions')
                    s.capture(sortie / 'P118o-questions-1920.png')
                    premieres = True
            _repondre(p, _carte(p))
            _travailler(banc)
        _attendre_etat(p, 'a_valider')
        s.propre('Mission et questions regroupées (1920 × 1080)')

        # ------------------------------------------------------------------ 3. carte complète
        carte = _carte(p)
        p.wait_for_selector('#ws-ai-current .r118-carte .r118-elements', timeout=20000)
        p.wait_for_timeout(600)
        texte = _texte(p)
        for morceau in ('Résultat à valider', 'Conclusions (Word)', 'Conclusions (PDF rouvert)', 'Bordereau de communication de pièces (Word)',
                        'Bordereau de communication de pièces (PDF)', 'Pièce numérotée et tamponnée', 'Pièce n° 4', 'Projet de message RPVA', DESTINATAIRE,
                        'Reste à vérifier', 'Aucune référence juridique vérifiée', 'J’ai tout relu : valider l’ensemble', 'Rien n’a été envoyé, déposé ni signé'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1500]))
        rep = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return [r.status, await r.json()]; }',
                         banc.url + '/api440/m56118/resultat/carte?mission=' + mission)
        verifier(rep[0] == 200, 'carte illisible (HTTP %s)' % rep[0])
        donnees = rep[1]
        roles = [e['role'] for e in donnees['elements']]
        for role in ('acte_word', 'acte_pdf', 'bordereau_word', 'bordereau_pdf', 'piece', 'pieces_fusion', 'projet_rpva'):
            verifier(role in roles, 'élément « %s » absent : %s' % (role, roles))
        pieces = [e for e in donnees['elements'] if e['role'] == 'piece']
        verifier([e['numero'] for e in pieces] == ['1', '2', '4'] and 'signée' in pieces[2]['chemin'], 'pièces produites : %s' % [(e['numero'], e['nom']) for e in pieces])
        for e in donnees['elements']:
            if e['chemin']:
                f = Path(banc.cloud) / e['chemin'].lstrip('/')
                verifier(f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == e['sha256'], 'fichier absent ou différent : %s' % e['chemin'])
        with banc.desk() as d:
            rpva = next(e for e in donnees['elements'] if e['role'] == 'projet_rpva')
            envoi = d.db.execute('SELECT etat, destinataire FROM portail_envois56111 WHERE id=?', (rpva['origine'],)).fetchone()
        verifier(envoi and envoi['etat'] == 'projet' and envoi['destinataire'] == DESTINATAIRE, 'projet RPVA : %s' % (dict(envoi) if envoi else None))
        pdf = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); const b = new Uint8Array(await r.arrayBuffer()); '
                         'const h = await crypto.subtle.digest("SHA-256", b); return [r.status, String.fromCharCode(...b.slice(0, 5)), '
                         '[...new Uint8Array(h)].map(x => x.toString(16).padStart(2, "0")).join("")]; }',
                         banc.url + '/api440/m56118/resultat/fichier?mission=%s&n=%d' % (mission, pieces[0]['n']))
        verifier(pdf[0] == 200 and pdf[1] == '%PDF-' and pdf[2] == pieces[0]['sha256'], 'pièce servie différente : %s' % pdf)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, résultat (1920 × 1080)')
        _voir(p, '.r118-elements')
        s.capture(sortie / 'P118o-resultat-1920.png')
        s.propre('Résultat à valider complet (1920 × 1080)')

        # ------------------------------------------------------------------ 4. même carte à 390 px
        p.set_viewport_size({'width': 390, 'height': 1800})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        deborde = p.evaluate('() => { const c = document.querySelector("#ws-ai-current .r118-carte"); return c ? c.scrollWidth - c.clientWidth : -1; }')
        verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
        bouton = _carte(p).locator('button.r118-valider')
        bouton.scroll_into_view_if_needed()
        verifier(bouton.is_visible(), '« J’ai tout relu : valider l’ensemble » invisible à 390 px')
        _carte(p).locator('.r118-tete').scroll_into_view_if_needed()
        _capture_390(p, sortie / 'P118o-resultat-390.png')
        s.propre('Carte du résultat à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.wait_for_timeout(300)

        # ------------------------------------------------------------------ 5. validation de l'ensemble
        carte = _carte(p)
        with p.expect_response(lambda r: '/m56118/resultat/valider' in r.url) as rep:
            carte.locator('button.r118-valider').click()
        verifier(rep.value.ok, 'validation refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        valide = rep.value.json()
        verifier(valide['etat'] == 'validee' and valide['validation']['sha256'] == donnees['empreinte'], 'validation : %s' % str(valide)[:300])
        verifier(valide['envoye'] is False, 'la carte annonce un envoi')
        _attendre_etat(p, 'validee', 20000)
        p.wait_for_function('() => (document.querySelector("#ws-ai-current .r118-carte .r118-valide") || {}).textContent', timeout=20000)
        verifier('Validé par' in _texte(p), 'validation non affichée')
        _voir(p, '.r118-tete')
        s.capture(sortie / 'P118o-valide-1920.png')
        s.propre('Ensemble validé (1920 × 1080)')

        # ------------------------------------------------------------------ 6. correction ciblée du PDF
        with banc.desk() as d:
            avant = {r['code']: r['artifact'] for r in d.db.execute('SELECT code, artifact FROM tasks5614 WHERE mission=?', (mission,))}
        appels = banc.modele.nombre()
        carte = _carte(p)
        carte.locator('details.r118-correction summary').click()
        carte.locator('select.r118-partie').select_option('pdf')
        carte.locator('input.r118-consigne').fill('Refaire le PDF des conclusions')
        with p.expect_response(lambda r: '/m56118/resultat/corriger' in r.url) as rep:
            carte.locator('button.r118-corriger').click()
        verifier(rep.value.ok, 'correction refusée (HTTP %d)' % rep.value.status)
        _travailler(banc)
        _attendre_etat(p, 'a_valider')
        with banc.desk() as d:
            apres = {r['code']: r['artifact'] for r in d.db.execute('SELECT code, artifact FROM tasks5614 WHERE mission=?', (mission,))}
        for code in ('C12', 'C13', 'C15', 'C16', 'C19'):
            verifier(apres[code] == avant[code], 'la correction du PDF a refait la tâche %s' % code)
        verifier(apres['C20'] != avant['C20'], 'le PDF n’a pas été refait')
        verifier(banc.modele.nombre() == appels, 'la correction du PDF a appelé le modèle (%d)' % (banc.modele.nombre() - appels))
        rep = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return await r.json(); }',
                         banc.url + '/api440/m56118/resultat/carte?mission=' + mission)
        verifier(rep['validable'], 'ensemble non validable après la correction')
        if _libreoffice_present():   # sans LibreOffice, le PDF reste « non produit » : même contenu, même empreinte
            verifier(rep['empreinte'] != donnees['empreinte'], 'nouvelle empreinte attendue après la correction')
        _voir(p, '.r118-elements')
        s.capture(sortie / 'P118o-correction-1920.png')
        s.propre('Correction ciblée du PDF (1920 × 1080)')
    finally:
        smtplib.SMTP, smtplib.SMTP_SSL = smtp
        banc.modele.reponse = avant_modele


PARCOURS = (('P118o', 'Mission « Réponds aux dernières conclusions de MARTIN » → questions regroupées → résultat complet à valider (conclusions Word et PDF, '
             'bordereau, pièces tamponnées, projet RPVA) → validation de l’ensemble → correction ciblée (1920, 390 px)', p118o_conclusions),)
