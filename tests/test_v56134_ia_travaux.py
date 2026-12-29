"""5.6.134 : Muse pour les travaux de fond, Gemma pour la discussion, selon la mémoire cumulée des cartes graphiques."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent import ia_locale56108 as L
from agent import ia_travaux134 as T
from agent import moteur56118 as M
from agent.common import Stop

URL = 'http://127.0.0.1:11434'
BASE = {'model': 'gemma4:26b', 'url': URL, 'provider_type': 'ollama', 'context_mode': 'auto'}


def carte(go):
    return {'nom': 'Carte', 'vram_go': go}


def installe(nom, md, go, famille='x'):
    return {'nom': nom, 'local': True, 'cloud': False, 'embedding': False, 'famille': famille, 'parametres_md': md, 'taille_go': go, 'petit': False}


GEMMA, MUSE = installe('gemma4:26b', 25.2, 18.7, 'gemma'), installe('muse-glimmer-1.5:30b', 29.6, 19, 'muse')


class Regle(unittest.TestCase):
    def setUp(self):
        T._MEMO.clear()
        self.journal = []

    def config(self, cartes, installes=('gemma4:26b', 'muse-glimmer-1.5:30b'), base=BASE, reglage='auto', forcee=None):
        desk = SimpleNamespace(c={}, settings=lambda c, d=None: reglage if c == T.REGLAGE else d, audit=lambda *a: self.journal.append(a))
        client = SimpleNamespace(json=lambda *a: {'models': [{'name': n} for n in installes]})
        T._MEMO.clear()
        with patch.object(L, '_sonde', return_value={'cartes': cartes}), patch.object(L, '_client', return_value=client), patch.object(T, '_impose', return_value=bool(forcee)):
            return T.config(desk, 'assistant', dict(base))

    def test_seuils(self):
        self.assertEqual([T.regle(x) for x in (0, 8, 12, 15.9, 16, 16.5, 20, 24, 32)], ['', '', '', 'travaux', 'travaux', 'travaux', 'travaux', 'travaux', 'travaux'])      # 5.6.135 : la mémoire n'impose plus Muse partout
        self.assertEqual(T.cumul([carte(16), carte(16)]), 32)                      # deux cartes : leur somme
        self.assertEqual(T.cumul([carte(16), carte(0.5), {'nom': 'x'}]), 16)       # la puce d'affichage du processeur ne compte pas

    def test_travail_confie_a_muse(self):
        cfg = self.config([carte(16)])
        self.assertEqual((cfg['model'], cfg['context_mode'], cfg['num_ctx']), ('muse-glimmer-1.5:30b', 'fixe', 56320))
        from agent.profil5634 import context_window
        self.assertEqual(context_window(cfg), 56320)
        self.assertEqual(self.config([carte(24)])['model'], 'muse-glimmer-1.5:30b')
        self.assertEqual(self.config([carte(12), carte(12)])['model'], 'muse-glimmer-1.5:30b')

    def test_sinon_l_ia_de_la_discussion(self):
        for cas in (dict(cartes=[carte(8)]), dict(cartes=[]), dict(cartes=[carte(16)], installes=('gemma4:26b',)), dict(cartes=[carte(16)], installes=('muse-glimmer:30b', 'muse-glimmer-1.5:cloud')),
                    dict(cartes=[carte(24)], reglage='meme'), dict(cartes=[carte(24)], forcee=True)):
            self.assertEqual(self.config(**cas), BASE, cas)
        for base in ({**BASE, 'provider_type': 'mistral', 'url': 'https://ia.example.test'}, {**BASE, 'provider_type': 'openai_local', 'url': 'http://127.0.0.1:8888'},
                     {**BASE, 'url': 'http://192.168.0.9:11434'}):
            self.assertEqual(self.config([carte(24)], base=base), base)
        self.assertEqual(self.journal, [])

    def test_serveur_choix_explicite(self):
        """Ollama sur une autre machine : sa carte n'est pas mesurée ici, l'administrateur choisit."""
        self.assertEqual(self.config([], base={**BASE, 'url': 'http://192.168.0.9:11434'}, reglage='muse')['model'], 'muse-glimmer-1.5:30b')

    def test_ollama_muet(self):
        desk = SimpleNamespace(c={}, settings=lambda c, d=None: 'auto', audit=lambda *a: self.journal.append(a))
        with patch.object(L, '_sonde', return_value={'cartes': [carte(16)]}), patch.object(T, '_impose', return_value=False), patch.object(L, '_client', side_effect=Stop('ollama_injoignable')):
            self.assertEqual(T.config(desk, 'assistant', dict(BASE)), BASE)
        self.assertEqual(self.journal[0][0], 'ia_travaux134_indisponible')

    def test_modele_force_jamais_remplace(self):
        from agent import forcages56119 as F
        desk = SimpleNamespace(c={'state_dir': ''})
        with patch.object(F, 'modele_impose', return_value=('ollama', 'x', 'D')):
            self.assertTrue(T._impose(desk, 'assistant'))

    def test_duree_annoncee(self):
        muse = {**BASE, 'model': MUSE['nom']}
        for cartes, cfg, attendu in (([carte(16)], muse, 60), ([carte(16), carte(16)], muse, 15), ([], muse, 15), ([carte(16)], BASE, 15)):
            with patch.object(L, '_sonde', return_value={'cartes': cartes}):
                self.assertEqual(T.minutes(cfg, 15), attendu)

    def test_phrase_dite(self):
        self.assertEqual(T.ligne(None, BASE, BASE), [])
        self.assertIn('gemma4:26b', T.ligne(None, BASE, {**BASE, 'model': MUSE['nom']})[0])


class Suggestions(unittest.TestCase):
    def roles(self, installes, cumul, ram=64, classe='moyenne', budget=16.0, actuel=''):
        s = L.suggerer(installes, classe, budget, {'analyse': actuel}, cumul, ram)
        return {r['role']: r for r in s['roles']}, {t['nom']: t['pour'] for t in s['telechargements']}

    def test_carte_de_16_go(self):
        r, t = self.roles([], 16)
        self.assertEqual((r['analyse']['telecharger']['nom'], r['travaux']['telecharger']['nom']), (T.GEMMA, T.MUSE))
        self.assertEqual((t[T.GEMMA], t[T.MUSE]), (['analyse'], ['travaux']))
        r, t = self.roles([GEMMA, MUSE], 16)
        self.assertEqual((r['analyse']['choisi'], r['travaux']['choisi']), ('gemma4:26b', 'muse-glimmer-1.5:30b'))
        self.assertFalse({T.GEMMA, T.MUSE} & set(t))

    def test_plus_de_16_go_au_total(self):
        r, t = self.roles([GEMMA, MUSE], 32)
        self.assertEqual(r['analyse']['choisi'], 'gemma4:26b')      # 5.6.135 : Gemma tient la discussion, Muse le droit et les travaux
        self.assertEqual(r['travaux']['choisi'], 'muse-glimmer-1.5:30b')
        r, t = self.roles([GEMMA], 24, classe='forte', budget=24.0, actuel='gemma4:26b')
        self.assertEqual((r['analyse']['choisi'], r['travaux']['telecharger']['nom']), ('gemma4:26b', T.MUSE))

    def test_petite_carte_inchangee(self):
        r, t = self.roles([], 8, classe='legere', budget=8.0)
        self.assertEqual(r['analyse']['telecharger']['nom'], 'qwen3:8b')
        self.assertNotIn('travaux', r)

    def test_fiche(self):
        f = L.fiche_catalogue(T.MUSE)
        self.assertTrue(L.SAFE_MODELE.fullmatch(T.MUSE) and f['licence_libre'] and f['fiche'].startswith('https://ollama.com/library/'))

    def test_moteur_du_poste(self):
        self.assertEqual(M.modeles_proposes('poste', 'forte', 64, carte=True, cumul=24)[0], ('muse-glimmer-1.5-30b', True))
        self.assertEqual(M.modeles_proposes('poste', 'moyenne', 64, carte=True, cumul=16)[0], ('gemma4-26b-a4b', True))


class Ecran(unittest.TestCase):
    def test_choix_montre_et_enregistre(self):
        from agent import intelligence134 as I
        regles = {}
        desk = SimpleNamespace(c={}, settings=lambda c, d=None: regles.get(c, d), setting=regles.__setitem__, audit=lambda *a: None)
        muse = {**BASE, 'model': MUSE['nom'], 'context_mode': 'fixe', 'num_ctx': 56320}
        with patch('agent.model.routed_config', side_effect=lambda c, f: dict(BASE)), patch.object(T, 'config', return_value=muse):
            h = I.section_html(desk, '/p', 'administrateur')
        for x in ('IA des travaux complets et des dossiers', '<option value="auto" selected>', 'Muse Glimmer 1.5 répond aux questions de droit', '56320 jetons', MUSE['nom']):
            self.assertIn(x, h)
        I.regler(desk, 'administrateur', {'mode': 'auto', 'travaux': 'meme'})
        self.assertEqual(T.choix(desk), 'meme')
        with self.assertRaisesRegex(Stop, 'travaux_invalide'):
            I.regler(desk, 'administrateur', {'mode': 'auto', 'travaux': 'x'})


if __name__ == '__main__':
    unittest.main()
