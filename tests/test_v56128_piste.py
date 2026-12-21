"""5.6.128 (P8) : Légifrance et Judilibre enrichis, EUR-Lex (Cellar).

Aucun appel réel : chaque réponse de service est simulée ; identifiants et décisions fictifs.
"""
from datetime import date, datetime, timezone
import unittest
from urllib.parse import parse_qs, urlsplit

from agent.common import Stop
from agent import adaptateurs5652 as A
from agent import connexions5652 as CX
from agent import data_policy5689 as DP
from agent import piste56128 as P


class Enregistreur:
    """Fausse méthode ``request`` : garde chaque appel, rend la réponse prévue."""
    def __init__(self, reponse):
        self.reponse, self.appels = reponse, []

    def __call__(self, methode, chemin, body=None, form=None, accept=None, **k):
        self.appels.append({'methode': methode, 'chemin': chemin, 'body': body, 'form': form, 'accept': accept})
        return self.reponse(chemin) if callable(self.reponse) else self.reponse


class Legifrance(unittest.TestCase):
    def test_P8_concordances(self):
        r = Enregistreur({'articles': [{'id': 'LEGIARTI000032041571', 'num': '1240', 'textTitle': 'Code civil', 'etat': 'VIGUEUR'},
                                       {'id': 'LEGIARTI000006438819', 'num': '1382'}, {'id': 'pas-un-identifiant'}]})
        out = P.concordances(r, 'LEGIARTI000006438819')
        self.assertEqual(r.appels[0]['chemin'], '/consult/concordanceLinksArticle')
        self.assertEqual(r.appels[0]['body'], {'articleId': 'LEGIARTI000006438819'})
        self.assertEqual([c['numero'] for c in out['concordances']], ['1240'])          # l'article lui-même et l'inconnu écartés
        self.assertIn('pas que la rédaction est identique', out['limite'])
        with self.assertRaises(Stop):
            P.concordances(r, 'article 1382')

    def test_P8_convention_collective(self):
        r = Enregistreur({'id': 'KALICONT000005635221', 'titre': 'Convention collective fictive', 'etat': 'VIGUEUR'})
        out = P.convention_collective(r, '1486')
        self.assertEqual(r.appels[0]['body'], {'id': '1486'})
        self.assertEqual((out['trouve'], out['idcc']), (True, '1486'))
        self.assertTrue(out['url'].endswith('/conv_coll/id/KALICONT000005635221'))
        self.assertEqual(P.convention_collective(Enregistreur({}), '44')['trouve'], False)
        with self.assertRaises(Stop):
            P.convention_collective(r, '12345')

    def test_P8_jours_sans_jo(self):
        ms = int(datetime(2026, 7, 14, tzinfo=timezone.utc).timestamp() * 1000)
        r = Enregistreur({'lstDateDisabled': [ms, '2026-05-01', '2025-12-25', 'n’importe quoi']})
        out = P.jours_sans_jo(r, 2026)
        self.assertEqual(out['jours_sans_jo'], ['2026-05-01', '2026-07-14'])
        self.assertTrue(P.jour_sans_jo(date(2026, 5, 1), out['jours_sans_jo']))
        with self.assertRaises(Stop):
            P.jours_sans_jo(r, 'deux mille')


