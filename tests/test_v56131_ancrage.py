"""5.6.131 : réponses ancrées. Température 0 pour l'IA entraînée, références de la question lues à la source officielle, refus sur un dossier
inconnu, dates et montants absents des sources signalés. Données fictives, aucun service réel."""
import json
import sqlite3
import types
import unittest
from unittest.mock import patch

from agent import ancrage131 as A
from agent import references56108 as R
from agent.adaptateurs5652 import Legifrance
from agent.common import Stop
from agent.desk import Desk

import test_agent as fixtures

TOUS = ('droit.verifier_article', 'droit.lire_article', 'droit.rechercher_texte', 'jurisprudence.verifier', 'jurisprudence.lire', 'jurisprudence.rechercher')
ARTICLE = {'type': 'article', 'code': 'Code civil', 'numero': '1240'}


class Service:
    """``call_tool`` simulé : réponses par outil, appels notés."""

    def __init__(self, **reponses):
        self.reponses, self.appels = {k.replace('__', '.'): v for k, v in reponses.items()}, []

    def __call__(self, outil, params):
        self.appels.append((outil, params))
        r = self.reponses[outil]
        if isinstance(r, Exception):
            raise r
        return {'resultat': r, 'source': 'Légifrance', 'date_lecture': '2026-12-23'}


