"""5.6.118 : corrections de la page Courriels signalées par l'avocat le 2026-12-05.

- Un courriel classé plus tard pour le même dossier client ne crée plus un second sous-dossier « … (2) » quand le lien mémorisé manque
  (sous-dossier créé par un autre poste, à la main, ou lien perdu) : le dossier existant qui porte le numéro du dossier est repris.
- Le menu « ⋯ » d'un dossier s'affiche sous le dossier et fonctionne sans fenêtre native du navigateur.

Données fictives (DURAND, MARTIN, DOS-001, example.test) ; serveur IMAP simulé de ``test_v56106_liste`` ; aucun réseau.
"""
from pathlib import Path
import unittest

import test_v56106_liste as T
from agent import boite56106 as L
from agent import classement56117 as C

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ('cabinet', 'administrateur')


class DossierExistant(unittest.TestCase):
    P = 'Dossiers clients'

    def test_nom_exact_sans_casse(self):
        noms = [self.P, self.P + '/durand - dos-001', self.P + '/MARTIN - DOS-002']
        self.assertEqual(L.dossier_existant(noms, self.P, 'DURAND - DOS-001', 'DOS-001', '/'), self.P + '/durand - dos-001')

    def test_meme_numero_client_renomme_et_sans_suffixe_en_premier(self):
        noms = [self.P, self.P + '/DURAND SAS - DOS-001 (2)', self.P + '/DURAND SAS - DOS-001', self.P + '/MARTIN - DOS-0011']
        self.assertEqual(L.dossier_existant(noms, self.P, 'DURAND - DOS-001', 'DOS-001', '/'), self.P + '/DURAND SAS - DOS-001')

    def test_rien_d_autre_n_est_repris(self):
        noms = [self.P, self.P + '/MARTIN - DOS-0011', self.P + '/DOS-001 notes', 'Autre/DURAND - DOS-001', self.P + '/DURAND - DOS-001/Factures']
        self.assertIsNone(L.dossier_existant(noms, self.P, 'DURAND - DOS-001', 'DOS-001', '/'))


class SansSecondDossier(T.Base):
    def test_lien_perdu_le_dossier_existant_est_repris_sans_creation(self):
        out = L.sous_dossier(self.desk, ADMIN, 'cabinet', 'DOS-001')
        self.assertTrue(out['cree'])
        self.desk.db.execute('DELETE FROM boite56106_sous_dossiers')          # lien perdu (autre poste, ancienne installation)
        self.desk.db.commit()
        creations = len([c for c in self.s.journal if c[0] == 'CREATE'])
        again = L.sous_dossier(self.desk, ADMIN, 'cabinet', 'DOS-001')
        self.assertEqual((again['dossier'], again['cree']), (out['dossier'], False))
        self.assertEqual(len([c for c in self.s.journal if c[0] == 'CREATE']), creations)
        self.assertNotIn(out['dossier'] + ' (2)', self.s.boites)
        self.assertEqual(L.lien_sous_dossier(self.desk, ADMIN, 'DOS-001')['dossier'], out['dossier'])   # lien de nouveau mémorisé

    def test_plan_du_classement_reprend_le_dossier_existant(self):
        noms = ['INBOX', 'Dossiers clients', 'Dossiers clients/DURAND - DOS-001']
        nom, a_creer = C._plan_sous_dossier(self.desk, self.desk.c['mail'], 'DOS-001', {'id': 'DOS-001', 'client_name': 'DURAND'}, noms, '/', '')
        self.assertEqual((nom, a_creer), ('Dossiers clients/DURAND - DOS-001', False))


class MenuDossier(unittest.TestCase):
    def test_menu_dans_le_fil_et_sans_fenetre_native(self):
        js = (ROOT / 'agent' / 'static' / 'v56106-liste.js').read_text(encoding='utf-8')
        debut = js.index('var gerer = function')
        corps = js[debut:js.index('var dansInit = false;')]
        self.assertNotIn('window.prompt', corps)
        self.assertNotIn('window.confirm', corps)
        css = (ROOT / 'agent' / 'static' / 'v56116-courriels.css').read_text(encoding='utf-8')   # v56106-liste.css est figée (5.6.113)
        self.assertIn('.bx56106-menu.bx56106-gerer-menu{position:static', css)
        self.assertIn('.bx56106-menu.bx56106-gerer-menu{position:static', (ROOT / 'agent' / 'static' / 'app520.css').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
