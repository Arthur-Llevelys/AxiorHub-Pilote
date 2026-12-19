"""5.6.126 (lot RV) : préparation des rendez-vous client — compléments de la fiche existante, sans IA ni invention.

Recette : rendez-vous fictif dont le titre cite le client du dossier ; questions tirées d'une contradiction et d'une lacune, pièce à
demander tirée d'une lacune sur un justificatif, facture impayée et temps non facturé ; carte « Demain » limitée aux dossiers lisibles.
"""
from datetime import date
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent import rendezvous56126 as RV


class RendezVous(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        db.executescript("CREATE TABLE contacts5636(id TEXT, name TEXT, first_name TEXT, company TEXT, email TEXT);"
                         "CREATE TABLE contact_links5636(contact TEXT, matter TEXT, role TEXT);"
                         "INSERT INTO contacts5636 VALUES('k1','Durandel','Lise','Société Fictive Alpha','lise@exemple.test');"
                         "INSERT INTO contact_links5636 VALUES('k1','D1','client');")
        self.d = SimpleNamespace(db=db)

    def test_rendez_vous_client(self):
        self.assertTrue(RV.est_client(self.d, 'D1', {'title': 'Point avec Durandel', 'description': ''})[0])
        self.assertTrue(RV.est_client(self.d, 'D1', {'title': 'RDV client', 'description': ''})[0])
        self.assertFalse(RV.est_client(self.d, 'D1', {'title': 'Audience de mise en état', 'description': ''})[0])

    def test_complements(self):
        contradiction = [{'nouvelle': {'statement': 'Le contrat a été signé le 3 mars'}, 'connue': {'statement': 'Le contrat a été signé le 5 mars'},
                          'sources': ['Courriel du client', 'Contrat']}]
        lacunes = [{'kind': 'information', 'expected': 'Date de la mise en demeure', 'reason': 'non retrouvée dans les pièces'},
                   {'kind': 'information', 'expected': 'Copie du contrat signé', 'reason': 'pièce absente'},
                   {'kind': 'connecteur', 'expected': 'Échec technique', 'reason': ''}]
        resume = {'unpaid': {'invoices': [{'number': 'F-0001', 'balance': 1200.0, 'currency': 'EUR', 'due_date': '2026-11-30'}]}, 'to_bill_cents': 45000}
        content = {'sections': {'faits_a_valider': 2}}
        with patch('agent.assertions5689.contradictions', return_value=contradiction), patch('agent.memoire5651.gaps', return_value=lacunes), \
                patch('agent.time500.summary', return_value=resume):
            RV.completer(self.d, content, 'D1', {'title': 'Rendez-vous client Durandel'})
        s = content['sections']
        self.assertTrue(content['client']['oui'])
        self.assertIn('3 mars', s['questions_a_poser'][0]['texte'])
        self.assertIn('Date de la mise en demeure', [q['texte'] for q in s['questions_a_poser']])
        self.assertIn('Faire confirmer 2 fait(s) proposé(s) du dossier.', [q['texte'] for q in s['questions_a_poser']])
        self.assertEqual([p['texte'] for p in s['pieces_a_demander']], ['Copie du contrat signé'])
        self.assertNotIn('Échec technique', str(s))
        self.assertIn('F-0001', s['honoraires_en_attente'][0])
        self.assertIn('450.00', s['honoraires_en_attente'][1])
        self.assertIn('Questions à poser', RV.html(content))
        self.assertIn('## Pièces à demander', '\n'.join(RV.lignes_markdown(content)))

    def test_carte_demain(self):
        evs = [{'id': 'e1', 'title': 'RDV client', 'starts': '2026-12-19T10:00', 'matter': 'D1', 'matter_label': 'Dossier 1'},
               {'id': 'e2', 'title': 'Autre', 'starts': '2026-12-19T15:00', 'matter': 'D2', 'matter_label': 'Dossier réservé'},
               {'id': 'e3', 'title': 'Dans deux jours', 'starts': '2026-12-20T09:00', 'matter': 'D1', 'matter_label': 'Dossier 1'}]
        with patch('agent.meeting500.upcoming', return_value=evs), patch('agent.acces5697.peut_lire_dossier', side_effect=lambda _d, _a, m: m != 'D2'):
            html = RV.carte_veille(self.d, '/p', 'avocat1', 'avocat', today=date(2026, 12, 18))
        self.assertIn('RDV client', html)
        self.assertNotIn('Dossier réservé', html)
        self.assertNotIn('Dans deux jours', html)
        self.assertIn('/p/rendez-vous?event=e1#fiche', html)


if __name__ == '__main__':
    unittest.main()
