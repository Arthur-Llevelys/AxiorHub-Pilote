"""5.6.123 : « Proposer une modification » d'un pack de droit, suivi des modifications Word activé après une révision, panneau de suivi des
pièces d'Aujourd'hui placé après les cartes (aucun décalage).

Aucun réseau : toute résolution de nom hors de 127.0.0.1, localhost et ::1 est refusée. Données fictives (DURAND, MARTIN, ZORVAL, DOS-001,
example.test).
"""
import io
import json
from pathlib import Path
import re
import socket
import unittest
from unittest.mock import patch
import urllib.parse
import zipfile

import test_v56121_packs as T
from agent import bibliotheque5639 as L, docx_suivi56122 as D, packs56121 as P, propositions_packs56123 as PR
from agent.common import Stop
from agent.erreurs5634 import Qualified

ADMIN, AVOCAT = T.ADMIN, T.AVOCAT
SOURCE = 'https://www.gesetze-im-internet.de/zpo/'
MOTIF = 'Ajout d’un rappel des délais du tribunal régional (texte fictif).'
_vrai = socket.getaddrinfo


def setUpModule():
    global _p
    _p = patch('socket.getaddrinfo', T._local_seulement)
    _p.start()


def tearDownModule():
    _p.stop()


class Proposition(T.Base):
    def adapter(self, ajout='Fristen des Landgerichts (Hinweis, fiktiv)'):
        m = self.lire('DE', 'metier.json')
        m['a_fournir'] = m['a_fournir'] + (ajout if isinstance(ajout, list) else [ajout])
        P.adapter(self.desk, ADMIN, 'DE', 'metier.json', json.dumps(m, ensure_ascii=False), 0, 'Note du cabinet')

    def test_conditions(self):
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            PR.preparer(self.desk, AVOCAT, 'DE', 'metier.json', MOTIF, [SOURCE])
        with self.assertRaisesRegex(Stop, 'proposition_motif'):
            PR.preparer(self.desk, ADMIN, 'DE', 'metier.json', 'trop court', [SOURCE])
        with self.assertRaisesRegex(Stop, 'proposition_sources'):
            PR.preparer(self.desk, ADMIN, 'DE', 'metier.json', MOTIF, ['http://non-chiffre.example.test/', 'pas une adresse'])
        with self.assertRaisesRegex(Stop, 'proposition_rien_a_proposer'):   # aucune adaptation du cabinet
            PR.preparer(self.desk, ADMIN, 'DE', 'metier.json', MOTIF, [SOURCE])

    def test_proposition_preparee_sans_envoi(self):
        self.adapter()
        with patch('urllib.request.urlopen', side_effect=AssertionError('aucun envoi')):
            out = PR.preparer(self.desk, ADMIN, 'DE', 'metier.json', MOTIF, [SOURCE, 'https://www.bundesjustizamt.de/'], 'MARTIN (fictif)')
        prop = json.loads(out['proposition'])
        self.assertEqual(prop['format'], 'axiorhub-proposition-pack-1')
        self.assertEqual((prop['pack'], prop['piece']), ('DE', 'metier.json'))
        self.assertTrue(any(l.startswith('+') and 'Landgerichts' in l for l in prop['difference']))
        self.assertTrue(prop['empreinte_origine'].startswith('sha256:') and prop['empreinte_proposee'] != prop['empreinte_origine'])
        self.assertTrue(out['fichier'].startswith('proposition-pack-DE-metier.json-') and out['fichier'].endswith('.json'))
        self.assertTrue(out['demande'].startswith(PR.DEPOT + '/issues/new?'))
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(out['demande']).query)
        self.assertIn('DE', q['title'][0])
        for present in (MOTIF, SOURCE, 'Landgerichts', out['fichier'], 'MARTIN (fictif)'):
            self.assertIn(present, q['body'][0])
        self.assertIn('n’a rien envoyé', out['message'])
        trace = self.desk.db.execute("SELECT data FROM audit WHERE action='packs56123_proposition_preparee'").fetchone()
        self.assertEqual(json.loads(trace[0])['pack'], 'DE')
        self.assertNotIn('Landgerichts', trace[0])   # le journal ne garde ni le contenu ni le motif

    def test_longue_difference_renvoyee_au_fichier(self):
        self.adapter(['Hinweis %03d des Kabinetts zu den Fristen (fiktiv)' % i for i in range(150)])
        out = PR.preparer(self.desk, ADMIN, 'DE', 'metier.json', MOTIF, SOURCE)
        corps = urllib.parse.parse_qs(urllib.parse.urlsplit(out['demande']).query)['body'][0]
        self.assertIn('voir le fichier joint', corps)
        self.assertIn('Hinweis 149 des Kabinetts', json.loads(out['proposition'])['contenu_propose'])

    def test_donnees_personnelles_refusees_sans_les_repeter(self):
        for ajout, libelle, secret in (('Kontakt: jean.durand@cabinet.invalid', 'adresse de courriel', 'jean.durand@cabinet.invalid'),
                                       ('Telefon 06 12 34 56 78', 'numéro de téléphone', '06 12 34 56 78'),
                                       ('Konto FR76 3000 6000 0112 3456 7890 189', 'IBAN', 'FR76'),
                                       ('Mandant Client DEMO', 'nom d’un client', 'Client DEMO')):
            with self.subTest(libelle=libelle):
                self.setUp()
                self.adapter(ajout)
                with self.assertRaises(Qualified) as ctx:
                    PR.preparer(self.desk, ADMIN, 'DE', 'metier.json', MOTIF, [SOURCE])
                self.assertEqual(str(ctx.exception), 'proposition_personnelle')
                self.assertIn(libelle, ctx.exception.detail['precision'])
                self.assertNotIn(secret, ctx.exception.detail['precision'])
        self.assertEqual(PR.controler(self.desk, ['contact@example.test', 'https://www.example.org/']), [])

    def test_page_et_api(self):
        html = P.page_html(self.desk, '/p', {}, *ADMIN)
        self.assertIn('Proposer un nouveau pack', html)
        self.assertIn('https://github.com/Arthur-Llevelys/AxiorHub-Pilote/issues/new?', html)
        self.assertNotIn('data-pk123-form', P.page_html(self.desk, '/p', {'code': 'DE', 'piece': 'metier.json'}, *ADMIN))
        self.adapter()
        self.assertIn('data-pk123-form', P.page_html(self.desk, '/p', {'code': 'DE', 'piece': 'metier.json'}, *ADMIN))
        self.assertTrue(P.allowed('administrateur', 'POST', P.PREFIXE + 'proposer'))
        self.assertFalse(P.allowed('avocat', 'POST', P.PREFIXE + 'proposer'))
        self.assertFalse(P.allowed('administrateur', 'GET', P.PREFIXE + 'proposer'))
        api = T.PageEtApi.appel
        st, d, _ = api(self, 'proposer', {'code': 'DE', 'nom': 'metier.json', 'motif': 'court', 'sources': [SOURCE]})
        self.assertEqual((st, d['error']), ('422', 'proposition_motif'))
        self.assertIn('au moins 20 caractères', d['message'])
        st, d, _ = api(self, 'proposer', {'code': 'DE', 'nom': 'metier.json', 'motif': MOTIF, 'sources': [SOURCE]})
        self.assertEqual(st, '200')
        self.assertIn('proposition', d)
        js = (Path(P.__file__).parent / 'static' / 'v56121-packs.js').read_text(encoding='utf-8')
        for present in ("api('proposer'", 'Ouvrir la demande sur GitHub', "noopener noreferrer", 'textContent'):
            self.assertIn(present, js)
        self.assertNotIn('innerHTML', js)


