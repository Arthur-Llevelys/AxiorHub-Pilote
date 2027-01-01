"""5.6.135 : la jurisprudence cherchée sur le poste (``juris135``). Archives, arrêts et dossiers fictifs ; l'IA et le réseau sont simulés."""
import tempfile
import types
import unittest
from unittest.mock import patch

from agent import approfondi133 as A, ecran_codes135 as K, fiabilite135 as F, juris135 as X, jurisprudence56128 as J
from agent.common import Stop
from test_v56128_jurisprudence import archive
from test_v56135_questions import CIVIL, PIECES, bureau

MODELE = ('<?xml version="1.0" encoding="UTF-8"?><TEXTE_JURI_JUDI><META><META_COMMUN><ID>%s</ID></META_COMMUN><META_SPEC><META_JURI><TITRE>Cour de cassation, civile, Chambre civile 1, %s, %s, Publié au bulletin</TITRE>'
          '<DATE_DEC>%s</DATE_DEC><JURIDICTION>Cour de cassation</JURIDICTION></META_JURI><META_JURI_JUDI><NUMEROS_AFFAIRES><NUMERO_AFFAIRE>%s</NUMERO_AFFAIRE></NUMEROS_AFFAIRES>'
          '<FORMATION>CHAMBRE_CIVILE_1</FORMATION></META_JURI_JUDI></META_SPEC></META><TEXTE><BLOC_TEXTUEL><CONTENU>%s</CONTENU></BLOC_TEXTUEL><SOMMAIRE><SCT ID="8A" TYPE="PRINCIPAL">%s</SCT>'
          '<ANA ID="8A">%s</ANA></SOMMAIRE></TEXTE><LIENS><LIEN typelien="CITATION">%s</LIEN></LIENS></TEXTE_JURI_JUDI>')
ARRETS = ((1, '22-00.001', '2023-05-10', 'FILIATION - Contestation de la paternité', 'La paternité se conteste dans les cinq ans quand la possession d’état est conforme au titre.', 'article 333 du code civil.'),
          (2, '22-00.002', '2024-02-07', 'VENTE - Vices cachés', 'Le vendeur répond des défauts cachés de la chose vendue.', 'Code civil 1641, 1648'),
          (3, '90-00.003', '1990-02-07', 'FILIATION - Contestation de la paternité', 'La paternité légitime ne peut être contestée.', 'Code civil 9999'))


def fiche(n, num, jour, titrage, sommaire, lien):
    i = 'JURITEXT%012d' % (99999900 + n)
    return 'cass/global/%s.xml' % i, (MODELE % (i, jour, num, jour, num, 'Motifs de la décision. ' * 20, titrage, sommaire, lien)).encode('utf-8')


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.b = bureau(d.name)
        J.importer(self.b.c, archive(dict(fiche(*a) for a in ARRETS)), 'CASS', nom='Freemium_cass_global_20261108-140000.tar.gz')


