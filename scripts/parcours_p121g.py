"""5.6.121 (lot SG) : parcours P121g, P121h et P121e du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun
service réel : faux DocuSeal, faux horodateur RFC 3161 et faux site de l'acte d'avocat électronique sur 127.0.0.1).

- **P121g** : page « Signature électronique » du dossier DOS-001 : voies et raisons, niveau « signature électronique simple » pour DocuSeal,
  « Voir ce qui part » (destination, empreinte du PDF ; rien n'arrive au faux DocuSeal), « Continuer » ouvre la fenêtre commune avec
  DocuSeal choisi, signataire, récapitulatif, case relue, « Valider et envoyer » : modèle et envoi reçus par le faux DocuSeal (code à usage
  unique exigé) ; signature simulée ; « Actualiser le suivi » ; 1920 et 390 px sans défilement horizontal.
- **P121h** : horodatage réglé sur la page (faux horodateur, chaîne de l'autorité fictive), « Tester » ; « Constituer la preuve »,
  « Horodater » (jetons vérifiés), « Vérifier », « Exporter » (archive : notice, SHA256SUMS, jetons, chaîne) ; 1920 et 390 px.
- **P121e** : acte d'avocat électronique par le navigateur supervisé RÉEL (sans fenêtre, ``AXIORHUB_NAVIGATEUR_ESSAI``) sur le faux site :
  page de connexion → main rendue (rien saisi), la personne se connecte elle-même, « Reprendre », « Dérouler les étapes » : acte, objet,
  signataires, document importés ; le bouton d'envoi est SIGNALÉ, jamais actionné (aucun clic, aucune requête d'envoi reçue) ; « J'ai envoyé
  l'acte moi-même » : coffre de preuve « à compléter ».
"""
import io
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch
import zipfile

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
DOSSIER = 'Dossiers/DOS-001 - DURAND c. MARTIN'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _facteur():
    try:
        import parcours_delai
        return parcours_delai.facteur()
    except Exception:   # noqa: BLE001
        return 1.0


def _attendre(condition, quoi, delai=30.0):
    fin = time.monotonic() + delai * _facteur()
    while True:
        try:
            valeur = condition()
        except Exception:   # noqa: BLE001 — page en cours de rechargement
            valeur = None
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.25)


def _sans_defilement(p, lieu):
    verifier(p.evaluate(H.SANS_DEFILEMENT), '%s : défilement horizontal' % lieu)


def _pdf(banc, nom):
    sys.path.insert(0, str(ROOT / 'tests'))
    from test_v56117_signature import pdf_fictif
    chemin = Path(banc.cloud) / DOSSIER / nom
    if not chemin.exists():
        chemin.write_bytes(pdf_fictif(1))
    return '/' + DOSSIER + '/' + nom


def _acteur(banc):
    return banc.ident, 'administrateur'


def _docuseal(banc):
    """Faux DocuSeal sur 127.0.0.1 et fiche de connexion testée (comme après « Relier AxiorHub à cette instance »)."""
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_docuseal56121 import CLE, ServeurDocuSeal
    from agent import connexions5652 as cx
    srv = ServeurDocuSeal()
    with banc.desk() as d:
        vue = cx.save(d, *_acteur(banc), {'provider': 'docuseal', 'adresse': srv.adresse, 'jeton': CLE, 'cap_signature_send_approved': True})
        out = cx.test(d, *_acteur(banc), vue['id'])
    verifier(out.get('ok'), 'fiche DocuSeal non testée : %s' % out)
    return srv


def _rustines():
    from agent import signature_page56121 as P
    r = [patch.object(P, '_poste', lambda: False)]          # le banc joue le serveur installé par paquet
    for x in r:
        x.start()
    return r


