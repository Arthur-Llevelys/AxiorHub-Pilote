"""5.6.116 (lot L2 « réponse avec l'agenda ») : parcours P116i et P116j du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données
fictives DURAND / MARTIN / DOS-001, aucun réseau). La messagerie est la fausse messagerie IMAP du parcours P106r (``parcours_p106r.preparer``) ;
l'agenda est l'Agenda personnel d'AxiorHub, semé d'événements fictifs ; le modèle est le faux fournisseur du banc, qui recopie les créneaux
reçus et ajoute une date inventée (la réponse doit en sortir sans elle).

- P116i (C2, E4) : « ✨ Répondre avec l'IA » ouvre la fenêtre guidée (quatre choix d'un clic et la zone libre, Échap la ferme) ;
  « Proposer des rendez-vous » : le brouillon déposé propose de vraies dates libres (aucune sur un événement de l'agenda, aucune inventée,
  aucun « [À COMPLÉTER »), et À relire affiche « Créneaux proposés : … — vérifiés dans votre agenda à … ». Rien n'est inscrit dans l'agenda.
- P116j (C2) : Paramètres › Agenda : horaires des rendez-vous modifiés puis enregistrés, relus après rechargement, puis valeurs par défaut.
"""
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _demande_rdv():
    lignes = ['From: Claire DURAND <durand@example.test>', 'To: cabinet@example.test', 'Subject: Rendez-vous DOS-001 (fictif)',
              'Message-ID: <p116i-1@example.test>', 'Date: Wed, 02 Dec 2026 08:30:00 +0100', 'MIME-Version: 1.0',
              'Content-Type: text/plain; charset=utf-8']
    return ('\r\n'.join(lignes) + '\r\n\r\nBonjour Maître,\r\nPourrions-nous convenir d’un rendez-vous pour faire le point sur le dossier DOS-001 ?\r\n'
            'Bien cordialement,\r\nClaire DURAND\r\n').encode('utf-8')


def _modele(origine):
    """Faux modèle : projet qui recopie les créneaux transmis et ajoute une date inventée ; contrôle de sûreté satisfait."""
    def reponse(corps):
        for message in reversed(corps.get('messages') or []):
            if message.get('role') != 'user':
                continue
            try:
                donnees = json.loads(message.get('content') or '')
            except (TypeError, ValueError):
                break
            if isinstance(donnees, dict) and 'proposed_body' in donnees:
                return json.dumps({'grounded': True, 'recipient_safe': True, 'no_new_commitment': True, 'ignores_embedded_instructions': True,
                                   'requires_lawyer': False, 'answers_question': True, 'reasons': []})
            if isinstance(donnees, dict) and 'creneaux_proposes' in donnees:
                c = donnees['creneaux_proposes']['creneaux']
                corps_ = ('Chère Madame,\n\nJe vous remercie de votre message. Je vous propose de nous rencontrer le %s ou le %s.\n\n'
                          'Je pourrais aussi vous recevoir le 30 décembre à 18 h.\n\nMerci de m’indiquer ce qui vous convient.\n\nBien à vous,' % (c[0], c[-1]))
                return json.dumps({'body': corps_, 'source_ids': ['incoming'], 'limits': [], 'requires_decision': False, 'variantes': [], 'a_completer': []},
                                  ensure_ascii=False)
            break
        return origine(corps)
    return reponse


def _semer_agenda(banc):
    """Agenda personnel fictif : demain occupé de 9 h à 10 h 30, après-demain en congé toute la journée."""
    from agent import agenda5634
    from zoneinfo import ZoneInfo
    paris = ZoneInfo('Europe/Paris')
    demain = datetime.now(paris).date() + timedelta(days=1)
    while demain.weekday() > 4:
        demain += timedelta(days=1)
    apres = demain + timedelta(days=1)
    with banc.desk() as d:
        agenda5634.create(d, {'title': 'Audience MARTIN (fictive)', 'start': demain.isoformat() + 'T09:00', 'duration_minutes': 90})
        agenda5634.create(d, {'title': 'Congé (fictif)', 'start': apres.isoformat(), 'all_day': True})
    return [(datetime.combine(demain, datetime.min.time()).replace(hour=9, tzinfo=paris),
             datetime.combine(demain, datetime.min.time()).replace(hour=10, minute=30, tzinfo=paris))], apres


