"""5.6.127 (lot MC, point 4) : message d'absence envoyé par AxiorHub quand le serveur n'a pas Sieve.

Recette (données fictives, envoi simulé, aucun réseau) : une réponse au client pendant la période, une seule par correspondant sur la
période, jamais hors période, jamais aux listes, aux réponses automatiques, aux robots, aux adresses du cabinet, sans adresse de retour, ni
en copie cachée ; « contacts connus seulement » respecté ; la réponse porte Auto-Submitted: auto-replied et In-Reply-To ; un échec d'envoi
est noté sans nouvelle tentative ; rien quand l'absence est confiée au serveur ou retirée.
"""
from datetime import date, timedelta
from email.message import EmailMessage
import unittest

from dates_relatives import jour

from agent import absence_locale56127 as L
from agent import sieve56127 as V
from agent.desk import Desk
import test_agent as fx

AV = ('maitre', 'avocat')


def recu(de='Client Fictif <client@example.test>', a='cabinet@example.test', **entetes):
    m = EmailMessage()
    m['From'], m['To'], m['Subject'], m['Message-ID'] = de, a, 'Question', '<q1@example.test>'
    for k, v in entetes.items():
        m[k.replace('_', '-')] = v
    m.set_content('Bonjour')
    return m


class AbsenceLocale(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.d.c['mail'].update(from_address='cabinet@example.test')
        self.envoyes = []
        self.jour = jour(0)

    def programmer(self, **kw):
        data = {'debut': self.jour.isoformat(), 'fin': (self.jour + timedelta(days=5)).isoformat(), 'objet': 'Absence',
                'texte': 'Le cabinet est fermé.', 'jours': 7}
        data.update(kw)
        return V.programmer_absence_locale(self.d, AV, data)

    def passe(self, msg, jour=None):
        return L.apres_reception(self.d.c, msg, envoyer=lambda m, dest: self.envoyes.append((m, dest)), aujourdhui=jour or self.jour)

    def test_une_reponse_par_correspondant(self):
        self.assertEqual(self.passe(recu()), 'aucune_absence')
        self.assertIn('tant qu’il tourne', self.programmer()['message'])
        self.assertEqual(self.passe(recu()), 'envoye')
        m, dest = self.envoyes[0]
        self.assertEqual(dest, 'client@example.test')
        self.assertEqual((m['Auto-Submitted'], m['In-Reply-To'], m['Subject']), ('auto-replied', '<q1@example.test>', 'Absence'))
        self.assertEqual(self.passe(recu()), 'deja_repondu')
        self.assertEqual(self.passe(recu(), self.jour + timedelta(days=10)), 'hors_periode')
        self.assertEqual(len(self.envoyes), 1)

    def test_garde_fous(self):
        self.programmer()
        cas = {'liste_de_diffusion': [recu(List_Id='<l.example.test>'), recu(Precedence='bulk'), recu(List_Unsubscribe='<mailto:x@example.test>')],
               'reponse_automatique': [recu(Auto_Submitted='auto-replied'), recu(X_Autoreply='yes')],
               'adresse_de_robot': [recu(de='noreply@example.test'), recu(de='MAILER-DAEMON@example.test')],
               'adresse_du_cabinet': [recu(de='cabinet@example.test')],
               'sans_adresse_de_retour': [recu(Return_Path='<>')],
               'pas_destinataire_direct': [recu(a='liste@example.test')]}
        for motif, messages in cas.items():
            for msg in messages:
                self.assertEqual(self.passe(msg), motif, msg.items())
        self.assertEqual(self.envoyes, [])
        self.assertEqual(self.passe(recu(Date='Mon, 01 Jan 2024 10:00:00 +0100')), 'anterieur_a_l_absence')   # ancien courriel retraité

    def test_contacts_connus(self):
        from unittest.mock import patch
        with patch.object(V, 'contacts_connus', lambda d: ['client@example.test']):
            self.programmer(contacts_seuls='on')
        self.assertEqual(self.passe(recu(de='inconnu@example.test')), 'contact_inconnu')
        self.assertEqual(self.passe(recu()), 'envoye')

    def test_echec_note_et_retrait(self):
        self.programmer()

        def panne(m, dest):
            raise OSError('serveur fictif indisponible')
        self.assertEqual(L.apres_reception(self.d.c, recu(), envoyer=panne, aujourdhui=self.jour), 'echec')
        self.assertEqual(self.d.db.execute('SELECT issue FROM absence56127_envois').fetchone()[0], 'echec')
        V.retirer_absence_locale(self.d, AV)
        self.assertEqual(self.passe(recu()), 'aucune_absence')


if __name__ == '__main__':
    unittest.main()
