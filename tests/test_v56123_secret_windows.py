"""5.6.123 (cahier, « Limite de sécurité à lever sous Windows ») : le secret PISTE est écrit dans un fichier réservé au compte d'AxiorHub.

Windows : la liste de contrôle d'accès RÉELLE est relue (les bits POSIX rendus par stat n'y disent rien) : protégée (sans héritage),
propriétaire, système et administrateurs seulement, aucun groupe large ; dossier protégé lui aussi ; renouvellement du secret sans fichier
temporaire laissé ; fichier ouvert à « Tout le monde » refusé à la lecture ; rien n'est écrit si la protection ne peut être posée.
Linux : droits POSIX 0o600 (fichier) et 0o700 (dossier), lus par os.stat.
Limite : l'ouverture par un AUTRE compte Windows standard n'est pas essayée ici (pas de second compte sur la machine d'essai) ; elle est
déduite de la liste relue, qui n'autorise aucun autre compte. Secrets fictifs.
"""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agent import diagnostic5634 as D, portable, sources470 as S
from agent.common import Stop, read_secret


class Bureau:
    def __init__(self, dossier):
        self.c, self.reglages, self.journal = {'state_dir': dossier}, {}, []

    def setting(self, cle, valeur):
        self.reglages[cle] = valeur

    def audit(self, action, data):
        self.journal.append((action, data))


class Base(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dossier, True)
        self.desk = Bureau(self.dossier)
        self.chemin = Path(self.dossier) / 'secrets' / 'piste_client_secret'

    def enregistrer(self, secret):
        return S.save_settings(self.desk, True, 'identifiant-fictif-01', secret)


@unittest.skipUnless(portable.WINDOWS, 'liste de contrôle d’accès Windows')
class Windows(Base):
    def test_fichier_et_dossier_reserves_au_compte(self):
        self.enregistrer('secret-fictif-numero-1')
        self.assertEqual(read_secret(self.chemin), 'secret-fictif-numero-1')
        for chemin in (self.chemin, self.chemin.parent):
            sddl = D.windows_sddl(chemin)
            self.assertIn('D:P', sddl, chemin)                       # protégée : rien d'hérité du dossier parent
            self.assertEqual(D.broad_access(sddl), [], chemin)
            acl = D.parse_sddl(sddl)
            self.assertLessEqual(set(acl['allowed']), D.TRUSTED_SIDS | {D.windows_user_sid()}, chemin)
        self.assertEqual(D.file_permission(self.chemin, True, 'windows')['status'], 'verified')

    def test_renouvellement(self):
        self.enregistrer('secret-fictif-numero-1')
        self.enregistrer('secret-fictif-numero-2')
        self.assertEqual(read_secret(self.chemin), 'secret-fictif-numero-2')
        self.assertEqual(D.file_permission(self.chemin, True, 'windows')['status'], 'verified')
        self.assertEqual([p.name for p in self.chemin.parent.iterdir()], ['piste_client_secret'])   # aucun fichier temporaire laissé

    def test_secret_ouvert_a_tous_refuse(self):
        self.enregistrer('secret-fictif-numero-1')
        subprocess.run(['icacls', str(self.chemin), '/grant', '*S-1-1-0:R'], check=True, capture_output=True)
        self.assertIn('Tout le monde', D.broad_access(D.windows_sddl(self.chemin)))
        with self.assertRaisesRegex(Stop, 'secret_absent_ou_permissions_trop_larges'):
            read_secret(self.chemin)
        self.enregistrer('secret-fictif-numero-3')   # le renouvellement rétablit la protection
        self.assertEqual(read_secret(self.chemin), 'secret-fictif-numero-3')


class SansProtection(Base):
    def test_rien_n_est_ecrit(self):
        self.enregistrer('secret-fictif-numero-1')
        with patch.object(portable, 'proteger', return_value=False):
            with self.assertRaisesRegex(Stop, 'secret_non_protege'):
                self.enregistrer('secret-fictif-numero-2')
        self.assertEqual(self.chemin.read_text(encoding='utf-8').strip(), 'secret-fictif-numero-1')
        self.assertEqual([p.name for p in self.chemin.parent.iterdir()], ['piste_client_secret'])
        from agent import web, web440
        self.assertIn('réserver son fichier à votre compte', web.REASONS['secret_non_protege'])
        self.assertIn("'secret_non_protege':", Path(web440.__file__).read_text(encoding='utf-8'))


@unittest.skipIf(portable.WINDOWS, 'droits POSIX')
class Posix(Base):
    def test_droits(self):
        self.enregistrer('secret-fictif-numero-1')
        self.assertEqual(stat.S_IMODE(os.stat(self.chemin).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.chemin.parent).st_mode), 0o700)
        self.assertEqual(read_secret(self.chemin), 'secret-fictif-numero-1')


if __name__ == '__main__':
    unittest.main()
