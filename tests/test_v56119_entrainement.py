"""5.6.119 (lot F, F6) : entraînement simplifié (capacité, activation avec retour arrière, données anonymisées, réglages, bascule des rôles,
comparaison avant adoption, retour au modèle précédent).

Machine simulée (``faux_machine56119``), faux PyTorch (sortie simulée de ``torch.cuda.is_available()``), faux Unsloth (API d'entraînement
supposée, à vérifier sur une vraie installation). Le lanceur root et son module d'entraînement sont chargés comme modules et appelés avec le
système simulé ; rien n'est exécuté en root, aucun réseau. Données fictives (DURAND, MARTIN, DOS-001, example.test).
"""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import faux_machine56119 as F
from test_v56119_unsloth_serveur import Base, R, GIO, placement_selon_ollama
from agent import entrainement56119 as E
from agent import moteur56118 as M
from agent import unsloth_serveur56119 as U
from agent.common import Stop

ENT = R.entrainement()


def carte(fab, device, gio, gfx=''):
    return {'carte': 'card0', 'fabricant': fab, 'device': device, 'gfx': gfx, 'vram_total': int(gio * GIO), 'vram_utilisee': 0}


class Capacite(unittest.TestCase):
    def test_verdicts(self):
        c = ENT.capacite(R, {'cartes': [carte('amd', '0x7480', 16, 'gfx1102'), carte('amd', '0x7480', 16, 'gfx1102')], 'rocm': {'gfx': [], 'complet': False}})
        self.assertEqual((c['verdict'], c['hsa'], c['torch'], c['milliards_max']), ('compatibilite', '11.0.0', 'rocm', 14))   # RX 7600 XT
        self.assertIn('gfx1102', c['raison'])
        c = ENT.capacite(R, {'cartes': [carte('amd', '0x67df', 8, 'gfx803')], 'rocm': {}})
        self.assertEqual(c['verdict'], 'impossible')
        self.assertIn('trop ancienne', c['raison'])
        c = ENT.capacite(R, {'cartes': [carte('amd', '0x73ff', 6, 'gfx1032')], 'rocm': {}})
        self.assertEqual(c['verdict'], 'impossible')
        self.assertIn('mémoire insuffisante', c['raison'])
        c = ENT.capacite(R, {'cartes': [carte('amd', '0x744c', 24, 'gfx1100')], 'rocm': {'gfx': ['gfx1100'], 'complet': True}})
        self.assertEqual((c['verdict'], c['hsa']), ('possible', ''))
        c = ENT.capacite(R, {'cartes': [carte('amd', '0x744c', 24, 'gfx1100')], 'rocm': {'gfx': [], 'complet': False}})
        self.assertEqual(c['verdict'], 'impossible')
        self.assertIn('ROCm absent', c['raison'])
        c = ENT.capacite(R, {'cartes': [carte('nvidia', '0x2684', 24)], 'cuda': True})
        self.assertEqual((c['verdict'], c['torch'], c['milliards_max']), ('possible', 'cuda', 22))
        self.assertEqual(ENT.capacite(R, {'cartes': []})['verdict'], 'impossible')
        self.assertEqual(ENT.milliards_max(16 * GIO), 14)
        self.assertEqual(R.hsa_override('gfx1030'), '')
        self.assertEqual(R.hsa_override('gfx1031'), '10.3.0')
        self.assertIsNone(R.hsa_override('gfx900'))

    def test_reglages_et_base(self):
        self.assertEqual(E.reglages_auto(16 * GIO, 300, 9), {'rang': 16, 'sequence': 2048, 'epoques': 3, 'taux': 2e-4, 'lot': 2})
        self.assertEqual(E.reglages_auto(16 * GIO, 3000, 14), {'rang': 8, 'sequence': 2048, 'epoques': 2, 'taux': 2e-4, 'lot': 1})
        self.assertEqual(E.reglages_auto(8 * GIO, 9000, 7), {'rang': 8, 'sequence': 1024, 'epoques': 1, 'taux': 1e-4, 'lot': 1})
        self.assertEqual(E.base_choisie({'milliards_max': 14}, 'qwen4'), 'qwen3.5-9b')      # Qwen4-35B ne tient pas en QLoRA sur 16 Go
        self.assertEqual(E.base_choisie({'milliards_max': 40}, 'qwen4'), 'qwen4-35b-a3b')
        self.assertEqual(E.base_choisie({'milliards_max': 4}, ''), '')


