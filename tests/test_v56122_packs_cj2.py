"""5.6.122 (lot CJ2) : packs de droit livrés en v2, contrôle d'un dossier de distribution avant signature, script de signature lancé par
l'avocat, garde-fou contre une méthode personnelle recopiée dans le registre.

Données fictives seulement (DURAND, MARTIN, example.test) ; aucune connexion : la résolution des noms hors de la machine est refusée et
aucune archive n'est téléchargée. Les signatures sont faites avec une clé Ed25519 fabriquée pour l'essai (format SSHSIG).
"""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent import packs56121 as P   # noqa: E402
from agent import routage56122 as R   # noqa: E402
from test_v56121_packs import CleEssai   # noqa: E402

_vrai_getaddrinfo = socket.getaddrinfo


def _local_seulement(hote, *args, **kwargs):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise socket.gaierror('résolution refusée pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *args, **kwargs)


def setUpModule():
    global _p
    _p = patch('socket.getaddrinfo', _local_seulement)
    _p.start()


def tearDownModule():
    _p.stop()


def _banc():
    spec = importlib.util.spec_from_file_location('banc_packs_cj2', RACINE / 'scripts' / 'banc-packs.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _archive_du_pack(code, modifier=None):
    fichiers, _ = P._lire_dossier(P.RACINE / code)
    fichiers = {n: b for n, b in fichiers.items() if n != P.SIGNATURE}
    if modifier:
        modifier(fichiers)
    t = io.BytesIO()
    with zipfile.ZipFile(t, 'w') as z:
        for n, b in sorted(fichiers.items()):
            z.writestr(n, b)
    return t.getvalue()


def _sha(b):
    return 'sha256:' + hashlib.sha256(b).hexdigest()


class PacksLivres(unittest.TestCase):
    def test_packs_livres_conformes_au_registre_de_routage(self):   # 5.6.132 : huit droits ouverts ; 5.6.134 : trames « preparer-… »
        registre = R.catalogue()
        for code, version in {'FR': 2, 'CA-QC': 2, 'US': 2, 'DE': 4, 'ES': 4, 'GB-EAW': 4, 'BE': 3, 'CH': 3, 'CA-ON': 3, 'CA-FED': 3}.items():
            res = P.charger(code)
            self.assertTrue(res['valide'] and P._complet(res), code)
            self.assertEqual(res['version'], version, code)
            self.assertEqual(registre[code]['version'], version, code)
            self.assertEqual(P.empreinte_piece((P.RACINE / code / 'pack.json').read_bytes()), registre[code]['manifest'], code)
            self.assertTrue(res['pack']['trames'], code)                 # v2 : trames des tâches routées

    def test_pack_finlandais_v2_conforme_au_registre_de_routage(self):   # 5.6.122 (lot FI) ; 5.6.132 : droit ouvert, non relu
        registre = R.catalogue()
        res = P.charger('FI')
        self.assertTrue(res['valide'] and P._complet(res))
        self.assertEqual((res['version'], registre['FI']['version']), (3, 3))   # 5.6.134
        self.assertEqual(P.empreinte_piece((P.RACINE / 'FI' / 'pack.json').read_bytes()), registre['FI']['manifest'])
        self.assertEqual({t: registre['FI']['tasks'][t]['template_file'] for t in registre['FI']['tasks']},
                         {t: 'trames/%s.txt' % t for t in ('demand', 'nda', 'amendment', 'review', 'research', 'exhibits')})
        self.assertFalse(any(c['enabled'] for c in registre['FI']['connectors']))

    def test_aucun_pack_livre_ne_se_dit_relu(self):
        for code in P.codes_livres():
            relecture = P.charger(code)['pack'].get('relecture') or {}
            self.assertNotEqual(relecture.get('etat') if isinstance(relecture, dict) else relecture, 'relu', code)


class GardeFou(unittest.TestCase):
    """Une méthode personnelle de l'avocat ne doit jamais être recopiée dans le registre public : la tâche FR/review renvoie à la compétence
    du cabinet (``skill_cabinet``) et chaque méthode générale reste courte."""

    def test_registre_sans_methode_longue_et_revue_par_la_competence_du_cabinet(self):
        registre = R.catalogue()
        for code, obj in registre.items():
            if not isinstance(obj, dict):
                continue
            for tache, t in (obj.get('tasks') or {}).items():
                self.assertLessEqual(len(t.get('skill') or ''), 2000, '%s/%s : méthode trop longue pour une fiche générale' % (code, tache))
        self.assertEqual(registre['FR']['tasks']['review'].get('skill_cabinet'), 'ax-fr-review')


class Distribution(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix='axh-cj2-'))
        self.addCleanup(shutil.rmtree, self.dossier, True)
        self.banc = _banc()
        self.archives = {}
        for code in ('FR', 'DE'):
            a = _archive_du_pack(code)
            nom = 'axiorhub-%s-v%d.zip' % (code, P.charger(code)['version'])
            (self.dossier / nom).write_bytes(a)
            self.archives[code] = (nom, a)
        self.ecrire_catalogue()
        # registre de l'essai : celui du logiciel, avec les empreintes des archives fabriquées ici
        vrai = R.catalogue()
        self.registre = {c: dict(vrai[c], archive=_sha(a)) for c, (_, a) in self.archives.items()}
        p = patch.object(R, 'catalogue', return_value=self.registre)
        p.start()
        self.addCleanup(p.stop)

    def ecrire_catalogue(self, revision=2026121401, extra=()):
        packs = [{'code': c, 'version': P.charger(c)['version'], 'fichier': nom, 'empreinte': _sha(a)} for c, (nom, a) in self.archives.items()] + list(extra)
        corps = json.dumps({'format': 'axiorhub-packs-1', 'revision': revision, 'packs': packs}, ensure_ascii=False).encode('utf-8')
        (self.dossier / 'packs-catalogue.json').write_bytes(corps)
        return corps

    def lancer(self, signataires=None):
        r = self.banc.Rapport()
        self.banc.verifier_distribution(self.dossier, r, signataires)
        return r

    def test_dossier_conforme(self):
        r = self.lancer()
        self.assertEqual(r.ecarts, 0, r.lignes)
        self.assertTrue(any('axiorhub-FR-v2.zip : v2' in l and 'non signé' in l for l in r.lignes))

    def test_archive_alteree_ou_hors_catalogue_ou_version_differente(self):
        nom, a = self.archives['DE']
        (self.dossier / nom).write_bytes(a + b'altere')
        (self.dossier / 'axiorhub-XX-v1.zip').write_bytes(b'PK')
        r = self.lancer()
        self.assertTrue(any('empreinte différente de celle du catalogue' in l for l in r.lignes), r.lignes)
        self.assertTrue(any('archive hors catalogue' in l for l in r.lignes), r.lignes)
        (self.dossier / nom).write_bytes(a)
        (self.dossier / 'axiorhub-XX-v1.zip').unlink()
        self.registre['FR'] = dict(self.registre['FR'], version=3)
        r = self.lancer()
        self.assertTrue(any('registre de routage' in l for l in r.lignes), r.lignes)

    def test_catalogue_mal_forme_ou_absent(self):
        (self.dossier / 'packs-catalogue.json').write_text('{"format": "autre"}', encoding='utf-8')
        self.assertEqual(self.lancer().ecarts, 1)
        (self.dossier / 'packs-catalogue.json').unlink()
        self.assertEqual(self.lancer().ecarts, 1)

    def test_confidentialite_des_archives(self):
        def ajouter(fichiers):
            nom = sorted(n for n in fichiers if n.startswith('trames/'))[0]
            adresse = '@'.join(('jean.durand', 'cabinet-' + 'reel.fr'))   # assemblée à l'exécution : aucune adresse écrite dans le dépôt
            fichiers[nom] = fichiers[nom] + ('Contact : %s\n' % adresse).encode('utf-8')
            pack = json.loads(fichiers['pack.json'])
            pack['empreintes'][nom] = P.empreinte_piece(fichiers[nom])
            fichiers['pack.json'] = json.dumps(pack, ensure_ascii=False).encode('utf-8')
        a = _archive_du_pack('FR', ajouter)
        nom = self.archives['FR'][0]
        (self.dossier / nom).write_bytes(a)
        self.archives['FR'] = (nom, a)
        self.registre['FR'] = dict(self.registre['FR'], archive=_sha(a), manifest=P.empreinte_piece(zipfile.ZipFile(io.BytesIO(a)).read('pack.json')))
        self.ecrire_catalogue()
        r = self.lancer()
        self.assertTrue(any('confidentialité' in l for l in r.lignes), r.lignes)

    def test_signatures_verifiees_si_presentes(self):
        cle = CleEssai()
        cles = Path(tempfile.mkdtemp(prefix='axh-cj2-cles-'))
        self.addCleanup(shutil.rmtree, cles, True)
        sign = cle.signataires(cles)
        for nom, a in self.archives.values():
            (self.dossier / (nom + '.sig')).write_bytes(cle.signer(a))
        corps = (self.dossier / 'packs-catalogue.json').read_bytes()
        (self.dossier / 'packs-catalogue.json.sig').write_bytes(cle.signer(corps))
        r = self.lancer(sign)
        self.assertEqual(r.ecarts, 0, r.lignes)
        self.assertTrue(any('packs-catalogue.json : signature valide' in l for l in r.lignes))
        (self.dossier / 'packs-catalogue.json.sig').write_bytes(cle.signer(corps + b' '))
        r = self.lancer(sign)
        self.assertTrue(any('packs-catalogue.json : signature refusée' in l for l in r.lignes), r.lignes)

    def test_main_rend_1_en_cas_d_ecart(self):
        (self.dossier / 'packs-catalogue.json').unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.banc.main(['--distribution', str(self.dossier)]), 1)