class Droit(unittest.TestCase):
    def test_lire_article_n_est_jamais_appele_avec_un_code_et_un_numero(self):
        """Défaut présent depuis la 5.6.108 : l'outil attend l'identifiant d'une version ; la lecture échouait toujours, sans le dire."""
        self.assertEqual(R.choisir_outil(ARTICLE, set(TOUS)), ('droit.verifier_article', {'code': 'Code civil', 'number': '1240'}))
        self.assertEqual(R.choisir_outil(ARTICLE, {'droit.lire_article'}), (None, {}))

    def test_texte_en_vigueur_lu_par_son_identifiant(self):
        s = Service(droit__verifier_article={'trouve': True, 'versions': [
            {'id': 'V3', 'etat': 'VIGUEUR_DIFF', 'texte': 'futur'}, {'id': 'V1', 'etat': 'MODIFIE', 'texte': 'ancien'},
            {'id': 'V2', 'etat': 'VIGUEUR', 'debut': 1475280000000, 'texte': '', 'url': 'https://www.legifrance.gouv.fr/V2'}]},
            droit__lire_article={'texte': '<p>Tout fait quelconque de l’homme.</p>'})
        lu = R.lire_officiel(s, ARTICLE, set(TOUS))
        self.assertTrue(lu['trouve'])
        self.assertEqual(lu['texte'], 'Version en vigueur depuis le 2016-10-01. Tout fait quelconque de l’homme.')
        self.assertEqual(s.appels[1], ('droit.lire_article', {'id': 'V2'}))

    def test_absent_ou_abroge_n_est_jamais_une_source(self):
        for versions, motif in (({'trouve': False, 'versions': []}, 'introuvable'), ({'trouve': True, 'versions': [{'id': 'V', 'etat': 'ABROGE', 'texte': 'x'}]}, 'plus_en_vigueur')):
            lu = R.lire_officiel(Service(droit__verifier_article=versions), ARTICLE, set(TOUS))
            self.assertEqual((lu['trouve'], lu['texte'], lu['motif']), (False, '', motif))

    def test_recherche_qui_rend_un_autre_article_ou_un_autre_pourvoi(self):
        s = Service(droit__rechercher_texte={'resultats': [{'titre': 'Code civil, article 1241', 'extrait': 'autre'}]})
        self.assertFalse(R.lire_officiel(s, ARTICLE, {'droit.rechercher_texte'})['trouve'])
        s = Service(droit__rechercher_texte={'resultats': [{'titre': 'Code civil, article 1240', 'extrait': 'Tout fait'}]})
        self.assertIn('Tout fait', R.lire_officiel(s, ARTICLE, {'droit.rechercher_texte'})['texte'])
        s = Service(jurisprudence__rechercher={'resultats': [{'numero': '20-99.999'}]})
        self.assertFalse(R.lire_officiel(s, {'type': 'decision', 'numero': '22-10.000'}, {'jurisprudence.rechercher'})['trouve'])

    def test_decision_motivation_et_dispositif_sans_les_moyens(self):
        s = Service(jurisprudence__verifier={'trouve': True, 'decisions': [{'id': 'd', 'date': '2024-01-10', 'chambre': 'civ. 1'}]},
                    jurisprudence__lire={'par_zones': [{'zone': 'moyens', 'libelle': 'Moyens', 'texte': 'thèse du demandeur'},
                                                       {'zone': 'motivations', 'libelle': 'Motivation', 'texte': 'La Cour juge'}]})
        lu = R.lire_officiel(s, {'type': 'decision', 'numero': '22-10.000'}, set(TOUS))
        self.assertIn('La Cour juge', lu['texte'])
        self.assertNotIn('thèse', lu['texte'])

    def test_adaptateur_texte_de_l_article_rattache_a_sa_version(self):
        class L(Legifrance):
            def __init__(self):
                pass

            def request(self, methode, route, corps=None, **k):
                if route == '/search':
                    return {'results': [{'sections': [{'extracts': [{'id': 'V2', 'num': '1240'}]}]}]}
                return {'article': {'id': 'V2', 'etat': 'VIGUEUR', 'texte': '<p>Texte en vigueur</p>',
                                    'articleVersions': [{'id': 'V1', 'etat': 'MODIFIE'}, {'id': 'V2', 'etat': 'VIGUEUR'}]}}
        v = L().cap_law_verify_reference({'code': 'Code civil', 'number': '1240'})['versions']
        self.assertEqual((v[0]['id'], v[0]['texte'].strip(), v[1]['texte']), ('V2', 'Texte en vigueur', ''))

    def demander(self, service, question, outils=TOUS, legal=None, strict=''):
        with patch('agent.connexions5652.available_tools', return_value=[{'outil': o, 'nature': 'lecture', 'fournisseur': 'x'} for o in outils]), \
                patch('agent.connexions5652.call_tool', side_effect=lambda d, o, r, outil, params, matter='': service(outil, params)), \
                patch('agent.selection_sources5697.motif_juridique', return_value=strict):
            return A.references_demandees(object(), 'cabinet', 'avocat', question, 'DOS-001', legal)

    def test_question_seule_la_reference_part(self):
        s = Service(droit__verifier_article={'trouve': True, 'versions': [{'id': 'V', 'etat': 'VIGUEUR', 'texte': 'Tout fait quelconque.'}]})
        sources, limites = self.demander(s, 'Mme DURAND peut-elle invoquer l’article 1240 du Code civil contre M. MARTIN ?')
        self.assertEqual((sources[0]['id'], sources[0]['reference'], limites), ('R1', 'article 1240 du Code civil', []))
        self.assertNotIn('DURAND', json.dumps(s.appels))
        self.assertEqual(self.demander(s, 'Bonjour, comment allez-vous ?'), ([], []))
        self.assertEqual(self.demander(s, 'article 1240 du Code civil', strict='mode_local_strict'), ([], []))

    def test_echecs_dits_et_jamais_masques(self):
        q = 'Que dit l’article 1240 du Code civil ?'
        self.assertIn('introuvable', self.demander(Service(droit__verifier_article={'trouve': False}), q)[1][0])
        self.assertIn('indisponible', self.demander(Service(droit__verifier_article=Stop('service_injoignable')), q)[1][0])
        self.assertIn('Activez Légifrance', self.demander(Service(), q, outils=())[1][0])
        legal = {'sources': [{'titre': 'article 1240 du Code civil', 'reference': 'article 1240 du Code civil', 'extrait': ''}]}
        self.assertEqual(self.demander(Service(), q, outils=(), legal=legal), ([], []))   # déjà lue par un autre connecteur
        with patch('agent.references56108.controle', return_value=True), self.assertRaises(Stop):
            self.demander(Service(droit__verifier_article=Stop('pause')), q)               # pause ou retrait de droits : jamais avalé

    def test_consigne_selon_le_resultat(self):
        self.assertEqual(A.regle_droit(None), {})
        self.assertEqual(A.regle_droit({'statut': 'non_juridique'}), {})
        for statut in ('aucune_source_active', 'echec', 'consultees'):
            self.assertIn('N’écris aucun numéro', A.regle_droit({'statut': statut, 'sources': []})['regle_sources_juridiques'])
        self.assertIn('R1', A.regle_droit({'statut': 'echec', 'sources': []}, [{'id': 'R1'}])['regle_sources_juridiques'])


