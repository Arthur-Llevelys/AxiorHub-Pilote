"""5.6.114 : aucun nom importé localement dans une fonction ne doit y être utilisé plus haut alors qu'il vient du module.

Ce motif rend le nom local à toute la fonction (UnboundLocalError) : c'est ce qui faisait échouer ``GET /api/v1/dashboard`` à chaque
appel (agent/api.py, fonction dispatch, jusqu'à la 5.6.113)."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def cas(chemin):
    t = ast.parse(chemin.read_text(encoding='utf-8'))
    globaux = set()
    for n in t.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            globaux |= {a.asname or a.name.split('.')[0] for a in n.names}
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            globaux.add(n.name)
    out = []
    for f in ast.walk(t):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        locaux = {}
        for n in ast.walk(f):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    locaux.setdefault(a.asname or a.name.split('.')[0], n.lineno)
        for n in ast.walk(f):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in globaux and n.lineno < locaux.get(n.id, 0):
                out.append('%s:%d %s (import local ligne %d, fonction %s)' % (chemin.relative_to(ROOT).as_posix(), n.lineno, n.id, locaux[n.id], f.name))
    return out


class ImportsLocaux(unittest.TestCase):
    def test_aucun_nom_utilise_avant_son_import_local(self):
        trouves = []
        for dossier in ('agent', 'integrations'):
            for p in sorted((ROOT / dossier).rglob('*.py')):
                if '_vendor' in p.parts:
                    continue
                trouves += cas(p)
        self.assertEqual(trouves, [])

    def test_le_cas_de_la_5_6_113_est_bien_detecte(self):
        import tempfile
        src = 'from x import dashboard\n\ndef f(p):\n    if p:\n        return dashboard()\n    from y import dashboard\n    return dashboard()\n'
        with tempfile.TemporaryDirectory(dir=ROOT) as d:
            p = Path(d) / 'essai.py'
            p.write_text(src, encoding='utf-8')
            self.assertEqual(len(cas(p)), 1)


if __name__ == '__main__':
    unittest.main()
