"""5.6.127 (lot MC, points 2 et 4) : Sieve et message d'absence.

Recette sur un faux serveur ManageSieve local (TLS, certificat d'essai, identifiants fictifs) : connexion chiffrée obligatoire (serveur sans
STARTTLS refusé avant tout mot de passe), identifiants refusés ; règles simples (ranger, marquer, rediriger avec confirmation) ; le script
actif existant est conservé et le bloc AxiorHub inséré entre ses repères, remplacé et non dupliqué ; script refusé par le serveur : rien
n'est écrit ; copie du script précédent gardée et remise ; absence avec période, garde-fous RFC 3834, contacts connus, date de fin reliée au
mode vacances, retrait automatique après la date de fin ; serveur sans « vacation » : refus clair ; mode texte réservé à l'administrateur.
"""
from datetime import date, timedelta
import socket
import unittest

from dates_relatives import jour
from unittest.mock import patch

from agent import sieve56127 as V
from agent.common import Stop
from agent.desk import Desk
from faux_sieve56127 import FauxSieve
import test_agent as fx

AV, ADMIN = ('maitre', 'avocat'), ('admin', 'administrateur')
EXISTANT = 'require ["fileinto"];\r\nif header :contains "subject" "facture" {\r\n  fileinto "Comptabilité";\r\n}\r\n'


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)

    def serveur(self, **kw):
        s = FauxSieve(**kw)
        self.addCleanup(s.fermer)
        return s

    def client(self, s, mdp='mdp-fictif'):
        c = V.Client('127.0.0.1', s.port, contexte_tls=s.contexte_client()).connecter('cabinet', mdp)
        self.addCleanup(c.fermer)
        return c


class Protocole(Base):
    def test_tls_obligatoire_et_identifiants(self):
        s = self.serveur(tls=False)
        with self.assertRaises(Stop) as ex:
            V.Client('127.0.0.1', s.port).connecter('cabinet', 'mdp-fictif')
        self.assertEqual(str(ex.exception), 'sieve_tls_absent')
        self.assertNotIn('AUTHENTICATE', s.journal)                    # le mot de passe n'est jamais parti
        s2 = self.serveur()
        with self.assertRaises(Stop) as ex:
            self.client(s2, 'faux')
        self.assertEqual(str(ex.exception), 'sieve_identifiants_refuses')
        c = self.client(s2)
        self.assertIn('vacation', c.extensions())
        self.assertEqual(c.lister(), [])

    def test_serveur_absent(self):
        libre = socket.socket()
        libre.bind(('127.0.0.1', 0))
        port = libre.getsockname()[1]
        libre.close()
        with self.assertRaises(Stop) as ex:
            V.Client('127.0.0.1', port, delai=2)
        self.assertEqual(str(ex.exception), 'sieve_absent')


class Regles(Base):
    def test_bloc_insere_sans_toucher_au_reste(self):
        s = self.serveur(scripts={'perso': EXISTANT}, actif='perso')
        regles = [{'champ': 'expediteur', 'contient': 'greffe', 'action': 'ranger', 'cible': 'Juridictions'},
                  {'champ': 'objet', 'contient': 'urgent', 'action': 'marquer'}]
        V.appliquer(self.d, AV, regles=regles, client=self.client(s))
        script = s.scripts['perso']
        self.assertIn('fileinto "Comptabilité"', script)                # règles existantes conservées
        self.assertIn(V.DEBUT, script)
        self.assertIn('"imap4flags"', script.split('\r\n')[0])
        self.assertEqual(sum(1 for l in script.split('\r\n') if l.startswith('require')), 1)
        V.appliquer(self.d, AV, regles=regles[:1], client=self.client(s))   # remplacé, jamais dupliqué
        script = s.scripts['perso']
        self.assertEqual(script.count(V.DEBUT), 1)
        self.assertNotIn('Flagged', script)
        self.assertEqual(s.actif, 'perso')
        copies = self.d.db.execute('SELECT nom, contenu FROM sieve56127_copies ORDER BY id').fetchall()
        self.assertEqual(copies[0][1], EXISTANT)                        # copie du script d'origine
        V.restaurer(self.d, ADMIN, self.d.db.execute('SELECT MIN(id) FROM sieve56127_copies').fetchone()[0], client=self.client(s))
        self.assertEqual(s.scripts['perso'], EXISTANT)
        with self.assertRaises(Stop):
            V.restaurer(self.d, AV, 1, client=self.client(s))

    def test_sans_script_actif_axiorhub_cree_et_active(self):
        s = self.serveur()
        V.appliquer(self.d, AV, regles=[{'champ': 'objet', 'contient': 'RPVA', 'action': 'ranger', 'cible': 'RPVA'}], client=self.client(s))
        self.assertEqual(s.actif, 'axiorhub')
        self.assertIn('fileinto "RPVA"', s.scripts['axiorhub'])

    def test_redirection_et_regles_invalides(self):
        with self.assertRaises(Stop) as ex:
            V.regle_sieve({'champ': 'expediteur', 'contient': 'x', 'action': 'rediriger', 'cible': 'ailleurs@example.test'})
        self.assertEqual(str(ex.exception), 'redirection_non_confirmee')
        _r, texte = V.regle_sieve({'champ': 'expediteur', 'contient': 'x', 'action': 'rediriger', 'cible': 'ailleurs@example.test', 'confirme': 'on'})
        self.assertIn('keep;', texte)                                    # une copie reste au cabinet
        for mauvaise in ({'champ': 'corps', 'contient': 'x', 'action': 'ranger', 'cible': 'A'}, {'champ': 'objet', 'contient': '', 'action': 'marquer'},
                         {'champ': 'objet', 'contient': 'x', 'action': 'ranger'}, {'champ': 'objet', 'contient': 'x', 'action': 'rediriger', 'cible': 'pas-une-adresse', 'confirme': 1}):
            with self.assertRaises(Stop):
                V.regle_sieve(mauvaise)
        self.assertIn('\\"', V._chaine('dit "oui"'))

    def test_script_refuse_rien_n_est_ecrit(self):
        s = self.serveur(extensions='fileinto vacation', scripts={'perso': EXISTANT}, actif='perso')
        with self.assertRaises(Stop) as ex:
            V.appliquer(self.d, AV, regles=[{'champ': 'objet', 'contient': 'x', 'action': 'marquer'}], client=self.client(s))   # imap4flags inconnu
        self.assertEqual(str(ex.exception), 'sieve_extension_absente:imap4flags')   # 5.6.129 : refusé avant tout envoi (extension non annoncée)
        self.assertEqual(s.scripts['perso'], EXISTANT)
        self.assertNotIn('PUTSCRIPT', s.journal)

    def test_mode_texte(self):
        s = self.serveur(scripts={'perso': EXISTANT}, actif='perso')
        with self.assertRaises(Stop):
            V.ecrire_texte(self.d, AV, 'perso', 'keep;', client=self.client(s))
        with self.assertRaises(Stop):
            V.ecrire_texte(self.d, ADMIN, 'perso', 'ERREUR_DE_SYNTAXE', client=self.client(s))
        self.assertEqual(s.scripts['perso'], EXISTANT)
        V.ecrire_texte(self.d, ADMIN, 'perso', 'keep;\r\n', client=self.client(s))
        self.assertEqual(s.scripts['perso'], 'keep;\r\n')