class Donnees(Base):
    def collecteurs(self):
        return {'trames': E.collecter_trames,
                'livrables': lambda d: [
                    {'type': 'livrables', 'source': 'livrable:a', 'dossier': 'DOS-001', 'nom': 'Conclusions DURAND', 'instruction': 'Rédige des conclusions.',
                     'sortie': 'Conclusions fictives pour Paul DURAND contre la société KERVILAC (paul.durand@example.test).'},
                    {'type': 'livrables', 'source': 'livrable:b', 'dossier': 'DOS-002', 'nom': 'Note réservée', 'instruction': 'x', 'sortie': 'Texte fictif.'},
                    {'type': 'livrables', 'source': 'livrable:c', 'dossier': 'DOS-003', 'nom': 'Pièces adverses n° 3', 'instruction': 'x', 'sortie': 'Texte fictif.'},
                    {'type': 'livrables', 'source': 'livrable:d', 'dossier': 'DOS-003', 'nom': 'Lettre officielle', 'instruction': 'x',
                     'sortie': 'Lettre confidentielle entre avocats, fictive, au confrère.'}],
                'corrections': E.collecter_corrections, 'reponses': lambda d: []}

    def test_exclusions_pseudonymisation_apercu_validation(self):
        with patch.object(E, '_caches', return_value={'DOS-002'}):
            out = E.preparer(self.desk, 'admin@example.test', {'trames': True, 'livrables': True}, self.collecteurs())
        fiche = out['apercu']['fiche']
        self.assertEqual(fiche['statut'], 'a_valider')
        self.assertEqual(fiche['exclus'].get('dossier réservé ou exclu'), 1)
        self.assertEqual(fiche['exclus'].get('pièce adverse'), 1)
        self.assertEqual(fiche['exclus'].get('confidentiel ou correspondance entre avocats'), 1)
        self.assertEqual(fiche['par_type'], {'trames': 2, 'livrables': 1})
        d = E.dossier_jeux(self.desk) / out['jeu']
        texte = (d / 'train.jsonl').read_text(encoding='utf-8') + (d / 'test.jsonl').read_text(encoding='utf-8')
        self.assertNotIn('DURAND', texte)                                                    # pseudonymisé avant l'écriture
        self.assertNotIn('KERVILAC', texte)
        self.assertEqual(fiche['mis_de_cote'] + fiche['exemples'], 3)
        self.assertGreaterEqual(fiche['mis_de_cote'], 1)                                     # mis de côté dès la préparation
        sources = json.loads((d / 'sources.json').read_text(encoding='utf-8'))
        self.assertIn('livrable:a', sources['sources'])                                     # traçabilité
        self.assertNotIn('livrable:b', sources['sources'])
        self.assertLessEqual(len(out['apercu']['exemples']), 10)
        with self.assertRaises(Stop):
            E.lancer(self.desk, 'admin@example.test', {'jeu': out['jeu']})
        E.valider(self.desk, 'admin@example.test', out['jeu'])
        self.assertEqual(E.etat(self.desk)['jeux'][out['jeu']]['statut'], 'valide')

    def test_jeu_refuse_si_identifiant_en_clair(self):
        with patch('agent.pseudo540.Pseudonymizer.text', lambda self, v: str(v)), patch.object(E, '_caches', return_value=set()):
            with self.assertRaises(Stop) as ex:
                E.preparer(self.desk, 'admin@example.test', {'livrables': True}, self.collecteurs())
        self.assertTrue(str(ex.exception).startswith('jeu_identifiant_en_clair'))
        self.assertIn('adresse électronique', str(ex.exception))
        self.assertFalse(list(E.dossier_jeux(self.desk).glob('*/train.jsonl')) if E.dossier_jeux(self.desk).exists() else [])
        motifs = E.controle_final(self.desk, ['Écrire à maitre@example.test', 'Tél. 06 12 34 56 78', 'SIREN 732 829 320', '12 rue des Lilas',
                                              'IBAN FR76 3000 6000 0112 3456 7890 189'], connus=[])
        self.assertEqual(motifs, ['IBAN', 'SIREN', 'adresse postale', 'adresse électronique', 'téléphone'])
        self.assertEqual(E.controle_final(self.desk, ['Texte anonymisé : [PERSONNE_1] contre [SOCIETE_1].'], connus=['DURAND']), [])

    def test_sources_par_defaut_et_inconnues(self):
        html_cases = E.section_html.__doc__
        self.assertTrue(html_cases)
        self.assertEqual(E.COCHEES_DEFAUT, ('trames', 'corrections'))                        # décision 11
        with self.assertRaises(Stop):
            E.preparer(self.desk, 'admin@example.test', {'sources': ['pieces_adverses']})
        with self.assertRaises(Stop):
            E.preparer(self.desk, 'admin@example.test', {})

    def test_memoire_coupee(self):
        with patch('agent.memoire5688.reglages', return_value={'actif': False}), patch.object(E, '_caches', return_value=set()):
            out = E.preparer(self.desk, 'admin@example.test', {'trames': True, 'livrables': True}, self.collecteurs())
        self.assertEqual(out['apercu']['fiche']['par_type'], {'trames': 2})
        self.assertEqual(out['apercu']['fiche']['exclus'].get('mémoire coupée par le réglage du cabinet'), 4)


