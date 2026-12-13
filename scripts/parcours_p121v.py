"""5.6.121 (lot CO) : parcours P121v du banc ``scripts/parcours-navigateur.py`` — validation interne et envoi au client.

Vrai navigateur, données fictives (DOS-001 DURAND, example.test), aucun service réel, aucun modèle appelé. Préparés par les services : un
compte « collaborateur » (rôle avocat), un contrat du dossier relu et approuvé au registre des documents, rangé dans les documents du dossier,
et un partage avec le client préparé (paquet, rien n'est parti). Dans le navigateur :
1. administrateur (associé), page « Répartition et charge » : création du circuit « Contrat » (collaborateur → associé) ;
2. collaborateur, onglet « Équipe » du dossier : « Demander une validation » de la version exacte du contrat ; la carte affiche « En attente :
   Associé » et le collaborateur n'a pas de bouton « Valider » ;
3. administrateur, onglet « Correspondances » : « Confirmer et produire le paquet » est REFUSÉ (message lisible, rien n'est parti) ;
4. administrateur, onglet « Équipe » : commentaire rattaché à un passage sélectionné dans la version, puis « Valider cette version » : trace
   « validé par », la carte passe à « Validée » ;
5. administrateur, onglet « Correspondances » : le même partage part (paquet produit) ; le journal des envois contrôlés montre refus puis permis ;
6. 390 px : onglet « Équipe » sans défilement horizontal ; aucune erreur JavaScript (hors refus attendu), aucune requête hors du banc.
Captures : P121v-demande-1920.png, P121v-valide-1920.png, P121v-equipe-390.png.
"""
from datetime import timedelta
from pathlib import Path
import secrets

COLLAB = 'collaborateur.martin@example.test'
MID = 'DOS-001'
ADMIN = ('cabinet', 'administrateur')
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
REFUS_ATTENDU = lambda x: 'Failed to load resource' in x and '409' in x
SELECTIONNER = """(passage) => { const pre = document.querySelector('pre[data-co121-texte]'); pre.closest('details').open = true;
  const t = pre.firstChild; const i = t.textContent.indexOf(passage); if (i < 0) return false;
  const r = document.createRange(); r.setStart(t, i); r.setEnd(t, i + passage.length);
  const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
  pre.dispatchEvent(new MouseEvent('mouseup', {bubbles: true})); return true; }"""


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def compte(banc, ident, nom, role='avocat'):
    """Compte fictif de la version serveur, mot de passe d'essai aléatoire jamais affiché ; changement initial levé pour le banc."""
    from agent import connexion5648 as cx
    secret = secrets.token_urlsafe(18)
    db = cx.connect(banc.config['state_dir'])
    try:
        if not db.execute('SELECT 1 FROM users WHERE ident=?', (ident,)).fetchone():
            cx.add_user(db, 'banc', {'ident': ident, 'name': nom, 'role': role, 'password': secret})
        salt = secrets.token_hex(16)
        db.execute('UPDATE users SET salt=?,hash=?,must_change=0 WHERE ident=?', (salt, cx._hash(secret, salt), ident))
        db.commit()
    finally:
        db.close()
    return secret


def connecter(s, ident, secret):
    p = s.page
    s.aller('/connexion')
    p.fill('#cx48-ident', ident)
    p.fill('#cx48-pass', secret)
    with p.expect_navigation(timeout=60000):
        p.click('form.cx48-form button[type=submit]')
    _nav().attendre_calme(p)


def _preparer(banc):
    from agent import livrables5689 as liv, modele5651, partage_client56109 as P
    doc = banc.semer_livrable()
    with banc.desk() as d:
        row = liv.charger(d, doc['document_id'])
        liv.relire(d, doc['document_id'], row['version_id'], 'valide', ADMIN[0], ADMIN[1])
        modele5651.ensure_schema(d)
        maintenant = d.now()
        d.db.execute('INSERT OR REPLACE INTO d51_documents(matter,path,name,nature,doc_date,updated) VALUES(?,?,?,?,?,?)',
                     (MID, doc['path'], Path(doc['path']).name, 'contrat', maintenant[:10], maintenant))
        d.db.commit()
        prep = P.preparer(d, ADMIN, MID, {'destinataire': 'durand@example.test', 'expiration': (P.jour_cabinet(d) + timedelta(days=10)).isoformat(),
                                          'ressources': [{'document_id': doc['document_id'], 'version_id': row['version_id']}], 'validations': [],
                                          'pieces': ['Kbis de moins de trois mois'], 'questions': [], 'canal': 'paquet'}, 'p121v-' + secrets.token_hex(8))
    return doc, prep


