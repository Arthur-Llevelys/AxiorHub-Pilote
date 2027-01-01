"""5.6.135 — travail complet avec une IA externe : plafond, tri local des confidences, dernier contrôle avant envoi. Services fictifs, aucun réseau."""
import json
import unittest
from unittest.mock import patch

from agent import approfondi133 as A, budget_ledger5689 as B, externe135 as E, integration, intelligence134 as I
from agent.common import Stop
from agent.index import DocumentIndex
from agent.model import Model, routed_config
import test_v540

MID = 'DOS-001'
FACTURE = 'Facture n° 12 de la société Vernaudon du 3 mars 2026 : réfection de la toiture, 10 000,00 euros. ' + 'Prestation conforme au devis signé. ' * 30
NOTE = 'Les travaux ont été réceptionnés avec réserves le 20 mars 2026. Le client ne veut pas dépasser 6 000 euros. Il a perdu le courriel où il signalait les fuites.'
DEMANDE = 'Rédige une lettre à la société Vernaudon pour contester sa facture du 3 mars 2026.'
SECRETS = ('6 000', 'dépasser', 'perdu le courriel')


class Service(test_v540.FakeHTTP):
    """L'IA locale trie ; l'IA externe écrit et répond « {} » à chaque relevé."""
    tri = {'communicables': [1], 'consignes': []}

    def json(self, method, path, payload=None):
        dit = json.dumps(payload or {}, ensure_ascii=False)
        if path == '/api/chat':
            test_v540.FakeHTTP.calls.append((self.base, method, path))
            test_v540.FakeHTTP.payloads.append((path, payload))
            return {'done': True, 'message': {'content': json.dumps(Service.tri) if 'communicables' in dit else '{}'}}
        if path == '/chat/completions':
            test_v540.FakeHTTP.answer = json.dumps({'answer': 'Réponse en un seul passage.', 'source_ids': [], 'limits': [], 'proposed_actions': []}) if 'proposed_actions' in dit else '{}' if 'json_schema' in dit or 'json_object' in dit or 'schéma' in dit else 'Madame, Monsieur,\n\nNous contestons votre facture du 3 mars 2026.\n\nVeuillez agréer nos salutations.'
        return super().json(method, path, payload)


class Externe(unittest.TestCase):
    setUp0, route_all = test_v540.External.setUp, test_v540.External.route_all

    def setUp(self):
        self.setUp0()
        for cible, par in (('agent.model.HTTP', Service), ('agent.confidentialite56122.garde', lambda *a, **k: {}), ('agent.dav.DAV', unittest.mock.MagicMock())):
            p = patch(cible, par)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.d.db.close)
        Service.tri = {'communicables': [1], 'consignes': []}
        self.route_all('openai', 'gpt-5')
        with DocumentIndex(self.f.c['state_dir']).db as db:
            for nom, texte in (('Facture Vernaudon.pdf', FACTURE), ('Note entretien client.docx', NOTE)):
                db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (MID, '/Dossiers/DEMO/' + nom, 'e2', '2026-09-02', texte, ''))
        db.close()
        idx = DocumentIndex(self.f.c['state_dir'])
        for nom, texte in (('Facture Vernaudon.pdf', FACTURE), ('Note entretien client.docx', NOTE)):
            idx.put_source(MID, '/Dossiers/DEMO/' + nom, texte, 'e2', '2026-09-02')
        idx.db.commit()
        idx.db.close()

    def sortis(self):
        return [json.dumps(p, ensure_ascii=False) for chemin, p in test_v540.FakeHTTP.payloads if chemin == '/chat/completions']

    def poser(self, question=DEMANDE):
        r = integration.submit_question(self.d, question, MID)
        ligne = self.d.db.execute('SELECT args FROM jobs WHERE id=?', (r['job_id'],)).fetchone()
        integration.answer_question(self.d, json.loads(ligne['args']))
        return r['thread_id']

    def fil(self, fil):
        return [x['content'] for x in self.d.db.execute("SELECT content FROM assistant_messages WHERE thread_id=? AND role='assistant' ORDER BY id", (fil,))]

    def travail(self):
        x = self.d.db.execute("SELECT args FROM jobs WHERE kind='travail133' ORDER BY id DESC LIMIT 1").fetchone()
        return json.loads(x['args']) if x else None

    def executer(self):
        with patch('agent.ordalie56113.ranger_fichier', lambda *a, **k: {'chemin': '/x'}):
            return A.executer(self.d, self.travail())