class Faits(unittest.TestCase):
    def test_memes_valeurs_ecrites_autrement(self):
        source = 'Le 1er mars 2024, la somme de 12 500,00 € ; échéance 2025-06-05.'
        self.assertEqual(A.introuvables('01/03/2024, 12.500 euros, 5 juin 2025', source), [])
        self.assertEqual(A.introuvables('Le 2 mars 2024 et 13 500 €', source), ['2 mars 2024', '13 500 euros'])

    def test_limites_de_l_ia_entrainee(self):
        sans = A.controler_faits('Il réclame 900 euros.', 'Combien ?', [{'kind': 'source_juridique_verifiee', 'excerpt': ''}])
        self.assertEqual(len(sans), 2)
        self.assertIn('mémoire de votre IA', sans[0])
        self.assertEqual(A.controler_faits('Il réclame 900 euros.', 'Combien ?', [{'kind': 'document', 'excerpt': 'Demande : 900 €'}]), [])

    def test_dossier_inconnu(self):
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE dossier_parties5697(dossier_id,nom)')
        db.execute("INSERT INTO dossier_parties5697 VALUES('D2','SARL Mirabel')")
        desk = types.SimpleNamespace(c={}, db=db)
        with patch('agent.common.load_matters', return_value=[{'id': 'D1', 'client_name': 'Vasseline Ormeau', 'path': '/ORMEAU'}, {'id': 'D2', 'client_name': 'Zoé Secret', 'path': '/SECRET'}]):
            inconnu = lambda q, caches=(), sources=(): A.nom_inconnu(desk, q, sources, caches)
            for q, nom in (('Quel est l’enjeu du dossier Octave Jamaisvu ?', 'Octave Jamaisvu'), ('Qui est l’adversaire de Barnabé Tréguennec ?', 'Barnabé Tréguennec'),
                           ('Que plaide-t-on pour SCI du Grand Hêtre ?', 'Grand Hêtre'), ('Combien réclame Mme Sansdossier ?', 'Sansdossier'),
                           ('Rappelle-moi les faits de l’affaire Fulbert Hennequart.', 'Fulbert Hennequart')):
                self.assertEqual(inconnu(q), nom)
            self.assertEqual(inconnu('Qui est Barnabé Tréguennec ?', sources=[{'excerpt': 'Témoin : M. TRÉGUENNEC'}]), '')   # nommé dans une pièce lue
            for q in ('Résume le dossier Ormeau', 'Où en est l’affaire Mirabel ?', 'Que dit l’article 1240 du Code civil ?', 'Quels dossiers sont urgents ?',
                      'Prépare le dossier Nextcloud du cabinet',
                      'Écris à Mme Claire Morel pour confirmer le rendez-vous.', 'Que dit la Cour de cassation sur l’arrêt Époux Tartempion ?', 'Qui plaide contre Vasseline Ormeau ?',
                      'Que prévoit le Règlement de l’Union Européenne ?', 'Que dit le Tribunal Judiciaire de Lyon ?', 'Que prévoit la Garantie Décennale ?',
                      'Quel délai pour contester une décision de Pôle Emploi ?', 'Quelles sont les conditions du Bail Commercial ?', 'Comment assigner à New York ?',
                      'Quel est le rôle du Juge aux Affaires Familiales ?', 'Que risque le client en cas de rupture du Bail Commercial ?'):
                self.assertEqual(inconnu(q), '', q)
            self.assertEqual(inconnu('Résume l’affaire Secret', ('D2',)), 'Secret')   # réservé à d'autres : même réponse qu'un dossier inexistant


