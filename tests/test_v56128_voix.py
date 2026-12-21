"""5.6.128 (P12) : « Installer la voix » — plan selon le poste, taille confirmée, installations existantes réutilisées, essai guidé.

Base temporaire réelle ; sonde du poste, moteur de dictée et téléchargements simulés (aucun réseau) ; le micro absent est traité côté
navigateur (``v56128-voix.js`` : messages vérifiés ici). Données fictives.
"""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent import dictee56110 as D, piper56118 as PI, voix56128 as V
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

ROOT = Path(__file__).resolve().parents[1]
MODESTE = {'ram': 4.0, 'coeurs': 2}
PUISSANT = {'ram': 32.0, 'coeurs': 12}


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        for cible, nom, valeur in ((D, 'executable', lambda: '/opt/whisper-cli'), (PI, 'moteur_present', lambda: True),
                                   (V, '_langue', lambda: 'fr'), (V, '_genre', lambda desk, owner: 'femme')):
            p = patch.object(cible, nom, valeur)
            p.start()
            self.addCleanup(p.stop)

    def env(self, role, data=None, methode='POST'):
        brut = json.dumps(data or {}).encode()
        return {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': 'https://cabinet.example.test', 'HTTP_X_CSRF_TOKEN': 't', 'CONTENT_TYPE': 'application/json',
                'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut), 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_X_AXIORHUB_USER': 'cabinet'}

    def appel(self, role, data=None, methode='POST', route='installer'):
        out = V.api(self.env(role, data, methode), self.d, {'origin': 'https://cabinet.example.test', 'csrf': 't'}, '/p', V.PREFIXE + route, {}, methode)
        out['json'] = json.loads(out['body'])
        return out


class Plan(Base):
    def test_P12_poste_modeste_et_puissant(self):
        p = V.plan(self.d, poste=MODESTE)
        self.assertEqual(p['dictee']['modele'], 'rapide')
        self.assertIn('4 Go de mémoire et 2 cœurs', p['dictee']['pourquoi'])
        self.assertEqual(V.plan(self.d, poste=PUISSANT)['dictee']['modele'], 'equilibre')
        self.assertEqual(p['voix']['cle'], 'fr-femme')
        self.assertEqual(p['octets'], D.MODELES['rapide']['octets'] + PI.CATALOGUE['fr-femme']['taille'])
        self.assertEqual(p['mo'], round(p['octets'] / 1e6))

    def test_P12_voix_de_l_avatar_et_elements_deja_installes(self):
        with patch.object(V, '_genre', lambda desk, owner: 'homme'):
            self.assertEqual(V.plan(self.d, poste=MODESTE)['voix']['cle'], 'fr-homme')
        with patch.object(PI, 'installee', lambda desk, cle: True), patch.object(D, 'modele_installe', lambda s, i: True):
            p = V.plan(self.d, poste=MODESTE)
            html = V.section_html(self.d, '/p', 'administrateur')
        self.assertEqual(p['octets'], 0)                                                # rien à télécharger : rien n'est annoncé
        self.assertIn('(déjà installé)', html)
        self.assertNotIn('Télécharger environ', html)

    def test_P12_serveur_sans_moteur_de_dictee(self):
        with patch.object(D, 'executable', lambda: None), patch.object(D, 'raison_absence', lambda c: 'serveur'):
            p = V.plan(self.d, poste=PUISSANT)
        self.assertIsNone(p['dictee'])
        self.assertTrue(any('installation serveur' in r for r in p['raisons']))


class Installer(Base):
    def test_P12_taille_confirmee_puis_installations_existantes(self):
        with patch.object(V, 'sonde', lambda: MODESTE):
            empreinte = V.plan(self.d)['empreinte']
            r = self.appel('administrateur', {'empreinte': 'autre', 'cle': 'cle-p12-essai-0001'})
            self.assertEqual((r['status'], r['json']['error']), ('409 Conflict', 'plan_perime'))
            dictee, voix = [], []
            with patch.object(D, 'ecrire', lambda desk, owner, action, d: dictee.append((action, d)) or {'message': 'Dictée lancée.'}), \
                    patch.object(PI, 'demander', lambda desk, owner, role, cles: voix.append(cles) or {'message': 'Voix en file.'}):
                r = self.appel('administrateur', {'empreinte': empreinte, 'cle': 'cle-p12-essai-0002'})
        self.assertEqual(r['status'], '200 OK', r['body'])
        self.assertEqual(dictee[0][0], 'installer')
        self.assertEqual((dictee[0][1]['modele'], dictee[0][1]['langue']), ('rapide', 'fr'))
        self.assertEqual(voix, [['fr-femme']])
        self.assertIn('essai guidé', r['json']['message'])

    def test_P12_reserve_a_l_administrateur(self):
        r = self.appel('avocat', {'empreinte': 'x'})
        self.assertEqual(r['status'], '403 Forbidden')
        self.assertEqual(self.appel('avocat', methode='GET', route='etat')['status'], '200 OK')
        html = V.section_html(self.d, '/p', 'avocat')
        self.assertNotIn('vx128-form', html)
        self.assertIn('réservé à l’administrateur', html)
        self.assertIn('Essai guidé', html)                                              # l'essai reste proposé à chacun
        from agent.standalone_auth import allowed
        self.assertFalse(allowed('avocat', 'POST', '/api440/' + V.PREFIXE + 'installer'))
        self.assertTrue(allowed('administrateur', 'POST', '/api440/' + V.PREFIXE + 'installer'))

    def test_P12_empreinte_fausse_refusee_par_le_telechargement_reutilise(self):
        contenu = b'modele-fictif-de-dictee' * 10
        faux = {'fichier': 'ggml-base-q5_1.bin', 'octets': len(contenu), 'sha256': hashlib.sha256(contenu).hexdigest(), 'nom': 'Rapide',
                'conseil': 'essai', 'mesure': '1 s'}
        with tempfile.TemporaryDirectory() as etat, patch.dict(D.MODELES, {'rapide': faux}):
            with self.assertRaisesRegex(Stop, 'empreinte'):
                D.telecharger(etat, 'rapide', lambda url, timeout: io.BytesIO(contenu[:-1] + b'Z'))
            self.assertFalse(D.modele_installe(etat, 'rapide'))


class Ecran(Base):
    def test_P12_carte_confirmation_essai_et_branchements(self):
        with patch.object(V, 'sonde', lambda: PUISSANT):
            html = V.section_html(self.d, '/p', 'administrateur')
        self.assertIn('Installer la voix (', html)
        self.assertIn('data-vx128-confirmer="Télécharger environ', html)
        for etape in ('Tester le micro', 'Dicter une phrase', 'Écouter une phrase'):
            self.assertIn(etape, html)
        js = (ROOT / 'agent' / 'static' / 'v56128-voix.js').read_text(encoding='utf-8')
        for attendu in ('aucun micro branché ou reconnu', 'autorisation du micro refusée', 'window.confirm', "'/dictation'", 'piper/essai'):
            self.assertIn(attendu, js)
        from agent import web440
        self.assertEqual(web440.STATIC['/static/v56128-voix.js'], 'text/javascript')
        self.assertIn('voix56128', (ROOT / 'agent' / 'parametres5621.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
