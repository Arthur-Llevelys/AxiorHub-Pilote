"""5.6.124 (lots 2 et 3) : pilotage de l'ordinateur activé (réglage par personne, arrêt d'urgence du cabinet) et vue en direct du
navigateur supervisé (jeton court, gestes seulement quand la main est acquittée, jamais dans un champ secret). Aucun navigateur ni
processus réel : adaptateurs et protocole simulés.
"""
import base64
import unittest
from unittest.mock import patch

from agent import pilotage56124 as PI, poste56123, vue_directe56124 as V
from agent.common import Stop
from agent.desk import Desk

AVOCATE = 'avocate@example.test'


class Base(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)


class Pilotage(Base):
    def test_desactive_par_defaut_puis_arret_d_urgence(self):
        self.assertFalse(PI.actif(self.d, AVOCATE))
        PI.regler(self.d, AVOCATE, True)
        self.assertTrue(PI.actif(self.d, AVOCATE))
        with patch('agent.pilotage56124.fermer_panneaux', return_value=1):
            self.assertIn('Arrêt d’urgence', PI.arret_urgence(self.d, 'assistant@example.test')['message'])
        self.assertFalse(PI.actif(self.d, AVOCATE))                  # pour tout le cabinet, réglage personnel gardé
        with self.assertRaisesRegex(Stop, 'pilotage124_admin_requis'):
            PI.lever_arret(self.d, AVOCATE, 'avocat')
        PI.lever_arret(self.d, 'admin@example.test', 'administrateur')
        self.assertTrue(PI.actif(self.d, AVOCATE))

    def test_la_seance_s_arrete_au_geste_suivant(self):
        PI.regler(self.d, AVOCATE, True)

        class Faux:
            def observer(self, c):
                return {'page': 1}

            def agir(self, c, g):
                pass

            def stop(self):
                pass
        s = poste56123.Session(Faux(), poste56123.Cible('1', '2', 'Suivant', 'suivant'), {'suivant'}, lambda x: None,
                               lambda: PI.actif(self.d, AVOCATE), consentement=True)
        s._ok()
        with patch('agent.pilotage56124.fermer_panneaux', return_value=0):
            PI.arret_urgence(self.d, AVOCATE)
        with self.assertRaisesRegex(Stop, 'poste_arrete'):         # relu hors de la boucle du modèle, à chaque geste
            s._ok()

    def test_ouverture_sur_le_poste_seulement(self):
        with self.assertRaisesRegex(Stop, 'pilotage124_poste_requis'):
            PI.ouvrir(self.d, AVOCATE, 'avocat', local=False)
        with self.assertRaisesRegex(Stop, 'pilotage124_desactive'):
            PI.ouvrir(self.d, AVOCATE, 'avocat', local=True)
        PI.regler(self.d, AVOCATE, True)

        class Proc:
            pid = 4242
        with patch('agent.pilotage56124._config_poste', return_value='C:/fictif/config.json'), \
                patch('agent.pilotage56124.subprocess.Popen', return_value=Proc()) as popen:
            PI.ouvrir(self.d, AVOCATE, 'avocat', local=True)
        args, kw = popen.call_args
        self.assertTrue(args[0][1].endswith('pilotage_fenetre56124.py'))
        self.assertEqual(kw['env']['AXIORHUB_PILOTAGE_PERSONNE'], AVOCATE)
        self.assertEqual(PI._pids(self.d), [4242])
        with patch('agent.pilotage56124.subprocess.run') as run, patch('agent.pilotage56124.os.kill') as kill:
            self.assertEqual(PI.fermer_panneaux(self.d), 1)
            self.assertTrue(run.called or kill.called)
        self.assertEqual(PI._pids(self.d), [])


class CDP:
    def __init__(self):
        self.envois, self.hooks = [], {}

    def brancher(self, methodes, rappel, garder=False):
        for m in methodes:
            self.hooks[m] = rappel

    def send(self, m, p=None, session=None, timeout=30):
        self.envois.append((m, p, session))
        return {}

    def envoyer(self, m, p=None, session=None):
        self.envois.append((m, p, session))


class Onglet:
    def __init__(self, secret=False):
        self.cdp, self.session, self.secret = CDP(), 'S1', secret

    def evaluate(self, expression, timeout=20):
        return self.secret if 'activeElement' in expression else 'texte choisi'


