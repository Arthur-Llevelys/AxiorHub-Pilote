"""5.6.118 (lot D, lot O) : parcours P118f du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Assistant de la page Missions : « Prépare un devis d'analyse de CGV à 800 € HT pour la SAS KERVILAC » →
1. carte « Devis en brouillon » : fiche structurée montrée AVANT toute écriture (Analyse de CGV, 800,00 € HT, TVA 160,00 €, TTC 960,00 € —
   montants calculés par AxiorHub) et UNE carte « Informations à compléter » (courriel destinataire « Indispensable pour cette étape »,
   SIREN replié « Facultatif ») ; aucun appel à Invoice Ninja à ce stade ;
2. réponses (courriel, SIREN) : contrôle « Numéro de TVA calculé depuis le SIREN » ; « Valider la fiche et préparer » ;
3. travail de fond exécuté par le banc : API Invoice Ninja SIMULÉE sur 127.0.0.1 (``tests/profils_simule/invoice_ninja_api.py``) — client
   cherché puis créé, devis créé EN BROUILLON et relu ; PDF du brouillon rouvert et contrôlé ; projet de courriel déposé dans « Brouillons »
   d'une messagerie IMAP SIMULÉE (``tests/faux_imap56106.py``) avec ce PDF en pièce jointe (empreinte identique) ; rien d'envoyé (SMTP
   interdit), aucune route d'envoi, de marquage ou de paiement appelée ;
4. carte « Résultat à valider » : « Devis D-2026-0001 », client, total TTC, lien d'ouverture, PDF rouvert, projet de courriel et pièce jointe,
   « Reste à vérifier », « Rien n'a été émis ni envoyé par AxiorHub ».
Captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
DEMANDE = 'Prépare un devis d’analyse de CGV à 800 € HT pour la SAS KERVILAC'
DESTINATAIRE = 'compta@kervilac.example.test'
SIREN = '123456782'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _carte(p):
    return p.locator('#ws-ai-current .mission567-card .f118-carte').first


def _messagerie(banc):
    """Messagerie IMAP SIMULÉE (APPEND pour les brouillons) branchée sur ``mailbox.connect`` ; réglages du banc complétés."""
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_imap56106 as fi
    from agent import mailbox as mbx
    from agent.common import private_json

    def append(self, boite, drapeaux, quand, brut):
        nom = self._nom(boite)
        if nom not in self.s.boites:
            return 'NO', [b'[TRYCREATE]']
        uid = self.s.ajouter(nom, brut, set(str(drapeaux or '').strip('()').split()))
        return 'OK', [('[APPENDUID %s %d] ok' % (self.s.boites[nom]['validite'], uid)).encode()]
    if not hasattr(fi.FauxIMAP, 'append'):
        fi.FauxIMAP.append = append
    serveur = fi.Serveur(separateur='/')
    secret = Path(banc.base) / 'donnees' / 'imap-p118f.secret'
    secret.write_text('mot-de-passe-fictif-du-banc', encoding='utf-8')
    os.chmod(secret, 0o600)
    banc._mail_p118f = dict(banc.config['mail'])
    banc.config['mail'].update({'enabled': True, 'username': 'cabinet', 'host': 'mail.example.test', 'password_file': str(secret), 'drafts': 'Drafts',
                                'from_address': 'cabinet@example.test', 'from_name': 'Cabinet Valbrune', 'own_addresses': ['cabinet@example.test']})
    private_json(banc.config_path, banc.config)
    banc._connect_p118f = mbx.connect
    mbx.connect = serveur.connexion
    return serveur


def _invoice_ninja(banc):
    from agent.common import private_json
    from profils_simule.invoice_ninja_api import JETON, ServeurInvoiceNinja
    ninja = ServeurInvoiceNinja()
    secret = Path(banc.base) / 'donnees' / 'invoice-ninja-p118f.jeton'
    secret.write_text(JETON, encoding='utf-8')
    os.chmod(secret, 0o600)
    banc.config['invoice_ninja'] = {'enabled': True, 'write_enabled': True, 'base_url': ninja.url, 'api_token_file': str(secret), 'company_id': 'banc',
                                    'timeout_seconds': 10}
    private_json(banc.config_path, banc.config)
    return ninja


def _restaurer(banc):
    from agent import mailbox as mbx
    from agent.common import private_json
    if getattr(banc, '_connect_p118f', None) is not None:
        mbx.connect = banc._connect_p118f
        banc._connect_p118f = None
    if getattr(banc, '_mail_p118f', None) is not None:
        banc.config['mail'] = banc._mail_p118f
        banc._mail_p118f = None
    banc.config.pop('invoice_ninja', None)
    private_json(banc.config_path, banc.config)


def _capture_390(p, chemin):
    """Capture à 390 px : le bloc du compte (placé sous le volet à cette largeur) est rendu invisible au lieu d'être masqué par-dessus la
    carte ; l'identifiant du compte n'apparaît donc jamais, et la carte reste entièrement lisible."""
    p.evaluate("() => document.querySelectorAll('.cx48-user, .ws-user, #cx48-ident, #cx48-pass').forEach(n => { n.style.visibility = 'hidden'; })")
    p.screenshot(path=str(chemin), full_page=True)


def _brouillons(serveur):
    from email import policy
    from email.parser import BytesParser
    return [BytesParser(policy=policy.default).parsebytes(v[1]) for v in serveur.boites['Drafts']['uids'].values()]


def p118f_devis(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    import smtplib
    p = s.page
    sortie = Path(banc.sortie)
    imap = _messagerie(banc)
    ninja = _invoice_ninja(banc)
    smtp = smtplib.SMTP, smtplib.SMTP_SSL

    def interdit(*_a, **_k):
        raise AssertionError('P118f : envoi SMTP tenté')
    smtplib.SMTP = smtplib.SMTP_SSL = interdit
    try:
        # ------------------------------------------------------------------ 1. demande → fiche et questions (aucune écriture)
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/missions')
        p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-dock:not([hidden])')
        p.fill('#ws-ai-question', DEMANDE)
        with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'demande refusée (HTTP %d)' % rep.value.status)
        p.wait_for_selector('#ws-ai-current .f118-carte .f118-questions', timeout=20000)
        carte = _carte(p)
        etat = p.locator('#ws-ai-current .mission567-card .mission567-state').first.inner_text()
        verifier('Informations à compléter' in etat, 'état de la carte inattendu : %r' % etat)
        texte = carte.inner_text()
        for morceau in ('Informations à compléter', 'Courriel destinataire', 'Indispensable pour cette étape', 'Total HT 800,00 €', 'TVA 160,00 €',
                        'Total TTC 960,00 €', '(calculés par AxiorHub)'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:900]))
        verifier(carte.locator('.f118-fiche input[name="lignes.0.libelle"]').input_value() == 'Analyse de CGV', 'libellé de la ligne non repris')
        verifier(carte.locator('.f118-fiche input[name="client.denomination"]').input_value() == 'SAS KERVILAC', 'client non repris')
        verifier(not ninja.requetes, 'Invoice Ninja appelé avant la validation de la fiche : %s' % ninja.requetes[:3])
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        carte.scroll_into_view_if_needed()
        s.capture(sortie / 'P118f-fiche-questions-1920.png')
        s.propre('Fiche structurée et carte des questions (1920 × 1080)')

        # ------------------------------------------------------------------ 2. réponses, contrôles, validation de la fiche
        questions = carte.locator('.f118-questions')
        questions.locator('input[name="client.courriel"]').fill(DESTINATAIRE)
        questions.locator('details.f118-repliees summary').click()
        questions.locator('input[name="client.siren"]').fill(SIREN)
        with p.expect_response(lambda r: r.url.endswith('/fiche') and r.request.method == 'POST') as rep:
            questions.locator('button[type="submit"]').click()
        verifier(rep.value.ok, 'réponses refusées (HTTP %d)' % rep.value.status)
        p.wait_for_selector('#ws-ai-current .f118-preparer button', timeout=10000)
        carte = _carte(p)
        verifier('Numéro de TVA calculé depuis le SIREN : FR11123456782' in carte.inner_text(), 'contrôle SIREN / TVA absent')
        with p.expect_response(lambda r: r.url.endswith('/preparer')) as rep:
            carte.locator('.f118-preparer button').click()
        verifier(rep.value.status == 202, 'validation de la fiche : HTTP %d' % rep.value.status)
        verifier(banc.travailler() >= 1, 'le travail « facture56118 » n’a pas été exécuté')

        # ------------------------------------------------------------------ 3. résultat à valider : brouillon, PDF, projet de courriel
        p.wait_for_selector('#ws-ai-current .f118-resultat .f118-courriel', timeout=30000)
        carte = _carte(p)
        texte = carte.inner_text()
        for morceau in ('Résultat à valider', 'Devis D-2026-0001', 'SAS KERVILAC', 'Total TTC 960,00 €', 'Brouillon retrouvé et relu dans l’outil.',
                        'PDF rouvert : total TTC et client retrouvés', 'Projet de courriel', DESTINATAIRE, 'Pièce jointe : Devis-D-2026-0001.pdf',
                        'Reste à vérifier', 'Rien n’a été émis ni envoyé par AxiorHub.', 'J’ai tout relu : valider l’ensemble'):
            verifier(morceau in texte, '« %s » absent du résultat : %r' % (morceau, texte[:1200]))
        verifier(carte.locator('a', has_text='Ouvrir (Invoice Ninja)').count() == 1, 'lien d’ouverture du brouillon absent')
        fid = carte.get_attribute('data-facture')
        with banc.desk() as d:
            res = json.loads(d.db.execute('SELECT resultat_json FROM factures56118 WHERE id=?', (fid,)).fetchone()[0])
        verifier([(e['id'], e['etat']) for e in res['etapes']] == [('brouillon', 'fait'), ('pdf', 'fait'), ('courriel', 'fait')], 'étapes : %s' % res['etapes'])
        brouillons = _brouillons(imap)
        verifier(len(brouillons) == 1, '%d projet(s) de courriel dans Brouillons (1 attendu)' % len(brouillons))
        pj = list(brouillons[0].iter_attachments())
        verifier(len(pj) == 1 and hashlib.sha256(pj[0].get_payload(decode=True)).hexdigest() == res['pdf']['sha256'],
                 'la pièce jointe du projet n’est pas le PDF contrôlé')
        verifier(str(brouillons[0]['To']) == DESTINATAIRE, 'destinataire du projet : %s' % brouillons[0]['To'])
        flags = next(iter(imap.boites['Drafts']['uids'].values()))[0]
        verifier('\\Draft' in flags, 'le projet n’est pas marqué « brouillon »')
        pdf = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); const b = new Uint8Array(await r.arrayBuffer()); '
                         'const h = await crypto.subtle.digest("SHA-256", b); return [r.status, String.fromCharCode(...b.slice(0, 5)), '
                         '[...new Uint8Array(h)].map(x => x.toString(16).padStart(2, "0")).join("")]; }',
                         banc.url + '/api440/m56118/factures/%s/pdf' % fid)
        verifier(pdf[0] == 200 and pdf[1] == '%PDF-' and pdf[2] == res['pdf']['sha256'], 'PDF servi différent du PDF contrôlé : %s' % pdf)
        verifier(ninja.interdites == [], 'route d’envoi, de marquage ou de paiement appelée : %s' % ninja.interdites)
        verifier(ninja.ecritures() == [('POST', '/api/v1/clients'), ('POST', '/api/v1/quotes')], 'écritures Invoice Ninja : %s' % ninja.ecritures())
        verifier(next(iter(ninja.objets['quotes'].values()))['status_id'] == '1', 'le devis n’est plus un brouillon')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, résultat (1920 × 1080)')
        carte.locator('.f118-resultat').scroll_into_view_if_needed()
        s.capture(sortie / 'P118f-resultat-1920.png')
        s.propre('Résultat à valider (1920 × 1080)')

        # ------------------------------------------------------------------ 4. même carte à 390 px
        p.set_viewport_size({'width': 390, 'height': 1800})          # 390 px de large ; hauteur accrue : la zone des cartes du volet reste lisible
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        deborde = p.evaluate('() => { const c = document.querySelector("#ws-ai-current .f118-carte"); return c ? c.scrollWidth - c.clientWidth : -1; }')
        verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
        _carte(p).locator('.f118-resultat').scroll_into_view_if_needed()
        bouton = _carte(p).locator('button', has_text='J’ai tout relu')
        bouton.scroll_into_view_if_needed()
        _carte(p).locator('.f118-resultat h4').scroll_into_view_if_needed()
        verifier(bouton.is_visible(), '« J’ai tout relu : valider l’ensemble » invisible à 390 px')
        _capture_390(p, sortie / 'P118f-resultat-390.png')
        fiche = _carte(p).locator('details.f118-fiche')
        fiche.locator('summary').click()
        p.wait_for_timeout(200)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, fiche ouverte (390 px)')
        fiche.locator('.f118-lignes').scroll_into_view_if_needed()
        _capture_390(p, sortie / 'P118f-fiche-390.png')
        s.propre('Carte du devis à 390 px')
    finally:
        smtplib.SMTP, smtplib.SMTP_SSL = smtp
        ninja.arreter()
        _restaurer(banc)


PARCOURS = (('P118f', 'Assistant : devis demandé librement → fiche, questions, brouillon Invoice Ninja simulé retrouvé, PDF rouvert, projet de courriel avec la '
             'pièce jointe (1920, 390 px)', p118f_devis),)