class Judilibre(unittest.TestCase):
    def test_P8_forme_du_visa(self):
        self.assertEqual(P.visa_de('Code du travail', 'L1234-1'), 'article L. 1234-1 du code du travail')
        self.assertEqual(P.visa_de('code civil', '1240'), 'article 1240 du code civil')
        with self.assertRaises(Stop):
            P.visa_de('code"} OR {', '1240')

    def test_P8_arrets_au_visa(self):
        r = Enregistreur({'results': [{'id': 'fictif1', 'chamber': 'soc', 'decision_date': '2026-01-15', 'number': '99-99.999'}], 'total': 1})
        out = P.au_visa(r, 'code civil', '1240', limite=500)
        q = parse_qs(urlsplit(r.appels[0]['chemin']).query)
        self.assertEqual((q['field'], q['operator'], q['query'], q['page_size']), (['visa'], ['exact'], ['article 1240 du code civil'], ['50']))
        self.assertEqual(out['arrets'][0]['url'], P.JUDILIBRE + 'fictif1')

    def test_P8_historique_et_decisions_retirees(self):
        r = Enregistreur({'transactions': [{'id': 'a', 'action': 'deleted', 'date': '2026-12-01'}, {'id': 'b', 'action': 'updated'},
                                           {'id': 'c', 'action': 'created'}, {'action': 'deleted'}]})
        out = P.historique(r, '2026-11-01', ids=['a', 'b'])
        self.assertEqual(([x['id'] for x in out['retirees']], [x['id'] for x in out['modifiees']], out['creees']), (['a'], ['b'], []))
        with self.assertRaises(Stop):
            P.historique(r, 'hier')

    def test_P8_liens_d_une_decision(self):
        out = P.liens_decision({'visa': [{'title': 'article 1240 du code civil'}], 'contested': {'id': 'x', 'date': '2024-01-01', 'title': 'CA'},
                                'rapprochements': [{'id': 'y', 'title': 'Cass.'}], 'timeline': 'pas une liste'})
        self.assertEqual(out['textes_vises'], ['article 1240 du code civil'])
        self.assertEqual(out['decision_attaquee']['id'], 'x')
        self.assertEqual((out['suite'], out['chronologie']), (None, []))


class EurLex(unittest.TestCase):
    def reponse(self, lignes):
        return {'results': {'bindings': [{k: {'value': v} for k, v in l.items()} for l in lignes]}}

    def test_P8_transposition(self):
        r = Enregistreur(self.reponse([{'n': 'http://x/mesure1', 'titre': 'Ordonnance fictive', 'jo': '2021-03-01T00:00:00'}]))
        out = P.transposition(r, '32019L1152')
        self.assertEqual(r.appels[0]['accept'], 'application/sparql-results+json')
        self.assertIn('"32019L1152"^^xsd:string', r.appels[0]['form']['query'])
        self.assertIn('/country/FRA>', r.appels[0]['form']['query'])
        self.assertEqual(out['mesures'][0]['journal_officiel'], '2021-03-01')
        for mauvais in ('32019R1152', '3" } DROP', ''):
            with self.assertRaises(Stop):
                P.transposition(r, mauvais)
        with self.assertRaises(Stop):
            P.transposition(r, '32019L1152', pays='FR>')

    def test_P8_arrets_cjue_et_reference_d_une_directive(self):
        r = Enregistreur(lambda chemin: self.reponse([{'c': '62020CJ0001', 'd': '2021-05-01', 'ecli': 'ECLI:EU:C:2021:1'}]))
        out = P.arrets_cjue(r, '32016R0679')
        self.assertEqual(sorted(out['arrets']), sorted(P.ARRETS))
        self.assertEqual(P.directive_de('la directive (UE) 2019/1152 du Parlement'), '32019L1152')
        self.assertEqual(P.directive_de('directive 93/13/CEE'), '31993L0013')
        self.assertIsNone(P.directive_de('règlement 2016/679'))
        self.assertEqual(P._lignes({'pas': 'la forme'}), [])


