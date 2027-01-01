"""5.6.135 : lire autour des textes choisis (sanction, exception, régime propre), dérogations, bail meublé, jurisprudence dans tous les modes. Textes et dossiers fictifs ; l'IA et le réseau sont simulés."""
import tempfile
import types
import unittest
from unittest.mock import patch

from agent import approfondi133 as A, droit135 as D, legi56126 as L, questions135 as Q, relecture135 as Z, sens135 as N, travaux135 as V
from test_v56135_questions import CIVIL, CONSO, PIECES, _poser, bureau

LOI = 'JORFTEXT000000509310'
CIV = ((1, CIVIL, '250', 'Divorce > Cas', 'Les époux divorcent par consentement mutuel.'),
       (2, CIVIL, '252', 'Divorce > Demande', 'La demande introductive d’instance comporte le rappel des dispositions relatives à la médiation.'),
       (3, CIVIL, '254', 'Divorce > Mesures', 'Le juge tient une audience pour prendre les mesures nécessaires.'),
       (4, CONSO, 'L221-9', 'Hors établissement > Contrat', 'Le professionnel fournit au consommateur un exemplaire daté du contrat.'),
       (5, CONSO, 'L242-1', 'Sanctions', 'Les dispositions de l’article L. 221-9 sont prévues à peine de nullité du contrat.'),
       (6, CONSO, 'L242-5', 'Sanctions', 'Le manquement aux articles L. 221-5 à L. 221-10 est puni d’une amende.'),
       (7, CONSO, 'L300-1', 'Autre', 'Sans rapport avec le sujet.'))


def avec_loi(d):
    b = bureau(d, CIV)
    import sqlite3
    db = sqlite3.connect(str(L.dossier(b.c) / 'legi-essai.sqlite3'))
    nom = 'Loi n° 89-462 du 6 juillet 1989'
    db.execute('INSERT INTO textes VALUES(?,?,?,?,?,?)', (LOI, nom, nom, 'LOI', '89-462', L._norme(nom)))
    for n, num, dit in ((21, '22', 'Le dépôt de garantie ne peut être supérieur à un mois de loyer en principal.'), (22, '25-6', 'Par dérogation à l’article 22, le dépôt de garantie est limité à deux mois de loyer.'.replace('’', "'")),
                        (23, '25-7', 'Il est conclu pour une durée d’au moins un an.'), (24, '30', 'Par dérogation à l\'article 22-1, autre chose est prévu.')):
        _poser(db, n, LOI, nom, num, 'Logement', dit)
    db.commit()
    db.close()
    return b


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.b = avec_loi(d.name)
        self.nums = lambda refs: [a['num'] for a in Q.voisinage(self.b.c, refs, '2027-01-04')]


class Autour(Base):
    def test_la_sanction_qui_cite_l_article_vient_d_abord(self):
        r = self.nums([('Code de la consommation', 'L221-9')])
        self.assertIn(r[0], ('L242-1', 'L242-5'))
        self.assertTrue({'L242-1', 'L242-5'} <= set(r))      # « des articles L. 221-5 à L. 221-10 » : L. 221-9 y est, sans être écrit
        self.assertNotIn('L300-1', r)
        self.assertNotIn('L221-9', r)

    def test_le_numero_suivant(self):
        self.assertIn('254', self.nums([('Code civil', '252')]))

    def test_choix_de_l_ia_et_question_nouvelle(self):
        vus = []

        def ia(systeme, demande, schema):
            vus.append(demande)
            return 'ajouter : 1, 999\nCode civil | mesures prises par le juge du divorce | Le juge tient une audience'
        r = Q.autour(self.b, 'x', PIECES, [('Code de la consommation', 'L221-9')], ia, jour='2027-01-04')
        self.assertEqual(r[0], {'code': '', 'question': '', 'articles': [('Code de la consommation', self.nums([('Code de la consommation', 'L221-9')])[0])]})
        self.assertIn(('Code civil', '254'), r[1]['articles'])
        self.assertIn('L242-1', vus[0])

    def test_rien_sans_ia_ni_article(self):
        self.assertEqual(Q.autour(self.b, 'x', PIECES, [], lambda *a: self.fail('aucun appel')), [])
        self.assertEqual(Q.autour(self.b, 'x', PIECES, [('Code civil', '252')], None), [])
        self.assertEqual(Q.lire_autour('ajouter : aucun', [{}]), ([], []))


class Derogations(Base):
    def test_seul_l_article_qui_deroge(self):
        self.assertEqual([a['num'] for a in D.derogations(self.b.c, LOI, '22', '2027-01-04')], ['25-6'])      # pas « 22-1 »
        self.assertEqual(D.derogations(self.b.c, LOI, '25-7', '2027-01-04'), [])

    def test_le_titre_le_dit_une_fois_et_le_texte_reste_intact(self):
        d = {'id': 'D1', 'titre': 'Article 22', 'reference': 'article 22 du Loi n° 89-462 du 6 juillet 1989', 'texte': 'un mois'}
        r = V.exceptions(self.b.c, [d], '2027-01-04')
        self.assertIn('exception : voir article 25-6', r[0]['titre'])
        self.assertEqual(r[0]['texte'], 'un mois')
        self.assertEqual(V.exceptions(self.b.c, r, '2027-01-04'), r)

    def test_les_autres_ecrits_lisent_aussi_la_derogation(self):
        from agent import fiabilite135 as F
        lus = [t['titre'] for t in F.textes_utiles(self.b.c, 'Quel est le montant du dépôt de garantie prévu à l’article 22 de la loi n° 89-462 du 6 juillet 1989 ?', '2027-01-04', delai=0)]
        self.assertTrue(any('25-6' in t for t in lus), lus)

    def test_la_relecture_n_impose_plus_la_regle_du_logement_vide(self):
        o = {'sorte': 'REGLE', 'passage': 'deux mois de loyer', 'probleme': 'Le dépôt de garantie est trop élevé', 'piece': 'x', 'code': 'Loi n° 89-462 du 6 juillet 1989', 'regle': 'Le dépôt de garantie ne peut être supérieur à un mois de loyer', 'passage_ok': True, 'piece_ok': True}
        lus = Z.articles(self.b.c, 'bail meublé', [o], '2027-01-04')
        self.assertTrue(any(k.startswith('25-6') for k in lus))
        r = Z.lire_tri('1 | Le dépôt de garantie ne peut être supérieur à un mois de loyer | article 22 | x | CONTRAIRE | Ramener le dépôt à un mois de loyer', [o], lus, '', lambda t: t, lambda a, b: True)
        self.assertEqual(r[0]['exception'], '25-6')
        self.assertIn('25-6 déroge', Z.lignes(r)[0])


