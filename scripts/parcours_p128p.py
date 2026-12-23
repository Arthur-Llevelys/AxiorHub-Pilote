"""5.6.128 (P3) : parcours P128p du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun modèle).

Synthèse du dossier fictif DOS-001 : section « Grille de preuve » ; choisir « Article 1231-1 » remplace les conditions proposées (texte non
modifié) ; revenir à l'article 1240 et « Vérifier ma thèse » : la grille s'affiche (trois conditions, « Manquante » tant qu'aucune pièce n'est
lue) ; « Corriger » une condition en « Présente » avec une note : la correction de l'avocat s'affiche, datée ; les boutons « Vérifier dans
les pièces » et « Préparer la demande de pièces au client » sont proposés (non cliqués : aucun modèle ni messagerie dans ce parcours).
Captures : P128p-these.png, P128p-grille.png.
"""
from pathlib import Path


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def p128p_grille(banc, s):
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    with banc.desk() as d:
        from agent import preuve56128
        preuve56128.ensure_schema(d)
        for t in ('preuve56128_avis', 'preuve56128_cellules', 'preuve56128_demandes', 'preuve56128_theses'):
            d.db.execute('DELETE FROM %s WHERE matter=?' % t, ('DOS-001',))
        d.db.commit()
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.connecter()
    s.aller('/dossier?id=DOS-001')
    section = p.locator('section.pr128')
    section.wait_for(state='visible', timeout=20000 * f)
    zone = section.locator('textarea[name="conditions"]')
    verifier('Lien de causalité' in zone.input_value(), 'conditions de l’article 1240 non proposées')
    verifier(not section.locator('[data-pr128-intitule]').is_visible(), 'intitulé affiché hors « Autre fondement »')
    section.locator('select[name="fondement"]').select_option('cc1231-1')
    verifier('Mise en demeure' in zone.input_value(), 'le choix du fondement ne remplace pas les conditions proposées')
    section.locator('select[name="fondement"]').select_option('autre')
    verifier(section.locator('[data-pr128-intitule]').is_visible(), 'intitulé absent pour « Autre fondement »')
    section.locator('select[name="fondement"]').select_option('cc1240')
    s.capture(Path(banc.sortie) / 'P128p-these.png')
    section.locator('button:has-text("Vérifier ma thèse")').click()
    p.wait_for_selector('table.pr128-table', timeout=15000 * f)
    lignes = p.locator('table.pr128-table tbody tr')
    verifier(lignes.count() == 3, '%d conditions affichées au lieu de 3' % lignes.count())
    verifier(p.locator('.pr128-etat-manquant').count() == 3, 'conditions non « Manquante » sans pièce lue')
    verifier(p.locator('button:has-text("Vérifier dans les pièces")').count() == 1, 'bouton « Vérifier dans les pièces » absent')
    verifier(p.locator('button:has-text("Préparer la demande de pièces au client")').count() == 1, 'demande de pièces non proposée')
    premiere = lignes.first
    premiere.locator('summary:has-text("Corriger")').click()
    premiere.locator('select[name="etat"]').select_option('present')
    premiere.locator('input[name="note"]').fill('Constat amiable reçu (fictif).')
    premiere.locator('button:has-text("Enregistrer")').click()
    p.wait_for_selector('.pr128-avis', timeout=15000 * f)
    verifier('Constat amiable reçu (fictif).' in p.locator('.pr128-avis').first.inner_text(), 'note de l’avocat absente')
    verifier(p.locator('.pr128-etat-present').count() == 1, 'la correction de l’avocat ne prime pas')
    verifier('1 présente, 0 partielle, 2 manquantes' in p.locator('.pr128-resume').inner_text(), 'résumé inattendu : %r' % p.locator('.pr128-resume').inner_text())
    s.capture(Path(banc.sortie) / 'P128p-grille.png')


PARCOURS = (('P128p', 'Dossier : grille de preuve — conditions proposées selon le fondement, « Vérifier ma thèse », correction de l’avocat',
             p128p_grille),)


