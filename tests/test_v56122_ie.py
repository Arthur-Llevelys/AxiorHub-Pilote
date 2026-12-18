"""5.6.122 (lot IE) : IA externe — niveau de confidentialité de la demande, niveau admis par le fournisseur, garde au point d'envoi,
relevé sans copie du texte par défaut, section des Paramètres.

Données fictives (DUPONT, MARTIN, DURAND, example.test). Aucun appel réseau : le faux fournisseur écoute sur la boucle locale et toute
résolution de nom hors de la boucle locale est refusée (module ``test_v56121_ps``).
"""
from datetime import timedelta
import json
import unittest

from agent import confidentialite56122 as IE, releve56121 as RL
from agent.common import Stop
import test_v56121_ps as tps

EXEMPLE_NOTE = ('Notre cliente Mme [PERSONNE_1] ([COURRIEL_1]) accepte de transiger jusqu’à 185 000 euros. Ne jamais révéler ce plafond à '
                'l’adversaire. Elle a reçu le 7 avril 2025 le seul hôtel flottant de la commune.')
EXEMPLE_AVOCAT = ('La société [SOCIETE_1] réclame 250 000 € à mon client [SOCIETE_2]. Mon client accepte de verser 185 000 € au maximum. '
                  'L’adversaire ignore que mon client rencontre des difficultés de trésorerie et qu’une expertise judiciaire pourrait établir sa '
                  'responsabilité. Prépare une stratégie de négociation et un projet de courrier confidentiel.')
FICHE = {'entrainement': True, 'conditions': True, 'dpa': True, 'conservation': True, 'pseudonymisation': True}


def msg(texte):
    return [{'role': 'system', 'content': 'Tu es un assistant juridique.'}, {'role': 'user', 'content': texte}]


class Niveaux(unittest.TestCase):
    def test_exemple_de_la_note_niveau_4_avec_indice_rare(self):
        b = IE.niveau_demande(msg(EXEMPLE_NOTE), {'PERSONNE': 1, 'COURRIEL': 1})
        self.assertEqual(b['niveau'], 4)
        libelles = {l for _n, l, _x in b['motifs']}
        self.assertIn('Montant maximal accepté par le client', libelles)
        self.assertIn('Consigne de confidentialité', libelles)
        self.assertIn('Indice rare permettant une identification indirecte', libelles)
        self.assertIn('hôtel flottant', b['indices_rares'][0])

    def test_exemple_de_l_avocat_strategie_transactionnelle(self):
        b = IE.niveau_demande(msg(EXEMPLE_AVOCAT), {'SOCIETE': 2})
        self.assertEqual(b['niveau'], 4)
        libelles = {l for _n, l, _x in b['motifs']}
        for attendu in ('Montant maximal accepté par le client', 'Information ignorée de l’adversaire', 'Situation financière confidentielle du client',
                        'Risque de responsabilité du client'):
            self.assertIn(attendu, libelles)

    def test_demandes_generales_et_dossier_ordinaire(self):
        self.assertEqual(IE.niveau_demande(msg('Quelles sont les conditions du référé-expertise ?'), {}, finalite='recherche')['niveau'], 1)
        self.assertEqual(IE.niveau_demande(msg('Propose une structure de lettre de négociation amiable.'), {})['niveau'], 2)
        # une clause de plafond de responsabilité n'est pas un plafond de transaction
        b = IE.niveau_demande(msg('Relis la clause : la responsabilité de [SOCIETE_1] est plafonnée au prix payé.'), {'SOCIETE': 1})
        self.assertEqual(b['niveau'], 3)

    def test_donnees_sensibles_seulement_dans_un_dossier(self):
        texte = 'Le certificat médical de [PERSONNE_1] mentionne une pathologie chronique.'
        self.assertEqual(IE.niveau_demande(msg(texte), {'PERSONNE': 1})['niveau'], 5)
        self.assertLess(IE.niveau_demande(msg('Que doit contenir un certificat médical pour l’AAH ?'), {})['niveau'], 5)


