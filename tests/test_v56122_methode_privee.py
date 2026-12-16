"""5.6.122 : la méthode personnelle de revue contractuelle de l'avocat n'est pas livrée avec le logiciel (cahier 5.6.122, § 42).

Le registre de routage ne porte qu'une méthode générale ; une compétence de portée cabinet, active, nommée comme indiqué par
``skill_cabinet``, la remplace au moment du routage, depuis la base du cabinet."""
import json
import sqlite3
import unittest
from pathlib import Path

from agent import competences5632 as C, routage56122 as R

ROOT = Path(__file__).resolve().parents[1]


class Desk:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row


def installer(desk, nom, texte, scope='cabinet', actif=1, origine='import'):
    C.schema(desk)
    desk.db.execute('INSERT INTO skills5632 VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    ('s-' + nom + scope, '1', origine, 'admin', scope, nom, 'Méthode', '{}', texte, 'x' * 64, '', '2026-12-14'))
    desk.db.execute('INSERT INTO skill_state5632 VALUES(?,?,?,?,?,?,?)', ('s-' + nom + scope, '1', actif, 'admin', scope, 1, '2026-12-14'))


class MethodePrivee(unittest.TestCase):
    def test_registre_ne_porte_qu_une_methode_generale(self):
        tache = json.loads((ROOT / 'agent/data/routage56122.json').read_text(encoding='utf-8'))['FR']['tasks']['review']
        self.assertEqual(tache['skill_cabinet'], 'ax-fr-review')
        self.assertLess(len(tache['skill']), 1500, 'méthode générale courte : la méthode du cabinet reste dans sa base')
        self.assertIn('compétences du cabinet', tache['skill'])

    def test_competence_du_cabinet_remplace_la_methode_generale(self):
        desk = Desk()
        self.assertEqual(R.skill_cabinet(desk, 'ax-fr-review'), '')
        installer(desk, 'ax-fr-review', 'Méthode DURAND : relire la clause 4 en premier.')
        self.assertEqual(R.skill_cabinet(desk, 'ax-fr-review'), 'Méthode DURAND : relire la clause 4 en premier.')
        self.assertEqual(R.skill_cabinet(desk, ''), '')

    def test_competence_inactive_personnelle_ou_fournie_ignoree(self):
        desk = Desk()
        installer(desk, 'ax-fr-review', 'inactive', actif=0)
        installer(desk, 'ax-fr-review', 'personnelle', scope='user')
        self.assertEqual(R.skill_cabinet(desk, 'ax-fr-review'), '')
        desk2 = Desk()
        installer(desk2, 'ax-fr-review', 'fournie', origine='builtin')
        self.assertEqual(R.skill_cabinet(desk2, 'ax-fr-review'), '')


if __name__ == '__main__':
    unittest.main()
