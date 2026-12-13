"""5.6.121 (lot EC2) : parcours P121c du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Espace client — accusé de réception et questionnaire d'accueil :
1. cabinet (administrateur, 1920 × 1080) : espace activé ; fiche du dossier DOS-001, onglet Correspondances, « Inviter le client » : la case
   « Joindre le questionnaire d'accueil » est cochée par défaut ; le courriel à relire annonce le questionnaire ; lien rendu une fois ;
2. client (autre contexte, 390 × 844) : activation (mot de passe, double authentification), Accueil : « Répondre au questionnaire d'accueil »,
   réponses envoyées (confirmation), « Réponses envoyées le … » ; Documents : dépôt d'un PDF → accusé de réception affiché aussitôt (numéro,
   heure du serveur, taille, empreinte SHA-256 = empreinte des octets déposés), accusé téléchargé (même empreinte) ; 390 et 1920 px ;
3. cabinet : « Questionnaire d'accueil : N valeur(s) à décider » ; une partie acceptée (onglet Parties), puis un fait corrigé et accepté (mémoire
   du dossier, « déclaré par le client »), puis une pièce écartée : une valeur à la fois, les autres restent à décider ; accusé visible.
Aucun défilement horizontal, aucune erreur JavaScript ni requête hors du banc ; résolution de nom hors du banc refusée et vérifiée.
"""
from datetime import datetime, timedelta
import hashlib
from pathlib import Path
import re
import socket

import parcours_p109h as H

CLIENT = 'durand@example.test'
PDF = b'%PDF-1.4 bail commercial fictif DURAND contre ZORVAL (P121c)'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _jour(n):
    try:
        from zoneinfo import ZoneInfo
        return (datetime.now(ZoneInfo('Europe/Paris')) + timedelta(days=n)).date()
    except Exception:   # noqa: BLE001 — base des fuseaux absente
        return (datetime.utcnow() + timedelta(days=n)).date()