def p121g_page_docuseal(banc, s):
    sortie = Path(banc.sortie)
    chemin = _pdf(banc, 'Convention d’honoraires.pdf')
    srv = _docuseal(banc)
    rustines = _rustines()
    try:
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/signature-electronique?dossier=DOS-001')
        page = p.locator('[data-sg121-page]')
        texte = page.inner_text()
        for morceau in ('Signature électronique', 'DocuSeal (serveur du cabinet)', 'Prestataire qualifié', 'Acte d’avocat électronique', 'Convention d’honoraires.pdf',
                        'Voir ce qui part', 'Coffres de preuve', 'Horodatage qualifié (RFC 3161)'):
            verifier(morceau in texte, '« %s » absent de la page : %r' % (morceau, texte[:800]))
        verifier(p.is_disabled('[data-sg121-continuer]'), '« Continuer » actif avant « Voir ce qui part »')
        p.check('input[name=voie][value=docuseal]')
        verifier(p.input_value('select[name=niveau]') == 'simple', 'niveau de DocuSeal différent de « simple »')
        verifier(p.locator('select[name=niveau] option').count() == 1, 'DocuSeal propose un autre niveau que « simple »')
        p.check('[data-sg121-fichier][data-nom="Convention d’honoraires.pdf"]')
        p.click('[data-sg121-apercu]')
        zone = p.locator('[data-sg121-apercu-zone]')
        _attendre(lambda: zone.is_visible() and 'SHA-256' in zone.inner_text(), 'aperçu de ce qui part')
        texte = zone.inner_text()
        for morceau in ('Ce qui part', '127.0.0.1', 'Signature électronique simple'.lower(), 'Ne part pas'):
            verifier(morceau.lower() in texte.lower(), '« %s » absent de l’aperçu : %r' % (morceau, texte))
        verifier(srv.faux.appels == [] or all(a[1] == '/api/templates' for a in srv.faux.appels), 'l’aperçu a joint DocuSeal : %s' % srv.faux.appels)
        verifier(not p.is_disabled('[data-sg121-continuer]'), '« Continuer » inactif après l’aperçu')
        _sans_defilement(p, 'aperçu (1920 × 1080)')
        s.capture(sortie / 'P121g-apercu-1920.png')
        s.propre('Page « Signature électronique » et aperçu (1920 × 1080)')
        p.check('input[name=voie][value=docuseal]')                     # changer la sélection annule l'aperçu
        p.click('[data-sg121-fichier][data-nom="Convention d’honoraires.pdf"]')
        verifier(p.is_disabled('[data-sg121-continuer]'), 'aperçu non annulé après un changement de document')
        p.check('[data-sg121-fichier][data-nom="Convention d’honoraires.pdf"]')
        p.click('[data-sg121-apercu]')
        _attendre(lambda: not p.is_disabled('[data-sg121-continuer]'), 'aperçu revu')
        p.click('[data-sg121-continuer]')
        dialogue = p.locator('dialog.v117s-dialogue')
        _attendre(lambda: dialogue.is_visible() and p.locator('#v117s-prestataire').count() and p.input_value('#v117s-prestataire') == 'docuseal',
                  'fenêtre de signature avec DocuSeal choisi')
        dialogue.locator('label:has-text("Prénom") input').last.fill('Paul')
        dialogue.locator('label:has-text("Nom") input').last.fill('MARTIN')
        dialogue.locator('label:has-text("Adresse électronique") input').last.fill('paul.martin@example.test')
        dialogue.locator('button:has-text("Ajouter ce signataire")').click()
        dialogue.locator('button:has-text("Préparer le récapitulatif")').click()
        _attendre(lambda: dialogue.locator('button:has-text("Valider et envoyer")').count(), 'récapitulatif')
        verifier('signature électronique simple' in dialogue.inner_text(), 'niveau absent du récapitulatif')
        verifier(not [a for a in srv.faux.appels if a[1] == '/api/templates/pdf'], 'un modèle est parti avant la validation')
        dialogue.locator('label.v117s-accord input').check()
        dialogue.locator('button:has-text("Valider et envoyer")').click()
        _attendre(lambda: [a for a in srv.faux.appels if a[1] == '/api/submissions'], 'envoi reçu par le faux DocuSeal')
        envoi = json.loads(next(a for a in srv.faux.appels if a[1] == '/api/submissions')[2])
        verifier(all(x.get('require_email_2fa') for x in envoi['submitters']), 'code à usage unique non exigé : %s' % envoi)
        _attendre(lambda: 'Demande transmise' in dialogue.inner_text(), 'confirmation de la transmission')
        dialogue.locator('button:has-text("Fermer")').last.click()
        sid = next(iter(srv.faux.soumissions))
        srv.faux.completer(sid)
        s.aller('/signature-electronique?dossier=DOS-001')
        H._nav().envoyer(p, '/m56121/signature/actualiser', lambda: p.click('[data-sg121-action="actualiser"]'), 'Actualiser le suivi')
        _attendre(lambda: 'Signé' in p.locator('.sg121-suivi').inner_text(), 'signature terminée affichée')
        verifier(p.locator('[data-sg121-action="preuve/constituer"]').count() == 1, '« Constituer la preuve » absent')
        _sans_defilement(p, 'suivi (1920 × 1080)')
        s.capture(sortie / 'P121g-suivi-1920.png')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        _sans_defilement(p, 'page (390 px)')
        s.capture(sortie / 'P121g-page-390.png')
        s.propre('Envoi DocuSeal simulé et suivi (1920, 390 px)')
    finally:
        for r in rustines:
            r.stop()
        srv.arreter()