class Temperature(unittest.TestCase):
    def test_zero_pour_l_ia_entrainee_seulement(self):
        self.assertEqual(A.temperature({'model': 'axh-cabinet-abc'}, 0.3), 0.0)
        self.assertEqual(A.temperature({'model': 'qwen3.5:9b'}, 0.3), 0.3)

    def test_valeur_vraiment_envoyee(self):
        from agent.model import Model
        recus = []

        class Fini(Exception):
            pass

        def options(fournisseur, temperature, *a, **k):
            recus.append(temperature)
            raise Fini
        m = Model.__new__(Model)
        m.cfg, m.provider_type = {'model': 'axh-cabinet-abc', 'num_ctx': 8192}, 'ollama'
        with patch('agent.data_policy5689.garde_modele'), patch('agent.vision56106.choisir'), patch('agent.bouclier5659.protect_messages', side_effect=lambda c, x, e: x), \
                patch('agent.profil5634.provider_options', side_effect=options), self.assertRaises(Fini):
            m._feuille([{'role': 'user', 'content': 'x'}], 0.3, 50, None)
        self.assertEqual(recus, [0.0])

    def test_references_toujours_controlees(self):
        self.assertTrue(R.decision_petit(cfg={'model': 'axh-cabinet-abc', 'provider_type': 'ollama', 'num_ctx': 262144})[0])


class Avancement(unittest.TestCase):
    def test_lecture_simultanee_n_interrompt_pas_le_calcul(self):
        """Vu sur une vraie carte : la page lisait l'avancement pendant son écriture ; Windows refusait et l'entraînement s'arrêtait."""
        import tempfile
        import threading
        from pathlib import Path

        from agent import calcul129 as K
        with tempfile.TemporaryDirectory() as t:
            p, stop, lus = Path(t) / 'etat.json', threading.Event(), []
            K.ecrire(p, {'pas': 0})

            def lecteur():
                while not stop.is_set():
                    lus.append(K.lire(p)['pas'])
            fils = [threading.Thread(target=lecteur) for _ in range(3)]
            [f.start() for f in fils]
            try:
                for i in range(1, 150):
                    K.ecrire(p, {'pas': i})
            finally:
                stop.set()
                [f.join(10) for f in fils]
            self.assertEqual(K.lire(p), {'pas': 149})
            self.assertTrue(lus)
        appels = []

        def refuse():
            appels.append(1)
            raise PermissionError(5, 'Accès refusé')
        with self.assertRaises(PermissionError):
            K.patienter(refuse, 0.2)
        self.assertGreater(len(appels), 1)


