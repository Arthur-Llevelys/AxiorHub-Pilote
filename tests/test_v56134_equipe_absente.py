"""5.6.134 (lot EQ) : IA arrêtée ou carte graphique pleine — le travail attend, reprend seul, ou change d'IA si l'avocat le veut. IA simulée."""
import json
import unittest
from unittest.mock import patch

from agent import equipe134 as Q
from agent.common import Stop
import test_v56134_equipe as base
from test_v56134_equipe import IA, MID


class Absente(base.Socle):
    confier, fil, tache, faire, parts = (getattr(base.Travailler, n) for n in ('confier', 'fil', 'tache', 'faire', 'parts'))

    def refuse(self, code, geste, *args):
        with self.assertRaises(Stop) as refus:
            geste(*args)
        self.assertEqual(code, str(refus.exception))

    def vu(self):
        return Q.suivi(self.d, 'cabinet', MID)[0]

    def file(self):
        """La vraie file : un tour, sans attendre l'échéance."""
        self.d.db.execute("UPDATE jobs SET not_before=NULL WHERE kind='equipe134'")
        self.d.db.execute("DELETE FROM jobs WHERE kind<>'equipe134' AND status='pending'")
        self.d.db.commit()
        with patch('agent.model.Model', IA), patch('agent.dav.DAV'), patch('agent.ordalie56113.ranger_fichier', lambda *a, **k: {'chemin': '/Dossiers/DEMO/x.docx'}):
            return self.d.work_once()

    def test_moteur_arrete_ou_carte_pleine_puis_revenu(self):
        for code in ('moteur_ollama_injoignable', 'http_500'):
            with self.subTest(code):
                IA.appels, IA.gestes = [], {}
                self.composer('lecteur', 'redacteur', nom='E ' + code[-3:])
                self.d.db.execute('DELETE FROM equipes134_travaux')
                self.d.db.execute("DELETE FROM jobs WHERE kind='equipe134'")
                IA.gestes['redaction'] = Stop(code)
                fil = self.confier()
                self.assertFalse(self.file())
                ligne = self.d.db.execute("SELECT status,attempts,blocked_by,not_before FROM jobs WHERE kind='equipe134'").fetchone()
                self.assertEqual(('pending', 0, 'equipe134_attente_ia'), tuple(ligne)[:3])
                self.assertTrue(ligne['not_before'])
                self.assertEqual(('ia_absente', 'Rédacteur', 1, False), tuple(self.vu()[k] for k in ('etat', 'bloque', 'finis', 'remplacable')))
                self.assertEqual(1, len(self.fil(fil)), 'aucun échec annoncé pour une attente')
                IA.appels, IA.gestes = [], {}
                self.file()
                self.assertEqual('fait', self.d.db.execute('SELECT etat FROM equipes134_travaux').fetchone()[0])
                self.assertFalse(any(s == 'lecteur' for s, *_ in IA.appels), 'le Lecteur n’a pas recommencé')

    def test_attente_bornee_travail_garde(self):
        self.composer('lecteur', 'redacteur')
        IA.gestes['redaction'] = Stop('moteur_ollama_injoignable')
        fil = self.confier()
        with patch.object(Q, 'MAX_ATTENTES', 2):
            for _ in range(3):
                self.file()
            self.assertEqual(('interrompu', 1), (self.vu()['etat'], self.vu()['finis']))
            self.assertIn('Le travail déjà fait est gardé', self.fil(fil)[-1])
        IA.gestes = {}
        Q.reprendre(self.d, 'cabinet', self.vu()['id'])
        self.file()
        self.assertEqual([], Q.suivi(self.d, 'cabinet', MID))

    def test_un_autre_agent_absent_n_arrete_pas_tout(self):
        self.composer('lecteur', 'redacteur')
        IA.gestes['lecteur'] = Stop('http_503')
        self.confier()
        with patch.object(Q, 'MAX_ATTENTES', 1):
            self.file()
            self.assertEqual('ia_absente', self.vu()['etat'])
            self.file()
        self.assertEqual([('lecteur', 'echec'), ('redacteur', 'fait')], [(p['role'], p['etat']) for p in self.parts()])

    def test_remplacement_seulement_par_un_geste(self):
        self.composer('lecteur', 'redacteur')
        IA.gestes['redaction'] = Stop('moteur_ollama_injoignable')
        self.confier()
        ident = self.vu()['id']
        self.refuse('equipe134_remplacement', Q.remplacer, self.d, 'cabinet', ident)      # l'agent suivant utilise déjà l'IA du cabinet
        eq = json.loads(self.d.db.execute('SELECT equipe FROM equipes134_travaux').fetchone()[0])
        eq['agents'][1]['ia'] = {'connexion': 'ollama', 'modele': 'autre:7b'}
        self.d.db.execute('UPDATE equipes134_travaux SET equipe=?', (json.dumps(eq),))
        self.d.db.commit()
        with patch.object(Q, '_config', lambda desk, a, matter, role: {'model': a['ia']['modele'], 'provider_type': 'ollama'}):
            self.file()
        self.assertEqual(('ia_absente', True), (self.vu()['etat'], self.vu()['remplacable']))
        self.refuse('equipe134_travail_absent', Q.remplacer, self.d, 'autre', ident)
        IA.gestes, IA.appels = {}, []
        Q.remplacer(self.d, 'cabinet', ident)
        self.file()
        self.assertEqual('fait', self.d.db.execute('SELECT etat FROM equipes134_travaux').fetchone()[0])
        self.assertNotIn('autre:7b', [m for _, m, _, _ in IA.appels])


del base.Travailler, base.Composer, base.Ecran, base.Phrase      # leurs essais ont leur module


if __name__ == '__main__':
    unittest.main()
