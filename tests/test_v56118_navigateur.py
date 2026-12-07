"""5.6.118 (lot C) : navigateur supervisé — barrière réseau AVANT envoi et reprise de main.

Faux protocole DevTools (événements ``Fetch.requestPaused`` et ``Target.attachedToTarget`` simulés, commandes relevées) ; page et modèle
simulés comme dans ``test_v5673``. Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test, .invalid) ; aucun service
réel, aucun navigateur lancé.
"""
from datetime import datetime, timedelta, timezone
import inspect
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import test_v5673 as t73
from agent import barriere_reseau56118 as BR, navigateur5673 as nv, web5673
from agent.common import Stop

OWNER = t73.OWNER
MID = t73.MID


# ================================================================================================ faux protocole DevTools
class FauxCDP:
    """Relève les commandes (``send`` avec réponse, ``envoyer`` sans réponse) ; les événements sont remis à la main aux rappels branchés."""
    closed = False

    def __init__(self, pages=('T1',)):
        self.commandes, self.envoyes, self.queue, self.rappels = [], [], [], {}
        self.pages = list(pages)
        self.n = 0
        self.panne = set()          # méthodes qui échouent (essai d'échec fermé)

    def brancher(self, methodes, rappel, garder=False):
        for m in methodes:
            self.rappels[m] = (rappel, garder)

    def send(self, method, params=None, session=None, timeout=30):
        self.commandes.append((method, params or {}, session))
        if method in self.panne:
            raise Stop('navigateur_erreur:panne simulée')
        if method == 'Target.getTargets':
            return {'targetInfos': [{'targetId': t, 'type': 'page', 'url': 'about:blank'} for t in self.pages]}
        if method == 'Target.attachToTarget':
            self.n += 1
            return {'sessionId': 'S%d' % self.n}
        return {}

    def envoyer(self, method, params=None, session=None):
        self.envoyes.append((method, params or {}, session))

    def drain(self, method=None):
        out, self.queue = self.queue, []
        return out

    def evenement(self, method, params, session=None):
        msg = {'method': method, 'params': params}
        if session:
            msg['sessionId'] = session
        rappel, garder = self.rappels[method]
        if garder:
            self.queue.append(msg)
        rappel(msg)

    def decision(self, rid):
        for m, p, _ in self.envoyes:
            if p.get('requestId') == rid:
                return m
        return None


class FauxNavigateur:
    def __init__(self, profile, downloads_dir=''):
        self.downloads = Path(downloads_dir)
        self.downloads.mkdir(parents=True, exist_ok=True)
        self.cdp = FauxCDP()

    def start(self):
        return self

    def alive(self):
        return True

    def stop(self):
        pass


def pause(rid, url, method='GET', genre='Document', frame='T1', corps=False, redirige=None):
    p = {'requestId': rid, 'request': {'url': url, 'method': method, 'hasPostData': corps}, 'resourceType': genre, 'frameId': frame}
    if redirige:
        p['redirectedRequestId'] = redirige
    return p


MISSION = BR.Politique(mission=True, sites=('example.test', 'infogreffe.fr'), ressources=('cdn-kervilac.invalid', 'https://static.zorval.invalid'),
                       cabinet=('http://192.168.1.20:8080',), etiquette='essai')


