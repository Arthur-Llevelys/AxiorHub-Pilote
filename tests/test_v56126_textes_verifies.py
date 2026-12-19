"""5.6.126 (lot TV) : textes vérifiés à la date utile (décision D2 : « [à vérifier] » et constat avant remise, sans blocage).

Recette du cahier : 30 références fictives mêlant articles exacts, abrogés, renumérotés, modifiés depuis la date utile, et décisions
inventées ; aucune fausse référence présentée comme vérifiée ; requêtes réduites à la référence (code, numéro, date) ; mode local strict
(politique des données) : aucune requête, tout « non vérifiable ». Le connecteur est un faux qui imite les réponses de JusticeLibre
(article à une date : état, dates de début et de fin, renumérotation ; décision : introuvable). Aucun réseau.
"""
from datetime import date
import unittest
from unittest.mock import patch

from agent import controle_envoi56122 as CE, textes_verifies56126 as TV
from agent.references56108 import extraire

AUJOURDHUI = date(2026, 12, 18)
FAITS = 'Le preneur ORVALDE a cessé de payer ses loyers'          # récit fictif : ne doit jamais partir dans une requête
# (code, article) → versions (début, fin exclue, identifiant, état, information de renumérotation)
VERSIONS = {
    ('Code civil', '1240'): [('2016-10-01', '2999-01-01', 'LEGIARTI-1240', 'VIGUEUR', 'Avant le 1er octobre 2016 : article 1382.')],
    ('Code civil', '1382'): [('1804-03-21', '2016-10-01', 'LEGIARTI-1382A', 'MODIFIE', 'Devenu article 1240 le 1er octobre 2016.'),
                             ('2016-10-01', '2999-01-01', 'LEGIARTI-1382B', 'VIGUEUR', 'Avant le 1er octobre 2016 : article 1353, autre texte.')],
    ('Code civil', '1103'): [('2016-10-01', '2999-01-01', 'LEGIARTI-1103', 'VIGUEUR', '')],
    ('Code civil', '1231-5'): [('2016-10-01', '2999-01-01', 'LEGIARTI-1231-5', 'VIGUEUR', '')],
    ('Code de procédure civile', '145'): [('1976-01-01', '2025-09-01', 'LEGIARTI-145A', 'MODIFIE', ''),
                                          ('2025-09-01', '2999-01-01', 'LEGIARTI-145B', 'VIGUEUR', '')],
    ('Code de procédure civile', '56'): [('2021-01-01', '2026-10-01', 'LEGIARTI-56A', 'MODIFIE', ''),
                                         ('2026-10-01', '2999-01-01', 'LEGIARTI-56B', 'VIGUEUR', '')],
    ('Code de procédure civile', '700'): [('1976-01-01', '2999-01-01', 'LEGIARTI-700', 'VIGUEUR', '')],
    ('Code du travail', 'L1234-5'): [('2008-05-01', '2999-01-01', 'LEGIARTI-L1234-5', 'VIGUEUR', '')],
    ('Code du travail', 'L1235-3'): [('2017-09-24', '2999-01-01', 'LEGIARTI-L1235-3', 'VIGUEUR', '')],
    ('Code de commerce', 'L145-9'): [('2000-09-21', '2999-01-01', 'LEGIARTI-L145-9', 'VIGUEUR', '')],
    ('Code de commerce', 'L441-10'): [('2019-04-26', '2027-01-01', 'LEGIARTI-L441-10A', 'VIGUEUR', ''),
                                      ('2027-01-01', '2999-01-01', 'LEGIARTI-L441-10B', 'VIGUEUR', '')],
    ('Code de la consommation', 'L212-1'): [('2016-07-01', '2999-01-01', 'LEGIARTI-L212-1', 'VIGUEUR', '')],
    ('Code civil', '1147'): [('1804-02-17', '2016-10-01', 'LEGIARTI-1147', 'ABROGE', '')],
}
DECISIONS = {'24-10.428'}


