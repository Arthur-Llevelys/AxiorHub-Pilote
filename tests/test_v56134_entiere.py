"""5.6.134 (ALRE-5) : les longues pièces les mieux placées sont lues en entier. L'IA rend des numéros ; aucun passage n'est perdu, aucun droit élargi."""
import json
import re
import unittest

from agent import entiere134 as E, relecture134 as R
from agent.common import Stop
from test_v56134_alre import MID, P, DocumentIndex, Socle      # noqa: F401 — même socle que la recherche

LONG = ' '.join('Article %d. Clause courante numéro %d, sans rapport avec la question posée par l’avocat, écrite pour remplir la pièce de texte ordinaire.' % (n, n) for n in range(1, 220))
CLE = 'Le preneur renonce à donner congé à l’issue de la première période.'


class Lecture(Socle):
    def setUp(self):
        super().setUp()
        self.i = DocumentIndex(self.desk.c['state_dir'], rag=self.desk.c['rag'])
        self.addCleanup(self.i.db.close)
        self.i.db.execute('DELETE FROM knowledge_chunks')
        for nom, texte in {'Bail.txt': LONG[:14000] + ' ' + CLE + ' ' + LONG[14000:], 'Long.txt': LONG, 'Note.txt': 'Compte rendu.', 'Cachee.txt': LONG + ' ' + CLE}.items():
            self.i.put_source({'id': MID, 'path': '/D', 'name': 'Demo'}, '/D/' + nom, texte, 'v1', '2026-01-01', 'document', {})
        self.i.db.commit()

    def garde(self, nom):
        return (self.i.db.execute('SELECT * FROM knowledge_chunks WHERE path=? ORDER BY chunk_no', ('/D/' + nom,)).fetchone(), 1.0, 'index')

    def completer(self, ia, *noms, **k):
        classes = [self.garde(n) for n in noms]
        sortie, bilan = E.completer(self.i, MID, ia, 'Pouvait-on partir au bout de trois ans ?', classes, lambda g: (g[0][2], None, g[0][7]), **k)
        for g in classes:
            self.assertIn(g, sortie)
        return sortie, bilan

    def test_la_phrase_perdue_arrive_en_tete(self):
        class Lit:
            def complete(self, messages, **k):
                n = [int(m[1]) for m in re.finditer(r'\[(\d+)\]([^\[]*)', messages[1]['content']) if CLE[:30] in m[2]]
                return json.dumps({'numeros': n, 'manque': []})
        sortie, bilan = self.completer(Lit(), 'Note.txt', 'Bail.txt')
        self.assertIn(CLE[:30], sortie[0][0][7])
        self.assertEqual(sortie[0][0][2], '/D/Bail.txt')
        self.assertEqual((bilan['pieces'], bilan['trouves']), (['Bail.txt'], 1))      # la note est courte ; la pièce cachée n'est pas dans les passages permis

    def test_piece_non_permise(self):
        sources = {n: self.garde(n)[0][1] for n in ('Cachee.txt', 'Long.txt', 'Bail.txt')}
        gardes = [self.garde('Bail.txt'), self.garde('Long.txt')]
        self.assertEqual(E.a_lire(self.i, MID, gardes, [sources['Cachee.txt'], sources['Long.txt']]), [sources['Bail.txt'], sources['Long.txt']])
        self.assertEqual(E.a_lire(self.i, MID, gardes, [], 1), [sources['Bail.txt']])

    def test_rien_ou_panne(self):
        class Rien:
            def complete(self, *a, **k):
                return json.dumps({'numeros': []})

        class Panne:
            def complete(self, *a, **k):
                raise Stop('ollama_indisponible')
        for ia in (Rien(), Panne(), None):
            sortie, bilan = self.completer(ia, 'Note.txt', 'Bail.txt')
            self.assertEqual([g[0][2] for g in sortie], ['/D/Note.txt', '/D/Bail.txt'])
            self.assertEqual(bilan['trouves'], 0)

    def test_tout_le_texte_est_lu(self):
        for texte in (LONG, 'x' * 5000, 'court', ''):
            self.assertEqual(''.join(texte[a:b] for a, b in E.extraits(texte)).split(), texte.split())
        lignes = self.i.db.execute("SELECT * FROM knowledge_chunks WHERE path='/D/Long.txt' ORDER BY chunk_no").fetchall()
        for tranche in E.tranches(lignes):
            self.assertLessEqual(sum(b - a for _, a, b in tranche), E.TRANCHE)


if __name__ == '__main__':
    unittest.main()