def p128v_voix(banc, s):
    """P128v (P12) : Paramètres › Voix — carte « Installer la voix » en tête (plan, taille), essai guidé en trois étapes ; « Installer la
    voix » demande confirmation, et l'annuler n'envoie rien."""
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    envois = []
    p.on('request', lambda r: envois.append(r.url) if '/m56128/voix/installer' in r.url else None)
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.connecter()
    s.aller('/parametres?rubrique=voix')
    carte = p.locator('#voix56128')
    carte.wait_for(state='visible', timeout=20000 * f)
    verifier(carte.locator('h2:has-text("Installer la voix")').count() == 1, 'titre de la carte absent')
    for etape in ('Tester le micro', 'Dicter une phrase', 'Écouter une phrase'):
        verifier(carte.locator('button:has-text("%s")' % etape).count() == 1, 'étape « %s » absente' % etape)
    bouton = carte.locator('form.vx128-form button[type=submit]')
    if bouton.count():
        p.once('dialog', lambda dialog: dialog.dismiss())
        bouton.click()
        p.wait_for_timeout(600)
        verifier(not envois, 'un téléchargement est parti sans confirmation : %r' % envois)
    s.capture(Path(banc.sortie) / 'P128v-voix.png')


PARCOURS = PARCOURS + (('P128v', 'Paramètres › Voix : « Installer la voix » (plan, taille annoncée, confirmation annulée sans envoi), essai guidé',
                        p128v_voix),)


def p128c_corporate(banc, s):
    """P128c (P13) : Corporate — transfert du siège d'une société fictive présenté une question à la fois (avancement, Précédent, Suivant,
    Entrée), « Tout afficher » rend le formulaire complet ; « Aperçu des actes » montre le texte sans rien enregistrer."""
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    with banc.desk() as d:
        from agent import corporate5636 as CO
        CO.schema(d)
        cid = CO.company_save(d, {'denomination': 'ZORVAL P128 SAS', 'forme': 'SAS', 'capital': '10000', 'siege': '1 rue Fictive, 69002 Valbrune',
                                  'siren': '123456789', 'rcs': 'Valbrune'})['id']
    enregistrements = []
    p.on('request', lambda r: enregistrements.append(r.url) if r.method == 'POST' and '/m5636/corporate/operation' in r.url else None)
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.connecter()
    p.evaluate("() => { try { localStorage.removeItem('axh128:corporate-tout'); } catch (e) {} }")
    s.aller('/corporate?societe=%s&vue=operations&operation=siege' % cid)
    p.wait_for_selector('.c5636-op form[data-co128] .co128-etat', timeout=20000 * f)
    etat = p.locator('.co128-etat')
    verifier(etat.inner_text().startswith('Question 1 sur'), 'avancement absent : %r' % etat.inner_text())
    verifier(p.locator('.c5636-op .c5636-fields > label:visible').count() == 1, 'plus d’une question affichée à la fois')
    p.locator('.c5636-op input[name="nouveau_siege"]').fill('2 avenue Fictive, 69003 Valbrune')
    p.keyboard.press('Enter')
    verifier(etat.inner_text().startswith('Question 2 sur'), 'Entrée ne passe pas à la question suivante')
    verifier(not enregistrements, 'Entrée a envoyé le formulaire : %r' % enregistrements)
    p.locator('.co128-nav button:has-text("Précédent")').click()
    verifier(etat.inner_text().startswith('Question 1 sur'), '« Précédent » sans effet')
    s.capture(Path(banc.sortie) / 'P128c-question.png')
    p.locator('.co128-bascule').click()
    verifier(p.locator('.c5636-op .c5636-fields > label:visible').count() >= 3, '« Tout afficher » ne rend pas le formulaire complet')
    verifier(p.locator('.co128-pieces:visible').count() == 1, 'pièces et formalités absentes')
    p.locator('[data-co128-apercu]').click()
    p.wait_for_selector('[data-co128-texte]:not([hidden]) details', timeout=15000 * f)
    p.locator('[data-co128-texte] details').first.locator('summary').click()
    verifier('2 avenue Fictive' in p.locator('[data-co128-texte]').inner_text(), 'aperçu sans la valeur saisie')
    verifier('Rien n’a été enregistré' in p.locator('[data-co128-statut]').inner_text(), 'message de l’aperçu absent')
    verifier(not enregistrements, 'l’aperçu a enregistré l’opération')
    s.capture(Path(banc.sortie) / 'P128c-apercu.png')
    p.evaluate("() => { try { localStorage.removeItem('axh128:corporate-tout'); } catch (e) {} }")


PARCOURS = PARCOURS + (('P128c', 'Corporate : une question à la fois (avancement, Entrée, Précédent), Tout afficher, pièces et formalités, aperçu sans '
                                 'enregistrement', p128c_corporate),)


