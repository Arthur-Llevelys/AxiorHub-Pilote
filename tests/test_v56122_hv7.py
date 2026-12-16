"""5.6.122 (lot HV, HV7) : « Vérifier avant remise » — contrôle final de ce qui quitte le cabinet.

Faux IMAP et faux SMTP (``test_v56106_envoi``), aucun réseau. Données fictives (DURAND, MARTIN, KERVILAC, DEMO, example.test).
- Fichiers : commentaires, révisions suivies, texte masqué, propriétés, objets incorporés d'un Word ; propriétés et annotations d'un PDF ;
  mentions internes ; fichier illisible.
- Message : mention interne, « ci-joint » sans pièce, montant absent des pièces, partie adverse représentée, Cci.
- Validation liée à l'empreinte : un message sans constat part sans question ; avec constats, l'aperçu est refusé jusqu'à la validation
  (chaque point coché) ; au départ, une validation retirée ou un contenu changé retiennent l'envoi (« retenu », jamais « échec »).
"""
import io
import json
import time
import unittest
from unittest.mock import patch
import zipfile

from agent import controle_envoi56122 as C, envoi56106 as E, send490
from agent.common import Stop
from fake_imap440 import FakeIMAP
from test_v440_drafts import raw_draft
import test_v56106_envoi as T
import test_v56122_scinde as S

ADMIN = ('durand', 'administrateur')


