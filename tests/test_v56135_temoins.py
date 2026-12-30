"""5.6.135 — tables créées une à une : le témoin « déjà prêt » doit être le DERNIER objet créé, sinon une autre requête lit une table encore absente (P120r, erreur 500)."""
from pathlib import Path
import re
import sqlite3
import types
import unittest

RACINE = Path(__file__).resolve().parents[1]
TEMOIN = re.compile(r"if not (?:desk\.)?(?:self\.)?db\.execute\([\"']SELECT 1 FROM sqlite_master WHERE (?:type='\w+' AND )?name='(\w+)'[\"']\)\.fetchone\(\):[^\n]*\n\s+for \w+ in ([A-Z][A-Z0-9_]*)\.split")
CREE = re.compile(r'CREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX|TRIGGER|VIEW)\s+IF\s+NOT\s+EXISTS\s+(\w+)', re.I)


class Temoins(unittest.TestCase):
    def test_le_temoin_est_le_dernier_objet_cree(self):
        vus, faux = 0, []
        for p in sorted((RACINE / 'agent').glob('*.py')):
            s = p.read_text(encoding='utf-8')
            for m in TEMOIN.finditer(s):
                schema = re.search(r'^%s\s*=\s*[rf]?(\'\'\'|""")(.*?)\1' % m.group(2), s, re.S | re.M)
                if not schema:
                    continue
                vus += 1
                dernier = CREE.findall(schema.group(2))[-1]
                if dernier != m.group(1):
                    faux.append('%s : %s au lieu de %s' % (p.name, m.group(1), dernier))
        self.assertGreater(vus, 3)
        self.assertEqual(faux, [])

    def test_une_creation_en_cours_est_completee(self):
        from agent import connector_readiness5689 as cr
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        for ordre in cr.SCHEMA.split(';')[:5]:      # l'autre requête n'a créé que les premières tables
            db.execute(ordre)
        desk = types.SimpleNamespace(db=db)
        cr.ensure_schema(desk)
        db.row_factory = sqlite3.Row
        self.assertEqual(cr._derniere_revocation(desk, 'c', 'mail.read'), '')      # noqa: SLF001


if __name__ == '__main__':
    unittest.main()
