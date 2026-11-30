"""5.6.114 : branchement de la synchronisation (L5) sur l'Open WebUI installé sur le poste (L4).

Quand le poste a choisi son propre Open WebUI, l'adresse et la clé « courantes » deviennent celles du poste ; la synchronisation doit
pourtant écrire dans l'Open WebUI du CABINET, avec la clé de la personne pour le cabinet, et lire l'Open WebUI local."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent import conversations56112 as CV, openwebui_poste56114 as P, openwebui_synchro56114 as S  # noqa: E402

LOCAL = 'http://127.0.0.1:8781'
CABINET = 'https://ia.cabinet.example.test'


class Desk:
    c = {'state_dir': str(ROOT / 'tests')}


class Branchement(unittest.TestCase):
    def test_adresse_et_cle_du_cabinet_restent_celles_du_serveur(self):
        def poste(nom, desk, *a):
            return {'adresse_locale': LOCAL, 'cle_locale': 'cle-locale-0123456789'}.get(nom)
        with patch.object(CV, '_poste114', side_effect=poste), patch('agent.workstation._configured_url', return_value=CABINET), \
                patch.object(CV, 'cle_api_cabinet', return_value='cle-cabinet-0123456789'):
            self.assertEqual(CV.adresse(Desk()), LOCAL)                 # pages du poste : l'Open WebUI local
            self.assertEqual(CV.adresse_cabinet(Desk()), CABINET)       # synchronisation : le cabinet
            self.assertEqual(CV.cle_api(Desk(), 'durand@example.test'), 'cle-locale-0123456789')

    def test_source_locale_seulement_si_installe_et_choisi(self):
        acces = {'adresse': LOCAL, 'courriel': 'durand@example.test', 'cle': 'cle-locale-0123456789', 'version': '0.13.5',
                 'choisi': True, 'en_marche': True}
        with patch.object(P, 'acces_local', return_value=acces):
            self.assertEqual(S.source_locale(Desk(), 'durand@example.test'), (LOCAL, 'cle-locale-0123456789'))
        with patch.object(P, 'acces_local', return_value=dict(acces, choisi=False)):
            self.assertIsNone(S.source_locale(Desk(), 'durand@example.test'))
        with patch.object(P, 'acces_local', return_value=None):
            self.assertIsNone(S.source_locale(Desk(), 'durand@example.test'))

    def test_la_synchronisation_n_importe_que_l_adresse_du_cabinet(self):
        src = (ROOT / 'agent' / 'openwebui_synchro56114.py').read_text(encoding='utf-8')
        import re
        imports = re.findall(r'from \.conversations56112 import ([^\n]+)', src)
        for ligne in imports:
            noms = [n.strip().split(' as ')[0] for n in ligne.split(',')]
            self.assertNotIn('adresse', noms, ligne)
            self.assertNotIn('cle_api', noms, ligne)


if __name__ == '__main__':
    unittest.main()
