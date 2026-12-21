"""5.6.122 : garde-fou du dépôt contre les vers qui visent les agents de code (famille « Shai-Hulud » / « AI Hulud », décembre 2026).

Ces vers committent, avec un jeton volé, un script (``.github/setup.js``) et des réglages d'agents (``.claude/settings.json``,
``.gemini/settings.json``, ``.cursor/``, ``.vscode/``) qui le lancent à l'ouverture d'une session, et ajoutent une action GitHub qui
réclame des secrets. Le dépôt d'AxiorHub n'en contient aucun : ce test échoue dès qu'un tel fichier ou une action non prévue apparaît,
avant qu'un agent ou la CI ne l'exécute. Lecture seule, aucun réseau.
"""
import os
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
DOSSIERS_AGENTS = {'.claude', '.gemini', '.cursor', '.vscode', '.windsurf', '.codex', '.continue'}
IGNORES = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', 'build', 'dist'}
ACTIONS_ADMISES = {'actions/checkout', 'actions/download-artifact', 'actions/setup-node', 'actions/setup-python', 'actions/upload-artifact',
                   'shivammathur/setup-php'}
SECRETS_ADMIS = {'APPLE_CERTIFICAT_P12', 'APPLE_CERTIFICAT_MOT_DE_PASSE', 'APPLE_IDENTITE',   # 5.6.128 : signature Apple, saisie par l'avocat seul
                 'APPLE_API_CLE_P8', 'APPLE_API_CLE_ID', 'APPLE_API_EMETTEUR'}   # en ajouter un exige de le déclarer ici


def _parcourir():
    for racine, dossiers, fichiers in os.walk(ROOT):
        dossiers[:] = [d for d in dossiers if d not in IGNORES]
        yield Path(racine), dossiers, fichiers


class DepotSain(unittest.TestCase):
    def test_aucun_reglage_d_agent_ni_script_de_lancement(self):
        trouves = []
        for racine, dossiers, fichiers in _parcourir():
            trouves += [str((racine / d).relative_to(ROOT)) for d in dossiers if d in DOSSIERS_AGENTS]
            if racine.name == '.github':
                trouves += [str((racine / f).relative_to(ROOT)) for f in fichiers if f.endswith(('.js', '.mjs', '.cjs'))]
        self.assertEqual(trouves, [], 'réglages d’agent ou script inattendus : vérifier l’historique avant toute session d’agent')

    def test_workflows_limites_aux_actions_et_secrets_prevus(self):
        workflows = sorted((ROOT / '.github' / 'workflows').glob('*.y*ml'))
        self.assertTrue(workflows)
        for w in workflows:
            texte = w.read_text(encoding='utf-8')
            actions = {re.sub(r'@.*$', '', u).strip('\'"') for u in re.findall(r'^\s*-?\s*uses:\s*(\S+)', texte, re.M)}
            self.assertLessEqual(actions, ACTIONS_ADMISES, (w.name, sorted(actions - ACTIONS_ADMISES)))
            secrets = set(re.findall(r'secrets\.([A-Za-z0-9_]+)', texte)) - {'GITHUB_TOKEN'}
            self.assertLessEqual(secrets, SECRETS_ADMIS, (w.name, sorted(secrets - SECRETS_ADMIS)))
            self.assertNotRegex(texte, r'deploy-pipeline-action|node\s+\.github/')


if __name__ == '__main__':
    unittest.main()
