"""5.6.127 (lot RC) : rattacher plus sûrement chaque courriel à son dossier, dès l'ouverture.

Recette (faux serveur IMAP, données fictives example.test) : le numéro RG d'un dossier dans le texte désigne ce dossier, un numéro trop
court ne compte pas ; le lecteur propose le dossier avec sa raison et sa confiance, les dossiers possibles en cas de doute, « rattaché »
quand c'est déjà fait ; la confirmation d'un clic rattache par le registre (idempotente), relit les en-têtes au serveur et ne touche pas à la
messagerie ; routes et rôles.
"""
import unittest
from unittest.mock import patch

from agent import rattachement56127 as RC
from agent.common import Stop
from test_v56117_classement import Base, ADMIN, AVOCAT


class Rattachement(Base):
    def setUp(self):
        super().setUp()
        self.u['rg'] = str(self.s.ajouter('INBOX', __import__('test_v56117_classement')._brut(
            120, 'Ordonnance de mise en état', 'Greffe <greffe@example.test>', 'Affaire RG n° 26 / 01234, audience du 12 mars.'), {'\\Seen'}))
        from agent import modele5651
        modele5651.ensure_schema(self.desk)
        p = "INSERT INTO d51_procedures(id, matter, rg, origin, created, updated) VALUES (?, ?, ?, 'avocat', '2026-12-19', '2026-12-19')"
        self.desk.db.execute(p, ('p1', 'DOS-001', '26/01234'))
        self.desk.db.execute(p, ('p2', 'DOS-002', '12'))          # trop court : ignoré
        self.desk.db.commit()

    def mail(self, cle, corps=True):
        from agent import lecteur56106
        box = lecteur56106._boite(self.desk)
        try:
            return lecteur56106.lire(self.desk, ADMIN, box, {'uid': self.u[cle], 'dossier': '', 'uidvalidity': self.validite}, corps=corps)[0]
        finally:
            lecteur56106._fermer(box)

    def test_numero_rg_dans_le_texte(self):
        from agent import classement56117 as C
        visibles = C._dossiers_visibles(self.desk, ADMIN)
        trouves, raison = RC.regle_numeros(self.desk, self.mail('rg'), visibles)
        self.assertEqual(trouves, {'DOS-001'})
        self.assertIn('RG', raison)
        self.assertEqual(RC.regle_numeros(self.desk, self.mail('rien'), visibles)[0], set())   # « 12 » n'est pas un numéro utilisable

    def test_proposition_a_l_ouverture(self):
        p = RC.proposer(self.desk, ADMIN, self.mail('rg'))
        self.assertEqual((p['id'], p['confiance'], p['rattache']), ('DOS-001', 'sure', False))
        self.assertIn('numéro', p['motif'])
        p = RC.proposer(self.desk, ADMIN, self.mail('ambigu'))
        self.assertEqual(p['confiance'], 'probable')                         # deux dossiers possibles : jamais « sûr »
        self.assertEqual([c['id'] for c in p['candidats']], ['DOS-002', 'DOS-003'])
        self.assertIsNone(RC.proposer(self.desk, ADMIN, self.mail('rien')))

    def test_confirmation_d_un_clic(self):
        avant = len(self.ecritures())
        data = {'uid': self.u['rg'], 'dossier': '', 'uidvalidity': self.validite, 'matter': 'DOS-001', 'cle': 'rc127-essai-0001'}
        with patch('agent.dossiers5697.rattacher_message', side_effect=lambda desk, acteur, m, message, cle, version=None, motif='', options=None:
                   {'dossier': m, 'message_ref': 'r', 'etat': 'classe', 'message': 'Classé', 'url': '/dossier?id=' + m,
                    'vu': message}) as rat:
            recu = RC.confirmer(self.desk, AVOCAT, data)
        self.assertEqual(recu['dossier'], 'DOS-001')
        message = rat.call_args[0][3]
        self.assertEqual(message['uid'], self.u['rg'])
        self.assertTrue(message['message_id'])                               # relu au serveur, pas fourni par la page
        self.assertEqual(len(self.ecritures()), avant)                       # aucune action dans la messagerie
        with self.assertRaises(Stop):
            RC.confirmer(self.desk, AVOCAT, dict(data, cle='x'))
        with self.assertRaises(Stop):
            RC.confirmer(self.desk, ('externe', 'collaborateur_externe'), data)

    def test_routes(self):
        self.assertTrue(RC.allowed('assistant', 'POST', 'm56127/rattachement/confirmer'))
        self.assertFalse(RC.allowed('avocat', 'GET', 'm56127/rattachement/confirmer'))
        self.assertFalse(RC.allowed('collaborateur_externe', 'POST', 'm56127/rattachement/confirmer'))


if __name__ == '__main__':
    unittest.main()
