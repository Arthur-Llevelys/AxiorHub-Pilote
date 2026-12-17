"""5.6.123 : un poste qui règle l'Open WebUI du CABINET (serveur) n'y inscrit jamais ses moteurs de bouclage (Unsloth, Ollama en 127.0.0.1).

Constat de l'avocat (16 décembre 2026) : poste Windows réglé sur « Open WebUI du cabinet (serveur) », modèle Unsloth du poste listé par
l'Open WebUI du serveur, chaque message « An internal error occurred » (adresse host.docker.internal vue depuis le serveur = le serveur).
Faux Open WebUI (``faux_openwebui56118``), aucun réseau. Données fictives.
"""
import unittest
from unittest.mock import patch

from agent import chatgpt5697, conversations56112 as CV
import test_v56118_openwebui as T


class Entrees(unittest.TestCase):
    E = {'moteur': {'connu': True, 'actif': True, 'famille': 'unsloth', 'modele': 'unsloth/Modele-fictif-GGUF',
                    'url': 'http://host.docker.internal:8888/v1', 'cle': 'cle-fictive'},
         'ollama_url': 'http://host.docker.internal:11434', 'modele_prefere': 'unsloth/Modele-fictif-GGUF',
         'config': {'model_routing': {'assistant': {'provider': 'ollama', 'model': 'qwen3.8:27b'}}}}

    def adapter(self, poste=True, instance_du_poste=None, e=None):
        with patch.object(chatgpt5697, 'est_poste', return_value=poste), \
                patch.object(CV, '_poste114', lambda nom, desk, *a: instance_du_poste if nom == '_actif' else (a[0] if a else '')):
            return CV.pour_destination(object(), dict(e or self.E))

    def test_poste_vers_serveur_sans_moteurs_de_bouclage(self):
        out = self.adapter()
        self.assertFalse(out['moteur']['actif'])                       # l'étape « moteur » désactive la connexion ajoutée par AxiorHub
        self.assertEqual(out['ollama_url'], '')                        # Ollama du poste non inscrit
        self.assertEqual(out['modele_prefere'], 'qwen3.8:27b')         # « AxiorHub Avocat » ne repose plus sur le modèle du poste
        self.assertTrue(self.E['moteur']['actif'])                     # entrées d'origine intactes

    def test_inchange_ailleurs(self):
        self.assertEqual(self.adapter(poste=False), self.E)              # serveur : son propre moteur reste inscrit
        self.assertEqual(self.adapter(instance_du_poste={'etat': 'pret'}), self.E)   # Open WebUI de ce poste : même machine
        distant = dict(self.E, moteur=dict(self.E['moteur'], url='https://moteur.example.test/v1'), ollama_url='https://ollama.example.test')
        out = self.adapter(e=distant)
        self.assertTrue(out['moteur']['actif'])                         # moteur joignable par son adresse réseau : gardé
        self.assertEqual(out['ollama_url'], 'https://ollama.example.test')


class Reparation(T.Base):
    def test_connexion_cassee_desactivee_a_la_synchronisation_suivante(self):
        self.moteur('unsloth')
        CV.synchroniser(self.d)                                          # état de l'avocat : connexion du poste inscrite au serveur
        cfg = self.o.openai
        i = cfg['OPENAI_API_BASE_URLS'].index('http://host.docker.internal:8888/v1')
        self.assertTrue(cfg['OPENAI_API_CONFIGS'][str(i)]['enable'])
        with patch.object(chatgpt5697, 'est_poste', return_value=True):
            res = {r['etape']: r for r in CV.synchroniser(self.d)}
        self.assertNotEqual(res['moteur']['etat'], 'echec', res['moteur'])
        self.assertEqual(self.o.openai['OPENAI_API_BASE_URLS'][i], 'http://host.docker.internal:8888/v1')   # rien de supprimé
        self.assertFalse(self.o.openai['OPENAI_API_CONFIGS'][str(i)]['enable'])                             # mais désactivée
        self.assertEqual(self.o.modeles['axiorhub-avocat']['base_model_id'], 'qwen3.8:27b')


if __name__ == '__main__':
    unittest.main()
