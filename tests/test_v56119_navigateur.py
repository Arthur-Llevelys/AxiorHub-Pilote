"""5.6.119 (lot A, A1 et A2 ; recommandation R01 de l'audit) : navigateur supervisé.

- A1 : étapes de chargement explicites (``Tab.aller``) avec une fausse connexion DevTools dont les événements sont injectés : chaque étape,
  délai dépassé (« À reprendre », jamais « Terminé »), navigation remplacée, téléchargement, refus avant envoi, facteur de délai (essai
  seulement), délais du profil de site ; la boucle n'appelle plus ``settle`` après une ouverture.
- R01 : mission confidentielle — ressources non déclarées refusées dans les cadres, les nouveaux onglets, les redirections et pendant la
  prise en main ; la mission ne promet jamais une isolation réseau complète.
- A2 : mode léger — images, polices et vidéos refusées avant envoi sur la page d'un site profilé « léger », comptées sans alerte, jamais
  pendant une connexion, une demande d'accord ou la main de la personne.

Données fictives (DURAND, KERVILAC, ZORVAL, DOS-001, example.test) ; aucun navigateur lancé, aucun service réel.
"""
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import test_v5673 as t73
from agent import barriere_reseau56118 as BR, navigateur5673 as nv, profils_sites56118 as PS
from agent.common import Stop


# ================================================================================================ fausse connexion DevTools
class CDPSimule:
    """Commandes relevées ; ``Page.navigate`` rend ``reponse`` et joue ``chronologie`` [(délai, méthode, paramètres, séance)] dans un fil
    (comme le fil des rappels de ``cdp5673.CDP``)."""
    closed = False

    def __init__(self):
        self.ecouteurs = {}
        self.commandes = []
        self.reponse = {'frameId': 'T1', 'loaderId': 'L1'}
        self.chronologie = []

    def ecouter(self, methodes, rappel):
        for m in methodes:
            self.ecouteurs.setdefault(m, []).append(rappel)
        return lambda: None

    def emettre(self, methode, params, session='S1'):
        msg = {'method': methode, 'params': params}
        if session:
            msg['sessionId'] = session
        for r in list(self.ecouteurs.get(methode) or ()):
            r(msg)

    def send(self, method, params=None, session=None, timeout=30):
        self.commandes.append((method, params or {}, session))
        if method == 'Target.getTargets':
            return {'targetInfos': [{'targetId': 'T1', 'type': 'page', 'url': 'about:blank'}]}
        if method == 'Target.attachToTarget':
            return {'sessionId': 'S1'}
        if method == 'Page.navigate':
            chrono, self.chronologie = list(self.chronologie), []

            def jouer():
                for delai, m, p, sess in chrono:
                    time.sleep(delai)
                    self.emettre(m, p, sess)
            threading.Thread(target=jouer, daemon=True).start()
            return dict(self.reponse)
        return {}


def charge(url='https://www.infogreffe.fr/entreprise', requetes=()):
    """Chronologie ordinaire : cadre principal engagé, document, chargement (et requêtes de la page)."""
    out = [(0.02, 'Page.frameNavigated', {'frame': {'id': 'T1', 'url': url, 'loaderId': 'L1'}}, 'S1')]
    out += [(0.01, 'Network.requestWillBeSent', {'requestId': r}, 'S1') for r in requetes]
    out += [(0.02, 'Page.domContentEventFired', {'timestamp': 1}, 'S1'), (0.02, 'Page.loadEventFired', {'timestamp': 2}, 'S1')]
    return out


