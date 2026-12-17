"""5.6.122 (§ 0 Adoption, AD5 et AD6) : socle activé par défaut pour un cabinet NEUF, le reste activé volontairement ; maturité par fonction.

Une installation existante (aucun fichier de réglage) garde toutes ses fonctions ; les pages restent accessibles par leur adresse.
"""
import json
from pathlib import Path
import tempfile
import unittest

from agent import fonctions5631 as F, socle56122 as S
from agent.common import Stop


class Socle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = {'state_dir': self.tmp.name}

    def ids(self, role='administrateur'):
        return {r['id'] for r in F.entries(self.cfg, role)}

    def test_classification_complete_et_coherente(self):
        tous = set(F.INDEX)
        for ens in (S.SOCLE, S.STABLE, S.EXPERIMENTAL):
            self.assertLessEqual(set(ens), tous, set(ens) - tous)
        self.assertFalse(S.STABLE & S.EXPERIMENTAL)
        for fid in ('courriels', 'dossiers', 'documents', 'planning', 'echeances'):     # messagerie, dossiers, rédaction, agenda, délais
            self.assertIn(fid, S.SOCLE)
        for fid in ('corporate', 'contacts_crm', 'telephonie_bland', 'traduction_directe'):
            self.assertNotIn(fid, S.SOCLE)
        # 5.6.123 : activé par défaut (décision de l'avocat) ; un administrateur peut toujours repasser en socle sans elle
        self.assertIn('mobile', S.SOCLE)
        self.assertEqual(S.maturite('courriels'), 'stable')
        self.assertEqual(S.maturite('telephonie_bland'), 'experimental')
        self.assertEqual(S.maturite('facturation'), 'essai')                             # non classée : à l'essai
        self.assertIn('jamais la seule source', S.NOTES['echeances'])

    def test_installation_existante_garde_tout(self):
        self.assertEqual(S.lire(self.cfg)['mode'], 'tout')
        ids = self.ids()
        self.assertIn('corporate', ids)
        self.assertIn('facturation', ids)
        self.assertTrue(all('maturite' in r for r in F.entries(self.cfg)))

    def test_cabinet_neuf_demarre_sur_le_socle_puis_active_ses_choix(self):
        self.assertTrue(S.initialiser(self.cfg))
        self.assertFalse(S.initialiser(self.cfg))                                         # une seule fois
        ids = self.ids()
        self.assertIn('courriels', ids)
        self.assertIn('echeances', ids)
        self.assertNotIn('corporate', ids)
        self.assertNotIn('facturation', ids)
        panneau = F.panel_html('/p', '/aujourdhui', self.cfg, 'administrateur')
        self.assertIn('fonction(s) à activer selon vos besoins', panneau)
        self.assertIn('/p/parametres?rubrique=demarrage#fonctions-cabinet', panneau)
        self.assertIn('par un administrateur', F.panel_html('/p', '/aujourdhui', self.cfg, 'avocat'))
        with self.assertRaises(Stop):
            S.enregistrer(self.cfg, 'avocat', {'mode': 'socle', 'f:facturation': True})
        r = S.enregistrer(self.cfg, 'administrateur', {'mode': 'socle', 'f:facturation': True, 'f:courriels': True, 'f:inconnue': True,
                                                        'f:corporate': False})
        self.assertEqual(r['activees'], ['facturation'])                                   # socle, inconnues et décochées ignorées
        ids = self.ids()
        self.assertIn('facturation', ids)
        self.assertNotIn('corporate', ids)
        S.enregistrer(self.cfg, 'administrateur', {'mode': 'tout'})
        self.assertIn('corporate', self.ids())
        with self.assertRaises(Stop):
            S.enregistrer(self.cfg, 'administrateur', {'mode': 'autre'})

    def test_section_des_parametres(self):
        S.initialiser(self.cfg)
        html = S.section_html(self.cfg, '/p', 'administrateur')
        self.assertIn('id="fonctions-cabinet"', html)
        self.assertIn('name="f:corporate"', html)
        self.assertNotIn('name="f:courriels"', html)                                      # le socle ne se décoche pas
        self.assertIn('Expérimental', html)
        self.assertIn('data-extra="mode=tout"', html)
        self.assertIn(' disabled', S.section_html(self.cfg, '/p', 'avocat'))
        self.assertIn('soc122-badge', S.badge_html('telephonie_bland'))
        self.assertEqual(S.badge_html('courriels'), '')

    def test_premier_ecran_d_un_cabinet_neuf(self):
        from agent import premier56121 as PR
        self.cfg['nextcloud'] = {}
        lien = PR.redirection(self.cfg, '/p', '/', {})
        if lien:                                                                          # cabinet neuf : premier écran et socle
            self.assertEqual(S.lire(self.cfg)['mode'], 'socle')
        else:
            self.assertEqual(S.lire(self.cfg)['mode'], 'tout')

    def test_fichier_illisible_vaut_tout_et_route_reservee(self):
        Path(self.cfg['state_dir'], S.FICHIER).write_text('pas du json', encoding='utf-8')
        self.assertEqual(S.lire(self.cfg)['mode'], 'tout')
        self.assertTrue(S.allowed('administrateur', 'POST', 'm56122/socle/enregistrer'))
        self.assertFalse(S.allowed('avocat', 'POST', 'm56122/socle/enregistrer'))
        self.assertFalse(S.allowed('administrateur', 'GET', 'm56122/socle/enregistrer'))
        self.assertEqual(json.loads(S._out({'a': 1})['body']), {'a': 1})


