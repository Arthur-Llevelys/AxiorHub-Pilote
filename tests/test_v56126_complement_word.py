"""5.6.126 (lot WR, décision D1) : complément Word téléchargé depuis la publication GitHub et installé d'un clic, pour l'utilisateur seulement.

- Paquet publié déterministe, sans programme ; son modèle redonne exactement le manifeste d'``office5636`` pour l'adresse du cabinet.
- Installation : adresse HTTPS exigée ; paquet téléchargé depuis github.com seulement ; empreinte puis signature vérifiées (sinon rien
  n'est écrit ni déclaré) ; manifeste écrit dans le dossier d'AxiorHub et déclaré à Word pour l'utilisateur ; « Retirer » défait tout.
- Rôles : administrateur ou avocat. Version serveur (ni Windows ni Mac) : pas d'installation d'un clic.
Le registre de Windows, le réseau et la vérification de signature sont remplacés (aucun service contacté, aucun réglage réel modifié).
"""
import hashlib
import io
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

from agent import complement_word56126 as CW, office5636
from agent.common import Stop
from test_v56117_revue import Base as RevueBase, DURAND

BASE = 'https://poste-cabinet.exemple.ts.net'


class Paquet(unittest.TestCase):
    def test_modele_redonne_le_manifeste_d_office(self):
        for base in (BASE, BASE + '/axiorhub'):
            self.assertEqual(CW.remplir(CW.modele(), base), office5636.manifest({}, '', base))
        self.assertNotIn('invalid', CW.modele())

    def test_paquet_deterministe_sans_programme(self):
        a, b = CW.construire_paquet('5.6.126'), CW.construire_paquet('5.6.126')
        self.assertEqual(a, b)
        with zipfile.ZipFile(io.BytesIO(a)) as z:
            self.assertEqual(sorted(z.namelist()), [CW.NOTICE, CW.MODELE])

    def test_adresse_refusee(self):
        for base in ('http://127.0.0.1:8769', 'https://a"b', 'https://x/<y>', 'ftp://x'):
            with self.assertRaises(Stop) as ex:
                CW.remplir(CW.modele(), base)
            self.assertEqual(str(ex.exception), 'complement_https_requis')
        with self.assertRaises(Stop):
            CW.remplir('<OfficeApp/>', BASE)


class Installation(RevueBase):
    def setUp(self):
        super().setUp()
        self.registre = {}
        self.adresses = []
        self.signature_ok = True
        self.paquet = CW.construire_paquet('5.6.126')
        reg = {'ecrire': self.registre.__setitem__, 'effacer': lambda n: self.registre.pop(n, None), 'lire': lambda n: self.registre.get(n, '')}
        for p in (patch.dict(CW.REGISTRE, reg), patch.object(CW, 'plateforme', return_value='windows'),
                  patch('agent.office5636.base_office', side_effect=lambda *a, **k: self.base),
                  patch('agent.maj5661.installed_version', return_value='5.6.126'),
                  patch('agent.signature5661.verify_file', side_effect=self.verifier)):
            p.start()
            self.addCleanup(p.stop)
        self.base = BASE

    def verifier(self, chemin, sig, signers=None):
        from agent.signature5661 import SignatureError
        if not self.signature_ok:
            raise SignatureError('signature_invalide')

    def fetch(self, url, dest, empreinte=None):
        self.adresses.append(url)
        nom = url.rsplit('/', 1)[1]
        if nom.endswith('.sha256'):
            Path(dest).write_text('%s *%s\n' % (empreinte or hashlib.sha256(self.paquet).hexdigest(), nom[:-7]), encoding='utf-8')
        elif nom.endswith('.sig'):
            Path(dest).write_bytes(b'-----BEGIN SSH SIGNATURE-----\nfaux\n-----END SSH SIGNATURE-----\n')
        else:
            Path(dest).write_bytes(self.paquet)
        return dest

    def installer(self, role='avocat', fetch=None):
        return CW.installer(self.d, DURAND[0], role, {}, '', fetch or self.fetch)

    def test_installe_puis_retire(self):
        out = self.installer()
        self.assertTrue(out['ok'])
        self.assertTrue(all(u.startswith('https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.126/axiorhub-complement-word-5.6.126.zip')
                            for u in self.adresses))
        self.assertEqual(len(self.registre), 1)
        ident, chemin = next(iter(self.registre.items()))
        manifeste = Path(chemin).read_text(encoding='utf-8')
        self.assertEqual(manifeste, office5636.manifest({}, '', BASE))
        self.assertIn(ident, manifeste)
        self.assertTrue(str(chemin).startswith(str(Path(self.d.c['state_dir']))))   # dans le dossier d'AxiorHub, jamais ailleurs
        self.assertTrue(CW.etat(self.d)['installe'])
        html = CW.section_html(self.d, {}, '', 'avocat')
        self.assertIn('Retirer de Word', html)
        CW.retirer(self.d, DURAND[0], 'avocat')
        self.assertEqual(self.registre, {})
        self.assertFalse(Path(chemin).exists())
        self.assertFalse(CW.etat(self.d)['installe'])
        self.assertIn('Installer dans Word', CW.section_html(self.d, {}, '', 'avocat'))

    def test_signature_ou_empreinte_fausse_rien_n_est_ecrit(self):
        self.signature_ok = False
        with self.assertRaises(Stop):
            self.installer()
        self.signature_ok = True
        with self.assertRaises(Stop) as ex:
            self.installer(fetch=lambda u, d: self.fetch(u, d, empreinte='0' * 64))
        self.assertEqual(str(ex.exception), 'empreinte_differente')
        self.assertEqual(self.registre, {})
        self.assertFalse((Path(self.d.c['state_dir']) / 'complement-word' / CW.FICHIER).exists())

    def test_sans_https_refus_et_explication(self):
        self.base = 'http://127.0.0.1:8769'
        with self.assertRaises(Stop) as ex:
            self.installer()
        self.assertEqual(str(ex.exception), 'complement_https_requis')
        self.assertEqual(self.adresses, [])                                       # rien téléchargé
        self.assertIn('exige une adresse HTTPS', CW.section_html(self.d, {}, '', 'avocat'))

    def test_paquet_absent_de_la_publication(self):
        def absent(url, dest):
            raise OSError('404')
        with self.assertRaises(Stop) as ex:
            self.installer(fetch=absent)
        self.assertEqual(str(ex.exception), 'complement_non_publie')

    def test_roles_et_version_serveur(self):
        for role in ('assistant', 'collaborateur', ''):
            with self.assertRaises(Stop):
                self.installer(role)
            self.assertEqual(CW.section_html(self.d, {}, '', role), '')
        with patch.object(CW, 'plateforme', return_value=''):
            with self.assertRaises(Stop) as ex:
                self.installer()
            self.assertEqual(str(ex.exception), 'complement_poste_seulement')
            self.assertEqual(CW.section_html(self.d, {}, '', 'avocat'), '')

    def test_page_du_complement_montre_l_encart(self):
        html = office5636.page_html(self.d, '', {}, {}, 'avocat')
        self.assertIn('Installer d’un clic', html)
        self.assertLess(html.index('Installer d’un clic'), html.index('1. Télécharger le manifeste'))


if __name__ == '__main__':
    unittest.main()
