"""5.6.123 : acte de procédure simple — conclusions d'acceptation de désistement après un protocole (constat de l'avocat, 17 décembre 2026).

Parcours court (inventaire, lecture du protocole et de la procédure, cadrage d'après les pièces, rédaction, contrôle, présentation) ; aucune
recherche approfondie ni sélection des « écritures des parties » ; juridiction et RG relevés aux pièces, jamais demandés s'ils y figurent.
Aucun modèle appelé (réponse simulée). Données fictives (DURAND, MARTIN, ZORVAL, DOS-001).
"""
import unittest
from unittest.mock import MagicMock, patch

from agent import parcours5614 as PA, procedure56123 as PR, taches5614 as T

PROTOCOLE = ('PROTOCOLE D’ACCORD TRANSACTIONNEL entre la société ZORVAL et M. DURAND. Instance pendante devant le Tribunal judiciaire de Lyon, '
             'RG n° 24/01234. La société ZORVAL se désiste de l’instance et de l’action ; M. DURAND accepte ce désistement. Chaque partie conserve '
             'la charge de ses dépens et frais.')


class Detection(unittest.TestCase):
    def test_actes_simples_reconnus_avant_les_conclusions_en_reponse(self):
        for texte in ('dans ce dossier à la suite de la signature du protocole, redige des conclusions d\'acceptation de désistement.',
                      'Rédige les conclusions de désistement d’instance pour DURAND', 'Prépare des conclusions aux fins d\'homologation du protocole',
                      'Rédige une demande de retrait du rôle', 'Prépare l’acte de constitution pour MARTIN',
                      'Rédige des conclusions de protestations et réserves sur l’expertise sollicitée'):
            with self.subTest(texte=texte):
                self.assertEqual(PA.detect(texte), 'procedure_simple')
        self.assertEqual(PA.detect('Rédige des conclusions en réponse aux dernières conclusions adverses'), 'conclusions')
        self.assertEqual(PA.detect('Rédige les conclusions en réponse et prépare le bordereau des pièces'), 'conclusions')   # pas un acte simple
        self.assertEqual(PA.detect('Prépare une assignation en référé'), 'assignation')
        self.assertFalse(PR.detecter('Le confrère adverse évoque un désistement'))      # pas de production demandée

    def test_parcours_court_sans_recherche_approfondie(self):
        p = PA.template('procedure_simple')
        codes = [t['code'] for t in p['tasks']]
        self.assertEqual(codes, ['S01', 'S02', 'S03', 'S04', 'S05', 'S06'])
        for t in p['tasks']:
            self.assertTrue(set(t['depends']) <= set(codes), t['code'])
            self.assertIn(t['type'], T.EXECUTORS, t['code'])
        types = {t['type'] for t in p['tasks']}
        self.assertFalse(types & {'selection_ecritures', 'lecture_ecriture_adverse', 'analyse_adverse', 'recherche'})
        self.assertEqual(p['tasks'][2]['depends'], ['S02'])                            # cadrage APRÈS la lecture des pièces
        redaction = p['tasks'][3]['instruction']
        for article in ('art. 395', 'art. 397', 'art. 399', 'art. 384'):
            self.assertIn(article, redaction)
        self.assertIn('[À COMPLÉTER : …]', redaction)


class Reperes(unittest.TestCase):
    def test_juridiction_et_rg_releves_avec_leur_source(self):
        r = PR.reperes([('Protocole ZORVAL-DURAND.pdf', PROTOCOLE)])
        self.assertEqual((r['juridiction'], r['rg'], r['source_rg']), ('tribunal judiciaire de lyon', '24/01234', 'Protocole ZORVAL-DURAND.pdf'))
        self.assertEqual(PR.reperes([('Note', 'Aucune juridiction citée.')]), {})

    def test_cadrage_ne_demande_pas_ce_qui_figure_aux_pieces(self):
        contents = [{'code': 'S02', 'type': 'extraits', 'contenu': {'items': [{'piece': 'Protocole ZORVAL-DURAND.pdf', 'extrait': PROTOCOLE}]}}]
        reponse = {'objectif': 'Conclusions d’acceptation de désistement', 'champs_manquants': ['juridiction saisie', 'date d’audience'],
                   'summary': 'Cadrage'}
        desk = MagicMock()
        mission = {'id': 'm1', 'matter': 'DOS-001', 'objective': 'rédige des conclusions d’acceptation de désistement', 'answers': {}, 'parcours': 'procedure_simple'}
        task = {'id': 't3', 'code': 'S03', 'instruction': 'Cadrer', 'depends_on': ['S02']}
        with patch.object(T, '_inputs', return_value=([], contents)), patch.object(T, '_ask', return_value=(reponse, {'purpose': 'essai'})) as ask, \
                patch.object(T, '_decision') as decision, patch.object(PR, 'reperes_index', return_value={}):
            result, outcome, _sources, _meta = T._exec_cadrage(desk, mission, task)
        envoye = ask.call_args[0][3]
        self.assertEqual(envoye['reperes_releves_aux_pieces']['rg'], '24/01234')
        self.assertIn(PROTOCOLE[:40], envoye['pieces_lues'][0]['extrait'])
        self.assertEqual((result['reponses']['juridiction'], result['reponses']['rg']), ('tribunal judiciaire de lyon', '24/01234'))
        self.assertNotIn('juridiction saisie', result['champs_manquants'])
        decision.assert_not_called()                                                  # aucune question : la juridiction est aux pièces
        self.assertEqual(outcome, 'accepte')