def _confirmer_partage(nav, p, prep):
    """« Confirmer et produire le paquet » (confirmation acceptée) ; rend la réponse de l'API."""
    form = p.locator('form[data-api="m56109/partage/%s/confirmer"]' % prep['id'])
    verifier(form.count() == 1, 'bouton « Confirmer et produire le paquet » absent de Correspondances')
    p.once('dialog', lambda dl: dl.accept())
    with p.expect_response(lambda r: '/m56109/partage/%s/confirmer' % prep['id'] in r.url and r.request.method == 'POST', timeout=30000) as rep:
        form.locator('button[type=submit]').click()
    return rep.value


def p121v_validation_envoi(banc, s):
    nav = _nav()
    p = s.page
    sortie = Path(banc.sortie)
    secret = compte(banc, COLLAB, 'Me Collaborateur MARTIN (fictif)')
    doc, prep = _preparer(banc)
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    # ------------------------------------------------------------------ 1. circuit « Contrat » : collaborateur → associé
    s.aller('/repartition')
    verifier(p.locator('#co121-reglages').count() == 1, 'réglages de la collaboration absents pour l’administrateur')
    p.locator('#co121-reglages details.co121-nouveau > summary').click()
    form = p.locator('form[data-co121-circuit-nouveau]')
    form.locator('select[name="type_acte"]').select_option('contrat')
    verifier(form.locator('select[name="niveau_1_qui"]').input_value() == 'associe', 'niveau 1 du circuit : « Associé » non proposé par défaut')
    nav.envoyer(p, '/m56121/collab/circuit', lambda: form.locator('button[type=submit]').click(), 'le circuit')
    verifier(p.locator('[data-co121-circuit="contrat"]').count() == 1, 'circuit « Contrat » absent après l’enregistrement')
    s.propre('P121v : circuit')
    # ------------------------------------------------------------------ 2. le collaborateur demande la validation
    ctx = s.context.browser.new_context(viewport={'width': 1920, 'height': 1080}, locale='fr-FR')
    autre = nav.Session(banc, ctx)
    try:
        connecter(autre, COLLAB, secret)
        q = autre.page
        autre.aller('/dossier?id=%s&vue=equipe' % MID)
        verifier(q.locator('nav.d79-tabs a[aria-current="page"]').inner_text().strip() == 'Équipe', 'onglet « Équipe » non courant')
        q.locator('details.co121-nouvelle > summary').click()
        f = q.locator('form[data-co121-demander]')
        f.locator('select[name="type_acte"]').select_option('contrat')
        f.locator('input[name="titre"]').fill('Contrat DURAND (projet fictif)')
        verifier(f.locator('input[name="nature"][value="document"]').is_checked(), 'nature « Un document du dossier » non cochée par défaut')
        f.locator('select[name="chemin"]').select_option(doc['path'])
        nav.envoyer(q, '/m56121/collab/demander', lambda: f.locator('button[type=submit]').click(), 'la demande de validation')
        carte = q.locator('.co121-demande[data-co121-etat="en_cours"]')
        verifier(carte.count() == 1 and 'Associé' in carte.locator('.co121-attente').inner_text(), 'carte « En attente : Associé » absente')
        verifier(carte.locator('form.co121-decider').count() == 0, 'le collaborateur se voit proposer de valider sa propre demande')
        carte.screenshot(path=str(sortie / 'P121v-demande-1920.png'))
        autre.propre('P121v : demande du collaborateur')
    finally:
        ctx.close()
    # ------------------------------------------------------------------ 3. envoi au client refusé avant le dernier niveau
    s.aller('/dossier?id=%s&vue=echanges' % MID)
    rep = _confirmer_partage(nav, p, prep)
    verifier(rep.status == 409 and 'n’est pas terminée' in rep.json().get('message', ''), 'partage non refusé avant validation : %d %s' % (rep.status, rep.text()[:200]))
    p.wait_for_selector('.ax-toast.bad', timeout=10000)
    verifier('Rien n’a été envoyé' in p.locator('.ax-toast.bad').last.inner_text(), 'message du refus absent')
    with banc.desk() as d:
        verifier(d.db.execute('SELECT etat FROM partages_client56109 WHERE id=?', (prep['id'],)).fetchone()[0] == 'prepare', 'le partage est parti malgré le refus')
    s.erreurs[:] = [x for x in s.erreurs if not REFUS_ATTENDU(x)]
    s.propre('P121v : envoi refusé')
    # ------------------------------------------------------------------ 4. commentaire sur un passage, puis validation par l'associé
    s.aller('/dossier?id=%s&vue=equipe' % MID)
    carte = p.locator('.co121-demande[data-co121-etat="en_cours"]')
    verifier(p.evaluate(SELECTIONNER, 'Le prix est de mille euros.'), 'passage introuvable dans la version affichée')
    com = carte.locator('form.co121-commenter')
    verifier(com.locator('[data-co121-citation-champ]').input_value() == 'Le prix est de mille euros.', 'citation non recopiée dans le formulaire')
    com.locator('textarea[name="texte"]').fill('Vérifier le montant avec le client (commentaire fictif).')
    nav.envoyer(p, '/m56121/collab/ecrire', lambda: com.locator('button[type=submit]').click(), 'le commentaire')
    message = p.locator('#co121-fil .co121-message').first
    verifier('Le prix est de mille euros.' in message.locator('.co121-cite').inner_text(), 'commentaire sans le passage cité dans le fil')
    carte = p.locator('.co121-demande[data-co121-etat="en_cours"]')
    nav.envoyer(p, '/m56121/collab/decider', lambda: carte.locator('form.co121-decider button[data-extra="decision=valider"]').click(), 'la validation')
    carte = p.locator('.co121-demande[data-co121-etat="validee"]')
    verifier(carte.count() == 1, 'la demande n’est pas « Validée »')
    verifier('validé par' in carte.locator('.co121-traces').inner_text(), 'trace de la validation absente')
    carte.screenshot(path=str(sortie / 'P121v-valide-1920.png'))
    s.propre('P121v : validation')
    # ------------------------------------------------------------------ 5. le même envoi part
    s.aller('/dossier?id=%s&vue=echanges' % MID)
    rep = _confirmer_partage(nav, p, prep)
    verifier(rep.ok, 'partage refusé après la validation : %d %s' % (rep.status, rep.text()[:200]))
    with banc.desk() as d:
        verifier(d.db.execute('SELECT etat FROM partages_client56109 WHERE id=?', (prep['id'],)).fetchone()[0] == 'confirme', 'partage non confirmé')
        issues = [r[0] for r in d.db.execute("SELECT issue FROM collab56121_sorties WHERE canal='partage' ORDER BY id")]
        verifier(issues == ['refuse', 'permis'], 'journal des envois contrôlés : %r' % issues)
    p.wait_for_timeout(600)
    s.propre('P121v : envoi permis')
    # ------------------------------------------------------------------ 6. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/dossier?id=%s&vue=equipe' % MID)
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal (onglet Équipe, 390 px)')
    p.screenshot(path=str(sortie / 'P121v-equipe-390.png'))
    s.propre('P121v : 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P121v', 'Validation interne avant envoi au client : circuit « Contrat » collaborateur → associé créé par l’administrateur, demande de '
             'validation de la version exacte par le collaborateur, partage avec le client refusé avant le dernier niveau, commentaire sur un passage '
             'sélectionné, validation tracée par l’associé, puis le même partage part ; 1920 et 390 px', p121v_validation_envoi),)
