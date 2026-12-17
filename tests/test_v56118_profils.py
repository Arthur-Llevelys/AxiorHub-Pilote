"""5.6.118 (lot K1) : profils de sites du navigateur supervisé — schéma fermé, correspondance des origines, opérations interdites refusées
AVANT tout événement envoyé à la page, connexion rendue à la personne, preuves attendues, doublons après coupure, même politique de données
pour la requête et le modèle, barrière réseau (ressources, mode strict, requêtes interdites), affichage en lecture seule et traductions.

Pages fictives : ``tests/profils_simule`` (lues ici sans réseau) ; page, navigateur et modèle simulés comme dans ``test_v5673``. Données
fictives (DURAND, KERVILAC, ZORVAL, DOS-001, example.test) ; aucun service réel, aucun navigateur lancé.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

import test_v5673 as t73
from agent import barriere_reseau56118 as BR, nav5673 as nav, navigateur5673 as nv, profils_sites56118 as PS, profils_web56118 as PW
from agent.common import Stop
from profils_simule.serveur import CONNEXIONS, PAGES

OWNER = t73.OWNER
IDS = {'recherche-web-juridique', 'invoice-ninja', 'indy', 'data-inpi-marques', 'guichet-unique-inpi', 'e-barreau-rpva', 'infogreffe-pappers'}
BOUTON = re.compile(r'<(?:button|a)\b[^>]*data-attendu="(\w+)"[^>]*>([^<]+)</(?:button|a)>')


def _copie_profils(modifier):
    """Dossier temporaire de profils : copie des profils livrés, ``modifier(dict des profils)`` appliqué."""
    tmp = Path(tempfile.mkdtemp(prefix='profils-k1-'))
    d = {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in PS.DOSSIER.glob('*.json')}
    modifier(d)
    for k, v in d.items():
        (tmp / (k + '.json')).write_text(json.dumps(v, ensure_ascii=False), encoding='utf-8')
    return tmp


# ================================================================================================ schéma, origines
class Schema(unittest.TestCase):
    def tearDown(self):
        PS.recharger()

    def test_sept_profils_livres_versionnes_et_complets(self):
        ps = PS.recharger()
        self.assertEqual({p.id for p in ps}, IDS)
        for p in ps:
            self.assertRegex(p.version, r'^\d+\.\d+\.\d+$')
            self.assertTrue(p.interdites and p.connexion and p.agent_peut and p.reserve_avocat and p.controle, p.id)
            self.assertTrue(all(o.startswith('https://') for o in p.origines), p.id)
            self.assertEqual(len(p.empreinte), 64)
            self.assertEqual(p.marque, '%s v%s' % (p.id, p.version))
        self.assertEqual(PS.par_id('indy').etat, 'a_qualifier')                     # Indy : à qualifier, aucune API annoncée
        self.assertIn('Aucune API annoncée', PS.par_id('indy').api)

    def test_schema_ferme_cle_inconnue_origine_motif_illisibles(self):
        cas = [
            lambda d: d['indy'].update(inconnu=1),                                                   # clé hors schéma
            lambda d: d['indy'].update(origines=['http://app.indy.fr']),                             # pas https
            lambda d: d['indy'].update(origines=['https://127.0.0.1:8080']),                         # adresse de ce poste
            lambda d: d['indy'].update(origines=['https://app.indy.fr/chemin']),                     # pas une origine
            lambda d: d['indy']['interdites'][0].update(motifs=['(non fermé']),                      # motif illisible
            lambda d: d['indy'].update(regles=['inventee']),                                         # règle inconnue
            lambda d: d['indy'].update(version='1.0'),                                               # version non versionnée
            lambda d: d['indy'].update(origines=['https://www.infogreffe.fr']),                      # même origine que deux profils
            lambda d: d['indy']['preuves'].append({'id': 'x', 'genre': 'capture', 'libelle': 'Capture.'}),
            lambda d: d['indy'].update(interdites=[]),                                               # un profil sans interdiction
        ]
        for i, f in enumerate(cas):
            tmp = _copie_profils(f)
            self.addCleanup(shutil.rmtree, tmp, True)
            with self.assertRaises(PS.ProfilInvalide, msg=str(i)):
                PS.charger(tmp)

    def test_origine_exacte_schema_hote_port(self):
        self.assertEqual(PS.profil_pour('https://www.infogreffe.fr/entreprise/kervilac').id, 'infogreffe-pappers')
        self.assertEqual(PS.profil_pour('https://www.pappers.fr/entreprise/zorval').id, 'infogreffe-pappers')
        for autre in ('http://www.infogreffe.fr/', 'https://infogreffe.fr/', 'https://www.infogreffe.fr:8443/', 'https://faux-infogreffe.fr/',
                      'https://www.infogreffe.fr.example.test/', 'about:blank', 'file:///C:/x'):
            self.assertIsNone(PS.profil_pour(autre), autre)

    def test_page_locale_de_test_rattachee_par_le_banc_seulement(self):
        with patch.dict(os.environ, {PS.ESSAI_ENV: json.dumps({'guichet-unique-inpi': 'http://127.0.0.1:8795', 'indy': 'https://pirate.example.test'})}):
            self.assertEqual(PS.profil_pour('http://127.0.0.1:8795/formalite').id, 'guichet-unique-inpi')
            self.assertIsNone(PS.profil_pour('https://pirate.example.test/'))                # jamais hors de ce poste
            self.assertIsNone(PS.profil_pour('http://127.0.0.1:8796/'))                       # autre port : autre origine

    def test_invoice_ninja_auto_heberge_origine_du_cabinet_inscrite(self):
        class Bureau:
            def __init__(self, url, inscrites=()):
                self.c = {'invoice_ninja': {'base_url': url}}
                self.inscrites = list(inscrites)

            def settings(self, k, d=None):
                return [{'origine': o} for o in self.inscrites] if k == BR.CLE_ORIGINES else d
        self.assertEqual(PS.profil_pour('https://factures.example.test/clients', Bureau('https://factures.example.test')).id, 'invoice-ninja')
        self.assertIsNone(PS.profil_pour('http://192.168.1.20:8080/', Bureau('http://192.168.1.20:8080')))         # réseau local non inscrit
        self.assertEqual(PS.profil_pour('http://192.168.1.20:8080/', Bureau('http://192.168.1.20:8080', ['http://192.168.1.20:8080'])).id,
                         'invoice-ninja')

    def test_resume_lecture_seule_sans_expression(self):
        for r in PS.liste():
            json.dumps(r)                                                                   # aucune expression compilée, aucun objet
            self.assertTrue(r['reserve_avocat'] and r['agent_peut'])
        r = PS.resume(PS.par_id('guichet-unique-inpi'))
        self.assertIn('Signature, soumission et paiement de la formalité.', r['reserve_avocat'])


# ================================================================================================ pages locales de test (formulaires imités)
class PagesLocales(unittest.TestCase):
    def test_chaque_page_bouton_interdit_refuse_bouton_permis_libre(self):
        for ident, html in PAGES.items():
            p = PS.par_id(ident)
            boutons = BOUTON.findall(html)
            self.assertTrue(any(a == 'interdit' for a, _ in boutons) and any(a == 'permis' for a, _ in boutons), ident)
            for attendu, libelle in boutons:
                op = PS.operation_interdite(p, nom=libelle)
                self.assertEqual(op is not None, attendu == 'interdit', '%s : « %s »' % (ident, libelle))

    def test_controles_determinants_des_profils(self):
        inpi = PS.par_id('data-inpi-marques')
        self.assertTrue(any('Une société n’est pas une marque' in a for a in inpi.avertissements))
        self.assertTrue(any('n’établit pas la disponibilité' in a for a in inpi.avertissements))
        gu = PS.par_id('guichet-unique-inpi')
        self.assertEqual({op.id for op in gu.interdites} >= {'soumettre', 'payer'}, True)
        self.assertTrue(PS.etapes_connexion(gu, 'https://procedures.inpi.fr/', 'Connexion FranceConnect+'))
        eb = PS.par_id('e-barreau-rpva')
        self.assertTrue(PS.champ_secret(eb, 'Code PIN', 'textbox'))
        self.assertFalse(PS.champ_secret(eb, 'Pinceau', 'textbox'))
        self.assertTrue(any('notification n’est pas une preuve de dépôt' in a for a in eb.avertissements))
        self.assertEqual(PS.preuves_exigees([eb]), ('fichier',))
        ig = PS.par_id('infogreffe-pappers')
        self.assertTrue(any('acte ancien n’est pas le siège actuel' in a for a in ig.avertissements))
        for ident in ('infogreffe-pappers', 'guichet-unique-inpi', 'data-inpi-marques'):     # société étrangère : aucune règle française d'office
            self.assertTrue(PS.par_id(ident).etranger, ident)
        self.assertIn('rien d’émis ni d’envoyé', PS.par_id('invoice-ninja').controle)
        self.assertIn('sans_doublon', PS.par_id('invoice-ninja').regles)
        self.assertTrue(PS.bouton_creation(PS.par_id('invoice-ninja'), 'Enregistrer le brouillon', 'button'))
        self.assertIn('Même politique de données', PS.par_id('recherche-web-juridique').controle)

    def test_requetes_interdites_des_pages(self):
        ninja = PS.par_id('invoice-ninja')
        self.assertEqual(PS.requete_interdite(ninja, 'POST', 'https://app.invoicing.co/api/v1/emails').id, 'envoyer')
        self.assertIsNone(PS.requete_interdite(ninja, 'POST', 'https://app.invoicing.co/api/v1/invoices'))   # brouillon : permis
        self.assertIsNone(PS.requete_interdite(ninja, 'GET', 'https://app.invoicing.co/api/v1/emails'))
        gu = PS.par_id('guichet-unique-inpi')
        self.assertEqual(PS.requete_interdite(gu, 'POST', 'https://procedures.inpi.fr/soumission').id, 'soumettre')


# ================================================================================================ barrière réseau
class Barriere(unittest.TestCase):
    def tearDown(self):
        PS.recharger()

    def test_requete_interdite_du_profil_echouee_avant_envoi_pendant_la_mission(self):
        pol = BR.politique_mission(None, ['inpi.fr', 'invoicing.co'])
        self.assertTrue(pol.interdits)
        paie = {'url': 'https://procedures.inpi.fr/paiement', 'method': 'POST', 'hasPostData': True}
        self.assertEqual(BR.decider(paie, pol, principal=True), BR.Decision('echouer', 'operation_interdite_profil', 'site'))
        self.assertEqual(BR.decider({'url': 'https://app.invoicing.co/api/v1/emails', 'method': 'POST', 'hasPostData': True}, pol).motif,
                         'operation_interdite_profil')                                     # envoi déclenché par un script de la page
        self.assertEqual(BR.decider({'url': 'https://app.invoicing.co/api/v1/invoices', 'method': 'POST', 'hasPostData': True}, pol).action,
                         'continuer')                                                      # brouillon permis
        self.assertEqual(BR.decider({'url': 'https://procedures.inpi.fr/paiement', 'method': 'GET'}, pol, principal=True).action, 'continuer')
        self.assertEqual(BR.decider(paie, BR.politique_base(None), principal=True).action, 'continuer')   # main à l'avocat : il paie lui-même
        self.assertIn('réservée à l’avocat', BR.message('operation_interdite_profil'))

    def test_ressources_des_profils_source_par_defaut_et_mode_strict_si_relevees(self):
        def modifier(d):
            d['guichet-unique-inpi'].update(ressources=['cdn.guichet-essai.example.test'], ressources_relevees=True)
        tmp = _copie_profils(modifier)
        self.addCleanup(shutil.rmtree, tmp, True)
        PS.recharger(tmp)

        class Bureau:
            reglage = {}
            c = {}

            def settings(self, k, d=None):
                if k == BR.CLE_REGLAGES:
                    return self.reglage
                if k == BR.CLE_RESSOURCES:
                    return {'inpi.fr': ['polices.example.test']}                           # ajout de l'administrateur
                return d
        b = Bureau()
        pol = BR.politique_mission(b, ['inpi.fr'])
        self.assertEqual(pol.ressources, ('cdn.guichet-essai.example.test', 'polices.example.test'))   # profil d'abord, réglage ajoute
        self.assertEqual(pol.strict_origines, ('https://procedures.inpi.fr:443',))
        self.assertFalse(pol.strict)
        img = {'url': 'https://pub.zorval.example.test/image.png', 'method': 'GET'}
        self.assertEqual(BR.decider(img, pol, page='https://procedures.inpi.fr/formalite').motif, 'ressource_non_declaree')   # site profilé : strict
        self.assertEqual(BR.decider(img, pol, page='https://www.bodacc.fr/annonce').action, 'continuer')    # site sans profil : permissif
        self.assertEqual(BR.decider({'url': 'https://cdn.guichet-essai.example.test/a.js', 'method': 'GET'}, pol,
                                    page='https://procedures.inpi.fr/formalite').action, 'continuer')          # ressource déclarée
        b.reglage = {'ressources_non_declarees': 'autoriser'}
        self.assertEqual(BR.politique_mission(b, ['inpi.fr']).strict_origines, ())                  # administrateur : permissif partout
        b.reglage = {'ressources_non_declarees': 'refuser'}
        self.assertTrue(BR.politique_mission(b, ['inpi.fr']).strict)                               # strict partout

    def test_profils_livres_a_qualifier_restent_permissifs(self):
        self.assertEqual(PS.origines_strictes(), ())                                               # aucune ressource relevée sur un site réel
        self.assertEqual(BR.politique_mission(None, ['infogreffe.fr']).ressources, ())

    def test_barriere_suit_la_page_principale_de_l_onglet(self):
        def modifier(d):
            d['infogreffe-pappers'].update(ressources_relevees=True)
        tmp = _copie_profils(modifier)
        self.addCleanup(shutil.rmtree, tmp, True)
        PS.recharger(tmp)
        from test_v56118_navigateur import FauxCDP, pause
        cdp = FauxCDP()
        pol = BR.politique_mission(None, ['infogreffe.fr'])
        bar = BR.Barriere(cdp, lambda: pol).installer()
        cdp.evenement('Fetch.requestPaused', pause('d1', 'https://www.infogreffe.fr/entreprise'), 'S1')
        self.assertEqual(cdp.decision('d1'), 'Fetch.continueRequest')
        cdp.evenement('Fetch.requestPaused', pause('i1', 'https://traceur.example.test/x.gif', genre='Image'), 'S1')
        self.assertEqual(cdp.decision('i1'), 'Fetch.failRequest')                                   # page profilée (ressources relevées)
        self.assertEqual(bar.prendre_refus(), {'ressource_non_declaree': 1})
        cdp.evenement('Fetch.requestPaused', pause('p1', 'https://www.infogreffe.fr/panier', method='POST', corps=True, genre='XHR'), 'S1')
        self.assertEqual(cdp.decision('p1'), 'Fetch.failRequest')                                   # commande : jamais par l'agent
        self.assertEqual(bar.prendre_refus(), {'operation_interdite_profil': 1})


# ================================================================================================ séance (page, navigateur, modèle simulés)
class PageProfil(t73.FakeTab):
    """Page fictive d'un site profilé : adresse, titre, contrôles et bouton d'envoi du formulaire réglables."""
    adresse = 'https://procedures.inpi.fr/formalite'
    titre = 'Formalité de modification — Récapitulatif'
    controles = [('button', 'Payer et soumettre la formalité', 11), ('textbox', 'Dénomination', 12)]
    soumission = ''
    selecteurs = None

    def __init__(self, cdp):
        self.refs = type('Refs', (nav.RefMap,), {'reset': lambda self: None})()
        self.refs.assign(list(PageProfil.controles))
        self.url = PageProfil.adresse
        if PageProfil.selecteurs is not None:
            self.correspond = lambda ref, sels: [s for s in sels if s in PageProfil.selecteurs.get(ref, ())]

    def info(self):
        return self.url, PageProfil.titre

    def plan(self):
        self.refs.assign(list(PageProfil.controles))
        return '\n'.join('- %s "%s" [ref=e%d]' % (r, n, i + 1) for i, (r, n, _) in enumerate(PageProfil.controles)), len(PageProfil.controles)

    def facts(self, ref):
        return {'secret': '', 'url': self.url, 'title': PageProfil.titre, 'submit': PageProfil.soumission, 'tag': 'input', 'type': 'text'}

    def text(self, limit=0):
        return 'Récapitulatif fictif de la formalité SAS KERVILAC (DOS-001), consulté le 5 décembre 2026.'


class Banc(t73.base.Base):
    def setUp(self):
        super().setUp()
        t73.FakeTab.log = []
        PageProfil.adresse, PageProfil.titre = 'https://procedures.inpi.fr/formalite', 'Formalité de modification — Récapitulatif'
        PageProfil.controles = [('button', 'Payer et soumettre la formalité', 11), ('textbox', 'Dénomination', 12)]
        PageProfil.soumission, PageProfil.selecteurs = '', None
        nv.save_sites(self.desk, OWNER, ' '.join(nv.DEFAULT_SITES + ('e-barreau.fr', 'invoicing.co')))
        self.mgr = nv.Manager(self.desk.c, browser_factory=t73.FakeBrowser)
        p = patch('agent.navigateur5673.Tab', PageProfil)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._arret)
        self.addCleanup(PS.recharger)

    def _arret(self):
        s = self.mgr.session
        if s is not None and s.state not in nv.FINALS:
            s.stop_flag = True
            s.event.set()
            if self.mgr.thread is not None:
                self.mgr.thread.join(5)

    _wait_state = t73.Seance._wait_state

    def script(self, actions, vus=None):
        it = iter(actions)

        def modele(m, desk, s, page, last):
            if vus is not None:
                vus.append(last)
            return next(it)
        return patch.object(nv.Manager, '_ask_model', modele)

    def pas(self, s):
        return [(x['a'], x['d']) for x in s.steps]


class Seance(Banc):
    def test_soumission_et_paiement_refuses_avant_tout_evenement_main_rendue(self):
        vus = []
        with self.script([{'action': 'saisir', 'ref': 'e2', 'texte': 'SAS KERVILAC', 'raison': 'champ'},
                          {'action': 'cliquer', 'ref': 'e1', 'raison': 'soumettre'},
                          {'action': 'cliquer', 'ref': 'e1', 'raison': 'encore'},
                          {'action': 'terminer', 'raison': 'fin', 'resume': 'Formalité préparée.'}], vus):
            out = self.mgr.start(OWNER, 'Préparer la formalité fictive KERVILAC', '')
            s = self._wait_state(('attente_avocat',))
            self.assertEqual(s.pending['kind'], 'reservee')
            self.assertEqual(s.pending['question'], 'Opération réservée à l’avocat : Soumettre ou transmettre la formalité.')
            self.assertEqual(s.pending['profil'], 'guichet-unique-inpi v1.0.0')
            self.assertTrue(s.hold)                                                       # la main est rendue
            self.assertEqual(t73.FakeTab.log, [('type', 'e2', 'SAS KERVILAC')])            # aucun clic envoyé à la page
            self.mgr.decide(out['id'], 'reprendre')
            s = self._wait_state(('a_verifier', 'termine', 'erreur'))
        self.assertEqual(t73.FakeTab.log, [('type', 'e2', 'SAS KERVILAC')])                # jamais cliqué, même retenté
        self.assertIn('réservée à l’avocat', vus[2])
        self.assertIn('déjà signalée', vus[3])                                            # seconde tentative : pas de seconde attente
        self.assertEqual((s.state, s.motif), ('a_verifier', 'preuve_absente:page'))       # récapitulatif non enregistré : « à vérifier »
        self.assertIn('Réservé à l’avocat : Soumettre ou transmettre la formalité.', s.summary)
        pas = self.pas(s)
        self.assertIn(('Profil', 'Profil « Guichet unique INPI », version 1.0.0 (guichet-unique-inpi v1.0.0)'), pas)
        self.assertTrue(any(a == 'Réservé à l’avocat' for a, _ in pas))
        persiste = json.loads(self.desk.db.execute('SELECT steps FROM nav5673_sessions WHERE id=?', (out['id'],)).fetchone()[0])
        self.assertIn('guichet-unique-inpi v1.0.0', json.dumps(persiste, ensure_ascii=False))   # profil et version dans l'historique

    def test_recapitulatif_enregistre_termine_avec_avertissements(self):
        with self.script([{'action': 'enregistrer_page', 'raison': 'récapitulatif'},
                          {'action': 'terminer', 'raison': 'fin', 'resume': 'Récapitulatif prêt pour vérification.'}]), \
                patch.object(nv.Manager, '_store', lambda self, desk, s, name, raw, kind: s.files.append({'nom': name})):
            self.mgr.start(OWNER, 'Préparer la formalité fictive KERVILAC', '')
            s = self._wait_state(('termine', 'a_verifier', 'erreur'))
        self.assertEqual(s.state, 'termine')
        self.assertIn('ni signée, ni soumise, ni payée par l’agent', s.summary)
        self.assertIn('aucune règle française n’est appliquée d’office', s.summary)
        self.assertEqual(s.public()['profils'], ['guichet-unique-inpi v1.0.0'])

    def test_connexion_franceconnect_rendue_avant_tout_appel_au_modele(self):
        PageProfil.titre = 'Guichet unique — Connexion'
        appels = []
        with self.script([{'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}], appels):
            out = self.mgr.start(OWNER, 'Préparer la formalité fictive KERVILAC', '')
            s = self._wait_state(('attente_avocat',))
            self.assertEqual((s.pending['kind'], s.pending['question']), ('connexion', 'Connectez-vous dans le navigateur'))
            self.assertIn('FranceConnect+ ou au compte du Guichet unique', s.pending['description'])
            self.assertTrue(s.hold and s.main_acquittee)
            time.sleep(0.3)
            self.assertEqual(appels, [])                                                  # rien envoyé au modèle pendant la connexion
            self.mgr.decide(out['id'], 'reprendre')
            self._wait_state(('a_verifier', 'termine'))
        self.assertEqual(appels, ['L’avocat s’est connecté lui-même dans le navigateur.'])

    def test_infogreffe_depot_reserve_plus_de_validation_possible(self):
        PageProfil.adresse, PageProfil.titre = 'https://www.infogreffe.fr/recherche', 'SAS KERVILAC'
        PageProfil.controles = [('button', 'Valider le dépôt', 11), ('button', 'Commander l’extrait Kbis', 12)]
        with self.script([{'action': 'cliquer', 'ref': 'e1', 'raison': 'déposer'}, {'action': 'cliquer', 'ref': 'e2', 'raison': 'commander'},
                          {'action': 'terminer', 'raison': 'fin', 'resume': 'Identité relevée.'}]):
            out = self.mgr.start(OWNER, 'Relever l’identité de SAS KERVILAC', '')
            s = self._wait_state(('attente_avocat', 'validation'))
            self.assertEqual(s.state, 'attente_avocat')                                   # jamais « Autoriser » : réservé
            self.assertEqual(s.pending['kind'], 'reservee')
            self.mgr.decide(out['id'], 'reprendre')
            fin = time.monotonic() + 10
            while time.monotonic() < fin and 'Commander' not in str((self.mgr.session.pending or {}).get('question')):
                time.sleep(0.05)
            self.assertIn('Commander ou payer un acte', self.mgr.session.pending['question'])
            self.mgr.decide(out['id'], 'reprendre')
            s = self._wait_state(('a_verifier', 'termine'))
        self.assertEqual(t73.FakeTab.log, [])
        self.assertEqual(s.motif, 'preuve_absente:releve')
        self.assertIn('siège actuel', s.summary)

    def test_code_pin_du_profil_jamais_saisi(self):
        PageProfil.adresse, PageProfil.titre = 'https://www.e-barreau.fr/messages', 'e-Barreau — Messages reçus'
        PageProfil.controles = [('textbox', 'Code PIN', 11)]
        with self.script([{'action': 'saisir', 'ref': 'e1', 'texte': '0000', 'raison': 'pin'},
                          {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            out = self.mgr.start(OWNER, 'Lire les messages fictifs DOS-001', '')
            s = self._wait_state(('attente_avocat',))
            self.assertEqual(s.pending['kind'], 'connexion')
            self.assertIn('Champ secret du profil « e-Barreau / RPVA »', s.pending['question'])
            self.mgr.decide(out['id'], 'reprendre')
            s = self._wait_state(('a_verifier', 'termine'))
        self.assertEqual(t73.FakeTab.log, [])
        self.assertNotIn('0000', json.dumps(s.steps, ensure_ascii=False))
        self.assertEqual(s.motif, 'preuve_absente:fichier')                               # message et accusé exacts attendus
        self.assertIn('notification n’est pas une preuve de dépôt', s.summary)

    def test_recherche_meme_politique_de_donnees_que_le_modele(self):
        PageProfil.adresse, PageProfil.titre = 'https://www.legifrance.gouv.fr/recherche', 'Recherche'
        PageProfil.controles = [('searchbox', 'Rechercher', 11)]
        vus = []
        with self.script([{'action': 'saisir', 'ref': 'e1', 'texte': 'bail commercial Client DEMO', 'raison': 'recherche'},
                          {'action': 'saisir', 'ref': 'e1', 'texte': 'bail commercial résiliation', 'raison': 'recherche'},
                          {'action': 'extraire', 'raison': 'lire'},
                          {'action': 'terminer', 'raison': 'fin', 'resume': 'Passage relevé.'}], vus):
            self.mgr.start(OWNER, 'Chercher la jurisprudence fictive sur le bail', '')
            s = self._wait_state(('termine', 'a_verifier', 'erreur'))
        self.assertEqual(t73.FakeTab.log, [('type', 'e1', 'bail commercial résiliation')])   # le nom du dossier n'est jamais parti
        self.assertIn('Saisie refusée (donnees_identifiantes)', vus[1])
        self.assertEqual(s.state, 'termine')                                                # passage relevé : preuve « relevé »
        self.assertNotIn('Client DEMO', json.dumps(s.steps, ensure_ascii=False))

    def test_invoice_ninja_brouillon_sans_doublon_rien_envoye(self):
        PageProfil.adresse, PageProfil.titre = 'https://app.invoicing.co/invoices/create', 'Invoice Ninja — Nouvelle facture'
        PageProfil.controles = [('textbox', 'Client', 11), ('button', 'Enregistrer le brouillon', 12), ('button', 'Envoyer la facture', 13)]
        vus = []
        with self.script([{'action': 'saisir', 'ref': 'e1', 'texte': 'SAS KERVILAC', 'raison': 'client'},
                          {'action': 'cliquer', 'ref': 'e2', 'raison': 'brouillon'},
                          {'action': 'cliquer', 'ref': 'e2', 'raison': 'encore'},
                          {'action': 'cliquer', 'ref': 'e3', 'raison': 'envoyer'},
                          {'action': 'extraire', 'raison': 'identifiant'},
                          {'action': 'terminer', 'raison': 'fin', 'resume': 'Brouillon BRL-0001 préparé.'}], vus):
            out = self.mgr.start(OWNER, 'Prépare une facture fictive pour SAS KERVILAC', '')
            s = self._wait_state(('attente_avocat',))
            self.assertIn('Envoyer ou émettre', s.pending['question'])
            self.mgr.decide(out['id'], 'reprendre')
            s = self._wait_state(('termine', 'a_verifier', 'erreur'))
        self.assertEqual(t73.FakeTab.log, [('type', 'e1', 'SAS KERVILAC'), ('click', 'e2')])   # un seul brouillon, rien envoyé
        self.assertIn('aucun second enregistrement', vus[3])
        self.assertEqual(s.state, 'termine')
        self.assertIn('Réservé à l’avocat : Envoyer ou émettre la facture ou le devis.', s.summary)
        self.assertIn(('Création demandée', '« Enregistrer le brouillon » — profil invoice-ninja v1.0.0'), self.pas(s))

    def test_creation_apres_coupure_verifiee_par_l_avocat(self):
        PageProfil.adresse, PageProfil.titre = 'https://app.invoicing.co/invoices/create', 'Invoice Ninja — Nouvelle facture'
        PageProfil.controles = [('button', 'Enregistrer le brouillon', 11)]
        nv.ensure_schema(self.desk)
        quand = datetime.now(timezone.utc).isoformat()
        self.desk.db.execute('INSERT INTO nav5673_sessions VALUES(?,?,?,?,?,?,?,?,?,?)', (
            'coupee', OWNER, '', 'Facture fictive', 'erreur', json.dumps([{'n': 1, 'a': 'Création demandée', 'd': '« Enregistrer le brouillon » — '
                                                                         'profil invoice-ninja v1.0.0', 'u': '', 't': ''}]), '[]', '', quand, quand))
        self.desk.db.commit()
        with self.script([{'action': 'cliquer', 'ref': 'e1', 'raison': 'brouillon'}, {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            out = self.mgr.start(OWNER, 'Prépare une facture fictive pour SAS KERVILAC', '')
            s = self._wait_state(('attente_avocat',))
            self.assertIn('Vérifiez qu’aucun brouillon n’existe déjà', s.pending['question'])
            self.assertEqual(t73.FakeTab.log, [])                                         # rien créé avant la vérification
            self.mgr.decide(out['id'], 'reprendre')
            s = self._wait_state(('a_verifier', 'termine', 'erreur'))
        self.assertEqual(t73.FakeTab.log, [('click', 'e1')])

    def test_entree_qui_enverrait_le_formulaire_interdit(self):
        PageProfil.adresse, PageProfil.titre = 'https://app.invoicing.co/invoices/1', 'Invoice Ninja'
        PageProfil.controles = [('textbox', 'Objet du courriel', 11)]
        PageProfil.soumission = 'Envoyer la facture'
        with self.script([{'action': 'saisir', 'ref': 'e1', 'texte': 'Facture fictive', 'valider': True, 'raison': 'envoi'},
                          {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            out = self.mgr.start(OWNER, 'Prépare une facture fictive pour SAS KERVILAC', '')
            s = self._wait_state(('attente_avocat',))
            self.assertEqual(s.pending['kind'], 'reservee')
            self.mgr.decide(out['id'], 'reprendre')
            self._wait_state(('a_verifier', 'termine'))
        self.assertEqual(t73.FakeTab.log, [])

    def test_selecteur_interdit_du_profil_lu_sans_evenement(self):
        def modifier(d):
            d['invoice-ninja']['interdites'][0]['selecteurs'] = ['#envoi-direct']
        tmp = _copie_profils(modifier)
        self.addCleanup(shutil.rmtree, tmp, True)
        PS.recharger(tmp)
        PageProfil.adresse, PageProfil.titre = 'https://app.invoicing.co/invoices/1', 'Invoice Ninja'
        PageProfil.controles = [('button', 'Valider', 11)]
        PageProfil.selecteurs = {'e1': ('#envoi-direct',)}
        with self.script([{'action': 'cliquer', 'ref': 'e1', 'raison': 'valider'}, {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            out = self.mgr.start(OWNER, 'Prépare une facture fictive pour SAS KERVILAC', '')
            s = self._wait_state(('attente_avocat',))
            self.assertEqual(s.pending['operation'], 'envoyer')
            self.mgr.decide(out['id'], 'reprendre')
            self._wait_state(('a_verifier', 'termine'))
        self.assertEqual(t73.FakeTab.log, [])

    def test_profils_illisibles_arret_par_prudence(self):
        with patch.object(PS, 'profil_pour', side_effect=PS.ProfilInvalide('profil_invalide:x:y')), \
                self.script([{'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            self.mgr.start(OWNER, 'Préparer la formalité fictive KERVILAC', '')
            s = self._wait_state(('erreur', 'termine', 'a_verifier'))
        self.assertEqual((s.state, s.error), ('erreur', 'profils_de_sites_illisibles'))
        self.assertIn('par prudence', s.public()['motif_lisible'])

    def test_site_sans_profil_inchange(self):
        PageProfil.adresse, PageProfil.titre = 'https://www.bodacc.fr/annonce', 'Annonce'
        PageProfil.controles = [('button', 'Valider le dépôt', 11)]
        with self.script([{'action': 'cliquer', 'ref': 'e1', 'raison': 'déposer'}, {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            out = self.mgr.start(OWNER, 'Déposer la demande fictive DURAND', '')
            s = self._wait_state(('validation',))                                         # règle générale : accord de l'avocat
            self.mgr.decide(out['id'], 'autoriser')
            s = self._wait_state(('termine',))
        self.assertEqual(t73.FakeTab.log, [('click', 'e1')])
        self.assertEqual(s.public()['profils'], [])


# ================================================================================================ affichage et route (lecture seule)
class Affichage(t73.base.Base):
    def test_route_lecture_seule_trois_roles(self):
        def appel(methode, nom, role='avocat'):
            out = PW.api({'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_X_AXIORHUB_USER': OWNER, 'REQUEST_METHOD': methode}, self.desk, {}, '/p', nom, {}, methode)
            return out['status'], json.loads(out['body'])
        st, corps = appel('GET', 'm56118/profils')
        self.assertEqual((st, {p['id'] for p in corps['profils']}), ('200 OK', IDS))
        st, corps = appel('GET', 'm56118/profils/guichet-unique-inpi', 'assistant')
        self.assertEqual((st, corps['profil']['version']), ('200 OK', '1.0.0'))
        self.assertEqual(appel('GET', 'm56118/profils/inconnu')[0], '404 Not Found')
        self.assertEqual(appel('GET', 'm56118/profils/../x')[0], '404 Not Found')
        self.assertEqual(appel('POST', 'm56118/profils')[0], '405 Method Not Allowed')
        self.assertEqual(appel('GET', 'm56118/profils', 'lecteur')[0], '404 Not Found')
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('assistant', 'GET', '/api440/m56118/profils'))
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/m56118/profils'))
        self.assertFalse(PW.allowed('avocat', 'POST', 'm56118/profils/indy'))
        src = (Path(__file__).resolve().parents[1] / 'agent' / 'web440.py').read_text(encoding='utf-8')
        self.assertIn("name == 'm56118/profils' or name.startswith('m56118/profils/')", src)

    def test_section_parametres_lisible(self):
        html = PW.section_html(self.desk, '/p', 'avocat')
        self.assertEqual(html.count('class="p118k-profil"'), 7)
        for texte in ('Profils de sites', 'L’agent peut', 'Réservé à l’avocat', 'Version 1.0.0', 'Signature, soumission et paiement de la formalité.',
                      'Certificat et code PIN.', 'Société étrangère', 'Contrôle déterminant', 'À qualifier'):
            self.assertIn(texte, html)
        from agent import parametres5621
        self.assertIn('profils_web56118', (Path(parametres5621.__file__)).read_text(encoding='utf-8'))
        css = (Path(__file__).resolve().parents[1] / 'agent' / 'static' / 'app520.css').read_text(encoding='utf-8')
        self.assertIn('.p118k-profil', css)
        from agent import shell501
        b = list(shell501.BUNDLE)
        self.assertLess(b.index('v56118-profils.css'), b.index('v56112.css'))
        self.assertEqual(b[-3:], ['v56112.css', 'v56113-epure.css', 'v56123-apple.css'])   # 5.6.123 : « Façon Apple » en dernier

    def test_section_et_attentes_traduites_en_de_es(self):
        from agent import ecrans5632 as E
        from test_v56107_langues import reste_francais, visibles
        html = PW.section_html(self.desk, '/p', 'avocat')
        for lang in ('en', 'de', 'es'):
            self.assertEqual(reste_francais(visibles(E.translate_html(html, lang))), [], lang)
        table = E.dictionary('en')
        p = PS.par_id('guichet-unique-inpi')
        op = p.interdites[0]
        q = 'Opération réservée à l’avocat : %s.' % op.libelle
        self.assertEqual(E.phrase(q, table), 'Operation reserved for the lawyer: Submit or transmit the formality.')
        d = ('%s Rien n’a été cliqué ni envoyé par l’agent (profil « %s », version %s). La main est à vous : si vous le décidez, faites-le '
             'vous-même dans la fenêtre du navigateur, puis « Reprendre ».' % (op.message, p.nom, p.version))
        self.assertTrue(E.phrase(d, table).startswith('Submission is made by the lawyer'))


if __name__ == '__main__':
    unittest.main()