class BailMeuble(unittest.TestCase):
    def lus(self, texte):
        return [n for _, n in V.matieres('relecture_contrat', V._contexte(texte))]

    def test_articles_lus_d_office(self):
        for t in ('Relis ce bail meublé', 'Le studio est loué meublé à une étudiante', 'logement de deux pièces, meublé, 40 m²'):
            r = self.lus(t)
            self.assertTrue({'25-3', '25-4', '25-5', '25-6', '25-7', '25-8'} <= set(r), t)

    def test_pas_ailleurs(self):
        for t in ('Relis ce bail commercial', 'Le meuble est arrivé cassé', 'Un meublé de tourisme loué à la semaine : location saisonnière', 'appartement loué vide',
                  'bail d’une maison individuelle non meublée', 'une règle simple pour les meubles et la fin du bail', 'appartement : location à la semaine, studio meublé'):
            self.assertNotIn('25-6', self.lus(t), t)


class TextesCherchables(Base):
    def test_les_lois_generales_aussi(self):
        import sqlite3
        db = L.ouvrir(self.b.c)
        self.addCleanup(db.close)
        self.assertIn((LOI, 'Loi n° 89-462 du 6 juillet 1989'), N.textes(db))
        self.assertTrue(any('25-6' in t for _, t in N.manquantes(self.b.c, 'essai', '2027-01-04')))


class Jurisprudence(unittest.TestCase):
    QUESTIONS = [{'question': 'nullité du licenciement d’une salariée enceinte'}, {'question': ''}]

    def lire(self, retour, droit=()):
        vus = []

        def preparer(desk, modele, question, pieces, matter, **k):
            vus.append(k['formulaire'])
            return retour
        with patch('agent.recherche134.preparer', preparer):
            r = A.jurisprudence(types.SimpleNamespace(audit=lambda *a: None, c={'state_dir': 'absent'}), None, 'x', self.QUESTIONS, PIECES, {'id': 'm'}, list(droit), 40000)
        return r, vus

    def test_questions_sans_fait_et_decisions_entieres_seulement(self):
        s = lambda **k: {'sorte': 'decision', 'lu_en_entier': True, 'texte': 'motifs', 'titre': 'Décision fictive', 'reference': 'n° 00-00.001', 'url': '', 'message': '', **k}
        (out, lignes), vus = self.lire({'sources': [s(), s(lu_en_entier=False), s(sorte='article')], 'trace': {'motif': '', 'requetes': ['q']}}, [{'id': 'D1', 'reference': 'article 1 du Code civil'}])
        self.assertEqual([d['id'] for d in out], ['D2'])
        self.assertEqual(vus[0]['questions'], ['nullité du licenciement d’une salariée enceinte'])
        self.assertEqual(vus[0]['decisions'], [])
        self.assertIn('Décision fictive', lignes[0])

    def test_les_articles_appliques_par_la_decision_sont_lus(self):
        from unittest.mock import patch as p
        d = {'id': 'D3', 'texte': 'Vu les articles L. 1225-71 et L. 1235-3-1 du code du travail. Il résulte des articles L. 1225-71 et L. 1235-3-1 du code du travail. '
             'Article 700 du code de procédure civile. Article 700 du code de procédure civile. Article L. 1111-1 du code du travail.'}
        demandes = []

        def lire(desk, refs, *a, **k):
            demandes.extend(refs)
            return [{'id': 'D1', 'titre': 'Article %s' % n, 'reference': 'article %s du %s' % (n, c), 'texte': 'x'} for c, n in refs]
        with p('agent.travaux135.lire', lire):
            r = A.articles_des_decisions(None, 'x', PIECES, [d], [{'id': 'D1', 'titre': '', 'reference': 'Article L1225-71, Code du travail', 'texte': ''}, {'id': 'D2', 'titre': 'autre', 'reference': '', 'texte': ''}], 9000)
        self.assertEqual(sorted(demandes), [('Code du travail', 'L1225-71'), ('Code du travail', 'L1235-3-1')])      # ni l'accessoire, ni l'article cité une seule fois
        self.assertEqual([(x['id'], x['titre']) for x in r], [('D4', 'Article L1235-3-1')])

    def test_sans_source_on_le_dit(self):
        (out, lignes), _ = self.lire({'sources': [], 'trace': {'motif': 'aucune_source_utilisable', 'requetes': ['q']}})
        self.assertEqual(out, [])
        self.assertIn('Jurisprudence non consultée', lignes[0])

    def test_une_decision_deja_lue_suffit(self):
        (out, lignes), vus = self.lire({}, [{'id': 'D1', 'reference': 'décision n° 21-10.001', 'titre': 'Cass. soc.'}])
        self.assertEqual((out, lignes, vus), ([], [], []))


if __name__ == '__main__':
    unittest.main()
