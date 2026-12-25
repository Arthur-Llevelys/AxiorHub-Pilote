"""5.6.133 (lots IDX-03 et IDX-04) : pages difficiles, relecture, correction gardée. Données fictives, aucun réseau."""
from pathlib import Path
import shutil
import sqlite3
import unittest
from unittest.mock import patch

from agent import documents as D, pages133 as G
from agent.common import Stop
from agent.index import DocumentIndex
import test_v56133_versions as V

MID, CHEMIN = V.MID, '/Dossiers/DEMO/scan.pdf'
OCR = '[Texte OCR local : vérifier les noms, montants et dates sur l’original]\n'
TEXTE = '[Page 1]\n' + OCR + 'La garantie est de 1O0 000 € par sinistre, au bénéfice de la société Ardélune.\n[Page 2]\n[Page non lue]\n[Page 3]\n[Page blanche]\n[Page 4]\nArticle 4. Le présent contrat dure trois ans à compter de sa signature.'


class Pages(V.Base):
    def setUp(self):
        super().setUp()
        self.desk.db.close()
        self.desk.db = sqlite3.connect(Path(self.desk.c['state_dir']) / 'desk.sqlite3')   # la base réelle est un fichier : l'index y relit les corrections
        self.desk.db.row_factory = sqlite3.Row
        self.addCleanup(self.desk.db.close)
        self.dav = V.Dav()
        self.dav.poser(CHEMIN, TEXTE, 'v1', '01')
        self.lire_index()

    def lire_index(self):
        i = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})
        try:
            i.sync(self.dav, {'id': MID, 'path': '/Dossiers/DEMO', 'client_name': 'x'}, {})
        finally:
            i.db.close()

    def texte(self):
        i = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})
        try:
            return i.db.execute('SELECT text FROM docs').fetchone()[0], ' '.join(r[0] for r in i.db.execute('SELECT text FROM knowledge_chunks ORDER BY chunk_no'))
        finally:
            i.db.close()

    def test_provenance_d_une_piece_jointe(self):
        """IDX-02 : du courriel à la copie rangée ; une pièce déposée autrement n'a pas d'encart."""
        self.assertIsNone(G.provenance(self.desk, MID, CHEMIN))
        self.assertEqual(G.provenance_html(self.desk, MID, CHEMIN, str), '')
        self.desk.db.executescript("""CREATE TABLE IF NOT EXISTS mail_archives(id,headers_json,internaldate); CREATE TABLE IF NOT EXISTS mail_archive_links(id,archive_id,matter_id,confirmed_at);
            CREATE TABLE IF NOT EXISTS mail_archive_assets(link_id,kind,state,path,source_name,version);""")
        self.desk.db.execute("INSERT INTO mail_archives VALUES('a','{\"subject\": \"Vos <pièces>\", \"from\": \"client@exemple.test\", \"declared_date\": \"2026-03-04T09:00:00+00:00\"}','')")
        self.desk.db.execute("INSERT INTO mail_archive_links VALUES('l','a',?,'2026-03-05T08:00:00+00:00')", (MID,))
        self.desk.db.execute("INSERT INTO mail_archive_assets VALUES('l','attachment','verified',?,'Scan0001.pdf',2)", (CHEMIN,))
        p = G.provenance(self.desk, MID, CHEMIN)
        self.assertEqual((p['nom'], p['de'], p['courriel'], p['version']), ('Scan0001.pdf', 'client@exemple.test', 'Vos <pièces>', 2))
        self.assertIsNone(G.provenance(self.desk, 'AUTRE', CHEMIN))
        from html import escape
        rendu = G.provenance_html(self.desk, MID, CHEMIN, lambda x: escape(str(x)))
        self.assertIn('Vos &lt;pièces&gt;', rendu)
        self.assertIn('Scan0001.pdf', rendu)

    def cle(self, page):
        return G._cle(G.lire(self.texte()[0], page))

    def test_natures_et_causes(self):
        self.assertEqual([G.nature(TEXTE[a:b]) for _, a, b in G.pages(TEXTE)], ['reconnue', 'non_lue', 'blanche', 'texte'])
        self.assertEqual(G.pages('Sans marque'), [(0, 0, 11)])
        self.assertEqual([G.cas(x) for x in ('pdf_trop_long_ou_protege', 'ocr_qualite_insuffisante', 'extracteur_pdf_absent_installer_poppler', 'format_a_convertir_doc')], ['protege', 'illisible', 'panne', 'autre'])

    def test_corriger_garder_reposer_annuler(self):
        juste = 'La garantie est de 100 000 € par sinistre, au bénéfice de la société Ardélune.'
        a = G.corriger(self.desk, 'claire', MID, CHEMIN, 1, self.cle(1), juste)
        texte, passages = self.texte()
        self.assertIn('100 000 €', passages)
        self.assertNotIn('1O0', texte + passages)
        self.assertIn('[Page 4]\nArticle 4.', texte)                       # les autres pages ne bougent pas
        x = G.corrections(self.desk, MID, CHEMIN, 'v1')[0]
        self.assertEqual((x['par'], x['page'], x['annulee_le']), ('claire', 1, ''))
        self.assertIn('1O0 000', x['avant'])                               # l'ancienne lecture est gardée
        i = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})   # index refait : la même version retrouve la correction
        i.db.execute("UPDATE docs SET etag=''"); i.db.commit(); i.db.close()
        self.lire_index()
        self.assertIn('100 000 €', self.texte()[0])
        b = G.corriger(self.desk, 'claire', MID, CHEMIN, 1, self.cle(1), juste + ' Deuxième relecture.')
        with self.assertRaises(Stop):
            G.annuler(self.desk, 'claire', MID, CHEMIN, a)                    # seule la dernière s'annule
        G.annuler(self.desk, 'claire', MID, CHEMIN, b)
        self.assertNotIn('Deuxième', self.texte()[0])
        G.annuler(self.desk, 'claire', MID, CHEMIN, a)
        self.assertEqual(self.texte()[0], TEXTE)
        self.assertEqual(len(G.corrections(self.desk, MID, CHEMIN, 'v1')), 2)   # rien n'est effacé
        G.corriger(self.desk, 'claire', MID, CHEMIN, 1, self.cle(1), juste)
        self.dav.poser(CHEMIN, TEXTE.replace('trois ans', 'cinq ans'), 'v2', '02')
        self.lire_index()
        self.assertIn('1O0 000', self.texte()[0])                          # nouvelle version : aucune correction ancienne n'y est posée

    def test_refus(self):
        for vu, texte in (('autre', 'Texte'), (self.cle(1), ' '), (self.cle(1), 'x\n[Page 2]\ny'), (self.cle(4), 'x' * (G.MAX + 1))):
            with self.assertRaises(Stop):
                G.corriger(self.desk, 'claire', MID, CHEMIN, 1, vu, texte)
        self.ecartees.add(CHEMIN)
        self.assertEqual(self.vue(document=CHEMIN)[0], '422 Unprocessable Entity')
        self.assertNotIn('scan.pdf', self.vue()[1])
        self.ecartees.clear()
        self.noms.clear()
        self.assertEqual(self.vue()[0], '422 Unprocessable Entity')

    def vue(self, post=False, **k):
        with patch('agent.pages133._version', return_value='v1'):
            return G.page(self.desk, 'claire', '/p', 'jeton', {'affaire': MID, **k}, post)

    def test_ecran(self):
        s, h = self.vue()
        self.assertEqual(s, '200 OK')
        self.assertIn('Pages non lues ou presque vides', h)
        s, h = self.vue(document=CHEMIN)
        self.assertIn('<span>Page</span> 2', h)                            # la page non lue d'abord
        self.assertIn('vue=pages133&amp;image=1&amp;affaire=DOS-001', h)
        self.assertNotIn('[Page non lue]</textarea>', h)
        with patch('agent.pages133._original', return_value=b'%PDF'), patch('agent.pages133.relire', return_value=('Lu <b>', 62.4, 1)):
            s, h = self.vue(True, document=CHEMIN, page='2', geste='relire')
        self.assertIn('Lu &lt;b&gt;</textarea>', h)
        self.assertIn('Nouvelle lecture proposée, non enregistrée.', h)
        self.assertEqual(self.texte()[0], TEXTE)                           # proposer n'écrit rien
        s, h = self.vue(True, document=CHEMIN, page='2', geste='corriger', vu=self.cle(2), texte='Page 2 recopiée par l’avocat, quittance de 412,50 €.')
        self.assertIn('Correction enregistrée', h)
        self.assertIn('412,50', self.texte()[1])
        s, h = self.vue(True, document=CHEMIN, page='2', geste='corriger', vu='perime', texte='Autre')
        self.assertIn('a changé entre-temps', h)

    def test_piece_en_echec(self):
        i = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})
        i.db.execute("UPDATE docs SET text='',error='pdf_trop_long_ou_protege'"); i.db.commit(); i.db.close()
        self.assertIn('Pièce protégée ou trop longue', self.vue(document=CHEMIN)[1])
        self.assertIn('Nouvelle lecture demandée', self.vue(True, document=CHEMIN, geste='redemander')[1])
        self.lire_index()
        self.assertEqual(self.texte()[0], TEXTE)

    def test_tourner(self):
        img = b'P5\n3 2\n255\n' + bytes([1, 2, 3, 4, 5, 6])
        self.assertEqual(G.tourner(img, 1), b'P5\n2 3\n255\n' + bytes([4, 1, 5, 2, 6, 3]))
        self.assertEqual(G.tourner(G.tourner(img, 1), 3), img)
        self.assertEqual(G.tourner(G.tourner(img, 2), 2), img)

    def test_scan_tourne_relu(self):
        """Vrais outils du poste : page numérisée à l’envers, relue et redressée."""
        from agent.cabinet_docs33 import _pdfium
        if not shutil.which(str(D._tool('tesseract'))) or (D._poppler_missing() and _pdfium() is None):
            self.skipTest('outils de lecture des scans absents')
        lignes = ['Contrat de maintenance entre la commune de Villeneuve', 'et la societe Ardelune, signe le 14 mars 2026.', 'Le prix annuel est de 12 480 euros hors taxes.', 'Il est payable en quatre termes egaux.',
                  'Le premier terme est du le premier avril 2026.', 'La garantie couvre les pieces et la main-d-oeuvre.']
        flux = 'BT /F1 20 Tf 60 740 Td 34 TL ' + ' '.join('(%s) Tj T*' % x for x in lignes) + ' ET'
        objets = ['<</Type/Catalog/Pages 2 0 R>>', '<</Type/Pages/Kids[3 0 R]/Count 1>>', '<</Type/Page/Parent 2 0 R/Rotate 180/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>',
                  '<</Length %d>>stream\n%s\nendstream' % (len(flux), flux), '<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
        brut, places = b'%PDF-1.4\n', []
        for n, o in enumerate(objets, 1):
            places.append(len(brut))
            brut += ('%d 0 obj%s endobj\n' % (n, o)).encode()
        table = len(brut)
        brut += ('xref\n0 6\n0000000000 65535 f \n' + ''.join('%010d 00000 n \n' % p for p in places) + 'trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % table).encode()
        texte, confiance, quarts = G.relire(brut, 'a.pdf', 1)
        self.assertIn('12 480', texte)
        self.assertIn('14 mars 2026', texte)
        self.assertNotEqual(quarts, 0)                                     # lue seulement une fois tournée
        self.assertGreater(confiance, 80)
        genre, octets = G.apercu(brut, 'a.pdf', 1)
        self.assertEqual((genre, octets[:4]), ('image/png', b'\x89PNG'))
        with patch('agent.pages133._original', return_value=brut):
            demande = {'affaire': MID, 'document': CHEMIN, 'page': '1'}
            self.assertEqual(G.image(self.desk, 'claire', demande)['kind'], 'image/png')
            self.assertEqual(G.image(self.desk, 'claire', {**demande, 'page': '9'})['status'], '404 Not Found')
            self.ecartees.add(CHEMIN)
            self.assertEqual(G.image(self.desk, 'claire', demande)['status'], '404 Not Found')


if __name__ == '__main__':
    unittest.main()