class Lancement(Externe):
    def test_sans_plafond_rien_n_est_lance_et_c_est_dit_une_fois(self):
        fil = self.poser()
        self.assertIsNone(self.travail())
        self.assertIn(E.MESSAGES['sans_plafond'], self.fil(fil)[0])
        self.assertNotIn(E.MESSAGES['sans_plafond'], self.fil(self.poser())[0])

    def test_plafond_fixe_le_cout_est_annonce_avant(self):
        self.d.setting(E.PLAFOND, 5)
        fil = self.poser()
        self.assertIsNotNone(self.travail())
        self.assertIn('plafond réglé à 5,00 $', self.fil(fil)[0])
        self.assertEqual(self.sortis(), [])

    def test_trop_cher_rien_ne_part(self):
        self.d.setting(E.PLAFOND, .01)
        fil = self.poser()
        self.assertIsNone(self.travail())
        self.assertIn('je ne l’ai pas lancé', self.fil(fil)[0])
        self.assertEqual(self.sortis(), [])

    def test_confidence_dans_la_phrase_de_la_demande(self):
        self.d.setting(E.PLAFOND, 5)
        fil = self.poser('Rédige une lettre à la société Vernaudon en sachant que notre plafond est de 6 000 euros.')
        self.assertEqual(self.fil(fil)[0], E.MESSAGES['confidence'])
        self.assertEqual(self.sortis(), [])

    def test_l_ia_choisie_pour_la_question_fait_aussi_le_travail_de_fond(self):
        self.d.setting(E.PLAFOND, 5)
        with patch.object(A, '_caracteres', return_value=1000):
            fil = integration.submit_question(self.d, DEMANDE, MID)
            x = self.d.db.execute('SELECT id FROM assistant_messages ORDER BY id DESC LIMIT 1').fetchone()
            A.depuis_l_agent(self.d, {'matter': MID, 'mission_id': 'm-7'}, routed_config(self.f.c, 'assistant'), MID, fil['thread_id'], x['id'], DEMANDE)
        self.assertEqual(self.travail()['forcages134'], 'm-7')


class Travail(Externe):
    def test_de_bout_en_bout_aucune_confidence_ne_sort(self):
        self.d.setting(E.PLAFOND, 5)
        fil = self.poser(DEMANDE + ' Le client accepterait 5 500 euros au maximum.')
        self.assertEqual(self.executer()['status'], 'done')
        envois = self.sortis()
        self.assertGreater(len(envois), 3)
        for dit in envois:
            for tu in (*SECRETS, '5 500'):
                self.assertNotIn(tu, dit)
        rendu = self.fil(fil)[-1]
        self.assertIn('Nous contestons votre facture', rendu)
        self.assertIn('Gardé au cabinet', rendu)
        self.assertIn('6 000 euros', rendu)      # montré à l'avocat, jamais envoyé
        self.assertTrue(any('communicables' in json.dumps(p, ensure_ascii=False) for c, p in test_v540.FakeHTTP.payloads if c == '/api/chat'))

    def test_le_courriel_du_client_au_cabinet_est_trie_lui_aussi(self):
        """Rien, dans son titre, ne dit qu'il est confidentiel : il était transmis en entier."""
        courriel = {'id': 'P2', 'source': 's2', 'titre': 'Courriel de la cliente', 'texte': 'De : Rose Lambert <rose@courrier.test>\nÀ : cabinet@avocat.test\n\nMaître,\n\nLe toit fuit depuis mars. J’ai signé sans lire le devis.'}
        facture = {'id': 'P1', 'source': 's1', 'titre': 'Facture Vernaudon', 'texte': FACTURE}
        ouverte = {'id': 'C1', 'source': 's2', 'titre': 'Faits indiqués par le client', 'texte': 'Le toit fuit depuis mars.', 'ouverte': True}
        lu = '\n'.join(p['titre'] + p['texte'] for p in A._visibles([facture, courriel], {'visibles': [facture, ouverte]}, DEMANDE))
        self.assertIn('Le toit fuit', lu)
        self.assertIn('10 000,00', lu)
        for tu in ('sans lire', 'rose@', 'Courriel'):
            self.assertNotIn(tu, lu)

    def test_ia_locale_absente_toutes_les_notes_restent(self):
        self.d.setting(E.PLAFOND, 5)
        fil = self.poser()
        with patch.object(E, 'ia_locale', return_value=None):
            self.executer()
        for dit in self.sortis():
            self.assertNotIn('réceptionnés avec réserves', dit)
        self.assertIn(E.MESSAGES['sans_tri'], self.fil(fil)[-1])

    def test_l_ia_locale_ne_peut_pas_ouvrir_un_plafond(self):
        self.d.setting(E.PLAFOND, 5)
        Service.tri = {'communicables': [1, 2, 3], 'consignes': []}
        self.poser()
        self.executer()
        for dit in self.sortis():
            self.assertNotIn('6 000', dit)

    def test_plafond_atteint_le_travail_s_arrete_et_ne_rend_pas_de_texte(self):
        self.d.setting(E.PLAFOND, 5)
        fil = self.poser()
        with patch.object(E, 'plafond_du_travail', return_value=('travail133:x', .000001)):
            self.assertEqual(self.executer()['status'], 'echec')
        self.assertEqual(self.fil(fil)[-1], E.MESSAGES['arret_plafond'])
        self.assertEqual(self.sortis(), [])

    def test_plafond_retire_entre_temps(self):
        self.d.setting(E.PLAFOND, 5)
        self.poser()
        self.d.setting(E.PLAFOND, None)
        self.assertEqual(self.executer()['motif'], 'externe135_non_permis')
        self.assertEqual(self.sortis(), [])

    def test_la_depense_est_cumulee_sur_le_travail(self):
        cfg = routed_config(self.f.c, 'assistant')
        self.d.setting(E.PLAFOND, 5)
        with E.cadre(self.d, cfg, 'travail133:f:1'):
            Model(cfg).complete([{'role': 'user', 'content': 'Un.'}])
            Model(cfg).complete([{'role': 'user', 'content': 'Deux.'}])
        db = B.connect(self.f.c['state_dir'])
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT count(*) FROM budget_reservations5689 WHERE mission_id='travail133:f:1'").fetchone()[0], 2)
        self.assertIsNone(E.plafond_du_travail())