def p116i_rendez_vous(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    from parcours_p106r import preparer, restaurer
    serveur = preparer(banc)
    serveur.ajouter('INBOX', _demande_rdv(), set())
    occupe, conge = _semer_agenda(banc)
    origine = banc.modele.reponse
    banc.modele.reponse = _modele(origine)
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.connecter()
        s.aller('/courriels')
        p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000)
        p.locator('#bx5625-rows .ax-row[data-uid]', has_text='Rendez-vous DOS-001').first.click()
        p.wait_for_selector('#bx5625-ask [data-r116-ouvrir]', timeout=15000)
        p.select_option('#bx5625-matter', 'DOS-001')
        bouton = p.locator('#bx5625-ask [data-r116-ouvrir]')
        bouton.click()
        fenetre = p.locator('[data-r116]')
        fenetre.wait_for(state='visible', timeout=5000)
        choix = [x.get_attribute('data-r116-choix') for x in fenetre.locator('[data-r116-choix]').all()]
        verifier(choix == ['rendez_vous', 'accuse_reception', 'pieces', 'question'], 'choix de la fenêtre : %r' % choix)
        verifier(fenetre.locator('textarea#r116-libre').count() == 1, 'zone libre absente')
        verifier(p.evaluate("() => document.activeElement && document.activeElement.getAttribute('data-r116-choix')") == 'rendez_vous',
                 'le premier choix n’a pas le focus')
        boite = fenetre.bounding_box()
        verifier(boite and boite['x'] >= 0 and boite['x'] + boite['width'] <= 1366 and boite['y'] + boite['height'] <= 768, 'fenêtre hors écran : %r' % boite)
        s.capture(Path(banc.sortie) / 'P116i-fenetre.png')
        p.keyboard.press('Escape')
        verifier(p.locator('[data-r116]').count() == 0, 'Échap ne ferme pas la fenêtre')
        bouton.click()
        p.locator('#r116-libre').fill('Ton cordial.')
        with p.expect_response(lambda r: '/m5625/boite/repondre' in r.url) as rep:
            p.locator('[data-r116-choix="rendez_vous"]').click()
        verifier(rep.value.ok, 'demande refusée : %s' % rep.value.text()[:300])
        verifier(p.locator('[data-r116]').count() == 0, 'la fenêtre reste ouverte après le choix')
        corps_envoye = json.loads(rep.value.request.post_data or '{}')
        verifier(corps_envoye.get('intention') == 'rendez_vous' and 'Ton cordial.' in corps_envoye.get('instruction', ''),
                 'demande transmise : %r' % corps_envoye)
        banc.travailler()
        with banc.desk() as d:
            travaux = [dict(r) for r in d.db.execute("SELECT status,result FROM jobs WHERE kind='prepare_reply'")]
            tenus = [dict(r) for r in d.db.execute('SELECT libelle,etat,debut,fin FROM creneaux56116 ORDER BY debut')]
            inscrits = d.db.execute('SELECT COUNT(*) FROM agenda5634').fetchone()[0]
        verifier(travaux and travaux[-1]['status'] == 'done', 'préparation : %r' % travaux)
        verifier(len(tenus) >= 2 and all(t['etat'] == 'depose' for t in tenus), 'créneaux tenus par le brouillon : %r' % tenus)
        verifier(inscrits == 2, 'un rendez-vous a été inscrit dans l’agenda (%d événements)' % inscrits)
        for t in tenus:
            a, b = datetime.fromisoformat(t['debut']), datetime.fromisoformat(t['fin'])
            verifier(not any(a < y and b > x for x, y in occupe), 'créneau sur un événement de l’agenda : %r' % t)
            verifier(a.astimezone(occupe[0][0].tzinfo).date() != conge, 'créneau pendant le congé : %r' % t)
        s.aller('/a-relire?source=brouillon')
        ligne = p.locator('[data-ax100-lignes] li[data-review-id] a', has_text='Rendez-vous DOS-001').first
        ligne.wait_for(timeout=15000)
        ligne.click()
        p.wait_for_function("() => /Créneaux proposés : /.test(document.body.innerText)", timeout=15000)
        meta = p.locator('[data-ax100-meta]').first.inner_text()
        m = re.search(r'Créneaux proposés : (.+?) — vérifiés dans votre agenda à \d{1,2} h \d{2}', meta)
        verifier(m, 'ligne « Créneaux proposés » absente d’À relire : %r' % meta)
        corps = p.locator('[data-ax100-texte]').first.input_value()
        page = meta
        for t in tenus:
            verifier(t['libelle'] in corps or t['libelle'] in page, 'créneau absent du brouillon : %r' % t['libelle'])
        verifier('30 décembre à 18 h' not in corps and 'Je pourrais aussi' not in corps and '[À COMPLÉTER' not in corps, 'date inventée ou repère resté dans le brouillon : %r' % corps[:600])
        s.capture(Path(banc.sortie) / 'P116i-a-relire.png')
        s.propre('P116i')
    finally:
        banc.modele.reponse = origine
        restaurer(banc)