class Plafonds(unittest.TestCase):
    def regl(self, **fiches):
        r = IE.defauts()
        r['fiches'] = fiches
        return r

    def test_plafonds_selon_la_fiche(self):
        self.assertEqual(IE.plafond({'provider_type': 'ollama'})[0], 5)
        self.assertEqual(IE.plafond({'provider_type': 'chatgpt', 'provider_id': 'c', 'external_data_allowed': True}, self.regl(c=dict(FICHE)))[0], 2)
        self.assertEqual(IE.plafond({'provider_type': 'chatgpt', 'provider_id': 'c'}, self.regl(c=dict(FICHE, offre='business')))[0], 3)
        self.assertEqual(IE.plafond({'provider_type': 'mistral', 'provider_id': 'm', 'external_data_allowed': True}, self.regl())[0], 3)
        self.assertEqual(IE.plafond({'provider_type': 'mistral', 'provider_id': 'm'}, self.regl())[0], 2)
        self.assertEqual(IE.plafond({'provider_type': 'mistral', 'provider_id': 'm'}, self.regl(m=dict(FICHE)))[0], 3)
        complet = dict(FICHE, zdr=True, localisation=True, bascule=True)
        self.assertEqual(IE.plafond({'provider_type': 'mistral', 'provider_id': 'm'}, self.regl(m=complet))[0], 4)
        self.assertEqual(IE.plafond({'provider_type': 'openrouter', 'provider_id': 'o'}, self.regl(o=complet))[0], 3)

    def test_garde_refuse_sans_rien_retirer(self):
        cfg = {'provider_type': 'mistral', 'provider_id': 'm', 'external_data_allowed': True, 'state_dir': ''}
        with self.assertRaises(IE.NiveauInsuffisant) as ctx:
            IE.garde(cfg, msg(EXEMPLE_NOTE), {'PERSONNE': 1})
        d = ctx.exception.detail
        self.assertEqual((str(ctx.exception), d['niveau'], d['plafond']), ('confidentialite_niveau_insuffisant', 4, 3))
        self.assertEqual(len(d['choix']), 4)
        self.assertIn('Rien n’a été transmis', d['avertissement'])
        self.assertTrue(any(m['libelle'] == 'Montant maximal accepté par le client' for m in d['motifs']))
        self.assertEqual(IE.garde(cfg, msg('Relis la clause de [SOCIETE_1].'), {'SOCIETE': 1})['niveau'], 3)


class EnvoiReel(tps.FournisseursPS1):
    """Même banc que le relevé « ce qui part » (faux fournisseur sur la boucle locale)."""
    TYPES = ()

    def test_plafond_refuse_rien_ne_part_puis_fiche_complete_autorise(self):
        self.d.setting('confidentialite56122', {'fiches': {'openai': dict(FICHE)}})
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('openai', msg('Pour [DOSSIER] DOS-001 : ' + EXEMPLE_AVOCAT.replace('[SOCIETE_1]', 'DUPONT').replace('[SOCIETE_2]', 'MARTIN')))
        self.assertEqual(self.emis(), [])
        self.d.setting('confidentialite56122', {'fiches': {'openai': dict(FICHE, zdr=True, localisation=True, bascule=True)}})
        self.appeler('openai', msg(EXEMPLE_AVOCAT.replace('[SOCIETE_1]', 'DUPONT').replace('[SOCIETE_2]', 'MARTIN')))
        envoye = self.emis()[0].decode('utf-8')
        # 5.6.124 (décision de l'avocat du 17 décembre 2026) : le montant part masqué ([MONTANT_n], rétabli dans la réponse), jamais retiré
        self.assertNotIn('185 000', envoye)
        self.assertIn('[MONTANT_', envoye)
        self.assertNotIn('DUPONT', envoye)                    # identités toujours pseudonymisées

    def test_abonnement_personnel_questions_generales_seulement(self):
        self.d.setting('confidentialite56122', {})
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('chatgpt', msg('Résume la situation de Paul DURAND.'))
        self.assertEqual(self.emis(), [])
        with self.assertRaisesRegex(Stop, 'pseudo_marqueur'):   # la question générale part ; la fausse réponse cite un marqueur inconnu
            self.appeler('chatgpt', msg('Quelles mentions doit contenir une assignation ?'))
        self.assertEqual(len(self.emis()), 1)

    def test_releve_sans_texte_par_defaut_puis_duree(self):
        self.d.setting('confidentialite56122', {'fiches': {'openai': dict(FICHE)}})
        self.appeler('openai', msg('Relis la clause de Paul DURAND.'))
        r = RL.liste(self.d, {})['releves'][0]
        self.assertEqual(RL.detail(self.d, r['id'])['texte'], '')
        self.assertGreater(RL.detail(self.d, r['id'])['caracteres'], 0)
        self.assertTrue(r['conforme'])
        self.d.setting('confidentialite56122', {'fiches': {'openai': dict(FICHE)}, 'releve_texte': True, 'releve_jours': 10})
        vieux = self.d.db.execute("INSERT INTO releves56121(at,nature,texte,etat) VALUES(?,?,?,?)",
                                  ((RL._maintenant() - timedelta(days=11)).isoformat(), 'envoi', '[user]\nAncien texte', 'emis')).lastrowid
        self.d.db.commit()
        self.appeler('openai', msg('Relis la clause de Paul DURAND.'))
        self.assertEqual(self.d.db.execute('SELECT texte FROM releves56121 WHERE id=?', (vieux,)).fetchone()[0], '')
        self.assertIsNotNone(self.d.db.execute('SELECT id FROM releves56121 WHERE id=?', (vieux,)).fetchone())   # la ligne reste
        dernier = RL.liste(self.d, {})['releves'][0]
        self.assertIn('[PERSONNE_', RL.detail(self.d, dernier['id'])['texte'])

    def test_section_des_parametres_et_reglages_administrateur(self):
        html = IE.section_html(self.d, '/p', 'administrateur')
        for attendu in ('Confidentialité et secret professionnel', 'Utilisation d’une intelligence artificielle externe', 'Mistral API',
                        'Préservation de la pertinence juridique', 'Conservation zéro confirmée', 'non vérifié', 'admin/confidentialite56122/fiche'):
            self.assertIn(attendu, html)
        self.assertNotIn('admin/confidentialite56122/fiche', IE.section_html(self.d, '/p', 'avocat'))
        out = IE.api_admin(self.d, 'admin/confidentialite56122/fiche', dict(FICHE, fournisseur='openai', zdr='on'), 'admin@example.test', 'administrateur')
        self.assertEqual(json.loads(out['body'])['message'], 'Fiche enregistrée.')
        self.assertTrue(IE.reglages(self.d)['fiches']['openai']['zdr'])
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            IE.api_admin(self.d, 'admin/confidentialite56122/fiche', {'fournisseur': 'openai'}, 'avocate@example.test', 'avocat')
        with self.assertRaisesRegex(Stop, 'releve_duree_requise'):
            IE.api_admin(self.d, 'admin/confidentialite56122/releve', {'releve_texte': 'on', 'releve_jours': '0'}, 'admin@example.test', 'administrateur')