def p121c_accuse_questionnaire(banc, s):
    from agent import dossiers5697 as D, espace_client56120 as E, espace_client56121 as E2, totp5688 as T
    nav = H._nav()
    p = s.page
    sortie = Path(banc.sortie)
    resoudre = socket.getaddrinfo
    hors_banc = []

    def local_seulement(hote, *a, **k):
        if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
            hors_banc.append(str(hote))
            raise OSError('connexion hors banc refusée')
        return resoudre(hote, *a, **k)
    socket.getaddrinfo = local_seulement
    contexte = None
    try:
        try:
            socket.getaddrinfo('serveur.example.test', 443)
            verifier(False, 'résolution de nom hors du banc non bloquée')
        except OSError:
            hors_banc.clear()
        with banc.desk() as d:
            E.ensure_schema(d)
            d.setting(E.REGLAGE, {'actif': True})
            d.setting(E2.REGLAGE, {})
            D.migrer(d, (banc.ident, 'administrateur'), simulation=False)          # registre unique des dossiers : onglet Parties
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. cabinet : invitation avec questionnaire d'accueil
        s.aller('/dossier?id=DOS-001&vue=echanges')
        section = p.locator('section.ec120-section')
        section.locator('details.ec120-panneau > summary', has_text='Inviter le client').click()
        form = section.locator('form[data-api$="/inviter"]')
        verifier(form.locator('input[name=questionnaire_accueil]').is_checked(), 'questionnaire d’accueil non coché par défaut')
        form.locator('select[name=courriel]').select_option(CLIENT)
        nav.envoyer(p, '/inviter', lambda: form.locator('button[type=submit]').click(), 'la préparation de l’invitation')
        section = p.locator('section.ec120-section')
        relire = section.locator('form[data-api*="/envoyer"]')
        verifier(relire.count() == 1, 'courriel d’invitation à relire absent')
        verifier('questionnaire d’accueil' in relire.locator('textarea[name=corps]').input_value(), 'le courriel n’annonce pas le questionnaire d’accueil')
        relire.locator('input[name=canal_lien]').check()
        p.once('dialog', lambda dialog: dialog.accept())
        with p.expect_response(lambda r: '/envoyer' in r.url and r.request.method == 'POST') as rep:
            relire.locator('button[type=submit]').click()
        verifier(rep.value.ok, 'envoi de l’invitation refusé (HTTP %d)' % rep.value.status)
        champ = p.locator('input[aria-label="Lien d’activation"]')
        champ.wait_for(timeout=10000 * nav._facteur_delai())
        lien = champ.input_value()
        verifier('/espace-client/activer?j=' in lien, 'lien d’activation inattendu')
        s.propre('P121c : invitation')

        # ------------------------------------------------------------------ 2. client : activation, questionnaire, dépôt et accusé
        contexte = s.context.browser.new_context(viewport={'width': 390, 'height': 844}, locale='fr-FR', accept_downloads=True)
        erreurs, sorties = [], []
        hote = banc.origine.split('//', 1)[1]
        contexte.on('request', lambda r: sorties.append(r.url) if not r.url.startswith(('data:', 'blob:')) and r.url.split('//', 1)[-1].split('/', 1)[0] != hote else None)
        c = contexte.new_page()
        c.on('pageerror', lambda ex: erreurs.append(str(ex)[:200]))
        c.on('console', lambda m: erreurs.append(m.text[:200]) if m.type == 'error' else None)
        c.goto(lien)
        c.fill('#ec120-p1', 'Valbrune-fictif-2026-cle')
        c.fill('#ec120-p2', 'Valbrune-fictif-2026-cle')
        with c.expect_navigation():
            c.click('form.ec120-form button[type=submit]')
        with banc.desk() as d:
            personne = d.db.execute('SELECT id FROM ec_personnes56120 WHERE courriel=?', (CLIENT,)).fetchone()['id']
        db = E.comptes(banc.config['state_dir'])
        try:
            code = T.totp(T.key_of(T._read_secret(db, E.proprietaire(personne))))
        finally:
            db.close()
        c.fill('#ec120-code', code)
        c.click('form.ec120-form button[type=submit]')
        c.wait_for_selector('.ec120-codes li')
        with c.expect_navigation():
            c.click('a.ec120-btn.ec120-principal')
        acces = re.search(r'/a/([A-Za-z0-9_-]+)/accueil', c.url).group(1)
        tache = c.locator('main a', has_text='Répondre au questionnaire d’accueil')
        verifier(tache.count() == 1, '« Répondre au questionnaire d’accueil » absent de « Ce que je dois faire »')
        with c.expect_navigation():
            tache.click()
        verifier(c.url.endswith('/a/%s/questionnaire' % acces), 'page du questionnaire inattendue : %s' % c.url)
        futur, passe = _jour(45), _jour(-50)
        c.fill('#ec121-q-objet', 'Loyers impayés du local commercial')
        c.fill('#ec121-q-faits', '%s : signature du bail avec ZORVAL\nRelances restées sans réponse' % passe.strftime('%d/%m/%Y'))
        c.fill('#ec121-q-parties', 'ZORVAL SARL — bailleur adverse')
        c.fill('#ec121-q-dates', '%s — audience de référé' % futur.strftime('%d/%m/%Y'))
        c.fill('#ec121-q-pieces', 'Bail commercial\nCourriers de relance')
        c.fill('#ec121-q-questions', 'Puis-je suspendre le paiement des charges ?')
        verifier(c.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (questionnaire, 390 px)')
        c.screenshot(path=str(sortie / 'P121c-questionnaire-390.png'), full_page=True)
        c.once('dialog', lambda dialog: dialog.accept())
        with c.expect_navigation():
            c.locator('main form button[type=submit]').click()
        verifier('Vos réponses au questionnaire d’accueil sont envoyées' in c.inner_text('main'), 'envoi du questionnaire non confirmé')
        verifier('Répondre au questionnaire d’accueil' not in c.inner_text('main'), 'la tâche du questionnaire reste affichée après l’envoi')
        c.goto(banc.url + '/espace-client/a/%s/questionnaire' % acces)
        verifier('Réponses envoyées le' in c.inner_text('main'), 'réponses envoyées non montrées')
        # dépôt d'une pièce : accusé de réception aussitôt affiché
        c.goto(banc.url + '/espace-client/a/%s/documents' % acces)
        c.set_input_files('#ec120-libre', files=[{'name': 'Bail DURAND.pdf', 'mimeType': 'application/pdf', 'buffer': PDF}])
        with c.expect_navigation():
            c.locator('#ec120-libre').locator('xpath=ancestor::form').locator('button[type=submit]').click()
        carte = c.locator('#accuse')
        verifier(carte.count() == 1, 'accusé de réception absent après le dépôt')
        empreinte = carte.locator('code[data-ec121=sha256]').inner_text().strip()
        verifier(empreinte == hashlib.sha256(PDF).hexdigest(), 'empreinte de l’accusé ≠ empreinte du fichier déposé : %s' % empreinte)
        texte = carte.inner_text()
        for attendu in ('heure du serveur', '%d octets' % len(PDF), 'Bail DURAND.pdf', 'AR-'):
            verifier(attendu in texte, '« %s » absent de l’accusé' % attendu)
        verifier(c.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (accusé, 390 px)')
        c.screenshot(path=str(sortie / 'P121c-accuse-390.png'), full_page=True)
        lien_accuse = carte.locator('a', has_text='Télécharger l’accusé').get_attribute('href')
        reponse = c.request.get(banc.origine + lien_accuse)
        verifier(reponse.ok and hashlib.sha256(PDF).hexdigest() in reponse.text(), 'accusé téléchargé sans la bonne empreinte')
        c.set_viewport_size({'width': 1920, 'height': 1080})
        c.goto(banc.url + '/espace-client/a/%s/documents' % acces)
        verifier('Accusé de réception n°' in c.inner_text('main'), 'accusé absent de « Reçus de vous »')
        verifier(c.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Documents, 1920 px)')
        c.screenshot(path=str(sortie / 'P121c-documents-1920.png'), full_page=True)
        verifier(not erreurs, 'erreurs dans l’espace client : %s' % erreurs[:3])
        verifier(not sorties, 'requêtes hors du banc depuis l’espace client : %s' % sorties[:3])

        # ------------------------------------------------------------------ 3. cabinet : valeurs acceptées une à une
        s.aller('/dossier?id=DOS-001&vue=echanges')
        qa = p.locator('details.ec121-qa')
        verifier(qa.count() == 1, 'questionnaire d’accueil absent de la fiche')
        resume = qa.locator('summary').inner_text()
        n = int(re.search(r'(\d+) valeur', resume).group(1))
        verifier(n == 7, 'nombre de valeurs à décider inattendu : %s' % resume)
        verifier('Puis-je suspendre' in qa.inner_text(), 'questions du client absentes')
        partie = qa.locator('li[data-ec121-genre=partie]').first
        verifier(partie.locator('select[name=role]').input_value() == 'adverse', 'rôle proposé inattendu')
        form = partie.locator('form[data-api$="/accepter"]')
        nav.envoyer(p, '/accepter', lambda: form.locator('button[type=submit]').click(), 'l’acceptation de la partie')
        with banc.desk() as d:
            row = d.db.execute("SELECT role, note FROM dossier_parties5697 WHERE dossier_id='DOS-001' AND nom='ZORVAL SARL'").fetchone()
            verifier(row and row['role'] == 'adverse' and 'Déclaré par le client' in row['note'], 'partie acceptée absente de l’onglet Parties')
            verifier(d.db.execute("SELECT COUNT(*) FROM ec2_propositions_fiche56121 WHERE etat='proposee'").fetchone()[0] == n - 1,
                     'une acceptation a décidé plus d’une valeur')
        qa = p.locator('details.ec121-qa')
        fait = qa.locator('li[data-ec121-genre=fait]', has_text='Relances').first
        fait.locator('input[name=valeur]').fill('Relances écrites restées sans réponse')
        nav.envoyer(p, '/accepter', lambda: fait.locator('form[data-api$="/accepter"] button[type=submit]').click(), 'l’acceptation du fait')
        with banc.desk() as d:
            rec = d.db.execute("SELECT status, content FROM legal_memory_records WHERE matter='DOS-001' AND title='Relances écrites restées sans réponse'").fetchone()
            verifier(rec and rec['status'] == 'validated' and 'Déclaré par le client' in rec['content'], 'fait accepté absent de la mémoire du dossier')
        qa = p.locator('details.ec121-qa')
        piece = qa.locator('li[data-ec121-genre=piece]').first
        nav.envoyer(p, '/ecarter', lambda: piece.locator('form[data-api$="/ecarter"] button[type=submit]').click(), 'la pièce écartée')
        with banc.desk() as d:
            etats = [r[0] for r in d.db.execute('SELECT etat FROM ec2_propositions_fiche56121 ORDER BY rang')]
            verifier(etats.count('acceptee') == 2 and etats.count('ecartee') == 1 and etats.count('proposee') == n - 3, 'décisions inattendues : %s' % etats)
            verifier(d.db.execute('SELECT COUNT(*) FROM ec2_accuses56121').fetchone()[0] == 1, 'accusé non gardé au dossier')
        verifier('Accusés de réception (1)' in p.locator('section.ec120-section').inner_text(), 'accusé absent de la fiche du dossier')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (fiche, 1920 × 1080)')
        p.locator('details.ec121-qa').screenshot(path=str(sortie / 'P121c-fiche-questionnaire-1920.png'))
        verifier(not hors_banc, 'le serveur a tenté de joindre : %s' % sorted(set(hors_banc)))
        s.propre('P121c : espace client, accusé et questionnaire')
    finally:
        socket.getaddrinfo = resoudre
        if contexte is not None:
            contexte.close()
        with banc.desk() as d:
            d.setting(E.REGLAGE, {})


PARCOURS = (('P121c', 'Espace client : questionnaire d’accueil joint à l’invitation, réponses déclarées par le client, accusé de réception d’un dépôt '
             '(heure du serveur, empreinte SHA-256 exacte, téléchargé), valeurs acceptées une à une dans la fiche (partie, fait corrigé), pièce écartée '
             '(390 et 1920 px)', p121c_accuse_questionnaire),)