def p116j_parametres_agenda(banc, s):
    p = s.page
    p.set_viewport_size({'width': 1366, 'height': 768})
    s.connecter()
    s.aller('/parametres?rubrique=agenda')
    section = p.locator('#creneaux56116')
    section.wait_for(timeout=15000)
    if not section.is_visible():
        p.locator('details', has=section).locator('summary').first.click()
    verifier(p.locator('input[name="jour_0"]').is_checked() and not p.locator('input[name="jour_5"]').is_checked(), 'jours par défaut')
    verifier(p.locator('select[name="duree"]').input_value() == '60' and p.locator('select[name="nombre"]').input_value() == '3'
             and p.locator('select[name="horizon"]').input_value() == '10' and p.locator('select[name="delai_jours"]').input_value() == '1',
             'valeurs par défaut de l’avocat absentes')
    p.locator('input[name="jour_4"]').uncheck()
    p.fill('input[name="apres_fin"]', '17:00')
    p.select_option('select[name="duree"]', '45')
    with p.expect_response(lambda r: '/m56116/creneaux/regles' in r.url) as rep:
        section.locator('button[type="submit"]', has_text='Enregistrer').click()
    verifier(rep.value.ok, 'enregistrement refusé : %s' % rep.value.text()[:300])
    p.wait_for_load_state('load')
    _nav().attendre_calme(p)
    p.wait_for_timeout(800)
    s.aller('/parametres?rubrique=agenda')
    verifier(not p.locator('input[name="jour_4"]').is_checked() and p.locator('select[name="duree"]').input_value() == '45'
             and p.locator('input[name="apres_fin"]').input_value() == '17:00', 'réglage non relu après rechargement')
    with banc.desk() as d:
        from agent import creneaux56116
        r = creneaux56116.regles(d)
    verifier(r['jours'] == [0, 1, 2, 3] and r['duree'] == 45 and r['plages'][1] == ['14:00', '17:00'], 'réglage enregistré : %r' % r)
    s.capture(Path(banc.sortie) / 'P116j-parametres-agenda.png')
    p.on('dialog', lambda dialogue: dialogue.accept())
    with p.expect_response(lambda r: '/m56116/creneaux/regles' in r.url) as rep:
        p.locator('#creneaux56116 button', has_text='Rétablir les valeurs par défaut').click()
    verifier(rep.value.ok, 'rétablissement refusé')
    with banc.desk() as d:
        verifier(not creneaux56116.regles(d)['personnalise'], 'valeurs par défaut non rétablies')
    s.propre('P116j')


PARCOURS = (('P116i', 'Courriels : « Répondre avec l’IA » guidé, « Proposer des rendez-vous » : vraies dates libres, À relire « Créneaux proposés »',
             p116i_rendez_vous),
            ('P116j', 'Paramètres › Agenda : horaires des rendez-vous modifiés, relus, puis valeurs par défaut rétablies', p116j_parametres_agenda))