class Derogation(tps.FournisseursPS1):
    """« Confier quand même, sous ma responsabilité » : compte, fournisseur, durée, journal, retrait."""
    TYPES = ()

    def setUp(self):
        super().setUp()
        from agent import membres5650
        self.d.setting('confidentialite56122', {'fiches': {'openai': dict(FICHE)}})
        membres5650.set_author('avocate@example.test')
        self.addCleanup(membres5650.set_author, '')

    def demande(self):
        return msg(EXEMPLE_AVOCAT.replace('[SOCIETE_1]', 'DUPONT').replace('[SOCIETE_2]', 'MARTIN'))

    def test_bouton_rouge_puis_envoi_complet_journalise_et_retrait(self):
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('openai', self.demande())
        self.assertEqual(self.emis(), [])
        with self.assertRaisesRegex(Stop, 'derogation_reservee_avocat'):
            IE.deroger(self.d, ('visiteur@example.test', 'lecteur'))
        out = IE.deroger(self.d, ('avocate@example.test', 'assistant'))   # décision de l'avocat : tous les utilisateurs peuvent passer outre
        self.assertEqual(out['fournisseur'], 'openai')
        self.assertIn('sous votre responsabilité', out['message'])
        self.appeler('openai', self.demande())                       # la demande part, complète
        envoye = self.emis()[0].decode('utf-8')
        self.assertNotIn('185 000', envoye)                   # 5.6.124 : montant masqué, rétabli dans la réponse
        self.assertIn('[MONTANT_', envoye)
        self.assertNotIn('DUPONT', envoye)                            # identités toujours pseudonymisées
        actives = IE.derogations(self.d)
        self.assertEqual((len(actives), actives[0]['envois'], actives[0]['compte']), (1, 1, 'avocate@example.test'))
        journal = [json.loads(r[0]) for r in self.d.db.execute("SELECT data FROM audit WHERE action='confidentialite56122_derogation'")]
        self.assertEqual(journal[0]['fournisseur'], 'openai')
        refus = self.d.db.execute('SELECT niveau, plafond, motifs FROM confidentialite56122_refus').fetchone()
        self.assertEqual(refus[:2], (4, 3))
        self.assertNotIn('185', refus[2])                             # aucun extrait du texte gardé au refus
        IE.retirer(self.d, ('avocate@example.test', 'avocat'), out['derogation'])
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('openai', self.demande())

    def test_derogation_d_un_autre_avocat_ou_expiree_ne_vaut_pas(self):
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('openai', self.demande())
        IE.deroger(self.d, ('confrere@example.test', 'avocat'), 'openai')
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('openai', self.demande())
        out = IE.deroger(self.d, ('avocate@example.test', 'avocat'))
        self.d.db.execute("UPDATE confidentialite56122_derogations SET expire_le='2000-01-01T00:00:00+00:00' WHERE id=?", (out['derogation'],))
        self.d.db.commit()
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('openai', self.demande())

    def test_route_exige_l_engagement_et_le_role(self):
        from agent import standalone_auth, web440
        self.assertTrue(IE.allowed('avocat', 'POST', 'm56122/confidentialite/deroger'))
        self.assertTrue(IE.allowed('assistant', 'POST', 'm56122/confidentialite/deroger'))
        self.assertFalse(IE.allowed('lecteur', 'POST', 'm56122/confidentialite/deroger'))
        self.assertIn('/static/v56122-derogation.js', web440.STATIC)
        from agent.erreurs5634 import explain
        self.assertIn('ne présente pas les garanties réglées pour ce niveau de confidentialité', explain('confidentialite_niveau_insuffisant'))
        self.assertIn('Confier quand même', explain('confidentialite_niveau_insuffisant'))
        js = (tps.Path(web440.__file__).parent / 'static' / 'v56122-derogation.js').read_text(encoding='utf-8')
        self.assertIn('ne présente pas les garanties réglées pour ce niveau de confidentialité', js)
        self.assertIn('engagement: true', js)