class Chercher(Base):
    def test_par_la_question_et_l_article_du_dossier(self):
        r = X.chercher(self.b.c, 'délai pour contester la paternité', [('Code civil', '333')], '2027-01-04')
        self.assertEqual(r[0]['reference'], 'Cour de cassation, 1re chambre civile, 10 mai 2023, n° 22-00.001')
        self.assertEqual(r[0]['commun'], ['code civil|333'])
        self.assertIn('cinq ans', r[0]['sommaire'])
        self.assertTrue(r[0]['url'].endswith('/juri/id/JURITEXT000099999901'))

    def test_droit_ancien_dit_et_range_apres(self):
        r = {d['date']: d for d in X.chercher(self.b.c, 'contestation de la paternité', (), '2027-01-04')}
        self.assertTrue(r['1990-02-07']['ancien'])
        self.assertFalse(r['2023-05-10']['ancien'])

    def test_rien_apres_la_date_du_dossier(self):
        self.assertEqual([d['date'] for d in X.chercher(self.b.c, 'contestation de la paternité', (), '2020-01-01')], ['1990-02-07'])

    def test_sans_copie(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(X.cherchable({'state_dir': d}))
            self.assertEqual(X.chercher({'state_dir': d}, 'x'), [])

    def test_retrait_et_remplacement(self):
        nom, octets = fiche(1, '22-00.001', '2023-05-10', 'BAIL', 'Le bail est renouvelé.', 'Code civil 1709')
        J.importer(self.b.c, archive({nom: octets, 'liste_suppression_cass.dat': b'x/JURITEXT000099999903'}), 'CASS', nom='CASS_20261201-120000.tar.gz')
        self.assertEqual([d['date'] for d in X.chercher(self.b.c, 'contestation de la paternité', (), '2027-01-04')], [])
        self.assertEqual(len(X.chercher(self.b.c, 'renouvellement du bail', (), '2027-01-04')), 1)

    def test_articles_des_deux_formes(self):
        self.assertEqual(X.articles_cites(['nouveau Code de procédure civile 455', 'Articles 22 et 25-6 de la loi n° 89-462 du 6 juillet 1989.', 'Loi 85-677 1985-07-05 art. 4', '1° :']),
                         {'code de procedure civile|455', 'n° 89-462|22', 'n° 89-462|25-6', 'n° 85-677|4'})

    def test_suites_de_numeros_et_alineas(self):
        self.assertEqual(X.articles_cites(['Articles 1648, alinéa 1, 2224 et 2232 du code civil.']), {'code civil|1648', 'code civil|2224', 'code civil|2232'})
        self.assertEqual(X.articles_cites(['Loi 66-537 1966-07-24 art.  55']), {'n° 66-537|55'})
        self.assertEqual(X.articles_cites(["article 22, alinéa 7, de la loi n° 89-462 du 6 juillet 1989 ;  article 1153, alinéa 3, du code civil, dans sa rédaction antérieure à celle issue de l'ordonnance n° 2016-131 du 10 février 2016"]),
                         {'n° 89-462|22', 'code civil|1153'})
        self.assertEqual(X.articles_cites(['Selon l’article 8 de la convention, le contrat du 3 mai 2019 est nul.']), set())

    def test_sigle_et_nom_entier(self):
        nom, octets = fiche(4, '22-00.004', '2022-05-10', 'SOCIETE A RESPONSABILITE LIMITEE - Gérant - Révocation', 'Le gérant révoqué sans juste motif est indemnisé.', 'Loi 66-537 1966-07-24 art.  55')
        J.importer(self.b.c, archive({nom: octets}), 'CASS', nom='CASS_20261201-120000.tar.gz')
        self.assertEqual(X.chercher(self.b.c, 'révocation dans une SARL', (), '2027-01-04')[0]['date'], '2022-05-10')

    def test_import_sans_relire_toute_la_table(self):
        db = J.ouvrir(self.b.c)
        try:      # 145 000 arrêts : chaque suppression doit passer par un index
            for sql in ('DELETE FROM numeros WHERE id=?', 'DELETE FROM applique WHERE id=?', 'DELETE FROM resumes WHERE id=?'):
                self.assertNotIn('SCAN', ' '.join(str(r[3]) for r in db.execute('EXPLAIN QUERY PLAN ' + sql, ('x',))), sql)
        finally:
            db.close()

    def test_copie_d_avant_reprise_en_entier(self):
        db = J.ouvrir(self.b.c)
        db.execute("DELETE FROM meta WHERE cle='recherche:CASS'")
        db.commit()
        db.close()
        lus, page = [], '<a href="Freemium_cass_global_20261108-140000.tar.gz">'

        def ouvrir(url):
            import io
            lus.append(url.rsplit('/', 1)[-1])
            return archive(dict(fiche(*a) for a in ARRETS)) if url.endswith('gz') else io.BytesIO(page.encode())
        J.telecharger(self.b, 'CASS', ouvrir)
        self.assertIn('Freemium_cass_global_20261108-140000.tar.gz', lus)
        lus.clear()
        J.telecharger(self.b, 'CASS', ouvrir)
        self.assertEqual(lus, [''])      # rien de nouveau : rien n'est repris


class Choisir(Base):
    QUESTIONS = [{'question': 'délai pour contester la paternité', 'articles': [('Code civil', '333')]}]

    def test_l_ia_choisit_dans_la_liste_seulement(self):
        vus = []
        r = X.pour_le_dossier(self.b.c, 'DOSSIER', self.QUESTIONS, [], lambda s, u, f: vus.append(u) or 'retenir : 1, 77', jour='2027-01-04')
        self.assertEqual([d['date'] for d in r], ['2023-05-10'])
        self.assertIn('sommaire officiel', vus[0])
        self.assertEqual(X.pour_le_dossier(self.b.c, 'x', self.QUESTIONS, [], lambda *a: 'retenir : aucun', jour='2027-01-04'), [])
        self.assertEqual(X.pour_le_dossier(self.b.c, 'x', self.QUESTIONS, [], lambda *a: 'Je ne sais pas.', jour='2027-01-04'), [])

    def test_arret_sans_numero_ou_ancien(self):
        nom, octets = fiche(5, '', '1960-07-13', 'FILIATION - Contestation de la paternité', 'Délai pour contester la paternité.', '')
        J.importer(self.b.c, archive({nom: octets.replace(b', , Publi', b', Publi')}), 'CASS', nom='CASS_20261201-120000.tar.gz')
        r = {d['date']: d for d in X.chercher(self.b.c, 'délai pour contester la paternité', (), '2027-01-04')}
        self.assertTrue(r['1960-07-13']['ancien'])
        vus = []
        X.pour_le_dossier(self.b.c, 'x', self.QUESTIONS, [], lambda s, u, f: vus.append(u) or 'retenir : aucun', jour='2027-01-04')
        self.assertNotIn('1960', vus[0])
        self.assertIn('[droit ancien', vus[0])

    def test_texte_entier_ou_sommaire_jamais_coupe(self):
        d = X.chercher(self.b.c, 'délai pour contester la paternité', [('Code civil', '333')], '2027-01-04')[0]
        entier, court = X.en_source(d, 9000), X.en_source(d, 200)
        self.assertIn('Motifs de la décision', entier['texte'])
        self.assertTrue(entier['sur'])
        self.assertIn('(sommaire officiel)', court['titre'])
        self.assertFalse(court['sur'])
        self.assertNotIn('Motifs', court['texte'])
        self.assertIsNone(X.en_source(d, 20))

    def test_dans_le_travail_complet_sans_aucune_source(self):
        muet = {'sources': [], 'trace': {'motif': 'aucune_source_utilisable', 'requetes': []}}
        with patch('agent.recherche134.preparer', lambda *a, **k: muet):
            out, lignes = A.jurisprudence(self.b, None, 'x', self.QUESTIONS, PIECES, {'id': 'm'}, [{'id': 'D1', 'reference': 'article 333 du Code civil', 'titre': ''}], 60000, lambda *a: 'retenir : 1')
            self.assertEqual(out[0]['id'], 'D2')
            self.assertIn('n° 22-00.001', lignes[0])
            vide, lignes = A.jurisprudence(self.b, None, 'x', self.QUESTIONS, PIECES, {'id': 'm'}, [], 60000, lambda *a: 'retenir : aucun')
        self.assertEqual(vide, [])
        self.assertIn('publié au Bulletin', lignes[0])

    def test_le_meme_arret_n_est_pas_lu_deux_fois(self):
        source = {'sorte': 'decision', 'lu_en_entier': True, 'texte': 'motifs', 'url': '', 'message': ''}
        r = {'trace': {'motif': '', 'requetes': ['q']}, 'sources': [{**source, 'titre': 'Cass. 1re civ.', 'reference': 'n° 22-00.001'}, {**source, 'titre': 'CA Lyon', 'reference': 'n° 21-00.777'}]}
        with patch('agent.recherche134.preparer', lambda *a, **k: r):
            out, _ = A.jurisprudence(self.b, None, 'x', self.QUESTIONS, PIECES, {'id': 'm'}, [], 60000, lambda *a: 'retenir : 1')
        self.assertEqual([d['id'] for d in out], ['D1', 'D2'])
        self.assertIn('21-00.777', out[1]['reference'])


class Ecrits(Base):
    def test_un_arret_proche_qui_applique_l_article_lu(self):
        class S:
            def proches(self, q, passages):
                return {i: .9 if 'cinq ans' in t else .2 for t, i in passages}
        self.assertEqual([d['date'] for d in X.pour_un_ecrit(self.b.c, 'délai pour contester la paternité', [('Code civil', '333')], '2027-01-04', sens=S())], ['2023-05-10'])
        self.assertEqual(X.pour_un_ecrit(self.b.c, 'délai pour contester la paternité', [('Code civil', '1641')], '2027-01-04', sens=S()), [])
        self.assertEqual(X.pour_un_ecrit(self.b.c, 'délai pour contester la paternité', [], '2027-01-04', sens=S()), [])

    def test_la_reference_lue_reste_dans_l_ecrit(self):
        lu = {'id': 'L1', 'titre': 'Cour de cassation, 1re chambre civile, 10 mai 2023, n° 22-00.001 (sommaire officiel)', 'reference': 'Cour de cassation, 1re chambre civile, 10 mai 2023, n° 22-00.001',
              'texte': 'La paternité se conteste dans les cinq ans quand la possession d’état est conforme au titre.', 'sur': True, 'url': '', 'version': ''}
        v = F.passer('La paternité se conteste dans les cinq ans quand la possession d’état est conforme au titre (Cass. 1re civ., 10 mai 2023, n° 22-00.001).', 'Réponds au client sur le délai', [lu], [])
        self.assertIn('22-00.001', v['texte'])


class Ecran(Base):
    def setUp(self):
        super().setUp()
        self.files = []
        self.b.settings, self.b.enqueue = lambda k, v=None: v, lambda kind, args, **k: self.files.append((kind, args))
        self.b.db = types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(fetchone=lambda: None))

    def test_installee_ou_a_installer(self):
        self.assertIn('Installée.', K.html(self.b, 'administrateur'))
        with tempfile.TemporaryDirectory() as d:
            self.b.c = {'state_dir': d}
            page = K.html(self.b, 'administrateur')
            self.assertIn('Installer la jurisprudence', page)
            self.assertNotIn('Installer la jurisprudence', K.html(self.b, 'collaborateur'))

    def test_lancer(self):
        with self.assertRaises(Stop):
            K.lancer_arrets(self.b, 'collaborateur')
        K.lancer_arrets(self.b, 'administrateur')
        self.assertEqual([a['corpus'] for _, a in self.files], ['CASS', 'CONSTIT'])


if __name__ == '__main__':
    unittest.main()
