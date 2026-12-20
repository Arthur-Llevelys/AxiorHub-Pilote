"""5.6.127 (lots IL, MT, PF) : script de mesure des postes du cabinet (``scripts/mesurer-poste56127.py``).

Recette contre un faux llama-server sur l'adresse de bouclage : vitesse de lecture et d'écriture relevées dans les « timings », taille du texte
fictif proche de la demande, rapport JSON et tableau Markdown sans texte du cabinet ni adresse ; adresse publique ou nom d'hôte refusés ;
moteur injoignable noté sans arrêter la mesure.
"""
import http.server
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

RACINE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('mesurer_poste56127', RACINE / 'scripts' / 'mesurer-poste56127.py')
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


class FauxLlama(http.server.BaseHTTPRequestHandler):
    recus = []

    def log_message(self, *a):
        pass

    def _json(self, valeur):
        corps = json.dumps(valeur).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        if self.path == '/props':
            return self._json({'default_generation_settings': {'n_ctx': 32768}, 'build_info': 'b9999-fictif', 'model_path': '/m/Modele-Fictif-Q4.gguf'})
        return self._json({'data': [{'id': 'modele-fictif'}]})

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        FauxLlama.recus.append(corps)
        n = len(corps['messages'][0]['content']) // 3
        return self._json({'choices': [{'message': {'content': '1. Fictif'}}], 'timings': {'prompt_n': n, 'prompt_per_second': 812.5,
                                                                                          'predicted_n': 40, 'predicted_per_second': 21.3}})


class Mesure(unittest.TestCase):
    def setUp(self):
        self.serveur = http.server.HTTPServer(('127.0.0.1', 0), FauxLlama)
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        self.addCleanup(self.serveur.shutdown)
        self.url = 'http://127.0.0.1:%d' % self.serveur.server_address[1]
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_mesure_et_rapport(self):
        with patch.object(M, 'memoire_carte_occupee', lambda port=None: [7.4, 6.9]):
            r = M.principal(['--llama', self.url, '--nom', 'poste fictif', '--sortie', self.tmp.name, '--tailles', '1000,4000', '--repetitions', '1'])
        self.assertEqual(r['moteur']['modele'], 'Modele-Fictif-Q4.gguf')
        self.assertEqual(r['moteur']['contexte'], 32768)
        self.assertEqual([e['taille'] for e in r['essais']], [1000, 4000])
        self.assertEqual(r['essais'][0]['ecriture_jetons_s'], 21.3)
        self.assertEqual(r['essais'][0]['carte_go'], [7.4, 6.9])
        md = next(Path(self.tmp.name).glob('mesure-*.md')).read_text(encoding='utf-8')
        self.assertIn('| 1000 |', md)
        self.assertIn('7.4 + 6.9', md)
        self.assertNotIn('127.0.0.1', md + json.dumps(r))             # aucune adresse dans le rapport
        self.assertFalse(FauxLlama.recus[-1]['cache_prompt'])

    def test_texte_fictif_a_la_bonne_taille(self):
        t = M.texte_fictif(8000)
        self.assertAlmostEqual(len(t) / M.CARACTERES_PAR_JETON, 8000, delta=200)
        self.assertTrue(t.startswith('1. '))

    def test_adresses_refusees(self):
        for url in ('http://8.8.8.8:8080', 'http://serveur.example.test:8080', 'ftp://127.0.0.1'):
            with self.assertRaises(SystemExit):
                M.verifier_adresse(url)
        self.assertEqual(M.verifier_adresse('http://192.168.1.20:11434/'), 'http://192.168.1.20:11434')

    def test_poste_du_reseau(self):
        self.assertTrue(M.est_ce_poste('http://127.0.0.1:11434'))
        self.assertFalse(M.est_ce_poste('http://192.168.1.20:11434'))
        r = {'poste': 'poste fictif 1', 'date': '2026-12-19T17:00:00+01:00', 'moteur': {'moteur': 'ollama', 'modele': 'modele:fictif'},
             'materiel': {'releve_materiel': 'poste du réseau du cabinet : matériel non relevé'},
             'essais': [{'taille': 1000, 'jetons_lus': 1050, 'lecture_jetons_s': 500.0, 'jetons_ecrits': 256, 'ecriture_jetons_s': 30.1,
                         'duree_s': 9.5, 'carte_go': [], 'charge': {'modele_go': 24.0, 'sur_cartes_go': 18.0, 'part_sur_cartes': 75}}]}
        md = M.tableau_md(r)
        self.assertIn('75 % (18.0 Go sur 24.0)', md)
        self.assertIn('Matériel : — Go', md)

    def test_moteur_injoignable_note(self):
        with patch.object(M, 'memoire_carte_occupee', lambda port=None: []):
            r = M.principal(['--llama', 'http://127.0.0.1:9', '--nom', 'poste fictif', '--sortie', self.tmp.name, '--tailles', '1000', '--repetitions', '1'])
        self.assertIn('injoignable', r['essais'][0]['erreur'])


if __name__ == '__main__':
    unittest.main()
