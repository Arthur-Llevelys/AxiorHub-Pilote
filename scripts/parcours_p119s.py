"""5.6.119 (audit 5.6.118, R02) : parcours P119s du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Portée de la vérification des résultats de facturation. Devis demandé à l'assistant (comme P118f) jusqu'au « Résultat à valider », puis :
1. la carte distingue « Fichiers locaux vérifiés » (PDF contrôlé, présent et identique) et « État chez le prestataire » (brouillon Invoice
   Ninja SIMULÉ, projet de courriel dans « Brouillons » d'une messagerie IMAP SIMULÉE), avec le bouton « Vérifier chez le prestataire » ;
2. vérification : travail de fond exécuté par le banc → « Vérification distante complète », six points conformes ; aucune écriture
   Invoice Ninja ni aucun dépôt IMAP de plus ;
3. le devis est émis dans l'outil (simulé) → nouvelle vérification → « Écarts constatés chez le prestataire » (« n'est plus un brouillon ») ;
4. l'outil devient injoignable → « Vérification distante incomplète », l'autre portée reste relue ; rien n'est réémis ;
Captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from pathlib import Path
import sys

import parcours_p109h as H
import parcours_p118f as P118

ROOT = Path(__file__).resolve().parent.parent
DEMANDE = 'Prépare un devis d’analyse de CGV à 800 € HT pour la SAS KERVILAC'
DESTINATAIRE = 'compta@kervilac.example.test'
SIREN = '123456782'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _verifier_chez_le_prestataire(p, banc, etat_attendu):
    """Clic sur « Vérifier chez le prestataire », travail de fond exécuté par le banc, carte relue jusqu'à l'état attendu."""
    carte = P118._carte(p)
    bouton = carte.locator('button.f118-verifier')
    verifier(bouton.count() == 1, 'bouton « Vérifier chez le prestataire » absent')
    with p.expect_response(lambda r: r.url.endswith('/verifier') and r.request.method == 'POST') as rep:
        bouton.click()
    verifier(rep.value.status == 202, 'vérification demandée : HTTP %d' % rep.value.status)
    p.wait_for_selector('#ws-ai-current .f118-verif-distante[data-etat="en_cours"]', timeout=10000)
    verifier(banc.travailler() >= 1, 'le travail de vérification n’a pas été exécuté')
    p.wait_for_selector('#ws-ai-current .f118-verif-distante[data-etat="%s"]' % etat_attendu, timeout=20000)
    return P118._carte(p)


def p119s_verification(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    import smtplib
    p = s.page
    sortie = Path(banc.sortie)
    imap = P118._messagerie(banc)
    ninja = P118._invoice_ninja(banc)
    smtp = smtplib.SMTP, smtplib.SMTP_SSL

    def interdit(*_a, **_k):
        raise AssertionError('P119s : envoi SMTP tenté')
    smtplib.SMTP = smtplib.SMTP_SSL = interdit
    try:
        # ------------------------------------------------------------------ 0. devis jusqu'au résultat à valider (comme P118f)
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
        questions = P118._carte(p).locator('.f118-questions')
        questions.locator('input[name="client.courriel"]').fill(DESTINATAIRE)
        questions.locator('details.f118-repliees summary').click()
        questions.locator('input[name="client.siren"]').fill(SIREN)
        with p.expect_response(lambda r: r.url.endswith('/fiche') and r.request.method == 'POST') as rep:
            questions.locator('button[type="submit"]').click()
        verifier(rep.value.ok, 'réponses refusées (HTTP %d)' % rep.value.status)
        p.wait_for_selector('#ws-ai-current .f118-preparer button', timeout=10000)
        with p.expect_response(lambda r: r.url.endswith('/preparer')) as rep:
            P118._carte(p).locator('.f118-preparer button').click()
        verifier(rep.value.status == 202, 'validation de la fiche : HTTP %d' % rep.value.status)
        verifier(banc.travailler() >= 1, 'le travail « facture56118 » n’a pas été exécuté')
        p.wait_for_selector('#ws-ai-current .f118-resultat .f118-courriel', timeout=30000)

        # ------------------------------------------------------------------ 1. deux portées distinctes
        carte = P118._carte(p)
        locale, distante = carte.locator('.f118-locale'), carte.locator('.f118-distante')
        verifier(locale.count() == 1 and distante.count() == 1, 'les deux portées ne sont pas distinctes')
        texte_local, texte_distant = locale.inner_text(), distante.inner_text()
        for morceau in ('Fichiers locaux vérifiés', 'PDF rouvert : total TTC et client retrouvés',
                        'Fichiers locaux vérifiés : présents et identiques à ceux qui ont été contrôlés.'):
            verifier(morceau in texte_local, '« %s » absent des fichiers locaux : %r' % (morceau, texte_local[:600]))
        for morceau in ('État chez le prestataire', 'Devis D-2026-0001', 'Brouillon retrouvé et relu dans l’outil.', 'Projet de courriel', DESTINATAIRE,
                        'Relu à la préparation ; pas encore revérifié chez le prestataire depuis.', 'Vérifier chez le prestataire'):
            verifier(morceau in texte_distant, '« %s » absent de l’état chez le prestataire : %r' % (morceau, texte_distant[:800]))
        verifier(carte.locator('button', has_text='J’ai tout relu : valider l’ensemble').count() == 1, 'action principale absente')
        ecritures, depots = list(ninja.ecritures()), len(imap.boites['Drafts']['uids'])

        # ------------------------------------------------------------------ 2. vérification complète, lecture seule
        carte = _verifier_chez_le_prestataire(p, banc, 'complete')
        texte = carte.locator('.f118-distante').inner_text()
        for morceau in ('Vérification distante complète : tout est conforme chez le prestataire.', 'Toujours en brouillon dans l’outil', 'Même client dans l’outil',
                        'Même PDF rendu par l’outil', 'Projet de courriel : même destinataire', 'Projet de courriel : même pièce jointe', 'Relu le ',
                        'Aucun brouillon ni courriel n’est recréé ou renvoyé par cette vérification.'):
            verifier(morceau in texte, '« %s » absent après la vérification : %r' % (morceau, texte[:1200]))
        verifier(carte.locator('.f118-points li[data-etat="conforme"]').count() == 6, 'six points conformes attendus')
        verifier(ninja.ecritures() == ecritures, 'écriture Invoice Ninja pendant la vérification : %s' % ninja.ecritures())
        verifier(len(imap.boites['Drafts']['uids']) == depots, 'dépôt IMAP pendant la vérification')
        verifier(ninja.interdites == [], 'route d’envoi, de marquage ou de paiement appelée : %s' % ninja.interdites)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        carte.locator('.f118-distante').scroll_into_view_if_needed()
        s.capture(sortie / 'P119s-verification-complete-1920.png')
        s.propre('Vérification chez le prestataire complète (1920 × 1080)')

        # ------------------------------------------------------------------ 3. devis émis dans l'outil : écart nommé
        next(iter(ninja.objets['quotes'].values()))['status_id'] = '2'
        carte = _verifier_chez_le_prestataire(p, banc, 'ecarts')
        texte = carte.locator('.f118-distante').inner_text()
        for morceau in ('Écarts constatés chez le prestataire : relisez-les avant de valider.', 'L’objet n’est plus un brouillon dans l’outil : il a peut-être été émis.'):
            verifier(morceau in texte, '« %s » absent (écart) : %r' % (morceau, texte[:1200]))
        verifier(carte.locator('.f118-points li[data-etat="ecart"]').count() == 1, 'un seul écart attendu')

        # ------------------------------------------------------------------ 4. outil injoignable : vérification incomplète, aucune réémission
        ninja.arreter()
        carte = _verifier_chez_le_prestataire(p, banc, 'incomplete')
        texte = carte.locator('.f118-distante').inner_text()
        for morceau in ('Vérification distante incomplète', 'Non relu', 'L’outil de facturation n’a pas pu être consulté'):
            verifier(morceau in texte, '« %s » absent (incomplète) : %r' % (morceau, texte[:1200]))
        verifier(carte.locator('.f118-points li[data-etat="conforme"]').count() == 3, 'la messagerie (trois points) reste relue')
        verifier(ninja.ecritures() == ecritures, 'réémission vers Invoice Ninja : %s' % ninja.ecritures())
        verifier(len(imap.boites['Drafts']['uids']) == depots, 'projet de courriel redéposé')
        verifier(carte.locator('button', has_text='J’ai tout relu : valider l’ensemble').count() == 1, 'le résultat n’est plus à valider')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, vérification incomplète (1920 × 1080)')
        carte.locator('.f118-distante').scroll_into_view_if_needed()
        s.capture(sortie / 'P119s-verification-incomplete-1920.png')
        s.propre('Vérification distante incomplète (1920 × 1080)')

        # ------------------------------------------------------------------ 5. même carte à 390 px
        p.set_viewport_size({'width': 390, 'height': 1800})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        deborde = p.evaluate('() => { const c = document.querySelector("#ws-ai-current .f118-carte"); return c ? c.scrollWidth - c.clientWidth : -1; }')
        verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
        bouton = P118._carte(p).locator('button.f118-verifier')
        bouton.scroll_into_view_if_needed()
        verifier(bouton.is_visible(), '« Vérifier chez le prestataire » invisible à 390 px')
        P118._carte(p).locator('.f118-distante').scroll_into_view_if_needed()
        P118._capture_390(p, sortie / 'P119s-verification-390.png')
        s.propre('Portées de la vérification à 390 px')
    finally:
        smtplib.SMTP, smtplib.SMTP_SSL = smtp
        ninja.arreter()
        P118._restaurer(banc)


PARCOURS = (('P119s', 'Facturation : fichiers locaux vérifiés et état chez le prestataire ; « Vérifier chez le prestataire » complète, écart, puis '
             'incomplète sans réémission (Invoice Ninja et IMAP simulés ; 1920, 390 px)', p119s_verification),)


def main(argv=None):
    """Lancement seul, avant l'inscription dans ``PARCOURS`` du banc (même mécanisme que ``parcours_p109h.main``)."""
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p119s'))
    parser.add_argument('--navigateur', default='chromium')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    H.NAV = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(H.NAV)
    if not any(ident == PARCOURS[0][0] for ident, _, _ in H.NAV.PARCOURS):   # déjà inscrit par le banc après la réunion des lots
        H.NAV.PARCOURS = H.NAV.PARCOURS + PARCOURS
    return H.NAV.lancer(args.navigateur, args.sortie, (PARCOURS[0][0],), continuer=True)


if __name__ == '__main__':
    sys.exit(main())