class Barriere(unittest.TestCase):
    def poser(self, politique=MISSION, plafond=1024):
        cdp = FauxCDP()
        etat = {'p': politique}
        bar = BR.Barriere(cdp, lambda: etat['p'], lambda: plafond).installer()
        return cdp, bar, etat

    def test_pose_rattachement_en_pause_et_onglet_existant_protege(self):
        cdp, bar, _ = self.poser()
        noms = [c[0] for c in cdp.commandes]
        self.assertEqual(cdp.commandes[0][:2], ('Target.setAutoAttach', {'autoAttach': True, 'waitForDebuggerOnStart': True, 'flatten': True}))
        fetch = [c for c in cdp.commandes if c[0] == 'Fetch.enable']
        self.assertEqual(fetch[0][1]['patterns'], [{'urlPattern': '*', 'requestStage': 'Request'}])   # tous types : documents, XHR, formulaires
        self.assertEqual(fetch[0][2], 'S1')
        self.assertIn('Target.attachToTarget', noms)
        self.assertEqual(bar.protegees, {'T1': 'S1'})

    def test_document_vers_site_autorise_continue(self):
        cdp, bar, _ = self.poser()
        cdp.evenement('Fetch.requestPaused', pause('r1', 'https://docs.example.test/page?q=DURAND'), 'S1')
        self.assertEqual(cdp.decision('r1'), 'Fetch.continueRequest')
        self.assertEqual(bar.prendre_bloques(), [])

    def test_adresses_interdites_echouees_avant_envoi(self):
        cdp, bar, _ = self.poser()
        for i, url in enumerate(('https://durand:secret@example.test/', 'file:///C:/Users/durand/pieces.pdf', 'http://127.0.0.1:8769/',
                                 'http://192.168.1.10/', 'http://localhost:9000/x', 'http://[::1]/', 'http://intranet/', 'chrome://settings')):
            cdp.evenement('Fetch.requestPaused', pause('i%d' % i, url, genre='XHR'), 'S1')
            self.assertEqual(cdp.decision('i%d' % i), 'Fetch.failRequest', url)
        motifs = bar.prendre_refus()
        for m in ('adresse_avec_identifiants', 'fichier_local', 'adresse_interne_non_declaree', 'adresse_non_web'):
            self.assertIn(m, motifs)
        echecs = [p for m, p, _ in cdp.envoyes if m == 'Fetch.failRequest']
        self.assertTrue(all(p['errorReason'] == 'BlockedByClient' for p in echecs))

    def test_document_principal_inconnu_question_redirection_bloquee(self):
        cdp, bar, _ = self.poser()
        cdp.evenement('Fetch.requestPaused', pause('r2', 'https://zorval.invalid/piege?jeton=x', redirige='r1'), 'S1')   # 302 vers un autre site
        self.assertEqual(cdp.decision('r2'), 'Fetch.failRequest')
        bloque = bar.prendre_bloques()
        self.assertEqual((bloque[0]['motif'], bloque[0]['question'], bloque[0]['rejouable'], bloque[0]['cible']),
                         ('site_non_autorise', True, True, 'T1'))
        # cadre (iframe) d'une origine non déclarée : lecture seule permise en mode souple, refusée en mode strict
        cdp.evenement('Fetch.requestPaused', pause('r3', 'https://pub.zorval.invalid/cadre', frame='F9'), 'S1')
        self.assertEqual(cdp.decision('r3'), 'Fetch.continueRequest')
        cdp2, _, _ = self.poser(BR.Politique(**{**MISSION.__dict__, 'strict': True}))
        cdp2.evenement('Fetch.requestPaused', pause('r4', 'https://pub.zorval.invalid/cadre', frame='F9'), 'S1')
        self.assertEqual(cdp2.decision('r4'), 'Fetch.failRequest')

    def test_nouvel_onglet_protege_avant_de_partir_puis_bloque(self):
        cdp, bar, _ = self.poser()
        cdp.commandes.clear()
        cdp.evenement('Target.attachedToTarget', {'sessionId': 'S7', 'waitingForDebugger': True,
                                                  'targetInfo': {'targetId': 'T7', 'type': 'page', 'openerId': 'T1', 'url': ''}})
        noms = [(c[0], c[2]) for c in cdp.commandes]
        self.assertLess(noms.index(('Fetch.enable', 'S7')), noms.index(('Runtime.runIfWaitingForDebugger', 'S7')))   # barrière AVANT de partir
        self.assertIn(('Target.setAutoAttach', 'S7'), noms)                                                           # ses cadres isolés aussi
        cdp.evenement('Fetch.requestPaused', pause('n1', 'http://10.0.0.5/admin', frame='T7'), 'S7')
        cdp.evenement('Fetch.requestPaused', pause('n2', 'https://kervilac.invalid/', frame='T7'), 'S7')
        self.assertEqual((cdp.decision('n1'), cdp.decision('n2')), ('Fetch.failRequest', 'Fetch.failRequest'))
        self.assertEqual([b['motif'] for b in bar.prendre_bloques()], ['adresse_interne_non_declaree', 'site_non_autorise'])

    def test_nouvel_onglet_impossible_a_proteger_reste_en_pause(self):
        cdp, bar, _ = self.poser()
        cdp.panne.add('Fetch.enable')
        cdp.commandes.clear()
        cdp.evenement('Target.attachedToTarget', {'sessionId': 'S8', 'waitingForDebugger': True, 'targetInfo': {'targetId': 'T8', 'type': 'page'}})
        self.assertNotIn('Runtime.runIfWaitingForDebugger', [c[0] for c in cdp.commandes])   # jamais relancé sans barrière
        self.assertEqual(bar.prendre_bloques()[0]['motif'], 'cible_non_protegee')

    def test_televersement_vers_ressource_declaree_refuse_lecture_permise(self):
        cdp, bar, _ = self.poser()
        cdp.evenement('Fetch.requestPaused', pause('c1', 'https://cdn-kervilac.invalid/lib.js', genre='Script'), 'S1')
        cdp.evenement('Fetch.requestPaused', pause('c2', 'https://up.cdn-kervilac.invalid/envoi', method='POST', genre='XHR', corps=True), 'S1')
        cdp.evenement('Fetch.requestPaused', pause('c3', 'https://static.zorval.invalid/f.css', genre='Stylesheet'), 'S1')
        cdp.evenement('Fetch.requestPaused', pause('c4', 'https://static.zorval.invalid/f', method='PUT', genre='Fetch'), 'S1')
        cdp.evenement('Fetch.requestPaused', pause('c5', 'https://autre.zorval.invalid/x.css', genre='Stylesheet'), 'S1')   # origine exacte seulement
        cdp.evenement('Fetch.requestPaused', pause('c6', 'https://zorval.invalid/beacon', method='POST', genre='Ping', corps=True), 'S1')
        cdp.evenement('Fetch.requestPaused', pause('c7', 'https://www.example.test/depot', method='POST', genre='Document', corps=True), 'S1')
        self.assertEqual([cdp.decision('c%d' % i) for i in range(1, 8)],
                         ['Fetch.continueRequest', 'Fetch.failRequest', 'Fetch.continueRequest', 'Fetch.failRequest',
                          'Fetch.continueRequest', 'Fetch.failRequest', 'Fetch.continueRequest'])
        self.assertEqual(bar.prendre_refus(), {'ressource_sans_televersement': 2, 'envoi_vers_site_non_autorise': 1})

    def test_origine_du_cabinet_inscrite_permise_le_reste_du_reseau_local_refuse(self):
        cdp, bar, _ = self.poser()
        cdp.evenement('Fetch.requestPaused', pause('o1', 'http://192.168.1.20:8080/clients', method='POST', corps=True), 'S1')
        cdp.evenement('Fetch.requestPaused', pause('o2', 'http://192.168.1.20:8081/clients'), 'S1')        # autre port : autre origine
        cdp.evenement('Fetch.requestPaused', pause('o3', 'https://192.168.1.20:8080/clients'), 'S1')       # autre schéma
        cdp.evenement('Fetch.requestPaused', pause('o4', 'http://192.168.1.21:8080/', genre='Image'), 'S1')
        self.assertEqual([cdp.decision('o%d' % i) for i in range(1, 5)],
                         ['Fetch.continueRequest', 'Fetch.failRequest', 'Fetch.failRequest', 'Fetch.failRequest'])
        # hors mission (Ordalie, portails) : sites publics permis, réseau local toujours fermé sauf origine inscrite
        base = BR.Politique(cabinet=('http://192.168.1.20:8080',))
        self.assertEqual(BR.decider({'url': 'https://zorval.invalid/x', 'method': 'POST', 'hasPostData': True}, base, True).action, 'continuer')
        self.assertEqual(BR.decider({'url': 'http://192.168.1.21/'}, base, True).motif, 'adresse_interne_non_declaree')

    def test_exception_du_controleur_requete_echouee(self):
        cdp, bar, etat = self.poser()
        etat['p'] = None                                         # politique illisible
        cdp.evenement('Fetch.requestPaused', pause('e1', 'https://www.example.test/'), 'S1')
        self.assertEqual(cdp.decision('e1'), 'Fetch.failRequest')

        def panne():
            raise RuntimeError('panne simulée')
        bar.politique_fn = panne
        cdp.evenement('Fetch.requestPaused', pause('e2', 'https://www.example.test/'), 'S1')
        self.assertEqual(cdp.decision('e2'), 'Fetch.failRequest')
        with patch.object(BR, 'decider', side_effect=KeyError('x')):
            bar.politique_fn = lambda: MISSION
            cdp.evenement('Fetch.requestPaused', pause('e3', 'https://www.example.test/'), 'S1')
        self.assertEqual(cdp.decision('e3'), 'Fetch.failRequest')
        self.assertEqual([b['motif'] for b in bar.prendre_bloques()], [])        # contrôleur en erreur : jamais rejoué comme une question
        self.assertEqual(bar.prendre_refus(), {'controleur_en_erreur': 3})

    def test_plafond_de_telechargement_depasse_pendant_le_flux(self):
        cdp, bar, _ = self.poser(plafond=1000)
        cdp.evenement('Browser.downloadWillBegin', {'guid': 'g1', 'url': 'https://www.example.test/extrait.pdf?jeton=x', 'suggestedFilename': 'extrait.pdf'})
        cdp.evenement('Browser.downloadProgress', {'guid': 'g1', 'state': 'inProgress', 'receivedBytes': 500, 'totalBytes': 0})
        self.assertEqual(cdp.envoyes, [])
        cdp.evenement('Browser.downloadProgress', {'guid': 'g1', 'state': 'inProgress', 'receivedBytes': 1500, 'totalBytes': 0})
        self.assertEqual(cdp.envoyes, [('Browser.cancelDownload', {'guid': 'g1'}, None)])
        self.assertEqual(bar.annules, {'g1': 'plafond:1000'})
        cdp.evenement('Browser.downloadWillBegin', {'guid': 'g2', 'url': 'https://www.example.test/gros', 'suggestedFilename': 'gros.zip'})
        cdp.evenement('Browser.downloadProgress', {'guid': 'g2', 'state': 'inProgress', 'receivedBytes': 10, 'totalBytes': 5000})   # taille annoncée
        self.assertIn(('Browser.cancelDownload', {'guid': 'g2'}, None), cdp.envoyes)
        self.assertEqual(bar.telechargements['g1']['url'], 'https://www.example.test/extrait.pdf')   # origine sans paramètres
        self.assertEqual(len([e for e in cdp.drain() if e['method'] == 'Browser.downloadProgress']), 3)   # la séance voit aussi les événements

    def test_type_constate_par_la_signature(self):
        self.assertEqual(BR.verifier_type('extrait.pdf', b'%PDF-1.7 fictif')['type_divergent'], False)
        v = BR.verifier_type('conclusions.docx', b'%PDF-1.4 fictif')
        self.assertEqual((v['type_constate'], v['extension'], v['type_divergent']), ('pdf', '.docx', True))
        self.assertTrue(BR.verifier_type('facture.pdf', b'MZ\x90\x00')['executable'])
        self.assertTrue(BR.verifier_type('sans-extension', b'MZ\x90\x00')['type_divergent'])     # un exécutable est toujours signalé
        import io
        import zipfile
        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, 'w') as z:
            z.writestr('word/document.xml', '<w:document/>')
        self.assertEqual(BR.verifier_type('note.docx', tampon.getvalue())['type_constate'], 'docx')
        self.assertTrue(BR.verifier_type('note.xlsx', tampon.getvalue())['type_divergent'])
        self.assertEqual(BR.type_constate(b'\x00\x01\x02')[0], 'inconnu')

    def test_origines_et_ressources_reglees_par_le_cabinet(self):
        class Bureau:
            def __init__(self):
                self.v, self.journal = {}, []

            def settings(self, k, d=None):
                return self.v.get(k, d)

            def setting(self, k, v):
                self.v[k] = v

            def audit(self, *a):
                self.journal.append(a)
        d = Bureau()
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            BR.enregistrer_origines(d, 'martin@example.test', 'avocat', 'http://192.168.1.20:8080')
        out = BR.enregistrer_origines(d, 'admin@example.test', 'administrateur', 'http://192.168.1.20:8080/\nhttps://factures.example.test')
        self.assertEqual(out['origines'], ['http://192.168.1.20:8080', 'https://factures.example.test:443'])
        for mauvais in ('http://durand:x' + chr(64) + '192.168.1.20/', 'ftp://192.168.1.20', 'http://192.168.1.20/chemin', '192.168.1.0/24'):
            with self.assertRaisesRegex(Stop, 'origine_invalide'):
                BR.enregistrer_origines(d, 'admin@example.test', 'administrateur', mauvais)
        BR.enregistrer_ressources(d, 'martin@example.test', 'example.test : cdn-kervilac.invalid, https://static.zorval.invalid')
        for mauvais in ('example.test : 192.168.1.5', 'example.test : http://127.0.0.1:9', 'intranet : cdn.example.test'):
            with self.assertRaisesRegex(Stop, 'ressource_invalide'):
                BR.enregistrer_ressources(d, 'martin@example.test', mauvais)
        pol = BR.politique_mission(d, ['example.test'])
        self.assertEqual((pol.cabinet, pol.ressources), (('http://192.168.1.20:8080', 'https://factures.example.test:443'),
                                                          ('cdn-kervilac.invalid', 'https://static.zorval.invalid:443')))
        self.assertEqual(BR.politique_mission(d, ['infogreffe.fr']).ressources, ())               # ressources du seul site autorisé