class DerogationDurable(Derogation):
    def test_autorisation_durable_jusqu_au_retrait(self):
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('openai', self.demande())
        out = IE.deroger(self.d, ('avocate@example.test', 'assistant'), durable=True)
        self.assertTrue(out['durable'])
        self.assertIn('jusqu’à son retrait', out['message'])
        self.assertEqual(out['expire_le'], IE.DURABLE)
        for _ in range(2):
            self.appeler('openai', self.demande())
        self.assertEqual(len(self.emis()), 2)
        html = IE.section_html(self.d, '/p', 'assistant')
        self.assertIn('autorisation durable, jusqu’à son retrait', html)
        self.assertIn('data-v122-retirer="%d"' % out['derogation'], html)
        self.assertIn('data-v122-durable="openai"', html)                   # bouton offert à tous les rôles
        engagement = self.d.db.execute('SELECT engagement FROM confidentialite56122_derogations WHERE id=?', (out['derogation'],)).fetchone()[0]
        self.assertIn('jusqu’à ce que vous retiriez cette autorisation', engagement)
        deux = IE.deroger(self.d, ('avocate@example.test', 'assistant'), 'openai', durable=True)   # une seule durable à la fois
        self.assertEqual([d['id'] for d in IE.derogations(self.d)], [deux['derogation']])
        IE.retirer(self.d, ('avocate@example.test', 'assistant'), deux['derogation'])
        with self.assertRaisesRegex(Stop, 'confidentialite_niveau_insuffisant'):
            self.appeler('openai', self.demande())
        js = (tps.Path(IE.__file__).parent / 'static' / 'v56122-derogation.js').read_text(encoding='utf-8')
        self.assertIn('Autoriser durablement ce fournisseur', js)
        self.assertIn('durable: true', js)


def setUpModule():
    tps.setUpModule()


def tearDownModule():
    tps.tearDownModule()


class Traductions(unittest.TestCase):
    """5.6.122 : écrans du lot IE traduits (en, de, es, fi) : encadré, niveaux, fiches, pertinence, engagement, messages."""
    def test_phrases_des_ecrans_traduites(self):
        from agent import ecrans5632 as EC
        from agent.erreurs5634 import MESSAGES
        phrases = list(IE.ENCADRE) + list(IE.NIVEAUX.values()) + list(IE.TRAITEMENTS.values()) + [l for _k, l in IE.CONTROLES]
        phrases += [l + ' :' for _k, l in IE.CONTROLES] + [l for _k, l in IE.PERTINENCE]
        phrases += [MESSAGES[k] for k in ('confidentialite_niveau_insuffisant', 'derogation_reservee_avocat', 'derogation_sans_refus',
                                          'derogation_engagement_requis', 'releve_duree_requise')]
        phrases += ['Confier quand même, sous ma responsabilité', 'Autoriser durablement ce fournisseur', 'Copie du texte : activée, 30 jours.',
                    '(2 envoi(s))', 'jusqu’à 10:30', 'Fiche remplie par avocat le 2026-12-01.']
        for langue in ('en', 'de', 'es', 'fi'):
            table = EC.dictionary(langue)
            manque = [x for x in phrases if EC.phrase(x, table) is None]
            self.assertEqual(manque, [], langue)


if __name__ == '__main__':
    unittest.main()