def _demande_signee(banc):
    """Une demande DocuSeal terminée (préparée, validée, signée sur le faux DocuSeal, rangée), faite côté serveur."""
    from agent import signature56117 as S
    srv = _docuseal(banc)
    chemin = _pdf(banc, 'Lettre de mission.pdf')
    with banc.desk() as d:
        recap = S.preparer(d, None, _acteur(banc), {'cle': 'parcours-p121h-0001', 'dossier': 'DOS-001', 'fichiers': [{'source': 'nextcloud', 'chemin': chemin}],
                                                    'prestataire': 'docuseal', 'parcours': 'autres', 'titre': 'Lettre de mission KERVILAC',
                                                    'signataires': [{'prenom': 'Anne', 'nom': 'DURAND', 'courriel': 'anne.durand@example.test'}]})
        S.valider(d, None, _acteur(banc), {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        srv.faux.completer(next(iter(srv.faux.soumissions)))
        S.actualiser(d, _acteur(banc), {'demande': recap['demande']})
    return srv, recap['demande']


def p121h_horodatage_coffre(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_horodateur56121 import ServeurHorodatage
    sortie = Path(banc.sortie)
    tsa = ServeurHorodatage()
    srv, demande = _demande_signee(banc)
    rustines = _rustines()
    try:
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/signature-electronique?dossier=DOS-001')
        bloc = p.locator('#sg121-horodatage')
        ouvrir = "() => document.querySelectorAll('#sg121-horodatage details').forEach(d => { d.open = true; })"
        p.evaluate(ouvrir)
        form = bloc.locator('form[data-api="m56121/signature/horodatage/regler"]')
        form.locator('input[name=url]').fill(tsa.url)
        form.locator('input[name=nom]').fill('Horodateur fictif ZORVAL')
        form.locator('input[name=qualifie]').check()
        form.locator('textarea[name=chaine]').fill(tsa.autorite.racine_pem())
        H._nav().envoyer(p, '/m56121/signature/horodatage/regler', lambda: form.locator('button[type=submit]').click(), 'Régler l’horodatage')
        verifier('Réglé : Horodateur fictif ZORVAL' in p.locator('#sg121-horodatage').inner_text(), 'horodatage non réglé')
        p.evaluate(ouvrir)
        test = p.locator('form[data-api="m56121/signature/horodatage/tester"]')
        test.locator('button[type=submit]').click()
        _attendre(lambda: 'Jeton vérifié' in (test.locator('.m5-status').inner_text() or '') or 'Jeton vérifié' in p.inner_text('body'), 'test de l’horodatage')
        avant = len(tsa.autorite.recues)
        H._nav().envoyer(p, '/m56121/signature/preuve/constituer', lambda: p.click('[data-sg121-action="preuve/constituer"]'), 'Constituer la preuve')
        coffre = p.locator('.sg121-coffre').first
        texte = coffre.inner_text()
        for morceau in ('Document signé', 'Journal des identifications', 'Non horodaté', 'signature électronique simple'):
            verifier(morceau in texte, '« %s » absent du coffre : %r' % (morceau, texte[:800]))
        H._nav().envoyer(p, '/m56121/signature/preuve/horodater', lambda: coffre.locator('[data-sg121-action="preuve/horodater"]').click(), 'Horodater')
        coffre = p.locator('.sg121-coffre').first
        texte = coffre.inner_text()
        verifier('Jeton vérifié' in texte and 'manifeste-1.json' in texte, 'jetons non vérifiés : %r' % texte[:1200])
        verifier(len(tsa.autorite.recues) - avant == 2, 'nombre de jetons demandés : %d' % (len(tsa.autorite.recues) - avant))
        coffre.locator('[data-sg121-action="preuve/verifier"]').click()
        _attendre(lambda: 'Coffre intact' in coffre.locator('.sg121-sortie').inner_text(), 'vérification du coffre')
        with p.expect_download() as tele:
            coffre.locator('a:has-text("Exporter")').click()
        z = zipfile.ZipFile(io.BytesIO(Path(tele.value.path()).read_bytes()))
        noms = set(z.namelist())
        for n in ('NOTICE-VERIFICATION.txt', 'SHA256SUMS', 'chaine-horodateur.pem', 'manifeste-1.json', 'manifeste-1.json.tsr', 'journal-identifications.json'):
            verifier(n in noms, '%s absent de l’archive : %s' % (n, sorted(noms)))
        _sans_defilement(p, 'coffre (1920 × 1080)')
        coffre.screenshot(path=str(sortie / 'P121h-coffre-1920.png'))
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        _sans_defilement(p, 'coffre (390 px)')
        p.locator('.sg121-coffre').first.screenshot(path=str(sortie / 'P121h-coffre-390.png'))
        s.propre('Horodatage et coffre de preuve (1920, 390 px)')
    finally:
        for r in rustines:
            r.stop()
        srv.arreter()
        tsa.arreter()


def p121e_acte_electronique(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_eacte56121 import ServeurEacte
    from agent import barriere_reseau56118 as BR, eacte56121 as EA, navigateur5673 as nv
    sortie = Path(banc.sortie)
    site = ServeurEacte()
    chemin = _pdf(banc, 'Acte sous signature d’avocat.pdf')
    cles = (EA.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI')
    anciens = {k: os.environ.get(k) for k in cles}
    os.environ[EA.ESSAI_ENV] = site.url
    os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = '1'
    disponible = nv.available
    nv._MANAGER = None
    rustines = _rustines()
    try:
        nv.available = lambda auth=None: True                                       # le banc joue le poste de l'avocat
        with banc.desk() as d:
            d.setting(BR.CLE_ORIGINES, [{'origine': BR.normaliser_origine(site.origine), 'par': 'banc'}])
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/signature-electronique?dossier=DOS-001')
        p.check('input[name=voie][value=eacte]')
        p.check('[data-sg121-fichier][data-nom="Acte sous signature d’avocat.pdf"]')
        p.fill('.sg121-eacte-saisie input[name=objet]', 'Acte KERVILAC (essai)')
        ligne = p.locator('.sg121-signataire').first
        for champ, valeur in (('prenom', 'Paul'), ('nom', 'MARTIN'), ('courriel', 'paul.martin@example.test')):
            ligne.locator('[data-champ=%s]' % champ).fill(valeur)
        p.click('[data-sg121-apercu]')
        _attendre(lambda: not p.is_disabled('[data-sg121-continuer]'), 'aperçu de l’acte')
        verifier('127.0.0.1' in p.locator('[data-sg121-apercu-zone]').inner_text(), 'plateforme absente de l’aperçu')
        H._nav().envoyer(p, '/m56121/signature/eacte/preparer', lambda: p.click('[data-sg121-continuer]'), 'Préparer l’acte')
        acte = p.locator('.sg121-eacte').first
        verifier('à qualifier sur la vraie plateforme' in acte.inner_text(), 'profil non signalé « à qualifier »')
        acte.locator('[data-sg121-eacte="etape"]').click()                        # ouvrir la plateforme
        _attendre(lambda: 'Fait' in acte.locator('.sg121-etapes li').first.inner_text(), 'plateforme ouverte', 60)
        acte.locator('[data-sg121-eacte="etape"]').click()                        # session : page de connexion → main rendue
        try:
            _attendre(lambda: 'connectez-vous vous-même' in acte.inner_text().lower(), 'connexion demandée à la personne', 60)
        except H._nav().Echec:
            raise H._nav().Echec('connexion non demandée ; acte : %r' % acte.inner_text()[:800]) from None
        mgr = nv.manager(banc.config)
        onglet = nv.Tab(mgr.browser.cdp)
        valeurs = onglet.evaluate("(() => Array.from(document.querySelectorAll('input')).map(i => i.value).join(''))()")
        verifier(valeurs == '', 'un champ de connexion a été rempli : %r' % valeurs)
        onglet.evaluate("(() => { location.href = '/connexion'; return true; })()")    # la personne se connecte elle-même
        _attendre(lambda: site.connecte, 'connexion de la personne')
        s.aller('/signature-electronique?dossier=DOS-001')
        acte = p.locator('.sg121-eacte').first
        H._nav().envoyer(p, '/m56121/signature/eacte/reprendre', lambda: acte.locator('[data-sg121-eacte="reprendre"]').click(), 'Reprendre')
        acte = p.locator('.sg121-eacte').first
        acte.locator('[data-sg121-eacte="tout"]').click()
        _attendre(lambda: p.locator('.sg121-eacte[data-etat="pret_a_envoyer"]').count(), 'acte prêt à envoyer', 120)
        onglet = nv.Tab(mgr.browser.cdp)
        etat = onglet.evaluate("(() => ({acte: window.__acte, clics: window.__clics_envoi, signal: !!document.querySelector('[data-axh-proposition]')}))()") or {}
        verifier(etat.get('acte', {}).get('objet') == 'Acte KERVILAC (essai)', 'objet non renseigné : %s' % etat)
        verifier([x['nom'] for x in etat['acte']['signataires']] == ['MARTIN'], 'signataire non créé : %s' % etat)
        verifier(len(etat['acte']['documents']) == 1 and etat['acte']['documents'][0]['taille'] > 0, 'document non importé : %s' % etat)
        verifier(etat.get('clics') == 0 and site.envois == [], 'le bouton d’envoi a été actionné : %s / %s' % (etat, site.envois))
        verifier(etat.get('signal'), 'envoi non proposé dans la page')
        _sans_defilement(p, 'e-acte (1920 × 1080)')
        s.capture(sortie / 'P121e-acte-1920.png')
        acte = p.locator('.sg121-eacte').first
        H._nav().envoyer(p, '/m56121/signature/eacte/envoye', lambda: acte.locator('[data-sg121-eacte="envoye"]').click(), 'J’ai envoyé l’acte moi-même')
        verifier('À compléter (accusé attendu)' in p.locator('.sg121-coffre').first.inner_text(), 'coffre de l’e-acte absent')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        _sans_defilement(p, 'e-acte (390 px)')
        s.capture(sortie / 'P121e-acte-390.png')
        s.propre('Acte d’avocat électronique supervisé (1920, 390 px)')
    finally:
        for r in rustines:
            r.stop()
        try:
            nv.manager(banc.config).close_browser()
        except Exception:   # noqa: BLE001
            pass
        nv._MANAGER = None
        nv.available = disponible
        site.arreter()
        for k, v in anciens.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


PARCOURS = (('P121g', 'Signature électronique : page du dossier, voie DocuSeal (signature simple), « Voir ce qui part », envoi simulé validé dans la '
                      'fenêtre commune, code à usage unique exigé, suivi (1920, 390 px)', p121g_page_docuseal),
            ('P121h', 'Horodatage RFC 3161 réglé et testé (faux horodateur), coffre de preuve constitué, horodaté, vérifié, exporté avec sa notice '
                      '(1920, 390 px)', p121h_horodatage_coffre),
            ('P121e', 'Acte d’avocat électronique : navigateur supervisé sur un faux site — connexion laissée à la personne, signataires et document '
                      'importés, envoi seulement proposé (jamais cliqué), coffre « à compléter » (1920, 390 px)', p121e_acte_electronique))
