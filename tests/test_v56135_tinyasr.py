"""5.6.135 : dictée par TinyASR (moteur par défaut, dans la page), noms des moteurs, mots du dossier."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from agent import dictee56110 as D, tinyasr135 as T
from agent.common import Stop
from agent.desk import Desk
import test_agent as fixtures

STATIC = Path(__file__).resolve().parents[1] / 'agent' / 'static'


class Moteur(unittest.TestCase):
    def test_fichiers_a_leur_empreinte_et_rien_de_plus(self):
        self.assertEqual({p.name for p in T.DOSSIER.iterdir()}, set(T.FICHIERS) | {'LICENSE', 'PROVENANCE.md'})
        for nom, (genre, sha, taille) in T.FICHIERS.items():
            r = T.page_route(T.CHEMIN + nom)
            self.assertEqual((r['status'], r['kind'], r['length'], T._sha_fichier(T.DOSSIER / nom)), ('200 OK', genre, taille, sha))
            self.assertIn(('Cache-Control', 'private, max-age=31536000, immutable'), r['headers'])
            r['stream'].close()
        for nom in ('', 'LICENSE', '../v310.js', 'inconnu.wasm'):
            self.assertEqual(T.page_route(T.CHEMIN + nom)['status'], '404 Not Found')

    def test_fichier_modifie_jamais_servi(self):
        with patch.dict(T.FICHIERS, {'tinyasr.wasm': ('application/wasm', '0' * 64, T.FICHIERS['tinyasr.wasm'][2])}):
            self.assertEqual(T.page_route(T.CHEMIN + 'tinyasr.wasm')['status'], '404 Not Found')

    def test_langues(self):
        for reglee, attendue in (('fr', 'fr'), ('de', 'de'), ('en', ''), ('es', ''), ('auto', 'fr')):
            with patch.object(D, 'reglages_de', return_value={'langue': reglee}):
                self.assertEqual(T.langue({}), attendue, reglee)
        with patch.object(T, 'present', return_value=False):
            self.assertEqual(T.langue({}), '')


class Ecran(unittest.TestCase):
    def test_noms_des_moteurs_et_avertissement(self):
        js = {n: (STATIC / n).read_text(encoding='utf-8') for n in ('v56135-dictee.js', 'v310.js', 'v56106-redaction.js')}
        for nom in ("'TinyASR'", "'Whisper'", "'Google'", "'Microsoft'", "'Apple'", "tiny ? 'tiny' : 'local'"):
            self.assertIn(nom, js['v56135-dictee.js'])
        for nom, texte in js.items():
            for ancien in ('Rapide — texte', 'Confidentiel —', 'Vocal local', 'Mode rapide', 'Mode Rapide'):
                self.assertNotIn(ancien, texte, nom)
        for nom in ('v310.js', 'v56106-redaction.js'):
            self.assertIn('Ne dictez aucune donnée client ou confidentielle. Continuer ?', js[nom])

    def test_balise_et_ordre_des_scripts(self):
        with patch.object(T, 'langue_contexte', return_value='fr'):
            self.assertIn('content="fr" data-whisper=""', T.tete('/x', False))
            self.assertIn('data-whisper="1"', T.tete('/x', True))
            from agent.ui_helpers import enhance
            html = enhance('<html><head></head><body></body></html>', '/x', 'c', False, selected_matter='DOS-"1')
        self.assertIn('<meta name="axiorhub-audio" content="enabled">', html)
        self.assertIn('content="DOS-&quot;1"', html)
        self.assertLess(html.index('v56135-dictee.js'), html.index('v310.js'))


class Mots(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)

    def test_noms_d_abord_articles_ensuite_sans_coordonnees(self):
        for i, (texte, etat) in enumerate((('La clause vise l’article L. 441-10 du Code de commerce.', 'validated'), ('Article 1231-1 du Code civil invoqué.', 'suggested'))):
            self.d.db.execute("INSERT INTO case_facts(id,matter,category,text,sources,status,created,updated) VALUES(?,?,?,?,?,?,?,?)", ('f%d' % i, 'DOS-001', 'fait', texte, '[]', etat, '2027-01-01', '2027-01-01'))
        identites = [('Tarvandier', 'PERSONNE'), ('Compagnie Lustrelle', 'SOCIETE'), ('a@b.test', 'COURRIEL'), ('numéro fictif', 'TELEPHONE'), ('RG 1', 'REFERENCE'), ('tarvandier', 'PERSONNE')]
        with patch('agent.pseudo540.identites_du_dossier', return_value=identites):
            self.assertEqual(T.mots(self.d, 'DOS-001'), 'Tarvandier, Compagnie Lustrelle, article L. 441-10 du Code de commerce')
        with patch('agent.pseudo540.identites_du_dossier', return_value=[('Nom%04d' % i, 'PERSONNE') for i in range(500)]):
            self.assertEqual(len(T.mots(self.d, 'DOS-001').split(', ')), T.MAX_NOMS)

    def test_dossier_relu_pour_le_compte(self):
        self.assertTrue(T.allowed('assistant', 'GET', T.PREFIXE + 'mots'))
        for role, methode, api in (('client', 'GET', 'mots'), ('avocat', 'POST', 'mots'), ('avocat', 'GET', 'autre')):
            self.assertFalse(T.allowed(role, methode, T.PREFIXE + api))
        with patch('agent.web567.actor', return_value=('a', 'avocat')), patch('agent.equipe_web134._dossier', side_effect=Stop('introuvable')):
            r = T.api({}, self.d, {}, '', T.PREFIXE + 'mots', {'dossier': 'X'}, 'GET')
        self.assertEqual(r['status'], '404 Not Found')
        self.assertNotIn('mots', json.loads(r['body']))


if __name__ == '__main__':
    unittest.main()