class EtapesDeChargement(unittest.TestCase):
    def setUp(self):
        self.cdp = CDPSimule()
        self.tab = nv.Tab(self.cdp)

    def test_attache_suit_le_reseau(self):
        noms = [c[0] for c in self.cdp.commandes]
        self.assertIn('Network.enable', noms)                   # requêtes suivies pour l'étape « calme »
        self.assertIn('Page.frameNavigated', self.cdp.ecouteurs)

    def test_chaque_etape(self):
        for etape in ('acceptee', 'document', 'charge'):
            self.cdp.chronologie = charge()
            n = self.tab.aller('https://www.infogreffe.fr/entreprise', etape, delai=3)
            self.assertEqual((n.etape_atteinte, n.erreur), (etape, ''), etape)
            self.assertEqual(n.constatee, 'https://www.infogreffe.fr/entreprise')
        self.assertEqual([c[1]['url'] for c in self.cdp.commandes if c[0] == 'Page.navigate'], ['https://www.infogreffe.fr/entreprise'] * 3)

    def test_acceptee_sans_attendre_le_chargement(self):
        self.cdp.chronologie = [(0.02, 'Page.frameNavigated', {'frame': {'id': 'T1', 'url': 'https://www.infogreffe.fr/'}}, 'S1')]
        debut = time.monotonic()
        n = self.tab.aller('https://www.infogreffe.fr/', 'acceptee', delai=5)
        self.assertEqual(n.etape_atteinte, 'acceptee')
        self.assertLess(time.monotonic() - debut, 2)

    def test_calme_attend_la_fin_des_requetes(self):
        self.cdp.chronologie = charge(requetes=('r1', 'r2')) + [(0.2, 'Network.loadingFinished', {'requestId': 'r1'}, 'S1'),
                                                               (0.2, 'Network.loadingFailed', {'requestId': 'r2'}, 'S1')]
        debut = time.monotonic()
        n = self.tab.aller('https://www.infogreffe.fr/entreprise', 'calme', delai=5)
        self.assertEqual(n.etape_atteinte, 'calme')
        self.assertGreaterEqual(time.monotonic() - debut, 0.4 + nv.CALME - 0.05)   # fin de la dernière requête + 500 ms de calme

    def test_calme_jamais_atteint_avec_une_requete_en_cours(self):
        self.cdp.chronologie = charge(requetes=('r1',))
        with self.assertRaises(nv.ARependre) as ctx:
            self.tab.aller('https://www.infogreffe.fr/entreprise', 'calme', delai=0.8)
        self.assertEqual(str(ctx.exception), 'navigation_lente:charge')
        self.assertEqual(self.tab.derniere_navigation.erreur, 'delai')

    def test_delai_depasse_a_reprendre_avec_l_etape_atteinte(self):
        self.cdp.chronologie = charge()[:2]                   # cadre engagé, document lu, jamais chargé
        with self.assertRaises(nv.ARependre) as ctx:
            self.tab.aller('https://www.infogreffe.fr/entreprise', 'charge', delai=0.4)
        self.assertEqual(str(ctx.exception), 'navigation_lente:document')
        self.assertIn('étape atteinte : document lu', nv.motif_lisible(str(ctx.exception)))
        self.assertIn('Reprenez la main ou réessayez', nv.motif_lisible(str(ctx.exception)))

    def test_ancien_chargement_ignore_avant_l_engagement(self):
        # l'événement « load » de la page précédente arrive avant l'engagement du nouveau cadre : il ne compte pas
        self.cdp.chronologie = [(0.01, 'Page.loadEventFired', {'timestamp': 0}, 'S1')]
        with self.assertRaises(nv.ARependre) as ctx:
            self.tab.aller('https://www.infogreffe.fr/', 'charge', delai=0.3)
        self.assertEqual(str(ctx.exception), 'navigation_lente:aucune')

    def test_evenements_d_une_autre_seance_et_cadre_enfant_ignores(self):
        self.cdp.chronologie = [(0.01, 'Page.frameNavigated', {'frame': {'id': 'F2', 'parentId': 'T1', 'url': 'https://pub.example.test/'}}, 'S1'),
                                (0.01, 'Page.frameNavigated', {'frame': {'id': 'T9', 'url': 'https://autre.example.test/'}}, 'S9')]
        with self.assertRaises(nv.ARependre):
            self.tab.aller('https://www.infogreffe.fr/', 'acceptee', delai=0.3)

    def test_navigation_remplacee(self):
        self.cdp.chronologie = []                             # la première navigation n'aboutit jamais
        resultat = {}

        def premiere():
            resultat['n'] = self.tab.aller('https://www.infogreffe.fr/lente', 'charge', delai=10)
        fil = threading.Thread(target=premiere)
        fil.start()
        time.sleep(0.2)
        self.cdp.chronologie = charge('https://www.bodacc.fr/')
        n2 = self.tab.aller('https://www.bodacc.fr/', 'charge', delai=3)
        fil.join(5)
        self.assertEqual(resultat['n'].erreur, 'remplacee')
        self.assertLess(resultat['n'].duree, 5)                # abandonnée aussitôt, pas au bout de 10 s
        self.assertEqual((n2.etape_atteinte, n2.erreur), ('charge', ''))
        self.assertEqual(n2.generation, resultat['n'].generation + 1)

    def test_telechargement(self):
        self.cdp.reponse = {'frameId': 'T1', 'errorText': 'net::ERR_ABORTED'}
        self.cdp.chronologie = [(0.02, 'Page.downloadWillBegin', {'frameId': 'T1', 'guid': 'g1', 'url': 'https://www.infogreffe.fr/kbis.pdf',
                                                                   'suggestedFilename': 'kbis.pdf'}, 'S1')]
        n = self.tab.aller('https://www.infogreffe.fr/kbis.pdf')
        self.assertEqual((n.etape_atteinte, n.erreur), ('telechargement', ''))

    def test_telechargement_annonce_par_le_navigateur(self):
        self.cdp.chronologie = charge()[:1] + [(0.02, 'Browser.downloadWillBegin', {'frameId': 'T1', 'guid': 'g2'}, None)]
        n = self.tab.aller('https://www.infogreffe.fr/acte', 'charge', delai=3)
        self.assertEqual(n.etape_atteinte, 'telechargement')

    def test_refus_avant_envoi(self):
        self.cdp.reponse = {'frameId': 'T1', 'errorText': 'net::ERR_BLOCKED_BY_CLIENT'}
        n = self.tab.aller('https://inconnu.example.test/')
        self.assertEqual(n.erreur, 'refusee_avant_envoi')
        self.assertEqual(n.etape_atteinte, 'aucune')

    def test_annulation(self):
        arret = {'v': False}
        threading.Timer(0.2, lambda: arret.update(v=True)).start()
        n = self.tab.aller('https://www.infogreffe.fr/', 'charge', delai=10, annuler=lambda: arret['v'])
        self.assertEqual(n.erreur, 'annulee')

    def test_etape_inconnue(self):
        with self.assertRaises(Stop):
            self.tab.aller('https://www.infogreffe.fr/', 'interactif')
        self.assertIn('Étape de chargement inconnue', nv.motif_lisible('etape_de_chargement_inconnue'))

    def test_facteur_de_delai_en_essai_seulement(self):
        lent = [(0.02, 'Page.frameNavigated', {'frame': {'id': 'T1', 'url': 'https://www.infogreffe.fr/'}}, 'S1'),
                (0.5, 'Page.domContentEventFired', {}, 'S1'), (0.01, 'Page.loadEventFired', {}, 'S1')]
        with patch.dict(os.environ, {'AXIORHUB_FACTEUR_DELAI': '3'}):
            os.environ.pop('AXIORHUB_ESSAIS', None)
            self.assertEqual(nv.facteur_delai(), 1.0)          # jamais en production
            self.cdp.chronologie = list(lent)
            with self.assertRaises(nv.ARependre):
                self.tab.aller('https://www.infogreffe.fr/', 'charge', delai=0.3)
            with patch.dict(os.environ, {'AXIORHUB_ESSAIS': '1'}):
                self.assertEqual(nv.facteur_delai(), 3.0)
                self.cdp.chronologie = list(lent)
                self.assertEqual(self.tab.aller('https://www.infogreffe.fr/', 'charge', delai=0.3).etape_atteinte, 'charge')
        with patch.dict(os.environ, {'AXIORHUB_ESSAIS': '1', 'AXIORHUB_FACTEUR_DELAI': '50'}):
            self.assertEqual(nv.facteur_delai(), 5.0)
        with patch.dict(os.environ, {'AXIORHUB_ESSAIS': '1', 'AXIORHUB_FACTEUR_DELAI': 'n'}):
            self.assertEqual(nv.facteur_delai(), 1.0)

    def test_delais_par_etape(self):
        self.cdp.chronologie = [(0.02, 'Page.frameNavigated', {'frame': {'id': 'T1', 'url': 'https://www.infogreffe.fr/'}}, 'S1'),
                                (0.6, 'Page.domContentEventFired', {}, 'S1'), (0.01, 'Page.loadEventFired', {}, 'S1')]
        n = self.tab.aller('https://www.infogreffe.fr/', 'charge', delais={'acceptee': 1, 'document': 2, 'charge': 1})
        self.assertEqual(n.etape_atteinte, 'charge')
        self.assertEqual(n.public()['etape_lisible'], 'page chargée')
        self.assertEqual(n.public()['demandee'], 'https://www.infogreffe.fr/')