class SuiviWord(unittest.TestCase):
    def test_revision_active_le_suivi_pour_la_suite(self):
        raw = L.build_docx([('Clause fictive pour ZORVAL.', 'normal'), ('Fin.', 'normal')], notice=False)
        self.assertFalse(D.suivi_active(raw))
        out = D.appliquer(raw, [{'action': 'replace_text', 'block_id': 'b0', 'expected': 'fictive', 'replacement': 'type'}])
        self.assertTrue(D.suivi_active(out))
        z = zipfile.ZipFile(io.BytesIO(out))
        reglages = z.read('word/settings.xml').decode('utf-8')
        self.assertIn('<w:trackRevisions/>', reglages)
        self.assertIn('settings.xml', z.read('word/_rels/document.xml.rels').decode('utf-8'))
        self.assertIn('/word/settings.xml', z.read('[Content_Types].xml').decode('utf-8'))
        self.assertEqual([b['text'] for b in D.blocs(out)], ['Clause type pour ZORVAL.', 'Fin.'])
        # une seconde révision garde un seul réglage
        out2 = D.appliquer(out, [{'action': 'insert_after_block', 'block_id': 'b1', 'expected': 'Fin.', 'replacement': 'Annexe.'}])
        self.assertEqual(len(re.findall('trackRevisions', zipfile.ZipFile(io.BytesIO(out2)).read('word/settings.xml').decode('utf-8'))), 1)
        # un commentaire seul ne change pas les réglages ; suivi=False non plus
        com = D.appliquer(raw, [{'action': 'add_comment', 'block_id': 'b1', 'expected': 'Fin.', 'replacement': 'Note.'}])
        self.assertFalse(D.suivi_active(com))
        self.assertFalse(D.suivi_active(D.appliquer(raw, [{'action': 'replace_text', 'block_id': 'b0', 'expected': 'fictive', 'replacement': 'x'}],
                                                    suivi=False)))

    def test_document_protege_garde_ses_revisions_sans_activation(self):
        raw = L.build_docx([('Clause fictive.', 'normal')], notice=False)
        src = zipfile.ZipFile(io.BytesIO(raw))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            for i in src.infolist():
                data = src.read(i)
                if i.filename == 'word/_rels/document.xml.rels':
                    data = data.replace(b'</Relationships>', b'<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                                                             b'relationships/settings" Target="settings.xml"/></Relationships>')
                if i.filename == '[Content_Types].xml':
                    data = data.replace(b'</Types>', b'<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-'
                                                     b'officedocument.wordprocessingml.settings+xml"/></Types>')
                z.writestr(i, data)
            z.writestr('word/settings.xml', '<w:settings xmlns:w="%s"><w:documentProtection w:edit="readOnly"/></w:settings>' % D.W)
        out = D.appliquer(buf.getvalue(), [{'action': 'replace_text', 'block_id': 'b0', 'expected': 'fictive', 'replacement': 'type'}])
        self.assertFalse(D.suivi_active(out))
        self.assertEqual(D.blocs(out)[0]['text'], 'Clause type.')

    def test_conclusions_utilise_la_fonction_commune(self):
        from agent import conclusions56123 as C
        self.assertIs(C._activer, D.activer_suivi)


class AujourdhuiSansDecalage(unittest.TestCase):
    def test_panneau_apres_les_cartes_et_silencieux(self):
        racine = Path(D.__file__).parent
        py = (racine / 'aujourdhui56121.py').read_text(encoding='utf-8')
        self.assertLess(py.index('<div class="u121-cartes">'), py.index('data-revue122-accueil'))
        js = (racine / 'static' / 'v56121-aujourdhui.js').read_text(encoding='utf-8')
        self.assertNotIn('Suivi des pièces indisponible', js)
        self.assertIn('const erreur = () => { suivi.hidden = true; };', js)


if __name__ == '__main__':
    unittest.main()