# ================================================================================================ séance (page, navigateur et modèle simulés)
class Onglet(t73.FakeTab):
    """Page fictive avec identifiant d'onglet, champs secrets simulables et relevé des lectures de plan."""
    target = 'T1'
    secrets = {'mdp': False, 'code': False}
    lectures = []
    echec_clic = None

    def plan(self):
        Onglet.lectures.append(time.monotonic())
        return super().plan()

    def secrets_visibles(self):
        return dict(Onglet.secrets)

    def click(self, ref):
        t73.FakeTab.log.append(('click', ref))
        if Onglet.echec_clic:
            raise Stop(Onglet.echec_clic)


class Banc(t73.base.Base):
    _script = t73.Seance._script
    _wait_state = t73.Seance._wait_state

    def setUp(self):
        super().setUp()
        t73.FakeTab.log = []
        Onglet.secrets, Onglet.lectures, Onglet.echec_clic = {'mdp': False, 'code': False}, [], None
        self.mgr = nv.Manager(self.desk.c, browser_factory=FauxNavigateur)
        p = patch('agent.navigateur5673.Tab', Onglet)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._arret)

    def _arret(self):
        s = self.mgr.session
        if s is not None and s.state not in nv.FINALS:
            s.stop_flag = True
            s.event.set()
            if self.mgr.thread is not None:
                self.mgr.thread.join(5)