# ================================================================================================ profils : délais, léger, lecture
def copie_profils(modifier):
    tmp = Path(tempfile.mkdtemp(prefix='profils-a119-'))
    d = {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in PS.DOSSIER.glob('*.json')}
    modifier(d)
    for k, v in d.items():
        (tmp / (k + '.json')).write_text(json.dumps(v, ensure_ascii=False), encoding='utf-8')
    return tmp


class ChampsDeProfil(unittest.TestCase):
    def tearDown(self):
        PS.recharger()

    def test_profils_livres_sans_les_nouveaux_champs_restent_valides(self):
        ps = PS.recharger()
        self.assertTrue(all(p.delais == () and not p.leger and not p.lecture_http and not p.navigateur for p in ps))
        self.assertEqual(PS.origines_legeres(), ())

    def test_champs_facultatifs_valides(self):
        def modifier(d):
            d['infogreffe-pappers'].update(delais={'charge': 30, 'acceptee': 5}, leger=True, lecture_http=True)
            d['e-barreau-rpva'].update(navigateur=True)
        tmp = copie_profils(modifier)
        self.addCleanup(shutil.rmtree, tmp, True)
        PS.recharger(tmp)
        p = PS.par_id('infogreffe-pappers')
        self.assertEqual(p.delais, (('acceptee', 5), ('charge', 30)))
        self.assertEqual(p.delai('charge', 20), 30)
        self.assertEqual(p.delai('document', 20), 20)
        self.assertTrue(p.leger and p.lecture_http and PS.par_id('e-barreau-rpva').navigateur)
        r = PS.resume(p)
        self.assertEqual((r['delais'], r['leger'], r['lecture_http']), ({'acceptee': 5, 'charge': 30}, True, True))
        self.assertIn('https://www.infogreffe.fr:443', PS.origines_legeres())

    def test_champs_facultatifs_hors_schema_refuses(self):
        base = json.loads((PS.DOSSIER / 'indy.json').read_text(encoding='utf-8'))
        for cle, valeur in (('delais', {'interactif': 10}), ('delais', {'charge': 0}), ('delais', {'charge': 500}), ('delais', {'charge': True}),
                            ('delais', {}), ('delais', [30]), ('leger', 'oui'), ('lecture_http', 1), ('navigateur', None), ('inconnue', True)):
            with self.assertRaises(PS.ProfilInvalide, msg='%s=%r' % (cle, valeur)):
                PS.valider(dict(base, **{cle: valeur}), 'indy')
        with self.assertRaises(PS.ProfilInvalide):
            PS.valider(dict(base, lecture_http=True, navigateur=True), 'indy')     # contradictoire
        with self.assertRaises(PS.ProfilInvalide):
            PS.valider({k: v for k, v in base.items() if k != 'controle'}, 'indy')  # clé obligatoire absente