class ConclusionsAllegees(unittest.TestCase):
    def test_recherche_approfondie_seulement_si_demandee(self):
        courtes = PA.taches('conclusions')
        codes = {t['code'] for t in courtes}
        self.assertFalse(codes & set(PA.APPROFONDIE))
        self.assertEqual(len(courtes), len(PA.template('conclusions')['tasks']) - len(PA.APPROFONDIE))
        for t in courtes:
            self.assertTrue(set(t['depends']) <= codes, t['code'])
        T.check_graph([dict(t, depends=t['depends']) for t in courtes], T.DEFAULT_LIMITS)
        self.assertEqual(len(PA.taches('conclusions', approfondie=True)), len(PA.template('conclusions')['tasks']))
        self.assertTrue(PA.approfondie_demandee('Rédige des conclusions avec une recherche approfondie'))
        self.assertFalse(PA.approfondie_demandee('Rédige des conclusions en réponse'))
        _nom, taches = T._tasks_from({'parcours': 'conclusions', 'instruction': 'Rédige des conclusions en réponse'})
        self.assertFalse({t['code'] for t in taches} & set(PA.APPROFONDIE))
        _nom, taches = T._tasks_from({'parcours': 'conclusions', 'instruction': 'x', 'approfondie': True})
        self.assertTrue({t['code'] for t in taches} >= set(PA.APPROFONDIE))


class PremieresConclusions(unittest.TestCase):
    def selection(self, fichiers, reponses=None):
        inv = {'conclusions_candidates': [f for f in fichiers if 'onclusion' in f['name']], 'files': fichiers}
        mission = {'id': 'm1', 'matter': 'DOS-001', 'answers': reponses or {}}
        with patch.object(T, '_inputs', return_value=([], [{'code': 'C02', 'type': 'inventaire', 'contenu': inv}])):
            return T._exec_selection_ecritures(MagicMock(), mission, {'id': 't', 'code': 'C03'})

    def test_aucune_conclusion_du_cabinet_et_assignation_adverse(self):
        result, outcome, _s, _m = self.selection([{'path': '/Dossiers/DOS-001/Assignation ZORVAL.pdf', 'name': 'Assignation ZORVAL.pdf', 'modified': '2026-11-02'}])
        self.assertEqual((result['ours'], result['theirs']), (T.AUCUNE, '/Dossiers/DOS-001/Assignation ZORVAL.pdf'))
        self.assertIn('premières conclusions', result['summary'])
        self.assertEqual([i['statut'] for i in result['items']], ['adverses'])
        with patch.object(T, '_inputs', return_value=([], [{'code': 'C03', 'type': 'selection_ecritures', 'contenu': result}])):
            lu, issue, _s, _m = T._exec_lecture_ecriture(MagicMock(), {'id': 'm1', 'matter': 'DOS-001'}, {'id': 't4', 'code': 'C04'})
        self.assertEqual((lu['items'], issue), ([], 'accepte'))
        self.assertTrue(lu['premieres_conclusions'])

    def test_question_claire_avec_aucune(self):
        from agent.resultat56118 import questions_de
        qs = questions_de([{'id': 'd1', 'kind': 'ecritures_ambigues', 'label': 'Écritures', 'payload': {
            'candidates': [{'path': '/a/Conclusions MARTIN.pdf', 'name': 'Conclusions MARTIN.pdf', 'suggested_side': 'adverse'}],
            'fields': ['ecritures_notres', 'ecritures_adverses']}}])
        notres = next(q for q in qs if q['id'] == 'ecritures_notres')
        self.assertEqual(notres['suggestions'][0], {'valeur': 'aucune', 'libelle': 'Aucune : ce sont nos premières conclusions'})
        self.assertIn('premières conclusions', notres['aide'])
        qs = questions_de([{'id': 'd2', 'kind': 'champs_manquants', 'label': 'Cadrer', 'payload': {'fields': ['partie adverse', 'juridiction', 'charge_fiscale']}}])
        self.assertEqual([q['libelle'] for q in qs], ['Qui est la partie adverse (nom de la personne ou de la société) ?',
                                                     'Quelle juridiction est saisie, et sous quel numéro RG ?', 'Précisez : charge fiscale'])
        self.assertTrue(all(q['aide'] for q in qs))


