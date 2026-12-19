"""5.6.126 (lot DP) : « Vérifier ce poste ».

Recette du cahier : postes simulés (disque plein, port pris, chemins longs désactivés, modèle absent) → message juste pour chacun ;
rapport copiable sans donnée de client, sans secret, sans nom du compte. Toutes les mesures passent par des sondes simulées : aucun
réglage ni réseau réels.
"""
from pathlib import Path
import tempfile
import unittest

from agent import diagnostic_poste56126 as DP

GO = DP.GO


class Bureau:
    def __init__(self):
        self.r = {}

    def settings(self, k, d=None):
        return self.r.get(k, d)

    def setting(self, k, v):
        self.r[k] = v


def sondes(**surcharges):
    base = {'systeme': lambda: {'famille': 'windows', 'version': '10.0', 'build': 26100, 'libelle': 'Windows 11 (build 26100)'},
            'chemins_longs': lambda: True, 'disque': lambda chemin: {'libre': 120 * GO, 'total': 500 * GO},
            'ecriture': lambda chemin: {'ok': True, 'erreur': ''}, 'port': lambda port, hote='127.0.0.1': 'ecoute',
            'ollama': lambda url: {'joignable': True, 'modeles': [{'nom': 'essai:4b', 'taille': 3 * GO}]}, 'memoire': lambda: 16 * GO,
            'tcp': lambda hote, port: True, 'defender': lambda: True}
    base.update(surcharges)
    return base


class Postes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = {'state_dir': self.tmp.name, 'nextcloud': {'url': 'https://nuage.cabinet.example.test'}}

    def points(self, **s):
        return {p['cle']: p for p in DP.diagnostiquer(Bureau(), self.cfg, sondes(**s), racine_installation=Path('C:/x'), port_web=8769)}

    def test_poste_sain(self):
        p = self.points()
        self.assertEqual({k for k, v in p.items() if v['etat'] == 'probleme'}, set())
        self.assertEqual(p['systeme']['etat'], 'ok')
        self.assertEqual(p['antivirus']['etat'], 'info')

    def test_disque_plein(self):
        p = self.points(disque=lambda chemin: {'libre': 2 * GO, 'total': 250 * GO})
        self.assertEqual(p['disque']['etat'], 'probleme')
        self.assertIn('2.0 Go', p['disque']['constat'])
        self.assertIn('Libérez au moins 15 Go', p['disque']['a_faire'])

    def test_port_pris_par_un_autre_programme(self):
        p = self.points(ollama=lambda url: {'joignable': False, 'modeles': []})   # le port 11434 répond, mais pas Ollama
        self.assertEqual(p['modele_local']['etat'], 'attention')
        self.assertIn('occupé par un autre programme', p['modele_local']['constat'])
        p = self.points(port=lambda port, hote='127.0.0.1': 'libre')
        self.assertEqual(p['port_interface']['etat'], 'probleme')

    def test_chemins_longs_desactives(self):
        longue = Path('C:/Users/' + 'x' * 120 + '/AppData/Local/Programs/AxiorHub Pilote')
        p = {x['cle']: x for x in DP.diagnostiquer(Bureau(), self.cfg, sondes(chemins_longs=lambda: False), racine_installation=longue)}
        self.assertEqual(p['chemins_longs']['etat'], 'attention')
        self.assertIn('Activer les chemins longs Win32', p['chemins_longs']['a_faire'])
        p = self.points(chemins_longs=lambda: False)                                   # dossier court : rien à faire
        self.assertEqual(p['chemins_longs']['etat'], 'ok')

    def test_modele_absent_ou_trop_gros(self):
        p = self.points(ollama=lambda url: {'joignable': True, 'modeles': []})
        self.assertEqual(p['modele_local']['etat'], 'probleme')
        self.assertIn('aucun modèle', p['modele_local']['constat'])
        p = self.points(memoire=lambda: 8 * GO, ollama=lambda url: {'joignable': True, 'modeles': [{'nom': 'gros:70b', 'taille': 40 * GO}]})
        self.assertEqual(p['modele_local']['etat'], 'probleme')
        self.assertIn('plus petit', p['modele_local']['a_faire'])
        p = self.points(port=lambda port, hote='127.0.0.1': 'ecoute' if port == 8769 else 'libre', ollama=lambda url: {'joignable': False, 'modeles': []})
        self.assertIn('Ollama ne répond pas', p['modele_local']['constat'])

    def test_ecriture_refusee_et_serveur_injoignable(self):
        p = self.points(ecriture=lambda chemin: {'ok': False, 'erreur': 'PermissionError'}, tcp=lambda h, port: False)
        self.assertEqual(p['ecriture']['etat'], 'probleme')
        self.assertIn('Accès contrôlé aux dossiers', p['ecriture']['a_faire'])
        self.assertEqual(p['serveur_cabinet']['etat'], 'probleme')

    def test_systemes(self):
        p = self.points(systeme=lambda: {'famille': 'windows', 'version': '10.0', 'build': 19045, 'libelle': 'Windows 10 (build 19045)'})
        self.assertEqual(p['systeme']['etat'], 'attention')
        p = self.points(systeme=lambda: {'famille': 'macos', 'version': '12.7', 'build': 0, 'libelle': 'macOS 12.7'})
        self.assertEqual(p['systeme']['etat'], 'probleme')
        p = self.points(systeme=lambda: {'famille': 'linux', 'version': '24.04', 'build': 0, 'libelle': 'Ubuntu 24.04 LTS'})
        self.assertEqual(p['systeme']['etat'], 'ok')
        self.assertNotIn('chemins_longs', p)

    def test_rapport_sans_compte_ni_serveur(self):
        maison = str(Path.home())
        pts = DP.diagnostiquer(Bureau(), {'state_dir': maison, 'nextcloud': {'url': 'https://nuage.cabinet.example.test'}}, sondes(),
                               racine_installation=Path('C:/x'))
        texte = DP.rapport(pts, '5.6.126')
        self.assertNotIn(maison, texte)
        self.assertNotIn('nuage.cabinet.example.test', texte)
        self.assertIn('Vérification du poste — AxiorHub Pilote 5.6.126', texte)

    def test_ecriture_reelle_ne_laisse_rien(self):
        w = DP._ecriture(Path(self.tmp.name))
        self.assertTrue(w['ok'])
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_premier_lancement(self):
        b = Bureau()
        self.assertTrue(DP.premier_lancement(b))
        self.assertFalse(DP.premier_lancement(b))


if __name__ == '__main__':
    unittest.main()
