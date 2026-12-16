"""5.6.122 (lot RW2) : vue scindée « Rédiger à deux » — révisions Word écrites dans le fichier, propositions décidées une à une, nouvelle
version à côté de l'original, jamais de remplacement.

Faux Nextcloud (``test_v440_office.FakeNextcloud``), faux modèle, aucun réseau. Données fictives (DURAND, MARTIN, ZORVAL, DOS-001).
"""
import io
import json
import re
import unittest
import unittest.mock
import zipfile

import test_agent as fixtures
import test_v440_office as t440
import test_v56122_rediger as tr
from agent import bibliotheque5639 as L, docx_suivi56122 as D, vue_scindee56122 as V
from agent.common import Stop
from agent.desk import Desk

CHEMIN = '/Dossiers/DEMO/CGV fictives ZORVAL.docx'


def docx(*lignes):
    return L.build_docx([(t, 'normal') for t in lignes], notice=False)


class Modele:
    def __init__(self, reponse):
        self.reponse, self.appels = reponse, []

    def complete(self, messages, temperature=None, max_tokens=0):
        self.appels.append(messages)
        return json.dumps(self.reponse, ensure_ascii=False)


class Revisions(unittest.TestCase):
    def test_insertion_remplacement_commentaire_en_revisions_word(self):
        raw = docx('CONDITIONS GÉNÉRALES', 'Le délai de rétractation est de sept jours pour MARTIN.', 'Clause finale.')
        b = D.blocs(raw)
        out = D.appliquer(raw, [
            {'action': 'replace_text', 'block_id': b[1]['block_id'], 'expected': 'sept', 'replacement': 'quatorze'},
            {'action': 'add_comment', 'block_id': b[1]['block_id'], 'expected': b[1]['text'], 'replacement': 'Délai légal (L. 221-18).'},
            {'action': 'insert_after_block', 'block_id': b[2]['block_id'], 'expected': b[2]['text'], 'replacement': 'ANNEXE\nLigne & <fictive>'}])
        z = zipfile.ZipFile(io.BytesIO(out))
        xml = z.read('word/document.xml').decode('utf-8')
        self.assertIn('<w:delText xml:space="preserve">sept</w:delText>', xml)
        self.assertEqual(len(re.findall(r'<w:ins w:id="\d+" w:author="AxiorHub \(IA\)"', xml)), 5)     # « quatorze » + 2 paragraphes × (texte, marque)
        self.assertIn('Ligne &amp; &lt;fictive&gt;', xml)
        self.assertIn('word/comments.xml', z.namelist())
        self.assertIn('Délai légal (L. 221-18).', z.read('word/comments.xml').decode('utf-8'))
        self.assertIn('comments.xml', z.read('word/_rels/document.xml.rels').decode('utf-8'))
        self.assertIn('/word/comments.xml', z.read('[Content_Types].xml').decode('utf-8'))
        self.assertEqual([x['text'] for x in D.blocs(out)], ['CONDITIONS GÉNÉRALES', 'Le délai de rétractation est de quatorze jours pour MARTIN.',
                                                              'Clause finale.', 'ANNEXE', 'Ligne & <fictive>'])
        segs = D.apercu(out)[1]['segments']
        self.assertEqual([(s['genre'], s['texte']) for s in segs], [('normal', 'Le délai de rétractation est de '), ('del', 'sept'), ('ins', 'quatorze'),
                                                                    ('normal', ' jours pour MARTIN.')])
        self.assertEqual(D.apercu(out)[1]['commentaires'], ['Délai légal (L. 221-18).'])
        autres = {n for n in zipfile.ZipFile(io.BytesIO(raw)).namelist()} - {'word/document.xml', 'word/_rels/document.xml.rels', '[Content_Types].xml'}
        for n in autres:   # parties non concernées recopiées à l'identique
            self.assertEqual(z.read(n), zipfile.ZipFile(io.BytesIO(raw)).read(n), n)

    def test_ancre_changee_ou_paragraphe_complexe_rien_n_est_ecrit(self):
        raw = docx('Clause fictive.')
        with self.assertRaises(Stop) as ctx:
            D.appliquer(raw, [{'action': 'insert_after_block', 'block_id': 'b0', 'expected': 'Autre texte.', 'replacement': 'x'}])
        self.assertEqual(str(ctx.exception), 'texte_change')
        with self.assertRaises(Stop):
            D.appliquer(raw, [{'action': 'insert_after_block', 'block_id': 'b9', 'expected': 'x', 'replacement': 'x'}])
        une = D.appliquer(raw, [{'action': 'replace_text', 'block_id': 'b0', 'expected': 'fictive', 'replacement': 'type'}])
        with self.assertRaises(Stop) as ctx:   # un paragraphe qui porte déjà une révision n'est pas réécrit
            D.appliquer(une, [{'action': 'replace_text', 'block_id': 'b0', 'expected': 'type', 'replacement': 'modèle'}])
        self.assertEqual(str(ctx.exception), 'paragraphe_complexe')
        with self.assertRaises(Stop):
            D.lire(b'pas un document')


