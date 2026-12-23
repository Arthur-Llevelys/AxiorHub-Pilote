"""5.6.118 (lots O4 et O5) : parcours P118r du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Même dossier fictif que P118o (DOS-001 « DURAND c. MARTIN »). Assistant de la page Missions : « Réponds aux dernières conclusions de
MARTIN » → mission découpée en six sous-missions (recherche approfondie) :
1. pendant la préparation, la carte « Résultat à valider » montre les sous-missions (analyse de l'adversaire, de notre dossier, droit et
   jurisprudence, recherches complémentaires, rédaction, relecture contradictoire) avec leur état, leur agent, leur entrée, leur sortie
   fermée et leurs sources ; le faux modèle local répond aux schémas fermés (fiche de l'adversaire à deux moyens, fiche du dossier,
   relecture qui ne couvre que le premier moyen) ;
2. questions regroupées (pièce n° 4 en doute, destinataire RPVA), réponses en un seul envoi ;
3. carte complète : note de synthèse (choix, risques, points à arbitrer), projet de questions au client (jamais envoyé), relecture
   contradictoire (moyen n° 2 « Sans réponse », contrôles), comparaison avec nos dernières conclusions, paragraphes reliés à leurs sources,
   « Ce qui n'a pas pu être vérifié » (aucun connecteur juridique) ; éléments correspondants dans le manifeste et l'empreinte ;
4. « J'ai tout relu : valider l'ensemble » ; rien n'est envoyé (SMTP interdit pendant le parcours).
Captures 1920 × 1080 (sous-missions, note et relecture, paragraphes) et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni
requête hors du banc.
"""
import json
from pathlib import Path

import parcours_p109h as H
import parcours_p118o as O

SIREN_HORS_PIECES = '888888880'   # proposé par le faux modèle, absent des pièces : jamais recherché


def _premier_corps(corps):
    for m in corps.get('messages') or []:
        if m.get('role') == 'user':
            try:
                d = json.loads(m.get('content') or '{}')
            except (TypeError, ValueError):
                continue
            if isinstance(d, dict):
                return d
    return {}


def reponse_approfondie(corps):
    """Faux modèle du banc : schémas fermés des sous-missions ; le reste comme P118o (cadrage, analyses, sections, contrôle)."""
    props = (corps.get('format') or {}).get('properties', {}) if isinstance(corps.get('format'), dict) else {}
    if not ({'moyens', 'chronologie', 'couverture'} & set(props)):
        return O.reponse_mission(corps)
    ids = [e['source_id'] for e in _premier_corps(corps).get('entrees') or [] if isinstance(e, dict) and e.get('source_id')]
    if 'moyens' in props:
        return json.dumps({
            'pretentions': [{'texte': 'Débouter DURAND de toutes ses demandes', 'source_ids': ids[:1]}],
            'dispositif': [{'texte': 'Débouter DURAND ; le condamner à 2 000 € au titre de l’article 700 et aux dépens', 'source_ids': ids[:1]}],
            'moyens': [{'intitule': 'La facture serait contestée', 'resume': 'Le montant ne correspondrait pas aux prestations (fictif).', 'nature': 'fond',
                        'question_juridique': 'Preuve de l’exécution d’une prestation facturée', 'pieces_invoquees': ['3'], 'source_ids': ids[:1]},
                       {'intitule': 'Prescription de l’action', 'resume': 'L’action serait prescrite (fictif).', 'nature': 'fin_de_non_recevoir',
                        'question_juridique': 'Point de départ de la prescription d’une action en paiement', 'pieces_invoquees': [], 'source_ids': ids[:1]}],
            'fins_de_non_recevoir': [{'texte': 'Prescription de l’action en paiement', 'fondement': 'Délai de prescription', 'source_ids': ids[:1]}],
            'exceptions': [],
            'demandes_chiffrees': [{'objet': 'Frais irrépétibles', 'montant': '2 000 €', 'categorie': 'article_700', 'fondement': '', 'source_ids': ids[:1]},
                                   {'objet': 'Dépens', 'montant': '', 'categorie': 'depens', 'fondement': '', 'source_ids': ids[:1]}],
            'pieces_invoquees': [{'numero': '3', 'intitule': 'Courrier de contestation (fictif)', 'source_ids': ids[:1]}],
            'pieces_manquantes': [{'numero': '3', 'intitule': 'Courrier de contestation (fictif)', 'motif': 'non communiqué'}],
            'parties_adverses': [{'nom': 'MARTIN', 'qualite': 'défendeur', 'siren': SIREN_HORS_PIECES, 'source_ids': ids[:1]}],
            'summary': 'Deux moyens adverses (fictif)'})
    if 'chronologie' in props:
        return json.dumps({
            'chronologie': [{'date': '2026-01-10', 'evenement': 'Signature du contrat de prestation (fictif)', 'statut': 'etabli', 'source_ids': ids[:1]},
                            {'date': '2026-03-15', 'evenement': 'Émission de la facture KERVILAC (fictive)', 'statut': 'etabli', 'source_ids': ids[1:2] or ids[:1]}],
            'pieces_utiles': [{'numero': '1', 'intitule': 'Contrat de prestation', 'apport': 'Obligations des parties', 'source_ids': ids[:1]}],
            'points_faibles': [{'texte': 'Aucun bon de livraison signé au dossier', 'gravite': 'moyen', 'source_ids': ids[:1]}],
            'elements_a_demander': [{'question': 'Avez-vous conservé les bons de livraison signés ?', 'motif': 'Preuve de l’exécution'}],
            'summary': 'Dossier analysé (fictif)'})
    return json.dumps({'couverture': [{'numero': 1, 'statut': 'repondu', 'passage': 'Discussion', 'observation': 'Répondu par l’attestation (pièce n° 4)'}],
                       'risques': [{'texte': 'La prescription n’est pas discutée', 'gravite': 'eleve'}], 'observations': [], 'summary': 'Relecture faite (fictif)'})