class Seance:
    def __init__(self, hold=True):
        self.id, self.owner, self.hold, self.main_acquittee = 'seance1', AVOCATE, hold, hold


class Gestionnaire:
    def __init__(self, hold=True, secret=False):
        self.session = Seance(hold)
        self.ecran124 = V.Ecran()
        self.onglet = Onglet(secret)
        self.ecran124.suivre(self.onglet)


class Vue(unittest.TestCase):
    def setUp(self):
        V.oublier()
        self.addCleanup(V.oublier)

    def image(self, g, session='S1'):
        g.onglet.cdp.hooks['Page.screencastFrame']({'sessionId': session, 'params': {
            'data': base64.b64encode(b'\xff\xd8JPEG').decode(), 'sessionId': 7, 'metadata': {'deviceWidth': 1000, 'deviceHeight': 500}}})

    def test_diffusion_a_la_demande_et_jeton_lie(self):
        g = Gestionnaire()
        j = V.ouvrir(g, 'seance1', AVOCATE, 'avocat')['jeton']
        with self.assertRaisesRegex(Stop, 'vue124_pas_d_image'):
            V.image(g, 'seance1', AVOCATE, 'avocat', j)              # première lecture : la diffusion démarre
        self.assertEqual(g.onglet.cdp.envois[0][0], 'Page.startScreencast')
        self.image(g, session='AUTRE')                               # image d'un autre onglet : ignorée
        self.image(g)
        donnees, numero, _meta = V.image(g, 'seance1', AVOCATE, 'avocat', j)
        self.assertEqual((donnees, numero), (b'\xff\xd8JPEG', 1))
        self.assertIn(('Page.screencastFrameAck', {'sessionId': 7}, 'S1'), g.onglet.cdp.envois)
        with self.assertRaisesRegex(Stop, 'vue124_aucune_seance'):
            V.image(g, 'seance1', 'autre@example.test', 'avocat', j)   # autre personne
        with self.assertRaisesRegex(Stop, 'vue124_jeton_invalide'):
            V.image(g, 'seance1', AVOCATE, 'avocat', 'faux')

    def test_gestes_seulement_avec_la_main(self):
        g = Gestionnaire(hold=False)
        j = V.ouvrir(g, 'seance1', AVOCATE, 'avocat')['jeton']
        with self.assertRaisesRegex(Stop, 'vue124_main_requise'):
            V.geste(g, 'seance1', AVOCATE, 'avocat', j, {'type': 'clic', 'x': 0.5, 'y': 0.5})
        g.session.hold = g.session.main_acquittee = True
        g.ecran124.lire()
        self.image(g)
        V.geste(g, 'seance1', AVOCATE, 'avocat', j, {'type': 'clic', 'x': 0.5, 'y': 0.2})
        clics = [p for m, p, _s in g.onglet.cdp.envois if m == 'Input.dispatchMouseEvent']
        self.assertEqual((clics[0]['x'], clics[0]['y'], clics[0]['type']), (500.0, 100.0, 'mousePressed'))
        with self.assertRaisesRegex(Stop, 'vue124_geste_invalide'):
            V.geste(g, 'seance1', AVOCATE, 'avocat', j, {'type': 'clic', 'x': 2, 'y': 0})
        self.assertEqual(V.geste(g, 'seance1', AVOCATE, 'avocat', j, {'type': 'copier'})['texte'], 'texte choisi')

    def test_jamais_dans_un_champ_secret(self):
        g = Gestionnaire(secret=True)
        j = V.ouvrir(g, 'seance1', AVOCATE, 'avocat')['jeton']
        g.ecran124.lire()
        with self.assertRaisesRegex(Stop, 'vue124_champ_secret'):
            V.geste(g, 'seance1', AVOCATE, 'avocat', j, {'type': 'coller', 'texte': 'mot-de-passe-fictif'})
        self.assertFalse([m for m, _p, _s in g.onglet.cdp.envois if m == 'Input.insertText'])

    def test_routes_de_la_vue(self):
        from agent import web5673
        for r in ('vue', 'vue/image', 'vue/geste'):
            self.assertTrue(web5673.allowed('avocat', r))
        self.assertIn('Voir en direct', web5673.vue124_html('/p'))


if __name__ == '__main__':
    unittest.main()