class Session(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.nc = t440.FakeNextcloud()
        lignes = [x for x in tr.cgv().split('ANNEXE')[0].split('\n') if x.strip()]
        self.original = docx(*lignes)
        self.nc.add(CHEMIN, self.original)
        self.acteur = ('avocate', 'avocat')
        self.sid = V.ouvrir(self.desk, self.acteur, CHEMIN, self.nc)['id']

    def props(self):
        return [p for p in V.vue(self.desk, self.sid, 'avocate')['propositions']]

    def test_controle_puis_annexe_appliquee_en_revision_puis_nouvelle_version(self):
        r = V.demander(self.desk, self.sid, 'avocate', 'vérifie que le formulaire de rétractation est annexé et le cas échéant ajoute-le')
        self.assertEqual((r['etat'], r['voie']), ('pret', 'controle'))
        v = V.vue(self.desk, self.sid, 'avocate')
        self.assertTrue(any('consulté le 2026-12-13' in i['summary'] for i in v['demandes'][0]['resultat']['impacts']))
        p = next(x for x in v['propositions'] if 'Rayez la mention inutile' in x['operations'][0]['apres'])
        self.assertEqual(p['etat'], 'proposee')
        V.decider(self.desk, self.sid, 'avocate', p['id'], 'appliquer')
        v = V.vue(self.desk, self.sid, 'avocate')
        self.assertTrue(v['modifie'] and v['annulable'])
        self.assertTrue(any(s['genre'] == 'ins' and 'Rayez la mention inutile' in s['texte'] for b in v['apercu'] for s in b['segments']))
        out = V.enregistrer(self.desk, self.sid, 'avocate', self.nc)
        self.assertRegex(out['chemin'], r'^/Dossiers/DEMO/CGV fictives ZORVAL \(révisé \d{8}-\d{4}\)\.docx$')
        self.assertEqual(self.nc.download(self.nc.stat(CHEMIN)), self.original)                 # l'original n'a pas changé
        nouveau = self.nc.download(self.nc.stat(out['chemin']))
        self.assertIn('<w:ins ', zipfile.ZipFile(io.BytesIO(nouveau)).read('word/document.xml').decode('utf-8'))
        corps, nom, genre = V.exporter(self.desk, self.sid, 'avocate', 'docx')
        self.assertEqual((corps, nom), (nouveau, 'CGV fictives ZORVAL (révisé).docx'))

    def test_clause_rejet_annulation(self):
        V.demander(self.desk, self.sid, 'avocate', 'ajoute une clause de confidentialité renforcée')
        p = self.props()[0]
        V.decider(self.desk, self.sid, 'avocate', p['id'], 'appliquer')
        with self.assertRaises(Stop):
            V.decider(self.desk, self.sid, 'avocate', p['id'], 'appliquer')
        self.assertEqual(V.annuler(self.desk, self.sid, 'avocate')['version'], 0)
        self.assertFalse(V.vue(self.desk, self.sid, 'avocate')['modifie'])
        self.assertEqual(self.props()[0]['etat'], 'annulee')
        with self.assertRaises(Stop):
            V.annuler(self.desk, self.sid, 'avocate')

    def test_voie_modele_en_travail_de_fond_verifiee(self):
        r = V.demander(self.desk, self.sid, 'avocate', 'Rends le champ d’application plus précis', lancer=False)
        self.assertEqual(r['etat'], 'en_cours')
        blocs = D.blocs(V._session(self.desk, self.sid, 'avocate')['docx'])
        cible = next(b for b in blocs if 'Les présentes conditions' in b['text'])
        modele = Modele({'summary': 'Une proposition.', 'proposals': [
            {'action': 'replace_text', 'block_id': cible['block_id'], 'expected_text': 'Les présentes conditions', 'text': 'Les présentes conditions générales', 'reason': 'précision'},
            {'action': 'replace_text', 'block_id': 'b999', 'expected_text': 'x', 'text': 'y'}]})
        out = V.executer(self.desk, {'demande': r['demande']}, modele)
        self.assertEqual((out['etat'], out['propositions']), ('partiel', 1))
        p = self.props()[0]
        V.decider(self.desk, self.sid, 'avocate', p['id'], 'rejeter')
        self.assertTrue(V._rejete(self.desk, self.sid)('Les présentes conditions générales'))
        r2 = V.demander(self.desk, self.sid, 'avocate', 'Rends le champ d’application plus précis', lancer=False)
        self.assertEqual(V.executer(self.desk, {'demande': r2['demande']}, modele)['propositions'], 0)   # texte rejeté : jamais reproposé

    def test_acces_et_refus(self):
        with self.assertRaises(Stop):
            V.vue(self.desk, self.sid, 'quelquun')                       # session d'une autre personne : introuvable
        with self.assertRaises(Stop):
            V.ouvrir(self.desk, self.acteur, '/Dossiers/DEMO/note.pdf', self.nc)
        with self.assertRaises(Stop):
            V.demander(self.desk, self.sid, 'avocate', ' ')
        self.assertTrue(V.allowed('assistant', 'POST', 'm56122/scinde/demander'))
        self.assertFalse(V.allowed('client', 'GET', 'm56122/scinde/vue'))
        self.assertFalse(V.allowed('avocat', 'POST', 'm56122/scinde/supprimer'))
        page = V.page_html('/p', CHEMIN)
        self.assertIn('data-vs122-demande', page)
        self.assertIn('/p/static/v56122-scinde.js', page)
        vus = []
        with unittest.mock.patch.object(self.desk, 'audit', side_effect=lambda n, d=None: vus.append((n, d))):
            V.demander(self.desk, self.sid, 'avocate', 'ajoute une clause de confidentialité renforcée pour DURAND')
        self.assertNotIn('DURAND', json.dumps(vus, ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