class DernierControle(Externe):
    def test_un_message_qui_porte_une_phrase_gardee_ne_part_pas(self):
        cfg = routed_config(self.f.c, 'assistant')
        self.d.setting(E.PLAFOND, 5)
        with E.cadre(self.d, cfg, 'k'), self.assertRaisesRegex(Stop, 'externe135_confidence'):
            E.retenir(['Le client ne veut pas dépasser 6 000 euros.'])
            Model(cfg).complete([{'role': 'user', 'content': 'Contexte : le client ne veut pas\ndépasser 6 000 euros, merci.'}])
        self.assertEqual(self.sortis(), [])

    def test_un_travail_local_ne_sort_pas_meme_par_un_relais(self):
        externe = routed_config(self.f.c, 'assistant')
        with E.cadre(self.d, {'model': 'muse', 'url': 'http://127.0.0.1:11434'}, 'k'), self.assertRaisesRegex(Stop, 'externe135_interdit'):
            Model(externe).complete([{'role': 'user', 'content': 'Bonjour.'}])
        self.assertEqual(self.sortis(), [])
        self.assertEqual(E.sans_relais({'model': 'muse', 'secours': {'candidates': []}, 'hybrid_external': {}}), {'model': 'muse'})

    def test_hors_d_un_travail_complet_rien_ne_change(self):
        Model(routed_config(self.f.c, 'assistant')).complete([{'role': 'user', 'content': 'Bonjour.'}])
        self.assertEqual(len(self.sortis()), 1)


class Regles(unittest.TestCase):
    def test_consigne_separee_de_ses_confidences(self):
        dite, gardees, melee = E.consigne('Rédige une lettre au bailleur. Notre plafond est de 6 000 euros. Demande la restitution du dépôt.')
        self.assertEqual((dite, gardees, melee), ('Rédige une lettre au bailleur.\nDemande la restitution du dépôt.', ['Notre plafond est de 6 000 euros.'], False))
        self.assertEqual(E.consigne('Rédige une lettre au bailleur.'), ('Rédige une lettre au bailleur.', [], False))

    def test_saisie_du_plafond(self):
        self.assertEqual([E.lire_plafond(x) for x in ('', '2,5', '3 $', '10')], [None, 2.5, 3.0, 10.0])
        for faux in ('abc', '0', '-1', '900', 'nan', 'inf'):
            with self.assertRaises(Stop, msg=faux):
                E.lire_plafond(faux)

    def test_les_pieces_tiennent_dans_le_plafond_d_une_requete(self):
        cfg = {'input_usd_per_million': 5, 'output_usd_per_million': 25, 'per_request_budget_usd': .35}
        libre = E.place(cfg, 90_000)
        self.assertLess(libre, 53_001)
        self.assertLess(((libre + 15_000) * 1.1 / 2 * 5 + 9_000 * 25) / 1e6, .351)


class Reglage(Externe):
    def test_l_ecran_et_l_enregistrement(self):
        self.assertIn('name="plafond"', I.section_html(self.d, '', 'administrateur'))
        I.regler(self.d, 'administrateur', {'mode': 'auto', 'plafond': '2,50'})
        self.assertEqual(E.plafond(self.d), 2.5)
        I.regler(self.d, 'administrateur', {'mode': 'rapide'})      # une page ouverte avant la mise à jour n'efface pas le plafond
        self.assertEqual(E.plafond(self.d), 2.5)
        with self.assertRaises(Stop):
            I.regler(self.d, 'administrateur', {'mode': 'auto', 'plafond': 'beaucoup'})
        I.regler(self.d, 'administrateur', {'mode': 'auto', 'plafond': ''})
        self.assertIsNone(E.plafond(self.d))


del Externe

if __name__ == '__main__':
    unittest.main()
