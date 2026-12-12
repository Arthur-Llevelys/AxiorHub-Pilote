"""5.6.120 (lot ST) : parcours P120st du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Standard du cabinet (/accueil-administratif), en administrateur, avec le pont factice local (aucun appel téléphonique) :
1. quatre rubriques (Appels, Messages, Appeler, Réglages) ; « Bientôt disponible » pour la conversation réelle ;
2. Réglages : carte « Accueil téléphonique » du lot FO, réglages du standard enregistrés (nom annoncé, adresse) ;
3. Appels : appel simulé — annonce de l'assistante automatique, urgence notée (avocat prévenu, « simulé »), nom, numéro, dossier évoqué,
   créneau libre proposé puis noté « à confirmer », annonce avant l'enregistrement, message laissé ; fiche : dossier probable proposé,
   créneau confirmé par l'avocat, « Rattacher au dossier » ;
4. Messages : audio et transcription ; audio arrivé à échéance PROPOSÉ à la suppression (rien de supprimé seul), supprimé après
   confirmation de l'administrateur, transcription gardée ;
5. Appeler : « Bientôt disponible » ; appel confié à l'assistante créé, validé par l'avocat, lancé en simulation, compte rendu ;
6. IA en pause : message d'accueil enregistré et prise de message, sans conversation ;
7. 390 px : aucune rubrique ne défile horizontalement.
Captures 1920 × 1080 et 390 px ; aucune erreur JavaScript ni requête hors du banc.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
PARIS = ZoneInfo('Europe/Paris')


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _delai(ms):
    try:
        from parcours_delai import facteur
        return int(ms * facteur())
    except Exception:   # noqa: BLE001
        return ms


def _jour_ouvre(decalage=1):
    jour = datetime.now(PARIS).date() + timedelta(days=decalage)
    while jour.weekday() >= 5:
        jour += timedelta(days=1)
    return jour


def _creneaux_fictifs(desk, maintenant=None):
    from agent.creneaux56116 import libelle
    jour = _jour_ouvre(2)
    out = []
    for h in (10, 15):
        debut = datetime(jour.year, jour.month, jour.day, h, 0, tzinfo=PARIS)
        out.append({'id': 'slot-%d' % h, 'start': debut.isoformat(), 'end': (debut + timedelta(hours=1)).isoformat(), 'libelle': libelle(debut, PARIS)})
    return out


def _attendre_texte(p, selecteur, texte, delai=15000):
    p.wait_for_function("([s, t]) => [...document.querySelectorAll(s)].some(n => n.textContent.includes(t))", arg=[selecteur, texte],
                        timeout=_delai(delai))


def _cliquer_et_recharger(p, locator, route):
    p.evaluate('() => { window.__bancSt120 = true; }')
    with p.expect_response(lambda r: ('/m56120/standard/' + route) in r.url, timeout=_delai(20000)) as rep:
        locator.click()
    if not rep.value.ok:   # corps lu seulement en cas de refus (après le rechargement, le navigateur l'a libéré)
        verifier(False, '%s refusé : %s' % (route, rep.value.text()[:300]))
    p.wait_for_function('() => !window.__bancSt120', timeout=_delai(20000))
    p.wait_for_load_state('load')
    return rep.value


def _sim_envoyer(p, texte, attendu):
    avant = p.locator('#st120-sim-fil li').count()
    p.fill('#st120-sim-texte', texte)
    with p.expect_response(lambda r: r.url.endswith('/m56120/standard/simulation/tour'), timeout=_delai(20000)) as rep:
        p.click('#st120-sim-envoyer')
    if not rep.value.ok:
        verifier(False, 'tour simulé refusé : %s' % rep.value.text()[:300])
    p.wait_for_function('(n) => document.querySelectorAll("#st120-sim-fil li").length > n', arg=avant + 1, timeout=_delai(15000))
    if attendu:
        _attendre_texte(p, '#st120-sim-fil li', attendu)


def _sans_defilement(p, lieu):
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal : %s' % lieu)


def p120st_standard(banc, s):
    sys.path.insert(0, str(ROOT))
    from agent import crm5636, standard56120 as S
    p = s.page
    sortie = Path(banc.sortie)
    calcul = S._calculer_creneaux
    S._calculer_creneaux = _creneaux_fictifs           # agenda du banc : créneaux libres fictifs (aucun agenda en ligne)
    p.on('dialog', lambda d: d.accept())               # confirmation de la suppression de l'audio par l'administrateur
    with banc.desk() as d:
        crm5636.schema(d)
        S.ensure_schema(d)
        crm5636.save(d, {'kind': 'personne', 'category': 'client', 'name': 'DURAND', 'first_name': 'Jeanne', 'phone': S.numero_fictif(31),
                         'email': 'jeanne.durand@example.test'})
        contact = d.db.execute("SELECT id FROM contacts5636 WHERE name='DURAND'").fetchone()['id']
    try:
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        # ------------------------------------------------------------------ 1. quatre rubriques, « Bientôt disponible »
        s.aller('/accueil-administratif')
        onglets = [t.strip() for t in p.locator('.st120-onglets a').all_inner_texts()]
        verifier(onglets == ['Appels', 'Messages', 'Appeler', 'Réglages'], 'rubriques du standard : %s' % onglets)
        verifier('Bientôt disponible' in p.locator('.st120-etat').inner_text(), '« Bientôt disponible » absent de l’état du standard')
        verifier(p.locator('.st120-onglets a[aria-current="page"]').inner_text().strip() == 'Appels', 'rubrique par défaut : Appels')
        _sans_defilement(p, 'Appels, 1920')
        s.capture(sortie / 'P120st-appels-1920.png')
        s.propre('P120st : rubriques du standard')

        # ------------------------------------------------------------------ 2. Réglages : carte du lot FO et réglages du standard
        s.aller('/accueil-administratif?vue=reglages')
        verifier(p.locator('#reglages-accueil #telephonie56120[data-contexte="accueil"]').count() == 1, 'carte « Accueil téléphonique » absente des Réglages')
        reg = p.locator('#st120-reglages')
        reg.locator('[data-st120-r="nom_cabinet"]').fill('DURAND')
        reg.locator('[data-st120-r="informations.adresse"]').fill('1 rue KERVILAC, Paris')
        verifier(reg.locator('[data-st120-r="conservation_jours"]').input_value() == '30', 'conservation par défaut : 30 jours')
        verifier(reg.locator('[data-st120-r="notification.sms_numero"]').get_attribute('type') == 'password', 'portable du SMS non masqué')
        _cliquer_et_recharger(p, p.locator('#st120-reglages-enregistrer'), 'reglages')
        _attendre_texte(p, '#st120-statut', 'Réglages du standard enregistrés.')
        with banc.desk() as d:
            r = S.reglages(d)
        verifier(r['nom_cabinet'] == 'DURAND' and r['informations']['adresse'] == '1 rue KERVILAC, Paris', 'réglages non relus : %s' % r)
        _sans_defilement(p, 'Réglages, 1920')
        s.propre('P120st : réglages du standard')

        # ------------------------------------------------------------------ 3. appel simulé (pont factice local)
        s.aller('/accueil-administratif?vue=appels')
        p.locator('#st120-simulateur summary').click()
        with p.expect_response(lambda r: r.url.endswith('/m56120/standard/simulation/demarrer'), timeout=_delai(20000)) as rep:
            p.click('#st120-sim-demarrer')
        if not rep.value.ok:
            verifier(False, 'appel simulé refusé : %s' % rep.value.text()[:300])
        _attendre_texte(p, '#st120-sim-fil li', 'assistante virtuelle')
        premier = p.locator('#st120-sim-fil li').first.inner_text()
        for morceau in ('assistante virtuelle du cabinet', 'assistant automatique', 'non une personne', 'cabinet DURAND', 'aucun conseil juridique'):
            verifier(morceau in premier, 'annonce de l’assistante : « %s » absent (%r)' % (morceau, premier[:300]))
        _sim_envoyer(p, 'Je voudrais un rendez-vous, c’est urgent', 'Je note que c’est urgent')
        _sim_envoyer(p, 'Paul MARTIN', 'numéro qui s’affiche')
        _sim_envoyer(p, 'oui', 'dossier')
        _sim_envoyer(p, 'C’est pour le dossier DOS-001', 'Je peux vous proposer un rendez-vous')
        _sim_envoyer(p, 'oui, ça me va', 'à confirmer')
        _sim_envoyer(p, 'oui', '[Signal : enregistrement du message]')
        fil = p.locator('#st120-sim-fil').inner_text()
        verifier('30 jours' in fil and 'tapez 1' in fil, 'annonce avant l’enregistrement incomplète')
        p.fill('#st120-sim-message', 'Rappelez-moi au sujet du dossier DOS-001, merci.')
        with p.expect_response(lambda r: r.url.endswith('/m56120/standard/simulation/tour'), timeout=_delai(20000)):
            p.click('#st120-sim-laisser')
        _attendre_texte(p, '#st120-sim-statut', 'Appel simulé terminé')
        _sans_defilement(p, 'simulateur, 1920')
        p.locator('#st120-simulateur').screenshot(path=str(sortie / 'P120st-simulateur-1920.png'))
        s.aller('/accueil-administratif?vue=appels')
        appel = p.locator('article.st120-appel').first
        texte = appel.inner_text()
        verifier('Urgent' in texte and 'Appel simulé' in texte and 'Paul MARTIN' in texte, 'fiche de l’appel incomplète : %r' % texte[:400])
        appel.locator('summary').first.click()
        verifier('Dossier probable : DOS-001' in appel.inner_text(), 'dossier probable non proposé')
        verifier('Rien n’est rattaché sans votre geste' in appel.inner_text(), 'mention « jamais rattaché sans geste » absente')
        verifier('simulé : rien envoyé' in appel.inner_text(), 'avocat prévenu (simulé) non indiqué')
        verifier(appel.locator('.st120-creneau[data-etat="a_confirmer"]').count() == 1, 'créneau « à confirmer » absent de la fiche')
        ident = appel.get_attribute('id')[len('appel-'):]
        with banc.desk() as d:
            a = d.db.execute('SELECT dossier, dossier_propose, tache FROM standard56120_appels WHERE id=?', (ident,)).fetchone()
            ev = d.db.execute("SELECT a.title FROM agenda5634 a JOIN standard56120_creneaux c ON c.evenement=a.id WHERE c.appel=?", (ident,)).fetchone()
        verifier(a['dossier'] == '' and a['dossier_propose'] == 'DOS-001', 'dossier rattaché sans geste')
        verifier(a['tache'] == '', 'appel simulé : aucune tâche ne doit être créée')
        verifier(ev and ev['title'].startswith('À confirmer'), 'événement « À confirmer » absent de l’agenda')
        _cliquer_et_recharger(p, appel.locator('button', has_text='Confirmer le rendez-vous'), 'creneau/confirmer')
        appel = p.locator('#appel-' + ident)
        appel.locator('summary').first.click()
        verifier(appel.locator('.st120-creneau[data-etat="confirme"]').count() == 1, 'créneau non confirmé')
        appel.locator('[data-st120-dossier]').select_option('DOS-001')
        _cliquer_et_recharger(p, appel.locator('button', has_text='Rattacher au dossier'), 'appel/rattacher')
        _attendre_texte(p, '#st120-statut', 'Appel rattaché au dossier DOS-001.')
        with banc.desk() as d:
            verifier(d.db.execute('SELECT dossier FROM standard56120_appels WHERE id=?', (ident,)).fetchone()[0] == 'DOS-001', 'rattachement non enregistré')
        s.propre('P120st : appel simulé, créneau confirmé, rattachement')

        # ------------------------------------------------------------------ 4. messages : écoute, conservation proposée
        s.aller('/accueil-administratif?vue=messages')
        msg = p.locator('article.st120-message').first
        verifier('Transcription simulée (pont factice)' in msg.inner_text() and 'Rappelez-moi au sujet du dossier DOS-001' in msg.inner_text(),
                 'transcription du message absente')
        source = msg.locator('audio').get_attribute('src')
        etat = p.evaluate("async (u) => { const r = await fetch(u, {credentials: 'same-origin'}); return [r.status, r.headers.get('content-type')]; }", source)
        verifier(etat == [200, 'audio/wav'], 'audio du message illisible : %s' % etat)
        verifier(p.locator('.st120-conservation-vide').count() == 1, 'conservation : rien ne doit être proposé avant l’échéance')
        mid = msg.get_attribute('id')[len('message-'):]
        with banc.desk() as d:
            vieux = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat(timespec='seconds')
            d.db.execute('UPDATE standard56120_messages SET cree=? WHERE id=?', (vieux, mid))
            d.db.commit()
            fichier = Path(d.c['state_dir']) / 'standard56120' / 'audio' / d.db.execute('SELECT audio_fichier FROM standard56120_messages WHERE id=?', (mid,)).fetchone()[0]
        s.aller('/accueil-administratif?vue=messages')
        verifier(p.locator('#st120-conservation [data-st120-echu]').count() == 1, 'audio arrivé à échéance non proposé à la suppression')
        verifier(fichier.is_file(), 'audio supprimé sans l’accord de l’administrateur')
        p.locator('#st120-conservation').screenshot(path=str(sortie / 'P120st-conservation-1920.png'))
        verifier(not p.locator('#st120-conservation [data-st120-echu]').is_checked(), 'proposition : aucune case cochée d’avance')
        p.locator('#st120-conservation [data-st120-echu]').check()
        _cliquer_et_recharger(p, p.locator('#st120-supprimer-audios'), 'conservation/supprimer')
        msg = p.locator('#message-' + mid)
        verifier('Audio supprimé le' in msg.inner_text() and 'Rappelez-moi au sujet du dossier DOS-001' in msg.inner_text(), 'transcription non gardée après suppression')
        verifier(not fichier.exists(), 'audio non supprimé après confirmation')
        s.propre('P120st : messages et conservation proposée')

        # ------------------------------------------------------------------ 5. appeler : appel confié à l'assistante
        s.aller('/accueil-administratif?vue=appeler')
        verifier('Bientôt disponible' in p.locator('.st120-appeler').inner_text(), 'appel depuis la ligne du cabinet : « Bientôt disponible » absent')
        p.select_option('#st120-pg-contact', contact)
        p.select_option('#st120-pg-objet', 'confirmer_rdv')
        p.fill('#st120-pg-texte', 'Le cabinet confirme votre rendez-vous de jeudi à 15 heures.')
        p.fill('#st120-pg-date', _jour_ouvre(1).isoformat())
        p.fill('#st120-pg-debut', '09:30')
        p.fill('#st120-pg-fin', '12:00')
        _cliquer_et_recharger(p, p.locator('#st120-pg-creer'), 'programme/creer')
        prog = p.locator('article.st120-programme').first
        verifier(prog.get_attribute('data-etat') == 'a_valider', 'appel programmé : « à valider » attendu')
        verifier(prog.locator('button', has_text='Lancer en simulation').count() == 0, 'lancement proposé avant la validation de l’avocat')
        _cliquer_et_recharger(p, prog.locator('button', has_text='Valider cet appel'), 'programme/valider')
        prog = p.locator('article.st120-programme').first
        verifier(prog.get_attribute('data-etat') == 'valide', 'appel non validé')
        prog.locator('[data-st120-reponse]').fill('Oui, je serai présente.')
        _cliquer_et_recharger(p, prog.locator('button', has_text='Lancer en simulation'), 'programme/lancer')
        prog = p.locator('article.st120-programme').first
        compte = prog.locator('.st120-compte-rendu').inner_text()
        for morceau in ('assistante virtuelle', 'assistant automatique', 'Le cabinet confirme votre rendez-vous', 'Oui, je serai présente.'):
            verifier(morceau in compte, 'compte rendu : « %s » absent' % morceau)
        _sans_defilement(p, 'Appeler, 1920')
        s.capture(sortie / 'P120st-appeler-1920.png')
        s.propre('P120st : appel confié à l’assistante')

        # ------------------------------------------------------------------ 6. IA en pause : message seul
        with banc.desk() as d:
            d.setting('missions567:pause', True)
        try:
            s.aller('/accueil-administratif?vue=appels')
            verifier('IA en pause' in p.locator('.st120-etat').inner_text(), 'état « IA en pause » absent')
            p.locator('#st120-simulateur summary').click()
            with p.expect_response(lambda r: r.url.endswith('/m56120/standard/simulation/demarrer'), timeout=_delai(20000)):
                p.click('#st120-sim-demarrer')
            _attendre_texte(p, '#st120-sim-fil li', '[Signal : enregistrement du message]')
            fil = p.locator('#st120-sim-fil').inner_text()
            verifier('répondeur automatique' in fil and 'Quel est l’objet' not in fil, 'IA en pause : conversation au lieu du message seul (%r)' % fil[:300])
            with p.expect_response(lambda r: r.url.endswith('/m56120/standard/simulation/tour'), timeout=_delai(20000)):
                p.click('[data-st120-touche="1"]')
            _attendre_texte(p, '#st120-sim-fil li', 'aucun message n’est enregistré')
        finally:
            with banc.desk() as d:
                d.setting('missions567:pause', False)
        s.propre('P120st : IA en pause')

        # ------------------------------------------------------------------ 7. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        for vue in ('appels', 'messages', 'appeler', 'reglages'):
            s.aller('/accueil-administratif?vue=' + vue)
            p.wait_for_timeout(_delai(300))
            _sans_defilement(p, '%s, 390 px' % vue)
            p.screenshot(path=str(sortie / ('P120st-%s-390.png' % vue)), full_page=False)
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('P120st : 390 px')
    finally:
        S._calculer_creneaux = calcul


PARCOURS = (('P120st', 'Standard du cabinet : quatre rubriques, appel simulé par le pont factice (annonce de l’assistante automatique, urgence, '
             'créneau « à confirmer » confirmé, message audio et transcription, rattachement par geste), conservation proposée puis confirmée, '
             'appel confié à l’assistante validé puis simulé, IA en pause (1920, 390 px)', p120st_standard),)