class Conversation(unittest.TestCase):
    """L'assistant de bout en bout : ce que l'IA reçoit et ce que l'avocat lit."""

    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)

    def poser(self, question, reponse='Réponse.', modele='qwen3.5:9b', matter='DOS-001', officielles=([], [])):
        from agent.workspace import chat

        class Modele:
            cfg = {'model': modele, 'provider_type': 'ollama', 'num_ctx': 32768}
            recus = []

            def ask(self, etape, payload):
                self.recus.append(json.loads(json.dumps(payload, default=str)))
                return {'answer': reponse, 'source_ids': [], 'limits': []}

            def complete(self, *a, **k):
                return '{"recherches": []}'
        m = Modele()
        m.recus.clear()
        with patch('agent.ancrage131.references_demandees', return_value=officielles):
            return chat(self.d, {'matter': matter, 'question': question}, self.f.dav, m, return_result=True), m.recus

    def test_sans_source_juridique_consigne_de_ne_rien_citer(self):
        _, recus = self.poser('Quelle est la règle de la responsabilité pour faute ?')
        self.assertIn('N’écris aucun numéro d’article', recus[0]['regle_sources_juridiques'])

    def test_article_nomme_lu_et_cite_sans_reserve(self):
        source = {'id': 'R1', 'kind': 'reference_officielle', 'title': 'article 1240 du Code civil', 'reference': 'article 1240 du Code civil', 'court': 'Légifrance',
                  'date': '', 'excerpt': 'Tout fait quelconque.', 'partial': False}
        result, recus = self.poser('Que prévoit l’article 1240 du Code civil ?', 'L’article 1240 du Code civil oblige à réparer (R1).', officielles=([source], []))
        self.assertIn('R1', [s['id'] for s in recus[0]['sources']])
        self.assertIn('elles priment', recus[0]['regle_sources_juridiques'])
        self.assertFalse([x for x in result['limits'] if '1240' in x and 'introuvable' in x or 'non contrôlée' in x])
        self.assertIn('L’article 1240 du Code civil', result['answer'])
        self.assertEqual('A_RELIRE_AVOCAT', result['verrou135']['etat'], '5.6.135 : texte lu, mais phrase que l’IA n’a pas pu comparer : à relire, jamais « vérifiée »')
        result, _ = self.poser('Que prévoit l’article 1240 du Code civil ?', officielles=([], ['Référence introuvable à la source officielle : article 1240.']))
        self.assertTrue([x for x in result['limits'] if 'introuvable à la source' in x])

    def test_ia_entrainee_se_tait_sur_un_dossier_inconnu(self):
        q = 'Quel est l’enjeu financier du dossier Octave Jamaisvu ?'
        result, recus = self.poser(q, modele='axh-cabinet-abc', matter='')
        self.assertEqual(recus, [])
        self.assertIn('Je ne trouve pas « Octave Jamaisvu »', result['answer'])
        self.assertEqual(self.d.db.execute('SELECT count(*) FROM conversations').fetchone()[0], 1)
        _, recus = self.poser(q, matter='')
        self.assertEqual(len(recus), 1)                                                        # les autres IA gardent leur comportement

    def test_ia_entrainee_chiffre_absent_des_pieces_signale(self):
        result, recus = self.poser('Combien demandons-nous dans ce dossier ?', 'Nous demandons 98 765 euros.', modele='axh-cabinet-abc')
        self.assertIn('de mémoire, à vérifier', recus[0]['regle_faits'])
        self.assertTrue([x for x in result['limits'] if '98 765 euros' in x])

    def _fait(self, mid='DOS-001'):
        from agent import dossiers5697
        from agent.legal_memory import ensure_schema
        ensure_schema(self.d)
        dossiers5697.ensure_schema(self.d)
        self.d.db.execute("INSERT INTO dossier_parties5697 VALUES('p1',?,'Vasseline Ormeau','vasseline ormeau','client','','','x')", (mid,))
        self.d.db.execute("INSERT INTO legal_memory_records VALUES('f1',?,'fact','Montant demandé','18 450 euros.','','',1,'validated','[]','[]','x',1,'','x','x','x','')", (mid,))
        self.d.db.commit()

    def test_ia_entrainee_lit_la_fiche_du_dossier_nomme(self):
        """Question posée sans ouvrir le dossier, avec le seul nom de famille : l'IA reçoit la fiche exacte ; les autres IA, rien de nouveau."""
        self._fait()
        q = 'Combien réclame-t-on pour Mme Ormeau ?'
        result, recus = self.poser(q, 'Nous demandons 18 450 euros.', modele='axh-cabinet-abc', matter='')
        fiche = recus[0]['sources'][0]
        self.assertTrue(fiche['path'].startswith('Fiche du dossier'))
        self.assertIn('18 450 euros', fiche['excerpt'])
        self.assertIn('Client : Vasseline Ormeau', fiche['excerpt'])
        self.assertFalse([x for x in result['limits'] if 'mémoire de votre IA' in x or 'absent des sources' in x])
        _, recus = self.poser(q, matter='')
        self.assertFalse([s for s in recus[0]['sources'] if str(s.get('path')).startswith('Fiche du dossier')])

    def test_fiche_jamais_remise_pour_un_dossier_reserve(self):
        self._fait()
        with patch('agent.membres5650.viewer_hidden', return_value={'DOS-001'}):
            result, recus = self.poser('Combien réclame-t-on pour Mme Ormeau ?', modele='axh-cabinet-abc', matter='')
        self.assertEqual(recus, [])
        self.assertNotIn('18 450', json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
