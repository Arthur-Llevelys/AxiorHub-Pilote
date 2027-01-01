"""5.6.135 : parcours de navigateur « Codes officiels » (Paramètres › Recherche juridique) : absents, installés, installation lancée."""
from pathlib import Path
from unittest.mock import patch

from parcours_p130 import SANS_DEFILEMENT, _sombre, verifier


def p135c_codes(banc, s):
    """Sans la copie : la conséquence et la taille du téléchargement sont dites. Avec elle : date des données et gestes. Un clic lance l'installation, une seule fois."""
    from parcours_delai import facteur
    p, sortie = s.page, Path(banc.sortie)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()

    def ouvrir():
        s.aller('/parametres?rubrique=recherche')
        p.evaluate("() => { let x = document.querySelector('#codes135'); while (x) { if (x.tagName === 'DETAILS') x.open = true; x = x.parentElement; } }")
        p.locator('#codes135').scroll_into_view_if_needed()
    ouvrir()
    dit = p.locator('#codes135').inner_text()
    verifier('ni règle ni date limite' in dit and '1,3 Go' in dit and '12 Go' in dit, 'P135c : conséquence ou taille absente : %s' % dit[:200])
    verifier(p.locator('#codes135 button').count() == 2 and 'Installer la jurisprudence' in dit and '300 Mo' in dit, 'P135c : deux installations attendues, chacune avec sa taille : %s' % dit[-400:])
    s.capture(sortie / 'P135c-absents.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P135c : défilement horizontal (380 px)')
    p.locator('#codes135').scroll_into_view_if_needed()
    s.capture(sortie / 'P135c-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    with p.expect_response(lambda r: r.url.endswith('m5636/codes'), timeout=20000 * facteur()) as recu:
        p.locator('#codes135 button').first.click()
    verifier(recu.value.status == 200, 'P135c : lancement refusé (%s) %s' % (recu.value.status, recu.value.text()[:200]))
    p.wait_for_timeout(2000 * facteur())      # la page se recharge d'elle-même
    ouvrir()
    verifier('Installation en cours' in p.locator('#codes135').inner_text() and p.locator('#codes135 button').count() == 1, 'P135c : installation non signalée, ou relançable')
    with p.expect_response(lambda r: r.url.endswith('m5636/codes'), timeout=20000 * facteur()) as recu:
        p.locator('#codes135 button').click()
    verifier(recu.value.status == 200, 'P135c : jurisprudence refusée (%s) %s' % (recu.value.status, recu.value.text()[:200]))
    p.wait_for_timeout(2000 * facteur())
    ouvrir()
    verifier(p.locator('#codes135').inner_text().count('Installation en cours') == 2 and not p.locator('#codes135 button').count(), 'P135c : jurisprudence non signalée, ou relançable')
    with banc.desk() as d:
        verifier(d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='legi56126_telecharger'").fetchone()[0] == 1, 'P135c : une seule installation attendue')
        verifier(d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='jurisprudence56128_telecharger'").fetchone()[0] == 2, 'P135c : deux corpus attendus')
        d.db.execute("DELETE FROM jobs WHERE kind IN ('legi56126_telecharger','jurisprudence56128_telecharger')")
        d.db.commit()
    pret = {'articles': 1186435, 'codes': ['LEGITEXT000006070721'], 'textes': 60904, 'importe_le': '2026-12-29', 'au': '2020-01-06', 'cherchable': True}
    arrets = {'corpus': {'CASS': {'nombre': 145408, 'importe_le': '2027-01-01'}, 'CONSTIT': {'nombre': 7423, 'importe_le': '2027-01-01'}}, 'place_libre_go': 200}
    with patch('agent.legi56126.etat', return_value=pret), patch('agent.juris135.cherchable', return_value=True), patch('agent.jurisprudence56128.etat', return_value=arrets):
        ouvrir()
        dit = p.locator('#codes135').inner_text()
        verifier('06/01/2020' in dit and 'plus d’une semaine' in dit and '1 186 435' in dit.replace('\u202f', ' ').replace('\xa0', ' '), 'P135c : date ou ancienneté absente : %s' % dit[:300])
        verifier(p.locator('#codes135 button').count() == 3, 'P135c : « Mettre à jour » (codes, jurisprudence) et la mise à jour hebdomadaire attendus')
        verifier('152 831' in dit.replace('\u202f', ' ').replace('\xa0', ' ') and 'Un arrêt absent peut exister' in dit, 'P135c : nombre ou limite de la jurisprudence absents : %s' % dit[-400:])
        s.capture(sortie / 'P135c-installes.png')
        _sombre(banc, s, 'P135c-sombre.png')
    s.propre('Codes officiels')


def p135t_travaux(banc, s):
    """Rédiger › Modèles : dix travaux et deux méthodes communes ; la consigne du cabinet s'enregistre et revient après rechargement."""
    from parcours_delai import facteur
    p, sortie = s.page, Path(banc.sortie)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/production?vue=modeles')
    verifier(p.locator('#travaux135 .travaux135-fiche').count() == 12, 'P135t : douze fiches attendues')
    f = p.locator('#travail-mise_en_demeure')
    f.locator('> summary').click()
    dit = f.inner_text()
    verifier('D441-5' in dit and 'Points contrôlés' in dit and 'Plan suivi' in dit, 'P135t : fiche incomplète : %s' % dit[:300])
    s.capture(sortie / 'P135t-fiche.png')
    verifier('Trame suivie' in dit and 'Proposition à valider' in dit, 'P135t : trame ou proposition absente : %s' % dit[:300])
    f.locator('.travaux135-trame > summary').last.click()
    verifier('Je vous mets en demeure' in f.locator('.travaux135-trame > pre').last.inner_text(), 'P135t : trame illisible')
    s.capture(sortie / 'P135t-trame.png')
    f.locator('textarea[name="consignes"]').fill('Toujours proposer un échéancier.')
    with p.expect_response(lambda r: r.url.endswith('m5636/travaux'), timeout=20000 * facteur()) as recu:
        f.locator('form:has(textarea[name="consignes"]) button[type="submit"]').click()
    verifier(recu.value.status == 200, 'P135t : enregistrement refusé (%s) %s' % (recu.value.status, recu.value.text()[:200]))
    p.wait_for_timeout(2000 * facteur())
    s.aller('/production?vue=modeles')
    verifier(p.locator('#travail-mise_en_demeure textarea[name="consignes"]').input_value() == 'Toujours proposer un échéancier.', 'P135t : consigne perdue')
    verifier('Consignes du cabinet' in p.locator('#travail-mise_en_demeure > summary').inner_text(), 'P135t : consigne non signalée sur la fiche fermée')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    p.locator('#travail-mise_en_demeure > summary').click()
    p.locator('#travail-mise_en_demeure .travaux135-trame > summary').last.click()
    verifier(p.evaluate(SANS_DEFILEMENT), 'P135t : défilement horizontal (380 px)')
    s.capture(sortie / 'P135t-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    _sombre(banc, s, 'P135t-sombre.png')
    s.propre('Travaux fréquents')


def p135m_maintien(banc, s):
    """Règle grave sous une réponse : règle, faits et conditions lisibles ; maintenir exige un motif et une confirmation ; l'alerte reste ensuite."""
    import json
    import parcours_p109h as H
    from parcours_delai import facteur
    from parcours_p134 import _poser134, _reponse134
    from agent import maintien135
    p, sortie, attente = s.page, Path(banc.sortie), int(20000 * facteur())
    dossier = H._nav().MATTERS[0][0]
    _reponse134(banc)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    _, travail = _poser134(banc, s, 'Quels points du dossier appellent une réponse ?', attente)
    verifier(banc.travailler() >= 1, 'P135m : aucun travail exécuté')
    alerte = {'id': 'PRO-01', 'niveau': 'critique', 'titre': 'Tribunal de commerce saisi contre un défendeur qui n’est pas commerçant', 'passage': 'M. Fictif, retraité', 'probleme': 'Le défendeur a acheté pour son usage privé.',
              'regle': 'Le tribunal de commerce juge les litiges entre commerçants.', 'source': 'article L721-3 du Code de commerce', 'conditions': ['Le tribunal de commerce est envisagé.', 'Le défendeur n’est pas commerçant.'],
              'a_confirmer': 'Un extrait du registre montre la qualité du défendeur.', 'suivie': True, 'maintenu': False, 'bloque': True}
    with banc.desk() as d:
        args = json.loads(d.db.execute('SELECT args FROM jobs WHERE id=?', (travail,)).fetchone()[0])
        demande, fil = d.db.execute("SELECT id,thread_id FROM assistant_messages WHERE job_id=? AND role='user'", (travail,)).fetchone()[:]
        reponse = d.db.execute("SELECT id FROM assistant_messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (fil,)).fetchone()[0]
        d.db.execute('UPDATE assistant_threads SET matter=? WHERE id=?', (dossier, fil))
        maintien135.retenir(d, {'matter': dossier, 'auteur': args.get('auteur'), 'fil133': fil, 'message133': demande}, fil, demande, reponse, 'Prépare l’assignation', 'Projet fictif.', {'alje135': [alerte]})
    bloc = p.locator('.mt135')

    def ouvrir():
        s.aller('/assistant?vue=historique&thread=' + fil)
        p.wait_for_selector('.mt135', timeout=attente)
        bloc.scroll_into_view_if_needed()
    ouvrir()
    dit = bloc.inner_text()
    for attendu in ('Document Word suspendu', 'Alerte critique', 'L721-3', 'usage privé', 'Le défendeur n’est pas commerçant', 'extrait du registre', 'continuer à modifier le projet'):
        verifier(attendu in dit, 'P135m : « %s » absent : %s' % (attendu, dit[:500]))
    s.capture(sortie / 'P135m-attente.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    ouvrir()
    bloc.get_by_role('button', name='Maintenir malgré l’alerte').click()
    verifier(p.evaluate(SANS_DEFILEMENT), 'P135m : défilement horizontal (380 px)')
    bloc.locator('.mt135-confirmer').scroll_into_view_if_needed()
    s.capture(sortie / 'P135m-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    confirmer = bloc.get_by_role('button', name='Confirmer le maintien')
    with p.expect_response(lambda r: 'maintien/decider' in r.url, timeout=attente) as recu:      # sans motif : refus lisible, rien n'est pris
        confirmer.click()
    verifier(recu.value.status == 400, 'P135m : maintien sans motif accepté (%s)' % recu.value.status)
    p.wait_for_function("() => /dix caractères/.test(document.querySelector('.mt135-dire').textContent)", timeout=attente)
    s.erreurs[:] = [x for x in s.erreurs if '400' not in x]      # le refus voulu ci-dessus (seul toléré)
    bloc.get_by_label('Votre motif').fill('Accord écrit de l’adversaire sur la compétence.')
    bloc.locator('input[type=checkbox]').check()
    bloc.scroll_into_view_if_needed()
    s.capture(sortie / 'P135m-confirmation.png')
    with p.expect_response(lambda r: 'maintien/decider' in r.url, timeout=attente) as recu:
        confirmer.click()
    verifier(recu.value.status == 200, 'P135m : maintien refusé (%s) %s' % (recu.value.status, recu.value.text()[:300]))
    p.wait_for_selector('.mt135-maintenue', timeout=attente)
    with banc.desk() as d:
        verifier(d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='travail133'").fetchone()[0] == 1, 'P135m : un seul nouveau travail attendu')
        d.db.execute("DELETE FROM jobs WHERE kind='travail133'")
        d.db.commit()
    ouvrir()
    dit = bloc.inner_text()
    for attendu in ('Maintien malgré alerte', 'Alerte critique', 'Accord écrit de l’adversaire', 'ne vaut pas validation juridique'):
        verifier(attendu in dit, 'P135m : « %s » absent après la décision : %s' % (attendu, dit[:500]))
    verifier('conforme' not in dit.lower() and bloc.locator('button').count() == 0, 'P135m : statut ou geste inattendu après la décision')
    s.capture(sortie / 'P135m-maintenu.png')
    _sombre(banc, s, 'P135m-sombre.png')
    s.propre('Règle grave : maintien motivé')


def p135d_dictee(banc, s):
    """Dictée : TinyASR par défaut, moteur réellement chargé dans la page, rien envoyé au serveur ; Whisper et le service du navigateur au choix."""
    import base64
    import os
    from parcours_delai import facteur
    p, sortie = s.page, Path(banc.sortie)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/parametres?rubrique=voix')
    p.evaluate("() => { let x = document.querySelector('#dictee56135'); while (x) { if (x.tagName === 'DETAILS') x.open = true; x = x.parentElement; } }")
    carte = p.locator('#dictee56135')
    carte.scroll_into_view_if_needed()
    noms = carte.locator('fieldset label strong').all_inner_texts()
    verifier(noms[:2] == ['TinyASR', 'Whisper'] and len(noms) == 3, 'P135d : moteurs proposés : %s' % noms)
    verifier(carte.locator('input[value=tiny]').is_checked() and carte.locator('input[value=local]').is_disabled(), 'P135d : TinyASR non choisi par défaut, ou Whisper absent proposé')
    menu = carte.locator('select.dictation-mode')
    verifier(menu.input_value() == 'tiny' and menu.locator('option').all_inner_texts() == noms, 'P135d : menu du micro différent de la carte')
    s.capture(sortie / 'P135d-carte.png')
    envois = []
    p.on('request', lambda r: envois.append(r.url) if r.url.endswith('/dictation') else None)
    voix = os.environ.get('AXIORHUB_ESSAI_VOIX')      # dictée fictive, hors dépôt ; sans elle : un son sans parole
    son = base64.b64encode(Path(voix).read_bytes()).decode() if voix else ''
    out = p.evaluate("""async (son) => {
      const prefix = document.querySelector('meta[name=axiorhub-prefix]').content;
      let corps;
      if (son) corps = new Blob([Uint8Array.from(atob(son), c => c.charCodeAt(0))], {type: 'audio/wav'});
      else {
        const n = 32000, v = new DataView(new ArrayBuffer(44 + n * 2)), t = (o, x) => [...x].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
        t(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); t(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
        v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); t(36, 'data'); v.setUint32(40, n * 2, true);
        for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, 3000 * Math.sin(i / 6), true);
        corps = new Blob([v.buffer], {type: 'audio/wav'});
      }
      const t0 = performance.now(), r = await fetch(prefix + '/dictation', {method: 'POST', body: corps}), d = await r.json(), ms = performance.now() - t0;
      return {statut: r.status, d, ms};
    }""", son)
    verifier(out['statut'] == 200 and isinstance(out['d'].get('text'), str) and bool(out['d']['text'].strip()) == bool(voix), 'P135d : transcription dans la page : %s' % out)
    verifier(not envois, 'P135d : la voix est partie vers le serveur : %s' % envois)
    if voix:
        print('P135d', round(out['ms']), 'ms :', out['d']['text'])
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300 * facteur())
    verifier(p.evaluate(SANS_DEFILEMENT), 'P135d : défilement horizontal (380 px)')
    s.capture(sortie / 'P135d-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    carte.locator('input[value=browser]').check()
    verifier(menu.input_value() == 'browser', 'P135d : le choix de la carte ne change pas le micro')
    s.aller('/parametres?rubrique=voix')
    verifier(p.evaluate("window.ax135Dictee.mode()") == 'browser', 'P135d : choix perdu au rechargement')
    p.evaluate("window.ax135Dictee.choisir('tiny')")
    s.propre('Dictée par TinyASR')


def p135r_routines(banc, s):
    """Routines livrées : les deux cartes, le choix du dossier à analyser, un passage réel et son compte rendu."""
    p, sortie = s.page, Path(banc.sortie)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()

    def carte():
        s.aller('/aujourdhui')
        p.evaluate("() => { const d = document.querySelector('.r99-detail'); if (d) d.open = true; }")
        c = p.locator('#r52-r135-documents')
        c.scroll_into_view_if_needed()
        return c
    c = carte()
    verifier(p.locator('#r52-r135-audiences').count() == 1, 'P135r : routine des audiences absente')
    verifier('Scanner (automatique)' in c.inner_text(), 'P135r : dossier analysé non dit : %s' % c.inner_text()[:300])
    s.capture(sortie / 'P135r-cartes.png')
    c.locator('[data-r135-dossier]').click()
    d = p.locator('.r135-dossier')
    d.locator('.c5670-entry').first.click()
    d.locator('.c5670-entry', has_text='📁').first.wait_for()
    verifier(d.get_by_role('button', name='Analyser maintenant').is_disabled(), 'P135r : l’espace entier est proposé à l’analyse')
    nom = d.locator('.c5670-entry', has_text='📁').first.inner_text().replace('📁', '').strip()
    d.locator('.c5670-entry', has_text='📁').first.click()
    p.wait_for_function("() => !document.querySelector('.r135-dossier .ax-btn').disabled")
    s.capture(sortie / 'P135r-choix.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    verifier(p.evaluate(SANS_DEFILEMENT), 'P135r : défilement horizontal (380 px)')
    s.capture(sortie / 'P135r-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    with p.expect_response(lambda r: 'routine/lancer' in r.url) as recu:
        d.get_by_role('button', name='Analyser maintenant').click()
    verifier(recu.value.status == 200, 'P135r : lancement refusé (%s) %s' % (recu.value.status, recu.value.text()[:200]))
    p.wait_for_timeout(1500)
    for _ in range(3):
        if not banc.travailler():
            break
    c = carte()
    verifier(nom in c.inner_text(), 'P135r : dossier choisi non affiché : %s' % c.inner_text()[:300])
    c.locator('.r52-report summary').click()
    verifier('Nouveaux documents' in c.locator('.r52-report').inner_text(), 'P135r : compte rendu absent : %s' % c.inner_text()[:400])
    s.capture(sortie / 'P135r-compte-rendu.png')
    _sombre(banc, s, 'P135r-sombre.png')
    s.propre('Routines livrées')


PARCOURS = (('P135r', 'Routines livrées : audiences, nouveaux documents, choix du dossier à analyser', p135r_routines), ('P135d', 'Dictée : TinyASR par défaut, dans la page, rien envoyé ; autres moteurs au choix', p135d_dictee), ('P135m', 'Règle grave : suspension, maintien motivé, alerte conservée', p135m_maintien), ('P135t', 'Travaux fréquents : dix fiches, consigne du cabinet enregistrée', p135t_travaux), ('P135c', 'Codes officiels : absents, installés, installation lancée une seule fois', p135c_codes),)