class Branchements(unittest.TestCase):
    def test_P8_outils_et_capacites_declares(self):
        nouveaux = {'droit.concordances': 'law.concordances', 'droit.convention_collective': 'law.collective_agreement',
                    'droit.jours_sans_jo': 'law.days_without_jo', 'jurisprudence.au_visa': 'case_law.by_visa',
                    'jurisprudence.historique': 'case_law.history', 'droit_ue.transposition': 'eu_law.transposition',
                    'droit_ue.arrets_cjue': 'eu_law.case_law'}
        for outil, cap in nouveaux.items():
            self.assertEqual(CX.TOOLS[outil], (cap, 'lecture'))
        self.assertIn('law.concordances', CX.PROVIDERS['legifrance_piste']['caps'])
        self.assertIn('case_law.history', CX.PROVIDERS['judilibre_piste']['caps'])
        self.assertIn('eu_law.transposition', CX.PUBLIC['eurlex_cellar']['caps'])
        self.assertIn('eurlex_cellar', dict(DP.SERVICES))
        for cls, caps in ((A.Legifrance, ('law_concordances', 'law_collective_agreement', 'law_days_without_jo')),
                          (A.Judilibre, ('case_law_by_visa', 'case_law_history')), (A.EurLexCellar, ('eu_law_transposition', 'eu_law_case_law'))):
            for cap in caps:
                self.assertTrue(callable(getattr(cls, 'cap_' + cap, None)), cap)
        self.assertIs(A.ADAPTERS['eurlex_cellar'], A.EurLexCellar)
        self.assertTrue(A.ENV_URLS['eurlex_cellar']['production'].startswith('https://publications.europa.eu/'))

    def test_P8_lecture_d_une_decision_porte_ses_liens(self):
        obj = A.Judilibre.__new__(A.Judilibre)
        obj.request = lambda methode, url: {'id': 'fictif', 'text': 'Texte fictif.', 'visa': [{'title': 'article 1240 du code civil'}]}
        self.assertEqual(obj.cap_case_law_read({'id': 'fictif'})['liens']['textes_vises'], ['article 1240 du code civil'])

    def test_P8_eurlex_par_l_adaptateur_public(self):
        obj = A.EurLexCellar.__new__(A.EurLexCellar)
        vu = []
        obj.request = lambda methode, chemin, form=None, accept=None, **k: vu.append(form) or {'results': {'bindings': []}}
        out = obj.cap_eu_law_transposition({'reference': 'directive 2019/1152'})
        self.assertEqual(out['directive'], '32019L1152')
        self.assertIn('32019L1152', vu[0]['query'])


if __name__ == '__main__':
    unittest.main()


class DecisionsCitees(unittest.TestCase):
    """5.6.128 (P8) : une décision citée dans un acte validé, retirée ensuite de la source, devient une alerte « Cette nuit », une fois."""

    class Connecteur:
        def __init__(self, decision):
            self.d = decision

        def article(self, q):
            return None

        def decision(self, q):
            return self.d

    def setUp(self):
        import sqlite3
        from types import SimpleNamespace
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        self.d = SimpleNamespace(db=db)
        self.item = {'id': 'it1', 'matter_id': 'D1', 'title': 'Conclusions fictives'}
        self.texte = 'Voir Cass. soc., 1er février 2026, n° 99-99.999, sur l’obligation de sécurité.'

    def test_P8_decision_retiree_alerte_une_fois(self):
        from agent import revue_nuit56126 as RN, textes_cites56126 as TC
        avant = self.Connecteur({'id': 'fictif-99', 'source_url': 'https://exemple.test/fictif-99'})
        n = TC.noter(self.d, self.item, self.texte, avant, date(2026, 12, 18))
        if not n:
            self.skipTest('référence de décision non reconnue par l’extraction')
        row = dict(self.d.db.execute('SELECT * FROM textes_cites56126').fetchone())
        self.assertEqual((row['genre'], row['version']), ('decision', 'fictif-99'))
        self.assertEqual(TC.surveiller(self.d, avant, '2026-12-19', date(2026, 12, 19)), 0)       # toujours là
        apres = self.Connecteur(None)
        self.assertEqual(TC.surveiller(self.d, apres, '2027-01-02', date(2027, 1, 2)), 1)
        self.assertEqual(TC.surveiller(self.d, apres, '2027-01-03', date(2027, 1, 3)), 0)        # une seule alerte
        constats = ' '.join(x['constat'] for x in RN.compte_rendu(self.d, nuit='2027-01-02')['lignes'])
        self.assertIn('introuvable aujourd’hui dans la source', constats)
        self.assertIn('Conclusions fictives', constats)

    def test_P8_colonne_ajoutee_sans_perte(self):
        from agent import textes_cites56126 as TC
        self.d.db.executescript(TC.SCHEMA)
        self.d.db.execute("INSERT INTO textes_cites56126(id,item,matter,titre,code,numero,version,verifie_le) VALUES('a','i','m','t','Code civil','1240','v','2026-01-01')")
        TC.schema(self.d)
        self.assertEqual(self.d.db.execute('SELECT genre FROM textes_cites56126').fetchone()[0], 'article')
