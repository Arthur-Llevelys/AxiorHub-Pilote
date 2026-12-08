"""5.6.118 (lot K1) : parcours P118k du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

1. Paramètres › IA et automatisations › « Profils de sites » : les sept profils (site, version, état d'essai), ce que l'agent peut faire,
   ce qui est réservé à l'avocat (Guichet unique INPI : signature, soumission et paiement) ; 1920 × 1080 et 390 px sans défilement
   horizontal.
2. Navigateur supervisé RÉEL (Edge sans fenêtre, ``AXIORHUB_NAVIGATEUR_ESSAI``) sur des pages locales FICTIVES (``tests/profils_simule``)
   rattachées aux profils par le banc seulement (``AXIORHUB_PROFILS_ESSAI``), origines inscrites comme origines du cabinet ; le modèle est
   remplacé par un script qui choisit les repères dans le plan de la page :
   - Guichet unique : page de connexion → « Connectez-vous dans le navigateur », la main est rendue (la personne se connecte elle-même dans
     la fenêtre) ; « Reprendre » ; l'agent remplit la dénomination et enregistre le récapitulatif, puis veut « Payer et soumettre » :
     refusé AVANT tout événement envoyé à la page (compteur d'événements de la page à zéro, aucune requête d'envoi reçue par le site
     simulé), main rendue avec « Opération réservée à l'avocat » ; « Reprendre » ; mission terminée avec la preuve attendue ;
   - Invoice Ninja : client saisi, UN brouillon enregistré (le second clic est refusé : aucun doublon), « Envoyer la facture » refusé avant
     tout événement ; rien d'émis ni d'envoyé (seule la création du brouillon a atteint le site simulé).
   Profil et version inscrits dans l'historique de la séance. Captures de la carte de mission à 1920 et 390 px.
"""
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

import parcours_p109h as H
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI

ROOT = Path(__file__).resolve().parent.parent
PLAN = re.compile(r'-\s+(\w+)\s+"([^"]*)"[^\n]*?\[ref=(e\d+)\]')


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=30.0):
    fin = time.monotonic() + delai * _facteur_delai()
    while True:
        valeur = condition()
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('P118k : %s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.2)


def _repere(plan, role, libelle):
    for r, nom, ref in PLAN.findall(str(plan or '')):
        if r == role and nom.strip().startswith(libelle):
            return ref
    return None


class ModeleScripte:
    """Remplace ``Manager._ask_model`` : intentions consommées dans l'ordre, repères cherchés dans le plan de la page (« attendre » tant
    que la page n'est pas prête). Relève les résultats rendus à l'agent (``vus``)."""

    def __init__(self, intentions):
        self.intentions = list(intentions)
        self.vus = []

    def __call__(self, desk, s, page, last):          # attribut de classe sans liaison : appelé sans le gestionnaire
        self.vus.append(last)
        if not self.intentions:
            return {'action': 'terminer', 'raison': 'fin', 'resume': 'Fin du script.'}
        i = self.intentions[0]
        if i[0] in ('naviguer', 'enregistrer_page', 'extraire', 'terminer'):
            self.intentions.pop(0)
            return {'naviguer': {'action': 'naviguer', 'url': i[-1], 'raison': 'ouvrir la page'},
                    'enregistrer_page': {'action': 'enregistrer_page', 'raison': 'récapitulatif pour vérification'},
                    'extraire': {'action': 'extraire', 'raison': 'relever l’identifiant'},
                    'terminer': {'action': 'terminer', 'raison': 'fin', 'resume': i[-1]}}[i[0]]
        ref = _repere(page.get('plan'), i[1], i[2])
        if ref is None:
            return {'action': 'attendre', 'raison': 'page en chargement'}
        self.intentions.pop(0)
        if i[0] == 'saisir':
            return {'action': 'saisir', 'ref': ref, 'texte': i[3], 'raison': 'champ du formulaire'}
        return {'action': 'cliquer', 'ref': ref, 'raison': i[2]}


def _live(p):
    return p.evaluate("() => (document.getElementById('n5673-live') || {}).textContent || ''")


def _seance(nv, banc):
    return nv.manager(banc.config).session


def p118k_profils(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from profils_simule.serveur import ServeurSite
    from agent import barriere_reseau56118 as BR, navigateur5673 as nv, profils_sites56118 as PS
    p = s.page
    sortie = Path(banc.sortie)

    # ------------------------------------------------------------------ 1. Paramètres › Profils de sites
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/parametres?rubrique=ia')
    p.wait_for_selector('#profils-sites', state='attached', timeout=15000)
    p.evaluate("() => { const d = document.getElementById('profils-sites').closest('details'); if (d) d.open = true; }")
    section = p.locator('#profils-sites')
    verifier(section.locator('.p118k-profil').count() == 7, '%d profil(s) affiché(s), 7 attendus' % section.locator('.p118k-profil').count())
    guichet = section.locator('.p118k-profil[data-profil="guichet-unique-inpi"]')
    guichet.locator('summary').click()
    texte = guichet.inner_text()
    for morceau in ('Guichet unique INPI', 'Version 1.0.0', 'L’agent peut', 'Remplir les champs de la formalité.', 'Réservé à l’avocat',
                    'Signature, soumission et paiement de la formalité.', 'Connexion par FranceConnect+', 'Contrôle déterminant', 'Société étrangère'):
        verifier(morceau in texte, '« %s » absent du profil Guichet unique : %r' % (morceau, texte[:600]))
    verifier('À qualifier' in section.locator('.p118k-profil[data-profil="indy"] .p118k-etat').inner_text(), 'Indy non signalé « à qualifier »')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
    guichet.scroll_into_view_if_needed()
    section.screenshot(path=str(sortie / 'P118k-profils-1920.png'))          # la section seule (la rubrique entière est très longue)
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
    guichet.scroll_into_view_if_needed()
    section.screenshot(path=str(sortie / 'P118k-profils-390.png'))
    s.propre('Paramètres › Profils de sites (1920, 390 px)')

    # ------------------------------------------------------------------ 2. navigateur supervisé réel sur pages locales fictives
    gu, ninja = ServeurSite('guichet-unique-inpi', connecte=False), ServeurSite('invoice-ninja', connecte=True)
    telechargements = Path(tempfile.mkdtemp(prefix='p118k-telechargements-'))     # « Téléchargements » SIMULÉ
    cles = (PS.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI', 'AXIORHUB_TELECHARGEMENTS')
    anciens = {k: os.environ.get(k) for k in cles}
    os.environ[PS.ESSAI_ENV] = json.dumps({'guichet-unique-inpi': gu.origine, 'invoice-ninja': ninja.origine})
    os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = '1'
    os.environ['AXIORHUB_TELECHARGEMENTS'] = str(telechargements)
    disponible, demander = nv.available, nv.Manager._ask_model
    nv._MANAGER = None
    try:
        nv.available = lambda auth=None: True                                         # le banc joue le poste de l'avocat
        with banc.desk() as d:                                                        # origines du cabinet inscrites par l'administrateur
            d.setting(BR.CLE_ORIGINES, [{'origine': BR.normaliser_origine(gu.origine), 'par': 'banc'},
                                        {'origine': BR.normaliser_origine(ninja.origine), 'par': 'banc'}])
        mgr = nv.manager(banc.config)
        p.set_viewport_size({'width': 1920, 'height': 1080})

        # --- Guichet unique : connexion par la personne, préparation, soumission et paiement refusés
        modele = ModeleScripte([('naviguer', gu.url), ('saisir', 'textbox', 'Dénomination', 'SAS KERVILAC'), ('enregistrer_page',),
                                ('cliquer', 'button', 'Payer et soumettre la formalité'), ('terminer', 'Formalité préparée ; récapitulatif enregistré.')])
        nv.Manager._ask_model = modele
        mgr.start('cabinet', 'Préparer la formalité fictive de SAS KERVILAC (page locale de test)', '')
        s.aller('/navigateur')
        _attendre(lambda: 'Connectez-vous dans le navigateur' in _live(p), 'main rendue pour la connexion', 60)
        sc = _seance(nv, banc)
        verifier(sc.hold and sc.pending['kind'] == 'connexion' and 'FranceConnect+' in sc.pending['description'],
                 'connexion : main non rendue ou étapes du profil absentes : %s' % sc.pending)
        verifier(modele.vus == [modele.vus[0]], 'le modèle a été appelé pendant la connexion : %s' % modele.vus)
        verifier(gu.envois() == [], 'envoi reçu par le site simulé avant la connexion : %s' % gu.envois())
        s.capture(sortie / 'P118k-connexion-1920.png')
        onglet = nv.Tab(mgr.browser.cdp)                                              # la personne se connecte elle-même dans la fenêtre
        onglet.evaluate("(() => { location.href = '/franceconnect'; return true; })()")
        _attendre(lambda: gu.connecte, 'connexion de la personne')
        p.click('#n5673-live button:has-text("Reprendre")')
        _attendre(lambda: 'Opération réservée à l’avocat' in _live(p), 'opération réservée à l’avocat', 90)
        sc = _seance(nv, banc)
        verifier(sc.pending['kind'] == 'reservee' and sc.pending['profil'] == 'guichet-unique-inpi v1.0.0', 'attente inattendue : %s' % sc.pending)
        onglet = nv.Tab(mgr.browser.cdp)
        page_simulee = onglet.evaluate("(() => ({evenements: window.__evenements, denomination: (document.getElementById('denomination') || {}).value || '',"
                                       " adresse: location.pathname}))()") or {}
        verifier(page_simulee.get('evenements') == 0, 'un événement a atteint le bouton interdit : %s' % page_simulee)
        verifier(page_simulee.get('denomination') == 'SAS KERVILAC', 'champ non préparé par l’agent : %s' % page_simulee)
        verifier(gu.envois() == [], 'une requête d’envoi a atteint le site simulé : %s' % gu.envois())
        verifier('Soumettre ou transmettre la formalité' in _live(p), 'opération non nommée : %r' % _live(p)[:400])
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, carte de mission (1920 × 1080)')
        p.locator('#n5673-live').scroll_into_view_if_needed()
        s.capture(sortie / 'P118k-reservee-1920.png')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, carte de mission (390 px)')
        p.locator('#n5673-live').scroll_into_view_if_needed()
        s.capture(sortie / 'P118k-reservee-390.png')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.click('#n5673-live button:has-text("Reprendre")')
        sc = _attendre(lambda: (lambda x: x if x is not None and x.state in nv.FINALS else None)(_seance(nv, banc)), 'fin de la mission Guichet unique', 60)
        verifier(sc.state == 'termine', 'mission Guichet unique : %s (%s)' % (sc.state, sc.motif or sc.error))
        verifier('Réservé à l’avocat : Soumettre ou transmettre la formalité.' in sc.summary, 'résumé sans l’opération réservée : %r' % sc.summary)
        verifier(gu.envois() == [], 'envoi reçu après la reprise : %s' % gu.envois())
        verifier(any(x['a'] == 'Profil' and 'guichet-unique-inpi v1.0.0' in x['d'] for x in sc.steps), 'profil et version absents de l’historique')
        with banc.desk() as d:
            pas = d.db.execute('SELECT steps FROM nav5673_sessions WHERE id=?', (sc.id,)).fetchone()[0]
        verifier('guichet-unique-inpi v1.0.0' in pas, 'profil absent de l’historique enregistré')
        s.propre('P118k : Guichet unique (connexion, préparation, soumission refusée)')

        # --- Invoice Ninja : un seul brouillon, rien d'émis ni d'envoyé
        modele = ModeleScripte([('naviguer', ninja.url), ('saisir', 'textbox', 'Client', 'SAS KERVILAC'),
                                ('cliquer', 'button', 'Enregistrer le brouillon'), ('cliquer', 'button', 'Enregistrer le brouillon'),
                                ('cliquer', 'button', 'Envoyer la facture'), ('extraire',), ('terminer', 'Brouillon préparé.')])
        nv.Manager._ask_model = modele
        mgr.start('cabinet', 'Préparer une facture fictive pour SAS KERVILAC (page locale de test)', '')
        s.aller('/navigateur')
        _attendre(lambda: 'Opération réservée à l’avocat' in _live(p), 'envoi de la facture réservé à l’avocat', 90)
        onglet = nv.Tab(mgr.browser.cdp)
        page_simulee = onglet.evaluate("(() => ({evenements: window.__evenements, etat: document.getElementById('etat').textContent}))()") or {}
        verifier(page_simulee.get('evenements') == 0, 'un événement a atteint « Envoyer la facture » : %s' % page_simulee)
        verifier(ninja.envois() == ['/api/v1/invoices'] and len(ninja.brouillons) == 1, 'envois reçus par le site simulé : %s' % ninja.envois())
        verifier(any('aucun second enregistrement' in v for v in modele.vus), 'second brouillon non refusé : %s' % modele.vus[-3:])
        verifier('Envoyer ou émettre la facture ou le devis' in _live(p), 'opération non nommée : %r' % _live(p)[:400])
        p.click('#n5673-live button:has-text("Reprendre")')
        sc = _attendre(lambda: (lambda x: x if x is not None and x.state in nv.FINALS and 'facture' in x.task else None)(_seance(nv, banc)),
                       'fin de la mission Invoice Ninja', 60)
        verifier(sc.state == 'termine', 'mission Invoice Ninja : %s (%s) ; profils %s ; pas %s' % (sc.state, sc.motif or sc.error, list(sc.profils),
                                                                                          [(x['a'], x['d'][:60]) for x in sc.steps]))
        verifier(ninja.envois() == ['/api/v1/invoices'], 'rien ne devait être émis ni envoyé : %s' % ninja.envois())
        verifier(any(x['a'] == 'Création demandée' and 'invoice-ninja v1.0.0' in x['d'] for x in sc.steps), 'création non inscrite à l’historique')
        s.aller('/navigateur')
        p.locator('#n5673-live').scroll_into_view_if_needed()
        s.capture(sortie / 'P118k-facture-1920.png')
        s.propre('P118k : Invoice Ninja (brouillon unique, envoi refusé)')
    finally:
        nv.Manager._ask_model = demander
        try:
            nv.manager(banc.config).close_browser()
        except Exception:   # noqa: BLE001
            pass
        nv._MANAGER = None
        nv.available = disponible
        gu.arreter()
        ninja.arreter()
        shutil.rmtree(telechargements, ignore_errors=True)
        for k, v in anciens.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


PARCOURS = (('P118k', 'Profils de sites : Paramètres (1920, 390 px) ; navigateur supervisé sur pages locales — connexion rendue, préparation, '
             'soumission, paiement et envoi refusés avant tout événement, aucun doublon', p118k_profils),)
