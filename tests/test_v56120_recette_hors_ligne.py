"""5.6.120 (lot PV1) : recette mesurée « continuité sans IA et hors ligne » (``scripts/recette-hors-ligne.py``).

La recette monte un cabinet fictif dans un dossier temporaire, arrête l'IA, coupe le réseau (simulé dans le processus) et exerce les
fonctions locales par les services du logiciel ; les recherches distantes doivent être indisponibles et dites comme telles. En plus de la
coupure de la recette, ces essais refusent toute résolution de nom et toute connexion hors de 127.0.0.1 / localhost / ::1. Données fictives.
"""
import importlib.util
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from agent.common import Stop

ROOT = Path(__file__).resolve().parents[1]
LOCAUX = ('127.0.0.1', 'localhost', '::1')
_getaddrinfo = socket.getaddrinfo
_connect = socket.socket.connect


def _resolution_locale(host, *a, **k):
    if str(host) not in LOCAUX:
        raise AssertionError('résolution de nom refusée dans ces essais : %s' % host)
    return _getaddrinfo(host, *a, **k)


def _connexion_locale(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and adresse[0] not in LOCAUX:
        raise AssertionError('aucun appel réseau réel dans ces essais')
    return _connect(self, adresse, *a, **k)


def charger():
    spec = importlib.util.spec_from_file_location('recette_hors_ligne', ROOT / 'scripts' / 'recette-hors-ligne.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R = charger()


def setUpModule():
    global _rustines
    _rustines = [patch('socket.getaddrinfo', _resolution_locale), patch.object(socket.socket, 'connect', _connexion_locale),
                 patch('smtplib.SMTP.connect', side_effect=AssertionError('envoi SMTP tenté'))]
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


class Recette(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        from sqlite_cleanup import close_sqlite_under
        cls.rapport = R.executer(Path(cls.tmp.name) / 'cabinet')
        close_sqlite_under(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def ligne(self, code):
        return next(l for l in self.rapport['lignes'] if l['code'] == code)

    def test_recette_reussie_ia_arretee_reseau_coupe(self):
        r = self.rapport
        self.assertTrue(r['bilan']['reussie'], json.dumps(r['lignes'], ensure_ascii=False, indent=1))
        self.assertEqual(self.ligne('ia')['etat'], 'fonctionne')
        self.assertIn('IA arrêtée', self.ligne('ia')['detail'])
        self.assertEqual(self.ligne('reseau')['etat'], 'fonctionne')
        self.assertEqual(r['coupure'], 'simulée dans le processus')

    def test_fonctions_locales_mesurees(self):
        attendues = {'dossiers', 'documents', 'edition', 'classement', 'agenda', 'facturation', 'ocr', 'index'}
        locales = {l['code']: l for l in self.rapport['lignes'] if l['genre'] == 'locale'}
        self.assertEqual(set(locales), attendues)
        for code, l in locales.items():
            self.assertIn(l['etat'], ('fonctionne', 'absent') if code == 'ocr' else ('fonctionne',), l)
            self.assertIsInstance(l['temps_ms'], int)
            self.assertGreaterEqual(l['temps_ms'], 0)
            self.assertEqual(l['tentatives_exterieures'], [], 'une fonction locale a tenté de sortir : %s' % l)
        self.assertIn('Facture F-', locales['facturation']['detail'])
        self.assertIn('solde nul', locales['facturation']['detail'])
        self.assertIn('CORRESPONDANCES', locales['classement']['detail'])
        self.assertIn('version 2', locales['edition']['detail'])

    def test_recherches_distantes_indisponibles_et_dites_sans_erreur_brute(self):
        for code in ('registres', 'bodacc'):
            l = self.ligne(code)
            self.assertEqual(l['etat'], 'indisponible_annonce', l)
            for brut in R.BRUTS:
                self.assertNotIn(brut.lower(), l['detail'].lower())
        self.assertIn('ce poste n’a pas accès à Internet', self.ligne('registres')['detail'])
        hotes = {t['hote'] for t in self.rapport['tentatives'] if t['fonction'] in ('registres', 'bodacc')}
        self.assertEqual(hotes, {'recherche-entreprises.api.gouv.fr', 'bodacc-datadila.opendatasoft.com'})
        self.assertTrue(all(t['genre'] == 'résolution de nom' for t in self.rapport['tentatives'] if t['fonction'] != 'reseau'))

    def test_rapport_lisible_par_l_avocat(self):
        md = R.markdown(self.rapport)
        for morceau in ('# Recette « continuité sans IA et hors ligne »', '| Fonction | Nature | État | Temps | Constat |', 'Recette réussie.',
                        'Facturation (émission et règlement)', 'Indisponible, annoncé comme tel', 'Tentatives de connexion vers l’extérieur (toutes refusées)',
                        'il ne garantit pas, à lui seul, la confidentialité'):
            self.assertIn(morceau, md)
        self.assertNotIn('Traceback', md)


class Cas(unittest.TestCase):
    def test_coupure_simulee_refuse_et_releve(self):
        with R.CoupureReseau() as c:
            c.fonction = 'essai'
            with self.assertRaises(socket.gaierror):
                socket.getaddrinfo('cloud.example.test', 443)
            with self.assertRaises(OSError):
                socket.create_connection(('192.0.2.10', 80), timeout=1)
            self.assertTrue(socket.getaddrinfo('127.0.0.1', 80))
        self.assertEqual([(t['hote'], t['genre']) for t in c.tentatives], [('cloud.example.test', 'résolution de nom'), ('192.0.2.10', 'connexion')])
        self.assertIs(socket.getaddrinfo, _resolution_locale)          # rien ne reste en place après la recette

    def test_coupure_par_le_systeme_verifiee_sans_requete(self):
        with tempfile.TemporaryDirectory() as t:
            from sqlite_cleanup import close_sqlite_under
            with patch.object(R, 'route_par_defaut', return_value='eth0'):
                r = R.executer(Path(t) / 'c1', reseau_systeme=True, seulement={'ia'})
            reseau = next(l for l in r['lignes'] if l['code'] == 'reseau')
            self.assertEqual(reseau['etat'], 'echec')
            self.assertIn('Le réseau n’est pas coupé (route par défaut par eth0)', reseau['detail'])
            self.assertFalse(r['bilan']['reussie'])
            with patch.object(R, 'route_par_defaut', return_value=''):
                r = R.executer(Path(t) / 'c2', reseau_systeme=True, seulement={'ia'})
            self.assertEqual(next(l for l in r['lignes'] if l['code'] == 'reseau')['etat'], 'fonctionne')
            with patch.object(R, 'route_par_defaut', return_value=None):
                r = R.executer(Path(t) / 'c3', reseau_systeme=True, seulement={'ia'})
            self.assertIn('ne permet pas de vérifier', next(l for l in r['lignes'] if l['code'] == 'reseau')['detail'])
            close_sqlite_under(t)

    def test_fonction_en_panne_ou_qui_sort_est_un_echec_dit_en_francais(self):
        def panne(ctx):
            raise Stop('base_occupee')

        def sortie(ctx):
            try:
                socket.getaddrinfo('mises-a-jour.example.test', 443)
            except socket.gaierror:
                pass
            return 'fonctionne', 'Agenda prétendument local.'
        fonctions = tuple((c, l, g, panne if c == 'documents' else (sortie if c == 'agenda' else f)) for c, l, g, f in R.FONCTIONS)
        with tempfile.TemporaryDirectory() as t, patch.object(R, 'FONCTIONS', fonctions):
            from sqlite_cleanup import close_sqlite_under
            r = R.executer(Path(t) / 'c', seulement={'documents', 'agenda'})
            close_sqlite_under(t)
        doc = next(l for l in r['lignes'] if l['code'] == 'documents')
        self.assertEqual(doc['etat'], 'echec')
        self.assertNotIn('base_occupee', doc['detail'])
        self.assertTrue(doc['detail'])
        ag = next(l for l in r['lignes'] if l['code'] == 'agenda')
        self.assertEqual(ag['etat'], 'echec')
        self.assertIn('Tentative de connexion extérieure imprévue (mises-a-jour.example.test)', ag['detail'])
        self.assertFalse(r['bilan']['reussie'])
        self.assertIn('Recette NON réussie', r['resume'])

    def test_script_ecrit_le_rapport_et_rend_le_code_de_sortie(self):
        faux = {'format': 'axiorhub-recette-hors-ligne-1', 'le': '2026-12-09T08:00:00+00:00', 'version': '5.6.120', 'systeme': 'Essai', 'coupure': 'simulée dans le processus',
                'duree_ms': 1200, 'tentatives': [], 'lignes': [{'code': 'ia', 'fonction': 'Arrêt de l’IA (pause)', 'genre': 'controle', 'genre_libelle': 'Préalable',
                                                               'etat': 'fonctionne', 'etat_libelle': 'Fonctionne', 'attendu': True, 'temps_ms': 3, 'detail': 'IA arrêtée.',
                                                               'tentatives_exterieures': [], 'trace': ''}],
                'bilan': {'locales_ok': 0, 'locales': 0, 'locales_absentes': 0, 'distantes_annoncees': 0, 'distantes': 0, 'reussie': True}}
        faux['resume'] = R.resume(faux)
        with tempfile.TemporaryDirectory() as t:
            with patch.object(R, 'executer', return_value=faux):
                self.assertEqual(R.main(['--sortie', t]), 0)
            self.assertIn('Recette réussie.', (Path(t) / 'recette-hors-ligne.md').read_text(encoding='utf-8'))
            self.assertEqual(json.loads((Path(t) / 'recette-hors-ligne.json').read_text(encoding='utf-8'))['version'], '5.6.120')
            faux['bilan']['reussie'] = False
            with patch.object(R, 'executer', return_value=faux):
                self.assertEqual(R.main(['--sortie', t]), 1)


if __name__ == '__main__':
    unittest.main()