class Activation(Base):
    def test_activation_et_retour_arriere(self):
        self.installer()
        self.machine.torch = (False, 0)                                                      # faux PyTorch : les cartes ne sont pas vues
        statut, d = self.appel('serveur/entrainement/activer', {})
        self.assertEqual(statut, '200 OK', d)
        r = self.traiter()
        self.assertEqual((r['etat'], r['motif']), ('echec', 'entrainement_impossible'))
        envs = [e for e in self.machine.envs if 'UNSLOTH_LLAMA_CPP_BACKEND' in e]
        self.assertNotIn('UNSLOTH_NO_TORCH', envs[-2])                                       # réinstallation avec PyTorch…
        self.assertEqual((envs[-2]['UNSLOTH_TORCH_BACKEND'], envs[-2]['UNSLOTH_LLAMA_CPP_BACKEND']), ('rocm', 'vulkan'))
        self.assertEqual(envs[-1].get('UNSLOTH_NO_TORCH'), '1')                              # …puis retour à l'installation précédente
        self.assertFalse((self.machine.base / 'etc' / 'systemd' / 'system' / 'unsloth-studio.service.d' / 'rocm.conf').exists())
        e = self.etat()['entrainement']
        self.assertEqual((e['etat'], e['retour_effectue']), ('impossible', True))
        html = self.section()
        self.assertIn('L’entraînement ne peut pas être activé sur ces cartes : PyTorch ne voit pas les cartes', html)
        self.assertEqual(self.etat()['service'], 'actif')                                    # la conversation n'est jamais cassée
        # deuxième essai, PyTorch voit les deux cartes : réglage de compatibilité reporté dans le service
        self.machine.torch = (True, 2)
        self.appel('serveur/entrainement/activer', {})
        self.assertEqual(self.traiter()['etat'], 'reussie')
        conf = (self.machine.base / 'etc' / 'systemd' / 'system' / 'unsloth-studio.service.d' / 'rocm.conf').read_text(encoding='utf-8')
        self.assertIn('HSA_OVERRIDE_GFX_VERSION=11.0.0', conf)
        self.assertIn('UNSLOTH_ROCM_GFX_ARCH=gfx1102', conf)
        self.assertEqual(self.etat()['entrainement']['cartes_vues'], 2)
        html = self.section()
        self.assertIn('Possible avec réglage de compatibilité', html)
        self.assertIn('jusqu’à 14 milliards de paramètres en QLoRA sur une carte de 16 Go', html)


