"""5.6.134 (J134, § 6) : banc de 120 cas — corpus indépendant protégé, note sur 100, erreur grave éliminatoire."""
import json
import tempfile
import unittest
from pathlib import Path

from agent import banc134 as B


def cas(ident='R134-CT-01', matiere='contrats', **plus):
    notes = ['droit', 'faits', 'sources', 'instructions', 'raisonnement', 'completude', 'redaction']
    return {'id': ident, 'matiere': matiere, 'genre': 'question', 'titre': 'Cas fictif', 'consigne': 'Dis-moi si la clause de prix tient encore après l’avenant.',
            'pieces': [{'id': 'P%d' % i, 'titre': 'Pièce', 'texte': 'Texte fictif de la pièce. ' * 5} for i in (1, 2)],
            'criteres': [{'id': 'C%d' % i, 'note': n, 'reussi_si': 'oui'} for i, n in enumerate(notes, 1)],
            'graves': ['Donne le mauvais prix.'], 'pieges': [{'nature': 'avenant'}], 'corrige': 'x', **plus}


class Banc(unittest.TestCase):
    def ecrire(self, moitie, liste):
        d = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (d / B.FICHIERS[moitie][0]).write_text(json.dumps(liste, ensure_ascii=False), encoding='utf-8')
        return d

    def test_corpus_independant_refuse_hors_mesure_finale(self):
        d = self.ecrire('independant', [cas('I134-CT-01')])
        with self.assertRaises(B.CasIndependant):
            B.charger('independant', racine=d)
        self.assertEqual(len(B.charger('independant', mesure_finale=True, racine=d)), 1)

    def test_cas_mal_ecrits(self):
        self.assertEqual(B.defauts(cas(), 'reglage'), [])
        self.assertTrue(B.defauts(cas(), 'independant'))                       # un cas de réglage ne passe pas pour indépendant
        for plus in ({'matiere': 'procedure'}, {'genre': 'poeme'}, {'pieces': []}, {'graves': []}, {'criteres': cas()['criteres'][:3]}):
            self.assertTrue(B.defauts(cas(**plus), 'reglage'), plus)
        with self.assertRaises(ValueError):
            B.charger('reglage', racine=self.ecrire('reglage', [cas(), cas()]))

    def test_note_et_erreur_grave(self):
        tout = {'C%d' % i: 1 for i in range(1, 8)}
        self.assertEqual(B.note(cas(), {'criteres': tout})['note'], 100.0)
        sans_droit = B.note(cas(), {'criteres': {**tout, 'C1': 0}})
        self.assertEqual(sans_droit['note'], round(100 * 65 / 90, 1))          # contradiction et utilité absentes du cas : hors du total
        grave = B.note(cas(), {'criteres': tout, 'graves': ['Donne le mauvais prix.']})
        self.assertTrue(grave['elimine'])
        self.assertFalse(B.note(cas(), {'criteres': tout, 'signalees': ['prix à vérifier']})['elimine'])
        self.assertEqual(B.note(cas(), {})['note'], 0.0)
        b = B.bilan({'R134-CT-01': grave, 'R134-PR-01': sans_droit})
        self.assertEqual((b['cas'], b['graves'], set(b['par_matiere'])), (2, 1, {'contrats', 'procedure'}))

    def test_corpus_presents_complets(self):
        self.assertEqual((sum(B.POIDS.values()), sum(n for _, n in B.MATIERES.values())), (100, 120))
        for moitie, (nom, _, attendu) in B.FICHIERS.items():
            if (B.RACINE / nom).is_file():
                self.assertEqual(len(B.charger(moitie, mesure_finale=True)), attendu)


if __name__ == '__main__':
    unittest.main()
