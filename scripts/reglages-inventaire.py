#!/usr/bin/env python3
"""5.6.122 (lot PT3) : régénère agent/data/reglages56122.json (inventaire de tous les réglages de Paramètres, installation de référence).
Usage : python scripts/reglages-inventaire.py — à relancer quand un réglage est ajouté, puis relire les libellés et aides du fichier."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from inventaire_reglages56122 import releve_tout  # noqa: E402

if __name__ == '__main__':
    lignes = releve_tout()
    doc = {'_': 'AxiorHub 5.6.122 (lot PT3) : inventaire des réglages de Paramètres (rubrique, nom du champ, section, libellé, aide, niveau). '
                'Régénéré par scripts/reglages-inventaire.py ; un test vérifie qu’aucun réglage affiché n’en est absent.',
           'total': len(lignes), 'sans_aide': sum(1 for x in lignes if not x['aide']), 'reglages': lignes}
    (ROOT / 'agent' / 'data' / 'reglages56122.json').write_text(json.dumps(doc, ensure_ascii=False, indent=0) + '\n', encoding='utf-8', newline='\n')
    print('%d réglage(s) inventorié(s), %d sans aide' % (doc['total'], doc['sans_aide']))
