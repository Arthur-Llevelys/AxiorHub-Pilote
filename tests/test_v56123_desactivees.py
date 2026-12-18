"""5.6.123 : fonctions activées par défaut (décision de l'avocat du 17 décembre 2026) et tableau « Fonctions désactivées » de Paramètres.

Aucun réseau ; aucune garde levée (politique des données, pseudonymisation forcée, conditions d'activation des sources externes).
Données fictives (DURAND, MARTIN, DOS-001).
"""
import io
import json
import unittest

import test_agent as fixtures
from agent import desactivees56123 as D
from agent.desk import Desk

ADMIN, AVOCAT = ('cabinet', 'administrateur'), ('avocat.durand', 'avocat')
ORIGINE, JETON = 'https://pilote.example.test', 'jeton-csrf-fictif'


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)

    def ids(self, owner='cabinet'):
        return {x['id'] for x in D.lignes(self.desk, owner)}

    def poster(self, ident, qui=ADMIN):
        corps = json.dumps({'id': ident}).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'POST'}
        out = D.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', D.PREFIXE + 'activer', {}, 'POST')
        return out['status'][:3], json.loads(out['body'])


class Defauts(Base):
    def test_activees_par_defaut(self):
        from agent import (agenda520, accompagnement56120, courriels5696, decision56109, fraude56106, gmail5697, hybrid400, memoire5688,
                           socle56122, traduction56113, vision56106)
        d = self.desk
        self.assertTrue(agenda520.enabled(d))
        self.assertTrue(gmail5697.actif(d))
        self.assertTrue(gmail5697.repondre_a_tous(d))
        self.assertTrue(memoire5688.reglages(d)['modele'])
        self.assertEqual(decision56109.lire_reglage(d)['mode'], 'actif')
        self.assertTrue(courriels5696.active(d, 'avocat.durand'))
        self.assertTrue(accompagnement56120.actif(d))
        self.assertTrue(traduction56113.reglage(d)['actif'])
        self.assertTrue(vision56106.reglages_de(d.c['state_dir'])['lecture_auto_locale'])
        h = hybrid400.defaults()
        self.assertEqual((h['mode'], h['external_client_data_approved'], h['anonymize_external']), ('hybrid', True, True))   # pseudonymisation gardée
        for fid in ('accueil_administratif', 'navigateur', 'signature_electronique', 'reunions', 'agents', 'orchestrateur', 'complement_word',
                    'mcp', 'routage', 'mobile'):
            self.assertIn(fid, socle56122.SOCLE, fid)
        self.assertTrue(fraude56106 is not None)

    def test_sources_us_activees_seulement_si_les_conditions_sont_reunies(self):
        from agent import sources_us56117 as U
        self.assertFalse(U.actif(self.desk, U.P_HARVEY))                                  # aucune connexion testée : non activée
        self.assertEqual(U.prerequis(self.desk, U.P_DINGDUFF), 'dingduff_eligibilite_non_declaree')
        self.assertTrue(U.prerequis(self.desk, U.P_HARVEY))

    def test_finlex_cendoj_pages_officielles_admises(self):
        from agent import fonds_fi56122, legal_research
        for hote in ('poderjudicial.es', 'www.poderjudicial.es', 'finlex.fi', 'www.finlex.fi'):
            self.assertIn(hote, legal_research.OFFICIAL_HOSTS)
        self.assertIn('5.6.124', fonds_fi56122.SYNC_RAISON)


class Tableau(Base):
    def test_seulement_ce_qui_reste_eteint(self):
        ids = self.ids()
        self.assertFalse(ids & {'agenda_perso', 'repondre_a_tous', 'gmail', 'vue_pilote', 'organisation', 'accompagnement'})   # activées par défaut
        self.assertTrue({'finlex', 'cendoj', 'pilotage_poste', 'appels_avocat', 'bland', 'meteo'} <= ids)                   # à activer ou à configurer
        html = D.section_html(self.desk, '/p', *ADMIN)
        self.assertIn('Fonctions désactivées', html)
        self.assertNotIn('Prévu en 5.6.124', html)                                       # 5.6.124 : tout le prévu est livré
        self.assertIn('>Configurer</a>', html)
        self.assertNotIn('innerHTML', (D.__file__.replace('desactivees56123.py', 'static/v56123-desactivees.js') and
                                       open(D.__file__.replace('desactivees56123.py', 'static/v56123-desactivees.js'), encoding='utf-8').read()))

    def test_activer_un_reglage_du_cabinet(self):
        self.desk.setting('agenda520:edit_personal', False)
        self.assertIn('agenda_perso', self.ids())
        self.assertIn('data-d123-activer="agenda_perso"', D.section_html(self.desk, '/p', *ADMIN))
        self.assertEqual(self.poster('agenda_perso', AVOCAT)[0], '403')                     # un réglage du cabinet : administrateur
        st, d = self.poster('agenda_perso')
        self.assertEqual(st, '200')
        self.assertTrue(self.desk.settings('agenda520:edit_personal', None))
        self.assertNotIn('agenda_perso', self.ids())
        self.assertEqual(self.poster('bland')[1]['error'], 'fonction_a_configurer')
        self.assertEqual(self.poster('inconnue')[1]['error'], 'fonction_inconnue')

    def test_reglage_personnel_et_dictionnaire_revise(self):
        self.desk.setting('details56115:compte:avocat.durand', False)
        self.assertIn('details_techniques', self.ids('avocat.durand'))
        self.assertEqual(self.poster('details_techniques', AVOCAT)[0], '200')              # chacun pour soi
        self.assertNotIn('details_techniques', self.ids('avocat.durand'))
        self.desk.setting('espace_client56120:reglages', {'actif': False, 'revision': 3})
        self.assertEqual(self.poster('espace_client')[0], '200')
        self.assertEqual(self.desk.settings('espace_client56120:reglages'), {'actif': True, 'revision': 4})

    def test_fonctions_cachees_par_le_socle(self):
        from agent import socle56122
        socle56122.initialiser(self.desk.c) if hasattr(socle56122, 'initialiser') else None
        if socle56122.lire(self.desk.c).get('mode') != 'socle':
            socle56122.enregistrer(self.desk.c, 'administrateur', {'mode': 'socle'})
        cachees = {i for i in self.ids() if i.startswith('socle:')}
        self.assertTrue(cachees)
        self.assertNotIn('socle:navigateur', cachees)                                      # dans le socle depuis la 5.6.123
        cible = sorted(cachees)[0]
        self.assertEqual(self.poster(cible)[0], '200')
        self.assertNotIn(cible, self.ids())


if __name__ == '__main__':
    unittest.main()