class ScriptDeSignature(unittest.TestCase):
    def setUp(self):
        self.texte = (RACINE / 'scripts' / 'signer-packs.ps1').read_text(encoding='utf-8-sig')

    def test_controle_avant_signature_puis_verification_immediate(self):
        t = self.texte
        self.assertLess(t.index("banc-packs.py') --distribution"), t.index('ssh-keygen -Y sign'))
        self.assertIn("rien n'est signé", t)
        self.assertIn('-n axiorhub-release', t)
        self.assertIn('ssh-keygen -Y verify', t)
        self.assertIn("'packs-catalogue.json'", t)

    def test_rien_n_est_publie_par_le_script(self):
        for interdit in ('gh release', 'git push', 'Invoke-WebRequest', 'Invoke-RestMethod', 'curl '):
            self.assertNotIn(interdit, self.texte)
        self.assertIn('Publication seulement après accord', self.texte)


class Documentation(unittest.TestCase):
    def test_procedure_de_distribution_decrite(self):
        doc = (RACINE / 'docs' / 'PACKS-DE-DROIT.md').read_text(encoding='utf-8')
        for fragment in ('scripts\\signer-packs.ps1', 'banc-packs.py --distribution', 'packs-de-droit', 'relecture'):
            self.assertIn(fragment, doc)


if __name__ == '__main__':
    unittest.main()