class Seance(Banc):
    def test_navigateur_toujours_sous_barriere_politique_selon_la_main(self):
        b = self.mgr._browser()
        self.assertIsNotNone(self.mgr.barriere)
        self.assertIs(b.cdp.barriere56118, self.mgr.barriere)
        self.assertEqual(self.mgr.politique_courante().etiquette, 'base')            # hors mission : politique de base
        with self._script([{'action': 'demander', 'texte': 'Connectez-vous', 'raison': 'connexion'}]):
            self.mgr.start(OWNER, 'Consulter un registre fictif', '')
            s = self._wait_state(('attente_avocat',))
            self.assertTrue(s.hold)                                                  # « demander » : la main est donnée
            self.assertEqual(self.mgr.politique_courante().etiquette, 'base')        # requêtes de l'avocat : politique de base
            s.hold = False
            self.assertEqual(self.mgr.politique_courante().etiquette, 'mission')     # l'agent agit : politique de la mission
            self.assertIn('infogreffe.fr', self.mgr.politique_courante().sites)
            s.hold = True
        # le dossier temporaire de la mission reçoit les téléchargements
        self.assertTrue(b.downloads.name.startswith('mission-'))
        self.assertIn(('Browser.setDownloadBehavior', {'behavior': 'allowAndName', 'downloadPath': str(b.downloads), 'eventsEnabled': True}, None),
                      b.cdp.commandes)

    def modele_puis(self, evenement, reponses):
        """Modèle simulé : au premier appel, la page déclenche ``evenement`` pendant la mission (politique de la mission active)."""
        suite = iter(reponses)
        etat = {'premier': True}

        def modele(m, d, s, p, l):
            if etat['premier']:
                etat['premier'] = False
                evenement()
            return next(suite)
        return patch.object(nv.Manager, '_ask_model', modele)

    def test_document_principal_bloque_question_avant_envoi_puis_rejoue(self):
        b = self.mgr._browser()
        b.cdp.evenement('Fetch.requestPaused', pause('r0', 'https://zorval.invalid/avant'), 'S1')
        self.assertEqual(b.cdp.decision('r0'), 'Fetch.continueRequest')               # hors mission : politique de base (site public)
        with self.modele_puis(lambda: b.cdp.evenement('Fetch.requestPaused', pause('r1', 'https://zorval.invalid/piege?ref=DOS-001'), 'S1'),
                              [{'action': 'attendre', 'raison': 'clic'}, {'action': 'terminer', 'raison': 'fin', 'resume': 'Page lue.'}]),                 patch('agent.navigateur5673.time.sleep', lambda x: None):
            out = self.mgr.start(OWNER, 'Consulter une page fictive', '')
            s = self._wait_state(('site_a_autoriser',))
            self.assertEqual(b.cdp.decision('r1'), 'Fetch.failRequest')                # pendant la mission : rien n'est parti
            self.assertIn('zorval.invalid', s.pending['question'])
            self.assertIn('AVANT son envoi', s.pending['description'])
            self.assertIn('ref=DOS-001', s.pending['adresse'])                           # adresse complète montrée (lot F3)
            self.assertEqual(t73.FakeTab.log, [])
            self.mgr.decide(out['id'], 'autoriser')
            self._wait_state(('termine',))
        self.assertEqual(t73.FakeTab.log, [('navigate', 'https://zorval.invalid/piege?ref=DOS-001')])   # rejouée après l'accord
        self.assertIn('zorval.invalid', self.mgr.session.sites_seance)
        self.assertIn('zorval.invalid', self.mgr.session.politique_reseau.sites)

    def test_document_principal_refuse_par_l_avocat_rien_ne_part(self):
        b = self.mgr._browser()
        derniers = []
        suite = iter([{'action': 'attendre', 'raison': 'clic'}, {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}])

        def modele(m, d, s, p, l):
            derniers.append(l)
            if len(derniers) == 1:
                b.cdp.evenement('Fetch.requestPaused', pause('r1', 'https://kervilac.invalid/'), 'S1')
            return next(suite)
        with patch.object(nv.Manager, '_ask_model', modele), patch('agent.navigateur5673.time.sleep', lambda x: None):
            out = self.mgr.start(OWNER, 'Consulter une page fictive', '')
            self._wait_state(('site_a_autoriser',))
            self.mgr.decide(out['id'], 'refuser')
            self._wait_state(('termine',))
        self.assertEqual(t73.FakeTab.log, [])
        self.assertEqual(b.cdp.decision('r1'), 'Fetch.failRequest')
        self.assertIn('jamais partie', derniers[1])
        self.assertNotIn('kervilac.invalid', self.mgr.session.sites_seance)

    def test_connexion_par_l_avocat_aucune_observation_ni_appel_au_modele(self):
        Onglet.secrets = {'mdp': True, 'code': False}
        appels = []
        with patch.object(nv.Manager, '_ask_model', lambda m, d, s, p, l: appels.append(l) or {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}):
            out = self.mgr.start(OWNER, 'Consulter un registre fictif', '')
            s = self._wait_state(('attente_avocat',))
            self.assertEqual(s.pending['question'], 'Connectez-vous dans le navigateur')
            self.assertTrue(s.hold and s.main_acquittee)                              # la main est donnée
            lu = len(Onglet.lectures)
            time.sleep(0.4)
            self.assertEqual((appels, len(Onglet.lectures)), ([], lu))                # rien observé, rien envoyé au modèle
            self.assertIn('ni frappe, ni code, ni cookie', s.pending['description'])
            self.mgr.decide(out['id'], 'reprendre')
            self._wait_state(('termine',))
        self.assertFalse(self.mgr.session.hold)
        self.assertEqual(appels, ['L’avocat s’est connecté lui-même dans le navigateur.'])   # une seule demande par site (pas de boucle)
        pas = json.loads(self.desk.db.execute('SELECT steps FROM nav5673_sessions WHERE id=?', (out['id'],)).fetchone()[0])
        self.assertIn('Connexion', [p['a'] for p in pas])

    def test_saisie_protegee_main_donnee_et_rien_saisi(self):
        with self._script([{'action': 'saisir', 'ref': 'e2', 'texte': 'secret-fictif', 'raison': 'connexion'},
                           {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            out = self.mgr.start(OWNER, 'Chercher la société KERVILAC', '')
            s = self._wait_state(('attente_avocat',))
            self.assertTrue(s.pending['question'].startswith('Connectez-vous dans le navigateur'))
            self.assertTrue(s.hold)
            self.mgr.decide(out['id'], 'reprendre')
            self._wait_state(('termine',))
        self.assertEqual(t73.FakeTab.log, [])
        self.assertNotIn('secret-fictif', json.dumps(self.mgr.session.steps, ensure_ascii=False))

    def test_boucle_sans_progres_a_reprendre_jamais_termine(self):
        with patch.object(nv.Manager, '_ask_model', lambda m, d, s, p, l: {'action': 'attendre', 'raison': 'lent'}), \
                patch('agent.navigateur5673.time.sleep', lambda x: None):
            out = self.mgr.start(OWNER, 'Tâche fictive bloquée', '')
            self._wait_state(('besoin_utilisateur',))
            self.mgr.decide(out['id'], 'reprendre')                                  # l'avocat laisse réessayer une fois
            s = self._wait_state(('limite_atteinte', 'termine', 'erreur'))
        self.assertEqual((s.state, s.motif), ('limite_atteinte', 'sans_progres'))
        self.assertIn('à reprendre', s.public()['motif_lisible'])

    def test_blocage_sans_reponse_a_reprendre(self):
        with patch.object(nv.Manager, '_ask_model', lambda m, d, s, p, l: {'action': 'attendre', 'raison': 'lent'}), \
                patch('agent.navigateur5673.time.sleep', lambda x: None), patch.object(nv, 'WAIT_SECONDS', 1):
            self.mgr.start(OWNER, 'Tâche fictive bloquée', '')
            s = self._wait_state(('limite_atteinte', 'termine', 'erreur'), timeout=15)
        self.assertEqual((s.state, s.motif), ('limite_atteinte', 'sans_progres'))

    def test_ecriture_au_resultat_incertain_jamais_rejouee(self):
        Onglet.echec_clic = 'navigateur_delai_depasse'
        with self._script([{'action': 'cliquer', 'ref': 'e1', 'raison': 'déposer'}, {'action': 'cliquer', 'ref': 'e1', 'raison': 'encore'},
                           {'action': 'terminer', 'raison': 'fin', 'resume': 'Dépôt fait.'}]):
            out = self.mgr.start(OWNER, 'Déposer la demande fictive DURAND', '')
            self._wait_state(('validation',))
            self.mgr.decide(out['id'], 'autoriser')
            s = self._wait_state(('a_verifier', 'termine', 'erreur'))
        self.assertEqual((s.state, s.motif), ('a_verifier', 'ecriture_incertaine'))
        self.assertEqual(t73.FakeTab.log, [('click', 'e1')])                         # une seule tentative, jamais rejouée
        self.assertIn('rien n’a été rejoué', s.summary)
        self.assertNotEqual(s.state, 'termine')

    def test_bornes_relues_compte_desactive_budget_atteint(self):
        from agent import comptes56108
        appels = {'n': 0}

        def compte(desk, owner, attendu=None):
            appels['n'] += 1
            if appels['n'] >= 2:
                raise Stop('compte_desactive')
            return {'owner': owner, 'role': None, 'profil': 'session'}
        with patch.object(comptes56108, 'compte_actuel', compte), \
                self._script([{'action': 'attendre', 'raison': 'lent'}] * 5), patch('agent.navigateur5673.time.sleep', lambda x: None):
            self.mgr.start(OWNER, 'Tâche fictive', '')
            s = self._wait_state(('erreur', 'termine', 'limite_atteinte'))
        self.assertEqual((s.state, s.error), ('erreur', 'compte_desactive'))
        self.assertIn('désactivé', s.public()['motif_lisible'])
        nv._MANAGER = None
        self.mgr = nv.Manager(self.desk.c, browser_factory=FauxNavigateur)
        with patch('agent.navigateur56109.choix', lambda c: {'provider': 'mistral'}), \
                patch('agent.ai_gateway.provider_registry', lambda c: {'mistral': {'type': 'mistral'}}), \
                patch('agent.budget5668.status', lambda d: [{'provider': 'mistral', 'exhausted': True}]), \
                self._script([{'action': 'attendre', 'raison': 'lent'}]):
            self.mgr.start(OWNER, 'Tâche fictive', '')
            s = self._wait_state(('erreur', 'termine', 'limite_atteinte'))
        self.assertEqual((s.state, s.motif), ('limite_atteinte', 'budget_atteint'))

    def test_accord_de_mission_relu_revoque_ou_expire(self):
        from agent import poste56109
        poste56109.ensure_schema(self.desk)
        maintenant = datetime.now(timezone.utc)
        for ident, etat, expire in (('acc-revoque', 'revoquee', maintenant + timedelta(hours=1)), ('acc-expire', 'active', maintenant - timedelta(minutes=1)),
                                    ('acc-ok', 'active', maintenant + timedelta(hours=1))):
            self.desk.db.execute('INSERT INTO poste56109_autorisations(id,mission,utilisateur,role,cabinet,poste,etat,expire,domaines,cle,cree_le,maj_le) '
                                 'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (ident, 'M1', OWNER, 'avocat', 'cab', 'poste', etat, expire.isoformat(),
                                                                     json.dumps(['kervilac.invalid']), 'k-' + ident, maintenant.isoformat(), maintenant.isoformat()))
        self.desk.db.commit()
        attendus = {'acc-revoque': ('erreur', 'accord_revoque'), 'acc-expire': ('limite_atteinte', 'accord_expire')}
        for ident, (etat, motif) in attendus.items():
            self.mgr = nv.Manager(self.desk.c, browser_factory=FauxNavigateur)
            with self._script([{'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
                self.mgr.start(OWNER, 'Tâche fictive', '', autorisation=ident)
                s = self._wait_state(('erreur', 'termine', 'limite_atteinte'))
            self.assertEqual((s.state, s.motif or s.error), (etat, motif), ident)
        self.mgr = nv.Manager(self.desk.c, browser_factory=FauxNavigateur)
        with self._script([{'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}]):
            self.mgr.start(OWNER, 'Tâche fictive', '', autorisation='acc-ok')
            s = self._wait_state(('erreur', 'termine', 'limite_atteinte'))
        self.assertEqual(s.state, 'termine')
        self.assertIn('kervilac.invalid', s.politique_reseau.sites)                  # domaines de l'accord dans la barrière

    def test_telechargement_annule_au_plafond_et_type_divergent_signale(self):
        import threading
        b = self.mgr._browser()
        pret = threading.Event()
        suite = iter([{'action': 'attendre', 'raison': 'téléchargement'}, {'action': 'terminer', 'raison': 'fin', 'resume': 'ok'}])

        def modele(m, d, s, p, l):
            pret.wait(5)                                         # les événements de téléchargement arrivent pendant la mission
            return next(suite)
        with patch.object(nv.Manager, '_ask_model', modele), \
                patch.object(nv.Manager, 'plafond_telechargement', lambda m: 1000), patch('agent.navigateur5673.time.sleep', lambda x: None), \
                patch('agent.cdp5673.telechargements_utilisateur', lambda: Path(self.desk.c['state_dir']) / 'Téléchargements simulés'):
            self.mgr.start(OWNER, 'Récupérer deux pièces fictives', '')
            fin = time.monotonic() + 5
            while not b.downloads.name.startswith('mission-') and time.monotonic() < fin:
                time.sleep(0.02)
            (b.downloads / 'g2').write_bytes(b'%PDF-1.4 pi\xc3\xa8ce fictive')
            b.cdp.evenement('Browser.downloadWillBegin', {'guid': 'g1', 'url': 'https://www.infogreffe.fr/gros.zip', 'suggestedFilename': 'gros.zip'})
            b.cdp.evenement('Browser.downloadProgress', {'guid': 'g1', 'state': 'inProgress', 'receivedBytes': 5000, 'totalBytes': 0})
            b.cdp.queue.append({'method': 'Browser.downloadProgress', 'params': {'guid': 'g1', 'state': 'canceled'}})
            b.cdp.evenement('Browser.downloadWillBegin', {'guid': 'g2', 'url': 'https://www.infogreffe.fr/acte.docx?t=1', 'suggestedFilename': 'acte.docx'})
            b.cdp.queue.append({'method': 'Browser.downloadProgress', 'params': {'guid': 'g2', 'state': 'completed'}})
            pret.set()
            s = self._wait_state(('termine', 'erreur'))
            self.mgr.thread.join(5)
        self.assertEqual(s.state, 'termine')
        self.assertIn(('Browser.cancelDownload', {'guid': 'g1'}, None), b.cdp.envoyes)
        notes = [p['d'] for p in s.steps]
        self.assertTrue(any('Annulé pendant le flux' in n for n in notes), notes)
        self.assertEqual(len(s.files), 1)
        f = s.files[0]
        self.assertEqual((f['type_constate'], f['extension'], f['type_divergent'], f['origine']),
                         ('pdf', '.docx', True, 'https://www.infogreffe.fr/acte.docx'))
        self.assertTrue(any('différent de l’extension' in n for n in notes))
        self.assertFalse(b.downloads.name.startswith('mission-'))                    # dossier de la mission rétabli à la fin


class Serveur(t73.base.Base):
    def test_sans_poste_message_poste_connecte(self):
        with patch.dict(os.environ, {'AXIORHUB_POSTE_HOME': ''}):
            self.assertFalse(nv.available())
            html = web5673.page_html(self.desk, '/p', {}, {})
            # 5.6.118 (lot K2) : sur le serveur, l'étape est confiée à un poste appairé ; sans poste, elle attend (rien n'est lancé ici).
            import io
            corps = json.dumps({'tache': 'Relever un texte fictif sur un site autorisé', 'site': 'ordalie'}).encode()
            env = {'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_X_AXIORHUB_USER': OWNER, 'REQUEST_METHOD': 'POST', 'HTTP_ORIGIN': 'https://serveur.example.test',
                   'HTTP_X_CSRF_TOKEN': 'x', 'CONTENT_LENGTH': str(len(corps)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(corps)}
            with self.assertRaisesRegex(Stop, 'navigateur_reserve_au_poste'):
                web5673.api(env, self.desk, {'origin': 'https://serveur.example.test', 'csrf': 'x', 'prefix': '/p'}, '/p', 'm5673/lancer', {}, 'POST')
        self.assertIn('Cette étape nécessite un poste connecté', html)
        from agent.messages5668 import MESSAGES
        self.assertIn('Cette étape nécessite un poste connecté', MESSAGES['navigateur_reserve_au_poste'])
        self.assertTrue(web5673.allowed('administrateur', 'origines'))
        self.assertFalse(web5673.allowed('avocat', 'origines'))
        self.assertTrue(web5673.allowed('avocat', 'ressources'))
        self.assertFalse(web5673.allowed('assistant', 'ressources'))

    def test_profil_du_navigateur_jamais_synchronise_ni_sauvegarde(self):
        racine = Path(nv.__file__).resolve().parent
        for f in racine.glob('sync56108*.py'):
            self.assertNotIn('navigateur5673', f.read_text(encoding='utf-8'), f.name)
        from agent import cdp5673
        self.assertIn("'--disable-sync'", inspect.getsource(cdp5673.Browser._lancer))
        from agent import sauvegarde5688
        self.assertIn('navigateur5673', sauvegarde5688.EXCLUS_DOSSIERS)
        self.assertTrue(str(nv.Manager(self.desk.c).profil()).startswith(str(Path(self.desk.c['state_dir']))))   # profil propre au poste

    def test_aucune_collecte_de_secret(self):
        src = inspect.getsource(nv) + inspect.getsource(BR)
        for interdit in ('Network.getCookies', 'Network.getAllCookies', 'Storage.getCookies', 'Page.captureScreenshot', 'Input.setInterceptDrags'):
            self.assertNotIn(interdit, src)
        self.assertNotIn('value', nv.SECRETS_JS)                                    # présence d'un champ seulement, jamais sa valeur
        self.assertIn("'handleAuthRequests': False", inspect.getsource(BR.Barriere._proteger))   # authentification HTTP : à l'avocat


if __name__ == '__main__':
    unittest.main()