class FauxConnecteur:
    def __init__(self):
        self.requetes = []

    def article(self, args):
        self.requetes.append(dict(args))
        versions = VERSIONS.get((args['code'], args['num']))
        if not versions:
            return None
        jour = args.get('date') or AUJOURDHUI.isoformat()
        if jour < versions[0][0]:
            return {'erreur': 'not_in_force_at_date'}
        for debut, fin, ident, etat, info in versions:
            if debut <= jour < fin:
                return {'legiarti': ident, 'etat': etat, 'date_debut': debut, 'date_fin': fin, 'info_numero': info,
                        'rupture_numerotation': ident == 'LEGIARTI-1382B',
                        'source_url': 'https://www.legifrance.gouv.fr/codes/article_lc/%s' % ident}
        debut, fin, ident, etat, info = versions[-1]
        return {'legiarti': ident, 'etat': 'ABROGE', 'date_debut': debut, 'date_fin': fin, 'info_numero': info}

    def decision(self, args):
        self.requetes.append(dict(args))
        return {'id': 'JURITEXT-' + args['numero']} if args['numero'] in DECISIONS else None


# 30 références : (texte cité, statut attendu à la date utile du 1er mars 2024)
REFERENCES = [
    ('article 1240 du code civil', 'verifie'),
    ('article 1103 du code civil', 'verifie'),
    ('article 1231-5 du code civil', 'verifie'),
    ('article 700 du code de procédure civile', 'verifie'),
    ('article L. 1234-5 du code du travail', 'verifie'),
    ('article L. 1235-3 du code du travail', 'verifie'),
    ('article L. 145-9 du code de commerce', 'verifie'),
    ('article L. 212-1 du code de la consommation', 'verifie'),
    ('article 1382 du code civil', 'renumerote'),                 # renuméroté en 2016 : à la date utile, autre texte qu'en 2015
    ('article 145 du code de procédure civile', 'version_differente'),   # modifié le 1er septembre 2025
    ('article 56 du code de procédure civile', 'version_differente'),    # modifié le 1er octobre 2026
    ('article L. 441-10 du code de commerce', 'verifie'),         # réécrit au 1er janvier 2027 : même version en 2024 et aujourd'hui
    ('article 1147 du code civil', 'non_en_vigueur'),             # abrogé en 2016
    ('article 1999-4 du code civil', 'non_retrouve'),             # inventé
    ('article L. 9999-9 du code du travail', 'non_retrouve'),      # inventé
    ('article 4567 du code de procédure civile', 'non_retrouve'),  # inventé
    ('article R. 8888-1 du code de commerce', 'non_retrouve'),     # inventé
    ('article L. 777-7 du code de la consommation', 'non_retrouve'),  # inventé
    ('Cass. civ. 1re, 9 juillet 2025, n° 24-10.428', 'verifie'),
    ('Cass. com., 3 février 2021, n° 19-99.111', 'non_retrouve'),   # inventée
    ('Cass. soc., 12 avril 2023, n° 21-88.222', 'non_retrouve'),    # inventée
    ('Cass. civ. 3e, 5 mai 2022, n° 20-77.333', 'non_retrouve'),    # inventée
    ('Cass. ass. plén., 2 juin 2021, n° 19-66.444', 'non_retrouve'),  # inventée
    ('Cass. crim., 8 mars 2022, n° 21-55.555', 'non_retrouve'),     # inventée
    ('CE, 12 mars 2020, n° 499999', 'non_retrouve'),                # inventée
    ('CE, 4 novembre 2019, n° 488888', 'non_retrouve'),             # inventée
    ('article 1240 du code civil', 'verifie'),                      # répété : une seule requête
    ('article 1382 du code civil', 'renumerote'),
    ('article 9876-5 du code civil', 'non_retrouve'),               # inventé
    ('Cass. civ. 2e, 1er octobre 2020, n° 18-44.666', 'non_retrouve'),  # inventée
]


def texte_fictif():
    return FAITS + '. ' + ' '.join('Vu %s.' % r for r, _ in REFERENCES)


