"""5.6.120 (lot P) : parcours P120p du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Dossier fictif DOS-001 « DURAND c. MARTIN », avec un dominus litis inscrit à la fiche (Assurances KERVILAC, référence de sinistre fictive),
sans l'accord du client. Agendas simulés dans le processus du banc (une cible Nextcloud, une cible Google reliée ; écritures notées, Google en
panne à la première inscription) ; messagerie simulée (faux serveur IMAP de ``tests/fake_imap440``, aucune connexion, aucun envoi : SMTP
interdit pendant le parcours).

Volet de l'assistant (page Missions), dossier DOS-001, avis de renvoi fictif joint (PDF) :
1. instruction type tapée → l'aperçu annonce « Documents de procédure : dates et informations » et le plan (agendas, destinataires) avant
   l'envoi ; rien n'est écrit ;
2. envoi → UNE carte « Résultat à valider » : plan (document lu, Nextcloud et Google prêts, client et dominus litis « Accord du client à
   confirmer »), dates proposées avec leur passage source et leurs cases par agenda, brouillons affichés en entier ; aucune écriture ;
3. une date décochée pour Google, « Inscrire les dates cochées » → Nextcloud inscrit, Google en échec dit ; second clic → Google repris seul ;
4. « Déposer dans Brouillons » pour le client → brouillon déposé et relu dans le faux IMAP, rien d'envoyé ;
5. 390 px : la carte tient sans défilement horizontal. Aucune erreur JavaScript ni requête hors du banc.
Captures : P120p-plan-1920.png, P120p-carte-1920.png, P120p-inscrit-1920.png, P120p-depose-1920.png, P120p-carte-390.png.
"""
import json
import sys
from pathlib import Path
from unittest.mock import patch

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
DEMANDE = ('Analyse les documents de procédure ci-joints, note les dates dans mes agendas Nextcloud et Google Agenda, et rédige et affiche les '
           'mails d’information à envoyer à mes clients et au dominus litis.')
NC = {'id': 'nc-banc', 'owner': 'cabinet', 'label': 'Nextcloud · cabinet', 'provider': 'nextcloud',
      'config': {'url': 'https://cloud.example.test/remote.php/dav/calendars/cabinet/cabinet/'}, 'enabled': True}
GG = {'id': 'gg-banc', 'owner': 'cabinet', 'label': 'Google · principal', 'provider': 'google',
      'config': {'calendar_id': 'primary', 'external_approved': True}, 'enabled': True}
CARTE = '#ws-ai-current .mission567-card .p120-carte'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _texte_date(jours):
    """Date à venir écrite comme dans une pièce, calculée à partir du jour du cabinet (``tests/dates_relatives``)."""
    sys.path.insert(0, str(ROOT / 'tests'))
    from dates_relatives import jour, texte_date
    return texte_date(jour(jours))


def _avis_pdf():
    from agent import pieces56117 as P
    return P.pdf_texte([(True, 13.0, 'TRIBUNAL JUDICIAIRE DE VALBRUNE'), (False, 11.0, 'RG n° 24/01234 — DURAND c. MARTIN'), (False, 11.0, 'AVIS DE RENVOI'),
                        (False, 11.0, 'L’affaire est renvoyée à l’audience de plaidoirie du %s à 14 heures.' % _texte_date(95)),
                        (False, 11.0, 'Les avocats des parties sont invités à vérifier leurs coordonnées auprès du greffe et à signaler'),
                        (False, 11.0, 'sans délai toute modification de leur constitution ou de leur domiciliation professionnelle.'),
                        (False, 11.0, 'Le présent avis est adressé par voie électronique à chacun des avocats constitués.'),
                        (False, 11.0, 'Calendrier : la clôture de l’instruction est fixée au %s.' % _texte_date(65))])


class Agendas:
    """Écritures d'agenda simulées dans le processus du banc : notées ; Google en panne une fois."""

    def __init__(self):
        self.appels, self.panne_google = [], True

    def __call__(self, desk, owner, matter, ev, target, google=None):
        self.appels.append(target['id'])
        if target['provider'] == 'google' and self.panne_google:
            from agent.common import Stop
            raise Stop('http_503')
        return {'verified_at': 'banc', 'target': target['label'], 'provider': target['provider'], 'uid': ev['key'][:12]}