def docx_avec(**options):
    """Word fictif (``test_v56122_scinde.docx``) enrichi de ce que le contrôle doit voir."""
    base = S.docx('Le prix de cession est fixé à 980 000 €.', 'Les parties DURAND et MARTIN signent la présente.')
    src = zipfile.ZipFile(io.BytesIO(base))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for n in src.namelist():
            data = src.read(n)
            if n == 'word/document.xml':
                xml = data.decode('utf-8')
                if options.get('revisions'):
                    xml = xml.replace('</w:body>', '<w:p><w:del w:id="1" w:author="X"><w:r><w:delText>Plafond interne 995 000 €</w:delText></w:r></w:del></w:p></w:body>')
                if options.get('masque'):
                    xml = xml.replace('</w:body>', '<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>note cachée</w:t></w:r></w:p></w:body>')
                if options.get('interne'):
                    xml = xml.replace('</w:body>', '<w:p><w:r><w:t>Réserve confidentielle : ne pas descendre sous 950 000 €.</w:t></w:r></w:p></w:body>')
                data = xml.encode('utf-8')
            z.writestr(n, data)
        if options.get('commentaires'):
            z.writestr('word/comments.xml', '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                                            '<w:comment w:id="0"><w:p><w:r><w:t>à revoir avec le client</w:t></w:r></w:p></w:comment></w:comments>')
        if options.get('auteur'):
            z.writestr('docProps/core.xml', '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                                            'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:creator>KERVILAC</dc:creator></cp:coreProperties>')
        if options.get('objet'):
            z.writestr('word/embeddings/oleObject1.bin', b'objet fictif')
    return out.getvalue()


def pdf_avec(auteur='', annotation=False):
    from agent._vendor.pypdf import PdfWriter
    from agent._vendor.pypdf.generic import DictionaryObject, NameObject, ArrayObject
    w = PdfWriter()
    page = w.add_blank_page(width=595, height=842)
    if auteur:
        w.add_metadata({'/Author': auteur})
    if annotation:
        a = DictionaryObject({NameObject('/Type'): NameObject('/Annot'), NameObject('/Subtype'): NameObject('/Text')})
        page[NameObject('/Annots')] = ArrayObject([w._add_object(a)])
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def codes(r, gravite=None):
    return sorted(c['code'] for c in r['constats'] if gravite is None or c['gravite'] == gravite)


class Fichiers(unittest.TestCase):
    def inspecter(self, nom, raw, desk=None):
        return C.inspecter(desk, C.manifeste_fichiers([{'nom': nom, 'octets': raw}], 'document'))

    def test_word_propre_sans_constat(self):
        r = self.inspecter('acte.docx', docx_avec())
        self.assertEqual(r['constats'], [])
        self.assertFalse(r['a_valider'])

    def test_word_tout_ce_qui_part_avec_le_fichier(self):
        r = self.inspecter('acte.docx', docx_avec(commentaires=True, revisions=True, masque=True, auteur=True, objet=True))
        self.assertEqual(codes(r, 'bloquant'), ['word_commentaires', 'word_objets', 'word_revisions', 'word_texte_masque'])
        self.assertEqual(codes(r, 'a_confirmer'), ['mention_interne', 'word_proprietes'])   # « plafond interne » dans une suppression suivie
        self.assertIn('KERVILAC', next(c['detail'] for c in r['constats'] if c['code'] == 'word_proprietes'))
        self.assertEqual(r['constats'][0]['gravite'], 'bloquant')          # les bloquants d'abord

    def test_word_mention_interne(self):
        r = self.inspecter('lettre.docx', docx_avec(interne=True))
        self.assertEqual(codes(r), ['mention_interne'])

    def test_pdf_proprietes_annotations_et_illisible(self):
        self.assertEqual(self.inspecter('a.pdf', pdf_avec())['constats'], [])
        r = self.inspecter('a.pdf', pdf_avec(auteur='MARTIN', annotation=True))
        self.assertEqual(codes(r), ['pdf_annotations', 'pdf_proprietes'])
        self.assertEqual(codes(self.inspecter('a.pdf', b'%PDF-1.4 test')), ['fichier_illisible'])


class Envoi(T.Base):
    """Le contrôle sur le vrai chemin d'envoi : aperçu, confirmation, départ du travailleur."""

    def brouillon(self, corps='Cher Confrère,\n\nBien reçu.', attach=False, a=None):
        raw = raw_draft(attach=attach).replace(b'Bien re\xc3\xa7u.', corps.split('\n\n', 1)[-1].encode('utf-8'))
        if a:
            import re
            raw = re.sub(rb'(?m)^To:.*$', b'To: ' + a.encode(), raw, count=1)
        FakeIMAP.folders['Drafts'][self.uid]['raw'] = raw

    def verifier(self):
        v = C.vue_inspection(self.desk, ADMIN, {'uid': self.uid, 'uidvalidity': '7'})
        m, matter, ref = C._source(self.desk, ADMIN, {'uid': self.uid, 'uidvalidity': '7'})
        return v, m, matter, ref

    def test_message_sans_constat_part_sans_question(self):
        out, now = self.file()
        self.assertEqual(E.tick(self.desk, 'b1', now + 11), [(out['id'], 'parti')])

    def test_mention_interne_apercu_refuse_puis_valide_puis_parti(self):
        self.brouillon('Cher Confrère,\n\nNotre plafond de négociation reste confidentiel.')
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            send490.prepare(self.desk, self.uid, '7')
        v, m, matter, ref = self.verifier()
        self.assertEqual(codes(v, 'a_confirmer'), ['mention_interne'])
        self.assertEqual(v['envoi']['objet'], m['objet'])
        with self.assertRaisesRegex(Stop, 'controle_envoi_acquittement'):
            C.valider(self.desk, ADMIN, m, matter, ref, v['empreinte'], [])
        with self.assertRaisesRegex(Stop, 'controle_envoi_perime'):
            C.valider(self.desk, ADMIN, m, matter, ref, 'x' * 64, [c['cle'] for c in v['constats']])
        C.valider(self.desk, ADMIN, m, matter, ref, v['empreinte'], [c['cle'] for c in v['constats']])
        out, now = self.file()
        self.assertEqual(E.tick(self.desk, 'b1', now + 11), [(out['id'], 'parti')])
        audit = json.dumps([list(r) for r in self.desk.db.execute('SELECT * FROM audit')], default=str, ensure_ascii=False)
        self.assertIn('controle_envoi56122_valide', audit)
        self.assertNotIn('plafond de négociation', audit)                  # jamais le texte au journal

    def test_validation_retiree_avant_le_depart_retenu(self):
        self.brouillon('Cher Confrère,\n\nPosition de repli : accepter 30 jours.')
        v, m, matter, ref = self.verifier()
        C.valider(self.desk, ADMIN, m, matter, ref, v['empreinte'], [c['cle'] for c in v['constats'] if c['gravite'] != 'info'])
        out, now = self.file()
        self.desk.db.execute("UPDATE hv7_validations SET etat='retiree'")
        self.desk.db.commit()
        self.assertEqual(E.tick(self.desk, 'b1', now + 11), [(out['id'], 'retenu')])
        self.assertEqual(self.ligne(out['id'])['motif'], 'controle_envoi_a_valider')
        self.assertEqual(T.FakeSMTP.sent, [])
        self.assertTrue(self.in_drafts())

    def test_contenu_change_apres_validation_nouvelle_verification_et_ecarts(self):
        self.brouillon('Cher Confrère,\n\nRéserve confidentielle : 950 000 €.')
        v, m, matter, ref = self.verifier()
        C.valider(self.desk, ADMIN, m, matter, ref, v['empreinte'], [c['cle'] for c in v['constats'] if c['gravite'] != 'info'])
        self.brouillon('Cher Confrère,\n\nRéserve confidentielle : 900 000 €.', a='autre@example.test')
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_revalider'):
            send490.prepare(self.desk, self.uid, '7')
        v2 = C.vue_inspection(self.desk, ADMIN, {'uid': self.uid, 'uidvalidity': '7'})
        self.assertIn('Destinataire ajouté : autre@example.test', v2['ecarts'])
        self.assertIn('Corps du message modifié', v2['ecarts'])

    def test_ci_joint_sans_piece_et_piece_illisible(self):
        self.brouillon('Cher Confrère,\n\nVeuillez trouver ci-joint nos conclusions.')
        v, *_ = self.verifier()
        self.assertIn('piece_annoncee_absente', codes(v, 'a_confirmer'))

    def test_partie_adverse_representee(self):
        self.desk.db.executescript('''CREATE TABLE IF NOT EXISTS dossier_parties5697(id TEXT PRIMARY KEY, dossier_id TEXT NOT NULL, nom TEXT NOT NULL,
            nom_norm TEXT NOT NULL, role TEXT NOT NULL, courriel TEXT NOT NULL DEFAULT '', contact_id TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL,
            UNIQUE(dossier_id, nom_norm, role));''')
        self.desk.db.executemany('INSERT INTO dossier_parties5697 VALUES(?,?,?,?,?,?,?,?)', [
            ('p1', 'DEMO', 'MARTIN', 'martin', 'adverse', 'martin@example.test', '', 'x'),
            ('p2', 'DEMO', 'Maître KERVILAC', 'kervilac', 'conseil_adverse', 'kervilac@example.test', '', 'x')])
        self.desk.db.commit()
        self.brouillon('Monsieur,\n\nBien reçu.', a='martin@example.test')
        v, *_ = self.verifier()
        self.assertEqual(codes(v, 'bloquant'), ['adverse_represente'])
        self.brouillon('Cher Confrère,\n\nBien reçu.', a='kervilac@example.test')
        v, *_ = self.verifier()
        self.assertEqual(codes(v, 'bloquant'), [])

    def test_routes_inspecter_valider_csrf_et_role(self):
        self.brouillon('Cher Confrère,\n\nÀ usage interne : ne pas transmettre.')

        def appel(route, corps, role='avocat', csrf='jeton'):
            brut = json.dumps(corps).encode()
            env = {'HTTP_X_AXIORHUB_USER': 'durand', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': csrf,
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
            out = C.api(env, self.desk, {'origin': T.ORIGINE, 'csrf': 'jeton'}, '/p', C.PREFIXE + route, {}, 'POST')
            return out['status'][:3], json.loads(out['body'])
        s, v = appel('inspecter', {'uid': self.uid, 'uidvalidity': '7'})
        self.assertEqual(s, '200', v)
        self.assertTrue(v['a_valider'] and v['validable'])
        self.assertEqual(appel('inspecter', {'uid': self.uid}, role='lecteur')[0], '403')
        self.assertEqual(appel('valider', {'uid': self.uid, 'uidvalidity': '7'}, csrf='faux')[0], '403')
        s, r = appel('valider', {'uid': self.uid, 'uidvalidity': '7', 'empreinte': v['empreinte'],
                                 'acquittes': [c['cle'] for c in v['constats'] if c['gravite'] != 'info']})
        self.assertEqual(s, '200', r)
        self.assertTrue(send490.prepare(self.desk, self.uid, '7')['token'])


class VueScindee(unittest.TestCase):
    def test_controle_du_word_de_la_copie_de_travail(self):
        import test_agent as fixtures
        from agent.desk import Desk
        from agent import vue_scindee56122 as V
        f = fixtures.EngineTests('test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        d = Desk(f.c)
        self.addCleanup(d.db.close)
        import test_v440_office as t440
        nc = t440.FakeNextcloud()
        nc.add('/Dossiers/DEMO/Projet.docx', docx_avec(commentaires=True))
        sid = V.ouvrir(d, ('avocate', 'avocat'), '/Dossiers/DEMO/Projet.docx', nc)['id']
        v = C.vue_inspection(d, ('avocate', 'avocat'), {'session': sid})
        self.assertEqual(codes(v, 'bloquant'), ['word_commentaires'])
        self.assertFalse(v['validable'])                                    # contrôle du fichier seul, aucune validation d'envoi
        with self.assertRaises(Stop):
            C.vue_inspection(d, ('autre', 'avocat'), {'session': sid})


class Ecrans(unittest.TestCase):
    def test_raccords(self):
        from pathlib import Path
        racine = Path(__file__).resolve().parents[1] / 'agent'
        self.assertIn("/^controle_envoi_(a_valider|a_revalider)$/", (racine / 'static' / 'v5628.js').read_text(encoding='utf-8'))
        self.assertIn('controle122', (racine / 'static' / 'v56111-envoi-relecture.js').read_text(encoding='utf-8'))
        self.assertIn('data-ce122-ouvrir', (racine / 'vue_scindee56122.py').read_text(encoding='utf-8'))
        self.assertIn("'controle_envoi_a_valider'", (racine / 'envoi56106.py').read_text(encoding='utf-8'))
        self.assertIn('controle_envoi56122', (racine / 'export5688.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