class Cycle(Base):
    def preparer_moteur(self):
        self.installer()
        self.appel('serveur/appliquer', {})
        self.machine.unsloth.placement = placement_selon_ollama(self.machine)
        self.traiter()
        f = dict(M.fournisseur(self.desk.c))
        f['url'] = self.machine.unsloth.url
        self.desk.setting(M.CLE_FOURNISSEUR, f)
        self.desk.c['ai_providers'][M.ID] = f
        self.appel('serveur/essai', {})
        self.appel('serveur/entrainement/activer', {})
        self.assertEqual(self.traiter()['etat'], 'reussie')
        with patch.object(E, '_caches', return_value=set()):
            out = E.preparer(self.desk, 'admin@example.test', {'trames': True}, {'trames': E.collecter_trames})
        E.valider(self.desk, 'admin@example.test', out['jeu'])
        return out['jeu']

    def test_bascule_des_roles_comparaison_adoption_et_retour(self):
        jeu = self.preparer_moteur()
        self.machine.unsloth.pas = 3                                                       # faux entraînement : trois étapes par lecture
        self.assertTrue(M.roles_actuels(self.desk.c)['complexe']['sur_moteur'])
        with patch.object(R, 'JEUX_ENTRAINEMENT', E.dossier_jeux(self.desk)):
            statut, d = self.appel('serveur/entrainement/lancer', {'jeu': jeu, 'nuit': False})
            self.assertEqual(statut, '200 OK', d)
            roles = M.roles_actuels(self.desk.c)
            self.assertFalse(roles['rapide']['sur_moteur'] or roles['complexe']['sur_moteur'])   # bascule sur Ollama pendant l'entraînement
            r = self.traiter()
            self.assertEqual(r['etat'], 'reussie', r)
        reglages = self.machine.unsloth.entrainement['reglages']
        self.assertEqual((reglages['method'], reglages['lora_r'], reglages['load_in_4bit']), ('qlora', 16, True))
        self.assertEqual(reglages['base_model'], 'unsloth/Qwen3.5-9B')
        self.assertTrue((self.machine.base / 'opt' / 'unsloth' / 'entrainement' / 'v1' / 'train.jsonl').is_file())
        self.assertIn('Entraînement en cours : réponses par Ollama jusqu’à 06 h 00', self.section())
        prog = E.progression(self.desk)
        self.assertEqual((prog['etat'], prog['pourcent']), ('en_cours', 60))   # la section a déjà lu le suivi une fois
        statut, d = self.appel('serveur/entrainement/terminer', {})
        self.assertIn('pas terminé', d['message'])
        E.progression(self.desk)
        statut, d = self.appel('serveur/entrainement/terminer', {})
        self.assertIn('Rôles remis', d['message'])
        roles = M.roles_actuels(self.desk.c)
        self.assertTrue(roles['rapide']['sur_moteur'] and roles['complexe']['sur_moteur'])      # retour à la fin
        # comparaison : une tâche baisse → adoption refusée
        bas = lambda desk, modele, cas, cote: ({'classification': 0.9, 'redaction': 0.7 if 'cabinet' in modele else 0.8, 'mis_de_cote': 0.5}, [])
        out = E.comparer(self.desk, 'admin@example.test', 1, evaluer=bas)
        self.assertFalse(out['adoption_permise'])
        with self.assertRaises(Stop) as ex:
            E.adopter(self.desk, 'admin@example.test', 1, {'cle': 'cle-adoption-1'})
        self.assertEqual(str(ex.exception), 'adoption_refusee')
        self.assertIn('le modèle entraîné fait moins bien', self.section())
        # aucune baisse → adoption, export GGUF, modèle en service, puis retour au modèle précédent
        haut = lambda desk, modele, cas, cote: ({'classification': 0.9, 'redaction': 0.85 if 'cabinet' in modele else 0.8, 'mis_de_cote': 0.6},
                                               [{'question': 'Q fictive', 'reponse': 'Réponse %s' % modele}])
        self.assertTrue(E.comparer(self.desk, 'admin@example.test', 1, evaluer=haut)['adoption_permise'])
        statut, d = self.appel('serveur/entrainement/adopter', {'version': 1})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(self.traiter()['etat'], 'reussie')
        self.assertEqual(self.etat()['modele_adopte']['version'], 1)
        fiche = E.etat(self.desk)['fiches']['1']
        self.assertEqual((fiche['base'], fiche['categories']), ('qwen3.5-9b', ['trames']))
        html = self.section()
        self.assertIn('Revenir au modèle précédent', html)
        self.assertIn('Réponses côte à côte', html)
        statut, d = self.appel('serveur/entrainement/revenir', {})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(self.traiter()['etat'], 'reussie')
        self.assertIsNone(self.etat()['modele_adopte'])
        self.assertEqual(self.etat()['versions_entrainees'][0]['version'], 1)                # versions gardées, rien supprimé

    def test_lancer_cette_nuit_par_defaut(self):
        jeu = self.preparer_moteur()
        with patch.object(R, 'JEUX_ENTRAINEMENT', E.dossier_jeux(self.desk)):
            statut, d = self.appel('serveur/entrainement/lancer', {'jeu': jeu})
            self.assertEqual(statut, '200 OK', d)
            self.assertIn('cette nuit (22:00 – 06:00)', d['message'])
            self.assertEqual(self.traiter()['etat'], 'reussie')
        run = next(c for c in self.machine.commandes if c[0] == 'systemd-run')
        self.assertIn('--on-calendar=*-*-* 22:00:00', run)
        self.assertIn('--uid=unsloth', run)
        self.assertEqual(self.etat()['entrainement']['etat'], 'programme')
        self.assertTrue(M.roles_actuels(self.desk.c)['complexe']['sur_moteur'])          # rien ne bascule avant l'heure
        self.appel('serveur/entrainement/annuler', {})
        self.assertEqual(self.traiter()['etat'], 'reussie')
        self.assertEqual(self.etat()['entrainement']['etat'], 'annule')


if __name__ == '__main__':
    unittest.main()