if __name__ == '__main__':
    unittest.main()


class Garanties(unittest.TestCase):
    """AD11 : « Nos garanties » — engagements rassemblés ; état réel quand il se lit, « non disponible » sinon (jamais supposé bon)."""
    def test_page_et_etats_inconnus_dits(self):
        from agent import garanties56122 as G

        class DeskIllisible:
            c = {}

            def settings(self, *a, **k):
                raise RuntimeError('base illisible')
            db = None
        html = G.contenu_html(DeskIllisible(), '/p')
        for _gid, titre, _t, _l in G.GARANTIES:
            self.assertIn(titre.replace('’', '&#x27;') if False else titre.split('«')[0].strip()[:20], html)
        self.assertIn('non disponible', html)
        self.assertIn('« je ne sais pas »', html)
        self.assertIn('/p/envois-externes', html)
        from pathlib import Path
        racine = Path(__file__).resolve().parent.parent / 'agent'
        web = (racine / 'web440.py').read_text(encoding='utf-8')
        self.assertIn("path == '/garanties'", web)
        self.assertIn("'/a-propos', '/garanties'", web)                                        # page connue du serveur (sinon 404)
        self.assertIn('/garanties', (racine / 'about560.py').read_text(encoding='utf-8'))
        self.assertIn('/garanties', F.panel_html('/p', '/aujourdhui', {'state_dir': tempfile.gettempdir()}, 'avocat'))

    def test_regle_je_ne_sais_pas_dans_les_valeurs_de_l_ia(self):
        from agent import valeurs56113 as V
        self.assertIn('je ne sais pas', V.DEFAUT)


class ChoixModele(unittest.TestCase):
    """AD15 : ce que permet le poste, écrit au premier écran et dans la documentation."""
    def test_conseils_par_classe_et_doc(self):
        from agent import premier56121 as PR
        for classe in ('legere', 'moyenne', 'forte', 'trop_faible', 'inconnue'):
            self.assertTrue(PR.CONSEILS[classe], classe)
        for classe in ('legere', 'moyenne', 'trop_faible'):
            self.assertIn('non-conservation des données', PR.CONSEILS[classe])
            self.assertIn('Claude, OpenRouter', PR.CONSEILS[classe])
        self.assertNotIn('Claude', PR.CONSEILS['forte'])
        doc = (Path(__file__).resolve().parent.parent / 'docs' / 'CHOIX-MODELE-IA.md').read_text(encoding='utf-8')
        self.assertIn('moins de 8 Go', doc)
        self.assertEqual((PR.RAM_MIN_GO, PR.VRAM_MIN_GO), (8.0, 6.0))                       # la doc suit les seuils du code
        js = (Path(__file__).resolve().parent.parent / 'agent' / 'static' / 'v56121-premier.js').read_text(encoding='utf-8')
        self.assertIn('data-pl122-conseil', js)