# ================================================================================================ boucle : ouverture par étapes
class OngletEtapes(t73.FakeTab):
    """Onglet simulé qui sait ``aller`` (la boucle ne doit plus appeler ``navigate`` puis ``settle``)."""
    appels = []

    def aller(self, url, etape='charge', delai=None, delais=None, annuler=None):
        OngletEtapes.appels.append(('aller', url, etape, dict(delais or {})))
        self.url = url
        self.derniere_navigation = nv.Navigation(demandee=url, constatee=url, etape_atteinte=etape, generation=len(OngletEtapes.appels))
        return self.derniere_navigation

    def navigate(self, url):
        OngletEtapes.appels.append(('navigate', url))

    def settle(self, seconds=0, previous=None):
        OngletEtapes.appels.append(('settle', seconds))


class OngletLent(OngletEtapes):
    def aller(self, url, etape='charge', delai=None, delais=None, annuler=None):
        self.derniere_navigation = nv.Navigation(demandee=url, constatee=url, etape_atteinte='document', erreur='delai')
        raise nv.ARependre('navigation_lente:document')


class Boucle(t73.base.Base):
    _script = t73.Seance._script
    _wait_state = t73.Seance._wait_state

    def setUp(self):
        super().setUp()
        OngletEtapes.appels = []
        self.mgr = nv.Manager(self.desk.c, browser_factory=t73.FakeBrowser)
        p = patch('agent.navigateur5673.Tab', OngletEtapes)
        p.start()
        self.addCleanup(p.stop)

    def test_ouverture_par_etapes_sans_settle_et_navigation_gardee(self):
        def modifier(d):
            d['infogreffe-pappers'].update(delais={'charge': 30})
        tmp = copie_profils(modifier)
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(PS.recharger)
        PS.recharger(tmp)
        with self._script([{'action': 'naviguer', 'url': 'https://www.infogreffe.fr/entreprise?siren=1', 'raison': 'fiche'},
                           {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            self.mgr.start(t73.OWNER, 'Consulter la fiche fictive de KERVILAC', '')
            s = self._wait_state(('termine',))
        ouvertures = [a for a in OngletEtapes.appels if a[0] in ('aller', 'navigate', 'settle')]
        self.assertEqual(ouvertures, [('aller', 'https://www.infogreffe.fr/entreprise?siren=1', 'charge', {'charge': 30})])
        pub = s.public()
        self.assertEqual(pub['navigation']['etape'], 'charge')
        self.assertEqual(pub['navigation']['demandee'], 'https://www.infogreffe.fr/entreprise')   # sans paramètres
        self.assertIn('n’isole pas complètement', pub['limite_reseau'])

    def test_page_trop_lente_a_reprendre_jamais_terminee(self):
        with patch('agent.navigateur5673.Tab', OngletLent), \
                self._script([{'action': 'naviguer', 'url': 'https://www.infogreffe.fr/lente', 'raison': 'fiche'},
                              {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            self.mgr.start(t73.OWNER, 'Consulter la page fictive lente', '')
            s = self._wait_state(('limite_atteinte', 'termine', 'erreur'))
        self.assertEqual(s.state, 'limite_atteinte')
        self.assertEqual(s.motif, 'navigation_lente:document')
        self.assertIn('trop de temps à se charger (étape atteinte : document lu)', s.public()['motif_lisible'])
        self.assertEqual(s.public()['navigation']['erreur'], 'delai')


# ================================================================================================ R01 : mission confidentielle
SITES = ('infogreffe.fr',)


class Bureau:
    def __init__(self, reglage=None):
        self.reglage = reglage or {}
        self.c = {}

    def settings(self, k, d=None):
        return self.reglage if k == BR.CLE_REGLAGES else d


def req(url, method='GET', corps=False):
    return {'url': url, 'method': method, 'hasPostData': corps}


class MissionConfidentielle(unittest.TestCase):
    def setUp(self):
        self.pol = BR.politique_mission(Bureau({'ressources_non_declarees': 'autoriser'}), SITES, confidentielle=True)
        self.ordinaire = BR.politique_mission(Bureau({'ressources_non_declarees': 'autoriser'}), SITES)
        self.page = 'https://www.infogreffe.fr/entreprise'

    def test_refuser_impose_quel_que_soit_le_reglage(self):
        self.assertTrue(self.pol.strict and self.pol.confidentielle)
        self.assertEqual(self.pol.etiquette, 'mission_confidentielle')
        self.assertFalse(self.ordinaire.strict)

    def test_cadres_meme_isoles(self):
        cadre = req('https://pub.zorval.example.test/cadre.html')
        # cadre isolé (OOPIF) : document non principal, page inconnue de la barrière
        self.assertEqual(BR.decider(cadre, self.pol, principal=False, page='', genre='Document').motif, 'ressource_non_declaree')
        self.assertEqual(BR.decider(cadre, self.pol, page=self.page, genre='Document').motif, 'ressource_non_declaree')
        self.assertEqual(BR.decider(cadre, self.ordinaire, page='', genre='Document').action, 'continuer')   # mission ordinaire : permissif
        self.assertEqual(BR.decider(req('https://static.infogreffe.fr/a.js'), self.pol, page=self.page).action, 'continuer')   # site de la mission

    def test_nouvel_onglet_et_fenetre_surgissante(self):
        d = BR.decider(req('https://suivi.zorval.example.test/?ref=DOS-001'), self.pol, principal=True)
        self.assertEqual((d.action, d.motif, d.question, d.rejouable), ('echouer', 'site_non_autorise', True, True))
        envoi = BR.decider(req('https://suivi.zorval.example.test/collecte', 'POST', True), self.pol, principal=True)
        self.assertEqual((envoi.motif, envoi.rejouable), ('envoi_vers_site_non_autorise', False))

    def test_barriere_nouvel_onglet_et_redirections(self):
        from test_v56118_navigateur import FauxCDP, pause
        cdp = FauxCDP()
        bar = BR.Barriere(cdp, lambda: self.pol).installer()
        cdp.evenement('Fetch.requestPaused', pause('d1', self.page), 'S1')
        self.assertEqual(cdp.decision('d1'), 'Fetch.continueRequest')
        # redirection du document principal vers un site non autorisé : nouvelle requête décidée, arrêtée, question posée
        cdp.evenement('Fetch.requestPaused', pause('d2', 'https://pistage.zorval.example.test/r?id=DURAND', redirige='d1'), 'S1')
        self.assertEqual(cdp.decision('d2'), 'Fetch.failRequest')
        self.assertTrue(bar.prendre_bloques()[0]['question'])
        # redirection d'une sous-ressource vers une origine non déclarée : refusée (mode strict)
        cdp.evenement('Fetch.requestPaused', pause('i1', 'https://pub.zorval.example.test/pixel.gif', genre='Image', redirige='i0'), 'S1')
        self.assertEqual(cdp.decision('i1'), 'Fetch.failRequest')
        # nouvel onglet rattaché en pause : protégé avant sa première requête ; son document vers un site inconnu est arrêté
        cdp.evenement('Target.attachedToTarget', {'sessionId': 'S7', 'waitingForDebugger': True,
                                                  'targetInfo': {'targetId': 'T7', 'type': 'page', 'url': ''}})
        self.assertIn(('Fetch.enable', {'patterns': BR.MOTIFS_FETCH, 'handleAuthRequests': False}, 'S7'), cdp.commandes)
        cdp.evenement('Fetch.requestPaused', pause('n1', 'https://suivi.zorval.example.test/', frame='T7'), 'S7')
        self.assertEqual(cdp.decision('n1'), 'Fetch.failRequest')
        # cadre isolé rattaché : ses ressources non déclarées sont refusées (page inconnue → strict)
        cdp.evenement('Target.attachedToTarget', {'sessionId': 'S8', 'waitingForDebugger': True,
                                                  'targetInfo': {'targetId': 'F8', 'type': 'iframe', 'url': ''}})
        cdp.evenement('Fetch.requestPaused', pause('c1', 'https://pub.zorval.example.test/cadre.js', genre='Script', frame='F8'), 'S8')
        self.assertEqual(cdp.decision('c1'), 'Fetch.failRequest')
        self.assertEqual(bar.prendre_refus().get('ressource_non_declaree'), 2)

    def test_prise_en_main(self):
        main = BR.politique_main(self.pol)
        self.assertTrue(main.humaine and main.strict)
        self.assertIsNone(BR.politique_main(self.ordinaire))   # mission ordinaire : politique de base pendant la main
        # la personne ouvre où elle veut et envoie ce qu'elle tape (fournisseur d'identité)
        self.assertEqual(BR.decider(req('https://idp.example.test/connexion'), main, principal=True).action, 'continuer')
        self.assertEqual(BR.decider(req('https://idp.example.test/connexion', 'POST', True), main, principal=True).action, 'continuer')
        self.assertEqual(BR.decider(req('https://cdn.idp.example.test/a.css'), main, page='https://idp.example.test/connexion').action, 'continuer')
        # page de la mission : rien n'est chargé ni envoyé vers une origine non déclarée
        self.assertEqual(BR.decider(req('https://pub.zorval.example.test/p.gif'), main, page=self.page, genre='Image').motif,
                         'ressource_non_declaree')
        self.assertEqual(BR.decider(req('https://collecte.zorval.example.test/', 'POST', True), main, page=self.page).motif,
                         'envoi_vers_site_non_autorise')
        self.assertEqual(BR.decider(req('https://collecte.zorval.example.test/', 'POST', True), main, page='').motif,
                         'envoi_vers_site_non_autorise')                                # cadre isolé (page inconnue) : prudence
        # adresses interdites toujours refusées
        self.assertEqual(BR.decider(req('http://192.168.1.10/'), main, principal=True).motif, 'adresse_interne_non_declaree')

    def test_politique_courante_selon_la_main(self):
        mgr = nv.Manager({'state_dir': tempfile.gettempdir()})
        s = nv.Session(mgr, t73.OWNER, 'Mission confidentielle fictive', 'DOS-001')
        s.state, s.politique_reseau, s.confidentielle = 'en_cours', self.pol, True
        mgr.session = s
        self.assertIs(mgr.politique_courante(), self.pol)
        s.hold = True
        self.assertTrue(mgr.politique_courante().humaine)
        s.politique_reseau = self.ordinaire
        self.assertFalse(mgr.politique_courante().mission)        # mission ordinaire : politique de base
        self.assertTrue(s.public()['limite_reseau'])

    def test_dossier_confidentiel_rend_la_mission_confidentielle(self):
        class Desk:
            c = {}
            db = None
        mgr = nv.Manager({'state_dir': tempfile.gettempdir()})
        s = nv.Session(mgr, t73.OWNER, 'Mission confidentielle fictive', 'DOS-001')
        with patch('agent.comptes56108.noter_auteur', return_value={}), \
                patch('agent.moteur56118.dossier_confidentiel', return_value=True), \
                patch('agent.navigateur5673.rafraichir_politique') as rafraichir:
            mgr._preparer_mission(Desk(), s)
        self.assertTrue(s.confidentielle and s.public()['confidentielle'])
        rafraichir.assert_called_once()
        with patch('agent.navigateur5673.sites', return_value=list(SITES)), patch('agent.barriere_reseau56118.strict', return_value=False):
            nv.rafraichir_politique(Bureau(), s)
        self.assertTrue(s.politique_reseau.confidentielle and s.politique_reseau.strict)


# ================================================================================================ A2 : mode léger
class ModeLeger(unittest.TestCase):
    def setUp(self):
        def modifier(d):
            d['infogreffe-pappers'].update(leger=True)
        self.tmp = copie_profils(modifier)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(PS.recharger)
        PS.recharger(self.tmp)
        self.pol = BR.politique_mission(Bureau(), SITES)
        self.page = 'https://www.infogreffe.fr/entreprise'

    def test_images_polices_videos_refusees_en_mode_leger(self):
        self.assertIn('https://www.infogreffe.fr:443', self.pol.leger)
        for genre in ('Image', 'Font', 'Media'):
            d = BR.decider(req('https://www.infogreffe.fr/logo'), self.pol, page=self.page, genre=genre)
            self.assertEqual((d.action, d.motif), ('echouer', 'mode_leger'), genre)
        for genre in ('Script', 'Stylesheet', 'XHR', 'Document'):
            self.assertEqual(BR.decider(req('https://www.infogreffe.fr/a'), self.pol, page=self.page, genre=genre).action, 'continuer', genre)
        self.assertEqual(BR.decider(req('https://www.infogreffe.fr/logo.png'), self.pol, principal=True, genre='Image').action, 'continuer')
        self.assertIn('mode léger', BR.message('mode_leger'))

    def test_admises_hors_mode_leger(self):
        sans = BR.politique_mission(Bureau(), SITES)
        PS.recharger()
        ordinaire = BR.politique_mission(Bureau(), SITES)
        self.assertEqual(ordinaire.leger, ())
        self.assertEqual(BR.decider(req('https://www.infogreffe.fr/logo.png'), ordinaire, page=self.page, genre='Image').action, 'continuer')
        self.assertEqual(BR.decider(req('https://www.bodacc.fr/logo.png'), sans, page='https://www.bodacc.fr/', genre='Image').action, 'continuer')
        self.assertEqual(BR.decider(req('https://www.infogreffe.fr/logo.png'), BR.sans_leger(sans), page=self.page, genre='Image').action,
                         'continuer')

    def test_comptees_a_part_sans_alerte(self):
        from test_v56118_navigateur import FauxCDP, pause
        cdp = FauxCDP()
        bar = BR.Barriere(cdp, lambda: self.pol).installer()
        cdp.evenement('Fetch.requestPaused', pause('d1', self.page), 'S1')
        for i, genre in enumerate(('Image', 'Font', 'Media', 'Image')):
            cdp.evenement('Fetch.requestPaused', pause('r%d' % i, 'https://www.infogreffe.fr/m%d' % i, genre=genre), 'S1')
            self.assertEqual(cdp.decision('r%d' % i), 'Fetch.failRequest')
        self.assertEqual(bar.prendre_refus(), {})                # aucune alerte
        self.assertEqual(bar.prendre_bloques(), [])
        self.assertEqual(bar.prendre_legers(), 4)
        self.assertEqual(bar.prendre_legers(), 0)

    def test_suspendu_pendant_connexion_accord_et_main(self):
        mgr = nv.Manager({'state_dir': tempfile.gettempdir()})
        s = nv.Session(mgr, t73.OWNER, 'Mission légère fictive', '')
        s.state, s.politique_reseau = 'en_cours', self.pol
        mgr.session = s
        self.assertEqual(mgr.politique_courante().leger, self.pol.leger)
        s.pending = {'kind': 'consequence', 'question': 'Envoyer ?'}       # récapitulatif avant soumission, demande d'accord
        self.assertEqual(mgr.politique_courante().leger, ())
        self.assertTrue(mgr.politique_courante().mission)
        s.pending, s.hold = {'kind': 'connexion'}, True                    # connexion par la personne
        self.assertFalse(mgr.politique_courante().mission)
        s.pending, s.hold = None, False                                     # rétabli à la reprise
        self.assertEqual(mgr.politique_courante().leger, self.pol.leger)
        s.state = 'limite_atteinte'                                         # « À reprendre » : politique de base
        self.assertFalse(mgr.politique_courante().mission)

    def test_synthese_de_la_mission(self):
        class Bar:
            def prendre_legers(self):
                return 3

            def prendre_refus(self):
                return {}
        mgr = nv.Manager({'state_dir': tempfile.gettempdir()})
        mgr.barriere = Bar()
        s = nv.Session(mgr, t73.OWNER, 'Mission légère fictive', '')
        mgr._noter_refus(s)
        mgr._noter_refus(s)
        self.assertEqual(s.legers, 6)
        self.assertEqual(s.steps, [])                                       # pas d'entrée d'alerte dans l'historique
        self.assertEqual(s.public()['mode_leger'], {'ressources_non_chargees': 6})
        mgr.persist = lambda s: None
        mgr._act(None, s, t73.FakeTab(None), {'action': 'terminer', 'raison': 'fin', 'resume': 'Fiche relevée.'})
        self.assertIn('Mode léger : 6 image(s), police(s) ou vidéo(s) non chargée(s).', s.summary)


if __name__ == '__main__':
    unittest.main()
