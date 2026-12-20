"""5.6.127 (lot CP) : « Cette tâche dépasse l'IA de ce poste ».

Recette : dossiers fictifs de tailles différentes dans l'index des pièces ; un petit dossier ne déclenche rien ; un dossier plus grand que la
fenêtre du modèle local est annoncé « par étapes », un très grand « dépasse » ; un dossier non indexé n'est pas évalué ; les solutions
viennent dans l'ordre du cahier (poste puissant si relié, IA externe en second choix si réglée et admise, découper toujours) ; le message
d'erreur « contexte insuffisant » les rappelle. Aucun modèle, aucun réseau.
"""
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from agent import depassement56127 as CP


class _Desk:
    def __init__(self, state_dir, num_ctx=32768):
        self.c = {'state_dir': str(state_dir), 'ollama': {'num_ctx': num_ctx}}


class Depassement(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db = sqlite3.connect(Path(self.tmp.name) / 'documents.sqlite3')
        db.execute('CREATE TABLE docs (matter TEXT,path TEXT,etag TEXT,modified TEXT,text TEXT,error TEXT,PRIMARY KEY(matter,path))')
        for mid, n in (('petit', 20_000), ('moyen', 300_000), ('enorme', 3_000_000)):
            db.execute('INSERT INTO docs VALUES (?,?,?,?,?,?)', (mid, '/p1', 'e', '', 'x' * n, ''))
        db.execute('INSERT INTO docs VALUES (?,?,?,?,?,?)', ('petit', '/illisible', 'e', '', 'y' * 900_000, 'pdf_illisible'))
        db.commit()
        db.close()
        self.d = _Desk(self.tmp.name)
        p = patch.object(CP, 'fenetre_locale', lambda config: int(config['ollama']['num_ctx']))
        p.start()
        self.addCleanup(p.stop)

    def test_niveaux(self):
        self.assertEqual(CP.evaluer(self.d, 'petit')['niveau'], 'tient')       # la pièce illisible ne compte pas
        moyen = CP.evaluer(self.d, 'moyen')
        self.assertEqual(moyen['niveau'], 'etapes')
        self.assertEqual(moyen['pages'], 150)
        self.assertEqual(CP.evaluer(self.d, 'enorme')['niveau'], 'depasse')
        self.assertEqual(CP.evaluer(self.d, 'absent')['niveau'], 'inconnu')
        self.assertEqual(CP.evaluer(_Desk(self.tmp.name, num_ctx=262144), 'moyen')['niveau'], 'tient')   # poste avec une grande fenêtre

    def test_avis_et_ordre_des_solutions(self):
        self.assertEqual(CP.avis_html(self.d, 'petit'), '')
        with patch.object(CP, 'options', lambda d: [{'texte': 'Confier ce travail au poste puissant du cabinet'},
                                                    {'texte': 'En second choix : une IA externe'}, {'texte': 'Découper le travail'}]):
            html = CP.avis_html(self.d, 'moyen', '')
        self.assertIn('par étapes', html)
        self.assertLess(html.index('poste puissant'), html.index('second choix'))
        self.assertLess(html.index('second choix'), html.index('Découper'))

    def test_options_reelles(self):
        with patch('agent.moteur_serveur56121.etat_poste', lambda d: {'relie': True, 'disponible': True}), \
                patch('agent.ai_gateway.public_providers', lambda c: [
                    {'id': 'mistral', 'enabled': True, 'secret_configured': True, 'external_data_allowed': True},
                    {'id': 'ollama', 'enabled': True, 'secret_configured': False, 'external_data_allowed': True}]), \
                patch('agent.selection_sources5697.local_strict', lambda d: False):
            cles = [o['cle'] for o in CP.options(self.d)]
        self.assertEqual(cles, ['poste_puissant', 'ia_externe', 'decouper'])
        with patch('agent.moteur_serveur56121.etat_poste', lambda d: {'relie': False}), \
                patch('agent.ai_gateway.public_providers', lambda c: [{'id': 'mistral', 'enabled': True, 'secret_configured': True,
                                                                      'external_data_allowed': True}]), \
                patch('agent.selection_sources5697.local_strict', lambda d: True):
            self.assertEqual([o['cle'] for o in CP.options(self.d)], ['decouper'])   # local strict : jamais d'IA externe proposée

    def test_message_d_erreur(self):
        from agent.erreurs5634 import explain
        m = explain('contexte_ia_insuffisant')
        self.assertIn('poste puissant', m)
        self.assertIn('second choix', m)


if __name__ == '__main__':
    unittest.main()