class ActesSimples(unittest.TestCase):
    def test_actes_de_procedure_et_de_societe(self):
        for texte in ('Prépare une demande de renvoi de l’audience', 'Rédige le bordereau de communication de pièces',
                      'Rédige des conclusions de reprise d’instance'):
            with self.subTest(texte=texte):
                self.assertEqual(PA.detect(texte), 'procedure_simple')
        for texte in ('Rédige la convocation à l’assemblée générale ordinaire de KERVILAC', 'Prépare la feuille de présence de l’AGO',
                      'Établis un extrait du procès-verbal de l’assemblée du 30 juin', 'Rédige l’affectation du résultat 2026',
                      'Prépare un pouvoir pour représenter DURAND à l’assemblée', 'Rédige une procuration', 'Prépare le formulaire de vote à distance',
                      'Rédige la décision de l’associé unique approuvant les comptes'):
            with self.subTest(texte=texte):
                self.assertEqual(PA.detect(texte), 'societe_simple')
        self.assertNotEqual(PA.detect('Je n’ai pas le pouvoir de signer'), 'societe_simple')
        p = PA.template('societe_simple')
        self.assertEqual(len(p['tasks']), 6)
        self.assertEqual(p['tasks'][2]['depends'], ['E02'])
        for article in ('L. 232-10', 'L. 225-107', 'L. 223-27'):
            self.assertIn(article, p['tasks'][3]['instruction'])

    def test_parties_et_avocats_releves_dans_l_assignation(self):
        assignation = ('ASSIGNATION DEVANT LE TRIBUNAL JUDICIAIRE DE LYON\nA LA REQUÊTE DE : La société ZORVAL, SAS dont le siège est à Lyon\n'
                       'Ayant pour avocat Maître Paul MARTIN, avocat au barreau de Lyon, …\nCONTRE : M. DURAND')
        r = PR.reperes([('Assignation ZORVAL.pdf', assignation)])
        self.assertEqual(r['demandeur'], 'la societe zorval')
        self.assertEqual(r['avocats'][0]['nom'], 'paul martin')
        self.assertEqual(r['avocats'][0]['barreau'], 'lyon')
        self.assertEqual(r['juridiction'], 'tribunal judiciaire de lyon')

    def test_aucune_question_au_cadrage_quand_une_lecture_est_prevue(self):
        reponse = {'objectif': 'Conclusions en réponse', 'champs_manquants': ['partie adverse', 'juridiction'], 'summary': 'Cadrage'}
        mission = {'id': 'm1', 'matter': 'DOS-001', 'objective': 'Rédige des conclusions en réponse', 'answers': {}, 'parcours': 'conclusions'}
        task = {'id': 't1', 'code': 'C01', 'instruction': 'Cadrer', 'depends_on': []}
        for lecture, attendu in ((True, False), (False, True)):
            with self.subTest(lecture=lecture), patch.object(T, '_ask', return_value=(reponse, {})), patch.object(T, '_decision') as decision, \
                    patch.object(PR, 'reperes_index', return_value={}), \
                    patch.object(T, '_tasks', return_value=[{'task_type': 'lecture_pieces' if lecture else 'section'}]):
                result, _o, _s, _m = T._exec_cadrage(MagicMock(), mission, task)
                self.assertEqual(decision.called, attendu)
                self.assertEqual(result['champs_manquants'], ['partie adverse', 'juridiction'])   # restent « à vérifier »


if __name__ == '__main__':
    unittest.main()