def _texte_avec(p, morceaux, delai=20000):
    """5.6.130 : texte de la carte quand tous les passages attendus y sont (elle est redessinée par étapes) ; au terme du délai, le texte tel
    quel, pour que le contrôle nomme le passage absent."""
    try:
        p.wait_for_function('(m) => { const c = document.querySelector("#ws-ai-current .r118-carte"); return c && m.every(x => c.innerText.includes(x)); }',
                            arg=list(morceaux), timeout=delai)
    except Exception:   # noqa: BLE001
        pass
    return O._texte(p)


def _api(p, banc, chemin):
    rep = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return [r.status, await r.json()]; }', banc.url + chemin)
    O.verifier(rep[0] == 200, 'route illisible (HTTP %s) : %s' % (rep[0], chemin))
    return rep[1]


def p118r_recherche_approfondie(banc, s):
    import smtplib
    p = s.page
    sortie = Path(banc.sortie)
    O.preparer(banc)
    avant_modele = banc.modele.reponse
    banc.modele.reponse = reponse_approfondie
    smtp = smtplib.SMTP, smtplib.SMTP_SSL

    def interdit(*_a, **_k):
        raise AssertionError('P118r : envoi SMTP tenté')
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
        p.fill('#ws-ai-question', O.DEMANDE + ', avec une recherche approfondie')   # 5.6.123 : sous-missions seulement si demandées
        with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
            p.click('#ws-ai-send')
        O.verifier(rep.value.ok, 'demande refusée (HTTP %d)' % rep.value.status)
        cree = rep.value.json()
        O.verifier(cree.get('kind') == 'mission5614' and cree.get('resultat118'), 'la demande n’a pas créé une mission complète : %s' % str(cree)[:300])
        mission = cree['resultat118']['mission']
        p.wait_for_selector('#ws-ai-current .mission567-card .r118-carte', timeout=20000)

        # ------------------------------------------------------------------ 2. sous-missions visibles pendant la préparation
        banc.travailler(limite=6)
        p.wait_for_selector('#ws-ai-current .r118-carte .r118-sm', timeout=30000)
        p.wait_for_timeout(600)
        attendus = ('Recherche approfondie', 'Analyse de l’adversaire', 'Analyse de notre dossier', 'Droit et jurisprudence', 'Recherches complémentaires',
                    'Rédaction', 'Relecture contradictoire', 'Agent', 'Appels au modèle')
        texte = _texte_avec(p, attendus)
        for morceau in attendus:
            O.verifier(morceau in texte, '« %s » absent des sous-missions : %r' % (morceau, texte[:1200]))
        donnees = _api(p, banc, '/api440/m56118/resultat/carte?mission=' + mission)
        etats = {x['code']: x['etat'] for x in donnees['sous_missions']['liste']}
        O.verifier(list(etats) == ['adversaire', 'dossier', 'droit', 'complementaires', 'redaction', 'relecture'], 'sous-missions : %s' % etats)
        O.verifier(set(etats.values()) <= {'prevu', 'en_cours', 'fait', 'a_verifier'}, 'états inconnus : %s' % etats)
        O.verifier(etats['relecture'] == 'prevu', 'la relecture contradictoire a commencé avant la rédaction : %s' % etats)
        O.verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, sous-missions (1920 × 1080)')
        O._voir(p, '.r118-sm')
        s.capture(sortie / 'P118r-sous-missions-1920.png')
        s.propre('Sous-missions en préparation (1920 × 1080)')

        # ------------------------------------------------------------------ 3. questions regroupées puis résultat
        appels = banc.modele.nombre()
        O.verifier(O._travailler(banc) >= 5, 'les tâches de la mission n’ont pas été exécutées')
        O.verifier(banc.modele.nombre() > appels, 'le faux modèle n’a pas été appelé')
        for _ in range(4):
            p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte .r118-etat"); return c && ["questions", "a_valider"].includes(c.dataset.etat); }',
                                timeout=60000)
            if O._etat(p) == 'a_valider' and not p.locator('#ws-ai-current .r118-carte form.r118-questions').count():
                break
            p.wait_for_selector('#ws-ai-current .r118-carte form.r118-questions fieldset', timeout=20000)
            p.wait_for_timeout(600)
            O._repondre(p, O._carte(p))
            O._travailler(banc)
        O._attendre_etat(p, 'a_valider')
        p.wait_for_selector('#ws-ai-current .r118-carte .r118-ap-note', timeout=20000)
        p.wait_for_timeout(600)
        s.propre('Questions regroupées puis résultat (1920 × 1080)')

        # ------------------------------------------------------------------ 4. note de synthèse, questions au client, relecture, sources
        attendus = ('Note de synthèse pour l’avocat', 'Choix faits', 'Risques', 'Points à arbitrer', 'Projet de questions au client',
                    'Avez-vous conservé les bons de livraison signés ?', 'AxiorHub ne l’envoie jamais', 'Relecture contradictoire : moyen adverse → réponse',
                    'Moyen n° 1', 'Moyen n° 2', 'Sans réponse', 'Répondu', 'Cohérence des chiffres', 'Correspondance entre avocats jamais produite',
                    'Ce qui n’a pas pu être vérifié', 'Comparaison avec la version précédente', 'Paragraphes et sources', 'Prescription de l’action',
                    'J’ai tout relu : valider l’ensemble', 'Rien n’a été envoyé, déposé ni signé')
        texte = _texte_avec(p, attendus)
        for morceau in attendus:
            O.verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:2500]))
        donnees = _api(p, banc, '/api440/m56118/resultat/carte?mission=' + mission)
        roles = [e['role'] for e in donnees['elements']]
        for role in ('note_synthese', 'questions_client', 'relecture', 'acte_word', 'acte_pdf', 'projet_rpva'):
            O.verifier(role in roles, 'élément « %s » absent : %s' % (role, roles))
        couverture = {c['numero']: c['statut'] for c in donnees['approfondie']['couverture']}
        O.verifier(couverture == {1: 'repondu', 2: 'sans_reponse'}, 'tableau de couverture : %s' % couverture)
        O.verifier(any('Moyen adverse n° 2' in x for x in donnees['reste_a_verifier']), 'moyen sans réponse absent du « Reste à vérifier »')
        etats = {x['code']: x['etat'] for x in donnees['sous_missions']['liste']}
        O.verifier(etats['droit'] == 'a_verifier' and etats['relecture'] == 'a_verifier' and etats['dossier'] == 'fait', 'états finaux : %s' % etats)
        with banc.desk() as d:
            comp = json.loads(d.db.execute("SELECT a.content FROM artifacts5614 a JOIN tasks5614 t ON t.artifact=a.id WHERE t.mission=? AND t.code='C26'",
                                           (mission,)).fetchone()['content'])
        O.verifier(comp['statut'] in ('non_utile', 'mode_local_strict'), 'recherches complémentaires : %s' % comp.get('summary'))
        O.verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, note et relecture (1920 × 1080)')
        O._voir(p, '.r118-ap-note')
        s.capture(sortie / 'P118r-note-relecture-1920.png')
        p.evaluate('() => document.querySelectorAll("#ws-ai-current .r118-carte details.r118-ap-paragraphes, #ws-ai-current .r118-carte details.r118-ap-comparaison")'
                   '.forEach(d => { d.open = true; })')
        p.wait_for_timeout(300)
        texte = _texte_avec(p, ('Pièce n° 1 — ',))
        O.verifier('Pièce n° 1 — ' in texte, 'paragraphes non reliés aux pièces : %r' % texte[-1500:])
        O._voir(p, '.r118-ap-paragraphes')
        s.capture(sortie / 'P118r-paragraphes-1920.png')
        s.propre('Note de synthèse, relecture, paragraphes et sources (1920 × 1080)')

        # ------------------------------------------------------------------ 5. même carte à 390 px
        p.set_viewport_size({'width': 390, 'height': 1800})
        p.wait_for_timeout(400)
        O.verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        deborde = p.evaluate('() => { const c = document.querySelector("#ws-ai-current .r118-carte"); return c ? c.scrollWidth - c.clientWidth : -1; }')
        O.verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
        O._carte(p).locator('.r118-sm').scroll_into_view_if_needed()
        O._capture_390(p, sortie / 'P118r-sous-missions-390.png')
        O._carte(p).locator('.r118-ap-note').scroll_into_view_if_needed()
        O._capture_390(p, sortie / 'P118r-note-390.png')
        s.propre('Sous-missions et note à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.wait_for_timeout(300)

        # ------------------------------------------------------------------ 6. validation de l'ensemble (rien n'est envoyé)
        with p.expect_response(lambda r: '/m56118/resultat/valider' in r.url) as rep:
            O._carte(p).locator('button.r118-valider').click()
        O.verifier(rep.value.ok, 'validation refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        valide = rep.value.json()
        O.verifier(valide['etat'] == 'validee' and valide['validation']['sha256'] == donnees['empreinte'], 'validation : %s' % str(valide)[:300])
        O.verifier(valide['envoye'] is False and valide.get('sous_missions'), 'la carte validée annonce un envoi ou perd les sous-missions')
        O._attendre_etat(p, 'validee', 20000)
        s.propre('Ensemble validé (1920 × 1080)')

        # ------------------------------------------------------------------ 7. réponse donnée pendant un rechargement : gardée (5.6.130)
        gardee = p.evaluate(REPONSE_PENDANT_RECHARGEMENT)
        O.verifier(gardee == ['', 'Greffe fictif'], 'réponse à la question suivante effacée par le rechargement : %r' % gardee)
    finally:
        smtplib.SMTP, smtplib.SMTP_SSL = smtp
        banc.modele.reponse = avant_modele


# Carte isolée, serveur simulé : la première réponse enregistrée fait paraître une seconde question ; l'avocat y répond avant que la carte ne
# soit relue. Rend [valeur relue de la première question, si elle est encore là ; valeur gardée de la seconde].
REPONSE_PENDANT_RECHARGEMENT = '''async () => {
  const vrai = window.fetch, suivre = window.axh567Suivre, pause = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const question = (id) => ({ id, decision: 'd-' + id, type: 'texte', libelle: 'Question ' + id, niveau: 'x', niveau_libelle: '', ouverte: true, valeur: '' });
  const vue = (id) => new Response(JSON.stringify({ titre: 'Essai', etat: 'questions', questions: [question(id)] }), { headers: { 'Content-Type': 'application/json' } });
  let repondu = false;
  const zone = document.createElement('div');
  document.body.appendChild(zone);
  const saisir = (texte) => { const c = zone.querySelector('input[type=text]'); c.value = texte; c.dispatchEvent(new Event('input', { bubbles: true })); };
  try {
    window.axh567Suivre = undefined;
    window.fetch = async (u, o) => {
      if (o && o.method === 'POST') { repondu = true; return vue('deux'); }
      if (repondu) await pause(400);
      return vue(repondu ? 'deux' : 'un');
    };
    window.axiorhubResultat56118.carte({ resultat118: { mission: 'essai-isole' } }, zone);
    await pause(100);
    saisir('Première');
    zone.querySelector('form.r118-questions').requestSubmit();
    await pause(100);
    saisir('Greffe fictif');
    await pause(700);
    const un = zone.querySelector('input[name=un]');
    return [un ? un.value : '', (zone.querySelector('input[name=deux]') || {}).value || ''];
  } finally { window.fetch = vrai; window.axh567Suivre = suivre; zone.remove(); }
}'''


PARCOURS = (('P118r', 'Mission « Réponds aux dernières conclusions de MARTIN » → six sous-missions (adversaire, dossier, droit, recherches complémentaires, '
             'rédaction, relecture contradictoire) → note de synthèse, questions au client, couverture, comparaison, paragraphes et sources → validation '
             '(1920, 390 px)', p118r_recherche_approfondie),)