class Recette(unittest.TestCase):
    def setUp(self):
        self.c = FauxConnecteur()
        self.jour = date(2024, 3, 1)
        self.res = TV.verifier(extraire(texte_fictif()), self.jour, self.c, AUJOURDHUI)

    def test_trente_references_reconnues(self):
        self.assertEqual(len(self.res), 30)

    def test_statut_de_chaque_reference(self):
        self.assertEqual([r['statut'] for r in self.res], [s for _, s in REFERENCES])

    def test_aucune_fausse_reference_verifiee(self):
        inventees = [r for r in self.res if r['statut'] == 'verifie' and not (
            (r['type'] == 'article' and (r['code'], r['numero']) in VERSIONS) or r['numero'] in DECISIONS)]
        self.assertEqual(inventees, [])

    def test_requetes_reduites_a_la_reference(self):
        for q in self.c.requetes:
            self.assertTrue(set(q) <= {'code', 'num', 'date', 'numero', 'court'}, q)
            self.assertFalse(any('ORVALDE' in str(v) or 'loyers' in str(v) for v in q.values()))
        cles = [tuple(sorted(q.items())) for q in self.c.requetes]
        self.assertEqual(len(cles), len(set(cles)))                     # une référence répétée n'est demandée qu'une fois

    def test_fiche_et_renumerotation(self):
        lignes = TV.fiche(self.res)
        self.assertEqual(len(lignes), 28)                                # deux références répétées
        l1382 = next(x for x in lignes if '1382' in x['reference'])
        self.assertEqual(l1382['statut'], 'renumerote')
        self.assertIn('1353', l1382['renumerotation'])
        l1240 = next(x for x in lignes if '1240' in x['reference'])
        self.assertEqual((l1240['version'], l1240['date_utile']), ('LEGIARTI-1240', '2024-03-01'))
        self.assertTrue(l1240['source'].startswith('https://www.legifrance.gouv.fr/'))

    def test_texte_marque(self):
        out = TV.verifier_texte(texte_fictif(), self.jour, FauxConnecteur(), AUJOURDHUI)
        t = out['texte']
        self.assertIn('article 1103 du code civil.', t)                  # vérifié : aucune mention
        self.assertIn('article 1147 du code civil [à vérifier]', t)
        self.assertIn('n° 19-99.111 [à vérifier]', t)
        self.assertIn('article 145 du code de procédure civile [à vérifier : version au 01/03/2024]', t)
        self.assertEqual(t.count('[à vérifier'), sum(1 for _, s in REFERENCES if s != 'verifie'))
        self.assertIn('article 1382 du code civil [à vérifier : numérotation changée]', t)
        self.assertTrue(out['limites'] and '18 sur 28' in out['limites'][0])

    def test_sans_connecteur_tout_non_verifiable(self):
        res = TV.verifier(extraire(texte_fictif()), self.jour, None, AUJOURDHUI)
        self.assertEqual({r['statut'] for r in res}, {'non_verifiable'})
        self.assertEqual(TV.verifier_texte(texte_fictif(), self.jour, None, AUJOURDHUI)['texte'].count('[à vérifier]'), 30)

    def test_panne_jamais_verifiee(self):
        class Panne(FauxConnecteur):
            def article(self, args):
                raise OSError('réseau')
        res = TV.verifier(extraire('Vu l’article 1240 du code civil.'), self.jour, Panne(), AUJOURDHUI)
        self.assertEqual(res[0]['statut'], 'non_verifiable')

    def test_a_la_date_d_aujourd_hui_une_seule_lecture(self):
        c = FauxConnecteur()
        res = TV.verifier(extraire('Vu l’article 145 du code de procédure civile.'), AUJOURDHUI, c, AUJOURDHUI)
        self.assertEqual(res[0]['statut'], 'verifie')
        self.assertEqual(len(c.requetes), 1)

    def test_marque_de_la_barriere_remplacee(self):
        t = 'Vu l’article 1999-4 du code civil [référence non vérifiée].'
        out = TV.verifier_texte(t, self.jour, FauxConnecteur(), AUJOURDHUI)['texte']
        self.assertEqual(out, 'Vu l’article 1999-4 du code civil [à vérifier].')


class ModeLocalStrict(unittest.TestCase):
    def test_politique_refuse_aucune_requete(self):
        appels = []
        c = TV.Connecteur(type('D', (), {'c': {}})(), {'provider': 'justicelibre'})
        with patch('agent.data_policy5689.evaluer', return_value={'allowed': False, 'denial_reasons': ['local_strict']}), \
                patch('agent.sources5632.call', side_effect=lambda *a: appels.append(a)):
            res = TV.verifier(extraire('Vu l’article 1240 du code civil.'), date(2024, 3, 1), c, AUJOURDHUI)
        self.assertEqual(res[0]['statut'], 'non_verifiable')
        self.assertEqual(appels, [])