def _reponse_ok(rep, lieu):
    """Réponse attendue en succès ; le corps n'est lu qu'en cas d'échec (motif dans le message)."""
    if rep.ok:
        return
    try:
        corps = rep.text()[:300]
    except Exception:   # noqa: BLE001 — corps déjà sorti du cache du navigateur
        corps = ''
    verifier(False, '%s refusée (HTTP %d) : %s' % (lieu, rep.status, corps))


def _voir(p, selecteur=''):
    """Fait défiler jusqu'à l'élément de la carte, relu dans la page (le volet peut redessiner la carte entre deux lectures)."""
    p.evaluate('(s) => { const n = document.querySelector(s); if (n) n.scrollIntoView({block: "start"}); }', CARTE + selecteur)
    p.wait_for_timeout(300)


def _carte_texte(p):
    return p.evaluate('(s) => (document.querySelector(s) || {}).innerText || ""', CARTE)


def p120p_documents_de_procedure(banc, s):
    import smtplib
    sys.path.insert(0, str(ROOT / 'tests'))
    from fake_imap440 import FakeIMAP
    from agent import dossiers5697 as D, fiche5698 as F
    p = s.page
    sortie = Path(banc.sortie)
    delai = int(30000 * _facteur())
    agendas = Agendas()
    config_avant = banc.config_path.read_text(encoding='utf-8')
    secret = Path(banc.base) / 'imap-p120p.secret'
    secret.write_text('mot-de-passe-fictif', encoding='utf-8')
    secret.chmod(0o600)   # sous Linux, un secret lisible par d'autres est refusé (comme en production)
    cfg = json.loads(config_avant)
    cfg['mail'] = {**cfg['mail'], 'enabled': True, 'username': 'cabinet', 'password_file': str(secret)}
    smtp = smtplib.SMTP.connect, smtplib.SMTP.send_message

    def interdit(*_a, **_k):
        raise AssertionError('P120p : envoi SMTP tenté')
    FakeIMAP.reset()
    rustines = [patch('agent.calendar568.effective_targets', lambda desk, owner: [dict(NC), dict(GG)]),
                patch('agent.calendar568.targets', lambda desk, owner, private=False: [dict(NC), dict(GG)]),
                patch('agent.calendar568.deposit', agendas), patch('agent.mailbox.imaplib.IMAP4_SSL', FakeIMAP)]
    try:
        for r in rustines:
            r.start()
        smtplib.SMTP.connect = smtplib.SMTP.send_message = interdit
        banc.config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
        with banc.desk() as d:
            d.setting('calendar568:google:cabinet', {'connected': 'banc'})
            F.ensure_schema(d)
            if not d.db.execute("SELECT 1 FROM dossier_parties5697 WHERE dossier_id='DOS-001' AND role='dominus_litis'").fetchone():
                D._ajouter_partie(d, 'DOS-001', {'nom': 'Assurances KERVILAC', 'role': 'dominus_litis', 'courriel': 'sinistres@kervilac.example.test'})
                d.db.execute("UPDATE dossier_parties5697 SET reference_sinistre='SIN-2026-0042' WHERE dossier_id='DOS-001' AND role='dominus_litis'")
                d.db.commit()
        avis = sortie / 'P120p-avis-de-renvoi.pdf'
        avis.write_bytes(_avis_pdf())

        # ------------------------------------------------------------------ 1. instruction, pièce jointe, plan avant l'envoi
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/missions')
        p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-dock:not([hidden])')
        p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 3', timeout=delai)
        p.select_option('#ws-ai-matter', 'DOS-001')
        with p.expect_response(lambda r: '/assistant/attachment' in r.url, timeout=delai) as rep:
            p.locator('#ws-ai-file').set_input_files(str(avis))
        _reponse_ok(rep.value, 'pièce jointe')
        p.wait_for_function('() => /prêt/.test(document.querySelector("#ws-ai-status")?.textContent || "")', timeout=delai)
        with p.expect_response(lambda r: '/m567/mission/intent' in r.url, timeout=delai) as rep:
            p.fill('#ws-ai-question', DEMANDE)
        apercu = rep.value.json()
        verifier(apercu.get('label') == 'Documents de procédure : dates et informations', 'aperçu : %s' % str(apercu)[:400])
        p.wait_for_function('() => /Documents de procédure/.test(document.querySelector("#ws-ai-plan")?.textContent || "")', timeout=delai)
        plan = p.locator('#ws-ai-plan').inner_text()
        for morceau in ('Nextcloud (prêt)', 'Google Agenda (prêt)', 'dominus litis'):
            verifier(morceau in plan, '« %s » absent du plan affiché avant l’envoi : %r' % (morceau, plan[:600]))
        verifier(agendas.appels == [] and not FakeIMAP.log, 'écriture avant l’envoi : %s %s' % (agendas.appels, FakeIMAP.log))
        s.capture(sortie / 'P120p-plan-1920.png')
        s.propre('Instruction et plan avant l’envoi (1920 × 1080)')

        # ------------------------------------------------------------------ 2. carte unique « Résultat à valider »
        with p.expect_response(lambda r: '/m567/mission/create' in r.url, timeout=delai * 2) as rep:
            p.click('#ws-ai-send')
        _reponse_ok(rep.value, 'demande')
        cree = rep.value.json()
        verifier(cree.get('kind') == 'procedure56120' and cree.get('procedure120'), 'la demande n’a pas créé la carte des documents de procédure : %s' % str(cree)[:400])
        p.wait_for_selector(CARTE + ' .p120-dates', timeout=delai)
        verifier(p.locator('#ws-ai-current .p120-carte').count() == 1, 'plusieurs cartes « Résultat à valider »')
        texte = _carte_texte(p)
        for morceau in ('Ce qui sera fait', 'P120p-avis-de-renvoi.pdf', 'Résultat à valider',
                        'Dates proposées (2)', 'Audience de plaidoirie', 'Clôture de la procédure', 'Inscrire dans', 'Nextcloud · cabinet',
                        'Google · principal', 'Brouillons à relire (2)', 'Accord du client à confirmer', 'réf. SIN-2026-0042', 'Déposer dans Brouillons',
                        'Reste à vérifier', 'Rien n’est inscrit ni déposé avant votre geste'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1600]))
        verifier(p.locator(CARTE + ' blockquote.p120-passage').count() == 2, 'passage source absent d’une date')
        verifier(p.locator(CARTE + ' input[data-p120-cible]:checked').count() == 4, 'cases proposées : %d' % p.locator(CARTE + ' input[data-p120-cible]:checked').count())
        verifier(p.locator(CARTE + ' pre.p120-texte').count() == 2, 'brouillons non affichés en entier')
        verifier(agendas.appels == [] and not FakeIMAP.log, 'écriture avant le geste : %s %s' % (agendas.appels, FakeIMAP.log))
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, carte (1920 × 1080)')
        _voir(p)
        s.capture(sortie / 'P120p-carte-1920.png')
        s.propre('Carte unique « Résultat à valider » (1920 × 1080)')

        # ------------------------------------------------------------------ 3. cocher, inscrire ; Google en échec repris seul
        premiere = p.locator(CARTE + ' li.p120-date').first
        premiere.locator('input[data-p120-cible="gg-banc"]').uncheck()                    # la première date : Nextcloud seulement
        with p.expect_response(lambda r: '/m5632/dp/inscrire' in r.url, timeout=delai) as rep:
            p.locator(CARTE + ' button.p120-inscrire').click()
        _reponse_ok(rep.value, 'inscription')
        out = rep.value.json()
        verifier((out['inscrites'], out['echecs']) == (2, 1), 'inscription : %s inscrites, %s échecs' % (out['inscrites'], out['echecs']))
        verifier(sorted(agendas.appels) == ['gg-banc', 'nc-banc', 'nc-banc'], 'écritures : %s' % agendas.appels)
        p.wait_for_function('(s) => /en échec/.test((document.querySelector(s) || {}).innerText || "")', arg=CARTE, timeout=delai)
        verifier('inscrit et vérifié' in _carte_texte(p), 'inscription vérifiée non affichée')
        agendas.appels.clear()
        agendas.panne_google = False
        with p.expect_response(lambda r: '/m5632/dp/inscrire' in r.url, timeout=delai) as rep:
            p.locator(CARTE + ' button.p120-inscrire').click()
        _reponse_ok(rep.value, 'reprise')
        verifier(rep.value.json()['echecs'] == 0, 'reprise : %s échec(s)' % rep.value.json()['echecs'])
        verifier(agendas.appels == ['gg-banc'], 'la reprise a réécrit un agenda déjà inscrit : %s' % agendas.appels)
        p.wait_for_function('(s) => !/en échec/.test((document.querySelector(s) || {}).innerText || "")', arg=CARTE, timeout=delai)
        verifier(not FakeIMAP.log, 'l’inscription a touché la messagerie : %s' % FakeIMAP.log)
        _voir(p, ' .p120-dates')
        s.capture(sortie / 'P120p-inscrit-1920.png')
        s.propre('Dates cochées inscrites ; échec de Google repris seul (1920 × 1080)')

        # ------------------------------------------------------------------ 4. déposer un brouillon (faux IMAP), rien d'envoyé
        client = p.locator(CARTE + ' article.p120-brouillon[data-role="client"]')
        with p.expect_response(lambda r: '/m5632/dp/deposer' in r.url, timeout=delai) as rep:
            client.locator('button.p120-deposer').click()
        _reponse_ok(rep.value, 'dépôt')
        verifier(rep.value.json().get('depot') == 'imap_verified', 'dépôt : %s' % rep.value.json().get('depot'))
        verifier(len(FakeIMAP.folders['Drafts']) == 1 and not FakeIMAP.folders['Sent'], 'messagerie : %s brouillon(s), %s envoyé(s)' % (
            len(FakeIMAP.folders['Drafts']), len(FakeIMAP.folders['Sent'])))
        brut = next(iter(FakeIMAP.folders['Drafts'].values()))
        verifier('\\Draft' in brut['flags'] and b'To: durand@example.test' in brut['raw'], 'brouillon déposé non conforme')
        p.wait_for_function('(s) => /Déposé dans vos Brouillons et relu/.test((document.querySelector(s) || {}).innerText || "")', arg=CARTE, timeout=delai)
        verifier(p.locator(CARTE + ' article.p120-brouillon[data-role="dominus_litis"] button.p120-deposer').count() == 1,
                 'le brouillon du dominus litis a été déposé sans geste')
        _voir(p, ' .p120-brouillons')
        s.capture(sortie / 'P120p-depose-1920.png')
        s.propre('Brouillon du client déposé, rien d’envoyé (1920 × 1080)')

        # ------------------------------------------------------------------ 5. 390 px
        p.set_viewport_size({'width': 390, 'height': 1800})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        deborde = p.evaluate('(s) => { const c = document.querySelector(s); return c ? c.scrollWidth - c.clientWidth : -1; }', CARTE)
        verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
        _voir(p)
        s.capture(sortie / 'P120p-carte-390.png')
        s.propre('Carte à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        for r in rustines:
            try:
                r.stop()
            except RuntimeError:
                pass
        smtplib.SMTP.connect, smtplib.SMTP.send_message = smtp
        banc.config_path.write_text(config_avant, encoding='utf-8')


PARCOURS = (('P120p', 'Assistant : « Analyse les documents de procédure ci-joints… » → plan avant l’envoi → carte unique « Résultat à valider » → dates '
             'cochées par agenda (Google en échec repris seul) → brouillon déposé dans Brouillons (faux IMAP), rien d’envoyé (1920, 390 px)',
             p120p_documents_de_procedure),)