def p128d_detente(banc, s):
    """P128d (P15) : lien discret au bas de « À propos » vers « Détente » ; le curseur change le libellé (0 : amibe, 10 : Victor von Doom) ;
    sans modèle dans le banc, « Une blague » donne un message clair, sans erreur de la page."""
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    s.connecter()
    s.aller('/a-propos')
    p.locator('.bl128-lien a').click()
    p.wait_for_selector('.bl128 [data-bl128-cran]', timeout=15000 * f)
    attendre = "(mot) => document.querySelector('[data-bl128-libelle]').innerText.includes(mot)"
    p.locator('[data-bl128-cran]').fill('10')
    p.wait_for_function(attendre, arg='Victor von Doom', timeout=15000 * f)
    p.locator('[data-bl128-cran]').fill('0')
    p.wait_for_function(attendre, arg='amibe', timeout=15000 * f)
    p.locator('[data-bl128="generer"]').click()
    p.wait_for_function("() => (document.querySelector('[data-bl128-statut]').textContent || '').length > 3 && "
                        "!/cherche/.test(document.querySelector('[data-bl128-statut]').textContent)", timeout=20000 * f)
    s.capture(Path(banc.sortie) / 'P128d-detente.png')
    # 5.6.130 : curseur déplacé avant le chargement du script (réseau lent) : le libellé suit quand même
    libelle = p.evaluate('''() => new Promise((ok) => {
      const cran = document.querySelector('[data-bl128-cran]'), lib = document.querySelector('[data-bl128-libelle]');
      const ancien = document.querySelector('script[src*="v56128-blagues"]'), neuf = document.createElement('script');
      cran.value = '10'; lib.textContent = 'malicieux'; neuf.src = ancien.src; neuf.onload = () => ok(lib.textContent); document.head.appendChild(neuf);
    })''')
    verifier('Victor von Doom' in libelle, 'curseur déplacé avant le script : libellé resté à « %s »' % libelle)


PARCOURS = PARCOURS + (('P128d', 'Détente : lien discret dans « À propos », curseur 0 à 10, demande sans modèle dite clairement', p128d_detente),)


def p128a_configuration(banc, s):
    """P128a (lot A) : Paramètres › Démarrage — « Configuration intelligente » : identité notée, document texte fictif déposé et lu sur le
    poste, valeurs trouvées au tableau (« Identifié »), « Retenir » le courriel : « Validé »."""
    import tempfile
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    with banc.desk() as d:
        from agent import configuration56128 as CF
        CF.ensure_schema(d)
        d.db.execute('DELETE FROM configuration56128_candidats')
        d.db.execute('DELETE FROM configuration56128_valides')
        d.db.commit()
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.connecter()
    s.aller('/parametres?rubrique=demarrage')
    carte = p.locator('#configuration56128')
    carte.wait_for(state='visible', timeout=20000 * f)
    carte.locator('input[name="prenom_avocat"]').fill('Claire')
    carte.locator('input[name="nom_avocat"]').fill('Fictive')
    carte.locator('input[name="ville_avocat"]').fill('Valbrune')
    carte.locator('button:has-text("Noter")').click()
    p.wait_for_load_state('load')
    p.wait_for_selector('#configuration56128 td:has-text("Claire")', timeout=15000 * f)
    with tempfile.TemporaryDirectory() as td:
        chemin = Path(td) / 'entete-fictif.txt'
        chemin.write_text('Cabinet FICTIF Avocats\nBarreau de Valbrune, toque n° 4321\ncontact.fictif@example.test\n', encoding='utf-8')
        p.locator('#configuration56128 [data-cf128-fichier]').set_input_files(str(chemin))
        p.locator('#configuration56128 [data-cf128="document"]').click()
        p.wait_for_selector('#configuration56128 li:has-text("contact.fictif@example.test")', timeout=20000 * f)
    ligne = p.locator('#configuration56128 tr', has_text='Courriel')
    verifier('Identifié' in ligne.inner_text() or 'Contradictoire' in ligne.inner_text(), 'état du courriel inattendu : %r' % ligne.inner_text()[:200])
    s.capture(Path(banc.sortie) / 'P128a-revue.png')
    ligne.locator('li', has_text='contact.fictif@example.test').locator('button:has-text("Retenir")').click()
    p.wait_for_function("() => /Validé/.test(Array.from(document.querySelectorAll('#configuration56128 tr')).find(t => /Courriel/.test(t.textContent))?.textContent || '')",
                        timeout=15000 * f)
    s.capture(Path(banc.sortie) / 'P128a-valide.png')


PARCOURS = PARCOURS + (('P128a', 'Configuration intelligente : identité, document déposé et lu, valeurs au tableau, « Retenir » → validé', p128a_configuration),)