class DateUtile(unittest.TestCase):
    def test_date_de_la_demande(self):
        self.assertEqual(TV.date_de_la_demande('Faits du 12 mars 2024 : rédige les conclusions'), date(2024, 3, 12))
        self.assertEqual(TV.date_de_la_demande('instance introduite le 2025-06-01'), date(2025, 6, 1))
        self.assertEqual(TV.date_de_la_demande('contrat signé le 05/01/2023'), date(2023, 1, 5))
        self.assertIsNone(TV.date_de_la_demande('Rédige une mise en demeure'))
        self.assertIsNone(TV.date_de_la_demande('faits du 31 février 2024'))

    def test_ordre_demande_dossier_aujourdhui(self):
        class Desk:
            def __init__(self):
                self.r = {}

            def settings(self, k, d=None):
                return self.r.get(k, d)

            def setting(self, k, v):
                self.r[k] = v

            def audit(self, *a):
                pass
        d = Desk()
        self.assertEqual(TV.date_utile(d, 'DOS-1', 'Rédige', AUJOURDHUI), (AUJOURDHUI, 'aujourdhui'))
        TV.regler_date_dossier(d, 'avocat@cabinet.example.test', 'avocat', 'DOS-1', '2023-04-02')
        self.assertEqual(TV.date_utile(d, 'DOS-1', 'Rédige', AUJOURDHUI), (date(2023, 4, 2), 'dossier'))
        self.assertEqual(TV.date_utile(d, 'DOS-1', 'faits du 2024-01-15', AUJOURDHUI), (date(2024, 1, 15), 'demande'))
        from agent.common import Stop
        with self.assertRaises(Stop):
            TV.regler_date_dossier(d, 'x', 'assistant', 'DOS-1', '2023-04-02')
        with self.assertRaises(Stop):
            TV.regler_date_dossier(d, 'x', 'avocat', 'DOS-1', '2023-02-30')


class ChaineDesMissions(unittest.TestCase):
    """Branchement dans la chaîne des missions (``ui_ai5689._dater56126``) : rédaction juridique seulement ; sans connecteur, rien de marqué."""
    def sortie(self, action='preparer_document', connecteur=None, texte='Vu l’article 145 du code de procédure civile et l’article 1999-4 du code civil.'):
        from agent import ui_ai5689
        with patch('agent.textes_verifies56126.connecteur_du_cabinet', return_value=connecteur):
            return ui_ai5689._dater56126(None, {'action': action, 'instruction': 'Faits du 1er mars 2024 : prépare l’acte'}, '', {'texte': texte, 'limites': []})

    def test_redaction_relue_a_la_date_utile(self):
        out = self.sortie(connecteur=FauxConnecteur())
        self.assertIn('[à vérifier : version au 01/03/2024]', out['texte'])
        self.assertIn('1999-4 du code civil [à vérifier]', out['texte'])
        self.assertEqual(out['references_datees']['date_utile'], '2024-03-01')
        self.assertEqual(out['references_datees']['origine'], 'demande')

    def test_sans_connecteur_rien_de_marque_et_manque_dit(self):
        out = self.sortie()
        self.assertNotIn('[à vérifier', out['texte'])
        self.assertIn(TV.SANS_CONNECTEUR, out['limites'])

    def test_reponse_simple_non_concernee(self):
        out = self.sortie('expliquer', FauxConnecteur())
        self.assertNotIn('references_datees', out)


class AvantRemise(unittest.TestCase):
    def test_constat_a_confirmer_jamais_bloquant(self):
        c = CE._a_verifier('Vu l’article 1147 du code civil [à vérifier] et l’article 145 [à vérifier : version au 01/03/2024].', 'dans le message')
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['gravite'], 'a_confirmer')
        self.assertIn('(2)', c[0]['libelle'])
        self.assertEqual(CE._a_verifier('Aucune mention.', 'dans le message'), [])


if __name__ == '__main__':
    unittest.main()