class Absence(Base):
    def donnees(self, **kw):
        d = {'debut': jour(0).isoformat(), 'fin': (jour(0) + timedelta(days=10)).isoformat(), 'objet': 'Absence du cabinet',
             'texte': 'Le cabinet est fermé.\nRéponse à votre retour.\n.ligne qui commence par un point', 'jours': 7}
        d.update(kw)
        return d

    def test_absence_sur_le_serveur(self):
        s = self.serveur(scripts={'perso': EXISTANT}, actif='perso')
        with patch('agent.settings568.save') as vacances:
            recu = V.programmer_absence(self.d, AV, self.donnees(), client=self.client(s))
        self.assertIn('en place', recu['message'])
        script = s.scripts['perso']
        for attendu in ('vacation :days 7', 'currentdate :value "ge" "date"', 'not exists "list-id"', '"precedence"', '"auto-submitted"',
                        'noreply*', 'text:', '..ligne qui commence', 'fileinto "Comptabilité"'):
            self.assertIn(attendu, script, attendu)
        vacances.assert_called_once()
        self.assertEqual(vacances.call_args[0][1], {'vacation_until': self.donnees()['fin']})
        V.retirer_absence(self.d, AV, client=self.client(s))
        self.assertNotIn('vacation', s.scripts['perso'].split(V.DEBUT)[-1] if V.DEBUT in s.scripts['perso'] else s.scripts['perso'])
        self.assertIn('fileinto "Comptabilité"', s.scripts['perso'])

    def test_contacts_seuls_et_validation(self):
        s = self.serveur()
        with patch.object(V, 'contacts_connus', lambda d: ['client@example.test']), patch('agent.settings568.save'):
            V.programmer_absence(self.d, AV, self.donnees(contacts_seuls='on'), client=self.client(s))
        self.assertIn('address :is "from" ["client@example.test"]', s.scripts['axiorhub'])
        for mauvais in ({'fin': (jour(0) - timedelta(days=1)).isoformat()}, {'objet': ''}, {'texte': ' '}, {'debut': 'demain'}):
            with self.assertRaises(Stop):
                V.valider_absence(self.donnees(**mauvais))

    def test_serveur_sans_vacation(self):
        s = self.serveur(extensions='fileinto')
        with self.assertRaises(Stop) as ex, patch('agent.settings568.save'):
            V.programmer_absence(self.d, AV, self.donnees(), client=self.client(s))
        self.assertEqual(str(ex.exception), 'sieve_vacation_absente')

    def test_fin_automatique(self):
        s = self.serveur()
        with patch('agent.settings568.save'):
            V.programmer_absence(self.d, AV, self.donnees(), client=self.client(s))
        fin = jour(0) + timedelta(days=10)
        self.assertFalse(V.fin_automatique(self.d, fin))
        with patch.object(V, 'ouvrir', lambda desk: self.client(s)):
            self.assertTrue(V.fin_automatique(self.d, fin + timedelta(days=1)))
        self.assertNotIn('vacation', s.scripts['axiorhub'])
        self.assertIsNone(V._absence_courante(self.d))

    def test_section(self):
        self.assertIn('Message d’absence', V.section_html(self.d, '', 'avocat'))
        self.assertNotIn('Mode texte', V.section_html(self.d, '', 'avocat'))
        self.assertIn('Mode texte', V.section_html(self.d, '', 'administrateur'))
        self.assertEqual(V.section_html(self.d, '', 'assistant'), '')


if __name__ == '__main__':
    unittest.main()
