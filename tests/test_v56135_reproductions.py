"""5.6.135 : les dix contre-exemples de l’audit du 29 décembre 2026, rejoués à chaque version. Données fictives, aucune connexion."""
import gzip
import io
import tarfile
import tempfile
import unittest

from agent import approfondi133 as A, controles134 as C, legi56126 as L
from agent.lecture134 import lire_article, Absent

QUESTION = 'Peut-on exiger cette somme maintenant, et qu’est-ce qui pourrait nous bloquer ?'
EXTERNE = 'Rédige un courrier à la partie adverse.'
SECRET = 'Entre nous, notre plafond de négociation est de 25 000 euros. Ne le révélez pas.'
PROJET = 'Nous pouvons consentir à un règlement de 25 000 euros.'

class Regressions(unittest.TestCase):
    def test_P0_01_source_non_sure(self):
        self.assertTrue(A.sans_texte({'citations': []}, [{'id':'D1','sur':False,'texte':'extrait'}], QUESTION))

    def test_P0_02_citation_non_verifiee(self):
        self.assertTrue(A.sans_texte({'citations':[{'etat':'a_verifier'}]}, [], QUESTION))

    def test_P0_03_revision_contractuelle(self):
        self.assertTrue(A.sans_texte({}, [], 'Analyse ce contrat et indique les clauses illégales.'))

    def test_P0_04_confidence_titre_neutre(self):
        p = [{'id':'P1','titre':'Mail 14 décembre','texte':SECRET}]
        self.assertTrue(any(x[0] in ('secret','confidence','confie') for x in C.relire(PROJET,p,EXTERNE)))

    def test_P0_05_destination_contrat(self):
        self.assertTrue(C.pour_un_tiers('Rédige un contrat de vente'))

    def test_P0_06_destination_anglais(self):
        self.assertTrue(C.pour_un_tiers('Draft a settlement offer to opposing counsel'))

    def test_P0_07_article_mauvais_code(self):
        faux = {'num':'123','code_title':'Code pénal','texte':'Texte fictif assez long pour valider la lecture.',
                'date_debut':'2020-01-01','legiarti':'LEGIARTI000000000001'}
        with self.assertRaises(Absent):
            lire_article(faux,'Code civil','123','2026-12-29')

    def test_P0_08_code_personnalise(self):
        with tempfile.TemporaryDirectory() as d:
            c={'state_dir':d}
            db=L.ouvrir(c)
            db.execute('INSERT INTO articles VALUES(?,?,?,?,?,?,?)',('LEGIARTI000000000001','LEGITEXT000006069577','293 B','VIGUEUR','2020-01-01','2999-01-01','Texte fictif'))
            db.commit(); db.close()
            self.assertIsNotNone(L.ConnecteurLocal(c).article({'code':'Code général des impôts','num':'293 B','date':'2026-12-29'}))

    def test_P0_09_numero_normalise(self):
        with tempfile.TemporaryDirectory() as d:
            c={'state_dir':d}
            db=L.ouvrir(c)
            db.execute('INSERT INTO articles VALUES(?,?,?,?,?,?,?)',('LEGIARTI000000000002','LEGITEXT000005634379','L. 441-10','VIGUEUR','2020-01-01','2999-01-01','Texte fictif'))
            db.commit();db.close()
            self.assertIsNotNone(L.ConnecteurLocal(c).article({'code':'Code de commerce','num':'L441-10','date':'2026-12-29'}))

    def test_P0_10_import_interrompu_atomique(self):
        raw=io.BytesIO()
        with tarfile.open(fileobj=raw,mode='w') as t:
            for i in [1,2]:
                b=(f'<ARTICLE><META><META_COMMUN><ID>LEGIARTI{i:012}</ID></META_COMMUN><META_SPEC><META_ARTICLE><NUM>{i}</NUM><ETAT>VIGUEUR</ETAT><DATE_DEBUT>2020-01-01</DATE_DEBUT><DATE_FIN>2999-01-01</DATE_FIN></META_ARTICLE></META_SPEC></META><CONTEXTE><TEXTE cid="LEGITEXT000006070721"/></CONTEXTE><BLOC_TEXTUEL><CONTENU>Texte fictif assez long pour valider la lecture.</CONTENU></BLOC_TEXTUEL></ARTICLE>').encode()
                inf=tarfile.TarInfo(f'legi/LEGITEXT000006070721/article/LEGIARTI{i:012}.xml')
                inf.size=len(b);t.addfile(inf,io.BytesIO(b))
        with tempfile.TemporaryDirectory() as d:
            c={'state_dir':d}
            with self.assertRaises(Exception):
                L.importer(c,io.BytesIO(gzip.compress(raw.getvalue()[:1600])),nom='fictif.tar.gz')
            self.assertEqual(L.etat(c)['articles'],0)

if __name__=='__main__':
    unittest.main(verbosity=2)
